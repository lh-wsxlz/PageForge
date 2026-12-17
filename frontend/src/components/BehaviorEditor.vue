<script setup lang="ts">
import { computed, ref, watch } from "vue";

import ActionChainEditor from "@/components/ActionChainEditor.vue";
import { countActions } from "@/behavior/actions";
import type {
  ActionSpec,
  ApiOperationSpec,
  ScriptModuleRuntime,
} from "@/types/page";

export interface ConfiguredEvent {
  eventName: string;
  actions: ActionSpec[];
}

const props = withDefaults(
  defineProps<{
    events: ConfiguredEvent[];
    supportedEvents: string[];
    scripts?: ScriptModuleRuntime[];
    apiOperations?: ApiOperationSpec[];
    disabled?: boolean;
  }>(),
  {
    scripts: () => [],
    apiOperations: () => [],
    disabled: false,
  },
);

const emit = defineEmits<{
  setEvent: [eventName: string, actions: ActionSpec[], label: string];
  removeEvent: [eventName: string];
}>();

const newEventName = ref("");

const eventLabels: Record<string, string> = {
  click: "点击",
  change: "值变化",
  focus: "获得焦点",
  blur: "失去焦点",
  rowClick: "行点击",
  load: "加载完成",
  error: "加载失败",
};

const configuredNames = computed(
  () => new Set(props.events.map((event) => event.eventName)),
);
const availableEvents = computed(() =>
  props.supportedEvents.filter(
    (eventName) => !configuredNames.value.has(eventName),
  ),
);
const sortedSupportedEvents = computed(() =>
  [...new Set(props.supportedEvents)].sort(),
);

watch(
  availableEvents,
  (events) => {
    if (!events.includes(newEventName.value)) {
      newEventName.value = events[0] ?? "";
    }
  },
  { immediate: true },
);

function labelFor(eventName: string): string {
  return eventLabels[eventName] ?? eventName;
}

function addEvent(): void {
  const eventName = newEventName.value;
  if (!eventName || props.disabled) {
    return;
  }
  emit("setEvent", eventName, [], `添加事件：${labelFor(eventName)}`);
}

function updateEvent(
  eventName: string,
  actions: ActionSpec[],
): void {
  emit("setEvent", eventName, actions, "编辑事件动作");
}
</script>

<template>
  <div class="behavior-editor">
    <p class="behavior-editor__intro">
      动作按从上到下的顺序执行。接口和脚本固定引用精确版本，并通过“结果写入”保存到页面状态，后续动作可用 $state.路径 读取。
    </p>

    <div
      v-if="!disabled"
      class="behavior-event-add"
      :class="{ 'behavior-event-add--empty': availableEvents.length === 0 }"
    >
      <label>
        <span>添加事件触发器</span>
        <select
          v-model="newEventName"
          :disabled="availableEvents.length === 0"
        >
          <option
            v-if="availableEvents.length === 0"
            value=""
          >
            没有可添加的事件
          </option>
          <option
            v-for="eventName in availableEvents"
            :key="eventName"
            :value="eventName"
          >
            {{ labelFor(eventName) }} · {{ eventName }}
          </option>
        </select>
      </label>
      <button
        type="button"
        :disabled="!newEventName"
        @click="addEvent"
      >
        添加事件
      </button>
    </div>

    <article
      v-for="event in events"
      :key="event.eventName"
      class="behavior-event"
    >
      <header class="behavior-event__header">
        <div>
          <span class="behavior-event__dot" aria-hidden="true"></span>
          <strong>{{ labelFor(event.eventName) }}</strong>
          <code>{{ event.eventName }}</code>
          <span class="behavior-event__count">
            {{ countActions(event.actions) }} 个动作
          </span>
          <span
            v-if="!sortedSupportedEvents.includes(event.eventName)"
            class="behavior-event__warning"
          >
            当前组件未声明此事件
          </span>
        </div>
        <button
          type="button"
          :disabled="disabled"
          aria-label="删除事件绑定"
          title="删除整个事件绑定"
          @click="emit('removeEvent', event.eventName)"
        >
          删除事件
        </button>
      </header>

      <ActionChainEditor
        :model-value="event.actions"
        :scripts="scripts"
        :api-operations="apiOperations"
        :disabled="disabled"
        @update:model-value="updateEvent(event.eventName, $event)"
      />
    </article>

    <div
      v-if="events.length === 0"
      class="behavior-editor__empty"
    >
      <strong>还没有事件动作</strong>
      <p v-if="supportedEvents.length">
        从上方选择组件支持的触发事件，再添加状态、接口或脚本动作。
      </p>
      <p v-else>
        当前组件没有声明可触发事件。按钮、输入框、表格和图片组件支持事件。
      </p>
    </div>
  </div>
</template>
