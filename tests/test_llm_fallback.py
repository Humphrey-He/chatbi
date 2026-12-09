import httpx

from app.config import settings
from app.llm import generate_sql


def test_generate_sql_uses_backup_model_after_primary_failure(monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "llm_base_url", "https://provider.example/v1")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "primary-model")
    monkeypatch.setattr(settings, "llm_fallback_model", "backup-model")
    requested_models = []

    def post(_url, *, json, **_kwargs):
        model = json["model"]
        requested_models.append(model)
        request = httpx.Request("POST", "https://provider.example/v1/chat/completions")
        if model == "primary-model":
            return httpx.Response(503, request=request)
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": "SELECT 1 AS value"}}]},
        )

    monkeypatch.setattr(httpx, "post", post)
    sql, source = generate_sql("count", "SELECT 2 AS value")

    assert sql == "SELECT 1 AS value"
    assert "backup model backup-model" in source
    assert requested_models == ["primary-model", "backup-model"]


def test_generate_sql_uses_deterministic_template_when_all_models_fail(monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "llm_base_url", "https://provider.example/v1")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "primary-model")
    monkeypatch.setattr(settings, "llm_fallback_model", "backup-model")

    def post(*_args, **_kwargs):
        raise httpx.TimeoutException("timeout")

    monkeypatch.setattr(httpx, "post", post)
    sql, source = generate_sql("count", "SELECT 2 AS value")

    assert sql == "SELECT 2 AS value"
    assert "Used the deterministic SQL template" in source


def test_generate_sql_stays_deterministic_when_model_is_disabled(monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", False)
    monkeypatch.setattr(settings, "llm_base_url", "https://provider.example/v1")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "primary-model")

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("LLM_ENABLED=false must prevent upstream HTTP calls")

    monkeypatch.setattr(httpx, "post", fail_if_called)

    sql, source = generate_sql("count", "SELECT 2 AS value")

    assert sql == "SELECT 2 AS value"
    assert "LLM is disabled" in source
