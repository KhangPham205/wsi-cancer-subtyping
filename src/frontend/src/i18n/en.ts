/** EN message catalogue (source of truth). Task 3 of plan 10-07 completes it for the new Phase 10 components. */
export const en = {
  "tabs.processing": "Processing",
  "tabs.analysis": "AI Analysis",
  "tabs.screening": "Screening",
  "lang.label": "Language",
  "lang.review_notice":
    "Vietnamese text is a draft and has not been reviewed by a medical translator (UNVERIFIED).",
  "i18n.unverified": "UNVERIFIED",
  "i18n.unverified_title": "Vietnamese text not yet reviewed by a medical translator.",
  "heatmap.stats":
    "Effective patches {n_eff} of {n} · the top 10% of patches hold {mass} of attention",
} as const;

export type MessageKey = keyof typeof en;
