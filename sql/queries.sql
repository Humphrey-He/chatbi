-- Example PostgreSQL query against a dedicated synthetic demo database.
SELECT order_id, pay_date, site, platform, sku, channel, logistics_status,
       delivery_days, quantity, unit_price_usd, refund_amount_usd
FROM orders
WHERE pay_date >= '2026-01-01' AND pay_date < '2026-01-08'
LIMIT 100;
