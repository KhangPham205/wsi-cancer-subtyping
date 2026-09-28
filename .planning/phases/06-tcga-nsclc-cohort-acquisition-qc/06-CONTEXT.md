# Phase 6: TCGA-NSCLC cohort acquisition & QC - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** DATA-01, DATA-02, DATA-03, DATA-04, DATA-05, DATA-06 · **Honesty target:** tooling for all six is IMPLEMENTED + SYNTHETIC-TESTED. REAL-VERIFIED applies to DATA-02 (real draw reproduces byte for byte), DATA-03 (real header probe over the whole frame), DATA-04 (every selected slide MD5-verified on disk) and DATA-05 (real QC complete). DATA-06 is IMPLEMENTED, with a synthetic API-leak test. **Nothing in this phase is TRAINED-ON-REAL; no classification number exists.** · **Depends on:** Phase 4 (HYG-01 `data/*` ignore; HYG-02 `PatchExtractionConfig.mpp_tolerance` + explicit candidate-cap error; SPK-04 GDC throughput / J2K measurements) and Phase 5 (CV-01 `make_cv_split`/`CVConfig`; CV-02 first-class `site_id`/`fold` + `TaskConfig.to_dict()` emitting `extra`; CV-03 `site_preserved_kfold`)

<domain>
## Phase Boundary

**Delivers.** The first real-data artifact of Track A. A reproducible, within-institution class-balanced TCGA-NSCLC LUAD-vs-LUSC cohort (default 150 patients = 75 + 75 from about 28 dual-class institutions; R-09) is on local disk, MD5-verified and quality-checked. Labels, the site-disjoint test set (about 30 patients) and the site-preserved fold column come **only** from frozen GDC metadata.

1. A torch-free library `src/ai/wsi_ai/datasets/`: GDC client, TIFF/Aperio header parser and remote probe, institution normalisation, selection builder, canonical writers, resumable downloader, slide QC, contact sheet, confounder tables, reserve replacement.
2. Four thin CLIs in `experiments/datasets/tcga_nsclc/`: `build_selection.py`, `probe_headers.py`, `download.py`, `qc_slides.py`.
3. Git-ignored artifacts under `data/raw/tcga_nsclc/{metadata,manifest,labels,qc,slides,_logs}/`, plus a quarantine under `data/staging/tcga_nsclc/`.
4. Committed artifacts (Q-G default): the generated task config `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `experiments/datasets/tcga_nsclc/SHA256SUMS.v1`, docs and one ADR. **No manifest or label CSV is committed.**
5. DATA-06: TCGA barcodes, GDC UUIDs, file names and cohort paths never reach an API response. Today they would, through `display_name` (see code_context). Acknowledgement and citation text has one source.

**Not in this phase (owner):**
- Phase 2 manifests and resnet caches for the cohort, the 10-slide pilot, CV repeats 1–2, `cv_split_v1.json`, training configs, calibration, site and scanner probes → **Phase 7** (BAS-01..04). Phase 7 also creates `wsi_ai.datasets.cohort_batch` inside this package.
- ConvNeXtV2/Swin cohort caches → **Phase 8**. Test access and test metrics → **Phase 16**. This phase only *assigns* the test partition.
- `make_cv_split`, `site_preserved_kfold`, loader validation of `site_id`/`fold`, the test lock and the GPU lease → **Phase 5** (consumed only).
- `mpp_tolerance`, the candidate-cap error, the `.gitignore` fix and the GDC spike → **Phase 4** (consumed only).
- Acknowledgement in the PDF footer → **Phase 15**. "About data" UI → **Phase 10**. Model-card dataset block → **Phase 7** `register_model.py`.
- Upload / dataset-management UI, CPTAC, a 300-patient cohort and a Normal class → **v2** (DMU-01..03, V2-02, V2-03, V2-07).
- **No GPU work.** No GpuLease, no new job kinds, no new API routes, no backend `Settings` changes.
</domain>

<decisions>
## Implementation Decisions

### A. Package, CLIs, dependencies
- **D-01 (package, R-03):** `src/ai/wsi_ai/datasets/__init__.py` holds a docstring and **no imports**. Modules and allowed imports:
  - `gdc.py` (client, filters, `parse_content_range`, `md5_file`) and `header_probe.py` (remote probe): httpx only.
  - `tiff_header.py`: stdlib `struct` only.
  - `institutions.py`, `tcga_nsclc.py` (constants, `Reason`, `SelectionConfig`, texts, `public_dataset_summary`) and `selection.py` (frame, draw, partitions, invariants): stdlib only.
  - `cohort_io.py` (canonical CSV/JSON/YAML/sha256): PyYAML.
  - `download.py`: httpx. `replacement.py`: stdlib.
  - `slide_qc.py`: openslide, Pillow, NumPy, `wsi_ai.imaging`.

  No module imports torch, timm, qdrant_client, transformers or weasyprint; a subprocess test enforces this. Add `datasets` to the package docstring (`src/ai/wsi_ai/__init__.py:3-16`).
- **D-02 (CLIs):** `experiments/datasets/tcga_nsclc/{build_selection,probe_headers,download,qc_slides}.py` are argparse subcommand wrappers.
  - Each has `main(argv: list[str] | None = None) -> int` + `sys.exit(main())` (pattern `experiments/prepare_features.py:86`).
  - `REPO = Path(__file__).resolve().parents[3]`; defaults `--root REPO/data/raw/tcga_nsclc`, `--data-dir REPO/data/raw`, `--config-out REPO/experiments/configs/tcga_nsclc_luad_lusc.yaml`.
  - No algorithm code in CLIs. Never imported by the backend, never run at app start.
- **D-03 (deps):** add `"httpx>=0.27,<1"` to `src/ai/pyproject.toml` `[project].dependencies` (lines 11-19) unless Phase 4 already did (SUMMARY stack table). **No installs:** the venv has httpx 0.28.1, tifffile 2026.9.15 (wsi-ai `dev`), Pillow 12.3.0, openslide-python 1.4.6 / libopenslide 3.4.1, PyYAML 6.0.3 (verified 2026-09-28). `gdc-client` 2.3 is a documented fallback only (DATASET §5.2).
- **D-04 (paths and ignores):** no new directory named `build/`, `downloads/`, `lib/`, `parts/` or `var/` (ignored anywhere, `.gitignore:11,14,17,19,21`). `data/staging/` is **not** ignored today (only `data/raw/*`, `processed/`, `cache/`, `models/`, `jobs/`; `.gitignore:225-231`). It becomes ignored with Phase 4 HYG-01 (`data/*`), and a test asserts this.

### B. Metadata freeze (DATA-01)
- **D-05 (client):** `GdcClient(base_url: str | None = None, *, timeout: float = 60.0, user_agent: str = USER_AGENT, transport: httpx.BaseTransport | None = None)`.
  - `base_url`: env `WSI_GDC_API_URL`, else `https://api.gdc.cancer.gov`. `USER_AGENT = "wsi-cancer-subtyping/1.0 (research; GDC open-access)"`. Every request sends `Accept-Encoding: identity`.
  - Methods:
    - `status() -> dict`.
    - `query(endpoint: Literal["files","cases","annotations","projects"], filters, fields, page_size=2000) -> list[dict]`: POST with `from`/`size`; raises `GdcError("E_GDC_PAGINATION")` unless the collected hits equal `pagination.total`.
    - `manifest(ids) -> list[ManifestRow(id, filename, md5, size, state)]` via `POST /manifest` (TSV).
    - `stream_range(file_id, start=0, end=None)`: context manager over `GET /data/{id}`.
  - **Never HEAD** (GDC returns 400; DATASET §5.1).
  - Filter helpers: `dx_files_filter(projects)` is exactly DATASET §1.1; `cases_filter` uses the `files.`/`project.` prefixes; `annotations_filter` covers entity_type ∈ {case, sample, slide, portion}.
  - Fields: `FILE_FIELDS`, `CASE_FIELDS` (DATASET §1.1); `ANNOTATION_FIELDS` = DATASET §1.2 list + `classification`; `PROJECT_FIELDS = project_id, program.dbgap_accession_number`.
  - Helpers: `parse_release(status) -> "46.0"` (regex `Data Release (\d+(?:\.\d+)?)`), `md5_file(path, chunk_bytes=8 MiB)`.
- **D-06 (`build_selection.py freeze`):** fetches status, projects, files, cases, annotations and the `/manifest` TSV for every file id. Each file record's md5/size is cross-checked against the manifest (`E_METADATA_INCONSISTENT`).
  - Writes canonical JSON to `metadata/`: hits sorted by `file_id` / `case_id` / (case_submitter_id, entity_submitter_id, category); `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":")) + "\n"`.
  - Files: `gdc_status.json`, `gdc_projects_dr{R}.json`, `gdc_files_dr{R}.json`, `gdc_cases_dr{R}.json`, `gdc_annotations_dr{R}.json`, `gdc_manifest_dr{R}.tsv` (R = major release, e.g. 46).
  - `freeze_v1.json` = `{gdc_api_url, data_release, api_tag, release_date, retrieved_at, dbgap_accession, filters, fields, counts, sha256{file: hex}, tool: "build_selection/1"}`.
  - Flags: `--expect-release 46.0` (a mismatch exits 4 `E_RELEASE_MISMATCH` unless `--accept-release X`), `--force` to overwrite an existing `metadata/` (never silent), `--gdc-url`, `--timeout 60`.
  - GDC serves only the current release (whether older releases can be re-queried is UNVERIFIED). The frozen release is recorded everywhere and never hard-coded.
- **D-07 (offline after freeze):** `load_frozen_metadata(root) -> FrozenMetadata(files, cases, annotations, projects, status, freeze)` re-hashes every file against `freeze_v1.json` (`E_METADATA_TAMPERED`). After the freeze, every step except `probe_headers run` and `download fetch` is offline and deterministic.
- **D-08 (synthetic guard, R-23):** synthetic fixtures carry `gdc_status.json {"synthetic": true, "data_release": "Data Release 0.0 - SYNTHETIC"}`. `draw` then sets `dataset.synthetic: true` and refuses (exit 2) to write the canonical `experiments/configs/tcga_nsclc_luad_lusc.yaml` or `SHA256SUMS.v1`; tests pass `--config-out <tmp>`.

### C. Label rule and exclusions (DATA-01)
- **D-09 (label, DATASET §2.1):**
  - `class_label = {"TCGA-LUAD": "LUAD", "TCGA-LUSC": "LUSC"}[cases.project.project_id]`.
  - Cross-check: the single diagnosis with `diagnosis_is_primary_disease == true` must have a morphology in `tcga_nsclc.MORPHOLOGY_ALLOWLIST`:
    - LUAD: 8140/3, 8255/3, 8550/3, 8260/3, 8252/3, 8250/3, 8253/3, 8480/3, 8230/3, 8507/3 (+ 8490/3 and 8310/3, handled by `X_METASTASIS_MIMIC`);
    - LUSC: 8070/3, 8071/3, 8072/3, 8083/3, 8052/3.
  - Non-primary diagnosis rows are ignored.
  - `patient_id = cases.submitter_id`, pattern `^TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}$`, which must equal `slide_submitter_id[:12]`.
  - `tss_code`/`institution_name` come from `cases.tissue_source_site.{code,name}`.
  - **Nothing is parsed from `file_name`**, except a consistency check `file_name.startswith(slide_submitter_id)` that produces `X_META_INCOMPLETE`.
- **D-10 (reason codes):** `class Reason(str, Enum)` in `tcga_nsclc.py`. Each excluded file gets exactly one `exclusions_v1.csv` row. `reason_code` is the first failing rule in table order; `detail` lists all failing codes. Codes marked * extend R-09 without contradicting it.

  | Stage | Code | Rule |
  |---|---|---|
  | metadata | `X_META_INCOMPLETE`* | ≠1 case, sample, portion or slide per file; ≠1 primary diagnosis; missing TSS name; patient_id/file_name inconsistency |
  | metadata | `X_SAMPLE_TYPE` | sample_type ≠ "Primary Tumor" or barcode sample code ≠ `01` |
  | metadata | `X_NOT_DX` | slide submitter not `-DX\d+$`, or preservation ≠ FFPE |
  | metadata | `X_MORPH` | not allowlisted for the class; mixed (8560/3, 8045/3); non-NSCLC; "Not Reported" |
  | metadata | `X_METASTASIS_MIMIC` | 8490/3 or 8310/3; on by default, `--keep-metastasis-mimic` disables |
  | metadata | `X_ANNOT` | patient has an excluding annotation (D-11) |
  | metadata | `X_EXTRA_SLIDE`* | not the patient's chosen DX slide (D-12) |
  | header | `X_QC_HEADER` | probe failed after retries, or description unparseable |
  | header | `X_QC_NO_MPP` / `X_QC_MPP_RANGE` | no MPP / MPP outside [0.20, 0.30] ∪ [0.45, 0.55] |
  | header | `X_MAG20` | `mag_class == "20x"` under `40x_only` |
  | frame | `X_SITE_SINGLE_CLASS`* | institution (or every unit of it under `balance`) has no balanced pair |
  | qc | `X_QC_UNAVAILABLE`* | GDC 404/410 |
  | qc | `X_QC_MD5` | MD5 mismatch after 3 full restarts |
  | qc | `X_QC_OPEN` | OpenSlide cannot open |
  | qc | `X_QC_NO_MPP` / `X_QC_MPP_RANGE` | same rules, OpenSlide properties |
  | qc | `X_QC_MAG_MISMATCH`* | OpenSlide mag_class ≠ header mag_class |
  | qc | `X_QC_TISSUE` | < 50 estimated tissue patches |
  | qc | `X_QC_GRID_CAP`* | candidate cap reached (Phase 4 error) |
  | qc | `X_QC_MANUAL` | reviewer marked fail |
  | balance | `X_BALANCE_DROP`* | partner dropped because the stratum's reserve ran out |
- **D-11 (annotations, fail-closed):** `ANNOTATION_EXCLUDE` / `ANNOTATION_KEEP` are frozensets of GDC `category` strings, compared after whitespace-collapse and casefold. They apply at patient level (`case_submitter_id`).
  - Exclude (DATASET §2.2): Neoadjuvant therapy; History of unacceptable prior treatment; Synchronous malignancy; Recurrence after submission; Item does not meet study protocol; Item may not meet study protocol; Item flagged DNU; Biospecimen identity unknown; Tumor tissue origin incorrect; Sample compromised; Duplicate case; Genotype mismatch. In addition, any annotation with `classification == "Redaction"` excludes (occurrence among DX patients is UNVERIFIED).
  - Keep, recorded in `annotation_flags` (`;`-joined sorted slugs): Prior malignancy; History of acceptable prior treatment; Item is noncanonical; Qualification metrics changed; Molecular analysis outside specification; General; BCR notification.
  - A category in neither set raises `E_UNKNOWN_ANNOTATION_CATEGORY`, listing the strings. The exact GDC spellings are UNVERIFIED: `frame` prints the distinct categories, and 06-01 task 9 reconciles the sets in code and tests. DR46 expectation: 47 patients excluded, 909 eligible.
- **D-12 (one slide per patient):** among a patient's surviving DX files keep the lowest DX index (from the slide submitter ID); ties go to the lexicographically smallest `file_name`. The rest get `X_EXTRA_SLIDE`. `grouping: patient` is kept as a guard.
- **D-13 (`build_selection.py frame`):** applies D-09..D-12 and D-14..D-15, then keeps patients at institutions that have ≥ 1 eligible patient of each class. It writes `manifest/frame_v1.csv` (the probe input), sorted by patient_id, with columns `patient_id,class_label,site_id,institution_name,tss_code,gdc_file_id,file_name,md5sum,file_size,dx_index,slide_submitter_id`. It prints counts plus the tables of institutions and annotation categories. DR46 expectation: about 794 rows (427 LUAD / 367 LUSC), fewer after the mimic exclusion (UNVERIFIED).

### D. Institutions and site_id
- **D-14 (normalisation):** `canonical_key(name)`: NFKC, casefold, `&`→`and`, "saint"→"st", strip trailing `(ACRONYM)`, drop punctuation, collapse whitespace.
  - Equal keys merge. `INSTITUTION_ALIASES: dict[str, str]` covers the DATASET §3.2 cases (OICR ≡ Ontario Institute for Cancer Research; Fox Chase ≡ Fox Chase Cancer Center; St Joseph's ≡ St. Joseph's).
  - `KEEP_DISTINCT = {"Mayo Clinic - Rochester", "Washington University - Mayo Clinic"}`.
  - The raw strings are UNVERIFIED until the freeze. DR46 expectation: 39 institutions, 29 dual-class, 28 after exclusions (R-09). EVALUATION §3.1's 42/26 used another TSS mapping; the frozen count is authoritative and is recorded in `summary_v1.json`.
- **D-15 (`site_id`):** `site_slug(canonical_name)`: ASCII-fold, lowercase, runs of non-alphanumerics → `_`, strip, ≤ 48 characters, pattern `^[a-z0-9]+(?:_[a-z0-9]+)*$`. Example: "ABS - IUPUI" → `abs_iupui` (DATASET §8.1). Different names that slug to the same value raise `E_SITE_SLUG_COLLISION`. `site_id` is metadata, never a label.

### E. Header probe and magnification policy (DATA-03, Q-B)
- **D-16 (`tiff_header.py`):**
  - `parse_tiff_prefix(b) -> TiffPrefix(byte_order, bigtiff, first_ifd_offset)` (II/MM, magic 42/43).
  - `parse_ifd(block, prefix) -> list[IfdEntry(tag, type, count, value_or_offset)]` (12-byte classic / 20-byte BigTIFF).
  - `parse_aperio_description(text) -> AperioHeader(width, height, tile_w, tile_h, compression ∈ {JPEG, J2K, other, unknown}, quality, app_mag, mpp, scanscope_id, scan_date (ISO; mm/dd/yy → 20yy), scan_year, mirax_converted)`: splits on `|`, parses `key = value`, and reads compression from the `JPEG/…` / `J2K/…` token. It must parse the DATASET §4.1 example string.
  - `classify_magnification(mpp) -> "40x" | "20x" | "other" | "unknown"` for [0.20, 0.30] / [0.45, 0.55] / else / None.
  - `appmag_mpp_mismatch = (app_mag == 40) != (mag_class == "40x")` is a flag, never an exclusion (MIRAX slides report AppMag 20 at MPP ≈ 0.23).
- **D-17 (`header_probe.probe_remote_header(client, file_id, *, max_requests=4, max_total_bytes=65536, retries=3, backoff_s=(5,10,20), sleep=time.sleep) -> HeaderRecord`):**
  - Range GETs only: prefix, IFD block, ImageDescription (tag 270); tag 259 is read for a compression cross-check.
  - A 200 answer (full body) closes the stream after ≤ 64 KiB and records `E_RANGE_UNSUPPORTED`.
  - Canonical record keys: `gdc_file_id, status (ok|error), error_code, width, height, tile_width, tile_height, tiff_compression_tag, compression, quality, app_mag, mpp, mag_class, appmag_mpp_mismatch, mirax_converted, scanscope_id, scan_date, scan_year`.
- **D-18 (`probe_headers.py run [--frame manifest/frame_v1.csv] [--concurrency 4 (1–4)] [--limit N] [--retry-errors] [--gdc-url]` and `probe_headers.py finalize`):**
  - `run` appends to the working log `qc/headers.jsonl` (with `probed_at`) and skips file_ids that are already ok.
  - `finalize` writes the canonical `qc/headers_v1.jsonl` (last record per file, sorted by gdc_file_id, keys sorted, no timestamps) and `qc/header_summary_v1.json` (frame mag_class × class, scanner × class, compression × class, error counts).
  - Scope: every frame row (≈794), ≤ 4 requests and < 64 KiB per file. At 1.4–60 s per file with 4 in parallel this takes ≈ 0.3–3.5 h (E).
- **D-19 (policy):** `draw --mag-policy {auto,balance,40x_only}`, default `auto`.
  - `balance`: the draw unit is (site, mag_class), so LUAD == LUSC within every site × magnification.
  - `40x_only`: 20× candidates get `X_MAG20` before pairing.
  - `auto` (the Q-B default; the user may override after reading `header_summary_v1.json`): evaluate `balance`. Apply it if it yields ≥ `min_balance_pairs_20x = 5` 20× pairs, otherwise apply `40x_only`.
  - `summary_v1.json.magnification_policy = {requested, applied, pairs_20x, frame_mag_by_class, headers_sha256, rule}` is also copied into the YAML and the ADR. The Phase 4 tolerance is still needed for app inference on 20× slides.

### F. Draw, reserve, test set, folds (DATA-02)
- **D-20 (eligibility):** eligible = survives the metadata and header stages. Pairing is recomputed after the header stage, so patients at sites left without a balanced pair get `X_SITE_SINGLE_CLASS`.
- **D-21 (ordering, cross-version stable):** every seeded order is a **hash rank** `rank(seed, *salt, key) = sha256("|".join([str(seed), *salt, key]).encode()).hexdigest()`, sorted by (rank, key). It never uses `random`, so output does not depend on the Python version or PYTHONHASHSEED. Deviation from DATASET §7.1's `random.Random(1337)`: same seed 1337 (R-09); the simulated sets are E and will differ.
- **D-22 (`selection.draw_selection(frame, headers, cfg) -> SelectionResult`):**
  1. Units: u = (site_id, mag_class) under `balance`, otherwise (site_id, "all").
  2. `O[u][c]` = eligible patients ordered by `rank(seed, site_id, mag, c, patient_id)`.
  3. `m[u] = min(|O[u][LUAD]|, |O[u][LUSC]|)`, `M_s = Σ_u m[u]`.
  4. Initial allocation: `a_s = min(cap, M_s)` pairs, spread over the site's units, 20× units first, each ≤ m[u].
  5. Top-up while Σa < target: passes over sites ordered by (−M_s, site_id), +1 pair per site with spare capacity. A pass that adds nothing raises `E_FRAME_TOO_SMALL`.
  6. Trim while Σa > target: sites ordered by (−a_s, site_id); −1 pair from the unit with the most pairs (40× first on ties); never below 1 pair per site.
  7. Selected = `O[u][c][:a_u]`.

  DR46 expectation (E): 28 institutions, IGC 4+4, most 3+3, small ones 1–2, ≈127 GB.
- **D-23 (reserve):** for every unit with a_u ≥ 1, `O[u][c][a_u : a_u+2]` gets `reserve_rank` 1..2, disjoint from the selection. It is used only by D-47.
- **D-24 (site-disjoint test):** `test_per_class = target_per_class // 5` (15 at 150; 10 at 100).
  - Candidates: sites with `a_s == cap`, ordered by `rank(seed, "test", site_id)`. Take them while `a_s ≤ remaining` pairs.
  - If that does not reach the target exactly, fill with the first remaining site (same order, all sites) with `a_s == remaining`; otherwise `E_TEST_UNREACHABLE`.
  - The whole institution (both classes, both TSS codes) is test. Expectation: 5 institutions, 30 patients; dev = 120 (R-09).
- **D-25 (fold column = CV repeat 0 only):**
  - Dev sites are ordered by (−a_s, `rank(seed, "folds", site_id)`); each goes to the fold with the fewest pairs (ties → lowest index). `fold` ∈ 0..4; empty for test rows.
  - **No `fold_r1`/`fold_r2` columns.** Phase 7 D-12 takes repeat 0 from this column via `site_preserved_kfold` and generates repeats 1–2 with `make_cv_split(grouping="site", seed=1338|1339)`.
  - `split`: `test` for test sites, `val` where `fold == 0`, `train` otherwise (the single-split baseline for the existing `predefined` strategy). Expected fold sizes 24/24/24/24/22 (± 2 pairs).
- **D-26 (`assert_selection_invariants(result)` → `SelectionInvariantError("E_INVARIANT: …")`):**
  - one row and one slide per patient;
  - no site in both test and dev; every dev site in exactly one fold;
  - LUAD == LUSC per partition, per fold, per site, and per (site, mag) under `balance`;
  - totals == target unless `X_BALANCE_DROP` rows exist (then a warning);
  - selection ∩ reserve = ∅; every excluded file has exactly one exclusion row;
  - md5 matches `^[0-9a-f]{32}$`; file_size > 0;
  - `slide_id == compute_slide_id(slide_ref)`.

### G. Output artifacts and determinism (DATA-02)
- **D-27 (`manifest/selection_v1.csv`, sorted by patient_id):** `patient_id,class_label,site_id,split,fold,gdc_file_id,file_name,md5sum,file_size,gdc_case_id,project_id,tss_code,institution_name,sample_submitter_id,slide_submitter_id,dx_index,primary_diagnosis,morphology_icdo3,annotation_flags,mag_class,header_mpp,header_app_mag,scanner_id,scan_year,compression,unit_mag,draw_rank,origin(draw|reserve_replacement),replaces_patient_id`.
- **D-28 (label CSV `labels/tcga_nsclc_luad_lusc_v1.csv`, sorted by patient_id):**
  - Columns: the DATASET §8.1 columns in order (`slide_id,slide_ref,patient_id,class_label,split,fold,site_id,tss_code,gdc_file_id,gdc_case_id,md5sum,file_size,sample_submitter_id,slide_submitter_id,project_id,primary_diagnosis,morphology_icdo3,gdc_data_release,selection_version`), then `mag_class,compression,annotation_flags`.
  - `slide_ref = tcga_nsclc/slides/<gdc_file_id>/<file_name>` (POSIX, relative to `data/raw`); `slide_id = compute_slide_id(slide_ref)`.
  - Today the extra columns land in `LabeledSample.extra` (`labels.py:183`); after Phase 5, `site_id`/`fold` become first-class.
- **D-29 (other manifests):**
  - `reserve_v1.csv`: the selection columns + `reserve_rank,status(unused|used|failed),used_for_patient_id`.
  - `exclusions_v1.csv`: `gdc_file_id,patient_id,project_id,site_id,stage,reason_code,detail`, sorted by (stage order, code, patient_id, file_id).
  - `replacements_v1.csv`: `failed_patient_id,failed_gdc_file_id,reason_code,source,replacement_patient_id,replacement_gdc_file_id,site_id,unit_mag,class_label,split,fold`. Header only until QC runs.
  - `summary_v1.json` (sorted keys, no timestamps): `parameters` (full `SelectionConfig`, requested/applied policy, input sha256s); counts per stage and code; institution table; per-site, partition and fold class counts; bytes selected; `magnification_policy`; `expected_vs_actual` (pool 1,053 files / 956 patients; 47 annotation patients; 909 eligible; ≈794 frame; 39/29/28 institutions); warnings.
- **D-30 (`SelectionConfig`, frozen dataclass):**
  - Fields and defaults: `selection_version="v1"`, `seed=1337`, `target_per_class=75`, `per_site_cap=3`, `reserve_per_stratum=2`, `n_folds=5`, `mag_policy="auto"`, `min_balance_pairs_20x=5`, `exclude_metastasis_mimic=True`, `mpp_40x=(0.20,0.30)`, `mpp_20x=(0.45,0.55)`, `min_tissue_patches=50`.
  - `test_per_class` is derived. `fingerprint()` = sha256(canonical JSON)[:16].
  - `--cohort-size {150,100}` → (75, 3) / (50, 2) (Q-A).
- **D-31 (task YAML, generated by `draw`; header comment "GENERATED by build_selection.py — do not edit"):** starts from DATASET §8.2.
  - Core keys: `task_id: tcga_nsclc_luad_lusc` (the canonical id; GENERATION-SAFETY §5.1's `…_v1` is the dataset name), `label_mapping {LUAD: 0, LUSC: 1}`, `prediction_unit: slide`, `grouping: patient`, `label_source` (DATASET §8.2 text), `dataset_manifest: ../../data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`.
  - `dataset: {name: tcga_nsclc_luad_lusc_v1, cohort_id, source, gdc_data_release, gdc_api_tag, dbgap_accession, gdc_filters, one_slide_per_patient: lowest_dx_index, selection_seed, per_site_per_class_cap, target_per_class, reserve_per_stratum, magnification_policy, site_column: site_id, fold_column: fold, test_split: site_disjoint, n_folds, counts{patients, per_class, institutions, test, dev, per_fold}, selection_manifest_sha256, label_csv_sha256, selection_config_fingerprint, exclusions: [every Reason], excluded_classes_note, synthetic: false}`. There are no path keys other than `dataset_manifest`.
  - `label_provenance: {gdc_api, retrieved_at, files_sha256, cases_sha256, annotations_sha256, projects_sha256, status_sha256, manifest_sha256, headers_sha256, qc_failures_sha256}` (CODEBASE §2.1).
  - Texts: `acknowledgement`, `attribution`, `gdc_citation` (D-51).
  - `class_display_names: {LUAD: {en: "Lung adenocarcinoma (LUAD)", vi: "Ung thư biểu mô tuyến phổi (LUAD)"}, LUSC: {en: "Lung squamous cell carcinoma (LUSC)", vi: "Ung thư biểu mô tế bào vảy phổi (LUSC)"}, vi_review: UNVERIFIED}` (REPORT-UI §3.2).
  - Non-core keys flow through `TaskConfig.extra` (`task_config.py:120-136`), and after CV-02 into checkpoint.json and report.json.
- **D-32 (`tcga_nsclc.public_dataset_summary(task: TaskConfig) -> dict`):** an allowlist projection (`name, source, gdc_data_release, dbgap_accession, counts, cohort_id, acknowledgement, attribution, gdc_citation, class_display_names`) for anything that reaches an API, model card, UI or PDF (Phases 7, 10, 15). A test asserts the output contains no `/`, no barcode (`TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}`) and no UUID.
- **D-33 (determinism and hashes):**
  - Writers: `csv.writer(lineterminator="\n", quoting=QUOTE_MINIMAL)`, UTF-8 without BOM, floats as `repr(round(x, 6))`, empty values `""`. Hashed outputs contain no timestamps, hostnames or absolute paths.
  - `manifest/selection_v1.sha256` (`sha256sum` format) covers the metadata inputs, `headers_v1.jsonl`, `qc_failures.csv` (when present), `manifest/*.csv`, `summary_v1.json`, the label CSV and the YAML.
  - `cohort_id = "coh_" + sha256(label_csv_bytes)[:16]` (new R-17-style prefix).
  - `build_selection.py verify` re-runs `draw` from `summary_v1.json.parameters` into a temp dir and byte-compares every output: exit 0, or exit 7 `E_NOT_REPRODUCIBLE`.
  - Q-G default: commit `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` (same lines, repo-relative paths) and the YAML; the CSVs stay git-ignored.

### H. Downloader (DATA-04)
- **D-34 (paths):**
  - `final = <data-dir>/tcga_nsclc/slides/<gdc_file_id>/<file_name>`.
  - `part = final + ".part"` (never discovered: `SUPPORTED_EXTENSIONS`, `slide_registry.py:32`).
  - Sidecar `slides/<gdc_file_id>/.verified.json` = `{gdc_file_id, file_name, md5, size, gdc_data_release, verified_at, downloader: "download/1"}`.
- **D-35 (`download_one(client, task: DownloadTask, slides_root, *, log, release, reverify=False, max_retries=5, max_md5_restarts=3, backoff_s=(5,10,20,40,80), chunk_bytes=8*2**20, sleep=time.sleep) -> DownloadOutcome`):**
  1. **Skip** (`verified_skip`): final exists, size matches and the sidecar md5 equals the manifest md5; `--reverify` re-hashes first.
  2. **Adopt** (`adopted`): final exists with the right size but no sidecar → hash it; if it matches, write the sidecar. This covers Phase 4 spike slides placed in this layout.
  3. **Resume** (`resumed`): send `Range: bytes=<len(part)>-` only when the part is non-empty. Require 206 with a Content-Range start == len(part) and total == manifest size.
     - 200 → truncate and stream from 0.
     - 416 with a full-size part → go to verify.
     - offset mismatch → truncate and restart.
     - Stream with `iter_raw(chunk_bytes)`, then fsync.
  4. **Verify:** `md5_file(part)` == manifest md5 and, when present, `Content-MD5`. On a mismatch, delete and restart (≤ 3 times), then fail with `X_QC_MD5`.
  5. **Publish:** `os.replace(part, final)` → sidecar via tmp + `os.replace` → best-effort directory fsync (OSError ignored; ntfs3 behaviour UNVERIFIED).
- **D-36 (HTTP details):**
  - `parse_content_range(v) -> ContentRange(start, end, total|None)` uses `^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$`; GDC omits `bytes` (DATASET §5.1).
  - Content-Range total ≠ manifest size, or Content-MD5 ≠ manifest md5 → `E_METADATA_DRIFT` (fail, never accept).
  - A JSON error body on 4xx is logged; the file name is not.
- **D-37 (retries):** transport errors, timeouts (connect 30 s / read 120 s), 429 and 5xx resume with backoff 5→80 s, max 5. 404/410 → `X_QC_UNAVAILABLE`. Terminal failures append to `_logs/download_failures.csv` (`gdc_file_id,patient_id,reason_code,error_code,detail`).
- **D-38 (disk guard):** `check_free_space(slides_root, tasks, margin=0.10) -> DiskCheck(required, free, ok)` with `required = Σ(size − len(part)) × 1.10` over unverified tasks. Checked before the run and before each file; exit 3 `E_DISK_SPACE`.
- **D-39 (runtime):** `ThreadPoolExecutor`; `--concurrency` default 2, allowed 1–4 (> 4 → exit 2; GDC limit is 250 connections/IP).
  - JSONL `_logs/download.jsonl`, one line per event: `{ts, event ∈ start|verified_skip|adopted|resume|retry|md5_mismatch|verified|failed|disk_guard|dry_run, gdc_file_id, attempt, offset, bytes, elapsed_s, mb_s, http_status, error_code, detail}`. It records file_id only (no file name) and has no per-chunk lines.
- **D-40 (CLI `download.py`):**
  - `fetch [--selection manifest/selection_v1.csv] [--concurrency 2] [--limit N] [--only ID…] [--dry-run] [--reverify] [--max-retries 5] [--free-margin 0.10] [--gdc-url]`.
  - `status` writes `_logs/download_status.json` `{selected, verified, partial, missing, failed, bytes_verified, bytes_remaining, mean_mb_s, eta_h}`.
  - `prune [--apply]` moves slide dirs not in the current selection to `data/staging/tcga_nsclc/quarantine/<gdc_file_id>/`, outside `WSI_DATA_DIR`. Dry run by default; never deletes.
  - Exit codes: 0 all verified; 1 some failed; 2 usage; 3 disk.

### I. QC, contact sheet, confounders, replacement (DATA-05)
- **D-41 (`slide_qc.qc_slide(path, row, cfg: QcConfig, *, open_slide=openslide.OpenSlide) -> QcRecord`):**
  - `QcConfig`: `mpp_40x`, `mpp_20x`, `min_tissue_patches=50`, `target_mpp=0.5`, `patch_size=256`, `min_tissue_fraction=0.1`, `mpp_tolerance=0.05`, `max_patch_count=100_000`, `thumbnail_max_dimension=1024`.
  - Reads vendor, level count, level-0 dims and downsamples, `openslide.mpp-x/y`, `openslide.objective-power`, `aperio.AppMag`, and `tiff.ImageDescription` via `parse_aperio_description` (one parser).
  - `md5_verified` comes from the sidecar; re-hash only with `--rehash`. The first failing check sets `qc_status=fail` and its `X_QC_*` code.
- **D-42 (tissue estimate, same defaults as `prepare_features.py:96-98,124`):**
  - `read_thumbnail(osr, 1024)` → `detect_tissue(thumb, w, h, TissueDetectionConfig())` → `generate_patch_grid(PatchGridConfig(PatchExtractionConfig(256, 256, TARGET_MPP, 0.5, 0.5, min_tissue_fraction=0.1, max_patch_count=100_000, mpp_tolerance=0.05)), …)`.
  - Records `est_tissue_patches = accepted_count` and `grid_candidates = total_candidates`. The Phase 4 cap error → `X_QC_GRID_CAP`.
  - This is an estimate only; Phase 7 builds the real manifests.
- **D-43 (`qc/slides_qc.csv`, sorted by patient_id, no timestamps; the locked contract for Phase 7 `load_acquisition_metadata`/`select_pilot` and the Phase 8 slide pick):** `patient_id,slide_id,gdc_file_id,class_label,site_id,split,fold,md5_verified,open_ok,vendor,level_count,level0_width,level0_height,mpp_x,mpp_y,objective_power,app_mag,mag_class(40x|20x|other|unknown),appmag_mpp_mismatch,header_mpp_delta,scanner_id,scan_year,compression(JPEG|J2K|other|unknown),mirax_converted,tissue_fraction,est_tissue_patches,grid_candidates,qc_status(pass|fail),qc_reason,qc_detail`. Timings and versions go to the non-hashed `qc/qc_run_v1.json`.
- **D-44 (contact sheet and manual review):**
  - `qc/contact_sheet_p{NN}.png`: 30 tiles per page (6×5), tile ≤ 256 px. **Blinded** captions `p{NN}-{tile:02d} · {slide_id[6:14]}`: no class, barcode or site.
  - `qc/contact_sheet_index.csv` = `page,tile,slide_id`.
  - `qc/manual_review.csv` = `slide_id,page,tile,decision(pass|fail|),detail`. Created as a template if missing, **never overwritten**. A fail becomes `X_QC_MANUAL`.
  - PNG only; never write `.tif` under `data/raw` (the registry would discover it).
- **D-45 (confounders):** `qc/confounders_v1.json` + `.md` give class × {scanner_id, mag_class, compression, scan_year, vendor, appmag_mpp_mismatch, mirax_converted} for all, dev and test, beside the frame tables from D-18.
  - Descriptive counts only; no p-values.
  - Warning `class_exclusive_level` when a level with n ≥ 5 occurs in one class only.
- **D-46 (failure intake):**
  - `qc/qc_failures.csv` (`gdc_file_id,patient_id,reason_code,source(auto|manual|download|prepare),detail`, sorted) merges automatic QC fails, manual fails, `_logs/download_failures.csv` and `qc/external_failures.csv`.
  - `external_failures.csv` is appended only via `qc_slides.py add-failure (--slide-id ID | --gdc-file-id ID) (--reason X_QC_* | --prepare-code CODE) --source {manual,prepare} --detail TEXT`. This is the Phase 7 feedback path (07-CONTEXT D-07).
  - `tcga_nsclc.PREPARE_FAILURE_REASONS = {slide_unreadable: X_QC_OPEN, no_mpp: X_QC_NO_MPP, mpp_out_of_tolerance: X_QC_MPP_RANGE, candidate_cap_reached: X_QC_GRID_CAP, too_few_patches: X_QC_TISSUE}`. Engineering failures (`slide_id_mismatch`, `cuda_out_of_memory`, `feature_cache_error`, `internal_error`) are refused with exit 2 `E_NOT_REPLACEABLE`: fix and rerun, never replace.
- **D-47 (`replacement.apply_qc_replacements(result, failures) -> SelectionResult`; `draw --qc-failures qc/qc_failures.csv`):**
  - The draw is recomputed on the **full** frame (QC never changes an order).
  - Each failed selected patient is replaced by the next unused reserve of the same unit and class (rank order); the replacement inherits `split` and `fold`. A failed reserve moves on to the next one.
  - If the reserve is exhausted, the lowest-ranked selected patient of the other class in the same unit gets `X_BALANCE_DROP` (balance kept, warning raised).
  - Fully deterministic from (frozen metadata, `headers_v1.jsonl`, `qc_failures.csv`, config).
  - Post-freeze changes are detected downstream: Phase 7's `cv_split_v1.json` pins the dataset sha256.
- **D-48 (CLI `qc_slides.py`):**
  - `run [--only-new] [--workers 1] [--contact-sheet] [--rehash]`, `add-failure …`, and `finalize`.
  - `finalize` writes `qc/qc_final_v1.json` `{status: complete|incomplete, selected, qc_pass, pending_replacements, unreviewed}`. `complete` requires every selected slide verified and QC-passed, every manual decision filled, and no replacement left undownloaded.
  - Loop: fetch → qc run → draw --qc-failures → fetch → qc run --only-new → … → finalize → verify.

### J. DATA-06 redaction and acknowledgement
- **D-49 (redaction):** add `public_display_name(relative_path: str | PurePosixPath, slide_id: str) -> str` to `src/ai/wsi_ai/slide_identity.py` (already imported by the registry, `slide_registry.py:25`).
  - Any path part matching `TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}` (case-insensitive) → `"TCGA slide {slide_id[6:14]}"`.
  - Else any part matching a UUID `[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}` → `"Slide {slide_id[6:14]}"`.
  - Else `PurePosixPath(p).stem`, so CMU-1 is unchanged.
  - `slide_registry.py:125` becomes `display_name=public_display_name(rel, slide_id)` (`rel` and `slide_id` exist at :121-122). The rule is not configurable, and the frontend is unchanged. It lands first in 06-01, before any TCGA slide.
- **D-50 (leak test):** a synthetic TIFF at `<data_dir>/tcga_nsclc/slides/<uuid>/TCGA-Z9-A001-01Z-00-DX1.<UUID>.tif` (plus a corrupt `.svs` sibling) is queried via `/api/health`, `/api/slides`, `/api/slides/{id}`, `/api/slides/{id}/analysis-status`, `/api/slides/{id}/patch-extractions` and the corrupt-file error path. No body may contain the barcode, the UUID, the file name or `tcga_nsclc/`.
- **D-51 (texts in `tcga_nsclc.py`):**
  - `TCGA_ACKNOWLEDGEMENT` = "The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga."
  - `GDC_CITATION` = Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.
  - `ATTRIBUTION_TEMPLATE` = "Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release {release} (dbGaP {dbgap})." (DATASET §6).
  - The YAML carries them into `TaskConfig.extra`; D-32 is the channel to Phases 7, 10 and 15.
- **D-52 (docs):**
  - New `docs/dataset-tcga-nsclc.md`, the single runbook: cohort definition, label rule, codes, commands, policy, measured throughput with its honesty level, acknowledgement, "restart the backend after downloads", "keep `WSI_DATA_DIR=data/raw`".
  - README section "Acknowledgements & data".
  - Links from `experiments/README.md` and `docs/DEV_GUIDE.md` §Experiments.

### K. Errors, exit codes, config
- **D-53:** `GdcError`, `SelectionError`, `SelectionInvariantError`, `DownloadError`, `QcError` carry a `.code` ∈ {`E_GDC_UNAVAILABLE, E_GDC_PAGINATION, E_RELEASE_MISMATCH, E_METADATA_TAMPERED, E_METADATA_INCONSISTENT, E_METADATA_DRIFT, E_UNKNOWN_ANNOTATION_CATEGORY, E_SITE_SLUG_COLLISION, E_HEADERS_MISSING, E_FRAME_TOO_SMALL, E_TEST_UNREACHABLE, E_INVARIANT, E_NOT_REPRODUCIBLE, E_RANGE_UNSUPPORTED, E_DISK_SPACE, E_MD5_MISMATCH, E_NETWORK, E_NOT_REPLACEABLE`}.
- **D-54 (CLI exit codes):** 0 ok · 1 partial failure · 2 usage/config/synthetic guard/not replaceable · 3 disk · 4 release mismatch · 5 GDC unavailable · 6 pagination · 7 not reproducible.
- **D-55 (config):** the only new env var is `WSI_GDC_API_URL`, read by `gdc.py` and the CLIs, never by backend `Settings`.

### Claude's Discretion
- Helper decomposition, private dataclass names beyond those locked above, progress printing.
- The synthetic GDC fixture generator (`src/ai/tests/gdc_fixtures.py`, uuid5 IDs, `TCGA-Z*` barcodes, deliberately swapped TSS codes) and the stdlib fake GDC HTTP server.
- Probe chunking within the D-17 caps; the YAML emitter (template vs `safe_dump(sort_keys=False)`), as long as `verify` is byte-stable.
- Contact-sheet layout within D-44; a memory guard for huge thumbnail levels; an optional human-readable `frame_summary.md`.
</decisions>

<plan_breakdown>
## Plan Breakdown

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"` (always quoted). `PY="$REPO/src/backend/.venv/bin/python"`.

### 06-01 — `wsi_ai.datasets.gdc` + `build_selection.py`: freeze, label rule, exclusions, institutions, balanced draw + reserve, test/fold, CSV + task YAML, redaction
- **Objective:** A deterministic, torch-free metadata→cohort builder, proven on synthetic fixtures. Freeze the real GDC metadata and build the real frame. Close the display-name leak before any TCGA slide lands.
- **Requirements:** DATA-01 (I,S; plus a real freeze), DATA-02 (I,S; R after the draw in 06-02), DATA-06 (API part).
- **Files:**
  - Create: `src/ai/wsi_ai/datasets/{__init__,gdc,institutions,tcga_nsclc,selection,cohort_io}.py`; `experiments/datasets/tcga_nsclc/build_selection.py`; `src/ai/tests/{gdc_fixtures.py,test_datasets_gdc.py,test_datasets_institutions.py,test_datasets_selection.py,test_datasets_label_csv_loaders.py,test_datasets_torch_free.py,test_slide_display_name.py}`; `src/backend/tests/test_tcga_redaction.py`; `experiments/tests/{fake_gdc_server.py,test_tcga_nsclc_selection_cli.py}`. The fake server implements every endpoint, including `/data/{id}` with Range and fault injection, so 06-02 never edits it.
  - Modify: `src/ai/wsi_ai/slide_identity.py`, `src/backend/app/services/slide_registry.py` (:125), `src/ai/pyproject.toml`, `src/ai/wsi_ai/__init__.py` (docstring).
- **Tasks:**
  1. D-49/D-50 redaction. *Verify:* `test_slide_display_name.py` and `test_tcga_redaction.py` pass; the backend suite stays green.
  2. Package skeleton, httpx dependency, torch-free subprocess test (D-01, D-03). *Verify:* `test_datasets_torch_free`.
  3. `gdc.py` (D-05, D-36 parser, `md5_file`). *Verify:* `httpx.MockTransport` tests.
  4. `institutions.py` (D-14, D-15). *Verify:* the institution tests.
  5. `tcga_nsclc.py` constants (every `Reason`, `SelectionConfig`, texts, `PREPARE_FAILURE_REASONS`, `public_dataset_summary`) and `selection.build_frame` (D-09..D-13, D-20). *Verify:* the label/exclusion tests.
  6. `draw_selection`, test set, `fold`, invariants, both magnification policies on synthetic headers (D-19, D-21..D-26). *Verify:* the draw tests.
  7. `cohort_io` writers, sha256 files, `cohort_id`, YAML generation, synthetic guard (D-27..D-33, D-08). *Verify:* the byte-identity and loader-acceptance tests.
  8. CLI `freeze|frame|draw|verify` (D-06, D-07, D-54). *Verify:* the experiments CLI test against the fake server.
  9. **Real (approval; ≈3 MB):** `freeze` + `frame` on live GDC. Reconcile `ANNOTATION_*` and `INSTITUTION_ALIASES` with the frozen strings (code + test change), and explain every `expected_vs_actual` difference in `docs/dataset-tcga-nsclc.md`.
- **Tests to add:**
  - `test_datasets_gdc.py`: `test_dx_files_filter_matches_research_json`, `test_cases_filter_uses_files_prefix`, `test_query_paginates_until_total`, `test_query_short_pagination_raises`, `test_parse_release`, `test_parse_content_range_with_and_without_bytes_prefix`, `test_parse_content_range_rejects_garbage`, `test_manifest_tsv_parse`, `test_md5_file_matches_hashlib`, `test_client_headers_user_agent_identity_encoding_never_head`.
  - `test_datasets_institutions.py`: `test_aliases_merge_oicr_fox_chase_st_joseph`, `test_mayo_rochester_and_washu_mayo_distinct`, `test_site_slug_abs_iupui`, `test_slug_collision_raises`.
  - `test_datasets_selection.py`:
    - labels and exclusions: `test_label_from_project_id_not_filename` (swapped TSS code in the barcode leaves the label unchanged), `test_non_primary_diagnosis_rows_ignored`, `test_morph_outside_allowlist_X_MORPH`, `test_mixed_morph_excluded`, `test_metastasis_mimic_default_and_flag`, `test_recurrent_sample_X_SAMPLE_TYPE`, `test_file_name_inconsistency_X_META_INCOMPLETE`, `test_annotation_exclude_keep_and_redaction`, `test_unknown_annotation_category_fails_closed`, `test_one_slide_lowest_dx_then_filename_X_EXTRA_SLIDE`, `test_single_class_site_X_SITE_SINGLE_CLASS`;
    - draw: `test_hash_rank_independent_of_pythonhashseed` (subprocess with two seeds), `test_draw_balanced_per_site_exact_target`, `test_top_up_largest_sites_first`, `test_trim_when_over_target`, `test_reserve_disjoint_two_per_unit`, `test_test_split_whole_sites_exact_per_class`, `test_fold_column_site_disjoint_balanced_no_repeat_columns`, `test_split_val_is_fold0_test_fold_empty`, `test_balance_policy_balances_mag_within_site`, `test_40x_only_X_MAG20`, `test_auto_policy_rule_threshold`, `test_headers_required_E_HEADERS_MISSING`, `test_frame_too_small_raises`, `test_seed_changes_selection`, `test_invariants_detect_injected_leak`;
    - artifacts: `test_frozen_metadata_tamper_detected`, `test_outputs_byte_identical_two_runs`, `test_outputs_contain_no_timestamps_or_abs_paths`, `test_synthetic_metadata_cannot_write_canonical_task_config`.
  - `test_datasets_label_csv_loaders.py`:
    - `test_label_csv_loads_with_load_task_config_and_load_labeled_dataset` (with `data_dir`: slide_id ↔ slide_ref);
    - `test_predefined_make_split_accepts_builder_output`;
    - `test_site_preserved_kfold_accepts_fold_column` (Phase 5 API names; adapt to 05-PLAN);
    - `test_task_yaml_extra_has_provenance_ack_display_names`;
    - `test_public_dataset_summary_has_no_paths_barcodes_uuids`.
  - `test_datasets_torch_free.py`: `test_datasets_modules_import_no_heavy_deps`.
  - `test_slide_display_name.py`: `test_tcga_barcode_redacted`, `test_uuid_only_redacted`, `test_cmu1_unchanged`.
  - `src/backend/tests/test_tcga_redaction.py`: `test_tcga_display_name_redacted_in_list_and_metadata`, `test_no_barcode_uuid_filename_or_path_in_api_bodies`, `test_non_tcga_names_unchanged`.
  - `experiments/tests/test_tcga_nsclc_selection_cli.py`: `test_freeze_against_fake_gdc_and_release_guard`, `test_draw_then_verify_exit0_and_tamper_exit7`, `test_cohort_paths_gitignore_rules` (`git check-ignore`: `data/raw/tcga_nsclc/*` and `data/staging/*` ignored; the YAML and `SHA256SUMS.v1` not ignored; skip if git is absent).
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_datasets_gdc.py tests/test_datasets_institutions.py tests/test_datasets_selection.py tests/test_datasets_label_csv_loaders.py tests/test_datasets_torch_free.py tests/test_slide_display_name.py -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - Real: `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/build_selection.py freeze && "$PY" experiments/datasets/tcga_nsclc/build_selection.py frame`
- **Done when:** the new tests pass and the existing suites are green; `/api/slides` never shows a barcode; `data/raw/tcga_nsclc/metadata/freeze_v1.json` and `manifest/frame_v1.csv` exist with explained counts.
- **Wave:** 1, in parallel with 06-02 tasks 1–5 (the D-13/D-27/D-43 schemas are the contract). Task 9 precedes 06-02 task 6.

### 06-02 — Header probe + downloader (Range resume, MD5, atomic publish, sidecars, disk guard, JSONL log) + real draw + `--limit 2` pilot
- **Objective:** Measure the frame's scan heterogeneity without pixels, apply the magnification policy, freeze the real selection, and prove the downloader on two real slides.
- **Requirements:** DATA-03 (I,R), DATA-04 (I,S; R pilot), DATA-02 (R: real draw + verify).
- **Files:** create `src/ai/wsi_ai/datasets/{tiff_header,header_probe,download}.py`, `experiments/datasets/tcga_nsclc/{probe_headers,download}.py`, `src/ai/tests/{test_datasets_tiff_header.py,test_datasets_download.py}`, `experiments/tests/test_tcga_nsclc_download_cli.py`.
- **Tasks:**
  1. `tiff_header.py` (D-16). *Verify:* tifffile-generated classic and BigTIFF files with Aperio descriptions, plus the exact DATASET §4.1 string.
  2. `header_probe.py` (D-17). *Verify:* the bounded-bytes and abort-on-200 tests.
  3. `probe_headers.py run|finalize` (D-18). *Verify:* the CLI resume/finalize test.
  4. `download.py` engine (D-34..D-39). *Verify:* the fault-injection unit tests.
  5. `download.py fetch|status|prune` (D-40). *Verify:* the kill-midway / resume / idempotent-rerun test.
  6. **Real (approval):**
     - `probe_headers.py run` → `finalize`;
     - review `header_summary_v1.json` (Q-B);
     - `build_selection.py draw --cohort-size 150 --mag-policy auto` (or the user's choice) → `verify`;
     - commit `SHA256SUMS.v1` and the YAML;
     - `download.py fetch --limit 2` → `status`;
     - record MB/s and ETA (level R) in the runbook and cross-check them with Phase 4's `experiments/benchmarks/*.json` (SPK-04).
- **Tests to add:**
  - `test_datasets_tiff_header.py`: `test_parse_prefix_le_be`, `test_parse_bigtiff_prefix`, `test_ifd_finds_tag_270_and_259`, `test_parse_aperio_jpeg_description`, `test_parse_aperio_j2k_mirax_description`, `test_classify_magnification_ranges`, `test_appmag_mpp_mismatch_flag`, `test_probe_uses_range_and_bounded_bytes`, `test_probe_aborts_on_200_full_body`, `test_probe_retries_then_error_record`.
  - `test_datasets_download.py`:
    - `test_fresh_download_md5_and_atomic_publish`, `test_resume_uses_range_offset`, `test_content_range_without_bytes_prefix`, `test_200_instead_of_206_restarts`, `test_offset_mismatch_restarts`, `test_416_full_part_verifies`, `test_md5_mismatch_three_restarts_then_X_QC_MD5`, `test_429_5xx_backoff_injected_sleep`, `test_404_X_QC_UNAVAILABLE`, `test_metadata_drift_size_or_content_md5`;
    - `test_skip_when_sidecar_matches`, `test_adopt_existing_without_sidecar`, `test_reverify_rehashes`, `test_disk_guard_refuses`, `test_dry_run_writes_nothing`, `test_limit_n`, `test_concurrency_bounds`, `test_jsonl_event_schema_no_filenames`, `test_part_file_never_discovered_by_registry_extension_rule`.
  - `test_tcga_nsclc_download_cli.py`: `test_fetch_interrupt_resume_idempotent`, `test_fetch_dry_run_and_limit`, `test_status_and_prune_dry_run`, `test_probe_headers_resume_and_finalize_canonical`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_datasets_tiff_header.py tests/test_datasets_download.py -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - Real: `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/probe_headers.py run --concurrency 4 && "$PY" experiments/datasets/tcga_nsclc/probe_headers.py finalize && "$PY" experiments/datasets/tcga_nsclc/build_selection.py draw --cohort-size 150 --mag-policy auto && "$PY" experiments/datasets/tcga_nsclc/build_selection.py verify && "$PY" experiments/datasets/tcga_nsclc/download.py fetch --limit 2 && "$PY" experiments/datasets/tcga_nsclc/download.py status`
- **Done when:** `headers_v1.jsonl` covers 100% of the frame (errors → `X_QC_HEADER`); the policy is recorded; `verify` exits 0; two real slides are `verified` with sidecars; MB/s is recorded.
- **Wave:** tasks 1–5 in wave 1 (parallel with 06-01). Task 6 after 06-01 task 9. 06-02 precedes 06-03 task 7.

### 06-03 — QC, contact sheet, confounder tables, reserve replacement, acknowledgement docs; full download by the user
- **Objective:** Turn the downloaded slides into a QC'd, replacement-complete, documented cohort that Phase 7 consumes unchanged.
- **Requirements:** DATA-05 (I,R), DATA-06 (docs, I), DATA-04 (R, full run), DATA-02 (R, post-replacement verify).
- **Files:**
  - Create: `src/ai/wsi_ai/datasets/{slide_qc,replacement}.py`, `experiments/datasets/tcga_nsclc/qc_slides.py`, `src/ai/tests/{test_datasets_qc.py,test_datasets_replacement.py,test_datasets_docs.py}`, `experiments/tests/test_tcga_nsclc_qc_cli.py`, `docs/dataset-tcga-nsclc.md`.
  - Modify: `experiments/datasets/tcga_nsclc/build_selection.py` (`--qc-failures`), `README.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md` §On-disk artifacts, `docs/DECISIONS.md`, `docs/TODO.md`, `experiments/README.md`, `data/raw/README.txt`, `AGENTS.md`, `.planning/REQUIREMENTS.md` (traceability).
- **Tasks:**
  1. `qc_slide` + tissue estimate + `slides_qc.csv` (D-41..D-43). *Verify:* fake-slide unit tests plus one real TIFF from `make_textured_tiff`.
  2. Contact sheet + manual-review template (D-44). *Verify:* the page count, blinded captions and no-overwrite tests.
  3. Confounder tables (D-45). *Verify:* the counts and warning test.
  4. Failure intake + `add-failure` + `apply_qc_replacements` + `draw --qc-failures` (D-46, D-47). *Verify:* the replacement tests and a determinism rerun.
  5. `qc_slides.py run|add-failure|finalize` (D-48). *Verify:* the E2E experiments test: synthetic slide fails QC → draw with failures → fake-server fetch of the replacement → QC pass → finalize complete → verify 0.
  6. Docs + ADR (D-51, D-52). *Verify:* `test_datasets_docs`.
  7. **Real (user + executor):**
     - the user runs `download.py fetch --concurrency 3` (≈127 GB);
     - `qc_slides.py run --contact-sheet`;
     - the user fills `manual_review.csv`;
     - repeat the D-48 loop until `finalize` reports complete;
     - `verify`;
     - loader acceptance with `require_files=True`;
     - commit the final `SHA256SUMS.v1` + YAML and update the traceability.
- **Tests to add:**
  - `test_datasets_qc.py`: `test_qc_pass_from_properties`, `test_qc_no_mpp`, `test_qc_mpp_out_of_range`, `test_qc_mag_mismatch`, `test_qc_unopenable_corrupt_file`, `test_qc_low_tissue`, `test_qc_grid_cap_flag`, `test_qc_real_tiff_open_path` (assert only the fields present; whether a synthetic Aperio description yields `openslide.mpp-x` is UNVERIFIED), `test_contact_sheet_pages_and_blinded_captions`, `test_manual_review_template_not_overwritten`, `test_confounder_tables_and_class_exclusive_warning`, `test_slides_qc_csv_columns_canonical_no_timestamps`.
  - `test_datasets_replacement.py`: `test_next_reserve_same_unit_and_class`, `test_replacement_inherits_split_and_fold`, `test_failed_reserve_skips_to_next`, `test_reserve_exhausted_X_BALANCE_DROP_keeps_balance`, `test_replacements_deterministic`, `test_download_and_external_failures_merged`, `test_prepare_code_mapping_and_not_replaceable_refused`.
  - `test_datasets_docs.py`: `test_acknowledgement_and_citation_in_readme_and_dataset_doc`, `test_yaml_ack_equals_constant`.
  - `test_tcga_nsclc_qc_cli.py`: `test_qc_replacement_loop_end_to_end`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx playwright test`
  - Real: `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/qc_slides.py finalize && "$PY" experiments/datasets/tcga_nsclc/build_selection.py verify && "$PY" -c "from pathlib import Path; from wsi_ai.tasks.task_config import load_task_config; from wsi_ai.tasks.labels import load_labeled_dataset; t=load_task_config('experiments/configs/tcga_nsclc_luad_lusc.yaml'); print(load_labeled_dataset(t.dataset_manifest,t,data_dir=Path('data/raw'),require_files=True).summary())"`
- **Done when:** `qc_final_v1.json` is `complete`; `replacements_v1.csv` explains every replacement; the confounder tables exist; docs + ADR are merged; all suites are green.
- **Wave:** 2. Tasks 1–6 start when the 06-01 code is merged. Task 7 needs 06-02 task 6 and the user's full download. The download can overlap Phase 11 (ROADMAP parallel track).
</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced** (PAPER.md §2, Table 1). The paper's stratified 5-fold CV and leakage controls (split before any transform, duplicate screening before folds, training-only statistics) become:
- 5 site-preserved folds, frozen in the label CSV **before any feature extraction** (Phases 7–8);
- one DX slide per patient + patient grouping, in place of image-level duplicate screening;
- a held-out, site-disjoint test set that this phase assigns and never opens.

**Deviations (PAPER.md §8):**
- **P1:** WSI instead of CT, and 2 classes instead of 4. Normal is impossible: every TCGA lung normal is frozen, and 0 FFPE DX normals exist (DATASET §9). Large-cell carcinoma has no TCGA project; 8072/3 "SCC, large cell, nonkeratinizing" is a squamous variant and stays in LUSC.
- **P3:** a site-disjoint test (≈30 patients) evaluated once in Phase 16.
- **P4:** TCGA case grouping plus **institution-level** sites. TSS codes are project-specific (33 LUAD / 35 LUSC codes, no overlap), which makes a code a perfect label proxy (DATASET §3.2).
- Draw seed 1337 (R-09) vs the paper's CV seed 42: different operations, documented. Hash-rank ordering (D-21) replaces `random.Random` for cross-version reproducibility.
- No augmentation: P5 is handled in Phases 7/9 (R-24).

**Reference values:** paper 1,535 CT images (631/337/187/260), augmented to 900/class. Our pool (DR46, M): 1,053 DX slides / 956 patients / 823.7 GB. v1: 150 patients ≈127 GB (E); fallback 100 ≈89 GB. Header sample n=49 (M): 46 at 40×, 3 at 20× (all LUSC); JPEG + J2K (MIRAX). Test n=30 → accuracy CI ±11–13 pp, AUC ±0.08–0.14 (DATASET §7.2); these figures go into the runbook.

**Honesty wording for this phase:** builder/downloader IMPLEMENTED + SYNTHETIC-TESTED; cohort REAL-VERIFIED (present, MD5-verified, QC'd); "no classification performance exists yet".
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, decisions, requirements
- `.planning/ROADMAP.md` §Phase 6 — goal, success criteria 1–4, plans 06-01..03, user actions.
- `.planning/REQUIREMENTS.md` §Cohort data (DATA-01..06), honesty levels; §v2 (DMU, V2-02/03/07).
- `.planning/research/SUMMARY.md` — R-03, R-04, R-09, R-10, R-17, R-23, R-24; Q-A, Q-B, Q-G.
- `.planning/PROJECT.md` §Constraints (data governance, honesty, weights/models).

### Dataset research (primary spec)
- `.planning/research/DATASET.md` — all of it: §1 queries/counts, §2 label/exclusions, §3 barcodes/sites, §4 headers/MPP blocker/patches/disk, §5 GDC behaviour/downloader/layout, §6 acknowledgement wording, §7 draw/CI tables, §8 label CSV/YAML, §9 Normal exclusion, §10–12.
- `.planning/research/EVALUATION.md` §3.1–§3.3 — cohort facts, split protocol, test-once mechanism (institution count differs; D-14).
- `.planning/research/CODEBASE-INTEGRATION.md` §1 (invariants), §2.1 (tasks/labels/k-fold), §2.9 (experiments), §5 (compatibility).
- `.planning/research/PAPER.md` §2, §8; `docs/s44163-026-01492-w.pdf` pp. 6–9, Table 1 (untracked local file).
- `.planning/research/REPORT-UI.md` §3.2 (`class_display_names`); `.planning/research/GENERATION-SAFETY.md` §5.1 (task_id example), §5.2 (barcodes never sent to the LLM).

### Neighbouring phase contracts
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-02 (consumed inputs), D-07 (failure codes → reserve tool), D-08 (pilot uses `mag_class`/`compression`), D-12 (repeat 0 from the `fold` column), D-33 (no `TCGA-` in the slide API).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` 08-03 task 4 (40× slide chosen from `slides_qc.csv`).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` (`tasks.tcga_nsclc_luad_lusc` placeholder); `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` (TCGA acknowledgement copied from DATA-06).

### Code contracts (read before changing)
- `src/ai/wsi_ai/tasks/labels.py`, `src/ai/wsi_ai/tasks/task_config.py`, `src/ai/wsi_ai/tasks/splits.py` (as changed by Phase 5).
- `src/ai/wsi_ai/slide_identity.py`, `src/backend/app/services/slide_registry.py`, `src/backend/app/services/slide_manager.py`, `src/backend/app/api/routes/slides.py`, `src/backend/app/schemas/slides.py`.
- `src/ai/wsi_ai/imaging/{tissue_detection,patch_sampling,patch_extraction}.py`.
- `experiments/prepare_features.py`, `experiments/tests/test_experiment_scripts.py`, `experiments/configs/task_template.yaml`, `experiments/README.md`, `data/raw/README.txt`.
- `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py`, `src/backend/tests/test_analysis_api.py`.

### Project docs and ADRs
- `AGENTS.md`, `docs/TODO.md`, `docs/DEV_GUIDE.md` (§Configuration, §Experiments), `docs/ARCHITECTURE.md` §On-disk artifacts.
- `docs/DECISIONS.md` ADR-1 (opaque slide_id), ADR-15 (resolution-aware extraction), ADR-23 (explicit task/label contracts).

### Created by earlier phases (must exist before execution)
- Phase 4: `.planning/phases/04-*/04-CONTEXT.md` (not present on 2026-09-28); the `.gitignore` `data/*` rule (HYG-01); `PatchExtractionConfig.mpp_tolerance` + the candidate-cap exception (HYG-02, 04-02); `experiments/benchmarks/*.json` GDC/J2K spike (SPK-04; name set by 04-04).
- Phase 5: `.planning/phases/05-*/05-CONTEXT.md` (not present on 2026-09-28); `make_cv_split`/`CVConfig`, `site_preserved_kfold`, first-class `site_id`/`fold`, `TaskConfig.to_dict()` with `extra` (CV-01..03).
</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `compute_slide_id` / `is_valid_slide_id` (`src/ai/wsi_ai/slide_identity.py:23-29,38-39`): the same function the registry uses (`slide_registry.py:25,121-122`).
- Acceptance oracle for builder output: `load_task_config` (`task_config.py:174-186`) and `load_labeled_dataset` (`labels.py:94-218`). With `data_dir` it checks `slide_id == compute_slide_id(slide_ref)` (`:164-170`); with `require_files` it checks existence (`:171-172`).
- `make_split` + `predefined` (`splits.py:89-101,123-137`) requires a `split` on every row (`:124-126`); the builder always emits one.
- QC tissue estimate: `read_thumbnail` (`tissue_detection.py:287`), `detect_tissue` (`:122`), `TissueDetectionConfig` (`:54`, thumbnail 1024 at `:61`), `PatchGridConfig` / `generate_patch_grid` (`patch_sampling.py:33,70`; result fields `total_candidates`, `accepted_count`), `PatchExtractionConfig` (`patch_extraction.py:51-98`; positional order output_width, output_height, resolution_mode, target_mpp_x, target_mpp_y).
- Fixtures: `make_textured_tiff` (`src/ai/tests/conftest.py:31`), `REPO_ROOT` (`:25`); `make_pyramidal_tiff` / `make_corrupt_svs` / `data_dir` (`src/backend/tests/conftest.py:22,46,53`); the subprocess `run()` helper (`experiments/tests/test_experiment_scripts.py:32`, `EXPERIMENTS`/`REPO` at `:25-26`).

### Established Patterns
- CLIs: argparse `main(argv) -> int`, `--report` JSON, per-item failures reported and never silently replaced (`experiments/prepare_features.py:1-20,86-109`).
- Labels: explicit metadata only; unknown columns go to `extra` (`labels.py:128,183`); sha256 over raw bytes (`:108-109`); `utf-8-sig` decoding (`:110`); patient label-consistency check (`:187-199`).
- Task extras: unknown YAML keys → `TaskConfig.extra` (`task_config.py:120-136`); `dataset_manifest` resolves against the config dir (`:113-118`); `to_dict()` drops `extra` (`:79-92`) until CV-02. `task_id` pattern `task_config.py:29` accepts `tcga_nsclc_luad_lusc`.
- Torch-free promise: `src/ai/wsi_ai/__init__.py:14-16`. The API guard is a subprocess test (`src/backend/tests/test_analysis_api.py:178-196`, assert at `:191`).
- Error sanitising: OpenSlide errors become path-free messages (`slide_manager.py:134-140`); `classify_error` (`analysis_worker.py:136`); job `public_dict` omits the spec (`workers/job_store.py:91-109`).

### Integration Points (verified by reading)
- **DATA-06 leak today:** `slide_registry.py:125` sets `display_name=path.stem`. It is served by `SlideSummary` (`schemas/slides.py:34`) and `SlideMetadata` (`:41`; set at `slide_manager.py:205`), and rendered by `StatusBar.tsx:14`, `SlideBrowser.tsx:54` and `MetadataPanel.tsx:20`. Sorting by `display_name` (`slide_registry.py:91`) changes order for redacted names (harmless). `SlideMetadata` exposes only whitelisted OpenSlide properties (`slide_manager.py:202-215`), so no raw `aperio.*`/ImageDescription is served.
- **Registry discovery:** walks all of `data_dir` (`slide_registry.py:77-89`); accepts only `.svs/.tif/.tiff` (`:32,79-81`), so `.part/.json/.csv/.png/.jsonl` are safe. Its cache is keyed on the **top-level** dir mtime (`:69-70`), so a running backend misses new nested slides until restart (documented; fix deferred).
- `/api/health` returns the absolute `data_dir` (`api/routes/slides.py:25`, `schemas/slides.py:28`): no TCGA content, outside DATA-06, deferred. `/api/models` exposes only `ModelInfo` fields (`schemas/analysis.py:60-72`), with no paths.
- Dependencies: `src/ai/pyproject.toml:11-19` has no httpx; it is only in backend `[dev]` (`src/backend/pyproject.toml:30`) → D-03. tifffile is in wsi-ai `dev` (`src/ai/pyproject.toml:30`).
- Ignore rules: `.gitignore:225-231` covers only `data/raw/*` (+ `!README.txt`), `processed/`, `cache/`, `models/`, `jobs/`; `data/staging/` depends on HYG-01.
- Backend default `data_dir = ../../data/raw` (`core/config.py:31`), so `slide_ref` must stay relative to `data/raw`.
- **Phase 7 consumer:** `prepare_features.py:109` calls `load_labeled_dataset(..., require_files=True)` on `task.dataset_manifest` (`:106-108`). The D-31 YAML plugs in unchanged, with `--target-mpp 0.5 --output-size 256` + the Phase 4 tolerance.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| GDC is past DR46 at freeze time (it serves only the current release) | Counts and labels differ from the research | `--expect-release`/`--accept-release`; the release is recorded everywhere, never hard-coded; ADR notes the drift | `freeze` exit 4; `expected_vs_actual` |
| Annotation category spellings differ from DATASET's names | Wrong exclusions | Fail-closed `E_UNKNOWN_ANNOTATION_CATEGORY`; reconcile after freeze; 47-patient check | Builder error; count check |
| Institution merge/split errors | Site leakage across partitions | Alias + KEEP_DISTINCT tables; printed table; slug-collision error; 39/29/28 check | `frame` output; `summary_v1.json` |
| Magnification/scanner/compression correlated with class (20× seen only in LUSC) | Batch shortcut inflates Phase 7 metrics | Whole-frame probe; `balance`/`40x_only`; confounder tables; strata columns | `header_summary_v1.json`, `confounders_v1.md` warnings |
| Non-determinism (dict order, floats, YAML, timestamps, Python-version RNG) | Success criterion 1 fails | Canonical writers; hash-rank ordering (D-21); `verify`; two-run and PYTHONHASHSEED tests | `verify` exit 7 |
| TCGA names in the app (`slide_registry.py:125`); Phase 4 spike slides land before 06-01 task 1 | DATA-06 violation; class hint via TSS code | D-49 lands first in 06-01; Phase 7 D-33 re-checks | `test_tcga_redaction.py` |
| gzip/Content-Encoding on `/data` breaks Range offsets or MD5 | Corrupt resumes | `Accept-Encoding: identity`; `iter_raw`; MD5 of the final bytes | MD5 verify; resume tests |
| Metadata drift for a file (size/MD5 changed or redacted) | A different file than frozen is downloaded | Content-Range/Content-MD5 checks → `E_METADATA_DRIFT`; 404 → `X_QC_UNAVAILABLE` → replacement | Failures CSV |
| GDC throughput/latency/outages (1.4–60 s per small request) | Download takes hours to days | Range resume, idempotent reruns, 2–4 parallel, overnight runs, `status` ETA | `download.jsonl`, `download_status.json` |
| Disk exhaustion (≈127 GB + ≈15 GB features later) | Failed writes | Disk guard (10% margin); atomic publish; `.part` never discovered | Exit 3; `disk_guard` event |
| ntfs3 fsync/rename semantics (UNVERIFIED) | Partial publish after a crash | Sidecar written after `os.replace`; skip needs size + sidecar; `--reverify` | Pilot; adopt/skip tests |
| J2K (MIRAX) slides fail or decode slowly | Class/site-correlated QC losses | SPK-04 checked first; within-unit replacement; per-class failure counts | `slides_qc.csv` failures by class |
| Reserve exhausted in small strata | Cohort < 75+75 | `X_BALANCE_DROP` keeps balance; summary warning | `summary_v1.json` |
| Tissue threshold flags small biopsies; pen marks counted as tissue | Exclusion bias / noisy bags | Label-blind thresholds; blinded contact sheet; pen filter deferred | Contact sheet; `X_QC_TISSUE` by class |
| Phase 4/5 API names differ from those assumed (`mpp_tolerance`, cap error, `site_preserved_kfold`, `LabeledSample.site_id`) | Loader or QC integration breaks | Loader-acceptance tests adapt to 04/05-PLAN names; nothing re-implemented here | `test_site_preserved_kfold_accepts_fold_column` |
| `data/staging/` committed if HYG-01 has not landed | Slide leak into git | Depend on HYG-01; gitignore test | `test_cohort_paths_gitignore_rules` |
| `file_size_bytes` in the slide API is a quasi-identifier matchable to GDC metadata | Barcode re-linkable by a determined user (not a person identifier) | Accepted and documented; TCGA barcodes are de-identified | Runbook note |
| Synthetic fixtures mistaken for the cohort | Honesty breach | D-08 guard; `dataset.synthetic` | `test_synthetic_metadata_cannot_write_canonical_task_config` |
</risks>

<user_actions>
## User Actions & Approvals

1. **Q-A, cohort size.** Default **150** (`--cohort-size 150`: 75+75, cap 3, ≈127 GB); alternative 100 (≈89 GB). Blocks the real `draw` (06-02 task 6).
2. **Q-B, magnification policy.** Decided after the probe. Default `--mag-policy auto` (`balance` if ≥ 5 balanced 20× pairs, else `40x_only`); the user may override after reading `qc/header_summary_v1.json`. Blocks the real `draw`.
3. **Q-G, commit manifests.** Default **no**: commit only the builder, `SHA256SUMS.v1` and the generated YAML. Blocks nothing.
4. **GDC release drift.** If GDC has moved past DR46, the default is to accept the current release (`--accept-release`) and record it in the ADR. Blocks `freeze`.
5. **Approve network-light steps** (or run them yourself): `build_selection.py freeze` (≈3 MB) and `probe_headers.py run` (≈794 files × ≤ 4 Range reads, < 64 KiB each; ≈0.3–3.5 h). Blocks 06-01 task 9 and 06-02 task 6.
6. **Pilot download** `download.py fetch --limit 2` (≈1.5 GB): run or approve. Blocks the DATA-04 pilot evidence.
7. **Full download** `download.py fetch --concurrency 3` (≈127 GB; hours; resumable; overnight while Phase 11 proceeds). Blocks DATA-04/05 at R, the phase exit and all of Phase 7.
8. **Manual QC review:** inspect `qc/contact_sheet_p*.png` (blinded) and fill `qc/manual_review.csv`. Blocks `finalize` and the phase exit.
9. **Defaults applied without asking** (flags change them): exclude the metastasis-mimic morphologies (3 patients; `--keep-metastasis-mimic`); quarantine QC-failed files via `download.py prune --apply`, never deleting them.
10. **Optional:** add `WSI_GDC_API_URL=https://api.gdc.cancer.gov` to `.env.example` (agents are denied that file; the CLI flag suffices).
11. **No installs and no weights** in this phase. **Restart the backend** after downloads so the registry lists the new slides.
</user_actions>

<exit_checklist>
## Exit Checklist

| Req | Evidence at target level |
|---|---|
| **DATA-01** (I,S) | `test_datasets_gdc.py` and the label/exclusion/annotation tests in `test_datasets_selection.py` pass. Real: `data/raw/tcga_nsclc/metadata/freeze_v1.json` records the release and every sha256; `expected_vs_actual` is explained in `docs/dataset-tcga-nsclc.md` |
| **DATA-02** (I,S,R) | The draw/invariant/determinism tests and `test_datasets_label_csv_loaders.py` (existing loaders, `predefined`, Phase 5 `site_preserved_kfold`) pass. Real: `build_selection.py verify` exits 0 after the final replacements; `SHA256SUMS.v1` is committed; the summary shows LUAD == LUSC per partition, fold and site, a 15+15 whole-institution test set, and 75+75 or documented `X_BALANCE_DROP` rows |
| **DATA-03** (I,R) | `test_datasets_tiff_header.py` passes. Real: `qc/headers_v1.jsonl` covers 100% of `frame_v1.csv`; `qc/header_summary_v1.json` has the mag × class and scanner × class tables; `summary_v1.json.magnification_policy` holds requested/applied/rule; the ADR records the policy |
| **DATA-04** (I,S,R) | `test_datasets_download.py` and `test_tcga_nsclc_download_cli.py` pass. Real: pilot MB/s in the runbook; `download.py status` shows `verified == selected`, `failed == 0`; every `.verified.json` md5 equals the manifest md5 |
| **DATA-05** (I,R) | `test_datasets_qc.py`, `test_datasets_replacement.py` and `test_tcga_nsclc_qc_cli.py` pass. Real: `qc/slides_qc.csv` covers 100% of selected slides with `qc_status=pass`; `manifest/replacements_v1.csv` logs every failure; `qc/manual_review.csv` has no blank decision; `qc/confounders_v1.md` exists; `qc/qc_final_v1.json` is `complete` |
| **DATA-06** (I) | `test_tcga_redaction.py`, `test_slide_display_name.py`, `test_datasets_docs.py` and `test_public_dataset_summary_has_no_paths_barcodes_uuids` pass. README and runbook carry the exact acknowledgement + GDC citation; the YAML `acknowledgement` equals the constant. The PDF footer is a tracked forward dependency (Phase 15 RPT) |

- **Suites:** all green at the Phase 5 exit baseline (Phase 4 start: wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1). Expected additions ≈ +99 wsi_ai, +3 backend, +7 experiments; exact counts are recorded in `AGENTS.md` and `docs/TODO.md`. The torch-free API test and `test_datasets_modules_import_no_heavy_deps` pass.
- **Docs updated:** `README.md`, `docs/dataset-tcga-nsclc.md` (new), `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md` §On-disk artifacts (`data/raw/tcga_nsclc/…`, `data/staging/`), `docs/TODO.md`, `experiments/README.md` (real-data steps point to the TCGA flow), `data/raw/README.txt`, `AGENTS.md` (convention "TCGA names/paths never exposed"; cohort CLIs; counts), `.planning/REQUIREMENTS.md` traceability with the levels actually reached.
- **ADR:** `docs/DECISIONS.md` ADR-NN, the next free number at landing; do not reuse ADR-25, which ROADMAP 14-03 reserves. Title: "TCGA-NSCLC cohort: GDC-metadata labels, institution sites, within-site balanced hash-rank draw, site-disjoint test + site-preserved fold column, magnification policy, own resumable downloader". Include any release drift.
</exit_checklist>

<deferred>
## Deferred Ideas

| Item | Owner |
|---|---|
| Cohort Phase 2 manifests + resnet caches, 10-slide pilot, CV repeats 1–2 and `cv_split_v1.json`, `cohort_batch`, site/scanner probes, calibration | Phase 7 (BAS-01..04) |
| ConvNeXtV2/Swin cohort caches | Phase 8 (ENC-05) |
| One-time test evaluation and stratified test metrics | Phase 16 (EVV) |
| Rendering `public_dataset_summary` / `class_display_names` in the model card and "About data"; VI class-name review | Phase 7 (model card), Phase 10 (XAI-04), Phase 15 (UI-05) |
| Acknowledgement in the PDF footer | Phase 15 (RPT-01..03) |
| `task_id` note: GENERATION-SAFETY §5.1's `tcga_nsclc_luad_lusc_v1` must read `tcga_nsclc_luad_lusc` | Phase 13 |
| Registry live refresh for nested dirs (`slide_registry.py:69-70`); `/api/health` absolute `data_dir`; `file_size_bytes` quasi-identifier | Phase 18 hardening / v2 DMU-02 |
| ≈300-patient cohort; CPTAC external test; FFPE Normal class; patient-level prediction; upload/dataset UI | v2 (V2-03, V2-02, V2-07, V2-10, DMU-01..03) |
| Pen-ink hue filter; stain-normalisation experiments; automated `gdc-client` fallback | Backlog (not planned) |
</deferred>

---

*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Context gathered: 2026-09-28*
