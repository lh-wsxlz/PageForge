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
  goal?: string;
  assumptions: string[];
  tasks: AgentTaskSpec[];
  finalAcceptanceCriteria: string[];
}

export interface AgentTaskSpec {
  id: string;
  title: string;
  objective: string;
  kind: "mutation" | "read_only" | "verification";
  dependsOn: string[];
  targetNodeIds: string[];
  acceptanceCriteria: string[];
  maxAttempts: number;
}

export interface AgentTaskProgress {
  taskId: string;
  status:
    | "pending"
    | "running"
    | "passed"
    | "revise"
    | "replanned"
    | "failed"
    | "skipped";
  attempts: number;
  summaries: string[];
  patchesApplied: number;
  lastReview?: AgentReviewDecision;
}

export interface AgentReviewDecision {
  decision: "pass" | "revise" | "replan" | "fail";
  summary: string;
  requiredChanges: string[];
  failedCriteria: string[];
}

export interface AgentTaskReview extends AgentReviewDecision {
  taskId: string;
  attempt: number;
}

export interface AgentTraceStep {
  node: string;
  status: string;
  message: string;
  agent?: string;
  taskId?: string;
}

export type AgentModelRole =
  | "planner"
  | "executor"
  | "reviewer"
  | "component"
  | "unknown";

export interface AgentModelCall {
  sequence: number;
  agent: AgentModelRole;
  stage: string;
  model: string;
  status: "completed" | "failed";
  taskId?: string;
  attempt?: number;
  roundIndex: number;
  inputTokens?: number | null;
  outputTokens?: number | null;
  totalTokens?: number | null;
}

export interface AgentTokenUsage {
  modelCalls: number;
  reportedCalls: number;
  inputTokens?: number | null;
  outputTokens?: number | null;
  totalTokens?: number | null;
}

export interface AgentAssetSummary {
  id: string;
  kind: string;
  title: string;
  description: string;
}

export interface AgentRunResult {
  status: "awaiting_confirmation" | "failed" | "cancelled";
  baseRevision: string;
  runId?: string;
  plan?: AgentPlan;
  patch?: PagePatch;
  patches: PagePatch[];
  diff?: PatchDiff;
  candidateRevision?: string;
  validationIssues: ValidationIssue[];
  repairAttempts: number;
  replanCount: number;
  stateVersion: number;
  totalToolRounds: number;
  tokenUsage?: AgentTokenUsage;
  modelCalls?: AgentModelCall[];
  taskProgress: AgentTaskProgress[];
  reviews: AgentTaskReview[];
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
