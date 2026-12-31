# 19-PATTERNS — analog files and copy-targets for Phase 19 executors (Hung's track)

Short index. Read the analog before writing the new code.

| New / edited file | Copy from | What to reuse |
|---|---|---|
| `models/coords.py` | `imaging/coordinate_transform.py` (pure transforms, error style), `features/feature_store.py::load_patch_table` (read-only) | numpy-only module shape; `ValueError` subclasses; patch-table keys |
| `tests/test_grid_coords.py` | `tests/test_multipart_bags.py:373` (synthetic feature-manifest shape) | manifest fixture shape for `coords_for_cache` |
| ABMIL `coords` kwarg | `models/abmil.py::forward` + contract Q1 | keyword-only after `instance_chunk_size`; ignore incl. chunked path |
| 4-tuple consumers | `training/trainer.py:235,334`; `tests/test_runner_dual_path.py:193-199` (monkeypatch — must re-return 4-tuple); `tests/test_dual_path.py:298-314` (FakeDataset protocol) | unpack sites; fakes to extend |
| `inference` coords | `inference/predictor.py:106-125` (flags pattern), `batch_predict.py::_load_bag:166-178`, `pipeline.py::_write_result:319-361` | flags dict; part-0 loader; writer schema block |
| results.py 1.2 | `inference/results.py:33-43` (constants), `:221` (schema gate), `verify_inference_artifacts` | allowlist `{"1.1","1.2"}`; shape checks for `class_attention [N,C]` |
| D10 freeze | `wsi_ai.release freeze/check` + `experiments/configs/release_v1.yaml` history | `--reason`, check JSON, approval line `HungPham-VNU (auto-approved 2026-10-22 standing instruction)` |
| `phikon_v2` spec | `features/encoder_specs.py` dual-path entries (full-sha `weights_sha256_prefix` convention, `DUAL_PATH_PREPROCESSING` reuse) + `tests/test_encoder_specs_dual.py` (pin/licence/fingerprint patterns) | spec fields; omitted-when-empty fingerprint rule |
| `hf_dinov2.py` | `features/timm_backbones.py` (offline env + lazy import) + `~/.cache/wsi-gen/make_k02a.py:60-71` (AutoModel sdpa + CLS `last_hidden_state[:, 0]`, fp16 autocast) | offline build; CLS pooling; preprocessing already matches |
| weights aux file | `features/weights.py::cmd_download/cmd_accept` (licence gate before network) | same gate for `config.json`; record bound to digests |
| dev-pins config | `experiments/configs/ablation_table5.yaml` (config idiom); do NOT touch frozen `tcga_nsctc_luad_lusc.yaml` | new `phase19_dev_pins.yaml` (matches no frozen pattern) |
| K-04 notebook | `~/.cache/wsi-gen/make_k02a.py` (generator idiom) + `k02a_phikon.ipynb`/`kernel-metadata.json` + `k01_env.ipynb` (bundle clone, WSI_* layout, `tests`-shadow workaround, handoff shas) | cells, metadata, scans; never add `src/ai/tests/__init__.py` |
| D10(a) notebook | `~/.cache/wsi-gen/make_k03a.py` + `experiments/verify_inference.py` + `inference/attention_probes.py::attention_for_bag` | measurement idiom; 1e-6 tolerances; two-sha evidence JSON |
| ADR-76 draft | `docs/DECISIONS.md` ADR-41/42 (style) + plan §4.1 G0-06 (exact licence/sha block) | header + promotion rule; exact pins, never retyped |
| 19-S3 draft | plan §5 (rules) + §8 (held-out) + `docs/DECISIONS.md` ADR-74 (accepted ADR format/signature pattern) | rules verbatim in intent; 19-S3 signature remains pending |

## Frozen-file map (verify with `DEFAULT_FROZEN_PATTERNS` before editing)

- FROZEN (D10 a/b/c each): `inference/results.py` (19-03), `features/encoder_specs.py` (19-04).
- NOT frozen (edit freely, record the grep): `models/*`, `training/*`, `inference/{predictor,batch_predict,pipeline}.py`, `features/{encoder,weights,hf_dinov2,extractor}.py`, new configs/notebooks/plans.
- NEVER: `features/feature_store.py` (read-only), `tcga_nsctc_luad_lusc.yaml`, `docs/DECISIONS.md` (until 74/75 land), `.env*`, `pkill -f`/`pgrep -f`.

## Coverage note (Hung's track only)

Hung's plans cover CTX-02 (19-01/02/03/06), PFM-01 (19-04), PFM-02 notebook+run (19-05),
PFM-03 ADR-76 draft + PRE-01 pre-reg draft (19-07). Explicitly NOT planned here (TV3's
track): 19-S1 signing/merging (CTX-01), 19-S2b ContextMIL + checkpoint 1.2 + contract
suite (CTX-03), 19-05 P1/P1-cls baselines + K-03b + K-05 (CTX-04), phase19 report (TV3's
19-06 share), TV3 review of shared files.
