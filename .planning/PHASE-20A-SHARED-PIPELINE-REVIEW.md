# Phase 20A shared pipeline review — TV3 handoff

**Status:** technical review prepared; Hung's review and integration decision are pending.
**Compared:** `phase19-shared` `90a24c26` with `origin/phase20b-mamba` `9f7a2ffc` (fetched 2026-11-20).
This records code findings, not approval of M1 performance or of the unsigned 19-S3 protocol.

## Shared path to reuse for T1

1. Keep the single `context_mil` architecture, its projection, class-specific head, mixer registry, checkpoint 1.2 and existing inference coordinate path. T1 supplies a `transmil` mixer through the registry. It needs no new architecture in `factory.py`.
2. Review and promote the `training/runner.py` changes from 20B through a shared-file PR: `architecture_requires_coords` enables `FeatureBagDataset(with_coords=True)` for a coordinate-requiring mixer in training, validation and evaluation; `_context_contract_flags` saves the trained model's 1.2 flags. The trainer already passes dataset coordinates to `model`, and the inference paths already consult `model.requires_coords`.
3. Use the same `run_training`/`run_cv_unit` seam, frozen fold membership, feature-cache version and sampling policy for T1 and M1. `experiments/run_context_cv.py` on 20B currently hardcodes Mamba variants, `mixer="mamba"`, `scan_backend` and Mamba labels. Parameterize or extract its common CV mechanics with Hung's review before T1 runs; do not copy the full runner into a second divergent pipeline.

## Changes to keep on 20B until reviewed separately

- `models/hilbert.py` and `models/mixers/mamba.py` are Mamba-owned implementations; TransMIL does not copy their sequence ordering or scan code.
- The 20B edits to `models/factory.py` and `models/checkpoint.py` only register/validate `context_mil_stub`. The current M1 CV runner uses `context_mil` and its 1.2 checkpoint. Do not bring the stub architecture or `context_mil_stub.py` into the shared base for T1. Hung's run record says the stub may be removed after TV3 review; check whether any historical stub checkpoints still need loading before deleting it on 20B.
- The 20B copy of `.planning/PHASE-19-S3-PRE-REG.draft.md` has an empty revised Hung signature row, while the newer `phase19-shared` version records his 2026-11-20 signature. Preserve the newer row during integration; TV3's row remains empty until TV3 signs.

## Review items before shared PR approval

- `runner._evaluate_bags` decides `with_coords` from `ctx.model_overrides`, while `evaluate_ids` also accepts an independently supplied model. Confirm that every caller keeps the context and model aligned, or derive the requirement from `model.requires_coords` and test the mismatch case. T1 needs a synthetic train/validation/full-bag evaluation regression using real-grid coordinates.
- Add a TransMIL case to the runner's coordinate and checkpoint tests once its mixer exists. Keep the ABMIL/V4 coordinate-free regression.
- The 20B CV record itself labels M1's completed labelled CV as a protocol deviation because 19-S3 had not been signed by both people. Do not treat that CV as confirmatory evidence when agreeing the shared pipeline.

## Checks performed for this review

- `git diff --check phase19-shared..origin/phase20b-mamba`: clean.
- Python syntax compilation of the 20B `runner.py`, `checkpoint.py`, `factory.py`, `mixers/mamba.py` and `experiments/run_context_cv.py`: passed.
- Runtime tests were not run locally: this Windows Python 3.14 environment has neither PyTorch nor pytest. The 20B run record reports its Kaggle synthetic contract and kernel parity checks; this review has not independently repeated them.
