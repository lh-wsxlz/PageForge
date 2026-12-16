import json

from app.schemas.patch import PagePatch
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision
from app.schemas.page import PageDocument


def load_page() -> PageDocument:
    raw = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    return PageDocument.model_validate(raw)


def make_patch(page: PageDocument, operations: list[dict]) -> PagePatch:
    return PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(page),
            "summary": "Test patch",
            "operations": operations,
        }
    )


def test_revision_is_stable_and_changes_with_page() -> None:
    page = load_page()
    original = page_revision(page)

    assert page_revision(page.model_copy(deep=True)) == original
    page.name = "Changed"
    assert page_revision(page) != original


def test_stale_revision_is_rejected_without_changes() -> None:
    page = load_page()
    patch = make_patch(page, [{"op": "setPageName", "name": "New name"}])
    page.name = "Edited after generation"

    result = PagePatchApplier().apply(page, patch)

    assert not result.applied
    assert result.issues[0].code == "stale_revision"
    assert result.page is None
    assert page.name == "Edited after generation"


def test_insert_bind_event_and_diff_using_temp_id() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [
            {
                "op": "insertNode",
                "targetId": "search_row",
                "position": "inside",
                "tempId": "new_button",
                "node": {
                    "componentId": "action.button",
                    "componentVersion": "1.0.0",
                    "displayName": "提交按钮",
                    "props": {
                        "text": "提交",
                        "variant": "primary",
                        "disabled": False,
                    },
                },
            },
            {
                "op": "setBinding",
                "nodeId": "$new_button",
                "prop": "disabled",
                "expression": "$state.loading",
            },
            {
                "op": "setEvent",
                "nodeId": "$new_button",
                "event": "click",
                "actions": [
                    {
                        "type": "showToast",
                        "params": {"message": "已提交"},
                    }
                ],
            },
        ],
    )

    result = PagePatchApplier().apply(page, patch)

    assert result.applied
    assert result.page is not None
    assert result.diff is not None
    new_id = result.id_mappings["new_button"]
    search_row = next(
        node
        for node in _flatten(result.page.root)
        if node.id == "search_row"
    )
    assert search_row.children[-1].id == new_id
    assert result.page.behaviors.bindings[f"{new_id}.disabled"] == "$state.loading"
    assert f"{new_id}.click" in result.page.behaviors.events
    assert len(result.diff.added_nodes) == 1
    assert result.diff.bindings_changed == [f"{new_id}.disabled"]
    assert result.diff.events_changed == [f"{new_id}.click"]
    assert len(_flatten(page.root)) + 1 == len(_flatten(result.page.root))


def test_remove_node_prunes_bindings_and_events_for_its_subtree() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [{"op": "removeNode", "nodeId": "search_row"}],
    )

    result = PagePatchApplier().apply(page, patch)

    assert result.applied
    assert result.page is not None
    assert "search_input.value" not in result.page.behaviors.bindings
    assert "search_button.disabled" not in result.page.behaviors.bindings
    assert "search_input.change" not in result.page.behaviors.events
    assert "search_button.click" not in result.page.behaviors.events
    assert "orders_table.data" in result.page.behaviors.bindings


def test_semantic_validation_failure_does_not_return_partial_page() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [
            {
                "op": "updateNodeProps",
                "nodeId": "search_button",
                "props": {"text": "临时修改"},
            },
            {
                "op": "updateNodeProps",
                "nodeId": "search_button",
                "props": {"ariaLabel": "unsupported"},
            },
        ],
    )

    result = PagePatchApplier().apply(page, patch)

    assert not result.applied
    assert result.page is None
    assert any(issue.code == "unsupported_prop" for issue in result.issues)
    original_button = next(
        node for node in _flatten(page.root) if node.id == "search_button"
    )
    assert original_button.props["text"] == "查询订单"


def test_insert_inside_non_container_is_rejected() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [
            {
                "op": "insertNode",
                "targetId": "header_title",
                "position": "inside",
                "tempId": "child_text",
                "node": {
                    "componentId": "content.text",
                    "componentVersion": "1.0.0",
                    "props": {"text": "child"},
                },
            }
        ],
    )

    result = PagePatchApplier().apply(page, patch)

    assert not result.applied
    assert result.issues[0].code == "target_does_not_accept_children"


def test_move_into_descendant_is_rejected() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [
            {
                "op": "moveNode",
                "nodeId": "page_header",
                "targetId": "header_copy",
                "position": "inside",
            }
        ],
    )

    result = PagePatchApplier().apply(page, patch)

    assert not result.applied
    assert result.issues[0].code == "move_into_descendant"


def test_partial_style_update_preserves_other_instance_styles() -> None:
    page = load_page()
    patch = make_patch(
        page,
        [
            {
                "op": "updateNodeStyle",
                "nodeId": "search_input",
                "style": {"border": {"radius": "20px"}},
            }
        ],
    )

    result = PagePatchApplier().apply(page, patch)

    assert result.applied
    assert result.page is not None
    search_input = next(
        node for node in _flatten(result.page.root) if node.id == "search_input"
    )
    assert search_input.style.border is not None
    assert search_input.style.border.radius == "20px"
    assert search_input.style.layout is not None
    assert search_input.style.layout.flex == "1"


def test_duplicate_temp_id_is_rejected() -> None:
    page = load_page()
    operation = {
        "op": "insertNode",
        "targetId": "search_row",
        "position": "inside",
        "tempId": "new_button",
        "node": {
            "componentId": "action.button",
            "componentVersion": "1.0.0",
        },
    }
    patch = make_patch(page, [operation, operation])

    result = PagePatchApplier().apply(page, patch)

    assert not result.applied
    assert result.issues[0].code == "duplicate_temp_id"


def _flatten(node):
    return [node, *[item for child in node.children for item in _flatten(child)]]
