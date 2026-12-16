import type { DesignTokenAsset, PageDocument } from "@/types/page";

export interface WorkspaceResponse {
  projectId: string;
  page: PageDocument;
  pageVersion: number;
  pageRevision: string;
  customPresets: import("@/types/page").ComponentPreset[];
  hiddenPresetIds: string[];
  designTokens: DesignTokenAsset[];
}

export interface PageSaveResult {
  pageId: string;
  revision: string;
  version: number;
  createdVersion: boolean;
}

export interface PageVersionItem {
  id: number;
  version: number;
  revision: string;
  label: string;
  createdAt: string;
}

export interface PageVersionList {
  pageId: string;
  items: PageVersionItem[];
}
