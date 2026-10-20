import { describe, expect, it, vi, beforeEach } from "vitest";
import {
  ApiError,
  buildDziUrl,
  fetchAboutData,
  fetchAttentionCells,
  fetchAttentionSummary,
  fetchModelCard,
  fetchScreening,
  fetchSlides,
  heatmapPngUrl,
  overviewUrl,
  patchImageUrl,
} from "./api";
import type {
  AboutData,
  AttentionCells,
  AttentionSummary,
  ModelCardView,
  ScreeningResponse,
} from "./api";

describe("api", () => {
  describe("buildDziUrl", () => {
    it("builds a DZI URL under /api", () => {
      expect(buildDziUrl("slide_abc")).toBe("/api/slides/slide_abc/slide.dzi");
    });
    it("encodes the slide id", () => {
      expect(buildDziUrl("slide_a/b")).toBe("/api/slides/slide_a%2Fb/slide.dzi");
    });
  });

  describe("fetchSlides", () => {
    beforeEach(() => vi.restoreAllMocks());

    it("returns slides on 200", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          status: 200,
          json: async () => [
            { slide_id: "slide_1", display_name: "a", file_size_bytes: 10, status: "ready" },
          ],
        }),
      );
      const slides = await fetchSlides();
      expect(slides).toHaveLength(1);
      expect(slides[0].slide_id).toBe("slide_1");
    });

    it("throws ApiError on non-ok with structured body", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: false,
          status: 404,
          json: async () => ({ error: { code: "slide_not_found", detail: "Unknown." } }),
        }),
      );
      await expect(fetchSlides()).rejects.toThrow(ApiError);
    });
  });
});

describe("Phase 10 contracts", () => {
  const ID = "inf_0123456789abcdef";

  function stubJson(body: unknown) {
    const fetchMock = vi.fn(async (_url: string) => ({ ok: true, status: 200, json: async () => body }) as Response);
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  beforeEach(() => vi.unstubAllGlobals());

  it("screening/summary/cells URLs", async () => {
    const fetchMock = stubJson({});
    await fetchScreening(ID, "vi");
    await fetchAttentionSummary(ID);
    await fetchAttentionSummary(ID, { k: 12, bottom: 0 });
    await fetchAttentionCells(ID, "contribution:LUAD");
    await fetchModelCard("m");
    await fetchModelCard("a/b");
    await fetchAboutData();
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "/api/inference/inf_0123456789abcdef/screening?lang=vi",
      "/api/inference/inf_0123456789abcdef/attention/summary?k=8&bottom=4",
      "/api/inference/inf_0123456789abcdef/attention/summary?k=12&bottom=0",
      "/api/inference/inf_0123456789abcdef/attention/cells?layer=contribution%3ALUAD",
      "/api/models/m/card",
      "/api/models/a%2Fb/card",
      "/api/about/data",
    ]);
  });

  it("image URL builders", () => {
    expect(heatmapPngUrl(ID, { layer: "attention", norm: "rank", topPct: 10 })).toBe(
      "/api/inference/inf_0123456789abcdef/heatmap.png?layer=attention&norm=rank&top_pct=10",
    );
    expect(heatmapPngUrl(ID)).toBe(
      "/api/inference/inf_0123456789abcdef/heatmap.png?layer=attention&norm=rank&top_pct=100",
    );
    expect(heatmapPngUrl(ID, { layer: "contribution:LUSC", norm: "linear" })).toBe(
      "/api/inference/inf_0123456789abcdef/heatmap.png?layer=contribution%3ALUSC&norm=linear&top_pct=100",
    );
    expect(overviewUrl(ID)).toBe("/api/inference/inf_0123456789abcdef/overview.jpg?variant=original&max_size=1024");
    expect(overviewUrl(ID, { variant: "heatmap", maxSize: 512, topPct: 20 })).toBe(
      "/api/inference/inf_0123456789abcdef/overview.jpg?variant=heatmap&max_size=512&layer=attention&norm=rank&top_pct=20",
    );
    expect(patchImageUrl(ID, 3, 128)).toBe("/api/inference/inf_0123456789abcdef/patches/3/image?size=128");
    expect(patchImageUrl(ID, 0)).toBe("/api/inference/inf_0123456789abcdef/patches/0/image?size=128");
  });

  it("invalid inference id rejected without fetch", async () => {
    const fetchMock = stubJson({});
    for (const bad of ["../x", "inf_ZZ", "", "inf_0123456789ABCDEF", "inf_0123456789abcdef/x", "inf_0123456789abcdef0"]) {
      const calls: Array<() => Promise<unknown>> = [
        () => fetchScreening(bad, "en"),
        () => fetchAttentionSummary(bad),
        () => fetchAttentionCells(bad, "attention"),
      ];
      for (const call of calls) {
        await expect(call()).rejects.toMatchObject({ name: "ApiError", code: "invalid_id", status: 0 });
      }
      const builders: Array<() => string> = [
        () => heatmapPngUrl(bad),
        () => overviewUrl(bad),
        () => patchImageUrl(bad, 1),
      ];
      for (const build of builders) {
        expect(build).toThrow(ApiError);
        try {
          build();
        } catch (error) {
          expect(error).toMatchObject({ code: "invalid_id", status: 0 });
        }
      }
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("patch index must be a non-negative integer", () => {
    for (const bad of [-1, 1.5, Number.NaN]) {
      expect(() => patchImageUrl(ID, bad)).toThrow(ApiError);
    }
  });

  it("contract fixtures type-check", async () => {
    const summary: AttentionSummary = {
      schema_version: "attention-summary/1",
      inference_id: ID,
      slide_id: "slide_0123456789abcdef",
      pipeline_version: "1.0.0",
      patch_count: 4524,
      grid: {
        origin_x: 2560,
        origin_y: 1024,
        cell_w: 256,
        cell_h: 256,
        cols: 164,
        rows: 118,
        level0_width: 46000,
        level0_height: 32914,
        footprint_w: 256,
        footprint_h: 256,
        overlap: false,
      },
      layers: ["attention", "contribution:LUAD"],
      has_class_contribution: true,
      stats: {
        n: 4524,
        effective_patches: 812.5,
        effective_fraction: 0.18,
        top10_mass: 0.31,
        max_attention: 0.004,
        uniform_attention: 0.00022,
        near_uniform: false,
      },
      top_k: [
        {
          rank: 1,
          patch_index: 0,
          patch_id: "p000123",
          x_level0: 2560,
          y_level0: 1024,
          width_level0: 256,
          height_level0: 256,
          attention: 0.004,
          rank_pct: 0.02,
        },
      ],
      bottom_k: [],
      contribution_top: { LUAD: [], LUSC: [] },
      legend: {
        attention: { cmap: "viridis", stops: ["#440154", "#fde725"], norm: "rank" },
        contribution: { cmap: "puor", stops: ["#b35806", "#542788"], norm: "symmetric_linear" },
      },
      renderer_version: "heatmap-1.0.0",
      synthetic: false,
    };
    const cells: AttentionCells = {
      schema_version: "attention-cells/1",
      layer: "attention",
      n: 2,
      cols: 164,
      rows: 118,
      cell: [10, 11],
      rank: [2, 1],
      value: [0.001, 0.002],
    };
    const calibrated: ScreeningResponse = {
      schema_version: "screening/1",
      inference_id: ID,
      slide_id: "slide_0123456789abcdef",
      model_id: "tcga_nsclc_v0_abmil_resnet50trunc_v1",
      language: "en",
      synthetic: false,
      honesty_level: "TRAINED-ON-REAL",
      prediction: {
        predicted_class: "LUAD",
        class_names: ["LUAD", "LUSC"],
        class_display_names: { LUAD: "Lung adenocarcinoma (LUAD)", LUSC: "Lung squamous cell carcinoma (LUSC)" },
        class_display_unverified: false,
        confidence: { LUAD: 0.874, LUSC: 0.126 },
        predicted_confidence: 0.874,
        confidence_kind: "calibrated",
        raw_probabilities: { LUAD: 0.9, LUSC: 0.1 },
        calibration: { method: "temperature", temperature: 1.3, source: "checkpoint" },
        band: null,
      },
      scope_text: "This model only distinguishes LUAD and LUSC.",
      scope_source: "safety_texts:scope_note",
      texts_version: "texts-0.1.0",
      texts_sha256: "0".repeat(64),
      model_card: {
        available: true,
        reason: null,
        summary: {
          model_version: "1.0.0",
          architecture_description: "frozen encoder, gated ABMIL",
          encoders: [{ encoder_id: "resnet50_trunc_imagenet", license: "BSD-3-Clause", note: "ImageNet-pretrained" }],
          held_out_test_text: "Held-out test: not yet evaluated",
          cv_roc_auc: { mean: 0.739, ci95: [0.624, 0.855], label: "model-selection estimate" },
          calibration_method: "temperature",
        },
      },
      heatmap: {
        available: true,
        reason: null,
        has_class_contribution: false,
        layers: ["attention"],
        patch_count: 4524,
      },
      pipeline_version: "1.0.0",
      disclaimer: "Research software output.",
    };
    const uncalibrated: ScreeningResponse = {
      ...calibrated,
      language: "vi",
      honesty_level: null,
      prediction: {
        ...calibrated.prediction,
        confidence_kind: "uncalibrated",
        raw_probabilities: null,
        calibration: null,
      },
      model_card: { available: false, reason: "model_card_not_found", summary: null },
      heatmap: { available: false, reason: "no_attention" },
    };
    const card: ModelCardView = {
      schema_version: "model-card-view/1",
      model_id: "tcga_nsclc_v0_abmil_resnet50trunc_v1",
      model_version: "1.0.0",
      created_at: "2026-01-01T00:00:00Z",
      weights_sha256_prefix: "aaaaaaaaaaaa",
      variant: "V0",
      architecture: { name: "abmil", description: "frozen encoder, gated ABMIL" },
      encoders: [
        {
          encoder_id: "resnet50_trunc_imagenet",
          encoder_version: "1.0.0",
          license: "BSD-3-Clause",
          category: "ImageNet-pretrained engineering baseline",
          note: "ImageNet-pretrained, not a pathology foundation model",
        },
      ],
      task: {
        task_id: "tcga_nsclc_luad_lusc",
        task_name: "NSCLC histological subtype",
        class_names: ["LUAD", "LUSC"],
        class_display_names: {
          LUAD: { en: "Lung adenocarcinoma (LUAD)", vi: "Ung thu bieu mo tuyen phoi (LUAD)" },
          LUSC: { en: "Lung squamous cell carcinoma (LUSC)", vi: "Ung thu bieu mo te bao vay phoi (LUSC)" },
        },
        vi_status: "UNVERIFIED",
        scope_statement: { en: "This model only distinguishes LUAD from LUSC.", vi: null },
      },
      training_data: {
        dataset: "tcga_nsclc_luad_lusc_v1",
        source: "NCI GDC",
        gdc_data_release: "46.0",
        label_source: "GDC metadata",
        n_patients: { LUAD: 75, LUSC: 75 },
        n_slides: null,
        n_institutions: 28,
      },
      protocol: { cv: { n_folds: 5 } },
      metrics: {
        cv: { roc_auc: { mean: 0.739 } },
        held_out_test: { status: "not_yet_evaluated", text: "Held-out test: not yet evaluated", test_access_count: 0 },
      },
      cv_estimate: { metric: "roc_auc", mean: 0.739, ci95: [0.624, 0.855], label: "model-selection estimate" },
      calibration: { method: "temperature", temperature: 1.2, qualification: "approximation" },
      bias_checks: null,
      honesty_level: "TRAINED-ON-REAL",
      honesty_note: "CV model-selection estimate; held-out test not yet evaluated",
      limitations: ["TCGA is a public research cohort, not a screening population."],
      provenance: {
        git_commit: "0000000",
        git_dirty: true,
        cv_run_id: "cv",
        refit_run_id: "refit",
        task_config_sha256: "a".repeat(64),
      },
    };
    const about: AboutData = { schema_version: "about-data/1", acknowledgement: "ack", gdc_citation: "cite" };

    stubJson(summary);
    await expect(fetchAttentionSummary(ID)).resolves.toEqual(summary);
    stubJson(cells);
    await expect(fetchAttentionCells(ID, "attention")).resolves.toEqual(cells);
    stubJson(calibrated);
    await expect(fetchScreening(ID, "en")).resolves.toEqual(calibrated);
    stubJson(uncalibrated);
    await expect(fetchScreening(ID, "vi")).resolves.toEqual(uncalibrated);
    stubJson(card);
    await expect(fetchModelCard("m")).resolves.toEqual(card);
    expect(card.training_data?.n_slides).toBeNull();
    stubJson(about);
    await expect(fetchAboutData()).resolves.toEqual(about);
  });
});
