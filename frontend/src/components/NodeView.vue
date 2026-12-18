<script setup lang="ts">
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
  type Component,
} from "vue";

import type {
  PageRuntimeApi,
  RuntimeScope,
} from "@/runtime/usePageRuntime";
import {
  getComponentDefinition,
  getNodeShortName,
  resolveComponentProps,
  resolveComponentStyle,
} from "@/registry/components";
import { structuredStyleToCss } from "@/styles/pageStyle";
import type { ComponentManifest, ComponentNode } from "@/types/page";

const previewApiBase = (
  import.meta.env.VITE_API_BASE ?? ""
).replace(/\/$/, "");

function customComponentPreviewUrl(
  componentId: string,
  version: string,
  fill: boolean,
): string {
  const query = new URLSearchParams({ embedded: "1" });
  if (fill) {
    query.set("fill", "1");
  }
  return (
    `${previewApiBase}/api/custom-components/` +
    `${encodeURIComponent(componentId)}/versions/` +
    `${encodeURIComponent(version)}/preview?${query.toString()}`
  );
}

const props = defineProps<{
  node: ComponentNode;
  selected: boolean;
  runtime?: PageRuntimeApi;
  scope?: RuntimeScope;
  interactive?: boolean;
  editable?: boolean;
  viewportHeightMode?: "viewport" | "container";
  customComponents?: Record<string, Component>;
  customManifests?: Record<string, ComponentManifest>;
}>();

const emit = defineEmits<{
  select: [nodeId: string];
  contextMenu: [event: MouseEvent, nodeId: string];
  runtimeEvent: [
    nodeId: string,
    eventName: string,
    payload: unknown,
    scope?: RuntimeScope,
  ];
}>();

const tagByComponent: Record<string, string> = {
  Page: "main",
  Container: "div",
  Row: "div",
  Column: "div",
  Card: "section",
  Text: "p",
  Button: "button",
  Input: "input",
  Image: "div",
  Badge: "span",
  Table: "div",
};

const customManifest = computed(
  () =>
    props.customManifests?.[
      `${props.node.componentId}@${props.node.componentVersion}`
    ] ?? props.customManifests?.[props.node.componentId],
);
const customComponent = computed(
  () =>
    props.customComponents?.[
      `${props.node.componentId}@${props.node.componentVersion}`
    ] ?? props.customComponents?.[props.node.componentId],
);
const customFrame = ref<HTMLIFrameElement | null>(null);
const customFrameWidth = ref(300);
const customFrameHeight = ref(260);
const registeredManifest = computed(
  () =>
    customManifest.value ??
    getComponentDefinition(props.node),
);
const componentName = computed(
  () => customManifest.value?.name ?? getNodeShortName(props.node),
);
const tag = computed(() => tagByComponent[componentName.value] ?? "div");

const resolvedProps = computed(() => {
  if (!customManifest.value) {
    return (
      props.runtime?.resolveNodeProps(props.node, props.scope) ??
      resolveComponentProps(props.node)
    );
  }
  const defaults = Object.fromEntries(
    customManifest.value.props.map((prop) => [prop.name, prop.default]),
  );
  const bound = props.runtime?.resolveNodeProps(props.node, props.scope) ?? {};
  return {
    ...defaults,
    ...props.node.props,
    ...bound,
  };
});

const structuredStyle = computed(() =>
  resolveComponentStyle(props.node),
);

const style = computed(() => {
  const resolved = structuredStyle.value;
  let nodeStyle = resolved;
  if (componentName.value === "Card") {
    const { spacing, ...rest } = resolved;
    nodeStyle = {
      ...rest,
      layout: undefined,
      spacing: spacing
        ? {
            margin: spacing.margin,
          }
        : undefined,
    };
  }
  const nextStyle = structuredStyleToCss(nodeStyle);

  if (componentName.value === "Page" && !nextStyle.backgroundColor) {
    nextStyle.backgroundColor = String(
      resolvedProps.value.background ?? "#fbfaf7",
    );
  }

  if (["Container", "Row", "Column"].includes(componentName.value)) {
    nextStyle.padding ??=
      componentName.value === "Container"
        ? String(resolvedProps.value.padding ?? "24px")
        : "0";
  }
  if (componentName.value === "Row" && !nextStyle.gap) {
    nextStyle.gap = `${String(resolvedProps.value.gap ?? 16)}px`;
  }
  if (componentName.value === "Column" && !nextStyle.gap) {
    nextStyle.gap = `${String(resolvedProps.value.gap ?? 12)}px`;
  }

  if (props.viewportHeightMode === "container") {
    for (const [key, value] of Object.entries(nextStyle)) {
      if (typeof value === "string") {
        nextStyle[key] = value.replace(
          /\b(\d+(?:\.\d+)?)vh\b/gi,
          "$1cqh",
        );
      }
    }
  }

  return nextStyle;
});

const fillsCustomFrame = computed(() => Boolean(style.value.height));
const customPreviewUrl = computed(() => {
  if (
    !props.node.componentId.startsWith("custom.") ||
    customComponent.value
  ) {
    return null;
  }
  return customComponentPreviewUrl(
    props.node.componentId,
    props.node.componentVersion,
    fillsCustomFrame.value,
  );
});
const isCustomEmbed = computed(
  () => customPreviewUrl.value !== null,
);
const customFrameStyle = computed(() => ({
  height: fillsCustomFrame.value
    ? "100%"
    : `${customFrameHeight.value}px`,
}));

const customEmbedStyle = computed(() => {
  const nextStyle = { ...style.value };
  if (!nextStyle.width && !nextStyle.minWidth) {
    nextStyle.width = `${customFrameWidth.value}px`;
  }
  if (!nextStyle.maxWidth) {
    nextStyle.maxWidth = "100%";
  }
  return nextStyle;
});

const childrenStyle = computed(() => {
  if (componentName.value !== "Card") {
    return {};
  }
  return structuredStyleToCss({
    layout: structuredStyle.value.layout,
    spacing: {
      gap: structuredStyle.value.spacing?.gap,
      padding: structuredStyle.value.spacing?.padding,
    },
  });
});

const classes = computed(() => [
  "node",
  `node--${componentName.value.toLowerCase()}`,
  `node--${componentName.value.toLowerCase()}-${String(
    resolvedProps.value.variant ?? resolvedProps.value.tone ?? "default",
  )}`,
  {
    "node--selected": props.selected,
    "node--custom-embed": isCustomEmbed.value,
    "node--custom-editable":
      isCustomEmbed.value && props.editable === true,
  },
]);

const attributes = computed(() => {
  switch (componentName.value) {
    case "Button":
      return {
        type: "button",
        disabled: Boolean(resolvedProps.value.disabled),
      };
    case "Input":
      return {
        type: String(resolvedProps.value.type ?? "text"),
        value: String(resolvedProps.value.value ?? ""),
        placeholder: String(resolvedProps.value.placeholder ?? ""),
        readonly: !props.interactive,
      };
    default:
      return {};
  }
});

const tableColumns = computed(() => {
  const columns = resolvedProps.value.columns;
  return Array.isArray(columns)
    ? (columns as Array<Record<string, unknown>>)
    : [];
});

const tableRows = computed(() => {
  const rows = resolvedProps.value.data;
  return Array.isArray(rows)
    ? (rows as Array<Record<string, unknown>>)
    : [];
});

const text = computed(() => {
  if (
    registeredManifest.value &&
    !customComponent.value &&
    !(componentName.value in tagByComponent)
  ) {
    return `自定义组件 · ${registeredManifest.value.title}`;
  }
  if (componentName.value === "Text") {
    return String(resolvedProps.value.text ?? "");
  }
  if (componentName.value === "Button") {
    return String(resolvedProps.value.text ?? "");
  }
  if (componentName.value === "Badge") {
    return String(resolvedProps.value.text ?? "");
  }
  return "";
});

function cell(row: Record<string, unknown>, key: unknown): string {
  return String(row[String(key)] ?? "");
}

function handleClick(): void {
  if (props.interactive) {
    if ((registeredManifest.value?.events ?? []).includes("click")) {
      emit("runtimeEvent", props.node.id, "click", {}, props.scope);
    }
    return;
  }
  emit("select", props.node.id);
}

function handleInput(event: Event): void {
  if (!props.interactive) {
    return;
  }
  const value = (event.target as HTMLInputElement).value;
  emit("runtimeEvent", props.node.id, "change", {
    value,
    target: { value },
  }, props.scope);
}

function inputPayload(event: Event): Record<string, unknown> {
  const value = (event.target as HTMLInputElement).value ?? "";
  return {
    value,
    target: { value },
  };
}

function handleFocus(event: FocusEvent): void {
  if (!props.interactive || componentName.value !== "Input") {
    return;
  }
  emit(
    "runtimeEvent",
    props.node.id,
    "focus",
    inputPayload(event),
    props.scope,
  );
}

function handleBlur(event: FocusEvent): void {
  if (!props.interactive || componentName.value !== "Input") {
    return;
  }
  emit(
    "runtimeEvent",
    props.node.id,
    "blur",
    inputPayload(event),
    props.scope,
  );
}

function handleRowClick(
  event: MouseEvent,
  row: Record<string, unknown>,
  index: number,
): void {
  if (!props.interactive) {
    return;
  }
  event.stopPropagation();
  emit(
    "runtimeEvent",
    props.node.id,
    "rowClick",
    { row, index },
    props.scope,
  );
}

function handleMediaEvent(
  eventName: "load" | "error",
  event: Event,
): void {
  if (!props.interactive) {
    return;
  }
  emit(
    "runtimeEvent",
    props.node.id,
    eventName,
    { target: event.target },
    props.scope,
  );
}

function handleContextMenu(event: MouseEvent): void {
  if (props.editable) {
    emit("contextMenu", event, props.node.id);
  }
}

function postCustomProps(): void {
  const target = customFrame.value?.contentWindow;
  if (!target || !isCustomEmbed.value) {
    return;
  }
  try {
    const serialized = JSON.parse(
      JSON.stringify(resolvedProps.value),
    ) as Record<string, unknown>;
    target.postMessage(
      {
        type: "pageforge:props",
        props: serialized,
      },
      "*",
    );
  } catch {
    // Keep the default props if a bound value is not serializable.
  }
}

function handleCustomPreviewLoad(): void {
  postCustomProps();
}

function handleCustomPreviewMessage(event: MessageEvent): void {
  if (event.source !== customFrame.value?.contentWindow) {
    return;
  }
  const data = event.data as
    | { type?: unknown; width?: unknown; height?: unknown }
    | null;
  if (data?.type === "pageforge:preview-ready") {
    postCustomProps();
    return;
  }
  if (
    data?.type === "pageforge:preview-size" &&
    typeof data.height === "number" &&
    Number.isFinite(data.height)
  ) {
    if (
      typeof data.width === "number" &&
      Number.isFinite(data.width)
    ) {
      const nextWidth = Math.min(
        1600,
        Math.max(80, Math.ceil(data.width)),
      );
      if (nextWidth !== customFrameWidth.value) {
        customFrameWidth.value = nextWidth;
      }
    }
    const nextHeight = Math.min(
      1800,
      Math.max(80, Math.ceil(data.height)),
    );
    if (nextHeight !== customFrameHeight.value) {
      customFrameHeight.value = nextHeight;
    }
  }
}

watch(
  resolvedProps,
  () => {
    postCustomProps();
  },
  { deep: true },
);

onMounted(() => {
  window.addEventListener("message", handleCustomPreviewMessage);
});

onBeforeUnmount(() => {
  window.removeEventListener("message", handleCustomPreviewMessage);
});
</script>

<template>
  <div
    v-if="isCustomEmbed"
    v-bind="attributes"
    :class="classes"
    :style="customEmbedStyle"
    :data-node-id="node.id"
    :data-component="node.componentId"
    @click.stop="handleClick"
    @contextmenu.stop.prevent="handleContextMenu"
  >
    <iframe
      ref="customFrame"
      class="node__custom-frame"
      :src="customPreviewUrl ?? undefined"
      :style="customFrameStyle"
      sandbox="allow-scripts"
      :title="`自定义组件预览：${registeredManifest?.title ?? node.componentId}`"
      @load="handleCustomPreviewLoad"
    ></iframe>
  </div>
  <component
    v-else
    :is="customComponent ?? tag"
    v-bind="customComponent ? resolvedProps : attributes"
    :class="classes"
    :style="style"
    :data-node-id="node.id"
    :data-component="node.componentId"
    @click.stop="handleClick"
    @input.stop="handleInput"
    @focus="handleFocus"
    @blur="handleBlur"
    @contextmenu.stop.prevent="handleContextMenu"
  >
    <template v-if="customComponent">
      <slot />
    </template>

    <template v-else-if="componentName === 'Card'">
      <header v-if="resolvedProps.title" class="node__card-header">
        <h2>{{ resolvedProps.title }}</h2>
        <p v-if="resolvedProps.description">{{ resolvedProps.description }}</p>
      </header>
      <div class="node__card-body">
        <div class="node__card-children" :style="childrenStyle">
          <slot />
        </div>
      </div>
    </template>

    <template v-else-if="componentName === 'Image'">
      <img
        v-if="resolvedProps.src"
        :src="String(resolvedProps.src)"
        :alt="String(resolvedProps.alt ?? '')"
        @load="handleMediaEvent('load', $event)"
        @error="handleMediaEvent('error', $event)"
      />
      <div v-else class="node__image-placeholder">IMAGE</div>
    </template>

    <template v-else-if="componentName === 'Table'">
      <table>
        <thead>
          <tr>
            <th v-for="column in tableColumns" :key="String(column.key)">
              {{ column.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, index) in tableRows"
            :key="index"
            @click="handleRowClick($event, row, index)"
          >
            <td
              v-for="column in tableColumns"
              :key="String(column.key)"
            >
              {{ cell(row, column.key) }}
            </td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-else>
      {{ text }}
      <slot />
    </template>
  </component>
</template>

