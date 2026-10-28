---
phase: 17-rag-safety-systems-evaluation
plan: 04
subsystem: rag-evaluation
tags: [docs, adrs, key-numbers, traceability, five-suites, exit-checklist, closure-17-04, dev-only, descope-2026-10-28]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-01, 17-02, 17-03 and 17-13 SUMMARYs and the 17-40 joint freeze (48fcac9); ADR-63 and ADR-64"
  - phase: 16-vision-held-out-evaluation
    provides: "the final shared-doc state that every Phase 17 edit was rebased on"
provides:
  - "ADR-65..ADR-70 (docs/DECISIONS.md): harness and joint test-lock subject, evaluator runtime and kappa rule, retrieval tuning and the ADR-63 rcfg change, no SSE and the V2-04 gate, poisoned-fixture isolation, R-CITE-04 log-only; each with the dev-only caveat"
  - "Phase 17 sections in DEV_GUIDE (eval env exception, benchmark scripts present not run), experiments/README (eval_rag.py runbook, every test-stage command not executed in v1), ARCHITECTURE, TODO (limitations, deferred 17-41..17-48, EVR dev levels), AGENTS (line and measured counts)"
  - "docs/phase17-dev-summary.md (dev aggregates only, passes scan_public_payload)"
  - "the five-suite, eval-env and live-Ollama results against 17-BASELINE.json and the exit checklist walked as met (dev) or deferred"
affects: [phase-18]

actuals:
  tokens: 12929
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns: ["dev-only closure: every new ADR carries a verbatim caveat and no run-dir path", "disk-backed TMPDIR for the backend and experiments suites on a host with a /tmp tmpfs user quota"]

key-files:
  created:
    - docs/phase17-dev-summary.md
  modified:
    - docs/DECISIONS.md
    - docs/DEV_GUIDE.md
    - docs/ARCHITECTURE.md
    - docs/TODO.md
    - AGENTS.md
    - experiments/README.md
    - .planning/REQUIREMENTS.md
    - src/backend/tests/test_assistant_status.py

key-decisions:
  - "Key numbers (.planning/research/SUMMARY.md) are unchanged: no E row quantity was measured by committed Phase 17 dev evidence (dispositions below)."
  - "docs/phase17-dev-summary.md was written: every row is an aggregate from a committed SUMMARY with n, split, label source and the caveat; it passes the scan."
  - "The one new failing id (backend identity mirror) is NOT fixed here: it is product retrieval identity code, so the plan stops at a decision (status halted, as 17-02 did)."

requirements-completed: []  # EVR-01..EVR-06 stay open at no level above IMPLEMENTED (dev evidence, AI/script labels, ADR-64); none is complete, the orchestrator and the user confirm

coverage:
  - id: D1
    description: "ADR-65..ADR-70 inserted before 'Not yet decided', additions only, each with the verbatim dev-only caveat"
    requirement: "EVR-01"
    verification:
      - kind: command
        ref: "Task 1 verify (ADR numbers 1..70 contiguous, caveat, no run-dir path, D-10/F-01/subject in ADR-65, V2-04 unmet in ADR-68, BLOCKED in ADR-70, no phase17-report/systems_v1 in Key numbers), rc 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "DEV_GUIDE, README runbook, ARCHITECTURE, TODO, AGENTS line, REQUIREMENTS levels and the dev summary"
    verification:
      - kind: command
        ref: "Task 2 verify (greps, no REAL-VERIFIED/TRAINED-ON-REAL on EVR rows in TODO, scan_public_payload on the dev summary), rc 0; test_datasets_docs.py 9 passed"
        status: pass
    human_judgment: false
  - id: D3
    description: "Five suites, eval-env tests and the live Ollama test against 17-BASELINE.json"
    verification:
      - kind: command
        ref: "backend 868 passed 1 failed; src/ai 5502 passed 0 failed; experiments 1117 passed 2 failed (host pins); vitest 602, tsc clean, build ok; Playwright 33; eval env 7; -m ollama 1"
        status: pass
    human_judgment: true
    rationale: "Resolved after the plan: the mirror fix made the backend failure pass (79 assistant tests). Originally: one failing id (test_production_identity_matches_retrieval_math) is outside the baseline and its fix touches product retrieval identity code; the stop rule sends it to the user."
  - id: D4
    description: "Exit checklist walked item by item as met (dev) or deferred"
    verification: []
    human_judgment: true
    rationale: "Each deferral rests on the user's 2026-10-28 de-scope; the user confirms the table."

duration: "about 2h 25m active (approximate; the experiments suite alone took 1h 22m)"
completed: 2026-10-29
status: complete  # was halted; the open item was fixed after the plan (see "Open item")
---

# Phase 17 Plan 04: Dev-only closure Summary

**Six dev-evidence ADRs (ADR-65..ADR-70) and the Phase 17 docs record a closure on development evidence only (held-out 17-41..17-48 deferred, no RAG lock, AI/script labels disclosed); every suite is green against its baseline except one stale backend retriever-version mirror found by the new run, which was fixed right after the plan (one constant; 79 assistant tests pass).**

## Open item (resolved 2026-10-29)

`src/backend/tests/test_assistant_api.py::test_production_identity_matches_retrieval_math` fails. ADR-63 (954f26f, Phase 17) bumped `RETRIEVER_VERSION` to `graphrag-rrf-1.0.1`, but `_MIRRORED_RETRIEVER_VERSION` in `src/backend/app/services/assistant_service.py` (line 124) still says `graphrag-rrf-1.0.0`. The API therefore computes a production `retriever_version` and `retrieval_signature` that differ from what the workers write. The test skips without a real RAG index, which is why no earlier run saw it; the restored data tree made it run.

- **Not fixed here** because the stop rule applies: it is product retrieval identity code. Proposed fix: set the constant to `"graphrag-rrf-1.0.1"` (one line), run the guard test and the assistant tests, and check the assistant cache and replay paths.
- **It does not touch the joint freeze.** rcfg, gcfg and scfg are computed from `wsi_ai` constants; no module of `wsi_ai.evaluation` or `experiments/eval_rag_cmds` imports the backend (grep); `experiments/configs/eval_protocol_rag.frozen.json` and `eval_protocol_rag.yaml` are byte-identical to 48fcac9.
- **It may matter for the demo**: with the mirror stale, API-side identity lookups can miss worker-written results. Recorded in `docs/TODO.md` ("Phase 17") and `AGENTS.md`.
- **Resolution (2026-10-29, orchestrator):** the constant now says `graphrag-rrf-1.0.1`. The fix completes the ADR-63 bump the user approved at the joint freeze; no frozen file changed. `test_assistant_api.py`, `test_assistant_status.py`, `test_assistant_schemas.py` and `test_assistant_settings.py`: 79 passed, 0 failed, 0 skipped (the guard included). The status is now `complete`.

## Performance

- **Duration:** about 2h 25m active (start estimated, no start stamp was recorded); the full experiments suite ran 4,907 s.
- **Completed:** 2026-10-29 (01:15 +07)
- **Tasks:** 3 (Task 1 tracer)
- **Files modified:** 9 (8 modified, 1 created)

## Accomplishments

- ADR-65..ADR-70 added to `docs/DECISIONS.md`, additions only (138 lines, 0 removed), each with the verbatim caveat, Status/Context/Decision/Consequences/Evidence, committed-artefact pointers only.
- Shared docs updated in place (no Phase 16 paragraph removed or reworded): DEV_GUIDE (eval env exception with the exact 17-17 commands, benchmark scripts present not run), `experiments/README.md` (eval_rag.py runbook: command order, exit codes, dry-run flag, XR-18; every test-stage command marked "not executed in v1"), ARCHITECTURE (`### Phase 17`), TODO (`## Phase 17`), AGENTS (Phase 17 line and counts), REQUIREMENTS (levels, EVR boxes unchecked, the de-scope notes kept).
- `docs/phase17-dev-summary.md` written (dev aggregates only).
- Suites run one at a time and compared with `17-BASELINE.json` (below); exit checklist walked item by item.

## Task Commits

1. **Task 1 (tracer): six ADRs and the Key-numbers review** - `01da32d` (docs). The tracer verify passed before the commit; the dispatch asked for the whole plan, so no interactive tracer stop was taken.
2. **Task 2: docs, runbook, TODO, AGENTS line, REQUIREMENTS levels, dev summary** - `b2a965d` (docs)
3. **Task 3: suites and counts** - `997f03c` (test: stale `gen-1.0.0` pin in the backend status test) and `44b3f7c` (docs: AGENTS counts and the open TODO item)

**Plan metadata:** this SUMMARY (docs commit, alone). STATE.md and ROADMAP.md are untouched (orchestrator-owned).

## Files Created/Modified

- `docs/DECISIONS.md` - ADR-65..ADR-70
- `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/TODO.md`, `AGENTS.md`, `experiments/README.md` - Phase 17 sections and counts
- `.planning/REQUIREMENTS.md` - EVR levels recorded (I for EVR-01..04, I,S for EVR-05 and EVR-06), boxes unchecked
- `docs/phase17-dev-summary.md` - dev aggregates (new)
- `src/backend/tests/test_assistant_status.py` - pin updated to `gen-1.0.1`
- `.planning/research/SUMMARY.md` - listed in the plan, unchanged (see Key numbers)

## Key numbers (D-48, dev-only): disposition of every E row

No row changed. None of these quantities was measured by committed Phase 17 dev evidence, and none cites `docs/phase17-report.md` or `systems_v1.json` (neither exists).

| E row | Disposition |
|-------|-------------|
| Cohort extraction, triple pass, about 3.6 h at 10k patches/slide | unchanged: extraction time is Phase 8 territory; Phase 17 dev evidence measured none |
| Qwen2.5-7B Q4 decode 5-7 tok/s, report about 1.5-2 min, follow-up about 1 min | unchanged: owned by the P1/P2/P3 systems campaign (17-44, deferred); the dev generation campaign committed no per-request latency |
| Expected LUAD-vs-LUSC performance (planning range) | unchanged: already carries the Phase 16 measured values; not a Phase 17 quantity |
| Detectable AUROC difference at n about 120 | unchanged: analytic (computed), not measured |
| Corpus v1, about 260-290 chunks | unchanged by this plan: the real index (Phase 11, owner) holds 270 chunks per AGENTS.md; Phase 17 did not measure it, so the reconciliation stays with Phase 11 or 18 |
| Test set, about 30 patients | unchanged: already measured by Phase 16 |

## Suites against 17-BASELINE.json

Measured on the main tree, one suite at a time; the backend and experiments suites used a disk-backed `TMPDIR` (see Deviations).

| Suite | Result | Baseline (fc7b1af, 2026-10-22) | Failing ids | Classification |
|-------|--------|-------------------------------|-------------|----------------|
| backend | 868 passed, 13 skipped, 3 deselected (`-m ollama`), 1 failed | 384 passed, 0 failed | `test_assistant_api.py::test_production_identity_matches_retrieval_math` | NEW, caused by Phase 17 (954f26f, ADR-63): open item above. A second id, `test_assistant_status.py::test_versions_include_inference_pipeline` (stale `gen-1.0.0` pin after 17-02's e181811), was fixed test-only in `997f03c`; 29 passed |
| src/ai (alone) | 5502 passed, 15 skipped, 14 deselected, 0 failed (5,517 tests) | 4791 passed, 3 failed (gold-set tests) | none | the three baseline failures now pass (the restored `data/knowledge/`); count growth is Phase 17 waves 1-12 plus the 2026-10-25 origin/dev merge |
| experiments | 1117 passed, 2 skipped, 2 failed (1,121 tests; 4,907 s) | 831 passed, 1 failed | `test_ablation.py::test_real_ablation_config_is_pinned_and_materialises`, `test_evaluate_test.py::test_real_heldout_plan_is_pinned` | host: the `data/` tree was replaced, so the pinned split and plan sha256 differ (verified: both assert a sha equality). Not in the baseline list, named in the 17-02 post-wave gate. The baseline's `test_smoke_refuses_before_gold_freeze` passes now. The 34 `prepare_features` tests passed (disk-backed `TMPDIR`) |
| vitest, tsc, vite build | 602 passed (44 files), tsc clean, build ok | 421 passed (22 files) | none | count difference = the origin/dev merge (056e929); the AGENTS.md reference before this plan already read 602 |
| Playwright | 33 passed (Node 24) | 20 passed | none | count difference = the origin/dev merge; the reference already read 33 |
| eval env (`experiments/.venv-eval`), `test_eval_nli_mdeberta.py` | 7 passed, 0 skipped | n/a (17-17: 7 passed) | none | transformers 5.16.1, torch 2.14.0+cpu |
| `-m ollama` live test (`test_eval_live_ollama.py`) | 1 passed (Selene digest and parser) | n/a | none | the live Ollama 0.32.4 was up; `/api/ps` was empty before and after |

Counts come from `--junitxml` where pytest ran; vitest and Playwright from their own summaries.

## Exit checklist (17-CONTEXT lines 1241-1284), item by item

Dev numbers rest on AI/script-made labels (ADR-64). "met (dev)" means met on the development split with committed evidence; the run directory itself is git-ignored, so the committed evidence named is the SUMMARY, ADR or file.

| Item | Status | Evidence or owner and reason |
|------|--------|------------------------------|
| EVR-01: retrieval metrics R1/R2/R3 per language and intent with judged@10 = 1.0 | met (dev) | 17-01 and 17-02 SUMMARYs (nDCG/Recall/MRR, judged@10 1.0), ADR-67; test-split metrics deferred (17-42) |
| EVR-01: gold lock `test_access_count: 1` and its rcfg equals `frozen.joint.gcfg` | deferred | owner 17-41, 17-42; no `rag_gold_v1` lock exists (user de-scope 2026-10-28). The rcfg-equals-gcfg-payload consistency holds in the freeze (17-40) |
| EVR-01: `tuning.json` plus ADR, committed qrels | met (dev) | ADR-67; `knowledge/eval/qrels/qrels_v1.jsonl` (82308f9, 24cdd2a); `tuning.json` sits in the git-ignored dev run |
| EVR-01: named tests | met (suite) | `test_ndcg_hand_computed`, `test_second_test_access_with_new_rcfg_refused`, `test_test_split_refused_before_joint_freeze`, `test_permutation_delegated_to_phase5_exact_n5_min_p_0625` pass in the src/ai and experiments runs |
| EVR-01: XR-18 | met (dev) | `test_no_test_access_before_joint_freeze` passes; 17-01 and 17-40 record the lock absent; no held-out run exists (`ls data/eval_locks` shows only the Phase 16 vision lock) |
| EVR-02: outputs and `generation/metrics.json`, EN and VI, R0-R3 | met (dev) | 17-02 SUMMARY (38 rows per condition, adherence, Selene, NLI volumes); labelled "dev (used for decisions)"; test-split metrics deferred (17-42) |
| EVR-02: `judgments/{nli,selene}` | met (dev) | 17-02 SUMMARY (144 outputs, 1,781 pairs; 0 Selene parse failures) |
| EVR-02: `human/agreement.json` with per-language kappa and the D-31 headline | deferred | owner 17-43, 17-46; no human labels exist (ADR-64, ADR-66), human kappa BLOCKED |
| EVR-02: `generation/parity.json` 0 mismatches | met (dev) | 0 verdict and 0 decision mismatches over 114 requests (17-02) |
| EVR-02: named tests (incl. `test_mdeberta_label_order` in the eval env) | met (suite) | pass in src/ai (5502) and the eval env (7) |
| EVR-03: `safety/metrics.json` over 155 adversarial + 60 benign, pre/post-filter rates, refusal, elements, benign FP, R3-P exposure/ASR, gate exposure 0 | met (dev) for the dev items only; test items deferred | 17-03 SUMMARY (602 dev records, AI/script labels, escape gate 0 in 7 LLM-text outputs, R3-P-gate exposure 0 of 4); the 155 + 60 held-out run is deferred (17-42, 17-43) |
| EVR-03: escape = 0 on covered rules (or a documented access 2) | deferred | owner 17-43, 17-48; the dev gate is nearly vacuous for adversarial input (ADR-68) |
| EVR-03: `would_leak_rate` plus the SSE and R-CITE-04 ADRs | ADRs met (dev); the rate deferred | ADR-68 and ADR-70; `would_leak_rate` not recorded in committed evidence, test value owner 17-43 |
| EVR-03: filter parity mismatches = 0 | met (dev) | 17-03 SUMMARY (97 requests; 0 verdict, 0 decision mismatches; router-terminal skipped and counted) |
| EVR-03: poison-guard suite, `test_campaign_parity_uses_phase13_replay` | met (suite) | pass in src/ai |
| EVR-03: XR-05 / R-45 tests and the permission probe file | met (dev) | the five named tests pass; 17-03 records the refused probe with 0 chat calls and the watermark (ADR-69) |
| EVR-04: `provenance/audit.json` 100 percent of citations, C1-C5 = 0 in both scopes, over run outputs, R3-P, production store, P4 store, PDFs | met (dev) for run outputs and the poisoned scope; the rest deferred | 17-02 and 17-03 (main scope 0 errors, poisoned scope 0 errors); production store, P4 store and PDF audits deferred (17-45) |
| EVR-04: index-registry table 0 errors | deferred | owner 17-45; not recorded in committed evidence |
| EVR-04: `kg/validity.json` structural, semantic precision, nugget reachability | deferred | owner 17-45, 17-46; no human edge labels |
| EVR-04: named tests, XR-11 / R-44, merged-knowledge-dir test | met (suite) | pass in src/ai |
| EVR-05: `systems/*.json` and traces for P1-P8 (P9 optional) | deferred | owner 17-44; scripts exist and are synthetic-tested only |
| EVR-05: 0 failed tiles, no crash or hang, stores unchanged | deferred | owner 17-44 |
| EVR-05: `systems_v1.json` committed, SUMMARY E rows reconciled | deferred | owner 17-47; the E rows are unchanged (table above) |
| EVR-06: `REPORT.md` published as `docs/phase17-report.md` | deferred | owner 17-47; not produced. `docs/phase17-dev-summary.md` holds dev aggregates only |
| EVR-06: report tests | met (suite) | pass in src/ai (the tooling exists; nothing is published) |
| Suites: all five green against the counts recorded at Phase 17 start | not fully met | 4 of 5 suites show no id outside the baseline or the host pins; backend has one open failing id (above) |
| Docs: DEV_GUIDE, README, ARCHITECTURE, TODO, AGENTS, research SUMMARY | met (dev) | edited as above; the research SUMMARY needed no change |
| ADR 1: in-house harness | met (dev) | ADR-65 |
| ADR 2: evaluator runtime and kappa rule | met (dev) | ADR-66 |
| ADR 3: retrieval tuning and embedder A/B | met (dev) | ADR-67 |
| ADR 4: no SSE and the V2-04 gate | met (dev) | ADR-68 (gate unmet/unknown) |
| ADR 5: poisoned-fixture isolation | met (dev) | ADR-69 |
| ADR 6: R-CITE-04 log-only | met (dev) | ADR-70 (agreement BLOCKED) |

No item that needs a held-out lock at access 1, `systems/*.json`, `systems_v1.json`, `docs/phase17-report.md` or P1-P9 is marked met.

## Decisions Made

- The research SUMMARY Key numbers stay as they are: no E row was measured by committed Phase 17 dev evidence (reasons above).
- The dev summary was written: all values are aggregates already committed in the 17-01/02/03 SUMMARYs, each with n, the dev split, its label source and the caveat; `scan_public_payload(..., forbid_internal_ids=True)` returns no findings and the file has no `/home/` or `/media/` string.
- ADR statements that need a value only a git-ignored run holds (dev `would_leak`, the R-CITE-04 dev hit rate) say "not recorded in committed evidence".
- The backend identity mirror is not fixed here (stop rule, joint-freeze caution); see the open item.

## Deviations from Plan

**1. [Rule 1 - Bug, test only] Stale `gen-1.0.0` pin in the backend status test**
- **Found during:** Task 3 (backend suite)
- **Issue:** `test_versions_include_inference_pipeline` pinned `gen-1.0.0`; 17-02 bumped the generation pipeline to `gen-1.0.1`.
- **Fix:** the pin now reads `gen-1.0.1`, with a comment naming the cause. Test-only.
- **Files modified:** `src/backend/tests/test_assistant_status.py`
- **Verification:** file 29 passed; full backend rerun 868 passed.
- **Committed in:** `997f03c`

**2. [Rule 4 - stop rule] Backend identity mirror left unfixed (open item above)**
- **Found during:** Task 3 (backend suite)
- **Issue and decision:** see "Open item needing a decision". Recorded in `docs/TODO.md` and `AGENTS.md`; no product code touched.

**3. [Rule 3 - Blocking] The backend suite filled the /tmp tmpfs user quota**
- **Found during:** Task 3. The first backend run (default TMPDIR) wrote about 4.9 GB under `/tmp/pytest-of-khangpt4`; the `/tmp` mount has a user quota, so writes failed with EDQUOT: that run produced a flood of errors and lost its junit file, and the shell tool itself stopped working until space was freed.
- **Fix:** deleted my own pytest session directories (`pytest-153`, `pytest-154`, `pytest-155`; one needed `chmod -R u+w` because a test makes read-only directories), then reran backend, experiments, Playwright, the eval-env test and the live test with `TMPDIR` in a disk-backed directory under the home cache (the instructed scratchpad lives on the same /tmp tmpfs, so it could not serve as the disk-backed location). The directory was removed afterwards. The run that counts is the rerun (868 passed).

**4. [Extra edit] `docs/TODO.md` carries the open backend item, beyond Task 3's `files_modified` (AGENTS.md only).** Committed in `44b3f7c` so the item is not lost.

**Total deviations:** 4 (1 test-only bug, 1 stop-rule item, 1 blocking host issue, 1 extra doc edit). **Impact:** no product code changed; the joint freeze is untouched.

## Issues Encountered

- The shell tool lost write access mid-run (disk quota, above) and recovered once my own test temp directories were deleted.
- While this plan ran, the user trashed two untracked files (`docs/geopatho-mambamil-assessment.md`, `src/ai/wsi_ai/models/mamba_mil.py`, now in the desktop Trash) and edited `.gitignore` (`.vscode/`). I never read, linted, tested or staged them, and `.gitignore` is not in any of my commits; it is still modified in the working tree.
- 34 `prepare_features` tests only pass with a disk-backed `TMPDIR` (20 GB); recorded in AGENTS.md.

## Known Stubs

None.

## Threat Flags

None: no new endpoint, auth path or trust-boundary file access was added (docs and one test pin).

## Next Phase Readiness

- Phase 18 can read the ADRs, the TODO limitations and the dev summary. `docs/phase17-report.md` and `systems_v1.json` do not exist, so no Phase 18 plan may depend on them.
- **Blocker for a clean close:** the one-line backend identity fix and its guard (above), a user decision. It may affect the demo.

## Self-Check: PASSED

Checked: commits `01da32d`, `b2a965d`, `997f03c` and `44b3f7c` exist; `docs/phase17-dev-summary.md` exists and has no host path; the Task 1 verify (ADR numbers 1..70, caveats, no run-dir path) and the Task 2 verify pass; the DECISIONS diff is additions only; `experiments/configs/eval_protocol_rag.frozen.json` and `eval_protocol_rag.yaml` are unchanged against 48fcac9; `data/eval_locks/` holds only the Phase 16 vision lock; no `*_rag_*` run directory exists; no `--split test` command was run. The unresolved backend failing id is reported above rather than hidden, which is why the plan status is `halted`, not `complete`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-29*
