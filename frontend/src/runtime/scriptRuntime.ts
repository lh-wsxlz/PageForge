interface ScriptWaiter {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
  timer: number;
}

interface ScriptResponseMessage {
  type?: unknown;
  id?: unknown;
  ok?: unknown;
  result?: unknown;
  error?: unknown;
}

const SANDBOX_URL = "/script-sandbox.html";

function normalizeScriptResult(value: unknown): unknown {
  try {
    return JSON.parse(JSON.stringify(value ?? null)) as unknown;
  } catch {
    throw new Error("脚本返回值必须可以序列化为 JSON。");
  }
}

function executionId(): string {
  if (typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `script_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

export class ScriptRuntime {
  private iframe: HTMLIFrameElement | null = null;
  private loading: Promise<HTMLIFrameElement> | null = null;
  private readonly waiters = new Map<string, ScriptWaiter>();
  private queue: Promise<void> = Promise.resolve();
  private disposed = false;

  constructor() {
    window.addEventListener("message", this.handleMessage);
  }

  async execute(
    compiledSource: string,
    input: unknown,
    timeoutMs = 4_000,
  ): Promise<unknown> {
    if (this.disposed) {
      throw new Error("脚本运行已停止。");
    }
    const run = this.queue.then(() =>
      this.executeIsolated(compiledSource, input, timeoutMs),
    );
    this.queue = run.then(
      () => undefined,
      () => undefined,
    );
    return run;
  }

  private async executeIsolated(
    compiledSource: string,
    input: unknown,
    timeoutMs: number,
  ): Promise<unknown> {
    if (this.disposed) {
      throw new Error("脚本运行已停止。");
    }
    const iframe = await this.ensureHost();
    try {
      if (!iframe.contentWindow) {
        throw new Error("脚本沙箱尚未初始化。");
      }
      const payload = JSON.parse(
        JSON.stringify(input ?? null),
      ) as unknown;
      const id = executionId();
      return await new Promise<unknown>((resolve, reject) => {
        const timer = window.setTimeout(() => {
          this.waiters.delete(id);
          reject(new Error("脚本执行超时，沙箱已重置。"));
        }, timeoutMs);
        this.waiters.set(id, { resolve, reject, timer });
        iframe.contentWindow?.postMessage(
          {
            type: "pageforge-script-execute",
            id,
            code: compiledSource,
            input: payload,
          },
          "*",
        );
      });
    } finally {
      this.resetHost();
    }
  }

  dispose(): void {
    this.disposed = true;
    for (const waiter of this.waiters.values()) {
      window.clearTimeout(waiter.timer);
      waiter.reject(new Error("脚本运行已停止。"));
    }
    this.waiters.clear();
    window.removeEventListener("message", this.handleMessage);
    this.resetHost();
  }

  private ensureHost(): Promise<HTMLIFrameElement> {
    if (this.iframe?.isConnected) {
      return Promise.resolve(this.iframe);
    }
    if (this.loading) {
      return this.loading;
    }
    const iframe = document.createElement("iframe");
    iframe.title = "PageForge 脚本沙箱";
    iframe.hidden = true;
    iframe.setAttribute("sandbox", "allow-scripts");
    iframe.setAttribute("aria-hidden", "true");
    this.iframe = iframe;
    this.loading = new Promise<HTMLIFrameElement>((resolve, reject) => {
      const timer = window.setTimeout(() => {
        this.resetHost();
        reject(new Error("脚本沙箱加载超时。"));
      }, 5_000);
      iframe.addEventListener(
        "load",
        () => {
          window.clearTimeout(timer);
          this.loading = null;
          resolve(iframe);
        },
        { once: true },
      );
      iframe.addEventListener(
        "error",
        () => {
          window.clearTimeout(timer);
          this.resetHost();
          reject(new Error("脚本沙箱加载失败。"));
        },
        { once: true },
      );
      iframe.src = SANDBOX_URL;
      document.body.append(iframe);
    });
    return this.loading;
  }

  private resetHost(): void {
    this.loading = null;
    this.iframe?.remove();
    this.iframe = null;
  }

  private readonly handleMessage = (event: MessageEvent): void => {
    if (
      !this.iframe ||
      event.source !== this.iframe.contentWindow ||
      !event.data ||
      typeof event.data !== "object"
    ) {
      return;
    }
    const message = event.data as ScriptResponseMessage;
    if (message.type !== "pageforge-script-result") {
      return;
    }
    const id = String(message.id ?? "");
    const waiter = this.waiters.get(id);
    if (!waiter) {
      return;
    }
    this.waiters.delete(id);
    window.clearTimeout(waiter.timer);
    if (message.ok === true) {
      try {
        waiter.resolve(normalizeScriptResult(message.result));
      } catch (error) {
        waiter.reject(
          error instanceof Error
            ? error
            : new Error("脚本返回值无效。"),
        );
      }
    } else {
      waiter.reject(
        new Error(
          typeof message.error === "string"
            ? message.error
            : "脚本执行失败。",
        ),
      );
    }
  };
}
