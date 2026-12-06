<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import samplePageJson from "@contracts/examples/welcome-page.json";

import NodeContextMenu from "@/components/NodeContextMenu.vue";
import PageRenderer from "@/components/PageRenderer.vue";
import PropertyField from "@/components/PropertyField.vue";
import { usePageEditor } from "@/editor/usePageEditor";
import { findNodeLocation } from "@/editor/pageOperations";
import { componentManifests } from "@/registry/components";
import { usePageRuntime } from "@/runtime/usePageRuntime";
import type {
  ComponentManifest,
  ComponentNode,
  ComponentProp,
  PageDocument,
} from "@/types/page";

const pageEditor = usePageEditor(samplePageJson as unknown as PageDocument);
const {
  page,
  selectedId,
  selectedNode,
  allNodes,
  snapshots,
  autosaveLabel,
  canUndo,
  canRedo,
  dragging,
  dropTarget,
  duplicateExistingNode,
  removeExistingNode,
  moveExistingSibling,
  updateNodeProp,
  canDropAt,
  dropPositionFor,
  beginCatalogDrag,
  beginNodeDrag,
  clearDrag,
  dropAt,
  undo,
  redo,
  restoreSnapshot,
  selectNode,
} = pageEditor;

const pageRuntime = usePageRuntime(page);
const {
  logs,
  toast,
  modal,
  dispatchEvent,
  resetRuntime,
  closeToast,
  closeModal,
} = pageRuntime;

const viewMode = ref<"edit" | "run" | "schema">("edit");
const catalogQuery = ref("");
const snapshotOpen = ref(false);
const contextMenu = ref<{ nodeId: string; x: number; y: number } | null>(null);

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

function findNodePath(nodeId: string): ComponentNode[] {
  const path: ComponentNode[] = [];
  const visit = (node: ComponentNode): boolean => {
    path.push(node);
    if (node.id === nodeId) {
      return true;
    }
    for (const child of node.children) {
      if (visit(child)) {
        return true;
      }
    }
    path.pop();
    return false;
  };
  visit(page.value.root);
  return path.length ? path : [page.value.root];
}

const selectedPath = computed(() => findNodePath(selectedId.value));
const selectedManifest = computed(() =>
  componentManifests.find(
    (component) => component.name === selectedNode.value.component,
  ),
);
const eventCount = computed(
  () => Object.values(page.value.behaviors.events).flat().length,
);
const bindingCount = computed(
  () => Object.keys(page.value.behaviors.bindings ?? {}).length,
);
const schemaText = computed(() => JSON.stringify(page.value, null, 2));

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

const selectedProperties = computed(() => selectedManifest.value?.props ?? []);

const selectedEvents = computed(() => {
  const prefix = `${selectedNode.value.id}.`;
  return Object.entries(page.value.behaviors.events)
    .filter(([key]) => key.startsWith(prefix))
    .map(([key, actions]) => ({
      key,
      eventName: key.slice(prefix.length),
      actions,
    }));
});

const contextNode = computed(() => {
  if (!contextMenu.value) {
    return null;
  }
  return (
    allNodes.value.find((node) => node.id === contextMenu.value?.nodeId) ?? null
  );
});
const contextLocation = computed(() => {
  if (!contextMenu.value) {
    return null;
  }
  return findNodeLocation(page.value.root, contextMenu.value.nodeId);
});
const contextCanMoveUp = computed(
  () => Boolean(contextLocation.value?.parent && contextLocation.value.index > 0),
);
const contextCanMoveDown = computed(() => {
  const location = contextLocation.value;
  return Boolean(
    location?.parent &&
      location.index < location.parent.children.length - 1,
  );
});

function iconFor(componentName: string): string {
  return componentGlyphs[componentName] ?? "◇";
}

function propertyValue(property: ComponentProp): unknown {
  return selectedNode.value.props[property.name] ?? property.default;
}

function updateProperty(property: ComponentProp, value: unknown): void {
  updateNodeProp(
    selectedNode.value.id,
    property.name,
    value,
    `编辑${property.label}`,
  );
}

function handleCatalogDragStart(
  event: DragEvent,
  component: ComponentManifest,
): void {
  if (viewMode.value !== "edit") {
    event.preventDefault();
    return;
  }
  beginCatalogDrag(component.name, event);
}

function handleNodeDragStart(event: DragEvent, nodeId: string): void {
  beginNodeDrag(nodeId, event);
}

function handleNodeDragOver(event: DragEvent, targetId: string): void {
  if (viewMode.value !== "edit") {
    return;
  }
  const position = dropPositionFor(event, targetId);
  if (!canDropAt(targetId, position)) {
    dropTarget.value = null;
    return;
  }

  event.preventDefault();
  if (event.dataTransfer) {
    event.dataTransfer.dropEffect =
      dragging.value?.type === "catalog" ? "copy" : "move";
  }
  dropTarget.value = { nodeId: targetId, position };
}

function handleNodeDrop(event: DragEvent, targetId: string): void {
  if (viewMode.value !== "edit") {
    return;
  }
  const position = dropPositionFor(event, targetId);
  dropAt(targetId, position);
}

function handleCanvasDragOver(event: DragEvent): void {
  if (
    viewMode.value !== "edit" ||
    !canDropAt(page.value.root.id, "inside")
  ) {
    return;
  }

  event.preventDefault();
  if (event.dataTransfer) {
    event.dataTransfer.dropEffect =
      dragging.value?.type === "catalog" ? "copy" : "move";
  }
  dropTarget.value = { nodeId: page.value.root.id, position: "inside" };
}

function handleCanvasDrop(event: DragEvent): void {
  if (viewMode.value !== "edit") {
    return;
  }
  event.preventDefault();
  dropAt(page.value.root.id, "inside");
}

function openContextMenu(event: MouseEvent, nodeId: string): void {
  selectNode(nodeId);
  contextMenu.value = {
    nodeId,
    x: Math.min(event.clientX, window.innerWidth - 190),
    y: Math.min(event.clientY, window.innerHeight - 250),
  };
}

function closeContextMenu(): void {
  contextMenu.value = null;
}

function runCurrentContextAction(action: (nodeId: string) => void): void {
  const nodeId = contextMenu.value?.nodeId;
  if (!nodeId) {
    return;
  }
  action(nodeId);
  closeContextMenu();
}

function restoreAndClose(snapshotId: string): void {
  restoreSnapshot(snapshotId);
  snapshotOpen.value = false;
}

function formatSnapshotTime(isoTime: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(isoTime));
}

function formatLogTime(isoTime: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(isoTime));
}

function setViewMode(mode: "edit" | "run" | "schema"): void {
  if (mode === "run" && viewMode.value !== "run") {
    resetRuntime();
  }
  viewMode.value = mode;
}

function handleRuntimeEvent(
  nodeId: string,
  eventName: string,
  payload: unknown,
  scope?: Record<string, unknown>,
): void {
  void dispatchEvent(nodeId, eventName, payload, scope);
}

function isTextEntryTarget(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable ||
      ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
  );
}

function handleGlobalKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    closeContextMenu();
    snapshotOpen.value = false;
    closeToast();
    closeModal();
    return;
  }
  if (isTextEntryTarget(event.target)) {
    return;
  }

  const commandKey = event.ctrlKey || event.metaKey;
  if (commandKey && event.key.toLowerCase() === "z") {
    event.preventDefault();
    event.shiftKey ? redo() : undo();
  } else if (commandKey && event.key.toLowerCase() === "y") {
    event.preventDefault();
    redo();
  }
}

function handleGlobalPointerDown(event: PointerEvent): void {
  const target = event.target;
  if (!(target instanceof Element)) {
    return;
  }
  if (contextMenu.value && !target.closest(".node-context-menu")) {
    closeContextMenu();
  }
  if (
    snapshotOpen.value &&
    !target.closest(".snapshot-popover") &&
    !target.closest("[data-snapshot-toggle]")
  ) {
    snapshotOpen.value = false;
  }
}

onMounted(() => {
  window.addEventListener("keydown", handleGlobalKeydown);
  window.addEventListener("pointerdown", handleGlobalPointerDown);
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
  window.removeEventListener("pointerdown", handleGlobalPointerDown);
});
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
        <span>{{ autosaveLabel }}</span>
      </div>
    </header>

    <div class="workbench">
      <aside class="catalog-panel" aria-label="组件资源">
        <div class="panel-title">
          <div>
            <span class="panel-kicker">组件资源</span>
            <h2>拖入页面</h2>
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
              :class="{
                'catalog-item--fixed': component.name === 'Page',
                'catalog-item--dragging':
                  dragging?.type === 'catalog' &&
                  dragging.component === component.name,
              }"
              :draggable="
                viewMode === 'edit' && component.name !== 'Page'
              "
              @dragstart="handleCatalogDragStart($event, component)"
              @dragend="clearDrag"
            >
              <span class="asset-glyph" aria-hidden="true">
                {{ iconFor(component.name) }}
              </span>
              <span class="asset-copy">
                <strong>{{ component.title }}</strong>
                <span>{{ component.description }}</span>
              </span>
              <span class="asset-kind">
                {{
                  component.name === "Page"
                    ? "根节点"
                    : component.acceptsChildren
                      ? "容器"
                      : "原子"
                }}
              </span>
            </article>
          </section>

          <p v-if="catalogGroups.length === 0" class="catalog-empty">
            没有匹配的组件。换一个名称，或清空搜索。
          </p>
        </div>

        <div class="rail-footer">
          <span class="stage-tag">拖拽</span>
          <p>拖到容器中部可嵌套；拖到边缘可调整顺序。</p>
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

          <div class="editor-actions">
            <div class="history-actions" aria-label="编辑历史">
              <button
                type="button"
                title="撤销 Ctrl+Z"
                :disabled="!canUndo"
                @click="undo"
              >
                撤销
              </button>
              <button
                type="button"
                title="重做 Ctrl+Shift+Z"
                :disabled="!canRedo"
                @click="redo"
              >
                重做
              </button>
            </div>

            <div class="segmented-control" aria-label="切换编辑器视图">
              <button
                type="button"
                :aria-pressed="viewMode === 'edit'"
                :class="{ active: viewMode === 'edit' }"
                @click="setViewMode('edit')"
              >
                编辑画布
              </button>
              <button
                type="button"
                :aria-pressed="viewMode === 'run'"
                :class="{ active: viewMode === 'run' }"
                @click="setViewMode('run')"
              >
                运行
              </button>
              <button
                type="button"
                :aria-pressed="viewMode === 'schema'"
                :class="{ active: viewMode === 'schema' }"
                @click="setViewMode('schema')"
              >
                Schema
              </button>
            </div>

            <button
              class="snapshot-toggle"
              type="button"
              data-snapshot-toggle
              :aria-expanded="snapshotOpen"
              @click="snapshotOpen = !snapshotOpen"
            >
              版本 {{ snapshots.length }}
            </button>

            <div v-if="snapshotOpen" class="snapshot-popover">
              <div class="snapshot-popover__heading">
                <strong>页面快照</strong>
                <span>自动保留最近 12 个</span>
              </div>
              <button
                v-for="snapshot in snapshots"
                :key="snapshot.id"
                type="button"
                class="snapshot-item"
                @click="restoreAndClose(snapshot.id)"
              >
                <span>{{ snapshot.label }}</span>
                <time :datetime="snapshot.createdAt">
                  {{ formatSnapshotTime(snapshot.createdAt) }}
                </time>
              </button>
              <p v-if="snapshots.length === 0" class="snapshot-empty">
                编辑页面后会在这里生成快照。
              </p>
            </div>
          </div>
        </div>

        <div class="viewport">
          <div class="ruler ruler--top" aria-hidden="true">
            <span v-for="mark in horizontalRulers" :key="mark">{{ mark }}</span>
          </div>
          <div class="ruler ruler--left" aria-hidden="true">
            <span v-for="mark in verticalRulers" :key="mark">{{ mark }}</span>
          </div>

          <div
            class="canvas-stage"
            :class="{ 'canvas-stage--dragging': Boolean(dragging) }"
            @dragover="handleCanvasDragOver"
            @drop="handleCanvasDrop"
          >
            <div v-if="dragging" class="canvas-drop-hint">
              放到已有节点内部，或放在页面空白区域追加
            </div>
            <article v-if="viewMode !== 'schema'" class="page-frame">
              <div class="frame-meta">
                <span>{{ viewMode === "run" ? "运行预览" : "页面画布" }}</span>
                <span>
                  {{
                    viewMode === "run"
                      ? "交互已启用"
                      : "拖拽编辑已启用"
                  }}
                </span>
              </div>
              <div class="canvas-page">
                <PageRenderer
                  :nodes="[page.root]"
                  :selected-id="selectedId"
                  :dragging-node-id="
                    dragging?.type === 'node' ? dragging.nodeId : undefined
                  "
                  :drop-target="dropTarget"
                  :runtime="pageRuntime"
                  :interactive="viewMode === 'run'"
                  :editable="viewMode === 'edit'"
                  @select="selectNode"
                  @drag-start="handleNodeDragStart"
                  @drag-over="handleNodeDragOver"
                  @drop="handleNodeDrop"
                  @drag-end="clearDrag"
                  @context-menu="openContextMenu"
                  @runtime-event="handleRuntimeEvent"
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
          <span><strong>{{ bindingCount }}</strong> 个数据绑定</span>
          <span><strong>{{ page.target }}</strong> 输出目标</span>
          <span>自动保存到浏览器</span>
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

          <div v-if="selectedProperties.length" class="property-list">
            <PropertyField
              v-for="property in selectedProperties"
              :key="property.name"
              :property="property"
              :value="propertyValue(property)"
              @update="updateProperty(property, $event)"
            />
          </div>
          <p v-else class="empty-block">
            这个组件没有可编辑属性。右键画布节点可以复制、移动或删除。
          </p>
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
            尚未绑定事件。切换到运行视图后，可以从执行日志观察其他组件的动作。
          </p>
        </section>

        <section class="inspector-block runtime-log-section">
          <div class="block-heading">
            <h3>执行日志</h3>
            <span>{{ logs.length }} 条</span>
          </div>

          <ol v-if="logs.length" class="runtime-log">
            <li
              v-for="entry in logs.slice(0, 12)"
              :key="entry.id"
              :class="`runtime-log__item--${entry.level}`"
            >
              <time :datetime="entry.time">{{ formatLogTime(entry.time) }}</time>
              <strong>{{ entry.action }}</strong>
              <p>{{ entry.message }}</p>
            </li>
          </ol>
          <p v-else class="empty-block">
            切换到“运行”并操作页面后，这里会显示事件、状态更新和请求结果。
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

    <NodeContextMenu
      v-if="contextMenu && contextNode"
      :x="contextMenu.x"
      :y="contextMenu.y"
      :node-title="contextNode.component"
      :can-move-up="contextCanMoveUp"
      :can-move-down="contextCanMoveDown"
      :can-duplicate="contextNode.id !== page.root.id"
      :can-delete="contextNode.id !== page.root.id"
      @edit="runCurrentContextAction(selectNode)"
      @move-up="runCurrentContextAction((nodeId) => moveExistingSibling(nodeId, -1))"
      @move-down="runCurrentContextAction((nodeId) => moveExistingSibling(nodeId, 1))"
      @duplicate="runCurrentContextAction(duplicateExistingNode)"
      @remove="runCurrentContextAction(removeExistingNode)"
    />

    <Teleport to="body">
      <Transition name="runtime-toast">
        <button
          v-if="toast"
          class="runtime-toast"
          type="button"
          aria-live="polite"
          @click="closeToast"
        >
          {{ toast.message }}
        </button>
      </Transition>

      <Transition name="runtime-modal">
        <div
          v-if="modal"
          class="runtime-modal-backdrop"
          @click.self="closeModal"
        >
          <section
            class="runtime-modal"
            role="dialog"
            aria-modal="true"
            :aria-label="modal.title"
          >
            <h2>{{ modal.title }}</h2>
            <p>{{ modal.message }}</p>
            <button type="button" @click="closeModal">关闭</button>
          </section>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

