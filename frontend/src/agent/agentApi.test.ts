import { afterEach, describe, expect, it, vi } from "vitest";

import {
  appendAgentInstruction,
  applyAgentRun,
  createAgentConversation,
  deleteAgentConversation,
  getAgentConversation,
  generateAgentPatch,
  generateAgentPatchStream,
  listAgentConversations,
  submitAgentFeedback,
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
      "conv_test",
    );

    expect(received).toEqual(result);
    const fetchCall = vi.mocked(fetch).mock.calls[0];
    expect(JSON.parse(String(fetchCall?.[1]?.body))).toEqual({
      page: {},
      instruction: "把页面改名",
      conversationId: "conv_test",
    });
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

  it("disables a second clarification in the follow-up request", async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: result\ndata: ${JSON.stringify(result)}\n\n`,
          ),
        );
        controller.close();
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(stream, { status: 200 })),
    );

    await generateAgentPatchStream(
      {} as PageDocument,
      "原始需求与澄清回答",
      undefined,
      () => undefined,
      "conv_test",
      false,
    );

    const fetchCall = vi.mocked(fetch).mock.calls[0];
    expect(JSON.parse(String(fetchCall?.[1]?.body))).toEqual({
      page: {},
      instruction: "原始需求与澄清回答",
      conversationId: "conv_test",
      allowClarification: false,
    });
  });

  it("submits post-task feedback to the preference memory endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          saved: true,
          memory: {
            id: 9,
            kind: "preference",
            content: "减少圆角并控制配色",
          },
          message: "已记住该偏好。",
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await submitAgentFeedback({
      runId: "run_1",
      tags: ["roundness", "color"],
      comment: "圆角太多，颜色太杂",
      remember: true,
    });

    expect(result.memory?.id).toBe(9);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/agent/feedback");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      runId: "run_1",
      tags: ["roundness", "color"],
      comment: "圆角太多，颜色太杂",
      remember: true,
    });
  });

  it("keeps clarification enabled by default for a new task", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(result), { status: 200 }),
      ),
    );

    await generateAgentPatch(
      {} as PageDocument,
      "生成登录页面",
    );

    expect(
      JSON.parse(
        String(vi.mocked(fetch).mock.calls[0]?.[1]?.body),
      ),
    ).toMatchObject({
      instruction: "生成登录页面",
      allowClarification: true,
    });
  });

  it("manages persisted conversations through dedicated endpoints", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "conv_1",
            title: "新对话",
            lastMessage: "",
            messageCount: 0,
            createdAt: "2026-12-18T00:00:00",
            updatedAt: "2026-12-18T00:00:00",
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), { status: 200 }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "conv_1",
            title: "新对话",
            messages: [],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ deleted: true }), {
          status: 200,
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await createAgentConversation("page_welcome");
    await listAgentConversations();
    await getAgentConversation("conv_1");
    await deleteAgentConversation("conv_1");

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/agent/conversations",
    );
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      pageId: "page_welcome",
    });
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/agent/conversations?limit=50",
    );
    expect(fetchMock.mock.calls[2][0]).toBe(
      "/api/agent/conversations/conv_1",
    );
    expect(fetchMock.mock.calls[3][1].method).toBe("DELETE");
  });
});
