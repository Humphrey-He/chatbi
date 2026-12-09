-- Run only against an approved, dedicated, empty ChatBI demo database.
CREATE TABLE IF NOT EXISTS orders (
    order_id VARCHAR(32) PRIMARY KEY,
    order_date DATE NOT NULL,
    pay_date DATE NOT NULL,
    site VARCHAR(8) NOT NULL,
    platform VARCHAR(24) NOT NULL,
    sku VARCHAR(24) NOT NULL,
    channel VARCHAR(32) NOT NULL,
    logistics_status VARCHAR(24) NOT NULL,
    delivery_days INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price_usd NUMERIC(10, 2) NOT NULL,
    refund_amount_usd NUMERIC(10, 2) NOT NULL,
    canceled BOOLEAN NOT NULL,
    is_test BOOLEAN NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_pay_date_site ON orders (pay_date, site);
CREATE INDEX IF NOT EXISTS idx_orders_channel_pay_date ON orders (channel, pay_date);
CREATE INDEX IF NOT EXISTS idx_orders_sku_site ON orders (sku, site);
