# Demo metric definitions

- **Effective GMV (USD)**: sum of `quantity * unit_price_usd - refund_amount_usd` for paid rows, excluding canceled and test rows. This synthetic dataset is already USD-denominated.
- **Paid orders**: count of distinct `order_id` where `canceled = false` and `is_test = false`.
- **Average order value (AOV)**: Effective GMV divided by paid-order count. It is an order-level ratio, not an additive metric.
- **Late-delivery rate**: paid, non-canceled, non-test order lines with `delivery_days > 7`, divided by all eligible lines. The demo uses one row per order, so line and order counts coincide.
- **Attribution contribution**: for a requested metric, compare the current seven-day window with the preceding seven-day window. For a dimension member, contribution to the absolute total change is `abs(member_delta) / sum(abs(all_member_deltas))`. Positive and negative deltas remain separately visible.
- Dates are stored as calendar dates. The synthetic dataset is anchored to December 9, 2026, and "近7天" means December 2 inclusive through December 9 exclusive. Attribution compares the preceding seven-day window with the same fixed anchor. Demo source records are generated deterministically and are not business data.
- Synthetic seeding is opt-in. For PostgreSQL, provision a dedicated empty `chatbi_demo` database and a least-privilege user before configuring the connection.
