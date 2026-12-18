import type { DesignTokenAsset, PageDocument } from "@/types/page";
import type {
  ExportVerificationResult,
  PageSaveResult,
  PageVersionList,
  WorkspaceResponse,
} from "@/types/workspace";
import type { ComponentPreset } from "@/types/page";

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
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : `后端请求失败（${response.status}）`;
    throw new Error(detail);
  }
  return body as T;
}

export function getWorkspace(pageId?: string): Promise<WorkspaceResponse> {
  const query = pageId ? `?pageId=${encodeURIComponent(pageId)}` : "";
  return requestJson<WorkspaceResponse>(`/api/workspace${query}`);
}

export function savePageToServer(
  page: PageDocument,
  label = "自动保存",
): Promise<PageSaveResult> {
  return requestJson<PageSaveResult>("/api/pages/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page, label, createVersion: true }),
  });
}

export function getPageVersions(
  pageId: string,
): Promise<PageVersionList> {
  return requestJson<PageVersionList>(
    `/api/pages/${encodeURIComponent(pageId)}/versions`,
  );
}

export function rollbackPageVersion(
  pageId: string,
  versionId: number,
): Promise<PageSaveResult> {
  return requestJson<PageSaveResult>(
    `/api/pages/${encodeURIComponent(pageId)}/rollback`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ versionId }),
    },
  );
}

export function syncPresetAssets(
  customPresets: ComponentPreset[],
  hiddenPresetIds: string[],
): Promise<unknown> {
  return requestJson("/api/assets/presets/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ customPresets, hiddenPresetIds }),
  });
}

export function syncDesignTokens(
  tokens: DesignTokenAsset[],
): Promise<DesignTokenAsset[]> {
  return requestJson<DesignTokenAsset[]>("/api/assets/tokens/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tokens }),
  });
}

export async function exportProject(
  page: PageDocument,
): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(`${apiBase}/api/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page }),
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: unknown }
      | null;
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : `导出失败（${response.status}）`,
    );
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? "pageforge-export.zip",
  };
}

export async function verifyProjectExport(
  page: PageDocument,
): Promise<ExportVerificationResult> {
  return requestJson<ExportVerificationResult>("/api/export/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page }),
  });
}
