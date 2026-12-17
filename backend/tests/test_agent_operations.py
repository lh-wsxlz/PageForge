from fastapi.testclient import TestClient

from app.main import app


def test_agent_operations_expose_insights_and_offline_evaluation() -> None:
    client = TestClient(app)

    insights = client.get("/api/agent/insights")
    cases = client.get("/api/agent/evaluations/cases")

    assert insights.status_code == 200
    assert "totalRuns" in insights.json()
    assert cases.status_code == 200
    assert len(cases.json()) >= 1

    evaluated = client.post("/api/agent/evaluations/offline")
    reports = client.get("/api/agent/evaluations")

    assert evaluated.status_code == 200
    assert evaluated.json()["mode"] == "offline"
    assert evaluated.json()["report"]["total"] >= 1
    assert reports.status_code == 200
    assert any(
        item["id"] == evaluated.json()["id"]
        for item in reports.json()
    )
