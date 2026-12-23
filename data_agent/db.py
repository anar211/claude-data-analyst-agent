"""Demo database: a small synthetic online shop.

The data is generated with a fixed random seed, so every run produces the same
numbers. It is fake data made for demos and tests, not real business data.
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE customers (
    customer_id   INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    city          TEXT NOT NULL,
    segment       TEXT NOT NULL CHECK (segment IN ('B2C', 'B2B')),
    signup_date   DATE NOT NULL
);
CREATE TABLE products (
    product_id    INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL,
    unit_price    REAL NOT NULL,
    unit_cost     REAL NOT NULL
);
CREATE TABLE orders (
    order_id      INTEGER PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(customer_id),
    order_date    DATE NOT NULL,
    channel       TEXT NOT NULL CHECK (channel IN ('web', 'mobile', 'marketplace')),
    status        TEXT NOT NULL CHECK (status IN ('completed', 'returned', 'cancelled'))
);
CREATE TABLE order_items (
    order_id      INTEGER NOT NULL REFERENCES orders(order_id),
    product_id    INTEGER NOT NULL REFERENCES products(product_id),
    quantity      INTEGER NOT NULL,
    discount      REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (order_id, product_id)
);
CREATE INDEX idx_orders_date ON orders(order_date);
CREATE INDEX idx_orders_customer ON orders(customer_id);
"""

CITIES = ["Baku", "Riga", "Tbilisi", "Almaty", "Tashkent", "Istanbul", "Warsaw", "Vilnius"]
FIRST = ["Aylin", "Murad", "Leyla", "Elvin", "Nigar", "Rauf", "Anna", "Janis", "Ilze", "Timur",
         "Sabina", "Orhan", "Dana", "Mark", "Eva", "Kamran"]
LAST = ["Aliyev", "Mammadova", "Berzins", "Kalnina", "Ivanov", "Petrova", "Kaya", "Nowak",
        "Hasanov", "Ozols"]
CATALOG = {
    "Electronics": [("Wireless Earbuds", 59), ("Smart Watch", 149), ("USB-C Hub", 39),
                    ("Mechanical Keyboard", 89), ("4K Monitor", 329)],
    "Home": [("Coffee Grinder", 45), ("Air Purifier", 179), ("LED Desk Lamp", 29),
             ("Cast Iron Pan", 49)],
    "Sports": [("Yoga Mat", 25), ("Running Shoes", 99), ("Fitness Tracker", 69),
               ("Water Bottle", 15)],
    "Books": [("Python for Data Analysis", 42), ("Designing ML Systems", 48),
              ("SQL Cookbook", 39)],
}


def build_demo_db(path: str | Path, *, seed: int = 42, n_customers: int = 600,
                  n_orders: int = 6000, start: date = date(2025, 1, 1),
                  days: int = 700) -> Path:
    """Create (or overwrite) the demo SQLite database and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    rng = random.Random(seed)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)

    customers = []
    for cid in range(1, n_customers + 1):
        signup = start + timedelta(days=rng.randint(0, days - 60))
        customers.append((cid, f"{rng.choice(FIRST)} {rng.choice(LAST)}", rng.choice(CITIES),
                          "B2B" if rng.random() < 0.15 else "B2C", signup.isoformat()))
    con.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", customers)

    products, pid = [], 1
    for category, items in CATALOG.items():
        for name, price in items:
            margin = rng.uniform(0.25, 0.55)
            products.append((pid, name, category, float(price), round(price * (1 - margin), 2)))
            pid += 1
    con.executemany("INSERT INTO products VALUES (?,?,?,?,?)", products)

    items = []
    for oid in range(1, n_orders + 1):
        cust = rng.choice(customers)
        signup = date.fromisoformat(cust[4])
        # growth trend + weekly seasonality: later dates are a bit more likely
        offset = int((rng.random() ** 0.8) * (start + timedelta(days=days) - signup).days)
        order_date = signup + timedelta(days=max(offset, 0))
        channel = rng.choices(["web", "mobile", "marketplace"], weights=[5, 3, 2])[0]
        status = rng.choices(["completed", "returned", "cancelled"], weights=[88, 7, 5])[0]
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                    (oid, cust[0], order_date.isoformat(), channel, status))
        for product in rng.sample(products, k=rng.choices([1, 2, 3], weights=[6, 3, 1])[0]):
            qty = rng.choices([1, 2, 3, 5], weights=[70, 20, 7, 3])[0]
            qty *= 4 if cust[3] == "B2B" else 1
            discount = rng.choice([0, 0, 0, 0.05, 0.1, 0.15])
            items.append((oid, product[0], qty, discount))
    con.executemany("INSERT INTO order_items VALUES (?,?,?,?)", items)
    con.commit()
    con.close()
    return path


def ensure_demo_db(path: str | Path) -> Path:
    path = Path(path)
    if not path.exists():
        build_demo_db(path)
    return path


if __name__ == "__main__":  # python -m data_agent.db
    print(f"Demo database written to {build_demo_db('data/shop.db')}")
