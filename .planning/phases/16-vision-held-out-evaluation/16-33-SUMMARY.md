---
phase: 16-vision-held-out-evaluation
plan: 33
subsystem: model-registry
tags: [gap-closure, g-1, real-data, main-checkout, model-card-reapply, user-approval, no-test-access, d-33, d-34]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-30 card builder (randomisation_stage, randomisation_level, attention_uv rho and level), 16-31 card endpoint serving them, 16-32 UI lines"
provides:
  - "Six registered model cards re-applied with the fixed builder (V4 first, then V0, V1, V2, V3, V5); V0 and V4 now name the randomisation level and carry the attention_uv rho"
  - "Six rollback copies <id>.after-16-02.json in the run's model_cards/ (the 16-02 after copies); the 16-02 before copies kept"
  - "test_registered_attention_cards_name_the_randomisation_level, a skip-guarded real-state test over GET /api/models/{id}/card"
affects: [16-34, 16-38]

estimate:
  tokens: 35000
  raw_tokens: 35000
  tasks: 3
  confidence: low
actuals:
  tokens: 4000
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Re-apply of a registered card: dry run per id, key-path diff against the registered card, user approval, rollback copy of the previous .after.json, write via update_model_card.py (the one writer), post-write snapshot comparison"

key-files:
  created: []
  modified:
    - "src/backend/tests/test_phase16_heldout_card.py"

key-decisions:
  - "16-33: the six registered cards were re-applied only after the user's explicit approval; each write was compared with its own dry-run card (equal) before the next card was written."
  - "16-33: the previous .after.json of every id was preserved as <id>.after-16-02.json before the first write (sha256 equal to the pre-write registered card), so any card can be restored by a same-directory os.replace."

requirements-completed: []

coverage:
  - id: D1
    description: "Six dry runs exit 0; the diffs reach only held_out_test.attention_checks for V0 and V4 (four keys added, caveat changed, three existing leaves equal) and are empty for V1, V2, V3, V5; test_access_count 1 and evaluated_at unchanged"
    requirement: EVV-02
    verification:
      - kind: other
        ref: "scratch key-path diff (16-33-diff.json), Task 1 tracer; approved by the user"
        status: pass
    human_judgment: false
  - id: D2
    description: "After the writes, V0 and V4 changed only under held_out_test.attention_checks (attention_uv_level, attention_uv_median_rho, caveat, randomisation_level, randomisation_stage); V1, V2, V3, V5 cards are byte-identical; the lock, every checkpoint and weights file, every run file outside model_cards/, the .before.json copies and docs/vision-heldout-report.md keep their sha256"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "snapshot.py before/after comparison (16-33-before.json vs 16-33-post.json), scratch"
        status: pass
    human_judgment: false
  - id: D3
    description: "The plan's verify command prints 'six cards ok, V0 and V4 named' (every card loads at model-card/1.2, evaluated, access count 1; attention_uv and randomisation rho equal attention_checks.json exactly)"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "Task 3 automated verify block (python check over data/models/checkpoints)"
        status: pass
    human_judgment: false
  - id: D4
    description: "The card endpoint serves randomisation_stage instance_encoder, randomisation_level encoder_and_head, attention_uv_level attention_head and a float attention_uv_median_rho with a two-float interval for V4 and V0; the body scans clean"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_registered_attention_cards_name_the_randomisation_level"
        status: pass
    human_judgment: false
  - id: D5
    description: "Full backend suite and the four real-data test files pass without skipping; lock access_count 1 and sha256 51def041... before and after"
    verification:
      - kind: other
        ref: "cd src/backend && .venv/bin/python -m pytest -q -o addopts='': 373 passed; four real files: 11 passed, 0 skipped"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 33: Re-apply the six registered cards with the fixed builder Summary

**The six registered model cards were re-applied with the 16-30 builder after the user's approval (V4 first); V0 and V4 now name the randomisation level and carry the attention_uv rho, V1, V2, V3 and V5 are byte-identical, and the held-out lock still reads access_count 1 with an unchanged sha256.**

## Performance

- **Duration:** about 25 min for the continuation (Task 3 and this summary); Task 1 and the Task 2 checkpoint ran in the earlier session
- **Tasks:** 3 (a read-only tracer, a blocking decision checkpoint, an auto task)
- **Files modified in git:** 1 (the real-state test); the six cards and the run's `model_cards/` copies are git-ignored

## User responses (verbatim)

- Tracer human-verify (Task 1): "Approved"
- Task 2 decision (gate blocking-human): "approve"

## Task 1 result (read-only tracer, no write)

- Six `update_model_card.py --run-dir 20261021-0558_heldout_74321782 --model-id <id> --dry-run` runs exited 0 (V4 first).
- V4 and V0 differ from the registered card only inside `held_out_test.attention_checks`: four keys added (`randomisation_stage` instance_encoder, `randomisation_level` encoder_and_head, `attention_uv_median_rho` with value, `ci95` and `reason`, `attention_uv_level` attention_head) and the caveat changed to name both levels. The three existing leaves (`randomisation_median_rho`, `deletion_d_q10`, `fold_stability_median_rho`) are equal in value.
  - V4 `attention_uv_median_rho`: -0.49741855885629416, ci95 [-0.5459621856860688, -0.4633345402975347].
  - V0 `attention_uv_median_rho`: -0.26991489753128484, ci95 [-0.32021718498828855, -0.23475424921246518].
  - Both equal the stage entries of the run's `test/attention_checks.json` exactly (attention_uv and instance_encoder).
- V1, V2, V3 and V5: empty diff.
- `test_access_count` 1 and `evaluated_at` 2026-10-21T06:59:19Z unchanged in all six (the WR-01 same-evaluation rule).
- The pre-write snapshot taken at the start of Task 3 equals the Task 1 snapshot byte for byte (nothing changed between the approval and the write).

## Task 3 (continuation) accomplishments

1. **Rollback copies.** For each id, `model_cards/<id>.after.json` was copied to `<id>.after-16-02.json` after checking that its sha256 equals the registered `model_card.json` (all six equal; six copies present).
2. **Six writes, V4 first.** `update_model_card.py` without `--dry-run` for V4, V0, V1, V2, V3, V5: each exited 0 and printed `Held-out test accessed 1 time(s)`. After each write the registered card was compared with that id's dry-run card: equal in all six, so no write deviated from its dry run.
3. **Post-write snapshot comparison** (`16-33-before.json` against `16-33-post.json`):
   - lock sha256 unchanged (51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b), count 1;
   - all 18 registry files other than `model_card.json` (checkpoint.json, weights) unchanged;
   - all 33 run files outside `model_cards/` unchanged; `docs/vision-heldout-report.md` unchanged;
   - the six `.before.json` copies unchanged; each `.after.json` equals its registered card; each `.after-16-02.json` equals the pre-write registered card;
   - V1, V2, V3 and V5 cards byte-identical; V0 and V4 changed only in `held_out_test.attention_checks` (added `attention_uv_level`, `attention_uv_median_rho`, `randomisation_level`, `randomisation_stage`; changed `caveat`).
   - A second snapshot taken after the test runs equals the first, so the tests changed nothing.
4. **Real-state test** `test_registered_attention_cards_name_the_randomisation_level` (commit d0e46a3): same skip guard as the existing real test, copies the registered V4 and V0 directories to `tmp_path`, GETs `/api/models/{id}/card` and asserts the three tokens, a float `attention_uv_median_rho.value`, a two-float `ci95` and `scan_public_payload(body, forbid_internal_ids=True) == []`. The settings-over-a-copy code of the existing real test moved into the shared helper `_copied_registry_settings`; that test's assertions are unchanged.

## Task Commits

1. **Task 1: tracer (read-only)** - no commit
2. **Task 2: decision checkpoint** - no commit
3. **Task 3: re-apply, verify and real-state test** - `d0e46a3` (test); the card writes are git-ignored real data

**Plan metadata:** the docs commit that follows this file.

## Deviations from Plan

None - plan executed exactly as written.

Process notes (not deviations):
- `ruff check --fix`, run from `src/backend`, wanted to reorder the import block of the test file (the project's existing real-data test files have the same pre-existing ordering). The original import convention was kept and only one import line (`scan_public_payload`) was added; the new test passes `ruff check` apart from that pre-existing ordering rule, and `ruff format` was not applied (the file was never formatted by it).

## Issues Encountered

- `update_model_card.py` prints the card JSON followed by the closing line, so the dry-run output needs `json.JSONDecoder().raw_decode` rather than `json.load`; the scratch comparison scripts do this.

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path or schema change; the writer reads the lock only through `recorded_access_count`. T-16-114 (blocking decision with the diffs; reply recorded above), T-16-115 (key-path diff before, snapshot comparison after), T-16-116 (lock sha256 and count asserted before and after) and T-16-117 (before copies kept, `.after-16-02.json` preserved first) are mitigated as planned.

## Verification

- Task 3 verify block: `six cards ok, V0 and V4 named`; `test_phase16_heldout_card.py`, `test_phase7_real_tcga.py`, `test_phase9_real_tcga.py`, `test_phase10_real_heatmap.py`: 11 passed, 0 skipped (the Phase 16 file alone: 8 passed).
- Full backend suite: 373 passed in 128 s.
- Lock status after the last write and after the tests: `access_count` 1, sha256 unchanged.
- `git status --porcelain` after the commit shows only the untracked editor directory `.vscode/` (not part of this plan).
- No `evaluate_test.py` stage, no `--rerun`, no `heldout_report.py --publish` and no lock edit ran.

## Next Phase Readiness

Ready for 16-34 (the UI evidence the user approves; EVV-02 and EVV-03 are not marked Complete here and return to Complete after that approval) and 16-38 (ADR and CONTEXT amendment notes). Rollback, if ever needed: copy `experiments/runs/20261021-0558_heldout_74321782/model_cards/<id>.after-16-02.json` to a temporary file in `data/models/checkpoints/<id>/` and `os.replace` it over `model_card.json`.

## Self-Check: PASSED

- Commit d0e46a3 exists; `src/backend/tests/test_phase16_heldout_card.py` contains `test_registered_attention_cards_name_the_randomisation_level`; the six `.after-16-02.json` copies are present; the lock reads access_count 1.
