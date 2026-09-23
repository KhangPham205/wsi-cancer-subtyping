# Báo cáo Phase 3 — Trích xuất đặc trưng, huấn luyện MIL và suy luận cấp WSI

> Ngày: 2026-09-23 · Ngôn ngữ báo cáo: Tiếng Việt · Code/API/tài liệu kỹ thuật: Tiếng Anh
> Mọi số liệu dưới đây đều là kết quả **đã thực sự chạy** trên máy này. Không có số liệu ước lượng hay bịa đặt.

## Tóm tắt trạng thái

| Mức | Trạng thái |
|-----|-----------|
| IMPLEMENTED | ✅ Toàn bộ pipeline: streaming patch → encoder → feature cache → ABMIL → inference → worker → API → UI |
| TESTED WITH SYNTHETIC FIXTURES | ✅ wsi_ai 207 · backend 88 · experiments 4 · frontend 16 · Playwright 1 (tất cả pass) |
| VERIFIED ON REAL SVS | ✅ CMU-1.svs: 4524 patch → 4524×1024 embedding qua API + worker thật trên CUDA |
| TRAINED ON REAL LABELED DATA | ⛔ **BLOCKED**: không có dataset gán nhãn thật |
| Dự đoán thật cấp WSI | ⛔ **BLOCKED**: không có checkpoint đã huấn luyện. Hệ thống trả về "Model unavailable — training/checkpoint required." |

Phase 3 **chưa được xác nhận đầy đủ** về mặt phân loại ung thư. Phần kỹ thuật đã hoàn thành, còn phần kiểm chứng trên dữ liệu thật vẫn đang bị chặn.

---

## 1. Kết quả kiểm toán repository

- **Phần cứng:** 16 CPU, 15 GB RAM, GPU NVIDIA RTX 3050 Laptop 4 GB (khả dụng 3.67 GiB), driver CUDA 13.2. Python 3.12.3.
- **PyTorch:** chưa được cài lúc bắt đầu. Đã cài torch 2.14.0+cu130 và torchvision 0.29.0 vào venv; CUDA hoạt động.
- **Dữ liệu:** 1 SVS thật (`CMU-1.svs`, 46000×32914, MPP 0.499, Aperio) và 1 Phase 2 manifest thật (`ext_8517d0cebf0b6e74`, 4524 patch 256×256, native level 0, min tissue 0.1).
- **Không có:** dataset gán nhãn, weights encoder (không có cache torch; HF cache chỉ chứa model NLP), checkpoint MIL.
- **Phase 2 về cơ bản đã hoàn thành**, nhưng có các vấn đề đã được sửa ở mức tối thiểu:
  1. Writer của manifest nằm trong backend, không có reader → chuyển sang `wsi_ai/imaging/patch_manifest.py`, **giữ nguyên định dạng**, publish nguyên tử. Backend giờ gọi qua module này.
  2. Chưa có API liệt kê manifest đã lưu → thêm `GET /api/slides/{id}/patch-extractions`.
  3. Test fixture không cô lập `processed_dir`, nên test ghi vào `data/processed/` thật → đã sửa. Manifest tổng hợp bị rò trước đó (`slide_5ba9d48a1b38abdf/`) **được giữ nguyên, không xóa**; người dùng có thể xóa.
  4. Test real-SVS của Phase 1 **chưa từng chạy** do sai đường dẫn (`src/data/raw`), và assertion DZI sai namespace → đã sửa; 2 test giờ pass.
  5. Các helper thumbnail, mask ID, slide ID được dùng chung từ `wsi_ai`, không còn bản trùng lặp.

## 2. Kiến trúc và các thành phần đã triển khai

```
SVS gốc + Phase 2 manifest (nguồn gốc duy nhất cho pixel và hình học patch)
  → ManifestPatchDataset (đọc read_patch của Phase 2 theo yêu cầu, OpenSlide riêng cho từng tiến trình)
  → DataLoader có giới hạn (batch × prefetch) → Encoder đóng băng (eval + inference_mode, fp16 autocast)
  → FeatureCacheWriter (HDF5 ghi dần, khóa flock, publish nguyên tử)
  → ABMIL (full bag, pooling chia khối chính xác) → result.json + attention.h5
  → Backend API (không import torch) + worker subprocess + SQLite job store → AnalysisPanel (React)
```

- **`src/ai/wsi_ai/`** (mở rộng package sẵn có, không tạo package trùng):
  - `features/`: `encoder_specs`, `encoder`, `patch_dataset`, `extractor`, `feature_store`, `weights`
  - `models/`: `abmil`, `checkpoint`, `model_registry`
  - `tasks/`: `task_config`, `labels`, `splits`
  - `training/`: `bag_dataset`, `trainer`
  - `evaluation/metrics`
  - `inference/`: `predictor`, `pipeline`, `results`
  - `workers/`: `job_store`, `analysis_worker`
  - `runtime/device`, `slide_identity`, `imaging/patch_manifest`
- **Backend:** `AnalysisService`, `JobService` (dispatcher thread, tối đa 1 worker đồng thời, khôi phục sau restart, dọn dẹp khi shutdown), `schemas/analysis.py`, `routes/analysis.py`, 11 loại lỗi mới.
- **Frontend:** `features/analysis/AnalysisPanel.tsx` nằm trong cột phải, không tạo viewer thứ hai.
- **experiments/:** `prepare_features.py`, `train_mil.py`, `register_model.py`, `configs/`, `benchmarks/`, `tests/`.
- **Nguyên tắc:** training và inference import **cùng một** encoder, preprocessing, ABMIL và data contract. Cài đặt qua `pip install -e`, không dùng `sys.path`.

## 3. Encoder được chọn và lý do

- **`resnet50_trunc_imagenet`:** ResNet-50 torchvision `IMAGENET1K_V1`, cắt sau `layer3` + global average pooling → **1024 chiều**. Dùng chuẩn hóa ImageNet và giữ nguyên kích thước patch Phase 2 (256×256, không crop).
- Được gắn nhãn rõ ràng ở mọi nơi (spec, cache, checkpoint, API, UI) là **"ImageNet-pretrained engineering baseline"**, **không phải** pathology foundation model.
- **Lý do chọn** (dựa trên kiểm tra thực tế):
  - Không có weights pathology nào trên máy.
  - **UNI**: gated (cần đăng nhập Hugging Face và chấp nhận license CC-BY-NC-ND). Tôi đã báo cáo, không vượt qua.
  - **Phikon**: license riêng (`other`).
  - **Midnight** (MIT): ViT-g 1.1 tỷ tham số, quá lớn cho 4 GB VRAM.
  - torchvision: công khai, BSD-3, 102 MB.
- **Weights được tải tường minh** qua `python -m wsi_ai.features.weights download`, có kiểm tra prefix SHA-256 (`0676ba61…`, full hash `0676ba61b6795bbe1773cffd859882e5e297624d384b6993f7c9e683e722fb8a`). Loader không bao giờ tự tải.
- Có thể thêm encoder khác bằng một `EncoderSpec` mới mà không cần đổi data contract.

## 4. Data contract của feature và hành vi cache

- **Vị trí:** `data/processed/<slide_id>/features/<feature_id>/features.h5` + `feature_manifest.json`.
- **`feature_id`** là hash của: slide ID, slide version, extraction ID, fingerprint nội dung manifest (hình học + cấu hình), encoder ID/version, SHA-256 weights, fingerprint preprocessing, và phiên bản thuật toán.
  - Device, batch size, số worker, fp16/fp32 được **ghi lại** nhưng không nằm trong identity (ADR-19).
- **HDF5:**
  - `embeddings [N, D]` float32, preallocate, chunk 256 hàng.
  - `patch_index`, `patch_id`, `x/y/width/height_level0`.
  - **Hàng i luôn tương ứng hàng i của manifest** (đã kiểm tra khi mở cache).
- **Manifest của cache:** identity, encoder (nhãn "engineering baseline", license), nguồn manifest Phase 2, runtime (device, precision, batch, workers, số sự kiện OOM, thời gian, patch/s, VRAM đỉnh, RSS đỉnh, phiên bản phần mềm), `status: completed`.
- **Tính toàn vẹn:**
  - Ghi vào `.tmp-*` dưới khóa `flock`, rồi rename.
  - Job bị ngắt không để lại cache "trông như hợp lệ" (có test).
  - Từ chối NaN/Inf, hàng ghi trùng, hàng bị thiếu.
  - Cache có manifest bị sửa sẽ bị từ chối (có test).
- **Cache hit:** trả về ngay mà không nạp encoder. Backend tính `feature_id` hoàn toàn không cần torch.

## 5. Mô hình MIL và quy trình huấn luyện

- **ABMIL gated attention** (Ilse và cộng sự, 2018) + head tuyến tính C lớp. **Không phải CLAM.**
  - Nhận bag kích thước thay đổi; bag rỗng báo `EmptyBagError`.
  - Đầu ra: logits, xác suất và attention.
  - Inference luôn dùng full bag; bag lớn dùng pooling chia khối với softmax 2 lượt, cho kết quả **chính xác** (có test so với bản không chia khối).
- **Quy trình huấn luyện (`experiments/train_mil.py`):**
  1. TaskConfig → validate CSV nhãn.
  2. Split nhóm theo bệnh nhân, stratified, có seed (hoặc dùng split định sẵn, vẫn kiểm tra leakage).
  3. Chọn feature cache tương thích (cùng encoder, preprocessing và định nghĩa patch).
  4. Huấn luyện AdamW, mỗi bước một bag, class weight inverse-frequency (tùy chọn), subsample có seed khi train.
  5. Chọn checkpoint và early stopping **chỉ dựa trên validation**.
  6. Đánh giá test **đúng một lần**.
  7. Ghi `report.json`: dataset, số lượng theo split và theo lớp, cấu hình, lịch sử, metric train/val/test tách riêng, dự đoán theo từng slide cho Phase 4, cảnh báo mất cân bằng và mẫu nhỏ, phiên bản phần mềm.
- **Metric:** accuracy, macro-F1, confusion matrix, precision/recall/F1 theo lớp, AUROC theo lớp. Khi không xác định được, trả `None` kèm lý do; không bịa giá trị.
- **Checkpoint:**
  - Gồm `checkpoint.json` (task, label mapping, kiến trúc, embedding dim, identity encoder, định nghĩa patch, provenance, dataset/split hash, phiên bản phần mềm, SHA-256 weights) và `model_weights.pt`.
  - Nạp bằng `weights_only=True` sau khi kiểm tra SHA-256 (có test chống pickle độc hại).
  - Chỉ nạp từ registry tin cậy theo `model_id`.
  - `register_model.py` không bao giờ ghi đè checkpoint đã có.
- **Đã kiểm thử:** toàn bộ vòng lặp chạy end-to-end trên **feature synthetic** có tín hiệu nhân tạo, chỉ để kiểm tra phần mềm. Đây **không phải** hiệu năng phân loại.

## 6. Tác vụ phân loại và label mapping

**Chưa được cấu hình. Không có tác vụ thật nào.**
- `experiments/configs/task_template.yaml` chỉ là template với placeholder.
- Hệ thống không hardcode PAM50, LUAD/LUSC hay số lớp cố định.
- Huấn luyện thật **bắt buộc** khai báo `label_source`.

## 7. Backend API và tích hợp frontend

**10 endpoint mới:**
- `GET /api/encoders`
- `GET /api/models`
- `GET /api/slides/{id}/analysis-status`
- `GET /api/slides/{id}/patch-extractions`
- `GET /api/slides/{id}/features`
- `POST /api/slides/{id}/features/extract` (200 nếu cache sẵn, 202 kèm job)
- `GET /api/slides/{id}/features/{feature_id}`
- `POST /api/slides/{id}/predict` (200 nếu có kết quả, 202 kèm job, 404 `model_unavailable`, 422 `incompatible_model`)
- `GET /api/inference/{id}`
- `GET /api/jobs/{id}`

**Đảm bảo của API:**
- Không lộ đường dẫn file.
- `model_id` và `extraction_id` được kiểm tra bằng pattern.
- Tham số tài nguyên có giới hạn (batch ≤ 256, workers ≤ 8).
- Chống tạo job trùng.
- Tiến trình API **không import torch** (có test trong subprocess sạch).

**AnalysisPanel** hiển thị riêng biệt các trạng thái:
- chưa có patch data / patch data sẵn sàng / stale;
- chưa có feature / đang trích xuất (stage + `done/total patches` thật) / feature sẵn sàng;
- encoder không khả dụng;
- **không có model tương thích** ("Model unavailable — training/checkpoint required.");
- đang inference / đã có dự đoán (lớp, thanh xác suất, metadata model/encoder/patch/device/runtime, disclaimer);
- xử lý thất bại (error code + thông điệp).

Checkpoint synthetic được gắn nhãn cảnh báo. Không có heatmap attention (thuộc Phase 4).

## 8. Các lệnh đã thực sự chạy

```bash
nvidia-smi; free -h; nproc                                    # kiểm toán phần cứng
.venv/bin/python -m pip install "torch>=2.4" "torchvision>=0.19" pyyaml
.venv/bin/python -m pip install -e "../ai[ml,dev]" && .venv/bin/python -m pip install -e .
.venv/bin/python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest data/models/encoders
cd src/ai && ../backend/.venv/bin/python -m pytest            # 207 passed
cd src/backend && .venv/bin/python -m pytest                  # 88 passed
cd experiments && ../src/backend/.venv/bin/python -m pytest tests   # 4 passed
cd src/frontend && npx tsc --noEmit && npx vitest run && npx vite build && npx playwright test
python experiments/benchmarks/benchmark_feature_extraction.py --slide data/raw/CMU-1.svs \
  --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --weights-dir data/models/encoders
python experiments/benchmarks/viewer_responsiveness.py --data-dir data/raw --manifest ... --weights-dir ...
ruff check (các file Phase 3)                                  # chỉ còn B008 = idiom Depends() của FastAPI
```

## 9. Kết quả kiểm thử và test bị skip

| Bộ test | Kết quả |
|---------|---------|
| `src/ai/tests` (wsi_ai) | **207 passed** (58 test Phase 2 + 149 test mới), 0 skip trên máy này |
| `src/backend/tests` | **88 passed**, 0 skip (75 synthetic + 13 real-SVS: Phase 1 ×2, Phase 2 ×7, Phase 3 ×4) |
| `experiments/tests` | **4 passed** |
| Frontend vitest | **16 passed** (10 cũ + 6 AnalysisPanel); `tsc` sạch; `vite build` OK |
| Playwright | **1 passed**, có kiểm tra trạng thái trung thực của panel AI trên backend thật |

**Điều kiện skip:** các test cần weights encoder hoặc CUDA sẽ tự skip kèm lý do nếu thiếu. Trên máy này chúng đều **đã chạy**.

**Test synthetic** (CNN tí hon, checkpoint khởi tạo ngẫu nhiên có nhãn `synthetic_test_fixture`, feature tổng hợp) chỉ chứng minh phần mềm hoạt động đúng. Chúng **không phải** bằng chứng về hiệu năng phân loại.

## 10. Kiểm chứng trích xuất trên SVS thật

Chạy qua **đường production**: API → job store → worker process riêng → ResNet-50 thật trên CUDA.

| Thông số | Giá trị |
|---|---|
| Patch / embedding | CMU-1.svs, 4524 patch → **4524×1024** |
| Thời gian (fp16) | **8.98 s** (504 patch/s) |
| VRAM đỉnh | 281 MiB |
| RSS đỉnh của worker | 1.56 GB (phần lớn là runtime CUDA/torch) |
| Cache | `feat_4f087f39734f8c14`, 18.4 MB, lần gọi sau là cache hit |

Các kiểm tra đi kèm:
- **Pixel parity:** JPEG từ endpoint preview Phase 2 **trùng khớp từng byte** với pixel mà dataset Phase 3 đọc, sau khi mã hóa cùng thiết lập (q=90).
- **Căn hàng:** thứ tự hàng embedding khớp tọa độ và `patch_id` của manifest.
- **Không có model thật:** API trả 404 `model_unavailable`, không có kết quả nào được lưu.
- Một checkpoint synthetic khởi tạo ngẫu nhiên đã chạy trên bag thật 4524 patch **chỉ để kiểm tra cơ chế**. Kết quả không được lưu và không phải dự đoán.

## 11. Kết quả huấn luyện và đánh giá trên dữ liệu thật

**Không có — BLOCKED.** Không có dataset gán nhãn nên không có kết quả thật nào được báo cáo.

## 12. Đo đạc tài nguyên và hiệu năng thực tế

Môi trường đo: RTX 3050 Laptop 4 GB, 16 CPU, CMU-1.svs, patch 256×256 native level 0, ResNet-50 trunc. File kết quả: `perf_results/phase3_*.json` (bị gitignore).

**Đọc patch (chỉ DataLoader, 768 patch):**

| Số worker | Patch/s |
|---|---|
| 0 | 336 |
| 2 | 730 |
| 4 | 1233 |

**Đọc + encode (768 patch; CPU dùng 128 patch):**

| Thiết bị | Precision | Batch | Workers | Patch/s | VRAM đỉnh |
|---|---|---|---|---|---|
| CUDA | fp16 | 32 | 2 | 467 | 281 MiB |
| CUDA | fp32 | 32 | 2 | 275 | 473 MiB |
| CUDA | fp16 | 64 | 4 | 392 | 529 MiB |
| CPU | fp32 | 16 | 4 | **19** | — |

Tăng batch và số worker **không** giúp nhanh hơn, nên giữ mặc định bảo thủ (32/2).

**Toàn slide (cấu hình mặc định, 4524 patch):**
- Cold extraction: 9.07 s wall; encode chiếm 8.58 s, chờ dữ liệu 0.26 s → **GPU là nút cổ chai**.
- Cache hit: **1.7 ms**. Cache: **18.4 MB**.

**ABMIL forward** (bag 4524, chỉ đo latency): CUDA 0.94 ms, CPU 10.3 ms.

**Độ phản hồi viewer** (tile Deep Zoom khác nhau, không cache):

| Tình huống | Số mẫu | p50 | p95 | max |
|---|---|---|---|---|
| Không có job | 100 | 9.7 ms | 11.4 ms | 18.2 ms |
| Suốt job trích xuất thật | 624 | 12.4 ms | 17.6 ms | 21.3 ms |

Job khi bị tranh chấp tài nguyên: 9.43 s (480 patch/s).

## 13. Điều kiện còn thiếu và blocker chưa giải quyết

1. **Dataset gán nhãn thật** (blocker chính). Các bước chính xác nằm trong `experiments/README.md`: chọn tác vụ và nguồn nhãn → viết CSV → `prepare_features.py` → `train_mil.py` → `register_model.py`.
2. **Checkpoint đã huấn luyện.** Chưa có thì app hiển thị trạng thái unavailable (đúng thiết kế).
3. **(Tùy chọn) Encoder pathology:** UNI cần quyền truy cập và chấp nhận license; Phikon cần xem xét license.
4. **`.env.example` chưa được cập nhật** vì có deny rule chặn truy cập file `.env*`. Các biến `WSI_MODELS_DIR`, `WSI_ENCODER_WEIGHTS_DIR`, `WSI_JOBS_DIR`, `WSI_AI_*`, `WSI_ALLOW_SYNTHETIC_MODELS` đã được ghi trong `docs/DEV_GUIDE.md`. Người dùng cần tự thêm vào `.env.example`.
5. **Giới hạn đã biết:**
   - Chưa có API hủy job.
   - Prediction unit cấp bệnh nhân mới có contract; training/inference hiện chỉ ở cấp slide.
   - Tissue mask Phase 2 nằm trong bộ nhớ.
   - `POST /patches/extract` của Phase 2 vẫn trả `output_dir` tuyệt đối.
   - Thumbnail đọc nguyên một level pyramid (sẽ rủi ro với WSI không có pyramid).
   - Chưa hỗ trợ multi-GPU hay nhiều người dùng.
6. Manifest tổng hợp bị rò từ test cũ (`data/processed/slide_5ba9d48a1b38abdf/`) có thể xóa an toàn. Tôi không xóa vì đó là thư mục dữ liệu của người dùng.

## 14. Mức độ sẵn sàng cho Phase 4

Đã có sẵn:
- `result.json` (xác suất, metadata) và `attention.h5` (attention theo từng hàng patch kèm tọa độ level-0, căn hàng với manifest), dùng cho heatmap overlay trên viewer hiện có.
- `report.json` chứa dự đoán theo slide cho train/val/test, dùng cho dashboard đánh giá.
- Metric dùng chung trong `wsi_ai.evaluation`.

**Điều kiện tiên quyết:** cần một checkpoint được huấn luyện và đánh giá trên dữ liệu thật. Attention **không được** mô tả là giải thích đã được xác nhận lâm sàng.

## 15. Cập nhật roadmap Phase 6

Đã thêm **Phase 6 — Data Management & Usability** vào `docs/PLAN.md` (chỉ ghi vào roadmap, **chưa triển khai**):
- upload SVS qua trình duyệt, hỗ trợ file lớn với upload theo khối và tiếp tục khi gián đoạn;
- quản lý slide và dataset;
- lưu lịch sử ứng dụng;
- cải thiện trải nghiệm cho người dùng không phải lập trình viên.

Phase 3 đã tương thích sẵn: slide được tham chiếu bằng `slide_id` mờ qua registry, artifact nằm ngoài `src/`, API không lộ đường dẫn. Không có Phase 7 bắt buộc.
