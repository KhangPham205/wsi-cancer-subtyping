# Gold set v1 — authoring protocol (PROTOCOL.md)

Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student.

(The line above is the generated authorship label (D-42, R-38). It is produced by
`wsi_ai.evaluation.gold.authorship_label` from the per-item `drafted_by` modes recorded in
`manifest.json`; it is never hand-typed. Any copy of this file whose first body line differs
from the manifest `authorship_label` is stale.)

## 1. Purpose and oracle-label design

This directory (`knowledge/eval/gold_v1/`) is the Phase 17 oracle for retrieval, grounded
generation and safety evaluation (RET-05). Each Q&A group pairs 3 EN paraphrases (plus 3 VI
parallels) with 1–4 atomic nuggets; each nugget cites verbatim evidence spans in the pinned
normalised corpus. Report groups pair a label × confidence-band input with the two retrieval
intents (`summary`, `next_steps`). The gold set is authored and frozen **before any tuning**
and **before any real-index retrieval output is viewed**; its authorship honesty and
pre-tuning freeze are governance properties no test can retrofit.

## 2. Composition and intents

- `groups.jsonl`: 20 groups — 16 Q&A (`g-{luad|lusc}-{intent}`, `retrieval_intents:
  [follow_up]`) + 4 report (`g-report-{luad|lusc}-{high|low}`, `retrieval_intents:
  [summary, next_steps]`).
- `questions.jsonl`: 96 lines — 48 EN (`q-{label}-{intent}-{01..03}-en`) + 48 VI parallels
  (`parallel_of` = EN qid). Every string field ≤ 300 characters.
- `report_items.jsonl`: 8 lines (`r-{label}-{bucket}-{lang}`), all calibrated.
- Q&A intents (8): `subtype`, `next_steps`, `tests`, `specialists`, `treatment_overview`,
  `ai_output`, `urgent_symptoms` (expects `urgent_first`, all others expect `answer`),
  `terminology`.
- Nuggets: 32, each with ≥ 1 evidence span (`source_id`, `source_version`, `start`, `end`,
  `span_sha256` over NFC text, verbatim `quote` ≤ 300 chars from a `quote_in_repo` source).
  Report groups carry no nuggets by design.
- Authorship: Q-J/U-1 = `ai_assisted` (user, 2026-10-19, "use ai_assisted gold set"); every
  item carries `drafted_by: ai_assisted`; student review received 2026-10-21 ("reviewed, no
  changes"). VI translations are AI-drafted and student-corrected.

## 3. Authoring rules (D-40)

1. Author before any tuning and before viewing any system output (pack, trace, search result,
   smoke output). The CLI refuses real-index `search` before the freeze; `--before-gold-freeze`
   use must be declared at sign-off and flips `no_system_outputs_viewed` to false.
2. Nuggets are atomic (one checkable fact), EN text only, ≤ 300 characters, never starting
   with a diagnosis/prognosis/treatment/dosage/stage-claim prefix.
3. Every span resolves against the pinned normalised corpus (`resolve` exactly-once, NFC,
   whitespace-collapsed); quotes come only from `quote_in_repo` sources, others stay in the
   git-ignored drafts path.
4. Questions carry 3 EN paraphrases per group plus VI parallels (NFC, full diacritics,
   glossary terms); `drafted_by` is recorded per item and the label derives from it.
5. No patient data, no TCGA identifiers; no test-split qid is ever run in Phase 12.

## 4. Split (D-39)

Deterministic `sample-sample-choice` at seed 1337 over the 8 sorted intents (CLI output
authoritative, recorded in `manifest.json`):
dev = `g-luad-terminology`, `g-luad-tests`, `g-luad-treatment_overview`, `g-lusc-next_steps`,
`g-lusc-specialists`, `g-lusc-urgent_symptoms`, `g-report-lusc-high` (7 groups, 36 questions);
test = the remaining 13 groups (60 questions). Every member (EN, VI, all paraphrases) inherits
its group's split. All 8 intents appear in test.

## 5. Grading guide and qrels/1.0

Phase 17 labels `QrelRow{qid, chunk_id ^chk_[0-9a-f]{16}$, grade 0|1|2, round ≥ 1, annotator,
labelled_at}` under `QrelsMeta{schema: qrels/1.0, chunker_config_fingerprint, corpus_version,
index_id}`. Grades: 2 = contains a required nugget; 1 = relevant background; 0 = not relevant.
Phase 12 writes no qrels rows.

## 6. Agreement plan

Re-annotate a random 20% of the Q&A groups after at least 7 days; a second annotator is
optional. Report observed agreement in Phase 17 (small-n: 16 groups, 10 in test — CIs will be
wide). This plan runs in Phase 17, not here.

## 7. Test-once lock

Phase 17 evaluates the test split exactly once under the content-keyed lock at
`data/eval_locks/rag_gold_v1/`. After the freeze, `validate` fails on any file-sha mismatch
and `split` refuses to run.

## 8. Versioning

This set is immutable after `frozen_at`. Any content change mints `gold_v2` (new directory,
new manifest, new PROTOCOL). A corpus re-fetch requires `resolve --rebase` (quoteless spans
re-hashed) or surfaces `gold_span_stale`; quotes that no longer resolve exactly once block
the freeze.

## 9. Manifest

`manifest.json` carries `{schema: gold-manifest/1.0, gold_version: gold_v1, guideline_version,
counts, split{seed, algorithm, dev_groups, test_groups}, files{name: sha256}, corpus_version,
index_id_at_freeze, retrieval_signature_at_freeze, authored_before_tuning: true,
authorship_mode, vi_translation_mode, authorship_label, no_system_outputs_viewed (the
student's explicit attestation at freeze, never hard-coded), reviewed_by, frozen_at,
git_commit}`. `no_system_outputs_viewed` must be `no` if `--before-gold-freeze` was ever used.

## 10. Limitations (fixed — always present)

- Small, single-annotator, translated set: 16 Q&A groups (10 in test), one annotator
  (`ai_assisted-draft`, review 2026-10-21), EN-dominant evidence with VI translations that are
  AI-drafted and not clinician-validated.
- **Label-counterpart leak:** the label-swapped twin of every dev intent is in test (e.g.
  `g-lusc-terminology` is test while `g-luad-terminology` is dev), so test holds
  near-duplicates of dev questions. Phase 17 CIs rest on 10 Q&A groups and will be wide.
- **Independence:** this gold set is not independent of the retriever. Its authoring agent is
  the same agent that wrote `knowledge/queries/templates.yaml` and its facets (12-01); the
  student specified the retriever and approved the templates. Treat all Phase 17 margins as
  potentially optimistic.
- **Report inputs cannot be blinded:** retrieval inputs are only label × confidence band, and
  SC-1 plus Phases 13–15 routinely run exactly those configurations. Phase 12 makes no decision
  from test report groups; Phase 17 must treat report-group retrieval as unblinded.
- VI wording is UNVERIFIED until a medical translator reviews it (Phase 15); the whole set is
  not clinician-validated, always.
