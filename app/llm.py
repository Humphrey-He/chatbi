import json

import httpx

from app.config import settings


def configured() -> bool:
    return bool(settings.llm_enabled and settings.llm_base_url and settings.llm_api_key and settings.llm_model)


def generate_sql(question: str, fallback_sql: str, error_context: str = "", dialect: str = "sqlite") -> tuple[str, str]:
    if not configured():
        return fallback_sql, "大模型调用已关闭，使用确定性 SQL 模板。"
    endpoint = settings.llm_base_url.rstrip("/") + "/chat/completions"
    prompt = (
        f"Generate exactly one {dialect.upper()} SELECT statement for the user's question. "
        "Use only table orders and its columns. Preserve the exact pay_date window from the fallback candidate. "
        "Always alias the primary metric column as `value` (e.g. `... AS value`), and keep the grouping column name unchanged. "
        "The synthetic dataset is anchored at 2026-12-09. Do not replace its fixed dates with the database current date. "
        "Effective GMV is SUM(quantity*unit_price_usd-refund_amount_usd), excluding canceled and test rows. "
        "Do not include the current date. Always include LIMIT 500 or lower. Return SQL only.\n"
        f"Question: {question}\nFallback candidate: {fallback_sql}\n"
        f"Previous error: {error_context}"
    )
    models = [settings.llm_model]
    if settings.llm_fallback_model and settings.llm_fallback_model not in models:
        models.append(settings.llm_fallback_model)

    failures = []
    for model in models:
        try:
            response = httpx.post(
                endpoint,
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0, "max_tokens": 1024},
                timeout=20,
            )
            response.raise_for_status()
            body = response.json()
            sql = body["choices"][0]["message"]["content"].strip().removeprefix("```sql").removesuffix("```").strip()
            if not sql:
                raise ValueError("Empty SQL response")
            route = "primary" if model == settings.llm_model else "backup"
            return sql, f"已使用{model}模型生成 SQL。"
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
            failures.append(type(error).__name__)

    failure_summary = ", ".join(failures)
    return fallback_sql, f"模型调用失败（{failure_summary}），已回退到确定性 SQL 模板。"
