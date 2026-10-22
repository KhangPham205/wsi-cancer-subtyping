---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 11
subsystem: data-acquisition
tags: [cohort-io, canonical-artifacts, task-yaml, sha256sums, verify, guards, loaders]

requires:
  - phase: 06-07
    provides: "cohort_io foundation (ensure_within, atomic_write_bytes, canonical_json_bytes, csv_bytes, jsonl_bytes, fmt_float, sha256_hex/sha256_file), SelectionConfig, constants and texts, public_dataset_summary"
  - phase: 06-08
    provides: "selection.FrozenMetadata, Frame, FRAME_COLUMNS, EXCLUSION_COLUMNS, build_frame"
  - phase: 06-10
    provides: "selection.draw_selection, SelectionResult, SELECTION_COLUMNS, RESERVE_COLUMNS, the magnification_policy record"
  - phase: 06-04
    provides: "gdc_fixtures.PRESET_DR46_LIKE / PRESET_SMALL / make_cohort (synthetic cohorts)"
provides:
  - "cohort_io: write_frozen_metadata / load_frozen_metadata (D-06/D-07, E_METADATA_TAMPERED), headers_v1_bytes / read_headers_v1"
  - "cohort_io: RenderContext, RenderedOutputs, render_outputs (every D-27..D-33 artifact in memory), frame_csv_bytes / exclusions_csv_bytes / selection_csv_bytes / reserve_csv_bytes / label_csv_bytes, task_yaml_bytes, compute_cohort_id"
  - "cohort_io: check_write_targets (E_SYNTHETIC_GUARD / E_NONCANONICAL_LAYOUT), write_outputs, verify_outputs, CANONICAL_CONFIG_REL, CANONICAL_SUMS_REL and the layout name constants"
  - "src/ai/tests/test_datasets_label_csv_loaders.py: build_synthetic_cohort / rerender helpers and the loader-acceptance suite"
affects: [06-12, 06-13, 06-14, 06-15, 06-16, 06-17, 06-18, 06-19, phase-07-frozen-split, phase-10-about-data]

actuals:
  tokens: 22200
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "One in-memory renderer, two consumers: draw writes render_outputs, verify re-renders it and byte-compares; inputs are rebuilt from tamper-checked frozen metadata, never read back from the CSVs"
    - "The relative-path rule is one function (_relpath of logical locations): dataset_manifest, selection_v1.sha256 and SHA256SUMS.v1 lines all use it"
    - "Guards live in the library: write_outputs calls check_write_targets first, so no CLI can forget the synthetic / canonical-layout check"
    - "PyYAML is imported lazily inside task_yaml_bytes, so wsi_ai.datasets.cohort_io stays in the stdlib-only import test"

key-files:
  created:
    - src/ai/tests/test_datasets_label_csv_loaders.py
  modified:
    - src/ai/wsi_ai/datasets/cohort_io.py
    - src/ai/tests/test_datasets_selection.py

key-decisions:
  - "render_outputs returns RenderedOutputs, a dict[Path, bytes] subclass that remembers its RenderContext; write_outputs(outputs, ctx=None) and verify_outputs(outputs, ctx=None) read it, a plain dict needs ctx= (TypeError otherwise, so the guard can never be skipped silently)"
  - "RenderContext.freeze is the tamper-checked FrozenMetadata (record in .freeze.freeze, synthetic flag in .freeze.synthetic): the synthetic marker lives in gdc_status.json, not in the freeze record"
  - "load_frozen_metadata also requires freeze_v1.json to be byte-identical to canonical_json_bytes(parsed record); summary input_sha256['metadata/freeze_v1.json'] is then the sha of that canonical re-serialisation"
  - "read_headers_v1 returns {gdc_file_id: record} (what draw_selection takes) and raises E_HEADERS_MISSING for a missing file; headers_v1_bytes drops the working-log key probed_at"
  - "summary_v1.json carries per_fold both at top level and under counts.per_fold (D-25 names counts.per_fold); the D-31 dataset block holds exactly the D-31 keys, the release date lives in label_source text and freeze_v1.json only"
  - "verify_outputs never opens a checksum entry outside the cohort root, the repository or the YAML / sums directories; it reports '<checksum file>: entry outside the cohort layout' instead"

patterns-established:
  - "Names reported to users are root-relative (cohort files), repo-relative (YAML, sums) or the bare file name, never a barcode, UUID or absolute path"
  - "Tests that need the repository root set WSI_REPO_ROOT to a tmp skeleton (make_repo_skeleton), so a guard bug cannot touch the real tree"

requirements-completed: [DATA-01, DATA-02]

coverage:
  - id: D1
    description: "Frozen GDC snapshot writer and loader: canonical files, freeze_v1.json last, tamper / interrupted-freeze detection (E_METADATA_TAMPERED), --force semantics"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_frozen_metadata_tamper_detected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_interrupted_freeze_detected"
        status: pass
    human_judgment: false
  - id: D2
    description: "render_outputs: byte-stable frame / exclusions / selection / reserve / replacements CSVs, D-28 label CSV, D-29 summary (parameters schema, expected_vs_actual), D-31 ASCII YAML, checksum files and the relative-path rule"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_outputs_byte_identical_two_runs"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_summary_has_d29_sections"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_dataset_manifest_and_sums_paths_follow_relative_path_rule"
        status: pass
    human_judgment: false
  - id: D3
    description: "The rendered label CSV and YAML load through load_task_config / load_labeled_dataset and pass make_split(predefined), site_preserved_kfold and make_cv_split(SITE_CV_5X3) for all three repeats; public_dataset_summary scans clean"
    requirement: "DATA-02"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_label_csv_loaders.py#test_label_csv_loads_with_load_task_config_and_load_labeled_dataset"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_label_csv_loaders.py#test_label_csv_passes_site_cv_5x3_all_repeats"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_label_csv_loaders.py#test_public_dataset_summary_passes_privacy_scan"
        status: pass
    human_judgment: false
  - id: D4
    description: "Synthetic and canonical-layout guards (E_SYNTHETIC_GUARD, E_NONCANONICAL_LAYOUT) and byte-for-byte verify with root-relative mismatch names"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_synthetic_metadata_cannot_write_canonical_task_config"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_canonical_outputs_require_canonical_layout_E_NONCANONICAL_LAYOUT"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_verify_reports_root_relative_names_only"
        status: pass
    human_judgment: false
  - id: D5
    description: "Committed artifacts (YAML, SHA256SUMS.v1) are identifier-free and ASCII, loading identically under PYTHONUTF8=0 LC_ALL=C"
    requirement: "DATA-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_generated_yaml_and_sums_have_no_barcodes_uuids_filenames"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_task_yaml_loads_under_c_locale"
        status: pass
    human_judgment: false

duration: 26 min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 11: Canonical cohort artifacts, task YAML, checksums and guards Summary

**cohort_io now freezes GDC metadata behind a sha256 record (freeze_v1.json last), renders every cohort artifact in memory (CSVs, D-29 summary, ASCII D-31 task YAML, relative-path checksum files), refuses synthetic or non-canonical writes, and byte-verifies the lot; the rendered label CSV and YAML load through the existing Phase 5 loaders and SITE_CV_5X3 unchanged.**

## Performance

- **Duration:** 26 min
- **Started:** 2026-10-12T16:12Z (previous plan closed 16:11:48Z; start time was not captured separately)
- **Completed:** 2026-10-12T16:38Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 3 (1 created: `test_datasets_label_csv_loaders.py`; `cohort_io.py` +908 lines; `test_datasets_selection.py` +684 lines)

## Accomplishments

- Frozen-metadata store: `write_frozen_metadata(root, ...)` writes `gdc_status.json`, `gdc_{projects,files,cases,annotations}_dr{R}.json` and `gdc_manifest_dr{R}.tsv` as canonical bytes (hit lists sorted), then `freeze_v1.json` last with `{gdc_api_url, data_release, api_tag, release_date, retrieved_at, dbgap_accession, filters, fields, counts, sha256, tool: "build_selection/1"}`. `load_frozen_metadata` re-hashes every listed file and raises `E_METADATA_TAMPERED` on a missing record, missing or edited part, sha mismatch, non-canonical record or an interrupted freeze.
- `render_outputs(result, ctx)` returns every artifact keyed by absolute logical path: `frame_v1.csv`, `exclusions_v1.csv`, `selection_v1.csv`, `reserve_v1.csv`, `replacements_v1.csv` (header only), `summary_v1.json`, the D-28 label CSV, the task YAML, `manifest/selection_v1.sha256` and `SHA256SUMS.v1`. It reads only the draw result, `FrozenMetadata`, the header bytes and the optional qc-failures bytes.
- Acceptance oracle proven on the DR46-shaped synthetic cohort: `load_task_config` + `load_labeled_dataset(..., data_dir=tmp)` give 150 slides (75/75), `make_split(predefined)` gives 96/24/30, `site_preserved_kfold` gives 24 x 5, and `make_cv_split(SITE_CV_5X3)` passes all three repeats.
- Guards: `check_write_targets` (E_SYNTHETIC_GUARD for synthetic data aimed at the canonical YAML, sums or anything under `<repo>/data/raw`, symlinks included; E_NONCANONICAL_LAYOUT for real metadata with a canonical target and another data dir) runs first inside `write_outputs`; `repo_root()` honours `WSI_REPO_ROOT`.
- `verify_outputs` byte-compares every rendered output and re-hashes every checksum-file entry, returning sorted root-relative (cohort), repo-relative (YAML, sums) or bare names.

## Task Commits

1. **Task 1 (tracer): synthetic cohort end-to-end on disk** - `e780af1` (feat)
2. **Task 2: exact artifact contents** - RED `65f0871` (test), GREEN `ed48ff3` (feat)
3. **Task 3: guards, verify naming, loader-acceptance suite** - RED `541b64f` (test), GREEN `fa5e79b` (feat)

**Plan metadata:** recorded in the `docs(06-11)` commit that adds this file.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/cohort_io.py` - frozen-metadata store, canonical header bytes, renderers, YAML emitter, checksum files, guards, write and verify
- `src/ai/tests/test_datasets_label_csv_loaders.py` - `build_synthetic_cohort` / `rerender` / `make_repo_skeleton` helpers, the two tracer tests and five loader-acceptance tests (7 tests)
- `src/ai/tests/test_datasets_selection.py` - artifact section: tamper, interrupt, byte identity, no timestamps / paths, relative-path rule with `sha256sum -c`, D-57 scan, ASCII and C-locale YAML, D-31 keys, D-29 summary, guards, verify naming (+37 tests overall with the loaders file)

## Decisions Made

See `key-decisions` above. In short: the rendered dict remembers its context so the guard cannot be bypassed; `RenderContext.freeze` is `FrozenMetadata`; the freeze record must be canonical bytes; `read_headers_v1` returns a by-id mapping; `per_fold` appears at top level and under `counts`; the D-31 dataset key set is kept exact; PyYAML is imported lazily.

## Contract for 06-13, 06-15, 06-18, 06-19 (what they read)

- `summary_v1.json` top-level keys: `synthetic`, `parameters`, `counts` (`selected`, `reserve`, `eligible`, `pairs`, `target_per_class`, `test_per_class`, `sites`, `exclusions_by_stage_code`, `per_fold`), `institutions`, `per_site`, `per_partition`, `per_fold` (string keys "0".."4"), `bytes_selected`, `magnification_policy` (+ `headers_sha256`), `expected_vs_actual`, `warnings`.
- `parameters` has exactly `config` (nested `SelectionConfig.to_dict()`), `requested_policy`, `applied_policy`, `input_sha256` (keys `metadata/freeze_v1.json`, every `metadata/<name>`, `qc/headers_v1.jsonl`, `qc/qc_failures.csv` = null without failures).
- 06-13 can use `frame_csv_bytes(frame)` for the `frame` command (render_outputs uses the same function), `exclusions_csv_bytes`, `selection_csv_bytes`, `reserve_csv_bytes`, `label_csv_bytes`.
- 06-15: pass `qc_failures_bytes` in `RenderContext`; today they are hashed into `parameters.input_sha256`, `label_provenance.qc_failures_sha256` and both checksum files, and `replacements_v1.csv` stays header only (REPLACEMENT_COLUMNS), so the replacement rows, reserve statuses and `origin` / `replaces_patient_id` remain 06-15's work.
- 06-14: `headers_v1_bytes(records)` (last record per id, sorted, no `probed_at`); `read_headers_v1(path)` raises E_HEADERS_MISSING.

## Deviations from Plan

### Auto-fixed / auto-added

**1. [Rule 2 - Missing critical] Layout confinement and tamper hardening beyond the plan text (T-06-30)**
- **Found during:** Tasks 1 and 3
- **Issue:** the plan lists the guards and the sha re-hash but a doctored `SHA256SUMS.v1` line could make `verify` hash an arbitrary file, a symlinked metadata part would be followed, and an interrupted forced rewrite could leave a stale record vouching for new files.
- **Fix:** `ensure_within` on every metadata read / write and every cohort write; a forced rewrite deletes the old `freeze_v1.json` first; `load_frozen_metadata` requires the record to equal its canonical bytes; `verify_outputs` never opens entries outside the cohort root / repo / YAML and sums directories and reports malformed lines.
- **Files modified:** `src/ai/wsi_ai/datasets/cohort_io.py`
- **Verification:** `test_forced_rewrite_removes_the_old_record_first`, `test_frozen_metadata_tamper_detected[noncanonical]`, `test_verify_never_reads_outside_the_layout`
- **Committed in:** `e780af1`, `fa5e79b`

### Interpretations (no behaviour change against the plan's intent)

**2. Tracer feedback gate not run as a human checkpoint** - same interpretation as 06-10 (config is `interactive`, but the tracer `<verify>` is a fully automated pytest command, `workflow.human_verify_mode` is unset and every earlier tracer plan of this phase ran through). The tracer verify (`tests/test_datasets_label_csv_loaders.py tests/test_datasets_torch_free.py`) was green at the tracer commit and again after each later task; no expansion code was written on a failing tracer.

**3. `release_date` quoting test** - the plan names "release_date quoted" but D-31 fixes the `dataset` / `label_provenance` key sets with no `release_date` key, so adding one would break the exact-key contract. The date appears in `label_source` text (a string) and in `freeze_v1.json`; the quoting test asserts the two timestamp-like or numeric-like YAML scalars that do exist (`gdc_data_release: '46.0'`, `retrieved_at: '...Z'`).

**4. Synthetic label_source prefix** - for synthetic metadata `label_source` starts with "SYNTHETIC TEST METADATA, not the real cohort." (honesty prohibition, D-08); the real cohort's text is exactly the D-31 wording.

**5. `write_outputs` / `verify_outputs` signatures** - the plan writes `write_outputs(outputs)`; they gained an optional `ctx=` for plain dicts (see key-decisions). Calls with a `render_outputs` result are exactly as planned.

**6. `expected_vs_actual.institutions.actual.dual_class_before_exclusions` is `null`** - the frame does not recount institutions before its exclusions, so the "29 contributing both classes" expectation has no actual; it is recorded as `null` rather than invented.

**Total deviations:** 1 auto-added (Rule 2), 5 interpretations. **Impact:** none on scope; the Rule 2 additions strengthen the T-06-30 mitigation the plan already requires.

## TDD Gate Compliance

- Task 2: RED `65f0871` precedes GREEN `ed48ff3`. Six tests were red at RED (D-29 summary sections, annotation-patient count, qc-failures hashing, D-31 YAML keys, ASCII / quoted-release YAML, the retrieved_at part of the no-timestamps test); the tamper, interrupt, byte-identity, relative-path, ASCII-header and D-57 tests passed immediately because Task 1 already implements those behaviours, so they pin tracer behaviour rather than drive it.
- Task 3: RED `541b64f` precedes GREEN `fa5e79b`. Seven selection-file tests were red (all guard and verify-naming tests); the five loader-acceptance tests passed at once for the same reason.

## Issues Encountered

- `test_dataset_manifest_and_sums_paths_follow_relative_path_rule` first counted three `..` instead of four from `manifest/` to `experiments/configs/` (data, raw, tcga_nsclc, manifest); the test was wrong, not the code. Fixed before the RED commit.
- A first `test_outputs_contain_no_timestamps_or_abs_paths` regex missed the trailing `Z` of `retrieved_at`; tightened to an ISO-8601 pattern with optional zone.

## Authentication Gates

None (no network; GDC never contacted).

## Known Stubs

None. `replacements_v1.csv` is deliberately header-only until 06-15 passes failures, and `expected_vs_actual...dual_class_before_exclusions` is `null` (see deviation 6); neither blocks the plan goal.

## Threat Flags

None. No new network endpoint, auth path or trust boundary beyond the plan's threat model (T-06-30..T-06-32 mitigated and test-covered).

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_selection.py tests/test_datasets_label_csv_loaders.py tests/test_datasets_torch_free.py` - all pass.
- Full suites on this host: `src/ai` 1100 passed / 1 skipped (was 1063), `src/backend` 157 passed, `experiments` 277 passed.
- Acceptance greps: 5 `def` matches for write_frozen_metadata / load_frozen_metadata / render_outputs / verify_outputs / write_outputs; `GENERATED by build_selection.py - do not edit` appears once (`YAML_HEADER`); `E_SYNTHETIC_GUARD|E_NONCANONICAL_LAYOUT` appears 5 times; the loaders file collects 7 tests.
- `ruff check` clean on the three touched files.

## Rendered synthetic YAML (for review)

Produced from `PRESET_DR46_LIKE` with the default `SelectionConfig`, `build_synthetic_cohort` layout (data dir, YAML and sums in sibling tmp directories). The `gdc_filters` value is a test placeholder.

```yaml
# GENERATED by build_selection.py - do not edit
task_id: tcga_nsclc_luad_lusc
task_name: 'NSCLC histological subtype: LUAD vs LUSC (TCGA diagnostic FFPE H&E WSIs)'
description: Slide-level binary classification of primary lung adenocarcinoma (LUAD) vs lung squamous cell carcinoma (LUSC) on TCGA diagnostic (DX, FFPE) H&E whole-slide images, one slide per patient. Research / screening-support use only; not a diagnostic device.
label_source: 'SYNTHETIC TEST METADATA, not the real cohort. NCI Genomic Data Commons open-access metadata, Data Release 0.0 (2000-01-01). class = cases.project.project_id (TCGA-LUAD -> LUAD, TCGA-LUSC -> LUSC), cross-checked against diagnoses.primary_diagnosis and diagnoses.morphology (ICD-O-3) of the diagnosis with diagnosis_is_primary_disease = true (allowlist: wsi_ai.datasets.tcga_nsclc.MORPHOLOGY_ALLOWLIST). Never derived from filenames, folder names or image content.'
label_mapping:
  LUAD: 0
  LUSC: 1
prediction_unit: slide
grouping: patient
dataset_manifest: ../raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv
dataset:
  name: tcga_nsclc_luad_lusc_v1
  cohort_id: coh_b50af9152a3e7b56
  source: NCI GDC, projects TCGA-LUAD + TCGA-LUSC
  gdc_data_release: '0.0'
  gdc_api_tag: 0.0.0-synthetic
  dbgap_accession: phs000000
  gdc_filters:
    files:
      content: []
      op: and
  one_slide_per_patient: lowest_dx_index
  selection_seed: 1337
  per_site_per_class_cap: 3
  target_per_class: 75
  reserve_per_stratum: 2
  magnification_policy:
    requested: auto
    applied: balance
    balance_feasible: true
    fallback_reason: null
    pairs_20x: 1
    frame_mag_by_class:
      40x: {LUAD: 96, LUSC: 93}      # block style on disk
      20x: {LUAD: 1, LUSC: 4}
    rule: 'auto: apply balance unless it raises E_FRAME_TOO_SMALL, E_TEST_UNREACHABLE or an invariant error; otherwise 40x_only (D-19, no pair-count threshold)'
    headers_sha256: 61576441763268f14f16dd81679fb60536cd9747434c53b33c140c8083e89bd5
  site_column: site_id
  fold_column: fold
  test_split: site_disjoint
  n_folds: 5
  counts:
    patients: 150
    per_class: {LUAD: 75, LUSC: 75}
    institutions: {selected: 28, test: 5, dev: 23}
    test: {LUAD: 15, LUSC: 15}
    dev: {LUAD: 60, LUSC: 60}
    per_fold:                          # keys are the strings '0'..'4'
      '0': {LUAD: 12, LUSC: 12, patients: 24, sites: 4}
      '1': {LUAD: 12, LUSC: 12, patients: 24, sites: 4}
      '2': {LUAD: 12, LUSC: 12, patients: 24, sites: 5}
      '3': {LUAD: 12, LUSC: 12, patients: 24, sites: 5}
      '4': {LUAD: 12, LUSC: 12, patients: 24, sites: 5}
  selection_manifest_sha256: be4426276b1771a7760ffa93b0412281437b35b7c43f8ddddc3f49dde7072c9d
  label_csv_sha256: b50af9152a3e7b56d9bb6fa3d37b772d33afdb05679f65eae959785753445194
  selection_config_fingerprint: c1a1da7fdaf8aed3
  exclusions: [X_UNSAFE_NAME, X_META_INCOMPLETE, X_SAMPLE_TYPE, X_NOT_DX, X_MORPH, X_METASTASIS_MIMIC, X_ANNOT, X_EXTRA_SLIDE, X_QC_HEADER, X_QC_NO_MPP, X_QC_MPP_RANGE, X_MAG20, X_SITE_SINGLE_CLASS, X_QC_UNAVAILABLE, X_QC_MD5, X_QC_OPEN, X_QC_MAG_MISMATCH, X_QC_TISSUE, X_QC_GRID_CAP, X_QC_MANUAL, X_BALANCE_DROP]   # one per line on disk
  excluded_classes_note: 'Solid Tissue Normal excluded: all TCGA lung normal slides are frozen sections (see DATASET section 9).'
  synthetic: true
label_provenance:
  gdc_api: https://gdc.invalid
  retrieved_at: '2000-01-02T03:04:05Z'
  files_sha256: 8aa472e8cf54e9afb99cfb1e07f7adfa30ed6642c17c3ca53cd7a4cb55e5788f
  cases_sha256: a2bdc95248f760d53e0ae84f81647a2bc50c87716ae44319eb277bcd9d86caa3
  annotations_sha256: 37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570
  projects_sha256: e1faade5b28288eb96545fe3e8d69cd410f2eb658bb78e48b9f571347ee5f48a
  status_sha256: f942e387b8d7a50377e7036d9da320ff30569448ba69441912e9eeb2c2f9ca11
  manifest_sha256: a50b2b21b09f2ca54bfb9acfb3724d5a4f11cc179dcb0a149fa152c9dd28e87c
  headers_sha256: 61576441763268f14f16dd81679fb60536cd9747434c53b33c140c8083e89bd5
  qc_failures_sha256: null
acknowledgement: 'The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.'
attribution: 'Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release 0.0 (dbGaP phs000000).'
gdc_citation: "Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591."
class_display_names:
  LUAD:
    en: Lung adenocarcinoma (LUAD)
    vi: "Ung thư biểu m\xF4 tuyến phổi (LUAD)"
  LUSC:
    en: Lung squamous cell carcinoma (LUSC)
    vi: "Ung thư biểu m\xF4 tế b\xE0o vảy phổi (LUSC)"
  vi_review: UNVERIFIED
```

(Inline `{...}` flow mappings above are abbreviations for review; the emitted file uses block style throughout, `default_flow_style=False`.)

## Next Phase Readiness

- 06-12 (replacement) and 06-13 (CLI) can call `load_frozen_metadata`, `read_headers_v1`, `RenderContext`, `render_outputs`, `write_outputs`, `verify_outputs`, `check_write_targets`; 06-15 extends the rendering for qc failures.
- No blockers. Open user decisions Q-A, Q-B, Q-G remain for 06-16 / 06-18.

## Self-Check: PASSED

- Files: `cohort_io.py`, `test_datasets_label_csv_loaders.py`, `test_datasets_selection.py` exist.
- Commits `e780af1`, `65f0871`, `ed48ff3`, `541b64f`, `fa5e79b` exist; `git log --grep=06-11` lists 5 plan commits.
- Acceptance criteria of all three tasks re-run and passing; full-suite counts recorded above.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
