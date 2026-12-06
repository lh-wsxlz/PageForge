import { computed, onBeforeUnmount, ref, watch } from "vue";

import { componentByName } from "@/registry/components";
import type {
  ComponentManifest,
  ComponentNode,
  PageDocument,
} from "@/types/page";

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
  removeNode,
  setNodeProp,
  type DropPosition,
} from "./pageOperations";

const PAGE_STORAGE_KEY = "pageforge.page.v2";
const SNAPSHOT_STORAGE_KEY = "pageforge.snapshots.v2";
const HISTORY_LIMIT = 50;
const SNAPSHOT_LIMIT = 12;

export type AutosaveStatus = "pending" | "saved";
export type DragPayload =
  | { type: "catalog"; component: string }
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

function defaultProps(manifest: ComponentManifest): Record<string, unknown> {
  return Object.fromEntries(
    manifest.props.map((prop) => [prop.name, clone(prop.default)]),
  );
}

function loadPage(source: PageDocument): PageDocument {
  try {
    const stored = localStorage.getItem(PAGE_STORAGE_KEY);
    if (stored) {
      const candidate = JSON.parse(stored) as PageDocument;
      if (candidate.schemaVersion === 1 && candidate.root?.id) {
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
    return Array.isArray(candidate) ? candidate.slice(0, SNAPSHOT_LIMIT) : [];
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

  const canUndo = computed(() => past.value.length > 0);
  const canRedo = computed(() => future.value.length > 0);
  const autosaveLabel = computed(() =>
    autosaveStatus.value === "pending" ? "正在自动保存" : "已自动保存",
  );

  function supportsChildren(node: ComponentNode): boolean {
    return componentByName.get(node.component)?.acceptsChildren ?? false;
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
  }

  function redo(): void {
    const entry = future.value.pop();
    if (!entry) {
      return;
    }
    past.value.push({ label: entry.label, page: clone(page.value) });
    page.value = clone(entry.page);
    lastPropertyEdit = { key: "", at: 0 };
  }

  function addComponent(
    componentName: string,
    targetId: string,
    position: DropPosition,
  ): boolean {
    const manifest = componentByName.get(componentName);
    if (!manifest || manifest.name === "Page") {
      return false;
    }

    const node: ComponentNode = {
      id: makeId(manifest.name),
      component: manifest.name,
      props: defaultProps(manifest),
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
    const changed = commit("删除组件", (root) => removeNode(root, nodeId));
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

  function canDropAt(targetId: string, position: DropPosition): boolean {
    const payload = dragging.value;
    if (!payload) {
      return false;
    }
    if (payload.type === "catalog") {
      return (
        payload.component !== "Page" &&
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

  function beginCatalogDrag(componentName: string, event: DragEvent): void {
    if (componentName === "Page") {
      event.preventDefault();
      return;
    }
    dragging.value = { type: "catalog", component: componentName };
    event.dataTransfer?.setData(
      "application/x-pageforge-component",
      componentName,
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
        ? addComponent(payload.component, targetId, position)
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
    moveExistingNode,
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
  };
}

