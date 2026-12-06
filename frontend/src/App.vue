<script setup lang="ts">
import { computed, ref } from "vue";

import samplePageJson from "@contracts/examples/welcome-page.json";

import PageRenderer from "@/components/PageRenderer.vue";
import { componentManifests } from "@/registry/components";
import type {
  ComponentManifest,
  ComponentNode,
  PageDocument,
} from "@/types/page";

const page = samplePageJson as unknown as PageDocument;
const selectedId = ref("search_card");
const viewMode = ref<"preview" | "schema">("preview");
const catalogQuery = ref("");

const categoryLabels: Record<string, string> = {
  layout: "布局",
  content: "内容",
  action: "操作",
  form: "表单",
  media: "媒体",
  data: "数据",
};

const componentGlyphs: Record<string, string> = {
  Page: "⌗",
  Container: "□",
  Row: "≡",
  Column: "⋮",
  Card: "▣",
  Text: "T",
  Button: "◉",
  Input: "▭",
  Image: "◫",
  Badge: "●",
  Table: "▦",
};

const horizontalRulers = [0, 240, 480, 720, 960, 1200];
const verticalRulers = [0, 320, 640, 960];

function flattenNodes(node: ComponentNode): ComponentNode[] {
  return [node, ...node.children.flatMap(flattenNodes)];
}

function findNodePath(
  node: ComponentNode,
  targetId: string,
  path: ComponentNode[] = [],
): ComponentNode[] | null {
  const nextPath = [...path, node];
  if (node.id === targetId) {
    return nextPath;
  }

  for (const child of node.children) {
    const result = findNodePath(child, targetId, nextPath);
    if (result) {
      return result;
    }
  }

  return null;
}

const allNodes = computed(() => flattenNodes(page.root));
const selectedPath = computed(
  () => findNodePath(page.root, selectedId.value) ?? [page.root],
);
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
const schemaText = computed(() => JSON.stringify(page, null, 2));

const filteredComponents = computed(() => {
  const query = catalogQuery.value.trim().toLocaleLowerCase();
  if (!query) {
    return componentManifests;
  }

  return componentManifests.filter((component) =>
    `${component.name} ${component.title} ${component.description}`
      .toLocaleLowerCase()
      .includes(query),
  );
});

const catalogGroups = computed(() => {
  const groups = new Map<string, ComponentManifest[]>();
  for (const component of filteredComponents.value) {
    const group = groups.get(component.category) ?? [];
    group.push(component);
    groups.set(component.category, group);
  }

  return [...groups.entries()].map(([category, components]) => ({
    category,
    label: categoryLabels[category] ?? category,
    components,
  }));
});

const selectedProperties = computed(() =>
  Object.entries(selectedNode.value.props).map(([name, value]) => ({
    name,
    label:
      selectedManifest.value?.props.find((prop) => prop.name === name)?.label ??
      name,
    value: formatValue(value),
  })),
);

const selectedEvents = computed(() => {
  const prefix = `${selectedNode.value.id}.`;
  return Object.entries(page.behaviors.events)
    .filter(([key]) => key.startsWith(prefix))
    .map(([key, actions]) => ({
      key,
      eventName: key.slice(prefix.length),
      actions,
    }));
});

function iconFor(componentName: string): string {
  return componentGlyphs[componentName] ?? "◇";
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") {
    return "空";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}
</script>

<template>
  <div class="studio">
    <header class="command-bar">
      <div class="brand-lockup">
        <span class="brand-mark" aria-hidden="true"></span>
        <span class="brand-copy">
          <strong>PageForge</strong>
          <span>页面生成工作台</span>
        </span>
      </div>

      <div class="command-context">
        <span>工作区</span>
        <span class="command-context__slash" aria-hidden="true">/</span>
        <strong>{{ page.name }}</strong>
      </div>

      <div class="command-status">
        <span class="runtime-status">
          <span class="status-dot" aria-hidden="true"></span>
          Vue 3
        </span>
        <span class="command-status__divider" aria-hidden="true"></span>
        <span>Schema 已同步</span>
      </div>
    </header>

    <div class="workbench">
      <aside class="catalog-panel" aria-label="组件资源">
        <div class="panel-title">
          <div>
            <span class="panel-kicker">组件资源</span>
            <h2>从组件开始</h2>
          </div>
          <span class="panel-count">{{ filteredComponents.length }}</span>
        </div>

        <label class="search-field">
          <span class="sr-only">搜索组件</span>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6"></circle>
            <path d="m16 16 4 4"></path>
          </svg>
          <input
            v-model="catalogQuery"
            type="search"
            placeholder="搜索名称或用途"
          />
        </label>

        <div class="catalog-scroll">
          <section
            v-for="group in catalogGroups"
            :key="group.category"
            class="catalog-group"
          >
            <div class="group-heading">
              <span>{{ group.label }}</span>
              <span>{{ group.components.length }}</span>
            </div>

            <article
              v-for="component in group.components"
              :key="component.name"
              class="catalog-item"
            >
              <span class="asset-glyph" aria-hidden="true">
                {{ iconFor(component.name) }}
              </span>
              <span class="asset-copy">
                <strong>{{ component.title }}</strong>
                <span>{{ component.description }}</span>
              </span>
              <span class="asset-kind">
                {{ component.acceptsChildren ? "容器" : "原子" }}
              </span>
            </article>
          </section>

          <p v-if="catalogGroups.length === 0" class="catalog-empty">
            没有匹配的组件。换一个名称，或清空搜索。
          </p>
        </div>

        <div class="rail-footer">
          <span class="stage-tag">M1</span>
          <p>拖拽、嵌套和属性编辑将在下一阶段接入。</p>
        </div>
      </aside>

      <main class="editor-column">
        <div class="editor-toolbar">
          <div class="page-heading">
            <h1>{{ page.name }}</h1>
            <div>
              <code>{{ page.id }}</code>
              <span>桌面画布</span>
            </div>
          </div>

          <div class="segmented-control" aria-label="切换编辑器视图">
            <button
              type="button"
              :aria-pressed="viewMode === 'preview'"
              :class="{ active: viewMode === 'preview' }"
              @click="viewMode = 'preview'"
            >
              页面预览
            </button>
            <button
              type="button"
              :aria-pressed="viewMode === 'schema'"
              :class="{ active: viewMode === 'schema' }"
              @click="viewMode = 'schema'"
            >
              Schema
            </button>
          </div>
        </div>

        <div class="viewport">
          <div class="ruler ruler--top" aria-hidden="true">
            <span v-for="mark in horizontalRulers" :key="mark">{{ mark }}</span>
          </div>
          <div class="ruler ruler--left" aria-hidden="true">
            <span v-for="mark in verticalRulers" :key="mark">{{ mark }}</span>
          </div>

          <div class="canvas-stage">
            <article v-if="viewMode === 'preview'" class="page-frame">
              <div class="frame-meta">
                <span>页面画布</span>
                <span>1440 px / 自适应高度</span>
              </div>
              <div class="canvas-page">
                <PageRenderer
                  :nodes="[page.root]"
                  :selected-id="selectedId"
                  @select="selectedId = $event"
                />
              </div>
            </article>

            <article v-else class="schema-panel">
              <div class="schema-panel__bar">
                <span>page.json</span>
                <span>{{ schemaText.length.toLocaleString() }} 字符</span>
              </div>
              <pre>{{ schemaText }}</pre>
            </article>
          </div>
        </div>

        <footer class="editor-footer">
          <span><strong>{{ allNodes.length }}</strong> 个节点</span>
          <span><strong>{{ eventCount }}</strong> 个动作</span>
          <span><strong>{{ page.target }}</strong> 输出目标</span>
        </footer>
      </main>

      <aside class="inspector-panel" aria-label="节点检查器">
        <div class="inspector-header">
          <div class="node-breadcrumb">
            <span
              v-for="(pathNode, index) in selectedPath"
              :key="pathNode.id"
            >
              {{ pathNode.component }}
              <b v-if="index < selectedPath.length - 1" aria-hidden="true">›</b>
            </span>
          </div>

          <div class="selected-title">
            <span class="selected-glyph" aria-hidden="true">
              {{ iconFor(selectedNode.component) }}
            </span>
            <div>
              <span>当前选择</span>
              <h2>{{ selectedManifest?.title ?? selectedNode.component }}</h2>
            </div>
          </div>

          <code class="node-id">{{ selectedNode.id }}</code>
        </div>

        <section class="inspector-block">
          <div class="block-heading">
            <h3>组件属性</h3>
            <span>{{ selectedProperties.length }} 项</span>
          </div>

          <dl v-if="selectedProperties.length" class="property-list">
            <div
              v-for="property in selectedProperties"
              :key="property.name"
              class="property-row"
            >
              <dt>{{ property.label }}</dt>
              <dd :title="property.value">{{ property.value }}</dd>
            </div>
          </dl>
          <p v-else class="empty-block">这个组件暂时没有可编辑属性。</p>
        </section>

        <section class="inspector-block">
          <div class="block-heading">
            <h3>事件与动作</h3>
            <span>{{ selectedEvents.length }} 项</span>
          </div>

          <div v-if="selectedEvents.length" class="event-list">
            <article
              v-for="event in selectedEvents"
              :key="event.key"
              class="event-item"
            >
              <div>
                <code>{{ event.eventName }}</code>
                <span>{{ event.actions.length }} 个动作</span>
              </div>
              <div class="event-actions">
                <span v-for="action in event.actions" :key="action.type">
                  {{ action.type }}
                </span>
              </div>
            </article>
          </div>
          <p v-else class="empty-block">
            尚未绑定事件。后续可以从右侧检查器添加动作。
          </p>
        </section>

        <section class="inspector-stats">
          <div>
            <span>页面节点</span>
            <strong>{{ allNodes.length }}</strong>
          </div>
          <div>
            <span>动作绑定</span>
            <strong>{{ eventCount }}</strong>
          </div>
          <div>
            <span>契约状态</span>
            <strong>{{ selectedManifest ? "有效" : "未知" }}</strong>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>

