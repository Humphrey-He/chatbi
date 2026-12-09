import pytest

from app.sql_safety import SQLRejected, validate_sql


def test_adds_row_limit():
    checked = validate_sql("SELECT site FROM orders", "sqlite")
    assert "LIMIT 500" in checked.sql.upper()


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "SELECT * FROM orders; DROP TABLE orders",
    "SELECT * FROM secret_table",
    "SELECT pg_sleep(10) FROM orders",
    "SELECT * FROM orders INTO OUTFILE '/tmp/x'",
    "SELECT * FROM orders FOR UPDATE",
    "SELECT site FROM other_schema.orders",
    "SELECT * FROM orders LIMIT -1",
])
def test_blocks_unsafe_sql(sql):
    with pytest.raises(SQLRejected):
        validate_sql(sql)


def test_caps_requested_limit():
    checked = validate_sql("SELECT * FROM orders LIMIT 10000")
    assert "LIMIT 500" in checked.sql.upper()


def test_allows_read_only_cte_on_demo_table():
    checked = validate_sql("WITH recent AS (SELECT site FROM orders) SELECT site FROM recent")
    assert "LIMIT 500" in checked.sql.upper()
