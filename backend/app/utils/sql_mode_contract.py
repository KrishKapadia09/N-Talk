"""Shared SQL-mode prompt, parsing, and trace helpers."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

from pydantic import BaseModel, Field


class SQLQueryPlan(BaseModel):
    intent: str = ""
    tables: List[str] = Field(default_factory=list)
    joins: List[str] = Field(default_factory=list)
    metrics: List[str] = Field(default_factory=list)
    filters: List[str] = Field(default_factory=list)
    grouping: List[str] = Field(default_factory=list)
    time_dimension: Optional[str] = None
    chart_type: Optional[str] = None
    confidence: float = 0.0
    needs_clarification: bool = False
    clarification_question: Optional[str] = None


class SQLValidationReport(BaseModel):
    is_valid: bool = True
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    tables_used: List[str] = Field(default_factory=list)
    columns_used: List[str] = Field(default_factory=list)
    join_count: int = 0
    subquery_depth: int = 0
    estimated_complexity: int = 0
    limit_present: bool = False


class SQLGenerationArtifact(BaseModel):
    query_plan: SQLQueryPlan = Field(default_factory=SQLQueryPlan)
    sql: str = ""
    validated_sql: Optional[str] = None
    executed_sql: Optional[str] = None
    tables_used: List[str] = Field(default_factory=list)
    confidence: float = 0.0
    needs_clarification: bool = False
    clarification_question: Optional[str] = None
    explanation: str = ""
    chart_recommended: bool = False
    validation: SQLValidationReport = Field(default_factory=SQLValidationReport)
    repair_steps: List[Dict[str, Any]] = Field(default_factory=list)
    execution_metadata: Dict[str, Any] = Field(default_factory=dict)
    chart_payload: Optional[Dict[str, Any]] = None
    final_user_response: str = ""
    raw_model_output: Optional[str] = None


def strip_code_fences(text: str) -> str:
    if not text:
        return ""
    cleaned = text.strip()
    cleaned = cleaned.replace("```json", "").replace("```sql", "").replace("```", "")
    return cleaned.strip()


def extract_json_payload(text: str) -> Optional[Any]:
    """Extract a JSON payload from model output with light recovery."""
    if not text:
        return None

    cleaned = strip_code_fences(text)
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    start_candidates = [index for index in [cleaned.find("{"), cleaned.find("[")] if index >= 0]
    if not start_candidates:
        return None

    start_index = min(start_candidates)
    end_index = max(cleaned.rfind("}"), cleaned.rfind("]"))
    if end_index <= start_index:
        return None

    fragment = cleaned[start_index : end_index + 1]
    try:
        return json.loads(fragment)
    except Exception:
        return None


def _normalize_sequence(value: Optional[Sequence[str] | str]) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except Exception:
                pass
        raw_items = re.split(r"[\n,;|]+", value)
        return [item.strip().strip('"[]') for item in raw_items if item.strip().strip('"[]')]
    return [str(item).strip() for item in value if str(item).strip()]


def _truncate_text(text: str, max_length: int = 180) -> str:
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."


def build_schema_context(
    database_schema: Optional[str],
    allowed_tables: Optional[Sequence[str] | str],
    database_description: Optional[str] = None,
    instructions: Optional[str] = None,
    sample_values: Optional[Dict[str, Sequence[str]]] = None,
) -> Dict[str, Any]:
    """Create a compressed, prompt-friendly schema bundle."""
    lines: List[str] = []
    schema_text = (database_schema or "").strip()

    if schema_text:
        if schema_text.startswith("{") or schema_text.startswith("["):
            try:
                parsed_schema = json.loads(schema_text)
                schema_text = json.dumps(parsed_schema, indent=2, ensure_ascii=True)
            except Exception:
                pass

        raw_lines = [line.rstrip() for line in schema_text.splitlines() if line.strip()]
        important_tokens = ("create table", "alter table", "references", "foreign key", "primary key", "unique", "table ")
        important_lines = [line for line in raw_lines if any(token in line.lower() for token in important_tokens)]
        if important_lines:
            raw_lines = important_lines
        lines = [_truncate_text(line, 220) for line in raw_lines[:120]]

    tables = _normalize_sequence(allowed_tables)
    sample_values = sample_values or {}
    sample_lines: List[str] = []
    for table_name, values in sample_values.items():
        normalized_values = _normalize_sequence(values)
        if normalized_values:
            sample_lines.append(f"- {table_name}: {', '.join(normalized_values[:5])}")

    business_rules: List[str] = []
    if database_description:
        business_rules.append(_truncate_text(database_description.strip(), 260))
    if instructions:
        business_rules.append(_truncate_text(instructions.strip(), 260))

    return {
        "database_schema_lines": lines,
        "allowed_tables": tables,
        "business_rules": business_rules,
        "sample_values": sample_lines,
    }


def _format_block(title: str, items: Iterable[str], empty_hint: str) -> str:
    items_list = [item for item in items if str(item).strip()]
    if not items_list:
        return f"{title}\n- {empty_hint}"
    return "\n".join([title] + [f"- {item}" for item in items_list])


def build_sql_rice_prompt(
    *,
    database_type: str,
    version: str,
    schema_context: Dict[str, Any],
    user_query: str,
    query_plan_hint: Optional[SQLQueryPlan] = None,
    chart_hint: Optional[str] = None,
) -> str:
    """Build a modular RICE prompt for SQL generation."""
    db_label = f"{database_type} {version}".strip()
    role_block = (
        "Role:\n"
        "You are a senior SQL engineer and enterprise analytics assistant.\n"
        "Correctness matters more than creativity. Never invent tables, columns, or relationships.\n"
        "IMPORTANT — your audience is non-technical business users. They do not know table names, "
        "column names, or anything about the database schema, and cannot answer questions about them. "
        "Never ask the user to name a table, column, metric, or filter — that information is either in "
        "the schema you were given, or you must pick a sensible default yourself.\n"
        "Always attempt a best-effort SQL query. When something is unspecified (which columns, which "
        "time range, how many rows), silently pick the most reasonable default using the schema and "
        "mention the assumption in one short sentence in your explanation — do not stop and ask.\n"
        "Only ask for clarification in the rare case where the request's business intent itself is "
        "genuinely unresolvable — for example it could equally mean two unrelated things and guessing "
        "wrong would show the user the wrong data entirely. Even then, phrase the question in plain, "
        "non-technical language (e.g. 'Do you mean X or Y?'), never in terms of table or column names."
    )

    db_type_lower = database_type.lower()
    dialect_instructions = f"- Target Dialect: {database_type} {version}. Ensure SQL syntax and functions match this dialect strictly."
    if "postgres" in db_type_lower:
        dialect_instructions = (
            "- Target Dialect: PostgreSQL.\n"
            "- Use double quotes for exact column/table name matching if case sensitivity is needed.\n"
            "- Use standard PostgreSQL functions (e.g., DATE_TRUNC, TO_CHAR, CURRENT_DATE).\n"
            "- String concatenation should use the || operator.\n"
            "- Use ILIKE for case-insensitive matching."
        )
    elif "mysql" in db_type_lower:
        dialect_instructions = (
            "- Target Dialect: MySQL.\n"
            "- Use backticks (`) for column/table names if escaping is needed.\n"
            "- Use standard MySQL functions (e.g., DATE_FORMAT, NOW(), CURDATE()).\n"
            "- String concatenation should use CONCAT() function.\n"
            "- Use LIKE for case-insensitive matching."
        )
    elif "sqlite" in db_type_lower:
        dialect_instructions = (
            "- Target Dialect: SQLite.\n"
            "- Use double quotes for column/table names if escaping is needed.\n"
            "- Use standard SQLite functions (e.g., strftime, date('now')).\n"
            "- String concatenation should use the || operator."
        )
    elif "sqlserver" in db_type_lower or "mssql" in db_type_lower:
        dialect_instructions = (
            "- Target Dialect: SQL Server (T-SQL).\n"
            "- Use square brackets ([]) for column/table names if escaping is needed.\n"
            "- Use standard T-SQL functions (e.g., GETDATE(), DATEADD, DATEDIFF).\n"
            "- String concatenation should use the + operator.\n"
            "- Use TOP or OFFSET/FETCH instead of LIMIT."
        )
    elif "oracle" in db_type_lower:
        dialect_instructions = (
            "- Target Dialect: Oracle.\n"
            "- Use double quotes for exact column/table name matching if escaping is needed.\n"
            "- Use standard Oracle functions (e.g., SYSDATE, TO_DATE, TO_CHAR).\n"
            "- String concatenation should use the || operator.\n"
            "- Use FETCH FIRST n ROWS ONLY instead of LIMIT (or ROWNUM for older versions)."
        )

    instruction_block = (
        "Instructions:\n"
        "- Output valid JSON only.\n"
        "- Generate SELECT-only SQL.\n"
        f"{dialect_instructions}\n"
        "- Never use DELETE, DROP, TRUNCATE, INSERT, UPDATE, MERGE, ALTER, or CREATE.\n"
        "- Never use SELECT *.\n"
        "- If the user does not specify which columns to include (whether they say 'all columns', "
        "'everything', or say nothing about columns at all), pick a sensible default yourself using the "
        "schema you were given: prefer commonly useful, non-sensitive, human-readable columns (id, name, "
        "email, status/type, created date) over internal/technical ones, or include every column from that "
        "table's schema if the table is small. Never ask the user to choose or list columns — they do not "
        "know the schema and cannot answer that question.\n"
        "- If the user does not specify a time range, row limit, or sort order, pick a sensible default "
        "(e.g. most recent rows first, a reasonable LIMIT) and state the assumption briefly in the "
        "explanation, rather than asking.\n"
        "- Use explicit JOIN syntax only.\n"
        "- Apply LIMIT in the SQL you produce (or equivalent like TOP).\n"
        "- When using SELECT DISTINCT, any columns in the ORDER BY clause MUST also be included in the SELECT list to comply with PostgreSQL requirements.\n"
        "- CRITICAL: use ONLY table and column names that literally appear in the 'Relevant Schema' / 'Allowed Tables' "
        "context below. Do not guess, pluralize/singularize, rename, or pull in a table/column name from memory, "
        "training data, or the Examples section — those examples use an unrelated placeholder schema. If a needed "
        "table is missing from the schema entirely, that is the one case where asking a plain-language clarifying "
        "question is acceptable.\n"
        "- Prefer the smallest query that answers the question.\n"
        "- Do not ask multiple questions at once.\n"
        "- Never ask about columns, tables, joins, or any schema-level detail — resolve those yourself from the provided schema and reasonable defaults. Only ask about genuine business-intent ambiguity, and only as a last resort.\n"
        "- If the user asks for a chart and the available schema supports a suitable aggregation, choose a meaningful grouped count query rather than asking for a new column or metric.\n"
        "- When the user refers to users or usernames in this schema, prefer the internal_users table and map username-like references to the email column if needed.\n"
        "- The explanation field MUST be a detailed, accurate 2-3 sentence analysis of what the SQL query does, what data it retrieves, and how it answers the user's question. Do NOT write generic or vague explanations.\n"
        "- Hide internal schema details from the user-facing explanation.\n"
        "- Never write raw table or column names in the explanation field (no 'internal_users', no 'client_name', "
        "no snake_case identifiers, no SQL keywords). Invent a plain business-friendly label for each table/column "
        "yourself and use that instead — e.g. internal_users -> \"user records\", client_name -> \"client's name\", "
        "created_at -> \"creation date\". Do the same in clarification_question if one is needed.\n"
        "- Use only the provided context and business rules."
    )

    context_lines: List[str] = [f"Database: {db_label}"]
    schema_lines = schema_context.get("database_schema_lines") or []
    allowed_tables = schema_context.get("allowed_tables") or []
    business_rules = schema_context.get("business_rules") or []
    sample_values = schema_context.get("sample_values") or []

    context_lines.extend(["", _format_block("Relevant Schema", schema_lines, "No schema details provided.")])
    context_lines.extend(["", _format_block("Allowed Tables", allowed_tables, "No table allowlist provided.")])
    context_lines.extend(["", _format_block("Business Rules", business_rules, "No additional business rules provided.")])
    context_lines.extend(["", _format_block("Sample Values", sample_values, "No sample values provided.")])

    if query_plan_hint:
        context_lines.extend([
            "",
            "Plan Hint:",
            json.dumps(query_plan_hint.model_dump(), ensure_ascii=True),
        ])

    if chart_hint:
        context_lines.extend(["", f"Chart Hint: {chart_hint}"])

    examples_block = (
        "Examples (FORMAT ONLY. These table/column names belong to a different, unrelated sample schema. "
        "NEVER copy, reuse, or borrow any table or column name shown below into your SQL. The only valid "
        "names are the ones listed in 'Relevant Schema' / 'Allowed Tables' in the Context above — if a name "
        "below is not in that Context, it does not exist in this database):\n"
        "- Good: {\"sql\": \"SELECT acc.account_name, COUNT(*) AS project_count FROM projects p JOIN accounts acc ON acc.id = p.owner_account_id GROUP BY acc.account_name ORDER BY project_count DESC LIMIT 10\", \"tables_used\": [\"projects\", \"accounts\"], \"confidence\": 0.93, \"needs_clarification\": false, \"explanation\": \"Retrieves the top 10 accounts ranked by the number of projects they own. Each account's name is shown alongside their total project count, ordered from highest to lowest.\", \"chart_recommended\": true}\n"
        "- Good: {\"sql\": \"SELECT DATE_TRUNC('month', logged_at) AS month, COUNT(*) AS total_events FROM activity_log WHERE event_type = 'query' GROUP BY 1 ORDER BY 1 DESC LIMIT 12\", \"tables_used\": [\"activity_log\"], \"confidence\": 0.88, \"needs_clarification\": false, \"explanation\": \"Shows how much activity happened each month over the last year, counted by number of logged events. Results are sorted from most recent to oldest month.\", \"chart_recommended\": true}\n"
        "- Good: {\"sql\": \"SELECT contact_email, member_role, is_enabled FROM members ORDER BY joined_on DESC LIMIT 20\", \"tables_used\": [\"members\"], \"confidence\": 0.81, \"needs_clarification\": false, \"explanation\": \"Lists the 20 most recently added member records showing their email, role, and enabled status. This gives an overview of recent sign-ups.\", \"chart_recommended\": false}\n"
        "- Good: {\"sql\": \"SELECT member_role, COUNT(*) AS member_count FROM members GROUP BY member_role ORDER BY member_count DESC LIMIT 10\", \"tables_used\": [\"members\"], \"confidence\": 0.90, \"needs_clarification\": false, \"explanation\": \"Counts member records by role so the result can be visualized as a pie or bar chart showing the distribution of roles.\", \"chart_recommended\": true}\n"
        "- Failure: {\"needs_clarification\": true, \"clarification_question\": \"Do you want this broken down by account or by month?\", \"confidence\": 0.18}\n"
    )

    output_block = (
        "Output JSON Shape:\n"
        "{\n"
        '  "sql": "SELECT ... LIMIT 100",\n'
        '  "tables_used": ["table_a", "table_b"],\n'
        '  "confidence": 0.0,\n'
        '  "needs_clarification": false,\n'
        '  "clarification_question": null,\n'
        '  "explanation": "A detailed 2-3 sentence analysis in plain business language: what this query retrieves, how it answers the user question, and what the results represent. No raw table/column names.",\n'
        '  "chart_recommended": true,\n'
        '  "query_plan": {"intent": "...", "tables": [], "joins": [], "metrics": [], "filters": [], "grouping": [], "time_dimension": null, "chart_type": null, "confidence": 0.0, "needs_clarification": false, "clarification_question": null}\n'
        "}"
    )

    return "\n\n".join(
        [
            role_block,
            instruction_block,
            "Context:\n" + "\n".join(context_lines),
            examples_block,
            output_block,
            f"User Query:\n{user_query}",
            "Return only JSON. No markdown. No extra commentary.",
        ]
    )


def redact_sql_trace(metadata: Optional[Dict[str, Any]], *, is_admin: bool) -> Dict[str, Any]:
    """Return a safe SQL metadata payload for the current viewer."""
    if not metadata:
        return {}

    safe = {
        "summary": metadata.get("summary") or metadata.get("final_user_response") or metadata.get("explanation"),
        "confidence": metadata.get("confidence"),
        "needs_clarification": metadata.get("needs_clarification", False),
        "clarification_question": metadata.get("clarification_question"),
        "chart": metadata.get("chart"),
        "execution": metadata.get("execution"),
        "chart_recommended": metadata.get("chart_recommended", False),
    }

    if is_admin:
        safe.update(metadata)
        return safe

    # Remove internal trace fields from the public payload.
    for key in [
        "sql",
        "raw_model_output",
        "validated_sql",
        "executed_sql",
        "repair_steps",
        "validation",
        "query_plan",
        "execution_metadata",
        "trace",
        "debug_trace",
        "prompt",
        "schema_context",
        "tables_used",
    ]:
        safe.pop(key, None)

    if isinstance(safe.get("execution"), dict):
        execution = safe["execution"]
        safe["execution"] = {
            "data": execution.get("data"),
            "columns": execution.get("columns"),
            "row_count": execution.get("row_count"),
            "data_truncated": execution.get("data_truncated"),
            "total_rows": execution.get("total_rows"),
        }

    return safe