import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { createInsight, getInsight, getInsightForInference } from "../../services/assistantApi";
import type { InsightResponse } from "./types";
import { usePoll } from "./usePoll";

/**
 * Insight loading state for one language (Phase 15, D-19/D-20).
 *
 * - `loading`: the initial GET pair is in flight.
 * - `none`: the GET answered 404 `insight_not_found`.
 * - `ready`: a completed insight row.
 * - `error`: any other failure (code preserved for the 409 R-47 case).
 */
export type InsightLoad =
  | { state: "loading" }
  | { state: "none" }
  | { state: "ready"; insight: InsightResponse }
  | { state: "error"; code: string | null; message: string };

export interface UseInsight {
  en: InsightLoad;
  vi: InsightLoad;
  /** A Generate POST (or its 202 poll) is in flight. */
  generating: boolean;
  /** Live stage label while generating, plus token count while `generating`. */
  stage: string | null;
  tokensOut: number | null;
  /** Latest `job.message` while generating (drives the repair-attempt line). */
  jobMessage: string | null;
  /** The last Generate failure (409 `inference_pipeline_stale` included). */
  generateError: { code: string | null; message: string } | null;
  /** POST once: a 200 renders at once, a 202 polls `GET /insights/{id}`. */
  generate: (language: "en" | "vi") => Promise<void>;
}

function jobMessageOf(row: InsightResponse): string | null {
  const job = row.job as { message?: unknown } | null;
  if (job !== null && typeof job === "object" && typeof job.message === "string") {
    return job.message;
  }
  return null;
}

function toLoad(row: InsightResponse): InsightLoad {
  if (row.status === "completed" && row.answer !== null) {
    return { state: "ready", insight: row };
  }
  if (row.status === "failed") {
    return {
      state: "error",
      code: row.error_code,
      message: row.error_message ?? "Insight generation failed.",
    };
  }
  return { state: "none" };
}

function loadErrorOf(error: unknown): InsightLoad {
  if (error instanceof ApiError && error.status === 404 && error.code === "insight_not_found") {
    return { state: "none" };
  }
  return {
    state: "error",
    code: error instanceof ApiError ? error.code : null,
    message: error instanceof Error ? error.message : "Insight could not be loaded.",
  };
}

/**
 * GET en plus vi on mount (never POST), Generate POSTs once per click.
 * POSTs happen only in the click handler, never in an effect (D-10).
 */
export function useInsight(inferenceId: string | null): UseInsight {
  const [en, setEn] = useState<InsightLoad>({ state: "loading" });
  const [vi, setVi] = useState<InsightLoad>({ state: "loading" });
  const [generating, setGenerating] = useState(false);
  const [stage, setStage] = useState<string | null>(null);
  const [tokensOut, setTokensOut] = useState<number | null>(null);
  const [jobMessage, setJobMessage] = useState<string | null>(null);
  const [generateError, setGenerateError] = useState<{ code: string | null; message: string } | null>(null);
  const pollIdRef = useRef<string | null>(null);
  const pollLangRef = useRef<"en" | "vi">("en");

  useEffect(() => {
    let cancelled = false;
    pollIdRef.current = null;
    setGenerating(false);
    setStage(null);
    setTokensOut(null);
    setJobMessage(null);
    setGenerateError(null);
    if (inferenceId === null) {
      setEn({ state: "none" });
      setVi({ state: "none" });
      return () => {
        cancelled = true;
      };
    }
    setEn({ state: "loading" });
    setVi({ state: "loading" });
    void getInsightForInference(inferenceId, "en").then(
      (row) => {
        if (!cancelled) setEn(toLoad(row));
      },
      (error: unknown) => {
        if (!cancelled) setEn(loadErrorOf(error));
      },
    );
    void getInsightForInference(inferenceId, "vi").then(
      (row) => {
        if (!cancelled) setVi(toLoad(row));
      },
      (error: unknown) => {
        if (!cancelled) setVi(loadErrorOf(error));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [inferenceId]);

  const applyCompleted = useCallback(
    (row: InsightResponse, language: "en" | "vi") => {
      const setter = language === "en" ? setEn : setVi;
      if (row.status === "completed") {
        setter(toLoad(row));
        return true;
      }
      if (row.status === "failed") {
        setter(toLoad(row));
        setGenerateError({ code: row.error_code, message: row.error_message ?? "Insight generation failed." });
        return true;
      }
      setStage(row.stage);
      setTokensOut(row.tokens_out);
      setJobMessage(jobMessageOf(row));
      return false;
    },
    [],
  );

  usePoll(
    async () => {
      const pollId = pollIdRef.current;
      if (pollId === null || !generating) {
        return "stop";
      }
      try {
        const row = await getInsight(pollId);
        const done = applyCompleted(row, pollLangRef.current);
        if (done) {
          pollIdRef.current = null;
          setGenerating(false);
          setStage(null);
          setJobMessage(null);
          return "stop";
        }
        return "continue";
      } catch (error: unknown) {
        if (error instanceof ApiError && error.status === 404) {
          return "continue";
        }
        setGenerateError({
          code: error instanceof ApiError ? error.code : null,
          message: error instanceof Error ? error.message : "Insight could not be generated.",
        });
        pollIdRef.current = null;
        setGenerating(false);
        setStage(null);
        setJobMessage(null);
        return "stop";
      }
    },
    { active: generating, intervalMs: 1000 },
  );

  const generate = useCallback(
    async (language: "en" | "vi") => {
      if (inferenceId === null || generating) {
        return;
      }
      pollLangRef.current = language;
      setGenerating(true);
      setGenerateError(null);
      setStage(null);
      setTokensOut(null);
      setJobMessage(null);
      try {
        const row = await createInsight(inferenceId, language);
        if (applyCompleted(row, language)) {
          pollIdRef.current = null;
          setGenerating(false);
          setStage(null);
          setJobMessage(null);
        } else {
          pollIdRef.current = row.insight_id;
          setStage(row.stage);
          setTokensOut(row.tokens_out);
          setJobMessage(jobMessageOf(row));
        }
      } catch (error: unknown) {
        setGenerateError({
          code: error instanceof ApiError ? error.code : null,
          message: error instanceof Error ? error.message : "Insight could not be generated.",
        });
        pollIdRef.current = null;
        setGenerating(false);
        setStage(null);
        setJobMessage(null);
      }
    },
    [inferenceId, generating, applyCompleted],
  );

  return { en, vi, generating, stage, tokensOut, jobMessage, generateError, generate };
}
