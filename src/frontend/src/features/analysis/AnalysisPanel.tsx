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

interface AnalysisPanelProps {
  slideId: string | null;
  /** Incremented by the parent when Phase 2 persists a new patch manifest. */
  refreshKey?: number;
  /**
   * Reports the panel's own derived selection (D-34) so the Screening tab reuses this single polling loop instead of
   * fetching or polling again. Called only when the reported content changes, never on an identical poll.
   */
  onSelectionChange?: (selection: AnalysisSelection) => void;
}

const POLL_MS = 1000;

/**
 * Strings Phase 7 adds to the panel (D-34). Exported so the wording test checks exactly what is rendered:
 * none may claim severity, diagnosis or detection; "(not severity)" is the only allowed occurrence.
 */
export const PHASE7_UI_STRINGS = {
  confidenceHeading: "Model confidence (not severity)",
  calibratedTag: "temperature-calibrated",
  uncalibratedTag: "uncalibrated softmax",
  rawSoftmaxSummary: "Raw softmax",
  cvLabel: "CV ROC-AUC",
  ciLabel: "95 % CI",
  ciUnavailable: "CI n/a",
  selectionEstimate: "model-selection estimate",
  heldOutNotEvaluated: "Held-out test: not yet evaluated",
  heldOutEvaluated: "Held-out test: evaluated",
  notAvailable: "n/a",
  noModelCard: "No model card: performance not documented",
} as const;

/** Strings Phase 9 adds to the panel (D-24); English only, free of severity / diagnosis / detection wording. */
export const PHASE9_UI_STRINGS = {
  qualifiersSummary: "About these numbers",
} as const;

/**
 * Phase 3 AI Analysis workspace.
 *
 * Shows only real backend state: saved Phase 2 patch data, feature caches,
 * available trained checkpoints, background job progress (actual stage and
 * patch counts), and model-generated predictions. When a prerequisite is
 * missing it shows an explicit unavailable state — never an example result.
 */
export function AnalysisPanel({ slideId, refreshKey = 0, onSelectionChange }: AnalysisPanelProps) {
  const [status, setStatus] = useState<AnalysisStatusResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [extractionId, setExtractionId] = useState<string | null>(null);
  const [modelId, setModelId] = useState<string | null>(null);
  const [trackedJobIds, setTrackedJobIds] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [tick, setTick] = useState(0);

  // Reset per-slide selections.
  useEffect(() => {
    setStatus(null);
    setExtractionId(null);
    setModelId(null);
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
        if (!cancelled) setLoadError(e instanceof Error ? e.message : "Failed to load analysis status.");
      });
    return () => {
      cancelled = true;
    };
  }, [slideId, refreshKey, tick]);

  // Poll while background jobs are active.
  const hasActiveJobs = (status?.active_jobs.length ?? 0) > 0;
  useEffect(() => {
    if (!hasActiveJobs) return;
    const t = setInterval(() => setTick((x) => x + 1), POLL_MS);
    return () => clearInterval(t);
  }, [hasActiveJobs]);

  const extractions = status?.patch_extractions ?? [];
  const selectedExtraction: PatchExtractionSummary | null =
    extractions.find((e) => e.extraction_id === extractionId) ??
    extractions.find((e) => e.status === "ready") ??
    null;
  const availableModels: ModelInfo[] = useMemo(
    () => (status?.models ?? []).filter((m) => m.status === "available"),
    [status],
  );
  const invalidModels = (status?.models ?? []).filter((m) => m.status === "invalid");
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
    const first = status?.encoders[0];
    return first ? [first.encoder_id] : [];
  }, [selectedModel, status]);
  // A required encoder the API does not list is unavailable (null), never silently dropped.
  const requiredEncoders: (EncoderInfo | null)[] = requiredEncoderIds.map(
    (id) => status?.encoders.find((e) => e.encoder_id === id) ?? null,
  );
  const requiredCaches: (FeatureCacheInfo | null)[] = requiredEncoderIds.map(
    (id) =>
      status?.feature_caches.find(
        (f) => f.extraction_id === selectedExtraction?.extraction_id && f.encoder_id === id,
      ) ?? null,
  );
  const allFeaturesCached = requiredCaches.length > 0 && requiredCaches.every((c) => c !== null);
  const activeFeatureJob = status?.active_jobs.find((j) => j.job_type === "feature_extraction") ?? null;
  const activeInferenceJob = status?.active_jobs.find((j) => j.job_type === "inference") ?? null;
  const failedJob =
    status?.recent_jobs.find((j) => trackedJobIds.includes(j.job_id) && j.status === "failed") ?? null;
  const result: InferenceResult | null =
    status?.inference_results.find(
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
      status,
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
    // `status` is in the key list, so every derived value above is current whenever this runs.
  }, [slideId, status, selectedExtractionId, selectedModelId, resultInferenceId, activeInferenceJobId, loadError]);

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
      setActionError(e instanceof Error ? e.message : "Feature extraction request failed.");
    } finally {
      setSubmitting(false);
    }
  }, [slideId, selectedExtraction, requiredEncoderIds]);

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
      setActionError(e instanceof Error ? e.message : "Prediction request failed.");
    } finally {
      setSubmitting(false);
    }
  }, [slideId, selectedExtraction, selectedModel]);

  if (!slideId) {
    return (
      <aside className="analysis-panel" data-testid="analysis-panel">
        <h2>AI Analysis</h2>
        <p className="muted">Select a slide.</p>
      </aside>
    );
  }

  return (
    <aside className="analysis-panel" data-testid="analysis-panel">
      <h2>AI Analysis</h2>
      {loadError && <p className="error" data-testid="analysis-load-error">{loadError}</p>}
      {!status && !loadError && <p className="muted">Loading analysis status…</p>}

      {status && (
        <>
          {/* ---- Phase 2 patch data ---- */}
          <section className="processing-section">
            <h3>Patch data (Phase 2)</h3>
            {extractions.length === 0 ? (
              <p className="muted" data-testid="analysis-no-patch-data">
                No saved patch data. Run Processing → “Extract &amp; Save” first.
              </p>
            ) : (
              <>
                <select
                  className="analysis-select"
                  value={selectedExtraction?.extraction_id ?? ""}
                  onChange={(e) => setExtractionId(e.target.value)}
                  data-testid="analysis-extraction-select"
                >
                  {extractions.map((e) => (
                    <option key={e.extraction_id} value={e.extraction_id} disabled={e.status !== "ready"}>
                      {e.extraction_id} · {e.patch_count} patches · {e.status}
                    </option>
                  ))}
                </select>
                {selectedExtraction ? (
                  <p className="processing-stat" data-testid="analysis-patch-ready">
                    Patch data ready: {selectedExtraction.patch_count} patches ·{" "}
                    {describePatchConfig(selectedExtraction)}
                  </p>
                ) : (
                  <p className="error">No usable patch data: saved manifests are stale or empty. Re-run Phase 2.</p>
                )}
              </>
            )}
          </section>

          {/* ---- Features ---- */}
          <section className="processing-section">
            <h3>Features</h3>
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
                Encoder unavailable:{" "}
                {requiredEncoders
                  .map((enc, i) => (enc?.available === true ? null : enc?.unavailable_reason ?? `${requiredEncoderIds[i]} is not listed by the server.`))
                  .filter(Boolean)
                  .join(" ")}
              </p>
            )}
            {activeFeatureJob ? (
              <JobProgress job={activeFeatureJob} label="Feature extraction running" testId="analysis-feature-running" />
            ) : allFeaturesCached ? (
              <div data-testid="analysis-features-ready">
                {requiredCaches.map((cache) =>
                  cache ? (
                    <div key={cache.feature_id}>
                      <p className="processing-stat">
                        Features ready: {cache.patch_count} × {cache.embedding_dim}
                      </p>
                      <p className="processing-stat muted">
                        <code>{cache.feature_id}</code> {describeRuntime(cache.runtime)}
                      </p>
                    </div>
                  ) : null,
                )}
              </div>
            ) : (
              selectedExtraction && (
                <p className="muted" data-testid="analysis-features-missing">Features not extracted.</p>
              )
            )}
            {!allFeaturesCached && !activeFeatureJob && (
              <button
                className="processing-btn"
                onClick={handleExtractFeatures}
                disabled={submitting || !extractionReady || !encodersReady}
                data-testid="analysis-extract-features"
              >
                Extract features
              </button>
            )}
          </section>

          {/* ---- Model & prediction ---- */}
          <section className="processing-section">
            <h3>Slide-level prediction</h3>
            {availableModels.length === 0 ? (
              <p className="analysis-unavailable" data-testid="analysis-model-unavailable">
                {status.model_unavailable_message}
              </p>
            ) : (
              <>
                <select
                  className="analysis-select"
                  value={selectedModel?.model_id ?? ""}
                  onChange={(e) => setModelId(e.target.value)}
                  data-testid="analysis-model-select"
                >
                  {availableModels.map((m) => (
                    <option key={m.model_id} value={m.model_id}>
                      {m.model_id} · {m.task_name ?? m.task_id} ({m.class_names.length} classes)
                    </option>
                  ))}
                </select>
                {selectedModel?.provenance === "synthetic_test_fixture" && (
                  <p className="error" data-testid="analysis-synthetic-model">
                    Synthetic test fixture — not a trained classifier; outputs are meaningless.
                  </p>
                )}
                {selectedModel && <ModelCardLine model={selectedModel} />}
                {activeInferenceJob ? (
                  <JobProgress job={activeInferenceJob} label="Inference running" testId="analysis-inference-running" />
                ) : (
                  <button
                    className="processing-btn"
                    onClick={handlePredict}
                    disabled={submitting || !extractionReady || !encodersReady || !selectedModel}
                    data-testid="analysis-predict"
                  >
                    {result ? "Re-run prediction" : "Run prediction"}
                  </button>
                )}
              </>
            )}
            {invalidModels.length > 0 && (
              <details className="analysis-details">
                <summary>{invalidModels.length} invalid checkpoint(s)</summary>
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
          </section>

          {failedJob && (
            <p className="error" data-testid="analysis-job-failed">
              Processing failed [{failedJob.error_code}]: {failedJob.error_message}
            </p>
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
  const unavailable = encoder?.available !== true;
  const cacheStatus = unavailable && !cached ? "unavailable" : cached ? "cached" : "missing";
  const licenceName = encoder?.license_id ?? encoder?.license ?? "";
  return (
    <div className="processing-stat" data-testid={"analysis-encoder-row-" + encoderId}>
      Encoder: {encoder ? encoder.display_name : <code>{encoderId}</code>}{" "}
      {encoder && (
        <span className="analysis-badge" title={encoder.source}>{encoder.category}</span>
      )}{" "}
      <span className="muted">· {cacheStatus}</span>
      {encoder?.license_requires_acceptance === true && (
        <>
          {" "}
          <span className="analysis-badge" data-testid={"analysis-license-badge-" + encoderId}>
            Non-commercial licence: {licenceName.toUpperCase()}
          </span>
        </>
      )}
    </div>
  );
}

function JobProgress({ job, label, testId }: { job: JobInfo; label: string; testId: string }) {
  const done = job.progress_done ?? 0;
  const total = job.progress_total ?? 0;
  const pct = total > 0 ? Math.min(100, (100 * done) / total) : null;
  return (
    <div className="analysis-job" data-testid={testId}>
      <p className="processing-stat">
        {label} — {job.status}
        {job.stage ? ` · ${job.stage}` : ""}
        {total > 0 ? ` · ${done} / ${total} patches` : ""}
      </p>
      {pct !== null && (
        <div className="analysis-progress" aria-label={`${done} of ${total} patches`}>
          <div className="analysis-progress__fill" style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  );
}

/**
 * Every percentage shown here is the backend's D-37 display string (`format_confidence_percent`); Phase 7 adds no
 * TypeScript formatter (D-37). A class without a display string reads "n/a" rather than an invented 0.0%. The numeric
 * value only drives the bar width, and only when it is a finite probability.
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
            <span className="analysis-probs__value">{display?.[name] ?? PHASE7_UI_STRINGS.notAvailable}</span>
          </li>
        );
      })}
    </ul>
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
  const notes = [
    { key: "refit", text: model.refit_note },
    { key: "calibration", text: model.calibration_note },
  ].filter((n): n is { key: string; text: string } => typeof n.text === "string" && n.text.length > 0);
  if (notes.length === 0) return null;
  return (
    <details className="analysis-details" data-testid="analysis-model-qualifiers">
      <summary>{PHASE9_UI_STRINGS.qualifiersSummary}</summary>
      {notes.map((n) => (
        <p key={n.key} className="muted" data-testid={`analysis-model-${n.key}-note`}>
          {n.text}
        </p>
      ))}
    </details>
  );
}

function ModelCardSummary({ model }: { model: ModelInfo }) {
  if (!model.honesty_level) {
    return (
      <p className="processing-stat muted" data-testid="analysis-model-card-line">
        {PHASE7_UI_STRINGS.noModelCard}
      </p>
    );
  }
  const cv = model.cv_estimate;
  const ci = cv?.ci95 ?? null;
  const cvText =
    cv && typeof cv.mean === "number" && Number.isFinite(cv.mean)
      ? cv.mean.toFixed(3)
      : PHASE7_UI_STRINGS.notAvailable;
  const ciText =
    ci && ci.length === 2 && ci.every((b) => typeof b === "number" && Number.isFinite(b))
      ? `${PHASE7_UI_STRINGS.ciLabel} ${(ci[0] as number).toFixed(3)}–${(ci[1] as number).toFixed(3)}`
      : PHASE7_UI_STRINGS.ciUnavailable;
  const heldOut =
    model.held_out_test_status === "evaluated"
      ? PHASE7_UI_STRINGS.heldOutEvaluated
      : PHASE7_UI_STRINGS.heldOutNotEvaluated;
  return (
    <p className="processing-stat muted" data-testid="analysis-model-card-line">
      {model.honesty_level}
      {cv && (
        <>
          {" · "}
          {PHASE7_UI_STRINGS.cvLabel} {cvText} ({ciText}), {PHASE7_UI_STRINGS.selectionEstimate}
        </>
      )}
      {" · "}
      <span data-testid="analysis-held-out-status">{heldOut}</span>
    </p>
  );
}

function PredictionView({ result, model }: { result: InferenceResult; model: ModelInfo | null }) {
  // Calibrated-ness is decided only by modelConfidence() (R-30), never by ad-hoc field checks here.
  const { calibrated } = modelConfidence(result);
  return (
    <div className="analysis-result" data-testid="analysis-prediction">
      <p className="analysis-result__class">
        Predicted class: <strong data-testid="analysis-predicted-class">{result.predicted_class}</strong>
      </p>
      <p className="analysis-confidence" data-testid="analysis-confidence-heading">
        {PHASE7_UI_STRINGS.confidenceHeading}{" "}
        {calibrated ? (
          <span className="analysis-badge" data-testid="analysis-confidence-calibrated">
            {PHASE7_UI_STRINGS.calibratedTag}
          </span>
        ) : (
          <span className="analysis-badge" data-testid="analysis-confidence-uncalibrated">
            {PHASE7_UI_STRINGS.uncalibratedTag}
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
            <summary>{PHASE7_UI_STRINGS.rawSoftmaxSummary}</summary>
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
      <dl className="metadata-grid analysis-meta">
        <dt>Task</dt>
        <dd>{result.task_name ?? result.task_id}</dd>
        <dt>Model</dt>
        <dd>
          {result.model_id} v{result.model_version} ({result.model_architecture})
        </dd>
        <dt>Provenance</dt>
        <dd>{result.model_provenance}</dd>
        <dt>Encoder</dt>
        <dd>
          {result.encoder_ids && result.encoder_ids.length > 1 ? result.encoder_ids.join(" + ") : result.encoder_id}{" "}
          {result.encoder_category ? `· ${result.encoder_category}` : ""}
        </dd>
        <dt>Patches</dt>
        <dd>{result.patch_count}</dd>
        <dt>Device</dt>
        <dd>{result.device.name ?? result.device.device}</dd>
        <dt>Runtime</dt>
        <dd>{result.runtime.total_seconds != null ? `${result.runtime.total_seconds.toFixed(2)} s` : "n/a"}</dd>
        <dt>Features</dt>
        <dd>
          <code>{result.feature_cache_id}</code> {result.feature_cache_hit ? "(cached)" : "(extracted)"}
        </dd>
      </dl>
      <p className="muted analysis-pipeline" data-testid="analysis-pipeline-version">
        Pipeline {result.pipeline_version}
      </p>
      {model?.scope_statement && (
        <p className="muted analysis-scope" data-testid="analysis-scope-statement">
          {model.scope_statement}
        </p>
      )}
      <p className="muted analysis-disclaimer">{result.disclaimer}</p>
    </div>
  );
}

function describePatchConfig(e: PatchExtractionSummary): string {
  const c = e.extraction_config as Record<string, unknown>;
  const size = `${c.output_width}×${c.output_height}px`;
  if (c.resolution_mode === "target_mpp") return `${size} @ ${c.target_mpp_x} µm/px`;
  return `${size} @ native level ${e.native_level} (downsample ${e.native_level_downsample.toFixed(2)})`;
}

function describeRuntime(runtime: Record<string, unknown> | null | undefined): string {
  if (!runtime) return "";
  const device = runtime.device as { device?: string } | undefined;
  const secs = runtime.runtime_seconds as number | undefined;
  const parts = [device?.device, runtime.precision as string | undefined, secs != null ? `${secs.toFixed(1)} s` : null];
  return parts.filter(Boolean).join(" · ");
}
