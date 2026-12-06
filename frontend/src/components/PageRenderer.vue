<script setup lang="ts">
import type { ComponentNode } from "@/types/page";
import type { DropPosition } from "@/editor/pageOperations";

import NodeView from "./NodeView.vue";

defineProps<{
  nodes: ComponentNode[];
  selectedId?: string;
  draggingNodeId?: string;
  dropTarget?: { nodeId: string; position: DropPosition } | null;
}>();

const emit = defineEmits<{
  select: [nodeId: string];
  dragStart: [event: DragEvent, nodeId: string];
  dragOver: [event: DragEvent, nodeId: string];
  drop: [event: DragEvent, nodeId: string];
  dragEnd: [];
  contextMenu: [event: MouseEvent, nodeId: string];
}>();

function forwardDragStart(event: DragEvent, nodeId: string): void {
  emit("dragStart", event, nodeId);
}

function forwardDragOver(event: DragEvent, nodeId: string): void {
  emit("dragOver", event, nodeId);
}

function forwardDrop(event: DragEvent, nodeId: string): void {
  emit("drop", event, nodeId);
}

function forwardContextMenu(event: MouseEvent, nodeId: string): void {
  emit("contextMenu", event, nodeId);
}
</script>

<template>
  <NodeView
    v-for="node in nodes"
    :key="node.id"
    :node="node"
    :selected="node.id === selectedId"
    :dragging="node.id === draggingNodeId"
    :drop-position="
      dropTarget?.nodeId === node.id ? dropTarget.position : null
    "
    @select="emit('select', $event)"
    @drag-start="forwardDragStart"
    @drag-over="forwardDragOver"
    @drop="forwardDrop"
    @drag-end="emit('dragEnd')"
    @context-menu="forwardContextMenu"
  >
    <PageRenderer
      v-if="node.children.length"
      :nodes="node.children"
      :selected-id="selectedId"
      :dragging-node-id="draggingNodeId"
      :drop-target="dropTarget"
      @select="emit('select', $event)"
      @drag-start="forwardDragStart"
      @drag-over="forwardDragOver"
      @drop="forwardDrop"
      @drag-end="emit('dragEnd')"
      @context-menu="forwardContextMenu"
    />
  </NodeView>
</template>

