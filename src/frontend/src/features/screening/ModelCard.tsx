import type { ReactNode } from "react";
import { formatInteger, formatNumber, safetyText, useLang, useT } from "../../i18n";
import type { Lang, MessageKey, TranslateFn } from "../../i18n";
import type { ModelCardView, SafetyTextsPayload } from "../../services/api";
import type { CardStatus } from "./screeningState";
import { HeldOutBlock, HeldOutRowState, resolveHeldOutState } from "./HeldOutBlock";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The model card section of the Screening tab (D-38, XAI-04).
 *
 * Every value comes from the `model-card-view/1` projection and is rendered as a React text node (T-10-24-03); nothing about the
 * training protocol, the held-out result or the calibration is worded here, so the card can never be read as better than it is
 * (T-10-24-01). A 64-hex digest is never rendered: the weights hash shows its 12-character prefix and any other digest-like run in
 * a card string is cut to its prefix too (T-10-24-02). Null fields render `modelcard.na`, never 0.
 */

export interface ModelCardProps {
  card: ModelCardView | null;
  status: CardStatus;
  /** The card request failure; an invalid card carries up to three server messages. */
  errorDetail?: Error | null;
  texts: SafetyTextsPayload | null;
  /** Open at first (the Model section shows it as its content). */
  defaultOpen?: boolean;
}

const PREFIX_LENGTH = 12;
const MAX_CARD_MESSAGES = 3;
const HEX64 = /[0-9a-f]{64}/gi;
const NC_LICENCE = /(^|[-_ ])NC([-_ ]|$)/;

/** Card text with any 64-hex run cut to its 12-character prefix (D-38: the full digest is never in the DOM). */
function safeText(value: string): string {
  return value.replace(HEX64, (hex) => hex.slice(0, PREFIX_LENGTH));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function nonEmpty(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function fmt(value: unknown, lang: Lang): string | null {
  return finite(value) ? formatNumber(value, lang, { fractionDigits: 3 }) : null;
}

function ciPair(value: unknown): [number, number] | null {
  return Array.isArray(value) && value.length === 2 && finite(value[0]) && finite(value[1]) ? [value[0], value[1]] : null;
}

function isImageNet(encoder: ModelCardView["encoders"][number]): boolean {
  return (encoder.category ?? "").toLowerCase().includes("imagenet") || encoder.encoder_id.toLowerCase().includes("imagenet");
}

function isNonCommercial(licence: string | null): boolean {
  return licence !== null && NC_LICENCE.test(licence);
}

/** Scalar `key: value` entries of a card object (protocol, provenance); nested values and nulls are skipped. */
function scalarEntries(value: Record<string, unknown> | null | undefined): Array<[string, string]> {
  if (!value) {
    return [];
  }
  const entries: Array<[string, string]> = [];
  for (const [key, item] of Object.entries(value)) {
    if (typeof item === "string" && item.length > 0) {
      entries.push([key, safeText(item)]);
    } else if (typeof item === "number" && Number.isFinite(item)) {
      entries.push([key, String(item)]);
    } else if (typeof item === "boolean") {
      entries.push([key, String(item)]);
    }
  }
  return entries;
}

/** Up to three server messages of an invalid card; the server joins them with " | ", a client may use newlines. */
function cardMessages(error: Error | null | undefined): string[] {
  if (!error) {
    return [];
  }
  return error.message
    .split(/\n| \| /)
    .map((line) => safeText(line.trim()))
    .filter((line) => line.length > 0)
    .slice(0, MAX_CARD_MESSAGES);
}

interface MetricRow {
  name: string;
  value: number;
  ci: [number, number];
}

/** Every held-out entry that is an object with a numeric value (or mean) and a two-number ci95 (Phase 16, D-38). */
function metricRows(heldOut: Record<string, unknown> | undefined): MetricRow[] {
  if (!heldOut) {
    return [];
  }
  const rows: MetricRow[] = [];
  for (const [name, entry] of Object.entries(heldOut)) {
    if (!isRecord(entry)) {
      continue;
    }
    const value = finite(entry.value) ? entry.value : finite(entry.mean) ? entry.mean : null;
    const ci = ciPair(entry.ci95);
    if (value !== null && ci !== null) {
      rows.push({ name: safeText(name), value, ci });
    }
  }
  return rows;
}

type Honesty = { label: string; modifier: string; meaningKey: MessageKey };

function honesty(card: ModelCardView | null, status: CardStatus, t: TranslateFn): Honesty {
  const level = status === "ok" && card ? card.honesty_level : null;
  if (level === "TRAINED-ON-REAL") {
    return { label: level, modifier: "trained", meaningKey: "screening.honesty_meaning.trained" };
  }
  if (level === "SYNTHETIC-TESTED") {
    return { label: level, modifier: "synthetic", meaningKey: "screening.honesty_meaning.synthetic" };
  }
  return { label: t("screening.honesty_unknown"), modifier: "unknown", meaningKey: "screening.honesty_meaning.unknown" };
}

function isUnverified(lang: Lang, texts: SafetyTextsPayload | null, key: string): boolean {
  return lang === "vi" && (texts?.unverified_keys ?? []).includes(key);
}

interface RowProps {
  label: string;
  testId: string;
  emphasis?: boolean;
  children: ReactNode;
}

function Row({ label, testId, emphasis = false, children }: RowProps) {
  const emphasisClass = emphasis ? " modelcard__emphasis" : "";
  return (
    <>
      <dt className={`modelcard__term${emphasisClass}`}>{label}</dt>
      <dd className={`modelcard__value${emphasisClass}`} data-testid={testId}>
        {children}
      </dd>
    </>
  );
}

function ScalarLines({ entries }: { entries: Array<[string, string]> }) {
  return (
    <ul className="modelcard__list modelcard__mono" lang="en">
      {entries.map(([key, value]) => (
        <li key={key}>
          {key}: {value}
        </li>
      ))}
    </ul>
  );
}

function patientCounts(value: ModelCardView["training_data"], lang: Lang): string | null {
  const patients = value?.n_patients;
  if (finite(patients)) {
    return formatInteger(patients, lang);
  }
  if (isRecord(patients)) {
    const parts = Object.entries(patients)
      .filter((entry): entry is [string, number] => finite(entry[1]))
      .map(([name, count]) => `${name} ${formatInteger(count, lang)}`);
    return parts.length > 0 ? parts.join(" · ") : null;
  }
  return null;
}

function EncoderList({ card, texts, lang, t }: { card: ModelCardView; texts: SafetyTextsPayload | null; lang: Lang; t: TranslateFn }) {
  if (card.encoders.length === 0) {
    return <>{t("modelcard.na")}</>;
  }
  const imagenetNote = safetyText(texts, "encoder_note_imagenet");
  return (
    <ul className="modelcard__list">
      {card.encoders.map((encoder, index) => (
        <li key={`${index}-${encoder.encoder_id}`}>
          <span className="modelcard__mono">{encoder.encoder_id}</span>
          {nonEmpty(encoder.license) && <span lang="en"> · {encoder.license}</span>}
          {isNonCommercial(encoder.license) && (
            <>
              {" "}
              <span
                className="analysis-badge screening-badge screening-badge--unknown modelcard__nc-badge"
                data-testid="modelcard-license-nc"
              >
                {t("modelcard.license_nc")}
              </span>
            </>
          )}
          {nonEmpty(encoder.note) && (
            <p className="screening-caption muted" lang="en">
              {safeText(encoder.note)}
            </p>
          )}
          {isImageNet(encoder) && imagenetNote !== null && (
            <p className="screening-caption muted" data-testid="modelcard-encoder-note">
              {imagenetNote}
              {isUnverified(lang, texts, "encoder_note_imagenet") && <UnverifiedMark />}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}

function CalibrationValue({ card, lang, t }: { card: ModelCardView; lang: Lang; t: TranslateFn }) {
  const calibration = card.calibration;
  if (!isRecord(calibration)) {
    return <>{t("modelcard.na")}</>;
  }
  const method = nonEmpty(calibration.method) ? safeText(calibration.method) : null;
  const temperature = calibration.temperature;
  let summary: string | null = method;
  if (method === "temperature" && finite(temperature)) {
    summary = t("screening.tag.calibrated_t", { t: formatNumber(temperature, lang, { significantDigits: 3 }) });
  } else if (method !== null && finite(temperature)) {
    summary = `${method} · T = ${formatNumber(temperature, lang, { significantDigits: 3 })}`;
  }
  const caveats: Array<[string, string, unknown]> = [
    ["modelcard-calibration-qualification", "qualification", calibration.qualification],
    ["modelcard-calibration-note", "note", calibration.note],
    ["modelcard-calibration-transfer-note", "transfer_note", calibration.transfer_note],
  ];
  return (
    <>
      <span>{summary ?? t("modelcard.na")}</span>
      {caveats.map(([testId, key, text]) =>
        nonEmpty(text) ? (
          <p key={key} className="screening-caption modelcard__caveat" lang="en" data-testid={testId}>
            {safeText(text)}
          </p>
        ) : null,
      )}
    </>
  );
}

function CvValue({ card, lang, t }: { card: ModelCardView; lang: Lang; t: TranslateFn }) {
  const estimate = card.cv_estimate;
  const mean = fmt(estimate?.mean, lang);
  if (!estimate || mean === null) {
    return <>{t("modelcard.na")}</>;
  }
  const ci = ciPair(estimate.ci95);
  const interval = ci ? ` (${t("modelcard.ci95")} ${fmt(ci[0], lang)}–${fmt(ci[1], lang)})` : "";
  return (
    <>
      {mean}
      {interval}
      {nonEmpty(estimate.label) && (
        <>
          {" · "}
          <span lang="en" data-testid="modelcard-cv-label">
            {safeText(estimate.label)}
          </span>
        </>
      )}
    </>
  );
}

function HeldOutValue({ card, t }: { card: ModelCardView; t: TranslateFn }) {
  const heldOut = card.metrics?.held_out_test;
  if (!heldOut || !nonEmpty(heldOut.text)) {
    return <>{t("modelcard.na")}</>;
  }
  const evaluated = heldOut.status === "evaluated";
  return (
    <>
      <span lang="en">{safeText(heldOut.text)}</span>{" "}
      <span className="analysis-badge screening-badge modelcard__held-out-badge" data-testid="modelcard-held-out-badge">
        {t(evaluated ? "modelcard.held_out.evaluated" : "modelcard.held_out.not_evaluated")}
      </span>
    </>
  );
}

function MetricsTable({ rows, lang, t }: { rows: MetricRow[]; lang: Lang; t: TranslateFn }) {
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="table-scroll modelcard__metrics-wrap">
      <table className="modelcard__metrics" data-testid="modelcard-metrics-table">
        <thead>
          <tr>
            <th scope="col">{t("modelcard.metrics.name")}</th>
            <th scope="col">{t("modelcard.metrics.value")}</th>
            <th scope="col">{t("modelcard.ci95")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name} data-testid="modelcard-metric-row">
              <td lang="en">{row.name}</td>
              <td>{fmt(row.value, lang)}</td>
              <td>
                {fmt(row.ci[0], lang)}–{fmt(row.ci[1], lang)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CardStatement({ card, lang, t }: { card: ModelCardView; lang: Lang; t: TranslateFn }) {
  const statement = card.task?.scope_statement;
  const own = statement?.[lang];
  const text = nonEmpty(own) ? own : statement?.en;
  if (!nonEmpty(text)) {
    return null;
  }
  const textLang = nonEmpty(own) ? lang : "en";
  return (
    <div className="modelcard__statement" data-testid="modelcard-card-statement">
      <p className="modelcard__statement-label">{t("modelcard.card_statement")}</p>
      <p lang={textLang}>{safeText(text)}</p>
    </div>
  );
}

function CardBody({ card, texts, lang, t }: { card: ModelCardView; texts: SafetyTextsPayload | null; lang: Lang; t: TranslateFn }) {
  const training = card.training_data;
  const trainingParts = [training?.dataset, training?.source, training?.gdc_data_release].filter(nonEmpty).map(safeText);
  const architecture = card.architecture?.description ?? card.architecture?.name ?? null;
  const protocol = scalarEntries(card.protocol);
  const provenance = scalarEntries(card.provenance);
  const prefix = nonEmpty(card.weights_sha256_prefix) ? card.weights_sha256_prefix.slice(0, PREFIX_LENGTH) : null;
  const na = t("modelcard.na");
  const patients = patientCounts(training, lang);
  const heldOutNote = card.metrics?.held_out_test?.note;
  const heldOut = card.metrics?.held_out_test;
  const heldOutState = resolveHeldOutState(heldOut, { weightsPrefix: card.weights_sha256_prefix, honestyLevel: card.honesty_level });
  // The evaluated block (Phase 16) sits between the Held-out test row and the Calibration row, so the grid is split in two lists
  // around it; every other state keeps one grid (a `<div>` is not valid free content inside a `<dl>`).
  const upper = (
    <>
      <Row label={t("modelcard.row.version")} testId="modelcard-row-version">
        {nonEmpty(card.model_version) ? safeText(card.model_version) : na}
        {nonEmpty(card.variant) && <span lang="en"> ({safeText(card.variant)})</span>}
      </Row>
      <Row label={t("modelcard.row.architecture")} testId="modelcard-row-architecture">
        <span lang="en">{nonEmpty(architecture) ? safeText(architecture) : na}</span>
      </Row>
      <Row label={t("modelcard.row.encoders")} testId="modelcard-row-encoders">
        <EncoderList card={card} texts={texts} lang={lang} t={t} />
      </Row>
      <Row label={t("modelcard.row.training_data")} testId="modelcard-row-training-data">
        <span lang="en">{trainingParts.length > 0 ? trainingParts.join(" · ") : na}</span>
      </Row>
      <Row label={t("modelcard.row.patients")} testId="modelcard-row-patients">
        {patients ?? na}
      </Row>
      <Row label={t("modelcard.row.slides")} testId="modelcard-row-slides">
        {finite(training?.n_slides) ? formatInteger(training.n_slides, lang) : na}
      </Row>
      <Row label={t("modelcard.row.institutions")} testId="modelcard-row-institutions">
        {finite(training?.n_institutions) ? formatInteger(training.n_institutions, lang) : na}
      </Row>
      <Row label={t("modelcard.row.cv_roc_auc")} testId="modelcard-row-cv">
        <CvValue card={card} lang={lang} t={t} />
      </Row>
      <Row label={t("modelcard.row.held_out_test")} testId="modelcard-held-out" emphasis>
        {heldOutState.kind === "synthetic" || heldOutState.kind === "invalid" ? (
          // S4 and S5 show no number and not the card text (UI-SPEC honesty state matrix).
          <HeldOutRowState state={heldOutState} />
        ) : (
          <>
            <HeldOutValue card={card} t={t} />
            {nonEmpty(heldOutNote) && (
              <p className="screening-caption muted" lang="en" data-testid="modelcard-held-out-note">
                {safeText(heldOutNote)}
              </p>
            )}
          </>
        )}
      </Row>
    </>
  );
  const lower = (
    <>
      <Row label={t("modelcard.row.calibration")} testId="modelcard-row-calibration">
        <CalibrationValue card={card} lang={lang} t={t} />
      </Row>
      <Row label={t("modelcard.row.limitations")} testId="modelcard-row-limitations">
        {card.limitations.length === 0 ? (
          na
        ) : (
          <ul className="modelcard__list modelcard__limitations" lang="en" data-testid="modelcard-limitations">
            {card.limitations.map((limitation, index) => (
              <li key={index}>{safeText(limitation)}</li>
            ))}
          </ul>
        )}
      </Row>
    </>
  );
  const technical = (
    <>
      <Row label={t("modelcard.row.protocol")} testId="modelcard-row-protocol">
        {protocol.length > 0 ? <ScalarLines entries={protocol} /> : na}
      </Row>
      <Row label={t("modelcard.row.provenance")} testId="modelcard-row-provenance">
        {provenance.length > 0 ? <ScalarLines entries={provenance} /> : na}
      </Row>
      <Row label={t("modelcard.row.weights_sha")} testId="modelcard-sha-prefix-row">
        {prefix !== null ? (
          <span className="modelcard__mono" data-testid="modelcard-sha-prefix">
            {prefix}
          </span>
        ) : (
          na
        )}
      </Row>
    </>
  );
  return (
    <>
      {heldOutState.kind === "evaluated" && heldOut ? (
        <>
          <dl className="metadata-grid modelcard__grid">{upper}</dl>
          <HeldOutBlock
            view={heldOut}
            weightsPrefix={card.weights_sha256_prefix}
            honestyLevel={card.honesty_level}
            classOrder={card.task?.class_names ?? []}
          />
          <dl className="metadata-grid modelcard__grid modelcard__grid--after-block">{lower}</dl>
        </>
      ) : (
        <dl className="metadata-grid modelcard__grid">
          {upper}
          {lower}
        </dl>
      )}
      {heldOutState.kind === "legacy" && <MetricsTable rows={metricRows(heldOut)} lang={lang} t={t} />}
      <CardStatement card={card} lang={lang} t={t} />
      <details className="analysis-details" data-testid="modelcard-technical">
        <summary>{t("analysis.details.technical")}</summary>
        <dl className="metadata-grid modelcard__grid">{technical}</dl>
      </details>
      <details className="analysis-details modelcard__label-source" lang="en" data-testid="modelcard-label-source">
        <summary>{t("modelcard.row.label_source")}</summary>
        <p>{nonEmpty(training?.label_source) ? safeText(training.label_source) : na}</p>
      </details>
    </>
  );
}

function StateBox({ status, errorDetail, t }: { status: CardStatus; errorDetail: Error | null | undefined; t: TranslateFn }) {
  if (status === "loading") {
    return (
      <p className="screening-caption muted" role="status" data-testid="modelcard-loading">
        {t("modelcard.loading")}
      </p>
    );
  }
  if (status === "invalid") {
    return (
      <div className="analysis-unavailable modelcard__invalid" data-testid="modelcard-invalid">
        <p>{t("screening.card_invalid")}</p>
        {cardMessages(errorDetail).map((message, index) => (
          <p key={index} className="modelcard__mono" lang="en" data-testid="modelcard-invalid-message">
            {message}
          </p>
        ))}
      </div>
    );
  }
  return (
    <p className="analysis-unavailable" data-testid="modelcard-missing">
      {t("screening.card_missing")}
    </p>
  );
}

export function ModelCard({ card, status, errorDetail, texts, defaultOpen = false }: ModelCardProps) {
  const t = useT();
  const [lang] = useLang();
  const showCard = status === "ok" && card !== null;
  const badge = honesty(card, status, t);
  return (
    <details className="modelcard analysis-details" data-testid="modelcard" open={defaultOpen}>
      <summary className="modelcard__summary">
        <span className="modelcard__title">{t("modelcard.title")}</span>{" "}
        <span
          className={`analysis-badge screening-badge screening-badge--${badge.modifier}`}
          data-testid="modelcard-honesty-badge"
        >
          {badge.label}
        </span>
      </summary>
      <p className="screening-caption muted modelcard__meaning" data-testid="modelcard-honesty-meaning">
        {t(badge.meaningKey)}
      </p>
      {showCard && nonEmpty(card.honesty_note) && (
        <p className="screening-caption muted" lang="en" data-testid="modelcard-honesty-note">
          {safeText(card.honesty_note)}
        </p>
      )}
      {showCard ? <CardBody card={card} texts={texts} lang={lang} t={t} /> : <StateBox status={status} errorDetail={errorDetail} t={t} />}
    </details>
  );
}
