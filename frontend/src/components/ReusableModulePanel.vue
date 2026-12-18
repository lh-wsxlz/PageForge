<script setup lang="ts">
import { onMounted, ref } from "vue";

import {
  deleteReusableModule,
  listReusableModules,
  updateReusableModule,
} from "@/module/moduleApi";
import type { ReusableModuleSummary } from "@/types/module";

const emit = defineEmits<{
  count: [value: number];
}>();

const modules = ref<ReusableModuleSummary[]>([]);
const loading = ref(false);
const busyId = ref<string | null>(null);
const error = ref("");

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    modules.value = await listReusableModules(true);
    emit("count", modules.value.length);
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : "加载可复用模块失败。";
  } finally {
    loading.value = false;
  }
}

async function toggle(module: ReusableModuleSummary): Promise<void> {
  busyId.value = module.id;
  error.value = "";
  try {
    const updated = await updateReusableModule(module.id, {
      enabled: !module.enabled,
    });
    modules.value = modules.value.map((item) =>
      item.id === module.id ? { ...item, ...updated } : item,
    );
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : "更新模块状态失败。";
  } finally {
    busyId.value = null;
  }
}

async function rename(module: ReusableModuleSummary): Promise<void> {
  const title = window
    .prompt("修改模块名称", module.title)
    ?.trim();
  if (!title || title === module.title) {
    return;
  }
  busyId.value = module.id;
  error.value = "";
  try {
    const updated = await updateReusableModule(module.id, { title });
    modules.value = modules.value.map((item) =>
      item.id === module.id ? { ...item, ...updated } : item,
    );
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : "修改模块名称失败。";
  } finally {
    busyId.value = null;
  }
}

async function remove(module: ReusableModuleSummary): Promise<void> {
  if (!window.confirm(`删除可复用模块“${module.title}”？`)) {
    return;
  }
  busyId.value = module.id;
  error.value = "";
  try {
    await deleteReusableModule(module.id);
    modules.value = modules.value.filter((item) => item.id !== module.id);
    emit("count", modules.value.length);
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : "删除可复用模块失败。";
  } finally {
    busyId.value = null;
  }
}

onMounted(() => {
  void load();
});
</script>

<template>
  <div class="reusable-module-panel">
    <div class="reusable-module-panel__intro">
      <p>
        Agent 成功应用修改后会自动发现可复用结构。保存后的模块只暴露摘要，
        需要时会按精确版本读取完整结构。
      </p>
      <button type="button" :disabled="loading" @click="load">
        {{ loading ? "刷新中" : "刷新" }}
      </button>
    </div>

    <p v-if="error" class="reusable-module-panel__error" role="alert">
      {{ error }}
    </p>
    <p v-if="loading && !modules.length" class="catalog-empty">
      正在加载可复用模块…
    </p>
    <p v-else-if="!modules.length" class="catalog-empty">
      还没有保存模块。应用一次包含多个节点的 Agent 修改后，
      完成结果中会出现可保存的候选模块。
    </p>

    <div v-else class="reusable-module-list">
      <article
        v-for="module in modules"
        :key="module.id"
        class="reusable-module-card"
        :class="{ 'is-disabled': !module.enabled }"
      >
        <header>
          <div>
            <span>{{ module.category }} / v{{ module.version }}</span>
            <strong>{{ module.title }}</strong>
          </div>
          <button
            type="button"
            :disabled="busyId === module.id"
            @click="toggle(module)"
          >
            {{ module.enabled ? "停用" : "启用" }}
          </button>
        </header>
        <p>{{ module.description }}</p>
        <div class="reusable-module-card__tags">
          <span v-for="tag in module.tags.slice(0, 5)" :key="tag">
            {{ tag }}
          </span>
        </div>
        <dl>
          <div>
            <dt>节点</dt>
            <dd>{{ module.nodeCount }}</dd>
          </div>
          <div>
            <dt>预估 Token</dt>
            <dd>{{ module.estimatedTokens.toLocaleString("zh-CN") }}</dd>
          </div>
          <div>
            <dt>复用次数</dt>
            <dd>{{ module.usageCount }}</dd>
          </div>
        </dl>
        <footer>
          <code>{{ module.id }}</code>
          <div>
            <button
              type="button"
              :disabled="busyId === module.id"
              @click="rename(module)"
            >
              重命名
            </button>
            <button
              type="button"
              :disabled="busyId === module.id"
              @click="remove(module)"
            >
              删除
            </button>
          </div>
        </footer>
      </article>
    </div>
  </div>
</template>
