<script setup lang="ts">
import { computed, type Component } from "vue";

import type { DropPosition } from "@/editor/pageOperations";
import type {
  PageRuntimeApi,
  RuntimeScope,
} from "@/runtime/usePageRuntime";
import type { ComponentManifest, ComponentNode } from "@/types/page";

import NodeView from "./NodeView.vue";

const props = defineProps<{
  nodes: ComponentNode[];
  selectedId?: string;
  draggingNodeId?: string;
  dropTarget?: { nodeId: string; position: DropPosition } | null;
  runtime?: PageRuntimeApi;
  interactive?: boolean;
  editable?: boolean;
  scope?: RuntimeScope;
  customComponents?: Record<string, Component>;
  customManifests?: Record<string, ComponentManifest>;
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

const renderItems = computed(() => {
  const baseScope = props.scope ?? {};
  return props.nodes.flatMap((node) => {
    if (
      props.interactive &&
      props.runtime &&
      !props.runtime.isVisible(node, baseScope)
    ) {
      return [];
    }

    const scopes =
      props.interactive && props.runtime
        ? props.runtime.repeatScopes(node, baseScope)
        : [baseScope];
    return scopes.map((scope, index) => ({
      node,
      scope,
      key: `${node.id}-${index}`,
    }));
  });
});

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

function forwardRuntimeEvent(
  nodeId: string,
  eventName: string,
  payload: unknown,
  scope?: RuntimeScope,
): void {
  emit("runtimeEvent", nodeId, eventName, payload, scope);
}
</script>

<template>
  <NodeView
    v-for="item in renderItems"
    :key="item.key"
    :node="item.node"
    :selected="editable === true && item.node.id === selectedId"
    :dragging="item.node.id === draggingNodeId"
    :drop-position="
      dropTarget?.nodeId === item.node.id ? dropTarget.position : null
    "
    :runtime="runtime"
    :scope="item.scope"
    :interactive="interactive"
    :editable="editable"
    :custom-components="customComponents"
    :custom-manifests="customManifests"
    @select="emit('select', $event)"
    @drag-start="forwardDragStart"
    @drag-over="forwardDragOver"
    @drop="forwardDrop"
    @drag-end="emit('dragEnd')"
    @context-menu="forwardContextMenu"
    @runtime-event="forwardRuntimeEvent"
  >
    <PageRenderer
      v-if="item.node.children.length"
      :nodes="item.node.children"
      :selected-id="selectedId"
      :dragging-node-id="draggingNodeId"
      :drop-target="dropTarget"
      :runtime="runtime"
      :interactive="interactive"
      :editable="editable"
      :scope="item.scope"
      :custom-components="customComponents"
      :custom-manifests="customManifests"
      @select="emit('select', $event)"
      @drag-start="forwardDragStart"
      @drag-over="forwardDragOver"
      @drop="forwardDrop"
      @drag-end="emit('dragEnd')"
      @context-menu="forwardContextMenu"
      @runtime-event="forwardRuntimeEvent"
    />
  </NodeView>
</template>

