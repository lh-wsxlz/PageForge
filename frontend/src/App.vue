<script setup lang="ts">
import { computed, ref } from "vue";

import samplePageJson from "@contracts/examples/welcome-page.json";

import PageRenderer from "@/components/PageRenderer.vue";
import { componentManifests } from "@/registry/components";
import type { ComponentNode, PageDocument } from "@/types/page";

const page = samplePageJson as unknown as PageDocument;
const selectedId = ref("search_card");
const viewMode = ref<"preview" | "schema">("preview");

function flattenNodes(node: ComponentNode): ComponentNode[] {
  return [node, ...node.children.flatMap(flattenNodes)];
}

const allNodes = computed(() => flattenNodes(page.root));
const selectedNode = computed(
  () => allNodes.value.find((node) => node.id === selectedId.value) ?? page.root,
);
const selectedManifest = computed(() =>
  componentManifests.find(
    (component) => component.name === selectedNode.value.component,
  ),
);
const eventCount = computed(
  () => Object.values(page.behaviors.events).flat().length,
);

function manifestFor(componentName: string) {
  return componentManifests.find(
    (component) => component.name === componentName,
  );
}
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand">
        <span class="brand__mark">P</span>
        <div>
          <strong>PageForge</strong>
          <span>Agent Workbench</span>
        </div>
      </div>

      <div class="topbar__meta">
        <span class="status-dot"></span>
        Vue 3 contract loaded
      </div>
    </header>

    <div class="workspace">
      <aside class="panel catalog-panel">
        <div class="panel__heading">
          <span>组件库</span>
          <span>{{ componentManifests.length }}</span>
        </div>

        <div class="catalog-list">
          <article
            v-for="component in componentManifests"
            :key="component.name"
            class="catalog-item"
          >
            <div class="catalog-item__icon">
              {{ component.name.slice(0, 1) }}
            </div>
            <div>
              <strong>{{ component.title }}</strong>
              <p>{{ component.description }}</p>
            </div>
          </article>
        </div>

        <p class="panel__note">
          M1 将在这里启用拖拽。当前先验证 Manifest 与渲染器一致。
        </p>
      </aside>

      <main class="canvas-column">
        <div class="canvas-toolbar">
          <div>
            <span class="eyebrow">CURRENT PAGE</span>
            <h1>{{ page.name }}</h1>
          </div>
          <div class="segmented-control">
            <button
              :class="{ active: viewMode === 'preview' }"
              @click="viewMode = 'preview'"
            >
              预览
            </button>
            <button
              :class="{ active: viewMode === 'schema' }"
              @click="viewMode = 'schema'"
            >
              Schema
            </button>
          </div>
        </div>

        <div class="canvas">
          <div v-if="viewMode === 'preview'" class="canvas__page">
            <PageRenderer
              :nodes="[page.root]"
              :selected-id="selectedId"
              @select="selectedId = $event"
            />
          </div>
          <pre v-else class="schema-view">{{ JSON.stringify(page, null, 2) }}</pre>
        </div>
      </main>

      <aside class="panel inspector-panel">
        <div class="panel__heading">
          <span>节点信息</span>
          <code>{{ selectedNode.id }}</code>
        </div>

        <section class="inspector-section">
          <span class="eyebrow">COMPONENT</span>
          <h2>{{ selectedManifest?.title ?? selectedNode.component }}</h2>
          <p>{{ selectedManifest?.description }}</p>
        </section>

        <section class="inspector-section">
          <div class="inspector-section__title">
            <span>属性</span>
            <span>{{ Object.keys(selectedNode.props).length }}</span>
          </div>
          <div
            v-for="(value, key) in selectedNode.props"
            :key="key"
            class="property-row"
          >
            <span>{{ key }}</span>
            <code>{{ String(value) }}</code>
          </div>
        </section>

        <section class="inspector-section metrics">
          <div>
            <span>节点</span>
            <strong>{{ allNodes.length }}</strong>
          </div>
          <div>
            <span>事件</span>
            <strong>{{ eventCount }}</strong>
          </div>
          <div>
            <span>组件</span>
            <strong>{{ manifestFor(selectedNode.component) ? "✓" : "!" }}</strong>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>

