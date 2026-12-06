<script setup lang="ts">
import type { ComponentNode } from "@/types/page";

import NodeView from "./NodeView.vue";

defineProps<{
  nodes: ComponentNode[];
  selectedId?: string;
}>();

const emit = defineEmits<{
  select: [nodeId: string];
}>();
</script>

<template>
  <NodeView
    v-for="node in nodes"
    :key="node.id"
    :node="node"
    :selected="node.id === selectedId"
    @select="emit('select', $event)"
  >
    <PageRenderer
      v-if="node.children.length"
      :nodes="node.children"
      :selected-id="selectedId"
      @select="emit('select', $event)"
    />
  </NodeView>
</template>

