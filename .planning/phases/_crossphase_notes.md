# Cross-phase notes from the 2026-09-29 revision round (temporary — delete after consistency pass)

Each entry records what a revising agent reported that OTHER phases must adopt, or what it could
not change (e.g. ROADMAP plan titles). The consistency pass reconciles these.

## From Phase 10 (revised)
- Waves: 10-01 → 10-02 → 10-03 (one plan per wave).
  - 10-01 depends on 05-02 and 06-01, and softly on 07-03 tasks 1–2.
  - 10-02 depends on 10-01.
  - 10-03 depends on 10-01, 10-02 and 05-04, plus 07-03 for the real-data part.
- Moved into 10-01: the safety-texts library, YAML and endpoint, plus the import-guard extension
  (D-18). 10-01 is the only plan that edits main.py, deps.py and config.py.
- Moved into 10-02: the frontend i18n core and `useSafetyTexts`.
- New D-57: an "About data" endpoint and section rendering the Phase 6 acknowledgement constants
  (R-39).
- New D-58: every data directory is in tmp during tests (R-40).
- ROADMAP plan titles for Phase 10 need updating to reflect the moves above.
- **Phase 13 (D-42 / 13-01)** must keep the Phase 10 v0 safety-text keys:
  - all 12 v0 keys with their dotted names, including
    `model_confidence_meaning.{calibrated,uncalibrated}` and `heatmap_caption`;
  - `allowed_negations` and `allowed_data_terms`.

  If Phase 13 lands first, Phase 10 extends its loader instead of creating a second one.
- **Phase 14:**
  - switching to v1 texts must also switch the screening service's texts (shared `app.state`
    object);
  - the merged response keeps `lang`, `texts` and `unverified_keys`;
  - 14-02 "creates or extends" `routes/assistant.py` and `schemas/assistant.py`;
  - the 14-03 import guard keeps Phase 10's GETs;
  - the status panel mounts through `assistantSlot`.
- **Phase 7 (07-03 tasks 1–2):** "create or extend" `model_card.py` and `model_confidence()`, with
  no renaming.
- **Phase 15:**
  - PDF and Insight heatmap figures carry `heatmap_caption`;
  - use the same scope and class-name keys;
  - extend the seeder through `--root`;
  - the acknowledgement follows R-39.
- **Phase 6 (06-01):** `wsi_ai.privacy` and the `tcga_nsclc` acknowledgement constants must import
  torch-free in the API process.

## From Phase 16 (revised)
- **Frozen set:** members are `frozen:V0..V5` from Phase 9's `frozen_set.json`. Registered models
  are aliases and must match a frozen member (exit 3 otherwise). A card is updated only when the
  weights sha fully matches.
- **Model card schema:** Phase 16 bumps it to `model-card/1.2`, because Phase 9 D-37 already uses
  1.1 → the owning phase (7/9) must document the version chain 1.0 → 1.1 → 1.2.
- **Deployed V4 id** = `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` (Phase 9 D-26).
  Phases 17 and 18 still cite the wrong id `tcga_nsclc_dual_path_abmil_v4_v1` → fix.
- **Phase 5 must provide:**
  - a cluster bootstrap that returns the shared resample index matrix;
  - `experiments_runs_dir()` with a `WSI_*` override for tests;
  - an eval-locks directory helper and a run-dir resolver (run id, or a path resolved against the
    repo root; direct children of `experiments/runs/` only), all in `paths.py`;
  - a test lock that is idempotent for the same subject.
- **Phase 6:** `scan_public_payload` needs an option to allow internal ids (`slide_`, `feat_`,
  `ext_`) inside git-ignored run files.
- **Phase 7:**
  - the split-file location is inconsistent: `experiments/runs/tcga_nsclc_cv_split_v1/cv_split.json`
    vs `data/splits/…` (Phases 8/9). Phase 16 identifies the file by sha only → pick one location;
  - the OOF schema still contains `patient_id`, which violates R-27 → must use `patient_key`;
  - the card validator should switch to `scan_public_payload`.
- **Phase 9:**
  - `frozen_set.json` may use `registry:` or `run:` references;
  - the draft is inconsistent on whether V1–V5 are registered. If they are, Phase 16 updates
    their cards too;
  - `comparison_wording(family="descriptive")` should return the code `descriptive`.
- **Phase 10:**
  - remove the D-48 note that Phase 16 runs its CLI with `--split test --new-test-access`;
  - its cascade stage names and `summarize_deletion` (with B and patient_key grouping) are
    consumed by Phase 16;
  - `ModelCardView` must accept the new held-out fields.
- Phase 16 calls only the Phase 10 attention library (10 D-47), never its CLI on the test split.

## From Phase 12 (revised)
- **Waves:**
  - 12-01 depends on 05-04, 11-01 and 11-03;
  - 12-02 depends on 12-01, 11-04, 05-04 and 04-03;
  - 12-03 depends on 12-02, 11-02, 11-03 and 11-04.
- **Signature:** `open_rag_index(settings, index_id=None)`. There is no `allow_synthetic` kwarg;
  only `WSI_ALLOW_SYNTHETIC_CORPUS` enables synthetic indexes. `retrieval/__init__.py` exposes
  `open_rag_index` and `GraphRAGRetriever` through a lazy `__getattr__`.
- **New stdlib-only module** `wsi_ai/evidence_io.py` handles canonical `evidence.json` read/write,
  and Phase 13 imports it. The `url` key is always present and may be null.
- **Index checks:** checks 1–3 belong to Phase 11's verifier; retrieval adds checks 4–8.
- **Gold set:** U-1 (Q-J) is blocking at 12-03 task 2. `drafted_by` is recorded per item, and the
  label is generated from the manifest (`authorship_label`).
- **Run tags:** real-index runs are tagged `decision_eligible` or `mechanics_only`.
- **Phase 7:** ship `model_confidence`. 07 D-32 adds a `calibrated` key, which conflicts with R-30
  → drop it or derive it only through `model_confidence()`.
- **Phase 11:**
  - ship `alias_key` in `wsi_ai/text/normalize.py`;
  - reject every kind of alias collision;
  - ship `is_fixture_source` covering `synthetic_`, `synthetic_fixture_*`, `evalfixture_` and
    `flags.synthetic`;
  - the index verifier covers checks 1–3.
- **Phase 13:**
  - `url: str | None`;
  - add `wsi_ai.evidence_io` and `wsi_ai.text.normalize` to its D-02 import allowlist;
  - get confidence through `model_confidence()`;
  - fold `retrieval_signature` into the `ins_`/`ans_` ids.
- **Phase 14:**
  - call `open_rag_index(settings, index_id)`;
  - write `evidence.json` only through `evidence_io`;
  - pass the synthetic switch only together with `allow_fake_llm`.
- **Phase 17:**
  - print the gold `authorship_label` from the manifest instead of the hard-coded label at
    17-CONTEXT line 62;
  - treat report-group retrieval as unblinded;
  - never tune on Phase 12's `mechanics_only` runs.
- **Synthetic KG task name:** `synthetic_task` (matches `test_analysis_api.py:80-81`), not
  `synthetic_fixture_task`.

## From Phase 7 (revised)
- **Split location resolved:** the split and per-slide extraction pins live at
  `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json, cohort_extractions_v1.json}` (+ `.sha256`).
  - Schema `cohort-extractions/1.0`.
  - Phases 8, 9 and 16 must use these paths (or the sha only).
  - Training run dirs record the split's path and sha in `run_manifest.inputs`; they never copy
    it.
- Pilot G writes `experiments/configs/tcga_nsclc_shared_hparams.yaml`, which Phase 9 consumes. Its
  lr must equal protocol v2's lr.
- `refit_model.py` gets `--run-dir`, which Phase 9 uses.
- **`result.json`** gains only `calibration` and `calibrated_class_probabilities`, with **no
  `calibrated` key** (R-30). `model_confidence(result)` is owned by Phase 7 and has a TypeScript
  mirror in the frontend. The backend uses `ModelInfo.calibration_method`.
- **Model card** carries the full `weights_sha256` and `contract_sha256`. `load_model_card` hides
  a card whose sha does not match its checkpoint.
- **Protocol keys:** `multiplicity.family` and `calibration`, not `holm_family` or
  `temperature_rule`. v1 carries `training_defaults_sha256`. The split sha lives in the v2
  amendment record.
- **Exit codes:** one table. Register uses 7 for an invalid card and 8 for shortcut review;
  exit 5 means `gpu_busy`.
- Repeat indices are 0-based. Repeats 1–2 are generated with seeds 1338 and 1339; Phase 6 has no
  repeat columns.
- **Phase 5 must provide:**
  - `paths.py`: a `data/splits` resolver and a runs-dir override;
  - `gpu_lease.py`: `lease_required(device, mode, cuda_available)` (Phase 7 adds it if missing);
  - `stats`: `corrected_cv_mean_ci` and a Monte-Carlo p-value with the +1 correction;
  - `make_cv_split(grouping=SITE, seed)`: folds within ±25 % of each other in size and
    |LUAD − LUSC| ≤ 2.
- **Phase 6:**
  - `scan_public_payload` needs an internal-ID on/off switch (on for public payloads, off for run
    dirs);
  - Phase 6 defines `qc_slides.py add-failure --prepare-code`, which Phase 7 uses.
- **Phase 9:**
  - never refits V0;
  - the cited "07 D-17 CPU/CUDA device rule" does not exist: the device is fixed in the config,
    and CPU is only an explicit choice with the lease off.
- **Phase 16:**
  - test lock at `data/eval_locks/<task_id>/<cv_split_sha256>.json`;
  - its references to Phase 7 decision numbers are stale: split = D-13 (not D-12), fold
    checkpoints = D-16, calibration block = D-29, shortcut trigger = D-22.
- **Phase 10:** uses `calibration_method` and the card's `weights_sha256`.

## From Phase 13 (revised)
- **Waves are sequential:** 13-01 → 13-02 → 13-03 → 13-04. The shared types `SanitizedQuestion`,
  `RouteDecision` and `Glossary` live in `contracts.py` (13-01), together with
  `neutralise_markup`.
- **R-34 render order:** watermark → emergency/crisis callout → preface → LLM sections (the LLM
  limitations block goes before the fixed blocks, under the new key `heading.limitations_evidence`)
  → fixed blocks → sources. Self-harm also sets `urgent_first`.
- **Grounded input:** `citation_text` is removed; URLs are stripped from evidence text; leak
  scans use the anchored `wsi_ai.privacy` patterns.
- **Ruleset hash** covers every file in `safety/`, plus `router_patterns.py`, `system.v1.txt`,
  `repair_messages.v1.yaml`, `text/normalize.py` and `privacy.py`. Any later change to
  `privacy.py` or `text/normalize.py` forces a `rules_v1` version bump.
- **R-33:** the `ollama` marker plus `addopts`; `WSI_RUN_OLLAMA_TESTS` is dropped entirely.
- **Test doubles:** a separate `WSI_ALLOW_FAKE_LLM` gate. `testing.FixtureRetriever`, owned by
  Phase 13, is the only fixture retriever.
- **Contract additions:**
  - `block_id`;
  - `notice_required` maps to `display_translation=true`;
  - one `rules_applied` entry per repair, drop or strip.
- **Identity** includes the retrieval versions and `retrieval_signature`.
- **Phase 14:**
  - persist `SanitizedQuestion` with `model_dump` and rebuild it with `model_validate`;
  - add `pipeline` to the import allowlist;
  - the schema walk must match whole field names, and must allow `kg_path`,
    `prompt_template(s)` and `prompt_set_version`;
  - names to adopt: `route_question`, `urgent_first`, `load_text_set`, `components_for`,
    `GenerationOutcome.evidence_packs`;
  - the file-backed answer cache is Phase 14's to build, and so is moving the safety-texts route
    (13-04 adds only a shim);
  - register the `ollama` marker in the backend too.
- **Phase 15:**
  - follow R-34 and `hoistEmergencyFirst`;
  - field renames: `owner` (not `origin`), `route.urgent_first` (not `urgent`), `rule_messages.*`
    (not `safety_messages.*`);
  - `display_translation` is a boolean; read the `rules_applied` entries.
- **Phases 5, 6, 7 and 11:**
  - 5: `paths.py`, `gpu_lease` and the Wilson interval;
  - 6: anchored `privacy.py` exports;
  - 7: `model_confidence` in 07-03;
  - 11: `text/normalize.py` and `is_fixture_source`, importable without `wsi_ai.retrieval` or
    `qdrant_client`.
- **Phase 12:** possibly stale when read, so verify. It mentioned `EVALFIXTURE_` (line ~270),
  `WSI_RUN_OLLAMA_TESTS` in its marker text (D-04) and `wsi_ai.text.vi`. `index_identity()` must
  include `retrieval_signature`.
- **Phase 17:** replay parity now covers decisions too.

## From Phase 14 (revised)
- **Waves:**
  - 14-01 depends on 05-04 and 13-01;
  - 14-02 depends on 13-04, 12-02, 11-04, 10-01, 10-03 and the Phase 6 privacy module;
  - 14-03 depends on 10-02, 10-03, and 04-03 for the live runs.
- **JobService** writes a heartbeat `data/jobs/dispatcher.json`, and there is a new
  `JobStore.requeue`.
  - While a batch CLI holds the lease, the dispatcher claims only gpu jobs with priority ≥ 10.
  - A low-priority waiter re-queues itself when a higher-priority job arrives.
  - The yielder ignores stale jobs and yields at most once per job.
- **Test settings:** one builder, `settings_factory.make_test_settings`, used by conftest,
  `ai_settings` and the import guard. The session-wide autouse guard skips the dev backend's
  runtime files by name.
- **`qa_turns`** gains `question_id_text`, `truncated` and `sanitized_json`. The worker rebuilds
  `SanitizedQuestion` (`model_validate`) and passes `GenerationRequest.sanitized`.
- **Yielding CLI** drops the encoder when it yields and reloads it after reacquiring. Live bounds:
  reserved VRAM ≤ 64 MiB, process VRAM ≤ 600 MiB, swap drop ≤ 256 MiB. These are estimates until
  Phase 4 measures them.
- **Test-only settings:** `WSI_ALLOW_SYNTHETIC_CORPUS` (requires `allow_fake_llm`) and
  `WSI_ASSISTANT_QUERY_EMBEDDER` (ollama|fake).
- **Owned by Phase 14:** `FileAnswerCache` with `read_answer(answer_id, expected_sha256=)` (Phase 15
  consumes it); `spec["llm"]` / `to_mapping()`; probe timeout `WSI_OLLAMA_PROBE_TIMEOUT_S`.
- **CONFLICT to reconcile with Phase 12:** Phase 14 expects `open_rag_index(allow_synthetic=…)` fed
  from `allow_synthetic_corpus` and an `embedder=` argument. Phase 12 (revised) defines
  `open_rag_index(settings, index_id=None)` with the synthetic switch coming only from
  `WSI_ALLOW_SYNTHETIC_CORPUS`. Resolution (R-32): read the switch from
  `settings.allow_synthetic_corpus`, whose only source is `WSI_ALLOW_SYNTHETIC_CORPUS`; add an
  optional `embedder=` parameter; keep `build_synthetic_index` importable.
- **Phase 13 must own:** `GenerationRequest.sanitized`, `to_mapping()`,
  `AuditStore.finish_orphaned`, `OllamaProvider.probe()`, FakeProvider scenarios,
  `model_weights_sha256`; the R-33 marker in `src/ai`.
- **Phase 5 must provide:**
  - `paths.py` (`jobs_dir`, `gpu_lock_path`);
  - a torch-free headroom check called before CUDA init;
  - `read_holder`, `update_holder`, `acquire(on_wait=)`;
  - clear the sidecar before releasing the lock;
  - a shared home for `pid_alive`.
- **Phase 15:**
  - text keys: `assistant.status.*` belongs to 14 and `assistant.reason.*` to 15;
  - status `reasons[]` are the 503 codes; `llm_unsupported_version` is a separate state; index
    states include `corrupt` (there is no `stale` index state);
  - route and parameter names to reconcile at 15 D-01.

## From Phase 8 (revised)
- **Waves:**
  - 08-01 depends on 04-01, 04-04, 05-02 and 05-04;
  - 08-02 depends on all of 08-01, plus 05-02 and 05-04;
  - 08-03 depends on 08-01, 08-02 and 07-01, plus runtime checks for the 06-03 QC output, the
    07-01 registry and the 07-02 split freeze.
- **New torch-free module** `wsi_ai.runtime.memory.ProcessTreeMemorySampler` (D-49), which
  measures memory for the whole process tree. Phase 7's pilot worker trial (07 D-08, "peak RSS
  < 3 GiB") has the same main-process-only flaw; consider moving `runtime/memory.py` into 07-01.
- **Weights CLI:** `verify_weights_file(spec, dest)` is a checksum-only helper; download and
  accept write a licence record.
- **Phase 6 `slides_qc.csv` vocabulary:**
  - `qc_status`: pass | fail
  - `mag_class`: 40x | 20x | other | unknown
  - `compression`: JPEG | J2K | other | unknown
  - `split`: train | val | test
- **New artifact** `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (schema
  `cohort-features/1.0`, with `cohort_extractions_sha256`). Phase 9 consumes it and requires N/N
  coverage.
- `gpu_busy` exit code = 5, aligned with Phase 7.
- **Phase 7:**
  - registry rows carry `slide_id, partition, extraction_id, patch_count, feature_id`;
  - stale reference: "Phase 8 D-34" should be D-35.
- **Phase 9:**
  - 09-02 must delete or invert both Phase 8 multi-encoder guards and both of their tests;
  - 09-02 depends on 08-02, which now requires all of 08-01.
- **Phase 14:** absorb the per-job headroom check (`MULTI_ENCODER_MIN_FREE_BYTES`) when it moves
  the lease into `main()`.
- **Phase 5:**
  - `paths.py`, including `processed_dir()` and `gpu_lock_path()`, plus `read_holder`;
  - a dead-host Ollama fixture is preferred there.
- **Pending ROADMAP/REQUIREMENTS edits:**
  - ROADMAP Phase 8 "Depends on" gains Phase 7 (for 08-03);
  - ENC-05 wording: "empty or explained" becomes "empty at close; run-time failures explained".

## From Phase 9 (revised)
- **Waves:**
  - 09-01 depends on 05-02 and 05-03;
  - 09-02 depends on 09-01, 05-02, 05-04, 08-02 and 07-03, and must merge before Phases 13/14
    persist anything;
  - 09-03 is wave 3 and depends on 09-01, 09-02, 05-01..04, 07-01..03 and 08-03.
- **R-29:**
  - V0 is referenced, never refit;
  - V1–V5 are refit and **all registered** (V4 with `--deployed`, the others as
    `ablation_member`);
  - `--stage freeze` writes `frozen_set.json` with six `registry:` refs by
    (model_id, weights_sha256).
- **Model card version chain:** 1.0 → 1.1 (Phase 9) → 1.2 (Phase 16). A `descriptive` wording
  code is added for Phase 16.
- **Paths:**
  - the coverage file is `experiments/runs/features_tcga_nsclc_v1/coverage.json`, while Phase 8
    uses `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` → **reconcile**;
  - fold checkpoints are at `variants/<V>/cv/fold_{k}_rep_{r}/checkpoint/`.
- **One attention reader:** Phase 9's `load_attention_arrays`, or it extends Phase 10's
  `load_attention` if that has landed.
- **Lease:** each `--stage` / `--estimate` run takes one lease before any CUDA use and holds it
  until exit.
- **07 D-16:** `run_cv_unit` must accept a lease the caller already holds, and must not take or
  release its own per unit.
- **Phase 16:** V1–V5 are registered, so update their cards too.
- **Phase 14:** refuse to persist results whose `pipeline_version` is not current.
- **Phase 5:** stats primitives (corrected t, Holm, Welch, Cohen's d, cluster bootstrap) and a
  run-dir resolver in `paths.py`.

## From Phase 6 (revised)
- **Waves:** 06-01 → 06-02 → 06-03. They depend on 04-01, 04-02, 04-04 (data only), 05-01 and the
  Phase 5 plan that lands `paths.py` (05-04 expected — Phase 5 must confirm).
- **`wsi_ai.privacy` (D-56/D-58), a stable contract that Phase 13 hashes:**
  - `scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False)`;
  - `assert_public_payload_clean`;
  - `PrivacyLeakError`.

  Findings carry no matched text. `PATH_LIKE` exempts `/api/…` URLs (`dzi_url`, `overlay_url`),
  and the Windows drive-root pattern must not match `https:/`.
- **`wsi_ai.datasets.tcga_nsclc`** (imports without torch, httpx or openslide): `TCGA_ACKNOWLEDGEMENT`,
  `GDC_CITATION`, `ATTRIBUTION_TEMPLATE`, `public_dataset_summary(task)`, `PATCH_DEFINITION`,
  `MPP_40X` / `MPP_20X`.
- **DATA-06** is recorded as Partial until Phase 15 RPT-03 passes.
- **New `X_UNSAFE_NAME` exclusion** plus a containment check `E_UNSAFE_PATH`. The quarantine is
  `data/raw/tcga_nsclc/quarantine/` with a `.quarantined` suffix; `data/staging/` is not used.
- **Handoff to 04-04:** Phase 4 spike slides must not sit under `data/raw` while the backend or UI
  runs before 06-01 task 1 lands, or they must get a `.spike` suffix.
- **Phase 4 renumbering:** 04-CONTEXT references to "Phase 6 D-32..D-34" now mean D-34 and D-36.
  Phase 4 D-15 removes `/api/health`'s absolute path.
- **Cohort contracts:**
  - `dataset.fold_column: fold` is the only fold contract;
  - failures come back via `qc_slides.py add-failure --patient-key`;
  - `qc/headers_v1.jsonl` is the only canonical header file.

## From Phase 15 (reviewed)
- **Waves:** 15-01 → 15-02 → 15-03, each with explicit `depends_on` (plans in Phases 6, 7, 10, 13
  and 14).
- **`reports` table:** 15 D-42 holds the full CREATE TABLE, appended as `(2, SCHEMA_V2_REPORTS)`
  to Phase 14's `MIGRATIONS`, because Phase 14 does not create it.
- **Answer contract:** D-03 now copies 13 D-47 field for field, checked by `contractKeys.test.ts`
  against the pinned `answer_contract.schema.json`.
- **E2E harness:** extends Phase 10's `clean`/`seeded` projects and adds `llm-offline` and
  `index-missing`. It needs `WSI_ALLOW_SYNTHETIC_MODELS` and `WSI_ALLOW_FAKE_LLM`, with the audit
  DB and knowledge dir isolated.
- **Texts:** `report_ui.v1.{en,vi}.yaml`, appended to Phase 14's `TEXT_SETS`. Phase 15 owns the
  `assistant.reason.*` chrome keys.
- The citation function is `renumber_citations` (Phase 17 calls it).
- **Phase 14:**
  - name `assistant_ui.v1` per language, as 13 D-42 does;
  - document where `read_answer`'s `expected_sha256` comes from;
  - drop the "Deltas for Phase 15" line: `llm_unsupported_version` stays a separate state;
  - optionally unify the `lang` / `language` query parameters.
- **Phase 13:**
  - D-47 says "Phase 15 D-05" where it means D-03;
  - **CONFLICT:** 13 D-43 formats confidence as `0,87`, while Phases 10 and 15 print `87,4%`. Pick
    one per-locale format so Phase 17's C5 check has a single target;
  - accept the `e2e_mixed` fake scenario (15 D-05c).
- **Phase 10:** accept the seeder's `--only` flag and a `processed_dir` field in its fixture JSON
  (15 D-05h).
- **Open UX choice:** Ask stays disabled while the LLM is down, which also hides crisis answers the
  router could serve without the LLM (REPORT-UI §5.4). Revisit this.

## From Phase 18 (reviewed)
- **Waves:** 18-01 (wave 1) → 18-02 (wave 2), with explicit `depends_on` (e.g. 16-02, 17-04,
  05-04, 11-04, 14-03).
- **D-05a:** one rules block for R-25..R-40.
  - Committed JSON holds only repo-relative paths or `<repo>`/`<clone>`/`<data-root>`
    placeholders.
  - Today `config.py:30` resolves relative to the CWD; the Phase 5 helper fixes this.
- **Reproduction:**
  - builds and activates the index in a temp dir;
  - checks Ollama models by digest only, with pulling opt-in and failing closed;
  - uses a temp copy of `data/processed` and a temp audit DB;
  - commits tasks 1–5 before running `reproduce_v1`, which refuses a dirty tree.
- **Committed snapshots:**
  - `v1_report_sources.json`, checked by `--verify-origins`;
  - paper values come from Phase 16's committed `paper_reference_values.yaml` (Phase 16 must
    commit it);
  - the release freeze recomputes the Phase 17 `rcfg_`/`gcfg_` fingerprints and the model weights
    hash.
- **Still UNVERIFIED:** Phase 11 CLI and env names, because 11-CONTEXT did not exist yet. This is
  a consistency-pass item.
- **Lint:** `ruff --isolated` shows 14 existing findings (13 unused imports, 1 B904), all
  non-semantic.
- The paper PDF is committed (72ea79c); U-4 is "keep or remove", default keep.

## From Phase 4 (reviewed)
- **Waves:** strictly serial, 04-01 → 04-02 → 04-03 → 04-04. Reasons: one GPU, CUDA tests in the
  wsi_ai suite, measurement hygiene and the shared DECISIONS.md.
- **ADRs:** ADR-28..31 are drafts that the user accepts at phase verification. A SPK-01 fallback
  changes the locked decision D2, so it needs explicit user acceptance. ADR-25 is reserved by
  Phase 14 (D-43).
  → The ADR numbering across phases needs a consistency check.
- **New `MppOutOfToleranceError(ValueError)`:** tolerance 0 keeps today's behaviour. It accepts
  MPP up to 0.5263 (relative error ≈ 5.26 %). Phase 6 consumes it.
- The existing silent cap is `max_grid_patches` (`max_patch_count` limits nothing today).
- **Committed benchmark JSON** uses the R-28 anchored patterns: no GDC UUIDs, no `data/` paths,
  no slide file extensions, no URLs. GDC UUIDs stay in git-ignored `data/spikes/gdc/`.
- **spikelib** resolves paths from `Path(__file__)` and `WSI_*`, and `--out` is confined to
  `experiments/benchmarks/`.
- **SPK-01 GO/FALLBACK** uses only R-15's speed and swap criteria; structured-output validity is
  recorded as a finding for Phase 13. Qwen2.5-3B is never a candidate.

## From Phase 17 (revised)
- **Waves:** serial 17-01 → 17-02 → 17-03 → 17-04. The joint freeze and ALL test campaigns
  (retrieval included) run in 17-04, so 17-01's "one-time test run" is tooling only
  → update the ROADMAP plan descriptions.
- **R3-P:**
  - `WSI_ALLOW_SYNTHETIC_CORPUS=1` is set only in the poisoned-index build and R3-P worker
    subprocesses;
  - it sends `GenerationRequest(allow_synthetic=True)` → Phase 13 must accept `evalfixture_`
    evidence under that flag;
  - report carve-out: rows labelled "poisoned-fixture condition (test instrument)".
- **Publication guard per metric family:** generation quality BLOCKED without a TRAINED-ON-REAL
  model; retrieval, safety, audit and systems stay REAL-VERIFIED ("runtime mechanics; synthetic
  M1"). Flags: `--allow-synthetic-m1` and `--allow-synthetic-dry-run`.
- **P6(b):** opt-in via `--unsafe-cpu-llm` plus user approval, with RAM and swap
  preconditions and abort thresholds.
- **D-52:** absolute path resolution everywhere; the in-process apps use temp stores.
- **Eval venv:** `/usr/bin/python3.12`, `requirements-eval.lock` with `--require-hashes`, wsi-ai
  installed `--no-deps -e`.
- **Qrels:** Phase 12's `qrels/1.0` unchanged. The frozen protocol lives in the committed
  `eval_protocol_rag.frozen.json`.
- **Phase 5 (05-04):** permutation exact/MC, cluster bootstrap with a generic key, a test lock
  whose subject is a mapping, `runtime/paths.py` (incl. `experiments_runs_dir()`), the GpuLease
  API.
- **Phase 11:**
  - builder parameters: registry override, output root, `activate=False`;
  - `index activate` refuses fixture indexes (`index_contains_fixture`);
  - `is_fixture_source`;
  - open an index by explicit dir with a `knowledge_dir` override;
  - honour `WSI_ALLOW_SYNTHETIC_CORPUS`.
- **Phase 12:** the gold validator must be callable as a function, and the manifest carries
  `authorship_label`.
- **Phase 13:**
  - a `route_fn` keyword on `run_generation`;
  - a standalone digest-check helper for the Selene tag;
  - `allow_synthetic` accepts `evalfixture_` evidence;
  - D-62 "don't change addopts" conflicts with R-33 → verify, because Phase 13's revision
    reportedly fixed it.
- **Phase 14:** Settings accept explicit absolute paths for every dir; PriorityYielder callbacks
  are usable from CLIs.
- **Phase 15 / 13:** one per-locale confidence formatter. Settle the 13 D-43 (`0,87`) vs 10/15
  (`87,4%`) conflict before 17-03.

## From Phase 11 (new)
- **Waves:** 11-01 → 11-02 → 11-03 → 11-04. `wsi_ai/text/normalize.py` lands in 11-01, and
  `kg.json` stores the alias keys.
- **R-32:** `is_fixture_source`; `synthetic_corpus_allowed(environ)` is true only when
  `WSI_ALLOW_SYNTHETIC_CORPUS="1"`, with no bypass keyword. `index activate` refuses fixture
  indexes (`index_contains_fixture`), and `evalfixture_` indexes are refused everywhere.
- **Pins** live in a machine-written `knowledge/sources.lock.yaml`, not in a `fetch:` block
  (a deviation from CORPUS §5.2).
- **Identity:** `vec_` covers content only; `idx_` adds the metadata snapshot, the KG and the
  query template.
- **Phase 11 owns `open_rag_index`:** a verified opener for checks 1–3 and 5–8 with 12 D-08's
  reason codes, and no Qdrant. Phase 12 keeps its public wrapper of the same name and adds only
  the templates check and Qdrant hydration.
  → Phase 12 D-20 must call it rather than reimplement checks 5–8.
  → Phase 12 D-08 must re-export Phase 11's `IndexUnavailableError`, `IndexIncompatibleError` and
  `EmbedderUnavailableError`.
- **Phase 12 D-43:** `build_synthetic_index` is a thin wrapper over Phase 11's helper, and uses
  `synthetic_task`. The `index search` forwarding stub already ships in Phase 11.
- **Phase 14 D-01 / D-18 / D-30:** replace the old
  `open_rag_index(indexes_dir, …, allow_synthetic=…)` with Phase 12's
  `open_rag_index(settings, index_id, *, embedder)`, using absolute dirs. `read_chunk`, the
  manifest reader and `index_refs.external_reference_ids` are delivered by Phase 11.
- **Phase 13:**
  - D-24 / 13-02: Phase 11 owns the `GlossaryFile` model and the glossary file (in 13's schema);
    13's `load_glossary` wraps it, and `wsi_ai.knowledge.glossary` goes on 13 D-02's import
    allowlist. The glossary is not indexed (13 D-16 mentions "glossary chunks" → fix);
  - D-45: `sources.json` = `{sources: {id: SnapshotEntry}}`, with `attribution.no_endorsement` and
    a `display_allowed` flag separate from the licence permission.
- **Phase 17 D-35:** the builder parameters are delivered, but there is no `activate` field (a
  build never activates). Fixture raws are pinned with `fetch.pin_file` into a merged `knowledge/`
  copy, and poisoned documents are dropped at build (build-time quarantine).
- **Phase 18 R05/R06:** offline check = `sources validate` + `sources verify` against the lock
  file; rebuild = `index build --device cpu` with an absolute temp `WSI_INDEXES_DIR`.
- **Env vars:** `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR` (new), `WSI_INDEXES_DIR`,
  `WSI_RAG_INDEX_ID`, `WSI_KB_*`, `WSI_NCBI_*`. Relative values resolve against the repo root;
  a value that escapes the repo is an error.
- **User questions:**
  - U-3: KG authorship. By default the executor drafts the edges and the user reviews each one;
    the label must be truthful, in the spirit of R-38;
  - U-4: index the VI first-party explainer marked UNVERIFIED (default yes);
  - install `wsi-ai[rag-build]`;
  - accept a smaller KG (via an ADR) if fewer than 80 edges can be backed by quotes.

## From Phase 5 (new) — open conflicts
- The test-lock file is `<test_set_sha256>.json`, not `<cv_split_sha256>.json`. Fix in 07 D-03(f)
  and 16 D-07.
- 07 D-13: make one `make_cv_split` call with `fold_columns` and `inner_val_fraction`.
- 07 D-15/16 and 09 D-25: `CVContext` subclasses `TrainingContext`. Phase 7 drops its
  logits/lr-history and extraction-pin tasks, which Phase 5 delivers.
- 16: `gpu_busy` is exit 5, not 75.
- 8 D-33: only the API-side 422 remains Phase 8's; the pipeline refusal moves to Phase 5.
