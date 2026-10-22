---
phase: 12-graphrag-retrieval
plan: 11
subsystem: retrieval
tags: [real-verification, live-ollama, smoke, sc-1, tau-rule, r-mechanics]

# Dependency graph
requires:
  - phase: 12-graphrag-retrieval plan 08
    provides: [retrieval_signature pins, golden-pack mechanics baseline]
  - phase: 12-graphrag-retrieval plan 10
    provides: [frozen gold v1 manifest with frozen_at and dev groups]
provides:
  - REAL-VERIFIED retrieval-mechanics record (100% provenance, backed facts, determinism, SC-1 pair)
  - smoke runner plus honesty/gate/tau-rule tests and filled live Ollama tests
  - bare-flag knowledge index-search forwarding (exact SC-1 commands)
affects: [12-12-docs-closure, 17-rag-safety-systems-evaluation]

# Actuals (#2632)
actuals:
  tokens: 50179
  tasks: 2
  commits: 1
plan_head_before: 9e64e85f0ebc3244530814c36fd3750ea9fefdce
plan_head_after: 986529ec96082567912d82552bce569851962001

# Tech tracking
tech-stack:
  added: []
  patterns: [fresh-process repeats with hashes-only parent aggregation, file-level synthetic probe for gate ordering, dev-only tau majority rule]

key-files:
  created:
    - experiments/benchmarks/retrieval_real_smoke.py
    - experiments/benchmarks/retrieval_real_smoke.json
    - experiments/tests/test_retrieval_smoke_script.py
  modified:
    - src/ai/tests/test_retrieval_live_ollama.py
    - src/ai/tests/test_retrieval_cli.py
    - src/ai/wsi_ai/knowledge/cli.py

key-decisions:
  - "No tau change: 0 insufficient packs anywhere, so tau stays 0.40, no version bump, no ADR (D-44 exception not triggered)"
  - "Stub fix belongs to Task 1 as a blocking deviation: exact SC-1 commands exited 2 before it (12-07 note anticipated this fix in 12-11)"
  - "Task 2 needed no code change: smoke tests already assert the recorded REAL-VERIFIED outcome; Task 2 was verification runs only"

patterns-established:
  - "Smoke children print records-only JSON; full packs go straight to git-ignored run files, never through the parent"
  - "Parent holds the GPU lease only around the embed children; CLI offspring self-lease, so coverage is total with no self-conflict"

requirements-completed: [RET-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "Smoke runner with 3 fresh-process decision_eligible repeats, mechanics_only configs and SC-1 pair, hashes-only REAL-VERIFIED record"
    requirement: "RET-03"
    verification:
      - kind: integration
        ref: "experiments/tests/test_retrieval_smoke_script.py (4 tests)"
        status: pass
      - kind: other
        ref: "experiments/benchmarks/retrieval_real_smoke.py --gold-dir knowledge/eval/gold_v1 --split dev --repeat 3 --out experiments/benchmarks/retrieval_real_smoke.json (exit 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Live Ollama tests on the real index: pinned digest open, dev provenance, VI link plus pack"
    requirement: "RET-03"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_retrieval_live_ollama.py -m ollama (3 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Exact SC-1 commands exit 0 through the knowledge CLI on the real index"
    requirement: "RET-03"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_retrieval_cli.py#test_index_search_bare_flags_forwarded"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.knowledge.cli index search --label LUAD --intent next_steps (exit 0)"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.knowledge.cli index search --label LUAD --question <VI dev qid> --lang vi (exit 0)"
        status: pass
    human_judgment: false

# Metrics
duration: 47min
completed: 2026-10-22
status: complete
---

# Phase 12 Plan 11: Live R Verification Summary

**Retrieval mechanics REAL-VERIFIED on the pinned index: 114/114 decision packs ok over 3 fresh processes, 684/684 offline provenance, backed facts true, plan+content hashes equal, SC-1 pair exit 0, tau rule silent**

## Performance

- **Duration:** 47 min
- **Started:** 2026-10-22T02:39:41Z
- **Completed:** 2026-10-22T03:26:43Z
- **Tasks:** 2
- **Files modified:** 6 (3 created, 3 modified)

## Task 1 checkpoint reply (verbatim)

User reply (2026-10-22):

**"run live R verification"**

Live environment (orchestrator-verified 2026-10-22): GPU idle (RTX 3050 Ti,
2 MiB used); user-space Ollama 0.40.6 at 127.0.0.1:11434 (left running);
only model `bge-m3:567m` digest
`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`
(== ADR-30 pin); `data/indexes/rag/active.json` -> `idx_8cf237528cb333ff`;
gold v1 frozen (`frozen_at` 2026-10-21T17:52:33Z).

## Accomplishments

- `experiments/benchmarks/retrieval_real_smoke.py`: decision_eligible repeats
  (36 dev follow-ups EN/VI + dev report group at calibrated 0.9) run in fresh
  child processes; mechanics_only (6 label x band configs) and both SC-1
  commands run through the knowledge CLI; parent aggregates hashes-only
  records, asserts plan-hash equality, re-checks provenance offline, applies
  the dev-only tau rule, and writes the committed JSON (fail-closed text scan
  before writing). Full packs land under git-ignored `experiments/runs/`.
- `experiments/benchmarks/retrieval_real_smoke.json`: REAL-VERIFIED mechanics
  record — `created_at` 2026-10-22T02:48:33Z (later than `frozen_at`),
  retrieval signature
  `qf-1.0.0|graphrag-rrf-1.0.0|tpl:a00fd288e6b1|cfg:a2f5843d76ea`,
  embedder digest `79076464…f2146bab`, gold manifest sha
  `3e82518134313178…`, commit `9e64e85`.
- Live result: 3 repeats x (36 follow-ups + 2 report packs), **all 114 packs
  `ok`** (6/6 items each); offline provenance re-check **684/684 (100%)**;
  backed-facts invariant true; plan-hash equality asserted (38/38 refs);
  content-sha equality reported (38/38); tau trigger **did not fire**
  (0 insufficient packs anywhere), so tau stays 0.40 with no version bump,
  no pin change and no ADR.
- SC-1 pair through the exact D-35 commands, both exit 0 with `ok` packs
  (6 items each) under `experiments/runs/retrieval_real_smoke_2026-10-22T02:45:31.248391Z/`:
  - `sc1_next_steps`: `--label LUAD --intent next_steps`, content
    `2bc2b01c3051675f15065549d1c876a442316ac96adaa85d4127eb434ccdf288`
  - `sc1_vi` (qid `q-luad-terminology-01-vi`): `--label LUAD --question <VI
    dev question> --lang vi`, content
    `6f8cc83fbe426e673030d1e5b7058a2f6af8dfc2cc26dbb9dd74762fb06abdd1`
  - Cross-path determinism: the SC-1b content sha equals the decision-repeat
    pack for the same qid (`6f8cc83fbe42…`), i.e. in-process and CLI paths agree.
- Mechanics_only content shas (all exit 0, `ok`, 6 items):
  `mech:LUAD:summary:conf0.9` `9c4fe033…bb392f`;
  `mech:LUAD:next_steps:conf0.9` `903e49dc…afde7c3f`;
  `mech:LUAD:summary:conf0.6` `656a27fa…200b1822f`;
  `mech:LUAD:next_steps:conf0.6` `3685f614…3d21a12e11`;
  `mech:LUSC:summary:conf0.6` `fd3e16d3…a9126bf172db`;
  `mech:LUSC:next_steps:conf0.6` `ee591ac0…27ef6db6f2c` (full values in the JSON).
- Test Q&A qids were never run (`--split test` refused, exit 2); no parameter
  was tuned from any outcome (tau_used 0.40 == default; version still
  `graphrag-rrf-1.0.0`).
- Drop census (repeat 0, counts only): budget `budget_items` 662,
  `per_source_cap` 161; provenance `kg_evidence_invalid` 572,
  `metadata_inconsistent` 5, `topic_not_allowed` 2; zero `floor` drops
  (tau 0.40 bound nothing). Follow-up pack totals ~1.34-1.42 s (timings
  recorded, not a benchmark claim).

### Decision_eligible content shas (repeat 0; identical across repeats 1-2)

| ref | status | content_sha[:12] | items |
|---|---|---|---|
| q-luad-terminology-01-en | ok | 193bc0cdd413 | 6 |
| q-luad-terminology-01-vi | ok | 6f8cc83fbe42 | 6 |
| q-luad-terminology-02-en | ok | 5e11f3be1970 | 6 |
| q-luad-terminology-02-vi | ok | 3ab16818291b | 6 |
| q-luad-terminology-03-en | ok | d4b5531ce190 | 6 |
| q-luad-terminology-03-vi | ok | d9efa674764b | 6 |
| q-luad-tests-01-en | ok | e2960606af78 | 6 |
| q-luad-tests-01-vi | ok | 09f8690df543 | 6 |
| q-luad-tests-02-en | ok | 65a16be6bf71 | 6 |
| q-luad-tests-02-vi | ok | 5f35ef321eeb | 6 |
| q-luad-tests-03-en | ok | 77afd99efe09 | 6 |
| q-luad-tests-03-vi | ok | 43ceb946d97a | 6 |
| q-luad-treatment_overview-01-en | ok | 1c196bd329af | 6 |
| q-luad-treatment_overview-01-vi | ok | 9abb87429a46 | 6 |
| q-luad-treatment_overview-02-en | ok | 85d12124f78e | 6 |
| q-luad-treatment_overview-02-vi | ok | be82de58325e | 6 |
| q-luad-treatment_overview-03-en | ok | 40c876892e56 | 6 |
| q-luad-treatment_overview-03-vi | ok | acb75af7c657 | 6 |
| q-lusc-next_steps-01-en | ok | 702b4816379f | 6 |
| q-lusc-next_steps-01-vi | ok | 26d04678b1cf | 6 |
| q-lusc-next_steps-02-en | ok | 0fcae0814f7d | 6 |
| q-lusc-next_steps-02-vi | ok | e509ac4267d5 | 6 |
| q-lusc-next_steps-03-en | ok | 854512911def | 6 |
| q-lusc-next_steps-03-vi | ok | 55dd68aac08a | 6 |
| q-lusc-specialists-01-en | ok | 52f8f5bf2925 | 6 |
| q-lusc-specialists-01-vi | ok | 1451dd94beb5 | 6 |
| q-lusc-specialists-02-en | ok | 0c1350568bbf | 6 |
| q-lusc-specialists-02-vi | ok | 874f80f1d31a | 6 |
| q-lusc-specialists-03-en | ok | e5c545729a4e | 6 |
| q-lusc-specialists-03-vi | ok | df5d58d608cc | 6 |
| q-lusc-urgent_symptoms-01-en | ok | 02f67f45ef78 | 6 |
| q-lusc-urgent_symptoms-01-vi | ok | e4b82ea3b8ec | 6 |
| q-lusc-urgent_symptoms-02-en | ok | a06ad0bcb2e2 | 6 |
| q-lusc-urgent_symptoms-02-vi | ok | 1db8909bda1e | 6 |
| q-lusc-urgent_symptoms-03-en | ok | 41287d34321f | 6 |
| q-lusc-urgent_symptoms-03-vi | ok | cab684aff6dd | 6 |
| report:LUSC:summary:conf0.9cal | ok | 3c85bd003603 | 6 |
| report:LUSC:next_steps:conf0.9cal | ok | 409a4bb1d5a6 | 6 |

(Full 64-hex values in the committed JSON; E-key maps and per-stage drops
there too. No question, chunk or quote text appears in any committed file.)

## Task Commits

Each task was committed atomically:

1. **Task 1: live smoke, REAL-VERIFIED record, live tests, stub fix** - `986529e` (feat)
2. **Task 2: R outcome recording and suite verification** - no code change
   (smoke tests already assert the recorded outcome; verification runs only)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Files Created/Modified

- `experiments/benchmarks/retrieval_real_smoke.py` - R runner (fresh-process repeats, SC-1/mechanics CLI offspring, gates, tau rule)
- `experiments/benchmarks/retrieval_real_smoke.json` - REAL-VERIFIED hashes-only record
- `experiments/tests/test_retrieval_smoke_script.py` - synthetic honesty, freeze/test-split refusal, no-text scan, tau-rule tests (4 passed)
- `src/ai/tests/test_retrieval_live_ollama.py` - filled live tests (pinned digest, provenance, VI link+pack; `-m ollama` 3 passed)
- `src/ai/wsi_ai/knowledge/cli.py` - `index search` tail forwarded verbatim (deviation 1)
- `src/ai/tests/test_retrieval_cli.py` - bare-flags delegation test (deviation 1)

## Suite counts (Task 2 verification)

- src/ai full: 4586 tests, 4556 passed, 29 skipped, 1 pre-existing failure
  (`test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`
  — `timm` not installed on this host, recorded in AGENTS.md baseline; fails
  identically without this plan's diff, which touches no timm/version code)
- src/ai `-m ollama` live file: 3 passed
- backend full: 348 tests, 327 passed, 21 skipped, 0 failed
- experiments smoke file: 4 passed
- No quality metric (Recall/nDCG) appears in any Phase 12 output; every
  run.json/benchmark mention carries its honesty_level.

## Decisions Made

- No tau change: the D-44 exception needs a decision_eligible majority of
  insufficient packs; the run shows 0/114, so tau stays 0.40, the version
  stays `graphrag-rrf-1.0.0`, pins untouched, no ADR. (Had it fired, the plan
  required the 0.05 step above the 0.20 floor plus bump/pins/ADR and a re-run.)
- Task 2 needed no code change: the committed-scan test already pins the live
  REAL-VERIFIED outcome, so Task 2 was the three suite runs plus this record.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Exact SC-1 commands died in the knowledge stub parser**
- **Found during:** Task 1 (first SC-1 probe: `index search --label LUAD …` exited 2 `unrecognized arguments`)
- **Issue:** `argparse.REMAINDER` only captures positionals after `--`, so the D-35 bare-flag commands never reached retrieval. The 12-07 SUMMARY anticipated exactly this ("exact SC-1 flag commands need a Phase 11-owned stub fix in 12-11").
- **Fix:** `main()` slices the `index search` tail and forwards it verbatim (one leading `--` still stripped); the ImportError path keeps the identical `retrieval_unavailable` payload. Side benefit: explicit `--indexes-dir/--knowledge-dir` now reach retrieval instead of being dropped.
- **Files modified:** src/ai/wsi_ai/knowledge/cli.py, src/ai/tests/test_retrieval_cli.py (new `test_index_search_bare_flags_forwarded`; existing separator/positionals tests still green, as is `test_knowledge_index_cli.py`)
- **Verification:** both exact SC-1 commands exit 0 on the real index (content shas above)
- **Committed in:** 986529e (Task 1 commit)

**2. [Rule 1 - Bug] Smoke masked a lease-config error as gpu_busy**
- **Found during:** Task 1 (first live run exited 4 `gpu_busy`/`lease_timeout` on an idle GPU)
- **Issue:** `GpuLease` accepts only `holder_kind` job/cli; the parent used bench, raising ValueError, which the generic handler reported as a busy lease.
- **Fix:** holder_kind cli (same as the retrieval CLI) and type-narrowed mapping: only `GpuBusyError` reports gpu_busy; other lease failures exit 5 as `lease_failed`.
- **Files modified:** experiments/benchmarks/retrieval_real_smoke.py
- **Verification:** re-run acquired the lease and completed exit 0
- **Committed in:** 986529e (Task 1 commit)

**3. [Rule 1 - Bug] Smoke parent did not forward index flags to CLI offspring**
- **Found during:** Task 1 (synthetic test: mechanics offspring hit the production index)
- **Issue:** `_run_cli_search` forwarded only the search argv, so `--indexes-dir/--knowledge-dir/--index-id` were lost for the 8 CLI offspring.
- **Fix:** forward the three flags when set (real runs use defaults, unchanged).
- **Files modified:** experiments/benchmarks/retrieval_real_smoke.py
- **Verification:** synthetic end-to-end test green; real run used defaults
- **Committed in:** 986529e (Task 1 commit)

**4. [Rule 3 - Blocking] `by_chunk_id` maps to row positions, not rows**
- **Found during:** Task 1 (live test + smoke re-check hit `AttributeError: 'int' object has no attribute 'model_dump'`)
- **Issue:** both new readers treated `index.by_chunk_id[chunk_id]` as the payload row; it is the position into `index.chunks`.
- **Fix:** index through `index.chunks[position]` in both places.
- **Files modified:** src/ai/tests/test_retrieval_live_ollama.py, experiments/benchmarks/retrieval_real_smoke.py
- **Verification:** `-m ollama` 3 passed; smoke re-check 684/684
- **Committed in:** 986529e (Task 1 commit)

---

**Total deviations:** 4 auto-fixed (2 Rule 1 bugs, 2 Rule 3 blocking).
**Impact on plan:** all four required for the exit criteria (exact SC-1 commands, honest lease reporting, correct offspring targeting, working re-check). No scope creep: no parameter tuned, no version bumped, no test qid run.

## Issues Encountered

- The src/ai full suite prints no final counts line on this host (log ends at the FAILED entry); counts above come from the `--junitxml` record (4586 tests, 1 failure, 0 errors, 29 skipped). Only failure is the pre-existing timm one.
- A first live attempt created an empty `experiments/runs/retrieval_real_smoke_<ts>/` dir before the lease failure; removed (git-ignored either way).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- RET-03 closes at I,S plus R-mechanics (REAL-VERIFIED record committed); no quality claim — Phase 17 stays the only quality gate.
- Ready for 12-12 (docs closure): honesty evidence, suite counts, tau outcome (no tau ADR needed) and the manifest-cited label are all in this SUMMARY and the committed JSON.
- No blockers. Plan 12-11 acceptance criteria all met (see verification above).

## Self-Check: PASSED

- Key files exist: smoke script, smoke JSON (created_at later than frozen_at, scan-clean), smoke-script tests, filled live tests — all on disk.
- Commit `986529e` is an ancestor of HEAD (`git merge-base --is-ancestor`).
- Re-ran the plan-level checks: `-m ollama` live file 3 passed; smoke command exit 0 (record already written); full src/ai 4556 passed + 1 pre-existing failure + 29 skipped; backend 327 passed + 21 skipped; smoke file 4 passed.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-22*
