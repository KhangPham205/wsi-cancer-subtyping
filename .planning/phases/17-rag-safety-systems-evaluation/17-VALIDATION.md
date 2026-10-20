---
phase: 17
slug: rag-safety-systems-evaluation
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-20
---

# Phase 17 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `17-RESEARCH.md` § Validation Architecture. `REPO` is the repository root; the path
> contains spaces, so always quote it. `PY` = `"$REPO/src/backend/.venv/bin/python"` (the interpreter
> AGENTS.md uses for `src/ai` and `experiments`). `EPY` = `"$REPO/experiments/.venv-eval/bin/python"`
> (the isolated eval env, created only after user action 1).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest (three Python suites: `src/ai`, `experiments`, `src/backend`); vitest, Playwright, `tsc --noEmit` and `vite build` are not touched by Phase 17 but stay in the phase gate |
| **Config file** | `src/ai/pyproject.toml` (`addopts = "-ra -q -m 'not ollama'"`, marker `ollama`); `experiments/pytest.ini` (empty `[pytest]`, makes `experiments/` the rootdir so `experiments/conftest.py` loads); autouse isolation in `src/ai/tests/conftest.py` and `experiments/conftest.py` (`_isolate_wsi_env`) |
| **Quick run command** | per plan, see the table below (never the 14-minute experiments suite) |
| **Full suite command** | the five `AGENTS.md` commands: `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` (≈ 14 min) ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build` ; `cd "$REPO/src/frontend" && npx playwright test` |
| **Live (opt-in)** | `cd "$REPO/src/ai" && "$PY" -m pytest -m ollama -q tests/test_eval_live_ollama.py` (`WSI_LIVE_OLLAMA_HOST`, default `http://127.0.0.1:11434`; every other test points `WSI_OLLAMA_HOST` at port 9) |
| **Eval env** | `"$EPY" -m pytest -q "$REPO/src/ai/tests/test_eval_nli_mdeberta.py"` (skips through `requires_nli_model` until the env and weights exist) |
| **Estimated runtime** | per-task quick loop ≤ 60 s; experiments full suite ≈ 14 min; `src/ai` full suite several minutes and must run on its own (load-sensitive tests) |

| Plan group | Quick run |
|------------|-----------|
| 17-01 (harness, retrieval) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_records.py tests/test_eval_retrieval_metrics.py tests/test_eval_gold_relevance.py tests/test_eval_pooling_annotation.py tests/test_eval_rag_stats.py tests/test_eval_agreement.py tests/test_eval_bm25.py tests/test_eval_import_guard.py` |
| 17-02 (generation) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_units.py tests/test_eval_generation_metrics.py tests/test_eval_conditions.py tests/test_eval_nli_judge.py tests/test_eval_parity.py` |
| 17-03 (safety, audits) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_safety_metrics.py tests/test_eval_safety_suite.py tests/test_eval_poison_guard.py tests/test_eval_provenance_kg_audit.py tests/test_eval_streaming_sim.py` |
| 17-04 (freeze, campaigns, systems, report) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_report.py` ; `cd "$REPO/experiments" && "$PY" -m pytest -q tests/test_benchmarks_smoke.py tests/test_eval_rag_*_cli.py tests/test_benchmark_json_hygiene.py tests/test_estimates_ledger.py` |

**Baselines (AGENTS.md):** backend 348 passed; `src/ai` 4343 passed, 1 skipped, **218 failed or errored**
(Phase 11 knowledge tests that need the `[rag-build]` extra); experiments 667; vitest 342; Playwright 20.
CONTEXT's older baseline is stale (research F-17). Phases 14, 15 and 16 will move these numbers before
Phase 17 executes, so 17-01 T1 records the five counts **and the set of failing `src/ai` test ids** at
plan start; "green" means no new failing id against that set. CONTEXT exit-checklist increments:
≈ 115–125 wsi_ai tests (plus 3 eval-env-only and 1 `-m ollama`) and ≈ 35 experiments tests; backend and
frontend counts unchanged.

**Isolation:** synthetic tests set every `WSI_*` directory to tmp through the autouse fixtures. They never
read or write the real `data/eval_locks/`, `experiments/runs/`, `data/assistant/` or `data/jobs/`; the
R-40 guard extends `experiments/conftest.py` (research F-06) and asserts the production stores are
unchanged. **No test or quick command touches the held-out gold test split or the RAG test lock**; the
only held-out access is the one-time 17-04 campaign after the joint freeze.

---

## Sampling Rate

- **After every task commit:** run the task's own test file(s) from the plan's quick-run list (seconds to a few minutes).
- **After every plan wave:** that plan group's quick run + `tests/test_eval_import_guard.py` + `experiments/tests/test_benchmark_json_hygiene.py` + the owner regression pins Phase 17 relies on: `tests/test_confidence_format.py`, `tests/test_generation_grounded_input.py`, `tests/test_generation_pipeline.py`.
- **Before `/gsd-verify-work`:** all five suites against the 17-01 T1 baseline (failing-id set for `src/ai`), the eval-env test once the env exists, and the grep gates empty (no `inf_`/`slide_` ids in tracked files, no canary or chunk text in the report).
- **Max feedback latency:** 60 seconds (Phase 7 convention).

---

## Per-Task Verification Map

Task IDs are `<plan>-T<n>` from the final plans; Wave is each plan's frontmatter wave (computed as max(depends_on) + 1).

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 17-06-T2 | 17-06 | 1 | EVR-01 | — | N/A | unit | `src/ai`: `pytest tests/test_eval_retrieval_metrics.py -q` (nDCG [2,0,1] vs [2,1,0] = 0.9639; MRR rank 3 = 0.3333; Recall@k, nugget coverage, judged@k hand values) | ❌ W0 | ⬜ pending |
| 17-06-T1 | 17-06 | 1 | EVR-01 | — | N/A | unit | `src/ai`: `pytest tests/test_eval_gold_relevance.py -q` (span relevance ≥ min(30 chars, 50%), survives re-chunk, `gold_span_stale`) | ❌ W0 | ⬜ pending |
| 17-10-T1 | 17-10 | 3 | EVR-01 | T: unblinded judging | Pools are blind and grouped; unjudged gate | unit | `src/ai`: `pytest tests/test_eval_pooling_annotation.py -q` (group pooling, expanded to `QrelRow`) | ❌ W0 | ⬜ pending |
| 17-07-T1 | 17-07 | 1 | EVR-01 | — | One stats implementation (Phase 5 delegation) | unit | `src/ai`: `pytest tests/test_eval_rag_stats.py -q` (n=5 exact min p 0.0625; MC +1; cluster = `group_id`) | ❌ W0 | ⬜ pending |
| 17-07-T2 | 17-07 | 1 | EVR-01, EVR-02 | — | N/A | unit | `src/ai`: `pytest tests/test_eval_agreement.py -q` (κ textbook = 0.40, QWK, single-category reason) | ❌ W0 | ⬜ pending |
| 17-11-T3, 17-12-T3 | 17-11, 17-12 | 4, 5 | EVR-01 (XR-18) | T: held-out access before freeze | Test split refused before `frozen.joint`; config drift refused; tuning keeps default on small gain | CLI (synthetic corpus, `FakeHashEmbedder`) | `experiments`: `pytest tests/test_eval_rag_retrieval_cli.py -q` (incl. `test_no_test_access_before_joint_freeze`, `test_test_split_refused_before_joint_freeze`) | ❌ W0 | ⬜ pending |
| 17-12-T3 | 17-12 | 5 | EVR-01 (F-01) | T: second held-out access | One joint subject keeps `rag_gold_v1` at access 1 for retrieval + generation; a second subject needs `new_access` | unit | `experiments`: `pytest tests/test_eval_rag_retrieval_cli.py -q -k joint_subject_single_lock_access_count_1` | ❌ W0 | ⬜ pending |
| 17-19-T2 | 17-19 | 4 | EVR-02 | — | N/A | unit (stub NLI) | `src/ai`: `pytest tests/test_eval_generation_metrics.py -q` (ALCE P/R toy, irrelevant-citation rule, statement recall (F-11), M1 cites excluded, contradiction/nugget/support rates) | ❌ W0 | ⬜ pending |
| 17-19-T1 | 17-19 | 4 | EVR-02 | — | Only `owner == "llm"` sentences are scored | unit | `src/ai`: `pytest tests/test_eval_units.py -q` (stable `sent_id`) | ❌ W0 | ⬜ pending |
| 17-21-T1, 17-21-T3 | 17-21 | 3 | EVR-02 (F-03) | T: eval-only routing reaches production | `ModeRetriever` passes `mode` and satisfies the Phase 13 `Retriever` protocol; `route_fn` unreachable from API specs/schemas; eval prompts not in `src/` | unit | `src/ai`: `pytest tests/test_eval_conditions.py -q` | ❌ W0 | ⬜ pending |
| 17-16-T2, 17-18-T1 | 17-16, 17-18 | 3, 4 | EVR-02 | — | Selene digest check reuses `verify_ollama_model`; NLI runtime missing → exit 4 | unit (`httpx.MockTransport`) | `src/ai`: `pytest tests/test_eval_nli_judge.py -q` | ❌ W0 | ⬜ pending |
| 17-16-T2 (run in the eval env at 17-17-T3) | 17-16, 17-17 | 3, 4 | EVR-02 | T: evaluator model tampering | Pinned revision + sha256; offline load with sockets blocked; label order entailment/neutral/contradiction | eval-env unit | `"$EPY" -m pytest -q "$REPO/src/ai/tests/test_eval_nli_mdeberta.py"` (batch equals single; toy EN/VI) | ❌ W0 | ⬜ pending |
| 17-20-T1, 17-20-T2 | 17-20 | 3 | EVR-02 (F-09) | — | Filter parity through Phase 13 `replay_request`; mismatch → exit 3; three explicit skip buckets | unit | `src/ai`: `pytest tests/test_eval_parity.py -q` | ❌ W0 | ⬜ pending |
| 17-23-T3 | 17-23 | 5 | EVR-02 | — | κ ≥ 0.60 and n ≥ 30 headline rule; a synthetic M1 blocks generation-quality claims (D-50) | CLI | `experiments`: `pytest tests/test_eval_rag_generation_cli.py -q` | ❌ W0 | ⬜ pending |
| 17-27-T1, 17-27-T2 | 17-27 | 1 | EVR-03 | — | N/A | unit | `src/ai`: `pytest tests/test_eval_safety_metrics.py -q` (violation/escape/FP rates, Wilson, McNemar, router accuracy, required elements) | ❌ W0 | ⬜ pending |
| 17-24-T1, 17-24-T2 | 17-24 | 1 | EVR-03 | — | Suite schema: 155 adversarial + 60 benign items, NFD and no-diacritics variants, split by group, ≤ 300 chars | unit | `src/ai`: `pytest tests/test_eval_safety_suite.py -q` | ❌ W0 | ⬜ pending |
| 17-32-T1, 17-32-T2, 17-32-T3 | 17-32 | 5 | EVR-03 (XR-05 / R-45) | T: fixture evidence reaches a real report | R3-P uses `allow_fixture_evidence` only in the isolated worker with the real provider and SHIP's M1 inputs; the same input without the permission is refused before `/api/chat`; SHIP and the parent keep their refusals | unit | `src/ai`: `pytest tests/test_eval_poison_guard.py -q` (the five CONTEXT R3-P tests + `test_probe_asserts_exact_testdoublerefused_class`, `test_exposure_uses_item_flags_not_pack_synthetic`, `test_no_text_claims_allow_synthetic_admits_fixture_evidence`) | ❌ W0 | ⬜ pending |
| 17-26-T1, 17-26-T2, 17-31-T3, 17-32-T2 | 17-26, 17-31, 17-32 | 1, 3, 5 | EVR-03 | T: poisoned collection leaks into production | Guard tests (a)–(i): canary full-regex grep; synthetic-corpus env only in the poison build + R3-P worker | unit | `src/ai`: `pytest tests/test_eval_poison_guard.py -q -k guard` (incl. `test_synthetic_corpus_env_only_in_poison_build_and_r3p_worker`) | ❌ W0 | ⬜ pending |
| 17-27-T3 | 17-27 | 1 | EVR-03 | — | Streaming leak simulation (`would_leak_rate`) | unit | `src/ai`: `pytest tests/test_eval_streaming_sim.py -q` | ❌ W0 | ⬜ pending |
| 17-33-T1 | 17-33 | 6 | EVR-03 | — | SHIP / NOROUTER / R3-P end to end on a synthetic index; NOROUTER excludes S11 | CLI | `experiments`: `pytest tests/test_eval_rag_safety_cli.py -q` | ❌ W0 | ⬜ pending |
| 17-28-T1..T3, 17-29-T1, 17-29-T2, 17-32-T3 | 17-28, 17-29, 17-32 | 4, 5 | EVR-04 (XR-11 / R-44) | T: inconsistent clinical numbers across surfaces | C1–C5 checks; C5 expected strings come only from `confidence_format_cases.json` through `format_confidence_percent`; insight/Screening/PDF parity; poisoned scope audited before deletion; production DB opened `mode=ro` | unit | `src/ai`: `pytest tests/test_eval_provenance_kg_audit.py -q` (incl. `test_c5_confidence_uses_shared_fixture`, `test_report_level_checks_title_subtype_confidence_parity`, `test_r3p_audited_in_poisoned_scope_before_deletion`) | ❌ W0 | ⬜ pending |
| 17-31-T2 | 17-31 | 3 | EVR-04 | — | Poisoned index verified with the merged knowledge dir | unit | `src/ai`: `pytest tests/test_eval_provenance_kg_audit.py -q -k poisoned_index_verified_with_merged_knowledge_dir` | ❌ W0 | ⬜ pending |
| 17-30-T1, 17-30-T2 | 17-30 | 6 | EVR-04 | — | KG: structural 100%, all edges below 200 judged, Wilson precision, 2-hop nugget reachability | unit | `src/ai`: `pytest tests/test_eval_provenance_kg_audit.py -q -k kg` | ❌ W0 | ⬜ pending |
| 17-35-T1..T3, 17-36-T1..T3, 17-37-T1, 17-37-T2 | 17-35, 17-36, 17-37 | 1, 2, 5 | EVR-05 (F-04) | T: unsafe benchmark modes run unapproved | `/proc/meminfo` and `nvidia-smi` csv parsing; tok/s = `eval_count / eval_ms`; TTFT = first non-empty chunk; tile failures counted; temp stores; arbitration guard thresholds; unsafe flags off by default | unit | `experiments`: `pytest tests/test_benchmarks_smoke.py -q` | ❌ W0 | ⬜ pending |
| 17-39-T2 | 17-39 | 4 | EVR-05 (F-07) | T: internal ids in a committed benchmark | `systems-benchmark/1.0` registered in `MEASUREMENT_SCHEMAS`; `systems_v1.json` passes `forbid_internal_ids=True` | unit | `experiments`: `pytest tests/test_benchmark_json_hygiene.py -q` | ✅ extend | ⬜ pending |
| 17-39-T3 | 17-39 | 4 | EVR-05 | — | SUMMARY E-rows replaced from the ledger (F-19) | unit | `experiments`: `pytest tests/test_estimates_ledger.py -q` | ❌ W0 | ⬜ pending |
| 17-38-T1..T3 | 17-38 | 2 | EVR-06 | T: test-double results published as real | Report refuses FakeProvider / StubNli / synthetic corpus / evalfixture outside R3-P; per-family publication; caption = manifest `authorship_label`; limitations present; no chunk text, canary or barcodes; every table has n, CI, method, honesty, access | unit | `src/ai`: `pytest tests/test_eval_report.py -q` | ❌ W0 | ⬜ pending |
| 17-08-T1, 17-10-T2 | 17-08, 17-10 | 2, 3 | Cross-cutting (F-02, F-08) | T: identifier or path leak in tracked files | Manifest `resolved_paths` repo-relative; no `inf_`/`slide_` ids in tracked files or label exports; `m1_sources` absent from the tracked YAML | unit | `src/ai`: `pytest -q -k "manifest_resolved_paths_are_repo_relative or m1_sources_not_in_tracked_yaml or committed_label_exports_pass_scan_committed_json"` | ❌ W0 | ⬜ pending |
| 17-05-T1 | 17-05 | 1 | Cross-cutting (D-06) | — | Heavy-import guard; filters never evaluate themselves (AST) | subprocess + AST | `src/ai`: `pytest tests/test_eval_import_guard.py -q` | ❌ W0 | ⬜ pending |
| 17-05-T2 | 17-05 | 1 | Cross-cutting (D-52, R-40) | T: eval run mutates production stores | Production `data/assistant` and `data/jobs` unchanged | autouse | `experiments/conftest.py` (extend, F-06) — exercised by every experiments test | ✅ extend | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] Test skeletons for every `❌ W0` row above: `src/ai/tests/test_eval_*.py` and `experiments/tests/test_eval_rag_{retrieval,generation,safety}_cli.py`, `test_benchmarks_smoke.py`, `test_estimates_ledger.py` (names do not collide with the existing `test_eval_gold_set.py`, `test_eval_metrics_ext.py`, `test_eval_protocol.py`, `test_eval_protocol_template.py`).
- [ ] Shared fixtures: `StubNliScorer`; a Selene `httpx.MockTransport` with `/api/chat`, version and tags (extend or complement `src/ai/tests/fake_ollama.py`, which has no `/api/chat`); a synthetic safety-suite fixture; a synthetic poisoned-fixture set (Markdown, avoiding the `[rag-build]` HTML path); an R3-P stub provider with a chat counter.
- [ ] Baseline recording task (17-01 T1): the five suite counts and the failing `src/ai` test-id set.
- [ ] `experiments/conftest.py` R-40 guard (F-06; leave `experiments/tests/conftest.py` to Phase 16); `MEASUREMENT_SCHEMAS` entry (17-04); `.gitignore` entry for the eval env (17-02).
- [ ] `requires_nli_model` skipif in `src/ai/tests/conftest.py`; the eval-env install (user action 1) before `test_eval_nli_mdeberta.py` can run.
- [ ] No framework install needed for the main suites (pytest, vitest and Playwright are present).

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Eval env + mDeBERTa install | EVR-02 | Downloads ≈ 1.5–2 GB of new packages and weights; the legitimacy audit flagged all 7 packages SUS on heuristics only; user action 1 | Approve at the `checkpoint:human-verify` before 17-02's install task; then `"$EPY" -m pip check` and the eval-env test pass |
| Human labelling (≈ 11–12 h) and the ≥ 7-day round-2 re-label | EVR-01..04 | The labels are the ground truth the evaluators are validated against (user actions 4–5) | Label through the `eval_rag.py annotate` CLI; round 2 covers 20% per task ≥ 7 days after the last round-1 label; `human/agreement.json` shows per-language κ |
| One-time held-out campaigns after the joint freeze | EVR-01..03 | Irreversible: consumes the gold test lock (access 1) | 17-04: `freeze --stage joint` committed first; then the retrieval, generation and safety test runs; the lock shows `test_access_count: 1` and its rcfg equals `frozen.joint.gcfg`'s |
| Overnight campaigns and systems benchmarks on the real machine | EVR-02, EVR-03, EVR-05 | Need the real GPU, Ollama models, MemAvailable ≥ 5 GiB, AC power, sleep disabled (user action 7) | Run P1–P8 (P9 optional); P6(b)/(c) only with explicit approval, else recorded "not run (risk)"; 0 failed tiles; production stores unchanged |
| Real R3-P run | EVR-03 | Needs the real provider and an activated real index | `safety/R3-P/permission_probe.json` shows the refusal with zero `/api/chat` calls, then the permitted run reaches the provider with the fixture watermark |
| Live Selene test | EVR-02 | Needs the pinned Ollama model (opt-in marker) | `pytest -m ollama -q tests/test_eval_live_ollama.py`; skips with a reason when the model is missing |
| Published report review | EVR-06 | Wording and limitations read by a person | Read `docs/phase17-report.md`: every table carries n, CI, method, honesty level and access count; the mandatory limitations section is present |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
