# Phase 6: TCGA-NSCLC cohort acquisition & QC - Research

**Researched:** 2026-10-12
**Domain:** GDC open-access metadata freeze, deterministic site-balanced cohort draw, resumable HTTP-Range download with MD5, TIFF/Aperio header probe, OpenSlide QC, public-payload privacy scanning (torch-free `wsi_ai.datasets` + `wsi_ai.privacy` + four `experiments/datasets/tcga_nsclc/` CLIs)
**Confidence:** HIGH for external API behaviour and in-repo contracts (probed live / read this session); MEDIUM for throughput and for the real draw after the magnification stage (not measurable until the user runs the probe/download)

<user_constraints>
## User Constraints (from CONTEXT.md)

`06-CONTEXT.md` is the single binding source. Its `<decisions>` section (D-01..D-58, sections A-L) is **locked in full** and is not re-copied here, to avoid a second copy drifting. The planner MUST read it. Index of the locked decisions (titles only):

| Section | Decisions |
|---|---|
| A. Package, CLIs, deps | D-01 package layout + allowed imports (torch-free; `datasets/__init__.py` imports nothing), D-02 four argparse CLIs, no `--root`, canonical-layout guard, D-03 httpx dependency (idempotent), D-04 paths/ignores |
| B. Metadata freeze | D-05 `GdcClient`, D-06 `freeze` (+ `--expect-release`/`--accept-release`), D-07 offline after freeze (`load_frozen_metadata`), D-08 synthetic guard |
| C. Label rule/exclusions | D-09 label from `project_id` + morphology allowlist, D-10 `Reason` codes, D-11 annotations fail-closed, D-12 one slide per patient, D-13 `frame`, D-13a safe identifiers / `ensure_within` |
| D. Institutions | D-14 normalisation, D-15 `site_id` slug |
| E. Header probe / policy | D-16 `tiff_header`, D-17 `probe_remote_header`, D-18 `probe_headers run|finalize`, D-19 `--mag-policy auto|balance|40x_only` |
| F. Draw | D-20..D-26 (hash-rank order, `draw_selection`, reserve, site-disjoint test, fold column = repeat 0 only, invariants) |
| G. Artifacts | D-27..D-33 (selection/label CSV, other manifests, `SelectionConfig`, task YAML, `public_dataset_summary`, determinism + `verify`) |
| H. Downloader | D-34..D-40 |
| I. QC | D-41..D-48 |
| J. DATA-06 | D-49 `public_display_name`, D-50 all-GET-routes leak test, D-51 texts, D-52 docs |
| K. Errors/exit codes | D-53, D-54 (shared 07 D-05 table; 4-8 never used), D-55 |
| L. Cross-phase | D-56 `wsi_ai.privacy` + R-43 artifact policy, D-57 identifier confinement, D-58 handoffs |

### Claude's Discretion (verbatim)
- Helper decomposition, private dataclass names beyond those locked above, progress printing.
- The synthetic GDC fixture generator (`src/ai/tests/gdc_fixtures.py`, uuid5 IDs, `TCGA-Z*` barcodes, deliberately swapped TSS codes, plus a few deliberately unsafe `file_name`/`file_id` rows for D-13a) and the stdlib fake GDC HTTP server (in-thread in the test process). **Locked:** one generator, importable by both suites. It is pure stdlib with no pytest import at module level. A new `experiments/tests/conftest.py` inserts `Path(__file__).resolve().parents[2] / "src/ai/tests"` into `sys.path` (R-25: repo root from `__file__`, never the CWD), so `experiments/tests/fake_gdc_server.py` imports `gdc_fixtures` directly; there is no copy.
- Probe chunking within the D-17 caps; the YAML emitter (template vs `safe_dump(sort_keys=False)`), as long as `verify` is byte-stable.
- Contact-sheet layout within D-44; a memory guard for huge thumbnail levels; an optional human-readable `frame_summary.md`.

### Deferred Ideas (OUT OF SCOPE, verbatim from CONTEXT `<deferred>`)
| Item | Owner |
|---|---|
| Cohort Phase 2 manifests + resnet caches, 10-slide pilot, CV repeats 1-2 and `cv_split_v1.json`, `cohort_batch`, site/scanner probes, calibration | Phase 7 (BAS-01..04) |
| ConvNeXtV2/Swin cohort caches | Phase 8 (ENC-05) |
| One-time test evaluation and stratified test metrics | Phase 16 (EVV) |
| Rendering `public_dataset_summary` / `class_display_names` in the model card and "About data" (texts from the R-39 constants, not copied); VI class-name review | Phase 7 (model card), Phase 10 (XAI-04, "About data", R-39), Phase 15 (UI-05) |
| Rendering `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` from the constants in the PDF provenance appendix **and** a footer data line, checked by RPT-03 `pdftotext`. This completes DATA-06 | Phase 15 (RPT-01..03, R-39) |
| Adopting D-58 (fold contract, `add-failure` path, privacy scanner, patch-definition equality, spike-slide window) in their own CONTEXT/PLAN files | Phases 4, 7, 10, 13, 15 planners |
| `task_id` note: GENERATION-SAFETY 5.1's `tcga_nsclc_luad_lusc_v1` must read `tcga_nsclc_luad_lusc` | Phase 13 |
| Registry live refresh for nested dirs (`slide_registry.py:69-70`); `file_size_bytes` quasi-identifier. Both are tracked in `docs/TODO.md` by 06-03 task 6 | Phase 18 hardening / v2 DMU-02 |
| Pointing Phase 4's `experiments/spikes` benchmark `sanitize()` at `wsi_ai.privacy` (it predates the module) | Optional, Phase 18 hardening |
| ~300-patient cohort; CPTAC external test; FFPE Normal class; patient-level prediction; upload/dataset UI | v2 (V2-03, V2-02, V2-07, V2-10, DMU-01..03) |
| Pen-ink hue filter; stain-normalisation experiments; automated `gdc-client` fallback | Backlog (not planned) |
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| DATA-01 | `wsi_ai.datasets.gdc` client + selection builder freeze DR46 metadata with sha256; label rule; `X_*` exclusions; institution -> `site_id` | Live DR46 probe: exact response shapes, 1,053 files / 956 cases / 626 annotations, 163 KB `/manifest`; **three CONTEXT premises corrected** (slide cardinality, annotation spellings, filename prefix) - see "Corrections" |
| DATA-02 | Deterministic within-institution balanced draw, site-disjoint test, site-preserved folds, outputs accepted by existing loaders | Simulation of D-22..D-25 on the live metadata through the real Phase 5 `site_preserved_kfold`, `make_cv_split(SITE_CV_5X3)` and `make_split(predefined)`: all pass (see Pattern 4) |
| DATA-03 | Range-read header probe (MPP, AppMag, scanner, date, compression); magnification policy | Real header layout read from the two local spike slides; GDC connection-reset behaviour; port source `spike_gdc_download.py` |
| DATA-04 | Resumable idempotent downloader (Range, MD5, atomic publish, sidecar, disk guard, JSONL log) | Verified GDC 206/416/Content-MD5 semantics, measured throughput, ntfs3 filesystem probe, spike adoption path |
| DATA-05 | OpenSlide QC, contact sheet, confounder tables, reserve replacement | OpenSlide property behaviour (real + synthetic fixture), Phase 4 exception types and their mapping to `X_QC_*` |
| DATA-06 | Acknowledgement constants + docs; no barcode/UUID/file name/path through any API; `wsi_ai.privacy` scan | Live leak prototype against the current backend; FastAPI route-enumeration blind spot; PATH_LIKE false-positive/negative findings |
</phase_requirements>

## Summary

The CONTEXT is internally consistent and its architecture is sound; this research confirms it against the live GDC API (still Data Release 46.0 today), the executed Phase 4/5 code, and a prototype of the key algorithms run on the real DR46 metadata. A throwaway simulation of D-22..D-25 on the live frame reproduces the CONTEXT expectations exactly: 39 institutions, 28 dual-class, 75 pairs from 28 sites (IGC 4+4, 20 sites at 3+3, 4 at 2+2, 3 at 1+1), a 5-site / 30-patient site-disjoint test set, and five folds of 24 patients; the result loads through the existing `load_labeled_dataset`, `site_preserved_kfold`, `make_cv_split(SITE_CV_5X3)` (all three repeats, tolerances included) and `make_split(predefined)` (96/24/30). [VERIFIED: simulation in session scratchpad, not committed]

However, reading the real payloads exposes **six places where the CONTEXT text would fail or mislead on real data**, each a refinement of a locked decision's mechanics rather than a new decision (details under "Corrections to CONTEXT premises"): (1) a GDC file hit lists *every DX slide of the sample*, so D-10's "!= 1 slide per file -> `X_META_INCOMPLETE`" would wrongly drop 126 of 1,053 files; (2) the real annotation spellings differ from D-11's list for three categories (and "unacceptable" contains "acceptable"); (3) `file_name.startswith(slide_submitter_id)` matches DX10 with DX1; (4) D-50's "enumerate `app.routes`" sees only 4 doc routes on this FastAPI; (5) D-56's `PATH_LIKE` as worded false-positives on the real DZI XML and `\b` anchors miss underscore-prefixed barcodes; (6) the real Aperio `ImageDescription` carries `Filename`, `Title` and a `User` UUID, so no raw description may ever be persisted. Plus several operational facts the planner must price in: GDC `/data` resets roughly a third of tiny Range requests, measured per-stream throughput is 0.5-1.4 MB/s (127 GB is a 1-3 day job, not "hours"), and `src/ai/tests` + `experiments/tests/conftest.py` already exist.

XR-09 / R-43 is reconciled in the planning artifacts and the Phase 4 side is already implemented; Phase 6 must now build `wsi_ai.privacy`, the shape fixture and the named tests. Two additions beyond the CONTEXT's test list are recommended (all existing committed benchmark JSON must pass the committed profile; Phase 4's `spikelib.sanitize` is a second scanner with checks `privacy.py` lacks).

**Primary recommendation:** Build exactly as CONTEXT specifies, port the Phase 4 spike's tested TIFF-walk / Content-Range / resume code instead of re-deriving it, and encode the 6 corrections + the extra tests in "Validation Architecture" as explicit tasks in 06-01..06-03 before any real-data step.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| GDC metadata freeze, selection draw, label/YAML writers | Library (`wsi_ai.datasets`, torch-free) | CLI wrapper (`build_selection.py`) | One implementation in `wsi_ai`; CLIs only parse argv (AGENTS.md "One implementation") |
| Header probe, downloader | Library (`header_probe`, `download`) | CLI (`probe_headers.py`, `download.py`) run by the user | Long-running network I/O never runs inside FastAPI or at app start (REQUIREMENTS DATA-04) |
| Slide QC, contact sheet, confounders, replacement | Library (`slide_qc`, `replacement`) | CLI (`qc_slides.py`) | OpenSlide-owning batch work; API process never opens cohort slides in bulk |
| Display-name redaction (DATA-06 API part) | API / Backend (`slide_registry` via `wsi_ai.slide_identity.public_display_name`) | Library | The leak is the `display_name=path.stem` field served by `/api/slides` (verified below) |
| Leak scanning (`wsi_ai.privacy`) | Library (stdlib `re`) | Tests; later Phases 7/10/13/14/15/16 | Imported by the API process, so it must stay torch/httpx/openslide-free |
| Raw metadata, manifests, labels, QC, slides, quarantine, logs | Local disk `data/raw/tcga_nsclc/**` (git-ignored) | - | Only tree allowed to hold barcodes/UUIDs/file names (D-57, R-27) |
| Committed outputs (task YAML, `SHA256SUMS.v1`, docs, ADR) | Git | - | No barcode/UUID/file name; repo-relative paths only (D-33, D-57) |
| Acknowledgement text | Single constant module (`tcga_nsclc.py`) | Phases 10/15 render by import | R-39 single source |

## Standard Stack

### Core (all pre-installed in `src/backend/.venv`; Phase 6 installs nothing)
| Library | Version (verified) | Purpose | Why Standard |
|---------|---------|---------|--------------|
| httpx | 0.28.1 | GDC client, Range reads, streamed download | Already used by the Phase 4 spike; `MockTransport` for unit tests; declared only in backend `[dev]` today, so D-03 adds `"httpx>=0.27,<1"` to `src/ai/pyproject.toml` core deps [VERIFIED: `src/backend/pyproject.toml:30` `"httpx>=0.27",`; `src/ai/pyproject.toml` `dependencies` has no httpx] |
| PyYAML | 6.0.3 | Task YAML writer/reader | Already a wsi-ai core dependency |
| openslide-python / libopenslide | 1.4.6 / 3.4.1 | QC open, properties, thumbnail | Project's slide stack (AGENTS.md) |
| Pillow | 12.3.0 | Contact-sheet PNGs | Core dep |
| NumPy | 2.5.3 | Thumbnail/tissue arrays | Core dep |
| stdlib | Python 3.12.3 | `hashlib` (md5/sha256), `struct` (TIFF), `csv`, `http.server` (fake GDC), `concurrent.futures`, `os.replace` | No dependency needed |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| tifffile | 2026.9.15 (wsi-ai `dev`) | Synthetic TIFF fixtures | Tests only. **No `imagecodecs` installed**: `compression="jpeg"` raises `KeyError ... requires the 'imagecodecs' package`; use uncompressed tiles |
| pytest | 9.1.1 | All three suites | existing |
| FastAPI / Starlette | 0.141.1 / 1.6.0 | D-50 leak test target | see Pitfall 9 |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Own Range downloader | `gdc-client` 2.3 | Documented fallback only (D-03): not on PyPI, partial-file naming unverified, no JSONL/atomic-publish control |
| `POST /data` bulk tar | - | Not resumable per file (DATASET 5.1); rejected |

**Installation:** none. The only edit is the idempotent `httpx` line in `src/ai/pyproject.toml` (D-03).

**Version verification:** `importlib.metadata.version(...)` inside `src/backend/.venv` (Python 3.12.3), 2026-10-12: httpx 0.28.1, tifffile 2026.9.15, Pillow 12.3.0, openslide-python 1.4.6, PyYAML 6.0.3, numpy 2.5.3, pytest 9.1.1, pydantic 2.13.5; `openslide.__library_version__` = 3.4.1. [VERIFIED: venv probe]

## Package Legitimacy Audit

No package is newly introduced. `gsd-tools query package-legitimacy check --ecosystem pypi` was run for the five packages the phase uses:

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| httpx | PyPI | years (latest 2024-12-06) | not reported by checker | github.com/encode/httpx | SUS (`unknown-downloads` only) | Pre-existing: installed, used by the Phase 4 spike and backend `[dev]`; the checker cannot read PyPI download counts, so every PyPI package scores SUS. Phase 6 only promotes it to a wsi-ai runtime dependency. No `postinstall` signal. |
| PyYAML | PyPI | years | not reported | pyyaml.org | SUS (`unknown-downloads`) | Pre-existing wsi-ai core dep |
| Pillow | PyPI | years | not reported | github.com/python-pillow/Pillow | SUS (`unknown-downloads`) | Pre-existing core dep |
| openslide-python | PyPI | years (latest 2026-06-08) | not reported | not captured | SUS (`unknown-downloads`) | Pre-existing core dep, project's slide stack |
| tifffile | PyPI | years (latest 2026-09-21) | not reported | cgohlke.com | SUS (`too-new`, `unknown-downloads`) | Pre-existing wsi-ai `dev` dep; newest release is recent, already installed |

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** all five, solely on checker artefacts (no PyPI download data; one "too new" for an already-installed `dev` package). Nothing is installed by this phase, so no `checkpoint:human-verify` install task is required; the planner should still let the user eyeball the single `pyproject.toml` diff (D-03).

## Architecture Patterns

### System Architecture Diagram

```
 GDC API (https://api.gdc.cancer.gov)                      user's disk (data/raw/tcga_nsclc/**)
 /status /projects /files /cases /annotations /manifest         |
        |  POST, size>=total, Accept-Encoding: identity         |
        v                                                       |
 [build_selection freeze] --canonical JSON + freeze_v1.json (sha256) --> metadata/
        |                                                       |
        v   (offline from here: load_frozen_metadata re-hashes) |
 [frame]  per file: resolve slide BY FILE-NAME -> label(project_id) -> X_* rules ->
          annotations -> one DX slide/patient -> keep dual-class institutions ----> manifest/frame_v1.csv
        |
        v                       GDC /data/{id} Range 0..64KiB x<=4, per-request retry
 [probe_headers run] ---------------------------------------------> qc/headers.jsonl --finalize--> qc/headers_v1.jsonl
        |                                                                     (parsed fields only, never raw description)
        v
 [draw --mag-policy auto]  hash-rank units -> alloc/top-up/trim -> reserve -> site-disjoint test
        |                  -> fold column (repeat 0) -> invariants -> render_outputs() in memory
        +--> manifest/{selection,reserve,exclusions,replacements}_v1.csv, summary_v1.json
        +--> labels/tcga_nsclc_luad_lusc_v1.csv   (git-ignored)
        +--> experiments/configs/tcga_nsclc_luad_lusc.yaml + SHA256SUMS.v1   (committed, no identifiers)
        |
        v                       GDC /data/{id}  (Range resume, 206, MD5 vs manifest + Content-MD5)
 [download fetch] -> slides/<id>/<name>.part --os.replace--> <name>  + .verified.json + _logs/download.jsonl
        |
        v
 [qc_slides run] OpenSlide open -> props -> thumbnail -> tissue -> grid estimate -> qc/slides_qc.csv
        |  contact sheet (blinded, slide_id order) -> manual_review.csv (human)
        +--> qc/qc_failures.csv --> [draw --qc-failures] reserve replacement --> fetch --> qc ... --> finalize --> verify
 verify: re-render everything in memory from frozen metadata + headers + failures; byte-compare; exit 0 / 3
```

### Recommended Project Structure (as locked by CONTEXT; additions marked +)
```
src/ai/wsi_ai/privacy.py                      # stdlib re only
src/ai/wsi_ai/datasets/{__init__,gdc,header_probe,tiff_header,institutions,tcga_nsclc,selection,cohort_io,download,replacement,slide_qc}.py
experiments/datasets/tcga_nsclc/{build_selection,probe_headers,download,qc_slides}.py + SHA256SUMS.v1
src/ai/tests/{gdc_fixtures.py, fake_gdc_server.py (+ recommended here, next to fake_ollama.py), fixtures/committed_artifact_shapes.py, test_*.py}
experiments/tests/{conftest.py (EXISTS: modify), test_tcga_nsclc_*_cli.py}
```

### Pattern 1: Resolve the slide of a GDC file by file name (not by cardinality)
**What:** In a files-endpoint hit, `cases[0].samples[0].portions[*].slides[*]` lists every DX slide of that sample, not only the slide this file holds. The file's slide is the unique entry whose `submitter_id + "."` is a prefix of `file_name`.
**Evidence (live DR46, 1,053 files):** 927 files list 1 slide; 126 list 2-10 (e.g. 22 list 2, 21 list 7). Every file has exactly 1 sample and exactly 1 matching slide, except that a plain `startswith(submitter_id)` matches two slides in one file (DX1 and DX10). [VERIFIED: live GDC `/files`, 2026-10-12]
```python
# Source: derived from live payload inspection (session scratchpad)
def resolve_slide(file_name: str, case: dict) -> str | None:
    slides = [s["submitter_id"] for smp in case["samples"] for p in smp["portions"] for s in p["slides"]]
    hits = [s for s in slides if file_name.startswith(s + ".")]   # "." stops DX1 matching DX10
    return hits[0] if len(hits) == 1 else None                      # else X_META_INCOMPLETE
```
`X_META_INCOMPLETE` then means: not exactly one case, not exactly one sample, or zero/several name-matching slides (not "!= 1 portion/slide").

### Pattern 2: One canonical byte writer for everything hashed
`csv.writer(lineterminator="\n")` (D-33), UTF-8 no BOM, sorted rows, `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":")) + "\n"`. The GDC `/manifest` body is unordered and has no trailing newline (verified), so re-serialise it sorted by `id` and add the newline before hashing. Normalise `-0.0` (e.g. `round(x, 6) + 0.0`) before `repr`.

### Pattern 3: Task YAML emitter
`yaml.safe_dump(doc, sort_keys=False, allow_unicode=False, default_flow_style=False, width=10**6)`. Verified: output is ASCII-only, round-trips, and quotes `'46.0'` (an unquoted `46.0` would load as float) and the key `'no'`. ASCII-only matters because `load_task_config` calls `path.read_text()` with the locale encoding [VERIFIED: `src/ai/wsi_ai/tasks/task_config.py:247` `    text = path.read_text()`], and the YAML carries Vietnamese `class_display_names` and the en dash in `GDC_CITATION`. Quote `release_date` (unquoted `2026-08-10` loads as `datetime.date`; `_json_safe` converts it, but a string is safer).

### Pattern 4: Acceptance oracle for DATA-02 (use the real Phase 5 API)
The cohort must satisfy the Phase 5 CV tolerances that Phase 7 will enforce [VERIFIED: `src/ai/wsi_ai/tasks/splits.py:397-405`: `SITE_CV_5X3 = CVConfig(` ... `fold_columns=("fold", None, None),` ... `fold_class_balance_tolerance=2,` `fold_size_tolerance=0.25,`]. `make_cv_split` raises `CVSplitError` on a violation, so a builder that only asserts D-25's weaker bound could pass Phase 6 and fail Phase 7. Add to `test_datasets_label_csv_loaders.py`:
```python
from wsi_ai.tasks.splits import SITE_CV_5X3, make_cv_split, site_preserved_kfold, make_split, SplitConfig
ds = load_labeled_dataset(label_csv, task, data_dir=data_dir)           # grouping: patient
assert [len(f.val) for f in site_preserved_kfold(ds)] == [...]           # fold column, repeat 0
cv = make_cv_split(ds, SITE_CV_5X3)                                       # repeats 1-2 are assigned (seed 1338/1339)
make_split(ds, SplitConfig(strategy="predefined"))                        # split column
```
Simulated on live DR46 (no magnification stage): site_preserved_kfold -> `[24,24,24,24,24]`; `make_cv_split` OK for all 3 repeats, no warnings; predefined -> train 96 / val 24 / test 30. [VERIFIED: simulation]

### Pattern 5: Range reads and resume (port, do not re-derive)
`experiments/spikes/spike_gdc_download.py` (Phase 4, REAL-VERIFIED) already contains: `parse_content_range` (same regex as D-36), `_tiff_layout`/`_describe`/`probe_image_description` (4-read walk, classic + BigTIFF), `download_role` (resume with `Range: bytes=<len>-`, 206 + adjacent Content-Range, 200 -> truncate, `iter_raw`, MD5 + Content-MD5, `os.replace`), `make_range_reader` (refuses non-206), the sidecar writer. Port into `tiff_header.py` / `header_probe.py` / `download.py` with the D-13a guards, the per-request retry (Pitfall 7) and the D-35 `416`/adopt branches that the spike lacks. The spike's sidecar schema (`gdc_file_id,file_name,md5,size,gdc_data_release,verified_at,downloader:"spike/1"`) already equals D-34 [VERIFIED: the two local `.verified.json` files].

### Pattern 6: Streaming test doubles
- `httpx.MockTransport` handlers returning `httpx.Response(206, content=bytes)` make `iter_raw()` raise `StreamConsumed`. Return `httpx.Response(206, stream=httpx.ByteStream(body), headers={...})` or an iterator/generator `content=`; a generator that raises `httpx.ReadError` mid-way simulates a dropped connection. `ReadError`, `ConnectError`, `RemoteProtocolError`, `ReadTimeout`, `ConnectTimeout` are all `httpx.TransportError` subclasses; `HTTPStatusError` is not. [VERIFIED: executed in venv]
- For the CLI/E2E tests use the in-thread stdlib server like `src/ai/tests/fake_ollama.py` (`ThreadingHTTPServer`, `log_message` silenced, requests recorded). It must implement: `Range: bytes=N-` -> 206 with `Content-Range: N-(size-1)/size` **without the `bytes ` prefix**, `Content-MD5` = whole-file md5, `Range` past the end -> 416 JSON `{"message":"unsatisfiable range"}`, `HEAD` -> 400, optional 200-ignoring-Range, 429/5xx and connection-reset fault injection, and `POST /manifest` returning an unsorted TSV with no trailing newline.

### Pattern 7: Synthetic Aperio slides for QC tests (resolves a CONTEXT "UNVERIFIED")
With tifffile, `description=` is overwritten by a JSON shape string unless `metadata=None`. With `metadata=None`, an uncompressed tiled TIFF whose first-IFD description starts with `Aperio Image Library ...|AppMag = 40|MPP = 0.25200|...` opens in OpenSlide 3.4.1 as vendor `aperio` with `openslide.mpp-x = 0.252`, `openslide.objective-power = 40`, `aperio.AppMag = 40`. A plain generic TIFF (even with TIFF resolution tags) yields `openslide.mpp-x = None` (the "no MPP" fixture). [VERIFIED: executed in venv]
```python
with tifffile.TiffWriter(out) as tif:      # uncompressed: imagecodecs is not installed
    tif.write(arr, photometric="rgb", tile=(256, 256), description=DESC, metadata=None)
    tif.write(arr[::4, ::4], photometric="rgb", tile=(256, 256), description=DESC2, metadata=None)
```
This lets `test_qc_*` cover mpp 0.2325/AppMag 20 (mismatch flag), mpp 0.5005 (20x), missing MPP, out-of-range MPP and real `openslide` property reads instead of mocking `open_slide`. Corrupt-file fixture: `make_corrupt_svs` (backend conftest).

### Anti-Patterns to Avoid
- Persisting, logging or echoing the raw `ImageDescription`, `openslide.comment`, `tiff.ImageDescription`, or any exception message from the probe/QC (Pitfall 11).
- Reading the label from the barcode TSS code or file name (D-09 already forbids it).
- Trusting `frame_v1.csv` / `selection_v1.csv` as inputs (D-22/D-33 already forbid it).
- CONTEXT line numbers: several have drifted (Pitfall 15); re-read before editing.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| MD5 / SHA-256 | custom hashing | `hashlib`, 8 MiB chunks (`md5_file`) | exists; GDC `md5sum`/`Content-MD5` are hex md5 |
| TSV parsing of `/manifest` | split on tabs | `csv.DictReader(delimiter="\t")` | header `id filename md5 size state`; verified 1,053 rows |
| YAML | string templating of user-visible text | `yaml.safe_dump` (Pattern 3) or a template that only inserts quoted scalars | float/bool/date coercion (`46.0`, `no`, `2026-08-10`) |
| Atomic publish | custom locking | `.part` + `os.replace` + sidecar written after | verified on this ntfs3 mount (rename, dir fsync, symlink ok) |
| Path safety | ad-hoc `".." in name` checks | D-13a `validate_file_identity` + `ensure_within` | remote strings become path components |
| TIFF IFD walk | tifffile on partial remote bytes | port spike `_describe` (stdlib `struct`) | tifffile needs a seekable file, and D-01 forbids it in this module |
| HTTP retry classification | per-call `except Exception` | catch `httpx.TransportError` (+ explicit 429/5xx) | one base class covers reset/timeout/protocol errors |
| Split logic | re-implement folds | Phase 5 `site_preserved_kfold` / `make_cv_split` as the *test oracle*; builder only assigns | one implementation |
| Patient pseudonym | local hash | `wsi_ai.tasks.labels.patient_key` | D-57; already implemented (`pat_` + 16 hex) |
| Path helper | local `repo_root()` | `wsi_ai.runtime.paths` | D-02; exists with the names CONTEXT assumes |

**Key insight:** every "deceptively simple" piece here (file->slide mapping, annotation names, ranges, YAML scalars, path-like scanning) failed on real data in at least one probe; the cure is reuse of verified code plus tests built from the real payload shapes.

## Corrections to CONTEXT premises (verified; carry into the plans)

| # | CONTEXT text | Finding | Encode as |
|---|---|---|---|
| C1 | D-10 `X_META_INCOMPLETE`: "!= 1 case, sample, portion or slide per file"; D-09 consistency `file_name.startswith(slide_submitter_id)` | 126/1,053 files list 2-10 slides/portions; plain `startswith` also matches DX10 for DX1 (1 file). Applying D-10 literally drops ~31 multi-slide patients | Pattern 1; tests `test_slide_resolved_by_filename_not_cardinality`, `test_dx1_does_not_match_dx10` (fixture with a 2-slide sample incl. DX1/DX10) |
| C2 | D-11 exact category names | Real DR46 spellings (below) differ in 3 of 17; D-11's name-list would raise `E_UNKNOWN_ANNOTATION_CATEGORY` for them, and a `contains` rule on "acceptable" matches "unacceptable" | Pre-seed the verified spellings (still signed off at task 9); match the full normalised string or `startswith(name + " ")`, never substring; test both |
| C3 | D-50 "enumerates every GET route in `app.routes`" | On FastAPI 0.141.1 / Starlette 1.6.0, `app.routes` = 4 doc `Route`s + 5 `_IncludedRouter` objects; `include_router` is not flattened | Enumerate via `app.openapi()["paths"]` (16 GET paths today) and assert the count/`/api/slides/{slide_id}` is present so the test cannot go blind |
| C4 | D-56 `PATH_LIKE` POSIX alternative; `\b` anchors on `TCGA_BARCODE`/`GDC_UUID` | Real DZI body `<Image ... xmlns="http://schemas.microsoft.com/deepzoom/2008"><Size Width="2048" Height="2048" /></Image>` still false-positives after URL removal when segments are `[^\s/]+` (`/></Image>`); `\b` does not fire after `_` so `slide_TCGA-..` and `x_<uuid>` are missed | Restrict POSIX segments to path-name characters (`[A-Za-z0-9._~@%+-]+`); use `(?<![A-Za-z0-9])`/`(?![A-Za-z0-9])` lookarounds for barcode/UUID (privacy.py does not exist yet, so this is additive from day one); tests `test_dzi_xml_passes_with_url_fields`, `test_barcode_after_underscore_is_flagged` |
| C5 | D-16/D-17 `width`,`height` from `parse_aperio_description` | Real description's first `WxH` is the *original* scan size (`42672x28012`) while OpenSlide level 0 and IFD tags 256/257 are `41831 x 27912` (ROI `[0,100 41831x27912]` also present) | `width/height/tile_*` from IFD tags 256/257/322/323; description dims only as `desc_*` or dropped; test `test_header_dims_come_from_ifd` |
| C6 | D-41/D-17 read `tiff.ImageDescription` | Real descriptions carry `Filename = <submitter local id>`, `Title`, `User = <uuid>`, `ImageID`, `Parmset` | Persist parsed fields only; `qc_detail`/errors carry codes, never text from the description; test that `headers_v1.jsonl` and `slides_qc.csv` contain none of the keys `Filename`, `Title`, `User` and pass `scan_public_payload` for UUID/barcode |
| C7 | D-10 `X_QC_GRID_CAP` "candidate cap reached (Phase 4 error)" | `PatchCountLimitError(limit_name: Literal["max_grid_patches","max_patch_count"])`, two different limits (candidates 200,000 vs accepted 100,000); `MppOutOfToleranceError` is a separate type | Map `MppOutOfToleranceError` -> `X_QC_MPP_RANGE`, `PatchCountLimitError` -> `X_QC_GRID_CAP` with `limit_name` in `qc_detail`; see MPP note below |
| C8 | Plan 06-01 "new `experiments/tests/conftest.py`" | The file exists (Phase 4: puts `experiments` and `experiments/spikes` on `sys.path`) | Modify it (append `src/ai/tests`); same for `.gitignore`/`labels.py`/`task_config.py` line refs |
| C9 | D-14 representative institution name; D-15 slug on the "canonical name" | Rule for choosing the display string among merged raw names is unspecified; slugs of 52 and 49 characters exist (> 48) | Define: alias target if present, else the lexicographically smallest raw string; truncate to 48 *then* strip trailing `_`; test with the two long names |

**Verified real annotation categories (DR46, 626 annotations, all `status: Approved`, `state: released`; classification in brackets):** `Item is noncanonical` (Notification; 432 portion + 1 case), `Prior malignancy` (98), `Synchronous malignancy` (21), `History of unacceptable prior treatment related to a prior/other malignancy` (20), `History of acceptable prior treatment related to a prior/other malignancy` (14), `Neoadjuvant therapy` (10), `Genotype mismatch` (**Redaction**, 7), `BCR Notification` (6 sample + 2 case + 1 portion), `Qualification metrics changed` (3), `Sample compromised` (2), `General` (Observation; 2 slide + 1 case), `Item may not meet study protocol` (Observation), `Case submitted is found to be a recurrence after submission`, `Molecular analysis outside specification`, `Tumor tissue origin incorrect` (Redaction), `Item does not meet study protocol`, `Duplicate case` (Redaction). Classifying with `startswith(name + " ")` on D-11's exclude/keep names (plus the long "Case submitted is found to be a recurrence after submission" = D-11's "Recurrence after submission") gives **47 excluded DX patients**, matching DATASET/R-09. [VERIFIED: live GDC `/annotations`, `/files`, `/cases`, 2026-10-12] `Item flagged DNU` and `Biospecimen identity unknown` do not occur in DR46 but stay in the exclude set for future releases. Do not request the `notes` field (free text) for the freeze.

**Verified DR46 expectations (simulation of D-09..D-13 on the live metadata; counts are files unless "patients"):** pool 1,053 files / 956 patients; `X_SAMPLE_TYPE` 1; `X_METASTASIS_MIMIC` 6 files (3 patients); `X_ANNOT` 47 patients; `X_EXTRA_SLIDE` 81; eligible patients before the site filter 906 (453 LUAD / 453 LUSC); 39 institutions, 28 dual-class; **frame 792 rows (425 LUAD / 367 LUSC)** (CONTEXT/DATASET "~794 / 427" is the pre-mimic figure). 42 raw institution names -> 40 keys with the D-14 rules -> 39 after the `Fox Chase` (LUAD 12) = `Fox Chase Cancer Center` (LUSC 18) alias (without it Fox Chase would be two single-class sites). **Decision for the task-9 sign-off:** `Ontario Institute for Cancer Research (OICR)/Ottawa` (3 LUAD / 1 LUSC) is not merged by the trailing-acronym rule; keeping it a separate site preserves the R-09 39/28 counts, merging it gives 38/27. 68 TSS codes; 26 raw names carry >1 code; 0 codes map to >1 name. [VERIFIED: live metadata]

**MPP note (C7):** D-10 `X_QC_MPP_RANGE` accepts [0.20,0.30] and [0.45,0.55], but Phase 4's tolerance accepts slides only up to `target/(1 - 0.05)` = 0.5263 [VERIFIED: `patch_extraction.py:41` `DEFAULT_MPP_TOLERANCE = 0.05`, `:43` `MAX_MPP_TOLERANCE = 0.10`; docstring "A slide with ``slide_mpp <= target / (1 - mpp_tolerance)`` is accepted"]. A 0.53-0.55 slide passes the header range and then raises `MppOutOfToleranceError` in the QC grid estimate. No DR46 slide is known in that gap (observed 20x MPPs 0.5005/0.5023), so keep the locked ranges, map the exception, and note the gap in the ADR.

## Runtime State Inventory

Not a rename/refactor/migration phase (greenfield data acquisition). One state fact the planner must carry: `data/raw/tcga_nsclc/slides/` already holds **two Phase 4 spike slides** (each with a `spike/1` `.verified.json`, one JPEG 40x, one J2K/MIRAX); they are discoverable by the registry and show the barcode as `display_name` until D-49 lands (STATE blocker, D-58). Their layout and sidecar already match D-34/D-35 (adoptable). None of the five categories (stored data, live service config, OS-registered state, secrets, build artifacts) holds a string that this phase renames.

## Common Pitfalls

### Pitfall 1: Dropping multi-slide patients (C1)
**What goes wrong:** the literal D-10 cardinality rule excludes every file of a patient with >1 DX slide. **Avoid:** Pattern 1. **Warning sign:** frame much smaller than 792 or `X_META_INCOMPLETE` count ~126.

### Pitfall 2: Annotation matching (C2)
**What goes wrong:** exact-name lookup fails on three long spellings; substring matching treats "History of unacceptable ..." as "acceptable" (keep) - an exclusion silently becomes a keep. **Avoid:** normalise (whitespace-collapse, casefold), compare the whole string or `startswith(name + " ")`; fail closed on anything else; unit-test the two history strings against each other.

### Pitfall 3: GDC pagination and listing order
`/files` returned `"sort": "None"` in `pagination` even when `sort: "file_id"` was sent; `/cases` and `/annotations` return `""`. Order is unspecified. **Avoid:** send `size >= total` (a single page: 1,053/956/626 fit in 2000), assert unique ids and `len == pagination.total`, sort client-side. Hits carry both `id` and `file_id`; keep one.

### Pitfall 4: `/manifest` is unsorted, newline-less
Verified: 1,053 ids in one POST -> 163,492 bytes, no trailing newline, order differs from the request, `state` = `validated` (files say `released`), md5/size/filename identical to the listing (0 mismatches). `Content-Disposition` carries a timestamp: never hash headers.

### Pitfall 5: Range edge cases (GDC-specific, undocumented upstream)
The GDC docs page does not mention Range, HEAD or Content-MD5 [CITED: docs.gdc.cancer.gov/API/Users_Guide/Downloading_Files/]; behaviour is empirical. Verified live: `HEAD /data/{id}` -> 400; `Range: bytes=0-15` -> 206, `Content-Range: 0-15/6382442` (no `bytes `), `Content-MD5` = the **whole-file** md5 (equals `/manifest`); `Range: bytes=<size>-` -> **416** `{"message":"unsatisfiable range"}` with no Content-Range; `Range: bytes=<size-1>-` -> 206 `size-1-size-1/size`. So D-35's "416 with a full-size part -> verify" is the correct branch, and Content-MD5 must be compared to the manifest md5, not to the partial bytes.

### Pitfall 6: Throughput is 1-3 days, not hours
Phase 4 measured 0.512 MB/s (J2K, 375 MB) and 1.402 MB/s (JPEG, 167 MB), TTFB up to 31.7 s on a resume [VERIFIED: `experiments/benchmarks/gdc_download.json` `"mb_s_overall": 0.512` / `1.402`, `"ttfb_resume_s": 31.673`]. 127 GB at those single-stream rates = 25 h (1.4 MB/s) to 69 h (0.5 MB/s); the estimates ledger's planning value `5-20 MB/s (E)` is superseded by measurement. Aggregate scaling at concurrency 2-4 is unmeasured [ASSUMED linear at best]. **Plan:** make the 06-02 pilot `--limit 2 --concurrency 2` record per-file and aggregate MB/s, write ETA from the measured aggregate, tell the user to run under `tmux`/`nohup`, and keep fetch resumable and idempotent (already locked).

### Pitfall 7: Connection resets on small Range requests
Probes from this host were reset (curl exit 56; httpx `ReadError: [Errno 104] Connection reset by peer`) on about 6 of 18 curl Range requests and 1 of 3 httpx requests (8 s spacing did not remove them), including requests with and without `Accept-Encoding: identity` (so the header is not the cause). [VERIFIED: live probes, n about 21, small sample; rate may vary by time of day]. **Avoid:** retry *per request* inside `probe_remote_header` (retries and the `max_requests=4` budget must be separate counters, otherwise a 4-request walk succeeds only about 25% of the time at p=0.3); classify `httpx.TransportError` as transient; keep D-17's backoff (5,10,20) but allow a short first retry; test with an injected `ReadError`. Expect probe runtime of roughly 20-40 min at concurrency 4 plus retries (794 files x 4 requests x 1.0-2.5 s TTFB), inside CONTEXT's 0.3-3.5 h envelope.

### Pitfall 8: Mock transports that cannot stream (Pattern 6)
`Response(content=bytes)` + `iter_raw()` -> `httpx.StreamConsumed`.

### Pitfall 9: D-50 route enumeration (C3)
`app.routes` hides included routers; `/docs`, `/redoc`, `/docs/oauth2-redirect` serve HTML with CDN URLs and would trip a URL/`PATH_LIKE` scan. **Avoid:** enumerate `app.openapi()["paths"]` GET entries; scan `/openapi.json` as JSON (0 findings in the prototype); explicitly allowlist the three doc routes in the test, with a comment. Fill path parameters by name: `slide_id`, `level`, `tile`, `mask_id`, `feature_id`, `inference_id`, `job_id`, `extraction_id`, `patch_id`. A live prototype against the current backend with a barcode-named synthetic slide shows exactly two leaking routes, `GET /api/slides` and `GET /api/slides/{slide_id}` (barcode + UUID in `display_name`), and clean 404 bodies elsewhere (they echo only the well-formed id the client sent; `INTERNAL_ID` is correctly off by default for API bodies). `HealthResponse` has no `data_dir` any more [VERIFIED: `src/backend/app/schemas/slides.py` `class HealthResponse(BaseModel):` fields `status`, `openslide_version`, `slides_count`]. Also note `SlideSummary.status` is `ready` even for a corrupt `.svs` at listing time.

### Pitfall 10: Scanner pattern mistakes (C4)
Beyond C4, a prose token such as `data/metadata` or `training data/labels` hits the `data/` anchor (and `metadata/freeze_v1.json` correctly does not). Documented behaviour, but add negative tests with realistic prose for the model-card/PDF consumers (Phases 7/13/15).

### Pitfall 11: Raw header text is identifying (C6)
Real description (JPEG slide, masked): `Aperio Image Library v12.0.11 \r\n42672x28012 [0,100 41831x27912] (240x240) JPEG/RGB Q=30|AppMag = 40|StripeWidth = 2032|ScanScope ID = SS1764CNTLR|Filename = <id>|Title = <id>|Date = 12/11/13|...|User = <uuid>|Parmset = ...|MPP = 0.2527|...|ImageID = ...`; J2K/MIRAX slide: `Aperio Image Library v11.0.37\r\n68608x35072 (256x256) J2K/KDU Q=70;Mirax Digital Slide|AppMag = 20|MPP = 0.23250`. Parse: `Q=(\d+)`, compression from the `JPEG/`/`J2K/` token (tile size may be 240, not 256), `Mirax` anywhere after `;`, `Date = mm/dd/yy` (US order; year `20yy`), `ScanScope ID` optional. `openslide.objective-power` is normalised from `AppMag` [CITED: openslide.org/formats/aperio/ "openslide.objective-power is normalized from aperio.AppMag"], so the MIRAX slide reports objective 20 at MPP 0.2325: use MPP only for `mag_class` (already locked), flag the mismatch. Level-0 compression tag 259 on the J2K slide is `APERIO_JP2000_RGB` (33005). [VERIFIED: local spike slides via tifffile/OpenSlide]

### Pitfall 12: Native-library crash during QC
`libopenslide` parsing a corrupt GDC file can segfault the whole `qc_slides run`. **Avoid:** append each slide's QC record to a working JSONL as it completes and support `--only-new`; optionally run each slide in a short-lived subprocess so a crash maps to `X_QC_OPEN`. [ASSUMED: not observed; defensive].

### Pitfall 13: Determinism leaks
`-0.0` from `round(-1e-17, 6)`; unsorted `/manifest`; `Content-Disposition` timestamps; dict order; locale-dependent `read_text`; trailing newline. Covered by `test_outputs_byte_identical_two_runs` plus a `PYTHONHASHSEED` subprocess test (already in CONTEXT).

### Pitfall 14: Filesystem
Repo and `data/` are on **ntfs3** (`rw,relatime,uid=1000,gid=1000,dmask=0022,fmask=0022,acl,iocharset=utf8,prealloc`). Probed on this mount: `os.replace` works, directory `fsync` works, symlinks work, file names are case-sensitive, 200-character names work, `st_ino` is stable. The CONTEXT's "ntfs3 UNVERIFIED" is therefore resolved for this host; keep the best-effort dir fsync and `--reverify`. [VERIFIED: probe in `data/`, removed afterwards]. Free space 494 GB vs about 127 GB needed.

### Pitfall 15: Stale CONTEXT line references
Verified current locations: `.gitignore` data block is lines 234-239 (`/data/*`, `!/data/raw/`, `/data/raw/*`, `!/data/raw/README.txt`, then `experiments/runs/`); `labels.py` `load_labeled_dataset` starts at line 136 and builds `extra` at line 243; `task_config.py` extras handling is lines 127-151; `slide_registry.py:125` `display_name=path.stem,` and `:32` `SUPPORTED_EXTENSIONS = frozenset({".svs", ".tif", ".tiff"})` are unchanged. The git-ignore rules for every Phase 6 path were checked with `git check-ignore`: `data/raw/tcga_nsclc/**` (incl. `quarantine/<id>/x.svs.quarantined`), `data/splits/**`, `experiments/runs/**`, `data/staging/**` ignored; `experiments/benchmarks/*.json`, the YAML, `SHA256SUMS.v1`, `build_selection.py` and `data/raw/README.txt` tracked. [VERIFIED]

## Code Examples

### Per-request-retry range reader (shape; port the spike's `make_range_reader`)
```python
# Source: derived from experiments/spikes/spike_gdc_download.py make_range_reader + Pitfall 7
def read_range(start: int, end: int) -> bytes:
    last = None
    for attempt in range(1 + retries):
        try:
            with client.stream("GET", url, headers={"Range": f"bytes={start}-{end}"}) as r:
                if r.status_code == 200:  raise RangeUnsupported            # close after <= 64 KiB, record E_RANGE_UNSUPPORTED
                if r.status_code in (429, 500, 502, 503, 504): raise Transient(r.status_code)
                if r.status_code != 206: raise ProbeError(r.status_code)
                data = b"".join(r.iter_raw(8192))[: end - start + 1]
                return data
        except (httpx.TransportError, Transient) as exc:
            last = exc; sleep(backoff[min(attempt, len(backoff) - 1)])
    raise ProbeError("transient") from last          # message carries no URL/file name
```

### D-50 enumeration that cannot go blind
```python
get_paths = sorted(p for p, ops in app.openapi()["paths"].items() if "get" in ops)
assert "/api/slides/{slide_id}" in get_paths and len(get_paths) >= 14   # guards the _IncludedRouter blind spot
DOC_ROUTES = {"/docs", "/redoc", "/docs/oauth2-redirect"}                # framework HTML, scanned separately/ignored
```

### Acceptance of the all-committed-JSON rule against what already exists
```python
for path in sorted((REPO / "experiments" / "benchmarks").glob("*.json")):   # 8 files today
    assert privacy.scan_committed_json(json.loads(path.read_text())) == []
```
A faithful prototype of the D-56 patterns (with the C4 tightening) gives 0 findings on all 8 current files (embedder_runtime, estimates_ledger, gdc_download, gpu_lease_live, llm_runtime, qdrant_memory, timm_encoders, weasyprint_vi). [VERIFIED: prototype run]

## XR-09 / R-43 confirmation (reconciled contract as it stands)

- **Reconciliation is present in all owner/consumer planning docs.** `07-CONTEXT.md` and `08-CONTEXT.md` reference `assert_committed_json_clean`, role labels (`pilot_01`), and `forbid_internal_ids=False` for registries; SUMMARY R-43 states the policy. The SUMMARY row is shorthand (`scan_public_payload(..., forbid_internal_ids=True)`); D-56's `scan_committed_json` is the superset (adds `PATIENT_KEY`, `experiments/runs/`, `ARTIFACT_REF`) and is authoritative. [VERIFIED: grep of 07/08/16-CONTEXT and SUMMARY.md]
- **Phase 4 side is done:** `spikelib.write_result` runs `sanitize(env, forbid_internal_ids=True)` before writing [VERIFIED: `experiments/spikes/spikelib.py:640` `sanitize(env, forbid_internal_ids=True)`], and the committed spike JSON carries role labels only.
- **Things the planner must encode (beyond CONTEXT's named tests):**
  1. `test_existing_committed_benchmarks_pass_committed_scan` (glob above) - protects against false positives on real artifacts and against drift from Phase 4.
  2. Two scanners now exist. `spikelib.sanitize` also rejects any `http(s)://` outright, `/home/`, `/media/`, `/Users/`, `file://`, `.part`, and the machine host name and user name as whole tokens [VERIFIED: `spikelib.py:84-115`]; `privacy.py` as specified lacks the host/user-name and `/home/`-style anchors (an absolute `/home/x/y` is caught by the POSIX-root rule, a bare host name is not). Either add a `test_phase4_sanitize_and_privacy_agree_on_shared_samples` parity test (like the planned `is_absolute_path_string` parity test) or record the gap in the ADR/TODO; do not silently treat `privacy` as stricter.
  3. The shape fixture freezes schemas of Phases 7/8 that are not yet planned; the CONTEXT rule (consumer writer tests assert key-tree equality; a schema change edits the fixture in the same commit) is the only drift guard, so keep the fixture's docstring pointing to 07 D-08 / 08 D-41.
  4. Registry-profile and committed-profile tests are the XR-09 acceptance; they are specified in the CONTEXT exit checklist and need no change.
- **No new finding contradicts XR-09's reconciliation.**

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `random.Random(1337)` over sorted IDs (DATASET 7.1) | sha256 hash-rank ordering (D-21) | CONTEXT D-21 | Cross-Python-version determinism; simulated cohort differs from DATASET's; fine and recorded |
| Fixed list of routes for leak tests | OpenAPI-path enumeration | FastAPI >= 0.1xx included-router objects | Pitfall 9 |
| `gdc-client` for bulk download | direct `GET /data/{id}` + Range (ADR-31 draft, SPK-04) | Phase 4 | 206 resume, MD5 and Content-MD5 verified |
| GDC status string only | `/status` also returns structured `data_release_version {"major":46,"minor":0,"release_date":"2026-08-10"}` and `tag "8.5.0"` | live 2026-10-12 | Prefer it over regex for `parse_release`; keep the regex as the fallback (D-05) |

**Deprecated/outdated:** DATASET 1.6's "47 patients / 909 eligible" stay correct; its "794 / 427" frame is pre-mimic (792 / 425 after D-10 `X_METASTASIS_MIMIC` default); DATASET 7.1's "24/24/24/24/22" (already superseded by D-25).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Aggregate GDC throughput scales roughly linearly with 2-4 concurrent streams (only single-stream 0.5-1.4 MB/s measured) | Pitfall 6 | Download takes longer than the 1-3 day estimate |
| A2 | The ~30% reset rate on tiny Range requests (n about 21, one session, one host) is representative | Pitfall 7 | Probe runtime/retry budgets mis-sized (low impact: retries are per request) |
| A3 | Keeping `OICR/Ottawa` a separate institution is correct (Ottawa campus as a distinct submitter) | Verified expectations | Merging changes 39/28 to 38/27; needs the user's sign-off at 06-01 task 9 |
| A4 | GDC stays at DR46 until the real `freeze` | Summary | `--accept-release` path and ADR drift note (already in CONTEXT) |
| A5 | 4 Range reads suffice to reach tag 270 for every frame slide (DATASET sample: 49 random slides, 0 read errors; the Phase 4 spike probed more; no BigTIFF seen) | Pattern 5 | A few `X_QC_HEADER` rows; retry with `--retry-errors` |
| A6 | A synthetic Aperio TIFF behaves identically on newer libopenslide (only 3.4.1 tested) | Pattern 7 | QC tests tied to this host's library |
| A7 | The real draw after the magnification stage keeps the same shape as the no-mag simulation | Pattern 4 | `E_TEST_UNREACHABLE` under `balance` triggers the `auto` fallback (designed) |
| A8 | A segfaulting OpenSlide on corrupt files is possible but unobserved | Pitfall 12 | Lost QC progress without incremental records |
| A9 | `follow_redirects=False` is sufficient for GDC (all probes answered directly) | Security | A redirect would surface as an error instead of a silent follow |

## Open Questions (RESOLVED)

All four items are resolved in the plans, by a planning choice or by a blocking user checkpoint. The numbers stay the same because plans cite "Open Question 1" and "Open Question 2" by number.

1. **OICR/Ottawa site and any other alias** - *What we know:* 40 keys before aliases; Fox Chase alias is mandatory; OICR/Ottawa decides 39 vs 38. *Unclear:* user's preference. *Recommendation:* present the full 42-name table and these two decisions at the task-9 checkpoint (already a CONTEXT sign-off item).
   **RESOLVED (deferred to the user at 06-16 Task 3; default kept separate):** 06-06 merges OICR, Fox Chase and St Joseph's in `INSTITUTION_ALIASES`. It keeps "Ontario Institute for Cancer Research (OICR)/Ottawa" as its own key and pins this with `test_ottawa_campus_not_merged_by_acronym_rule`, which keeps the 39/28 counts. 06-16 Task 2 writes the reconciliation table with the Fox Chase alias in place and OICR/Ottawa separate. The blocking `checkpoint:decision` at 06-16 Task 3 then offers `approve` (separate, 39/28), `approve-merge-ottawa` (38/27; the executor adds the alias and a test, then reruns `frame`) or `revise`. The reply is recorded verbatim before any draw. This replaces the "task-9 checkpoint" named above, which comes from the CONTEXT's pre-split plan numbering.
2. **Fake server location** - CONTEXT puts `fake_gdc_server.py` in `experiments/tests/`, but 06-02's `src/ai/tests/test_datasets_download.py` needs the same Range-capable server, and `src/ai/tests/fake_ollama.py` is the in-repo precedent. *Recommendation:* put it in `src/ai/tests/` beside `gdc_fixtures.py` and import it from `experiments/tests` through the already-planned `sys.path` insertion (one copy, as the CONTEXT demands). Discretion area.
   **RESOLVED by 06-04:** the plan creates `src/ai/tests/fake_gdc_server.py` (`FakeGdc`, `streaming_response`) beside `src/ai/tests/gdc_fixtures.py`. `experiments/tests/conftest.py` inserts `<repo>/src/ai/tests` (computed from `__file__`) on `sys.path`, so there is one copy and no duplicate (R-25). `test_gdc_fixtures_and_fake_server_importable_from_experiments` pins the import. 06-02, 06-06 and 06-13 use this copy.
3. **Anchor style for `TCGA_BARCODE`/`GDC_UUID`** - CONTEXT writes `\b`; C4 shows underscore evasion. *Recommendation:* adopt alphanumeric lookarounds before `privacy.py` lands (Phase 13 hashes the file later, so changing it after is costly).
   **RESOLVED by 06-01:** `TCGA_BARCODE`, `GDC_UUID` and `INTERNAL_ID` in `wsi_ai/privacy.py` are anchored with the ASCII alphanumeric lookarounds `(?<![A-Za-z0-9])` and `(?![A-Za-z0-9])` instead of `\b`. `test_barcode_and_uuid_after_underscore_flagged` pins the underscore case, and `test_patterns_case_and_non_ascii` pins case-insensitivity and the treatment of non-ASCII text.
4. **Q-A (150 vs 100), Q-B (policy), Q-G (commit manifests)** remain open user decisions with CONTEXT defaults (150 / `auto` / no). Research gives no reason to change them; the 100-patient option would give `test_per_class = 10` and per-site cap 2.
   **RESOLVED as a user decision at checkpoint 06-18 Task 2; defaults 150 / `auto` / no (option `default`):** the blocking `checkpoint:decision` shows `header_summary_v1.json` and both simulated outcomes (`balance` vs `40x_only`). It offers `default` (150, `auto`, Q-G no), `150-40x`, `100-auto` or `custom`/defer. The reply and the flags Task 3 will use are recorded verbatim. The code supports both sizes: `SelectionConfig.for_cohort_size(150|100)` gives (75, 3) / (50, 2) (06-07), and the CLI takes `--cohort-size` / `--mag-policy` (06-13). 06-18 states that Q-G "yes" would first require a change to the phase context, because locked D-57 forbids committing barcodes and file names.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv `src/backend/.venv` | all code/tests | yes | 3.12.3 | - |
| httpx / PyYAML / Pillow / NumPy / openslide-python | library + tests | yes | 0.28.1 / 6.0.3 / 12.3.0 / 2.5.3 / 1.4.6 | - |
| libopenslide | QC, redaction tests | yes | 3.4.1 (OpenSlide >= 4 cache unavailable; backend logs a harmless warning) | - |
| tifffile (no imagecodecs) | synthetic TIFF fixtures | yes | 2026.9.15 | uncompressed tiles (Pattern 7) |
| GDC API (`api.gdc.cancer.gov`) | freeze, probe, download | yes, reachable; `/data` intermittently resets small requests | DR46.0, tag 8.5.0 | retries (Pitfall 7); `gdc-client` only as documented fallback |
| Disk | 127 GB cohort | yes | 494 GB free on ntfs3 `/media/Data` | `--cohort-size 100` (~89 GB) |
| git, sha256sum, md5sum, curl | tests (`git check-ignore`), `verify` docs | yes | - | tests skip git checks if git absent (CONTEXT) |
| `gdc-client` | fallback only | no | - | not needed |
| Ollama / GPU | not used | n/a | - | no GPU work in this phase |

**Missing dependencies with no fallback:** none.
**Missing dependencies with fallback:** none required; `imagecodecs` absence only constrains fixtures.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 in three suites (`src/ai`, `src/backend`, `experiments`) |
| Config file | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q"`); `experiments/pytest.ini` (rootdir marker so `experiments/conftest.py` isolation loads from any CWD); `src/backend/pyproject.toml` |
| Quick run command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_privacy.py tests/test_datasets_*.py -q` |
| Full suite command | the three suites below |
| Baseline (re-run 2026-10-12) | `src/ai` 47 s (577 passed, 1 skipped per AGENTS.md/STATE); `experiments` 110 s (237 passed, 1 skipped); `src/backend` 76 s (153 passed) [VERIFIED: runs this session] |
| Isolation | autouse `_isolate_wsi_env` sets `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_OLLAMA_HOST` only [VERIFIED: `experiments/conftest.py`]. It does **not** set `WSI_DATA_DIR`: every Phase 6 CLI test must pass `--data-dir`/`WSI_DATA_DIR` explicitly (absolute, tmp). `paths.py` also honours `WSI_REPO_ROOT` (`_REPO_ROOT_ENV = "WSI_REPO_ROOT"`, `paths.py:41`), so the canonical-layout guard test can run against a tmp skeleton containing `src/ai/wsi_ai/` and `experiments/` instead of the real repo. |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DATA-01 | client, filters, pagination, release parse, label/exclusion rules, annotations, safe identifiers | unit (`MockTransport`) | `pytest tests/test_datasets_gdc.py tests/test_datasets_selection.py -q` | Wave 0 |
| DATA-01 | **new:** slide resolution by file name; DX1 vs DX10; real annotation spellings; "unacceptable" != "acceptable" | unit | same | Wave 0 |
| DATA-02 | draw/test/fold/invariants, byte-identical, loaders, **`make_cv_split(SITE_CV_5X3)` all 3 repeats** | unit | `pytest tests/test_datasets_selection.py tests/test_datasets_label_csv_loaders.py -q` | Wave 0 |
| DATA-02 | `verify` exit 0 / tamper exit 3 / foreign CWD / exit-code table | CLI subprocess vs fake server | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_tcga_nsclc_selection_cli.py -q` | Wave 0 |
| DATA-03 | TIFF header walk (classic/BigTIFF), real-layout description strings, ranges, per-request retry, bounded bytes, abort on 200 | unit | `pytest tests/test_datasets_tiff_header.py -q` | Wave 0 |
| DATA-04 | resume/200/416/offset/md5/429/404/drift, disk guard, adopt/skip incl. `spike/1`, unsafe identity/path, prune | unit + CLI | `pytest tests/test_datasets_download.py -q`; `experiments ... test_tcga_nsclc_download_cli.py` | Wave 0 |
| DATA-05 | QC from real OpenSlide props (synthetic Aperio), exception->code mapping, contact sheet blinded/order, confounders, replacement, E2E loop | unit + CLI | `pytest tests/test_datasets_qc.py tests/test_datasets_replacement.py -q`; `experiments ... test_tcga_nsclc_qc_cli.py` | Wave 0 |
| DATA-06 | patterns, committed/registry profiles, shapes, redaction, **openapi-enumerated** GET scan, docs/YAML constants | unit + backend | `pytest tests/test_privacy.py tests/test_slide_display_name.py tests/test_datasets_docs.py -q`; `cd src/backend && .venv/bin/python -m pytest tests/test_tcga_redaction.py -q` | Wave 0 |
| R-43/XR-09 | shapes pass / identifiers rejected / registry profile / `artifact_ref` / plain scan unchanged / **existing benchmarks pass** | unit | `pytest tests/test_privacy.py -q` | Wave 0 |
| Torch-free | `import wsi_ai.privacy, wsi_ai.datasets.tcga_nsclc` leaves torch, httpx, openslide out of `sys.modules` | subprocess | `pytest tests/test_datasets_torch_free.py -q` | Wave 0 |

**Additional tests recommended by this research (add to the plans):** `test_header_dims_come_from_ifd` (C5); `test_no_raw_description_fields_in_outputs` (C6); `test_qc_maps_mpp_tolerance_and_patch_count_errors` (C7, both `limit_name`s); `test_dzi_xml_passes_with_url_fields`, `test_barcode_and_uuid_after_underscore_flagged`, `test_prose_data_slash_cases` (C4/Pitfall 10); `test_openapi_enumeration_not_blind` (C3); `test_task_yaml_is_ascii_and_quotes_release` and a `load_task_config` round trip under a non-UTF-8 default encoding (e.g. `PYTHONUTF8=0 LC_ALL=C`); `test_manifest_tsv_sorted_and_trailing_newline_normalised`; `test_probe_retries_each_request_on_transport_error`; `test_site_representative_and_slug_truncation` (C9); `test_synthetic_aperio_fixture_properties` (Pattern 7); `test_mock_transport_streaming_helper` (Pattern 6).

### Sampling Rate
- **Per task commit:** the new test files of that task (`< 30 s` each) plus `tests/test_datasets_torch_free.py`.
- **Per wave (plan) merge:** the three full suites (about 4 min total) - required because 06-01 touches `slide_identity`, `slide_registry` and `pyproject.toml` which every suite imports.
- **Phase gate:** all suites green, then the real-data sequence (freeze -> frame -> probe -> draw -> verify -> fetch -> qc -> finalize -> verify) with `build_selection.py verify` exit 0 and the loader-acceptance one-liner from the CONTEXT.

### Wave 0 Gaps
- [ ] `src/ai/tests/gdc_fixtures.py` - synthetic metadata including: multi-slide samples (incl. DX1+DX10), swapped TSS codes, real-shaped annotation categories, a `Redaction` annotation, unsafe `file_name`/`file_id` rows, an OICR-style alias pair, a >48-char name, a 20x and a MIRAX/J2K header record, and a deliberately unsorted manifest TSV
- [ ] `src/ai/tests/fake_gdc_server.py` (or `experiments/tests/`; Open Question 2) - Range/416/200/429/5xx/reset/HEAD-400 behaviours
- [ ] `src/ai/tests/fixtures/committed_artifact_shapes.py` (no `fixtures` module name clash today: `importlib.util.find_spec("fixtures")` is `None`)
- [ ] modify `experiments/tests/conftest.py` (exists) to add `src/ai/tests` to `sys.path`
- [ ] helper to build synthetic Aperio TIFFs (Pattern 7) shared by header/QC tests
- [ ] No framework install needed

## Security Domain

`security_enforcement` is enabled (absent in config = enabled; `security_asvs_level: 1`).

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (GDC open access, no token) | - |
| V3 Session Management | no | - |
| V4 Access Control | partial | `ensure_within` + safe-identifier checks keep writes inside `slides/` and `quarantine/`; downloader never exposed via API |
| V5 Input Validation | yes | D-13a regexes for `gdc_file_id`/`file_name`, `is_valid_slide_id`, argparse bounds (`--concurrency` 1-4), D-11 fail-closed annotation categories, strict parse of TIFF/Content-Range with caps (`max_total_bytes`, `MAX_IFD_ENTRIES`, `MAX_DESCRIPTION_BYTES` in the spike) |
| V6 Cryptography | partial | MD5 only as the GDC-provided integrity check over TLS (not a security control); sha256 for freeze/outputs via `hashlib`; no custom crypto |
| V8 Data Protection / privacy | yes | R-27/D-57 identifier confinement, `wsi_ai.privacy` scans, redaction of `display_name`, no raw `ImageDescription` persisted (C6); TCGA data-use terms (no re-identification attempts, acknowledgement) |
| V12 Files and Resources | yes | atomic publish, `.part`/`.quarantined` never discovered, symlink refusal, disk guard, no deletion in `prune` |
| V14 Configuration | partial | `WSI_GDC_API_URL` read only by CLI/library; TLS verification left on; default `follow_redirects=False` (A9) |

### Known Threat Patterns for this stack
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal / symlink escape via remote `file_name`/`file_id` | Tampering | D-13a regex + `slide_ref_for` + `ensure_within` before every open/write/move |
| Remote metadata drift or tampering (size/MD5 change) | Tampering | `E_METADATA_DRIFT` on Content-Range total / Content-MD5 mismatch; sha256 freeze verified by `load_frozen_metadata` |
| Barcode/UUID/path leakage through API, logs, committed files | Information disclosure | redaction (D-49), scanner tests (D-50/D-57), pointer-only findings, parsed-only header records |
| Malicious/corrupt slide parsed by native libs | DoS / Tampering | files are MD5-verified against GDC; per-slide result persistence / optional subprocess isolation (Pitfall 12) |
| Endpoint override (`WSI_GDC_API_URL`) pointing at a hostile server | Spoofing | user-controlled env/flag; scheme check (https unless loopback test server), no redirects by default |
| Unbounded resource use (disk, memory, HTTP bodies) | DoS | disk guard, 64 KiB probe cap, 200-response abort, bounded concurrency, thumbnail memory guard (D-44) |
| Backend run against `data/raw` with barcode-named spike slides before D-49 | Information disclosure | operator rule (STATE/D-58) until 06-01 task 1 merges |

## Sources

### Primary (HIGH confidence)
- Live GDC API probes, 2026-10-12 (own curl/httpx runs in the session scratchpad): `/status` (DR46.0, tag 8.5.0, `data_release_version`), `/files` (1,053 hits, nested sample/portion/slide structure), `/cases` (956, `tissue_source_site`, diagnoses with `diagnosis_is_primary_disease`), `/annotations` (626), `/manifest` (1,053 ids), `/data` Range/416/HEAD/Content-MD5 behaviour and reset behaviour.
- Repo files read this session: `src/ai/wsi_ai/runtime/paths.py`, `tasks/{labels,task_config,splits}.py`, `slide_identity.py`, `imaging/{patch_extraction,patch_sampling,tissue_detection}.py`, `src/backend/app/{main.py,services/slide_registry.py,services/slide_manager.py,schemas/slides.py}`, `experiments/spikes/{spike_gdc_download.py,spikelib.py}`, `experiments/benchmarks/{gdc_download.json,estimates_ledger.json}`, `experiments/{conftest.py,pytest.ini,tests/conftest.py,tests/test_experiment_scripts.py}`, `src/ai/tests/{conftest.py,fake_ollama.py}`, `.gitignore`, `docs/DECISIONS.md` (highest ADR is ADR-34; ADR-25 reserved), the two local spike slides (headers/properties).
- `.planning/phases/06-*/06-CONTEXT.md`, `06-REVIEWS.md`, `.planning/REQUIREMENTS.md`, `STATE.md`, `research/{DATASET,SUMMARY}.md`.
- Executed prototypes in the session scratchpad (not committed): frame/annotation/institution analysis, D-22..D-25 draw simulation through the real Phase 5 split code, privacy-pattern prototype over the 8 committed benchmark JSON files and a live backend leak probe, synthetic Aperio TIFF, MockTransport streaming, YAML round trip, filesystem probe.

### Secondary (MEDIUM confidence)
- https://openslide.org/formats/aperio/ - properties `aperio.*`, `openslide.mpp-x/y` normalised from `aperio.MPP`, `openslide.objective-power` from `aperio.AppMag`, JPEG 2000 compression 33003/33005.
- https://docs.gdc.cancer.gov/API/Users_Guide/Downloading_Files/ - `GET /data/{uuid}`, `/manifest`; silent on Range/HEAD/Content-MD5/rate limits (behaviour taken from live probes).
- https://www.python-httpx.org/quickstart/ and /advanced/transports/ - `iter_raw` skips content decoding, default 5 s timeout, `MockTransport(handler)`.

### Tertiary (LOW confidence)
- DATASET.md statements about the GDC concurrent-connection rate limit (250 per IP, from a search snippet) - not re-verified.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - all packages present and version-probed; no installs.
- Architecture: HIGH - CONTEXT is detailed; critical mechanics prototyped on live data and the real Phase 4/5 code.
- Pitfalls: HIGH for C1-C9 and the GDC behaviours (observed); MEDIUM for reset rate and throughput scaling (small samples, one host/time).

**Research date:** 2026-10-12
**Valid until:** 2026-11-11 (30 days), or earlier if GDC announces Data Release 47 (re-run the `/status` probe before `freeze`).
