import componentJson from "@contracts/components.json";
import { computed, ref } from "vue";

import { mergeStructuredStyles } from "@/styles/pageStyle";
import type { CustomComponentManifest } from "@/types/component";
import type {
  ComponentDocument,
  ComponentManifest,
  ComponentNode,
  ComponentPreset,
  StructuredStyle,
} from "@/types/page";

const componentDocument = componentJson as ComponentDocument;

export const componentManifests = componentDocument.components;
export const builtinComponentPresets = componentDocument.presets;

export const componentById = new Map(
  componentManifests.map((component) => [component.id, component]),
);
export const componentByName = new Map(
  componentManifests.map((component) => [component.name, component]),
);
export const componentCatalogRevision = ref(0);
const CUSTOM_PRESETS_KEY = "pageforge.component-presets.v1";
const HIDDEN_PRESETS_KEY = "pageforge.hidden-component-presets.v1";

function loadStoredArray<T>(key: string): T[] {
  if (typeof localStorage === "undefined") {
    return [];
  }
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? (value as T[]) : [];
  } catch {
    return [];
  }
}

export const customComponentPresets = ref<ComponentPreset[]>(
  loadStoredArray<ComponentPreset>(CUSTOM_PRESETS_KEY),
);
export const hiddenBuiltinPresetIds = ref<string[]>(
  loadStoredArray<string>(HIDDEN_PRESETS_KEY),
);

export const allComponentPresets = computed(() => {
  const overrides = new Map(
    customComponentPresets.value.map((preset) => [preset.id, preset]),
  );
  return [
    ...builtinComponentPresets
      .map((preset) => overrides.get(preset.id) ?? preset),
    ...customComponentPresets.value.filter(
      (preset) =>
        !builtinComponentPresets.some((item) => item.id === preset.id),
    ),
  ];
});

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function getComponentDefinition(
  node: Pick<ComponentNode, "componentId">,
): ComponentManifest | undefined {
  return componentById.get(node.componentId);
}

export function getComponentPreset(
  node: Pick<ComponentNode, "presetId">,
): ComponentPreset | undefined {
  return node.presetId ? getPresetById(node.presetId) : undefined;
}

export function getPresetById(
  presetId: string,
): ComponentPreset | undefined {
  const custom = customComponentPresets.value.find(
    (preset) => preset.id === presetId,
  );
  if (custom) {
    return custom;
  }
  return builtinComponentPresets.find((preset) => preset.id === presetId);
}

export function isBuiltinPreset(presetId: string): boolean {
  return builtinComponentPresets.some(
    (preset) => preset.id === presetId,
  );
}

export function isBuiltinPresetModified(presetId: string): boolean {
  return (
    isBuiltinPreset(presetId) &&
    customComponentPresets.value.some(
      (preset) => preset.id === presetId,
    )
  );
}

export function getDefaultProps(
  component: ComponentManifest,
): Record<string, unknown> {
  return Object.fromEntries(
    component.props.map((prop) => [prop.name, clone(prop.default)]),
  );
}

export function hasStoredPresetAssets(): boolean {
  return (
    typeof localStorage !== "undefined" &&
    (localStorage.getItem(CUSTOM_PRESETS_KEY) !== null ||
      localStorage.getItem(HIDDEN_PRESETS_KEY) !== null)
  );
}

export function hydrateComponentPresetAssets(
  presets: ComponentPreset[],
  _hiddenIds: string[],
): void {
  customComponentPresets.value = clone(presets);
  // Built-in presets are stable defaults and can never be hidden or deleted.
  hiddenBuiltinPresetIds.value = [];
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(
      CUSTOM_PRESETS_KEY,
      JSON.stringify(customComponentPresets.value),
    );
    localStorage.setItem(
      HIDDEN_PRESETS_KEY,
      JSON.stringify(hiddenBuiltinPresetIds.value),
    );
  }
}

export function resolveComponentProps(
  node: ComponentNode,
): Record<string, unknown> {
  const component = getComponentDefinition(node);
  const preset = getComponentPreset(node);
  return {
    ...(component ? getDefaultProps(component) : {}),
    ...(preset?.props ?? {}),
    ...node.props,
  };
}

export function resolveComponentStyle(
  node: ComponentNode,
): StructuredStyle {
  return mergeStructuredStyles(
    getComponentPreset(node)?.style,
    node.style,
  );
}

export function getNodeTypeLabel(node: ComponentNode): string {
  const component = getComponentDefinition(node);
  return node.displayName || component?.title || node.componentId;
}

export function getNodeShortName(node: ComponentNode): string {
  return (
    getComponentDefinition(node)?.name ??
    node.componentId.split(".").at(-1) ??
    "node"
  );
}

export function upsertComponentPreset(preset: ComponentPreset): void {
  customComponentPresets.value = [
    preset,
    ...customComponentPresets.value.filter(
      (item) => item.id !== preset.id,
    ),
  ];
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(
      CUSTOM_PRESETS_KEY,
      JSON.stringify(customComponentPresets.value),
    );
  }
}

export function removeComponentPreset(presetId: string): boolean {
  if (isBuiltinPreset(presetId)) {
    return false;
  }
  customComponentPresets.value = customComponentPresets.value.filter(
    (preset) => preset.id !== presetId,
  );
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(
      CUSTOM_PRESETS_KEY,
      JSON.stringify(customComponentPresets.value),
    );
  }
  return true;
}

export function resetBuiltinPreset(presetId: string): boolean {
  if (!isBuiltinPreset(presetId)) {
    return false;
  }
  customComponentPresets.value = customComponentPresets.value.filter(
    (preset) => preset.id !== presetId,
  );
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(
      CUSTOM_PRESETS_KEY,
      JSON.stringify(customComponentPresets.value),
    );
  }
  return true;
}

export function registerCustomComponentManifest(
  manifest: ComponentManifest | CustomComponentManifest,
): void {
  const normalized: ComponentManifest = {
    id: manifest.id,
    version: manifest.version,
    name: manifest.name,
    title: manifest.title,
    description: manifest.description,
    category: manifest.category,
    acceptsChildren: manifest.acceptsChildren,
    events: [...manifest.events],
    props: manifest.props.map((prop) => ({
      ...prop,
      default: prop.default ?? null,
    })),
  };
  const index = componentManifests.findIndex(
    (item) => item.id === normalized.id,
  );
  if (index >= 0) {
    componentManifests.splice(index, 1, normalized);
  } else {
    componentManifests.push(normalized);
  }
  componentById.set(normalized.id, normalized);
  componentByName.set(normalized.name, normalized);
  componentCatalogRevision.value += 1;
}

export function removeCustomComponentManifest(componentId: string): void {
  const index = componentManifests.findIndex(
    (item) => item.id === componentId,
  );
  if (index >= 0) {
    componentManifests.splice(index, 1);
  }
  const component = componentById.get(componentId);
  componentById.delete(componentId);
  if (component) {
    componentByName.delete(component.name);
  }
  componentCatalogRevision.value += 1;
}

