<script setup lang="ts">
import { computed, ref, watch } from "vue";

import {
  getComponentDefinition,
  resolveComponentStyle,
} from "@/registry/components";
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
const canArrangeChildren = computed(
  () => getComponentDefinition(props.node)?.acceptsChildren ?? false,
);
const isGridLayout = computed(
  () => valueAt(["layout", "display"]) === "grid",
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

    <div class="style-section-heading">
      <h4>布局与排列</h4>
      <span>
        {{
          canArrangeChildren
            ? "控制自身与子组件的排列方式"
            : "控制组件在父容器中的布局"
        }}
      </span>
    </div>

    <div class="style-grid">
      <label class="style-field">
        <span>布局方式</span>
        <select
          :value="valueAt(['layout', 'display'])"
          @change="updateText(['layout', 'display'], $event, '修改布局方式')"
        >
          <option value="">继承组件默认</option>
          <option value="flex">弹性布局</option>
          <option value="grid">网格布局</option>
          <option value="block">块级布局</option>
          <option value="inline-flex">行内弹性</option>
          <option value="inline">行内布局</option>
        </select>
      </label>

      <template v-if="canArrangeChildren">
        <label class="style-field">
          <span>排列方向</span>
          <select
            :value="valueAt(['layout', 'direction'])"
            @change="
              updateText(['layout', 'direction'], $event, '修改排列方向')
            "
          >
            <option value="">继承默认</option>
            <option value="row">横向</option>
            <option value="column">纵向</option>
          </select>
        </label>

        <label class="style-field">
          <span>主轴对齐</span>
          <select
            :value="valueAt(['layout', 'justify'])"
            @change="
              updateText(['layout', 'justify'], $event, '修改主轴对齐')
            "
          >
            <option value="">继承默认</option>
            <option value="start">靠前</option>
            <option value="center">居中</option>
            <option value="end">靠后</option>
            <option value="between">两端分布</option>
            <option value="around">环绕分布</option>
            <option value="evenly">均匀分布</option>
          </select>
        </label>

        <label class="style-field">
          <span>交叉轴对齐</span>
          <select
            :value="valueAt(['layout', 'align'])"
            @change="
              updateText(['layout', 'align'], $event, '修改交叉轴对齐')
            "
          >
            <option value="">继承默认</option>
            <option value="start">靠前</option>
            <option value="center">居中</option>
            <option value="end">靠后</option>
            <option value="stretch">拉伸填满</option>
          </select>
        </label>

        <label class="style-field">
          <span>换行方式</span>
          <select
            :value="valueAt(['layout', 'wrap'])"
            @change="updateText(['layout', 'wrap'], $event, '修改换行方式')"
          >
            <option value="">继承默认</option>
            <option value="nowrap">不换行</option>
            <option value="wrap">自动换行</option>
            <option value="wrap-reverse">反向换行</option>
          </select>
        </label>

        <label class="style-field">
          <span>子组件间距</span>
          <input
            type="text"
            placeholder="12px"
            :value="valueAt(['spacing', 'gap'])"
            @change="updateText(['spacing', 'gap'], $event, '修改间距')"
          />
        </label>
      </template>

      <label v-if="isGridLayout" class="style-field">
        <span>网格列（可选）</span>
        <input
          type="text"
          placeholder="repeat(3, minmax(0, 1fr))"
          :value="valueAt(['layout', 'gridColumns'])"
          @change="
            updateText(
              ['layout', 'gridColumns'],
              $event,
              '修改网格列',
            )
          "
        />
      </label>
    </div>

    <div v-if="canArrangeChildren" class="style-grid style-grid--padding">
      <label class="style-field">
        <span>上内边距</span>
        <input
          type="text"
          placeholder="0px"
          :value="valueAt(['spacing', 'padding', 'top'])"
          @change="
            updateText(
              ['spacing', 'padding', 'top'],
              $event,
              '修改上内边距',
            )
          "
        />
      </label>
      <label class="style-field">
        <span>右内边距</span>
        <input
          type="text"
          placeholder="0px"
          :value="valueAt(['spacing', 'padding', 'right'])"
          @change="
            updateText(
              ['spacing', 'padding', 'right'],
              $event,
              '修改右内边距',
            )
          "
        />
      </label>
      <label class="style-field">
        <span>下内边距</span>
        <input
          type="text"
          placeholder="0px"
          :value="valueAt(['spacing', 'padding', 'bottom'])"
          @change="
            updateText(
              ['spacing', 'padding', 'bottom'],
              $event,
              '修改下内边距',
            )
          "
        />
      </label>
      <label class="style-field">
        <span>左内边距</span>
        <input
          type="text"
          placeholder="0px"
          :value="valueAt(['spacing', 'padding', 'left'])"
          @change="
            updateText(
              ['spacing', 'padding', 'left'],
              $event,
              '修改左内边距',
            )
          "
        />
      </label>
    </div>

    <div class="style-section-heading">
      <h4>视觉样式</h4>
      <span>颜色、边框、尺寸、排版和动效</span>
    </div>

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
        <span>字号</span>
        <input
          type="text"
          placeholder="16px"
          :value="valueAt(['typography', 'fontSize'])"
          @change="updateText(['typography', 'fontSize'], $event, '修改字号')"
        />
      </label>

      <label class="style-field">
        <span>字重</span>
        <input
          type="number"
          min="100"
          max="900"
          step="100"
          placeholder="400"
          :value="valueAt(['typography', 'fontWeight'])"
          @change="
            updateNumber(['typography', 'fontWeight'], $event, '修改字重')
          "
        />
      </label>

      <label class="style-field">
        <span>文本对齐</span>
        <select
          :value="valueAt(['typography', 'align'])"
          @change="
            updateText(['typography', 'align'], $event, '修改文本对齐')
          "
        >
          <option value="">继承默认</option>
          <option value="left">左对齐</option>
          <option value="center">居中</option>
          <option value="right">右对齐</option>
          <option value="justify">两端对齐</option>
        </select>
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
