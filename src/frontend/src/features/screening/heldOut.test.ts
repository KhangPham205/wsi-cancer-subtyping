import { describe, expect, it } from "vitest";
import { en } from "../../i18n/en";
import type { MessageKey } from "../../i18n/en";
import type { Lang } from "../../i18n/format";
import { vi as viMessages } from "../../i18n/vi";
import type { HeldOutMetricEntry, HeldOutTestView } from "../../services/api";
import { buildHeldOutRows, formatCi, heldOutGuard, methodTag, safeInteger, safeNumber } from "./heldOut";

// ---- fixtures (illustrative numbers only; no result exists yet, no identifier of any kind) -----------------------------------------

const CLASS_ORDER = ["LUAD", "LUSC"];
const WEIGHTS_PREFIX = "0123456789ab";

function entry(value: number, lo: number, hi: number, ci_method = "patient-cluster stratified bootstrap, B=10000, percentile"): HeldOutMetricEntry {
  return { value, ci95: [lo, hi], ci_method };
}

/** An evaluated card block as the 16-14 backend serves it (flattened entries, unset fields omitted). */
function evaluatedView(overrides: Partial<HeldOutTestView> = {}): HeldOutTestView {
  return {
    status: "evaluated",
    text: "Held-out test (site-disjoint; 30 patients, 5 institutions): ROC-AUC 0.857 (95 % CI 0.712–0.951)",
    test_access_count: 1,
    label: "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))",
    rerun_count: 0,
    n_patients: 30,
    n_slides: 36,
    n_institutions: 5,
    member_weights_sha256_prefix: WEIGHTS_PREFIX,
    roc_auc: entry(0.857, 0.712, 0.951),
    balanced_accuracy: entry(0.8, 0.633, 0.933),
    accuracy: entry(0.8, 0.633, 0.933),
    accuracy_wilson: { value: 0.8, ci95: [0.627, 0.905], ci_method: "Wilson score interval" },
    macro_f1: entry(0.79, 0.61, 0.92),
    pr_auc_LUAD: entry(0.88, 0.7, 0.97),
    pr_auc_LUSC: entry(0.84, 0.65, 0.95),
    brier_before_t: entry(0.19, 0.12, 0.27),
    brier_after_t: entry(0.17, 0.1, 0.25),
    ...overrides,
  };
}

const GUARD_CONTEXT = { weightsPrefix: WEIGHTS_PREFIX, honestyLevel: "TRAINED-ON-REAL" };

/** The catalogue lookup of I18nProvider, without React: `{name}` tokens are replaced, a missing variable stays visible. */
function makeT(lang: Lang) {
  const catalogue = (lang === "vi" ? viMessages : en) as Record<string, string>;
  return (key: MessageKey, vars?: Record<string, string | number>): string => {
    const template = catalogue[key] ?? key;
    return vars
      ? template.replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (token, name: string) =>
          Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : token,
        )
      : template;
  };
}

// ---- tracer ----------------------------------------------------------------------------------------------------------------------

describe("held-out tracer: evaluated view -> guard -> ordered rows -> formatted CI", () => {
  it("an evaluated 16-14 view passes the guard and yields rows in the fixed order with EN numbers and CIs", () => {
    const view = evaluatedView();
    expect(heldOutGuard(view, GUARD_CONTEXT)).toEqual({ ok: true });

    const rows = buildHeldOutRows(view, CLASS_ORDER);
    expect(rows.map((row) => row.key)).toEqual([
      "roc_auc",
      "balanced_accuracy",
      "accuracy",
      "accuracy_wilson",
      "macro_f1",
      "pr_auc_LUAD",
      "pr_auc_LUSC",
      "brier_before_t",
      "brier_after_t",
    ]);

    const t = makeT("en");
    const roc = rows[0];
    expect(roc.value).toBe(0.857);
    expect(roc.ci).toEqual([0.712, 0.951]);
    expect(formatCi(roc.ci?.[0], roc.ci?.[1], "en", t)).toBe("0.712–0.951");
    expect(safeNumber(roc.value, "en", t("modelcard.na"))).toBe("0.857");
  });
});

// ---- guard rules (UI-SPEC "Client guard") ----------------------------------------------------------------------------------------

describe("heldOutGuard: each rule failing alone gives its reason", () => {
  it("label that does not start with the held-out prefix -> label", () => {
    expect(heldOutGuard(evaluatedView({ label: "model-selection estimate" }), GUARD_CONTEXT)).toEqual({
      ok: false,
      reason: "label",
      synthetic: false,
    });
    expect(heldOutGuard(evaluatedView({ label: null }), GUARD_CONTEXT)).toMatchObject({ ok: false, reason: "label" });
    const { label: _label, ...noLabel } = evaluatedView();
    expect(heldOutGuard(noLabel as HeldOutTestView, GUARD_CONTEXT)).toMatchObject({ ok: false, reason: "label" });
  });

  it("access count 0, 1.5, negative or not a number -> count", () => {
    for (const bad of [0, 1.5, -1, Number.NaN, "1" as unknown as number]) {
      expect(heldOutGuard(evaluatedView({ test_access_count: bad }), GUARD_CONTEXT), String(bad)).toEqual({
        ok: false,
        reason: "count",
        synthetic: false,
      });
    }
    expect(heldOutGuard(evaluatedView({ test_access_count: 2 }), GUARD_CONTEXT)).toEqual({ ok: true });
  });

  it("REAL-VERIFIED style honesty -> honesty with synthetic false; SYNTHETIC-TESTED -> honesty with synthetic true", () => {
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, honestyLevel: "REAL-VERIFIED" })).toEqual({
      ok: false,
      reason: "honesty",
      synthetic: false,
    });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, honestyLevel: null })).toEqual({
      ok: false,
      reason: "honesty",
      synthetic: false,
    });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, honestyLevel: "SYNTHETIC-TESTED" })).toEqual({
      ok: false,
      reason: "honesty",
      synthetic: true,
    });
  });

  it("n_patients 0, missing or not finite -> n_patients", () => {
    for (const bad of [0, -3, Number.NaN, null]) {
      expect(heldOutGuard(evaluatedView({ n_patients: bad }), GUARD_CONTEXT), String(bad)).toMatchObject({
        ok: false,
        reason: "n_patients",
      });
    }
  });

  it("member weights prefix differing from the card prefix -> weights; absent on either side skips the rule", () => {
    expect(
      heldOutGuard(evaluatedView({ member_weights_sha256_prefix: "ffffffffffff" }), GUARD_CONTEXT),
    ).toEqual({ ok: false, reason: "weights", synthetic: false });
    expect(heldOutGuard(evaluatedView({ member_weights_sha256_prefix: null }), GUARD_CONTEXT)).toEqual({ ok: true });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, weightsPrefix: null })).toEqual({ ok: true });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, weightsPrefix: undefined })).toEqual({ ok: true });
  });

  it("the once-phrase in text fails only when the count is above 1", () => {
    const text = "The held-out test was Evaluated   Once on 30 patients.";
    expect(heldOutGuard(evaluatedView({ text, test_access_count: 2 }), GUARD_CONTEXT)).toEqual({
      ok: false,
      reason: "text_once",
      synthetic: false,
    });
    expect(heldOutGuard(evaluatedView({ text, test_access_count: 1 }), GUARD_CONTEXT)).toEqual({ ok: true });
  });

  it("rules are checked in order: the first failure names the reason", () => {
    const broken = evaluatedView({ label: "x", test_access_count: 0, n_patients: 0 });
    expect(heldOutGuard(broken, { ...GUARD_CONTEXT, honestyLevel: "SYNTHETIC-TESTED" })).toMatchObject({ reason: "honesty" });
    expect(heldOutGuard(broken, GUARD_CONTEXT)).toMatchObject({ reason: "count" });
  });
});

// ---- rows ------------------------------------------------------------------------------------------------------------------------

describe("buildHeldOutRows: undefined entries, unknown entries and zero/one/many", () => {
  it("an entry with value null keeps its row with empty cells and its reason", () => {
    const view = evaluatedView({ macro_f1: { value: null, ci95: null, reason: "undefined for a single class" } });
    const row = buildHeldOutRows(view, CLASS_ORDER).find((r) => r.key === "macro_f1");
    expect(row).toMatchObject({ value: null, ci: null, reason: "undefined for a single class", section: "headline" });
    // The same row keeps its fixed place between accuracy_wilson and the PR-AUC rows.
    const keys = buildHeldOutRows(view, CLASS_ORDER).map((r) => r.key);
    expect(keys.indexOf("macro_f1")).toBe(keys.indexOf("accuracy_wilson") + 1);
  });

  it("a value without a usable CI is never shown on its own (and a CI without a value neither)", () => {
    const view = evaluatedView({
      roc_auc: { value: 0.857, ci95: null, reason: "bootstrap undefined" },
      accuracy: { value: null, ci95: [0.2, 0.9] },
      macro_f1: { value: 0.5, ci95: [0.2, Number.NaN] as unknown as [number, number] },
    });
    const rows = buildHeldOutRows(view, CLASS_ORDER);
    for (const key of ["roc_auc", "accuracy", "macro_f1"]) {
      expect(rows.find((r) => r.key === key), key).toMatchObject({ value: null, ci: null });
    }
    expect(rows.find((r) => r.key === "roc_auc")?.reason).toBe("bootstrap undefined");
  });

  it("a malformed named entry renders n/a and never throws", () => {
    const view = evaluatedView({ roc_auc: { value: "high", ci95: "wide" } as unknown as HeldOutMetricEntry, brier_after_t: {} as HeldOutMetricEntry });
    const rows = buildHeldOutRows(view, CLASS_ORDER);
    expect(rows.find((r) => r.key === "roc_auc")).toMatchObject({ value: null, ci: null });
    expect(rows.find((r) => r.key === "brier_after_t")).toMatchObject({ value: null, ci: null });
  });

  it("an unknown {value, ci95} entry follows the fixed rows under its raw key; a non-entry key is ignored", () => {
    const view = evaluatedView({
      zzz_future_metric: { value: 0.5, ci95: [0.4, 0.6] },
      aaa_other_metric: { value: 0.6, ci95: [0.5, 0.7] },
      nll_before_t: entry(0.5, 0.3, 0.7),
      ece_em5_after_t: entry(0.1, 0.05, 0.2),
      class_counts: { LUAD: 15, LUSC: 15 },
      not_an_entry: { value: 1 },
      weird_string: "x",
      attention_checks: { randomisation_median_rho: 0.1 },
    });
    const rows = buildHeldOutRows(view, CLASS_ORDER);
    const keys = rows.map((r) => r.key);
    expect(keys.slice(0, 9)).toEqual([
      "roc_auc",
      "balanced_accuracy",
      "accuracy",
      "accuracy_wilson",
      "macro_f1",
      "pr_auc_LUAD",
      "pr_auc_LUSC",
      "brier_before_t",
      "brier_after_t",
    ]);
    // Key order of the view (insertion order), not sorted by name or value.
    expect(keys.slice(9)).toEqual(["zzz_future_metric", "aaa_other_metric", "nll_before_t", "ece_em5_after_t"]);
    expect(rows.find((r) => r.key === "zzz_future_metric")?.section).toBe("other");
    expect(rows.find((r) => r.key === "nll_before_t")?.section).toBe("calibration_detail");
    expect(keys).not.toContain("class_counts");
    expect(keys).not.toContain("not_an_entry");
    expect(keys).not.toContain("attention_checks");
  });

  it("PR-AUC rows follow the card class order, one per class", () => {
    const view = evaluatedView({ pr_auc_LUAD: entry(0.1, 0, 0.2), pr_auc_LUSC: entry(0.3, 0.2, 0.4) });
    expect(buildHeldOutRows(view, ["LUSC", "LUAD"]).filter((r) => r.className !== null).map((r) => r.className)).toEqual([
      "LUSC",
      "LUAD",
    ]);
    // A class without an entry has no row (nothing is invented); three classes give three rows when present.
    expect(buildHeldOutRows(view, ["LUAD", "LUSC", "OTHER"]).filter((r) => r.className !== null)).toHaveLength(2);
  });

  it("zero entries give an empty list and a single entry gives a one-row list", () => {
    const bare: HeldOutTestView = { status: "evaluated", text: "t", test_access_count: 1, label: "held-out estimate (x)" };
    expect(buildHeldOutRows(bare, CLASS_ORDER)).toEqual([]);
    expect(buildHeldOutRows({ status: "not_yet_evaluated", text: "t", test_access_count: 0 }, CLASS_ORDER)).toEqual([]);
    expect(buildHeldOutRows({ ...bare, roc_auc: entry(0.7, 0.6, 0.8) }, CLASS_ORDER)).toHaveLength(1);
  });

  it("the row carries the method string verbatim; methodTag maps it to a tag, a raw string or none", () => {
    const rows = buildHeldOutRows(evaluatedView(), CLASS_ORDER);
    expect(methodTag(rows[0].ciMethod)).toEqual({ tag: "bootstrap" });
    expect(methodTag(rows.find((r) => r.key === "accuracy_wilson")?.ciMethod)).toEqual({ tag: "wilson" });
    expect(methodTag("exact binomial")).toEqual({ tag: "raw", text: "exact binomial" });
    expect(methodTag(null)).toEqual({ tag: "none" });
    expect(methodTag(undefined)).toEqual({ tag: "none" });
    expect(methodTag("  ")).toEqual({ tag: "none" });
  });
});

// ---- number formatting -----------------------------------------------------------------------------------------------------------

describe("formatCi and the safe number helpers", () => {
  it("a negative lower bound uses the ci_to word instead of an en dash", () => {
    expect(formatCi(-0.05, 0.12, "en", makeT("en"))).toBe("-0.050 to 0.120");
    expect(formatCi(-0.05, 0.12, "vi", makeT("vi"))).toBe("-0,050 đến 0,120");
    expect(formatCi(0, 0.12, "en", makeT("en"))).toBe("0.000–0.120");
  });

  it("NaN, infinity and non-numbers render n/a, never 0", () => {
    const t = makeT("en");
    expect(formatCi(Number.NaN, 0.5, "en", t)).toBe("n/a");
    expect(formatCi(0.1, Number.POSITIVE_INFINITY, "en", t)).toBe("n/a");
    expect(formatCi(null, undefined, "en", t)).toBe("n/a");
    expect(formatCi("0.1", "0.2", "en", t)).toBe("n/a");
    expect(safeNumber(Number.NaN, "en", "n/a")).toBe("n/a");
    expect(safeNumber(null, "en", "n/a")).toBe("n/a");
    expect(safeNumber(undefined, "vi", "không có")).toBe("không có");
    expect(safeInteger(Number.POSITIVE_INFINITY, "en", "n/a")).toBe("n/a");
    expect(safeInteger(null, "en", "n/a")).toBe("n/a");
    expect(safeInteger(30, "en", "n/a")).toBe("30");
  });

  it("VI renders the decimal comma, EN the decimal point", () => {
    expect(safeNumber(0.857, "vi", "n/a")).toBe("0,857");
    expect(safeNumber(0.857, "en", "n/a")).toBe("0.857");
    expect(formatCi(0.712, 0.951, "vi", makeT("vi"))).toBe("0,712–0,951");
    expect(safeNumber(0, "en", "n/a")).toBe("0.000");
  });
});
