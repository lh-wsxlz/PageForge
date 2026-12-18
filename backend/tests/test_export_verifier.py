from fastapi.testclient import TestClient

from app.main import app
from app.services.component_registry import load_example_page
from app.services.export_service import ProjectExportService
from app.services.export_verifier import ProjectExportVerifier
from app.schemas.page import PageDocument


def test_export_verifier_accepts_generated_project_without_building() -> None:
    files = ProjectExportService().build_files(
        PageDocument.model_validate(load_example_page()),
        [],
    )

    result = ProjectExportVerifier().verify(
        files,
        run_build=False,
    )

    assert result.valid is True
    assert result.build_checked is False
    assert {check.code: check.status for check in result.checks} == {
        "required_files": "passed",
        "json_assets": "passed",
        "local_imports": "passed",
        "vue_build": "skipped",
    }


def test_export_verifier_rejects_missing_import() -> None:
    files = ProjectExportService().build_files(
        PageDocument.model_validate(load_example_page()),
        [],
    )
    files["src/App.vue"] = files["src/App.vue"].replace(
        '"./page.json"',
        '"./missing-page.json"',
    )

    result = ProjectExportVerifier().verify(
        files,
        run_build=False,
    )

    assert result.valid is False
    import_check = next(
        check
        for check in result.checks
        if check.code == "local_imports"
    )
    assert import_check.status == "failed"
    assert "missing-page.json" in import_check.message


def test_export_verify_endpoint_runs_fixed_vue_build() -> None:
    response = TestClient(app).post(
        "/api/export/verify",
        json={"page": load_example_page()},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["valid"] is True
    assert body["buildChecked"] is True
    assert next(
        check
        for check in body["checks"]
        if check["code"] == "vue_build"
    )["status"] == "passed"
