import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import fixture from "../../../ai/tests/fixtures/confidence_format_cases.json";
import { en } from "./en";
import { formatPercent } from "./format";
import { LanguageReviewNotice } from "./LanguageReviewNotice";
import { LanguageToggle } from "./LanguageToggle";
import { VI_REVIEW } from "./review";
import { I18nProvider, LANG_STORAGE_KEY, useLang, useT } from "./I18nProvider";
import { vi as viMessages } from "./vi";
import { UnverifiedMark } from "../features/screening/UnverifiedMark";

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
