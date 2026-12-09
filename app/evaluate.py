import json
from pathlib import Path
from pprint import pprint

from sqlalchemy import text

from app.db import engine
import app.graph as graph_module
from app.graph import parse_question, run_question


def evaluate_routing() -> dict:
    fixture_path = Path(__file__).resolve().parents[1] / "data" / "golden_questions.json"
    cases = json.loads(fixture_path.read_text(encoding="utf-8"))
    details = []
    for case in cases:
        actual = parse_question({"question": case["question"]})
        details.append({
            "id": case["id"],
            "metric": actual["metric"] == case["expected_metric"],
            "dimension": actual["dimension"] == case["expected_dimension"],
        })
    passed = sum(item["metric"] and item["dimension"] for item in details)
    return {"passed": passed, "total": len(cases), "details": details}


def evaluate() -> dict:
    fixture_path = Path(__file__).resolve().parents[1] / "data" / "golden_questions.json"
    cases = json.loads(fixture_path.read_text(encoding="utf-8"))
    try:
        with engine.connect() as connection:
            count = connection.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
    except Exception as error:
        return {"status": "not_run", "reason": f"Demo database is unavailable: {type(error).__name__}. Start the API once with ALLOW_SYNTHETIC_SEED=true."}
    if count == 0:
        return {"status": "not_run", "reason": "orders table is empty. Start the API once with ALLOW_SYNTHETIC_SEED=true."}

    details = []
    original_generator = graph_module.generate_sql
    graph_module.generate_sql = lambda question, fallback, error="", dialect="sqlite": (fallback, "Deterministic evaluation template")
    try:
        for case in cases:
            actual = run_question(case["question"])
            actual_rows = [
                {key: round(float(value), 2) if key == "value" else value for key, value in row.items()}
                for row in actual.get("result", [])
            ]
            checks = {
                "metric": actual.get("metric") == case["expected_metric"],
                "dimension": actual.get("dimension") == case["expected_dimension"],
                "rows": actual_rows == case["expected_rows"],
                "execution": actual.get("status") == "ok",
            }
            details.append({"id": case["id"], "checks": checks, "actual_rows": actual_rows})
    finally:
        graph_module.generate_sql = original_generator
    passed = sum(all(item["checks"].values()) for item in details)
    return {
        "status": "completed",
        "dataset": f"synthetic-chatbi-2026-12-09-v2, {count} rows in configured demo database",
        "definition": "A case passes only if metric, dimension, SQL execution, and ordered result rows rounded to cents/percentage points match the golden fixture. The case pass rate measures these twelve authored deterministic examples, not broad NL2SQL accuracy.",
        "conditions": "LLM disabled, local keyword retrieval, deterministic SQL templates, fixed synthetic dataset anchored at 2026-12-09 and fixed seven-day window.",
        "passed": passed,
        "total": len(cases),
        "case_pass_rate": passed / len(cases) if cases else 0,
        "details": details,
    }


if __name__ == "__main__":
    pprint(evaluate(), sort_dicts=False)
