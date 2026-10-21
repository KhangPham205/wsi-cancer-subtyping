import type { ReactNode } from "react";
import { formatDateTime, formatInteger, useLang, useT, VI_REVIEW } from "../../i18n";
import type { Lang, MessageKey, TranslateFn } from "../../i18n";
import type { HeldOutTestView } from "../../services/api";
import { buildHeldOutRows, formatCi, heldOutGuard, methodTag, safeInteger, safeNumber } from "./heldOut";
import type { HeldOutGuardContext, HeldOutGuardReason, HeldOutRow } from "./heldOut";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The evaluated held-out block of the ModelCard (16 D-36, UI-SPEC "ModelCard held-out block").
 *
 * Everything shown here passed `heldOutGuard` first: a card that fails it renders no number (S5), a synthetic card renders none
 * either (S4). Numbers go through `heldOut.ts` (`safeNumber`, `formatCi`), so a missing or non-finite value is "n/a", never 0, and a
 * value is never shown without its CI. Catalogue strings localise; backend-authored prose is rendered verbatim with lang="en" as a
 * React text node (no HTML), after any 64-hex run is cut to its 12-character prefix (T-16-59, T-16-61). No held-out number is
 * coloured, ranked, sorted or enlarged (UI-SPEC anti-patterns).
 */

const PREFIX_LENGTH = 12;
const HEX64 = /[0-9a-f]{64}/gi;

/** Backend prose with any 64-hex run cut to its 12-character prefix (the full digest is never in the DOM). */
function safeText(value: string): string {
  return value.replace(HEX64, (hex) => hex.slice(0, PREFIX_LENGTH));
}

function nonEmpty(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// ---- state resolution (UI-SPEC honesty state matrix) -----------------------------------------------------------------------------

/**
 * What the card shows for its held-out test:
 *  - `none`: not evaluated (S0) or no held-out block at all: the Phase 10 row, no block.
 *  - `legacy`: evaluated, but the view carries no Phase 16 field (an older backend, S11): the Phase 10 generic table stays.
 *  - `synthetic` (S4): a SYNTHETIC-TESTED card: the synthetic box, no number.
 *  - `invalid` (S5): the guard failed: the alert box, no number.
 *  - `evaluated` (S1-S3, S6-S9): the block.
 */
export type HeldOutState =
  | { kind: "none" }
  | { kind: "legacy" }
  | { kind: "synthetic" }
  | { kind: "invalid"; reason: HeldOutGuardReason }
  | { kind: "evaluated" };

/** Fields that only a Phase 16 backend sends; none of them present means an older backend. */
const PHASE16_FIELDS = [
  "label",
  "n_patients",
  "n_slides",
  "n_institutions",
  "rerun_count",
  "evaluated_at",
  "test_run_id",
  "class_counts",
  "subject_sha256_prefix",
  "member_weights_sha256_prefix",
] as const;

export function resolveHeldOutState(view: HeldOutTestView | null | undefined, context: HeldOutGuardContext): HeldOutState {
  if (!view || view.status !== "evaluated") {
    return { kind: "none" };
  }
  if (context.honestyLevel === "SYNTHETIC-TESTED") {
    return { kind: "synthetic" };
  }
  if (PHASE16_FIELDS.every((field) => view[field] === undefined || view[field] === null)) {
    return { kind: "legacy" };
  }
  const guard = heldOutGuard(view, context);
  return guard.ok ? { kind: "evaluated" } : { kind: "invalid", reason: guard.reason };
}

/** The Held-out test row value of the two states that show no number: the synthetic box (S4) and the unverifiable alert (S5). */
export function HeldOutRowState({ state }: { state: HeldOutState }): ReactNode {
  const t = useT();
  if (state.kind === "synthetic") {
    return (
      <p className="heldout-synthetic" data-testid="modelcard-held-out-synthetic">
        {t("modelcard.held_out.synthetic")}
      </p>
    );
  }
  if (state.kind === "invalid") {
    // The guard reason is for tests only; it is never shown to the user.
    return (
      <div className="heldout-invalid" role="alert" data-guard-reason={state.reason} data-testid="modelcard-held-out-invalid">
        <p>{t("modelcard.held_out.invalid")}</p>
        <p>{t("modelcard.held_out.invalid_hint")}</p>
      </div>
    );
  }
  return null;
}

// ---- row names -------------------------------------------------------------------------------------------------------------------

const CALIBRATION_ROW = /^(nll|ece_em5|ece_ew10)_(before|after)_t$/;

/** The localised metric name of a row, composed from the catalogue; an unknown entry is labelled by its raw key. */
function rowName(row: HeldOutRow, t: TranslateFn): string {
  const metric = (id: string): string => t(`modelcard.held_out.metric.${id}` as MessageKey);
  if (row.className !== null) {
    return t("modelcard.held_out.metric.pr_auc", { class: row.className });
  }
  switch (row.key) {
    case "roc_auc":
    case "balanced_accuracy":
    case "accuracy":
    case "macro_f1":
      return metric(row.key);
    // The Wilson row keeps the plain name; the CI method column tells the two accuracy rows apart.
    case "accuracy_wilson":
      return metric("accuracy");
    case "brier_before_t":
    case "brier_after_t":
      return t("modelcard.held_out.metric_variant", {
        metric: metric("brier"),
        variant: t(`modelcard.held_out.variant.${row.key.endsWith("before_t") ? "before_t" : "after_t"}` as MessageKey),
      });
  }
  const calibration = CALIBRATION_ROW.exec(row.key);
  if (calibration) {
    return t("modelcard.held_out.metric_variant", {
      metric: metric(calibration[1]),
      variant: t(`modelcard.held_out.variant.${calibration[2]}_t` as MessageKey),
    });
  }
  return safeText(row.key);
}

// ---- table -----------------------------------------------------------------------------------------------------------------------

interface RowsTableProps {
  rows: HeldOutRow[];
  caption: string;
  captionTestId?: string;
  tableTestId?: string;
  lang: Lang;
  t: TranslateFn;
}

function MethodCell({ ciMethod, t }: { ciMethod: string | null; t: TranslateFn }) {
  const tag = methodTag(ciMethod);
  switch (tag.tag) {
    case "bootstrap":
      return <>{t("modelcard.held_out.method.bootstrap")}</>;
    case "wilson":
      return <>{t("modelcard.held_out.method.wilson")}</>;
    case "raw":
      return <span lang="en">{safeText(tag.text)}</span>;
    default:
      return <>{t("modelcard.na")}</>;
  }
}

/** One table of rows under the label caption; the same shape serves the main table and the calibration details. */
function RowsTable({ rows, caption, captionTestId, tableTestId, lang, t }: RowsTableProps) {
  const na = t("modelcard.na");
  return (
    <table className="heldout-table" data-testid={tableTestId}>
      <caption className="heldout-label" data-testid={captionTestId}>
        {caption}
      </caption>
      <thead>
        <tr>
          <th scope="col">{t("modelcard.held_out.col.metric")}</th>
          <th scope="col">{t("modelcard.held_out.col.value")}</th>
          <th scope="col">{t("modelcard.held_out.col.ci")}</th>
          <th scope="col">{t("modelcard.held_out.col.method")}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key}>
            <th scope="row">{rowName(row, t)}</th>
            <td className="heldout-num">{row.value !== null ? safeNumber(row.value, lang, na) : na}</td>
            <td className="heldout-num">{row.ci !== null ? formatCi(row.ci[0], row.ci[1], lang, t) : na}</td>
            <td className="heldout-method">
              <MethodCell ciMethod={row.ciMethod} t={t} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The reason of every undefined row, on a Caption line under its table (S7); the reason is backend prose, verbatim, lang="en". */
function ReasonLines({ rows, t }: { rows: HeldOutRow[]; t: TranslateFn }) {
  return (
    <>
      {rows
        .filter((row) => row.value === null && row.reason !== null)
        .map((row) => (
          <p key={row.key} className="heldout-caption heldout-muted" data-testid="modelcard-held-out-reason">
            <span>{rowName(row, t)}: </span>
            <span lang="en">{safeText(row.reason ?? "")}</span>
          </p>
        ))}
    </>
  );
}

// ---- attention checks -----------------------------------------------------------------------------------------------------------

/** The label in front of a bracketed interval: the rho lines show the interval of the per-slide MEAN, the deletion line the CI of d. */
type CiLabelKey = "modelcard.held_out.ci_of_mean" | "modelcard.held_out.col.ci";

type AttentionLine = readonly [
  key: string,
  messageKey: Extract<MessageKey, `modelcard.held_out.attention_${string}`>,
  ciKey: CiLabelKey,
];

/** The level tokens that select the encoder-and-head randomisation text; any other token falls back to the generic text. */
const PREREGISTERED_STAGE = "instance_encoder";
const PREREGISTERED_LEVEL = "encoder_and_head";

/**
 * The attention lines in a fixed order: randomisation (named by its level when the card carries the known tokens), the
 * attention-head randomisation (only when the card carries its number), deletion, fold stability. A token only selects a catalogue
 * key here; it is never rendered (T-16-112). The attention-head line names no flag and no threshold.
 */
function attentionLines(checks: Record<string, unknown>): AttentionLine[] {
  const named = checks.randomisation_stage === PREREGISTERED_STAGE && checks.randomisation_level === PREREGISTERED_LEVEL;
  const lines: AttentionLine[] = [
    [
      "randomisation_median_rho",
      named ? "modelcard.held_out.attention_randomisation_encoder" : "modelcard.held_out.attention_randomisation",
      "modelcard.held_out.ci_of_mean",
    ],
    ["attention_uv_median_rho", "modelcard.held_out.attention_randomisation_head", "modelcard.held_out.ci_of_mean"],
    ["deletion_d_q10", "modelcard.held_out.attention_deletion", "modelcard.held_out.col.ci"],
    ["fold_stability_median_rho", "modelcard.held_out.attention_fold", "modelcard.held_out.ci_of_mean"],
  ];
  return lines.filter(([key]) => Object.prototype.hasOwnProperty.call(checks, key));
}

/** `0.123 (<ci label>: lo to hi)` for `{value, ci95}`, `0.123 (95 % CI in the held-out report)` for a bare number, n/a when missing. */
function attentionValue(raw: unknown, lang: Lang, t: TranslateFn, ciKey: CiLabelKey): string {
  const na = t("modelcard.na");
  const value = isRecord(raw) ? raw.value : raw;
  const text = safeNumber(value, lang, na);
  if (text === na) {
    return na;
  }
  const ci = isRecord(raw) && Array.isArray(raw.ci95) && raw.ci95.length === 2 ? raw.ci95 : null;
  const lo = ci ? safeNumber(ci[0], lang, na) : na;
  const hi = ci ? safeNumber(ci[1], lang, na) : na;
  if (lo === na || hi === na) {
    return `${text} ${t("modelcard.held_out.ci_in_report")}`;
  }
  // The mean label reads as a phrase and takes a colon; the plain "95 % CI" label of the deletion line does not.
  const label = ciKey === "modelcard.held_out.ci_of_mean" ? `${t(ciKey)}:` : t(ciKey);
  return `${text} (${label} ${lo} ${t("modelcard.held_out.ci_to")} ${hi})`;
}

function AttentionChecks({ view, lang, t }: { view: HeldOutTestView; lang: Lang; t: TranslateFn }) {
  const checks = view.attention_checks;
  const present = isRecord(checks) ? attentionLines(checks) : [];
  if (!isRecord(checks) || present.length === 0) {
    // S8: attention checks were not run for this card's weights; no caveat, no list.
    return (
      <div className="heldout-attention" data-testid="modelcard-held-out-attention">
        <p className="heldout-muted">{t("modelcard.held_out.attention_not_run")}</p>
        {nonEmpty(view.attention_checks_reason) && (
          <p className="heldout-caption heldout-muted" lang="en">
            {safeText(view.attention_checks_reason)}
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="heldout-attention" data-testid="modelcard-held-out-attention">
      <p className="heldout-attention__title">{t("modelcard.held_out.attention_title")}</p>
      <ul className="heldout-attention__list">
        {present.map(([key, messageKey, ciKey]) => (
          <li key={key}>{t(messageKey, { value: attentionValue(checks[key], lang, t, ciKey) })}</li>
        ))}
      </ul>
      <p className="heldout-caveat" data-testid="modelcard-held-out-attention-caveat">
        {t("modelcard.held_out.attention_caveat")}
      </p>
    </div>
  );
}

// ---- provenance ------------------------------------------------------------------------------------------------------------------

/** A 12-character hash prefix (a longer string is cut: no 64-hex digest is ever rendered); anything else is n/a. */
function prefixText(value: unknown, na: string): string {
  return nonEmpty(value) ? safeText(value).slice(0, PREFIX_LENGTH) : na;
}

/** `LUAD 15 · LUSC 15` through `formatInteger`; n/a when the view carries no usable count. */
function classCountsText(value: unknown, lang: Lang, na: string): string {
  if (!isRecord(value)) {
    return na;
  }
  const parts = Object.entries(value)
    .filter((entry): entry is [string, number] => typeof entry[1] === "number" && Number.isFinite(entry[1]))
    .map(([name, count]) => `${safeText(name)} ${formatInteger(count, lang)}`);
  return parts.length > 0 ? parts.join(" · ") : na;
}

function evaluatedAtText(value: unknown, lang: Lang, na: string): string {
  return nonEmpty(value) ? formatDateTime(value, lang) : na;
}

function Provenance({ view, lang, t }: { view: HeldOutTestView; lang: Lang; t: TranslateFn }) {
  const na = t("modelcard.na");
  const items: Array<[string, string]> = [
    [t("modelcard.held_out.prov.run"), nonEmpty(view.test_run_id) ? safeText(view.test_run_id) : na],
    [t("modelcard.held_out.prov.evaluated_at"), evaluatedAtText(view.evaluated_at, lang, na)],
    [t("modelcard.held_out.prov.subject"), prefixText(view.subject_sha256_prefix, na)],
    [t("modelcard.held_out.prov.lock"), prefixText(view.lock_file_sha256_after_prefix, na)],
    [t("modelcard.row.weights_sha"), prefixText(view.member_weights_sha256_prefix, na)],
    [t("modelcard.held_out.prov.classes"), classCountsText(view.class_counts, lang, na)],
  ];
  return (
    <details className="analysis-details heldout-details" data-testid="modelcard-held-out-provenance">
      <summary>{t("modelcard.held_out.provenance")}</summary>
      <dl className="heldout-prov">
        {items.map(([term, value]) => (
          <div key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

// ---- block -----------------------------------------------------------------------------------------------------------------------

export interface HeldOutBlockProps {
  view: HeldOutTestView;
  /** `ModelCardView.weights_sha256_prefix`, for the guard's weights rule. */
  weightsPrefix: string | null | undefined;
  /** `ModelCardView.honesty_level`. */
  honestyLevel: string | null | undefined;
  /** `ModelCardView.task.class_names`: the order of the per-class PR-AUC rows. */
  classOrder: readonly string[];
}

function isViUnverified(lang: Lang): boolean {
  return lang === "vi" && VI_REVIEW.status !== "REVIEWED";
}

export function HeldOutBlock({ view, weightsPrefix, honestyLevel, classOrder }: HeldOutBlockProps): ReactNode {
  const t = useT();
  const [lang] = useLang();
  const state = resolveHeldOutState(view, { weightsPrefix, honestyLevel });
  if (state.kind !== "evaluated") {
    return null;
  }
  const na = t("modelcard.na");
  const count = view.test_access_count;
  const rerunCount = typeof view.rerun_count === "number" && view.rerun_count > 0 ? view.rerun_count : 0;
  const rows = buildHeldOutRows(view, classOrder);
  const tableRows = rows.filter((row) => row.section !== "calibration_detail");
  const label = t("modelcard.held_out.label", {
    n_patients: safeInteger(view.n_patients, lang, na),
    n_institutions: safeInteger(view.n_institutions, lang, na),
    count: safeInteger(count, lang, na),
  });
  const detailRows = rows.filter((row) => row.section === "calibration_detail");
  const methods = Array.from(new Set(rows.map((row) => row.ciMethod).filter(nonEmpty)));
  const [methodsBefore, methodsAfter] = t("modelcard.held_out.ci_methods").split("{methods}");
  const shortcut = view.shortcut_review;
  return (
    <section className="heldout-block" data-testid="modelcard-held-out-block">
      <div className="heldout-heading">
        <h3>
          {t("modelcard.held_out.title")}
          {isViUnverified(lang) && <UnverifiedMark />}
        </h3>
        <span
          className={`analysis-badge screening-badge heldout-badge${count > 1 ? " heldout-badge--caution" : ""}`}
          data-testid="modelcard-held-out-access"
        >
          {t("modelcard.held_out.access_count", { count: safeInteger(count, lang, na) })}
        </span>
        {rerunCount > 0 && (
          <span
            className="analysis-badge screening-badge heldout-badge heldout-badge--caution"
            data-testid="modelcard-held-out-rerun"
          >
            {t("modelcard.held_out.rerun_count", { count: safeInteger(rerunCount, lang, na) })}
          </span>
        )}
      </div>
      {rerunCount > 0 && (
        <p className="heldout-caption heldout-muted" data-testid="modelcard-held-out-rerun-note">
          {t("modelcard.held_out.rerun_note")}
        </p>
      )}
      {count > 1 && (
        <p className="heldout-note heldout-note--caution" data-testid="modelcard-held-out-access-multiple">
          {t("modelcard.held_out.access_multiple")}
        </p>
      )}
      {tableRows.length > 0 && (
        <>
          <RowsTable
            rows={tableRows}
            caption={label}
            captionTestId="modelcard-held-out-label"
            tableTestId="modelcard-metrics-table"
            lang={lang}
            t={t}
          />
          <ReasonLines rows={tableRows} t={t} />
        </>
      )}
      {methods.length > 0 && (
        <p className="heldout-caption heldout-muted" data-testid="modelcard-held-out-ci-methods">
          {methodsBefore}
          <span lang="en">{safeText(methods.join("; "))}</span>
          {methodsAfter}
        </p>
      )}
      {nonEmpty(view.calibration_note) && (
        <p className="heldout-caption" data-testid="modelcard-held-out-calibration-note">
          <span>{t("screening.calibration_note")}: </span>
          <span lang="en">{safeText(view.calibration_note)}</span>
        </p>
      )}
      {nonEmpty(view.comparison_note) && (
        <p className="heldout-caption heldout-muted" lang="en" data-testid="modelcard-held-out-comparison-note">
          {safeText(view.comparison_note)}
        </p>
      )}
      {detailRows.length > 0 && (
        <details className="analysis-details heldout-details" data-testid="modelcard-held-out-calibration-details">
          <summary>{t("modelcard.held_out.calibration_details")}</summary>
          <p className="heldout-caption heldout-muted">
            {t("modelcard.held_out.ece_note", { n_patients: safeInteger(view.n_patients, lang, na) })}
          </p>
          <RowsTable rows={detailRows} caption={label} lang={lang} t={t} />
          <ReasonLines rows={detailRows} t={t} />
        </details>
      )}
      <p className="heldout-note heldout-note--caution" data-testid="modelcard-held-out-small-n">
        {t("modelcard.held_out.small_n", { n_patients: safeInteger(view.n_patients, lang, na) })}
      </p>
      {isRecord(shortcut) && (
        <p className="heldout-note heldout-note--caution" data-testid="modelcard-held-out-shortcut">
          <span className="heldout-note__title">{t("modelcard.held_out.shortcut_title")}</span> {t("modelcard.held_out.shortcut_text")}{" "}
          {nonEmpty(shortcut.note) && <span lang="en">{safeText(shortcut.note)}</span>}
        </p>
      )}
      <AttentionChecks view={view} lang={lang} t={t} />
      <Provenance view={view} lang={lang} t={t} />
    </section>
  );
}
