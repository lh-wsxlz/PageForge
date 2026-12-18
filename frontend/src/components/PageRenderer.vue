<script setup lang="ts">
import { computed, type Component } from "vue";

import type {
  PageRuntimeApi,
  RuntimeScope,
} from "@/runtime/usePageRuntime";
import type { ComponentManifest, ComponentNode } from "@/types/page";

import NodeView from "./NodeView.vue";

const props = defineProps<{
  nodes: ComponentNode[];
  selectedId?: string;
  runtime?: PageRuntimeApi;
  interactive?: boolean;
  editable?: boolean;
  viewportHeightMode?: "viewport" | "container";
  scope?: RuntimeScope;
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
    :runtime="runtime"
    :scope="item.scope"
    :interactive="interactive"
    :editable="editable"
    :viewport-height-mode="viewportHeightMode"
    :custom-components="customComponents"
    :custom-manifests="customManifests"
    @select="emit('select', $event)"
    @context-menu="forwardContextMenu"
    @runtime-event="forwardRuntimeEvent"
  >
    <PageRenderer
      v-if="item.node.children.length"
      :nodes="item.node.children"
      :selected-id="selectedId"
      :runtime="runtime"
      :interactive="interactive"
      :editable="editable"
      :viewport-height-mode="viewportHeightMode"
      :scope="item.scope"
      :custom-components="customComponents"
      :custom-manifests="customManifests"
      @select="emit('select', $event)"
      @context-menu="forwardContextMenu"
      @runtime-event="forwardRuntimeEvent"
    />
  </NodeView>
</template>

