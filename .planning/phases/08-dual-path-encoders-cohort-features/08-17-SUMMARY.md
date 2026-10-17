---
phase: 08-dual-path-encoders-cohort-features
plan: 17
subsystem: docs-phase-report-adr-runbooks
tags: [docs, phase-report, adr, runbook, honesty-labels, benchmarks, identifier-free]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-16 committed REAL-VERIFIED benchmark JSON files; 08-03 cohort run sections and git-ignored run files; 08-01 precision and licence evidence; 08-02 worker and app evidence; 08-13/08-14/08-15 shipped CLIs"
provides:
  - "docs/phase8-report.md complete: status summary, benchmarks (CMU-1, TCGA JPEG, TCGA J2K, thermal, D-43 evidence, projection), precision decision, paper deviations, licence, artefacts by logical name + sha256, Phase 9 hand-off"
  - "ADR-39 in docs/DECISIONS.md (dual-path frozen encoders, licence acceptance, GPU 224 resize, read-once extraction)"
  - "docs/DEV_GUIDE.md section Benchmarks rewritten for the Phase 8 CLIs (repo-root commands, gpu_lock_path rule, 2.5 GiB headroom, memory field labels, exit codes)"
  - "experiments/README.md section Phase 8 multi-encoder features (5a/5b, new flags, outputs, closure rule, exit codes)"
affects: [08-18, phase-09]

actuals:
  tokens: 13900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Benchmark tables in a committed report are generated from the committed JSON by a script (scratch, not committed) so no number is typed by hand"
    - "Git-ignored artefacts are cited by logical name + sha256, and the digests are re-computed from the files at write time"

key-files:
  created: []
  modified:
    - docs/phase8-report.md
    - docs/DECISIONS.md
    - docs/DEV_GUIDE.md
    - experiments/README.md

key-decisions:
  - "ADR-39 recorded for the Phase 8 encoder decision (number re-checked at write time: the file ended at ADR-38, ADR-25 untouched, no conditional precision or Nano ADR needed, so ADR-40 stays unused)"
  - "The report compares the measured rates with the VISION 7.1 reference exactly as measured (CMU-1 ResNet-50 -7.0 %, Swin-T -6.2 %, ConvNeXtV2-T +6.8 %, dual and triple above their ranges), which corrects the looser 08-16 SUMMARY wording that all CMU-1 values are at or above the reference"

requirements-completed: []

coverage:
  - id: D1
    description: "docs/phase8-report.md complete and identifier-free: benchmark tables copied from the committed JSON, precision decision, cohort sections kept from 08-03, paper deviations, licence, artefacts by logical name + sha256, no classification claim"
    requirement: "ENC-05"
    verification:
      - kind: other
        ref: "plan Task 1 automated verify (grep Precision decision, Paper deviations, REAL-VERIFIED; internal-id regex count 0; TCGA- count 0; no data/raw or data/processed path)"
        status: pass
    human_judgment: true
    rationale: "Whether the prose is an honest, adequate account (labels, the reading of the reference comparison, the swap observations, the NOT CLAIMED row) is a reviewer judgment, not a test"
  - id: D2
    description: "ADR-39 recorded with pins, licences, offline builder, GPU resize, precision outcome, read-once extraction, D-43 rule, exit codes with Phase 7 leak exit 4 kept, consequences and alternatives"
    requirement: "ENC-01"
    verification:
      - kind: other
        ref: "plan Task 2 automated verify (grep ^## ADR-39; ADR-25 heading count 0); internal-id regex count in DECISIONS.md unchanged at 1"
        status: pass
    human_judgment: true
    rationale: "Whether the ADR faithfully records the intended decisions and session rulings needs a human read; greps prove only that the heading exists"
  - id: D3
    description: "DEV_GUIDE Benchmarks and experiments README Phase 8 section match the shipped CLIs (flags checked against --help and the argument validation code; exit codes against the code)"
    requirement: "ENC-05"
    verification:
      - kind: other
        ref: "plan Task 2 automated verify (auto-select 40x, gpu_lock_path, --verify-only, --extractions-in greps) plus prepare_features.py --help and benchmark_feature_extraction.py --help read against the text"
        status: pass
    human_judgment: true
    rationale: "The documented commands were checked against help text and validation code but were not re-executed (a real GPU session was out of scope for a documentation plan); a reader should follow them once"

duration: 14min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 17: Phase report, ADR-39 and runbooks Summary

**Phase 8 report completed from the committed REAL-VERIFIED benchmarks (tables generated from the JSON, honestly labelled, identifier-free, no classification claim), ADR-39 recorded, and the DEV_GUIDE and experiments README brought up to the shipped multi-encoder CLIs and exit codes**

## Performance

- **Duration:** about 14 min (start time was not captured at launch; derived from the previous commit time, so approximate)
- **Started:** about 2026-10-17T16:58Z
- **Completed:** 2026-10-17T17:12Z
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 4 (all documentation; 534 lines added)

## Accomplishments

- **Phase report (docs/phase8-report.md).** Added a status summary with a NOT CLAIMED row; benchmark setup; three measurement blocks (CMU-1, TCGA 40x JPEG, TCGA 40x J2K), each with a throughput table (patches/s beside the VISION 7.1 reference, `read_wait_share`, peak VRAM allocated/reserved) and a memory table (process-tree PSS and RSS, `MemAvailable` minimum, swap delta, main-process RSS, labelled by what each covers), the raw read rates and the cold full extractions; the 30-minute thermal block (drift 1.54 %, only the software power cap active, no thermal-slowdown flag); the D-43 evidence table (read wait 0.084 JPEG and 0.515 J2K, PSS 1889.7 and 2007.8 MiB, swap -0.0, MemAvailable 5361.7 and 5348.5 MiB); the cohort projection (3.23 h, E) next to the measured run (3.08 h); a precision decision section with three evidence rows (all minimum cosines at or above 0.999905, fp16 kept for both new encoders); paper deviations (P1, P5, GAP, resize, resolution confound, sizes and tags UNVERIFIED, frozen Swin); licence propagation; artefacts by logical name + sha256 (nine git-ignored artefacts, digests re-computed from the files and equal to the references inside the committed JSON); a Phase 9 hand-off.
- **ADR-39.** Records the pins and licences, metadata-only specs and unchanged identities, the offline timm builder, checksum-only verification with a sha-bound licence record, one device-side preprocessing, the precision rule and its measured outcome, read-once extraction with finalize-then-publish, composite job dedup, committed role-labelled benchmarks with git-ignored sidecars, the required J2K benchmark, the D-43 worker rule with swap at most 0, the exit codes (Phase 7's leak paths keep exit 4), consequences (CC-BY-NC propagation, the V0-versus-V1..V4 resolution confound, Phase 9 removes the predict guard) and alternatives (Nano, Swin average-pool 2x2, a stdlib downloader, bf16, CPU resize).
- **DEV_GUIDE section Benchmarks.** Repo-root CMU-1 and TCGA `--auto-select 40x` commands (J2K pick automatic and strict, `--thermal-minutes 30`), the `gpu_lock_path()` rule (no `--jobs-dir`, identical from any working directory), the effective headroom (2 GiB plus the 512 MiB context reserve, about 2.5 GiB free VRAM, confirmed in `gpu_lease.py`), a memory-field table (main process versus process tree), the benchmark exit codes (0, 2, 3, 5, 6); the legacy single-encoder example is kept and labelled.
- **experiments/README.md.** A "Phase 8 multi-encoder features" section: commands 5a and 5b, every new `prepare_features.py` flag (repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only` as a separate command that requires `--features-out`, `--features-out`, `--min-free-gb`), the benchmark flags (`--multi`, `--auto-select`, `--manifests-root` and the rest), the outputs table (git-ignored versus committed), the closure rule and the exit-code table 0/1/2/3/4/5/6 with the note that Phase 7's leak paths keep exit 4.

## Task Commits

1. **Task 1: Phase report from the committed JSON and run aggregates (tracer)** - `f5c82f3` (docs)
2. **Task 2: ADR-39, DEV_GUIDE benchmarks section and experiments README** - `3871a32` (docs)

**Tracer feedback gate:** Task 1 is `type="tracer"`. Its automated verify exited 0 before the commit (grep gates: Precision decision, Paper deviations, REAL-VERIFIED present; internal-id regex 0; `TCGA-` 0; no `data/raw` or `data/processed` path) and was re-run after it with the same result. Per the user's standing Phase 8 decision tracer feedback gates are pre-approved when the automated verify passes, so execution continued to Task 2 without a return to the orchestrator.

**Plan metadata:** recorded in the docs commit that follows this file.

## Acceptance spot-checks (Task 1)

The benchmark tables were generated from the two committed JSON files by a scratch script, so each cell equals its source value; three spot checks per table were also read back from the report and compared with the JSON:

| Table | Spot check 1 | Spot check 2 | Spot check 3 |
|-------|--------------|--------------|--------------|
| CMU-1 | triple 123.36 patches/s | dual 159.33 patches/s | ResNet-50 491.84 patches/s |
| TCGA JPEG | dual at 4 workers 141.94 | triple at 2 workers 107.34 | ResNet-50 at 4 workers 270.74 |
| TCGA J2K | dual at 2 workers 79.3 | dual at 4 workers 123.36 | ResNet-50 at 2 workers 84.87 |

Task 2 acceptance: `grep -cE "(slide|ext|feat)_[0-9a-f]{16}" docs/DECISIONS.md` is 1 before and 1 after (no new internal ids); `grep -c '^## ADR-25'` is 0.

## Files Created/Modified

- `docs/phase8-report.md` - the complete Phase 8 report (324 lines added)
- `docs/DECISIONS.md` - ADR-39 inserted before "Not yet decided" (119 lines added)
- `docs/DEV_GUIDE.md` - section Benchmarks rewritten, one scope note under the shared exit-code table (86 lines added)
- `experiments/README.md` - Phase 8 multi-encoder features section and two layout rows (96 lines added)

## Decisions Made

- The ADR number is 39 (the file ended at ADR-38 when written; ADR-25 stays reserved for Phase 14; no conditional ADR was triggered).
- The reference comparison is stated per measured value, not as "at or above": on CMU-1 two single encoders are below the research reference (ResNet-50 -7.0 %, Swin-T -6.2 %) and the dual and triple sets are above their ranges; on TCGA the single encoders are mostly read-bound and the dual rate at 4 workers is inside (JPEG) or below (J2K) the dual range.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Doc-facts handed forward were checked against code and one was narrowed**
- **Found during:** Task 2
- **Issue:** The handed-forward note said `--verify-only` "takes no patch flags, `--gpu-lease`, `--device` or `--num-workers`". The code (`_validate_phase8_flags`) shows the flags are not required, `--gpu-lease on` is refused with exit 2, and `--pilot`, `--worker-trial-of`, `--benchmark-out` and `--extractions-out` are refused; `--gpu-lease auto|off` is not rejected.
- **Fix:** The README states exactly that (no patch flags, `--device` or `--num-workers` needed; `--gpu-lease on` exits 2) instead of the broader wording.
- **Files modified:** experiments/README.md
- **Committed in:** 3871a32

**2. [Rule 2 - Missing critical] Benchmark swap observations added to the report**
- **Found during:** Task 1
- **Issue:** The plan asks for the swap delta per configuration. Several benchmark configurations show positive whole-system swap deltas (JPEG 2-worker dual +67.0 and triple +60.9 MiB; 4-worker ConvNeXtV2-T alone +92.3 and Swin-T alone +37.4 MiB) that the D-43 rule does not read. Omitting them would make the memory tables look cleaner than the data.
- **Fix:** Tables show every value and the D-43 evidence block names the positive deltas, marks the cause UNVERIFIED and links the later +8.4 MiB cohort-run observation.
- **Files modified:** docs/phase8-report.md
- **Committed in:** f5c82f3

**3. [Rule 1 - Accuracy] Correction of a looser statement in the 08-16 SUMMARY**
- **Found during:** Task 1
- **Issue:** 08-16 states "measured values are at or above" the VISION 7.1 reference on CMU-1; the measured ResNet-50 (491.84 vs 529) and Swin-T (344.3 vs 367) singles are below it.
- **Fix:** The report states the per-value comparison (see Decisions Made). The 08-16 SUMMARY is a closed record and was not edited.
- **Files modified:** docs/phase8-report.md
- **Committed in:** f5c82f3

---

**Total deviations:** 3 auto-fixed (2 Rule 2, 1 Rule 1)
**Impact on plan:** Documentation accuracy only; no scope creep and no code touched. Beyond the plan text, the report also gained a status summary and a Phase 9 hand-off, and DEV_GUIDE gained one scope sentence under the shared exit-code table (Phase 8 additions exit 3 on a privacy finding, Phase 7 leak paths keep 4).

## Issues Encountered

- The ADR was inserted before the closing "Not yet decided" section rather than literally appended, to keep that section last.
- The commands in the two runbooks were checked against `--help` output and the argument-validation code but not re-executed (no GPU session in a documentation plan); the same CLIs were run for real in plans 08-03 and 08-16.
- `requirements.ready-ids` reported 0 of 5 ready (ENC-01 to ENC-05) because sibling plans (for example 08-18) declare the same IDs and have no SUMMARY yet, so no requirement was marked complete here.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was needed (`.env.example` untouched).

## Known Stubs

None.

## Threat Flags

None. T-08-67 (identifier disclosure in the committed report): the plan's grep gates give 0 for the internal-id regex, 0 for `TCGA-` and no `data/raw` or `data/processed` path; git-ignored artefacts are cited by logical name + sha256 only; the ADR and runbooks add no identifiers (DECISIONS.md internal-id count unchanged at 1). T-08-68 (overstated results): every number carries MEASURED, REAL-VERIFIED or E, estimates replaced by measurements are named, a grep of the added documentation lines for classification-performance wording finds none, and the report has an explicit NOT CLAIMED row.

## Next Phase Readiness

- 08-18 (phase exit checks) can reference the completed report, ADR-39 and both runbooks.
- Phase 9 inputs are documented: `cohort_features_v1` N/N 150 of 150 (plan 09-03), the predict guard removal (plan 09-02), and the CC-BY-NC propagation to V1 and V3-V5.

## Self-Check: PASSED

- Files exist: docs/phase8-report.md, docs/DECISIONS.md, docs/DEV_GUIDE.md, experiments/README.md.
- Commits exist: `f5c82f3`, `3871a32` (present in `git log`).
- Both task verify commands exit 0; acceptance criteria re-run (internal-id count 1 before and after; ADR-25 heading count 0).
- Doc-hygiene tests still pass: `tests/test_datasets_docs.py` (9 passed), `experiments/tests/test_benchmark_json_hygiene.py` (4 passed), backend repo-hygiene tests (31 passed).

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
