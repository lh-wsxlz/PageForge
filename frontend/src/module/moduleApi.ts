import type {
  ReusableModuleSaveResult,
  ReusableModuleSummary,
} from "@/types/module";

const apiBase = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  const body = (await response.json().catch(() => null)) as
    | { detail?: unknown }
    | null;
  if (!response.ok) {
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : `资源请求失败（${response.status}）`,
    );
  }
  return body as T;
}

export async function listReusableModules(
  includeDisabled = true,
): Promise<ReusableModuleSummary[]> {
  const query = includeDisabled ? "?includeDisabled=true" : "";
  const result = await requestJson<{ items: ReusableModuleSummary[] }>(
    `/api/reusable-modules${query}`,
  );
  return result.items;
}

export function updateReusableModule(
  moduleId: string,
  patch: Partial<{
    title: string;
    description: string;
    tags: string[];
    enabled: boolean;
  }>,
): Promise<ReusableModuleSummary> {
  return requestJson<ReusableModuleSummary>(
    `/api/reusable-modules/${encodeURIComponent(moduleId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    },
  );
}

export function deleteReusableModule(moduleId: string): Promise<unknown> {
  return requestJson(
    `/api/reusable-modules/${encodeURIComponent(moduleId)}`,
    { method: "DELETE" },
  );
}

export function saveReuseCandidate(
  runId: string,
  candidateId: string,
): Promise<ReusableModuleSaveResult> {
  return requestJson<ReusableModuleSaveResult>(
    (
      `/api/agent/runs/${encodeURIComponent(runId)}/reuse-candidates/` +
      `${encodeURIComponent(candidateId)}/save`
    ),
    { method: "POST" },
  );
}
