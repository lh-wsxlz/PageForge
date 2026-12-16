import type {
  CodePatchRequest,
  CodePatchResult,
  CustomComponentDetail,
  CustomComponentVersionView,
} from "@/types/component";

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
        : `组件请求失败（${response.status}）`,
    );
  }
  return body as T;
}

export function listCustomComponents(): Promise<
  CustomComponentVersionView[]
> {
  return requestJson("/api/custom-components");
}

export function getCustomComponentVersion(
  componentId: string,
  version: string,
): Promise<CustomComponentDetail> {
  return requestJson(
    `/api/custom-components/${encodeURIComponent(componentId)}/versions/${encodeURIComponent(version)}`,
  );
}

export function generateComponentPatch(
  instruction: string,
  componentId?: string,
  baseVersion?: string,
): Promise<CodePatchRequest> {
  return requestJson("/api/agent/component/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction, componentId, baseVersion }),
  });
}

export function validateComponentPatch(
  patch: CodePatchRequest,
): Promise<CodePatchResult> {
  return requestJson("/api/custom-components/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export function saveComponentPatch(
  patch: CodePatchRequest,
): Promise<CodePatchResult> {
  return requestJson("/api/custom-components/versions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export function deleteCustomComponent(
  componentId: string,
): Promise<{ componentId: string; deleted: boolean }> {
  return requestJson(
    `/api/custom-components/${encodeURIComponent(componentId)}`,
    { method: "DELETE" },
  );
}

export function componentPreviewUrl(previewId: string): string {
  return `${apiBase}/api/custom-components/previews/${encodeURIComponent(previewId)}/`;
}
