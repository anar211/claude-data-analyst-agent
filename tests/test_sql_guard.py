import pytest

from data_agent.sql_guard import UnsafeQueryError, get_schema, run_readonly_query, validate_sql


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "DELETE FROM orders",
    "UPDATE products SET unit_price = 0",
    "SELECT 1; DROP TABLE orders",
    "PRAGMA table_info(orders)",
    "ATTACH DATABASE 'x.db' AS x",
    "",
])
def test_rejects_non_select(sql):
    with pytest.raises(UnsafeQueryError):
        validate_sql(sql)


def test_allows_select_and_cte():
    assert validate_sql("  select 1; ") == "select 1"
    assert validate_sql("-- comment\nWITH t AS (SELECT 1 AS x) SELECT x FROM t").startswith("WITH")


def test_runs_query_and_caps_rows(demo_db):
    res = run_readonly_query(demo_db, "SELECT order_id FROM orders", max_rows=10)
    assert res.columns == ["order_id"]
    assert len(res.rows) == 10 and res.truncated


def test_cte_cannot_write(demo_db):
    before = run_readonly_query(demo_db, "SELECT COUNT(*) FROM products").rows[0][0]
    with pytest.raises(UnsafeQueryError):
        run_readonly_query(demo_db, "WITH x AS (SELECT 1) INSERT INTO products "
                                    "VALUES (99, 'a', 'b', 1, 1)")
    assert run_readonly_query(demo_db, "SELECT COUNT(*) FROM products").rows[0][0] == before


def test_slow_query_is_interrupted(demo_db):
    slow = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
            "SELECT COUNT(*) FROM n")
    with pytest.raises(UnsafeQueryError, match="time budget"):
        run_readonly_query(demo_db, slow, timeout_s=0.3)


def test_schema(demo_db):
    schema = get_schema(demo_db)
    assert set(schema) == {"customers", "products", "orders", "order_items"}
    assert any(c["pk"] for c in schema["orders"])
