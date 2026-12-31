"""Sample data for ``report-builder init``: a made-up chain of tea shops."""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .dates import month_start

STORES = [  # id, name, city, monthly target in rupees, average orders a day
    (1, "Connaught Place", "Delhi", 180000, 34),
    (2, "Bandra West", "Mumbai", 200000, 38),
    (3, "Indiranagar", "Bengaluru", 170000, 33),
    (4, "FC Road", "Pune", 120000, 21),
    (5, "MI Road", "Jaipur", 75000, 16),
]
PRODUCTS = [  # id, name, category, price in rupees, how often it is ordered
    (1, "Masala chai", "Tea", 40, 30),
    (2, "Ginger chai", "Tea", 45, 18),
    (3, "Kashmiri kahwa", "Tea", 90, 7),
    (4, "Filter coffee", "Coffee", 60, 14),
    (5, "Cold coffee", "Coffee", 140, 8),
    (6, "Samosa", "Snacks", 30, 20),
    (7, "Bun maska", "Snacks", 55, 14),
    (8, "Vada pav", "Snacks", 45, 12),
    (9, "Paneer roll", "Snacks", 130, 8),
    (10, "Gift tin, 250 g", "Packs", 450, 2),
]
SCHEMA = """
CREATE TABLE stores (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT NOT NULL, monthly_target INTEGER NOT NULL
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, price INTEGER NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES stores (id),
    ordered_on TEXT NOT NULL, payment TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE order_items (
    order_id INTEGER NOT NULL REFERENCES orders (id),
    product_id INTEGER NOT NULL REFERENCES products (id),
    quantity INTEGER NOT NULL, unit_price INTEGER NOT NULL,
    PRIMARY KEY (order_id, product_id)
);
CREATE INDEX orders_by_day ON orders (ordered_on);
"""


def create(path: Path, today: date, months: int = 4) -> None:
    """Write a database that covers the last few whole months and the current one up to today.

    The same date always gives the same data.
    """
    first = month_start(today)
    for _ in range(months):
        first = month_start(first - timedelta(days=1))
    chance = random.Random(2026)
    weights = [p[4] for p in PRODUCTS]
    orders, items = [], []
    order_id, day = 1000, first
    while day <= today:
        for store in STORES:
            busy = 1.3 if day.weekday() >= 5 else 1.0
            for _ in range(round(store[4] * busy * (0.8 + 0.4 * chance.random()))):
                order_id += 1
                payment = "UPI" if chance.random() < 0.72 else pick(chance, ["Card", "Cash"])
                status = "refunded" if chance.random() < 0.015 else "paid"
                orders.append((order_id, store[0], day.isoformat(), payment, status))
                basket: dict[int, int] = {}
                for _ in range(1 + int(chance.random() * 4)):
                    product = weighted(chance, weights)
                    basket[product] = basket.get(product, 0) + 1
                items += [
                    (order_id, PRODUCTS[p][0], quantity, PRODUCTS[p][3])
                    for p, quantity in sorted(basket.items())
                ]
        day += timedelta(days=1)

    db = sqlite3.connect(path)
    with db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO stores VALUES (?, ?, ?, ?)", [s[:4] for s in STORES])
        db.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", [p[:4] for p in PRODUCTS])
        db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", orders)
        db.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?)", items)
    db.close()


# Only random() is promised to give the same numbers in every Python version, so build on that.
def pick(chance: random.Random, options: list[str]) -> str:
    return options[int(chance.random() * len(options))]


def weighted(chance: random.Random, weights: list[int]) -> int:
    point = chance.random() * sum(weights)
    for index, weight in enumerate(weights):
        point -= weight
        if point < 0:
            return index
    return len(weights) - 1
