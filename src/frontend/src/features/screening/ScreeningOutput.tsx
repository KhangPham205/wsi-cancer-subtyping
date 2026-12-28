import type { ReactNode } from "react";
import { en, formatNumber, formatPercent, safetyText, useLang, useT } from "../../i18n";
import type { Lang, MessageKey, TranslateFn } from "../../i18n";
import { ApiError } from "../../services/api";
import type { ModelCardView, ModelInfo, SafetyTextsPayload, ScreeningResponse } from "../../services/api";
import type { ResultSection } from "../../routes";
import { modelLabel, modelShortId } from "../analysis/modelLabels";
import type { AnalysisSelection, ScreeningStateName, ScreeningView } from "./screeningState";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The Screening output card and the honest message of every D-36 row (D-35 item 3, D-37).
 *
 * Only the `ready` row renders a predicted subtype and a confidence; every other row renders its own message and no percentage
 * (P6, T-10-22-02). All strings are React text nodes (T-10-22-03), every percentage goes through `formatPercent` (R-44), and the
 * calibrated-ness of the confidence is decided by `confidence_kind` alone, never by a method value (D-22, R-30).
 */

export interface ScreeningOutputProps {
  view: ScreeningView;
  selection: AnalysisSelection;
  screening: ScreeningResponse | null;
  card: ModelCardView | null;
  texts: SafetyTextsPayload | null;
  /** The screening request failure, for the code of the `screening_error` row. */
  screeningError?: Error | null;
  /** The model-card request failure, for the (at most 3) server messages of an invalid card. */
  cardError?: Error | null;
  /** Opens another results section; without it the summary shows no buttons. */
  onSection?: (section: ResultSection) => void;
  /** Opens the Analyze tab, offered when there is no current result. */
  onAnalyze?: () => void;
}

const ANALYZE_STATES: ReadonlySet<ScreeningStateName> = new Set(["no_patch_data", "no_inference", "stale", "inference_running"]);

/** States that describe why there is no fresh result; they still show the scope note and class list once a model is known (D-37). */
const PRE_INFERENCE_STATES: ReadonlySet<ScreeningStateName> = new Set([
  "stale",
  "no_patch_data",
  "inference_running",
  "no_inference",
]);

const MAX_CARD_MESSAGES = 3;

/** Percent string for one probability, or null when the value is not a finite probability (never an invented 0). */
function percentOrNull(value: number | undefined, lang: Lang): string | null {
  if (typeof value !== "number") {
    return null;
  }
  try {
    return formatPercent(value, lang);
  } catch {
    return null;
  }
}

/** CSS width of a bar. `en` always yields a valid CSS percentage; an invalid value draws an empty bar. */
function barWidth(value: number | undefined): string {
  if (typeof value !== "number") {
    return "0px";
  }
  try {
    return formatPercent(value, "en");
  } catch {
    return "0px";
  }
}

function isUnverified(lang: Lang, texts: SafetyTextsPayload | null, key: string | null): boolean {
  return lang === "vi" && key !== null && (texts?.unverified_keys ?? []).includes(key);
}

/** The safety-text key behind `scope_source` ("safety_texts:scope_note" -> "scope_note"). */
function scopeKey(source: string): string {
  const index = source.indexOf(":");
  return index >= 0 ? source.slice(index + 1) : source;
}

function errorKey(code: string): MessageKey {
  const key = `error.${code}`;
  return Object.prototype.hasOwnProperty.call(en, key) ? (key as MessageKey) : "error.unknown";
}

function errorCode(error: Error | null | undefined): string {
  return error instanceof ApiError && error.code ? error.code : "unknown";
}

/**
 * Up to three non-empty server messages of a card failure; shown as data, EN, in mono. The backend joins its messages with
 * " | " (`screening_service._read_card`); newlines are accepted too, as `ModelCard` does.
 */
function cardMessages(error: Error | null | undefined): string[] {
  if (!(error instanceof ApiError)) {
    return [];
  }
  return error.message
    .split(/\n| \| /)
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .slice(0, MAX_CARD_MESSAGES);
}

function conjunction(lang: Lang): string {
  return lang === "vi" ? " và " : " and ";
}

/** "A", "A and B", "A, B and C" (the VI conjunction is part of the unverified `scope_note` rendering). */
function joinClassList(names: string[], lang: Lang): string {
  return names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")}${conjunction(lang)}${names[names.length - 1]}`;
}

function modelClassNames(selection: AnalysisSelection, card: ModelCardView | null, lang: Lang): string[] {
  const names = selection.model?.class_names ?? [];
  const display = card?.task?.class_display_names ?? {};
  return names.map((name) => display[name]?.[lang] ?? name);
}

function ClassChips({ names, label, unverified }: { names: string[]; label: string; unverified: boolean }) {
  return (
    <div className="screening-classes">
      <p className="screening-caption muted">{label}</p>
      <ul className="screening-chips" data-testid="screening-class-list">
        {names.map((name, index) => (
          <li key={`${index}-${name}`} className="screening-chip">
            {name}
          </li>
        ))}
      </ul>
      {unverified && <UnverifiedMark />}
    </div>
  );
}

function Spinner() {
  return <span className="screening-spinner" aria-hidden="true" />;
}

function honestyBadge(
  screening: ScreeningResponse,
  view: ScreeningView,
  t: TranslateFn,
): { label: string; modifier: string; meaningKey: MessageKey } {
  const level = view.cardStatus === "missing" || view.cardStatus === "invalid" ? null : screening.honesty_level;
  if (level === "TRAINED-ON-REAL") {
    return { label: level, modifier: "trained", meaningKey: "screening.honesty_meaning.trained" };
  }
  if (level === "SYNTHETIC-TESTED") {
    return { label: level, modifier: "synthetic", meaningKey: "screening.honesty_meaning.synthetic" };
  }
  return { label: t("screening.honesty_unknown"), modifier: "unknown", meaningKey: "screening.honesty_meaning.unknown" };
}

function CardStatusLine({ view, cardError, t }: { view: ScreeningView; cardError: Error | null | undefined; t: TranslateFn }) {
  if (view.cardStatus === "missing") {
    return (
      <p className="analysis-unavailable screening-state" data-testid="screening-card-missing">
        {t("screening.card_missing")}
      </p>
    );
  }
  if (view.cardStatus === "invalid") {
    const messages = cardMessages(cardError);
    return (
      <div className="screening-state" data-testid="screening-card-invalid">
        <p className="error" role="alert">
          {t("screening.card_invalid")}
        </p>
        {messages.map((message, index) => (
          <p key={index} className="screening-mono" lang="en">
            {message}
          </p>
        ))}
      </div>
    );
  }
  return null;
}

/**
 * The model that produced the shown result (20E-01 U6), short: its variant and role, plus the Experimental badge for an
 * experimental model, so an M1 result is never mistaken for the deployed model. The full name and the raw id are in Technical
 * details. Neutral wording only (never better/worse/best).
 */
function ModelLine({ model, t }: { model: ModelInfo | null; t: TranslateFn }) {
  if (!model) {
    return null;
  }
  return (
    <p className="screening-model" data-testid="screening-model">
      <span className="muted">{t("screening.model.used")}: </span>
      <span title={model.model_id}>
        {modelShortId(model)}
        {model.deployed === true && ` (${t("screening.model.deployed")})`}
      </span>{" "}
      {model.experimental === true && (
        <span className="analysis-badge" data-testid="screening-model-experimental">
          {t("analysis.model.experimental_badge")}
        </span>
      )}
    </p>
  );
}

function ConfidenceBars({
  screening,
  values,
  lang,
  t,
  testId,
}: {
  screening: ScreeningResponse;
  values: Record<string, number>;
  lang: Lang;
  t: TranslateFn;
  testId?: string;
}) {
  const { prediction } = screening;
  // class_names order, never sorted by value, so equal probabilities cannot reorder (XAI-04 adjacency).
  return (
    <ul className="analysis-probs" data-testid={testId}>
      {prediction.class_names.map((name) => {
        const display = prediction.class_display_names[name] ?? name;
        const shown = percentOrNull(values[name], lang);
        return (
          <li key={name} data-class={name} className={name === prediction.predicted_class ? "analysis-probs__top" : undefined}>
            <span className="analysis-probs__name" title={display}>
              {display}
            </span>
            <span className="analysis-probs__bar">
              <span style={{ width: barWidth(values[name]) }} />
            </span>
            <span className="analysis-probs__value">{shown ?? t("modelcard.na")}</span>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Every class score on one bar, so a near-even result looks near-even. The bar is decoration: the list below it carries the
 * names and the numbers. Class order is class_names order, never sorted by value (XAI-04 adjacency).
 */
function ConfidenceSplit({ screening, lang, t }: { screening: ScreeningResponse; lang: Lang; t: TranslateFn }) {
  const { prediction } = screening;
  const top = (name: string) => name === prediction.predicted_class;
  return (
    <>
      <div className="score-split" aria-hidden="true">
        {prediction.class_names.map((name) => (
          <span
            key={name}
            className={top(name) ? "score-split__part score-split__part--top" : "score-split__part"}
            style={{ width: barWidth(prediction.confidence[name]) }}
          />
        ))}
      </div>
      <ul className="score-list">
        {prediction.class_names.map((name) => {
          const display = prediction.class_display_names[name] ?? name;
          return (
            <li key={name} data-class={name} className={top(name) ? "score-list__item score-list__item--top" : "score-list__item"}>
              <span className="score-list__value">{percentOrNull(prediction.confidence[name], lang) ?? t("modelcard.na")}</span>{" "}
              <span className="score-list__name">{display}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

function calibrationTag(screening: ScreeningResponse, lang: Lang, t: TranslateFn): string {
  if (screening.prediction.confidence_kind !== "calibrated") {
    return t("screening.tag.uncalibrated");
  }
  const temperature = screening.prediction.calibration?.temperature;
  return typeof temperature === "number" && Number.isFinite(temperature)
    ? t("screening.tag.calibrated_t", { t: formatNumber(temperature, lang, { significantDigits: 3 }) })
    : t("screening.tag.calibrated");
}

function CalibrationTag({ screening, lang, t }: { screening: ScreeningResponse; lang: Lang; t: TranslateFn }) {
  const modifier = screening.prediction.confidence_kind === "calibrated" ? "calibrated" : "uncalibrated";
  return (
    <span className={`analysis-badge screening-badge screening-badge--${modifier}`} data-testid="screening-confidence-tag">
      {calibrationTag(screening, lang, t)}
    </span>
  );
}

function ConfidenceBlock({
  screening,
  texts,
  lang,
  t,
}: {
  screening: ScreeningResponse;
  texts: SafetyTextsPayload | null;
  lang: Lang;
  t: TranslateFn;
}) {
  const label = safetyText(texts, "confidence_label");
  if (label === null) {
    // Without the locked label a percentage would read as an unqualified result, so none is shown.
    return (
      <p className="error screening-state" role="alert" data-testid="screening-confidence-unavailable">
        {t("screening.texts_unavailable")}
      </p>
    );
  }
  const note = safetyText(texts, "confidence_note");
  return (
    <section className="screening-confidence" data-testid="screening-confidence">
      <p className="screening-confidence__head">
        <strong>{label}</strong>
        {isUnverified(lang, texts, "confidence_label") && <UnverifiedMark />}{" "}
        {/* An uncalibrated score is a caution, so it stays in view; "calibrated" is a detail (Technical details). */}
        {screening.prediction.confidence_kind !== "calibrated" && <CalibrationTag screening={screening} lang={lang} t={t} />}
      </p>
      <ConfidenceSplit screening={screening} lang={lang} t={t} />
      {note !== null && (
        <p className="screening-caption muted" data-testid="screening-confidence-note">
          {note}
          {isUnverified(lang, texts, "confidence_note") && <UnverifiedMark />}
        </p>
      )}
    </section>
  );
}

interface ReadyCardProps {
  view: ScreeningView;
  screening: ScreeningResponse;
  card: ModelCardView | null;
  model: ModelInfo | null;
  texts: SafetyTextsPayload | null;
  cardError: Error | null | undefined;
  lang: Lang;
  t: TranslateFn;
  onSection?: (section: ResultSection) => void;
}

/** "How reliable is this model?": the held-out result and, for a model trained on real slides, what that does not mean. */
function Reliability({ screening, view, t, onSection }: Pick<ReadyCardProps, "screening" | "view" | "t" | "onSection">) {
  const badge = honestyBadge(screening, view, t);
  const heldOut = screening.model_card.summary?.held_out_test_text;
  return (
    <details className="result-details" data-testid="screening-reliability">
      <summary>{t("results.reliability")}</summary>
      {badge.modifier === "trained" && <HonestyLine badge={badge} t={t} />}
      {typeof heldOut === "string" && heldOut.length > 0 && (
        <p lang="en" data-testid="screening-held-out">
          {heldOut}
        </p>
      )}
      {onSection && (
        <button type="button" className="link-btn" onClick={() => onSection("model")}>
          {t("results.open_model")}
        </button>
      )}
    </details>
  );
}

function HonestyLine({ badge, t }: { badge: ReturnType<typeof honestyBadge>; t: TranslateFn }) {
  return (
    <p className="screening-honesty">
      <span className={`analysis-badge screening-badge screening-badge--${badge.modifier}`} data-testid="screening-honesty-badge">
        {badge.label}
      </span>{" "}
      <span>{t(badge.meaningKey)}</span>
    </p>
  );
}

function TechnicalDetails({ screening, card, model, lang, t }: Pick<ReadyCardProps, "screening" | "card" | "model" | "lang" | "t">) {
  const { prediction } = screening;
  const calibrated = prediction.confidence_kind === "calibrated";
  const qualification = card?.calibration?.qualification;
  const rawProbabilities = prediction.raw_probabilities;
  const chipNames = prediction.class_names.map((name) => prediction.class_display_names[name] ?? name);
  return (
    <details className="result-details" data-testid="screening-technical">
      <summary>{t("analysis.details.technical")}</summary>
      {model && (
        <p data-testid="screening-model-full">
          {modelLabel(model)} <code>{model.model_id}</code>
        </p>
      )}
      <ClassChips names={chipNames} label={t("screening.class_list")} unverified={prediction.class_display_unverified} />
      {calibrated && (
        <p>
          <CalibrationTag screening={screening} lang={lang} t={t} />
        </p>
      )}
      {calibrated && typeof qualification === "string" && qualification.length > 0 && (
        <details className="analysis-details" data-testid="screening-calibration-note">
          <summary>{t("screening.calibration_note")}</summary>
          <p className="screening-caption" lang="en">
            {qualification}
          </p>
        </details>
      )}
      {calibrated && rawProbabilities && (
        <details className="analysis-details" data-testid="screening-raw-softmax">
          <summary>{t("screening.raw_softmax")}</summary>
          <ConfidenceBars screening={screening} values={rawProbabilities} lang={lang} t={t} />
        </details>
      )}
    </details>
  );
}

/**
 * Answer, then its limits, then evidence, then detail. Anything that lowers trust in the answer (experimental, synthetic or
 * undocumented model, uncalibrated score) stays in view; only routine detail is collapsed.
 */
function ReadyCard({ view, screening, card, model, texts, cardError, lang, t, onSection }: ReadyCardProps) {
  const { prediction } = screening;
  const headline = prediction.class_display_names[prediction.predicted_class] ?? prediction.predicted_class;
  const badge = honestyBadge(screening, view, t);
  return (
    <div className="screening-card" data-testid="screening-output">
      <div>
        <p className="screening-label">{t("screening.predicted_subtype")}</p>
        <h2 className="screening-headline" data-testid="screening-headline">
          {headline}
          {prediction.class_display_unverified && <UnverifiedMark />}
        </h2>
        <ModelLine model={model} t={t} />
      </div>
      {badge.modifier !== "trained" && <HonestyLine badge={badge} t={t} />}
      <CardStatusLine view={view} cardError={cardError} t={t} />
      <ConfidenceBlock screening={screening} texts={texts} lang={lang} t={t} />
      <p className="screening-scope" data-testid="screening-scope">
        {screening.scope_text}
        {isUnverified(lang, texts, scopeKey(screening.scope_source)) && <UnverifiedMark />}
      </p>
      {onSection && (
        <div className="result-actions">
          <button type="button" className="processing-btn processing-btn--active" onClick={() => onSection("heatmap")}>
            {t("results.see_heatmap")}
          </button>
          <button type="button" className="processing-btn" onClick={() => onSection("assistant")}>
            {t("results.ask")}
          </button>
        </div>
      )}
      <div>
        <Reliability screening={screening} view={view} t={t} onSection={onSection} />
        <TechnicalDetails screening={screening} card={card} model={model} lang={lang} t={t} />
      </div>
      <p className="screening-caption muted" lang="en" data-testid="screening-disclaimer">
        {screening.disclaimer}
      </p>
    </div>
  );
}

/** The `.analysis-unavailable` box shared by the informational rows. */
function InfoRow({ state, children, stale = false }: { state: ScreeningStateName; children: ReactNode; stale?: boolean }) {
  return (
    <div
      className={`analysis-unavailable screening-state${stale ? " screening-state--stale" : ""}`}
      data-testid={`screening-state-${state}`}
    >
      {children}
    </div>
  );
}

/** Scope note and class list shown before an inference, once a model is known (D-23, D-37). No percentage, no confidence block. */
function PreInferenceContext({
  selection,
  card,
  texts,
  lang,
  t,
}: {
  selection: AnalysisSelection;
  card: ModelCardView | null;
  texts: SafetyTextsPayload | null;
  lang: Lang;
  t: TranslateFn;
}) {
  const names = modelClassNames(selection, card, lang);
  if (!selection.model || names.length === 0) {
    return null;
  }
  const scope = safetyText(texts, "scope_note", { class_list: joinClassList(names, lang) });
  return (
    <div className="screening-card screening-card--context" data-testid="screening-context">
      <ClassChips names={names} label={t("screening.class_list")} unverified={false} />
      {scope !== null && (
        <p className="screening-scope" data-testid="screening-scope">
          {scope}
          {isUnverified(lang, texts, "scope_note") && <UnverifiedMark />}
        </p>
      )}
    </div>
  );
}

export function ScreeningOutput({ view, selection, screening, card, texts, screeningError, cardError, onSection, onAnalyze }: ScreeningOutputProps) {
  const t = useT();
  const [lang] = useLang();
  const state = view.state;

  if (state === "ready" && screening) {
    return (
      <ReadyCard
        view={view}
        screening={screening}
        card={card}
        model={selection.model}
        texts={texts}
        cardError={cardError}
        lang={lang}
        t={t}
        onSection={onSection}
      />
    );
  }

  if (state === "texts_unavailable") {
    return (
      <div className="screening-state" data-testid="screening-state-texts_unavailable">
        <p className="error" role="alert">
          {t("screening.texts_unavailable")}
        </p>
        <p className="screening-next-step">{t("screening.texts_unavailable_hint")}</p>
      </div>
    );
  }

  if (state === "loading") {
    return (
      <p className="screening-loading screening-state" role="status" data-testid="screening-state-loading">
        <Spinner />
        {t("screening.loading")}
      </p>
    );
  }

  if (state === "load_error") {
    return (
      <div className="screening-state" data-testid="screening-state-load_error">
        <p className="error" role="alert">
          {t("screening.load_error", { code: selection.loadError ?? "unknown" })}
        </p>
      </div>
    );
  }

  if (state === "screening_error" || state === "ready") {
    // `ready` without a screening payload cannot be derived; it is shown as the same honest failure rather than empty output.
    const code = errorCode(screeningError);
    return (
      <div className="screening-state" data-testid="screening-state-screening_error">
        <p className="error" role="alert">
          {t("screening.error", { code })}
        </p>
        <p className="screening-next-step">{t(errorKey(code), { code })}</p>
      </div>
    );
  }

  const reasonKey = view.reasonKey;
  let message: string | null = reasonKey ? t(reasonKey) : null;
  if (state === "no_model" && lang === "en") {
    const backend = selection.status?.model_unavailable_message;
    if (typeof backend === "string" && backend.length > 0) {
      message = backend;
    }
  }

  return (
    <>
      <InfoRow state={state} stale={state === "stale"}>
        <p>{message}</p>
        {onAnalyze && ANALYZE_STATES.has(state) && (
          <button type="button" className="processing-btn processing-btn--active" onClick={onAnalyze} data-testid="screening-go-analyze">
            {t(state === "inference_running" ? "screening.see_progress" : "screening.go_analyze")}
          </button>
        )}
      </InfoRow>
      {PRE_INFERENCE_STATES.has(state) && (
        <PreInferenceContext selection={selection} card={card} texts={texts} lang={lang} t={t} />
      )}
    </>
  );
}
