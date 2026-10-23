import { describe, expect, it } from "vitest";
import { en } from "../../i18n/en";
import type { MessageKey } from "../../i18n/en";
import type { Lang } from "../../i18n/format";
import { vi as viMessages } from "../../i18n/vi";
import type { HeldOutMetricEntry, HeldOutTestView } from "../../services/api";
import { HELD_OUT_BANNED_PATTERNS, buildHeldOutRows, formatCi, heldOutGuard, methodTag, safeInteger, safeNumber } from "./heldOut";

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

  it("member weights prefix differing from the card prefix or missing -> weights; a card prefix null or undefined skips the rule", () => {
    expect(
      heldOutGuard(evaluatedView({ member_weights_sha256_prefix: "ffffffffffff" }), GUARD_CONTEXT),
    ).toEqual({ ok: false, reason: "weights", synthetic: false });
    expect(heldOutGuard(evaluatedView({ member_weights_sha256_prefix: null }), GUARD_CONTEXT)).toEqual({
      ok: false,
      reason: "weights",
      synthetic: false,
    });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, weightsPrefix: null })).toEqual({ ok: true });
    expect(heldOutGuard(evaluatedView(), { ...GUARD_CONTEXT, weightsPrefix: undefined })).toEqual({ ok: true });
  });

  it("rule 5 fails when the card has a weights prefix and the block has none", () => {
    const { member_weights_sha256_prefix: _prefix, ...removed } = evaluatedView();
    const missing: HeldOutTestView[] = [
      removed as HeldOutTestView,
      evaluatedView({ member_weights_sha256_prefix: undefined }),
      evaluatedView({ member_weights_sha256_prefix: "" }),
    ];
    for (const view of missing) {
      expect(heldOutGuard(view, GUARD_CONTEXT), String(view.member_weights_sha256_prefix)).toEqual({
        ok: false,
        reason: "weights",
        synthetic: false,
      });
    }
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

// ---- catalogue (UI-SPEC "New catalogue keys", D-30, D-36) --------------------------------------------------------------------------

/** Every key Phase 16 adds (the ci_to key arrived with the tracer); the two older held-out keys are Phase 10's. */
const PHASE16_KEYS = [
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
  "modelcard.held_out.attention_deletion",
  "modelcard.held_out.attention_fold",
  "modelcard.held_out.attention_randomisation_encoder",
  "modelcard.held_out.attention_randomisation_head",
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
] as const;
const LEGACY_HELD_OUT_KEYS = ["modelcard.held_out.not_evaluated", "modelcard.held_out.evaluated"];
const ALLOWED_VARIABLES = new Set([
  "count",
  "n_patients",
  "n_institutions",
  "value",
  "lo",
  "hi",
  "class",
  "metric",
  "variant",
  "methods",
]);

function catalogueValues(key: string): [string, string] {
  return [(en as Record<string, string>)[key], (viMessages as Record<string, string>)[key]];
}

describe("held-out catalogue keys", () => {
  it("every Phase 16 key exists once in EN and VI under the two prefixes", () => {
    for (const key of PHASE16_KEYS) {
      expect(key.startsWith("modelcard.held_out.") || key.startsWith("analysis.held_out."), key).toBe(true);
      expect(Object.prototype.hasOwnProperty.call(en, key), `en ${key}`).toBe(true);
      expect(Object.prototype.hasOwnProperty.call(viMessages, key), `vi ${key}`).toBe(true);
    }
    expect(new Set(PHASE16_KEYS).size).toBe(PHASE16_KEYS.length);
  });

  it("no other key lives under the held-out prefixes (a stray key would escape the banned-phrase scan)", () => {
    const underPrefix = Object.keys(en).filter((key) => key.startsWith("modelcard.held_out.") || key.startsWith("analysis.held_out."));
    const expected = new Set<string>([...PHASE16_KEYS, ...LEGACY_HELD_OUT_KEYS]);
    // analysis.model.held_out_* (Phase 7 strings) are not under analysis.held_out.
    expect(underPrefix.filter((key) => !expected.has(key))).toEqual([]);
  });

  it("the EN label rendered with 30 patients, 5 institutions and count 1 equals the backend held_out_label byte for byte (D-01)", () => {
    const rendered = makeT("en")("modelcard.held_out.label", { n_patients: 30, n_institutions: 5, count: 1 });
    expect(rendered).toBe("held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))");
    expect(rendered).toBe(evaluatedView().label);
    // The label always renders the real count (never a hand-typed "once").
    expect(makeT("en")("modelcard.held_out.label", { n_patients: 30, n_institutions: 5, count: 2 })).toContain("test accessed 2 time(s)");
  });

  it("the synthetic string is byte-equal to the D-01 constant", () => {
    expect(en["modelcard.held_out.synthetic"]).toBe("SYNTHETIC FIXTURE — pipeline check only, not performance");
  });

  it("interpolation variables come from the UI-SPEC list only", () => {
    for (const key of PHASE16_KEYS) {
      for (const value of catalogueValues(key)) {
        const names = [...value.matchAll(/\{([A-Za-z_]\w*)\}/g)].map((match) => match[1]);
        expect(names.filter((name) => !ALLOWED_VARIABLES.has(name)), key).toEqual([]);
      }
      // EN and VI use the same variables.
      const [enValue, viValue] = catalogueValues(key);
      const vars = (value: string) => [...value.matchAll(/\{([A-Za-z_]\w*)\}/g)].map((match) => match[1]).sort();
      expect(vars(viValue), key).toEqual(vars(enValue));
    }
  });

  it("no EN or VI value of a new key matches a D-30 banned pattern, better, worse, significant or evaluated once", () => {
    const offenders: string[] = [];
    for (const key of PHASE16_KEYS) {
      for (const [lang, value] of [["en", catalogueValues(key)[0]], ["vi", catalogueValues(key)[1]]] as const) {
        for (const pattern of HELD_OUT_BANNED_PATTERNS) {
          if (pattern.test(value)) offenders.push(`${lang} ${key}: ${pattern.source}`);
        }
        if (/\b(better|worse|significan)/i.test(value)) offenders.push(`${lang} ${key}: better/worse/significan`);
        if (/evaluated\s+once/i.test(value)) offenders.push(`${lang} ${key}: evaluated once`);
      }
    }
    expect(offenders).toEqual([]);
  });

  it("no new value carries an identifier-shaped string (64-hex, TCGA barcode, file extension)", () => {
    for (const key of PHASE16_KEYS) {
      for (const value of catalogueValues(key)) {
        expect(value, key).not.toMatch(/[0-9a-f]{64}/i);
        expect(value, key).not.toMatch(/TCGA-[A-Z0-9]{2}-/);
        expect(value, key).not.toMatch(/\.(svs|tif|tiff|h5|pt|json)\b/i);
      }
    }
  });
});

describe("HELD_OUT_BANNED_PATTERNS (mirror of wsi_ai.evaluation.wording, D-30)", () => {
  const hits = (text: string) => HELD_OUT_BANNED_PATTERNS.some((pattern) => pattern.test(text));

  it("flags the claim phrases", () => {
    for (const text of [
      "It will outperform the baseline.",
      "There is no difference between the models.",
      "The two are equivalent.",
      "The result proves the point.",
      "A state-of-the-art result.",
      "Clinically proven.",
      "Diagnostic accuracy of 90 %.",
      "Evaluated once on the test set.",
      "evaluated   once",
      "A validated model.",
      "Severity of disease.",
    ]) {
      expect(hits(text), text).toBe(true);
    }
  });

  it("allows the negated forms and ordinary held-out wording", () => {
    for (const text of [
      "Not validated for clinical use.",
      "Model confidence (not severity or stage)",
      "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 2 time(s))",
      "Descriptive only: a gap of 0.05 on 30 patients.",
    ]) {
      expect(hits(text), text).toBe(false);
    }
  });
});
