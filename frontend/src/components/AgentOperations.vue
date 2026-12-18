<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";

import {
  getAgentAuditEvents,
  getAgentEvaluationCases,
  getAgentEvaluationReports,
  getAgentInsights,
  runOfflineAgentEvaluation,
} from "@/agent/agentApi";
import {
  applyAgentMemoryCompression,
  cleanupExpiredMemories,
  createMemory,
  deleteMemory,
  listMemories,
  previewAgentMemoryCompression,
  updateMemory,
} from "@/memory/memoryApi";
import type {
  AgentAuditEvent,
  AgentEvaluationCase,
  AgentEvaluationReport,
  AgentInsights,
  AgentRunInsight,
} from "@/types/agent";
import type {
  MemoryCompressionPreview,
  MemoryItem,
  MemoryKind,
} from "@/types/memory";

const emit = defineEmits<{ close: [] }>();

const tab = ref<"evaluation" | "memory">("evaluation");
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");

const insights = ref<AgentInsights | null>(null);
const evaluationCases = ref<AgentEvaluationCase[]>([]);
const evaluationReports = ref<AgentEvaluationReport[]>([]);
const auditRunId = ref<string | null>(null);
const auditEvents = ref<AgentAuditEvent[]>([]);

const memories = ref<MemoryItem[]>([]);
const memoryFilters = reactive({
  q: "",
  kind: "",
  source: "",
});
const memoryForm = reactive<{
  kind: MemoryKind;
  content: string;
  importance: number;
  ttlDays: number | null;
  pinned: boolean;
}>({
  kind: "preference",
  content: "",
  importance: 3,
  ttlDays: null,
  pinned: false,
});
const editingId = ref<number | null>(null);
const editForm = reactive<{
  kind: MemoryKind;
  content: string;
  importance: number;
  ttlDays: number | null;
  pinned: boolean;
}>({
  kind: "preference",
  content: "",
  importance: 3,
  ttlDays: null,
  pinned: false,
});
const compressionPreview = ref<MemoryCompressionPreview | null>(null);

const latestEvaluation = computed(
  () => evaluationReports.value[0] ?? null,
);

function setMessage(message: string): void {
  error.value = "";
  notice.value = message;
}

function setError(value: unknown, fallback: string): void {
  notice.value = "";
  error.value = value instanceof Error ? value.message : fallback;
}

async function loadInsights(): Promise<void> {
  loading.value = true;
  try {
    insights.value = await getAgentInsights();
  } catch (cause) {
    setError(cause, "加载 Agent 运行数据失败。");
  } finally {
    loading.value = false;
  }
}

async function loadEvaluations(): Promise<void> {
  try {
    const [cases, reports] = await Promise.all([
      getAgentEvaluationCases(),
      getAgentEvaluationReports(),
    ]);
    evaluationCases.value = cases;
    evaluationReports.value = reports;
  } catch (cause) {
    setError(cause, "加载黄金用例失败。");
  }
}

async function loadMemories(): Promise<void> {
  try {
    memories.value = await listMemories({
      q: memoryFilters.q.trim() || undefined,
      kind: memoryFilters.kind || undefined,
      source: memoryFilters.source || undefined,
    });
  } catch (cause) {
    setError(cause, "加载记忆失败。");
  }
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadInsights(), loadEvaluations(), loadMemories()]);
}

async function toggleAudit(run: AgentRunInsight): Promise<void> {
  notice.value = "";
  error.value = "";
  if (auditRunId.value === run.id) {
    auditRunId.value = null;
    auditEvents.value = [];
    return;
  }
  auditRunId.value = run.id;
  auditEvents.value = [];
  try {
    auditEvents.value = await getAgentAuditEvents(run.id);
  } catch (cause) {
    setError(cause, "加载审计事件失败。");
  }
}

async function runOfflineEvaluation(): Promise<void> {
  busy.value = true;
  notice.value = "";
  error.value = "";
  try {
    await runOfflineAgentEvaluation();
    await loadEvaluations();
    setMessage("离线回归已完成，本次使用 Fake 模型，不消耗 AI Token。");
  } catch (cause) {
    setError(cause, "运行离线回归失败。");
  } finally {
    busy.value = false;
  }
}

async function submitMemory(): Promise<void> {
  const content = memoryForm.content.trim();
  if (!content) {
    setError(null, "请填写记忆内容。");
    return;
  }
  busy.value = true;
  try {
    await createMemory({
      kind: memoryForm.kind,
      content,
      importance: memoryForm.importance,
      ttlDays: memoryForm.ttlDays || null,
      pinned: memoryForm.pinned,
    });
    memoryForm.content = "";
    memoryForm.ttlDays = null;
    memoryForm.pinned = false;
    await loadMemories();
    setMessage("记忆已添加。");
  } catch (cause) {
    setError(cause, "添加记忆失败。");
  } finally {
    busy.value = false;
  }
}

function startEdit(item: MemoryItem): void {
  editingId.value = item.id;
  editForm.kind = item.kind;
  editForm.content = item.content;
  editForm.importance = item.importance;
  editForm.ttlDays = null;
  editForm.pinned = item.pinned;
}

function cancelEdit(): void {
  editingId.value = null;
}

async function saveEdit(item: MemoryItem): Promise<void> {
  const content = editForm.content.trim();
  if (!content) {
    setError(null, "记忆内容不能为空。");
    return;
  }
  busy.value = true;
  try {
    await updateMemory(item.id, {
      kind: editForm.kind,
      content,
      importance: editForm.importance,
      pinned: editForm.pinned,
    });
    editingId.value = null;
    await loadMemories();
    setMessage("记忆已更新。");
  } catch (cause) {
    setError(cause, "更新记忆失败。");
  } finally {
    busy.value = false;
  }
}

async function togglePinned(item: MemoryItem): Promise<void> {
  try {
    await updateMemory(item.id, { pinned: !item.pinned });
    await loadMemories();
  } catch (cause) {
    setError(cause, "修改固定状态失败。");
  }
}

async function removeMemory(item: MemoryItem): Promise<void> {
  if (!window.confirm(`删除这道记忆？\n\n${item.content.slice(0, 120)}`)) {
    return;
  }
  try {
    await deleteMemory(item.id);
    await loadMemories();
    setMessage("记忆已删除。");
  } catch (cause) {
    setError(cause, "删除记忆失败。");
  }
}

async function cleanupMemory(): Promise<void> {
  try {
    const result = await cleanupExpiredMemories();
    await loadMemories();
    setMessage(`已清理 ${result.deleted} 条过期记忆。`);
  } catch (cause) {
    setError(cause, "清理过期记忆失败。");
  }
}

async function previewCompression(): Promise<void> {
  busy.value = true;
  compressionPreview.value = null;
  try {
    compressionPreview.value = await previewAgentMemoryCompression();
    if (!compressionPreview.value.canApply) {
      setMessage(compressionPreview.value.reason);
    }
  } catch (cause) {
    setError(cause, "Agent 记忆压缩预览失败。");
  } finally {
    busy.value = false;
  }
}

async function confirmCompression(): Promise<void> {
  const preview = compressionPreview.value;
  if (!preview?.canApply) {
    return;
  }
  busy.value = true;
  try {
    const result = await applyAgentMemoryCompression({
      summary: preview.summary,
      sources: preview.sources,
    });
    compressionPreview.value = null;
    await loadMemories();
    setMessage(
      `Agent 已将 ${result.compressed} 条任务经验压缩，当前剩余 ${result.remaining} 条记忆。`,
    );
  } catch (cause) {
    setError(cause, "应用记忆压缩失败。");
  } finally {
    busy.value = false;
  }
}

function memoryKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    preference: "用户偏好",
    project_fact: "项目事实",
    task_summary: "任务经验",
    compressed: "压缩摘要",
  };
  return labels[kind] ?? kind;
}

function memorySourceLabel(source: string): string {
  if (source === "agent") {
    return "Agent";
  }
  if (source === "feedback") {
    return "用户反馈";
  }
  return "用户";
}

function runStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    applied: "已应用",
    awaiting_confirmation: "待确认",
    needs_clarification: "待澄清",
    failed: "失败",
    cancelled: "已暂停",
    running: "运行中",
    cancel_requested: "暂停中",
  };
  return labels[status] ?? status;
}

function formatNumber(value: unknown, suffix = ""): string {
  if (typeof value !== "number") {
    return "—";
  }
  return `${value.toLocaleString("zh-CN")}${suffix}`;
}

function reportMetric(
  report: Record<string, unknown> | undefined,
  key: string,
  percent = false,
): string {
  if (!report) {
    return "—";
  }
  const value = report[key];
  if (typeof value !== "number") {
    return "—";
  }
  return percent
    ? `${(value * 100).toFixed(1)}%`
    : value.toLocaleString("zh-CN");
}

function formatDuration(value?: number | null): string {
  if (value == null) {
    return "—";
  }
  return value >= 1000
    ? `${(value / 1000).toFixed(1)} 秒`
    : `${Math.round(value)} 毫秒`;
}

onMounted(() => {
  void refreshAll();
});
</script>

<template>
  <Teleport to="body">
    <div class="agent-operations-backdrop" @click.self="emit('close')">
      <section
        class="agent-operations"
        role="dialog"
        aria-modal="true"
        aria-label="Agent 记忆与评测"
      >
        <header class="agent-operations__header">
          <div>
            <span>Agent 运营</span>
            <h2>记忆与评测</h2>
          </div>
          <div class="agent-operations__header-actions">
            <button type="button" :disabled="loading" @click="refreshAll">
              {{ loading ? "刷新中" : "刷新" }}
            </button>
            <button type="button" @click="emit('close')">关闭</button>
          </div>
        </header>

        <nav class="agent-operations__tabs" aria-label="Agent 运营视图">
          <button
            type="button"
            :class="{ active: tab === 'evaluation' }"
            @click="tab = 'evaluation'"
          >
            运行与评测
          </button>
          <button
            type="button"
            :class="{ active: tab === 'memory' }"
            @click="tab = 'memory'"
          >
            记忆管理
            <span>{{ memories.length }}</span>
          </button>
        </nav>

        <p v-if="error" class="agent-operations__message is-error">
          {{ error }}
        </p>
        <p v-if="notice" class="agent-operations__message">
          {{ notice }}
        </p>

        <div v-if="tab === 'evaluation'" class="agent-operations__body">
          <section class="agent-metrics">
            <article>
              <span>运行总数</span>
              <strong>{{ insights?.totalRuns ?? 0 }}</strong>
            </article>
            <article>
              <span>应用率</span>
              <strong>
                {{ ((insights?.appliedRate ?? 0) * 100).toFixed(1) }}%
              </strong>
            </article>
            <article>
              <span>模型调用</span>
              <strong>{{ insights?.totalModelCalls ?? 0 }}</strong>
            </article>
            <article>
              <span>总 Token</span>
              <strong>{{ formatNumber(insights?.totalTokens) }}</strong>
            </article>
            <article>
              <span>平均 Token / 次</span>
              <strong>
                {{ formatNumber(insights?.averageTokensPerRun) }}
              </strong>
            </article>
            <article>
              <span>平均耗时</span>
              <strong>
                {{ formatDuration(insights?.averageDurationMs) }}
              </strong>
            </article>
          </section>

          <div class="agent-operations__columns">
            <section class="agent-operations__panel">
              <header>
                <div>
                  <span>近期执行</span>
                  <strong>运行记录与审计</strong>
                </div>
              </header>
              <p
                v-if="!insights?.recentRuns.length"
                class="agent-operations__empty"
              >
                还没有 Agent 运行记录。
              </p>
              <div class="agent-run-list">
                <article
                  v-for="run in insights?.recentRuns ?? []"
                  :key="run.id"
                  class="agent-run-row"
                >
                  <button type="button" @click="toggleAudit(run)">
                    <div>
                      <strong>{{ run.instruction }}</strong>
                      <small>
                        {{ runStatusLabel(run.status) }}
                        · {{ run.modelCalls }} 次调用
                        · {{ formatNumber(run.totalTokens) }} Token
                        · {{ formatDuration(run.durationMs) }}
                      </small>
                    </div>
                    <span>
                      {{ auditRunId === run.id ? "收起审计" : "查看审计" }}
                    </span>
                  </button>
                  <p v-if="run.error">{{ run.error }}</p>
                  <div
                    v-if="auditRunId === run.id"
                    class="agent-audit-list"
                  >
                    <p v-if="!auditEvents.length">暂无审计事件。</p>
                    <article
                      v-for="event in auditEvents"
                      :key="event.id"
                      :class="`is-${event.status}`"
                    >
                      <span>#{{ event.sequence }}</span>
                      <div>
                        <strong>{{ event.eventType }}</strong>
                        <p>{{ event.summary }}</p>
                        <small>
                          {{ event.stage || "runtime" }}
                          <template v-if="event.taskId">
                            · {{ event.taskId }}
                          </template>
                        </small>
                      </div>
                    </article>
                  </div>
                </article>
              </div>
            </section>

            <section class="agent-operations__panel">
              <header>
                <div>
                  <span>黄金用例</span>
                  <strong>回归评测</strong>
                </div>
                <button
                  type="button"
                  class="agent-primary-button"
                  :disabled="busy"
                  @click="runOfflineEvaluation"
                >
                  {{ busy ? "运行中" : "运行离线回归" }}
                </button>
              </header>
              <p class="agent-operations__hint">
                离线回归固定使用 Fake 模型，不调用真实 AI，也不消耗 Token。
              </p>
              <div v-if="latestEvaluation" class="agent-eval-report">
                <header>
                  <strong>最近结果</strong>
                  <small>{{ latestEvaluation.model }}</small>
                </header>
                <dl>
                  <div>
                    <dt>通过</dt>
                    <dd>
                      {{ reportMetric(latestEvaluation.report, "passed") }}
                      / {{ reportMetric(latestEvaluation.report, "total") }}
                    </dd>
                  </div>
                  <div>
                    <dt>通过率</dt>
                    <dd>
                      {{ reportMetric(latestEvaluation.report, "passRate", true) }}
                    </dd>
                  </div>
                  <div>
                    <dt>Patch 应用率</dt>
                    <dd>
                      {{
                        reportMetric(
                          latestEvaluation.report,
                          "patchApplyRate",
                          true,
                        )
                      }}
                    </dd>
                  </div>
                  <div>
                    <dt>无关修改率</dt>
                    <dd>
                      {{
                        reportMetric(
                          latestEvaluation.report,
                          "unrelatedChangeRate",
                          true,
                        )
                      }}
                    </dd>
                  </div>
                </dl>
              </div>
              <p
                v-else
                class="agent-operations__empty"
              >
                尚未运行离线回归。
              </p>
              <details class="agent-eval-cases">
                <summary>黄金用例（{{ evaluationCases.length }}）</summary>
                <ul>
                  <li v-for="item in evaluationCases" :key="item.id">
                    <span>{{ item.category }}</span>
                    <strong>{{ item.instruction }}</strong>
                  </li>
                </ul>
              </details>
            </section>
          </div>
        </div>

        <div v-else class="agent-operations__body">
          <section class="memory-controls">
            <form class="memory-filter" @submit.prevent="loadMemories">
              <input
                v-model="memoryFilters.q"
                type="search"
                placeholder="搜索记忆内容"
              />
              <select v-model="memoryFilters.kind">
                <option value="">全部类型</option>
                <option value="preference">用户偏好</option>
                <option value="project_fact">项目事实</option>
                <option value="task_summary">任务经验</option>
                <option value="compressed">压缩摘要</option>
              </select>
              <select v-model="memoryFilters.source">
                <option value="">全部来源</option>
                <option value="user">用户</option>
                <option value="agent">Agent</option>
                <option value="feedback">用户反馈</option>
              </select>
              <button type="submit">筛选</button>
            </form>
            <div class="memory-controls__actions">
              <button type="button" @click="cleanupMemory">
                清理过期
              </button>
              <button
                type="button"
                :disabled="busy"
                @click="previewCompression"
              >
                {{ busy ? "正在请求 Agent" : "由 Agent 压缩" }}
              </button>
            </div>
          </section>

          <section
            v-if="compressionPreview"
            class="memory-compression-preview"
          >
            <header>
              <div>
                <span>Agent 压缩预览</span>
                <strong>
                  合并 {{ compressionPreview.sources.length }} 条任务经验
                </strong>
              </div>
              <small>
                {{ compressionPreview.model }}
                · {{ formatNumber(compressionPreview.totalTokens) }} Token
              </small>
            </header>
            <template v-if="compressionPreview.canApply">
              <p>{{ compressionPreview.summary }}</p>
              <div class="memory-compression-preview__actions">
                <button
                  type="button"
                  @click="compressionPreview = null"
                >
                  取消
                </button>
                <button
                  type="button"
                  class="agent-primary-button"
                  :disabled="busy"
                  @click="confirmCompression"
                >
                  确认合并
                </button>
              </div>
            </template>
            <p v-else>{{ compressionPreview.reason }}</p>
          </section>

          <form class="memory-create" @submit.prevent="submitMemory">
            <header>
              <strong>添加记忆</strong>
              <span>用户偏好和项目事实适合手动维护</span>
            </header>
            <textarea
              v-model="memoryForm.content"
              rows="3"
              maxlength="2000"
              placeholder="例如：以后新增按钮默认使用品牌主色，不使用渐变。"
            ></textarea>
            <div class="memory-create__row">
              <select v-model="memoryForm.kind" aria-label="记忆类型">
                <option value="preference">用户偏好</option>
                <option value="project_fact">项目事实</option>
                <option value="task_summary">任务经验</option>
              </select>
              <select v-model.number="memoryForm.importance" aria-label="重要度">
                <option :value="1">重要度 1</option>
                <option :value="2">重要度 2</option>
                <option :value="3">重要度 3</option>
                <option :value="4">重要度 4</option>
                <option :value="5">重要度 5</option>
              </select>
              <input
                v-model.number="memoryForm.ttlDays"
                type="number"
                min="1"
                max="3650"
                placeholder="有效天数"
                aria-label="有效天数"
              />
              <label class="memory-pin-input">
                <input v-model="memoryForm.pinned" type="checkbox" />
                固定
              </label>
              <button type="submit" :disabled="busy">添加</button>
            </div>
          </form>

          <section class="memory-list">
            <p v-if="!memories.length" class="agent-operations__empty">
              没有符合条件的记忆。
            </p>
            <article
              v-for="item in memories"
              :key="item.id"
              class="memory-card"
              :class="{
                'is-pinned': item.pinned,
                'is-agent': item.source === 'agent',
              }"
            >
              <template v-if="editingId === item.id">
                <textarea v-model="editForm.content" rows="3"></textarea>
                <div class="memory-card__edit-row">
                  <select v-model="editForm.kind">
                    <option value="preference">用户偏好</option>
                    <option value="project_fact">项目事实</option>
                    <option value="task_summary">任务经验</option>
                    <option value="compressed">压缩摘要</option>
                  </select>
                  <select v-model.number="editForm.importance">
                    <option :value="1">重要度 1</option>
                    <option :value="2">重要度 2</option>
                    <option :value="3">重要度 3</option>
                    <option :value="4">重要度 4</option>
                    <option :value="5">重要度 5</option>
                  </select>
                  <label class="memory-pin-input">
                    <input v-model="editForm.pinned" type="checkbox" />
                    固定
                  </label>
                  <button type="button" :disabled="busy" @click="saveEdit(item)">
                    保存
                  </button>
                  <button type="button" @click="cancelEdit">取消</button>
                </div>
              </template>
              <template v-else>
                <header>
                  <div class="memory-card__tags">
                    <span>{{ memoryKindLabel(item.kind) }}</span>
                    <span>{{ memorySourceLabel(item.source) }}</span>
                    <span>重要度 {{ item.importance }}</span>
                    <span>{{ item.hits }} 次命中</span>
                    <span v-if="item.pinned">已固定</span>
                  </div>
                  <div class="memory-card__actions">
                    <button type="button" @click="togglePinned(item)">
                      {{ item.pinned ? "取消固定" : "固定" }}
                    </button>
                    <button type="button" @click="startEdit(item)">编辑</button>
                    <button type="button" @click="removeMemory(item)">
                      删除
                    </button>
                  </div>
                </header>
                <p>{{ item.content }}</p>
              </template>
            </article>
          </section>
        </div>
      </section>
    </div>
  </Teleport>
</template>
