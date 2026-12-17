<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { getAgentChangeSetPreview } from "@/agent/agentApi";
import { componentById } from "@/registry/components";
import type {
  AgentChangeSetPreview,
  AgentModelCall,
  AgentRunResult,
  ChangeSetResourcePreview,
  NodeChange,
} from "@/types/agent";

const props = defineProps<{
  open: boolean;
  busy: boolean;
  result: AgentRunResult | null;
  error: string;
  notice: string;
  selectedLabel: string;
  canCancel: boolean;
}>();

const emit = defineEmits<{
  toggle: [];
  run: [instruction: string];
  amend: [instruction: string];
  cancel: [];
  confirm: [];
  discard: [];
}>();

const instruction = ref("");
const changeSetPreview = ref<AgentChangeSetPreview | null>(null);
const quickPrompts = [
  "在这里添加一个按钮",
  "把页面改名为订单中心",
  "用现有组件做一个登录页面",
];

const status = computed(() => {
  if (props.busy) {
    return "运行中";
  }
  if (props.result?.status === "cancelled") {
    return "已停止";
  }
  if (props.error || props.result?.status === "failed") {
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

const canRun = computed(
  () => !props.busy && instruction.value.trim().length > 0,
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

function resourceVersionLabel(row: ChangeSetResourcePreview): string {
  if (row.plannedVersion) {
    return `${row.mode === "create" ? "新建" : "更新"} · v${row.plannedVersion}`;
  }
  if (row.mode === "update") {
    return `基于 v${row.baseVersion ?? "?"} 更新`;
  }
  return "新建";
}

function submit(): void {
  if (canRun.value) {
    emit("run", instruction.value.trim());
  }
}

function usePrompt(prompt: string): void {
  instruction.value = prompt;
}

function sendAmendment(): void {
  const value = instruction.value.trim();
  if (!props.busy || !value) {
    return;
  }
  emit("amend", value);
  instruction.value = "";
}

</script>

<template>
  <aside class="agent-dock" :class="{ 'agent-dock--open': open }">
    <header class="agent-dock__bar">
      <button
        class="agent-dock__headline"
        type="button"
        :aria-expanded="open"
        @click="emit('toggle')"
      >
        <span class="agent-dock__mark" aria-hidden="true">&gt;_</span>
        <span>
          <strong>Page Agent</strong>
          <small>{{ selectedLabel }}</small>
        </span>
      </button>
      <span
        class="agent-dock__status"
        :class="{
          'agent-dock__status--busy': busy,
          'agent-dock__status--pending':
            result?.status === 'awaiting_confirmation',
          'agent-dock__status--error':
            error ||
            result?.status === 'failed' ||
            result?.status === 'cancelled',
        }"
      >
        {{ status }}
      </span>
      <button
        class="agent-dock__toggle"
        type="button"
        :aria-label="open ? '收起 Agent' : '展开 Agent'"
        @click="emit('toggle')"
      >
        {{ open ? "收起" : "修改页面" }}
      </button>
    </header>

    <Transition name="agent-dock">
      <section v-if="open" class="agent-dock__body">
        <form class="agent-prompt" @submit.prevent="submit">
          <label for="agent-instruction">描述你希望如何修改当前页面</label>
          <textarea
            id="agent-instruction"
            v-model="instruction"
            rows="3"
            maxlength="2000"
            placeholder="例如：在搜索区域添加一个按钮"
            @keydown.ctrl.enter.prevent="submit"
            @keydown.meta.enter.prevent="submit"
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
            <button class="agent-run-button" type="submit" :disabled="!canRun">
              {{ busy ? "Graph 运行中" : "生成修改" }}
            </button>
          </div>
        </form>

        <p v-if="error" class="agent-message agent-message--error" role="alert">
          {{ error }}
        </p>
        <p v-if="notice" class="agent-message agent-message--notice">
          {{ notice }}
        </p>

        <div
          v-if="busy"
          class="agent-progress"
          role="status"
          aria-live="polite"
        >
          <span></span>
          <div class="agent-progress__content">
            <p>Agent 正在处理页面，执行过程已写入日志。</p>
            <button
              v-if="canCancel"
              class="agent-cancel-button"
              type="button"
              @click="emit('cancel')"
            >
              取消运行
            </button>
            <button
              v-if="canCancel && instruction.trim()"
              class="agent-cancel-button"
              type="button"
              @click="sendAmendment"
            >
              追加要求并重规划
            </button>
          </div>
        </div>

        <section
          v-if="result && result.status === 'awaiting_confirmation'"
          class="agent-result"
        >
          <div class="agent-result__heading">
            <div>
              <span>修改预览</span>
              <h3>{{ result.plan?.summary ?? result.patch?.summary }}</h3>
            </div>
            <code>
              {{ executionLabel }}
            </code>
          </div>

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

          <div class="agent-result__actions">
            <button type="button" class="agent-discard" @click="emit('discard')">
              放弃修改
            </button>
            <button
              type="button"
              class="agent-confirm"
              :disabled="busy"
              @click="emit('confirm')"
            >
              应用修改
            </button>
          </div>
        </section>

        <section
          v-else-if="result?.status === 'failed' || result?.status === 'cancelled'"
          class="agent-failed"
        >
          <strong>
            {{
              result.status === "cancelled"
                ? "运行已停止"
                : "这次没有生成可应用的修改"
            }}
          </strong>
          <p>{{ result.error ?? "请调整描述后重试。" }}</p>
          <ul v-if="result.validationIssues.length">
            <li v-for="issue in result.validationIssues" :key="issue.code">
              {{ issue.code }}：{{ issue.message }}
            </li>
          </ul>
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
      </section>
    </Transition>
  </aside>
</template>
