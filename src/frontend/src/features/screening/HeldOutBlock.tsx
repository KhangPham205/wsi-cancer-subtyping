import type { ReactNode } from "react";
import { useLang, useT, VI_REVIEW } from "../../i18n";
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
      {tableRows.length > 0 && (
        <RowsTable
          rows={tableRows}
          caption={label}
          captionTestId="modelcard-held-out-label"
          tableTestId="modelcard-metrics-table"
          lang={lang}
          t={t}
        />
      )}
      <p className="heldout-note heldout-note--caution" data-testid="modelcard-held-out-small-n">
        {t("modelcard.held_out.small_n", { n_patients: safeInteger(view.n_patients, lang, na) })}
      </p>
    </section>
  );
}
