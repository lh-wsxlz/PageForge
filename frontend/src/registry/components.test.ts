import { describe, expect, it } from "vitest";

import {
  builtinComponentPresets,
  getPresetById,
  isBuiltinPreset,
  removeComponentPreset,
  resetBuiltinPreset,
  upsertComponentPreset,
} from "./components";

describe("component presets", () => {
  it("keeps built-in presets available even after a delete request", () => {
    const preset = builtinComponentPresets[0];

    expect(isBuiltinPreset(preset.id)).toBe(true);
    expect(removeComponentPreset(preset.id)).toBe(false);
    expect(getPresetById(preset.id)?.id).toBe(preset.id);
  });

  it("allows overriding and resetting a built-in preset", () => {
    const preset = builtinComponentPresets[0];
    upsertComponentPreset({
      ...preset,
      title: "临时修改标题",
    });

    expect(getPresetById(preset.id)?.title).toBe("临时修改标题");
    expect(resetBuiltinPreset(preset.id)).toBe(true);
    expect(getPresetById(preset.id)?.title).toBe(preset.title);
  });

  it("removes custom presets without affecting built-in defaults", () => {
    const custom = {
      ...builtinComponentPresets[0],
      id: "preset.custom.test",
      title: "测试预设",
    };
    upsertComponentPreset(custom);

    expect(getPresetById(custom.id)?.title).toBe("测试预设");
    expect(removeComponentPreset(custom.id)).toBe(true);
    expect(getPresetById(custom.id)).toBeUndefined();
    expect(getPresetById(builtinComponentPresets[0].id)).toBeDefined();
  });
});
