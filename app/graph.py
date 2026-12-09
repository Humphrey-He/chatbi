import time
from datetime import date, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import text

from app import db
from app.attribution import DIMENSIONS as ATTR_DIMENSIONS, dimension_attribution
from app.llm import generate_sql
from app.retrieval import retrieve
from app.sql_safety import SQLRejected, validate_sql
from app.time_windows import parse_time_window
from data.generate import AS_OF_DATE


METRIC_LABELS = {
    "effective_gmv": "有效 GMV",
    "late_delivery_rate": "超 7 天妥投率",
    "aov": "平均客单价 (AOV)",
}

DIMENSION_LABELS = {
    "site": "站点",
    "channel": "渠道",
    "sku": "SKU",
    "platform": "平台",
    "logistics_status": "物流状态",
    "pay_date": "日期",
    "none": "总体",
}


class ChatState(TypedDict, total=False):
    question: str
    intent: str
    metric: str
    dimension: str
    dimension_override: str
    window_days: int
    window_range: list[str]
    window_label: str
    retrieval: dict
    ranked_context: list[dict]
    candidate_sql: str
    sql: str
    sql_source: str
    safety_notes: list[str]
    explain: list[dict]
    result: list[dict]
    retries: int
    repair_log: list[dict]
    trace: list[dict]
    attribution: dict | None
    insights: dict
    follow_ups: list[str]
    error: str
    answer: str
    status: str


def _append_trace(state: ChatState, step: str, label: str, status: str, started: float, detail: str) -> list[dict]:
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    return [
        *state.get("trace", []),
        {
            "step": step,
            "label": label,
            "status": status,
            "duration_ms": elapsed_ms,
            "detail": detail,
        },
    ]


def _format_metric(value: float, metric: str) -> str:
    if metric == "late_delivery_rate":
        return f"{value:.2f}%"
    return f"${value:,.2f}"


def _resolve_row_keys(rows: list[dict], dimension: str) -> tuple[str | None, str | None]:
    if not rows:
        return None, None
    sample = rows[0]
    keys = list(sample.keys())
    label_key = dimension if dimension in sample else next(
        (k for k in keys if not isinstance(sample[k], (int, float))),
        None,
    )
    if "value" in sample:
        value_key = "value"
    else:
        numeric_keys = [k for k in keys if k != label_key and isinstance(sample[k], (int, float))]
        preferred = [k for k in numeric_keys if any(tok in k.lower() for tok in ("rate", "pct", "gmv", "aov", "value", "amount"))]
        value_key = preferred[-1] if preferred else (numeric_keys[-1] if numeric_keys else None)
    return label_key, value_key


def parse_question(state: ChatState) -> dict:
    started = time.perf_counter()
    q = state["question"].lower()
    if any(term in q for term in ["订单数", "订单量", "订单数量", "单量"]):
        reason = "当前演示暂不支持订单数量指标。可以继续查询有效 GMV、平均客单价或超 7 天妥投率。"
        return {
            "status": "unsupported",
            "answer": reason,
            "trace": _append_trace(state, "parse", "意图与口径解析", "warn", started, reason),
        }

    metric = None
    if any(term in q for term in ["妥投", "物流", "延迟", "时效", "超7天", "超 7 天"]):
        metric = "late_delivery_rate"
    elif any(term in q for term in ["客单", "平均订单金额", "aov"]):
        metric = "aov"
    elif any(term in q for term in ["有效gmv", "gmv", "有效销售额", "销售额", "有效成交额", "成交额"]):
        metric = "effective_gmv"
    if metric is None:
        reason = "还无法识别要查询的指标。请指定有效 GMV、平均客单价或超 7 天妥投率。"
        return {
            "status": "unsupported",
            "answer": reason,
            "trace": _append_trace(state, "parse", "意图与口径解析", "warn", started, reason),
        }

    dimension = (
        "site" if any(term in q for term in ["站点", "国家", "美区", "美国", "德国", "英国", "加拿大"])
        else "channel" if any(term in q for term in ["渠道", "物流"])
        else "sku" if "sku" in q
        else "platform" if any(term in q for term in ["平台", "amazon", "shopify", "ebay"])
        else "pay_date" if any(term in q for term in ["趋势", "走势", "每日", "每天", "按天", "日均"])
        else "none"
    )
    dimension = state.get("dimension_override") or dimension
    if any(term in q for term in ["店铺", "商品", "产品", "品类"]):
        reason = "当前演示支持按站点、渠道、SKU、平台和日期查看。请改用其中一个维度后重试。"
        return {
            "status": "unsupported",
            "answer": reason,
            "trace": _append_trace(state, "parse", "意图与口径解析", "warn", started, reason),
        }

    intent = "attribution" if any(term in q for term in ["为什么", "归因", "原因", "下钻", "异常", "变慢"]) else "query"
    try:
        period = parse_time_window(q)
    except ValueError as error:
        reason = str(error)
        return {
            "status": "unsupported",
            "answer": reason,
            "trace": _append_trace(state, "parse", "意图与口径解析", "warn", started, reason),
        }
    detail = f"指标={METRIC_LABELS[metric]} · 维度={DIMENSION_LABELS[dimension]} · 窗口={period['window_label']} · 意图={intent}"
    return {
        "intent": intent,
        "metric": metric,
        "dimension": dimension,
        **period,
        "trace": _append_trace(state, "parse", "意图与口径解析", "ok", started, detail),
    }


def route_after_parse(state: ChatState) -> str:
    return "interpret" if state.get("status") == "unsupported" else "recall"


def recall(state: ChatState) -> dict:
    started = time.perf_counter()
    q = state["question"]
    retrieval = {
        kind: retrieve(q, kind)
        for kind in ["schema", "metric", "fewshot"]
    }
    total_hits = sum(len(hits) for hits in retrieval.values())
    detail = f"召回 Schema {len(retrieval['schema'])} / 口径 {len(retrieval['metric'])} / 示例 {len(retrieval['fewshot'])}（共 {total_hits} 条）"
    return {
        "retrieval": retrieval,
        "trace": _append_trace(state, "recall", "知识与口径召回", "ok", started, detail),
    }


def rerank(state: ChatState) -> dict:
    started = time.perf_counter()
    ranked = []
    for kind, hits in state.get("retrieval", {}).items():
        ranked.extend(hits)
    ranked.sort(key=lambda hit: (-hit["score"], hit["kind"], hit["title"]))
    top_ranked = ranked[:6]
    top_title = top_ranked[0]["title"] if top_ranked else "无命中"
    detail = f"保留 Top {len(top_ranked)} 上下文，首选 {top_title}"
    return {
        "ranked_context": top_ranked,
        "trace": _append_trace(state, "rerank", "证据相关性重排", "ok", started, detail),
    }


def make_candidate(state: ChatState) -> str:
    metric, dimension = state["metric"], state["dimension"]
    window_range = state.get("window_range", [])
    if len(window_range) == 2:
        window_start, window_end = window_range
    else:
        window_days = state.get("window_days", 7)
        window_start = (AS_OF_DATE - timedelta(days=window_days)).isoformat()
        window_end = AS_OF_DATE.isoformat()
    window = f"pay_date >= '{window_start}' AND pay_date < '{window_end}'"
    eligible = "canceled = FALSE AND is_test = FALSE"
    if dimension == "pay_date":
        group = " GROUP BY pay_date ORDER BY pay_date ASC"
    elif dimension != "none":
        group = f" GROUP BY {dimension} ORDER BY value DESC"
    else:
        group = ""
    selection = {
        "effective_gmv": "SUM(quantity * unit_price_usd - refund_amount_usd) AS value",
        "late_delivery_rate": "100.0 * SUM(CASE WHEN delivery_days > 7 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0) AS value",
        "aov": "SUM(quantity * unit_price_usd - refund_amount_usd) / NULLIF(COUNT(DISTINCT order_id), 0) AS value",
    }[metric]
    return f"SELECT {dimension + ', ' if dimension != 'none' else ''}{selection} FROM orders WHERE {window} AND {eligible}{group} LIMIT 100"


def generate(state: ChatState) -> dict:
    started = time.perf_counter()
    fallback = make_candidate(state)
    sql, source = generate_sql(state["question"], fallback, state.get("error", ""), db.engine.dialect.name)
    return {
        "candidate_sql": fallback,
        "sql": sql,
        "sql_source": source,
        "trace": _append_trace(state, "generate", "SQL 生成", "ok", started, source),
    }


def preflight(state: ChatState) -> dict:
    started = time.perf_counter()
    try:
        checked = validate_sql(state["sql"], db.engine.dialect.name)
        with db.engine.connect() as connection:
            prefix = "EXPLAIN QUERY PLAN " if db.engine.dialect.name == "sqlite" else "EXPLAIN "
            rows = connection.execute(text(prefix + checked.sql)).mappings().all()
        plan_rows = [dict(row) for row in rows]
        notes_text = f" · {'; '.join(checked.notes)}" if checked.notes else ""
        detail = f"AST 只读白名单通过，EXPLAIN 返回 {len(plan_rows)} 步计划{notes_text}"
        return {
            "sql": checked.sql,
            "safety_notes": checked.notes,
            "explain": plan_rows,
            "status": "ready",
            "error": "",
            "trace": _append_trace(state, "preflight", "AST 安全校验与 EXPLAIN", "ok", started, detail),
        }
    except Exception as error:
        retries = state.get("retries", 0)
        status = "repair" if retries < 3 else "failed"
        update = {
            "error": str(error),
            "status": status,
            "trace": _append_trace(state, "preflight", "AST 安全校验与 EXPLAIN", "warn" if status == "repair" else "error", started, f"{type(error).__name__}: {error}"),
        }
        if retries >= 3:
            update["repair_log"] = [*state.get("repair_log", []), {"round": retries, "phase": "final_failure", "reason": f"{type(error).__name__}: {error}"}]
        return update


def execute(state: ChatState) -> dict:
    started = time.perf_counter()
    try:
        rows = db.fetch_all(state["sql"])
        return {
            "result": rows,
            "status": "ok",
            "error": "",
            "trace": _append_trace(state, "execute", "只读 SQL 执行", "ok", started, f"查询成功，返回 {len(rows)} 行结果"),
        }
    except Exception as error:  # surfaced into a bounded, auditable repair loop
        retries = state.get("retries", 0)
        status = "repair" if retries < 3 else "failed"
        update = {
            "error": str(error),
            "status": status,
            "trace": _append_trace(state, "execute", "只读 SQL 执行", "warn" if status == "repair" else "error", started, f"{type(error).__name__}: {error}"),
        }
        if retries >= 3:
            update["repair_log"] = [*state.get("repair_log", []), {"round": retries, "phase": "final_failure", "reason": f"{type(error).__name__}: {error}"}]
        return update


def repair(state: ChatState) -> dict:
    started = time.perf_counter()
    replacement, source = generate_sql(state["question"], state["candidate_sql"], state.get("error", ""), db.engine.dialect.name)
    attempt = state.get("retries", 0) + 1
    reason = state.get("error", "unknown error")
    log = [*state.get("repair_log", []), {"round": attempt, "phase": "repair", "reason": reason}]
    return {
        "retries": attempt,
        "repair_log": log,
        "sql": replacement,
        "sql_source": source,
        "trace": _append_trace(state, "repair", f"自动修复（第 {attempt} 轮）", "warn", started, reason),
    }


def _build_follow_ups(metric: str, dimension: str, intent: str) -> list[str]:
    suggestions = []
    if metric == "effective_gmv":
        if dimension != "pay_date":
            suggestions.append("近14天每日有效GMV走势")
        if dimension != "platform":
            suggestions.append("按平台统计近7天有效GMV")
        if dimension != "site":
            suggestions.append("近7天各站点有效GMV")
        suggestions.append("近7天各渠道妥投超7天比例")
    elif metric == "late_delivery_rate":
        if intent != "attribution":
            target_dim = "渠道" if dimension == "site" else "站点"
            suggestions.append(f"为什么近7天妥投异常增加，按{target_dim}归因")
        if dimension != "pay_date":
            suggestions.append("近14天每日妥投延迟率趋势")
        if dimension != "channel":
            suggestions.append("近7天各渠道妥投超7天比例")
        if dimension != "sku":
            suggestions.append("近7天SKU超7天妥投率")
    else:
        if dimension != "site":
            suggestions.append("按站点统计近7天平均订单金额")
        if dimension != "sku":
            suggestions.append("近7天各SKU客单价")
        suggestions.append("近14天每日有效GMV走势")
    return suggestions[:3]


def explain(state: ChatState) -> dict:
    started = time.perf_counter()
    rows = state.get("result", [])
    if state.get("status") == "unsupported":
        return {
            "answer": state.get("answer", "当前问题超出本地演示支持范围。"),
            "status": "unsupported",
            "insights": {},
            "follow_ups": _build_follow_ups("effective_gmv", "none", "query"),
            "trace": _append_trace(state, "interpret", "口径补充提示", "warn", started, "等待用户提供受支持的指标或维度"),
        }

    metric = state["metric"]
    dimension = state["dimension"]
    window_days = state.get("window_days", 7)
    query_window_range = state.get("window_range", [])
    window_range = query_window_range
    if len(query_window_range) == 2:
        last_included_day = date.fromisoformat(query_window_range[1]) - timedelta(days=1)
        window_range = [query_window_range[0], last_included_day.isoformat()]
    window_label = state.get("window_label", f"近{window_days}天")
    window_text = f"{window_range[0]} 至 {window_range[1]}" if len(window_range) == 2 else window_label

    if state.get("status") != "ok":
        return {
            "answer": "查询未能在 3 轮修复内完成。",
            "status": "failed",
            "insights": {},
            "follow_ups": ["近7天各站点有效GMV", "近7天各渠道妥投超7天比例"],
            "trace": _append_trace(state, "interpret", "结果解读", "error", started, "达到 3 轮修复上限，返回审计日志"),
        }

    attribution_data = None
    if state.get("intent") == "attribution" and dimension in ATTR_DIMENSIONS:
        attr_dim = dimension
        try:
            attribution_data = dimension_attribution(state["question"], attr_dim, {
                "window_days": window_days,
                "window_range": query_window_range,
                "window_label": window_label,
            })
        except Exception:
            attribution_data = None

    insights: dict = {
        "row_count": len(rows),
        "window_days": window_days,
        "window_range": window_range,
    }

    label_key, value_key = _resolve_row_keys(rows, dimension)
    if not rows or not value_key:
        answer = f"在 {window_text} 口径下未查询到匹配记录。"
    elif dimension == "none" or not label_key:
        val = float(rows[0].get(value_key) or 0.0)
        insights["total"] = round(val, 2)
        answer = f"{window_label}（{window_text}）总体{METRIC_LABELS[metric]}为 {_format_metric(val, metric)}。"
    elif dimension == "pay_date":
        values = [float(row.get(value_key) or 0.0) for row in rows]
        peak_row = max(rows, key=lambda r: float(r.get(value_key) or 0.0))
        low_row = min(rows, key=lambda r: float(r.get(value_key) or 0.0))
        first_val, last_val = values[0], values[-1]
        avg_val = sum(values) / len(values)
        insights.update({
            "peak": {"label": str(peak_row[label_key]), "value": round(float(peak_row[value_key]), 2)},
            "low": {"label": str(low_row[label_key]), "value": round(float(low_row[value_key]), 2)},
            "average": round(avg_val, 2),
        })
        trend_word = "上升" if last_val >= first_val else "回落"
        answer = (
            f"{window_label}（{window_text}）共 {len(rows)} 个交易日，{METRIC_LABELS[metric]}日均 {_format_metric(avg_val, metric)}，"
            f"峰值出现在 {peak_row[label_key]}（{_format_metric(float(peak_row[value_key]), metric)}），"
            f"期末较期初呈{trend_word}态势。"
        )
    else:
        ordered = sorted(rows, key=lambda r: float(r.get(value_key) or 0.0), reverse=True)
        values = [float(row.get(value_key) or 0.0) for row in ordered]
        top_row = ordered[0]
        bottom_row = ordered[-1]
        top_val = float(top_row.get(value_key) or 0.0)
        bottom_val = float(bottom_row.get(value_key) or 0.0)
        top_label = str(top_row.get(label_key, ""))
        bottom_label = str(bottom_row.get(label_key, ""))
        total_val = sum(values)
        insights.update({
            "top": {"label": top_label, "value": round(top_val, 2)},
            "bottom": {"label": bottom_label, "value": round(bottom_val, 2)},
            "spread": round(top_val - bottom_val, 2),
        })
        if metric == "effective_gmv":
            share = (top_val / total_val * 100.0) if total_val else 0.0
            insights["total"] = round(total_val, 2)
            insights["top_share"] = round(share, 1)
            answer = (
                f"{window_label}（{window_text}）合计有效 GMV 为 {_format_metric(total_val, metric)}。"
                f"其中 {top_label} 表现最高，达 {_format_metric(top_val, metric)}（占比 {share:.1f}%），"
                f"最低为 {bottom_label}（{_format_metric(bottom_val, metric)}）。"
            )
        elif metric == "late_delivery_rate":
            avg_val = total_val / len(values)
            insights["average"] = round(avg_val, 2)
            answer = (
                f"{window_label}按{DIMENSION_LABELS[dimension]}统计，{top_label} 超 7 天妥投率最高（{_format_metric(top_val, metric)}），"
                f"较最低项 {bottom_label}（{_format_metric(bottom_val, metric)}）高出 {top_val - bottom_val:.2f} 个百分点。"
            )
        else:
            avg_val = total_val / len(values)
            insights["average"] = round(avg_val, 2)
            answer = (
                f"{window_label}按{DIMENSION_LABELS[dimension]}统计，{top_label} 客单价最高（{_format_metric(top_val, metric)}），"
                f"{bottom_label} 最低（{_format_metric(bottom_val, metric)}），分组均值 {_format_metric(avg_val, metric)}。"
            )

    if attribution_data and attribution_data.get("members"):
        lead = attribution_data["members"][0]
        direction = "上升" if lead["delta"] >= 0 else "下降"
        unit_suffix = "pp" if attribution_data.get("unit") == "pct" else " USD"
        window_labels = attribution_data["window_labels"]
        answer += (
            f" 已同步执行{window_labels['current']}对比{window_labels['previous']}{attribution_data['dimension_label']}归因："
            f"{lead['member']} 变化最大（{direction} {abs(lead['delta']):.2f}{unit_suffix}，变化贡献占比 {lead['absolute_change_contribution'] * 100:.1f}%）。"
        )

    follow_ups = _build_follow_ups(metric, dimension, state.get("intent", "query"))
    trace_detail = "生成业务洞察与追问建议" + ("，并同步完成环比归因" if attribution_data else "")
    return {
        "answer": answer,
        "status": "ok",
        "window_range": window_range,
        "attribution": attribution_data,
        "insights": insights,
        "follow_ups": follow_ups,
        "trace": _append_trace(state, "interpret", "业务洞察与归因解读", "ok", started, trace_detail),
    }


def route_after_execute(state: ChatState) -> str:
    return "repair" if state.get("status") == "repair" else "explain"


def route_after_preflight(state: ChatState) -> str:
    return "repair" if state.get("status") == "repair" else "execute" if state.get("status") == "ready" else "interpret"


builder = StateGraph(ChatState)
builder.add_node("parse", parse_question)
builder.add_node("recall", recall)
builder.add_node("rerank", rerank)
builder.add_node("generate", generate)
builder.add_node("preflight", preflight)
builder.add_node("execute", execute)
builder.add_node("repair", repair)
builder.add_node("interpret", explain)
builder.add_edge(START, "parse")
builder.add_conditional_edges("parse", route_after_parse, {"interpret": "interpret", "recall": "recall"})
builder.add_edge("recall", "rerank")
builder.add_edge("rerank", "generate")
builder.add_edge("generate", "preflight")
builder.add_conditional_edges("preflight", route_after_preflight, {"repair": "repair", "execute": "execute", "interpret": "interpret"})
builder.add_conditional_edges("execute", route_after_execute, {"repair": "repair", "explain": "interpret"})
builder.add_edge("repair", "preflight")
builder.add_edge("interpret", END)
chat_graph = builder.compile()


def run_question(question: str, dimension_override: str | None = None) -> dict:
    if dimension_override is not None and dimension_override not in DIMENSION_LABELS:
        raise ValueError(f"Unsupported query dimension: {dimension_override}")
    state: ChatState = {"question": question, "retries": 0, "repair_log": [], "trace": []}
    if dimension_override is not None:
        state["dimension_override"] = dimension_override
    return chat_graph.invoke(state)
