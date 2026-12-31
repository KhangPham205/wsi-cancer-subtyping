# Phase 19–20 — Kế hoạch thực hiện (bản dùng để bắt đầu)

> **Đây là tài liệu chính để làm việc.** Hai file trước là bối cảnh:
> `.planning/PHASES-19-20.vi.md` (phạm vi, các điểm đã sửa trong bản phân tích GeoPatho-MambaMIL, ngoài phạm vi) và
> `.planning/PHASES-19-20-SPLIT.vi.md` (lịch sử các quyết định chia việc). Nếu hai file đó mâu thuẫn với file này, **file này thắng**.
> **Ngày:** 2026-11-03. **Trạng thái:** kế hoạch làm việc, chưa đưa vào `ROADMAP.md`. Khi bắt đầu chính thức, mỗi phase vẫn đi
> qua GSD (discuss → CONTEXT → PLAN). File này là đầu vào cho bước discuss.
> **Người thực hiện:** HungPham-VNU (Hung) và thành viên 3 (TV3). **Hỗ trợ:** thành viên 2 (TV2, chủ repo, người giữ cohort
> và held-out), không thực hiện phase.

---

## 0. Các quyết định đã chốt

| # | Quyết định | Ngày |
|---|---|---|
| Q1 | Phase 19 = encoder bệnh học (Phikon-v2, thêm UNI nếu có quyền) + phần nền chung. Phase 20 = TransMIL (TV3) song song MambaMIL (Hung), rồi so sánh chung | 2026-11-01 |
| Q2 | Hai mô hình chỉ khác nhau ở **khối trộn ngữ cảnh (mixer)**; phần chiếu, head attention theo lớp, loss và quy trình train là chung (`ContextMIL`) | 2026-11-01 |
| Q3 | **Kaggle (GPU T4 x2) là máy chạy chính thức** cho trích đặc trưng và mọi run CV. Máy local dùng để viết code, chạy test, chạy app | 2026-11-03 |
| Q4 | Không copy slide từ TV2. Kaggle tải **120 slide train/val** trực tiếp từ GDC. **Slide test không bao giờ lên Kaggle** | 2026-11-03 |
| Q5 | Repo private thuộc TV2 → code lên Kaggle bằng **git bundle** làm dataset private, không có credential nào trên Kaggle (§6.2) | 2026-11-03 |
| Q6 | Hung có tài khoản Kaggle đã xác minh số điện thoại | 2026-11-03 |

**Số ADR:** ADR-63..73 đã được Phase 17–18 dùng. ADR-74 (contract 19-S1) đã được chấp nhận trong `docs/DECISIONS.md` ngày 2026-11-15; Phase 19–20 còn giữ chỗ **ADR-75..78**, đánh số theo thứ tự sẽ viết vì `test_adr_numbers_unique_and_contiguous` không cho phép khoảng trống: ADR-75 pre-registration, sau đó thêm kết quả Phase 20 (19-S3, 20C-04) · ADR-76 encoder bệnh học, giấy phép, Kaggle, quyền riêng tư (19-06) · ADR-77 TransMIL · ADR-78 MambaMIL (20C-04). Chủ sở hữu từng số được ghi trong `ADR_OWNERS` của `src/backend/tests/test_docs_consistency.py`.

**Các đề xuất chờ hai người ký ở 19-S3** (mặc định nếu không ai phản đối):
- TransMIL đặt patch theo tọa độ thật làm biến thể chính T1, lưới vuông gốc làm `T1-orig`.
- Mixer ≤ 1.0 M tham số, tổng ≤ 1.5 M.
- Chỉ tune lr trên {1e-4, 5e-4} theo luật hòa 0.005 của Phase 7; refit theo protocol v3.
- Held-out lần 2 chỉ mở có điều kiện (§8).

---

## 1. Mục tiêu

**Câu hỏi nghiên cứu** (mọi câu đều trả lời bằng CV 5×3 trên các fold đóng băng `cv_split_v1.json`):
1. Encoder bệnh học có tốt hơn encoder ImageNet (V4, CV ROC-AUC 0.824) không?
2. Khi đã có encoder bệnh học, trộn ngữ cảnh không gian bằng **TransMIL** hay **MambaMIL** có tốt hơn ABMIL (patch độc lập) không?
3. TransMIL hay MambaMIL, cái nào tốt hơn, hoặc nếu hòa thì cái nào rẻ hơn và dễ giải thích hơn?

```
                      ABMIL                 TransMIL (TV3)     MambaMIL (Hung)
E0 ImageNet (V4)      V4 (đã có, Phase 9)    phụ                phụ
E1 Phikon-v2          P1, P1-cls             T1, T1-orig        M1 (+ ablation)
E2 UNI (nếu có)       P2                     phụ                phụ
```

Các ô "phụ" chỉ chạy nếu còn quota, và chỉ mang tính mô tả.

**Sản phẩm cuối:**
- Encoder spec mới, cache đặc trưng PFM cho phần train/val.
- Kiến trúc `context_mil` với 3 mixer: `identity`, `transmil`, `mamba`.
- Checkpoint contract 1.2 (đã thống nhất trong 19-S1; V0–V5 hiện hữu giữ format 1.1).
- Bảng so sánh chung.
- Heatmap theo lớp trên UI.
- Báo cáo `docs/phase19-report.md` và `docs/phase20-report.md`.
- ADR-74..78.

---

## 2. Vai trò

| Người | Phase 19 | Phase 20 | Ghi chú |
|---|---|---|---|
| **Hung** | Môi trường Kaggle, notebook trích đặc trưng, encoder spec, chạy trích, truyền tọa độ trong code | **MambaMIL** (20B) | Phase 19 nặng phía hạ tầng và dữ liệu |
| **TV3** | `ContextMIL` + head + bộ test contract, notebook CV mẫu, baseline P1/P1-cls | **TransMIL** (20A) | Phase 19 nặng phía model và CV |
| **Cả hai** | Ký contract (19-S1), ký pre-registration (19-S3) | So sánh, UI, báo cáo (20C) | — |
| **TV2** (hỗ trợ) | Bàn giao một lần (G0-02), đồng ý đưa code lên Kaggle, review PR sửa trainer/predictor | Chạy held-out lần 2 trên máy họ, **chỉ khi** điều kiện §8 thỏa | Không thực hiện phase |

---

## 3. Pipeline

### 3.1 Hạ tầng: code và dữ liệu đi đâu

```mermaid
flowchart LR
    subgraph L["Máy local (Hung, TV3)"]
        C["Viết code + test<br/>(fixture tổng hợp)"]
        B["git bundle &lt;sha&gt;"]
        REG["Registry + model card<br/>+ UI + screenshot"]
    end
    subgraph G["GitHub (private, TV2)"]
        DEV["branch dev / phase19-* / phase20-*"]
    end
    subgraph T2["Máy TV2"]
        META["split, task data, manifest Phase 7,<br/>V0–V5, kết quả CV Phase 9"]
        TEST["30 slide test + eval_locks<br/>(KHÔNG rời máy này)"]
    end
    subgraph K["Kaggle (private)"]
        DSC["dataset wsi-code<br/>(version = sha)"]
        DSM["dataset wsi-cohort-meta"]
        GDC["GDC API"]
        NBX["Notebook TRÍCH<br/>(K-04)"]
        DSF["dataset wsi-feat-phikon2-dev"]
        NBT["Notebook CV<br/>(K-05)"]
        OUT["output: fold, checkpoint,<br/>run manifest"]
    end
    C --> DEV --> B --> DSC
    META -->|"bàn giao 1 lần"| DSM
    DSC --> NBX
    DSM --> NBX
    GDC -->|"120 slide train/val"| NBX
    NBX --> DSF
    DSC --> NBT
    DSM --> NBT
    DSF --> NBT
    NBT --> OUT -->|"tải về + kiểm sha256"| REG
```

### 3.2 Dữ liệu trên Kaggle: luồng từng slide (notebook trích, K-04)

```mermaid
flowchart LR
    A["Danh sách slide dev<br/>(chưa xong)"] --> B["Tải 1 slide từ GDC<br/>download.py --only"]
    B --> C["Kiểm MD5"]
    C --> D["Lưới patch Phase 7<br/>(--extractions-in, chỉ đọc)"]
    D --> E["Phikon-v2 fp16<br/>2 GPU song song"]
    E --> F["Ghi cache + đánh dấu xong"]
    F --> G["XÓA slide"]
    G --> A
    F -->|"gần hết 12 giờ"| H["Lưu version dataset<br/>wsi-feat-phikon2-dev"]
```

Phải xóa slide ngay sau khi trích vì Kaggle chỉ lưu 20 GB. Lưới patch được ghim theo Phase 7 nên trùng với lưới TV2 đã dùng, không cần tạo lại rồi đối chiếu.

### 3.3 Model: `ContextMIL`

```mermaid
flowchart LR
    F["Đặc trưng PFM [N,1024]"] --> P["CHUNG: chiếu 256-d<br/>(+ mã vị trí, tùy biến thể)"]
    XY["Tọa độ → ô lưới"] --> P
    XY --> X
    P --> X{"mixer"}
    X -->|"identity"| H
    X -->|"transmil (TV3)"| H
    X -->|"mamba (Hung)"| H
    H["CHUNG: head attention theo lớp<br/>a_LUAD, a_LUSC → z_c → Linear_c"] --> O["logits [2]<br/>attention [N,2]<br/>contribution [N,2], Σ = logit"]
```

### 3.4 Thí nghiệm: một mô hình đi từ code đến UI

```mermaid
flowchart LR
    A["Qua test contract chung<br/>(local)"] --> B["git bundle → Kaggle"]
    B --> C["Pilot lr {1e-4, 5e-4}<br/>repeat 0"]
    C --> D["CV 5×3 với lr đã chọn<br/>(--resume nhiều phiên)"]
    D --> E["Analyze: AUC, CI hiệu chỉnh,<br/>so cặp với V4 / P1-cls"]
    E --> F["Refit (E cố định, protocol v3)<br/>+ temperature scaling"]
    F --> G["Tải về local, kiểm sha256"]
    G --> H["Đăng ký registry + model card<br/>(evaluated = chưa)"]
    H --> I["UI heatmap theo lớp"]
```

---

## 4. Danh sách công việc

Ký hiệu: **G0** = điều kiện tiên quyết, **K** = Kaggle, **19-/20-** = phase. "Xong khi" là tiêu chí nghiệm thu.

### 4.1 Giai đoạn 0: điều kiện tiên quyết (tuần 1)

| ID | Việc | Người | Đầu vào → đầu ra | Xong khi |
|---|---|---|---|---|
| G0-01 | Xin TV2 đồng ý (a) đưa code của repo private lên Kaggle dưới dạng dataset private; (b) bàn giao G0-02; (c) review PR sửa trainer/predictor | Hung | → câu trả lời bằng văn bản (chat hoặc issue) | TV2 đồng ý cả 3 |
| G0-02 | **TV2 bàn giao** (rsync hoặc ổ cứng, không qua đám mây công khai): `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`; các file trong `data/` mà `experiments/configs/tcga_nsclc_luad_lusc.yaml` trỏ tới (manifest dataset, nhãn, freeze, QC); **manifest/extraction registry Phase 7 của 120 slide dev**; `data/models/checkpoints/<V0..V5>`; thư mục run Phase 9 (`variants/*/cv`, `stats/`); kết quả suy luận V4 đã lưu cho 2 slide train (để kiểm tra tương đương). **Không có slide và không có gì về test.** | TV2 → Hung | → thư mục bàn giao + `SHA256SUMS` | sha256 khớp ở máy Hung |
| G0-03 | TV3 tạo tài khoản Kaggle **đã xác minh số điện thoại**; Hung share các dataset private cho TV3 | TV3, Hung | → 2 tài khoản | TV3 mở được dataset `wsi-code` |
| G0-04 | Môi trường local của TV3 (venv `--without-pip` + wheel `openslide-bin` nếu không có sudo); chạy suite `src/ai` | TV3 | → số pass/skip | Suite xanh như baseline trong STATE (các test cần dữ liệu thật được phép skip) |
| G0-05 | Tạo branch `phase19-shared` từ `dev`; **giữ chỗ ADR-74..78** sau khi kiểm tra `origin/dev` (ADR mới nhất hiện tại là ADR-73; Phase 17 dùng ADR-63..70, Phase 18 dùng ADR-71..73) | Hung | → branch + ghi chú trong `docs/DECISIONS.md` | Push được, TV3 checkout được |
| G0-06 | Đọc LICENSE.pdf của Phikon-v2, ghi `license_id`. Mỗi người tự xin quyền UNI bằng **email tổ chức** (tùy chọn) | Hung (Phikon), cả hai (UNI) | → ghi chú giấy phép | Có `license_id` cho Phikon-v2 |

#### G0-06 — Ghi chú giấy phép Phikon-v2 (Hung, 2026-11-09)

| Mục | Giá trị |
|---|---|
| Model | `owkin/phikon-v2` trên Hugging Face, revision `2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd` (sửa lần cuối 2026-01-19), **không gated** |
| Trọng số | `model.safetensors`, 1 213 455 560 byte, sha256 `261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569` (Xet etag; kiểm lại sau khi tải) |
| Giấy phép | "Owkin non-commercial licence" (`LICENSE.pdf` trong repo model, 14 trang, sha256 `8a9b8325b19305ed8438d04ae76de08e8d072ad03c32982764c73ab7c1237739`); tag HF `license:other` |
| `license_id` đề xuất | `owkin-phikon-v2-nc`, `license_requires_acceptance=True` (cổng `--accept-license owkin-phikon-v2-nc`, giống ConvNeXtV2) |
| Kiến trúc / tiền xử lý | `Dinov2Model` ViT-L/16, 24 lớp, 16 head, 1024-d (token CLS); `BitImageProcessor`: resize cạnh ngắn 224 (bicubic) + center crop 224, mean/std ImageNet `[0.485, 0.456, 0.406]` / `[0.229, 0.224, 0.225]` |

**Chấp nhận giấy phép:** HungPham-VNU chấp nhận điều khoản Owkin non-commercial cho dự án này ngày 2026-11-10 (câu trả lời: "Yes, I accept"); ghi kèm trong kết quả mọi notebook tải Phikon-v2. Trọng số chỉ nằm trong scratch, không lưu vào output hay dataset.

Điều khoản chính (đọc từ LICENSE.pdf):
- Chỉ dùng cho **nghiên cứu phi thương mại bởi tổ chức phi lợi nhuận**; không dùng cho mục đích thương mại, nghiên cứu theo hợp đồng, hay đơn xin bằng sáng chế.
- **ShareAlike:** Derivative Work và "Results" (mọi kết quả từ việc dùng model) khi chia sẻ phải mang cùng điều khoản phi thương mại. Vì vậy cache đặc trưng Phikon-v2, checkpoint P/T/M và số liệu báo cáo đều mang hạn chế này (tương tự cách CC-BY-NC của ConvNeXtV2 lan sang V1/V3/V4/V5).
- Khi chia sẻ chính model phải giữ ghi công, link giấy phép và ghi rõ có sửa đổi hay không. Kế hoạch không chia sẻ trọng số (notebook tự tải từ HF), nên chỉ cần ghi công trong báo cáo và model card.
- Owkin có thể sửa hoặc chấm dứt giấy phép bất cứ lúc nào, nên ghi lại revision và sha256 ở trên.

**Lưu ý nghiên cứu (cần đưa vào ADR-76 và báo cáo):** Phikon-v2 được pre-train tự giám sát (không dùng nhãn) trên PANCAN-XL, gồm **29 502 WSI của TCGA**. Cohort TCGA-NSCLC của dự án, kể cả 30 slide test, nhiều khả năng nằm trong dữ liệu pre-train. So sánh "P1 vs V4" vì vậy phải ghi rõ giới hạn này (rò rỉ không có nhãn ở mức pre-train); UNI (pre-train trên Mass-100K, không có TCGA) là đối chứng tốt hơn nếu xin được quyền.

### 4.2 Kaggle (tuần 1–2)

| ID | Việc | Người | Xong khi |
|---|---|---|---|
| K-01 | **Notebook môi trường:** giải nén git bundle → `pip install -e src/ai[ml]` + `openslide-bin`; đặt `WSI_REPO_ROOT`, `WSI_DATA_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_ENCODER_WEIGHTS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` trỏ vào `/kaggle/working` hoặc scratch; **pin image**; chạy test `src/ai`; ghi torch/CUDA/driver/GPU vào `env.json` | Hung | Suite chạy trên Kaggle, có `env.json`, image đã pin |
| K-02 | **Spike dữ liệu:** tải 2–3 slide dev (`download.py fetch --only …`), đo MB/s, dung lượng scratch, patch/s của Phikon-v2 fp16 trên 1 và 2 GPU, kiểm tra `prepare_features.py --min-free-gb` hợp với scratch | Hung | Có bảng số đo + ước tính giờ quota cho 120 slide |
| K-03a | Spike `mamba_ssm` / `causal-conv1d` trên T4 (sm_75) với torch của image; nếu không cài được thì chạy scan thuần PyTorch trên bag lớn nhất | Hung | Biết dùng kernel nào, VRAM và thời gian trên bag lớn nhất |
| K-03b | Spike Nyström attention (thư viện `nystrom-attention` hoặc tự viết) trên bag lớn nhất | TV3 | VRAM và thời gian trên bag lớn nhất |
| K-04 | **Notebook trích đặc trưng có resume** (luồng ở §3.2), dùng `prepare_features.py --encoder-id phikon_v2 --partition dev --extractions-in … --split-file …`; cuối cùng chạy `--verify-only` | Hung | 120/120, `--verify-only` exit 0 (N/N) |
| K-05 | **Notebook CV mẫu** chung cho các mô hình mới: đổi config đã đăng ký; `run_cv.py --preflight` → `--repeats 0 --folds 0` → `--resume <RUN>`; mỗi phiên lưu output; ghi `commit_sha`, image, `gpu_name`, sha256 dataset cache vào run manifest. `run_ablation.py` chỉ nhận V0–V6 của Phase 9; `run_cv.py` chạy fold tuần tự dưới một GPU lease nên dùng 1 GPU | TV3 | Một run synthetic chạy hết qua 2 phiên liên tiếp nhờ `--resume` (notebook đã chuẩn bị; chờ chạy hai phiên Kaggle) |
| K-06 | **Kế hoạch quota** (bảng giờ mỗi tuần cho từng người, lập từ số đo K-02 và K-03) | Hung + TV3 | Bảng quota nằm trong file này (§7) |

#### K-01 — Kết quả (Hung, 2026-11-09, notebook `experiments/kaggle/k01_env/k01_env.ipynb`, version 4 của `honolulu0630/wsi-k01-env`)

| Mục | Giá trị |
|---|---|
| Code | bundle `e29c3a7`, clone sạch |
| Image Kaggle | `gcr.io/kaggle-gpu-images/python@sha256:de153e6d303881930c51286216393d56f56b26458d0661350305a1e8144eea01` (ghi trong `env.json`); **cần bấm Pin to original environment trong Settings của notebook** |
| Runtime | Python 3.13.16, torch 2.11.0+cu130 của Kaggle (pip không cài lại, chỉ thêm `wsi-ai`), timm 1.0.30, OpenSlide 4.0.1, numpy 2.1.3 |
| Phần cứng | 2 × Tesla T4 14 911 MiB, driver 580.178.04, 4 CPU, 31 GB RAM; trống: `/kaggle/working` 19.5 GB, `/tmp` 967 GB |
| Đường dẫn input | `/kaggle/input/datasets/honolulu0630/<slug>/…` (notebook tìm bằng glob, không hard-code) |
| Toàn vẹn | 526/526 file của gói G0-02 khớp sha256 |
| Suite `src/ai` | 5365 test: 5301 passed, 52 skipped, 12 failed, 0 unexpected, 716 s. 12 lỗi đều là thiếu môi trường đã biết: extra `[report]` (4) và `[rag]` (4) không cài, corpus RAG bị git-ignore (3), Kaggle import sẵn module lúc khởi động (1) |
| Quét định danh | không có id thật trong output; 5 chuỗi giống id là fixture tổng hợp có trong test đã commit |

Hai điều phải nhớ cho mọi notebook sau: (1) Kaggle có gói `tests` thường trong `dist-packages` che mất gói namespace `src/ai/tests` (test dùng `from tests.<module> import`); notebook dời gói đó sang chỗ khác khi chạy test rồi trả lại. Không thêm `src/ai/tests/__init__.py` vì làm hỏng mọi `from conftest import`. (2) Clone code vào `/tmp`, chỉ ghi output nhỏ vào `/kaggle/working` (mọi thứ ở đó được lưu theo version).

**Kích thước bag (120 slide dev, từ manifest Phase 7):** min 663, trung vị 10 302, p90 17 758, **max 28 345** patch; tổng 1 225 601 patch (dùng cho K-02 và K-03).

#### K-02a — Kết quả (Hung, 2026-11-10, notebook `experiments/kaggle/k02a_phikon/k02a_phikon.ipynb`, version 1 của `honolulu0630/wsi-k02a-phikon`)

Patch tổng hợp (không đọc dữ liệu cohort), cùng dạng với pipeline: uint8 256 px → GPU → bicubic 224 (antialias) → mean/std ImageNet → token CLS của `Dinov2Model` dưới `torch.autocast(fp16)` (cache float32 như `wsi_ai.features.extractor`). transformers 5.20.2, SDPA.

| Mục | Giá trị |
|---|---|
| Tải trọng số | 1.21 GB trong 9.8 s (118 MB/s) từ Hugging Face; sha256 trọng số và LICENSE.pdf khớp revision `2ae989a9` |
| Model | ViT-L, 303 351 808 tham số, đặc trưng 1024-d |
| fp16 so với fp32 | cosine min 1.000000 (64 patch), sai khác tuyệt đối tối đa 8.3e-4 → dùng fp16 autocast |
| 1 T4, fp16 | **136 patch/s** ở batch 64 (VRAM 1.7 GB); batch 128–512 không nhanh hơn (112–118 patch/s) |
| 1 T4, fp32 | 31 patch/s |
| 2 T4, fp16 | **240 patch/s** tổng (mỗi GPU một model, một thread) |
| Ước tính 1 225 601 patch dev | **2.5 giờ GPU trên 1 T4, khoảng 1.4 giờ thực trên 2 T4** (chỉ phần encode) |
| Cache đặc trưng | 5.0 GB float32, vừa `/kaggle/working` (trống 20.9 GB); scratch `/tmp` trống 1 037 GB |

Chưa đo (K-02b, cần `summary_v1.json`): tốc độ tải slide từ GDC và tốc độ đọc patch bằng OpenSlide trên 4 CPU, nhiều khả năng mới là nút cổ chai thật. Có thể tăng tốc encode sau (`model.half()`, `channels_last`, `torch.compile`) nếu cần, nhưng con số hiện tại đã đủ cho quota 30 giờ/tuần.

#### K-03a — Kết quả (Hung, 2026-11-10, notebook `experiments/kaggle/k03a_mamba/k03a_mamba.ipynb`, version 2 của `honolulu0630/wsi-k03a-mamba`)

Wheel dựng sẵn của `mamba-ssm`/`causal-conv1d` chỉ tới torch 2.10, Kaggle có torch 2.11, nên phải build từ source. Image có `nvcc` 13.0 (khớp torch cu130). Build từ sdist PyPI (kiểm sha256), sửa `setup.py` để chỉ compile **sm_75**: `causal-conv1d` 1.7.0 mất 364 s, `mamba-ssm` 2.3.2.post1 mất 378 s. `selective_scan_fn` (CUDA) so với `selective_scan_ref` (PyTorch) ở L = 512, fp32: sai khác tối đa 3.4e-4 (trong ngưỡng test của thư viện, atol 2e-3).

Mixer hai chiều (d = 256, d_state 16, d_conv 4, expand 2; quét xuôi + quét trên chuỗi đảo), **875 520 tham số** (dưới ngân sách 1.0 M), trên bag lớn nhất 28 345 patch, 1 T4:

| Đường | fwd+bwd | VRAM đỉnh | suy luận | VRAM |
|---|---|---|---|---|
| `mamba_ssm` CUDA, fp16 | 0.064 s | 531 MiB | 0.013 s | 265 MiB |
| `mamba_ssm` CUDA, fp32 | 0.098 s | 975 MiB | 0.022 s | 450 MiB |
| `mambapy` 1.2.0 (PyTorch thuần, pad lên 32 768) | 0.91 s | 12.7 GB | 0.30 s | 5.5 GB |

**Quyết định đề xuất (Hung):** MambaMIL (20B) dùng **kernel CUDA `mamba_ssm`** build cho sm_75 trên Kaggle; `mambapy` chỉ là phương án dự phòng và cách chạy test trên máy local không có `nvcc` (cần một test so khớp hai đường trên bag nhỏ trong bộ test contract). Để không phải build lại 12 phút mỗi phiên, nên lưu wheel đã build (`pip wheel`) thành dataset private `wsi-wheels-t4` (mã nguồn Apache-2.0 / BSD-3). Mixer chạy full-bag tới 28 345 patch không cần chia chunk.

#### K-03b — Kết quả đo Nyström attention (TV3, 2026-11-15)

TV3 bàn giao `experiments/kaggle/k03b_nystrom/k03b_results.json` từ notebook `experiments/kaggle/k03b_nystrom/k03b_nystrom.ipynb`. SHA-256 của file: `04ca959798d5eecb186164735ac3624a922f09a37a8035f5602a3141e4c8e26f`. JSON qua kiểm tra cấu trúc (8/8 điều kiện `ok`, `complete=true`, 28 345 token) và quét định danh của `assert_committed_json_clean`; đây là **đo tài nguyên trên token tổng hợp**, không phải hiệu năng phân loại. Host ghi Tesla T4 (14 912 MiB), Python 3.13.16, torch 2.11.0+cu130; image ghi trong JSON là `gcr.io/kaggle-gpu-images/python@sha256:de153e6d303881930c51286216393d56f56b26458d0661350305a1e8144eea01`. Thư viện `nystrom-attention` 0.0.14 được pin bằng SHA-256 wheel trong notebook.

| Lớp | Precision | Chế độ | GPU trung vị (s) | VRAM allocated đỉnh (MiB) | VRAM reserved đỉnh (MiB) |
|---:|---|---|---:|---:|---:|
| 1 | fp32 | forward + backward | 0.14027 | 1564.4 | 1942.0 |
| 1 | fp32 | inference | 0.04032 | 1330.2 | 1412.0 |
| 1 | fp16 autocast | forward + backward | 0.07465 | 1398.1 | 1962.0 |
| 1 | fp16 autocast | inference | 0.02233 | 1038.7 | 1256.0 |
| 2 | fp32 | forward + backward | 0.27950 | 2489.5 | 2860.0 |
| 2 | fp32 | inference | 0.07913 | 1358.9 | 1636.0 |
| 2 | fp16 autocast | forward + backward | 0.14908 | 2336.5 | 2900.0 |
| 2 | fp16 autocast | inference | 0.04630 | 1067.4 | 1258.0 |

**Kết luận K-03b:** Đạt tiêu chí đo VRAM và thời gian trên bag dev lớn nhất, 1 T4, với 1/2 lớp và hai precision. Mỗi hàng có 1 warmup và 3 mẫu đo; bảng chỉ là attention block, chưa gồm projection, PPEG, class head, optimizer hay data loading nên không thay thế đo toàn mô hình T1 ở 20A-02. **Version notebook Kaggle:** chưa có trong JSON, chưa xác minh. **Pin to original environment:** JSON ghi image digest nhưng không ghi thao tác pin trong Settings; trạng thái pin chưa xác minh. Hai metadata này cần bổ sung khi có link/version notebook; không suy ra từ digest.

### 4.3 Phase 19: phần nền chung (tuần 2–3)

| ID | Việc | Người | Xong khi |
|---|---|---|---|
| 19-03 | `EncoderSpec` cho `phikon_v2` (và `uni_v1`): 224 px, mean/std theo model card, 1024-d, `pretraining_domain="pathology"`, `license_id`, sha256, cổng `--accept-license`; với UNI thêm test bảo đảm trọng số không bao giờ được copy ra ngoài thư mục encoder | Hung | Test I+S xanh; tải được trên Kaggle |
| 19-04 | **Chạy K-04 thật** cho 120 slide dev | Hung | Dataset `wsi-feat-phikon2-dev` có version cuối + `--verify-only` N/N + sha256 |
| **19-S1** | **Contract (ADR-74):** `forward(bag, instance_chunk_size=None, *, coords=None, …)`; `ABMILOutput.attention [N]` là map lớp dự đoán, `class_attention [N,C]` là map theo lớp, có cờ `supports_exact_contribution`; checkpoint **1.2** (`requires_coords`, `coord_unit="grid"`, `ordering`); tọa độ level-0 đổi thành ô lưới nguyên theo stride trong patch manifest; mixer ngữ cảnh chạy full-bag tới `max_full_bag` (mặc định 32 768), quá thì lỗi rõ ràng; ABMIL/V0/V4 nhận và bỏ qua `coords`, output giữ nguyên | **Cả hai ký** | ADR được merge vào `phase19-shared` |
| 19-S2a | **Truyền coords** qua `training/bag_dataset.py`, `trainer.train_mil` / `evaluate_bags` (hiện gọi `model(bag)` ở dòng 237/335), `inference/predictor.py`, `batch_predict.py`, `pipeline.py`; **kiểm tra hồi quy**: V0/V4 load được, kết quả không đổi; trên Kaggle chạy lại V4 trên 2 slide của G0-02 (cần trích ConvNeXtV2/Swin cho đúng 2 slide đó) và so với kết quả TV2 | Hung (PR, TV2 review) | Test xanh + tương đương 2/2 slide |
| 19-S2b | `models/context_mil.py`: phần chiếu chung, `ClassSpecificGatedAttention`, registry mixer, mixer `identity`; đăng ký **một** kiến trúc `context_mil` trong `factory.py` + `SUPPORTED_ARCHITECTURES`; **bộ test contract chung** `tests/test_context_mil_contract.py`, chạy với mọi mixer có trong registry: (1) tổng contribution bằng logit, sai số < 1e-5; (2) shuffle input + coords cho cùng output; (3) chạy deterministic với seed; (4) API không import torch; (5) save/load checkpoint 1.2; (6) báo số tham số; fixture tổng hợp có tọa độ | TV3 | Test xanh với `identity` |
| 19-05 | Baseline: **P1** = ABMIL(Phikon-v2), **P1-cls** = `context_mil`+`identity`, (**P2** nếu có UNI): pilot lr → CV 5×3 → analyze → refit → calibration | TV3 | Kết quả fold + so cặp với V4 (dùng kết quả Phase 9 từ G0-02) |
| **19-S3** | **Pre-registration (ADR-75, phần luật):** các luật ở §5; các biến thể T1, `T1-orig`, M1 và ablation của M; 4 so sánh chính + Holm; luật chọn ứng viên; điều kiện held-out §8. Thêm P1/P1-cls/P2 vì "P1 vs V4" nằm trong 4 so sánh chính. **Commit trước pilot/CV có nhãn đầu tiên của mọi biến thể mới (P, T, M)**; sửa 2026-11-04, bản trước chỉ chặn T/M | **Cả hai ký** | Commit nằm trên `dev`, có tên cả hai |
| 19-06 | `docs/phase19-report.md` + ADR-76 (PFM, giấy phép, Kaggle là hạ tầng ngoài, quyền riêng tư) + cập nhật ARCHITECTURE/TODO/AGENTS (số test) | Hung (ADR-76), TV3 (báo cáo) | Merge vào `dev` |

### 4.4 Phase 20: làm song song (tuần 3–6)

**20A — TransMIL (TV3)**, branch `phase20a-transmil`, file `models/mixers/transmil.py`

| ID | Việc | Xong khi |
|---|---|---|
| 20A-01 | Mixer TransMIL: 2 lớp Nyström (8 head, 256 landmark, d = 256) + PPEG. **T1**: PPEG trên lưới thật (đặt token vào ô (hàng, cột), ô trống = 0, conv depthwise 7/5/3, lấy token lại). **`T1-orig`**: lưới vuông √N giống bài gốc + CLS token (heatmap xấp xỉ, gắn nhãn) | Qua bộ test contract chung (T1); `T1-orig` có cờ `supports_exact_contribution=False` |
| 20A-02 | Chạy 1–2 fold trên Kaggle để kiểm tra VRAM và thời gian, chưa đưa vào bảng | Có số đo |
| 20A-03 | CV chính thức T1, `T1-orig` (sau 19-S3) | Kết quả fold đầy đủ |

**20B — MambaMIL (Hung)**, branch `phase20b-mamba`, file `models/hilbert.py` + `models/mixers/mamba.py`

| ID | Việc | Xong khi |
|---|---|---|
| 20B-01 | `hilbert.py`: chỉ số Hilbert trên ô lưới, có test tính lân cận (patch gần nhau trên slide thì gần nhau trong chuỗi) | Test xanh |
| 20B-02 | Mixer Mamba: sắp theo Hilbert → Bi-Mamba (d = 256, d_state 16, expand 2, quét xuôi + ngược, residual + LN) → trả về thứ tự gốc | Qua bộ test contract chung |
| 20B-03 | Các biến thể ablation đã pre-register: M1 (hai chiều, không mã vị trí), M1-uni (một chiều), M1-pe (+ mã vị trí 2D theo ô lưới, số band nhỏ) | Cả 3 qua test contract |
| 20B-04 | Chạy 1–2 fold trên Kaggle để kiểm tra, rồi CV chính thức (sau 19-S3) | Kết quả fold đầy đủ |

**20C — Ghép kết quả (cả hai)**, branch `phase20c-compare`

| ID | Việc | Người | Xong khi |
|---|---|---|---|
| 20C-01 | `experiments/compare_context_mil.py`: một bảng cho mọi ô, CI đã hiệu chỉnh, kiểm định cặp Nadeau–Bengio, Holm trên 4 so sánh chính, wording lấy từ `wsi_ai.evaluation.wording`; thêm cột tham số, VRAM, giây/epoch, giây/slide khi suy luận, giải thích chính xác hay xấp xỉ | TV3 | Bảng sinh từ đúng các output đã tải về |
| 20C-02 | Refit + calibration cho ứng viên theo luật; tải về; đăng ký vào registry local; model card (`evaluated` = chưa) | Hung | Registry load được, card hiện trên UI |
| 20C-03 | UI: nút chọn heatmap LUAD / LUSC / lớp dự đoán; gallery top-k theo lớp; câu chữ EN/VI "đóng góp của token đã mang ngữ cảnh lân cận"; Playwright + screenshot để user duyệt (không giả mạo review VI) | Hung (backend) + TV3 (frontend) | User duyệt screenshot |
| 20C-04 | `docs/phase20-report.md` (kết quả âm cũng là kết quả) + ADR-77 (TransMIL), ADR-78 (Mamba), ADR-75 (kết quả) | Cả hai | Merge vào `dev` |
| 20C-05 | (**Có điều kiện, §8**) gửi checkpoint ứng viên cho TV2 để chạy held-out lần 2 trên máy họ | TV2 | Chỉ khi điều kiện thỏa |

---

## 5. Luật công bằng (nội dung của pre-registration 19-S3)

| Hạng mục | Luật |
|---|---|
| Dữ liệu | Cùng version dataset `wsi-feat-phikon2-dev` (sha256), cùng `cv_split_v1.json`, cùng seed, cùng class weighting, cùng calibration |
| Môi trường | Cùng image Kaggle đã pin, cùng loại GPU (T4). Run manifest ghi `commit_sha`, image, `gpu_name` |
| Bag | Suy luận dùng cả bag. Nếu train phải lấy mẫu con vì VRAM thì mọi mô hình dùng cùng một chính sách, cùng N |
| Tham số | Mixer ≤ 1.0 M, tổng ≤ 1.5 M; báo cáo số thực tế |
| Kiến trúc | Cố định trước, không tune (xem 20A-01, 20B-02); dropout 0.25 |
| Tune | Chỉ tune lr trên {1e-4, 5e-4}, pilot ở repeat 0, nếu độ chênh tuyệt đối ≤ 0.005 AUC thì chọn lr thấp hơn (đúng biên bao gồm của `select_learning_rate` Phase 7); đề xuất dùng một lr chung chọn từ P1-cls, chờ cả hai ký 19-S3 |
| Train | Cùng optimizer; CV dùng early stopping như Phase 7/9; refit dùng E = lower median best-epoch (protocol v3, ADR-38) |
| So sánh chính | (1) P1 vs V4 · (2) T1 vs P1-cls · (3) M1 vs P1-cls · (4) T1 vs M1; hiệu chỉnh Holm trên 4 phép |
| Chọn ứng viên | Thắng P1-cls khi hiệu số dương, p đã hiệu chỉnh Holm < 0.05 **và** CI hiệu chỉnh 95 % nằm hoàn toàn trên 0; nếu cả T1 và M1 cùng thắng thì chọn AUC cao hơn, chênh < 0.005 thì chọn mô hình rẻ hơn (giây/slide); nếu không ai thắng thì ứng viên là P1 chỉ khi P1 thắng V4 theo cùng luật, còn không thì giữ V4 |
| Wording | Không có con số "kỳ vọng"; CI chứa 0 thì viết "no detectable difference at this sample size" |

---

## 6. Vận hành Kaggle

### 6.1 Giới hạn (kiểm tra ngày 2026-11-03)
- GPU: T4 x2 (16 GB mỗi card); 4 CPU, 29 GB RAM.
- Khoảng 30 giờ GPU/tuần mỗi tài khoản. Phiên tối đa 12 giờ, idle 60 phút thì tắt.
- Lưu lại được 20 GB ở `/kaggle/working`.
- Dataset private tổng ≤ 200 GB, ≤ 50 file ở cấp cao nhất. Vì vậy mỗi thư mục được đóng gói thành một `.tar`.
- Kaggle có thể thay đổi các giới hạn này, cần kiểm tra lại khi bắt đầu mỗi tuần.

### 6.2 Đưa code lên: git bundle (không phải `git archive`)

`run_ablation.py` và `cv_common.py` **từ chối config không được git theo dõi hoặc đã bị sửa** (`git_tracked_and_clean`).
`git archive` không có `.git`, nên CV sẽ bị từ chối. Vì vậy dùng **bundle**, gói này có lịch sử git (khoảng 33 MB):

```bash
# máy local, sau khi commit
SHA=$(git rev-parse --short HEAD)
git bundle create wsi-code-$SHA.bundle HEAD
kaggle datasets version -p <thư mục chứa bundle> -m "$SHA"   # dataset private wsi-code
```

```python
# cell đầu tiên của mọi notebook
import subprocess, glob
b = glob.glob("/kaggle/input/wsi-code/*.bundle")[0]
subprocess.run(["git", "clone", "-q", b, "/kaggle/working/code"], check=True)
sha = subprocess.check_output(["git", "-C", "/kaggle/working/code", "rev-parse", "HEAD"], text=True).strip()
print("code sha:", sha)  # ghi vào run manifest
```

### 6.3 Các dataset private

| Dataset | Nội dung | Ai tạo |
|---|---|---|
| `wsi-code` | git bundle, mỗi version là một commit sha | Người đẩy commit chạy chính thức |
| `wsi-cohort-meta` | bàn giao G0-02 (chỉ phần dev) + `dev_file_ids.txt` | Hung |
| `wsi-models-v1` | V0–V5 checkpoint + kết quả CV Phase 9 | Hung |
| `wsi-feat-phikon2-dev` | cache Phikon-v2 + manifest của 120 slide dev | Hung (K-04) |
| `wsi-runs-<variant>` | output CV/refit của từng biến thể | Người chạy biến thể đó |

**Trạng thái 2026-11-09:** cả 3 dataset đầu đã được Hung tạo, **private** (truy cập ẩn danh trả 404), kiểm bằng Kaggle CLI: `honolulu0630/wsi-code` (bundle `wsi-code-e29c3a7.bundle`, sha256 `3b087502…`, refs `HEAD` + `phase19-shared` @ `e29c3a7`), `honolulu0630/wsi-cohort-meta`, `honolulu0630/wsi-models-v1`; 526/526 file của gói G0-02 có mặt, đúng kích thước. **Kaggle tự giải nén các `.tar`** thành thư mục mang tên tar, nên đường dẫn trong notebook là: `/kaggle/input/wsi-cohort-meta/cohort-meta/data/{raw,splits,processed}/…`, `/kaggle/input/wsi-models-v1/checkpoints-v0-v5/data/models/checkpoints/…`, `/kaggle/input/wsi-models-v1/phase9-ablation-run/experiments/runs/…` (chỉ đọc). `SHA256SUMS.txt` ở cấp cao nhất của hai dataset này ghi sha của file tar gốc nên không còn dùng được; kiểm toàn vẹn bằng `handoff-SHA256SUMS.txt` (bỏ dòng `./README.md`) với tiền tố thư mục tar ở trên. Đã share cho TV3 (`dinhtri950`, quyền Reader) ngày 2026-11-10 qua Kaggle CLI; cả 3 dataset vẫn private (ẩn danh trả 404). G0-03 còn chờ TV3 mở được `wsi-code`.

**Trạng thái 2026-11-20:** `honolulu0630/wsi-feat-phikon2-dev` **version 1**, private (ẩn danh trả 404): đặc trưng Phikon-v2 của 120 slide dev + thư mục `k04/` (bản ghi 120/120, map extraction, registry re-host, `k04_manifest.json`). `--verify-only` exit 0, 120/120; quét quyền riêng tư 730 file, 0 định danh. Danh tính bộ cache = version Kaggle + sha256 của `k04/k04_manifest.json` (`0e1c4fe1…5920`); ghi ở `experiments/configs/phase19_dev_pins.yaml`. Code: bundle `wsi-code` @ `f13ea26`. Một sai lệch ghi nhận: slide 110 có 2554 thay vì 2555 patch (`19-05-K04-GRID-DEVIATION.md`). Các dataset tạm `wsi-feat-phikon2-dev-s1/-s2/-s3` chỉ dùng để resume, sẽ xoá.

### 6.4 Quyền riêng tư và giấy phép
- Mọi notebook và dataset để **private**, chỉ share cho Hung và TV3.
- **Không in GDC file id hay barcode ra log** (log notebook được lưu theo version), chỉ in số đếm và `slide_id`, theo quy tắc của repo (ADR-58).
- Không có slide test, đặc trưng test hay id test trên Kaggle. CV runner đã có kiểm tra `test_ids_absent`; đặt thêm `WSI_EVAL_LOCKS_DIR` trỏ tới một thư mục rỗng chỉ đọc để mọi lệnh đánh giá test đều lỗi.
- **Phikon-v2:** notebook tải từ Hugging Face; không đóng gói trọng số vào dataset.
- **UNI:** mỗi người dùng token Hugging Face của chính mình, cất trong Kaggle Secrets; **không bao giờ** đưa trọng số UNI vào dataset; cache đặc trưng UNI giữ private.
- Token và secret chỉ đọc qua `kaggle_secrets`, không dán vào cell.

### 6.5 Tiết kiệm quota
- Chỉ dùng GPU trong phiên batch ("Save & Run All" hoặc `kaggle kernels push`). Phiên tương tác chỉ dùng CPU để debug.
- Debug logic trên máy local bằng fixture tổng hợp trước. Kaggle chỉ để chạy thật.
- Tắt phiên ngay khi xong.

---

## 7. Lịch dự kiến và điểm đồng bộ

Đây là ước tính, sẽ chỉnh sau khi có số đo K-02 và K-03.

| Tuần | Hung | TV3 | Điểm đồng bộ |
|---|---|---|---|
| 1 (03–09/11) | G0-01, G0-02 (nhận), G0-05, G0-06, K-01, K-02 | G0-03, G0-04, đọc code `abmil.py` / `trainer.py`, nháp 19-S1 | **Ký 19-S1** cuối tuần |
| 2 (10–16/11) | 19-03, K-04, **19-04 (trích, chạy nền trên Kaggle)**, 19-S2a, K-03a | 19-S2b, K-05, K-03b | Merge `phase19-shared` → `dev` |
| 3 (17–23/11) | 20B-01, 20B-02 (local) | 20A-01 (local), **ký 19-S3 đầu tuần**, sau đó chạy 19-05 baseline trên Kaggle | **Ký 19-S3** trước mọi pilot/CV có nhãn (kể cả P1/P1-cls) |
| 4–5 (24/11–07/12) | 20B-03, 20B-04 CV trên Kaggle | 20A-02, 20A-03 CV trên Kaggle | Mỗi tuần đối chiếu quota |
| 6 (08–14/12) | 20C-02, 20C-03 (backend) | 20C-01, 20C-03 (frontend) | **20C:** cùng chốt bảng và luật chọn |
| 7 | 20C-04, ADR | 20C-04, báo cáo | User duyệt screenshot; 20C-05 nếu điều kiện thỏa |

**K-06 — dự toán quota sau các run (cập nhật 2026-11-21; TV3 xác nhận mức 30 giờ/account):**

TV3 xác nhận mỗi tài khoản có 30 giờ train GPU T4×2. Số dư thực tế và cách Kaggle trừ quota cần xem trong Kaggle UI. Ta dùng **giờ chạy notebook (wall time)** để lập ngân sách phiên; chưa có ảnh quota trước/sau các run nên không suy ra số dư còn lại từ wall time. [Tài liệu Kaggle về dùng GPU hiệu quả](https://www.kaggle.com/docs/efficient-gpu-usage).

| Run đo được | Cấu hình | GPU time phân bổ | Trạng thái / cách dùng |
|---|---|---:|---|
| T1 resource probe | 2 fold, 2×T4, 0.38 h wall toàn notebook | 0.38 giờ chạy notebook | Resource-only; không phải kết quả mô hình |
| T1 pilot + CV | 2×T4, 0.38 h wall; pilot 627 s, CV stage 572 s | khoảng 0.38 giờ chạy notebook | 19-S3 deviation; dùng để dự toán, phải chạy lại cho confirmatory |
| M1 pilot + CV | 2×T4, 0.29 h wall | khoảng 0.29 giờ chạy notebook | 19-S3 deviation; dùng để dự toán, phải chạy lại cho confirmatory |
| P1-cls LR selector pilot | 2×T4 song song, 0.199 h wall toàn notebook; train 526.3 s | khoảng 0.199 giờ chạy notebook | Signed 19-S3; 5 fold/repeat-0 cho mỗi LR, chọn `1e-4`; chỉ khóa LR, không phải CV estimate cuối |
| P1 + P1-cls full CV | 2×T4 song song, 0.581 h wall toàn notebook; train stage 1 896.6 s | khoảng 0.581 giờ chạy notebook | Signed 19-S3; đủ 15/15 fold mỗi model ở LR `1e-4`; outputs version 1 của `dinhtri950/wsi-phase19-baselines-cv`; manifest SHA-256 `240b4356d80c562ee2cc81097ad71f0d570d040409d32c78743382f92db73964` |

**Dự trù confirmatory (quota 30 giờ/account đã được TV3 xác nhận):**

- T1 đã đo trọn pilot + CV trong khoảng 0.38 giờ chạy notebook; cấp trần **1.5 giờ chạy notebook** cho lượt chạy lại T1, gồm khởi động, tải/đọc cache và dự phòng resume.
- M1 đã chạy trọn pilot + CV trong khoảng 0.29 giờ chạy notebook; cấp trần **1.5 giờ chạy notebook** cho lượt chạy lại M1 cho cùng mức dự phòng.
- P1-cls đã có pilot chọn LR thật và P1/P1-cls đã hoàn thành CV đầy đủ trong khoảng **0.581 giờ chạy notebook** (thêm 0.199 giờ cho pilot). Không cần pilot riêng cho P1/T1/M1.
- Tổng trần ban đầu cho P1, P1-cls, T1, M1 vẫn là **6 giờ chạy notebook GPU**; P1/P1-cls đã dùng thực tế 0.581 giờ CV + 0.199 giờ pilot. Giữ trần **1.5 giờ** cho lượt T1 đã đăng ký lại và **1.5 giờ** cho M1 Hung chạy lại. Refit/calibration hoặc lỗi làm lại có thể cần bổ sung. M-ablation, T1-orig và UNI chưa nằm trong trần này.
- Phân bổ theo người: TV3 đã dùng khoảng **0.780 giờ** cho pilot + P1/P1-cls, giữ tối đa **1.5 giờ** cho T1; Hung giữ **1.5 giờ** cho M1. Phần việc dự kiến nằm trong mức 30 giờ/account đã xác nhận nếu quota chưa dùng cho tác vụ khác; số dư hiện tại và mức trừ thực tế của phiên T4×2 vẫn cần đối chiếu trong Kaggle UI.
- Trước mỗi phiên, kiểm tra quota hiển thị trên Kaggle UI, ghi số dư trước/sau phiên đầu để biết cách T4×2 được trừ, và dừng phiên ngay khi xong. Không bắt đầu nếu số dư không đủ phần dự phòng cần thiết.

Mọi số AUC trong hai run T1/M1 hiện tại vẫn là protocol-deviation estimates; dự toán này chỉ đo tài nguyên. Không dùng kết quả T1/M1 cũ thay cho lượt confirmatory theo 19-S3.

```mermaid
flowchart LR
    G0["G0 + K-01/02"] --> S1["Ký 19-S1"]
    S1 --> S2["19-S2a/b + 19-03"]
    G0 --> X["19-04 trích (Kaggle)"]
    S3 --> B["19-05 baseline"]
    X --> B
    S2 --> S3["Ký 19-S3"]
    S2 --> A1["20A-01 (local)"]
    S2 --> M1["20B-01..03 (local)"]
    S3 --> A3["20A-03 CV"]
    S3 --> M4["20B-04 CV"]
    A1 --> A3
    M1 --> M4
    B --> C["20C"]
    A3 --> C
    M4 --> C
```

**Quy tắc:** trước khi ký 19-S3, **không ai chạy pilot hay CV có nhãn** của bất kỳ biến thể mới nào (P1, P1-cls, P2, T, M). Chỉ được chạy fixture tổng hợp và 1–2 fold để đo VRAM/thời gian, và kết quả đó không được đưa vào bảng.

---

## 8. Held-out (điều kiện cho 20C-05)

Held-out lần 2 **chỉ mở khi** cả hai điều sau đúng:
1. Luật chọn ở §5 cho ra một ứng viên **khác V4**.
2. Nhóm quyết định deploy ứng viên đó thay V4.

Nếu mở:
- TV2 chạy trên máy của họ, với `--new-test-access --reason "<lý do>"`.
- Chỉ đánh giá ứng viên đó cộng V4 làm mốc, trong một lần truy cập.
- Kết quả chỉ mang tính mô tả (ADR-58), nhãn ghi "test accessed 2 time(s)".

Nếu không mở, model card ghi held-out "chưa đánh giá".

---

## 9. Git, branch, PR, ADR

- Branch: `phase19-shared` → merge `dev`; sau đó `phase20a-transmil` (TV3), `phase20b-mamba` (Hung), `phase20c-compare` (cả hai), đều tách từ `dev` sau khi merge `phase19-shared`.
- **Sở hữu file:**
  - TV3: `models/mixers/transmil.py`, notebook CV mẫu, `compare_context_mil.py`.
  - Hung: `models/hilbert.py`, `models/mixers/mamba.py`, notebook trích.
  - File chung (`context_mil.py`, `factory.py`, `checkpoint.py`, `trainer.py`, `bag_dataset.py`, `predictor.py`, `batch_predict.py`) chỉ sửa qua PR có **người kia review**. Phần trainer/predictor thêm TV2 review.
- Sau 19-S2b không ai phải sửa `factory.py` nữa, vì mixer đăng ký qua registry mixer.
- ADR: 74 (contract `context_mil` / checkpoint 1.2), 75 (pre-registration và kết quả), 76 (PFM + Kaggle + giấy phép + quyền riêng tư), 77 (TransMIL), 78 (MambaMIL). Dãy này được giữ chỗ sau ADR-73; kiểm tra `origin/dev` trước khi dùng số.
- Commit message theo kiểu repo đang dùng (`feat(19): …`, `test(20): …`, `docs(19): …`).
- Mọi run chính thức phải dùng một commit đã push lên `dev` hoặc branch phase, và bundle của đúng commit đó.

---

## 10. Checklist ngày đầu tiên

**Hung**
- [x] Gửi TV2 yêu cầu G0-01 và danh sách bàn giao G0-02 (copy bảng ở §4.1). — TV2 đã đóng gói `handoff_tv2_dev_only_20261104` (commit 860e14d), Hung nhận và kiểm sha256: 527/527 khớp `SHA256SUMS.txt`, 120 slide dev (96 train / 24 val, 60 LUAD / 60 LUSC), không có slide, không có gì về test (2026-11-07). Gói giữ ngoài repo vì có GDC id và barcode.
- [x] Tạo `phase19-shared`, giữ chỗ ADR-74..78. — commit 4dcc9f2 (2026-11-09), chưa push.
- [x] Tạo bundle đầu tiên → dataset `wsi-code` (cùng `wsi-cohort-meta`, `wsi-models-v1`, 2026-11-09, private); [x] mở notebook K-01, chạy test `src/ai` (version 4, 2026-11-09); [ ] pin image trong Settings (bấm tay).
- [x] Đọc LICENSE.pdf của Phikon-v2 (ghi chú G0-06 ở §4.1, 2026-11-09); [ ] (tùy chọn) xin quyền UNI bằng email VNU.

**TV3**
- [x] Quyền truy cập dataset private `wsi-code`: TV3 xác nhận mở được ngày 2026-11-15. Quyền vào các dataset private khác và version bundle mới vẫn cần kiểm riêng trước khi chạy notebook tương ứng.
- [ ] Clone repo, dựng venv, chạy suite `src/ai`.
- [ ] Đọc `src/ai/wsi_ai/models/abmil.py`, `dual_path.py`, `training/trainer.py`, `experiments/run_ablation.py` (đầu file).
- [x] 19-S1 (contract ADR-74) — Hung và TV3 đã ký; ADR-74 được chấp nhận trong `docs/DECISIONS.md` ngày 2026-11-15. Bằng chứng D10 vẫn là gate riêng.
- [ ] (Tùy chọn) xin quyền UNI bằng email tổ chức của mình.

---

## 11. Rủi ro và phương án dự phòng

| Rủi ro | Dấu hiệu | Dự phòng |
|---|---|---|
| TV2 không bàn giao được | G0-02 trễ quá tuần 1 | Tải lại metadata cohort bằng `build_selection.py verify` từ các file đã có trong git; nếu thiếu split thì **không được tạo split mới** (split mới làm mất khả năng so sánh với V4), dừng lại và hỏi user |
| Không cài được kernel `mamba_ssm` | K-03a lỗi | Scan thuần PyTorch (16 GB đủ); nếu vẫn quá chậm thì giảm `N_max` khi train (lấy mẫu con, áp dụng cho mọi mô hình theo §5) |
| Trích đặc trưng tốn hơn 1 tuần quota | K-02 cho thấy patch/s thấp | Chia trích cho cả hai tài khoản theo danh sách slide (2 notebook, 2 nửa danh sách), rồi gộp dataset; ghi deviation |
| Kaggle đổi giới hạn hoặc image | Lỗi lạ, quota giảm | Image đã pin; số đo cũ vẫn dùng được; nếu mất GPU thì dừng và báo user |
| Overfit (~120 slide) | Gap train/val lớn, CI rộng | Đã giới hạn tham số; kết quả âm được báo cáo trung thực |
| UNI không được duyệt | Không có email tổ chức | Chỉ dùng Phikon-v2; bỏ ô E2 |
| Lộ dữ liệu hoặc giấy phép | File id trong log, dataset bị public | Checklist §6.4 trước mỗi lần lưu version; review notebook trước khi share |

---

## 12. Còn mở
1. TV2 đồng ý G0-01 (a)(b)(c)?
2. TV3 xác nhận tài khoản Kaggle đã xác minh số điện thoại.
3. Hai người ký các đề xuất mặc định ở §0 (trong 19-S1 và 19-S3).
4. Có đưa Phase 19–20 vào `ROADMAP.md` (milestone v1.1) ngay không, hay chạy theo file này trước?
