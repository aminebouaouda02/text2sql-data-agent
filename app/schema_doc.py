"""Human/LLM-readable documentation of the sales database schema.

This text is injected verbatim into the agent's system prompt: it is the
only knowledge the LLM has about the database, so it must be precise.
The schema itself is identical on both backends; only the header and the
date-extraction rules differ between the SQLite and PostgreSQL dialects.
"""

ALLOWED_TABLES = {"categories", "products", "customers", "orders", "order_items"}

_HEADER = {
    "sqlite": "Database: SQLite.",
    "postgresql": "Database: PostgreSQL.",
}

_MONTH_RULES = {
    "sqlite": """- The month of an order is strftime('%Y-%m', order_date); the month number
  is strftime('%m', order_date).""",
    "postgresql": """- The month of an order is substr(order_date, 1, 7) ('YYYY-MM'); the month
  number is CAST(substr(order_date, 6, 2) AS INTEGER). order_date is ISO
  text, and strftime does NOT exist in PostgreSQL — never use it.""",
}

_BODY = """
A small e-commerce sales database (Moroccan retailer,
prices in MAD / dirhams). Dates are stored as ISO text 'YYYY-MM-DD'.

Tables:

categories(
  id   INTEGER PRIMARY KEY,
  name TEXT UNIQUE  -- one of: 'Électronique', 'Électroménager',
                    -- 'Maison & Cuisine', 'Mode & Accessoires',
                    -- 'Beauté & Bien-être', 'Agroalimentaire',
                    -- 'Sport & Plein air', 'Bureautique'
)

products(
  id          INTEGER PRIMARY KEY,
  name        TEXT,          -- product name, e.g. 'Huile d'argan pure 250 ml'
  category_id INTEGER -> categories.id,
  unit_price  REAL           -- catalogue price in MAD
)

customers(
  id      INTEGER PRIMARY KEY,
  name    TEXT,
  city    TEXT,  -- one of: Casablanca, Rabat, Marrakech, Agadir, Tanger,
                 -- Fès, Meknès, Oujda, Kénitra, Tétouan, Mohammedia, Laâyoune
  segment TEXT   -- 'Particulier' (individual) or 'Entreprise' (business)
)

orders(
  id          INTEGER PRIMARY KEY,
  customer_id INTEGER -> customers.id,
  order_date  TEXT 'YYYY-MM-DD',  -- all orders are in year 2026
  status      TEXT  -- 'completed', 'pending' or 'cancelled'
)

order_items(
  id         INTEGER PRIMARY KEY,
  order_id   INTEGER -> orders.id,
  product_id INTEGER -> products.id,
  quantity   INTEGER,
  unit_price REAL  -- price actually charged for this line (MAD)
)

Business rules:
- "Revenue" / "sales" / "chiffre d'affaires" ALWAYS means completed orders
  only: filter orders.status = 'completed' and compute
  SUM(order_items.quantity * order_items.unit_price).
- A "sale of a product" also counts completed orders only.
- Plain counts of orders (how many orders, orders per month, per city or
  per status) cover ALL orders, whatever their status. Add a status filter
  to a count ONLY when the question explicitly names a status
  ("commandes terminées", "commandes annulées", "orders pending", ...).
{month_rules}
- Average basket (panier moyen) = total completed revenue / number of
  completed orders.
"""


def build_schema_doc(dialect: str = "sqlite") -> str:
    """The schema documentation for one SQL dialect."""
    if dialect not in _HEADER:
        raise ValueError(f"Unknown dialect: {dialect!r}")
    return (
        _HEADER[dialect] + _BODY.format(month_rules=_MONTH_RULES[dialect])
    ).strip()


# Default (SQLite) document, kept for backward compatibility.
SCHEMA_DOC = build_schema_doc("sqlite")
