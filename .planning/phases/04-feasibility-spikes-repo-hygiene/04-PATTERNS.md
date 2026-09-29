# Phase 4: Feasibility spikes & repo hygiene - Pattern Map

**Mapped:** 2026-09-29
**Files analyzed:** ~45 (create + modify, across 04-01..04-04)
**Analogs found:** 45 / 45 (04-CONTEXT.md's own `<code_context>` already names most analogs; this
file adds concrete excerpts and file classification for the planner)

Note: 04-CONTEXT.md and 04-RESEARCH.md are exceptionally detailed already (exact line numbers,
golden values, full function signatures). This PATTERNS.md does not repeat that content; it adds
the *shape to copy from* (imports, error/CLI/test conventions) with line-anchored excerpts, per the
orchestrator's brief.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| `.gitignore` | config | — | (self; D-01/D-02 literal text is canonical in CONTEXT) | n/a |
| `src/backend/tests/test_repo_hygiene.py` | test | batch/parametrized subprocess checks | `src/backend/tests/test_api_slides.py` (fixture/parametrize style) + `git check-ignore` via `subprocess` | role-match |
| `src/backend/app/api/routes/{patches,slides}.py` | route/controller | request-response | itself (modify only: delete 2 fields) | exact |
| `src/backend/app/schemas/{slides,tissue,analysis}.py` | model (Pydantic schema) | request-response | itself (modify only: add/remove fields) | exact |
| `src/backend/app/services/patch_service.py` | service | CRUD (config→grid→persist) | itself (modify only) | exact |
| `src/backend/app/errors.py` | utility (domain exceptions) | — | itself (add `PatchCountLimitExceededError`) | exact |
| `src/frontend/src/services/api.ts` | service (API client types) | request-response | itself (modify only: remove/add optional TS fields) | exact |
| `src/ai/wsi_ai/imaging/patch_extraction.py` | service/algorithm (torch-free geometry) | transform | itself (add dataclass fields, `__post_init__`, new error, `resolve_level0_footprint`) | exact |
| `src/ai/wsi_ai/imaging/patch_sampling.py` | service/algorithm | transform | itself (add fields to `PatchGridResult`, replace silent truncation) | exact |
| `src/ai/wsi_ai/imaging/patch_manifest.py` | service/algorithm (persistence) | file-I/O | itself (add `resolution` block, atomic-write pattern already present) | exact |
| `experiments/prepare_features.py` | CLI script | batch | itself (`prepare_manifest`, `main(argv=None)`) | exact |
| `experiments/spikes/spikelib.py` | utility (shared lib, torch-free) | — | `wsi_ai/imaging/patch_manifest.py` (`atomic_publish_dir`, hashing-as-identity) + `experiments/prepare_features.py` (`main(argv=None)`, `Path(__file__)` root resolution) | role-match |
| `experiments/spikes/ollamalib.py` | utility (HTTP client wrapper) | request-response (sync HTTP) | no direct analog in repo (no existing Ollama client); use `httpx`/`requests` idiom already vendored (`httpx` present in venv per RESEARCH) | no analog |
| `experiments/spikes/spike_llm_runtime.py` etc. (SPK-01..05, `build_estimates_ledger.py`) | CLI script (measurement) | batch / streaming (SPK-01) | `experiments/benchmarks/benchmark_feature_extraction.py` (report header, `software_versions()`, `argparse` shape, JSON output pattern) | role-match |
| `experiments/spikes/README.md`, `requirements-spikes.txt`, `constraints-spikes.txt` | config/docs | — | `experiments/README.md`, `src/ai/pyproject.toml` optional-extras pattern | role-match |
| `experiments/spikes/fixtures/*.json` | fixture data | — | none needed (synthetic, D-21) | no analog |
| `src/backend/tests/test_repo_hygiene.py`, `experiments/tests/test_benchmark_json_hygiene.py`, `experiments/tests/test_spikelib.py` | test | batch (parametrized) | `src/backend/tests/conftest.py` fixture style; `experiments/tests/test_experiment_scripts.py` (repo root from `Path(__file__)`) | role-match |
| `experiments/tests/conftest.py` | test fixture/config | — | `src/backend/tests/conftest.py` (fixture shape); no existing `experiments/tests/conftest.py` (new convention, confirmed absent by RESEARCH pitfall #3) | no analog (first of its kind) |
| `experiments/tests/{test_spike_llm_logic,test_spike_retrieval_logic,test_spike_encoder_logic,test_spike_gdc_logic,test_spike_pdf_logic,test_estimates_ledger}.py` | test | pure-logic unit tests | `src/ai/tests/test_patch_extraction.py` (dataclass/pure-function unit test style) | role-match |
| `src/ai/tests/{test_patch_extraction,test_patch_manifest}.py` | test | golden/regression | itself (modify: add `TestMppTolerance`, `TestExtractionIdentityRegression`, `TestPatchLimits` classes) | exact |
| `src/backend/tests/{test_patch_api,test_api_slides,test_analysis_api}.py` | test | request-response (TestClient) | itself (modify only) | exact |
| `src/backend/tests/test_phase2_real_svs.py` | test | real-data integration | itself (modify: add tmp-`processed_dir` real test, D-16) | exact |
| `docs/{DECISIONS,TODO,DEV_GUIDE,ARCHITECTURE}.md`, `AGENTS.md`, `experiments/README.md` | docs | — | itself (existing ADR-15..24 format) | exact |
| `docs/phase4-report.md` | docs (Vietnamese report) | — | prior phase2/3 report docs (see Shared Patterns) | role-match |

## Pattern Assignments

### `src/backend/app/errors.py` (utility, add `PatchCountLimitExceededError`)

**Analog:** itself — follow the existing `WsiError` subclass idiom exactly.

**Core pattern** (`errors.py:74-96`):
```python
class ExtractionConfigError(WsiError):
    code = "extraction_config_error"
    status_code = 422

...

class PatchManifestNotFoundError(WsiError):
    code = "patch_manifest_not_found"
    status_code = 404
```
New error for D-12:
```python
class PatchCountLimitExceededError(WsiError):
    code = "patch_count_limit_exceeded"
    status_code = 422
```
Registered automatically via the existing generic handler (`errors.py:144-157`) — no separate
handler registration needed; `WsiError` subclasses are caught by `wsi_error_handler` already
wired in `register_exception_handlers`.

**Error handling pattern to copy for `patch_service.py` catch order** (per D-12, catch
`PatchCountLimitError` — the wsi_ai `ValueError` subclass — *before* the generic `ValueError` /
`ExtractionConfigError` mapping at `patch_service.py:97-109`, mirroring the existing
try/except-by-subclass-order idiom already used there).

---

### `experiments/spikes/spikelib.py` (utility; new module, no direct analog)

**Analog A — atomic write:** `src/ai/wsi_ai/imaging/patch_manifest.py:149-157` (`atomic_publish_dir`):
```python
def atomic_publish_dir(tmp_dir: Path, final_dir: Path) -> None:
    """Move a fully written ``tmp_dir`` into ``final_dir`` (replacing it)."""
    if final_dir.exists():
        old = final_dir.parent / f".{final_dir.name}.old-{uuid.uuid4().hex[:8]}"
        os.replace(final_dir, old)
        os.replace(tmp_dir, final_dir)
        shutil.rmtree(old, ignore_errors=True)
    else:
        os.replace(tmp_dir, final_dir)
```
`spikelib.write_result(path, env)` (D-18) should follow the same tmp-then-`os.replace` shape for a
single JSON file (write to `path.with_suffix(".tmp-<uuid>")` or a `NamedTemporaryFile` in the same
dir, `json.dumps(indent=2, sort_keys=True)`, then `os.replace`).

**Analog B — repo-root-from-`Path(__file__)` (never CWD):** `src/backend/tests/test_phase2_real_svs.py:15`:
```python
_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"
```
and `experiments/prepare_features.py` has no explicit repo-root resolution today (it takes
`--data-dir`/`--processed-dir` as required CLI args) — this is exactly RESEARCH's Pitfall #3/#4
finding: `experiments/` has no existing sys.path/root convention, so `spikelib.repo_root()` is
new territory; anchor it the same way as the backend test does:
```python
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]  # experiments/spikes/spikelib.py -> repo root
```

**Analog C — CLI script shape, JSON report, host/software info:**
`experiments/benchmarks/benchmark_feature_extraction.py:91-118` (imports, `argparse`, building a
report dict with `host`, `software`, `measured_at` before running measurements):
```python
report: dict = {
    "slide": args.slide.name,
    ...
    "host": {"platform": platform.platform(), "cpu_count": __import__("os").cpu_count(),
             "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None},
    "software": software_versions(),
    "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
```
`spikelib.host_snapshot()` / `make_envelope()` should produce the same shape of dict (platform,
cpu/gpu info, software versions, measured_at) but torch-free (D-17: `spikelib` must not import
torch) and privacy-scrubbed (no hostname/user, per D-18/D-04) — i.e. copy the *structure*, not the
torch-dependent internals (`software_versions()` lives in `wsi_ai/features/extractor.py:250` and is
torch-heavy; spikelib needs its own `importlib.metadata`-based equivalent).

**Analog D — identity by hashing a config, only serialized when non-default:**
`patch_manifest.py:63-71,160-173` (`compute_extraction_id`, `_config_to_dict`) — this is the
established codebase idiom D-08 extends; `spikelib.sanitize()` doesn't need this pattern directly,
but `build_estimates_ledger.py`'s `evidence` pointers follow the same "record only what's
non-default / resolvable" spirit.

---

### `experiments/spikes/spike_*.py` (CLI scripts, SPK-01..05)

**Analog:** `experiments/prepare_features.py:86-104` (argparse + `main(argv: list[str] | None = None) -> int` + `if __name__ == "__main__": sys.exit(main())` at the end):
```python
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task-config", required=True, type=Path)
    ...
    args = ap.parse_args(argv)
    ...
    return 0 if summary["failed"] == 0 else 1
```
and `experiments/prepare_features.py:183-184`:
```python
if __name__ == "__main__":
    sys.exit(main())
```
This is also exactly RESEARCH Pitfall #3's recommendation: **keep all CLI parsing inside
`if __name__ == "__main__":`** so a bare `pytest experiments` collecting `spikes/*.py` never
executes `argparse` at import time. Every `spike_*.py` and `build_estimates_ledger.py` must follow
this `main(argv=None)` + guarded entry point shape, with subcommands (`fetch`/`run`,
`select`/`download`/`report`) via `argparse` subparsers as in `weights.py:53-55`:
```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
```

**Download-with-verification analog** (SPK-03 `fetch`, D-31): `src/ai/wsi_ai/features/weights.py:25-50`:
```python
target = encoder_weights_path(spec, dest)
target.parent.mkdir(parents=True, exist_ok=True)
if target.is_file() and encoder_availability(spec, dest)["available"]:
    print(f"Already installed and verified: {target}")
    return target
print(f"Downloading {spec.weights_url}\n  -> {target}\n  license: {spec.license}")
torch.hub.download_url_to_file(
    spec.weights_url, str(target), hash_prefix=spec.weights_sha256_prefix, progress=True
)
info = encoder_availability(spec, dest)
if not info["available"]:
    target.unlink(missing_ok=True)
    raise SystemExit(f"Verification failed: {info['reason']}")
```
`spike_timm_encoders.py fetch` copies this exact shape (download to temp/target, verify, delete on
mismatch, print sha), with the D-31 urllib streamed fallback added when `torch.hub` redirect
handling fails (UNVERIFIED per RESEARCH — code the fallback path regardless).

---

### `experiments/tests/conftest.py` (new; no existing analog — first of its kind)

**Analog for fixture shape only:** `src/backend/tests/conftest.py:1-20,52-75` (module docstring
explaining *why*, then plain fixtures):
```python
@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "raw"
    d.mkdir()
    return d
```
For `experiments/tests/conftest.py`, the analogous need is `sys.path` setup for `experiments/spikes`
(D-17) — since RESEARCH Pitfall #3/#4 confirms no existing convention, use the same
`Path(__file__).resolve()`-based approach as `test_phase2_real_svs.py:15`:
```python
import sys
from pathlib import Path

_SPIKES_DIR = Path(__file__).resolve().parents[1] / "spikes"
if str(_SPIKES_DIR) not in sys.path:
    sys.path.insert(0, str(_SPIKES_DIR))
```

---

### `src/backend/tests/test_repo_hygiene.py` (new)

**Analog for fixture/parametrize style:** `src/backend/tests/conftest.py` fixtures +
`test_phase2_real_svs.py`'s skip-with-reason idiom:
```python
_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"
_REAL_SVS = sorted(_DATA_DIR.glob("*.svs")) if _DATA_DIR.is_dir() else []

@pytest.fixture(scope="module")
def real_svs_path() -> Path:
    if not _REAL_SVS:
        pytest.skip("No genuine .svs file in data/raw/")
    return _REAL_SVS[0]
```
Apply the same "resolve repo root from `Path(__file__).resolve().parents[3]`, skip with a reason if
git/worktree missing" shape (D-03), using `subprocess.run(["git", "-C", str(repo), "check-ignore",
"--no-index", "-q", path], ...)` with exit-code assertions, `@pytest.mark.parametrize` over the
D-03 ignored/not-ignored path lists (no fixture files needed — RESEARCH confirms
`--no-index` works on nonexistent paths).

---

### `src/backend/tests/test_analysis_api.py::test_api_process_does_not_import_torch` (D-41 extension)

**Analog:** itself, `test_analysis_api.py:178-196` — a subprocess-isolated import guard:
```python
def test_api_process_does_not_import_torch(tmp_path, data_dir, wsi_path):
    script = textwrap.dedent(f"""
        import sys
        ...
        assert "torch" not in sys.modules, "torch was imported by the API process"
        print("OK")
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parents[1], timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]
```
D-41 adds `assert "timm" not in sys.modules` / `"qdrant_client"` / `"weasyprint"` lines inside the
same `textwrap.dedent` child-process script — do not add a second subprocess test, extend this one.

---

### `src/backend/tests/test_phase2_real_svs.py` (D-16 — new tmp-`processed_dir` real test)

**Analog:** the existing `real_client` fixture (`test_phase2_real_svs.py:26-45`) writes into the
**real** `data/processed` (`processed_dir=real_svs_path.parent.parent / "processed"`) — this is the
fixture the new `test_cmu1_extraction_id_and_fingerprint_unchanged` test must **not** reuse.
Instead build a second, function-scoped `TestClient` inline with
`processed_dir=tmp_path_factory.mktemp(...)`, following the same `Settings(...)` + `create_app`
construction shape but substituting a tmp dir, exactly as D-02 Task 8 / the exit checklist require.

---

## Shared Patterns

### Domain error → HTTP mapping
**Source:** `src/backend/app/errors.py:23-32,74-76,144-157`
**Apply to:** `patch_service.py` (`PatchCountLimitError` → `PatchCountLimitExceededError`),
`routes/patches.py`. Pattern: subclass `WsiError`, set `code`/`status_code` class attributes; no
per-exception handler registration needed (the generic `wsi_error_handler` covers all subclasses).

### Atomic file publish (tmp dir/file + `os.replace`)
**Source:** `src/ai/wsi_ai/imaging/patch_manifest.py:149-157` (`atomic_publish_dir`)
**Apply to:** `spikelib.write_result()` (single-file JSON variant), any spike that persists local
artifacts under `data/spikes/*` (selection JSON, download sidecars, GDC `.part` → final rename).

### CLI script shape (`main(argv=None)` + guarded entry point)
**Source:** `experiments/prepare_features.py:86-104,183-185`; `src/ai/wsi_ai/features/weights.py:53-55` (subparsers)
**Apply to:** every `experiments/spikes/spike_*.py` and `build_estimates_ledger.py`. Keeps
`argparse` out of module import time (RESEARCH Pitfall #3), enabling safe `pytest experiments/tests`
collection even if `spikes/` were ever accidentally walked.

### Repo-root / path resolution from `Path(__file__)`, never CWD
**Source:** `src/backend/tests/test_phase2_real_svs.py:15`; `experiments/tests/test_experiment_scripts.py` (per CONTEXT `<code_context>`)
**Apply to:** `spikelib.repo_root()`/`raw_dir()`/`processed_dir()`/`benchmarks_dir()`, and
`experiments/tests/conftest.py`'s `sys.path` insertion for `experiments/spikes`.

### Skip-with-reason for real-data-dependent tests
**Source:** `src/backend/tests/test_phase2_real_svs.py:19-23` (`pytest.skip("No genuine .svs file in data/raw/")`)
**Apply to:** `experiments/tests/test_prepare_manifest_tolerance.py`'s real-slide cases;
`test_estimates_ledger.py::test_ledger_entries_resolve_or_are_deferred` (skip with a reason "before
task 6", per CONTEXT).

### Report/JSON-with-host-and-software-metadata header
**Source:** `experiments/benchmarks/benchmark_feature_extraction.py:107-118`
**Apply to:** `spikelib.make_envelope()` (spike-result/1.0 envelope's `host`/`software`/
`measured_at` fields structurally mirror this, minus torch and minus any leak-prone identifiers
per D-04/D-18).

### Download + checksum verify + fail-loud-and-cleanup
**Source:** `src/ai/wsi_ai/features/weights.py:25-50`
**Apply to:** `spike_timm_encoders.py fetch` (D-31); `spike_gdc_download.py download` follows the
same verify-then-`os.replace` spirit but with MD5 + Range-resume (D-35, no direct in-repo analog —
build from `urllib.request`/`httpx` primitives per RESEARCH's GDC findings).

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `experiments/spikes/ollamalib.py` | utility (HTTP client) | request-response | No existing Ollama/LLM HTTP client in this codebase (OllamaProvider is Phase 13); build directly from Ollama's documented `/api/chat`, `/api/ps`, `/api/generate` JSON shapes (D-22..D-25), using `httpx` (already installed) for streaming requests |
| `experiments/spikes/fixtures/*.json` | synthetic fixture data | — | Not a code pattern; D-21 requires student-authored synthetic content, `"synthetic": true` |
| `experiments/tests/conftest.py` | test fixture/config | — | First `conftest.py` under `experiments/tests/`; RESEARCH Pitfall #3 confirms no prior convention exists — pattern above is a reasonable synthesis from `test_phase2_real_svs.py`'s `Path(__file__)` idiom, not a direct copy |
| `docs/phase4-report.md` | docs (Vietnamese) | — | No file path was located for prior "phase2/3 report" docs during this mapping session; CONTEXT/RESEARCH state the practice exists ("matching the phase2/3 report practice") but do not cite a path. **Planner action:** locate the actual phase2/3 report doc (likely under `docs/` or `.planning/`) before drafting 04-04 Task 6, or fall back to the ADR `Decision/Rationale/Trade-off/Revisit if` format used in `docs/DECISIONS.md` for structure |

## Metadata

**Analog search scope:** `src/backend/app/{errors.py, api/routes, schemas}`, `src/backend/tests/`,
`src/ai/wsi_ai/imaging/`, `src/ai/wsi_ai/features/weights.py`, `experiments/` (`prepare_features.py`,
`benchmarks/benchmark_feature_extraction.py`).
**Files scanned:** 8 read in full/targeted sections this session, plus ~40 already
line-anchored in 04-CONTEXT.md `<code_context>` / 04-RESEARCH.md's Code-Anchor Drift Check table
(reused here rather than re-read, per the no-re-read rule).
**Pattern extraction date:** 2026-09-29
