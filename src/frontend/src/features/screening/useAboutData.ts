import { fetchAboutData } from "../../services/api";
import type { AboutData } from "../../services/api";
import { useKeyedResource } from "./useKeyedResource";

export interface AboutDataResource {
  data: AboutData | null;
  error: Error | null;
  loading: boolean;
}

/** The `about-data/1` acknowledgement and citation (D-57), fetched once per mount and rendered verbatim in every state. */
export function useAboutData(): AboutDataResource {
  return useKeyedResource<AboutData>("about-data", () => fetchAboutData());
}
