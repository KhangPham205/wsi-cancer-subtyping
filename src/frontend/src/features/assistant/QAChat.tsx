import { useEffect, useState } from "react";
import type { ScreeningResponse } from "../../services/api";
import { useLang, useT } from "../../i18n";
import { useSafetyTexts } from "../../i18n/safetyTexts";
import { getSuggestedQuestions } from "../../services/assistantApi";
import { AnswerRenderer } from "./AnswerRenderer";
import { badgesFor } from "./answerModel";
import { assistantAvailability, type AvailabilityReason } from "./availability";
import { OutcomeBadge } from "./OutcomeBadge";
import { QuestionInput } from "./QuestionInput";
import { SuggestedQuestions } from "./SuggestedQuestions";
import { bt } from "./texts";
import type { AssistantStatus, QATurnResponse, SuggestedQuestion } from "./types";
import { useConversation } from "./useConversation";

/**
 * Stateless follow-up Q&A chat (Phase 15, D-24..D-31).
 *
 * - Turns render Q-then-A in `turn_index` order; the question is the
 *   sanitised, PII-redacted text the API owns, the answer renders through
 *   `AnswerRenderer` with `OutcomeBadge` from `badgesFor`.
 * - A 202 turn shows its `urgent_notice` emergency block at once above the
 *   stage line (polite live region); the completed answer, which itself
 *   starts with the urgent block, replaces it.
 * - Ask availability comes only from the 15-01 `assistantAvailability`
 *   matrix plus the observed per-`inference_id` 409
 *   `inference_pipeline_stale` flag (XR-07): that flag disables Ask while
 *   history stays readable and deletable. Nothing is re-derived here.
 * - History is read-only on a stale inference (delete stays allowed).
 *   Delete uses the inline two-step confirm, never `window.confirm`.
 * - Notices `qa.stateless_notice`/`qa.storage_notice` are backend
 *   `report_ui` texts read through `useSafetyTexts`, never frontend copy.
 */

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

export interface QAChatProps {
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

export function QAChat(props: QAChatProps) {
  const { inferenceId } = props;
  const t = useT();
  const [lang] = useLang();
  const conv = useConversation(inferenceId, lang);
  const [draft, setDraft] = useState("");
  const [suggestedKey, setSuggestedKey] = useState<string | null>(null);
  const [suggested, setSuggested] = useState<SuggestedQuestion[]>([]);
  const textsState = useSafetyTexts(lang);
  const texts = textsState.texts?.texts ?? null;
  const table = texts ?? {};

  useEffect(() => {
    setDraft("");
    setSuggestedKey(null);
  }, [inferenceId, lang]);

  useEffect(() => {
    let cancelled = false;
    setSuggested([]);
    void getSuggestedQuestions(lang).then(
      (rows) => {
        if (!cancelled) {
          setSuggested(rows);
        }
      },
      () => {
        if (!cancelled) {
          setSuggested([]);
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [lang]);

  const submitError = conv.submitError;
  useEffect(() => {
    if (submitError !== null && submitError.code === "inference_pipeline_stale") {
      props.onPipelineConflict();
    } else if (
      submitError !== null &&
      (submitError.code === "stale_inference" || submitError.code === "inference_not_found")
    ) {
      props.onStaleConflict();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [submitError]);

  const availability = assistantAvailability({
    inferenceId,
    screening: props.screening,
    modelAvailable: props.modelAvailable,
    status: props.status,
    statusError: props.statusError,
    inferenceStale: props.inferenceStale,
    pipelineStale: props.pipelineStale,
  });
  // XR-07: an observed 409 for this inference disables Ask (history plus
  // delete stay); the matrix alone keeps qa enabled for router-terminal
  // answers, which the served 200 terminal turns below still show.
  const qaReason: AvailabilityReason | null = props.pipelineStale
    ? "inference_pipeline_stale"
    : availability.qa;
  const askDisabled = qaReason !== null;

  const handleAsk = async () => {
    const failure = await conv.submit(draft, suggestedKey);
    if (failure === null) {
      setDraft("");
      setSuggestedKey(null);
    }
  };

  return (
    <section className="qa-chat" data-testid="qa-chat" aria-label={t("qa.question_label")}>
      <h3 className="qa-chat__title">{t("qa.question_label")}</h3>
      {qaReason !== null ? (
        <p className="analysis-unavailable" data-testid="assistant-disabled-reason">
          {t(REASON_KEYS[qaReason])}
        </p>
      ) : null}
      {props.inferenceStale ? (
        <p className="muted qa-chat__readonly" data-testid="qa-stale-readonly">{t("qa.stale_readonly")}</p>
      ) : null}
      {conv.loadError !== null ? (
        <p className="error" role="alert" data-testid="qa-load-error">
          [{conv.loadError.code ?? "unknown"}] {conv.loadError.message}
        </p>
      ) : null}
      {conv.loading ? (
        <p className="muted" role="status">
          {t("assistant.loading")}
        </p>
      ) : (
        <div className="qa-chat__history" data-testid="qa-history">
          {conv.turns.length === 0 ? (
            <p className="muted" data-testid="qa-empty-history">
              {t("qa.empty_history")}
            </p>
          ) : (
            conv.turns.map((turn) => (
              <QATurn
                key={turn.qa_id}
                turn={turn}
                texts={table}
                onRetry={() => void conv.retry(turn.qa_id)}
              />
            ))
          )}
        </div>
      )}
      <SuggestedQuestions
        questions={suggested}
        onSelect={(text, key) => {
          setDraft(text);
          setSuggestedKey(key);
        }}
      />
      <QuestionInput
        value={draft}
        onChange={(value) => {
          setDraft(value);
          setSuggestedKey(null);
        }}
        onSubmit={() => void handleAsk()}
        questionMaxChars={conv.limits.question_max_chars}
        maxTurns={conv.limits.max_turns}
        turnCount={conv.turns.length}
        locked={conv.locked}
        askDisabled={askDisabled}
      />
      {conv.turns.length >= conv.limits.max_turns ? (
        <p className="muted" data-testid="qa-limit-reached">
          {t("qa.limit_reached")}
        </p>
      ) : null}
      {conv.submitError !== null ? (
        <p className="error" role="alert" data-testid="qa-submit-error">
          {conv.submitError.code === "conversation_limit_reached"
            ? t("qa.limit_reached")
            : conv.submitError.message}
        </p>
      ) : null}
      <p className="qa-notice" data-testid="qa-stateless-notice">
        {bt(texts, "qa.stateless_notice") ?? ""}
      </p>
      <p className="qa-notice" data-testid="qa-storage-notice">
        {bt(texts, "qa.storage_notice") ?? ""}
      </p>
      {conv.conversation?.conversation_id != null && conv.turns.length > 0 ? (
        <div className="qa-chat__delete">
          {!conv.deleteArmed ? (
            <button
              type="button"
              data-testid="qa-delete"
              className="processing-btn"
              onClick={conv.requestDelete}
            >
              {t("qa.delete")}
            </button>
          ) : (
            <div className="qa-chat__confirm">
              <span>{t("qa.delete_confirm")}</span>{" "}
              <button
                type="button"
                data-testid="qa-delete-confirm"
                className="processing-btn"
                onClick={() => void conv.confirmDelete()}
              >
                {t("qa.delete")}
              </button>{" "}
              <button
                type="button"
                data-testid="qa-delete-cancel"
                className="processing-btn"
                onClick={conv.cancelDelete}
              >
                {t("qa.delete_cancel")}
              </button>
            </div>
          )}
          {conv.deleteError !== null ? (
            <p className="error" role="alert" data-testid="qa-delete-error">
              [{conv.deleteError.code ?? "unknown"}] {conv.deleteError.message}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function stageLabel(stage: string | null, t: ReturnType<typeof useT>): string {
  if (stage !== null && stage in STAGE_KEYS) {
    return t(STAGE_KEYS[stage as keyof typeof STAGE_KEYS]);
  }
  return t("assistant.stage.working");
}

function QATurn({
  turn,
  texts,
  onRetry,
}: {
  turn: QATurnResponse;
  texts: Record<string, string>;
  onRetry: () => void;
}) {
  const t = useT();
  const active = turn.status === "queued" || turn.status === "running";
  return (
    <article className="qa-turn" data-testid={`qa-turn-${turn.turn_index}`}>
      <div className="qa-turn__question">
        <p>{turn.question}</p>
      </div>
      {turn.urgent_notice !== null && turn.answer === null ? (
        <div
          role="note"
          data-variant="emergency"
          data-role="urgent"
          className="answer-callout qa-turn__urgent"
          data-testid="qa-urgent-notice"
        >
          <p>{turn.urgent_notice}</p>
        </div>
      ) : null}
      {active ? (
        <p className="qa-turn__stage" data-testid="qa-stage" aria-live="polite" role="status">
          {stageLabel(turn.stage, t)}
        </p>
      ) : null}
      {turn.answer !== null ? (
        <div className="qa-turn__answer">
          <OutcomeBadge badges={badgesFor(turn.answer)} texts={texts} answer={turn.answer} />
          <AnswerRenderer answer={turn.answer} answerKey={turn.qa_id} />
        </div>
      ) : null}
      {turn.status === "failed" ? (
        <p className="error qa-turn__error" role="alert" data-testid={`qa-turn-error-${turn.turn_index}`}>
          [{turn.error_code ?? "unknown"}] {turn.error_message ?? t("qa.turn_failed")}{" "}
          <button
            type="button"
            data-testid={`qa-retry-${turn.turn_index}`}
            className="processing-btn"
            onClick={onRetry}
          >
            {t("assistant.retry")}
          </button>
        </p>
      ) : null}
    </article>
  );
}
