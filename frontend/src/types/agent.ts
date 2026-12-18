import type { PageDocument } from "@/types/page";
import type { ReusableModuleCandidate } from "@/types/module";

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
  clarification?: AgentClarification | null;
}

export interface AgentClarification {
  question: string;
  assumptions: string[];
  allowDefaultPlan: boolean;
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
  artifactKinds?: Array<"page" | "component" | "script" | "api">;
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
  | "memory"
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
  retryIndex?: number;
  inputTokens?: number | null;
  outputTokens?: number | null;
  totalTokens?: number | null;
  errorCode?: string | null;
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
  version?: string | null;
}

export interface ChangeSetResourceDraft {
  key: string;
  kind: "component" | "script" | "api";
  id: string;
  mode: "create" | "update";
  baseVersion?: string | null;
  summary: string;
  title: string;
  description?: string;
  [key: string]: unknown;
}

export interface AgentChangeSet {
  changeSetVersion: 1;
  baseRevision: string;
  summary: string;
  pagePatches: PagePatch[];
  resourceDrafts: ChangeSetResourceDraft[];
}

export interface ChangeSetResourcePreview {
  key: string;
  kind: "component" | "script" | "api";
  id: string;
  mode: "create" | "update";
  baseVersion?: string | null;
  plannedVersion?: string | null;
  title: string;
  summary: string;
  valid: boolean;
  issues: ValidationIssue[];
}

export interface AgentChangeSetPreview {
  runId: string;
  baseRevision: string;
  summary: string;
  resources: ChangeSetResourcePreview[];
  pagePatchCount: number;
  valid: boolean;
  issues: ValidationIssue[];
}

export interface AgentChangeRisk {
  level: "low" | "high";
  requiresConfirmation: boolean;
  reasons: string[];
  existingNodeCount: number;
  removedNodeCount: number;
  addedNodeCount: number;
}

export interface AgentRunResult {
  status:
    | "awaiting_confirmation"
    | "needs_clarification"
    | "failed"
    | "cancelled";
  baseRevision: string;
  runId?: string;
  conversationId?: string;
  plan?: AgentPlan;
  patch?: PagePatch;
  patches: PagePatch[];
  changeSet?: AgentChangeSet;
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
  usedAssets?: AgentAssetSummary[];
  reuseCandidates?: ReusableModuleCandidate[];
  idMappings: Record<string, string>;
  error?: string;
  errorCode?: string;
  canResume?: boolean;
  changeRisk?: AgentChangeRisk;
  durationMs?: number;
}

export type AgentFeedbackTag =
  | "roundness"
  | "color"
  | "layout"
  | "typography"
  | "interaction"
  | "code"
  | "other";

export interface AgentFeedbackInput {
  runId: string;
  tags: AgentFeedbackTag[];
  comment: string;
  remember: boolean;
  preference?: string;
}

export interface AgentFeedbackResult {
  saved: boolean;
  memory?: {
    id: number;
    kind: string;
    content: string;
  } | null;
  message: string;
}

export type AgentStreamEvent =
  | {
      event: "run";
      data: { runId: string; conversationId?: string | null };
    }
  | { event: "trace"; data: AgentTraceStep }
  | { event: "result"; data: AgentRunResult }
  | { event: "error"; data: { message: string } };

export interface AgentRunRecord {
  id: string;
  pageId?: string | null;
  instruction: string;
  status: string;
  result?: AgentRunResult | null;
  error?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface AgentConversationMessage {
  id: number;
  conversationId: string;
  role: "user" | "assistant";
  content: string;
  status?: string | null;
  runId?: string | null;
  createdAt: string;
  pending?: boolean;
}

export interface AgentConversationSummary {
  id: string;
  pageId?: string | null;
  title: string;
  lastMessage: string;
  messageCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface AgentConversationDetail {
  id: string;
  pageId?: string | null;
  title: string;
  createdAt: string;
  updatedAt: string;
  messages: AgentConversationMessage[];
}

export interface PatchApplyResult {
  applied: boolean;
  previousRevision: string;
  revision?: string;
  issues: ValidationIssue[];
  page?: PageDocument;
  diff?: PatchDiff;
  idMappings: Record<string, string>;
  resourceVersions?: Record<string, string>;
  usedAssets?: AgentAssetSummary[];
  reuseCandidates?: ReusableModuleCandidate[];
}

export interface AgentAuditEvent {
  id: number;
  runId: string;
  sequence: number;
  eventType: string;
  status: string;
  stage?: string | null;
  taskId?: string | null;
  summary: string;
  payload: Record<string, unknown>;
  createdAt: string;
}

export interface AgentRunInsight {
  id: string;
  pageId?: string | null;
  instruction: string;
  status: string;
  modelCalls: number;
  totalTokens?: number | null;
  durationMs?: number | null;
  error?: string | null;
  errorCode?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface AgentInsights {
  totalRuns: number;
  awaitingConfirmation: number;
  applied: number;
  failed: number;
  cancelled: number;
  appliedRate: number;
  totalModelCalls: number;
  reportedModelCalls: number;
  totalTokens?: number | null;
  averageTokensPerRun?: number | null;
  averageDurationMs?: number | null;
  recentRuns: AgentRunInsight[];
}

export interface AgentEvaluationReport {
  id: string;
  model: string;
  mode: string;
  report: Record<string, unknown>;
  createdAt: string;
}

export interface AgentEvaluationCase {
  id: string;
  category: string;
  instruction: string;
}
