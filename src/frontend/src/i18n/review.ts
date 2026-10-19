export type ReviewStatus = "UNVERIFIED" | "REVIEWED";

export interface ViReview {
  status: ReviewStatus;
  reviewer: string | null;
  reviewed_at: string | null;
  en_sha256: string | null;
}

/**
 * Review state of the Vietnamese UI text (D-44). Hard-coded UNVERIFIED: draft medical wording must never read as
 * reviewed. Phase 15 UI-05 replaces this with a hash-bound record signed off by a medical translator.
 */
export const VI_REVIEW: ViReview = {
  status: "UNVERIFIED",
  reviewer: null,
  reviewed_at: null,
  en_sha256: null,
};
