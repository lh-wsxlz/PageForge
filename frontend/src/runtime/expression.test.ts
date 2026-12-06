import { describe, expect, it } from "vitest";

import {
  evaluateExpression,
  filterMockRows,
  matchesCondition,
  setValueAtPath,
} from "./expression";

describe("runtime expressions", () => {
  it("reads nested state and event paths", () => {
    const scope = {
      state: { products: [{ name: "键盘" }], count: 2 },
      event: { target: { value: "手机" } },
    };

    expect(evaluateExpression("$state.products.length", scope)).toBe(1);
    expect(evaluateExpression("$event.target.value", scope)).toBe("手机");
  });

  it("writes nested state without permitting prototype paths", () => {
    const state: Record<string, unknown> = {};

    expect(setValueAtPath(state, "filters.query", "订单")).toBe(true);
    expect(state).toEqual({ filters: { query: "订单" } });
    expect(setValueAtPath(state, "__proto__.polluted", true)).toBe(false);
  });

  it("evaluates conditions using resolved values", () => {
    const scope = { state: { count: 0 } };

    expect(
      matchesCondition(
        { operator: "equals", left: "$state.count", right: 0 },
        scope,
      ),
    ).toBe(true);
    expect(
      matchesCondition(
        { operator: "greaterThan", left: "$state.count", right: 0 },
        scope,
      ),
    ).toBe(false);
  });

  it("filters mocked request rows by configured fields", () => {
    const rows = [
      { id: "SO-1", customer: "青禾工作室" },
      { id: "SO-2", customer: "北岸科技" },
    ];

    expect(filterMockRows(rows, ["customer"], "北岸")).toEqual([rows[1]]);
  });
});

