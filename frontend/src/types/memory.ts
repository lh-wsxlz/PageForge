export type MemoryKind =
  | "preference"
  | "project_fact"
  | "task_summary"
  | "compressed";

export type MemorySource = "user" | "agent" | "feedback";

export interface MemoryItem {
  id: number;
  projectId: string;
  kind: MemoryKind;
  content: string;
  source: MemorySource;
  pinned: boolean;
  importance: number;
  hits: number;
  createdAt: string;
  updatedAt: string;
  expiresAt?: string | null;
}

export interface MemoryCreateInput {
  projectId?: string;
  kind: MemoryKind;
  content: string;
  importance: number;
  ttlDays?: number | null;
  source?: MemorySource;
  pinned?: boolean;
}

export interface MemoryUpdateInput {
  kind?: MemoryKind;
  content?: string;
  importance?: number;
  ttlDays?: number | null;
  pinned?: boolean;
}

export interface MemoryCompressionSource {
  id: number;
  updatedAt: string;
}

export interface MemoryCompressionPreview {
  canApply: boolean;
  summary: string;
  sources: MemoryCompressionSource[];
  remaining: number;
  candidateCount: number;
  model: string;
  inputTokens?: number | null;
  outputTokens?: number | null;
  totalTokens?: number | null;
  reason: string;
}

export interface MemoryCompressionResult {
  compressed: number;
  remaining: number;
  deletedExpired: number;
}
