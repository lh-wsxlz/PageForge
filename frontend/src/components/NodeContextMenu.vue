<script setup lang="ts">
import { nextTick, onMounted, ref } from "vue";

const props = defineProps<{
  x: number;
  y: number;
  nodeTitle: string;
  canMoveUp: boolean;
  canMoveDown: boolean;
  canDuplicate: boolean;
  canCreatePreset: boolean;
  canDelete: boolean;
}>();

const emit = defineEmits<{
  modify: [];
  createPreset: [];
  moveUp: [];
  moveDown: [];
  duplicate: [];
  remove: [];
}>();

const firstButton = ref<HTMLButtonElement | null>(null);

onMounted(() => {
  void nextTick(() => firstButton.value?.focus());
});
</script>

<template>
  <Teleport to="body">
    <div
      class="node-context-menu"
      role="menu"
      :aria-label="`${nodeTitle}的节点操作`"
      :style="{ left: `${x}px`, top: `${y}px` }"
      @pointerdown.stop
      @contextmenu.prevent
    >
      <div class="node-context-menu__title">{{ nodeTitle }}</div>
      <button
        ref="firstButton"
        type="button"
        role="menuitem"
        @click="emit('modify')"
      >
        让 Agent 修改
      </button>
      <button
        type="button"
        role="menuitem"
        :disabled="!canCreatePreset"
        @click="emit('createPreset')"
      >
        保存为预设
      </button>
      <button
        type="button"
        role="menuitem"
        :disabled="!canMoveUp"
        @click="emit('moveUp')"
      >
        上移一层
      </button>
      <button
        type="button"
        role="menuitem"
        :disabled="!canMoveDown"
        @click="emit('moveDown')"
      >
        下移一层
      </button>
      <button
        type="button"
        role="menuitem"
        :disabled="!canDuplicate"
        @click="emit('duplicate')"
      >
        复制节点
      </button>
      <button
        class="node-context-menu__danger"
        type="button"
        role="menuitem"
        :disabled="!canDelete"
        @click="emit('remove')"
      >
        删除节点
      </button>
    </div>
  </Teleport>
</template>

