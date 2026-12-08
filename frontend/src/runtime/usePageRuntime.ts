import { onBeforeUnmount, reactive, ref, watch, type Ref } from "vue";

import {
  evaluateExpression,
  filterMockRows,
  matchesCondition,
  setValueAtPath,
} from "@/runtime/expression";
import { resolveComponentProps } from "@/registry/components";
import type {
  ActionSpec,
  ComponentNode,
  PageDocument,
} from "@/types/page";

export type RuntimeScope = Record<string, unknown>;
export type LogLevel = "info" | "success" | "error";

export interface RuntimeLogEntry {
  id: string;
  time: string;
  action: string;
  message: string;
  level: LogLevel;
}

export interface RuntimeToast {
  message: string;
  tone: "info" | "success";
}

export interface RuntimeModal {
  title: string;
  message: string;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

export function usePageRuntime(page: Ref<PageDocument>) {
  const state = reactive<Record<string, unknown>>(clone(page.value.state));
  const logs = ref<RuntimeLogEntry[]>([]);
  const toast = ref<RuntimeToast | null>(null);
  const modal = ref<RuntimeModal | null>(null);

  let toastTimer: number | undefined;

  function addLog(
    action: string,
    message: string,
    level: LogLevel = "info",
  ): void {
    logs.value = [
      {
        id: `log_${Date.now()}_${Math.random().toString(16).slice(2, 7)}`,
        time: new Date().toISOString(),
        action,
        message,
        level,
      },
      ...logs.value,
    ].slice(0, 80);
  }

  function evaluate(expression: unknown, scope: RuntimeScope = {}): unknown {
    return evaluateExpression(expression, { ...scope, state });
  }

  function resolveNodeProps(
    node: ComponentNode,
    scope: RuntimeScope = {},
  ): Record<string, unknown> {
    const resolved = resolveComponentProps(node);
    const bindings = page.value.behaviors.bindings ?? {};
    for (const [key, expression] of Object.entries(bindings)) {
      const [nodeId, ...propParts] = key.split(".");
      if (nodeId !== node.id || !propParts.length) {
        continue;
      }
      resolved[propParts.join(".")] = evaluate(expression, scope);
    }
    return resolved;
  }

  function isVisible(
    node: ComponentNode,
    scope: RuntimeScope = {},
  ): boolean {
    return node.when
      ? matchesCondition(node.when, { ...scope, state })
      : true;
  }

  function repeatScopes(
    node: ComponentNode,
    scope: RuntimeScope = {},
  ): RuntimeScope[] {
    if (!node.repeat) {
      return [scope];
    }

    const source = evaluate(node.repeat.source, scope);
    if (!Array.isArray(source)) {
      addLog(
        "repeat",
        `节点 ${node.id} 的循环数据不是数组，已跳过渲染。`,
        "error",
      );
      return [];
    }

    return source.map((item, index) => ({
      ...scope,
      [node.repeat!.itemName]: item,
      [node.repeat!.indexName]: index,
    }));
  }

  function showToast(
    message: string,
    tone: RuntimeToast["tone"] = "info",
  ): void {
    if (toastTimer !== undefined) {
      window.clearTimeout(toastTimer);
    }
    toast.value = { message, tone };
    toastTimer = window.setTimeout(() => {
      toast.value = null;
    }, 2600);
  }

  async function executeAction(
    action: ActionSpec,
    scope: RuntimeScope,
  ): Promise<void> {
    switch (action.type) {
      case "setState": {
        const path = String(action.params.path ?? "");
        const value = evaluate(action.params.value, scope);
        if (setValueAtPath(state, path, value)) {
          addLog("setState", `${path} 已更新`);
        } else {
          addLog("setState", `状态路径 ${path} 无效`, "error");
        }
        return;
      }

      case "sequence": {
        const actions = Array.isArray(action.params.actions)
          ? (action.params.actions as ActionSpec[])
          : [];
        for (const nestedAction of actions) {
          await executeAction(nestedAction, scope);
        }
        return;
      }

      case "request": {
        const requestId = String(action.params.requestId ?? "request");
        const mock =
          action.params.mock &&
          typeof action.params.mock === "object" &&
          !Array.isArray(action.params.mock)
            ? (action.params.mock as Record<string, unknown>)
            : null;

        if (!mock) {
          addLog(
            "request",
            `请求 ${requestId} 没有配置模拟响应，M2 暂不执行真实网络请求。`,
            "error",
          );
          return;
        }

        const source = evaluate(mock.source, scope);
        const query = evaluate(mock.query, scope);
        const delay = Math.min(
          Math.max(Number(mock.delay ?? 260), 0),
          3000,
        );
        addLog("request", `开始模拟请求 ${requestId}`);
        await wait(delay);
        const rows = filterMockRows(source, mock.fields, query);
        const resultPath = String(action.params.resultPath ?? "requestResult");
        setValueAtPath(state, resultPath, rows);
        addLog("request", `${requestId} 返回 ${rows.length} 条数据`, "success");
        return;
      }

      case "navigate": {
        const target = String(
          evaluate(action.params.to ?? action.params.path, scope) ?? "",
        );
        if (target) {
          window.history.pushState({}, "", target);
          addLog("navigate", `已导航至 ${target}`);
        }
        return;
      }

      case "showToast": {
        const message = String(
          evaluate(action.params.message, scope) ?? "操作已完成",
        );
        showToast(message, "success");
        addLog("showToast", message);
        return;
      }

      case "openModal": {
        modal.value = {
          title: String(evaluate(action.params.title, scope) ?? "提示"),
          message: String(evaluate(action.params.message, scope) ?? ""),
        };
        addLog("openModal", `已打开弹窗：${modal.value.title}`);
      }
    }
  }

  async function dispatchEvent(
    nodeId: string,
    eventName: string,
    payload: unknown = {},
    scope: RuntimeScope = {},
  ): Promise<void> {
    const eventKey = `${nodeId}.${eventName}`;
    const actions = page.value.behaviors.events[eventKey] ?? [];
    addLog(eventName, `触发 ${eventKey}`);

    if (!actions.length) {
      addLog(eventName, `事件 ${eventKey} 尚未绑定动作`, "error");
      return;
    }

    const eventScope = { ...scope, event: payload };
    for (const action of actions) {
      await executeAction(action, eventScope);
    }
  }

  function closeToast(): void {
    toast.value = null;
  }

  function closeModal(): void {
    modal.value = null;
  }

  function resetRuntime(): void {
    for (const key of Object.keys(state)) {
      delete state[key];
    }
    Object.assign(state, clone(page.value.state));
    logs.value = [];
    toast.value = null;
    modal.value = null;
  }

  watch(
    () => page.value.state,
    () => resetRuntime(),
    { deep: true },
  );

  onBeforeUnmount(() => {
    if (toastTimer !== undefined) {
      window.clearTimeout(toastTimer);
    }
  });

  return {
    state,
    logs,
    toast,
    modal,
    resolveNodeProps,
    isVisible,
    repeatScopes,
    dispatchEvent,
    resetRuntime,
    closeToast,
    closeModal,
  };
}

export type PageRuntimeApi = ReturnType<typeof usePageRuntime>;

