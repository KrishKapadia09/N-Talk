import pytest

from app.services.sql_service import SQLService


def test_infer_query_plan_internal_users_piechart():
    service = SQLService()
    plan = service._infer_query_plan(
        "Give me a list of users in this database in piechart form",
        {"allowed_tables": ["internal_users"], "database_schema": ""},
    )

    assert plan.chart_type == "pie"
    assert plan.tables == ["internal_users"]
    assert "count" in plan.metrics
    assert plan.needs_clarification is False


def test_repair_common_schema_mismatches_users_to_internal_users():
    repaired = SQLService._repair_common_schema_mismatches(
        "SELECT id, name FROM users WHERE username ILIKE '%test%' ORDER BY created_at DESC LIMIT 50"
    )

    assert "FROM internal_users" in repaired
    assert "email ILIKE" in repaired
    assert "full_name" in repaired
