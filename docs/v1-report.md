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

Mục này được hoàn thiện ở kế hoạch 18-32. Nó sẽ nêu rằng việc tái lập bằng script từ bản checkout sạch được hoãn (ADR-71, 2026-10-28), hoặc dẫn lần chạy bootstrap venv mới tùy chọn của 18-01 nếu lần chạy đó được thực hiện, kèm các lệnh đã thực sự chạy. Cho đến lúc đó, báo cáo không tuyên bố kết quả tái lập nào.

## 13. Khác biệt so với bài báo (P1–P11)

Mục này do kế hoạch 18-34 viết: các khác biệt P1–P11 so với bài báo (PAPER §8) và các điểm bổ sung R-24 (nhánh đối xứng, GAP, đổi cỡ bicubic, không tăng cường ảnh, một túi mỗi bước, thống kê ghép cặp đã sửa), mỗi điểm kèm lý do.

## 14. Giới hạn

Mục này do kế hoạch 18-34 viết: hợp của các giới hạn trung thực (EVALUATION §8), giới hạn của báo cáo Phase 16, D-51 của Phase 17 và các mục của Phase 18, kèm nhãn tác giả của gold set và "not clinician-validated".

## 15. Kiểm thử và các lệnh đã thực sự chạy

Mục này được hoàn thiện ở kế hoạch 18-32 từ bản ghi số lượng kiểm thử (`docs/test-counts.json`) và các lệnh đã thực sự chạy. Cho đến lúc đó, báo cáo không in số kiểm thử nào.

## 16. Kịch bản demo

Mục này do kế hoạch 18-34 viết: kịch bản demo 11 bước, mỗi bước có hành động, quan sát mong đợi, thời gian và phương án dự phòng (D-46).

## 17. Blocker, việc còn lại và v2

Mục này do kế hoạch 18-34 viết: các blocker (UI-05, nhãn của người, held-out của RAG và an toàn, chiến dịch hệ thống), việc còn lại và các mục của v2.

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

## Phụ lục B — Mức trung thực theo yêu cầu

_(Bảng `| REQ-ID | mức | lý do |` cho mọi yêu cầu v1 được kế hoạch 18-34 viết.)_

## Phụ lục C — ADR và artefact

_(Danh mục ADR và artefact được kế hoạch 18-34 viết.)_

## Lời cảm ơn và giấy phép

Báo cáo này sử dụng dữ liệu của TCGA-LUAD và TCGA-LUSC qua NCI Genomic Data Commons (GDC).

> The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

> Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.

Hai văn bản trên được lấy nguyên văn từ `wsi_ai.datasets.tcga_nsclc` (`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`) và được kiểm tra tự động.

**Bài báo tham chiếu.** Melon et al., *ClinicGraphRAG knowledge graph and LLM retrieval-augmented generation for reliable clinical decision support summaries*, Discover Artificial Intelligence 2026, doi:10.1007/s44163-026-01492-w, giấy phép CC BY-NC-ND 4.0. Bản sao nguyên vẹn nằm trong kho mã (`docs/s44163-026-01492-w.pdf`) theo giấy phép cho phép phân phối lại nguyên văn phi thương mại kèm ghi nguồn; bản sao không thuộc phần mã MIT.

**Giấy phép.** Mã nguồn dùng giấy phép MIT. Dữ liệu, trọng số và mô hình giữ giấy phép của nguồn gốc. **Lưu ý phi thương mại:** trọng số ConvNeXt V2-T là CC-BY-NC-4.0 và hạn chế này lan sang mọi checkpoint huấn luyện trên đặc trưng của nó; một số nguồn trong kho tri thức cũng là phi thương mại. Danh sách đầy đủ nằm trong `README.md`.

**Tuyên bố.** Hệ thống hỗ trợ sàng lọc cho học thuật và nghiên cứu; nó không phải công cụ chẩn đoán và chưa được thẩm định lâm sàng.
