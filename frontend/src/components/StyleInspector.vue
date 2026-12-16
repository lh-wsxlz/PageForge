<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { resolveComponentStyle } from "@/registry/components";
import {
  designTokenReference,
  designTokens,
} from "@/registry/designTokens";
import type { ComponentNode, StructuredStyle } from "@/types/page";

const props = defineProps<{
  node: ComponentNode;
}>();

const emit = defineEmits<{
  updateDisplayName: [value: string];
  updateStyle: [path: string[], value: unknown, label: string];
}>();

const displayName = ref("");
const effectiveStyle = computed(() => resolveComponentStyle(props.node));
const colorTokens = computed(() =>
  designTokens.value.filter((token) => token.category === "color"),
);

watch(
  () => props.node.displayName,
  (value) => {
    displayName.value = value ?? "";
  },
  { immediate: true },
);

function readPath(style: StructuredStyle, path: string[]): unknown {
  return path.reduce<unknown>(
    (cursor, key) =>
      cursor && typeof cursor === "object"
        ? (cursor as Record<string, unknown>)[key]
        : undefined,
    style,
  );
}

function valueAt(path: string[]): string {
  const value = readPath(effectiveStyle.value, path);
  return value === undefined || value === null ? "" : String(value);
}

function updatePath(path: string[], value: unknown, label: string): void {
  emit("updateStyle", path, value, label);
}

function colorPickerValue(path: string[], fallback: string): string {
  const value = valueAt(path);
  if (value.startsWith("var(")) {
    const token = designTokens.value.find(
      (item) => designTokenReference(item.id) === value,
    );
    return token?.value ?? fallback;
  }
  return value || fallback;
}

function selectedTokenId(path: string[]): string {
  const value = valueAt(path);
  return (
    designTokens.value.find(
      (token) => designTokenReference(token.id) === value,
    )?.id ?? ""
  );
}

function updateColorToken(
  path: string[],
  event: Event,
  label: string,
): void {
  const tokenId = (event.target as HTMLSelectElement).value;
  if (tokenId) {
    updatePath(path, designTokenReference(tokenId), label);
  }
}

function updateText(
  path: string[],
  event: Event,
  label: string,
): void {
  const value = (event.target as HTMLInputElement).value.trim();
  updatePath(path, value || undefined, label);
}

function updateNumber(
  path: string[],
  event: Event,
  label: string,
): void {
  const value = Number((event.target as HTMLInputElement).value);
  updatePath(path, Number.isFinite(value) ? value : undefined, label);
}

function updateDisplayName(): void {
  emit("updateDisplayName", displayName.value);
}
</script>

<template>
  <section class="inspector-block style-inspector">
    <div class="block-heading">
      <h3>实例与样式</h3>
      <span>常用视觉属性</span>
    </div>

    <label class="style-field style-field--wide">
      <span>实例名称</span>
      <input
        v-model="displayName"
        type="text"
        placeholder="使用组件默认名称"
        @change="updateDisplayName"
        @blur="updateDisplayName"
      />
    </label>

    <div class="style-grid">
      <label class="style-field">
        <span>背景色</span>
        <span class="style-color-control">
          <input
            type="color"
            :value="colorPickerValue(['background', 'color'], '#ffffff')"
            @input="updateText(['background', 'color'], $event, '修改背景色')"
          />
          <code>{{ valueAt(["background", "color"]) || "自动" }}</code>
        </span>
      </label>

      <label class="style-field">
        <span>文字颜色</span>
        <span class="style-color-control">
          <input
            type="color"
            :value="colorPickerValue(['typography', 'color'], '#172026')"
            @input="updateText(['typography', 'color'], $event, '修改文字颜色')"
          />
          <code>{{ valueAt(["typography", "color"]) || "自动" }}</code>
        </span>
      </label>

      <label class="style-field">
        <span>圆角</span>
        <input
          type="text"
          placeholder="12px"
          :value="valueAt(['border', 'radius'])"
          @change="updateText(['border', 'radius'], $event, '修改圆角')"
        />
      </label>

      <label class="style-field">
        <span>阴影</span>
        <select
          :value="valueAt(['shadow', 'preset'])"
          @change="updateText(['shadow', 'preset'], $event, '修改阴影')"
        >
          <option value="">继承默认</option>
          <option value="none">无阴影</option>
          <option value="xs">超轻</option>
          <option value="sm">轻</option>
          <option value="md">中</option>
          <option value="lg">重</option>
          <option value="xl">强调</option>
        </select>
      </label>

      <label class="style-field">
        <span>边框样式</span>
        <select
          :value="valueAt(['border', 'style'])"
          @change="updateText(['border', 'style'], $event, '修改边框样式')"
        >
          <option value="">继承默认</option>
          <option value="solid">实线</option>
          <option value="dashed">虚线</option>
          <option value="dotted">点线</option>
          <option value="double">双线</option>
          <option value="none">无边框</option>
        </select>
      </label>

      <label class="style-field">
        <span>边框宽度</span>
        <input
          type="text"
          placeholder="1px"
          :value="valueAt(['border', 'width'])"
          @change="updateText(['border', 'width'], $event, '修改边框宽度')"
        />
      </label>

      <label class="style-field">
        <span>边框颜色</span>
        <span class="style-color-control">
          <input
            type="color"
            :value="colorPickerValue(['border', 'color'], '#d7dce2')"
            @input="updateText(['border', 'color'], $event, '修改边框颜色')"
          />
          <code>{{ valueAt(["border", "color"]) || "自动" }}</code>
        </span>
      </label>

      <label class="style-field">
        <span>背景 Token</span>
        <select
          :value="selectedTokenId(['background', 'color'])"
          @change="
            updateColorToken(
              ['background', 'color'],
              $event,
              '使用背景 Token',
            )
          "
        >
          <option value="">自定义颜色</option>
          <option v-for="token in colorTokens" :key="token.id" :value="token.id">
            {{ token.label }} / {{ token.value }}
          </option>
        </select>
      </label>

      <label class="style-field">
        <span>文字 Token</span>
        <select
          :value="selectedTokenId(['typography', 'color'])"
          @change="
            updateColorToken(
              ['typography', 'color'],
              $event,
              '使用文字 Token',
            )
          "
        >
          <option value="">自定义颜色</option>
          <option v-for="token in colorTokens" :key="token.id" :value="token.id">
            {{ token.label }} / {{ token.value }}
          </option>
        </select>
      </label>

      <label class="style-field">
        <span>边框 Token</span>
        <select
          :value="selectedTokenId(['border', 'color'])"
          @change="
            updateColorToken(
              ['border', 'color'],
              $event,
              '使用边框 Token',
            )
          "
        >
          <option value="">自定义颜色</option>
          <option v-for="token in colorTokens" :key="token.id" :value="token.id">
            {{ token.label }} / {{ token.value }}
          </option>
        </select>
      </label>

      <label class="style-field">
        <span>间距</span>
        <input
          type="text"
          placeholder="12px"
          :value="valueAt(['spacing', 'gap'])"
          @change="updateText(['spacing', 'gap'], $event, '修改间距')"
        />
      </label>

      <label class="style-field">
        <span>宽度</span>
        <input
          type="text"
          placeholder="auto"
          :value="valueAt(['size', 'width'])"
          @change="updateText(['size', 'width'], $event, '修改宽度')"
        />
      </label>

      <label class="style-field">
        <span>高度</span>
        <input
          type="text"
          placeholder="auto"
          :value="valueAt(['size', 'height'])"
          @change="updateText(['size', 'height'], $event, '修改高度')"
        />
      </label>

      <label class="style-field">
        <span>动画</span>
        <select
          :value="valueAt(['animation', 'preset'])"
          @change="updateText(['animation', 'preset'], $event, '修改动画')"
        >
          <option value="">无动画</option>
          <option value="fade">淡入</option>
          <option value="slide">滑入</option>
          <option value="scale">缩放进入</option>
          <option value="none">关闭</option>
        </select>
      </label>

      <label class="style-field">
        <span>动画时长</span>
        <input
          type="number"
          min="0"
          max="10000"
          step="20"
          :value="valueAt(['animation', 'durationMs'])"
          @change="updateNumber(['animation', 'durationMs'], $event, '修改动画时长')"
        />
      </label>
    </div>

    <label class="style-opacity">
      <span>透明度</span>
      <input
        type="range"
        min="0"
        max="1"
        step="0.01"
        :value="valueAt(['opacity']) === '' ? '1' : valueAt(['opacity'])"
        @input="updateNumber(['opacity'], $event, '修改透明度')"
      />
      <output>
        {{
          Math.round(
            Number(valueAt(["opacity"]) === "" ? 1 : valueAt(["opacity"])) *
              100,
          )
        }}%
      </output>
    </label>
  </section>
</template>
