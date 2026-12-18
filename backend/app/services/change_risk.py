from __future__ import annotations

from app.schemas.agent import AgentChangeRisk
from app.schemas.page import ComponentNode, PageDocument
from app.schemas.patch import PagePatch, PatchDiff


def _node_count(node: ComponentNode) -> int:
    return 1 + sum(_node_count(child) for child in node.children)


def _behavior_count(page: PageDocument) -> int:
    return len(page.behaviors.bindings) + len(page.behaviors.events)


def assess_change_risk(
    before: PageDocument,
    after: PageDocument,
    diff: PatchDiff,
    patches: list[PagePatch],
) -> AgentChangeRisk:
    existing_nodes = max(0, _node_count(before.root) - 1)
    removed_nodes = len(diff.removed_nodes)
    added_nodes = len(diff.added_nodes)
    reasons: list[str] = []
    explicit_clear = any(
        getattr(operation, "op", "") == "clearPageContent"
        for patch in patches
        for operation in patch.operations
    )

    before_behaviors = _behavior_count(before)
    if explicit_clear:
        cleared_parts: list[str] = []
        if existing_nodes:
            cleared_parts.append(f"{existing_nodes} 个现有节点")
        if before.state:
            cleared_parts.append(f"{len(before.state)} 项页面状态")
        if before_behaviors:
            cleared_parts.append(f"{before_behaviors} 项绑定或事件")
        if cleared_parts:
            reasons.append(
                "将清空页面内容：" + "、".join(cleared_parts)
            )
    elif existing_nodes and removed_nodes >= existing_nodes:
        reasons.append(
            f"将删除当前页面的全部 {existing_nodes} 个节点"
        )
    elif removed_nodes >= 8 or (
        removed_nodes >= 3
        and removed_nodes * 2 >= existing_nodes
    ):
        reasons.append(
            f"将删除 {removed_nodes}/{existing_nodes} 个现有节点，"
            "页面主体将发生较大变化"
        )

    if not explicit_clear:
        removed_state_keys = set(before.state) - set(after.state)
        if (
            len(removed_state_keys) >= 3
            and len(removed_state_keys) * 2 >= len(before.state)
        ):
            reasons.append(
                f"将移除 {len(removed_state_keys)} 项页面状态"
            )

        after_behaviors = _behavior_count(after)
        removed_behaviors = max(0, before_behaviors - after_behaviors)
        if (
            removed_behaviors >= 3
            and removed_behaviors * 2 >= before_behaviors
        ):
            reasons.append(
                f"将移除 {removed_behaviors} 项页面绑定或事件"
            )

    unique_reasons = list(dict.fromkeys(reasons))
    high = bool(unique_reasons)
    return AgentChangeRisk(
        level="high" if high else "low",
        requires_confirmation=high,
        reasons=unique_reasons,
        existing_node_count=existing_nodes,
        removed_node_count=removed_nodes,
        added_node_count=added_nodes,
    )
