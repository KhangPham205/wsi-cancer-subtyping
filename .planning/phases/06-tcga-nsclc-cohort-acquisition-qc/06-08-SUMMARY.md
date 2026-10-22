---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 08
subsystem: data-acquisition
tags: [selection, label-rule, exclusions, annotations, institutions, frame, stdlib]

requires:
  - phase: 06-04
    provides: "gdc_fixtures.make_cohort, the 64 named traps and expected by_file / by_trap / eligible_by_site"
  - phase: 06-06
    provides: "institutions.resolve_institutions (site_id slugs, alias merge, Mayo pair distinct)"
  - phase: 06-07
    provides: "tcga_nsclc constants, Reason, METADATA_RULE_ORDER, SelectionConfig, classify_annotation, is_safe_file_identity"
provides:
  - "selection: FrozenMetadata, FrameRow, Exclusion, Frame, FRAME_COLUMNS, EXCLUSION_COLUMNS, resolve_slide_submitter, build_frame"
  - "build_frame(meta, cfg): label from project_id, slide by file name, D-10 metadata exclusions in table order, patient-level fail-closed annotations, one slide per patient, dual-class institution filter, institution and annotation-category tables, per-stage/per-code counts"
affects: [06-09, 06-10, 06-11, 06-12, 06-16, datasets-selection, header-probe, draw]

actuals:
  tokens: 12900
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "One pure, stdlib-only builder: every file ends as exactly one frame row or one exclusion row; reason_code is the first failing rule, detail lists every failing code"
    - "Untrusted identity first: X_UNSAFE_NAME short-circuits all other rules for that row; only case-level identity is read so the audit row can name a sound patient and site"
    - "Fail-closed annotations: every category is classified before any row is produced; an unknown category raises E_UNKNOWN_ANNOTATION_CATEGORY"

key-files:
  created:
    - src/ai/wsi_ai/datasets/selection.py
    - src/ai/tests/test_datasets_selection.py
  modified: []

key-decisions:
  - "A mimic morphology (8490/3, 8310/3) is X_METASTASIS_MIMIC only for LUAD cases; in a LUSC case it is simply not allowlisted and gives X_MORPH"
  - "exclusions_v1 detail is ';'-joined failing codes in rule order with X_ANNOT immediately followed by the annotation rules that fired (annotation_rule:<term>, exclude:<slug>, classification:redaction)"
  - "X_EXTRA_SLIDE is applied only to a patient's files that survive every other rule, so patient-level failures (X_ANNOT, X_MORPH, ...) are the reason on all files of that patient, as the 06-04 fixture states"
  - "institution_name in the frame is the merged institution's representative, not the raw spelling; the raw spellings stay in the institution table"
  - "Duplicate file ids or case ids, and an annotation naming no case, raise E_METADATA_INCONSISTENT; md5sum (32 hex) and an integer file_size are required, else X_META_INCOMPLETE (the downloader depends on them)"

patterns-established:
  - "Frame tables are tuples of plain dicts with fixed keys (institutions: raw_names, representative, site_id, luad_eligible, lusc_eligible, dual_class; annotation categories: category, classification, action, rule, n_patients) so 06-09/06-16 can serialise them without re-deriving"

requirements-completed: [DATA-01]

coverage:
  - id: D1
    description: "Class label comes from cases.project.project_id (swapped TSS stays LUAD); nothing but the slide-name consistency check reads file_name"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_label_from_project_id_not_filename"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_label_ignores_file_name_and_barcode"
        status: pass
    human_judgment: false
  - id: D2
    description: "The slide of a file is resolved by file name (DX1 never matches DX10); frame rows are sorted by patient_id with the D-13 columns first"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_slide_resolved_by_filename_not_cardinality"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_dx1_does_not_match_dx10"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_frame_rows_sorted_by_patient_id"
        status: pass
    human_judgment: false
  - id: D3
    description: "Metadata exclusions in table order with one auditable row per excluded file (first failing code, all codes in detail); unsafe identities excluded first"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_reason_code_is_first_failing_detail_lists_all"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_every_excluded_file_has_exactly_one_exclusion_row"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_unsafe_file_name_or_id_X_UNSAFE_NAME"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_null_diagnoses_meta_incomplete"
        status: pass
    human_judgment: false
  - id: D4
    description: "Patient-level fail-closed annotation policy: verified DR46 spellings, Redaction, rule terms, sorted keep flags, unknown category raises"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_annotation_exclude_keep_and_redaction"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_annotation_rule_excludes_consent_identity_pathology_qc"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_unknown_annotation_category_fails_closed"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_annotation_flags_sorted_slugs"
        status: pass
    human_judgment: false
  - id: D5
    description: "One slide per patient (lowest numeric DX index, ties by file_name) and the dual-class institution filter with the Fox Chase alias forming one dual-class site"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_one_slide_lowest_dx_then_filename_X_EXTRA_SLIDE"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_single_class_site_X_SITE_SINGLE_CLASS"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_alias_makes_fox_chase_dual_class"
        status: pass
    human_judgment: false
  - id: D6
    description: "On make_cohort(PRESET_SMALL) every file's outcome equals SyntheticGdc.expected['by_file'] and eligible counts per site equal expected['eligible_by_site']; tables and counts are consistent; empty metadata gives an empty frame"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_frame_matches_fixture_expected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_frame_tables_and_counts"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_selection.py#test_build_frame_empty_metadata"
        status: pass
    human_judgment: false

duration: 19min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 08: Selection frame builder Summary

**`selection.build_frame` turns the frozen GDC metadata into the eligible pool offline and deterministically: label from `project_id`, slide resolved by file name (RESEARCH C1), D-10 exclusions in table order with one auditable row per excluded file, fail-closed patient-level annotations, one slide per patient and the dual-class institution filter, reproducing every `expected["by_file"]` outcome of the synthetic cohort.**

## Performance

- **Duration:** 19 min
- **Started:** 2026-10-12T14:59:00Z
- **Completed:** 2026-10-12T15:18:00Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 2 (both created; `gdc_fixtures.py` needed no change)

## Accomplishments

- `build_frame(FrozenMetadata, SelectionConfig) -> Frame` with `FrameRow`, `Exclusion`, `FRAME_COLUMNS` (D-13 order first) and `EXCLUSION_COLUMNS` (D-29). Stdlib plus `tcga_nsclc`, `institutions` and `errors` only; no I/O; the torch-free subprocess test collects it as stdlib-only.
- Every file ends as exactly one row or one exclusion. `reason_code` is the first failing rule of `METADATA_RULE_ORDER`; `detail` lists every failing code. `X_UNSAFE_NAME` is judged first and short-circuits all other rules (six unsafe-identity traps, parametrised).
- `resolve_slide_submitter` resolves a file's slide by `file_name.startswith(submitter + ".")` so DX1 never matches DX10 and a sample listing DX1/DX2/DX10 keeps its patient (the ~31 multi-slide patients the literal D-10 cardinality rule would drop).
- Annotations are classified per patient before any row is produced; an unknown category raises `E_UNKNOWN_ANNOTATION_CATEGORY` listing the strings; keep decisions become sorted `;`-joined `annotation_flags`; the long "History of un/acceptable ..." pair is never confused.
- One slide per patient (lowest numeric DX index, ties by smallest `file_name`; the `dx_tie` trap keeps the smaller name although its id is the larger one) and the institution filter: the Fox Chase alias pair forms one dual-class site, the Mayo pair stays distinct, single-class sites end at `X_SITE_SINGLE_CLASS` in the `frame` stage.
- `Frame` carries the institution table (raw names, representative, site_id, LUAD/LUSC eligible counts, dual_class), the annotation-category table (category, classification, action, rule, n_patients) and `counts` (`pool`, `by_stage_code`, `eligible_patients`, `frame_rows`, `institutions`).

## Task Commits

1. **Task 1 (tracer): frozen metadata to a labelled, site-assigned frame row** - `3e52261` (feat)
2. **Task 2: metadata exclusions in table order, one slide per patient** - `cfef3ab` (test, RED) then `91dfbf8` (feat, GREEN)
3. **Task 3: annotations, institution filter, tables and counts** - `4744907` (test, RED) then `4e237ed` (feat, GREEN)

**Plan metadata:** recorded by the docs(06-08) commit that follows this summary.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/selection.py` - FrozenMetadata, FrameRow, Exclusion, Frame, column tuples, resolve_slide_submitter, per-file rule evaluation, annotation classifier, build_frame
- `src/ai/tests/test_datasets_selection.py` - 54 tests (38 functions, parametrised cases counted separately): label, slide, order, exclusions, annotations, institutions, whole-frame and empty-metadata

## Decisions Made

See `key-decisions` in the frontmatter. The two with downstream impact for 06-09/06-10/06-16: the `detail` format (codes in rule order, `X_ANNOT` followed by its rules) and that `X_EXTRA_SLIDE` is only ever the reason on a file whose patient has no other failing rule.

## Deviations from Plan

### Interpretation

**1. [Interpretation] Tracer feedback gate not run as a human checkpoint**
- **Found during:** Task 1 (tracer)
- **Issue:** config is `interactive`, so the tracer protocol asks for a `checkpoint:human-verify` after the tracer commit. The tracer `<verify>` is a fully automated pytest command, `workflow.human_verify_mode` is unset (default end-of-phase), and the earlier tracer plans of this phase (06-02, 06-06, 06-07) ran through without a halt.
- **Resolution:** the tracer verify (`pytest tests/test_datasets_selection.py tests/test_datasets_torch_free.py`) ran green at the tracer commit (22 passed) and again at close-out together with the whole suite; no expansion code was written on a failing tracer.

### Auto-added (Rule 2, correctness)

**2. [Rule 2 - Missing critical] Inconsistent-metadata guards**
- **Found during:** Task 2
- **Issue:** the plan names no behaviour for a repeated file id (it would break "one exclusion row per file"), a repeated case id, an annotation naming no case, or a missing/ill-formed md5 or size (the downloader needs both).
- **Fix:** repeated file or case ids and a case-less annotation raise `SelectionError("E_METADATA_INCONSISTENT")` (messages carry no identifiers); an md5 that is not 32 lowercase hex or a non-integer size gives `X_META_INCOMPLETE`.
- **Files modified:** `src/ai/wsi_ai/datasets/selection.py`
- **Verification:** `test_duplicate_file_ids_are_refused`, `test_annotation_without_a_case_fails_closed`
- **Committed in:** `91dfbf8`, `4e237ed`

**3. [Rule 2 - Missing critical] Mimic morphologies are LUAD-only**
- **Found during:** Task 2
- **Issue:** D-09/D-10 list 8490/3 and 8310/3 under the LUAD allowlist as `X_METASTASIS_MIMIC`; applying the mimic rule to a LUSC case would call a squamous project's odd morphology a "metastasis mimic" instead of a label/morphology mismatch.
- **Fix:** the mimic rule applies to class LUAD only; a LUSC case with those codes is `X_MORPH`.
- **Verification:** `test_mimic_morphology_in_a_lusc_case_is_X_MORPH`
- **Committed in:** `91dfbf8`

---

**Total deviations:** 2 auto-added (Rule 2), 1 interpretation (tracer gate)
**Impact on plan:** No scope creep; `gdc_fixtures.py` stayed untouched, every 06-04 test is still green.

## Issues Encountered

None. The plan's acceptance text "eleven behaviour tests" is met and exceeded: the Task 2 behaviours expand to 31 collected cases (parametrised cases counted separately: morphology 4, mimic 2, not-DX 2, ambiguous case data 2, null diagnoses 2, unsafe identity 6).

## Test counts at plan end

- `src/ai/tests/test_datasets_selection.py`: 54 passed (plus 2 torch-free collections for `datasets.selection`)
- `src/ai` full: 957 collected, 956 passed, 1 skipped (baseline 901; +54 selection, +2 torch-free)
- `src/backend`: 157 passed; `experiments`: 277 passed
- Ruff clean on both touched files (`src/backend/pyproject.toml` config)

## Known Stubs

None. Threat surface: no new network, auth or file access; T-06-15 (label from `project_id`, swapped-TSS test), T-06-16 (X_UNSAFE_NAME first, six unsafe traps) and T-06-17 (one row per excluded file, fail-closed unknown categories) are each pinned by named tests.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-09 can serialise `Frame.rows` / `Frame.exclusions` through `FRAME_COLUMNS` / `EXCLUSION_COLUMNS` (`to_dict()`); the two audit tables and `counts` are JSON-ready (`raw_names` is a list).
- `build_frame` never reads a release number (RESEARCH A4); `FrozenMetadata.data_release` comes from `freeze_v1.json`, populated by the 06-11 loader. No `load_frozen_metadata` here: the plan does not own it.
- Real-data expectations (DR46: 47 annotation patients, 909 eligible, about 794 frame rows, 39/29/28 institutions) remain UNVERIFIED until 06-16 runs the builder on the frozen metadata; nothing here is a statement about the real cohort.

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/datasets/selection.py`, `src/ai/tests/test_datasets_selection.py` (FOUND).
- Commits exist: `3e52261`, `cfef3ab`, `91dfbf8`, `4744907`, `4e237ed` (FOUND in `git log`).
- Acceptance criteria re-run: `grep -n "^def build_frame"` prints one line; `X_UNSAFE_NAME` and `E_UNKNOWN_ANNOTATION_CATEGORY` present in selection.py; torch-free test collects `datasets.selection` as stdlib-only and passes; 54 selection tests collected (>= 22) and pass.
- Plan-level verification: `test_datasets_selection.py` + `test_gdc_test_doubles.py` + `test_datasets_torch_free.py` pass; full `src/ai` suite exit 0.
- TDD gates: RED (`test(06-08)`) precedes GREEN (`feat(06-08)`) for Tasks 2 and 3.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
