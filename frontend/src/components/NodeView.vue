<script setup lang="ts">
import { computed } from "vue";

import type { DropPosition } from "@/editor/pageOperations";
import type { ComponentNode } from "@/types/page";

const props = defineProps<{
  node: ComponentNode;
  selected: boolean;
  dragging?: boolean;
  dropPosition?: DropPosition | null;
}>();

const emit = defineEmits<{
  select: [nodeId: string];
  dragStart: [event: DragEvent, nodeId: string];
  dragOver: [event: DragEvent, nodeId: string];
  drop: [event: DragEvent, nodeId: string];
  dragEnd: [];
  contextMenu: [event: MouseEvent, nodeId: string];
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

const style = computed(() => {
  const nextStyle: Record<string, string | number> = {
    ...(props.node.style ?? {}),
  };

  if (props.node.component === "Page") {
    nextStyle.background = String(props.node.props.background ?? "#fbfaf7");
  }

  if (["Container", "Row", "Column"].includes(props.node.component)) {
    nextStyle.padding =
      props.node.component === "Container"
        ? String(props.node.props.padding ?? "24px")
        : "0";
  }

  return nextStyle;
});

const classes = computed(() => [
  "node",
  `node--${props.node.component.toLowerCase()}`,
  `node--${props.node.component.toLowerCase()}-${String(
    props.node.props.variant ?? props.node.props.tone ?? "default",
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
      return { style: { gap: `${String(props.node.props.gap ?? 16)}px` } };
    case "Column":
      return { style: { gap: `${String(props.node.props.gap ?? 12)}px` } };
    case "Button":
      return { type: "button" };
    case "Input":
      return {
        type: "text",
        value: String(props.node.props.value ?? ""),
        placeholder: String(props.node.props.placeholder ?? ""),
        readonly: true,
      };
    default:
      return {};
  }
});

const tableColumns = computed(() => {
  const columns = props.node.props.columns;
  return Array.isArray(columns)
    ? (columns as Array<Record<string, unknown>>)
    : [];
});

const tableRows = computed(() => {
  const rows = props.node.props.data;
  return Array.isArray(rows)
    ? (rows as Array<Record<string, unknown>>)
    : [];
});

const text = computed(() => {
  if (props.node.component === "Text") {
    return String(props.node.props.text ?? "");
  }
  if (props.node.component === "Button") {
    return String(props.node.props.text ?? "");
  }
  if (props.node.component === "Badge") {
    return String(props.node.props.text ?? "");
  }
  return "";
});

function cell(row: Record<string, unknown>, key: unknown): string {
  return String(row[String(key)] ?? "");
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
    :draggable="node.component !== 'Page'"
    @click.stop="emit('select', node.id)"
    @dragstart.stop="emit('dragStart', $event, node.id)"
    @dragover.stop.prevent="emit('dragOver', $event, node.id)"
    @drop.stop.prevent="emit('drop', $event, node.id)"
    @dragend.stop="emit('dragEnd')"
    @contextmenu.stop.prevent="emit('contextMenu', $event, node.id)"
  >
    <template v-if="node.component === 'Card'">
      <header v-if="node.props.title" class="node__card-header">
        <h2>{{ node.props.title }}</h2>
        <p v-if="node.props.description">{{ node.props.description }}</p>
      </header>
      <div class="node__card-body">
        <slot />
      </div>
    </template>

    <template v-else-if="node.component === 'Image'">
      <img
        v-if="node.props.src"
        :src="String(node.props.src)"
        :alt="String(node.props.alt ?? '')"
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

