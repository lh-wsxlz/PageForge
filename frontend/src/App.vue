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
  getAgentRun,
  resumeAgentRunStream,
  signalAgentPageChanged,
} from "@/agent/agentApi";
import { countActions } from "@/behavior/actions";
import AgentOperations from "@/components/AgentOperations.vue";
import AgentStudio from "@/components/AgentStudio.vue";
import ComponentStudio from "@/components/ComponentStudio.vue";
import DesignTokenPanel from "@/components/DesignTokenPanel.vue";
import IntegrationStudio from "@/components/IntegrationStudio.vue";
import NodeContextMenu from "@/components/NodeContextMenu.vue";
import PageRenderer from "@/components/PageRenderer.vue";
import PresetEditorModal from "@/components/PresetEditorModal.vue";
import ReusableModulePanel from "@/components/ReusableModulePanel.vue";
import { listCustomComponents } from "@/components/componentApi";
import { usePageEditor } from "@/editor/usePageEditor";
import { findNodeLocation } from "@/editor/pageOperations";
import {
  allComponentPresets,
  componentById,
  componentCatalogRevision,
  componentManifests,
  customComponentPresets,
  getComponentDefinition,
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
import type {
  AgentAssetSummary,
  AgentRunResult,
  AgentTraceStep,
} from "@/types/agent";
import type { CustomComponentManifest } from "@/types/component";
import type { ReusableModuleCandidate } from "@/types/module";
import type {
  ApiOperationSpec,
  ComponentManifest,
  ComponentNode,
  ComponentPreset,
  DesignTokenAsset,
  PageDocument,
  ScriptModuleRuntime,
} from "@/types/page";
import type { PageVersionItem } from "@/types/workspace";
import type { ExportVerificationResult } from "@/types/workspace";
import {
  exportProject,
  getPageVersions,
  getWorkspace,
  rollbackPageVersion,
  savePageToServer,
  syncDesignTokens,
  syncPresetAssets,
  verifyProjectExport,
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
  duplicateExistingNode,
  removeExistingNode,
  clearPageContent,
  moveExistingSibling,
  detachPreset,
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
const assetMode = ref<"components" | "tokens" | "modules">("components");
const expandedComponentId = ref<string | null>(null);
const catalogQuery = ref("");
const reusableModuleCount = ref(0);
const snapshotOpen = ref(false);
const componentStudioOpen = ref(false);
const integrationStudioOpen = ref(false);
const resourceLibraryOpen = ref(false);
const toolsMenuOpen = ref(false);
const runtimeConsoleOpen = ref(false);
const contextMenu = ref<{ nodeId: string; x: number; y: number } | null>(null);
const presetModal = ref<{
  preset?: ComponentPreset;
  sourceNode?: ComponentNode;
  component?: ComponentManifest;
} | null>(null);
const agentOperationsOpen = ref(false);
const agentBusy = ref(false);
const agentPauseRequested = ref(false);
const agentResult = ref<AgentRunResult | null>(null);
const agentError = ref("");
const agentNotice = ref("");
const agentRunId = ref<string | null>(null);
const agentHistoryReadonly = ref(false);
const agentHistoryRevision = ref(0);
const agentReuseCandidates = ref<ReusableModuleCandidate[]>([]);
const agentUsedAssets = ref<AgentAssetSummary[]>([]);
const agentArtifactRunId = ref<string | null>(null);
const agentLiveTraces = ref<AgentTraceStep[]>([]);
const agentApplyingPage = ref(false);
const serverVersions = ref<PageVersionItem[]>([]);
const serverVersionsLoading = ref(false);
const exportBusy = ref(false);
const exportVerification = ref<ExportVerificationResult | null>(null);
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

interface PreviewPreset {
  id: string;
  label: string;
  width: number;
  height: number;
}

type PreviewResizeAxis = "width" | "height" | "both";

const PREVIEW_STORAGE_KEY = "pageforge.previewViewport.v1";
const DEFAULT_PREVIEW_SIZE = { width: 960, height: 720 };
const MIN_PREVIEW_WIDTH = 320;
const MIN_PREVIEW_HEIGHT = 360;
const MAX_PREVIEW_WIDTH = 1920;
const MAX_PREVIEW_HEIGHT = 1600;
const previewPresets: PreviewPreset[] = [
  { id: "desktop", label: "桌面", width: 1440, height: 900 },
  { id: "laptop", label: "笔记本", width: 1280, height: 800 },
  { id: "tablet", label: "平板", width: 768, height: 1024 },
  { id: "mobile", label: "手机", width: 390, height: 844 },
];

const previewWidth = ref(DEFAULT_PREVIEW_SIZE.width);
const previewHeight = ref(DEFAULT_PREVIEW_SIZE.height);
const previewResizing = ref<PreviewResizeAxis | null>(null);
const previewResizeStart = ref<{
  axis: PreviewResizeAxis;
  x: number;
  y: number;
  width: number;
  height: number;
} | null>(null);

function clampPreviewSize(
  width: number,
  height: number,
): { width: number; height: number } {
  const safeWidth = Number.isFinite(width)
    ? Math.round(width)
    : DEFAULT_PREVIEW_SIZE.width;
  const safeHeight = Number.isFinite(height)
    ? Math.round(height)
    : DEFAULT_PREVIEW_SIZE.height;
  return {
    width: Math.min(
      MAX_PREVIEW_WIDTH,
      Math.max(MIN_PREVIEW_WIDTH, safeWidth),
    ),
    height: Math.min(
      MAX_PREVIEW_HEIGHT,
      Math.max(MIN_PREVIEW_HEIGHT, safeHeight),
    ),
  };
}

function storedPreviewSizes(): Record<
  string,
  { width: number; height: number }
> {
  try {
    const raw = window.localStorage.getItem(PREVIEW_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function restorePreviewSize(): void {
  const stored = storedPreviewSizes()[page.value.id];
  const next = clampPreviewSize(
    stored?.width ?? DEFAULT_PREVIEW_SIZE.width,
    stored?.height ?? DEFAULT_PREVIEW_SIZE.height,
  );
  previewWidth.value = next.width;
  previewHeight.value = next.height;
}

function persistPreviewSize(): void {
  try {
    const sizes = storedPreviewSizes();
    sizes[page.value.id] = {
      width: previewWidth.value,
      height: previewHeight.value,
    };
    window.localStorage.setItem(
      PREVIEW_STORAGE_KEY,
      JSON.stringify(sizes),
    );
  } catch {
    // Preview dimensions are UI convenience; they never block editing.
  }
}

function applyPreviewSize(
  width: number,
  height: number,
  persist = true,
): void {
  const next = clampPreviewSize(width, height);
  previewWidth.value = next.width;
  previewHeight.value = next.height;
  if (persist) {
    persistPreviewSize();
  }
}

function applyPreviewPreset(preset: PreviewPreset): void {
  applyPreviewSize(preset.width, preset.height);
}

function resetPreviewSize(): void {
  applyPreviewSize(
    DEFAULT_PREVIEW_SIZE.width,
    DEFAULT_PREVIEW_SIZE.height,
  );
}

function setPreviewWidthFromInput(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  applyPreviewSize(value, previewHeight.value);
}

function setPreviewHeightFromInput(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  applyPreviewSize(previewWidth.value, value);
}

function startPreviewResize(
  event: PointerEvent,
  axis: PreviewResizeAxis,
): void {
  if (event.button !== 0) {
    return;
  }
  previewResizeStart.value = {
    axis,
    x: event.clientX,
    y: event.clientY,
    width: previewWidth.value,
    height: previewHeight.value,
  };
  previewResizing.value = axis;
  (event.currentTarget as HTMLElement).setPointerCapture?.(
    event.pointerId,
  );
}

function movePreviewResize(event: PointerEvent): void {
  const start = previewResizeStart.value;
  if (!start) {
    return;
  }
  const nextWidth =
    start.axis === "height"
      ? start.width
      : start.width + (event.clientX - start.x);
  const nextHeight =
    start.axis === "width"
      ? start.height
      : start.height + (event.clientY - start.y);
  applyPreviewSize(nextWidth, nextHeight, false);
}

function finishPreviewResize(event?: PointerEvent): void {
  if (!previewResizeStart.value) {
    return;
  }
  if (event) {
    (event.currentTarget as HTMLElement).releasePointerCapture?.(
      event.pointerId,
    );
  }
  previewResizeStart.value = null;
  previewResizing.value = null;
  persistPreviewSize();
}

function nudgePreviewResize(
  event: KeyboardEvent,
  axis: PreviewResizeAxis,
): void {
  const step = event.shiftKey ? 32 : 8;
  let width = previewWidth.value;
  let height = previewHeight.value;
  if (event.key === "ArrowLeft" && axis !== "height") {
    width -= step;
  } else if (event.key === "ArrowRight" && axis !== "height") {
    width += step;
  } else if (event.key === "ArrowUp" && axis !== "width") {
    height -= step;
  } else if (event.key === "ArrowDown" && axis !== "width") {
    height += step;
  } else {
    return;
  }
  event.preventDefault();
  applyPreviewSize(width, height);
}

const activePreviewPreset = computed(
  () =>
    previewPresets.find(
      (preset) =>
        preset.width === previewWidth.value &&
        preset.height === previewHeight.value,
    )?.id ?? null,
);

const previewCanvasStyle = computed(() => {
  const horizontal =
    previewWidth.value <= 480
      ? 20
      : previewWidth.value <= 800
        ? 32
        : 46;
  const vertical = previewWidth.value <= 480 ? 28 : 42;
  return {
    padding: `${vertical}px ${horizontal}px 48px`,
  };
});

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
  if (assetMode.value === "modules") {
    return reusableModuleCount.value;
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

async function modifyContextNodeWithAgent(nodeId: string): Promise<void> {
  selectNode(nodeId);
  closeContextMenu();
  await nextTick();
  document.getElementById("agent-instruction")?.focus();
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
    if (!exportVerification.value) {
      const verification = await verifyProjectExport(page.value);
      if (!verification.valid) {
        const issues = verification.checks
          .filter((check) => check.status === "failed")
          .map((check) => check.message)
          .join("；");
        throw new Error(
          issues || "导出工程未通过构建验证，请修复后重试。",
        );
      }
      exportVerification.value = verification;
      if (!verification.buildChecked) {
        window.alert(
          "结构校验通过，但当前后端缺少前端构建环境，未执行 Vue 生产构建。再次点击可下载。",
        );
      }
      return;
    }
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

const exportActionLabel = computed(() => {
  if (exportBusy.value) {
    return "校验构建中";
  }
  if (!exportVerification.value) {
    return "校验并导出";
  }
  return exportVerification.value.buildChecked
    ? "下载已验证 ZIP"
    : "下载 ZIP（仅结构校验）";
});

watch(
  page,
  () => {
    exportVerification.value = null;
  },
  { deep: true },
);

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

async function clearPageWithConfirmation(): Promise<void> {
  if (agentBusy.value) {
    window.alert("Agent 正在运行，请先停止或等待当前任务完成后再清空页面。");
    return;
  }
  const nodeCount = Math.max(0, allNodes.value.length - 1);
  const stateKeyCount = Object.keys(page.value.state).length;
  const behaviorBindingCount = Object.keys(
    page.value.behaviors.bindings ?? {},
  ).length;
  const behaviorEventCount = Object.keys(page.value.behaviors.events).length;
  if (
    nodeCount +
      stateKeyCount +
      behaviorBindingCount +
      behaviorEventCount ===
    0
  ) {
    window.alert("当前页面已经是空的。");
    toolsMenuOpen.value = false;
    return;
  }
  const accepted = window.confirm(
    `将清空页面“${page.value.name}”：\n` +
      `• ${nodeCount} 个组件\n` +
      `• ${stateKeyCount} 项页面状态\n` +
      `• ${behaviorBindingCount} 项数据绑定\n` +
      `• ${behaviorEventCount} 项事件\n\n` +
      "页面名称和根容器会保留。清空会生成撤销记录和页面快照，是否继续？",
  );
  toolsMenuOpen.value = false;
  if (!accepted) {
    return;
  }
  if (!clearPageContent()) {
    return;
  }
  if (agentResult.value || agentRunId.value) {
    resetAgentResult();
  }
  agentNotice.value = "页面已清空；可通过“撤销”或“版本”恢复。";
  if (workspaceReady) {
    if (cloudSaveTimer !== undefined) {
      window.clearTimeout(cloudSaveTimer);
      cloudSaveTimer = undefined;
    }
    try {
      await savePageToServer(page.value, "清空页面");
      if (cloudSaveTimer !== undefined) {
        window.clearTimeout(cloudSaveTimer);
        cloudSaveTimer = undefined;
      }
    } catch {
      agentNotice.value =
        "页面已在本地清空，但保存到后端失败；请等待自动保存或手动重试。";
    }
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
    await Promise.all([
      syncPresetCatalog(),
      syncTokenCatalog(),
      refreshCustomComponentCatalog(),
    ]);
    // The server page is authoritative when available. The browser copy
    // remains a snapshot instead of overwriting an Agent result on reload.
    applyExternalPage(
      workspace.page,
      "加载云端页面",
      workspace.page.root.children[0]?.id,
    );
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

async function refreshCustomComponentCatalog(): Promise<void> {
  for (const component of await listCustomComponents()) {
    registerCustomComponentManifest(component.manifest);
  }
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

function recordAgentTrace(trace: AgentTraceStep): void {
  agentLiveTraces.value = [
    ...agentLiveTraces.value.slice(-11),
    trace,
  ];
}

async function runAgent(
  instruction: string,
  conversationId?: string,
  allowClarification = true,
): Promise<void> {
  agentBusy.value = true;
  agentPauseRequested.value = false;
  agentError.value = "";
  agentNotice.value = "";
  agentResult.value = null;
  agentReuseCandidates.value = [];
  agentUsedAssets.value = [];
  agentArtifactRunId.value = null;
  agentRunId.value = null;
  agentHistoryReadonly.value = false;
  agentLiveTraces.value = [
    {
      node: "prepare_run",
      status: "running",
      message: "正在保存当前页面并准备 Agent 运行上下文。",
    },
  ];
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
          recordAgentTrace(event.data);
        }
      },
      conversationId,
      allowClarification,
    );
    agentRunId.value = agentResult.value.runId ?? agentRunId.value;
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "Agent 请求失败。";
  } finally {
    agentPauseRequested.value = false;
    agentBusy.value = false;
    agentHistoryRevision.value += 1;
  }
}

async function resumeRunningAgent(runId: string): Promise<void> {
  if (agentBusy.value) {
    return;
  }
  const previousResult = agentResult.value;
  const previousReadonly = agentHistoryReadonly.value;
  agentBusy.value = true;
  agentPauseRequested.value = false;
  agentError.value = "";
  agentNotice.value = "正在从检查点继续上次运行…";
  agentResult.value = null;
  agentHistoryReadonly.value = false;
  agentLiveTraces.value = [
    {
      node: "resume_run",
      status: "running",
      message: "正在读取检查点并恢复上次运行。",
    },
  ];
  try {
    if (cloudSaveTimer !== undefined) {
      window.clearTimeout(cloudSaveTimer);
      cloudSaveTimer = undefined;
    }
    if (workspaceReady) {
      await savePageToServer(page.value, "Agent 继续前保存");
    }
    agentRunId.value = runId;
    agentResult.value = await resumeAgentRunStream(
      runId,
      (event) => {
        if (event.event === "run") {
          agentRunId.value = event.data.runId;
        } else if (event.event === "trace") {
          recordAgentTrace(event.data);
        }
      },
    );
    agentRunId.value = agentResult.value.runId ?? runId;
    agentNotice.value =
      agentResult.value.status === "awaiting_confirmation"
        ? "已从检查点继续完成，等待确认。"
        : "";
  } catch (error) {
    agentResult.value = previousResult;
    agentHistoryReadonly.value = previousReadonly;
    agentNotice.value = "";
    agentError.value =
      error instanceof Error ? error.message : "继续 Agent 运行失败。";
  } finally {
    agentPauseRequested.value = false;
    agentBusy.value = false;
    agentHistoryRevision.value += 1;
  }
}

async function answerAgentClarification(answer: string): Promise<void> {
  const result = agentResult.value;
  if (
    !result ||
    result.status !== "needs_clarification" ||
    !result.plan
  ) {
    return;
  }
  const original = result.plan.goal || result.plan.summary;
  const assumptions = result.plan.clarification?.assumptions ?? [];
  const supplied = answer.trim();
  const clarification = supplied
    ? supplied
    : `按默认假设继续：${assumptions.join("；") || "采用合理默认值。"}`;
  await runAgent(
    [
      `原始需求：${original}`,
      `澄清回答：${clarification}`,
      "请基于以上信息直接执行，不要再次请求澄清。",
    ].join("\n"),
    result.conversationId ?? undefined,
    false,
  );
}

async function openAgentRun(runId: string): Promise<void> {
  agentHistoryReadonly.value = true;
  agentError.value = "";
  agentNotice.value = "";
  try {
    const record = await getAgentRun(runId);
    agentRunId.value = record.id;
    agentError.value = record.error ?? "";
    agentResult.value = record.result ?? null;
    agentReuseCandidates.value = record.result?.reuseCandidates ?? [];
    agentUsedAssets.value = record.result?.usedAssets ?? [];
    agentArtifactRunId.value = record.id;
    agentHistoryReadonly.value = true;
    agentNotice.value =
      record.status === "applied"
        ? "历史记录：该修改已应用，仅查看执行详情。"
        : "历史记录：正在只读查看执行详情。";
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "加载历史执行详情失败。";
    agentResult.value = null;
    agentReuseCandidates.value = [];
    agentUsedAssets.value = [];
    agentArtifactRunId.value = null;
    agentRunId.value = null;
  }
}

function resetAgentResult(): void {
  agentResult.value = null;
  agentError.value = "";
  agentNotice.value = "";
  agentReuseCandidates.value = [];
  agentUsedAssets.value = [];
  agentArtifactRunId.value = null;
  agentRunId.value = null;
  agentHistoryReadonly.value = false;
  agentPauseRequested.value = false;
  agentLiveTraces.value = [];
}

async function cancelRunningAgent(): Promise<void> {
  if (!agentRunId.value || agentPauseRequested.value) {
    return;
  }
  agentPauseRequested.value = true;
  try {
    const response = await cancelAgentRun(agentRunId.value);
    if (response.status === "cancel_requested") {
      agentNotice.value =
        "已请求暂停，将在当前安全点保存检查点并停止后续步骤。";
    } else {
      agentPauseRequested.value = false;
    }
  } catch (error) {
    agentPauseRequested.value = false;
    agentError.value =
      error instanceof Error ? error.message : "暂停 Agent 运行失败。";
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

  const confirmHighRisk = Boolean(
    result.changeRisk?.requiresConfirmation,
  );
  if (confirmHighRisk) {
    const risk = result.changeRisk;
    const details = risk?.reasons.length
      ? `\n\n${risk.reasons.map((reason) => `• ${reason}`).join("\n")}`
      : "";
    const accepted = window.confirm(
      `这是高风险页面修改。${details}\n\n` +
        `现有节点 ${risk?.existingNodeCount ?? 0} 个，` +
        `预计删除 ${risk?.removedNodeCount ?? 0} 个、` +
        `新增 ${risk?.addedNodeCount ?? 0} 个。\n\n` +
        "确认后会立即替换当前页面。是否继续？",
    );
    if (!accepted) {
      return;
    }
  }

  agentBusy.value = true;
  agentApplyingPage.value = true;
  agentError.value = "";
  try {
    let applied: Awaited<ReturnType<typeof applyAgentRun>>;
    try {
      applied = await applyAgentRun(
        agentRunId.value,
        confirmHighRisk,
      );
    } catch (error) {
      if (
        !confirmHighRisk &&
        error instanceof Error &&
        error.message.includes("高风险操作")
      ) {
        const accepted = window.confirm(
          `${error.message}\n\n是否确认继续应用这次修改？`,
        );
        if (!accepted) {
          return;
        }
        applied = await applyAgentRun(agentRunId.value, true);
      } else {
        throw error;
      }
    }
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
    let resourceRefreshFailed = false;
    try {
      await Promise.all([
        refreshCustomComponentCatalog(),
        refreshIntegrationRuntime(),
      ]);
    } catch {
      resourceRefreshFailed = true;
    }
    const appliedRunId = agentRunId.value;
    agentArtifactRunId.value = appliedRunId;
    agentRunId.value = null;
    applyExternalPage(
      applied.page,
      `Agent：${summary}`,
      addedNodeId,
    );
    agentNotice.value = resourceRefreshFailed
      ? `已应用：${summary}。资源目录刷新失败，请刷新页面确认新组件或脚本已加载。`
      : `已应用：${summary}`;
    agentResult.value = null;
    agentError.value = "";
    agentReuseCandidates.value = applied.reuseCandidates ?? [];
    agentUsedAssets.value = applied.usedAssets ?? [];
    agentHistoryReadonly.value = false;
    agentHistoryRevision.value += 1;
  } catch (error) {
    agentError.value =
      error instanceof Error ? error.message : "应用 Agent 修改失败。";
  } finally {
    agentBusy.value = false;
    agentApplyingPage.value = false;
  }
}

function discardAgentPatch(): void {
  resetAgentResult();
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
    toolsMenuOpen.value = false;
    resourceLibraryOpen.value = false;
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
  if (
    toolsMenuOpen.value &&
    !target.closest(".tools-popover") &&
    !target.closest("[data-tools-toggle]")
  ) {
    toolsMenuOpen.value = false;
  }
}

onMounted(() => {
  restorePreviewSize();
  window.addEventListener("keydown", handleGlobalKeydown);
  window.addEventListener("pointerdown", handleGlobalPointerDown);
  void bootstrapWorkspace();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
  window.removeEventListener("pointerdown", handleGlobalPointerDown);
  if (cloudSaveTimer !== undefined) {
    window.clearTimeout(cloudSaveTimer);
    void savePageToServer(page.value, "关闭页面前保存").catch(() => {
      // Best effort; the latest local state remains in browser storage.
    });
  }
});

watch(page, scheduleCloudSave, { deep: true });
watch(
  () => page.value.id,
  () => {
    restorePreviewSize();
  },
);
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
      <AgentStudio
        :busy="agentBusy"
        :result="agentResult"
        :error="agentError"
        :notice="agentNotice"
        :selected-label="selectedAgentLabel"
        :page-id="page.id"
        :can-cancel="Boolean(agentRunId)"
        :pausing="agentPauseRequested"
        :readonly-result="agentHistoryReadonly"
        :history-revision="agentHistoryRevision"
        :reuse-candidates="agentReuseCandidates"
        :used-assets="agentUsedAssets"
        :candidate-run-id="agentArtifactRunId"
        :live-traces="agentLiveTraces"
        @run="runAgent"
        @resume="resumeRunningAgent"
        @clarify="answerAgentClarification"
        @amend="sendAgentAmendment"
        @cancel="cancelRunningAgent"
        @confirm="confirmAgentPatch"
        @discard="discardAgentPatch"
        @reset="resetAgentResult"
        @open-run="openAgentRun"
      />

      <main class="editor-column">
        <div class="editor-toolbar">
          <div class="page-heading">
            <h1>{{ page.name }}</h1>
            <div>
              <code>{{ page.id }}</code>
              <span>页面预览</span>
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
                页面预览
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
              {{ exportActionLabel }}
            </button>

            <div class="tools-menu">
              <button
                class="snapshot-toggle"
                type="button"
                data-tools-toggle
                :aria-expanded="toolsMenuOpen"
                @click="toolsMenuOpen = !toolsMenuOpen"
              >
                更多
              </button>
              <div v-if="toolsMenuOpen" class="tools-popover">
                <button
                  type="button"
                  @click="
                    resourceLibraryOpen = true;
                    toolsMenuOpen = false;
                  "
                >
                  <strong>资源管理</strong>
                  <span>审核自动沉淀的模块、组件与预设</span>
                </button>
                <button
                  type="button"
                  @click="
                    componentStudioOpen = true;
                    toolsMenuOpen = false;
                  "
                >
                  <strong>组件工坊</strong>
                  <span>新建、预览和修改自定义组件</span>
                </button>
                <button
                  type="button"
                  @click="
                    integrationStudioOpen = true;
                    toolsMenuOpen = false;
                  "
                >
                  <strong>代码与接口</strong>
                  <span>管理脚本和接口的版本</span>
                </button>
                <button
                  type="button"
                  @click="
                    agentOperationsOpen = true;
                    toolsMenuOpen = false;
                  "
                >
                  <strong>Agent 记忆与评测</strong>
                  <span>查看运行记录、记忆与离线回归</span>
                </button>
                <button
                  type="button"
                  class="tool-danger"
                  :disabled="agentBusy"
                  @click="clearPageWithConfirmation"
                >
                  <strong>清空页面</strong>
                  <span>移除全部组件、页面状态、绑定与事件</span>
                </button>
              </div>
            </div>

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
            :class="{ 'canvas-stage--resizing': previewResizing }"
          >
            <div
              v-if="viewMode !== 'schema'"
              class="preview-workspace"
            >
              <section
                class="preview-shell"
                :class="{
                  'preview-shell--resizing': previewResizing,
                }"
                :style="{ width: `${previewWidth}px` }"
                aria-label="可调整大小的页面预览"
              >
                <header class="preview-size-bar">
                  <div
                    class="preview-size-presets"
                    role="group"
                    aria-label="设备预览尺寸"
                  >
                    <button
                      v-for="preset in previewPresets"
                      :key="preset.id"
                      type="button"
                      :aria-pressed="activePreviewPreset === preset.id"
                      :class="{
                        active: activePreviewPreset === preset.id,
                      }"
                      @click="applyPreviewPreset(preset)"
                    >
                      <span>{{ preset.label }}</span>
                      <small>
                        {{ preset.width }}×{{ preset.height }}
                      </small>
                    </button>
                  </div>

                  <div class="preview-size-inputs">
                    <span
                      v-if="!activePreviewPreset"
                      class="preview-size-custom"
                    >
                      自定义
                    </span>
                    <label>
                      <span>宽</span>
                      <input
                        type="number"
                        :min="MIN_PREVIEW_WIDTH"
                        :max="MAX_PREVIEW_WIDTH"
                        step="1"
                        :value="previewWidth"
                        aria-label="预览宽度"
                        @change="setPreviewWidthFromInput"
                      />
                    </label>
                    <span aria-hidden="true">×</span>
                    <label>
                      <span>高</span>
                      <input
                        type="number"
                        :min="MIN_PREVIEW_HEIGHT"
                        :max="MAX_PREVIEW_HEIGHT"
                        step="1"
                        :value="previewHeight"
                        aria-label="预览高度"
                        @change="setPreviewHeightFromInput"
                      />
                    </label>
                    <button
                      class="preview-size-reset"
                      type="button"
                      @click="resetPreviewSize"
                    >
                      重置
                    </button>
                  </div>
                </header>

                <div
                  class="preview-window"
                  :style="{
                    width: `${previewWidth}px`,
                    height: `${previewHeight}px`,
                  }"
                >
                  <article class="page-frame">
                    <div class="frame-meta">
                      <span>
                        {{ viewMode === "run" ? "运行预览" : "页面预览" }}
                      </span>
                      <span>
                        {{ previewWidth }} × {{ previewHeight }} ·
                        {{
                          viewMode === "run"
                            ? "交互已启用"
                            : "点击选中，右键操作"
                        }}
                      </span>
                    </div>
                    <div
                      class="canvas-page"
                      :style="previewCanvasStyle"
                    >
                      <PageRenderer
                        :nodes="[page.root]"
                        :selected-id="selectedId"
                        :runtime="pageRuntime"
                        :interactive="viewMode === 'run'"
                        :editable="viewMode === 'edit'"
                        viewport-height-mode="container"
                        @select="selectNode"
                        @context-menu="openContextMenu"
                        @runtime-event="handleRuntimeEvent"
                      />
                    </div>
                  </article>

                  <button
                    class="preview-resize-handle preview-resize-handle--right"
                    type="button"
                    aria-label="调整预览窗口宽度"
                    title="拖动调整宽度"
                    @pointerdown.prevent="
                      startPreviewResize($event, 'width')
                    "
                    @pointermove="movePreviewResize"
                    @pointerup="finishPreviewResize"
                    @pointercancel="finishPreviewResize"
                    @keydown="
                      nudgePreviewResize($event, 'width')
                    "
                  ></button>
                  <button
                    class="preview-resize-handle preview-resize-handle--bottom"
                    type="button"
                    aria-label="调整预览窗口高度"
                    title="拖动调整高度"
                    @pointerdown.prevent="
                      startPreviewResize($event, 'height')
                    "
                    @pointermove="movePreviewResize"
                    @pointerup="finishPreviewResize"
                    @pointercancel="finishPreviewResize"
                    @keydown="
                      nudgePreviewResize($event, 'height')
                    "
                  ></button>
                  <button
                    class="preview-resize-handle preview-resize-handle--corner"
                    type="button"
                    aria-label="调整预览窗口宽高"
                    title="拖动调整宽高"
                    @pointerdown.prevent="
                      startPreviewResize($event, 'both')
                    "
                    @pointermove="movePreviewResize"
                    @pointerup="finishPreviewResize"
                    @pointercancel="finishPreviewResize"
                    @keydown="
                      nudgePreviewResize($event, 'both')
                    "
                  ></button>
                </div>
              </section>
            </div>

            <article v-else class="schema-panel">
              <div class="schema-panel__bar">
                <span>page.json</span>
                <span>{{ schemaText.length.toLocaleString() }} 字符</span>
              </div>
              <pre>{{ schemaText }}</pre>
            </article>
          </div>
        </div>

        <Transition name="runtime-console">
          <section
            v-if="runtimeConsoleOpen"
            class="runtime-console"
            aria-label="执行日志"
          >
            <header>
              <div>
                <strong>执行日志</strong>
                <span>{{ logs.length }} 条</span>
              </div>
              <button
                type="button"
                aria-label="收起执行日志"
                @click="runtimeConsoleOpen = false"
              >
                收起
              </button>
            </header>
            <ol v-if="logs.length" class="runtime-log">
              <li
                v-for="entry in logs.slice(0, 20)"
                :key="entry.id"
                :class="`runtime-log__item--${entry.level}`"
              >
                <time :datetime="entry.time">
                  {{ formatLogTime(entry.time) }}
                </time>
                <strong>{{ entry.action }}</strong>
                <p>{{ entry.message }}</p>
              </li>
            </ol>
            <p v-else class="runtime-console__empty">
              切换到“运行”并操作页面后，这里会显示事件、状态更新和请求结果。
            </p>
          </section>
        </Transition>

        <footer class="editor-footer">
          <span><strong>{{ allNodes.length }}</strong> 个节点</span>
          <span><strong>{{ eventCount }}</strong> 个动作</span>
          <span><strong>{{ bindingCount }}</strong> 个数据绑定</span>
          <span><strong>{{ page.target }}</strong> 输出目标</span>
          <span>自动保存（浏览器 + 后端）</span>
          <button
            class="runtime-console-toggle"
            type="button"
            :aria-expanded="runtimeConsoleOpen"
            @click="runtimeConsoleOpen = !runtimeConsoleOpen"
          >
            运行日志 <strong>{{ logs.length }}</strong>
          </button>
        </footer>
      </main>
    </div>

    <Teleport to="body">
      <Transition name="resource-drawer">
        <div
          v-if="resourceLibraryOpen"
          class="resource-library-backdrop"
          @click.self="resourceLibraryOpen = false"
        >
          <section
            class="resource-library"
            role="dialog"
            aria-modal="true"
            aria-label="资源管理"
          >
            <header class="resource-library__header">
              <div>
                <span class="panel-kicker">自动沉淀 · 按需检索</span>
                <h2>资源管理</h2>
                <p>
                  可复用模块由成功任务自动发现；组件、预设与样式变量继续作为
                  Agent 生成页面时的受控素材。
                </p>
              </div>
              <button
                type="button"
                aria-label="关闭资源管理"
                @click="resourceLibraryOpen = false"
              >
                关闭
              </button>
            </header>

            <div class="resource-library__toolbar">
              <div
                class="asset-tabs"
                role="tablist"
                aria-label="组件资源类型"
              >
                <button
                  type="button"
                  role="tab"
                  :aria-selected="assetMode === 'components'"
                  :class="{ active: assetMode === 'components' }"
                  @click="assetMode = 'components'"
                >
                  组件与预设
                </button>
                <button
                  type="button"
                  role="tab"
                  :aria-selected="assetMode === 'modules'"
                  :class="{ active: assetMode === 'modules' }"
                  @click="assetMode = 'modules'"
                >
                  可复用模块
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
              <span class="panel-count">
                {{ assetMode === "modules" ? "自动" : assetCount }}
              </span>
            </div>

            <label v-if="assetMode === 'components'" class="search-field">
              <span class="sr-only">搜索组件或预设</span>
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
                      }"
                      :aria-expanded="expandedComponentId === component.id"
                      @click="toggleComponentPresets(component.id)"
                    >
                      <span class="asset-glyph" aria-hidden="true">
                        {{ iconFor(component.id) }}
                      </span>
                      <span class="asset-copy">
                        <strong>{{ component.title }}</strong>
                        <span>{{ component.description }}</span>
                      </span>
                      <span class="asset-kind">
                        {{ presetsForComponent(component.id, false).length }}
                        预设
                      </span>
                      <span class="catalog-item__chevron" aria-hidden="true">
                        {{ expandedComponentId === component.id ? "−" : "+" }}
                      </span>
                    </article>

                    <div
                      v-if="expandedComponentId === component.id"
                      class="component-presets"
                    >
                      <div class="component-presets__bar">
                        <span>
                          该组件的预设 · Agent 生成页面时会参考默认属性与样式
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
                        没有匹配的预设，可在画布中选中实例后保存为预设。
                      </p>
                    </div>
                  </section>
                </section>

                <p v-if="catalogGroups.length === 0" class="catalog-empty">
                  没有匹配的组件。换一个名称，或清空搜索。
                </p>
              </template>

              <DesignTokenPanel
                v-else-if="assetMode === 'tokens'"
                @add="addDesignToken"
                @update="updateDesignToken"
                @remove="deleteDesignToken"
              />
              <ReusableModulePanel
                v-else
                @count="reusableModuleCount = $event"
              />
            </div>

            <footer class="rail-footer">
              <span class="stage-tag">Agent</span>
              <p>
                {{
                  assetMode === "components"
                    ? "组件与预设供 Agent 检索复用，用户可在此维护资源与默认样式。"
                    : assetMode === "modules"
                      ? "模块只暴露摘要，确定复用后才读取完整结构与行为。"
                      : "样式变量（Design Token）用于全局复用样式值，不是 AI Token 用量。"
                }}
              </p>
            </footer>
          </section>
        </div>
      </Transition>
    </Teleport>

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
      @modify="modifyContextNodeWithAgent(contextMenu.nodeId)"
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

