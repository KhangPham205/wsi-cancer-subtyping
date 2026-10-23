---
phase: 16-vision-held-out-evaluation
plan: 38
subsystem: docs
tags: [gap-closure, g-1, g-2, docs, runbook, adr-49, adr-50, d-37]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-30..16-33 card attention block (builder, validator, backend allowlist, UI labels, six cards re-applied), 16-35 prepared second access, 16-36 STAGE_FLAGS-derived help"
provides:
  - "experiments/README.md: runbook for the prepared second access (commands, refusals, recorded keys, flag and exit tables) replacing the 2026-10-21 known limit"
  - "docs/DEV_GUIDE.md: 'Second access after access 1 (gap plans 16-35 and 16-36)' bullet replacing the known-limit bullet"
  - "docs/DECISIONS.md: ADR-57 amendment (gap closure 16-35 and 16-36) and ADR-58 amendment (gap closure 16-30 to 16-33, with the IN-06b HeldOutRocAuc typing note)"
  - "16-CONTEXT.md: three dated pointers (D-07, D-35, deferred 'Any second test access')"
affects: [16-39]

estimate:
  tokens: 30000
  raw_tokens: 30000
  tasks: 2
  confidence: low
actuals:
  tokens: 3800
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Gap closure recorded as a dated 'Amendment (gap closure ...)' block under the ADR it amends (ADR-43 format); the superseded bullet keeps its text with a marker"
    - "Runbook command lines checked against build_parser and _check_stage_flags with a scratch script"

key-files:
  created: []
  modified:
    - "experiments/README.md"
    - "docs/DEV_GUIDE.md"
    - "docs/DECISIONS.md"
    - ".planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md"

key-decisions:
  - "16-38: ADR-57's Consequences 'Known limit' bullet is kept verbatim with a 'superseded by the amendment below' marker in its lead; the original Decision text of ADR-57 and ADR-58 is untouched"
  - "16-38: the ADR-57 amendment also records the 16-36 hardening (IN-02, IN-03 with bootstrap_seed in future runs only, IN-04) and the allow_spent_lock default-off keyword, so the ADR matches the code as committed"
  - "16-38: 16-CONTEXT.md gets pointers only (three indented sub-bullets, 3 lines added, 0 removed); the 40 '- **D-NN' headings are unchanged"

requirements-completed: []

coverage:
  - id: D1
    description: "The README documents the prepared second access: four commands for a new run directory, the refusals (exit 2, 3 and 4 incl. subject_already_accessed, count drift, spent run directory), the recorded keys, and the flag and exit tables; the 2026-10-21 known-limit lead is gone from README and DEV_GUIDE"
    requirement: EVV-01
    verification:
      - kind: other
        ref: "Task 1 verify command printed VERIFY_OK; grep -c -- '--new-test-access --reason' experiments/README.md = 9"
        status: pass
      - kind: other
        ref: "scratch parse_readme_cmds.py: 10 evaluate_test.py command lines of the README Phase 16 section parsed with build_parser().parse_args and _check_stage_flags, 0 unknown flags or unparseable, 0 stage-flag refusals"
        status: pass
    human_judgment: false
  - id: D2
    description: "ADR-57 and ADR-58 carry dated amendment blocks (ADR-43 format) that match the code as committed; original Decision text kept; D-35's dict typing superseded by HeldOutRocAuc is recorded"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "Task 2 first verify command (greps) printed V1_OK; git diff of docs/DECISIONS.md: 66 added, 1 changed (the Known limit marker)"
        status: pass
    human_judgment: false
  - id: D3
    description: "16-CONTEXT.md has exactly three 'by gap plan 16-38' indented pointers and 40 decision headings"
    verification:
      - kind: other
        ref: "Task 2 second verify command printed V2_OK; git diff --numstat shows 3 added, 0 removed"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 38: Runbook, DEV_GUIDE and the ADR-57/ADR-58 amendments Summary

**The runbook and DEV_GUIDE now describe how a reasoned second access is prepared after access 1 (and what refuses it), ADR-57 and ADR-58 carry dated gap-closure amendments that match the committed code of 16-30 to 16-36, and 16-CONTEXT.md points at the three decisions they change; documentation only, no test access and no number changed.**

## Performance

- **Duration:** about 25 min (continuation run from Task 2; Task 1 ran in the previous agent)
- **Tasks:** 2 (a tracer and one auto task)
- **Files:** 4 modified, none created

## Accomplishments

- **Task 1 (tracer, 82833ea):** README flag table (`--new-test-access --reason TEXT` for preflight, seed-refits, freeze, run; `--rerun --reason TEXT` for run and attention), the preflight stage row, exit-table row 4 with `subject_already_accessed`, the four commands for `"$NEWRUN"` under "Model change, new access", the refusals and recorded keys, the count-drift refusal, and a short note headed `**Second access after access 1 (gap plans 16-35 and 16-36).**` that keeps the never-edit-the-lock rule. The same-named bullet replaces the known-limit bullet in the DEV_GUIDE and the Experiments bullet no longer points at a known limit. The README also lost a stale `update_model_card.py` sentence about test_phase10_real_heatmap.py (the test follows the lock since 16-02, commit 4fa30c3).
- **Task 2 (f14e0c2):**
  - ADR-57: `Amendment (gap closure 16-35 and 16-36, 2026-10)` with why, what changed (count >= 1 only with `--new-test-access --reason`, `new_test_access` in `preflight.json` and the manifest, same reason and lock count at later stages, the default-off `allow_spent_lock` in `run_ablation.py` and `refit_model.py`), invariants kept (read-only lock at three stages, one production `lock.acquire(`, spent run directory refused, lock never edited), the new `subject_already_accessed` refusal (exit 4, through `_fail`, exit table unchanged), the 16-36 help/IN-02/IN-03/IN-04 items, status (synthetic worlds only, real lock still 1, no real second access exists or is planned) and the "Revisit if" condition now met. The Consequences "Known limit" bullet is kept and marked superseded.
  - ADR-58: `Amendment (gap closure 16-30 to 16-33, 2026-10)` with why (user gap items at 16-02 and 16-29), the four additive keys inside `model-card/1.2` and the no-bump rationale, the all-or-none validator rule, the backend allowlist, the UI "95 % CI of the per-slide mean" label, the six cards re-applied with the user's approval at 16-33 (no number changed, no access), the user-approved screenshots (16-34) with EVV-02 and EVV-03 back to Complete (L), and the IN-06b note that D-35's dict typing of `held_out_roc_auc` is superseded by the typed `HeldOutRocAuc` (`extra="forbid"`) over the same five keys.
  - 16-CONTEXT.md: three indented pointers dated 2026-10-22 under D-07, D-35 and the deferred idea "Any second test access", each containing `by gap plan 16-38`.

## Task 1 tracer: user response and checks

- User response to the tracer human-verify (verbatim): "Approved"
- The plan's verify printed `VERIFY_OK`.
- `grep -c -- "--new-test-access --reason" experiments/README.md` = 9 (criterion: at least 4).
- Command-parse check (scratch script `parse_readme_cmds.py` in the session scratchpad, run with `src/backend/.venv/bin/python -I`): all 10 `evaluate_test.py` command lines of the README's Phase 16 section parsed with `build_parser().parse_args` and `_check_stage_flags`: 0 unknown-flag or unparseable, 0 stage-flag refusals (T-16-133 mitigated).

## Verification

- Task 2 verify 1 (greps for both amendments, both ADR headings, `HeldOutRocAuc`): passed. Verify 2 (three `by gap plan 16-38` lines, all three as `^  - ` sub-bullets, 40 `- **D-NN` headings): passed.
- `git diff --numstat` before the Task 2 commit: `16-CONTEXT.md` 3 added and 0 removed; `docs/DECISIONS.md` 66 added and 1 changed line (the Known limit lead), so the original Decision and Consequences text of both ADRs is intact apart from that marker.
- ADR order: ADR-57 amendment (line 2373) sits before the ADR-58 heading (2412); the ADR-58 amendment (2480) sits before "## Not yet decided" (2510).
- No command accessed the held-out test or the real lock; the lock was not read by this plan at all.

## Deviations from Plan

### Auto-fixed Issues

None - plan executed exactly as written, with one note: the README also corrected the stale `update_model_card.py` sentence the plan asked for (step 1, last bullet), which Task 1 recorded above. The tracer feedback gate was the human-verify checkpoint; the user replied "Approved".

**Total deviations:** 0. **Impact:** none.

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model (T-16-133 mitigated by the parse check; T-16-134 mitigated: the never-edit, never-repoint rule is kept in the README and DEV_GUIDE and the amendment names the invariants).

## Self-Check: PASSED

- Commits 82833ea and f14e0c2 exist; the four modified files are present; no commit deleted a file; only `.vscode/` remains untracked (editor-owned, not committed).

## Next Phase Readiness

Ready for 16-39 (edits docs/TODO.md and AGENTS.md, untouched here). REQUIREMENTS.md was left unchanged: EVV-01 and EVV-03 already read Complete (L).
