from app.evaluate import evaluate, evaluate_routing


def test_golden_parser_set():
    result = evaluate_routing()
    assert result["total"] == 12
    assert result["passed"] == 12


def test_golden_questions_cover_every_metric_and_dimension():
    result = evaluate_routing()
    assert {item["id"] for item in result["details"]} == {f"q{number}" for number in range(1, 13)}


def test_golden_results_match_expanded_synthetic_fixture():
    result = evaluate()
    assert result["status"] == "completed"
    assert result["passed"] == 12
    assert result["total"] == 12
    assert result["case_pass_rate"] == 1.0
