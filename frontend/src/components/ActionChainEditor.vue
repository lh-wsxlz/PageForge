<script setup lang="ts">
import { computed, ref } from "vue";

import {
  actionDefinitions,
  actionDefinitionByType,
  actionTypeLabel,
  cloneActions,
  conditionOperatorOptions,
  createDefaultAction,
  expressionSyntaxHint,
  stateModeOptions,
  type ActionDefaultContext,
} from "@/behavior/actions";
import JsonValueField from "@/components/JsonValueField.vue";
import type {
  ActionSpec,
  ActionType,
  ApiOperationSpec,
  ScriptModuleRuntime,
} from "@/types/page";

const MAX_DEPTH = 6;

const props = withDefaults(
  defineProps<{
    modelValue: ActionSpec[];
    scripts?: ScriptModuleRuntime[];
    apiOperations?: ApiOperationSpec[];
    disabled?: boolean;
    depth?: number;
  }>(),
  {
    scripts: () => [],
    apiOperations: () => [],
    disabled: false,
    depth: 0,
  },
);

const emit = defineEmits<{
  "update:modelValue": [actions: ActionSpec[]];
}>();

const newActionType = ref<ActionType>("setState");
const defaultContext = computed<ActionDefaultContext>(() => ({
  scripts: props.scripts,
  apiOperations: props.apiOperations,
}));

function updateActions(next: ActionSpec[]): void {
  emit("update:modelValue", next);
}

function actionAt(index: number): ActionSpec | undefined {
  return props.modelValue[index];
}

function descriptionFor(action: ActionSpec): string {
  return actionDefinitionByType.get(action.type)?.description ?? "";
}

function updateParam(
  index: number,
  key: string,
  value: unknown,
): void {
  const next = cloneActions(props.modelValue);
  const action = next[index];
  if (!action) {
    return;
  }
  if (value === undefined) {
    delete action.params[key];
  } else {
    action.params[key] = value;
  }
  updateActions(next);
}

function updateTextParam(
  index: number,
  key: string,
  event: Event,
  trim = false,
): void {
  const target = event.target as HTMLInputElement;
  const value = trim ? target.value.trim() : target.value;
  updateParam(index, key, value);
}

function changeType(index: number, event: Event): void {
  const type = (event.target as HTMLSelectElement).value as ActionType;
  const next = cloneActions(props.modelValue);
  next[index] = createDefaultAction(type, defaultContext.value);
  updateActions(next);
}

function addAction(): void {
  if (props.disabled || props.depth >= MAX_DEPTH) {
    return;
  }
  updateActions([
    ...cloneActions(props.modelValue),
    createDefaultAction(newActionType.value, defaultContext.value),
  ]);
}

function removeAction(index: number): void {
  updateActions(
    cloneActions(props.modelValue).filter((_, itemIndex) => itemIndex !== index),
  );
}

function duplicateAction(index: number): void {
  const next = cloneActions(props.modelValue);
  const action = next[index];
  if (!action) {
    return;
  }
  next.splice(index + 1, 0, JSON.parse(JSON.stringify(action)));
  updateActions(next);
}

function moveAction(index: number, direction: -1 | 1): void {
  const target = index + direction;
  if (target < 0 || target >= props.modelValue.length) {
    return;
  }
  const next = cloneActions(props.modelValue);
  const [action] = next.splice(index, 1);
  if (!action) {
    return;
  }
  next.splice(target, 0, action);
  updateActions(next);
}

function selectedOperation(action: ActionSpec): string {
  const id = String(action.params.operationId ?? "").trim();
  const version = String(action.params.operationVersion ?? "").trim();
  return id && version ? `${id}@${version}` : "";
}

function selectedOperationSpec(
  action: ActionSpec,
): ApiOperationSpec | undefined {
  return props.apiOperations.find(
    (item) =>
      item.id === String(action.params.operationId ?? "") &&
      item.version === String(action.params.operationVersion ?? ""),
  );
}

function selectOperation(index: number, event: Event): void {
  const value = (event.target as HTMLSelectElement).value;
  const operation = props.apiOperations.find(
    (item) => `${item.id}@${item.version}` === value,
  );
  const next = cloneActions(props.modelValue);
  const action = next[index];
  if (!action) {
    return;
  }
  if (!operation) {
    delete action.params.operationId;
    delete action.params.operationVersion;
  } else {
    action.params.operationId = operation.id;
    action.params.operationVersion = operation.version;
    delete action.params.mock;
    delete action.params.requestId;
  }
  updateActions(next);
}

function selectedScript(action: ActionSpec): string {
  const id = String(action.params.scriptId ?? "").trim();
  const version = String(action.params.scriptVersion ?? "").trim();
  return id && version ? `${id}@${version}` : "";
}

function selectScript(index: number, event: Event): void {
  const value = (event.target as HTMLSelectElement).value;
  const script = props.scripts.find(
    (item) => `${item.id}@${item.version}` === value,
  );
  const next = cloneActions(props.modelValue);
  const action = next[index];
  if (!action) {
    return;
  }
  if (!script) {
    delete action.params.scriptId;
    delete action.params.scriptVersion;
  } else {
    action.params.scriptId = script.id;
    action.params.scriptVersion = script.version;
  }
  updateActions(next);
}

function conditionFor(action: ActionSpec): {
  operator: string;
  left: string;
  right: unknown;
} {
  const candidate = action.params.condition;
  if (candidate && typeof candidate === "object" && !Array.isArray(candidate)) {
    const condition = candidate as Record<string, unknown>;
    return {
      operator: String(condition.operator ?? "truthy"),
      left: String(condition.left ?? ""),
      right: condition.right ?? "",
    };
  }
  return { operator: "truthy", left: "", right: "" };
}

function updateCondition(
  index: number,
  key: "operator" | "left" | "right",
  value: unknown,
): void {
  const action = actionAt(index);
  if (!action) {
    return;
  }
  updateParam(index, "condition", {
    ...conditionFor(action),
    [key]: value,
  });
}

function updateConditionFromInput(
  index: number,
  key: "operator" | "left" | "right",
  event: Event,
): void {
  updateCondition(
    index,
    key,
    (event.target as HTMLInputElement | HTMLSelectElement).value,
  );
}

function nestedActions(action: ActionSpec, key: string): ActionSpec[] {
  const value = action.params[key];
  return Array.isArray(value) ? (value as ActionSpec[]) : [];
}

function hasLegacyMock(action: ActionSpec): boolean {
  return (
    !String(action.params.operationId ?? "").trim() &&
    Boolean(action.params.mock)
  );
}
</script>

<template>
  <div
    class="action-chain"
    :class="{ 'action-chain--nested': depth > 0 }"
  >
    <p v-if="depth > MAX_DEPTH" class="action-chain__limit">
      动作嵌套超过 6 层，请简化逻辑，或把复杂计算移到脚本模块。
    </p>

    <article
      v-for="(action, index) in modelValue"
      :key="`${index}-${action.type}`"
      class="action-card"
      :data-action-type="action.type"
    >
      <header class="action-card__header">
        <span class="action-card__index">{{ index + 1 }}</span>
        <label class="action-type-select">
          <span class="sr-only">动作类型</span>
          <select
            :value="action.type"
            :disabled="disabled"
            @change="changeType(index, $event)"
          >
            <option
              v-for="definition in actionDefinitions"
              :key="definition.type"
              :value="definition.type"
            >
              {{ definition.title }}
            </option>
          </select>
        </label>
        <div class="action-card__tools">
          <button
            type="button"
            :disabled="disabled || index === 0"
            :aria-label="`上移${actionTypeLabel(action.type)}`"
            title="上移"
            @click="moveAction(index, -1)"
          >
            ↑
          </button>
          <button
            type="button"
            :disabled="disabled || index === modelValue.length - 1"
            :aria-label="`下移${actionTypeLabel(action.type)}`"
            title="下移"
            @click="moveAction(index, 1)"
          >
            ↓
          </button>
          <button
            type="button"
            :disabled="disabled"
            aria-label="复制动作"
            title="复制"
            @click="duplicateAction(index)"
          >
            ⧉
          </button>
          <button
            type="button"
            class="action-card__remove"
            :disabled="disabled"
            aria-label="删除动作"
            title="删除"
            @click="removeAction(index)"
          >
            ×
          </button>
        </div>
      </header>

      <p class="action-card__description">
        {{ descriptionFor(action) }}
      </p>

      <div v-if="action.type === 'setState'" class="action-fields">
        <label class="action-field">
          <span>状态路径</span>
          <input
            type="text"
            :value="String(action.params.path ?? '')"
            placeholder="例如 form.username"
            :disabled="disabled"
            @input="updateTextParam(index, 'path', $event, true)"
          />
        </label>
        <label class="action-field">
          <span>更新方式</span>
          <select
            :value="String(action.params.mode ?? 'set')"
            :disabled="disabled"
            @change="
              updateTextParam(index, 'mode', $event, true)
            "
          >
            <option
              v-for="mode in stateModeOptions"
              :key="mode.value"
              :value="mode.value"
            >
              {{ mode.label }}
            </option>
          </select>
        </label>
        <JsonValueField
          v-if="action.params.mode !== 'toggle'"
          class="action-field--wide"
          label="值或表达式"
          placeholder='"普通文本"、0、true、"$state.count"、"$event.target.value"'
          :model-value="action.params.value"
          :disabled="disabled"
          @update:model-value="updateParam(index, 'value', $event)"
        />
        <p class="action-field__hint action-field--wide">
          字符串必须带双引号；以 {{ expressionSyntaxHint }} 开头的字符串会在运行时求值。
        </p>
        <p
          v-if="!String(action.params.path ?? '').trim()"
          class="action-field__error action-field--wide"
        >
          请填写状态路径，例如 form.username 或 query。
        </p>
        <p
          v-else-if="
            action.params.mode !== 'toggle' &&
            action.params.value === undefined
          "
          class="action-field__error action-field--wide"
        >
          请填写要写入的值。
        </p>
      </div>

      <div v-else-if="action.type === 'request'" class="action-fields">
        <label class="action-field action-field--wide">
          <span>接口版本</span>
          <select
            :value="selectedOperation(action)"
            :disabled="disabled"
            @change="selectOperation(index, $event)"
          >
            <option value="">
              {{
                hasLegacyMock(action)
                  ? "旧版模拟请求（可保留兼容）"
                  : "请选择已注册的接口版本"
              }}
            </option>
            <option
              v-for="operation in apiOperations"
              :key="`${operation.id}@${operation.version}`"
              :value="`${operation.id}@${operation.version}`"
            >
              {{ operation.title }} · {{ operation.method }}
              {{ operation.path }} · v{{ operation.version }}
            </option>
          </select>
        </label>
        <p
          v-if="!selectedOperation(action) && !hasLegacyMock(action)"
          class="action-field__error action-field--wide"
        >
          还没有选择接口。请先在“代码与接口”中注册接口，再回来绑定精确版本。
        </p>
        <p
          v-else-if="hasLegacyMock(action)"
          class="action-field__hint action-field--wide"
        >
          当前动作使用旧版 mock 数据。选择上面的正式接口后会自动切换为真实请求。
        </p>
        <template v-else>
          <label class="action-field">
            <span>结果写入</span>
            <input
              type="text"
              :value="String(action.params.resultPath ?? 'requestResult')"
              placeholder="requestResult"
              :disabled="disabled"
              @input="
                updateTextParam(index, 'resultPath', $event, true)
              "
            />
          </label>
          <label class="action-field">
            <span>加载状态</span>
            <input
              type="text"
              :value="String(action.params.loadingPath ?? '')"
              placeholder="loading"
              :disabled="disabled"
              @input="
                updateTextParam(index, 'loadingPath', $event, true)
              "
            />
          </label>
          <label class="action-field">
            <span>错误状态</span>
            <input
              type="text"
              :value="String(action.params.errorPath ?? '')"
              placeholder="errorMessage"
              :disabled="disabled"
              @input="
                updateTextParam(index, 'errorPath', $event, true)
              "
            />
          </label>
          <details class="action-advanced action-field--wide">
            <summary>请求参数与认证</summary>
            <JsonValueField
              label="查询参数"
              placeholder='例如 {"keyword": "$state.query"}'
              :model-value="action.params.query ?? {}"
              :disabled="disabled"
              @update:model-value="updateParam(index, 'query', $event)"
            />
            <JsonValueField
              label="路径参数"
              placeholder='例如 {"id": "$event.row.id"}'
              :model-value="action.params.pathParams ?? {}"
              :disabled="disabled"
              @update:model-value="
                updateParam(index, 'pathParams', $event)
              "
            />
            <JsonValueField
              label="请求正文"
              placeholder='例如 {"username": "$state.username"}'
              :model-value="action.params.body"
              :rows="3"
              :disabled="disabled"
              @update:model-value="updateParam(index, 'body', $event)"
            />
            <JsonValueField
              label="公开请求头"
              placeholder='例如 {"Accept": "application/json"}'
              :model-value="action.params.headers ?? {}"
              :disabled="disabled"
              @update:model-value="
                updateParam(index, 'headers', $event)
              "
            />
            <label
              v-if="
                selectedOperationSpec(action)?.authMode === 'bearer' ||
                action.params.token
              "
              class="action-field action-field--wide"
            >
              <span>Bearer Token 表达式</span>
              <input
                type="text"
                :value="String(action.params.token ?? '')"
                placeholder="$state.authToken"
                :disabled="disabled"
                @input="updateTextParam(index, 'token', $event, true)"
              />
            </label>
          </details>
        </template>
        <JsonValueField
          v-if="hasLegacyMock(action)"
          class="action-field--wide"
          label="旧版模拟配置"
          :model-value="action.params.mock"
          :rows="4"
          :disabled="disabled"
          @update:model-value="updateParam(index, 'mock', $event)"
        />
      </div>

      <div v-else-if="action.type === 'runScript'" class="action-fields">
        <label class="action-field action-field--wide">
          <span>脚本版本</span>
          <select
            :value="selectedScript(action)"
            :disabled="disabled"
            @change="selectScript(index, $event)"
          >
            <option value="">请选择已注册的脚本版本</option>
            <option
              v-for="script in scripts"
              :key="`${script.id}@${script.version}`"
              :value="`${script.id}@${script.version}`"
            >
              {{ script.title }} · v{{ script.version }}
            </option>
          </select>
        </label>
        <p
          v-if="!selectedScript(action)"
          class="action-field__error action-field--wide"
        >
          请先在“代码与接口”中注册脚本，再绑定精确版本。
        </p>
        <JsonValueField
          class="action-field--wide"
          label="输入参数"
          placeholder='例如 {"username": "$state.username"}'
          :model-value="action.params.input ?? {}"
          :rows="3"
          :disabled="disabled"
          @update:model-value="updateParam(index, 'input', $event)"
        />
        <label class="action-field">
          <span>结果写入</span>
          <input
            type="text"
            :value="String(action.params.resultPath ?? 'scriptResult')"
            placeholder="scriptResult"
            :disabled="disabled"
            @input="updateTextParam(index, 'resultPath', $event, true)"
          />
        </label>
        <label class="action-field">
          <span>错误状态</span>
          <input
            type="text"
            :value="String(action.params.errorPath ?? '')"
            placeholder="errorMessage"
            :disabled="disabled"
            @input="updateTextParam(index, 'errorPath', $event, true)"
          />
        </label>
      </div>

      <div v-else-if="action.type === 'navigate'" class="action-fields">
        <label class="action-field action-field--wide">
          <span>目标路径</span>
          <input
            type="text"
            :value="String(action.params.to ?? action.params.path ?? '')"
            placeholder="/orders 或 /pages/products"
            :disabled="disabled"
            @input="updateTextParam(index, 'to', $event, true)"
          />
        </label>
        <p
          v-if="
            !String(
              action.params.to ?? action.params.path ?? '',
            ).trim()
          "
          class="action-field__error action-field--wide"
        >
          请填写目标路径。
        </p>
      </div>

      <div v-else-if="action.type === 'showToast'" class="action-fields">
        <label class="action-field action-field--wide">
          <span>提示内容</span>
          <input
            type="text"
            :value="String(action.params.message ?? '')"
            placeholder="保存成功，或 $state.message"
            :disabled="disabled"
            @input="updateTextParam(index, 'message', $event)"
          />
        </label>
      </div>

      <div v-else-if="action.type === 'openModal'" class="action-fields">
        <label class="action-field">
          <span>弹窗标题</span>
          <input
            type="text"
            :value="String(action.params.title ?? '')"
            placeholder="提示"
            :disabled="disabled"
            @input="updateTextParam(index, 'title', $event)"
          />
        </label>
        <label class="action-field action-field--wide">
          <span>弹窗内容</span>
          <input
            type="text"
            :value="String(action.params.message ?? '')"
            placeholder="请输入完整信息"
            :disabled="disabled"
            @input="updateTextParam(index, 'message', $event)"
          />
        </label>
      </div>

      <div v-else-if="action.type === 'sequence'" class="action-branch">
        <span class="action-branch__label">按顺序执行</span>
        <ActionChainEditor
          :model-value="nestedActions(action, 'actions')"
          :scripts="scripts"
          :api-operations="apiOperations"
          :disabled="disabled"
          :depth="depth + 1"
          @update:model-value="updateParam(index, 'actions', $event)"
        />
      </div>

      <div v-else-if="action.type === 'condition'" class="condition-editor">
        <div class="action-fields">
          <label class="action-field">
            <span>判断方式</span>
            <select
              :value="conditionFor(action).operator"
              :disabled="disabled"
              @change="
                updateConditionFromInput(index, 'operator', $event)
              "
            >
              <option
                v-for="operator in conditionOperatorOptions"
                :key="operator.value"
                :value="operator.value"
              >
                {{ operator.label }}
              </option>
            </select>
          </label>
          <label class="action-field">
            <span>左侧表达式</span>
            <input
              type="text"
              :value="conditionFor(action).left"
              placeholder="$state.loading"
              :disabled="disabled"
              @input="
                updateConditionFromInput(index, 'left', $event)
              "
            />
          </label>
          <label
            v-if="
              !['truthy', 'falsy'].includes(
                conditionFor(action).operator,
              )
            "
            class="action-field"
          >
            <span>右侧值</span>
            <input
              type="text"
              :value="String(conditionFor(action).right ?? '')"
              placeholder="$state.expected 或 true"
              :disabled="disabled"
              @input="
                updateConditionFromInput(index, 'right', $event)
              "
            />
          </label>
        </div>
        <p
          v-if="!conditionFor(action).left.trim()"
          class="action-field__error"
        >
          请填写左侧表达式，例如 $state.query 或 $event.row.id。
        </p>
        <div class="condition-branch">
          <span class="action-branch__label">条件成立</span>
          <ActionChainEditor
            :model-value="nestedActions(action, 'then')"
            :scripts="scripts"
            :api-operations="apiOperations"
            :disabled="disabled"
            :depth="depth + 1"
            @update:model-value="updateParam(index, 'then', $event)"
          />
        </div>
        <div class="condition-branch">
          <span class="action-branch__label">否则</span>
          <ActionChainEditor
            :model-value="nestedActions(action, 'else')"
            :scripts="scripts"
            :api-operations="apiOperations"
            :disabled="disabled"
            :depth="depth + 1"
            @update:model-value="updateParam(index, 'else', $event)"
          />
        </div>
      </div>
    </article>

    <p v-if="modelValue.length === 0" class="action-chain__empty">
      还没有动作。添加后可以选择状态、接口、脚本或页面操作。
    </p>

    <div v-if="!disabled && depth < MAX_DEPTH" class="action-chain__add">
      <select v-model="newActionType" aria-label="要添加的动作类型">
        <option
          v-for="definition in actionDefinitions"
          :key="definition.type"
          :value="definition.type"
        >
          {{ definition.title }}
        </option>
      </select>
      <button type="button" @click="addAction">
        + 添加动作
      </button>
    </div>
    <p v-else-if="depth >= MAX_DEPTH" class="action-chain__limit">
      已达到最大嵌套层级。
    </p>
  </div>
</template>
