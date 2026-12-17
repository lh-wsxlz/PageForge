import json

import pytest
from pydantic import ValidationError

from app.schemas.page import ActionSpec, PageDocument
from app.services.component_registry import (
    EXAMPLE_PAGE_PATH,
    search_component_presets,
)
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
    page.root.children[0].component_id = "unknown.widget"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(issue.code == "unknown_component" for issue in result.issues)


def test_unsupported_component_version_is_rejected() -> None:
    page = load_page()
    page.root.children[0].component_version = "9.9.9"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(
        issue.code == "unsupported_component_version"
        for issue in result.issues
    )


def test_unknown_component_preset_is_rejected() -> None:
    page = load_page()
    search_button = page.root.children[1].children[0].children[0].children[1]
    search_button.preset_id = "preset.missing"
    search_button.preset_version = "1.0.0"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(
        issue.code == "unknown_component_preset"
        for issue in result.issues
    )


def test_local_custom_preset_reference_is_allowed() -> None:
    page = load_page()
    page.root.children[0].children[1].preset_id = "preset.custom.local"
    page.root.children[0].children[1].preset_version = "1.0.0"

    result = PageValidator().validate(page)

    assert result.valid


def test_unsupported_prop_is_rejected() -> None:
    page = load_page()
    page.root.children[0].children[1].props["aria-label"] = "状态"

    result = PageValidator().validate(page)

    assert not result.valid
    assert any(issue.code == "unsupported_prop" for issue in result.issues)


def test_unsupported_component_event_is_rejected() -> None:
    page = load_page()
    page.behaviors.events["page_header.change"] = []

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


def test_deferred_code_cannot_be_enabled() -> None:
    raw = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    raw["root"]["extensions"] = [
        {
            "language": "vue",
            "source": "<script>alert(1)</script>",
            "enabled": True,
        }
    ]

    with pytest.raises(ValidationError):
        PageDocument.model_validate(raw)


def test_component_presets_are_searchable() -> None:
    matches = search_component_presets("搜索 输入")

    assert "preset.form.search-input" in {
        preset["id"] for preset in matches
    }


def test_condition_action_with_nested_branches_is_valid() -> None:
    page = load_page()
    page.behaviors.events["search_button.click"] = [
        ActionSpec.model_validate({
            "type": "condition",
            "params": {
                "condition": {
                    "operator": "truthy",
                    "left": "$state.query",
                },
                "then": [
                    {
                        "type": "showToast",
                        "params": {"message": "开始查询"},
                    }
                ],
                "else": [
                    {
                        "type": "setState",
                        "params": {
                            "path": "errorMessage",
                            "mode": "set",
                            "value": "请输入关键词",
                        },
                    }
                ],
            },
        })
    ]

    result = PageValidator().validate(page)

    assert result.valid


def test_invalid_condition_and_state_mode_are_rejected() -> None:
    page = load_page()
    page.behaviors.events["search_button.click"] = [
        ActionSpec.model_validate({
            "type": "condition",
            "params": {
                "condition": {"operator": "unknown", "left": ""},
                "then": [],
            },
        }),
        ActionSpec.model_validate({
            "type": "setState",
            "params": {"path": "count", "mode": "replace"},
        }),
    ]

    result = PageValidator().validate(page)
    codes = {issue.code for issue in result.issues}

    assert "invalid_action_condition" in codes
    assert "unsupported_state_mode" in codes


def test_overdeep_action_chain_is_rejected() -> None:
    page = load_page()
    action: dict = {
        "type": "showToast",
        "params": {"message": "完成"},
    }
    for _ in range(8):
        action = {
            "type": "sequence",
            "params": {"actions": [action]},
        }
    page.behaviors.events["search_button.click"] = [
        ActionSpec.model_validate(action)
    ]

    result = PageValidator().validate(page)

    assert any(
        issue.code == "action_nesting_too_deep"
        for issue in result.issues
    )

