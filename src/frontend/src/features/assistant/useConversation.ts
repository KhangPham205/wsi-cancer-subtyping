import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import {
  askFollowup,
  deleteConversation,
  getConversation,
  getQATurn,
} from "../../services/assistantApi";
import type { ConversationResponse, QATurnResponse } from "./types";
import { usePoll } from "./usePoll";

/**
 * Follow-up conversation state for one (inference, language) pair
 * (Phase 15, D-24/D-27/D-30).
 *
 * - Loads `GET /inference/{id}/conversation?language=` on mount and on
 *   language change; `conversation_id: null` means an empty history.
 * - `submit` POSTs one follow-up: a 200 terminal/cached answer renders at
 *   once, a 202 polls `GET /qa/{qa_id}` every 1 s. A 202 body carrying
 *   `urgent_notice` keeps that string on the turn until the completed
 *   answer (which itself starts with the urgent block) replaces it.
 * - Delete goes through the inline two-step confirm owned by the caller:
 *   `requestDelete` arms, `confirmDelete` calls
 *   `DELETE /conversations/{id}`; a 409 `turn_in_progress` surfaces as
 *   `deleteError` without clearing. Delete stays available on stale
 *   inferences; the caller disables Ask, not history.
 * - `retry` resubmits a failed turn's question as a new turn.
 * - The input lock (`locked`) holds while any turn is `queued`/`running`
 *   or a submit/poll is in flight. Nothing is ever POSTed from an effect,
 *   and no conversation history is ever sent (follow-ups are stateless).
 */

export const CONVERSATION_LIMIT_DEFAULTS = {
  question_max_chars: 500,
  max_turns: 30,
} as const;

export interface SubmitError {
  code: string | null;
  message: string;
}

export interface UseConversation {
  /** Null while the initial GET is in flight. */
  conversation: ConversationResponse | null;
  loading: boolean;
  loadError: SubmitError | null;
  turns: QATurnResponse[];
  limits: { question_max_chars: number; max_turns: number };
  stale: boolean;
  /** True while a submit POST, a 202 poll, or any queued/running turn exists. */
  locked: boolean;
  submitting: boolean;
  /** The last submit/poll failure (409 `inference_pipeline_stale` included). */
  submitError: SubmitError | null;
  /**
   * Ask one question. Resolves with the failure on error, or null when the
   * turn was accepted (200 rendered at once, 202 polling).
   */
  submit: (question: string, suggestedKey?: string | null) => Promise<SubmitError | null>;
  /** Resubmit a failed turn's question as a new turn. */
  retry: (qaId: string) => Promise<SubmitError | null>;
  deleteArmed: boolean;
  deleteError: SubmitError | null;
  requestDelete: () => void;
  cancelDelete: () => void;
  confirmDelete: () => Promise<void>;
}

function errorOf(error: unknown, fallback: string): SubmitError {
  return {
    code: error instanceof ApiError ? error.code : null,
    message: error instanceof Error ? error.message : fallback,
  };
}

function sortedTurns(turns: QATurnResponse[]): QATurnResponse[] {
  return [...turns].sort((a, b) => a.turn_index - b.turn_index);
}

function isActiveTurn(turn: QATurnResponse): boolean {
  return turn.status === "queued" || turn.status === "running";
}

function isTerminalTurn(turn: QATurnResponse): boolean {
  return turn.status === "completed" || turn.status === "failed";
}

export function useConversation(
  inferenceId: string | null,
  language: "en" | "vi",
): UseConversation {
  const [conversation, setConversation] = useState<ConversationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<SubmitError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<SubmitError | null>(null);
  const [deleteArmed, setDeleteArmed] = useState(false);
  const [deleteError, setDeleteError] = useState<SubmitError | null>(null);
  const pollQaIdRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    pollQaIdRef.current = null;
    setConversation(null);
    setLoading(true);
    setLoadError(null);
    setSubmitting(false);
    setSubmitError(null);
    setDeleteArmed(false);
    setDeleteError(null);
    if (inferenceId === null) {
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    void getConversation(inferenceId, language).then(
      (row) => {
        if (cancelled) {
          return;
        }
        setConversation({ ...row, turns: sortedTurns(row.turns) });
        setLoading(false);
        // Adopt an in-flight turn left behind by a remount or a language
        // switch so its stage keeps polling honestly instead of stalling.
        const active = sortedTurns(row.turns).filter(isActiveTurn).pop() ?? null;
        pollQaIdRef.current = active?.qa_id ?? null;
      },
      (error: unknown) => {
        if (!cancelled) {
          setLoadError(errorOf(error, "The conversation could not be loaded."));
          setLoading(false);
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [inferenceId, language]);

  const upsertTurn = useCallback(
    (turn: QATurnResponse) => {
      setConversation((prev) => {
        if (prev === null) {
          return {
            conversation_id: turn.conversation_id,
            inference_id: turn.inference_id,
            language: turn.language,
            stale: false,
            turns: [turn],
            limits: { ...CONVERSATION_LIMIT_DEFAULTS },
          } satisfies ConversationResponse;
        }
        const rest = prev.turns.filter((existing) => existing.qa_id !== turn.qa_id);
        return { ...prev, turns: sortedTurns([...rest, turn]) };
      });
    },
    [],
  );

  usePoll(
    async () => {
      const pollId = pollQaIdRef.current;
      if (pollId === null) {
        return "stop";
      }
      try {
        const row = await getQATurn(pollId);
        upsertTurn(row);
        if (isTerminalTurn(row)) {
          pollQaIdRef.current = null;
          return "stop";
        }
        return "continue";
      } catch (error: unknown) {
        if (error instanceof ApiError && error.status === 404) {
          return "continue";
        }
        setSubmitError(errorOf(error, "The question could not be answered."));
        pollQaIdRef.current = null;
        return "stop";
      }
    },
    { active: pollQaIdRef.current !== null, intervalMs: 1000 },
  );

  const submit = useCallback(
    async (question: string, suggestedKey?: string | null): Promise<SubmitError | null> => {
      if (inferenceId === null || submitting || pollQaIdRef.current !== null) {
        return null;
      }
      setSubmitting(true);
      setSubmitError(null);
      try {
        const row = await askFollowup(inferenceId, {
          question,
          language,
          suggested_key: suggestedKey ?? null,
        });
        upsertTurn(row);
        if (!isTerminalTurn(row)) {
          pollQaIdRef.current = row.qa_id;
        }
        return null;
      } catch (error: unknown) {
        const failure = errorOf(error, "The question could not be asked.");
        setSubmitError(failure);
        return failure;
      } finally {
        setSubmitting(false);
      }
    },
    [inferenceId, language, submitting, upsertTurn],
  );

  const retry = useCallback(
    async (qaId: string): Promise<SubmitError | null> => {
      const failed = conversation?.turns.find(
        (turn) => turn.qa_id === qaId && turn.status === "failed",
      );
      if (failed === undefined) {
        return null;
      }
      return submit(failed.question, failed.suggested_key);
    },
    [conversation, submit],
  );

  const requestDelete = useCallback(() => {
    setDeleteArmed(true);
    setDeleteError(null);
  }, []);

  const cancelDelete = useCallback(() => {
    setDeleteArmed(false);
    setDeleteError(null);
  }, []);

  const confirmDelete = useCallback(async () => {
    const conversationId = conversation?.conversation_id;
    if (inferenceId === null || conversationId === null || conversationId === undefined) {
      setDeleteArmed(false);
      return;
    }
    try {
      await deleteConversation(conversationId);
      setDeleteArmed(false);
      setDeleteError(null);
      const row = await getConversation(inferenceId, language);
      setConversation({ ...row, turns: sortedTurns(row.turns) });
      pollQaIdRef.current = null;
    } catch (error: unknown) {
      setDeleteError(errorOf(error, "The conversation could not be deleted."));
    }
  }, [conversation, inferenceId, language]);

  const turns = conversation?.turns ?? [];
  const locked =
    submitting || pollQaIdRef.current !== null || turns.some(isActiveTurn);

  return {
    conversation,
    loading,
    loadError,
    turns,
    limits: conversation?.limits ?? { ...CONVERSATION_LIMIT_DEFAULTS },
    stale: conversation?.stale ?? false,
    locked,
    submitting,
    submitError,
    submit,
    retry,
    deleteArmed,
    deleteError,
    requestDelete,
    cancelDelete,
    confirmDelete,
  };
}
