<script setup lang="ts">
import { computed, ref } from "vue";

import { componentById } from "@/registry/components";
import type {
  AgentRunResult,
  AgentTraceStep,
  NodeChange,
} from "@/types/agent";

const props = defineProps<{
  open: boolean;
  busy: boolean;
  result: AgentRunResult | null;
  trace: AgentTraceStep[];
  error: string;
  notice: string;
  selectedLabel: string;
  canCancel: boolean;
}>();

const emit = defineEmits<{
  toggle: [];
  run: [instruction: string];
  cancel: [];
  confirm: [];
  discard: [];
}>();

const instruction = ref("");
const quickPrompts = [
  "在这里添加一个按钮",
  "把页面改名为订单中心",
  "用现有组件做一个登录页面",
];

const status = computed(() => {
  if (props.busy) {
    return "运行中";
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

const canRun = computed(
  () => !props.busy && instruction.value.trim().length > 0,
);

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

function submit(): void {
  if (canRun.value) {
    emit("run", instruction.value.trim());
  }
}

function usePrompt(prompt: string): void {
  instruction.value = prompt;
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
          'agent-dock__status--error': error || result?.status === 'failed',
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
            <p>
              {{
                trace.at(-1)?.message ??
                  "正在读取页面上下文并启动 Graph。"
              }}
            </p>
            <ol v-if="trace.length" class="agent-live-trace">
              <li v-for="step in trace.slice(-4)" :key="`${step.node}-${step.message}`">
                <code>{{ step.node }}</code>
                <span>{{ step.message }}</span>
              </li>
            </ol>
            <button
              v-if="canCancel"
              class="agent-cancel-button"
              type="button"
              @click="emit('cancel')"
            >
              取消运行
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
              {{ result.repairAttempts ? `修复 ${result.repairAttempts} 次` : "一次通过" }}
            </code>
          </div>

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

          <details class="agent-trace">
            <summary>查看 Graph 执行轨迹</summary>
            <ol>
              <li v-for="step in result.trace" :key="`${step.node}-${step.message}`">
                <code>{{ step.node }}</code>
                <span>{{ step.message }}</span>
              </li>
            </ol>
          </details>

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
          v-else-if="result?.status === 'failed'"
          class="agent-failed"
        >
          <strong>这次没有生成可应用的修改</strong>
          <p>{{ result.error ?? "请调整描述后重试。" }}</p>
          <ul v-if="result.validationIssues.length">
            <li v-for="issue in result.validationIssues" :key="issue.code">
              {{ issue.code }}：{{ issue.message }}
            </li>
          </ul>
        </section>
      </section>
    </Transition>
  </aside>
</template>
