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

export interface ComponentNode {
  id: string;
  component: string;
  props: Record<string, unknown>;
  style?: Record<string, string | number>;
  when?: ConditionSpec;
  repeat?: RepeatSpec;
  transition?: "fade" | "slide" | "scale";
  children: ComponentNode[];
}

export type ActionType =
  | "setState"
  | "request"
  | "navigate"
  | "showToast"
  | "openModal"
  | "sequence";

export interface ActionSpec {
  type: ActionType;
  params: Record<string, unknown>;
}

export interface BehaviorSpec {
  bindings?: Record<string, string>;
  events: Record<string, ActionSpec[]>;
}

export interface PageDocument {
  schemaVersion: number;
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
  name: string;
  title: string;
  description: string;
  category: string;
  acceptsChildren: boolean;
  events: string[];
  props: ComponentProp[];
}

