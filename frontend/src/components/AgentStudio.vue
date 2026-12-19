<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";

import {
  createAgentConversation,
  deleteAgentConversation,
  getAgentChangeSetPreview,
  getAgentConversation,
  listAgentConversations,
  renameAgentConversation,
  submitAgentFeedback,
} from "@/agent/agentApi";
import { saveReuseCandidate } from "@/module/moduleApi";
import { componentById } from "@/registry/components";
import type {
  AgentAssetSummary,
  AgentChangeSetPreview,
  AgentConversationMessage,
  AgentConversationSummary,
  AgentFeedbackTag,
  AgentModelCall,
  AgentRunResult,
  AgentTraceStep,
  ChangeSetResourcePreview,
  NodeChange,
} from "@/types/agent";
import type { ReusableModuleCandidate } from "@/types/module";

const props = defineProps<{
  busy: boolean;
  result: AgentRunResult | null;
  error: string;
  notice: string;
  selectedLabel: string;
  pageId: string;
  canCancel: boolean;
  pausing?: boolean;
  readonlyResult?: boolean;
  historyRevision?: number;
  reuseCandidates?: ReusableModuleCandidate[];
  usedAssets?: AgentAssetSummary[];
  candidateRunId?: string | null;
  liveTraces?: AgentTraceStep[];
}>();

const emit = defineEmits<{
  run: [instruction: string, conversationId?: string];
  resume: [runId: string];
  amend: [instruction: string];
  cancel: [];
  confirm: [];
  discard: [];
  reset: [];
  openRun: [runId: string];
  clarify: [answer: string];
}>();

const instruction = ref("");
const instructionInput = ref<HTMLTextAreaElement | null>(null);
const composingInstruction = ref(false);
const changeSetPreview = ref<AgentChangeSetPreview | null>(null);
const historyOpen = ref(false);
const conversations = ref<AgentConversationSummary[]>([]);
const activeConversationId = ref<string | null>(null);
const chatMessages = ref<AgentConversationMessage[]>([]);
const historyLoading = ref(false);
const historyError = ref("");
const preparingConversation = ref(false);
const chatViewport = ref<HTMLElement | null>(null);
const clarificationAnswer = ref("");
const feedbackRunId = ref<string | null>(null);
const feedbackComment = ref("");
const feedbackTags = ref<AgentFeedbackTag[]>([]);
const feedbackRemember = ref(true);
const feedbackBusy = ref(false);
const feedbackError = ref("");
const feedbackSaved = ref<Record<string, string>>({});
const savingCandidateId = ref<string | null>(null);
const candidateError = ref("");
const savedCandidates = ref<Record<string, string>>({});
const dismissedCandidates = ref<string[]>([]);
let messageLoadSequence = 0;
const feedbackOptions: Array<{
  id: AgentFeedbackTag;
  label: string;
}> = [
  { id: "roundness", label: "圆角" },
  { id: "color", label: "配色" },
  { id: "layout", label: "布局" },
  { id: "typography", label: "排版" },
  { id: "interaction", label: "交互" },
  { id: "code", label: "代码" },
  { id: "other", label: "其他" },
];
const quickPrompts = [
  "在这里添加一个按钮",
  "把页面改名为订单中心",
  "用现有组件做一个登录页面",
];

type LiveStageIndex = 0 | 1 | 2 | 3;

interface LiveStatusView {
  stage: LiveStageIndex;
  eyebrow: string;
  title: string;
  detail: string;
}

const liveStageNames = ["规划", "执行", "校验", "审查"] as const;
const elapsedSeconds = ref(0);
let elapsedTimer: number | undefined;

const recentLiveTraces = computed(() =>
  [...(props.liveTraces ?? [])].reverse().slice(0, 4),
);

const elapsedLabel = computed(() => {
  const minutes = Math.floor(elapsedSeconds.value / 60);
  const seconds = elapsedSeconds.value % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
});

const liveStatus = computed<LiveStatusView>(() => {
  const traces = props.liveTraces ?? [];
  const current = describeLiveTrace(traces[traces.length - 1]);
  if (props.pausing) {
    return {
      ...current,
      eyebrow: "暂停",
      title: "正在等待安全点暂停",
      detail: "未提交的当前步骤会被丢弃，已完成任务和检查点会保留。",
    };
  }
  return current;
});

const liveStageItems = computed(() =>
  liveStageNames.map((label, index) => ({
    label,
    status:
      index < liveStatus.value.stage
        ? "done"
        : index === liveStatus.value.stage
          ? "current"
          : "pending",
  })),
);

function compactLiveMessage(message: string, limit = 130): string {
  const normalized = message.replace(/\s+/g, " ").trim();
  if (normalized.length <= limit) {
    return normalized;
  }
  return `${normalized.slice(0, limit - 1)}…`;
}

function describeLiveTrace(trace?: AgentTraceStep): LiveStatusView {
  if (!trace) {
    return {
      stage: 0,
      eyebrow: "规划",
      title: "正在理解需求",
      detail: "Planner 正在拆解任务并确定执行顺序。",
    };
  }

  const message = compactLiveMessage(trace.message);
  switch (trace.node) {
    case "prepare_run":
      return {
        stage: 0,
        eyebrow: "准备",
        title: "正在准备 Agent 上下文",
        detail: message,
      };
    case "resume_run":
      return {
        stage: 0,
        eyebrow: "恢复",
        title: "正在从检查点恢复执行",
        detail: message,
      };
    case "normalize_request":
    case "build_context":
      return {
        stage: 0,
        eyebrow: "规划",
        title: "正在加载页面与组件资源",
        detail: message,
      };
    case "retrieve_assets":
      return {
        stage: 0,
        eyebrow: "规划",
        title: "正在生成任务计划",
        detail: "Planner 正在拆分任务并确定依赖关系。",
      };
    case "plan_tasks":
      return {
        stage: 0,
        eyebrow: "规划",
        title: "正在校验执行计划",
        detail: message,
      };
    case "validate_execution_plan":
      return {
        stage: 1,
        eyebrow: "执行",
        title: "正在选择下一项任务",
        detail: message,
      };
    case "select_task": {
      const taskMatch = trace.message.match(
        /^开始任务[“"](.+?)[”"]（第\s*(\d+)\s*次尝试）/,
      );
      if (taskMatch) {
        return {
          stage: 1,
          eyebrow: "执行",
          title: `正在执行：${taskMatch[1]}`,
          detail: `第 ${taskMatch[2]} 次尝试`,
        };
      }
      if (trace.message.includes("所有任务均已处理")) {
        return {
          stage: 3,
          eyebrow: "最终校验",
          title: "正在生成最终修改预览",
          detail: "整理累计 Patch、Diff 与资源版本。",
        };
      }
      return {
        stage: 1,
        eyebrow: "执行",
        title: "正在推进任务",
        detail: message,
      };
    }
    case "execute_task":
      return {
        stage: 2,
        eyebrow: "校验",
        title: "正在校验修改结果",
        detail: "检查 Patch、页面语义、组件版本和事件引用。",
      };
    case "deterministic_gate":
      if (trace.status === "error") {
        return {
          stage: 1,
          eyebrow: "返工",
          title: "正在处理校验反馈",
          detail: message,
        };
      }
      return {
        stage: 3,
        eyebrow: "审查",
        title: "正在审查任务结果",
        detail: "Reviewer 正在检查验收条件与用户偏好。",
      };
    case "review_task":
      if (trace.status === "error") {
        return {
          stage: 1,
          eyebrow: "返工",
          title: "正在处理审查意见",
          detail: message,
        };
      }
      return {
        stage: 3,
        eyebrow: "审查",
        title: "正在更新工作副本",
        detail: "将已通过的任务结果写入本次运行的工作副本。",
      };
    case "apply_review_decision":
      return {
        stage: 1,
        eyebrow: "协调",
        title: "正在推进下一项任务",
        detail: message,
      };
    case "replan_tasks":
      return {
        stage: 0,
        eyebrow: "重规划",
        title: "正在重新规划剩余任务",
        detail: message,
      };
    case "final_validation":
      return {
        stage: 3,
        eyebrow: "最终校验",
        title: "正在整理修改预览",
        detail: "最终页面校验完成后会交由你确认应用。",
      };
    default:
      return {
        stage: 1,
        eyebrow: "执行",
        title: "Agent 正在处理",
        detail: message,
      };
  }
}

function stopElapsedTimer(): void {
  if (elapsedTimer !== undefined && typeof window !== "undefined") {
    window.clearInterval(elapsedTimer);
  }
  elapsedTimer = undefined;
}

const status = computed(() => {
  if (props.busy) {
    return "运行中";
  }
  if (props.error) {
    return "未完成";
  }
  if (props.result?.canResume) {
    return props.result.status === "cancelled"
      ? "已暂停"
      : "可继续";
  }
  if (props.readonlyResult) {
    return "历史记录";
  }
  if (props.result?.status === "needs_clarification") {
    return "待澄清";
  }
  if (props.result?.status === "cancelled") {
    return "已中断";
  }
  if (props.result?.status === "failed") {
    return "未完成";
  }
  if (props.result?.status === "awaiting_confirmation") {
    return "待确认";
  }
  return "就绪";
});

const diffRows = computed(() => {
  const diff = props.result?.diff;
  if (!diff) {
    return [];
  }

  const rows: Array<{ label: string; detail: string; tone: string }> = [];
  if (diff.addedNodes.length) {
    rows.push({
      label: "新增",
      detail: diff.addedNodes.map(describeNode).join("、"),
      tone: "add",
    });
  }
  if (diff.removedNodes.length) {
    rows.push({
      label: "删除",
      detail: diff.removedNodes.map(describeNode).join("、"),
      tone: "remove",
    });
  }
  if (diff.movedNodes.length) {
    rows.push({
      label: "移动",
      detail: `${diff.movedNodes.length} 个节点调整了父级或顺序`,
      tone: "move",
    });
  }
  if (diff.changedNodes.length) {
    const fields = new Set(diff.changedNodes.flatMap((node) => node.fields));
    rows.push({
      label: "修改",
      detail: [...fields].map(fieldLabel).join("、"),
      tone: "change",
    });
  }
  if (diff.bindingsChanged.length) {
    rows.push({
      label: "数据",
      detail: diff.bindingsChanged.join("、"),
      tone: "change",
    });
  }
  if (diff.eventsChanged.length) {
    rows.push({
      label: "事件",
      detail: diff.eventsChanged.join("、"),
      tone: "change",
    });
  }
  if (diff.stateChanged) {
    rows.push({ label: "状态", detail: "页面状态发生变化", tone: "change" });
  }
  if (diff.pageNameChanged) {
    rows.push({ label: "页面", detail: "页面名称发生变化", tone: "change" });
  }
  return rows;
});

const resourceRows = computed<ChangeSetResourcePreview[]>(() => {
  const result = props.result;
  if (!result?.changeSet?.resourceDrafts.length) {
    return [];
  }
  const previewByKey = new Map(
    (changeSetPreview.value?.resources ?? []).map((item) => [
      item.key,
      item,
    ]),
  );
  return result.changeSet.resourceDrafts.map((draft) => {
    const preview = previewByKey.get(draft.key);
    return {
      key: draft.key,
      kind: draft.kind,
      id: draft.id,
      mode: draft.mode,
      baseVersion: draft.baseVersion,
      plannedVersion: preview?.plannedVersion,
      title: draft.title,
      summary: draft.summary,
      valid: preview?.valid ?? true,
      issues: preview?.issues ?? [],
    };
  });
});

watch(
  () => [props.result?.runId, props.result?.status] as const,
  async ([runId, status]) => {
    clarificationAnswer.value = "";
    changeSetPreview.value = null;
    if (
      !runId ||
      status !== "awaiting_confirmation" ||
      !props.result?.changeSet?.resourceDrafts.length
    ) {
      return;
    }
    try {
      changeSetPreview.value = await getAgentChangeSetPreview(runId);
    } catch {
      // Keep the ChangeSet summary usable if version enrichment fails.
    }
  },
  { immediate: true },
);

async function loadConversations(): Promise<void> {
  historyLoading.value = true;
  try {
    conversations.value = await listAgentConversations();
    if (
      activeConversationId.value &&
      !conversations.value.some(
        (item) => item.id === activeConversationId.value,
      )
    ) {
      activeConversationId.value = null;
      chatMessages.value = [];
    }
    historyError.value = "";
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : "加载对话记录失败。";
  } finally {
    historyLoading.value = false;
  }
}

async function loadActiveMessages(): Promise<void> {
  const conversationId = activeConversationId.value;
  if (!conversationId) {
    chatMessages.value = [];
    return;
  }
  const requestSequence = ++messageLoadSequence;
  try {
    const detail = await getAgentConversation(conversationId);
    if (
      requestSequence !== messageLoadSequence ||
      activeConversationId.value !== conversationId
    ) {
      return;
    }
    chatMessages.value = detail.messages;
    historyError.value = "";
    await scrollChatToBottom();
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : "加载对话内容失败。";
  }
}

async function scrollChatToBottom(): Promise<void> {
  await nextTick();
  if (chatViewport.value) {
    chatViewport.value.scrollTop =
      chatViewport.value.scrollHeight;
  }
}

async function selectConversation(
  conversation: AgentConversationSummary,
): Promise<void> {
  if (props.busy || preparingConversation.value) {
    return;
  }
  activeConversationId.value = conversation.id;
  instruction.value = "";
  composingInstruction.value = false;
  historyOpen.value = false;
  await loadActiveMessages();
  const lastRun = [...chatMessages.value]
    .reverse()
    .find((message) => message.runId);
  if (lastRun?.runId) {
    emit("openRun", lastRun.runId);
  } else {
    emit("reset");
  }
}

function newConversation(): void {
  if (props.busy || preparingConversation.value) {
    return;
  }
  messageLoadSequence += 1;
  activeConversationId.value = null;
  chatMessages.value = [];
  instruction.value = "";
  composingInstruction.value = false;
  historyError.value = "";
  historyOpen.value = false;
  emit("reset");
}

async function removeConversation(
  conversation: AgentConversationSummary,
): Promise<void> {
  if (props.busy || preparingConversation.value) {
    return;
  }
  if (
    typeof window !== "undefined" &&
    !window.confirm(`删除对话“${conversation.title}”？`)
  ) {
    return;
  }
  try {
    await deleteAgentConversation(conversation.id);
    if (activeConversationId.value === conversation.id) {
      messageLoadSequence += 1;
      activeConversationId.value = null;
      chatMessages.value = [];
      instruction.value = "";
      composingInstruction.value = false;
      emit("reset");
    }
    await loadConversations();
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : "删除对话失败。";
  }
}

async function renameConversation(
  conversation: AgentConversationSummary,
): Promise<void> {
  if (props.busy || typeof window === "undefined") {
    return;
  }
  const title = window.prompt("重命名对话", conversation.title)?.trim();
  if (!title || title === conversation.title) {
    return;
  }
  try {
    const updated = await renameAgentConversation(
      conversation.id,
      title,
    );
    conversations.value = conversations.value.map((item) =>
      item.id === conversation.id
        ? { ...item, title: updated.title }
        : item,
    );
    historyError.value = "";
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : "重命名对话失败。";
  }
}

function conversationTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function messageStatusLabel(status?: string | null): string {
  const labels: Record<string, string> = {
    running: "执行中",
    awaiting_confirmation: "待确认",
    needs_clarification: "待澄清",
    applied: "已应用",
    failed: "未完成",
    cancelled: "已暂停",
  };
  return status ? labels[status] ?? status : "";
}

watch(
  () =>
    [
      props.result?.runId,
      props.result?.conversationId,
      props.result?.status,
      props.error,
    ] as const,
  async ([, conversationId]) => {
    if (props.busy) {
      return;
    }
    if (conversationId) {
      activeConversationId.value = conversationId;
    }
    await loadConversations();
    if (activeConversationId.value) {
      await loadActiveMessages();
    }
  },
);

watch(
  () => props.historyRevision,
  async () => {
    if (props.busy) {
      return;
    }
    await loadConversations();
    if (activeConversationId.value) {
      await loadActiveMessages();
    }
  },
);

watch(
  () => props.candidateRunId,
  () => {
    savedCandidates.value = {};
    dismissedCandidates.value = [];
    candidateError.value = "";
  },
);

watch(
  () => props.busy,
  (busy) => {
    stopElapsedTimer();
    elapsedSeconds.value = 0;
    if (!busy || typeof window === "undefined") {
      return;
    }
    const startedAt = Date.now();
    elapsedTimer = window.setInterval(() => {
      elapsedSeconds.value = Math.floor(
        (Date.now() - startedAt) / 1000,
      );
    }, 1000);
  },
  { immediate: true },
);

onMounted(() => {
  void loadConversations();
});
onBeforeUnmount(stopElapsedTimer);

const canRun = computed(
  () =>
    !props.busy &&
    !preparingConversation.value &&
    !composingInstruction.value &&
    instruction.value.trim().length > 0,
);

const taskRows = computed(() => {
  const result = props.result;
  if (!result?.plan) {
    return [];
  }
  const progress = new Map(
    result.taskProgress.map((item) => [item.taskId, item]),
  );
  return result.plan.tasks.map((task, index) => {
    const current = progress.get(task.id);
    return {
      id: task.id,
      title: task.title,
      status: current?.status ?? "pending",
      attempts: current?.attempts ?? 0,
      review: current?.lastReview?.summary ?? "",
      index: index + 1,
    };
  });
});

const executionLabel = computed(() => {
  const result = props.result;
  if (!result) {
    return "";
  }
  if (result.replanCount > 0) {
    return `返工 ${result.repairAttempts} · 重规划 ${result.replanCount}`;
  }
  return result.repairAttempts
    ? `返工 ${result.repairAttempts} 次`
    : "一次通过";
});

const taskTitles = computed(
  () =>
    new Map(
      (props.result?.plan?.tasks ?? []).map((task) => [
        task.id,
        task.title,
      ]),
    ),
);

const modelCallRows = computed<AgentModelCall[]>(
  () => props.result?.modelCalls ?? [],
);

const tokenSummary = computed(() => {
  const calls = modelCallRows.value;
  if (!calls.length) {
    return null;
  }
  const usage = props.result?.tokenUsage;
  const reportedCalls =
    usage?.reportedCalls ??
    calls.filter(hasTokenUsage).length;
  return {
    modelCalls: usage?.modelCalls ?? calls.length,
    reportedCalls,
    inputTokens:
      usage?.inputTokens ?? sumCallTokens(calls, "inputTokens"),
    outputTokens:
      usage?.outputTokens ?? sumCallTokens(calls, "outputTokens"),
    totalTokens:
      usage?.totalTokens ?? sumCallTokens(calls, "totalTokens"),
    incomplete: reportedCalls < calls.length,
  };
});

function taskStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    pending: "等待",
    running: "执行中",
    passed: "通过",
    revise: "需返工",
    replanned: "已重规划",
    failed: "失败",
    skipped: "跳过",
  };
  return labels[status] ?? status;
}

function agentRoleLabel(agent: AgentModelCall["agent"]): string {
  const labels: Record<AgentModelCall["agent"], string> = {
    planner: "规划 Agent",
    executor: "执行 Agent",
    reviewer: "审查 Agent",
    component: "组件 Agent",
    memory: "记忆 Agent",
    unknown: "模型",
  };
  return labels[agent] ?? agent;
}

function modelStageLabel(stage: string): string {
  const labels: Record<string, string> = {
    plan: "规划",
    plan_tasks: "初始规划",
    replan_tasks: "重规划",
    execute_task: "执行任务",
    review_task: "任务审查",
    generate_page_patch: "生成 Patch",
    generate_component: "生成组件",
    compress_memories: "记忆压缩",
  };
  return labels[stage] ?? stage;
}

function modelCallTask(call: AgentModelCall): string {
  if (!call.taskId) {
    return "";
  }
  return taskTitles.value.get(call.taskId) ?? call.taskId;
}

function hasTokenUsage(call: AgentModelCall): boolean {
  return (
    call.inputTokens != null ||
    call.outputTokens != null ||
    call.totalTokens != null
  );
}

function formatTokens(value?: number | null): string {
  return value == null ? "—" : value.toLocaleString("zh-CN");
}

function callUsageState(call: AgentModelCall): string {
  if (!hasTokenUsage(call)) {
    return call.status === "failed" ? "请求失败 · 无用量" : "服务未返回用量";
  }
  return call.status === "failed" ? "请求失败" : "";
}

function sumCallTokens(
  calls: AgentModelCall[],
  key: "inputTokens" | "outputTokens" | "totalTokens",
): number | null {
  let total = 0;
  let found = false;
  for (const call of calls) {
    const value = call[key];
    if (value != null) {
      total += value;
      found = true;
    }
  }
  return found ? total : null;
}

function describeNode(node: NodeChange): string {
  return (
    node.displayName ||
    componentById.get(node.componentId)?.title ||
    node.componentId
  );
}

function fieldLabel(field: string): string {
  const labels: Record<string, string> = {
    componentId: "组件",
    componentVersion: "组件版本",
    presetId: "预设",
    presetVersion: "预设版本",
    displayName: "名称",
    props: "属性",
    style: "样式",
    extensions: "扩展",
    when: "显示条件",
    repeat: "循环",
  };
  return labels[field] ?? field;
}

function resourceKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    component: "组件",
    script: "脚本",
    api: "接口",
  };
  return labels[kind] ?? kind;
}

function assetKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    module: "复用模块",
    preset: "预设",
    component: "组件",
    token: "样式变量",
  };
  return labels[kind] ?? kind;
}

function resourceVersionLabel(row: ChangeSetResourcePreview): string {
  if (row.plannedVersion) {
    return `${row.mode === "create" ? "新建" : "更新"} · v${row.plannedVersion}`;
  }
  if (row.mode === "update") {
    return `基于 v${row.baseVersion ?? "?"} 更新`;
  }
  return "新建";
}

function currentInstruction(): string {
  return (
    instructionInput.value?.value ??
    instruction.value
  ).trim();
}

function syncInstructionFromInput(): void {
  if (instructionInput.value) {
    instruction.value = instructionInput.value.value;
  }
}

function handleInstructionCompositionStart(): void {
  composingInstruction.value = true;
}

function handleInstructionCompositionEnd(): void {
  composingInstruction.value = false;
  syncInstructionFromInput();
}

function handleInstructionKeydown(event: KeyboardEvent): void {
  if (
    event.isComposing ||
    composingInstruction.value ||
    event.keyCode === 229
  ) {
    return;
  }
  if (
    event.key === "Enter" &&
    (event.ctrlKey || event.metaKey)
  ) {
    event.preventDefault();
    syncInstructionFromInput();
    void submit();
  }
}

async function submit(): Promise<void> {
  syncInstructionFromInput();
  const prompt = currentInstruction();
  if (
    !prompt ||
    props.busy ||
    preparingConversation.value ||
    composingInstruction.value
  ) {
    return;
  }
  messageLoadSequence += 1;
  let conversationId = activeConversationId.value ?? undefined;
  preparingConversation.value = true;
  try {
    if (!conversationId) {
      const created = await createAgentConversation(props.pageId);
      conversationId = created.id;
      activeConversationId.value = created.id;
      conversations.value = [
        created,
        ...conversations.value.filter(
          (item) => item.id !== created.id,
        ),
      ];
    }
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : "新建对话失败。";
  } finally {
    preparingConversation.value = false;
  }
  chatMessages.value = [
    ...chatMessages.value,
    {
      id: -Date.now(),
      conversationId: conversationId ?? "",
      role: "user",
      content: prompt,
      status: "running",
      createdAt: new Date().toISOString(),
      pending: true,
    },
  ];
  emit("run", prompt, conversationId);
  if (currentInstruction() === prompt) {
    instruction.value = "";
  }
  await scrollChatToBottom();
}

function usePrompt(prompt: string): void {
  instruction.value = prompt;
}

function resumeFromCheckpoint(): void {
  const runId = props.result?.runId;
  if (!runId || !props.result?.canResume || props.busy) {
    return;
  }
  emit("resume", runId);
}

function sendAmendment(): void {
  const value = currentInstruction();
  if (!props.busy || !value) {
    return;
  }
  emit("amend", value);
  if (currentInstruction() === value) {
    instruction.value = "";
  }
}

function submitClarification(useDefault = false): void {
  if (props.busy || props.readonlyResult) {
    return;
  }
  const clarification = props.result?.plan?.clarification;
  if (!clarification) {
    return;
  }
  const answer = clarificationAnswer.value.trim();
  if (!answer && !useDefault) {
    return;
  }
  emit(
    "clarify",
    answer || "按默认假设继续。",
  );
}

function openFeedback(runId: string): void {
  feedbackRunId.value = runId;
  feedbackComment.value = "";
  feedbackTags.value = [];
  feedbackRemember.value = true;
  feedbackError.value = "";
}

function toggleFeedbackTag(tag: AgentFeedbackTag): void {
  feedbackTags.value = feedbackTags.value.includes(tag)
    ? feedbackTags.value.filter((item) => item !== tag)
    : [...feedbackTags.value, tag];
}

async function submitFeedback(): Promise<void> {
  const runId = feedbackRunId.value;
  if (!runId || feedbackBusy.value) {
    return;
  }
  if (!feedbackComment.value.trim() && !feedbackTags.value.length) {
    feedbackError.value = "请填写反馈内容或至少选择一个标签。";
    return;
  }
  feedbackBusy.value = true;
  feedbackError.value = "";
  try {
    const result = await submitAgentFeedback({
      runId,
      tags: feedbackTags.value,
      comment: feedbackComment.value.trim(),
      remember: feedbackRemember.value,
    });
    feedbackSaved.value = {
      ...feedbackSaved.value,
      [runId]: result.message,
    };
    feedbackRunId.value = null;
  } catch (error) {
    feedbackError.value =
      error instanceof Error ? error.message : "提交反馈失败。";
  } finally {
    feedbackBusy.value = false;
  }
}

const visibleReuseCandidates = computed(() =>
  (props.reuseCandidates ?? []).filter(
    (candidate) =>
      !dismissedCandidates.value.includes(candidate.candidateId),
  ),
);

function dismissCandidate(candidateId: string): void {
  dismissedCandidates.value = [
    ...dismissedCandidates.value,
    candidateId,
  ];
}

async function saveCandidate(
  candidate: ReusableModuleCandidate,
): Promise<void> {
  if (
    !props.candidateRunId ||
    savingCandidateId.value ||
    savedCandidates.value[candidate.candidateId]
  ) {
    return;
  }
  savingCandidateId.value = candidate.candidateId;
  candidateError.value = "";
  try {
    const result = await saveReuseCandidate(
      props.candidateRunId,
      candidate.candidateId,
    );
    savedCandidates.value = {
      ...savedCandidates.value,
      [candidate.candidateId]: result.message,
    };
  } catch (error) {
    candidateError.value =
      error instanceof Error
        ? error.message
        : "保存可复用模块失败。";
  } finally {
    savingCandidateId.value = null;
  }
}

</script>

<template>
  <aside class="agent-dock" aria-label="Agent 对话">
    <header class="agent-dock__bar">
      <div class="agent-dock__headline">
        <span class="agent-dock__mark" aria-hidden="true">
          <i></i>
        </span>
        <span>
          <strong>Page Agent</strong>
          <small>{{ historyOpen ? "历史对话" : selectedLabel }}</small>
        </span>
      </div>
      <span
        class="agent-dock__status"
        :class="{
          'agent-dock__status--busy': busy,
          'agent-dock__status--pending':
            !readonlyResult &&
            (result?.status === 'awaiting_confirmation' ||
              result?.status === 'needs_clarification'),
          'agent-dock__status--error':
            error ||
            result?.status === 'failed' ||
            result?.status === 'cancelled',
        }"
      >
        {{ status }}
      </span>
      <button
        class="agent-dock__history-toggle"
        type="button"
        :aria-pressed="historyOpen"
        @click="historyOpen = !historyOpen"
      >
        {{ historyOpen ? "返回对话" : "对话记录" }}
      </button>
    </header>

    <section class="agent-dock__body">
        <div class="agent-chat-layout">
          <aside
            v-if="historyOpen"
            class="agent-history"
            aria-label="Agent 对话记录"
          >
            <header class="agent-history__header">
              <div>
                <strong>对话记录</strong>
                <span>继续之前的页面任务</span>
              </div>
              <button
                type="button"
                :disabled="busy"
                @click="newConversation"
              >
                新对话
              </button>
            </header>

            <p v-if="historyError" class="agent-history__state is-error">
              {{ historyError }}
            </p>
            <p
              v-else-if="historyLoading && !conversations.length"
              class="agent-history__state"
            >
              正在加载记录…
            </p>
            <p
              v-else-if="!conversations.length"
              class="agent-history__state"
            >
              发送第一条指令后会自动保存。
            </p>
            <div v-else class="agent-history__list">
              <div
                v-for="conversation in conversations"
                :key="conversation.id"
                class="agent-history__item"
                :class="{
                  'is-active': conversation.id === activeConversationId,
                }"
              >
                <button
                  class="agent-history__open"
                  type="button"
                  :disabled="busy"
                  @click="selectConversation(conversation)"
                >
                  <strong>{{ conversation.title }}</strong>
                  <span>{{ conversation.lastMessage || "暂无消息" }}</span>
                  <time :datetime="conversation.updatedAt">
                    {{ conversationTime(conversation.updatedAt) }}
                  </time>
                </button>
                <button
                  class="agent-history__action"
                  type="button"
                  :disabled="busy"
                  :aria-label="`重命名对话 ${conversation.title}`"
                  @click="renameConversation(conversation)"
                >
                  ✎
                </button>
                <button
                  class="agent-history__delete"
                  type="button"
                  :disabled="busy"
                  :aria-label="`删除对话 ${conversation.title}`"
                  @click="removeConversation(conversation)"
                >
                  ×
                </button>
              </div>
            </div>
          </aside>

          <div v-if="!historyOpen" class="agent-chat-main">
            <div
              ref="chatViewport"
              class="agent-conversation-scroll"
            >
              <section
                v-if="
                  !chatMessages.length &&
                  !result &&
                  !error &&
                  !notice &&
                  !busy
                "
                class="agent-empty"
              >
                <div class="agent-empty__visual" aria-hidden="true">
                  <span></span>
                  <i></i>
                </div>
                <h2>把想法变成页面修改</h2>
                <p>
                  描述你想生成或调整的内容。Agent 会读取当前画布和组件资源，
                  完成规划、执行与审查后，再把修改交给你确认。
                </p>
                <div class="agent-empty__flow" aria-label="Agent 工作流程">
                  <span><b>规划</b>拆解页面任务</span>
                  <span><b>执行</b>调用画布与组件工具</span>
                  <span><b>审查</b>校验后再交给你应用</span>
                </div>
              </section>

              <section
                v-if="chatMessages.length"
                class="agent-chat"
                aria-label="当前对话"
              >
                <article
                  v-for="message in chatMessages"
                  :key="`${message.id}-${message.createdAt}`"
                  class="agent-chat__message"
                  :class="`agent-chat__message--${message.role}`"
                >
                  <header>
                    <strong>
                      {{ message.role === "user" ? "你" : "Page Agent" }}
                    </strong>
                    <time :datetime="message.createdAt">
                      {{ conversationTime(message.createdAt) }}
                    </time>
                  </header>
                  <p>{{ message.content }}</p>
                  <footer
                    v-if="
                      message.role === 'assistant' &&
                      (message.status || message.runId)
                    "
                  >
                    <span v-if="message.status">
                      {{ messageStatusLabel(message.status) }}
                    </span>
                    <button
                      v-if="message.runId && !busy"
                      type="button"
                      @click="emit('openRun', message.runId)"
                    >
                      查看执行详情
                    </button>
                    <button
                      v-if="
                        message.runId &&
                        message.status === 'applied' &&
                        !busy
                      "
                      type="button"
                      @click="openFeedback(message.runId)"
                    >
                      反馈偏好
                    </button>
                  </footer>
                  <form
                    v-if="
                      message.role === 'assistant' &&
                      message.runId &&
                      feedbackRunId === message.runId
                    "
                    class="agent-feedback"
                    @submit.prevent="submitFeedback"
                  >
                    <strong>怎样修改会更符合你的要求？</strong>
                    <div class="agent-feedback__tags">
                      <button
                        v-for="tag in feedbackOptions"
                        :key="tag.id"
                        type="button"
                        :aria-pressed="feedbackTags.includes(tag.id)"
                        :class="{ active: feedbackTags.includes(tag.id) }"
                        @click="toggleFeedbackTag(tag.id)"
                      >
                        {{ tag.label }}
                      </button>
                    </div>
                    <textarea
                      v-model="feedbackComment"
                      rows="2"
                      maxlength="1000"
                      placeholder="例如：圆角太多，颜色太杂，后续设计应保持克制。"
                    ></textarea>
                    <label class="agent-feedback__remember">
                      <input v-model="feedbackRemember" type="checkbox" />
                      记住为后续设计偏好
                    </label>
                    <p v-if="feedbackError" role="alert">
                      {{ feedbackError }}
                    </p>
                    <div class="agent-feedback__actions">
                      <button
                        type="button"
                        @click="feedbackRunId = null"
                      >
                        取消
                      </button>
                      <button type="submit" :disabled="feedbackBusy">
                        {{ feedbackBusy ? "保存中" : "保存反馈" }}
                      </button>
                    </div>
                  </form>
                  <p
                    v-if="
                      message.role === 'assistant' &&
                      message.runId &&
                      feedbackSaved[message.runId]
                    "
                    class="agent-feedback__saved"
                  >
                    {{ feedbackSaved[message.runId] }}
                  </p>
                </article>
              </section>

        <p v-if="error" class="agent-message agent-message--error" role="alert">
          {{ error }}
        </p>
        <p v-if="notice" class="agent-message agent-message--notice">
          {{ notice }}
        </p>

        <section
          v-if="usedAssets?.length"
          class="agent-used-assets"
          aria-label="本次复用的资源"
        >
          <header>
            <strong>本次复用</strong>
            <span>{{ usedAssets.length }} 项</span>
          </header>
          <div>
            <article
              v-for="asset in usedAssets"
              :key="`${asset.kind}-${asset.id}-${asset.version}`"
            >
              <span>{{ assetKindLabel(asset.kind) }}</span>
              <strong>{{ asset.title }}</strong>
              <code v-if="asset.version">
                {{ asset.id }}@{{ asset.version }}
              </code>
            </article>
          </div>
        </section>

        <section
          v-if="visibleReuseCandidates.length"
          class="agent-reuse-candidates"
          aria-label="可复用模块候选"
        >
          <header>
            <div>
              <strong>发现可复用模块</strong>
              <span>保存后可在后续页面任务中按版本复用</span>
            </div>
          </header>
          <article
            v-for="candidate in visibleReuseCandidates"
            :key="candidate.candidateId"
          >
            <div class="agent-reuse-candidates__heading">
              <div>
                <span>{{ candidate.category }}</span>
                <strong>{{ candidate.title }}</strong>
              </div>
              <small>v{{ candidate.version }}</small>
            </div>
            <p>{{ candidate.description }}</p>
            <div class="agent-reuse-candidates__tags">
              <span v-for="tag in candidate.tags.slice(0, 4)" :key="tag">
                {{ tag }}
              </span>
            </div>
            <div class="agent-reuse-candidates__meta">
              <span>{{ candidate.nodeCount }} 个节点</span>
              <span>
                约 {{ candidate.estimatedTokens.toLocaleString("zh-CN") }}
                Token
              </span>
            </div>
            <p
              v-if="savedCandidates[candidate.candidateId]"
              class="agent-reuse-candidates__saved"
            >
              {{ savedCandidates[candidate.candidateId] }}
            </p>
            <footer v-else>
              <button
                type="button"
                :disabled="savingCandidateId !== null"
                @click="dismissCandidate(candidate.candidateId)"
              >
                忽略
              </button>
              <button
                type="button"
                :disabled="
                  savingCandidateId !== null ||
                  !candidateRunId
                "
                @click="saveCandidate(candidate)"
              >
                {{
                  savingCandidateId === candidate.candidateId
                    ? "保存中"
                    : "保存为复用模块"
                }}
              </button>
            </footer>
          </article>
          <p
            v-if="candidateError"
            class="agent-reuse-candidates__error"
            role="alert"
          >
            {{ candidateError }}
          </p>
        </section>

        <div
          v-if="busy"
          class="agent-progress"
          role="status"
          aria-live="polite"
          aria-atomic="true"
        >
          <span></span>
          <div class="agent-progress__content">
            <div class="agent-progress__heading">
              <div>
                <span class="agent-progress__eyebrow">
                  {{ liveStatus.eyebrow }}
                </span>
                <p>
                  <strong>{{ liveStatus.title }}</strong>
                </p>
              </div>
              <time class="agent-progress__elapsed">
                {{ elapsedLabel }}
              </time>
            </div>

            <p class="agent-progress__detail">
              {{ liveStatus.detail }}
            </p>

            <div class="agent-progress__steps" aria-label="Agent 运行阶段">
              <span
                v-for="stage in liveStageItems"
                :key="stage.label"
                class="agent-progress__step"
                :class="`agent-progress__step--${stage.status}`"
              >
                {{ stage.label }}
              </span>
            </div>

            <details
              v-if="recentLiveTraces.length"
              class="agent-progress__history"
            >
              <summary>最近步骤</summary>
              <ol>
                <li
                  v-for="(step, index) in recentLiveTraces"
                  :key="`${step.node}-${index}`"
                  :class="{ 'is-error': step.status === 'error' }"
                >
                  <span aria-hidden="true"></span>
                  <p>{{ compactLiveMessage(step.message, 110) }}</p>
                </li>
              </ol>
            </details>

            <div v-if="canCancel" class="agent-progress__actions">
              <button
                class="agent-cancel-button"
                type="button"
                :disabled="pausing"
                @click="emit('cancel')"
              >
                {{ pausing ? "正在暂停..." : "暂停运行" }}
              </button>
              <button
                v-if="instruction.trim()"
                class="agent-cancel-button"
                type="button"
                @click="sendAmendment"
              >
                追加要求并重规划
              </button>
            </div>
          </div>
        </div>

        <section
          v-if="result?.status === 'needs_clarification'"
          class="agent-clarification"
        >
          <span>开始前需要确认一次</span>
          <h3>{{ result.plan?.clarification?.question }}</h3>
          <p
            v-if="result.plan?.clarification?.assumptions.length"
          >
            默认假设：
            {{
              result.plan.clarification.assumptions.join("；")
            }}
          </p>
          <template v-if="!readonlyResult">
            <textarea
              v-model="clarificationAnswer"
              rows="2"
              maxlength="1000"
              placeholder="补充你的要求，或直接按默认假设继续。"
            ></textarea>
            <div class="agent-clarification__actions">
              <button
                v-if="result.plan?.clarification?.allowDefaultPlan"
                type="button"
                :disabled="busy"
                @click="submitClarification(true)"
              >
                按默认假设继续
              </button>
              <button
                type="button"
                :disabled="busy || !clarificationAnswer.trim()"
                @click="submitClarification()"
              >
                补充并继续
              </button>
            </div>
          </template>
        </section>

        <section
          v-if="result && result.status === 'awaiting_confirmation'"
          class="agent-result"
        >
          <div class="agent-result__heading">
            <div>
              <span>{{ readonlyResult ? "历史执行详情" : "修改预览" }}</span>
              <h3>{{ result.plan?.summary ?? result.patch?.summary }}</h3>
            </div>
            <code>
              {{ readonlyResult ? "只读" : executionLabel }}
            </code>
          </div>

          <section
            v-if="result.changeRisk?.requiresConfirmation"
            class="agent-risk-warning"
            role="alert"
          >
            <header>
              <strong>高风险操作，需要二次确认</strong>
              <span>尚未影响当前页面</span>
            </header>
            <ul>
              <li
                v-for="reason in result.changeRisk?.reasons ?? []"
                :key="reason"
              >
                {{ reason }}
              </li>
            </ul>
            <p>
              该结果删除了较大范围的内容或页面行为。点击应用后还会要求一次明确确认，
              取消不会改动当前页面。
            </p>
          </section>

          <div v-if="taskRows.length" class="agent-tasks">
            <div
              v-for="row in taskRows"
              :key="row.id"
              class="agent-tasks__row"
              :class="`agent-tasks__row--${row.status}`"
            >
              <span>{{ row.index }}</span>
              <div>
                <strong>{{ row.title }}</strong>
                <small>
                  {{ taskStatusLabel(row.status) }}
                  <template v-if="row.attempts"> · 第 {{ row.attempts }} 次尝试</template>
                </small>
                <p v-if="row.review">{{ row.review }}</p>
              </div>
            </div>
          </div>

          <section v-if="resourceRows.length" class="agent-changeset">
            <header>
              <strong>配套资源</strong>
              <span>与页面作为同一 ChangeSet 一起应用</span>
            </header>
            <article
              v-for="row in resourceRows"
              :key="row.key"
              class="agent-changeset__item"
              :class="{ 'is-invalid': !row.valid }"
            >
              <span class="agent-changeset__kind">
                {{ resourceKindLabel(row.kind) }}
              </span>
              <div>
                <strong>{{ row.title }}</strong>
                <code>{{ row.id }}</code>
                <p>{{ row.summary }}</p>
                <small>{{ resourceVersionLabel(row) }}</small>
                <p
                  v-for="issue in row.issues"
                  :key="issue.code"
                  class="agent-changeset__issue"
                >
                  {{ issue.message }}
                </p>
              </div>
            </article>
          </section>

          <div v-if="diffRows.length" class="agent-diff">
            <div
              v-for="row in diffRows"
              :key="`${row.label}-${row.detail}`"
              class="agent-diff__row"
              :class="`agent-diff__row--${row.tone}`"
            >
              <strong>{{ row.label }}</strong>
              <span>{{ row.detail }}</span>
            </div>
          </div>
          <p v-else class="agent-message">
            这个 Patch 没有产生可见的页面差异。
          </p>

          <div
            v-if="!readonlyResult"
            class="agent-result__actions"
          >
            <button type="button" class="agent-discard" @click="emit('discard')">
              放弃修改
            </button>
            <button
              type="button"
              class="agent-confirm"
              :disabled="busy"
              @click="emit('confirm')"
            >
              {{
                result.changeRisk?.requiresConfirmation
                  ? "确认高风险修改"
                  : "应用修改"
              }}
            </button>
          </div>
        </section>

        <section
          v-else-if="result?.status === 'failed' || result?.status === 'cancelled'"
          class="agent-failed"
        >
          <strong>
            {{
              result.canResume
                ? result.status === "cancelled"
                  ? "运行已暂停，检查点已保留"
                  : "检查点已保留，可以从上次中断处继续"
                : result.status === "cancelled"
                ? "运行已中断"
                : "这次没有生成可应用的修改"
            }}
          </strong>
          <p>{{ result.error ?? "请调整描述后重试。" }}</p>
          <p v-if="result.canResume" class="agent-resume-hint">
            执行计划、已完成步骤和累计用量均已保存；继续后会使用新一轮
            Token 预算，并从当前步骤接着执行。
          </p>
          <ul v-if="result.validationIssues.length">
            <li v-for="issue in result.validationIssues" :key="issue.code">
              {{ issue.code }}：{{ issue.message }}
            </li>
          </ul>
          <div
            v-if="result.canResume && result.runId"
            class="agent-result__actions"
          >
            <button
              type="button"
              class="agent-confirm"
              :disabled="busy"
              @click="resumeFromCheckpoint"
            >
              从检查点继续运行
            </button>
          </div>
        </section>

        <section v-if="tokenSummary" class="agent-token-usage">
          <header class="agent-token-usage__summary">
            <div>
              <span>模型用量</span>
              <strong>
                {{ tokenSummary.modelCalls }} 次调用 ·
                {{ formatTokens(tokenSummary.totalTokens) }} Token
              </strong>
            </div>
            <small v-if="tokenSummary.incomplete">
              已上报 {{ tokenSummary.reportedCalls }}/{{ tokenSummary.modelCalls }}
              次，缺失用量不会按 0 计算
            </small>
          </header>

          <dl class="agent-token-totals">
            <div>
              <dt>输入</dt>
              <dd>{{ formatTokens(tokenSummary.inputTokens) }}</dd>
            </div>
            <div>
              <dt>输出</dt>
              <dd>{{ formatTokens(tokenSummary.outputTokens) }}</dd>
            </div>
            <div>
              <dt>合计</dt>
              <dd>{{ formatTokens(tokenSummary.totalTokens) }}</dd>
            </div>
          </dl>

          <details class="agent-model-calls" open>
            <summary>每次调用明细</summary>
            <ol>
              <li
                v-for="call in modelCallRows"
                :key="call.sequence"
                :class="{ 'is-failed': call.status === 'failed' }"
              >
                <div class="agent-model-calls__meta">
                  <span>#{{ call.sequence }}</span>
                  <strong>
                    {{ agentRoleLabel(call.agent) }} ·
                    {{ modelStageLabel(call.stage) }}
                  </strong>
                  <code>{{ call.model }}</code>
                </div>
                <small>
                  第 {{ call.roundIndex }} 轮
                  <template v-if="call.retryIndex">
                    · 重试 {{ call.retryIndex }}
                  </template>
                  <template v-if="call.attempt">
                    · 第 {{ call.attempt }} 次尝试
                  </template>
                  <template v-if="call.taskId">
                    · {{ modelCallTask(call) }}
                  </template>
                </small>
                <div class="agent-model-calls__tokens">
                  <span>输入 {{ formatTokens(call.inputTokens) }}</span>
                  <span>输出 {{ formatTokens(call.outputTokens) }}</span>
                  <strong>合计 {{ formatTokens(call.totalTokens) }}</strong>
                  <em v-if="callUsageState(call)">
                    {{ callUsageState(call) }}
                  </em>
                </div>
              </li>
            </ol>
          </details>
        </section>
          </div>
          <form class="agent-prompt" @submit.prevent="submit">
            <label class="sr-only" for="agent-instruction">
              描述你希望如何修改当前页面
            </label>
            <div class="agent-prompt__box">
              <textarea
                id="agent-instruction"
                ref="instructionInput"
                v-model="instruction"
                rows="3"
                maxlength="2000"
                placeholder="描述你希望生成或修改的内容…"
                @input="syncInstructionFromInput"
                @keydown="handleInstructionKeydown"
                @compositionstart="handleInstructionCompositionStart"
                @compositionend="handleInstructionCompositionEnd"
              ></textarea>
              <div class="agent-prompt__footer">
                <div class="agent-quick-prompts" aria-label="示例指令">
                  <button
                    v-for="prompt in quickPrompts"
                    :key="prompt"
                    type="button"
                    @click="usePrompt(prompt)"
                  >
                    {{ prompt }}
                  </button>
                </div>
                <button
                  class="agent-run-button"
                  type="submit"
                  :disabled="!canRun"
                >
                  {{
                    busy
                      ? "正在处理"
                      : preparingConversation
                        ? "创建记录中"
                        : "生成修改"
                  }}
                </button>
              </div>
            </div>
            <p class="agent-prompt__hint">
              <kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>Enter</kbd>
              生成，修改会先预览再应用
            </p>
          </form>
        </div>
      </div>
    </section>
  </aside>
</template>
