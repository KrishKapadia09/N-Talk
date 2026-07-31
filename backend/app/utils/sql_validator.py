"""SQL validation helpers for safe enterprise SQL generation."""
from __future__ import annotations

import json
import re
from typing import Iterable, List, Optional, Sequence, Tuple

import sqlparse

from app.utils.sql_mode_contract import SQLValidationReport

try:  # pragma: no cover - optional dependency
    import sqlglot
    from sqlglot import exp
except Exception:  # pragma: no cover - fallback if dependency is unavailable
    sqlglot = None
    exp = None


class SQLValidator:
    """Validates SQL queries to ensure they are safe, read-only SELECT statements."""

    FORBIDDEN_KEYWORDS = [
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "CREATE",
        "ALTER",
        "TRUNCATE",
        "REPLACE",
        "MERGE",
        "GRANT",
        "REVOKE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "COMMIT",
        "ROLLBACK",
        "BEGIN",
        "VACUUM",
        "PRAGMA",
        "ATTACH",
        "DETACH",
        "SAVEPOINT",
    ]

    # NOTE: comment stripping (`--...` and `/* ... */`) happens in
    # _normalize_sql() BEFORE these patterns are ever checked, so a pattern
    # that looks for raw comment syntax here would never match -- the
    # previous version of this file had exactly that dead pattern. Comment
    # smuggling is instead neutralized by stripping comments up front, so
    # DANGEROUS_PATTERNS only needs to cover things that survive
    # normalization (statement stacking, file/OS-level SQL extensions).
    DANGEROUS_PATTERNS = [
        r";\s*\w+",
        r"INTO\s+OUTFILE",
        r"LOAD\s+DATA",
        r"xp_",
        r"sp_",
    ]

    @staticmethod
    def _normalize_sql(sql: str) -> str:
        sql = (sql or "").strip()
        sql = re.sub(r"--[^\n]*", "", sql)
        sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
        return sql.strip()

    @staticmethod
    def _is_select_statement(statement) -> bool:
        if not statement:
            return False
        first_token = statement.token_first(skip_ws=True)
        if not first_token:
            return False
        token_value = str(first_token.value).upper().strip()
        return token_value.startswith("SELECT") or token_value.startswith("WITH")

    @staticmethod
    def _extract_cte_names(expression) -> set:
        """Names introduced by WITH ... AS (...) clauses (e.g. `dept_base`,
        `rev`, `top_product`). These are query-local result sets, not real
        tables, and must never be checked against the table allowlist or
        flagged as "not in allowlist" — the backend allowlist only ever
        refers to actual DB tables, and it stays that way. CTE names are an
        LLM/query-plan-only construct; nothing here touches how tables_used
        is reported back to the frontend."""
        if not expression or not exp:
            return set()
        names = set()
        for cte in expression.find_all(exp.CTE):
            alias = cte.alias
            if alias:
                names.add(alias.lower())
        return names

    @staticmethod
    def _extract_sqlglot_tables(expression) -> List[str]:
        if not expression or not exp:
            return []
        cte_names = SQLValidator._extract_cte_names(expression)
        tables: List[str] = []
        for table in expression.find_all(exp.Table):
            table_name = table.name or table.sql(dialect="postgres").strip()
            if not table_name or table_name in tables:
                continue
            if table_name.lower() in cte_names:
                # references to a CTE (e.g. `FROM rev` where `rev` is a WITH
                # clause above) look like table refs to sqlglot but aren't
                # real tables — skip so they never hit the allowlist check.
                continue
            tables.append(table_name)
        return tables

    @staticmethod
    def _extract_sqlglot_columns(expression) -> List[str]:
        if not expression or not exp:
            return []
        columns: List[str] = []
        for column in expression.find_all(exp.Column):
            column_name = column.sql(dialect="postgres").strip()
            if column_name and column_name not in columns:
                columns.append(column_name)
        return columns

    @staticmethod
    def _extract_output_aliases(expression) -> List[str]:
        """Column-like names that are actually SELECT-list aliases, not real
        columns — e.g. `SUM(amount) AS revenue ... ORDER BY revenue`. These
        must never be flagged as unknown columns even though sqlglot's
        Column-node walk picks up the `revenue` reference in ORDER BY."""
        if not expression or not exp:
            return []
        aliases: List[str] = []
        for alias in expression.find_all(exp.Alias):
            name = alias.alias
            if name:
                aliases.append(name.lower())
        return aliases

    @staticmethod
    def _estimated_complexity(join_count: int, subquery_depth: int, table_count: int, column_count: int) -> int:
        return join_count * 2 + subquery_depth * 3 + table_count + max(0, column_count // 5)

    @staticmethod
    def _normalize_allowlist(values: Optional[Sequence[str] | str]) -> List[str]:
        if values is None:
            return []
        if isinstance(values, str):
            stripped = values.strip()
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, list):
                        return [str(item).strip().lower() for item in parsed if str(item).strip()]
                except Exception:
                    pass
            raw_items = re.split(r"[\n,;|]+", values)
            return [item.strip().strip('"[]').lower() for item in raw_items if item.strip().strip('"[]')]
        return [str(item).strip().lower() for item in values if str(item).strip()]

    @staticmethod
    def _normalize_column_index(
        allowed_columns: Optional[Sequence[str] | str | dict],
    ) -> Tuple[List[str], dict]:
        """
        Accepts either the legacy flat list/string form, or a
        {table_name: [col, ...]} dict (what schema_introspection's
        column_index gives you). Returns (flat_lowercased_list, per_table_dict).
        """
        if isinstance(allowed_columns, dict):
            per_table = {t.lower(): {c.lower() for c in cols} for t, cols in allowed_columns.items()}
            flat = sorted({c for cols in per_table.values() for c in cols})
            return flat, per_table
        return SQLValidator._normalize_allowlist(allowed_columns), {}

    @staticmethod
    def analyze(
        sql: str,
        allowed_tables: Optional[Sequence[str] | str] = None,
        allowed_columns: Optional[Sequence[str] | str | dict] = None,
        max_rows: int = 1000,
        max_joins: int = 20,
        max_subquery_depth: int = 5,
    ) -> SQLValidationReport:
        """Validate SQL and return a structured report.

        max_joins/max_subquery_depth defaults raised from 8/3 to 20/5 —
        the old defaults rejected legitimate enterprise queries (8-15 table
        joins, multi-level CTEs) as soon as they hit the ceiling. These are
        still sanity caps against genuinely runaway/cartesian queries, not
        a hard limit on supported query complexity.
        """
        report = SQLValidationReport()

        if not sql or not sql.strip():
            report.is_valid = False
            report.errors.append("Empty SQL query")
            return report

        sql = sql.strip()
        if len(sql) > 8000:
            report.is_valid = False
            report.errors.append("Query too long")
            return report

        sql_clean = SQLValidator._normalize_sql(sql)

        for pattern in SQLValidator.DANGEROUS_PATTERNS:
            if re.search(pattern, sql_clean, re.IGNORECASE):
                report.is_valid = False
                report.errors.append(f"Dangerous pattern detected: {pattern}")
                return report

        sql_upper = sql_clean.upper()
        for keyword in SQLValidator.FORBIDDEN_KEYWORDS:
            if re.search(r"\b" + keyword + r"\b", sql_upper):
                report.is_valid = False
                report.errors.append(f"Forbidden keyword: {keyword}")
                return report

        if sql_clean.count(";") > 1:
            report.is_valid = False
            report.errors.append("Multiple statements not allowed")
            return report

        report.limit_present = bool(re.search(r"\bLIMIT\b", sql_clean, re.IGNORECASE))

        if sqlglot is not None:
            try:
                expressions = sqlglot.parse(sql_clean, read="postgres")
                if not expressions:
                    report.is_valid = False
                    report.errors.append("Invalid SQL syntax")
                    return report
                if len(expressions) > 1:
                    report.is_valid = False
                    report.errors.append("Multiple SQL statements are not allowed")
                    return report

                expression = expressions[0]
                if not isinstance(expression, (exp.Select, exp.With)) and not expression.find(exp.Select):
                    report.is_valid = False
                    report.errors.append("Only SELECT and WITH queries are allowed")
                    return report

                tables = SQLValidator._extract_sqlglot_tables(expression)
                columns = SQLValidator._extract_sqlglot_columns(expression)
                report.tables_used = tables
                report.columns_used = columns
                join_count = len(list(expression.find_all(exp.Join))) if exp else 0
                subquery_depth = len(list(expression.find_all(exp.Subquery))) if exp else 0
                report.join_count = join_count
                report.subquery_depth = subquery_depth
                report.estimated_complexity = SQLValidator._estimated_complexity(join_count, subquery_depth, len(tables), len(columns))

                if join_count > max_joins:
                    report.warnings.append(f"High join count: {join_count}")
                if subquery_depth > max_subquery_depth:
                    report.warnings.append(f"High subquery depth: {subquery_depth}")

                normalized_tables = SQLValidator._normalize_allowlist(allowed_tables)
                if normalized_tables:
                    invalid_tables = [table for table in tables if table.lower() not in normalized_tables]
                    if invalid_tables:
                        report.is_valid = False
                        report.errors.append(f"Tables not in allowlist: {', '.join(invalid_tables)}")
                        return report

                # LAYER 7 (validator) — real column-existence check.
                # allowed_columns may be a flat list (legacy) or a
                # {table: [cols]} dict from schema_introspection's
                # column_index (preferred — lets us qualify table.column
                # references precisely instead of one global namespace).
                flat_columns, per_table_columns = SQLValidator._normalize_column_index(allowed_columns)
                if flat_columns or per_table_columns:
                    output_aliases = set(SQLValidator._extract_output_aliases(expression))
                    unknown_columns = []
                    for column in columns:
                        column_lower = column.lower().strip('"')
                        if "." in column_lower:
                            tbl, _, col = column_lower.rpartition(".")
                            tbl = tbl.strip('"')
                            col = col.strip('"')
                        else:
                            tbl, col = None, column_lower

                        if col in output_aliases or col == "*":
                            continue

                        if tbl and per_table_columns:
                            # only check tables we actually have column data for —
                            # unknown aliases (e.g. subquery aliases) get a pass
                            real_cols = per_table_columns.get(tbl)
                            if real_cols is not None and col not in real_cols:
                                unknown_columns.append(column)
                            continue

                        if flat_columns and col not in flat_columns:
                            unknown_columns.append(column)

                    if unknown_columns:
                        # Warning, not a hard failure: sqlglot's column walk
                        # also catches CTE names, subquery aliases, and
                        # window-function partition refs that legitimately
                        # aren't base-table columns. A false-positive hard
                        # reject is worse than a false-positive warning —
                        # this feeds the repair loop's context instead.
                        report.warnings.append(
                            f"Columns not found in schema (verify — may be aliases/CTEs): {unknown_columns}"
                        )

                if not report.limit_present:
                    report.warnings.append(f"Missing LIMIT; expected cap of {max_rows} rows")

                return report
            except Exception as exc:
                report.is_valid = False
                report.errors.append(f"SQL parsing error: {exc}")
                return report

        try:
            parsed = sqlparse.parse(sql_clean)
            if not parsed:
                report.is_valid = False
                report.errors.append("Invalid SQL syntax")
                return report

            if len(parsed) > 1:
                report.is_valid = False
                report.errors.append("Multiple statements not allowed")
                return report

            statement = parsed[0]
            if not SQLValidator._is_select_statement(statement):
                report.is_valid = False
                report.errors.append("Only SELECT and WITH queries are allowed")
                return report

            if not report.limit_present:
                report.warnings.append(f"Missing LIMIT; expected cap of {max_rows} rows")

            return report
        except Exception as exc:
            report.is_valid = False
            report.errors.append(f"SQL parsing error: {exc}")
            return report

    @staticmethod
    def validate(
        sql: str,
        allowed_tables: Optional[Sequence[str] | str] = None,
        allowed_columns: Optional[Sequence[str] | str | dict] = None,
        max_rows: int = 1000,
    ) -> Tuple[bool, Optional[str]]:
        """Validate a SQL query and return a legacy tuple response."""
        report = SQLValidator.analyze(
            sql,
            allowed_tables=allowed_tables,
            allowed_columns=allowed_columns,
            max_rows=max_rows,
        )
        if report.is_valid:
            return True, None
        return False, report.errors[0] if report.errors else "Invalid SQL query"

    @staticmethod
    def add_limit(sql: str, max_rows: int = 1000) -> str:
        """Add or clamp a LIMIT clause to SQL."""
        sql = (sql or "").strip().rstrip(";")
        if not sql:
            return sql

        limit_match = re.search(r"\bLIMIT\s+(\d+)", sql, re.IGNORECASE)
        if limit_match:
            sql = re.sub(
                r"\bLIMIT\s+(\d+)",
                lambda match: f"LIMIT {min(int(match.group(1)), max_rows)}",
                sql,
                flags=re.IGNORECASE,
            )
        else:
            sql += f" LIMIT {max_rows}"

        return sql