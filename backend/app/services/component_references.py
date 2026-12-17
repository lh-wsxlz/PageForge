from __future__ import annotations

from app.schemas.page import ComponentNode, PageDocument


def collect_component_refs(
    page: PageDocument,
) -> set[tuple[str, str]]:
    """Collect exact component versions referenced by a page tree."""

    references: set[tuple[str, str]] = set()

    def visit(node: ComponentNode) -> None:
        references.add((node.component_id, node.component_version))
        for child in node.children:
            visit(child)

    visit(page.root)
    return references
