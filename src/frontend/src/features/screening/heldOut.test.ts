import { describe, expect, it } from "vitest";
import { en } from "../../i18n/en";
import type { MessageKey } from "../../i18n/en";
import type { Lang } from "../../i18n/format";
import { vi as viMessages } from "../../i18n/vi";
import type { HeldOutMetricEntry, HeldOutTestView } from "../../services/api";
import { buildHeldOutRows, formatCi, heldOutGuard, safeNumber } from "./heldOut";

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
