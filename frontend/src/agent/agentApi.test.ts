import { afterEach, describe, expect, it, vi } from "vitest";

import { generateAgentPatchStream } from "@/agent/agentApi";
import type { AgentRunResult, AgentStreamEvent } from "@/types/agent";
import type { PageDocument } from "@/types/page";

const result: AgentRunResult = {
  status: "awaiting_confirmation",
  baseRevision: "sha256:test",
  validationIssues: [],
  repairAttempts: 0,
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
});
