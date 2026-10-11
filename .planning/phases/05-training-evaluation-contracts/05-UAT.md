---
status: partial
phase: 05-training-evaluation-contracts
source: [05-01-SUMMARY.md, 05-02-SUMMARY.md, 05-03-SUMMARY.md, 05-04-SUMMARY.md, 05-05-SUMMARY.md, 05-06-SUMMARY.md, 05-07-SUMMARY.md, 05-08-SUMMARY.md, 05-09-SUMMARY.md, 05-10-SUMMARY.md, 05-11-SUMMARY.md, 05-12-SUMMARY.md, 05-13-SUMMARY.md, 05-14-SUMMARY.md, 05-15-SUMMARY.md]
started: 2026-10-11T16:42:15Z
updated: 2026-10-11T16:54:53.135Z
---

## Current Test

[testing complete]

## Tests

### 1. train_mil held-out test gate (05-03)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/experiments && ../src/backend/.venv/bin/python -m pytest -q -rA tests/test_train_mil_contracts.py -k "manifest or second_test_access or real_provenance or new_test_access_with_reason"; echo "exit=$?"`. 4 tests pass: a run writes run_manifest.json with the protocol sha and prints "Held-out test accessed 1 time(s)"; a second checkpoint on the same test ids exits 4 (refused); real provenance without --confirm-test-access is locked_not_evaluated; --new-test-access --reason counts 2.
result: pass

### 2. train_mil exit-code table and stderr JSON (05-03, 05-11, XR-12)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/experiments && ../src/backend/.venv/bin/python -m pytest -q -rA tests/test_train_mil_contracts.py tests/test_gpu_lease_cli.py -k exit; echo "exit=$?"`. 13 tests pass (13 deselected): exit 2 config/run-dir/lease-off-with-cuda errors, 3 run dir exists, 5 gpu_busy JSON, 6 missing_features JSON with a count and no slide ids or paths.
result: pass

### 3. train_mil paper defaults, two-encoder config and sanitised task block (05-03)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/experiments && ../src/backend/.venv/bin/python -m pytest -q -rA tests/test_train_mil_contracts.py -k "paper_defaults or two_encoder or sanitised"; echo "exit=$?"`. 3 tests pass: training_defaults logs reduce_on_plateau and needs learning_rate (else exit 2); a two-encoder config writes a format-1.1 contract that register_model.py accepts; report/checkpoint carry no raw patient ids or absolute paths.
result: pass

### 4. Class weights and LR scheduler change training (05-07, CR-01 fix)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA tests/test_class_weighting.py tests/test_trainer_scheduler.py; echo "exit=$?"`. All pass: inverse_frequency now changes the loss and the trained weights versus class_weighting none; the Phase 3 history is pinned under none; the plateau scheduler halves lr and history rows carry lr/epoch_seconds/load_seconds.
result: pass

### 5. run_training refuses leaky set layouts (05-08, CR-02/WR-02 fix)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA tests/test_training_runner.py; echo "exit=$?"`. All pass, including test_run_training_refuses_leaky_set_layouts (eval_sets['val'] with other ids, train/val overlap, eval set overlapping train → ValueError with no slide ids) and the Phase 7 shape {train, inner_val, outer_val} still trains.
result: pass

### 6. GPU lease status CLI (05-09, 05-10)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m wsi_ai.runtime.gpu_lease status; echo "exit=$?"`. It prints {"held": false} and exits 0 when nothing holds the GPU lease (it never loads CUDA or contacts Ollama).
result: pass

### 7. Held-out test lock status CLI (05-15)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --task-id demo --test-set-sha256 0000000000000000000000000000000000000000000000000000000000000000; echo "exit=$?"`. It prints JSON with access_count 0 and a repo-relative lock_file_rel under data/eval_locks/demo/, and creates nothing (`ls /home/honolulu0630/dev/school/cancer-subtyping/data/eval_locks` still fails afterwards).
result: pass

### 8. CV split files never contain raw patient ids (05-01 D8)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA tests/test_cv_splits.py -k "canonical or leak"; echo "exit=$?"`. All pass: cv_split.json uses pat_ keys only, writing a split that would contain a raw patient id raises CVSplitError('raw patient id'), and leakage errors name no patient.
result: pass

### 9. Lock released when the holder process dies, on Linux (05-04 D5)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA -rs tests/test_filelock.py; echo "exit=$?"`. All pass on this Linux host, including test_lock_released_when_holder_process_dies and the /proc start-ticks PID-reuse guard; the only skip is the off-Linux check ("Linux reads /proc").
result: pass

### 10. Multi-part bags and compatibility (05-02)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA tests/test_multipart_bags.py tests/test_contract_regression_pins.py; echo "exit=$?"`. All pass: a two-part bag of one extraction is concatenated in contract order with a stable bag_feature_key, parts never combine across extractions, single-encoder inference ids are unchanged, multi-encoder inference is refused before extraction. (The CMU-1 real-cache pin skips here: data/processed is absent.)
result: pass

### 11. Statistics library (05-13)
expected: Run `cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q -rA tests/test_stats.py tests/test_uncertainty.py; echo "exit=$?"`. All pass: Holm adjustment, exact McNemar, corrected repeated-CV t-test, Wilson interval and cluster bootstrap match hand values; undefined cases return None with a reason instead of a zero-width interval.
result: pass

### 12. Test suites are isolated from real state (05-04 D2)
expected: Run the three suites (`cd /home/honolulu0630/dev/school/cancer-subtyping/src/ai && ../backend/.venv/bin/python -m pytest -q; echo "exit=$?"`, `cd /home/honolulu0630/dev/school/cancer-subtyping/experiments && ../src/backend/.venv/bin/python -m pytest tests -q; echo "exit=$?"`, `cd /home/honolulu0630/dev/school/cancer-subtyping/src/backend && .venv/bin/python -m pytest -q; echo "exit=$?"`). All exit 0, and afterwards `git -C /home/honolulu0630/dev/school/cancer-subtyping status --short` shows no new files under data/ (no eval_locks, splits, gpu.lock or runs written by tests).
result: pass

### 13. CMU-1 real-cache feature id pin (05-06 D2)
expected: With data/processed holding the real CMU-1 cache, `test_contract_regression_pins.py` recomputes feature id feat_4f087f397… and passes instead of skipping. On this host the cache is absent, so this needs the reference host.
result: blocked
blocked_by: other
reason: "data/processed CMU-1 cache absent on this host; re-run test_contract_regression_pins.py on the reference host"

### 14. Live RUN-01 scenarios under a loaded Ollama model (05-11 D4)
expected: The worker and train_mil, started while an Ollama model is loaded, unload it or fail with gpu_busy, and never fall back to CPU silently (D-47).
result: blocked
blocked_by: third-party
reason: "User decision 2026-10-11: run 05-16 later on a host with Ollama (absent here)."

### 15. make_cv_split returns the test set, 15 outer folds ordered (repeat, fold), an inner patient-grouped split per fold and one refit split from a single call, with seeds seed+r / seed+100r+k / seed
expected: make_cv_split returns the test set, 15 outer folds ordered (repeat, fold), an inner patient-grouped split per fold and one refit split from a single call, with seeds seed+r / seed+100r+k / seed
result: pass
source: automated
coverage_id: 05-01-D1

### 16. Leakage (slide, patient, site, inner_val subset, val-exactly-once, refit vs test) is always asserted and a manual patient leak names the patient key
expected: Leakage (slide, patient, site, inner_val subset, val-exactly-once, refit vs test) is always asserted and a manual patient leak names the patient key
result: pass
source: automated
coverage_id: 05-01-D2

### 17. Site folds never empty and balanced (SF-1), tolerances inclusive at the boundary (SF-2), class coverage fails by default and warns on request, balance tolerance raises
expected: Site folds never empty and balanced (SF-1), tolerances inclusive at the boundary (SF-2), class coverage fails by default and warns on request, balance tolerance raises
result: pass
source: automated
coverage_id: 05-01-D3

### 18. Test-set strategies: predefined (missing rows raise), stratified_group carve-out disjoint at the CV grouping level, none (empty + warning), plus empty-fold and missing-site guards
expected: Test-set strategies: predefined (missing rows raise), stratified_group carve-out disjoint at the CV grouping level, none (empty + warning), plus empty-fold and missing-site guards
result: pass
source: automated
coverage_id: 05-01-D4

### 19. site_preserved_kfold reads fold or extra[fold_column], refuses empty/out-of-range folds and a site or patient (named by key) spanning two folds; fold_columns mixes read and assigned repeats
expected: site_preserved_kfold reads fold or extra[fold_column], refuses empty/out-of-range folds and a site or patient (named by key) spanning two folds; fold_columns mixes read and assigned repeats
result: pass
source: automated
coverage_id: 05-01-D5

### 20. cv-split/1.0 is canonical (sorted keys, ASCII, LF, no timestamps), atomic with a sha256 sidecar, patient-key-only, refuses overwrite, and load re-derives the held-out ids; byte-identical across PYTHONHASHSEED
expected: cv-split/1.0 is canonical (sorted keys, ASCII, LF, no timestamps), atomic with a sha256 sidecar, patient-key-only, refuses overwrite, and load re-derives the held-out ids; byte-identical across PYTHONHASHSEED
result: pass
source: automated
coverage_id: 05-01-D6

### 21. R-41 consumer contract: SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3 equal the literals, legacy field names refused, from_protocol_cv maps the D-37 cv block, no class-level MappingProxyType defaults
expected: R-41 consumer contract: SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3 equal the literals, legacy field names refused, from_protocol_cv maps the D-37 cv block, no class-level MappingProxyType defaults
result: pass
source: automated
coverage_id: 05-01-D7

### 22. wsi_ai.runtime.paths implements the full D-01/D-02 API (absolute-only env policy, repo-root defaults, run-dir guards, leak check, D-49 worker lock rule) and a --json CLI probe that exits 2 on relative values
expected: wsi_ai.runtime.paths implements the full D-01/D-02 API (absolute-only env policy, repo-root defaults, run-dir guards, leak check, D-49 worker lock rule) and a --json CLI probe that exits 2 on relative values
result: pass
source: automated
coverage_id: 05-04-D1

### 23. 18-cell backend x CLI x worker parity matrix proves one acceptance/refusal policy and at most one gpu.lock per WSI_JOBS_DIR value kind (SF-4)
expected: 18-cell backend x CLI x worker parity matrix proves one acceptance/refusal policy and at most one gpu.lock per WSI_JOBS_DIR value kind (SF-4)
result: pass
source: automated
coverage_id: 05-04-D3

### 24. One stdlib-only advisory FileLock plus Windows-safe pid_alive shared by the feature cache, the future GPU lease and test lock; feature cache locking unchanged
expected: One stdlib-only advisory FileLock plus Windows-safe pid_alive shared by the feature cache, the future GPU lease and test lock; feature cache locking unchanged
result: pass
source: automated
coverage_id: 05-04-D4

### 25. make_split assignments are pinned (sha256 of train/val/test lists) before any wsi_ai.tasks edit and still hold afterwards
expected: make_split assignments are pinned (sha256 of train/val/test lists) before any wsi_ai.tasks edit and still hold afterwards
result: pass
source: automated
coverage_id: 05-05-D1

### 26. site_id and fold are first-class LabeledSample fields (not in extra), validated per D-05, with GroupingStrategy.SITE grouping, patient_group_id and num_patients / num_sites in summary()
expected: site_id and fold are first-class LabeledSample fields (not in extra), validated per D-05, with GroupingStrategy.SITE grouping, patient_group_id and num_patients / num_sites in summary()
result: pass
source: automated
coverage_id: 05-05-D2

### 27. patient_key is a stable pseudonymous key (literal pinned, UTF-8 bytes, no normalisation) and no raw patient id appears in warnings, errors or summary()
expected: patient_key is a stable pseudonymous key (literal pinned, UTF-8 bytes, no normalisation) and no raw patient id appears in warnings, errors or summary()
result: pass
source: automated
coverage_id: 05-05-D3

### 28. TaskConfig carries JSON-safe extra through to_dict()/from_dict() and public_task_dict() strips paths to basenames, including nested *_manifest/_path/_dir/_file/_csv keys
expected: TaskConfig carries JSON-safe extra through to_dict()/from_dict() and public_task_dict() strips paths to basenames, including nested *_manifest/_path/_dir/_file/_csv keys
result: pass
source: automated
coverage_id: 05-05-D4

### 29. Old identities pinned on unmodified code: resnet fingerprint 527fffca099d25b1, CMU-1 feature id feat_4f087f39734f8c14 (literal identity), inference id inf_ec4db68eb1718257, versions 1.0.0, identity field names
expected: Old identities pinned on unmodified code: resnet fingerprint 527fffca099d25b1, CMU-1 feature id feat_4f087f39734f8c14 (literal identity), inference id inf_ec4db68eb1718257, versions 1.0.0, identity field names
result: pass
source: automated
coverage_id: 05-06-D1

### 30. build_model factory; load_checkpoint dispatches through it; unknown architecture raises CheckpointError; torch-free imports
expected: build_model factory; load_checkpoint dispatches through it; unknown architecture raises CheckpointError; torch-free imports
result: pass
source: automated
coverage_id: 05-06-D3

### 31. Contract 1.1 fields, 1.0 round-trip with the exact Phase 3 key set, tolerant normalisation, and the unmodified train_mil.py contract shape is a valid 1.1 primary-role contract
expected: Contract 1.1 fields, 1.0 round-trip with the exact Phase 3 key set, tolerant normalisation, and the unmodified train_mil.py contract shape is a valid 1.1 primary-role contract
result: pass
source: automated
coverage_id: 05-06-D4

### 32. 1.1 validation rules and a two-part ABMIL checkpoint loading through the factory
expected: 1.1 validation rules and a two-part ABMIL checkpoint loading through the factory
result: pass
source: automated
coverage_id: 05-06-D5

### 33. GpuLease flock + holder sidecar, lease_timeout with holder message, stale-holder detection
expected: GpuLease flock + holder sidecar, lease_timeout with holder message, stale-holder detection
result: pass
source: automated
coverage_id: 05-09-D1

### 34. Ollama unload helper (loopback-only, proxy-proof, never pulls) against FakeOllama
expected: Ollama unload helper (loopback-only, proxy-proof, never pulls) against FakeOllama
result: pass
source: automated
coverage_id: 05-09-D2

### 35. nvidia-smi headroom check and lease_required policy
expected: nvidia-smi headroom check and lease_required policy
result: pass
source: automated
coverage_id: 05-09-D3

### 36. prepare_features exits 5 with stderr gpu_busy JSON on a held lease, 2 for lease off with cuda, adds gpu_session/resolved_paths to its summary
expected: prepare_features exits 5 with stderr gpu_busy JSON on a held lease, 2 for lease off with cuda, adds gpu_session/resolved_paths to its summary
result: pass
source: automated
coverage_id: 05-11-D1

### 37. benchmark CLI has build_parser/main(argv), repo-rooted --output default, lease default on, exit 2 before any CUDA call
expected: benchmark CLI has build_parser/main(argv), repo-rooted --output default, lease default on, exit 2 before any CUDA call
result: pass
source: automated
coverage_id: 05-11-D2

### 38. Live-check closed-schema writer, pass rule and preconditions (offline)
expected: Live-check closed-schema writer, pass rule and preconditions (offline)
result: pass
source: automated
coverage_id: 05-11-D3

### 39. Committed D-37 template validates as a template and the default load refuses it
expected: Committed D-37 template validates as a template and the default load refuses it
result: pass
source: automated
coverage_id: 05-14-D1

### 40. Deterministic D-36 validation, frozen protocol accepted, file-bytes sha256
expected: Deterministic D-36 validation, frozen protocol accepted, file-bytes sha256
result: pass
source: automated
coverage_id: 05-14-D2

### 41. run_manifest.json carries all D-38 core keys, protocol hash, honesty level, no absolute paths, torch-free snapshots
expected: run_manifest.json carries all D-38 core keys, protocol hash, honesty level, no absolute paths, torch-free snapshots
result: pass
source: automated
coverage_id: 05-14-D3

### 42. Content-keyed lock, acquire rules, refusal log, access records, status CLI
expected: Content-keyed lock, acquire rules, refusal log, access records, status CLI
result: pass
source: automated
coverage_id: 05-15-D1

### 43. XR-01: counter follows test membership only
expected: XR-01: counter follows test membership only
result: pass
source: automated
coverage_id: 05-15-D2

## Summary

total: 43
passed: 41
issues: 0
pending: 0
skipped: 0
blocked: 2

## Gaps

[none yet]
