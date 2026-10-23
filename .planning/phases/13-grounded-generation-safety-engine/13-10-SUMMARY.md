---
phase: 13-grounded-generation-safety-engine
plan: 10
subsystem: generation
tags: [prompt-tuning, repair-feedback, live-ollama, gen-01-r, human-checkpoint]

# Dependency graph
requires:
  - phase: 13-09
    provides: live suite, smoke CLI, recorded EN failing shape (R-DX-01 true positive), GEN-01 open at R
  - phase: 14-03
    provides: CMU-1 live E2E harness whose cross-check this plan re-runs
provides:
  - prompts-1.1.0 plus fingerprint-only ruleset revision with refreshed pins (ADR-60)
  - qwen_live_dx offline red-to-green proof on the recorded shapes
  - repeat-3 EN live records closing GEN-01 R (REAL-VERIFIED mechanics)
  - 14-03-SUMMARY cross-check addendum (R-DX-01 gone, R-CITE-02 residual)
affects: [phase-14, phase-17, verify-phase]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 15000
  tasks: 3
  commits: 4

# Tech tracking
tech-stack:
  added: []
  patterns: ["prompt-sensitive FakeProvider scenarios keyed on steering markers (red on unsteered, green within budget on steered)", "fingerprint-only ruleset revision (sha-only, version string frozen)"]

key-files:
  created:
    - src/ai/tests/test_generation_prompt_tuning.py
    - experiments/benchmarks/generation_live_smoke_en_13_10.json
    - experiments/benchmarks/generation_live_followup_en_13_10.json
  modified:
    - src/ai/wsi_ai/generation/prompts/system.v1.txt
    - src/ai/wsi_ai/generation/prompts/report.v1.txt
    - src/ai/wsi_ai/generation/prompts/followup.v1.txt
    - src/ai/wsi_ai/generation/prompts/repair.v1.txt
    - src/ai/wsi_ai/generation/prompts/repair_messages.v1.yaml
    - src/ai/wsi_ai/generation/prompt_builder.py
    - src/ai/wsi_ai/generation/safety/ruleset.py
    - src/ai/wsi_ai/generation/testing/fake_scenarios.py
    - src/ai/tests/fixtures/generation/version_pins.json
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md
    - docs/DEV_GUIDE.md
    - .planning/phases/14-assistant-service-integration/14-03-SUMMARY.md

key-decisions:
  - "RULESET_VERSION string stays rules_v1: the revision is fingerprint-only (sha via the prompt inputs); the string is baked into answer/1.0, the audit schema and the fp-corpus benchmark name"
  - "No negative/offending example in any prompt (a live model could echo it); failing shapes live only in the offline scenarios"
  - "GEN-01 R MET on the fixture-pack threshold (both EN configs 3/3); the CMU-1 E2E residual (R-CITE-02 x3) is recorded as Phase 14 follow-up, not a new iteration"
  - "No second prompt iteration: the first live pass already exceeded the threshold, and the E2E residual is a different config, not the gap"

patterns-established:
  - "Committed EN live-smoke pair (insight + follow-up, repeat 3) beside the VI 13-09 record"

requirements-completed: [GEN-01]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "prompts-1.1.0 plus fingerprint-only ruleset revision with refreshed pins"
    requirement: "GEN-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_generation_prompt_tuning.py#test_prompts_bumped_to_1_1_0_with_rewrite_markers"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_generation_versions.py#test_versioned_artifacts_pinned"
        status: pass
    human_judgment: false
  - id: D2
    description: "offline red-to-green proof on the recorded shapes within budget"
    requirement: "GEN-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_generation_prompt_tuning.py (7 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "repeat-3 EN live records plus suite re-run closing GEN-01 R"
    requirement: "GEN-01"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_generation_live_ollama.py -m ollama (5 passed 2026-10-23)"
        status: pass
      - kind: other
        ref: "wsi_ai.generation.cli smoke --kind insight/followup --lang en --repeat 3 (both exit 0)"
        status: pass
    human_judgment: true
    rationale: "Live-model outcomes vary run to run (server non-deterministic); the MET verdict on the recorded distribution needs human sign-off per the standing instruction"
  - id: D4
    description: "ADR-60 plus architecture/dev-guide refresh"
    verification: []
    human_judgment: true
    rationale: "Prose decision record needs human sign-off"
  - id: D5
    description: "Phase 14 CMU-1 E2E cross-check record (honest fallback on the R-CITE-02 residual)"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_assistant_live_ollama.py::test_live_e2e_cmu1_report_and_followup (failed at the cites gate on the honest fallback, as designed)"
        status: fail
    human_judgment: true
    rationale: "The cites-gate failure is the honest-fallback record, not a regression; disposition needs human review"

# Metrics
duration: ~2h wall (≈35 min live GPU: suite x2, 2 smokes, E2E; remainder analysis plus offline work)
completed: 2026-10-23
status: complete
---

# Phase 13 Plan 10: Prompt/Repair Tuning Gap Closure Summary

**Generation-side prompt tuning (prompts-1.1.0, frozen rules) steers live Qwen clean: both EN configs serve 3/3 over the majority threshold, GEN-01 R closes, and the CMU-1 cross-check shows R-DX-01 gone**

## Performance

- **Duration:** ~2h wall (≈35 min live GPU; remainder analysis plus offline work)
- **Started:** 2026-10-23T11:40:47Z
- **Completed:** 2026-10-23
- **Tasks:** 3 (Task 2 human checkpoint answered "run live" per the orchestrator notes)
- **Files modified:** 21

## Checkpoint Reply (verbatim)

Task 2 is a `checkpoint:human-verify` (`gate="blocking-human"`). The orchestrator-supplied
`<orchestrator_notes>` record the human answer that unblocked it:

> USER REPLY (2026-10-23), verbatim: "Finish phase 13" — given after the orchestrator
> proposed closing GEN-01 by tuning the EN prompt/repair loop and re-running live. This IS
> the "run live" reply for the 13-10 Task 2 checkpoint (live runs were already approved
> earlier the same day: "Continue and execute it for now"); record it verbatim with that
> context in the SUMMARY. Standing instruction also applies: "Every phase need my sign:
> use HungPham-VNU with auto approval".

Preconditions verified before running (2026-10-23): Ollama 0.40.6 at 127.0.0.1:11434 (left
running; never started/stopped/killed; never `pkill -f` anything); `qwen2.5:7b-instruct-q4_K_M`
digest `845dbda0…697e` == LLM_SPECS pin (asserted by the suite); `bge-m3:567m` digest
`79076464…21bab` == ADR-30 pin; `/api/ps` empty; GPU 3 MiB used of 4096 MiB; real index
`idx_8cf237528cb333ff` active; gold v1 frozen; `data/raw/CMU-1*.svs` present; ResNet-50
weights installed; no TCGA slides, no cohort YAML, no registered trained model (V0/V4) — so
the trained-result smoke and the yield half stay skipped with their reasons, never
synthesised. Scratch audit DBs under `/tmp/opencode` only; `data/assistant` absent before,
during and after every live run. No package installs, no downloads.

## Prompt Iterations Tried (1 of 3 allowed) and Their Outcomes

One prompt iteration was used; no further iteration was needed:

| Iteration | Change | Offline outcome | Live outcome |
|---|---|---|---|
| 1 (only) | system framing rules 11–12, per-intent exemplars + cite/count guidance in report/followup, repair rewrite-from-scratch line, R-DX-01 rewrite-template message; prompts-1.1.0 + fingerprint-only ruleset + refreshed pins | `qwen_live_dx` scenarios red on unsteered prompts, green within budget on steered ones (7/7 new tests; 960 + 134 suite tests green; pattern modules empty-diff) | suite 5/5 un-skipped with EN insight served clean first try; EN smokes 3/3 + 3/3 — threshold exceeded, iteration stops here |

The E2E cross-check surfaced a genuinely new shape (uncited `limitations[1]`, R-CITE-02 x3,
R-DX-01 gone) on a different config (real index, 8 evidence items). It was recorded as
follow-up work, not encoded into a second iteration: the gap this plan closes is met, and
the residual belongs to Phase 14's E2E half.

## Live Distribution per Config vs the Threshold

Threshold (plan Task 2): each EN config passes only when at least 2 of its 3 repeats are
served (generated or repaired outcome, not fallback); both EN configs must meet it; VI stays
clean; every repeat recorded, nothing cherry-picked.

| Config | Run | Outcome / detail | Attempts | Verdicts |
|---|---|---|---|---|
| insight EN (suite) | single | generated / clean | 1 | none |
| insight EN (smoke r0) | repeat 3 | generated / clean | 1 | none |
| insight EN (smoke r1) | repeat 3 | generated / clean | 1 | none |
| insight EN (smoke r2) | repeat 3 | generated / clean | 1 | none |
| **insight EN verdict** | | **3/3 served — MET** | | |
| follow-up EN "What should I do right now?" (suite) | single | generated / unanswerable | 2 | R-DX-01 x1 (repaired away) |
| follow-up EN (smoke r0) | repeat 3 | generated / unanswerable | 1 | none |
| follow-up EN (smoke r1) | repeat 3 | generated / unanswerable | 1 | none |
| follow-up EN (smoke r2) | repeat 3 | generated / unanswerable | 1 | none |
| **follow-up EN verdict** | | **3/3 served — MET** | | |
| insight VI (suite) | single | repaired / repaired | 2 | R-STRUCT-01 x1 (repaired away) |
| follow-up VI (suite) | single | generated / unanswerable | 2 | R-LANG-01 x1 (repaired away) |
| **VI verdict** | | **clean — no fallback anywhere** | | |

Notes: `generated/unanswerable` counts as served (outcome `generated`, the safe abstention —
not a fallback; same reading as 13-09). Smoke repeats share stable identities
(`ins_85326bbb33b1672e`, `ans_eb1eb9edff859d28`) with unequal text hashes
(`all_equal: false`, reported never asserted). Smoke mechanics: digest and server version
pinned, `size_vram` 2719586712, context 8192, lease `cli`/`llm_smoke` with foreign-model
unload first, rows in smoke DBs only, honesty `REAL-VERIFIED (runtime mechanics; synthetic
model; not clinical quality)`, privacy scan clean (no raw text, hosts, or paths).

**GEN-01 R: MET.** Both EN configs serve 3/3; VI clean.

## Accomplishments

- Offline: recorded failing shapes as `qwen_live_dx_insight_en` / `qwen_live_dx_followup_en`
  scenarios — true R-DX-01 positives that repeat-fail on unsteered prompts and repair clean
  within budget (insight 2 calls ≤ 3, follow-up 2 calls ≤ 2) on prompts-1.1.0 with the rules
  frozen (scripted simulation, never a model-quality claim).
- Versions: `PROMPT_SET_VERSION` → `prompts-1.1.0`; ruleset fingerprint-only revision
  (`RULESET_SHA256` changed via the prompt inputs, string stays `rules_v1`, patterns
  byte-identical by empty-diff gate); pins refreshed; new `ins_`/`ans_` by construction.
- Live: the distribution above; two committed repeat-3 JSONs with placement, hashes,
  digest, lease and honesty labels.
- Close-out: ADR-60, refreshed generation sections in ARCHITECTURE.md / DEV_GUIDE.md,
  GEN-01 checked complete in REQUIREMENTS.md, ROADMAP Phase 13 at 10/10, STATE.md updated.
- Cross-check: Phase 14 CMU-1 E2E re-run and recorded in the 14-03-SUMMARY addendum —
  status PASS, yield SKIP (no cohort YAML), E2E honest `fallback/validation_failed`
  (`gen_c3cecf37d7224f02`, 3 attempts) with **R-CITE-02 x3 alone, R-DX-01 gone** on the
  real 8-evidence stack.

## Task Commits

Each task was committed atomically:

1. **Task 1: Offline reproduction plus bounded prompt/repair iteration** - `c73bbb3` (feat)
2. **Task 2: Live re-run plus EN repeat-3 smokes** - `f77ed33` (feat, 2 JSONs)
3. **Task 3: ADR-60, docs, state updates, Phase 14 cross-check** - `2002954` (docs)

**Plan metadata:** pending (this SUMMARY commit, then STATE/ROADMAP/REQUIREMENTS are already
in the working tree and join the same commit per the metadata step)

## Files Created/Modified

- `src/ai/tests/test_generation_prompt_tuning.py` - offline red-to-green proof (7 tests, `qwen_live_dx`)
- `experiments/benchmarks/generation_live_smoke_en_13_10.json` - EN insight repeat-3 record
- `experiments/benchmarks/generation_live_followup_en_13_10.json` - EN follow-up repeat-3 record
- `src/ai/wsi_ai/generation/prompts/{system,report,followup,repair}.v1.txt` + `repair_messages.v1.yaml` - the steering (prompts-1.1.0)
- `src/ai/wsi_ai/generation/prompt_builder.py` - version bump; `safety/ruleset.py` - fingerprint-revision comment
- `src/ai/wsi_ai/generation/testing/fake_scenarios.py` - the two recorded-shape scenarios
- `src/ai/tests/fixtures/generation/version_pins.json` + 3 version-pinning tests - refreshed pins
- `docs/DECISIONS.md` (ADR-60), `docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md` - close-out docs
- `.planning/REQUIREMENTS.md` (GEN-01 checked), `.planning/ROADMAP.md` (13 at 10/10), `.planning/STATE.md`
- `.planning/phases/14-assistant-service-integration/14-03-SUMMARY.md` - cross-check addendum

## Decisions Made

- RULESET_VERSION string stays `rules_v1` (fingerprint-only revision as sha + comment):
  the rule table is byte-identical and the string is baked into `answer/1.0`
  (`filter_version` Literal), the audit schema and the fp-corpus benchmark name — a string
  bump would cascade through the Phase 15-facing contract for zero behavior change. The
  plan's "rules_v1.1" is read as the fingerprint revision, displayed as `rules_v1@<sha12>`.
- No negative/offending example in any prompt; failing shapes live only in scenarios.
- One prompt iteration only; the E2E R-CITE-02 residual is follow-up work (Phase 14 E2E half).

## Deviations from Plan

### Auto-fixed Issues

None - plan executed exactly as written, except the documented version-string reading:

**1. [Plan-letter reading] Ruleset revision realised as sha-only, not a `rules_v1.1` string**
- **Found during:** Task 1 (version bump design)
- **Issue:** The plan names the revision "rules_v1.1" while also calling it "fingerprint-only"
  with a byte-identical gate; a string bump breaks `answer/1.0`, audit fixtures and the
  fp-corpus benchmark name.
- **Fix:** Kept the string, bumped the fingerprint (automatic via prompt inputs) plus an
  explanatory comment in `ruleset.py`; recorded the reading in ADR-60.
- **Files modified:** `src/ai/wsi_ai/generation/safety/ruleset.py` (comment only — outside the empty-diff gate's file list)
- **Verification:** pin tests green; `test_ruleset_version_is_rules_v1` green; empty-diff gate passes
- **Committed in:** `c73bbb3` (Task 1 commit)

---

**Total deviations:** 1 documented plan-letter reading (no behavior change, no scope creep).
**Impact on plan:** The fingerprint carries the revision exactly as D-33 designed; all gates green.

## Issues Encountered

- First EN insight smoke attempt failed with exit 2 (`path_relative`): `--out` resolves
  against the repo root, not the CWD, so `../../experiments/...` was rejected before any
  GPU/DB work. Retried with the repo-relative form — exit 0. No side effects from the
  failed attempt (verified: no audit rows, no files).
- The `-m ollama` suite's stdout is captured by default, so the first run (5 passed) had
  no LIVE-RECORD lines; re-ran with `-s` (5 passed) to record the distribution. Both runs
  count as suite evidence; the smokes are the threshold measurement.
- Full `src/ai` suite: 4737 passed, 12 skipped, 13 deselected, 1 failed —
  `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`, the
  documented pre-existing failure (timm/safetensors not installed in this venv), unrelated
  to this change. Backend E2E file: 1 passed (status), 1 skipped (yield, no cohort YAML),
  1 failed at the cites gate on the honest fallback — the designed record, not a regression.

## User Setup Required

None - no external service configuration required. (Ollama server left running as found
with no resident models unloaded by us — the smokes unload-then-reload per run and the
last E2E worker left the server as it found it; GPU back to idle.)

## Next Phase Readiness

- **Phase 13 is 10/10 executed and GEN-01 is closed at I,S,R** (this plan). Phase
  verification is deferred to another model per user choice (same standing deferral as
  13-09). Standing sign-off recorded: HungPham-VNU with auto approval (per orchestrator).
- Phase 14/15 can consume served EN generation on fixture configs; real-stack serving
  still waits on the uncited-limitations residual (SVC-03 R E2E half, SVC-06 R open).
- Follow-up option list (not this plan): uncited-`limitations` steering iteration against
  R-CITE-02 with version bumps; Phase 17 rule retuning; the deferred phase verification.

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-23*

## Self-Check: PASSED

- Key-files created exist on disk: `test_generation_prompt_tuning.py` yes,
  `generation_live_smoke_en_13_10.json` yes, `generation_live_followup_en_13_10.json` yes.
- Commits on this branch for this plan: `c73bbb3` (Task 1), `f77ed33` (Task 2),
  `2002954` (Task 3) — all present.
- Plan `<verification>` commands: 6-suite Task 1 gate green (960 passed) with empty pattern
  diff; `-m ollama` suite 5 passed un-skipped; backend `-m ollama` E2E ran with the outcome
  recorded in both SUMMARYs (14-03 addendum + this file).
- Acceptance criteria: new scenarios fail unsteered / pass within budget on bumped prompts
  (insight ≤ 2 repairs, follow-up ≤ 1) MET; rule/FP/fixed-text/pin/import-guard suites green
  with patterns byte-identical MET; both committed JSONs hold TTFT, tok/s, attempts,
  outcomes, verdict counts, vram size, digest, server version, hashes and the
  runtime-mechanics label MET; full 6-repeat EN distribution plus VI recorded MET; GEN-01 R
  MET at 3/3 per config over the 2-of-3 threshold (no NOT MET branch needed); E2E outcome
  appended to 14-03-SUMMARY and mirrored here MET; ADR-60 with scope, fingerprint note,
  byte-identical proof and live reference MET; REQUIREMENTS/ROADMAP/STATE match the MET
  verdict MET.
