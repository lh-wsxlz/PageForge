import type { ApiOperationSpec } from "@/types/page";

export interface ApiExecutionInput {
  operation: ApiOperationSpec;
  pathParams?: Record<string, unknown>;
  query?: Record<string, unknown>;
  body?: unknown;
  headers?: Record<string, unknown>;
  token?: unknown;
  signal?: AbortSignal;
}

const rawApiBase = (
  import.meta.env.VITE_PAGE_API_BASE ??
  import.meta.env.VITE_API_BASE ??
  ""
).trim();
const apiBase = rawApiBase.replace(/\/$/, "");

function appendQuery(
  url: URL,
  query: Record<string, unknown>,
): void {
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) {
      continue;
    }
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item !== undefined && item !== null) {
          url.searchParams.append(key, String(item));
        }
      }
    } else {
      url.searchParams.set(key, String(value));
    }
  }
}

function resolvePath(
  path: string,
  params: Record<string, unknown>,
): string {
  return path.replace(/\{([a-zA-Z0-9_-]+)\}/g, (_match, key: string) => {
    const value = params[key];
    if (value === undefined || value === null || value === "") {
      throw new Error(`接口路径缺少参数 ${key}。`);
    }
    return encodeURIComponent(String(value));
  });
}

function normalizeHeaders(
  base: Record<string, string>,
  extra: Record<string, unknown>,
): Record<string, string> {
  const headers: Record<string, string> = { ...base };
  for (const [key, value] of Object.entries(extra)) {
    if (value !== undefined && value !== null) {
      headers[key] = String(value);
    }
  }
  return headers;
}

export async function executeApiOperation(
  input: ApiExecutionInput,
): Promise<unknown> {
  const { operation } = input;
  const resolvedPath = resolvePath(
    operation.path,
    input.pathParams ?? {},
  );
  const url = new URL(
    `${apiBase}${resolvedPath}`,
    window.location.origin,
  );
  appendQuery(url, input.query ?? {});

  const controller = new AbortController();
  let timedOut = false;
  const abortFromParent = (): void => controller.abort();
  if (input.signal?.aborted) {
    controller.abort();
  } else {
    input.signal?.addEventListener("abort", abortFromParent, {
      once: true,
    });
  }
  const timer = window.setTimeout(
    () => {
      timedOut = true;
      controller.abort();
    },
    operation.timeoutMs,
  );
  const headers = normalizeHeaders(
    operation.headers ?? {},
    input.headers ?? {},
  );
  if (
    operation.method !== "GET" &&
    input.body !== undefined &&
    !Object.keys(headers).some((key) => key.toLowerCase() === "content-type")
  ) {
    headers["Content-Type"] = "application/json";
  }
  if (operation.authMode === "bearer") {
    const token = String(input.token ?? "").trim();
    if (!token) {
      window.clearTimeout(timer);
      input.signal?.removeEventListener("abort", abortFromParent);
      throw new Error(`接口“${operation.title}”缺少运行时访问令牌。`);
    }
    headers.Authorization = `Bearer ${token}`;
  }

  try {
    const response = await fetch(url, {
      method: operation.method,
      headers,
      credentials:
        operation.authMode === "cookie" ? "include" : "same-origin",
      body:
        operation.method !== "GET" && input.body !== undefined
          ? JSON.stringify(input.body)
          : undefined,
      signal: controller.signal,
    });
    const text = await response.text();
    if (!response.ok) {
      const detail = text.trim().slice(0, 300);
      throw new Error(
        `接口“${operation.title}”返回 HTTP ${response.status}`
        + (detail ? `：${detail}` : "。"),
      );
    }
    if (operation.responseMode === "text") {
      return text;
    }
    if (!text) {
      return null;
    }
    try {
      return JSON.parse(text) as unknown;
    } catch {
      throw new Error(`接口“${operation.title}”返回的不是有效 JSON。`);
    }
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error(
        timedOut
          ? `接口“${operation.title}”请求超时。`
          : `接口“${operation.title}”请求已取消。`,
      );
    }
    throw error;
  } finally {
    window.clearTimeout(timer);
    input.signal?.removeEventListener("abort", abortFromParent);
  }
}
