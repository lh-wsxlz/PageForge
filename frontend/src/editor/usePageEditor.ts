import { computed, onBeforeUnmount, ref, watch } from "vue";

import {
  componentById,
  getDefaultProps,
  getPresetById,
} from "@/registry/components";
import type { ComponentNode, PageDocument } from "@/types/page";
import type { ActionSpec } from "@/types/page";

import { migratePageDocument } from "./pageMigration";
import {
  canInsertNode,
  canMoveNode,
  duplicateNode,
  findNode,
  findNodeLocation,
  flattenNodes,
  insertNode,
  moveNode,
  moveSibling,
  pruneDanglingBehaviors,
  removeNode,
  setNodeProp,
  type DropPosition,
} from "./pageOperations";

const PAGE_STORAGE_KEY = "pageforge.page.v2";
const SNAPSHOT_STORAGE_KEY = "pageforge.snapshots.v2";
const HISTORY_LIMIT = 50;
const SNAPSHOT_LIMIT = 12;

export type AutosaveStatus = "pending" | "saved";

export function hasStoredPage(): boolean {
  return (
    typeof localStorage !== "undefined" &&
    localStorage.getItem(PAGE_STORAGE_KEY) !== null
  );
}
export type DragPayload =
  | { type: "catalog"; componentId: string }
  | { type: "preset"; presetId: string }
  | { type: "node"; nodeId: string };

export interface DropTarget {
  nodeId: string;
  position: DropPosition;
}

export interface PageSnapshot {
  id: string;
  label: string;
  createdAt: string;
  page: PageDocument;
}

interface HistoryEntry {
  label: string;
  page: PageDocument;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function makeId(componentName: string): string {
  const suffix =
    globalThis.crypto?.randomUUID?.().slice(0, 8) ??
    Math.random().toString(16).slice(2, 10);
  return `${componentName.toLowerCase()}_${suffix}`;
}

function loadPage(source: PageDocument): PageDocument {
  try {
    const stored = localStorage.getItem(PAGE_STORAGE_KEY);
    if (stored) {
      const candidate = migratePageDocument(JSON.parse(stored));
      if (candidate.root?.id) {
        localStorage.setItem(PAGE_STORAGE_KEY, JSON.stringify(candidate));
        return candidate;
      }
    }
  } catch {
    // Invalid local state falls back to the checked-in example.
  }
  return clone(source);
}

function loadSnapshots(): PageSnapshot[] {
  try {
    const stored = localStorage.getItem(SNAPSHOT_STORAGE_KEY);
    if (!stored) {
      return [];
    }
    const candidate = JSON.parse(stored) as PageSnapshot[];
    if (!Array.isArray(candidate)) {
      return [];
    }
    return candidate
      .flatMap((snapshot) => {
        try {
          return [
            {
              ...snapshot,
              page: migratePageDocument(snapshot.page),
            },
          ];
        } catch {
          return [];
        }
      })
      .slice(0, SNAPSHOT_LIMIT);
  } catch {
    return [];
  }
}

export function usePageEditor(source: PageDocument) {
  const page = ref<PageDocument>(loadPage(source));
  const selectedId = ref(
    page.value.root.children[0]?.id ?? page.value.root.id,
  );
  const past = ref<HistoryEntry[]>([]);
  const future = ref<HistoryEntry[]>([]);
  const snapshots = ref<PageSnapshot[]>(loadSnapshots());
  const autosaveStatus = ref<AutosaveStatus>("saved");
  const dragging = ref<DragPayload | null>(null);
  const dropTarget = ref<DropTarget | null>(null);

  let autosaveTimer: number | undefined;
  let lastPropertyEdit = { key: "", at: 0 };
  let lastBehaviorEdit = { key: "", at: 0 };

  const canUndo = computed(() => past.value.length > 0);
  const canRedo = computed(() => future.value.length > 0);
  const autosaveLabel = computed(() =>
    autosaveStatus.value === "pending" ? "正在自动保存" : "已自动保存",
  );

  function supportsChildren(node: ComponentNode): boolean {
    return componentById.get(node.componentId)?.acceptsChildren ?? false;
  }

  function flushPage(): void {
    if (autosaveTimer !== undefined) {
      window.clearTimeout(autosaveTimer);
      autosaveTimer = undefined;
    }
    localStorage.setItem(PAGE_STORAGE_KEY, JSON.stringify(page.value));
    autosaveStatus.value = "saved";
  }

  function persistPage(): void {
    autosaveStatus.value = "pending";
    if (autosaveTimer !== undefined) {
      window.clearTimeout(autosaveTimer);
    }
    autosaveTimer = window.setTimeout(flushPage, 280);
  }

  function persistSnapshots(): void {
    localStorage.setItem(
      SNAPSHOT_STORAGE_KEY,
      JSON.stringify(snapshots.value),
    );
  }

  function recordSnapshot(label: string): void {
    snapshots.value = [
      {
        id: `snapshot_${Date.now()}_${Math.random().toString(16).slice(2, 7)}`,
        label,
        createdAt: new Date().toISOString(),
        page: clone(page.value),
      },
      ...snapshots.value,
    ].slice(0, SNAPSHOT_LIMIT);
    persistSnapshots();
  }

  function pushHistory(label: string, before: PageDocument): void {
    past.value.push({ label, page: before });
    if (past.value.length > HISTORY_LIMIT) {
      past.value.shift();
    }
    future.value = [];
  }

  function commit(label: string, mutate: (root: ComponentNode) => boolean): boolean {
    const before = clone(page.value);
    if (!mutate(page.value.root)) {
      return false;
    }

    pushHistory(label, before);
    recordSnapshot(label);
    return true;
  }

  function undo(): void {
    const entry = past.value.pop();
    if (!entry) {
      return;
    }
    future.value.push({ label: entry.label, page: clone(page.value) });
    page.value = clone(entry.page);
    lastPropertyEdit = { key: "", at: 0 };
    lastBehaviorEdit = { key: "", at: 0 };
  }

  function redo(): void {
    const entry = future.value.pop();
    if (!entry) {
      return;
    }
    past.value.push({ label: entry.label, page: clone(page.value) });
    page.value = clone(entry.page);
    lastPropertyEdit = { key: "", at: 0 };
    lastBehaviorEdit = { key: "", at: 0 };
  }

  function addComponent(
    componentId: string,
    targetId: string,
    position: DropPosition,
  ): boolean {
    const manifest = componentById.get(componentId);
    if (!manifest || manifest.name === "Page") {
      return false;
    }

    const node: ComponentNode = {
      id: makeId(manifest.name),
      componentId: manifest.id,
      componentVersion: manifest.version,
      props: getDefaultProps(manifest),
      style: {},
      children: [],
    };

    const inserted = commit(`添加${manifest.title}`, (root) =>
      insertNode(root, targetId, position, node, supportsChildren),
    );
    if (inserted) {
      selectedId.value = node.id;
    }
    return inserted;
  }

  function addPreset(
    presetId: string,
    targetId: string,
    position: DropPosition,
  ): boolean {
    const preset = getPresetById(presetId);
    const manifest = preset
      ? componentById.get(preset.componentId)
      : undefined;
    if (!preset || !manifest || manifest.name === "Page") {
      return false;
    }

    const node: ComponentNode = {
      id: makeId(manifest.name),
      componentId: manifest.id,
      componentVersion: manifest.version,
      presetId: preset.id,
      presetVersion: preset.version,
      displayName: preset.title,
      props: clone(preset.props),
      style: clone(preset.style ?? {}),
      children: [],
    };
    const inserted = commit(`添加预设：${preset.title}`, (root) =>
      insertNode(root, targetId, position, node, supportsChildren),
    );
    if (inserted) {
      selectedId.value = node.id;
    }
    return inserted;
  }

  function moveExistingNode(
    nodeId: string,
    targetId: string,
    position: DropPosition,
  ): boolean {
    return commit("移动组件", (root) =>
      moveNode(root, nodeId, targetId, position, supportsChildren),
    );
  }

  function duplicateExistingNode(nodeId: string): boolean {
    if (nodeId === page.value.root.id) {
      return false;
    }

    let duplicatedId: string | null = null;
    const changed = commit("复制组件", (root) => {
      duplicatedId = duplicateNode(root, nodeId, makeId);
      return duplicatedId !== null;
    });
    if (changed && duplicatedId) {
      selectedId.value = duplicatedId;
    }
    return changed;
  }

  function removeExistingNode(nodeId: string): boolean {
    if (nodeId === page.value.root.id) {
      return false;
    }

    const parentId = findNodeLocation(page.value.root, nodeId)?.parent?.id;
    const changed = commit("删除组件", (root) =>
      removeNode(root, nodeId, page.value.behaviors),
    );
    if (changed) {
      selectedId.value = parentId ?? page.value.root.id;
    }
    return changed;
  }

  function moveExistingSibling(nodeId: string, direction: -1 | 1): boolean {
    return commit(direction < 0 ? "上移组件" : "下移组件", (root) =>
      moveSibling(root, nodeId, direction),
    );
  }

  function updateNodeProp(
    nodeId: string,
    propName: string,
    value: unknown,
    label: string,
  ): boolean {
    const node = findNode(page.value.root, nodeId);
    if (!node || JSON.stringify(node.props[propName]) === JSON.stringify(value)) {
      return false;
    }

    const now = Date.now();
    const editKey = `${nodeId}.${propName}`;
    const startsNewHistoryStep =
      lastPropertyEdit.key !== editKey || now - lastPropertyEdit.at > 900;
    const before = startsNewHistoryStep ? clone(page.value) : null;

    if (!setNodeProp(page.value.root, nodeId, propName, value)) {
      return false;
    }

    future.value = [];
    if (before) {
      pushHistory(label, before);
      recordSnapshot(label);
    }
    lastPropertyEdit = { key: editKey, at: now };
    return true;
  }

  function updateNodeDisplayName(nodeId: string, displayName: string): boolean {
    const node = findNode(page.value.root, nodeId);
    const nextName = displayName.trim();
    if (!node || node.displayName === nextName) {
      return false;
    }

    const before = clone(page.value);
    if (nextName) {
      node.displayName = nextName;
    } else {
      delete node.displayName;
    }
    pushHistory("重命名实例", before);
    recordSnapshot("重命名实例");
    return true;
  }

  function setNodeEvent(
    nodeId: string,
    eventName: string,
    actions: ActionSpec[],
    label = "编辑事件动作",
  ): boolean {
    const node = findNode(page.value.root, nodeId);
    const normalizedEvent = eventName.trim();
    if (!node || !normalizedEvent) {
      return false;
    }
    const key = `${nodeId}.${normalizedEvent}`;
    const current = page.value.behaviors.events[key];
    if (
      JSON.stringify(current ?? []) === JSON.stringify(actions)
    ) {
      return false;
    }

    const now = Date.now();
    const editKey = `${key}`;
    const startsNewHistoryStep =
      lastBehaviorEdit.key !== editKey ||
      now - lastBehaviorEdit.at > 900;
    const before = startsNewHistoryStep ? clone(page.value) : null;

    page.value.behaviors.events[key] = clone(actions);
    future.value = [];
    if (before) {
      pushHistory(label, before);
      recordSnapshot(label);
    }
    lastBehaviorEdit = { key: editKey, at: now };
    return true;
  }

  function removeNodeEvent(
    nodeId: string,
    eventName: string,
    label = "删除事件绑定",
  ): boolean {
    const key = `${nodeId}.${eventName}`;
    if (!(key in page.value.behaviors.events)) {
      return false;
    }
    const before = clone(page.value);
    delete page.value.behaviors.events[key];
    pushHistory(label, before);
    recordSnapshot(label);
    future.value = [];
    lastBehaviorEdit = { key: "", at: 0 };
    return true;
  }

  function updateNodeStyle(
    nodeId: string,
    path: string[],
    value: unknown,
    label: string,
  ): boolean {
    const node = findNode(page.value.root, nodeId);
    if (!node || !path.length) {
      return false;
    }

    const current = path.reduce<unknown>(
      (cursor, key) =>
        cursor && typeof cursor === "object"
          ? (cursor as Record<string, unknown>)[key]
          : undefined,
      node.style,
    );
    if (JSON.stringify(current) === JSON.stringify(value)) {
      return false;
    }

    const now = Date.now();
    const editKey = `${nodeId}.style.${path.join(".")}`;
    const startsNewHistoryStep =
      lastPropertyEdit.key !== editKey || now - lastPropertyEdit.at > 900;
    const before = startsNewHistoryStep ? clone(page.value) : null;

    const style = (node.style ??= {});
    let cursor: Record<string, unknown> = style as Record<string, unknown>;
    for (const key of path.slice(0, -1)) {
      const next = cursor[key];
      if (!next || typeof next !== "object" || Array.isArray(next)) {
        cursor[key] = {};
      }
      cursor = cursor[key] as Record<string, unknown>;
    }
    const finalKey = path.at(-1)!;
    if (value === undefined || value === "") {
      delete cursor[finalKey];
    } else {
      cursor[finalKey] = value;
    }

    future.value = [];
    if (before) {
      pushHistory(label, before);
      recordSnapshot(label);
    }
    lastPropertyEdit = { key: editKey, at: now };
    return true;
  }

  function updateNodeSize(
    nodeId: string,
    width: number,
    height: number,
    label = "调整组件尺寸",
  ): boolean {
    const node = findNode(page.value.root, nodeId);
    if (!node || nodeId === page.value.root.id) {
      return false;
    }

    const size = node.style?.size;
    const nextWidth = `${Math.round(width)}px`;
    const nextHeight = `${Math.round(height)}px`;
    if (size?.width === nextWidth && size?.height === nextHeight) {
      return false;
    }

    const now = Date.now();
    const editKey = `${nodeId}.style.size`;
    const startsNewHistoryStep =
      lastPropertyEdit.key !== editKey || now - lastPropertyEdit.at > 900;
    const before = startsNewHistoryStep ? clone(page.value) : null;

    node.style = {
      ...(node.style ?? {}),
      size: {
        ...(node.style?.size ?? {}),
        width: nextWidth,
        height: nextHeight,
      },
    };
    future.value = [];
    if (before) {
      pushHistory(label, before);
      recordSnapshot(label);
    }
    lastPropertyEdit = { key: editKey, at: now };
    return true;
  }

  function detachPreset(presetId: string): boolean {
    return commit("移除预设引用", (root) => {
      let changed = false;
      for (const node of flattenNodes(root)) {
        if (node.presetId === presetId) {
          delete node.presetId;
          delete node.presetVersion;
          changed = true;
        }
      }
      return changed;
    });
  }

  function canDropAt(targetId: string, position: DropPosition): boolean {
    const payload = dragging.value;
    if (!payload) {
      return false;
    }
    if (payload.type === "catalog") {
      return (
        payload.componentId !== "layout.page" &&
        canInsertNode(
          page.value.root,
          targetId,
          position,
          supportsChildren,
        )
      );
    }
    if (payload.type === "preset") {
      const preset = getPresetById(payload.presetId);
      return (
        Boolean(preset) &&
        canInsertNode(
          page.value.root,
          targetId,
          position,
          supportsChildren,
        )
      );
    }
    return canMoveNode(
      page.value.root,
      payload.nodeId,
      targetId,
      position,
      supportsChildren,
    );
  }

  function dropPositionFor(
    event: DragEvent,
    targetId: string,
  ): DropPosition {
    const target = findNode(page.value.root, targetId);
    if (!target || target.id === page.value.root.id) {
      return "inside";
    }
    if (!supportsChildren(target)) {
      const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
      return event.clientY < rect.top + rect.height / 2 ? "before" : "after";
    }

    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const ratio = (event.clientY - rect.top) / Math.max(rect.height, 1);
    if (ratio < 0.22) {
      return "before";
    }
    if (ratio > 0.78) {
      return "after";
    }
    return "inside";
  }

  function beginCatalogDrag(componentId: string, event: DragEvent): void {
    if (componentId === "layout.page") {
      event.preventDefault();
      return;
    }
    dragging.value = { type: "catalog", componentId };
    event.dataTransfer?.setData(
      "application/x-pageforge-component",
      componentId,
    );
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "copy";
    }
  }

  function beginNodeDrag(nodeId: string, event: DragEvent): void {
    dragging.value = { type: "node", nodeId };
    event.dataTransfer?.setData("application/x-pageforge-node", nodeId);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "move";
    }
  }

  function beginPresetDrag(presetId: string, event: DragEvent): void {
    dragging.value = { type: "preset", presetId };
    event.dataTransfer?.setData(
      "application/x-pageforge-preset",
      presetId,
    );
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "copy";
    }
  }

  function clearDrag(): void {
    dragging.value = null;
    dropTarget.value = null;
  }

  function dropAt(
    targetId: string,
    position: DropPosition,
  ): boolean {
    const payload = dragging.value;
    if (!payload) {
      return false;
    }

    const changed =
      payload.type === "catalog"
        ? addComponent(payload.componentId, targetId, position)
        : payload.type === "preset"
          ? addPreset(payload.presetId, targetId, position)
        : moveExistingNode(payload.nodeId, targetId, position);
    clearDrag();
    return changed;
  }

  function restoreSnapshot(snapshotId: string): void {
    const snapshot = snapshots.value.find((item) => item.id === snapshotId);
    if (!snapshot) {
      return;
    }
    const before = clone(page.value);
    page.value = clone(snapshot.page);
    pushHistory(`恢复：${snapshot.label}`, before);
    recordSnapshot("恢复历史版本");
    selectedId.value = page.value.root.children[0]?.id ?? page.value.root.id;
  }

  function selectNode(nodeId: string): void {
    if (findNode(page.value.root, nodeId)) {
      selectedId.value = nodeId;
    }
  }

  function applyExternalPage(
    nextPage: PageDocument,
    label: string,
    preferredNodeId?: string,
  ): void {
    const before = clone(page.value);
    page.value = clone(nextPage);
    pruneDanglingBehaviors(page.value);
    pushHistory(label, before);
    recordSnapshot(label);
    selectedId.value =
      (preferredNodeId && findNode(page.value.root, preferredNodeId)?.id) ??
      page.value.root.children[0]?.id ??
      page.value.root.id;
    lastPropertyEdit = { key: "", at: 0 };
  }

  function repairPageBehaviors(): number {
    return pruneDanglingBehaviors(page.value);
  }

  watch(page, persistPage, { deep: true });

  window.addEventListener("beforeunload", flushPage);
  onBeforeUnmount(() => {
    window.removeEventListener("beforeunload", flushPage);
    flushPage();
  });

  return {
    page,
    selectedId,
    selectedNode: computed(
      () => findNode(page.value.root, selectedId.value) ?? page.value.root,
    ),
    allNodes: computed(() => flattenNodes(page.value.root)),
    snapshots,
    autosaveLabel,
    canUndo,
    canRedo,
    dragging,
    dropTarget,
    addComponent,
    addPreset,
    moveExistingNode,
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
  };
}

