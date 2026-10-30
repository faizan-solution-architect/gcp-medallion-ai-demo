import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from guardrails import GuardrailError, check_sql  # noqa: E402

VIEWS = {"sales", "daily_sales", "review_insights"}


def ok(sql):
    return check_sql(sql, allowed_views=VIEWS, project="demo-project")


@pytest.mark.parametrize("sql", [
    "SELECT category, SUM(net_revenue_usd) FROM semantic.sales GROUP BY 1",
    "WITH t AS (SELECT * FROM semantic.daily_sales) SELECT * FROM t",
    "SELECT * FROM `demo-project.semantic.sales` LIMIT 5",
    "SELECT 1 FROM semantic.sales UNION ALL SELECT 2 FROM semantic.daily_sales",
])
def test_allowed(sql):
    out = ok(sql)
    assert "LIMIT" in out.upper()


@pytest.mark.parametrize("sql", [
    "DELETE FROM semantic.sales WHERE TRUE",
    "DROP TABLE semantic.sales",
    "SELECT 1; DROP TABLE semantic.sales",
    "SELECT * FROM gold.fact_order_line",
    "SELECT * FROM silver.customers",
    "SELECT * FROM `other-project.semantic.sales`",
    "SELECT * FROM semantic.sales_*",
    "SELECT * FROM semantic.INFORMATION_SCHEMA.TABLES",
    "SELECT * FROM semantic.secret_view",
    "INSERT INTO semantic.sales (order_id) VALUES (1)",
    "WITH t AS (SELECT * FROM bronze.orders_raw) SELECT * FROM t",
    "",
])
def test_blocked(sql):
    with pytest.raises(GuardrailError):
        ok(sql)


def test_limit_is_added():
    assert ok("SELECT * FROM semantic.sales").rstrip().upper().endswith("LIMIT 1000")


def test_existing_limit_is_kept():
    assert "LIMIT 5" in ok("SELECT * FROM semantic.sales LIMIT 5").upper()
