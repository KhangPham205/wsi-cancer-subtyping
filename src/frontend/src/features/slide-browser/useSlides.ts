import { useEffect, useState } from "react";
import { ApiError, fetchSlides, SlideSummary } from "../../services/api";

export interface UseSlidesResult {
  slides: SlideSummary[];
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

export function useSlides(): UseSlidesResult {
  const [slides, setSlides] = useState<SlideSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchSlides()
      .then((s) => {
        if (!cancelled) setSlides(s);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof ApiError ? e.message : "Failed to load slides.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [nonce]);

  return { slides, loading, error, refresh: () => setNonce((n) => n + 1) };
}
