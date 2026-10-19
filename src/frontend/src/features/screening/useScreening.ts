import { INFERENCE_ID_RE, fetchScreening } from "../../services/api";
import type { ScreeningResponse } from "../../services/api";
import type { Lang } from "../../i18n/format";
import { useKeyedResource } from "./useKeyedResource";

export interface ScreeningResource {
  screening: ScreeningResponse | null;
  error: Error | null;
  loading: boolean;
}

/**
 * The `screening/1` response of one inference in one language (D-21, D-34).
 *
 * It fetches only for a valid inference id (never for null, undefined or anything that is not `inf_<16 hex>`), refetches when the
 * language changes and, while the new language is in flight, returns no screening so the previous language is never shown under
 * the new one. A 409 `stale_inference` arrives here as an `ApiError`; `deriveScreeningState` maps it to the stale row.
 */
export function useScreening(inferenceId: string | null | undefined, lang: Lang): ScreeningResource {
  const valid = typeof inferenceId === "string" && INFERENCE_ID_RE.test(inferenceId);
  const key = valid ? `${inferenceId}|${lang}` : null;
  const { data, error, loading } = useKeyedResource<ScreeningResponse>(key, () =>
    fetchScreening(inferenceId as string, lang),
  );
  return { screening: data, error, loading };
}
