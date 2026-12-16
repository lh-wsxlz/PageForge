import { computed, ref } from "vue";

import type { DesignTokenAsset } from "@/types/page";

const STORAGE_KEY = "pageforge.design-tokens.v1";

const defaultTokens: DesignTokenAsset[] = [
  {
    id: "color.primary",
    label: "品牌主色",
    category: "color",
    value: "#2455e6",
    version: 1,
  },
  {
    id: "color.text",
    label: "正文颜色",
    category: "color",
    value: "#172026",
    version: 1,
  },
  {
    id: "color.surface",
    label: "卡片背景",
    category: "color",
    value: "#ffffff",
    version: 1,
  },
  {
    id: "color.muted",
    label: "辅助文字",
    category: "color",
    value: "#667780",
    version: 1,
  },
  {
    id: "radius.card",
    label: "卡片圆角",
    category: "radius",
    value: "18px",
    version: 1,
  },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function loadTokens(): DesignTokenAsset[] {
  if (typeof localStorage === "undefined") {
    return clone(defaultTokens);
  }
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) {
      return clone(defaultTokens);
    }
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? (parsed as DesignTokenAsset[])
      : clone(defaultTokens);
  } catch {
    return clone(defaultTokens);
  }
}

export function hasStoredDesignTokens(): boolean {
  return (
    typeof localStorage !== "undefined" &&
    localStorage.getItem(STORAGE_KEY) !== null
  );
}

export const designTokens = ref<DesignTokenAsset[]>(loadTokens());
export const designTokenCategories = computed(() => [
  ...new Set(designTokens.value.map((token) => token.category)),
]);

export function designTokenCssVariable(tokenId: string): string {
  return `--pf-${tokenId.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
}

export function designTokenReference(tokenId: string): string {
  return `var(${designTokenCssVariable(tokenId)})`;
}

export const designTokenCssVariables = computed<Record<string, string>>(() =>
  Object.fromEntries(
    designTokens.value.map((token) => [
      designTokenCssVariable(token.id),
      token.value,
    ]),
  ),
);

function persist(): void {
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(designTokens.value));
  }
}

export function hydrateDesignTokens(tokens: DesignTokenAsset[]): void {
  designTokens.value = clone(tokens.length ? tokens : defaultTokens);
  persist();
}

export function upsertDesignToken(token: DesignTokenAsset): void {
  designTokens.value = [
    token,
    ...designTokens.value.filter((item) => item.id !== token.id),
  ];
  persist();
}

export function removeDesignToken(tokenId: string): void {
  designTokens.value = designTokens.value.filter(
    (token) => token.id !== tokenId,
  );
  persist();
}
