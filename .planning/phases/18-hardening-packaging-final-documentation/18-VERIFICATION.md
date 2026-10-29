---
phase: 18-hardening-packaging-final-documentation
verified: 2026-10-29T18:30:00Z
status: gaps_found
score: 5/6 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification: null
gaps:
  - truth: "SC2: every suite is green (DOC-04 at I,S: all test suites green, counts recorded)"
    status: failed
    reason: "docs/test-counts.json records 2 failing tests in the gating `experiments` suite (1121 collected, 1117 passed, 2 failed, 2 skipped). They are test_ablation.py::test_real_ablation_config_is_pinned_and_materialises and test_evaluate_test.py::test_real_heldout_plan_is_pinned. The CV split files were re-derived after the data/ restore (c5cb694), so their sha256 no longer equals the pins in the committed plan and config. The user chose on 2026-10-29 to record this honestly and not to skip, xfail or deselect. The two non-gating ruff entries also record failed=1 each (de-scoped, recorded non-gating)."
    artifacts:
      - path: "docs/test-counts.json"
        issue: "experiments suite: failed=2, gating=true"
      - path: "experiments/tests/test_ablation.py"
        issue: "test_real_ablation_config_is_pinned_and_materialises fails on this host (pin vs re-derived split sha)"
      - path: "experiments/tests/test_evaluate_test.py"
        issue: "test_real_heldout_plan_is_pinned fails on this host (plan cv_split_sha256 vs re-derived split file)"
    missing:
      - "A user decision (recorded in 18-02-SUMMARY as an open follow-up): either re-pin the plan and ablation config to the re-derived split files under a recorded ADR, or restore the original split files. Until then DOC-04 cannot reach all-green."
      - "Alternatively accept the deviation with an `overrides:` entry (see the suggestion below). No override has been applied; the user has recorded the failure but has not accepted it as a deviation."
  - truth: "SC2: DEV_GUIDE and ADR-71 match the code on the R-32 claim 'a demo can never show a fake as real' (code review CR-01)"
    status: partial
    reason: "docs/DEV_GUIDE.md section 3 and ADR-71 say the runtime doctor makes `run_demo.sh` unable to start with test doubles on. The doctor builds Settings(_env_file=None) and reads the shell environment only (src/backend/scripts/doctor.py:429-435, 971-988). The API that run_demo.sh starts reads src/backend/.env (src/backend/app/core/config.py:31). A double set only in that file passes env.test_doubles_off and env.unknown_wsi_keys (the latter only emits an ok with a hint that the file exists), and run_demo.sh never checks the live assistant-status test_mode. Derived from the code paths, not reproduced, because .env files must not be read. The documentation overclaims; the demo-smoke record (20 checks ok) is a separate manual step."
    artifacts:
      - path: "scripts/run_demo.sh"
        issue: "gates only on doctor --scope runtime; no live test_mode check after the API is up"
      - path: "src/backend/scripts/doctor.py"
        issue: "env.test_doubles_off cannot see src/backend/.env"
      - path: "docs/DEV_GUIDE.md"
        issue: "line 124 'so a demo can never show a fake as real' is stronger than the implementation"
    missing:
      - "Either add a live check to run_demo.sh (GET /api/assistant/status test_mode after /api/health is up, stop both groups when a double is reported) or soften the wording in DEV_GUIDE section 3 and ADR-71 to 'when set in the shell environment'."
human_verification:
  - test: "U-9: review docs/v1-report.md (Vietnamese) for content accuracy and any supervisor format requirement"
    expected: "The user replies approved, changes: ..., or later. The report checker and the docs tests are re-run after any change."
    why_human: "Blocks the final sign-off of DOC-03 (the I level does not need it). The user answered 'later' on 2026-10-29."
  - test: "End-of-phase demo rehearsal (report section 16, bash scripts/run_demo.sh), including the paper-question-1 step 8 where the R-STAGE-01 safety fallback is shown as the guardrail working as designed"
    expected: "The demo runs start to finish on this machine; the outcome is recorded in a SUMMARY (report section 17.3), not in the report."
    why_human: "Needs a human at the app, the GPU and the local Ollama. The user answered 'later' on 2026-10-29 and will rehearse before the presentation. The automated demo_smoke_v1.json record (20 of 20 checks ok, runtime mechanics only) exists and is not a substitute."
---

# Phase 18: Hardening, packaging & final documentation Verification Report

**Phase Goal:** The application can be reproduced from a clean checkout on this class of machine. Its measured bottlenecks are addressed, its documentation matches the code, and a Vietnamese final report presents what was achieved against the paper with honest levels and limitations. As narrowed by the user-approved de-scope of 2026-10-28: criterion 1 is met as a documented manual clean setup at I; scripted reproduction (R), profiling and performance fixes and the lint clean-up are DEFERRED; the ruff gate is non-gating; DOC-01 closes at I.
**Verified:** 2026-10-29
**Status:** gaps_found
**Re-verification:** No, initial verification

## Summary

The documentation, packaging and report goals are achieved at the levels the user set. One must-have is FAILED: SC2 requires "every suite is green", and the gating `experiments` suite records 2 failures on this host. The user knows this, decided to record it honestly, and left the follow-up decision open. It is the only blocking gap. Two items wait on human actions the user deferred (U-9 sign-off, demo rehearsal) and are listed as human verification, not as gaps. CR-01 of the code review is real as a documentation overclaim and is recorded as a partial gap with warning weight.

Levels reached (stated plainly, nothing rounded up):

| Requirement | Target | Reached | Basis |
|-------------|--------|---------|-------|
| DOC-01 | I (de-scoped from R) | **I** | scripts, constraints file, doctor, manual clean setup (DEV_GUIDE section 14); release check ok. **R not reached.** A clean-venv install from the constraints file is unproven on this host (optional bootstrap skipped by the user). |
| DOC-02 | I | **I** | 21 docs-consistency tests pass; documents checked directly |
| DOC-03 | I | **I**; final sign-off pending U-9 | checker with `--verify-origins` exit 0; demo smoke record 20/20 ok |
| DOC-04 | I,S | **I, partly met** | counts recorded and `--check` equal to the record, but the record holds 2 experiments failures; ruff gate non-gating |
| UI-05 (Phase 15, not a Phase 18 requirement) | R | **BLOCKED (U-6)** | no native Vietnamese medical reviewer; the report, README and Appendix B say so |

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | SC1 (at I, per de-scope): a documented manual clean setup reaches a working app with the registered model, the active index and a digest-verified LLM. Every step is scripted or documented. | VERIFIED (at I) | `docs/DEV_GUIDE.md` section 14 "Clean setup (manual)" lists Python 3.12, `bootstrap.sh` (with `--dry-run`, `--with-frontend`), the user actions (weights, two Ollama pulls with digests, index build and activate, registration), `doctor.py --scope runtime`, `run_demo.sh`. `scripts/bootstrap.sh`, `scripts/run_demo.sh`, `src/backend/scripts/doctor.py`, `src/backend/scripts/freeze_constraints.py` and `requirements/constraints-linux-py312.txt` (116 lines) exist. ADR-71 and DEV_GUIDE state that no clean-checkout reproduction exists and that the constraints-file install is unproven. |
| 2 | SC2a: ARCHITECTURE, DECISIONS (ADR-25+), DEV_GUIDE, TODO, AGENTS and README match the code. | VERIFIED, with warning (see gap 2 and CR-01) | `test_docs_consistency.py`: 21 passed, 0 skipped (run by this verifier). ARCHITECTURE has 10 sections and the v1.0 title; DEV_GUIDE has 15 sections (14 "Clean setup (manual)", 15 "Troubleshooting"); DECISIONS has ADR-71 (packaging, deployment target), ADR-72 (release freeze), the R-01..R-52 traceability table and the "Previously undecided" list resolved; README has the status table, the honesty legend, acknowledgements and licences; TODO has Phase 19/20 pointers and the U-3/U-4 decisions. One DEV_GUIDE/ADR-71 sentence overclaims the R-32 guard (gap 2). |
| 3 | SC2b: test counts are updated. | VERIFIED | `docs/test-counts.json` (schema `test-counts/1`, 9 suites). `count:` markers in AGENTS.md, DEV_GUIDE and TODO (5515, 901, 1117, 602, 33) equal the record (`test_quoted_test_counts_match_record` is inside the 21 passing tests). The log `18-02-check.out` ends `{"checked": 9, "drifted": []}` (not re-run, as instructed). |
| 4 | SC2c: every suite is green. | FAILED (BLOCKER) | `experiments`: failed=2 (gating). wsi_ai, backend, vitest, tsc, vite_build and Playwright record 0 failures. ruff_gate and ruff_backend_ruleset record failed=1 each and are non-gating by the de-scope. The `--check` exit 0 does not prove green: it compares collected and passed only. |
| 5 | SC3: `docs/v1-report.md` (Vietnamese) holds the paper-vs-ours table, honesty levels, deviations P1-P11, limitations and the demo script. | VERIFIED | `experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` returned exit 0, `ok: true`, checks sources / requirements / forbidden / acknowledgement / verify_origins, `issues: []` (run by this verifier). Headings seen: 3 paper-vs-ours, 13 P1-P11, 14 Giới hạn, 16 Kịch bản demo, plus 12 (reproduction deferred), 15 (tests, including the 2 failures), 17 (blockers), Appendices A-C and the acknowledgement block. The status table lists BLOCKED items. Section 12 says no reproduction result is claimed. |
| 6 | DOC-01 exit items kept after the de-scope hold: release check, frozen tree, identities, invariants. | VERIFIED | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` returned exit 0, `ok: true`, `issues: []`, `frozen_tree_sha256` 8cfad94a... (run by this verifier; Ollama probe only). `release_v1.yaml` records `inference_pipeline_version: 1.1.0` (matches `INFERENCE_PIPELINE_VERSION = "1.1.0"` in `src/ai/wsi_ai/inference/results.py`), `index_id: idx_8cf237528cb333ff`, `test_access_count: 1`. Both pyproject files are at 1.0.0. The 18-01 test counts (268 backend, 178 src/ai, 10 experiments passed) are the SUMMARY's claim; this verifier did not re-run them. The deferred outputs (bottlenecks_v1.json, phase18_perf_v1.json, api_latency_v1.json, inference_e2e_v1.json, repro_v1.json) are absent from `experiments/benchmarks/`, consistent with the de-scope. |

**Score:** 5/6 truths verified (0 present, behavior-unverified)

### Overrides

No override is applied. For gap 1 the failure is recorded honestly, but no one has accepted it as a deviation. If the user wants to accept it, add to this file's frontmatter:

```yaml
overrides:
  - must_have: "SC2: every suite is green (DOC-04)"
    reason: "Two experiments pin tests compare to the original CV split sha; the split files were re-derived after the data/ restore (c5cb694). Recorded honestly in report section 15 and DEV_GUIDE section 11; DOC-04 stays I, partly met."
    accepted_by: "<user>"
    accepted_at: "<ISO timestamp>"
```

This looks like a recorded, deliberate state rather than an oversight, but it is not an alternative implementation that meets the intent, so this verifier does not apply it.

### Deferred Items

The nine `status: superseded` plans (18-15, 18-16, 18-17, 18-18, 18-19, 18-22, 18-23, 18-31, 18-33) are deferred by the 2026-10-28 user de-scope and are not counted as missing work. Their outputs are not present, which matches the de-scope, and the documents say so (ADR-71, ADR-72, DEV_GUIDE section 14, report sections 11, 12 and 17.4). They are not "addressed in a later milestone phase" in the sense of Step 9b: the roadmap names no later phase that owns them. They are recorded as v2 items in the documents.

| # | Item | Where recorded | Effect |
|---|------|----------------|--------|
| 1 | Scripted clean-checkout reproduction (R); DOC-01 at R | 18-15, 18-16, 18-31; ROADMAP de-scope note; REQUIREMENTS DOC-01 note | DOC-01 closes at I |
| 2 | Profiling and performance fixes (D-10) | 18-22, 18-23 | no performance fix made; ADR-72 says so |
| 3 | Lint clean-up and the gold.py U-7 decision | 18-17, 18-18, 18-19, 18-33 | ruff gate recorded non-gating |

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `scripts/bootstrap.sh` | venv + constrained install + doctor, `--dry-run` | VERIFIED | exists, usage and `--dry-run`/`--recreate` present; WR-01 hazard (see warnings) |
| `scripts/run_demo.sh` | doctor-gated launcher, loopback | VERIFIED, with CR-01 and WR-03 | gates on `doctor --scope runtime`; starts uvicorn and `vite preview` |
| `src/backend/scripts/doctor.py` | read-only install/runtime/full check | VERIFIED | 59 KB; 21 backend tests pass per 18-01 (not re-run) |
| `src/backend/scripts/freeze_constraints.py`, `requirements/constraints-linux-py312.txt` | constraints file | VERIFIED | exist; 105 pins per ADR-71 |
| `experiments/configs/release_v1.yaml` | frozen release manifest | VERIFIED | release check exit 0 |
| `docs/ARCHITECTURE.md`, `DEV_GUIDE.md`, `DECISIONS.md`, `PLAN.md`, `TODO.md`, `AGENTS.md`, `README.md` | updated docs | VERIFIED | docs tests 21 passed; section counts checked |
| `docs/v1-report.md` | Vietnamese report | VERIFIED | checker exit 0 |
| `docs/test-counts.json` | count record | VERIFIED as a record; shows failures | 9 suites; experiments failed=2 |
| `experiments/benchmarks/demo_smoke_v1.json` | demo smoke record | VERIFIED | 20 checks, statuses `ok` |
| `experiments/benchmarks/{bottlenecks,phase18_perf,api_latency,inference_e2e,repro}_v1.json` | original DOC-01 R outputs | ABSENT by de-scope | not a gap |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `run_demo.sh` | `doctor.py --scope runtime` | line 123 call, `die` on non-zero | WIRED | gate present; weaker than documented for `.env` (CR-01) |
| `bootstrap.sh` | `doctor.py --scope install` | final step | WIRED | per script header and ADR-71 |
| `docs/*` count markers | `docs/test-counts.json` | `test_quoted_test_counts_match_record` | WIRED | passes |
| `docs/v1-report.md` `[Sxx]` | tracked artefacts / snapshot origins | `check_report_sources.py --verify-origins` | WIRED | exit 0 |
| `release_v1.yaml` | code identities | `wsi_ai.release check` | WIRED | exit 0 |
| `/api/health` `app_version` | package version | `slides.py:_app_version` | WIRED | WR-02: `create_app()` does not use the tolerant helper |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Report checker with origin verification | `src/backend/.venv/bin/python experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | exit 0, `ok: true`, no issues | PASS |
| Docs consistency tests | `cd src/backend && TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp .venv/bin/python -m pytest -q -rs tests/test_docs_consistency.py` | 21 passed, 0 skipped | PASS |
| Release check | `src/backend/.venv/bin/python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | exit 0, `ok: true`, `issues: []` | PASS |
| Full-suite counts | `collect_test_counts.py --check docs/test-counts.json` | NOT re-run (1.5 to 2.5 h; instructed). Log read: `{"checked": 9, "drifted": []}` | SKIP (log evidence only) |
| The two failing experiments tests | not run (they hash split files under data/, which this verifier must not touch) | The record and the report state they fail; the test source compares the plan's `cv_split_sha256` to the live split file | SKIP; failure taken from the record, which `--check` proved equal on 4f6c767 |

### Data-Flow Trace (Level 4)

Not applicable: the phase's artifacts are scripts, a library, documentation and records, not rendered dynamic UI. The one dynamic claim, `/api/health` `app_version` and `data_dir_ok`, flows from package metadata and the registry (`slides.py:18-33`).

### Probe Execution

SKIPPED: the phase defines no conventional `scripts/*/tests/probe-*.sh`, and the deferred reproduction (the probe-like step) does not exist by de-scope.

### Requirements Coverage

All IDs in the plan frontmatter are DOC-01..DOC-04 and all four appear in `.planning/REQUIREMENTS.md`; none is orphaned.

| Requirement | Source plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| DOC-01 | 18-01, 18-03..10, 18-14, 18-20, 18-21, 18-32 (superseded: 18-15..19, 18-22, 18-23, 18-31, 18-33) | Profiled and fixed bottlenecks; reproducible clean-venv setup (R). De-scoped to I. | SATISFIED AT I; R NOT REACHED | Truths 1 and 6. Profiling, fixes and reproduction are deferred. Stated plainly in report section 12, DEV_GUIDE section 14 and ADR-71. |
| DOC-02 | 18-24, 18-25, 18-26, 18-28, 18-32, 18-02 | Docs updated (I) | SATISFIED AT I | Truth 2; 21 docs tests. Warning: R-32 wording (gap 2). |
| DOC-03 | 18-11, 18-13, 18-27, 18-29, 18-34, 18-32, 18-02 | Vietnamese report with paper-vs-ours table, P1-P11, limitations, demo script (I) | SATISFIED AT I; sign-off pending U-9 | Truth 5; checker exit 0; demo smoke 20/20. |
| DOC-04 | 18-03, 18-12, 18-20, 18-30, 18-02 | All suites green, counts recorded (I,S) | PARTLY MET | Counts recorded and verified equal (truth 3); suites not all green (truth 4, gap 1). |

REQUIREMENTS.md still shows DOC-01..04 as `[ ]` / Pending with the de-scope note. Updating that table is the orchestrator's job; DOC-04 must not be marked complete, and DOC-03 should wait for U-9 per 18-02-SUMMARY.

### Anti-Patterns Found

Debt-marker scan (TBD, FIXME, XXX) over the review's Phase 18 files (scripts, `release.py`, `maintenance.py`, `committed_json.py`, `report_sources.py`, the backend scripts, `main.py`, `slides.py`) and the main docs returned no match. No TODO, HACK or PLACEHOLDER in `scripts/*.sh`, `release.py`, `maintenance.py` or `doctor.py`.

Code-review findings (18-REVIEW.md, advisory), weighed against the goal:

| File | Finding | Severity | Impact on a must-have |
|------|---------|----------|----------------------|
| `scripts/run_demo.sh:123`, `doctor.py:429-435` | CR-01: the R-32 test-doubles gate ignores `src/backend/.env`, which the API reads | Warning here (critical in the review) | Confirmed from the code paths. It makes the DEV_GUIDE/ADR-71 claim "a demo can never show a fake as real" an overclaim (gap 2). It does not block a goal truth: the phase goal and SC1 do not depend on that guarantee, and `demo_smoke.py` checks the live `test_mode` separately. |
| `scripts/bootstrap.sh:79-112` | WR-01: `--recreate` deletes the venv that holds the interpreter | Warning | The documented DEV_GUIDE section 14 path does not use `--recreate`; U-5 (keep) was chosen, so it is not hit. |
| `app/main.py:159` | WR-02: `create_app()` raises when `wsi-backend` metadata is missing | Warning | Editable install is the documented path; no must-have affected. |
| `scripts/run_demo.sh:79-82` | WR-03: staleness rule narrower than the doctor's | Warning | A stale `dist` may be served after editing `vite.config.ts` or `index.html`. |
| `doctor.py:499-506` | WR-04: required checks that skip exit 0 | Warning | Latent while `release_v1.yaml` exists (it does). |
| `perf_triage.py`, `benchmark_inference_e2e.py`, `collect_test_counts.py`, WR-05..08 | tooling robustness | Warning | Profiling is deferred; `collect_test_counts.py` has no timeout (WR-08). None affects a verified truth. |
| IN-01..IN-06 | info | Info | none |

None of the review items is a blocker for the de-scoped goal. CR-01 and WR-01..WR-04 are worth fixing or softening before the demo is presented.

### Human Verification Required

#### 1. U-9: review `docs/v1-report.md`

**Test:** Read the Vietnamese report for content accuracy and any supervisor format requirement. Look at the paper-vs-ours table (section 3), P1-P11 (section 13), the limitations (14), the test section (15, which states the 2 failing experiments tests), the demo script (16) and the blockers and v2 list (17).
**Expected:** "approved", "changes: ..." (docs-only edits, then re-run the checker and the docs tests) or "later".
**Why human:** Content accuracy and supervisor format cannot be checked programmatically. The user answered "later" (2026-10-29). DOC-03 stays at I until this is recorded.

#### 2. End-of-phase demo rehearsal

**Test:** Follow report section 16 and run `bash scripts/run_demo.sh` end to end, including demo step 8 (the R-STAGE-01 safety fallback shown as the guardrail working as designed, paper question 1 kept as an honest moment).
**Expected:** The demo completes on this machine; the outcome is recorded in a SUMMARY.
**Why human:** It needs the live app, GPU and Ollama and a person watching. The user answered "later" (2026-10-29). Before it, consider the CR-01 point: confirm in the running app that no test-double banner or `test_mode` is active, since the launcher does not check this.

### Gaps Summary

1. **BLOCKER, DOC-04 / SC2 "every suite is green":** the gating `experiments` suite has 2 recorded failures (`test_real_ablation_config_is_pinned_and_materialises`, `test_real_heldout_plan_is_pinned`), both pin-versus-re-derived-split-sha mismatches after the data/ restore. The record is honest (report section 15, DEV_GUIDE section 11, AGENTS.md, TODO), the counts are right, and `--check` is equal to the record. The suite is still not green, so DOC-04 is I, partly met, and SC2 is not fully true. Closing it needs the user's choice: re-pin under an ADR, restore the original split files, or accept the deviation with an override. Root cause is single and shared by both tests.
2. **WARNING, documentation overclaim (CR-01):** the R-32 "cannot show fakes as real" statement in DEV_GUIDE section 3 and ADR-71 is stronger than the code, because the doctor does not read `src/backend/.env`. Fix the launcher (live `test_mode` check) or soften the wording.

Not gaps (recorded for completeness): DOC-01 R not reached, profiling, performance fixes and lint (all de-scoped by the user); UI-05 BLOCKED (U-6, Phase 15's requirement, stated in the report); U-9 and the demo rehearsal (human verification above); the optional fresh-venv bootstrap skipped by the user (clean-venv install stays unproven and is documented as such); U-5 keep and U-2, U-3, U-4 decided.

Note on the milestone: per 18-CONTEXT U-6, the milestone cannot be marked complete while UI-05 is BLOCKED. Phase 18 itself can close at its own levels once gap 1 is resolved or overridden.

---

_Verified: 2026-10-29T18:30:00Z_
_Verifier: Claude (gsd-verifier)_
