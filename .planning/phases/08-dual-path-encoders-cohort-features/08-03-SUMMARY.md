---
phase: 08-dual-path-encoders-cohort-features
plan: 03
subsystem: real-data-cohort-run
tags: [real-data, cohort-run, overnight, coverage, n-of-n, gpu, main-checkout, convnextv2, swin]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-13 torch-free --verify-only and cohort registry; 08-16 REAL-VERIFIED TCGA 40x benchmark with cohort_parameters (D-43)"
  - phase: 07-baseline-training-evaluation
    provides: "cohort_extractions_v1.json (pinned grid, 150 slides) and frozen cv_split_v1.json"
provides:
  - "ConvNeXtV2-T and Swin-T feature caches for all 150 cohort slides (120 dev, 30 test) on the pinned Phase 7 extraction (git-ignored)"
  - "data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json (+ .sha256), cohort-features/1.0, n_ok 150 of 150, git-ignored; input of Phase 9 09-03 (09 D-02(e)) and Phase 16"
  - "experiments/runs/features_tcga_nsclc_v1/{prepare_report,verify_report,failures}.json (git-ignored); failures.json is []"
  - "docs/phase8-report.md sections: Cohort parameters, Cohort extraction run, Failures during the run and their resolution, Storage"
affects: [08-17, 08-18, phase-09]

actuals:
  tokens: 3000
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Long GPU runs are launched detached (setsid nohup, git-ignored log) and polled with cheap tail checks; the identical command is the resume path"
    - "Committed report cites git-ignored run files by logical name + sha256 only; failures table carries error_code, partition, count, resolution and no slide ids"

key-files:
  created: []
  modified:
    - docs/phase8-report.md

key-decisions:
  - "Cohort run executed by the executor (reply 'executor') with the D-43 parameters: 4 workers, batch 32, precision auto, one night, lease on"
  - "The +8.4 MiB system swap growth during the run is reported as an observation (swap area already about full from other processes, cause unattributed), not hidden; the run is reported complete because all limits that bind the D-43 choice held on the benchmark and no slide failed"

patterns-established:
  - "Smoke the real path on 2 slides (5a --limit 2, 5b expecting exit 6 with 2 ok) before committing hours of GPU time"

requirements-completed: [ENC-05, ENC-02]

coverage:
  - id: D1
    description: "ConvNeXtV2-T and Swin-T caches exist for every one of the 150 cohort slides on its pinned Phase 7 extraction (N/N aligned coverage, ENC-05)"
    requirement: "ENC-05"
    verification:
      - kind: integration
        ref: "experiments/prepare_features.py ... --verify-only --features-out data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json (exit 0; n_ok 150 of 150, n_missing 0, n_misaligned 0)"
        status: pass
      - kind: integration
        ref: "Task 3 verify command (n_ok == n_slides == 150, partitions {dev,test}, sidecar digest, failures.json == [], report greps 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Single GPU-lease overnight run completed with the user-approved D-43 parameters; failure report empty at close"
    requirement: "ENC-02"
    verification:
      - kind: integration
        ref: "Task 2 verify command on prepare_report.json (150 rows, all ok, 3 encoder ids) plus run exit 0 (Done: 150 ok, 0 failed in 11078.9 s)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Committed phase report sections give parameters, run record, failures table and storage with honesty labels and no identifiers"
    verification:
      - kind: other
        ref: "grep gates on docs/phase8-report.md: 0 internal ids, 0 TCGA barcodes"
        status: pass
    human_judgment: true
    rationale: "Whether the prose is an honest and adequate account of the run (for example the swap observation wording) is a reviewer judgment, not a test."

duration: "3h 15m (continuation agent; the full extraction itself was 3h 05m wall, 11078.9 s)"
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 03: Cohort multi-encoder extraction run Summary

**ConvNeXtV2-T and Swin-T features extracted for all 150 TCGA-NSCLC cohort slides under one GPU lease in a single 3.08 h attempt (4 workers, 150 ok, 0 failed), with torch-free N/N verification (exit 0) and an empty failures.json**

## Performance

- **Duration:** about 3h 15m for this continuation (the 5a run itself: 11078.9 s)
- **Started (continuation):** 2026-10-17T13:42Z
- **Completed:** 2026-10-17T17:00Z
- **Tasks:** 3 (Task 1 resolved by the user's reply, Tasks 2 and 3 executed)
- **Files modified:** 1 committed (`docs/phase8-report.md`); all run artifacts git-ignored

## Task 1: parameters and the user's decision (checkpoint:decision, blocking-human)

Parameters computed by the parameters one-liner on the committed `experiments/benchmarks/phase8_multi_encoder_tcga40x.json` (exit 0), recorded verbatim:

```json
{
  "num_workers": 4,
  "read_wait_share_w2": {
    "JPEG": 0.084,
    "J2K": 0.515
  },
  "memory_ok_w4": {
    "JPEG": true,
    "J2K": true
  },
  "rule": "D-43 (swap_used_delta_mib <= 0, F-05)",
  "projected_hours_dual": 3.23,
  "split_across_nights": false,
  "dual_patches_per_second": {
    "JPEG": 141.94,
    "J2K": 123.36
  }
}
```

User reply at the checkpoint, verbatim: "executor" (date 2026-10-17). This is the option "Approve; the executor runs it now in the background and reruns transient failures".

Precondition results shown to the user before approval: encoders convnextv2_tiny_in22k_imagenet (model.safetensors plus `LICENSE_ACCEPTED.json`, cc-by-nc-4.0, with weights_sha256), swin_tiny_in22k_imagenet and resnet50_trunc_imagenet present; 365 GB free disk (at least 20 GB needed, about 9.4 GB expected); `cohort_extractions_v1.json` and sidecar OK (150 slides: 120 dev, 30 test); `cv_split_v1.json` and sidecar OK; `selection_v1.csv` / `summary_v1.json` sha256 OK; `qc_final_v1.json` status complete (150 selected, 150 qc_pass, 150 verified, 0 unreviewed, 0 pending replacements); no GPU lease holder, no GPU compute processes, Ollama had no models loaded, GPU 414 MiB of 4096 MiB used.

Observation (recorded, not a blocker): `qc_final_v1.json` has no `.sha256` sidecar in the QC directory. The user saw this note before approving; the extraction CLI does not read the file and never refused on it.

## Accomplishments

- Smoke on real data first: 5a `--limit 2` exit 0 (2 ok, 72.0 s), 5b against a throw-away registry exit 6 with exactly 2 ok, 148 missing, 0 misaligned.
- Full 5a run, branch "executor": 150 ok, 0 failed, 11078.9 s (3.08 h) in one attempt; lease acquired with 0.0 s wait and held 11078.771 s; 1,526,741 patches encoded on 148 slides (the 2 smoke slides were cache hits; ResNet-50 hit for all 150), overall 137.81 patches/s. Wall time was 4.7 % below the 3.23 h benchmark projection.
- 5b verify: exit 0, `n_ok` 150 of `n_slides` 150, `n_missing` 0, `n_misaligned` 0, dev and test partitions present, `.sha256` sidecar equals the file digest, `failures.json` is `[]`.
- Phase report: parameters with memory evidence, run record, D-49 memory aggregate labelled process tree vs main process, empty failures table, storage per encoder (new caches 9.79 GB decimal, about 4 % above the 9.4 GB estimate).
- Branch statement (D-43 closure rule): no slide failed after the run, so ENC-05 is not BLOCKED and no escalation or skip occurred.

## Task Commits

1. **Task 1: [USER] Approve the cohort extraction run** - no commit (checkpoint:decision resolved by the user's reply "executor"; recorded above)
2. **Task 2: Cohort run end to end (tracer)** - `8af9044` (docs: cohort parameters, smoke result, run outcome in `docs/phase8-report.md`)
3. **Task 3: Verify N/N, empty failures.json, record the run** - `be37b62` (docs: "cohort multi-encoder extraction run and N/N coverage (REAL-VERIFIED)")

**Plan metadata:** committed with this SUMMARY (docs: complete plan).

Tracer feedback gate: the Task 2 tracer's automated verify (150 rows all ok, 3 encoder ids, report git-ignored) passed after the run and again as part of the Task 3 checks; per the user's standing Phase 8 decision tracer feedback gates are pre-approved when the automated verify passes, so execution continued without a return to the orchestrator.

## Files Created/Modified

- `docs/phase8-report.md` - filled "Cohort parameters", "Cohort extraction run", "Failures during the run and their resolution" and "Storage"; no ids, no barcodes (grep gates 0 and 0).
- Git-ignored, not committed: dual caches under `data/processed/`; `experiments/runs/features_tcga_nsclc_v1/{prepare_report.json (sha256 77b56f2e...43d5bd), verify_report.json (0399a272...862e), failures.json (37517e5f...b570), run_attempt1.log, verify5b.log, run_manifest.json}`; `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (+ `.sha256`, digest 487507e6...4521d); smoke files under `experiments/runs/features_tcga_nsclc_v1_smoke/`. `git status --porcelain data/ experiments/runs/` is empty.

## Failures during the run and their resolution

None. First attempt: 150 ok, 0 failed. No rerun, no `gpu_busy` (exit 5), no OOM, no non-finite embeddings (`--precision fp32` path unused), no `manifest_mismatch`/`manifest_missing`, no disk problem. Reruns: 0.

## Decisions Made

- Ran the full extraction as the executor in the detached background (PID 277890, git-ignored log `experiments/runs/features_tcga_nsclc_v1/run_attempt1.log`) and polled it with tail checks until it finished; the command was the plan's 5a with `--num-workers 4 --gpu-lease on`, repeating the Phase 7 patch flags exactly including `--min-patches 50`.
- Reported the +8.4 MiB `swap_used_delta_mib` honestly in the phase report as an observation instead of a pass (see below).

## Deviations from Plan

None - plan executed exactly as written.

Observation worth a reviewer's eye (not a deviation, nothing changed because of it): `memory.swap_used_delta_mib` for the whole run was +8.4 MiB, while the D-43 swap criterion (`<= 0`) is the gate that chose 4 workers on the benchmark. At the start the host swap area was already about full (about 4.0 of 4.0 GiB, held by other processes) and the counter is system-wide, so the cause is not attributed (UNVERIFIED). Available memory minimum 4308.2 MiB (limit 1024) and tree PSS peak 1924.3 MiB (limit 3584) held with margin and no slide failed.

## Issues Encountered

None. Note for the record: `qc_final_v1.json` lacks a `.sha256` sidecar (observation above).

## Authentication Gates

None.

## Known Stubs

None. No placeholder or empty-value code was added; the only file changed is a report document and its "Filled by plan 08-03" placeholders are now replaced (grep confirms none remain).

## Threat Flags

None. No new endpoint, auth path, file-access pattern or schema was introduced. Threat register status: T-08-63 mitigated (separate torch-free verify, N/N and empty failures.json required); T-08-64 mitigated (failures table without slide_id, logical refs only, grep gates 0); T-08-65 mitigated (test features extracted label-free, no labels read, no metrics, test lock untouched); T-08-66 mitigated (memory-gated workers, single lease, 365 GB free).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- ENC-05 (R) and ENC-02 (R at cohort scale) evidence exists: `cohort_features_v1.json` N/N with sidecar; Phase 9 plan 09-03 can read it.
- 08-17 (precision decision, report closure) and 08-18 can proceed; the "Precision decision" section of the report is still theirs.
- Open follow-up for the user (not blocking): the QC final file has no sha256 sidecar; the system swap area was already near full before the run.

## Self-Check: PASSED

- `docs/phase8-report.md`, the git-ignored `prepare_report.json`, `verify_report.json`, `failures.json` and `cohort_features_v1.json` (+ sidecar) exist on disk.
- Commits `8af9044` and `be37b62` exist in `git log`.
- Task 3 verify command exits 0; report greps are 0 and 0; `git check-ignore` confirms the run and registry files are ignored.
