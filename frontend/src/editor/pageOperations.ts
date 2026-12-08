import type { ComponentNode } from "@/types/page";

export type DropPosition = "before" | "inside" | "after";

export interface NodeLocation {
  node: ComponentNode;
  parent: ComponentNode | null;
  index: number;
}

export function flattenNodes(node: ComponentNode): ComponentNode[] {
  return [node, ...node.children.flatMap(flattenNodes)];
}

export function findNodeLocation(
  root: ComponentNode,
  targetId: string,
  parent: ComponentNode | null = null,
): NodeLocation | null {
  if (root.id === targetId) {
    return {
      node: root,
      parent,
      index: parent?.children.indexOf(root) ?? 0,
    };
  }

  for (const child of root.children) {
    const result = findNodeLocation(child, targetId, root);
    if (result) {
      return result;
    }
  }

  return null;
}

export function findNode(
  root: ComponentNode,
  targetId: string,
): ComponentNode | null {
  return findNodeLocation(root, targetId)?.node ?? null;
}

export function containsNode(node: ComponentNode, targetId: string): boolean {
  return node.id === targetId || node.children.some((child) => containsNode(child, targetId));
}

export function canInsertNode(
  root: ComponentNode,
  targetId: string,
  position: DropPosition,
  acceptsChildren: (node: ComponentNode) => boolean,
): boolean {
  const target = findNodeLocation(root, targetId);
  if (!target) {
    return false;
  }
  if (position === "inside") {
    return acceptsChildren(target.node);
  }
  return target.parent !== null;
}

export function insertNode(
  root: ComponentNode,
  targetId: string,
  position: DropPosition,
  node: ComponentNode,
  acceptsChildren: (target: ComponentNode) => boolean,
): boolean {
  const target = findNodeLocation(root, targetId);
  if (!target || !canInsertNode(root, targetId, position, acceptsChildren)) {
    return false;
  }

  if (position === "inside") {
    target.node.children.push(node);
    return true;
  }

  const index =
    position === "before" ? target.index : target.index + 1;
  target.parent?.children.splice(index, 0, node);
  return target.parent !== null;
}

export function canMoveNode(
  root: ComponentNode,
  nodeId: string,
  targetId: string,
  position: DropPosition,
  acceptsChildren: (node: ComponentNode) => boolean,
): boolean {
  if (nodeId === root.id || nodeId === targetId) {
    return false;
  }

  const source = findNodeLocation(root, nodeId);
  if (!source?.parent || !findNode(root, targetId)) {
    return false;
  }
  if (containsNode(source.node, targetId)) {
    return false;
  }

  return canInsertNode(root, targetId, position, acceptsChildren);
}

export function moveNode(
  root: ComponentNode,
  nodeId: string,
  targetId: string,
  position: DropPosition,
  acceptsChildren: (node: ComponentNode) => boolean,
): boolean {
  if (!canMoveNode(root, nodeId, targetId, position, acceptsChildren)) {
    return false;
  }

  const source = findNodeLocation(root, nodeId);
  const target = findNodeLocation(root, targetId);
  if (!source?.parent || !target) {
    return false;
  }

  const sameParent = source.parent === target.parent;
  const sourceNode = source.node;
  source.parent.children.splice(source.index, 1);

  if (position === "inside") {
    target.node.children.push(sourceNode);
    return true;
  }

  let insertIndex = target.index;
  if (sameParent && source.index < target.index) {
    insertIndex -= 1;
  }
  if (position === "after") {
    insertIndex += 1;
  }
  target.parent?.children.splice(insertIndex, 0, sourceNode);
  return true;
}

export function removeNode(root: ComponentNode, nodeId: string): boolean {
  if (nodeId === root.id) {
    return false;
  }

  const location = findNodeLocation(root, nodeId);
  if (!location?.parent) {
    return false;
  }

  location.parent.children.splice(location.index, 1);
  return true;
}

export function moveSibling(
  root: ComponentNode,
  nodeId: string,
  direction: -1 | 1,
): boolean {
  const location = findNodeLocation(root, nodeId);
  if (!location?.parent) {
    return false;
  }

  const nextIndex = location.index + direction;
  if (nextIndex < 0 || nextIndex >= location.parent.children.length) {
    return false;
  }

  const [node] = location.parent.children.splice(location.index, 1);
  location.parent.children.splice(nextIndex, 0, node);
  return true;
}

export function setNodeProp(
  root: ComponentNode,
  nodeId: string,
  propName: string,
  value: unknown,
): boolean {
  const node = findNode(root, nodeId);
  if (!node || JSON.stringify(node.props[propName]) === JSON.stringify(value)) {
    return false;
  }

  node.props[propName] = value;
  return true;
}

export function cloneNodeWithNewIds(
  node: ComponentNode,
  makeId: (componentName: string) => string,
): ComponentNode {
  const source = JSON.parse(JSON.stringify(node)) as ComponentNode;
  return {
    ...source,
    id: makeId(node.componentId),
    children: node.children.map((child) => cloneNodeWithNewIds(child, makeId)),
  };
}

export function duplicateNode(
  root: ComponentNode,
  nodeId: string,
  makeId: (componentName: string) => string,
): string | null {
  if (nodeId === root.id) {
    return null;
  }

  const location = findNodeLocation(root, nodeId);
  if (!location?.parent) {
    return null;
  }

  const duplicate = cloneNodeWithNewIds(location.node, makeId);
  location.parent.children.splice(location.index + 1, 0, duplicate);
  return duplicate.id;
}

