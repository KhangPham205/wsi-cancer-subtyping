import { useEffect, useState } from "react";
import { getAssistantStatus } from "../../services/assistantApi";
import type { AssistantStatus } from "./types";

/**
 * Assistant status snapshot with a 5 s poll while visible (Phase 15, D-10).
 *
 * Owned once by `AssistantSection` and passed to `AssistantStatusPanel`
 * through its `status` prop (D-05e), so the panel never polls on its own.
 */
export interface AssistantStatusState {
  status: AssistantStatus | null;
  error: Error | null;
}

const POLL_MS = 5000;

export function useAssistantStatus(lang: "en" | "vi"): AssistantStatusState {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const next = await getAssistantStatus(lang);
        if (!cancelled) {
          setStatus(next);
          setError(null);
        }
      } catch (unknown) {
        if (!cancelled) {
          setError(unknown instanceof Error ? unknown : new Error(String(unknown)));
        }
      }
    };
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, POLL_MS);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void load();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [lang]);

  return { status, error };
}
