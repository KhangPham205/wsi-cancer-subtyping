---
phase: 06-tcga-nsclc-cohort-acquisition-qc
verified: 2026-10-15T13:00:00Z
status: passed
score: 4/4 roadmap success criteria verified (automated); 1 human-confirmation item confirmed in 06-UAT.md (2026-10-15)
behavior_unverified: 0
overrides_applied: 0
human_verification:
  - test: "Confirm that qc/manual_review.csv is your own manual review decision (DATA-05 user action: review the QC contact sheet)"
    expected: "You state that you reviewed the contact sheets and that you adopt the 149 pass + 1 fail (replaced) + final 150 pass decisions as your decisions, knowing that every detail cell begins with the label 'AI visual QC' and that qc/ai_visual_review/ holds AI-generated expanded batch images (written 11:09, before the review file 11:55)."
    why_human: "Automation can only count decisions (150 of 150 present, 0 unreviewed). It cannot tell whether a person or an AI tool made them. The only human evidence is the chat reply recorded in 06-22-SUMMARY.md. If the review was AI-assisted and you accept it, record it as such; if you want a purely human review, redo it for the 150 tiles."
---

# Phase 6: TCGA-NSCLC cohort acquisition & QC - Verification Report

**Phase Goal:** A reproducible, documented, site-balanced TCGA-NSCLC LUAD-vs-LUSC cohort (default 150 patients) is on local disk, MD5-verified and quality-checked, with a label CSV and task config derived only from frozen GDC DR46 metadata, a site-disjoint test set and site-preserved folds.
**Verified:** 2026-10-15
**Status:** passed (all automated truths pass; the provenance item was confirmed by the user in 06-UAT.md on 2026-10-15: AI-assisted, user-confirmed)
**Re-verification:** No - initial verification

Privacy note: no TCGA barcode, GDC UUID or slide file name appears in this report. Everything under `data/` was only read, never changed.

## Goal Achievement

### Observable Truths (ROADMAP success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Rerunning the builder on the frozen metadata reproduces `selection_v1.csv` and the label CSV byte for byte (sha256 recorded); every exclusion has a reason code | VERIFIED | `build_selection.py verify` run by me: exit 0, `files_checked 10`, `reproducible true`, `qc_failures true`, cohort `coh_753356f030c51ef1`. The code re-renders in memory and byte-compares (build_selection.py ~l.358-370). `sha256sum -c --quiet SHA256SUMS.v1` run from its directory: exit 0 (it lists 17 files incl. label CSV, selection, frame, exclusions, YAML, frozen metadata). `manifest/selection_v1.sha256` present. `exclusions_v1.csv`: 271 rows, 0 without reason code (X_SITE_SINGLE_CLASS 114, X_EXTRA_SLIDE 81, X_ANNOT 59, X_QC_NO_MPP 9, X_METASTASIS_MIMIC 6, X_SAMPLE_TYPE 1, X_QC_MANUAL 1). |
| 2 | Every selected slide is on disk with a verified MD5, opens in OpenSlide, has MPP; QC failures were replaced from the reserve and logged | VERIFIED | I re-hashed all 150 files with MD5 independently: 150 ok, 0 bad, 0 missing. 150 `.verified.json` sidecars match the manifest md5 (0 mismatches). `download.py status`: selected 150, verified 150, failed 0, missing 0, partial 0. I opened all 150 with OpenSlide (150 ok) and every one has `openslide.mpp-x`. `slides_qc.csv`: 150 pass, md5_verified 150, open_ok 150, mpp present 150. `replacements_v1.csv` logs the one `X_QC_MANUAL` failure and its reserve replacement (origin `reserve_replacement` on exactly 1 selection row); `qc_final_v1.json` = complete, verified 150, qc_pass 150, unreviewed 0, pending_replacements 0. Manual-review provenance: see Human Verification. |
| 3 | Label CSV and task config load through `load_task_config` / `load_labeled_dataset`; test set and folds are institution-disjoint and class-balanced, as asserted by the builder | VERIFIED | My own run of the loaders with `data_dir=data/raw`, `require_files=True`: 150 slides, 150 groups/patients, 28 sites, LUAD 75 / LUSC 75, 0 warnings. Independent check of `selection_v1.csv`: one row per patient; 28 sites, 0 sites in more than one partition (test vs the five folds); test 15+15 (5 whole institutions); each of folds 0-4 is 12+12; label CSV equals selection on class, split, fold, site, md5 and file id for all rows. Balance asserted in the builder (`assert_selection_invariants`, exercised by `verify`). |
| 4 | Scanner x class and magnification x class tables exist; magnification policy recorded; TCGA acknowledgement present in docs | VERIFIED | `qc/confounders_v1.md` holds scanner_id, mag_class (20x 4+4, 40x 71+71), compression, scan-year and vendor tables for all/dev/test. `manifest/summary_v1.json` `magnification_policy` (requested `auto`, applied `balance`, `balance_feasible` true, per-class frame counts, headers sha256). Policy rationale in ADR-35 (`docs/DECISIONS.md` l.1019+, "Magnification policy"). Acknowledgement text in `README.md` l.55 and `docs/dataset-tcga-nsclc.md` l.476; single constants `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` in `wsi_ai/datasets/tcga_nsclc.py` (l.34, 39). |

**Score:** 4/4 truths verified by automated and independent evidence; 0 behavior-unverified.

Plan 06-22 must-haves also checked: loader one-liner (done above), traceability wording not rounded up (REQUIREMENTS.md DATA-06 is unticked and says Partial), prohibitions: DATA-06 not marked Complete (confirmed, `[ ] **DATA-06**`); manual_review.csv not edited by tools (see human item - file written at 11:55 by the user's side, before any tool step at 12:02).

### Required Artifacts

| Artifact | Status | Details |
|----------|--------|---------|
| `experiments/configs/tcga_nsclc_luad_lusc.yaml` (git-tracked) | VERIFIED | Generated, cohort id `coh_753356f030c51ef1`, loads and byte-reproduces under `verify` |
| `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` (git-tracked) | VERIFIED | `sha256sum -c` exit 0 |
| `experiments/datasets/tcga_nsclc/{build_selection,download,probe_headers,qc_slides}.py` | VERIFIED | Present, tracked, exercised by `verify`/`status`/`finalize`; 308 experiments tests pass |
| `src/ai/wsi_ai/datasets/{gdc,selection,download,slide_qc,replacement,...}.py` | VERIFIED | Present; `src/ai` suite exit 0 (run by me) |
| `data/raw/tcga_nsclc/{manifest,labels,qc,slides,metadata}` (git-ignored) | VERIFIED | Counts above; only `data/raw/README.txt` is tracked under `data/` |
| `qc/confounders_v1.md`, `qc/header_summary_v1.json`, `qc/qc_final_v1.json` | VERIFIED | Present with the expected content |
| `docs/dataset-tcga-nsclc.md`, ADR-35 | PARTIAL (WARNING) | Present and contain the required content, but the runbook is stale, see below |

### Key Link Verification

| From | To | Via | Status |
|------|----|-----|--------|
| task YAML `dataset_manifest` | label CSV | `load_task_config` then `load_labeled_dataset(require_files=True)` | WIRED (run by me) |
| selection_v1.csv | label CSV | field-for-field comparison | WIRED (0 mismatches) |
| selection_v1.csv | slides on disk | gdc_file_id/file_name path + md5 | WIRED (150/150 hash) |
| YAML and manifests | SHA256SUMS.v1 | `build_selection.py verify` + `sha256sum -c` | WIRED |
| `TCGA_ACKNOWLEDGEMENT` constant | README / runbook | doc-drift tests in `test_datasets_docs.py` | WIRED |

### Data-Flow Trace (Level 4)

Not applicable to a UI; the equivalent chain (frozen GDC metadata -> frame -> draw -> selection -> label CSV -> YAML) is proven by the in-memory re-render in `verify`, which reads only `metadata/*.json` and `qc/headers_v1.jsonl` / `qc_failures.csv` (their sha256 are recorded in `summary_v1.json` `parameters.input_sha256`). Labels come from GDC `project_id` cross-checked with ICD-O-3 morphology, as stated in the YAML `label_source`.

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Byte-for-byte reproducibility | `build_selection.py verify` | exit 0, reproducible true | PASS |
| Checksums | `sha256sum -c --quiet SHA256SUMS.v1` | exit 0 | PASS |
| Download state | `download.py status` | 150/150 verified, failed 0 | PASS |
| Independent MD5 | own script over 150 slides | 150 ok / 0 bad | PASS |
| OpenSlide + MPP | own script | 150/150 open, 150/150 MPP | PASS |
| Loaders | own script | 150 slides, 28 sites, 75/75 | PASS |
| src/ai suite | `pytest` | exit 0 (summary line suppressed by project addopts; orchestrator recorded 1180 passed, 1 skipped) | PASS |
| experiments suite | `pytest tests -q` | 308 passed | PASS |
| backend suite | `pytest -q` | 160 dots, all pass | PASS |

### Probe Execution

No `probe-*.sh` declared or present for this phase. SKIPPED.

### Requirements Coverage

All six IDs appear in plan frontmatter (06-01..06-22) and in REQUIREMENTS.md; no orphaned Phase 6 IDs.

| Requirement | Plans | Status | Evidence |
|-------------|-------|--------|----------|
| DATA-01 (I,S; real freeze) | 04, 06, 07, 08, 11, 13, 16, 22 | SATISFIED | Frozen DR46 metadata with sha256, `X_*` codes, label rule, `site_id` normalisation; verify passes |
| DATA-02 (I,S,R) | 10, 11, 13, 15, 18, 22 | SATISFIED | 75+75, seed 1337, reserve list, whole-institution test set, 5 folds, invariants; independently re-checked |
| DATA-03 (I,R) | 04, 09, 10, 14, 18, 22 | SATISFIED | `headers_v1.jsonl`, policy recorded (applied `balance`); 792 of 792 per summary |
| DATA-04 (I,S,R) | 02, 04, 17, 21, 22 | SATISFIED | 150/150 verified, my own full MD5 re-hash agrees; sidecars match |
| DATA-05 (I,R) | 03, 12, 15, 19, 21, 22 | SATISFIED on automated evidence; provenance of the manual review needs your confirmation | OpenSlide/MPP/QC 150/150, replacements logged, contact sheet, tables present |
| DATA-06 (I,S) | 01, 05, 07, 20, 22 | PARTIAL by design | Phase 6 parts present (constants, README/docs, redaction tests, `wsi_ai.privacy`); About-data render (Phase 10) and PDF + RPT-03 (Phase 15) correctly deferred. Honestly recorded as Partial and unticked. Not a gap for Phase 6. |

### Anti-Patterns Found

| File | Pattern | Severity | Impact |
|------|---------|----------|--------|
| Phase 6 source and CLI files | TBD/FIXME/XXX debt markers | none found | - |
| Committed pre-Phase-6 docs/tests (Phase 4/5 planning notes, `.planning/research/DATASET.md`, `src/ai/tests/test_labels_sites_folds.py`) | 9 occurrences of public TCGA barcodes or file ids that coincide with the selected cohort (found by token comparison; not copied here) | INFO | Not introduced by Phase 6 (files last changed 10-07 to 10-11), open-access GDC identifiers; worth a `gsd-secure-phase` look since the project rule is "no TCGA identifiers in committed files". Does not affect the goal. |

Code review `06-REVIEW.md` (0 critical, 10 warnings, 6 info) read in full. I agree none changes the committed cohort: WR-01 (invariant waived too broadly), WR-02/03 (privacy scanner completeness), WR-04 (download CLI prints UUIDs), WR-05, WR-06, WR-08 (registry logs file name on stat error), WR-09, WR-10 are latent hardening items. They should be scheduled as follow-up fixes (e.g. `/gsd-code-review-fix` before Phase 7 uses the privacy scanner), not as Phase 6 gaps.

### Warnings (non-blocking, WARNING class)

1. **Stale runbook (WR-07), confirmed by me.** `docs/dataset-tcga-nsclc.md` still shows "Full download pending", "Slide QC ... pending", "Final verification pending", cites cohort id `coh_992be6e06681e0e7` (the pre-replacement cohort) instead of the committed `coh_753356f030c51ef1`, and `experiments/README.md` says the slides "are not downloaded or quality-checked yet". `AGENTS.md`, `docs/TODO.md` and `REQUIREMENTS.md` carry the correct final state. This contradicts the "documented" half of the goal (a reader following the runbook could redraw and invalidate the cohort), although success criterion 4's required content is present. Recommend a small docs fix before closing the phase.
2. **06-22 declared a doc update that did not happen:** the runbook said "measured counts ... are written into this runbook by plan 06-22"; 06-22's `files_modified` does not include the runbook.

### Human Verification Required

#### 1. Manual QC review provenance (DATA-05)

**Test:** Look at the evidence and decide: every `detail` cell in `data/raw/tcga_nsclc/qc/manual_review.csv` (151 rows) starts with "AI visual QC", and `data/raw/tcga_nsclc/qc/ai_visual_review/` contains 28 AI-generated "expanded batch" images dated before the review file was saved. The roadmap/plan user action is "review the QC contact sheet" (D-44/D-46: decisions are the reviewer's).
**Expected:** You confirm that you reviewed the contact sheets (or the AI-expanded views of them) and adopt those pass/fail decisions as yours, or you redo the review. If you adopt them, record "AI-assisted, user-confirmed" in the DATA-05 traceability note so Phase 7+ does not read it as a purely manual review.
**Why human:** Whether a person made the decisions is not machine-checkable. The chat reply (149 pass, 1 fail with a concrete reason: pen marks) is the only human evidence and it is consistent with the file, but the label and the AI image directory show an AI instrument was used. The outcome is low-risk to the cohort (150/150 pass, automatic QC independently passes 150/150), so this is a provenance/honesty confirmation, not a data defect.

### Gaps Summary

No gaps. All four ROADMAP success criteria are met on the real cohort and were re-proven independently (builder `verify`, checksums, full MD5 re-hash of all 150 slides, OpenSlide + MPP on all 150, loaders with `require_files=True`, invariant re-computation, suites). DATA-06 is Partial by design and recorded honestly. The phase is held at `human_needed` only for the manual-review provenance confirmation; the stale runbook (WR-07) and the review warnings are recommended follow-ups.

Honesty level reached: I+S for the tooling, R for the cohort (downloaded, MD5-verified, QC'd). No model performance is claimed anywhere.

---

_Verified: 2026-10-15_
_Verifier: Claude (gsd-verifier)_
