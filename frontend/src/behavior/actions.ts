import actionsJson from "@contracts/actions.json";

import type {
  ActionSpec,
  ActionType,
  ApiOperationSpec,
  ScriptModuleRuntime,
} from "@/types/page";

export interface ActionDefinition {
  type: ActionType;
  title: string;
  description: string;
  defaultParams: Record<string, unknown>;
}

export interface ActionOption {
  value: string;
  label: string;
}

interface ActionContract {
  schemaVersion: number;
  expressionSyntax: string;
  actions: ActionDefinition[];
  stateModes: ActionOption[];
  conditionOperators: ActionOption[];
}

const contract = actionsJson as ActionContract;

export const actionDefinitions = contract.actions;
export const actionDefinitionByType = new Map(
  actionDefinitions.map((definition) => [definition.type, definition]),
);
export const stateModeOptions = contract.stateModes;
export const conditionOperatorOptions = contract.conditionOperators;
export const expressionSyntaxHint = contract.expressionSyntax;

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export interface ActionDefaultContext {
  scripts?: ScriptModuleRuntime[];
  apiOperations?: ApiOperationSpec[];
}

export function createDefaultAction(
  type: ActionType,
  context: ActionDefaultContext = {},
): ActionSpec {
  const definition = actionDefinitionByType.get(type);
  const params = clone(definition?.defaultParams ?? {});
  if (type === "request" && context.apiOperations?.length) {
    const operation = context.apiOperations[context.apiOperations.length - 1];
    params.operationId = operation.id;
    params.operationVersion = operation.version;
  }
  if (type === "runScript" && context.scripts?.length) {
    const script = context.scripts[context.scripts.length - 1];
    params.scriptId = script.id;
    params.scriptVersion = script.version;
  }
  return { type, params };
}

export function actionTypeLabel(type: ActionType): string {
  return actionDefinitionByType.get(type)?.title ?? type;
}

export function cloneActions(actions: ActionSpec[]): ActionSpec[] {
  return clone(actions);
}

export function actionModuleReference(
  action: ActionSpec,
  context: ActionDefaultContext,
): string {
  if (action.type === "request" && action.params.operationId) {
    return `${String(action.params.operationId)}@${String(
      action.params.operationVersion ?? "",
    )}`;
  }
  if (action.type === "runScript" && action.params.scriptId) {
    return `${String(action.params.scriptId)}@${String(
      action.params.scriptVersion ?? "",
    )}`;
  }
  if (action.type === "setState" && action.params.path) {
    return `$state.${String(action.params.path)}`;
  }
  if (action.type === "condition") {
    return String(
      (action.params.condition as { left?: unknown } | undefined)?.left ??
        "未配置条件",
    );
  }
  if (action.type === "sequence") {
    const nested = Array.isArray(action.params.actions)
      ? action.params.actions
      : [];
    return `${nested.length} 个顺序动作`;
  }
  if (action.type === "navigate") {
    return String(action.params.to ?? action.params.path ?? "");
  }
  if (action.type === "showToast") {
    return String(action.params.message ?? "");
  }
  if (action.type === "openModal") {
    return String(action.params.title ?? "");
  }
  return context.scripts?.[0]?.title ?? "";
}

export function computeStateUpdate(
  current: unknown,
  incoming: unknown,
  mode: string,
): unknown {
  if (mode === "toggle") {
    return !current;
  }
  if (mode === "increment") {
    return Number(current ?? 0) + Number(incoming ?? 0);
  }
  if (mode === "append") {
    return Array.isArray(current)
      ? [...current, incoming]
      : [incoming];
  }
  return incoming;
}

export function countActions(actions: ActionSpec[]): number {
  return actions.reduce((total, action) => {
    let nestedCount = 0;
    if (action.type === "sequence") {
      const nested = Array.isArray(action.params.actions)
        ? (action.params.actions as ActionSpec[])
        : [];
      nestedCount = countActions(nested);
    } else if (action.type === "condition") {
      const thenActions = Array.isArray(action.params.then)
        ? (action.params.then as ActionSpec[])
        : [];
      const elseActions = Array.isArray(action.params.else)
        ? (action.params.else as ActionSpec[])
        : [];
      nestedCount =
        countActions(thenActions) + countActions(elseActions);
    }
    return total + 1 + nestedCount;
  }, 0);
}
