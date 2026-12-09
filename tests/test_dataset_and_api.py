import pytest
from fastapi.testclient import TestClient

import app.graph as graph
from app.api import app
from app.attribution import dimension_attribution
from app.config import settings
from app.storage import initialize
from app.time_windows import parse_time_window
from data.generate import AS_OF_DATE, ORDER_COUNT, make_orders


@pytest.fixture(scope="session", autouse=True)
def initialize_synthetic_database():
    previous_seed_setting = settings.allow_synthetic_seed
    settings.allow_synthetic_seed = True
    initialize()
    yield
    settings.allow_synthetic_seed = previous_seed_setting


def test_synthetic_dataset_is_deterministic_and_covers_dimensions():
    rows = make_orders()
    assert len(rows) == ORDER_COUNT
    assert rows == make_orders()
    assert {row["site"] for row in rows} == {"US", "UK", "DE", "CA"}
    assert {row["platform"] for row in rows} == {"Amazon", "Shopify", "eBay"}
    assert len({row["sku"] for row in rows}) == 16
    assert {row["channel"] for row in rows} == {"Air Express", "Ocean Saver", "Local Post", "Regional Courier"}
    assert max(row["pay_date"] for row in rows) < AS_OF_DATE


@pytest.mark.parametrize("question, metric, dimension", [
    ("按平台统计近7天有效GMV", "effective_gmv", "platform"),
    ("按站点统计近7天平均订单金额", "aov", "site"),
    ("近7天SKU超7天妥投率", "late_delivery_rate", "sku"),
    ("近7天所有平台超7天妥投比例", "late_delivery_rate", "platform"),
])
def test_question_parser_handles_expanded_metric_and_dimension_aliases(question, metric, dimension):
    parsed = graph.parse_question({"question": question})
    assert parsed["metric"] == metric
    assert parsed["dimension"] == dimension


def test_question_parser_uses_explicit_arabic_day_count():
    parsed = graph.parse_question({"question": "近3天各站点有效GMV"})

    assert parsed["window_days"] == 3
    assert parsed["window_range"] == ["2026-12-06", "2026-12-09"]


def test_recommended_delivery_slowdown_question_matches_its_attribution_intent():
    parsed = graph.parse_question({"question": "最近一周，哪些物流渠道送达变慢了？"})

    assert parsed["metric"] == "late_delivery_rate"
    assert parsed["dimension"] == "channel"
    assert parsed["intent"] == "attribution"
    assert parsed["window_days"] == 7


@pytest.mark.parametrize("question", ["近3天各站点有效GMV", "最近3天各站点有效GMV", "过去3天各站点有效GMV", "近三天各站点有效GMV", "近3日各站点有效GMV"])
def test_question_parser_handles_common_three_day_phrasings(question):
    parsed = graph.parse_question({"question": question})
    assert parsed["window_days"] == 3
    assert parsed["window_range"] == ["2026-12-06", "2026-12-09"]


def test_calendar_month_uses_month_start_not_rolling_days():
    period = parse_time_window("本月各站点有效GMV")

    assert period == {
        "window_days": 8,
        "window_range": ["2026-12-01", "2026-12-09"],
        "window_label": "本月",
    }


def test_attribution_contributions_are_ranked_and_normalized():
    result = dimension_attribution("为什么近7天妥投异常增加", "channel")
    contributions = [item["absolute_change_contribution"] for item in result["members"]]
    assert result["metric"] == "late_delivery_rate"
    assert result["dimension"] == "channel"
    assert contributions == sorted(contributions, reverse=True)
    assert sum(contributions) == pytest.approx(1.0, abs=0.001)
    assert result["evidence"]["current_window"] == ["2026-12-02", "2026-12-09"]


def test_attribution_uses_requested_three_day_period():
    result = dimension_attribution("近3天各渠道妥投率，按渠道归因", "channel")

    assert result["window_labels"] == {"current": "近3天", "previous": "前3天"}
    assert result["evidence"]["current_window"] == ["2026-12-06", "2026-12-09"]
    assert result["evidence"]["previous_window"] == ["2026-12-03", "2026-12-06"]


def test_attribution_rejects_unrecognized_metrics():
    with pytest.raises(ValueError, match="无法识别归因指标"):
        dimension_attribution("近7天各店铺订单数", "site")


def test_api_runs_question_without_external_model(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        health = client.get("/health")
        response = client.post("/ask", json={"question": "近7天各站点有效GMV"})

    assert health.status_code == 200
    assert health.json()["orders"] == ORDER_COUNT
    assert response.status_code == 200
    body = response.json()
    assert body["metric"] == "effective_gmv"
    assert body["rows"]
    assert body["sql_source"] == "Deterministic API test"
    assert len(body["trace"]) >= 6
    assert body["follow_ups"]


def test_api_uses_requested_three_day_window_in_sql_and_answer(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "近3天各站点有效GMV"})

    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 3
    assert body["window_range"] == ["2026-12-06", "2026-12-08"]
    assert body["window_label"] == "近3天"
    assert "pay_date >= '2026-12-06' AND pay_date < '2026-12-09'" in body["sql"]
    assert body["answer"].startswith("近3天（2026-12-06 至 2026-12-08）")
    assert "近 7 天" not in body["answer"]


def test_api_dimension_override_rebuilds_the_whole_analysis(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={
            "question": "为什么近7天妥投异常增加，按渠道归因",
            "dimension_override": "site",
        })

    assert response.status_code == 200
    body = response.json()
    assert body["dimension"] == "site"
    assert body["attribution"]["dimension"] == "site"
    assert "SELECT site," in body["sql"]
    assert "GROUP BY site" in body["sql"]
    assert all("site" in row for row in body["rows"])
    assert "维度=站点" in body["trace"][0]["detail"]
    assert "按站点统计" in body["answer"]


def test_api_uses_calendar_month_range_in_sql_and_answer(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "本月各站点有效GMV"})

    assert response.status_code == 200
    body = response.json()
    assert body["window_range"] == ["2026-12-01", "2026-12-08"]
    assert "pay_date >= '2026-12-01' AND pay_date < '2026-12-09'" in body["sql"]
    assert body["answer"].startswith("本月（2026-12-01 至 2026-12-08）")


def test_api_keeps_main_and_attribution_windows_aligned(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "近3天各渠道妥投率，按渠道归因"})

    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 3
    assert "近3天对比前3天" in body["answer"]
    assert body["attribution"]["evidence"]["current_window"] == ["2026-12-06", "2026-12-09"]
    assert body["attribution"]["evidence"]["previous_window"] == ["2026-12-03", "2026-12-06"]


def test_unsupported_metric_returns_clarification_instead_of_default_gmv():
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "近7天各店铺订单数"})

    assert response.status_code == 422
    assert "暂不支持订单数量指标" in response.json()["detail"]["answer"]


def test_overview_endpoint_returns_kpis_trend_and_alerts():
    with TestClient(app) as client:
        response = client.get("/overview")
    assert response.status_code == 200
    body = response.json()
    assert len(body["kpis"]) == 4
    assert len(body["daily_trend"]) == 14
    assert body["alerts"]


def test_portfolio_page_and_assets_are_served_without_replacing_workbench():
    with TestClient(app) as client:
        portfolio = client.get("/portfolio/")
        script = client.get("/portfolio/assets/portfolio.js")
        workbench = client.get("/")

    assert portfolio.status_code == 200
    assert "项目展示" in portfolio.text
    assert script.status_code == 200
    assert "fetch(`${apiBase}/ask`" in script.text
    assert workbench.status_code == 200
    assert "跨境经营智能问数" in workbench.text


def test_chatbi_subpath_serves_portfolio_assets_and_question_api(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        page = client.get("/chatbi/")
        stylesheet = client.get("/chatbi/assets/portfolio.css")
        script = client.get("/chatbi/assets/portfolio.js")
        health = client.get("/chatbi/health")
        response = client.post("/chatbi/ask", json={"question": "近7天各站点有效GMV"})
        attribution = client.get(
            "/chatbi/attribute",
            params={"question": "为什么近7天妥投异常增加", "dimension": "channel"},
        )

    assert page.status_code == 200
    assert 'href="/chatbi/assets/portfolio.css' in page.text
    assert 'src="/chatbi/assets/portfolio.js' in page.text
    assert stylesheet.status_code == 200
    assert script.status_code == 200
    assert "${apiBase}/ask" in script.text
    assert health.status_code == 200
    assert health.json()["database"] == "sqlite"
    assert health.json()["orders"] == ORDER_COUNT
    assert response.status_code == 200
    assert response.json()["metric"] == "effective_gmv"
    assert attribution.status_code == 200
    assert attribution.json()["dimension"] == "channel"


def test_daily_trend_and_auto_attribution_flows(monkeypatch):
    monkeypatch.setattr(
        graph,
        "generate_sql",
        lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic API test"),
    )
    with TestClient(app) as client:
        trend_resp = client.post("/ask", json={"question": "近14天每日有效GMV走势"})
        attr_resp = client.post("/ask", json={"question": "为什么近7天妥投异常增加，按渠道归因"})

    assert trend_resp.status_code == 200
    trend_body = trend_resp.json()
    assert trend_body["dimension"] == "pay_date"
    assert trend_body["window_days"] == 14
    assert len(trend_body["rows"]) == 14

    assert attr_resp.status_code == 200
    attr_body = attr_resp.json()
    assert attr_body["intent"] == "attribution"
    assert attr_body["attribution"] is not None
    assert attr_body["attribution"]["dimension"] == "channel"
    assert len(attr_body["attribution"]["members"]) == 4


def test_explain_resolves_custom_llm_column_aliases():
    state = {
        "question": "为什么近7天妥投异常增加，按渠道归因",
        "intent": "query",
        "metric": "late_delivery_rate",
        "dimension": "channel",
        "window_days": 7,
        "window_range": ["2026-12-02", "2026-12-09"],
        "status": "ok",
        "result": [
            {"channel": "Ocean Saver", "exception_orders": 80, "exception_rate_pct": 41.63},
            {"channel": "Air Express", "exception_orders": 45, "exception_rate_pct": 24.52},
        ],
        "trace": [],
    }
    explained = graph.explain(state)
    assert "41.63%" in explained["answer"]
    assert "24.52%" in explained["answer"]
    assert "0.00%" not in explained["answer"]
