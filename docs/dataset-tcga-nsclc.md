# TCGA-NSCLC cohort (LUAD vs LUSC): dataset runbook

> **Scope.** The single runbook for the TCGA-NSCLC cohort of milestone v1.0: what the cohort is, every exclusion
> reason, the exact commands to build, download and check it, the magnification policy that was applied, the
> measured download throughput with its honesty level, the operating rules, the signed-off annotation and
> institution reconciliation, and the acknowledgement text. The document carries counts and category names only:
> no TCGA barcode, GDC UUID or slide file name appears in it (D-57); layouts use placeholders such as
> `<gdc_file_id>` and `<file_name>`, and patients are referred to by counts or `patient_key`.

## Overview and honesty level

**Cohort tooling: IMPLEMENTED + SYNTHETIC-TESTED; cohort acquisition REAL-VERIFIED (150 of 150 slides downloaded,
MD5-verified and QC-complete). No classification performance exists yet.** This cohort is data
only: nothing in this document, in the committed task config or in any checksum says how well any model separates
LUAD from LUSC. The requirement DATA-06 (acknowledgement, redaction, citation) is **Partial** at the end of Phase 6:
the README, this runbook and the generated task config carry the exact texts, while the "About data" screen is owned
by Phase 10 and the PDF footer and provenance appendix by Phase 15.

Where each step stands (levels as in `docs/TODO.md`: I implemented, S tested on synthetic GDC fixtures, R verified on
the real data):

| Step | CLI | State |
|---|---|---|
| Freeze GDC metadata (release 46.0) | `build_selection.py freeze` | done on the real GDC, no release drift (R) |
| Eligible-patient frame | `build_selection.py frame` | done, 792 rows (R) |
| Remote header probe | `probe_headers.py run` / `finalize` | done, 792 of 792 slides probed ok (R) |
| Draw the cohort | `build_selection.py draw` | done, 75 LUAD + 75 LUSC, verified byte for byte (R) |
| Pilot download (2 slides) | `download.py fetch --limit 2` | done, 2 of 2 verified, throughput measured (R, plan 06-21) |
| Full download | `download.py fetch` | done, 150 of 150 verified against the frozen MD5 (R, plan 06-21) |
| Quarantine of unselected slides | `download.py prune --apply` | done, moves only; `slides/` holds exactly the 150 selected slides (R) |
| Slide QC, blinded manual review, replacements | `qc_slides.py`, `build_selection.py draw --qc-failures` | done, 150 of 150 QC-passed after one manual-review failure was replaced from the reserve (R, plans 06-21, 06-22) |
| Final verification | `qc_slides.py finalize`, `build_selection.py verify` | done, `qc_final_v1.json` status `complete` (unreviewed 0, pending replacements 0), `verify` exit 0 (R, plan 06-22) |
| Phase 7 preparation of the final 150 slides | `experiments/prepare_features.py` | done, 150 ok, 0 failed, so no failure was reported back to the cohort (R, plan 07-01) |

Final state (plan 06-22): 150 selected, 150 downloaded and verified, 150 QC-passed, `qc_final_v1.json` complete. The
cohort id is `dataset.cohort_id` in the committed task YAML `experiments/configs/tcga_nsclc_luad_lusc.yaml` (read it
from there; this document does not copy it, because a replacement changes it). The Phase 7 runbook that trains on this
cohort is `experiments/README.md`, section "TCGA-NSCLC V0 runbook (Phase 7)".

## Cohort definition and label rule

- **Population.** Open-access diagnostic slide images (`data_type` Slide Image, `experimental_strategy` Diagnostic
  Slide, format SVS) of the GDC projects TCGA-LUAD and TCGA-LUSC, frozen from GDC Data Release 46.0 (see the next
  section for the release facts). The committed task config
  `experiments/configs/tcga_nsclc_luad_lusc.yaml` records the exact GDC filters.
- **Label rule (D-09).** The class comes from GDC metadata only: `class_label = LUAD` for project TCGA-LUAD and `LUSC`
  for project TCGA-LUSC (`label_mapping` LUAD 0, LUSC 1). It is cross-checked against the one diagnosis with
  `diagnosis_is_primary_disease` true, whose ICD-O-3 morphology must be on the per-class allowlist
  (`tcga_nsclc.MORPHOLOGY_ALLOWLIST`). It is never derived from file names, folder names or image content, and nothing
  is parsed from a file name beyond a consistency check.
- **Unit.** One diagnostic FFPE slide per patient (D-12): among a patient's surviving DX slides the lowest DX index is
  kept, ties go to the smallest file name; the others are `X_EXTRA_SLIDE`. `grouping` is `patient`.
- **Sites.** A site is an institution (tissue source site name after the normalisation in D-14); the site column is
  `site_id`. A site enters the frame only if it has an eligible patient of each class (`X_SITE_SINGLE_CLASS`
  otherwise), so a site-disjoint test split can hold both classes.
- **Draw (D-21, D-22).** Seeded by SHA-256 hash ranks (seed 1337, never `random`, so the output does not depend on the
  Python version or on `PYTHONHASHSEED`). The draw unit is a (site, magnification) pair under the `balance` policy,
  so LUAD equals LUSC inside every site and magnification. The per-site per-class cap is 3 and a top-up pass adds one
  pair per site with spare capacity until the target is met. Two reserve patients per stratum are kept for
  replacements (D-23).
- **Test and folds (D-24, D-25).** The test set is whole institutions (never a patient-level split): 15 LUAD + 15
  LUSC. The development part carries a `fold` column that is CV repeat 0 only (5 folds, whole sites per fold);
  Phase 7 generates repeats 1 and 2 itself.
- **The real v1 draw (06-18) and its one replacement (06-22).** 150 patients (75 LUAD + 75 LUSC, 75 pairs) at 28
  sites. Per-site pair counts run from 1 to 4 (International Genomics Consortium has 4 by design: the cap bounds the
  initial allocation and the top-up pass adds one pair). Partitions (LUAD / LUSC): train 48 / 48, val 12 / 12, test
  15 / 15 (development 60 / 60). Folds 0 to 4 each hold 12 / 12 (24 patients) on 4, 4, 5, 5 and 5 sites. The test set
  is 5 whole institutions: Asterand, Fox Chase Cancer Center, Johns Hopkins, Ontario Institute for Cancer Research and
  Thoraxklinik at University Hospital Heidelberg. LUAD equals LUSC at 28 of 28 sites. The draw warned that 25
  (unit, class) reserve slots are empty (fewer spare patients than requested), so some failed slides could not be
  replaced inside their own site and magnification unit; the replacement rule then drops a partner (`X_BALANCE_DROP`).
  The blinded manual review failed one slide (heavy pen marks over the tissue); `draw --qc-failures` replaced it by the
  next unused reserve patient of the same site, magnification and class (one reserve slot used, no partner dropped),
  which changed the cohort id and the checksums, and the final cohort was re-verified. After the replacement the
  reserve holds 43 LUAD / 43 LUSC and the selected bytes are 122,377,446,765 (about 122.38 GB; the first draw had
  122,241,299,697, and the planning estimate was about 127 GB). The partitions, the folds and the five test
  institutions did not change.

## Reason codes

Every excluded file gets exactly one row in `manifest/exclusions_v1.csv`. `reason_code` is the first failing rule in the
table order; `detail` lists every failing code. The enum is `tcga_nsclc.Reason` (D-10). Stages run metadata, header,
frame, qc, balance.

| Stage | Code | Rule |
|---|---|---|
| metadata | `X_UNSAFE_NAME` | the GDC file id or file name fails the path-safety check (D-13a); they would become path components |
| metadata | `X_META_INCOMPLETE` | not exactly one case, sample, portion or slide resolved for the file; not exactly one primary diagnosis; missing site name; patient and file-name inconsistency; missing md5 or integer size |
| metadata | `X_SAMPLE_TYPE` | sample type is not Primary Tumor, or the barcode sample code is not 01 |
| metadata | `X_NOT_DX` | the slide is not a `-DX<n>` slide, or the preservation is not FFPE |
| metadata | `X_MORPH` | morphology not allowlisted for the class, mixed morphologies, non-NSCLC, or Not Reported |
| metadata | `X_METASTASIS_MIMIC` | morphology 8490/3 or 8310/3 in a LUAD case (a metastasis mimic); on by default, `--keep-metastasis-mimic` disables; in a LUSC case the same morphology is `X_MORPH` |
| metadata | `X_ANNOT` | the patient holds an excluding annotation (D-11, table below) |
| metadata | `X_EXTRA_SLIDE` | not the patient's chosen DX slide (D-12) |
| header | `X_QC_HEADER` | the remote header probe failed after its retries, or the description is unparseable |
| header, qc | `X_QC_NO_MPP` | no microns-per-pixel value (header stage, and again for the OpenSlide properties at QC) |
| header, qc | `X_QC_MPP_RANGE` | MPP outside [0.20, 0.30] (40x) and [0.45, 0.55] (20x); at QC also an MPP the Phase 4 tolerance rejects (see the gap note in the magnification section) |
| header | `X_MAG20` | the slide is 20x while the `40x_only` policy is applied |
| frame | `X_SITE_SINGLE_CLASS` | the institution has no balanced pair (no eligible patient of one class) |
| qc | `X_QC_UNAVAILABLE` | the GDC answers 404 or 410 for the file |
| qc | `X_QC_MD5` | md5 mismatch after the downloader's full restarts |
| qc | `X_QC_OPEN` | OpenSlide cannot open the file |
| qc | `X_QC_MAG_MISMATCH` | the OpenSlide magnification class differs from the header class |
| qc | `X_QC_TISSUE` | fewer than 50 estimated tissue patches |
| qc | `X_QC_GRID_CAP` | the Phase 4 patch-grid candidate cap or accepted-patch cap was reached |
| qc | `X_QC_MANUAL` | the blinded reviewer marked the slide fail |
| balance | `X_BALANCE_DROP` | a partner was dropped because the stratum's reserve ran out (D-47) |

Two things are not file codes: an unknown GDC annotation category stops the builder with
`E_UNKNOWN_ANNOTATION_CATEGORY` (fail closed, D-11), and a metadata drift during a download is the integrity error
`E_METADATA_DRIFT` (the stale part is deleted; it carries no `X_QC_*` code).

## Layout on disk

Everything lives under `data/raw/tcga_nsclc/` (git-ignored; `data/staging/` is not used):

```
data/raw/tcga_nsclc/
  metadata/     frozen GDC snapshot + freeze_v1.json (sha256 of every file)
  manifest/     frame_v1.csv, selection_v1.csv, reserve_v1.csv, exclusions_v1.csv, replacements_v1.csv, summary_v1.json
  labels/       tcga_nsclc_luad_lusc_v1.csv  (the label CSV; holds barcodes and file names)
  qc/           headers.jsonl (working log), headers_v1.jsonl, header_summary_v1.json, slides_qc.csv, qc_failures.csv,
                qc_final_v1.json, confounders_v1.{json,md}, contact_sheet_pNN.png + index, manual_review.csv
  slides/       <gdc_file_id>/<file_name> + .verified.json sidecar (+ <file_name>.part while downloading)
  quarantine/   <gdc_file_id>/<file_name>.quarantined + quarantine.json   (written by prune)
  _logs/        download events, failures CSV, download_status.json
```

Only two generated files cross into git: `experiments/configs/tcga_nsclc_luad_lusc.yaml` and
`experiments/datasets/tcga_nsclc/SHA256SUMS.v1` (identifier-free). The YAML is ASCII-only, starts with the comment
"GENERATED by build_selection.py - do not edit" and is regenerated by every `draw`.

## Commands

All four CLIs live in `experiments/datasets/tcga_nsclc/`. Use the backend venv (`PY="$REPO/src/backend/.venv/bin/python"`,
`REPO="$(git rev-parse --show-toplevel)"`; quote both, the repository path may contain spaces). The data directory is
`--data-dir`, else `$WSI_DATA_DIR`, else `<repo>/data/raw`; every path flag and `$WSI_DATA_DIR` must be absolute and
paths never come from the working directory. The cohort root is always `<data_dir>/tcga_nsclc`. Each command prints
one identifier-free JSON object on stdout (counts and absolute directories); a failure prints
`{"error": <code>, "message": ...}` on stderr. Everything after the freeze is offline except `probe_headers.py run`
and `download.py fetch`.

Every step is done for the real cohort (steps 1 to 5 in plans 06-16 and 06-18, steps 6 to 14 in plans 06-21 and 06-22).
The list stays as the procedure for a rerun and for another cohort; on the final cohort nothing needs to be run again.

1. **Freeze the metadata** (network, about 3 MB; once). Refuses a data release other than the expected one unless you
   pass `--accept-release`; refuses to overwrite a snapshot without `--force`.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" freeze \
     [--expect-release 46.0] [--accept-release <release>] [--force] [--gdc-url URL] [--timeout S] [--retries N]
   ```
2. **Build the frame** (offline, from the frozen metadata). Writes `manifest/frame_v1.csv` and prints the institution
   and annotation-category tables; `--keep-metastasis-mimic` keeps the mimic morphologies.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" frame [--keep-metastasis-mimic]
   ```
3. **Probe the headers** (network: at most 4 Range reads and 64 KiB per slide, retried per request). Resumable; slides
   that ended in an error are probed again only with `--retry-errors`.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/probe_headers.py" run [--concurrency 1-4] [--limit N] [--retry-errors] [--retries N]
   ```
4. **Finalize the headers.** Reduces the working log to `qc/headers_v1.jsonl` and `qc/header_summary_v1.json`;
   refuses with `E_HEADERS_MISSING` while a frame row has no record.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/probe_headers.py" finalize
   ```
5. **Draw, dry run first, then for real.** The dry run prints the outcome of `balance`, `40x_only` and `auto` and writes
   nothing; the real draw writes every manifest, the label CSV, the task YAML and the checksum files in one pass.
   The v1 cohort was drawn with exactly `--cohort-size 150 --mag-policy auto`.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" draw --dry-run --cohort-size 150 --mag-policy auto
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" draw --cohort-size 150 --mag-policy auto
   ```
   Other flags: `--cohort-size {150,100}`, `--mag-policy {auto,balance,40x_only}`, `--keep-metastasis-mimic`,
   `--min-tissue-patches N` (QC tissue minimum recorded in the configuration, default 50, keep it),
   `--qc-failures` (step 11). **Do not redraw any more**: a redraw selects different slides, and Phase 7 has pinned this
   cohort (the dataset and label shas in the extraction registry, the frozen protocol and the frozen CV split), so a
   redraw invalidates all of them.
6. **Verify** (offline). Re-renders everything in memory from the frozen metadata, the headers, the recorded
   configuration and, when the summary records one, `qc/qc_failures.csv`; byte-compares every output with the files on
   disk and the checksum files. Exit 3 `E_NOT_REPRODUCIBLE` on any difference.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" verify
   ```
7. **Pilot download** (network, about 1.5 GB, plan 06-21). `--dry-run` writes nothing and prints counts and `slide_id`
   values only: `planned` (the number of slides to fetch), `planned_slide_ids` (their sorted `slide_id` list) and
   `planned_bytes`; it never prints a GDC file id.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" fetch --dry-run
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" fetch --limit 2
   ```
8. **Full download** (network, resumable, see Throughput). Run it under `tmux` or `nohup`; interrupt whenever you like:
   the next run resumes the `.part` files, a verified slide is never fetched again and a third run sends no data
   request at all.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" fetch --concurrency 2
   ```
   Other flags: `--concurrency 1-4` (default 2), `--limit N`, `--only <gdc_file_id> ...`, `--reverify`, `--max-retries N`
   (default 5), `--free-margin F` (default 0.10), `--selection PATH`. This is a command-line tool only: it never runs
   inside the API or at application start. When a fetch run finishes, restart the backend so its registry lists the new
   slides.
9. **Status** (offline). Counts verified, partial, missing and failed slides, the bytes done and left, the measured rates
   (including the aggregate across streams) and `eta_h`; writes `_logs/download_status.json`.
   ```bash
   "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" status
   ```
10. **QC run, then the blinded manual review.** `run` QCs every selected slide that is verified on disk and writes
    `qc/slides_qc.csv`, the confounder tables and `qc/qc_failures.csv` (automatic, manual, download and external
    failures merged over the whole record history). `--contact-sheet` renders the blinded pages and creates the
    human-owned `qc/manual_review.csv` template. Fill its `decision` column (`pass` or `fail`) for every slide by
    looking at the pages; the tools never edit that file.
    ```bash
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/qc_slides.py" run --contact-sheet [--workers N] [--only-new] [--rehash]
    ```
11. **Report failures and replace** (the loop of D-48). `add-failure` appends one validated row to
    `qc/external_failures.csv` (below). Re-drawing with `--qc-failures` replaces each failed patient by the next unused
    reserve patient of the same site, magnification and class; then fetch and QC the newcomers.
    ```bash
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/qc_slides.py" add-failure \
      --patient-key <pat_key> --prepare-code <code> --source prepare [--detail TEXT]
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/build_selection.py" draw --cohort-size 150 --mag-policy auto \
      --qc-failures qc/qc_failures.csv
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" fetch
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/qc_slides.py" run --only-new
    ```
    `--qc-failures` accepts only `qc/qc_failures.csv` (relative to the cohort root, or its absolute path). The loop is:
    fetch, qc run, draw `--qc-failures`, fetch, qc run `--only-new`, and so on until nothing new fails.
12. **Prune, dry run first.** Moves slide directories that are not in the current selection to `quarantine/`; a dry run
    unless `--apply`. It prints `planned` and `moved` as integer counts, no GDC file ids; the per-directory record
    (which directory moved where) stays only in the git-ignored `quarantine/quarantine.json`. Nothing is ever deleted. After `--apply`, restart the backend so its registry drops the pruned
    slides. See the warning below about the two Phase 4 spike slides.
    ```bash
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" prune
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/download.py" prune --apply
    ```
13. **Finalize the QC.** Writes `qc/qc_final_v1.json` (`status`, `selected`, `qc_pass`, `pending_replacements`,
    `unreviewed`). `complete` needs every selected slide verified on disk and QC-passed (and not reported as failed), no
    unreviewed slide and no replacement left undownloaded; the command exits 0 only then and 1 otherwise.
    ```bash
    "$PY" "$REPO/experiments/datasets/tcga_nsclc/qc_slides.py" finalize
    ```
14. **Verify again** (step 6), so the checksum files match the post-replacement outputs.

Exit codes follow the one table shared by every CLI (`docs/DEV_GUIDE.md`); the Phase 6 CLIs never use 4 to 8.

| Code | Meaning | Examples |
|---|---|---|
| 0 | ok | |
| 1 | partial or transient failure; rerunning resumes | `E_GDC_UNAVAILABLE`, `E_NETWORK`, `E_RANGE_UNSUPPORTED`, `E_MD5_MISMATCH` (per file); QC or finalize not yet complete |
| 2 | usage, config or preflight | argparse errors, `E_SYNTHETIC_GUARD`, `E_NONCANONICAL_LAYOUT`, `E_RELEASE_MISMATCH` (pass `--accept-release`), `E_DISK_SPACE`, `E_NOT_REPLACEABLE`, `E_HEADERS_MISSING`, `E_UNKNOWN_ANNOTATION_CATEGORY`, `E_FRAME_TOO_SMALL`, `E_TEST_UNREACHABLE`, a relative `WSI_DATA_DIR` |
| 3 | integrity | `E_METADATA_TAMPERED`, `E_METADATA_INCONSISTENT`, `E_METADATA_DRIFT`, `E_INVARIANT`, `E_UNSAFE_PATH`, `E_NOT_REPRODUCIBLE` |

## Magnification policy

- **Rule (D-19).** `draw --mag-policy {auto,balance,40x_only}`, default `auto`. `balance` makes the draw unit a (site,
  magnification) pair, so LUAD equals LUSC inside every site and magnification. `40x_only` gives 20x candidates
  `X_MAG20` before pairing. `auto` runs the draw under `balance` and applies it unless it raises `E_FRAME_TOO_SMALL`,
  `E_TEST_UNREACHABLE` or an invariant error; only then does it fall back to `40x_only`. There is no pair-count
  threshold: an earlier draft's "at least 5 balanced 20x pairs" rule was never ratified and was dropped.
  Magnification is classified from the header MPP: [0.20, 0.30] is 40x and [0.45, 0.55] is 20x; the application's
  Phase 4 tolerance is still needed to run inference on 20x slides.
- **Applied (06-18).** The user chose `--mag-policy auto` and it resolved to **`balance`** (`balance_feasible` true,
  `fallback_reason` null). The header probe covered 792 of 792 frame slides (no error). The frame by magnification
  class is 40x: 397 LUAD / 329 LUSC; 20x: 19 LUAD / 38 LUSC; 9 LUAD slides without an MPP value were already excluded
  as `X_QC_NO_MPP`. The draw holds 4 pairs at 20x (`pairs_20x` 4). The simulated alternative `40x_only` would also have
  reached a 15 + 15 test set but loses both OICR sites (26 sites instead of 28). The policy block (requested, applied,
  feasible, reason, the frame class counts, the header checksum and the rule text) is in the YAML and in
  `manifest/summary_v1.json`.
- **MPP gap 0.53 to 0.55 (known, not hit).** The header rule accepts a 20x MPP up to 0.55, but the Phase 4 tolerance
  accepts a slide only up to the target MPP divided by (1 - 0.05), i.e. 0.5263. A slide at 0.53 to 0.55 passes the header
  stage and then fails QC as `X_QC_MPP_RANGE` with detail `mpp_tolerance` (pinned by a synthetic test at MPP 0.54). No
  DR46 slide is known in that gap; the observed 20x values sit near 0.50.

## Throughput, disk and time

- **Phase 4 measurement (REAL-VERIFIED, one host, one session, decimal MB per second).** The spike downloaded two role
  slides from the GDC with the direct API: role A (J2K) 0.512 MB/s overall and role B (JPEG, 40x) 1.402 MB/s overall
  (`experiments/benchmarks/gdc_download.json`). Resume (HTTP 206) and MD5 verification were confirmed.
- **ETA that implies.** The selected bytes are 122,241,299,697 (about 122.24 GB). Single stream: about 24 h at 1.402 MB/s
  and about 66 h at 0.512 MB/s, i.e. roughly 24 to 66 hours (1 to 3 days); the planning estimate of 127 GB gave 25 to
  69 h. Run it in `tmux` or `nohup`; it is resumable.
- **Honesty level of the assumption.** How throughput scales with 2 to 4 parallel streams (assumption A1) was measured
  at 2 streams only, by the pilot below (REAL-VERIFIED for 2 streams on one host in one session). The rate at 3 or 4
  streams is still an extrapolation. `download.py status` keeps reporting the real aggregate rate and `eta_h` during
  the full run. The GDC allows 250 connections per IP; the tool caps itself at 4 streams.

### Pilot measurement (REAL-VERIFIED, 2026-10-15)

`download.py fetch --limit 2 --concurrency 2` fetched the first two selected slides from the GDC (release 46.0) and exited
0 on the first run with 2 verified and 0 failed. Both sidecars (`.verified.json`) carry an md5 and a size equal to the
frozen manifest. Decimal MB per second, one host, one session:

| Quantity | Pilot slide 1 | Pilot slide 2 | Pair |
|---|---|---|---|
| Size | 313,852,628 B | 492,001,142 B | 805,853,770 B (about 0.81 GB) |
| Elapsed | 188.5 s | 284.9 s | about 285 s wall clock (both streams overlapped) |
| Per-file rate (`mb_s` in the `verified` events) | 1.665 MB/s | 1.727 MB/s | mean 1.696 MB/s |
| Aggregate rate (`aggregate_mb_s`) | | | 2.828 MB/s |

- **Remaining.** `download.py status` after the pilot: 2 of 150 verified, 148 missing, 0 partial, 0 failed;
  `bytes_remaining` 121,435,445,927 B (about 121.44 GB) and `eta_h` 11.93 at the pilot's aggregate rate. The pilot
  therefore ran well below the 24 to 66 h single-stream estimate above.
- **Comparison with Phase 4.** The per-file rates of 1.665 and 1.727 MB/s are above Phase 4's 0.512 MB/s (role A, J2K)
  and 1.402 MB/s (role B, JPEG, 40x). Two streams delivered 2.828 MB/s, about 1.7 times one stream, so the scaling at 2
  streams was close to linear. This is two slides on one afternoon; rates vary with GDC load and with the time of day,
  so treat `eta_h` as an estimate and expect `--concurrency 3` to be faster but not exactly 1.5 times faster.
- **Slides already on disk.** The two Phase 4 spike slides that were in `slides/` are in no selection, so the downloader
  neither adopted nor re-fetched them; an already-verified slide that is selected is adopted or skipped rather than
  downloaded again. They stay in place until `prune --apply` quarantines them after the full download.
- **Full download (REAL-VERIFIED, plan 06-21).** The user-run `download.py fetch` at `--concurrency 3` ended with 150 of 150
  slides verified (122,241,299,697 B for the first draw; the one replacement slide, 668,605,473 B, was fetched later by
  the 06-22 loop), 0 missing, 0 partial, 0 failed. The measured aggregate rate was 4.185 MB/s and the mean per-file rate
  1.552 MB/s (decimal MB per second, one host), above the pilot's 2.828 MB/s at 2 streams. Every `.verified.json` md5
  equals the frozen selection md5 for 150 of 150 slides.
- **Disk.** The disk guard requires the missing bytes plus a 10 percent margin before the run and before each file:
  about 134.5 GB free for the full set (122.24 GB x 1.10), more for replacements and for quarantined slides, and it
  exits 2 `E_DISK_SPACE` otherwise. The guard counts only this cohort; check the volume yourself.

## Test set and confidence-interval widths

The test set is 15 LUAD + 15 LUSC (n = 30) on 5 whole institutions, evaluated once. With 30 test patients the 95 percent
intervals are wide (DATASET section 7.2): the Wilson half-width of the accuracy is +/- 11.1 percentage points at an
accuracy of 0.90, 12.7 at 0.85 and 13.9 at 0.80; the Hanley-McNeil half-width of the AUC for balanced classes is
+/- 0.083 at an AUC of 0.95, 0.117 at 0.90 and 0.142 at 0.85. The one-time test is a sanity check, not a ranking tool:
ablation gaps of a point or two of accuracy are far below what 150 patients can detect, and any comparison should use
pooled out-of-fold predictions (N = 120) with bootstrap intervals and say that it is underpowered.

## Operations notes

- **Restart the backend after downloads and after prune.** The slide registry caches its listing keyed on the top-level
  data directory's modification time, so a running backend keeps a stale listing until it restarts. The registry
  discovers only `.svs`, `.tif` and `.tiff` files, so a `.part` file or a `.quarantined` file is invisible to the app.
  Live refresh is tracked in `docs/TODO.md`.
- **`WSI_DATA_DIR`.** Leave it unset (the default is `<repo>/data/raw`) or set it to that absolute path. A relative value
  is refused (exit 2). The canonical task YAML and checksum file are written only for the canonical layout; synthetic
  cohorts are refused there (`E_SYNTHETIC_GUARD`).
- **Prune and the Phase 4 spike slides.** The two real slide directories from the Phase 4 spike were in no selection, so
  `download.py prune --apply` moved them to `quarantine/` (moved, never deleted) in plan 06-21, and the one slide replaced
  in plan 06-22 followed. `slides/` now holds exactly the 150 selected slides and `quarantine/` three. For any later prune
  run it without `--apply` first, read the planned count and decide.
- **Restoring a quarantined slide** is manual: rename `<file_name>.quarantined` back to `<file_name>` and move the directory
  `quarantine/<gdc_file_id>/` back below `slides/`, then restart the backend. Prune only moves directories whose name is a
  GDC file id and that are not symlinks, and it validates every move before performing any.
- **Failure intake from Phase 7 (D-46, D-58).** Phase 7 reports a slide-property failure with
  `qc_slides.py add-failure --patient-key <pat_key> --prepare-code <code> --source prepare` (or `--slide-id` or
  `--gdc-file-id`). `--patient-key` is the opaque `pat_` key Phase 7 outputs carry; zero or several matches exit 2 and
  nothing is written. The prepare codes map as follows: `slide_unreadable` to `X_QC_OPEN`, `no_mpp` to `X_QC_NO_MPP`,
  `mpp_out_of_tolerance` to `X_QC_MPP_RANGE`, `candidate_cap_reached` to `X_QC_GRID_CAP`, `too_few_patches` to
  `X_QC_TISSUE`. Engineering failures (`slide_id_mismatch`, `cuda_out_of_memory`, `feature_cache_error`,
  `internal_error`, `manifest_error`) and `slide_missing` are refused with `E_NOT_REPLACEABLE`: fix and rerun, or run
  `download.py fetch`, never replace. `qc/manual_review.csv` is human-owned: no tool and no phase appends to it. The Phase 7 full preparation of the final
  150 slides reported 150 ok and 0 failed, so no intake was needed.
- **Privacy (D-57).** TCGA barcodes, GDC UUIDs and slide file names exist only under `data/raw/tcga_nsclc/` (the label CSV,
  the manifests, `qc/headers*.jsonl` whose records keep `gdc_file_id`, the QC and log files, the slide and quarantine
  directories) and in memory. CLI output, the committed YAML and checksums, docs and API bodies use counts, `slide_id`
  and `patient_key`; the API redacts barcode-bearing display names.
- **`file_size_bytes` in `/api/slides` is a quasi-identifier.** A slide's byte size could be matched against the public
  GDC metadata to find which TCGA file it is. This is accepted for the course use and documented here; removing or
  coarsening the field is tracked in `docs/TODO.md`.
- **No GPU, no installs, no weights** are needed by any step of this runbook; the only network users are
  `freeze`, `probe_headers.py run` and `download.py fetch`, against the public GDC (`WSI_GDC_API_URL` or `--gdc-url`
  changes the base URL).

## Frozen release and expected vs actual counts

The metadata was frozen from the live GDC API with `build_selection.py freeze` and the frame was rebuilt offline
with `build_selection.py frame` (D-06, D-07, D-13). Everything below is read from
`data/raw/tcga_nsclc/metadata/freeze_v1.json`, the frame output and `manifest/frame_v1.csv` (all git-ignored).

| Item | Value |
|---|---|
| GDC data release | 46.0 (DR46), the release the plan expected; no `--accept-release` was needed and there is no release drift |
| GDC API tag / release date | 8.5.0 / 2026-08-10 |
| dbGaP accession | phs000178 |
| Retrieved at | 2026-10-14T11:41:06Z |
| Frozen metadata | 1,053 files, 956 cases, 626 annotations, 2 projects (TCGA-LUAD, TCGA-LUSC), 1,053 manifest rows |
| Integrity | `freeze_v1.json` records a sha256 for every metadata file; `load_frozen_metadata` re-verifies them and succeeds |

Counts are files unless the unit says "patients". The expectation column is the RESEARCH simulation of the D-09 to D-13
rules on the live DR46 metadata ("Verified DR46 expectations").

| Quantity | RESEARCH expectation | Actual | Difference and explanation |
|---|---|---|---|
| Pool | 1,053 files / 956 patients | 1,053 files / 956 patients | none |
| `X_SAMPLE_TYPE` | 1 file | 1 file (1 patient) | none |
| `X_METASTASIS_MIMIC` | 6 files (3 patients) | 6 files (3 patients) | none; the frame is built with the mimic exclusion on (the default) |
| `X_ANNOT` | 47 patients | 47 patients (59 files) | none; the 59 files belong to those 47 patients (a patient can hold more than one DX slide) |
| `X_EXTRA_SLIDE` | 81 files | 81 files (27 patients) | none; extra DX slides of kept patients, the chosen slide per patient is deterministic (D-12) |
| Eligible patients before the site filter | 906 (453 LUAD / 453 LUSC) | 906 (453 LUAD / 453 LUSC) | none |
| Institutions | 39 total, 28 dual-class | 39 total, 28 dual-class | none; 42 raw names resolve to 39 sites (see the institution section below) |
| `X_SITE_SINGLE_CLASS` | not listed separately | 114 patients at 11 single-class institutions | the difference 906 - 114 gives the frame; these are sites with eligible patients of only one class, which cannot sit on both sides of a site-disjoint test split (D-13) |
| Frame rows | 792 (425 LUAD / 367 LUSC) | 792 (425 LUAD / 367 LUSC) | none; the 794/427 figure quoted in CONTEXT is the pre-mimic number |

Exclusion accounting (frame stage): 1,053 files - 261 excluded files (`X_SAMPLE_TYPE` 1, `X_METASTASIS_MIMIC` 6,
`X_ANNOT` 59, `X_EXTRA_SLIDE` 81, `X_SITE_SINGLE_CLASS` 114) = 792 frame rows, one per patient.

Every actual count equals the RESEARCH expectation, so no explanation of a difference is needed and no code was
changed by this reconciliation.

## Annotation and institution reconciliation

### Annotation categories (D-11)

Rules (`wsi_ai.datasets.tcga_nsclc`: `ANNOTATION_EXCLUDE`, `ANNOTATION_KEEP`, `ANNOTATION_EXCLUDE_TERMS`,
`classify_annotation`): a GDC classification of "Redaction" excludes; otherwise the whole normalised category
(whitespace-collapsed, casefolded) is looked up in `ANNOTATION_EXCLUDE` then `ANNOTATION_KEEP`; a category in
neither set that contains a consent, identity, pathology or QC term excludes; anything else is unknown and stops the
builder (`E_UNKNOWN_ANNOTATION_CATEGORY`, fail closed). Matching is never by substring, so "unacceptable" is never
read as "acceptable". The rule applies per patient. `Item flagged DNU` and `Biospecimen identity unknown` do not occur
in DR46 and stay in the exclude set for future releases.

All 17 DR46 categories were already classified by the pre-seeded sets: the frame ran without an unknown category and
no category was added by the executor. The patients column counts patients holding at least one annotation of the
category (a patient can hold several, so the column does not sum to the 47 patients excluded).

| Category (GDC) | GDC classification | Action | Rule | Rationale | Patients |
|---|---|---|---|---|---|
| BCR Notification | Notification | keep | `keep:bcr_notification` | administrative notice from the biospecimen core; no effect on the label | 2 |
| Case submitted is found to be a recurrence after submission | Notification | exclude | `exclude:case_submitted_is_found_to_be_a_recurrence_after_submission` | the tissue may not be the untreated primary tumour | 1 |
| Duplicate case | Redaction | exclude | `classification:redaction` | GDC redacted the case; identity problem | 1 |
| General | Observation | keep | `keep:general` | free-form observation; recorded in `annotation_flags` only | 3 |
| Genotype mismatch | Redaction | exclude | `classification:redaction` | specimen identity cannot be trusted | 6 |
| History of acceptable prior treatment related to a prior/other malignancy | Notification | keep | `keep:history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy` | GDC marks the prior treatment acceptable for the study; flagged | 14 |
| History of unacceptable prior treatment related to a prior/other malignancy | Notification | exclude | `exclude:history_of_unacceptable_prior_treatment_related_to_a_prior_other_malignancy` | prior therapy can alter tumour morphology; the exact opposite of the previous row | 20 |
| Item does not meet study protocol | Notification | exclude | `exclude:item_does_not_meet_study_protocol` | outside the TCGA protocol | 1 |
| Item is noncanonical | Notification | keep | `keep:item_is_noncanonical` | applies to a large share of cases and records a non-standard handling, not a diagnosis problem; flagged | 433 |
| Item may not meet study protocol | Observation | exclude | `exclude:item_may_not_meet_study_protocol` | protocol doubt; conservative exclusion | 1 |
| Molecular analysis outside specification | Notification | keep | `keep:molecular_analysis_outside_specification` | concerns the molecular assay, not the slide label; flagged | 1 |
| Neoadjuvant therapy | Notification | exclude | `exclude:neoadjuvant_therapy` | treatment before resection changes the histology | 9 |
| Prior malignancy | Notification | keep | `keep:prior_malignancy` | information only; the case still carries its GDC project label; flagged | 98 |
| Qualification metrics changed | Notification | keep | `keep:qualification_metrics_changed` | administrative; flagged | 3 |
| Sample compromised | Notification | exclude | `exclude:sample_compromised` | specimen integrity | 1 |
| Synchronous malignancy | Notification | exclude | `exclude:synchronous_malignancy` | a second primary makes the subtype label ambiguous | 21 |
| Tumor tissue origin incorrect | Redaction | exclude | `classification:redaction` | wrong tissue; identity problem | 1 |

Summary: 10 categories exclude, 7 keep. 47 patients are excluded by annotations (59 files); the remaining
annotations are only recorded in `annotation_flags`.

### Institutions (D-14, D-15)

Equality is `canonical_key` (NFKC, casefold, `&` to `and`, "saint" to "st", trailing `(ACRONYM)` stripped,
punctuation dropped), then `INSTITUTION_ALIASES`; `KEEP_DISTINCT` names are never merged. 42 raw names resolve to
40 keys by the rules and to 39 sites after the Fox Chase alias. A site is kept in the frame only when it has at least
one eligible patient of each class (D-13).

| Site | Raw names | How they merge | Rationale |
|---|---|---|---|
| Fox Chase Cancer Center | `Fox Chase`, `Fox Chase Cancer Center` | alias `Fox Chase` -> `Fox Chase Cancer Center` (mandatory) | one institution spelled two ways; without the alias the two spellings would be two single-class sites (RESEARCH: LUAD-only under one spelling, LUSC-only under the other) and both would drop out of the frame; merged it has 11 LUAD / 13 LUSC eligible patients |
| Ontario Institute for Cancer Research | `Ontario Institute for Cancer Research`, `Ontario Institute for Cancer Research (OICR)` | trailing-acronym rule | same institution; the acronym is a suffix |
| St Joseph's Medical Center (MD) | `St Joseph's Medical Center (MD)`, `St. Joseph's Medical Center (MD)` | punctuation rule | same institution; a punctuation variant |
| Ontario Institute for Cancer Research (OICR)/Ottawa | itself (kept separate by default) | not merged | the Ottawa campus is a distinct GDC submitter string (3 LUAD / 1 LUSC); the acronym rule does not strip it. Keeping it separate preserves the 39 / 28 counts. Merging it into OICR would give 38 / 27 institutions and the same 792 frame rows, because both sites are already dual-class (RESEARCH A3, Open Question 1). **This is the user's decision.** |
| Mayo Clinic - Rochester and Washington University - Mayo Clinic | not merged | `KEEP_DISTINCT` | different submitters (Mayo Clinic - Rochester has 0 LUAD / 36 LUSC, Washington University - Mayo Clinic has 18 LUAD / 0 LUSC); both are single-class and leave the frame |

Eligible patients per site (before the site filter; D = dual-class):

| Site | LUAD | LUSC | D |  | Site | LUAD | LUSC | D |
|---|---|---|---|---|---|---|---|---|
| ABS - IUPUI | 2 | 3 | yes | | Roswell Park | 8 | 19 | yes |
| ABS - Lahey Clinic | 5 | 0 | no | | St Joseph's Medical Center (MD) | 8 | 7 | yes |
| Albert Einstein Medical Center | 1 | 1 | yes | | Thoraxklinik at University Hospital Heidelberg | 9 | 5 | yes |
| Asterand | 34 | 50 | yes | | UNC | 8 | 4 | yes |
| BLN - Baylor | 3 | 0 | no | | University of Kansas | 0 | 1 | no |
| Candler | 7 | 2 | yes | | University of Miami | 4 | 5 | yes |
| CHI-Penrose Colorado | 1 | 0 | no | | University of Minnesota | 0 | 1 | no |
| Christiana Healthcare | 43 | 20 | yes | | University of Pittsburgh | 17 | 13 | yes |
| Cureline | 4 | 13 | yes | | Washington University - Alabama | 6 | 14 | yes |
| Fox Chase Cancer Center | 11 | 13 | yes | | Washington University - CALGB | 1 | 5 | yes |
| Gundersen Lutheran Health System | 2 | 2 | yes | | Washington University - CHUV | 0 | 16 | no |
| ILSBio | 2 | 2 | yes | | Washington University - Cleveland Clinic | 15 | 6 | yes |
| Indivumed | 32 | 38 | yes | | Washington University - Emory | 10 | 8 | yes |
| International Genomics Consortium | 87 | 41 | yes | | Washington University - Mayo Clinic | 18 | 0 | no |
| Johns Hopkins | 27 | 15 | yes | | Washington University - NYU | 22 | 5 | yes |
| Mary Bird Perkins Cancer Center - Our Lady of the Lake | 1 | 0 | no | | Washington University - Rush University | 9 | 4 | yes |
| Mayo Clinic - Rochester | 0 | 36 | no | | Washington University - St. Louis | 7 | 5 | yes |
| MSKCC | 0 | 17 | no | | Ontario Institute for Cancer Research | 16 | 24 | yes |
| Prince Charles Hospital | 30 | 42 | yes | | Ontario Institute for Cancer Research (OICR)/Ottawa | 3 | 1 | yes |
| Princess Margaret Hospital (Canada) | 0 | 15 | no | | | | | |

Totals: 39 sites, 28 dual-class, 11 single-class (114 patients dropped by `X_SITE_SINGLE_CLASS`).
The Fox Chase and OICR rows show the merged counts of their raw spellings.

### Sign-off

The classification table, the Fox Chase alias and the OICR/Ottawa choice above were presented to the user before any
draw (D-11) with the options `approve` (as written, OICR/Ottawa separate), `approve-merge-ottawa` and `revise`.
The user approved them as written: the categories and merges stand, OICR/Ottawa stays a separate site, and the
counts stay at 39 institutions, 28 dual-class and 792 frame rows. No alias or classification changed.

User sign-off: approve, 2026-10-14

## Acknowledgement and citation

These three texts are the only copy of the wording: they live in `wsi_ai.datasets.tcga_nsclc`
(`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`, `attribution_text`) and the generated task YAML carries them. The README and
this runbook contain them verbatim, and `src/ai/tests/test_datasets_docs.py` compares them with the constants. The Phase
10 "About data" screen and the Phase 15 PDF render them by import, never by copy (R-39, D-58).

> The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

GDC citation:

> Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.

Attribution for the frozen release and dbGaP accession:

> Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release 46.0 (dbGaP phs000178).

GDC open-access obligations: do not attempt to identify any individual research participant, and acknowledge the dataset
in every presentation, report or publication that uses it.
