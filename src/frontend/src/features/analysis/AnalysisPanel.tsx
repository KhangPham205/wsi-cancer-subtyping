import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchAnalysisStatus,
  modelConfidence,
  startFeatureExtraction,
  startPrediction,
} from "../../services/api";
import type {
  AnalysisStatusResponse,
  InferenceResult,
  EncoderInfo,
  FeatureCacheInfo,
  JobInfo,
  ModelInfo,
  PatchExtractionSummary,
} from "../../services/api";
import type { AnalysisSelection } from "../screening/screeningState";
import { en, formatPercent, useLang, useT, VI_REVIEW } from "../../i18n";
import { heldOutGuard, safeInteger, safeNumber } from "../screening/heldOut";
import { UnverifiedMark } from "../screening/UnverifiedMark";
import type { Lang, MessageKey, TranslateFn } from "../../i18n";
import { modelLabel } from "./modelLabels";

interface AnalysisPanelProps {
  slideId: string | null;
  /** Incremented by the parent when Phase 2 persists a new patch manifest. */
  refreshKey?: number;
  /**
   * Reports the panel's own derived selection (D-34) so the Screening tab reuses this single polling loop instead of
   * fetching or polling again. Called only when the reported content changes, never on an identical poll.
   */
  onSelectionChange?: (selection: AnalysisSelection) => void;
  /** The model the user chose, when the parent holds that choice (the URL); give both props. null means "the default model". */
  modelId?: string | null;
  onModelChange?: (modelId: string) => void;
}

const POLL_MS = 1000;

/**
 * Strings Phase 7 adds to the panel (D-34). Exported so the wording test checks exactly what is rendered:
 * none may claim severity, diagnosis or detection; "(not severity)" is the only allowed occurrence.
 * Built from the EN catalogue (D-42), so the export keeps its values while the rendered text follows the language.
 */
export const PHASE7_UI_STRINGS = {
  confidenceHeading: en["analysis.result.confidence_heading"],
  calibratedTag: en["analysis.result.calibrated"],
  uncalibratedTag: en["analysis.result.uncalibrated"],
  rawSoftmaxSummary: en["analysis.result.raw_softmax"],
  cvLabel: en["analysis.model.cv_label"],
  ciLabel: en["analysis.model.ci_label"],
  ciUnavailable: en["analysis.model.ci_unavailable"],
  selectionEstimate: en["analysis.model.selection_estimate"],
  heldOutNotEvaluated: en["analysis.model.held_out_not_evaluated"],
  heldOutEvaluated: en["analysis.model.held_out_evaluated"],
  notAvailable: en["analysis.na"],
  noModelCard: en["analysis.model.no_card"],
} as const;

/** Strings Phase 9 adds to the panel (D-24); EN values from the catalogue, free of severity / diagnosis / detection wording. */
export const PHASE9_UI_STRINGS = {
  qualifiersSummary: en["analysis.model.qualifiers_summary"],
} as const;

/** Strings Phase 20D-D5 adds to the panel; EN values from the catalogue, free of severity / diagnosis / detection wording. */
export const PHASE20D05_UI_STRINGS = {
  experimentalBadge: en["analysis.model.experimental_badge"],
  experimentalNote: en["analysis.model.experimental_note"],
} as const;

/**
 * Phase 3 AI Analysis workspace.
 *
 * Shows only real backend state: saved Phase 2 patch data, feature caches,
 * available trained checkpoints, background job progress (actual stage and
 * patch counts), and model-generated predictions. When a prerequisite is
 * missing it shows an explicit unavailable state — never an example result.
 */
export function AnalysisPanel({ slideId, refreshKey = 0, onSelectionChange, modelId: chosenModelId, onModelChange }: AnalysisPanelProps) {
  const t = useT();
  // The load-error fallback is chosen when the error happens; a ref keeps a language change from refetching the status.
  const tRef = useRef(t);
  tRef.current = t;
  const [status, setStatus] = useState<AnalysisStatusResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [extractionId, setExtractionId] = useState<string | null>(null);
  const [ownModelId, setOwnModelId] = useState<string | null>(null);
  const modelId = chosenModelId !== undefined ? chosenModelId : ownModelId;
  const chooseModel = (id: string) => {
    setOwnModelId(id);
    onModelChange?.(id);
  };
  const [trackedJobIds, setTrackedJobIds] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [tick, setTick] = useState(0);
  // CR-FE-01: `status` can still hold the previous slide's payload for the commit in which `slideId` changes (the reset effect
  // runs after render). Every derived value and the report read this slide-consistent view, never `status` itself.
  const statusForSlide: AnalysisStatusResponse | null =
    status !== null && status.slide_id === slideId ? status : null;

  // Reset per-slide selections.
  useEffect(() => {
    setStatus(null);
    setExtractionId(null);
    setOwnModelId(null);
    setTrackedJobIds([]);
    setActionError(null);
    setLoadError(null);
  }, [slideId]);

  // Load (and re-load) the aggregated analysis status.
  useEffect(() => {
    if (!slideId) return;
    let cancelled = false;
    fetchAnalysisStatus(slideId)
      .then((s) => {
        if (!cancelled) {
          setStatus(s);
          setLoadError(null);
        }
      })
      .catch((e: unknown) => {
        if (!cancelled) setLoadError(e instanceof Error ? e.message : tRef.current("analysis.load_failed"));
      });
    return () => {
      cancelled = true;
    };
  }, [slideId, refreshKey, tick]);

  // Poll while background jobs are active.
  const hasActiveJobs = (statusForSlide?.active_jobs.length ?? 0) > 0;
  useEffect(() => {
    if (!hasActiveJobs) return;
    const t = setInterval(() => setTick((x) => x + 1), POLL_MS);
    return () => clearInterval(t);
  }, [hasActiveJobs]);

  const extractions = statusForSlide?.patch_extractions ?? [];
  const selectedExtraction: PatchExtractionSummary | null =
    extractions.find((e) => e.extraction_id === extractionId) ??
    extractions.find((e) => e.status === "ready") ??
    null;
  const availableModels: ModelInfo[] = useMemo(
    () => (statusForSlide?.models ?? []).filter((m) => m.status === "available"),
    [statusForSlide],
  );
  const invalidModels = (statusForSlide?.models ?? []).filter((m) => m.status === "invalid");
  // D-24: an explicit user selection wins, then the deployed model (the default, not a claim of "best"), then the first.
  const selectedModel =
    availableModels.find((m) => m.model_id === modelId) ??
    availableModels.find((m) => m.deployed) ??
    availableModels[0] ??
    null;

  // D-35: the encoders the selected model needs, never "whichever encoder is listed first".
  const requiredEncoderIds: string[] = useMemo(() => {
    if (selectedModel?.encoder_ids && selectedModel.encoder_ids.length > 0) return selectedModel.encoder_ids;
    if (selectedModel?.encoder_id) return [selectedModel.encoder_id];
    const first = statusForSlide?.encoders[0];
    return first ? [first.encoder_id] : [];
  }, [selectedModel, statusForSlide]);
  // A required encoder the API does not list is unavailable (null), never silently dropped.
  const requiredEncoders: (EncoderInfo | null)[] = requiredEncoderIds.map(
    (id) => statusForSlide?.encoders.find((e) => e.encoder_id === id) ?? null,
  );
  const requiredCaches: (FeatureCacheInfo | null)[] = requiredEncoderIds.map(
    (id) =>
      statusForSlide?.feature_caches.find(
        (f) => f.extraction_id === selectedExtraction?.extraction_id && f.encoder_id === id,
      ) ?? null,
  );
  const allFeaturesCached = requiredCaches.length > 0 && requiredCaches.every((c) => c !== null);
  const activeFeatureJob = statusForSlide?.active_jobs.find((j) => j.job_type === "feature_extraction") ?? null;
  const activeInferenceJob = statusForSlide?.active_jobs.find((j) => j.job_type === "inference") ?? null;
  const failedJob =
    statusForSlide?.recent_jobs.find((j) => trackedJobIds.includes(j.job_id) && j.status === "failed") ?? null;
  const result: InferenceResult | null =
    statusForSlide?.inference_results.find(
      (r) => r.model_id === selectedModel?.model_id && r.extraction_id === selectedExtraction?.extraction_id,
    ) ?? null;

  // D-34: lift the selection to the parent from the values derived above. The effect is keyed on the identities that define the
  // selection; because every poll replaces `status` with a fresh object, a content signature additionally suppresses a report
  // when nothing observable changed (T-10-19-02: no second fetch or polling loop, no re-render churn in the parent).
  const onSelectionChangeRef = useRef(onSelectionChange);
  onSelectionChangeRef.current = onSelectionChange;
  const lastReportedRef = useRef<string | null>(null);
  const selectedExtractionId = selectedExtraction?.extraction_id ?? null;
  const selectedModelId = selectedModel?.model_id ?? null;
  const resultInferenceId = result?.inference_id ?? null;
  const activeInferenceJobId = activeInferenceJob?.job_id ?? null;
  useEffect(() => {
    const report = onSelectionChangeRef.current;
    if (!report) return;
    const selection: AnalysisSelection = {
      slideId,
      status: statusForSlide,
      loadError,
      extraction: selectedExtraction,
      model: selectedModel,
      result,
      activeInferenceJob,
      featureCacheReady: allFeaturesCached,
    };
    const signature = JSON.stringify(selection);
    if (signature === lastReportedRef.current) return;
    lastReportedRef.current = signature;
    report(selection);
    // `statusForSlide` is in the key list, so every derived value above is current whenever this runs, and it never belongs to another slide.
  }, [slideId, statusForSlide, selectedExtractionId, selectedModelId, resultInferenceId, activeInferenceJobId, loadError]);

  const extractionReady = selectedExtraction?.status === "ready";
  const encodersReady = requiredEncoders.length > 0 && requiredEncoders.every((e) => e?.available === true);

  const handleExtractFeatures = useCallback(async () => {
    if (!slideId || !selectedExtraction || requiredEncoderIds.length === 0) return;
    setSubmitting(true);
    setActionError(null);
    try {
      // D-36: exactly {extraction_id, encoder_id} for one encoder; the set form only for several.
      const res = await startFeatureExtraction(
        slideId,
        requiredEncoderIds.length === 1
          ? { extraction_id: selectedExtraction.extraction_id, encoder_id: requiredEncoderIds[0] }
          : { extraction_id: selectedExtraction.extraction_id, encoder_ids: requiredEncoderIds },
      );
      if (res.job) setTrackedJobIds((ids) => [...ids, res.job!.job_id]);
      setTick((x) => x + 1);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : t("analysis.features.extract_failed"));
    } finally {
      setSubmitting(false);
    }
  }, [slideId, selectedExtraction, requiredEncoderIds, t]);

  const handlePredict = useCallback(async () => {
    if (!slideId || !selectedExtraction || !selectedModel) return;
    setSubmitting(true);
    setActionError(null);
    try {
      const res = await startPrediction(slideId, {
        extraction_id: selectedExtraction.extraction_id,
        model_id: selectedModel.model_id,
      });
      if (res.job) setTrackedJobIds((ids) => [...ids, res.job!.job_id]);
      setTick((x) => x + 1);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : t("analysis.predict.failed"));
    } finally {
      setSubmitting(false);
    }
  }, [slideId, selectedExtraction, selectedModel, t]);

  if (!slideId) {
    return (
      <aside className="analysis-panel" data-testid="analysis-panel">
        <h2>{t("analysis.title")}</h2>
        <p className="muted">{t("analysis.select_slide")}</p>
      </aside>
    );
  }

  return (
    <aside className="analysis-panel" data-testid="analysis-panel">
      <h2>{t("analysis.title")}</h2>
      {loadError && <p className="error" data-testid="analysis-load-error">{loadError}</p>}
      {!statusForSlide && !loadError && <p className="muted">{t("analysis.loading")}</p>}

      {statusForSlide && (
        <>
          {/* ---- Phase 2 patch data ---- */}
          <section className="processing-section">
            <h3>{t("analysis.patch.title")}</h3>
            {extractions.length === 0 ? (
              <p className="muted" data-testid="analysis-no-patch-data">
                {t("analysis.patch.none")}
              </p>
            ) : (
              <>
                <select
                  className="analysis-select"
                  value={selectedExtraction?.extraction_id ?? ""}
                  onChange={(e) => setExtractionId(e.target.value)}
                  aria-label={t("analysis.patch.title")}
                  data-testid="analysis-extraction-select"
                >
                  {extractions.map((e) => (
                    <option key={e.extraction_id} value={e.extraction_id} disabled={e.status !== "ready"} title={e.extraction_id}>
                      {t("analysis.patch.option", {
                        count: e.patch_count,
                        config: describePatchConfig(e, t),
                        status: e.status,
                      })}
                    </option>
                  ))}
                </select>
                {selectedExtraction ? (
                  <p className="processing-stat" data-testid="analysis-patch-ready">
                    {t("analysis.patch.ready", {
                      count: selectedExtraction.patch_count,
                      config: describePatchConfig(selectedExtraction, t),
                    })}
                  </p>
                ) : (
                  <p className="error">{t("analysis.patch.stale")}</p>
                )}
              </>
            )}
          </section>

          {/* ---- Features ---- */}
          <section className="processing-section">
            <h3>{t("analysis.features.title")}</h3>
            {requiredEncoderIds.map((id, i) => (
              <EncoderRow
                key={id}
                encoderId={id}
                encoder={requiredEncoders[i]}
                cached={requiredCaches[i] !== null}
              />
            ))}
            {requiredEncoders.length > 0 && !encodersReady && (
              <p className="error" data-testid="analysis-encoder-unavailable">
                {t("analysis.features.encoder_unavailable", {
                  reasons: requiredEncoders
                    .map((enc, i) =>
                      enc?.available === true
                        ? null
                        : enc?.unavailable_reason ?? t("analysis.features.not_listed", { id: requiredEncoderIds[i] }),
                    )
                    .filter(Boolean)
                    .join(" "),
                })}
              </p>
            )}
            {activeFeatureJob ? (
              <JobProgress job={activeFeatureJob} label={t("analysis.features.running")} testId="analysis-feature-running" />
            ) : allFeaturesCached ? (
              <div data-testid="analysis-features-ready">
                {requiredCaches.map((cache) =>
                  cache ? (
                    <div key={cache.feature_id}>
                      <p className="processing-stat">
                        {t("analysis.features.ready", { count: cache.patch_count, dim: cache.embedding_dim })}
                      </p>
                    </div>
                  ) : null,
                )}
                <details className="analysis-details">
                  <summary>{t("analysis.details.technical")}</summary>
                  {requiredCaches.map((cache) =>
                    cache ? (
                      <p key={cache.feature_id}>
                        <code>{cache.feature_id}</code> {describeRuntime(cache.runtime)}
                      </p>
                    ) : null,
                  )}
                </details>
              </div>
            ) : (
              selectedExtraction && (
                <p className="muted" data-testid="analysis-features-missing">{t("analysis.features.missing")}</p>
              )
            )}
            {!allFeaturesCached && !activeFeatureJob && (
              <button
                className="processing-btn"
                onClick={handleExtractFeatures}
                disabled={submitting || !extractionReady || !encodersReady}
                data-testid="analysis-extract-features"
              >
                {t("analysis.features.extract")}
              </button>
            )}
          </section>

          {/* ---- Model & prediction ---- */}
          <section className="processing-section">
            <h3>{t("analysis.prediction.title")}</h3>
            {availableModels.length === 0 ? (
              <p className="analysis-unavailable" data-testid="analysis-model-unavailable">
                {statusForSlide.model_unavailable_message}
              </p>
            ) : (
              <>
                <select
                  className="analysis-select"
                  value={selectedModel?.model_id ?? ""}
                  onChange={(e) => chooseModel(e.target.value)}
                  aria-label={t("analysis.prediction.title")}
                  data-testid="analysis-model-select"
                >
                  {availableModels.map((m) => (
                    <option key={m.model_id} value={m.model_id} title={m.model_id}>
                      {t("analysis.model.option", {
                        label: modelLabel(m),
                        task: m.task_name ?? m.task_id ?? "",
                        count: m.class_names.length,
                      })}
                    </option>
                  ))}
                </select>
                {selectedModel?.provenance === "synthetic_test_fixture" && (
                  <p className="error" data-testid="analysis-synthetic-model">
                    {t("analysis.model.synthetic")}
                  </p>
                )}
                {selectedModel?.experimental === true && <ModelExperimental model={selectedModel} />}
                {selectedModel && <ModelCardLine model={selectedModel} />}
                {activeInferenceJob ? (
                  <JobProgress job={activeInferenceJob} label={t("analysis.job.inference_running")} testId="analysis-inference-running" />
                ) : (
                  <button
                    className="processing-btn"
                    onClick={handlePredict}
                    disabled={submitting || !extractionReady || !encodersReady || !selectedModel}
                    data-testid="analysis-predict"
                  >
                    {result ? t("analysis.predict.rerun") : t("analysis.predict.run")}
                  </button>
                )}
              </>
            )}
            {invalidModels.length > 0 && (
              <details className="analysis-details">
                <summary>{t("analysis.model.invalid_count", { count: invalidModels.length })}</summary>
                <ul>
                  {invalidModels.map((m) => (
                    <li key={m.model_id}>
                      <code>{m.model_id}</code>: {m.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {result && <PredictionView result={result} model={selectedModel} />}
            {result && selectedExtraction && (
              <OtherResults
                results={(statusForSlide?.inference_results ?? []).filter(
                  (r) =>
                    r.extraction_id === selectedExtraction.extraction_id &&
                    r.model_id !== selectedModel?.model_id,
                )}
                models={statusForSlide?.models ?? []}
                onSelect={chooseModel}
              />
            )}
          </section>

          {failedJob && (
            <div className="error analysis-job-failed" data-testid="analysis-job-failed" role="alert">
              <p>{jobErrorMessage(failedJob, t)}</p>
              <details className="analysis-details">
                <summary>{t("analysis.job.error_details")}</summary>
                <p className="screening-mono">
                  <code>
                    {failedJob.error_code ?? ""}: {failedJob.error_message ?? ""}
                  </code>
                </p>
              </details>
            </div>
          )}
          {actionError && <p className="error" data-testid="analysis-action-error">{actionError}</p>}
        </>
      )}
    </aside>
  );
}

/**
 * One required encoder: display name, category badge and cache status for the selected extraction (D-37). A
 * licence that needs acceptance (CC-BY-NC) is always visible next to the encoder (T-08-36). Text nodes only (T-08-35).
 */
function EncoderRow({
  encoderId,
  encoder,
  cached,
}: {
  encoderId: string;
  encoder: EncoderInfo | null;
  cached: boolean;
}) {
  const t = useT();
  const unavailable = encoder?.available !== true;
  const cacheStatus = t(
    unavailable && !cached
      ? "analysis.encoder.status.unavailable"
      : cached
        ? "analysis.encoder.status.cached"
        : "analysis.encoder.status.missing",
  );
  const licenceName = encoder?.license_id ?? encoder?.license ?? "";
  return (
    <div className="processing-stat" data-testid={"analysis-encoder-row-" + encoderId}>
      {t("analysis.encoder.label")} {encoder ? encoder.display_name : <code>{encoderId}</code>}{" "}
      {encoder && (
        <span className="analysis-badge" title={encoder.source}>{encoder.category}</span>
      )}{" "}
      <span className="muted">· {cacheStatus}</span>
      {encoder?.license_requires_acceptance === true && (
        <>
          {" "}
          <span className="analysis-badge" data-testid={"analysis-license-badge-" + encoderId}>
            {t("analysis.encoder.noncommercial", { licence: licenceName.toUpperCase() })}
          </span>
        </>
      )}
    </div>
  );
}

function JobProgress({ job, label, testId }: { job: JobInfo; label: string; testId: string }) {
  const t = useT();
  const done = job.progress_done ?? 0;
  const total = job.progress_total ?? 0;
  const pct = total > 0 ? Math.min(100, (100 * done) / total) : null;
  const elapsedSeconds = jobElapsedSeconds(job);
  const etaSeconds = elapsedSeconds !== null ? jobEtaSeconds(job, elapsedSeconds) : null;
  return (
    <div className="analysis-job" data-testid={testId}>
      <p className="processing-stat">
        {label} — {job.status}
        {job.stage ? ` · ${job.stage}` : ""}
        {total > 0 ? ` · ${t("analysis.job.patches", { done, total })}` : ""}
      </p>
      {(elapsedSeconds !== null || etaSeconds !== null) && (
        <p className="processing-stat muted" data-testid={`${testId}-timing`}>
          {[
            elapsedSeconds !== null ? t("analysis.job.elapsed", { elapsed: formatDuration(elapsedSeconds, t) }) : null,
            etaSeconds !== null ? t("analysis.job.remaining", { eta: formatDuration(etaSeconds, t) }) : null,
          ]
            .filter((part) => part !== null)
            .join(" · ")}
        </p>
      )}
      {pct !== null && (
        <div className="analysis-progress" aria-label={t("analysis.job.progress_aria", { done, total })}>
          <div className="analysis-progress__fill" style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  );
}

/** Seconds since the job started (`started_at`, else `created_at`); null when the timestamp is missing. */
function jobElapsedSeconds(job: JobInfo): number | null {
  const start = Date.parse(job.started_at ?? job.created_at);
  if (Number.isNaN(start)) {
    return null;
  }
  return Math.max(0, (Date.now() - start) / 1000);
}

/** Linear ETA from the finished fraction; null unless progress is genuinely partial. */
function jobEtaSeconds(job: JobInfo, elapsedSeconds: number): number | null {
  const done = job.progress_done ?? 0;
  const total = job.progress_total ?? 0;
  if (total <= 0 || done <= 0 || done >= total || elapsedSeconds <= 0) {
    return null;
  }
  return (elapsedSeconds / done) * (total - done);
}

function formatDuration(totalSeconds: number, t: TranslateFn): string {
  const whole = Math.max(0, Math.floor(totalSeconds));
  if (whole < 60) {
    return t("analysis.job.duration.s", { n: whole });
  }
  const minutes = Math.floor(whole / 60);
  if (minutes < 60) {
    return t("analysis.job.duration.min", { m: minutes, s: whole % 60 });
  }
  return t("analysis.job.duration.hour", { h: Math.floor(minutes / 60), m: minutes % 60 });
}

/** Friendly failed-job message keyed by `error_code`; the raw code and message stay in a `<details>`. */
function jobErrorMessage(job: JobInfo, t: TranslateFn): string {
  const code = job.error_code ?? "";
  const key = `analysis.job.error.${code}`;
  if (Object.prototype.hasOwnProperty.call(en, key)) {
    return t(key as MessageKey);
  }
  return t("analysis.job.error_other", { code });
}

/**
 * Every percentage is `formatPercent` of the numeric probability in the selected language (D-43, R-44): in EN the text is
 * identical to the backend's `format_confidence_percent` display string, in VI the decimal separator follows the locale.
 * The backend `*_display` fields stay untouched for Phases 13 and 15 and still gate the value: a class without a display
 * string, or a value `formatPercent` rejects, reads "n/a" rather than an invented 0.0%. The numeric value also drives the
 * bar width, and only when it is a finite probability.
 */
function ProbabilityList({
  result,
  probabilities,
  display,
}: {
  result: InferenceResult;
  probabilities: Record<string, number>;
  display?: Record<string, string> | null;
}) {
  const t = useT();
  const [lang] = useLang();
  return (
    <ul className="analysis-probs">
      {result.class_names.map((name) => {
        const p = probabilities[name];
        const width = typeof p === "number" && Number.isFinite(p) && p >= 0 && p <= 1 ? p * 100 : 0;
        return (
          <li key={name} className={name === result.predicted_class ? "analysis-probs__top" : undefined}>
            <span className="analysis-probs__name">{name}</span>
            <span className="analysis-probs__bar">
              <span style={{ width: `${width.toFixed(1)}%` }} />
            </span>
            <span className="analysis-probs__value">{confidenceText(p, display?.[name], lang, t)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function confidenceText(p: number | undefined, backendDisplay: string | undefined, lang: Lang, t: TranslateFn): string {
  if (typeof backendDisplay !== "string" || p === undefined) return t("analysis.na");
  try {
    return formatPercent(p, lang);
  } catch {
    return t("analysis.na");
  }
}

/**
 * Honest experimental-model marker (20D-D5): the catalogue badge and the
 * "not selected under ADR-75" note, plus the backend-owned recorded inference
 * override note verbatim. Text nodes only; the badge is text, never colour alone.
 * Renders nothing for a non-experimental model.
 */
function ModelExperimental({ model }: { model: ModelInfo }) {
  const t = useT();
  const note = model.inference_override_note;
  return (
    <>
      <p className="processing-stat" data-testid="analysis-model-experimental">
        <span className="analysis-badge" data-testid="analysis-model-experimental-badge">
          {t("analysis.model.experimental_badge")}
        </span>{" "}
        {t("analysis.model.experimental_note")}
      </p>
      {typeof note === "string" && note.length > 0 && (
        <details className="analysis-details" data-testid="analysis-model-override-details">
          <summary>{t("analysis.details.technical")}</summary>
          <p className="muted analysis-override" data-testid="analysis-model-override-note">
            {note}
          </p>
        </details>
      )}
    </>
  );
}

/**
 * Honest one-line model card: what the model is, how it was estimated, and that no held-out test exists yet (D-34).
 * A model without a valid card says so instead of rendering nothing, and a null or non-finite CV number reads "n/a"
 * instead of throwing (WR-08).
 */
function ModelCardLine({ model }: { model: ModelInfo }) {
  return (
    <>
      <ModelCardSummary model={model} />
      <ModelQualifiers model={model} />
    </>
  );
}

/**
 * The card's refit and calibration qualifiers, verbatim and as plain text nodes only (07-REVIEW WR-04, T-09-27).
 * Renders nothing when the card carries neither, so no empty element appears.
 */
function ModelQualifiers({ model }: { model: ModelInfo }) {
  const t = useT();
  const notes = [
    { key: "refit", text: model.refit_note },
    { key: "calibration", text: model.calibration_note },
  ].filter((n): n is { key: string; text: string } => typeof n.text === "string" && n.text.length > 0);
  if (notes.length === 0) return null;
  return (
    <details className="analysis-details" data-testid="analysis-model-qualifiers">
      <summary>{t("analysis.model.qualifiers_summary")}</summary>
      {notes.map((n) => (
        <p key={n.key} className="muted" data-testid={`analysis-model-${n.key}-note`}>
          {n.text}
        </p>
      ))}
    </details>
  );
}

/** The held-out numbers of an evaluated card that passed the client guard; null means "show the unchanged Phase 7 string". */
interface PanelHeldOut {
  value: number;
  ci: [number, number];
  nPatients: number;
  count: number;
}

/**
 * The panel twin of the ModelCard guard (UI-SPEC "Client guard"): numbers appear only for a TRAINED-ON-REAL card whose held-out ROC-AUC
 * has a finite value, two finite CI bounds, at least one patient, an access count of at least 1 and the held-out label. Anything else
 * returns null, so a malformed or absent field never becomes a number.
 */
function panelHeldOut(model: ModelInfo): PanelHeldOut | null {
  const roc = model.held_out_roc_auc;
  if (!roc) {
    return null;
  }
  const count = model.held_out_test_access_count;
  const guard = heldOutGuard(
    { status: "evaluated", text: "", test_access_count: typeof count === "number" ? count : 0, label: roc.label, n_patients: roc.n_patients },
    { honestyLevel: model.honesty_level, weightsPrefix: null },
  );
  const ci = roc.ci95;
  if (
    !guard.ok ||
    typeof count !== "number" ||
    typeof roc.n_patients !== "number" ||
    typeof roc.value !== "number" ||
    !Number.isFinite(roc.value) ||
    !Array.isArray(ci) ||
    ci.length !== 2 ||
    !ci.every((b) => typeof b === "number" && Number.isFinite(b))
  ) {
    return null;
  }
  return { value: roc.value, ci: [ci[0], ci[1]], nPatients: roc.n_patients, count };
}

function ModelCardSummary({ model }: { model: ModelInfo }) {
  const t = useT();
  const [lang] = useLang();
  if (!model.honesty_level) {
    return (
      <p className="processing-stat muted" data-testid="analysis-model-card-line">
        {t("analysis.model.no_card")}
      </p>
    );
  }
  const cv = model.cv_estimate;
  const ci = cv?.ci95 ?? null;
  const na = t("analysis.na");
  // The CV clause goes through the same formatter as the held-out line, so one paragraph never mixes decimal separators in VI.
  const cvText = safeNumber(cv?.mean, lang, na);
  const ciText =
    ci && ci.length === 2 && ci.every((b) => typeof b === "number" && Number.isFinite(b))
      ? `${t("analysis.model.ci_label")} ${safeNumber(ci[0], lang, na)}–${safeNumber(ci[1], lang, na)}`
      : t("analysis.model.ci_unavailable");
  const evaluated = model.held_out_test_status === "evaluated";
  // S4: a synthetic card never shows a held-out number, whatever the backend sent (decided before the guard).
  const synthetic = evaluated && model.honesty_level === "SYNTHETIC-TESTED";
  const numbers = evaluated && !synthetic ? panelHeldOut(model) : null;
  const rerunCount = model.held_out_rerun_count;
  const showRerun = numbers !== null && typeof rerunCount === "number" && Number.isInteger(rerunCount) && rerunCount > 0;
  const multiple = numbers !== null && numbers.count > 1;
  const unverifiedVi = lang === "vi" && VI_REVIEW.status !== "REVIEWED";
  const heldOut = evaluated ? t("analysis.model.held_out_evaluated") : t("analysis.model.held_out_not_evaluated");
  return (
    <>
      <p className="processing-stat muted" data-testid="analysis-model-card-line">
        {model.honesty_level}
        {cv && (
          <>
            {" · "}
            {t("analysis.model.cv_label")} {cvText} ({ciText}), {t("analysis.model.selection_estimate")}
          </>
        )}
        {numbers ? (
          <span className="analysis-held-out" data-testid="analysis-held-out-status">
            {t("analysis.held_out.line", {
              value: safeNumber(numbers.value, lang, na),
              lo: safeNumber(numbers.ci[0], lang, na),
              hi: safeNumber(numbers.ci[1], lang, na),
              n_patients: safeInteger(numbers.nPatients, lang, na),
              count: safeInteger(numbers.count, lang, na),
            })}
            {showRerun && ` · ${t("analysis.held_out.rerun", { count: safeInteger(rerunCount, lang, na) })}`}
            {unverifiedVi && <UnverifiedMark />}
          </span>
        ) : synthetic ? (
          <span className="analysis-held-out" data-testid="analysis-held-out-status">
            {t("modelcard.held_out.synthetic")}
          </span>
        ) : (
          <>
            {" · "}
            <span data-testid="analysis-held-out-status">{heldOut}</span>
          </>
        )}
      </p>
      {numbers && (
        <p
          className={multiple ? "processing-stat analysis-held-out-caption--caution" : "processing-stat muted"}
          data-testid="analysis-held-out-caption"
        >
          {t("analysis.held_out.caption")}
          {multiple && ` ${t("modelcard.held_out.access_multiple")}`}
        </p>
      )}
    </>
  );
}

/**
 * Compact list of the same slide's inference results for the other models on the same patch extraction (20E-01 U7):
 * the readable label, the predicted class and the model confidence through the same formatter. Clicking a row
 * selects that model. Neutral wording only — models are never compared, so no better/worse/best string appears here
 * or in the catalogue. Renders nothing when there is no other result.
 */
function OtherResults({
  results,
  models,
  onSelect,
}: {
  results: InferenceResult[];
  models: ModelInfo[];
  onSelect: (modelId: string) => void;
}) {
  const t = useT();
  const [lang] = useLang();
  if (results.length === 0) {
    return null;
  }
  return (
    <section className="processing-section" data-testid="analysis-other-results">
      <h4>{t("analysis.other_results.title")}</h4>
      <ul className="analysis-other-results">
        {results.map((r) => {
          const m = models.find((candidate) => candidate.model_id === r.model_id) ?? null;
          const { value } = modelConfidence(r);
          let confidence: string;
          try {
            confidence = formatPercent(value, lang);
          } catch {
            confidence = t("analysis.na");
          }
          return (
            <li key={r.inference_id}>
              <button
                type="button"
                className="analysis-other-result"
                data-testid={`analysis-other-result-${r.model_id}`}
                aria-label={t("analysis.other_results.use", { label: m ? modelLabel(m) : r.model_id })}
                onClick={() => onSelect(r.model_id)}
              >
                <span className="analysis-other-result__label" title={r.model_id}>
                  {m ? modelLabel(m) : r.model_id}
                </span>
                <span className="muted">
                  {r.predicted_class} · {confidence}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function PredictionView({ result, model }: { result: InferenceResult; model: ModelInfo | null }) {  const t = useT();
  // Calibrated-ness is decided only by modelConfidence() (R-30), never by ad-hoc field checks here.
  const { calibrated } = modelConfidence(result);
  return (
    <div className="analysis-result" data-testid="analysis-prediction">
      <p className="analysis-result__class">
        {t("analysis.result.predicted_class")} <strong data-testid="analysis-predicted-class">{result.predicted_class}</strong>
      </p>
      <p className="analysis-confidence" data-testid="analysis-confidence-heading">
        {t("analysis.result.confidence_heading")}{" "}
        {calibrated ? (
          <span className="analysis-badge" data-testid="analysis-confidence-calibrated">
            {t("analysis.result.calibrated")}
          </span>
        ) : (
          <span className="analysis-badge" data-testid="analysis-confidence-uncalibrated">
            {t("analysis.result.uncalibrated")}
          </span>
        )}
      </p>
      {calibrated ? (
        <>
          <ProbabilityList
            result={result}
            probabilities={result.calibrated_class_probabilities ?? {}}
            display={result.calibrated_class_probabilities_display}
          />
          <details className="analysis-details">
            <summary>{t("analysis.result.raw_softmax")}</summary>
            <ProbabilityList
              result={result}
              probabilities={result.class_probabilities}
              display={result.class_probabilities_display}
            />
          </details>
        </>
      ) : (
        <ProbabilityList
          result={result}
          probabilities={result.class_probabilities}
          display={result.class_probabilities_display}
        />
      )}
      <details className="analysis-details" data-testid="analysis-result-technical">
      <summary>{t("analysis.details.technical")}</summary>
      <dl className="metadata-grid analysis-meta">
        <dt>{t("analysis.result.task")}</dt>
        <dd>{result.task_name ?? result.task_id}</dd>
        <dt>{t("analysis.result.model")}</dt>
        <dd data-testid="analysis-result-model">
          <span title={result.model_id}>{model ? modelLabel(model) : result.model_id}</span>{" "}
          <code className="muted">{result.model_id}</code> v{result.model_version} ({result.model_architecture})
        </dd>
        <dt>{t("analysis.result.provenance")}</dt>
        <dd>{result.model_provenance}</dd>
        <dt>{t("analysis.result.encoder")}</dt>
        <dd>
          {result.encoder_ids && result.encoder_ids.length > 1 ? result.encoder_ids.join(" + ") : result.encoder_id}{" "}
          {result.encoder_category ? `· ${result.encoder_category}` : ""}
        </dd>
        <dt>{t("analysis.result.patches")}</dt>
        <dd>{result.patch_count}</dd>
        <dt>{t("analysis.result.device")}</dt>
        <dd>{result.device.name ?? result.device.device}</dd>
        <dt>{t("analysis.result.runtime")}</dt>
        <dd>{result.runtime.total_seconds != null ? `${result.runtime.total_seconds.toFixed(2)} s` : t("analysis.na")}</dd>
        <dt>{t("analysis.result.features")}</dt>
        <dd>
          <code>{result.feature_cache_id}</code>{" "}
          {result.feature_cache_hit ? t("analysis.result.cached") : t("analysis.result.extracted")}
        </dd>
      </dl>
      <p className="muted analysis-pipeline" data-testid="analysis-pipeline-version">
        {t("analysis.result.pipeline", { version: result.pipeline_version })}
      </p>
      </details>
      {model?.scope_statement && (
        <p className="muted analysis-scope" data-testid="analysis-scope-statement">
          {model.scope_statement}
        </p>
      )}
      <p className="muted analysis-disclaimer">{result.disclaimer}</p>
    </div>
  );
}

function describePatchConfig(e: PatchExtractionSummary, t: TranslateFn): string {
  const c = e.extraction_config as Record<string, unknown>;
  const size = `${c.output_width}×${c.output_height}px`;
  if (c.resolution_mode === "target_mpp") return t("analysis.patch.config_mpp", { size, mpp: String(c.target_mpp_x) });
  return t("analysis.patch.config_native", {
    size,
    level: e.native_level,
    downsample: e.native_level_downsample.toFixed(2),
  });
}

function describeRuntime(runtime: Record<string, unknown> | null | undefined): string {
  if (!runtime) return "";
  const device = runtime.device as { device?: string } | undefined;
  const secs = runtime.runtime_seconds as number | undefined;
  const parts = [device?.device, runtime.precision as string | undefined, secs != null ? `${secs.toFixed(1)} s` : null];
  return parts.filter(Boolean).join(" · ");
}
