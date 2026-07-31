"""
Live database schema introspection.

ROOT CAUSE FIX: previously, every layer that generates SQL (sql_service.py)
trusted `internal_db_config.database_schema` / `client_masters.database_schema`
— a plain text field an admin typed by hand when the database was first
registered. The moment a real column got added, renamed, or dropped, that
text field silently went stale, and the LLM kept generating SQL against
columns that no longer existed. `_repair_common_schema_mismatches()` in
sql_service.py is a growing list of regex patches for exactly this failure
mode — a symptom treadmill, not a fix.

This module connects to the actual target database and reads its real
schema straight from the database engine via SQLAlchemy's inspection API.
That live schema is what SQL generation should use; the hand-typed text
field becomes a fallback for when live introspection isn't possible
(DB temporarily unreachable, exotic dialect, etc.) instead of the primary
source of truth.

LAYER 1 (Database Intelligence) upgrade: introspection now also pulls
foreign keys, per-table column indexes, and view names — not just column
names and PKs — so the join graph (layer 2) and the validator's
column-existence check have real data to work from instead of regex
guessing over CREATE TABLE text.

Usage (unchanged, still works):
    schema_text, table_names = await get_live_schema(database_url, allowed_tables=[...])

Usage (new, richer):
    snapshot = await get_live_schema_snapshot(database_url, allowed_tables=[...])
    snapshot.schema_text     # same CREATE TABLE text as before
    snapshot.table_names     # same as before
    snapshot.fk_edges        # [{"table","column","ref_table","ref_column"}, ...]
    snapshot.column_index    # {table_name: [col1, col2, ...]}
    snapshot.views           # [view_name, ...]

`schema_text` is formatted as CREATE TABLE statements, so it's a drop-in
replacement anywhere the old hand-typed `database_schema` string was used
(prompt building, alias-hint extraction, etc).

Any failure raises SchemaIntrospectionError so callers can fall back to
the stored text field instead of breaking the request — introspection is
a strict improvement when it works, never a new single point of failure.
"""
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

logger = logging.getLogger(__name__)


class SchemaIntrospectionError(Exception):
    """Raised when a live database schema cannot be read."""


@dataclass
class SchemaSnapshot:
    schema_text: str
    table_names: List[str]
    fk_edges: List[Dict[str, str]] = field(default_factory=list)
    column_index: Dict[str, List[str]] = field(default_factory=dict)
    pk_index: Dict[str, List[str]] = field(default_factory=dict)
    views: List[str] = field(default_factory=list)


# cache_key -> (expires_at_epoch, SchemaSnapshot)
_CACHE: Dict[str, Tuple[float, SchemaSnapshot]] = {}
_CACHE_TTL_SECONDS = 300   # long enough to avoid hammering target DBs on every
                           # request, short enough that schema changes (a
                           # column added/renamed) show up within minutes
_CACHE_MAX_ENTRIES = 200
_INTROSPECT_TIMEOUT_SECONDS = 8  # never let a slow/unreachable DB stall SQL generation


def _cache_key(database_url: str, allowed_tables: Optional[List[str]]) -> str:
    raw = database_url + "|" + ",".join(sorted(t.lower() for t in (allowed_tables or [])))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _to_async_url(url: str) -> str:
    """Mirror SQLService._get_async_database_url so both use the same driver."""
    if "sqlite" in url and "aiosqlite" not in url:
        return url.replace("sqlite://", "sqlite+aiosqlite://")
    if "postgresql" in url and "asyncpg" not in url:
        url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://")
        url = url.replace("postgresql://", "postgresql+asyncpg://")
        return url
    if "mysql" in url and "aiomysql" not in url:
        url = url.replace("mysql+pymysql://", "mysql+aiomysql://")
        url = url.replace("mysql://", "mysql+aiomysql://")
        return url
    return url


def _format_schema_text(
    tables: Dict[str, List[dict]],
    pks: Dict[str, List[str]],
    fks: Dict[str, List[dict]],
) -> str:
    """Render introspected tables/columns as CREATE TABLE statements, FKs included.

    Kept in the same shape the rest of the codebase already parses
    (see SQLService._build_schema_alias_hints's CREATE TABLE regex), so
    every downstream consumer of `database_schema` keeps working unchanged.
    Adding FK constraint lines is additive — the existing regex only reads
    the leading `\\w+` of each line and skips lines starting with
    FOREIGN KEY, so old parsing is unaffected.
    """
    blocks = []
    for table_name, columns in tables.items():
        col_lines = []
        pk_cols = set(pks.get(table_name) or [])
        for col in columns:
            col_type = str(col.get("type", "")).split("(")[0].strip() or "TEXT"
            nullability = "" if col.get("nullable", True) else " NOT NULL"
            pk_marker = " PRIMARY KEY" if col.get("name") in pk_cols else ""
            col_lines.append(f"    {col['name']} {col_type}{nullability}{pk_marker}")

        for fk in fks.get(table_name) or []:
            cols = fk.get("constrained_columns") or []
            ref_table = fk.get("referred_table")
            ref_cols = fk.get("referred_columns") or []
            if cols and ref_table and ref_cols:
                col_lines.append(
                    f"    FOREIGN KEY ({', '.join(cols)}) REFERENCES {ref_table}({', '.join(ref_cols)})"
                )

        if col_lines:
            blocks.append(f"CREATE TABLE {table_name} (\n" + ",\n".join(col_lines) + "\n);")
    return "\n\n".join(blocks)


def _flatten_fk_edges(fks: Dict[str, List[dict]]) -> List[Dict[str, str]]:
    edges: List[Dict[str, str]] = []
    for table_name, fk_list in fks.items():
        for fk in fk_list:
            ref_table = fk.get("referred_table")
            cols = fk.get("constrained_columns") or []
            ref_cols = fk.get("referred_columns") or []
            for col, ref_col in zip(cols, ref_cols):
                if ref_table:
                    edges.append(
                        {"table": table_name, "column": col, "ref_table": ref_table, "ref_column": ref_col}
                    )
    return edges


def _introspect_sync(sync_conn, allowed_tables: Optional[List[str]]) -> SchemaSnapshot:
    """Runs on a worker thread via AsyncConnection.run_sync — Inspector is sync-only."""
    inspector = inspect(sync_conn)
    all_tables = inspector.get_table_names()

    try:
        all_views = inspector.get_view_names()
    except Exception:
        all_views = []

    if allowed_tables:
        allowed_set = {t.lower() for t in allowed_tables}
        target_tables = [t for t in all_tables if t.lower() in allowed_set]
        if not target_tables:
            # Configured allowlist didn't match any real table (e.g. it's
            # also stale) — introspect everything rather than silently
            # returning an empty schema.
            logger.warning(
                "None of the configured allowed_tables matched real tables; "
                "introspecting all tables instead."
            )
            target_tables = all_tables
    else:
        target_tables = all_tables

    tables: Dict[str, List[dict]] = {}
    pks: Dict[str, List[str]] = {}
    fks: Dict[str, List[dict]] = {}
    column_index: Dict[str, List[str]] = {}

    for table_name in target_tables:
        try:
            cols = inspector.get_columns(table_name)
            tables[table_name] = cols
            column_index[table_name] = [c["name"] for c in cols]

            pk_info = inspector.get_pk_constraint(table_name) or {}
            pks[table_name] = pk_info.get("constrained_columns") or []

            try:
                fks[table_name] = inspector.get_foreign_keys(table_name)
            except Exception as fk_err:
                logger.warning(f"Could not introspect FKs for '{table_name}': {fk_err}")
                fks[table_name] = []
        except Exception as table_err:
            # One bad table (e.g. a view without introspection support)
            # shouldn't blow up the whole schema read.
            logger.warning(f"Could not introspect table '{table_name}': {table_err}")

    schema_text = _format_schema_text(tables, pks, fks)
    fk_edges = _flatten_fk_edges(fks)

    return SchemaSnapshot(
        schema_text=schema_text,
        table_names=list(tables.keys()),
        fk_edges=fk_edges,
        column_index=column_index,
        pk_index=pks,
        views=all_views,
    )


async def get_live_schema_snapshot(
    database_url: str,
    allowed_tables: Optional[List[str]] = None,
    force_refresh: bool = False,
) -> SchemaSnapshot:
    """
    Return a full SchemaSnapshot (schema text, tables, FK edges, column
    index, views) introspected live from `database_url`.

    Cached in-memory for `_CACHE_TTL_SECONDS` so normal request traffic
    doesn't open a new connection to every client database on every query.

    Raises SchemaIntrospectionError on any failure (unreachable DB, bad
    credentials, unsupported dialect, timeout, ...) — callers must catch
    this and fall back to the stored schema text, never let it 500 the
    request outright.
    """
    if not database_url:
        raise SchemaIntrospectionError("No database URL provided")

    key = _cache_key(database_url, allowed_tables)
    now = time.time()

    if not force_refresh:
        cached = _CACHE.get(key)
        if cached and cached[0] > now:
            return cached[1]

    async_url = _to_async_url(database_url)
    engine = None
    try:
        engine = create_async_engine(
            async_url,
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
            connect_args={"timeout": _INTROSPECT_TIMEOUT_SECONDS} if "sqlite" in async_url else {},
        )
        async with engine.connect() as conn:
            snapshot = await conn.run_sync(
                lambda sync_conn: _introspect_sync(sync_conn, allowed_tables)
            )
    except Exception as exc:
        raise SchemaIntrospectionError(f"Failed to introspect live schema: {exc}") from exc
    finally:
        if engine is not None:
            try:
                await engine.dispose()
            except Exception:
                pass

    if not snapshot.schema_text:
        raise SchemaIntrospectionError("Live introspection returned no tables")

    if len(_CACHE) >= _CACHE_MAX_ENTRIES:
        oldest_key = next(iter(_CACHE))
        _CACHE.pop(oldest_key, None)
    _CACHE[key] = (now + _CACHE_TTL_SECONDS, snapshot)

    return snapshot


async def get_live_schema(
    database_url: str,
    allowed_tables: Optional[List[str]] = None,
    force_refresh: bool = False,
) -> Tuple[str, List[str]]:
    """
    Backward-compatible entry point — same signature and return shape as
    before (schema_text, table_names). Existing callers keep working
    untouched. New callers that need FK/column data should call
    get_live_schema_snapshot() instead.
    """
    snapshot = await get_live_schema_snapshot(
        database_url, allowed_tables=allowed_tables, force_refresh=force_refresh
    )
    return snapshot.schema_text, snapshot.table_names


def invalidate_cache() -> None:
    """
    Drop all cached live-schema entries.

    Called after an admin edits a database's URL/config or hits "Refresh
    schema", so the very next query re-reads the real schema instead of
    serving a stale cache entry for up to _CACHE_TTL_SECONDS.
    """
    _CACHE.clear()