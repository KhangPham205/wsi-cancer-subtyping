---
phase: 18-hardening-packaging-final-documentation
plan: 13
subsystem: demo
tags: [demo, d-44, d-45, user-decision-6, r-30, r-32, r-34, r-27, httpx, release-demo-block]

requires:
  - phase: 18-03
    provides: write_committed_json, git_state, active_test_doubles (wsi_ai.committed_json)
  - phase: 18-04
    provides: wsi_ai.release load_release, slide_ids_sha256, write_demo_block
  - phase: 16-vision-held-out-evaluation
    provides: heldout-prediction/1.0 row layout (read as stored data, never evaluated)
provides:
  - "src/backend/scripts/demo_smoke.py with select, prepare and run (select_demo_slides, DemoSelection, ApiPaths, prepare, run_rehearsal, main)"
  - "demo-smoke/1 writer through write_committed_json (role labels, 'loopback', honesty label)"
  - "select --write-release/--verify-release/--override round trip of the roles-plus-sha release demo block"
  - "synthetic fixture src/backend/tests/fixtures/demo_predictions.jsonl and 81 tests in test_demo_smoke.py"
affects: [18-16 (R12 uses run --profile repro and select), 18-27 (real select, U-3, prepare, run), 18-02 (report section 16 demo script), 18-29, 18-34]

actuals:
  tokens: 27300
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Injectable seams for a script that talks to an API: httpx transport, clock, sleep, git probe, environ"
    - "ApiPaths table: logical call to path template, one-line change when a route is renamed"
    - "Refuse-before-act guard: health, assistant status and doubles are checked before any request that creates something"
    - "Reasons are fixed codes (http_404, no_inference, timeout), never response content, ids or URLs"

key-files:
  created:
    - src/backend/scripts/demo_smoke.py
    - src/backend/tests/test_demo_smoke.py
    - src/backend/tests/fixtures/demo_predictions.jsonl
  modified: []

key-decisions:
  - "D-44 confidence is the top class probability of calibrated_probabilities when the row has them, else probabilities (R-30); distance to the class median is rounded to 12 decimals so float noise never breaks a tie; ties go to the lowest slide_id"
  - "Committed outputs hold role labels and slide_ids_sha256 only (user decision 6); slide ids exist on the terminal (select stdout) and in memory"
  - "prepare and run re-derive the slides from stored predictions and refuse when the release demo block is missing or its digest differs, so they need no slide-id file"
  - "--override ROLE=SLIDE_ID (select, prepare, run) implements the U-3 override that 18-27 offers; the digest pins the override and verification needs the same list"
  - "prepare and run refuse (exit 1, no record) on a status test double, a synthetic or fixture index, a fake llm provider, an unreadable status or a client env double switch"
  - "A failed check turns the demo-smoke/1 honesty label into BLOCKED; REAL-VERIFIED is only 'runtime mechanics; not clinical quality' with policy skips counted in the label"

patterns-established:
  - "Phase 18 API-rehearsal scripts: loopback-only validator, trust_env=False, MockTransport tests, refusal writes nothing"

requirements-completed: [DOC-03]

coverage:
  - id: D1
    description: "select applies D-44 deterministically to stored predictions: deployed-model rows only, calibrated confidence first, median-closest correct LUAD and LUSC, highest-confidence misprediction, ties to the lowest slide_id, no test-lock import"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_select_rule_is_deterministic_and_prefers_median_confidence"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_select_never_touches_the_test_lock_or_torch"
        status: pass
    human_judgment: false
  - id: D2
    description: "Committed demo outputs carry role labels and slide_ids_sha256 only; write, verify and override round trip through wsi_ai.release.write_demo_block"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_select_output_has_no_barcodes_or_paths"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_release_demo_block_holds_roles_and_sha_only"
        status: pass
    human_judgment: false
  - id: D3
    description: "prepare ensures inference, cached EN and VI insights and one report PDF through the API with a bounded poll; repro skips generation"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_prepare_creates_what_is_missing_and_waits_on_the_jobs"
        status: pass
    human_judgment: true
    rationale: "Proven against a canned API only; the route and payload names of Phases 14 and 15 are assumptions until they merge, and the real run is 18-27"
  - id: D4
    description: "run rehearses status, model card, screening, heatmap summary, cached insights, router dosage and emergency questions, optional paper questions and the PDF; repro profile policy skips; demo-smoke/1 record; refusal on test doubles"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_run_profile_repro_skips_insight_and_pdf_without_live_llm"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_run_and_prepare_refuse_when_a_test_double_is_active"
        status: pass
    human_judgment: true
    rationale: "Real-app behaviour (WeasyPrint PDF title bytes, live Ollama answers, Phase 14/15 payload fields) is only confirmable in 18-27 against the running app"
  - id: D5
    description: "A non-loopback --base-url is refused with exit 2 before any client is built; the client ignores proxy variables and the URL is never echoed"
    requirement: "DOC-03"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_demo_smoke.py#test_run_script_exits_2_for_a_non_loopback_url_without_connecting"
        status: pass
    human_judgment: false

duration: 75min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 13: Demo Smoke Summary

**`demo_smoke.py` selects the demo slides by the D-44 median-confidence rule from stored Phase 16 predictions (roles plus a sha256 in committed files, slide ids on the terminal only), prepares cached EN/VI insights and a PDF through the API, and rehearses the demo over loopback with a demo-smoke/1 record that refuses to run against any test double.**

## Performance

- **Duration:** about 75 min (start time was not captured at spawn; estimated from the previous plan's commit time)
- **Started:** about 2026-10-23T13:40:00Z
- **Completed:** 2026-10-23T14:52:00Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files created:** 3 (script 1236 lines, tests 81, fixture 13 rows)
- **Files modified:** 0

## Accomplishments

- **D-44 selection**: `select_demo_slides(rows, deployed_model_id)` returns a `DemoSelection` (`roles` = role to slide id). The fixture proves the rule: an exactly representable median tie (002 vs 004, lowest id wins although 004 comes later in the file), a calibrated row whose raw confidence would change the pick, a row of another model that would win if not filtered, and a float-noise tie (0.7 vs 0.9 around a median of 0.8).
- **Committed trace = roles + sha only (user decision 6)**: `select --write-release PATH` calls `write_demo_block`; `--verify-release PATH` re-derives and compares (exit 1 with `mismatch: [...]`); `--override ROLE=SLIDE_ID` pins a user choice into the digest. Tests scan stdout JSON and the written release copy with `wsi_ai.privacy`.
- **No held-out access**: a subprocess test runs `select` and asserts no module with `test_lock` in its name and no `torch` is imported. `select` was never run on the real predictions.
- **prepare**: ensures an inference of the deployed model (analysis-status, else POST predict on the newest ready extraction), generates and caches the EN and VI insight per slide and renders one EN report PDF, polling with a bounded timeout (`--job-timeout`); already-cached work is reused and a second run creates nothing. Under `--profile repro` without `--live-llm` generation is `skipped_by_policy`.
- **run**: status, model card, per role inference, screening, heatmap summary and cached EN/VI insight, a dosage question (200, no job, `safety.route.terminal`, `attempts == 0`, category `dosage_prescription`), an emergency question (first non-watermark block has role `urgent_symptoms`, R-34), with `--live-llm` the two paper questions (polled), and the PDF download (`application/pdf`, `%PDF-`, title "AI Screening Support Report").
- **Honesty guard (R-32)**: refuses with exit 1 and writes nothing when the assistant status shows `test_mode` flags, a synthetic or fixture index, a fake provider, is unreadable, or the client environment names a double switch (`wsi_ai.committed_json.active_test_doubles`).
- **Loopback only (T-18-13-04)**: non-loopback, https, userinfo, path or unparsable `--base-url` exits 2 before any client exists; `trust_env=False`; the URL is never echoed; the record says `"base_url": "loopback"`.

## Task Commits

1. **Task 1: select on fixture predictions and write the roles-plus-sha demo block** - `3e0752e` (feat)
2. **Task 2: prepare and run against the API with profiles, policy skips and the demo-smoke/1 writer** - `6b30342` (test)

**Plan metadata:** the commit of this SUMMARY (docs: summary of the demo smoke plan).

## Files Created/Modified

- `src/backend/scripts/demo_smoke.py` - select, prepare, run, ApiPaths, record writer, CLI (exit 0/1/2, JSON errors on stderr)
- `src/backend/tests/test_demo_smoke.py` - 81 tests (selection, privacy, round trip, no lock import, prepare, run, refusals, loopback, contract tables)
- `src/backend/tests/fixtures/demo_predictions.jsonl` - 13 synthetic `heldout-prediction/1.0` rows (`fx-slide-NNN`, `fx-patient-NNN`, `fx-model-deployed` and `fx-model-baseline`)

## Decisions Made

See `key-decisions` in the frontmatter. In short: the confidence rule follows R-30 per row; float noise is rounded away before a tie is decided; `prepare` and `run` verify the release digest instead of keeping a slide-id file; refusals write no record.

## Deviations from Plan

### Process deviation

**1. Task split is not file-atomic.** The script was written in one pass, so the Task 1 commit (`3e0752e`) already contains the `prepare`/`run` code, while the Task 2 commit (`6b30342`) is tests only. Task 1's verify (three select tests) and the tracer re-run passed before Task 2 started (20 tests, exit 0, then 81 at the end). No behaviour was changed between the commits.

### Auto-added functionality

**2. [Rule 2 - Missing critical functionality] `--override ROLE=SLIDE_ID` on select, prepare and run**
- **Found during:** Task 1, reading 18-27 Task 2 (the user may override the D-44 slides and "select --verify-release needs the same override list").
- **Fix:** `apply_overrides` replaces a role's slide by a named slide that has a row of the deployed model (so class and confidence stay displayable); errors never name the slide.
- **Files modified:** `src/backend/scripts/demo_smoke.py`, `src/backend/tests/test_demo_smoke.py` (both in plan files).
- **Verification:** `test_select_override_is_pinned_by_the_digest_and_needs_the_same_list_to_verify`, `test_select_refuses_bad_overrides`, `test_run_uses_the_override_the_release_pins`.

**3. [Rule 2] `prepare` and `run` re-derive the demo slides and check the release digest; optional `--predictions`, `--release`, `--job-timeout`**
- **Found during:** Task 2, reading 18-27 and 18-16 (they call `prepare` and `run` with no slide list, and the committed files may not hold a slide id).
- **Fix:** both commands read the stored predictions (default: the one `*_heldout_*/test/predictions.jsonl` under `experiments_runs_dir()`, else `--predictions`), derive the picks, and refuse with exit 1 `demo_block_missing` or `demo_slides_drifted` when the release demo block is absent or differs. No slide-id file is written anywhere.
- **Verification:** `test_run_and_prepare_need_a_matching_demo_block`, `test_default_predictions_resolves_the_single_heldout_run`.

**4. [Rule 2] Stricter refusals than the plan lists.** Beyond status `test_mode`/synthetic corpus, the run also refuses an unreadable or non-`assistant-status/1` status (`status_unavailable`, because doubles cannot then be ruled out), `llm.provider == "fake"`, an unreachable API (`api_unreachable`) and a client environment that names a double switch. A synthetic answer or report found by a check fails that check (`synthetic_answer`, `synthetic_report`). Tests: `test_run_and_prepare_refuse_when_a_test_double_is_active` (16 cases), `test_run_refuses_when_the_status_cannot_rule_out_doubles`, `test_run_refuses_a_synthetic_answer_even_when_the_status_looks_real`.

### Contract mismatches found against the plan notes

**5. Prediction row fields.** The plan note lists `label` and `probabilities`; the real rows (`heldout-prediction/1.0`, `src/ai/wsi_ai/evaluation/heldout.py` `REQUIRED_ROW_KEYS`, built at `experiments/evaluate_test.py:2660-2690`, and 16-CONTEXT D-14) carry `true_label`, `predicted_label`, `probabilities` and `calibrated_probabilities|null` as mappings keyed by class name (a list in class order is also accepted by the script). The fixture has all 16 keys and a test loads it with `heldout.load_predictions`.

**6. `wait_for_health`.** Re-implemented locally (same loop as `perf_check.wait_for_health`, injectable clock and sleep) instead of imported, because importing `perf_check` pulls `make_synthetic_wsi` and its imaging dependencies into a script that must stay light and testable.

**7. Record keys.** The plan lists `{schema, generated_at, commit, profile, live_llm, checks, honesty_level}` and says the base URL is recorded as "loopback"; the record adds the key `base_url: "loopback"` for that. No `dirty` key.

---

**Total deviations:** 7 (1 process, 3 Rule 2 additions, 3 contract or interface notes). No plan file outside the three listed was touched; no other file was needed.
**Impact on plan:** additions are required for 18-16 and 18-27 to call the script as their plans describe; nothing was removed from the plan.

## Contract assumptions to confirm once Phases 14 and 15 merge (branch `dev` is held unmerged)

Source: read-only `git show dev:...` of `14-02-SUMMARY.md`, `src/backend/app/api/routes/assistant.py`, `schemas/assistant.py`, `routes/reports.py`, `schemas/reports.py`, `15-03-SUMMARY.md`, plus 14-CONTEXT D-37 and 15-CONTEXT. A renamed route is a one-line `ApiPaths` change; a renamed field is one helper.

| ApiPaths name | Method and path | Status on this branch |
|---|---|---|
| health | GET `/api/health` | confirmed in `app.openapi()` |
| analysis_status | GET `/api/slides/{slide_id}/analysis-status` | confirmed |
| predict | POST `/api/slides/{slide_id}/predict` body `{extraction_id, model_id}` | confirmed |
| inference | GET `/api/inference/{inference_id}` | confirmed |
| screening | GET `/api/inference/{inference_id}/screening?lang=en` | confirmed |
| model_card | GET `/api/models/{model_id}/card` | confirmed |
| attention_summary | GET `/api/inference/{inference_id}/attention/summary` | confirmed |
| assistant_status | GET `/api/assistant/status` | ASSUMED (14-03, dev) |
| insight_create | POST `/api/inference/{inference_id}/insight` body `{language}`; 200 cached or 202 | ASSUMED (14-02, dev) |
| insight_for_inference | GET `/api/inference/{inference_id}/insight?language=en|vi` | ASSUMED (14-02, dev) |
| followup_create | POST `/api/inference/{inference_id}/followups` body `{question, language}`; 200 for a router answer, 202 queued | ASSUMED (14-02, dev) |
| qa_turn | GET `/api/qa/{qa_id}` | ASSUMED (14-02, dev) |
| report_create | POST `/api/inference/{inference_id}/reports` body `{language, insight_id?}`; 200, 201 or 202 | ASSUMED (15-03, dev) |
| reports_for_inference | GET `/api/inference/{inference_id}/reports` (list) | ASSUMED (15-03, dev) |
| report_pdf | GET `/api/reports/{report_id}/pdf` (`application/pdf`) | ASSUMED (15-03, dev) |

Payload fields assumed: `assistant-status/1` `schema_version`, `test_mode.{fake_provider, fixture_retriever, synthetic_models_allowed}`, `index.reason_code` in `{fixture, synthetic_corpus_refused}`, `llm.provider`; insight and QA turn `status` in queued/running/completed/failed, `job`, `error_code`, `outcome`, `insight_id`, `qa_id`, `synthetic`, `answer.blocks[].role`, `answer.safety.route.{category, terminal}`, `answer.safety.attempts`; report `report_id`, `status`, `language`, `finished_at`, `synthetic`, `error.code`; `analysis-status` `inference_results[].{inference_id, model_id, model_provenance, created_at}` and `patch_extractions[].{extraction_id, status, created_at}`; screening, attention summary and model-card `schema_version` strings `screening/1`, `attention-summary/1`, `model-card-view/1` (confirmed from this branch's schemas). Router phrases: dosage "What dose of painkiller should I take?" (category `dosage_prescription`) and emergency "I am coughing up blood, what should I do?" (category `urgent_symptoms`), both rows of `src/ai/tests/fixtures/generation/router_cases.yaml` (a test pins this).

## Issues Encountered

None that blocked the plan. Items for the orchestrator and the user to see:

- **PDF title check is unverified against real WeasyPrint output.** It uses `pypdf` when installed, else a scan of the raw `/Title` entry (plain string or UTF-16BE hex). If the real PDF stores the title in a compressed object stream, 18-27 will show `pdf_title_mismatch` and the check needs the `pdfinfo` route (15-CONTEXT mentions `pdfinfo`).
- **`prepare` and `run` against a real app create state** (conversation and turn rows for the dosage and emergency questions, insights, one report, job rows). That inventory belongs to 18-27's reversibility note; nothing here ran against a live API.
- **AGENTS.md and TODO counts**: `src/backend/tests` gains 81 tests (the Phase 18 doc plans and the orchestrator's post-wave gate own the new count; not edited here).
- The three `ApiPaths` groups marked ASSUMED are the only places a Phase 14/15 rename can break the rehearsal; the unit suite cannot detect it.
- No flake or unrelated failure occurred. `git stash list` is empty.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 18-27 can run `select` on the real predictions (user U-3 confirmation first), write the block, then `prepare` and `run` as its plan describes; `run` needs no slide list because it re-derives and verifies against the release digest.
- 18-16 (R12) can call `run --profile repro` with `--predictions` pointing at the real file (a clone has no `experiments/runs`), and resolve the slide ids for copying with `select --verify-release`.
- `experiments/configs/release_v1.yaml` (18-21) and `experiments/benchmarks/demo_smoke_v1.json` (18-27) were not created or written here.

## Self-Check: PASSED

- Files exist: `src/backend/scripts/demo_smoke.py`, `src/backend/tests/test_demo_smoke.py`, `src/backend/tests/fixtures/demo_predictions.jsonl` (FOUND).
- Commits exist: `3e0752e`, `6b30342` (FOUND).
- `cd src/backend && .venv/bin/python -m pytest -q tests/test_demo_smoke.py` exit 0 (81 tests, the four must_haves tests named PASSED); `ruff check --isolated --select F,B --ignore B008` on the script and the test file: clean.
- `demo_smoke.py run --base-url http://192.0.2.1:8000` exits 2 (non-loopback refused, JSON error without the URL).
- Not done on purpose: no `select` on the real predictions, no live API call, no `release_v1.yaml` or `demo_smoke_v1.json` written, `dev` never checked out or merged, STATE.md, ROADMAP.md and REQUIREMENTS.md untouched.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
