import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import fixture from "../../../ai/tests/fixtures/confidence_format_cases.json";
import { en } from "./en";
import { formatPercent } from "./format";
import { LanguageReviewNotice } from "./LanguageReviewNotice";
import { LanguageToggle } from "./LanguageToggle";
import { VI_REVIEW } from "./review";
import { I18nProvider, LANG_STORAGE_KEY, useLang, useT } from "./I18nProvider";
import { vi as viMessages } from "./vi";
import { UnverifiedMark } from "../features/screening/UnverifiedMark";
import type { SafetyTextsPayload } from "../services/api";
import { resetSafetyTextsCache, safetyText, useSafetyTexts } from "./safetyTexts";
import { allowedDataTerms, allowedNegations, findForbidden } from "../test/safetyTerms";

interface FormatCase {
  value: number;
  en: string;
  vi: string;
}

const cases = fixture.cases as FormatCase[];

describe("formatPercent", () => {
  it("formatPercent matches the shared confidence fixture", () => {
    expect(fixture.schema).toBe("confidence-format-cases/1.0");
    expect(cases.length).toBeGreaterThan(0);
    for (const c of cases) {
      expect(formatPercent(c.value, "en"), `en ${String(c.value)}`).toBe(c.en);
      expect(formatPercent(c.value, "vi"), `vi ${String(c.value)}`).toBe(c.vi);
    }
    const values = cases.map((c) => c.value);
    for (const required of [0.874, 0, 1, 0.8745, 0.9995, 0.00049, 0.05, 0.0015, 0.6785, 0.8755]) {
      expect(values, `fixture row ${required}`).toContain(required);
    }
    expect(values.some((v) => Object.is(v, -0))).toBe(true);
  });

  it("formatPercent does not use raw Intl rounding", () => {
    expect(formatPercent(0.6785, "en")).toBe("67.8%");
    expect(formatPercent(0.6785, "vi")).toBe("67,8%");
    expect(formatPercent(0.1235, "en")).toBe("12.3%");
    expect(formatPercent(0.1235, "vi")).toBe("12,3%");
  });

  it("formatPercent rejects non-finite and out-of-range values", () => {
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, -0.01, 1.01]) {
      expect(() => formatPercent(bad, "en")).toThrow(RangeError);
    }
  });
});

function Probe() {
  const t = useT();
  const [lang, setLang] = useLang();
  return (
    <div>
      <span data-testid="text">{t("tabs.analysis")}</span>
      <span data-testid="lang">{lang}</span>
      <button type="button" onClick={() => setLang("vi")}>
        to-vi
      </button>
    </div>
  );
}

function Interpolated({ withMass }: { withMass: boolean }) {
  const t = useT();
  const vars: Record<string, string | number> = withMass
    ? { n_eff: 3, n: 10, mass: "40.0%" }
    : { n_eff: 3, n: 10 };
  return <span data-testid="stats">{t("heatmap.stats", vars)}</span>;
}

describe("I18nProvider", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.lang = "";
  });

  it("useT defaults to EN without provider", () => {
    render(<Probe />);
    expect(screen.getByTestId("text")).toHaveTextContent(en["tabs.analysis"]);
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
  });

  it("toggle sets html lang and persists", () => {
    const first = render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(document.documentElement.lang).toBe("en");
    fireEvent.click(screen.getByText("to-vi"));
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
    expect(document.documentElement.lang).toBe("vi");
    expect(window.localStorage.getItem(LANG_STORAGE_KEY)).toBe("vi");
    expect(LANG_STORAGE_KEY).toBe("wsi.lang");
    first.unmount();
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("vi");
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
  });

  it("unknown stored language falls back to en", () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "fr");
    const { unmount } = render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
    expect(document.documentElement.lang).toBe("en");
    unmount();

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
    act(() => {
      fireEvent.click(screen.getByText("to-vi"));
    });
    expect(screen.getByTestId("lang")).toHaveTextContent("vi");
  });

  it("t interpolates and keeps missing tokens", () => {
    const { unmount } = render(<Interpolated withMass />);
    expect(screen.getByTestId("stats")).toHaveTextContent(
      "Effective patches 3 of 10 · the top 10% of patches hold 40.0% of attention",
    );
    unmount();
    render(<Interpolated withMass={false} />);
    expect(screen.getByTestId("stats")).toHaveTextContent("hold {mass} of attention");
  });
});

// Values that legitimately read the same in both languages (D-44): codes, acronyms and pure placeholder strings.
const SAME_IN_BOTH_LANGUAGES = new Set([
  "LUAD",
  "LUSC",
  "ABMIL",
  "ID",
  "PNG",
  "EN",
  "VI",
  "UNVERIFIED",
  "x {x}, y {y}",
  // Phase 16 held-out row names and method tags (UI-SPEC "Verification contract")
  "ROC-AUC",
  "Macro-F1",
  "PR-AUC ({class})",
  "Bootstrap",
  "Wilson",
]);

function isNumericOrPlaceholder(value: string): boolean {
  return /^[\s\d.,:;·%/()–-]*$/.test(value.replace(/\{[A-Za-z_]\w*\}/g, ""));
}

const REQUIRED_KEYS = [
  "tabs.processing",
  "tabs.analysis",
  "tabs.screening",
  "lang.label",
  "lang.review_notice",
  "i18n.unverified",
  "i18n.unverified_title",
  "viewer.grid_dense_hint",
  "viewer.heatmap_rotated",
  "viewer.heatmap_size_mismatch",
  "viewer.tooltip.attention",
  "viewer.tooltip.contribution",
  "screening.predicted_subtype",
  "screening.class_list",
  "screening.select_slide",
  "screening.loading",
  "screening.load_error",
  "screening.no_patch_data",
  "screening.no_inference",
  "screening.extract_first",
  "screening.stale",
  "screening.inference_queued",
  "screening.inference_running",
  "screening.no_model",
  "screening.card_missing",
  "screening.card_invalid",
  "screening.honesty_unknown",
  "screening.honesty_meaning.trained",
  "screening.honesty_meaning.synthetic",
  "screening.honesty_meaning.unknown",
  "screening.tag.calibrated",
  "screening.tag.calibrated_t",
  "screening.tag.uncalibrated",
  "screening.raw_softmax",
  "screening.calibration_note",
  "screening.error",
  "screening.texts_unavailable",
  "screening.texts_unavailable_hint",
  "heatmap.title",
  "heatmap.toggle",
  "heatmap.layer",
  "heatmap.layer.attention",
  "heatmap.layer.contribution",
  "heatmap.norm",
  "heatmap.norm.rank",
  "heatmap.norm.linear",
  "heatmap.norm_fixed_hint",
  "heatmap.opacity",
  "heatmap.top_pct",
  "heatmap.outlines",
  "heatmap.legend.low",
  "heatmap.legend.high",
  "heatmap.legend.pos",
  "heatmap.legend.neg",
  "heatmap.legend.norm_rank",
  "heatmap.legend.norm_linear",
  "heatmap.legend.norm_symmetric",
  "heatmap.stats",
  "heatmap.near_uniform",
  "heatmap.unavailable",
  "heatmap.reason.attention_missing",
  "heatmap.reason.attention_invalid",
  "heatmap.reason.manifest_missing",
  "heatmap.reason.manifest_mismatch",
  "heatmap.reason.grid_misaligned",
  "heatmap.reason.no_class_contribution",
  "heatmap.loading",
  "heatmap.image_error",
  "gallery.title",
  "gallery.least",
  "gallery.least_overlap_note",
  "gallery.tile_alt",
  "gallery.rank_pct",
  "gallery.coords",
  "gallery.supports_tab",
  "gallery.show_in_viewer",
  "gallery.image_unavailable",
  "overview.original",
  "overview.heatmap",
  "overview.alt.original",
  "overview.alt.heatmap",
  "overview.unavailable",
  "modelcard.title",
  "modelcard.card_statement",
  "modelcard.license_nc",
  "modelcard.na",
  "modelcard.row.version",
  "modelcard.row.architecture",
  "modelcard.row.encoders",
  "modelcard.row.training_data",
  "modelcard.row.patients",
  "modelcard.row.institutions",
  "modelcard.row.cv_roc_auc",
  "modelcard.row.held_out_test",
  "modelcard.row.calibration",
  "modelcard.row.limitations",
  "modelcard.row.protocol",
  "modelcard.row.provenance",
  "modelcard.row.weights_sha",
  "modelcard.row.label_source",
  // Phase 16 held-out block and panel line (UI-SPEC "New catalogue keys")
  "modelcard.held_out.title",
  "modelcard.held_out.label",
  "modelcard.held_out.access_count",
  "modelcard.held_out.rerun_count",
  "modelcard.held_out.rerun_note",
  "modelcard.held_out.access_multiple",
  "modelcard.held_out.col.metric",
  "modelcard.held_out.col.value",
  "modelcard.held_out.col.ci",
  "modelcard.held_out.col.method",
  "modelcard.held_out.method.bootstrap",
  "modelcard.held_out.method.wilson",
  "modelcard.held_out.ci_methods",
  "modelcard.held_out.ci_to",
  "modelcard.held_out.ci_in_report",
  "modelcard.held_out.ci_of_mean",
  "modelcard.held_out.metric.roc_auc",
  "modelcard.held_out.metric.balanced_accuracy",
  "modelcard.held_out.metric.accuracy",
  "modelcard.held_out.metric.macro_f1",
  "modelcard.held_out.metric.pr_auc",
  "modelcard.held_out.metric.brier",
  "modelcard.held_out.metric.nll",
  "modelcard.held_out.metric.ece_em5",
  "modelcard.held_out.metric.ece_ew10",
  "modelcard.held_out.variant.before_t",
  "modelcard.held_out.variant.after_t",
  "modelcard.held_out.metric_variant",
  "modelcard.held_out.calibration_details",
  "modelcard.held_out.ece_note",
  "modelcard.held_out.small_n",
  "modelcard.held_out.shortcut_title",
  "modelcard.held_out.shortcut_text",
  "modelcard.held_out.attention_title",
  "modelcard.held_out.attention_randomisation",
  "modelcard.held_out.attention_randomisation_encoder",
  "modelcard.held_out.attention_randomisation_head",
  "modelcard.held_out.attention_deletion",
  "modelcard.held_out.attention_fold",
  "modelcard.held_out.attention_not_run",
  "modelcard.held_out.attention_caveat",
  "modelcard.held_out.provenance",
  "modelcard.held_out.prov.run",
  "modelcard.held_out.prov.evaluated_at",
  "modelcard.held_out.prov.subject",
  "modelcard.held_out.prov.lock",
  "modelcard.held_out.prov.classes",
  "modelcard.held_out.invalid",
  "modelcard.held_out.invalid_hint",
  "modelcard.held_out.synthetic",
  "analysis.held_out.line",
  "analysis.held_out.rerun",
  "analysis.held_out.caption",
  "about.title",
  "about.ack",
  "about.citation",
  "about.error",
  "error.unknown",
  "error.inference_not_found",
  "error.slide_not_found",
  "error.model_unavailable",
  "error.patch_not_found",
  "error.stale_inference",
  "error.heatmap_unavailable",
  "error.invalid_heatmap_params",
  "error.model_card_not_found",
  "error.model_card_invalid",
  "error.invalid_id",
];

const enEntries = Object.entries(en) as [string, string][];
const viEntries = Object.entries(viMessages) as [string, string][];

describe("message catalogue", () => {
  it("en catalogue covers the Phase 10 component key set", () => {
    const keys = new Set(Object.keys(en));
    expect(REQUIRED_KEYS.filter((key) => !keys.has(key))).toEqual([]);
  });

  it("interpolation variables avoid forbidden words", () => {
    const forbidden = /\{(stage|staging|severity|risk|diagnosis)\}/i;
    expect(enEntries.filter(([, value]) => forbidden.test(value)).map(([key]) => key)).toEqual([]);
    expect(en["screening.inference_queued"]).toContain("{step}");
    expect(en["screening.inference_running"]).toContain("{step}");
  });

  it("key parity en/vi at runtime", () => {
    expect(Object.keys(viMessages).sort()).toEqual(Object.keys(en).sort());
  });

  it("no empty values", () => {
    for (const [key, value] of [...enEntries, ...viEntries]) {
      expect(value.trim().length, key).toBeGreaterThan(0);
    }
  });

  it("all NFC", () => {
    for (const [key, value] of [...enEntries, ...viEntries]) {
      expect(value, key).toBe(value.normalize("NFC"));
    }
  });

  it("no untranslated EN outside allowlist", () => {
    const untranslated = enEntries
      .filter(([key, value]) => (viMessages as Record<string, string>)[key] === value)
      .filter(([, value]) => !SAME_IN_BOTH_LANGUAGES.has(value) && !isNumericOrPlaceholder(value))
      .map(([key]) => key);
    expect(untranslated).toEqual([]);
    expect(en["i18n.unverified"]).toBe("UNVERIFIED");
    expect(viMessages["i18n.unverified"]).toBe("UNVERIFIED");
  });
});

describe("LanguageToggle", () => {
  afterEach(() => {
    window.localStorage.clear();
    document.documentElement.lang = "";
  });

  it("language toggle switches lang and keeps focus", () => {
    render(
      <I18nProvider>
        <Probe />
        <LanguageToggle />
      </I18nProvider>,
    );
    const group = screen.getByTestId("lang-toggle");
    expect(group).toHaveAttribute("role", "group");
    expect(group).toHaveAttribute("aria-label", en["lang.label"]);
    const enButton = screen.getByTestId("lang-toggle-en");
    const viButton = screen.getByTestId("lang-toggle-vi");
    expect(viButton).toHaveAttribute("lang", "vi");
    expect(enButton).toHaveAttribute("aria-pressed", "true");
    expect(viButton).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("text")).toHaveTextContent(en["tabs.analysis"]);

    // A real click focuses the button first; the switch must not remount it or steal focus.
    viButton.focus();
    fireEvent.click(viButton);
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
    expect(document.documentElement.lang).toBe("vi");
    expect(screen.getByTestId("lang-toggle-vi")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("lang-toggle-en")).toHaveAttribute("aria-pressed", "false");
    expect(document.activeElement).toBe(screen.getByTestId("lang-toggle-vi"));

    // Clicking the already-active language changes nothing.
    fireEvent.click(screen.getByTestId("lang-toggle-vi"));
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
    expect(document.documentElement.lang).toBe("vi");
    expect(document.activeElement).toBe(screen.getByTestId("lang-toggle-vi"));
  });
});

describe("VI review markers", () => {
  afterEach(() => {
    window.localStorage.clear();
    document.documentElement.lang = "";
  });

  it("VI_REVIEW is an UNVERIFIED record with no reviewer", () => {
    expect(VI_REVIEW).toEqual({ status: "UNVERIFIED", reviewer: null, reviewed_at: null, en_sha256: null });
  });

  it("review notice shown for UNVERIFIED vi", () => {
    const first = render(
      <I18nProvider>
        <LanguageReviewNotice />
      </I18nProvider>,
    );
    expect(screen.queryByTestId("lang-review-notice")).toBeNull();
    first.unmount();

    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    render(
      <I18nProvider>
        <LanguageReviewNotice />
      </I18nProvider>,
    );
    const notice = screen.getByTestId("lang-review-notice");
    expect(notice).toHaveTextContent("UNVERIFIED");
    expect(notice).toHaveTextContent(viMessages["lang.review_notice"]);
  });

  it("review notice appears and disappears with the toggle", () => {
    render(
      <I18nProvider>
        <LanguageToggle />
        <LanguageReviewNotice />
      </I18nProvider>,
    );
    expect(screen.queryByTestId("lang-review-notice")).toBeNull();
    fireEvent.click(screen.getByTestId("lang-toggle-vi"));
    expect(screen.getByTestId("lang-review-notice")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("lang-toggle-en"));
    expect(screen.queryByTestId("lang-review-notice")).toBeNull();
  });

  it("UnverifiedMark renders UNVERIFIED with a title", () => {
    const first = render(
      <I18nProvider>
        <UnverifiedMark />
      </I18nProvider>,
    );
    const marker = screen.getByTestId("unverified-marker");
    expect(marker.textContent).toBe("UNVERIFIED");
    expect(marker).toHaveAttribute("title", en["i18n.unverified_title"]);
    first.unmount();

    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    render(
      <I18nProvider>
        <UnverifiedMark />
      </I18nProvider>,
    );
    const viMarker = screen.getByTestId("unverified-marker");
    expect(viMarker.textContent).toBe("UNVERIFIED");
    expect(viMarker).toHaveAttribute("title", viMessages["i18n.unverified_title"]);
  });
});

describe("useSafetyTexts", () => {
  interface Deferred {
    resolve: (payload: SafetyTextsPayload) => void;
  }

  function stubFetch(handler: (url: string) => Promise<SafetyTextsPayload>) {
    const fetchMock = vi.fn(async (url: string) => {
      const payload = await handler(url);
      return { ok: true, status: 200, json: async () => payload } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  function payloadFor(lang: "en" | "vi"): SafetyTextsPayload {
    return { lang, texts: { banner: `banner-${lang}`, scope_note: "Only {class_list} {missing}" }, unverified_keys: [] };
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    resetSafetyTextsCache();
  });

  it("useSafetyTexts accepts a payload with only lang/texts/unverified_keys", async () => {
    const minimal: SafetyTextsPayload = { lang: "en", texts: { banner: "b" }, unverified_keys: [] };
    stubFetch(async () => minimal);
    const { result } = renderHook(() => useSafetyTexts("en"));
    expect(result.current.status).toBe("loading");
    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(safetyText(result.current.texts, "banner")).toBe("b");
    expect(safetyText(result.current.texts, "scope_note")).toBeNull();
    expect(safetyText(payloadFor("en"), "scope_note", { class_list: "A and B" })).toBe("Only A and B {missing}");
    expect(safetyText(null, "banner")).toBeNull();
  });

  it("useSafetyTexts fetches each language at most once per session", async () => {
    const fetchMock = stubFetch(async (url) => payloadFor(url.endsWith("lang=vi") ? "vi" : "en"));
    const first = renderHook(({ lang }) => useSafetyTexts(lang), { initialProps: { lang: "en" as "en" | "vi" } });
    const second = renderHook(() => useSafetyTexts("en"));
    await waitFor(() => expect(first.result.current.status).toBe("ready"));
    await waitFor(() => expect(second.result.current.status).toBe("ready"));
    first.rerender({ lang: "en" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith("/api/assistant/safety-texts?lang=en");

    first.rerender({ lang: "vi" });
    await waitFor(() => expect(first.result.current.texts?.lang).toBe("vi"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    first.rerender({ lang: "en" });
    await waitFor(() => expect(first.result.current.texts?.lang).toBe("en"));
    first.rerender({ lang: "vi" });
    await waitFor(() => expect(first.result.current.texts?.lang).toBe("vi"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("a response for a deselected language is discarded", async () => {
    const pending: Record<string, Deferred> = {};
    stubFetch(
      (url) =>
        new Promise<SafetyTextsPayload>((resolve) => {
          pending[url.endsWith("lang=vi") ? "vi" : "en"] = { resolve };
        }),
    );
    const { result, rerender } = renderHook(({ lang }) => useSafetyTexts(lang), {
      initialProps: { lang: "vi" as "en" | "vi" },
    });
    expect(result.current.status).toBe("loading");
    rerender({ lang: "en" });
    await waitFor(() => expect(pending.en).toBeDefined());
    await act(async () => {
      pending.en.resolve(payloadFor("en"));
    });
    await waitFor(() => expect(result.current.texts?.lang).toBe("en"));
    await act(async () => {
      pending.vi.resolve(payloadFor("vi"));
    });
    expect(result.current.status).toBe("ready");
    expect(result.current.texts?.lang).toBe("en");
    expect(safetyText(result.current.texts, "banner")).toBe("banner-en");
  });

  it("a failed request is evicted so a later mount retries", async () => {
    let calls = 0;
    const fetchMock = vi.fn(async () => {
      calls += 1;
      if (calls === 1) {
        return { ok: false, status: 500, json: async () => ({}) } as Response;
      }
      return { ok: true, status: 200, json: async () => payloadFor("en") } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);
    const first = renderHook(() => useSafetyTexts("en"));
    await waitFor(() => expect(first.result.current.status).toBe("error"));
    first.unmount();
    const second = renderHook(() => useSafetyTexts("en"));
    await waitFor(() => expect(second.result.current.status).toBe("ready"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("authored text safety terms (D-37)", () => {
  it("authored text: no forbidden term after removing allowed negations", () => {
    const offenders: string[] = [];
    for (const [key, value] of Object.entries(en)) {
      const hits = findForbidden(value, "en");
      if (hits.length > 0) offenders.push(`en ${key}: ${hits.join(", ")}`);
    }
    for (const [key, value] of Object.entries(viMessages)) {
      const hits = findForbidden(value, "vi");
      if (hits.length > 0) offenders.push(`vi ${key}: ${hits.join(", ")}`);
    }
    expect(offenders).toEqual([]);
  });

  it("safety term lists load from the backend file", () => {
    expect(allowedNegations("en").length).toBeGreaterThan(0);
    expect(allowedDataTerms("en").length).toBeGreaterThan(0);
    const disclaimer =
      "Research software output from a machine-learning model. Not a clinical diagnosis; attention values are not validated explanations.";
    const inContext = `Prediction for slide. ${disclaimer} See the model card.`;
    expect(findForbidden(inContext, "en")).not.toEqual([]);
    expect(findForbidden(inContext, "en", { dataTerms: true })).toEqual([]);
    expect(allowedDataTerms("en").some((pattern) => new RegExp(pattern, "i").test(inContext))).toBe(true);
  });

  it("findForbidden flags un-negated terms and honours negations in both languages", () => {
    expect(findForbidden("This is a diagnosis.", "en")).toEqual(["diagnosis"]);
    expect(findForbidden("Model confidence (not severity or stage)", "en")).toEqual([]);
    expect(findForbidden("Risk and staging", "en")).toEqual(["Risk", "staging"]);
    expect(findForbidden("Đây là chẩn đoán", "vi")).toEqual(["chẩn đoán"]);
    expect(findForbidden("Độ tin cậy (không phải mức độ nặng hay giai đoạn)", "vi")).toEqual([]);
  });
});
