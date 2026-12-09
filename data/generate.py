from datetime import date, timedelta
import random


AS_OF_DATE = date(2026, 12, 9)
DATASET_VERSION = "synthetic-chatbi-2026-12-09-v2"
ORDER_COUNT = 3600


def make_orders(days: int = 28, count: int = ORDER_COUNT) -> list[dict]:
    rng = random.Random(20261209)
    rows = []
    sites = ["US", "UK", "DE", "CA"]
    platforms = ["Amazon", "Shopify", "eBay"]
    skus = [f"SKU-{number:03d}" for number in range(1, 17)]
    channels = ["Air Express", "Ocean Saver", "Local Post", "Regional Courier"]
    for index in range(count):
        day_offset = rng.randrange(days)
        order_day = AS_OF_DATE - timedelta(days=day_offset + 1)
        site = sites[index % len(sites)]
        channel = channels[(index // 4 + day_offset // 5) % len(channels)]
        delay_bias = day_offset < 7 and (
            (site == "US" and channel == "Ocean Saver")
            or (site == "CA" and channel == "Regional Courier")
        )
        delivery_days = rng.randint(8, 13) if delay_bias and rng.random() < 0.68 else rng.randint(2, 9)
        rows.append({
            "order_id": f"ORD-{index + 1:06d}",
            "order_date": order_day,
            "pay_date": order_day,
            "site": site,
            "platform": platforms[index % len(platforms)],
            "sku": skus[(index // 2 + day_offset) % len(skus)],
            "channel": channel,
            "logistics_status": "delivered" if delivery_days <= 7 else "late",
            "delivery_days": delivery_days,
            "quantity": 1 + rng.randrange(3),
            "unit_price_usd": round(rng.uniform(18, 160), 2),
            "refund_amount_usd": 0 if rng.random() > 0.08 else round(rng.uniform(4, 30), 2),
            "canceled": rng.random() < 0.035,
            "is_test": rng.random() < 0.01,
        })
    return rows
