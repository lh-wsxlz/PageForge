import type {
  AnimationPreset,
  ShadowPreset,
  StructuredStyle,
} from "@/types/page";

export type CssStyleMap = Record<string, string | number>;

const shadowPresets: Record<Exclude<ShadowPreset, "none">, string> = {
  xs: "0 1px 2px rgba(23, 32, 38, 0.06)",
  sm: "0 3px 10px rgba(23, 32, 38, 0.08)",
  md: "0 10px 28px rgba(23, 32, 38, 0.12)",
  lg: "0 18px 48px rgba(23, 32, 38, 0.16)",
  xl: "0 28px 70px rgba(23, 32, 38, 0.22)",
};

const animationNames: Record<Exclude<AnimationPreset, "none">, string> = {
  fade: "node-fade-in",
  slide: "node-slide-in",
  scale: "node-scale-in",
};

const alignmentValues: Record<string, string> = {
  start: "flex-start",
  center: "center",
  end: "flex-end",
  stretch: "stretch",
};

const justificationValues: Record<string, string> = {
  start: "flex-start",
  center: "center",
  end: "flex-end",
  between: "space-between",
  around: "space-around",
  evenly: "space-evenly",
};

function mergeObjects<T>(left: T, right: T): T {
  if (
    !left ||
    !right ||
    typeof left !== "object" ||
    typeof right !== "object" ||
    Array.isArray(left) ||
    Array.isArray(right)
  ) {
    return right ?? left;
  }

  const result: Record<string, unknown> = {
    ...(left as Record<string, unknown>),
  };
  for (const [key, value] of Object.entries(
    right as Record<string, unknown>,
  )) {
    if (value !== undefined) {
      result[key] = mergeObjects(result[key], value);
    }
  }
  return result as T;
}

export function mergeStructuredStyles(
  ...styles: Array<StructuredStyle | undefined>
): StructuredStyle {
  return styles.reduce<StructuredStyle>(
    (result, style) => (style ? mergeObjects(result, style) : result),
    {},
  );
}

export function structuredStyleToCss(
  style: StructuredStyle | undefined,
): CssStyleMap {
  if (!style) {
    return {};
  }

  const css: CssStyleMap = {};

  if (style.background?.color) {
    css.backgroundColor = style.background.color;
  }

  if (style.border) {
    const border = style.border;
    if (border.width || border.style || border.color) {
      css.border = [
        border.width ?? "1px",
        border.style ?? "solid",
        border.color ?? "currentColor",
      ].join(" ");
    }
    if (border.radius) {
      css.borderRadius = border.radius;
    }
    if (border.top) {
      css.borderTop = border.top;
    }
    if (border.right) {
      css.borderRight = border.right;
    }
    if (border.bottom) {
      css.borderBottom = border.bottom;
    }
    if (border.left) {
      css.borderLeft = border.left;
    }
  }

  if (style.shadow) {
    const shadow = style.shadow;
    if (shadow.preset === "none") {
      css.boxShadow = "none";
    } else if (shadow.preset) {
      css.boxShadow = shadowPresets[shadow.preset];
    } else if (
      shadow.x ||
      shadow.y ||
      shadow.blur ||
      shadow.spread ||
      shadow.color
    ) {
      css.boxShadow = [
        shadow.inset ? "inset" : "",
        shadow.x ?? "0",
        shadow.y ?? "8px",
        shadow.blur ?? "24px",
        shadow.spread ?? "0",
        shadow.color ?? "rgba(23, 32, 38, 0.12)",
      ]
        .filter(Boolean)
        .join(" ");
    }
  }

  for (const [edgeName, values] of [
    ["margin", style.spacing?.margin],
    ["padding", style.spacing?.padding],
  ] as const) {
    if (!values) {
      continue;
    }
    if (values.top) {
      css[`${edgeName}Top`] = values.top;
    }
    if (values.right) {
      css[`${edgeName}Right`] = values.right;
    }
    if (values.bottom) {
      css[`${edgeName}Bottom`] = values.bottom;
    }
    if (values.left) {
      css[`${edgeName}Left`] = values.left;
    }
  }
  if (style.spacing?.gap) {
    css.gap = style.spacing.gap;
  }

  if (style.typography) {
    const typography = style.typography;
    if (typography.color) {
      css.color = typography.color;
    }
    if (typography.fontFamily) {
      css.fontFamily = typography.fontFamily;
    }
    if (typography.fontSize) {
      css.fontSize = typography.fontSize;
    }
    if (typography.fontWeight !== undefined) {
      css.fontWeight = typography.fontWeight;
    }
    if (typography.lineHeight) {
      css.lineHeight = typography.lineHeight;
    }
    if (typography.letterSpacing) {
      css.letterSpacing = typography.letterSpacing;
    }
    if (typography.align) {
      css.textAlign = typography.align;
    }
  }

  if (style.size) {
    for (const key of [
      "width",
      "minWidth",
      "maxWidth",
      "height",
      "minHeight",
      "maxHeight",
      "aspectRatio",
    ] as const) {
      if (style.size[key]) {
        css[key] = style.size[key];
      }
    }
  }

  if (style.layout) {
    const layout = style.layout;
    for (const key of [
      "display",
      "flex",
      "position",
      "top",
      "right",
      "bottom",
      "left",
      "zIndex",
      "overflow",
    ] as const) {
      if (layout[key] !== undefined) {
        css[key] = layout[key];
      }
    }
    if (layout.direction) {
      css.flexDirection = layout.direction;
    }
    if (layout.basis) {
      css.flexBasis = layout.basis;
    }
    if (layout.wrap) {
      css.flexWrap = layout.wrap;
    }
    if (layout.gridColumns) {
      css.gridTemplateColumns = layout.gridColumns;
    }
    if (layout.align) {
      css.alignItems = alignmentValues[layout.align];
    }
    if (layout.justify) {
      css.justifyContent = justificationValues[layout.justify];
    }
    if (layout.grow !== undefined) {
      css.flexGrow = layout.grow;
    }
    if (layout.shrink !== undefined) {
      css.flexShrink = layout.shrink;
    }
  }

  if (style.opacity !== undefined) {
    css.opacity = style.opacity;
  }

  if (style.animation?.preset && style.animation.preset !== "none") {
    css.animationName = animationNames[style.animation.preset];
    css.animationDuration = `${style.animation.durationMs ?? 180}ms`;
    css.animationDelay = `${style.animation.delayMs ?? 0}ms`;
    css.animationTimingFunction = style.animation.easing ?? "ease-out";
    css.animationIterationCount = style.animation.iterationCount ?? 1;
    css.animationFillMode = "both";
  }

  return css;
}
