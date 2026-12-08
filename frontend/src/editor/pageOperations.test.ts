import { describe, expect, it } from "vitest";

import type { ComponentNode } from "@/types/page";

import {
  cloneNodeWithNewIds,
  duplicateNode,
  findNode,
  insertNode,
  moveNode,
} from "./pageOperations";

function node(
  id: string,
  componentId: string,
  children: ComponentNode[] = [],
): ComponentNode {
  return {
    id,
    componentId,
    componentVersion: "1.0.0",
    props: {},
    style: {},
    children,
  };
}

function acceptsChildren(target: ComponentNode): boolean {
  return ["layout.page", "layout.row", "layout.column", "content.card"].includes(
    target.componentId,
  );
}

describe("page operations", () => {
  it("inserts a component inside a container", () => {
    const root = node("page", "layout.page", [node("row", "layout.row")]);

    expect(
      insertNode(
        root,
        "row",
        "inside",
        node("text", "content.text"),
        acceptsChildren,
      ),
    ).toBe(true);
    expect(findNode(root, "row")?.children[0].id).toBe("text");
  });

  it("moves a node into another container", () => {
    const root = node("page", "Page", [
      node("row_a", "layout.row", [node("button", "action.button")]),
      node("row_b", "layout.row"),
    ]);

    expect(
      moveNode(root, "button", "row_b", "inside", acceptsChildren),
    ).toBe(true);
    expect(findNode(root, "row_a")?.children).toHaveLength(0);
    expect(findNode(root, "row_b")?.children[0].id).toBe("button");
  });

  it("rejects moving a container into its own descendant", () => {
    const root = node("page", "Page", [
      node("row", "layout.row", [node("column", "layout.column")]),
    ]);

    expect(
      moveNode(root, "row", "column", "inside", acceptsChildren),
    ).toBe(false);
  });

  it("duplicates a subtree with fresh node ids", () => {
    const root = node("page", "Page", [
      node("card", "content.card", [node("text", "content.text")]),
    ]);
    let sequence = 0;
    const makeId = (componentName: string) =>
      `${componentName.toLowerCase()}_${++sequence}`;

    const duplicateId = duplicateNode(root, "card", makeId);

    expect(duplicateId).toBe("content.card_1");
    expect(root.children[1].children[0].id).toBe("content.text_2");
  });

  it("clones nested ids without sharing child references", () => {
    const source = node("card", "content.card", [node("text", "content.text")]);
    let sequence = 0;
    const clone = cloneNodeWithNewIds(
      source,
      (componentName) => `${componentName.toLowerCase()}_${++sequence}`,
    );

    expect(clone.id).toBe("content.card_1");
    expect(clone.children[0].id).toBe("content.text_2");
    expect(clone.children).not.toBe(source.children);
  });
});

