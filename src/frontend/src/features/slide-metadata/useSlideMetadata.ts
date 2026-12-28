import { useEffect, useState } from "react";
import { ApiError, fetchSlideMetadata, SlideMetadata } from "../../services/api";

export interface UseSlideMetadataResult {
  metadata: SlideMetadata | null;
  loading: boolean;
  error: string | null;
  /** The server has no slide with this id (404), as opposed to a failed or refused request. */
  notFound: boolean;
}

export function useSlideMetadata(slideId: string | null): UseSlideMetadataResult {
  const [metadata, setMetadata] = useState<SlideMetadata | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    setNotFound(false);
    if (!slideId) {
      setMetadata(null);
      setError(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setMetadata(null);
    fetchSlideMetadata(slideId)
      .then((m) => {
        if (!cancelled) setMetadata(m);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof ApiError ? e.message : "Failed to load slide metadata.");
        setNotFound(e instanceof ApiError && e.status === 404 && e.code === "slide_not_found");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [slideId]);

  return { metadata, loading, error, notFound };
}
