from app.agent.fault_evaluation import (
    evaluate_patch_faults,
    load_patch_fault_cases,
)


def test_patch_fault_suite_detects_all_injected_failures() -> None:
    cases = load_patch_fault_cases()
    report = evaluate_patch_faults(cases)

    assert len(cases) == 10
    assert report.total == 10
    assert report.detected == 10
    assert report.detection_rate == 1.0
    assert all(item.actual_codes for item in report.cases)
