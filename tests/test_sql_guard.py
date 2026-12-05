"""The SQL guard: valid SELECTs pass, every forbidden class is rejected."""
import pytest

from app.sql_guard import SqlGuardError, validate_sql

VALID = [
    "SELECT * FROM products",
    "SELECT name, unit_price FROM products WHERE unit_price > 100 ORDER BY unit_price DESC",
    "SELECT COUNT(*) FROM orders",
    "SELECT c.name, SUM(oi.quantity * oi.unit_price) FROM categories c "
    "JOIN products p ON p.category_id = c.id "
    "JOIN order_items oi ON oi.product_id = p.id GROUP BY c.name",
    "SELECT * FROM orders WHERE status = 'completed';",  # trailing semicolon ok
    "WITH monthly AS (SELECT strftime('%Y-%m', order_date) AS m FROM orders) "
    "SELECT m, COUNT(*) FROM monthly GROUP BY m",
    "SELECT name FROM products WHERE id IN (SELECT product_id FROM order_items)",
    "select city, count(*) from customers group by city",  # case-insensitive
    "SELECT 'delete' AS label, COUNT(*) FROM orders",  # forbidden word inside a literal is fine
]

FORBIDDEN = [
    ("INSERT INTO products (name) VALUES ('x')", "insert"),
    ("UPDATE products SET unit_price = 0", "update"),
    ("DELETE FROM orders", "delete"),
    ("DROP TABLE orders", "drop"),
    ("ALTER TABLE products ADD COLUMN x TEXT", "alter"),
    ("CREATE TABLE evil (id INTEGER)", "create"),
    ("PRAGMA table_info(products)", "pragma"),
    ("REPLACE INTO products VALUES (1, 'x', 1, 1.0)", "replace"),
    ("SELECT * FROM products; DROP TABLE products", "multiple statements"),
    ("SELECT * FROM sqlite_master", "unknown table"),
    ("SELECT * FROM users", "unknown table"),
    ("WITH x AS (SELECT 1) DELETE FROM orders", "with-delete"),
    ("", "empty"),
]


@pytest.mark.parametrize("sql", VALID)
def test_valid_selects_pass(sql):
    assert validate_sql(sql)  # returns cleaned SQL, no exception


@pytest.mark.parametrize("sql,why", FORBIDDEN)
def test_forbidden_queries_rejected(sql, why):
    with pytest.raises(SqlGuardError):
        validate_sql(sql)
