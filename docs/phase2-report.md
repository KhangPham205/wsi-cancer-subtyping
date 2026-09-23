# Báo cáo Phase 2 — Xử lý ảnh WSI

> Ngày hoàn thành: 2026-09-20 · Commit: `e4dc50d`
> Ngôn ngữ báo cáo: Tiếng Việt · Code: Tiếng Anh

---

## A. Tóm tắt

Phase 2 hiện đã hoàn thành và được commit. Giai đoạn này bổ sung toàn bộ
khả năng xử lý ảnh WSI lên trên Phase 1 (viewer), bao gồm:

- **Phát hiện mô** (tissue/background segmentation) bằng thuật toán HSV + Otsu
  trên thumbnail có giới hạn, làm sạch hình thái học và lọc thành phần liên thông.
- **Chọn ROI tương tác** bằng kéo chuột trực tiếp trên viewer OpenSeadragon,
  chuyển đổi sang tọa độ level-0 WSI pixel.
- **Trích xuất patch nhận thức độ phân giải** ở hai chế độ: `target_mpp`
  (yêu cầu siêu dữ liệu MPP) và `native_level` (dự phòng khi thiếu MPP).
- **Tạo lưới patch xác định** với lọc tissue-fraction thông qua summed-area table
  (integral image) — không lấy mẫu ngẫu nhiên, tái lặp hoàn toàn.
- **Trực quan hóa** lớp phủ mô, lưới patch và xem trước patch từng cái.
- **Lưu trữ bền vững** tọa độ patch dưới dạng HDF5 + JSON manifest.
- **Tích hợp API backend** và **workspace frontend** (ProcessingPanel).

**Ràng buộc đã tôn trọng:**

- Phase 1 được bảo toàn nguyên vẹn (không regression).
- Không bao giờ tải WSI độ phân giải đầy đủ vào bộ nhớ — mọi đọc patch dùng
  `read_region()` theo yêu cầu.
- Không AI/models/training/GPU.
- Thuật toán tái sử dụng nằm trong `src/ai/wsi_ai/`, độc lập với FastAPI/React.
- Tọa độ luôn là pixel WSI level-0, gốc góc trên-trái.
- Không giả định 40×; không đánh đồng cấp độ pyramid với độ phóng đại.
- Không dùng ngưỡng độ chính xác tùy ý mà không có ground truth (Otsu tự thích nghi).

---

## B. Kiến trúc

```
┌─────────────────────────────────────────────────────────┐
│  Frontend (React + OpenSeadragon)                        │
│  ┌──────────────────┐   ┌──────────────────────────┐    │
│  │ WSIViewer         │   │ ProcessingPanel           │    │
│  │  - tile rendering │   │  - tissue detection ctrl  │    │
│  │  - mask overlay   │◄──┤  - ROI selection          │    │
│  │  - ROI drag       │   │  - patch grid config      │    │
│  │  - patch grid canvas│  │  - patch preview          │    │
│  └────────┬─────────┘   └───────────┬──────────────┘    │
│           │  HTTP (fetch)             │                   │
└───────────┼──────────────────────────┼──────────────────┘
            ▼                          ▼
┌─────────────────────────────────────────────────────────┐
│  Backend (FastAPI)                                       │
│  routes/tissue.py   routes/patches.py   routes/slides.py │
│  services/tissue_service.py  services/patch_service.py   │
│           │                          │                   │
│           ▼                          ▼                   │
└───────────┼──────────────────────────┼──────────────────┘
            ▼                          ▼
┌─────────────────────────────────────────────────────────┐
│  src/ai/wsi_ai/imaging/  (thuật toán tái sử dụng)        │
│  tissue_detection.py   coordinate_transform.py           │
│  patch_extraction.py   patch_sampling.py                 │
│           │                                              │
│           ▼  OpenSlide read_region (theo yêu cầu)        │
└─────────────────────────────────────────────────────────┘
```

**Nguyên tắc phân lớp:** `src/ai/` không phụ thuộc HTTP/FastAPI/React — chỉ
phụ thuộc NumPy, OpenCV, scikit-image, Pillow, OpenSlide. Backend wires thuật
toán vào dịch vụ và API. Frontend wires API vào UI. Lớp thuật toán có thể được
tái sử dụng độc lập trong `experiments/` ở Phase 3.

---

## C. Các tệp đã thay đổi

### Tệp mới (21)

**Gói `src/ai/` (thuật toán tái sử dụng):**
- `src/ai/pyproject.toml` — cấu hình package `wsi-ai`
- `src/ai/wsi_ai/__init__.py` — phiên bản package
- `src/ai/wsi_ai/imaging/__init__.py` — re-exports công khai
- `src/ai/wsi_ai/imaging/coordinate_transform.py` — chuyển đổi tọa độ
- `src/ai/wsi_ai/imaging/tissue_detection.py` — phát hiện mô HSV+Otsu
- `src/ai/wsi_ai/imaging/patch_extraction.py` — trích xuất patch
- `src/ai/wsi_ai/imaging/patch_sampling.py` — tạo lưới patch

**Backend:**
- `src/backend/app/schemas/tissue.py` — Pydantic schemas Phase 2
- `src/backend/app/services/tissue_service.py` — dịch vụ phát hiện mô + cache
- `src/backend/app/services/patch_service.py` — dịch vụ patch + lưu trữ
- `src/backend/app/api/routes/tissue.py` — endpoint mô
- `src/backend/app/api/routes/patches.py` — endpoint patch

**Frontend:**
- `src/frontend/src/features/processing/ProcessingPanel.tsx` — bảng điều khiển

**Kiểm thử:**
- `src/ai/tests/test_coordinate_transform.py` (22 bài)
- `src/ai/tests/test_tissue_detection.py` (13 bài)
- `src/ai/tests/test_patch_extraction.py` (23 bài)
- `src/backend/tests/test_tissue_api.py` (9 bài)
- `src/backend/tests/test_patch_api.py` (10 bài)
- `src/backend/tests/test_phase2_real_svs.py` (7 bài, chống SVS thật)

### Tệp đã chỉnh sửa (15)
- `src/backend/app/core/config.py` — thêm `processed_dir`
- `src/backend/app/errors.py` — lỗi Phase 2 (404/422)
- `src/backend/app/api/deps.py` — dependency injection
- `src/backend/app/main.py` — wire routes + services + CORS POST
- `src/backend/pyproject.toml` — thêm `wsi-ai`, `h5py`
- `src/backend/tests/conftest.py` — sửa fixture `slide_id`
- `src/frontend/src/App.tsx` — trạng thái Phase 2 + layout
- `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` — overlay + ROI + lưới
- `src/frontend/src/services/api.ts` — client API Phase 2
- `src/frontend/src/styles/global.css` — kiểu dáng Phase 2
- `AGENTS.md`, `docs/TODO.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md`,
  `docs/DECISIONS.md`, `.env.example`, `.gitignore`

**Tổng: 36 tệp, +4411 dòng, −95 dòng.**

---

## D. Thuật toán xử lý ảnh

### D.1 Phát hiện mô (`tissue_detection.py`)

1. **Lấy thumbnail** từ cấp độ thô nhất phù hợp của OpenSlide (giới hạn ≤1024px
   theo chiều dài nhất) — không tải full-res.
2. **Chuyển sang HSV**, phân tách kênh Saturation và Value.
3. **Ngưỡng Otsu** trên kênh S (loại bỏ pixel có độ bão hòa thấp — nền/nước).
   Pixel có Value quá thấp (tối) cũng bị loại.
4. **Làm sạch hình thái học**: opening (kernel 3×3) loại nhiễu, closing lấp lỗ nhỏ.
5. **Lọc thành phần liên thông** theo diện tích tối thiểu
   (`minimum_component_area`), lấp lỗ nhỏ (`minimum_hole_area`).
6. **Kết quả**: mask nhị phân ở độ phân giải thumbnail + siêu dữ liệu tỷ lệ
   (mask → level-0) + `tissue_fraction`.

Thuật toán có tên `hsv_otsu_v1` phiên bản `1.0.0`, cấu hình đóng băng
(`frozen dataclass`) với `cache_key()` để memoize.

### D.2 Chuyển đổi tọa độ (`coordinate_transform.py`)

- `mask_to_level0_coords()` / `level0_to_mask_coords()` — tỷ lệ tuyến tính.
- `level0_to_native_level_coords()` / `native_level_to_level0_coords()` —
  dùng downsampling factor thực của OpenSlide (không giả định lũy thừa 2).
- `validate_roi()` — từ chối NaN/inf/kích thước âm.
- `clip_roi_to_bounds()` — cắt ROI về biên slide, trả `None` nếu diện tích bằng 0.

### D.3 Trích xuất patch (`patch_extraction.py`)

- **Chế độ `target_mpp`**: chọn cấp độ native có MPP gần target nhất (dùng
  downsampling factor thực). Yêu cầu siêu dữ liệu MPP; từ chối nếu thiếu.
- **Chế độ `native_level`**: dùng cấp độ pyramid chỉ định trực tiếp (dự phòng).
- `read_patch()` gọi `osr.read_region((x, y), level, (w, h))` — vị trí level-0,
  kích thước pixel cấp độ đã chọn — rồi resize qua PIL LANCZOS nếu cần.
- `compute_level0_footprint()` tính dấu chân level-0 của patch đầu ra.
- Không upsample trừ khi `allow_upsampling=True`.

### D.4 Tạo lưới patch (`patch_sampling.py`)

- `generate_patch_grid()` tạo vị trí lưới theo thứ tự hàng-chính (deterministic).
- Tính tissue fraction cho mỗi patch thông qua **summed-area table (integral
  image)** trên mask — O(1) mỗi patch thay vì O(patch²).
- Lọc theo `min_tissue_fraction`; giới hạn `max_grid_patches`.
- Trả về `PatchGridResult` với danh sách `PatchRecord` (chấp nhận/từ chối).

---

## E. Hợp đồng dữ liệu

Tọa độ **luôn** là pixel WSI level-0, gốc góc trên-trái, x sang phải, y xuống dưới.

**Schemas chính (Pydantic v2):**

| Schema | Vai trò |
|--------|---------|
| `TissueDetectionParams` | Tham số phát hiện mô (thresholding, kernel, diện tích tối thiểu) |
| `TissueMaskMetadata` | Siêu dữ liệu mask (kích thước, tỷ lệ, thuật toán, tissue_fraction) |
| `ROISpec` | Hình chữ nhật level-0 (x, y, width, height) |
| `PatchExtractionParams` | Tham số trích xuất (chế độ, MPP/cấp độ, stride, lọc) |
| `PatchGridPreviewRequest` | Yêu cầu xem trước lưới (extraction + ROI + mask_id) |
| `PatchRecordSummary` | Tóm tắt patch (tọa độ level-0, tissue_fraction, accepted) |
| `PatchGridPreviewResponse` | Phản hồi lưới (patches, footprint, stride, số đếm) |

**Lưu trữ bền vững:**
- `patches.h5` (HDF5): dataset `patch_id`, `x_level0`, `y_level0`,
  `width_level0`, `height_level0`, `output_width`, `output_height`,
  `estimated_tissue_fraction`, `accepted`.
- `patch_manifest.json`: tất cả siêu dữ liệu config + `coordinate_system:
  "level0_wsi_pixels"` + `slide_id`.

---

## F. Các endpoint API

| Phương thức | Đường dẫn | Mô tả |
|-------------|-----------|-------|
| POST | `/api/slides/{id}/tissue-mask` | Tạo mask mô (chạy detect_tissue) |
| GET | `/api/slides/{id}/tissue-mask/{mask_id}` | Lấy siêu dữ liệu mask |
| GET | `/api/slides/{id}/tissue-mask/{mask_id}/overlay` | Lấy PNG overlay (headers `X-Mask-Width/Height`, `X-Level0-Width/Height`) |
| POST | `/api/slides/{id}/patches/preview` | Xem trước lưới patch (không lưu) |
| POST | `/api/slides/{id}/patches/extract` | Trích xuất & lưu HDF5 + manifest |
| GET | `/api/slides/{id}/patches/{extraction_id}/preview/{patch_id}` | Xem trước patch JPEG (headers tọa độ không gian) |

Tất cả endpoint Phase 1 (`/api/slides`, `/api/slides/{id}`, `/api/slides/{id}.dzi`,
`/api/slides/{id}_files/...`) giữ nguyên.

---

## G. Cách chạy

```bash
# Backend
cd src/backend
.venv/bin/python -m pip install -e ../../src/ai   # cài wsi-ai
.venv/bin/uvicorn app.main:app --reload

# Frontend
cd src/frontend
npm run dev

# Đặt file SVS thật vào data/raw/ (ví dụ CMU-1.svs)
```

Biến môi trường mới: `WSI_PROCESSED_DIR=../../data/processed` (thư mục artifact).

---

## H. Kiểm thử

| Bộ kiểm thử | Số lượng | Trạng thái |
|-------------|----------|------------|
| `src/ai/tests/` (wsi_ai unit) | 58 | ✅ tất cả vượt qua |
| `src/backend/tests/` (API + dịch vụ) | 54 vượt qua, 2 bỏ qua | ✅ |
| `src/frontend/` (vitest) | 10 | ✅ tất cả vượt qua |
| Playwright (browser) | 1 | ✅ vượt qua |
| Real SVS (CMU-1.svs) | 7 | ✅ tất cả vượt qua |
| TypeScript (`tsc --noEmit`) | — | ✅ clean |
| Vite build | — | ✅ success |
| **Tổng** | **130** | **✅** |

2 bài bỏ qua là fixture Phase 1 (yêu cầu SVS thật cho integration test cũ).

---

## I. Kiểm chứng SVS thật

Kiểm chứng chống lại **CMU-1.svs** (file Aperio thật từ OpenSlide test data):

| Thuộc tính | Giá trị |
|------------|---------|
| Kích thước | 46000 × 32914 pixel |
| MPP | 0.499 µm/pixel |
| Vendor | aperio |
| Cấp độ pyramid | 3 |
| Tissue fraction | 18.32% |
| Patch trích xuất (native L0, min_tissue=0.1) | 4524 patch |

**Pipeline kiểm chứng đầy đủ:** siêu dữ liệu → phát hiện mô → overlay PNG hợp lệ
→ lưới native level → lưới target MPP → xem trước patch JPEG (magic bytes
`\xff\xd8`) → trích xuất lưu trữ (HDF5 + manifest, `coordinate_system` đúng).

---

## J. Hiệu suất

- **Phát hiện mô**: chạy trên thumbnail ≤1024px → nhanh (mili-giây đến vài giây
  tùy kích thước thumbnail). Cache trong bộ nhớ theo `slide_id + cache_key`.
- **Tạo lưới patch**: tissue fraction qua summed-area table — O(N_patches) sau
  khi xây SAT O(mask_size). Không quét mask cho từng patch.
- **Đọc patch**: `read_region()` theo yêu cầu, không tải full-res. Mỗi patch là
  một lời gọi OpenSlide độc lập → bộ nhớ tăng theo patch đơn, không theo slide.
- **Phản hồi API**: giới hạn 5000 patch trong phản hồi JSON preview để tránh
  payload quá lớn. Trích xuất lưu trữ không giới hạn (ghi HDF5 streaming).
- **Overlay frontend**: OSD `addOverlay` đặt `<img>` tại viewport rectangle —
  GPU-accelerated, nhận thức zoom/pan.
- **Lưới patch frontend**: canvas overlay, chỉ render tối đa 2000 patch visible,
  bỏ qua patch ngoài viewport.

---

## K. Các vấn đề đã biết

1. **Mask thô ở zoom cao**: mask ở độ phân giải thumbnail (≤1024px), nên ranh
   giới mô sẽ thô khi zoom sâu. Đây là đánh đổi cố ý — phát hiện nhanh trên
   thumbnail, không tải full-res. Tissue fraction là mô tả, không phải độ chính xác.
2. **MPP thiếu**: một số slide không có siêu dữ liệu MPP. Chế độ `target_mpp`
   từ chối với lỗi 422 rõ ràng; người dùng chuyển sang `native_level`.
3. **Cache trong bộ nhớ**: `TissueService` và `PatchService` cache trong bộ nhớ
   process — khởi động lại backend mất cache (artifact trên đĩa vẫn còn).
4. **Overlay xóa khi đổi slide**: `viewer.clearOverlays()` khi cập nhật —
   chấp nhận được vì mỗi slide có mask riêng.
5. **Gesture settings type**: `gestureSettingsMouse` không có trong type defs
   OSD → dùng type assertion. Hoạt động đúng lúc chạy.

---

## L. Sẵn sàng cho Phase 3

Phase 3 (Feature Extraction & AI Pipeline) có thể xây dựng trên:

- **`src/ai/wsi_ai/`** đã sẵn sàng làm thư viện thuật toán tái sử dụng —
  Phase 3 thêm module feature extraction vào đây, không phụ thuộc backend.
- **Tọa độ patch đã lưu** (HDF5 + manifest) cung cấp đầu vào xác định cho
  pipeline feature extraction — đọc `patches.h5`, lấy tọa độ level-0, đọc patch
  từ SVS gốc, trích xuất feature.
- **`experiments/`** (đã quy hoạch trong AGENTS.md) là nơi đặt script
  training/evaluation Phase 3.
- **Hợp đồng tọa độ level-0** nhất quán xuyên suốt — feature extraction nhận
  tọa độ level-0, không cần chuyển đổi.
- **Không GPU/training trong Phase 2** — đúng như yêu cầu; Phase 3 sẽ引入
  model và (tùy chọn) GPU.

**Kết luận:** Phase 2 hoàn thành đầy đủ từ Bước A đến Bước L, đã commit tại
`e4dc50d`, 130 bài kiểm thử vượt qua, kiểm chứng SVS thật thành công.
