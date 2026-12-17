import type {
  ApiOperationSpec,
  ScriptModuleRuntime,
} from "@/types/page";

const apiBase = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export interface ScriptModuleDetail extends ScriptModuleRuntime {
  description: string;
  source: string;
  createdAt: string;
}

export interface ApiOperationView extends ApiOperationSpec {
  createdAt: string;
}

export interface ScriptModuleSaveRequest {
  id: string;
  baseVersion?: string;
  summary: string;
  title: string;
  description: string;
  source: string;
}

export interface ApiOperationSaveRequest {
  id: string;
  baseVersion?: string;
  summary: string;
  title: string;
  description: string;
  method: ApiOperationSpec["method"];
  path: string;
  authMode: ApiOperationSpec["authMode"];
  headers: Record<string, string>;
  timeoutMs: number;
  responseMode: ApiOperationSpec["responseMode"];
}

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
        : `集成模块请求失败（${response.status}）`,
    );
  }
  return body as T;
}

export function listScriptModules(): Promise<ScriptModuleDetail[]> {
  return requestJson("/api/script-modules");
}

export function saveScriptModule(
  request: ScriptModuleSaveRequest,
): Promise<ScriptModuleDetail> {
  return requestJson("/api/script-modules", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
}

export function deleteScriptModule(id: string): Promise<unknown> {
  return requestJson(
    `/api/script-modules/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}

export function listApiOperations(): Promise<ApiOperationView[]> {
  return requestJson("/api/api-operations");
}

export function saveApiOperation(
  request: ApiOperationSaveRequest,
): Promise<ApiOperationView> {
  return requestJson("/api/api-operations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
}

export function deleteApiOperation(id: string): Promise<unknown> {
  return requestJson(
    `/api/api-operations/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}

export function generateScriptDraft(
  instruction: string,
  moduleId?: string,
  baseVersion?: string,
): Promise<ScriptModuleSaveRequest> {
  return requestJson("/api/agent/script/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction, moduleId, baseVersion }),
  });
}

export function generateApiOperationDraft(
  instruction: string,
  moduleId?: string,
  baseVersion?: string,
): Promise<ApiOperationSaveRequest> {
  return requestJson("/api/agent/api-operation/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction, moduleId, baseVersion }),
  });
}
