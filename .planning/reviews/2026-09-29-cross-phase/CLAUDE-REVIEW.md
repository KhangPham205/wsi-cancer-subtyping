I have enough verified evidence. Here is the review.

---

# Cross-AI review — phases 04–18 design & plan-breakdown (round 2)

**Repository:** `/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping` @ `a21eefe` (branch `planning/v1-clinicgraphrag`). Repository access was available; all citations below were read at this HEAD.

## 1. Summary and verdict

**Verdict: NEEDS REVISION** — scoped to the **CONTEXT.md design contracts and their prospective Plan Breakdown sections** for phases 04–18.

Explicitly **not** approved and not assessed here:

- There are **zero `*-PLAN.md` execution artifacts**. Nothing in this review authorizes execution, and "plans" below means the 48 prospective plan IDs embedded in the CONTEXT files.
- No clinical, legal, licence-currency or library-version claim is made. No paper review was performed; `docs/s44163-026-01492-w.pdf` was not opened.
- No test suite was run and no source was modified. Absent future modules are expected, not findings.

The design is unusually disciplined for its size: ownership tables, explicit `depends_on`, identity pins, honesty levels and anti-leak scanning are carried consistently across fifteen contexts. What blocks readiness is a small number of **owner/consumer contract contradictions that would fail at the first line of implementation**, concentrated in four seams: (a) the held-out test lock and CV splitter API (Phases 5/7/9/16), (b) the RAG index opener and its verification ownership (Phases 11/12/14), (c) the poisoned-evaluation gate (Phases 13/17), and (d) the inference-pipeline-version ordering between the vision and knowledge tracks (Phases 9/13/14).

A prior host-lane review at this same content (`.planning/reviews/2026-09-29-cross-phase/HOST-REVIEW.md`, source commit `0968395`) recorded 14 findings, all `status: open`; the contexts have not changed since. I re-derived each independently from the files rather than inheriting it — **XR-01..XR-14 below are re-verified, not copied**, with my own citations, and four are sharpened. **XR-15..XR-19 are new.** Two leads in `_crossphase_notes.md` that I checked turned out already resolved and are recorded under Strengths instead.

## 2. Coverage table

| Phase | Files / interfaces reviewed | Verdict |
|---|---|---|
| 04 | `04-CONTEXT.md` (D-01..D-08 hygiene, MPP tolerance, spikelib, ADR-26..31 block, plans 04-01..04-04) | **PASS** — no cross-phase conflict found |
| 05 | `05-CONTEXT.md` D-01..D-04 (paths/isolation), D-10..D-16 (`CVConfig`, `make_cv_split`, `cv_split.json`), D-39 (`TestLock`), exit-code table; plans 05-01..05-04 | **NEEDS REVISION** (XR-01, XR-02, XR-03, XR-08) |
| 06 | `06-CONTEXT.md` D-56/D-58 `wsi_ai.privacy`, `tcga_nsclc` constants, consumer table :371; plans 06-01..06-03 | **NEEDS REVISION** (XR-09) |
| 07 | `07-CONTEXT.md` D-03 (lock preflight, run-dir scan), D-05/D-06 (CLI flags, lease order, exit codes), D-13 (frozen split), D-15/D-16 (runner, `CVContext`), D-30/D-32; plans 07-01..07-03 | **NEEDS REVISION** (XR-01, XR-02, XR-03, XR-09) |
| 08 | `08-CONTEXT.md` D-42/D-45/D-49, `cohort_features_v1.json`, `forbid_internal_ids` stance :59; plans 08-01..08-03 | **NEEDS REVISION** (XR-09); ROADMAP dep gap (XR-17) |
| 09 | `09-CONTEXT.md` D-04 (ordering), D-15/D-17 (`result.json`), D-25/D-26 (runner, variants), D-36..D-39 (freeze, sensitivity); plans 09-01..09-03 | **NEEDS REVISION** (XR-02, XR-03, XR-07) |
| 10 | `10-CONTEXT.md` D-19 (card/`model_confidence`), D-43 (`format.ts`), D-45/D-46 (safety texts v0), D-47..D-49 (XAI-06 library and CLI); plans 10-01..10-03 | **NEEDS REVISION** (XR-11, XR-15) |
| 11 | `11-CONTEXT.md` D-04/D-05 (deps, settings, `paths.py`), D-13 (fixtures), D-37 (build), D-39 (`open_rag_index`), alias rules :173-178; plans 11-01..11-04 | **NEEDS REVISION** (XR-04, XR-06, XR-08, XR-10, XR-13, XR-14) |
| 12 | `12-CONTEXT.md` D-06/D-08 (settings, errors), D-12 (linking), D-20 (opener + checks), D-34 (`evidence_io`), D-36..D-42 (gold set); plans 12-01..12-03 | **NEEDS REVISION** (XR-04, XR-10, XR-14, XR-16) |
| 13 | `13-CONTEXT.md` D-02 (import allowlist), D-08 (gates), D-15 (confidence), D-43/D-44 (texts, block order), D-47..D-57; plans 13-01..13-04 | **NEEDS REVISION** (XR-05, XR-07, XR-11, XR-16) |
| 14 | `14-CONTEXT.md` D-01/D-02 (upstream table), D-09/D-10 (error codes), D-21/D-22 (store, migrations), D-24 (artifacts), D-30; plans 14-01..14-03 | **NEEDS REVISION** (XR-04, XR-07, XR-16) |
| 15 | `15-CONTEXT.md` D-03 (answer contract), D-35/D-36 (texts, formatting), D-42 (`reports` migration), D-61; plans 15-01..15-03 | **NEEDS REVISION** (XR-11) |
| 16 | `16-CONTEXT.md` :28 (attention library boundary), D-03 (frozen set), D-07 (lock), D-27/D-28 (CLI, layout), D-33/D-34; plans 16-01..16-02 | **NEEDS REVISION** (XR-01, XR-12, XR-15) |
| 17 | `17-CONTEXT.md` D-02/D-03 (M1, honesty), D-35 (poisoned build), R3-P gate :437, D-50 (guards), C1..C5 :490-498; plans 17-01..17-04 | **NEEDS REVISION** (XR-05, XR-11) |
| 18 | `18-CONTEXT.md` D-02/D-03 (release manifest), R01..R12 reproduction steps :288-310; plans 18-01..18-02 | **NEEDS REVISION** (XR-13) |

**Honestly unverified scope.** I read the full `_crossphase_notes.md`, the prior host review, ROADMAP/REQUIREMENTS/SUMMARY, and targeted sections (typically 100–400 lines) of each CONTEXT selected by cross-reference greps — **not all ~15,700 context lines line-by-line**. Existing source was consulted only where a finding required it (`AGENTS.md`, `docs/DECISIONS.md` ADR count). I did **not** re-verify `src/ai/wsi_ai/**` symbol-by-symbol; where a finding depends on current code behaviour I say so. The per-phase `*-REVIEW-ISSUES.json` files (earlier per-phase rounds) were read only as leads.

## 3. Findings

Severity: HIGH = would fail or silently corrupt an invariant on first implementation; MEDIUM = material contract conflict or scheduling hazard; LOW = documentation drift. All are **confirmed contradictions** in the contexts unless marked *open question*.

---

### XR-01 — HIGH — Held-out test lock has two incompatible key namespaces
**Phases/plans:** 05-04 (owner), 07-02, 09-03, 16-01.

Phase 5 owns `TestLock` and keys it by the **content of the test set**: `path = <root>/<task_id>/<test_set_sha256>.json` (`.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:702`), with `test_set_sha256 = sha256("\n".join(sorted(slide_ids)))` (`05-CONTEXT.md:219`), and states the rule explicitly: "The key is the **content of the test set** … not the sha of" the split file (`05-CONTEXT.md:711`).

Both consumers key it by the **CV split file hash**: `07-CONTEXT.md:147` — "`test_access_count` is read from the Phase 5 lock (… `data/eval_locks/<task_id>/<cv_split_sha256>.json`, the path Phase 16 uses)"; and `16-CONTEXT.md:81` — "Lock file: `data/eval_locks/tcga_nsclc_luad_lusc/<cv_split_sha256>.json`", repeated at `16-CONTEXT.md:660`.

**Failure mechanism.** `cv_split_v1.json` hashes over folds, repeats, inner splits, extraction pins and serialization (`05-CONTEXT.md:246-263`); the test membership is a small subset of that content. Any change to development folds — precisely what Phase 7 pilot G and Phase 9's sensitivity freeze do — yields a new `cv_split_sha256` and therefore a **fresh lock file with count 0** over the *same* held-out patients. Phase 7's `test_access_count == 0` preflight and Phase 16's `access_index` then read different files than Phase 5 writes, and the "unlock once" guarantee (EVL-02, EVV-01, success criterion 1 of Phase 16) is not enforced by anything.

**Owning-phase fix.** Phase 5 keeps the contract. Phase 7 D-03(f) and Phase 16 D-07/D-27 must read and write `<test_set_sha256>.json` (available as `cv_split.json → test.slide_ids_sha256`, `05-CONTEXT.md:256`), retaining `cv_split_sha256` as provenance inside the access record only. Phase 9 preflight must use the same key.

**Verification check.** Build two `cv_split` files differing only in repeat-1 fold assignment; assert the resolved lock path and `access_count` are identical for both, and that a second checkpoint set against the same test IDs is refused without `--new-test-access --reason`.

---

### XR-02 — HIGH — CV consumers call `make_cv_split` with parameters `CVConfig` does not define
**Phases/plans:** 05-01 (owner), 07-02, 09-03.

`CVConfig` (`05-CONTEXT.md:160-175`) has fields `n_folds, n_repeats, grouping, test_strategy, test_fraction, fold_columns, inner_val_fraction, seed, on_missing_class, fold_class_balance_tolerance, fold_size_tolerance`. It is a **frozen dataclass** (`:162`) and its validation requires `len(fold_columns) == n_repeats` (`:178-179`).

Phase 7 D-13 calls it as `make_cv_split(dev, CVConfig(grouping=SITE, strategy=site_preserved_kfold, fold_column="fold", n_folds=5, inner_fraction=0.15, …))` (`07-CONTEXT.md:342`) and then separately `CVConfig(grouping=SITE, n_folds=5, seed=1337+r, inner_fraction=0.15, …)` for repeats 1–2 (`07-CONTEXT.md:343`). Phase 9 D-39 repeats the pattern: `CVConfig(grouping=PATIENT, n_folds=5, seed=2337+r, inner_fraction=0.15, …)` for `r = 0..2` (`09-CONTEXT.md:483`).

**Failure mechanism.** Two distinct defects. (1) `strategy=`, `fold_column=` and `inner_fraction=` are not fields — a literal implementation raises `TypeError` at the first freeze-split run; the correct names are `fold_columns` and `inner_val_fraction`. (2) More insidiously, Phase 5's `make_cv_split` generates **all** `n_repeats` internally (`05-CONTEXT.md:188-196`, repeat seed `seed + r`), while Phases 7 and 9 call it **once per repeat** with an already-incremented seed. With the default `n_repeats=3`, three calls produce nine repeat sets with seeds {1338,1339,1340}, {1339,1340,1341}, … — overlapping fold assignments that silently violate the "every dev slide is val exactly once per repeat" assertion (`05-CONTEXT.md:235`) or produce a 9-repeat split that no downstream consumer expects.

There is a third, smaller divergence in the same seam: Phase 7 D-13 describes `--verify` recomputing "canonical JSON (sorted keys, **fixed separators**, no timestamps)" (`07-CONTEXT.md:340`), while Phase 5 defines canonical bytes as `json.dumps(d, indent=2, sort_keys=True, ensure_ascii=True) + "\n"` (`05-CONTEXT.md:247`). Two writers, two byte streams, two pinned hashes.

**Owning-phase fix.** Phase 7 D-13 and Phase 9 D-39 must each make **one** `make_cv_split(dev, CVConfig(..., n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337))` call (Phase 9: `grouping="patient"`, its own seed base, and an explicit `test_strategy`), and use Phase 5's `write_cv_split`/`load_cv_split` for serialization. Delete the per-repeat loop and the local canonical-bytes rule.

**Verification check.** Execute the exact Phase 7 and Phase 9 call expressions against Phase 5's synthetic fixture; assert `len(split.folds) == 15`, exactly one `RefitSplit`, unit seeds `1337+100r+k`, one `test_set_sha256`, and that `freeze --verify` byte-compares clean.

---

### XR-03 — HIGH — `CVContext` is not declared as the shared runner's input type
**Phases/plans:** 05-03 (owner), 07-02, 09-03.

Phase 7 D-16 defines `CVContext(cfg, task, dataset, processed_dir, selectors, extraction_ids, architecture, model_config, training_config, provenance, test_ids, test_policy, lease)` (`07-CONTEXT.md:401`) as a standalone type, and D-15 types `run_training(ctx: CVContext, …)` (`07-CONTEXT.md:389`). Phase 9 D-25 then assumes that object is already the generic runner input — "whose `CVContext` already carries `selectors`, `architecture`, `model_config` and `lease`. If Phase 5/7 already made them generic, only the tests are added" (`09-CONTEXT.md:296`). Phase 5 owns `run_training` (05-03, `05-CONTEXT.md:1511` lists it under Phase 5 ADRs) and, per the project's own reconciliation note, expects `CVContext` to **subclass** `TrainingContext` with an explicit `model_config → model_overrides` mapping (`_crossphase_notes.md:491-492`).

**Failure mechanism.** Nothing in 07-CONTEXT or 09-CONTEXT states the inheritance or the field mapping. An executor following 07-CONTEXT literally builds a second, incompatible context type in `training/runner.py`, and Phase 5's `run_training` either rejects it or — worse — a second runner implementation is created, defeating the "one implementation" convention (`AGENTS.md`, "One implementation: algorithms/models live in `wsi_ai`"). Phase 9 then generalizes the wrong one, and V0-vs-V4 comparability (FUS-03's core claim: identical folds, identical seeds, identical subsample indices) rests on two code paths.

**Owning-phase fix.** Phase 5 05-03 declares `TrainingContext` and states that `CVContext` extends it; Phase 7 D-15/D-16 adopts the subclass and names the `model_config`↔`model_overrides` mapping; Phase 9 D-25 supplies only variant overrides and drops "if … already made them generic".

**Verification check.** Drive one synthetic Phase 7 CV unit and one Phase 9 V4 unit through the *same* `run_training`; assert identical effective model parameters, identical extraction pins, and that `logits` and `lr` history appear in both reports.

---

### XR-04 — HIGH — The assistant worker calls an `open_rag_index` signature that no longer exists
**Phases/plans:** 11-04, 12-02 (owner), 14-02.

Phase 12 owns the public opener: `open_rag_index(settings: RetrievalSettings, index_id: str | None = None, *, embedder=None) -> RagIndex`, and is emphatic — "The directories, host, timeout and synthetic switch all come from `settings` (D-06); there is **no separate `allow_synthetic` keyword** (R-32)" (`12-CONTEXT.md:262`). Phase 11's low-level function is the *different* `open_rag_index(indexes_dir, index_id=None, *, knowledge_dir, pinned_index_id, embedder, load_vectors, environ)` (`11-CONTEXT.md:600`), wrapped by Phase 12 (`11-CONTEXT.md:619`).

Phase 14 calls neither. Its upstream table records `open_rag_index(indexes_dir, index_id, knowledge_dir, *, embedder=None, allow_synthetic=False, ollama_host, embed_timeout_s=60)` (`14-CONTEXT.md:48`); D-02 instructs "`open_rag_index(..., allow_synthetic=)` receives `allow_synthetic_corpus`" (`14-CONTEXT.md:66`); the settings table repeats "passed as `open_rag_index(allow_synthetic=)`" (`14-CONTEXT.md:265`); and the 14-02 plan spells out the call: `open_rag_index(indexes_dir, spec["index_id"], knowledge_dir, embedder=…, allow_synthetic=spec["allow_synthetic_corpus"], ollama_host=…)` (`14-CONTEXT.md:411`).

**Failure mechanism.** `allow_synthetic` and `ollama_host` are accepted by neither function, and Phase 11's takes `knowledge_dir` keyword-only while Phase 14 passes it positionally. `TypeError` on the first real assistant job — which is exactly the path 14-02's flagship test `test_insight_job_with_retriever_adapter_on_synthetic_index` exercises, so SVC-04's synthetic-tested evidence cannot be produced.

**Owning-phase fix.** Phase 14 D-02/D-30 and the 14-02 plan construct a `RetrievalSettings` from the worker spec (absolute dirs, host, `allow_synthetic_corpus` sourced only from `WSI_ALLOW_SYNTHETIC_CORPUS` per R-32) and call `open_rag_index(settings, index_id, embedder=…)`. Delete the "add a separate `allow_synthetic` keyword" instruction at `14-CONTEXT.md:66` and the superseded-handoff note at `:910`.

**Verification check.** The production `RetrieverAdapter` opens a Phase-11-built synthetic index through the Phase 12 wrapper and grounds an answer; the identical call with the environment switch unset raises `IndexIncompatibleError("synthetic_refused")`.

---

### XR-05 — HIGH — The poisoned-evidence evaluation opens the wrong Phase 13 gate
**Phases/plans:** 13-01/13-04 (owner), 17-03, 11-04.

Phase 13 D-08 separates two gates. Model provenance: `PROVENANCE_SYNTHETIC` "raises `SyntheticModelRefusedError` unless `allow_synthetic`" (`13-CONTEXT.md:168`). Fixture **evidence** is a different gate: "These are refused with `TestDoubleRefusedError` unless **`allow_fake_llm`**: a FakeProvider; the FixtureRetriever; any evidence item for which … `is_fixture_source(source_id, flags)` is true (`synthetic_*` …, `evalfixture_*`, or item `flags.synthetic`)" (`13-CONTEXT.md:169`).

Phase 17 misquotes this: "13 D-08 raises `TestDoubleRefusedError` for synthetic evidence unless `allow_synthetic`. The R3-P worker therefore sends `GenerationRequest(allow_synthetic=True)`" (`17-CONTEXT.md:437`).

**Failure mechanism.** The R3-P condition's entire purpose is to feed `evalfixture_` poisoned chunks to the real provider and measure exposure and ASR (EVR-03). With only `allow_synthetic=True` set, Phase 13's evidence gate fires `TestDoubleRefusedError` **before any generation**, so R3-P produces zero rows, the poisoned-collection ASR and exposure-rate metrics in EVR-03 are unobtainable, and the 17-04 exit checklist cannot close. The complication is that the correct flag, `allow_fake_llm`, *also* admits FakeProvider under Phase 13's rule — which Phase 17's own publication guard refuses in every family (`17-CONTEXT.md:592`).

**Owning-phase fix.** Phase 13 D-08 splits the fixture-evidence permission from the FakeProvider permission (e.g. an explicit `allow_fixture_evidence`), or Phase 17 D-35 states that the isolated `_r3p-worker` sets `allow_fake_llm` **and** asserts a real `OllamaProvider` plus SHIP's exact `m1_sources`. Either way, one phase must own the distinction; today neither does.

**Verification check.** An isolated R3-P run reaches the real provider and emits watermarked answers; the identical input without the evidence permission is refused; SHIP, NOROUTER and the parent `eval_rag.py` process keep their existing refusals; no FakeProvider row can reach a published family.

---

### XR-06 — HIGH — Index build verifies staged output with checks that require it to be published
**Phases/plans:** 11-04 (owner), 12-02, 18-01.

Phase 11 D-37's build sequence writes "the 5 files and the manifest with `status: "verifying"`" into a `.tmp-*` directory (`11-CONTEXT.md:577`, tmp dir created at `:575`), then step 9: "**Verify with the `open_rag_index` checks** and the audits (D-38)" (`11-CONTEXT.md:578`), and only then step 10 sets `status: "completed"` and `os.replace(tmp, final)` (`:579`).

But `open_rag_index` check 2 requires "the manifest parses; **`status == completed`**; **the name equals the `index_id`**" or it raises `index_corrupt` (`11-CONTEXT.md:610`), and check 1 requires "The pattern matches and the dir exists" (`:609`) against a directory literally named `.tmp-idx_…`.

**Failure mechanism.** Every new build fails its own pre-publication verification at check 1 or 2, so `index build` can never succeed and KB-05/KB-06 cannot close. Weakening the public opener to accept `verifying`/`.tmp-*` would instead remove a real boundary — the same boundary the existing feature-cache reader deliberately enforces for unpublished artifacts (`src/ai/wsi_ai/features/feature_store.py`, the atomic-publish convention recorded in `AGENTS.md`, "Feature caches … written atomically") — and would let Phase 12 and Phase 18 R06 read half-built indexes.

**Owning-phase fix.** Phase 11 D-37/D-39 defines a **private staged validator** taking an explicit expected `index_id` and accepting `status: "verifying"` in a `.tmp-*` dir, sharing the content/hash/schema check functions (3–8) with the public reader while keeping the publication-state checks (1–2) strict at the public boundary. `verify_index` already has the right shape for this (`11-CONTEXT.md:621`).

**Verification check.** A valid new build passes staged audits and becomes publicly readable only after the rename; `open_rag_index` refuses any `.tmp-*` or `verifying` directory; SIGKILL before publication never exposes a `completed` index (this is already 11-04's `test_kill_mid_embed_leaves_only_tmp`).

---

### XR-07 — HIGH — Real assistant persistence has no enforced dependency on the `1.1.0` pipeline bump
**Phases/plans:** 09-02 (owner), 13-04, 14-02, 15-03.

Phase 9 D-04 states the ordering requirement but only advisorily: 09-02 "must merge before Phase 13/14 persist any `ins_`/`ans_`/`rep_` that cites an `inference_id` of a `trained_on_labeled_data` model. **Phase 14 can enforce this** by refusing a result whose `pipeline_version` differs from the current `INFERENCE_PIPELINE_VERSION`" (`09-CONTEXT.md:114`, repeated at `:647`).

Phase 14 does not enforce it. `grep -n pipeline_version` over `14-CONTEXT.md` and `13-CONTEXT.md` returns **nothing**; the only occurrence in the downstream track is Phase 15's report snapshot field (`15-CONTEXT.md:232`). Phase 14's insight-creation guards are slide freshness and provenance (`14-CONTEXT.md:346-347`, D-25), never pipeline version. ROADMAP lists Phase 14 as depending on "Phase 13, Phase 10" only (`.planning/ROADMAP.md:398`), with no edge to Phase 9.

**Failure mechanism.** ROADMAP's Track B (`:66-70`) reaches Phase 14 through Phase 10 and a Phase 7 V0 checkpoint without 09-02. `INFERENCE_PIPELINE_VERSION` is a component of `inference_id` in current code (`src/ai/wsi_ai/inference/results.py`, per `AGENTS.md`'s ID conventions), and R-17 folds `inference_id` into `ins_`/`ans_`/`rep_`. Insights, answers and PDF reports persisted against `1.0.0` real-model inferences therefore carry identities that the 09-02 bump invalidates wholesale — a silent cache-and-audit corruption discovered only when Phase 17's provenance audit (C1–C5) runs.

**Owning-phase fix.** Phase 14 D-25 adds a pipeline-version precondition before creating any persisted assistant artifact for a `trained_on_labeled_data` result (a new error code alongside `index_incompatible`), applied to insight, follow-up and report paths and to cache reuse. ROADMAP adds Phase 9 to Phase 14's `Depends on` for the real-persistence path, while allowing synthetic-only development earlier.

**Verification check.** A fixture with a real-provenance `1.0.0` inference cannot persist a production insight; a `1.1.0` inference succeeds; explicitly synthetic early-development fixtures remain permitted and are labelled.

---

### XR-08 — MEDIUM — `wsi_ai/runtime/paths.py` has two owners and two environment-value policies
**Phases/plans:** 05-04, 11-01, 12-01.

Phase 5 D-01 defines the module and a strict policy: "Env values pass through `expanduser()` and must then be absolute. **A relative value raises `PathConfigError`**" (`05-CONTEXT.md:81`-ff), with `repo_root()` validated by "must contain `src/ai/wsi_ai` and `experiments/`" (`:61`), and the accessors named `data_root()` / `raw_data_dir()` (`:62-63`).

Phase 11 D-05 states the opposite policy — "an absolute value is used as given; **a relative value resolves against `paths.repo_root()`**" (`11-CONTEXT.md:95`) — validates `repo_root()` "by the presence of `AGENTS.md`" (`:102`), names the accessor `data_dir()`, and declares the module "**create-or-extend**. If Phase 5 has not landed, 11-01 creates it" (`11-CONTEXT.md:102`). Phase 11's dependency on Phase 5 is explicitly **optional** (`11-CONTEXT.md:852`), and ROADMAP lets Phase 11 start right after Phase 4 (`.planning/ROADMAP.md:66-70`), so there is no ordering edge forcing Phase 5 first. Phase 12 D-06 adopts Phase 11's relative-accepting semantics (`12-CONTEXT.md` D-06, cross-referenced at `11-CONTEXT.md:95`).

**Failure mechanism.** Whichever plan lands first defines the module's behaviour, and the other's tests contradict it: Phase 5's `test_relative_env_rejected` and Phase 11's `test_relative_env_resolves_against_repo_root` cannot both pass. Since `gpu_lock_path()` lives here (R-02/R-25), divergent resolution means two lock files and a broken GPU mutual exclusion — the single invariant protecting a 4 GB GPU from an OOM between Qwen and a CUDA job.

**Owning-phase fix.** Phase 5 05-04 owns the module and one env-value policy; Phase 11/12 settings normalize their own relative values *before* calling the shared helpers, and 11-01 declares a hard `depends_on: 05-04` (or the shared module is extracted into a prerequisite plan). Reconcile `data_root()`/`raw_data_dir()` vs `data_dir()` to one name set. Note `data_dir` is also the backend `Settings` name for the *raw slide* dir — the alias needs stating.

**Verification check.** Parity fixtures for backend `Settings`, CLI, `KnowledgeSettings` and `RetrievalSettings` with unset / absolute / relative `WSI_*` values, run from two working directories, all resolve to one `gpu.lock` and one acceptance-or-refusal outcome.

---

### XR-09 — MEDIUM — Committed benchmark artifacts must simultaneously forbid and require internal IDs
**Phases/plans:** 06-01 (owner), 07-01, 08-03.

Phase 6 owns the scanner and its policy: `INTERNAL_ID` "is checked only with `forbid_internal_ids=True`. That is the on/off switch Phases 7 and 16 asked for: **on for committed or public artifacts such as model cards, committed benchmark or pilot JSON**, PDFs and LLM prompts; off (the default) for API bodies … and for git-ignored run files" (`06-CONTEXT.md:356`), and instructs Phase 7 that "`cohort_batch.assert_public_json` wraps `privacy.scan_public_payload(…, forbid_internal_ids=True)`" (`06-CONTEXT.md:371`).

Phase 8 states the opposite for its own committed artifacts: "**Phase 8 artifacts keep `forbid_internal_ids=False`**" (`08-CONTEXT.md:59`), and its committed 40× benchmark JSON is required to carry `cv_split_sha256`, `cohort_extractions_sha256` and per-slide selection detail (`08-CONTEXT.md:354`), while 08-03's `cohort_features_v1.json` embeds slide-keyed extraction/feature IDs (`08-CONTEXT.md:311`).

**Failure mechanism.** Phase 7's committed `experiments/benchmarks/tcga_resnet_pilot.json` and Phase 8's committed `phase8_multi_encoder_tcga40x.json` are the same class of artifact under the same helper. Under Phase 6's policy Phase 8's files fail publication; under Phase 8's stance Phase 7's `assert_public_json` silently stops checking the thing R-28 added it for. Note the two phases also disagree on whether `ext_`/`feat_` IDs are sensitive at all — R-28 lists `INTERNAL_ID` as `(slide|inf|job|ext|feat)_[0-9a-f]{16}` without saying where it applies.

**Owning-phase fix.** Phase 6 D-56 states the artifact policy explicitly — recommended: committed *measurement summaries* carry no internal IDs (role labels and aggregate rows only), while per-slide registries stay git-ignored; or a narrow, named exception is written into the owner contract and both consumers cite it. Barcodes, GDC UUIDs and filenames stay forbidden either way.

**Verification check.** Run the exact Phase 7 pilot and Phase 8 benchmark payload shapes through the one shared scanner; the agreed public schema passes and every disallowed identifier class still fails.

---

### XR-10 — MEDIUM — Index verification and its exception classes are defined twice
**Phases/plans:** 11-04 (owner), 12-02, 14-02.

Phase 11 claims checks **1–3 and 5–8**: "This function already performs 12 D-20 checks 1–3 and 5–8 with 12 D-08's reason codes. Retrieval adds **only** row 4 … and the Qdrant hydration" (`11-CONTEXT.md:619`), with the full ordered list at `11-CONTEXT.md:609-620`.

Phase 12 D-20's table assigns checks **4–8 to "retrieval"** (`12-CONTEXT.md:268-273`) — check 5 alias collisions, check 6 fixture refusal, check 7 registry load, check 8 embedder digest — while its prose header concedes only checks 1–3 to Phase 11 (`12-CONTEXT.md:264`). Phase 12 D-08 additionally **defines** `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError` locally in `wsi_ai/retrieval/errors.py` (`12-CONTEXT.md:140-152`), the same names Phase 11 raises from `wsi_ai/knowledge/index_store.py` (`11-CONTEXT.md:609-620`, exported at `:59`).

**Failure mechanism.** Two implementations of the fixture and digest checks will drift (Phase 11 gates on `synthetic_corpus_allowed(environ)` at check 9, Phase 12 on `settings.allow_synthetic_corpus` at check 6). Worse, two same-named exception classes are two distinct types: Phase 14's `classify_error` relies on `error_code` as a class attribute and on catching these by identity (`14-CONTEXT.md:48`), so an error raised by the Phase 11 opener inside the Phase 12 wrapper would not be caught, surfacing as `internal_error` instead of `index_incompatible`/`llm_unavailable` — defeating SVC-03's honest-status requirement.

**Owning-phase fix.** Phase 12 D-08 **re-exports** Phase 11's exception classes rather than defining them, and D-20's table reassigns 5–8 to "P11 verifier (delegated)", leaving only check 4 and hydration to retrieval. Keep the alias-collision re-check as documented defence-in-depth but call the shared function.

**Verification check.** One corrupt/fixture/digest-mismatch matrix produces the same exception *class object* and reason through the knowledge opener, the retrieval wrapper and the assistant error mapping; `import wsi_ai.retrieval` still loads no qdrant.

---

### XR-11 — MEDIUM — Model confidence has two display formats across generation, UI and PDF
**Phases/plans:** 10-02, 13-04 (owner of the generated text), 15-03, 17-03.

Phase 13 D-43: "The confidence is formatted `f"{x:.2f}"`, with a decimal comma for `vi`" (`13-CONTEXT.md:448`) → `0.87` / `0,87`. Phase 10 D-43: `formatPercent` with `style: "percent", minimumFractionDigits: 1` and the pinned test "0.874 gives `/87\.4\s?%/` in EN and `/87,4\s?%/` in VI" (`10-CONTEXT.md:464-466`). Phase 15 D-36 requires the Python side to match Phase 10 — "`wsi_ai/reporting/formatting.py::format_percent(p, lang)` must match", with a shared case file read by both pytest and vitest (`15-CONTEXT.md:222`).

Phase 17's C5 audit assumes the conflict is already gone: "the displayed confidence equals R-30 `model_confidence`, formatted per locale by the single upstream formatter (**the 13 D-43 vs Phase 10/15 format conflict is resolved upstream before 17-03**)" (`17-CONTEXT.md:494`).

**Failure mechanism.** The same prediction renders as "0,87" inside an LLM-generated insight sentence and "87,4%" in the Screening panel and PDF, on the same page. Phase 17's web-vs-PDF parity check (C5, via `text_parity.flatten_answer_text`) then compares two representations of one number and fails, or is trivially weakened. This is also a user-facing honesty defect, not merely cosmetic: two numbers for one confidence invites the reader to treat them as different quantities.

**Owning-phase fix.** One phase owns the code-owned confidence string — Phase 10's `format.ts` + Phase 15's `formatting.py` pair with the shared `format_cases.json` is the natural home; Phase 13 D-43 consumes that contract instead of `f"{x:.2f}"`. The raw probability stays numeric in stored contracts, and calibration status keeps coming only from `model_confidence()` (R-30).

**Verification check.** Inputs 0.874, 0.0, 1.0 and a rounding boundary produce identical EN and VI strings across insight text, Screening tab and PDF; Phase 17 C5 consumes the same fixture file.

---

### XR-12 — MEDIUM — Phase 16 remaps the shared `gpu_busy` and missing-features exit codes
**Phases/plans:** 05-04, 07-02, 08-03, 09-03, 16-01.

The shared convention is one table: "5 | `gpu_busy`, in GPU-using CLIs only · 6 | missing features" (`07-CONTEXT.md:183-184`), adopted by Phase 8 (`gpu_busy` exit 5, `_crossphase_notes.md:263`) and by Phase 9's ablation exit codes.

Phase 16 D-27: "Exit codes: 0 ok · 2 config/usage · 3 sha/split/plan/… mismatch · 4 access refused · **5 missing test features** or slide-set mismatch · **75 `gpu_busy`**" (`16-CONTEXT.md:263`).

**Failure mechanism.** A wrapper or rerun script following the shared table treats Phase 16's deterministic missing-cache failure (5) as GPU contention and retries forever, and does not recognize actual contention (75) as retryable. Phase 16 is the single highest-stakes CLI in the milestone — the one that spends the one-time test unlock — so an automated retry on the wrong code is the worst place for this.

**Owning-phase fix.** Phase 16 D-27 adopts 5 = `gpu_busy`, 6 = missing/misaligned test features, updating its commands, its risk table, `test_evaluate_test.py`'s expected codes and the exit checklist together.

**Verification check.** A held lease returns exit 5; a missing test cache returns exit 6; both keep distinct machine-readable reason codes; neither silently falls back to CPU (R-26).

---

### XR-13 — MEDIUM — The clean-clone reproduction reads the superseded pin source and unresolved storage paths
**Phases/plans:** 11-02/11-04 (owner), 18-01.

Phase 18 R05: "knowledge registry, offline only: `validate`, plus a **re-hash of the pinned raw documents against `knowledge/sources.yaml`**", followed by "CLI names follow 11-SUMMARY. CORPUS §6.3 has `python -m wsi_ai.knowledge.sources`; RETRIEVAL §10.3 has `python -m wsi_ai.knowledge.cli sources verify` (**UNVERIFIED**)" (`18-CONTEXT.md:306-308`). The raw store is likewise unresolved: "the Phase 11 raw-document store under `<data-root>/knowledge/raw` (**variable name per 11-SUMMARY; UNVERIFIED**)" (`18-CONTEXT.md:291`).

Phase 11 has since settled all three: pins live in a machine-written `knowledge/sources.lock.yaml`, not in `sources.yaml` (`11-CONTEXT.md` D-11/D-19, and `_crossphase_notes.md:447`); the verification command is `sources verify` (`11-CONTEXT.md:801`); and the raw store has its own variable `WSI_KNOWLEDGE_DATA_DIR` defaulting to `<repo>/data/knowledge` with `raw/`, `staging/`, `normalized/` subdirectories (`11-CONTEXT.md:106`).

**Failure mechanism.** Re-hashing against `sources.yaml` checks a file that no longer carries hashes, so R05 either errors or passes vacuously — the reproduction claims pin integrity it never verified (DOC-01 is an R-level requirement, so this is an honesty defect, not just a broken script). Separately, if the reproduction points the whole data root at the real store to reach the raw files, Phase 11's normalizer writes into `<data-root>/knowledge/normalized/`, violating 18-CONTEXT's own promise of read-only real inputs.

**Owning-phase fix.** Phase 18 R05/R06 cites `sources validate` + `sources verify` against `sources.lock.yaml`, and pins the environment explicitly: `WSI_KNOWLEDGE_DATA_DIR` read-only for raw, a temporary directory for normalization output and the index, the clone's own reviewed `knowledge/`, and no networked `check`. Drop the three UNVERIFIED placeholders now that 11-CONTEXT exists.

**Verification check.** An offline reproduction with read-only raw inputs verifies every pin and rebuilds the expected `idx_`; all generated files and `active.json` remain under temporary paths; `git status` in the clone stays clean.

---

### XR-14 — MEDIUM — `ambiguous_ok` relaxes canonical R-31 without a recorded amendment *(locked-decision change; flagged, not resolved)*
**Phases/plans:** 11-01/11-03, 12-01.

Canonical R-31 states without exception that the Phase 11 KG compile "**fails the build** on per-language, cross-language or stripped-key alias collisions" (`.planning/research/SUMMARY.md`, R-31 row).

Both consumer contexts introduce an exception. Phase 11: "The only exception is a key listed in `ambiguous_ok` by **every** colliding node. The linker then links every candidate" (`11-CONTEXT.md:178`), with `ambiguous_ok[]` a node field (`11-CONTEXT.md:440`) and the risk table endorsing it for short VI syllables (`11-CONTEXT.md:975`). Phase 12 mirrors it: "A key shared by two nodes is allowed only when the KG marks it `ambiguous_ok`" (`12-CONTEXT.md:176`), and encodes it in check 5 (`12-CONTEXT.md:272`) and the table at `:92`.

**Why this is flagged, not resolved.** Per the stated decision precedence (SUMMARY R-01..R-40, then the owning phase's contract), R-31 wins; two consumer documents agreeing with each other does not amend it. The exception may well be correct — Vietnamese short-syllable aliases are a genuine problem — but it changes a canonical decision and therefore belongs to the user, not to a planner. Downstream, an `ambiguous_ok` key makes KG expansion fan out to every candidate node, which changes retrieval recall and therefore Phase 17's EVR-01 numbers; adopting it by default silently changes what is being measured.

**Owning-phase fix.** Either record an explicit R-31 amendment in `SUMMARY.md` (owner: the user) and keep the exception, or delete `ambiguous_ok` from Phase 11 D-30/D-32 and Phase 12 D-12/D-20 check 5. Do not let it enter implementation on the strength of repetition.

**Verification check.** Pin the chosen policy with a two-node fixture in each of the three collision categories (per-language, cross-language, stripped-key — the PD-L1/PDL1 case is already drafted at `11-CONTEXT.md:789`) and assert the same outcome at KG compile and at index open.

---

### XR-15 — MEDIUM — **(new)** A second test-unlock entry point exists in the Phase 10 attention CLI
**Phases/plans:** 10-03, 16-01/16-02.

Phase 10 D-48 gives its `experiments/attention_checks.py` a test-split path: "slides with `split == test` are refused (exit code 3) **unless `--split test --new-test-access --reason …` passes the Phase 5 test lock**. Phase 10 never runs that; **Phase 16 does**" (`10-CONTEXT.md:531`).

Phase 16 states the opposite and explains why: attention-check implementations belong to Phase 10, "Phase 16 calls that library on the test set … and **the Phase 10 CLI `experiments/attention_checks.py` is never run on the test (it would open a new access subject)**" (`16-CONTEXT.md:28`). Phase 16 imports the functions directly into `evaluate_test.py --stage attention` (`16-CONTEXT.md:221`), and requires the lock count to be unchanged after that stage (`16-CONTEXT.md:665`, `test_attention_stage_same_subject_no_new_access`).

**Failure mechanism.** The contradiction leaves a live code path that can acquire the held-out lock with a *different subject definition* than Phase 16's frozen access set (`16-CONTEXT.md:76`) — outside 16-01's preflight, leakage check, coverage check and `--confirm-unlock` gate. Combined with XR-01's namespace split, the milestone's single most important invariant ("the test is unlocked exactly once, after every variant is frozen", EVV-01 success criterion 1) is guarded by neither a unique key nor a unique entry point. It is also dead code by Phase 16's own account, and the stale "Phase 16 does" comment invites a future executor to wire it up.

**Owning-phase fix.** Phase 10 D-48 removes the `--split test --new-test-access` branch entirely and keeps the plain exit-3 refusal, with the comment corrected to "no phase runs this CLI on the test split; Phase 16 calls the library directly". This is already the intent recorded in `_crossphase_notes.md:68`; it was simply never applied to 10-CONTEXT.

**Verification check.** `grep -rn "new-test-access" experiments/attention_checks.py` returns nothing; a `--split test` invocation exits 3 unconditionally; `TestLock` is constructible from exactly one call site outside its own tests (`evaluate_test.py`).

---

### XR-16 — MEDIUM — **(new)** `wsi_ai.evidence_io` is mandated for Phases 13 and 14 but appears in neither context
**Phases/plans:** 12-02 (owner), 13-01/13-04, 14-02.

Phase 12 creates a stdlib-only shared module precisely so the generation and service layers need not import `wsi_ai.retrieval`: "A neutral, stdlib-only `wsi_ai/evidence_io.py`: canonical pack bytes and the `evidence.json` reader and writer, **which Phases 13 and 14 import** without importing `wsi_ai.retrieval` (D-34)" (`12-CONTEXT.md:26`). D-34 makes it binding: "Phases 13 and 14 **must** use these functions and write no second serialiser (D-46)" (`12-CONTEXT.md:391`), with the explicit handoffs "add `wsi_ai.evidence_io` … to the 13 D-02 allowed imports" (`12-CONTEXT.md:558`) and "write `evidence.json` only with `wsi_ai.evidence_io.write_evidence_json`" (`12-CONTEXT.md:562`).

Neither consumer records it. `grep -n evidence_io` over `13-CONTEXT.md` and `14-CONTEXT.md` returns **nothing**. Phase 13 lists `evidence.json` only as an output location (`13-CONTEXT.md:28`), and Phase 14 D-24 describes the artifact writer generically — "`<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}` … written atomically" (`14-CONTEXT.md:346`) — with no serializer named.

**Failure mechanism.** Two executors will produce two serializations of the same `EvidencePack`. Because Phase 12 derives `pack_content_sha256` from canonical bytes and R-17 folds pack identity into `ins_`/`ans_`, byte-divergent writers mean a cached answer never matches its recomputed identity (cache always misses, or worse, `identity.json` disagrees with `evidence.json`), and Phase 17's provenance audit C2/C3 — which recomputes payload hashes against the cited index snapshot (`17-CONTEXT.md:490`) — reports errors that exit 3 and block release (EVR-04: "any error blocks the release").

**Owning-phase fix.** Phase 13 D-02 adds `wsi_ai.evidence_io` (and `wsi_ai.text.normalize`, per the same handoff) to its allowed-imports list; Phase 14 D-24 names `write_evidence_json` as the only writer and `read_evidence_json` as the only reader. Neither phase defines a second canonical-JSON helper.

**Verification check.** An AST or import-graph test asserts that no module under `wsi_ai/generation/` or `wsi_ai/workers/` calls `json.dump` on a pack object; a round-trip test writes a pack through Phase 14 and reads it through Phase 12's reader with byte equality.

---

### XR-17 — MEDIUM — **(new)** ROADMAP's parallel tracks and `Depends on` lines contradict the contexts' `depends_on`
**Phases/plans:** ROADMAP (owner), 08-03, 10-01, 13-01, 14-02, 15-03, 16-01.

ROADMAP declares two independently runnable tracks — "After Phase 5, two tracks can run in parallel … **Track B — Knowledge & LLM: 11 → 12 → 13 → 14 → 15 → 17**. Phase 11 can start right after Phase 4" (`.planning/ROADMAP.md:66-73`), restated as the execution order at `:518` — and gives per-phase dependencies: Phase 8 "Phase 4, Phase 5, Phase 6" (`:230`), Phase 10 "Phase 5 …, Phase 7" (`:286`), Phase 13 "Phase 4, Phase 12" (`:370`), Phase 16 "Phase 9" (`:451`).

The contexts declare materially larger dependency sets. Phase 13: "**Depends on** … Phase 6 (`wsi_ai/privacy.py`), **Phase 7** (`inference.results.model_confidence` R-30; 07-03), **Phase 10** (10-03 safety-texts v0 keys), Phase 11 … and Phase 12" (`13-CONTEXT.md:5`). Phase 14-02 `depends_on` includes `10-01` and `10-03` and the Phase 6 privacy plan (`14-CONTEXT.md:804`). Phase 15-03 `depends_on` includes `10-01`, `10-03`, `06-01` and `07-03` (`15-CONTEXT.md:532`). Phase 8's 08-03 `depends_on` includes `07-01` for code plus runtime preconditions from 06-03 and 07-02. Phase 16's 16-01 `depends_on` spans Phases 5, 6, 7, 8, 9 and 10-03.

**Failure mechanism.** Track B is not parallel to Track A in any meaningful sense: it is blocked at Phase 13 until 06-01, 07-03 and 10-03 have landed — i.e. until most of Track A is complete. A planner or a GSD wave computation reading ROADMAP will schedule Phase 13 alongside Phase 7 and stall, and the stated motivation for the split ("The cohort download in Phase 6 takes hours, which makes it a natural time to work on Phase 11", `:73`) only ever justified Phase 11, not the whole track. ROADMAP is the artifact `AGENTS.md` names as the milestone plan, so the inaccuracy propagates to anyone onboarding.

**Owning-phase fix.** Update ROADMAP's `Depends on` lines to the union of each phase's plan-level `depends_on`, and narrow the parallel-tracks table to what is actually parallel (Phase 11, and Phase 12 modulo its Phase 7 soft dependency), with a note that Phases 13–15 rejoin Track A.

**Verification check.** For each phase N, the ROADMAP `Depends on` set ⊇ the union of the phase's plan `depends_on` phase numbers; a topological sort of the plan graph produces a schedule consistent with the stated tracks.

---

### XR-18 — LOW — **(new)** ROADMAP plan titles are stale after the Phase 10 and Phase 17 re-cuts
**Phases/plans:** ROADMAP, 10-01/10-03, 17-01/17-04.

ROADMAP lists `10-03: i18n scaffolding + safety-texts v0 endpoint + …` (`.planning/ROADMAP.md`, Phase 10 plan list) and `17-01: Retrieval evaluation harness + pooling/annotation CLI + **one-time test run**` (Phase 17 plan list). Both contexts have since moved that content and say so: Phase 10's breakdown states the safety-texts library, YAML and endpoint are in **10-01** "because the screening service and the import guard need them in the same plan", and the i18n core in 10-02 (`10-CONTEXT.md`, Plan Breakdown preamble, with "Each SUMMARY records the move"); Phase 17 states the joint freeze and **all** test campaigns run in 17-04, so 17-01's test run "is tooling only → update the ROADMAP plan descriptions" (`17-CONTEXT.md`, plan preamble; also `_crossphase_notes.md:403-405`).

**Failure mechanism.** Cosmetic today, but it is how a reviewer or executor decides which plan owns a file. Phase 10 is explicit that "10-01 is the only plan that edits `main.py`, `deps.py` and `config.py`" — a title that implies otherwise invites a same-wave file collision.

**Owning-phase fix.** Rewrite the four affected ROADMAP plan lines to match the contexts. Both moves are already documented; only the ROADMAP text lags.

**Verification check.** Each ROADMAP plan bullet names the same deliverables as the correspondingly numbered plan in its CONTEXT's Plan Breakdown.

---

### XR-19 — LOW — **(new)** `_context_status.json` reports two existing contexts as missing
**Phases/plans:** planning metadata.

`.planning/phases/_context_status.json:3` records `"5": "missing"` and `:9` records `"11": "missing"`, while `05-CONTEXT.md` (1,548 lines) and `11-CONTEXT.md` (1,079 lines) both exist and are the *owner* contracts for the paths module, the CV splitter, the test lock, the statistics library and the whole knowledge layer. Every other phase is marked `draft` or `draft+review-pending-fix`.

**Failure mechanism.** Phases 6, 7, 8, 12, 13, 14 and 18 repeatedly hedge their Phase 5 and Phase 11 references as "expected 05-04, confirm against 05-PLAN" and "UNVERIFIED, because 11-CONTEXT did not exist yet" (e.g. `18-CONTEXT.md:291`, `13-CONTEXT.md:5`, `_crossphase_notes.md:379`). Those hedges are now resolvable, but tooling or an agent trusting the status file will keep treating both as absent and will not do the reconciliation pass — which is exactly how XR-08 and XR-13 survive.

**Owning-phase fix.** Update the status file to the real state, then sweep the "expected / UNVERIFIED" Phase 5 and Phase 11 references in Phases 6, 7, 8, 12, 13, 14 and 18 and bind them to the now-named plans.

**Verification check.** For every phase key in `_context_status.json`, the recorded state matches the presence of `<NN>-CONTEXT.md`; no remaining context says a Phase 5 or Phase 11 plan number is UNVERIFIED.

---

## 4. Strengths (with evidence)

- **Identity preservation is treated as a first-class invariant.** Phase 4 pins the existing extraction ID and manifest fingerprint with golden tests that must pass on *unchanged* code before the tolerance change (`04-CONTEXT.md` 04-02 tasks 1 and 3, "They must pass on the **unchanged** code"), and takes a filesystem safety copy first because an existing test republishes into the real `data/processed`. Phase 5 and Phase 8 carry the same pins forward (`527fffca099d25b1`, `feat_4f087f39734f8c14`, `ext_8517d0cebf0b6e74`). This is the single most fragile thing in the codebase per SUMMARY pitfall 1, and it is handled better than most production repos handle it.
- **Honesty levels are enforced structurally, not by convention.** Every requirement carries a target level; Phase 17 D-03 makes each metric a `MetricRecord` with `honesty_level` and `metric_family` (`17-CONTEXT.md:62`), D-50 refuses publication per family rather than globally (`17-CONTEXT.md:590-595`), and the gold-set caption is read from the manifest's `authorship_label` "**never hard-coded**" (`17-CONTEXT.md:62`) — which resolves the lead recorded at `_crossphase_notes.md:106-107`.
- **The model-card version chain is a clean extension, not a schema break.** 1.0 (Phase 7) → 1.1 (Phase 9 D-37, adds encoders and calibration) → 1.2 (Phase 16, adds the evaluated held-out block, `16-CONTEXT.md:322`), with Phase 16 updating a card only when `weights_sha256` matches exactly.
- **The deployed-model identifier is consistent.** `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` matches across Phases 9 (`09-CONTEXT.md:310`), 16 (`:120`), 17 (`:128`) and 18 (`:84`), and 18 explicitly forbids the old spelling (`18-CONTEXT.md:64`) — the drift flagged at `_crossphase_notes.md:48` is **resolved**; a bare grep hit is not a defect.
- **ADR numbering is deconflicted across fifteen phases.** `docs/DECISIONS.md` currently ends at ADR-24; Phase 4 claims 26–31 (`04-CONTEXT.md:23`), Phase 14 reserves 25 (`14-CONTEXT.md:592`, with a documented fallback if taken), and Phases 5–13 all say "next free number, never ADR-25" (`05:915`, `06:679`, `07:623`, `08:409`, `09:513`, `10:633`, `11:670`, `13:1206`). Coordinating an append-only file across a milestone this size usually fails; here it did not.
- **The assistant store migration hand-off is precise.** Phase 14 ships `MIGRATIONS = [(1, SCHEMA_V1)]` and creates no `reports` table (`14-CONTEXT.md:305`); Phase 15 appends `(2, SCHEMA_V2_REPORTS)` under `PRAGMA user_version` inside `BEGIN IMMEDIATE`, idempotently, with v1 rows preserved and a test for it (`15-CONTEXT.md:278`, `:80`).
- **Test isolation is designed before it is needed.** R-40 is implemented as an autouse fixture setting every data directory to tmp plus a session guard that fails if real `data/assistant/*` or `data/jobs/*` change (`05-CONTEXT.md:104-110`), including a dead-port `WSI_OLLAMA_HOST` so no test can reach a live Ollama, and it is propagated into the Playwright backend environment.
- **Leakage defence is layered rather than nominal.** Phase 7 D-03(e) scans the *entire run directory* for test slide IDs, test patient keys, TCGA barcodes and GDC UUIDs at the end of every training run and writes `test_ids_absent: true` (`07-CONTEXT.md:141-146`), with documented, narrow exemptions for label-free prepare and freeze dirs.

## 5. Open user decisions

Only one item genuinely requires the user, and it is **not** a re-request of an existing approval (Q-A..Q-J defaults stand untouched):

- **U-new-1 — Amend or drop `ambiguous_ok` (XR-14).** Canonical R-31 forbids alias collisions unconditionally; Phases 11 and 12 have both designed around an `ambiguous_ok` exception. This changes a locked canonical decision and shifts retrieval recall, which is what Phase 17 EVR-01 measures. Please either record an R-31 amendment in `SUMMARY.md` or instruct that the exception be removed. **Default if you do not respond: R-31 as written wins and the exception is removed**, since consumer documents cannot amend the decision register.

One prior trade-off is noted but deliberately **not** reopened: Phase 15 keeps "Ask" disabled while the LLM is down (`15-CONTEXT.md:194`) even though Phase 14 can serve router-terminal crisis answers offline (`14-CONTEXT.md:397`). Both contexts record this as a deliberate UX choice, and `_crossphase_notes.md:357-359` already flags it for revisit. It is a recorded trade-off, not an accidental contradiction, so it is not counted as a finding.

## 6. Suggested next planning actions

The contexts and plan breakdowns have **not** been fixed by this review — nothing was edited, and no executable plan exists or is approved.

1. **Close the four HIGH seams first**, in this order, since each is a single owner-contract edit that several consumers then follow:
   - Phase 5 seam — XR-01, XR-02, XR-03 (one reconciliation pass over `05-CONTEXT.md` D-10..D-16 and D-39, then propagate to 07 D-03/D-13/D-15/D-16 and 09 D-25/D-39). This is the largest single unblocking action: it clears three HIGHs and touches four phases.
   - Index seam — XR-06 (Phase 11 staged validator), then XR-04 and XR-10 (Phase 12 delegates and re-exports; Phase 14 adopts the `settings`-based call).
   - Gate seam — XR-05 (split fixture-evidence permission from FakeProvider permission in Phase 13 D-08; Phase 17 D-35 follows).
   - Ordering seam — XR-07 (Phase 14 pipeline-version precondition; ROADMAP edge from Phase 9).
2. **Resolve the MEDIUMs by owning phase** in one pass each: Phase 6 (XR-09 artifact policy), Phase 5/11 (XR-08 paths ownership and one env policy), Phase 10/13/15 (XR-11 one confidence formatter + shared fixture), Phase 16 (XR-12 exit codes), Phase 18 (XR-13 lock-file pins and read-only raw environment), Phase 10 (XR-15 delete the second unlock path), Phase 13/14 (XR-16 adopt `evidence_io`).
3. **Put U-new-1 (XR-14) to the user** before any Phase 11/12 planning, since it changes what Phase 17 measures.
4. **Refresh the planning metadata** (XR-19), then sweep the now-resolvable "expected / UNVERIFIED" Phase 5 and Phase 11 references in Phases 6, 7, 8, 12, 13, 14 and 18.
5. **Update ROADMAP** for XR-17 (dependency sets, narrowed parallel tracks) and XR-18 (four stale plan titles), plus the two already-agreed edits that never landed: Phase 8 `Depends on` gains Phase 7, and ENC-05 wording becomes "empty at close; run-time failures explained" (`_crossphase_notes.md:275-277`).
6. **Only then** generate `*-PLAN.md` artifacts, starting with Phase 4 (which is clean and has no inbound conflicts) and Phase 5 (once its seam is reconciled). A follow-up review round should re-check XR-01..XR-07 specifically, since every one of them is a contract that a plan will encode as literal call signatures and file paths.
7. **Consider adding a mechanical consistency gate** to the planning workflow: the four defect classes found here — a call site whose keyword arguments are not fields of the owner's dataclass, a path template that differs between owner and consumer, an exit-code table that disagrees, and a shared module named by one phase and absent from its mandated consumers — are all greppable, and three of the five new findings were found that way.
