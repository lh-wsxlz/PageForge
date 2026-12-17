<script setup lang="ts">
import { reactive } from "vue";

import {
  designTokenReference,
  designTokens,
} from "@/registry/designTokens";
import type { DesignTokenAsset } from "@/types/page";

const emit = defineEmits<{
  add: [token: DesignTokenAsset];
  update: [token: DesignTokenAsset];
  remove: [tokenId: string];
}>();

const draft = reactive({
  id: "",
  label: "",
  category: "color",
  value: "#2455e6",
});

function addToken(): void {
  const label = draft.label.trim();
  const value = draft.value.trim();
  if (!label || !value) {
    return;
  }
  const id =
    draft.id.trim() ||
    `token.${Date.now().toString(36)}`;
  emit("add", {
    id,
    label,
    category: draft.category,
    value,
    version: 1,
  });
  draft.id = "";
  draft.label = "";
  draft.value = draft.category === "color" ? "#2455e6" : "";
}

function updateToken(
  token: DesignTokenAsset,
  patch: Partial<DesignTokenAsset>,
): void {
  emit("update", {
    ...token,
    ...patch,
    version: token.version + 1,
  });
}

function updateFromInput(
  token: DesignTokenAsset,
  field: "label" | "value",
  event: Event,
): void {
  const value = (event.target as HTMLInputElement).value.trim();
  if (value) {
    updateToken(token, { [field]: value });
  }
}
</script>

<template>
  <div class="token-panel">
    <div class="preset-toolbar">
      <p>
        样式变量（Design Token）是全局复用的样式值。例如多个组件都引用“品牌主色”，
        修改一次即可同步更新；它与大模型计费的 Token 数量无关。
      </p>
    </div>

    <form class="token-form" @submit.prevent="addToken">
      <div class="token-form__row">
        <input
          v-model="draft.label"
          type="text"
          maxlength="80"
          placeholder="样式变量名称"
          aria-label="样式变量名称"
        />
        <select v-model="draft.category" aria-label="样式变量类型">
          <option value="color">颜色</option>
          <option value="radius">圆角</option>
          <option value="spacing">间距</option>
          <option value="other">其他</option>
        </select>
      </div>
      <div class="token-form__row">
        <input
          v-model="draft.id"
          type="text"
          maxlength="100"
          placeholder="ID，例如 color.accent"
          aria-label="样式变量 ID"
        />
      </div>
      <div class="token-form__row">
        <input
          v-model="draft.value"
          type="text"
          maxlength="200"
          placeholder="#2455e6 或 18px"
          aria-label="样式变量值"
        />
        <button type="submit">添加</button>
      </div>
    </form>

    <article
      v-for="token in designTokens"
      :key="token.id"
      class="token-card"
    >
      <header>
        <div>
          <strong>{{ token.label }}</strong>
          <code>{{ designTokenReference(token.id) }}</code>
        </div>
        <button type="button" @click="emit('remove', token.id)">
          删除
        </button>
      </header>
      <div class="token-card__fields">
        <label>
          <span>名称</span>
          <input
            type="text"
            :value="token.label"
            @change="updateFromInput(token, 'label', $event)"
          />
        </label>
        <label>
          <span>值 v{{ token.version }}</span>
          <span class="token-value-control">
            <input
              v-if="token.category === 'color' && /^#[0-9a-f]{6}$/i.test(token.value)"
              type="color"
              :value="token.value"
              @change="updateFromInput(token, 'value', $event)"
            />
            <input
              type="text"
              :value="token.value"
              @change="updateFromInput(token, 'value', $event)"
            />
          </span>
        </label>
      </div>
    </article>
  </div>
</template>
