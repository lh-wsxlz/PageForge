<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";

import samplePageJson from "@contracts/examples/welcome-page.json";

import { applyPagePatch, generateAgentPatchStream } from "@/agent/agentApi";
import AgentStudio from "@/components/AgentStudio.vue";
import NodeContextMenu from "@/components/NodeContextMenu.vue";
import PageRenderer from "@/components/PageRenderer.vue";
import PresetEditorModal from "@/components/PresetEditorModal.vue";
import PropertyField from "@/components/PropertyField.vue";
import StyleInspector from "@/components/StyleInspector.vue";
import { usePageEditor } from "@/editor/usePageEditor";
import { findNodeLocation } from "@/editor/pageOperations";
import {
  allComponentPresets,
  componentById,
  componentManifests,
  getComponentDefinition,
  getNodeShortName,
  getNodeTypeLabel,
  removeComponentPreset,
  upsertComponentPreset,
} from "@/registry/components";
import { usePageRuntime } from "@/runtime/usePageRuntime";
import type {
  AgentRunResult,
  AgentTraceStep,
} from "@/types/agent";
import type {
  ComponentManifest,
  ComponentNode,
  ComponentProp,
  ComponentPreset,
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
  updateNodeDisplayName,
  updateNodeStyle,
  updateNodeSize,
  detachPreset,
  canDropAt,
  dropPositionFor,
  beginCatalogDrag,
  beginPresetDrag,
  beginNodeDrag,
  clearDrag,
  dropAt,
  undo,
  redo,
  restoreSnapshot,
  selectNode,
  applyExternalPage,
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
const assetMode = ref<"components" | "presets">("components");
const catalogQuery = ref("");
const snapshotOpen = ref(false);
const contextMenu = ref<{ nodeId: string; x: number; y: number } | null>(null);
const presetModal = ref<{
  preset?: ComponentPreset;
  sourceNode?: ComponentNode;
  component?: ComponentManifest;
} | null>(null);
const resizeHandlePosition = ref<{ left: number; top: number } | null>(null);
const resizing = ref(false);
const agentOpen = ref(false);
const agentBusy = ref(false);
const agentResult = ref<AgentRunResult | null>(null);
const agentError = ref("");
const agentNotice = ref("");
const agentTrace = ref<AgentTraceStep[]>([]);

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
  componentById.get(selectedNode.value.componentId),
);
const selectedComponent = computed(() =>
  getComponentDefinition(selectedNode.value),
);
const selectedAgentLabel = computed(
  () =>
    `${getNodeTypeLabel(selectedNode.value)} / ${selectedNode.value.id}`,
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

const filteredPresets = computed(() => {
  const query = catalogQuery.value.trim().toLocaleLowerCase();
  const presets = allComponentPresets.value;
  if (!query) {
    return presets;
  }

  return presets.filter((preset) =>
    [
      preset.title,
      preset.description,
      ...preset.tags,
      ...preset.useCases,
      componentById.get(preset.componentId)?.title ?? "",
    ]
      .join(" ")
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

function iconFor(componentId: string): string {
  const componentName = componentById.get(componentId)?.name;
  return componentName ? componentGlyphs[componentName] ?? "◇" : "◇";
}

function componentTitle(componentId: string): string {
  return componentById.get(componentId)?.title ?? componentId;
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

function updateSelectedDisplayName(value: string): void {
  updateNodeDisplayName(selectedNode.value.id, value);
}

function updateSelectedStyle(
  path: string[],
  value: unknown,
  label: string,
): void {
  updateNodeStyle(selectedNode.value.id, path, value, label);
}

function handleCatalogDragStart(
  event: DragEvent,
  component: ComponentManifest,
): void {
  if (viewMode.value !== "edit") {
    event.preventDefault();
    return;
  }
  beginCatalogDrag(component.id, event);
}

function handlePresetDragStart(
  event: DragEvent,
  preset: ComponentPreset,
): void {
  if (viewMode.value !== "edit") {
    event.preventDefault();
    return;
  }
  beginPresetDrag(preset.id, event);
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
      dragging.value?.type === "node" ? "move" : "copy";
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
      dragging.value?.type === "node" ? "move" : "copy";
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

function openCreatePreset(): void {
  if (selectedNode.value.id === page.value.root.id) {
    return;
  }
  presetModal.value = {
    sourceNode: selectedNode.value,
    component: selectedComponent.value,
  };
}

function openEditPreset(preset: ComponentPreset): void {
  presetModal.value = {
    preset,
    sourceNode:
      selectedNode.value.componentId === preset.componentId
        ? selectedNode.value
        : undefined,
    component: componentById.get(preset.componentId),
  };
}

function savePreset(preset: ComponentPreset): void {
  upsertComponentPreset(preset);
  presetModal.value = null;
}

function deletePreset(preset: ComponentPreset): void {
  const confirmed = window.confirm(
    `删除预设“${preset.title}”？已放入页面的实例不会删除。`,
  );
  if (confirmed) {
    detachPreset(preset.id);
    removeComponentPreset(preset.id);
  }
}

function updateResizeHandle(): void {
  if (
    viewMode.value !== "edit" ||
    selectedNode.value.id === page.value.root.id
  ) {
    resizeHandlePosition.value = null;
    return;
  }
  const element = document.querySelector<HTMLElement>(
    `[data-node-id="${CSS.escape(selectedNode.value.id)}"]`,
  );
  if (!element) {
    resizeHandlePosition.value = null;
    return;
  }
  const rect = element.getBoundingClientRect();
  resizeHandlePosition.value = {
    left: rect.right - 7,
    top: rect.bottom - 7,
  };
}

function startResize(event: PointerEvent): void {
  if (
    viewMode.value !== "edit" ||
    selectedNode.value.id === page.value.root.id
  ) {
    return;
  }
  const element = document.querySelector<HTMLElement>(
    `[data-node-id="${CSS.escape(selectedNode.value.id)}"]`,
  );
  if (!element) {
    return;
  }

  event.preventDefault();
  event.stopPropagation();
  const rect = element.getBoundingClientRect();
  const startX = event.clientX;
  const startY = event.clientY;
  const startWidth = rect.width;
  const startHeight = rect.height;
  const nodeId = selectedNode.value.id;
  resizing.value = true;

  const handleMove = (moveEvent: PointerEvent): void => {
    const width = Math.max(80, startWidth + moveEvent.clientX - startX);
    const height = Math.max(32, startHeight + moveEvent.clientY - startY);
    updateNodeSize(nodeId, width, height);
    void nextTick(updateResizeHandle);
  };
  const handleEnd = (): void => {
    resizing.value = false;
    window.removeEventListener("pointermove", handleMove);
    window.removeEventListener("pointerup", handleEnd);
    window.removeEventListener("pointercancel", handleEnd);
    void nextTick(updateResizeHandle);
  };

  window.addEventListener("pointermove", handleMove);
  window.addEventListener("pointerup", handleEnd, { once: true });
  window.addEventListener("pointercancel", handleEnd, { once: true });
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

function toggleAgent(): void {
  agentOpen.value = !agentOpen.value;
}

async function runAgent(instruction: string): Promise<void> {
  agentOpen.value = true;
  agentBusy.value = true;
  agentError.value = "";
  agentNotice.value = "";
  agentResult.value = null;
  agentTrace.value = [];
  try {
    agentResult.value = await generateAgentPatchStream(
      page.value,
      instruction,
      selectedNode.value.id,
      (event) => {
        if (event.event === "trace") {
          agentTrace.value = [...agentTrace.value, event.data];
        }
      },
    );
    agentTrace.value = agentResult.value.trace;
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "Agent 请求失败。";
  } finally {
    agentBusy.value = false;
  }
}

async function confirmAgentPatch(): Promise<void> {
  const result = agentResult.value;
  if (!result?.patch) {
    return;
  }

  agentBusy.value = true;
  agentError.value = "";
  try {
    const applied = await applyPagePatch(page.value, result.patch);
    if (!applied.applied || !applied.page) {
      agentError.value =
        applied.issues.map((issue) => issue.message).join("；") ||
        "页面已发生变化，请重新生成修改。";
      return;
    }

    const addedNodeId = applied.diff?.addedNodes[0]?.id;
    applyExternalPage(
      applied.page,
      `Agent：${result.patch.summary}`,
      addedNodeId,
    );
    agentNotice.value = `已应用：${result.patch.summary}`;
    agentResult.value = null;
    agentError.value = "";
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "应用 Agent 修改失败。";
  } finally {
    agentBusy.value = false;
  }
}

function discardAgentPatch(): void {
  agentResult.value = null;
  agentError.value = "";
  agentNotice.value = "";
  agentTrace.value = [];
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
    presetModal.value = null;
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
  window.addEventListener("resize", updateResizeHandle);
  window.addEventListener("scroll", updateResizeHandle, true);
  void nextTick(updateResizeHandle);
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
  window.removeEventListener("pointerdown", handleGlobalPointerDown);
  window.removeEventListener("resize", updateResizeHandle);
  window.removeEventListener("scroll", updateResizeHandle, true);
});

watch(
  () => [selectedId.value, viewMode.value, page.value] as const,
  () => {
    void nextTick(updateResizeHandle);
  },
  { deep: true, flush: "post" },
);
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
              <h2>
                {{ assetMode === "components" ? "拖入组件" : "复用预设" }}
              </h2>
          </div>
            <span class="panel-count">
              {{
                assetMode === "components"
                  ? filteredComponents.length
                  : filteredPresets.length
              }}
            </span>
        </div>

          <div class="asset-tabs" role="tablist" aria-label="组件资源类型">
            <button
              type="button"
              role="tab"
              :aria-selected="assetMode === 'components'"
              :class="{ active: assetMode === 'components' }"
              @click="assetMode = 'components'"
            >
              组件
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="assetMode === 'presets'"
              :class="{ active: assetMode === 'presets' }"
              @click="assetMode = 'presets'"
            >
              预设
            </button>
          </div>

        <label class="search-field">
            <span class="sr-only">
              {{ assetMode === "components" ? "搜索组件" : "搜索预设" }}
            </span>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6"></circle>
            <path d="m16 16 4 4"></path>
          </svg>
          <input
            v-model="catalogQuery"
            type="search"
            :placeholder="
              assetMode === 'components'
                ? '搜索名称或用途'
                : '搜索名称、标签或场景'
            "
          />
        </label>

        <div class="catalog-scroll">
          <template v-if="assetMode === 'components'">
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
                :key="component.id"
                class="catalog-item"
                :class="{
                  'catalog-item--fixed': component.id === 'layout.page',
                  'catalog-item--dragging':
                    dragging?.type === 'catalog' &&
                    dragging.componentId === component.id,
                }"
                :draggable="
                  viewMode === 'edit' && component.id !== 'layout.page'
                "
                @dragstart="handleCatalogDragStart($event, component)"
                @dragend="clearDrag"
              >
                <span class="asset-glyph" aria-hidden="true">
                  {{ iconFor(component.id) }}
                </span>
                <span class="asset-copy">
                  <strong>{{ component.title }}</strong>
                  <span>{{ component.description }}</span>
                </span>
                <span class="asset-kind">
                  {{
                    component.id === "layout.page"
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
          </template>

          <template v-else>
            <div class="preset-toolbar">
              <p>预设保存组件属性与样式，可直接拖入画布。</p>
              <button
                type="button"
                :disabled="selectedNode.id === page.root.id"
                @click="openCreatePreset"
              >
                从当前实例新建
              </button>
            </div>

            <article
              v-for="preset in filteredPresets"
              :key="preset.id"
              class="preset-card"
              :class="{
                'catalog-item--dragging':
                  dragging?.type === 'preset' &&
                  dragging.presetId === preset.id,
              }"
              :draggable="viewMode === 'edit'"
              @dragstart="handlePresetDragStart($event, preset)"
              @dragend="clearDrag"
            >
              <div class="preset-card__heading">
                <span class="asset-glyph" aria-hidden="true">
                  {{ iconFor(preset.componentId) }}
                </span>
                <div>
                  <strong>{{ preset.title }}</strong>
                  <span>{{ componentTitle(preset.componentId) }}</span>
                </div>
              </div>
              <p>{{ preset.description }}</p>
              <div class="preset-tags">
                <span v-for="tag in preset.tags.slice(0, 3)" :key="tag">
                  {{ tag }}
                </span>
              </div>
              <div class="preset-card__actions">
                <button type="button" @click.stop="openEditPreset(preset)">
                  编辑
                </button>
                <button type="button" @click.stop="deletePreset(preset)">
                  删除
                </button>
              </div>
            </article>

            <p v-if="filteredPresets.length === 0" class="catalog-empty">
              没有匹配的预设。可以选择一个实例后从当前实例创建。
            </p>
          </template>
        </div>

        <div class="rail-footer">
          <span class="stage-tag">拖拽</span>
          <p>
            {{
              assetMode === "components"
                ? "拖到容器中部可嵌套；拖到边缘可调整顺序。"
                : "预设会带着属性和样式创建新实例。"
            }}
          </p>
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

        <AgentStudio
          :open="agentOpen"
          :busy="agentBusy"
          :result="agentResult"
          :trace="agentTrace"
          :error="agentError"
          :notice="agentNotice"
          :selected-label="selectedAgentLabel"
          @toggle="toggleAgent"
          @run="runAgent"
          @confirm="confirmAgentPatch"
          @discard="discardAgentPatch"
        />
      </main>

      <aside class="inspector-panel" aria-label="节点检查器">
        <div class="inspector-header">
          <div class="node-breadcrumb">
            <span
              v-for="(pathNode, index) in selectedPath"
              :key="pathNode.id"
            >
              {{ getNodeShortName(pathNode) }}
              <b v-if="index < selectedPath.length - 1" aria-hidden="true">›</b>
            </span>
          </div>

          <div class="selected-title">
            <span class="selected-glyph" aria-hidden="true">
              {{ iconFor(selectedNode.componentId) }}
            </span>
            <div>
              <span>当前选择</span>
              <h2>{{ getNodeTypeLabel(selectedNode) }}</h2>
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

        <StyleInspector
          :node="selectedNode"
          @update-display-name="updateSelectedDisplayName"
          @update-style="updateSelectedStyle"
        />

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

    <div
      v-if="resizeHandlePosition && !resizing"
      class="node-resize-handle"
      :style="{
        left: `${resizeHandlePosition.left}px`,
        top: `${resizeHandlePosition.top}px`,
      }"
      title="拖动调整组件尺寸"
      @pointerdown="startResize"
    >
      <span></span>
    </div>

    <PresetEditorModal
      v-if="presetModal"
      :preset="presetModal.preset"
      :source-node="presetModal.sourceNode"
      :component="presetModal.component"
      @close="presetModal = null"
      @save="savePreset"
    />

    <NodeContextMenu
      v-if="contextMenu && contextNode"
      :x="contextMenu.x"
      :y="contextMenu.y"
      :node-title="getNodeTypeLabel(contextNode)"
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

