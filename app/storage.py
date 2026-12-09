from sqlalchemy import Boolean, Column, Date, Integer, MetaData, Numeric, String, Table, func, inspect, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.db import engine
from data.generate import DATASET_VERSION, make_orders


metadata = MetaData()
orders = Table(
    "orders", metadata,
    Column("order_id", String(32), primary_key=True),
    Column("order_date", Date, nullable=False),
    Column("pay_date", Date, nullable=False),
    Column("site", String(8), nullable=False),
    Column("platform", String(24), nullable=False),
    Column("sku", String(24), nullable=False),
    Column("channel", String(32), nullable=False),
    Column("logistics_status", String(24), nullable=False),
    Column("delivery_days", Integer, nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("unit_price_usd", Numeric(10, 2), nullable=False),
    Column("refund_amount_usd", Numeric(10, 2), nullable=False),
    Column("canceled", Boolean, nullable=False),
    Column("is_test", Boolean, nullable=False),
)


def initialize() -> dict:
    if engine.dialect.name == "sqlite":
        metadata.create_all(engine)
    existing = inspect(engine).get_table_names()
    if "orders" not in existing:
        return {"seeded": False, "reason": "orders table unavailable"}
    with engine.begin() as connection:
        count = connection.execute(select(func.count()).select_from(orders)).scalar_one()
        if count:
            return {"seeded": False, "reason": f"orders already contains {count} rows"}
        if not settings.allow_synthetic_seed:
            return {"seeded": False, "reason": "synthetic seed disabled; set ALLOW_SYNTHETIC_SEED=true to opt in"}
        rows = make_orders()
        dialect = engine.dialect.name
        insert = pg_insert if dialect == "postgresql" else sqlite_insert
        for start in range(0, len(rows), 50):
            statement = insert(orders).values(rows[start:start + 50])
            statement = statement.on_conflict_do_nothing(index_elements=["order_id"])
            connection.execute(statement)
        return {"seeded": True, "rows": len(rows), "dataset": DATASET_VERSION}
