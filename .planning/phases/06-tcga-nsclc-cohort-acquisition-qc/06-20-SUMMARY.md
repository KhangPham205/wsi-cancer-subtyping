---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 20
subsystem: docs
tags: [docs, adr, acknowledgement, runbook, data-06, privacy]

requires:
  - phase: 06-tcga-nsclc-cohort-acquisition-qc
    provides: "06-01/06-07 acknowledgement constants and attribution_text, 06-05 scanner-gap table, 06-16 real DR46 freeze and sign-off, 06-18 real v1 draw, 06-13/14/17/19 cohort CLIs"
provides:
  - "README 'Acknowledgements & data' and runbook 'Acknowledgement and citation' with the exact TCGA_ACKNOWLEDGEMENT, GDC_CITATION and attribution texts"
  - "src/ai/tests/test_datasets_docs.py: single-source acknowledgement tests and the identifier-free docs scan (barcode, GDC UUID, slide file-name token)"
  - "docs/dataset-tcga-nsclc.md as the complete runbook (honesty level, cohort and label rule, 21 reason codes, 14-step command flow, applied magnification policy, throughput with honesty level, CI widths, operations notes, 06-16 reconciliation kept)"
  - "ADR-35 in docs/DECISIONS.md (TCGA-NSCLC cohort)"
  - "docs/ARCHITECTURE.md on-disk tree, docs/TODO.md Phase 6 section, AGENTS.md conventions and the four cohort CLIs, runbook links from experiments/README.md, docs/DEV_GUIDE.md and data/raw/README.txt"
affects: [06-21, 06-22, phase-07, phase-10, phase-15, phase-18]

actuals:
  tokens: 14850
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Docs pinned to code constants by test: the README and the runbook must contain the exact strings imported from wsi_ai.datasets.tcga_nsclc"
    - "Identifier-free docs enforced by a scan test with a self-test that proves the scan is not blind"
    - "ADR heading extracted by its exact title so the ADR section is scanned and its numbering is asserted"

key-files:
  created:
    - src/ai/tests/test_datasets_docs.py
  modified:
    - README.md
    - docs/dataset-tcga-nsclc.md
    - experiments/README.md
    - docs/DEV_GUIDE.md
    - data/raw/README.txt
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md
    - docs/TODO.md
    - AGENTS.md

key-decisions:
  - "ADR number taken: ADR-35 (highest existing was ADR-34; ADR-25 stays reserved for Phase 14)"
  - "Runbook ETA uses the real selection size: 122.24 GB at the Phase 4 single-stream rates gives roughly 24 to 66 h (the planning 127 GB gave 25 to 69 h); the 2 to 4 stream scaling (A1) is documented as not yet measured"
  - "Docs state DATA-06 as Partial and the cohort as data only: no classification performance exists yet"
  - "D-57 .svs check implemented as slide file-name tokens with the CMU-1.svs / case1.svs allowlist, as the plan recorded"

patterns-established:
  - "Pattern: doc claims about the real data cite committed summaries (06-16, 06-18) and the committed YAML, never re-derived numbers"

requirements-completed: [DATA-06]

coverage:
  - id: D1
    description: "README 'Acknowledgements & data' and the runbook acknowledgement section contain the exact TCGA_ACKNOWLEDGEMENT, GDC_CITATION and the attribution for the frozen release and dbGaP id"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_acknowledgement_and_citation_in_readme_and_dataset_doc"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_readme_has_the_acknowledgements_section_and_links_the_runbook"
        status: pass
    human_judgment: false
  - id: D2
    description: "The generated task YAML (committed file and a synthetic render) carries acknowledgement and gdc_citation equal to the constants and the matching attribution"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_yaml_ack_equals_constant[committed_yaml]"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_yaml_ack_equals_constant[synthetic_render]"
        status: pass
    human_judgment: false
  - id: D3
    description: "README, runbook, experiments/README.md, data/raw/README.txt and the Phase 6 ADR contain no TCGA barcode, GDC UUID or slide file-name token (allowlist CMU-1.svs, case1.svs)"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_docs_have_no_barcodes_uuids_filenames"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_docs_scan_is_not_blind"
        status: pass
    human_judgment: false
  - id: D4
    description: "ADR-35 exists with the exit-checklist title, is one above the previous highest ADR, is not ADR-25, and records the required decisions"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_phase6_adr_is_numbered_one_above_the_previous_and_never_adr_25"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py#test_phase6_adr_records_the_required_decisions"
        status: pass
    human_judgment: false
  - id: D5
    description: "The runbook covers every D-52 section with exact commands and flags and honest levels, and the architecture, TODO, AGENTS and experiments docs link and track the Phase 6 items"
    verification:
      - kind: other
        ref: "grep counts in docs/dataset-tcga-nsclc.md for build_selection.py freeze, probe_headers.py run, download.py fetch, qc_slides.py finalize, WSI_DATA_DIR, add-failure, restart the backend (all >= 1); links grep in experiments/README.md and docs/DEV_GUIDE.md"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_repo_hygiene.py (29 passed; data/raw/README.txt stays the only tracked file under data/)"
        status: pass
    human_judgment: true
    rationale: "Whether the runbook is complete and clear enough for a person to operate the cohort without help is a reader judgment; the tests only prove required strings and identifier freedom"

duration: 14min
completed: 2026-10-14
status: complete
---

# Phase 6 Plan 20: Acknowledgement, runbook, ADR-35 and documentation Summary

**The TCGA acknowledgement now lives once in code and is pinned into the README and the complete runbook by tests that also keep every Phase 6 doc free of barcodes, GDC UUIDs and slide file names; the runbook documents the whole 14-step cohort flow with the applied `balance` policy and an honest throughput estimate, and ADR-35 records the Phase 6 decisions.**

## Performance

- **Duration:** 14 min
- **Started:** 2026-10-14T18:35:08Z
- **Completed:** 2026-10-14T18:49:33Z (documentation and tests; the three full suites took about 6 of those minutes)
- **Tasks:** 3 (1 tracer, 2 auto)
- **Files modified:** 10 (1 created, 9 modified)

## Accomplishments

- **One acknowledgement, everywhere.** README "Acknowledgements & data" and the runbook "Acknowledgement and citation" carry the exact `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` and `attribution_text("46.0", "phs000178")` texts, the GDC user obligations and links; the YAML test proves the generated config carries the same constants (committed file and a synthetic render, both in the test ids).
- **Identifier-free docs enforced.** `test_docs_have_no_barcodes_uuids_filenames` scans README, runbook, `experiments/README.md`, `data/raw/README.txt` and the ADR section; a companion self-test proves the scan flags a barcode, a UUID and a slide file name and passes the two documented non-TCGA examples. AGENTS, ARCHITECTURE, TODO, DEV_GUIDE and DECISIONS were also scanned ad hoc: clean.
- **Complete runbook.** Honesty level and step status table, cohort definition and label rule with the real v1 draw facts (06-18), all 21 reason codes, the 14-step command flow (freeze, frame, probe run/finalize, draw `--dry-run`, verify, fetch, status, qc run, add-failure, draw `--qc-failures`, prune, finalize, verify) with flags taken from each CLI's `--help`, exit-code table, magnification policy rule and applied outcome (`auto` resolved to `balance`, 4 pairs at 20x), the 0.53 to 0.55 MPP gap, throughput (0.512 / 1.402 MB/s REAL-VERIFIED single-stream, about 24 to 66 h for 122.24 GB, assumption A1 not yet measured), disk, test-set CI widths from DATASET section 7.2, operations notes (restart the backend after downloads and after prune, `WSI_DATA_DIR` unset or absolute, quarantine restore by rename, Phase 7 `add-failure`, `file_size_bytes` quasi-identifier, prune dry-run first because of the two Phase 4 spike slides). The 06-16 reconciliation sections are kept unchanged.
- **ADR-35.** Labels from GDC metadata, institution sites, hash-rank within-site draw (seed 1337), site-disjoint test with the repeat-0 fold column, magnification rule and applied policy, own resumable downloader, release drift none (DR46), D-11 reconciliation summary, D-13a path safety, RESEARCH C1 to C9 as implemented, MPP gap, the 06-05 two-scanner table, CLI additions and the ASCII YAML header, consequences and the D-58 handoffs (Phase 7 pilot rows by role label `pilot_01` to `pilot_10`, add-failure path, `PATCH_DEFINITION` equality).
- **Tracking and conventions.** ARCHITECTURE on-disk tree for `data/raw/tcga_nsclc/{metadata,manifest,labels,qc,slides,quarantine,_logs}` (no `data/staging`); TODO Phase 6 section (registry live refresh, `file_size_bytes`, Phase 18 `spikelib` pointer, A1 measurement, prune dry-run); AGENTS convention "TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`", the four cohort CLIs and refreshed suite counts.

## Task Commits

1. **Task 1 (tracer): One acknowledgement, everywhere** - `5b19abd` (docs)
2. **Task 2: Complete the runbook and link it** - `7e135a8` (docs)
3. **Task 3: ADR-35, architecture, TODO, AGENTS** - `ad6b46d` (docs)

**Plan metadata:** the `docs(06-20)` commits that follow this file.

## Files Created/Modified

- `src/ai/tests/test_datasets_docs.py` - 9 tests: exact-constant docs test (README, runbook), README section/link test, YAML test (committed and synthetic), identifier scan and its self-test, ADR numbering and content tests
- `README.md` - "Acknowledgements & data" section and a runbook link
- `docs/dataset-tcga-nsclc.md` - complete runbook; the 06-16 sections kept; acknowledgement section
- `experiments/README.md`, `docs/DEV_GUIDE.md`, `data/raw/README.txt` - point to the runbook (data/raw/README.txt gets the two-line note)
- `docs/DECISIONS.md` - ADR-35
- `docs/ARCHITECTURE.md`, `docs/TODO.md`, `AGENTS.md` - on-disk tree, tracked items, conventions and CLIs

## Decisions Made

- **ADR number: ADR-35** (ADR-34 was the highest; ADR-25 untouched, `grep -c "^## ADR-25"` prints 0).
- The runbook ETA uses the real selected size (122,241,299,697 bytes) rather than the planning 127 GB and says so; the 2 to 4 stream scaling is labelled an extrapolation until the 06-21 pilot.
- DATA-06 is described as Partial everywhere and no performance claim exists in any doc ("no classification performance exists yet").
- `requirements-completed: [DATA-06]` follows the plan frontmatter (as 06-01, 06-05 and 06-07 did), but DATA-06 is **not** marked complete: `requirements.ready-ids` returned 0 of 1 ready (06-22 also declares it) and the exit checklist keeps it Partial until Phases 10 and 15.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Scope/accuracy] AGENTS.md roadmap line and suite counts refreshed**
- **Found during:** Task 3
- **Issue:** AGENTS.md still said milestone v1.0 was "not started" and listed Phase 5 suite counts (src/ai 577, backend 153, experiments 237); the exit checklist says the counts are recorded in AGENTS.md.
- **Fix:** Updated the line to "Phases 4-5 done, Phase 6 cohort tooling implemented, download and QC pending" and the counts to the numbers measured in this plan (src/ai 1180 passed / 1 skipped, backend 160, experiments 308).
- **Files modified:** AGENTS.md
- **Verification:** the three suites were run (counts below).
- **Committed in:** `ad6b46d`

**2. [Rule 2 - Missing critical] Extra ADR tests**
- **Found during:** Task 3
- **Issue:** The plan's acceptance wants the ADR number checked and the ADR section scanned; nothing guarded the ADR content against silently losing a required decision.
- **Fix:** Added `test_phase6_adr_is_numbered_one_above_the_previous_and_never_adr_25` and `test_phase6_adr_records_the_required_decisions`, and made the scan require the ADR section once it exists.
- **Files modified:** src/ai/tests/test_datasets_docs.py
- **Committed in:** `ad6b46d`

### Interpretations

- **Tracer feedback gate.** The plan's first task is `type="tracer"`; the run is interactive (`workflow.auto_advance` false, mode interactive) but `workflow.human_verify_mode` is unset (default end-of-phase), so no mid-flight halt was taken. The tracer's `<verify>` is automated and was re-run after the tracer commit and again at the end of Task 2 (all passing) before any expansion work continued.
- **D-57 `.svs` check** follows the plan's recorded deviation: slide file-name tokens with the two-name allowlist, not a bare `\.svs\b`.
- **ruff import order.** `ruff check` run from `src/ai` and from the repo root disagree about a blank line in the test's import block; the repo-root form (the one in the plan notes) was applied. `ruff format --check` would reflow some long lines (project code is formatted to a longer width); not applied, as for the sibling tests.

**Total deviations:** 2 auto-fixed (1 accuracy, 1 missing guard), 3 interpretations. **Impact on plan:** no scope creep; both additions keep the docs honest and guarded.

## Issues Encountered

- A background `pytest` run for `src/ai` was started before the last two ADR tests existed, so its count (1178) was two lower than the final suite; the final count (1180) is that run plus the two added tests, confirmed by re-running `test_datasets_docs.py` (9 passed).

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_datasets_docs.py`: 9 passed.
- `src/ai` full suite: 1178 passed, 1 skipped at the time of the run, plus the 2 later tests = 1180 passed, 1 skipped (baseline 1171 / 1).
- `src/backend` full suite: 160 passed (baseline 160), including `test_repo_hygiene.py` (29 passed); `git ls-files data/` lists only `data/raw/README.txt`.
- `experiments` suite: 308 passed (baseline 308).
- Acceptance greps: "## Acknowledgements & data" prints one line; runbook counts for `build_selection.py freeze`, `probe_headers.py run`, `download.py fetch`, `qc_slides.py finalize`, `WSI_DATA_DIR`, `add-failure` are all at least 1; `grep -c "^## ADR-25" docs/DECISIONS.md` prints 0; the ADR heading is ADR-35.
- `ruff check` on the new test: clean.

## Known Stubs

None. The runbook's pending steps (pilot, full download, QC, manual review) are documented as procedure and marked **pending**, not as done; the measured counts they will produce are written by plan 06-22.

## Threat Flags

None. No endpoint, auth path or file-access surface was added; T-06-55 (identifier disclosure in docs) is mitigated by the scan test and T-06-56 (acknowledgement drift) by the exact-constant tests.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-21 (pilot and full download) can follow the runbook steps 7 to 9; it should measure the multi-stream throughput (assumption A1) and write the number and its honesty level into the runbook "Throughput, disk and time" section.
- Before any real `prune --apply`, dry-run it: the two Phase 4 spike slides sit under `data/raw/tcga_nsclc/slides/` and are in no selection.
- 06-22 writes the final levels (DATA-02/04/05 R, DATA-06 Partial) into `docs/TODO.md` and `.planning/REQUIREMENTS.md`, and the measured counts into the runbook.
- No blockers.

## Self-Check: PASSED

- FOUND: README.md, docs/dataset-tcga-nsclc.md, src/ai/tests/test_datasets_docs.py, experiments/README.md, docs/DEV_GUIDE.md, data/raw/README.txt, docs/DECISIONS.md, docs/ARCHITECTURE.md, docs/TODO.md, AGENTS.md
- FOUND commits: `5b19abd`, `7e135a8`, `ad6b46d`
- Acceptance criteria re-run (all tasks): docs tests 9 passed, repo hygiene 29 passed, greps pass, ADR number 35 and no ADR-25, full suites green.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*
