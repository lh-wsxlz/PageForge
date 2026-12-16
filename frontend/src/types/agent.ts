import type { PageDocument } from "@/types/page";

export interface ValidationIssue {
  code: string;
  path: string;
  message: string;
}

export interface NodeChange {
  id: string;
  componentId: string;
  displayName?: string;
}

export interface MovedNodeChange {
  id: string;
  fromParentId?: string;
  fromIndex: number;
  toParentId?: string;
  toIndex: number;
}

export interface ChangedNode {
  id: string;
  fields: string[];
}

export interface PatchDiff {
  addedNodes: NodeChange[];
  removedNodes: NodeChange[];
  movedNodes: MovedNodeChange[];
  changedNodes: ChangedNode[];
  bindingsChanged: string[];
  eventsChanged: string[];
  stateChanged: boolean;
  pageNameChanged: boolean;
}

export interface PagePatchOperation {
  op: string;
  [key: string]: unknown;
}

export interface PagePatch {
  patchVersion: 1;
  baseRevision: string;
  summary: string;
  operations: PagePatchOperation[];
  warnings: string[];
}

export interface AgentPlan {
  intent: string;
  summary: string;
  targetNodeId?: string;
  targetPosition?: "before" | "inside" | "after";
}

export interface AgentTraceStep {
  node: string;
  status: string;
  message: string;
}

export interface AgentAssetSummary {
  id: string;
  kind: string;
  title: string;
  description: string;
}

export interface AgentRunResult {
  status: "awaiting_confirmation" | "failed";
  baseRevision: string;
  runId?: string;
  plan?: AgentPlan;
  patch?: PagePatch;
  diff?: PatchDiff;
  candidateRevision?: string;
  validationIssues: ValidationIssue[];
  repairAttempts: number;
  trace: AgentTraceStep[];
  assets: AgentAssetSummary[];
  idMappings: Record<string, string>;
  error?: string;
}

export type AgentStreamEvent =
  | { event: "run"; data: { runId: string } }
  | { event: "trace"; data: AgentTraceStep }
  | { event: "result"; data: AgentRunResult }
  | { event: "error"; data: { message: string } };

export interface PatchApplyResult {
  applied: boolean;
  previousRevision: string;
  revision?: string;
  issues: ValidationIssue[];
  page?: PageDocument;
  diff?: PatchDiff;
  idMappings: Record<string, string>;
}
