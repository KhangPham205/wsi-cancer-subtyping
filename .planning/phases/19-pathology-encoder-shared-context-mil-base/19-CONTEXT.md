# Phase 19: Pathology encoder & shared context-MIL base - Context

**Gathered:** 2026-11-12 (from the working plan, the signed-by-Hung 19-S1 draft and the K-01/K-02a/K-03a results; no separate discuss session — the working plan was written as the discuss input)
**Status:** Ready for planning (HungPham-VNU's track); thành viên 3's track (19-S2b, 19-05, K-03b, K-05) is planned by TV3
**Milestone:** v1.1 Pathology encoder & context MIL · **Requirements:** PFM-01, PFM-02, PFM-03, CTX-01, CTX-02, CTX-03, CTX-04, PRE-01 · **Honesty target:** I,S for code; R for the Kaggle extraction (PFM-02) and the baselines (CTX-04)
**Branch:** `phase19-shared` (merges into `dev`; `main` only by PR from `dev`)

**Canonical inputs (read these, they win over this summary on detail):**
- `.planning/PHASES-19-20-PLAN.vi.md` — the working plan (§0 decisions, §3 pipeline, §4.3 task table, §5 fairness rules, §6 Kaggle operations, §9 git/ownership). It wins over `PHASES-19-20.vi.md` and `PHASES-19-20-SPLIT.vi.md`.
- `.planning/PHASE-19-S1-CONTRACT.draft.md` — ADR-74 draft, decisions D1–D12, Q1–Q7. Signed by HungPham-VNU 2026-11-12; awaiting thành viên 3.
- `docs/DECISIONS.md` ADR-40, ADR-41, ADR-57, ADR-72 (release freeze D-03/D-04); the 74–78 reservation note.
- `experiments/kaggle/README.md` and the three notebooks K-01, K-02a, K-03a (and their generators in `~/.cache/wsi-gen/make_*.py`).

<domain>
## Phase Boundary

**Delivers.** The shared base for Phase 20's TransMIL-vs-MambaMIL comparison:
1. A pathology foundation-model encoder spec `phikon_v2` (19-03) and its features for the 120 development slides, extracted on Kaggle into the private dataset `wsi-feat-phikon2-dev` (19-04 / K-04).
2. The shared `context_mil` contract (19-S1, ADR-74), coordinate plumbing through training and inference (19-S2a, Hung), `ContextMIL` + the shared contract suite (19-S2b, TV3).
3. Baselines P1 / P1-cls (19-05, TV3), the pre-registration (19-S3, ADR-75 rules, both sign), and ADR-76 + `docs/phase19-report.md` (19-06).

**Not in this phase:** the TransMIL and Mamba mixers, Hilbert ordering (Phase 20); any held-out/test access; any change to the released v1 behaviour; UNI unless access is granted.
</domain>

<user_decisions_2026_11_12>
## Decisions (verbatim user input where quoted)

- "i agree, and dont wait for them to response, just process" (2026-11-12) — HungPham-VNU signs the 19-S1 draft with the defaults for Q1–Q7 and proceeds with his own track without waiting for thành viên 3's signature or thành viên 2's reply. **Consequence:** Hung's 19-S2a and 19-03 code are built against the draft D1–D12; if TV3's review changes a decision, the affected plan is revised. ADR-74 is **not** moved into `docs/DECISIONS.md` and nothing is merged into `dev` until TV3 signs. TV3's signature is never filled in by an agent.
- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — sign-offs and installs auto-approved as HungPham-VNU; never facts, live results, clinician or Vietnamese medical review.
- GSD mode: plan → execute only (no plan-checker, no verifier), executors run sequentially on the main tree, all tests in the foreground.
- Q1–Q7 of the contract: defaults (keyword-only `coords`; checkpoint **1.2** — the plan's "1.3" is wrong, the code is at 1.1; `attention [N]` = predicted-class map; T1-orig exempt from permutation/exactness tests; `max_full_bag` 32 768; `attention.h5` 1.2 with `class_attention`, no `INFERENCE_PIPELINE_VERSION` bump; D10(a) equivalence evidence base-vs-PR on the same feature caches of 3 dev slides on Kaggle).
- Phikon-v2 licence (Owkin, non-commercial) accepted by HungPham-VNU 2026-11-10 ("Yes, I accept"); proposed `license_id` `owkin-phikon-v2-nc`; revision `2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd`; weights sha256 `261ae680…8569` (full value in plan §4.1 G0-06 / K-02a).
- K-03a: MambaMIL uses the `mamba_ssm` CUDA kernel built for sm_75 on Kaggle; `mambapy` is the fallback and the local reference.
- Dev-only sha256 pins go in a **new** Phase 19 config; `experiments/configs/tcga_nsclc_luad_lusc.yaml` is release-frozen.
- "Before you implement something, I would like to use Jupyter Notebook to do the work" (2026-11-13), answered "Notebook first, then code" and "Local Jupyter": for every remaining plan, first build and demonstrate the logic in a local notebook under `experiments/notebooks/phase19/` (kernel "WSI repo (src/backend/.venv)", JupyterLab as a uv tool, `ipykernel` in the venv); only then port it into `src/ai` with tests. Notebooks use synthetic data or dev-only data, never print GDC ids/barcodes, and are generated from `~/.cache/wsi-gen/make_nb19_*.py`. 19-01/19-02 were already coded; `19-01_02_grid_coords_walkthrough.ipynb` documents them after the fact.
- "Agree for me to create the file" (2026-11-13): instead of waiting for TV2, HungPham-VNU approved a minimal dev-only `data/raw/tcga_nsclc/manifest/summary_v1.json` stub (`{"synthetic": false, "stub": true, ...}`, no counts/institutions/test information; `download.py` reads only `synthetic`). Added inside `cohort-meta.tar` of the private Kaggle dataset `honolulu0630/wsi-cohort-meta` (new version 2026-11-13, still private, TV3 reader kept). Local dry run: `download.py fetch --dry-run` → selected 120, synthetic false. Not valid for `build_selection.py verify` / `qc_slides.py`; the stub does not match the `SHA256SUMS.v1` entry (only `verify` checks it). TV2 owns the real record and may replace it. Unblocks K-02b/K-04 (19-05) and 19-06. Dev slides: 120 (96 train / 24 val, 60 LUAD / 60 LUSC), 100.1 GB, largest 2.57 GB.
</user_decisions_2026_11_12>

<decisions>
## Implementation decisions (from the contract draft, D1–D12)

- **D1** one architecture `context_mil` + mixer registry (TV3, 19-S2b). **D2** `forward(bag, instance_chunk_size=None, *, coords=None, …)` everywhere; ABMIL and `dual_path_abmil` ignore `coords`, outputs byte-identical. **D3** class attributes `requires_coords`, `supports_exact_contribution`, `permutation_invariant`, mirrored torch-free in `checkpoint.py`; missing coords on a `requires_coords` model → `MissingCoordinatesError`.
- **D4** (Hung, 19-S2a) torch-free `models/coords.py::grid_coords(x_level0, y_level0, stride_x, stride_y) -> int64 [N,2]` (row, col) relative to the bag's min; non-integer cell or duplicate cell → `CoordinateGridError`. Read from the feature-cache patch table + manifest stride, **no edit to frozen `features/feature_store.py`**. `FeatureBagDataset.__getitem__` returns `(embeddings, coords, label, slide_id)`; the `max_instances` subsample uses the same indices. Every consumer of the dataset tuple (trainer, CV/refit runners, tests) is updated.
- **D5/D6** shared class-specific gated attention head; `attention [N]` = predicted class, optional `class_attention [N,C]`.
- **D7** context mixers full-bag; `BagTooLargeError` above `max_full_bag`.
- **D8** checkpoint format 1.2 (TV3, 19-S2b). V0–V5 stay 1.1, byte-identical.
- **D9** (Hung, 19-S2a) `attention.h5` schema 1.2 = 1.1 + `class_attention [N,C]` + attrs; validator in frozen `inference/results.py` accepts 1.1 and 1.2; `INFERENCE_PIPELINE_VERSION` stays `1.1.0`.
- **D10** frozen-file edits (`inference/results.py`, `features/encoder_specs.py`): additive, non-semantic; each PR carries (a) equivalence evidence, (b) `python -m wsi_ai.release freeze --reason "…"` + green `release check` (check 2 needs a reachable Ollama → Hung's machine; if unreachable, record it as deferred, never claim green), (c) a recorded user approval line.
- **D11** API process stays torch-free and free of mixer deps; extend `src/backend/tests/test_import_guard.py`.
- **D12** shared contract suite (TV3) + V0/V4 `coords=None` identity + `grid_coords` tests (Hung).
</decisions>

<ownership>
## Who does what (plan §2, §4.3, §9)

| Task | Owner | State 2026-11-12 |
|---|---|---|
| 19-S1 contract | both sign | Hung signed; awaiting TV3 |
| 19-03 `phikon_v2` encoder spec | Hung | to plan |
| 19-04 / K-04 Kaggle extraction notebook + real run | Hung | notebook to plan; **real run blocked** on TV2's dev-only `summary_v1.json` (K-02b) |
| 19-S2a coordinate plumbing + D9 + D10 evidence | Hung (PR; TV3 review, TV2 reviews trainer/predictor) | to plan; Kaggle equivalence run blocked on slides (same blocker) |
| 19-S2b `ContextMIL`, head, registry, checkpoint 1.2, contract suite | TV3 | TV3 |
| 19-05 P1 / P1-cls baselines | TV3 | after 19-04, 19-S2b, 19-S3 |
| 19-S3 pre-registration (ADR-75) | both sign | Hung may draft |
| 19-06 ADR-76 (Hung) + phase19 report (TV3) | split | ADR-76 drafted by Hung |

Shared files (`context_mil.py`, `factory.py`, `checkpoint.py`, `trainer.py`, `bag_dataset.py`, `predictor.py`, `batch_predict.py`) change only through PRs the other person reviews.
</ownership>

<constraints>
## Hard constraints

- Release freeze ADR-72: frozen files listed by `wsi_ai.release.DEFAULT_FROZEN_PATTERNS`; any byte edit needs `freeze --reason`. No change to v1 identities (`model_id`, `weights_sha256`, `feature_id`, `inference_id`).
- Privacy: never print GDC file ids or TCGA barcodes (notebook logs, commits, docs); the TV2 handoff (`~/Documents/SE374/data-wsi/handoff_tv2_dev_only_20261104/`) stays outside the repo; no test-split data on Kaggle; Phikon-v2/UNI weights never in a dataset or `/kaggle/working`.
- Do not add `src/ai/tests/__init__.py`. Never use `pkill -f`/`pgrep -f`. Agents never edit `.env.example`. Never commit `rag-data.tgz`.
- Full `src/ai` suite ≈ 6 min; run in the foreground (timeout ≥ 1 500 000 ms). Python: `src/backend/.venv/bin/python`.
- Kaggle: 2 concurrent GPU sessions max; ~30 GPU-h/week (≈2 h used); poll ≤ 10 min per call; download outputs with `--file-pattern`.
</constraints>

<canonical_refs>
- Model/training: `src/ai/wsi_ai/models/{abmil,dual_path,checkpoint,factory}.py`, `training/{bag_dataset,trainer,runner}.py`
- Inference: `src/ai/wsi_ai/inference/{predictor,batch_predict,pipeline,results}.py`
- Features: `src/ai/wsi_ai/features/{encoder_specs,encoder,weights,extractor,feature_store}.py`
- Release: `src/ai/wsi_ai/release.py`, `experiments/configs/release_v1.yaml`
- Kaggle: `experiments/kaggle/`, generators `~/.cache/wsi-gen/`
</canonical_refs>
