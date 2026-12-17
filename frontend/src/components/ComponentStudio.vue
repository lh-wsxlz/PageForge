<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import {
  componentPreviewUrl,
  deleteCustomComponent,
  generateComponentPatch,
  getCustomComponentVersion,
  listCustomComponents,
  saveComponentPatch,
  validateComponentPatch,
} from "@/components/componentApi";
import type {
  CodePatchRequest,
  CodeValidationIssue,
  CustomComponentManifest,
  CustomComponentVersionView,
} from "@/types/component";

const emit = defineEmits<{
  close: [];
  saved: [manifest: CustomComponentManifest];
  deleted: [componentId: string];
}>();

const components = ref<CustomComponentVersionView[]>([]);
const draft = ref<CodePatchRequest | null>(null);
const activeComponent = ref<CustomComponentVersionView | null>(null);
const selectedFile = ref(0);
const prompt = ref("");
const busy = ref(false);
const status = ref("");
const issues = ref<CodeValidationIssue[]>([]);
const previewId = ref<string | null>(null);

const currentFile = computed(() =>
  draft.value?.files[selectedFile.value],
);

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function nextVersion(version: string): string {
  const [major, minor, patch] = version.split(".").map(Number);
  return `${major}.${minor || 0}.${(patch || 0) + 1}`;
}

function resetValidation(): void {
  issues.value = [];
  previewId.value = null;
  status.value = "";
}

async function loadComponents(): Promise<void> {
  try {
    components.value = await listCustomComponents();
  } catch {
    components.value = [];
  }
}

function newManualDraft(): void {
  activeComponent.value = null;
  resetValidation();
  const suffix =
    globalThis.crypto?.randomUUID?.().slice(0, 6) ??
    Date.now().toString(36);
  draft.value = {
    baseVersion: null,
    summary: "手动创建受控 Vue 组件",
    manifest: {
      id: `custom.component-${suffix}`,
      version: "1.0.0",
      name: "CustomComponent",
      title: "自定义组件",
      description: "在组件工坊中直接编辑的受控 Vue 组件。",
      category: "custom",
      acceptsChildren: false,
      events: [],
      props: [],
      entryFile: "index.vue",
    },
    files: [
      {
        path: "index.vue",
        content: `<template>
  <section class="custom-component">
    <slot />
  </section>
</template>
`,
      },
    ],
  };
  selectedFile.value = 0;
}

async function editComponent(
  component: CustomComponentVersionView,
): Promise<void> {
  busy.value = true;
  resetValidation();
  try {
    const detail = await getCustomComponentVersion(
      component.componentId,
      component.version,
    );
    activeComponent.value = component;
    draft.value = {
      baseVersion: detail.version,
      summary: `更新组件 ${detail.manifest.title}`,
      manifest: {
        ...detail.manifest,
        version: nextVersion(detail.version),
      },
      files: clone(detail.files),
    };
    selectedFile.value = 0;
  } catch (error) {
    status.value =
      error instanceof Error ? error.message : "读取组件失败。";
  } finally {
    busy.value = false;
  }
}

async function generateFromAgent(): Promise<void> {
  if (!prompt.value.trim()) {
    return;
  }
  busy.value = true;
  resetValidation();
  try {
    draft.value = await generateComponentPatch(
      prompt.value.trim(),
      activeComponent.value?.componentId,
      activeComponent.value?.version,
    );
    selectedFile.value = 0;
    status.value = "Agent 已返回待确认 CodePatch，请检查后验证并保存。";
  } catch (error) {
    status.value =
      error instanceof Error ? error.message : "Agent 生成组件失败。";
  } finally {
    busy.value = false;
  }
}

async function validateDraft(): Promise<void> {
  if (!draft.value) {
    return;
  }
  busy.value = true;
  issues.value = [];
  try {
    const result = await validateComponentPatch(draft.value);
    issues.value = result.validation.issues;
    previewId.value = result.validation.previewId ?? null;
    status.value = result.validation.valid
      ? "代码已通过安全扫描、类型检查和构建。"
      : "验证未通过，请根据问题修正。";
  } catch (error) {
    status.value =
      error instanceof Error ? error.message : "组件验证失败。";
  } finally {
    busy.value = false;
  }
}

async function saveDraft(): Promise<void> {
  if (!draft.value) {
    return;
  }
  busy.value = true;
  issues.value = [];
  try {
    const result = await saveComponentPatch(draft.value);
    issues.value = result.validation.issues;
    previewId.value =
      result.component?.previewId ??
      result.validation.previewId ??
      previewId.value;
    if (!result.saved || !result.component) {
      status.value = "保存被阻止，请先解决代码或版本问题。";
      return;
    }
    activeComponent.value = result.component;
    draft.value.manifest.version = nextVersion(result.component.version);
    draft.value.baseVersion = result.component.version;
    status.value = `已保存 ${result.component.componentId} v${result.component.version}。`;
    await loadComponents();
    emit("saved", result.component.manifest);
  } catch (error) {
    status.value =
      error instanceof Error ? error.message : "保存组件失败。";
  } finally {
    busy.value = false;
  }
}

async function removeComponent(
  component: CustomComponentVersionView,
): Promise<void> {
  if (
    !window.confirm(
      `从组件库归档“${component.manifest.title}”？已有页面和导出仍会保留其精确版本。`,
    )
  ) {
    return;
  }
  busy.value = true;
  try {
    await deleteCustomComponent(component.componentId);
    emit("deleted", component.componentId);
    if (
      activeComponent.value?.componentId === component.componentId
    ) {
      draft.value = null;
      activeComponent.value = null;
    }
    await loadComponents();
  } catch (error) {
    status.value =
      error instanceof Error ? error.message : "删除组件失败。";
  } finally {
    busy.value = false;
  }
}

function addFile(): void {
  if (!draft.value) {
    return;
  }
  const index = draft.value.files.length + 1;
  draft.value.files.push({
    path: `part-${index}.css`,
    content: "",
  });
  selectedFile.value = draft.value.files.length - 1;
}

onMounted(() => {
  void loadComponents();
});
</script>

<template>
  <Teleport to="body">
    <div
      class="component-studio-backdrop"
      @click.self="emit('close')"
    >
      <section
        class="component-studio"
        role="dialog"
        aria-modal="true"
        aria-label="组件工坊"
      >
        <header class="component-studio__header">
          <div>
            <span class="panel-kicker">受控源码工作台</span>
            <h2>组件工坊</h2>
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

        <div class="component-studio__layout">
          <aside class="component-studio__list">
            <button
              class="component-studio__new"
              type="button"
              :disabled="busy"
              @click="newManualDraft"
            >
              + 手动新建 CodePatch
            </button>

            <article
              v-for="component in components"
              :key="component.componentId"
              class="component-studio__item"
              :class="{
                active:
                  activeComponent?.componentId === component.componentId,
              }"
            >
              <button
                type="button"
                @click="editComponent(component)"
              >
                <strong>{{ component.manifest.title }}</strong>
                <span>
                  {{ component.componentId }} / v{{ component.version }}
                </span>
              </button>
              <button
                class="component-studio__delete"
                type="button"
                aria-label="删除组件"
                @click="removeComponent(component)"
              >
                删除
              </button>
            </article>
            <p v-if="components.length === 0" class="catalog-empty">
              还没有自定义组件，可以让 Agent 生成或手动创建。
            </p>
          </aside>

          <main class="component-studio__main">
            <div class="component-studio__prompt">
              <label for="component-agent-prompt">
                {{
                  activeComponent
                    ? `更新 ${activeComponent.manifest.title}`
                    : "描述要生成的自定义组件"
                }}
              </label>
              <textarea
                id="component-agent-prompt"
                v-model="prompt"
                rows="2"
                maxlength="2000"
                placeholder="例如：生成一个登录卡片组件，包含标题、说明和插槽"
              ></textarea>
              <button
                type="button"
                :disabled="busy || !prompt.trim()"
                @click="generateFromAgent"
              >
                {{ busy ? "处理中" : "Agent 生成 CodePatch" }}
              </button>
            </div>

            <p v-if="status" class="agent-message agent-message--notice">
              {{ status }}
            </p>

            <div v-if="draft" class="component-studio__editor">
              <div class="component-studio__meta">
                <label>
                  <span>组件名称</span>
                  <input v-model="draft.manifest.title" type="text" />
                </label>
                <label>
                  <span>组件 ID</span>
                  <input
                    v-model="draft.manifest.id"
                    type="text"
                    :disabled="Boolean(activeComponent)"
                  />
                </label>
                <label>
                  <span>版本</span>
                  <input v-model="draft.manifest.version" type="text" />
                </label>
                <label>
                  <span>入口文件</span>
                  <input v-model="draft.manifest.entryFile" type="text" />
                </label>
              </div>

              <div class="component-studio__files">
                <div class="component-file-tabs">
                  <button
                    v-for="(file, index) in draft.files"
                    :key="index"
                    type="button"
                    :class="{ active: selectedFile === index }"
                    @click="selectedFile = index"
                  >
                    {{ file.path }}
                  </button>
                  <button type="button" @click="addFile">+ 文件</button>
                </div>

                <label v-if="currentFile" class="component-file-path">
                  <span>文件路径</span>
                  <input v-model="currentFile.path" type="text" />
                </label>
                <textarea
                  v-if="currentFile"
                  v-model="currentFile.content"
                  class="component-code-editor"
                  spellcheck="false"
                  aria-label="组件源代码"
                ></textarea>
              </div>

              <div class="component-studio__actions">
                <button
                  type="button"
                  :disabled="busy"
                  @click="validateDraft"
                >
                  仅验证
                </button>
                <button
                  class="primary-button"
                  type="button"
                  :disabled="busy"
                  @click="saveDraft"
                >
                  确认并保存
                </button>
              </div>

              <ul v-if="issues.length" class="component-issues">
                <li
                  v-for="issue in issues"
                  :key="`${issue.code}-${issue.path}-${issue.message}`"
                >
                  <code>{{ issue.code }}</code>
                  {{ issue.path }}：{{ issue.message }}
                </li>
              </ul>

              <iframe
                v-if="previewId"
                class="component-preview-frame"
                :src="componentPreviewUrl(previewId)"
                sandbox="allow-scripts"
                title="组件隔离预览"
              ></iframe>
            </div>

            <div v-else class="component-studio__empty">
              <strong>选择一个组件，或新建 CodePatch</strong>
              <p>
                自定义组件只允许 Vue、TypeScript 和 CSS，保存前会经过安全扫描与真实构建。
              </p>
            </div>
          </main>
        </div>
      </section>
    </div>
  </Teleport>
</template>
