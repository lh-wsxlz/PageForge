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
  component: string,
  children: ComponentNode[] = [],
): ComponentNode {
  return {
    id,
    component,
    props: {},
    style: {},
    children,
  };
}

function acceptsChildren(target: ComponentNode): boolean {
  return ["Page", "Row", "Column", "Card"].includes(target.component);
}

describe("page operations", () => {
  it("inserts a component inside a container", () => {
    const root = node("page", "Page", [node("row", "Row")]);

    expect(
      insertNode(root, "row", "inside", node("text", "Text"), acceptsChildren),
    ).toBe(true);
    expect(findNode(root, "row")?.children[0].id).toBe("text");
  });

  it("moves a node into another container", () => {
    const root = node("page", "Page", [
      node("row_a", "Row", [node("button", "Button")]),
      node("row_b", "Row"),
    ]);

    expect(
      moveNode(root, "button", "row_b", "inside", acceptsChildren),
    ).toBe(true);
    expect(findNode(root, "row_a")?.children).toHaveLength(0);
    expect(findNode(root, "row_b")?.children[0].id).toBe("button");
  });

  it("rejects moving a container into its own descendant", () => {
    const root = node("page", "Page", [
      node("row", "Row", [node("column", "Column")]),
    ]);

    expect(
      moveNode(root, "row", "column", "inside", acceptsChildren),
    ).toBe(false);
  });

  it("duplicates a subtree with fresh node ids", () => {
    const root = node("page", "Page", [
      node("card", "Card", [node("text", "Text")]),
    ]);
    let sequence = 0;
    const makeId = (componentName: string) =>
      `${componentName.toLowerCase()}_${++sequence}`;

    const duplicateId = duplicateNode(root, "card", makeId);

    expect(duplicateId).toBe("card_1");
    expect(root.children[1].children[0].id).toBe("text_2");
  });

  it("clones nested ids without sharing child references", () => {
    const source = node("card", "Card", [node("text", "Text")]);
    let sequence = 0;
    const clone = cloneNodeWithNewIds(
      source,
      (componentName) => `${componentName.toLowerCase()}_${++sequence}`,
    );

    expect(clone.id).toBe("card_1");
    expect(clone.children[0].id).toBe("text_2");
    expect(clone.children).not.toBe(source.children);
  });
});

