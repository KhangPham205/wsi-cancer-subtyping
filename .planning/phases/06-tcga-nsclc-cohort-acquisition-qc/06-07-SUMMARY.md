---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 07
subsystem: data-acquisition
tags: [constants, reason-codes, selection-config, annotations, path-safety, canonical-writers, public-summary]

requires:
  - phase: 06-01
    provides: "wsi_ai.privacy (GDC_UUID, assert_public_payload_clean, scan_public_payload), datasets.errors (SelectionError, UnsafePathError), the acknowledgement/citation/attribution texts"
provides:
  - "tcga_nsclc: TASK_ID, DATASET_NAME, PROJECTS, PROJECT_TO_CLASS, CLASSES, MORPHOLOGY_ALLOWLIST, METASTASIS_MIMIC_MORPHOLOGIES, MIXED_MORPHOLOGIES, CLASS_DISPLAY_NAMES"
  - "tcga_nsclc: Reason (21 D-10 codes), STAGE_ORDER, REASON_STAGES, METADATA_RULE_ORDER"
  - "tcga_nsclc: MPP_40X, MPP_20X, MIN_TISSUE_PATCHES, PatchDefinition, PATCH_DEFINITION, MAG_POLICIES, COHORT_SIZES, SelectionConfig (to_dict, from_dict, fingerprint, for_cohort_size, test_per_class)"
  - "tcga_nsclc: PREPARE_FAILURE_REASONS, NOT_REPLACEABLE_PREPARE_CODES"
  - "tcga_nsclc: ANNOTATION_EXCLUDE, ANNOTATION_KEEP, ANNOTATION_EXCLUDE_TERMS, normalize_category, annotation_slug, AnnotationDecision, classify_annotation"
  - "tcga_nsclc: FILE_NAME_PATTERN, is_safe_file_identity, validate_file_identity, slide_ref_for (the only slide_ref builder)"
  - "tcga_nsclc: PUBLIC_SUMMARY_KEYS, public_dataset_summary"
  - "cohort_io: ensure_within, atomic_write_bytes, canonical_json_bytes, csv_bytes, jsonl_bytes, fmt_float, sha256_hex, sha256_file"
affects: [06-02, 06-03, 06-08, 06-10, 06-11, 06-16, 07-baseline-mil, 10-ui, 15-report]

actuals:
  tokens: 15850
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "One constant set: every cohort rule lives once in wsi_ai.datasets.tcga_nsclc; QcConfig and the header stage read it instead of re-declaring"
    - "Remote GDC (id, file_name) becomes a path only through validate_file_identity -> slide_ref_for -> ensure_within -> atomic_write_bytes"
    - "Fail-closed annotation classification: whole-string / startswith(name + ' ') matching, never substring; unknown categories surface for user sign-off"
    - "Public dataset summaries are a 15-key allowlist with constant texts and a final privacy scan"
    - "Every hashed artifact has one canonical byte writer (JSON, CSV, JSONL, float, digest)"

key-files:
  created:
    - src/ai/wsi_ai/datasets/cohort_io.py
    - src/ai/tests/test_datasets_tcga_nsclc.py
  modified:
    - src/ai/wsi_ai/datasets/tcga_nsclc.py
    - src/ai/tests/test_datasets_torch_free.py

key-decisions:
  - "FILE_NAME_PATTERN stays exactly as locked in D-13a (^[A-Za-z0-9][A-Za-z0-9._-]{0,199}\\.svs$); the plan's '201-character name' is read as a 201-character stem, which is rejected, while a 200-character stem is accepted (orchestrator ruling)"
  - "Annotation rule text uses the slug of the matched set name, longest name first, so exclude:/keep: strings are identical under every PYTHONHASHSEED"
  - "PREPARE_FAILURE_REASONS values are Reason members (str enum), so they compare equal to the plain code strings and serialise as the bare code"
  - "tcga_nsclc keeps its own canonical-JSON line for SelectionConfig.fingerprint instead of importing cohort_io, to avoid a tcga_nsclc <-> cohort_io cycle once 06-11 adds rendering"
  - "canonical_json_bytes refuses NaN/inf (allow_nan=False) and fmt_float refuses non-finite values: neither has a canonical text form"

patterns-established:
  - "Constants module is stdlib-only; TaskConfig is imported under TYPE_CHECKING only (D-01, enforced by test_datasets_torch_free)"
  - "Library messages carry no id, file name or path text (D-57); tests assert the values are absent from str(error)"

requirements-completed: [DATA-01, DATA-06]

coverage:
  - id: D1
    description: "Remote (gdc_file_id, file_name) can become a path only through validate_file_identity, slide_ref_for and the symlink-refusing ensure_within, written with atomic_write_bytes"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_unsafe_identities_rejected_E_UNSAFE_NAME"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_ensure_within_rejects_escape_and_symlink"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_atomic_write_bytes_replaces_and_leaves_no_tmp"
        status: pass
    human_judgment: false
  - id: D2
    description: "Reason (21 codes in D-10 order), vocabularies, MPP ranges, PATCH_DEFINITION equal to the Phase 2 defaults, SelectionConfig with D-30 defaults, fingerprint and cohort presets, and the prepare-failure map"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_reason_codes_in_table_order"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_patch_definition_equals_phase2_defaults"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_selection_config_defaults_and_fingerprint"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_prepare_failure_reasons_mapping"
        status: pass
    human_judgment: false
  - id: D3
    description: "classify_annotation pre-seeds the 17 verified DR46 spellings, never confuses acceptable with unacceptable, applies rule terms only to categories in neither set, and returns unknown otherwise"
    requirement: "DATA-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_real_dr46_annotation_spellings_classified"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_unacceptable_is_not_acceptable"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_annotation_rule_terms_and_unknown"
        status: pass
    human_judgment: false
  - id: D3a
    description: "The exclude/keep classification of the annotation categories is a data-governance decision that changes cohort eligibility"
    requirement: "DATA-01"
    verification: []
    human_judgment: true
    rationale: "The verified spellings are pre-seeded here but the user signs off the classification table in 06-16 before the real draw (D-11)"
  - id: D4
    description: "public_dataset_summary returns exactly the 15 D-32 keys, constants for the texts, attribution from the frozen release, and a clean privacy scan"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_public_dataset_summary_allowlist_constants_and_scan"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_public_dataset_summary_raises_on_leak"
        status: pass
    human_judgment: false
  - id: D5
    description: "Canonical byte writers: sorted compact JSON with newline, LF/no-BOM minimal-quoting CSV, JSONL, six-decimal floats without negative zero, sha256 helpers"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_canonical_json_bytes_sorted_compact_newline"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_csv_bytes_lf_no_bom_minimal_quoting"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_tcga_nsclc.py#test_fmt_float_round6_and_negative_zero"
        status: pass
    human_judgment: false

duration: 9min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 07: Constants, Safe Identity Path, Annotation Classifier, Public Summary and Canonical Writers Summary

**One stdlib-only constant set for the TCGA-NSCLC cohort (21 reason codes, SelectionConfig/PATCH_DEFINITION, fail-closed annotation classifier with the 17 verified DR46 spellings), a single root-confined identity-to-path route (validate_file_identity, slide_ref_for, ensure_within, atomic_write_bytes), a 15-key scanned public_dataset_summary, and canonical JSON/CSV/JSONL/float/digest writers.**

## Performance

- **Duration:** 9 min (Tasks 2-3 and close-out; Task 1 ran in the earlier executor)
- **Started:** 2026-10-12T14:25:49Z
- **Completed:** 2026-10-12T14:35:00Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 4 (2 created, 2 modified)

## Accomplishments

- **Identity to path (tracer, D-13a).** `validate_file_identity` / `is_safe_file_identity` / `slide_ref_for` accept only a lowercase ASCII GDC UUID and a plain ASCII `.svs` name; failures raise `SelectionError("E_UNSAFE_NAME")` with neither value in the message. `cohort_io.ensure_within` resolves and contains, then walks every component below the root refusing any symlink (a symlinked root is accepted); `atomic_write_bytes` writes through a sibling temp file with fsync and `os.replace`.
- **Constant set (D-09, D-10, D-30, D-46).** `Reason` lists the 21 unique D-10 codes in table order with `REASON_STAGES` (X_QC_NO_MPP and X_QC_MPP_RANGE are both header and qc) and `METADATA_RULE_ORDER`. `PATCH_DEFINITION` equals the Phase 2 defaults (checked against `DEFAULT_MPP_TOLERANCE`, `TissueDetectionConfig` and the `prepare_features.py` CLI defaults). `SelectionConfig` carries the D-30 fields only (no `min_balance_pairs_20x`), `test_per_class == target_per_class // 5`, a 16-hex fingerprint, and `for_cohort_size(150|100)` giving (75, 3) / (50, 2).
- **Annotation classifier (D-11, RESEARCH C2).** Whole-normalised-string or `startswith(name + " ")` matching, never substring, so "unacceptable" is never read as "acceptable"; Redaction classification excludes; rule terms apply only to categories in neither set; everything else is `unknown` so the builder fails closed.
- **Public summary and writers (D-32, D-33).** `public_dataset_summary` returns the 15 keys in order, takes the acknowledgement and citation from the constants, fills attribution from the frozen release and dbGaP id, deep-copies, and ends with `assert_public_payload_clean`. `cohort_io` gains `canonical_json_bytes`, `csv_bytes`, `jsonl_bytes`, `fmt_float`, `sha256_hex`, `sha256_file`.

## Task Commits

1. **Task 1 (tracer): Remote identity to guarded path** - `0375479` (feat)
2. **Task 2: Constant set** - `9819fd9` (test, RED), `df57d56` (feat, GREEN)
3. **Task 3: public_dataset_summary and canonical byte writers** - `ae99e09` (test, RED), `22160c0` (feat, GREEN)
4. **Determinism fix found after Task 2** - `702481c` (fix)

**Plan metadata:** see the `docs(06-07)` commit that adds this summary and the state/roadmap update.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/tcga_nsclc.py` - all cohort constants, `Reason`, `SelectionConfig`, `PATCH_DEFINITION`, annotation classifier, prepare map, safe identity, `public_dataset_summary`
- `src/ai/wsi_ai/datasets/cohort_io.py` (new) - `ensure_within`, `atomic_write_bytes`, canonical byte writers and digests
- `src/ai/tests/test_datasets_tcga_nsclc.py` (new, 65 tests) - identity, guarded path, constants, annotations, summary and writer tests (synthetic ids only)
- `src/ai/tests/test_datasets_torch_free.py` - `datasets.cohort_io` added to `STDLIB_ONLY`

## Pre-seeded annotation classification (for the 06-16 sign-off)

Produced by `classify_annotation` on the 17 categories verified against live DR46 (RESEARCH C2; 626 annotations). The classification column is what GDC reports where RESEARCH recorded it (`-` = not recorded, classifier called with `None`). Applied at patient level (`case_submitter_id`). `Item flagged DNU` and `Biospecimen identity unknown` do not occur in DR46 and stay in the exclude set for future releases. Per D-11 the user signs this table off before the real draw; nothing here is final until then.

| GDC category (DR46) | GDC classification | Action | Rule recorded |
|---|---|---|---|
| Item is noncanonical | Notification | keep | `keep:item_is_noncanonical` |
| Prior malignancy | - | keep | `keep:prior_malignancy` |
| Synchronous malignancy | - | exclude | `exclude:synchronous_malignancy` |
| History of unacceptable prior treatment related to a prior/other malignancy | - | exclude | `exclude:history_of_unacceptable_prior_treatment_related_to_a_prior_other_malignancy` |
| History of acceptable prior treatment related to a prior/other malignancy | - | keep | `keep:history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy` |
| Neoadjuvant therapy | - | exclude | `exclude:neoadjuvant_therapy` |
| Genotype mismatch | Redaction | exclude | `classification:redaction` |
| BCR Notification | Notification | keep | `keep:bcr_notification` |
| Qualification metrics changed | - | keep | `keep:qualification_metrics_changed` |
| Sample compromised | - | exclude | `exclude:sample_compromised` |
| General | Observation | keep | `keep:general` |
| Item may not meet study protocol | Observation | exclude | `exclude:item_may_not_meet_study_protocol` |
| Case submitted is found to be a recurrence after submission | - | exclude | `exclude:case_submitted_is_found_to_be_a_recurrence_after_submission` |
| Molecular analysis outside specification | - | keep | `keep:molecular_analysis_outside_specification` |
| Tumor tissue origin incorrect | Redaction | exclude | `classification:redaction` |
| Item does not meet study protocol | - | exclude | `exclude:item_does_not_meet_study_protocol` |
| Duplicate case | Redaction | exclude | `classification:redaction` |

Rationale in one line each: exclude = a treatment, malignancy, protocol, sample-integrity or identity problem that can confound the NSCLC subtype label; keep = administrative, notification or prior-malignancy information recorded in `annotation_flags` only. Rule terms (`consent`, `identity`, `pathology outside specification`, `tissue origin`, `tumor type`, `appears normal`, `qc failed`) exclude any category in neither set (for example "Subject withdrew consent" gives `annotation_rule:consent`); any other new category is `unknown` and stops the builder (`E_UNKNOWN_ANNOTATION_CATEGORY`).

## Decisions Made

- Kept `FILE_NAME_PATTERN` exactly as locked in D-13a; the plan's "201-character name" is a 201-character stem (one over the locked 200 limit), rejected by the tests while a 200-character stem is accepted (orchestrator ruling).
- The annotation rule slug uses the matched set name, longest first, for hash-seed independence (see deviation 1).
- `PREPARE_FAILURE_REASONS` values are `Reason` members; because `Reason` is a `str` enum with `__str__` returning the code, they compare equal to the plain strings and serialise as the bare code.
- `SelectionConfig.fingerprint()` builds its canonical JSON locally (same bytes as `cohort_io.canonical_json_bytes`, including the trailing newline) rather than importing `cohort_io`, to avoid an import cycle when 06-11 adds rendering to `cohort_io`.
- `SelectionConfig` validation: `seed` and `reserve_per_stratum` non-negative, `target_per_class`, `per_site_cap`, `n_folds`, `min_tissue_patches` positive, MPP ranges `0 < low < high`, `mag_policy` in `MAG_POLICIES`. The plan said only "positive ints"; allowing `reserve_per_stratum == 0` and `seed == 0` is a deliberate widening.
- Constants are immutable where practical (`MappingProxyType`, frozensets); `CLASS_DISPLAY_NAMES` stays a plain dict because it is copied into `TaskConfig.extra`.

## Deviations from Plan

### Interpretation recorded (orchestrator ruling)

**1. [Interpretation] "201-character name" read as a 201-character stem**
- **Found during:** Task 1 (tracer), recorded here at the orchestrator's request
- **Issue:** the locked pattern allows a stem of 1 + 199 = 200 characters before `.svs` (204 characters in total), so a literal "201-character name" including the extension would still be accepted; the plan wording is ambiguous.
- **Resolution:** pattern kept exactly as D-13a locks it; tests reject a 201-character stem and accept a 200-character stem.
- **Commit:** `0375479`

### Auto-fixed Issues

**1. [Rule 1 - Bug] Annotation rule text depended on PYTHONHASHSEED**
- **Found during:** close-out, while generating the sign-off table
- **Issue:** `classify_annotation` iterated a dict built from a frozenset; "History of unacceptable prior treatment related to a prior/other malignancy" starts with the shorter "History of unacceptable prior treatment ", so which name matched (and therefore the `rule` string written to `exclusions_v1.csv.detail`) could vary between runs. The action was always correct; only the recorded rule varied, which would have broken byte-identical outputs (D-33).
- **Fix:** names are ordered longest-first (then alphabetically) so the most specific name always wins.
- **Files modified:** `src/ai/wsi_ai/datasets/tcga_nsclc.py`, `src/ai/tests/test_datasets_tcga_nsclc.py`
- **Verification:** new test compares rule strings across four `PYTHONHASHSEED` subprocesses; 78 tests in the two target files pass.
- **Committed in:** `702481c`

**2. [Rule 2 - Missing critical] Non-finite numbers and malformed input in the canonical writers**
- **Found during:** Task 3
- **Issue:** the plan's writer formulas accept NaN/inf (JSON would contain a non-standard token, CSV the text `nan`) and ragged or unsupported CSV cells, which would silently change a hashed artifact.
- **Fix:** `canonical_json_bytes` uses `allow_nan=False`, `fmt_float` raises `ValueError` for non-finite input, `csv_bytes` raises `ValueError` for a ragged row and `TypeError` for an unsupported cell type, `sha256_file` rejects `chunk_bytes < 1`.
- **Files modified:** `src/ai/wsi_ai/datasets/cohort_io.py`
- **Verification:** covered by `test_canonical_json_bytes_sorted_compact_newline`, `test_fmt_float_round6_and_negative_zero`, `test_csv_bytes_lf_no_bom_minimal_quoting`, `test_sha256_hex_and_file`.
- **Committed in:** `22160c0`

**3. [Rule 2 - Missing critical] public_dataset_summary fails clearly without a release or dbGaP id**
- **Found during:** Task 3
- **Issue:** `attribution_text(None, None)` would produce "Data Release None (dbGaP None)", an attribution that looks valid but is wrong.
- **Fix:** a missing or empty `dataset.gdc_data_release` / `dataset.dbgap_accession`, or a missing dataset block, raises `ValueError` naming the key.
- **Files modified:** `src/ai/wsi_ai/datasets/tcga_nsclc.py`
- **Verification:** `test_public_dataset_summary_requires_release_and_dbgap`.
- **Committed in:** `22160c0`

**4. [Rule 3 - Blocking] Ruff UP042 on the locked `class Reason(str, Enum)`**
- **Found during:** Task 2
- **Issue:** ruff asks for `StrEnum`; D-10 locks the `(str, Enum)` spelling.
- **Fix:** kept the locked form with a justified `# noqa: UP042` and a `__str__` returning the bare code.
- **Committed in:** `df57d56`

---

**Total deviations:** 1 interpretation, 4 auto-fixed (1 bug, 2 missing critical, 1 blocking)
**Impact on plan:** all fixes strengthen determinism or fail-closed behaviour; no scope creep and no change to any locked decision.

## Issues Encountered

- A privacy-scan expectation of mine was wrong: `PATH_LIKE` does not flag a relative `../../data/raw/x` value, only `data/...`-anchored, absolute, `~/`, drive-root and slide/table file-name forms. The leak test now uses `data/raw/x.csv`; `privacy.py` was left unchanged (out of scope).
- Ruff reports one pre-existing I001 in `test_datasets_torch_free.py`'s original import block; left alone (out of scope).

## Known Stubs

None. Every constant and function is real and tested; `CLASS_DISPLAY_NAMES["vi_review"] == "UNVERIFIED"` is an intentional data marker (Vietnamese wording not yet reviewed, D-31), not a stub.

## Threat Flags

None. Mitigations T-06-12 (identity regexes + `slide_ref_for` + `ensure_within` with symlink refusal), T-06-13 (15-key allowlist, constant texts, final scan) and T-06-14 (fail-closed `unknown`, whole-string matching, user sign-off in 06-16) are implemented and tested. No new network, auth or schema surface.

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_tcga_nsclc.py tests/test_datasets_torch_free.py tests/test_privacy.py`: all pass (the new file holds 65 tests; at least 20 required).
- Full suite `cd src/ai && ../backend/.venv/bin/python -m pytest`: **838 passed, 1 skipped** (baseline before this plan: 771 passed, 1 skipped).
- Acceptance criteria re-run: `TASK_ID` line present (1 match); `public_dataset_summary` defined once; the six canonical-writer functions present (count 6); `test_selection_config_defaults_and_fingerprint` checks `dataclasses.fields(SelectionConfig)`; `cohort_io` and `tcga_nsclc` stay stdlib-only under `test_datasets_torch_free.py`.
- Ruff clean on all touched files except the pre-existing I001 noted above.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-08 (`build_frame`) can import `Reason`, `METADATA_RULE_ORDER`, `classify_annotation`, `MORPHOLOGY_ALLOWLIST`, `slide_ref_for` and `SelectionConfig`; 06-10 (draw) and 06-11 (rendering, YAML) can use `cohort_io` writers and `public_dataset_summary`; Phases 7, 10 and 15 have the single summary channel and `PATCH_DEFINITION`.
- 06-16 must obtain the user's sign-off on the annotation table above (and the alias merges from 06-06) before the real draw.

## Self-Check: PASSED

- Files present: `src/ai/wsi_ai/datasets/tcga_nsclc.py`, `src/ai/wsi_ai/datasets/cohort_io.py`, `src/ai/tests/test_datasets_tcga_nsclc.py`.
- Commits present in history: `0375479`, `9819fd9`, `df57d56`, `ae99e09`, `22160c0`, `702481c`.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
