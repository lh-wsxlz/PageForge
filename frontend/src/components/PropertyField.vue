<script setup lang="ts">
import { computed, ref, watch } from "vue";

import type { ComponentProp } from "@/types/page";

const props = defineProps<{
  property: ComponentProp;
  value: unknown;
}>();

const emit = defineEmits<{
  update: [value: unknown];
}>();

const jsonText = ref("");
const jsonError = ref("");

const textValue = computed(() =>
  props.value === null || props.value === undefined
    ? ""
    : String(props.value),
);

watch(
  () => props.value,
  (value) => {
    jsonText.value =
      props.property.type === "json"
        ? JSON.stringify(value ?? props.property.default, null, 2)
        : "";
    jsonError.value = "";
  },
  { immediate: true, deep: true },
);

function emitText(event: Event): void {
  emit("update", (event.target as HTMLInputElement | HTMLTextAreaElement).value);
}

function emitNumber(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  emit("update", Number.isFinite(value) ? value : 0);
}

function emitBoolean(event: Event): void {
  emit("update", (event.target as HTMLInputElement).checked);
}

function commitJson(): void {
  try {
    const parsed = JSON.parse(jsonText.value);
    jsonError.value = "";
    emit("update", parsed);
  } catch {
    jsonError.value = "JSON 格式无效，尚未保存。";
  }
}
</script>

<template>
  <label class="property-field">
    <span class="property-field__label">{{ property.label }}</span>

    <select
      v-if="property.type === 'select'"
      :value="textValue"
      @change="emitText"
    >
      <option
        v-for="option in property.options ?? []"
        :key="option"
        :value="option"
      >
        {{ option }}
      </option>
    </select>

    <input
      v-else-if="property.type === 'number'"
      type="number"
      :value="textValue"
      @input="emitNumber"
    />

    <span v-else-if="property.type === 'boolean'" class="property-switch">
      <input
        type="checkbox"
        :checked="Boolean(value)"
        @change="emitBoolean"
      />
      <span>{{ value ? "开启" : "关闭" }}</span>
    </span>

    <span v-else-if="property.type === 'color'" class="property-color">
      <input
        type="color"
        :value="textValue || '#ffffff'"
        @input="emitText"
      />
      <code>{{ textValue }}</code>
    </span>

    <textarea
      v-else-if="property.type === 'textarea'"
      rows="3"
      :value="textValue"
      @input="emitText"
    ></textarea>

    <textarea
      v-else-if="property.type === 'json'"
      v-model="jsonText"
      rows="5"
      spellcheck="false"
      @blur="commitJson"
      @keydown.ctrl.enter.prevent="commitJson"
    ></textarea>

    <input v-else type="text" :value="textValue" @input="emitText" />

    <span v-if="jsonError" class="property-field__error">{{ jsonError }}</span>
  </label>
</template>

