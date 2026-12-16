import { afterEach, describe, expect, it, vi } from "vitest";

import {
  appendAgentInstruction,
  applyAgentRun,
  generateAgentPatchStream,
} from "@/agent/agentApi";
import type { AgentRunResult, AgentStreamEvent } from "@/types/agent";
import type { PageDocument } from "@/types/page";

const result: AgentRunResult = {
  status: "awaiting_confirmation",
  baseRevision: "sha256:test",
  patches: [],
  validationIssues: [],
  repairAttempts: 0,
  replanCount: 0,
  stateVersion: 1,
  totalToolRounds: 0,
  taskProgress: [],
  reviews: [],
  trace: [
    {
      node: "validate_patch",
      status: "ok",
      message: "Patch 已通过整页校验，等待用户确认。",
    },
  ],
  assets: [],
  idMappings: {},
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("generateAgentPatchStream", () => {
  it("parses trace events split across network chunks", async () => {
    const encoder = new TextEncoder();
    const payload = [
      'event: trace\ndata: {"node":"plan_task","status":"ok","message":"规划完成"}\n\n',
      `event: result\ndata: ${JSON.stringify(result)}\n\n`,
    ];
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(payload[0].slice(0, 19)));
        controller.enqueue(encoder.encode(payload[0].slice(19) + payload[1]));
        controller.close();
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      ),
    );
    const events: AgentStreamEvent[] = [];

    const received = await generateAgentPatchStream(
      {} as PageDocument,
      "把页面改名",
      undefined,
      (event) => events.push(event),
    );

    expect(received).toEqual(result);
    expect(events.map((event) => event.event)).toEqual(["trace", "result"]);
    expect(events[0].data).toMatchObject({
      node: "plan_task",
      message: "规划完成",
    });
  });

  it("uses the run-scoped apply and instruction endpoints", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ applied: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            runId: "run 1",
            status: "queued",
            message: "queued",
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await applyAgentRun("run 1");
    await appendAgentInstruction("run 1", "再添加一个按钮");

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/agent/runs/run%201/apply",
    );
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/agent/runs/run%201/instructions",
    );
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      instruction: "再添加一个按钮",
    });
  });
});
