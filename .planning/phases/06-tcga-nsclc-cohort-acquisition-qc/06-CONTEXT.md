# Phase 6: TCGA-NSCLC cohort acquisition & QC - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** DATA-01, DATA-02, DATA-03, DATA-04, DATA-05, DATA-06 · **Honesty target:** tooling for all six is IMPLEMENTED + SYNTHETIC-TESTED. REAL-VERIFIED applies to DATA-02 (real draw reproduces byte for byte), DATA-03 (real header probe over the whole frame), DATA-04 (every selected slide MD5-verified on disk) and DATA-05 (real QC complete). DATA-06 targets I,S (amended wording, R-28/R-39): Phase 6 delivers the single-source constants, the README/docs text, the display-name redaction and the `wsi_ai.privacy` scan tests; the Phase 10 "About data" and Phase 15 PDF renders (RPT-03) complete it, so at Phase 6 exit DATA-06 is recorded as **Partial**, never Complete. **Nothing in this phase is TRAINED-ON-REAL; no classification number exists.** · **Depends on:** Phase 4 (04-01: HYG-01 `data/*` ignore, HYG-03 incl. 04-CONTEXT D-15 deleting `data_dir` from `/api/health`; 04-02: HYG-02 `PatchExtractionConfig.mpp_tolerance` + explicit candidate-cap error; 04-04: SPK-04 GDC throughput / J2K measurements and the two adoptable spike slides) and Phase 5 (05-01: CV-01 `make_cv_split`/`CVConfig`, CV-02 first-class `site_id`/`fold` + `TaskConfig.to_dict()` emitting `extra` + `wsi_ai.tasks.labels.patient_key` (R-27), CV-03 `site_preserved_kfold`; 05-04, the only plan that creates `wsi_ai/runtime/paths.py` (R-25/R-42)). **Reconciled 2026-09-29** with the cross-phase review (SUMMARY R-41..R-43): the committed-vs-git-ignored artifact policy of `wsi_ai.privacy` (XR-09, R-43; D-56), the shared exit-code table (R-41; D-54) and the Phase 5 path names (R-42; D-02, D-55)

<domain>
## Phase Boundary

**Delivers.** The first real-data artifact of Track A. A reproducible, within-institution class-balanced TCGA-NSCLC LUAD-vs-LUSC cohort (default 150 patients = 75 + 75 from about 28 dual-class institutions; R-09) is on local disk, MD5-verified and quality-checked. Labels, the site-disjoint test set (about 30 patients) and the site-preserved fold column come **only** from frozen GDC metadata.

1. A torch-free library `src/ai/wsi_ai/datasets/`: GDC client, TIFF/Aperio header parser and remote probe, institution normalisation, selection builder, canonical writers, resumable downloader, slide QC, contact sheet, confounder tables, reserve replacement. Plus the project-wide torch-free leak scanner `src/ai/wsi_ai/privacy.py` (R-28; Phase 6 owns it, Phases 7, 10, 13, 14, 15 and 16 consume it), including the project-wide artifact policy for committed versus git-ignored JSON (R-43, D-56; Phases 4, 7 and 8 consume it).
2. Four thin CLIs in `experiments/datasets/tcga_nsclc/`: `build_selection.py`, `probe_headers.py`, `download.py`, `qc_slides.py`.
3. Git-ignored artifacts under `data/raw/tcga_nsclc/{metadata,manifest,labels,qc,slides,quarantine,_logs}/`. Nothing goes to `data/staging/`: barcodes and slide file names live only under `data/raw/tcga_nsclc/**` (R-27), and quarantined slides stay invisible to the registry through a non-discoverable suffix (D-40).
4. Committed artifacts (Q-G default): the generated task config `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `experiments/datasets/tcga_nsclc/SHA256SUMS.v1`, docs and one ADR. **No manifest or label CSV is committed.** No committed artifact contains a barcode, GDC UUID or slide file name (D-57). Phase 6 commits no JSON measurement artifact itself; the committed YAML and `SHA256SUMS.v1` are configs that need repo-relative paths (D-33), so they fall under D-57, not under the R-43 committed-JSON profile (D-56).
5. DATA-06: TCGA barcodes, GDC UUIDs, file names and paths never reach an API response. Today they would, through `display_name` (see code_context). A `wsi_ai.privacy` scan over every GET route checks this. The acknowledgement and citation text has one source (`tcga_nsclc.TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION`, R-39), which Phases 10 and 15 render.

**Not in this phase (owner):**
- Phase 2 manifests and resnet caches for the cohort, the 10-slide pilot, CV repeats 1–2, `cv_split_v1.json`, training configs, calibration, site and scanner probes → **Phase 7** (BAS-01..04). Phase 7 also creates `wsi_ai.datasets.cohort_batch` inside this package.
- ConvNeXtV2/Swin cohort caches → **Phase 8**. Test access and test metrics → **Phase 16**. This phase only *assigns* the test partition.
- `make_cv_split`, `site_preserved_kfold`, loader validation of `site_id`/`fold`, `patient_key` (R-27), `wsi_ai/runtime/paths.py` (R-25), the test lock and the GPU lease → **Phase 5** (consumed only).
- `mpp_tolerance`, the candidate-cap error, the `.gitignore` fix, removal of `data_dir` from `/api/health` (HYG-03, 04-CONTEXT D-15) and the GDC spike → **Phase 4** (consumed only).
- Rendering `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` in the PDF (provenance appendix plus a footer data line, checked by the RPT-03 `pdftotext` test) → **Phase 15** (R-39). Rendering them in the "About data" UI → **Phase 10** (R-39). Model-card dataset block → **Phase 7** `register_model.py`, from `public_dataset_summary` (D-32). Phase 6 owns only the constants and the README/docs text.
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
  - `src/ai/wsi_ai/privacy.py` (top level, not under `datasets/`; D-56): stdlib `re` only.

  No module imports torch, timm, qdrant_client, transformers or weasyprint; a subprocess test enforces this (it also covers `wsi_ai.privacy`). The backend API process imports `wsi_ai.privacy` (via `slide_identity`) and `wsi_ai.datasets.tcga_nsclc` (Phase 10 `GET /api/about/data`). The same test therefore asserts that `import wsi_ai.privacy, wsi_ai.datasets.tcga_nsclc` also leaves `httpx` and `openslide` out of `sys.modules`: `TaskConfig` is imported for typing only, and `datasets/__init__.py` imports nothing. Add `datasets` and `privacy` to the package docstring (`src/ai/wsi_ai/__init__.py:3-16`).
- **D-02 (CLIs, R-25):** `experiments/datasets/tcga_nsclc/{build_selection,probe_headers,download,qc_slides}.py` are argparse subcommand wrappers.
  - Each has `main(argv: list[str] | None = None) -> int` + `sys.exit(main())` (pattern `experiments/prepare_features.py:86`).
  - Paths never come from the current working directory. Defaults come from the Phase 5 helper `wsi_ai.runtime.paths` (05 D-01): `--data-dir` = `paths.raw_data_dir()` (`$WSI_DATA_DIR`, else `<repo>/data/raw`). It is **not** `data_root()` (`<repo>/data`), which R-42 says is what `data_dir()` means elsewhere; using it would shift every `slide_ref` by `raw/`. A relative `WSI_DATA_DIR` raises `PathConfigError` (R-42), and the CLI exits 2; `--config-out` = `paths.repo_root()/experiments/configs/tcga_nsclc_luad_lusc.yaml`; `--sums-out` = `paths.repo_root()/experiments/datasets/tcga_nsclc/SHA256SUMS.v1`.
  - There is **no independent `--root` flag**: the cohort root is always `root = data_dir / "tcga_nsclc"`, so `slide_ref` (relative to `data_dir`) and the on-disk layout cannot disagree.
  - **Canonical-layout guard:** the canonical `--config-out`/`--sums-out` files are written only when `data_dir.resolve() == (paths.repo_root()/"data/raw").resolve()` and the metadata is not synthetic. Otherwise the CLI exits 2 unless both flags point elsewhere: `E_NONCANONICAL_LAYOUT` for real metadata with a non-canonical data dir, and `E_SYNTHETIC_GUARD` for synthetic metadata (D-08, which also forbids the canonical data dir itself). This keeps the committed YAML and sums machine-independent.
  - Each CLI prints a summary JSON on stdout with the absolute resolved paths it used (R-25). Stdout and summary JSON identify items by `slide_id` and `patient_key`, never by barcode, GDC UUID or file name (D-57). This summary is not hashed.
  - No algorithm code in CLIs. Never imported by the backend, never run at app start.
- **D-03 (deps):** add `"httpx>=0.27,<1"` to `src/ai/pyproject.toml` `[project].dependencies` (lines 11-19) unless Phase 4 or Phase 5 already declared it. 04-CONTEXT defers httpx to Phase 6/13, but Phase 5 RUN-01's Ollama unload helper may add it (SUMMARY stack table). The edit is idempotent: if a compatible specifier is present it is left alone, and it is never duplicated. **No installs:** the venv has httpx 0.28.1, tifffile 2026.9.15 (wsi-ai `dev`), Pillow 12.3.0, openslide-python 1.4.6 / libopenslide 3.4.1, PyYAML 6.0.3 (verified 2026-09-28). `gdc-client` 2.3 is a documented fallback only (DATASET §5.2).
- **D-04 (paths and ignores):** no new directory named `build/`, `downloads/`, `lib/`, `parts/` or `var/` (ignored anywhere, `.gitignore:11,14,17,19,21`). Every Phase 6 data artifact, including the quarantine, lives under `data/raw/tcga_nsclc/`, which `data/raw/*` (`.gitignore:225`) already ignores today. Phase 6 writes nothing to `data/staging/` (R-27), so it no longer depends on HYG-01 for staging. A test asserts the ignore rules (`test_cohort_paths_gitignore_rules`).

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
  - Flags: `--expect-release 46.0` (a mismatch exits 2 `E_RELEASE_MISMATCH` unless `--accept-release X`; D-54), `--force` to overwrite an existing `metadata/` (never silent), `--gdc-url`, `--timeout 60`.
  - GDC serves only the current release (whether older releases can be re-queried is UNVERIFIED). The frozen release is recorded everywhere and never hard-coded.
- **D-07 (offline after freeze):** `load_frozen_metadata(root) -> FrozenMetadata(files, cases, annotations, projects, status, freeze)` re-hashes every file against `freeze_v1.json` (`E_METADATA_TAMPERED`). After the freeze, every step except `probe_headers run` and `download fetch` is offline and deterministic.
- **D-08 (synthetic guard, R-23):** synthetic fixtures carry `gdc_status.json {"synthetic": true, "data_release": "Data Release 0.0 - SYNTHETIC"}`. Every command then refuses (exit 2, `E_SYNTHETIC_GUARD`) to write any canonical target:
  - the canonical `experiments/configs/tcga_nsclc_luad_lusc.yaml` or `SHA256SUMS.v1`;
  - anything under the canonical data dir (`paths.repo_root()/data/raw`, i.e. the real `data/raw/tcga_nsclc/`), so synthetic label CSVs and manifests can never land beside the real cohort.

  Synthetic outputs carry `synthetic: true` in `summary_v1.json` and `dataset.synthetic: true` in the YAML. Tests always pass `--data-dir <tmp>/raw --config-out <tmp>/… --sums-out <tmp>/…` (or set `WSI_DATA_DIR` in the subprocess environment).

### C. Label rule and exclusions (DATA-01)
- **D-09 (label, DATASET §2.1):**
  - `class_label = {"TCGA-LUAD": "LUAD", "TCGA-LUSC": "LUSC"}[cases.project.project_id]`.
  - Cross-check: the single diagnosis with `diagnosis_is_primary_disease == true` must have a morphology in `tcga_nsclc.MORPHOLOGY_ALLOWLIST`:
    - LUAD: 8140/3, 8255/3, 8550/3, 8260/3, 8252/3, 8250/3, 8253/3, 8480/3, 8230/3, 8507/3 (+ 8490/3 and 8310/3, handled by `X_METASTASIS_MIMIC`);
    - LUSC: 8070/3, 8071/3, 8072/3, 8083/3, 8052/3.
  - Non-primary diagnosis rows are ignored.
  - `patient_id = cases.submitter_id`, pattern `^TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}$`, which must equal `slide_submitter_id[:12]`.
  - `tss_code`/`institution_name` come from `cases.tissue_source_site.{code,name}`.
  - **Nothing is parsed from `file_name`**, except a consistency check `file_name.startswith(slide_submitter_id)` that produces `X_META_INCOMPLETE`. Before any other rule, `gdc_file_id` and `file_name` must pass the safe-identifier check (D-13a, `X_UNSAFE_NAME`), because they later become path components.
- **D-10 (reason codes):** `class Reason(str, Enum)` in `tcga_nsclc.py`. Each excluded file gets exactly one `exclusions_v1.csv` row. `reason_code` is the first failing rule in table order; `detail` lists all failing codes. Codes marked * extend R-09 without contradicting it.

  | Stage | Code | Rule |
  |---|---|---|
  | metadata | `X_UNSAFE_NAME`* | `gdc_file_id` or `file_name` fails the D-13a safe-identifier check (they become path components) |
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
  - **Exclude by rule** (checked only for categories in neither set, after the exact-match lookup): a category whose normalised text contains `consent` (e.g. subject withdrew consent), `identity`, `pathology outside specification`, `tissue origin`, `tumor type`, `appears normal` (tumor class but appears normal) or `qc failed` (e.g. center QC failed) excludes the patient. Consent withdrawal and pathology or identity problems therefore never depend on a spelling reconciliation. `exclusions_v1.csv.detail` records `annotation_rule:<matched term>`.
  - Any other category in neither set raises `E_UNKNOWN_ANNOTATION_CATEGORY`, listing the strings. The exact GDC spellings are UNVERIFIED: `frame` prints the distinct categories with their rule-based classification. Reconciling them changes eligibility, which is a data-governance decision, so the executor never decides it silently: every category newly added to either set or caught by a rule is listed with its exclude/keep rationale in `docs/dataset-tcga-nsclc.md` and in the ADR, and **the user signs it off at the 06-01 task 9 checkpoint before the real draw** (06-02 task 6). DR46 expectation: 47 patients excluded, 909 eligible.
- **D-12 (one slide per patient):** among a patient's surviving DX files keep the lowest DX index (from the slide submitter ID); ties go to the lexicographically smallest `file_name`. The rest get `X_EXTRA_SLIDE`. `grouping: patient` is kept as a guard.
- **D-13 (`build_selection.py frame`):** applies D-09..D-12 and D-14..D-15, then keeps patients at institutions that have ≥ 1 eligible patient of each class. It writes `manifest/frame_v1.csv` (the probe input), sorted by patient_id, with columns `patient_id,class_label,site_id,institution_name,tss_code,gdc_file_id,file_name,md5sum,file_size,dx_index,slide_submitter_id`. It prints counts plus the tables of institutions and annotation categories. DR46 expectation: about 794 rows (427 LUAD / 367 LUSC), fewer after the mimic exclusion (UNVERIFIED). `frame_v1.csv` is an output (the probe input and a human-readable record), never an input to `draw` or `verify` (D-33).
- **D-13a (safe identifiers; path-safety invariant, cf. ADR-1):** remote GDC metadata never becomes a path component unchecked.
  - `tcga_nsclc.validate_file_identity(gdc_file_id, file_name)`: `gdc_file_id` must match `privacy.GDC_UUID` as a full lowercase match; `file_name` must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,199}\.svs$` and must not contain `..`. So no `/`, `\`, NUL, leading dot or traversal is possible.
  - `frame` excludes a failing row with `X_UNSAFE_NAME` (the first metadata rule).
  - `tcga_nsclc.slide_ref_for(gdc_file_id, file_name) -> str` re-validates and returns `tcga_nsclc/slides/<gdc_file_id>/<file_name>`. It is the only way a `slide_ref`, a download target or a QC path is built.
  - `cohort_io.ensure_within(root: Path, candidate: Path) -> Path` resolves both and requires `candidate.resolve()` to be inside `root.resolve()`, with no symlinked component below `root`. Otherwise it raises `E_UNSAFE_PATH`.
  - `download_one`, `prune` (both the slides root and the quarantine root), `slide_qc` and `add-failure` call it before any open, write, move or rename, whatever the frame said earlier. Inputs given on the command line (`--only`, `--gdc-file-id`) are validated the same way.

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
  - `classify_magnification(mpp, *, mpp_40x=tcga_nsclc.MPP_40X, mpp_20x=tcga_nsclc.MPP_20X) -> "40x" | "20x" | "other" | "unknown"` for [0.20, 0.30] / [0.45, 0.55] / else / None. It is the **only** classifier: the header stage and slide QC (D-41) both call it with the ranges of the same `SelectionConfig`.
  - `appmag_mpp_mismatch = (app_mag == 40) != (mag_class == "40x")` is a flag, never an exclusion (MIRAX slides report AppMag 20 at MPP ≈ 0.23).
- **D-17:** (`header_probe.probe_remote_header(client, file_id, *, max_requests=4, max_total_bytes=65536, retries=3, backoff_s=(5,10,20), sleep=time.sleep) -> HeaderRecord`)
  - Range GETs only: prefix, IFD block, ImageDescription (tag 270); tag 259 is read for a compression cross-check.
  - A 200 answer (full body) closes the stream after ≤ 64 KiB and records `E_RANGE_UNSUPPORTED`.
  - Canonical record keys: `gdc_file_id, status (ok|error), error_code, width, height, tile_width, tile_height, tiff_compression_tag, compression, quality, app_mag, mpp, mag_class, appmag_mpp_mismatch, mirax_converted, scanscope_id, scan_date, scan_year`.
- **D-18 (`probe_headers.py run [--frame manifest/frame_v1.csv] [--concurrency 4 (1–4)] [--limit N] [--retry-errors] [--gdc-url]` and `probe_headers.py finalize`):**
  - `run` appends to the working log `qc/headers.jsonl` (with `probed_at`) and skips file_ids that are already ok.
  - `finalize` writes the canonical `qc/headers_v1.jsonl` (last record per file, sorted by gdc_file_id, keys sorted, no timestamps) and `qc/header_summary_v1.json` (frame mag_class × class, scanner × class, compression × class, error counts).
  - `qc/headers.jsonl` is a non-canonical working log. Every consumer, in this phase (`draw`, `verify`) and downstream (Phase 7, D-58), reads only `qc/headers_v1.jsonl`, or better the per-slide values in `slides_qc.csv` and the label-CSV extras.
  - Scope: every frame row (≈794), ≤ 4 requests and < 64 KiB per file. At 1.4–60 s per file with 4 in parallel this takes ≈ 0.3–3.5 h (E).
- **D-19 (policy):** `draw --mag-policy {auto,balance,40x_only}`, default `auto`.
  - `balance`: the draw unit is (site, mag_class), so LUAD == LUSC within every site × magnification.
  - `40x_only`: 20× candidates get `X_MAG20` before pairing.
  - `auto` (the Q-B default; the user may override after reading `header_summary_v1.json`) follows R-09 and Q-B ("balance if feasible, prefer balancing") with no extra threshold: run the draw under `balance`, and apply it unless it raises `E_FRAME_TOO_SMALL`, `E_TEST_UNREACHABLE` or an invariant error; only then fall back to `40x_only`. The earlier draft's "≥ 5 balanced 20× pairs" threshold was an unratified rule and is dropped.
  - At the Q-B checkpoint the executor shows both simulated outcomes (pairs_20x, per-site pairs, test reachability under `balance` and under `40x_only`), so the user can override with `--mag-policy 40x_only`.
  - `summary_v1.json.magnification_policy = {requested, applied, balance_feasible, fallback_reason (error code or null), pairs_20x, frame_mag_by_class, headers_sha256, rule}` is also copied into the YAML. The ADR records the rule and its rationale either way. The Phase 4 tolerance is still needed for app inference on 20× slides.

### F. Draw, reserve, test set, folds (DATA-02)
- **D-20 (eligibility):** eligible = survives the metadata and header stages. Pairing is recomputed after the header stage, so patients at sites left without a balanced pair get `X_SITE_SINGLE_CLASS`.
- **D-21 (ordering, cross-version stable):** every seeded order is a **hash rank** `rank(seed, *salt, key) = sha256("|".join([str(seed), *salt, key]).encode()).hexdigest()`, sorted by (rank, key). It never uses `random`, so output does not depend on the Python version or PYTHONHASHSEED. Deviation from DATASET §7.1's `random.Random(1337)`: same seed 1337 (R-09); the simulated sets are E and will differ.
- **D-22 (`selection.draw_selection(frame, headers, cfg) -> SelectionResult`):** `frame` is always rebuilt in memory by `build_frame(load_frozen_metadata(root), cfg)` (tamper-checked, D-07), never read back from `frame_v1.csv`; `headers` comes from `qc/headers_v1.jsonl` and must cover every frame row (`E_HEADERS_MISSING`).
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
  - **No `fold_r1`/`fold_r2` columns.** Phase 7 D-13 (frozen split) takes repeat 0 from this column via `site_preserved_kfold` and generates repeats 1–2 with `make_cv_split(grouping="site", seed=1338|1339)`.
  - `split`: `test` for test sites, `val` where `fold == 0`, `train` otherwise (the single-split baseline for the existing `predefined` strategy).
  - Fold sizes: expected ≈ 24 patients (12 pairs) per fold at 120 dev patients (E). DATASET §7.1's simulated "24/24/24/24/22" adds up to 118, not 120, so it is not used anywhere. Whole-site granularity decides the real sizes. The asserted constraints are: Σ fold sizes = dev size; each fold is class-balanced; max − min ≤ 2 × (pairs of the largest dev site) patients (the greedy least-loaded bound). The actual sizes go to `summary_v1.json.counts.per_fold`.
- **D-26:** (`assert_selection_invariants(result)` → `SelectionInvariantError("E_INVARIANT: …")`)
  - one row and one slide per patient;
  - no site in both test and dev; every dev site in exactly one fold;
  - LUAD == LUSC per partition, per fold, per site, and per (site, mag) under `balance`;
  - totals == target unless `X_BALANCE_DROP` rows exist (then a warning);
  - selection ∩ reserve = ∅; every excluded file has exactly one exclusion row;
  - md5 matches `^[0-9a-f]{32}$`; file_size > 0;
  - every selected and reserve row passes `validate_file_identity` (D-13a);
  - `slide_id == compute_slide_id(slide_ref)`.

### G. Output artifacts and determinism (DATA-02)
- **D-27 (`manifest/selection_v1.csv`, sorted by patient_id):** `patient_id,class_label,site_id,split,fold,gdc_file_id,file_name,md5sum,file_size,gdc_case_id,project_id,tss_code,institution_name,sample_submitter_id,slide_submitter_id,dx_index,primary_diagnosis,morphology_icdo3,annotation_flags,mag_class,header_mpp,header_app_mag,scanner_id,scan_year,compression,unit_mag,draw_rank,origin(draw|reserve_replacement),replaces_patient_id`.
- **D-28 (label CSV `labels/tcga_nsclc_luad_lusc_v1.csv`, sorted by patient_id):**
  - Columns: the DATASET §8.1 columns in order (`slide_id,slide_ref,patient_id,class_label,split,fold,site_id,tss_code,gdc_file_id,gdc_case_id,md5sum,file_size,sample_submitter_id,slide_submitter_id,project_id,primary_diagnosis,morphology_icdo3,gdc_data_release,selection_version`), then `mag_class,compression,annotation_flags`. `scanner_id`, `scan_year` and `mpp_x` have exactly one per-slide source, `qc/slides_qc.csv` (D-43). Phase 7 D-23 joins it on `slide_id` and cross-checks `mag_class`/`compression` against these extras.
  - `slide_ref = tcga_nsclc.slide_ref_for(gdc_file_id, file_name)` = `tcga_nsclc/slides/<gdc_file_id>/<file_name>` (POSIX, relative to `data_dir`, validated by D-13a); `slide_id = compute_slide_id(slide_ref)`.
  - Today the extra columns land in `LabeledSample.extra` (`labels.py:183`); after Phase 5, `site_id`/`fold` become first-class.
  - This CSV holds barcodes and file names, so it lives only under `data/raw/tcga_nsclc/labels/` (R-27). Downstream outputs derive `patient_key` from its `patient_id` (D-57).
- **D-29 (other manifests):**
  - `reserve_v1.csv`: the selection columns + `reserve_rank,status(unused|used|failed),used_for_patient_id`.
  - `exclusions_v1.csv`: `gdc_file_id,patient_id,project_id,site_id,stage,reason_code,detail`, sorted by (stage order, code, patient_id, file_id).
  - `replacements_v1.csv`: `failed_patient_id,failed_gdc_file_id,reason_code,source,replacement_patient_id,replacement_gdc_file_id,site_id,unit_mag,class_label,split,fold`. Header only until QC runs.
  - `summary_v1.json` (sorted keys, no timestamps): `parameters` (full `SelectionConfig`, requested/applied policy, input sha256s); counts per stage and code; institution table; per-site, partition and fold class counts; bytes selected; `magnification_policy`; `expected_vs_actual` (pool 1,053 files / 956 patients; 47 annotation patients; 909 eligible; ≈794 frame; 39/29/28 institutions); warnings.
- **D-30 (`SelectionConfig`, frozen dataclass):**
  - Fields and defaults: `selection_version="v1"`, `seed=1337`, `target_per_class=75`, `per_site_cap=3`, `reserve_per_stratum=2`, `n_folds=5`, `mag_policy="auto"`, `exclude_metastasis_mimic=True`, `mpp_40x=MPP_40X`, `mpp_20x=MPP_20X`, `min_tissue_patches=MIN_TISSUE_PATCHES`. There is no `min_balance_pairs_20x` field (D-19).
  - **One constant set** in `tcga_nsclc.py`: `MPP_40X = (0.20, 0.30)`, `MPP_20X = (0.45, 0.55)`, `MIN_TISSUE_PATCHES = 50`, and `PATCH_DEFINITION = PatchDefinition(target_mpp=0.5, patch_px=256, mpp_tolerance=0.05, min_tissue_fraction=0.1, max_patch_count=100_000, thumbnail_max_dimension=1024)`. The last one equals `prepare_features.py:96-98,124` and Phase 7 D-10. `SelectionConfig`, `QcConfig` (D-41) and the header stage read only these; nothing re-declares them.
  - `test_per_class` is derived. `fingerprint()` = sha256(canonical JSON)[:16].
  - `--cohort-size {150,100}` → (75, 3) / (50, 2) (Q-A).
- **D-31 (task YAML, generated by `draw`; header comment "GENERATED by build_selection.py — do not edit"):** starts from DATASET §8.2.
  - Core keys: `task_id: tcga_nsclc_luad_lusc` (the canonical id; GENERATION-SAFETY §5.1's `…_v1` is the dataset name), `task_name: "NSCLC histological subtype: LUAD vs LUSC (TCGA diagnostic FFPE H&E WSIs)"` (DATASET §8.2; **required**, since `TaskConfig.from_dict` raises `TaskConfigError` without it, `task_config.py:96-98`), `description` (DATASET §8.2 text), `label_mapping {LUAD: 0, LUSC: 1}`, `prediction_unit: slide`, `grouping: patient`, `label_source`, `dataset_manifest`.
  - `label_source` is the DATASET §8.2 text, generated with the **frozen** release and release date, never a hard-coded "46.0". It names the allowlist as `wsi_ai.datasets.tcga_nsclc.MORPHOLOGY_ALLOWLIST` instead of a repo path, so it passes the privacy scan when Phase 7 copies it into the model card.
  - `dataset_manifest = PurePosixPath(os.path.relpath(<data_dir>/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv, <config_out>.parent))`, computed from the **logical** locations (canonical: `../../data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`). `verify` computes it from the same logical `--data-dir`/`--config-out` and renders in memory (D-33), so the loader-acceptance test resolves to the tmp CSV and never to the real repo data.
  - `dataset: {name: tcga_nsclc_luad_lusc_v1, cohort_id, source, gdc_data_release, gdc_api_tag, dbgap_accession, gdc_filters, one_slide_per_patient: lowest_dx_index, selection_seed, per_site_per_class_cap, target_per_class, reserve_per_stratum, magnification_policy, site_column: site_id, fold_column: fold, test_split: site_disjoint, n_folds, counts{patients, per_class, institutions, test, dev, per_fold}, selection_manifest_sha256, label_csv_sha256, selection_config_fingerprint, exclusions: [every Reason], excluded_classes_note, synthetic: false}`. There are no path keys other than `dataset_manifest`. There is **no `cv_fold_columns` key and no `fold_r1`/`fold_r2`** (D-25): `fold_column: fold` is the only fold contract.
  - `label_provenance: {gdc_api, retrieved_at, files_sha256, cases_sha256, annotations_sha256, projects_sha256, status_sha256, manifest_sha256, headers_sha256, qc_failures_sha256}` (CODEBASE §2.1).
  - Texts: `acknowledgement`, `attribution`, `gdc_citation` (D-51).
  - `class_display_names: {LUAD: {en: "Lung adenocarcinoma (LUAD)", vi: "Ung thư biểu mô tuyến phổi (LUAD)"}, LUSC: {en: "Lung squamous cell carcinoma (LUSC)", vi: "Ung thư biểu mô tế bào vảy phổi (LUSC)"}, vi_review: UNVERIFIED}` (REPORT-UI §3.2).
  - Non-core keys flow through `TaskConfig.extra` (`task_config.py:120-136`), and after CV-02 into checkpoint.json and report.json.
- **D-32:** (`tcga_nsclc.public_dataset_summary(task: TaskConfig) -> dict`) an allowlist projection for anything that reaches an API, model card, UI or PDF (Phases 7, 10, 15). The keys are `name, source, gdc_data_release, dbgap_accession, counts, cohort_id, label_source, label_csv_sha256, selection_manifest_sha256, selection_config_fingerprint, synthetic, acknowledgement, attribution, gdc_citation, class_display_names`. The sha256 fields are not identifying; they are there so the Phase 7 model card (`training_data.label_csv_sha256`, `selection_manifest_sha256`) reads one channel.
  - `acknowledgement` and `gdc_citation` are always the constants `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` (never read back from the YAML); `attribution` is `ATTRIBUTION_TEMPLATE` filled with the frozen release and dbGaP id.
  - The function ends with `privacy.assert_public_payload_clean(out, url_fields=PUBLIC_TEXT_FIELDS)`, where `PUBLIC_TEXT_FIELDS = {"acknowledgement", "attribution", "gdc_citation"}`.
  - **Test (replaces the old "contains no `/`" rule, which could never pass because the acknowledgement URL and the DOI contain `/`):** `privacy.scan_public_payload(summary, url_fields=PUBLIC_TEXT_FIELDS) == []`. This means no `PATH_LIKE`, `TCGA_BARCODE` or `GDC_UUID` match anywhere, and URLs/DOIs only inside the three text fields (D-56, R-28).
- **D-33 (determinism and hashes):**
  - Writers: `csv.writer(lineterminator="\n", quoting=QUOTE_MINIMAL)`, UTF-8 without BOM, floats as `repr(round(x, 6))`, empty values `""`. Hashed outputs contain no timestamps, hostnames or absolute paths.
  - **Relative-path rule** (one rule for every path written into a hashed or committed artifact): the path is POSIX `os.path.relpath(target, <directory of the artifact that contains it>)`, computed from logical locations. This covers `dataset_manifest` (relative to the YAML's directory, D-31), `SHA256SUMS.v1` lines (relative to `experiments/datasets/tcga_nsclc/`; check with `cd experiments/datasets/tcga_nsclc && sha256sum -c SHA256SUMS.v1`) and `manifest/selection_v1.sha256` lines (relative to `manifest/`).
  - `manifest/selection_v1.sha256` (`sha256sum` format) covers the metadata inputs, `headers_v1.jsonl`, `qc_failures.csv` (when present), `manifest/*.csv` (including `frame_v1.csv` and `exclusions_v1.csv`), `summary_v1.json`, the label CSV and the YAML.
  - `cohort_id = "coh_" + sha256(label_csv_bytes)[:16]` (new R-17-style prefix).
  - **Rendering:** `cohort_io.render_outputs(result, ctx) -> dict[str, bytes]` produces every output in memory, keyed by logical path. `draw` writes each one via tmp + `os.replace`; `verify` never writes.
  - **`draw` and `verify` inputs** are always rebuilt from `load_frozen_metadata(root)` (tamper-checked) + `qc/headers_v1.jsonl` + `qc/qc_failures.csv` (when present) + the config. They never trust `frame_v1.csv`, `exclusions_v1.csv` or `selection_v1.csv` as inputs. `verify` reads only the `SelectionConfig` from `summary_v1.json.parameters`; tampering with it changes the fingerprint and fails the YAML comparison.
  - **`build_selection.py verify`:**
    1. re-renders every output in memory (same logical `--data-dir`/`--config-out`/`--sums-out`);
    2. byte-compares each one with the file on disk: `frame_v1.csv`, `exclusions_v1.csv`, `selection_v1.csv`, `reserve_v1.csv`, `replacements_v1.csv`, `summary_v1.json`, the label CSV, the YAML, `selection_v1.sha256` and `SHA256SUMS.v1`;
    3. checks every on-disk file listed in `SHA256SUMS.v1` and `selection_v1.sha256` against its recorded sha256.

    It exits 0, or exits 3 `E_NOT_REPRODUCIBLE` (integrity, D-54), naming each mismatching file (by its root-relative path, never by barcode).
  - Q-G default: commit `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` (the same entries as `selection_v1.sha256`, YAML included, with paths per the relative-path rule) and the YAML; the CSVs stay git-ignored.

### H. Downloader (DATA-04)
- **D-34 (paths):**
  - `final = ensure_within(slides_root, <data-dir> / slide_ref_for(gdc_file_id, file_name))`, i.e. `<data-dir>/tcga_nsclc/slides/<gdc_file_id>/<file_name>`. It is re-validated here (D-13a) even though `frame` already excluded unsafe rows.
  - `part = final + ".part"` (never discovered: `SUPPORTED_EXTENSIONS`, `slide_registry.py:32`).
  - Sidecar `slides/<gdc_file_id>/.verified.json` = `{gdc_file_id, file_name, md5, size, gdc_data_release, verified_at, downloader: "download/1"}`.
- **D-35:** (`download_one(client, task: DownloadTask, slides_root, *, log, release, reverify=False, max_retries=5, max_md5_restarts=3, backoff_s=(5,10,20,40,80), chunk_bytes=8*2**20, sleep=time.sleep) -> DownloadOutcome`)
  0. **Guard:** validate the identity (D-13a) and `ensure_within` for `final`, `part` and the sidecar before any open, write or `os.replace`; a failure is `E_UNSAFE_PATH` and nothing is touched.
  1. **Skip** (`verified_skip`): final exists, size matches and the sidecar md5 equals the manifest md5; `--reverify` re-hashes first. A Phase 4 spike sidecar (`downloader: "spike/1"`, same schema, 04-CONTEXT D-35) is accepted.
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
- **D-38 (disk guard):** `check_free_space(slides_root, tasks, margin=0.10) -> DiskCheck(required, free, ok)` with `required = Σ(size − len(part)) × 1.10` over unverified tasks. Checked before the run and before each file; exit 2 `E_DISK_SPACE` (a preflight failure, D-54).
- **D-39 (runtime):** `ThreadPoolExecutor`; `--concurrency` default 2, allowed 1–4 (> 4 → exit 2; GDC limit is 250 connections/IP).
  - JSONL `_logs/download.jsonl`, one line per event: `{ts, event ∈ start|verified_skip|adopted|resume|retry|md5_mismatch|verified|failed|disk_guard|dry_run, gdc_file_id, attempt, offset, bytes, elapsed_s, mb_s, http_status, error_code, detail}`. It records file_id only (no file name) and has no per-chunk lines.
- **D-40 (CLI `download.py`):**
  - `fetch [--selection manifest/selection_v1.csv] [--concurrency 2] [--limit N] [--only ID…] [--dry-run] [--reverify] [--max-retries 5] [--free-margin 0.10] [--gdc-url]`.
  - `status` writes `_logs/download_status.json` `{selected, verified, partial, missing, failed, bytes_verified, bytes_remaining, mean_mb_s, eta_h}`.
  - `prune [--apply]` moves slide dirs that are not in the current selection to `data/raw/tcga_nsclc/quarantine/<gdc_file_id>/` and renames `<file_name>` to `<file_name>.quarantined`.
    - The registry discovers only `.svs/.tif/.tiff` (`slide_registry.py:32,79-81`), so a quarantined slide is invisible to the app, just like a `.part` file.
    - Barcode-bearing names stay under `data/raw/tcga_nsclc/**` (R-27); nothing goes to `data/staging/`.
    - The sidecar moves alongside, plus `quarantine.json` `{gdc_file_id, reason, source_selection_sha256}` (no timestamp).
    - Only directories whose name fully matches `privacy.GDC_UUID` and that are not symlinks are moved. Source and destination both pass `ensure_within` (slides root / quarantine root).
    - Dry run by default; never deletes. Restoring is a documented manual rename (runbook).
    - A running backend keeps a stale listing until restart (the registry cache is keyed on the top-level dir mtime, `slide_registry.py:69-70`), so the runbook says to restart after `prune` too.
  - Exit codes (D-54): 0 all verified; 1 some failed; 2 usage or the disk guard; 3 integrity (`E_METADATA_DRIFT`, `E_UNSAFE_PATH`).

### I. QC, contact sheet, confounders, replacement (DATA-05)
- **D-41:** (`slide_qc.qc_slide(path, row, cfg: QcConfig, *, open_slide=openslide.OpenSlide) -> QcRecord`)
  - `QcConfig` has no defaults of its own. `QcConfig.from_selection(sel: SelectionConfig)` takes `mpp_40x`, `mpp_20x` and `min_tissue_patches` from `sel`, and `target_mpp=0.5`, `patch_size=256`, `min_tissue_fraction=0.1`, `mpp_tolerance=0.05`, `max_patch_count=100_000` and `thumbnail_max_dimension=1024` from `tcga_nsclc.PATCH_DEFINITION` (D-30). `qc_slides.py` builds it from the `summary_v1.json.parameters` of the current draw, so the header stage and QC cannot disagree. mag_class comes from `tiff_header.classify_magnification` (D-16) with those ranges.
  - `path` is `ensure_within(slides_root, data_dir / row.slide_ref)` (D-13a).
  - Reads vendor, level count, level-0 dims and downsamples, `openslide.mpp-x/y`, `openslide.objective-power`, `aperio.AppMag`, and `tiff.ImageDescription` via `parse_aperio_description` (one parser).
  - `md5_verified` comes from the sidecar; re-hash only with `--rehash`. The first failing check sets `qc_status=fail` and its `X_QC_*` code.
- **D-42:** (tissue estimate, same defaults as `prepare_features.py:96-98,124`)
  - `read_thumbnail(osr, 1024)` → `detect_tissue(thumb, w, h, TissueDetectionConfig())` → `generate_patch_grid(PatchGridConfig(PatchExtractionConfig(256, 256, TARGET_MPP, 0.5, 0.5, min_tissue_fraction=0.1, max_patch_count=100_000, mpp_tolerance=0.05)), …)`. Every number comes from `QcConfig` / `PATCH_DEFINITION`, never from literals.
  - Records `est_tissue_patches = accepted_count` and `grid_candidates = total_candidates`. The Phase 4 cap error → `X_QC_GRID_CAP`.
  - This is an estimate only; Phase 7 builds the real manifests.
- **D-43 (`qc/slides_qc.csv`, sorted by patient_id, no timestamps; the locked contract for Phase 7 `load_acquisition_metadata`/`select_pilot` and the Phase 8 slide pick):** `patient_id,slide_id,gdc_file_id,class_label,site_id,split,fold,md5_verified,open_ok,vendor,level_count,level0_width,level0_height,mpp_x,mpp_y,objective_power,app_mag,mag_class(40x|20x|other|unknown),appmag_mpp_mismatch,header_mpp_delta,scanner_id,scan_year,compression(JPEG|J2K|other|unknown),mirax_converted,tissue_fraction,est_tissue_patches,grid_candidates,qc_status(pass|fail),qc_reason,qc_detail`. Timings and versions go to the non-hashed `qc/qc_run_v1.json`.
- **D-44 (contact sheet and manual review):**
  - `qc/contact_sheet_p{NN}.png`: 30 tiles per page (6×5), tile ≤ 256 px. **Blinded** captions `p{NN}-{tile:02d} · {slide_id[6:14]}`: no class, barcode or site.
  - **Blinded order:** tiles are ordered by `slide_id` ascending (a sha256 of the path, so it does not follow class or site). They are never ordered by `patient_id`: barcode order groups tiles by TSS code, which is a perfect class proxy (DATASET §3.2), and would partly un-blind the review.
  - `qc/contact_sheet_index.csv` = `page,tile,slide_id`.
  - `qc/manual_review.csv` = `slide_id,page,tile,decision(pass|fail|),detail`. Created as a template if missing, **never overwritten**. A fail becomes `X_QC_MANUAL`.
  - PNG only; never write `.tif` under `data/raw` (the registry would discover it).
- **D-45 (confounders):** `qc/confounders_v1.json` + `.md` give class × {scanner_id, mag_class, compression, scan_year, vendor, appmag_mpp_mismatch, mirax_converted} for all, dev and test, beside the frame tables from D-18.
  - Descriptive counts only; no p-values.
  - Warning `class_exclusive_level` when a level with n ≥ 5 occurs in one class only.
- **D-46 (failure intake):**
  - `qc/qc_failures.csv` (`gdc_file_id,patient_id,reason_code,source(auto|manual|download|prepare),detail`, sorted) merges automatic QC fails, manual fails, `_logs/download_failures.csv` and `qc/external_failures.csv`.
  - `external_failures.csv` is appended only via `qc_slides.py add-failure (--slide-id ID | --gdc-file-id ID | --patient-key KEY) (--reason X_QC_* | --prepare-code CODE) --source {manual,prepare} --detail TEXT`. This is the Phase 7 feedback path (07-CONTEXT D-07).
    - `--patient-key` accepts the R-27 key that Phase 7 outputs carry. It is resolved by computing `patient_key(task_id, patient_id)` over the selected rows; zero or several matches exit 2.
    - Every identifier is validated (D-13a / `is_valid_slide_id`) before use.
    - Tools never edit `qc/manual_review.csv` (one row per contact-sheet slide, human-owned). Phase 7 must use `add-failure`, not append to `manual_review.csv` (D-58).
  - `tcga_nsclc.PREPARE_FAILURE_REASONS = {slide_unreadable: X_QC_OPEN, no_mpp: X_QC_NO_MPP, mpp_out_of_tolerance: X_QC_MPP_RANGE, candidate_cap_reached: X_QC_GRID_CAP, too_few_patches: X_QC_TISSUE}`. Engineering failures (`slide_id_mismatch`, `cuda_out_of_memory`, `feature_cache_error`, `internal_error`, `manifest_error`) are refused with exit 2 `E_NOT_REPLACEABLE`: fix and rerun, never replace. `slide_missing` is also refused: it means "run `download.py fetch`", not "replace".
- **D-47 (`replacement.apply_qc_replacements(result, failures) -> SelectionResult`; `draw --qc-failures qc/qc_failures.csv`):**
  - The draw is recomputed on the **full** frame (QC never changes an order).
  - Each failed selected patient is replaced by the next unused reserve of the same unit and class (rank order); the replacement inherits `split` and `fold` (the only fold column). A failed reserve moves on to the next one.
  - If the reserve is exhausted, the lowest-ranked selected patient of the other class in the same unit gets `X_BALANCE_DROP` (balance kept, warning raised).
  - Fully deterministic from (frozen metadata, `headers_v1.jsonl`, `qc_failures.csv`, config).
  - Post-freeze changes are detected downstream: Phase 7's `cv_split_v1.json` pins the dataset sha256.
- **D-48 (CLI `qc_slides.py`):**
  - `run [--only-new] [--workers 1] [--contact-sheet] [--rehash]`, `add-failure …`, and `finalize`.
  - `finalize` writes `qc/qc_final_v1.json` `{status: complete|incomplete, selected, qc_pass, pending_replacements, unreviewed}`. `complete` requires every selected slide verified and QC-passed, every manual decision filled, and no replacement left undownloaded.
  - Loop: fetch → qc run → draw --qc-failures → fetch → qc run --only-new → … → finalize → verify.

### J. DATA-06 redaction and acknowledgement
- **D-49 (redaction):** add `public_display_name(relative_path: str | PurePosixPath, slide_id: str) -> str` to `src/ai/wsi_ai/slide_identity.py` (already imported by the registry, `slide_registry.py:25`). It uses the `wsi_ai.privacy` patterns (D-56), so there is one regex per identifier kind.
  - Any path part matching `privacy.TCGA_BARCODE` (`TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}`, case-insensitive) → `"TCGA slide {slide_id[6:14]}"`.
  - Else any part matching `privacy.GDC_UUID` (`[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}`) → `"Slide {slide_id[6:14]}"`.
  - Else `PurePosixPath(p).stem`, so CMU-1 is unchanged.
  - `slide_registry.py:125` becomes `display_name=public_display_name(rel, slide_id)` (`rel` and `slide_id` exist at :121-122). The rule is not configurable, and the frontend is unchanged. It is 06-01 task 1, before any Phase 6 TCGA download. Redacted names still sort after "CMU-1" (`slide_registry.py:91`), so Phase 4's real-slide tests, which rely on `slides[0]` being CMU-1, stay valid. For the Phase 4 spike slides that already sit in the final layout, see D-58.
- **D-50 (leak test, DATA-06 API part):** a synthetic TIFF at `<data_dir>/tcga_nsclc/slides/<uuid>/TCGA-Z9-A001-01Z-00-DX1.<UUID>.tif` (plus a corrupt `.svs` sibling) is served through the app built on the existing tmp `settings`/`data_dir` fixtures (no new Settings fields; R-40).
  - The test **enumerates every GET route in `app.routes`** instead of a fixed list, so `/api/health`, `/api/slides`, `/api/slides/{id}`, `/api/slides/{id}/analysis-status`, `/api/slides/{id}/patch-extractions`, `/api/slides/{id}/features`, `/api/slides/{id}/features/{feature_id}`, `/api/inference/{id}`, `/api/jobs/{id}`, the tissue-mask routes and every future route are covered automatically.
  - Path parameters are filled from fixtures: both `slide_id`s, the corrupt-file error path, and IDs created by the fixture where cheap (e.g. a tissue mask via its POST route). Otherwise they get well-formed unknown IDs, whose 404 bodies are scanned too. `{level}/{tile}` gets `0/0_0`.
  - Every JSON body must give `privacy.scan_public_payload(body) == []`. The DZI XML body is scanned as `{"xml": text}` with `url_fields={"xml"}`, because its `xmlns` URL is legitimate. Image bodies are skipped. As belt and braces, the literal fixture barcode, UUID and file name must not appear as substrings of any body.
  - App-relative route URLs such as `dzi_url` (`slide_manager.py:216`) and `overlay_url` (`schemas/tissue.py:48`) are legitimate: `PATH_LIKE` exempts `/api/…` (D-56).
  - The test depends on 04-01 having removed `data_dir` from `/api/health` (04-CONTEXT D-15, HYG-03). That absolute path would otherwise be a DATA-06 violation under the amended "no … path through any API" wording.
- **D-51 (texts in `tcga_nsclc.py`):**
  - `TCGA_ACKNOWLEDGEMENT` = "The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga."
  - `GDC_CITATION` = Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.
  - `ATTRIBUTION_TEMPLATE` = "Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release {release} (dbGaP {dbgap})." (DATASET §6). "TCGA-LUAD"/"TCGA-LUSC" are project ids, not barcodes; `privacy.TCGA_BARCODE` does not match them (tested).
  - **Single source (R-39):** these constants are the only copy of the wording. The YAML carries them into `TaskConfig.extra`, and D-32 is the channel to Phases 7, 10 and 15. Phase 10 "About data" and the Phase 15 PDF (provenance appendix plus a footer data line, RPT-03 `pdftotext` check) render them by import or through `public_dataset_summary`, never by copying the text into templates or i18n files (D-58). README and runbook contain the exact strings, and `test_datasets_docs.py` compares them to the constants.
- **D-52 (docs):**
  - New `docs/dataset-tcga-nsclc.md`, the single runbook: cohort definition, label rule, codes, commands, policy, measured throughput with its honesty level, acknowledgement, "restart the backend after downloads and after `prune`", "leave `WSI_DATA_DIR` unset (default `<repo>/data/raw`) or set it to that **absolute** path; a relative value is refused (R-42)", and the annotation/alias reconciliation table with rationale (D-11).
  - README section "Acknowledgements & data".
  - Links from `experiments/README.md` and `docs/DEV_GUIDE.md` §Experiments.
  - No doc, ADR or committed file contains a barcode, GDC UUID or slide file name (R-27). Where a patient must be referenced, for example to explain an `expected_vs_actual` difference, docs use counts or `patient_key` (D-57). A test scans the committed Phase 6 files (D-57).
  - `docs/TODO.md` gets tracked items for the deferred registry live refresh (`slide_registry.py:69-70`) and the `file_size_bytes` quasi-identifier, so they are owned rather than just mentioned.

### K. Errors, exit codes, config
- **D-53:** `GdcError`, `SelectionError`, `SelectionInvariantError`, `DownloadError`, `QcError` carry a `.code` ∈ {`E_GDC_UNAVAILABLE, E_GDC_PAGINATION, E_RELEASE_MISMATCH, E_METADATA_TAMPERED, E_METADATA_INCONSISTENT, E_METADATA_DRIFT, E_UNKNOWN_ANNOTATION_CATEGORY, E_SITE_SLUG_COLLISION, E_HEADERS_MISSING, E_FRAME_TOO_SMALL, E_TEST_UNREACHABLE, E_INVARIANT, E_NOT_REPRODUCIBLE, E_RANGE_UNSUPPORTED, E_DISK_SPACE, E_MD5_MISMATCH, E_NETWORK, E_NOT_REPLACEABLE, E_UNSAFE_NAME, E_UNSAFE_PATH, E_SYNTHETIC_GUARD, E_NONCANONICAL_LAYOUT`}. `privacy.PrivacyLeakError` (D-56) is separate and has no `.code` enum.
- **D-54 (CLI exit codes; reconciled 2026-09-29 to the shared 07 D-05 table, which R-41 applies to every CLI in Phases 5–9 and 16; no number is reused with another meaning):**

  | Code | Meaning in the Phase 6 CLIs | `.code` values |
  |---|---|---|
  | 0 | ok | — |
  | 1 | partial or transient failure: ≥ 1 item failed, or the GDC stayed unavailable after retries; nothing canonical is written for the failed items, and rerunning resumes | `E_GDC_UNAVAILABLE`, `E_NETWORK`, `E_RANGE_UNSUPPORTED`, `E_MD5_MISMATCH` (per file) |
  | 2 | usage, config or preflight | argparse errors, `E_SYNTHETIC_GUARD`, `E_NONCANONICAL_LAYOUT`, `E_RELEASE_MISMATCH` (pass `--accept-release`), `E_DISK_SPACE`, `E_NOT_REPLACEABLE`, `E_UNSAFE_NAME` (a command-line id), `E_HEADERS_MISSING`, `E_UNKNOWN_ANNOTATION_CATEGORY`, `E_SITE_SLUG_COLLISION`, `E_FRAME_TOO_SMALL`, `E_TEST_UNREACHABLE`, `PathConfigError` (relative `WSI_*`, R-42) |
  | 3 | integrity | `E_METADATA_TAMPERED`, `E_METADATA_INCONSISTENT`, `E_METADATA_DRIFT`, `E_GDC_PAGINATION`, `E_INVARIANT`, `E_UNSAFE_PATH`, `E_NOT_REPRODUCIBLE` |
  | 4, 5, 6, 7, 8 | **never used by Phase 6.** They keep their shared meanings (test access refused, `gpu_busy`, missing features, invalid model card, shortcut review); no Phase 6 CLI touches the GPU, the test lock or features | — |

  Every non-zero exit prints `{"error": <.code>, "message": …}` on stderr, so callers switch on the code, not the number. The earlier draft used 3 = disk, 4 = release mismatch, 5 = GDC unavailable, 6 = pagination and 7 = not reproducible; every one of those collided with a shared meaning, so they were remapped.
- **D-55 (config):** the only new env var is `WSI_GDC_API_URL`, read by `gdc.py` and the CLIs, never by backend `Settings`. Data directories come from the existing `WSI_DATA_DIR` through `wsi_ai.runtime.paths.raw_data_dir()` (R-25, R-42, D-02); the value must be absolute or unset.

### L. Cross-phase interfaces (SUMMARY R-25..R-39)
- **D-56 (`src/ai/wsi_ai/privacy.py`, R-28; Phase 6 owns it; Phases 7, 10, 13, 14, 15 and 16 consume it):** torch-free, stdlib `re` only.
  - Compiled patterns, public names:
    - `TCGA_BARCODE` = `(?i)\bTCGA-[A-Z0-9]{2}-[A-Z0-9]{4}\b`. It does not match the project ids `TCGA-LUAD`/`TCGA-LUSC`.
    - `GDC_UUID` = `(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b`.
    - `INTERNAL_ID` = `\b(?:slide|inf|job|ext|feat)_[0-9a-f]{16}\b`.
    - `PATH_LIKE`, **anchored**, with these alternatives:
      - an absolute POSIX root: a `/` at a token boundary (start, whitespace, quote, `(`, `=`, `,`, `;`) followed by ≥ 2 path segments, except app-relative API routes beginning `/api/`;
      - a Windows drive root `[A-Za-z]:[\\/]` at a token boundary (not preceded by a letter or digit, so the `s:/` inside `https://` does not match) or a UNC `\\host\`;
      - `~/`;
      - `data/` or `tcga_nsclc/` at a token boundary;
      - a token ending in `.svs`, `.csv`, `.h5`, `.pt` or `.safetensors`.
    - `URL_OR_DOI` (helper) = `https?://\S+` or `doi:\s*10\.\d{4,9}/\S+`.
  - **There is never a bare "no `/`" rule:** `LUAD/LUSC`, `1/2`, `and/or` and `/api/slides/slide_…/slide.dzi` all pass.
  - `scan_public_payload(obj, *, url_fields: Collection[str] = (), forbid_internal_ids: bool = False) -> list[PrivacyFinding]`:
    - walks dicts, lists and tuples recursively, scanning keys as well as string values;
    - in a value whose key is in `url_fields`, URLs and DOIs are removed first and the rest is scanned;
    - anywhere else, a URL or DOI is a finding (`URL_OUTSIDE_ALLOWED_FIELD`);
    - `PrivacyFinding(pointer: str (JSON pointer), kind ∈ {PATH_LIKE, TCGA_BARCODE, GDC_UUID, INTERNAL_ID, URL_OUTSIDE_ALLOWED_FIELD, PATIENT_KEY, ARTIFACT_REF})` carries **no matched text**, so logging a finding never re-leaks it. The last two kinds are emitted only by `scan_committed_json` (below);
    - `INTERNAL_ID` is checked only with `forbid_internal_ids=True`. That is the on/off switch Phases 7 and 16 asked for: on for public artifacts (model cards, PDFs, LLM prompts: Phase 13 R-PII-01) and, through `scan_committed_json`, for committed measurement JSON; off (the default) for API bodies, which legitimately carry `slide_…` IDs, and for git-ignored registries and run files (artifact policy below).
  - `assert_public_payload_clean(obj, **kw)` raises `PrivacyLeakError(findings)`.
  - `PATH_LIKE` does not import `paths.is_absolute_path_string` (the 05-CONTEXT deferred note asks about reusing it). That helper flags every leading `/`, including the `/api/…` routes that API bodies legitimately carry, and importing it would make `privacy` depend on the path module. Instead a parity test asserts that both flag the shared absolute-path samples (POSIX root with ≥ 2 segments, `~/`, `C:\`, `C:/`, UNC) and records `/api/…` as the one intended difference.
  - **Artifact policy (R-43, XR-09; reconciled 2026-09-29).** One module, two profiles. Every writer of a JSON artifact uses exactly one of them, and runs its check **before** writing; a finding writes nothing.

    | Profile | Artifacts | Location | Check | Allowed | Rejected |
    |---|---|---|---|---|---|
    | **Committed JSON** | benchmarks, pilot summaries, spike results, coverage summaries: Phase 4 `experiments/benchmarks/*.json`, Phase 7 `tcga_resnet_pilot.json`, Phase 8 `phase8_multi_encoder_{cmu1,tcga40x}.json`, any later committed measurement JSON | tracked in git | `assert_committed_json_clean(obj)` | role labels (`cmu1`, `tcga_40x_bench_a`, `pilot_01`, Phase 4's `A_j2k`), aggregates and measurements, sha256 digests, `artifact_ref`s | `slide_`/`ext_`/`feat_`/`inf_`/`job_` ids (`INTERNAL_ID`), `patient_key` (`PATIENT_KEY`), TCGA barcodes, GDC UUIDs, file names, `data/…`, `experiments/runs/…` and absolute paths, malformed refs (`ARTIFACT_REF`) |
    | **Git-ignored registry** | per-slide registries, coverage and run reports that carry internal ids: Phase 7 `cohort_extractions_v1.json` and the prepare report; Phase 8 `cohort_features_v1.json`, `failures.json` and the benchmark id sidecars | only under `data/splits/**` or `experiments/runs/**` | `assert_public_payload_clean(obj)` (`forbid_internal_ids=False`, the default) | internal ids and `patient_key` | TCGA barcodes, GDC UUIDs, file names and paths (`PATH_LIKE`), URLs outside `url_fields` |

    - `scan_committed_json(obj) -> list[PrivacyFinding]` is `scan_public_payload(obj, forbid_internal_ids=True)` plus three committed-only checks:
      - `PATIENT_KEY` = `\bpat_[0-9a-f]{16}\b` (kind `PATIENT_KEY`). R-27's pseudonym belongs in registries; it is neither a role label nor an aggregate, which is all R-43 admits in committed JSON;
      - `experiments/runs/` at a token boundary (kind `PATH_LIKE`). `data/` is already a `PATH_LIKE` anchor, so both registry roots are caught when written as paths;
      - every mapping with an `artifact` key must be exactly `{artifact, sha256}`, with `artifact` matching `ARTIFACT_NAME` and `sha256` matching `^[0-9a-f]{64}$` (kind `ARTIFACT_REF`).

      `assert_committed_json_clean(obj)` raises `PrivacyLeakError(findings)`.
    - `ARTIFACT_NAME` = `^[a-z0-9]+(?:_[a-z0-9]+)*$`, ≤ 64 characters: the git-ignored file's stem, prefixed by its run-dir name when the stem alone is not unique. It has no directory, `.` or extension. Examples: `cv_split_v1`, `cohort_extractions_v1`, `cohort_features_v1`, `phase8_bench_ids_cmu1`, `tcga_nsclc_prepare_resnet_v1_prepare_report`.
    - `artifact_ref(name, sha256) -> {"artifact": name, "sha256": sha256}` validates both and raises `ValueError`. Committed JSON refers to a git-ignored artifact **only** this way, never by path. Mapping a name back to a file is the reading code's job (through `wsi_ai.runtime.paths`), never the JSON's.
    - The plain `scan_public_payload(obj, forbid_internal_ids=True)` stays the check for model cards, PDFs and LLM prompts (Phases 7, 13, 15, 16). Those may carry a `cohort_id` or run ids, and are not measurement summaries. `PATIENT_KEY` and `ARTIFACT_REF` are emitted only by `scan_committed_json`, so R-28's `INTERNAL_ID` and every existing call keep their behaviour (the change is additive).
    - Committed configs and checksum files (the task YAML's `dataset_manifest`, `SHA256SUMS.v1`, Phase 9's ablation YAML) need repo-relative paths to work. They are outside this profile and keep D-33 + D-57.
    - Registries sit only where git ignores them: `test_cohort_paths_gitignore_rules` asserts that `data/splits/**` and `experiments/runs/**` are ignored and `experiments/benchmarks/*.json` is not.
    - **Shape fixture.** `src/ai/tests/fixtures/committed_artifact_shapes.py` (stdlib only, no pytest import) holds the exact allowed payload shapes:
      - `PHASE7_PILOT`: `bench-tcga-prepare/1.0` (07 D-08) with the ten rows keyed by the role labels `pilot_01`..`pilot_10` instead of `patient_key`/`slide_id` (R-43), the `aggregate` block, and `sources: [artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", …)]`;
      - `PHASE8_BENCH_CMU1` and `PHASE8_BENCH_TCGA40X`: `phase8_multi_encoder_benchmark/1.0` (08 D-41) with `slide_role` and `inputs[]` refs, and no `slide_id`, `extraction_id` or `feature_ids`;
      - `PHASE4_SPIKE`: role labels `A_j2k`/`B_jpeg40x`/`C_20x` (04 D-04);
      - the registry shapes `PHASE7_COHORT_EXTRACTIONS`, `PHASE8_COHORT_FEATURES` and `PHASE8_BENCH_IDS_SIDECAR`.

      Phases 7 and 8 import it in their writer tests and assert that the writer's key tree equals the fixture's, so a schema drift fails in the writer's own suite. A deliberate schema change edits the fixture in the same commit.
  - Phase 6 uses it in D-32, D-49 and D-50 and in the committed-artifact scan (D-57).
  - Stability: the exported names above, including `scan_committed_json`, `assert_committed_json_clean`, `artifact_ref`, `ARTIFACT_NAME` and `PATIENT_KEY`, are the contract. Phase 13 includes `privacy.py` in its ruleset hash, so a pattern change after Phase 13 lands forces a `rules_v1` bump (13-CONTEXT). Changes must therefore be additive and covered by `test_privacy.py`.
- **D-57 (identifier confinement, R-27):** TCGA barcodes, GDC UUIDs and slide file names exist only in files under `data/raw/tcga_nsclc/**` (frozen metadata, manifests, label CSV, QC and log files, slide and quarantine dirs) and in memory.
  - Not in the committed YAML, `SHA256SUMS.v1`, docs, ADR, README, CLI stdout or summary JSON (these use `slide_id`, `patient_key` and counts), or any API body.
  - Where a Phase 6 artifact outside that tree must refer to a patient, it uses `wsi_ai.tasks.labels.patient_key(task_id, patient_id)` (Phase 5 CV-02). Phase 6 never re-implements the hash.
  - Two tests scan committed artifacts with `privacy.TCGA_BARCODE`, `privacy.GDC_UUID` and a `\.svs\b` check. `PATH_LIKE` is not applied here, because these files legitimately hold repo-relative paths.
    - 06-01 `test_generated_yaml_and_sums_have_no_barcodes_uuids_filenames` renders the YAML and `SHA256SUMS.v1` from a synthetic run and scans them.
    - 06-03 `test_docs_have_no_barcodes_uuids_filenames` scans the README, the runbook, `experiments/README.md`, `data/raw/README.txt` and the ADR section.
- **D-58 (handoffs other phases must adopt; Phase 6 cannot edit their CONTEXT files, so their planners must pick these up):**

  | Consumer | Must adopt |
  |---|---|
  | Phase 4 / 04-04 | Spike slides land in the final layout under `data/raw/tcga_nsclc/slides/` (04-CONTEXT D-35; R-27-compliant), but until 06-01 task 1 (D-49) merges their `display_name` would show the barcode. Until then, do not run the backend or UI against `data/raw` with them present (in-process pytest is fine; CMU-1 stays `slides[0]`), or publish them under a non-discoverable suffix (`<file_name>.spike`), which the runbook renames before `fetch` adopts them (D-35). 04-CONTEXT's references "Phase 6 D-32..D-34" now mean D-34 (sidecar schema) and D-36 (Content-Range). Phase 4's committed spike JSON already carries role labels only (04 D-04), which the R-43 committed profile accepts (`PHASE4_SPIKE` in the D-56 shape fixture); pointing its `sanitize()` at `wsi_ai.privacy` stays an optional Phase 18 item (deferred). |
  | Phase 7 | Mostly reflected in the revised 07-CONTEXT (2026-09-29); keep it that way:<br>• read `dataset.fold_column` (= `fold`, repeat 0), with no `cv_fold_columns`/`fold_r1`/`fold_r2` (07 D-02/D-13);<br>• per-slide acquisition metadata comes from `qc/slides_qc.csv` joined on `slide_id` (07 D-23);<br>• header data, if ever needed, comes only from the canonical `qc/headers_v1.jsonl` (`qc/headers.jsonl` is a working log);<br>• slide-property failures go through `qc_slides.py add-failure --slide-id … \| --patient-key … --prepare-code … --source prepare`, and `manual_review.csv` is never edited (07 D-07);<br>• the model card's `training_data` comes from `public_dataset_summary(task)` (07 D-30);<br>• **R-43 (XR-09):** `cohort_batch.assert_public_json` wraps `privacy.assert_committed_json_clean` for the committed pilot JSON. Pilot rows are keyed by role labels `pilot_01`..`pilot_10`, not `patient_key` or `slide_id` (the 2026-09-29 07 D-08 draft keys them by `patient_key`, which `scan_committed_json` rejects). The role → `slide_id`/`patient_key` map stays in the git-ignored prepare report, cited as `artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", sha256)`. `write_cohort_extractions` and the prepare-report writer check with `assert_public_payload_clean` (registry profile). The prepare report's absolute `paths{}` block (07 D-05) therefore moves to stdout only, because `PATH_LIKE` rejects absolute paths in registries (as 05 D-02 already requires for reports). `model_card.validate_model_card` keeps `scan_public_payload(…, forbid_internal_ids=True)`. The pilot writer test compares its key tree with `PHASE7_PILOT` (D-56 shape fixture);<br>• the patch definition must equal `tcga_nsclc.PATCH_DEFINITION` (07 D-10; a preflight can assert this).<br>`wsi_ai.privacy` lands in 06-01 task 1. |
  | Phase 8 | Reflected in the reconciled 08-CONTEXT (2026-09-29, 08 D-01/D-39/D-41): the committed `phase8_multi_encoder_{cmu1,tcga40x}.json` use `slide_role` ∈ {`cmu1`, `tcga_40x_bench_a`}, aggregates and `inputs[]` `artifact_ref`s, checked by `assert_committed_json_clean`; `slide_id`/`extraction_id`/`feature_ids` move to git-ignored sidecars under `experiments/runs/phase8_benchmarks/`; `cohort_features_v1.json`, `failures.json` and the sidecars use the registry profile. The benchmark writer test compares its key trees with `PHASE8_BENCH_*` and `PHASE8_BENCH_IDS_SIDECAR`. |
  | Phase 10 | Reflected in the revised 10-CONTEXT D-57 (`GET /api/about/data`): "About data" renders `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` and the attribution by importing `wsi_ai.datasets.tcga_nsclc`, which imports without torch, httpx or openslide (D-01), with no copied text (R-39). Payloads are checked with `scan_public_payload(…, url_fields={"acknowledgement","attribution","gdc_citation"})`. |
  | Phase 13 | R-PII-01 reuses the `wsi_ai.privacy` patterns (with `forbid_internal_ids` where relevant). GENERATION-SAFETY §5.1's `tcga_nsclc_luad_lusc_v1` reads `tcga_nsclc_luad_lusc`. |
  | Phase 15 | Reflected in the revised 15-CONTEXT: the PDF provenance appendix **and** a footer data line render the constants, copied verbatim at build time from `wsi_ai.datasets.tcga_nsclc` and never retyped or read from YAML. The earlier `about.tcga_acknowledgement` copy is gone. RPT-03's `pdftotext` asserts the exact `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` strings (R-39). Any drift between the rendered text and the constant is a Phase 15 test failure. |
  | Phases 7, 9, 16 | Outputs outside `data/raw/tcga_nsclc/**` use `patient_key` (R-27) and are scanned with `wsi_ai.privacy`: git-ignored run files and registries with the registry profile, committed measurement JSON with `assert_committed_json_clean` (role labels + aggregates, no `patient_key`; R-43). |
  | Phases 5–9, 16 (R-41) | Phase 6 CLIs follow the shared exit-code table (D-54) and never use 4, 5, 6, 7 or 8. |

### Claude's Discretion
- Helper decomposition, private dataclass names beyond those locked above, progress printing.
- The synthetic GDC fixture generator (`src/ai/tests/gdc_fixtures.py`, uuid5 IDs, `TCGA-Z*` barcodes, deliberately swapped TSS codes, plus a few deliberately unsafe `file_name`/`file_id` rows for D-13a) and the stdlib fake GDC HTTP server (in-thread in the test process). **Locked:** one generator, importable by both suites. It is pure stdlib with no pytest import at module level. A new `experiments/tests/conftest.py` inserts `Path(__file__).resolve().parents[2] / "src/ai/tests"` into `sys.path` (R-25: repo root from `__file__`, never the CWD), so `experiments/tests/fake_gdc_server.py` imports `gdc_fixtures` directly; there is no copy.
- Probe chunking within the D-17 caps; the YAML emitter (template vs `safe_dump(sort_keys=False)`), as long as `verify` is byte-stable.
- Contact-sheet layout within D-44; a memory guard for huge thumbnail levels; an optional human-readable `frame_summary.md`.
</decisions>

<plan_breakdown>
## Plan Breakdown

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"` (always quoted). `PY="$REPO/src/backend/.venv/bin/python"`.

**Waves (R-37: per plan, `parallelization.task_level: false`; a plan is never split across waves):** wave 1 = 06-01, wave 2 = 06-02, wave 3 = 06-03. The code dependencies make the plans strictly sequential:
- 06-02's probe and downloader need `gdc.py` (`GdcClient.stream_range`, `parse_content_range`, `md5_file`), the package skeleton, the `tcga_nsclc` constants and `experiments/tests/fake_gdc_server.py` from 06-01;
- 06-03's E2E loop needs 06-02's download engine and CLI.

The earlier draft ran 06-02 tasks 1–5 in parallel with 06-01, which would have failed at import or produced conflicting copies, so it is withdrawn. Each plan's `depends_on` below is explicit and names earlier-phase plans too.

### 06-01 — `wsi_ai.datasets.gdc` + `build_selection.py`: freeze, label rule, exclusions, institutions, balanced draw + reserve, test/fold, CSV + task YAML, redaction
- **Objective:** A deterministic, torch-free metadata→cohort builder, proven on synthetic fixtures. Ship the project-wide privacy scanner (R-28). Freeze the real GDC metadata and build the real frame. Close the display-name leak as the first task.
- **Requirements:** DATA-01 (I,S; plus a real freeze), DATA-02 (I,S; R after the draw in 06-02), DATA-06 (Phase 6 API part: `wsi_ai.privacy`, redaction, all-GET-routes scan; I,S).
- **Files:**
  - Create: `src/ai/wsi_ai/privacy.py`; `src/ai/wsi_ai/datasets/{__init__,gdc,institutions,tcga_nsclc,selection,cohort_io}.py`; `experiments/datasets/tcga_nsclc/build_selection.py`; `src/ai/tests/{gdc_fixtures.py,fixtures/committed_artifact_shapes.py,test_privacy.py,test_datasets_gdc.py,test_datasets_institutions.py,test_datasets_selection.py,test_datasets_label_csv_loaders.py,test_datasets_torch_free.py,test_slide_display_name.py}`; `src/backend/tests/test_tcga_redaction.py`; `experiments/tests/{conftest.py,fake_gdc_server.py,test_tcga_nsclc_selection_cli.py}`; `docs/dataset-tcga-nsclc.md` (first sections: `expected_vs_actual` and the D-11/D-14 reconciliation table, written in task 9; 06-03 completes it). The fake server implements every endpoint, including `/data/{id}` with Range and fault injection, so 06-02 never edits it.
  - Modify: `src/ai/wsi_ai/slide_identity.py`, `src/backend/app/services/slide_registry.py` (:125), `src/ai/pyproject.toml`, `src/ai/wsi_ai/__init__.py` (docstring).
- **Tasks:**
  1. `wsi_ai/privacy.py` (D-56) including the R-43 artifact policy (`scan_committed_json`, `assert_committed_json_clean`, `artifact_ref`, `ARTIFACT_NAME`, `PATIENT_KEY`) and the shape fixture `fixtures/committed_artifact_shapes.py`, then the D-49/D-50 redaction on top of its patterns. *Verify:* `test_privacy.py` (including the R-43 shape tests), `test_slide_display_name.py` and `test_tcga_redaction.py` pass; the backend suite stays green.
  2. Package skeleton, idempotent httpx dependency, torch-free subprocess test (D-01, D-03). *Verify:* `test_datasets_torch_free`.
  3. `gdc.py` (D-05, D-36 parser, `md5_file`). *Verify:* `httpx.MockTransport` tests.
  4. `institutions.py` (D-14, D-15). *Verify:* the institution tests.
  5. `tcga_nsclc.py` constants (every `Reason` incl. `X_UNSAFE_NAME`, `SelectionConfig`, `MPP_40X`/`MPP_20X`/`MIN_TISSUE_PATCHES`/`PATCH_DEFINITION`, texts, `PREPARE_FAILURE_REASONS`, annotation sets and rules, `validate_file_identity`, `slide_ref_for`, `public_dataset_summary`) and `selection.build_frame` (D-09..D-13a, D-20). *Verify:* the label/exclusion/unsafe-name tests.
  6. `draw_selection`, test set, `fold`, invariants, both magnification policies and `auto` = balance-if-feasible on synthetic headers (D-19, D-21..D-26). *Verify:* the draw tests.
  7. `cohort_io` (`render_outputs`, the relative-path rule, `ensure_within`), sha256 files, `cohort_id`, YAML generation with `task_name`/`description`, and the synthetic and canonical-layout guards (D-02, D-08, D-27..D-33). *Verify:* the byte-identity, loader-acceptance and guard tests.
  8. CLI `freeze|frame|draw|verify` with R-25 path resolution (D-02, D-06, D-07, D-54). *Verify:* the experiments CLI test against the fake server, run from a foreign CWD.
  9. **Real (approval; ≈3 MB):** `freeze` + `frame` on live GDC. Reconcile `ANNOTATION_*` and `INSTITUTION_ALIASES` with the frozen strings (code + test change). Write the reconciliation table with the exclude/keep rationale per category, and explain every `expected_vs_actual` difference, in `docs/dataset-tcga-nsclc.md` (counts and `patient_key` only, no barcodes; D-57). **Checkpoint (`checkpoint:human-verify`):** the user signs off the newly classified annotation categories and alias merges before 06-02's real draw (D-11).
- **Tests to add:**
  - `test_privacy.py`: `test_barcode_matches_but_project_ids_do_not` (`TCGA-LUAD`, `TCGA-LUSC` and the attribution text pass), `test_gdc_uuid_matches`, `test_path_like_anchored_positive_cases` (POSIX root, Windows drive, UNC, `~/`, `data/`, `tcga_nsclc/`, `.svs/.csv/.h5/.pt/.safetensors`), `test_no_bare_slash_rule` (`LUAD/LUSC`, `1/2`, `and/or`, `/api/slides/slide_…/slide.dzi` pass), `test_urls_and_dois_allowed_only_in_url_fields` (`TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` pass inside, fail outside), `test_internal_ids_flagged_only_when_forbidden`, `test_keys_are_scanned`, `test_findings_carry_pointer_not_matched_text`, `test_assert_public_payload_clean_raises`, `test_path_like_parity_with_paths_is_absolute_path_string` (shared samples flagged by both; `/api/…` the documented difference).
    - **R-43 artifact policy (XR-09 acceptance: the exact Phase 7/8 payloads through the shared scanner):**
      - `test_committed_json_allowed_shapes_pass` (parametrised over `PHASE7_PILOT`, `PHASE8_BENCH_CMU1`, `PHASE8_BENCH_TCGA40X`, `PHASE4_SPIKE` from the shape fixture): `scan_committed_json(shape) == []`, and so is `scan_public_payload(shape, forbid_internal_ids=True)`;
      - `test_committed_json_rejects_ids_and_identifiers` (parametrised: each allowed committed shape × one injected field). Expected kinds: `slide_id: slide_<16hex>`, `extraction_id: ext_<16hex>`, `feature_ids: {resnet50_trunc_imagenet: feat_<16hex>}`, `inference_id: inf_<16hex>`, `job_id: job_<16hex>` → `INTERNAL_ID`; `patient_key: pat_<16hex>` → `PATIENT_KEY`; the fixture barcode `TCGA-Z9-A001` → `TCGA_BARCODE`; a GDC UUID → `GDC_UUID`; the file name `TCGA-Z9-A001-01Z-00-DX1.<UUID>.svs` → `TCGA_BARCODE`, `GDC_UUID` and `PATH_LIKE`; `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` and `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json` → `PATH_LIKE`; `{"artifact": "data/splits/x.json", "sha256": …}`, `{"artifact": "cv_split_v1", "sha256": "abc"}` and a ref with an extra `path` key → `ARTIFACT_REF`. Every finding's pointer names the injected field, and `assert_committed_json_clean` raises;
      - `test_registry_profile_allows_internal_ids_but_not_identifiers` (parametrised over `PHASE7_COHORT_EXTRACTIONS`, `PHASE8_COHORT_FEATURES`, `PHASE8_BENCH_IDS_SIDECAR`): with their `slide_`/`ext_`/`feat_`/`pat_` values, `scan_public_payload(shape) == []`; injecting a barcode, a GDC UUID, a `.svs` file name or a `data/` path yields `TCGA_BARCODE` / `GDC_UUID` / `PATH_LIKE`;
      - `test_artifact_ref_validates_name_and_sha` (`artifact_ref("cv_split_v1", <64 hex>)` works; the names `data/splits/x.json`, `cv_split_v1.json`, `../x` and `CV_Split`, and a 63-hex sha, raise `ValueError`);
      - `test_plain_forbid_scan_unchanged_for_model_cards` (a card-like payload with `cohort_id` and run ids passes `scan_public_payload(…, forbid_internal_ids=True)`; `PATIENT_KEY`/`ARTIFACT_REF` are never emitted by it).
  - `test_datasets_gdc.py`: `test_dx_files_filter_matches_research_json`, `test_cases_filter_uses_files_prefix`, `test_query_paginates_until_total`, `test_query_short_pagination_raises`, `test_parse_release`, `test_parse_content_range_with_and_without_bytes_prefix`, `test_parse_content_range_rejects_garbage`, `test_manifest_tsv_parse`, `test_md5_file_matches_hashlib`, `test_client_headers_user_agent_identity_encoding_never_head`.
  - `test_datasets_institutions.py`: `test_aliases_merge_oicr_fox_chase_st_joseph`, `test_mayo_rochester_and_washu_mayo_distinct`, `test_site_slug_abs_iupui`, `test_slug_collision_raises`.
  - `test_datasets_selection.py`:
    - labels and exclusions: `test_label_from_project_id_not_filename` (swapped TSS code in the barcode leaves the label unchanged), `test_non_primary_diagnosis_rows_ignored`, `test_morph_outside_allowlist_X_MORPH`, `test_mixed_morph_excluded`, `test_metastasis_mimic_default_and_flag`, `test_recurrent_sample_X_SAMPLE_TYPE`, `test_file_name_inconsistency_X_META_INCOMPLETE`, `test_annotation_exclude_keep_and_redaction`, `test_annotation_rule_excludes_consent_identity_pathology_qc`, `test_unknown_annotation_category_fails_closed`, `test_one_slide_lowest_dx_then_filename_X_EXTRA_SLIDE`, `test_single_class_site_X_SITE_SINGLE_CLASS`, `test_unsafe_file_name_or_id_X_UNSAFE_NAME` (parametrised: `../x.svs`, `a/b.svs`, `a\b.svs`, `x..svs`, `.x.svs`, a non-UUID id such as `../../etc`), `test_slide_ref_for_rejects_traversal`;
    - draw: `test_hash_rank_independent_of_pythonhashseed` (subprocess with two seeds), `test_draw_balanced_per_site_exact_target`, `test_top_up_largest_sites_first`, `test_trim_when_over_target`, `test_reserve_disjoint_two_per_unit`, `test_test_split_whole_sites_exact_per_class`, `test_fold_column_site_disjoint_balanced_no_repeat_columns`, `test_fold_sizes_sum_to_dev_within_greedy_bound`, `test_split_val_is_fold0_test_fold_empty`, `test_balance_policy_balances_mag_within_site`, `test_40x_only_X_MAG20`, `test_auto_policy_balance_if_feasible_else_40x_only` (both branches, `fallback_reason` recorded), `test_headers_required_E_HEADERS_MISSING`, `test_frame_too_small_raises`, `test_seed_changes_selection`, `test_invariants_detect_injected_leak`;
    - artifacts: `test_frozen_metadata_tamper_detected`, `test_draw_rebuilds_frame_ignores_edited_frame_csv`, `test_outputs_byte_identical_two_runs`, `test_outputs_contain_no_timestamps_or_abs_paths`, `test_dataset_manifest_and_sums_paths_follow_relative_path_rule`, `test_ensure_within_rejects_escape_and_symlink`, `test_synthetic_metadata_cannot_write_canonical_task_config`, `test_synthetic_metadata_refuses_canonical_data_dir` (and every synthetic summary has `synthetic: true`), `test_canonical_outputs_require_canonical_layout_E_NONCANONICAL_LAYOUT`, `test_generated_yaml_and_sums_have_no_barcodes_uuids_filenames` (D-57).
  - `test_datasets_label_csv_loaders.py`:
    - `test_label_csv_loads_with_load_task_config_and_load_labeled_dataset` (with `data_dir`: slide_id ↔ slide_ref; the YAML's required `task_name` is present, and `dataset_manifest` resolves to the tmp CSV);
    - `test_predefined_make_split_accepts_builder_output`;
    - `test_site_preserved_kfold_accepts_fold_column` (Phase 5 API names; adapt to 05-PLAN);
    - `test_task_yaml_extra_has_provenance_ack_display_names` (includes `fold_column: fold` and no `cv_fold_columns`);
    - `test_public_dataset_summary_passes_privacy_scan` (replaces the unpassable "no `/`" test: `scan_public_payload(summary, url_fields=PUBLIC_TEXT_FIELDS) == []`, the allowlist includes both sha256 fields, and the texts equal the constants).
  - `test_datasets_torch_free.py`: `test_datasets_modules_import_no_heavy_deps` (covers `wsi_ai.privacy` too).
  - `test_slide_display_name.py`: `test_tcga_barcode_redacted`, `test_uuid_only_redacted`, `test_cmu1_unchanged`.
  - `src/backend/tests/test_tcga_redaction.py`: `test_tcga_display_name_redacted_in_list_and_metadata`, `test_no_barcode_uuid_filename_or_path_in_api_bodies` (enumerates every GET route of `app.routes`, D-50), `test_non_tcga_names_unchanged`.
  - `experiments/tests/test_tcga_nsclc_selection_cli.py`: `test_freeze_against_fake_gdc_and_release_guard` (release mismatch → exit 2 `E_RELEASE_MISMATCH`), `test_draw_then_verify_exit0_and_tamper_exit3` (`E_NOT_REPRODUCIBLE`; tampering covers an edited `exclusions_v1.csv`, an edited `frame_v1.csv` and a `SHA256SUMS.v1` line), `test_cli_paths_from_env_or_flag_never_cwd` (run from a foreign CWD with an absolute `WSI_DATA_DIR`, R-25; a relative `WSI_DATA_DIR` exits 2, R-42), `test_cli_exit_codes_follow_shared_table` (D-54: GDC unavailable after retries → 1, disk guard → 2, pagination short → 3, and no Phase 6 CLI ever returns 4–8; each non-zero exit prints its `.code` on stderr), `test_cohort_paths_gitignore_rules` (`git check-ignore`: `data/raw/tcga_nsclc/*`, including `quarantine/<id>/x.svs.quarantined`, ignored; `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` and `experiments/runs/phase8_benchmarks/phase8_bench_ids_cmu1.json` ignored (R-43 registry locations); the YAML, `SHA256SUMS.v1` and `experiments/benchmarks/phase8_multi_encoder_cmu1.json` not ignored; skip if git is absent).
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_privacy.py tests/test_datasets_gdc.py tests/test_datasets_institutions.py tests/test_datasets_selection.py tests/test_datasets_label_csv_loaders.py tests/test_datasets_torch_free.py tests/test_slide_display_name.py -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - Real: `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/build_selection.py freeze && "$PY" experiments/datasets/tcga_nsclc/build_selection.py frame`
- **Done when:** the new tests pass and the existing suites are green; the privacy scan passes on every GET route and `/api/slides` never shows a barcode; the R-43 shape tests pass on the exact Phase 7 pilot and Phase 8 benchmark shapes; `data/raw/tcga_nsclc/metadata/freeze_v1.json` and `manifest/frame_v1.csv` exist with explained counts; the user has signed off the annotation and alias reconciliation.
- **Wave:** 1. **depends_on:**
  - 04-01 (HYG-01 ignore rules; HYG-03 incl. `data_dir` removed from `/api/health`, which the all-routes scan needs);
  - 05-01 (CV-01..03: `site_preserved_kfold`, first-class `site_id`/`fold`, `TaskConfig.to_dict()` with `extra`, `patient_key`);
  - 05-04, the only plan that creates `wsi_ai/runtime/paths.py` (R-25; confirmed by R-42 and 05 D-01: `repo_root()`, `raw_data_dir()`, `PathConfigError`).

  It is `autonomous: false` because of the task 9 approval and sign-off checkpoint.

### 06-02 — Header probe + downloader (Range resume, MD5, atomic publish, sidecars, disk guard, JSONL log) + real draw + `--limit 2` pilot
- **Objective:** Measure the frame's scan heterogeneity without pixels, apply the magnification policy, freeze the real selection, and prove the downloader on two real slides.
- **Requirements:** DATA-03 (I,R), DATA-04 (I,S; R pilot), DATA-02 (R: real draw + verify).
- **Files:** create `src/ai/wsi_ai/datasets/{tiff_header,header_probe,download}.py`, `experiments/datasets/tcga_nsclc/{probe_headers,download}.py`, `src/ai/tests/{test_datasets_tiff_header.py,test_datasets_download.py}`, `src/backend/tests/test_cohort_file_discovery.py` (the registry-extension checks live in the backend suite, so `wsi_ai` tests never import `app.services.slide_registry`), `experiments/tests/test_tcga_nsclc_download_cli.py`.
- **Tasks:**
  1. `tiff_header.py` (D-16; `classify_magnification` takes its ranges from `tcga_nsclc`). *Verify:* tifffile-generated classic and BigTIFF files with Aperio descriptions, plus the exact DATASET §4.1 string.
  2. `header_probe.py` (D-17). *Verify:* the bounded-bytes and abort-on-200 tests.
  3. `probe_headers.py run|finalize` (D-18). *Verify:* the CLI resume/finalize test.
  4. `download.py` engine (D-34..D-39), with the D-13a guards before every open, write or replace. *Verify:* the fault-injection and unsafe-path unit tests.
  5. `download.py fetch|status|prune` (D-40; quarantine inside `data/raw/tcga_nsclc/quarantine/` with the `.quarantined` suffix). *Verify:* the kill-midway / resume / idempotent-rerun test and the prune tests.
  6. **Real (approval):**
     - `probe_headers.py run` → `finalize`;
     - **Checkpoint (`checkpoint:decision`, Q-A + Q-B):** show `header_summary_v1.json` and both simulated outcomes (`balance` vs `40x_only`: pairs_20x, per-site pairs, test reachability); the default is `auto` = balance if feasible (D-19). Requires the 06-01 task 9 sign-off;
     - `build_selection.py draw --cohort-size 150 --mag-policy auto` (or the user's choice) → `verify`;
     - commit `SHA256SUMS.v1` and the YAML;
     - `download.py fetch --limit 2` → `status`;
     - record MB/s and ETA (level R) in the runbook and cross-check them with Phase 4's `experiments/benchmarks/gdc_download.json` (SPK-04).
- **Tests to add:**
  - `test_datasets_tiff_header.py`: `test_parse_prefix_le_be`, `test_parse_bigtiff_prefix`, `test_ifd_finds_tag_270_and_259`, `test_parse_aperio_jpeg_description`, `test_parse_aperio_j2k_mirax_description`, `test_classify_magnification_ranges`, `test_appmag_mpp_mismatch_flag`, `test_probe_uses_range_and_bounded_bytes`, `test_probe_aborts_on_200_full_body`, `test_probe_retries_then_error_record`.
  - `test_datasets_download.py`:
    - `test_fresh_download_md5_and_atomic_publish`, `test_resume_uses_range_offset`, `test_content_range_without_bytes_prefix`, `test_200_instead_of_206_restarts`, `test_offset_mismatch_restarts`, `test_416_full_part_verifies`, `test_md5_mismatch_three_restarts_then_X_QC_MD5`, `test_429_5xx_backoff_injected_sleep`, `test_404_X_QC_UNAVAILABLE`, `test_metadata_drift_size_or_content_md5`;
    - `test_skip_when_sidecar_matches`, `test_spike_sidecar_accepted_for_skip`, `test_adopt_existing_without_sidecar`, `test_reverify_rehashes`, `test_disk_guard_refuses`, `test_dry_run_writes_nothing`, `test_limit_n`, `test_concurrency_bounds`, `test_jsonl_event_schema_no_filenames`;
    - safety: `test_download_refuses_unsafe_identity_E_UNSAFE_NAME`, `test_download_refuses_target_outside_slides_root_E_UNSAFE_PATH` (symlinked slide dir), `test_prune_quarantines_with_suffix_and_never_deletes`, `test_prune_skips_non_uuid_dirs_and_symlinks`.
  - `src/backend/tests/test_cohort_file_discovery.py`: `test_part_and_quarantined_files_never_discovered`, `test_cohort_sidecars_csv_png_jsonl_never_discovered` (both use the real `SlideRegistry` and `SUPPORTED_EXTENSIONS`; moved here from the wsi_ai suite for layering).
  - `test_tcga_nsclc_download_cli.py`: `test_fetch_interrupt_resume_idempotent`, `test_fetch_dry_run_and_limit`, `test_status_and_prune_dry_run`, `test_probe_headers_resume_and_finalize_canonical`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_datasets_tiff_header.py tests/test_datasets_download.py -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - Real: `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/probe_headers.py run --concurrency 4 && "$PY" experiments/datasets/tcga_nsclc/probe_headers.py finalize && "$PY" experiments/datasets/tcga_nsclc/build_selection.py draw --cohort-size 150 --mag-policy auto && "$PY" experiments/datasets/tcga_nsclc/build_selection.py verify && "$PY" experiments/datasets/tcga_nsclc/download.py fetch --limit 2 && "$PY" experiments/datasets/tcga_nsclc/download.py status`
- **Done when:** `headers_v1.jsonl` covers 100% of the frame (errors → `X_QC_HEADER`); the policy is recorded; `verify` exits 0; two real slides are `verified` with sidecars; MB/s is recorded.
- **Wave:** 2 (the whole plan). **depends_on:**
  - 06-01 (package skeleton, `gdc.py`, `tcga_nsclc` constants and D-13a helpers, `fake_gdc_server.py`, the real freeze + frame, and the task 9 sign-off);
  - 05-04 (`wsi_ai/runtime/paths.py`, the CLIs' path resolution, R-25/R-42);
  - 04-04 as a data prerequisite, not a code edge (`experiments/benchmarks/gdc_download.json` for the throughput cross-check; the adoptable spike slides).

  It is `autonomous: false` (Q-A/Q-B checkpoint, approvals).

### 06-03 — QC, contact sheet, confounder tables, reserve replacement, acknowledgement docs; full download by the user
- **Objective:** Turn the downloaded slides into a QC'd, replacement-complete, documented cohort that Phase 7 consumes unchanged.
- **Requirements:** DATA-05 (I,R), DATA-06 (docs; with 06-01 this completes the Phase 6 parts at I,S; the requirement stays Partial until Phases 10/15 render the constants, see the exit checklist), DATA-04 (R, full run), DATA-02 (R, post-replacement verify).
- **Files:**
  - Create: `src/ai/wsi_ai/datasets/{slide_qc,replacement}.py`, `experiments/datasets/tcga_nsclc/qc_slides.py`, `src/ai/tests/{test_datasets_qc.py,test_datasets_replacement.py,test_datasets_docs.py}`, `experiments/tests/test_tcga_nsclc_qc_cli.py`.
  - Modify: `docs/dataset-tcga-nsclc.md` (created in 06-01 task 9; completed here), `experiments/datasets/tcga_nsclc/build_selection.py` (`--qc-failures`), `README.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md` §On-disk artifacts, `docs/DECISIONS.md`, `docs/TODO.md`, `experiments/README.md`, `data/raw/README.txt`, `AGENTS.md`, `.planning/REQUIREMENTS.md` (traceability).
- **Tasks:**
  1. `qc_slide` + tissue estimate + `slides_qc.csv` (D-41..D-43; `QcConfig.from_selection`, `PATCH_DEFINITION`). *Verify:* fake-slide unit tests plus one real TIFF from `make_textured_tiff`.
  2. Contact sheet + manual-review template (D-44; `slide_id` order). *Verify:* the page count, blinded captions, order-independence and no-overwrite tests.
  3. Confounder tables (D-45). *Verify:* the counts and warning test.
  4. Failure intake + `add-failure` (incl. `--patient-key`) + `apply_qc_replacements` + `draw --qc-failures` (D-46, D-47). *Verify:* the replacement tests and a determinism rerun.
  5. `qc_slides.py run|add-failure|finalize` (D-48). *Verify:* the E2E experiments test: synthetic slide fails QC → draw with failures → fake-server fetch of the replacement (06-02 engine) → QC pass → finalize complete → verify 0.
  6. Docs + ADR (D-51, D-52): runbook completed, README section, the tracked `docs/TODO.md` items, and the ADR recording the D-19 rule and rationale and the D-11 reconciliation. *Verify:* `test_datasets_docs`.
  7. **Real (user + executor):**
     - the user runs `download.py fetch --concurrency 3` (≈127 GB);
     - `qc_slides.py run --contact-sheet`;
     - **checkpoint (`checkpoint:human-action`):** the user fills `manual_review.csv`;
     - repeat the D-48 loop until `finalize` reports complete;
     - `verify`;
     - loader acceptance with `require_files=True`;
     - commit the final `SHA256SUMS.v1` + YAML and update the traceability with the levels actually reached (exit checklist wording, including BLOCKED/Partial).
- **Tests to add:**
  - `test_datasets_qc.py`: `test_qc_pass_from_properties`, `test_qc_no_mpp`, `test_qc_mpp_out_of_range`, `test_qc_mag_mismatch`, `test_qc_unopenable_corrupt_file`, `test_qc_low_tissue`, `test_qc_grid_cap_flag`, `test_qc_real_tiff_open_path` (assert only the fields present; whether a synthetic Aperio description yields `openslide.mpp-x` is UNVERIFIED), `test_qc_config_from_selection_has_no_own_defaults`, `test_header_and_qc_share_mag_ranges` (a custom-range `SelectionConfig` changes header and QC classification identically), `test_contact_sheet_pages_and_blinded_captions`, `test_contact_sheet_order_independent_of_patient_and_class` (permuting patient_ids/classes leaves the tile order unchanged), `test_manual_review_template_not_overwritten`, `test_confounder_tables_and_class_exclusive_warning`, `test_slides_qc_csv_columns_canonical_no_timestamps`.
  - `test_datasets_replacement.py`: `test_next_reserve_same_unit_and_class`, `test_replacement_inherits_split_and_fold`, `test_failed_reserve_skips_to_next`, `test_reserve_exhausted_X_BALANCE_DROP_keeps_balance`, `test_replacements_deterministic`, `test_download_and_external_failures_merged`, `test_prepare_code_mapping_and_not_replaceable_refused` (incl. `slide_missing`, `manifest_error`), `test_add_failure_by_patient_key_resolves_unique_row`.
  - `test_datasets_docs.py`: `test_acknowledgement_and_citation_in_readme_and_dataset_doc` (exact constant strings), `test_yaml_ack_equals_constant`, `test_docs_have_no_barcodes_uuids_filenames` (README, runbook, `experiments/README.md`, `data/raw/README.txt` and the new ADR section, scanned with `privacy.TCGA_BARCODE` / `GDC_UUID` / `\.svs\b`; D-57).
  - `test_tcga_nsclc_qc_cli.py`: `test_qc_replacement_loop_end_to_end`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx playwright test`
  - Real (no CWD-relative paths, R-25): `cd "$REPO" && "$PY" experiments/datasets/tcga_nsclc/qc_slides.py finalize && "$PY" experiments/datasets/tcga_nsclc/build_selection.py verify && "$PY" -c "from wsi_ai.runtime.paths import repo_root, raw_data_dir; from wsi_ai.tasks.task_config import load_task_config; from wsi_ai.tasks.labels import load_labeled_dataset; t=load_task_config(repo_root()/'experiments/configs/tcga_nsclc_luad_lusc.yaml'); print(load_labeled_dataset(t.dataset_manifest,t,data_dir=raw_data_dir(),require_files=True).summary())"`
- **Done when:** `qc_final_v1.json` is `complete`; `replacements_v1.csv` explains every replacement; the confounder tables exist; docs + ADR are merged; all suites are green.
- **Wave:** 3 (the whole plan). **depends_on:**
  - 06-01;
  - 06-02 (download engine + CLI for the E2E replacement loop; the real draw and pilot);
  - 04-02 (HYG-02 `mpp_tolerance` + candidate-cap error, used by the QC tissue estimate);
  - 05-01 (`patient_key` for `add-failure --patient-key`) and 05-04 (`wsi_ai/runtime/paths.py`, R-42).

  It is `autonomous: false`. Task 7 also needs the user's full download, which can overlap Phase 11 (ROADMAP parallel track).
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

**Honesty wording for this phase:** builder/downloader IMPLEMENTED + SYNTHETIC-TESTED; cohort REAL-VERIFIED (present, MD5-verified, QC'd); "no classification performance exists yet"; DATA-06 "Partial: Phase 6 parts I,S, rendering pending Phases 10/15".
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, decisions, requirements
- `.planning/ROADMAP.md` §Phase 6 — goal, success criteria 1–4, plans 06-01..03, user actions.
- `.planning/REQUIREMENTS.md` §Cohort data (DATA-01..06), honesty levels; §v2 (DMU, V2-02/03/07).
- `.planning/research/SUMMARY.md` — R-03, R-04, R-09, R-10, R-17, R-23, R-24; Q-A, Q-B, Q-G; and the table "Cross-phase interface decisions" (added 2026-09-29), which wins over older text: R-25 (path resolution), R-27 (`patient_key`), R-28 (`wsi_ai/privacy.py`, owned here), R-37 (per-plan waves), R-39 (single-source acknowledgement), R-40 (test isolation). The table "Contract reconciliation (2026-09-29)" wins over both: **R-43** (committed artifacts carry no internal IDs; owned here, D-56), R-41 (shared exit-code table, D-54), R-42 (one path module, absolute `WSI_*` values, D-02/D-55). Findings: `.planning/reviews/2026-09-29-cross-phase/findings.json` XR-09 (and `06-REVIEWS.md`).
- `.planning/PROJECT.md` §Constraints (data governance, honesty, weights/models).

### Dataset research (primary spec)
- `.planning/research/DATASET.md` — all of it: §1 queries/counts, §2 label/exclusions, §3 barcodes/sites, §4 headers/MPP blocker/patches/disk, §5 GDC behaviour/downloader/layout, §6 acknowledgement wording, §7 draw/CI tables, §8 label CSV/YAML, §9 Normal exclusion, §10–12.
- `.planning/research/EVALUATION.md` §3.1–§3.3 — cohort facts, split protocol, test-once mechanism (institution count differs; D-14).
- `.planning/research/CODEBASE-INTEGRATION.md` §1 (invariants), §2.1 (tasks/labels/k-fold), §2.9 (experiments), §5 (compatibility).
- `.planning/research/PAPER.md` §2, §8; `docs/s44163-026-01492-w.pdf` pp. 6–9, Table 1 (untracked local file).
- `.planning/research/REPORT-UI.md` §3.2 (`class_display_names`); `.planning/research/GENERATION-SAFETY.md` §5.1 (task_id example), §5.2 (barcodes never sent to the LLM).

### Neighbouring phase contracts
- `.planning/phases/04-feasibility-spikes-repo-hygiene/04-CONTEXT.md` D-04 (benchmark JSON policy), D-15 (`data_dir` removed from `/api/health`), D-34..D-36 (spike slides in the final layout with a Phase 6-schema sidecar; `gdc_download.json`).
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` (revised 2026-09-29; decision numbers as of that revision): D-02 (consumed interfaces: `fold` only, `add-failure`, `wsi_ai.privacy`, `public_dataset_summary`), D-07 (failure codes → `add-failure --prepare-code`), D-08 (pilot uses `mag_class`/`compression`), D-10 (patch definition = `PATCH_DEFINITION`), D-13 (frozen split; repeat 0 from the `fold` column), D-23 (acquisition metadata from `slides_qc.csv`), D-30 (model card `training_data` from D-32), D-35 (privacy scan of the slide API; a hit is a D-49 defect). The committed pre-revision draft still showed `cv_fold_columns: [fold, fold_r1, fold_r2]` and a `manual_review.csv` append; both are superseded (D-58).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` (reconciled 2026-09-29): D-42 / 08-03 task 5 (40× slide chosen from `slides_qc.csv`); D-41 (committed benchmark JSON with role labels and `artifact_ref` inputs, id sidecars under `experiments/runs/`), D-39 (`cohort_features_v1.json`, registry profile).
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` D-01 (`paths.py` names: `raw_data_dir()`, `data_root()`, `PathConfigError`, `is_absolute_path_string`), D-04 (test isolation) and the 07 D-05 exit-code table it adopts (R-41).
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` (revised): D-57 `GET /api/about/data` renders the R-39 constants imported from `wsi_ai.datasets.tcga_nsclc`.
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` (`tasks.tcga_nsclc_luad_lusc` placeholder; R-PII-01 and the grounded-input leak scans reuse the anchored `wsi_ai.privacy` patterns, and `privacy.py` is part of its ruleset hash); `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` (revised: appendix + footer data line copied verbatim from the constants at build time; RPT-03 checks them).

### Code contracts (read before changing)
- `src/ai/wsi_ai/tasks/labels.py`, `src/ai/wsi_ai/tasks/task_config.py`, `src/ai/wsi_ai/tasks/splits.py` (as changed by Phase 5).
- `src/ai/wsi_ai/slide_identity.py`, `src/backend/app/services/slide_registry.py`, `src/backend/app/services/slide_manager.py`, `src/backend/app/api/routes/{slides,tiles,tissue,patches,analysis}.py` (every GET route, D-50), `src/backend/app/main.py:92-96` (`/api` prefix), `src/backend/app/schemas/{slides,tissue}.py` (`dzi_url`, `overlay_url`).
- `src/ai/wsi_ai/imaging/{tissue_detection,patch_sampling,patch_extraction}.py`.
- `experiments/prepare_features.py`, `experiments/tests/test_experiment_scripts.py`, `experiments/configs/task_template.yaml`, `experiments/README.md`, `data/raw/README.txt`.
- `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py`, `src/backend/tests/test_analysis_api.py`.

### Project docs and ADRs
- `AGENTS.md`, `docs/TODO.md`, `docs/DEV_GUIDE.md` (§Configuration, §Experiments), `docs/ARCHITECTURE.md` §On-disk artifacts.
- `docs/DECISIONS.md` ADR-1 (opaque slide_id), ADR-15 (resolution-aware extraction), ADR-23 (explicit task/label contracts).

### Created by earlier phases (must exist before execution)
- Phase 4 (04-CONTEXT.md present on 2026-09-29): the `.gitignore` `data/*` rule (HYG-01, 04-01); no absolute path in any JSON response, incl. `/api/health` (HYG-03, 04-01); `PatchExtractionConfig.mpp_tolerance` + the candidate-cap exception (HYG-02, 04-02); `experiments/benchmarks/gdc_download.json` GDC/J2K spike and the two spike slides (SPK-04, 04-04).
- Phase 5 (05-CONTEXT.md now exists, 2026-09-29; adapt any remaining name to 05-PLAN): `make_cv_split`/`CVConfig`, `site_preserved_kfold`, first-class `site_id`/`fold`, `TaskConfig.to_dict()` with `extra`, `wsi_ai.tasks.labels.patient_key` (CV-01..03, R-27); `wsi_ai/runtime/paths.py` from 05-04 with `repo_root()` and `raw_data_dir()` (R-25/R-42; not `data_dir()`, which R-42 defines as `data_root()`).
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
- Torch-free promise: `src/ai/wsi_ai/__init__.py:14-16`. The API guard is a subprocess test (`src/backend/tests/test_analysis_api.py:178-196`, assert at `:191`). `wsi_ai.privacy` is imported by `slide_identity` (D-49), so it must stay stdlib-only for that guard to hold.
- Error sanitising: OpenSlide errors become path-free messages (`slide_manager.py:134-140`); `classify_error` (`analysis_worker.py:136`); job `public_dict` omits the spec (`workers/job_store.py:91-109`).

### Integration Points (verified by reading)
- **DATA-06 leak today:** `slide_registry.py:125` sets `display_name=path.stem`. It is served by `SlideSummary` (`schemas/slides.py:34`) and `SlideMetadata` (`:41`; set at `slide_manager.py:205`), and rendered by `StatusBar.tsx:14`, `SlideBrowser.tsx:54` and `MetadataPanel.tsx:20`. Sorting by `display_name` (`slide_registry.py:91`) changes order for redacted names (harmless). `SlideMetadata` exposes only whitelisted OpenSlide properties (`slide_manager.py:202-215`), so no raw `aperio.*`/ImageDescription is served.
- **Registry discovery:** walks all of `data_dir` with `followlinks=False` (`slide_registry.py:77-89`); accepts only `.svs/.tif/.tiff` by `Path(name).suffix` (`:32,79-81`), so `.part/.quarantined/.json/.csv/.png/.jsonl` are safe; rejects paths escaping `data_dir` (`_is_within_data_dir`, `:118,133`). Its cache is keyed on the **top-level** dir mtime (`:69-70`), so a running backend misses new nested slides, and keeps pruned ones, until restart (documented; fix deferred and tracked in `docs/TODO.md`).
- `/api/health` returns the absolute `data_dir` today (`api/routes/slides.py:25`, `schemas/slides.py:28`, TS type `api.ts:32`; no component uses it). Under the amended DATA-06 ("no … path through any API") that is a leak. 04-CONTEXT D-15 (HYG-03, 04-01) deletes the field, and the D-50 all-routes scan relies on it. `/api/models` exposes only `ModelInfo` fields (`schemas/analysis.py:60-72`), with no paths.
- API bodies legitimately contain app-relative route URLs: `dzi_url = "/api/slides/{id}/slide.dzi"` (`slide_manager.py:216`) and `overlay_url` (`schemas/tissue.py:48`). `PATH_LIKE` exempts `/api/…` for this reason (D-56).
- Dependencies: `src/ai/pyproject.toml:11-19` has no httpx; it is only in backend `[dev]` (`src/backend/pyproject.toml:30`) → D-03. tifffile is in wsi-ai `dev` (`src/ai/pyproject.toml:30`).
- Ignore rules: `.gitignore:225-231` covers only `data/raw/*` (+ `!README.txt`), `processed/`, `cache/`, `models/`, `jobs/`. Every Phase 6 data path is under `data/raw/tcga_nsclc/`, so it is ignored today; `data/staging/` is unused (D-04).
- Backend default `data_dir = ../../data/raw` (`core/config.py:31`), so `slide_ref` must stay relative to `data/raw`. The CLIs resolve the same directory through `wsi_ai.runtime.paths.raw_data_dir()` (R-25/R-42), never from the CWD.
- `TaskConfig.from_dict` requires `task_id`, `task_name` and `label_mapping` (`task_config.py:96-98`), so the generated YAML carries `task_name` (D-31).
- **Phase 7 consumer:** `prepare_features.py:109` calls `load_labeled_dataset(..., require_files=True)` on `task.dataset_manifest` (`:106-108`). The D-31 YAML plugs in unchanged, with `--target-mpp 0.5 --output-size 256` + the Phase 4 tolerance.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| GDC is past DR46 at freeze time (it serves only the current release) | Counts and labels differ from the research | `--expect-release`/`--accept-release`; the release is recorded everywhere, never hard-coded; ADR notes the drift | `freeze` exit 2 `E_RELEASE_MISMATCH`; `expected_vs_actual` |
| Annotation category spellings differ from DATASET's names | Wrong exclusions | Fail-closed `E_UNKNOWN_ANNOTATION_CATEGORY`; reconcile after freeze; 47-patient check | Builder error; count check |
| Institution merge/split errors | Site leakage across partitions | Alias + KEEP_DISTINCT tables; printed table; slug-collision error; 39/29/28 check | `frame` output; `summary_v1.json` |
| Magnification/scanner/compression correlated with class (20× seen only in LUSC) | Batch shortcut inflates Phase 7 metrics | Whole-frame probe; `balance`/`40x_only`; confounder tables; strata columns | `header_summary_v1.json`, `confounders_v1.md` warnings |
| Non-determinism (dict order, floats, YAML, timestamps, Python-version RNG) | Success criterion 1 fails | Canonical writers; hash-rank ordering (D-21); `verify`; two-run and PYTHONHASHSEED tests | `verify` exit 3 `E_NOT_REPRODUCIBLE` |
| TCGA names in the app (`slide_registry.py:125`); Phase 4 spike slides sit in the final layout from 04-04 until 06-01 task 1 | DATA-06 violation; class hint via TSS code | D-49 is 06-01 task 1; D-58 handoff to 04-04 (no backend/UI against `data/raw` with spike slides before then, or a non-discoverable `.spike` suffix); Phase 7 D-35 re-checks with `wsi_ai.privacy` | `test_tcga_redaction.py` (all GET routes) |
| Remote GDC metadata used as path components (`gdc_file_id`, `file_name`) | Path traversal or writes outside `slides/` or the quarantine | D-13a: strict UUID and file-name regexes → `X_UNSAFE_NAME`; `slide_ref_for` + `ensure_within` before every open, write, move or rename; symlinks refused | `test_unsafe_file_name_or_id_X_UNSAFE_NAME`, `test_download_refuses_target_outside_slides_root_E_UNSAFE_PATH`, prune tests |
| Privacy scan false positives (acknowledgement URL, DOI, `/api/…` routes, `LUAD/LUSC`) or false negatives | An unpassable test, or a leak slips through | Anchored `PATH_LIKE` (no bare "no `/`" rule), `url_fields`, `/api/` exemption, pointer-only findings, positive and negative unit tests (D-56) | `test_privacy.py` |
| gzip/Content-Encoding on `/data` breaks Range offsets or MD5 | Corrupt resumes | `Accept-Encoding: identity`; `iter_raw`; MD5 of the final bytes | MD5 verify; resume tests |
| Metadata drift for a file (size/MD5 changed or redacted) | A different file than frozen is downloaded | Content-Range/Content-MD5 checks → `E_METADATA_DRIFT`; 404 → `X_QC_UNAVAILABLE` → replacement | Failures CSV |
| GDC throughput/latency/outages (1.4–60 s per small request) | Download takes hours to days | Range resume, idempotent reruns, 2–4 parallel, overnight runs, `status` ETA | `download.jsonl`, `download_status.json` |
| Disk exhaustion (≈127 GB + ≈15 GB features later) | Failed writes | Disk guard (10% margin); atomic publish; `.part` never discovered | Exit 2 `E_DISK_SPACE`; `disk_guard` event |
| Committed and git-ignored artifacts follow contradictory ID rules (XR-09: a Phase 8 benchmark with `slide_id` vs a committed-JSON scan that forbids it) | Either publication fails, or a writer silently disables the check | One R-43 policy with two named profiles (D-56); `artifact_ref` instead of paths; a shape fixture shared with the Phase 7 and 8 writer tests | `test_committed_json_allowed_shapes_pass`, `test_committed_json_rejects_ids_and_identifiers`, `test_registry_profile_allows_internal_ids_but_not_identifiers` |
| Phase 6 exit numbers collide with the shared table (a caller reads 5 as `gpu_busy`) | Wrong retry or escalation in wrapper scripts | D-54 remapped to the 07 D-05 table (R-41); `.code` printed on stderr | `test_cli_exit_codes_follow_shared_table` |
| ntfs3 fsync/rename semantics (UNVERIFIED) | Partial publish after a crash | Sidecar written after `os.replace`; skip needs size + sidecar; `--reverify` | Pilot; adopt/skip tests |
| J2K (MIRAX) slides fail or decode slowly | Class/site-correlated QC losses | SPK-04 checked first; within-unit replacement; per-class failure counts | `slides_qc.csv` failures by class |
| Reserve exhausted in small strata | Cohort < 75+75 | `X_BALANCE_DROP` keeps balance; summary warning | `summary_v1.json` |
| Tissue threshold flags small biopsies; pen marks counted as tissue | Exclusion bias / noisy bags | Label-blind thresholds; blinded contact sheet; pen filter deferred | Contact sheet; `X_QC_TISSUE` by class |
| Phase 4/5 API names differ from those assumed (`mpp_tolerance`, cap error, `site_preserved_kfold`, `LabeledSample.site_id`, `patient_key`, `wsi_ai.runtime.paths`) | Loader, QC or CLI integration breaks | Loader-acceptance tests adapt to 04/05-PLAN names; nothing re-implemented here (no local `patient_key` hash, no local path helper) | `test_site_preserved_kfold_accepts_fold_column`, `test_cli_paths_from_env_or_flag_never_cwd` |
| Quarantined or partial slides discovered by the registry, or committed to git | Pruned slides reappear in the app; slide leak into git | Quarantine stays under `data/raw/tcga_nsclc/` (ignored today) with the `.quarantined` suffix; `.part` likewise; `data/staging/` unused; restart after `prune` | `test_part_and_quarantined_files_never_discovered`, `test_cohort_paths_gitignore_rules` |
| Annotation reconciliation silently changes eligibility | Biased or wrong cohort | Fail-closed unknown categories; consent/identity/pathology/QC exclude by rule; rationale table in the runbook and ADR; user sign-off before the real draw (D-11) | 06-01 task 9 checkpoint; `test_annotation_rule_excludes_consent_identity_pathology_qc` |
| A user-owned step (full download, manual review) is not finished at phase end | Levels rounded up | DATA-04/05 recorded with R = BLOCKED (reason stated), never Complete (exit checklist) | `qc_final_v1.json.status`, `download_status.json` |
| `file_size_bytes` in the slide API is a quasi-identifier matchable to GDC metadata | Barcode re-linkable by a determined user (not a person identifier) | Accepted and documented; TCGA barcodes are de-identified | Runbook note |
| Synthetic fixtures mistaken for the cohort, or written into the real cohort dir | Honesty breach; polluted `data/raw/tcga_nsclc/` | D-08 guard (canonical YAML, sums **and** canonical data dir refused); `synthetic: true` in the summary and YAML | `test_synthetic_metadata_cannot_write_canonical_task_config`, `test_synthetic_metadata_refuses_canonical_data_dir` |
| CWD-dependent paths in CLIs or tests (R-25) | Outputs land in the wrong tree; tests touch real data | `wsi_ai.runtime.paths`; no `--root`; canonical-layout guard; tests pass tmp dirs explicitly | `test_cli_paths_from_env_or_flag_never_cwd` |
</risks>

<user_actions>
## User Actions & Approvals

1. **Q-A, cohort size.** Default **150** (`--cohort-size 150`: 75+75, cap 3, ≈127 GB); alternative 100 (≈89 GB). Blocks the real `draw` (06-02 task 6).
2. **Q-B, magnification policy.** Decided after the probe at the 06-02 task 6 checkpoint. Default `--mag-policy auto` = `balance` if feasible (no `E_FRAME_TOO_SMALL`/`E_TEST_UNREACHABLE`/invariant error), else `40x_only` (R-09, D-19; no pair-count threshold). The executor shows both simulated outcomes, and the user may override after reading `qc/header_summary_v1.json`. Blocks the real `draw`.
3. **Annotation and alias reconciliation sign-off** (06-01 task 9 checkpoint): review each newly classified GDC annotation category (exclude/keep, with rationale) and each institution merge before the real draw. Consent withdrawal and pathology/identity/QC problems exclude by rule. Blocks the real `draw`.
4. **Q-G, commit manifests.** Default **no**: commit only the builder, `SHA256SUMS.v1` and the generated YAML. Blocks nothing.
5. **GDC release drift.** If GDC has moved past DR46, the default is to accept the current release (`--accept-release`) and record it in the ADR. Blocks `freeze`.
6. **Approve network-light steps** (or run them yourself): `build_selection.py freeze` (≈3 MB) and `probe_headers.py run` (≈794 files × ≤ 4 Range reads, < 64 KiB each; ≈0.3–3.5 h). Blocks 06-01 task 9 and 06-02 task 6.
7. **Pilot download** `download.py fetch --limit 2` (≈1.5 GB): run or approve. Blocks the DATA-04 pilot evidence.
8. **Full download** `download.py fetch --concurrency 3` (≈127 GB; hours; resumable; overnight while Phase 11 proceeds). Blocks DATA-04/05 at R, the phase exit and all of Phase 7.
9. **Manual QC review:** inspect `qc/contact_sheet_p*.png` (blinded) and fill `qc/manual_review.csv`. Blocks `finalize` and the phase exit.
10. **Defaults applied without asking** (flags change them): exclude the metastasis-mimic morphologies (3 patients; `--keep-metastasis-mimic`); quarantine QC-failed files via `download.py prune --apply` into `data/raw/tcga_nsclc/quarantine/` (`.quarantined` suffix), never deleting them.
11. **Optional:** add `WSI_GDC_API_URL=https://api.gdc.cancer.gov` to `.env.example` (agents are denied that file; the CLI flag suffices).
12. **No installs and no weights** in this phase. **Restart the backend** after downloads and after `prune` so the registry lists the current slides. For the canonical YAML and sums, leave `WSI_DATA_DIR` unset (default `<repo>/data/raw`) or set it to that absolute path; a relative value is refused (D-02, R-42).
13. **Phase 4 spike slides (from 04-04):** until 06-01 task 1 has merged, do not run the backend or UI against `data/raw` while they are present (D-58).
</user_actions>

<exit_checklist>
## Exit Checklist

| Req | Evidence at target level |
|---|---|
| **DATA-01** (I,S) | `test_datasets_gdc.py` and the label/exclusion/annotation/unsafe-name tests in `test_datasets_selection.py` pass. Real: `data/raw/tcga_nsclc/metadata/freeze_v1.json` records the release and every sha256; `expected_vs_actual` is explained in `docs/dataset-tcga-nsclc.md` (no barcodes); the annotation/alias reconciliation is signed off by the user (D-11) |
| **DATA-02** (I,S,R) | The draw/invariant/determinism tests and `test_datasets_label_csv_loaders.py` (existing loaders, `predefined`, Phase 5 `site_preserved_kfold`) pass. Real: `build_selection.py verify` exits 0 after the final replacements. It rebuilds from the frozen metadata, byte-compares every output including `frame_v1.csv` and `exclusions_v1.csv`, and checks every file against the committed `SHA256SUMS.v1`. `SHA256SUMS.v1` is committed; the summary shows LUAD == LUSC per partition, fold and site, a 15+15 whole-institution test set, and 75+75 or documented `X_BALANCE_DROP` rows |
| **DATA-03** (I,R) | `test_datasets_tiff_header.py` passes. Real: `qc/headers_v1.jsonl` covers 100% of `frame_v1.csv`; `qc/header_summary_v1.json` has the mag × class and scanner × class tables; `summary_v1.json.magnification_policy` holds requested/applied/balance_feasible/fallback_reason/rule; the ADR records the policy, the `auto` rule and its rationale |
| **DATA-04** (I,S,R) | `test_datasets_download.py` and `test_tcga_nsclc_download_cli.py` pass. Real: pilot MB/s in the runbook; `download.py status` shows `verified == selected`, `failed == 0`; every `.verified.json` md5 equals the manifest md5 |
| **DATA-05** (I,R) | `test_datasets_qc.py`, `test_datasets_replacement.py` and `test_tcga_nsclc_qc_cli.py` pass. Real: `qc/slides_qc.csv` covers 100% of selected slides with `qc_status=pass`; `manifest/replacements_v1.csv` logs every failure; `qc/manual_review.csv` has no blank decision; `qc/confounders_v1.md` exists; `qc/qc_final_v1.json` is `complete` |
| **DATA-06** (I,S; amended wording, R-28/R-39) | Phase 6 parts: `test_privacy.py`, `test_tcga_redaction.py` (privacy scan over every GET route), `test_slide_display_name.py`, `test_datasets_docs.py`, `test_public_dataset_summary_passes_privacy_scan` and the D-57 committed-artifact scans pass. README and runbook carry the exact `TCGA_ACKNOWLEDGEMENT` + `GDC_CITATION`; the YAML `acknowledgement` equals the constant. The remaining parts are owned elsewhere: the "About data" render (Phase 10) and the PDF render with the RPT-03 `pdftotext` check (Phase 15), both from the constants (R-39, D-58). **At Phase 6 exit DATA-06 is recorded as Partial, never Complete** |
| **R-43 artifact policy (XR-09; reconciled 2026-09-29)** | `privacy.py` exports `scan_committed_json`, `assert_committed_json_clean`, `artifact_ref`, `ARTIFACT_NAME` and `PATIENT_KEY`; `src/ai/tests/fixtures/committed_artifact_shapes.py` exists. **Acceptance (the exact Phase 7/8 payloads through the shared scanner):** `test_committed_json_allowed_shapes_pass` (Phase 7 pilot, both Phase 8 benchmarks and the Phase 4 spike pass `scan_committed_json` and `scan_public_payload(…, forbid_internal_ids=True)`), `test_committed_json_rejects_ids_and_identifiers` (`slide_`/`ext_`/`feat_`/`inf_`/`job_` ids, `patient_key`, barcodes, GDC UUIDs, `.svs` file names, `data/…` and `experiments/runs/…` paths and malformed refs each fail with the expected kind and pointer), `test_registry_profile_allows_internal_ids_but_not_identifiers`, `test_artifact_ref_validates_name_and_sha` and `test_plain_forbid_scan_unchanged_for_model_cards` pass; `test_cohort_paths_gitignore_rules` shows `data/splits/**` and `experiments/runs/**` ignored and `experiments/benchmarks/*.json` tracked. The D-58 Phase 7 handoff (pilot rows by role label) is recorded |
| **R-41 exit codes / R-42 paths (reconciled 2026-09-29)** | `test_cli_exit_codes_follow_shared_table` passes (no Phase 6 CLI returns 4–8; `.code` on stderr); `test_draw_then_verify_exit0_and_tamper_exit3` passes; `test_cli_paths_from_env_or_flag_never_cwd` shows `raw_data_dir()` defaults and a relative `WSI_DATA_DIR` refused with exit 2 |

- **Traceability wording** (REQUIREMENTS: "Complete only at its target level … never rounded up"):
  - DATA-06 → "Partial: Phase 6 parts (constants, README/docs, redaction, `wsi_ai.privacy` API scan) I,S; About-data render → Phase 10; PDF render + RPT-03 → Phase 15". It becomes Complete when Phase 15's RPT-03 passes.
  - If the full download is not finished when the phase is closed, DATA-04 is recorded as "I,S; R = BLOCKED (<reason, e.g. n of N slides verified>)".
  - If QC or the manual review is not finished, DATA-05 is recorded as "I (tests S); R = BLOCKED (<reason, e.g. `qc_final_v1.json` incomplete: k unreviewed>)". DATA-02's R likewise waits for the post-replacement `verify`.
  - None of these is ever rounded up to Complete. Phase 7 stays blocked on them (07-CONTEXT D-02 preflight).
- **Suites:** all green at the Phase 5 exit baseline (Phase 4 start: wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1). Expected additions ≈ +136 wsi_ai, +5 backend, +10 experiments (the privacy, R-43 artifact-policy, exit-code, safety and guard tests are new; parametrised cases count separately); exact counts are recorded in `AGENTS.md` and `docs/TODO.md`. The torch-free API test and `test_datasets_modules_import_no_heavy_deps` pass.
- **Docs updated:** `README.md`, `docs/dataset-tcga-nsclc.md` (new; incl. the D-11 reconciliation table), `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md` §On-disk artifacts (`data/raw/tcga_nsclc/…` incl. `quarantine/`; no `data/staging/`), `docs/TODO.md` (tracked items: registry live refresh, `file_size_bytes` quasi-identifier), `experiments/README.md` (real-data steps point to the TCGA flow), `data/raw/README.txt`, `AGENTS.md` (conventions "TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`"; cohort CLIs; counts), `.planning/REQUIREMENTS.md` traceability with the levels actually reached (wording above).
- **ADR:** `docs/DECISIONS.md` ADR-NN, the next free number at landing; do not reuse ADR-25, which ROADMAP 14-03 reserves. Title: "TCGA-NSCLC cohort: GDC-metadata labels, institution sites, within-site balanced hash-rank draw, site-disjoint test + site-preserved fold column, magnification policy, own resumable downloader". Include any release drift, the D-19 `auto` rule with its rationale and the policy actually applied, the D-11 annotation reconciliation (category → exclude/keep, with rationale), and the D-13a path-safety rule.
</exit_checklist>

<deferred>
## Deferred Ideas

| Item | Owner |
|---|---|
| Cohort Phase 2 manifests + resnet caches, 10-slide pilot, CV repeats 1–2 and `cv_split_v1.json`, `cohort_batch`, site/scanner probes, calibration | Phase 7 (BAS-01..04) |
| ConvNeXtV2/Swin cohort caches | Phase 8 (ENC-05) |
| One-time test evaluation and stratified test metrics | Phase 16 (EVV) |
| Rendering `public_dataset_summary` / `class_display_names` in the model card and "About data" (texts from the R-39 constants, not copied); VI class-name review | Phase 7 (model card), Phase 10 (XAI-04, "About data", R-39), Phase 15 (UI-05) |
| Rendering `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` from the constants in the PDF provenance appendix **and** a footer data line, checked by RPT-03 `pdftotext`. This completes DATA-06 | Phase 15 (RPT-01..03, R-39) |
| Adopting D-58 (fold contract, `add-failure` path, privacy scanner, patch-definition equality, spike-slide window) in their own CONTEXT/PLAN files | Phases 4, 7, 10, 13, 15 planners |
| `task_id` note: GENERATION-SAFETY §5.1's `tcga_nsclc_luad_lusc_v1` must read `tcga_nsclc_luad_lusc` | Phase 13 |
| Registry live refresh for nested dirs (`slide_registry.py:69-70`); `file_size_bytes` quasi-identifier. Both are tracked in `docs/TODO.md` by 06-03 task 6. (The `/api/health` absolute `data_dir` is no longer deferred: 04-CONTEXT D-15 / HYG-03 removes it.) | Phase 18 hardening / v2 DMU-02 |
| Pointing Phase 4's `experiments/spikes` benchmark `sanitize()` at `wsi_ai.privacy` (it predates the module) | Optional, Phase 18 hardening |
| ≈300-patient cohort; CPTAC external test; FFPE Normal class; patient-level prediction; upload/dataset UI | v2 (V2-03, V2-02, V2-07, V2-10, DMU-01..03) |
| Pen-ink hue filter; stain-normalisation experiments; automated `gdc-client` fallback | Backlog (not planned) |
</deferred>

---

*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Context gathered: 2026-09-28 · revised 2026-09-29 (adversarial review 06-REVIEW-ISSUES.json + SUMMARY R-25..R-40) · reconciled 2026-09-29 (cross-phase review XR-09; SUMMARY R-41..R-43)*
