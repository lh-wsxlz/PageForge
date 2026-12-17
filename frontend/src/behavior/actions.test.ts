import { describe, expect, it } from "vitest";

import {
  actionDefinitions,
  computeStateUpdate,
  countActions,
  createDefaultAction,
} from "./actions";

describe("behavior action contracts", () => {
  it("exposes a default contract for every action type", () => {
    const types = actionDefinitions.map((definition) => definition.type);

    expect(new Set(types).size).toBe(types.length);
    expect(types).toContain("setState");
    expect(types).toContain("request");
    expect(types).toContain("runScript");
    expect(types).toContain("sequence");
    expect(types).toContain("condition");
  });

  it("selects exact API and script versions when available", () => {
    const request = createDefaultAction("request", {
      apiOperations: [
        {
          id: "api.orders",
          version: "1.2.0",
          title: "订单接口",
          description: "",
          method: "GET",
          path: "/api/orders",
          authMode: "none",
          headers: {},
          timeoutMs: 1000,
          responseMode: "json",
        },
      ],
    });
    const script = createDefaultAction("runScript", {
      scripts: [
        {
          id: "script.normalize",
          version: "2.0.0",
          title: "规范化",
          compiledSource: "exports.run = async (input) => input;",
        },
      ],
    });

    expect(request.params).toMatchObject({
      operationId: "api.orders",
      operationVersion: "1.2.0",
    });
    expect(script.params).toMatchObject({
      scriptId: "script.normalize",
      scriptVersion: "2.0.0",
    });
  });

  it("computes set, toggle, increment and append state updates", () => {
    expect(computeStateUpdate("old", "new", "set")).toBe("new");
    expect(computeStateUpdate(false, undefined, "toggle")).toBe(true);
    expect(computeStateUpdate(2, 3, "increment")).toBe(5);
    expect(computeStateUpdate(["a"], "b", "append")).toEqual([
      "a",
      "b",
    ]);
    expect(computeStateUpdate(undefined, "a", "append")).toEqual(["a"]);
  });

  it("counts nested sequence and condition actions", () => {
    expect(
      countActions([
        createDefaultAction("setState"),
        {
          type: "condition",
          params: {
            condition: { operator: "truthy", left: "$state.ready" },
            then: [createDefaultAction("showToast")],
            else: [
              {
                type: "sequence",
                params: {
                  actions: [createDefaultAction("openModal")],
                },
              },
            ],
          },
        },
      ]),
    ).toBe(5);
  });
});
