# Phase 6: TCGA-NSCLC cohort acquisition & QC - Pattern Map

**Mapped:** 2026-10-12
**Files analyzed:** 27 new/modified (grouped where they share an analog)
**Analogs found:** 22 / 27 (5 have no in-repo analog; use RESEARCH.md patterns)

Line numbers refer to the repo at HEAD 3e8d51d. RESEARCH Pitfall 15 warns CONTEXT line refs drifted; the numbers below were read this session.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/datasets/__init__.py` | package init | n/a | `src/ai/wsi_ai/__init__.py` (docstring-only, no heavy imports) | exact |
| `src/ai/wsi_ai/datasets/gdc.py` | service (HTTP client) | request-response, paginated | `experiments/spikes/spike_gdc_download.py` (`_client`, `list_dx_files`, `parse_content_range`, `md5_file`) | role-match (port) |
| `src/ai/wsi_ai/datasets/tiff_header.py` | utility (parser) | transform | `spike_gdc_download.py:121-228` (`_tiff_layout`, `_describe`, `parse_aperio_description`) | exact (port) |
| `src/ai/wsi_ai/datasets/header_probe.py` | service | request-response (Range) | `spike_gdc_download.py:634-649` `make_range_reader` | role-match (port, add per-request retry) |
| `src/ai/wsi_ai/datasets/download.py` | service | streaming/file-I/O | `spike_gdc_download.py:475-623` `download_role`, `:358-410` | exact (port) |
| `src/ai/wsi_ai/datasets/institutions.py`, `replacement.py` | utility | transform | none | no analog |
| `src/ai/wsi_ai/datasets/tcga_nsclc.py` (constants, `Reason`, `SelectionConfig`, `validate_file_identity`, `slide_ref_for`, `public_dataset_summary`) | model/config | transform | `spike_gdc_download.py:385-411` (path safety, `slide_ref_for`) + frozen config style of `PatchExtractionConfig` (`imaging/patch_extraction.py`) | role-match |
| `src/ai/wsi_ai/datasets/selection.py` | service | batch/transform | none (algorithm); oracle = `tasks/splits.py` | no analog |
| `src/ai/wsi_ai/datasets/cohort_io.py` | utility | file-I/O | `spike_gdc_download.py:678-686` `_write_json_atomic` + `labels.py` loader contract | role-match |
| `src/ai/wsi_ai/datasets/slide_qc.py` | service | file-I/O, transform | `experiments/prepare_features.py:70-110` | role-match |
| `src/ai/wsi_ai/privacy.py` | utility | transform (regex scan) | `src/ai/wsi_ai/runtime/paths.py:255-296` (`is_absolute_path_string`, `assert_no_absolute_paths`, `PathLeakError`) and `experiments/spikes/spikelib.py` `sanitize` | role-match |
| `src/ai/wsi_ai/slide_identity.py` (modify: `public_display_name`) | utility | transform | same file | exact |
| `src/backend/app/services/slide_registry.py` (modify line 125) | service | request-response | same file | exact |
| `src/ai/wsi_ai/__init__.py` (modify docstring) | config | n/a | same file lines 3-16 | exact |
| `src/ai/pyproject.toml` (modify: httpx) | config | n/a | same file `[project].dependencies`; `src/backend/pyproject.toml:30` | exact |
| `experiments/datasets/tcga_nsclc/{build_selection,probe_headers,download,qc_slides}.py` | CLI | batch/request-response | `experiments/prepare_features.py:86-225` + `spike_gdc_download.py:1272-1305` (subcommands) + `runtime/paths.py:318-350` | role-match |
| `experiments/configs/tcga_nsclc_luad_lusc.yaml` (generated) | config | transform | `experiments/configs/task_template.yaml`; loader `tasks/task_config.py:120-151` | role-match |
| `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` (generated) | config | file-I/O | none | no analog |
| `src/ai/tests/gdc_fixtures.py`, `fake_gdc_server.py` | test helper | request-response | `src/ai/tests/fake_ollama.py` | exact (server) |
| `src/ai/tests/test_datasets_*.py`, `test_privacy.py` | test | n/a | `src/ai/tests/test_runtime_paths.py`, `test_cv_splits.py`, `test_labels_sites_folds.py` | role-match |
| `experiments/tests/conftest.py` (modify) | test config | n/a | same file | exact |
| `experiments/tests/test_tcga_nsclc_*_cli.py` | test | subprocess | `experiments/tests/test_gpu_lease_cli.py` | exact |
| backend leak test (D-50) | test | request-response | `src/backend/tests/conftest.py` (`data_dir`, `make_pyramidal_tiff`, `make_corrupt_svs`), `test_api_slides.py` | exact |
| `docs/dataset-tcga-nsclc.md`, ADR in `docs/DECISIONS.md`, `docs/TODO.md`, `README.md` | docs | n/a | existing `docs/*.md` | role-match |

## Pattern Assignments

### Package init: `src/ai/wsi_ai/datasets/__init__.py`
**Analog:** `src/ai/wsi_ai/__init__.py:1-19`. Docstring only, `__version__`, no imports ("Importing this package does not import PyTorch"). Also edit the subpackage bullet list (lines 3-16) to add `datasets` and `privacy`.

---

### `gdc.py` / `header_probe.py` (service, request-response)
**Analog:** `experiments/spikes/spike_gdc_download.py` (REAL-VERIFIED Phase 4).

**Client construction** (lines 626-631); adopt `transport=` param per D-05:
```python
def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        timeout=httpx.Timeout(30.0, read=120.0),
        follow_redirects=True,
    )
```
**Content-Range parse** (lines 121-135, `CONTENT_RANGE_RE` accepts missing `bytes `): copy verbatim into `gdc.parse_content_range` but return `ContentRange(start,end,total)`.
**md5** (lines 358-363): `hashlib.md5()` + 8 MiB chunk loop; keep the `# noqa: S324` comment.
**Range reader** (lines 634-649): refuses non-206 before reading body. Wrap each request in its own retry loop (RESEARCH Pitfall 7 / Code Example: separate retry counter from `max_requests`; catch `httpx.TransportError`; error messages carry no URL/file name). `error_code(exc)` (lines 115-118) returns only the class name: reuse that rule (R-27).
**Exceptions** (lines 107-112): small `RuntimeError` subclasses; Phase 6 adds `.code` (D-53).

### `tiff_header.py` (utility, transform; stdlib `struct` only)
**Analog:** `spike_gdc_download.py:161-228`. Copy `_tiff_layout` (II/MM, magic 42/43, BigTIFF 16-byte head) and `_describe` (read hdr -> IFD count -> entries -> tag 270 with `HHI4s`/`HHQ8s`, `MAX_IFD_ENTRIES`, `MAX_DESCRIPTION_BYTES` guards, returns None never raises):
```python
entry_fmt = order + ("HHQ8s" if big else "HHI4s")
inline_cap = 8 if big else 4
...
return value.rstrip(b"\x00").decode("utf-8", errors="replace")
```
Extend per D-16: also read tags 256/257/322/323/259 (RESEARCH C5: width/height/tile from IFD, not description), full `parse_aperio_description` (split on `|`, `key = value`, `Q=`, `Mirax`, `Date` mm/dd/yy). Spike's `parse_aperio_description` (140-158) is regex-only and returns just compression/mpp/app_mag; it is a starting point, not sufficient. Never persist the raw description (RESEARCH C6/Pitfall 11).

### `download.py` (service, streaming + file-I/O)
**Analog:** `spike_gdc_download.py:475-623` `download_role`, with `slide_paths` (393-404), `sidecar_payload` (370-382), `write_stream` (421), `_write_sidecar` (460).

**Path guard + part naming** (393-404): validate UUID/file name regexes, resolve-inside-root check, `final.with_name(final.name + ".part")`. Phase 6 replaces the ad-hoc check with `tcga_nsclc.validate_file_identity` + `cohort_io.ensure_within` (D-13a).
**Resume core** (lines 530-585): `Range: bytes=<part_len>-`; on 206 parse Content-Range and check `resume_offset_ok` and total == size; on 200 truncate and rewrite; `response.iter_raw(chunk_bytes)`; always `response.close()` in `finally`.
**Verify + publish** (lines 600-621):
```python
md5_ok = md5_equal(md5_file(part), task.md5)
content_md5_matches = None if content_md5 is None else md5_equal(content_md5, task.md5)
if md5_ok and size_ok and content_md5_matches is not False:
    os.replace(part, final)
    _write_sidecar(raw_root, task, release)
```
Additions the spike lacks (D-35): skip/adopt branches, 416-with-full-part -> verify, 3 MD5 restarts, retry backoff, fsync, disk guard, JSONL log, `ThreadPoolExecutor`. The spike's sidecar schema equals D-34; spike slides carry `downloader: "spike/1"` and must be accepted.
**Atomic JSON write** (678-683) for `.verified.json`: `tmp = path.with_name(path.name + f".tmp-{uuid...}")` then `os.replace`.

### `tcga_nsclc.py` (config/constants)
**Analog:** `spike_gdc_download.py:385-411`. `slide_ref_for` there returns `str(PurePosixPath("tcga_nsclc")/"slides"/id/name)`; Phase 6's version must re-validate first. Frozen-dataclass style: follow `PatchExtractionConfig` / `PatchDefinition` conventions in `imaging/patch_extraction.py` (`DEFAULT_MPP_TOLERANCE = 0.05` at line 41). Imports stdlib only; `TaskConfig` for typing only (under `TYPE_CHECKING`) so `httpx`/`openslide` stay out of `sys.modules` (D-01).
`patient_key` is not reimplemented; use `wsi_ai.tasks.labels.patient_key(task_id, patient_id)` (labels.py:48-58, returns `pat_` + 16 hex).

### `cohort_io.py` (utility, file-I/O)
**Analog:** `spike_gdc_download.py:678-686` (`_write_json_atomic`, tmp + `os.replace`). Differences: canonical JSON is `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":"))+"\n"` with no `indent` (D-06); CSV via `csv.writer(lineterminator="\n")`; YAML via `yaml.safe_dump(doc, sort_keys=False, allow_unicode=False, default_flow_style=False, width=10**6)` (RESEARCH Pattern 3; ASCII-only because `task_config.py:247` uses locale `read_text()`).
`render_outputs()` returns `dict[str, bytes]`; `draw` writes, `verify` byte-compares.

### `selection.py` / `institutions.py` / `replacement.py`
No analog (pure deterministic algorithms; hash-rank per D-21). Use the real Phase 5 API as the **test oracle**, not as an implementation base: `wsi_ai.tasks.splits` `site_preserved_kfold` (splits.py:895), `make_cv_split`, `SITE_CV_5X3` (397-405), `make_split(SplitConfig(strategy="predefined"))` (RESEARCH Pattern 4).

### `slide_qc.py` (service, file-I/O + transform)
**Analog:** `experiments/prepare_features.py:70-110`. Core pattern:
```python
osr = openslide.OpenSlide(str(slide_path))
try:
    width, height = osr.dimensions
    downsamples = [float(d) for d in osr.level_downsamples]
    mpp_x = _float(osr.properties.get(openslide.PROPERTY_NAME_MPP_X))
    thumb = read_thumbnail(osr, tissue_cfg.thumbnail_max_dimension)
finally:
    osr.close()
mask = detect_tissue(thumb, width, height, tissue_cfg)
resolution = resolve_level0_footprint(patch_cfg, mpp_x, mpp_y, downsamples)
grid = generate_patch_grid(PatchGridConfig(extraction=patch_cfg), width, height, downsamples,
                           slide_mpp_x=mpp_x, slide_mpp_y=mpp_y, tissue_mask=mask)
```
Helpers: `imaging/tissue_detection.py:122` `detect_tissue`, `:287` `read_thumbnail`. Exception mapping (RESEARCH C7): `MppOutOfToleranceError` (patch_extraction.py:163) -> `X_QC_MPP_RANGE`; `PatchCountLimitError` (:184, has `limit_name`) -> `X_QC_GRID_CAP`; `openslide.OpenSlideError` -> `X_QC_OPEN`. `open_slide=openslide.OpenSlide` is an injectable parameter (D-41). Use `PATCH_DEFINITION` constants, never re-declare 0.5/256/0.05/0.1 (D-30). Append per-slide records to a JSONL as they finish (Pitfall 12).

### `privacy.py` (utility, regex scan, stdlib `re` only)
**Analog:** `src/ai/wsi_ai/runtime/paths.py:255-296`: `PathLeakError` + recursive walker reporting a JSON-pointer, never the offending value:
```python
def walk(node, pointer):
    if isinstance(node, str):
        if is_absolute_path_string(node):
            raise PathLeakError(f"{where}: absolute path at {pointer or '(root)'}")
    elif isinstance(node, dict):
        for key, value in node.items(): ...
            walk(value, f"{pointer}/{_pointer_token(key)}")
```
Copy that walk structure (keys and values, `_pointer_token` escaping) for `scan_public_payload` / `scan_committed_json` (return list of findings, no values) and `assert_*_clean` wrappers. Reuse `is_absolute_path_string` via parity test (do not import `runtime.paths` if it would pull anything heavy; it is stdlib-only and verified by `test_paths_module_stdlib_only`). Second analog: `experiments/spikes/spikelib.py` `sanitize` (84-115, 640) for host/user-name/`file://`/`.part` checks; add the parity test (RESEARCH XR-09 item 2). Regex corrections C4: lookarounds `(?<![A-Za-z0-9])` for barcode/UUID, POSIX segments `[A-Za-z0-9._~@%+-]+`.

### `slide_identity.py::public_display_name` and `slide_registry.py` (DATA-06)
**Analog:** same files. `slide_identity.py` is 39 lines, stdlib only, has `compute_slide_id(relative_path)` and `SLIDE_ID_PATTERN`; add `public_display_name(relative_path, slide_id)` there (it may import `wsi_ai.privacy`). Change the single leak site in `src/backend/app/services/slide_registry.py:125`:
```python
display_name=path.stem,   # -> public_display_name(rel, slide_id)
```
(`rel` and `slide_id` are already computed at lines 121-122 of `_make_record`.) `display_name` also feeds `slide_manager.py:205` and `analysis_service.py:108`; those read `rec.display_name` so they inherit the fix. Sorting at registry line 91 uses `display_name.lower()`; check ordering after redaction.

### CLIs: `experiments/datasets/tcga_nsclc/*.py`
**Analog 1:** `experiments/prepare_features.py:86-` (`main(argv: list[str] | None = None) -> int`, argparse, `print(..., file=sys.stderr); return 2` for config errors, `sys.exit(main())` at bottom).
**Analog 2 (subcommands):** `spike_gdc_download.py:1272-1305`:
```python
def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
...
def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "select": return cmd_select(args)
...
if __name__ == "__main__":
    sys.exit(main())
```
**Analog 3 (paths + exit 2):** `runtime/paths.py:318-350`: catch `PathConfigError` -> `print(str(exc), file=sys.stderr); return 2`; print summary via `resolved_paths_summary(**paths)` (line 293; absolute strings, stdout only, never hashed). Defaults: `paths.raw_data_dir()` (not `data_root()`), `paths.repo_root()`.
Exit codes: shared table D-54 (CONTEXT lines 334-344); do not use 4-8.

### Task YAML (generated)
**Analog:** `experiments/configs/task_template.yaml` for key set; loader contract `src/ai/wsi_ai/tasks/task_config.py:120-151`: known keys `task_id, task_name, label_mapping, num_classes, prediction_unit, grouping, grouping_justification, dataset_manifest, label_source, description, model_id, extra`; every other top-level key (e.g. `dataset`, `label_provenance`) flows into `TaskConfig.extra`. `task_name` is required (task_config.py:96-98).

### Tests
**`fake_gdc_server.py`:** analog `src/ai/tests/fake_ollama.py` (stdlib `ThreadingHTTPServer`, `Handler.log_message` silenced, `do_GET/do_POST`, `_send(status, payload)` with Content-Length, `requests` list recorded under a lock, `Self` context manager). Extend: `Range` 206 with `Content-Range` lacking `bytes `, `Content-MD5`, 416 JSON, HEAD -> 400, fault injection, unsorted `/manifest` TSV without trailing newline (RESEARCH Pattern 6).
**Torch-free import test (D-01):** `src/ai/tests/test_runtime_paths.py:253-262`:
```python
code = ("import sys, wsi_ai.runtime.paths; "
        "assert 'numpy' not in sys.modules and 'torch' not in sys.modules, 'heavy import'")
result = subprocess.run([sys.executable, "-c", code], env=_probe_env(), capture_output=True, text=True, timeout=60)
assert result.returncode == 0, result.stderr
```
Phase 6 version asserts `torch, timm, qdrant_client, transformers, weasyprint` absent for every module, and `httpx`, `openslide` also absent after `import wsi_ai.privacy, wsi_ai.datasets.tcga_nsclc`. Same pattern: `test_filelock_module_stdlib_only` (test_filelock.py:137).
**CLI tests:** `experiments/tests/test_gpu_lease_cli.py:23-45`: `EXPERIMENTS`/`REPO` from `__file__`, `_env()` prepends `WSI_AI_SRC` to `PYTHONPATH`, `run_script(script, *args)` via `subprocess.run([sys.executable, str(EXPERIMENTS/script), ...], capture_output=True, text=True, timeout=300, env=_env())`. Always pass `--data-dir <tmp>/raw --config-out <tmp>/... --sums-out <tmp>/...` or set `WSI_DATA_DIR` (D-08).
**conftest modify:** `experiments/tests/conftest.py:15-23` loop `for _path in (_EXPERIMENTS, _EXPERIMENTS / "spikes"): ... sys.path.insert(0, ...)`; append `_EXPERIMENTS.parent / "src/ai/tests"` computed from `__file__`.
**Synthetic slides:** `src/backend/tests/conftest.py:22-48` `make_pyramidal_tiff` (tifffile, uncompressed, `tile=(256,256)`, `subfiletype=1` for sublevels) and `make_corrupt_svs`; Aperio-description variant per RESEARCH Pattern 7 (`metadata=None`, `description=DESC`). `src/ai/tests/conftest.py:1-30` shows the "Everything here is SYNTHETIC" docstring convention to repeat in `gdc_fixtures.py`.
**Backend leak test (D-50):** use `app.openapi()["paths"]` (not `app.routes`), fixtures `data_dir` (backend conftest line 52-57), assert `/api/slides/{slide_id}` is present.

## Shared Patterns

### Error codes carry no identifiers
**Source:** `spike_gdc_download.py:115-118` `error_code(exc)` returns `type(exc).__name__`; `runtime/paths.py:270-290` messages use JSON pointers, never values.
**Apply to:** all `datasets/*` exceptions, CLI stderr, JSONL logs (file_id only, never file name), `qc_detail`.

### Atomic publish
**Source:** `spike_gdc_download.py:678-683` and `:611-613` (`tmp` + `os.replace`).
**Apply to:** `download.py`, `cohort_io` writers (`draw` output), sidecars, `freeze`.

### Path safety / env policy
**Source:** `runtime/paths.py:73-90` `_env_dir` (absolute-only, `PathConfigError`), `:96-110` `repo_root` derived from `__file__` (never CWD, R-25), spike `slide_paths` (393-404).
**Apply to:** every CLI default, `cohort_io.ensure_within`, `download_one`, `slide_qc`, `prune`.

### Stdlib-only import discipline
**Source:** `src/ai/wsi_ai/__init__.py` docstring; `test_paths_module_stdlib_only`.
**Apply to:** all `wsi_ai.datasets.*` and `wsi_ai.privacy` (per-module allowed imports in D-01).

### Determinism
**Source:** `spike_gdc_download.py:683` `json.dumps(..., sort_keys=True)`; RESEARCH Pattern 2, Pitfall 13 (`-0.0`, unsorted `/manifest`, no timestamps, no `Content-Disposition`).
**Apply to:** every hashed artifact; `verify` byte-compare.

### Identifier confinement (D-57)
**Source:** `labels.py:48-58` `patient_key`; `slide_identity.compute_slide_id` (23-29).
**Apply to:** CLI stdout, summary JSON, YAML, `SHA256SUMS.v1`, `public_dataset_summary`: use `slide_id` / `patient_key` only.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `datasets/selection.py` | service | batch | Hash-rank allocation/test/fold algorithm is new; validate against Phase 5 `site_preserved_kfold`/`make_cv_split` |
| `datasets/institutions.py` | utility | transform | No normalisation code exists; follow D-14/D-15 and RESEARCH C9 |
| `datasets/replacement.py` | service | batch | New; stdlib only, consumes `SelectionResult` |
| `SHA256SUMS.v1` writer/`verify` | utility | file-I/O | No `sha256sum -c` style artifact exists; use `hashlib.sha256` + relative-path rule D-33 |
| Contact sheet (`slide_qc`) | utility | image output | No Pillow montage in the repo; use `read_thumbnail` + Pillow per D-44 |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/**`, `src/ai/tests`, `src/backend/app/services`, `src/backend/tests/conftest.py`, `experiments/**` (git-tracked files listed with `git ls-files`)
**Files read:** prepare_features.py (section), spike_gdc_download.py (lines 100-230, 358-652, 678-686, 1272-1305), slide_identity.py, runtime/paths.py (sections), fake_ollama.py (head), slide_registry.py (sections), experiments/tests/conftest.py, test_gpu_lease_cli.py (head), test_runtime_paths.py (sections), CONTEXT lines 1-260 plus decision index, RESEARCH lines 1-374
**Not read:** CONTEXT D-41..D-58 full text and RESEARCH lines 375-499; planner should read CONTEXT D-41..D-48 (QC) and D-56 (privacy patterns) directly
**Pattern extraction date:** 2026-10-12
