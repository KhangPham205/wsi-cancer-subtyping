---
phase: 16-vision-held-out-evaluation
plan: 08
subsystem: testing
tags: [test-infrastructure, synthetic-world, wave-0, r-40, trained-provenance-fixture, real-dir-guard, d-10-plan-writer]

requires:
  - phase: 09-dual-path-fusion
    provides: "run_ablation (--stage cv|analyze|refit|freeze), register_model.py --ablation-run --deployed, refit/frozen_set.json (refit-set/1.0), and the test_ablation helpers (point_env, run_quiet, trained_copy, register_args, unbound_temperature)"
  - phase: 07-real-training
    provides: "site_cohort_fixtures.run_ablation_world, build_synthetic_card and the model-card validator"
provides:
  - "experiments/tests/heldout_world.py: build_heldout_world, copy_heldout_world/relocate_world, write_heldout_plan, commit_world_repo/git_status, make_trained_provenance, snapshot_real_state/guard_real_state/real_checkout_root"
  - "experiments/tests/conftest.py fixtures: heldout_world_template (session, built once), heldout_world (private tmp copy with every WSI_* dir pointed at it), real_dirs_unchanged"
  - "experiments/tests/test_heldout_world.py: five self-tests"
affects: [16-01 unlock, 16-02 attention stage, 16-09, 16-10.. every Phase 16 CLI test (evaluate_test, heldout_report, update_model_card)]

actuals:
  tokens: 9600
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "session-scoped template world built once under its own tmp dir, per-test copytree(symlinks=True) plus path relocation, WSI_* re-pointed with point_env"
    - "real-state guard anchored to __file__ (never repo_root(), which tests override), as a context manager that also fires when the test body raised"
    - "fixture label for trained provenance: tmp-only, docstring-labelled, refuses a world inside the source checkout"

key-files:
  created:
    - experiments/tests/heldout_world.py
    - experiments/tests/test_heldout_world.py
  modified:
    - experiments/tests/conftest.py

key-decisions:
  - "build_heldout_world is self-contained: it opens its own MonkeyPatch context with point_env plus WSI_DATA_DIR, so the session-scoped template (which runs outside the autouse per-test isolation) cannot reach the real data tree"
  - "heldout_world depends on real_dirs_unchanged, so every test that uses the world is guarded; the guard is not autouse for the whole experiments suite (it would make unrelated tests fail on a developer's concurrent real activity)"
  - "make_trained_provenance relabels registered members, the ablation refit checkpoints and the V0/V4 fold checkpoints (the checkpoints a fold/seed-stability scorer loads under load_checkpoint's synthetic refusal), then deletes and re-runs --stage freeze because a frozen set is never edited"
  - "V0 keeps its model-card/1.0 SYNTHETIC-TESTED card after relabelling: V0 is a fold checkpoint in this world (no training.refit block), so no valid trained card can be built for it; the stale-card consequence is recorded for later plans"

patterns-established:
  - "Phase 16 CLI tests take heldout_world, call write_heldout_plan(world, **overrides), then commit_world_repo(world, [plan]) when the D-10 git check must run; make_trained_provenance(world) only for the first-unlock confirmation tests (Pitfall 10)"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "build_heldout_world builds, once, a Phase-9-shaped synthetic world: V4 deployed frozen set with six registered members (V0 model-card/1.0, V1-V5 model-card/1.1), repeats x folds fold checkpoints for V0 and V4, stats files, test caches for every encoder, one slide per patient, QC CSV with the four strata columns; the heldout_world fixture copies it into tmp_path with every path inside tmp_path"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_heldout_world.py#test_heldout_world_is_phase9_shaped"
        status: pass
    human_judgment: false
  - id: D2
    description: "Two copies of the world share no file with each other or the template; writing into one changes neither"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_heldout_world.py#test_heldout_world_copies_are_isolated"
        status: pass
    human_judgment: false
  - id: D3
    description: "write_heldout_plan writes a D-10-shaped plan whose pins (cv split, test set, protocol, frozen set) equal the copy's files and whose references resolve against the plan file; commit_world_repo makes the copy a git repo with WSI_REPO_ROOT set and the committed plan clean"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_heldout_world.py#test_write_heldout_plan_pins_match_the_copy"
        status: pass
    human_judgment: false
  - id: D4
    description: "make_trained_provenance relabels every member, refit and fold checkpoint trained_on_labeled_data in the tmp copy and re-freezes so frozen_set.json weights and contract shas match the registry (idempotent, refuses a world inside the checkout)"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_heldout_world.py#test_make_trained_provenance_refreezes"
        status: pass
    human_judgment: false
  - id: D5
    description: "The real_dirs_unchanged guard snapshots data/eval_locks (absence included), experiments/runs, docs/vision-heldout-report.md and the registered model cards of the source checkout located from __file__, and fails on any change"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_heldout_world.py#test_real_dirs_guard_detects_a_change"
        status: pass
    human_judgment: false

duration: 22min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 08: Synthetic Held-Out Test World Summary

**A Phase-9-shaped synthetic held-out world (real Phase 9 chain, V4 deployed, six registered members, frozen set) built once per session and copied per test, with a D-10 plan writer, tmp git repo, tmp-only trained-provenance relabel and a `__file__`-anchored guard that the real held-out state never moves.**

## Performance

- **Duration:** 22 min (including a 14 min full experiments run)
- **Started:** 2026-10-20T17:56:00Z (approximate; not recorded at spawn)
- **Completed:** 2026-10-20T18:20:00Z
- **Tasks:** 2 (tracer + TDD task)
- **Files modified:** 3 (2 created, 1 modified)
- **World build time:** about 18-21 s for the session template (setup of the first test measured 21.5 s including its copy); a per-test copy plus relocation is well under 1 s; the 5 self-tests run in about 24 s in total.

## Accomplishments

- `build_heldout_world(root)` runs the unmodified Phase 9 chain on synthetic data (`run_ablation_world` with V4 deployed, `--stage cv`, `analyze`, `refit`, V1-V5 registered from trained-provenance copies with V4 `--deployed`, a `model-card/1.0` card for V0 from the Phase 7 synthetic card builder, `--stage freeze`) and writes a QC CSV with `site_id`, `scanner_id`, `mag_class`, `compression` for every slide.
- Session fixture `heldout_world_template` plus function fixture `heldout_world` (copytree with symlinks, path relocation, `point_env` plus `WSI_DATA_DIR`); every path of the copy is inside `tmp_path`.
- `write_heldout_plan`, `commit_world_repo`/`git_status`, `make_trained_provenance` and `snapshot_real_state`/`guard_real_state` with the `real_dirs_unchanged` fixture; five self-tests.

## Task Commits

1. **Task 1: Phase-9-shaped held-out world (tracer)** - `5d1a1fe` (feat)
2. **Task 2: plan writer, tmp git repo, trained provenance, real-state guard (TDD)** - RED `6d26434` (test), GREEN `4552537` (feat); no refactor commit needed

**Plan metadata:** the docs commit that carries this file (docs: complete plan).

## Files Created/Modified

- `experiments/tests/heldout_world.py` - the world builder, plan writer, git helper, trained-provenance relabel and real-state guard
- `experiments/tests/test_heldout_world.py` - the five self-tests
- `experiments/tests/conftest.py` - `heldout_world_template`, `heldout_world`, `real_dirs_unchanged`

## Decisions Made

See `key-decisions`. In short: the template build points its own `WSI_*` dirs; the guard is attached to `heldout_world` rather than being suite-wide autouse; trained-provenance relabelling covers refit and fold checkpoints as well as registered members; V0's card stays synthetic after relabelling.

## Deviations from Plan

None that change behaviour or scope; clarifications:

- The plan's Task 2 action lists `snapshot_real_state` as the guard; the guard is exposed as the context manager `guard_real_state` (the fixture and `test_real_dirs_guard_detects_a_change` both use it) because a fixture teardown failure cannot be asserted from inside a test. `snapshot_real_state` is still public.
- `real_dirs_unchanged` is requested by `heldout_world` instead of being autouse for the whole suite (the research note says "autouse guard"; applying it to every experiments test would turn a developer's concurrent real activity into spurious failures of unrelated tests).
- `make_trained_provenance` relabels also the refit and V0/V4 fold checkpoints (the plan says "every member checkpoint"); the weights and `weights_sha256` are untouched and the frozen set is rewritten by `--stage freeze` with identical weights hashes.
- A `ruff` import-order and two style findings in the new files were fixed before the GREEN commit.

**Total deviations:** 0 auto-fixed. **Impact on plan:** none.

## Issues Encountered

None. The tracer and every Task 2 test passed on the first implementation run; RED failed for the right reasons (missing helpers, missing fixture).

## Known Stubs

None. Known limitation for later plans: after `make_trained_provenance` the V0 registered card is still the `model-card/1.0` SYNTHETIC-TESTED card and `load_model_card` returns `None` for it (a trained-provenance contract may not carry a synthetic card without recorded synthetic runs). V1-V5 cards are valid trained-provenance cards and stay loadable. Plans that need a loadable V0 card in the trained world must build their own.

## Verification

- `cd experiments && pytest tests/test_heldout_world.py -q`: 5 passed (24 s).
- Full experiments suite (conftest touched): **688 passed**, 561 warnings, 14 min 0 s (683 before this plan plus the 5 new tests, no failures, no skips).
- `git status --porcelain data/ experiments/runs/ docs/vision-heldout-report.md`: empty; `data/eval_locks/` still absent. No `src/ai` file touched, so the `src/ai` suite was not run.
- Acceptance greps: `def build_heldout_world` 1, `def make_trained_provenance` 1, `def real_dirs_unchanged` 1, `heldout_world_template` 3 in conftest.

## Threat Model

T-16-17 (real lock reached): world and template point every `WSI_*` dir at tmp; guard anchored to `__file__`. T-16-18 (fixture mistaken for evidence): relabel is tmp-only, docstring-labelled, refuses a world inside the checkout. T-16-19 (git argument injection): fixed argv lists, no shell. No new threat surface beyond the plan's register.

## Next Phase Readiness

Wave 0 world ready for the Phase 16 CLI tests. EVV-01 stays Pending in REQUIREMENTS.md until the later plans that declare it have summaries.

## Self-Check: PASSED

- FOUND: experiments/tests/heldout_world.py, experiments/tests/test_heldout_world.py, experiments/tests/conftest.py
- FOUND commits: 5d1a1fe, 6d26434, 4552537
- Plan verification re-run: 5 passed; full experiments suite 688 passed.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
