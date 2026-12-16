import { componentByName } from "@/registry/components";
import type {
  AnimationPreset,
  ComponentNode,
  LayoutStyle,
  PageDocument,
  SpacingEdges,
  StructuredStyle,
} from "@/types/page";
import { pruneDanglingBehaviors } from "./pageOperations";

interface LegacyNode {
  id: string;
  component: string;
  props?: Record<string, unknown>;
  style?: Record<string, string | number>;
  when?: ComponentNode["when"];
  repeat?: ComponentNode["repeat"];
  transition?: AnimationPreset;
  children?: LegacyNode[];
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function splitBoxValue(value: unknown): SpacingEdges {
  if (value === undefined || value === null || value === "") {
    return {};
  }
  const parts = String(value).trim().split(/\s+/);
  if (parts.length === 1) {
    return {
      top: parts[0],
      right: parts[0],
      bottom: parts[0],
      left: parts[0],
    };
  }
  if (parts.length === 2) {
    return {
      top: parts[0],
      right: parts[1],
      bottom: parts[0],
      left: parts[1],
    };
  }
  if (parts.length === 3) {
    return {
      top: parts[0],
      right: parts[1],
      bottom: parts[2],
      left: parts[1],
    };
  }
  return {
    top: parts[0],
    right: parts[1],
    bottom: parts[2],
    left: parts[3],
  };
}

function legacyJustify(value: unknown): LayoutStyle["justify"] {
  const map: Record<string, NonNullable<LayoutStyle["justify"]>> = {
    "flex-start": "start",
    start: "start",
    center: "center",
    "flex-end": "end",
    end: "end",
    "space-between": "between",
    "space-around": "around",
    "space-evenly": "evenly",
  };
  return map[String(value)];
}

function legacyAlign(value: unknown): LayoutStyle["align"] {
  const map: Record<string, NonNullable<LayoutStyle["align"]>> = {
    "flex-start": "start",
    start: "start",
    center: "center",
    "flex-end": "end",
    end: "end",
    stretch: "stretch",
  };
  return map[String(value)];
}

function migrateLegacyStyle(
  source: Record<string, string | number> | undefined,
  transition: AnimationPreset | undefined,
): StructuredStyle {
  const legacy = source ?? {};
  const style: StructuredStyle = {};
  const padding = splitBoxValue(legacy.padding);
  const margin = splitBoxValue(legacy.margin);

  if (legacy.background) {
    style.background = { color: String(legacy.background) };
  }
  if (legacy.color || legacy.letterSpacing) {
    style.typography = {
      color: legacy.color ? String(legacy.color) : undefined,
      letterSpacing: legacy.letterSpacing
        ? String(legacy.letterSpacing)
        : undefined,
    };
  }
  if (
    Object.keys(padding).length ||
    Object.keys(margin).length ||
    legacy.gap
  ) {
    style.spacing = {
      padding: Object.keys(padding).length ? padding : undefined,
      margin: Object.keys(margin).length ? margin : undefined,
      gap: legacy.gap ? String(legacy.gap) : undefined,
    };
  }
  if (
    legacy.minWidth ||
    legacy.maxWidth ||
    legacy.height ||
    legacy.minHeight ||
    legacy.maxHeight
  ) {
    style.size = {
      minWidth: legacy.minWidth ? String(legacy.minWidth) : undefined,
      maxWidth: legacy.maxWidth ? String(legacy.maxWidth) : undefined,
      height: legacy.height ? String(legacy.height) : undefined,
      minHeight: legacy.minHeight ? String(legacy.minHeight) : undefined,
      maxHeight: legacy.maxHeight ? String(legacy.maxHeight) : undefined,
    };
  }

  const layout: LayoutStyle = {
    flex: legacy.flex ? String(legacy.flex) : undefined,
    justify: legacyJustify(legacy.justifyContent),
    align: legacyAlign(legacy.alignItems),
  };
  if (Object.values(layout).some((value) => value !== undefined)) {
    style.layout = layout;
  }

  if (
    legacy.border ||
    legacy.borderTop ||
    legacy.borderRight ||
    legacy.borderBottom ||
    legacy.borderLeft ||
    legacy.borderRadius
  ) {
    style.border = {
      top: legacy.borderTop ? String(legacy.borderTop) : undefined,
      right: legacy.borderRight ? String(legacy.borderRight) : undefined,
      bottom: legacy.borderBottom ? String(legacy.borderBottom) : undefined,
      left: legacy.borderLeft ? String(legacy.borderLeft) : undefined,
      radius: legacy.borderRadius ? String(legacy.borderRadius) : undefined,
    };
  }

  if (transition) {
    style.animation = { preset: transition };
  }
  return style;
}

function migrateLegacyNode(node: LegacyNode): ComponentNode {
  const component = componentByName.get(node.component);
  if (!component) {
    throw new Error(`Unknown legacy component '${node.component}'.`);
  }

  return {
    id: node.id,
    componentId: component.id,
    componentVersion: component.version,
    props: clone(node.props ?? {}),
    style: migrateLegacyStyle(node.style, node.transition),
    when: node.when ? clone(node.when) : undefined,
    repeat: node.repeat ? clone(node.repeat) : undefined,
    children: (node.children ?? []).map(migrateLegacyNode),
  };
}

export function migratePageDocument(raw: unknown): PageDocument {
  if (!raw || typeof raw !== "object") {
    throw new Error("Page data must be an object.");
  }

  const candidate = raw as {
    schemaVersion?: number;
    id?: string;
    name?: string;
    state?: Record<string, unknown>;
    behaviors?: PageDocument["behaviors"];
    root?: LegacyNode | ComponentNode;
  };
  if (
    candidate.schemaVersion === 2 &&
    candidate.root &&
    "componentId" in candidate.root
  ) {
    const page = clone(candidate as unknown as PageDocument);
    pruneDanglingBehaviors(page);
    return page;
  }
  if (
    candidate.schemaVersion !== 1 ||
    !candidate.root ||
    !("component" in candidate.root)
  ) {
    throw new Error("Unsupported page schema version.");
  }

  const page: PageDocument = {
    schemaVersion: 2,
    id: String(candidate.id ?? "page_migrated"),
    name: String(candidate.name ?? "迁移页面"),
    target: "vue3",
    state: clone(candidate.state ?? {}),
    root: migrateLegacyNode(candidate.root as LegacyNode),
    behaviors: clone(
      candidate.behaviors ?? { bindings: {}, events: {} },
    ),
  };
  pruneDanglingBehaviors(page);
  return page;
}
