import { useState } from "react";
import { cancelJob, startAnalysis } from "../../services/api";
import type { JobInfo } from "../../services/api";
import { formatNumber, useLang, useT } from "../../i18n";
import type { MessageKey } from "../../i18n";
import type { AnalysisSelection } from "../screening/screeningState";
import { formatDuration, jobElapsedSeconds, jobErrorMessage, jobEtaSeconds } from "./jobText";
import { modelLabel } from "./modelLabels";

interface AnalyzeCardProps {
  slideId: string;
  /** The AnalysisPanel's selection: this card adds no polling loop of its own. */
  selection: AnalysisSelection;
  onModelChange: (modelId: string) => void;
  /** A job was started or cancelled: the status must be read again. */
  onJobsChanged: () => void;
  onViewResult: () => void;
}

const isAnalysisJob = (job: JobInfo) => job.job_type === "inference" || job.job_type === "feature_extraction";

const STEPS: readonly MessageKey[] = ["analyze.step.tissue", "analyze.step.patches", "analyze.step.predict"];

/** What the running step is doing, in words; the worker's own stage names stay in the Advanced tab. */
const STAGE_KEYS: Record<string, MessageKey> = {
  queued: "analyze.stage.queued",
  waiting_gpu: "analyze.stage.waiting_gpu",
};

function stepOf(job: JobInfo): number {
  return job.stage === "mil_inference" || job.stage === "completed" || job.stage === "result_reused" ? 2 : 1;
}

/** One action for the whole analysis (Phase 22 step 4): start, progress, cancel, retry, open the result. Never the predicted class. */
export function AnalyzeCard({ slideId, selection, onModelChange, onJobsChanged, onViewResult }: AnalyzeCardProps) {
  const t = useT();
  const [pending, setPending] = useState<"start" | "cancel" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { status, model, result } = selection;

  if (status === null) {
    return selection.loadError !== null ? (
      <p className="error" role="alert">
        {selection.loadError}
      </p>
    ) : (
      <p className="muted" role="status">
        {t("analysis.loading")}
      </p>
    );
  }

  const run = async (kind: "start" | "cancel", action: () => Promise<unknown>) => {
    setPending(kind);
    setError(null);
    try {
      await action();
      onJobsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("analyze.request_failed"));
    } finally {
      setPending(null);
    }
  };
  const start = () => model && run("start", () => startAnalysis(slideId, model.model_id));

  const models = status.models.filter((m) => m.status === "available");
  const active = status.active_jobs.find(isAnalysisJob) ?? null;
  const last = status.recent_jobs.find(isAnalysisJob) ?? null;
  const failed = result === null && last?.status === "failed" ? last : null;
  const cancelled = failed?.error_code === "cancelled";
  const running = active !== null || pending === "start";

  return (
    <section className="analyze-card" data-testid="analyze-card" aria-labelledby="analyze-title">
      <h2 id="analyze-title">
        {t(running ? "analyze.title.running" : result ? "analyze.title.ready" : failed ? (cancelled ? "analyze.title.cancelled" : "analyze.title.failed") : "analyze.title.idle")}
      </h2>

      {running ? (
        <>
          <Progress job={active} />
          <p className="muted">{t("analyze.leave")}</p>
          {active && (
            <button
              type="button"
              className="processing-btn"
              disabled={pending !== null}
              onClick={() => run("cancel", () => cancelJob(active.job_id))}
              data-testid="analyze-cancel"
            >
              {t(pending === "cancel" ? "analyze.cancelling" : "analyze.cancel")}
            </button>
          )}
        </>
      ) : model === null ? (
        <p className="analysis-unavailable" data-testid="analyze-no-model">
          {status.model_unavailable_message}
        </p>
      ) : (
        <>
          {failed && !cancelled ? (
            <div className="error" role="alert" data-testid="analyze-failed">
              <p>{jobErrorMessage(failed, t)}</p>
            </div>
          ) : (
            <p>{t(result ? "analyze.ready" : "analyze.intro")}</p>
          )}
          <label className="analyze-card__model">
            {t("analyze.model")}
            <select
              className="analysis-select"
              value={model.model_id}
              onChange={(e) => onModelChange(e.target.value)}
              data-testid="analyze-model"
            >
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {modelLabel(m)}
                </option>
              ))}
            </select>
          </label>
          {model.experimental === true && (
            <p>
              <span className="analysis-badge">{t("analysis.model.experimental_badge")}</span> {t("analysis.model.experimental_note")}
            </p>
          )}
          {model.provenance === "synthetic_test_fixture" && <p className="error">{t("analysis.model.synthetic")}</p>}
          {result ? (
            <button
              type="button"
              className="processing-btn processing-btn--active"
              onClick={onViewResult}
              data-testid="analyze-view-result"
            >
              {t("analyze.view_result")}
            </button>
          ) : (
            <button type="button" className="processing-btn processing-btn--active" onClick={start} data-testid="analyze-start">
              {t(failed ? "analyze.retry" : "analyze.start")}
            </button>
          )}
        </>
      )}
      {error !== null && (
        <p className="error" role="alert" data-testid="analyze-error">
          {error}
        </p>
      )}
    </section>
  );
}

/** Three steps with the real patch counts. `job === null` means the server is still finding tissue and patches. */
function Progress({ job }: { job: JobInfo | null }) {
  const t = useT();
  const [lang] = useLang();
  const current = job === null ? 0 : stepOf(job);
  const done = job?.progress_done ?? 0;
  const total = job?.progress_total ?? 0;
  const counting = job?.stage === "feature_extraction" && total > 0;
  const elapsed = job?.started_at ? jobElapsedSeconds(job) : null;
  const eta = counting && elapsed !== null ? jobEtaSeconds(job, elapsed) : null;
  const stageKey = job === null ? undefined : STAGE_KEYS[job.status === "queued" ? "queued" : (job.stage ?? "")];
  const count = (n: number) => formatNumber(n, lang, { fractionDigits: 0 });
  return (
    <div data-testid="analyze-progress">
      <ol className="analyze-steps">
        {STEPS.map((key, i) => {
          const state = i < current ? "done" : i === current ? "running" : "todo";
          return (
            <li key={key} className={`analyze-steps__item analyze-steps__item--${state}`} aria-current={state === "running" ? "step" : undefined}>
              <span>{t(key)}</span>
              <span className="muted">
                {state === "running"
                  ? counting
                    ? t("analysis.job.patches", { done: count(done), total: count(total) })
                    : t(stageKey ?? "workflow.status.running")
                  : t(state === "done" ? "workflow.status.done" : "workflow.status.todo")}
              </span>
            </li>
          );
        })}
      </ol>
      {counting && (
        <div
          className="analysis-progress"
          role="progressbar"
          aria-label={t("analyze.step.patches")}
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={done}
        >
          <div className="analysis-progress__fill" style={{ width: `${Math.min(100, (100 * done) / total)}%` }} />
        </div>
      )}
      {elapsed !== null && (
        <p className="muted analyze-card__time">
          {t("analysis.job.elapsed", { elapsed: formatDuration(elapsed, t) })}
          {eta !== null && ` · ${t("analysis.job.remaining", { eta: formatDuration(eta, t) })}`}
        </p>
      )}
    </div>
  );
}
