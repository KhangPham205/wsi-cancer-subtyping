/**
 * The cancelled-flag fetch effect shared by the Screening data hooks (D-34).
 *
 * `key` identifies what is being fetched (inference id, language, model id). A null key means "nothing valid to fetch":
 * no request is made. The returned state always belongs to the current key: while a different key is settling, or when the
 * key changed, the previous response is never returned (it reports `loading`), so a screening of another inference or
 * language can never be shown. A response that arrives after the key changed or the component unmounted is dropped.
 * Nothing polls: the hooks react to the lifted AnalysisPanel selection instead of running a second loop (D-34).
 */

import { useEffect, useRef, useState } from "react";

export interface ResourceState<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
}

interface Settled<T> {
  key: string;
  data: T | null;
  error: Error | null;
}

function toError(error: unknown): Error {
  return error instanceof Error ? error : new Error(String(error));
}

export function useKeyedResource<T>(key: string | null, load: () => Promise<T>): ResourceState<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const loadRef = useRef(load);
  loadRef.current = load;
  const settledRef = useRef(settled);
  settledRef.current = settled;

  useEffect(() => {
    if (key === null) {
      return undefined;
    }
    // Already loaded for this key (for example the heatmap cells after switching the heatmap off and on): reuse it.
    const current = settledRef.current;
    if (current && current.key === key && current.error === null) {
      return undefined;
    }
    let cancelled = false;
    loadRef.current().then(
      (data) => {
        if (!cancelled) {
          setSettled({ key, data, error: null });
        }
      },
      (error: unknown) => {
        if (!cancelled) {
          setSettled({ key, data: null, error: toError(error) });
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key]);

  if (key === null) {
    return { data: null, error: null, loading: false };
  }
  if (!settled || settled.key !== key) {
    return { data: null, error: null, loading: true };
  }
  return { data: settled.data, error: settled.error, loading: false };
}
