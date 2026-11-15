# 19-S1 — Bản nháp contract chung `context_mil` (ADR-74)

> **Trạng thái:** Hung đã ký 2026-11-12; TV3 đã ký 2026-11-15. Hai người đồng ý D1–D12 và Q1–Q7 theo các mặc định trong bản nháp. ADR-74 vẫn *Proposed* trong bản nháp này cho tới khi được chuyển vào `docs/DECISIONS.md`.
> **Bước tiếp theo sau khi ký:** chép nguyên văn phần "ADR-74" vào `docs/DECISIONS.md` với trạng thái *Accepted*, bỏ số 74 khỏi `ADR_OWNERS` trong `src/backend/tests/test_docs_consistency.py`, rồi xoá bản nháp này.
> **Soạn:** Hung (AI-assisted), 2026-11-10, từ code tại `phase19-shared` @ `4d2e50f` và kết quả K-01, K-02a, K-03a.
>
> **Cách ký:** mỗi người đọc các quyết định D1–D12, trả lời 7 câu hỏi mở ở cuối (đồng ý mặc định hoặc ghi ý khác), rồi điền tên và
> ngày vào bảng ký. Sửa trực tiếp file này qua PR vào `phase19-shared`.
>
> **Hai điểm khác plan:** (1) checkpoint mới là **1.2**, không phải 1.3: code hiện ở format 1.1 (`CHECKPOINT_FORMAT_VERSION = "1.1"`,
> hỗ trợ 1.0/1.1). (2) `coords` là tham số **keyword-only** để không phá các lời gọi `model(bag, instance_chunk_size)` theo vị trí.

---

## ADR-74: Shared `context_mil` contract — coordinates, class-specific attention head, checkpoint 1.2, attention.h5 1.2 (Phase 19, 19-S1)

**Status:** Proposed (Phase 19, 19-S1; to be signed by HungPham-VNU and thành viên 3 before 19-S2a/19-S2b start). Implements the
shared base of Phases 19–20 (plan `.planning/PHASES-19-20-PLAN.vi.md`); TransMIL (ADR-77) and MambaMIL (ADR-78) build on it.

**Context:** Phase 20 compares two context mixers, TransMIL (TV3) and MambaMIL (Hung), against ABMIL on pathology-foundation-model
features (ADR-76). For the comparison to be fair the two models must differ only in the mixer (plan Q2): the projection, the
class-specific attention head, the loss and the training loop are shared. Both mixers need the spatial position of each patch, which
the current models never receive: `ABMIL.forward(bag, instance_chunk_size=None, *, return_contributions, return_instance_stats)`
takes features only, the trainer calls `model(bag)` (`training/trainer.py`), the predictor calls
`model(x, instance_chunk_size=...)`, and `FeatureBagDataset.__getitem__` returns `(embeddings, label, slide_id)`, subsampling rows
to `max_instances` when training. The positions already exist: every feature cache stores the per-row patch table (`x_level0`,
`y_level0`, `width_level0`, `height_level0`) in the same row order as the manifest, and Phase 7 grids are regular (for example
stride 507 level-0 px = footprint, slide ≈ 0.25 µm/px sampled to 0.5 µm/px). The released v1 system is frozen (ADR-72):
`inference/results.py`, `features/encoder_specs.py` and `features/feature_store.py` are frozen files, and `inference_id` hashes
`INFERENCE_PIPELINE_VERSION` (`1.1.0`, ADR-40), so bumping it would make every existing V0–V5 inference stale. K-03a measured the
Mamba mixer full-bag on the largest dev bag (28 345 patches): 531 MiB fp16 for forward and backward on one T4.

**Decision:**

- **D1 One architecture, a mixer registry.** `checkpoint.SUPPORTED_ARCHITECTURES` gains exactly one name, `context_mil`
  (`models/context_mil.py`). `ContextMILConfig.mixer` selects a mixer from a registry (`identity`, `transmil`, `mamba`); a mixer
  registers itself (`models/mixers/<name>.py`), so after 19-S2b nobody edits `factory.py` again. A mixer maps `[N, d]` tokens (and
  grid coordinates) to `[N, d]` tokens; it never sees labels.
- **D2 One forward signature for every model.** `forward(bag, instance_chunk_size=None, *, coords=None, return_contributions=False,
  return_instance_stats=False) -> ABMILOutput`. `coords` is keyword-only so existing positional calls keep working. ABMIL and
  `dual_path_abmil` accept `coords` and ignore it; their outputs are byte-identical with and without it (tested).
- **D3 Models declare what they need.** Class attributes, mirrored as torch-free constants in `checkpoint.py` (as the dual-path
  constants are): `requires_coords` (True for `transmil` T1 and `mamba`; False for `identity`, ABMIL, dual-path),
  `supports_exact_contribution`, `permutation_invariant`. A model with `requires_coords=True` called without coordinates raises
  `MissingCoordinatesError`; there is no silent fallback to input order.
- **D4 Coordinates are integer grid cells.** A torch-free helper `models/coords.py::grid_coords(x_level0, y_level0, stride_x,
  stride_y) -> int64 [N, 2]` returns `(row, col) = ((y - y_min) / stride_y, (x - x_min) / stride_x)` per bag, read from the feature
  cache patch table and the manifest stride (no edit to the frozen `feature_store.py`). A non-integer cell or two patches on one
  cell is an error (`CoordinateGridError`), never rounded silently. Coordinates travel with the rows: `FeatureBagDataset` returns
  `(embeddings, coords, label, slide_id)` and the `max_instances` subsample takes the same indices from both. `coord_unit` is
  `"grid"`; any spatial ordering (Hilbert for Mamba, real-grid placement for TransMIL T1) is computed inside the mixer from these
  cells and recorded as the checkpoint's `ordering`.
- **D5 Shared class-specific head.** `ClassSpecificGatedAttention`: for each class c, `a_c = softmax_i(w_c · (tanh(V h_i) ⊙
  σ(U h_i)))`, `z_c = Σ_i a_c,i h_i`, `logit_c = W_c z_c + b_c`, where `h_i` are the mixed tokens. Because `Σ_i a_c,i = 1` and the
  classifier is linear, `class_contribution[i, c] = a_c,i (W_c h_i + b_c)` sums exactly to `logit_c` (the same identity ADR-41 relies
  on). The shared 256-d projection, dropout 0.25, loss, class weighting and training loop are identical for every mixer (plan §5).
- **D6 Output.** `ABMILOutput` keeps `attention [N]`, which for a class-specific head is the attention of the **predicted class**
  (argmax of the logits), so the heatmap, gallery and explainability code read it unchanged. It gains an optional
  `class_attention [N, C]`. `class_contribution [N, C]` is exact when `supports_exact_contribution` (sum residual < 1e-5); for a
  context mixer it is the contribution of the context-mixed token, and every surface says so ("contribution of a token that already
  carries its neighbourhood", 20C-03). `T1-orig` (square √N grid in input order plus a CLS token, as in the original TransMIL paper)
  sets `supports_exact_contribution=False` and `permutation_invariant=False`, and its maps are labelled approximate.
- **D7 Full bag, explicit limit.** ABMIL keeps its exact two-pass chunked pooling. Context mixers run on the full bag; a bag larger
  than the mixer's `max_full_bag` (default 32 768 ≥ the dev maximum of 28 345) raises `BagTooLargeError` — never a truncation.
  If training must subsample for memory, every model uses the same `max_instances` policy and N (plan §5).
- **D8 Checkpoint format 1.2.** `CHECKPOINT_FORMAT_VERSION` becomes `"1.2"` for new checkpoints; `SUPPORTED_FORMAT_VERSIONS` is
  `("1.0", "1.1", "1.2")`. 1.2 adds `model_config.mixer`, `model_config.mixer_config`, `requires_coords`, `coord_unit`, `ordering`,
  `supports_exact_contribution` and `permutation_invariant`. Existing V0–V5 checkpoints stay 1.1 and byte-identical
  (`weights_sha256` unchanged, R-29).
- **D9 `attention.h5` 1.2, no pipeline-version bump.** A `context_mil` inference writes `attention.h5` with `schema_version`
  `"1.2"`: the 1.1 datasets plus `class_attention [N, C]` and the attributes `requires_coords`, `coord_unit`, `ordering`,
  `supports_exact_contribution`. Older models keep writing 1.1. The validator in `inference/results.py` accepts both.
  `INFERENCE_PIPELINE_VERSION` stays `1.1.0`: bumping it would change every existing `inference_id`, which ADR-72 forbids, and a
  `context_mil` inference is already distinct through its `model_id` and `weights_sha256`.
- **D10 The release freeze (ADR-72).** Two frozen files change: `inference/results.py` (D9, accept 1.2) and
  `features/encoder_specs.py` (the Phikon-v2 spec of 19-03). Both changes are additive and leave every v1 identity unchanged, so
  they are non-semantic, but each still needs, in its PR: (a) semantic-equivalence evidence (ADR-72 D-04 (a)): V0 and V4
  probabilities within 1e-6, identical argmax and attention within 1e-6 on three development slides, comparing the base commit with
  the PR commit on the same feature caches (on Kaggle, from the G0-02 handoff); (b) `python -m wsi_ai.release freeze --reason "..."`
  and a green `python -m wsi_ai.release check` (check 2 needs a reachable Ollama, so it runs on Hung's machine); (c) a recorded user
  approval line, even though U-7 is required only for semantic changes.
- **D11 Process boundaries.** The API process stays free of torch and of every mixer dependency (`mamba_ssm`, `causal_conv1d`,
  `nystrom_attention`, `mambapy`); the extended import guard (`src/backend/tests/test_import_guard.py`) covers the new modules.
  The UI keeps the `attention` layer and adds per-class `attention_<class>` layers only when `class_attention` exists (20C-03).
- **D12 The shared contract suite.** `src/ai/tests/test_context_mil_contract.py`, parametrised over every registered mixer (each
  case marked with its `supports_exact_contribution` / `permutation_invariant` flags), on synthetic bags with coordinates:
  (1) contributions sum to the logits within 1e-5; (2) permuting `(bag, coords)` rows together leaves logits and per-patch outputs
  unchanged (after un-permuting); (3) a fixed seed gives identical outputs; (4) the API import guard; (5) a 1.2 save/load round trip;
  (6) the parameter count is reported and within the plan §5 budget (mixer ≤ 1.0 M, total ≤ 1.5 M). Plus: V0/V4 load and give
  identical outputs with `coords=None`; `grid_coords` exactness and its errors; and, when `mamba_ssm` is installed, the CUDA Mamba
  mixer against the `mambapy` reference on a small bag (skipped with its reason otherwise: no `nvcc` on the local hosts).

**Ownership:** 19-S2a (coordinate plumbing through `bag_dataset.py`, `trainer.py`, `predictor.py`, `batch_predict.py`, `pipeline.py`;
`models/coords.py`; D9 in `results.py`; the D10 evidence) is Hung's PR, reviewed by TV3 and, for the trainer and predictor, by TV2.
19-S2b (`models/context_mil.py`, the head, the mixer registry with `identity`, checkpoint 1.2 in `checkpoint.py`, the D12 suite) is
TV3's PR, reviewed by Hung. Shared files change only through PRs reviewed by the other person (plan §9).

**Trade-off:** One architecture with a registry keeps the comparison honest (only the mixer differs) and stops `factory.py`
conflicts between two parallel branches, at the cost of a mixer interface both people must respect. Keeping
`INFERENCE_PIPELINE_VERSION` avoids invalidating the frozen v1 results but means the pipeline version no longer says whether
coordinates were used; the checkpoint and `attention.h5` 1.2 fields carry that instead. Exact contributions of mixed tokens are exact
about the classifier, not about the original patch.

**Revisit if:** K-03b shows TransMIL cannot run the full dev bag on a T4 (then D7 needs a shared subsampling policy for inference
too); a mixer needs inputs other than grid cells (for example physical µm or magnification); or v2 re-cuts the release freeze.

**Evidence:** plan `.planning/PHASES-19-20-PLAN.vi.md` (§3.3, §4.3, §5, K-01/K-02a/K-03a results); `src/ai/wsi_ai/models/abmil.py`
(`ABMILOutput`, `forward`), `models/checkpoint.py` (format 1.1), `training/bag_dataset.py`, `training/trainer.py`,
`inference/predictor.py`, `inference/results.py` (`INFERENCE_PIPELINE_VERSION`, `ATTENTION_SCHEMA_VERSION`); ADR-40, ADR-41,
ADR-72.

---

## Câu hỏi mở (trả lời trước khi ký; mặc định là phương án in đậm)

| # | Câu hỏi | Mặc định | Hung | TV3 |
|---|---|---|---|---|
| Q1 | `coords` là keyword-only (khác plan, giữ tương thích lời gọi theo vị trí)? | **Có** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q2 | Checkpoint mới là 1.2 (plan ghi 1.3, nhưng code hiện ở 1.1)? | **1.2** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q3 | Trường `attention [N]` = attention của lớp được dự đoán (UI không phải sửa)? | **Có** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q4 | `T1-orig` được miễn test hoán vị và test đóng góp chính xác, map ghi là xấp xỉ? | **Có** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q5 | `max_full_bag` mặc định 32 768, xem lại sau K-03b (TransMIL)? | **32 768** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q6 | `attention.h5` 1.2 thêm `class_attention`, **không** bump `INFERENCE_PIPELINE_VERSION`? | **Có** | Đồng ý (mặc định) | Đồng ý (mặc định) |
| Q7 | Bằng chứng tương đương D10(a): so commit gốc với commit PR trên cùng cache đặc trưng của 3 slide dev, chạy trên Kaggle? | **Có** | Đồng ý (mặc định) | Đồng ý (mặc định) |

## Ký

| Người | Đồng ý với D1–D12 và câu trả lời ở trên | Ngày |
|---|---|---|
| HungPham-VNU | Đồng ý D1–D12 và Q1–Q7 theo mặc định ("i agree", auto-approved per standing instruction) | 2026-11-12 |
| thành viên 3 | Đồng ý D1–D12 và Q1–Q7 theo mặc định | 2026-11-15 |
