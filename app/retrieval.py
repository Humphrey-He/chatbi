from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Document:
    kind: str
    title: str
    text: str
    keywords: tuple[str, ...]


DOCUMENTS = [
    Document("schema", "orders table", "orders: order_id, pay_date, site, platform, sku, channel, logistics_status, delivery_days, quantity, unit_price_usd, refund_amount_usd, canceled, is_test", ("订单", "gmv", "销售", "物流", "站点", "渠道", "平台", "sku", "妥投", "客单价")),
    Document("metric", "effective_gmv", "有效GMV = SUM(quantity * unit_price_usd - refund_amount_usd), paid rows only, excludes canceled and test rows. USD. Date uses pay_date.", ("gmv", "销售额", "成交额", "销售")),
    Document("metric", "late_delivery_rate", "Late delivery rate = count eligible orders with delivery_days > 7 / count eligible paid, non-canceled, non-test orders.", ("物流", "妥投", "延迟", "时效")),
    Document("metric", "aov", "AOV = effective GMV / eligible paid order count. This is a ratio, never summed.", ("客单价", "aov", "平均订单金额")),
    Document("fewshot", "weekly_gmv_by_site", "Question: 各站点近7天有效GMV。 SQL groups eligible orders by site and pay_date.", ("gmv", "站点", "近7天")),
    Document("fewshot", "late_delivery_by_channel", "Question: 各物流渠道超7天妥投订单数。 SQL counts eligible orders grouped by channel.", ("物流", "渠道", "妥投", "超7天")),
    Document("fewshot", "aov_by_sku", "Question: SKU客单价。 SQL divides eligible effective GMV by distinct eligible orders grouped by SKU.", ("客单价", "sku", "aov")),
    Document("fewshot", "gmv_by_platform", "Question: 各平台有效GMV。 SQL groups eligible order revenue by platform.", ("gmv", "平台", "销售")),
    Document("fewshot", "daily_trend_by_date", "Question: 近14天每日有效GMV走势。 SQL groups eligible orders by pay_date ordered chronologically.", ("趋势", "走势", "每日", "按天", "14天", "两周")),
    Document("fewshot", "late_delivery_attribution", "Question: 为什么近7天妥投异常增加。 SQL compares recent 7-day vs prior 7-day late_delivery_rate by site or channel.", ("为什么", "归因", "异常", "原因", "下钻")),
]


class RetrievalBackend(Protocol):
    def search(self, query: str, kind: str, limit: int = 3) -> list[dict]: ...


class LocalKeywordBackend:
    def search(self, query: str, kind: str, limit: int = 3) -> list[dict]:
        return _keyword_search(query, kind, limit)


def _keyword_search(query: str, kind: str, limit: int) -> list[dict]:
    terms = {term.lower() for term in query.replace("，", " ").replace("？", " ").split()}
    scored = []
    for document in DOCUMENTS:
        if document.kind != kind:
            continue
        matched = [key for key in document.keywords if key.lower() in query.lower() or key.lower() in terms]
        score = len(matched) / max(1, len(document.keywords))
        if score:
            scored.append((score, matched, document))
    scored.sort(key=lambda item: (-item[0], item[2].title))
    return [
        {
            "kind": doc.kind,
            "title": doc.title,
            "text": doc.text,
            "score": round(score, 3),
            "matched_keywords": matched,
        }
        for score, matched, doc in scored[:limit]
    ]


backend: RetrievalBackend = LocalKeywordBackend()


def retrieve(query: str, kind: str, limit: int = 3) -> list[dict]:
    return backend.search(query, kind, limit)
