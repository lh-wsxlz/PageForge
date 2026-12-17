<script setup lang="ts">
import { ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    modelValue: unknown;
    label: string;
    placeholder?: string;
    rows?: number;
    disabled?: boolean;
  }>(),
  {
    placeholder: '输入 JSON，例如 {"id": "$event.row.id"}',
    rows: 2,
    disabled: false,
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: unknown];
}>();

const text = ref("");
const error = ref("");

function formatValue(value: unknown): string {
  if (value === undefined) {
    return "";
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return "";
  }
}

watch(
  () => props.modelValue,
  (value) => {
    text.value = formatValue(value);
    error.value = "";
  },
  { immediate: true, deep: true },
);

function commit(): void {
  const raw = text.value.trim();
  if (!raw) {
    error.value = "";
    emit("update:modelValue", undefined);
    return;
  }
  try {
    const parsed = JSON.parse(raw) as unknown;
    error.value = "";
    emit("update:modelValue", parsed);
  } catch {
    error.value = "JSON 格式无效，修改尚未写入页面。";
  }
}
</script>

<template>
  <label class="action-json-field">
    <span>{{ label }}</span>
    <textarea
      v-model="text"
      :rows="rows"
      :placeholder="placeholder"
      :disabled="disabled"
      spellcheck="false"
      @input="commit"
      @blur="commit"
    ></textarea>
    <small v-if="error" class="action-field__error">{{ error }}</small>
  </label>
</template>
