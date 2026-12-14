# 20C — joint comparison: run record (HungPham-VNU, AI-assisted)

Branch `phase20c-compare` (from `phase20b-mamba` @ `be17b30`). Started 2026-11-26 on the user's instruction "Go ahead with my
approval, do it for me task by task". 20C-01 is assigned to TV3 in `.planning/PHASES-19-20-PLAN.vi.md`; Hung built it so the
comparison can run as soon as the inputs arrive. TV3 should review it before its numbers are quoted.

## Done

| Step | Result |
|---|---|
| Merge `origin/phase20a-transmil` @ `dd5b413` | `e0f3e95`. Conflicts: `run_context_cv.py` keeps T1-orig and M1/M1-uni/M1-pe; `runner.py` keeps `architecture_requires_coords` plus 20A's `ContextMILConfig` normalisation (the contract records defaults such as `max_full_bag`). |
| Tests after merge | runner/contract/TransMIL/T1-orig/Mamba/Hilbert suites pass (1 skip: no `mamba_ssm` on this host); `experiments/tests/test_run_context_cv.py` 28 passed. Full `src/ai`: 2 failures, both host environment: `timm` not installed, and the editable `wsi-ai` metadata reads 0.2.0 instead of 1.0.0. Neither is related to the merge. |
| M1 output downloaded | `honolulu0630/wsi-k20b-mamba-cv` v2 → git-ignored `data/kaggle-output-phase20b-m1-cv-v2/`. `summary.json`, `run_config.json` and `run_manifest.json` SHA-256 equal the values in `20B-MAMBA-RUN.md`. |
| 20C-01 CLI | `experiments/compare_context_mil.py` (`736aee1`), tests `experiments/tests/test_compare_context_mil.py` (`3fac565`, 15 passed), prototype `experiments/notebooks/phase20/20C-01_compare_context_mil.ipynb`. Integrity gate (signed, no deviations, equal protocol/binding/split/cache/lr/image pins, 15/15 units, `test_access_count` 0) before any statistic; four ADR-75 comparisons with Holm; the selection rule; supplementary rows outside Holm. |
| M1-only smoke (`--allow-partial`) | M1 ROC-AUC 0.8417 ± 0.0623, corrected 95% CI [0.7664, 0.9169], equal to `summary.json`; params 1,204,996; no identifiers in the outputs; selection `undetermined` (partial). |
| T1-orig output downloaded (2026-12-02) | `dinhtri950/wsi-phase20a-t1-orig-cv` v1 is now readable from this host → git-ignored `data/kaggle-output-phase20a-t1-orig-cv-v1/`. `summary.json` `e903f891…`, `run_config.json` `64fdf131…`, `run_manifest.json` `894318fe…` equal `20A-HANDOFF.md`. |
| Partial run M1 + supplementary T1-orig (`--allow-partial`) | Exit 0; T1-orig passes the integrity gate with M1 (same protocol `7f6d4242…`, binding `373ccf14…`, split `1809edae…`, cache `0e1c4fe1…`, lr 1e-4, image digest; 15/15 units; test access 0). T1-orig ROC-AUC 0.821 ± 0.065, corrected 95% CI [0.742, 0.899] (supplementary, descriptive, outside Holm). No primary comparison computed; selection `undetermined`. Outputs in git-ignored `data/compare-20c-partial-m1-t1orig/`: `comparisons.json` `e3880bce…`, `models.json` `782595c4…`, `selection.json` `fbc8ca52…`. |

## Blocked: inputs not on this host

| Input | Owner | Where it is | Needed for |
|---|---|---|---|
| P1 and P1-cls CV outputs | TV3 | private Kaggle `dinhtri950/wsi-phase19-baselines-cv` v1 (manifest `240b4356…`) | all four comparisons |
| T1 signed CV output | TV3 | private Kaggle `dinhtri950/wsi-phase20a-signed-t1-cv` v3, local `data/kaggle-output-phase20a-signed-t1-cv-v3/` | T1 vs P1-cls, T1 vs M1 |
| V4 Phase 9 per-unit CV (`variants/V4/cv/`) | TV2 | TV2's host, ablation run `20261018-1435_ablation_6369376e` | P1 vs V4 |
| Inference s/slide for each model (optional) | both | not yet measured with one method | only for the both-win tie-break |

The Kaggle API on this host gets `kernels.get` denied for TV3's private notebooks. Two ways to share them: TV3 adds
`honolulu0630` as a collaborator on each notebook, or TV3 passes the `runs/<variant>/lr1e-4/` folders privately (not through a
public channel). The per-unit OOF files hold patient-level rows: they stay under git-ignored `data/` and are never committed.

## Next

1. Receive the inputs above, check their hashes against `20A-HANDOFF.md` and `experiments/kaggle/phase19_baseline_refit/RESULTS.md`.
2. Run `experiments/compare_context_mil.py` with all four primaries and V4; record `comparisons.json` / `selection.json` hashes here.
3. 20C-02 (refit + calibration) only if the rule selects a candidate other than V4. 20C-04 report and ADR-76/77/78 after that.
