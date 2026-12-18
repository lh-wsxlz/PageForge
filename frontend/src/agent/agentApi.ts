import type {
  AgentAuditEvent,
  AgentChangeSetPreview,
  AgentConversationDetail,
  AgentConversationSummary,
  AgentEvaluationCase,
  AgentEvaluationReport,
  AgentFeedbackInput,
  AgentFeedbackResult,
  AgentInsights,
  AgentRunRecord,
  AgentRunResult,
  AgentStreamEvent,
  AgentTraceStep,
  PagePatch,
  PatchApplyResult,
} from "@/types/agent";
import type { PageDocument } from "@/types/page";

const apiBase = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBase}${path}`);
  const body = (await response.json().catch(() => null)) as
    | { detail?: unknown }
    | null;
  if (!response.ok) {
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : `Agent API 请求失败（${response.status}）`;
    throw new Error(detail);
  }
  return body as T;
}

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = (await response.json().catch(() => null)) as
    | { detail?: unknown }
    | null;
  if (!response.ok) {
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : `Agent API 请求失败（${response.status}）`;
    throw new Error(detail);
  }
  return body as T;
}

export function generateAgentPatch(
  page: PageDocument,
  instruction: string,
  selectedNodeId?: string,
  conversationId?: string,
  allowClarification = true,
): Promise<AgentRunResult> {
  return postJson<AgentRunResult>("/api/agent/generate", {
    page,
    instruction,
    selectedNodeId,
    conversationId,
    allowClarification,
  });
}

async function consumeSse(
  response: Response,
  onEvent: (event: string, data: unknown) => void,
): Promise<void> {
  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("浏览器没有收到 Agent 流式响应。");
  }

  const decoder = new TextDecoder();
  let buffer = "";
  const dispatch = (block: string): void => {
    let event = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (!line || line.startsWith(":")) {
        continue;
      }
      const separator = line.indexOf(":");
      const field = separator === -1 ? line : line.slice(0, separator);
      const rawValue = separator === -1 ? "" : line.slice(separator + 1);
      const value = rawValue.startsWith(" ") ? rawValue.slice(1) : rawValue;
      if (field === "event") {
        event = value;
      } else if (field === "data") {
        data.push(value);
      }
    }
    if (data.length) {
      try {
        onEvent(event, JSON.parse(data.join("\n")));
      } catch (error) {
        throw new Error(
          error instanceof Error
            ? `无法解析 Agent 流事件：${error.message}`
            : "无法解析 Agent 流事件。",
        );
      }
    }
  };

  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      dispatch(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");
    }
    if (done) {
      break;
    }
  }
  if (buffer.trim()) {
    dispatch(buffer);
  }
  reader.releaseLock();
}

async function consumeAgentResultStream(
  response: Response,
  onEvent: (event: AgentStreamEvent) => void,
  fallbackError: string,
): Promise<AgentRunResult> {
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: unknown }
      | null;
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : `${fallbackError}（${response.status}）`,
    );
  }

  let result: AgentRunResult | null = null;
  let streamError = "";
  await consumeSse(response, (event, data) => {
    if (event === "run") {
      onEvent({ event: "run", data: data as { runId: string } });
    } else if (event === "trace") {
      onEvent({ event: "trace", data: data as AgentTraceStep });
    } else if (event === "result") {
      result = data as AgentRunResult;
      onEvent({ event: "result", data: result });
    } else if (event === "error") {
      streamError =
        typeof data === "object" &&
        data !== null &&
        "message" in data &&
        typeof data.message === "string"
          ? data.message
          : "Agent 流执行失败。";
      onEvent({
        event: "error",
        data: { message: streamError },
      });
    }
  });
  if (streamError) {
    throw new Error(streamError);
  }
  if (!result) {
    throw new Error("Agent 流结束但没有返回结果。");
  }
  return result;
}

export async function generateAgentPatchStream(
  page: PageDocument,
  instruction: string,
  selectedNodeId: string | undefined,
  onEvent: (event: AgentStreamEvent) => void,
  conversationId?: string,
  allowClarification = true,
): Promise<AgentRunResult> {
  const response = await fetch(`${apiBase}/api/agent/generate/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page,
      instruction,
      selectedNodeId,
      conversationId,
      ...(allowClarification ? {} : { allowClarification: false }),
    }),
  });
  return consumeAgentResultStream(
    response,
    onEvent,
    "Agent 流请求失败",
  );
}

export async function resumeAgentRunStream(
  runId: string,
  onEvent: (event: AgentStreamEvent) => void,
): Promise<AgentRunResult> {
  const response = await fetch(
    `${apiBase}/api/agent/runs/${encodeURIComponent(runId)}/resume/stream`,
    { method: "POST" },
  );
  return consumeAgentResultStream(
    response,
    onEvent,
    "继续 Agent 运行失败",
  );
}

export async function listAgentConversations(
  limit = 50,
): Promise<AgentConversationSummary[]> {
  return getJson<AgentConversationSummary[]>(
    `/api/agent/conversations?limit=${limit}`,
  );
}

export async function createAgentConversation(
  pageId?: string,
): Promise<AgentConversationSummary> {
  return postJson<AgentConversationSummary>(
    "/api/agent/conversations",
    { pageId },
  );
}

export async function getAgentConversation(
  conversationId: string,
): Promise<AgentConversationDetail> {
  return getJson<AgentConversationDetail>(
    `/api/agent/conversations/${encodeURIComponent(conversationId)}`,
  );
}

export async function renameAgentConversation(
  conversationId: string,
  title: string,
): Promise<AgentConversationSummary> {
  const response = await fetch(
    `${apiBase}/api/agent/conversations/${encodeURIComponent(conversationId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    },
  );
  if (!response.ok) {
    throw new Error(`重命名对话失败（${response.status}）`);
  }
  return (await response.json()) as AgentConversationSummary;
}

export async function deleteAgentConversation(
  conversationId: string,
): Promise<void> {
  const response = await fetch(
    `${apiBase}/api/agent/conversations/${encodeURIComponent(conversationId)}`,
    { method: "DELETE" },
  );
  if (!response.ok) {
    throw new Error(`删除对话失败（${response.status}）`);
  }
}

export function getAgentRun(runId: string): Promise<AgentRunRecord> {
  return getJson<AgentRunRecord>(
    `/api/agent/runs/${encodeURIComponent(runId)}`,
  );
}

export async function cancelAgentRun(
  runId: string,
): Promise<{ runId: string; status: string }> {
  const response = await fetch(
    `${apiBase}/api/agent/runs/${encodeURIComponent(runId)}/cancel`,
    { method: "POST" },
  );
  if (!response.ok) {
    throw new Error(`暂停 Agent 运行失败（${response.status}）`);
  }
  return (await response.json()) as {
    runId: string;
    status: string;
  };
}

export async function appendAgentInstruction(
  runId: string,
  instruction: string,
): Promise<{ runId: string; status: string; message: string }> {
  return postJson(
    `/api/agent/runs/${encodeURIComponent(runId)}/instructions`,
    { instruction },
  );
}

export async function signalAgentPageChanged(
  runId: string,
  revision: string,
): Promise<{ runId: string; status: string; message: string }> {
  return postJson(
    `/api/agent/runs/${encodeURIComponent(runId)}/page-changed`,
    { revision },
  );
}

export function applyAgentRun(
  runId: string,
  confirmHighRisk = false,
): Promise<PatchApplyResult> {
  return postJson<PatchApplyResult>(
    `/api/agent/runs/${encodeURIComponent(runId)}/apply`,
    confirmHighRisk ? { confirmHighRisk: true } : {},
  );
}

export function submitAgentFeedback(
  input: AgentFeedbackInput,
): Promise<AgentFeedbackResult> {
  return postJson<AgentFeedbackResult>("/api/agent/feedback", input);
}

export function applyPagePatch(
  page: PageDocument,
  patch: PagePatch,
): Promise<PatchApplyResult> {
  return postJson<PatchApplyResult>("/api/page-patches/apply", {
    page,
    patch,
  });
}

export function getAgentChangeSetPreview(
  runId: string,
): Promise<AgentChangeSetPreview> {
  return getJson<AgentChangeSetPreview>(
    `/api/agent/runs/${encodeURIComponent(runId)}/changeset`,
  );
}

export function getAgentAuditEvents(
  runId: string,
): Promise<AgentAuditEvent[]> {
  return getJson<AgentAuditEvent[]>(
    `/api/agent/runs/${encodeURIComponent(runId)}/audit`,
  );
}

export function getAgentInsights(): Promise<AgentInsights> {
  return getJson<AgentInsights>("/api/agent/insights");
}

export function getAgentEvaluationCases(): Promise<AgentEvaluationCase[]> {
  return getJson<AgentEvaluationCase[]>("/api/agent/evaluations/cases");
}

export function getAgentEvaluationReports(): Promise<AgentEvaluationReport[]> {
  return getJson<AgentEvaluationReport[]>("/api/agent/evaluations");
}

export function runOfflineAgentEvaluation(): Promise<AgentEvaluationReport> {
  return postJson<AgentEvaluationReport>(
    "/api/agent/evaluations/offline",
    {},
  );
}
