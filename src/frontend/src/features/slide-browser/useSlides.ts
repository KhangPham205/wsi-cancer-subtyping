import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchSlides, SlideSummary } from "../../services/api";

/** While a slide is being analysed, how often the list is read again so its state updates by itself. */
export const RUNNING_POLL_MS = 5000;

export interface UseSlidesResult {
  slides: SlideSummary[];
  loading: boolean;
  /** null: no error. Otherwise the server's message, or "" when there is none (server not reachable). */
  error: string | null;
  refresh: () => void;
}

export function useSlides(): UseSlidesResult {
  const [slides, setSlides] = useState<SlideSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Bumped after every finished request, so a poll is scheduled again even when the list did not change.
  const [finished, setFinished] = useState(0);
  const latest = useRef(0);

  const load = useCallback((quiet: boolean) => {
    const request = ++latest.current;
    const current = () => latest.current === request;
    if (!quiet) setLoading(true);
    fetchSlides()
      .then((s) => {
        if (!current()) return;
        setSlides(s);
        setError(null);
      })
      .catch((e: unknown) => {
        // A failed background check keeps the list as it is and tries again.
        if (current() && !quiet) setError(e instanceof ApiError ? e.message : "");
      })
      .finally(() => {
        if (!current()) return;
        setLoading(false);
        setFinished((n) => n + 1);
      });
  }, []);

  useEffect(() => {
    load(false);
    return () => {
      latest.current += 1; // ignore a request that ends after the page is left
    };
  }, [load]);

  const running = slides.some((s) => s.analysis_state === "running");
  useEffect(() => {
    if (!running || loading) return;
    const timer = setTimeout(() => load(true), RUNNING_POLL_MS);
    return () => clearTimeout(timer);
  }, [running, loading, finished, load]);

  const refresh = useCallback(() => load(false), [load]);
  return { slides, loading, error, refresh };
}
