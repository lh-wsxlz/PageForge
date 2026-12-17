<script setup lang="ts">
import { onMounted, ref } from "vue";

import {
  deleteApiOperation,
  deleteScriptModule,
  generateApiOperationDraft,
  generateScriptDraft,
  listApiOperations,
  listScriptModules,
  saveApiOperation,
  saveScriptModule,
  type ApiOperationSaveRequest,
  type ApiOperationView,
  type ScriptModuleDetail,
  type ScriptModuleSaveRequest,
} from "@/workspace/integrationApi";
import type { ApiOperationSpec } from "@/types/page";

const emit = defineEmits<{
  close: [];
  changed: [];
}>();

interface ScriptDraft {
  id: string;
  baseVersion?: string;
  title: string;
  description: string;
  source: string;
}

interface ApiDraft {
  id: string;
  baseVersion?: string;
  title: string;
  description: string;
  method: ApiOperationSpec["method"];
  path: string;
  authMode: ApiOperationSpec["authMode"];
  headersText: string;
  timeoutMs: number;
  responseMode: ApiOperationSpec["responseMode"];
}

const tab = ref<"scripts" | "api">("scripts");
const scripts = ref<ScriptModuleDetail[]>([]);
const apiOperations = ref<ApiOperationView[]>([]);
const scriptDraft = ref<ScriptDraft | null>(null);
const apiDraft = ref<ApiDraft | null>(null);
const activeScriptVersion = ref<string | null>(null);
const activeApiVersion = ref<string | null>(null);
const busy = ref(false);
const generationPrompt = ref("");
const message = ref("");
const error = ref("");

function uniqueSuffix(): string {
  return (
    globalThis.crypto?.randomUUID?.().slice(0, 6) ??
    Date.now().toString(36)
  ).toLowerCase();
}

async function load(): Promise<void> {
  busy.value = true;
  error.value = "";
  try {
    [scripts.value, apiOperations.value] = await Promise.all([
      listScriptModules(),
      listApiOperations(),
    ]);
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "加载集成模块失败。";
  } finally {
    busy.value = false;
  }
}

function createScript(): void {
  tab.value = "scripts";
  activeScriptVersion.value = null;
  message.value = "";
  error.value = "";
  scriptDraft.value = {
    id: `script.script-${uniqueSuffix()}`,
    title: "新脚本模块",
    description: "在隔离沙箱中执行并返回页面状态数据。",
    source: `export async function run(
  input: Record<string, unknown>,
): Promise<unknown> {
  return { ok: true, input };
}
`,
  };
}

function editScript(item: ScriptModuleDetail): void {
  tab.value = "scripts";
  activeScriptVersion.value = item.version;
  message.value = "";
  error.value = "";
  scriptDraft.value = {
    id: item.id,
    baseVersion: item.version,
    title: item.title,
    description: item.description,
    source: item.source,
  };
}

async function submitScript(): Promise<void> {
  const draft = scriptDraft.value;
  if (!draft) {
    return;
  }
  busy.value = true;
  message.value = "";
  error.value = "";
  try {
    const request: ScriptModuleSaveRequest = {
      id: draft.id.trim(),
      baseVersion: draft.baseVersion,
      summary: draft.baseVersion
        ? `更新脚本 ${draft.title}`
        : `创建脚本 ${draft.title}`,
      title: draft.title.trim(),
      description: draft.description.trim(),
      source: draft.source,
    };
    const saved = await saveScriptModule(request);
    await load();
    activeScriptVersion.value = saved.version;
    scriptDraft.value = {
      id: saved.id,
      baseVersion: saved.version,
      title: saved.title,
      description: saved.description,
      source: saved.source,
    };
    message.value = `已保存 ${saved.id}@${saved.version}，旧版本保持不变。`;
    emit("changed");
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "保存脚本失败。";
  } finally {
    busy.value = false;
  }
}

function createApi(): void {
  tab.value = "api";
  activeApiVersion.value = null;
  message.value = "";
  error.value = "";
  apiDraft.value = {
    id: `api.operation-${uniqueSuffix()}`,
    title: "新接口操作",
    description: "",
    method: "GET",
    path: "/api/example",
    authMode: "none",
    headersText: "{}",
    timeoutMs: 15_000,
    responseMode: "json",
  };
}

function editApi(item: ApiOperationView): void {
  tab.value = "api";
  activeApiVersion.value = item.version;
  message.value = "";
  error.value = "";
  apiDraft.value = {
    id: item.id,
    baseVersion: item.version,
    title: item.title,
    description: item.description,
    method: item.method,
    path: item.path,
    authMode: item.authMode,
    headersText: JSON.stringify(item.headers, null, 2),
    timeoutMs: item.timeoutMs,
    responseMode: item.responseMode,
  };
}

function parseHeaders(text: string): Record<string, string> {
  let value: unknown;
  try {
    value = JSON.parse(text || "{}");
  } catch {
    throw new Error("接口请求头必须是有效 JSON 对象。");
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("接口请求头必须是 JSON 对象。");
  }
  const headers: Record<string, string> = {};
  for (const [key, item] of Object.entries(
    value as Record<string, unknown>,
  )) {
    if (typeof item !== "string") {
      throw new Error(`请求头 ${key} 的值必须是字符串。`);
    }
    headers[key] = item;
  }
  return headers;
}

async function submitApi(): Promise<void> {
  const draft = apiDraft.value;
  if (!draft) {
    return;
  }
  busy.value = true;
  message.value = "";
  error.value = "";
  try {
    const request: ApiOperationSaveRequest = {
      id: draft.id.trim(),
      baseVersion: draft.baseVersion,
      summary: draft.baseVersion
        ? `更新接口 ${draft.title}`
        : `创建接口 ${draft.title}`,
      title: draft.title.trim(),
      description: draft.description.trim(),
      method: draft.method,
      path: draft.path.trim(),
      authMode: draft.authMode,
      headers: parseHeaders(draft.headersText),
      timeoutMs: Number(draft.timeoutMs),
      responseMode: draft.responseMode,
    };
    const saved = await saveApiOperation(request);
    await load();
    activeApiVersion.value = saved.version;
    apiDraft.value = {
      id: saved.id,
      baseVersion: saved.version,
      title: saved.title,
      description: saved.description,
      method: saved.method,
      path: saved.path,
      authMode: saved.authMode,
      headersText: JSON.stringify(saved.headers, null, 2),
      timeoutMs: saved.timeoutMs,
      responseMode: saved.responseMode,
    };
    message.value = `已保存 ${saved.id}@${saved.version}，页面引用不会自动漂移。`;
    emit("changed");
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "保存接口失败。";
  } finally {
    busy.value = false;
  }
}

async function removeScript(item: ScriptModuleDetail): Promise<void> {
  if (
    !window.confirm(
      `从目录归档脚本 ${item.id}？历史版本会保留用于旧页面解析。`,
    )
  ) {
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    await deleteScriptModule(item.id);
    if (scriptDraft.value?.id === item.id) {
      scriptDraft.value = null;
    }
    await load();
    message.value = `已归档脚本 ${item.id}。`;
    emit("changed");
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "删除脚本失败。";
  } finally {
    busy.value = false;
  }
}

async function removeApi(item: ApiOperationView): Promise<void> {
  if (
    !window.confirm(
      `从目录归档接口 ${item.id}？历史版本会保留用于旧页面解析。`,
    )
  ) {
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    await deleteApiOperation(item.id);
    if (apiDraft.value?.id === item.id) {
      apiDraft.value = null;
    }
    await load();
    message.value = `已归档接口 ${item.id}。`;
    emit("changed");
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "删除接口失败。";
  } finally {
    busy.value = false;
  }
}

async function generateCurrentDraft(): Promise<void> {
  const instruction = generationPrompt.value.trim();
  if (!instruction) {
    return;
  }
  busy.value = true;
  message.value = "";
  error.value = "";
  try {
    if (tab.value === "scripts") {
      const draft = await generateScriptDraft(
        instruction,
        scriptDraft.value?.baseVersion
          ? scriptDraft.value.id
          : undefined,
        scriptDraft.value?.baseVersion,
      );
      scriptDraft.value = {
        id: draft.id,
        baseVersion: draft.baseVersion,
        title: draft.title,
        description: draft.description,
        source: draft.source,
      };
      activeScriptVersion.value = draft.baseVersion ?? null;
      message.value = "Agent 已生成脚本草稿；保存前不会产生版本或影响页面。";
    } else {
      const draft = await generateApiOperationDraft(
        instruction,
        apiDraft.value?.baseVersion ? apiDraft.value.id : undefined,
        apiDraft.value?.baseVersion,
      );
      apiDraft.value = {
        id: draft.id,
        baseVersion: draft.baseVersion,
        title: draft.title,
        description: draft.description,
        method: draft.method,
        path: draft.path,
        authMode: draft.authMode,
        headersText: JSON.stringify(draft.headers, null, 2),
        timeoutMs: draft.timeoutMs,
        responseMode: draft.responseMode,
      };
      activeApiVersion.value = draft.baseVersion ?? null;
      message.value = "Agent 已生成接口草稿；保存前不会产生版本或影响页面。";
    }
  } catch (nextError) {
    error.value =
      nextError instanceof Error ? nextError.message : "Agent 生成草稿失败。";
  } finally {
    busy.value = false;
  }
}

onMounted(() => {
  void load();
});
</script>

<template>
  <Teleport to="body">
    <div class="integration-studio-backdrop" @click.self="emit('close')">
      <section
        class="integration-studio"
        role="dialog"
        aria-modal="true"
        aria-label="代码与接口"
      >
        <header class="integration-studio__header">
          <div>
            <span class="panel-kicker">版本化集成资源</span>
            <h2>代码与接口</h2>
            <p>新增内容生成新版本；页面只引用明确 ID 和版本，不随最新版本漂移。</p>
          </div>
          <button
            class="icon-button"
            type="button"
            aria-label="关闭"
            @click="emit('close')"
          >
            ×
          </button>
        </header>

        <div class="integration-studio__tabs">
          <button
            type="button"
            :class="{ active: tab === 'scripts' }"
            @click="tab = 'scripts'"
          >
            脚本模块 {{ scripts.length }}
          </button>
          <button
            type="button"
            :class="{ active: tab === 'api' }"
            @click="tab = 'api'"
          >
            接口操作 {{ apiOperations.length }}
          </button>
        </div>

        <p v-if="message" class="integration-studio__message">{{ message }}</p>
        <p v-if="error" class="integration-studio__error">{{ error }}</p>

        <div class="integration-studio__layout">
          <aside class="integration-studio__list">
            <template v-if="tab === 'scripts'">
              <button
                class="integration-studio__new"
                type="button"
                :disabled="busy"
                @click="createScript"
              >
                + 新建脚本
              </button>
              <article
                v-for="item in scripts"
                :key="item.id"
                class="integration-studio__item"
                :class="{
                  active: activeScriptVersion === item.version
                    && scriptDraft?.id === item.id,
                }"
              >
                <button type="button" @click="editScript(item)">
                  <strong>{{ item.title }}</strong>
                  <span>{{ item.id }}@{{ item.version }}</span>
                </button>
                <button
                  class="integration-studio__delete"
                  type="button"
                  @click="removeScript(item)"
                >
                  归档
                </button>
              </article>
              <p v-if="scripts.length === 0" class="catalog-empty">
                暂无脚本模块。
              </p>
            </template>

            <template v-else>
              <button
                class="integration-studio__new"
                type="button"
                :disabled="busy"
                @click="createApi"
              >
                + 新建接口
              </button>
              <article
                v-for="item in apiOperations"
                :key="item.id"
                class="integration-studio__item"
                :class="{
                  active: activeApiVersion === item.version
                    && apiDraft?.id === item.id,
                }"
              >
                <button type="button" @click="editApi(item)">
                  <strong>{{ item.method }} {{ item.path }}</strong>
                  <span>{{ item.id }}@{{ item.version }}</span>
                </button>
                <button
                  class="integration-studio__delete"
                  type="button"
                  @click="removeApi(item)"
                >
                  归档
                </button>
              </article>
              <p v-if="apiOperations.length === 0" class="catalog-empty">
                暂无接口操作。
              </p>
            </template>
          </aside>

          <main class="integration-studio__editor">
            <div class="integration-studio__agent">
              <label for="integration-agent-prompt">
                {{ tab === "scripts"
                  ? "描述脚本的计算或校验规则"
                  : "描述接口的方法、路径和认证方式" }}
              </label>
              <div>
                <textarea
                  id="integration-agent-prompt"
                  v-model="generationPrompt"
                  rows="2"
                  maxlength="2000"
                  placeholder="例如：校验用户名和密码不能为空，并返回规范化结果"
                  @keydown.ctrl.enter.prevent="generateCurrentDraft"
                  @keydown.meta.enter.prevent="generateCurrentDraft"
                ></textarea>
                <button
                  type="button"
                  :disabled="busy || !generationPrompt.trim()"
                  @click="generateCurrentDraft"
                >
                  {{ busy ? "生成中" : "Agent 生成草稿" }}
                </button>
              </div>
            </div>

            <template v-if="tab === 'scripts' && scriptDraft">
              <div class="integration-studio__meta">
                <label>
                  <span>模块 ID</span>
                  <input
                    v-model="scriptDraft.id"
                    type="text"
                    :disabled="Boolean(scriptDraft.baseVersion)"
                  />
                </label>
                <label>
                  <span>名称</span>
                  <input v-model="scriptDraft.title" type="text" />
                </label>
                <label class="wide">
                  <span>说明</span>
                  <input v-model="scriptDraft.description" type="text" />
                </label>
              </div>
              <div class="integration-studio__contract">
                脚本只接收可序列化 input，并通过 return 返回数据；不能访问网络、
                DOM、Cookie 或存储。接口调用由“接口操作”负责。
              </div>
              <label class="integration-studio__source">
                <span>TypeScript 源码</span>
                <textarea v-model="scriptDraft.source" spellcheck="false"></textarea>
              </label>
              <div class="integration-studio__actions">
                <span>
                  {{ scriptDraft.baseVersion
                    ? `基于 ${scriptDraft.baseVersion} 创建新版本`
                    : "创建 v1.0.0" }}
                </span>
                <button
                  type="button"
                  :disabled="busy"
                  @click="submitScript"
                >
                  {{ busy ? "保存中" : "校验并保存" }}
                </button>
              </div>
            </template>

            <template v-else-if="tab === 'api' && apiDraft">
              <div class="integration-studio__meta">
                <label>
                  <span>接口 ID</span>
                  <input
                    v-model="apiDraft.id"
                    type="text"
                    :disabled="Boolean(apiDraft.baseVersion)"
                  />
                </label>
                <label>
                  <span>名称</span>
                  <input v-model="apiDraft.title" type="text" />
                </label>
                <label>
                  <span>方法</span>
                  <select v-model="apiDraft.method">
                    <option>GET</option>
                    <option>POST</option>
                    <option>PUT</option>
                    <option>PATCH</option>
                    <option>DELETE</option>
                  </select>
                </label>
                <label>
                  <span>路径</span>
                  <input v-model="apiDraft.path" type="text" />
                </label>
                <label>
                  <span>认证方式</span>
                  <select v-model="apiDraft.authMode">
                    <option value="none">无</option>
                    <option value="cookie">Cookie</option>
                    <option value="bearer">运行时 Bearer Token</option>
                  </select>
                </label>
                <label>
                  <span>响应类型</span>
                  <select v-model="apiDraft.responseMode">
                    <option value="json">JSON</option>
                    <option value="text">文本</option>
                  </select>
                </label>
                <label>
                  <span>超时（毫秒）</span>
                  <input v-model.number="apiDraft.timeoutMs" type="number" />
                </label>
                <label class="wide">
                  <span>说明</span>
                  <input v-model="apiDraft.description" type="text" />
                </label>
                <label class="wide">
                  <span>固定请求头 JSON（禁止写入密钥）</span>
                  <textarea
                    v-model="apiDraft.headersText"
                    rows="5"
                    spellcheck="false"
                  ></textarea>
                </label>
              </div>
              <div class="integration-studio__contract">
                动作参数使用 operationId、operationVersion、pathParams、query、
                body、token、resultPath、errorPath、loadingPath。永久密钥不得保存到这里。
              </div>
              <div class="integration-studio__actions">
                <span>
                  {{ apiDraft.baseVersion
                    ? `基于 ${apiDraft.baseVersion} 创建新版本`
                    : "创建 v1.0.0" }}
                </span>
                <button
                  type="button"
                  :disabled="busy"
                  @click="submitApi"
                >
                  {{ busy ? "保存中" : "校验并保存" }}
                </button>
              </div>
            </template>

            <div v-else class="integration-studio__empty">
              <strong>选择左侧资源或新建</strong>
              <p>页面不会自动跟随模块最新版本，升级引用需要修改页面动作并产生新的页面版本。</p>
            </div>
          </main>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.integration-studio-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgb(12 18 22 / 58%);
}

.integration-studio {
  width: min(1180px, 96vw);
  height: min(820px, 92vh);
  display: grid;
  grid-template-rows: auto auto auto 1fr;
  overflow: hidden;
  border: 1px solid var(--line, #d6ddd9);
  border-radius: 18px;
  background: #fff;
  color: #172026;
  box-shadow: 0 28px 80px rgb(12 18 22 / 28%);
}

.integration-studio__header {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  padding: 20px 24px 16px;
  border-bottom: 1px solid #e5e9e6;
}

.integration-studio__header h2,
.integration-studio__header p {
  margin: 0;
}

.integration-studio__header p {
  margin-top: 5px;
  color: #667780;
  font-size: 13px;
}

.integration-studio__tabs {
  display: flex;
  gap: 6px;
  padding: 10px 24px 0;
  border-bottom: 1px solid #e5e9e6;
  background: #f7f9f8;
}

.integration-studio__tabs button {
  padding: 9px 16px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: #53636b;
}

.integration-studio__tabs button.active {
  border-bottom-color: #2455e6;
  color: #172026;
  font-weight: 700;
}

.integration-studio__message,
.integration-studio__error {
  margin: 10px 24px 0;
  padding: 9px 12px;
  border-radius: 8px;
  font-size: 13px;
}

.integration-studio__message {
  background: #edf7f1;
  color: #1d6841;
}

.integration-studio__error {
  background: #fff1ee;
  color: #a33224;
}

.integration-studio__layout {
  min-height: 0;
  display: grid;
  grid-template-columns: 290px 1fr;
}

.integration-studio__list {
  min-height: 0;
  overflow: auto;
  padding: 16px;
  border-right: 1px solid #e5e9e6;
  background: #f7f9f8;
}

.integration-studio__new {
  width: 100%;
  margin-bottom: 12px;
  padding: 10px;
  border: 1px solid #cbd8d1;
  border-radius: 10px;
  background: #fff;
  color: #2455e6;
  font-weight: 700;
}

.integration-studio__item {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 6px;
  margin-bottom: 8px;
  padding: 9px;
  border: 1px solid #dfe6e2;
  border-radius: 10px;
  background: #fff;
}

.integration-studio__item.active {
  border-color: #2455e6;
  box-shadow: 0 0 0 1px #2455e6;
}

.integration-studio__item > button:first-child {
  min-width: 0;
  display: grid;
  gap: 4px;
  border: 0;
  background: transparent;
  text-align: left;
}

.integration-studio__item span {
  overflow: hidden;
  color: #667780;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.integration-studio__delete {
  align-self: center;
  border: 0;
  background: transparent;
  color: #a33224;
  font-size: 12px;
}

.integration-studio__editor {
  min-height: 0;
  overflow: auto;
  padding: 22px 24px;
}

.integration-studio__agent {
  display: grid;
  gap: 7px;
  margin-bottom: 18px;
  padding: 12px;
  border: 1px solid #dbe4ff;
  border-radius: 11px;
  background: #f5f7ff;
}

.integration-studio__agent > label {
  color: #43535c;
  font-size: 12px;
  font-weight: 700;
}

.integration-studio__agent > div {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
}

.integration-studio__agent textarea {
  min-height: 52px;
  resize: vertical;
  padding: 9px 10px;
  border: 1px solid #c9d6f8;
  border-radius: 8px;
  background: #fff;
  color: #172026;
  font: inherit;
}

.integration-studio__agent button {
  padding: 0 14px;
  border: 0;
  border-radius: 8px;
  background: #2455e6;
  color: #fff;
  font-weight: 700;
}

.integration-studio__meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.integration-studio__meta label,
.integration-studio__source {
  display: grid;
  gap: 6px;
  color: #53636b;
  font-size: 12px;
}

.integration-studio__meta label.wide {
  grid-column: 1 / -1;
}

.integration-studio__meta input,
.integration-studio__meta select,
.integration-studio__meta textarea,
.integration-studio__source textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 10px;
  border: 1px solid #ccd7d2;
  border-radius: 8px;
  background: #fff;
  color: #172026;
}

.integration-studio__meta textarea,
.integration-studio__source textarea {
  font-family: "Cascadia Code", Consolas, monospace;
  line-height: 1.55;
}

.integration-studio__contract {
  margin: 16px 0;
  padding: 10px 12px;
  border-left: 3px solid #2455e6;
  background: #f4f7ff;
  color: #43535c;
  font-size: 13px;
  line-height: 1.6;
}

.integration-studio__source {
  margin-top: 16px;
}

.integration-studio__source textarea {
  min-height: 300px;
  resize: vertical;
}

.integration-studio__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 18px;
}

.integration-studio__actions span {
  color: #667780;
  font-size: 12px;
}

.integration-studio__actions button {
  padding: 10px 18px;
  border: 0;
  border-radius: 9px;
  background: #2455e6;
  color: #fff;
  font-weight: 700;
}

.integration-studio__empty {
  height: 100%;
  display: grid;
  place-content: center;
  gap: 8px;
  color: #667780;
  text-align: center;
}

@media (max-width: 760px) {
  .integration-studio__layout {
    grid-template-columns: 1fr;
  }

  .integration-studio__list {
    max-height: 220px;
    border-right: 0;
    border-bottom: 1px solid #e5e9e6;
  }

  .integration-studio__meta {
    grid-template-columns: 1fr;
  }
}
</style>
