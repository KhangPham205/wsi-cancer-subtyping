---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 28
subsystem: docs-closure
tags: [closure, test-counts, traceability, honesty-levels, exit-checklist]

requires:
  - phase: 09-26
    provides: "real V4 app prediction, verifier pass, both real backend tests unskipped, user reply 'confirmed'"
  - phase: 09-27
    provides: "ADR-40/41/42, ARCHITECTURE sections, experiments runbook"
provides:
  - "Fresh measured suite counts and the Phase 9 exit-checklist command results"
  - "AGENTS.md with the measured counts, the dual_path_abmil convention, the Phase 9 CLIs and the Phase 9 milestone line"
  - "docs/TODO.md Phase 9 section (what shipped per plan, V6/V7 not implemented, limitations and hand-offs)"
  - ".planning/REQUIREMENTS.md FUS-01..05 ticked at the levels the recorded evidence supports"
affects: [Phase 10, Phase 14, Phase 16]

actuals:
  tokens: 4950
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Requirement levels are copied from committed SUMMARY evidence; counts are copied from this plan's own suite runs"

key-files:
  created: []
  modified:
    - AGENTS.md
    - docs/TODO.md
    - .planning/REQUIREMENTS.md

key-decisions:
  - "FUS-01 I,S; FUS-02 I,S,R; FUS-03 L; FUS-04 L,R; FUS-05 L are each recorded Complete at exactly their target level, with the evidence plan ids on the requirement text and the traceability row; nothing rounded up"
  - "All results are described as CV model-selection estimates on the 120-slide development set; the held-out test is pending Phase 16 and no better/outperforms/significant wording is used"
  - "The ROADMAP consumer plan-ID map matches the executed plans, so no ROADMAP edit was needed for it"
  - "Open items were recorded in TODO as unchecked limitations rather than fixed here (the plan's files are documentation only)"

patterns-established:
  - "Closure plans re-measure every suite and copy the printed numbers; baselines come from the previous phase's closure SUMMARY (08-18)"

requirements-completed: [FUS-01, FUS-02, FUS-03, FUS-04, FUS-05]

coverage:
  - id: D1
    description: "All suites green in the main checkout with the measured counts: src/ai 1728 passed + 1 skipped, experiments 599, backend 208 passed (0 skipped, real V0 and V4 tests included), vitest 35, tsc clean, vite build ok, Playwright 1; increments over the post-Phase-8 baseline meet the CONTEXT minimums"
    requirement: "FUS-01"
    verification:
      - kind: other
        ref: "src/ai pytest; experiments pytest tests; backend pytest -rs; npx vitest run; npx tsc --noEmit; npx vite build; npx playwright test (all exit 0, run twice for the three Python suites)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Exit-checklist commands: one INFERENCE_PIPELINE_VERSION line (1.1.0) and one git log -S commit; held-out lock access_count 0; frozen_set.json sidecar verifies with test_set_sha256 equal to the split's test hash; patient split --verify exits 0 with the primary's test hash"
    requirement: "FUS-02"
    verification:
      - kind: other
        ref: "plan Task 1 verify command (exit 0); frozen-set and split checks run directly"
        status: pass
    human_judgment: false
  - id: D3
    description: "AGENTS.md carries the measured counts, the dual_path_abmil convention, the Phase 9 CLIs and the Phase 9 milestone line; the stale 'refuses multi-encoder prediction until Phase 9' sentence is gone"
    verification:
      - kind: other
        ref: "grep dual_path_abmil AGENTS.md; grep 'until Phase 9' AGENTS.md returns nothing"
        status: pass
    human_judgment: false
  - id: D4
    description: "docs/TODO.md Phase 9 section and honest FUS-01..05 traceability in REQUIREMENTS.md"
    requirement: "FUS-03"
    verification:
      - kind: other
        ref: "Task 2 verify command (grep Phase 9 and V6/V7 in TODO, FUS-0N in REQUIREMENTS, Consumer plan-ID map in ROADMAP) exit 0"
        status: pass
    human_judgment: true
    rationale: "That each recorded level equals what the evidence supports is a judgment the verifier should re-read against the per-requirement table below (T-09-106)"

duration: 43min
completed: 2026-10-19
status: complete
---

# Phase 9 Plan 28: Phase 9 closure Summary

**Phase 9 is closed with every suite re-measured green (src/ai 1728 + 1 skipped, experiments 599, backend 208 with both real tests unskipped, vitest 35, tsc, vite build, Playwright 1), the exit-checklist commands passing, AGENTS.md and docs/TODO.md updated, and FUS-01..05 recorded Complete at exactly the levels their committed evidence reaches (I,S / I,S,R / L / L,R / L), all as CV model-selection estimates with the held-out test pending Phase 16.**

## Performance

- **Duration:** 43 min (of which the suite runs were about 15 min for the first pass and 25 min for the tracer re-run)
- **Started:** 2026-10-19T07:22:26Z
- **Completed:** 2026-10-19T08:05Z (approximately, at the SUMMARY write)
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 3 tracked (`AGENTS.md`, `docs/TODO.md`, `.planning/REQUIREMENTS.md`)

## Accomplishments

- **Suites, all fresh in the main checkout (GPU lease free, `{"held": false}` before the run).** Counts are the numbers the runs printed (src/ai, backend and the frontend with the per-suite `-q` addopts print no summary line, so their counts are the dot counts of the progress output, matching the earlier plans' numbers):

| Suite | Measured | Post-Phase-8 baseline (08-18) | Increment | CONTEXT minimum |
|---|---|---|---|---|
| `src/ai` pytest | 1728 passed, 1 skipped (`tests/test_filelock.py:133`, "Linux reads /proc") | 1586 + 1 | +142 | >= 48 |
| `src/backend` pytest `-rs` | 208 passed, 0 skipped (real V0 test and `test_real_v4_prediction_on_dev_slide` both PASS) | 196 | +12 | >= 7 |
| `experiments` pytest tests | 599 passed | 475 | +124 | >= 23 |
| vitest | 35 passed (4 files, AnalysisPanel 25) | 28 | +7 | >= 3 |
| `tsc --noEmit` | clean (no output) | clean | | |
| `vite build` | built, 425.90 kB JS | ok | | |
| Playwright | 1 passed | 1 | +0 | |

  All minimums are met; no shortfall to state. The `src/ai`, `experiments` and `backend` suites were run a second time as part of the plan's Task 1 verify command after the AGENTS.md commit (exit 0, the tracer gate re-run).
- **Exit-checklist commands.** Exactly one `INFERENCE_PIPELINE_VERSION = ` line (`src/ai/wsi_ai/inference/results.py:31`, `"1.1.0"`) and one `git log -S` commit (`acd4954`); `test_lock status` access_count 0 (`test_set_sha256` `809bb4c70f2f…c3aa`); `refit/frozen_set.json` sidecar sha256 verifies, `frozen` true, `deployed_variant` V4, and its `test_set_sha256` equals the primary split's `test.slide_ids_sha256`; `freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split … --verify` exit 0 (`verified: true`, 15 outer folds, same test hash as the primary, split sha `8e5c5a44…7020`). Also read directly: `stats/comparisons.json` `complete: true`, `stats/table5.json` rows, `sensitivity/site_effect.json` label, `REPORT.md` containing "model-selection estimate", "accessed 0 times", the V0 reproducibility section and the site-effect section.
- **Real data unchanged.** A path/size/mtime manifest of `data/` and `experiments/runs/` (2,869 files) was compared before and after all suite runs: the only differences are the mtimes of the CMU-1 `patch_manifest.json` and `patches.h5` (same sizes), the known benign refresh by `test_phase2_real_svs.py` (recorded in TODO).
- **AGENTS.md** updated (Task 1): measured counts in the repository map and development commands, the `dual_path_abmil` convention, the three new CLIs plus `run_ablation.py`, the Phase 9 milestone line (deployed V4, CV model-selection estimate 0.824, H1-H3 no detectable difference, held-out test pending Phase 16), and the stale "refuses multi-encoder prediction until Phase 9" sentence replaced by the dual-path serving statement.
- **docs/TODO.md** (Task 2): Phase 9 section with the per-plan outcomes, results, "V6/V7 not implemented (optional)", the optional V4 channel-gate OOF summary not produced, and the limitations and hand-offs. The Phase 8 hand-off item about removing the multi-encoder guards is now ticked with the Phase 9 plan ids.
- **REQUIREMENTS.md** (Task 2): FUS-01..05 ticked with italic evidence notes and five traceability rows (below).

## Per-requirement level statement (T-09-106)

| Requirement | Target | Level recorded | Evidence (committed SUMMARYs and artifacts) |
|---|---|---|---|
| FUS-01 | I,S | **I,S** Complete | 09-01 (model, parameter counts, chunked = unchunked, contributions), 09-04 (torch-free validation, cross-branch rejection), 09-05 (signal only in branch 2, LayerNorm); V6/V7 recorded not implemented (optional) |
| FUS-02 | I,S,R | **I,S,R** Complete | I,S: 09-02 (single 1.1.0 bump, fixture), 09-06..09-09 (artifacts 1.1, pipeline, worker/API, panel); R: 09-26 real V4 test unskipped, `verify_inference.py` residual 1.46e-07, rows == patch_count, calibrated confidence, user "confirmed" (the prediction is in-sample, stated in the note) |
| FUS-03 | L | **L** Complete | 09-24: 90 units on identical frozen folds, `comparisons.json` complete with H1-H3, `table5.json` V0-V5, REPORT with the small-n wording; model-selection estimates, H1/H2/H3 no detectable difference |
| FUS-04 | L,R | **L,R** Complete | L: 09-25 refits (guard passed) and 09-03 registration (V4 deployed by pre-registration, V0 not refit, frozen set); R: 09-26 `GET /api/models` (V4 only deployed), real V4 test and app check; cards say "Held-out test: not yet evaluated" |
| FUS-05 | L | **L** Complete | 09-13/09-15/09-21 code, 09-23 split pin, 09-25 real `site_effect.json` (V0 -0.029 patient_grouped_lower, V4 +0.011 no_material_gap), patient split `--verify` exit 0 rerun here; descriptive only |

No requirement is recorded above its evidenced level, and no CV estimate is described as a held-out result.

## Tracer gate

Tracer gate auto-approved (user policy: auto-approve if green). After the Task 1 commit (`385ecff`) the tracer `<verify>` command was re-run end to end (single constant line and commit, lock access_count 0, `dual_path_abmil` in AGENTS.md, then the src/ai, experiments and backend suites): exit 0, before Task 2 was committed.

## Task Commits

1. **Task 1: Run every suite and the exit-checklist commands; record counts in AGENTS.md** - `385ecff` (docs; tracer)
2. **Task 2: TODO Phase 9 section and honest FUS traceability** - `3342ea5` (docs)

**Plan metadata:** the docs(09-28) commit that carries this SUMMARY, STATE.md, ROADMAP.md and REQUIREMENTS.md.

## Files Created/Modified

- `AGENTS.md` - measured counts, `dual_path_abmil` convention, Phase 9 CLIs and milestone line
- `docs/TODO.md` - Phase 9 section, Phase 8 hand-off item ticked, last-updated date
- `.planning/REQUIREMENTS.md` - FUS-01..05 checkboxes, evidence notes, traceability rows

## Decisions Made

- Levels, wording and counts follow the evidence only (see the table above); the closure adds no claim.
- The open items are recorded as unchecked TODO limitations, not fixed in this plan: `run_cv.py --check-protocol` not role-aware for sensitivity configs, the stale "stays null until plan 09-23" comment in `ablation_table5.yaml` (the file must not be edited because its sha names the run id and an edit would break `--resume` and provenance), the model-card `training_data.n_slides: null` and `provenance.git_dirty: true`, the private `_cuda_available` wrapper, and the CMU-1 manifest refresh.
- **ROADMAP consumer plan-ID map check (reported, not edited):** the map matches the executed plans. "09-02" is the single `INFERENCE_PIPELINE_VERSION` 1.0.0 to 1.1.0 bump with the D-44 three-case fixture (09-02-SUMMARY, commit `acd4954`), and 09-06, 09-07, 09-08 and 09-09 exist as the 1.1 artifacts, multi-part pipeline, worker/API and panel plans; "09-03" is the registration of V1-V5 with V4 deployed and `refit/frozen_set.json` (09-03-SUMMARY); the V4 app evidence is 09-26 and `wsi_ai.evaluation.wording` is 09-10. No mismatch.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] FUS-02 and FUS-04 checkboxes left unticked in the Task 2 commit**
- **Found during:** close-out (`requirements.mark-complete` reported `not_found` for FUS-02 and FUS-04)
- **Issue:** my Task 2 edit replaced only the tail sentences of the FUS-02 and FUS-04 requirement texts, so their `- [ ]` header lines stayed unticked in `3342ea5` while the notes and traceability rows said Complete.
- **Fix:** ticked both checkboxes; `requirements.mark-complete FUS-01..05` then reports nothing missing and nothing left to apply.
- **Files modified:** `.planning/REQUIREMENTS.md`
- **Verification:** `grep "^- \[.\] \*\*FUS"` shows five `[x]`; `requirements.ready-ids` reported 5/5 ready after the SUMMARY existed.
- **Committed in:** the final docs(09-28) metadata commit

**Total deviations:** 1 auto-fixed (1 bug, my own slip). **Impact on plan:** none; the levels recorded were never wrong, only the two boxes lagged for one commit.

Otherwise the plan was executed as written.

The Task 1 verify command was run in full (it includes the three Python suites), so the suites ran twice; this is the plan's own command, not extra scope. One orchestrator note did not match the repository: `docs/DEV_GUIDE.md` already documents exit code 9 (`refit_uninformative`) in its shared exit-code table (rows 0 to 9, line 207), so no follow-up is recorded for it.

## Issues Encountered

None blocking. The per-suite pytest addopts include `-q`, so with the extra `-q` of the plan's command the src/ai and backend runs print no final summary line (the same plan-text defect 09-26 found); the counts were taken from the progress dots (1728 `.` plus 1 `s`; 208 `.`), which agree with the earlier plans' numbers, while the experiments run printed `599 passed`.

## Known Stubs

None. No code or UI file was created or modified; the three edited files are documentation.

## Threat Flags

None. No new network endpoint, auth path, file access pattern or schema change; the edited documents carry counts, model ids, run ids and sha prefixes only (no TCGA barcodes, file names or paths).

## Authentication Gates

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 9 has all 28 plans executed; the next orchestrator step is phase verification.
- Phase 10 can start its Phase 9 dependent plans: 09-02 (1.1.0 artifacts and the D-44 fixture), 09-03 (V1-V5 registered, V4 deployed) and 09-26 (V4 app evidence) are merged.
- Phase 16 binds the frozen set by `(model_id, weights_sha256)` and the held-out lock key `809bb4c70f2f…`; the held-out set stays locked (access_count 0) until then.

## Self-Check: PASSED

- Commits FOUND: `385ecff`, `3342ea5` (`git log`).
- Files FOUND: `AGENTS.md`, `docs/TODO.md`, `.planning/REQUIREMENTS.md`; `grep dual_path_abmil AGENTS.md`, `grep "V6/V7" docs/TODO.md` and the Task 2 verify command pass.
- `test_lock status` access_count 0; GPU lease free; `git status` shows only `.planning/milestone.lock` (never staged).

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-19*
