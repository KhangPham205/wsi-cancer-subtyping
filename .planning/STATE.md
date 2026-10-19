---
gsd_state_version: "1.0"
milestone: v1.0
milestone_name: ClinicGraphRAG-WSI
current_phase: 12
current_phase_name: graphrag-retrieval
status: executing
stopped_at: Completed 12-08-PLAN.md
last_updated: "2026-10-19T11:01:55.000Z"
last_activity: 2026-10-18
last_activity_desc: Phase 11 execution started
state_head: 1c270bff648e73eab3861da74d5bb8bcfc2692eb
progress:
  total_phases: 15
  completed_phases: 6
  total_plans: 87
  completed_plans: 79
  percent: 40
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-10-15)

**Core value:** Everything the user sees is honest: real-data-trained predictions under a
leakage-safe protocol, evidence-cited and safety-filtered generation, or a plain "unavailable".
**Current focus:** Phase 11 — knowledge-base-corpus-kg

## Current Position

Phase: 12 (graphrag-retrieval) — READY TO EXECUTE
Plan: 32 of 32
Status: Ready to execute
Last activity: 2026-10-18 — Phase 11 execution started

Planning inventory: 43 executable PLAN.md files on disk (Phase 4: 4, Phase 5: 17, Phase 6: 22). Phases 4–6 executed and verified (Phase 6: verification passed, UAT 1/1, security verified on 2026-10-15). Real-data plans 06-16, 06-18, 06-21 and 06-22 must run in the main checkout (`data/raw` is git-ignored), not an executor worktree.
All 15 CONTEXT.md files exist and have completion markers.

Progress: [████████████████████] 43/43 executable plans ([████░░░░░░] 40%); 3/15 v1.0 phases complete (Phase 04, Phase 05, Phase 06) — phases 07–18 have no executable plans yet

## Performance Metrics

**Velocity:**

- Total plans completed: 43 (Phase 04: 4, Phase 05: 17, Phase 06: 22)
- Average duration: -
- Total execution time: 0 hours

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 04 | 4 | - | - |
| 05 | 17 | - | - |
| 06 | 22 | - | - |

*Updated after each plan completion*
**Per-Plan Metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 04 P01 | 15 min | 4 tasks | 22 files |
| Phase 04 P02 | 17 min | 5 tasks | 18 files |
| Phase 04 P03 | 1h 46m active (6d 9h wall-clock incl. pause) | 11 tasks | 18 files |
| Phase 04 P04 | 1h 29m | 10 tasks | 20 files |
| Phase 05 P04 | 25min | 3 tasks | 13 files |
| Phase 05 P05 | 25 min | 3 tasks | 4 files |
| Phase 05 P06 | 17 min | 3 tasks | 5 files |
| Phase 05 P12 | 22 min | 3 tasks | 6 files |
| Phase 05 P13 | 6 min | 3 tasks | 4 files |
| Phase 05 P01 | 12 min | 3 tasks | 3 files |
| Phase 05 P02, P07, P09, P14 (wave 2) | see SUMMARYs | | |
| Phase 05 P08, P10, P15 (wave 3) | see SUMMARYs | | |
| Phase 05 P11 | see SUMMARY | 3 tasks | 5 files |
| Phase 05 P03 | see SUMMARY | 3 tasks | 3 files |
| Phase 05 P16 | 3 min | 3 tasks | 1 files |
| Phase 05 P17 | 25 min | 3 tasks | 7 files |
| Phase 06 P01 | 29 min | 3 tasks | 12 files |
| Phase 06 P04 | 16 min | 3 tasks | 5 files |
| Phase 06 P05 | 14 min | 3 tasks | 5 files |
| Phase 06 P06 | 11 min | 3 tasks | 5 files |
| Phase 06 P07 | 9 min | 3 tasks | 4 files |
| Phase 06 P02 | 14 min | 3 tasks | 2 files |
| Phase 06 P08 | 19 min | 3 tasks | 2 files |
| Phase 06 P09 | 14 min | 3 tasks | 3 files |
| Phase 06 P03 | 9 min | 3 tasks | 2 files |
| Phase 06 P10 | 20 min | 3 tasks | 2 files |
| Phase 06 P11 | 26 min | 3 tasks | 3 files |
| Phase 06 P12 | 12 min | 3 tasks | 2 files |
| Phase 06 P13 | 14 min | 3 tasks | 2 files |
| Phase 06 P14 | 22 min | 3 tasks | 4 files |
| Phase 06 P15 | 17 min | 3 tasks | 6 files |
| Phase 06 P17 | 25 min | 3 tasks | 5 files |
| Phase 06 P16 | 5h 22m wall (~35 min work) | 3 tasks | 1 files |
| Phase 06 P19 | 30 min | 3 tasks | 5 files |
| Phase 06 P18 | 44 min | 3 tasks | 2 files |
| Phase 06 P20 | 14 min | 3 tasks | 10 files |
| Phase 06 P21 | 8h 55m wall (about 25 min executor work) | 3 tasks | 1 files |
| Phase 06 P22 | 42 min | 3 tasks | 5 files |
| Phase 11 P01 | 4 min | 1 tasks | 1 files |
| Phase 11 P02 | 4h 33m (incl. interruption) | 3 tasks | 9 files |
| Phase 11 P03 | 13 min | 3 tasks | 14 files |
| Phase 11 P06 | 10 min | 2 tasks | 3 files |
| Phase 11 P04 | 14 min | 3 tasks | 9 files |
| Phase 11-knowledge-base-corpus-kg P08 | 17 min | 2 tasks | 1 files |
| Phase 11 P11-05 | 13 min | 3 tasks | 10 files |
| Phase 11 P11-07 | 22 min | 3 tasks | 2 files |
| Phase 11 P11-10 | 15 min | 3 tasks | 10 files |
| Phase 11 P11-12 | 11 min | 3 tasks | 7 files |
| Phase 11 P09 | 12 min | 3 tasks | 32 files |
| Phase 11-knowledge-base-corpus-kg P11 | 23 min | 3 tasks | 6 files |
| Phase 11 P11-13 | 13 min | 3 tasks | 7 files |
| Phase 11 P11-18 | 16min | 3 tasks | 5 files |
| Phase 11 P19 | 12min | 3 tasks | 8 files |
| Phase 11 P11-14 | 15min | 2 tasks | 7 files |
| Phase 11-knowledge-base-corpus-kg P21 | 9min | 3 tasks | 5 files |
| Phase 11-knowledge-base-corpus-kg P27 | 8min | 2 tasks | 3 files |
| Phase 11-knowledge-base-corpus-kg P15 | 10min | 2 tasks | 16 files |
| Phase 11-knowledge-base-corpus-kg P11-16 | 12min | 3 tasks | 3 files |
| Phase 11 P11-17 | 31 min | 3 tasks | 7 files |
| Phase 11-knowledge-base-corpus-kg P20 | 15min | 3 tasks | 6 files |
| Phase 11 P11-22 | 17min | 3 tasks | 4 files |
| Phase 11 P11-23 | 30min | 3 tasks | 5 files |
| Phase 11 P11-24 | 28min | 3 tasks | 3 files |
| Phase 11 P11-25 | 23min | 3 tasks | 2 files |
| Phase 11-knowledge-base-corpus-kg P11-26 | 1h 16m | 3 tasks | 10 files |
| Phase 12 P01 | 28 min | 3 tasks | 17 files |
| Phase 12 P09 | 5 min | 2 tasks | 8 files |
| Phase 12 P04 | 2 min | 3 tasks | 2 files |
| Phase 12-graphrag-retrieval P02 | 2 min | 2 tasks | 2 files |
| Phase 12 P05 | 24min | 3 tasks | 19 files |
| Phase 12-graphrag-retrieval P03 | 22min | 3 tasks | 11 files |
| Phase 12-graphrag-retrieval P06 | 7min | 3 tasks | 9 files |
| Phase 12-graphrag-retrieval P07 | 27min | 3 tasks | 11 files |
| Phase 12-graphrag-retrieval P08 | 23min | 2 tasks | 11 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions; the canonical cross-area register is
`.planning/research/SUMMARY.md` (R-01..R-52).

- [Planning]: D1 AGDPF adapted to WSI (ConvNeXtV2 + Swin → channel-attention fusion → ABMIL)
- [Planning]: D2 Qwen2.5-7B-Instruct via local Ollama; D3 TCGA-NSCLC LUAD vs LUSC; D4 EN/VI output
- [Planning]: R-01 all RAG/LLM/PDF work in worker jobs; R-02 flock GPU lease + Ollama unload
- [Planning]: R-10 site-preserved 5×3 CV + site-disjoint test unlocked once
- [Phase 04]: ADR-26 Accepted: ordered data/ ignore block, anchored /lib/ and /lib64/, benchmark JSON policy enforced by spikelib.sanitize + global guard — Deny-by-default boundary proven by read-only git check-ignore --no-index test (R-04)
- [Phase 04]: R-43 as write-time switch: sanitize() default allows internal IDs, write_result() and benchmark guard forbid slide_/ext_/feat_/inf_/job_ — Committed JSON carries role labels only; drop-in for Phase 6 privacy scan
- [Phase 04]: ADR-27: mpp_tolerance bounds downsample shortfall (0.5263 accepted at 0.05); tolerance enters cache key/extraction_config only when it changed geometry; caps raise PatchCountLimitError
- [Phase 04]: ADR-29 draft: SPK-01 verdict fallback on the swap criterion only (513995 swap-out pages vs 2560; warm ctx8192 decode 10.515 tok/s vs 2.0 passed); proposed q4_K_S is unmeasured; D2 changes only if the user accepts ADR-29 at phase verification — R-15 rule applied to measured numbers; pswpout is system-wide so the cause is not attributed (interpretation UNVERIFIED); user chose continue at Task 6 (no fallback pull)
- [Phase 04]: ADR-30 draft: bge-m3:567m on CPU (num_gpu 0 honoured, Qwen not evicted, truncate false errors with HTTP 400) and qdrant-client 1.19.1 :memory: (exact top-1 1.0, no torch import) both verdict go — Measured in SPK-02 embedder and qdrant windows 2026-10-11; synthetic fixtures, runtime numbers only
- [Phase 04]: constraints-spikes.txt pins torch/torchvision to distribution-metadata versions (2.14.0/0.29.0); the +cu130 spelling is only the runtime __version__ — pip matches constraints against metadata; the post-install check still asserts torch.__version__ 2.14.0+cu130
- [Phase 04]: ADR-28, ADR-30 and ADR-31 accepted as written (user, 2026-10-11) — Ollama external digest-pinned runtime; bge-m3 CPU + qdrant :memory:; timm/GDC/WeasyPrint toolchain
- [Phase 04]: ADR-29 accepted amended (user, 2026-10-11): D2 kept (qwen2.5:7b-instruct-q4_K_M, num_ctx 8192, num_thread 12, keep_alive 10m); the measured R-15 verdict stays fallback in the JSON; swap failure is an OPEN RISK to re-measure in a quieter window before Phase 13 sets LLMSpec pins; q4_K_S stays an unmeasured alternative — user decision overrides the verdict on the recorded caveats (decode 10.515 vs 2.0 tok/s, MemAvailable min 8905289728 B, system-wide unattributable swap counter)
- [Phase 04]: SPK-03 go with fp16 for both encoders (cosine min 0.99998033 / 0.99992288); bf16 fails the 0.999 rule so Phase 8's fallback is fp32 — measured offline on RTX 3050; CC-BY-NC-4.0 weights accepted for strictly non-commercial course use (fetch run by the orchestrator at the user's request)
- [Phase 04]: SPK-04 direct GDC API (not gdc-client): 206 resume, MD5 and Content-MD5 match, J2K usable, but only 0.512 / 1.402 MB/s measured, so Phase 6 plans the cohort download as a multi-day resumable background job
- [Phase 05]: 05-04: experiments suite isolation lives in Phase-5-owned experiments/conftest.py + experiments/pytest.ini; Phase 4's experiments/tests/conftest.py is never touched
- [Phase 05]: 05-04: runtime-state hygiene cases in test_repo_hygiene_runtime_state.py plus a top-of-file .gitignore /data/eval_locks/ block (Phase 4 files untouched)
- [Phase 05]: 05-04: feature_store._FileLock subclasses runtime.filelock.FileLock and keeps both legacy FeatureCacheBusyError messages via FileLock.uses_flock()
- [Phase 05]: 05-05: make_split pin sha256 7642a149...0534 recorded under numpy 2.5.2 before any tasks edit — Pin-first rule D-14; guards Generator-stream drift across the CV refactor
- [Phase 05]: 05-05: patient_key is the only patient identifier emitted by wsi_ai.tasks (pat_ + 16 hex of sha256 task_id|patient_id, UTF-8, no normalisation) — D-07 / R-27 privacy; raw ids removed from warnings and errors
- [Phase 05]: 05-05: public_task_dict strips path-like values (dataset_manifest and *_manifest/_path/_dir/_file/_csv in extra) to basenames — D-09; checkpoints and reports must not carry filesystem paths
- [Phase 05]: 05-06: legacy checkpoint encoder is kept as a mirror of encoders[0] (validate() enforces equality); new consumers read contract.encoders
- [Phase 05]: 05-06: contract 1.0 files must not contain encoders/calibration; to_dict drops the 1.1-only keys for 1.0; build_model is a lazy module:Class allow-list
- [Phase 05]: 05-12: calibration_summary adds n/reason keys; apply_temperature returns an empty array on n=0; classification_metrics reports brier/nll as None with reason on non-finite probs (superseded 2026-10-11 by WR-04 fix: non-finite probabilities now raise ValueError)
- [Phase 05]: 05-13: cluster resampling is replicate-major on one default_rng(seed) stream (strata sorted by str(key)); malformed input raises ValueError, only statistically undefined cases return None + reason
- [Phase 05]: 05-13: corrected_cv_mean_ci reports mean with ci None + reason for J < 2 or zero variance instead of a zero-width interval; wilson_interval snaps exact boundaries 0.0 / 1.0
- [Phase 05]: 05-01: SF-1 site greedy scores total squared deviation over all folds; tolerances inclusive (violation only when > tol + 1e-12); CVFold.train is disjoint from inner_val
- [Phase 05]: 05-01: raw-patient-id scan sits in cv_split_canonical_bytes (covers write and consumer freeze/verify); fold-column reader checks patient-spans-folds before site-spans-folds

- [Phase 05]: 2026-10-11 CR-01 fix: class weights are applied per bag (`trainer.bag_loss`, w_y·CE); val loss is the weighted mean. The Phase 3 pinned history equalled class_weighting=none, i.e. Phase 3 never applied weights; it now pins "none" and a second pin covers the weighted default
- [Phase 05]: 2026-10-11 CR-02/WR-02 fix: `run_training` refuses eval_sets["train"|"val"] that differ from train_ids/val_ids, train∩val, and eval sets that partially overlap train/val (exact copies such as Phase 7 inner_val allowed)
- [Phase 05]: 05-16: RUN-01 reached I+S+R (REAL-VERIFIED) with qwen2.5:7b-instruct-q4_K_M; both scenarios completed_cuda on cuda:0 and the model was unloaded — Live check passed; evidence committed at experiments/benchmarks/gpu_lease_live.json
- [Phase 05]: 05-17: Phase 5 ADRs take numbers ADR-32..34 (highest existing was ADR-31; ADR-25 stays reserved for Phase 14) — SF-8: numbers are taken at landing
- [Phase 05]: 05-17: RUN-01 recorded at I,S,R (REAL-VERIFIED) from the committed gpu_lease_live.json; all other Phase 5 requirements at I,S (EVL-03 at I), nothing rounded up — Honesty prohibition; level derived from committed evidence
- [Phase 06]: 06-01: privacy.py pattern names are a stability contract (Phase 13 hashes it); changes must be additive — Consumed by Phases 7, 10, 13, 14, 15, 16
- [Phase 06]: 06-01: barcode beats UUID in public_display_name; GET routes are enumerated from app.openapi() (16 paths), never app.routes — RESEARCH C3: routers under /api are not flattened in app.routes
- [Phase 06]: 06-01: DATA-06 stays Partial at Phase 6 exit; Phase 10 About-data and Phase 15 PDF complete it — Amended DATA-06 wording (R-28/R-39)
- [Phase 06]: 06-04: synthetic GDC traps keyed by gdc_file_id with expected['by_trap'] outcomes; unknown annotation category is a run-level E_UNKNOWN_ANNOTATION_CATEGORY, not a D-10 file code — later plans cite trap names instead of recomputing outcomes; a stable single source of truth in the generator
- [Phase 06]: 06-04: fake GDC /data answers non-bytes=N-/a-b Range headers as a plain 200; dx_tie keeps the smaller file_name with the larger file id — mirrors GDC ignoring unsupported ranges; prevents a smallest-id implementation passing by accident
- [Phase 06]: 06-05: committed JSON cites git-ignored artifacts only via artifact_ref {artifact, sha256}; registry shapes follow their documented schemas (pat_ registry-legality tested by injection); scanner gap spikelib vs wsi_ai.privacy recorded as a tested table for the 06-20 ADR — R-43 / XR-09: one module, two named profiles; a writer never weakens its check
- [Phase 06]: 06-06: GdcClient accepts only https base URLs (http on loopback only), never HEAD, follow_redirects=False; stream_range returns the raw response and leaves 416/resume handling to the downloader — T-06-09/T-06-11 mitigations; downloader (06-02) owns resume semantics
- [Phase 06]: 06-06: institution representative = exact alias-target string if present else smallest raw name; OICR/Ottawa campus not merged by the acronym rule (39/28 counts preserved); merge decision deferred to the user at 06-16 — RESEARCH C9 and Verified DR46 expectations
- [Phase 06]: 06-07: FILE_NAME_PATTERN kept exactly as locked in D-13a; '201-character name' read as a 201-character stem (rejected), 200-character stem accepted — Orchestrator ruling; pattern is locked in 06-CONTEXT D-13a
- [Phase 06]: 06-07: annotation rule strings use the longest matching set name so exclusions_v1 detail is PYTHONHASHSEED-independent; annotation table pre-seeded for 06-16 sign-off — Byte-identical outputs (D-33); eligibility sign-off remains with the user (D-11)
- [Phase 06]: 06-02: download_one retry budget is per call (max_retries transient failures, then E_NETWORK), not reset by progress; a rerun resumes from the part — Bounded in-call loop; large slides on a flaky link finish across runs
- [Phase 06]: 06-02: drift (Content-Range total or Content-MD5 differs) fails E_METADATA_DRIFT with no X_QC reason code and deletes the stale part; only 404/410 and md5 failure carry X_QC_UNAVAILABLE / X_QC_MD5 — Drift is an integrity error, not a per-file QC reason; 06-17/06-18 decide how it is surfaced
- [Phase 06]: 06-02: run_downloads limit counts only unverified tasks; verified tasks pass through as cheap verified_skip outcomes; every identity and path is guarded up front — CLI sees verified files; one unsafe task aborts before any fetch
- [Phase 06]: 06-08: mimic morphologies (8490/3, 8310/3) are X_METASTASIS_MIMIC only for LUAD, X_MORPH in a LUSC case; exclusions detail is ';'-joined failing codes with X_ANNOT followed by the annotation rules that fired — Mimic is a LUAD pattern per D-09; the detail format is the contract 06-09/06-10 serialise; X_EXTRA_SLIDE only applies to files with no other failing rule (06-04 fixture semantics)
- [Phase 06]: 06-08: build_frame raises E_METADATA_INCONSISTENT on repeated file/case ids or a case-less annotation and E_UNKNOWN_ANNOTATION_CATEGORY before any row; md5 (32 hex) and integer size are required, else X_META_INCOMPLETE — One exclusion row per file needs unique ids; unknown annotation categories are never decided silently (D-11); the downloader needs md5 and size
- [Phase 06]: 06-09: tiff_header walk uses four budgeted reads (prefix, IFD count, entries, description); budget is checked before each read is issued — Caps of 4 reads / 64 KiB hold with room to spare; merging count and entries was not needed
- [Phase 06]: 06-09: header_record takes mpp_40x/mpp_20x as required keyword arguments; ScanScope ID kept only if it matches a scanner-id pattern — Callers cannot classify with ranges other than their SelectionConfig; free-text description fields must not leak into committed records (C6)
- [Phase 06]: 06-03: QC sidecar vouches for a row only when gdc_file_id, md5 and integer size all match; rehash=True replaces the sidecar check; tissue_fraction/est_tissue_patches/grid_candidates stay None when the Phase 4 tolerance or cap error aborts the estimate — Sidecar is the md5_verified source (D-41); the estimate is atomic so no partial numbers exist to record
- [Phase 06]: 06-03: QC tests build their own textured/white Aperio TIFF (write_aperio_tiff); aperio_fixtures.make_aperio_tiff noise reads as background (tissue_fraction 0.066, 0 patches) — Synthetic noise averages to gray in the thumbnail; 06-09's fixture file is outside this plan so it was not edited
- [Phase 06]: 06-10: SelectionResult carries an extra trailing field eligible so D-26 can prove every frame file is eligible xor excluded with exactly one exclusion row — The plan's field list cannot distinguish a silently dropped file from an eligible one
- [Phase 06]: 06-10: D-22 initial spread greedy-fills 20x units first; reserve rows inherit the site's split/fold with origin draw; explicit 40x_only records balance_feasible null — Keeps 20x representation, lets D-47 replacements stay in the same partition, and does not evaluate balance when it was not requested
- [Phase 06]: 06-11: render_outputs returns RenderedOutputs (dict subclass remembering its RenderContext); write_outputs/verify_outputs take optional ctx= so the synthetic/canonical-layout guard cannot be skipped; RenderContext.freeze is FrozenMetadata — The synthetic marker lives in gdc_status.json, not in freeze_v1.json; the guard must run inside write_outputs for every CLI (06-13, 06-14, 06-17, 06-19)
- [Phase 06]: 06-11: summary_v1.json parameters has exactly config/requested_policy/applied_policy/input_sha256; freeze_v1.json must be byte-canonical (input_sha256 uses its canonical sha); read_headers_v1 returns {gdc_file_id: record} and raises E_HEADERS_MISSING; headers_v1_bytes drops probed_at; PyYAML imported lazily so cohort_io stays in the stdlib-only import test — Contract read by 06-13 verify, 06-15 qc failures, 06-18 checkpoint and 06-19 QcConfig; D-31 dataset key set kept exact (release date only in label_source and freeze_v1.json)
- [Phase 06]: 06-11: verify_outputs never opens a checksum entry outside the cohort root, repo or YAML/sums directories (reports 'entry outside the cohort layout'); forced re-freeze deletes the old freeze_v1.json first — T-06-30 hardening: a doctored SHA256SUMS.v1 cannot make verify hash arbitrary files and a half-rewritten snapshot never loads
- [Phase 06]: 06-12: contact-sheet pages/tiles are 1-based; manual_review.csv is created with an exclusive open and never written by tools; unreviewed() iterates selected slides so a missing or stale index never lowers the count; dev partition = split != test; class-exclusive warnings from the all partition — Blinded review (D-44), human-owned file (D-46), honest finalize count (D-48), consistent with selection.py partitions (D-45)
- [Phase 06]: 06-13: build_selection freeze runs the synthetic/canonical-layout guard before the release check; relative path flags are rejected after parsing (PathConfigError, JSON on stderr) rather than by an argparse type; draw --dry-run prints balance, 40x_only and auto as top-level keys — A synthetic payload aimed at the canonical data dir reports E_SYNTHETIC_GUARD even without --accept-release; keeps the one-JSON-object stderr contract for every non-zero exit; dry-run is the read-only input of the D-19 Q-B checkpoint
- [Phase 06]: 06-13: verify reads only parameters.config of summary_v1.json and maps an unreadable summary to E_NOT_REPRODUCIBLE (exit 3); qc_failures_bytes stays None until 06-15 adds --qc-failures; cohort_io needed no change (frame_csv_bytes existed from 06-11) — Contract of 06-11 parameters schema; 06-15 owns the qc-failures intake
- [Phase 06]: 06-14: finalize exits 0 with error records in a complete log; run exits 1 while error records remain; only missing rows refuse (exit 2 E_HEADERS_MISSING) — X_QC_HEADER rows are a legitimate canonical outcome; a nonzero finalize would break finalize-then-draw pipelines
- [Phase 06]: 06-14: header probe closes a 200 answer unread and rejects a 206 for another offset, both E_RANGE_UNSUPPORTED; retries are per Range read, separate from the 4-request budget — bounded load on the public GDC and RESEARCH Pitfall 7 (about 30% resets on tiny Range requests)
- [Phase 06]: 06-15: SelectionResult.replacements + invariants pair used reserve rows with reserve_replacement selection rows; totals waived for unreplaced failures — A used reserve patient is also selected, so overlap checks needed the pairing rule; two classes can run out of candidates together without any X_BALANCE_DROP row
- [Phase 06]: 06-15: qc_failures.csv is built only from append-only histories (merge_failures has no selection argument); draw --qc-failures accepts only qc/qc_failures.csv; verify treats it as an input iff the summary records its digest — Failure rows must be monotonic so a replaced patient is never reinstated and verify stays reproducible
- [Phase 06]: 06-17: download_status finds the latest run via a CLI-written run_start event (additive in EVENTS); fetch --dry-run uses a null log and writes nothing; prune is move-only with quarantine.json and validates all moves before performing any — The 06-02 log has no run marker; the must_haves require a dry run that writes nothing; a prune refusal must move nothing. Real data/raw holds two Phase 4 spike slides that a real prune --apply would quarantine; run the dry run first at 06-21
- [Phase 06]: 06-16: GDC DR46 (tag 8.5.0) frozen with no drift; 792-row frame (425 LUAD / 367 LUSC), 39 institutions / 28 dual-class; user signed off 10-exclude/7-keep annotation rules and merges with OICR/Ottawa kept separate — User replied 'Approve, accept current (Recommended)' then 'approve'; counts equal RESEARCH expectations; no code change
- [Phase 06]: 06-19: qc_failures.csv is rewritten on every qc_slides run from merge_failures over the whole qc_records.jsonl history; finalize treats a reported failure as not QC-passed and counts unreviewed over every selected slide against the on-disk index — A replaced patient's failure must survive its leaving the selection (T-06-62) and complete must never be rounded up (T-06-53); slides not on disk are pending, never X_QC_MD5 replacement triggers
- [Phase 06]: 06-19: slides_qc.csv applies the manual review (manual fail shows as X_QC_MANUAL) while qc_records.jsonl stays raw and append-only; run/finalize exit 1 print status on stdout only — merge_failures reads the raw automatic history before apply_manual_review; stderr JSON is reserved for refused input and integrity errors
- [Phase 06]: 06-18: user chose Q-A 150 patients (75+75, cap 3, test 15+15), Q-B --mag-policy auto (resolved to balance), Q-G no, pilot download approved; real v1 cohort coh_992be6e06681e0e7 drawn and verified — User reply 'default' at the blocking-human checkpoint (D-19, D-30); only YAML and SHA256SUMS.v1 committed (D-57)
- [Phase 06]: 06-20: ADR-35 records the Phase 6 decisions (ADR-25 stays reserved for Phase 14); the acknowledgement is pinned to the tcga_nsclc constants by test_datasets_docs.py and every Phase 6 doc is scanned identifier-free — DATA-06 docs part at I,S; the requirement stays Partial until Phase 10 About-data and Phase 15 PDF; runbook ETA 24-66 h single-stream for 122.24 GB with the 2-4 stream scaling (A1) still unmeasured until the 06-21 pilot
- [Phase 06]: 06-22: a review reply is accepted only from the files (unreviewed over the selected ids == 0); the one manual fail was replaced from the reserve (cohort coh_992be6e06681e0e7 to coh_753356f030c51ef1), QC finalized complete, verify and loader pass; DATA-01..05 Complete at evidenced levels, DATA-06 Partial; manual_review.csv detail text is labelled "AI visual QC" — Honest traceability, nothing rounded up
- [Phase 06]: UAT 2026-10-15: the user confirmed and adopted the manual QC review decisions (149 pass / 1 fail replaced / 150 pass); DATA-05 provenance recorded as "AI-assisted, user-confirmed" in REQUIREMENTS.md — later phases must not read it as a purely manual review
- [Phase 06]: 06-21: full cohort download accepted as complete only from the regenerated download_status.json (150/150 verified, 0 failed); QC passed 150/150 so the replacement loop converged at zero iterations and the YAML and SHA256SUMS.v1 stayed unchanged
- [Phase 11]: Q1=q1-fulltext: full_text_sha256 enters content_fingerprint (D-35 amendment, ADR 5 in 11-32)
- [Phase 11]: Q2=q2-evs: ncit_version = EVS-returned version at 11-30 curation; kg.py checks format only
- [Phase 11]: Q4=q4-unexpected: FetchError('unexpected_content'), exit 4, for bot/challenge pages
- [Phase 11]: KGS=kgs-no-padding: <80 quote-backed edges reported as shortfall, never padded; KG-02 stays Partial
- [Phase 11]: 11-02: canonical_json_bytes has no trailing newline (unlike Phase 6); files/JSONL use canonical_json_line
- [Phase 11]: 11-02: alias_keys raises on a language other than en/vi so the stripped VI key cannot be dropped silently
- [Phase 11]: 11-02: golden chunk ids pinned (chk_e608bb916ffa795d); invisible/bidi characters in source are written as \u escapes
- [Phase 11]: Knowledge CLIs: GpuBusyError -> code gpu_busy, exit 4 (11-01 Q3); FetchError unexpected_content (Q4); AGENTS.md documents per-family exit tables
- [Phase 11]: KnowledgeSettings passes DEFAULT_OLLAMA_HOST explicitly so from_env(mapping) never reads os.environ for the host
- [Phase 11]: _fsio.ensure_within refuses relative targets and any '..' below the root (stricter than cohort_io)
- [Phase 11]: 11-06: scan_dosage tries all dose patterns before the drug-list rule; DRUG_LEXICON has 45 names (nab-paclitaxel one hit); D-24 whitelist kept case-sensitive
- [Phase 11]: 11-04: SourceEntry.repo_file added as D-10 completion (first-party file path, non-null iff first-party)
- [Phase 11]: 11-04: D-12 completions — efetch needs pmcid; review.record must be reviews/<id>.md; pin.method equals acquisition; lock schema failures are lock_invalid; missing lock means no pins; V12 runs only when V1 is clean
- [Phase 11]: 11-04: citation templates require a strftime spec on {retrieved_at}; Registry.get returns None, snapshot_entry raises RegistryError(pin_missing) for unpinned sources
- [Phase 11]: 11-05: errors.run_cli merges payload_extra so validate failures print structured issues with exit 2
- [Phase 11]: 11-05: G4 flags only existing firstparty files; KG hook reports not_available without the kg module
- [Phase 11]: 11-07: full bge-m3 digest lives once as BGE_M3_567M_DIGEST; EMBEDDER_SPECS references the constant so the acceptance grep counts exactly 1
- [Phase 11]: 11-07: OllamaEmbedder.verify returns the pinned spec digest in EmbedderStatus; embed_documents requires prompt_eval_count as non-negative int only when batch_size == 1
- [Phase 11]: 11-07: non-allowlisted internal paths raise ConfigError invalid_value before any transport call; error messages are static strings without the host URL
- [Phase 11]: 11-07: spec_fingerprint golden literals pinned (bge-m3 d04b25a9, fake 69a6d525); golden-literal rule — edit only in the commit that deliberately changes spec fields
- [Phase 11]: 11-10: TOOL_VERSION fetch-1.0.0; staged names page.html/PMC<digits>.xml/terms.json; credential scrub in stage() choke point
- [Phase 11]: 11-12: SectionDecision.rule_index scoped to its own list (sections vs excluded_sections); kind disambiguates, RuleUsage tracks both sets
- [Phase 11]: 11-12: match depth = path length / prefix component count / components to first-occurrence end; all comparisons on clean_text, case-sensitive
- [Phase 11]: 11-12: NormalizationError sites use message == reason with machine-only detail (unknown_heading detail is the joined path)
- [Phase 11]: 11-12: term_overrides keys are clean_text names so bundle lookup compares cleaned forms on both sides
- [Phase 11]: 11-09: BYT registry URL stays the luatvietnam page with replace-on-acquisition note (no verified .gov.vn host exists); dictionary entry carries the 31 API-verified terms, not approx 50
- [Phase 11]: 11-09: all 22 live entries drafted proposed/pending_acquisition with zero approval fields until the student instructs (D-15)
- [Phase 11-knowledge-base-corpus-kg]: 11-11: whole pin read-modify-write runs under raw_root/.lock-pin with the registry reloaded inside (fixes lost update)
- [Phase 11-knowledge-base-corpus-kg]: 11-11: pin validates fully before touching the lock, so V12 refusals write nothing
- [Phase 11-knowledge-base-corpus-kg]: 11-11: only pin --file is CWD-relative; --original-file resolves at the repo root
- [Phase 11]: 11-13: group main selectors try alternatives in order so <main> wins over <body>
- [Phase 11]: 11-13: table rows join with '; ' because clean_text collapses newlines
- [Phase 11]: 11-13: JATS licence check fail-closed (missing/differing/extra-CC licence raises licence_mismatch)
- [Phase 11]: 11-13: FetchError not_jats converts to NormalizationError parse_error at the normaliser boundary
- [Phase 11]: 11-18: term/table standalone chunks never merge and never take overlap (rule 2 unconditional over rules 6-7)
- [Phase 11]: 11-18: chunk topic is first block topic, labels sorted union; spans trim boundary whitespace; token estimates via Fraction(str(factor))
- [Phase 11]: 11-19: KgIssue subclasses RegistryIssue (ref aliases source_id) so validate_kg_tree output renders through the sources validate hook with no sources.py edit
- [Phase 11]: 11-19: task-label gate allows only tcga_nsclc_luad_lusc (labels == registry labels) on production registries, plus synthetic_task on fixture registries; ncit_version format-checked only (q2-evs)
- [Phase 11]: 11-14: shared match_heading_rule in normalizers/model.py (cleaned exact equality, re.search patterns, first rule wins) for both style-less formats
- [Phase 11]: 11-14: repeated-line removal needs count>=2 on >=2 pages; hyphen-ending lines join spaceless when de-hyphenation does not apply; PDF generator encodes cp1252
- [Phase 11-knowledge-base-corpus-kg]: 11-21: content_fingerprint hashes raw strings as UTF-8 with no NFC normalisation; utf8 test pins determinism only
- [Phase 11-knowledge-base-corpus-kg]: 11-21: IndexManifest nested structures are dict[str, Any] under a forbid-extra top level; schema_version tags defaulted
- [Phase 11]: 11-27: fixed fetch _check_final_host to allow efetch/api service hosts (Rule 1 bug); 14 real sources pinned, verify exit 0; KB-02 stays open for 11-28
- [Phase 11]: Pin-time loads tolerate missing pins (allow_missing_pins): the first pin of an active entry was unwritable
- [Phase 11]: A repo-method pin on a fixture source is valid V12 provenance; sources verify gains --allow-fixtures
- [Phase 11]: prepare_synthetic_knowledge pins in source_id order with fixed moments for byte-identical rebuilds; refuses production roots before any write
- [Phase 11-knowledge-base-corpus-kg]: 11-16: screening precedence — a section-excluded block that also hits layer-2 screening is recorded with the block reason, keeping dose/injection drops visible
- [Phase 11]: 11-17: sources check exits 0 with ok True whenever every source produced a state; unreachable is a reported finding, retraction/correction win over byte changes
- [Phase 11]: 11-17: sources diff normalises both sides in memory via normalize_raw_bytes; a licence-swapped JATS side uses an in-memory adjusted entry copy, extras still fail closed
- [Phase 11-knowledge-base-corpus-kg]: 11-20: compile_kg validates with allow_proposed=True, then skips proposed edges with kg_unreviewed_edges:<n>; retired edges compile evidence-free
- [Phase 11-knowledge-base-corpus-kg]: 11-20: kg_version is kg_ + sha256 over NFC canonical validated-model bytes; YAML formatting never changes it
- [Phase 11-knowledge-base-corpus-kg]: 11-20: synthetic registry template gains display_allowed:true (V7-consistent) so fixture evidence is quotable
- [Phase 11-knowledge-base-corpus-kg]: 11-20: find-quote human context goes to stderr, machine JSON to stdout; kg CLI shares one flag definition between standalone and umbrella parsers
- [Phase 11]: 11-22: coverage checks only sources holding >= 1 chunk; zero-chunk sources belong to the registry audit (warning for vanished fixture sources)
- [Phase 11]: 11-22: re-embed threshold dispatches on embedder.spec.provider (fake >= 1-1e-6, Ollama >= 0.999); vector-reuse skip via AuditInputs.reembed_skipped_reason
- [Phase 11]: 11-22: corpus report embeds audits as given, Decimal HALF_EVEN shares, synthetic render refused under docs/corpus/
- [Phase 11]: 11-23: default kg_path follows the build registry knowledge_dir so overrides resolve their own KG
- [Phase 11]: 11-23: verifying manifest pins 4 staged files; corpus_report.json joins the completed manifest after audits
- [Phase 11]: 11-23: publish is os.rename under the held lock after an existence check; os.replace never publishes
- [Phase 11]: 11-24: revoked_sources holds snapshot rows whose live entry is missing or has status revoked (both unusable at hydration)
- [Phase 11]: 11-24: Ollama matrix rows pair the manifest fake spec with a MockTransport so the spec half passes and the live verify half is isolated
- [Phase 11]: 11-24: schema_unsupported matrix row mutates payload_schema_version; index_format_version Literal would fail manifest parsing at check 2
- [Phase 11]: 11-25: Ollama builds arbitrate the GPU via gpu_session(device=cpu, purpose=kb_index_build, wait 60s) with unload-first embedding and CPU audit options
- [Phase 11]: 11-25: vector reuse scans every idx_ dir newest-first, verifies vectors-sha plus chunk-list-sha, copies vectors with vectors_reused_from and 0 embed calls, copies the source re-embed with skipped_reason unless reembed=True
- [Phase 11]: 11-25: SIGKILL at any publish stage or mid-embed leaves only tmp/lock with rebuild to the same idx_; read-only offline rebuild reproduces the reference idx_ (SC-3/XR-13 synthetic)
- [Phase 11-knowledge-base-corpus-kg]: 11-26: malformed active.json fails prune closed so the active index is never pruned blind (T-11-78)
- [Phase 11-knowledge-base-corpus-kg]: 11-26: lock reaping probes existing files only with non-blocking flock; non-POSIX reads locks as held
- [Phase 11-knowledge-base-corpus-kg]: 11-26: index search forwards argv to wsi_ai.retrieval.cli, exits 2 retrieval_unavailable when absent
- [Phase 11-knowledge-base-corpus-kg]: 11-26: NORMALIZER_VERSION pins every normalizers/*.py; PAYLOAD_SCHEMA pins the schema projection (D-43)
- [Phase 12]: Placeholder index.py/retriever.py raise honest unavailable errors until 12-05/12-07 implement them
- [Phase 12]: Seam rule enforced for runtime imports; errors.py trio (D-08) and config.py pattern import are declared test-pinned exceptions
- [Phase 12]: 12-09 gold tooling ships models, loader, generated D-42 labels and the find-quote/resolve/validate/split/freeze/stats CLI at I,S on mini fixtures; RET-05 stays open (shared with 12-10 authoring); no gold content authored
- [Phase 12]: 12-04: Task 2 verify used importlib.metadata instead of the plan's qdrant_client.__version__ (the module exposes no __version__); versions 1.19.1/3.7 and API surface confirmed directly.
- [Phase 12]: 12-04: NumpyVectorStore accumulates cosine in float64 and shares _order_and_cut with Qdrant so parity holds within 1e-5 by construction.
- [Phase 12-graphrag-retrieval]: 12-02: token-span enumeration keyed through the imported alias_key instead of literal key regexes (marker variants cannot match literally without duplicating R-31 logic)
- [Phase 12-graphrag-retrieval]: 12-02: XR-14 open leg proven through the knowledge_io seam until 12-05 re-runs it through the wrapper
- [Phase 12]: Wrap Phase 11 build_index (not build_synthetic_index) for the 4-source corpus; fixture assembly mirrors prepare_synthetic_knowledge shape with pin_file and fixed moments. — Wrap Phase 11 build_index (not build_synthetic_index) for the 4-source corpus; fixture assembly mirrors prepare_synthetic_knowledge shape with pin_file and fixed moments.
- [Phase 12]: Templates check reads knowledge_dir/queries/templates.yaml with a minimal structural reader; tests ship fixture templates, 12-03 authors the real file. — Templates check reads knowledge_dir/queries/templates.yaml with a minimal structural reader; tests ship fixture templates, 12-03 authors the real file.
- [Phase 12]: embedder_mismatch raised by the QueryEmbedder output guard; Ollama bad payloads surface as Phase 11 bad_response unmapped. — embedder_mismatch raised by the QueryEmbedder output guard; Ollama bad payloads surface as Phase 11 bad_response unmapped.
- [Phase 12]: RagIndex.synthetic taken from OpenedRagIndex (Phase 11 derives it via is_fixture_source); seam forbids direct registry import. — RagIndex.synthetic taken from OpenedRagIndex (Phase 11 derives it via is_fixture_source); seam forbids direct registry import.
- [Phase 12]: Fetch boundary carve-out: seam may import pin_file only (same 11-15 rationale, local repo pins, no network). — Fetch boundary carve-out: seam may import pin_file only (same 11-15 rationale, local repo pins, no network).
- [Phase 12-graphrag-retrieval]: 12-03: templates.py takes allowed topics/relations as caller arguments so it never imports wsi_ai.knowledge; seam gains lazy payload_topics()
- [Phase 12-graphrag-retrieval]: 12-03: formulate reads edge priority and node models from the KnowledgeGraph wrapper; forbidden re-check scoped to confidence facets, Subtype label strings and band strings
- [Phase 12-graphrag-retrieval]: 12-06: check 10 strips invalid KG signals and keeps vector-routed candidates (D-26 'the chunk leaves the KG list'); only routeless candidates drop with kg_evidence_invalid; fused scores stay frozen post-fusion.
- [Phase 12-graphrag-retrieval]: 12-06: check 2 defers via patch-and-revalidate so snippet_hash_mismatch and dosage_content stay reachable in check order (hash validators are whole-model errors with empty locations).
- [Phase 12-graphrag-retrieval]: 12-06: absent store payload maps to missing_metadata, absent chunks row to payload_drift, KG id absent from by_chunk_id to floor kg_evidence_invalid; budget refusal precedence per_source_cap, budget_items, budget_tokens; strict pass-1 facet-first with one drop record per chunk.
- [Phase 12-graphrag-retrieval]: 12-06: expand attributes nodes by min (depth, seed_rank, seed_id) via per-seed BFS, traversal hop is depth(source)+1, relation_priority defaults to the Phase 11 RELATIONS table through the seam.
- [Phase 12-graphrag-retrieval]: 12-07: retriever normalises the compiled index KG to the traversal wrapper itself (index.py untouched)
- [Phase 12-graphrag-retrieval]: 12-07: EvidencePack validates structure at parse time; content hash verifies through evidence_io, the single hash owner
- [Phase 12-graphrag-retrieval]: 12-07: no cross-phase edit for the Phase 11 stub flags gap; retrieval tolerates the separator form, exact SC-1 flag commands need a Phase 11-owned stub fix in 12-11
- [Phase 12-graphrag-retrieval]: 12-07: experiments spike-constraint failures are pre-existing dist-metadata drift, out of scope; nothing installed (T-12-SC)
- [Phase 12-graphrag-retrieval]: 12-08: golden packs build through the real retriever over make_index plus ScriptedQueryEmbedder with repo templates and NumpyVectorStore; timings zeroed for byte identity
- [Phase 12-graphrag-retrieval]: 12-08: regen_golden reaches Phase 11 only through the knowledge_io seam (seam gains compute_doc_id); snapshot rows are duck-typed namespaces
- [Phase 12-graphrag-retrieval]: 12-08: version_pins.json maps retriever_version/default_config_sha256 and qf_version/templates_sha256 with the 13 D-62 bump-plus-ADR discipline
- [Phase 12-graphrag-retrieval]: 12-08: RET-03/RET-04 boxes stay Pending per the shared-ID gate (12-11/12-12 and 12-12 unfinished); test_gdc_test_doubles one-off full-suite flake observed, unrelated

### Pending Todos

- 05-REVIEW.md re-review 2026-10-12 (commit bec5ff1, supersedes 3217c32): 0 critical / 10 warning / 6 info open — notably WR-01 argv path scrub incomplete (run_manifest), WR-03 test-lock access recorded before evaluation, WR-05 run_training overlap check slide-only, WR-06 live-check `lease_waited_s` always null, WR-09 AGENTS.md still says v1.0 "not started"; none defeats a Phase 5 success criterion (05-VERIFICATION.md). Fix with `/gsd-code-review 05 --fix` before Phase 7 real-data runs.
- Previous 05-REVIEW findings after `--fix` (2026-10-11, see 05-REVIEW-FIX.md / 05-REVIEW-DISPOSITION.md): 15 fixed; open for a design decision: WR-01 (test-lock honesty level is self-declared), WR-07 (same-process lease re-entry; current test pins lease_timeout), WR-09 second half (require a frozen protocol for TRAINED-ON-REAL — would break train_mil until Phase 7 freezes it), WR-11 policy (denylist on "test" vs strict fitted_on allowlist); IN-01..IN-04 not in scope. Behaviour change: classification_metrics now raises ValueError on non-finite probabilities (was brier/nll None).
- 05-REVIEWS.md (pre-planning cross-AI review) still says "re-review pending"; re-review against the executed plans or close it.
- 05-UAT.md is still `status: partial` (tests 13 CMU-1 real-cache pin and 14 live RUN-01 recorded as blocked); both are now covered (pin PASSED on this host, gpu_lease_live.json committed in 56c2160) — refresh it via `/gsd-verify-work 5`.
- 06-REVIEW.md: 0 critical / 10 warning / 6 info open (none changes the committed cohort, 06-VERIFICATION.md). WR-07 stale runbook (`docs/dataset-tcga-nsclc.md` still says download/QC pending and cites the pre-replacement cohort id; `experiments/README.md` banner) is the most visible; fix with `/gsd-code-review 06 --fix`.
- 06-SECURITY.md (verified, threats_open 0): six open non-blocking threats T-06-63..68 (CSV formula injection, GDC UUIDs in download CLI stdout, file name in a registry log, privacy scanner gaps, annotation classifier order, public TCGA identifiers in pre-Phase-6 committed files).
- Phase 05 security gate: no 05-SECURITY.md yet (secure-phase hook active) — run `/gsd-secure-phase 05`.

- Contracts reconciled 2026-09-29 (SUMMARY R-41..R-52; findings.json status `reconciled`). Re-review the affected scope after the executable plans exist.
- Generate executable plans for phases 6–18 (`/gsd-plan-phase <N> --reviews`) and review those artifacts; the cross-phase review covered context/plan breakdowns only.
- Phase 4 user actions are all done (Ollama pulls, constrained install, licence fetch, TCGA download approval, ADR-28..31 decisions on 2026-10-11).

### Blockers/Concerns

- [Review] The 19 cross-phase findings are reconciled at the planning level (R-41..R-52). Each acceptance check is a named test in a phase exit checklist and is proven only at execution. This is not execution approval.
- [Phase 13] Qwen2.5-7B swap risk OPEN (ADR-29 accepted-amended, D2 kept as q4_K_M): re-measure SPK-01 in a quieter window before Phase 13 sets its LLMSpec pins; fold in an Ollama RSS instrument check (the recorded 241 MB peak was accepted as recorded in UAT, 2026-10-12); q4_K_S is unmeasured.
- [Phase 6] RESOLVED 2026-10-14 at 06-18: user decisions Q-A/Q-B/Q-G = "default" (150 patients, --mag-policy auto → balance, Q-G no; pilot approved).
- [Phase 11] Q-C non-commercial confirmation for CC BY-NC knowledge sources (the CC-BY-NC ConvNeXtV2 weights were accepted for strictly non-commercial course use; ratified by the user 2026-10-12, 04-SECURITY.md).
- [Phase 4 follow-up] 04-REVIEW.md warnings open: WR-01 nested `*/data/` not git-ignored, WR-02/03 spike sanitizer gaps (mid-string paths, NaN), WR-04 WeasyPrint https-probe evidence + phase4-report §7 claim, WR-05 GDC stream byte caps — `/gsd-code-review 04 --fix`.
- [Phase 11] Q-D supervisor decision on Bộ Y tế 4825/QĐ-BYT (Art. 15); manual source acquisition.
- [Phase 13/15] Q-F native Vietnamese medical reviewer not yet assigned.
- [Phase 7] Close 05-REVIEW.md WR-01 (manifest path scrub), WR-03 (test-lock access before evaluation) and WR-05 (patient-level overlap in `run_training`) before the first real-data training run or held-out access.
- [Phase 7] Close 06-REVIEW.md WR-02/03 (privacy scanner fails open on some path shapes and container types), WR-04 and WR-08 (= 06-SECURITY T-06-64..66) before Phase 7 passes exception text and job payloads through `wsi_ai.privacy`; restart the backend so the slide registry sees the final cohort.
- [Env] `.env.example` is blocked for agents by a deny rule — the user must add new `WSI_*` settings.

## Deferred Items

| Category | Item | Status | Deferred At | Milestone |
|----------|------|--------|-------------|-----------|
| data-mgmt | Browser upload, dataset management, history (former Phase 6) | deferred | 2026-09-28 | v2.0 |
| model | Pathology foundation encoders, CPTAC external test, 300-patient cohort | deferred | 2026-09-28 | v2.0 |
| rag | SSE token streaming, reranker, guard model | deferred | 2026-09-28 | v2.0 |

## Session Continuity

**Stopped at:** Completed 12-08-PLAN.md

Last session: 2026-10-19T10:35:28.562Z
Source revision reviewed: `0968395d912461185c617c34bc1ac864871b4af5`.

- All 15 contexts are present with the completion markers from the previous revision round.
  `_context_status.json` is historical and stale; do not use it to rerun completed context agents.

- GSD `init.review` was run for phases 04–18, together with `roadmap analyze` and `validate health`.
- The original host review found 14 contract conflicts; Claude corroborated those and added five leads.
  The adjudicated register tracks 18 open findings and one known/deferred metadata issue (XR-19).
  Detailed evidence and acceptance checks are in `.planning/reviews/2026-09-29-cross-phase/findings.json`;
  each phase has an updated `NN-REVIEWS.md` handoff. No context or implementation fix was applied.

- Claude retry completed through `gsd-tools query review-lane invoke`; the raw response and original
  quota attempt are retained separately. Source inputs were unchanged. Claude saw the prior host
  report and inspected targeted sections; this round is **not blind consensus or execution approval**.

- Health: no errors; existing W019 for `.planning/OVERVIEW.vi.md` remains. No application tests were
  needed for review-only artifacts. The old issue files and `_crossphase_notes.md` remain until
  reconciliation is verified.

Update 2026-09-29 (reconciliation): six per-file-group agents plus orchestrator edits applied R-41..R-52 to all 15 contexts, ROADMAP (cross-track gates, plan bullets) and REQUIREMENTS (ENC-05). The temporary files `_context_status.json`, `*-REVIEW-ISSUES.json` and `_crossphase_notes.md` were removed; git history keeps them.

Update 2026-09-29 (Phase 4 planning): research → validation strategy → pattern map → planner → plan-checker (passed first iteration). The decision-coverage gate could not parse 04-CONTEXT `- **D-NN** …` bullets; they were normalized to the colon form (`- **D-NN:** …`, content unchanged) and the gate then passed 41/41. Post-planning gap analysis: 49/49 covered.

Phase 04 (2026-10-12): executed, code-reviewed, security-verified and UAT-passed; ADR-26..31 recorded.
Operator rule lifted by 06-01 (2026-10-12): D-49 display-name redaction is live and every GET route is privacy-scan-tested (D-50), so the backend/UI may run against `data/raw` with the TCGA spike slides present.

Phase 05 (`origin/phase05`, 2026-10-11): merged 05-11 and 05-03 (executor worktrees removed; `/.claude/worktrees/` ignored),
05-REVIEW.md code review (3 critical / 14 warning / 4 info), CR-01..03 and WR-03..14 fixed with tests (05-REVIEW-FIX.md,
05-REVIEW-DISPOSITION.md); UAT 41 passed, 2 blocked (CMU-1 real-cache pin needs this host's data/processed; 05-16 live RUN-01).
Suites on `phase05` (Windows host): src/ai 523 passed / 14 skipped; experiments 27 / 3; src/backend 97 / 17.

Merge 2026-10-12: `origin/phase05` merged into `planning/v1-clinicgraphrag`; only STATE/ROADMAP conflicted (progress lines kept from both).
Post-merge steps per 05-DECOUPLING.md: run all suites on this reference host (the CMU-1 pins in
`test_contract_regression_pins.py` must PASS, not skip); then 05-16 (live RUN-01 check, Ollama present here) and 05-17 (docs closure, its
`04-04-SUMMARY.md` precondition now holds); then `/gsd-verify-work 5`.
Phase 06 completed 2026-10-15: 22/22 plans; 06-VERIFICATION.md passed 4/4 (independent MD5 re-hash, OpenSlide + MPP on 150/150, loaders with files present); UAT 1/1 passed (manual review provenance: AI-assisted, user-confirmed); 06-SECURITY.md verified (71 threats, 65 closed, 6 open below the high threshold); code review 0/10/6 open.
Phase 05 completed 2026-10-12: post-merge suites on this host src/ai 577/1 skipped (CMU-1 real-cache pin PASSED), src/backend 153, experiments 237/1 skipped;
05-16 RUN-01 live check passed with qwen2.5:7b-instruct-q4_K_M (REAL-VERIFIED, user-approved); 05-17 docs closure (ADR-32..34); code re-review 0/10/6; 05-VERIFICATION.md passed 4/4, 12/12.
Resume file: None
