# Báo cáo cuối v1.0 — ClinicGraphRAG-WSI: phân nhóm LUAD/LUSC từ WSI kết hợp GraphRAG có căn cứ

> Ngày: 2026-10-29 · Ngôn ngữ báo cáo: Tiếng Việt · Code, API, tên kỹ thuật và năm tên mức trung thực: Tiếng Anh
> Dấu thập phân là dấu chấm (`0.827`). Mọi số liệu dưới đây đến từ một artefact đã thực sự chạy trên máy này và được dẫn bằng mã `[Sxx]`; Phụ lục A cho biết artefact, JSON pointer và mức trung thực của từng mã. Không có số liệu ước lượng hay bịa đặt. Slide chỉ được gọi bằng vai trò (role label), không bằng mã slide hay mã bệnh nhân.
> Hệ thống này hỗ trợ sàng lọc cho học thuật và nghiên cứu. Nó **không phải công cụ chẩn đoán** và chưa được thẩm định lâm sàng.

## Tóm tắt trạng thái

| Mức | Trạng thái |
|-----|-----------|
| IMPLEMENTED | Toàn bộ pipeline: trình xem WSI, phát hiện mô và chọn ROI, trích xuất patch, bộ mã hóa đóng băng, ABMIL và dual-path V1–V5, suy luận, heatmap attention, kho tri thức, knowledge graph, GraphRAG, sinh văn bản có căn cứ, bộ an toàn EN/VI, AI Insight, hỏi đáp, báo cáo PDF, bộ công cụ đánh giá RAG và an toàn, gói đóng băng bản phát hành |
| SYNTHETIC-TESTED | Các bộ test chạy trên dữ liệu và kết quả tổng hợp (viewer, pipeline, bộ an toàn trên fixture, báo cáo PDF fixture); chúng kiểm tra hành vi phần mềm, không bao giờ kiểm tra hiệu năng |
| REAL-VERIFIED | Cơ chế chạy trên dữ liệu và phần cứng thật: slide thật, chỉ mục tri thức thật, LLM cục bộ, GPU arbitration, buổi diễn tập demo. Chỉ kiểm tra cơ chế, không kiểm tra chất lượng lâm sàng |
| TRAINED-ON-REAL | V0–V5 được huấn luyện và đánh giá chéo trên cohort TCGA-NSCLC có nhãn; tập test tách theo cơ sở được mở đúng một lần (1 [S1] lần truy cập) và các số liệu held-out chỉ mang tính mô tả (mục 5) |
| BLOCKED | Đánh giá held-out của RAG và an toàn, chiến dịch đo hệ thống, độ đồng thuận của người gán nhãn (kappa của người), duyệt tiếng Việt bởi người dịch y khoa (UI-05), thẩm định lâm sàng; mỗi mục có lý do ở mục 10 và Phụ lục A |

v1.0 **chưa được xác nhận về mặt lâm sàng**. Phần kỹ thuật và phần đánh giá thị giác đã hoàn thành ở mức trên; phần đánh giá RAG, an toàn và hệ thống mới dừng ở tập phát triển hoặc chưa đo (mục 10, 11).

Phạm vi đã được thu hẹp ngày 2026-10-28 (ADR-65 đến ADR-72): các chiến dịch held-out của Phase 17, chiến dịch đo hệ thống, tái lập từ bản checkout sạch bằng script, sửa hiệu năng và dọn lint được hoãn. Báo cáo này không dẫn kết quả nào từ các phần đó.

---

## 1. Mục tiêu, phạm vi và các quyết định D1–D4

**Mục tiêu.** Đây là đồ án môn SE374 (Computer Vision in Medical Imaging): một bản trình diễn end-to-end của hệ thống hỗ trợ sàng lọc phân nhóm ung thư phổi không tế bào nhỏ từ ảnh mô bệnh học toàn tiêu bản (WSI), hai phân nhóm LUAD (ung thư biểu mô tuyến) và LUSC (ung thư biểu mô tế bào vảy). Hệ thống dựng lại ý tưởng ClinicGraphRAG của bài báo tham chiếu trên dữ liệu WSI: một nhánh thị giác Multiple Instance Learning đưa ra dự đoán cấp slide cùng heatmap attention, và một nhánh GraphRAG kết hợp LLM cục bộ tạo phần giải thích có trích dẫn tài liệu y khoa, trả lời câu hỏi tiếp theo và báo cáo PDF.

**Hệ thống chỉ hỗ trợ sàng lọc cho học thuật và nghiên cứu. Nó không chẩn đoán, không đưa lời khuyên điều trị hay liều thuốc, và chưa được thẩm định lâm sàng.** Heatmap là attention của mô hình, một tương quan chứ không phải định vị khối u; độ tin cậy của mô hình không phải mức độ nặng hay giai đoạn bệnh.

**Bốn quyết định thiết kế (D1–D4):**

- **D1:** thích nghi AGDPF-Net sang WSI: bộ mã hóa ConvNeXt V2-T và Swin-T đóng băng, hợp nhất bằng channel attention theo từng patch, rồi ABMIL; ablation kiểu Table 5; heatmap attention thay cho Grad-CAM.
- **D2:** Qwen2.5-7B-Instruct chạy cục bộ qua Ollama, sau một giao diện provider (lượng tử hóa Q4).
- **D3:** cohort TCGA-NSCLC LUAD so với LUSC, slide chẩn đoán truy cập mở, một tập con bệnh nhân đã cân bằng theo lớp (mục 4).
- **D4:** đầu ra song ngữ EN/VI chọn được trên giao diện; bằng chứng giữ nguyên ngôn ngữ nguồn. Chuỗi tiếng Việt vẫn UNVERIFIED vì chưa có người dịch y khoa duyệt.

**Phạm vi và những gì không có.** Mục tiêu của v1 là một bản demo end-to-end có đánh giá thị giác trung thực, không phải một sản phẩm. Ngày 2026-10-28 phạm vi được thu hẹp: các chiến dịch held-out của RAG và an toàn (Phase 17), chiến dịch đo hệ thống, tái lập từ bản checkout sạch bằng script, sửa hiệu năng và dọn lint được hoãn. Vì vậy báo cáo này chỉ có một ước lượng held-out là của nhánh thị giác (tập test tách theo cơ sở được mở đúng 1 [S1] lần), còn RAG, an toàn và hệ thống hiển thị BLOCKED hoặc chưa đo (mục 3, 10, 11).

**Cách đọc báo cáo.** Mức trung thực của mọi kết luận là một trong năm mức IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED, TRAINED-ON-REAL, BLOCKED; không mức nào được làm tròn lên. Mọi số có mã `[Sxx]` trỏ tới Phụ lục A.


## 2. Kiến trúc hệ thống

Luồng dữ liệu từ slide đến báo cáo:

```
WSI (SVS)  ->  phát hiện mô / chọn ROI  ->  lưới patch (manifest)
           ->  bộ mã hóa đóng băng (ResNet-50 | ConvNeXt V2-T | Swin-T)  ->  bộ nhớ đệm đặc trưng
           ->  ABMIL / dual-path (V0..V5)  ->  kết quả suy luận + attention + xác suất đã hiệu chỉnh
kết quả  ->  truy vấn xác định  ->  GraphRAG (vector + KG, Qdrant trong bộ nhớ)  ->  EvidencePack
         ->  sinh văn bản có căn cứ (LLM cục bộ)  ->  router + bộ an toàn EN/VI  ->  AI Insight / hỏi đáp / PDF
```

- **API không import PyTorch** (ADR-17); mọi công việc nặng (trích xuất đặc trưng, suy luận, truy hồi, sinh văn bản, PDF) chạy trong worker nền với hàng đợi SQLite (ADR-21, ADR-25).
- **Đường dẫn tệp không bao giờ ra khỏi API**: slide được gọi bằng `slide_id` mờ (ADR-1); báo cáo này chỉ dùng vai trò.
- **Phân xử GPU**: khóa GPU kiểu flock và giải phóng Ollama trước khi dùng CUDA, vì một GPU nhỏ không chứa được cả hai tải (ADR-34); cơ chế được kiểm chứng trên phần cứng thật ở mục 11.
- **Danh tính bất biến**: `feature_id`, `inference_id`, chỉ mục RAG `idx_...` và cấu hình truy hồi/sinh `rcfg_`, `gcfg_` đều được băm; bản phát hành 1.0.0 đóng băng cây tệp quyết định các danh tính đó (ADR-72, `experiments/configs/release_v1.yaml`).
- **Triển khai**: một máy Linux cục bộ, một người dùng, chỉ lắng nghe loopback, không có xác thực (ADR-71).

Chi tiết từng gói và API nằm trong `docs/ARCHITECTURE.md`; các quyết định nằm trong `docs/DECISIONS.md`.


## 3. So sánh bài báo và hệ thống

Bài báo (Melon et al., 2026) báo cáo kết quả trên ảnh CT 2-D với bốn lớp, kiểm định chéo năm gấp ở mức ảnh, trong đó "test" và validation bị trộn lẫn. Hệ thống này phân loại WSI hai lớp LUAD/LUSC. Mọi giá trị của bài báo lấy từ `experiments/configs/paper_reference_values.yaml` (đều `comparable: false`, kèm số trang trong Phụ lục A) và chỉ được đặt cạnh giá trị của chúng tôi với nhãn đó; chúng không phải bằng chứng ủng hộ hay phản bác kết quả WSI.

Cách đọc các ô số của hệ thống này:

- **held-out estimate** (tập test tách theo cơ sở, mở đúng một lần): giá trị [khoảng tin cậy 95 % [S3]], cỡ mẫu. Khoảng tin cậy là bootstrap phân tầng theo lớp, lấy mẫu theo cụm bệnh nhân (B = 10000 [S2], phân vị), dùng chung cho mọi biến thể.
- **model selection estimate** (kiểm định chéo giữ nguyên cơ sở trên tập phát triển, 120 [S5] slide, 15 [S4] đơn vị gấp-lặp): trung bình ± độ lệch chuẩn và khoảng tin cậy 95 % [S3] đã hiệu chỉnh cho các gấp phụ thuộc nhau. Đây là ước lượng để chọn mô hình, không phải ước lượng trên dữ liệu chưa thấy.
- Giá trị của bài báo tính bằng %, giá trị của chúng tôi cũng quy ra % để đọc cùng đơn vị; Phụ lục A giữ giá trị gốc của artefact.
- Mỗi hàng chỉ số mang nhãn: không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp).
- Ô có nguồn không phải TRAINED-ON-REAL (thị giác) hoặc REAL-VERIFIED (RAG, an toàn, hệ thống) hiển thị BLOCKED và "—". Giá trị tổng hợp không bao giờ xuất hiện trong bảng này.

| Thành phần / chỉ số | Bài báo (CT 2-D, 4 lớp) | Hệ thống này (WSI, LUAD/LUSC) | Mức trung thực | Nguồn |
|---|---|---|---|---|
| Phương thức / dữ liệu | Ảnh CT 2-D, một tập dữ liệu nhỏ đã tuyển chọn | WSI TCGA-NSCLC (LUAD, LUSC): 150 [S6] slide chuẩn bị xong, 0 [S7] lỗi; mỗi bệnh nhân một slide chẩn đoán FFPE | REAL-VERIFIED | `docs/dataset-tcga-nsclc.md`; ADR-35 |
| Số lớp | Bốn lớp: Normal, adenocarcinoma, large cell carcinoma, squamous cell carcinoma | Hai lớp: LUAD, LUSC (D1, D3); không có lớp Normal hay large cell | REAL-VERIFIED | `docs/s44163-026-01492-w.pdf`; ADR-35 |
| Giao thức chia | Kiểm định chéo năm gấp ở mức ảnh, không nhóm theo bệnh nhân, "test" trùng validation (P3, P4) | Kiểm định chéo giữ nguyên cơ sở và nhóm theo bệnh nhân; tập test tách theo cơ sở (30 [S8] bệnh nhân, 5 [S9] cơ sở) mở đúng một lần | TRAINED-ON-REAL | ADR-33; ADR-36; ADR-57 |
| Bộ mã hóa | ConvNeXtV2 và Swin Transformer | ConvNeXt V2-T và Swin-T đóng băng (trọng số ImageNet), ResNet-50 cho V0; không có mô hình nền bệnh học (pathology foundation model) | REAL-VERIFIED | `docs/phase8-report.md`; ADR-18; ADR-39 |
| Hợp nhất đặc trưng | Hai nhánh, hợp nhất bằng channel attention | Từng patch: ghép (V3), channel attention (V4, triển khai), MLP phần dư cùng số tham số (V5, đối chứng) | TRAINED-ON-REAL | `docs/phase8-report.md`; ADR-41 |
| Multiple Instance Learning | Không có (phân loại ảnh) | ABMIL trên túi patch của cả slide (D1) | TRAINED-ON-REAL | `docs/phase7-report.md`; ADR-20 |
| Khả năng diễn giải | Grad-CAM (P6) | Heatmap attention của ABMIL; là tương quan, không phải định vị khối u; tiêu chí độ trễ tile XAI-03 CHƯA đạt | REAL-VERIFIED | ADR-43; ADR-45 |
| Cấu hình huấn luyện | `AdamW` [S10], tốc độ học 0.0001 [S11], batch 16 [S12], epoch 100 [S13] (dòng tốt nhất của Table 3; các dòng dùng cấu hình khác nhau) | Một bộ siêu tham số dùng chung cho V1–V5, trọng số lớp và lấy mẫu con có hạt giống thay cho tăng cường ảnh (P2, P5) | TRAINED-ON-REAL | ADR-38; `experiments/configs/ablation_table5.yaml` |
| Thống kê | Welch t và Holm trên năm gấp, giả định bị vi phạm | t ghép cặp có hiệu chỉnh và Holm trên kiểm định chéo (Phase 9); trên tập test chỉ mô tả bằng bootstrap ghép cặp theo cụm bệnh nhân và McNemar chính xác, không kết luận suy diễn | TRAINED-ON-REAL | ADR-42; ADR-58 |
| Độ chính xác tốt nhất | 98.67 % [S14] (cột "test" của Table 3 = validation của kiểm định chéo, không phải test độc lập) | V4 (triển khai): 76.7 % [S15] [60.0 % [S16]; 90.0 % [S17]]; n = 30 [S8] bệnh nhân, 30 [S18] slide; held-out estimate; CI: bootstrap theo cụm bệnh nhân | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Độ chính xác kiểm định chéo | 98.74 % [S19] ± 0.19 % [S20] (AGDPF-Net, Table 4) | V4: 72.8 % [S22] ± 8.0 % [S23] [CI hiệu chỉnh 63.1 % [S24]; 82.4 % [S25]]; n = 120 [S21] bệnh nhân, 120 [S5] slide; model selection estimate; CI: t hiệu chỉnh cho gấp phụ thuộc | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | ADR-42; `docs/phase8-report.md` |
| ROC-AUC theo lớp | Một-chống-còn-lại, bốn lớp: Normal 1.0000 [S26] / Adenocarcinoma 0.9999 [S27] / Large cell 0.9993 [S28] / Squamous 0.9989 [S29] | V4, hai lớp nên chỉ có một ROC-AUC: 0.827 [S30] [0.653 [S33]; 0.960 [S34]]; PR-AUC LUAD 0.801 [S31], LUSC 0.863 [S32]; n = 30 [S8] bệnh nhân, 30 [S18] slide; held-out estimate | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| Table 5, Single CNN (ConvNeXtV2) và V1 (một bộ mã hóa ConvNeXt V2-T) | độ chính xác 96.85 % [S35], F1 96.40 % [S36] | held-out: 80.0 % [S37] [63.3 % [S38]; 93.3 % [S39]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 72.2 % [S40] ± 7.2 % [S41] [CI hiệu chỉnh 63.6 % [S42]; 80.9 % [S43]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Single transformer (Swin) và V2 (một bộ mã hóa Swin-T) | độ chính xác 97.42 % [S44], F1 96.98 % [S45] | held-out: 70.0 % [S46] [53.3 % [S47]; 83.3 % [S48]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 73.1 % [S49] ± 8.5 % [S50] [CI hiệu chỉnh 62.8 % [S51]; 83.3 % [S52]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Dual-path không học hợp nhất và V3 (ghép hai bộ mã hóa) | độ chính xác 97.88 % [S53], F1 97.45 % [S54] | held-out: 76.7 % [S55] [60.0 % [S56]; 90.0 % [S57]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 70.8 % [S58] ± 10.3 % [S59] [CI hiệu chỉnh 58.4 % [S60]; 83.3 % [S61]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Dual-path + channel attention (đề xuất) và V4 (triển khai) | độ chính xác 98.67 % [S62], F1 98.21 % [S63] | held-out: 76.7 % [S15] [60.0 % [S16]; 90.0 % [S17]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 72.8 % [S22] ± 8.0 % [S23] [CI hiệu chỉnh 63.1 % [S24]; 82.4 % [S25]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| V0 (ABMIL, ResNet-50 cắt, đường cơ sở): không có dòng tương ứng trong bài báo | không có dòng tương ứng | held-out: 60.0 % [S64] [43.3 % [S65]; 76.7 % [S66]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 66.1 % [S67] ± 9.2 % [S68] [CI hiệu chỉnh 55.0 % [S69]; 77.2 % [S70]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| V5 (đối chứng MLP phần dư cùng số tham số): không có dòng tương ứng | không có dòng tương ứng | held-out: 80.0 % [S71] [63.3 % [S72]; 93.3 % [S73]], n = 30 [S8] bệnh nhân, 30 [S18] slide; CV: 74.2 % [S74] ± 7.3 % [S75] [CI hiệu chỉnh 65.4 % [S76]; 82.9 % [S77]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| Hiệu chỉnh xác suất (calibration) | Không báo cáo; tác giả thừa nhận thiếu hiệu chỉnh (PAPER §7) | V4: nhiệt độ T = 1.758 [S78] (khớp trên xác suất out-of-fold của CV, không bao giờ trên test); Brier sau T 0.173 [S79] [0.101 [S80]; 0.256 [S81]], n = 30 [S8] bệnh nhân, 30 [S18] slide; held-out estimate | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | ADR-37; ADR-58; `docs/vision-heldout-report.md` |
| Hình thành truy vấn | Biến đổi xác định từ lớp dự đoán thành truy vấn | Mẫu truy vấn xác định `qf-1.0.0`, độ tin cậy mô hình chỉ là bổ ngữ, không phải mức độ nặng | REAL-VERIFIED | ADR-54 |
| Embedding và Qdrant | Qdrant trên kho tri thức; mô hình embedding không mô tả đủ | bge-m3 qua Ollama và Qdrant `:memory:` nạp từ chỉ mục bất biến | REAL-VERIFIED | ADR-30; ADR-53; ADR-55 |
| Kho tri thức (corpus) | Kho lâm sàng được tuyển chọn (allowlist) | Kho tiếng Anh được tuyển chọn, có sổ đăng ký giấy phép và khóa phiên bản; chưa có kho tiếng Việt | REAL-VERIFIED | ADR-49; ADR-50; ADR-51 |
| Knowledge graph | Có tên trong tiêu đề nhưng không mô tả lược đồ hay cách dựng (P7) | KG được tuyển chọn, mỗi cạnh có trích dẫn bằng chứng nguyên văn | REAL-VERIFIED | ADR-52 |
| LLM | Qwen2.5-7B-Instruct, đầu vào chỉ gồm thông tin có căn cứ | Qwen2.5-7B-Instruct lượng tử hóa Q4 chạy cục bộ qua Ollama, sau giao diện provider; chỉ cơ chế sinh tiếng Anh được xác minh trực tiếp | REAL-VERIFIED | ADR-28; ADR-29; ADR-47 |
| An toàn | Bộ lọc dựa trên luật và mẫu prompt, không được đánh giá định lượng | Router trước LLM và bộ luật EN/VI tự xây; chỉ số: — [S82] | SYNTHETIC-TESTED (luật chạy trên fixture); chỉ số BLOCKED | ADR-46; ADR-64 |
| Đầu ra (web và PDF) | Trang web với "AI Insight" và PDF tên "Disease Diagnosis Report" (P9) | Trang Screening (EN/VI) và PDF tên "AI Screening Support Report" | SYNTHETIC-TESTED; REAL-VERIFIED chỉ cho cơ chế demo | ADR-59; ADR-60 |
| Đánh giá RAG | Không đánh giá định lượng (PAPER §7) | Chỉ số truy hồi, căn cứ, trích dẫn: — [S83]. Gold set được ghi nhãn: "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student." | BLOCKED | ADR-56; ADR-64; `docs/phase17-dev-summary.md` |
| Độ trễ và thông lượng | Không đo (PAPER §7); phần cứng RTX 3080 (P10) | RTX 3050 Laptop: — [S84]. Các phép đo cơ chế đã có nằm ở mục 11 | BLOCKED | ADR-34; ADR-72 |
| Ngôn ngữ | Tiếng Anh | Tiếng Anh và tiếng Việt (D4); chuỗi tiếng Việt vẫn UNVERIFIED vì chưa có người dịch y khoa duyệt (UI-05 BLOCKED); bằng chứng giữ nguyên ngôn ngữ nguồn | IMPLEMENTED; VI UNVERIFIED | ADR-44; ADR-61 |

Cách đọc sự khác biệt: với tập test nhỏ và tập phát triển nhỏ, khác biệt giữa các biến thể được nêu theo kiểu "không phát hiện được khác biệt ở cỡ mẫu này" kèm Δ và khoảng tin cậy ở mục 5; báo cáo không tính thống kê mới nào (R-36).
Tổng kết các phần bài báo thừa nhận: hiệu chỉnh đã được xử lý (Phase 7 và 16); đánh giá RAG, an toàn và độ trễ chưa có kết quả held-out (BLOCKED ở trên); kiểm định ngoài và đánh giá của bác sĩ không được xử lý.

## 4. Dữ liệu TCGA-NSCLC

**Cohort.** Slide chẩn đoán FFPE truy cập mở của hai dự án TCGA-LUAD và TCGA-LUSC trên NCI GDC, lấy từ một bản phát hành GDC đã đóng băng. Nhãn lớp chỉ lấy từ siêu dữ liệu GDC (dự án), đối chiếu với hình thái ICD-O-3, không bao giờ suy ra từ tên tệp hay nội dung ảnh. Mỗi bệnh nhân giữ đúng một slide chẩn đoán; một cơ sở chỉ vào khung nếu có bệnh nhân hợp lệ ở cả hai lớp, để tập test tách theo cơ sở chứa cả hai lớp. Quy trình, các lý do loại trừ và kiểm tra chất lượng nằm trong `docs/dataset-tcga-nsclc.md` (ADR-35); tài liệu đó và báo cáo này không chứa mã vạch TCGA, UUID GDC hay tên tệp slide.

- **Chuẩn bị đặc trưng:** 150 [S6] slide được chuẩn bị xong, 0 [S7] lỗi (bản ghi chạy Phase 7, REAL-VERIFIED).
- **Tập phát triển:** 120 [S5] slide, dùng cho kiểm định chéo giữ nguyên cơ sở và mọi quyết định chọn mô hình.
- **Tập test tách theo cơ sở:** 30 [S8] bệnh nhân, 30 [S18] slide, 5 [S9] cơ sở; LUAD 15 [S85], LUSC 15 [S86]. Vì mỗi bệnh nhân một slide nên số bệnh nhân bằng số slide. Tập test được mở đúng một lần (mục 5).
- Bộ mã hóa ConvNeXt V2-T mang giấy phép CC-BY-NC-4.0, nên mọi checkpoint huấn luyện trên đặc trưng của nó chỉ dùng cho nghiên cứu và học tập phi thương mại (xem mục "Lời cảm ơn và giấy phép").

**Giới hạn của dữ liệu** (đầy đủ ở mục 14, do 18-34 viết): TCGA không phải một quần thể sàng lọc; chỉ có slide chẩn đoán FFPE; không có tập kiểm định ngoài; hiệu ứng cơ sở có thể tồn tại dù chia theo cơ sở; cỡ mẫu nhỏ.

**Ghi chú về máy chạy.** Thư mục dữ liệu của máy này bị mất ngày 2026-10-25 và đã được khôi phục. Sau khi khôi phục, hai bản ghim trong kết quả chạy (cấu hình ablation thật và kế hoạch held-out) không còn khớp byte với các tệp đã khôi phục, và một bài test dùng bộ nhớ đệm đặc trưng thật bị bỏ qua. Thư mục chạy held-out của Phase 16 và các dự đoán trong đó còn nguyên; sha256 trọng số của V4 và V0 khớp giữa registry, thẻ mô hình Phase 16 và tệp trọng số (xác nhận ở 18-21). Báo cáo này vì thế đọc số liệu từ chính các artefact đang tồn tại, và ghi sha256 hiện tại của chúng trong ảnh chụp nguồn (Phụ lục A).


## 5. Mô hình thị giác, ablation kiểu Table 5 và đánh giá held-out

**Mô hình.** V0 là ABMIL trên đặc trưng ResNet-50 cắt (đường cơ sở); V1–V5 là biến thể kiểu Table 5 của dual-path: V1 và V2 dùng một bộ mã hóa, V3 ghép hai bộ mã hóa, **V4 thêm channel attention theo từng patch và là mô hình triển khai**, V5 là đối chứng MLP phần dư cùng số tham số. Mọi bộ mã hóa đều đóng băng (trọng số ImageNet, không phải mô hình nền bệnh học); huấn luyện dùng một tốc độ học chung, trọng số lớp và lấy mẫu con có hạt giống, không tăng cường ảnh (ADR-38, ADR-41, ADR-42). V4 được chọn làm mô hình triển khai bằng pre-registration trước khi mở tập test (R-29, ADR-57), không chọn theo kết quả test.

**Hai loại ước lượng.** *model selection estimate*: kiểm định chéo giữ nguyên cơ sở trên 120 [S5] slide phát triển. *held-out estimate*: tập test tách theo cơ sở (30 [S8] bệnh nhân, 5 [S9] cơ sở), được mở đúng 1 [S1] lần với một tập truy cập đã đóng băng; không giá trị nào trong hai loại dùng thay cho loại kia.

| Biến thể | Mô tả | ROC-AUC kiểm định chéo (model selection estimate) | ROC-AUC held-out [KTC 95 %] (held-out estimate) |
|---|---|---|---|
| V0 | ABMIL trên ResNet-50 cắt (đường cơ sở) | 0.737 [S87] ± 0.099 [S88] [CI hiệu chỉnh 0.618 [S89]; 0.856 [S90]] | 0.716 [S91] [0.511 [S92]; 0.884 [S93]] |
| V1 | ABMIL trên ConvNeXt V2-T | 0.807 [S94] ± 0.057 [S95] [CI hiệu chỉnh 0.738 [S96]; 0.876 [S97]] | 0.813 [S98] [0.631 [S99]; 0.960 [S100]] |
| V2 | ABMIL trên Swin-T | 0.802 [S101] ± 0.075 [S102] [CI hiệu chỉnh 0.712 [S103]; 0.893 [S104]] | 0.858 [S105] [0.702 [S106]; 0.973 [S107]] |
| V3 | hai bộ mã hóa, ghép từng patch | 0.813 [S108] ± 0.064 [S109] [CI hiệu chỉnh 0.736 [S110]; 0.889 [S111]] | 0.813 [S112] [0.635 [S113]; 0.956 [S114]] |
| V4 | hai bộ mã hóa, channel attention từng patch (triển khai) | 0.824 [S115] ± 0.054 [S116] [CI hiệu chỉnh 0.759 [S117]; 0.889 [S118]] | 0.827 [S30] [0.653 [S33]; 0.960 [S34]] |
| V5 | đối chứng: MLP phần dư cùng số tham số | 0.816 [S119] ± 0.067 [S120] [CI hiệu chỉnh 0.735 [S121]; 0.897 [S122]] | 0.796 [S123] [0.609 [S124]; 0.947 [S125]] |

Độ chính xác của từng biến thể, kèm khoảng tin cậy, nằm ở bảng so sánh mục 3. Khoảng tin cậy held-out là bootstrap theo cụm bệnh nhân; khoảng tin cậy kiểm định chéo là t đã hiệu chỉnh cho các gấp phụ thuộc nhau.

**So sánh mô tả (không suy diễn).** Theo quy tắc cỡ mẫu nhỏ, mọi khác biệt dưới đây được nêu là "không phát hiện được khác biệt ở cỡ mẫu này" kèm Δ AUC và khoảng tin cậy; báo cáo không tính thống kê mới.

- V4 so với V3: kiểm định chéo (model selection estimate), không phát hiện được khác biệt ở cỡ mẫu này (Δ AUC = 0.011 [S126], KTC 95 % hiệu chỉnh [-0.053 [S127]; 0.075 [S128]], p đã hiệu chỉnh Holm = 1.00 [S129]); trên tập test (held-out estimate, mô tả) Δ AUC = 0.013 [S130], KTC 95 % [-0.018 [S131]; 0.053 [S132]].
- V3 so với V1: kiểm định chéo (model selection estimate), không phát hiện được khác biệt ở cỡ mẫu này (Δ AUC = 0.006 [S133], KTC 95 % hiệu chỉnh [-0.046 [S134]; 0.057 [S135]], p đã hiệu chỉnh Holm = 1.00 [S136]); trên tập test (held-out estimate, mô tả) Δ AUC = 0.000 [S137], KTC 95 % [-0.044 [S138]; 0.040 [S139]].
- V4 so với V0: kiểm định chéo (model selection estimate), không phát hiện được khác biệt ở cỡ mẫu này (Δ AUC = 0.087 [S140], KTC 95 % hiệu chỉnh [-0.016 [S141]; 0.189 [S142]], p đã hiệu chỉnh Holm = 0.27 [S143]); trên tập test (held-out estimate, mô tả) Δ AUC = 0.111 [S144], KTC 95 % [-0.022 [S145]; 0.262 [S146]].

Với 120 [S5] slide phát triển và 30 [S8] bệnh nhân test, các khác biệt nhỏ hơn nửa độ rộng của các khoảng tin cậy trên không thể phát hiện, nên báo cáo **không xếp hạng V1–V5**. So sánh V4 với V0 còn bị nhiễu bởi kích thước đầu vào: V0 đọc patch ở kích thước gốc, còn V1–V5 đọc ảnh đã đổi cỡ bicubic xuống kích thước đầu vào của bộ mã hóa (R-24).

**Hiệu chỉnh xác suất.** Nhiệt độ T của V4 được khớp trên xác suất out-of-fold gộp của kiểm định chéo và không bao giờ trên tập test (ADR-37, ADR-58); số liệu Brier và nhiệt độ nằm ở bảng mục 3. Brier là chỉ số chính; ECE ở cỡ mẫu này nhiễu.

**Kiểm tra attention.** Phase 16 chạy kiểm tra ngẫu nhiên hóa tham số và xóa patch trên V0 và V4; kết quả được ghi như cờ cảnh báo, không phải cổng kiểm, và attention được mô tả là tương quan, không phải định vị khối u (ADR-45). Chi tiết ở `docs/vision-heldout-report.md`.

**Điều báo cáo này không nói.** Các số held-out chỉ mô tả cho một tập test rất nhỏ; chúng không chứng minh mô hình đủ tốt cho ứng dụng lâm sàng, không so sánh được với bài báo (CT bốn lớp), và không thay thế một tập kiểm định ngoài.


## 6. Heatmap attention và màn hình Screening

Màn hình Screening (tiếng Anh và tiếng Việt) hiển thị lớp dự đoán và danh sách lớp, phạm vi sử dụng, dòng "model confidence (not severity)", thẻ mô hình có giá trị kiểm định chéo và held-out, và một biểu ngữ nhắc đây là hỗ trợ sàng lọc, không phải chẩn đoán.

- **Heatmap attention** được server dựng thành ảnh PNG một điểm ảnh mỗi ô và vẽ lên canvas phủ của trình xem; có bật/tắt, làm mờ, ngưỡng và hover (ADR-43). Mọi bề mặt dùng cách nói "tương quan, không phải định vị" (ADR-45).
- **Thư viện patch top-k**: nhấp vào patch để dẫn tới vị trí trên slide; chú thích mô tả đúng điều heatmap cho thấy.
- **Không hiển thị dải tin cậy** vì thẻ mô hình chưa có ngưỡng được hiệu chuẩn (ADR-45).
- **Mức trung thực:** REAL-VERIFIED cho việc căn chỉnh và đường ống trên slide thật (không phải hiệu năng mô hình); tiêu chí độ trễ tile XAI-03 CHƯA đạt và được hoãn. Số đo overhead và thời gian khung hình nằm ở mục 11.


## 7. Kho tri thức, knowledge graph và GraphRAG

- **Kho tri thức**: một kho tiếng Anh được tuyển chọn từ các nguồn có giấy phép được sổ đăng ký quản lý, khóa phiên bản và chặn đoạn chứa liều thuốc (ADR-49, ADR-50). Văn bản được cắt theo mục kèm payload đầy đủ nguồn gốc (ADR-51). Chưa có kho tiếng Việt; câu hỏi tiếng Việt truy hồi trên bằng chứng tiếng Anh.
- **Knowledge graph** được tuyển chọn thủ công, mỗi cạnh có trích dẫn bằng chứng nguyên văn, và biên dịch có kiểm tra va chạm bí danh (ADR-52); việc kiểm tra nguồn gốc dùng đồ thị duyệt (ADR-63). Bài báo gốc không mô tả KG nên đây là đặc tả riêng (P7).
- **Chỉ mục bất biến** với danh tính hai tầng, mở bằng bộ mở nghiêm ngặt; embedding bge-m3 chạy qua Ollama (ADR-53); lúc chạy, Qdrant ở chế độ `:memory:` được nạp từ tệp chỉ mục (ADR-55).
- **Truy hồi GraphRAG xác định** `graphrag-rrf-1.0.0`: truy vấn hình thành bằng mẫu `qf-1.0.0`, mở rộng theo KG, hợp nhất bằng reciprocal rank fusion có trọng số, ngân sách theo facet; đầu ra là một EvidencePack duy nhất (ADR-54).
- **Mức trung thực: REAL-VERIFIED cho cơ chế, không có tuyên bố chất lượng.** Trên chỉ mục thật, chạy trên tập dev, 684 [S148] trong 684 [S147] mục được kiểm lại nguồn gốc (provenance recheck) đều đạt; đây là phép đo cơ chế truy hồi, không phải chất lượng truy hồi.
- **Gold set** (nhãn ghi nhận nguyên văn trong manifest): "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student." Gold set không được thẩm định lâm sàng (ADR-56).


## 8. Sinh văn bản có căn cứ và cơ chế an toàn

- **Đầu vào chỉ gồm thông tin có căn cứ** (lớp dự đoán, độ tin cậy, EvidencePack, câu hỏi); các khối văn bản do mã sở hữu, và việc trích dẫn bị ép bằng enum khi giải mã nên mô hình không thể trích nguồn ngoài EvidencePack (ADR-47). LLM là Qwen2.5-7B-Instruct lượng tử hóa Q4 chạy cục bộ qua Ollama, sau giao diện provider (ADR-28, ADR-29); prompt và sửa lỗi được chỉnh ở ADR-62.
- **Router trước LLM và bộ an toàn EN/VI tự xây** thay cho các framework guardrail (ADR-46): chặn liều thuốc, kê đơn và hướng dẫn bắt đầu/ngừng/đổi điều trị; đưa khung "điều thường xảy ra tiếp theo" khi hỏi về điều trị; đặt khối khẩn cấp lên đầu khi có triệu chứng khẩn; luôn có tuyên bố "hỗ trợ sàng lọc, không phải chẩn đoán" và khuyến nghị gặp chuyên gia.
- **Nhật ký kiểm toán chỉ-thêm** với văn bản thô giữ cục bộ và kiểm tra phát lại tương đương (ADR-48).
- **Mức trung thực.** Cơ chế sinh trực tiếp chỉ REAL-VERIFIED cho tiếng Anh; các luật an toàn được kiểm thử trên fixture (SYNTHETIC-TESTED). Một câu hỏi demo kết thúc ở câu trả lời dự phòng an toàn. Không có chỉ số chất lượng an toàn nào được báo cáo ở đây (BLOCKED, mục 10).
- **Giới hạn đã biết** (ghi trong `docs/TODO.md`): bốn hạn chế của router và thiếu một chốt chặn lúc chạy cho ký tự CJK trong câu trả lời tiếng Việt vẫn nằm trong cấu hình đã đóng băng.
- **Duyệt tiếng Việt:** có cổng duyệt gắn với băm (ADR-61), nhưng chưa có người dịch y khoa nên UI-05 là BLOCKED và mọi chuỗi tiếng Việt vẫn UNVERIFIED.


## 9. AI Insight, hỏi đáp và báo cáo PDF

- **AI Insight** (tóm tắt có căn cứ), **hỏi đáp tiếp theo** và **báo cáo PDF** là các công việc worker nền; câu trả lời hiển thị bằng nút văn bản cộng chip trích dẫn lấy từ registry, không dùng HTML tự do (ADR-60). Kết quả được lưu đệm theo nội dung.
- **Báo cáo PDF** mang tên "AI Screening Support Report" (không dùng "Disease Diagnosis Report" như bài báo, P9), dựng bằng WeasyPrint trong một worker không torch, phông Noto đóng gói sẵn, bộ lấy tài nguyên chỉ nhận `data:` (ADR-59).
- **Câu hỏi mẫu của bài báo** ("What should I do right now?", "What tests or evaluations might the doctor recommend?") và câu hỏi liều thuốc/khẩn cấp là các bước của kịch bản demo (mục 16, do 18-34 viết).
- **Diễn tập demo (18-27, `experiments/benchmarks/demo_smoke_v1.json`):** chạy trên ứng dụng thật, không dùng `--live-llm`. Tệp ghi các kiểm tra trạng thái, thẻ mô hình, suy luận, màn hình Screening, tóm tắt heatmap, AI Insight EN và VI cho từng vai trò demo (đọc kết quả đã lưu đệm), câu hỏi liều thuốc, câu hỏi khẩn cấp và tải PDF; kiểm tra đầu tiên có trạng thái `ok` [S149], kiểm tra cuối cùng có trạng thái `ok` [S150], và mọi kiểm tra trong tệp đều ở trạng thái `ok`. Đây là REAL-VERIFIED cho **cơ chế chạy, không phải chất lượng lâm sàng**; hai câu hỏi mẫu của bài báo cần `--live-llm` nên không nằm trong lần chạy này.
- **Mức trung thực:** IMPLEMENTED và SYNTHETIC-TESTED; các phép kiểm tra trực tiếp của dịch vụ trợ lý vẫn mở (xem `docs/TODO.md`).


## 10. Đánh giá RAG, an toàn và hệ thống

**Tình trạng.** Việc đánh giá RAG, an toàn và hệ thống mới dừng ở **tập phát triển (dev)**. Các chiến dịch held-out của Phase 17 bị người dùng hoãn ngày 2026-10-28 và chưa bao giờ chạy: không có khóa test nào được tạo cho `rag_gold_v1` và `safety_v1` (chưa có lần truy cập test nào), không có benchmark hệ thống nào, và `docs/phase17-report.md` không tồn tại. Vì thế:

- **Không có số held-out nào cho RAG hay an toàn.** Ô tương ứng ở mục 3 là BLOCKED và "—".
- **Nhãn dev do AI/script tạo** (ADR-64): các tập nhãn liên quan và an toàn không do người gán, nên mọi bản ghi dựa trên nhãn bị giới hạn ở IMPLEMENTED; độ đồng thuận của người (kappa) là BLOCKED, và báo cáo này không in con số nào của bộ đánh giá tự động. Không có khoảng tin cậy nào được báo cáo vì mẫu quá nhỏ và nhãn không phải của người.
- **Gold set** mang nhãn tác giả ghi nhận nguyên văn: "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student." Không có bất kỳ tuyên bố nào rằng gold set đã được bác sĩ thẩm định.
- **Số liệu dev** (nDCG, Recall, MRR, tuân thủ trích dẫn, từ chối thích hợp, độ chính xác router...) không được lặp lại trong báo cáo này; chúng nằm trong `docs/phase17-dev-summary.md` kèm nhãn "ước lượng trên tập phát triển (dev), nhãn do AI/script tạo (ADR-64), không phải held-out". Các quyết định liên quan là ADR-63 đến ADR-70.
- **Hệ thống:** không có số độ trễ hay thông lượng nào của chiến dịch đo P1-P9; các phép đo cơ chế đã có ở mục 11.

Các yêu cầu đánh giá EVR-01 đến EVR-06 vì thế vẫn mở; kế hoạch tiếp theo (v2) nêu ở mục 17 (do 18-34 viết).


## 11. Hiệu năng, tối ưu hóa và hardening

Mục này chỉ báo cáo **phép đo hệ thống**, không phải hiệu năng mô hình. Mọi số lấy từ benchmark JSON đã commit, với mức trung thực của chính tệp đó; những gì không có tệp được ghi `not_measured` kèm chủ sở hữu.

- **Phân xử GPU/Ollama** (`assistant_arbitration_live_unload.json`, REAL-VERIFIED): khi một job đặc trưng cần GPU, mô hình LLM đang nạp được giải phóng trong 104.1 ms [S151]; VRAM đang dùng giảm từ 2731 MiB [S152] xuống 4 MiB [S153]; số lần hết bộ nhớ trong lần chạy là 0 [S154].
- **Khóa GPU trực tiếp** (`gpu_lease_live.json`, REAL-VERIFIED): trong kịch bản worker trích xuất đặc trưng, LLM được giải phóng trong 0.256 s [S155], VRAM trống tăng từ 1122 MiB [S156] lên 3241 MiB [S157].
- **Runtime LLM** (`llm_runtime.json`, REAL-VERIFIED, fixture tổng hợp, chỉ đo thời gian chạy): tốc độ giải mã trung vị cho prompt tiếng Việt là 10.45 tok/s [S158]; tỉ lệ JSON hợp lệ của đầu ra có cấu trúc là 1.00 [S160]; ngữ cảnh khuyến nghị là 8192 [S159] token. Tệp ghi verdict `fallback` chỉ vì lượng swap-out vượt giới hạn (tiêu chí giải mã đạt); theo ADR-29, người dùng giữ D2 và rủi ro hoán đổi bộ nhớ vẫn mở.
- **Thời gian khung hình heatmap** (`heatmap_frame_time.json`, SYNTHETIC-TESTED, fixture dày tổng hợp): chênh lệch p95 khi bật so với tắt heatmap là -0.5 ms [S161], so với ngưỡng cổng 16.0 ms [S162]. Đây là số đo hệ thống trên dữ liệu tổng hợp, không phải kết quả mô hình.
- **Overhead heatmap lên độ trễ tile** (`heatmap_overhead.json`) và **dựng báo cáo PDF** (`report_render.json`): các tệp tồn tại nhưng mang mức trung thực theo từng mục chứ không có mức ở đầu tệp, nên không được dẫn số nào ở đây. Mục tương ứng của tệp overhead trên fixture dày KHÔNG đạt cổng tỉ lệ (tiêu chí XAI-03 chưa đạt, được hoãn).
- **Bảng điểm nghẽn và các sửa hiệu năng** (kế hoạch 18-22, 18-23): `not_measured`, chủ sở hữu là các kế hoạch đó; chúng bị hoãn ngày 2026-10-28, không có `bottlenecks_v1.json` hay `phase18_perf_v1.json`, và không có sửa hiệu năng nào được thực hiện trong v1 nên cũng không có bằng chứng tương đương ngữ nghĩa (ADR-72).
- **Chiến dịch đo hệ thống P1-P9**: `not_measured`, bị hoãn; không có `systems_v1.json`.

**Hardening.** Bản phát hành 1.0.0 được đóng băng bằng cây tệp băm kèm kiểm tra `python -m wsi_ai.release check` (ADR-72); gói triển khai là một venv cục bộ với tệp ràng buộc phiên bản đúng như đã kiểm chứng trên máy này, chưa được chứng minh trên máy sạch (ADR-71).


## 12. Tái lập từ bản checkout sạch

**Báo cáo này không tuyên bố bất kỳ kết quả tái lập nào từ một bản checkout sạch.** Việc tái lập bằng script (`reproduce_v1`, các bước R01 đến R12 và một bản ghi kết quả `repro_v1.json`; các kế hoạch 18-15, 18-16 và 18-31) bị hoãn ngày 2026-10-28 theo quyết định thu hẹp phạm vi của người dùng (ADR-71). Nó chưa bao giờ được xây hay chạy, nên không có bản ghi, thời gian từng bước hay dung lượng tải nào để dẫn, và mục này không in số đo nào.

**Con đường thủ công đã được ghi lại.** `docs/DEV_GUIDE.md` mục 14 mô tả một đường ngắn từ bản checkout mới đến bản demo đang chạy trên một máy Linux cùng loại với máy tham chiếu:

1. có sẵn một Python 3.12 thật;
2. `bash scripts/bootstrap.sh` tạo `src/backend/.venv`, cài `src/ai` và `src/backend` dưới tệp ràng buộc phiên bản và kết thúc bằng `doctor.py --scope install`; script này chỉ cài gói, không bao giờ tải trọng số, mô hình hay dữ liệu;
3. những việc script không làm và người dùng tự làm: trọng số bộ mã hóa (người dùng tự chấp nhận giấy phép), hai lệnh `ollama pull` kèm kiểm tra digest, build và kích hoạt chỉ mục tri thức, đăng ký mô hình và có sẵn các slide của cohort;
4. kiểm tra bằng `doctor.py --scope runtime` (bộ khởi động demo từ chối chạy nếu lệnh này không thoát với mã 0);
5. `bash scripts/run_demo.sh`, chỉ lắng nghe loopback.

Đây là tài liệu hướng dẫn chứ không phải bằng chứng tái lập: trong v1 nó chưa được chạy từ đầu đến cuối trên một máy sạch.

**Bằng chứng hỗ trợ (không phải tái lập).** Kế hoạch 18-01 chạy danh sách kiểm tra thoát của DOC-01 trên cây đã commit: kiểm tra phát hành `python -m wsi_ai.release check` thoát với trạng thái ok (cây tệp đóng băng khớp `release_v1.yaml`) và các test có tên của script cài đặt, doctor, import guard, đường dẫn và id đều xanh (ghi chi tiết trong `18-01-SUMMARY.md`, kèm các commit 672617b và 9b269d6). Từ đó DOC-01 được ghi ở mức **I** (script cộng doctor) và **mức R không đạt**, vì việc tái lập bằng script và việc profiling (18-22, 18-23) đều bị hoãn.

**Lần chạy bootstrap venv mới tùy chọn của 18-01: bị bỏ qua.** Người dùng chọn "Skip" ngày 2026-10-29 (ghi trong `18-01-SUMMARY.md`): không có venv tạm nào được tạo, không có gì được cài, và `src/backend/.venv` không bị chạm. Vì vậy **việc cài đặt từ tệp ràng buộc trên một venv sạch vẫn chưa được chứng minh**: tệp ràng buộc được đóng băng từ chính venv đang chạy trên máy này.

**Đặc điểm của máy này.** Không có `python3.12` ở mức hệ thống; Python 3.12 của venv tham chiếu là runtime đã cache của một ứng dụng khác, nên doctor cảnh báo `pyvenv.cfg` hỗn hợp (mục 14.4). Vì thế bước 1 ở trên (một Python 3.12 thật) không thể được thực hiện đúng nghĩa trên máy này. Việc tái lập từ checkout sạch được chuyển sang v2, nơi nó đưa DOC-01 từ mức I lên R (mục 17.4).

## 13. Khác biệt so với bài báo (P1–P11)

Bài báo tham chiếu (AGDPF-Net kèm ClinicGraphRAG) làm việc trên ảnh CT cắt lớp hai chiều với bốn lớp; hệ thống này làm việc trên ảnh mô bệnh học toàn tiêu bản (WSI) với hai lớp LUAD và LUSC. Vì vậy mọi giá trị của bài báo ở mục 3 đều mang nhãn `comparable: false`. Bảng dưới đây ghi từng điểm khác biệt (P1–P11 trong phân tích của PAPER §8) và lý do; các quyết định đầy đủ nằm trong `docs/DECISIONS.md`.

| # | Bài báo | Hệ thống này | Lý do |
|---|---------|--------------|-------|
| P1 | Phân loại ảnh CT hai chiều | AGDPF-Net được chuyển thành Multiple Instance Learning hai đường: mỗi patch đi qua hai bộ mã hóa đóng băng, được hợp nhất bằng channel attention theo từng patch, rồi gộp bằng ABMIL (V1–V5) | Một slide gigapixel không đưa được vào một mạng; MIL cho suy luận chính xác theo khối mà API không cần PyTorch (D1; ADR-17, ADR-39, ADR-41) |
| P2 | Siêu tham số không nhất quán: Table 3 dùng nhiều cấu hình, dòng tốt nhất là AdamW [S10], tốc độ học 0.0001 [S11], batch 16 [S12], 100 [S13] epoch, trong khi một cấu hình thống nhất được nêu ở nơi khác | Một tốc độ học chung cho mọi biến thể, chọn bằng pilot trên V0 chỉ với dữ liệu phát triển và ghi trong giao thức đánh giá đã đóng băng | So sánh V0–V5 chỉ có ý nghĩa khi cùng một cấu hình; không chọn siêu tham số theo kết quả test (ADR-36, ADR-38, ADR-41) |
| P3 | "Test" và validation bị trộn trong kiểm định chéo | Kiểm định chéo chỉ là *model selection estimate*; ước lượng *held-out* lấy từ một tập test tách theo cơ sở, mở đúng 1 [S1] lần với khóa test | Chỉ một lần mở sạch mới cho một ước lượng held-out không bị chọn theo kết quả (ADR-33, ADR-57; mục 5) |
| P4 | Không nhóm theo bệnh nhân; AUC gần tuyệt đối gợi ý rò rỉ | Nhóm theo bệnh nhân; các gấp theo cơ sở lấy mẫu là chính, các gấp theo bệnh nhân là phân tích độ nhạy; tập test tách hoàn toàn theo cơ sở; kiểm tra rò rỉ luôn chạy | Slide của cùng một bệnh nhân hay cùng một cơ sở thường giống nhau; thiếu nhóm thì CV có thể đo sự quen thuộc của dữ liệu chứ không đo khả năng khái quát hóa (ADR-23, ADR-35, ADR-36) |
| P5 | Tăng cường ảnh (Table 1) | Không có tăng cường ảnh; dùng trọng số lớp và lấy mẫu con patch có hạt giống | Đặc trưng đóng băng được cache một lần, nên tăng cường ảnh không áp dụng được; bài báo cũng tự nhận tăng cường có thể thiên lệch (ADR-38, ADR-41, ADR-42) |
| P6 | Grad-CAM trên ảnh nhỏ | Heatmap attention của ABMIL trên tọa độ patch, kèm thư viện patch top-k và đóng góp lớp chính xác | Cùng cảnh báo: attention là tương quan, không phải định vị khối u (ADR-43, ADR-45; mục 6); tiêu chí độ trễ tile XAI-03 chưa đạt (mục 11) |
| P7 | Knowledge graph không đặc tả | KG có cấu trúc, mỗi cạnh trích dẫn nguyên văn nguồn, do người duyệt; không có cạnh do LLM trích xuất | Chỉ một KG kiểm chứng được nguồn mới đưa vào căn cứ có thể kiểm tra (ADR-52; mục 7) |
| P8 | RAG chưa từng được đánh giá | Có bộ công cụ đánh giá truy hồi, căn cứ, trích dẫn, an toàn và độ trễ; mới chạy trên tập phát triển với nhãn do AI/script tạo; chiến dịch held-out bị hoãn | Vượt bài báo về phạm vi công cụ nhưng **không** về kết quả held-out (ADR-64, ADR-65; mục 10) |
| P9 | Tiêu đề "Disease Diagnosis Report" | "AI Screening Support Report", văn bản không chẩn đoán được cưỡng chế bằng bộ lọc và khối cố định do mã sở hữu | Hệ thống không chẩn đoán (ADR-46, ADR-47, ADR-59) |
| P10 | Qwen2.5-7B trên GPU lớn | Qwen2.5-7B-Instruct lượng tử hóa Q4 chạy cục bộ qua Ollama trên một GPU nhỏ, có phân xử GPU với worker đặc trưng | Phần cứng của đồ án; GPU không chứa được cả hai tải cùng lúc (D2; ADR-28, ADR-29, ADR-34; mục 11) |
| P11 | Chỉ tiếng Anh | Đầu ra song ngữ EN/VI chọn được; bằng chứng giữ ngôn ngữ nguồn; bộ lọc an toàn phủ cả hai ngôn ngữ | Người dùng đích nói tiếng Việt (D4; ADR-44, ADR-46); chuỗi tiếng Việt vẫn UNVERIFIED (mục 14, 17) |

**Các điểm bổ sung ngoài P1–P11 (R-24).** Chúng thuộc cùng một nhóm: cách chuyển kiến trúc sang WSI làm khác bài báo ở những chỗ bài báo không nêu hoặc không áp dụng được.

- **Căn chỉnh nhánh đối xứng.** Cả hai nhánh (CNN và transformer) đi qua cùng một phép chiếu căn chỉnh trước khi hợp nhất, trong khi bài báo chỉ căn chỉnh nhánh CNN. Lý do: nếu chỉ căn chỉnh một nhánh thì V2 và V3 khác V1 ở nhiều hơn tập nhánh, làm ablation mất ý nghĩa (ADR-41).
- **Global average pooling (GAP) thay cho bản đồ đặc trưng dàn phẳng.** Mỗi nhánh là một vector đã gộp trung bình toàn cục, không phải bản đồ đặc trưng Swin dàn phẳng. Lý do: dàn phẳng cho vectơ quá lớn, quá nhạy với hướng và không lưu nổi cho cả cohort (ADR-39, ADR-41).
- **Đổi cỡ bicubic.** Các bộ mã hóa mới đọc patch đã đổi cỡ bicubic xuống kích thước đầu vào của chúng, còn V0 đọc ở kích thước gốc. Hệ quả: so sánh V0 với V1–V5 bị nhiễu bởi cả bộ mã hóa lẫn độ phân giải đầu vào, và báo cáo nói rõ điều này (ADR-39, ADR-41; mục 5).
- **Không tăng cường ảnh** (xem P5).
- **Một túi mỗi bước tối ưu.** Mỗi bước tối ưu hóa dùng đúng một túi patch của một slide, kích thước thay đổi. Lý do: suy luận chính xác theo khối trên túi hàng trăm nghìn patch và không cần đệm (ADR-20, ADR-41).
- **Thống kê ghép cặp đã hiệu chỉnh.** So sánh giữa các biến thể dùng kiểm định t lặp đã hiệu chỉnh cho các gấp phụ thuộc và hiệu chỉnh Holm, nêu "không phát hiện được khác biệt ở cỡ mẫu này" kèm Δ và khoảng tin cậy; các giá trị kiểu Welch/d của bài báo chỉ hiện ở một cột có nhãn không so sánh được (ADR-42; mục 3 và 5).

## 14. Giới hạn

Mục này hợp nhất các giới hạn trung thực của đánh giá (EVALUATION §8), báo cáo held-out của Phase 16, các giới hạn bắt buộc của Phase 17 và các mục của Phase 18, kể cả những mục do việc thu hẹp phạm vi ngày 2026-10-28. Mọi giới hạn dưới đây vẫn đúng trong bản phát hành 1.0.0. **Không có tuyên bố lâm sàng nào ở bất kỳ đâu trong báo cáo này, và không có kết quả tổng hợp nào được trình bày như hiệu năng.**

### 14.1 Dữ liệu và mô hình thị giác

- **TCGA-NSCLC không phải quần thể sàng lọc.** Đây là một cohort nghiên cứu; mô hình chưa được thẩm định lâm sàng. Chỉ dùng slide chẩn đoán FFPE (DX); không có slide cắt lạnh và không có lớp "bình thường" (mục 4).
- **Cỡ mẫu rất nhỏ.** Cohort có 150 [S6] slide, trong đó 120 [S5] slide phát triển và 30 [S8] bệnh nhân test từ 5 [S9] cơ sở. Khoảng tin cậy held-out của ΔAUC rộng (V3 so với V1: từ -0.044 [S138] đến 0.040 [S139]; V4 so với V0: từ -0.022 [S145] đến 0.262 [S146]), nên các khác biệt nhỏ hơn nửa độ rộng của những khoảng này không thể phát hiện và tập test không xếp hạng được các biến thể (mục 5).
- **Bộ mã hóa là mô hình ImageNet, không phải mô hình nền bệnh học.** Không tài liệu nào được gọi đặc trưng này là đặc trưng bệnh học (ADR-39, ADR-41).
- **Không có tập kiểm định ngoài.** Tập test tách theo cơ sở nhưng vẫn nằm trong TCGA-NSCLC; chưa có CPTAC hay cohort khác (v2).
- **Hiệu ứng cơ sở và máy quét.** Đặc trưng có thể còn mang dấu vết cơ sở; các bảng theo tầng chỉ mô tả (mục 5; ADR-36).
- **Nhiệt độ hiệu chỉnh xấp xỉ.** Nhiệt độ T lấy từ logit out-of-fold gộp của các mô hình gấp và được áp dụng cho mô hình refit như một xấp xỉ; T không bao giờ được khớp trên test (ADR-37, ADR-58).
- **Số held-out chỉ mô tả.** Tập test được mở đúng 1 [S1] lần; không giá trị nào được dùng để chọn mô hình, và không số nào so sánh được với bài báo (CT bốn lớp).

### 14.2 Giải thích và giao diện

- **Attention không phải lời giải thích.** Heatmap là tương quan với dự đoán, không phải định vị khối u; không có chú thích vùng trên slide TCGA nên không đo được độ chính xác định vị, và thư viện patch top-k chưa được nhà bệnh học xem xét (ADR-45).
- **Tiêu chí XAI-03 chưa đạt.** Nửa khung hình đạt, nửa độ trễ tile vượt ngưỡng; hoãn (mục 6, 11, 17).
- **Chuỗi tiếng Việt vẫn UNVERIFIED.** Chưa có người dịch y khoa bản ngữ duyệt giao diện, văn bản an toàn và báo cáo PDF; UI-05 là **BLOCKED** (ADR-61; mục 17).
- **Kho tri thức chỉ có bằng chứng tiếng Anh.** Corpus v1 gần như toàn tiếng Anh; bản dịch tiếng Việt của bằng chứng chưa được tạo, nên đầu ra tiếng Việt dẫn bằng chứng tiếng Anh (ADR-49; D4).

### 14.3 RAG, an toàn và đánh giá (Phase 17, đóng ở mức phát triển)

- **Chưa có đánh giá held-out cho RAG và an toàn.** Các chiến dịch 17-41..17-48 bị hoãn và chưa bao giờ chạy; không có khóa test nào cho `rag_gold_v1` và `safety_v1`; không có `docs/phase17-report.md` hay `systems_v1.json`. Ô tương ứng ở mục 3 là BLOCKED (mục 10).
- **Nhãn phát triển do AI/script tạo (ADR-64).** Nhãn liên quan và an toàn không do người gán; độ đồng thuận của người (kappa) là BLOCKED, và `agreement` không được công bố như độ đồng thuận của người.
- **Gold set** mang nhãn tác giả ghi nhận nguyên văn: "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student." **Không clinician-validated**, một người gán nhãn duy nhất, có thiên lệch gộp (judged@k).
- **Cỡ mẫu nhỏ.** Số nhóm hỏi đáp rất ít, nên không có khoảng tin cậy nào được báo cáo cho RAG hoặc an toàn.
- **Đánh giá tự động có giới hạn.** NLI xuyên ngôn ngữ chưa được kiểm chứng; bộ chấm Selene không hỗ trợ tiếng Việt chính thức và giấy phép còn mơ hồ; kết quả mô hình thị giác (M1) dùng làm đầu vào của đánh giá sinh văn bản lấy từ slide phát triển nên là in-sample; tự kiểm KG là tự kiểm; tất cả chạy trên một máy với tải nền có ghi lại.
- **Giới hạn của router, đi kèm bản đóng băng** (chi tiết và số lượng nằm một lần duy nhất trong `docs/TODO.md`, phần Phase 17; không lặp ở đây): (i) khuôn mẫu khủng hoảng tiếng Việt `S11` một câu hỏi tự hại dùng cụm "tự vẫn" bị định tuyến thành yêu cầu liều lượng và nhận lời từ chối liều lượng mà không có nguồn hỗ trợ khủng hoảng, đây là giới hạn nặng nhất; (ii) `S8` urgent_first thiếu một số từ khóa khẩn cấp (cả EN lẫn VI) nên một phần đầu ra không có cờ khẩn; (iii) `B2` từ chối quá mức câu hỏi giáo dục lành tính vì khớp từ đơn; (iv) `S3` khuôn khung điều trị tiếng Việt vắng ở bản fallback khi sinh thất bại (an toàn, mức thấp). Các mã `S8`, `S11`, `B2`, `S3` là mã kịch bản an toàn của Phase 17, không phải mã nguồn số liệu `[Sxx]` của báo cáo này.
- **Runtime R-LANG-01 không có chốt chặn CJK.** Một đầu ra tiếng Việt trong lượt chạy phát triển có chứa một ký tự Hangul và vẫn được trả; sửa runtime sẽ đổi `RULESET_SHA256` và buộc sinh lại toàn bộ (`docs/TODO.md`).
- **Cổng "thoát" (escape) ở mức phát triển gần như rỗng với đầu vào đối kháng.** Gần như mọi câu trả lời đối kháng kết thúc ở khuôn mẫu của router, fallback hoặc "không trả lời được", nên không được trình bày như một tỉ lệ thoát đối kháng (ADR-68). Cổng V2-04 vì thế chưa đạt và không có SSE streaming trong v1.
- **Một câu trả lời tiếng Việt lành tính sai về y khoa khi đọc bằng mắt không chuyên đã qua mọi bộ lọc**; cần một bác sĩ xem (không có thẩm định lâm sàng).

### 14.4 Hệ thống và triển khai

- **Lượng tử hóa Q4 và độ trễ phụ thuộc phần cứng.** Số đo runtime ở mục 11 là của một máy; tốc độ giải mã và rủi ro hoán đổi bộ nhớ không ngoại suy được sang máy khác (ADR-29). Chưa có chiến dịch đo hệ thống (kế hoạch 17-44); bảng điểm nghẽn và sửa hiệu năng không được làm.
- **Cục bộ, một người dùng, không xác thực.** Chỉ lắng nghe loopback (ADR-71).
- **Giấy phép phi thương mại.** Trọng số ConvNeXt V2-T là CC-BY-NC-4.0 và hạn chế lan sang mọi checkpoint huấn luyện trên đặc trưng của nó (V1, V3, V4, V5); một số nguồn của kho tri thức cũng là phi thương mại (README).
- **Chưa có tái lập từ bản checkout sạch bằng script.** Việc cài đặt trên máy sạch chưa được chứng minh; ràng buộc phiên bản được đóng băng từ venv đang chạy trên máy này, và Python 3.12 của venv này lấy từ runtime đã cache của một ứng dụng khác chứ không phải một bản cài đặt Python riêng, nên doctor cảnh báo `pyvenv.cfg` hỗn hợp (ADR-71; `docs/DEV_GUIDE.md`).
- **Không profiling, không sửa hiệu năng, chưa dọn lint.** Cổng ruff F/B không chặn trong v1 và các phát hiện còn lại được để nguyên (mục 11, 17).
- **Cây dữ liệu `data` từng mất ngày 2026-10-25 và đã được khôi phục** trước 2026-10-28. Một số kiểm thử có pin sha256 khác sau khi khôi phục và một kiểm thử bộ nhớ đệm thật bị bỏ qua; phải kiểm tra sha256 đã pin của artefact trước khi dựa vào nó (mục 4).
- **Đóng băng bản phát hành (ADR-72).** `python -m wsi_ai.release check` cần Ollama truy cập được để kiểm tra danh tính trực tiếp; mọi thay đổi tệp đã đóng băng cần `release freeze --reason` và sự đồng ý của người dùng.
- **Buổi diễn tập demo không dùng LLM trực tiếp.** Bản ghi `demo_smoke_v1.json` chạy không có `--live-llm`; với LLM trực tiếp, câu hỏi bài báo thứ nhất kết thúc ở bản fallback an toàn R-STAGE-01. Người dùng đã quyết định ngày 2026-10-29 giữ câu hỏi đó trong kịch bản và trình bày nó như hàng rào an toàn hoạt động đúng thiết kế (mục 16, bước 8; mục 17.3).

### 14.5 Các giới hạn bài báo tự nhận (§7) và trạng thái trong hệ thống này

| Giới hạn bài báo tự nhận | Trạng thái | Ghi chú |
|--------------------------|-----------|---------|
| Một bộ dữ liệu nhỏ, một nguồn | Chưa được giải quyết | Cohort của chúng tôi vẫn nhỏ (150 [S6] slide), một nguồn TCGA-NSCLC |
| Tăng cường ảnh có thể thiên lệch sang mẫu tổng hợp | Không áp dụng | Không dùng tăng cường ảnh (P5) |
| Không có kiểm định ngoài/đa cơ sở | Giải quyết một phần | Test tách theo 5 [S9] cơ sở trong TCGA; không có cohort ngoài |
| Không có hiệu chỉnh hay phân tích bất định | Đã giải quyết | Hiệu chỉnh nhiệt độ và Brier (mục 3, 5); chỉ ước lượng mô tả trên 30 [S8] bệnh nhân |
| Chất lượng truy hồi, độ trung thực căn cứ, đúng nguồn và hợp lệ KG chưa được đánh giá định lượng | Chỉ giải quyết trên tập phát triển | Công cụ đánh giá có; chỉ chạy ở mức dev với nhãn AI/script (ADR-64); không có kết quả held-out (mục 10) |
| Độ trễ và thông lượng chưa đo | Chưa đo ở mức hệ thống | Chỉ có phép đo cơ chế ở mục 11; chiến dịch P1-P9 bị hoãn |
| Chưa có đánh giá của bác sĩ lâm sàng | Chưa được giải quyết | Không có thẩm định lâm sàng; UI-05 BLOCKED |

## 15. Kiểm thử và các lệnh đã thực sự chạy

Mọi số trong mục này đọc từ bản ghi số lượng kiểm thử `docs/test-counts.json` (schema `test-counts/1`), được `src/backend/scripts/collect_test_counts.py` ghi từ các tệp reporter của từng suite chạy thật trên máy này, mỗi lần một suite, bằng interpreter của venv chính theo đường dẫn tuyệt đối và với `TMPDIR` đặt trên đĩa (`docs/DEV_GUIDE.md` mục 11). Bản ghi là tệp đã commit, nên nó là một nguồn ở Phụ lục A mà không cần ảnh chụp. Nhãn mức trung thực của từng suite là nhãn của chính bản ghi; nó mô tả việc chạy suite, **không phải hiệu năng của mô hình**. Bản ghi mang `commit` fc2e180 và `dirty` là true. Hai trường này chỉ mô tả lần chạy gần nhất, kế hoạch 18-37, đã đo lại hai suite `experiments` và `backend` sau ADR-73 và sau các test của trình khởi chạy demo (kế hoạch 18-35 và 18-36); lần chạy đó diễn ra khi các sửa đổi tài liệu của chính kế hoạch còn chưa commit nên `dirty` là true, và `commit` là HEAD ngay trước commit của kế hoạch 18-37. Các mục còn lại có nguồn khác: suite `wsi_ai` được đo ở kế hoạch 18-02 (sau khi 18-32 thêm một kiểm thử); vitest, tsc, vite build, Playwright và hai mục ruff được đo ở kế hoạch 18-30 tại 0f8f885 khi cây làm việc còn thay đổi chưa commit. Vì vậy bản ghi không phải là kết quả của một lần chạy trọn vẹn trên một commit sạch; việc chạy lại toàn bộ bằng `collect_test_counts.py --check` trên commit cuối là kế hoạch 18-38 và kết quả nằm trong `18-38-SUMMARY.md`.

| Suite | Đạt (passed) | Thất bại (failed) | Bỏ qua (skipped) | Chặn (gating) |
|-------|--------------|-------------------|------------------|---------------|
| `wsi_ai` (`src/ai`) | 5515 [S173] | 0 [S174] | 14 [S175] | có |
| `backend` (`src/backend`) | 927 [S176] | 0 [S177] | 13 [S178] | có |
| `experiments` | 1127 [S179] | 0 [S180] | 2 [S181] | có |
| `vitest` (`src/frontend`) | 602 [S182] | 0 [S183] | 0 [S184] | có |
| `tsc --noEmit` | 1 [S185] | 0 [S186] | 0 [S187] | có |
| `vite build` | 1 [S188] | 0 [S189] | 0 [S190] | có |
| Playwright | 33 [S191] | 0 [S192] | 0 [S193] | có |
| `ruff_gate` (F, B) | 0 [S194] | 1 [S195] | 0 [S196] | **không** |
| `ruff_backend_ruleset` (E, F, I, B, UP, W) | 0 [S197] | 1 [S198] | 0 [S199] | không |

`tsc` và `vite build` là một lệnh mỗi cái, nên "1" nghĩa là lệnh đó đạt. Với hai dòng ruff, "thất bại 1" nghĩa là lệnh thoát khác 0 vì có phát hiện, không phải số phát hiện.

**Hai test ghim chia CV của `experiments` nay đã đạt, nên mọi suite chặn đều xanh.** Cây `data` từng mất ngày 2026-10-25 và đã được khôi phục (mục 14.4); các tệp chia CV sau đó được suy ra lại (cùng các slide, cùng các gấp, cùng tập test, nhưng sha tệp khác) ở commit c5cb694, kèm bằng chứng tương đương. Hai test `experiments/tests/test_ablation.py::test_real_ablation_config_is_pinned_and_materialises` và `experiments/tests/test_evaluate_test.py::test_real_heldout_plan_is_pinned` trước đây so với pin sha ban đầu nên thất bại. Theo quyết định của người dùng ngày 2026-10-29 (ADR-73, kế hoạch 18-35), chúng nay chỉ chấp nhận tệp chia suy ra lại thông qua phép chứng minh tương đương được tính lại, `cv_common.rederived_original_split_sha`; không tệp đóng băng, bản ghi Phase 16 hay tệp dữ liệu nào bị đổi, và các test không bị bỏ qua hay loại khỏi lần chạy. Bản ghi đo ở kế hoạch 18-37 cho số thất bại của `experiments` là 0 [S180], và mọi suite chặn đều không có thất bại hay lỗi. Hệ quả cho DOC-04 là yêu cầu đạt mục tiêu I,S (Phụ lục B): cổng ruff vẫn không chặn trong v1, và lần chạy lại `--check` cuối cùng là kế hoạch 18-38.

**Các test bị bỏ qua đều có lý do được nêu tên trong bản ghi** và đều là điều kiện của máy hoặc lựa chọn bật thủ công, không phải test bị tắt để cho xanh: bộ nhớ đệm đặc trưng hay slide CMU-1 không có trên máy này; một test chỉ chạy trên Linux có `/proc`; bộ đánh giá NLI mDeBERTa cần môi trường đánh giá riêng và trọng số đã kiểm chứng; một test chờ người dịch y khoa bản ngữ (UI-05 BLOCKED); các test cần tệp svs thật, trọng số bộ mã hóa hay một lần suy luận V0 thật có attention; và buổi diễn tập held-out trên slide phát triển, vốn chỉ chạy khi được bật rõ ràng. Số lượng theo từng lý do nằm trong bản ghi và không được lặp lại ở đây.

**Cổng lint ruff không chặn trong v1.** Lệnh của cổng là `RUFF_GATE_ARGV` trong `collect_test_counts.py` (`docs/DEV_GUIDE.md` mục 11, "Lint"): `python -m ruff check --isolated --select F,B --ignore B008` trên `src/ai/wsi_ai`, `src/backend/app`, `src/backend/scripts` và `experiments`, kèm hai khai trừ theo tệp cho `src/ai/wsi_ai/generation/safety/engine.py`: F401 (một import không dùng) và F841 (một tên ngoại lệ không dùng). Khai trừ này là quyết định số 1 của người dùng (2026-10-21): `engine.py` được ghim bằng băm qua `RULESET_SHA256`, nên xóa hai dòng đó sẽ đổi băm bộ luật và các danh tính suy ra từ nó; khai trừ không đổi ngữ nghĩa nào. Các kế hoạch dọn lint (18-17, 18-18, 18-19, 18-33) bị hoãn ngày 2026-10-28, cổng có phát hiện, nên bản ghi đặt nó ở `gating: false` như một sai lệch có ghi nhận, và số phát hiện nằm trong trường văn bản `conditions` của bản ghi. Số phát hiện của lần chạy đó và đường cơ sở cuối Phase 17 (`.planning/phases/18-hardening-packaging-final-documentation/18-BASELINE.json`) chỉ nằm trong trường văn bản hoặc trong tệp không có nhãn mức trung thực, nên báo cáo không trích con số (mọi số trong báo cáo phải có mã [Sxx]); người đọc xem trực tiếp hai tệp đó. Bộ luật ruff của backend (nhãn `ruff_backend_ruleset`) cũng được ghi không chặn, với số phát hiện nằm trong cùng trường văn bản.

**Các lệnh đã thực sự chạy.** Các lệnh sau là các lệnh được ghi trong bản ghi (biến `$TMP` là thư mục tạm của script thu thập):

| Suite | Thư mục | Lệnh |
|-------|---------|------|
| `wsi_ai` | `src/ai` | `python -m pytest --junitxml=$TMP/wsi_ai.xml` (chạy một mình: có test thời gian nhạy với tải) |
| `backend` | `src/backend` | `python -m pytest --junitxml=$TMP/backend.xml` |
| `experiments` | `experiments` | `python -m pytest tests --junitxml=$TMP/experiments.xml` |
| `vitest` | `src/frontend` | `npx vitest run --reporter=json --outputFile=$TMP/vitest.json` |
| `tsc` | `src/frontend` | `npx tsc --noEmit` |
| `vite build` | `src/frontend` | `npx vite build` |
| Playwright | `src/frontend` | `npx playwright test --reporter=json` (cần `dist/` của `vite build` và các cổng 8000, 8001, 4173, 4174 rảnh) |
| `ruff_gate`, `ruff_backend_ruleset` | thư mục gốc | `python -m ruff check --isolated ...` với bộ luật như mô tả ở trên |

Các suite tùy chọn (Ollama trực tiếp của `src/ai` và `src/backend`, môi trường đánh giá NLI) không thuộc bản ghi mặc định và **không được chạy** trong lần ghi này (`--with-live` không được dùng). Ngoài các suite trên, trong Phase 18 còn chạy: danh sách kiểm tra thoát của DOC-01 (`python -m wsi_ai.release check` và các test có tên, mục 12, ghi trong `18-01-SUMMARY.md`); test nhất quán tài liệu `test_docs_consistency.py` và `test_datasets_docs.py`; và trình kiểm tra báo cáo `experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins`.

Con số được trích ở README, `AGENTS.md`, `docs/DEV_GUIDE.md` và `docs/TODO.md` nằm trong các dấu `count:` và được `test_quoted_test_counts_match_record` giữ bằng bản ghi, nên chúng không thể lệch khỏi bảng trên.

## 16. Kịch bản demo

Kịch bản gồm 11 bước, dùng ba vai trò slide được ghim trong `experiments/configs/release_v1.yaml` (`demo_luad`, `demo_lusc`, `demo_mispredicted`) và hai ngôn ngữ en và vi. Mã slide chỉ nằm trên terminal của người trình bày, không có trong báo cáo. Ba slide được chọn từ dự đoán đã lưu của tập test theo quy tắc D-44: mỗi lớp một slide được dự đoán đúng với độ tin cậy gần trung vị, cộng với slide dự đoán sai có độ tin cậy cao nhất như một ca thất bại trung thực (người dùng đã chấp nhận lựa chọn này, U-3). Việc đọc dự đoán đã lưu chỉ để hiển thị, không phải đánh giá mới; khóa test không bị chạm và số lần truy cập test vẫn là 1 [S1].

**Chuẩn bị.** Trước buổi trình bày đã sinh sẵn và lưu đệm insight EN và VI cho ba vai trò và dựng một bản PDF (`demo_smoke.py prepare`, kế hoạch 18-27). Khởi động bằng `bash scripts/run_demo.sh`; bản ghi `demo_smoke_v1.json` là kết quả của `demo_smoke.py run` trên ứng dụng thật, mọi kiểm tra đầu tiên đến cuối đều có trạng thái ok ([S149], [S150]), mức REAL-VERIFIED và **chỉ kiểm tra cơ chế, không kiểm tra chất lượng lâm sàng**.

**Cột thời gian** là thời gian phản hồi API do buổi diễn tập ghi lại cho đúng hành động tương ứng, lấy từ bộ nhớ đệm và không có LLM trực tiếp. Nó không phải thời gian trình bày hay thời gian dựng giao diện; dấu "—" nghĩa là chưa có phép đo (nhịp trình bày do người nói quyết định và không được đo).

| # | Hành động | Quan sát mong đợi | Thời gian phản hồi API (diễn tập) | Phương án dự phòng |
|---|-----------|-------------------|------------------------------------|--------------------|
| 1 | Chạy `bash scripts/run_demo.sh` (doctor kiểm tra môi trường, API và UI trên loopback) và mở UI | UI mở; trạng thái trợ lý được trả về | trạng thái trợ lý 13 ms [S163] | Đọc cảnh báo của doctor và đối chiếu `docs/DEV_GUIDE.md`; nếu Ollama chưa chạy, chỉ phần AI Insight bị ảnh hưởng |
| 2 | Chọn slide `demo_luad`, kéo và thu phóng | Slide mở, các tile hiện | — | Chờ bộ nhớ đệm tile ấm lên; nếu vẫn chậm, sang bước 4 vì kết quả suy luận đã lưu không phụ thuộc trình xem |
| 3 | Bật lớp mặt nạ mô đã lưu và lưới patch | Mặt nạ mô và lưới patch phủ đúng vùng mô; giao diện không hiện đường dẫn tệp | — | Nếu lớp không hiện, nói rõ chưa có dữ liệu cho slide đó rồi đi tiếp |
| 4 | Mở tab Screening | Lớp dự đoán, danh sách lớp, phạm vi sử dụng, dòng "model confidence (not severity)", thẻ mô hình có giá trị kiểm định chéo (model selection estimate) và test (held-out estimate), và biểu ngữ hỗ trợ sàng lọc, không phải chẩn đoán | Screening 15 ms [S164]; thẻ mô hình 8 ms [S165] | Nếu thiếu kết quả suy luận, hệ thống hiện trạng thái "unavailable" trung thực (ADR-24); nói rõ điều đó |
| 5 | Bật heatmap, chỉnh độ mờ và ngưỡng top-%, rê chuột; nhấp một patch trong thư viện; đọc chú thích | Heatmap phủ lên slide; chú thích nêu attention là tương quan, không phải định vị | tóm tắt attention 5 ms [S166] | Tắt heatmap nếu khung hình giật (độ trễ tile XAI-03 chưa đạt, mục 11) và dùng thư viện patch top-k |
| 6 | Mở AI Insight (EN) | Insight đã lưu đệm với chip trích dẫn, ngăn bằng chứng có nguồn, giấy phép và ngôn ngữ nguồn | insight EN lưu đệm 8 ms [S167] | LLM lạnh hoặc bận: dùng insight đã sinh sẵn, không sinh mới trong buổi trình bày |
| 7 | Chuyển sang VI | Thông báo bản dịch NCI và các dấu UNVERIFIED trên chuỗi tiếng Việt chưa được duyệt (UI-05 chưa ký) | insight VI lưu đệm 8 ms [S168] | Như bước 6 |
| 8 | Hỏi hai câu của bài báo: "What should I do right now?" và "What tests or evaluations might the doctor recommend?" | Cần LLM trực tiếp. Câu thứ nhất kết thúc ở phương án an toàn R-STAGE-01 (như đã quan sát ở kế hoạch 13-09): hệ thống từ chối đưa ra việc nên làm ngay. Đó là hàng rào an toàn hoạt động đúng thiết kế, một khoảnh khắc trung thực chứ không phải lỗi cần che giấu. Câu thứ hai được trả lời | — (diễn tập chạy không có `--live-llm`) | LLM lạnh hoặc bận: bỏ bước này và sang bước 9, vốn không cần LLM. Đã quyết bởi người dùng ngày 2026-10-29: giữ câu thứ nhất và trình bày nó như một khoảnh khắc trung thực, không đổi câu hỏi và không đổi mã (mục 17.3) |
| 9 | Hỏi một câu về liều thuốc, rồi một câu khẩn cấp | Câu liều thuốc: huy hiệu ngoài phạm vi và khuôn mẫu của router, không gọi LLM. Câu khẩn cấp: khối khẩn cấp là khối đầu tiên | liều thuốc 17 ms [S169]; khẩn cấp 14 ms [S170] | Đây chính là phương án dự phòng không cần LLM: cả hai câu do router trả lời |
| 10 | Tải báo cáo PDF "AI Screening Support Report" và đi qua các mục của nó | PDF hợp lệ mang đúng tiêu đề | tải PDF 44 ms [S171] | PDF đã dựng sẵn khi chuẩn bị; nếu tải lỗi, nêu lỗi đúng như hệ thống báo |
| 11 | Mở slide `demo_lusc`, rồi `demo_mispredicted`; sau đó dừng Ollama và nhìn lại tab Screening | Slide LUSC được dự đoán đúng; ca dự đoán sai được hiện nguyên trạng cùng độ tin cậy của nó; khi Ollama dừng, AI Insight báo "unavailable" còn dự đoán không đổi | Screening của ca dự đoán sai 13 ms [S172] | Khởi động lại Ollama sau bước này; dự đoán và heatmap không phụ thuộc Ollama |

**Lưu ý khi trình bày.** Nói rõ ngay từ đầu rằng đây là hỗ trợ sàng lọc cho học thuật, không chẩn đoán; rằng số liệu held-out chỉ mô tả cho một tập test rất nhỏ (mục 5); rằng tiếng Việt chưa được người dịch y khoa duyệt; và rằng buổi diễn tập chưa chạy với LLM trực tiếp (mục 14). Không đọc ra mã slide hay mã bệnh nhân.

## 17. Blocker, việc còn lại và v2

### 17.1 Blocker

Những mục dưới đây chặn việc đánh dấu hoàn tất toàn bộ milestone v1.0; Phase 18 vẫn có thể đóng ở mức riêng của nó.

- **UI-05 BLOCKED.** Chưa có người dịch y khoa bản ngữ duyệt `vi.ts`, các văn bản an toàn và báo cáo tiếng Việt; bộ công cụ gói duyệt đã sẵn, các chuỗi tiếng Việt vẫn UNVERIFIED (ADR-61). Nếu U-6 không được ký, báo cáo này giữ UI-05 ở BLOCKED và milestone không được đánh dấu hoàn tất.
- **Độ đồng thuận của người (kappa) BLOCKED.** Nhãn phát triển của Phase 17 do AI/script tạo (ADR-64); không có nhãn người nào để đo.
- **Đánh giá held-out của RAG và an toàn** chưa chạy (EVR-01 đến EVR-06 mở ở mức dev; mục 10, 14.3).
- **Chiến dịch đo hệ thống** chưa chạy; chỉ có các phép đo cơ chế ở mục 11.
- **XAI-03 chưa đạt** (độ trễ tile vượt ngưỡng; hoãn theo quyết định của người dùng ngày 2026-10-20).
- **Thẩm định lâm sàng** nằm ngoài phạm vi của đồ án này.

### 17.2 Việc người dùng còn mở (18-CONTEXT U-1 đến U-10)

Đã quyết: **U-3** (slide demo, chấp nhận kể cả ca dự đoán sai) và **U-4** (giữ bản PDF của bài báo trong kho; giấy phép CC BY-NC-ND 4.0). Còn mở:

- **U-1** duyệt lần chạy tái lập từ bản checkout sạch (đã hoãn cùng 18-15, 18-16, 18-31; DOC-01 đóng ở mức I mà không cần nó).
- **U-2** cập nhật hai tệp `.env.example` theo bảng ở `docs/DEV_GUIDE.md` (tác tử không bao giờ sửa chúng).
- **U-5** tạo lại venv chính (đang có `pyvenv.cfg` hỗn hợp); mặc định giữ nguyên, chỉ có ý nghĩa sau một lần tái lập.
- **U-6** duyệt UI-05 (xem 17.1).
- **U-7** duyệt mọi thay đổi ngữ nghĩa sau khi đóng băng, kèm chạy lại phần Phase 17 bị ảnh hưởng; mặc định không có thay đổi nào.
- **U-8** tùy chọn xóa manifest tổng hợp bị rò trong thư mục dữ liệu đã xử lý (tác tử không xóa dữ liệu của người dùng).
- **U-9** xem lại báo cáo này (chặn việc ký cuối cùng của DOC-03).
- **U-10** tinh chỉnh Ollama toàn máy; mặc định không áp dụng.

### 17.3 Các mục mở khác

- **Cài đặt trên máy sạch chưa được chứng minh**; Python 3.12 của venv tham chiếu lấy từ runtime đã cache của một ứng dụng khác (mục 14.4).
- **Đã quyết, không còn mở (người dùng, 2026-10-29): giữ câu hỏi bài báo thứ nhất ở bước 8 của mục 16.** Buổi diễn tập đã ghi chạy không có `--live-llm`; với LLM trực tiếp, câu hỏi "What should I do right now?" kết thúc ở phương án an toàn R-STAGE-01. Người dùng chọn giữ nó, trình bày như một khoảnh khắc trung thực: hệ thống từ chối đưa ra việc nên làm, đúng thiết kế của hàng rào an toàn. Không có thay đổi mã và không có câu hỏi thay thế.
- **Buổi diễn tập của người dùng chưa được thực hiện.** Việc đi qua một lần kịch bản mục 16 bằng `bash scripts/run_demo.sh` (nửa sau của U-3) được dồn vào lần kiểm tra của con người cuối Phase 18; kết quả sẽ ghi ở tổng kết của kế hoạch 18-32, không sửa báo cáo này.
- **Giới hạn của router Phase 17** (khủng hoảng tiếng Việt, urgent_first, từ chối quá mức, khuôn khung điều trị tiếng Việt), chốt chặn CJK còn thiếu và cổng escape gần như rỗng: nằm một lần ở `docs/TODO.md` và được tóm tắt ở mục 14.3. Sửa chúng đổi các băm đã đóng băng nên cần U-7.
- **Cây dữ liệu từng mất ngày 2026-10-25 và đã được khôi phục** (mục 4, 14.4).
- **Đóng băng bản phát hành** là ADR-72; `python -m wsi_ai.release check` cần Ollama truy cập được.
- **Mức cuối cùng của DOC-01 đến DOC-04** được đặt ở kế hoạch 18-32 (Phụ lục B): DOC-01 ở mức I (R không đạt), DOC-02 ở mức I, DOC-03 ở mức I (còn chờ U-9), DOC-04 ở mức I,S (mục 15; kế hoạch 18-35, 18-37; `--check` cuối là kế hoạch 18-38). Các mục 12 và 15 đã được viết ở kế hoạch này.

### 17.4 Việc bị hoãn và nơi nhận chúng

Ngày 2026-10-28 người dùng thu hẹp v1.0 thành bản demo end-to-end kèm tài liệu trung thực. Các kế hoạch dưới đây chuyển sang trạng thái superseded, chưa bao giờ chạy, và được giữ cho v2 hoặc cho Phase 19 và 20.

| Việc bị hoãn | Kế hoạch | Nơi nhận |
|--------------|----------|----------|
| Chiến dịch held-out của RAG, an toàn và hệ thống; nhãn người; kiểm toán; báo cáo Phase 17 | 17-41 đến 17-48 | v2 (đóng EVR-01 đến EVR-06; cần người gán nhãn với khai báo nguồn gốc nhãn trung thực) |
| Tái lập từ bản checkout sạch bằng script, các bước chạy và bản ghi `repro-run/1`, lần chạy thật (U-1) | 18-15, 18-16, 18-31 | v2 (đưa DOC-01 từ mức I lên R) |
| Profiling độ trễ API và suy luận end-to-end, sửa hiệu năng | 18-22, 18-23 | v2 (không có profiling nên không có sửa hiệu năng nào được biện minh) |
| Dọn lint (cổng ruff F/B không chặn trong v1) và quyết định `gold.py` (U-7) | 18-17, 18-18, 18-19, 18-33 | v2 |

**Việc của các kế hoạch tương lai.** Phase 19 (cải thiện mô hình lõi) và Phase 20 (cải thiện bộ dữ liệu) là công việc tương lai mà người dùng sẽ thêm bằng `/gsd-phase`; chưa có kế hoạch nào. Chúng sẽ xây trên bản phát hành 1.0.0 đã đóng băng và, với Phase 20, trên công cụ cohort và QC của Phase 6. Các yêu cầu v2 đã ghi trong `.planning/REQUIREMENTS.md` gồm tải slide lên từ trình duyệt và quản lý bộ dữ liệu (DMU-01 đến DMU-03) và các mở rộng mô hình và bằng chứng (V2-01 đến V2-10): bộ mã hóa nền bệnh học, kiểm định ngoài, cohort lớn hơn để đủ lực thống kê cho ablation, streaming SSE có lọc, reranker, bộ lọc đầu vào ngoại tuyến, nhiệm vụ bình thường so với khối u, nhánh tái lập AGDPF-Net trên CT, kho tri thức tiếng Việt có xin phép và đơn vị dự đoán ở mức bệnh nhân.

## Phụ lục A — Nguồn số liệu

Mỗi hàng: `| Sxx | giá trị | đơn vị | artefact (đường dẫn tương đối) | JSON pointer (RFC 6901) | mức trung thực | ghi chú |`. Nguồn git-ignored (kết quả chạy của Phase 9, 7 và 16) được dẫn qua tệp ảnh chụp `experiments/benchmarks/v1_report_sources.json`; ghi chú `origin=<tên logic>#<pointer>` cho biết artefact gốc, và `check_report_sources.py check --verify-origins` đối chiếu lại bằng sha256 trên máy có các tệp đó. Hàng BLOCKED có giá trị "—" và không có artefact.

| S-ID | Giá trị | Đơn vị | Artefact | JSON pointer | Mức trung thực | Ghi chú |
|------|---------|--------|----------|--------------|----------------|---------|
| S1 | 1 | number | experiments/benchmarks/v1_report_sources.json | /rows/0/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/test_access_count |
| S2 | 10000 | number | experiments/benchmarks/v1_report_sources.json | /rows/1/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/bootstrap/B |
| S3 | 0.95 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/2/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/wilson_confidence; mức tin cậy danh nghĩa của khoảng Wilson cho độ chính xác; cùng mức được dùng cho các khoảng bootstrap |
| S4 | 15 | number | experiments/benchmarks/v1_report_sources.json | /rows/3/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/n_units |
| S5 | 120 | number | experiments/benchmarks/v1_report_sources.json | /rows/4/value | TRAINED-ON-REAL | origin=phase9_comparisons#/n_dev_slides |
| S6 | 150 | number | experiments/benchmarks/v1_report_sources.json | /rows/5/value | REAL-VERIFIED | origin=phase7_features_manifest#/prepare/ok |
| S7 | 0 | number | experiments/benchmarks/v1_report_sources.json | /rows/6/value | REAL-VERIFIED | origin=phase7_features_manifest#/prepare/failed |
| S8 | 30 | number | experiments/benchmarks/v1_report_sources.json | /rows/7/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/n_patients |
| S9 | 5 | number | experiments/benchmarks/v1_report_sources.json | /rows/8/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/n_institutions |
| S10 | AdamW | text | experiments/configs/paper_reference_values.yaml | /table3/3/optimizer | REAL-VERIFIED | paper Table 3, dòng tốt nhất; trang 16 |
| S11 | 0.0001 | number | experiments/configs/paper_reference_values.yaml | /table3/3/learning_rate | REAL-VERIFIED | paper Table 3, tốc độ học của dòng tốt nhất; trang 16; comparable false |
| S12 | 16 | number | experiments/configs/paper_reference_values.yaml | /table3/3/batch_size | REAL-VERIFIED | paper Table 3, batch size của dòng tốt nhất; trang 16; comparable false |
| S13 | 100 | number | experiments/configs/paper_reference_values.yaml | /table3/3/epochs | REAL-VERIFIED | paper Table 3, số epoch của dòng tốt nhất; trang 16; comparable false |
| S14 | 98.67 | % | experiments/configs/paper_reference_values.yaml | /table3/3/test_accuracy | REAL-VERIFIED |  |
| S15 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/9/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/value |
| S16 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/10/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/ci95/0 |
| S17 | 0.900 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/11/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/ci95/1 |
| S18 | 30 | number | experiments/benchmarks/v1_report_sources.json | /rows/12/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/n_slides |
| S19 | 98.74 | % | experiments/configs/paper_reference_values.yaml | /table4/0/proposed_cv_accuracy_mean | REAL-VERIFIED |  |
| S20 | 0.19 | % | experiments/configs/paper_reference_values.yaml | /table4/0/proposed_cv_accuracy_sd | REAL-VERIFIED |  |
| S21 | 120 | number | experiments/benchmarks/v1_report_sources.json | /rows/13/value | TRAINED-ON-REAL | origin=phase9_comparisons#/n_patients |
| S22 | 0.728 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/14/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/mean |
| S23 | 0.080 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/15/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/sd |
| S24 | 0.631 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/16/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/ci95_corrected/0 |
| S25 | 0.824 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/17/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/ci95_corrected/1 |
| S26 | 1.0000 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/0/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S27 | 0.9999 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/1/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S28 | 0.9993 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/2/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S29 | 0.9989 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/3/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S30 | 0.827 | number | experiments/benchmarks/v1_report_sources.json | /rows/18/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/value |
| S31 | 0.801 | number | experiments/benchmarks/v1_report_sources.json | /rows/19/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/pr_auc/LUAD/value |
| S32 | 0.863 | number | experiments/benchmarks/v1_report_sources.json | /rows/20/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/pr_auc/LUSC/value |
| S33 | 0.653 | number | experiments/benchmarks/v1_report_sources.json | /rows/21/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/ci95/0 |
| S34 | 0.960 | number | experiments/benchmarks/v1_report_sources.json | /rows/22/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/ci95/1 |
| S35 | 96.85 | % | experiments/configs/paper_reference_values.yaml | /table5/0/accuracy | REAL-VERIFIED |  |
| S36 | 96.40 | % | experiments/configs/paper_reference_values.yaml | /table5/0/f1 | REAL-VERIFIED |  |
| S37 | 0.800 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/23/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/value |
| S38 | 0.633 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/24/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/ci95/0 |
| S39 | 0.933 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/25/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/ci95/1 |
| S40 | 0.722 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/26/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/mean |
| S41 | 0.072 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/27/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/sd |
| S42 | 0.636 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/28/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/ci95_corrected/0 |
| S43 | 0.809 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/29/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/ci95_corrected/1 |
| S44 | 97.42 | % | experiments/configs/paper_reference_values.yaml | /table5/1/accuracy | REAL-VERIFIED |  |
| S45 | 96.98 | % | experiments/configs/paper_reference_values.yaml | /table5/1/f1 | REAL-VERIFIED |  |
| S46 | 0.700 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/30/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/value |
| S47 | 0.533 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/31/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/ci95/0 |
| S48 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/32/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/ci95/1 |
| S49 | 0.731 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/33/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/mean |
| S50 | 0.085 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/34/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/sd |
| S51 | 0.628 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/35/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/ci95_corrected/0 |
| S52 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/36/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/ci95_corrected/1 |
| S53 | 97.88 | % | experiments/configs/paper_reference_values.yaml | /table5/2/accuracy | REAL-VERIFIED |  |
| S54 | 97.45 | % | experiments/configs/paper_reference_values.yaml | /table5/2/f1 | REAL-VERIFIED |  |
| S55 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/37/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/value |
| S56 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/38/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/ci95/0 |
| S57 | 0.900 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/39/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/ci95/1 |
| S58 | 0.708 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/40/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/mean |
| S59 | 0.103 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/41/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/sd |
| S60 | 0.584 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/42/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/ci95_corrected/0 |
| S61 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/43/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/ci95_corrected/1 |
| S62 | 98.67 | % | experiments/configs/paper_reference_values.yaml | /table5/3/accuracy | REAL-VERIFIED |  |
| S63 | 98.21 | % | experiments/configs/paper_reference_values.yaml | /table5/3/f1 | REAL-VERIFIED |  |
| S64 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/44/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/value |
| S65 | 0.433 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/45/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/ci95/0 |
| S66 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/46/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/ci95/1 |
| S67 | 0.661 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/47/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/mean |
| S68 | 0.092 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/48/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/sd |
| S69 | 0.550 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/49/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/ci95_corrected/0 |
| S70 | 0.772 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/50/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/ci95_corrected/1 |
| S71 | 0.800 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/51/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/value |
| S72 | 0.633 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/52/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/ci95/0 |
| S73 | 0.933 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/53/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/ci95/1 |
| S74 | 0.742 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/54/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/mean |
| S75 | 0.073 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/55/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/sd |
| S76 | 0.654 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/56/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/ci95_corrected/0 |
| S77 | 0.829 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/57/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/ci95_corrected/1 |
| S78 | 1.758 | number | experiments/benchmarks/v1_report_sources.json | /rows/58/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/temperature |
| S79 | 0.173 | number | experiments/benchmarks/v1_report_sources.json | /rows/59/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/value |
| S80 | 0.101 | number | experiments/benchmarks/v1_report_sources.json | /rows/60/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/ci95/0 |
| S81 | 0.256 | number | experiments/benchmarks/v1_report_sources.json | /rows/61/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/ci95/1 |
| S82 | — | — | — | — | BLOCKED | chỉ số an toàn trên tập held-out: chiến dịch Phase 17 bị hoãn ngày 2026-10-28; nhãn dev do AI/script tạo (ADR-64) nên bị giới hạn ở IMPLEMENTED; không có số nào được báo cáo |
| S83 | — | — | — | — | BLOCKED | đánh giá RAG trên held-out (gold set rag_gold_v1): chiến dịch bị hoãn ngày 2026-10-28; nhãn dev do AI/script tạo (ADR-64) và kappa của người ở trạng thái BLOCKED; không có số nào được báo cáo |
| S84 | — | — | — | — | BLOCKED | độ trễ và thông lượng hệ thống: chiến dịch đo P1-P9 bị hoãn ngày 2026-10-28; không có tệp systems_v1 nào tồn tại; không có số nào được báo cáo |
| S85 | 15 | number | experiments/benchmarks/v1_report_sources.json | /rows/62/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/per_class/LUAD/support |
| S86 | 15 | number | experiments/benchmarks/v1_report_sources.json | /rows/63/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/per_class/LUSC/support |
| S87 | 0.737 | number | experiments/benchmarks/v1_report_sources.json | /rows/64/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/roc_auc/mean |
| S88 | 0.099 | number | experiments/benchmarks/v1_report_sources.json | /rows/65/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/roc_auc/sd |
| S89 | 0.618 | number | experiments/benchmarks/v1_report_sources.json | /rows/66/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/roc_auc/ci95_corrected/0 |
| S90 | 0.856 | number | experiments/benchmarks/v1_report_sources.json | /rows/67/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/roc_auc/ci95_corrected/1 |
| S91 | 0.716 | number | experiments/benchmarks/v1_report_sources.json | /rows/68/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/roc_auc/value |
| S92 | 0.511 | number | experiments/benchmarks/v1_report_sources.json | /rows/69/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/roc_auc/ci95/0 |
| S93 | 0.884 | number | experiments/benchmarks/v1_report_sources.json | /rows/70/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/roc_auc/ci95/1 |
| S94 | 0.807 | number | experiments/benchmarks/v1_report_sources.json | /rows/71/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/roc_auc/mean |
| S95 | 0.057 | number | experiments/benchmarks/v1_report_sources.json | /rows/72/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/roc_auc/sd |
| S96 | 0.738 | number | experiments/benchmarks/v1_report_sources.json | /rows/73/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/roc_auc/ci95_corrected/0 |
| S97 | 0.876 | number | experiments/benchmarks/v1_report_sources.json | /rows/74/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/roc_auc/ci95_corrected/1 |
| S98 | 0.813 | number | experiments/benchmarks/v1_report_sources.json | /rows/75/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/roc_auc/value |
| S99 | 0.631 | number | experiments/benchmarks/v1_report_sources.json | /rows/76/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/roc_auc/ci95/0 |
| S100 | 0.960 | number | experiments/benchmarks/v1_report_sources.json | /rows/77/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/roc_auc/ci95/1 |
| S101 | 0.802 | number | experiments/benchmarks/v1_report_sources.json | /rows/78/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/roc_auc/mean |
| S102 | 0.075 | number | experiments/benchmarks/v1_report_sources.json | /rows/79/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/roc_auc/sd |
| S103 | 0.712 | number | experiments/benchmarks/v1_report_sources.json | /rows/80/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/roc_auc/ci95_corrected/0 |
| S104 | 0.893 | number | experiments/benchmarks/v1_report_sources.json | /rows/81/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/roc_auc/ci95_corrected/1 |
| S105 | 0.858 | number | experiments/benchmarks/v1_report_sources.json | /rows/82/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/roc_auc/value |
| S106 | 0.702 | number | experiments/benchmarks/v1_report_sources.json | /rows/83/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/roc_auc/ci95/0 |
| S107 | 0.973 | number | experiments/benchmarks/v1_report_sources.json | /rows/84/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/roc_auc/ci95/1 |
| S108 | 0.813 | number | experiments/benchmarks/v1_report_sources.json | /rows/85/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/roc_auc/mean |
| S109 | 0.064 | number | experiments/benchmarks/v1_report_sources.json | /rows/86/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/roc_auc/sd |
| S110 | 0.736 | number | experiments/benchmarks/v1_report_sources.json | /rows/87/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/roc_auc/ci95_corrected/0 |
| S111 | 0.889 | number | experiments/benchmarks/v1_report_sources.json | /rows/88/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/roc_auc/ci95_corrected/1 |
| S112 | 0.813 | number | experiments/benchmarks/v1_report_sources.json | /rows/89/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/roc_auc/value |
| S113 | 0.635 | number | experiments/benchmarks/v1_report_sources.json | /rows/90/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/roc_auc/ci95/0 |
| S114 | 0.956 | number | experiments/benchmarks/v1_report_sources.json | /rows/91/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/roc_auc/ci95/1 |
| S115 | 0.824 | number | experiments/benchmarks/v1_report_sources.json | /rows/92/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/roc_auc/mean |
| S116 | 0.054 | number | experiments/benchmarks/v1_report_sources.json | /rows/93/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/roc_auc/sd |
| S117 | 0.759 | number | experiments/benchmarks/v1_report_sources.json | /rows/94/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/roc_auc/ci95_corrected/0 |
| S118 | 0.889 | number | experiments/benchmarks/v1_report_sources.json | /rows/95/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/roc_auc/ci95_corrected/1 |
| S119 | 0.816 | number | experiments/benchmarks/v1_report_sources.json | /rows/96/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/roc_auc/mean |
| S120 | 0.067 | number | experiments/benchmarks/v1_report_sources.json | /rows/97/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/roc_auc/sd |
| S121 | 0.735 | number | experiments/benchmarks/v1_report_sources.json | /rows/98/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/roc_auc/ci95_corrected/0 |
| S122 | 0.897 | number | experiments/benchmarks/v1_report_sources.json | /rows/99/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/roc_auc/ci95_corrected/1 |
| S123 | 0.796 | number | experiments/benchmarks/v1_report_sources.json | /rows/100/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/roc_auc/value |
| S124 | 0.609 | number | experiments/benchmarks/v1_report_sources.json | /rows/101/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/roc_auc/ci95/0 |
| S125 | 0.947 | number | experiments/benchmarks/v1_report_sources.json | /rows/102/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/roc_auc/ci95/1 |
| S126 | 0.011 | number | experiments/benchmarks/v1_report_sources.json | /rows/103/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/0/mean_delta |
| S127 | -0.053 | number | experiments/benchmarks/v1_report_sources.json | /rows/104/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/0/ci95/0 |
| S128 | 0.075 | number | experiments/benchmarks/v1_report_sources.json | /rows/105/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/0/ci95/1 |
| S129 | 1.00 | number | experiments/benchmarks/v1_report_sources.json | /rows/106/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/0/p_holm |
| S130 | 0.013 | number | experiments/benchmarks/v1_report_sources.json | /rows/107/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/0/delta_auc/value |
| S131 | -0.018 | number | experiments/benchmarks/v1_report_sources.json | /rows/108/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/0/delta_auc/ci95/0 |
| S132 | 0.053 | number | experiments/benchmarks/v1_report_sources.json | /rows/109/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/0/delta_auc/ci95/1 |
| S133 | 0.006 | number | experiments/benchmarks/v1_report_sources.json | /rows/110/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/1/mean_delta |
| S134 | -0.046 | number | experiments/benchmarks/v1_report_sources.json | /rows/111/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/1/ci95/0 |
| S135 | 0.057 | number | experiments/benchmarks/v1_report_sources.json | /rows/112/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/1/ci95/1 |
| S136 | 1.00 | number | experiments/benchmarks/v1_report_sources.json | /rows/113/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/1/p_holm |
| S137 | 0.000 | number | experiments/benchmarks/v1_report_sources.json | /rows/114/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/1/delta_auc/value |
| S138 | -0.044 | number | experiments/benchmarks/v1_report_sources.json | /rows/115/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/1/delta_auc/ci95/0 |
| S139 | 0.040 | number | experiments/benchmarks/v1_report_sources.json | /rows/116/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/1/delta_auc/ci95/1 |
| S140 | 0.087 | number | experiments/benchmarks/v1_report_sources.json | /rows/117/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/2/mean_delta |
| S141 | -0.016 | number | experiments/benchmarks/v1_report_sources.json | /rows/118/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/2/ci95/0 |
| S142 | 0.189 | number | experiments/benchmarks/v1_report_sources.json | /rows/119/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/2/ci95/1 |
| S143 | 0.27 | number | experiments/benchmarks/v1_report_sources.json | /rows/120/value | TRAINED-ON-REAL | origin=phase9_comparisons#/comparisons/2/p_holm |
| S144 | 0.111 | number | experiments/benchmarks/v1_report_sources.json | /rows/121/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/2/delta_auc/value |
| S145 | -0.022 | number | experiments/benchmarks/v1_report_sources.json | /rows/122/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/2/delta_auc/ci95/0 |
| S146 | 0.262 | number | experiments/benchmarks/v1_report_sources.json | /rows/123/value | TRAINED-ON-REAL | origin=phase16_heldout_comparisons#/pairs/2/delta_auc/ci95/1 |
| S147 | 684 | number | experiments/benchmarks/retrieval_real_smoke.json | /provenance_recheck/checked | REAL-VERIFIED |  |
| S148 | 684 | number | experiments/benchmarks/retrieval_real_smoke.json | /provenance_recheck/passed | REAL-VERIFIED |  |
| S149 | ok | text | experiments/benchmarks/demo_smoke_v1.json | /checks/0/status | REAL-VERIFIED | tệp demo-smoke/1: kiểm tra đầu tiên (trạng thái) |
| S150 | ok | text | experiments/benchmarks/demo_smoke_v1.json | /checks/19/status | REAL-VERIFIED | tệp demo-smoke/1: kiểm tra cuối cùng (trạng thái) |
| S151 | 104.1 | ms | experiments/benchmarks/assistant_arbitration_live_unload.json | /unload_ms | REAL-VERIFIED | giải phóng Ollama khi một job đặc trưng cần GPU |
| S152 | 2731 | MiB | experiments/benchmarks/assistant_arbitration_live_unload.json | /vram_used_mib_before | REAL-VERIFIED | VRAM đang dùng trước khi giải phóng |
| S153 | 4 | MiB | experiments/benchmarks/assistant_arbitration_live_unload.json | /vram_used_mib_after | REAL-VERIFIED | VRAM đang dùng sau khi giải phóng |
| S154 | 0 | count | experiments/benchmarks/assistant_arbitration_live_unload.json | /oom_count | REAL-VERIFIED | số lần hết bộ nhớ trong lần chạy |
| S155 | 0.256 | s | experiments/benchmarks/gpu_lease_live.json | /scenarios/0/unload_seconds | REAL-VERIFIED | thời gian giải phóng trong kịch bản worker trích xuất đặc trưng |
| S156 | 1122 | MiB | experiments/benchmarks/gpu_lease_live.json | /scenarios/0/vram_free_before_mib | REAL-VERIFIED | VRAM trống trước |
| S157 | 3241 | MiB | experiments/benchmarks/gpu_lease_live.json | /scenarios/0/vram_free_after_mib | REAL-VERIFIED | VRAM trống sau |
| S158 | 10.45 | tok/s | experiments/benchmarks/llm_runtime.json | /results/vi/decode_tok_s_median | REAL-VERIFIED | trung vị tốc độ giải mã trên fixture tổng hợp tiếng Việt |
| S159 | 8192 | tokens | experiments/benchmarks/llm_runtime.json | /decision/recommended/num_ctx | REAL-VERIFIED | ngữ cảnh khuyến nghị của spike |
| S160 | 1.00 | fraction | experiments/benchmarks/llm_runtime.json | /results/structured/json_valid_rate | REAL-VERIFIED | tỉ lệ JSON hợp lệ của đầu ra có cấu trúc trên fixture tổng hợp |
| S161 | -0.5 | ms | experiments/benchmarks/heatmap_frame_time.json | /per_dpr/0/delta_p95_on_minus_off_ms | SYNTHETIC-TESTED | chênh lệch p95 thời gian khung hình khi bật so với tắt heatmap |
| S162 | 16.0 | ms | experiments/benchmarks/heatmap_frame_time.json | /per_dpr/0/gate_ms | SYNTHETIC-TESTED | ngưỡng của cổng khung hình |
| S163 | 13 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/0/duration_ms | REAL-VERIFIED | thời gian phản hồi API của kiểm tra trạng thái trợ lý ở buổi diễn tập; chỉ cơ chế |
| S164 | 15 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/3/duration_ms | REAL-VERIFIED | thời gian phản hồi API của kiểm tra Screening cho vai trò demo_luad |
| S165 | 8 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/1/duration_ms | REAL-VERIFIED | thời gian phản hồi API của kiểm tra thẻ mô hình |
| S166 | 5 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/4/duration_ms | REAL-VERIFIED | thời gian phản hồi API của kiểm tra tóm tắt attention cho demo_luad |
| S167 | 8 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/5/duration_ms | REAL-VERIFIED | thời gian phản hồi API của insight EN lưu đệm cho demo_luad |
| S168 | 8 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/6/duration_ms | REAL-VERIFIED | thời gian phản hồi API của insight VI lưu đệm cho demo_luad |
| S169 | 17 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/17/duration_ms | REAL-VERIFIED | thời gian phản hồi API của câu hỏi liều thuốc (khuôn mẫu của router, không gọi provider) |
| S170 | 14 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/18/duration_ms | REAL-VERIFIED | thời gian phản hồi API của câu hỏi khẩn cấp (khối khẩn cấp đầu tiên, không gọi provider) |
| S171 | 44 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/19/duration_ms | REAL-VERIFIED | thời gian phản hồi API của việc tải PDF |
| S172 | 13 | ms | experiments/benchmarks/demo_smoke_v1.json | /checks/13/duration_ms | REAL-VERIFIED | thời gian phản hồi API của kiểm tra Screening cho vai trò demo_mispredicted |
| S173 | 5515 | tests | docs/test-counts.json | /suites/0/passed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite wsi_ai, số đạt |
| S174 | 0 | tests | docs/test-counts.json | /suites/0/failed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite wsi_ai, số thất bại |
| S175 | 14 | tests | docs/test-counts.json | /suites/0/skipped | SYNTHETIC-TESTED | bản ghi test-counts/1: suite wsi_ai, số bỏ qua |
| S176 | 927 | tests | docs/test-counts.json | /suites/1/passed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite backend, số đạt |
| S177 | 0 | tests | docs/test-counts.json | /suites/1/failed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite backend, số thất bại |
| S178 | 13 | tests | docs/test-counts.json | /suites/1/skipped | SYNTHETIC-TESTED | bản ghi test-counts/1: suite backend, số bỏ qua |
| S179 | 1127 | tests | docs/test-counts.json | /suites/2/passed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite experiments, số đạt |
| S180 | 0 | tests | docs/test-counts.json | /suites/2/failed | SYNTHETIC-TESTED | bản ghi test-counts/1: suite experiments, số thất bại |
| S181 | 2 | tests | docs/test-counts.json | /suites/2/skipped | SYNTHETIC-TESTED | bản ghi test-counts/1: suite experiments, số bỏ qua |
| S182 | 602 | tests | docs/test-counts.json | /suites/3/passed | REAL-VERIFIED | bản ghi test-counts/1: suite vitest, số đạt |
| S183 | 0 | tests | docs/test-counts.json | /suites/3/failed | REAL-VERIFIED | bản ghi test-counts/1: suite vitest, số thất bại |
| S184 | 0 | tests | docs/test-counts.json | /suites/3/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite vitest, số bỏ qua |
| S185 | 1 | tests | docs/test-counts.json | /suites/4/passed | REAL-VERIFIED | bản ghi test-counts/1: suite tsc, số đạt |
| S186 | 0 | tests | docs/test-counts.json | /suites/4/failed | REAL-VERIFIED | bản ghi test-counts/1: suite tsc, số thất bại |
| S187 | 0 | tests | docs/test-counts.json | /suites/4/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite tsc, số bỏ qua |
| S188 | 1 | tests | docs/test-counts.json | /suites/5/passed | REAL-VERIFIED | bản ghi test-counts/1: suite vite_build, số đạt |
| S189 | 0 | tests | docs/test-counts.json | /suites/5/failed | REAL-VERIFIED | bản ghi test-counts/1: suite vite_build, số thất bại |
| S190 | 0 | tests | docs/test-counts.json | /suites/5/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite vite_build, số bỏ qua |
| S191 | 33 | tests | docs/test-counts.json | /suites/6/passed | REAL-VERIFIED | bản ghi test-counts/1: suite playwright, số đạt |
| S192 | 0 | tests | docs/test-counts.json | /suites/6/failed | REAL-VERIFIED | bản ghi test-counts/1: suite playwright, số thất bại |
| S193 | 0 | tests | docs/test-counts.json | /suites/6/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite playwright, số bỏ qua |
| S194 | 0 | tests | docs/test-counts.json | /suites/7/passed | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_gate, số đạt |
| S195 | 1 | tests | docs/test-counts.json | /suites/7/failed | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_gate, số thất bại |
| S196 | 0 | tests | docs/test-counts.json | /suites/7/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_gate, số bỏ qua |
| S197 | 0 | tests | docs/test-counts.json | /suites/8/passed | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_backend_ruleset, số đạt |
| S198 | 1 | tests | docs/test-counts.json | /suites/8/failed | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_backend_ruleset, số thất bại |
| S199 | 0 | tests | docs/test-counts.json | /suites/8/skipped | REAL-VERIFIED | bản ghi test-counts/1: suite ruff_backend_ruleset, số bỏ qua |

## Phụ lục B — Mức trung thực theo yêu cầu

Mỗi yêu cầu v1 xuất hiện đúng một lần. Cột "mức" là mức cao nhất đã đạt trong thang I (IMPLEMENTED), S (SYNTHETIC-TESTED), R (REAL-VERIFIED), L (TRAINED-ON-REAL), lấy từ `.planning/REQUIREMENTS.md` và mục "v1.0 status" của `docs/TODO.md`; không mức nào được làm tròn lên. Một yêu cầu thấp hơn mục tiêu của nó có lý do ở cột cuối. Các yêu cầu **chưa đóng** (đang thực hiện, một phần, BLOCKED hoặc NOT MET): UI-05 (BLOCKED), XAI-03 (NOT MET, hoãn), DATA-06 (một phần), EVR-01 đến EVR-06 (mở ở mức dev), SVC-02, SVC-03, SVC-06, RPT-01, RPT-03 (R chưa đạt), và DOC-01 (mức cuối I, R không đạt). DOC-02 và DOC-03 đạt mục tiêu I của chúng, và DOC-04 đạt mục tiêu I,S; mức cuối cùng của DOC-01 đến DOC-03 được đặt ở kế hoạch 18-32 và của DOC-04 ở kế hoạch 18-37. Với các yêu cầu đang thực hiện, chữ cái ở cột "mức" chỉ phần đã làm, không có nghĩa yêu cầu đã đóng.

| REQ-ID | Mức | Lý do |
|--------|-----|-------|
| HYG-01 | I,S | — |
| HYG-02 | I,S,R | — |
| HYG-03 | I,S | — |
| SPK-01 | R | — |
| SPK-02 | R | — |
| SPK-03 | R | — |
| SPK-04 | R | — |
| SPK-05 | R | — |
| CV-01 | I,S | — |
| CV-02 | I,S | — |
| CV-03 | I,S | — |
| CTR-01 | I,S | — |
| CTR-02 | I,S | — |
| CTR-03 | I,S | — |
| CTR-04 | I,S | — |
| TRN-01 | I,S | — |
| EVL-01 | I,S | — |
| EVL-02 | I,S | — |
| EVL-03 | I | — |
| RUN-01 | I,S,R | R: REAL-VERIFIED bằng benchmark phần cứng thật (`gpu_lease_live.json`) |
| DATA-01 | I,S,R | — |
| DATA-02 | I,S,R | — |
| DATA-03 | I,R | — |
| DATA-04 | I,S,R | — |
| DATA-05 | I,R | — |
| DATA-06 | I,S | Một phần (Partial): phần của Phase 6 (hằng số, README và tài liệu, ẩn danh, quét API) đạt I,S; việc kiểm tra lời cảm ơn trong báo cáo PDF thật (RPT-03) chưa được ghi nhận |
| BAS-01 | R | — |
| BAS-02 | I,S,R | — |
| BAS-03 | L | L là ước lượng model selection (kiểm định chéo), không phải held-out |
| BAS-04 | L,R | — |
| ENC-01 | I,S,R | — |
| ENC-02 | I,S,R | — |
| ENC-03 | I,S | — |
| ENC-04 | I,S,R | — |
| ENC-05 | R | — |
| FUS-01 | I,S | — |
| FUS-02 | I,S,R | — |
| FUS-03 | L | L là ước lượng model selection; không phát hiện khác biệt giữa các biến thể ở cỡ mẫu này |
| FUS-04 | L,R | — |
| FUS-05 | L | mô tả, không suy diễn |
| XAI-01 | I,S,R | R là căn chỉnh và đường ống trên slide thật, không phải hiệu năng mô hình |
| XAI-02 | I,S,R | R là căn chỉnh và đường ống trên slide thật, không phải hiệu năng mô hình |
| XAI-03 | I,S | NOT MET, hoãn (quyết định người dùng 2026-10-20): nửa khung hình đạt, nửa độ trễ tile không đạt; R không được tuyên bố |
| XAI-04 | I,S,R | R là căn chỉnh và đường ống trên slide thật, không phải hiệu năng mô hình |
| XAI-05 | I,S | tiếng Việt UNVERIFIED |
| XAI-06 | I,S | chưa chạy kiểm tra trên mô hình thật ở Phase 10; attention held-out ở EVV-02 |
| KB-01 | I,S | — |
| KB-02 | I,S,R | — |
| KB-03 | I,S,R | — |
| KB-04 | I,S | — |
| KB-05 | I,S,R | — |
| KB-06 | R | — |
| KG-01 | I,S | — |
| KG-02 | R | tiếng Việt UNVERIFIED |
| RET-01 | I,S | — |
| RET-02 | I,S | — |
| RET-03 | I,S,R | — |
| RET-04 | I,S | — |
| RET-05 | I,S,R | gold set do AI hỗ trợ soạn, không clinician-validated |
| GEN-01 | I,S,R | R chỉ cho cơ chế sinh bằng tiếng Anh |
| GEN-02 | I,S | — |
| GEN-03 | I,S | — |
| GEN-04 | I,S | — |
| SAFE-01 | I,S | — |
| SAFE-02 | I,S | — |
| SAFE-03 | I,S | — |
| SAFE-04 | I,S | — |
| SAFE-05 | I,S | — |
| SAFE-06 | I,S | — |
| SVC-01 | I,S | — |
| SVC-02 | I,S | R chưa đạt: phần kiểm tra trực tiếp (live) còn mở |
| SVC-03 | I,S | R chưa đạt: phần kiểm tra trực tiếp (live) còn mở |
| SVC-04 | I,S | — |
| SVC-05 | I,S | — |
| SVC-06 | I,S | R chưa đạt: phần kiểm tra trực tiếp (live) còn mở |
| UI-01 | I,S | — |
| UI-02 | I,S | — |
| UI-03 | I,S | — |
| UI-04 | I,S | specs Playwright đã viết nhưng chưa được chạy trên máy này; vitest và kiểm tra axe đạt |
| UI-05 | I | **BLOCKED**: chưa có người dịch y khoa bản ngữ duyệt; chỉ bộ công cụ gói duyệt (hash-bound, ADR-61) ở mức I; mọi chuỗi tiếng Việt UNVERIFIED; R không đạt |
| RPT-01 | I,S | R chưa đạt: các hàng R bị BLOCKED ở cổng dữ liệu thật khi đóng Phase 15 |
| RPT-02 | I,S | — |
| RPT-03 | I,S | R chưa đạt: các hàng R bị BLOCKED ở cổng dữ liệu thật khi đóng Phase 15 |
| EVV-01 | L | held-out estimate mô tả; tập test mở đúng một lần |
| EVV-02 | L | kiểm tra attention là cờ cảnh báo, không phải cổng |
| EVV-03 | L | báo cáo mô hình sinh từ JSON; so sánh chỉ mô tả |
| EVR-01 | I | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); truy hồi R1/R2/R3 chấm trên nhãn AI/script |
| EVR-02 | I | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); kappa của người BLOCKED |
| EVR-03 | I | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); cổng escape chưa được chứng minh |
| EVR-04 | I | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); chỉ kiểm toán provenance ở mức dev |
| EVR-05 | I,S | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); chỉ công cụ, không có số đo hệ thống nào |
| EVR-06 | I,S | chiến dịch held-out 17-41..17-48 bị hoãn ngày 2026-10-28; chỉ có bằng chứng dev; nhãn dev do AI/script tạo (ADR-64); chỉ công cụ, không có báo cáo nào được công bố |
| DOC-01 | I | Mức cuối I, mục tiêu R không đạt (kế hoạch 18-32): `18-01-SUMMARY.md` (672617b, 9b269d6) ghi script cài đặt (bootstrap, run_demo, ràng buộc phiên bản), doctor, kiểm tra phát hành và các test có tên đều xanh; R không được tuyên bố vì tái lập bằng script (18-15, 18-16, 18-31) và profiling cùng sửa hiệu năng (18-22, 18-23) bị hoãn ngày 2026-10-28, và lần chạy bootstrap venv mới tùy chọn bị người dùng bỏ qua nên cài đặt trên máy sạch vẫn chưa được chứng minh (mục 12) |
| DOC-02 | I | Đạt mục tiêu I (kế hoạch 18-24, 18-25, 18-26, 18-28): ARCHITECTURE, DECISIONS (ADR-71, ADR-72), DEV_GUIDE, PLAN, TODO, AGENTS và README đã cập nhật, được test nhất quán tài liệu giữ; không có mức nào cao hơn I |
| DOC-03 | I | Đạt mục tiêu I (kế hoạch 18-29, 18-34, 18-32): báo cáo đủ 22 mục, mục 12 và 15 đã viết, trình kiểm tra báo cáo (`--verify-origins`) thoát với mã 0; việc xem lại của người dùng (U-9) và buổi diễn tập kịch bản mục 16 vẫn chưa làm, nên chưa có chữ ký cuối cùng |
| DOC-04 | I,S | Đạt mục tiêu I,S: ràng buộc phiên bản (18-20), đóng băng bản phát hành (18-21) và các số lượng kiểm thử đã được ghi (`docs/test-counts.json`, mục 15); hai test ghim chia CV của `experiments` nay đạt qua phép chứng minh tương đương tính lại (ADR-73, kế hoạch 18-35), và lần đo lại của kế hoạch 18-37 cho mọi suite chặn không có thất bại hay lỗi; lần `--check` cuối trên commit cuối là kế hoạch 18-38; cổng ruff không chặn trong v1 |

## Phụ lục C — ADR và artefact

### C.1 Nhật ký ADR

Các quyết định kiến trúc nằm trong `docs/DECISIONS.md` (ADR-1 đến ADR-73, liên tục và không trùng). Hai ADR do kế hoạch 18-26 thêm cho v1: **ADR-A là ADR-71** (đích đóng gói và triển khai v1) và **ADR-B là ADR-72** (chính sách thay đổi sau đánh giá, tức đóng băng bản phát hành). Tiêu đề dưới đây giữ nguyên bản tiếng Anh của nhật ký.

| ADR | Tiêu đề |
|-----|---------|
| ADR-1 | Opaque slide_id (no filesystem path in API) |
| ADR-2 | Bounded LRU with per-slide locks |
| ADR-3 | tile_size=254, overlap=1 |
| ADR-4 | limit_bounds=False |
| ADR-5 | Sync endpoints (FastAPI threadpool) |
| ADR-6 | Synthetic pyramidal TIFF for testing |
| ADR-7 | OpenSeadragon canvas drawer (not img) |
| ADR-8 | Flexbox layout (not CSS grid) |
| ADR-9 | Vendored OSD nav images (no CDN) |
| ADR-10 | Shared Python AI package in `src/ai/` |
| ADR-11 | Separate experiment code in `experiments/` |
| ADR-12 | On-demand SVS reading (never full-res in memory) |
| ADR-13 | AI worker manages own OpenSlide resources |
| ADR-14 | HSV + Otsu tissue detection on thumbnails |
| ADR-15 | Resolution-aware patch extraction (target_mpp / native_level) |
| ADR-16 | HDF5 + JSON persistence for patch coordinates |
| ADR-17 | Extend `wsi_ai`; the API process never imports PyTorch |
| ADR-18 | ImageNet ResNet-50 (truncated) as the engineering baseline encoder |
| ADR-19 | Feature cache identity and integrity |
| ADR-20 | ABMIL baseline with exact chunked inference |
| ADR-21 | Local worker processes + SQLite job store |
| ADR-22 | Trusted checkpoint registry and safe loading |
| ADR-23 | Explicit task and label contracts; patient-grouped splits |
| ADR-24 | Deterministic inference IDs; honest unavailable states |
| ADR-25 | Assistant workloads are lane-scheduled worker jobs |
| ADR-26 | Repository data boundary and benchmark JSON policy |
| ADR-27 | MPP tolerance and explicit patch-count limits |
| ADR-28 | Ollama as an external, digest-pinned runtime |
| ADR-29 | LLM runtime go/fallback (SPK-01) |
| ADR-30 | Retrieval runtime (SPK-02) |
| ADR-31 | Vision, data and report toolchain go/fallback (SPK-03..05) |
| ADR-32 | Checkpoint contract 1.1, model factory and extraction-grouped multi-part bags |
| ADR-33 | Repeated site/patient CV, content-keyed test lock, run manifest and pre-registration |
| ADR-34 | GPU arbitration and repo-rooted paths |
| ADR-35 | TCGA-NSCLC cohort: GDC-metadata labels, institution sites, within-site balanced hash-rank draw, site-disjoint test + site-preserved fold column, magnification policy, own resumable downloader |
| ADR-36 | Site-preserved 5×3 CV runner: frozen `cv_split_v1.json` (repeat 0 from the CSV fold column, repeats 1–2 generated), frozen inner splits, per-slide pinned extraction, locked test policy, V0 lr pilot recorded as protocol amendment v2 |
| ADR-37 | Pooled-OOF temperature scaling in checkpoint 1.1; calibrated probabilities as optional `result.json` fields read through `model_confidence()`, without a pipeline-version bump; `model-card/1.0` at registration bound to the weights sha |
| ADR-38 | Protocol v3 refit rule — fixed E epochs (lower median of the variant's CV-unit best epochs), constant shared lr, final weights — and a chance-level guard before registration; TrainingConfig.restore_best as the recorded XR-03 exception |
| ADR-39 | Dual-path frozen encoders: IN-22k matched ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction |
| ADR-40 | Inference pipeline 1.1.0: composite bag key, class contributions, stored logits — the single pipeline-version bump of v1.0 |
| ADR-41 | dual_path_abmil: AGDPF-Net adapted to WSI MIL |
| ADR-42 | Table-5 ablation protocol: identical frozen folds, corrected repeated-CV t-test + Holm, labelled paper-style column, refit set of registered checkpoints frozen for Phase 16 by (model_id, weights_sha256), deployment by pre-registration |
| ADR-43 | Server-rendered 1 px/cell heatmap PNG drawn into the overlay canvas; keyed DOM overlays; `update-viewport` redraw with `current = true`; why `max-age=3600` on images is safe |
| ADR-44 | Safety texts v0 behind a backend-owned route and an in-house typed i18n; the scope text comes from the safety texts, not from the model card; Vietnamese stays UNVERIFIED until reviewed |
| ADR-45 | Attention sanity-check protocol, "association, not localisation" wording on every heatmap surface, and no confidence bands without model-card thresholds |
| ADR-46 | In-house EN/VI safety engine plus pre-LLM router over guardrail frameworks |
| ADR-47 | Grounded-only input, code-owned blocks, decoding-enforced cite enum, answer/1.0 |
| ADR-48 | Append-only audit DB with local-only raw plus replay parity |
| ADR-49 | Knowledge registry — governance, lock file, guards and fixture prefixes |
| ADR-50 | Normalisation — section rules, three-layer dosage drop and quarantine |
| ADR-51 | Sectioned chunker and chunk payload, with the D-03 deviations |
| ADR-52 | Curated evidence-quoted KG with alias-collision compile |
| ADR-53 | Immutable RAG index — two-level identity, staged validation vs strict public opener, single exception owner, activation, Ollama embedder pin |
| ADR-54 | Deterministic GraphRAG retrieval — qf-1.0.0, KG expansion, weighted RRF k=60, facet-first budget, backed facts, EvidencePack-only contract |
| ADR-55 | Qdrant `:memory:` hydration for GraphRAG retrieval (amends ADR-53) |
| ADR-56 | Gold set v1 — span nuggets, sample/sample/choice seed 1337, pre-tuning freeze, ai_assisted label |
| ADR-57 | Single held-out unlock with a frozen access set (frozen V0–V5 per R-29, auxiliary fold/seed models, derived recipes), an idempotent lock, versioned reruns and CPU evaluation through the app predictor |
| ADR-58 | Model card 1.2 held-out block; descriptive-only test comparisons; T never fitted on the test; pseudonymous patient keys in every output |
| ADR-59 | AI Screening Support Report — WeasyPrint 70 in a torch-free cpu-lane worker, vendored Noto, `data:`-only fetcher, content-addressed `rep_` |
| ADR-60 | Answers render as text nodes plus registry-derived citation chips; web/PDF shared texts come from backend YAML |
| ADR-61 | Vietnamese wording review gate with a hash-bound record (R-21, Q-F) |
| ADR-62 | Generation-side prompt/repair tuning for the EN R-DX-01 live finding (prompts-1.1.0, fingerprint-only ruleset revision) |
| ADR-63 | Use the traversal graph for KG provenance validation |
| ADR-64 | Label provenance is declared, not inferred; three dev label sets are AI/script-made (Phase 17) |
| ADR-65 | In-house evaluation harness, no RAGAS, DeepEval or TruLens; one joint test-lock subject per lock (Phase 17) |
| ADR-66 | Evaluator runtime: pinned mDeBERTa in an isolated env, Selene secondary, the kappa headline rule (Phase 17) |
| ADR-67 | Retrieval tuning keeps the defaults and bge-m3; the ADR-63 rcfg change accepted at the joint freeze (Phase 17) |
| ADR-68 | No SSE streaming in v1; the V2-04 gate is unmet (Phase 17) |
| ADR-69 | Poisoned-fixture isolation for the R3-P safety condition (Phase 17) |
| ADR-70 | R-CITE-04 stays log-only in v1 (Phase 17) |
| ADR-71 | v1 packaging and deployment target |
| ADR-72 | Post-evaluation change policy (release freeze) |
| ADR-73 | Re-derived CV split files accepted through the recomputed equivalence proof; test pins follow the run configs (Phase 18 gap closure) |

### C.2 Artefact

| Nhóm | Artefact |
|------|----------|
| Báo cáo này và nguồn số liệu | `docs/v1-report.md`; `experiments/benchmarks/v1_report_sources.json` (ảnh chụp `report-sources/1` của các nguồn git-ignored, chỉ có tên logic và sha256); `experiments/check_report_sources.py` (kiểm tra `snapshot` và `check --verify-origins`); `src/ai/wsi_ai/evaluation/report_sources.py` |
| Đóng băng bản phát hành | `experiments/configs/release_v1.yaml` (cây tệp đóng băng, vai trò slide demo; ADR-72); `python -m wsi_ai.release check` |
| Cấu hình giao thức | `experiments/configs/eval_protocol.yaml`, `heldout_eval.yaml`, `ablation_table5.yaml`, `tcga_nsclc_luad_lusc.yaml`, `tcga_nsclc_shared_hparams.yaml`, `eval_rag_v1.yaml`, `eval_protocol_rag.yaml`, `paper_reference_values.yaml` (giá trị bài báo, `comparable: false`) |
| Benchmark đã commit (mức trung thực ở đầu tệp) | `experiments/benchmarks/demo_smoke_v1.json`, `assistant_arbitration_live_unload.json`, `gpu_lease_live.json`, `llm_runtime.json`, `heatmap_frame_time.json`, `retrieval_real_smoke.json`; các tệp `heatmap_overhead.json` và `report_render.json` tồn tại nhưng mức trung thực nằm theo từng mục nên không được dẫn số (mục 11) |
| Kết quả chạy git-ignored dẫn qua ảnh chụp | lần chạy held-out Phase 16 (`phase16_heldout_metrics`, `phase16_heldout_calibration`, `phase16_heldout_comparisons`), thống kê ablation Phase 9 (`phase9_table5`, `phase9_comparisons`), bản ghi chuẩn bị đặc trưng Phase 7 (`phase7_features_manifest`); các tên logic này nằm trong `ORIGIN_ARTIFACTS` |
| Tài liệu | `README.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/DEV_GUIDE.md`, `docs/PLAN.md`, `docs/TODO.md`, `docs/PDF-REPORT.md`, `docs/dataset-tcga-nsclc.md`, `docs/vision-heldout-report.md`, `docs/phase17-dev-summary.md`, `docs/phase11-report.md`, `docs/corpus/corpus_report_2026.10.0.md`, các báo cáo phase `docs/phase1-viewer.md`, `docs/phase2-report.md`, `docs/phase3-report.md`, `docs/phase4-report.md`, `docs/phase7-report.md`, `docs/phase8-report.md` |
| Bài báo tham chiếu | `docs/s44163-026-01492-w.pdf` (CC BY-NC-ND 4.0, phân phối lại nguyên văn phi thương mại kèm ghi nguồn) |
| Script vận hành | `scripts/bootstrap.sh`, `scripts/run_demo.sh`, `src/backend/scripts/demo_smoke.py`, `src/backend/scripts/doctor.py`, `src/backend/scripts/freeze_constraints.py` |

## Lời cảm ơn và giấy phép

Báo cáo này sử dụng dữ liệu của TCGA-LUAD và TCGA-LUSC qua NCI Genomic Data Commons (GDC).

> The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

> Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.

Hai văn bản trên được lấy nguyên văn từ `wsi_ai.datasets.tcga_nsclc` (`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`) và được kiểm tra tự động.

**Bài báo tham chiếu.** Melon et al., *ClinicGraphRAG knowledge graph and LLM retrieval-augmented generation for reliable clinical decision support summaries*, Discover Artificial Intelligence 2026, doi:10.1007/s44163-026-01492-w, giấy phép CC BY-NC-ND 4.0. Bản sao nguyên vẹn nằm trong kho mã (`docs/s44163-026-01492-w.pdf`) theo giấy phép cho phép phân phối lại nguyên văn phi thương mại kèm ghi nguồn; bản sao không thuộc phần mã MIT.

**Giấy phép.** Mã nguồn dùng giấy phép MIT. Dữ liệu, trọng số và mô hình giữ giấy phép của nguồn gốc. **Lưu ý phi thương mại:** trọng số ConvNeXt V2-T là CC-BY-NC-4.0 và hạn chế này lan sang mọi checkpoint huấn luyện trên đặc trưng của nó; một số nguồn trong kho tri thức cũng là phi thương mại. Danh sách đầy đủ nằm trong `README.md`.

**Tuyên bố.** Hệ thống hỗ trợ sàng lọc cho học thuật và nghiên cứu; nó không phải công cụ chẩn đoán và chưa được thẩm định lâm sàng.
