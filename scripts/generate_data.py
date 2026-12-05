"""Generate the synthetic Moroccan sales database.

Deterministic: everything is driven by a single seeded RNG, so re-running
this script always produces exactly the same dataset — on either backend.

Usage:
    # SQLite (default; local dev and tests)
    python scripts/generate_data.py [--db data/sales.db] [--seed 42]

    # PostgreSQL (production): connect as the OWNER role — the script
    # drops and recreates the five sales tables in that database.
    python scripts/generate_data.py \
        --database-url postgresql://text2sql_owner@127.0.0.1:5432/text2sql
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

TABLES = ("categories", "products", "customers", "orders", "order_items")

SEED = 42

CATEGORIES = [
    "Électronique",
    "Électroménager",
    "Maison & Cuisine",
    "Mode & Accessoires",
    "Beauté & Bien-être",
    "Agroalimentaire",
    "Sport & Plein air",
    "Bureautique",
]

# (name, category, unit_price in MAD)
PRODUCTS = [
    ("Smartphone Android 128 Go", "Électronique", 2499.0),
    ("Écouteurs Bluetooth sans fil", "Électronique", 349.0),
    ("Montre connectée", "Électronique", 899.0),
    ("Tablette 10 pouces", "Électronique", 1899.0),
    ("Enceinte portable Bluetooth", "Électronique", 499.0),
    ("Réfrigérateur combiné 300 L", "Électroménager", 5499.0),
    ("Machine à laver 8 kg", "Électroménager", 4299.0),
    ("Four encastrable", "Électroménager", 3199.0),
    ("Aspirateur robot", "Électroménager", 2799.0),
    ("Climatiseur 12000 BTU", "Électroménager", 4999.0),
    ("Tajine en terre cuite traditionnel", "Maison & Cuisine", 129.0),
    ("Théière marocaine en inox 1 L", "Maison & Cuisine", 189.0),
    ("Service de verres à thé peints (x6)", "Maison & Cuisine", 149.0),
    ("Lampe en laiton ciselé", "Maison & Cuisine", 459.0),
    ("Tapis berbère 160x230 cm", "Maison & Cuisine", 1899.0),
    ("Babouches en cuir véritable", "Mode & Accessoires", 249.0),
    ("Caftan brodé main", "Mode & Accessoires", 1299.0),
    ("Sac en cuir de Fès", "Mode & Accessoires", 699.0),
    ("Ceinture en cuir tressé", "Mode & Accessoires", 179.0),
    ("Écharpe en soie", "Mode & Accessoires", 299.0),
    ("Huile d'argan pure 250 ml", "Beauté & Bien-être", 159.0),
    ("Savon noir beldi 500 g", "Beauté & Bien-être", 59.0),
    ("Eau de rose de Kelaât M'Gouna 250 ml", "Beauté & Bien-être", 79.0),
    ("Masque au rhassoul 300 g", "Beauté & Bien-être", 69.0),
    ("Huile de pépins de figue de barbarie 30 ml", "Beauté & Bien-être", 349.0),
    ("Dattes Medjool 1 kg", "Agroalimentaire", 119.0),
    ("Couscous fin 1 kg", "Agroalimentaire", 25.0),
    ("Safran de Taliouine 1 g", "Agroalimentaire", 99.0),
    ("Miel d'oranger 500 g", "Agroalimentaire", 139.0),
    ("Olives Beldi marinées 500 g", "Agroalimentaire", 45.0),
    ("Vélo VTT 27.5 pouces", "Sport & Plein air", 3499.0),
    ("Tapis de yoga antidérapant", "Sport & Plein air", 199.0),
    ("Haltères réglables 10 kg", "Sport & Plein air", 549.0),
    ("Sac à dos randonnée 40 L", "Sport & Plein air", 429.0),
    ("Chaussures de trail", "Sport & Plein air", 799.0),
    ("Chaise de bureau ergonomique", "Bureautique", 1199.0),
    ("Bureau compact 120 cm", "Bureautique", 1499.0),
    ("Lampe de bureau LED", "Bureautique", 229.0),
    ("Disque SSD externe 1 To", "Bureautique", 649.0),
    ("Sacoche ordinateur 15 pouces", "Bureautique", 349.0),
]

CITIES = [
    "Casablanca", "Rabat", "Marrakech", "Agadir", "Tanger", "Fès",
    "Meknès", "Oujda", "Kénitra", "Tétouan", "Mohammedia", "Laâyoune",
]
# Casablanca and Rabat dominate, like a real Moroccan customer base.
CITY_WEIGHTS = [26, 16, 11, 9, 8, 7, 5, 4, 4, 4, 3, 3]

FIRST_NAMES = [
    "Yasmine", "Omar", "Salma", "Youssef", "Khadija", "Mehdi", "Sara",
    "Hamza", "Nadia", "Karim", "Lina", "Amine", "Sofia", "Rachid",
    "Meryem", "Anas", "Zineb", "Ilyas", "Hajar", "Tariq", "Imane",
    "Bilal", "Nour", "Adam", "Rania", "Othmane", "Lamia", "Soufiane",
    "Chaimae", "Walid",
]
LAST_NAMES = [
    "Benali", "El Amrani", "Bennani", "Alaoui", "Chraïbi", "Haddad",
    "Benjelloun", "Mansouri", "Idrissi", "Tahiri", "Ouazzani", "Berrada",
    "Fassi", "Naciri", "Benomar", "El Fassi", "Rami", "Squalli",
    "Benbrahim", "El Khatib",
]

N_CUSTOMERS = 300
N_ORDERS = 1500

SCHEMA_SQL = """
CREATE TABLE categories (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE products (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    unit_price  REAL NOT NULL
);
CREATE TABLE customers (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    city    TEXT NOT NULL,
    segment TEXT NOT NULL CHECK (segment IN ('Particulier', 'Entreprise'))
);
CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date  TEXT NOT NULL,  -- ISO date YYYY-MM-DD
    status      TEXT NOT NULL CHECK (status IN ('completed', 'pending', 'cancelled'))
);
CREATE TABLE order_items (
    id         INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL,
    unit_price REAL NOT NULL  -- price actually charged for this line
);
"""

# Same schema for PostgreSQL; only the auto-increment syntax differs.
SCHEMA_SQL_PG = """
CREATE TABLE categories (
    id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE products (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    unit_price  REAL NOT NULL
);
CREATE TABLE customers (
    id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name    TEXT NOT NULL,
    city    TEXT NOT NULL,
    segment TEXT NOT NULL CHECK (segment IN ('Particulier', 'Entreprise'))
);
CREATE TABLE orders (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date  TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('completed', 'pending', 'cancelled'))
);
CREATE TABLE order_items (
    id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL,
    unit_price REAL NOT NULL
);
"""


def _statements(script: str) -> list[str]:
    return [s.strip() for s in script.split(";") if s.strip()]


def create_schema(conn, dialect: str = "sqlite") -> None:
    """Create the five tables. ``conn`` is a sqlite3 or psycopg
    connection; statements run one by one so both drivers accept them."""
    script = SCHEMA_SQL_PG if dialect == "postgresql" else SCHEMA_SQL
    for statement in _statements(script):
        conn.execute(statement)
    conn.commit()


def populate(
    conn,
    seed: int = SEED,
    n_customers: int = N_CUSTOMERS,
    n_orders: int = N_ORDERS,
    dialect: str = "sqlite",
) -> None:
    """Fill an empty (schema-created) database with synthetic rows.

    Works on sqlite3 and psycopg connections: only the placeholder style
    differs, and generated ids are read back with RETURNING (supported by
    both) instead of the driver-specific ``lastrowid``.
    """
    q = "%s" if dialect == "postgresql" else "?"
    rng = random.Random(seed)

    cat_ids = {}
    for name in CATEGORIES:
        cur = conn.execute(
            f"INSERT INTO categories (name) VALUES ({q}) RETURNING id", (name,)
        )
        cat_ids[name] = cur.fetchone()[0]

    product_ids = []
    for name, category, price in PRODUCTS:
        cur = conn.execute(
            f"INSERT INTO products (name, category_id, unit_price)"
            f" VALUES ({q}, {q}, {q}) RETURNING id",
            (name, cat_ids[category], price),
        )
        product_ids.append((cur.fetchone()[0], price))

    customer_ids = []
    for _ in range(n_customers):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        city = rng.choices(CITIES, weights=CITY_WEIGHTS, k=1)[0]
        segment = "Entreprise" if rng.random() < 0.20 else "Particulier"
        cur = conn.execute(
            f"INSERT INTO customers (name, city, segment)"
            f" VALUES ({q}, {q}, {q}) RETURNING id",
            (name, city, segment),
        )
        customer_ids.append(cur.fetchone()[0])

    start = date(2026, 1, 1)
    for _ in range(n_orders):
        customer_id = rng.choice(customer_ids)
        order_date = start + timedelta(days=rng.randrange(365))
        r = rng.random()
        status = "completed" if r < 0.90 else ("pending" if r < 0.95 else "cancelled")
        cur = conn.execute(
            f"INSERT INTO orders (customer_id, order_date, status)"
            f" VALUES ({q}, {q}, {q}) RETURNING id",
            (customer_id, order_date.isoformat(), status),
        )
        order_id = cur.fetchone()[0]
        n_items = rng.choices([1, 2, 3, 4, 5], weights=[30, 35, 20, 10, 5], k=1)[0]
        chosen = rng.sample(product_ids, k=min(n_items, len(product_ids)))
        for product_id, base_price in chosen:
            quantity = rng.choices([1, 2, 3, 4], weights=[60, 25, 10, 5], k=1)[0]
            charged = round(base_price * rng.uniform(0.95, 1.05), 2)
            conn.execute(
                f"INSERT INTO order_items (order_id, product_id, quantity, unit_price)"
                f" VALUES ({q}, {q}, {q}, {q})",
                (order_id, product_id, quantity, charged),
            )
    conn.commit()


def build_database(db_path: str | Path, seed: int = SEED) -> Path:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        create_schema(conn)
        populate(conn, seed=seed)
    finally:
        conn.close()
    return db_path


def build_pg_database(database_url: str, seed: int = SEED) -> dict[str, int]:
    """(Re)build the dataset in PostgreSQL: drop the five sales tables,
    recreate them and repopulate. Connect as a role that owns the tables
    (the owner role — never the agent's read-only role). Returns the
    per-table row counts."""
    import psycopg  # lazy: SQLite users don't need the driver

    with psycopg.connect(database_url) as conn:
        for table in reversed(TABLES):
            conn.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
        conn.commit()
        create_schema(conn, dialect="postgresql")
        populate(conn, seed=seed, dialect="postgresql")
        return {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in TABLES
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/sales.db")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--database-url",
        default=None,
        help="PostgreSQL URL of the target database (owner role). "
             "When given, the dataset is built there instead of SQLite.",
    )
    args = parser.parse_args()

    if args.database_url:
        counts = build_pg_database(args.database_url, seed=args.seed)
        print("Database written to PostgreSQL (tables dropped & recreated)")
        for table, n in counts.items():
            print(f"  {table:<12} {n} rows")
        return

    path = build_database(args.db, seed=args.seed)
    conn = sqlite3.connect(path)
    try:
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in TABLES
        }
    finally:
        conn.close()
    print(f"Database written to {path}")
    for table, n in counts.items():
        print(f"  {table:<12} {n} rows")


if __name__ == "__main__":
    main()
