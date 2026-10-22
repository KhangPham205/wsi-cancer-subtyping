---
phase: 16-vision-held-out-evaluation
plan: 39
subsystem: evaluation
tags: [gap-closure, g-3, closure, full-suites, main-checkout, review-fix-confirmation, validation-map]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-30..16-38 gap-closure code and documents, 16-REVIEW-FIX.md fixes CR-01, CR-02, WR-01, WR-05"
provides:
  - "Full-suite evidence of the five suites on the main checkout after the last gap-closure code change (src/ai at exactly its known baseline)"
  - "The user's confirmation of the four logic-change fixes of the review round, recorded verbatim"
  - "16-VALIDATION.md per-task map extended with nine rows (16-30..16-37, 16-39) and a dated audit note that resolves the 2026-10-21 attention-label test note"
  - "docs/TODO.md, AGENTS.md and deferred-items.md carrying the measured counts, the resolved spent-lock path and the confirmed review-fix round"
affects: [Phase 16 verification, Phase 16 security audit, Phase 18 report]

estimate:
  tokens: 40000
  raw_tokens: 40000
  tasks: 3
  confidence: low
actuals:
  tokens: 3900
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Closing full-suite run: one suite at a time in the background on the main checkout, judged from exit codes plus junit or summary output, with lock sha256 and count asserted before and after"

key-files:
  created: []
  modified:
    - ".planning/phases/16-vision-held-out-evaluation/16-VALIDATION.md"
    - ".planning/phases/16-vision-held-out-evaluation/deferred-items.md"
    - "docs/TODO.md"
    - "AGENTS.md"

key-decisions:
  - "16-39: the suite counts of the gap round are src/ai 4500 passed, 1 skipped, the known 218 failures; experiments 818 passed, 1 skipped; backend 373; vitest 421; Playwright 20 (measured, not carried over)"
  - "16-39: the four logic-change fixes are confirmed by the user with their stated limits (restart as a deviations[] entry, max() of manifest and lock for the access count, the restart-record limit with is_new false)"
  - "16-39: no gap item opened; the 16-25 closing-line wording difference stays informational by decision"

requirements-completed: [EVV-01, EVV-02, EVV-03]

coverage:
  - id: D1
    description: "The five suites ran green on the main checkout after the last gap-closure code change: src/ai exits 1 with exactly the known 218 [rag-build] failures and nothing else, experiments 818 passed and 1 skipped, backend 373 passed, vitest 421 passed with tsc and vite build clean, Playwright 20 passed"
    requirement: EVV-01
    verification:
      - kind: other
        ref: "scratchpad 16-39-{ai,experiments,backend,frontend,playwright}.rc and .xml or .log (exit codes and summary lines)"
        status: pass
    human_judgment: false
  - id: D2
    description: "The two -I torch-free tests that the fix worktree could not run pass; the exit checks hold (lock sha256 and access_count 1 unchanged, one INFERENCE_PIPELINE_VERSION 1.1.0, XR-12 grep empty, one production lock.acquire call, real-plan pin test passes)"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_update_model_card.py#test_update_model_card_is_torch_free and experiments/tests/test_heldout_report.py#test_report_is_torch_free"
        status: pass
      - kind: other
        ref: "lock sha256 51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b before and after; access_count 1"
        status: pass
    human_judgment: false
  - id: D3
    description: "The user confirmed the four logic-change fixes of the review round (CR-01, CR-02, WR-01, WR-05) with their residual limits"
    requirement: EVV-01
    verification: []
    human_judgment: true
    rationale: "Whether the fixes and their limits are acceptable is a judgment no test makes; the verbatim reply is the audit record"
  - id: D4
    description: "16-VALIDATION.md gains nine rows with the plans' own commands and green status, every earlier row and the frontmatter unchanged (git diff shows 0 removed lines), plus a dated audit note"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "git diff of 16-VALIDATION.md: 36 insertions, 0 deletions; Task 3 verify (grep 16-35 in VALIDATION, 16-36 in deferred-items, diff stat lists VALIDATION)"
        status: pass
    human_judgment: false
  - id: D5
    description: "docs/TODO.md, AGENTS.md and deferred-items.md carry the measured counts, the resolved spent-lock path (16-35, 16-36, 16-38), the resolved 16-25 help-text item, the 16-25 closing-line difference as informational and the confirmed review-fix round"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "git diff --stat: only the four files of Task 3 in commit 984c6b1"
        status: pass
    human_judgment: false

duration: 106min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 39: Full suites on the main checkout, review-fix confirmation and the closing validation map Summary

**All five suites are green on the main checkout after the last gap-closure change (src/ai at exactly its known 218 `[rag-build]` failures, experiments 818, backend 373, vitest 421, Playwright 20), the user confirmed the four logic-change fixes of the review round, and the Nyquist map plus the hand-off documents now record the closure with measured counts; the lock still reads access_count 1 with an unchanged sha256.**

## Performance

- **Duration:** about 106 min of wall time, most of it the five suites (experiments alone 4725 s) and the two user checkpoints
- **Started:** 2026-10-22T02:27:29Z
- **Completed:** 2026-10-22T04:14Z
- **Tasks:** 3 (a read-only tracer, a blocking-human checkpoint, an auto task)
- **Files modified:** 4 (none created besides this SUMMARY)

## User responses (verbatim)

- Tracer human-verify (Task 1): "Approved"
- Task 2 confirmation (gate blocking-human; fixes CR-01 `380b255`, CR-02 `73e5426` and `7c89956`, WR-01 `d333932`, WR-05 `31fb0cc`, with the stated limits and the fixer's choices): "confirmed"

No problem was listed, so no new gap item was opened. Correction made at the checkpoint: the WR-03 follow-up (regenerating `docs/vision-heldout-report.md` with small-strata suppression) was already done in `a40eddc` (2026-10-21) and is recorded as done.

## Task 1: suite evidence (read-only tracer, no commit by design)

Run on the main checkout, one suite at a time in the background, started 2026-10-22T02:27:29Z, the last suite done about 04:06Z. Exit codes and junit or summary output are kept in the session scratchpad (`16-39-<suite>.rc`, `.xml`, `.log`).

| Suite | Directory and command | Exit | Result | Time |
|-------|----------------------|------|--------|------|
| src/ai | `src/ai`: `../backend/.venv/bin/python -m pytest -o addopts="" -m "not ollama"` | 1 (expected) | 4500 passed, 1 skipped (`test_filelock.py::test_proc_start_ticks_is_none_off_linux`), 7 deselected, 124 failed + 94 errors = 218, all in `test_knowledge_*` and `test_retrieval_linking*` files, 0 elsewhere | 354.83 s |
| experiments | `experiments`: `../src/backend/.venv/bin/python -m pytest tests -o addopts=""` | 0 | 818 passed, 1 skipped (`test_heldout_real_dev_rehearsal::test_real_development_slide_rehearsal`, opt-in), 819 cases, 0 failed or errored | 4724.82 s |
| backend | `src/backend`: `.venv/bin/python -m pytest -o addopts="" -rs` | 0 | 373 passed, 0 skipped | 143.53 s |
| frontend | `src/frontend`: `npx vitest run && npx tsc --noEmit && npx vite build` | 0 | vitest 421 passed (22 files), tsc clean, build ok | - |
| Playwright | `src/frontend`: `npx playwright test` (after the build) | 0 | 20 passed | 1.1 min |

Against the plan's floors: src/ai 4500 >= 4466 (plus the new 16-30 and 16-37 tests), experiments 818 >= 795, 0 skipped among the backend real-state tests. The two `-I` subprocess tests that the review-fix worktree could not run, `test_update_model_card_is_torch_free` and `test_report_is_torch_free`, passed in the experiments run. The same junit files show the 16-30..16-37 behaviour tests (card block, projection, lock-following real-state test, the prepared second access and its refusals, help text, IN-02..IN-04, IN-01, IN-06a) all passed; the nine VALIDATION rows cite them.

Exit checks after the suites:

- `INFERENCE_PIPELINE_VERSION = "1.1.0"` appears once (`src/ai/wsi_ai/inference/results.py:31`).
- The XR-12 grep over the three CLIs, their tests and `experiments/README.md` is empty.
- Non-comment `lock.acquire(` count in `experiments/evaluate_test.py` is 1 (inside `_acquire_access`); `test_real_heldout_plan_is_pinned` and the real-path guard tests passed.
- Lock sha256 `51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b` and `access_count` 1 before and after (re-read at the start of this continuation: unchanged). Nothing was left running.

## Task 2: the four logic-change fixes (blocking-human checkpoint)

Confirmed by the user ("confirmed", above): CR-01 (`_refuse_spent_run_dir`, `_record_failure` writing `preflight.failed.<time>.json` beside a passing record), CR-02 (`_post_unlock_dry_run` before every acquire, `.scored.jsonl`, the `unlock_restarted` deviation, exit 3 `post_unlock_failed`, exit 4 `test_lock_busy`), WR-01 (`recorded_access_count`, `max()` of manifest and lock, the `build_card` refusal of an earlier evaluation), WR-05 (`write_test_access_record` keeps the first record and appends `evaluations`, atomic). Accepted limits: a restart is a `deviations[]` entry rather than `reruns[]`, the access count is the `max()` of manifest and lock instead of a refusal on mismatch, and a restart whose first attempt died before the record was written shows `is_new: false`.

## Task 3: Nyquist map and hand-off documents (commit 984c6b1)

- **`16-VALIDATION.md`:** nine rows appended to the per-task map (16-30, 16-31, 16-32, 16-33, 16-34, 16-35, 16-36, 16-37, 16-39) with the exact automated commands of the plans and green status with counts from Task 1; a dated audit note (2026-10-22) that resolves the missing attention-label test note, closes the review-fix worktree caveat and lists the measured suite counts. The diff has 36 insertions and 0 deletions: every earlier row, the sign-off checklist and the frontmatter are byte-identical. The feedback-latency sign-off item stays unticked (the experiments module takes about 79 min).
- **`docs/TODO.md`:** the spent-lock gap item is ticked and RESOLVED with pointers to 16-35, 16-36 and 16-38; two new lines record the exit checklist re-run (measured counts) and the confirmed review-fix round with the accepted limits and the WR-03 commit.
- **`AGENTS.md`:** suite counts in the repository map and the verified commands now read 4500 / 818 / 373 / 421 (the 16-close counts kept in the parentheses as history); the Phase 16 line no longer lists an open gap item.
- **`deferred-items.md`:** the 16-25 help-text item is RESOLVED by 16-36 (`757bcb1`); the closing-line difference is marked informational, left as is by decision; a "From 16-20" section records the spent-lock limit as RESOLVED; a "From 16-39" section records the counts and that no new gap item exists.
- Aggregates only: no patient, slide or barcode identifier in any committed line.

## Task Commits

1. **Task 1: full suites and exit checks (tracer)** - no commit (read-only; evidence in the scratchpad)
2. **Task 2: [USER] confirm the four logic-change fixes** - no commit (decision recorded above)
3. **Task 3: validation map and hand-off documents** - `984c6b1` (docs)

**Plan metadata:** the docs commit that carries this file, STATE and ROADMAP.

## Deviations from Plan

None - plan executed exactly as written. Process notes: the tracer gate was the interactive human-verify stop (reply "Approved"); `requirements.mark-complete` was not run (EVV-01, EVV-02 and EVV-03 already read Complete (L) since 16-34 and the orchestrator asked for REQUIREMENTS.md to stay unchanged).

## Issues Encountered

None. The experiments suite took about 79 min (about 38 min before the gap round) because the 16-35 and 16-36 tests build the synthetic world per CLI call; this is recorded in AGENTS.md.

## Known Stubs

None.

## Threat Flags

None. T-16-135 (counts copied from the kept junit and summary files, src/ai failures matched to the known set by id), T-16-136 (blocking human verification with per-fix evidence, reply recorded verbatim) and T-16-137 (lock sha256 and count asserted before and after, the real-state guards active) are mitigated as planned.

## Hand-offs for the orchestrator

The three OPEN entries of STATE.md and the commits that resolve them:

1. **OPEN (Phase 16 verification, gaps_found 7/8):** card and UI attention labelling plus the 16-REVIEW.md hardening. Resolved by 16-30..16-34 (`3728852`, `1c06b6c`, `6cf1d48`, `0d6fae7`, `636bcf9`, `62e5ded`, `576db9d`, `d0e46a3`, screenshots `195e4b1`, requirements `06998d8`) and the review-fix commits (`380b255`, `73e5426`, `7c89956`, `d333932`, `31fb0cc`, `a40eddc`), confirmed at this plan. EVV-02 and EVV-03 are Complete (L) again; the phase verifier decides whether the gap is closed.
2. **OPEN (16-20):** the second-access preparation after access 1. Resolved by 16-35 (`9c45be2`, `d862adb`, `5072c13`), 16-36 (`757bcb1`, `46c7ba3`) and 16-38 (`82833ea`, `f14e0c2`), with the IN-01 and IN-06a single-source fixes in 16-37 (`12a1b54`, `bea684e`). Synthetic worlds only; the real lock is at count 1.
3. **OPEN (16-02 gap item and its 16-29 extension):** resolved by 16-30..16-34 as in item 1; six cards re-applied at 16-33 with no test access.

Next: `/gsd-verify-work 16` and `/gsd-secure-phase 16` (registers T-16-104..T-16-137). The held-out test is spent (lock access_count 1): nothing may be re-selected, re-tuned or re-registered because of these results. Vietnamese texts stay UNVERIFIED drafts.

## Self-Check: PASSED

- `.planning/phases/16-vision-held-out-evaluation/16-VALIDATION.md`, `deferred-items.md`, `docs/TODO.md` and `AGENTS.md` exist and carry the Task 3 changes; commit `984c6b1` exists.
- Task 3 verify exits 0 (`16-35` in VALIDATION, `16-36` in deferred-items, VALIDATION in the diff stat); the VALIDATION diff has 0 removed lines; the commit touches only the four Task 3 files and deletes nothing.
- Task 1 `.rc` files read 1 (src/ai, expected), 0, 0, 0, 0; the lock sha256 equals the one recorded before the suites and `access_count` is 1.
