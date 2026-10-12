---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 05
subsystem: privacy
tags: [privacy, r-43, xr-09, committed-json, artifact-ref, shape-fixture, scanner-parity]

requires:
  - phase: 06-tcga-nsclc-cohort-acquisition-qc
    provides: "06-01 wsi_ai.privacy (TCGA_BARCODE, GDC_UUID, INTERNAL_ID, PATH_LIKE, FINDING_KINDS with PATIENT_KEY/ARTIFACT_REF, scan_public_payload)"
provides:
  - "privacy.scan_committed_json / assert_committed_json_clean: the R-43 committed-JSON profile (scan_public_payload(forbid_internal_ids=True) + PATIENT_KEY + experiments/runs/ + ARTIFACT_REF)"
  - "privacy.artifact_ref(name, sha256), ARTIFACT_NAME (<= 64), ARTIFACT_SHA256, PATIENT_KEY"
  - "src/ai/tests/fixtures/committed_artifact_shapes.py: PHASE7_PILOT, PHASE8_BENCH_CMU1, PHASE8_BENCH_TCGA40X, PHASE4_SPIKE, PHASE7_COHORT_EXTRACTIONS, PHASE8_COHORT_FEATURES, PHASE8_BENCH_IDS_SIDECAR"
  - "experiments/tests/test_privacy_spikelib_parity.py: recorded and tested gap between spikelib.sanitize and wsi_ai.privacy"
affects: [06-20, phase-07-writers, phase-08-writers, phase-13, phase-18]

actuals:
  tokens: 9000
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One module, two named profiles; a writer never weakens its own check, a schema change edits the shape fixture in the same commit"
    - "Private _walk_payload shared by both profiles so a pointer means the same thing in either"
    - "Findings are pointer + kind only; artifact_ref errors never echo the offending value"

key-files:
  created:
    - src/ai/tests/fixtures/__init__.py
    - src/ai/tests/fixtures/committed_artifact_shapes.py
    - experiments/tests/test_privacy_spikelib_parity.py
  modified:
    - src/ai/wsi_ai/privacy.py
    - src/ai/tests/test_privacy.py

key-decisions:
  - "Committed JSON cites git-ignored artifacts only as {artifact, sha256} (artifact_ref); ARTIFACT_REF findings point at the mapping"
  - "The registry shapes follow their documented schemas exactly (no patient key); pat_ registry-legality is tested by injection instead of widening a schema the Phase 7/8 writer tests compare key trees against"
  - "scan_public_payload behaviour is unchanged; PATIENT_KEY and ARTIFACT_REF are never emitted by it"

patterns-established:
  - "Shape fixture as the contract: Phases 7/8 import it and assert writer key-tree equality"
  - "Documented scanner-gap table as a test, so drift fails instead of going unnoticed"

requirements-completed: [DATA-06]

coverage:
  - id: D1
    description: "scan_committed_json / assert_committed_json_clean / artifact_ref / ARTIFACT_NAME / PATIENT_KEY exported; committed profile = plain forbid scan + three committed-only checks"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_artifact_ref_validates_name_and_sha"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_committed_json_allowed_shapes_pass"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_plain_forbid_scan_unchanged_for_model_cards"
        status: pass
    human_judgment: false
  - id: D2
    description: "XR-09 acceptance: exact Phase 4/7/8 payload shapes pass, 56 injected id/identifier/path/ref cases fail with the expected kind and pointer, registry profile allows internal ids but not identifiers"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_committed_json_rejects_ids_and_identifiers"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_registry_profile_allows_internal_ids_but_not_identifiers"
        status: pass
    human_judgment: false
  - id: D3
    description: "All 8 committed experiments/benchmarks/*.json pass scan_committed_json"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_existing_committed_benchmarks_pass_committed_scan"
        status: pass
    human_judgment: false
  - id: D4
    description: "Two-scanner difference (spikelib.sanitize vs wsi_ai.privacy) recorded as a 36-row table and asserted"
    requirement: "DATA-06"
    verification:
      - kind: unit
        ref: "experiments/tests/test_privacy_spikelib_parity.py#test_phase4_sanitize_and_privacy_agree_on_shared_samples"
        status: pass
    human_judgment: false

duration: 14min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 05: R-43 Committed-JSON Profile, Shape Fixture and Scanner Parity Summary

**`wsi_ai.privacy` gains the R-43 committed-JSON profile (`scan_committed_json`, `artifact_ref`, patient-key / run-path / malformed-ref checks), a stdlib fixture holding the exact Phase 4/7/8 payload shapes, 56 injection rejections, and a tested record of how it differs from Phase 4's `spikelib.sanitize`.**

## Performance

- **Duration:** 14 min (Task 1 by the previous executor, Tasks 2-3 and close-out here)
- **Started:** 2026-10-12T13:57:47Z
- **Completed:** 2026-10-12T14:12:00Z
- **Tasks:** 3 (tracer + 2 auto/tdd)
- **Files modified:** 5 (3 created, 2 modified)

## Accomplishments

- Committed-JSON profile: `scan_committed_json(obj)` = `scan_public_payload(obj, forbid_internal_ids=True)` plus `PATIENT_KEY`, `experiments/runs/` at a token boundary (kind `PATH_LIKE`) and `ARTIFACT_REF` for any mapping with an `artifact` key that is not exactly `{artifact, sha256}` with a valid name and 64-hex digest. `artifact_ref` validates name (`^[a-z0-9]+(_[a-z0-9]+)*$`, <= 64) and sha and raises `ValueError` without echoing the value.
- Shape fixture with all seven shapes (Phase 7 pilot, Phase 8 CMU-1 and TCGA 40x benchmarks, Phase 4 spike, and the three git-ignored registry shapes), built from the documented 07 D-08/D-09 and 08 D-39/D-41 schemas and the real `gdc_download.json` structure.
- XR-09 acceptance: 4 committed shapes x 14 injections = 56 rejection cases, each asserting the exact kind set and that every pointer starts at the injected field; registry shapes pass the plain scan and are refused by the committed scan only for `INTERNAL_ID`.
- Existing committed benchmarks: **8 files scanned** (`embedder_runtime`, `estimates_ledger`, `gdc_download`, `gpu_lease_live`, `llm_runtime`, `qdrant_memory`, `timm_encoders`, `weasyprint_vi`), all `[]`; the test fails on an empty glob and below 8 files.
- Scanner parity: 36 sample rows (>= 25) in `experiments/tests/test_privacy_spikelib_parity.py`.

### Scanner-gap table (for the 06-20 ADR and docs/TODO.md)

| Sample | `spikelib.sanitize(forbid_internal_ids=True)` | `privacy.scan_committed_json` |
|--------|:---:|:---:|
| TCGA barcode, GDC UUID, `slide_/ext_/feat_/inf_/job_` ids | flag | flag |
| `/home/..`, `/mnt/..`, `C:\x`, `C:/x`, `\\host\share`, `~/x` | flag | flag |
| `data/..`, `tcga_nsclc/..` roots | flag | flag |
| `.svs` `.csv` `.h5` `.pt` `.safetensors` tokens | flag | flag |
| bare `https://` URL | flag | flag (`URL_OUTSIDE_ALLOWED_FIELD`) |
| `file:///tmp/x` | flag | clean |
| `.part` `.tif` `.tiff` tokens | flag | clean |
| host name, user name (whole token, >= 4 chars) | flag | clean |
| `pat_<16 hex>` patient key | clean | flag (`PATIENT_KEY`) |
| `experiments/runs/..` path | clean | flag (`PATH_LIKE`) |
| malformed `{"artifact","sha256"}` ref | clean | flag (`ARTIFACT_REF`) |
| `LUAD/LUSC`, `TCGA-LUAD`, `cmu1`, `A_j2k`, `0.512`, `/api/slides` | clean | clean |

Phase 18 may point spikelib at `wsi_ai.privacy` (deferred, 06-CONTEXT).

## Task Commits

1. **Task 1 (tracer): One committed pilot payload end-to-end** - `586336c` (feat)
2. **Task 2: All allowed shapes, injection matrix, registry profile, unchanged plain scan** - `66b7cea` (feat)
3. **Task 3: Existing benchmarks pass; scanner difference recorded and tested** - `36b374f` (feat)

**Plan metadata:** recorded in the following `docs(06-05)` commit.

## Files Created/Modified

- `src/ai/wsi_ai/privacy.py` - committed-JSON profile and `artifact_ref` (additive; shared `_walk_payload`)
- `src/ai/tests/fixtures/__init__.py` - package marker
- `src/ai/tests/fixtures/committed_artifact_shapes.py` - the seven shapes
- `src/ai/tests/test_privacy.py` - R-43 tests (artifact_ref, allowed shapes, 56 rejections, registry, plain scan, benchmarks glob)
- `experiments/tests/test_privacy_spikelib_parity.py` - two-scanner parity table

## Decisions Made

- Registry shapes carry no patient key, because their documented schemas (07 D-09, 08 D-39/D-41) have none and the Phase 7/8 writer tests will compare key trees against these shapes. `pat_` being registry-legal and committed-illegal is asserted by injection in `test_registry_profile_allows_internal_ids_but_not_identifiers`. The plan text said the registry shapes "carry ... pat_ values"; the schema fidelity won.
- The glob test sits in `test_privacy.py` (REPO from `Path(__file__).resolve().parents[3]`) and asserts a minimum of 8 files with the file list in the failure message.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking/structure] Walker refactored into a private `_walk_payload`**
- **Found during:** Task 1 (tracer)
- **Issue:** The committed profile needs mapping-level checks (`ARTIFACT_REF`) the plain walker did not have; duplicating the walker would let pointer semantics drift between profiles.
- **Fix:** Moved the walk out of `scan_public_payload` into `_walk_payload(obj, kinds_of, mapping_kinds=None)` used by both. No regex and no `scan_public_payload` behaviour changed; every 06-01 test passes unchanged.
- **Files modified:** `src/ai/wsi_ai/privacy.py`
- **Committed in:** `586336c`

**2. [Rule 1 - Schema fidelity] `patient_key` omitted from registry shapes**
- **Found during:** Task 2
- **Issue:** First draft added `patient_key` to `PHASE8_BENCH_IDS_SIDECAR` to show `pat_` values; the documented sidecar schema has no such key, so a Phase 8 key-tree equality test would have failed against the fixture.
- **Fix:** Removed it and tested `pat_` by injection (see Decisions).
- **Files modified:** `src/ai/tests/fixtures/committed_artifact_shapes.py`
- **Committed in:** `66b7cea`

---

**Total deviations:** 2 (1 structural refactor, 1 schema-fidelity fix). No pattern in `privacy.py` needed changing for any legitimate shape field.
**Impact on plan:** None on scope; both keep the contract stricter, not looser.

## Issues Encountered

None. All shapes passed their profile on first scan; the parity table matched the documented gap on first run.

## Verification

- `src/ai`: 722 passed, 1 skipped (was 654 / 1 before the plan).
- `src/backend`: 157 passed.
- `experiments`: 277 passed (was 239); `test_privacy_spikelib_parity.py` 38, plus `test_benchmark_json_hygiene.py` and `test_gpu_lease_cli.py`, all pass.
- Plan-level: `tests/test_privacy.py tests/test_datasets_torch_free.py` pass; `grep -nE "^def (scan_committed_json|assert_committed_json_clean|artifact_ref)"` prints 3; the shape fixture defines all 7 names; ruff clean on touched files.

## Known Stubs

None. All fixture values are intentionally synthetic and documented as such; none flows to a UI.

## Threat Flags

None. No new endpoint, auth path or file-access surface; the change only adds a scanner profile (T-06-07 and T-06-08 mitigated as planned).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 7/8 writers can import the shape fixture and call `assert_committed_json_clean` / `assert_public_payload_clean` with the named profiles.
- 06-20 should copy the scanner-gap table above into the ADR and `docs/TODO.md`.

## Self-Check: PASSED

- Created files exist: `src/ai/tests/fixtures/committed_artifact_shapes.py`, `src/ai/tests/fixtures/__init__.py`, `experiments/tests/test_privacy_spikelib_parity.py`.
- Commits `586336c`, `66b7cea`, `36b374f` are in HEAD's history.
- Acceptance criteria re-run: 3 `def` lines, 7 fixture shapes, 56 rejection cases, 8 benchmark files scanned, 36 parity rows, full suites green.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
