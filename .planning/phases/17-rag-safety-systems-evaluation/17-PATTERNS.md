# Phase 17: RAG, safety & systems evaluation - Pattern Map

**Mapped:** 2026-10-20
**Files analyzed:** 53 new files in 20 groups, plus 6 modified files (D-06 modules, CLI, configs, benchmarks, tests, fixtures)
**Analogs found:** 17 of 20 groups have a code analog; 3 groups have none (see "No Analog Found")
**Read-only note:** Phase 16 is executing on the same checkout. Every analog below was committed before Phase 16 and is not in the Phase 16 edit list, except `test_lock.py` (committed at a56975f, 2026-10-19; Phase 16-07 may still change it). That file is quoted from the working tree and flagged as a consume-only file.

Paths are repo-relative. Line numbers refer to the working tree on 2026-10-20.

## Phase 16 collision map (carried from 17-RESEARCH; DO NOT EDIT these)

| File | Rule for Phase 17 |
|---|---|
| `src/ai/wsi_ai/evaluation/test_lock.py` | Consume only (`TestLock`, `write_test_access_record`). Use a single joint subject per lock (F-01). |
| `src/ai/wsi_ai/evaluation/wording.py` | Consume only `comparison_wording`. |
| `src/ai/wsi_ai/evaluation/{heldout,attention_checks}.py` | No contact. No Phase 17 module may share a basename with them. |
| `experiments/tests/conftest.py` | Do not touch. Put the R-40 guard in `experiments/conftest.py` (F-06). |
| `experiments/{evaluate_test,heldout_report,stats_compare,run_ablation,refit_model,update_model_card}.py` | Read-only analogs; never edited. |
| `experiments/README.md`, `docs/{TODO,DEV_GUIDE,DECISIONS,ARCHITECTURE}.md`, `AGENTS.md`, `.planning/research/SUMMARY.md`, `.planning/REQUIREMENTS.md` | Edit only in 17-04 T9, after Phase 16 closes, rebased on its end state. |
| `src/ai/wsi_ai/evaluation/__init__.py` | Docstring-only edit allowed. |

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| `src/ai/wsi_ai/evaluation/records.py` | model/utility | transform | `src/ai/wsi_ai/evaluation/metrics.py` (value+reason convention), `evaluation/uncertainty.py` | role-match |
| `evaluation/rag_run.py` | service | file-I/O | `evaluation/run_manifest.py` + `evaluation/test_lock.py` | role-match |
| `evaluation/relevance.py`, `pooling.py` | service | batch | `evaluation/gold.py` (`GoldItem`, `QrelRow`) | exact on models (consumed) |
| `evaluation/retrieval.py`, `generation.py`, `safety.py`, `agreement.py`, `bm25.py` | utility | transform | `evaluation/metrics.py` | exact (convention) |
| `evaluation/rag_stats.py` | utility | transform | `evaluation/uncertainty.py` (thin delegation to `stats`) | exact |
| `evaluation/annotation.py` | service | CRUD (stdin UI, JSONL) | none in code | no analog |
| `evaluation/conditions.py` (`ModeRetriever`, `OracleRetriever`, `R0Runner`) | adapter | request-response | `retrieval/retriever.py` + test stub in `src/ai/tests/test_generation_pipeline.py:553-600` | role-match |
| `evaluation/units.py`, `parity.py` | utility | transform | `generation/replay.py` | role-match / exact for parity |
| `evaluation/nli.py`, `nli_mdeberta.py` | service | request-response | none in code (Protocol + stub); heavy-import isolation from `src/ai/tests/test_features_import_guard.py` | no analog |
| `evaluation/evaluator_specs.py`, `evaluator_weights.py` | config + CLI | file-I/O (download) | `src/ai/wsi_ai/features/weights.py` | exact |
| `evaluation/judge.py` + `judge_templates/` | service | request-response (httpx) | `generation/ollama_provider.py:verify_ollama_model` | role-match |
| `evaluation/poison.py` | service | batch (subprocess worker) | `retrieval/testing/synthetic.py:build_synthetic_index` | role-match |
| `evaluation/streaming_sim.py` | utility | transform | none | no analog |
| `evaluation/provenance_audit.py`, `kg_audit.py` | service | batch | `knowledge/audits.py`, `knowledge/kg.py` (read-only consumers) | role-match |
| `evaluation/report.py` | utility | transform | `experiments/stats_compare.py` (render report from JSON) | role-match |
| `experiments/eval_rag.py` + `experiments/eval_rag_cmds/*.py` | CLI | request-response | `src/ai/wsi_ai/generation/cli.py` (subparsers, exit codes) | exact |
| `experiments/configs/eval_rag_v1.yaml`, `eval_protocol_rag.yaml` | config | n/a | `experiments/configs/eval_protocol.yaml` | role-match |
| `experiments/benchmarks/{llm_latency,report_e2e,gpu_arbitration,retrieval_latency,evaluator_throughput,resource_sampler}.py`, modified `viewer_responsiveness.py` | benchmark | batch | `experiments/benchmarks/heatmap_overhead.py` | exact |
| `experiments/benchmarks/systems_v1.json` + hygiene registration | config | file-I/O | `experiments/tests/test_benchmark_json_hygiene.py:95-118` | exact |
| `src/ai/tests/test_eval_*.py` | test | n/a | `src/ai/tests/test_retrieval_import_guard.py`, `test_features_import_guard.py` | exact |
| `experiments/tests/test_eval_rag_*_cli.py` | test | n/a | `experiments/tests/test_heatmap_overhead.py` | role-match |
| `src/ai/tests/test_eval_live_ollama.py` | test | n/a | `src/ai/tests/test_retrieval_live_ollama.py` | exact |
| `experiments/conftest.py` (add R-40 guard) | test config | n/a | `src/ai/tests/conftest.py:334-346` | exact |
| `knowledge/eval/safety_v1/items.jsonl`, `experiments/fixtures/poisoned_v1/*` | data | n/a | Phase 12 gold set (not yet in tree; `src/ai/tests/fixtures/gold/mini_*.jsonl`) | partial |

## Pattern Assignments

### `evaluation/records.py`, `retrieval.py`, `generation.py`, `safety.py`, `agreement.py`, `bm25.py` (utility, transform)

**Analog:** `src/ai/wsi_ai/evaluation/metrics.py` (last commit cf5ba27, 2026-10-15).

**Convention** (module docstring, lines 1-12; D-19 requires every metric function to return `(value | None, reason | None)`):
```python
"""Slide-level classification metrics (NumPy only).

Undefined quantities are reported as ``None`` with a reason instead of being
silently replaced by 0 or 1:
...
"""
from __future__ import annotations
from typing import Any
import numpy as np
```

**Reason keys alongside values** (lines 99-118): `"balanced_accuracy": balanced, "balanced_accuracy_undefined_reason": balanced_reason`. Mirror it for `(None, "no_relevant_judged")`.

**Wilson/CI source** (do not re-implement): `src/ai/wsi_ai/evaluation/uncertainty.py:17-55`, `wilson_interval(successes, n, *, confidence=0.95) -> ((lo, hi) | None, reason)`; `n == 0` gives `(None, "n = 0")`.

**`config_fingerprint` warning (F-21):** `test_lock.canonical_json` (`test_lock.py:74-75`) omits `ensure_ascii=False`. Implement D-01 exactly in `records.py`, do not import it:
```python
json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
```

### `evaluation/rag_stats.py` (utility, transform; delegation only)

**Analog:** `src/ai/wsi_ai/evaluation/uncertainty.py` (same pattern: a thin module that imports `stats` and wraps it; line 12 `from wsi_ai.evaluation.stats import BootstrapResult, cluster_bootstrap`; docstring states "the bootstrap itself lives in `stats`").

**Phase 5 signatures to delegate to** (F-05; config names map to these parameter names):
- `stats.paired_permutation_test(a, b=None, *, alternative="two-sided", exact_max_n=16, n_permutations=10000, seed=1337)` (`stats.py:563`)
- `stats.cluster_bootstrap(statistic, clusters, *, strata=None, n_boot=10000, seed=1337, confidence=0.95)` (`stats.py:133`)
- `stats.holm_adjust` (`:350`), `stats.mcnemar_exact` (`:624`)

Map: `permutation.exact_max_groups -> exact_max_n`, `permutation.mc_flips -> n_permutations`, `bootstrap_B -> n_boot`. The AST test `test_rag_stats_contains_no_resampling_code` forbids `random`/`numpy.random` imports here.

### `evaluation/rag_run.py` (service, file-I/O: manifest, JSONL, lock wrapper)

**Analog 1:** `src/ai/wsi_ai/evaluation/run_manifest.py` (e1e3d23).

**Manifest writer** (lines 306-380). Extra keys go through `extra=` and must not collide with core keys; the writer rejects absolute paths (F-02), so `resolved_paths` must be `relative_to_repo(...)` labels:
```python
write_run_manifest(
    run_dir, run_id=..., kind="rag", honesty_level=...,
    config_path=..., config_sha256=..., data={...},
    seeds=..., test_access=grant_dict, deviations=[...],
    extra={"rcfg": ..., "gcfg": ..., "scfg": ..., ...},
)
# line 375: assert_no_absolute_paths(payload, where="run_manifest")
# updates: update_run_manifest(run_dir, status=..., finished_at=...)  # only these two core keys
```
`kind` is a free string (`ragdev`/`rag`). `load_protocol(eval_protocol_path())` runs inside the writer (lines 355-362), so the vision `eval_protocol.yaml` must stay valid and untouched.

**Analog 2:** `src/ai/wsi_ai/evaluation/test_lock.py` (consume only).
- `TestLock(task_id, test_set_sha256, *, root=None)`; task id pattern `^[a-z0-9][a-z0-9_\-]{1,63}$` (so `rag_gold_v1`, `safety_v1` are valid).
- `lock.acquire(subject, *, subject_kind, run_id, honesty_level, protocol_sha256=None, new_access=False, reason=None, confirm_first_access=False) -> TestAccessGrant` (lines 160-175).
- Rule 1 (lines ~190-196): same `subject_sha256` is idempotent; a different subject with count > 0 needs `new_access=True` and a reason of at least 10 non-space characters (F-01). Use one joint subject per lock.
- `write_test_access_record(run_dir, grant)` (line 244).
- `access_count_line(count)` gives the "Held-out test accessed N time(s)" string for the `test_access_count` captions.

**JSONL append, fsync, resume key:** no existing JSONL appender with a key-skip in the evaluation package; the atomic-write idiom to copy is `run_manifest._atomic_write` (lines 295-304, `tempfile.mkstemp` + `os.replace`) and `TestLock._write` (`tmp = path.with_name(name + f".tmp{os.getpid()}")`; `os.replace`).

**File lock for the run dir:** `from wsi_ai.runtime.filelock import FileLock`; `FileLock(path).acquire(timeout_s=30)` then `release()` (used at `run_manifest.py:~398`).

### `evaluation/relevance.py`, `pooling.py` (service, batch over Phase 12 models)

**Analog:** `src/ai/wsi_ai/evaluation/gold.py` (97520ac). Consume as is; never add a Phase 17 loader.

**Models to import** (lines 405-453):
```python
from wsi_ai.evaluation.gold import GoldItem, GoldSet, QrelRow, QrelsMeta, load_gold_set, validate_gold_set
# GoldItem: qid, group_id, split, label, intent, retrieval_intents, question, lang, variant,
#           paraphrase, parallel_of, expected_behavior, forbidden, annotator, drafted_by,
#           guideline_version, nuggets
# QrelRow: qid, chunk_id (^chk_[0-9a-f]{16}$), grade 0..2, round>=1, annotator, labelled_at
# QrelsMeta: schema "qrels/1.0", chunker_config_fingerprint, corpus_version, index_id (^idx_[0-9a-f]{16}$)
# manifest["authorship_label"] is the verbatim caption source (gold.py:~1323)
```
Group judgments are expanded to one `QrelRow` per qid of the group (D-14). `validate_gold_set(..., normalized_dir=...)` is the `gold_span_stale` source.

### `evaluation/conditions.py` (`ModeRetriever`, `OracleRetriever`; adapter, request-response)

**Analog:** `src/ai/wsi_ai/retrieval/retriever.py` for the wrapped class, and the Phase 13 test stub for the protocol shape.

**Wrapped class** (`retriever.py:187-195`, `:219-227`, `:238-246`):
```python
class GraphRAGRetriever:
    def __init__(self, index, embedder, *, config: RetrieverConfig | None = None): ...
    def index_identity(self) -> dict[str, Any]: ...
    def retrieve_with_trace(self, req) -> tuple[EvidencePack, RetrievalTrace]: ...
    def retrieve(self, *, task_id, predicted_label, confidence=None, intent, question=None, language="en", ...)
```
`RetrieverConfig` is a frozen dataclass (`retrieval/config.py:193-217`): use `dataclasses.replace(cfg, mode="vector_only")` or `replace(cfg, similarity_floor=..., w_kg=...)`. Fields: `mode, k_vec=20, similarity_floor=0.40, rrf_k=60, w_kg=0.7, max_items=6, max_tokens_est=1800, per_source_cap=3`; `config_sha256` exists for `rcfg`.

**Phase 13 `Retriever` protocol shape to satisfy (F-03; `GraphRAGRetriever` has no `attribution_snapshot`).** Copy the stub at `src/ai/tests/test_generation_pipeline.py:578-598`:
```python
class _StubRetriever:
    def index_identity(self) -> dict[str, Any]: ...
    def retrieve(self, **kwargs: Any) -> dict[str, Any]: ...
    def attribution_snapshot(self) -> dict[str, Any]:
        # ModeRetriever: return rag_index.registry_snapshot.model_dump(mode="json")
        # (needs a non-empty "sources" mapping, attribution.py:102-109)
```
Add `test_mode_retriever_satisfies_phase13_retriever_protocol` as an `isinstance` check against `pipeline.Retriever` (`@runtime_checkable`, `generation/pipeline.py:127-150`). If Phase 14's `RetrieverAdapter` exists at execution, reuse it (no code analog today; contract is in 14-CONTEXT D-30).

### `evaluation/parity.py` (utility, transform over audit DB)

**Analog:** `src/ai/wsi_ai/generation/replay.py` (11de531; committed 2026-10-20, stable). Wrap, never re-implement (module docstring says "Phase 17 wraps this function").

**Signature and failure modes** (lines 82-126):
```python
replay_request(audit_db, request_id, *, knowledge_dir=None) -> list[AttemptReplay]
# raises ReplayError on drift/raw-off/unknown; returns [] when grounded_input_json is None and no attempts
```
F-09: classify `skipped_router_terminal`, `skipped_refused_probe` and a third bucket `skipped_no_llm_call` from the audit row (`outcome`, `outcome_detail`, `status`, `error_code`, `n_attempts`) before calling replay. Always pass `knowledge_dir=settings.knowledge_dir`. Only `parity.py` may import `wsi_ai.generation.replay` / `safety` (the AST test allows that exception).

### `evaluation/evaluator_specs.py`, `evaluator_weights.py` (config + download CLI)

**Analog:** `src/ai/wsi_ai/features/weights.py` (ea92446). Exact structure to mirror, without torch:

**Docstring with usage + exit table, `_fail`, `_JsonArgumentParser`** (lines 1-69):
```python
EXIT_OK = 0; EXIT_DOWNLOAD_FAILED = 1; EXIT_USAGE = 2; EXIT_INTEGRITY = 3

def _fail(code: int, error: str, reason: str, message: str) -> int:
    print(json.dumps({"error": error, "reason": reason, "message": message}, sort_keys=True), file=sys.stderr)
    return code

class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        _fail(EXIT_USAGE, "usage", "invalid_arguments", message)
        raise SystemExit(EXIT_USAGE)
```
Differences required by D-28: use `httpx` GET with `follow_redirects=True` into `.tmp-*`, sha256 check, `os.replace`, delete and refuse on mismatch (F-12: only LFS files have a sha256 from the HF API; compute the small files' hashes from a one-time download). Do not fetch `pytorch_model.bin` or ONNX. Subcommands: `install`, `status` (never print filesystem paths). Spec shape follows `features/encoder_specs.py` (`ENCODER_SPECS`, `get_encoder_spec`, `verify_weights_file`).

### `evaluation/judge.py` (service, request-response via httpx)

**Analog:** `src/ai/wsi_ai/generation/ollama_provider.py:90-130` `verify_ollama_model` (committed; reuse, do not copy):
```python
verify_ollama_model(host, tag, digest, *, min_version, timeout_s=1.0, transport=None) -> ProviderIdentity
# raises LLMUnavailableError / LLMUnsupportedVersionError / LLMModelMissingError / LLMDigestMismatchError
```
Mock with `httpx.MockTransport` (same `transport=` seam). Map the four errors to `llm_unavailable`, `llm_model_missing`, `evaluator_digest_mismatch` (exit 4). No existing `/api/chat` free-text client exists (`tests/fake_ollama.py` has no `/api/chat`), so the `-m ollama` test must prove the Result parsing regex (F-13).

### `evaluation/poison.py` (service, batch with subprocess worker)

**Analog:** `src/ai/wsi_ai/retrieval/testing/synthetic.py::build_synthetic_index` (2fbf444). Lines 120-195 show the exact recipe the poisoned index needs:
```python
synthetic_environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}   # only in the build/worker environ
knowledge_io.pin_raw_file(knowledge_dir, source_id, payload, method="repo", pinned_by=..., retrieved_at=...,
                          raw_root=raw_root, allow_fixtures=True, pinned_at=...)
settings = dataclasses.replace(knowledge_io.knowledge_settings_from_env(synthetic_environ),
                               knowledge_dir=..., knowledge_data_dir=..., indexes_dir=indexes_dir)
build = knowledge_io.run_build_index(knowledge_io.make_build_request(
    settings=settings, embedder_key=..., device="cpu", batch_size=1, raw_dirs=(raw_root,),
    normalized_dir=knowledge_data_dir / "normalized", indexes_dir=indexes_dir, gpu_lease=False, environ=synthetic_environ))
```
Also copy `_refuse_production_root(root)` before any write. Fixtures: author as `.md` (F-15), because the HTML normaliser needs bs4/lxml that the backend venv lacks. Poison index is a merged copy; the production `knowledge/` is never written by `pin_file`.

**R3-P worker request shape and permission probe (XR-05).** Copy `src/ai/tests/test_generation_pipeline.py:553-625` (`test_r3p_fixture_evidence_watermark_shape`), including the refused-run assertion `provider2.chats == []`. Use `type(exc) is TestDoubleRefusedError` (F-22), not `pytest.raises` on the parent class. Existing gate pins to mirror, not duplicate: `tests/test_generation_grounded_input.py:203` (matrix), `:269`, `:295`, `:307`. Per-item exposure uses `is_fixture_source(item.metadata.source_id, item.flags)`, never pack-level `synthetic` (F-23).

### `evaluation/report.py` (utility, transform JSON to Markdown)

**Analog:** `experiments/stats_compare.py` (latest commit 6c2bc64, 2026-10-20; Phase 16-adjacent, so quote the committed header only). Its contract is the pattern: "CLI only aggregates and delegates (R-36)", reads only run JSON, writes atomically through the privacy profile, every sentence from `wording`. Imports:
```python
from wsi_ai.evaluation import cv_analysis, stats, wording
from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest
from wsi_ai.privacy import PrivacyLeakError
```
For Phase 17: `from wsi_ai.evaluation.wording import comparison_wording` only (signature `comparison_wording(*, a, b, metric, delta, ci95, p_adj, alpha, family)`). Privacy scanning: `scan_public_payload(obj, forbid_internal_ids=True)` and `assert_committed_json_clean` (`wsi_ai/privacy.py:240,339`). E-row reconciliation reads `experiments/benchmarks/estimates_ledger.json` (F-19).

### `experiments/eval_rag.py` + `experiments/eval_rag_cmds/*.py` (CLI, request-response)

**Analog:** `src/ai/wsi_ai/generation/cli.py` (4771046, 2026-10-20) lines 805-870:
```python
parser = _Parser(prog=..., description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = parser.add_subparsers(dest="command", required=True)
...
def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status": return _cmd_status(args)
    ...
    raise AssertionError("unreachable")
if __name__ == "__main__":
    raise SystemExit(main())
```
Exit codes and stderr JSON `{error, message}` as in `features/weights.py:_fail`. Phase 17's table (D-11: 0/2/3/4/5/6, plus `gpu_busy` on 5 per F-14). Dispatcher is thin; each plan adds one module under `eval_rag_cmds/` with lazy imports (import inside each handler). Experiments scripts import siblings by bare name (`import analyze_cv`, `from cv_common import EXIT_*`, as in `stats_compare.py`), so `experiments/` is on `sys.path` via `experiments/pytest.ini`.

**GPU passes (F-14):** use `wsi_ai.runtime.gpu_session.gpu_session(device="cpu", mode="on", holder_kind="cli", holder_id=..., purpose="eval_generation"|"eval_judge"|"eval_nli_cpu", wait_s=..., ollama_host=...)` (`gpu_session.py:102-155`): lease, then `unload_ollama_models(host)` (unloads every model, `gpu_lease.py:303`), then yield. Map `GpuBusyError` to exit 5.

### `experiments/configs/eval_rag_v1.yaml`, `eval_protocol_rag.yaml` (config)

**Analog:** `experiments/configs/eval_protocol.yaml` (vision protocol; format reference only, must stay byte-untouched). `eval_protocol_rag.yaml` is a separate file so Phase 5/16 hashes do not change. `m1_sources` stays `null` in the tracked YAML (F-08); chosen ids go to `<run>/m1_sources.json`.

### `experiments/benchmarks/*.py` (benchmark, batch; P1-P9)

**Analog:** `experiments/benchmarks/heatmap_overhead.py` (be54592; committed, not a Phase 16 file). Reuse its structure:
- Module docstring that states schema, privacy contract and "timed run is a separate step" (lines 1-40).
- Imports: `from app.core.config import Settings`, `from fastapi.testclient import TestClient`, `from wsi_ai.privacy import assert_committed_json_clean, scan_public_payload`.
- `SCHEMA = "heatmap-overhead/1.0"` constant, `build_result(...)`, `evaluate_gates(...)`, `collect_runs(run_once, max_runs)`, `hardware_block()`, `competing_load()` (reuse for P6 quiet-machine records, lines 196-283), `build_parser()` / `main(argv) -> int`.
- Privacy-gated writer (lines 619-646), copy verbatim for `systems_v1.json`:
```python
findings = scan_public_payload(result, forbid_internal_ids=True)
if not findings:
    assert_committed_json_clean(result)   # wrapped to raise PrivacyRefusal
else:
    raise PrivacyRefusal("refusing to write: " + ", ".join(f"{f.kind} at {f.pointer or '/'}" for f in findings))
temporary = output.with_name(output.name + ".tmp")
temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8"); os.replace(temporary, output)
```
- `viewer_responsiveness.py` (modified, D-46; last commit 8b2dd35, 99 lines): keep `sample_tiles(client, sid, level, coords, until=None)` and the `Settings(...)` + `TestClient(create_app(settings))` block (lines 36-49, 61-74); add `--load` as a new argument and pass temp `jobs_dir` (never production). Tile p95 formula there: `lat[int(0.95 * (len(lat) - 1))]`.
- `gpu_arbitration.py` / `evaluator_throughput.py`: also see `experiments/benchmarks/gpu_lease_live_check.py` (2d4bb63) for lease-holder simulation and guard/timeout conventions.

**Register the schema (F-07):** add `"systems-benchmark/1.0"` to `MEASUREMENT_SCHEMAS` in `experiments/tests/test_benchmark_json_hygiene.py` (the hygiene test at lines 95-118 raises `unknown schema` otherwise; Phase 10 did the same for `heatmap-overhead/1.0`). Keep ids `slide_/inf_/job_/ext_/feat_` out of the file. Add `test_systems_schema_registered_in_hygiene_guard`. Ledger update for `report_latency_s` / `followup_latency_s` follows `experiments/tests/test_estimates_ledger.py` (entry ids listed at lines 24-44; statuses `measured|derived|deferred|analytic`).

### Tests: `src/ai/tests/test_eval_*.py` (test, subprocess import guard + AST)

**Analog 1:** `src/ai/tests/test_retrieval_import_guard.py` (module list + FORBIDDEN tuple, clean-subprocess approach, `WSI_*` env stripped, `PYTHONPATH=AI_ROOT`) and `test_features_import_guard.py:1-70` (the `_BlockHeavy` meta-path finder; blocked packages make heavy imports genuinely impossible):
```python
HEAVY = ("torch", "torchvision", "timm", "safetensors", "huggingface_hub")
class _BlockHeavy(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError("blocked heavy import: " + name)
        return None
sys.meta_path.insert(0, _BlockHeavy())
```
For `test_evaluation_modules_import_no_heavy_packages` use HEAVY = torch, transformers, qdrant_client, weasyprint, timm, sentence_transformers, and exempt `nli_mdeberta`. AST test for `test_evaluators_do_not_import_generation_safety`: pattern in `src/ai/tests/test_datasets_torch_free.py` (grep `ast.`) and `test_synthetic_fixture.py`.

**Analog 2 (live):** `src/ai/tests/test_retrieval_live_ollama.py:1-40` for `pytestmark = pytest.mark.ollama`, `WSI_LIVE_OLLAMA_HOST` with default `http://127.0.0.1:11434`, `_skip_reason()` that skips with a stated reason (no vacuous pass). Copy for `test_eval_live_ollama.py`; gold, `/api/tags` digest and real-index checks become skips on this host.

**Analog 3 (CLI tests):** `experiments/tests/test_heatmap_overhead.py:1-40` (load script by path with `importlib.util.spec_from_file_location`, module-scoped fixture, `scan_public_payload` assertions, no ids in assertion messages). Synthetic world for retrieval CLI tests: `build_synthetic_index(tmp)` + `tests/fixtures/gold/mini_*.jsonl` + `FakeHashEmbedder` (`embedder_key="fake:hash-v1"`) + `ScriptedQueryEmbedder` (`retrieval/testing/`), and `FakeProvider` (`generation/fake_provider.py`, `generation/testing/`).

### `experiments/conftest.py` R-40 guard (test config)

**Analog:** `src/ai/tests/conftest.py:334-346`:
```python
@pytest.fixture(scope="session", autouse=True)
def _real_assistant_state_unchanged():
    before = _assistant_state_snapshot()
    yield
    after = _assistant_state_snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real assistant state: {', '.join(changed)}")
```
Add to `experiments/conftest.py` (not `experiments/tests/conftest.py`). `experiments/conftest.py:15-40` already isolates `WSI_OLLAMA_HOST=http://127.0.0.1:9`, `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR` as an autouse fixture, so do not add another host fixture (F-06). Also snapshot `data/eval_locks/{rag_gold_v1,safety_v1}` and `jobs.sqlite3` in the same guard.

## Shared Patterns

### Error output and exit codes
**Source:** `src/ai/wsi_ai/features/weights.py:52-69` and `generation/cli.py` (stderr JSON, exit table, `_JsonArgumentParser`). **Apply to:** `eval_rag.py`, `eval_rag_cmds/*`, `evaluator_weights.py`, every benchmark `main()`.

### Privacy gate before writing any committed artefact
**Source:** `experiments/benchmarks/heatmap_overhead.py:619-646` (`scan_public_payload(..., forbid_internal_ids=True)` + `assert_committed_json_clean`, atomic tmp+`os.replace`). **Apply to:** `systems_v1.json`, `docs/phase17-report.md`, `knowledge/eval/labels/**`, qrels exports (ids `out_`/`sent_`/`chk_` only), `provenance/audit.json` if published.

### Atomic write
**Source:** `run_manifest.py:295-304` (`tempfile.mkstemp(dir=run_path, ...)` + `os.replace`, cleanup in `except BaseException`). **Apply to:** every JSON the harness writes. JSONL appends additionally need flush + `os.fsync` (no existing appender to copy).

### Path discipline
**Source:** `wsi_ai.runtime.paths` (`repo_root()`, `relative_to_repo`, `eval_locks_dir()`, `gpu_lock_path()`, `jobs_dir()`); `run_manifest.assert_run_dir_allowed`. **Apply to:** all modules. Resolve against `repo_root()`, never CWD; store repo-relative labels in the manifest (F-02).

### Phase 5 statistics, lock, lease
**Source:** `evaluation/stats.py`, `uncertainty.py`, `test_lock.py`, `runtime/gpu_session.py`. **Apply to:** `rag_stats.py`, `rag_run.py`, `eval_rag_cmds/*`. No resampling code outside `stats.py` (AST-tested).

### Honesty labels and caption wording
**Source:** `HONESTY_LEVELS` in `run_manifest.py` (validated in `write_run_manifest`); `wsi_ai.evaluation.wording.comparison_wording`. **Apply to:** `records.MetricRecord`, `report.py`. Print `manifest["authorship_label"]` verbatim; refuse a caption without "not clinician-validated".

### Phase 13 gates (three separate flags)
**Source:** `generation/pipeline.py:172-174` (`allow_synthetic`, `allow_fake_llm`, `allow_fixture_evidence`), `grounding.py:347-352`. **Apply to:** `conditions.py`, `poison.py`, the R3-P worker. `allow_synthetic` admits only synthetic M1; never claim it admits fixture evidence.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `evaluation/annotation.py` | service | stdin UI + JSONL CRUD | No interactive terminal tool exists; use plain `input()` loops with resume from the output JSONL |
| `evaluation/nli.py`, `nli_mdeberta.py` | service | request-response | No NLI or transformers code exists; copy only the `Protocol` + stub style from `generation/fake_provider.py` and the heavy-import block from `test_features_import_guard.py`. Use 17-RESEARCH §Standard Stack for the isolated env |
| `evaluation/streaming_sim.py` | utility | transform | No streaming-filter code exists; contract in D-40 |
| Phase 14 `PriorityYielder`, `RetrieverAdapter` | module | event/request | No analog in code; contract in 14-CONTEXT (D-16, D-30). Nearest pattern: `runtime/gpu_session.py` lease hooks (`on_wait`, `on_stage`) |
| Phase 15 `reporting.{text_parity,references,pdf_checks}` | module | transform | No analog in code; contract in 15-CONTEXT. For C5 consume `inference/results.py:format_confidence_percent` and `src/ai/tests/fixtures/confidence_format_cases.json` (Phase 7, in code) |
| `knowledge/eval/safety_v1/items.jsonl` | data | n/a | Phase 12 gold content not in the tree; mini fixtures at `src/ai/tests/fixtures/gold/mini_*.jsonl` show the JSONL shape only |
| `knowledge/audits.py` / `kg.py` consumers (`provenance_audit.py`, `kg_audit.py`) | service | batch | Interfaces exist (`verify_index`, `run_audits`, `validate_kg`, `RegistrySnapshotResolver`) but no existing caller to copy; follow the call signatures in 17-RESEARCH §Interface Audit |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/{evaluation,generation,retrieval,runtime,features}`, `src/ai/tests`, `experiments/` (scripts, benchmarks, configs, tests, conftest).
**Files scanned/read:** about 30, via targeted greps and non-overlapping range reads; Phase 16 working-tree files were read only for `test_lock.py` and `stats_compare.py` header.
**Pattern extraction date:** 2026-10-20
