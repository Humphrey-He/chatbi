from datetime import date, timedelta

from sqlalchemy import text

from app.db import engine
from app.sql_safety import validate_sql
from app.time_windows import parse_time_window


DIMENSIONS = {"site": "站点", "channel": "渠道", "sku": "SKU", "platform": "平台", "logistics_status": "物流状态"}


def dimension_attribution(question: str, dimension: str = "site", period: dict | None = None) -> dict:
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
    elif any(word in q for word in ["有效gmv", "gmv", "有效销售额", "销售额", "有效成交额", "成交额"]):
        metric = "effective_gmv"
        aggregate = "SUM(quantity * unit_price_usd - refund_amount_usd)"
        unit = "usd"
    else:
        raise ValueError("无法识别归因指标。请指定有效 GMV、平均客单价或超 7 天妥投率。")

    sql = f"SELECT {dimension}, {aggregate} AS value FROM orders WHERE canceled = FALSE AND is_test = FALSE AND pay_date >= :start_date AND pay_date < :end_date GROUP BY {dimension}"
    checked = validate_sql(sql, engine.dialect.name)
    period = period or parse_time_window(question)
    recent_start = date.fromisoformat(period["window_range"][0])
    recent_end = date.fromisoformat(period["window_range"][1])
    window_days = period["window_days"]
    windows = {
        "recent": (recent_start, recent_end),
        "prior": (recent_start - timedelta(days=window_days), recent_start),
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
    evidence_sql = {
        "query_template": checked.sql,
        "current_window": [str(value) for value in windows["recent"]],
        "previous_window": [str(value) for value in windows["prior"]],
    }
    return {
        "metric": metric,
        "unit": unit,
        "dimension": dimension,
        "dimension_label": DIMENSIONS[dimension],
        "window_labels": {
            "current": period["window_label"],
            "previous": f"前{window_days}天",
        },
        "members": deltas,
        "evidence": evidence_sql,
        "ranking": "按 |current - previous| / sum(|all member deltas|) 降序。仅展示查询差值，不把贡献排名推断为因果关系。",
    }
