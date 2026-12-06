import json

from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_validator import PageValidator


def load_page() -> PageDocument:
    raw = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    return PageDocument.model_validate(raw)


def test_example_page_is_valid() -> None:
    result = PageValidator().validate(load_page())

    assert result.valid
    assert result.issues == []


def test_duplicate_node_id_is_rejected() -> None:
    page = load_page()
    page.root.children.append(page.root.children[0].model_copy(deep=True))

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(issue.code == "duplicate_node_id" for issue in result.issues)


def test_unknown_component_is_rejected() -> None:
    page = load_page()
    page.root.children[0].component = "UnknownWidget"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(issue.code == "unknown_component" for issue in result.issues)


def test_unsupported_component_event_is_rejected() -> None:
    page = load_page()
    page.behaviors.events["page_header.click"] = []

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(issue.code == "unsupported_event" for issue in result.issues)


def test_invalid_binding_property_is_rejected() -> None:
    page = load_page()
    page.behaviors.bindings["search_input.columns"] = "$state.query"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(
        issue.code == "unsupported_binding_prop" for issue in result.issues
    )

