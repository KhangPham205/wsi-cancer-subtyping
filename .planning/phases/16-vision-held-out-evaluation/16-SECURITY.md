---
phase: 16
slug: vision-held-out-evaluation
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-21
---

# Phase 16 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

Register authored at plan time: 103 threats (T-16-01..T-16-103) from the 29 plans' `<threat_model>` blocks, all disposition **mitigate** (54 high, 40 medium, 9 low). Verified by the gsd-security-auditor at ASVS L1 (with some L2-style placement checks), blocking on **high**, against the code and the real state, not the SUMMARY claims. No SUMMARY raised a new threat flag.

Abbreviations in the evidence column: ET `experiments/evaluate_test.py`; TET `experiments/tests/test_evaluate_test.py`; TL `src/ai/wsi_ai/evaluation/test_lock.py`; WD `src/ai/wsi_ai/evaluation/wording.py`; HO `src/ai/wsi_ai/evaluation/heldout.py`; MC `src/ai/wsi_ai/models/model_card.py`; UMC `experiments/update_model_card.py`; HR `experiments/heldout_report.py`. Line numbers refer to the code at commit 584ecc8.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| user approval → TestLock acquire | the irreversible step |  |
| run → committed report | aggregates leave the private tree |  |
| run → trusted registry cards | user-visible model claims |  |
| generated text → REPORT, card, API, UI | every held-out sentence originates here |  |
| attention library → held-out report and card | the numbers EVV-02 publishes |  |
| predictions.jsonl → metrics.json | the only held-out numbers that reach the card |  |
| feature caches → model input | the bags every held-out number is computed from |  |
| CLI argument → access-record path | where the evidence of an access is written |  |
| development set → auxiliary seed refits | must never include a test slide |  |
| test process → real repository data | tests must never reach the real lock, runs, report or cards |  |
| paper PDF → committed reference values | the numbers our results are shown next to |  |
| held-out run → registered model card → API/UI | the card is what users see |  |
| plan file and CLI arguments → evaluation state machine | untrusted input reaches the lock decision |  |
| preflight → TestLock | must stay read-only before the unlock |  |
| predictions → calibration, strata, comparisons, card block | numbers and words that reach the report and card |  |
| registry, run dirs and caches → access-set membership | decides what will touch the test |  |
| app inference results → evaluation path | the parity reference |  |
| model card on disk → API body → browser | public payload |  |
| members on disk → frozen subject | what the single access covers |  |
| development split → seed refits | must stay test-free |  |
| API JSON → rendered UI | a malformed or tampered card must not show numbers |  |
| frozen subject → TestLock | the single, irreversible access |  |
| test features → predictions and metrics | held-out data enters the run dir |  |
| card view JSON → DOM | user-visible honesty |  |
| /api/models JSON → AnalysisPanel | user-visible held-out number |  |
| post-unlock code changes → reported results | forking paths after the test is seen |  |
| evaluation grant → attention stage | the only route to held-out attention |  |
| git-ignored run → committed docs/vision-heldout-report.md | data leaves the private tree |  |
| held-out run → trusted model registry | the user-visible card |  |
| test suites → real repository state | the last automated stage before the real plans |  |
| documentation → operator actions | a wrong runbook can cause a second access |  |
| real development data → rehearsal | read only, development slides only |  |
| user decision → frozen plan | the plan that the single access will follow |  |
| development training → auxiliary members | test-free by construction |  |
| frozen subject → the unlock | what the single access covers |  |
| existing grant → attention stage | held-out attention under the same access |  |
| real app screens → committed screenshots | visual evidence leaves the private tree |  |

---

## Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation | Status | Evidence |
|-----------|----------|-----------|----------|-------------|------------|--------|----------|
| T-16-92 | Elevation of Privilege | an unlock without consent | high | mitigate | blocking decision checkpoint; one-way reversibility gate; reply recorded | closed | code gate: `--confirm-unlock` required (ET:2754-2766, TL:202-206); process: reply recorded verbatim in 16-01-SUMMARY.md:114 |
| T-16-93 | Tampering | a second access through a retry | high | mitigate | retry only with the same subject (idempotent); `--new-test-access` forbidden in this plan; lock listing check | closed | one run, exit 0; real lock count 1, single access with is_new true (manifest run record); retry path = same subject (TL:195-199); executor logs `16-01-lockstatus` and `16-29-lock` both count 1; auditor did not read the lock |
| T-16-94 | Information Disclosure | identifiers in the committed SUMMARY | medium | mitigate | aggregates only; privacy scan before saving | closed | no real identifier in any Phase 16 SUMMARY (tracked-file scan: 0 test slide ids, 0 test patient keys, 0 barcodes in phase 16 artifacts); SUMMARY 16-01 holds subject/test-set sha prefixes and full subject digest (not an identifier) |
| T-16-95 | Repudiation | decisions made after seeing the test | high | mitigate | no plan, member, threshold or temperature change allowed; reruns only via approved gap closure | closed | git: after the unlock commit (14:05 +07) the only code changes are test-only (66a0d1a, 4fa30c3); plan, members, thresholds, temperature untouched; reruns [] in the manifest |
| T-16-98 | Information Disclosure | identifiers in the committed report | high | mitigate | publish scan (16-22) and the verify re-scan before commit | closed | publish scan HR:1337-1349 + auditor re-scan of the committed report (0 findings) and of all tracked files (0 test ids). NOTE: WR-03 |
| T-16-99 | Repudiation | cards changed without consent or with an unreviewed shortcut | high | mitigate | blocking decision with dry-run cards; exit 8 without a note | closed | code: exit 8 (UMC:448-457); process: dry-run cards reviewed, reply recorded verbatim in 16-02-SUMMARY.md:154; shortcut review not triggered (V4 ROC-AUC below 0.95) |
| T-16-100 | Spoofing | a card updated for the wrong weights | high | mitigate | update_model_card full-sha binding (16-23); load_model_card verify | closed | UMC:322-345 full-sha binding; 6/6 real cards pass `load_model_card`, prefix = checkpoint weights, card = after-copy |
| T-16-01 | Repudiation | a held-out label printed with a stale or hard-coded count | high | mitigate | `held_out_label` takes the count as an argument and rejects counts below 1; tests at counts 1 and 2 | closed | WD:198-210 `held_out_label` takes the count as an argument, `minimum=1` at :206; test_evaluation_wording.py (pass). Real: all 6 cards and the published report render `test accessed 1 time(s)`. NOTE: WR-01 (count source = run manifest) needs a 2nd access to bite |
| T-16-02 | Tampering | comparison text that ranks variants at n≈30 | high | mitigate | wrapper over `comparison_wording(family="descriptive")`; `check_heldout_text` raises on D-30 patterns | closed | WD:220-254 wrapper over `comparison_wording(family="descriptive")`, `check_heldout_text` WD:279; used at HO:734; auditor re-ran `check_heldout_text` on the published report and REPORT.md: ok |
| T-16-03 | Information Disclosure | an identifier inside generated label text | low | mitigate | the label holds counts only; privacy-scan test | closed | label is counts only (WD:207-210); privacy scan of published report and 6 cards: 0 findings (auditor re-run) |
| T-16-04 | Elevation of Privilege | a test-split parameter or lock import added to the library (second route to held-out data) | high | mitigate | split-agnostic guard test kept green; no `split`/`label_csv`/`slide_ids` parameters | closed | attention_checks.py:3-5 and attention_probes.py:6-7: no split/label_csv/slide_ids parameter, no lock import (grep clean); guard test test_attention_checks.py:305 (pass) |
| T-16-05 | Repudiation | randomisation that silently changes across runs | medium | mitigate | determinism test per seed; RNG unchanged and recorded as a deviation | closed | test_heldout_attention.py::test_randomisation_deterministic_per_seed_parent_untouched (pass); scheme and amendment recorded ET:3162, report section 10 |
| T-16-06 | Tampering | undefined statistics reported as 0 | medium | mitigate | `(None, reason)` convention; constant-vector and 1-patch tests | closed | attention_checks.py:62-80 `spearman` returns (None, reason); test_attention_checks.py:77-89 (pass) |
| T-16-07 | Tampering | a second resampler or unpaired indices making comparisons unpaired | medium | mitigate | one `cluster_bootstrap_indices` call shared by all members; spy test | closed | HO:155-166 one `stats.cluster_bootstrap_indices` call; ET:2578 called once, indices reused by every member and pair (HO:670-738) |
| T-16-08 | Tampering | slide-level resampling inflating precision (two slides per patient) | high | mitigate | one-slide-per-patient assertion (ValueError) | closed | HO:135-152 `_sorted_rows` raises ValueError unless one slide per patient (R-09) |
| T-16-09 | Repudiation | undefined statistics shown as numbers | medium | mitigate | null + reason; `allow_nan=False` test | closed | HO:226-236, 311-316 null + reason; `_write_json_atomic` uses `allow_nan=False` (ET:1544) |
| T-16-10 | Tampering | mixed-extraction or misaligned parts fused silently | high | mitigate | pin + sibling extraction check and `check_features_compatibility` → `misaligned_features` | closed | batch_predict.py:97-115 pin + sibling extraction check and `check_features_compatibility` -> misaligned_features; real preflight_coverage: 30/30 ok, 0 misaligned |
| T-16-11 | Spoofing | held-out numbers produced by a different code path than the app | high | mitigate | same `MILPredictor` and chunk size; parity test ≤ 1e-5 | closed | batch_predict.py:225-226 same `MILPredictor`/chunk; ET:1377-1430 parity gate; real parity 4.8e-07 vs tol 1e-3; test_inference.py (pass) |
| T-16-12 | Denial of Service | CUDA initialised without the lease | medium | mitigate | `auto` refused; the caller owns `gpu_session` (R-26) | closed | batch_predict.py:182-197 resolved `auto` refused; ET:1297-1316 caller owns `gpu_session`, exit 5 |
| T-16-13 | Tampering | unsafe checkpoint deserialisation | medium | mitigate | `load_checkpoint` (`weights_only`, SHA verified) only | closed | batch_predict.py:225 `load_checkpoint`; checkpoint.py:536 `weights_only=True`; SHA verified (ET:893-916) |
| T-16-14 | Tampering | path traversal through relpath | medium | mitigate | PurePosixPath validation + resolved-target containment check before any write | closed | TL:244-257 PurePosixPath checks, TL:270-278 resolved-target containment before mkdir/write; test_test_lock.py:303,323 (pass) |
| T-16-15 | Information Disclosure | a seed refit trained on test slides | high | mitigate | `refit_from_cv_run` uses split.refit only and scans its run dir with `check_test_ids=True`; V0 refused | closed | refit_model.py:515, 640-642 (split.refit only, `scan_run_dir(check_test_ids=True)`); run_ablation.py:2217 and ET:1897 refuse V0 |
| T-16-16 | Repudiation | changed Phase 7 default refit seed | medium | mitigate | default-unchanged pin test | closed | refit_model.py:515 `seed=None` keeps split.refit.seed; TET::test_seed_refit_changes_weights_default_seed_unchanged (pass) |
| T-16-17 | Tampering | a test acquiring the real held-out lock | high | mitigate | WSI_* pointed at tmp; `real_dirs_unchanged` snapshot guard located from `__file__` | closed | heldout_world.py:407-409 checkout located from `__file__`, :451 `guard_real_state`; conftest.py:47-60; all 110 targeted tests passed with the guard |
| T-16-18 | Repudiation | trained-provenance fixtures mistaken for evidence | medium | mitigate | tmp-only, docstring label, never written outside tmp | closed | heldout_world.py:398-403 `_require_tmp` refuses anything inside the checkout; docstring label heldout_world.py:12 |
| T-16-19 | Tampering | git commands with injected arguments | low | mitigate | fixed argv lists, no shell | closed | fixed argv, no shell: cv_common.py:673-693, run_manifest.py:106-121; grep `shell=True\|os.system` over experiments/ and wsi_ai/backend: none |
| T-16-20 | Tampering | mistranscribed paper values | medium | mitigate | pdftotext source recorded; row-count and best-row tests against CONTEXT values | closed | paper_reference_values.yaml:1-9 records `pdftotext -f 15 -l 19`; test_paper_reference_values.py:43,84,94 (pass) |
| T-16-21 | Repudiation | paper values read as comparable to ours | medium | mitigate | `comparable: false`, modality and protocol notes on every entry (test) | closed | 61 entries, each `comparable: false` with modality and protocol_note, 0 `comparable: true`; HR:321-335 refuses a comparable entry |
| T-16-22 | Tampering | unsafe YAML loading | low | mitigate | `yaml.safe_load` only | closed | `yaml.safe_load` only (ET:368, HR:304); grep `yaml.load(` over experiments/ and the Phase 16 modules: none |
| T-16-23 | Spoofing | a held-out block for other weights | high | mitigate | member prefix must equal the card's weights prefix; `load_model_card` sha check | closed | MC:914-916 member prefix must equal the card prefix; MC:996 weights sha check in `load_model_card`; 6/6 real cards prefix equal to checkpoint weights |
| T-16-24 | Information Disclosure | identifiers or paths in the card block | high | mitigate | whole-card `scan_public_payload(..., forbid_internal_ids=True)`; rejection tests | closed | MC:593-596 whole-card `scan_public_payload(url_fields, forbid_internal_ids=True)`; auditor re-run on the 6 real cards: 0 findings, 0 validator errors |
| T-16-25 | Denial of Service | a 1.2 dual-path card failing validation and vanishing from the API | medium | mitigate | 1.1-or-1.2 gates; load test | closed | MC:641-649 1.1-or-1.2 gates; test_model_card.py (pass) |
| T-16-26 | Repudiation | access count misreported | medium | mitigate | count ≥ 1 rule; once-phrase rejected above 1 | closed | MC:849-857 count>=1 and once-phrase rejected above 1. NOTE: WR-01 (count taken from the manifest, no lock cross-check) is latent: needs a counted 2nd access, which the tooling cannot prepare (KNOWN-LIMIT-A) |
| T-16-27 | Tampering | an uncommitted or edited plan steering the evaluation | high | mitigate | `git_tracked_and_clean` (exit 3), also in fixture mode; plan sha in subject and manifest | closed | ET:1656-1663 `_git_check` (called ET:1695, 1853; also in fixture mode) over cv_common.py:673-693; plan sha in the access subject (ET:2210) and manifest |
| T-16-28 | Information Disclosure | preflight spending the test (acquire as a probe) | high | mitigate | read-only `access_count()`; spy test; no `.acquire(` in this plan | closed | single acquire caller ET:2809; preflight reads `access_count()` only (ET:1701, 819); TET:419 spy test; real preflight recorded count 0 |
| T-16-29 | Tampering | a split re-serialised or re-folded to open a second lock counter | high | mitigate | lock keyed by test_set_sha256; split sha is provenance (exit 3); legacy-name refusal | closed | TL:111,126 key = test_set_sha256; ET:811-816 legacy split-sha-named lock refused (exit 3); TET:435, :2064; test_test_lock.py:233 |
| T-16-30 | Tampering | run dir resolved outside experiments/runs (not git-ignored) | medium | mitigate | `resolve_run_dir` (exit 2) | closed | `resolve_run_dir` (ET:1510-1512, 1848), RunDirError -> exit 2 (ET:3810); TET:447 |
| T-16-31 | Tampering | unsafe YAML | low | mitigate | `yaml.safe_load` and required-key validation | closed | ET:368 safe_load, ET:313-353 required-key validation |
| T-16-32 | Spoofing | fixture mode writing into the real lock or runs dir | high | mitigate | checkout-located directory check (exit 2) | closed | ET:1495-1504 `check_fixture_dirs` (checkout from `__file__`), ET:742-743 real cohort refused; TET:484 (pass); TET:469 not run by auditor (real-path guard) |
| T-16-33 | Tampering | temperature fitted on the test | high | mitigate | checkpoint T only; monkeypatched fit raises in the test | closed | HO:478-554 no fitting path, T read from the checkpoint; test_heldout_eval.py monkeypatched-fit test (pass) |
| T-16-34 | Repudiation | over-claiming from n≈30 comparisons | high | mitigate | descriptive wording only; McNemar and paired ΔAUC with CIs; small-n note | closed | HO:734 + WD:220-254 descriptive wording only; HO:1117-1119 small-n note; published report passes `check_heldout_text`, 0 ranking words |
| T-16-35 | Information Disclosure | barcodes in strata or comparison outputs | high | mitigate | patient_key only; scan test with TCGA-Z fixtures | closed | HO:462-466, 581 refuse non-`pat_` keys; real run dir and published report: 0 barcodes, 0 UUIDs |
| T-16-36 | Tampering | H2 comparator re-chosen on the test | medium | mitigate | read from Phase 9 comparisons.json (test) | closed | HO:761-775 H2 comparator read from Phase 9 comparisons.json |
| T-16-37 | Spoofing | a registered model that is not a frozen member | high | mitigate | full weights sha alias check (exit 3); deployed must alias frozen:V4 | closed | ET:1081-1095 full-sha alias check, deployed must alias frozen:V4; TET:531, 549 (pass) |
| T-16-38 | Information Disclosure | a member trained on a test slide | high | mitigate | provenance-derived id sets and test_ids_absent flag (exit 3) | closed | ET:1100-1174 `check_leakage` (provenance ids, test_ids_absent); real preflight 36/36 and freeze 38/38 checked, 0 overlap, all source runs absent |
| T-16-39 | Tampering | evaluation numbers diverging from the app | high | mitigate | parity ≤ 1e-3 on a development slide (exit 3); plan device, never auto | closed | ET:1377-1430; plan tolerance 1e-3 (heldout_eval.yaml:49); real max diff 4.8e-07; plan device, never auto |
| T-16-40 | Information Disclosure | identifiers caught only after the unlock | high | mitigate | sanitisation dry run before the lock (exit 3) | closed | ET:1278-1293 dry run before the lock (called ET:1728); real: 1080 records, 0 findings. NOTE: covers metadata records only; QC-CSV strata fields and the deployed card are first read after acquire (CR-02 part 1); real run scan clean |
| T-16-41 | Denial of Service | missing features treated as GPU contention | medium | mitigate | exit 6 with distinct reasons (XR-12) | closed | ET:1191-1235 exit 6 with distinct reasons; TET:633, 653 (pass) |
| T-16-42 | Information Disclosure | raw card fields or digests leaking into API bodies | high | mitigate | explicit named projection; 12-hex scrubbing; full privacy scan tests | closed | screening_service.py:99-110, 137-143, 240-270 and analysis_service.py:627-652 named-key projection, digests cut to 12 hex; test_analysis_api.py/test_screening_api.py (pass) |
| T-16-43 | Tampering | torch imported into the API process | medium | mitigate | import guard test unchanged | closed | test_analysis_api.py:982-985 torch-not-imported guard (pass) |
| T-16-44 | Information Disclosure | a real-data test creating the lock file | medium | mitigate | read-only `access_count()`; no acquire anywhere in backend tests | closed | test_phase16_heldout_card.py:12-13, 64-66: lock read only via `access_count()`, no acquire in backend tests (grep) |
| T-16-45 | Tampering | a checkpoint or recipe added after the freeze | high | mitigate | access set written once (refuse overwrite); 20 recipes frozen; subject sha recorded | closed | ET:2274-2278 write-once access set; ET:2154-2184 20 recipes; real access set 38 members/20 recipes, subject recorded in manifest |
| T-16-46 | Information Disclosure | seed refits trained on test slides | high | mitigate | split.refit only; leakage check over seed members at freeze; aux-only run dirs | closed | ET:2283 `check_leakage` over seed members; seed refits via `refit_variant_with_seed`; real freeze `n_leakage_checked` 38 |
| T-16-47 | Denial of Service | GPU contention handled by silent CPU fallback | medium | mitigate | gpu_session; exit 5 gpu_busy test | closed | ET:1975-1991 `gpu_session`, exit 5 `gpu_busy`; TET:1227 (pass) |
| T-16-48 | Tampering | a corrupt member checkpoint frozen | medium | mitigate | full `load_checkpoint` (SHA verified) at freeze (exit 3) | closed | ET:2284-2288 full `load_checkpoint` per member at freeze (exit 3) |
| T-16-49 | Spoofing | a card for other weights or a synthetic card showing held-out numbers | high | mitigate | client guard (weights, honesty, label, count) mirrors the validator; synthetic state | closed | heldOut.ts:47-84 six-rule client guard, HeldOutBlock.tsx:76-77, AnalysisPanel.tsx:582-606; heldOut.test.ts:89-161 (vitest pass). NOTE: IN-05, rule 5 skipped when a prefix is absent; the validated card path always carries it (MC:914-916) |
| T-16-50 | Repudiation | a missing value displayed as 0 | medium | mitigate | na on null/non-finite; tests | closed | heldOut.ts:89-118 `safeNumber/safeInteger` -> n/a for null/non-finite; heldOut.test.ts (pass) |
| T-16-51 | Tampering | over-claiming wording in new strings | medium | mitigate | TS banned-pattern mirror test over every new value | closed | heldOut.ts:265-278 mirror patterns; heldOut.test.ts:404-422 over every EN/VI value (pass) |
| T-16-52 | Tampering | a second access from a rebuilt subject | high | mitigate | subject read from test_access_set.json, never rebuilt; idempotent restart test | closed | ET:2380-2402 subject read from disk, ET:2411-2425 live members must equal frozen, ET:2968 `access_subject(document)`; TL:195-199 same subject = same access; TET:1693; real manifest subject = freeze subject = access record subject |
| T-16-53 | Elevation of Privilege | first real access without explicit confirmation | high | mitigate | `confirm_first_access=--confirm-unlock`; exit 4 test on the trained-provenance world | closed | ET:2754-2766 + ET:2976 `_check_first_access`, TL:202-206 refusal; TET:1483 (pass); acquire only reached with `--confirm-unlock` |
| T-16-54 | Denial of Service | access spent, then a crash leaves nothing | medium | mitigate | atomic publish; restart is idempotent (is_new false) | closed (accepted risk AR-16-01) | Planned pieces present and tested (staging, scan, metrics.json moved last; ledger written right after acquire; same-subject restart). Defeatable by CR-01, CR-02, WR-04, WR-05 (see Review-finding overlap). Accepted by the user; hardening goes to the gap plan. |
| T-16-55 | Information Disclosure | barcodes or absolute paths in run files | high | mitigate | patient_key only; scan_run_dir + assert_no_absolute_paths (exit 3) | closed | ET:1544 `assert_no_absolute_paths`, ET:2711-2750 staging scan + `scan_run_dir`, ET:2942-2947 post-publish scan; real run dir: 0 barcodes, 0 UUIDs, 0 absolute paths; manifest scan clean (25 and 27 files) |
| T-16-56 | Tampering | HDF5 group path injection via member ids | low | mitigate | member_key restricted to `[A-Za-z0-9_.-]` | closed | ET:2362-2367 `member_key` charset; TET:1766-1769 (pass) |
| T-16-57 | Denial of Service | GPU contention mistaken for data error or silently on CPU | medium | mitigate | exit 5 before acquire; spy test | closed | ET:2979-2980 GPU context entered before `_acquire_access`; TET:1506 (pass) |
| T-16-58 | Spoofing | numbers rendered for a malformed or mismatched card | high | mitigate | heldOutGuard; S5 alert with no numbers (test) | closed | heldOut.ts:47-84, HeldOutBlock.tsx:76-95 S5 alert without numbers; ModelCard.test.tsx (pass) |
| T-16-59 | Information Disclosure | identifiers in the rendered block | high | mitigate | 12-hex prefixes only; DOM scan test | closed | backend 12-hex projection + ModelCard.test.tsx:74, 748 DOM scan (pass); 24 UAT PNGs: 0 identifier strings, 0 metadata chunks, 2 viewed |
| T-16-60 | Tampering | over-claiming UI copy | medium | mitigate | banned-pattern test over the rendered block | closed | ModelCard.test.tsx:776-783 banned patterns over the rendered block (pass) |
| T-16-61 | Tampering | HTML injection through backend prose | low | mitigate | React text nodes only; no dangerouslySetInnerHTML | closed | grep `dangerouslySetInnerHTML` over src/frontend/src: none; React text nodes only |
| T-16-62 | Spoofing | numbers for a synthetic or malformed card | high | mitigate | panel guard; synthetic and fallback tests | closed | AnalysisPanel.tsx:582-606, 629-630 panel guard, synthetic decided first; AnalysisPanel.test.tsx (pass) |
| T-16-63 | Repudiation | the held-out estimate read as a CV number | medium | mitigate | separate block line in --text plus the caption naming both estimates | closed | AnalysisPanel.tsx:647, 671-672 separate block line + caption; en.ts:328-332 names both estimates |
| T-16-64 | Repudiation | silent re-computation after seeing the test | high | mitigate | versioned test/rerun_<n>/, reruns[] with reason, commit and files changed; access-1 outputs immutable | closed | ET:2955-2965 outputs never overwritten (exit 2), ET:3045-3146 `_rerun` into test/rerun_<n>/ with reruns[] (reason, commit, files); real manifest reruns [] and no rerun_ dir; TET:1823. NOTE: restart path re-evaluates in place (CR-02/WR-05), recorded in lock evaluations[] only |
| T-16-65 | Tampering | a model change presented as a rerun | high | mitigate | reruns reuse the frozen subject; any new subject needs --new-test-access with a reason (exit 4 otherwise) | closed | ET:3059, 3067, 3073-3079 rerun reuses frozen subject, `no_recorded_access`; TL:207-210 new subject needs `--new-test-access` + reason; TET:1987 (pass) |
| T-16-66 | Tampering | a second lock counter via split re-folding | high | mitigate | lock keyed by test_set_sha256; XR-01 invariance test | closed | TL:111, 126 key = test_set_sha256; TET:2064 and test_test_lock.py:233 invariance (pass) |
| T-16-67 | Tampering | git argument injection in files_changed | low | mitigate | fixed argv, no shell | closed | ET:2866-2886 fixed argv, `-z`, commits hex-validated before git |
| T-16-68 | Elevation of Privilege | attention granted the first (or a second) access | high | mitigate | read-only subject check first (exit 4); acquire only with new_access False, confirm False; spy test | closed | ET:235-244 attention takes neither `--confirm-unlock` nor `--new-test-access`; ET:3594-3602 read-only subject check first (exit 4); ET:3645-3651 `confirm=False`, is_new impossible; TET:2191, 2426 (pass); real attention_access is_new false, count 1 |
| T-16-69 | Elevation of Privilege | a second route via the Phase 10 CLI | high | mitigate | no import or subprocess of attention_checks.py (spy + grep) | closed | ET:109 library import only (no experiments/attention_checks.py import; only subprocess is git ET:2878); TET:2193-2279 spies; experiments/attention_checks.py:16-20 itself refuses the test split |
| T-16-70 | Tampering | extra randomisation stages after the freeze | medium | mitigate | recipes only from derived[]; tampered set changes the subject (exit 4) | closed | ET:3481-3493 recipes from `document["derived"]` only; tampered set = other subject -> exit 4; TET:2390 (pass) |
| T-16-71 | Repudiation | attention numbers read as explanation | medium | mitigate | four caveats and the deletion wording in the file (test) | closed | ET:3151-3159 four caveats + deletion wording; real attention_checks.json holds 4 caveats and the deletion wording; TET:2297 (pass) |
| T-16-72 | Information Disclosure | identifiers or paths in the committed report | high | mitigate | aggregates-only render; full `scan_public_payload(forbid_internal_ids=True)` before write (exit 3) | closed | HR:1337-1349 + :1367 full `scan_public_payload(forbid_internal_ids=True)` before any write (exit 3); published report re-scanned by auditor: 0 findings; no test slide id or test patient key in any tracked file (1477 files). NOTE: WR-03 confirmed in the published file (see warnings): n and class counts of levels with n<5 are printed |
| T-16-73 | Repudiation | a synthetic run published as performance | high | mitigate | publish refuses SYNTHETIC-TESTED (exit 2); banner rule | closed | HR:1356-1360 `synthetic_run_refused` (exit 2) before any render; banner rule HR:1285-1295 |
| T-16-74 | Tampering | over-claiming or paper-comparability wording | medium | mitigate | `check_heldout_text`; not-comparable labels test | closed | HR:1296-1305 `check_heldout_text`; paper rows end `p. N, not comparable` (63 occurrences in the published report); load_paper_values HR:321-335 |
| T-16-75 | Tampering | --run-dir path traversal | medium | mitigate | `resolve_run_dir` (exit 2) | closed | HR:1353 `resolve_run_dir`; main HR:1409-1411 exit 2; test_report_and_card_cli_refuse_run_dir_outside_experiments_runs (pass) |
| T-16-76 | Spoofing | held-out numbers written into another model's card | high | mitigate | full weights sha match to a frozen member (exit 3) | closed | UMC:322-345 `bind_member` full-sha match to a frozen member (exit 3), weights file hashed UMC:289-309; test_update_model_card_weights_mismatch_exit_3 (pass) |
| T-16-77 | Tampering | a half-written or invalid card | medium | mitigate | validate a temp copy with load_model_card, then os.replace; exit 7 leaves the file unchanged | closed | UMC:488-530 temp sibling dir validated by `load_model_card`, then `os.replace`; exit 7 leaves the card; test_update_model_card_card_that_does_not_load_exit_7 (pass) |
| T-16-78 | Repudiation | a shortcut-triggered result published without review | medium | mitigate | exit 8 without a note | closed | UMC:448-457 exit 8 without `--shortcut-review-note`; test_update_model_card_requires_shortcut_note_when_triggered (pass). NOTE: WR-06, threshold hard-coded 0.95 = plan value today |
| T-16-79 | Tampering | checkpoint or weights modified (inference_id drift) | medium | mitigate | sha re-check before and after | closed | UMC:470-476, 528-529 fingerprint before/after; real: 6/6 weights hash = contract sha, 6/6 cards = after-copies |
| T-16-80 | Tampering | --model-id path traversal | medium | mitigate | `ModelRegistry.resolve_dir` confinement | closed | UMC:295-300 `ModelRegistry.resolve_dir` (model_registry.py:80-86 pattern + parent check); test_update_model_card_run_dir_and_model_id_are_confined (pass) |
| T-16-81 | Information Disclosure | the rehearsal touching test slides | high | mitigate | dev-only slide ids, disjointness assertion, opt-in, tmp outputs, snapshot check | closed | test_heldout_real_dev_rehearsal.py:146-184 dev ids asserted disjoint from test ids (4 places), :51-69 opt-in, tmp outputs, :96-122 before/after snapshots |
| T-16-82 | Repudiation | rehearsal numbers reported as performance | medium | mitigate | no metric values printed; label in output and SUMMARY | closed | test_heldout_real_dev_rehearsal.py:52, 276, 306 label on every line, no metric printed |
| T-16-83 | Tampering | regressions reaching the irreversible step | high | mitigate | all suites and gates green before 16-26 | closed | 16-24-SUMMARY baseline: experiments 795 pass/1 skip, backend 367, vitest 413, Playwright 20; src/ai 4466 pass and 218 failures, all test_knowledge_*/test_retrieval_linking (283 `No module named 'bs4'` lines, 0 failures elsewhere) = documented known set; no Phase 16 file in it |
| T-16-84 | Repudiation | runbook drift from the shipped flags | medium | mitigate | commands and codes copied from `--help` and the SUMMARYs | closed | auditor ran 21 runbook command lines (experiments/README.md 19, docs/DEV_GUIDE.md 2) against the real argparse parsers: 0 unknown flags |
| T-16-85 | Information Disclosure | identifiers in committed docs | low | mitigate | docs carry commands, counts and prefixes only | closed | experiments/README.md, docs/DEV_GUIDE.md, docs/DECISIONS.md, UAT README: 0 barcodes, 0 UUIDs, 0 internal ids, 0 absolute paths; no tracked file holds a test slide id or patient key |
| T-16-86 | Information Disclosure | the test touched before the unlock (rehearsal, status probe or an early run) | high | mitigate | dev-only rehearsal with disjointness assertion; no status CLI; lock-file absence checked after every task | closed | preflight.json status pass, test_access_count 0, TRAINED-ON-REAL; manifest prior_test_inferences []; only acquire caller is the unlock (ET:2809); rehearsal dev-only (above, T-16-81); lock absence per task is SUMMARY-recorded (16-26) [process record] |
| T-16-87 | Repudiation | plan pins frozen without consent | high | mitigate | blocking checkpoint; reply recorded verbatim | closed | process: user reply recorded verbatim in 16-26-SUMMARY.md:137; plan file unchanged since commit 1eb5370 (git log -- heldout_eval.yaml: one commit) |
| T-16-88 | Tampering | preflight bypassed by fixture mode on real data | high | mitigate | real preflight without the fixture flag; fixture mode refuses real directories (16-11) | closed | real preflight manifest/preflight.json `honesty_level` TRAINED-ON-REAL (no fixture flag); fixture mode refused for real cohort/dirs (ET:742-743, 1495-1504) |
| T-16-89 | Information Disclosure | seed refits touching test data | high | mitigate | split.refit only; leakage re-check at freeze | closed | refit_model.py:515, 640-642; real freeze `n_leakage_checked` 38/38; seed members' manifests `test_ids_absent` true (ET:2012-2051) |
| T-16-90 | Repudiation | a member missing from the access set discovered after the unlock | high | mitigate | user review checkpoint of the frozen set before 16-01 | closed | process: user review reply recorded verbatim in 16-27-SUMMARY.md:155; access set content (38 members, 6 frozen/30 fold/2 seed, 20 recipes) and subject hash in the lock chain match the freeze |
| T-16-91 | Denial of Service | GPU busy treated as a reason to fall back to CPU | low | mitigate | exit 5 handling instruction; device from the Phase 9 manifest | closed | ET:1947-1951 device from the Phase 9 manifest, ET:1975-1991 exit 5, no CPU fallback; TET:1227 (pass) |
| T-16-96 | Elevation of Privilege | a second access through attention | high | mitigate | stage reuses the grant (16-21); count verified 1 after the stage | closed | ET:3594-3602, 3645-3651; real attention_access.json: is_new false, access_index 1, test_access_count 1, same subject and test-set sha as test_access.json |
| T-16-97 | Repudiation | attention results presented as explanation | medium | mitigate | caveats required in the file and the SUMMARY; user review | closed | real attention_checks.json carries the 4 caveats; 16-28-SUMMARY caveats section and user review recorded [process] |
| T-16-101 | Information Disclosure | a barcode or file name in a screenshot | high | mitigate | cropping, DOM 'TCGA-' check, user confirmation | closed | uat/README.md records the per-crop DOM check (24/24); auditor: 24 PNGs, 0 TCGA/path/.svs strings, 0 text/EXIF chunks, 2 images viewed, none shows an identifier |
| T-16-102 | Tampering | UAT writing into the real models or processed tree | medium | mitigate | scratch copies; `git status` and tree check | closed | 6/6 registered cards equal the run's after-copies and 6/6 weights files hash to their contract sha after UAT; `git status --porcelain` empty |
| T-16-103 | Repudiation | EVV-02 recorded complete without seed stability | medium | mitigate | partial status requires the user's explicit approval | closed | ET:2136, 2317 `evv02_partial` is derived from the manifest: false (seed refits ran, seed_reason null, deviations []); no partial status was needed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*
---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-16-01 | T-16-54 (medium): access spent, then a crash leaves nothing | The planned mitigation is present and tested: staged publish with `metrics.json` moved last, a ledger entry written right after acquire, and a same-subject restart (`is_new` false). It can still be defeated in conditions reachable today. CR-02: nothing is persisted between acquire and publish, the QC CSV and deployed card are first read after the acquire, and non-CliError exceptions escape `main()`. CR-01: a repeated preflight on the spent run overwrites its passing `preflight.json`, which blocks the restart. WR-04: a later registration breaks the alias check. WR-05: the access record is non-atomic and is overwritten on restart. The real unlock completed and published all outputs, so the manifest is completed and its preflight is intact. No further access is planned. Accepting this risk does not drop the fixes: CR-01, CR-02, WR-04 and WR-05 stay on the Phase 16 gap-plan list as hardening, needed before any rerun or future access. Until CR-01 is fixed, do not run `--stage preflight` on run `20261021-0558_heldout_74321782`. | user ("Accept as documented risk", /gsd-secure-phase 16) | 2026-10-21 |

*Accepted risks do not resurface in future audit runs.*

---

## Unregistered Findings (code review overlap)

These are not register rows. The auditor confirmed each one in code. The user routed them to the post-verification gap plan (`/gsd-plan-phase 16 --gaps`).

| Finding | Severity | Where | Reachable today? | Register rows touched | Disposition |
|---------|----------|-------|------------------|-----------------------|-------------|
| CR-01 | medium (unregistered) | ET `_check_reusable`, `check_lock_state`, `_record_failure`, `_read_passing_preflight` | Yes, with one operator command | gates the T-16-54 restart | Gap plan. Do not run preflight on the spent run. |
| CR-02 | medium (unregistered) | ET `_publish_scored`, `compute_artifacts`, `main()` exception map | Yes, on any exception after acquire | T-16-54; notes on T-16-40 and T-16-64 | Gap plan (see AR-16-01). There is no path to a second counted access: any restart is the same subject. |
| WR-01 | medium (unregistered) | UMC and HR take the access count from the run manifest, not the lock; MC replaces the block unconditionally | No: it needs a counted second access, which the tooling cannot prepare (16-20 known limit) | T-16-01, T-16-26 | Gap plan. Real state: manifest 1 = lock 1 = labels. |
| WR-02 | medium (unregistered) | HR and UMC rerun readers pick the newest file per name and ignore the `metrics.json`-last completeness marker | Only if a rerun crashes mid-publish; none exists | none | Gap plan |
| WR-03 | medium (unregistered) | HR strata small-cell rendering; committed `docs/vision-heldout-report.md` shows scanner levels of 1, 2, 4 and 4 slides with n and class counts, against the report's "size only, no per-slide row" rule | Yes, present in the committed file | T-16-72, T-16-98 (kept CLOSED: no identifier or path is published, and the full scan and the scan of every tracked file are clean) | User: "Medium warning, gap plan". Fix the renderer and re-publish the report; no test access involved. |
| WR-04 | medium (unregistered) | ET `_frozen_members` alias scan | Yes, if anything is registered later | T-16-54 | Gap plan (covered by AR-16-01) |
| WR-05 | medium (unregistered) | TL `write_test_access_record` is non-atomic and overwritten on restart | Only after a crash | T-16-54, T-16-64 | Gap plan (covered by AR-16-01) |
| WR-06 | low | ET `shortcut_review_trigger` is required but never read; HO hard-codes 0.95 | Latent: the plan value 0.95 equals the code value | T-16-78 | Gap plan |
| IN-05 | low | heldOut.ts rule 5 skipped when the weights prefix is absent | Not exploitable: the server validator requires the prefix | T-16-49, T-16-58 | Info |
| Phase 7 `train_mil.py` test gate | info | a second `TestLock.acquire` caller (pre-existing) | Default-deny: needs `test_policy: evaluate`, `--new-test-access --reason` and `--confirm-test-access`. Its subject differs, so any access would be counted and logged, never silent. | none | Informational |

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-21 | 103 | 103 (102 by mitigation and 1 by accepted risk AR-16-01) | 0 (0 blocking) | gsd-security-auditor (sonnet), orchestrated by /gsd-secure-phase 16 |

Audit basis: ASVS L1, with some L2-style placement checks; blocking on high. The auditor ran only tmp-fixture tests and read-only inspections:
- src/ai: 239 passed;
- experiments: 110 passed, 2 real-path guard tests deselected and read in code instead;
- backend: `test_analysis_api` and `test_screening_api` green;
- vitest: 148 passed;
- read-only scans of the real run directory, the six registered cards, the published report, 1477 tracked text files and the 24 UAT PNGs.

It ran no `evaluate_test.py` stage, `update_model_card.py` or `heldout_report.py`, and wrote nothing to the repository. The lock count of 1 rests on the read-only status in 16-VERIFICATION.md and on the run's access records. The consent and checkpoint rows (T-16-87, 90, 92, 97, 99) rest on the verbatim replies recorded in the SUMMARYs; their code-enforced parts were verified independently.

### Security Audit 2026-10-21
| Metric | Count |
|--------|-------|
| Threats found | 103 |
| Closed | 103 |
| Open | 0 |

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-21. The hardening findings above remain open work for the Phase 16 gap plan.
