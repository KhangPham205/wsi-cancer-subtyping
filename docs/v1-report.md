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

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 2. Kiến trúc hệ thống

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 3. So sánh bài báo và hệ thống

Bài báo (Melon et al., 2026) báo cáo kết quả trên ảnh CT 2-D với bốn lớp, kiểm định chéo năm gấp ở mức ảnh, trong đó "test" và validation bị trộn lẫn. Hệ thống này phân loại WSI hai lớp LUAD/LUSC. Mọi giá trị của bài báo lấy từ `experiments/configs/paper_reference_values.yaml` (đều `comparable: false`, kèm số trang trong Phụ lục A) và chỉ được đặt cạnh giá trị của chúng tôi với nhãn đó; chúng không phải bằng chứng ủng hộ hay phản bác kết quả WSI.

Cách đọc các ô số của hệ thống này:

- **held-out estimate** (tập test tách theo cơ sở, mở đúng một lần): giá trị [khoảng tin cậy 95 %], cỡ mẫu. Khoảng tin cậy là bootstrap phân tầng theo lớp, lấy mẫu theo cụm bệnh nhân (B = 10000 [S2], phân vị), dùng chung cho mọi biến thể.
- **model selection estimate** (kiểm định chéo giữ nguyên cơ sở trên tập phát triển, 120 [S4] slide, 15 [S3] đơn vị gấp-lặp): trung bình ± độ lệch chuẩn và khoảng tin cậy 95 % đã hiệu chỉnh cho các gấp phụ thuộc nhau. Đây là ước lượng để chọn mô hình, không phải ước lượng trên dữ liệu chưa thấy.
- Giá trị của bài báo tính bằng %, giá trị của chúng tôi cũng quy ra % để đọc cùng đơn vị; Phụ lục A giữ giá trị gốc của artefact.
- Mỗi hàng chỉ số mang nhãn: không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp).
- Ô có nguồn không phải TRAINED-ON-REAL (thị giác) hoặc REAL-VERIFIED (RAG, an toàn, hệ thống) hiển thị BLOCKED và "—". Giá trị tổng hợp không bao giờ xuất hiện trong bảng này.

| Thành phần / chỉ số | Bài báo (CT 2-D, 4 lớp) | Hệ thống này (WSI, LUAD/LUSC) | Mức trung thực | Nguồn |
|---|---|---|---|---|
| Phương thức / dữ liệu | Ảnh CT 2-D, một tập dữ liệu nhỏ đã tuyển chọn | WSI TCGA-NSCLC (LUAD, LUSC): 150 [S5] slide chuẩn bị xong, 0 [S6] lỗi; mỗi bệnh nhân một slide chẩn đoán FFPE | REAL-VERIFIED | `docs/dataset-tcga-nsclc.md`; ADR-35 |
| Số lớp | Bốn lớp: Normal, adenocarcinoma, large cell carcinoma, squamous cell carcinoma | Hai lớp: LUAD, LUSC (D1, D3); không có lớp Normal hay large cell | REAL-VERIFIED | `docs/s44163-026-01492-w.pdf`; ADR-35 |
| Giao thức chia | Kiểm định chéo năm gấp ở mức ảnh, không nhóm theo bệnh nhân, "test" trùng validation (P3, P4) | Kiểm định chéo giữ nguyên cơ sở và nhóm theo bệnh nhân; tập test tách theo cơ sở (30 [S7] bệnh nhân, 5 [S8] cơ sở) mở đúng một lần | TRAINED-ON-REAL | ADR-33; ADR-36; ADR-57 |
| Bộ mã hóa | ConvNeXtV2 và Swin Transformer | ConvNeXt V2-T và Swin-T đóng băng (trọng số ImageNet), ResNet-50 cho V0; không có mô hình nền bệnh học (pathology foundation model) | REAL-VERIFIED | `docs/phase8-report.md`; ADR-18; ADR-39 |
| Hợp nhất đặc trưng | Hai nhánh, hợp nhất bằng channel attention | Từng patch: ghép (V3), channel attention (V4, triển khai), MLP phần dư cùng số tham số (V5, đối chứng) | TRAINED-ON-REAL | `docs/phase8-report.md`; ADR-41 |
| Multiple Instance Learning | Không có (phân loại ảnh) | ABMIL trên túi patch của cả slide (D1) | TRAINED-ON-REAL | `docs/phase7-report.md`; ADR-20 |
| Khả năng diễn giải | Grad-CAM (P6) | Heatmap attention của ABMIL; là tương quan, không phải định vị khối u; tiêu chí độ trễ tile XAI-03 CHƯA đạt | REAL-VERIFIED | ADR-43; ADR-45 |
| Cấu hình huấn luyện | `AdamW` [S9], tốc độ học 0.0001 [S10], batch 16 [S11], epoch 100 [S12] (dòng tốt nhất của Table 3; các dòng dùng cấu hình khác nhau) | Một bộ siêu tham số dùng chung cho V1–V5, trọng số lớp và lấy mẫu con có hạt giống thay cho tăng cường ảnh (P2, P5) | TRAINED-ON-REAL | ADR-38; `experiments/configs/ablation_table5.yaml` |
| Thống kê | Welch t và Holm trên năm gấp, giả định bị vi phạm | t ghép cặp có hiệu chỉnh và Holm trên kiểm định chéo (Phase 9); trên tập test chỉ mô tả bằng bootstrap ghép cặp theo cụm bệnh nhân và McNemar chính xác, không kết luận suy diễn | TRAINED-ON-REAL | ADR-42; ADR-58 |
| Độ chính xác tốt nhất | 98.67 % [S13] (cột "test" của Table 3 = validation của kiểm định chéo, không phải test độc lập) | V4 (triển khai): 76.7 % [S14] [60.0 % [S15]; 90.0 % [S16]]; n = 30 [S7] bệnh nhân, 30 [S17] slide; held-out estimate; CI: bootstrap theo cụm bệnh nhân | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Độ chính xác kiểm định chéo | 98.74 % [S18] ± 0.19 % [S19] (AGDPF-Net, Table 4) | V4: 72.8 % [S21] ± 8.0 % [S22] [CI hiệu chỉnh 63.1 % [S23]; 82.4 % [S24]]; n = 120 [S20] bệnh nhân, 120 [S4] slide; model selection estimate; CI: t hiệu chỉnh cho gấp phụ thuộc | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | ADR-42; `docs/phase8-report.md` |
| ROC-AUC theo lớp | Một-chống-còn-lại, bốn lớp: Normal 1.0000 [S25] / Adenocarcinoma 0.9999 [S26] / Large cell 0.9993 [S27] / Squamous 0.9989 [S28] | V4, hai lớp nên chỉ có một ROC-AUC: 0.827 [S29] [0.653 [S32]; 0.960 [S33]]; PR-AUC LUAD 0.801 [S30], LUSC 0.863 [S31]; n = 30 [S7] bệnh nhân, 30 [S17] slide; held-out estimate | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| Table 5, Single CNN (ConvNeXtV2) và V1 (một bộ mã hóa ConvNeXt V2-T) | độ chính xác 96.85 % [S34], F1 96.40 % [S35] | held-out: 80.0 % [S36] [63.3 % [S37]; 93.3 % [S38]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 72.2 % [S39] ± 7.2 % [S40] [CI hiệu chỉnh 63.6 % [S41]; 80.9 % [S42]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Single transformer (Swin) và V2 (một bộ mã hóa Swin-T) | độ chính xác 97.42 % [S43], F1 96.98 % [S44] | held-out: 70.0 % [S45] [53.3 % [S46]; 83.3 % [S47]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 73.1 % [S48] ± 8.5 % [S49] [CI hiệu chỉnh 62.8 % [S50]; 83.3 % [S51]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Dual-path không học hợp nhất và V3 (ghép hai bộ mã hóa) | độ chính xác 97.88 % [S52], F1 97.45 % [S53] | held-out: 76.7 % [S54] [60.0 % [S55]; 90.0 % [S56]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 70.8 % [S57] ± 10.3 % [S58] [CI hiệu chỉnh 58.4 % [S59]; 83.3 % [S60]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| Table 5, Dual-path + channel attention (đề xuất) và V4 (triển khai) | độ chính xác 98.67 % [S61], F1 98.21 % [S62] | held-out: 76.7 % [S14] [60.0 % [S15]; 90.0 % [S16]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 72.8 % [S21] ± 8.0 % [S22] [CI hiệu chỉnh 63.1 % [S23]; 82.4 % [S24]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md`; ADR-57 |
| V0 (ABMIL, ResNet-50 cắt, đường cơ sở): không có dòng tương ứng trong bài báo | không có dòng tương ứng | held-out: 60.0 % [S63] [43.3 % [S64]; 76.7 % [S65]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 66.1 % [S66] ± 9.2 % [S67] [CI hiệu chỉnh 55.0 % [S68]; 77.2 % [S69]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| V5 (đối chứng MLP phần dư cùng số tham số): không có dòng tương ứng | không có dòng tương ứng | held-out: 80.0 % [S70] [63.3 % [S71]; 93.3 % [S72]], n = 30 [S7] bệnh nhân, 30 [S17] slide; CV: 74.2 % [S73] ± 7.3 % [S74] [CI hiệu chỉnh 65.4 % [S75]; 82.9 % [S76]] | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | `docs/vision-heldout-report.md` |
| Hiệu chỉnh xác suất (calibration) | Không báo cáo; tác giả thừa nhận thiếu hiệu chỉnh (PAPER §7) | V4: nhiệt độ T = 1.758 [S77] (khớp trên xác suất out-of-fold của CV, không bao giờ trên test); Brier sau T 0.173 [S78] [0.101 [S79]; 0.256 [S80]], n = 30 [S7] bệnh nhân, 30 [S17] slide; held-out estimate | TRAINED-ON-REAL; không so sánh trực tiếp được (CT 4 lớp vs WSI 2 lớp) | ADR-37; ADR-58; `docs/vision-heldout-report.md` |
| Hình thành truy vấn | Biến đổi xác định từ lớp dự đoán thành truy vấn | Mẫu truy vấn xác định `qf-1.0.0`, độ tin cậy mô hình chỉ là bổ ngữ, không phải mức độ nặng | REAL-VERIFIED | ADR-54 |
| Embedding và Qdrant | Qdrant trên kho tri thức; mô hình embedding không mô tả đủ | bge-m3 qua Ollama và Qdrant `:memory:` nạp từ chỉ mục bất biến | REAL-VERIFIED | ADR-30; ADR-53; ADR-55 |
| Kho tri thức (corpus) | Kho lâm sàng được tuyển chọn (allowlist) | Kho tiếng Anh được tuyển chọn, có sổ đăng ký giấy phép và khóa phiên bản; chưa có kho tiếng Việt | REAL-VERIFIED | ADR-49; ADR-50; ADR-51 |
| Knowledge graph | Có tên trong tiêu đề nhưng không mô tả lược đồ hay cách dựng (P7) | KG được tuyển chọn, mỗi cạnh có trích dẫn bằng chứng nguyên văn | REAL-VERIFIED | ADR-52 |
| LLM | Qwen2.5-7B-Instruct, đầu vào chỉ gồm thông tin có căn cứ | Qwen2.5-7B-Instruct lượng tử hóa Q4 chạy cục bộ qua Ollama, sau giao diện provider; chỉ cơ chế sinh tiếng Anh được xác minh trực tiếp | REAL-VERIFIED | ADR-28; ADR-29; ADR-47 |
| An toàn | Bộ lọc dựa trên luật và mẫu prompt, không được đánh giá định lượng | Router trước LLM và bộ luật EN/VI tự xây; chỉ số: — [S81] | SYNTHETIC-TESTED (luật chạy trên fixture); chỉ số BLOCKED | ADR-46; ADR-64 |
| Đầu ra (web và PDF) | Trang web với "AI Insight" và PDF tên "Disease Diagnosis Report" (P9) | Trang Screening (EN/VI) và PDF tên "AI Screening Support Report" | SYNTHETIC-TESTED; REAL-VERIFIED chỉ cho cơ chế demo | ADR-59; ADR-60 |
| Đánh giá RAG | Không đánh giá định lượng (PAPER §7) | Chỉ số truy hồi, căn cứ, trích dẫn: — [S82]. Gold set được ghi nhãn: "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student." | BLOCKED | ADR-56; ADR-64; `docs/phase17-dev-summary.md` |
| Độ trễ và thông lượng | Không đo (PAPER §7); phần cứng RTX 3080 (P10) | RTX 3050 Laptop: — [S83]. Các phép đo cơ chế đã có nằm ở mục 11 | BLOCKED | ADR-34; ADR-72 |
| Ngôn ngữ | Tiếng Anh | Tiếng Anh và tiếng Việt (D4); chuỗi tiếng Việt vẫn UNVERIFIED vì chưa có người dịch y khoa duyệt (UI-05 BLOCKED); bằng chứng giữ nguyên ngôn ngữ nguồn | IMPLEMENTED; VI UNVERIFIED | ADR-44; ADR-61 |

Cách đọc sự khác biệt: với tập test nhỏ và tập phát triển nhỏ, khác biệt giữa các biến thể được nêu theo kiểu "không phát hiện được khác biệt ở cỡ mẫu này" kèm Δ và khoảng tin cậy ở mục 5; báo cáo không tính thống kê mới nào (R-36).
Tổng kết các phần bài báo thừa nhận: hiệu chỉnh đã được xử lý (Phase 7 và 16); đánh giá RAG, an toàn và độ trễ chưa có kết quả held-out (BLOCKED ở trên); kiểm định ngoài và đánh giá của bác sĩ không được xử lý.

## 4. Dữ liệu TCGA-NSCLC

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 5. Mô hình thị giác, ablation kiểu Table 5 và đánh giá held-out

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 6. Heatmap attention và màn hình Screening

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 7. Kho tri thức, knowledge graph và GraphRAG

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 8. Sinh văn bản có căn cứ và cơ chế an toàn

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 9. AI Insight, hỏi đáp và báo cáo PDF

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 10. Đánh giá RAG, an toàn và hệ thống

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 11. Hiệu năng, tối ưu hóa và hardening

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 12. Tái lập từ bản checkout sạch

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 13. Khác biệt so với bài báo (P1–P11)

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 14. Giới hạn

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 15. Kiểm thử và các lệnh đã thực sự chạy

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 16. Kịch bản demo

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## 17. Blocker, việc còn lại và v2

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_


## Phụ lục A — Nguồn số liệu

Mỗi hàng: `| Sxx | giá trị | đơn vị | artefact (đường dẫn tương đối) | JSON pointer (RFC 6901) | mức trung thực | ghi chú |`. Nguồn git-ignored (kết quả chạy của Phase 9, 7 và 16) được dẫn qua tệp ảnh chụp `experiments/benchmarks/v1_report_sources.json`; ghi chú `origin=<tên logic>#<pointer>` cho biết artefact gốc, và `check_report_sources.py check --verify-origins` đối chiếu lại bằng sha256 trên máy có các tệp đó. Hàng BLOCKED có giá trị "—" và không có artefact.

| S-ID | Giá trị | Đơn vị | Artefact | JSON pointer | Mức trung thực | Ghi chú |
|------|---------|--------|----------|--------------|----------------|---------|
| S1 | 1 | number | experiments/benchmarks/v1_report_sources.json | /rows/0/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/test_access_count |
| S2 | 10000 | number | experiments/benchmarks/v1_report_sources.json | /rows/1/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/bootstrap/B |
| S3 | 15 | number | experiments/benchmarks/v1_report_sources.json | /rows/2/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/n_units |
| S4 | 120 | number | experiments/benchmarks/v1_report_sources.json | /rows/3/value | TRAINED-ON-REAL | origin=phase9_comparisons#/n_dev_slides |
| S5 | 150 | number | experiments/benchmarks/v1_report_sources.json | /rows/4/value | REAL-VERIFIED | origin=phase7_features_manifest#/prepare/ok |
| S6 | 0 | number | experiments/benchmarks/v1_report_sources.json | /rows/5/value | REAL-VERIFIED | origin=phase7_features_manifest#/prepare/failed |
| S7 | 30 | number | experiments/benchmarks/v1_report_sources.json | /rows/6/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/n_patients |
| S8 | 5 | number | experiments/benchmarks/v1_report_sources.json | /rows/7/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/n_institutions |
| S9 | AdamW | text | experiments/configs/paper_reference_values.yaml | /table3/3/optimizer | REAL-VERIFIED | paper Table 3, dòng tốt nhất; trang 16 |
| S10 | 0.0001 | number | experiments/configs/paper_reference_values.yaml | /table3/3/learning_rate | REAL-VERIFIED | paper Table 3, tốc độ học của dòng tốt nhất; trang 16; comparable false |
| S11 | 16 | number | experiments/configs/paper_reference_values.yaml | /table3/3/batch_size | REAL-VERIFIED | paper Table 3, batch size của dòng tốt nhất; trang 16; comparable false |
| S12 | 100 | number | experiments/configs/paper_reference_values.yaml | /table3/3/epochs | REAL-VERIFIED | paper Table 3, số epoch của dòng tốt nhất; trang 16; comparable false |
| S13 | 98.67 | % | experiments/configs/paper_reference_values.yaml | /table3/3/test_accuracy | REAL-VERIFIED |  |
| S14 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/8/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/value |
| S15 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/9/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/ci95/0 |
| S16 | 0.900 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/10/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/accuracy/ci95/1 |
| S17 | 30 | number | experiments/benchmarks/v1_report_sources.json | /rows/11/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/n_slides |
| S18 | 98.74 | % | experiments/configs/paper_reference_values.yaml | /table4/0/proposed_cv_accuracy_mean | REAL-VERIFIED |  |
| S19 | 0.19 | % | experiments/configs/paper_reference_values.yaml | /table4/0/proposed_cv_accuracy_sd | REAL-VERIFIED |  |
| S20 | 120 | number | experiments/benchmarks/v1_report_sources.json | /rows/12/value | TRAINED-ON-REAL | origin=phase9_comparisons#/n_patients |
| S21 | 0.728 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/13/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/mean |
| S22 | 0.080 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/14/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/sd |
| S23 | 0.631 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/15/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/ci95_corrected/0 |
| S24 | 0.824 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/16/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/4/accuracy/ci95_corrected/1 |
| S25 | 1.0000 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/0/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S26 | 0.9999 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/1/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S27 | 0.9993 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/2/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S28 | 0.9989 | AUC | experiments/configs/paper_reference_values.yaml | /per_class_auc/3/auc | REAL-VERIFIED | paper per-class ROC-AUC của AGDPF-Net, trang 17; comparable false |
| S29 | 0.827 | number | experiments/benchmarks/v1_report_sources.json | /rows/17/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/value |
| S30 | 0.801 | number | experiments/benchmarks/v1_report_sources.json | /rows/18/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/pr_auc/LUAD/value |
| S31 | 0.863 | number | experiments/benchmarks/v1_report_sources.json | /rows/19/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/pr_auc/LUSC/value |
| S32 | 0.653 | number | experiments/benchmarks/v1_report_sources.json | /rows/20/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/ci95/0 |
| S33 | 0.960 | number | experiments/benchmarks/v1_report_sources.json | /rows/21/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V4/roc_auc/ci95/1 |
| S34 | 96.85 | % | experiments/configs/paper_reference_values.yaml | /table5/0/accuracy | REAL-VERIFIED |  |
| S35 | 96.40 | % | experiments/configs/paper_reference_values.yaml | /table5/0/f1 | REAL-VERIFIED |  |
| S36 | 0.800 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/22/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/value |
| S37 | 0.633 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/23/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/ci95/0 |
| S38 | 0.933 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/24/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V1/accuracy/ci95/1 |
| S39 | 0.722 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/25/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/mean |
| S40 | 0.072 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/26/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/sd |
| S41 | 0.636 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/27/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/ci95_corrected/0 |
| S42 | 0.809 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/28/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/1/accuracy/ci95_corrected/1 |
| S43 | 97.42 | % | experiments/configs/paper_reference_values.yaml | /table5/1/accuracy | REAL-VERIFIED |  |
| S44 | 96.98 | % | experiments/configs/paper_reference_values.yaml | /table5/1/f1 | REAL-VERIFIED |  |
| S45 | 0.700 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/29/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/value |
| S46 | 0.533 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/30/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/ci95/0 |
| S47 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/31/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V2/accuracy/ci95/1 |
| S48 | 0.731 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/32/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/mean |
| S49 | 0.085 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/33/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/sd |
| S50 | 0.628 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/34/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/ci95_corrected/0 |
| S51 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/35/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/2/accuracy/ci95_corrected/1 |
| S52 | 97.88 | % | experiments/configs/paper_reference_values.yaml | /table5/2/accuracy | REAL-VERIFIED |  |
| S53 | 97.45 | % | experiments/configs/paper_reference_values.yaml | /table5/2/f1 | REAL-VERIFIED |  |
| S54 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/36/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/value |
| S55 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/37/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/ci95/0 |
| S56 | 0.900 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/38/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V3/accuracy/ci95/1 |
| S57 | 0.708 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/39/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/mean |
| S58 | 0.103 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/40/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/sd |
| S59 | 0.584 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/41/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/ci95_corrected/0 |
| S60 | 0.833 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/42/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/3/accuracy/ci95_corrected/1 |
| S61 | 98.67 | % | experiments/configs/paper_reference_values.yaml | /table5/3/accuracy | REAL-VERIFIED |  |
| S62 | 98.21 | % | experiments/configs/paper_reference_values.yaml | /table5/3/f1 | REAL-VERIFIED |  |
| S63 | 0.600 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/43/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/value |
| S64 | 0.433 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/44/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/ci95/0 |
| S65 | 0.767 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/45/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V0/accuracy/ci95/1 |
| S66 | 0.661 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/46/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/mean |
| S67 | 0.092 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/47/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/sd |
| S68 | 0.550 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/48/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/ci95_corrected/0 |
| S69 | 0.772 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/49/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/0/accuracy/ci95_corrected/1 |
| S70 | 0.800 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/50/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/value |
| S71 | 0.633 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/51/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/ci95/0 |
| S72 | 0.933 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/52/value | TRAINED-ON-REAL | origin=phase16_heldout_metrics#/members/frozen:V5/accuracy/ci95/1 |
| S73 | 0.742 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/53/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/mean |
| S74 | 0.073 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/54/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/sd |
| S75 | 0.654 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/55/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/ci95_corrected/0 |
| S76 | 0.829 | fraction | experiments/benchmarks/v1_report_sources.json | /rows/56/value | TRAINED-ON-REAL | origin=phase9_table5#/rows/5/accuracy/ci95_corrected/1 |
| S77 | 1.758 | number | experiments/benchmarks/v1_report_sources.json | /rows/57/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/temperature |
| S78 | 0.173 | number | experiments/benchmarks/v1_report_sources.json | /rows/58/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/value |
| S79 | 0.101 | number | experiments/benchmarks/v1_report_sources.json | /rows/59/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/ci95/0 |
| S80 | 0.256 | number | experiments/benchmarks/v1_report_sources.json | /rows/60/value | TRAINED-ON-REAL | origin=phase16_heldout_calibration#/members/frozen:V4/brier/after_t/ci95/1 |
| S81 | — | — | — | — | BLOCKED | chỉ số an toàn trên tập held-out: chiến dịch Phase 17 bị hoãn ngày 2026-10-28; nhãn dev do AI/script tạo (ADR-64) nên bị giới hạn ở IMPLEMENTED; không có số nào được báo cáo |
| S82 | — | — | — | — | BLOCKED | đánh giá RAG trên held-out (gold set rag_gold_v1): chiến dịch bị hoãn ngày 2026-10-28; nhãn dev do AI/script tạo (ADR-64) và kappa của người ở trạng thái BLOCKED; không có số nào được báo cáo |
| S83 | — | — | — | — | BLOCKED | độ trễ và thông lượng hệ thống: chiến dịch đo P1-P9 bị hoãn ngày 2026-10-28; không có tệp systems_v1 nào tồn tại; không có số nào được báo cáo |

## Phụ lục B — Mức trung thực theo yêu cầu

_(Bảng `| REQ-ID | mức | lý do |` cho mọi yêu cầu v1 được kế hoạch 18-34 viết.)_

## Phụ lục C — ADR và artefact

_(Danh mục ADR và artefact được kế hoạch 18-34 viết.)_

## Lời cảm ơn và giấy phép

_(Nội dung của mục này được viết ở bước thứ hai của kế hoạch 18-29.)_
