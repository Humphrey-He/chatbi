from datetime import timedelta

from sqlalchemy import text

from app.db import engine
from app.sql_safety import validate_sql
from data.generate import AS_OF_DATE


DIMENSIONS = {"site": "站点", "channel": "渠道", "sku": "SKU", "platform": "平台", "logistics_status": "物流状态"}


def dimension_attribution(question: str, dimension: str = "site") -> dict:
    if dimension not in DIMENSIONS:
        raise ValueError(f"Unsupported attribution dimension: {dimension}")
    q = question.lower()
    if any(word in q for word in ["妥投", "物流", "延迟", "时效", "超7天", "超 7 天"]):
        metric = "late_delivery_rate"
        aggregate = "100.0 * SUM(CASE WHEN delivery_days > 7 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)"
        unit = "pct"
    elif any(word in q for word in ["客单", "平均订单金额", "aov"]):
        metric = "aov"
        aggregate = "SUM(quantity * unit_price_usd - refund_amount_usd) / NULLIF(COUNT(DISTINCT order_id), 0)"
        unit = "usd"
    else:
        metric = "effective_gmv"
        aggregate = "SUM(quantity * unit_price_usd - refund_amount_usd)"
        unit = "usd"

    sql = f"SELECT {dimension}, {aggregate} AS value FROM orders WHERE canceled = FALSE AND is_test = FALSE AND pay_date >= :start_date AND pay_date < :end_date GROUP BY {dimension}"
    checked = validate_sql(sql, engine.dialect.name)
    recent_start, recent_end = "近7天", "前7天"
    windows = {
        "recent": (AS_OF_DATE - timedelta(days=7), AS_OF_DATE),
        "prior": (AS_OF_DATE - timedelta(days=14), AS_OF_DATE - timedelta(days=7)),
    }
    with engine.connect() as connection:
        recent_rows = connection.execute(text(checked.sql), {"start_date": windows["recent"][0].isoformat(), "end_date": windows["recent"][1].isoformat()}).mappings()
        prior_rows = connection.execute(text(checked.sql), {"start_date": windows["prior"][0].isoformat(), "end_date": windows["prior"][1].isoformat()}).mappings()
        recent = {row[dimension]: float(row["value"] or 0) for row in recent_rows}
        prior = {row[dimension]: float(row["value"] or 0) for row in prior_rows}

    deltas = []
    for key in sorted(set(recent) | set(prior)):
        curr = round(recent.get(key, 0.0), 2)
        prev = round(prior.get(key, 0.0), 2)
        delta = round(curr - prev, 2)
        delta_pct = round(((curr - prev) / prev) * 100.0, 2) if prev else None
        deltas.append({
            "member": key,
            "current": curr,
            "previous": prev,
            "delta": delta,
            "delta_pct": delta_pct,
        })
    norm = sum(abs(row["delta"]) for row in deltas) or 1
    for row in deltas:
        row["absolute_change_contribution"] = round(abs(row["delta"]) / norm, 4)
    deltas.sort(key=lambda row: (-row["absolute_change_contribution"], row["member"]))
    evidence_sql = {"query_template": checked.sql, "current_window": [str(value) for value in windows["recent"]], "previous_window": [str(value) for value in windows["prior"]]}
    return {
        "metric": metric,
        "unit": unit,
        "dimension": dimension,
        "dimension_label": DIMENSIONS[dimension],
        "window_labels": {"current": recent_start, "previous": recent_end},
        "members": deltas,
        "evidence": evidence_sql,
        "ranking": "按 |current - previous| / sum(|all member deltas|) 降序。仅展示查询差值，不把贡献排名推断为因果关系。",
    }
