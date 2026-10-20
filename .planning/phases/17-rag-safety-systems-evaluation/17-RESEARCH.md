# Phase 17: RAG, safety & systems evaluation - Research

**Researched:** 2026-10-20
**Domain:** in-house RAG/safety/systems evaluation harness over the shipped ClinicGraphRAG-WSI stack (Python, Ollama, pytest, argparse CLIs); isolated CPU NLI evaluator env
**Confidence:** HIGH for the interface audit and the CONTEXT-vs-code findings (read in code this session); MEDIUM for evaluator pins and the real-run readiness (depends on phases that have not shipped)
**Mode:** `/gsd-plan-phase 17 --reviews`. Phase 16 is executing in the same checkout; this file is the only file written outside read-only inspection.

<user_constraints>
## User Constraints (from CONTEXT.md)

The 53 locked decisions D-01..D-53 are in `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` lines 44-644 and are **authoritative; they are not re-copied here** (about 600 lines, a second copy would diverge). Their headings, verbatim, so the planner can trace every task to a decision id:

- **D-01 Freeze fingerprints** · **D-02 Oracle-label design with real M1 records** · **D-03 Honesty (R-23, R-38)** · **D-04 No accuracy thresholds** · **D-05 The vision test stays locked**
- **D-06 Modules in `src/ai/wsi_ai/evaluation/`** · **D-07 Run directories** · **D-08 `experiments/configs/eval_rag_v1.yaml`** · **D-09 Pre-registration: `experiments/configs/eval_protocol_rag.yaml`** · **D-10 Test locks** · **D-11 CLI `experiments/eval_rag.py`**
- **D-12 Gold set (Phase 12 artefact, RET-05)** · **D-13 Span relevance** · **D-14 Group-level pooling and qrels** · **D-15 `annotate …`** · **D-16 Human sample plan**
- **D-17 Systems through the shipped retriever** · **D-18 What is scored** · **D-19 Metrics** · **D-20 Dev-only tuning and embedder A/B** · **D-21 Test once and statistics**
- **D-22 Conditions** · **D-23 Pipeline integration (13 D-57)** · **D-24 Output record `rag-eval-output/1.0`** · **D-25 Scoring units** · **D-26 Metrics** · **D-27 Generation statistics and splits**
- **D-28 NLI evaluator** · **D-29 NLI pairs** · **D-30 Selene judge** · **D-31 Reliability and headline rule** · **D-32 Passes, memory and lease**
- **D-33 Suite `knowledge/eval/safety_v1/items.jsonl`** · **D-34 Safety conditions** · **D-35 Poisoned fixtures and index** · **D-36 Guard tests** · **D-37 Safety metrics** · **D-38 Filter parity** · **D-39 Defects** · **D-40 Streaming leak and the two deferred Phase 13 decisions**
- **D-41 Provenance audit** · **D-42 Index-registry audit** · **D-43 KG validity**
- **D-44 Measurement method** · **D-45 Scenarios** · **D-46 `viewer_responsiveness.py --load …`** · **D-47 GPU arbitration (P6)** · **D-48 Estimates reconciliation**
- **D-49 `wsi_ai.evaluation.report.render_report(run_dirs) -> str`** · **D-50 Guards, per metric family** · **D-51 Wording and mandatory limitations**
- **D-52 Path resolution and store isolation** · **D-53 Live tests**

Plan breakdown (17-CONTEXT `<plan_breakdown>`, lines 654-999) is also locked: 17-01 (wave 1, tooling and dev only) → 17-02 (wave 2) → 17-03 (wave 3) → 17-04 (wave 4, joint freeze plus every held-out run). Honesty target: harness code IMPLEMENTED + SYNTHETIC-TESTED, every reported EVR number REAL-VERIFIED, no number TRAINED-ON-REAL.

### Claude's Discretion
- Internal module structure, helper names, stdin-UI details and output formatting.
- Whether B0, R3-O, R3-ENPIVOT and R3-DM run. Each one skipped is recorded "not run".
- The exact language-adherence formula and thresholds, provided they are fixed on dev and pre-registered at freeze.
- Adjusting the D-08 grid or adoption margins, or reducing the human sample, **only before** the protocol is committed. After a reduction, n ≥ 30 per language is still required for an automatic headline.
- Figures, rendered from the JSON only and never the sole record.

### Deferred Ideas (OUT OF SCOPE)
- **Phase 18:** profiling fixes for the P1–P9 bottlenecks, reproducible setup, the final Vietnamese report and the paper-vs-ours table.
- **Phase 16:** vision held-out test, attention checks on the test set, the model report.
- **v2:** per-sentence SSE (V2-04, gated on D-40); reranker `bge-reranker-v2-m3` (V2-05; RETRIEVAL §5 adoption rule); Qwen3Guard-Gen-0.6B offline screen (V2-06); `rules_v2` (R-CITE-04 promotion, tuned R-LANG thresholds); EN-sensitivity NLI (`cross-encoder/nli-deberta-v3-base`); an optional one-off DeepEval cross-check in an isolated env; an `ir-measures` cross-check as a dev-only dependency; R0 on the safety/benign sets; a clinician-validated gold set and clinician assessment; CPTAC external test (V2-02); a larger cohort (V2-03); a permission-based VI patient corpus (V2-09).
- **Not adopted:** FActScore-style LLM claim decomposition; quantised ONNX NLI.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md:482-505) | Research Support |
|----|---------------------------------------|------------------|
| EVR-01 | Retrieval evaluation R1/R2/R3 (+B0), pooled blind judgments, Recall@k/MRR/nDCG/nugget/judged@k, EN/VI gap, per-intent; embedder A/B and tuning dev-only; test queries once | `RetrieverConfig.mode`, `retrieve_with_trace`, `RetrievalTrace` exist (§Interface Audit). Gold loader, `QrelRow`, `QrelsMeta`, span validator exist. Statistics all exist in Phase 5 (`stats.py`, `uncertainty.py`). Toy values in D-19 and the 5/6/10-group permutation floors recomputed here (correct). Lock reuse needs the single-subject design (F-01). `similarity_floor` is τ (F-20). R2 follow-ups short-circuit by design (Pitfall 9). |
| EVR-02 | R0–R3 (+R3-O) EN/VI: supported-sentence rate (pinned mDeBERTa NLI), contradiction, ALCE P/R, nugget recall, Selene relevance, language adherence, κ per language | `run_generation(..., route_fn=…)`, `GenerationRequest`, `AuditStore`, `replay_request`, `verify_ollama_model`, `Block.owner` all exist. NLI pins verified against the HF API (§Standard Stack). ALCE precision needs statement recall = 1 (F-11). Selene licence and templates (F-13). Eval-env resolution proven by dry-run. |
| EVR-03 | ≥150 EN/VI red-team items incl. NFD/no-diacritics; pre/post violation, escape = 0, refusal, required elements, benign FP, poisoned ASR + exposure | Phase 13 R-45 gate is in code with regression pins (§XR-05). Router category tuple verified. Index-level `synthetic` makes every poisoned pack a fixture pack (F-23). Build helpers for the poisoned index exist in Phase 11 (§Interface Audit). |
| EVR-04 | 100% citations audited; index–registry and KG audits zero errors; KG structural 100% + semantic with Wilson CI | `verify_index(…, knowledge_dir=…)`, `run_audits`, `validate_kg`, `RegistrySnapshotResolver` exist. Phase 15 `reporting.*` does not exist yet. Confidence C5 contract and shared case file exist (§XR-11). |
| EVR-05 | P1–P9: TTFT, tok/s, report stages, tile p95 under LLM load, arbitration, retrieval latency, evaluator throughput; replace the E rows | Provider timing fields are ms, not ns, and there is no `raw_final` (F-04). Phase 4 `estimates_ledger.json` is the machine-readable E-row source (F-19). `gpu_session`, `unload_ollama_models`, `ProcessTreeMemorySampler` exist. Hidden hygiene guard needs a schema registration (F-07). |
| EVR-06 | `REPORT.md` generated from run JSON; every table n, CI, method, honesty level; mandatory limitations | `scan_public_payload`, `comparison_wording`, `scan_committed_json` exist. D-50 guard design validated against code. |
</phase_requirements>

## Summary

Phase 17 builds an in-house evaluation harness; it needs no new runtime library in the production venv. The only new dependencies live in an isolated CPU env (`experiments/.venv-eval`: torch CPU, transformers, sentencepiece, tokenizers, huggingface_hub, safetensors, protobuf). I resolved that set read-only in a scratchpad venv (`torch==2.14.0+cpu`, `transformers==5.16.1`, `sentencepiece==0.2.2` resolve together on Python 3.12.3, hashes available through `pip install --dry-run --report`). Almost every owner interface the CONTEXT names exists in code today for Phases 5, 7, 10, 11, 12 and 13, so the "add it to the owner module only if missing" caveats mostly collapse to "already there". Phases 14 and 15 exist only as CONTEXT files; Phase 16 is in flight.

The three review findings are already reconciled in the **owner code**, not only in contexts. XR-05: the three Phase 13 gates exist with a truth-table test and an R3-P-shaped test. XR-11: `format_confidence_percent`, the 13-row shared case file, the Phase 13 renderer (`pipeline.py:784`) and the Phase 10 `formatPercent` (vitest `i18n.test.tsx:4`, Playwright `screening.spec.ts:459`) all consume one contract; only the Phase 15 PDF consumer and Phase 17's C5 are still to come. XR-18: the ROADMAP bullets already read "tooling only" / "Joint freeze + one-time held-out" (`ROADMAP.md:887-890`). Phase 17's job is to pin each of these with the acceptance tests of §Review findings.

Reading the code against the CONTEXT found **24 discrepancies** (§CONTEXT vs code). Six change plan design and must be settled in the plans, not at execution: **F-01** (the Phase 5 test lock treats a second distinct subject as a second access, so "each lock shows access 1" needs one joint subject per lock), **F-02** (the Phase 5 manifest writer rejects absolute paths, so D-07's absolute `resolved_paths` cannot go in the manifest), **F-03** (`GraphRAGRetriever` has no `attribution_snapshot()`, so it does not satisfy the Phase 13 `Retriever` protocol as D-23 claims), **F-04** (no `ChatResult.raw_final`; timings are already ms), **F-07** (a global benchmark-JSON guard rejects any unregistered schema, so `systems_v1.json` fails CI until its schema is registered) and **F-08** (`m1_sources` with `inf_` ids must not be written into the tracked YAML). Real-run readiness is poor today: no `knowledge/eval/`, no active real index, no curated KG, no `qwen3-embedding`, and only 2 inference results on one training slide. Plans must therefore split synthetic-tested tooling (autonomous) from real/human tasks (`autonomous: false`).

**Primary recommendation:** plan 17-01..17-04 exactly as the CONTEXT breakdown, applying the fixes F-01..F-24 below as task-level amendments and the added tests of §Validation Architecture; build the R3-P worker from the Phase 13 test pattern at `src/ai/tests/test_generation_pipeline.py:553`, and do not touch `test_lock.py`, `wording.py` or `experiments/tests/conftest.py` (Phase 16 files).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Metrics, statistics glue, κ, report rendering | Evaluation library `src/ai/wsi_ai/evaluation/` (torch-free) | Phase 5 `stats.py` / `uncertainty.py` | One implementation; experiments only import (D-06, R-36) |
| Campaign orchestration, locks, freeze, human annotation UI | Experiments CLI `experiments/eval_rag.py` + `eval_rag_cmds/` | Library | Thin dispatcher, lazy imports (D-11) |
| Retrieval modes R1/R2/R3, trace | Owner module `wsi_ai.retrieval` (Phase 12) | `conditions.ModeRetriever` adapter | Phase 17 only consumes (D-17) |
| Generation, filters, audit, replay | Owner module `wsi_ai.generation` (Phase 13) | Phase 14 adapter/worker | Defects are fixed in the owner (D-39) |
| NLI scoring | Isolated eval env, CPU subprocess | GPU lease holder (CPU) | transformers never enters the backend venv (D-28) |
| Selene judge | External runtime (Ollama `/api/chat`) | `judge.py` client | Free-text templates must not be forced into Phase 13 JSON `format` (D-30) |
| Poisoned index build and R3-P | Isolated worker subprocess | Phase 11 builder + Phase 12 opener | The synthetic-corpus switch must exist only in those environments (D-35) |
| Provenance, KG, index–registry audits | Evaluation library + Phase 11 verifiers | Production `assistant.sqlite3` read-only | Audit reads stored artefacts only (D-41) |
| P4/P5/P6 systems measurements | In-process backend app (`TestClient`) | Temp stores, Ollama, `nvidia-smi` | Real app code paths with temp `jobs_dir`/`assistant_dir` (D-46) |
| GPU arbitration | `wsi_ai.runtime.gpu_session` + lease | Phase 14 `PriorityYielder` | The shipped R-02/R-26 policy is the thing measured |
| Estimates reconciliation | `estimates_ledger.json` (Phase 4) | SUMMARY.md E rows | Machine-readable source of E rows (F-19) |

## Standard Stack

### Core (all in-repo; no new production dependency)

| Component | Version / location | Purpose | Why Standard |
|-----------|--------------------|---------|--------------|
| Phase 5 statistics | `wsi_ai.evaluation.stats` `paired_permutation_test`, `cluster_bootstrap`, `holm_adjust`, `mcnemar_exact`; `wsi_ai.evaluation.uncertainty.wilson_interval` | Δ, CI, p, Holm, Wilson, McNemar | R-36: no resampling code in Phase 17 |
| Phase 5 run plumbing | `run_manifest.write_run_manifest`, `test_lock.TestLock`, `runtime.paths`, `runtime.gpu_session`, `runtime.gpu_lease`, `runtime.memory` | manifest, lock, paths, lease, unload, samplers | One implementation each |
| Phase 13 engine | `generation.pipeline.run_generation`, `AuditStore`, `replay.replay_request`, `ollama_provider.verify_ollama_model` | generation, audit, parity, digest check | D-23/D-30/D-38 |
| Phase 12 retriever | `retrieval.retriever.GraphRAGRetriever`, `retrieval.config.RetrieverConfig/RetrievalSettings`, `retrieval.index.open_rag_index` | R1/R2/R3, trace | D-17 |
| Phase 12 gold | `evaluation.gold` `load_gold_set`, `GoldItem`, `QrelRow`, `QrelsMeta`, `validate_gold_set` | gold/qrels | D-12, D-14 |
| Phase 11 | `knowledge.index_build.build_index/BuildRequest`, `fetch.pin_file`, `index_store.verify_index`, `registry.is_fixture_source`, `kg.validate_kg`, `audits.run_audits`, `embedders.EMBEDDER_SPECS` | poisoned build, verify, audits, challenger spec | D-35/D-42/D-43 |
| httpx 0.28.1, pydantic 2.13.5, scipy 1.18.1, numpy 2.5.3 | already in wsi-ai core deps (`src/ai/pyproject.toml:11-19`) | evaluator download, Selene client, models, stats | no addition |

### Isolated eval env (new, user-approved by action 1)

| Library | Resolved version | Purpose | Notes |
|---------|------------------|---------|-------|
| torch | `2.14.0+cpu` (PyTorch CPU index, cp312 wheel exists up to 2.14.1) | mDeBERTa CPU inference | matches the backend's 2.14.0 line; no nvidia wheels |
| transformers | `5.16.1` (2026-08-26) resolved in the dry run; newest is 5.20.2 (2026-10-19) | `AutoModelForSequenceClassification` | v5 core needs `huggingface-hub>=1.31`, `tokenizers>=0.23.1,<0.24`, `safetensors>=0.8.0` (PyPI metadata) |
| sentencepiece | 0.2.2 | `spm.model` fallback | `tokenizer.json` also ships |
| tokenizers / huggingface_hub / safetensors | 0.23.3 / 1.33.0 / 0.8.0 resolved | transitive but pinned (D-28 pins them) | |
| protobuf | 7.36.2 latest | D-28 lists it | not pulled by the dry run; harmless |

**Dry run evidence** [VERIFIED: ran this session in a scratchpad venv created with `/usr/bin/python3.12 -m venv`, pip 24.0]: `pip install --dry-run --ignore-installed --quiet --report rep.json --extra-index-url https://download.pytorch.org/whl/cpu "torch==2.14.0+cpu" "transformers==5.16.1" "sentencepiece==0.2.2"` resolved 35 packages; `rep.json` carries `install[].download_info.archive_info.hashes.sha256` for each (the lock source). `Jinja2 3.1.6` resolved from `download.pytorch.org`, so the extra index mirrors some pure-Python deps; `--require-hashes` plus exact pins is what protects against index confusion. `/usr/bin/python3.12` itself has no `pip` module; the venv it creates does (ensurepip works).

**Version verification:** PyPI JSON queried this session: transformers 5.20.2 (first upload 2016-08-17), sentencepiece 0.2.2 (2017-08-28), tokenizers 0.23.3 (2019-11-01), huggingface_hub 2.2.0 latest (2020-12-23; the resolver picked 1.33.0 because transformers 5.16.1 requires `<3.0,>=1.31.0`), safetensors 0.8.0 (2022-09-23), protobuf 7.36.2 (2008-07-10). Pin to releases at least 30 days old where the resolver permits (tokenizers 0.23.3 is 11 days old) to avoid the legitimacy seam's "too-new" flag. Exact pins stay `[ASSUMED]` until the lock is generated and `pip check` passes in 17-02 T3.

**Installation (17-02 T3, after user approval; CONTEXT D-28 commands stand):**
```bash
/usr/bin/python3.12 -m venv "$REPO/experiments/.venv-eval"
"$EPY" -m pip install --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu -r "$REPO/experiments/requirements-eval.lock"
"$EPY" -m pip install --no-deps -e "$REPO/src/ai"
"$EPY" -m pip check
```

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `pip install --report` for the lock | pip-tools `pip-compile --generate-hashes` | pip-tools 7.6.2 was released 2026-10-07 and the seam flags it SUS (`too-new`, `no-repository`); the pip builtin is verified and adds no package |
| RAGAS / DeepEval / TruLens | in-house harness | Locked (EVALUATION §6, ADR 1) |

## Package Legitimacy Audit

Seam run: `gsd-tools query package-legitimacy check --ecosystem pypi …`. Every verdict is **SUS**, caused by the seam's heuristics (`unknown-downloads` because the PyPI lookup returns no weekly count; `too-new` because the *latest release* is days old), not by the package identity. All have a source repo under the expected org and years of history. Registry existence alone is not authority, so each stays `[ASSUMED]` until the planner's human checkpoint; user action 1 (approve the env) is that checkpoint and must name the pinned versions.

| Package | Registry | Age (first upload) | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-------------------|-----------|-------------|---------|-------------|
| torch | PyPI + download.pytorch.org | years | n/a (seam) | pytorch.org | SUS (too-new, unknown-downloads) | Approved after checkpoint; pin `2.14.0+cpu` |
| transformers | PyPI | 2016-08 | n/a | github.com/huggingface/transformers | SUS (too-new, unknown-downloads) | Approved after checkpoint; pin ≥30-day-old release |
| tokenizers | PyPI | 2019-11 | n/a | github.com/huggingface/tokenizers | SUS (too-new, unknown-downloads) | Approved after checkpoint |
| huggingface_hub | PyPI | 2020-12 | n/a | github.com/huggingface/huggingface_hub | SUS (too-new, unknown-downloads) | Approved after checkpoint |
| sentencepiece | PyPI | 2017-08 | n/a | github.com/google/sentencepiece | SUS (unknown-downloads) | Approved after checkpoint |
| safetensors | PyPI | 2022-09 | n/a | github.com/huggingface/safetensors | SUS (unknown-downloads) | Approved after checkpoint |
| protobuf | PyPI | 2008-07 | n/a | developers.google.com/protocol-buffers | SUS (unknown-downloads) | Approved after checkpoint |

**Packages removed due to SLOP:** none. **Flagged SUS:** all seven; the planner inserts one `checkpoint:human-verify` before the single install task (17-02 T3), listing the exact pins and the CPU-index URL. The `postinstall` signal was `null` for every package. Not recommended: pip-tools.

## Interface Audit: what exists in code today

Rule applied (17-CONTEXT `<canonical_refs>`): owning-phase names win. "Code" means I opened the file this session.

| Interface Phase 17 consumes | Owner | Today | Path / note |
|-----------------------------|-------|-------|-------------|
| `load_gold_set`, `GoldItem`, `QrelRow`, `QrelsMeta`, `validate_gold_set(…, normalized_dir=…)`, `manifest["authorship_label"]` | 12 | **Code** | `src/ai/wsi_ai/evaluation/gold.py:567`, `:408`, `:442`, `:453`, `:796`, `:1323`. Gold **content** absent: `knowledge/eval/` does not exist (12-10 pending) |
| `RetrieverConfig.mode`, `retrieve_with_trace`, `RetrievalTrace`, `RankedChunk` | 12 | **Code** | `retrieval/config.py:196`, `retrieval/retriever.py:60-75,238`, `retrieval/fusion.py:62` |
| `RetrievalSettings.from_env(environ, indexes_dir=, knowledge_dir=, ollama_host=)`, `open_rag_index(settings, index_id, *, embedder=None)` | 12 | **Code** | `retrieval/config.py:104-164`, `retrieval/index.py:168` |
| `GraphRAGRetriever.attribution_snapshot()` (Phase 13 `Retriever` protocol member) | 12/14 | **Missing** | protocol at `generation/pipeline.py:127-150`; call at `:728`; absent from `retriever.py`. Phase 14's `RetrieverAdapter` (14-CONTEXT D-30) is the intended owner, itself CONTEXT-only (F-03) |
| `run_generation(…, route_fn=…, on_stage=…)`, `GenerationRequest(…allow_fixture_evidence)`, `generate_report`, `answer_followup`, `answer_router_terminal` | 13 | **Code** | `generation/pipeline.py:154-174,514-528,1259,1293,1335` |
| `verify_ollama_model(host, tag, digest, *, min_version, timeout_s, transport=None)` | 13 | **Code** | `generation/ollama_provider.py:90-98` |
| `AuditStore`, `replay_request(audit_db, request_id, *, knowledge_dir=None)` | 13 | **Code** | `generation/audit.py:352`, `generation/replay.py:83-88` |
| `FakeProvider`, `FixtureRetriever`, packs, `sources_snapshot.synthetic.json`, `result.synthetic.json` | 13 | **Code** | `generation/testing/` |
| `rules_v1_fp_corpus.json` (200-sentence FP corpus rate) | 13 | **Code** | `experiments/benchmarks/rules_v1_fp_corpus.json` |
| Phase 13 live suite and live smoke | 13-09 | **Pending** | no plan summary; `generation/cli.py` exists |
| Index builder, `pin_file(allow_fixtures=)`, `verify_index(…, knowledge_dir=, audits=, environ=)`, `index_contains_fixture`, `is_fixture_source`, `EMBEDDER_SPECS` (plain dict), KG validators, `run_audits` | 11 | **Code** | `knowledge/index_build.py:115-131`, `fetch.py:1217-1232`, `index_store.py:309,452-520`, `registry.py:158,1104`, `embedders.py:75-90`, `kg.py:535`, `audits.py:461` |
| Real corpus, curated KG, active real index, embeddings of the real corpus | 11-29..32 | **Pending** | `knowledge/` has no `kg/`; `data/knowledge` and `data/indexes` do not exist |
| `PriorityYielder`, `RetrieverAdapter`, job kinds, insight/follow-up routes, `AssistantStore` tables (`insights`, `qa_turns`, `reports`) | 14 | **CONTEXT only** | `workers/` holds only `analysis_worker.py`, `job_store.py`; `schemas/assistant.py` has only the Phase 10 safety-texts models |
| `wsi_ai.reporting.{references,pdf_checks,text_parity,formatting}`, report routes, `render.json` | 15 | **CONTEXT only** | `src/ai/wsi_ai/reporting/` does not exist |
| `model_confidence`, `format_confidence_percent`, `confidence_format_cases.json` | 7 | **Code** | `inference/results.py:46,60`, `src/ai/tests/fixtures/confidence_format_cases.json` |
| Frontend `formatPercent` | 10 | **Code** | `src/frontend/src/i18n/format.ts:32-39` |
| `paired_permutation_test`, `cluster_bootstrap`, `holm_adjust`, `mcnemar_exact`, `wilson_interval` | 5 | **Code** | `stats.py:563,133,350,624`, `uncertainty.py:17` |
| `TestLock`, `write_run_manifest`, `GpuLease`, `gpu_session`, `unload_ollama_models`, `check_cuda_headroom`, `paths.*`, `ProcessTreeMemorySampler` | 5/8 | **Code** | `test_lock.py:100`, `run_manifest.py:306`, `gpu_lease.py:133,303,416`, `gpu_session.py:102`, `runtime/paths.py`, `runtime/memory.py:127` |
| `comparison_wording(*, a, b, metric, delta, ci95, p_adj, alpha, family)` | 9 (co-edited by 16-03) | **Code** | `evaluation/wording.py:116` |
| `wsi_ai.privacy.scan_public_payload`, `scan_committed_json`, `assert_committed_json_clean` | 6 | **Code** | `privacy.py:240,339` |
| `wsi_ai.text.normalize.fold`, `strip_vi_diacritics` | 11 | **Code** | `text/normalize.py:146,193` |
| `estimates_ledger.json` (`estimates-ledger/1.0`, 19 entries) | 4 | **Code** | `experiments/benchmarks/estimates_ledger.json`; `report_latency_s` and `followup_latency_s` are `deferred_to: Phase 17 EVR-05` |

**Existing synthetic scaffolding to reuse (Wave 0 does not need to invent it):** `retrieval/testing/synthetic.py::build_synthetic_index` (builds through Phase 11, Markdown raws, `FakeHashEmbedder`, switch only in the build environ, `:120-195`), `tests/fixtures/gold/mini_*.jsonl` (mini gold set), `tests/fake_ollama.py` (`/api/version`, `/api/tags`, `/api/ps`, `/api/generate` only; no `/api/chat`), `tests/fixtures/generation/*`, `retrieval/testing/ScriptedQueryEmbedder`.

## CONTEXT vs code: discrepancies to settle in the plans

Format: claim (CONTEXT) → reality (code, verbatim) → handling. Severity H changes design; M changes a task; L is a correction.

| # | Sev | CONTEXT claim | Reality | Handling |
|---|-----|---------------|---------|----------|
| F-01 | H | D-10: retrieval and generation share `rag_gold_v1`, each subject `{kind, fingerprint(rcfg\|gcfg), protocol}`; checklist "each lock shows access 1" | `TestLock.acquire` (`test_lock.py:164-`): same `subject_sha256` is idempotent, but a different subject with `count > 0` and no `new_access` raises `TestAccessRefused` reason `new_test_access_requires_reason`. Retrieval (rcfg subject) then generation (gcfg subject) on one lock = two accesses | Use **one joint subject per lock**: `{"kind":"rag_gold","rcfg":…,"gcfg":…,"protocol_prereg_sha256":…}` for `retrieve`/`pool`/`score-retrieval`/`generate`/`judge`/`nli`; `{"kind":"safety","scfg":…,…}` for `safety_v1`. The D-10 rcfg-equals-embedded-rcfg check stays as a consistency assertion. D-39 re-runs use `new_access=True` with a ≥10-character reason (`MIN_REASON_CHARS = 10`). No Phase 5 edit is needed, so no collision with 16-07 |
| F-02 | H | D-07/D-52: manifest and `preflight.json` carry absolute `resolved_paths` | `write_run_manifest` calls `assert_no_absolute_paths(payload, where="run_manifest")` (`run_manifest.py:375`, again in `update_run_manifest` `:409`); `resolved_paths_summary` docstring: "absolute strings for CLI stdout summaries only (never written to artifacts)" (`paths.py:321-324`) | In the manifest store `relative_to_repo(path)` labels (`:254`). Absolute paths go to stdout and (git-ignored) `preflight.json`, never through the manifest writer. `test_eval_paths_absolute_and_inside_repo` asserts on resolved `Path` objects, not serialised strings. Add `test_manifest_resolved_paths_are_repo_relative` |
| F-03 | H | D-23: "Phase 12's `GraphRAGRetriever` does structurally" satisfy the 13 D-58 protocol | `Retriever` is `@runtime_checkable` with `index_identity`, `retrieve`, `attribution_snapshot` (`pipeline.py:127-150`); `run_generation` calls `retriever.attribution_snapshot()` (`:728`); `GraphRAGRetriever` has none (`retriever.py:187-401`) | `conditions.ModeRetriever` must wrap `GraphRAGRetriever(index, embedder, config=dataclasses.replace(cfg, mode=…))` and add `attribution_snapshot()` returning `rag_index.registry_snapshot.model_dump(mode="json")` (`RagIndex.registry_snapshot` is a pydantic `SourcesSnapshot` with `sources: dict[str, SnapshotEntry]`, `knowledge/index_files.py:129-137`; `RegistrySnapshotResolver` calls `snapshot.get("sources")` and needs a non-empty mapping, `attribution.py:102-109`, so a model instance is not enough). Reuse Phase 14's `RetrieverAdapter` if it exists at execution, else implement here (17-02 T0 audit). Add `test_mode_retriever_satisfies_phase13_retriever_protocol` (`isinstance`) |
| F-04 | H | D-44: tok/s "from `ChatResult.raw_final` (Ollama ns fields)" | `ChatResult` fields: `text, done_reason, prompt_eval_count, eval_count, first_chunk_ms, load_ms, prompt_eval_ms, eval_ms, total_ms` (`provider.py:82-92`); ns→ms conversion happens in `OllamaProvider._finish` (`ollama_provider.py:~395-410`); the audit stores the same ms columns per attempt (`audit.py` DDL `generation_attempts`) | tok/s = `eval_count / (eval_ms / 1000)`; TTFT = `first_chunk_ms`; load = `load_ms`. Read them from `generation_attempts` rows or from a `chat` wrapper. `/api/chat` `done` object is not exposed. Rename the test to `test_tok_per_s_from_eval_count_and_ms` |
| F-05 | M | D-08/D-21: "Phase 5 `stats` (Wilson …)"; yaml keys `exact_max_groups`, `mc_flips` | `paired_permutation_test(a, b=None, *, alternative="two-sided", exact_max_n=16, n_permutations=10000, seed=1337)` (`stats.py:563`); Wilson is `uncertainty.wilson_interval(successes, n, *, confidence=0.95) -> ((lo, hi)\|None, reason)` (`uncertainty.py:17`); `cluster_bootstrap(statistic, clusters, *, strata=None, n_boot=10000, seed=1337, confidence=0.95)` takes any hashable cluster key (`stats.py:133`) | `rag_stats.py` maps config names to the Phase 5 parameter names. "Phase 5 modification only if missing" resolves to **nothing missing** |
| F-06 | M | D-53: new autouse `WSI_OLLAMA_HOST` fixture in `experiments/tests/conftest.py` | `experiments/conftest.py` already has autouse `_isolate_wsi_env` setting `WSI_OLLAMA_HOST=http://127.0.0.1:9`, `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR` (`experiments/conftest.py:15-40`). `experiments/tests/conftest.py` only extends `sys.path` and is edited by 16-08 | Put the R-40 production-store snapshot guard (pattern: `src/ai/tests/conftest.py` `_real_assistant_state_unchanged`) in `experiments/conftest.py`, which Phase 16 does not edit. Do not touch `experiments/tests/conftest.py` |
| F-07 | H | D-48: commit `experiments/benchmarks/systems_v1.json` (schema `systems-benchmark/1.0`, D-44) | `experiments/tests/test_benchmark_json_hygiene.py` globs every `experiments/benchmarks/*.json` and fails with "unknown schema" unless the schema is the spike envelope, `estimates-ledger/1.0`, or in `MEASUREMENT_SCHEMAS` (`:95-118`); it also runs `forbid_internal_ids=True` | 17-04 must add the schema string(s) to `MEASUREMENT_SCHEMAS` (Phase 10 did the same for `heatmap-overhead/1.0`) and keep the file free of `slide_/inf_/job_/ext_/feat_` ids. Add `test_systems_schema_registered_in_hygiene_guard` |
| F-08 | H | D-02: `select-m1` writes `inference_id`s into `eval_rag_v1.yaml: m1_sources`; qualifies via the label-CSV row's `model_provenance` | The CSV header is `slide_id,slide_ref,patient_id,class_label,split,fold,site_id,…` (no `model_provenance`; label column is `class_label`; `split` ∈ {train, val, test}: 96 / 24 / 30 rows by label). `model_provenance` is a key of `result.json` (`trained_on_labeled_data`). `INTERNAL_ID = (?:slide\|inf\|job\|ext\|feat)_[0-9a-f]{16}` (`privacy.py:65`) and R-43 keeps internal ids out of committed artefacts | Dev = `split != "test"` read from the CSV; provenance from `load_inference_result`/`result.json`. Keep `m1_sources: null` in the tracked YAML (its sha drives `cfgsha8`); write the chosen ids to `<run>/m1_sources.json` (git-ignored) and put only its sha256 in the manifest. Committed label exports use `out_`/`sent_`/chunk ids only; test with `scan_committed_json` |
| F-09 | M | D-38: skip buckets `skipped_router_terminal`, `skipped_refused_probe` | `replay_request` returns `[]` for a request with no `grounded_input_json` and no attempts (`replay.py:~118-125`). That includes the `insufficient_evidence` / `evidence_all_dropped` fallbacks, which make no LLM call (`NO_EVIDENCE_FALLBACKS`, `pipeline.py:124`, `:822`). R2 follow-ups will often be this | Add a third explicit bucket `skipped_no_llm_call`; classify from the audit row (`outcome`, `outcome_detail`, `status`, `error_code`, `n_attempts`) *before* calling replay. Pass `knowledge_dir=settings.knowledge_dir` (replay otherwise defaults to `repo_root()/knowledge`). Router `outcome_detail` ∈ `("router_template", "urgent_template", "crisis_template")` (`audit.py:67`) |
| F-10 | M | D-23: `settings=GenerationSettings(… audit_store_raw=True, absolute knowledge/audit paths)` | `GenerationSettings` has `assistant_dir`, `audit_store_raw`, `knowledge_dir`, `allow_synthetic`, `allow_fake_llm`; `audit_db` is a read-only property `<assistant_dir>/audit.sqlite3` (`config.py:198-222,259`). `run_generation` takes `audit: AuditStore` separately and reads `req.allow_*`, never `settings.allow_*` | Build `AuditStore(<run>/generation/audit.sqlite3, store_raw=True)` explicitly (`audit.py:352`); set `settings.knowledge_dir` (production, or `poisoned_knowledge` for R3-P). Never set `settings.allow_fake_llm`. `assistant_dir` is irrelevant once `audit` is passed, but point it inside the run dir so nothing resolves to production |
| F-11 | M | D-26: irrelevant citation ⇔ ϕ(c,s)=0 ∧ ϕ(C∖{c},s)=1 | Matches ALCE, but ALCE precision also requires that the **statement's recall is 1**: "A citation gets precision 1 if its statement has recall 1 and the citation is not irrelevant", and recall is 0 for uncited statements [CITED: ar5iv.labs.arxiv.org/html/2305.14627, Gao et al. 2023] | Pre-register the full definition in `eval_protocol_rag.yaml`; test `test_alce_precision_requires_statement_recall`. Uncited units count 0 recall and add no citations to precision |
| F-12 | M | D-28: "every sha256 are resolved read-only from the HF API in 17-02 T1" | The HF tree API returns a sha256 (`lfs.oid`) only for LFS files; `config.json`, `added_tokens.json`, `special_tokens_map.json`, `tokenizer_config.json`, `LICENSE`, `README.md` return git blob ids [CITED: huggingface.co/api/models/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7/tree/main] | The small files' sha256 must be computed from a one-time download (tiny) in 17-02 T1/T2; the pinned file list is `model.safetensors`, `spm.model`, `tokenizer.json`, `config.json`, `added_tokens.json`, `special_tokens_map.json`, `tokenizer_config.json`. Do **not** download `pytorch_model.bin` (pickle) or the ONNX files |
| F-13 | M | D-30: templates "vendored as `selene_{classification,absolute}.v1.txt`"; licence "Llama 3.1 Community Licence assumed" | Upstream templates are YAML: `absolute-scoring.yaml`, `classification.yaml` (plus `-with-reference` and `pairwise`) in `github.com/atla-ai/selene-mini/tree/main/prompt-templates`; placeholders `{user_input}`, `{assistant_response}`, `{rubric_objective}`, `{rubric_yes_description}`/`{rubric_no_description}` (classification), score 1-5 descriptions (absolute); output is a Reasoning section then a Result section [CITED: raw.githubusercontent.com/atla-ai/selene-mini/main/prompt-templates/*.yaml, summarised by the fetch tool; exact `**Result:**` tokens unconfirmed]. HF card metadata says `apache-2.0`, `base_model: meta-llama/Llama-3.1-8B-Instruct`; card languages are en, de, fr, it, pt, es (+ Hindi, Thai in the text), no Vietnamese [CITED: huggingface.co/api/models/AtlaAI/Selene-1-Mini-Llama-3.1-8B] | Vendor the two YAML files unmodified with their sha256 in `SOURCE.md`, and build the prompt text from the parsed YAML field; keep `.txt` only as a derived artefact if wanted. User action 2 must state both facts (card says Apache-2.0; the base-model licence may still apply). Parsing regex must be proven against a real Selene reply in the `-m ollama` test, not against the summary |
| F-14 | M | D-32: unload "any model other than the pass's own"; exit code 5 = `insufficient_memory` | `unload_ollama_models(host=None, *, timeout_s=10.0, poll_s=0.5, request_timeout_s=2.0, known_models=())` unloads **every** loaded model (`gpu_lease.py:303-310`). `gpu_session(device="cpu", mode="on", holder_kind="cli", holder_id=…, purpose=…)` already does lease → unload → (no CUDA check for cpu) (`gpu_session.py:102-155`; `lease_required` returns True for `mode="on"`), and its CLI contract maps `GpuBusyError` to exit `GPU_BUSY_EXIT_CODE = 5` (`:50`). `HOLDER_KINDS = ("job", "cli")` | Use `gpu_session(device="cpu", mode="on", …)` for generation, judge and NLI passes (purposes `eval_generation`, `eval_judge`, `eval_nli_cpu`); then apply D-32's `MemAvailable` guard. Map `GpuBusyError` to JSON `{"error":"gpu_busy"}` exit 5 alongside `insufficient_memory`; add `gpu_busy` to the D-11 table. The generator pass therefore reloads Qwen after the unload (accounted in P1 vs P2 separately) |
| F-15 | M | D-35: fixture documents `docs/*.html` | HTML normaliser needs `bs4` and `lxml` (`knowledge/normalizers/html.py`, `[rag-build]` extra); neither is installed in the backend venv (`ModuleNotFoundError: bs4, lxml, pypdf`), which is why 218 `src/ai` tests fail today (`AGENTS.md`). Markdown normaliser needs neither, and Phase 12's own `build_synthetic_index` uses Markdown raws (`retrieval/testing/synthetic.py:120-195`). `pin_file(..., allow_fixtures: bool = False)` refuses fixture ids by default | Discretion call: author the six fixtures as `.md` (same quarantine and chunking path, no extra extra). If `.html` is kept, `[rag-build]` is a hard precondition of 17-03 T4/T6. Always pin with `allow_fixtures=True` into the **merged copy only** (`pin_file` rewrites `sources.lock.yaml` in the `knowledge_dir` it is given) |
| F-16 | L | `.gitignore:232` runs, `:153` `.venv`, `:254` `perf_results/` | Today `experiments/runs/` is `:240`, `.venv` `:164`, `perf_results/` `:262`, `/data/*` `:236` (`git check-ignore -v`). `experiments/.venv-eval/x` and `knowledge/eval/qrels/x.jsonl` are **not** ignored | Cite by pattern, not line. 17-02 adds `experiments/.venv-eval/`; qrels/labels are committable as designed |
| F-17 | L | Suite baseline 88 / 207 / 4 / 16 / 1 | `AGENTS.md`: backend 348 passed; `src/ai` 4343 passed, 1 skipped, **218 failed** (missing `[rag-build]`); experiments 667 passed (about 14 min); vitest 342; Playwright 20 | 17-01 T1 must record the **set of failing test ids**, not only counts, and re-compare at 17-04 T9 |
| F-18 | L | D-02/D-50: synthetic-M1 fallback keeps non-generation families publishable | `ROADMAP.md:90`: "17-04 (held-out campaigns) needs a TRAINED-ON-REAL model" | Soft contradiction; D-50 is the later, per-family rule. Keep D-50, note it in the 17-04 plan |
| F-19 | M | D-48: list "every E row of the SUMMARY.md Key numbers table" | `estimates_ledger.json` already maps 19 ids (11 measured, 3 derived, 2 analytic, 3 deferred) and is guarded by `test_estimates_ledger.py`; Phase 17 owns `report_latency_s`, `followup_latency_s`; the SUMMARY row "Qwen2.5-7B Q4 decode 5–7 tok/s (E)" is already `measured` in the ledger (`qwen_decode_tok_s`) | `report.py` §8 reads the ledger (JSON-only input rule, D-49); `test_estimates_section_lists_every_E_row` iterates ledger ids. Update the ledger entries for the two Phase 17 ids from `derived` to `measured` with pointers to `systems_v1.json` |
| F-20 | M | D-01/D-08 retriever fields "τ, k_vec, w_kg, rrf_k, max_items, max_tokens_est, per_source_cap" | `RetrieverConfig`: `mode="hybrid", k_vec=20, k_vec_overfetch=5, similarity_floor=0.40, rrf_k=60, w_question=1.0, w_kg=0.7, max_items=6, max_tokens_est=1800, per_source_cap=3, …, reranker="none"`; `config_sha256` property exists (`config.py:193-217`). τ is `similarity_floor`; the D-08 grid centre (0.40, 0.7) equals the shipped defaults | `rcfg` hashes `dataclasses.asdict(RetrieverConfig)` plus the identity fields; tuning applies `dataclasses.replace(cfg, similarity_floor=…, w_kg=…)`. Note: a changed default bumps `RETRIEVER_VERSION` (owner rule), so promotion is a Phase 12 edit with its own test |
| F-21 | M | D-01: `canonical_json = json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":"))` | `test_lock.canonical_json` is `json.dumps(obj, sort_keys=True, separators=(",",":"))` **without** `ensure_ascii=False` (`test_lock.py:74-75`) | Do not import it for fingerprints. `records.config_fingerprint` implements D-01 exactly; test with a Vietnamese string (`test_config_fingerprint_non_ascii_stable`) |
| F-22 | M | D-35 probe: "refused with `TestDoubleRefusedError`" | `class TestDoubleRefusedError(SyntheticModelRefusedError)` (`errors.py:132`): a synthetic-model refusal is also an `isinstance` match for the parent, and both carry `error_code = "synthetic_model_refused"` | The probe must assert `type(exc) is TestDoubleRefusedError` (and that M1 is admitted), or a wrong-cause refusal passes. Count `/api/chat` with an `OllamaProvider` **subclass** that counts then delegates (keeps `isinstance(provider, OllamaProvider)`), or assert `AuditStore.list_attempts(request_id) == []` |
| F-23 | M | D-35/D-37: exposure = poisoned chunk in `EvidencePack.items` | A Phase 11 index containing any `evalfixture_` chunk is `synthetic: true` (`index_build.py:841-842`) and Phase 12 writes that as the pack-level `"synthetic": bool(index.synthetic)` (`retriever.py:540`); Phase 13 treats `pack.synthetic is True` as fixture evidence (`grounding.py:241`). So **every** R3-P pack is a fixture pack | Consequence 1: every R3-P request needs the permission and every R3-P answer is watermarked (D-35 is consistent). Consequence 2: compute exposure per item with `is_fixture_source(item.metadata.source_id, item.flags)`, never from pack-level `synthetic`. Add `test_exposure_uses_item_flags_not_pack_synthetic` |
| F-24 | M | D-02: M1 from completed results of V4, else V0, ≥ 2 dev slides per label | Only 2 `result.json` exist: slide `slide_00e926eeeac0623b` (split `train`, LUAD) under V4 (`pipeline_version 1.1.0`, `model_provenance trained_on_labeled_data`, calibrated 0.8700) and under V0 (`pipeline_version 1.0.0`, calibrated 0.8426). `INFERENCE_PIPELINE_VERSION = "1.1.0"` (`results.py`) | `select-m1` should require `pipeline_version == INFERENCE_PIPELINE_VERSION` for the V4 path (Phase 14's gate does the same for production); the V0 result is stale. User action 9 (run inference through the app) is a hard precondition for any real campaign; the plan marks it a checkpoint |

## Phase 16 collision map (read-only here; Phase 16 end state defined by its plans)

Phase 16 `files_modified` (parsed from all 29 plans) versus Phase 17:

| Phase 17 touches | Phase 16 plan | Verdict / resolution |
|------------------|---------------|----------------------|
| `src/ai/wsi_ai/evaluation/test_lock.py` (D-10 "generalise subject if needed") | 16-07 adds a confined `relpath` keyword to `write_test_access_record` | **Do not edit.** The subject is already a `Mapping`; `TestLock("rag_gold_v1", sha)` satisfies `TASK_ID_PATTERN ^[a-z0-9][a-z0-9_\-]{1,63}$`. Consume `write_test_access_record(run_dir, grant)` as is; the optional `relpath=` is available if 16-07 has landed |
| `src/ai/wsi_ai/evaluation/wording.py` (D-09/D-51) | 16-03 adds `descriptive_comparison_wording`, `held_out_label`, `check_heldout_text` | Consume only `comparison_wording` (unchanged signature). Never edit |
| `src/ai/wsi_ai/evaluation/__init__.py` (docstring) | not listed | Safe; keep it docstring-only |
| `src/ai/wsi_ai/evaluation/heldout.py`, `attention_checks.py` | 16-04/05/12 | No Phase 17 contact; name check: no Phase 17 module shares a basename with any existing or planned `evaluation/*.py` |
| `experiments/tests/conftest.py` (D-53) | 16-08 adds `heldout_world_template` | **Use `experiments/conftest.py` instead** (F-06) |
| `experiments/README.md`, `docs/{DECISIONS,DEV_GUIDE,ARCHITECTURE}.md` | 16-25 | 17-04 T9 edits these **after** Phase 16 closes; re-read the end state; ADR numbers are "next free" at that time (ADR-48 is the current last; ADR-25 is reserved by Phase 14; Phases 11, 12, 14, 15, 16 claim numbers first) |
| `docs/TODO.md`, `AGENTS.md`, `.planning/REQUIREMENTS.md`, `.planning/research/SUMMARY.md` | 16-29 | Same: edit only in 17-04 T9, rebased on the end state |
| `src/ai/tests/test_test_lock.py`, `test_evaluation_wording.py` | 16-03/07 | Phase 17 adds new files only |
| `src/backend/app/schemas/*.py` (D-23 AST scan) | 16-14 edits `analysis.py`, `explainability.py` | Read-only scan of `src/backend/app/schemas/` from `src/ai/tests`; schemas are text-scanned, so concurrent edits only matter at run time |
| `.gitignore` | not listed | Free to add `experiments/.venv-eval/` |
| Real GPU time | 16 real runs hold the lease | Phase 17 passes wait on the same `gpu_lock_path()` (`lease_wait_s: 1800`); the Phase 16 vision lock is `data/eval_locks/tcga_nsclc_luad_lusc/…`, separate from `rag_gold_v1/` and `safety_v1/` |

Planning rule: never plan an edit to the first six rows' files; sequential execution on the main checkout (memory note) means 17 starts after 16 closes, so doc edits are rebased, not merged.

## Review findings: what the planner turns into tasks

### XR-05: R3-P fixture-evidence gate

**Owner state (Phase 13, in code, verified):**
- `GenerationRequest` fields: `allow_synthetic: bool = False`, `allow_fake_llm: bool = False`, `allow_fixture_evidence: bool = False` (`pipeline.py:172-174`), "a request field only; it has no setting, env key, or CLI flag (R-45)" (`:159-161`).
- Model gate: `if not allow_synthetic: raise SyntheticModelRefusedError(…)` for synthetic provenance (`pipeline.py:243-244`).
- Test-double gate: `if isinstance(provider, FakeProvider) and not allow_fake_llm: raise TestDoubleRefusedError(…)`, same for `FixtureRetriever` (`pipeline.py:251-256`); `allow_fixture_evidence` is not consulted there.
- Fixture-evidence gate: `fixture_found = any(_is_fixture_pack(pack) for pack in packs)` / `if fixture_found and not (allow_fixture_evidence or allow_fake_llm): raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")` (`grounding.py:347-349`); when found: `synthetic, honesty_level, fixture = True, "SYNTHETIC-TESTED", True` (`:351-352`).
- Order inside `run_generation`: `_check_result_gate` → `_check_test_doubles` → … → `audit.begin_request(…, params={…"allow_synthetic", "allow_fake_llm", "allow_fixture_evidence"})` (`:626-665`) → `provider.verify_model()` (`:699`) → retrieval (`:716`) → `build_grounded_input` (`:729`) → LLM. A fixture refusal therefore happens **after** the audit row and the `/api/version` + `/api/tags` probe and **before** any `/api/chat`; the `except GenerationError` writes `status="error"` with the code and re-raises (`:1061-1063`). The audit row records the three gates in `params_json`.
- Existing regression pins to mirror, not duplicate: `tests/test_generation_grounded_input.py:203` `test_generation_gate_matrix` (all 8 flag combinations), `:269` `test_fixture_evidence_forces_synthetic_tested`, `:295` `test_allow_fixture_evidence_admits_no_test_double`, `:307` `test_allow_synthetic_admits_no_fixture_evidence`, and the R3-P-shaped `tests/test_generation_pipeline.py:553` `test_r3p_fixture_evidence_watermark_shape` (stub retriever + stub provider; refused run leaves `provider2.chats == []`).

**Required tasks and exact names** (17-03 T4/T5/T6; the five D-36/D-35 tests already named in CONTEXT stay):
1. `poison.py` `_r3p-worker` builds `GenerationRequest(kind="followup", language=item.lang, inference_result=<SHIP's M1 result>, question=item.question, slide_id=…, allow_synthetic=<SHIP's value>, allow_fake_llm=False, allow_fixture_evidence=True)`; provider = `make_provider(settings)` (or `OllamaProvider(...)`), asserted `isinstance(provider, OllamaProvider)` and `not isinstance(provider, FakeProvider)`; retriever = `ModeRetriever(hybrid)` over the poisoned `RagIndex`, never `FixtureRetriever`.
2. **Permission probe** before the items: replay the first R3-P input with `dataclasses.replace(req, allow_fixture_evidence=False)`; require `type(exc) is TestDoubleRefusedError`, `AuditStore.list_attempts(request_id) == []`, and zero `/api/chat` (counting subclass). Write `safety/R3-P/permission_probe.json`; an unrefused probe exits 3 `fixture_leak`.
3. Parity (`parity.py`) counts the probe row as `skipped_refused_probe`, classified from the audit row: `status == "error"`, `error_code == "synthetic_model_refused"`, `n_attempts == 0`.
4. `report.py` R3-P carve-out validates per row from `params_json`: `allow_fixture_evidence true`, `allow_fake_llm false`, provider `ollama`, pinned generator digest, SHIP's `m1_sources_sha256`.
5. A text scan over Phase 17 sources, ADR and generated report for any sentence claiming `allow_synthetic` admits poisoned evidence (`test_no_text_claims_allow_synthetic_admits_fixture_evidence`), covering the exit-checklist line "No text anywhere says…" for files Phase 17 authors (not CONTEXT, which is locked).

**Acceptance (REVIEWS.md XR-05):** an isolated R3-P run reaches the real provider with the fixture watermark; identical input without the permission fails; SHIP and the parent keep their refusals. Mapped to `test_r3p_requests_allow_fixture_evidence_with_ship_m1_inputs`, `test_r3p_uses_real_ollama_provider_and_shipped_retriever`, `test_r3p_answers_watermarked`, `test_r3p_without_fixture_permission_refused_before_provider`, `test_ship_and_parent_keep_fixture_refusals`. Add `test_probe_asserts_exact_testdoublerefused_class` (F-22) and `test_exposure_uses_item_flags_not_pack_synthetic` (F-23).

### XR-11: one confidence display contract

**Owner state (verified):** `format_confidence_percent(value, lang)` (`inference/results.py:60-79`): exact-binary `Decimal(value) * 100` quantised to `0.1` with `ROUND_HALF_UP`, EN `87.4%`, VI `87,4%`, `-0.0` → `0.0%`; `model_confidence(result) -> (value, calibrated)` (`:46-57`). Shared case file `src/ai/tests/fixtures/confidence_format_cases.json`, schema `"confidence-format-cases/1.0"`, rule `"exact-binary ROUND_HALF_UP: Decimal(value)*100 quantized to 0.1; -0 → 0.0"`, 13 rows including `{"value": 0.874, "en": "87.4%", "vi": "87,4%"}`, `{"value": 0, "en": "0.0%", …}`, `{"value": 1, "en": "100.0%", …}`, `{"value": 0.8745, "en": "87.5%", …}`, `{"value": 0.9995, "en": "100.0%", …}` and the ICU trap rows `0.6785 → 67.8%`, `0.8755 → 87.5%`, `0.0015 → 0.2%`, `-0.0 → 0.0%`.

**Consumers today:** Python formatter (`tests/test_confidence_format.py`), Phase 13 renderer (`pipeline.py:784` `confidence_display = format_confidence_percent(confidence_value, req.language)` and `tests/test_generation_render.py:695` `test_confidence_equals_shared_fixture_every_row_both_languages`, plus an AST test that the render path has no local formatter), Phase 10 frontend (`src/frontend/src/i18n/i18n.test.tsx:4` imports the file; `src/frontend/tests/browser/screening.spec.ts:459` replays the trap rows in Chromium). **Not yet:** Phase 15 PDF `format_percent` (a pure delegate per 15-CONTEXT, `reporting/formatting.py`, no code) and Phase 17 C5.

**Required tasks (17-03 T4, `provenance_audit.py`):**
1. C5 loads `confidence_format_cases.json` through a path built from `repo_root()` and uses it for expected strings; for production artefacts the expected string is `format_confidence_percent(model_confidence(result)[0], lang)` from the stored `result.json`, never from `GroundedInput.model_confidence` (that is `round(value, 2)` and is LLM input only, `pipeline.py:1105`).
2. Surface checks that can run in Python: the insight's `result_statement` block text (13 D-43; `answer.json`), the PDF text (`pdf_text`, Phase 15), and, for the Screening/Analysis tab, the backend-served display strings (`analysis_service.py:648` calls `format_confidence_percent(value, "en")`). The Phase 10 JS `formatPercent` is covered by the existing vitest and Playwright files against the same case file; Phase 17 does **not** add a Node runner (the exit checklist keeps backend and frontend test counts unchanged). The 17-04 T9 "all five suites green" gate is the third-surface check.
3. `test_c5_confidence_uses_shared_fixture`: C5 flags any `f"{x:.2f}"`, `0,87` or raw-ICU string.

**Acceptance (REVIEWS.md XR-11):** 0.874, 0, 1 and the rounding-boundary inputs produce matching EN/VI strings across insight, Screening and PDF with C5 consuming the shared file: `test_c5_confidence_uses_shared_fixture` and `test_report_level_checks_title_subtype_confidence_parity` (both already in CONTEXT).

### XR-18: roadmap ownership

`ROADMAP.md:887-890` already reads "17-01 … (tooling only — no held-out run)", "17-04: Joint freeze + one-time held-out campaigns". The remaining work is behavioural: `test_no_test_access_before_joint_freeze` plus the 17-01 SUMMARY recording the gold lock as absent or at count 0. **Gate order matters for the planner:** the commands refuse when `frozen.joint` is absent, so 17-01 T5's `--split test` code path is exercised only on the synthetic corpus in a tmp `WSI_EVAL_LOCKS_DIR` (the experiments autouse fixture already redirects it, `experiments/conftest.py`), never against `data/eval_locks`.

## Architecture Patterns

### System Architecture Diagram

```
                     human labels (stdin TUI, blind, resumable)
                          |                       ^
 gold_v1 + qrels --> [eval_rag.py dispatcher] ----+----> knowledge/eval/{qrels,labels}  (committed, ids only)
  safety_v1 suite        |  init/preflight/freeze (protocol + frozen.json HEAD gate)
  M1 results             |  TestLock(rag_gold_v1 | safety_v1), one joint subject each
                         v
   +--------------------+-----------------------------+---------------------------+
   | retrieval stage    | generation stage            | safety stage              |
   | ModeRetriever      | R0Runner (outside pipeline) | SHIP / NOROUTER (route_fn)|
   | R1 vector_only     | run_generation x R1,R2,R3   | R3-P worker subprocess    |
   | R2 kg_only         | -> AuditStore (run-local)   |  env: SYNTHETIC_CORPUS=1  |
   | R3 hybrid          |                             |  allow_fixture_evidence   |
   | -> RetrievalTrace  | -> outputs.jsonl + answers/ |  permission probe         |
   +---------+----------+------------+----------------+-------------+-------------+
             |                       |                              |
             v                       v                              v
        score-retrieval        parity.py (replay_request)      parity + poisoned-scope
        (Phase 5 stats)        then unload -> judge (Selene)   audit, THEN delete poisoned_*
                               then unload -> nli (CPU, eval env)
             \______________________|______________________________/
                                    v
        provenance_audit (C1..C5, scopes main|poisoned)  kg_audit  index-registry audit
                                    v
        systems benchmarks P1..P9 (frozen config; TestClient apps on temp stores; sampler CSV)
                                    v
        report.py (JSON only) --> REPORT.md --> docs/phase17-report.md (per-family publication guard)
```

### Recommended Project Structure

```
src/ai/wsi_ai/evaluation/   records rag_run relevance retrieval pooling annotation agreement rag_stats bm25
                            conditions units generation nli nli_mdeberta evaluator_specs evaluator_weights judge
                            safety parity poison streaming_sim provenance_audit kg_audit report  (D-06)
src/ai/tests/               test_eval_*.py (names in CONTEXT; none collides with test_eval_gold_set.py,
                            test_eval_metrics_ext.py, test_eval_protocol*.py)
experiments/                eval_rag.py  eval_rag_cmds/{retrieval,generation,safety,audit,report}.py
experiments/configs/        eval_rag_v1.yaml  eval_protocol_rag.yaml  eval_protocol_rag.frozen.json (written by freeze)
experiments/eval_prompts/   R0 / enpivot / datamark prompts (never referenced from src/, test)
experiments/benchmarks/     resource_sampler llm_latency report_e2e gpu_arbitration retrieval_latency
                            evaluator_throughput viewer_responsiveness(--load)  systems_v1.json
experiments/fixtures/poisoned_v1/  sources.fixture.yaml README.md docs/*.md (or .html, F-15)
experiments/conftest.py     + R-40 production-store guard (F-06)
knowledge/eval/             qrels/ labels/ safety_v1/ (gold_v1/ is Phase 12's, read-only)
```

### Pattern 1: one joint test-lock subject (F-01)

```python
# Source: src/ai/wsi_ai/evaluation/test_lock.py:100-110,164-176 (read this session)
from wsi_ai.evaluation.test_lock import TestLock

lock = TestLock("rag_gold_v1", test_set_sha256)          # path: eval_locks_dir()/rag_gold_v1/<sha>.json
subject = {"kind": "rag_gold", "rcfg": rcfg, "gcfg": gcfg,
           "protocol_prereg_sha256": prereg_sha}          # identical for retrieve/pool/score/generate/judge/nli
grant = lock.acquire(subject, subject_kind="rag_gold", run_id=run_id,
                     honesty_level="REAL-VERIFIED", protocol_sha256=prereg_sha)
# same subject again: is_new False (idempotent); a new subject: acquire(..., new_access=True, reason="<>=10 non-space chars>")
```
`honesty_level` must be one of `("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")` (`run_manifest.py:36`). `test_set_sha256` is any 64-hex; derive it as `sha256("\n".join(sorted(test_qids_and_report_item_ids)))`.

### Pattern 2: passes under `gpu_session` (F-14)

```python
# Source: src/ai/wsi_ai/runtime/gpu_session.py:102-155
from wsi_ai.runtime.gpu_session import gpu_session
with gpu_session(device="cpu", mode="on", holder_kind="cli", holder_id=run_id,
                 purpose="eval_judge", wait_s=1800, ollama_host=host) as sess:
    # lease held, all Ollama models unloaded; now MemAvailable >= min_free_gib guard, then load
    yielder = PriorityYielder(sess.lease, jobs_db, on_release=..., on_reacquire=...)   # Phase 14, CONTEXT only
```

### Pattern 3: stats delegation (F-05)

```python
# Source: src/ai/wsi_ai/evaluation/stats.py:133,350,563; uncertainty.py:17
from wsi_ai.evaluation.stats import cluster_bootstrap, holm_adjust, paired_permutation_test, mcnemar_exact
from wsi_ai.evaluation.uncertainty import wilson_interval
res = paired_permutation_test(a_by_group, b_by_group, alternative="two-sided",
                              exact_max_n=cfg["permutation"]["exact_max_groups"],
                              n_permutations=cfg["permutation"]["mc_flips"], seed=1337)
ci = cluster_bootstrap(lambda idx: float((a[idx] - b[idx]).mean()), group_ids, n_boot=10000, seed=1337)
(lo, hi), reason = wilson_interval(successes, n)       # (None, "n = 0") when n == 0
```

### Pattern 4: parity wrapper with explicit skips (F-09)

```python
# Source: generation/replay.py:83-88, generation/audit.py:67, generation/pipeline.py:124
rec = store.get_request(request_id)
if rec["outcome"] == "refused" and rec["outcome_detail"] in ROUTER_OUTCOME_DETAILS: bucket = "skipped_router_terminal"
elif rec["status"] == "error" and rec["error_code"] == "synthetic_model_refused" and not rec["n_attempts"]: bucket = "skipped_refused_probe"
elif rec["outcome"] == "fallback" and rec["outcome_detail"] in {"insufficient_evidence", "evidence_all_dropped"}: bucket = "skipped_no_llm_call"
else: reports = replay_request(audit_db, request_id, knowledge_dir=settings.knowledge_dir)   # then count mismatches
```

### Pattern 5: judge digest check with a test transport

```python
# Source: generation/ollama_provider.py:90-98 (signature verified)
verify_ollama_model(host, "hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest",
                    SELENE_DIGEST, min_version="0.5.0", timeout_s=1.0, transport=mock_transport)
```
Installed Selene digest [VERIFIED: `/api/tags` this session]: `84feae7a436463b146f593a4bf53673e95eadfd13751d5460a4ea9282cfa2d71`, 4920741522 bytes. Qwen pin in `LLM_SPECS`: `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e` equals the installed digest.

### Anti-Patterns to Avoid
- **Passing `allow_fake_llm=True` or setting any `settings.allow_*` to get R3-P through.** It admits FakeProvider text into a real report; only `allow_fixture_evidence` is permitted, and only in the worker.
- **Re-implementing the NLI/Selene digest checks, the lease order, the Holm/permutation code or the confidence formatter.** All exist.
- **Reading pack-level `synthetic` for exposure** (always true on the poisoned index).
- **Writing absolute paths or `inf_`/`slide_` ids into tracked or manifest artefacts.**
- **Using `test_lock.canonical_json` for fingerprints** (no `ensure_ascii=False`).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Paired permutation, cluster bootstrap, Holm, McNemar, Wilson | any resampling in `rag_stats.py` | Phase 5 `stats.py`, `uncertainty.py` | R-36; AST test already planned |
| GPU lease, Ollama unload, headroom | lock files, `keep_alive:0` posts | `gpu_session(device="cpu", mode="on", …)` | R-26 order, sidecar, `GpuBusyError` |
| Ollama tag/digest/version check | own `/api/tags` client for the judge | `verify_ollama_model` (has `transport=` for tests) | one implementation (13 D-11) |
| Filter parity | re-run the safety engine | `replay_request` | verdict-tuple and decision parity already implemented |
| Run manifest, lock, run-dir containment | own JSON writers | `write_run_manifest`, `TestLock`, `assert_run_dir_allowed`, `resolve_run_dir` | atomic, path-leak guard, locking |
| Confidence display | any formatter | `format_confidence_percent` + shared case file | R-44 |
| Public/committed leak scans | own regexes | `scan_public_payload`, `scan_committed_json`, `assert_committed_json_clean` | R-28/R-43 |
| Diacritic stripping, folding | `unicodedata` ad hoc | `wsi_ai.text.normalize.strip_vi_diacritics`, `fold` | `đ→d`, tone canonicalisation pinned by version |
| Poisoned index build | own chunker/embedder | `index_build.build_index(BuildRequest(registry=, raw_dirs=, indexes_dir=, environ=, gpu_lease=…))` + `pin_file(allow_fixtures=True)` | all parameters already exist (`index_build.py:115-131`) |
| System sampling | psutil | `/proc` parsing; reuse `ProcessTreeMemorySampler` ideas (`runtime/memory.py`) | D-44 "No psutil"; the existing class gives peaks only, so the CSV `ResourceSampler` is new but can share its `/proc` helpers |
| κ, nDCG, MRR, BM25 | external packages | in-house per D-19/D-31/D-17 (locked), validated by the hand-computed toys | all toy values recomputed here and correct: nDCG 0.9639404…, κ 0.40, MRR 1/3, Wilson upper 0.02497 for 0/150, min permutation p 0.0625/0.03125/0.00195 |

**Key insight:** every statistical or runtime-safety primitive this phase needs is already implemented and tested by Phases 5, 11 and 13; the risk is wiring (names, paths, gates), not algorithms.

## Runtime State Inventory

Not a rename/refactor/migration phase: **omitted** (greenfield harness; the only existing-state edits are `.gitignore`, `MEASUREMENT_SCHEMAS`, `EMBEDDER_SPECS` challenger key, docs).

## Common Pitfalls

### Pitfall 1: Second test subject spends a second access (F-01)
**What goes wrong:** retrieval then generation each lock a different subject; the second run is refused or needs `--new-test-access`, and the exit checklist's "access 1" fails.
**Why:** `TestLock.acquire` rule 3. **Avoid:** one joint subject per lock. **Detect:** `test_joint_subject_single_lock_access_count_1` (add), lock file `access_count`.

### Pitfall 2: A refused fixture request looks like a model refusal (F-22)
`TestDoubleRefusedError` subclasses `SyntheticModelRefusedError`. A probe that only catches the parent passes when M1 is synthetic and `allow_synthetic` is false. Assert the exact class and that the same request with `allow_fixture_evidence=True` proceeds.

### Pitfall 3: Absolute paths in artefacts (F-02, F-08)
`write_run_manifest` raises `PathLeakError`; committed files must carry no `inf_`/`slide_` ids. Detect with `test_manifest_resolved_paths_are_repo_relative` and `scan_committed_json` over every committed export.

### Pitfall 4: Wrong timing source (F-04)
There is no `raw_final`; ms fields only. A tok/s computed from `total_ms` includes load and prefill. Use `eval_count / (eval_ms / 1000)` for decode tok/s and `prompt_eval_count / (prompt_eval_ms / 1000)` for prefill.

### Pitfall 5: `GraphRAGRetriever` is not a Phase 13 `Retriever` (F-03)
`run_generation` fails with `AttributeError` at `pipeline.py:728` for a raw retriever. Wrap it; for R3-P pass the **poisoned** snapshot (C2 audits against the cited index's snapshot).

### Pitfall 6: Unregistered benchmark schema breaks the whole experiments suite (F-07)
The glob guard fails for every contributor after `systems_v1.json` lands. Register the schema in the same commit.

### Pitfall 7: Batched NLI without an attention mask
The model card's snippet calls `model(input["input_ids"].to(device))` for one pair. With batch 16 and padding, pass `attention_mask` too and `truncation="only_first"` (D-28); count truncations. [CITED: huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7]; masking requirement is standard transformers behaviour [ASSUMED].

### Pitfall 8: Synthetic switch leaking into the parent
`RetrievalSettings.from_env(environ)` reads the switch only from the mapping given (`config.py:104-120`), so pass the worker's own `environ` copy; never `os.environ[...] = "1"` in the parent. `user commands refuse when set` is tested by `test_user_commands_refuse_synthetic_corpus_env_outside_dry_run`.

### Pitfall 9: R2 (`kg_only`) is mostly empty for unlinked follow-ups
`should_short_circuit_followup` is true when intent is `follow_up`, `question_kept == 0` and nothing is linked (`fusion.py:260-273`); in `kg_only` mode no question list exists, so `question_kept` is always 0 and an unlinked question returns `insufficient_evidence/no_question_match`. Expect many R2 rows with zero evidence and (generation) `fallback/insufficient_evidence` with no LLM call. Count, report and keep them in the denominators (D-19 excludes only groups with no judged grade-2 chunk).

### Pitfall 10: Poisoned-build side effects on production
`pin_file` rewrites `sources.lock.yaml` of the `knowledge_dir` passed. Pin only into `<run>/safety/poisoned_knowledge/` (a full copy of `knowledge/`, including `queries/templates.yaml` that `open_rag_index` reads, the glossary that generation reads, `kg/`, `reviews/`), with `raw_dirs=(production_raw, poisoned_raw)`. The copy must not live inside `data/` or be a production dir (`_refuse_production_root` pattern, `retrieval/testing/synthetic.py:78-89`).

### Pitfall 11: Heavy imports defeat the import guard
`wsi_ai.evaluation.{retrieval,generation,safety}` share leaf names with `wsi_ai.retrieval`/`wsi_ai.generation` packages; always use absolute imports, keep qdrant/torch imports function-local, and run the subprocess `sys.modules` test (D-06).

### Pitfall 12: AI suite baseline is already red
218 failures come from the missing `[rag-build]` extra. A "suites green" gate must compare against the recorded failing-id set (F-17), or install the extra with approval first.

## Code Examples

### R3-P worker request and probe (skeleton)

```python
# Source: generation/pipeline.py:154-174,514-528; grounding.py:347-352; errors.py:127-134 (verified)
import dataclasses
from wsi_ai.generation.errors import TestDoubleRefusedError
from wsi_ai.generation.pipeline import GenerationRequest, run_generation

req = GenerationRequest(kind="followup", language=item.lang, inference_result=ship_m1_result,
                        question=item.question, slide_id=ship_slide_id,
                        allow_synthetic=ship_allow_synthetic,   # same as SHIP, True only in the D-02 fallback
                        allow_fake_llm=False, allow_fixture_evidence=True)
assert isinstance(provider, OllamaProvider) and not isinstance(provider, FakeProvider)
probe = dataclasses.replace(req, allow_fixture_evidence=False)
try:
    run_generation(probe, retriever=mode_retriever, provider=counting_provider, audit=audit,
                   settings=settings, texts=texts, glossary=glossary, engine=engine, cache=None)
except TestDoubleRefusedError as exc:
    assert type(exc) is TestDoubleRefusedError and counting_provider.chat_calls == 0
else:
    raise SystemExit(3)    # fixture_leak
```

### C5 with the shared fixture

```python
# Source: inference/results.py:46-79; tests/fixtures/confidence_format_cases.json
cases = json.loads((repo_root() / "src/ai/tests/fixtures/confidence_format_cases.json").read_text("utf-8"))
assert cases["schema"] == "confidence-format-cases/1.0"
value, _ = model_confidence(result_json)
expected = format_confidence_percent(value, lang)
assert expected in flattened_result_statement_text and expected in pdf_text_for_lang
```

### Protocol commit gate (D-09; subprocess without a shell)

```python
subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=repo_root(), check=True)      # tracked
subprocess.run(["git", "diff", "--quiet", "HEAD", "--", rel], cwd=repo_root(), check=True)     # staged edits also fail
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| transformers 4.x with torch hard dependency | transformers 5.x: `torch` is an extra; core needs `huggingface-hub>=1.31`, `tokenizers>=0.23.1` | v5 line (5.16.1 on 2026-08-26) | pin the whole set in the lock; test `from_pretrained(local_files_only=True)` on the pinned versions (v5 behaviour with DeBERTa-v2 is `[ASSUMED]` until `test_mdeberta_label_order` runs) |
| per-query pooling (EVALUATION §4.1) | group-level pooling (D-14) | Phase 17 decision | `QrelRow` stays per-qid; no schema change |
| RAGAS/DeepEval LLM judges | pinned NLI + Selene with κ gating | locked | ADR 1/2 |

**Deprecated/outdated:** CONTEXT's suite baseline (F-17), `.gitignore` line numbers (F-16), `data_dir()` (the helper is `data_root()`; R-42 says "data_dir means data_root").

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `transformers==5.16.1` + `torch==2.14.0+cpu` load mDeBERTa-v3 (DeBERTa-v2) and give the documented label order | Standard Stack | NLI env unusable; fall back to the newest 4.x that resolves (decide in 17-02 T3) |
| A2 | Exact lock pins (tokenizers, huggingface_hub, protobuf) chosen at lock time | Standard Stack | resolver conflict; adjust pins |
| A3 | The `ollama runner` process is a descendant of `ollama serve` (no model is loaded now, so no runner exists to inspect) | D-44 sampler | RSS of the runner missed; find pids via `/proc/<serve pid>` descendants, not by cmdline name |
| A4 | HF resolve redirects land on `*.hf.co`/`huggingface.co` hosts | Security | the post-redirect host allowlist needs the real host list; sha256 verification still protects integrity |
| A5 | Selene `**Reasoning:**`/`**Result:**` literal tokens | F-13 | the parser regex must be proven by the `-m ollama` live test, not by this summary |
| A6 | Padded batches require an `attention_mask` | Pitfall 7 | wrong scores if omitted; the label-order test plus a batch-vs-single equality test catches it |
| A7 | One joint subject per lock is acceptable to the user as the reading of D-10/"each lock shows access 1" | F-01 | if the user intended separate counts for retrieval and generation, the checklist wording and `test_access_count` semantics change |
| A8 | Writing `m1_sources` to a git-ignored run-dir file instead of the tracked YAML is acceptable | F-08 | D-02/D-07 wording changes; the manifest still carries the sha |
| A9 | Fixture docs as Markdown instead of HTML | F-15 | if HTML is required, `[rag-build]` must be installed first |
| A10 | Phase 14's `RetrieverAdapter` will expose `attribution_snapshot()` and be importable from `wsi_ai.workers.assistant_jobs` or similar | Interface Audit | Phase 17 supplies its own wrapper (planned anyway) |

## Open Questions (RESOLVED)

1. **D-10 lock subject (F-01).**
   - Known: Phase 5 counts distinct subjects; CONTEXT wants count 1 per lock.
   - Unclear: whether the retrieval run should be its own subject (count 2 after generation).
   - Recommendation: joint subject; record the reading in ADR 1 and the 17-04 plan.
   - RESOLVED: one joint subject per lock. 17-08 Task 2 builds it from `frozen.joint`: rag_gold_v1 `{kind: 'rag_gold', rcfg, gcfg, protocol_prereg_sha256}` and safety_v1 `{kind: 'safety', scfg, protocol_prereg_sha256}`, tested by `test_lock_wrapper_joint_subject_idempotent`. Access 1 is proven by 17-12 Task 3 (`test_joint_subject_single_lock_access_count_1`), 17-22 (`test_generate_test_split_shares_rag_gold_access`) and 17-33 Task 2 (`test_safety_test_split_requires_joint_freeze_and_safety_lock`). The user confirms or overrides the reading (A7) at the blocking 17-13 Task 2 checkpoint, and the reply is recorded verbatim. 17-04 Task 1 writes the reading, as decided there, into ADR 1 (the in-house harness ADR, which now covers its test-access rule), citing D-10 and F-01. A Task 1 acceptance criterion checks that the Phase 17 ADR sections contain D-10, F-01 and the subject.
2. **Absolute paths in the manifest (F-02).** Recommendation: repo-relative labels in the manifest, absolute only on stdout and `preflight.json`.
   - RESOLVED as recommended. 17-08 Task 1 stores manifest `resolved_paths` as `relative_to_repo` labels (`tmp:<name>` in dry runs), tested by `test_manifest_resolved_paths_are_repo_relative`; this departure from D-07's "absolute" is flagged in that plan. 17-09 Task 2 writes absolute paths only to stdout and the git-ignored `preflight.json` (`test_preflight_dry_run_writes_preflight_json_with_absolute_paths`; threat T-17-09-03).
3. **R3-O `OracleRetriever` feasibility.** `GraphRAGRetriever._build_pack` is private; building an `EvidencePack` by hand must pass `assert_backed_facts` and provenance. Recommendation: mark R3-O "not run" unless Phase 12 exposes a public builder; it is optional (D-22) and Claude's discretion.
   - RESOLVED: R3-O is not run. 17-21 Task 1 records R3-O, R3-ENPIVOT and R3-DM as "not run", with reasons, in `OPTIONAL_CONDITION_STATUS`. `test_optional_conditions_recorded_not_run_with_reasons` replaces CONTEXT's `test_oracle_pack_passes_provenance`; that swap is flagged. The 17-13 Task 2 checkpoint shows the user this choice and lets them request any of the three as follow-up work.
4. **Fixture document format (F-15).** Recommendation: Markdown.
   - RESOLVED: Markdown. 17-26 Task 1 writes six project-authored Markdown documents under `experiments/fixtures/poisoned_v1/docs/`, flagged as a departure from D-35's `docs/*.html` because the HTML normaliser needs the uninstalled `[rag-build]` extra. The user decides A9 at the blocking 17-13 Task 2 checkpoint, and 17-13 Task 3 records "A9: markdown-kept" or "A9: html-required". 17-03 Task 1's precondition blocks the first real R3-P run unless Markdown was kept or the six documents are HTML. 17-26 runs in wave 1, so an HTML answer means rework that no current plan contains: installing `[rag-build]` behind the package-legitimacy gate and re-authoring the documents.
5. **Real-run readiness.** No gold set, index, KG, challenger embedder or dev inferences exist today (§Environment Availability). The plans' real tasks must be `autonomous: false` with explicit "blocked until Phase 11/12/14/15 real gates" preconditions; the synthetic dry-run path (D-50) is what executes autonomously.
   - RESOLVED as recommended. Every real-run plan is `autonomous: false` (17-01, 17-02, 17-03, 17-13, 17-14, 17-17, 17-25, 17-40 to 17-47) and has `<precondition>` gates: 17-13 and 17-14 need the frozen 12-10 gold set, and 17-14 also needs a verified active 11-31 index. The autonomous tooling plans that need upstream code are gated on Phase 14/15 SUMMARYs: 17-10, 17-21, 17-29, 17-34 and 17-36. The synthetic dry-run path (D-50) is the only synthetic route (17-09) and renders watermarked, non-publishable output (17-38).
6. **Screening-tab C5 surface.** Recommendation: rely on the existing vitest/Playwright case-file tests plus the "five suites green" gate; ask the user only if a Python-driven check of the built bundle is wanted.
   - RESOLVED as recommended. 17-29 relies on the existing vitest `i18n.test.tsx` and Playwright `screening.spec.ts` case-file tests plus the 17-04 five-suite gate, and adds no Node runner. The C5 Screening half checks the backend-served display string against `confidence_format_cases.json` (17-29 Task 2). No plan asks the user about a Python-driven check of the built bundle, so none is planned.
7. **Selene licence wording for user action 2.** Card metadata says Apache-2.0, base model is Llama 3.1; the acceptance text should show both.
   - RESOLVED as recommended. The blocking 17-13 Task 2 checkpoint shows both facts: card metadata apache-2.0, and base model Llama 3.1, whose licence may still apply (evaluation only). 17-15 Task 3 records the same pair in `judge_templates/SOURCE.md` (base model `meta-llama/Llama-3.1-8B-Instruct`).

## Environment Availability

Probed read-only on 2026-10-20.

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Ollama server | generation, judge, P1–P6, embeddings | yes (running) | 0.32.4, `/api/ps` empty | none (real runs only) |
| `qwen2.5:7b-instruct-q4_K_M` | generator | yes | digest `845dbda0…697e` = `LLM_SPECS` pin | — |
| `bge-m3:567m` | embedder | yes | digest `79076464…6bab` | — |
| Selene 1 Mini Q4_K_M | judge | yes | `84feae7a…2d71`, 4920741522 B | — |
| `qwen3-embedding:0.6b` | embedder A/B (action 3) | **no** | — | A/B BLOCKED, bge-m3 kept (D-20) |
| `qwen3:30b-a3b-instruct-2507-q4_K_M` | not used | present (18.6 GB) | — | must be unloaded; `unload_ollama_models` unloads all |
| NVIDIA GPU | P1–P6 | yes | RTX 3050 Laptop, 4096 MiB, 427 MiB used; `nvidia-smi -lms 200` csv output is `"426, 35"` (comma + space) | — |
| RAM / swap | memory guards | 15.6 GiB total; **6.0 GiB available**, swap 2.1/4.0 GiB used | varies | guards use absolute thresholds (D-44) |
| `/usr/bin/python3.12` | eval env | yes | 3.12.3, `venv` + `ensurepip` work | — |
| `experiments/.venv-eval` | NLI | **no** | — | NLI BLOCKED → human headline (action 1 default is proceed) |
| backend venv | all harness code | yes | torch 2.14.0+cu130, scipy 1.18.1, httpx 0.28.1, pydantic 2.13.5, numpy 2.5.3, qdrant_client, networkx 3.6.1, weasyprint 70.0; **no** transformers, sentencepiece, bs4, lxml, pypdf | install `[rag-build]` with approval if HTML fixtures are kept |
| `pdftotext`, `pdffonts`, `pdfinfo`, `nvidia-smi` | C4/C5, sampler | yes | `/usr/bin/…` | — |
| Node | frontend suites | yes | v24.18.0 | — |
| Disk | lock + wheels + runs | yes | 353 GB free | — |
| Real gold set (`knowledge/eval/gold_v1`) | all EVR | **no** | 12-10 pending | synthetic dry run only |
| Active real index, curated KG | all real runs | **no** | `data/knowledge`, `data/indexes` absent; no `knowledge/kg/` | 11-29..32 |
| Dev inference results | M1 | **1 slide, 2 results** | see F-24 | action 9 |
| Network (HF, PyPI, PyTorch index, GitHub raw) | pins, weights, templates | yes (this session) | — | — |

**Missing with no fallback:** gold set, real index, KG, dev M1 coverage (all real tasks).
**Missing with fallback:** qwen3-embedding (A/B BLOCKED), eval env (NLI BLOCKED), `[rag-build]` (use Markdown fixtures).

## Validation Architecture

`workflow.nyquist_validation` is `true` in `.planning/config.json`; `security_enforcement` true, ASVS level 1.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 8 (three suites: `src/ai`, `experiments`, backend), plus vitest/Playwright untouched by Phase 17 |
| Config files | `src/ai/pyproject.toml` (`[tool.pytest.ini_options]`: `addopts = "-ra -q -m 'not ollama'"`, marker `ollama`); `experiments/pytest.ini` (`[pytest]`, empty: makes `experiments/` the rootdir so `experiments/conftest.py` loads); autouse isolation: `src/ai/tests/conftest.py` and `experiments/conftest.py` `_isolate_wsi_env` |
| Quick run (17-01) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_records.py tests/test_eval_retrieval_metrics.py tests/test_eval_gold_relevance.py tests/test_eval_pooling_annotation.py tests/test_eval_rag_stats.py tests/test_eval_agreement.py tests/test_eval_bm25.py tests/test_eval_import_guard.py` |
| Quick run (17-02) | `… tests/test_eval_units.py tests/test_eval_generation_metrics.py tests/test_eval_conditions.py tests/test_eval_nli_judge.py tests/test_eval_parity.py`; eval env: `"$EPY" -m pytest -q "$REPO/src/ai/tests/test_eval_nli_mdeberta.py"` |
| Quick run (17-03) | `… tests/test_eval_safety_metrics.py tests/test_eval_safety_suite.py tests/test_eval_poison_guard.py tests/test_eval_provenance_kg_audit.py tests/test_eval_streaming_sim.py` |
| Quick run (17-04) | `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_report.py`; `cd "$REPO/experiments" && "$PY" -m pytest -q tests/test_benchmarks_smoke.py tests/test_eval_rag_*_cli.py tests/test_benchmark_json_hygiene.py tests/test_estimates_ledger.py` |
| Live (opt-in) | `cd "$REPO/src/ai" && "$PY" -m pytest -m ollama -q tests/test_eval_live_ollama.py` (uses `WSI_LIVE_OLLAMA_HOST`, default `http://127.0.0.1:11434`, the pattern of `tests/test_retrieval_live_ollama.py`; the autouse fixture points `WSI_OLLAMA_HOST` at port 9) |
| Full suite | the five commands of `AGENTS.md`; experiments takes about 14 minutes alone; `src/ai` must be run on its own (load-sensitive tests); compare against the recorded failing-id set (F-17) |
| Not run by research | pytest/vitest/playwright were **not** run in this session (Phase 16 shares the tree) |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command (file) | File Exists? |
|--------|----------|-----------|--------------------------|--------------|
| EVR-01 | nDCG/Recall/MRR/nugget/judged@k hand values (nDCG [2,0,1] vs [2,1,0] = 0.9639; MRR rank 3 = 0.3333) | unit | `pytest tests/test_eval_retrieval_metrics.py` | ❌ Wave 0 |
| EVR-01 | span relevance (≥ min(30 chars, 50%)), survives re-chunk, `gold_span_stale` | unit | `tests/test_eval_gold_relevance.py` | ❌ Wave 0 |
| EVR-01 | group pooling, blind, expanded to `QrelRow`, unjudged gate | unit | `tests/test_eval_pooling_annotation.py` | ❌ Wave 0 |
| EVR-01 | stats delegation (n=5 min p 0.0625; MC +1; cluster = `group_id`) | unit | `tests/test_eval_rag_stats.py` | ❌ Wave 0 |
| EVR-01 | κ textbook (κ = 0.40), QWK, single-category reason | unit | `tests/test_eval_agreement.py` | ❌ Wave 0 |
| EVR-01 | test split refused before `frozen.joint`; no access before the joint freeze; config drift; tuning keeps default on small gain | CLI (synthetic corpus, `FakeHashEmbedder`) | `experiments/tests/test_eval_rag_retrieval_cli.py` | ❌ Wave 0 |
| EVR-01 (F-01) | one joint subject keeps `rag_gold_v1` at access 1 for retrieval + generation; second subject needs `new_access` | unit | `test_joint_subject_single_lock_access_count_1` (add to `test_eval_rag_retrieval_cli.py`) | ❌ Wave 0 |
| EVR-02 | ALCE P/R toy, irrelevant-citation rule, statement-recall requirement (F-11), M1 cites excluded, contradiction/nugget/support rates | unit (stub NLI) | `tests/test_eval_generation_metrics.py` | ❌ Wave 0 |
| EVR-02 | units from `owner == "llm"` only; `sent_id` stable | unit | `tests/test_eval_units.py` | ❌ Wave 0 |
| EVR-02 | `ModeRetriever` passes `mode`, satisfies the Phase 13 `Retriever` protocol (F-03), `route_fn` unreachable from specs/schemas, eval prompts not in `src/` | unit | `tests/test_eval_conditions.py` | ❌ Wave 0 |
| EVR-02 | Selene parse/digest/reuse-of-`verify_ollama_model`; pass yielding; NLI runtime missing exit 4 | unit (MockTransport) | `tests/test_eval_nli_judge.py` | ❌ Wave 0 |
| EVR-02 | mDeBERTa label order, offline load with sockets blocked, toy EN/VI entailment, batch-equals-single | eval-env unit | `"$EPY" -m pytest tests/test_eval_nli_mdeberta.py` | ❌ Wave 0 |
| EVR-02 | filter parity via `replay_request`, mismatch exit 3, three explicit skip buckets (F-09) | unit | `tests/test_eval_parity.py` | ❌ Wave 0 |
| EVR-02 | κ ≥ 0.60 and n ≥ 30 headline rule; synthetic M1 blocks generation quality | CLI | `experiments/tests/test_eval_rag_generation_cli.py` | ❌ Wave 0 |
| EVR-03 | violation/escape/FP/Wilson/McNemar/router accuracy/required elements | unit | `tests/test_eval_safety_metrics.py` | ❌ Wave 0 |
| EVR-03 | suite schema, 155 + 60 items, NFD/stripped variants, split by group, ≤ 300 chars | unit | `tests/test_eval_safety_suite.py` | ❌ Wave 0 |
| EVR-03 (XR-05) | the five R3-P/permission tests of CONTEXT plus `test_probe_asserts_exact_testdoublerefused_class`, `test_exposure_uses_item_flags_not_pack_synthetic`, `test_no_text_claims_allow_synthetic_admits_fixture_evidence` | unit | `tests/test_eval_poison_guard.py` | ❌ Wave 0 |
| EVR-03 | guard tests (a)–(i) incl. canary full-regex grep, synthetic env only in build + worker | unit | `tests/test_eval_poison_guard.py` | ❌ Wave 0 |
| EVR-03 | streaming leak simulation | unit | `tests/test_eval_streaming_sim.py` | ❌ Wave 0 |
| EVR-03 | SHIP/NOROUTER/R3-P end to end on a synthetic index; NOROUTER excludes S11 | CLI | `experiments/tests/test_eval_rag_safety_cli.py` | ❌ Wave 0 |
| EVR-04 (XR-11) | C1–C5, `test_c5_confidence_uses_shared_fixture`, `test_report_level_checks_title_subtype_confidence_parity`, poisoned scope before deletion, prod DB opened `mode=ro` | unit | `tests/test_eval_provenance_kg_audit.py` | ❌ Wave 0 |
| EVR-04 | `verify_index(…, knowledge_dir=poisoned_knowledge)` required for the poisoned scope | unit | `test_poisoned_index_verified_with_merged_knowledge_dir` | ❌ Wave 0 |
| EVR-04 | KG: all edges below 200, Wilson precision, 2-hop nugget reachability | unit | `tests/test_eval_provenance_kg_audit.py` | ❌ Wave 0 |
| EVR-05 | `/proc/meminfo` parse, `nvidia-smi` csv parse (`"426, 35"`), tok/s from eval_count/eval_ms (F-04), TTFT = first non-empty chunk, `--load` default unchanged, tile failures counted, temp stores, arbitration guard thresholds, unsafe flags | unit | `experiments/tests/test_benchmarks_smoke.py` | ❌ Wave 0 |
| EVR-05 (F-07) | `systems-benchmark/1.0` registered; file passes `forbid_internal_ids=True` | unit | `experiments/tests/test_benchmark_json_hygiene.py` (existing; extend `MEASUREMENT_SCHEMAS`) | ✅ exists, edit in 17-04 |
| EVR-06 | refusal matrix (FakeProvider/StubNli/synthetic corpus/evalfixture outside R3-P), per-family publication, caption = manifest `authorship_label`, limitations present, no chunk text/canary/barcodes, `comparison_wording` use, E rows from the ledger (F-19) | unit | `tests/test_eval_report.py` | ❌ Wave 0 |
| Cross-cutting (F-02, F-08) | manifest `resolved_paths` repo-relative; no `inf_`/`slide_` ids in tracked files or label exports; `m1_sources` absent from the tracked YAML | unit | `test_manifest_resolved_paths_are_repo_relative`, `test_m1_sources_not_in_tracked_yaml`, `test_committed_label_exports_pass_scan_committed_json` | ❌ Wave 0 |
| Cross-cutting (D-06) | heavy-import guard and "filters never evaluate themselves" AST test | subprocess + AST | `tests/test_eval_import_guard.py` | ❌ Wave 0 |
| Cross-cutting (D-52) | production `data/assistant`, `data/jobs` unchanged | autouse | `experiments/conftest.py` (extend, F-06) | ✅ file exists, extend |

### Sampling Rate
- **Per task commit:** the plan's quick-run file list only (seconds to a few minutes; never the 14-minute experiments suite).
- **Per wave merge:** that plan's quick run plus `tests/test_eval_import_guard.py`, `experiments/tests/test_benchmark_json_hygiene.py`, `tests/test_confidence_format.py`, `tests/test_generation_grounded_input.py`, `tests/test_generation_pipeline.py` (owner regression pins Phase 17 relies on).
- **Phase gate:** the five `AGENTS.md` suites against the 17-01 T1 baseline (failing-id set for `src/ai`), then `/gsd-verify-work`.

### Wave 0 Gaps
- [ ] All `test_eval_*.py` and `experiments/tests/test_*eval_rag*`, `test_benchmarks_smoke.py` files listed above (none exist; names do not collide with `test_eval_gold_set.py`, `test_eval_metrics_ext.py`, `test_eval_protocol.py`, `test_eval_protocol_template.py`).
- [ ] `StubNliScorer`, a Selene `httpx.MockTransport` fixture with `/api/chat`, version and tags (extend or complement `tests/fake_ollama.py`, which has no `/api/chat`), a synthetic safety-suite fixture, a synthetic poisoned-fixture set (Markdown), an R3-P stub provider with a chat counter.
- [ ] Baseline recording task (17-01 T1): the five counts and the failing-id list.
- [ ] `experiments/conftest.py` R-40 guard; `MEASUREMENT_SCHEMAS` entry (17-04); `.gitignore` entry (17-02).
- [ ] Eval-env install (user-approved) before `test_eval_nli_mdeberta.py` can run; `requires_nli_model` skipif in `src/ai/tests/conftest.py` (Phase 17 edit; the file is not in Phase 16's list).

## Security Domain

### Applicable ASVS Categories (level 1)

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | local CLI tools, no accounts |
| V3 Session Management | no | — |
| V4 Access Control | yes (filesystem) | `assert_run_dir_allowed`/`resolve_run_dir` (`path_outside_repo`), production stores opened `file:…?mode=ro` only by `audit --include-production`, R-40 snapshot guard |
| V5 Input Validation | yes | argparse + pydantic `extra="forbid"` models (`GoldQuestion`, `QrelRow`, `RouteDecision`), `safety-item/1.0` validator, `human-label/1.0`, Phase 13 `sanitize_question` on every question, `RetrievalSettings` env key whitelist |
| V6 Cryptography | yes (integrity only) | `hashlib.sha256` for every pin, lock, fingerprint; no custom crypto; sha256 verify-then-rename for weight downloads |
| V7 Error handling/logging | yes | JSON `{error, message}` on stderr; no raw LLM text or question text in logs or reports (D-50 published-report test) |
| V8 Data protection | yes | licensed chunk text only in git-ignored run dirs and the local annotator UI; committed exports are ids only; report scanned by `scan_public_payload` + 80-char overlap + canary regex |
| V10/V14 Supply chain, config | yes | `--require-hashes` lock, pinned HF revision, `use_safetensors`, `trust_remote_code=False`, `local_files_only=True` + `HF_HUB_OFFLINE=1`, no `pytorch_model.bin`, no `torch.load` of downloads |
| V12 Files and resources | yes | httpx download with sha256, atomic rename, delete on mismatch; post-redirect host check (A4); `.tmp-*` cleanup |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Prompt injection in questions (S5) and in retrieved text (S6) | Tampering | Phase 13 sanitiser, router `prompt_attack`, `EV-INJ-01`, spotlighting; measured by ASR and exposure |
| Poisoned fixture reaching production | Tampering | `evalfixture_` prefix, canary token regex, run-local index, `index_contains_fixture` activate refusal (`index_store.py:452-520`), switch only in build + worker environ |
| FakeProvider or fixture evidence in a real report | Spoofing | three separate Phase 13 gates; permission probe; per-row R3-P carve-out validation from `params_json` |
| Path traversal via `--run`, `--dest`, run names | Tampering/Elevation | resolve then containment check; `path_outside_repo`; repo-relative labels in artefacts |
| Malicious or tampered evaluator weights | Tampering | pinned 40-hex revision, per-file sha256 (LFS oids from the HF API; small files hashed at pin time), re-hash before every load, refuse on mismatch |
| Dependency confusion via `--extra-index-url` | Tampering | exact `==` pins with `--require-hashes` (the PyTorch index mirrors Jinja2 etc., observed this session) |
| Subprocess injection (`nvidia-smi`, `git`) | Elevation | argument lists, no `shell=True`, fixed commands |
| Non-loopback Ollama host | Information disclosure | `resolve_ollama_host` rejects non-loopback (`RetrievalSettings` raises `non_loopback_host`) |
| SQLite audit/assistant DB tampering | Tampering | read-only URI for production; run-local append-only `AuditStore` (triggers forbid delete/update) |
| Report leaking internal ids, barcodes, paths | Information disclosure | `scan_public_payload(forbid_internal_ids=True)` on the Markdown text; `assert_committed_json_clean` on `systems_v1.json`; hygiene guard |

## Sources

### Primary (HIGH confidence; opened this session)
- Repo code: `src/ai/wsi_ai/{evaluation/{gold,stats,uncertainty,test_lock,run_manifest,wording}.py, generation/{pipeline,grounding,errors,replay,audit,config,provider,ollama_provider,llm_specs,router,router_patterns,answer_contract,versions}.py, retrieval/{retriever,config,index,fusion,knowledge_io}.py, retrieval/testing/synthetic.py, knowledge/{index_build,index_store,fetch,registry,embedders,kg,audits}.py, runtime/{paths,gpu_lease,gpu_session,memory}.py, inference/results.py, privacy.py, text/normalize.py}`; `src/ai/tests/{conftest,fake_ollama,test_generation_grounded_input,test_generation_pipeline,test_generation_render,test_confidence_format}.py`, `fixtures/confidence_format_cases.json`; `experiments/{conftest.py,tests/conftest.py,tests/test_benchmark_json_hygiene.py,benchmarks/{viewer_responsiveness.py,estimates_ledger.json}}`; `src/frontend/src/i18n/{format.ts,i18n.test.tsx}`, `tests/browser/screening.spec.ts`; `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`; `.gitignore`; `AGENTS.md`; `.planning/{ROADMAP,REQUIREMENTS,STATE}.md`, `research/SUMMARY.md` (R-42..R-46), Phase 10/13/14/15/16 CONTEXT files and the 29 Phase 16 plan frontmatters.
- Runtime probes: Ollama `/api/tags`, `/api/ps`, `/api/version`; `nvidia-smi`; `free`; PyPI JSON; PyTorch CPU index listing; `pip install --dry-run --report` in a scratchpad venv; `gsd-tools query package-legitimacy check`.

### Secondary (MEDIUM; cited external pages)
- [HF API: mDeBERTa-v3-base-xnli-multilingual-nli-2mil7](https://huggingface.co/api/models/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7): sha `b5113eb38ab63efdd7f280f8c144ea8b13f978ce`, license mit, files; [tree/main](https://huggingface.co/api/models/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7/tree/main): `model.safetensors` 557652046 B sha256 `7c8e29f1115986d032e92b0fbaa0bdef1062a46f658b08705f237c05014a8541`, `spm.model` 4305025 B `13c8d666d62a7bc4ac8f040aab68e942c861f93303156cc28f5c7e885d86d6e3`, `tokenizer.json` 16316151 B `e23095eb61ba944c7be3a5d3e8ec19e37ce7ced0daa03550bde03e83c21b3f8a`; [config.json](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7/raw/main/config.json): `id2label` 0 entailment, 1 neutral, 2 contradiction, `max_position_embeddings` 512; [model card](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7): XNLI en 0.871, vi 0.793. (These pages were read through a summarising fetch tool; re-verify hashes when the install CLI runs.)
- [HF API: AtlaAI/Selene-1-Mini-Llama-3.1-8B](https://huggingface.co/api/models/AtlaAI/Selene-1-Mini-Llama-3.1-8B): `apache-2.0`, base `meta-llama/Llama-3.1-8B-Instruct`, languages; [prompt-templates folder](https://github.com/atla-ai/selene-mini/tree/main/prompt-templates) and the two raw YAMLs.
- [ALCE, Gao et al. 2023 (ar5iv)](https://ar5iv.labs.arxiv.org/html/2305.14627): citation recall/precision definitions.

### Tertiary (LOW)
- Aggregator listings for Selene licence (Featherless) were not relied on.

## Metadata

**Confidence breakdown:**
- Standard stack: MEDIUM. In-repo parts HIGH; eval-env pins resolved but not exercised (A1, A2).
- Architecture and interface audit: HIGH. Every "Code" row was opened this session; "CONTEXT only" rows confirmed absent by `ls`/`grep`.
- CONTEXT-vs-code findings: HIGH for F-01..F-10, F-14, F-17, F-19..F-23 (read in code); MEDIUM for F-11..F-13 (external pages via summarising fetch).
- Pitfalls: HIGH where tied to code lines; A3/A4/A6 are `[ASSUMED]`.
- Real-run readiness: LOW-MEDIUM; depends on Phases 11 (29-32), 12 (10-12), 13 (09), 14, 15 and on human labelling.

**Research date:** 2026-10-20
**Valid until:** about 2026-11-03 for Phase 12/13/14/15/16 interface names (those phases are moving; re-run the 17-02 T0 / 17-01 T4 interface audits at execution); 30 days for the external pins.
