# Phase 16: Vision held-out evaluation - Research

**Researched:** 2026-10-19
**Domain:** Held-out (site-disjoint) evaluation of frozen MIL checkpoints: single-unlock lock discipline, patient-cluster bootstrap statistics, calibration/strata/attention checks, JSON-generated report, model-card 1.2 and API/UI display. Everything lives inside the existing repo stack (Python `wsi_ai`, `experiments/` CLIs, FastAPI, React); no new dependency.
**Confidence:** HIGH for code contracts and artifacts (all read this session); MEDIUM for Phase 10 UI/backend interfaces (Phase 10 is mid-execution in the same checkout, files not yet present); the real test result itself is by definition unknown.

> **Read-only discipline kept.** Nothing sealed was touched: `data/eval_locks/` does not exist (plain `ls`), no test labels, test features, predictions or `test_access.json` were read, no stage of `evaluate_test.py`/`attention_checks.py --split test` was run. The split JSON was read for key names/counts only, the Phase 9 run directory for dev-only artefacts.

<user_constraints>
## User Constraints (from CONTEXT.md)

`16-CONTEXT.md` is ~100 KB and binds the plans in full (sections A-K, `plan_breakdown`, `risks`, `user_actions`, `exit_checklist`). Locked decisions D-01..D-40 are **all locked**; they are indexed here by their verbatim headings and must be read in `16-CONTEXT.md` lines 33-393. The three sections below are copied verbatim.

### Locked Decisions (index, verbatim headings; full text in 16-CONTEXT.md)
- A. Honesty, the single-unlock rule and test identity: **D-01 Labels.** · **D-02 No decisions after the unlock (R-10, EVALUATION §3.3).** · **D-03 Test identity and leakage** (preflight; exit 3 on any mismatch) · **D-04 Prior-peek disclosure.**
- B. Test access set and lock: **D-05 Members** · **D-06 Access set file** `test/test_access_set.json`, schema `heldout-access-set/1.0` · **D-07 Lock** (Phase 5 EVL-02, 05 D-39; R-41; XR-01) · **D-08 Seed refits** (`--stage seed-refits`, before the freeze, dev-only) · **D-09 Stage order:** `preflight → seed-refits → freeze → run (unlock) → attention`.
- C. Frozen evaluation plan: **D-10 `experiments/configs/heldout_eval.yaml`.**
- D. Prediction path (one implementation): **D-11 Bags.** · **D-12 Predictor.** · **D-13 Parity gate (preflight; it blocks the unlock).** · **D-14 Outputs (R-27, R-28).**
- E. Metrics, uncertainty, calibration (EVV-01): **D-15 `src/ai/wsi_ai/evaluation/heldout.py`** · **D-16 Metric set per frozen member** · **D-17 Calibration on the test** · **D-18 Selective prediction (conditional).**
- F. Strata, comparisons, CV vs test: **D-19 Strata** · **D-20 Comparisons** · **D-21 CV vs test.**
- G. Attention checks on the test (EVV-02): **D-22 Scope and the one implementation.** · **D-23 Randomisation** · **D-24 Deletion** · **D-25 Stability** · **D-26 Channel-gate summary.**
- H. CLI, run layout, manifest: **D-27 CLI** · **D-28 Layout** · **D-29 `run_manifest.json`.**
- I. Model report vs the paper (EVV-03): **D-30 `experiments/heldout_report.py`** · **D-31 `experiments/configs/paper_reference_values.yaml`** · **D-32 Mapping.**
- J. Model card, API, UI: **D-33 `model_card.py` → schema `model-card/1.2`** · **D-34 `experiments/update_model_card.py`** · **D-35 Backend** · **D-36 Frontend** · **D-37 Docs and ADRs.**
- K. Contract reconciliation (2026-09-29; SUMMARY R-41, R-49): **D-38 Explicit prerequisites (XR-17, R-37).** · **D-39 One path to held-out attention (XR-15, R-49).** · **D-40 Exit and reason codes (XR-12, R-41).**

**Phase Boundary - "Explicitly NOT in this phase" (verbatim):**
- Any re-selection, re-tuning, re-calibration (T is never fitted on the test) or re-registration driven by test results. The deployed variant stays the pre-registered V4.
- Any new CV or ablation training. The only training is the two auxiliary V4 seed refits on the development set, for seed stability.
- Confirmatory variant comparisons. These stay the Phase 9 CV statistics; the test comparisons are descriptive.
- `INFERENCE_PIPELINE_VERSION` changes (final at 1.1.0, Phase 9, R-08), new job kinds, new routes, new `WSI_*` settings.
- Heatmap/gallery UI and the attention-check *implementations* → **Phase 10** (XAI-06, 10 D-47). Phase 16 calls that library on the test set, in-process, under its own frozen subject and access count (R-49). A missing or divergent function is fixed in that one module, never duplicated. **The Phase 10 CLI `experiments/attention_checks.py` has no test-unlock path**: it refuses `--split test` without acquiring any grant (R-49), so there is no second route to held-out attention (D-39).
- RAG, safety and systems evaluation, and the RAG gold-set test unlock → **Phase 17**. The final Vietnamese report and demo → **Phase 18** (it consumes `docs/vision-heldout-report.md`).
- CPTAC external test, a 300-patient cohort, pathology encoders → **v2** (V2-01..03).

### Claude's Discretion (verbatim)
- Internal structure and logging of `evaluate_test.py`, `heldout.py` and `batch_predict.py`, provided the public names, schemas and exit codes above are kept.
- Vectorisation of the bootstrap inside the Phase 5 function. BCa for more metrics only if Phase 5 `stats` provides it (always labelled secondary).
- Optional figures rendered from JSON: only if matplotlib is already importable, never the only record, never a new dependency.
- Whether auxiliary fold-model metrics appear in a REPORT appendix. REPORT column order, and whether CSV copies of the tables are written (patient keys only).
- The exact wording of the UI strings within D-36's constraints.
- Parallelising member predictions across CPU threads, provided the results equal the serial ones.

### Deferred Ideas (OUT OF SCOPE, verbatim)
- CPTAC-LUAD/LSCC external test (V2-02); a ≈300-patient cohort powered for ΔAUROC ≈ 0.05 (V2-03); a patient-level prediction unit (V2-10); pathology foundation encoders (V2-01) → **v2**.
- Paired DeLong, integrated gradients or other attribution methods, localisation metrics (they need region annotations), and pathologist review of the top-k gallery → v2 / out of scope for TCGA DX.
- The **student-reviewed top-k patch gallery on test slides** (EVALUATION §3.9) → deferred to the Phase 18 demo or v2 (it needs manual review time). The caveat states "not pathologist-reviewed", and the REPORT limitations state that no gallery review was done in this phase.
- Randomisation stages beyond the two pre-registered cascade stages → not run; they would be new derived recipes, i.e. a new subject.
- Confidence-band design and thresholds (only reported here if Phase 7/10 defined them on OOF) → Phase 10 / v2.
- More seed refits (beyond 2) or seed stability for every variant → v2, optional.
- Any second test access → never planned; it would be reported as #2.
- RAG gold-set and safety test unlocks → **Phase 17**. Final Vietnamese report, demo and reproducible setup → **Phase 18** (it consumes `docs/vision-heldout-report.md` and the updated cards).
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| EVV-01 | Test unlocked once for every frozen variant (V0-V5); accuracy, balanced accuracy, macro-F1, ROC-AUC and per-class PR-AUC with patient-cluster bootstrap CIs and Wilson intervals; Brier/ECE before/after T; institution/scanner/magnification strata; McNemar and paired ΔAUC (descriptive); the access count | Lock contract and exact `acquire` rules verified (test_lock.py); shared bootstrap index function exists (`cluster_bootstrap_indices`, no stats.py change); metric/calibration/Wilson/McNemar functions exist and were numerically checked (Wilson 27/30 = [0.7438, 0.9654]; McNemar b=6,c=0 p=0.03125); real frozen set, six registered checkpoints, 30 test patients / 5 sites / 15+15, all three encoders' test caches `ok` 30/30 (read from the Phase 8 registry, statuses only); gaps in strata (no Brier/class counts) and in run-manifest mutability documented below |
| EVV-02 | Attention checks on the test set (randomisation, deletion curve with CIs, fold/seed stability) with the "attention is not explanation" caveat | Phase 10 library exists (10-06) and the dev-only CLI (10-11) honours R-49; **the library lacks several D-23..D-25 semantics** (Jaccard, CIs for randomisation/stability, |ρ| flag, flip rates, per-draw RNG, 5-seed loop) - exact extension list below; seed refits cost ≈ 6 min each (not hours), so EVV-02 can close at L |
| EVV-03 | `REPORT.md` generated from JSON compares honestly with the paper's Tables 3-5; model card updated; UI shows the metrics | Paper numbers re-verified with `pdftotext` (Tables 3/4/5, AUC/AUPRC, pages); card block lives at **top-level `held_out_test`** (not `metrics.held_out_test`); validator must be extended for 1.2; all six V0-V5 cards need the update; Phase 10 card endpoint/ModelCard component are not in the tree yet; one real test (`test_phase7_real_tcga.py:168`) will break when V0's card flips to `evaluated` |
</phase_requirements>

## Summary

Phase 16 is mostly **integration engineering around frozen, already-built owner modules**: Phase 5 (`TestLock`, run manifest, stats, calibration, paths, `gpu_session`), Phase 7/9 (`cv_common`, `refit_model`, `run_ablation`, `model_card`, `bias`, `wording`), Phase 8 (coverage registry) and Phase 10 (attention library). Every library the CONTEXT names exists and works; the real artefacts it depends on exist and agree with each other (frozen set `refit-set/1.0` with `test_set_sha256 = 809bb4c7…`, six registered models, 15 fold checkpoints each for V0 and V4, `stats/{comparisons,table5}.json`, 30/30 test caches `ok`). The test lock is absent (count 0), the protocol is frozen v3 and git-clean. The statistics are cheap: 10 000 patient-cluster bootstrap indices for the real 30-patient test take 0.13 s and each replicate keeps both classes; scoring 38 members x 30 slides on CPU is minutes, not hours.

The risk is therefore not statistics but **contract drift between CONTEXT text and today's code**, plus the irreversibility of the unlock. This research found 20+ concrete divergences (table "CONTEXT vs code"); the ones that change plan content are: (1) the card's held-out block is the **top-level `held_out_test` key**, and `validate_model_card` rejects a `model-card/1.2` dual-path card unless extended (the card would silently disappear from the API because `load_model_card` returns `None` on any validation error); (2) `run_manifest` treats `test_access`, `test_access_count` and `deviations` as immutable core keys, so the D-29 manifest needs the Phase 9 "rewrite at the end of each stage" pattern; (3) a full `scan_public_payload` flags `lock_file_rel` (`data/…`) and any `attention.h5` mention (`PATH_LIKE`), so run-directory files need the identifier-only `scan_run_dir(check_test_ids=False)` profile while the card, API and published report get the full scan (and must not contain URLs outside allowed fields); (4) `refit_from_cv_run` has no seed parameter (`seed = int(inputs.split.refit.seed)`), `write_test_access_record` has a fixed filename, and the Phase 10 attention library lacks six D-23..D-25 semantics - all need small additive edits in their owner modules; (5) CONTEXT's 2-plan breakdown is far too coarse: propose ~19 plans with three isolated real plans (rehearsal + real preflight/freeze; THE unlock alone; post-unlock closure).

**Primary recommendation:** Build bottom-up in testable layers (pure `heldout.py`/wording/attention extensions → `batch_predict` → CLI stages on a Phase-9-shaped synthetic world → report/card/API/UI), keep `--stage run` a thin wiring over three functions that were each rehearsed on real **development** data, publish run outputs atomically as a directory so a crash after the lock leaves a restartable state, and isolate the real unlock in its own `autonomous: false` plan whose only job is the user-approved `--stage run --confirm-unlock` plus verification.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Single-unlock lock, access subject hash, access records | `wsi_ai.evaluation.test_lock` (Phase 5 owner, stdlib-only) | `experiments/evaluate_test.py` (caller only) | Only `TestLock` writes the lock file; Phase 16 never edits/deletes it (D-07) |
| Full-bag scoring through the app predictor | `wsi_ai.inference.batch_predict` (torch module, worker/CLI only) | `MILPredictor` (`predictor.py`) | Same class and chunk size as the app; API process never imports torch |
| Metrics, CIs, calibration, strata, comparisons, CV-vs-test, card block | `wsi_ai.evaluation.heldout` (torch-free NumPy/SciPy) | Phase 5 `stats/uncertainty/calibration/metrics`, Phase 7 `bias` | Aggregation only; statistics delegate (R-36) |
| Attention checks numerics / torch probes | `wsi_ai.evaluation.attention_checks` / `wsi_ai.inference.attention_probes` (Phase 10 owner) | `evaluate_test.py --stage attention` (in-process caller under the evaluation subject) | One implementation, split-agnostic, lock-free (guard test); lock logic stays in the CLI |
| Stage orchestration, plan/protocol/leakage/coverage/parity preflight, run layout, manifest | `experiments/evaluate_test.py` + `experiments/cv_common.py` helpers | `wsi_ai.runtime.paths`, `gpu_session` | Experiments import `wsi_ai`; nothing depends on CWD (R-25) |
| Seed refits | `experiments/refit_model.refit_from_cv_run` via a public `run_ablation` helper | `wsi_ai.training.runner.run_refit` | One refit implementation (Phase 7/9); additive `seed` override |
| Report rendering, paper comparison | `experiments/heldout_report.py` (torch-free, JSON in → Markdown out) | `wsi_ai.privacy`, `wording` | Report is a pure function of run JSON; publish writes aggregates only |
| Model-card 1.2 block, atomic card update | `wsi_ai.models.model_card` (`apply_held_out_results`, validator) + `experiments/update_model_card.py` | `ModelRegistry.resolve_dir` | Card is bound to weights sha (R-29); `os.replace` keeps `inference_id` stable |
| API exposure | FastAPI `AnalysisService.list_models` + Phase 10 `ScreeningService`/`ModelCardView` | `load_model_card` | Torch-free; named fields only, never the raw card |
| UI display | React `AnalysisPanel` line + Phase 10 `ModelCard` | `i18n/{en,vi}.ts` | Strings through the typed i18n catalogue; VI marked UNVERIFIED |

## Reconciliation status (XR-01, XR-12, XR-15, XR-17): what the code honours and what the plans must test

| Finding | Does current code honour it? | Evidence (this session) | What the plans must test (acceptance, beyond what CONTEXT lists) |
|---------|------------------------------|-------------------------|-------------------------------------------------------------------|
| **XR-01** lock key | **Yes, in the owner module and consumers.** Lock path is `<root>/<task_id>/<test_set_sha256>.json`; the Phase 7/9 consumers read it through `TestLock.from_cv_split_dict`; a legacy file named after the split sha is refused (exit 3). The real frozen set, ablation manifest and `run_manifest.test_lock` all carry `809bb4c7…`; the real lock file is absent. | `[VERIFIED: src/ai/wsi_ai/evaluation/test_lock.py:100-122]` `self.path = base / task_id / f"{test_set_sha256}.json"`; `[VERIFIED: experiments/cv_common.py:623-670]` `held_out_lock`, `read_lock`, `check_no_legacy_lock`, `lock_status`; `[VERIFIED: experiments/runs/20261018-1435_ablation_6369376e/refit/frozen_set.json]` `"test_set_sha256": "809bb4c70f2f7f690cf13421a30cb73645e7b4c211efe004bd40a0b145f7c3aa"`; `ls data/eval_locks` → "No such file or directory" | `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds` and `test_new_member_refused_then_second_access_with_reason` as in CONTEXT; **add** (a) `write_test_access_record` output carries `task_id` and `test_set_sha256` (already true: `asdict(grant)` includes both - no Phase 5 change needed, so the D-07 "if the writer lacks them" branch is moot), (b) `check_no_legacy_lock` is called in preflight and in `freeze`/`run`, (c) the two dev-fold-variation fixtures (different folds / whitespace re-serialisation) go through `load_cv_split` → preflight exit 3 `split_sha_mismatch` **without** the lock file being created (use a read-only `access_count()` only; `acquire` writes a refusal record even when refusing). |
| **XR-12** exit codes | **Yes.** `GPU_BUSY_EXIT_CODE = 5`; `cv_common` documents 5 = `gpu_busy`, 6 = missing features; the Phase 10 CLI uses 5/6; `run_ablation._fail` already emits the D-45/D-40 shape `{error, reason, message, exit_code}` with `error == reason`. | `[VERIFIED: src/ai/wsi_ai/runtime/gpu_session.py:49]` `GPU_BUSY_EXIT_CODE = 5`; `[VERIFIED: experiments/cv_common.py:98-105]` `EXIT_OK = 0 … EXIT_MISSING_FEATURES = 6`; `[VERIFIED: experiments/run_ablation.py:232-236]` `_fail` | `test_gpu_busy_exit_5_never_cpu_fallback`, `test_preflight_missing_test_features_exit_6`, `test_slide_set_mismatch_exit_6` as in CONTEXT. Reuse the **`_fail(code, reason, message)` pattern** (not the Phase 10 CLI's `CliError(code, error, message)`, which has a different constructor) so stderr is `{"error": <reason>, "reason": <reason>, …}`. gpu_busy simulation: monkeypatch the CLI module's `gpu_session` to raise `GpuBusyError(reason="lease_held")` (the pattern in `experiments/tests/test_attention_checks_cli.py::test_cli_gpu_busy_exits_5_without_cpu_fallback`), plus one test with a real held lease if the Phase 5 helper is wanted. Add the grep gate `grep -nE 'exit.{0,12}75\|75.{0,12}gpu_busy'` over the three CLIs, tests and README. |
| **XR-15** one path to held-out attention | **Yes.** The CLI accepts only `--split dev`; `test` → exit 4 before any file is opened; extra fail-closed guard refuses a patient whose any slide is `test`; the CLI source and the library import no lock module (subprocess guard test). Library functions may not have parameters named `split`, `label_csv`, `slide_ids`. | `[VERIFIED: experiments/attention_checks.py:26-29 and _refuse_non_dev_split]` "``--split`` accepts exactly ``dev``: the value ``test`` is refused with exit 4"; `[VERIFIED: src/ai/tests/test_attention_checks.py:268-286]` `forbidden = {'split', 'label_csv', 'slide_ids'}` and `lock = 'test' + '_lock'` | `test_attention_stage_reuses_evaluation_grant_in_process` (spy on `TestLock.acquire` → only `new_access=False, confirm_first_access=False`; no subprocess to `experiments/attention_checks.py`), `test_attention_before_unlock_exit_4`. **Add** a test that every extension you make to `attention_checks.py`/`attention_probes.py` still passes `test_attention_library_split_agnostic_no_lock_import` (do not name any new parameter `split`/`label_csv`/`slide_ids`). Do **not** import `experiments/attention_checks.py` from Phase 16 (its `_compute` loop is script-private; re-implement only the orchestration loop, never numerics). |
| **XR-17** dependencies | **Partly, by design.** 10-06 (library) and 10-11 (CLI) are complete; **10-03 (closure) is not**, and neither are 10-21 (`ModelCardView`/`GET /api/models/{id}/card`), 10-24 (ModelCard), 10-15 (typed client), 10-29 (AnalysisPanel i18n migration). Real-data gates are all satisfied today (09-03 real sequence, Phase 8 test caches 30/30 `ok`, Phase 7 split + V0). ROADMAP says Phase 16 "may treat 10-06 … as the earliest point the attention library exists". | `[VERIFIED: .planning/ROADMAP.md:561-562]`; `ls src/backend/app/schemas` has no `explainability.py`; `ls src/frontend/src/features/screening` has only `UnverifiedMark.tsx`; `[VERIFIED: data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json]` statuses `('test','ok'): 30`, `('dev','ok'): 120` | Keep `10-03` in the `depends_on` of every plan that has a real step, and (to satisfy the literal XR-17 acceptance) of the two closure plans 16-01/16-02; pure-library plans may start at 10-06 (cite ROADMAP:561-562). The card/API/UI plans additionally name 10-21, 10-24, 10-15, 10-29. Preflight records the gate results in `preflight.json`. **Phase 16 cannot execute until Phase 10 finishes anyway** (one checkout; `gsd-no-concurrent-phases-same-checkout` memory). |

## CONTEXT vs code: divergences the planner must apply

Tag key: V = verified this session by reading the file (path:line, quote); numbers are 2026-10-19 working-tree lines (Phase 10 is editing `analysis_service.py` etc. right now, **locate by symbol, not line**).

| # | CONTEXT says | Code/artefact says | Resolution for the plans |
|---|--------------|--------------------|--------------------------|
| C1 | D-33: `apply_held_out_results` "sets `metrics.held_out_test`" | The card key is **top-level** `held_out_test` (`{'status': 'not_yet_evaluated', 'text': 'Held-out test: not yet evaluated', 'test_access_count': 0}` in the real V4 card; `metrics` has only `cv`, `pooled_oof`). `[VERIFIED: model_card.py:776-792]` `_held_out_errors(held_out)`, `:624` `errors.extend(_held_out_errors(card.get("held_out_test")))`; AnalysisService reads `section("held_out_test").get("status")`; 10-21-PLAN says "held_out_test is read from the top-level card key". | Write the D-33 block at **`card["held_out_test"]`** (keep `status`, `text`, `test_access_count` keys valid for the existing validator and consumers). Put the D-33 `metrics{…}` dict inside it (`held_out_test.metrics`). Phase 10's 10-24 ModelCard renders "every entry [of `held_out_test`] that carries a ci95" generically → either (a) `HeldOutTestView` (16-02 amendment of `ModelCardView`) flattens `held_out_test.metrics` into entries, or (b) 16 amends ModelCard to read `.metrics`. Choose (a): no change to Phase 10's component contract, and the view stays typed. |
| C2 | D-33: 1.0/1.1 still validate; 1.2 additive | `validate_model_card` gates the 1.1 rules on `schema == MODEL_CARD_SCHEMA_1_1` and **errors for a dual-path checkpoint whose card is not 1.1**: `[VERIFIED: model_card.py:619-622]` `if schema == MODEL_CARD_SCHEMA_1_1: … elif _is_dual_path(contract): errors.append(f"a dual-path checkpoint requires a {MODEL_CARD_SCHEMA_1_1} card …")`; also `:587-588` (run_honesty_levels rule). `load_model_card` returns `None` when validation fails, so a 1.2 V1-V5 card would vanish from `GET /api/models`. | Add `MODEL_CARD_SCHEMA_1_2 = "model-card/1.2"` and replace every `== MODEL_CARD_SCHEMA_1_1` gate by "1.1 or 1.2" (lines ~587, ~619, `_v11_errors` callers). New tests: a 1.2 dual-path card validates and loads; a 1.2 V0 (single-branch) card validates; 1.0/1.1 still validate; `build_model_card` unchanged (still emits 1.0/1.1; never rebuild a card after the unlock - `_test_access_problems` would refuse). |
| C3 | D-15: add `cluster_bootstrap_indices(cluster_keys, strata, *, B, seed) -> np.ndarray[B, n]` if missing | Exists with a different shape: `[VERIFIED: stats.py:76-82]` `def cluster_bootstrap_indices(clusters: Sequence[Hashable], *, strata: Sequence[Hashable] \| None = None, n_boot: int = 10000, seed: int = 1337) -> list[np.ndarray]`. Probe: real-size call (30 patients, strata 15/15, B=10 000) = 0.13 s, every array length 30, every replicate has both classes. | **No `stats.py` edit.** Use it as is, once, from sorted `patient_key`s with `strata=true_index` and `n_boot=B(protocol)`; share the list across members. Convert to a `[B, n]` int array inside `heldout.py` if vectorising. |
| C4 | D-20: McNemar `{b, c, n_discordant, p_exact}` | `mcnemar_exact(b, c) -> McNemarResult(b, c, p_value, reason)`; `mcnemar_from_predictions(y_true, pred_a, pred_b)`. `[VERIFIED: stats.py:624-636]` | Wrap and rename in `paired_comparison` (`p_exact = result.p_value`); `min_discordant_one_direction_for_p05: 6` is confirmed by probe (`mcnemar_exact(6,0).p_value == 0.03125`, `(5,0) == 0.0625`). |
| C5 | D-07: `test/rerun_<n>/test_access.json` and `test/attention_access.json` "with the same writer" | `[VERIFIED: test_lock.py:244-251]` `write_test_access_record(run_dir, grant)` writes the fixed path `<run_dir>/test/test_access.json`; `record = {"schema": TEST_ACCESS_SCHEMA, **asdict(grant)}` (so `task_id` and `test_set_sha256` are already present). 05-CONTEXT:1799: the two keys are "owner-defined and required, so Phase 16 adds no optional arguments". | Add one additive optional keyword in the owner module (e.g. `relpath: str = "test/test_access.json"`, validated to stay under `<run>/test/`, no `..`), default unchanged, pinned by a test in `test_test_lock.py`. Alternative with zero Phase 5 change: call the writer with `run_dir / "test" / "rerun_1"` (output lands at `…/rerun_1/test/test_access.json`). Recommend the additive kwarg; record the choice in the SUMMARY. |
| C6 | D-29: `run_manifest.json` carries `test_access_count`, `deviations[]`, `reruns[]`, … across stages | `[VERIFIED: run_manifest.py:56-63]` `_CORE_KEYS` includes `"test_access", "test_access_count", "deviations"`; `[VERIFIED: run_manifest.py:389]` `_UPDATABLE_CORE_KEYS = frozenset({"status", "finished_at"})`; `test_run_manifest.py:232` pins that `update_run_manifest(run_dir, test_access_count=0)` raises. Phase 9's runner solved the same problem: "written at the END of every invocation (DR-10): the core keys cannot change afterwards, so the mutable state is rewritten here and read back" (`run_ablation._write_top_manifest`, :1399-1440). | Copy that pattern: each stage (`preflight`, `seed-refits`, `freeze`, `run`, `attention`) ends by calling `write_run_manifest(...)` with `deviations`/`test_access`/`test_access_count` carried forward from the prior manifest, and uses `update_run_manifest(run_dir, reruns=…, prior_test_inferences=…, test_lock=…, stage_seconds=…)` for non-core extras. Truth source for the count remains `test/test_access.json` and the lock; the manifest copy is a mirror. Test: manifest after `run` shows count 1, after `attention` still 1, after a rerun still 1 with `reruns[0]`. |
| C7 | D-14: every output checked with `scan_public_payload`; D-30: published report "must pass the full scan" | A full scan flags `lock_file_rel` and any `attention.h5` mention: probe on the working tree → `{"lock_file_rel": "data/eval_locks/tcga_nsclc_luad_lusc/809bb4c70f2f.json"}` → `PATH_LIKE`; `{"t": "see attention.h5 for details"}` → `PATH_LIKE`; `{"patient_key": "pat_0123456789abcdef"}` → clean; `{"slide_id": "slide_0123456789abcdef"}` → clean without, `INTERNAL_ID` with `forbid_internal_ids=True`. `[VERIFIED: cv_analysis.py:584-607]` `scan_run_dir` "PATH_LIKE is deliberately not part of this scan (C-07)". `cv_common.final_scan` runs `scan_run_dir(..., check_test_ids=True)` → would flag **every** test id in Phase 16's own run dir and set `status: refused_test_ids`. | Two profiles: (1) run-directory files (`predictions.jsonl`, `metrics.json`, `test_access.json`, manifests …): `scan_run_dir(run_dir, check_test_ids=False)` (barcode/UUID only) plus a "no absolute path" check (`assert_no_absolute_paths`); never call `cv_common.final_scan` on the heldout run dir (call it only on `aux/seed_refits/*`, which `refit_from_cv_run` already scans with `check_test_ids=True`). (2) **full** `scan_public_payload(..., forbid_internal_ids=True, url_fields=URL_FIELDS)` on the card block, the API bodies and the published report - which therefore must not mention `attention.h5`, `model_weights.pt`, `data/…`, `experiments/runs/`, URLs/DOIs outside `url_fields`. Render the published Markdown as `{"body": …, "acknowledgement": …, "gdc_citation": …}` and scan with `url_fields=("acknowledgement","gdc_citation")` if the TCGA acknowledgement/citation (constants in `wsi_ai.datasets.tcga_nsclc`) is included. |
| C8 | D-23..D-25 fix attention semantics; D-22 says extend the Phase 10 module where one is missing | The 10-06 library (read in full) differs in the ways listed in "Attention library gap list" below. | Extend `attention_checks.py`/`attention_probes.py` additively in 16's attention plan (record in SUMMARY); tests in `src/ai/tests/test_attention_checks.py` + `test_heldout_attention.py`. Re-run 10-06's 10 tests unchanged. |
| C9 | D-08: seed refits via `run_refit(...)`; `refit_model.py` gains `--seed` "only if absent" | `[VERIFIED: refit_model.py:512]` `seed = int(inputs.split.refit.seed)` inside `refit_from_cv_run` (no parameter). `run_refit(..., seed=CV_UNIT_SEED_BASE, …)` takes one but needs `refit_rule`, `refit_epochs`, `epochs_source`, `training_cv`, `calibration` - all computed inside `refit_from_cv_run` (E = lower median of V4's CV best epochs, calibration from the CV run's temperature, guard, manifest). It also calls `cv_common.lock_status(inputs)` (count must be 0, exit 4) and `check_preregistration("refit", …)` (git-clean chain). | Add `seed: int \| None = None` (default → `split.refit.seed`) to `refit_from_cv_run` (+ `--seed` in its CLI) and a public helper in `run_ablation.py` (e.g. `refit_variant_with_seed(...)`) that wraps `_build_variants`, `_refit_context_hook`, `variant_bytes` for one variant; `evaluate_test.py --stage seed-refits` calls that helper. Pin test: default seed 1337 unchanged and the produced `training.refit.seed`/`seeds.refit` follow the argument. Seeds 3337/3338 are outside every split/unit seed (1337..1341, 1437..1441, 1537..1541) `[VERIFIED: tasks/splits.py load_cv_split: unit_seed == config.seed + 100 * r + k]`. |
| C10 | D-10: plan keys `bootstrap{B, seed, ci}`, `wilson_alpha`, `fit_on_test: false` "equal the protocol" | Protocol keys: `bootstrap: {B: 10000, seed: 1337, method: percentile}`, `alpha: 0.05`, `ece_bins: {equal_mass: 5, equal_width: 10}`, `calibration.never_fit_on_test: true` (inverted polarity), `shortcut_review_trigger: {cv_roc_auc_mean_gt: 0.95}` (CV, not test), `hypotheses.descriptive: [[V1,V2],[V5,V4]]`, `test: {policy: locked_until_phase16, unlock_phase: 16, lock_key: test_set_sha256}`. `[VERIFIED: experiments/configs/eval_protocol.yaml]` | Explicit mapping table in the preflight: `plan.bootstrap.ci` ↔ `protocol.bootstrap.method`; `plan.wilson_alpha` ↔ `protocol.alpha`; `plan.calibration.fit_on_test == (not protocol.calibration.never_fit_on_test)`; descriptive pairs T-D1/T-D2 must equal `protocol.hypotheses.descriptive`; T-H1/T-H3 must equal protocol H1/H3 `a/b`; H2's `b` resolved from `comparisons.json.h2_comparator.variant` (currently `V1`). The plan's `test_roc_auc_gt: 0.95` is Phase 16's own key (protocol's trigger is CV-level) - keep both. |
| C11 | D-03/D-10: plan pins `eval_protocol_sha256` = split's | The split's embedded `extra.eval_protocol_sha256` is the **v1** sha `c28c1686…` while the plan/frozen set pin the **v3** sha `bc859445…` (`sha256sum experiments/configs/eval_protocol.yaml` = `bc8594450a…`; the protocol's `amendments[0].from_sha256` = `c28c1686…`). | Never compare the split's embedded protocol sha to the plan pin. Compare plan pin ↔ `frozen_set.json.eval_protocol_sha256` ↔ current file sha; use `wsi_ai.evaluation.protocol.check_protocol_chain(current, v1=…, v2=…)` for the chain. |
| C12 | D-05: fold models r∈0..2, k∈0..4 | Counts come from the split config (real: 3 repeats x 5 folds = 15 per variant; the synthetic `run_ablation_world` is 3 folds x 2 repeats). `[VERIFIED: ls variants/V0/cv, variants/V4/cv]` 15 `fold_{k}_rep_{r}` dirs each; `find … -name checkpoint.json \| wc -l` = 15 for both; V0 ids `tcga_nsclc_ablation_v0__r0f0`. | Derive repeats/folds from `split.config.n_repeats/n_folds`; the plan's `fold_models` lists are a pin checked against them (exit 3). Member count real: 6 frozen + 30 fold + 2 seed = 38. |
| C13 | D-11: extraction pins from the Phase 7 pin | `cv_common.load_cv_inputs` pins **development slides only** (`pins={sid: all_pins[sid] for sid in dev_ids}`); test pins are in the split's `extra.extraction_ids` (150 entries) and the registry `cohort_extractions_v1.json` (`slides[].partition` dev 120 / test 30, keys `extraction_id, feature_id, partition, patch_count, slide_id`). | `evaluate_test.py` needs its own `load_heldout_inputs(plan)` composed from the same building blocks (`load_task_config`, `load_labeled_dataset`, `load_cv_split`, `cv_common.load_registry`, `extraction_pins`) and the same two registry checks (`extra.cohort_extractions_sha256 == registry sha`, `extra.extraction_ids == all_pins`). Do not reuse `load_cv_inputs` (it expects a CV config). |
| C14 | D-36: i18n keys `modelCard.heldOut.{title,label,accessCount,smallN,attentionCaveat}` | Repo convention is flat lowercase dotted snake_case: `"modelcard.row.held_out_test": "Held-out test"` (en.ts:125); tests enforce key parity en/vi, "interpolation variables avoid forbidden words", "no untranslated EN outside allowlist", "all NFC", and a Phase 10 key-set test (`i18n.test.tsx`). | Use `modelcard.held_out.title/label/access_count/small_n/attention_caveat` (and extend the key-set test); VI drafts marked UNVERIFIED via the existing mechanism; numbers via `formatNumber`/`formatInteger` in `i18n/format.ts`. |
| C15 | exit checklist: `test_phase16_heldout_card.py` asserts V4 evaluated | `[VERIFIED: src/backend/tests/test_phase7_real_tcga.py:168]` `assert entry["held_out_test_status"] == "not_yet_evaluated"` runs against the **real** registered V0 card (no `evaluated` branch). CONTEXT's file list does not include it. | 16-02 must update this assertion (accept `evaluated` once Phase 16 has run, e.g. read the real lock count read-only, or `in ("not_yet_evaluated", "evaluated")` with the access count shown) - otherwise the real V0 test fails the moment `update_model_card.py` runs. |
| C16 | D-12: `predict(embeddings, return_contributions=False, return_instance_stats=<V4 only>)` "same as the app" | The app calls `predictor.predict(embeddings, return_contributions=True, return_instance_stats=True)` (`pipeline.py`, symbol `run_slide_inference`). Logits are independent of the flags; `result.json.class_logits` is a **dict by class name** (`{name: float}`), not a list. | Keep D-12's flags (cheaper) but the parity test must convert `class_logits` dict → vector in `class_names` order; the preflight parity gate (≤ 1e-3) is the guard. |
| C17 | D-19: use Phase 7 `stratified_metrics` | `[VERIFIED: bias.py:608-650]` `stratified_metrics(oof_rows, metadata, *, strata, positive_index=1)` groups **by `repeat`** (`rep_<r>` keys), reports `n, n_correct, accuracy, accuracy_ci95, roc_auc, roc_auc_reason` only - **no Brier, no class counts**; `single_level` flag exists. `load_acquisition_metadata(dataset, qc_csv)` returns `{slide_id: {site_id, mpp_x, mag_class, scanner_id, compression, scan_year, missing}}`. | Reuse `load_acquisition_metadata` and `stratified_metrics` (feed rows with constant `repeat: 0`, `probabilities`, `true_index`, `slide_id`) and add Brier + class counts in `heldout.py` on top (or extend `bias.py` additively); do not re-implement Wilson/AUC. |
| C18 | D-10: seed-refit budget (`max_hours 3.0`) / D-08 EVV-02 partial | `refit/V4/report.json`: `history` 10 epochs, `epoch_seconds: 32.757…`; `run_manifest.gpu_lease.hold_s: 350.306` (CPU). A V4 refit is therefore ≈ 6 min (inference from two verified numbers). | Two seed refits ≈ 12 min ≪ 3 h: plan EVV-02 to **close at L**; keep the budget rule as a guard only. |
| C19 | D-34/D-37: update V4 and V0 "plus V1-V3/V5 if Phase 9 registered them" | All six are registered: `ls data/models/checkpoints` lists `tcga_nsclc_v0_…`, `v1_…`, `v2_…`, `v3_…`, `v4_…`, `v5_…`; `frozen_set.json` `checkpoint_ref: "registry:<id>"` for all six. | `update_model_card.py` runs six times (user approval covers the six cards); exit checklist minimum (V4, V0) is a floor. |
| C20 | D-35/D-36 file positions | `AnalysisService.list_models` (now ~line 160), `_card_public_fields` (~617; `"held_out_test_status": section("held_out_test").get("status")`), `ModelInfo` in `schemas/analysis.py`; Phase 10 plans 10-14/10-21/10-29 are modifying/adding these files now. | Plan against symbols; the first task of each backend/UI plan re-reads the file and the owning 10-xx SUMMARY. |
| C21 | D-40 stderr shape | `cv_common.CliError(code, message, payload)` + `reasoned_error` gives `error = _ERROR_NAMES[code]` (e.g. `"integrity"`) with `reason` separate; `run_ablation._fail` gives `error == reason`. | Use the `_fail` shape (D-40 text says `{"error": <reason_code>, "reason", "message"}`). |
| C22 | Optional figures | `matplotlib` is not importable in the backend venv (`ModuleNotFoundError`). | No figures; REPORT is tables only (permitted by "Claude's Discretion"). |
| C23 | D-27 run-dir resolver "added to `wsi_ai.runtime.paths` if Phase 5 lacks it" | `[VERIFIED: paths.py:199]` `resolve_run_dir(ref, *, must_exist=True)` exists (run id or path, direct child of `experiments_runs_dir()`, raises `RunDirError`); `assert_run_dir_allowed` for nested outputs. | Use it; no `paths.py` edit. |
| C24 | D-10: `git ls-files` + `git status --porcelain` plan check | `[VERIFIED: cv_common.py:673]` `git_tracked_and_clean(path)` implements exactly this with fixed argv, `cwd` = repo root. | Reuse; tests commit the plan into a tmp git repo (the helper requires the path inside `repo_root()` - tests set `WSI_REPO_ROOT` to the tmp repo, which must contain `src/ai/wsi_ai` and `experiments`; copy the pattern from `test_ablation.py::init_repo` at :284). |
| C25 | `.gitignore` positions | `git check-ignore -v`: `experiments/runs/` ignored by `.gitignore:239`, `/data/*` by `:235`; `docs/vision-heldout-report.md` and `experiments/configs/heldout_eval.yaml` are not ignored. | Use as-is; card updates are local (git-ignored `data/models`), the report and plan are the committable artefacts. |

### Attention library gap list (C8), exact

Current module facts `[VERIFIED: attention_checks.py:23-28, attention_probes.py]`: `CASCADE_STAGES = ("classifier", "attention_w", "attention_uv", "instance_encoder")`; `summarize_randomization(rows)` rows `{patient_key, inference_id, stage, rho, reason}` → per-stage median + IQR + `differs_heuristic` `"median_rho < 0.5"`; `summarize_deletion(records, qs, *, groups, B=2000, seed=1337)` → per-q `mean_drop_top, mean_drop_random, mean_diff, ci95` via `stats.cluster_bootstrap`; `stability(attn_by_model)` + `summarize_stability(per_slide)`; `randomize_cascade(model, stage, seed)`; `deletion_probe(model, bag, attention, target_index, qs, n_random, seed, *, chunk)`; `DeletionRecord(qs, base_prob, drop_top, drop_random, n_patches)`.

| Gap vs D-23..D-26 | Fix (additive, in the owner module) | Note |
|-------------------|--------------------------------------|------|
| Level names: D-10 plan uses `attention_head: attention_uv`, `encoder_and_head: instance_encoder` | None - both stage names exist (the "UNVERIFIED" tag in CONTEXT is now verified) | `test_cascade_stages_map_to_preregistered_levels` pins the map |
| RNG: D-23 says `torch.manual_seed(seed)` then reset in `named_modules()` order; library seeds `seed + stage index` per stage, resets `module.modules()` per stage module list | **Keep the library semantics**, amend D-23 text in the plan (document as a deviation: cumulative stages, per-stage seed offsets, deterministic per seed, parent untouched - already tested by 10-06) | Randomisation recipes are part of the frozen subject (`rand:<parent>:<stage>:<seed>`), so the recipe id must describe this scheme; changing the library now would alter Phase 10 behaviour |
| Dual-path coverage | Verified: every V4 sub-module with parameters (`BranchAligner` LayerNorm/Linear, `ChannelAttentionFusion` fc1/fc2, `project`) has `reset_parameters`; `[VERIFIED: models/dual_path.py:109-186]` | Add a test that no parameter of the randomised V4 `instance_encoder` equals the parent's after `randomize_cascade(.., "instance_encoder", seed)` |
| Per-slide seed averaging, mean, patient-cluster bootstrap CI for randomisation | New `summarize_randomization_seeded(rows, *, groups, B, seed, flag_abs_rho)` (or optional kwargs) → median, mean, `ci95` via `stats.cluster_bootstrap`, `insensitive_to_parameters = median |ρ| >= 0.5` at the flagged stage | Rows need `inference_id`: the existing code indexes `r["inference_id"]` (KeyError if absent) → pass `None` explicitly (no slide id needed in the aggregate) |
| Top-10 % Jaccard (D-23, D-25) | New `topk_jaccard(a, b, fraction=0.10) -> (float \| None, reason)` in `attention_checks.py` (ties by lower index, like `deletion_probe`) | Not present anywhere |
| Flip rates (D-24) | `DeletionRecord` gains optional `flip_top: bool \| None`, `flip_random_rate: float \| None` (defaults `None`; frozen dataclass, additive) computed in `deletion_probe` from the argmax after removal; `summarize_deletion` adds `flip_rate_top`, `flip_rate_random` per q | The 10-11 CLI builds its rows from named fields, so defaults keep it unchanged |
| Deletion random-baseline RNG: D-24 `default_rng([1337, draw, slide_index])` per draw; library `default_rng((seed, int(q)))` shared over slides, mean over `n_random` draws | Keep library semantics and amend D-24 text (deterministic; not part of the subject) **or** add an optional `rng_key` extension - recommend keep | Decision for the planner; both are honest if documented |
| `stability` pairs / aggregates with bootstrap CIs (D-25: fold 30 pairs + frozen-vs-fold 15 pairs; seed 3 pairs) | Caller assembles the model dict (`fold:V:r{r}f{k}`, `frozen:V`, `seed:V4:*`) per slide and calls `stability`; add `summarize_stability_ci(per_slide, *, groups, B, seed)` for the CI over slides | Pair selection by name prefix is orchestration, not library |
| 5-seed loop and 20 recipes | Orchestration in `evaluate_test.py --stage attention` (2 stages x 5 seeds [1337..1341] x {V0,V4}) | Must equal the 20 `derived` recipes frozen in the subject (a 21st would be a new subject) |
| Channel-gate summary (D-26) | New small pure function (per slide mean gate per branch + attention-weighted mean) - torch-free, in `heldout.py` or `attention_checks.py` | `Prediction.instance_stats["channel_gate_mean"]` `[N, B]` exists (`predictor.py`) |

## Standard Stack

### Core (all pre-existing; **no new package**)
| Library | Version (venv, verified) | Purpose | Why standard here |
|---------|--------------------------|---------|-------------------|
| Python | 3.12.3 | runtime (`requires-python >=3.11,<3.15`) | project |
| NumPy | 2.5.3 | arrays, bootstrap index handling | `heldout.py` is NumPy/SciPy only |
| SciPy | 1.18.1 | Wilson z, binomial (McNemar), softmax | already used inside `stats/uncertainty/calibration` |
| h5py | 3.16.0 | `test/attention.h5` | `[VERIFIED: src/ai/pyproject.toml]` core dependency (torch-free) |
| PyYAML | 6.0.3 | `heldout_eval.yaml`, `paper_reference_values.yaml` (`safe_load` only) | core dependency |
| PyTorch | 2.14.0+cu130 (CUDA available, not needed) | `batch_predict`, `attention_probes` (CPU) | `[ml]` extra; API never imports it |
| timm | 1.0.30 | only via checkpoint loading of dual-path models | `[ml]` extra |
| pytest | 9.1.1 | all Python suites | project |
| FastAPI / pydantic | 0.141.1 / 2.13.5 | `ModelInfo`, `HeldOutTestView` | project |
| React 18 / Vite 5 / vitest 2 / Playwright 1.63 / TypeScript 5.5 | per `package.json` | UI line, ModelCard table | project |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Own bootstrap | `scipy.stats.bootstrap` | Rejected: cluster+strata+shared indices across members must come from `stats.cluster_bootstrap_indices` (R-36, paired comparisons) |
| BCa for deployed ROC-AUC | - | Not provided by `wsi_ai.evaluation.stats` (grep: no `bca`/`jackknife`/`delong`) → omit with reason "not provided by wsi_ai.evaluation.stats" (D-16 allows) |
| matplotlib figures | tables only | matplotlib not installed; adding a dependency is forbidden |

**Installation:** none. **Version verification:** versions above were read from the project venv (`src/backend/.venv/bin/python`) this session; nothing to install, no registry lookup applicable.

## Package Legitimacy Audit

No external package is installed or added in this phase (stdlib + packages already in the project's declared dependencies, versions read from the venv). `matplotlib` is explicitly **not** to be added.

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| (none) | - | - | - | - | - | n/a |

**Packages removed due to [SLOP] verdict:** none · **Packages flagged [SUS]:** none · `gsd-tools query package-legitimacy check` not run (nothing to check).

## Architecture Patterns

### System Architecture Diagram

```
                    (committed, git-clean, user-approved)
 experiments/configs/heldout_eval.yaml ──pins──┐      eval_protocol.yaml (frozen v3, sha-pinned)
                                               ▼                         │
 ┌───────────────────────────── evaluate_test.py ─────────────────────────┴───────────────────────┐
 │ preflight ──► seed-refits ──► freeze ──► run (UNLOCK) ──► attention                            │
 │   │               │              │          │                │                                  │
 │   │ read-only     │ dev only,    │ writes   │ acquire(subject,│ read-only subject check,        │
 │   │ checks:       │ run_ablation │ test_    │  confirm=True)  │ then acquire(new_access=False)  │
 │   │ identity,     │ helper →     │ access_  │  ▼              │  (is_new false, evaluation      │
 │   │ leakage,      │ refit_from_  │ set.json │ TestLock        │  appended; count stays 1)       │
 │   │ prior peeks,  │ cv_run(seed) │ (members,│ data/eval_locks │                                 │
 │   │ lock count 0, │ ×2 (3337,    │ aliases, │ /<task>/<test_  │                                 │
 │   │ coverage,     │ 3338)        │ 20 recipes│ set_sha256>.json│                                 │
 │   │ parity ≤1e-3, │              │ subject  │  ▼              │                                 │
 │   │ sanitisation, │              │ sha)     │ batch_predict.predict_member  (CPU, full bags,    │
 │   │ recipe dry    │              │          │   MILPredictor chunk 16384)  ×38 members × 30     │
 │   │ check         │              │          │  ▼                                                │
 │   ▼               ▼              ▼          │ heldout.py (bootstrap idx shared) → metrics /      │
 │ preflight.json  aux/seed_refits  test_access │  calibration / strata / comparisons / cv_vs_test  │
 │ preflight_coverage.json          _set.json   │  ▼ (written as ONE atomically published dir)      │
 │ parity.json                                  │ test/{predictions.jsonl, attention.h5, *.json,     │
 │                                              │       test_access.json}  + run_manifest rewrite    │
 └──────────────────────────────────────────────┴───────────────────────────────────────────────────┘
                                   │ (JSON only)
                    ┌──────────────┴──────────────┐
                    ▼                             ▼
        heldout_report.py                  update_model_card.py ×6
        REPORT.md (+ --publish →           (before/after copies, os.replace,
        docs/vision-heldout-report.md)      weights-sha bound, exit 7/8)
                                                  │
                         model_card.json (held_out_test, model-card/1.2)
                                                  ▼
              AnalysisService.list_models ──► ModelInfo.held_out_* ──► AnalysisPanel line
              ScreeningService.model_card ──► ModelCardView.HeldOutTestView ──► ModelCard table
```

### Recommended Project Structure (additions only)
```
src/ai/wsi_ai/evaluation/heldout.py        # torch-free: metrics, calibration, strata, comparisons, cv_vs_test, card block
src/ai/wsi_ai/evaluation/wording.py        # + held_out_label, descriptive_comparison_wording, extended banned patterns
src/ai/wsi_ai/inference/batch_predict.py   # torch: predict_member(...) -> list[MemberPrediction]
src/ai/wsi_ai/evaluation/attention_checks.py, inference/attention_probes.py   # additive extensions (C8)
src/ai/wsi_ai/evaluation/test_lock.py      # + optional relpath kwarg (C5)
src/ai/wsi_ai/models/model_card.py         # + 1.2, apply_held_out_results, validator extension (C2)
experiments/evaluate_test.py               # stages; imports cv_common helpers
experiments/heldout_report.py, update_model_card.py
experiments/configs/heldout_eval.yaml, paper_reference_values.yaml
experiments/refit_model.py, run_ablation.py   # additive seed override + public seed-refit helper (C9)
experiments/tests/{test_evaluate_test.py, test_heldout_report.py, heldout_world.py (shared fixture)}
src/ai/tests/{test_heldout_eval.py, test_heldout_attention.py}
src/backend/tests/test_phase16_heldout_card.py
```

### Pattern 1: Stage-ledger manifest (Phase 9 precedent)
**What:** every stage ends with `write_run_manifest(...)` carrying forward prior mutable state; `update_run_manifest` only for non-core extras.
**Example (shape taken from the repo):**
```python
# Source: experiments/run_ablation.py:_write_top_manifest (lines 1399-1440), run_manifest.py:306-376
prior = load_run_manifest(run_dir) if (run_dir / "run_manifest.json").is_file() else None
write_run_manifest(
    run_dir, run_id=run_id, kind="heldout", honesty_level=honesty,
    config_path=plan_path, config_sha256=plan_sha, data={"task_id": task_id, ...},
    split={"kind": "cv", "sha256": split_sha, "test_set_sha256": test_set_sha256},
    models=members_manifest, seeds={...},
    test_access={"status": "unlocked", "test_access_count": count, "test_set_sha256": test_set_sha256},
    deviations=merge(prior, new_deviations), status="completed",
    extra={"test_lock": {"task_id": task_id, "test_set_sha256": test_set_sha256, "lock_file_rel": rel},
           "reruns": reruns, "prior_test_inferences": peeks},
)
```
Note `make_run_id(kind, config_sha256)` needs `kind="heldout"` (matches `^[a-z][a-z0-9_]{0,31}$`) and returns `YYYYMMDD-HHMM_heldout_<sha8>`; pass the **plan** sha so D-27's id is `…_heldout_<plan-sha8>`.

### Pattern 2: Read-only preflight, lock acquired once
Preflight uses only `TestLock.from_cv_split_dict(split_mapping).access_count()` and `.accesses()` (read-only; `_read` never creates a file). Only `run` calls `acquire`. `acquire` **writes a refusal entry into the lock file when it refuses** (creating the file at count 0), so never "try `acquire` to see if it would work".

### Pattern 3: Thin `run` over three rehearsable functions
`score_members(...) -> predictions` (pure given bags) → `compute_artifacts(predictions, plan) -> dict[str, json]` (pure; `heldout.py`) → `publish_outputs(run_dir, artifacts)`: write into `test/.run_tmp/` then `os.replace` the directory (atomic). A crash after the lock leaves no `test/` outputs, so the same stage can restart without `--rerun` (same subject ⇒ idempotent `acquire`, `is_new: false`). "Outputs exist" for the `--rerun` rule = `test/metrics.json` present. Rehearse the first two functions on real **development** slides (see "Dry-run strategy").

### Pattern 4: Subject reconstruction
`freeze` writes `test/test_access_set.json`; later stages **read it, drop `created_at`, and pass that mapping** as the subject (`subject_sha256(subject)` = sha256 of canonical JSON, sorted keys, `(",", ":")` separators, `[VERIFIED: test_lock.py:78-80]`). Never rebuild the subject from live registry state (a changed alias list would change the sha and raise a second access).

### Anti-Patterns to Avoid
- **Calling `cv_common.final_scan` on the heldout run dir** (flags all test ids; sets `refused_test_ids`).
- **Using `acquire` as a probe** (writes refusal records; breaks "lock absent or count 0" evidence).
- **Importing `experiments/attention_checks.py`** or adding any `split/label_csv/slide_ids` parameter to the attention library.
- **Rebuilding cards with `build_model_card`** after the unlock (it refuses runs with `test_access_count != 0`); mutate the existing card with `apply_held_out_results`.
- **Registering anything after the unlock** (`register_model.py` refuses when the live lock records any access).
- **Resolving paths from the CWD** (R-25): `repo_root()`/`wsi_ai.runtime.paths` only.
- **Hard-coding 3 repeats x 5 folds, six variants or 30 slides** in code (derive from split/plan; tests use a smaller world).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Lock/count/idempotent re-access | any second counter, any edit of the lock file | `TestLock.from_cv_split_dict`, `acquire`, `access_count`, `accesses`, `write_test_access_record` | Single owner; advisory file lock + atomic replace inside |
| Patient-cluster stratified bootstrap | a resampler | `stats.cluster_bootstrap_indices` (shared list) and `stats.cluster_bootstrap` | Paired comparisons need identical indices; order-independent |
| Wilson / McNemar / AUC / PR-AUC / Brier / NLL / ECE / temperature apply | formulas | `uncertainty.wilson_interval`, `stats.mcnemar_exact`, `metrics.binary_auroc/average_precision/brier_score/nll_from_logits/classification_metrics`, `calibration.calibration_summary/apply_temperature` | Hand-computed tests exist; undefined → `(None, reason)` convention |
| Strata | a group-by | `bias.load_acquisition_metadata` + `bias.stratified_metrics` (+ thin Brier/class-count layer) | QC join on `slide_id`, `missing` level semantics |
| Plan git-clean check, registry load, lock reads, lease session, jsonl IO | subprocess calls, ad hoc readers | `cv_common.git_tracked_and_clean`, `load_registry`, `read_lock`, `check_no_legacy_lock`, `open_gpu_session`, `write_jsonl_atomic`, `read_jsonl` | Fixed argv, tested, exit-code aware |
| Coverage of test caches | re-scan caches | `wsi_ai.datasets.cohort_batch.verify_cohort_features(processed_dir, extraction_rows, encoder_identities, *, task_id, dataset_sha256, cohort_extractions_sha256, cv_split_sha256)` restricted to test rows (statuses `ok/missing/misaligned`, `error_code`) | Phase 8 owner; never run `prepare_features.py --verify-only` |
| Bag resolution (multi-part, pinned extraction) | custom cache reader | `training.bag_dataset.resolve_bags(processed_dir, dataset, slide_ids, selectors, *, extraction_ids)` → `(bags, missing, notes)` + `check_features_compatibility(contract, manifests)` | Same-extraction rule, cross-part checks, contract order |
| Privacy checks | regexes | `wsi_ai.privacy.scan_public_payload`, `assert_public_payload_clean`, `cv_analysis.scan_run_dir` | Probed behaviour in C7 |
| Run-dir confinement | string checks | `paths.resolve_run_dir`, `assert_run_dir_allowed`, `assert_no_absolute_paths`, `relative_to_repo` | Symlink-aware, direct-child rule |
| Seed refit | a training loop | `refit_model.refit_from_cv_run(..., seed=…)` | Carries rule v3, guard, calibration, manifest, scan |
| Comparison wording | f-strings | `wording.comparison_wording(family="descriptive")` + new `descriptive_comparison_wording` wrapper | `_checked` raises on banned phrases |

**Key insight:** almost every number Phase 16 emits is a thin composition of tested owner functions. The new code worth writing carefully is (1) the preflight/lock/subject state machine, (2) the manifest/scan/atomic-publish plumbing, (3) the card validator extension and (4) the report text rules. Re-implementing a statistic would also violate R-36.

## Interface catalogue (exact names the plans use)

| Need | Module path | Signature / format | Verified |
|------|-------------|--------------------|----------|
| Lock | `wsi_ai.evaluation.test_lock` | `TestLock.from_cv_split_dict(cv_split: Mapping, *, root=None)`; `.access_count()`; `.accesses()`; `.acquire(subject, *, subject_kind, run_id, honesty_level, protocol_sha256=None, new_access=False, reason=None, confirm_first_access=False) -> TestAccessGrant`; `TestAccessGrant(task_id, test_set_sha256, access_index, test_access_count, subject_sha256, is_new, acquired_at, reason, lock_file_rel, lock_file_sha256_after)`; `subject_sha256(subject)`; `TestAccessRefused(.reason_code, .access_count)` with codes `first_access_requires_confirmation`, `new_test_access_requires_reason`, `reason_too_short`; `MIN_REASON_CHARS = 10`; first access of a `TRAINED-ON-REAL` subject needs `confirm_first_access` (or `new_access` + valid reason); a `SYNTHETIC-TESTED` first access is granted without confirmation | `[VERIFIED: test_lock.py:37-41, 164-210]` |
| Lock file | `<eval_locks_dir()>/<task_id>/<test_set_sha256>.json`, schema `test-lock/1.0`: `{schema, task_id, test_set_sha256, created_at, access_count, accesses[{access_index, subject_kind, subject_sha256, subject, protocol_sha256, honesty_level, reason, new_access_flag, first_run_id, at, git_commit, evaluations[{run_id, at}]}], refusals[{at, run_id, reason_code, subject_sha256}]}` | `[VERIFIED: test_lock.py:183-229]` |
| Access record | `write_test_access_record(run_dir, grant)` → `<run_dir>/test/test_access.json`, schema `test-access/1.0` | `[VERIFIED: :244-251]` |
| Honesty levels | `HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")` | `[VERIFIED: run_manifest.py:36]` |
| Frozen set | `<abl_run>/refit/frozen_set.json` (`refit-set/1.0`) keys `{ablation_run_id, created_at, cv_split_sha256, deployed_model_id, deployed_variant, eval_protocol_sha256, frozen, schema, task_id, test_set_sha256, variants{V0..V5: {checkpoint_ref: "registry:<id>", contract_sha256, model_id, source, temperature, weights_sha256, refit_run_ref (V1-V5)}}}` + sidecar `frozen_set.json.sha256` (`"<sha>  frozen_set.json"`); real: deployed `V4` = `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1`, sidecar sha `6db0600f…` | `[VERIFIED: real file + run_ablation.py:2449-2490]` |
| Split | `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (`cv-split/1.0`; sha `f3f3b5dd…` = `.sha256` sidecar = ablation config pin); `test`: `n_patients 30`, `n_slides 30`, `site_ids` 5, `class_counts`, `slide_ids_sha256 = 809bb4c7…`; `refit`: `{class_counts, inner_val_slide_ids 18, seed 1337, train_slide_ids 102}`; `load_cv_split(path, dataset) -> CrossValidationSplit` (`.test`, `.folds[CVFold]`, `.refit.train/.inner_val/.seed`, `.test_set_sha256`, `.extra`); `CVFold.unit_seed == config.seed + 100*r + k` | `[VERIFIED: file keys; tasks/splits.py:1257-1330]` |
| Labels | `label_mapping {LUAD: 0, LUSC: 1}`; `LabeledDataset.patient_key(sample)`; `wsi_ai.tasks.labels.patient_key(task_id, patient_id)` = `"pat_" + sha256(f"{task_id}|{patient_id}")[:16]`; real cohort 150 patients, 15+15 test, 60+60 dev, 28 institutions (23 dev, 5 test) | `[VERIFIED: labels.py:48-58; experiments/configs/tcga_nsclc_luad_lusc.yaml]` |
| Bags | `resolve_bags(processed_dir, dataset, slide_ids, selectors, *, extraction_ids=None) -> (bags, missing_slide_ids, notes)`; `FeatureSelector(encoder_id, encoder_weights_sha256, preprocessing_fingerprint, patch_signature)`; `BagRecord.parts` in selector order | `[VERIFIED: bag_dataset.py:48-236]` |
| Predictor | `MILPredictor(contract, model, device: ResolvedDevice, instance_chunk_size=16384)`; `.predict(embeddings, *, return_contributions=True, return_instance_stats=True) -> Prediction(probabilities, predicted_index, predicted_class, logits, attention, class_contribution, instance_stats)`; `load_checkpoint(directory, *, device="cpu", allow_synthetic=False) -> (contract, model)`; `read_contract(directory)` | `[VERIFIED: predictor.py, checkpoint.py:471-545]` |
| Result files | `result.json`: `class_logits` dict, `model_provenance`, `bag_feature_key`, `patch_count`; `list_inference_results(processed_dir, slide_id)` (completed, newest first); `INFERENCE_PIPELINE_VERSION = "1.1.0"` | `[VERIFIED: pipeline.py, results.py:25,123]` |
| Bootstrap/stats | `cluster_bootstrap_indices(clusters, *, strata, n_boot, seed) -> list[np.ndarray]`; `cluster_bootstrap(statistic, clusters, *, strata, n_boot, seed, confidence) -> BootstrapResult(.to_dict(): value, ci95, ci_method, n_clusters, n_samples, undefined_resamples, reason)`; `mcnemar_exact(b, c)`; `wilson_interval(successes, n, *, confidence)`; `MAX_RESAMPLES = 100_000` | `[VERIFIED: stats.py, uncertainty.py]` |
| Calibration | `calibration_summary(y_true, y_prob, *, equal_mass_bins=5, equal_width_bins=10)` → `brier, nll, ece_em5, ece_ew10, reliability_em5, reliability_ew10`; `apply_temperature(logits, T)`; `fit_temperature` exists in the same module (heldout must not import it; monkeypatch test targets `wsi_ai.evaluation.calibration.fit_temperature`) | `[VERIFIED: calibration.py]` |
| Real calibration | V4 checkpoint `calibration`: `{method: "temperature", temperature: 1.7577173703790159, fitted_on: "pooled_oof_logits", n_predictions: 360, at_bound: False, note: "T from CV fold models applied to the refit model (approximation)", …}`; temperatures V0 1.2048, V1 1.7822, V2 2.3677, V3 2.6456, V4 1.7577, V5 1.8573 | `[VERIFIED: refit/V4/checkpoint/*/checkpoint.json, frozen_set.json]` |
| Run dir | `paths.resolve_run_dir(ref, *, must_exist=True)` (run id → `experiments_runs_dir()/<id>`, path must resolve to a direct child, `RunDirError` otherwise) | `[VERIFIED: paths.py:199-226]` |
| Exit codes | 0 ok, 1 item failed, 2 config, 3 integrity, 4 test refused, 5 `gpu_busy` (`GPU_BUSY_EXIT_CODE` from `gpu_session`), 6 missing features, 7/8 card invalid / shortcut note (as `register_model.py`), 9 refit uninformative (`refit_model.py`) | `[VERIFIED: cv_common.py:98-105, register_model.py docstring]` |
| Paper values | Table 3 (journal p. 16): 45 rows = 5 models x 9 settings, e.g. AGDPF-Net AdamW 0.0001 bs 16: 98.99 / 98.67; Table 4 (p. 17): 98.74 ± 0.19 vs Swin 98.32 ± 0.24 (Δ +0.42, Welch 0.01638, Holm 0.01638, d 1.94), ConvNeXt-Tiny 97.36 ± 0.27, ResNet50+MobileNetV2 94.20 ± 0.32, ResNet50 94.01 ± 0.34; AUC (p. 17) 1.0000 / 0.9999 / 0.9993 / 0.9989; AUPRC (p. 18) 1.0000 / 0.9959 / 0.9993 / 0.9953; Table 5 (p. 19) 96.85/96.40, 97.42/96.98, 97.88/97.45, 98.67/98.21 | `[VERIFIED: pdftotext -f 15 -l 19 -layout docs/s44163-026-01492-w.pdf, this session]` |

## Common Pitfalls

### Pitfall 1: A second held-out access through a "harmless" read
**What goes wrong:** `acquire` as a probe, a rebuilt subject, an attention stage with a different subject, or any code path that touches test features before the lock is acquired.
**Why:** `acquire` logs refusals into the lock file; the subject hash depends on every member sha/alias/recipe.
**Avoid:** read-only `access_count()`/`accesses()` for checks; subject = frozen file minus `created_at`; attention does the read-only subject check first, then `acquire(new_access=False, confirm_first_access=False)`.
**Warning signs:** `test_access_count == 2`; lock `refusals[]` non-empty before the unlock.

### Pitfall 2: Card silently disappears (validator) / real test breaks
**What:** a 1.2 dual-path card fails `validate_model_card` (C2) → `load_model_card` → `None` → empty card in API/UI; `test_phase7_real_tcga.py:168` still expects `not_yet_evaluated` (C15).
**Avoid:** extend the validator first (own plan, own tests), update the real V0 test, and validate each updated card with `load_model_card(model_dir)` in `update_model_card.py` **before** the `os.replace` (the repo's `register_model.py` does the same on the temp copy).

### Pitfall 3: Scan profile mismatch (C7)
**What:** full scan on run files fails on `lock_file_rel`; `final_scan` flags all test ids; published Markdown with a URL/DOI or "attention.h5" fails the scan.
**Avoid:** two profiles as in C7; unit-test both with the exact probe strings listed there.

### Pitfall 4: Manifest immutability (C6)
**Avoid:** stage-ledger rewrite; otherwise `RunManifestError: cannot update core provenance keys` at the end of `run`, after the lock is already at 1.

### Pitfall 5: Protocol-sha comparisons (C11) and key polarity (C10)
**Avoid:** exact mapping table with a test per row, including the inverted `fit_on_test`.

### Pitfall 6: Test slides must not leak into the dev-only helpers
`CVInputs.pins` and `refit_from_cv_run` purposely exclude test ids (and `refit_from_cv_run` scans its own run dir with `check_test_ids=True`). Keep `aux/seed_refits/*` as the **only** subtree produced by `refit_from_cv_run`; never point it at the heldout run dir root.

### Pitfall 7: The stratified bootstrap fixes class counts
Every replicate has 15 LUAD/15 LUSC, so AUC is never undefined at the test level (verified: all 10 000 replicates carry both classes); but strata (site level) have too few patients per class - report only n, class counts, accuracy + Wilson, Brier, and AUC only when both classes are present (D-19).

### Pitfall 8: V0 vs V1-V5 input confound
Phase 9's own H3 wording carries "Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also contains the input-size change." (`stats/comparisons.json` H3). Carry that sentence verbatim into every test comparison that involves V0 (T-H3) and into REPORT section 4.

### Pitfall 9: Concurrency and ordering
One checkout, no concurrent phases: Phase 16 cannot execute until Phase 10 completes; `experiments` full suite takes ≈ 14 min (10-11-SUMMARY), so per-task verification must target single test files.

### Pitfall 10: Trained-provenance fixtures in tests
`--allow-synthetic-fixture` forces `SYNTHETIC-TESTED` and **bypasses the first-access confirmation** (Phase 5 grants a first `SYNTHETIC-TESTED` access without it). The `--confirm-unlock` refusal (exit 4 `first_access_requires_confirmation`) therefore needs a real-mode test with tiny **trained-provenance** checkpoints in a tmp tree. Name those fixtures clearly (`TRAINED-ON-REAL` is a label in a tmp world, never evidence) and keep the autouse guard that fails if the real `data/eval_locks/` or `experiments/runs/` change.

## Code Examples

### Subject hash and idempotent attention grant
```python
# Source: src/ai/wsi_ai/evaluation/test_lock.py:78-80, 164-210 (verified); D-39 usage
from wsi_ai.evaluation.test_lock import TestLock, subject_sha256, write_test_access_record

lock = TestLock.from_cv_split_dict(split_mapping)          # keyed by test.slide_ids_sha256
subject = {k: v for k, v in access_set.items() if k != "created_at"}
held = [a for a in lock.accesses() if a["subject_sha256"] == subject_sha256(subject)]
if not held:                                               # read-only, before any acquire
    raise _fail(4, "attention_before_unlock", "the lock does not hold this run's subject")
grant = lock.acquire(subject, subject_kind="heldout_access_set", run_id=run_id,
                     honesty_level=honesty, protocol_sha256=eval_protocol_sha256,
                     new_access=False, confirm_first_access=False)   # is_new False, count unchanged
```

### Shared bootstrap indices, one call for every member
```python
# Source: src/ai/wsi_ai/evaluation/stats.py:76-130 (verified; real-size probe 0.13 s)
from wsi_ai.evaluation.stats import cluster_bootstrap_indices
keys = [r["patient_key"] for r in rows_sorted_by_patient_key]       # one slide per patient (asserted)
y = [r["true_index"] for r in rows_sorted_by_patient_key]
indices = cluster_bootstrap_indices(keys, strata=y, n_boot=10000, seed=1337)   # list[np.ndarray], each len 30
# every metric of every member uses the same `indices`; paired ΔAUC = metric(a, idx) - metric(b, idx)
```

### Atomic directory publish (restartable after the lock)
```python
# Pattern: write all outputs under test/.run_tmp then replace; a crash leaves no test/ outputs
tmp = run_dir / "test" / ".run_tmp"; shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
write_all(tmp, artifacts)                       # predictions.jsonl, metrics.json, calibration.json, ...
os.replace(tmp, run_dir / "test" / "_published")   # then move members into place or publish test/ as one dir
```
(Exact layout is a plan decision; the invariant is "either all `test/*.json` exist or none do".)

## Proposed plan decomposition (granularity "fine")

CONTEXT's two plans are each ~7 tasks across 12-20 files, three languages and an irreversible step: too coarse for one executor context. Keep the consumer-cited identities as **closure plans** (as Phases 9 and 10 did): `16-01` = the unlock closure (Phase 18 cites `16-02` for evaluated cards/REPORT), `16-02` = post-unlock closure. Suggested seams (IDs flexible; waves per R-37; `depends_on` always includes `10-03`-family gates as noted):

| Plan | Content | Files (main) | Tests | Depends on | Wave |
|------|---------|--------------|-------|------------|------|
| 16-03 | `wording.py`: `held_out_label`, `descriptive_comparison_wording` (+ V0 confound sentence), extended banned list (D-30 rules) | `evaluation/wording.py`, `tests/test_evaluation_wording.py` | label/phrase tests, negation rule ("not validated" passes, "not severity" passes) | 09-10 | 1 |
| 16-04 | `heldout.py` part 1: loaders, shared indices, `heldout_metrics` (D-16) with CI/Wilson | `evaluation/heldout.py`, `tests/test_heldout_eval.py` | hand-computed toy, AUC symmetric, PR-AUC prevalence, Wilson 27/30, shared/seeded indices | 05-xx | 1 |
| 16-05 | Attention library extensions (C8 list) + `test_heldout_attention.py` | `evaluation/attention_checks.py`, `inference/attention_probes.py`, `tests/test_attention_checks.py`, `tests/test_heldout_attention.py` | the 7 CONTEXT tests + guard test + Phase 10 tests unchanged | 10-06 | 1 |
| 16-06 | `batch_predict.predict_member` + bag/pin resolution + parity test | `inference/batch_predict.py`, `tests/test_inference.py` | `test_batch_predict_matches_run_slide_inference` (reuse `dual` fixture), missing/misaligned parts → typed errors | 09-02 | 1 |
| 16-07 | Owner-module additive edits: `write_test_access_record(relpath=…)`, `refit_from_cv_run(seed=…)` + `--seed`, public `run_ablation` seed-refit helper | `evaluation/test_lock.py`, `experiments/refit_model.py`, `experiments/run_ablation.py` + their tests | default unchanged pins; seed follows arg; relpath confined | 05, 09 | 1 |
| 16-08 | `model_card.py` 1.2 (`apply_held_out_results`, validator for 1.1/1.2) | `models/model_card.py`, `tests/test_model_card.py` | the 6 CONTEXT card tests + C2 tests | 07-03, 09 | 1 |
| 16-09 | `heldout.py` part 2: calibration, strata (+Brier/class counts), comparisons, `cv_vs_test`, `held_out_card_block`, channel-gate summary | `evaluation/heldout.py` | remaining CONTEXT heldout tests | 16-03, 16-04 | 2 |
| 16-10 | `heldout_eval.yaml` + `evaluate_test.py` core: arg parsing, exit/reason codes (`_fail`), plan/protocol mapping (C10/C11), loaders (C13), **preflight** (identity, leakage, prior peeks, lock state read-only, coverage, parity, sanitisation, recipe dry check), run-dir resolver use, manifest ledger | `experiments/evaluate_test.py`, `configs/heldout_eval.yaml`, `experiments/tests/heldout_world.py` (shared Phase-9-shaped fixture, extracted from `test_ablation.py::registered_run`), `test_evaluate_test.py` | preflight tests incl. exit 3/4/6 rows | 16-03, 16-06, 16-07 | 2 |
| 16-11 | `seed-refits` and `freeze` stages (members, aliases, 20 recipes, access-set file, `check_no_legacy_lock`) | `evaluate_test.py` | alias/deployed-V4/leakage/new-member tests | 16-07, 16-10 | 3 |
| 16-12 | `run` stage: unlock, scoring, artefacts, atomic publish, reruns, manifest | `evaluate_test.py` | XR-01/XR-12 acceptance tests, single access + versioned rerun, pseudonymity, gpu_busy | 16-09, 16-11 | 4 |
| 16-13 | `attention` stage (in-process, same grant) | `evaluate_test.py` | XR-15 acceptance tests | 16-05, 16-12 | 5 |
| 16-14 | `paper_reference_values.yaml` + `heldout_report.py` (+ `--publish`) | `configs/paper_reference_values.yaml`, `experiments/heldout_report.py`, `test_heldout_report.py` | schema/page/row-config tests, banned phrases, publish scan | 16-09, 16-12 | 5 |
| 16-15 | `update_model_card.py` (before/after, atomic, exit 2/3/4/7/8) | `experiments/update_model_card.py` | the 3 CONTEXT card CLI tests | 16-08, 16-12 | 5 |
| 16-16 | Backend: `ModelInfo.held_out_*`, `_card_public_fields`, `HeldOutTestView`; update `test_phase7_real_tcga.py:168` | `schemas/analysis.py`, `services/analysis_service.py`, `schemas/explainability.py`, tests | API privacy + evaluated-card tests | 16-08, **10-21** | 5 |
| 16-17 | Frontend: `api.ts`, AnalysisPanel line, ModelCard table, i18n keys (`modelcard.held_out.*`) | `services/api.ts`, `features/analysis/AnalysisPanel.tsx`, `features/screening/ModelCard.tsx`, `i18n/{en,vi}.ts` + vitest | the 2 CONTEXT vitest tests + key-parity/forbidden-word tests | 16-16, **10-24, 10-15, 10-29** | 6 |
| 16-18 | **End-to-end synthetic dry run** through the real CLI + docs/ADR drafts | `test_evaluate_test.py` (`test_full_pipeline_synthetic_end_to_end`), README/DEV_GUIDE | full chain preflight→…→report→card→API | 16-13..16-17 | 7 |
| 16-19 | **REAL prep (autonomous: false, main checkout)**: real-dev rehearsal, user commits plan, real `preflight`, real `seed-refits`, real `freeze`; STOPS | none new (outputs in git-ignored dirs) | rehearsal pytest (skip-guarded), preflight PASS evidence | 16-18, `10-03`, real gates | 8 |
| **16-01** | **REAL: THE unlock** (one task: user-approved `--stage run --confirm-unlock`; verify count 1; no other work) | - | verification commands | 16-19, `10-03` | 9 |
| **16-02** | **REAL closure**: `--stage attention`, `heldout_report.py --publish`, user-approved `update_model_card.py` x6, `test_phase16_heldout_card.py`, UI screenshot, docs/ADRs/TODO/AGENTS counts, REQUIREMENTS traceability, SUMMARY "Key numbers" | docs, REQUIREMENTS | real tests | 16-01 | 10 |

The ADR numbers must be computed at landing (highest `## ADR-` + 1, skipping 25; Phase 10's three ADRs land first - highest now is ADR-42 `[VERIFIED: docs/DECISIONS.md headings]`).

### Dry-run strategy (what runs before the irreversible step)
1. **Synthetic end-to-end through the real CLI** (16-18): Phase-9-shaped tmp world (`run_ablation_world` + the `registered_run` build in `test_ablation.py`, extracted to a shared helper), plan committed in a tmp git repo, all `WSI_*` pointing to tmp; chain `preflight → seed-refits → freeze → run → attention → heldout_report → update_model_card → API → report`; honesty `SYNTHETIC-TESTED`; asserts count 1 throughout, outputs complete, privacy profiles, banned phrases.
2. **Trained-provenance tiny-fixture run** (tmp) for the confirmation/lock-refusal rows (Pitfall 10).
3. **Real-data rehearsal on development slides only** (16-19 task 1; `predict_member`/`compute_artifacts`/report renderers take explicit slide ids, so no split switch is added to the CLI): real registered V0-V5 and the fold checkpoints on the 120 dev slides (the two seed refits do not exist yet at that point, so the seed rows are rehearsed synthetically only; read-only models/processed, outputs to tmp), reported as **dev, in-sample for the refit members - never performance**. It proves: real 3-encoder bag resolution and pins, chunked V4 prediction time/memory (bags ≤ ~30k x 1536 fp32 ≈ 184 MB), parity vs stored `result.json`, B=10 000 runtime at n=120, report/card rendering on the real card numbers, privacy profiles on real shapes.
4. **Not rehearsable on real data:** the `run` stage wiring itself (it must acquire the lock). Mitigation: it is a thin wiring over rehearsed functions, outputs are published atomically, and any post-unlock defect is a code-only `--rerun --reason …` (disclosed, same access) - D-02.

## State of the Art

| Old approach | Current approach | Impact |
|--------------|------------------|--------|
| Test "evaluated once" asserted in prose | Content-keyed lock + subject hash + idempotent re-access + disclosed reruns | Count is machine-checkable; text always rendered from the count (D-01) |
| Saliency shown without checks | Cascading parameter randomisation (Adebayo et al.), deletion vs random, stability, "attention is not explanation" caveat (Jain & Wallace 2019) `[CITED: attention_checks.py:28 CAVEAT]` | Association, never localisation |
| Wilson / cluster bootstrap with exact McNemar for n ≈ 30 | per CONTEXT specifics, verified numerically: Wilson 27/30 [0.744, 0.965]; Hanley-McNeil half-width ±0.117 at AUC 0.90 with 15/15 (computed: SE 0.0597 x 1.96); McNemar needs ≥ 6 one-directional discordant for p < 0.05 | The test cannot rank variants; wording is descriptive |

**Deprecated/outdated:** CONTEXT's `metrics.held_out_test` location, `p_exact`/`cluster_bootstrap_indices` signatures, "if the writer lacks `task_id`" branch, the i18n key spelling, and the "UNVERIFIED" cascade-stage names (all resolved above).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `epoch_seconds: 32.757` is seconds **per epoch** (10 epochs ≈ 5.5 min, matching `hold_s 350`), so a V4 refit ≈ 6 min | C18, runtime | Low: even 10x slower stays inside the 3 h rule; budget guard remains |
| A2 | Adding one optional `relpath` kwarg to `write_test_access_record` is acceptable to the Phase 5 owner contract (05-CONTEXT:1799 forbids optional args only for the two key fields) | C5 | Medium: if refused, use the zero-change alternative (nested `run_dir` argument) |
| A3 | Keeping the library's randomisation seeding (`seed + stage index`) and deletion RNG `(seed, q)` and amending D-23/D-24 text is acceptable to the user (CONTEXT says semantics "fixed here") | C8 | Medium: the user may want the CONTEXT RNG; then extend the library instead (more Phase 10 change) - needs confirmation |
| A4 | Flattening `held_out_test.metrics` in `HeldOutTestView` (option a) keeps Phase 10's generic ModelCard table working; actual 10-21/10-24 code does not exist yet | C1 | Medium: re-check against the 10-21/10-24 SUMMARYs at execution |
| A5 | No registered-model change is needed after the unlock (cards are mutated in place; `inference_id` unaffected because `checkpoint.json`/weights are untouched) | Pitfall 2 | Low: D-34 sha-checks both |
| A6 | Real test-slide prior inferences (D-04) may exist; not checked here (listing `inference/` of test slides would read prediction artefacts) | D-04 | Low: preflight discloses, never blocks |
| A7 | The `heldout_report.py --publish` document may include the TCGA acknowledgement/citation constants through `url_fields`; Phase 18 consumes it | C7 | Low: omit them and cite by constant name if the scan complicates |
| A8 | Table 3 per-row transcription (45 rows) is mechanical from `pdftotext -layout`; only spot checks (9 + 9 + 9 + 9 + 9 rows visible, best rows, Tables 4/5, AUC/AUPRC) were compared to CONTEXT | C-paper | Low: the schema test + a row-count/best-row test catch drift |

## Open Questions (RESOLVED)

The resolutions were recorded on 2026-10-19 at plan-phase. Plan numbers refer to the final 29-plan breakdown.

1. **Randomisation/deletion RNG semantics (A3).** Keep the Phase 10 library's seeding and amend D-23/D-24, or change the library to the CONTEXT scheme?
   - Known: both are deterministic and documented; recipes are in the frozen subject (randomisation only).
   - Unclear: whether the user treats the CONTEXT RNG text as binding.
   - Recommendation: keep the library, record a one-line deviation in the plan and REPORT; ask only if the user objects at plan review.
   - **RESOLVED (user, 2026-10-19):** keep the library RNG. D-22/D-23/D-24 are amended in 16-CONTEXT. The deviation is recorded in 16-04, the 16-15 recipe ids, 16-21 and the REPORT deviations section in 16-22.
2. **`write_test_access_record` extension vs nested-dir call (A2).** Recommend the additive `relpath`; confirm at plan review.
   - **RESOLVED (user, 2026-10-19):** add the additive `relpath` kwarg. D-07 is amended in 16-CONTEXT, and the change is implemented and pinned in 16-07.
3. **ModelCard generic table vs `held_out_test.metrics` (A4).** Resolve at 16-16/16-17 start by reading 10-21/10-24 SUMMARYs.
   - **RESOLVED (deferred by design):** the plans state it as an assumption. 16-14 (backend) and 16-16 (frontend) settle it in their first task, by reading the 10-21/10-24 SUMMARYs behind fail-fast precondition checks.
4. **Plan identity mapping.** Whether to renumber (16-03..16-19 builders, 16-01/16-02 closures) or keep 16-01/16-02 as the first two plans; Phase 18's citations of `16-02` argue for closure identities.
   - **RESOLVED:** closure identities. 16-01 is the single unlock (wave 12). 16-02 is the post-unlock closure (wave 14), which delivers the evaluated cards, REPORT.md and `docs/vision-heldout-report.md` that Phase 18 cites. Builders are 16-03..16-25 and the real-data plans are 16-26..16-29.
5. **Real-mode fixture honesty.** Whether tests with trained-provenance tiny checkpoints (Pitfall 10) are acceptable under the repo's "Synthetic fixtures must never be reported as performance" rule (they never leave tmp and are labelled fixtures) - recommend yes.
   - **RESOLVED:** yes, as a stated assumption in 16-08, 16-17 and 16-23. The fixtures stay in tmp and are labelled as fixtures.
6. **V0 card is `model-card/1.0`.** Bump to 1.2 (D-33) or keep 1.0 with the richer `held_out_test` (validator ignores unknown keys). CONTEXT says 1.2; recommend following it and testing both V0 (1.0→1.2) and V1-V5 (1.1→1.2).
   - **RESOLVED:** bump to 1.2 per D-33, testing both V0 (1.0→1.2) and V1–V5 (1.1→1.2), in 16-10 and 16-23.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv `src/backend/.venv` | all CLIs/tests | yes | 3.12.3 | - |
| torch (CPU) | `batch_predict`, probes | yes | 2.14.0+cu130 (CUDA present, 12 threads) | CPU is the plan default |
| numpy/scipy/h5py/PyYAML/timm/pytest | stats, IO, tests | yes | 2.5.3 / 1.18.1 / 3.16.0 / 6.0.3 / 1.0.30 / 9.1.1 | - |
| git | plan git-clean check, run manifest | yes | 2.43.0 | none (exit 3 without it) |
| `pdftotext` | paper-value verification (16-14) | yes | `/usr/bin/pdftotext` | - |
| matplotlib | optional figures | **no** | - | tables only (C22) |
| Node / npx, vitest, Playwright chromium | UI plans | yes | Node 24.18, vitest ^2.0.3, chromium-1243 present | - |
| GPU | not required | RTX 3050 4 GB, 410 MiB in use | - | `--device cpu` (default; lease not required) |
| Ollama | only with `--device cuda` | not running (`ollama ps` empty) | - | n/a |
| RAM | bags ≤ ~184 MB each | 15 GB total, ~5 GB available while Phase 10 runs | - | serial prediction |
| Real data | real plans | cohort caches 150/150 x 3 encoders (`cohort_features_v1.json`), six registered models, frozen split, frozen set, protocol v3 clean | - | - |

**Missing dependencies with no fallback:** none. **Missing with fallback:** matplotlib. **Scheduling constraint:** Phase 10 is executing in this checkout (10-14 in progress, `git status` shows modified `core/config.py`, new `render_cache.py`); Phase 16 execution waits for it (memory note + 10-03 dependency).

## Validation Architecture

> `workflow.nyquist_validation: true`.

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (three suites), vitest 2.0.3 + @testing-library/react 15, Playwright 1.63 |
| Config | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q"`); `experiments/pytest.ini` + `experiments/conftest.py` (autouse `_isolate_wsi_env`: `WSI_EVAL_LOCKS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_SPLITS_DIR`, `WSI_JOBS_DIR` → `tmp_path`); `src/backend/tests/conftest.py` |
| Quick run | `(cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_heldout_eval.py tests/test_attention_checks.py tests/test_heldout_attention.py tests/test_model_card.py tests/test_test_lock.py -q)` · `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_evaluate_test.py -q)` |
| Full suite | AGENTS.md commands: `(cd src/ai && ../backend/.venv/bin/python -m pytest)`; `(cd experiments && ../src/backend/.venv/bin/python -m pytest tests)` (≈ 14 min); `(cd src/backend && .venv/bin/python -m pytest)`; `(cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build)`; `npx playwright test` |

### Phase Requirements → Test Map
| Req ID / exit item | Behaviour | Test type | Automated command | File exists? |
|--------------------|-----------|-----------|-------------------|--------------|
| EVV-01 metrics | hand-computed toy; AUC symmetric; per-class PR-AUC + prevalence; Wilson 27/30 [0.744, 0.965] ±1e-3; shared seeded indices; delegates to stats | unit | `pytest tests/test_heldout_eval.py -q` (src/ai) | ❌ Wave 0 (16-04) |
| EVV-01 calibration | checkpoint T applied, never fitted (monkeypatch `calibration.fit_temperature` to raise); missing T → null + reason; argmax unchanged | unit | same file | ❌ |
| EVV-01 comparisons | McNemar b=6,c=0 → 0.03125; identical models ΔAUC 0; wording never "better"; V0 confound sentence | unit | same file + `tests/test_evaluation_wording.py` | ❌ / ✅ extend |
| EVV-01 strata/cv-vs-test | single-class stratum AUC null + reason; shortcut trigger > 0.95; labels | unit | same file | ❌ |
| EVV-01 predictor | `predict_member` == `run_slide_inference` (|Δlogit| ≤ 1e-5, attention equal), dual-path | unit | `pytest tests/test_inference.py::...test_batch_predict_matches_run_slide_inference -q` | ❌ (16-06) |
| EVV-01 CLI | preflight rows (exit 2/3/4/6), alias/deployed V4, leakage, plan uncommitted/protocol mismatch (C10/C11), lock nonzero, confirm-unlock, single access + versioned rerun, new member refused → access 2 with reason, identical slide set, prior-peek disclosure, SYNTHETIC label, seed refit, pseudonymous + scanned before lock, run-dir outside runs, gpu_busy | integration (tmp world) | `pytest tests/test_evaluate_test.py -q` (experiments) | ❌ (16-10..16-12) |
| XR-01 | lock path/count invariant to folds/serialisation; no `<cv_split_sha256>.json`; `test_access.json` carries `test_set_sha256` | integration | `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds`, `test_new_member_refused_then_second_access_with_reason` | ❌ |
| XR-12 | held lease → exit 5 `gpu_busy`, no predictions, no lock; missing cache → exit 6; distinct reasons; grep 75 empty | integration + grep | `test_gpu_busy_exit_5_never_cpu_fallback`, `test_preflight_missing_test_features_exit_6`, `test_slide_set_mismatch_exit_6`; `grep -nE 'exit.{0,12}75\|75.{0,12}gpu_busy' experiments/evaluate_test.py experiments/heldout_report.py experiments/update_model_card.py experiments/tests/test_evaluate_test.py experiments/tests/test_heldout_report.py experiments/README.md` (empty) | ❌ |
| EVV-02 | cascade level map; deterministic per seed, parent untouched; classifier re-init leaves attention unchanged; deletion count ceil, ≥1 kept; top > random on planted signal; stability pairs + Jaccard; gate summary only for channel attention; library extensions keep the split-agnostic guard | unit | `pytest tests/test_heldout_attention.py tests/test_attention_checks.py -q` | ❌ / ✅ extend |
| XR-15 | attention stage same subject, count stays 1, spy on `acquire`, no subprocess; before unlock → exit 4 and lock untouched | integration | `test_attention_stage_reuses_evaluation_grant_in_process`, `test_attention_before_unlock_exit_4` | ❌ |
| EVV-03 report | rendered from JSON, prints access/rerun counts; paper values carry page/modality/`comparable:false`/config notes; banned phrases absent, negations allowed; publish refuses SYNTHETIC and passes full scan (C7) | unit | `pytest tests/test_heldout_report.py -q` (experiments) | ❌ (16-14) |
| EVV-03 card | `apply_held_out_results` 1.2; validator rules; label/text/privacy; "evaluated once" rejected at count > 1; 1.0/1.1 still validate; **1.2 dual-path validates + loads (C2)** | unit | `pytest tests/test_model_card.py -q` (src/ai) | ✅ extend |
| EVV-03 card CLI | atomic with before copy + full-sha match; shortcut note exit 8; invalid card exit 7 file unchanged; refuse run dir outside runs; refuse SYNTHETIC/no-access | integration | `test_update_model_card_*`, `test_report_and_card_cli_refuse_run_dir_outside_experiments_runs` | ❌ |
| EVV-03 API/UI | `/api/models` exposes `held_out_roc_auc`, `held_out_test_access_count`, `held_out_test_status == "evaluated"`; card endpoint block privacy-clean; real registered cards evaluated, count 1 (skip-guarded); AnalysisPanel line; ModelCard table; i18n parity | backend + vitest | `(cd src/backend && .venv/bin/python -m pytest tests/test_analysis_api.py tests/test_phase16_heldout_card.py -rs)`; `(cd src/frontend && npx vitest run)` | ❌ / ✅ extend |
| Real-state test | `test_phase7_real_tcga.py:168` accepts `evaluated` after the run | backend (real) | `pytest tests/test_phase7_real_tcga.py -rs` | ✅ edit (C15) |
| Exit: invariants | single `INFERENCE_PIPELINE_VERSION = "1.1.0"`; API import guard green; lock `status` count 1 after attention | grep + CLI | `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai`; `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (**real, only after the unlock**; do not run before) | ✅ |
| Exit: counts | ≥ 28 wsi_ai (14+1+7+6), 3 backend, 29 experiments (18+11), 2 vitest new; plus the extra tests recommended here | suites | full suites | n/a |
| Dry run | synthetic end-to-end through the CLI | integration | `pytest tests/test_evaluate_test.py::test_full_pipeline_synthetic_end_to_end -q` | ❌ (16-18) |

### Sampling Rate
- **Per task commit:** the single test file(s) of the task (never the full experiments suite: ≈ 14 min).
- **Per wave merge:** the quick-run set above + `tests/test_attention_checks.py` + `tests/test_test_lock.py` + `tests/test_run_manifest.py`.
- **Phase gate:** all five suites green, import guard green, grep gates empty, **before** `/gsd-verify-work`; the real unlock plan additionally requires 16-19 preflight PASS and the user's explicit go.

### Wave 0 Gaps
- [ ] `experiments/tests/heldout_world.py` - shared Phase-9-shaped synthetic world (extract `registered_run`/`reg_run` machinery from `test_ablation.py` so both modules import it; deployed variant V4, 3x2 folds, test partition, V0-V5 registered, `frozen_set.json`, fold checkpoints, `cohort-features/1.0`, QC CSV with `site_id/scanner_id/mag_class/compression`)
- [ ] a trained-provenance tiny-checkpoint builder (real-mode rows) + autouse guard asserting the real `data/eval_locks/` and `experiments/runs/` did not change
- [ ] a tmp git repo helper that commits `heldout_eval.yaml` + protocol (copy `test_ablation.py::init_repo`)
- [ ] `src/ai/tests/test_heldout_eval.py`, `src/ai/tests/test_heldout_attention.py`, `experiments/tests/test_evaluate_test.py`, `experiments/tests/test_heldout_report.py`, `src/backend/tests/test_phase16_heldout_card.py` (skeletons per CONTEXT test names)
- [ ] no framework install needed (pytest/vitest present)

## Security Domain

> `security_enforcement` enabled (ASVS level 1, block on high).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication / V3 Session | no | local CLIs; the FastAPI app has no auth surface added here (no new routes, D-35) |
| V4 Access Control | yes (data access) | `TestLock` single-writer advisory lock; `--confirm-unlock`; `--new-test-access --reason`; run-dir confinement via `resolve_run_dir`; models only through `ModelRegistry.resolve_dir` |
| V5 Input Validation | yes | `yaml.safe_load` for plan/paper files, key-set validation, sha pins, `load_checkpoint` with `weights_only`, regex-validated ids (`RUN_ID_PATTERN`, `MODEL_ID_PATTERN`, `INFERENCE_ID_PATTERN`), `reason` ≥ 10 non-space chars |
| V6 Cryptography | yes (integrity only) | `hashlib.sha256` for subject/lock/weights/card binding; no secrets; never hand-roll anything else |
| V8 Data Protection (privacy) | yes | `patient_key` only (R-27); `scan_public_payload`/`scan_run_dir` profiles (C7); aggregates-only publish; no barcodes/UUIDs/paths in card/API/report |
| V12 Files | yes | atomic writes (`os.replace`), symlinks not followed (`scan_run_dir`), no `..` in recorded paths (`resolve_recorded_path`), `assert_no_absolute_paths` |
| V14 Configuration | yes | plan must be git-tracked and clean; no new `WSI_*` settings; absolute-only env paths (`paths.py`) |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Second/unrecorded held-out access (double look) | Tampering / Repudiation | content-keyed lock, subject hash, refusal log, count printed in every output |
| Hand-edited/deleted lock under git-ignored `data/` | Tampering | lock sha recorded in manifest, card (12-hex prefix) and committed report; advisory by design (documented) |
| Attention CLI as a second test route | Elevation of privilege | CLI dev-only; library lock-free; guard test; in-process grant reuse |
| Barcode/UUID/path leakage into card, API, report | Information disclosure | two scan profiles, aggregates-only publish, `patient_key` pseudonyms |
| Path traversal via `--run-dir`, `member_id` → HDF5 group, `--model-id` | Tampering | `resolve_run_dir`; `member_key = member_id.replace(":", "__")` restricted to `[A-Za-z0-9_.\-]`; `ModelRegistry.resolve_dir` |
| Unsafe YAML/pickle | Tampering | `safe_load`; `weights_only` checkpoint load |
| Subprocess injection in git checks | Tampering | fixed argv, no shell, `cwd=repo_root` (`git_tracked_and_clean`) |
| Card tamper/mismatch (card for other weights) | Spoofing | full 64-hex weights-sha match to a frozen member; atomic `os.replace`; `load_model_card` re-validates sha vs `checkpoint.json` |
| Concurrent writers to a run dir/manifest | Tampering | `FileLock` inside `update_run_manifest`; single process per stage; atomic publish |
| Model-provenance confusion (synthetic in real run) | Spoofing | exit 4 `synthetic_member_in_real_run`; `--allow-synthetic-fixture` refuses to run on real `data/`/`experiments/runs/` |

## Sources

### Primary (HIGH confidence) - read this session
- `src/ai/wsi_ai/evaluation/{test_lock,run_manifest,stats,uncertainty,metrics,calibration,wording,bias,attention_checks,cv_analysis(scan_run_dir),protocol}.py`, `evaluation/__init__.py`
- `src/ai/wsi_ai/inference/{predictor,pipeline,results,attention_probes}.py`, `models/{checkpoint,abmil,dual_path,model_card,model_registry}.py`, `training/{runner,bag_dataset}.py`, `tasks/{splits,labels}.py`, `runtime/{paths,gpu_session}.py`, `privacy.py`, `datasets/cohort_batch.py::verify_cohort_features`
- `experiments/{cv_common,refit_model,run_ablation,register_model,attention_checks}.py`, `experiments/configs/{eval_protocol,ablation_table5,tcga_nsclc_luad_lusc}.yaml`, `experiments/tests/{conftest,test_attention_checks_cli,test_ablation}.py`, `experiments/conftest.py`, `src/ai/tests/{conftest,site_cohort_fixtures,test_attention_checks,test_inference}.py`
- Real artefacts (dev-only/metadata): `experiments/runs/20261018-1435_ablation_6369376e/{refit/frozen_set.json(.sha256),refit/V4/{report,run_manifest,checkpoint},variants/{V0,V4}/cv,stats/*,run_manifest.json}`, `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json (keys/counts only),cohort_extractions_v1.json,cohort_features_v1.json (statuses)}`, `data/models/checkpoints/tcga_nsclc_v4_…/{model_card,checkpoint}.json`; `ls data/eval_locks` (absent)
- `AGENTS.md`, `16-CONTEXT.md` (all), `16-REVIEWS.md`, `.planning/{REQUIREMENTS,STATE,ROADMAP}.md`, `.planning/research/SUMMARY.md` (R-41, R-43, R-49), `05-CONTEXT.md` (consumer contract), `10-06/10-11-SUMMARY.md`, `10-03/10-21/10-24-PLAN.md`
- `docs/s44163-026-01492-w.pdf` via `pdftotext -layout` (Tables 3-5, AUC/AUPRC, page headers)
- Probes (pure functions, no state): `scan_public_payload` strings (C7), `wilson_interval(27,30)`, `mcnemar_exact`, `cluster_bootstrap_indices` at real size, Hanley-McNeil arithmetic

### Secondary (MEDIUM)
- Phase 10 frontend/backend plans for files that do not exist yet (10-15, 10-21, 10-24, 10-29): contracts quoted from plans, not code

### Tertiary (LOW)
- none

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new package; versions read from the venv.
- Architecture / contracts: HIGH for Phases 5/7/8/9 and the 10-06/10-11 library (read in code); MEDIUM for Phase 10 card/UI pieces not yet written.
- Pitfalls: HIGH - each is backed by a code line, a probe, or a pinned test.
- Real-data outcome (test AUC etc.): unknowable by design; plans must not presuppose it.

**Research date:** 2026-10-19
**Valid until:** 2026-11-02 (14 days) or until Phase 10 closes (10-14, 10-21, 10-24, 10-29 will change `analysis_service.py`, add `explainability.py`/`ModelCard.tsx`/i18n keys) - re-run the "re-locate by symbol" step at the start of 16-16/16-17.
