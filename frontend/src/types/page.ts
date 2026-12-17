export interface ConditionSpec {
  operator: string;
  left: string;
  right?: unknown;
}

export interface RepeatSpec {
  source: string;
  itemName: string;
  indexName: string;
}

export interface BackgroundStyle {
  color?: string;
}

export type BorderLineStyle =
  | "solid"
  | "dashed"
  | "dotted"
  | "double"
  | "none";

export interface BorderStyle {
  width?: string;
  style?: BorderLineStyle;
  color?: string;
  radius?: string;
  top?: string;
  right?: string;
  bottom?: string;
  left?: string;
}

export type ShadowPreset = "none" | "xs" | "sm" | "md" | "lg" | "xl";

export interface ShadowStyle {
  preset?: ShadowPreset;
  x?: string;
  y?: string;
  blur?: string;
  spread?: string;
  color?: string;
  inset?: boolean;
}

export interface SpacingEdges {
  top?: string;
  right?: string;
  bottom?: string;
  left?: string;
}

export interface SpacingStyle {
  margin?: SpacingEdges;
  padding?: SpacingEdges;
  gap?: string;
}

export interface TypographyStyle {
  color?: string;
  fontFamily?: string;
  fontSize?: string;
  fontWeight?: string | number;
  lineHeight?: string;
  letterSpacing?: string;
  align?: "left" | "center" | "right" | "justify";
}

export interface SizeStyle {
  width?: string;
  minWidth?: string;
  maxWidth?: string;
  height?: string;
  minHeight?: string;
  maxHeight?: string;
  aspectRatio?: string;
}

export interface LayoutStyle {
  display?: "block" | "flex" | "grid" | "inline" | "inline-flex";
  direction?: "row" | "column";
  align?: "start" | "center" | "end" | "stretch";
  justify?: "start" | "center" | "end" | "between" | "around" | "evenly";
  flex?: string;
  grow?: number;
  shrink?: number;
  basis?: string;
  wrap?: "nowrap" | "wrap" | "wrap-reverse";
  gridColumns?: string;
  position?: "static" | "relative" | "absolute" | "sticky";
  top?: string;
  right?: string;
  bottom?: string;
  left?: string;
  zIndex?: number;
  overflow?: "visible" | "hidden" | "auto" | "scroll";
}

export type AnimationPreset = "none" | "fade" | "slide" | "scale";

export interface AnimationStyle {
  preset?: AnimationPreset;
  durationMs?: number;
  delayMs?: number;
  easing?: "linear" | "ease" | "ease-in" | "ease-out" | "ease-in-out";
  iterationCount?: number | "infinite";
}

export interface StructuredStyle {
  background?: BackgroundStyle;
  border?: BorderStyle;
  shadow?: ShadowStyle;
  spacing?: SpacingStyle;
  typography?: TypographyStyle;
  size?: SizeStyle;
  layout?: LayoutStyle;
  opacity?: number;
  animation?: AnimationStyle;
}

export interface DeferredCodeSpec {
  language: "css" | "vue" | "javascript";
  source: "";
  enabled: false;
}

export interface ComponentNode {
  id: string;
  componentId: string;
  componentVersion: string;
  presetId?: string;
  presetVersion?: string;
  displayName?: string;
  props: Record<string, unknown>;
  style?: StructuredStyle;
  extensions?: DeferredCodeSpec[];
  when?: ConditionSpec;
  repeat?: RepeatSpec;
  children: ComponentNode[];
}

export type ActionType =
  | "setState"
  | "request"
  | "runScript"
  | "navigate"
  | "showToast"
  | "openModal"
  | "sequence"
  | "condition";

export interface ActionSpec {
  type: ActionType;
  params: Record<string, unknown>;
}

export interface ApiOperationSpec {
  id: string;
  version: string;
  title: string;
  description: string;
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  path: string;
  authMode: "none" | "cookie" | "bearer";
  headers: Record<string, string>;
  timeoutMs: number;
  responseMode: "json" | "text";
}

export interface ScriptModuleRuntime {
  id: string;
  version: string;
  title: string;
  compiledSource: string;
}

export interface BehaviorSpec {
  bindings?: Record<string, string>;
  events: Record<string, ActionSpec[]>;
}

export interface PageDocument {
  schemaVersion: 2;
  id: string;
  name: string;
  target: "vue3";
  state: Record<string, unknown>;
  root: ComponentNode;
  behaviors: BehaviorSpec;
}

export interface ComponentProp {
  name: string;
  label: string;
  type:
    | "string"
    | "textarea"
    | "number"
    | "boolean"
    | "color"
    | "select"
    | "json";
  default: unknown;
  options?: string[];
}

export interface ComponentManifest {
  id: string;
  version: string;
  name: string;
  title: string;
  description: string;
  category: string;
  acceptsChildren: boolean;
  events: string[];
  props: ComponentProp[];
}

export interface ComponentPreset {
  id: string;
  version: string;
  componentId: string;
  componentVersion: string;
  title: string;
  description: string;
  tags: string[];
  useCases: string[];
  props: Record<string, unknown>;
  style?: StructuredStyle;
}

export interface ComponentDocument {
  schemaVersion: 2;
  components: ComponentManifest[];
  presets: ComponentPreset[];
}

export interface DesignTokenAsset {
  id: string;
  label: string;
  category: string;
  value: string;
  version: number;
}

