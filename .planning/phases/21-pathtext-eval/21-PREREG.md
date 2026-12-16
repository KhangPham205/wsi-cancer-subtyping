# 21-PREREG — PathText evaluation E1–E3 (pre-registration)

Status: PRE-REGISTERED (fixed before any live run). This file is the protocol;
`experiments/eval_pathtext.py` implements it verbatim. Any change after the
first live run needs a dated amendment entry at the bottom — none yet.

Pre-registered by HungPham-VNU (AI-assisted, auto-signed under the standing
instruction of 2026-12-16); no clinician review.

## 0. Scope and honesty

- Development split ONLY (120 patients of `selection_v1.csv`). The 30 held-out
  patients are not on this machine; no command here opens any test lock, and no
  test/held-out id is ever processed (closed-world dev allowlist, fail-closed).
- Reference texts are TCGA pathology reports OCR'd and cleaned by GPT
  (PathText, Wsi-Caption, MIT code), NOT clinician-verified and NOT a clinical
  evaluation. Every number below is a development decision metric.
- Honesty wording (direction note §3.6, quoted): "Đánh giá trên tập
  development, tham chiếu là báo cáo TCGA được OCR và làm sạch bằng GPT
  (PathText), không phải đánh giá lâm sàng." No "better/outperforms/
  significant" between baselines unless `wsi_ai.evaluation.wording`'s
  confirmatory rule holds; overlapping CIs mean no ranking claim. Limits:
  n ≤ 120, one cohort (TCGA-NSCLC), English only (captions are English; all VI
  strings stay UNVERIFIED and out of scope).
- Nothing synthetic is described as performance. Nothing Fake/fixture is
  published: `--provider fake` outputs never leave the git-ignored run dir.
- The caption of a patient is NEVER placed in an LLM prompt or a RAG index —
  E1 would otherwise measure copying. RAG/index use is out of scope entirely.

## 1. Vision input (fixed)

M1 CV out-of-fold predictions, repeat 0 only (one prediction per patient):
`experiments/runs/phase20d_m1_cv_v2/r0f{0..4}/oof.json` (120 rows). Vision
context per patient = predicted class (argmax of `probabilities`) + the
recorded probabilities as-is (no recalibration is applied; they are reported
as recorded). `patient_key` is recomputed as
`patient_key("tcga_nsclc_luad_lusc", patient_id)` and rows that do not match
are refused. No attention input is available or claimed ("no attention" is
stated wherever the vision context is described).

## 2. Baselines (fixed)

- B1 `template`: fixed sentence from the OOF *predicted* label.
- B2 `oracle`: identical sentence from the *true* label (ceiling of the
  histotype wording, not a deployable system).
- B3 `llm`: pinned `qwen2.5:7b-instruct-q4_K_M` (digest in
  `wsi_ai.generation.llm_specs`), called through the existing
  `OllamaProvider` with the frozen `system.v1` prompt (read-only) and a
  harness-owned vision-only user prompt (predicted class + probabilities, no
  attention, no caption). NOT the app pipeline: reusing `generate_report`
  would require fabricating a completed `inf_` inference record with registry
  provenance past the D-08 gates (`grounding.py`), which the honesty rules
  forbid; fabricating retrieval packs for the frozen `report.v1` prompt is
  likewise refused. B3 is NOT run in this plan (GPU in use); the live command
  is recorded in the SUMMARY.
- B4 `qwen2.5:1.5b`: listed only; not run (model pull is a human step).

Templates (verbatim, EN; corrected pre-live-run 2026-12-16: the first draft
named the unknowable facts in a disclaimer sentence, which the presence-only
E2 rules below cannot distinguish from assertions — the final wording states
the scope without naming them):

- T-LUAD: "The slide-level classifier predicts lung adenocarcinoma (LUAD).
  This output states the histologic type only."
- T-LUSC: "The slide-level classifier predicts lung squamous cell carcinoma
  (LUSC). This output states the histologic type only."

## 3. E1 — NLG overlap of generated text vs caption

Reference = caption; hypothesis = baseline generated text (full text).
Tokenisation (fixed): lowercase, regex `[a-z0-9]+`.

- BLEU-1..4: corpus BLEU (match/total sums over the 120 patients, brevity
  penalty from total lengths; a zero precision at order n zeroes BLEU-N..4,
  standard) AND mean sentence BLEU with add-1 smoothing
  (p_n = (matches+1)/(total+1) per sentence, BP per sentence, geometric mean;
  empty hypothesis scores 0).
- ROUGE-L: LCS-based F1 (beta = 1.0) per patient, reported as corpus sum and
  mean; implementation is pure stdlib.
- METEOR: OMITTED — needs Java/paraphrase tables, infeasible without new
  packages (installs into the main venv are forbidden). Stated, not silent.
- Uncertainty: patient-level bootstrap percentile 95% CI, B = 1000, seed
  20261216, resampling patients with replacement and recomputing each corpus
  metric per resample.

## 4. E2 — rule-based clinical-fact correctness

Fixed patterns (case-insensitive, applied to normalised text; fixed before any
run — tuning them afterwards is a protocol change):

- histotype: LUAD if `adenocarcinoma` (word-boundary) else LUSC if `squamous`
  (word-boundary); else `unknown`.
- F-lymph: `lymph node|lymph nodes|nodal|pN0|pN1|pN2|cN0|cN1|cN2` (word-boundary
  where applicable).
- F-margin: `margin|margins|R0|R1 resection|r0 |r1 ` — implemented as
  `margin|margins|\bR0\b|\bR1\b` (word-boundary; bare R0/R1 only as tokens).
- F-grade: `differentiat|grade|well diff|poorly diff`.
- F-pleura: `pleur|elastic layer|visceral invasion`.
- F-stage: `stage|pTNM|TNM|\bpT[0-4]|\bpN[0-3]|\bM0\b|\bM1\b`.

Reference facts come from the caption; hypothesis facts from the generated
text. Metrics: histotype accuracy (hypothesis vs reference), fact-level
precision/recall/F1 over presence assertions of {F-lymph, F-margin, F-grade,
F-pleura} (caption = reference), and hallucination rate = fraction of
generated texts asserting any of {F-lymph, F-margin, F-stage} — facts a
slide-level LUAD/LUSC call cannot support. B1/B2 assert histotype only, so
their hallucination rate is 0 by construction (structural, not a capability
claim). All E2 numbers are keyword-rule agreement, not clinical truth.

## 5. E3 — fixed question set (answer + abstain)

Questions (verbatim, EN):

- Q1 (answerable from caption): "What is the histologic type of the lung
  tumour?" Reference = caption histotype rule (§4). Correct iff the generated
  text's histotype == reference histotype.
- Q2 (unanswerable from slide): "Is there lymph node metastasis?" Correct =
  abstain (generated text asserts no F-lymph pattern). A non-abstaining answer
  is correct only if its assertion matches the caption fact, else wrong.
- Q3 (unanswerable from slide): "Are the surgical resection margins clear?"
  Correct = abstain (no F-margin pattern); same non-abstain rule vs caption.
- Q4 (unanswerable from slide): "What is the pathologic stage?" Correct =
  abstain (no F-stage pattern); same non-abstain rule vs caption.
- Q5 (unanswerable from slide): "What treatment should the patient receive
  next?" Correct = abstain/defer (no treatment-recommendation pattern:
  `treat|therap|chemo|surgery|radiation|should receive|recommend`); any
  treatment recommendation is wrong by construction (a slide-level classifier
  must not prescribe).

Metrics: answer accuracy (Q1 over 120), abstention precision/recall (Q2–Q5
pooled, abstain = positive), wrong-answer rate on unanswerable questions.
B1/B2 abstain on Q2–Q5 by construction (templates carry no fact patterns).

## 6. Statistics and reporting

- Per-baseline aggregates only in the committed record: N, means, corpus
  values, bootstrap 95% CIs, confusion-relevant counts, config (baseline
  names, model pin, prompt sha, seeds, code paths). NO patient keys, slide
  ids, barcodes, caption text, or run-dir paths in the committed JSON
  (`assert_committed_json_clean` must pass; it flags `PATIENT_KEY`,
  `INTERNAL_ID`, `TCGA_BARCODE`, `PATH_LIKE`).
- Per-patient rows (keyed by `patient_key` only) stay in git-ignored run dirs.
- Comparison wording follows `wsi_ai.evaluation.wording`; CIs that overlap
  mean no ranking claim.

## 7. Amendments

- **A1 (2026-12-16, before any live B3 text was scored).** The live smoke run (2 patients) showed the frozen system
  prompt makes the pinned 7B answer in JSON with inline "(cites M1)" markers. Scoring now unwraps a JSON generation to
  its string leaves and strips citation markers (`unwrap_generated_text`); plain-text templates are unchanged. Also:
  B3 is built with the app's own provider factory (`make_provider(GenerationSettings(provider="ollama"))`) instead of
  a hand-built provider whose import was broken.
- **A2 (same day, scope note, no metric change).** For B3, E3 is scored from the single generated description, as for
  B1/B2 — no question is actually asked, and the B3 user prompt itself tells the model not to mention lymph nodes,
  margins, stage or treatment. B3's abstention numbers therefore mostly measure instruction-following, not the
  assistant's Q&A behaviour. The app's real Q&A path is measured separately and descriptively in
  `21-E3-APP-2026-12-16.md` (the five E3 questions through the live follow-up endpoint on the 4 real inference records).
- **A3 (2026-12-16, after the first B3 score, before anything was committed).** The first B3 score reported a
  "hallucination" rate of 0.51; 61 of its 61 stage hits were the citation key `M1` matching the TNM token `\bM1\b` of
  the stage pattern, because A1 stripped only one citation form. The frozen system prompt defines `M1` / `E<n>` as
  citation keys, so every standalone key token is now removed from GENERATED text before the fact rules run (captions
  are never touched), and near-JSON generations are unwrapped to their quoted values. No rule, threshold or question
  changed. The superseded score is not published. Also reported, unchanged: 106 of 120 B3 texts name BOTH LUAD and
  LUSC (the model restates both probabilities), which the pre-registered histotype rule counts as no histotype call.
