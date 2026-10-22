import { useEffect } from "react";
import { ApiError } from "../../services/api";
import type { ScreeningResponse } from "../../services/api";
import { useLang, useT } from "../../i18n";
import { useSafetyTexts } from "../../i18n/safetyTexts";
import { AnswerRenderer } from "./AnswerRenderer";
import { OutcomeBadge } from "./OutcomeBadge";
import { SourcesList } from "./SourcesList";
import { badgesFor } from "./answerModel";
import { assistantAvailability, type AvailabilityReason } from "./availability";
import { bt } from "./texts";
import type { AssistantStatus, InsightResponse } from "./types";
import { useInsight, type InsightLoad } from "./useInsight";

/**
 * User-initiated AI Insight (Phase 15, D-19/D-20/D-21/D-22/D-23).
 *
 * No POST happens on mount: en plus vi rows are GET-fetched, 404
 * `insight_not_found` means none. "Generate AI Insight" POSTs once; a 200
 * renders at once, a 202 polls `GET /insights/{id}` every 1 s. Progress is
 * a stage label plus token count in `aria-live="polite"` — never a
 * percentage. Failed jobs show `[code] message` plus Retry (a new POST).
 */



/** Existing answers stay readable for these reasons; only new work stops. */
const READABLE_REASONS: ReadonlySet<AvailabilityReason> = new Set([
  "inference_stale",
  "inference_pipeline_stale",
]);

const REASON_KEYS = {
  model_unavailable: "assistant.reason.model_unavailable",
  no_inference: "assistant.reason.no_inference",
  inference_stale: "assistant.reason.inference_stale",
  synthetic_refused: "assistant.reason.synthetic_refused",
  inference_pipeline_stale: "assistant.reason.inference_pipeline_stale",
  assistant_disabled: "assistant.reason.assistant_disabled",
  llm_unavailable: "assistant.reason.llm_unavailable",
  llm_unsupported_version: "assistant.reason.llm_unsupported_version",
  llm_model_missing: "assistant.reason.llm_model_missing",
  llm_digest_mismatch: "assistant.reason.llm_digest_mismatch",
  index_unavailable: "assistant.reason.index_unavailable",
  index_incompatible: "assistant.reason.index_incompatible",
  status_unknown: "assistant.reason.status_unknown",
  path_config: "assistant.reason.path_config",
} as const;

const STAGE_KEYS = {
  queued: "assistant.stage.queued",
  starting: "assistant.stage.starting",
  waiting_gpu: "assistant.stage.waiting_gpu",
  retrieving: "assistant.stage.retrieving",
  loading_model: "assistant.stage.loading_model",
  generating: "assistant.stage.generating",
  validating: "assistant.stage.validating",
  persisting: "assistant.stage.persisting",
  completed: "assistant.stage.completed",
  failed: "assistant.stage.failed",
} as const;

export interface InsightPanelProps {
  inferenceId: string | null;
  screening: ScreeningResponse | null;
  modelAvailable: boolean;
  status: AssistantStatus | null;
  statusError: boolean;
  pipelineStale: boolean;
  inferenceStale: boolean;
  onPipelineConflict: () => void;
  onStaleConflict: () => void;
}

export function InsightPanel(props: InsightPanelProps) {
  const { inferenceId } = props;
  const t = useT();
  const [lang] = useLang();
  const insight = useInsight(inferenceId);
  const availability = assistantAvailability({
    inferenceId,
    screening: props.screening,
    modelAvailable: props.modelAvailable,
    status: props.status,
    statusError: props.statusError,
    inferenceStale: props.inferenceStale,
    pipelineStale: props.pipelineStale,
  });
  const textsState = useSafetyTexts(lang);
  const texts = textsState.texts?.texts ?? null;

  const generateError = insight.generateError;
  useEffect(() => {
    if (generateError !== null && generateError.code === "inference_pipeline_stale") {
      props.onPipelineConflict();
    } else if (
      generateError !== null &&
      (generateError.code === "stale_inference" || generateError.code === "inference_not_found")
    ) {
      props.onStaleConflict();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [generateError]);

  const blocking = availability.insight;
  // A 409 discovered mid-poll surfaces through generateError above; while it
  // is set the matrix already disables Generate for reasons 3/5.
  if (blocking !== null && !READABLE_REASONS.has(blocking)) {
    return (
      <section className="insight-panel" data-testid="insight-panel" aria-label={bt(texts, "insight.heading") ?? "insight.heading"}>
        <h3>{bt(texts, "insight.heading") ?? t("assistant.insight_generate")}</h3>
        <p className="analysis-unavailable" data-testid="assistant-disabled-reason">
          {t(REASON_KEYS[blocking])}
        </p>
        <p className="insight-panel__empty">{bt(texts, "insight.no_summary") ?? ""}</p>
        {props.status?.message.admin_hint != null ? (
          <details className="analysis-details">
            <summary>{t("assistant.admin_details")}</summary>
            <div lang="en">{props.status.message.admin_hint}</div>
          </details>
        ) : null}
      </section>
    );
  }

  const current: InsightLoad = lang === "en" ? insight.en : insight.vi;
  const other: InsightLoad = lang === "en" ? insight.vi : insight.en;

  return (
    <section className="insight-panel" data-testid="insight-panel" aria-label={bt(texts, "insight.heading") ?? "insight.heading"}>
      <h3>{bt(texts, "insight.heading") ?? t("assistant.insight_generate")}</h3>
      {blocking !== null ? (
        <p className="analysis-unavailable" data-testid="assistant-disabled-reason">
          {t(REASON_KEYS[blocking])}
        </p>
      ) : null}
      <InsightBody
        lang={lang}
        current={current}
        other={other}
        generating={insight.generating}
        stage={insight.stage}
        tokensOut={insight.tokensOut}
        jobMessage={insight.jobMessage}
        generateError={insight.generateError}
        texts={texts}
        status={props.status}
        disabled={blocking !== null}
        onGenerate={() => void insight.generate(lang)}
      />
    </section>
  );
}

function stageLabel(stage: string | null, t: ReturnType<typeof useT>): string {
  if (stage !== null && stage in STAGE_KEYS) {
    return t(STAGE_KEYS[stage as keyof typeof STAGE_KEYS]);
  }
  return t("assistant.stage.working");
}

function InsightBody({
  lang,
  current,
  other,
  generating,
  stage,
  tokensOut,
  jobMessage,
  generateError,
  texts,
  status,
  disabled,
  onGenerate,
}: {
  lang: "en" | "vi";
  current: InsightLoad;
  other: InsightLoad;
  generating: boolean;
  stage: string | null;
  tokensOut: number | null;
  jobMessage: string | null;
  generateError: { code: string | null; message: string } | null;
  texts: Record<string, string> | null;
  status: AssistantStatus | null;
  disabled: boolean;
  onGenerate: () => void;
}) {
  const t = useT();

  if (current.state === "loading") {
    return (
      <div className="muted" role="status">
        {t("assistant.loading")}
      </div>
    );
  }

  const attempt = jobMessage !== null ? /attempt (\d+)\/(\d+)/.exec(jobMessage) : null;

  const progress =
    generating || (current.state === "none" && stage !== null) ? (
      <div className="insight-panel__stage" data-testid="insight-stage" aria-live="polite" role="status">
        {attempt !== null ? (
          <span>{t("assistant.stage.repair_attempt", { done: attempt[1], total: attempt[2] })}</span>
        ) : (
          <span>
            {tokensOut !== null && stage !== null
              ? t("assistant.stage_tokens", { phase: stageLabel(stage, t), count: tokensOut })
              : stageLabel(stage, t)}
          </span>
        )}
      </div>
    ) : null;

  const busyLine =
    status !== null && (status.llm.state === "busy_gpu" || status.gpu.state.startsWith("busy")) ? (
      <p className="insight-panel__busy" role="status">
        {t("assistant.stage.waiting_gpu_holder", {
          purpose: status.gpu.holder?.purpose ?? status.llm.busy?.purpose ?? "",
          done: status.gpu.holder?.progress_done ?? "",
          total: status.gpu.holder?.progress_total ?? "",
        })}
      </p>
    ) : null;

  const coldHint =
    status !== null && status.llm.state === "ready_cold" ? (
      <p className="insight-panel__cold">{t("assistant.cold_hint")}</p>
    ) : null;

  if (current.state === "ready") {
    const row = current.insight;
    return (
      <div>
        {!row.is_current ? (
          <p className="insight-panel__older">
            {bt(texts, "insight.older_configuration") ?? ""}
            {!disabled ? (
              <button type="button" data-testid="insight-generate" className="processing-btn" onClick={onGenerate}>
                {t("assistant.insight_generate")}
              </button>
            ) : null}
          </p>
        ) : null}
        <InsightAnswer answer={row} texts={texts} />
        {progress}
        {generateError !== null ? (
          <p className="error" role="alert">
            [{generateError.code ?? "unknown"}] {generateError.message}{" "}
            {!disabled ? (
              <button type="button" className="processing-btn" onClick={onGenerate}>
                {t("assistant.retry")}
              </button>
            ) : null}
          </p>
        ) : null}
      </div>
    );
  }

  if (current.state === "error" && !generating) {
    return (
      <div>
        {progress}
        {busyLine}
        {coldHint}
        <p className="error" role="alert">
          [{current.code ?? "unknown"}] {current.message}{" "}
          {!disabled ? (
            <button type="button" data-testid="insight-generate" className="processing-btn" onClick={onGenerate}>
              {t("assistant.retry")}
            </button>
          ) : null}
        </p>
      </div>
    );
  }

  // No insight in the UI language: fall back to the other language, if any.
  if (other.state === "ready") {
    const row = other.insight;
    return (
      <div>
        <InsightAnswer answer={row} texts={texts} />
        {!disabled ? (
          <button type="button" data-testid="insight-generate" className="processing-btn" onClick={onGenerate}>
            {t("assistant.generate_in_language", { language: lang === "vi" ? "Tiếng Việt" : "English" })}
          </button>
        ) : null}
        {progress}
      </div>
    );
  }

  return (
    <div>
      <p className="insight-panel__empty">{bt(texts, "insight.no_summary") ?? ""}</p>
      {progress}
      {busyLine}
      {coldHint}
      {generateError !== null ? (
        <p className="error" role="alert">
          [{generateError.code ?? "unknown"}] {generateError.message}{" "}
          {!disabled ? (
            <button type="button" className="processing-btn" onClick={onGenerate}>
              {t("assistant.retry")}
            </button>
          ) : null}
        </p>
      ) : null}
      {!disabled && !generating ? (
        <button type="button" data-testid="insight-generate" className="processing-btn" onClick={onGenerate}>
          {t("assistant.insight_generate")}
        </button>
      ) : null}
    </div>
  );
}

function InsightAnswer({ answer, texts }: { answer: InsightResponse; texts: Record<string, string> | null }) {
  const t = useT();
  const badges = answer.answer !== null ? badgesFor(answer.answer) : { primary: null, synthetic: false };
  const table = texts ?? {};
  const provenance = answer.answer?.provenance;
  const footer =
    answer.answer !== null && provenance !== undefined ? (
      answer.answer.outcome === "fallback" ? (
        <p className="insight-panel__provenance">
          {t("assistant.provenance_fallback", {
            model: provenance.llm_model ?? "",
            count: answer.answer.evidence.length,
            at: provenance.generated_at ?? "",
            standard: table["badges.standard_response.description"] ?? "",
          })}
        </p>
      ) : (
        <p className="insight-panel__provenance">
          {t("assistant.provenance", {
            model: provenance.llm_model ?? "",
            count: answer.answer.evidence.length,
            at: provenance.generated_at ?? "",
            cited: answer.answer.grounding.sentences_cited,
            total: answer.answer.grounding.sentences_total,
          })}
        </p>
      )
    ) : null;
  if (answer.answer === null) {
    return null;
  }
  return (
    <div className="insight-panel__answer">
      <OutcomeBadge badges={badges} texts={table} />
      <AnswerRenderer answer={answer.answer} answerKey={answer.insight_id} />
      <SourcesList answer={answer.answer} answerKey={answer.insight_id} />
      {footer}
    </div>
  );
}

export function isApiErrorCode(error: unknown, code: string): boolean {
  return error instanceof ApiError && error.code === code;
}
