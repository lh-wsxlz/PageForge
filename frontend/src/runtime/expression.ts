import type { ConditionSpec } from "@/types/page";

export interface ExpressionScope {
  state: Record<string, unknown>;
  event?: unknown;
  [key: string]: unknown;
}

const blockedPathSegments = new Set(["__proto__", "constructor", "prototype"]);

function readPath(value: unknown, parts: string[]): unknown {
  let current = value;
  for (const part of parts) {
    if (
      blockedPathSegments.has(part) ||
      current === null ||
      current === undefined ||
      (typeof current !== "object" && typeof current !== "function")
    ) {
      return undefined;
    }
    current = (current as Record<string, unknown>)[part];
  }
  return current;
}

export function evaluateExpression(
  expression: unknown,
  scope: ExpressionScope,
): unknown {
  if (typeof expression !== "string") {
    return expression;
  }

  const trimmed = expression.trim();
  if (!trimmed.startsWith("$")) {
    if (trimmed === "true") {
      return true;
    }
    if (trimmed === "false") {
      return false;
    }
    if (trimmed === "null") {
      return null;
    }
    if (/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
      return Number(trimmed);
    }
    if (
      (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
      (trimmed.startsWith("'") && trimmed.endsWith("'"))
    ) {
      return trimmed.slice(1, -1);
    }
    return expression;
  }

  const [root, ...parts] = trimmed.slice(1).split(".");
  if (!root || blockedPathSegments.has(root)) {
    return undefined;
  }
  return readPath(scope[root], parts);
}

export function evaluateValue(
  value: unknown,
  scope: ExpressionScope,
): unknown {
  if (typeof value === "string") {
    return evaluateExpression(value, scope);
  }
  if (Array.isArray(value)) {
    return value.map((item) => evaluateValue(item, scope));
  }
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value as Record<string, unknown>).map(
        ([key, item]) => [key, evaluateValue(item, scope)],
      ),
    );
  }
  return value;
}

export function setValueAtPath(
  target: Record<string, unknown>,
  path: string,
  value: unknown,
): boolean {
  const parts = path.split(".").filter(Boolean);
  if (!parts.length || parts.some((part) => blockedPathSegments.has(part))) {
    return false;
  }

  let current: Record<string, unknown> = target;
  for (const part of parts.slice(0, -1)) {
    const next = current[part];
    if (!next || typeof next !== "object" || Array.isArray(next)) {
      current[part] = {};
    }
    current = current[part] as Record<string, unknown>;
  }
  current[parts.at(-1)!] = value;
  return true;
}

export function getValueAtPath(
  source: Record<string, unknown>,
  path: string,
): unknown {
  const parts = path.split(".").filter(Boolean);
  if (!parts.length || parts.some((part) => blockedPathSegments.has(part))) {
    return undefined;
  }
  return readPath(source, parts);
}

export function matchesCondition(
  condition: ConditionSpec,
  scope: ExpressionScope,
): boolean {
  const left = evaluateExpression(condition.left, scope);
  const right = evaluateExpression(condition.right, scope);

  switch (condition.operator) {
    case "equals":
      return left === right;
    case "notEquals":
      return left !== right;
    case "truthy":
      return Boolean(left);
    case "falsy":
      return !left;
    case "greaterThan":
      return Number(left) > Number(right);
    case "lessThan":
      return Number(left) < Number(right);
    default:
      return false;
  }
}

export function filterMockRows(
  rows: unknown,
  fields: unknown,
  query: unknown,
): Array<Record<string, unknown>> {
  if (!Array.isArray(rows)) {
    return [];
  }

  const normalizedQuery = String(query ?? "")
    .trim()
    .toLocaleLowerCase();
  if (!normalizedQuery) {
    return rows as Array<Record<string, unknown>>;
  }

  const searchableFields = Array.isArray(fields)
    ? fields.map(String)
    : Object.keys(rows[0] ?? {});
  return (rows as Array<Record<string, unknown>>).filter((row) =>
    searchableFields.some((field) =>
      String(row[field] ?? "")
        .toLocaleLowerCase()
        .includes(normalizedQuery),
    ),
  );
}

