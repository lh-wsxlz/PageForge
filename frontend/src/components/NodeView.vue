<script setup lang="ts">
import { computed } from "vue";

import type { DropPosition } from "@/editor/pageOperations";
import type {
  PageRuntimeApi,
  RuntimeScope,
} from "@/runtime/usePageRuntime";
import type { ComponentNode } from "@/types/page";

const props = defineProps<{
  node: ComponentNode;
  selected: boolean;
  dragging?: boolean;
  dropPosition?: DropPosition | null;
  runtime?: PageRuntimeApi;
  scope?: RuntimeScope;
  interactive?: boolean;
  editable?: boolean;
}>();

const emit = defineEmits<{
  select: [nodeId: string];
  dragStart: [event: DragEvent, nodeId: string];
  dragOver: [event: DragEvent, nodeId: string];
  drop: [event: DragEvent, nodeId: string];
  dragEnd: [];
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

const tag = computed(() => tagByComponent[props.node.component] ?? "div");

const resolvedProps = computed(
  () =>
    props.runtime?.resolveNodeProps(props.node, props.scope) ??
    props.node.props,
);

const style = computed(() => {
  const nextStyle: Record<string, string | number> = {
    ...(props.node.style ?? {}),
  };

  if (props.node.component === "Page") {
    nextStyle.background = String(resolvedProps.value.background ?? "#fbfaf7");
  }

  if (["Container", "Row", "Column"].includes(props.node.component)) {
    nextStyle.padding =
      props.node.component === "Container"
        ? String(resolvedProps.value.padding ?? "24px")
        : "0";
  }

  return nextStyle;
});

const classes = computed(() => [
  "node",
  `node--${props.node.component.toLowerCase()}`,
  `node--${props.node.component.toLowerCase()}-${String(
    resolvedProps.value.variant ?? resolvedProps.value.tone ?? "default",
  )}`,
  {
    "node--selected": props.selected,
    "node--dragging": props.dragging,
    "node--drop-inside": props.dropPosition === "inside",
    "node--drop-before": props.dropPosition === "before",
    "node--drop-after": props.dropPosition === "after",
  },
]);

const attributes = computed(() => {
  switch (props.node.component) {
    case "Row":
      return { style: { gap: `${String(resolvedProps.value.gap ?? 16)}px` } };
    case "Column":
      return { style: { gap: `${String(resolvedProps.value.gap ?? 12)}px` } };
    case "Button":
      return {
        type: "button",
        disabled: Boolean(resolvedProps.value.disabled),
      };
    case "Input":
      return {
        type: "text",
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
  if (props.node.component === "Text") {
    return String(resolvedProps.value.text ?? "");
  }
  if (props.node.component === "Button") {
    return String(resolvedProps.value.text ?? "");
  }
  if (props.node.component === "Badge") {
    return String(resolvedProps.value.text ?? "");
  }
  return "";
});

function cell(row: Record<string, unknown>, key: unknown): string {
  return String(row[String(key)] ?? "");
}

function handleClick(): void {
  if (props.interactive) {
    if (props.node.component === "Button") {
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

function handleContextMenu(event: MouseEvent): void {
  if (props.editable) {
    emit("contextMenu", event, props.node.id);
  }
}
</script>

<template>
  <component
    :is="tag"
    v-bind="attributes"
    :class="classes"
    :style="style"
    :data-node-id="node.id"
    :data-component="node.component"
    :data-transition="node.transition"
    :draggable="editable && node.component !== 'Page'"
    @click.stop="handleClick"
    @input.stop="handleInput"
    @dragstart.stop="emit('dragStart', $event, node.id)"
    @dragover.stop.prevent="emit('dragOver', $event, node.id)"
    @drop.stop.prevent="emit('drop', $event, node.id)"
    @dragend.stop="emit('dragEnd')"
    @contextmenu.stop.prevent="handleContextMenu"
  >
    <template v-if="node.component === 'Card'">
      <header v-if="resolvedProps.title" class="node__card-header">
        <h2>{{ resolvedProps.title }}</h2>
        <p v-if="resolvedProps.description">{{ resolvedProps.description }}</p>
      </header>
      <div class="node__card-body">
        <slot />
      </div>
    </template>

    <template v-else-if="node.component === 'Image'">
      <img
        v-if="resolvedProps.src"
        :src="String(resolvedProps.src)"
        :alt="String(resolvedProps.alt ?? '')"
      />
      <div v-else class="node__image-placeholder">IMAGE</div>
    </template>

    <template v-else-if="node.component === 'Table'">
      <table>
        <thead>
          <tr>
            <th v-for="column in tableColumns" :key="String(column.key)">
              {{ column.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in tableRows" :key="index">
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

