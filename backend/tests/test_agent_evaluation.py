from app.agent.evaluation import (
    evaluate_agent_suite,
    load_agent_eval_cases,
)
from app.agent.models import FakeAgentModel


def test_golden_suite_has_30_to_50_unique_cases() -> None:
    cases = load_agent_eval_cases()

    assert 30 <= len(cases) <= 50
    assert len({case.id for case in cases}) == len(cases)
    assert len({case.category for case in cases}) >= 8


def test_fake_baseline_runs_through_evaluation_metrics() -> None:
    cases = load_agent_eval_cases()

    report = evaluate_agent_suite(FakeAgentModel(), cases)

    assert report.model == "fake-v1"
    assert report.total == len(cases)
    assert report.passed > 0
    assert report.patch_schema_rate > 0
    assert report.patch_apply_rate > 0
    assert len(report.cases) == report.total
    by_id = {item.id: item for item in report.cases}
    assert not by_id["preset-primary-button"].passed
