<script setup lang="ts">
import { computed, ref } from "vue";

import {
  getComponentDefinition,
  getNodeTypeLabel,
  resolveComponentProps,
  resolveComponentStyle,
} from "@/registry/components";
import type {
  ComponentManifest,
  ComponentNode,
  ComponentPreset,
} from "@/types/page";

const props = defineProps<{
  preset?: ComponentPreset;
  sourceNode?: ComponentNode;
  component?: ComponentManifest;
}>();

const emit = defineEmits<{
  close: [];
  save: [preset: ComponentPreset];
}>();

const title = ref(props.preset?.title ?? "");
const description = ref(props.preset?.description ?? "");
const tags = ref(props.preset?.tags.join("，") ?? "");
const useCases = ref(props.preset?.useCases.join("，") ?? "");
const captureCurrent = ref(Boolean(props.sourceNode && !props.preset));
const error = ref("");

const editing = computed(() => Boolean(props.preset));
const presetComponent = computed(
  () =>
    props.component ??
    (props.preset
      ? getComponentDefinition({ componentId: props.preset.componentId })
      : undefined),
);
const sourceComponent = computed(() =>
  props.sourceNode ? getComponentDefinition(props.sourceNode) : undefined,
);
const canCapture = computed(
  () =>
    Boolean(props.sourceNode && sourceComponent.value) &&
    (!presetComponent.value ||
      props.sourceNode?.componentId === presetComponent.value.id),
);

function splitList(value: string): string[] {
  return value
    .split(/[,，]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function makePresetId(): string {
  const suffix =
    globalThis.crypto?.randomUUID?.().slice(0, 8) ??
    Math.random().toString(16).slice(2, 10);
  return `preset.custom.${suffix}`;
}

function submit(): void {
  const component =
    presetComponent.value ??
    (props.sourceNode
      ? getComponentDefinition(props.sourceNode)
      : undefined);
  if (!title.value.trim() || !component) {
    error.value = "请填写预设名称，并选择一个现有组件作为基础。";
    return;
  }

  const captured =
    captureCurrent.value && props.sourceNode
      ? {
          props: resolveComponentProps(props.sourceNode),
          style: resolveComponentStyle(props.sourceNode),
        }
      : null;

  emit("save", {
    id: props.preset?.id ?? makePresetId(),
    version: props.preset?.version ?? "1.0.0",
    componentId: props.preset?.componentId ?? component.id,
    componentVersion:
      props.preset?.componentVersion ?? component.version,
    title: title.value.trim(),
    description:
      description.value.trim() ||
      `${component.title}的可复用实例预设。`,
    tags: splitList(tags.value),
    useCases: splitList(useCases.value),
    props: captured?.props ?? props.preset?.props ?? {},
    style: captured?.style ?? props.preset?.style ?? {},
  });
}
</script>

<template>
  <Teleport to="body">
    <div class="preset-modal-backdrop" @click.self="emit('close')">
      <form
        class="preset-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="preset-modal-title"
        @submit.prevent="submit"
      >
        <header>
          <div>
            <span class="panel-kicker">
              {{ editing ? "编辑组件预设" : "从当前实例创建" }}
            </span>
            <h2 id="preset-modal-title">
              {{ editing ? preset?.title : "新建组件预设" }}
            </h2>
          </div>
          <button
            class="icon-button"
            type="button"
            aria-label="关闭"
            @click="emit('close')"
          >
            ×
          </button>
        </header>

        <p class="preset-modal__basis">
          基础组件：
          <strong>{{ presetComponent?.title ?? "未选择" }}</strong>
          <template v-if="sourceNode">
            / 当前实例：{{ getNodeTypeLabel(sourceNode) }}
          </template>
        </p>

        <label class="preset-field">
          <span>预设名称</span>
          <input
            v-model="title"
            type="text"
            maxlength="80"
            placeholder="例如：订单筛选栏"
            autofocus
          />
        </label>

        <label class="preset-field">
          <span>说明</span>
          <textarea
            v-model="description"
            rows="3"
            maxlength="240"
            placeholder="说明这个预设适合表达什么内容"
          ></textarea>
        </label>

        <div class="preset-field-row">
          <label class="preset-field">
            <span>标签</span>
            <input
              v-model="tags"
              type="text"
              placeholder="搜索，表单，工具栏"
            />
          </label>
          <label class="preset-field">
            <span>适用场景</span>
            <input
              v-model="useCases"
              type="text"
              placeholder="订单查询，列表筛选"
            />
          </label>
        </div>

        <label v-if="canCapture" class="preset-capture">
          <input v-model="captureCurrent" type="checkbox" />
          <span>
            使用当前实例的属性与样式作为预设默认值
          </span>
        </label>

        <p v-if="error" class="preset-field__error">{{ error }}</p>

        <footer>
          <button type="button" class="secondary-button" @click="emit('close')">
            取消
          </button>
          <button type="submit" class="primary-button">
            {{ editing ? "保存预设" : "创建预设" }}
          </button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>
