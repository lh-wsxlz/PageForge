import { describe, expect, it } from "vitest";

import { migratePageDocument } from "./pageMigration";

describe("page schema migration", () => {
  it("migrates legacy components and visual styles to schema v2", () => {
    const page = migratePageDocument({
      schemaVersion: 1,
      id: "page_legacy",
      name: "旧页面",
      target: "vue3",
      state: {},
      root: {
        id: "root",
        component: "Page",
        props: {},
        style: { minHeight: "100%" },
        children: [
          {
            id: "message",
            component: "Text",
            props: { text: "旧内容" },
            style: {
              color: "#223344",
              padding: "12px 16px",
              justifySelf: "center",
            },
            transition: "fade",
            children: [],
          },
        ],
      },
      behaviors: { bindings: {}, events: {} },
    });

    expect(page.schemaVersion).toBe(2);
    expect(page.root.componentId).toBe("layout.page");
    expect(page.root.style?.size?.minHeight).toBe("100%");
    expect(page.root.children[0]).toMatchObject({
      componentId: "content.text",
      componentVersion: "1.0.0",
      style: {
        typography: { color: "#223344" },
        spacing: {
          padding: {
            top: "12px",
            right: "16px",
            bottom: "12px",
            left: "16px",
          },
        },
        animation: { preset: "fade" },
      },
    });
  });

  it("rejects unsupported legacy schema data", () => {
    expect(() => migratePageDocument({ schemaVersion: 1 })).toThrow(
      "Unsupported page schema version",
    );
  });

  it("repairs dangling behavior references in schema v2 pages", () => {
    const page = migratePageDocument({
      schemaVersion: 2,
      id: "page_dirty",
      name: "含悬空引用",
      target: "vue3",
      state: {},
      root: {
        id: "root",
        componentId: "layout.page",
        componentVersion: "1.0.0",
        props: {},
        style: {},
        children: [
          {
            id: "kept",
            componentId: "content.text",
            componentVersion: "1.0.0",
            props: { text: "保留" },
            style: {},
            children: [],
          },
        ],
      },
      behaviors: {
        bindings: {
          "search_input.value": "$state.query",
          "kept.text": "$state.title",
        },
        events: {
          "search_input.change": [],
          "kept.click": [],
        },
      },
    });

    expect(page.behaviors.bindings).toEqual({
      "kept.text": "$state.title",
    });
    expect(page.behaviors.events).toEqual({
      "kept.click": [],
    });
  });
});
