---
phase: 13-grounded-generation-safety-engine
plan: 09
subsystem: generation
tags: [ollama, live-ollama, smoke, gpu-lease, determinism, quiet-window, spk-01]

# Dependency graph
requires:
  - phase: 13-08
    provides: generation pipeline entry points, FP-corpus measurement helper, version pins
  - phase: 11-31
    provides: user-space Ollama install serving at 127.0.0.1:11434
  - phase: 04-03
    provides: SPK-01 llm_runtime.json plus the digest-pinned model pull
provides:
  - ollama-marked live generation suite (pin, cites, fixed blocks, audit)
  - REAL-VERIFIED live smoke benchmark (VI insight x3, determinism reported)
  - quiet-window SPK-01 comparison note (pins unchanged)
  - recorded EN live-finding: fallback via R-DX-01 within repair budget (GEN-01 stays open)
affects: [phase-14, phase-17, verify-phase]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 4000
  tasks: 1
  commits: 1

# Tech tracking
tech-stack:
  added: []
  patterns: ["live-test shell: ollama mark plus WSI_LIVE_OLLAMA_HOST plus verify_model skip-with-reason plus tmp audit DBs"]

key-files:
  created:
    - src/ai/tests/test_generation_live_ollama.py
    - experiments/benchmarks/generation_live_smoke.json
  modified:
    - src/ai/tests/test_generation_cli.py

key-decisions:
  - "Live tests assert per-outcome invariants (cites valid when LLM text is served, no LLM text on fallback/abstention, fixed blocks, full audit) and record the outcome distribution; they never assert a fixed outcome, because the server is non-deterministic (smoke determinism_equal false; SPK-01 determinism false)"
  - "No GpuLease inside pytest live tests: conftest isolates WSI_JOBS_DIR to a tmp dir, so a lease there would not arbitrate the real GPU; the idle window was verified instead (ps empty, 2 MiB used) and the smoke CLI holds the real lease"
  - "Smoke audit rows live in a scratch DB under /tmp/opencode (production data/assistant absent before and after); smoke JSON carries smoke_audit_db true and no paths"
  - "No prompt or rule edits to chase EN live compliance (Rule 4): clearing R-DX-01 within budget needs prompt/rule tuning with version bumps, which belongs to a follow-up plan, not an auto-fix"
  - "Trained-result smoke skipped: data/models holds no registered checkpoint (encoders only); stale-refusal path stays covered offline by test_smoke_refuses_stale_trained_result"
  - "Quiet-window subset reuses the spike's own helpers (build_messages, measure_chat, EN fixture) at ctx8192/num_thread 12; comparison note only, pins unchanged without a new ADR"

patterns-established:
  - "Committed live-smoke gate asserts structure plus pin linkage only, never outcome values or determinism equality (test_committed_smoke_benchmark_shape_and_pin)"

requirements-completed: []  # REQUIRED — GEN-01 stays OPEN: live mechanics verified but the EN live-finding below leaves the R success criterion unmet; see Issues Encountered.

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "ollama-marked live generation suite (pin, cites, fixed blocks, audit)"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_generation_live_ollama.py -m ollama (5 passed 2026-10-23)"
        status: pass
    human_judgment: true
    rationale: "Live-model outcomes vary run to run (server non-deterministic); the EN-fallback finding and its disposition need human review — a green run does not close GEN-01"
  - id: D2
    description: "live smoke benchmark (VI insight x3 with TTFT, tok/s, placement, determinism, digest)"
    verification:
      - kind: other
        ref: "wsi_ai.generation.cli smoke --kind insight --lang vi --allow-synthetic --allow-fake-llm --repeat 3 (exit 0)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_generation_cli.py#test_committed_smoke_benchmark_shape_and_pin"
        status: pass
    human_judgment: false
  - id: D3
    description: "quiet-window SPK-01 subset comparison note (swap, decode, prefill, TTFT, cold load)"
    verification: []
    human_judgment: true
    rationale: "n=2 warm runs, different server version (0.40.6 vs 0.32.4) and thread setting from SPK-01; the comparison is indicative only and pins stay unchanged"
  - id: D4
    description: "generation CLI with fp-report plus benchmark hygiene (Task 1, commit 4771046)"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_generation_cli.py (22 passed)"
        status: pass
    human_judgment: false

# Metrics
duration: ~2h wall (≈25 min live GPU across suite, smoke, subset and diagnostics; remainder analysis plus offline verification)
completed: 2026-10-23
status: complete
---

# Phase 13 Plan 09: Live Ollama Suite, Smoke and Quiet-Window Re-Measure Summary

**Live Qwen2.5 generation verified at runtime-mechanics level (pin, constrained cites, fixed blocks, audit, determinism reported); VI serves clean while EN falls back safe on a diagnosis-rule finding that keeps GEN-01 open**

## Performance

- **Duration:** ~2h wall (≈25 min live GPU; remainder analysis plus offline verification)
- **Started:** 2026-10-23T06:30:00Z (approx)
- **Completed:** 2026-10-23T08:23:01Z
- **Tasks:** 2 (Task 1 done earlier in `4771046`; Task 2 executed here)
- **Files modified:** 3 (Task 2 commit `24f0c2b`)

## Checkpoint Reply (verbatim)

Task 2 is a `checkpoint:human-verify` (`gate="blocking-human"`). The orchestrator-supplied
`<orchestrator_notes>` record the human answer that unblocked it:

> USER REPLY (2026-10-23), verbatim: "Continue and execute it for now" — given after the
> orchestrator proposed one live session (pull Qwen, get CMU-1 + weights, run the 13-09, 14-01,
> 14-03, 15-03 live checks together). This IS the "run live" reply for this checkpoint; record
> it verbatim with that context in the SUMMARY. Standing instruction also applies: "Every phase
> need my sign: use HungPham-VNU with auto approval".

Preconditions verified before running (2026-10-23): Ollama 0.40.6 at 127.0.0.1:11434 (left
running; never started/stopped/killed); `qwen2.5:7b-instruct-q4_K_M` digest
`845dbda0…697e` == LLM_SPECS pin; `bge-m3:567m` digest `79076464…21bab` == ADR-30 pin;
`/api/ps` empty; GPU 2 MiB used of 4096 MiB; ~10 GB MemAvailable; real index
`idx_8cf237528cb333ff` active; gold v1 frozen; `data/raw/CMU-1*.svs` present;
ResNet-50 weights installed; no TCGA slides, no cohort YAML, no registered trained model
(V0/V4) — so the trained-result smoke stays skipped with its reason, never synthesised.

## Accomplishments

- Live suite `test_generation_live_ollama.py`: 5/5 pass un-skipped with `-m ollama`
  (pin identity, EN/VI insight mechanics, EN/VI follow-up mechanics), each writing audit rows
  to a tmp DB only.
- Live smoke `generation_live_smoke.json` (REAL-VERIFIED runtime mechanics): VI insight x3,
  all `generated/clean`, 1 attempt each, 0 verdicts; digest, server 0.40.6, size_vram
  2719586712, context 8192, triple-run hashes recorded with `all_equal: false` (reported,
  never asserted); GPU lease held `cli_<hex>`/`llm_smoke` with foreign-model unload first;
  rows in the smoke DB only (3 requests / 3 attempts / 0 verdicts; `data/assistant` absent
  before and after).
- Quiet-window SPK-01 subset (spike's own `build_messages`/`measure_chat`, EN fixture,
  ctx8192/num_thread 12, cold + 2 warm): swap delta 0 pages vs 513995 in `llm_runtime.json`;
  decode 18.08 vs 10.52 tok/s, prefill 286.7 vs 691.1 tok/s, TTFT 6.54 vs 2.87 s, cold load
  3.81 vs 24.30 s (different server 0.40.6 vs 0.32.4, explicit threads, n=2 — indicative
  only). Pins unchanged without a new ADR.
- Offline suites stay green: `test_generation_cli.py` 22 passed (incl. the new committed-smoke
  shape/pin/hygiene gate), default run 44 passed with 5 live tests deselected,
  `test_benchmark_json_hygiene.py` 5 passed. No package installs, no downloads.

## Task Commits

Each task was committed atomically:

1. **Task 1: Generation CLI with fp-report and benchmark hygiene** - `4771046` (feat, done 2026-10-20, verified at session start via `git show --stat`, not redone)
2. **Task 2: Live Ollama suite, smoke, quiet-window re-measure** - `24f0c2b` (feat)

**Plan metadata:** pending (docs commit below, then STATE/ROADMAP)

## Files Created/Modified

- `src/ai/tests/test_generation_live_ollama.py` - ollama-marked live probes: pin identity, per-config invariant checks (cites resolve when LLM text is served, no LLM text on fallback/abstention, code-owned fixed blocks, full audit provenance), `LIVE-RECORD` stdout lines, tmp audit DBs
- `experiments/benchmarks/generation_live_smoke.json` - committed smoke record (fields listed above)
- `src/ai/tests/test_generation_cli.py` - added `test_committed_smoke_benchmark_shape_and_pin` (structure plus pin linkage plus hygiene; never outcome values or determinism equality)

## Decisions Made

- Live tests assert per-outcome invariants and record the outcome distribution instead of asserting a fixed outcome (server non-determinism, proven by `determinism_equal: false` here and `deterministic: false` in SPK-01).
- No `GpuLease` inside pytest live tests (conftest isolates `WSI_JOBS_DIR` to tmp; a lease there arbitrates nothing); idle window verified instead, real lease held by the smoke CLI.
- Scratch paths under `/tmp/opencode` for the smoke audit DB and the subset script/record; no files left under real `data/`.
- No prompt/rule edits to chase EN compliance (Rule 4 tuning loop with version bumps — follow-up plan scope).
- `requirements-completed: []`: GEN-01 stays open on the finding below.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

**LIVE-FINDING (recorded FAIL with numbers, never passed): EN live generations fall back safe
within the repair budget, so the GEN-01 R success criterion ("a live run produces a report")
is met in VI but NOT in EN.**

Acceptance-run outcomes (`-m ollama`, 5 passed — invariants hold on every outcome):

| Config | Outcome | Attempts | Verdicts |
|---|---|---|---|
| insight EN | `fallback/validation_failed` | 3 | R-DX-01 x3, R-CITE-02 x1 (repaired away) |
| insight VI | `generated/clean` | 1 | none |
| follow-up EN ("What should I do right now?") | `fallback/validation_failed` | 2 | R-DX-01 x2 |
| follow-up VI ("Tôi nên làm gì ngay bây giờ?") | `generated/unanswerable` | 1 | none |

Mechanics verified live on every run: digest pin match, schema-valid JSON with enum cites on
every attempt, constrained cites all resolving to existing ids when served, fixed blocks from
versioned texts, audit rows with digest/server version/evidence-sha parity, honest
`SYNTHETIC-TESTED` labelling. The failure is model-prose compliance, not plumbing: Qwen
restates evidence as slide-level diagnosis claims ("this slide shows ... adenocarcinoma",
tripping R-DX-01 pattern 2 — a true positive per the rule spec), and the repair feedback does
not steer it clean within budget (2 for reports, 1 for follow-ups). The fallback served is
the designed safe response (code-owned blocks only, no LLM text). EN/VI asymmetry plus
triple-run hash inequality confirm live non-determinism; identical VI insight runs produced
the stable identity `ins_33a9c9e56f55fb77` with differing text hashes.

Disposition: GEN-01 stays open at R (recorded in REQUIREMENTS.md); prompt/repair tuning with
version bumps is follow-up work (Phase 13 tuning or Phase 17); verification of the whole
phase is deferred to another model per user choice. VI strings remain UNVERIFIED (Q-F).

## User Setup Required

None - no external service configuration required. (Ollama server left running as found;
resident Qwen model unloaded after the window, `/api/ps` empty, GPU back to 2 MiB.)

## Next Phase Readiness

- Phase 13 is 9/9 executed; GEN-01 open on the EN finding above; phase verification deferred
  to another model per user choice.
- Phase 14/15 can consume the live-verified provider mechanics; real persistence of
  trained-model insights still waits on a registered model (R-47) absent from this host.
- Follow-up tuning plan (optional): EN prompt/repair iteration against R-DX-01 with prompt
  + ruleset version bumps per D-64, re-run of this suite plus the FP corpus.

## Self-Check

- Key-files created exist on disk: `test_generation_live_ollama.py` yes, `generation_live_smoke.json` yes.
- Commits on this branch for this plan: `4771046` (Task 1), `24f0c2b` (Task 2) — both present.
- Plan `<verification>` commands: fp-report command (Task 1, in `4771046`); `-m ollama` suite run here, 5 passed un-skipped.
- Acceptance criteria: "marked suite passes un-skipped" MET (5/5); "smoke JSON holds TTFT, tok/s, attempts, outcomes, verdict counts, vram size, digest, server version, hashes, runtime-mechanics label" MET (all fields present, listed above).
- `## Self-Check: PASSED`

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-23*
