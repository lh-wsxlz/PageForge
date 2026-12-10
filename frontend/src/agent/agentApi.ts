import type {
  AgentRunResult,
  PagePatch,
  PatchApplyResult,
} from "@/types/agent";
import type { PageDocument } from "@/types/page";

const apiBase = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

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
): Promise<AgentRunResult> {
  return postJson<AgentRunResult>("/api/agent/generate", {
    page,
    instruction,
    selectedNodeId,
  });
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
