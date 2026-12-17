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

import {
  applyAgentRun,
  appendAgentInstruction,
  cancelAgentRun,
  generateAgentPatchStream,
  signalAgentPageChanged,
} from "@/agent/agentApi";
import { countActions } from "@/behavior/actions";
import AgentOperations from "@/components/AgentOperations.vue";
import AgentStudio from "@/components/AgentStudio.vue";
import BehaviorEditor from "@/components/BehaviorEditor.vue";
import ComponentStudio from "@/components/ComponentStudio.vue";
import DesignTokenPanel from "@/components/DesignTokenPanel.vue";
import IntegrationStudio from "@/components/IntegrationStudio.vue";
import NodeContextMenu from "@/components/NodeContextMenu.vue";
import PageRenderer from "@/components/PageRenderer.vue";
import PresetEditorModal from "@/components/PresetEditorModal.vue";
import PropertyField from "@/components/PropertyField.vue";
import StyleInspector from "@/components/StyleInspector.vue";
import { listCustomComponents } from "@/components/componentApi";
import { hasStoredPage, usePageEditor } from "@/editor/usePageEditor";
import { findNodeLocation } from "@/editor/pageOperations";
import {
  allComponentPresets,
  componentById,
  componentCatalogRevision,
  componentManifests,
  customComponentPresets,
  getComponentDefinition,
  getNodeShortName,
  getNodeTypeLabel,
  hiddenBuiltinPresetIds,
  hydrateComponentPresetAssets,
  isBuiltinPreset,
  isBuiltinPresetModified,
  registerCustomComponentManifest,
  resetBuiltinPreset,
  removeCustomComponentManifest,
  removeComponentPreset,
  upsertComponentPreset,
} from "@/registry/components";
import {
  designTokenCssVariables,
  designTokens,
  hydrateDesignTokens,
  removeDesignToken,
  upsertDesignToken,
} from "@/registry/designTokens";
import { usePageRuntime } from "@/runtime/usePageRuntime";
import type { AgentRunResult } from "@/types/agent";
import type { CustomComponentManifest } from "@/types/component";
import type {
  ActionSpec,
  ApiOperationSpec,
  ComponentManifest,
  ComponentNode,
  ComponentProp,
  ComponentPreset,
  DesignTokenAsset,
  PageDocument,
  ScriptModuleRuntime,
} from "@/types/page";
import type { PageVersionItem } from "@/types/workspace";
import {
  exportProject,
  getPageVersions,
  getWorkspace,
  rollbackPageVersion,
  savePageToServer,
  syncDesignTokens,
  syncPresetAssets,
} from "@/workspace/workspaceApi";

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
  setNodeEvent,
  removeNodeEvent,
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
  repairPageBehaviors,
} = pageEditor;

const scriptModules = ref<ScriptModuleRuntime[]>([]);
const apiOperations = ref<ApiOperationSpec[]>([]);
const pageRuntime = usePageRuntime(page, {
  scriptModules,
  apiOperations,
});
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
const assetMode = ref<"components" | "tokens">("components");
const expandedComponentId = ref<string | null>(null);
const catalogQuery = ref("");
const snapshotOpen = ref(false);
const componentStudioOpen = ref(false);
const integrationStudioOpen = ref(false);
const contextMenu = ref<{ nodeId: string; x: number; y: number } | null>(null);
const presetModal = ref<{
  preset?: ComponentPreset;
  sourceNode?: ComponentNode;
  component?: ComponentManifest;
} | null>(null);
const resizeHandlePosition = ref<{ left: number; top: number } | null>(null);
const resizing = ref(false);
const agentOpen = ref(false);
const agentOperationsOpen = ref(false);
const agentBusy = ref(false);
const agentResult = ref<AgentRunResult | null>(null);
const agentError = ref("");
const agentNotice = ref("");
const agentRunId = ref<string | null>(null);
const agentApplyingPage = ref(false);
const serverVersions = ref<PageVersionItem[]>([]);
const serverVersionsLoading = ref(false);
const exportBusy = ref(false);
let cloudSaveTimer: number | undefined;
let workspaceReady = false;

const categoryLabels: Record<string, string> = {
  layout: "布局",
  content: "内容",
  action: "操作",
  form: "表单",
  media: "媒体",
  data: "数据",
  custom: "自定义",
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
const selectedManifest = computed(() => {
  componentCatalogRevision.value;
  return componentById.get(selectedNode.value.componentId);
});
const selectedComponent = computed(() =>
  getComponentDefinition(selectedNode.value),
);
const selectedAgentLabel = computed(
  () =>
    `${getNodeTypeLabel(selectedNode.value)} / ${selectedNode.value.id}`,
);
const eventCount = computed(
  () =>
    Object.values(page.value.behaviors.events).reduce(
      (total, actions) => total + countActions(actions),
      0,
    ),
);
const bindingCount = computed(
  () => Object.keys(page.value.behaviors.bindings ?? {}).length,
);
const schemaText = computed(() => JSON.stringify(page.value, null, 2));

function presetMatchesQuery(
  preset: ComponentPreset,
  query: string,
): boolean {
  if (!query) {
    return true;
  }
  return [
    preset.title,
    preset.description,
    ...preset.tags,
    ...preset.useCases,
    componentById.get(preset.componentId)?.title ?? "",
  ]
    .join(" ")
    .toLocaleLowerCase()
    .includes(query);
}

function presetsForComponent(
  componentId: string,
  applyQuery = true,
): ComponentPreset[] {
  const query = catalogQuery.value.trim().toLocaleLowerCase();
  const component = componentById.get(componentId);
  const componentMatches =
    !query ||
    Boolean(
      component &&
        `${component.name} ${component.title} ${component.description}`
          .toLocaleLowerCase()
          .includes(query),
    );
  return allComponentPresets.value.filter(
    (preset) =>
      preset.componentId === componentId &&
      (!applyQuery || componentMatches || presetMatchesQuery(preset, query)),
  );
}

const filteredComponents = computed(() => {
  componentCatalogRevision.value;
  const query = catalogQuery.value.trim().toLocaleLowerCase();
  if (!query) {
    return componentManifests;
  }

  return componentManifests.filter(
    (component) =>
      `${component.name} ${component.title} ${component.description}`
        .toLocaleLowerCase()
        .includes(query) ||
      presetsForComponent(component.id).length > 0,
  );
});

const assetCount = computed(() => {
  if (assetMode.value === "components") {
    return filteredComponents.value.length;
  }
  return designTokens.value.length;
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

function toggleComponentPresets(componentId: string): void {
  expandedComponentId.value =
    expandedComponentId.value === componentId ? null : componentId;
}

function canCreatePresetForComponent(componentId: string): boolean {
  return (
    selectedNode.value.id !== page.value.root.id &&
    selectedNode.value.componentId === componentId
  );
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

function updateSelectedEvent(
  eventName: string,
  actions: ActionSpec[],
  label: string,
): void {
  setNodeEvent(selectedNode.value.id, eventName, actions, label);
}

function removeSelectedEvent(eventName: string): void {
  removeNodeEvent(selectedNode.value.id, eventName);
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
    y: Math.min(event.clientY, window.innerHeight - 292),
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

async function toggleSnapshots(): Promise<void> {
  snapshotOpen.value = !snapshotOpen.value;
  if (snapshotOpen.value) {
    await loadServerVersions();
  }
}

async function loadServerVersions(): Promise<void> {
  serverVersionsLoading.value = true;
  try {
    serverVersions.value = (
      await getPageVersions(page.value.id)
    ).items;
  } catch {
    serverVersions.value = [];
  } finally {
    serverVersionsLoading.value = false;
  }
}

async function restoreServerVersion(version: PageVersionItem): Promise<void> {
  try {
    await rollbackPageVersion(page.value.id, version.id);
    const workspace = await getWorkspace(page.value.id);
    applyExternalPage(
      workspace.page,
      `恢复云端版本 v${version.version}`,
      workspace.page.root.children[0]?.id,
    );
    snapshotOpen.value = false;
    await loadServerVersions();
  } catch (error) {
    window.alert(
      error instanceof Error ? error.message : "恢复云端版本失败。",
    );
  }
}

async function downloadProject(): Promise<void> {
  exportBusy.value = true;
  try {
    const { blob, filename } = await exportProject(page.value);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    window.alert(
      error instanceof Error ? error.message : "导出 Vue 工程失败。",
    );
  } finally {
    exportBusy.value = false;
  }
}

function openCreatePresetForNode(nodeId: string): void {
  const node = allNodes.value.find((item) => item.id === nodeId);
  if (!node || node.id === page.value.root.id) {
    return;
  }
  presetModal.value = {
    sourceNode: node,
    component: getComponentDefinition(node),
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

async function syncPresetCatalog(): Promise<void> {
  try {
    await syncPresetAssets(
      customComponentPresets.value,
      hiddenBuiltinPresetIds.value,
    );
  } catch {
    // Local assets remain usable while the backend is offline.
  }
}

async function syncTokenCatalog(): Promise<void> {
  try {
    await syncDesignTokens(designTokens.value);
  } catch {
    // Local tokens remain usable while the backend is offline.
  }
}

function addDesignToken(token: DesignTokenAsset): void {
  upsertDesignToken(token);
  void syncTokenCatalog();
}

function updateDesignToken(token: DesignTokenAsset): void {
  upsertDesignToken(token);
  void syncTokenCatalog();
}

function deleteDesignToken(tokenId: string): void {
  const token = designTokens.value.find((item) => item.id === tokenId);
  if (
    token &&
    window.confirm(
      `删除样式变量“${token.label}”？已引用它的样式需要手动调整。`,
    )
  ) {
    removeDesignToken(tokenId);
    void syncTokenCatalog();
  }
}

function savePreset(preset: ComponentPreset): void {
  upsertComponentPreset(preset);
  presetModal.value = null;
  void syncPresetCatalog();
}

function deletePreset(preset: ComponentPreset): void {
  if (isBuiltinPreset(preset.id)) {
    window.alert("默认预设不可删除，但可以编辑。");
    return;
  }
  const confirmed = window.confirm(
    `删除预设“${preset.title}”？已放入页面的实例不会删除。`,
  );
  if (confirmed && removeComponentPreset(preset.id)) {
    detachPreset(preset.id);
    void syncPresetCatalog();
  }
}

function resetPreset(preset: ComponentPreset): void {
  if (!isBuiltinPresetModified(preset.id)) {
    return;
  }
  if (
    window.confirm(
      `将“${preset.title}”恢复为系统默认属性和样式？`,
    ) &&
    resetBuiltinPreset(preset.id)
  ) {
    void syncPresetCatalog();
  }
}

function scheduleCloudSave(): void {
  if (!workspaceReady) {
    return;
  }
  if (cloudSaveTimer !== undefined) {
    window.clearTimeout(cloudSaveTimer);
  }
  cloudSaveTimer = window.setTimeout(() => {
    cloudSaveTimer = undefined;
    void (async () => {
      try {
        const saved = await savePageToServer(page.value, "自动保存");
        if (
          agentBusy.value &&
          !agentApplyingPage.value &&
          agentRunId.value
        ) {
          await signalAgentPageChanged(
            agentRunId.value,
            saved.revision,
          );
          agentNotice.value =
            "检测到手动编辑，已通知 Agent 停止当前修改。";
        }
      } catch {
        // Browser storage remains available as the offline fallback.
      }
    })();
  }, 600);
}

async function bootstrapWorkspace(): Promise<void> {
  try {
    const workspace = await getWorkspace(page.value.id);
    scriptModules.value = workspace.scriptModules ?? [];
    apiOperations.value = workspace.apiOperations ?? [];
    // A successful workspace load makes the backend the source of truth.
    // Browser storage remains the offline fallback only.
    hydrateComponentPresetAssets(
      workspace.customPresets,
      workspace.hiddenPresetIds,
    );
    hydrateDesignTokens(workspace.designTokens);
    if (!hasStoredPage()) {
      applyExternalPage(
        workspace.page,
        "加载云端页面",
        workspace.page.root.children[0]?.id,
      );
    } else {
      await savePageToServer(page.value, "同步本地页面");
    }
    await Promise.all([syncPresetCatalog(), syncTokenCatalog()]);
    for (const component of await listCustomComponents()) {
      registerCustomComponentManifest(component.manifest);
    }
    workspaceReady = true;
  } catch {
    // The editor continues with browser-local persistence.
  }
}

function handleComponentSaved(manifest: CustomComponentManifest): void {
  registerCustomComponentManifest(manifest);
}

function handleComponentDeleted(componentId: string): void {
  removeCustomComponentManifest(componentId);
}

async function refreshIntegrationRuntime(): Promise<void> {
  try {
    const workspace = await getWorkspace(page.value.id);
    scriptModules.value = workspace.scriptModules ?? [];
    apiOperations.value = workspace.apiOperations ?? [];
  } catch {
    // The current run snapshot stays available until the next successful load.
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
  agentRunId.value = null;
  try {
    const removedReferences = repairPageBehaviors();
    if (removedReferences > 0) {
      agentNotice.value = `已自动清理 ${removedReferences} 条指向不存在节点的绑定或事件。`;
    }
    if (cloudSaveTimer !== undefined) {
      window.clearTimeout(cloudSaveTimer);
      cloudSaveTimer = undefined;
    }
    if (workspaceReady) {
      await savePageToServer(page.value, "Agent 生成前保存");
    }
    agentResult.value = await generateAgentPatchStream(
      page.value,
      instruction,
      selectedNode.value.id,
      (event) => {
        if (event.event === "run") {
          agentRunId.value = event.data.runId;
        } else if (event.event === "trace") {
          console.info("[PageForge Agent]", event.data);
        }
      },
    );
    agentRunId.value = agentResult.value.runId ?? agentRunId.value;
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "Agent 请求失败。";
  } finally {
    agentBusy.value = false;
  }
}

async function cancelRunningAgent(): Promise<void> {
  if (!agentRunId.value) {
    return;
  }
  try {
    await cancelAgentRun(agentRunId.value);
    agentNotice.value = "已发送取消请求，将在当前节点结束后停止。";
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "取消 Agent 运行失败。";
  }
}

async function sendAgentAmendment(instruction: string): Promise<void> {
  if (!agentRunId.value) {
    return;
  }
  try {
    const result = await appendAgentInstruction(
      agentRunId.value,
      instruction,
    );
    agentNotice.value = result.message;
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "追加 Agent 要求失败。";
  }
}

async function confirmAgentPatch(): Promise<void> {
  const result = agentResult.value;
  if (
    !result ||
    result.status !== "awaiting_confirmation" ||
    !agentRunId.value
  ) {
    return;
  }

  agentBusy.value = true;
  agentApplyingPage.value = true;
  agentError.value = "";
  try {
    const applied = await applyAgentRun(agentRunId.value);
    if (!applied.applied || !applied.page) {
      agentError.value =
        applied.issues.map((issue) => issue.message).join("；") ||
        "页面已发生变化，请重新生成修改。";
      return;
    }

    const addedNodeId = applied.diff?.addedNodes[0]?.id;
    const summary =
      result.plan?.summary ??
      result.patch?.summary ??
      "Agent 页面修改";
    agentRunId.value = null;
    applyExternalPage(
      applied.page,
      `Agent：${summary}`,
      addedNodeId,
    );
    agentNotice.value = `已应用：${summary}`;
    agentResult.value = null;
    agentError.value = "";
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "应用 Agent 修改失败。";
  } finally {
    agentBusy.value = false;
    agentApplyingPage.value = false;
  }
}

function discardAgentPatch(): void {
  agentResult.value = null;
  agentError.value = "";
  agentNotice.value = "";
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
  void bootstrapWorkspace();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
  window.removeEventListener("pointerdown", handleGlobalPointerDown);
  window.removeEventListener("resize", updateResizeHandle);
  window.removeEventListener("scroll", updateResizeHandle, true);
  if (cloudSaveTimer !== undefined) {
    window.clearTimeout(cloudSaveTimer);
    void savePageToServer(page.value, "关闭页面前保存").catch(() => {
      // Best effort; the latest local state remains in browser storage.
    });
  }
});

watch(
  () => [selectedId.value, viewMode.value, page.value] as const,
  () => {
    void nextTick(updateResizeHandle);
  },
  { deep: true, flush: "post" },
);

watch(page, scheduleCloudSave, { deep: true });
</script>

<template>
  <div class="studio" :style="designTokenCssVariables">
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
                {{
                  assetMode === "components"
                    ? "组件与预设"
                    : "样式变量"
                }}
              </h2>
          </div>
            <span class="panel-count">
              {{ assetCount }}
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
              :aria-selected="assetMode === 'tokens'"
              :class="{ active: assetMode === 'tokens' }"
              @click="assetMode = 'tokens'"
            >
              样式变量
            </button>
          </div>

        <label v-if="assetMode === 'components'" class="search-field">
            <span class="sr-only">
              搜索组件或预设
            </span>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6"></circle>
            <path d="m16 16 4 4"></path>
          </svg>
          <input
            v-model="catalogQuery"
            type="search"
            placeholder="搜索组件、预设名称或用途"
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

              <section
                v-for="component in group.components"
                :key="component.id"
                class="catalog-component"
              >
                <article
                  class="catalog-item"
                  :class="{
                    'catalog-item--fixed': component.id === 'layout.page',
                    'catalog-item--expanded':
                      expandedComponentId === component.id,
                    'catalog-item--dragging':
                      dragging?.type === 'catalog' &&
                      dragging.componentId === component.id,
                  }"
                  :draggable="
                    viewMode === 'edit' && component.id !== 'layout.page'
                  "
                  :aria-expanded="expandedComponentId === component.id"
                  @click="toggleComponentPresets(component.id)"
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
                      presetsForComponent(component.id, false).length
                    }}
                    预设
                  </span>
                  <span class="catalog-item__chevron" aria-hidden="true">
                    {{
                      expandedComponentId === component.id ? "−" : "+"
                    }}
                  </span>
                </article>

                <div
                  v-if="expandedComponentId === component.id"
                  class="component-presets"
                >
                  <div class="component-presets__bar">
                    <span>
                      该组件的预设 · 拖入画布即可复用属性与样式
                    </span>
                    <button
                      type="button"
                      :disabled="
                        !canCreatePresetForComponent(component.id)
                      "
                      :title="
                        canCreatePresetForComponent(component.id)
                          ? '使用当前选中实例的属性与样式创建预设'
                          : '先在画布中选中这个组件的实例'
                      "
                      @click.stop="
                        openCreatePresetForNode(selectedNode.id)
                      "
                    >
                      从当前实例添加
                    </button>
                  </div>

                  <article
                    v-for="preset in presetsForComponent(component.id)"
                    :key="preset.id"
                    class="preset-card preset-card--nested"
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
                        <span>
                          {{
                            isBuiltinPreset(preset.id)
                              ? isBuiltinPresetModified(preset.id)
                                ? "系统默认 · 已修改"
                                : "系统默认"
                              : "自定义预设"
                          }}
                        </span>
                      </div>
                    </div>
                    <p>{{ preset.description }}</p>
                    <div class="preset-tags">
                      <span
                        v-for="tag in preset.tags.slice(0, 3)"
                        :key="tag"
                      >
                        {{ tag }}
                      </span>
                    </div>
                    <div class="preset-card__actions">
                      <button
                        type="button"
                        @click.stop="openEditPreset(preset)"
                      >
                        编辑
                      </button>
                      <button
                        v-if="isBuiltinPresetModified(preset.id)"
                        type="button"
                        @click.stop="resetPreset(preset)"
                      >
                        恢复默认
                      </button>
                      <button
                        v-if="!isBuiltinPreset(preset.id)"
                        type="button"
                        @click.stop="deletePreset(preset)"
                      >
                        删除
                      </button>
                    </div>
                  </article>

                  <p
                    v-if="presetsForComponent(component.id).length === 0"
                    class="catalog-empty catalog-empty--nested"
                  >
                    没有匹配的预设，可在右侧画布选中实例后保存为预设。
                  </p>
                </div>
              </section>
            </section>

            <p v-if="catalogGroups.length === 0" class="catalog-empty">
              没有匹配的组件。换一个名称，或清空搜索。
            </p>
          </template>

          <DesignTokenPanel
            v-else
            @add="addDesignToken"
            @update="updateDesignToken"
            @remove="deleteDesignToken"
          />
        </div>

        <div class="rail-footer">
          <span class="stage-tag">拖拽</span>
          <p>
            {{
              assetMode === "components"
                ? "拖到容器中部可嵌套；拖到边缘可调整顺序。"
                : "样式变量（Design Token）用于全局复用样式值，不是 AI Token 用量。"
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
              @click="toggleSnapshots"
            >
              版本 {{ snapshots.length }}
            </button>

            <button
              class="snapshot-toggle"
              type="button"
              :disabled="exportBusy"
              @click="downloadProject"
            >
              {{ exportBusy ? "导出中" : "导出 Vue" }}
            </button>

            <button
              class="snapshot-toggle"
              type="button"
              @click="componentStudioOpen = true"
            >
              组件工坊
            </button>

            <button
              class="snapshot-toggle"
              type="button"
              @click="integrationStudioOpen = true"
            >
              代码与接口
            </button>

            <button
              class="snapshot-toggle"
              type="button"
              @click="agentOperationsOpen = true"
            >
              Agent 记忆与评测
            </button>

            <div v-if="snapshotOpen" class="snapshot-popover">
              <div class="snapshot-popover__heading">
                <strong>云端版本</strong>
                <span>{{ serverVersions.length }} 个</span>
              </div>
              <p v-if="serverVersionsLoading" class="snapshot-empty">
                正在加载版本历史…
              </p>
              <button
                v-for="version in serverVersions.slice(0, 8)"
                :key="version.id"
                type="button"
                class="snapshot-item"
                @click="restoreServerVersion(version)"
              >
                <span>v{{ version.version }} · {{ version.label }}</span>
                <time :datetime="version.createdAt">
                  {{ formatSnapshotTime(version.createdAt) }}
                </time>
              </button>
              <p
                v-if="!serverVersionsLoading && serverVersions.length === 0"
                class="snapshot-empty"
              >
                后端暂无可恢复版本。
              </p>
              <div class="snapshot-popover__heading">
                <strong>本地快照</strong>
                <span>最近 12 个</span>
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
          <span>自动保存（浏览器 + 后端）</span>
        </footer>

        <AgentStudio
          :open="agentOpen"
          :busy="agentBusy"
          :result="agentResult"
          :error="agentError"
          :notice="agentNotice"
          :selected-label="selectedAgentLabel"
          :can-cancel="Boolean(agentRunId)"
          @toggle="toggleAgent"
          @run="runAgent"
          @amend="sendAgentAmendment"
          @cancel="cancelRunningAgent"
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
            <span>{{ selectedEvents.length }} 个事件</span>
          </div>

          <BehaviorEditor
            :events="selectedEvents"
            :supported-events="selectedManifest?.events ?? []"
            :scripts="scriptModules"
            :api-operations="apiOperations"
            :disabled="viewMode !== 'edit'"
            @set-event="updateSelectedEvent"
            @remove-event="removeSelectedEvent"
          />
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

    <ComponentStudio
      v-if="componentStudioOpen"
      @close="componentStudioOpen = false"
      @saved="handleComponentSaved"
      @deleted="handleComponentDeleted"
    />

    <IntegrationStudio
      v-if="integrationStudioOpen"
      @close="integrationStudioOpen = false"
      @changed="refreshIntegrationRuntime"
    />

    <AgentOperations
      v-if="agentOperationsOpen"
      @close="agentOperationsOpen = false"
    />

    <NodeContextMenu
      v-if="contextMenu && contextNode"
      :x="contextMenu.x"
      :y="contextMenu.y"
      :node-title="getNodeTypeLabel(contextNode)"
      :can-move-up="contextCanMoveUp"
      :can-move-down="contextCanMoveDown"
      :can-duplicate="contextNode.id !== page.root.id"
      :can-create-preset="contextNode.id !== page.root.id"
      :can-delete="contextNode.id !== page.root.id"
      @edit="runCurrentContextAction(selectNode)"
      @create-preset="runCurrentContextAction(openCreatePresetForNode)"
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

