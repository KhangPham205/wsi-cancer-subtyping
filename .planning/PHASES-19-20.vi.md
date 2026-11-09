# Phase 19 & Phase 20 — Đề xuất phạm vi công việc (bản nháp, chưa vào ROADMAP)

> **Trạng thái:** ĐỀ XUẤT, viết ngày 2026-10-30, chưa được duyệt. File này chưa phải `ROADMAP.md`,
> chưa có `CONTEXT.md` và chưa có plan. Khi được duyệt, mỗi phase phải đi đủ quy trình GSD
> (discuss → CONTEXT → PLAN) như các Phase 4–18.
> **Nguồn:** bản phân tích "GeoPatho-MambaMIL" (2026-10-30) đối chiếu với code và tài liệu hiện có
> (`src/ai/wsi_ai/models/{abmil,dual_path}.py`, `features/`, `docs/vision-heldout-report.md`,
> ADR-36..42, ADR-58). Các chỗ bản phân tích nói sai hoặc nói quá được sửa ở §1.
> **Giả định về vị trí:** Phase 18 đóng băng bản v1.0 (`docs/v1-report.md`, release-freeze). Vì vậy
> Phase 19–20 thuộc **milestone tiếp theo (v1.1, nghiên cứu mô hình)** và không được làm thay đổi
> các con số v1.0 đã báo cáo. Nếu muốn đưa hai phase này vào v1.0 thì Phase 18 phải chờ chúng xong.
> **Cập nhật 2026-11-03:** kế hoạch làm việc chính thức nằm ở `.planning/PHASES-19-20-PLAN.vi.md`.
> **Cập nhật 2026-11-01:** cách chia việc (TransMIL / MambaMIL / PFM chung) nằm ở
> `.planning/PHASES-19-20-SPLIT.vi.md`. Cấu trúc Phase 20 ở §3 file này được thay bằng 20A/20B/20C trong file đó.

---

## 0. Tóm tắt

| | Phase 19 | Phase 20 |
|---|---|---|
| **Tên** | Pathology Foundation Encoder (PFM) features và MIL trên PFM | Ngữ cảnh không gian và attention theo từng lớp (Hilbert Bi-Mamba MIL) |
| **Câu hỏi khoa học** | Thay encoder ImageNet bằng encoder học trên mô bệnh học có làm CV ROC-AUC tăng hơn V4 (0.824) không? | Khi đã cố định encoder tốt nhất, thêm ngữ cảnh không gian và attention theo lớp có giúp thêm không? |
| **Rủi ro** | Thấp: chỉ đổi encoder, MIL head giữ nguyên | Cao: kiến trúc mới, phụ thuộc CUDA kernel, ~120 slide train |
| **Mức lợi kỳ vọng** | Lớn nhất. Đây là thay đổi có bằng chứng mạnh nhất trong tài liệu SOTA | Không chắc. Cohort nhỏ dễ overfit |
| **Đụng held-out test?** | **Không** | Tùy chọn: một lần truy cập thứ 2 có lý do, chỉ cho **một** ứng viên đã pre-register |
| **Thay đổi contract** | Encoder spec mới, model `in_dim` mới. Contract checkpoint giữ nguyên | Model input có thêm `coords`, nhiều attention map, ngữ nghĩa contribution mới (checkpoint contract 1.3) |

**Thứ tự này có lý do:** ở cỡ mẫu hiện tại, Phase 9 (H1–H3) cho kết quả "no detectable difference at
this sample size". Nếu đổi encoder và kiến trúc trong cùng một lần chạy thì không thể biết phần cải
thiện (nếu có) đến từ đâu. Phase 19 tách riêng biến "encoder", còn Phase 20 tách riêng biến "aggregator".
Đây cũng là nhánh B → C/D trong bản phân tích, chỉ khác là chia thành hai phase có điểm dừng.

---

## 1. Những điểm cần sửa trong bản phân tích GeoPatho-MambaMIL

Các phase bên dưới dựa trên phiên bản đã sửa này, không dựa trên bản gốc.

1. **Giấy phép PFM không "gỡ bỏ rào cản CC-BY-NC".** (đã kiểm tra trên Hugging Face ngày 2026-10-30)
   - `MahmoodLab/UNI` dùng **CC-BY-NC-ND-4.0**, là model *gated*. Muốn tải phải đăng ký bằng **email tổ chức**
     (gmail/hotmail bị từ chối), không được phân phối lại, và cấm thương mại cả với *model huấn luyện trên output của UNI*.
   - `owkin/phikon-v2` có `license: other` (xem `LICENSE.pdf` của repo HF), không gated, ViT-L DINOv2, 1024-d.
     Phải đọc LICENSE.pdf trước khi ghi `license_id` vào encoder spec. Không được mặc định đây là MIT/Apache.
   - Dự án là bài tập học thuật nên NC chấp nhận được. Tuy vậy câu "giấy phép mở hơn" phải bỏ, và cơ chế
     `--accept-license` của `wsi_ai.features.weights` phải áp dụng cho các encoder mới.
2. **"Kỳ vọng ROC-AUC 0.92–0.95" không phải bằng chứng.** Đó là con số từ các benchmark TCGA-NSCLC
   cỡ ~1000 slide. Cohort của ta có 150 slide, và held-out chỉ có 30 bệnh nhân (CI của V4 rộng 0.65–0.96).
   Không ghi con số kỳ vọng nào vào tài liệu hay UI.
3. **Held-out test đã được truy cập 1 lần (Phase 16).** Mọi so sánh mô hình mới đều phải dùng **CV trên
   các fold đóng băng `cv_split_v1.json`**. Lần truy cập test thứ 2 phải dùng `--new-test-access --reason`,
   và kết quả chỉ mang tính mô tả (ADR-58), không dùng để xếp hạng.
4. **Phân rã contribution sau Mamba vẫn chính xác về tổng nhưng đổi ý nghĩa.** Ta vẫn có
   `Σ_i c_{i,c} = logit_c`. Tuy nhiên `h_i` sau Bi-Mamba đã trộn thông tin từ các patch lân cận, nên `c_{i,c}`
   là đóng góp của *token i đã mang ngữ cảnh*, không còn là "đóng góp của riêng patch i". Heatmap, model card
   và văn bản an toàn (EN/VI) phải nói rõ điều này. Nếu không, ta vi phạm nguyên tắc "attention is not explanation"
   đã dùng ở Phase 10/16.
5. **Chunked 2-pass inference hiện tại (`abmil.py:_chunked_pool`) không áp dụng được cho Mamba.** Phép scan
   là tuần tự trên toàn chuỗi. Muốn chia chunk thì phải mang state giữa các chunk (quét xuôi) và quét lại
   theo chiều ngược, hoặc phải chứng minh full-bag vừa VRAM với bag lớn nhất của cohort.
6. **Positional encoding trong sketch có lỗi:** `2^k·π` với k tới 31 vượt độ phân giải fp32 nên tạo ra nhiễu.
   Ngoài ra, tọa độ tuyệt đối chuẩn hóa theo kích thước slide không có nghĩa sinh học vì vị trí đặt mô trên
   lam là ngẫu nhiên. Cần dùng tọa độ theo đơn vị patch-grid và số band nhỏ, hoặc bỏ hẳn PE (thứ tự Hilbert
   đã mã hóa tính lân cận). Phase 20 sẽ đo điều này bằng ablation.
7. **Điểm yếu "đơn tỷ lệ phân giải" được nêu nhưng kiến trúc đề xuất không giải quyết.** Phần này ghi vào
   "ngoài phạm vi" (§4). Còn lập luận "loãng attention" (a_i ≈ 1e-4 trên túi lớn) bản thân chưa phải lỗi
   (softmax vẫn có thể rất nhọn), nên không dùng làm động lực.
8. **Tọa độ đã có sẵn.** Feature store đã ghi `coordinate_system: level0_wsi_pixels`
   (`features/feature_store.py:439`), nên không cần "thêm tọa độ vào features.h5", chỉ cần kiểm tra lại.

---

## 2. Phase 19 — Pathology Foundation Encoder features & MIL trên PFM

### 2.1 Mục tiêu (Goal)
Trích đặc trưng bằng một encoder huấn luyện trên mô bệnh học (ưu tiên **Phikon-v2**, thêm **UNI** nếu xin
được quyền truy cập) cho toàn bộ 150 slide của cohort. Sau đó huấn luyện MIL head đã có sẵn trên các đặc trưng
này, với các fold đóng băng, theo một protocol pre-register. Cuối cùng trả lời câu hỏi bằng CV: encoder PFM
có tốt hơn V4 (ConvNeXtV2-T + Swin-T, ImageNet-22k) không?

### 2.2 Ý nghĩa
- Đây là thay đổi có **tỉ lệ lợi ích / rủi ro cao nhất**. Theo bản phân tích, nút thắt lớn nhất của V4 là
  encoder chưa từng thấy mô bệnh học. Giữ nguyên MIL head (ABMIL / dual_path) nghĩa là toàn bộ hạ tầng
  XAI, chunked inference, model card và UI dùng lại được **mà không đổi contract**.
- Phase này cho ta một baseline mạnh và sạch để Phase 20 so sánh. Nếu không có nó, mọi cải thiện của Phase 20
  đều có thể đến từ encoder chứ không phải từ kiến trúc.

### 2.3 Công việc

| # | Việc | Lý do |
|---|---|---|
| 19-01 | **Spike khả thi (R):** đọc LICENSE.pdf của Phikon-v2; nộp đơn xin quyền UNI bằng email tổ chức (VNU), không dùng gmail; đo VRAM, throughput patch/s và thời gian ước tính cho 150 slide trên máy này (so với số đo của Phase 8); kiểm tra `transformers`/`timm` có load được không mà không cần sudo. | Giống Phase 4: biến các ẩn số về phần cứng và pháp lý thành số đo trước khi thiết kế. UNI có thể không được duyệt, nên plan phải chạy được với chỉ Phikon-v2. |
| 19-02 | **Encoder spec + weights:** thêm `phikon_v2` (và `uni_v1` nếu có quyền) vào `encoder_specs.py`, gồm kích thước input 224, mean/std theo model card, `embedding_dim=1024`, `license_id`, sha256; cổng `--accept-license` và file `LICENSE_ACCEPTED.json` như ConvNeXtV2. Tests I+S với trọng số giả. | Giữ tính tái lập và cổng giấy phép đã có (ADR-39). Với UNI phải có thêm một test bảo đảm trọng số không bao giờ bị commit hay copy ra ngoài `data/models/encoders` (điều khoản ND, không phân phối lại). |
| 19-03 | **Trích đặc trưng cho cả cohort (150/150, gồm cả slide test):** cache đặt cạnh các cache ResNet-50/ConvNeXtV2/Swin; chạy `verify_cohort_features` N/N; báo cáo thời gian và dung lượng. Không có tuyên bố phân loại nào ở bước này. | Giống Phase 8. Trích đặc trưng không dùng nhãn nên không làm rò rỉ test. Cache test chỉ được đọc nếu Phase 20 mở truy cập lần 2. |
| 19-04 | **Pre-registration (viết và commit TRƯỚC khi train):** biến thể P1 = ABMIL(Phikon-v2), P2 = ABMIL(UNI) (nếu có), P3 = `dual_path_abmil`(Phikon-v2 + Swin-T); so sánh chính là P1 vs V4 bằng corrected repeated-CV t-test (Nadeau–Bengio, như Phase 9); hyper-params cố định theo V4; luật chọn deploy viết sẵn (ví dụ: chỉ thay V4 khi CI hiệu số không chứa 0, nếu không thì giữ V4). | Có tới 3 biến thể và chỉ ~120 slide train, nên nếu chọn mô hình sau khi đã thấy kết quả thì sẽ bị garden-of-forking-paths. Protocol v3 của Phase 7 và H1–H3 của Phase 9 đã làm theo cách này, ở đây làm tương tự. |
| 19-05 | **Huấn luyện 5×3 trên `cv_split_v1.json`, temperature scaling (ADR-37), báo cáo `docs/phase19-report.md`:** bảng giống Table 5 (V0, V4, P1–P3), CI đã hiệu chỉnh, wording lấy từ `wsi_ai.evaluation.wording`. | Dùng cùng các fold đóng băng thì mới so sánh paired được. Wording dùng lại thư viện cũ để tránh nói quá ("no detectable difference" khi CI chứa 0). |
| 19-06 | **Registry + model card:** đăng ký P-variants với `evaluated` block để trống (held-out chưa đánh giá); chỉ đổi model deploy nếu luật ở 19-04 cho phép; ghi license notice của encoder lên card và trong UI. | Model card phải trung thực về giấy phép và về việc held-out chưa được đánh giá (ADR-58). |
| 19-07 | **ADR-76** (chọn PFM, giấy phép, chính sách lưu trọng số) và cập nhật ARCHITECTURE/TODO/AGENTS (số test). | Đây là quy ước của dự án. Số ADR dùng chung với teammate, nên kiểm tra số ADR mới nhất trên `origin/dev` trước khi đặt. |

### 2.4 Success criteria (đề xuất)
1. Phikon-v2 có cache cho 150/150 slide, `verify_cohort_features` cho N/N, cổng giấy phép có test.
2. Protocol được commit trước run đầu tiên (git log chứng minh được), và kết quả CV của P1 (cùng P2/P3 nếu có)
   nằm cạnh V0/V4 trên đúng các fold đóng băng.
3. Báo cáo dùng wording chuẩn, không có con số held-out nào, không có con số "kỳ vọng".
4. Deploy hay không do luật pre-register quyết định, không phải do chọn tay.

**Honesty target:** code là I+S; trích đặc trưng và CV là L (train trên dữ liệu thật); held-out không đánh giá.

---

## 3. Phase 20 — Ngữ cảnh không gian & attention theo lớp (Hilbert Bi-Mamba MIL)

### 3.1 Mục tiêu (Goal)
Giữ cố định encoder thắng ở Phase 19, rồi kiểm tra bằng ablation pre-register xem ba thành phần sau có cải thiện CV hay không:
(a) attention riêng cho từng lớp (LUAD/LUSC),
(b) trộn ngữ cảnh không gian bằng Bi-Mamba trên chuỗi patch xếp theo đường cong Hilbert,
(c) positional encoding 2D.
Phải giữ được phép phân rã contribution chính xác và nói đúng ngữ nghĩa mới của nó trên heatmap.

### 3.2 Ý nghĩa
- ABMIL coi các patch là i.i.d., trong khi chẩn đoán LUAD/LUSC dựa trên *kiến trúc mô* (tuyến, nhú,
  đám vảy, sừng hóa). Mamba cho chi phí O(N) trên túi 10k–30k patch, trong khi self-attention đầy đủ tốn O(N²).
- Attention theo lớp sinh ra **hai heatmap riêng (LUAD và LUSC)**. Đây là giá trị thực cho bác sĩ đọc
  trên Screening tab, ngay cả khi AUC không tăng.
- Đây là phase **có khả năng ra kết quả âm** (với ~120 slide, thêm tham số có thể làm kết quả tệ hơn).
  Kết quả âm được báo cáo trung thực vẫn có giá trị và không bị coi là thất bại.

### 3.3 Công việc

| # | Việc | Lý do |
|---|---|---|
| 20-01 | **Spike (R):** cài `mamba_ssm`/`causal-conv1d` không cần sudo (kiểm tra wheel có khớp torch 2.14 + CUDA 13 không). Nếu không cài được thì dùng selective scan thuần PyTorch và đo thời gian/VRAM của nó trên bag lớn nhất cohort, đồng thời đo thời gian sắp xếp Hilbert. | Kernel CUDA của Mamba hay vỡ theo phiên bản torch/CUDA, và máy không có sudo (xem memory env-setup). Bản fallback thuần PyTorch phải đủ nhanh, nếu không thì phạm vi phải thu hẹp. |
| 20-02 | **Contract (thiết kế trước, ADR):** model input là `(features, coords)`; output gồm `attention` dạng `[N, C]` (theo lớp) và `class_contribution` `[N, C]`; checkpoint contract **1.3** (`requires_coords`, `ordering="hilbert"`, `hilbert_order`); định nghĩa chunked inference (scan có mang state) hoặc giới hạn N tối đa đã đo được; worker và API vẫn torch-free. | Phase 10 (heatmap, gallery, screening payload) đang giả định chỉ có một vector attention. Phải quyết định cách tương thích ngược (ví dụ `attention` cũ = map của lớp được dự đoán) trước khi viết code, nếu không UI sẽ hỏng. |
| 20-03 | **Module + tests (I+S):** `hilbert.py` (chỉ số Hilbert trên patch-grid, có test tính lân cận); `ClassSpecificGatedAttention`; `BiMambaBlock` (residual + LN); PE 2D theo đơn vị grid với số band nhỏ; factory `architecture="spatial_mil"` với các cờ bật/tắt từng thành phần. Tests: (1) `Σ_i c_{i,c} = logit_c` (sai số < 1e-5); (2) shuffle input + coords cho cùng output; (3) chunked bằng full-bag; (4) deterministic với seed; (5) API không import torch. | Ablation chỉ hợp lệ khi các thành phần tắt được độc lập trong cùng một code path. Test (2) chứng minh mô hình phụ thuộc vào vị trí không gian chứ không phụ thuộc thứ tự file. |
| 20-04 | **Pre-registration (trước khi train):** base B = biến thể thắng ở Phase 19; S1 = B + attention theo lớp; S2 = S1 + Hilbert Bi-Mamba; S3 = S2 + PE 2D. So sánh theo chuỗi S1 vs B, S2 vs S1, S3 vs S2 (corrected t-test, có hiệu chỉnh đa so sánh); số tham số được giới hạn; cấu hình mặc định viết sẵn và không tune theo CV. Chọn trước **một** ứng viên cho held-out (nếu có truy cập lần 2). | Giống H1–H3 của Phase 9. So sánh theo chuỗi cô lập được đóng góp của từng thành phần. Giới hạn số tham số để chống overfit trên ~120 slide. |
| 20-05 | **Huấn luyện 5×3 + calibration + `docs/phase20-report.md`,** kèm phân tích overfit (gap train/val) và seed stability. | Rủi ro chính của phase này là overfit. Cần số đo để kết luận chứ không suy đoán. |
| 20-06 | **XAI/UI:** heatmap chọn được theo lớp (LUAD / LUSC / lớp dự đoán) trên OpenSeadragon; gallery top-k theo lớp; văn bản an toàn EN/VI mới cho "đóng góp của token đã mang ngữ cảnh lân cận" (VI vẫn UNVERIFIED, phải qua cổng review ADR-61); Playwright và screenshot để user duyệt. | Theo §1.4, nếu không đổi wording thì heatmap sẽ hiểu sai. Theo memory auto-approval, không được giả mạo review của bác sĩ hay review tiếng Việt. |
| 20-07 | **(Tùy chọn, cần user đồng ý rõ ràng) Held-out access 2:** chỉ chạy cho ứng viên đã chọn ở 20-04 (và V4 làm mốc trong cùng lần truy cập), `--new-test-access --reason "<lý do>"`, nhãn "test accessed 2 time(s)", kết quả descriptive-only, cập nhật `evaluated` block trên card. | Đây là hành động không đảo ngược được (bộ đếm truy cập tăng mãi). Với 30 bệnh nhân, test không thể xếp hạng các mô hình, nên chỉ làm khi có lý do rõ ràng, ví dụ cần con số held-out cho model sắp deploy. |
| 20-08 | **ADR-74..** (contract 1.3, ngữ nghĩa contribution, chính sách held-out lần 2) và cập nhật tài liệu, số test. | Theo quy ước của dự án. |

### 3.4 Success criteria (đề xuất)
1. Spike 20-01 có số đo: kernel CUDA hoặc bản fallback chạy được trên bag lớn nhất cohort trong giới hạn VRAM.
2. Toàn bộ test contract ở 20-03 xanh; API vẫn torch-free; checkpoint 1.3 load được qua registry, và V0/V4/P-variants vẫn load như cũ.
3. Bảng ablation B/S1/S2/S3 trên đúng các fold đóng băng, wording chuẩn, kết quả âm được báo cáo như kết quả.
4. UI hiển thị heatmap theo lớp với wording ngữ cảnh mới; user đã duyệt screenshot.
5. Nếu chạy 20-07: nhãn truy cập bằng 2, lý do được ghi lại, và không có câu nào xếp hạng mô hình dựa trên test.

**Honesty target:** code là I+S; CV là L; UI là R; held-out (nếu có) là L và descriptive-only.

---

## 4. Ngoài phạm vi (ghi lại để không trôi phạm vi)
- **Đa độ phóng đại (5×/10× + 20×):** cần trích đặc trưng lại ở nhiều MPP và thêm cơ chế fusion theo tỷ lệ. Nên làm thành phase riêng nếu Phase 20 cho thấy ngữ cảnh không gian có ích.
- **Fine-tune encoder:** với 150 slide thì không hợp lý. Encoder vẫn đóng băng.
- **TransMIL / DTFD-MIL / CLAM đầy đủ (gồm instance clustering loss) làm baseline:** có thể thêm sau. Ở Phase 20 chỉ lấy ý tưởng attention theo lớp của CLAM-MB.
- **Slide-level encoder (Prov-GigaPath LongNet), CONCH zero-shot:** để sau. Phải kiểm tra giấy phép và quyền truy cập riêng.
- **Mở rộng cohort:** đây mới là đòn bẩy thật cho độ tin cậy thống kê, nhưng thuộc phạm vi dữ liệu (Phase 6), không thuộc mô hình.

## 5. Phụ thuộc & điều kiện bắt đầu
- Phase 19 cần: cohort và caches của Phase 6/8 có trên host chạy (host track-B hiện **không có** cohort hay trained V0/V4, xem STATE 2026-10-24), các fold `cv_split_v1.json`, `run_refit`/trainer của Phase 5/7/9.
- Phase 20 cần: Phase 19 xong (biến thể B đã chọn), các API heatmap/screening của Phase 10.
- Cả hai phase: thống nhất với teammate (KhangPham205, phụ trách vision trên `v1-clinicgraphrag`) về người làm, branch và số ADR, vì đây là phần vision.

## 6. Câu hỏi cần user quyết định trước khi discuss-phase
1. Hai phase này thuộc v1.1 (đề xuất) hay phải chen vào trước Phase 18?
2. Có nộp đơn xin quyền UNI bằng email VNU không, hay chỉ dùng Phikon-v2?
3. Có cho phép truy cập held-out lần 2 ở 20-07 không, hay chỉ dừng ở CV?
4. Ai làm phase này: track-B (HungPham-VNU) hay teammate phụ trách vision?
