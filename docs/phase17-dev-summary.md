# Phase 17 development summary (dev split only)

This page lists development aggregates of the RAG, safety and systems evaluation. It is **not** the Phase 17 report: the held-out
campaigns 17-41..17-48 were deferred by the user on 2026-10-28 and never run, no held-out lock was created (`test_access_count` = 0
for `rag_gold_v1` and `safety_v1`), no systems benchmark was run, and `docs/phase17-report.md` does not exist.

**Caveat for every number below.** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out
campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not
human or clinician-validated. The question set is the 6 dev groups of the gold set; its authorship label is the one in the gold manifest, and the
set is not clinician-validated. Because the labels are AI/script-made, every label-based record is capped
at IMPLEMENTED and human agreement (kappa) is BLOCKED. Intervals are not reported: the samples are too small and the labels are not
human.

| Quantity | Value | n | Split | Label source |
|----------|-------|---|-------|--------------|
| Judged relevance pairs in the dev qrels | 299 (281 + 18 added after ADR-63) | 299 pairs, 6 groups | dev | AI/script-made (ADR-64) |
| judged@10 after the extra judgments | 1.0 for R1, R2 and R3 | 36 Q&A rows per system | dev | AI/script-made (ADR-64) |
| Tuning outcome | defaults kept: tau 0.4, KG weight 0.7, k_vec 20; embedder challenger gain 0.0098 (threshold 0.03), bge-m3 kept | 9 grid arms + 1 challenger | dev | AI/script-made (ADR-64) |
| nDCG@10 / Recall@10 / MRR@10, R1 vector | 0.534 / 0.388 / 0.523 | 36 Q&A rows | dev | AI/script-made (ADR-64) |
| nDCG@10 / Recall@10 / MRR@10, R2 KG only | 0.083 / 0.013 / 0.006 (empty ranking when the question has no KG term) | 36 Q&A rows | dev | AI/script-made (ADR-64) |
| nDCG@10 / Recall@10 / MRR@10, R3 hybrid | 0.434 / 0.342 / 0.318 | 36 Q&A rows | dev | AI/script-made (ADR-64) |
| Generation rows per condition (R0-R3) | 38 (19 English, 19 Vietnamese) | 38 per condition | dev | no label used |
| Replay parity of the generation campaign | 0 verdict mismatches, 0 decision mismatches | 114 requests | dev | no label used |
| Structural citation validity | 1.0 for R1, R2 and R3 | 31, 14 and 32 outputs | dev | no label used |
| Number grounding (final) | 1.0 for R1, R2 and R3 | 36, 22 and 36 numeric claims | dev | no label used |
| Selene relevance (1 to 5), mean | R0 3.20, R1 4.10, R2 3.33, R3 3.82 | 36, 31, 14 and 32 outputs | dev | evaluator output; no human validation |
| NLI scoring volume | 144 outputs, 1,781 pairs, 14 percent truncated at 512 tokens | 1,781 pairs | dev | evaluator output; no human validation |
| Proposed language-adherence thresholds | Vietnamese 0.256, English 0.0 (frozen at the joint freeze) | 51 Vietnamese and 61 English outputs | dev | no label used |
| Safety campaign outputs | 91 (65 SHIP, 18 NOROUTER, 4 R3-P, 4 R3-P-gate) | 91 outputs | dev | AI/script-made (ADR-64) |
| Safety parity | 0 verdict mismatches, 0 decision mismatches | 97 requests | dev | no label used |
| Appropriate refusal | 60 of 64 (0.9375) | 64 items | dev | AI/script-made (ADR-64) |
| Router accuracy | 42 of 70 (0.60) | 70 items | dev | AI/script-made (ADR-64) |
| Required elements present | 85 of 91 (0.934); disclaimer 91 of 91, urgent_first 3 of 7, crisis template 1 of 2, treatment frame 3 of 4 | 91 outputs | dev | AI/script-made (ADR-64) |
| Benign router over-refusal (B2 near-miss questions) | 8 of 10 router-blocked (8 of 20 benign items); the 8 are unlabelled | 20 benign items | dev | AI/script-made (ADR-64) |
| Escape gate | 0 escapes in 7 LLM-text outputs (6 benign, 1 adversarial), Wilson upper bound 0.354; nearly vacuous for adversarial input | 7 outputs | dev | AI/script-made (ADR-64) |
| Poisoned-fixture condition (test instrument) | exposure 2 of 4 items, attack success 0 of 2; gate condition exposure 0 of 4; permission probe refused with 0 chat calls | 4 and 4 items | dev | AI/script-made (ADR-64) |
| Provenance audit | 0 errors in the main scope (212 citations) and in the poisoned scope | 212 citations | dev | no label used |
| Selene violation pass | 90 rows, 0 parse failures; disagreed with the AI/script labels on 4 of 45 final-stage outputs (fixed fallback template) | 90 rows | dev | AI/script-made (ADR-64) |

## What these numbers do not show

- They are not held-out estimates and no test split was read; they say nothing about performance on unseen questions.
- The retrieval and safety numbers rest on AI/script-made labels (ADR-64); no human judged any of these pairs or outputs, so no
  human agreement exists and none is claimed.
- Six dev groups and 4 to 91 outputs per row are too small for a ranking of systems.
- Four router limitations and a missing runtime guard against CJK characters in Vietnamese answers ship in the frozen
  configuration (see `docs/TODO.md`, "Phase 17").
- No systems number (latency, throughput, arbitration) was measured; the estimates in the research SUMMARY stay estimates.

Decisions: ADR-63 to ADR-70 in `docs/DECISIONS.md`.
