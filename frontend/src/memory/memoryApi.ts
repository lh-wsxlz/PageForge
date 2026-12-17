import type {
  MemoryCompressionPreview,
  MemoryCompressionResult,
  MemoryCreateInput,
  MemoryItem,
  MemoryUpdateInput,
} from "@/types/memory";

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
        : `记忆服务请求失败（${response.status}）`,
    );
  }
  return body as T;
}

export function listMemories(filters?: {
  q?: string;
  kind?: string;
  source?: string;
}): Promise<MemoryItem[]> {
  const params = new URLSearchParams();
  if (filters?.q) params.set("q", filters.q);
  if (filters?.kind) params.set("kind", filters.kind);
  if (filters?.source) params.set("source", filters.source);
  const query = params.toString();
  return requestJson<MemoryItem[]>(
    `/api/memory${query ? `?${query}` : ""}`,
  );
}

export function createMemory(input: MemoryCreateInput): Promise<MemoryItem> {
  return requestJson<MemoryItem>("/api/memory", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export function updateMemory(
  memoryId: number,
  input: MemoryUpdateInput,
): Promise<MemoryItem> {
  return requestJson<MemoryItem>(`/api/memory/${memoryId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteMemory(memoryId: number): Promise<void> {
  await requestJson<{ deleted: boolean }>(`/api/memory/${memoryId}`, {
    method: "DELETE",
  });
}

export function cleanupExpiredMemories(): Promise<{ deleted: number }> {
  return requestJson<{ deleted: number }>("/api/memory/cleanup", {
    method: "POST",
  });
}

export function previewAgentMemoryCompression(): Promise<MemoryCompressionPreview> {
  return requestJson<MemoryCompressionPreview>(
    "/api/memory/compress/preview",
    { method: "POST" },
  );
}

export function applyAgentMemoryCompression(input: {
  summary: string;
  sources: { id: number; updatedAt: string }[];
}): Promise<MemoryCompressionResult> {
  return requestJson<MemoryCompressionResult>("/api/memory/compress/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}
