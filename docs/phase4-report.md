# Báo cáo Phase 4 — Thử nghiệm khả thi và vệ sinh repository

> Ngày: 2026-10-11 · Ngôn ngữ báo cáo: Tiếng Việt · Code/API/tài liệu kỹ thuật: Tiếng Anh
> Mọi số liệu spike dưới đây đều là kết quả **đã thực sự chạy** trên máy này và được sao chép từ file JSON đã commit, kèm con trỏ `experiments/benchmarks/<file>.json#/<pointer>`. Chúng là **đo trên máy này, không phải kết quả đánh giá sản phẩm** (không có số liệu phân loại hay chất lượng truy hồi nào trong báo cáo này).
> Báo cáo không chứa mã TCGA barcode, UUID của GDC, tên file slide TCGA, tên máy hay tên người dùng. Hai slide TCGA chỉ được gọi bằng nhãn vai trò (`A_j2k`, `B_jpeg40x`).

## Tóm tắt trạng thái

Chú giải: **I** implemented · **S** tested with synthetic fixtures · **R** real-hardware / real-data measurement · **BLOCKED** có lý do.

| Yêu cầu | Mức đạt được | Ghi chú |
|---------|--------------|---------|
| HYG-01 ranh giới dữ liệu `data/` | I, S | `git ls-files data/` chỉ in `data/raw/README.txt`; 29 ca `test_repo_hygiene.py` (ADR-26) |
| HYG-02 MPP tolerance và giới hạn patch tường minh | I, S, R | R = cổng CMU-1 thật (ID và fingerprint không đổi). **Đường tolerance chưa chạy trên slide 20x thật** (không tải slide vai trò C), nên không có R bổ sung cho đường này |
| HYG-03 không lộ đường dẫn trong JSON Phase 2 | I, S | `POST /patches/extract` và `GET /api/health` không còn trường đường dẫn |
| SPK-01 Qwen2.5-7B runtime | R | verdict **fallback** (chỉ tiêu chí swap); người dùng **giữ D2** (ADR-29 amended), rủi ro swap còn mở |
| SPK-02 bge-m3 embedder + qdrant `:memory:` | R | cả hai verdict **go** |
| SPK-03 timm encoders trên torch 2.14 | R | verdict **go**; fp16 cho cả hai encoder; bf16 không đạt 0.999 |
| SPK-04 tải GDC và giải mã J2K | R | verdict **direct_api**; J2K dùng được; băng thông đo được thấp hơn kế hoạch nhiều lần |
| SPK-05 WeasyPrint 70 PDF tiếng Việt | R | verdict **go** |

Phase 4 **không có mục nào BLOCKED**. Hai điểm cần chú ý trung thực: (1) SPK-01 trả `fallback` và quyết định giữ D2 là của người dùng, dựa trên các caveat đã ghi; (2) HYG-02 chưa được thử trên slide 20x thật.

---

## 1. Vệ sinh repository (HYG-01, HYG-03)

- **HYG-01 (04-01, ADR-26):** `.gitignore` dùng khối có thứ tự `/data/*`, `!/data/raw/`, `/data/raw/*`, `!/data/raw/README.txt`; `/lib/` và `/lib64/` được neo gốc để thư mục nguồn như `src/frontend/src/lib/` không bị che. `src/backend/tests/test_repo_hygiene.py` (29 ca) dùng `git check-ignore --no-index` và `git ls-files data/` (chỉ đọc).
- **HYG-03:** `POST /patches/extract` chỉ trả sáu khóa ID/số lượng; `GET /api/health` không có `data_dir`; test duyệt 8 endpoint để tìm đường dẫn.
- **Chính sách JSON benchmark (D-04, R-43):** JSON đã commit chỉ chứa phép đo, không có đường dẫn, mã TCGA, UUID, tên file slide, URL, tên máy, tên người dùng, và không có ID nội bộ `slide_/ext_/feat_/inf_/job_`. `spikelib.sanitize` chặn khi ghi, `test_benchmark_json_hygiene.py` quét lại mọi file.
- **Quy tắc cho người vận hành:** khi hai slide TCGA của spike còn nằm trong `data/raw/tcga_nsclc/`, **không chạy backend/UI thủ công với `data/raw`** (danh sách slide sẽ hiện tên hiển thị của chúng). Playwright dùng thư mục dữ liệu tạm riêng. Quy tắc này kéo dài đến khi Phase 6 D-49 (che danh tính) hoàn thành.

## 2. MPP tolerance và giới hạn patch (HYG-02)

- **Ngữ nghĩa (ADR-27):** `mpp_tolerance` trong [0, 0.10], mặc định 0.05, giới hạn độ thiếu downsample `1 - target/slide_mpp`: ở mục tiêu 0.5 thì MPP 0.5263 được chấp nhận, 0.5264 bị từ chối (`MppOutOfToleranceError`). `mpp_tolerance = 0` giống hệt kiểm tra nghiêm ngặt cũ.
- **Định danh không đổi:** tolerance chỉ đi vào cache key và `extraction_config` khi nó làm đổi hình học, nên mọi extraction ID, fingerprint manifest và feature ID đang có là byte-identical. Được ghim bằng bốn golden ID và cổng CMU-1 thật.
- **Cổng CMU-1 (đo thật):** `ext_8517d0cebf0b6e74` tái tạo vào `processed_dir` tạm (không bị skip); fingerprint trên đĩa vẫn là `a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da`, 4524 patch. Được kiểm tra lại ở cuối Phase 4 (xem mục 11).
- **Giới hạn tường minh:** `max_grid_patches` và `max_patch_count` nay ném `PatchCountLimitError` thay vì cắt im lặng; đúng bằng giới hạn thì được phép; API trả 422 `patch_count_limit_exceeded`.
- **Manifest** có khối `resolution` (MPP slide, MPP đích, MPP hiệu dụng, sai số tương đối có dấu, tolerance, cờ áp dụng), không nằm trong fingerprint.
- **Giới hạn của bằng chứng:** trên hai slide TCGA đã tải, `mpp_tolerance_applied` là false cho cả hai (`experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/manifest` và `.../B_jpeg40x/manifest`; MPP hiệu dụng 0.500420 và 0.500464). Đường tolerance **chưa** được thử trên slide 20x thật vì người dùng chọn vai trò A và B, không có C.

## 3. SPK-01 — runtime Qwen2.5-7B (ADR-28, ADR-29)

Máy: RTX 3050 Laptop 4 GB, RAM 16365973504 byte, Ollama server 0.32.4. Fixture EN tổng hợp (khoảng 1840 token prompt, `num_predict` 450, seed 42, temperature 0). **Đo trên máy này, không phải kết quả đánh giá sản phẩm.** File: `experiments/benchmarks/llm_runtime.json`.

- **Verdict R-15: `fallback`**, lý do duy nhất `swap_out_pages_above_limit` (`experiments/benchmarks/llm_runtime.json#/decision`). Tiêu chí decode đạt.
- **Đầu vào R-15:** decode warm `num_ctx` 8192 median 10.515 tok/s so với ngưỡng 2.0 (đạt); delta swap-out trong giai đoạn ctx 8192 là 513995 trang so với giới hạn 2560 (không đạt). Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/memory/by_stage/ctx8192`.
- `num_ctx` 8192, warm (median 3 lần): decode 10.515 tok/s, prefill 691.087 tok/s, TTFT 2.865 s; cold: load 24.303 s, TTFT 41.559 s. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/runs/ctx8192/summary`.
- `num_ctx` 4096, warm: decode 10.758 tok/s, prefill 705.321 tok/s; cold load 4.458 s. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/runs/ctx4096/summary`.
- Placement ở `num_ctx` 8192: `size_vram` 2242012773 byte, gpu_fraction 0.41685, 11/29 layer lên GPU; GPU đỉnh 2759 MiB. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/placement/ctx8192`.
- Quét `num_thread` (decode warm, `num_ctx` 8192): auto 10.596, 4: 10.707, 8: 12.284, 12: 12.962 tok/s; khuyến nghị 12. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/thread_sweep`.
- Structured output với `format` và streaming: `json_valid_rate` 1.0, `enum_valid_rate` 1.0 (k = 3, 5, 8), `structured_output_ok` true. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/structured`.
- Chỉ CPU (`num_gpu` 0): prefill 24.302 tok/s, decode 7.114 tok/s, TTFT 79.470 s (một lần chạy). Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/optional/cpu_only`.
- Suy diễn (có công thức trong JSON): báo cáo 46.557 s warm, 70.860 s kèm cold load; follow-up 31.424 s. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/derived`.
- **Tràn ngữ cảnh:** với ước lượng 9556 token đầu vào ở `num_ctx` 8192, server không báo lỗi và chỉ xử lý `prompt_eval_count` 4098 (`truncated_silently`). Client phải tự đếm và cắt token. Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/optional/overflow`.
- **Không tất định:** ở seed 42, temperature 0, ba lần chạy giống hệt cho `eval_count` 112, 100, 100 (`deterministic` false). Con trỏ: `experiments/benchmarks/llm_runtime.json#/results/determinism`.

**Caveat về swap.** Bộ đếm swap-out là `pswpout` của kernel, tính cho cả hệ thống, không quy cho riêng Ollama được. Trong giai đoạn ctx 8192, `mem_available_min_bytes` là 8905289728 (trên cả ngưỡng từ chối 3758096384 và ngưỡng cảnh báo 4831838208). Điều kiện trước khi chạy: MemAvailable 9213415424 byte, swap đã dùng 2235707392 byte, GPU 516 MiB (`experiments/benchmarks/llm_runtime.json#/results/preflight/baseline`). Diễn giải **UNVERIFIED**: kernel có thể đã swap các trang nguội của tiến trình nhàn rỗi khi model nạp; spike này không tách được điều đó khỏi swap do chính model.

**Caveat về dữ liệu.** Trong `llm_runtime.json`, các trường `conditions.*_before` là giá trị **sau khi chạy** (mã cũ chụp snapshot muộn, đã sửa sau đó; người dùng chọn chú thích và giữ JSON). Điều kiện cửa sổ thật nằm ở `experiments/benchmarks/llm_runtime.json#/results/preflight/baseline`; đừng đọc `conditions.*_before` như điều kiện cửa sổ.

**Quyết định của người dùng (2026-10-11):** "Accept 28/30/31, amend 29". D2 được **giữ**: `qwen2.5:7b-instruct-q4_K_M` ở digest đã đo, `num_ctx` 8192, `num_thread` 12, KV cache mặc định, `keep_alive` 10m. Verdict trong JSON vẫn là `fallback` (không sửa JSON). Rủi ro swap là **rủi ro mở**, cần đo lại trong cửa sổ yên tĩnh hơn trước khi Phase 13 chốt pin `LLMSpec`; `qwen2.5:7b-instruct-q4_K_S` vẫn là phương án thay thế **chưa đo**.

## 4. SPK-02 — bge-m3 embedder và qdrant `:memory:` (ADR-30)

Hai verdict đều **go** (`experiments/benchmarks/embedder_runtime.json#/decision`, `experiments/benchmarks/qdrant_memory.json#/decision`). Fixture tổng hợp; vector qdrant là vector đơn vị ngẫu nhiên nên thời gian không nói gì về chất lượng truy hồi. **Đo trên máy này, không phải kết quả đánh giá sản phẩm.**

- `bge-m3:567m` qua Ollama `/api/embed`, `truncate: false`, `num_gpu` 0, `keep_alive` 5m, digest đầy đủ `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`. `num_gpu: 0` được tôn trọng (`size_vram` 0).
- Cùng tồn tại với LLM đang nạp: Qwen **không** bị đẩy ra (`size_vram` 2242012773 trước và sau); MemAvailable nhỏ nhất 9097125888 byte; delta swap-out toàn hệ thống 52229 trang (cùng giới hạn quy kết như mục 3). Con trỏ: `experiments/benchmarks/embedder_runtime.json#/results/co_residency`.
- `truncate: false` với đầu vào quá dài (44704 ký tự): HTTP 400, không trả embedding (không cắt im lặng). Con trỏ: `experiments/benchmarks/embedder_runtime.json#/results/overflow`.
- Độ trễ CPU: cold median 1783.904 ms; warm một truy vấn p50 205.649 ms, p95 221.855 ms (n 20). Con trỏ: `experiments/benchmarks/embedder_runtime.json#/results/warm_cpu`.
- Batch 16 đoạn khoảng 320 token trên CPU: `batch_ms` 14782.528, `per_item_ms` 923.908; đây là đầu vào cho thời gian lập chỉ mục Phase 12 (không tính tổng vì chưa biết số chunk). Con trỏ: `experiments/benchmarks/embedder_runtime.json#/results/batch`.
- Cosine (float64): batched so với single min 0.9999999999999989; CPU so với mặc định min 0.9999874; cả hai đạt 0.999. Con trỏ: `experiments/benchmarks/embedder_runtime.json#/results/cosine`.
- `qdrant-client` 1.19.1 `:memory:`, cosine, `upload_points` batch 256, 1024 chiều, 200 truy vấn mỗi chuỗi, giới hạn 20:

| Số điểm | Hydrate tổng (s) | `upload_points` (s) | Không lọc p50 / p95 (ms) | Lọc MatchAny p50 / p95 (ms) | RSS tăng (MB) | Khớp top-1 chính xác |
|---------|------------------|---------------------|--------------------------|------------------------------|---------------|----------------------|
| 2000 | 0.2636 | 0.1967 | 4.905 / 7.553 | 26.751-27.148 / 27.221-27.729 | 126.45 | 1.0 |
| 5000 | 0.5904 | 0.3913 | 14.827 / 15.072 | 70.979-73.220 / 71.383-73.958 | 295.64 | 1.0 |

  Con trỏ: `experiments/benchmarks/qdrant_memory.json#/results/hydrate_from_files_s`, `experiments/benchmarks/qdrant_memory.json#/results/filtered` (2000 điểm) và `experiments/benchmarks/qdrant_memory.json#/results/extra/filtered` (5000 điểm). Truy vấn có lọc chậm hơn không lọc; spike không điều tra nguyên nhân. `torch_in_sys_modules_after_import` là false.

## 5. SPK-03 — encoder timm trên torch 2.14 (ADR-31)

timm 1.0.30, torch 2.14.0+cu130, safetensors 0.8.0, huggingface_hub 2.2.0; RTX 3050 4 GB; **một slide** (CMU-1, 4524 patch). **Đo trên máy này, không phải kết quả đánh giá sản phẩm.** File: `experiments/benchmarks/timm_encoders.json`; verdict **go** (`experiments/benchmarks/timm_encoders.json#/decision`).

- Nạp offline (`HF_HUB_OFFLINE`, socket bị vá, `network_attempts_during_load` 0): cả hai encoder `offline_load_ok` true, đầu ra [2, 768], `head_equivalence_max_abs_diff` 0.0. Trọng số khớp pin (114561694 và 114286722 byte, `sha256_ok` và `size_ok` true). Con trỏ: `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet` và `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet`.
- **Giấy phép:** trọng số ConvNeXtV2-T là CC-BY-NC-4.0, Swin-T là MIT. Việc tải trọng số ConvNeXtV2 được ghi nhận là sự chấp nhận của người dùng cho mục đích học tập **hoàn toàn phi thương mại**; trên yêu cầu rõ ràng của người dùng ("you fetch for me"), orchestrator đã chạy lệnh fetch với cờ chấp nhận license (độ lệch so với kế hoạch là cờ do người dùng tự gõ; đã ghi trong SUMMARY 04-04). `torch_hub` là phương thức tải; 114561694 B và 114286722 B khớp sha256.
- Vi mô trên GPU (batch uint8 nằm sẵn trên GPU), patch/s (VRAM cấp phát đỉnh MiB): batch 32 ResNet-50 baseline 553.3 (295.5), ConvNeXtV2-T 290.0 (619.5), Swin-T 370.2 (518.5), kép 163.7 (726.7); batch 64: baseline 558.4 (549.5), ConvNeXtV2-T 296.1 (1120.7), Swin-T 375.1 (922.4), kép 168.0 (1229.4). Tỷ lệ so với tham chiếu VISION 7.1 ở batch 32: ConvNeXtV2-T 1.133, Swin-T 1.009. Con trỏ: `experiments/benchmarks/timm_encoders.json#/results/dual` và `experiments/benchmarks/timm_encoders.json#/results/baseline_resnet`.
- Đường extractor thật (mặc định production, fp16 autocast, batch 32, 2 worker, page cache đã làm nóng): baseline 519.94 patch/s, ConvNeXtV2-T 283.25, Swin-T 357.75; với 4 worker 518.38, 283.0, 360.39 (thêm worker không giúp). Con trỏ: `experiments/benchmarks/timm_encoders.json#/results/baseline_resnet/real_path` và `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet/real_path`.
- **Độ chính xác** trên 256 patch đầu, so với fp32 (TF32 tắt): fp16 cosine nhỏ nhất 0.99998033 (ConvNeXtV2-T) và 0.99992288 (Swin-T), **đều đạt 0.999**; bf16 nhỏ nhất 0.99529687 và 0.99827155, **đều dưới 0.999**. Con trỏ: `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet/precision` và `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet/precision`.
- **Khuyến nghị:** fp16 cho cả hai encoder; phương án dự phòng bf16 của Phase 8 D-18 **không** đạt quy tắc 0.999 trên card này, nên nếu fp16 bị bác bỏ thì bước tiếp theo là fp32 (tốc độ fp32 chưa đo).

## 6. SPK-04 — tải GDC và giải mã J2K/JPEG (ADR-31)

GDC data release 46.0; hai slide, vai trò `A_j2k` (J2K, 20x) và `B_jpeg40x` (JPEG, 40x); một đường mạng tại một thời điểm; ngắt có chủ đích ở 64 MiB rồi tiếp tục bằng `Range`. **Đo trên máy này, không phải kết quả đánh giá sản phẩm.** File: `experiments/benchmarks/gdc_download.json`; verdict **direct_api** (`experiments/benchmarks/gdc_download.json#/decision`); con trỏ chung `experiments/benchmarks/gdc_download.json#/results/roles`.

| Vai trò | Kích thước (byte) | MB/s tổng (p50 cửa sổ 10 s) | TTFB / TTFB khi tiếp tục (s) | Tiếp tục | MD5 và Content-MD5 |
|---------|-------------------|------------------------------|------------------------------|----------|--------------------|
| `A_j2k` | 375480752 | 0.512 (0.839) | 1.638 / 31.673 | 206, offset đúng | cùng khớp |
| `B_jpeg40x` | 167494880 | 1.402 (1.678) | 1.761 / 1.804 | 206, offset đúng | cùng khớp |

- `Content-Range` trả về không có tiền tố `bytes ` và bắt đầu đúng ở 67108864 (điểm ngắt) cho cả hai vai trò; `HEAD` trả 400 (như DATASET 5.1). Con trỏ: `experiments/benchmarks/gdc_download.json#/results/head_status` và `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/network`.
- **Băng thông thấp hơn kế hoạch nhiều lần:** 0.512 và 1.402 MB/s so với 5-20 MB/s trong kế hoạch. Phép tính số học (không phải phép đo) trên con số khoảng 127 GB của tập v1: khoảng 25 giờ ở 1.402 MB/s và khoảng 69 giờ ở 0.512 MB/s. Phase 6 nên lập kế hoạch tải như một job nền dài, có thể tiếp tục.
- OpenSlide mở được cả hai: `A_j2k` (aperio, 4 level, MPP 0.2325, 20x, J2K), `B_jpeg40x` (3 level, MPP 0.2527, 40x, JPEG). **J2K dùng được.** Con trỏ: `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/openslide`.
- Tốc độ giải mã (page cache đã làm nóng): `read_region` 512x512 thô: `A_j2k` 38.7 vùng/s (25.82 ms) so với `B_jpeg40x` 165.4 (6.04 ms), J2K chậm khoảng 4.3 lần. Đường loader Phase 3 (512 → 256 LANCZOS, 512 patch), patch/s với 0 / 2 / 4 worker: `A_j2k` 37.5 / 68.2 / 120.2; `B_jpeg40x` 107.3 / 199.2 / 341.7. Con trỏ: `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/read_rate` và `experiments/benchmarks/gdc_download.json#/results/roles/B_jpeg40x/read_rate`. Suy luận **UNVERIFIED**: 120.2 patch/s ở 4 worker thấp hơn tốc độ đường thật của mọi encoder trên CMU-1 (283.25-519.94), nên trích xuất slide J2K sẽ bị giới hạn bởi đọc.
- Manifest (`prepare_manifest`, 0.5 mpp, 256 px, tissue 0.1): `A_j2k` 7812 ứng viên, 2966 patch mô; `B_jpeg40x` 4510 ứng viên, 1691 patch; `mpp_tolerance_applied` false cho cả hai. Con trỏ: `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/manifest`.
- **Quan sát cục bộ, không có trong JSON:** lần tải đầu của `B_jpeg40x` kết thúc bằng `RemoteProtocolError` từ phía server và một lần chạy lại cùng lệnh thành công (số liệu mạng của A lấy từ lần chạy 1, của B từ lần 2); thăm dò header với `--min-slide-mib 100` trên 80 file nhỏ nhất tìm thấy 65 J2K và 16 JPEG trong 81 header (mẫu thiên lệch, nhỏ nhất trước).

## 7. SPK-05 — WeasyPrint 70 PDF tiếng Việt (ADR-31)

WeasyPrint 70.0, Pango 1.52.1, chỉ CPU, chỉ văn bản fixture. **Đo trên máy này, không phải kết quả đánh giá sản phẩm.** File: `experiments/benchmarks/weasyprint_vi.json`; verdict **go** (`experiments/benchmarks/weasyprint_vi.json#/decision`).

- Phông: `only_embedded_noto_subsets` true (6 dòng phông: Noto Sans, Noto Sans Bold, Noto Sans Mono); `vi_roundtrip_ok` true sau chuẩn hóa NFC hai phía; vòng khứ hồi của tiêu đề cũng true. Con trỏ: `experiments/benchmarks/weasyprint_vi.json#/results/checks`.
- Fetcher: `URLFetcher(allowed_protocols=['data'])` tồn tại; cả hai probe (ảnh từ xa và ảnh file cục bộ) bị từ chối (`refused_count` 2) mà render vẫn thành công; render đối chứng với fetcher mặc định đã nạp được ảnh cục bộ, nên chính khóa này chặn nó. Con trỏ: `experiments/benchmarks/weasyprint_vi.json#/results/fetcher`.
- Chi phí: render 265.2 ms cho 1 trang (gồm khởi động lạnh), 238.5 ms cho 5 trang (mỗi loại một lần chạy lạnh); RSS đỉnh của tiến trình con 112.3 MB; `torch_imported_in_child` false. Con trỏ: `experiments/benchmarks/weasyprint_vi.json#/results/render` và `experiments/benchmarks/weasyprint_vi.json#/results/child`.

## 8. Sổ ước lượng (estimates ledger)

File: `experiments/benchmarks/estimates_ledger.json` (`estimates-ledger/1.0`): 19 mục = 11 đo được (measured), 3 suy diễn (derived), 2 giải tích (analytic), 3 hoãn cho phase sau (deferred). Mỗi mục đo được trỏ đến một JSON đã commit.

| Mục | Trạng thái | Giá trị kế hoạch | Giá trị đo / tính | Con trỏ hoặc phase sở hữu |
|-----|------------|------------------|-------------------|---------------------------|
| `qwen_decode_tok_s` | measured | 5-7 tok/s | 10.515 | `experiments/benchmarks/llm_runtime.json#/results/runs/ctx8192/summary/decode_tok_s_median` |
| `qwen_prefill_tok_s` | measured | 200-280 tok/s | 691.087 | `experiments/benchmarks/llm_runtime.json#/results/runs/ctx8192/summary/prefill_tok_s_median` |
| `qwen_cold_load_s` | measured | 3-15 s | 24.303 s (**ngoài khoảng kế hoạch**) | `experiments/benchmarks/llm_runtime.json#/results/runs/ctx8192/summary/load_s_cold` |
| `report_latency_s` | derived | khoảng 1.5-2 phút | 46.557 s (70.860 s kèm cold load) | `experiments/benchmarks/llm_runtime.json#/results/derived/est_report_s/value`; Phase 17 EVR-05 |
| `followup_latency_s` | derived | khoảng 1 phút | 31.424 s | `experiments/benchmarks/llm_runtime.json#/results/derived/est_followup_s/value`; Phase 17 EVR-05 |
| `embed_warm_query_ms` | measured | 50-150 ms | 205.649 ms (**ngoài khoảng kế hoạch**) | `experiments/benchmarks/embedder_runtime.json#/results/warm_cpu/p50_ms` |
| `embed_cold_s` | measured | 1-3 s | 1783.904 ms | `experiments/benchmarks/embedder_runtime.json#/results/cold_cpu/cold_ms_median` |
| `qdrant_hydration_2k_s` | measured | < 2 s | 0.2636 s | `experiments/benchmarks/qdrant_memory.json#/results/hydrate_from_files_s/total` |
| `gdc_mb_s` | measured | 5-20 MB/s | 0.512 (`A_j2k`), 1.402 (`B_jpeg40x`) (**thấp hơn nhiều**) | `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/network/mb_s_overall` |
| `j2k_decode_patches_per_s` | measured | chưa có | 37.5 / 68.2 / 120.2 (0 / 2 / 4 worker) | `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/read_rate` |
| `weasyprint_render_5p_s` | measured | <= 5 s | 238.549 ms | `experiments/benchmarks/weasyprint_vi.json#/results/render/render_ms_5p` |
| `timm_grn_speed_ratio` | measured | 1.0 +- 15 % | 1.133 | `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet/microbench/bs32/ratio_to_reference/value` |
| `fp16_cosine_min` | measured | >= 0.999 | 0.99998033 và 0.99992288 | `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet/precision/fp16_vs_fp32/min` |
| `cohort_extraction_triple_pass_h` | derived | khoảng 3.6 giờ ở 10k patch/slide | 3.437 giờ (3 lượt riêng, cận trên; giả định 150 slide, 10000 patch/slide) | Phase 8 ENC-05 |
| `detectable_delta_auroc` | analytic | khoảng 0.04 hoặc hơn | 0.0734 (r = 0.6), 0.0636 (r = 0.7), SE Hanley-McNeil 0.02929 (**lớn hơn kế hoạch**) | giả định: AUC 0.9, 60 ca mỗi lớp, công suất 0.8, alpha 0.05 |
| `test_set_ci_pp` | analytic | +-11 đến 13 pp | 14.31 / 13.2 / 11.77 pp ở độ chính xác 0.78 / 0.83 / 0.88 (Wilson 95 %, 30 bệnh nhân) | giả định nêu trong mục |
| `patches_per_slide` | deferred | khoảng 10k trung bình | không có (chỉ bằng chứng một phần từ hai slide) | Phase 7 BAS-01 |
| `expected_auc` | deferred | 0.85-0.93 | không có | Phase 7 / Phase 16 |
| `corpus_v1_size` | deferred | 20 tài liệu, khoảng 260-290 chunk | không có | Phase 11 KB-06 |

Các mục `analytic` và `deferred` là **UNVERIFIED** (không có phép đo nào trên máy này); các mục `derived` dùng công thức ghi trong JSON.

## 9. Các lệnh đã thực sự chạy

```bash
# 04-01, 04-02: kiểm tra ranh giới dữ liệu, golden ID và cổng CMU-1 (pytest, xem mục 10)
# 04-03 (SPK-01, SPK-02): người dùng tự pull model; spike không bao giờ gọi /api/pull
src/backend/.venv/bin/python experiments/spikes/spike_llm_runtime.py ...            # llm_runtime.json
src/backend/.venv/bin/python experiments/spikes/spike_embedder_runtime.py ...       # embedder_runtime.json
src/backend/.venv/bin/python experiments/spikes/spike_qdrant_memory.py ...          # qdrant_memory.json
pip install --dry-run -r experiments/spikes/requirements-spikes.txt -c experiments/spikes/constraints-spikes.txt
pip install -r experiments/spikes/requirements-spikes.txt -c experiments/spikes/constraints-spikes.txt   # sau khi người dùng duyệt
# 04-04
"$PY" experiments/spikes/spike_timm_encoders.py fetch --accept-license cc-by-nc-4.0   # chạy bởi orchestrator theo yêu cầu của người dùng
"$PY" experiments/spikes/spike_timm_encoders.py run --unload-ollama --slide-ref CMU-1.svs \
  --extraction-id ext_8517d0cebf0b6e74 --out experiments/benchmarks/timm_encoders.json
"$PY" experiments/spikes/spike_gdc_download.py select --prefer-case <J2K case from DATASET §4.1> \
  --min-slide-mib 100 --max-probes 80 --out data/spikes/gdc/selection.json
"$PY" experiments/spikes/spike_gdc_download.py download --selection data/spikes/gdc/selection.json \
  --interrupt-at-mib 64 --max-total-gib 2.5          # chạy hai lần: lần đầu B gặp RemoteProtocolError phía server
"$PY" experiments/spikes/spike_gdc_download.py report --selection data/spikes/gdc/selection.json \
  --out experiments/benchmarks/gdc_download.json
"$PY" experiments/spikes/spike_weasyprint_vi.py --out experiments/benchmarks/weasyprint_vi.json
"$PY" experiments/spikes/build_estimates_ledger.py --out experiments/benchmarks/estimates_ledger.json
```

Lần chạy `select` đầu với mặc định 20 probe không tìm thấy JPEG 40x (BLOCKED `no_jpeg40x_candidate`), nên được chạy lại một lần với `--max-probes 80`.

## 10. Kết quả kiểm thử và test bị skip

Chạy cuối Phase 4, không có cửa sổ đo nào mở, Ollama rảnh.

| Bộ test | Kết quả |
|---------|---------|
| `src/ai/tests` (wsi_ai) | **234 passed in 12.15s** |
| `src/backend/tests` | **127 passed in 63.44s (gồm 8 test real-SVS và 29 test repo-hygiene)** |
| `src/backend/tests/test_phase2_real_svs.py -rs` | **8 passed in 1.37s, **0 skipped** (CMU-1 là slides[0])** |
| `experiments/tests` | **212 passed in 27.51s** |
| Frontend vitest | **Test Files 4 passed (4), Tests 16 passed (16)**; `tsc --noEmit` sạch; `vite build` OK |
| Playwright | **1 passed (2.7s)** (dùng thư mục dữ liệu tạm riêng) |

Test spike chạy offline (logic thuần, mock mạng và Ollama) và là bằng chứng phần mềm đúng; các con số đo nằm ở JSON và được đánh nhãn ở trên. Test synthetic **không phải** bằng chứng về hiệu năng phân loại.

## 11. Ranh giới dữ liệu sau cùng

- `curl /api/ps` của Ollama: `models` rỗng (không có model nào đang nạp).
- `git ls-files data/` in đúng `data/raw/README.txt`.
- Fingerprint manifest CMU-1 thật vẫn là `a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da`.
- Không file JSON benchmark nào chứa mã barcode hoặc UUID (kiểm tra bằng `grep` và `test_benchmark_json_hygiene.py`).

## 12. Quyết định ADR-26..31

| ADR | Nội dung | Trạng thái | Ngày quyết định của người dùng |
|-----|----------|-----------|--------------------------------|
| ADR-26 | Ranh giới dữ liệu và chính sách JSON benchmark | Accepted | được chấp nhận trong 04-01 |
| ADR-27 | MPP tolerance và giới hạn patch tường minh | Accepted | được chấp nhận trong 04-02 |
| ADR-28 | Ollama là runtime ngoài, ghim bằng digest | Accepted (user) | 2026-10-11 |
| ADR-29 | Go/fallback runtime LLM (SPK-01) | Accepted (user) — **amended** | 2026-10-11; D2 giữ nguyên |
| ADR-30 | Runtime truy hồi (bge-m3 + qdrant `:memory:`) | Accepted (user) | 2026-10-11 |
| ADR-31 | Chuỗi công cụ vision, dữ liệu và báo cáo (SPK-03..05) | Accepted (user) | 2026-10-11 |

ADR-25 vẫn dành cho Phase 14 và không bị thay đổi. Câu trả lời của người dùng ở checkpoint ADR (2026-10-11): "Accept 28/30/31, amend 29 (Recommended)". Bản sửa ADR-29: giữ D2 (`qwen2.5:7b-instruct-q4_K_M`, `num_ctx` 8192, 12 thread, `keep_alive` 10m), ghi lỗi swap là rủi ro mở cần đo lại trước khi Phase 13 đặt pin, giữ `q4_K_S` như phương án chưa đo.

## 13. Điều kiện còn thiếu và blocker chưa giải quyết

1. **Rủi ro mở của ADR-29:** đo lại SPK-01 trong cửa sổ yên tĩnh hơn trước khi Phase 13 chốt `LLMSpec`. Nếu vẫn trượt tiêu chí swap, hoặc Phase 13 gặp áp lực bộ nhớ, ADR-29 phải được xem lại.
2. **HYG-02:** đường tolerance chưa được đo trên slide 20x thật (không có vai trò C).
3. **Throughput GDC** (0.512 và 1.402 MB/s) buộc việc tải cohort thành job nền nhiều ngày (Phase 6).
4. **Giấy phép CC-BY-NC-4.0** của trọng số ConvNeXtV2-T giới hạn dự án trong sử dụng phi thương mại.
5. Hai slide TCGA vẫn nằm trong `data/raw/tcga_nsclc/` (git-ignore); tuân thủ quy tắc người vận hành ở mục 1 đến khi Phase 6 D-49.
6. Tốc độ fp32 của hai encoder chưa được đo, và `qwen2.5:7b-instruct-q4_K_S` chưa được kéo về.

## 14. Mức độ sẵn sàng cho các phase sau

- **Phase 5-6:** ranh giới `data/` và JSON không đường dẫn đã sẵn sàng; Phase 6 phải lập kế hoạch tải GDC như job nền dài có tiếp tục (Range, MD5 đã chứng minh), và hoàn thành che danh tính (D-49).
- **Phase 7:** `prepare_manifest` dùng tolerance và `--mpp-tolerance` thuộc Phase 7 D-05; chưa có số patch/slide thật (mục `patches_per_slide` hoãn lại).
- **Phase 8:** hai encoder nạp offline với đầu ra 768 chiều; dùng fp16; nếu cần dự phòng thì fp32 (bf16 không đạt 0.999); Phase 8 tự ghi golden.
- **Phase 11-12:** pin bge-m3 theo digest; truy vấn warm p50 205.649 ms (ngoài khoảng kế hoạch 50-150 ms); chi phí lập chỉ mục khoảng 0.924 s mỗi đoạn trên CPU, nên lập chỉ mục là bước offline; qdrant `:memory:` đủ cho 2000-5000 điểm.
- **Phase 13:** pin `qwen2.5:7b-instruct-q4_K_M` theo digest đã đo (D2 giữ, rủi ro swap mở); client phải đếm và cắt token (cắt im lặng); không dựa vào đầu ra giống hệt nhau; cold load 24.303 s ngoài khoảng kế hoạch.
- **Phase 14-15:** WeasyPrint 70 với phông Noto nhúng và `URLFetcher(allowed_protocols=['data'])` trong tiến trình con không có torch.
- **Phase 16:** hiệu AUROC phát hiện được ở công suất 80 % là khoảng 0.064-0.073 (kế hoạch 0.04); khoảng tin cậy tập test rộng hơn kế hoạch (11.77-14.31 pp).
