---
phase: 18-hardening-packaging-final-documentation
verified: 2026-10-30T01:45:00Z
status: human_needed
score: 6/6 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification:
  previous_status: gaps_found
  previous_score: 5/6
  previous_commit: 7b87f26
  gaps_closed:
    - "SC2: every suite is green (DOC-04 at I,S: all test suites green, counts recorded). Closed by 18-35 (ADR-73 re-pin through the recomputed proof), 18-37 (re-measured record, 0 failed), 18-38 (final --check equals the record on clean 5e786ea)."
    - "SC2: DEV_GUIDE and ADR-71 match the code on the R-32 claim (code review CR-01). Closed by 18-36 (live test-mode step in run_demo.sh plus truthful two-layer wording)."
  gaps_remaining: []
  regressions: []
human_verification:
  - test: "U-9: review docs/v1-report.md (Vietnamese) for content accuracy and any supervisor format requirement"
    expected: "The user replies approved, changes: ..., or later. The report checker and the docs tests are re-run after any change."
    why_human: "Content accuracy and supervisor format cannot be checked programmatically. It is the final sign-off of DOC-03 (the I level does not need it). The user answered 'later' on 2026-10-29."
  - test: "End-of-phase demo rehearsal (report section 16, bash scripts/run_demo.sh), including paper question 1 step 8 where the R-STAGE-01 safety fallback is shown as the guardrail working as designed"
    expected: "The demo runs start to finish on this machine; the launcher prints 'no test double reported' at step [5]; the outcome is recorded in a SUMMARY (report section 17.3), not in the report."
    why_human: "Needs a human at the live app, the GPU and the local Ollama. The user answered 'later' on 2026-10-29. The automated demo_smoke_v1.json record (20 of 20 checks ok, runtime mechanics only) and the new launcher guard tests (stub API) are not a substitute. The three switches that leave no mark in the status (see TODO) can only be ruled out by a person looking at the running app."
---

# Phase 18: Hardening, packaging & final documentation Verification Report (re-verification)

**Phase Goal:** The application can be reproduced from a clean checkout on this class of machine. Its measured bottlenecks are addressed, its documentation matches the code, and a Vietnamese final report presents what was achieved against the paper with honest levels and limitations. As narrowed by the user-approved de-scope of 2026-10-28: criterion 1 is met as a documented manual clean setup at I; the scripted reproduction (R), profiling and performance fixes and the lint clean-up are DEFERRED; the ruff gate is non-gating; DOC-01 closes at I.
**Verified:** 2026-10-30
**Status:** human_needed
**Re-verification:** Yes, after gap closure (previous status gaps_found, 5/6, commit 7b87f26)

## Summary

Both gaps of the first verification are closed in the code and the records, and I found no new blocker. Status is `human_needed`, not `passed`, for one reason only: two human items that the user deferred ("later", 2026-10-29) are still open, and the decision tree makes any open human item decisive. No code gap remains.

- **Gap 1 (DOC-04, suites not green): closed.** The record `docs/test-counts.json` now holds 0 failed and 0 errors for all seven gating suites. The two experiments split-pin tests pass through `cv_common.rederived_original_split_sha`, which recomputes the original split sha from the re-derived file; the pins were not loosened to a bare sha and nothing was skipped or deselected to get the green. ADR-73 records the user decision.
- **Gap 2 (CR-01, R-32 overclaim): closed.** `scripts/run_demo.sh` now has a live step [5] (`demo_smoke.py guard`) after `/api/health`; the documents describe two layers and name the switches the live status cannot see.

Levels reached (nothing rounded up):

| Requirement | Target | Reached | Basis |
|-------------|--------|---------|-------|
| DOC-01 | I (de-scoped from R) | **I** | scripts, constraints file, doctor, documented manual clean setup (DEV_GUIDE section 14), release check ok. **R not reached.** A clean-venv install from the constraints file is unproven (the optional 18-01 fresh-venv bootstrap was skipped by the user; ADR-71 says so). |
| DOC-02 | I | **I** | 21 docs-consistency tests pass; R-32 wording now matches the code |
| DOC-03 | I | **I**; final sign-off pending U-9 | checker with `--verify-origins` exit 0; demo smoke record 20/20 ok |
| DOC-04 | I,S | **I,S** | all gating suites 0 failed in the record; `--check` reproduced the record on a clean commit; ruff gate non-gating per the de-scope |
| UI-05 (Phase 15, not a Phase 18 requirement) | R | **BLOCKED (U-6)** | no native Vietnamese medical reviewer; stated in the report |

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | SC1 (at I, per de-scope): a documented manual clean setup reaches a working app with the registered model, the active index and a digest-verified LLM; every step is scripted or documented. | VERIFIED (at I) | Unchanged from the first verification (regression check: `scripts/bootstrap.sh`, `scripts/run_demo.sh`, `doctor.py`, `freeze_constraints.py`, constraints file, DEV_GUIDE section 14 present; no file of these changed except `run_demo.sh`, which only gained step [5]). `bash scripts/run_demo.sh --dry-run --no-build` ran by this verifier: exit 0, prints steps [1] doctor, [2] build skipped, [3] ports, [4] start, [5] guard, [6] ready. R is not claimed; clean-venv install unproven and documented as such. |
| 2 | SC2a: ARCHITECTURE, DECISIONS (ADR-25+), DEV_GUIDE, TODO, AGENTS and README match the code. | VERIFIED | `tests/test_docs_consistency.py`: 21 passed, 0 skipped (run by this verifier, `-rs`, no SKIP line). ADR-71 and DEV_GUIDE sections 3, 9, 10, 15 were checked against code: DEV_GUIDE section 3 says the doctor "never opens `src/backend/.env`" and that run_demo.sh adds a live layer (matches `doctor.py` and `run_demo.sh:211-216`); the overclaim phrase "can never show a fake as real" no longer occurs in `docs/`, `README.md` or `AGENTS.md` (grep). The six switch names in the doc match `committed_json.active_test_doubles`. ADR-73 present (line 3227), after ADR-72 and before the undecided list. |
| 3 | SC2b: test counts are updated. | VERIFIED | `docs/test-counts.json` (9 suites): wsi_ai 5529/5515, backend 940/927, experiments 1129/1127, vitest 602/602, tsc 1/1, vite_build 1/1, playwright 33/33, plus two ruff entries. The `count:` markers equal the record (`test_quoted_test_counts_match_record` is inside the 21 passing tests). |
| 4 | SC2c: every suite is green. | VERIFIED (at I,S) | Record: every gating suite `failed: 0, errors: 0` (read by this verifier from the JSON). `experiments` went from 1121/1117 with 2 failed to 1129/1127 with 0 failed. The ruff entries (`ruff_gate`, `ruff_backend_ruleset`, `failed: 1` each) are non-gating by the 2026-10-28 de-scope and recorded as such. `/home/khangpt4/.cache/gsd-pytest-tmp/18-38/check.out` holds `{"checked": 9, "drifted": []}` and `check.err` the nine `running <suite>` lines; the run was on clean commit 5e786ea, and `git diff 5e786ea HEAD` touches only four `.planning` files (ROADMAP, STATE, 18-38-SUMMARY, 18-REVIEW), so the code and docs verified are the ones `--check` ran on. Not re-run by this verifier (full suites, about 95 min, forbidden). Limits stated in 18-38: `--check` compares collected and passed only; zero failures rests on the committed record plus that equality. |
| 5 | SC3: `docs/v1-report.md` (Vietnamese) holds the paper-vs-ours table, honesty levels, deviations P1-P11, limitations and the demo script. | VERIFIED | `experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` run by this verifier: exit 0, `"ok": true`, checks sources, requirements, forbidden, acknowledgement, verify_origins, `"issues": []`. The report was edited in 18-37 (section 15 now states the measured state); the checker passes on the edited file. Content accuracy is the U-9 human item. |
| 6 | DOC-01 exit items kept after the de-scope hold: release check, frozen tree, identities. | VERIFIED | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` run by this verifier: exit 0, `"ok": true`, `"issues": []`, `frozen_tree_sha256` 8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec. No frozen-pattern file changed in the gap plans (ADR-73 states it and the frozen sha is unchanged). |

**Score:** 6/6 truths verified (0 present, behavior-unverified)

### Gap closure, checked against the code (not the summaries)

**Gap 1.**
- `experiments/tests/test_evaluate_test.py::test_real_heldout_plan_is_pinned` still asserts `plan["cv_split_sha256"] == resolved == frozen["cv_split_sha256"]`. `resolved` comes from `split_rederivation_staging.resolve_split_pin`: the pin itself when the on-disk sha equals it, otherwise `cv_common.rederived_original_split_sha`. That function (read at `experiments/cv_common.py:806-856`) returns None without a record, raises `CliError` (exit 3) when the record fails the proof, and accepts only if putting the original provenance values back reproduces `original_split_sha256` byte for byte. A split with different membership therefore cannot pass. The plan pin and the frozen set were not edited.
- `test_ablation.py` keeps the config-literal pins (now the re-derived shas) and adds `test_real_ablation_split_pins_are_proven_rederivations`, which proves both mappings, that the original cv sha equals `eval_protocol.yaml` `amendments[0].cv_split_sha256`, and that `"0" * 64` resolves to None. It skips (explicit reason) only when the git-ignored record is absent.
- The staging helper only reads `data/splits/<task>` and refuses a destination inside `data/` before copying.
- Honest note: `rederived_original_split_sha` and its proof existed since c5cb694; the two tests were the last consumers still comparing raw shas. This is a user-decided re-pin (ADR-73), not a weakened assertion.
- Not re-run by this verifier: the two experiments tests read the git-ignored `data/splits` tree (read-only staging). Their pass rests on the 18-37 experiments run (1127 passed, 0 failed) and the 18-38 `--check` (collected and passed equal).

**Gap 2.**
- `scripts/run_demo.sh:211-216`: after the `/api/health` loop, `if ! "$VENV_PY" "$DEMO_SMOKE" guard --base-url "$API_URL" >/dev/null; then die ...`. `if !` catches every non-zero status; `die` exits and the `EXIT` trap runs `cleanup`, which stops both process groups (UI then API, TERM then KILL). Stdout is discarded, stderr carries names only.
- `demo_smoke.py guard` (`_cmd_guard`, `_guard_real_app`, `active_doubles`): waits for health, reads `assistant-status/1`, raises `status_unavailable` when the status cannot be read, raises `test_double_active` with switch names (never values) when `test_mode` flags, a synthetic index, a `fake` LLM provider or a client-environment switch are active. The guard is dispatched before the repository root is resolved and writes no record.
- Tests: `tests/test_demo_smoke.py -k guard` run by this verifier: 21 passed. The five end-to-end launcher tests (`test_setup_scripts.py`) were not re-run (they start a stub server; not on the cheap-check list); the 18-36 record is 126 passed across both files.
- The dry run prints the new step [5] (checked).

### Deferred Items

The nine `status: superseded` plans (18-15, 18-16, 18-17, 18-18, 18-19, 18-22, 18-23, 18-31, 18-33) are the user's de-scope of 2026-10-28 and are not counted as missing. They are recorded as v2 items in the documents.

| # | Item | Where recorded | Effect |
|---|------|----------------|--------|
| 1 | Scripted clean-checkout reproduction (R); DOC-01 at R | 18-15, 18-16, 18-31; ROADMAP de-scope note; REQUIREMENTS DOC-01 note | DOC-01 closes at I |
| 2 | Profiling and performance fixes (D-10) | 18-22, 18-23 | no performance fix made; ADR-72 says so |
| 3 | Lint clean-up and the gold.py U-7 decision | 18-17, 18-18, 18-19, 18-33 | ruff gate recorded non-gating |

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `scripts/run_demo.sh` | doctor-gated launcher plus live guard step | VERIFIED | step [5] present, fail closed, wired to `demo_smoke.py guard` |
| `src/backend/scripts/demo_smoke.py` | `guard` subcommand | VERIFIED | substantive (`_cmd_guard`, `_guard_real_app`), wired (parser, dispatch, launcher), 21 guard tests pass |
| `experiments/tests/split_rederivation_staging.py` | pin resolution and read-only staging helper | VERIFIED | imported by `test_evaluate_test.py` and `test_ablation.py`; not collected as a test module |
| `docs/test-counts.json` | measured record | VERIFIED | 9 suites, 0 failed in every gating suite |
| `docs/DECISIONS.md` ADR-71, ADR-73 | updated and new decision | VERIFIED | ADR-71 describes both layers; ADR-73 present |
| `docs/DEV_GUIDE.md` sections 3, 9, 10, 15 | two-layer description | VERIFIED | wording matches the code |
| `docs/v1-report.md` | Vietnamese report | VERIFIED | checker exit 0 |
| `experiments/configs/release_v1.yaml` | frozen release manifest | VERIFIED | release check exit 0 |
| Original DOC-01 R outputs (`bottlenecks_v1.json`, `phase18_perf_v1.json`, `api_latency_v1.json`, `inference_e2e_v1.json`, `repro_v1.json`) | n/a | ABSENT by de-scope | not a gap |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `run_demo.sh` | `doctor.py --scope runtime` | step [1], `die` on non-zero | WIRED | shell-environment layer |
| `run_demo.sh` | `demo_smoke.py guard` | step [5] after `/api/health` | WIRED | live layer, fail closed, both groups stopped by the EXIT trap |
| `demo_smoke.py guard` | `GET /api/assistant/status` | `fetch_assistant_status`, schema `assistant-status/1` | WIRED | server always emits `test_mode` (`assistant_status.py:244`, schema default `schemas/assistant.py:364`) |
| `test_evaluate_test.py`, `test_ablation.py` | `cv_common.rederived_original_split_sha` | `resolve_split_pin`, direct calls | WIRED | proof recomputed, no record gives None |
| `docs/*` count markers | `docs/test-counts.json` | `test_quoted_test_counts_match_record` | WIRED | passes |
| `docs/v1-report.md` `[Sxx]` | tracked artefacts / snapshot origins | `check_report_sources.py --verify-origins` | WIRED | exit 0 |
| `release_v1.yaml` | code identities | `wsi_ai.release check` | WIRED | exit 0 |

### Data-Flow Trace (Level 4)

Not applicable: scripts, a test helper, documentation and records. The one dynamic value, the live `test_mode` the guard reads, flows from `Settings` through `assistant_status.py:244` into the served payload; the guard does not read it from a file.

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Report checker with origin verification | `src/backend/.venv/bin/python experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | exit 0, `ok: true`, `issues: []` | PASS |
| Release check | `src/backend/.venv/bin/python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | exit 0, `ok: true`, `issues: []`, frozen sha 8cfad94a... | PASS |
| Docs consistency | `cd src/backend && TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp .venv/bin/python -m pytest -rs -p no:warnings tests/test_docs_consistency.py` | 21 passed | PASS |
| Guard unit tests | same, `tests/test_demo_smoke.py -k guard` | 21 passed, 82 deselected | PASS |
| Launcher dry run | `bash scripts/run_demo.sh --dry-run --no-build` | exit 0, step [5] guard printed | PASS |
| Record green | read `docs/test-counts.json` | gating suites 0 failed, 0 errors | PASS |
| Full-suite `--check` | not re-run (about 95 min, forbidden here) | log `{"checked": 9, "drifted": []}` on clean 5e786ea | SKIP (log evidence only) |
| Two split-pin experiments tests | not run (read the git-ignored data tree) | carried by the 18-37 run and 18-38 `--check` | SKIP |

The working tree was clean after these checks (`git status --porcelain` empty); the dry run wrote nothing.

### Probe Execution

SKIPPED: the phase defines no conventional `scripts/*/tests/probe-*.sh`; the deferred reproduction (the probe-like step) does not exist by de-scope.

### Requirements Coverage

All IDs in the plan frontmatter are DOC-01..DOC-04 and all four appear in `.planning/REQUIREMENTS.md`; none is orphaned. The gap plans declare `requirements-completed`: 18-36 DOC-02, 18-38 DOC-04, 18-35 and 18-37 none.

| Requirement | Source plans | Status | Evidence |
|-------------|--------------|--------|----------|
| DOC-01 | 18-01, 18-03..10, 18-14, 18-20, 18-21, 18-32 (superseded: 18-15..19, 18-22, 18-23, 18-31, 18-33) | SATISFIED AT I; R NOT REACHED | Truths 1 and 6. Profiling, fixes and reproduction deferred; clean-venv install unproven. |
| DOC-02 | 18-24, 18-25, 18-26, 18-28, 18-32, 18-36, 18-02 | SATISFIED AT I | Truth 2; 21 docs tests; CR-01 closed. |
| DOC-03 | 18-11, 18-13, 18-27, 18-29, 18-34, 18-32, 18-37, 18-02 | SATISFIED AT I; sign-off pending U-9 | Truth 5. |
| DOC-04 | 18-03, 18-12, 18-20, 18-30, 18-35, 18-37, 18-38, 18-02 | SATISFIED AT I,S | Truths 3 and 4. |

`.planning/REQUIREMENTS.md` still shows DOC-01..04 as `[ ]` / Pending (line 671 with the de-scope note). Updating the table is the orchestrator's job. Per the memory note on requirement status, DOC-04 and DOC-02 can be marked verified at I and I,S; DOC-03 should wait for U-9 and DOC-01 closes at I only.

### Anti-Patterns Found

No TBD, FIXME or XXX markers were introduced by the gap plans' files (`run_demo.sh`, `demo_smoke.py`, the staging helper, the two test files); the re-review (`18-REVIEW.md`) lists none. Re-review result: 0 critical, 5 warnings, 3 info. None blocks a truth; all are outside the fix scope the user set (CR-01 only), and the carried-over WR/IN findings of the first review stay out of scope by the user's choice.

| File | Finding | Severity | Impact on a must-have |
|------|---------|----------|----------------------|
| `demo_smoke.py:476-491` | WR-01: the guard treats an absent or non-bool `test_mode` as "no double" (fail-open on contract drift). The server always emits `test_mode` today (verified), so the path is latent. | Warning | None now. Hardening is worth doing before the demo is presented. |
| `test_setup_scripts.py` | WR-02 and WR-05: a stub can outlive a killed run; the end-to-end launcher tests skip when port 8000 is busy | Warning | The CR-01 regression tests may not run on a busy machine. |
| `test_ablation.py` | WR-03: the proof test does not tie the proven shas to the split files the pipeline loads; skips without the git-ignored record | Warning | The ablation pin check rests on config literals plus the proof, on this host. |
| `test_split_rederivation.py` | WR-04: the staging-refusal test targets the real `data/` tree | Warning | Test-hygiene only. |
| IN-01..IN-03 | Linux-only `_process_gone`; only guard exit 1 tested through the launcher; SIGINT ignored in a background pytest | Info | None. |
| first-review WR-01..WR-08, IN-01..IN-06 | carried over (bootstrap `--recreate`, `create_app()` metadata, staleness rule, doctor skip exit, tooling) | Warning/Info | Out of scope by the user's choice; none affects a verified truth. |

Advisory, not flagged as coincidental reliance: the green state of the two experiments tests depends on the git-ignored `data/splits/.../split_rederivations.json` record being present. That precondition is declared (ADR-73, the TODO data-tree caveat, the explicit skip reason), so it does not qualify.

### Human Verification Required

#### 1. U-9: review `docs/v1-report.md`

**Test:** Read the Vietnamese report for content accuracy and any supervisor format requirement. Look at the paper-vs-ours table (section 3), P1-P11 (section 13), the limitations (14), the test section (15, now the measured state with 0 failed), the demo script (16) and the blockers and v2 list (17).
**Expected:** "approved", "changes: ..." (docs-only edits, then re-run the checker and the docs tests) or "later".
**Why human:** Content accuracy and supervisor format cannot be checked programmatically. The user answered "later" (2026-10-29). DOC-03 stays at I until this is recorded.

#### 2. End-of-phase demo rehearsal

**Test:** Follow report section 16 and run `bash scripts/run_demo.sh` end to end, including demo step 8 (R-STAGE-01 safety fallback shown as the guardrail working as designed, paper question 1 kept as an honest moment). Confirm step [5] prints "no test double reported".
**Expected:** The demo completes on this machine; the outcome is recorded in a SUMMARY.
**Why human:** It needs the live app, GPU and Ollama and a person watching. The user answered "later" (2026-10-29). The launcher guard is only tested against a stub API; three switches leave no mark in `assistant-status/1` (named in TODO), so a person must confirm the running app shows no test-double banner.

### Gaps Summary

No gaps. The two gaps of the first verification are closed and verified against the code: the experiments split-pin tests resolve through the recomputed proof (ADR-73) and the committed record shows every gating suite at 0 failed; `run_demo.sh` checks what the running API reports and refuses the demo fail-closed, and the documents describe exactly that.

Status is `human_needed` because the user-deferred U-9 report sign-off and the end-of-phase demo rehearsal are still open. They gate the final sign-off of DOC-03 and the demo claim of the goal (a person at the app), not any code. Everything the code and the documents can prove is proven at the levels the user set (DOC-01 I, DOC-02 I, DOC-03 I, DOC-04 I,S).

Not gaps (recorded for completeness): DOC-01 R not reached, profiling, performance fixes and lint (de-scoped); the clean-venv install from the constraints file is unproven (18-01 bootstrap skipped by the user; U-5 keep the venv); UI-05 BLOCKED (U-6, Phase 15's requirement). Per 18-CONTEXT U-6 the milestone cannot be marked complete while UI-05 is BLOCKED. If the user wants to close Phase 18 now, accept the two human items as deferred; they can be recorded as `later` in the UAT file.

---

_Verified: 2026-10-30T01:45:00Z_
_Verifier: Claude (gsd-verifier)_
