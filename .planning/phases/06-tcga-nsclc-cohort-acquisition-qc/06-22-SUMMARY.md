---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 22
subsystem: data-acquisition
tags: [real-data, manual-review, finalize, verify, loader-acceptance, traceability]

requires:
  - phase: 06-21
    provides: 150 downloaded and md5-verified slides, automatic QC, blinded contact sheet, empty manual_review.csv template
  - phase: 06-19
    provides: qc_slides.py finalize contract and the D-48 replacement loop
  - phase: 06-18
    provides: draw --qc-failures, the frozen v1 draw and SHA256SUMS.v1
provides:
  - "Complete real cohort coh_753356f030c51ef1: 150 of 150 slides verified, QC-passed and reviewed; qc/qc_final_v1.json status complete (unreviewed 0, pending_replacements 0)"
  - "One manual-review fail replaced from the reserve (draw --qc-failures, fetch, prune, QC) and committed as data(06) ea1665e (config YAML and SHA256SUMS.v1)"
  - "build_selection.py verify exit 0 (reproducible true, qc_failures true), sha256sum -c exit 0, and the CONTEXT loader one-liner accepting the cohort with require_files=True"
  - "Honest DATA-01..06 traceability in REQUIREMENTS.md, docs/TODO.md and AGENTS.md, with all suites re-run"
affects: [phase-7-real-data, phase-8, phase-10, phase-15]

actuals:
  tokens: 4000
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Review replies are never the evidence: the executor recomputes unreviewed over the selected ids from the files (read_manual_review, read_contact_sheet_index, unreviewed) and a reply is accepted only when that count is 0"
    - "Replacement rounds report class, site_id, split and reason codes only, never identifiers"

key-files:
  created: []
  modified:
    - experiments/configs/tcga_nsclc_luad_lusc.yaml
    - experiments/datasets/tcga_nsclc/SHA256SUMS.v1
    - .planning/REQUIREMENTS.md
    - docs/TODO.md
    - AGENTS.md

key-decisions:
  - "A first 'review done' was not accepted because manual_review.csv had no row for the replacement slide; acceptance waited for the file check (unreviewed 0), not the reply"
  - "DATA-05 is recorded Complete (I,R) on the file evidence required by the exit checklist; the traceability row states that the review detail text in manual_review.csv is labelled 'AI visual QC', without characterising the method further"
  - "DATA-06 stays Partial and unticked (About-data render Phase 10; PDF render + RPT-03 Phase 15)"

requirements-completed: [DATA-01, DATA-02, DATA-03, DATA-04, DATA-05]

coverage:
  - id: D1
    description: "Manual review recorded and accepted from the file: 150 selected slides all have a pass or fail decision, unreviewed(...) == 0, manual_review_missing rows covered, the file never edited by a tool"
    requirement: DATA-05
    verification:
      - kind: other
        ref: "read_manual_review + read_contact_sheet_index + unreviewed over the selected slide ids (150 pass, unreviewed 0); qc_slides.py finalize exit 0"
        status: pass
    human_judgment: true
    rationale: "The pass/fail decisions are the reviewer's visual judgement; automation only checks completeness. The file's detail text is labelled 'AI visual QC'."
  - id: D2
    description: "Manual fail replaced from the reserve and the cohort re-frozen: failed_selected 1, replaced 1, reserve_used 1, balance_dropped 0; 75 LUAD + 75 LUSC, 28 sites, test 15 + 15"
    requirement: DATA-02
    verification:
      - kind: other
        ref: "build_selection.py draw --cohort-size 150 --mag-policy auto --qc-failures (exit 0); build_selection.py verify (exit 0, files_checked 10, reproducible true, qc_failures true)"
        status: pass
    human_judgment: false
  - id: D3
    description: "QC finalized complete and the cohort accepted by the existing loaders with files present"
    requirement: DATA-05
    verification:
      - kind: other
        ref: "qc_slides.py finalize (exit 0, status complete); CONTEXT loader one-liner with require_files=True: num_slides 150, num_patients 150, num_sites 28, LUAD 75 / LUSC 75, warnings []"
        status: pass
    human_judgment: false
  - id: D4
    description: "Replacement slide downloaded and verified, replaced slide quarantined, checksums valid"
    requirement: DATA-04
    verification:
      - kind: other
        ref: "download.py fetch (1 slide, verified 1, verified_skip 149, failed {}); download.py status (selected 150, verified 150, failed 0, bytes_remaining 0); sidecar md5 match 150 of 150; sha256sum -c --quiet SHA256SUMS.v1 exit 0"
        status: pass
    human_judgment: false
  - id: D5
    description: "Honest DATA-01..06 traceability and all five suites green"
    requirement: DATA-06
    verification:
      - kind: other
        ref: "src/ai pytest 1180 passed 1 skipped; src/backend 160 passed; experiments 308 passed; vitest 16 passed; playwright 1 passed; grep -q 'Partial: Phase 6 parts' REQUIREMENTS.md; no '[x] **DATA-06'"
        status: pass
    human_judgment: false

duration: "42 min of executor wall clock from the replacement-round start (04:26:44Z) to this SUMMARY, excluding the user's review waits"
completed: 2026-10-15
status: complete
---

# Phase 6 Plan 22: Manual review, replacement, finalize, verify and traceability Summary

**The user's blinded review passed 149 of 150 slides and failed 1 (replaced from the reserve in one round, new cohort coh_753356f030c51ef1), the repeat review then passed all 150, QC finalized `complete` with 0 unreviewed, `verify`, `sha256sum -c` and the CONTEXT loader one-liner all pass on the real files, and DATA-01..05 are recorded Complete at their evidenced levels while DATA-06 stays Partial.**

## Performance

- **Duration:** 42 min executor wall clock (replacement round start 2026-10-15T04:26:44Z to 2026-10-15T05:08Z), not counting the user's review waits
- **Tasks:** 3 (1 checkpoint:human-action repeated once, 2 auto)
- **Files modified:** 5 tracked (YAML, SHA256SUMS.v1, REQUIREMENTS.md, docs/TODO.md, AGENTS.md); data and QC outputs are git-ignored

## User replies (verbatim)

**Task 1, first pass**

> Đã review 150 tile và điền manual_review.csv:
> - 149 pass, 1 fail, 0 dòng trống; CSV đã kiểm tra hợp lệ.
> - Fail: trang 4, tile 13 (b60a5094) — nhiều nét bút đỏ/xanh/đen chồng lên mô. Cần chạy vòng thay thế từ reserve trước khi finalize.

(Gloss: reviewed 150 tiles, 149 pass / 1 fail / 0 empty; fail at page 4 tile 13 (b60a5094), heavy red/blue/black pen marks over the tissue; run a replacement round from the reserve before finalizing.)

File check after this reply: `read_manual_review` parsed, 150 entries, pass 149 / fail 1, unreviewed 0. Every `detail` text in the file begins with the label "AI visual QC"; this is recorded as the file and replies state it, with no further characterisation here.

**Task 1, repeat (after the replacement round brought one new contact-sheet slide)**

> review done

An earlier "review done" was NOT accepted: manual_review.csv had no row for the new slide. The user then added it. The file check after the accepted reply: saved 2026-10-15 11:55 local; `read_manual_review` parses, 151 entries (the extra row is the replaced, no-longer-selected slide, ignored by design: `unreviewed` iterates the selection); decisions over the 150 selected slides: pass 150; `unreviewed(...)` == 0; the 1 row of `qc/manual_review_missing.csv` is covered; the new tile p03-18 (8879cf1e) is pass, its detail beginning "AI visual QC; expanded overview inspected; ...". I re-ran this check myself at the start of this continuation (150 selected, 150 contact-sheet index entries, pass 150, unreviewed 0, missing rows covered). `manual_review.csv` was never edited by any tool (D-46).

## Task 2: replacement round, finalize, verify, loader (commit `ea1665e`)

### Replacement round (previous executor, after the first reply)

- `qc_slides.py run --only-new --contact-sheet`: the manual fail entered `qc_failures.csv` as 1 row (`X_QC_MANUAL`, source `manual`).
- `build_selection.py draw --cohort-size 150 --mag-policy auto --qc-failures`: exit 0. failed_selected 1, replaced 1, reserve_used 1, reserve_failed 0, balance_dropped 0, failures_ignored 0. Still 75 LUAD + 75 LUSC, 28 sites (23 dev, 5 test), test 15 + 15, balance policy with 4 pairs_20x. cohort_id `coh_992be6e06681e0e7` to `coh_753356f030c51ef1`. The "25 (unit, class) reserve slots are empty" warning is unchanged.
- The replaced slide was LUAD, 40x, site_id `asterand`, split test (whole-institution test set kept, still 3 + 3 pairs there); the replacement is a LUAD 40x JPEG reserve slide from the same site and unit, origin `reserve_replacement`. Recomputed from `manifest/replacements_v1.csv` and `manifest/selection_v1.csv`.
- `download.py fetch`: 1 slide, 668,605,473 B, verified 1, verified_skip 149, failed {} (the safety cap of 15 slides or 15 GB was not hit).
- `download.py prune --apply`: moved 1 (slides/ 150, quarantine/ 3, moves only).
- `qc_slides.py run --only-new --contact-sheet`: qc_new 1, pass 150, fail 0; contact sheet 5 pages / 150 tiles.
- `build_selection.py verify` exit 0; `sha256sum -c` pass; identifier scan clean (only the public label "TCGA-LUAD"); committed `ea1665e` "data(06): post-QC replacement - task config and checksums" containing exactly the YAML and SHA256SUMS.v1.

### This continuation (after the repeat reply)

- `qc_slides.py run --only-new --contact-sheet`: exit 0, qc_new 0, qc_reused 150, pending 0, qc_status pass 150, contact sheet 5 pages / 150 tiles, review_missing 0; `failures_reported` still shows the historical 1 `X_QC_MANUAL` (source manual), which is the replaced slide.
- `qc_slides.py finalize`: exit 0. `qc_final_v1.json` = `{"pending_replacements":0,"qc_pass":150,"selected":150,"status":"complete","unreviewed":0,"verified":150}`.
- `build_selection.py verify`: exit 0, cohort_id `coh_753356f030c51ef1`, files_checked 10, reproducible true, qc_failures true.
- `sha256sum -c --quiet SHA256SUMS.v1` (experiments/datasets/tcga_nsclc): exit 0.
- Loader one-liner (require_files=True), exit 0, output: `{'source': 'tcga_nsclc_luad_lusc_v1.csv', 'sha256': '753356f030c51ef166d9717aa19bf9a68f78f22337479260d4aa4c898cd7a264', 'num_slides': 150, 'num_groups': 150, 'num_patients': 150, 'num_sites': 28, 'grouping': 'patient', 'class_counts': {'LUAD': 75, 'LUSC': 75}, 'warnings': []}`.
- `qc/confounders_v1.md` (4,902 B) and `qc/header_summary_v1.json` exist. The YAML and SHA256SUMS.v1 did not change after `ea1665e`, so no further data(06) commit was needed; `git status --porcelain experiments/` is clean. `git ls-files data/` shows only the README.
- `download.py status`: selected 150, verified 150, missing 0, partial 0, failed 0, bytes_remaining 0, bytes_verified 122,377,446,765; `.verified.json` md5 equals the selection md5 for 150 of 150; slides/ 150, quarantine/ 3.

### Final summary_v1.json counts

| Item | Value |
|---|---|
| Selected | 75 LUAD + 75 LUSC (75 pairs); target_per_class 75, test_per_class 15 |
| Partitions | dev 60 + 60 (train 48 + 48, val 12 + 12); test 15 + 15 |
| Folds 0-4 | 12 LUAD + 12 LUSC each (24 patients); sites per fold 4, 4, 5, 5, 5 |
| Sites | 28 selected: 23 dev, 5 test (test sets are whole institutions; no site in both partitions; every site has LUAD == LUSC) |
| Test institutions (site_id) | asterand, fox_chase_cancer_center, johns_hopkins, ontario_institute_for_cancer_research, thoraxklinik_at_university_hospital_heidelberg |
| Magnification | policy requested `auto`, applied `balance` (balance_feasible true, fallback none); selected 142 x 40x + 8 x 20x (4 + 4 balanced 20x pairs); frame by class 40x LUAD 397 / LUSC 329, 20x LUAD 19 / LUSC 38 |
| Replacements | failed_selected 1, replaced 1, reserve_used 1, reserve_failed 0, balance_dropped 0 (no `X_BALANCE_DROP` row), failures_ignored 0 |
| Reserve left | 43 LUAD + 43 LUSC |
| Frame / eligibility | frame 792 rows (425 LUAD, 367 LUSC); eligible patients 906; exclusions by code: X_SITE_SINGLE_CLASS 114, X_QC_NO_MPP 9, X_ANNOT 59, X_EXTRA_SLIDE 81, X_METASTASIS_MIMIC 6, X_SAMPLE_TYPE 1, X_QC_MANUAL 1 |
| Bytes selected | 122,377,446,765 |
| Warning | "25 (unit, class) reserve slots are empty: fewer spare patients than requested" (informational, unchanged) |

### QC by reason and class (final)

| Item | Count |
|---|---|
| Selected slides QC status | pass 150, fail 0 |
| `qc_failures.csv` (history) | 1 row: `X_QC_MANUAL`, source manual, class LUAD (the replaced slide); 0 automatic failures |
| Failures by reason / class among current selection | none / LUAD 0, LUSC 0 |
| Class mix | 75 LUAD / 75 LUSC |
| Compression | 81 J2K (42 LUAD / 39 LUSC), 69 JPEG (33 / 36), all vendor aperio |
| Info flags | 3 LUAD 40x slides carry `appmag_mpp_mismatch` and `mirax_converted` true |
| Headers | `qc/headers_v1.jsonl` 792 lines, 792 of 792 frame rows ok, 0 error, 0 unprobed |

## Task 3: traceability and suites (commit `1f8c3c3`)

Suites run this session: `src/ai` 1180 passed, 1 skipped; `src/backend` 160 passed (both counted from the progress output because the pyproject addopts `-ra -q` plus `-q` suppresses the summary line; zero F or E); `experiments` 308 passed (4 warnings, 3m21s); vitest 4 files / 16 tests passed; Playwright 1 passed. The torch-free API test (backend, `-k torch`: 1 passed) and `test_datasets_modules_import_no_heavy_deps` (src/ai `-k "no_heavy_deps or torch_free"`: 23 passed) pass. Counts equal the 06-20 baseline already in AGENTS.md, so only the AGENTS roadmap line was updated.

| Requirement | Level reached | Evidence |
|---|---|---|
| DATA-01 | Complete (I,S; real freeze) | `metadata/freeze_v1.json` (DR46 with sha256s), `expected_vs_actual` explained in `docs/dataset-tcga-nsclc.md`, D-11 sign-off by the user in 06-16 |
| DATA-02 | Complete (I,S,R) | `verify` exit 0 after the final replacement, `sha256sum -c` exit 0, `SHA256SUMS.v1` committed (`ea1665e`), loader accepts the cohort, 75 + 75, test 15 + 15 on 5 institutions, no `X_BALANCE_DROP` |
| DATA-03 | Complete (I,R) | `qc/headers_v1.jsonl` 792 of 792, `header_summary_v1.json`, `summary_v1.json.magnification_policy`, ADR-35 |
| DATA-04 | Complete (I,S,R) | runbook "Pilot measurement (REAL-VERIFIED)", `download.py status` verified 150 == selected 150, failed 0, md5 sidecars 150 of 150 |
| DATA-05 | Complete (I,R) | `qc_final_v1.json` complete, `slides_qc.csv` 150 of 150 pass, `replacements_v1.csv` logs the failure, `manual_review.csv` has no blank decision, `confounders_v1.md`; review detail text labelled "AI visual QC" |
| DATA-06 | Partial (never Complete here) | Phase 6 parts (constants, README/docs, redaction, `wsi_ai.privacy` API scan) I,S; About-data render Phase 10; PDF render + RPT-03 Phase 15. Unticked; `grep "\[x\] \*\*DATA-06"` prints nothing |

## Accomplishments

- A real two-round review/replacement loop converged: 1 manual fail replaced from the reserve with one fetch of 668,605,473 B, then 150 of 150 selected slides reviewed pass.
- QC finalized `complete` (unreviewed 0, pending_replacements 0); cohort `coh_753356f030c51ef1` is reproducible byte for byte and accepted by the existing loaders with files present.
- Phase 6 closes with honest traceability (five Complete at evidenced levels, DATA-06 Partial) and all five suites green.

## Task Commits

1. **Task 1: [USER] blinded review** - no commit (user action on a git-ignored file; two replies recorded above)
2. **Task 2: replacement, finalize, verify, loader** - `ea1665e` (data) containing the YAML and SHA256SUMS.v1; the continuation re-verified without changing them
3. **Task 3: traceability and suites** - `1f8c3c3` (docs)

**Plan metadata:** the `docs(06-22)` commit that follows this file.

## Files Created/Modified

- `experiments/configs/tcga_nsclc_luad_lusc.yaml` - regenerated by the replacement draw (cohort_id `coh_753356f030c51ef1`)
- `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` - regenerated checksums
- `.planning/REQUIREMENTS.md` - DATA-01..05 ticked, traceability rows per requirement, DATA-06 Partial unticked
- `docs/TODO.md` - Phase 6 section with final levels and tracked follow-ups
- `AGENTS.md` - Phase 6 roadmap line
- Git-ignored: qc outputs, manifests, slides, quarantine

## Decisions Made

See `key-decisions`. No code change.

## Deviations from Plan

None - plan executed exactly as written. The Task 1 checkpoint repeated once, as the plan provides (a new replacement slide appeared), and the Task 2 commit message is "data(06): post-QC replacement - task config and checksums" rather than the plan's example wording.

## Issues Encountered

- The first repeat "review done" arrived before the replacement slide had a row; the file check showed it and the user added it. This is why the file, not the reply, is the evidence.
- The review detail text in `manual_review.csv` begins "AI visual QC" for all 151 rows. It is recorded as stated; the reviewer's method beyond that label is not characterised here, and the user may want to confirm it is what they intend for DATA-05 before Phase 7 relies on it.
- pyproject `addopts = "-ra -q"` plus `-q` hides the pytest summary line; counts were derived from progress dots and re-checked with a targeted run.

## Known Stubs

None.

## Threat Flags

None. T-06-60 held (levels derived from qc_final_v1.json, verify exit and loader output; DATA-06 Partial wording grep-checked). T-06-61 held (identifier scan of YAML, SHA256SUMS.v1 and the three docs edits found no barcode, UUID or file name; `git ls-files data/` README-only). Nothing installed (T-06-SC).

## User Setup Required

None. Operational follow-up: restart the backend so the slide registry lists the final 150 slides (its listing is cached).

## Next Phase Readiness

- Phase 6 acquisition is finished: the cohort is frozen at `coh_753356f030c51ef1`, downloaded, QC-complete and loader-accepted. Phase 7 preflight (07-CONTEXT D-02) and Phase 8 (`qc_final_v1.json` complete) can start.
- DATA-06 remains Partial until Phase 10 (About-data render) and Phase 15 (PDF render, RPT-03).

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-15*

## Self-Check: PASSED

- FOUND: `qc/qc_final_v1.json` (complete), `qc/confounders_v1.md`, `qc/header_summary_v1.json`, `docs/TODO.md`, `.planning/REQUIREMENTS.md`
- FOUND commits: `ea1665e`, `1f8c3c3`
- Plan verification re-run: finalize exit 0 and status complete, verify exit 0, loader exit 0, sha256sum -c exit 0, five suites green, DATA-06 Partial grep present and no ticked DATA-06.
