---
phase: 07
slug: baseline-mil-on-real-data-first-real-checkpoint
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-17
---

# Phase 07 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

Privacy note: no TCGA barcode, GDC UUID, internal `ext_` id, patient key or cohort id appears in this file. Run ids
and 12-hex sha prefixes only. Nothing under `data/`, `experiments/runs/` or the registered model directory was changed
by the audit.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| GDC (replacement downloads) → cohort | network data could change the frozen cohort | slide bytes, identifiers |
| Tool output, git-ignored run dirs and run JSON → SUMMARYs, docs, committed benchmarks | the last place an identifier could leak into git | counts, metric values, run ids, 12-hex prefixes only |
| Development set ↔ held-out test set (lock, split, run dirs) | test slides must never reach training, refit, analysis or registration | slide ids, patient keys, test hash |
| Real evidence → committed pre-registration (protocol v1/v2/v3, ADR-36..38) | rules and thresholds become fixed; editing them after seeing an outcome would be p-hacking | protocol YAML, sha chain |
| CV run dir → refit (E, T, lr, recipe) | the refit must use the CV run's recipe and a run that proves a clean lock | config copy, shas, best epochs |
| Training config → checkpoint contract | which weights a registered model carries (`restore_best`) | contract fields |
| Refit run → trusted registry (one-way; the V0 that Phase 16 tests) | only a completed, guard-passed, clean, unaccessed v3 refit is registrable | weights sha, contract, card |
| Run manifests + contract → public model card → API → browser / screenshot | the card is served by named fields and shown in the app; numbers become user-facing strings | honesty level, CV estimate, calibration, held-out status |
| Test suites → `data/processed`, `data/models` | tests must not mutate real data or the registry | tmp copies only |
| 07-32 Outcome block → requirement status | the one place a BAS-04 closure could be claimed without evidence | verbatim user replies |

---

## Threat Register

Plan-time register: all 32 plans carry a `<threat_model>` (154 rows, 123 unique ids; the supply-chain item T-07-SC
repeats across plans). Verified by the `gsd-security-auditor` at `asvs_level: 1` with file:line evidence, executed
probes against the committed protocol files and the registered V0 artefacts, and read-only runs of the relevant test
modules. All 29 SUMMARY "Threat Flags" sections report no new surface (07-18, 07-22 and 07-29 have no such section).

| Threat ID | Category | Component | Severity | Disposition | Mitigation (plan) | Evidence | Status |
|-----------|----------|-----------|----------|-------------|-------------------|----------|--------|
| T-07-58 | Tampering | silent cohort change | high | mitigate | replacements only via add-failure + loop + verify, user approval, full rerun before the freeze | cohort yaml/manifest unchanged since phase base `19cd0710b287`; 07-01 reply `approve-run-only`, 150/150 ok, no replacement | closed |
| T-07-59 | Information Disclosure | pasted tool output | medium | mitigate | counts, codes and slide_ids only; 07-05 removed UUIDs from download.py output | 07-01 SUMMARY counts/codes only; identifier scan of phase dir, docs, benchmarks clean | closed |
| T-07-60 | Denial of Service | multi-hour GPU hold | medium | mitigate | user approval, lease, exit 5 on contention, resume by cache hits | 07-01 approval + GPU lease; exit 5 `prepare_features.py:1004-1006`; resume by cache hits | closed |
| T-07-SC | Tampering | package installs | low | accept | none \|\| 07-03: none (decimal is stdlib) \|\| 07-05: none in this plan \|\| 07-06: none (SciPy already declared) \|\| 07-07: no scikit-learn; SciPy already declared \|\| 07-12: none (no npm install) \|\| 07-16: no install in this plan (CONTEXT user action 8) \|\| 07-24: none (no install) \|\| 07-25: none (stdlib only) | accepted risk AR-07-01 | closed |
| T-07-69 | Tampering | protocol freeze without consent | high | mitigate | blocking-human decision before any commit | 07-02 reply `approve-executor-commits`; commit `4d8aa67` records the approval | closed |
| T-07-70 | Tampering | split substitution | high | mitigate | --verify byte comparison, sha pinned in a committed config, git-clean preflight | `freeze_cv_split.py:199` never overwrites; `cv_freeze.py:324` byte-compare verify; split sha pinned (`cv_common.py:382-383`); git-clean check `cv_common.py:866` | closed |
| T-07-71 | Information Disclosure | test membership in SUMMARY | medium | mitigate | counts and hash prefixes only | 07-02 SUMMARY counts and 12-hex prefixes only; scan clean | closed |
| T-07-16 | Spoofing | model card for a different checkpoint | high | mitigate | weights_sha256 equality in validate and load (None on mismatch) | `model_card.py:464-465` validate, `:545-546` load returns None; `test_model_card.py:540,549` | closed |
| T-07-17 | Information Disclosure | model card content | high | mitigate | scan_public_payload forbid_internal_ids=True, URLs only in three fields | `model_card.py:445` `scan_public_payload(url_fields=URL_FIELDS, forbid_internal_ids=True)`; `test_model_card.py:492` | closed |
| T-07-18 | Tampering | calibrated-ness drift across consumers | medium | mitigate | one model_confidence rule, no calibrated key anywhere (tests) | `results.py:31` single `model_confidence` rule; no `calibrated` key (`test_inference.py:188,203`, `test_analysis_api.py:300,346,353,386`) | closed |
| T-07-19 | Repudiation | confidence strings differ across surfaces | low | mitigate | one formatter + shared case file with ICU/float trap rows | `results.py:45` Decimal half-up formatter; `confidence_format_cases.json`; `test_confidence_format.py:35-56`; UI renders backend strings (`AnalysisPanel.tsx:343-373`) | closed |
| T-07-12 | Information Disclosure | committed pilot benchmark | high | mitigate | role labels + aggregates + artifact_ref; assert_public_json delegate; key-tree test vs PHASE7_PILOT | `cohort_batch.py:396-475` role labels + `artifact_ref`; `:113` `assert_committed_json_clean`; `test_benchmark_json_hygiene.py:70-91` | closed |
| T-07-13 | Information Disclosure | redact_error | high | mitigate | token-based replacement of paths, file names, barcodes, UUIDs; scan of the result in tests | `cohort_batch.py:300-328` token-based redaction; `test_cohort_batch.py:342` | closed |
| T-07-14 | Tampering | cohort_extractions_v1.json | medium | mitigate | canonical bytes + sidecar; refuse different pins (CohortExtractionsConflict) | `cohort_batch.py:590,632-683` canonical bytes, sidecar, `CohortExtractionsConflict`; `test_cohort_batch.py:518-558`; `test_prepare_features_batch.py:624` | closed |
| T-07-15 | Repudiation | failure routing | low | mitigate | typed codes, REPLACEABLE_CODES pinned to the Phase 6 map | `cohort_batch.py:243,274,285` `REPLACEABLE_CODES`; `test_cohort_batch.py:329` | closed |
| T-07-08 | Information Disclosure | privacy walker (sets, mapping proxies, bytes) | high | mitigate | full container dispatch, TypeError on unknown types (Task 1) | `privacy.py:194-216` full container dispatch, `TypeError` on unknown types; `test_privacy.py:201,231,236`; probe executed | closed |
| T-07-09 | Information Disclosure | PATH_LIKE gaps (label:/abs, ../, file://) | high | mitigate | broadened alternatives with legit-text regression tests (Task 1) | `privacy.py:83-97` `PATH_LIKE`; `test_privacy.py:175`; probe executed | closed |
| T-07-10 | Information Disclosure | download.py stdout (= T-06-64) | medium | mitigate | slide_ids and counts only, stdout scan in tests (Task 2) | `download.py:25-26,129,242-244` counts and slide_ids only; `test_tcga_nsclc_download_cli.py:429` | closed |
| T-07-11 | Information Disclosure | slide registry log (= T-06-66) | medium | mitigate | exception class only (Task 2) | `slide_registry.py:88` exception class only; `test_registry.py:76` | closed |
| T-07-20 | Tampering | CI computation | medium | mitigate | delegation to Phase 5 stats only; hand-computed test | `cv_analysis.py:52-53,279` delegation only; `test_cv_analysis.py:120` hand-computed | closed |
| T-07-21 | Information Disclosure | run dir contents | high | mitigate | scan_run_dir parts (i)+(ii) over every text file incl. checkpoints | `cv_analysis.py:584-642` `scan_run_dir` (checkpoints included), used at `run_cv.py:377`, `refit_model.py:499-506`, `analyze_cv.py:424-427`; `test_cv_analysis.py:424-480` | closed |
| T-07-22 | Repudiation | scan findings | low | mitigate | findings carry file + pointer + kind only | `cv_analysis.py:635-642` findings carry file, pointer and kind only | closed |
| T-07-23 | Information Disclosure | metadata warnings / bias JSON | medium | mitigate | warnings carry counts only; outputs keyed by level names and slide_id (registry use only), never patient_id | `bias.py:20,79,135-141` counts-only warning; patient column never read | closed |
| T-07-24 | Repudiation | hidden confounders | medium | mitigate | flags list above 0.60, per-fold site assertion, missing level kept explicit | `bias.py:522,566` flags > 0.60; `:576,585` per-fold site assertion; `:54,568` explicit `missing` level | closed |
| T-07-25 | Denial of Service | probe runtime | low | mitigate | 30-minute projection guard with recorded 5-fold fallback (Discretion) | `bias.py:333,375-381` 30-minute guard with recorded `method_reason` | closed |
| T-07-26 | Tampering | cv_split_v1.json | high | mitigate | Phase 5 canonical bytes + sidecar; --verify byte comparison; refuse overwrite; dataset/registry/protocol sha checks | `splits.py:1229-1250` refuses overwrite; `cv_freeze.py:324` byte verify; `cv_common.py:382-402`; `test_cv_freeze.py:306,322,359` | closed |
| T-07-27 | Tampering | held-out membership | high | mitigate | one call over the full dataset; test ids derived from split == test; test hash identical under sensitivity | `cv_freeze.py:180` one call over the full dataset; `assert_frozen_split` held-out membership + test hash; `test_cv_freeze.py:77,271` | closed |
| T-07-28 | Information Disclosure | split file / manifest | medium | mitigate | patient_keys only (write_cv_split scan); label-free scan of the freeze run dir | `splits.py:1178` `_assert_no_raw_patient_ids`; `freeze_cv_split.py:248` label-free scan; `test_cv_freeze.py:142` | closed |
| T-07-29 | Elevation of Privilege | --out path | low | mitigate | must resolve inside splits_dir() (exit 2) | `freeze_cv_split.py:157-158` `--out` confined to the splits dir (exit 2); `test_cv_freeze.py:359-360` | closed |
| T-07-30 | Information Disclosure | stdout, report rows, error text | high | mitigate | slide_id-only output; redact_error; check_prepare_report before writing; label-free scan of the run dir | `prepare_features.py:824` slide_id-only output, `:417` redact, `:965` `check_prepare_report` before write, `:696` scan | closed |
| T-07-31 | Information Disclosure | committed pilot JSON | high | mitigate | build_pilot_benchmark + assert_public_json; hygiene guard; synthetic runs refused in experiments/benchmarks/ | `prepare_features.py:543-551` synthetic refused in `experiments/benchmarks`, `:764-780` `assert_public_json`; `test_prepare_features_batch.py:545` | closed |
| T-07-32 | Denial of Service | GPU contention | medium | mitigate | gpu_session before CUDA, exit 5 on busy, no CPU fallback, --allow-cpu explicit | `prepare_features.py:797-812` session before device, `cpu_fallback_refused` unless `--allow-cpu`, exit 5; `test_prepare_features_batch.py:306-309` (residual: review WR-06) | closed |
| T-07-33 | Tampering | CWD-relative writes | medium | mitigate | defaults from wsi_ai.runtime.paths, relative args against repo_root(), CWD test | `prepare_features.py:227-230` repo-root resolution; foreign-cwd CLI test `test_prepare_features_batch.py:299-309` | closed |
| T-07-34 | Tampering | cohort_extractions_v1.json | medium | mitigate | written only when all ok; conflict → exit 3; requires the full partition | `prepare_features.py:257` full partition required, `:975-981` only when failed == 0, conflict exit 3; `test_prepare_features_batch.py:624` | closed |
| T-07-35 | Tampering | run_cv_unit test guard | high | mitigate | TestAccessRefused before run_training (D-03(c)); spy test | `runner.py:560` guard before `run_training`; spy tests `test_cv_runner.py:77,118-126,169-174` (residual: review WR-02, latent) | closed |
| T-07-36 | Tampering | protocol amendment | high | mitigate | check_amendment, record_pilot_g refuses re-record and foreign pilot copies; training_defaults sha | `protocol.py:344,358,641-670`; chain check `[]` on the committed files | closed |
| T-07-37 | Denial of Service | GPU lease ownership | medium | mitigate | units never acquire; GpuLeaseConfigError without a held caller lease | `runner.py:533` `GpuLeaseConfigError`; `test_cv_runner.py:298-311` | closed |
| T-07-38 | Information Disclosure | unit report / OOF rows | medium | mitigate | patient_key only, registry-profile check before write | `runner.py:491-509` `patient_key` only, `:615` registry-profile check before the report write; `test_cv_runner.py:195-209` | closed |
| T-07-39 | Information Disclosure | /api/models card summary | medium | mitigate | named summary fields only from a validated card; no raw card, no paths | `analysis_service.py:418-436` named fields only; `test_analysis_api.py:285` | closed |
| T-07-40 | Spoofing | stale card shown for a new checkpoint | medium | mitigate | load_model_card returns None on sha mismatch → null fields | `analysis_service.py:159` + `model_card.py:545`; `test_analysis_api.py:313`; `test_model_card.py:549` | closed |
| T-07-41 | Tampering | real data/processed and data/models | medium | mitigate | copies into tmp; data_root-based skip checks; R-40 | `test_phase7_real_tcga.py:20-28,106-118` tmp copies and `data_root()`; autouse conftests | closed |
| T-07-42 | Information Disclosure | API bodies with TCGA names | high | mitigate | D-35 scan of /api/slides, metadata, /api/models, result | `test_phase7_real_tcga.py:98,171-174` D-35 scans; real test 1 passed (07-32) | closed |
| T-07-43 | Spoofing | confidence shown as calibrated when it is not | medium | mitigate | modelConfidence mirror of the Python rule; tag chosen only from it | `api.ts:390` mirror rule, `AnalysisPanel.tsx:419-420`; vitest `:208-241` | closed |
| T-07-44 | Repudiation | misleading wording (severity, diagnosis, detection) | medium | mitigate | heading disclaimer, scope line, wording assertion + static string check | `AnalysisPanel.tsx:26-31` wording constants; `AnalysisPanel.test.tsx:64,250-260` | closed |
| T-07-45 | Information Disclosure | rendering identifiers | low | accept | the panel renders only API fields already scanned by D-35 | accepted risk AR-07-02 | closed |
| T-07-46 | Tampering | held-out test access | high | mitigate | dev filter before resolve_bags; run_cv_unit guard; lock read by test_set_sha256, count must be 0; legacy lock → 3; end-of-run scan → test_ids_absent | `run_cv.py:201,213,920`; `cv_common.py:629-649` legacy lock exit 3, count must be 0; `run_cv.py:377` end scan; `test_run_cv.py:1341,1360` | closed |
| T-07-47 | Tampering | pre-registration bypass | high | mitigate | check_preregistration (v2, amendment, defaults sha, shared hparams, git-clean) before any training | `cv_common.py:807-876` invoked at `run_cv.py:420,907` and in `refit_model.py` before training; `test_run_cv.py:209,1058,1084,1214` | closed |
| T-07-48 | Tampering | split substitution | high | mitigate | split sha pinned in the committed config, checked at start and end; no split copy in the run dir | `cv_common.py:377-383` pin; `run_cv.py:365-372` no split copy in the run dir; end re-check `run_cv.py:491,963`, `refit_model.py:473` | closed |
| T-07-49 | Denial of Service | GPU | medium | mitigate | one gpu_session per invocation; exit 5 on busy; no CPU fallback | `run_cv.py:329,938` one session per invocation, `:145-147` exit 5; config `device: cuda`; `test_run_cv.py:379` (residual: review WR-06) | closed |
| T-07-50 | Elevation of Privilege | --resume path traversal | medium | mitigate | resolve_run_dir (direct child of the runs dir) → exit 2 otherwise | `run_cv.py:893` + `paths.py:199-222` `resolve_run_dir`; `test_run_cv.py:281` | closed |
| T-07-51 | Information Disclosure | run files | medium | mitigate | scan_run_dir parts (i)+(ii); manifest data.source not a file name | `run_cv.py:377-396` scan; manifest `data.source` is `cohort` | closed |
| T-07-52 | Information Disclosure | committed pilot JSON | high | mitigate | assert_public_json + assert_committed_json_clean + hygiene test before commit | `scan_committed_json(tcga_resnet_pilot.json)` returns `[]`; hygiene tests | closed |
| T-07-53 | Information Disclosure | SUMMARY text | medium | mitigate | role labels, codes and aggregates only in the SUMMARY | 07-14 SUMMARY role labels and aggregates only; scan clean | closed |
| T-07-54 | Denial of Service | GPU / RAM | medium | mitigate | user approval, gpu_session lease, no parallel suites | 07-14 reply `approve`, lease held, no parallel suites | closed |
| T-07-55 | Information Disclosure | REPORT.md / analysis JSON | medium | mitigate | registry profile before writing; report rendered from aggregates; forbid_internal_ids scan test | `analyze_cv.py:116-141` `_write_json`, `_checked_report`; `test_cv_analysis.py:597` | closed |
| T-07-56 | Repudiation | mislabelled estimates | medium | mitigate | synthetic banner vs model-selection label, tested; no "better" | `analyze_cv.py:372`; `cv_analysis.py:63,66`; `test_cv_analysis.py:560` | closed |
| T-07-57 | Tampering | inputs swapped after training | medium | mitigate | split and registry shas re-checked against run_manifest.inputs | `analyze_cv.py:187-199,218-219` sha re-check against `run_manifest.inputs` (no dedicated test; the plan named none) | closed |
| T-07-01 | Tampering | run_training set check | high | mitigate | patient-level assert_partitions_disjoint on distinct partitions (Task 1); tests with two slides of one patient | `runner.py:194-225` `assert_partitions_disjoint`; `test_runner_hardening.py:62-90` | closed |
| T-07-02 | Repudiation | train_mil held-out gate | medium | mitigate | report + manifest always written after a grant, status granted_evaluation_failed (Task 3) | `train_mil.py:470-476` `granted_evaluation_failed`; `test_train_mil_contracts.py:389-393` | closed |
| T-07-02b | Tampering | legacy train_mil on the cohort (test peeking) | high | mitigate | D-03(d) deny-by-default before any run dir or bag resolution; exit 4 (Task 3) | `train_mil.py:317-340,384` deny before run dir or bags (exit 4); `test_train_mil_contracts.py:477,487,517` | closed |
| T-07-03 | Tampering | refit calibration block | medium | mitigate | contract.validate refuses fitted_on naming test before save (Task 1 test) | `checkpoint.py:496-500`; `test_checkpoint_v11.py:413` | closed |
| T-07-04 | Information Disclosure | TrainingDivergedError / PatientLeakageError messages | low | mitigate | messages carry stage names and patient keys only, asserted in tests | `runner.py:82-95` stage only; `test_runner_hardening.py:70-73` `pat_` keys only | closed |
| T-07-61 | Tampering | lr choice | high | mitigate | select_learning_rate only; v1 + clean-commit checks before the pilot; check_amendment == [] after recording | `run_cv.py:420,509,608`; `check_amendment(v1, v2) == []` | closed |
| T-07-62 | Elevation of Privilege | --record-pilot-g path | low | mitigate | resolve_run_dir (direct child of the runs dir), kind pilot_g_v0 | `run_cv.py:586` `resolve_run_dir` + kind check | closed |
| T-07-63 | Repudiation | pilot numbers read as performance | low | mitigate | pilot label in pilot_g.json; no REPORT.md for pilot runs | `run_cv.py:251` label; pilot path never writes REPORT.md | closed |
| T-07-64 | Spoofing | card for the wrong checkpoint | high | mitigate | weights sha equality, refit manifest must list the checkpoint, card written into the tmp copy | `register_model.py:201-208` refit manifest must list model_id and weights sha, `:344-347` card written into the tmp copy; real V0 sha equality verified | closed |
| T-07-65 | Tampering | registry overwrite | medium | mitigate | existing target → exit 3 (unchanged); checkpoint.json never modified | `register_model.py:309-310` exit 3; `test_refit_register.py:862` | closed |
| T-07-66 | Tampering | refit on test data | high | mitigate | run_refit test-id guard; dev-only refit split from the frozen file; scan → test_ids_absent | `runner.py:683`; frozen dev-only refit split; `refit_model.py:499-506` scan; real manifest `test_ids_absent: true` | closed |
| T-07-67 | Repudiation | shortcut-inflated estimate | medium | mitigate | exit 8 above 0.95 without a stored note | `register_model.py:81,266-273` exit 8; `test_refit_register.py:296` | closed |
| T-07-68 | Elevation of Privilege | --run-dir / --cv-run paths | low | mitigate | assert_run_dir_allowed / resolve_run_dir | `register_model.py:185-186`; `refit_model.py:374,408` | closed |
| T-07-05 | Tampering | test suites vs data/processed, data/models | high | mitigate | WSI_PROCESSED_DIR/WSI_MODELS_DIR tmp in all autouse fixtures (Task 1) | autouse fixtures `src/ai/tests/conftest.py:189-209`, `experiments/conftest.py:16-36`, `src/backend/tests/conftest.py:103-123` | closed |
| T-07-06 | Information Disclosure | run_manifest command.argv | medium | mitigate | total token-aware scrub + write-time absolute-path guard (Task 3) | `run_manifest.py:257-285` total argv scrub, `:375,409` write-time guard; probe executed | closed |
| T-07-07 | Repudiation | protocol freeze vs template tests | medium | mitigate | template fixture; manifest records live status (Task 2) | `run_manifest.py:358` live status; template fixture; tests pass | closed |
| T-07-72 | Information Disclosure | docs | medium | mitigate | no identifiers; cohort id read from the YAML by reference; Phase 6 docs scan | no cohort id or identifiers in Phase 7 docs; `test_datasets_docs.py:142` | closed |
| T-07-73 | Repudiation | exit-code drift between docs and code | low | mitigate | table copied from cv_common constants and the plan summaries | `DEV_GUIDE.md:144-153` exit table matches `cv_common.py:89-96` and `register_model.py:76-80` | closed |
| T-07-74 | Tampering | lr / protocol after pilot | high | mitigate | record-pilot-g + check_amendment == []; user-approved commit; git-clean preflight | commit `0c0033c` holds only the protocol and shared-hparams files; `check_amendment == []` | closed |
| T-07-75 | Tampering | held-out access | high | mitigate | lock count 0 before/after, test_ids_absent true, XR-01 key equality checked | CV manifest count 0, `lock_after` 0, `test_ids_absent: true`; `cv_common.py:629-649` | closed |
| T-07-76 | Repudiation | estimate mislabelled | medium | mitigate | REPORT label and "accessed 0 times" asserted | `cv_analysis.py:63`; `test_cv_analysis.py:560` | closed |
| T-07-77 | Denial of Service | GPU hours | medium | mitigate | user approval, one lease per invocation, resume | 07-21 approval; one lease (`run_cv.py:938`) | closed |
| T-07-78 | Spoofing | registered card vs weights | high | mitigate | register validates sha equality; load_model_card check in verify | `register_model.py:201-208`; `model_card.py:464,545`; real V0 weights sha matches card and `checkpoint.json` | closed |
| T-07-79 | Tampering | test-institution predictions | high | mitigate | D-04 dev slide only; real test picks dev; instructions forbid test slides | `test_phase7_real_tcga.py:70-79` picks partition `dev` only | closed |
| T-07-80 | Information Disclosure | API bodies, logs, screenshot | medium | mitigate | D-35 privacy scan; no backend logs pasted; screenshot cropped to the panel | D-35 scans; 07-32 SUMMARY pastes no logs; screenshot cropped, ids masked | closed |
| T-07-81 | Tampering | registry overwrite | medium | mitigate | precondition: target absent; register refuses existing (exit 3) | `register_model.py:309-310`; 07-32 precondition (target absent) | closed |
| T-07-82 | Information Disclosure | docs/phase7-report.md | medium | mitigate | aggregates only; privacy scan in verify; acknowledgement from constants | `docs/phase7-report.md` aggregates only; acknowledgement from the constant; scan clean | closed |
| T-07-83 | Repudiation | rounded-up requirement levels | medium | mitigate | levels copied from evidence; BAS-04 and the TODO blockers follow the Outcome-block branch, checked in Task 1 and Task 2 verify; honesty prohibition | `REQUIREMENTS.md:179,560`; `TODO.md:221` (BAS-04 L·R matches the 07-32 Outcome); `phase7-report.md` §6-7 | closed |
| T-07-120 | Repudiation | XR-03 exception hidden or widened | medium | mitigate | commit-subject check of every trainer.py change since the phase base plus a diff check (size bound, every hunk names the opt-in, no change to counter, scheduler, class weights or imports) | only `c1163fb` touches `trainer.py` (+12/-2); other XR-03 files untouched since the phase base | closed |
| T-07-121 | Tampering | downstream phases planned against protocol v2 | medium | mitigate | dated additions-only notes in 09/16 CONTEXT pointing to ADR-38 | `09-CONTEXT.md:21`, `16-CONTEXT.md:113-114`, additions only (`d07c431`) | closed |
| T-07-123 | Repudiation | locked D-28/D-29 contradicting protocol v3 | low | mitigate | dated additions-only notes in 07-CONTEXT under D-28, D-29 and the XR-03 exit line | `07-CONTEXT.md:581,594,1276` | closed |
| T-07-84 | Tampering | trainer default behaviour (CV path) | high | mitigate | default True; pinned-history and restore-best tests unchanged and green; to_dict records the flag | `trainer.py:102,294` default True; `test_trainer_final_weights.py:74`; pinned-history tests pass | closed |
| T-07-85 | Repudiation | which epoch's weights were kept | medium | mitigate | best_epoch = kept epoch; restore_best in contract training.config and report | `trainer.py:294-297` `best_epoch` is the kept epoch; `runner.py:337,349`; `test_trainer_final_weights.py:123-149` | closed |
| T-07-86 | Tampering | protocol content beyond cv.refit | high | mitigate | check_refit_amendment compares every other key; chain check v1 → v2 → v3 | `protocol.py:398-452,455-473`; chain check `[]` | closed |
| T-07-87 | Tampering | guard thresholds tuned after the refit | high | mitigate | canonical block in code + canonical=True for real cohorts; committed in 07-31 before the refit | `refit_rule.py:100-119`; `cv_common.py:777-788` canonical for real cohorts; `register_model.py:159`; committed block equals canonical | closed |
| T-07-88 | Spoofing | an untrained checkpoint passing as trained | high | mitigate | four fail-closed checks on the kept weights; boundary tests | `refit_rule.py:251-321` four fail-closed checks; boundary/undefined probes; `test_refit_rule.py:128` | closed |
| T-07-91 | Repudiation | held-out status vs lock count (CR-01) | high | mitigate | not_yet_evaluated requires 0; build refuses non-zero manifests | `model_card.py:204-219,508-523`; `register_model.py:116-127`; `run_cv.py:535,970`; `test_model_card.py:266-279` | closed |
| T-07-92 | Spoofing | card describing another model (WR-06) | medium | mitigate | description and architecture derived from and validated against the contract | `model_card.py:128,473-477`; `test_model_card.py:357,434` | closed |
| T-07-93 | Information Disclosure | card text | medium | mitigate | existing scan_public_payload(forbid_internal_ids=True) unchanged; new text is generated from numbers only | `model_card.py:445` scan unchanged; limitation text built from numbers (`:158-179`) | closed |
| T-07-94 | Tampering | over-confident display from an at-bound T (WR-02) | medium | mitigate | at_bound must be false in a trained card | `model_card.py:493-494`; `register_model.py:219`; `refit_model.py:432`; `test_model_card.py:303` | closed |
| T-07-95 | Tampering | v3 content or CV copy | high | mitigate | chain check with byte shas of both run copies; canonical block for real cohorts; git-clean before recording | `protocol.py:485-563`; `cv_common.py:728-774` byte-sha chain; `run_cv.py:676` git-clean; shas match | closed |
| T-07-96 | Repudiation | completed manifest after a lock change (CR-01) | high | mitigate | status decided before writing; refused statuses; loader refuses non-zero counts | `run_cv.py:535,970`; `cv_common.py:1171-1180`; `test_run_cv.py:1341,1389` | closed |
| T-07-97 | Tampering | path traversal through --record-refit-rule | medium | mitigate | resolve_run_dir (direct child of experiments_runs_dir(), R-25), exit 2 otherwise | `run_cv.py:659` `resolve_run_dir` | closed |
| T-07-98 | Spoofing | untrained checkpoint marked completed | high | mitigate | guard verdict decides the status; exit 9; completed written last | `refit_model.py:475-488`, `:595` exit 9, `:598` `completed` written last; `test_refit_register.py:490,541,556` | closed |
| T-07-99 | Repudiation | lock count changed during refit (CR-01) | high | mitigate | lock compared before the manifest; refused_test_lock; exit 4 | `refit_model.py:475` lock compared before the manifest, `refused_test_lock`, exit 4; `test_refit_register.py:511` | closed |
| T-07-100 | Tampering | refit config differs from the CV run's (WR-05) | medium | mitigate | RECIPE_KEYS comparison, exit 3; protocol copy rule for v3 | `refit_model.py:191-215,237-239`; `test_refit_register.py:621` | closed |
| T-07-101 | Tampering | at-bound temperature shipped (WR-02) | medium | mitigate | refused before the lease; flags carried into the contract | `refit_model.py:432-436` refused before the lease, `:287-309` flags carried; `test_refit_register.py:585,601` | closed |
| T-07-102 | Tampering | test ids in the refit sets | high | mitigate | existing D-03(c) guard in run_refit before training (unchanged) | `runner.py:683` guard before `run_training`, unchanged | closed |
| T-07-103 | Spoofing | uninformative or pre-v3 checkpoint registered | high | mitigate | guard verdict required and recomputed; v3 rule required; canonical thresholds for real runs | `register_model.py:152-177,159,214-215` verdict required and recomputed, v3 rule required, canonical thresholds for real runs; `test_refit_register.py:686-811` (adjacent: review CR-01) | closed |
| T-07-104 | Repudiation | card says not evaluated while lock was touched (CR-01) | high | mitigate | both manifests' counts must be 0 before any write | `register_model.py:116-127,211-212`; `model_card.py:317-321`; `test_refit_register.py:737` (residual at L2+: review WR-01) | closed |
| T-07-105 | Information Disclosure | dry-run stdout | low | mitigate | the card already passed scan_public_payload(forbid_internal_ids=True) | `register_model.py:320-337` validated card before printing | closed |
| T-07-106 | Tampering | partial registry copy | low | mitigate | copytree inside the try; tmp removed on failure (IN-06) | `register_model.py:341-353`; `test_refit_register.py:866` | closed |
| T-07-107 | Repudiation | displayed confidence differs from the specified rule (WR-07) | medium | mitigate | backend strings from format_confidence_percent; tested trap values | `analysis_service.py:439-452`; confidence-format trap cases | closed |
| T-07-108 | Denial of Service | panel crash on a null CV mean (WR-08) | medium | mitigate | finite guards; vitest case | `AnalysisPanel.tsx:392-398`; vitest `:313-324` | closed |
| T-07-109 | Spoofing | trained model shown without honesty context (WR-08) | medium | mitigate | explicit no-card line | `AnalysisPanel.tsx:40,376-383`; vitest `:329-333` | closed |
| T-07-110 | Information Disclosure | new API fields | low | mitigate | strings only ("82.1%"); privacy scan tests of the API unchanged and green | `schemas/analysis.py:165-168` strings only; backend privacy tests pass | closed |
| T-07-111 | Tampering | rule or thresholds tuned to a refit outcome | high | mitigate | committed before the refit; back-test mismatch stops the plan; user approval | `c5627c6` precedes the refit run; 07-31 back-test; reply `approve-executor-commits`; committed block equals canonical | closed |
| T-07-112 | Tampering | v3 content beyond cv.refit | high | mitigate | written by record_refit_rule; chain check; committed file equals the checked bytes | `check_refit_amendment(v2, v3) == []`, `changed_keys: [cv.refit]`, committed file clean | closed |
| T-07-113 | Information Disclosure | ADR-38 text | medium | mitigate | counts and values only; test_datasets_docs identifier scan | ADR-38 (`DECISIONS.md:1386`); `test_datasets_docs.py:142`; scan clean | closed |
| T-07-114 | Tampering | evidence run dirs | medium | mitigate | read-only; sha prefixes before and after | 07-31 evidence sha prefixes identical before and after | closed |
| T-07-115 | Spoofing | uninformative or halted refit registered | high | mitigate | guard verdict required; negative check on the halted run into a scratch dir with --dry-run | `register_model.py:152-177`; 07-32 negative check on the halted refit (exit 7, nothing written); `test_refit_register.py:686-711` | closed |
| T-07-116 | Tampering | registry overwrite | medium | mitigate | precondition target absent; register refuses an existing target (exit 3) | `register_model.py:309-310`; `test_refit_register.py:862` | closed |
| T-07-117 | Tampering | test-institution predictions | high | mitigate | D-04 dev slide only; the real test picks a dev slide; instructions forbid test slides | `test_phase7_real_tcga.py:70-79`; 07-32: no test-institution slide used | closed |
| T-07-118 | Information Disclosure | API bodies, logs, screenshot, SUMMARY text | medium | mitigate | D-35 privacy scan; no backend logs pasted; screenshot cropped to the panel; SUMMARY scan before every commit; the extraction id only in the checkpoint message | 07-32 SUMMARY scan (0 `ext_` ids); screenshot cropped, ids masked; no logs pasted | closed |
| T-07-119 | Repudiation | refit figures read as performance | medium | mitigate | label on every refit figure; card qualifications reviewed at the checkpoint | 07-32 SUMMARY labels every refit figure; card limitations reviewed at the checkpoint (residual: review WR-04) | closed |
| T-07-122 | Repudiation | app check claimed without the user seeing it | medium | mitigate | blocking-human Task 4; reply recorded verbatim in the Outcome block; CONFIRMED only for the reply "confirmed" with the screenshot; 07-23 closes BAS-04 only on CONFIRMED | 07-32 Outcome block: reply `confirmed` verbatim + screenshot; `REQUIREMENTS.md:560` | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-07-01 | T-07-SC | Tampering via package installs (low). No Phase 7 plan installed a package: no `requirements*`, `pyproject`, `package.json` or lock file changed in `19cd0710b287..HEAD`. | User (all 32 plan threat registers, `accept` disposition) | 2026-10-17 |
| AR-07-02 | T-07-45 | Identifier display in the analysis panel (low). The panel renders only API fields already covered by the D-35 privacy scans (`test_phase7_real_tcga.py:171-174`); the real-V0 screenshot shows internal ids only as a masked placeholder. | User (07-12 plan threat register, `accept` disposition) | 2026-10-17 |

*Accepted risks do not resurface in future audit runs.*

---

## Recommended Follow-Ups (non-blocking)

These are code-review findings (`07-REVIEW.md`, 2026-10-17) adjacent to registered threats. None leaves a declared
mitigation absent at ASVS L1, so none changes a status above.

- **Review CR-01, adjacent to T-07-103, T-07-88, T-07-64:** `register_model.py --allow-synthetic` (a tests-only flag)
  skips the honesty-level check (`register_model.py:229`), and `model_card.py:383` hard-codes `TRAINED-ON-REAL`, so
  a SYNTHETIC-TESTED run could get a TRAINED-ON-REAL card, and the canonical-threshold clause of T-07-103 is bypassable
  on that path. The real registry holds only the genuine V0. Fix before Phase 9 registers more models; if a false
  honesty claim is treated as high severity, register it as a new threat first.
- **Review WR-01, residual of T-07-104:** registration checks held-out access only from the two run manifests and never
  re-reads the live lock (no lock file exists today, so the card's claim is true). Re-read the lock at registration
  before Phase 16; at L2/L3 this mitigation would count as partial.
- **Review WR-05:** card numbers come from mutable `analyze_cv` outputs, and `--n-boot` is not checked against the
  pre-registered B at registration.
- **Review WR-03:** `git_dirty: true` on the V0 card and run manifests (caused by the tracked `.planning/milestone.lock`);
  the CV and refit ran at different commits and the card records only the refit commit.
- Latent residuals with no status change: WR-02 (test-id guard default-open; `build_cv_context` sets `locked`),
  WR-06 (`device: auto` CPU fallback; the committed config uses `device: cuda`), WR-04 (API/UI omit the refit and
  temperature-transfer qualifiers that the card carries), WR-08 (`scan_run_dir` with empty needles; all callers pass
  test ids), IN-03 (the halted v2 refit dir still reads `completed`; the register gate refuses it, exit 7).

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-17 | 123 unique (154 plan rows; 121 mitigate: 47 high, 60 medium, 14 low; 2 accept) | 123 | 0 (0 blocking) | `gsd-security-auditor` via `/gsd-secure-phase 07` (ASVS 1, block_on high; L1 file:line evidence, executed probes, read-only test runs) |

Test runs during the audit: `src/ai` 17 modules exit 0; `experiments` 9 modules 192 passed with 1 flaky failure
(`test_refit_register.py::test_register_dry_run_writes_nothing` compares `created_at` at one-second resolution and
passed 3/3 on rerun; not a mitigation gap); backend `test_analysis_api`, `test_registry`, `test_tcga_redaction`
passed; vitest `AnalysisPanel.test.tsx` 14/14.

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-17
