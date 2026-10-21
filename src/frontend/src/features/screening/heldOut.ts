/**
 * The held-out display layer as pure functions, shared by ModelCard and AnalysisPanel (16 D-36, UI-SPEC "Client guard").
 *
 * No React, no fetching, no browser globals. Three jobs:
 *  - `heldOutGuard`: the client twin of the card validator (16 D-33). A card that fails any of the six rules shows no held-out
 *    number (UI-SPEC S4/S5), whatever the backend sent.
 *  - `buildHeldOutRows`: the fixed-order metric rows of the evaluated block. A value is never shown without its CI and a missing or
 *    non-finite value is never turned into 0: such a row keeps its place and renders "n/a" with its reason (S7).
 *  - number formatting: every number goes through `i18n/format.ts` (`formatNumber` / `formatInteger`), never `toFixed` and never a
 *    percent style (UI-SPEC "Number formatting").
 */

import type { TranslateFn } from "../../i18n";
import { formatInteger, formatNumber } from "../../i18n/format";
import type { Lang } from "../../i18n/format";
import { isHeldOutMetricEntry } from "../../services/api";
import type { HeldOutTestView } from "../../services/api";

/** The honesty level a card must carry before any held-out number is shown (rule 1). */
const TRAINED_ON_REAL = "TRAINED-ON-REAL";
const SYNTHETIC_TESTED = "SYNTHETIC-TESTED";
/** The label of every held-out number starts with this (16 D-01, `wsi_ai.evaluation.wording.HELD_OUT_LABEL_PREFIX`). */
const LABEL_PREFIX = "held-out estimate";
/** A card text must not claim the test was evaluated once when it was accessed more than once (D-02, rule 6). */
const ONCE_PHRASE = /evaluated\s+once/i;

export type HeldOutGuardReason = "label" | "count" | "honesty" | "n_patients" | "weights" | "text_once";

/** `synthetic` is true only for a SYNTHETIC-TESTED card (the S4 state); every other failure is S5. */
export type HeldOutGuardResult = { ok: true } | { ok: false; reason: HeldOutGuardReason; synthetic: boolean };

export interface HeldOutGuardContext {
  /** `ModelCardView.weights_sha256_prefix` (null or undefined: rule 5 is skipped; a non-empty prefix requires the block to carry the same one). */
  weightsPrefix: string | null | undefined;
  /** `ModelCardView.honesty_level`. */
  honestyLevel: string | null | undefined;
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

/**
 * The six UI-SPEC client-guard rules, checked in order; the first failure names the reason. Call it for a view whose status is
 * "evaluated": a not-yet-evaluated view carries no label and fails rule 3, and callers render S0 before they get here.
 */
export function heldOutGuard(view: HeldOutTestView, context: HeldOutGuardContext): HeldOutGuardResult {
  const fail = (reason: HeldOutGuardReason): HeldOutGuardResult => ({
    ok: false,
    reason,
    synthetic: context.honestyLevel === SYNTHETIC_TESTED,
  });
  // 1. Only a card trained on real data may show held-out numbers; a synthetic card goes to S4, anything else to S5.
  if (context.honestyLevel !== TRAINED_ON_REAL) {
    return fail("honesty");
  }
  // 2. The access count is an integer of at least 1: it is always rendered from this number, never typed into a text.
  const count = view.test_access_count;
  if (typeof count !== "number" || !Number.isInteger(count) || count < 1) {
    return fail("count");
  }
  // 3. The label says "held-out estimate", so the number cannot pass for the model-selection estimate.
  if (typeof view.label !== "string" || !view.label.startsWith(LABEL_PREFIX)) {
    return fail("label");
  }
  // 4. At least one test patient.
  const nPatients = view.n_patients;
  if (typeof nPatients !== "number" || !Number.isFinite(nPatients) || nPatients < 1) {
    return fail("n_patients");
  }
  // 5. The block was computed for the weights this card describes. Fail closed (IN-05a): when the card has a weights prefix, the
  //    block must carry the same one; a missing, empty or differing block prefix fails. A card without a prefix (null or undefined,
  //    as the AnalysisPanel passes) skips the rule.
  if (isNonEmptyString(context.weightsPrefix) && view.member_weights_sha256_prefix !== context.weightsPrefix) {
    return fail("weights");
  }
  // 6. A repeated access never reads "evaluated once".
  if (count > 1 && typeof view.text === "string" && ONCE_PHRASE.test(view.text)) {
    return fail("text_once");
  }
  return { ok: true };
}

// ---- number formatting ---------------------------------------------------------------------------------------------------------

/** A held-out number with three decimals (EN `0.857`, VI `0,857`); anything not a finite number renders `na`, never 0. */
export function safeNumber(value: unknown, lang: Lang, na: string): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return na;
  }
  try {
    return formatNumber(value, lang, { fractionDigits: 3 });
  } catch (error) {
    if (error instanceof RangeError) {
      return na;
    }
    throw error;
  }
}

/** A count (patients, institutions, accesses); anything not a finite number renders `na`, never 0. */
export function safeInteger(value: unknown, lang: Lang, na: string): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return na;
  }
  try {
    return formatInteger(value, lang);
  } catch (error) {
    if (error instanceof RangeError) {
      return na;
    }
    throw error;
  }
}

/**
 * A 95 % CI as text: `{lo}–{hi}` (en dash) when `lo >= 0`, else `{lo} {to} {hi}` so a negative bound stays readable. A bound that
 * is not a finite number renders the whole interval as "n/a": half an interval is never shown.
 */
export function formatCi(lo: unknown, hi: unknown, lang: Lang, t: TranslateFn): string {
  const na = t("modelcard.na");
  if (typeof lo !== "number" || typeof hi !== "number" || !Number.isFinite(lo) || !Number.isFinite(hi)) {
    return na;
  }
  const loText = safeNumber(lo, lang, na);
  const hiText = safeNumber(hi, lang, na);
  if (loText === na || hiText === na) {
    return na;
  }
  return lo >= 0 ? `${loText}–${hiText}` : `${loText} ${t("modelcard.held_out.ci_to")} ${hiText}`;
}

/** What the CI-method cell shows: a catalogue tag for the two known methods, the raw string for any other, nothing when absent. */
export type MethodTag = { tag: "bootstrap" } | { tag: "wilson" } | { tag: "raw"; text: string } | { tag: "none" };

export function methodTag(ciMethod: string | null | undefined): MethodTag {
  if (typeof ciMethod !== "string" || ciMethod.trim().length === 0) {
    return { tag: "none" };
  }
  const lower = ciMethod.toLowerCase();
  if (lower.includes("bootstrap")) {
    return { tag: "bootstrap" };
  }
  if (lower.includes("wilson")) {
    return { tag: "wilson" };
  }
  return { tag: "raw", text: ciMethod };
}

// ---- rows ------------------------------------------------------------------------------------------------------------------------

/** `headline`: the main table; `calibration_detail`: NLL and the two ECE variants (collapsed block); `other`: any further entry. */
export type HeldOutRowSection = "headline" | "calibration_detail" | "other";

export interface HeldOutRow {
  /** The flattened key of the view (`roc_auc`, `pr_auc_LUAD`, `brier_after_t`, ...). */
  key: string;
  section: HeldOutRowSection;
  /** Null when the entry has no usable value or no usable CI: a number is never shown without its CI. */
  value: number | null;
  ci: [number, number] | null;
  /** The entry's `ci_method` verbatim (null when absent); render it with `methodTag`. */
  ciMethod: string | null;
  /** The entry's `reason` when it states why the metric is undefined. */
  reason: string | null;
  /** The class of a `pr_auc_<CLASS>` row. */
  className: string | null;
}

const FIXED_BEFORE_PR_AUC = ["roc_auc", "balanced_accuracy", "accuracy", "accuracy_wilson", "macro_f1"] as const;
const BRIER_KEYS = ["brier_before_t", "brier_after_t"] as const;
const CALIBRATION_DETAIL_KEY = /^(?:nll|ece_em5|ece_ew10)_(?:before|after)_t$/;

function finiteOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function finiteCi(value: unknown): [number, number] | null {
  if (!Array.isArray(value) || value.length !== 2) {
    return null;
  }
  const lo = finiteOrNull(value[0]);
  const hi = finiteOrNull(value[1]);
  return lo === null || hi === null ? null : [lo, hi];
}

function stringOrNull(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** A row from an entry-like object. A value without a usable CI (or a CI without a value) leaves both cells empty (S7). */
function toRow(key: string, section: HeldOutRowSection, raw: Record<string, unknown>, className: string | null): HeldOutRow {
  const value = finiteOrNull(raw.value);
  const ci = finiteCi(raw.ci95);
  const usable = value !== null && ci !== null;
  return {
    key,
    section,
    value: usable ? value : null,
    ci: usable ? ci : null,
    ciMethod: stringOrNull(raw.ci_method),
    reason: stringOrNull(raw.reason),
    className,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * The held-out rows in the fixed UI-SPEC order, never sorted by value: `roc_auc`, `balanced_accuracy`, `accuracy`,
 * `accuracy_wilson`, `macro_f1`, `pr_auc_<CLASS>` in `classOrder`, `brier_before_t`, `brier_after_t`; then the other entries that
 * are objects with `value` and `ci95` in key order (NLL and the ECE variants as `calibration_detail`, anything else as `other`,
 * labelled by its raw key). A named row whose entry is an object keeps its place even when malformed (n/a, never 0); a key that is
 * not an entry (`status`, `class_counts`, `attention_checks`, ...) is ignored. No entry gives an empty list.
 */
export function buildHeldOutRows(view: HeldOutTestView, classOrder: readonly string[]): HeldOutRow[] {
  const source = view as Record<string, unknown>;
  const rows: HeldOutRow[] = [];
  const seen = new Set<string>();

  const take = (key: string, section: HeldOutRowSection, className: string | null = null): void => {
    const raw = source[key];
    if (seen.has(key) || !isRecord(raw)) {
      return;
    }
    seen.add(key);
    rows.push(toRow(key, section, raw, className));
  };

  for (const key of FIXED_BEFORE_PR_AUC) {
    take(key, "headline");
  }
  for (const className of classOrder) {
    take(`pr_auc_${className}`, "headline", className);
  }
  for (const key of BRIER_KEYS) {
    take(key, "headline");
  }
  for (const key of Object.keys(source)) {
    if (seen.has(key) || !isHeldOutMetricEntry(source[key])) {
      continue;
    }
    take(key, CALIBRATION_DETAIL_KEY.test(key) ? "calibration_detail" : "other");
  }
  return rows;
}

// ---- banned wording (D-30) -------------------------------------------------------------------------------------------------------

// A clause is delimited by sentence punctuation or a line break; "validated" is allowed only in a clause that already contains
// "not" before it ("not clinically validated"), as in the Python list.
const CLAUSE_START = "(?:^|[.;:!?\\n])";
const NO_NOT_BEFORE = "(?:(?!\\bnot\\b)[^.;:!?\\n])*";

/**
 * The D-30 phrase patterns for held-out text. keep equal to the wsi_ai.evaluation.wording list (D-30): `HELD_OUT_BANNED_PATTERNS` in
 * `src/ai/wsi_ai/evaluation/wording.py` (every Phase 9 phrase, then state-of-the-art, clinically proven, diagnostic accuracy,
 * "validated" unless negated, "severity" unless inside "not severity", and the once-phrase). Used by the catalogue tests over every
 * new EN and VI string (T-16-51); it is not applied to backend-authored text, which the backend checks itself.
 */
export const HELD_OUT_BANNED_PATTERNS: readonly RegExp[] = [
  /no difference/i,
  /equivalent/i,
  /outperform/i,
  /proves/i,
  /state-of-the-art/i,
  /clinically proven/i,
  /diagnostic accuracy/i,
  new RegExp(`${CLAUSE_START}${NO_NOT_BEFORE}validated`, "im"),
  /(?<!not )severity/i,
  /evaluated\s+once/i,
];
