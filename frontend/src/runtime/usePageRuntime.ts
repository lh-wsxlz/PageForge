import {
  onBeforeUnmount,
  reactive,
  ref,
  toValue,
  watch,
  type MaybeRefOrGetter,
  type Ref,
} from "vue";

import { computeStateUpdate } from "@/behavior/actions";
import { executeApiOperation } from "@/runtime/apiRuntime";
import {
  evaluateExpression,
  evaluateValue,
  filterMockRows,
  getValueAtPath,
  matchesCondition,
  setValueAtPath,
} from "@/runtime/expression";
import { ScriptRuntime } from "@/runtime/scriptRuntime";
import { resolveComponentProps } from "@/registry/components";
import type {
  ActionSpec,
  ApiOperationSpec,
  ComponentNode,
  PageDocument,
  ScriptModuleRuntime,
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

export interface PageRuntimeOptions {
  apiOperations?: MaybeRefOrGetter<ApiOperationSpec[]>;
  scriptModules?: MaybeRefOrGetter<ScriptModuleRuntime[]>;
  scriptTimeoutMs?: number;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

export function usePageRuntime(
  page: Ref<PageDocument>,
  options: PageRuntimeOptions = {},
) {
  const state = reactive<Record<string, unknown>>(clone(page.value.state));
  const logs = ref<RuntimeLogEntry[]>([]);
  const toast = ref<RuntimeToast | null>(null);
  const modal = ref<RuntimeModal | null>(null);

  let toastTimer: number | undefined;
  let scriptRuntime: ScriptRuntime | null = null;
  let runtimeEpoch = 0;
  const activeRequests = new Set<AbortController>();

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

  function evaluateRuntimeValue(
    value: unknown,
    scope: RuntimeScope,
  ): unknown {
    return evaluateValue(value, { ...scope, state });
  }

  function setOptionalState(
    params: Record<string, unknown>,
    key: string,
    value: unknown,
  ): void {
    const path = String(params[key] ?? "").trim();
    if (path) {
      setValueAtPath(state, path, value);
    }
  }

  async function runScriptAction(
    action: ActionSpec,
    scope: RuntimeScope,
    epoch: number,
  ): Promise<boolean> {
    const scriptId = String(action.params.scriptId ?? "").trim();
    const scriptVersion = String(
      action.params.scriptVersion ?? "",
    ).trim();
    const modules = toValue(options.scriptModules ?? []);
    const module = modules.find(
      (item) =>
        item.id === scriptId && item.version === scriptVersion,
    );
    if (!module) {
      const message =
        `脚本 ${scriptId || "(未指定)"}@${scriptVersion || "(未指定)"} 不存在。`;
      setOptionalState(action.params, "errorPath", message);
      addLog("runScript", message, "error");
      return false;
    }
    setOptionalState(action.params, "loadingPath", true);
    try {
      scriptRuntime ??= new ScriptRuntime();
      const input = evaluateRuntimeValue(
        action.params.input ?? {},
        scope,
      );
      const result = await scriptRuntime.execute(
        module.compiledSource,
        input,
        options.scriptTimeoutMs ?? 4_000,
      );
      if (epoch !== runtimeEpoch) {
        return false;
      }
      setOptionalState(
        action.params,
        "resultPath",
        result === undefined ? null : result,
      );
      addLog("runScript", `已执行脚本 ${module.id}@${module.version}`, "success");
      return true;
    } catch (error) {
      if (epoch !== runtimeEpoch) {
        return false;
      }
      const message =
        error instanceof Error ? error.message : "脚本执行失败。";
      setOptionalState(action.params, "errorPath", message);
      addLog("runScript", message, "error");
      return false;
    } finally {
      if (epoch === runtimeEpoch) {
        setOptionalState(action.params, "loadingPath", false);
      }
    }
  }

  async function runLiveRequest(
    action: ActionSpec,
    scope: RuntimeScope,
    epoch: number,
  ): Promise<boolean> {
    const operationId = String(
      action.params.operationId ?? "",
    ).trim();
    const operationVersion = String(
      action.params.operationVersion ?? "",
    ).trim();
    const operation = toValue(options.apiOperations ?? []).find(
      (item) =>
        item.id === operationId && item.version === operationVersion,
    );
    if (!operation) {
      const message =
        `接口 ${operationId || "(未指定)"}@${operationVersion || "(未指定)"} 不存在。`;
      setOptionalState(action.params, "errorPath", message);
      addLog("request", message, "error");
      return false;
    }

    setOptionalState(action.params, "loadingPath", true);
    const controller = new AbortController();
    activeRequests.add(controller);
    try {
      const result = await executeApiOperation({
        operation,
        pathParams: evaluateRuntimeValue(
          action.params.pathParams ?? {},
          scope,
        ) as Record<string, unknown>,
        query: evaluateRuntimeValue(
          action.params.query ?? {},
          scope,
        ) as Record<string, unknown>,
        body: evaluateRuntimeValue(action.params.body, scope),
        headers: evaluateRuntimeValue(
          action.params.headers ?? {},
          scope,
        ) as Record<string, unknown>,
        token: evaluateRuntimeValue(action.params.token, scope),
        signal: controller.signal,
      });
      if (epoch !== runtimeEpoch) {
        return false;
      }
      const resultPath = String(
        action.params.resultPath || "requestResult",
      );
      setValueAtPath(state, resultPath, result);
      addLog(
        "request",
        `${operation.id}@${operation.version} 请求成功`,
        "success",
      );
      return true;
    } catch (error) {
      if (epoch !== runtimeEpoch) {
        return false;
      }
      const message =
        error instanceof Error ? error.message : "接口请求失败。";
      setOptionalState(action.params, "errorPath", message);
      addLog("request", message, "error");
      return false;
    } finally {
      activeRequests.delete(controller);
      if (epoch === runtimeEpoch) {
        setOptionalState(action.params, "loadingPath", false);
      }
    }
  }

  async function runMockRequest(
    action: ActionSpec,
    scope: RuntimeScope,
    epoch: number,
  ): Promise<boolean> {
    const requestId = String(action.params.requestId ?? "request");
    const mock =
      action.params.mock &&
      typeof action.params.mock === "object" &&
      !Array.isArray(action.params.mock)
        ? (action.params.mock as Record<string, unknown>)
        : null;

    if (!mock) {
      const message =
        `请求 ${requestId} 没有配置接口引用或模拟响应。`;
      setOptionalState(action.params, "errorPath", message);
      addLog("request", message, "error");
      return false;
    }

    const source = evaluate(mock.source, scope);
    const query = evaluate(mock.query, scope);
    const delay = Math.min(
      Math.max(Number(mock.delay ?? 260), 0),
      3000,
    );
    addLog("request", `开始模拟请求 ${requestId}`);
    await wait(delay);
    if (epoch !== runtimeEpoch) {
      return false;
    }
    const rows = filterMockRows(source, mock.fields, query);
    const resultPath = String(action.params.resultPath ?? "requestResult");
    setValueAtPath(state, resultPath, rows);
    addLog("request", `${requestId} 返回 ${rows.length} 条数据`, "success");
    return true;
  }

  async function executeAction(
    action: ActionSpec,
    scope: RuntimeScope,
    epoch = runtimeEpoch,
  ): Promise<boolean> {
    if (epoch !== runtimeEpoch) {
      return false;
    }
    switch (action.type) {
      case "setState": {
        const path = String(action.params.path ?? "");
        const mode = String(action.params.mode ?? "set");
        const current = getValueAtPath(state, path);
        const nextValue = computeStateUpdate(
          current,
          mode === "toggle"
            ? undefined
            : evaluate(action.params.value, scope),
          mode,
        );
        if (setValueAtPath(state, path, nextValue)) {
          addLog(
            "setState",
            mode === "set"
              ? `${path} 已更新`
              : `${path} 已${mode === "toggle" ? "切换" : "更新"}`,
          );
          return true;
        } else {
          addLog("setState", `状态路径 ${path} 无效`, "error");
          return false;
        }
      }

      case "sequence": {
        const actions = Array.isArray(action.params.actions)
          ? (action.params.actions as ActionSpec[])
          : [];
        for (const nestedAction of actions) {
          if (!(await executeAction(nestedAction, scope, epoch))) {
            return false;
          }
        }
        return true;
      }

      case "condition": {
        const condition = action.params.condition;
        if (
          !condition ||
          typeof condition !== "object" ||
          Array.isArray(condition)
        ) {
          addLog("condition", "条件分支配置无效", "error");
          return false;
        }
        const matched = matchesCondition(
          condition as {
            operator: string;
            left: string;
            right?: unknown;
          },
          { ...scope, state },
        );
        const branchKey = matched ? "then" : "else";
        const branch = Array.isArray(action.params[branchKey])
          ? (action.params[branchKey] as ActionSpec[])
          : [];
        addLog(
          "condition",
          matched ? "条件成立，执行 then 分支" : "条件不成立，执行 else 分支",
        );
        for (const nestedAction of branch) {
          if (!(await executeAction(nestedAction, scope, epoch))) {
            return false;
          }
        }
        return true;
      }

      case "request": {
        const hasOperation =
          action.params.operationId !== undefined ||
          action.params.operationVersion !== undefined;
        return hasOperation
          ? runLiveRequest(action, scope, epoch)
          : runMockRequest(action, scope, epoch);
      }

      case "runScript": {
        return runScriptAction(action, scope, epoch);
      }

      case "navigate": {
        const target = String(
          evaluate(action.params.to ?? action.params.path, scope) ?? "",
        );
        if (target) {
          window.history.pushState({}, "", target);
          addLog("navigate", `已导航至 ${target}`);
          return true;
        }
        return false;
      }

      case "showToast": {
        const message = String(
          evaluate(action.params.message, scope) ?? "操作已完成",
        );
        showToast(message, "success");
        addLog("showToast", message);
        return true;
      }

      case "openModal": {
        modal.value = {
          title: String(evaluate(action.params.title, scope) ?? "提示"),
          message: String(evaluate(action.params.message, scope) ?? ""),
        };
        addLog("openModal", `已打开弹窗：${modal.value.title}`);
        return true;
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
    const epoch = runtimeEpoch;
    for (const action of actions) {
      if (!(await executeAction(action, eventScope, epoch))) {
        break;
      }
    }
  }

  function closeToast(): void {
    toast.value = null;
  }

  function closeModal(): void {
    modal.value = null;
  }

  function resetRuntime(): void {
    runtimeEpoch += 1;
    for (const controller of activeRequests) {
      controller.abort();
    }
    activeRequests.clear();
    scriptRuntime?.dispose();
    scriptRuntime = null;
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
    for (const controller of activeRequests) {
      controller.abort();
    }
    scriptRuntime?.dispose();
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

