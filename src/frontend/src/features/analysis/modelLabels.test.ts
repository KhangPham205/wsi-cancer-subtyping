import { describe, expect, it } from "vitest";
import type { ModelInfo } from "../../services/api";
import { modelLabel, modelShortId } from "./modelLabels";

function model(overrides: Partial<ModelInfo> = {}): ModelInfo {
  return { model_id: "tcga_nsclc_v0_abmil_resnet50trunc_v1", status: "available", class_names: [], ...overrides };
}

describe("modelLabels", () => {
  it("prefers the backend display label and variant", () => {
    const m = model({ display_label: "V4 · ConvNeXt V2-Tiny + Swin-T (deployed)", variant_id: "V4" });
    expect(modelLabel(m)).toBe("V4 · ConvNeXt V2-Tiny + Swin-T (deployed)");
    expect(modelShortId(m)).toBe("V4");
  });

  it("falls back to the raw model id without inventing a label", () => {
    const m = model({ display_label: null, variant_id: null });
    expect(modelLabel(m)).toBe("tcga_nsclc_v0_abmil_resnet50trunc_v1");
    expect(modelShortId(m)).toBe("tcga_nsclc_v0_abmil_resnet50trunc_v1");
  });

  it("falls back when the backend predates the fields", () => {
    const m = model();
    expect(modelLabel(m)).toBe(m.model_id);
    expect(modelShortId(m)).toBe(m.model_id);
  });
});
