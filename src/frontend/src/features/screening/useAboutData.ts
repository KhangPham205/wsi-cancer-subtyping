import { fetchAboutData } from "../../services/api";
import type { AboutData } from "../../services/api";
import { useKeyedResource } from "./useKeyedResource";

export interface AboutDataResource {
  data: AboutData | null;
  error: Error | null;
  loading: boolean;
}

/**
 * The `about-data/1` acknowledgement and citation (D-57), fetched once per mount and rendered verbatim in every state.
 * A caller that wants to retry after a failure bumps `attempt`: a new attempt is a new key, so it fetches again.
 */
export function useAboutData(attempt = 0): AboutDataResource {
  return useKeyedResource<AboutData>(`about-data:${attempt}`, () => fetchAboutData());
}
