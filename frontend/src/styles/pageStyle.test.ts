import { describe, expect, it } from "vitest";

import {
  mergeStructuredStyles,
  structuredStyleToCss,
} from "./pageStyle";

describe("structured page styles", () => {
  it("converts structured visual properties to CSS", () => {
    const css = structuredStyleToCss({
      background: { color: "#ffffff" },
      border: {
        width: "1px",
        style: "solid",
        color: "#d8dee8",
        radius: "16px",
        bottom: "2px solid #2455e6",
      },
      shadow: { preset: "md" },
      spacing: {
        padding: { top: "16px", right: "20px" },
        gap: "12px",
      },
      typography: {
        color: "#172026",
        fontSize: "18px",
        fontWeight: 600,
      },
      size: { minWidth: "240px" },
      layout: {
        justify: "between",
        align: "center",
        display: "grid",
        gridColumns: "repeat(2, minmax(0, 1fr))",
        flex: "1",
      },
      opacity: 0.92,
      animation: {
        preset: "slide",
        durationMs: 240,
        delayMs: 40,
      },
    });

    expect(css).toMatchObject({
      backgroundColor: "#ffffff",
      border: "1px solid #d8dee8",
      borderBottom: "2px solid #2455e6",
      borderRadius: "16px",
      paddingTop: "16px",
      paddingRight: "20px",
      gap: "12px",
      color: "#172026",
      fontSize: "18px",
      fontWeight: 600,
      minWidth: "240px",
      justifyContent: "space-between",
      alignItems: "center",
      display: "grid",
      gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
      flex: "1",
      opacity: 0.92,
      animationName: "node-slide-in",
      animationDuration: "240ms",
      animationDelay: "40ms",
    });
  });

  it("merges preset style and instance overrides", () => {
    const merged = mergeStructuredStyles(
      {
        background: { color: "#ffffff" },
        spacing: {
          padding: { top: "16px", bottom: "16px" },
        },
      },
      {
        background: { color: "#f8fafc" },
        spacing: {
          padding: { bottom: "24px" },
        },
      },
    );

    expect(merged).toEqual({
      background: { color: "#f8fafc" },
      spacing: {
        padding: { top: "16px", bottom: "24px" },
      },
    });
  });
});
