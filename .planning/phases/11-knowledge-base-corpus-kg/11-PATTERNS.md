# Phase 11: Knowledge base, corpus & KG - Pattern Map

**Mapped:** 2026-10-15
**Files analyzed:** about 84 new/modified files, shown as 60 rows (grouped rows share an analog)
**Analogs found:** 52 / 60 rows (28 exact, 19 role-match, 5 partial). 7 rows have no analog and `index_refs.py` needs none. "No Analog Found" also lists the `kg.py` and `text/normalize.py` algorithms: their module conventions have analogs, but the algorithms do not.

Every analog path below was checked with `git ls-files -- <path>` (all tracked; none is a gitignored mirror). Line numbers were read on 2026-10-15 from branch `planning/phase11-clinicgraphrag`. Where RESEARCH.md's "Codebase Reality Check" corrects 11-CONTEXT.md line numbers, the numbers here agree with RESEARCH.

**Three things the planner must not copy:**
1. `wsi_ai.imaging.patch_manifest.atomic_publish_dir` (`patch_manifest.py:161-169`) **replaces** an existing final dir. Indexes need a no-overwrite publish (RESEARCH Pattern 5).
2. `experiments/spikes/ollamalib.py` is "Not product code (D-17): nothing under `src/` imports this module" (`ollamalib.py:3`). `embedders.py` **copies** its shapes and never imports it.
3. Phase 6's CLI error contract (one `{"error","message"}` object on **stderr**, `datasets/errors.py:122-139`) differs from D-06 (one `{ok, command, error{code,reason,message}|null, paths{…}}` object on **stdout**, exit codes 0/2/3/4/5). Copy the *structure* (`cli_guard`, `_Parser`, `_COMMANDS`), not the payload or the exit table. `gpu_busy` is exit **5** in Phase 5 (`gpu_session.py:14-16, 49`) but exit **4** in D-06; this is RESEARCH Open Question 3 and must be settled before 11-04.

---

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| **11-01** | | | | |
| `src/ai/wsi_ai/runtime/paths.py` (MODIFY: `environ` kw on `_env_dir`, 3 helpers, probe keys, `_DIR_ENV_VARS`) | config/utility | transform | itself, `paths.py:73-88, 112-164, 318-346` | exact (self-extension) |
| `src/ai/wsi_ai/text/__init__.py` | config (package marker) | — | `src/ai/wsi_ai/runtime/__init__.py` | exact |
| `src/ai/wsi_ai/text/normalize.py` | utility (stdlib only) | transform | `src/ai/wsi_ai/privacy.py` (stdlib-only, compiled module-level regexes, "Phase 13 hashes this file") | role-match |
| `src/ai/wsi_ai/knowledge/__init__.py` | config (docstring + version constants) | — | `src/ai/wsi_ai/__init__.py:1-21` | exact |
| `src/ai/wsi_ai/knowledge/errors.py` | model (exception hierarchy + exit table) | — | `src/ai/wsi_ai/datasets/errors.py` + `evaluation/test_lock.py:46-55` (class-level `error_code`) | exact |
| `src/ai/wsi_ai/knowledge/settings.py` | config | request-response (env → frozen dataclass) | `runtime/paths.py:73-88` + `runtime/gpu_lease.py:253-266` (loopback check) | role-match |
| `src/ai/wsi_ai/knowledge/canonical.py` | utility | transform | `src/ai/wsi_ai/datasets/cohort_io.py:87-128` | exact |
| `src/ai/wsi_ai/knowledge/ids.py` | utility | transform (hash ids) | `features/feature_store.py:54, 66-84` | exact |
| `src/ai/wsi_ai/knowledge/_yaml.py` (strict loader; discretion) | utility | file-I/O | `evaluation/protocol.py:170-184` (load → validate) + RESEARCH Code Example 1 | partial |
| `src/ai/wsi_ai/knowledge/registry.py` | model + service (validator) | file-I/O + transform | `evaluation/protocol.py:44-49, 74, 170-184` (problems list) ; `backend/app/schemas/analysis.py` (pydantic style) | role-match |
| `src/ai/wsi_ai/knowledge/guards.py` | service (tree scanner) | batch / file-I/O | `src/ai/wsi_ai/privacy.py:186-226` (findings carry pointer + kind, never the text) | role-match |
| `src/ai/wsi_ai/knowledge/glossary.py` | model | file-I/O | `tasks/task_config.py:244-256` + `evaluation/protocol.py:170-184` | role-match |
| `src/ai/wsi_ai/knowledge/sources.py` (CLI; `validate`, `list` in 11-01; `fetch`, `pin`, `check`, `diff`, `verify` in 11-02) | controller (CLI) | request-response | `experiments/datasets/tcga_nsclc/download.py:292-365` + `evaluation/test_lock.py:254-294` | exact |
| `src/ai/pyproject.toml` (MODIFY) | config | — | itself `:11-21, 23-33, 35-41` | exact |
| `src/ai/wsi_ai/__init__.py` (MODIFY docstring `:3-14`) | config | — | itself | exact |
| `src/ai/tests/conftest.py` (MODIFY `_isolate_wsi_env` + R-40 session guard) | test fixture | — | itself `:188-205` | exact |
| `src/ai/tests/test_runtime_paths.py` (MODIFY `ENV_HELPERS`) | test | — | itself `:20-30, 70-93` | exact |
| `src/backend/tests/test_paths_parity.py` (MODIFY: `knowledge_settings` row) | test | — | itself `:33-34, 50-69, 84-92, 152-156` | exact |
| `knowledge/**` (README, sources.yaml, sources.lock.yaml, CHANGELOG, reviews, glossary, firstparty) | curated data | — | none (no `knowledge/` path is tracked yet) | **no analog** |
| `src/ai/tests/fixtures/knowledge/registries/*.yaml` | test fixture | — | none (YAML fixtures only via `experiments/configs/*.yaml`) | **no analog** |
| `src/ai/tests/test_text_normalize.py` | test | — | `src/ai/tests/test_privacy.py` (pure-function parametrised) + `test_datasets_torch_free.py:80-90` (stdlib-only) | role-match |
| `src/ai/tests/test_knowledge_settings_paths.py` | test | — | `src/ai/tests/test_runtime_paths.py:33-93` | exact |
| `src/ai/tests/test_knowledge_ids.py` | test | — | `src/ai/tests/test_contract_regression_pins.py` (pinned literals) | exact |
| `src/ai/tests/test_knowledge_{registry,guards,glossary}.py` | test | — | `src/ai/tests/test_eval_protocol_template.py` (validate → problems list) | role-match |
| `src/ai/tests/test_knowledge_repo_content.py` | test | — | `src/ai/tests/test_eval_protocol_template.py` (reads the real repo file) | role-match |
| `src/ai/tests/test_knowledge_import_guard.py` | test | — | `src/ai/tests/test_datasets_torch_free.py` | exact |
| **11-02** | | | | |
| `src/ai/wsi_ai/knowledge/fetch.py` | service (HTTP client + stager + pin) | request-response + file-I/O | `src/ai/wsi_ai/datasets/gdc.py:302-362` (client) + `datasets/download.py:495-505` (publish) | exact |
| `src/ai/wsi_ai/knowledge/cli.py` (umbrella; `normalize`, later `kg`, `index`) | controller (CLI) | request-response | `experiments/datasets/tcga_nsclc/download.py:292-365` | exact |
| `src/ai/wsi_ai/knowledge/normalizers/model.py` (`NormalizedDoc`) | model | file-I/O | `features/feature_store.py:115-166` (entry + `summary()`) + `cohort_io.py:87-128` | role-match |
| `src/ai/wsi_ai/knowledge/normalizers/sections.py` | service (rule matcher) | transform | none | **no analog** |
| `src/ai/wsi_ai/knowledge/normalizers/{html,jats,pdf,docx,markdown,glossary_json}.py` | service (parser) | transform | none (no HTML/XML/PDF parsing in repo); lazy-import style from `feature_store.py:133-137, 177` | **no analog** (use RESEARCH Pattern 4) |
| `src/ai/wsi_ai/knowledge/normalizers/{__init__,run}.py` | service (orchestrator) | batch | `src/ai/wsi_ai/datasets/download.py` (engine called by a thin CLI) | role-match |
| `src/ai/wsi_ai/knowledge/dosage.py`, `quarantine.py` | utility (regex rules + version constant) | transform | `src/ai/wsi_ai/privacy.py:46-77` (compiled patterns, additive-change rule) | role-match |
| `src/ai/wsi_ai/knowledge/testing/{__init__,synthetic}.py` + `testing/corpus/**` | test support (package data) | batch | `src/ai/tests/gdc_fixtures.py`, `src/ai/tests/fake_gdc_server.py` (synthetic doubles) | partial |
| `src/ai/tests/test_knowledge_fetch.py` | test | — | `src/ai/tests/test_datasets_gdc.py:171-188` (`_mock_client`) | exact |
| `src/ai/tests/test_knowledge_pin_verify.py` | test | — | `src/ai/tests/test_datasets_download.py` (MockTransport + file-state asserts) | role-match |
| `src/ai/tests/test_knowledge_{sections,normalizers,dosage_quarantine}.py` | test | — | `src/ai/tests/test_privacy.py` (pattern positive/negative parametrisation) | role-match |
| `src/ai/tests/test_knowledge_sources_cli.py` | test | — | `src/ai/tests/test_runtime_paths.py:41-57` (subprocess CLI from foreign CWD) + `experiments/tests/test_tcga_nsclc_qc_cli.py` | exact |
| **11-03** | | | | |
| `src/ai/wsi_ai/knowledge/payload.py` (`ChunkPayload`) | model | — | `backend/app/schemas/analysis.py:1-15` (pydantic + id regex constants) | role-match |
| `src/ai/wsi_ai/knowledge/chunking.py` | service | transform | none | **no analog** |
| `src/ai/wsi_ai/knowledge/quotes.py` | utility | transform | none | **no analog** |
| `src/ai/wsi_ai/knowledge/kg.py` | model + service (validate/compile) | transform | `evaluation/protocol.py:44-49, 74, 170-184` (problems list) + `cohort_io.py:122-128` (canonical bytes) | partial |
| `knowledge/kg/nsclc_luad_lusc.kg.yaml`, `testing/corpus/knowledge/kg/synthetic_kb.kg.yaml`, `tests/fixtures/knowledge/alias_collisions/*.kg.yaml` | curated data / fixtures | — | none | **no analog** |
| `src/ai/tests/test_knowledge_{payload,chunking,quotes,kg,kg_repo}.py` | test | — | `test_contract_regression_pins.py` (golden ids), `test_datasets_tcga_nsclc.py:272, 645` (byte identity across processes) | role-match |
| **11-04** | | | | |
| `src/ai/wsi_ai/knowledge/embedders.py` | service (Ollama client) + registry | request-response | `experiments/spikes/ollamalib.py:61-68, 125-162, 240-274` + `spike_embedder_runtime.py:56-72` (copy, don't import); `features/encoder_specs.py:60-121` (spec registry) | exact |
| `src/ai/wsi_ai/knowledge/identity.py` | model (hash identity) | transform | `features/feature_store.py:66-105` | exact |
| `src/ai/wsi_ai/knowledge/index_files.py` (readers) | service (reader) | file-I/O | `features/feature_store.py:115-166, 237-253` | exact |
| `src/ai/wsi_ai/knowledge/_index_checks.py` (private) | service (validator) | file-I/O | `features/feature_store.py:169-212` (ordered checks) | exact |
| `src/ai/wsi_ai/knowledge/index_store.py` (`open_verified_index`, `verify_index`, `activate_index`, `prune_indexes`) | service | file-I/O | `features/feature_store.py:169-234` + `cohort_io.py:87-118` (`active.json`) | exact |
| `src/ai/wsi_ai/knowledge/index_build.py` | service (builder) | batch + file-I/O | `features/feature_store.py:274-427` (`FeatureCacheWriter`) + `runtime/gpu_session.py:101-155` | exact (minus publish) |
| `src/ai/wsi_ai/knowledge/audits.py` | service | batch | `experiments/spikes/spike_embedder_runtime.py:192-198, 253-258` (cosine/norm stats) | partial |
| `src/ai/wsi_ai/knowledge/report.py` | service (report writer) | transform | `evaluation/run_manifest.py:35, 208-220` (honesty labels, atomic write) | role-match |
| `src/ai/wsi_ai/knowledge/index_refs.py` | utility (stub) | — | none needed (returns `set()`) | n/a |
| `src/ai/wsi_ai/knowledge/testing/index_corruptions.py` | test support | transform | none (closest: table-driven `EXPECTED` in `test_paths_parity.py:50-69`) | partial |
| `src/ai/tests/test_knowledge_embedders.py` | test | — | `test_datasets_gdc.py:171-188` (MockTransport) | exact |
| `src/ai/tests/test_knowledge_index_build.py` (kill + crash-injection) | test | — | `src/ai/tests/test_gpu_lease.py:413-447` (SIGKILL subprocess) + `test_feature_cache_and_extraction.py` | exact |
| `src/ai/tests/test_knowledge_{index_open,index_activate_prune,audits_report,index_cli,identity}.py` | test | — | `test_feature_cache_and_extraction.py`, `test_paths_parity.py:50-69, 187-197` (total table + parametrise) | role-match |
| `src/ai/tests/test_knowledge_version_pins.py` + `fixtures/knowledge/version_pins.json` | test | — | `src/ai/tests/test_contract_regression_pins.py:1-15` | exact |
| `src/ai/tests/test_knowledge_live_ollama.py` (`-m ollama`) | test | — | `src/ai/tests/conftest.py:141-156` (`skipif` markers) | role-match |
| `docs/corpus/corpus_report_<v>.md`, `docs/phase11-report.md`, ADRs, ARCHITECTURE/DEV_GUIDE/TODO/AGENTS updates | docs | — | existing `docs/DECISIONS.md` ADR format; `docs/ARCHITECTURE.md` "AI package" (`:56`), "On-disk artifacts" (`:156`) per RESEARCH | role-match |

---

## Pattern Assignments

### `src/ai/wsi_ai/runtime/paths.py` (MODIFY; config, transform)

**Analog:** itself. The module header already announces this change (`paths.py:16-18`): "Later phases extend it in place (for example Phase 11 appends knowledge directories) under the same absolute-only policy and without changing any helper below."

**The resolver to extend** (`paths.py:73-88`). The only change is an optional `environ` keyword (RESEARCH Pattern 2):
```python
def _env_dir(var: str, default: Callable[[], Path]) -> Path:
    """The single resolver: unset/empty -> default, else expanduser() and absolute."""
    value = os.environ.get(var)
    if value is None or value == "":
        return default()
    try:
        path = Path(value).expanduser()
    except RuntimeError:
        raise PathConfigError(
            f"{var} could not be expanded; set it to an absolute path or unset it."
        ) from None
    if not path.is_absolute():
        raise PathConfigError(
            f"{var} must be an absolute path; unset it to use the repository default."
        )
    return path
```

**Helper style to copy for the three new helpers** (`paths.py:107-119`): one line each, the docstring names the variable and the default.
```python
def data_root() -> Path:
    """``<repo>/data``. Not overridable: backend ``WSI_DATA_DIR`` means the raw-slide dir."""
    return repo_root() / "data"


def raw_data_dir() -> Path:
    """Raw slides: ``$WSI_DATA_DIR`` or ``<repo>/data/raw``."""
    return _env_dir("WSI_DATA_DIR", lambda: data_root() / "raw")
```

**Optional additive change:** `_DIR_ENV_VARS` (`paths.py:46-55`, alphabetical tuple) feeds `relative_to_repo()` (`:226-252`). Adding `WSI_INDEXES_DIR`, `WSI_KNOWLEDGE_DATA_DIR` and `WSI_KNOWLEDGE_DIR` lets out-of-repo knowledge paths render as `$WSI_…/rel`. Note that `relative_to_repo` calls `_env_is_set(var)` → `os.environ` (`:91-92`), so it ignores the `environ` mapping.

**Probe output** (`paths.py:325-346`): append three keyword arguments to the `resolved_paths_summary(...)` call. The function prints sorted JSON and maps `PathConfigError` to exit 2 with only the message on stderr:
```python
    except PathConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0
```

**Error class consumers re-use** (`paths.py:60-61`): `class PathConfigError(ValueError)`. It is **not** a `KnowledgeError`; both knowledge CLIs map it to `{code: "config_invalid", reason: "path_relative"}`, exit 2 (D-06).

---

### `src/ai/wsi_ai/text/normalize.py` (utility, transform; stdlib only)

**Analog:** `src/ai/wsi_ai/privacy.py` (stdlib-only, module-level compiled regexes, hashed by a later phase).

**Module docstring convention** (`privacy.py:1-4`): the docstring states the import budget and the hash-pinning consequence. Copy that wording for `TEXTNORM_VERSION`:
```python
"""Public-payload leak scanner (DATA-06, R-28, D-56).

stdlib only; imported by the API process through ``slide_identity``; pattern
changes must be additive -- Phase 13 hashes this file.
```

**Regex constant style** (`privacy.py:58-61`): module-level `re.compile`, with a `#:` comment explaining each.
```python
INTERNAL_ID = re.compile(r"(?<![A-Za-z0-9])(?:slide|inf|job|ext|feat)_[0-9a-f]{16}(?![A-Za-z0-9])")
...
#: Helper: a URL or a DOI.  Allowed only inside ``url_fields``.
URL_OR_DOI = re.compile(r"https?://\S+|doi:\s*10\.\d{4,9}/\S+", re.IGNORECASE)
```
`privacy.py:17-19` records why `\b` is avoided ("`\b` does not fire after `_`"). This is the same concern as RESEARCH Pitfall 9 (Unicode `\b`) for the `alias_key` token rules and the dosage patterns.

**Algorithm:** no in-repo analog. Use D-07 and RESEARCH Code Example 2 (the scratch prototype that reproduces every contract pair).

---

### `src/ai/wsi_ai/knowledge/__init__.py` (docstring + version constants only)

**Analog:** `src/ai/wsi_ai/__init__.py:1-21`. It has a docstring listing subpackages, a single `__version__`, and **no imports**:
```python
"""Reusable WSI image-processing and AI package.

Independent of FastAPI, React, or any HTTP layer. Subpackages:

* ``imaging``    Phase 2 tissue detection, coordinates, patch grids, manifests
...
* ``datasets``   Phase 6 TCGA-NSCLC cohort tooling, torch-free
* ``privacy``    public-payload leak scanner, stdlib only
...
"""

__version__ = "0.2.0"
```
**MODIFY `src/ai/wsi_ai/__init__.py:3-14`:** add `text` and `knowledge` lines in the same two-column format. Keep the "does not import PyTorch" sentence (`:16-18`).

---

### `src/ai/wsi_ai/knowledge/errors.py` (exception hierarchy + exit table)

**Analog A:** `src/ai/wsi_ai/datasets/errors.py` (the module shape: docstring with the exit table, a code→exit map, the base class, `exit_code_for`, `cli_guard`).

Docstring with the exit table (`errors.py:1-13`):
```python
"""Shared error codes and CLI exit-code table for the Phase 6 dataset tooling (D-53, D-54, R-41).

Stdlib plus :class:`wsi_ai.runtime.paths.PathConfigError` only, so every module and CLI in
``wsi_ai.datasets`` can import it without pulling in networking or numeric dependencies.

Exit codes follow the shared table ... ``0`` ok, ``1`` partial or transient failure, ``2`` usage/config/preflight, ``3`` integrity.
``4``-``8`` keep their shared meanings elsewhere ...
```

Exit-code mapping and guard (`errors.py:113-139`):
```python
def exit_code_for(exc: BaseException) -> int:
    """The CLI exit code for *exc*: its D-54 number, or 2 for a :class:`PathConfigError`."""
    if isinstance(exc, DatasetError):
        return EXIT_CODES[exc.code]
    if isinstance(exc, PathConfigError):
        return 2
    raise TypeError(f"no exit code defined for {type(exc).__name__}")
...
def cli_guard(body: Callable[[], int]) -> int:
    try:
        return body()
    except (DatasetError, PathConfigError) as exc:
        print(json.dumps(error_payload(exc)), file=sys.stderr)
        return exit_code_for(exc)
```
**Adapt for D-06:** the exit code is keyed by `(error_code, reason)`, because `IndexBuildError("lock_busy")` is 4 while `IndexBuildError("index_exists_invalid")` is 2. The payload goes to **stdout** inside `{ok:false, command, error{code, reason, message}, paths}`, and the catch-all (`5`, internal) is added. Phase 6's `DatasetError.__init__` validates the code against a frozen set (`errors.py:73-79`). Do the same for the D-06 reason codes.

**Analog B (class-level `error_code`):** `src/ai/wsi_ai/evaluation/test_lock.py:46-55`. This is the pattern D-06 requires, with a class attribute plus an instance reason:
```python
class TestAccessRefused(RuntimeError):
    """A held-out access was refused; the refusal is already logged in the lock file."""

    __test__ = False
    error_code = "test_access_refused"

    def __init__(self, message: str, *, reason_code: str, access_count: int) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.access_count = access_count
```
D-06 names the attribute `.reason` (not `.reason_code`) and adds `.detail`. Base `KnowledgeError(RuntimeError)`, `error_code = "knowledge_error"`.

**Single-definition rule (R-46):** `test_exception_classes_defined_once` is an AST scan. No AST test exists in the repo yet (`grep "import ast" src/ai/tests src/backend/tests` is empty), so write it from scratch with `ast.parse` over `src/ai/wsi_ai/**/*.py` and `src/backend/app/**/*.py`.

---

### `src/ai/wsi_ai/knowledge/settings.py` (config; env → frozen dataclass)

**Analog A (dirs):** the paths helpers above. `KnowledgeSettings.from_env(environ)` calls `paths.knowledge_dir(environ)` and the two other helpers, and never re-implements the absolute-only rule.

**Analog B (loopback host):** `src/ai/wsi_ai/runtime/gpu_lease.py:253-266`:
```python
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
...
def resolve_ollama_host(host: str | None = None) -> str:
    """Argument, then ``$WSI_OLLAMA_HOST``, then the default; http(s) loopback only."""
    chosen = host or os.environ.get("WSI_OLLAMA_HOST") or DEFAULT_OLLAMA_HOST
    parsed = urllib.parse.urlparse(chosen)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in _LOOPBACK_HOSTS:
        raise GpuLeaseConfigError(
            "Ollama host must be an http(s) loopback URL (127.0.0.1, localhost or ::1)."
        )
    return chosen.rstrip("/")
```
Call `resolve_ollama_host(environ.get("WSI_OLLAMA_HOST"))`, which reuses the rule. Map `GpuLeaseConfigError` to `ConfigError` so the error stays one `KnowledgeError`. Then pass `settings.ollama_host` explicitly to `gpu_session` (RESEARCH Pattern 6: the resolver otherwise reads `os.environ`, not the mapping).

**Frozen dataclass convention:** every `wsi_ai` config object is `@dataclass(frozen=True)`, for example `tasks/task_config.py:55-59` and `runtime/device.py:32`. Backend `Settings` (`src/backend/app/core/config.py:22-27`) uses `extra="ignore"`. D-05 deliberately differs: an unknown `WSI_KB_*` key raises `ConfigError`.

---

### `src/ai/wsi_ai/knowledge/canonical.py` (utility; canonical bytes + sha256)

**Analog:** `src/ai/wsi_ai/datasets/cohort_io.py:87-128`. It is the exact byte definition D-27/D-36 needs. Copy it rather than importing it, because `cohort_io` imports `wsi_ai.datasets.selection` and `tcga_nsclc` (`cohort_io.py:33-35`), which are outside the API-safe set of D-01.

Canonical JSON (`cohort_io.py:122-128`):
```python
def canonical_json_bytes(obj: Any) -> bytes:
    """``json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))`` + ``"\\n"`` in UTF-8.

    NaN and infinity are refused (``ValueError``): they have no canonical JSON form.
    """
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("utf-8")
```
Decide explicitly whether `canonical_json_bytes` carries the trailing `"\n"` (Phase 6's does). Hashing inputs (`sha256_hex(canonical_json_bytes(x))`) and `chunks.jsonl` lines must use one definition.

Atomic file write with fsync and a best-effort directory fsync (`cohort_io.py:87-118`). Reuse it for `sources.lock.yaml`, `doc.json`, `exclusions.json` and `active.json`:
```python
def atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
```
**Watch out:** `sources verify` must stay read-only (R-51). It never reaches a function that calls `mkdir(parents=True)`.

---

### `src/ai/wsi_ai/knowledge/ids.py` (utility; content-addressed ids)

**Analog:** `src/ai/wsi_ai/features/feature_store.py`.

Pattern constants (`feature_store.py:54-55`):
```python
FEATURE_ID_PATTERN = re.compile(r"^feat_[0-9a-f]{16}$")
STATUS_COMPLETED = "completed"
```
→ `CHUNK_ID_PATTERN`, `DOC_ID_PATTERN`, `VECTORS_ID_PATTERN`, `KG_VERSION_PATTERN`, `INDEX_ID_PATTERN = re.compile(r"^idx_[0-9a-f]{16}$")`.

Prefix plus truncated sha256 (`feature_store.py:82-84`):
```python
    def feature_id(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
        return "feat_" + hashlib.sha256(blob).hexdigest()[:16]
```
D-03 item 6 differs here: the chunk-id input joins `section_path` with `\x1f`/`\x1e` separators, never `"/".join`.

---

### `src/ai/wsi_ai/knowledge/registry.py` (+ `_yaml.py`, `glossary.py`) (model + validator, file-I/O)

**Analog A (load → validate → issues list → raise):** `src/ai/wsi_ai/evaluation/protocol.py`.

Error carrying a problems list (`protocol.py:44-49`). This is the shape of `RegistryError(issues)` and `KgValidationError(issues)`:
```python
class ProtocolError(ValueError):
    """The protocol file is missing, unreadable or violates the D-36 rules."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid evaluation protocol: " + "; ".join(self.problems))
```

Loader that never echoes paths (`protocol.py:170-184`):
```python
def load_protocol(path: Path | str | None = None, *, require_frozen: bool = True) -> dict:
    """Load and validate the protocol. Fails closed on a non-frozen file by default."""
    target = Path(path) if path is not None else eval_protocol_path()
    try:
        raw = target.read_bytes()
    except OSError:
        raise ProtocolError([f"protocol file not readable: {target.name}"]) from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise ProtocolError([f"protocol file is not valid YAML: {target.name}"]) from None
    problems = validate_protocol(data, require_frozen=require_frozen)
    if problems:
        raise ProtocolError(problems)
    return data
```
**Replace `yaml.safe_load`** with the strict loader (RESEARCH Pattern 1 / Code Example 1). The probes show `jurisdiction: NO` → `False`, `2025-05-15` → `date`, and duplicate keys silently kept. `validate_protocol` returns `sorted(problems)` (`protocol.py:167`); D-12's `validate_registry` returns `list[RegistryIssue(code, source_id, detail)]`, and should sort the same way so output is deterministic.

**Analog B (pydantic models):** no `wsi_ai` module uses pydantic today (RESEARCH, verified). The closest style is `src/backend/app/schemas/analysis.py:1-15`: a module docstring stating "No schema exposes filesystem paths", regex constants beside the models, and `Literal[...]` enums:
```python
from pydantic import BaseModel, Field

EXTRACTION_ID_REGEX = r"^ext_[0-9a-f]{16}$"
MODEL_ID_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"

DeviceChoice = Literal["auto", "cpu", "cuda"]
```
Add `model_config = ConfigDict(extra="forbid", frozen=True)` (D-10). No backend schema has it yet, so this is new. Add `"pydantic>=2.6,<3"` to core deps (RESEARCH: httpx is already present at `pyproject.toml:20`).

**Analog C (labels cross-check):** `src/ai/wsi_ai/tasks/task_config.py:244-256` (`load_task_config`) and `TaskConfig.label_mapping` (`:59`). `experiments/configs/tcga_nsclc_luad_lusc.yaml` is tracked, so `test_labels_match_task_config` runs instead of skipping.

**Synthetic switch (`synthetic_corpus_allowed`):** there is no env-switch analog. Phase 6's synthetic guard is a path rule (`cohort_io.py:936-960`, raising `SelectionError("E_SYNTHETIC_GUARD")`). Copy its fail-closed message style ("synthetic data may not be written …", no paths), but implement D-13's single `environ.get("WSI_ALLOW_SYNTHETIC_CORPUS") == "1"` switch.

---

### `src/ai/wsi_ai/knowledge/guards.py` (tree scanner, batch)

**Analog:** `src/ai/wsi_ai/privacy.py:186-226`. Findings carry a pointer and a kind, never the matched text, and the result is de-duplicated and sorted:
```python
def scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False) -> list[PrivacyFinding]:
    """...
    Findings carry a JSON pointer and a kind only.  A dict key that itself leaks is
    rendered as ``*key<n>`` (its 0-based position) in every pointer under it, so no
    pointer contains leaked text.  The result is de-duplicated and sorted.
```
`GuardIssue(code, relpath, key_path, length)` follows the same rule: report `long_text_block` with the key path and length, **never** the text (G2/G3 exist to keep copyrighted text out of git). The JSON-pointer helper is `paths.py:266-267` (`_pointer_token`).

---

### `src/ai/wsi_ai/knowledge/sources.py` and `cli.py` (CLI controllers)

**Analog A (thin CLI over a library, JSON summary with absolute `paths`):** `experiments/datasets/tcga_nsclc/download.py`.

Docstring states that it is never run at app start and documents the exit table (`download.py:1-28`). This is the KB-02 "never at app start or request time" statement.

Usage errors as JSON, exit 2 (`download.py:292-297`):
```python
class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one JSON object on stderr and exit 2 (the shared table)."""

    def error(self, message: str) -> Any:
        print(json.dumps({"error": "UsageError", "message": message}), file=sys.stderr)
        raise SystemExit(2)
```
Subcommand table and guard (`download.py:330-365`):
```python
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", help="raw data directory (absolute); default $WSI_DATA_DIR or <repo>/data/raw")
    ...
    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", parents=[common], help="download (and resume) the selected slides")
    ...
_COMMANDS = {"fetch": _cmd_fetch, "status": _cmd_status, "prune": _cmd_prune}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return errors.cli_guard(lambda: _COMMANDS[args.command](args, _locations(args)))


if __name__ == "__main__":
    sys.exit(main())
```
Summary carrying an absolute `paths` block (`download.py:271-278`):
```python
    summary: dict[str, Any] = {
        "command": "prune",
        "dry_run": not args.apply,
        ...
        "paths": {**loc.summary(), "quarantine_root": str(loc.quarantine_root.resolve())},
    }
```
Build `paths{}` with `wsi_ai.runtime.paths.resolved_paths_summary(**dirs)` (`paths.py:293-295`): "for CLI stdout summaries only (never written to artifacts)".

**Differences from D-06/D-17:**
- Phase 6's path flags must be absolute. D-05 lets **directory flags** be relative and resolves them against `repo_root()` (the rule in `paths.py:10-11` and `assert_run_dir_allowed`, `:189-191`: `if not candidate.is_absolute(): candidate = repo_root() / candidate`). Only `pin --file` is CWD-relative.
- The success **and** error object goes to stdout as `{ok, command, error, paths}`.
- `sources.py` and `cli.py` share **one** implementation (D-03 item 12). `cli.py` builds a `sources` sub-parser that delegates to `sources.build_parser`/`_COMMANDS`, and `python -m wsi_ai.knowledge.sources` calls the same `main`.

**Analog B (in-package CLI with `prog=`):** `src/ai/wsi_ai/evaluation/test_lock.py:254-294`, which uses `argparse.ArgumentParser(prog="python -m wsi_ai.evaluation.test_lock")` and ends with `raise SystemExit(main())`.

**GPU flags for `index build`:** reuse `add_gpu_lease_arguments` (`runtime/gpu_session.py:162-169`: `--gpu-lease {auto,on,off}`, `--lease-wait-s`, `--ollama-host`, `--min-free-vram-gib`). D-37's `--device cpu|gpu` describes Ollama placement, so the process session uses `device="cpu"` (RESEARCH Pattern 6).

---

### `src/ai/wsi_ai/knowledge/fetch.py` (HTTP client + staging + pin; request-response, file-I/O)

**Analog A (client):** `src/ai/wsi_ai/datasets/gdc.py:302-362`. It injects transport, sleep and backoff, sets a UA, retries 429/5xx/transport errors, and raises a domain error:
```python
    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = 60.0,
        user_agent: str = USER_AGENT,
        transport: httpx.BaseTransport | None = None,
        retries: int = 3,
        backoff_s: Sequence[float] = (5, 10, 20),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        ...
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"User-Agent": user_agent, "Accept-Encoding": "identity"},
            timeout=httpx.Timeout(timeout, connect=min(30.0, timeout)),
            follow_redirects=False,
            transport=transport,
        )
    ...
    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """One logical request: retry transport errors, 429 and 5xx; any other non-2xx is final."""
        attempts = self._retries + 1
        for attempt in range(attempts):
            retryable = True
            try:
                response = self._client.request(method, path, **kwargs)
            except httpx.TransportError:
                reason = "transport error"
            else:
                if response.is_success:
                    return response
                reason = f"HTTP {response.status_code}"
                retryable = response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt == attempts - 1:
                raise GdcError("E_GDC_UNAVAILABLE", f"{method} {path}: {reason}")
            self._sleep(self._backoff_s[min(attempt, len(self._backoff_s) - 1)])
        raise AssertionError("unreachable")  # pragma: no cover
```
**Changes for D-18:**
- `follow_redirects=True`, plus a final-host check against the entry `url`/`alt_urls`. Record the deviation from Phase 6's `False` in the code.
- Backoff `(1, 2, 4)`, or `(1, 2, 4, 8, 16)` for the glossary API.
- An injected **clock** as well as `sleep`, for per-host rate spacing (`≥ 0.34 s` for efetch).
- Streamed size cap (`client.stream` + `iter_bytes`, raising `FetchError("too_large")`).
- A bot-page check (RESEARCH Pitfall 4).
- `FetchError(reason)` instead of `GdcError(code)`.
- Never log or persist `WSI_NCBI_*`.

Docstring "Safety properties" bullets (`gdc.py:8-19`): copy the format so the safety contract is visible at the top of `fetch.py`.

**Analog B (staging → final publish):** `src/ai/wsi_ai/datasets/download.py:15-17, 503-505`. The final name appears only via `os.replace` after verification, followed by an atomic sidecar:
```python
    # Publish: the final name appears only now; atomic_write_bytes also fsyncs the directory (best effort).
    final, part, sidecar = target_paths(slides_root, task)
    os.replace(part, final)
    atomic_write_bytes(sidecar, canonical_json_bytes(_sidecar_payload(task, release, now())))
```
For `pin_file`: move or copy into `raw/<id>/<source_version>/<raw_file>`, write `fetch.json` with `atomic_write_bytes`, then rewrite `sources.lock.yaml` atomically. An existing version dir with different bytes raises `raw_version_conflict` and is never replaced.

**Analog C (root confinement):** `cohort_io.ensure_within` (`cohort_io.py:55-84`). It refuses `..`, symlinked components and escapes before anything is opened, and its message has no path. Apply it to every staging, raw and normalized write target, since `source_id`/`source_version` come from YAML. Copy it (because of the `cohort_io` import weight; see `canonical.py` above) or move it to a shared stdlib module. The planner decides, but there must be one implementation per package.

**Analog D (`git check-ignore` guard):** `src/backend/tests/test_repo_hygiene.py:37-46`. It distinguishes exit 0 (ignored), 1 (not ignored) and 128 (error, never a silent pass):
```python
def _ignored(path: str) -> bool:
    proc = _git("check-ignore", "--no-index", "-q", path)
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    # 128 = e.g. path outside the repository (RESEARCH Pitfall 2): never a silent pass.
    pytest.fail(...)
```
For D-18: returncode 1 → `FetchError("data_not_gitignored")`; not a work tree → skip the guard; 128 for any other reason → fail closed. `test_repo_hygiene.py:56-57, 71-72` already pins `data/knowledge/raw/...` as ignored and `knowledge/sources.yaml` as tracked.

**JATS parsing:** there is no XML analog. Use RESEARCH Pattern 4 (`resolve_entities=False, no_network=True, load_dtd=False`; read the licence from `ali:license_ref` **and** `license/@xlink:href`).

---

### `src/ai/wsi_ai/knowledge/normalizers/model.py` (`NormalizedDoc`; file-I/O)

**Analog:** `features/feature_store.py:115-166`. A small entry type has a `summary()` that is "JSON-safe metadata without filesystem paths", and heavy libraries are imported lazily inside methods (`:133-137` `import h5py` inside `load_embeddings`). D-01 requires the same lazy imports for bs4, lxml and pypdf inside the normaliser functions.

`load_normalized_doc` follows `find_feature_cache` (`:215-234`): verify `full_text_sha256` and fail rather than return partial data. Writes go through `atomic_write_bytes(… canonical_json_bytes(…))`.

---

### `src/ai/wsi_ai/knowledge/dosage.py`, `quarantine.py` (regex rule sets with a version constant)

**Analog:** `src/ai/wsi_ai/privacy.py:46-77`. These are module-level `re.compile` constants (verbose mode with per-line comments for complex rules, `privacy.py:67-77`), and `privacy.py:2-3` records that "pattern changes must be additive -- Phase 13 hashes this file". D-43 pins `DOSAGE_RULES_VERSION`/`QUARANTINE_RULES_VERSION` to the source sha in the same way (see `test_knowledge_version_pins.py`).

---

### `src/ai/wsi_ai/knowledge/embedders.py` (Ollama client + spec registry; request-response)

**Analog A (client shape; copy, never import):** `experiments/spikes/ollamalib.py`.

Digest normalisation (`ollamalib.py:61-68`). D-34's "digest prefix stripped" uses the same rule:
```python
def normalise_digest(digest: str | None) -> str | None:
    """Strip a ``sha256:`` prefix and lowercase; ``None`` stays ``None``."""
    if digest is None:
        return None
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text
```
Allowlisted request core with injectable transport (`ollamalib.py:24-34, 141-152`). D-43's `test_never_calls_pull_chat_generate` is satisfied structurally by an allowlist of `{"/api/tags", "/api/embed"}`:
```python
    @contextlib.contextmanager
    def _request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Iterator[httpx.Response]:
        """The only place a request is built: allowlist check first, then a streamed response."""
        if path not in ALLOWED_PATHS:
            raise OllamaPolicyError(f"path is not allowlisted: {path!r}")
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout_s, transport=self._transport
            ) as client:
                with client.stream(method, path, json=None if body is None else dict(body)) as response:
                    yield response
        except httpx.TransportError as exc:
            raise OllamaUnavailable(type(exc).__name__) from exc
```
→ `EmbedderUnavailableError` (error_code `llm_unavailable`). Error texts never carry the server URL (`ollamalib.py:12`).

Request body (`spike_embedder_runtime.py:56-72`), with `truncate` always false:
```python
    body: dict[str, Any] = {
        "model": model,
        "input": inputs if isinstance(inputs, str) else list(inputs),
        "truncate": False,
        "keep_alive": keep_alive,
    }
    if num_gpu is not None:
        body["options"] = {"num_gpu": num_gpu}
```
Digest pin check (`spike_embedder_runtime.py:385-388`):
```python
    digest = ollamalib.normalise_digest(entry.get("digest")) or ""
    preflight["digest_tags"] = digest
    preflight["digest_prefix_match"] = bool(prefix) and digest.startswith(prefix)
```
D-34 compares against the **full** digest from `experiments/benchmarks/embedder_runtime.json` (`results.digest`, tracked) or ADR-30.

**Analog B (spec registry):** `src/ai/wsi_ai/features/encoder_specs.py:60-74, 85, 116-121`. A frozen `EncoderSpec` dataclass, a module dict `ENCODER_SPECS: dict[str, EncoderSpec]`, and a getter raising a typed error listing the registered keys:
```python
def get_encoder_spec(encoder_id: str) -> EncoderSpec:
    ...
        return ENCODER_SPECS[encoder_id]
    ...
            f"Unknown encoder '{encoder_id}'. Registered: {sorted(ENCODER_SPECS)}."
```
→ `EmbedderSpec`, `EMBEDDER_SPECS` (left open for Phase 17's challenger key), `make_embedder`.

---

### `src/ai/wsi_ai/knowledge/identity.py` (two-level hash identity)

**Analog:** `features/feature_store.py:66-105` (`FeatureCacheIdentity`). It is a frozen dataclass whose fields are exactly the identity inputs, with `to_dict()`, an id method and a `build(...)` classmethod. The module docstring (`feature_store.py:9-18`) states the rule D-35 relies on: "Runtime choices (device, batch size, …) are recorded in the manifest but are not part of the identity."
```python
@dataclass(frozen=True)
class FeatureCacheIdentity:
    slide_id: str
    ...
    feature_algorithm: str = FEATURE_ALGORITHM
    feature_algorithm_version: str = FEATURE_ALGORITHM_VERSION

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    def feature_id(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
        return "feat_" + hashlib.sha256(blob).hexdigest()[:16]
```
→ `RagVectorsIdentity.vectors_id()` → `vec_…` and `RagIndexIdentity.index_id()` → `idx_…` (the latter embeds `vectors_id`). Hash with `canonical_json_bytes` rather than `json.dumps(sort_keys=True)`, so non-ASCII (VI) inputs hash one way. Pin the field tuple like `test_contract_regression_pins.py:53-56` (`FEATURE_CACHE_IDENTITY_FIELDS`).

---

### `src/ai/wsi_ai/knowledge/index_files.py`, `_index_checks.py`, `index_store.py` (readers, private checks, public opener)

**Analog:** `features/feature_store.py:169-253`.

Ordered fail-closed checks (`feature_store.py:179-196`). This is the D-39 check order (pattern → files → status → name == id → identity recompute):
```python
    directory = Path(directory)
    if not FEATURE_ID_PATTERN.fullmatch(directory.name):
        raise FeatureCacheError(f"'{directory.name}' is not a published feature cache.")
    manifest_path = directory / FEATURE_MANIFEST
    h5_path = directory / FEATURES_H5
    if not manifest_path.is_file() or not h5_path.is_file():
        raise FeatureCacheError(f"Feature cache '{directory.name}' is incomplete.")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("status") != STATUS_COMPLETED:
        raise FeatureCacheError(f"Feature cache '{directory.name}' is not completed.")
    if manifest.get("feature_id") != directory.name:
        raise FeatureCacheError("Feature cache directory name does not match its feature_id.")

    identity = manifest.get("identity", {})
    if FeatureCacheIdentity(**identity).feature_id() != directory.name:
        raise FeatureCacheError("Feature cache identity hash does not match its feature_id.")
```
Map each failure to `IndexUnavailableError`/`IndexIncompatibleError` with the D-06 `.reason` and a `.detail` such as `not_a_published_index` or `status_not_completed`. For R-46, checks 3–10 live in `_index_checks.py` as module-level functions in a list. `verify_staged_index` (private, skips the pattern/status-`completed` checks for the tmp dir) and the public `open_verified_index`/`verify_index` iterate the **same function objects** (`test_staged_and_public_share_check_functions`).

Listing completed entries only, newest first (`feature_store.py:237-253`). This is the model for `list_indexes`, which must also skip `.tmp-*`, `.lock-*` and `verifying` dirs:
```python
    for child in root.iterdir():
        if not child.is_dir() or not FEATURE_ID_PATTERN.fullmatch(child.name):
            continue
        try:
            manifest = json.loads((child / FEATURE_MANIFEST).read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if manifest.get("status") == STATUS_COMPLETED and manifest.get("feature_id") == child.name:
            found.append(manifest)
    found.sort(key=lambda m: m.get("created_at", ""), reverse=True)
```
`find_feature_cache` (`:215-234`) returns `None` rather than a partial cache. That is right for "already built?" probing in `index_build`, but **not** for the public opener, which must raise with a reason (D-39 "no fallback to other index").

`active.json` and `activate_index`: `atomic_write_bytes(canonical_json_bytes(...))` under a `FileLock(indexes_dir / ".lock-active")`, as in `test_lock.py:180-181` (`lock = FileLock(...); lock.acquire(timeout_s=30)` … `finally: lock.release()`).

---

### `src/ai/wsi_ai/knowledge/index_build.py` (builder; batch + file-I/O)

**Analog A:** `features/feature_store.py:274-427` (`FeatureCacheWriter`).

Tmp and lock naming (`feature_store.py:304-306`):
```python
        self.final_dir = self.root / self.feature_id
        self.tmp_dir = self.root / f".tmp-{self.feature_id}-{uuid.uuid4().hex[:8]}"
        self._lock = _FileLock(self.root / f".lock-{self.feature_id}")
```
Lock subclass mapping `LockBusyError` to a domain error (`feature_store.py:259-271`) → `IndexBuildError("lock_busy")` (exit 4):
```python
class _FileLock(FileLock):
    def acquire(self, timeout_s: float = 0.0, poll_s: float = 0.1) -> _FileLock:
        try:
            super().acquire(timeout_s=timeout_s, poll_s=poll_s)
        except LockBusyError:
            ...
            raise FeatureCacheBusyError(...) from None
        return self
```
Context-managed lifecycle with abort on any exception (`feature_store.py:313-319, 417-427`):
```python
    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None or not self._committed:
            self.abort()
    ...
    def abort(self) -> None:
        ...
        if not self._committed:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        self._lock.release()
```
Completed manifest written last, then publish, then re-open with the public reader (`feature_store.py:403-415`):
```python
        (self.tmp_dir / FEATURE_MANIFEST).write_text(json.dumps(manifest, indent=2))
        atomic_publish_dir(self.tmp_dir, self.final_dir)      # <-- DO NOT COPY THIS LINE
        self._committed = True
        self._lock.release()
        return open_feature_cache(self.final_dir, ...)
```
**Replace the publish line** with the D-37 sequence: write files with `status: verifying` → `verify_staged_index` → audits → rewrite the manifest `completed` → fsync files and the tmp dir → under the lock, check that `final` does not exist (Linux `os.replace` silently replaces an *empty* dir, RESEARCH Pattern 5) → `os.rename(tmp, final)` → fsync `indexes_dir` → public `verify_index(final)`. Add `_publish_checkpoint(stage)` hooks between steps for the crash-injection test (RESEARCH Pattern 7). Keep the lock until after the rename (the feature writer releases it before re-opening; D-37 needs the rename under the lock).

**Analog B (lease + Ollama unload):** `runtime/gpu_session.py:101-155`, used as RESEARCH Pattern 6 shows (`device="cpu"`, `mode="on" if req.gpu_lease else "off"`, `holder_kind="cli"`, `purpose="kb_index_build"`, explicit `ollama_host`, explicit `wait_s`). Map `GpuBusyError` per the resolved Open Question 3. The Phase 5 contract is `{"error": "gpu_busy", "reason", "message"}`, exit 5 (`gpu_session.py:14-16`; emitted in `gpu_lease.py:505-515`).

---

### `src/ai/wsi_ai/knowledge/audits.py` (post-build audits; batch)

**Analog (partial):** `experiments/spikes/spike_embedder_runtime.py:192-198, 253-258`. It computes cosine stats with a `meets_min_0999` flag and L2 norms in float64:
```python
def _cosine(a: np.ndarray, b: np.ndarray) -> dict[str, Any]:
    stats = spikelib.cosine_stats(a, b)
    return {**stats, "meets_min_0999": meets_cosine_target(stats)}
...
    norms = np.linalg.norm(batched.astype(np.float64), axis=1)
    results["l2_norm"] = {"min": float(norms.min()), "max": float(norms.max())}
```
Re-implement inside `wsi_ai` (spikes are not importable from `src/`). The dosage, quarantine and registry audits re-run the `dosage`/`quarantine`/`registry` functions over the built chunks; that needs no analog.

---

### `src/ai/wsi_ai/knowledge/report.py` (corpus report)

**Analog:** `src/ai/wsi_ai/evaluation/run_manifest.py:35`, the honesty vocabulary D-44 labels must come from:
```python
HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")
```
Committed output (`docs/corpus/*.md`) carries counts and metadata only. Check it with `wsi_ai.runtime.paths.assert_no_absolute_paths` (`paths.py:270-290`; the error message is a JSON pointer, never the value), **not** with `privacy.scan_public_payload`, whose `URL_OR_DOI` (`privacy.py:61`) and `PATH_LIKE` `data/` rule (`privacy.py:67-77`) would flag every licence URL and clinical text (RESEARCH Anti-Patterns).

---

### `src/ai/wsi_ai/knowledge/testing/{synthetic,index_corruptions}.py` (test support shipped as package data)

**Analog (partial):** `src/ai/tests/fake_gdc_server.py` and `src/ai/tests/gdc_fixtures.py` (synthetic doubles whose docstrings say "Nothing here is real GDC data", `fake_gdc_server.py:31`). Phase 11's helpers live **inside** the package because Phases 12/14/17 import them (D-02 ledger). Add `[tool.setuptools.package-data] "wsi_ai.knowledge" = ["testing/corpus/**/*"]` next to `pyproject.toml:35-37`.

`INDEX_CORRUPTION_CASES` should be a literal table that a test proves total, as in `test_paths_parity.py:50-69, 187-189`:
```python
def test_expected_table_is_total():
    assert set(EXPECTED) == set(CELLS)
    assert len(CELLS) >= 18
```
→ `test_every_corruption_case_exercised`.

---

### `src/ai/pyproject.toml` (MODIFY)

Current state (`pyproject.toml:11-21, 23-33, 35-41`): `httpx>=0.27,<1` is already core (`:20`); the extras are `ml` and `dev`; pytest is `testpaths = ["tests"]`, `addopts = "-ra -q"` (`:39-41`) with no `markers`. Edits:
- add `"pydantic>=2.6,<3"` to `dependencies`;
- add the extra `rag-build = ["beautifulsoup4>=4.15,<5", "lxml>=6.1.3,<7", "pypdf>=6.19,<7"]` (RESEARCH raises the lxml floor);
- add `[tool.setuptools.package-data]`;
- add `markers = ["ollama: needs a live local Ollama with the pinned model; run with -m ollama"]` and `addopts = "-ra -q -m 'not ollama'"` (D-04 / 13 D-04 exact text).

---

### `src/ai/tests/conftest.py` (MODIFY)

**Analog:** itself, `conftest.py:188-205`. The docstring says later phases "extend it in place":
```python
@pytest.fixture(autouse=True)
def _isolate_wsi_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the developer's real runtime state.
    ...
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
```
- Append `WSI_KNOWLEDGE_DATA_DIR` and `WSI_INDEXES_DIR` → tmp. Leave `WSI_KNOWLEDGE_DIR` unset so repo-content tests read the real `knowledge/`.
- Add a **session-scoped** autouse R-40 guard that snapshots `(size, mtime_ns)` of `REPO_ROOT/data/knowledge`, `data/indexes/rag` and `knowledge/sources.lock.yaml` before and after the session. `REPO_ROOT` is `conftest.py:25`.
- `conftest.py:16-23` imports imaging (numpy/openslide), so every import-guard test runs in a subprocess (D-43).
- The docstring says "The same fixture lives in the three pytest suites (`src/ai`, `src/backend`, `experiments`)". Check whether `src/backend/tests/conftest.py` needs the same two variables for the parity row.

---

### `src/backend/tests/test_paths_parity.py` (MODIFY; append a row, never fork)

**Analog:** itself. The docstring (`:10-11`) and comment (`:33`) reserve the row: "Phase 11 appends a ``KnowledgeSettings`` row … never fork this file."

Consumer tuple and cell table (`:34, 152-156`):
```python
PATH_CONSUMERS = ("backend_settings", "cli_probe", "worker_lock_rule")
...
CELL_FUNCTIONS = {
    "backend_settings": _cell_backend_settings,
    "cli_probe": _cell_cli_probe,
    "worker_lock_rule": _cell_worker_lock_rule,
}
```
`_apply_value` sets only `WSI_JOBS_DIR` (`:84-92`). The new `knowledge_settings` cell also needs `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR` and `WSI_INDEXES_DIR` set to the same value kind. Do this either inside its cell function or by extending `_apply_value` with a loop over these vars, without changing other cells' behaviour. Cell body: `KnowledgeSettings.from_env()` → on `PathConfigError` return `("refused", "path_config")`, else `("accepted", paths.gpu_lock_path())`. Add 6 `EXPECTED` rows mirroring `cli_probe` (`:57-62`). Keep `test_isolation_fixture_active` (`:240-243`) green.

---

### `src/ai/tests/test_runtime_paths.py` (MODIFY) and `test_knowledge_settings_paths.py` (NEW)

**Analog:** `test_runtime_paths.py:20-30, 70-93`. Append three tuples to `ENV_HELPERS`; `ALL_DIR_VARS`, `test_env_absolute_override` and `test_relative_env_rejected` then cover them automatically, including "message names the variable, never the value":
```python
ENV_HELPERS = [
    ("WSI_DATA_DIR", paths.raw_data_dir),
    ...
    ("WSI_EXPERIMENTS_RUNS_DIR", paths.experiments_runs_dir),
]
ALL_DIR_VARS = [var for var, _ in ENV_HELPERS] + ["WSI_REPO_ROOT"]
...
@pytest.mark.parametrize(("var", "helper"), ENV_HELPERS)
def test_relative_env_rejected(clean_env, var, helper):
    default = helper()
    clean_env.setenv(var, "rel/x")
    with pytest.raises(paths.PathConfigError) as excinfo:
        helper()
    assert var in str(excinfo.value)
    assert "rel/x" not in str(excinfo.value)
```
The probe-subprocess helpers (`:41-57`, `_probe_env` strips `WSI_*` and sets `PYTHONPATH=AI_ROOT`) are the template for every CLI subprocess test (`test_knowledge_sources_cli.py`, `test_knowledge_index_cli.py`, `test_relative_dir_flags_resolve_against_repo_root`). `test_knowledge_settings_paths.py` keeps only what is settings-specific (mapping vs `os.environ`, unknown `WSI_KB_*`, loopback, `pinned_index_id` pattern, no `data_dir` attribute).

---

### `src/ai/tests/test_knowledge_import_guard.py` and `test_text_normalize.py::test_module_is_stdlib_only`

**Analog:** `src/ai/tests/test_datasets_torch_free.py:22-90`. Each module is checked in a fresh interpreter with `WSI_*` stripped:
```python
HEAVY = ("torch", "timm", "qdrant_client", "transformers", "weasyprint")
HEAVY_FOR_API = (*HEAVY, "httpx", "openslide")
...
def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120, check=False)
...
@pytest.mark.parametrize("module", [m for m in MODULES if m.removeprefix("wsi_ai.") in STDLIB_ONLY])
def test_stdlib_only_modules_import_only_stdlib(module: str) -> None:
    code = (
        "import sys; before = set(sys.modules); "
        f"import {module}; "
        "new = {m.split('.')[0] for m in set(sys.modules) - before}; "
        "extra = sorted(n for n in new if n not in sys.stdlib_module_names and n != 'wsi_ai'); "
        "assert not extra, f'non-stdlib imports: {extra}'"
    )
```
D-01's forbidden set for the API-safe modules is `torch, numpy, httpx, qdrant_client, networkx, bs4, lxml, pypdf`. `text.normalize` uses the stdlib-only form. The API-safe set permits `pydantic` and `yaml`. `test_build_never_imports_fetch` uses the same subprocess runner.

---

### `src/ai/tests/test_knowledge_fetch.py`, `test_knowledge_embedders.py` (MockTransport)

**Analog:** `src/ai/tests/test_datasets_gdc.py:174-182`. The client is built with a `MockTransport` handler and a recording `sleep`:
```python
def _mock_client(handler, *, sleeps: list[float] | None = None, **kwargs) -> gdc.GdcClient:
    record = sleeps if sleeps is not None else []
    return gdc.GdcClient(
        "https://gdc.example.test",
        transport=httpx.MockTransport(handler),
        sleep=record.append,
        **kwargs,
    )
```
Header assertions such as `assert all(r.headers.get("user-agent") == gdc.USER_AGENT for r in requests)` (`test_datasets_gdc.py:167`) are the template for the UA, `truncate:false` and "no `/api/pull`" checks. `src/ai/tests/fake_ollama.py` (stdlib HTTP server; `/api/version`, `/api/tags`, `/api/ps`, `POST /api/generate`, requests recorded at `:1-7`) is only needed for subprocess tests with a live socket. Its docstring says "Phase 14 extends this file", so add `/api/embed` there rather than writing a second fake.

---

### `src/ai/tests/test_knowledge_index_build.py` (kill test, crash injection)

**Analog:** `src/ai/tests/test_gpu_lease.py:413-447` (`@POSIX_ONLY`; `POSIX_ONLY` is defined at `:39`). A child process acquires, prints `ready`, the parent sends SIGKILL, then re-acquires:
```python
@POSIX_ONLY
def test_lock_released_on_process_kill(tmp_path):
    lock = tmp_path / "gpu.lock"
    code = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wsi_ai.runtime.gpu_lease import GpuLease
        GpuLease(Path(sys.argv[1]), holder_kind="job", holder_id="k", purpose="doomed").acquire()
        print("ready", flush=True)
        time.sleep(60)
        """
    )
    env = _child_env(tmp_path)
    child = subprocess.Popen([sys.executable, "-c", code, str(lock)], env=env, stdout=subprocess.PIPE, text=True, cwd=AI_ROOT)
    try:
        assert child.stdout.readline().strip() == "ready"
        ...
        child.send_signal(signal.SIGKILL)
        child.wait()
        ...
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
```
For `test_crash_before_publish_never_exposes_completed_index[stage]`, the child patches `index_build._publish_checkpoint` to `os.kill(os.getpid(), signal.SIGKILL)` at `stage` (RESEARCH Pattern 7). The child env must set `WSI_ALLOW_SYNTHETIC_CORPUS=1`, `WSI_INDEXES_DIR` and `WSI_KNOWLEDGE_DATA_DIR` to tmp. Byte-identity across processes follows `test_datasets_tcga_nsclc.py:645` (collect `stdout` of several `subprocess.run` calls into a set, expect one element).

---

### `src/ai/tests/test_knowledge_version_pins.py` + `fixtures/knowledge/version_pins.json`

**Analog:** `src/ai/tests/test_contract_regression_pins.py:1-15`. The docstring sets the rule "Never edit a literal except in the commit that deliberately bumps the matching version":
```python
"""Regression pins for the Phase 3 identities (CTR-03, D-26).

Every literal below was measured on 2026-09-29 from the Phase 3 code ...
Never edit a literal except in the commit that deliberately bumps the matching
version. ...
```
Phase 11 pins `{VERSION_CONSTANT: {"value": "...", "source_sha256": "<sha of the defining file>"}}` in JSON (D-43). The test fails when the file sha changes while the version string does not.

---

## Shared Patterns

### Path policy (every module that touches a directory)
**Source:** `src/ai/wsi_ai/runtime/paths.py:3-11, 73-88, 189-191`
**Apply to:** `settings`, `sources`, `cli`, `fetch`, `normalizers/run`, `index_build`, `index_store`, every test.
- Env values: `expanduser()` then absolute, else `PathConfigError`; unset or empty → repo default. Never the CWD.
- CLI directory **arguments**: relative → `repo_root() / arg` (as in `assert_run_dir_allowed`, `paths.py:189-191`).
- No helper creates directories (`paths.py:20`). Writers `mkdir` their own targets, and `sources verify` never does.
- Error messages name the variable or pointer, never the value (`paths.py:20-21`).

### No paths in artifacts
**Source:** `paths.py:270-295` (`assert_no_absolute_paths`, `resolved_paths_summary`); `feature_store.py:152-166` (`summary()` "without filesystem paths").
**Apply to:** `manifest.json`, `sources.json`, `kg.json`, `corpus_report.json`/`.md`, `fetch.json` (no local paths, only URLs), `exclusions.json`. Only CLI stdout's `paths{}` block carries absolute paths.

### Locking
**Source:** `src/ai/wsi_ai/runtime/filelock.py:42-111` (`FileLock.try_acquire` non-blocking `flock`; `acquire(timeout_s)` raises `LockBusyError`; context manager).
**Apply to:** `.lock-idx_<id>` (build), `.lock-active` (activate/prune), `sources.lock.yaml` rewrite (`pin`), prune's probe of held `.lock-*` files (`try_acquire()` → if it succeeds the holder is dead; release immediately). Phase 11 creates no `runtime/*` module (R-42).
```python
    def try_acquire(self) -> bool:
        """Take the lock without waiting; True when held afterwards."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ...
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True
```
Note that `try_acquire` creates the parent dir (`filelock.py:63`). The prune probe should only call it on existing `.lock-*` files.

### Atomic single-file writes and canonical bytes
**Source:** `src/ai/wsi_ai/datasets/cohort_io.py:87-128`
**Apply to:** `sources.lock.yaml`, `fetch.json`, `doc.json`, `exclusions.json`, `kg.json`, `chunks.jsonl`, `manifest.json`, `active.json`, `corpus_report.json`. The weaker `test_lock.py:143-148` (no fsync) and `run_manifest.py:208-220` (`mkstemp`, no fsync) variants are not the model.

### Error → exit code → JSON
**Source:** `src/ai/wsi_ai/datasets/errors.py:113-139` (structure) + `evaluation/test_lock.py:46-55` (class-level `error_code`).
**Apply to:** `knowledge/errors.py`, `sources.py`, `cli.py`. The stdout payload and the 0/2/3/4/5 table follow D-06, not Phase 6.

### HTTP clients
**Source:** `src/ai/wsi_ai/datasets/gdc.py:302-362` (injected `transport`, `sleep`, `backoff_s`; retry 429/5xx/transport) and `experiments/spikes/ollamalib.py:141-152` (path allowlist, URL never in errors).
**Apply to:** `fetch.py`, `embedders.py`. Imports of `httpx` stay in these two modules (D-01).

### Torch-free / API-safe import budget
**Source:** `src/ai/tests/test_datasets_torch_free.py:22-90`; lazy heavy imports as in `features/feature_store.py:133-137, 177`.
**Apply to:** every `wsi_ai.knowledge` and `wsi_ai.text` module. numpy only in `embedders`, `index_store`, `index_build`, `audits` (and lazily in `index_files.load_vectors`); bs4/lxml/pypdf only inside normaliser functions.

### Test isolation
**Source:** `src/ai/tests/conftest.py:188-205`; subprocess env from `test_runtime_paths.py:41-46` (strip `WSI_*`, set `PYTHONPATH`).
**Apply to:** every new test. Settings are built on tmp dirs; there is no network beyond MockTransport or a loopback fake; `-m ollama` tests are opt-in.

### Honesty labels
**Source:** `src/ai/wsi_ai/evaluation/run_manifest.py:35` (`HONESTY_LEVELS`).
**Apply to:** `report.py`, the index manifest `synthetic` flag, `docs/phase11-report.md`, SUMMARY files. Synthetic corpus numbers are never reported as corpus statistics (R-23).

---

## No Analog Found

The planner should use RESEARCH.md patterns and CONTEXT decisions directly for these:

| File | Role | Data Flow | Reason / What to use instead |
|---|---|---|---|
| `knowledge/**` (registry, lock, reviews, glossary, firstparty, CHANGELOG, README) | curated data | — | No `knowledge/` path is tracked yet; follow D-09..D-16 and the guard limits G1–G4 |
| `src/ai/tests/fixtures/knowledge/registries/*.yaml`, `alias_collisions/*.kg.yaml` | fixtures | — | New fixture type; one minimal file per V-rule / collision category (D-08, D-12) |
| `knowledge/kg/nsclc_luad_lusc.kg.yaml`, `testing/corpus/knowledge/kg/synthetic_kb.kg.yaml` | curated data | — | D-30..D-33 schema |
| `normalizers/sections.py` | rule matcher | transform | D-23 (specificity by matched depth, ties to exclude) |
| `normalizers/{html,jats,pdf,docx,markdown,glossary_json}.py` | parsers | transform | No HTML/XML/PDF/DOCX parsing exists in `wsi_ai`; RESEARCH Pattern 4 (safe lxml parser, ALI licence), Pitfalls 6, 7, 10; stdlib `zipfile` + `xml.etree` for DOCX |
| `chunking.py` | chunker | transform | D-26/D-29; nothing in the repo splits text |
| `quotes.py` | quote resolver | transform | D-32 step 2; uses `text.normalize.clean_text` |
| `kg.py` (compile, DAG check, alias collisions) | validator/compiler | transform | D-30..D-32, D-08; stdlib Kahn's algorithm (no networkx, D-01); only the problems-list error shape comes from `protocol.py:44-49` |
| `text/normalize.py` algorithms (tone table, `alias_key`) | utility | transform | RESEARCH Code Example 2; only the module conventions come from `privacy.py` |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/**` (runtime, datasets, evaluation, features, imaging, tasks, privacy), `src/ai/tests/**`, `src/backend/tests/**`, `src/backend/app/{core,schemas}`, `experiments/spikes/**`, `experiments/datasets/tcga_nsclc/**`, `src/ai/pyproject.toml`.
**Files scanned:** about 40 read or grepped; 24 analog files excerpted (all confirmed with `git ls-files`).
**Pattern extraction date:** 2026-10-15
