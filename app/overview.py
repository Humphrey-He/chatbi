from datetime import timedelta

from sqlalchemy import text

from app.attribution import dimension_attribution
from app.db import engine
from data.generate import AS_OF_DATE


def _pct_change(current: float, previous: float) -> float | None:
    if not previous:
        return None
    return round(((current - previous) / previous) * 100.0, 2)


def get_overview() -> dict:
    recent_start = AS_OF_DATE - timedelta(days=7)
    prior_start = AS_OF_DATE - timedelta(days=14)
    end_date = AS_OF_DATE

    summary_sql = text(
        """
        SELECT
            SUM(quantity * unit_price_usd - refund_amount_usd) AS effective_gmv,
            COUNT(DISTINCT order_id) AS order_count,
            SUM(quantity * unit_price_usd - refund_amount_usd) / NULLIF(COUNT(DISTINCT order_id), 0) AS aov,
            100.0 * SUM(CASE WHEN delivery_days > 7 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0) AS late_delivery_rate
        FROM orders
        WHERE canceled = FALSE AND is_test = FALSE
          AND pay_date >= :start_date AND pay_date < :end_date
        """
    )

    daily_sql = text(
        """
        SELECT
            pay_date,
            SUM(quantity * unit_price_usd - refund_amount_usd) AS effective_gmv,
            COUNT(DISTINCT order_id) AS order_count,
            SUM(quantity * unit_price_usd - refund_amount_usd) / NULLIF(COUNT(DISTINCT order_id), 0) AS aov,
            100.0 * SUM(CASE WHEN delivery_days > 7 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0) AS late_delivery_rate
        FROM orders
        WHERE canceled = FALSE AND is_test = FALSE
          AND pay_date >= :start_date AND pay_date < :end_date
        GROUP BY pay_date
        ORDER BY pay_date ASC
        """
    )

    with engine.connect() as connection:
        curr_row = connection.execute(
            summary_sql,
            {"start_date": recent_start.isoformat(), "end_date": end_date.isoformat()},
        ).mappings().one()
        prev_row = connection.execute(
            summary_sql,
            {"start_date": prior_start.isoformat(), "end_date": recent_start.isoformat()},
        ).mappings().one()
        daily_rows = connection.execute(
            daily_sql,
            {"start_date": prior_start.isoformat(), "end_date": end_date.isoformat()},
        ).mappings().all()

    daily_trend = [
        {
            "date": str(row["pay_date"]),
            "effective_gmv": round(float(row["effective_gmv"] or 0.0), 2),
            "order_count": int(row["order_count"] or 0),
            "aov": round(float(row["aov"] or 0.0), 2),
            "late_delivery_rate": round(float(row["late_delivery_rate"] or 0.0), 2),
        }
        for row in daily_rows
    ]

    def build_kpi(key: str, label: str, unit: str, higher_is_better: bool = True) -> dict:
        curr_val = round(float(curr_row[key] or 0.0), 2)
        prev_val = round(float(prev_row[key] or 0.0), 2)
        if key == "order_count":
            curr_val = int(curr_row[key] or 0)
            prev_val = int(prev_row[key] or 0)
        delta = round(curr_val - prev_val, 2)
        return {
            "key": key,
            "label": label,
            "unit": unit,
            "current": curr_val,
            "previous": prev_val,
            "delta": delta,
            "delta_pct": _pct_change(float(curr_val), float(prev_val)),
            "higher_is_better": higher_is_better,
            "sparkline": [item[key] for item in daily_trend],
        }

    kpis = [
        build_kpi("effective_gmv", "有效 GMV", "usd", True),
        build_kpi("order_count", "有效订单量", "count", True),
        build_kpi("aov", "平均客单价", "usd", True),
        build_kpi("late_delivery_rate", "超 7 天妥投率", "pct", False),
    ]

    alerts = []
    channel_attr = dimension_attribution("为什么近7天妥投异常增加", "channel")
    top_late_channel = max(channel_attr["members"], key=lambda item: item["delta"], default=None)
    if top_late_channel and top_late_channel["delta"] > 5:
        alerts.append({
            "severity": "warning",
            "title": f"{top_late_channel['member']} 妥投延迟率上升 +{top_late_channel['delta']:.1f}pp",
            "detail": f"近 7 天达 {top_late_channel['current']:.1f}%（前 7 天 {top_late_channel['previous']:.1f}%），贡献率 {(top_late_channel['absolute_change_contribution'] * 100):.1f}%",
            "suggested_question": "为什么近7天妥投异常增加，按渠道归因",
        })

    site_attr = dimension_attribution("为什么近7天妥投异常增加", "site")
    top_late_site = max(site_attr["members"], key=lambda item: item["delta"], default=None)
    if top_late_site and top_late_site["delta"] > 5:
        alerts.append({
            "severity": "warning",
            "title": f"{top_late_site['member']} 站点妥投异常升高 +{top_late_site['delta']:.1f}pp",
            "detail": f"近 7 天超 7 天妥投率 {top_late_site['current']:.1f}%（前 7 天 {top_late_site['previous']:.1f}%）",
            "suggested_question": "为什么近7天妥投异常增加，按站点归因",
        })

    return {
        "as_of_date": end_date.isoformat(),
        "current_window": [recent_start.isoformat(), end_date.isoformat()],
        "previous_window": [prior_start.isoformat(), recent_start.isoformat()],
        "kpis": kpis,
        "daily_trend": daily_trend,
        "alerts": alerts,
    }
