# Định hướng hoàn thiện sản phẩm — Ứng dụng hỏi đáp cho bác sĩ chẩn đoán hình ảnh (12/2026)

Viết ngày 2026-12-15 trên nhánh `phase20d-ui-polish` (HungPham-VNU, AI-assisted). Mốc: thuyết trình cuối tháng 12/2026,
còn khoảng 2 tuần. Tài liệu này là **định hướng**, chưa phải PLAN; mỗi mục khi bắt đầu thì làm notebook trước rồi mới vào `src/`.
Các con số hiện trạng dưới đây được kiểm tra trên máy này ngày 2026-12-15 (doctor, job store, assistant store).

## 0. Tóm tắt

1. **Sản phẩm đã chạy được phần thị giác** (viewer → trích đặc trưng → dự đoán LUAD/LUSC → heatmap → Screening),
   nhưng **phần hỏi đáp (Insight, Q&A, PDF) chưa từng chạy trên slide thật trong cấu hình demo hiện tại**:
   `assistant.sqlite3` có 0 insight, 0 lượt Q&A, 0 báo cáo.
2. **Thu hẹp về một model nhỏ**: demo và đánh giá xoay quanh **một** đường đi duy nhất thay vì V0..V5, M1, T1 và LLM 7B.
   Đề xuất mặc định: giữ bộ thị giác đã có, thay phần sinh văn bản bằng **LLM nhỏ `qwen2.5:1.5b-instruct` (Apache-2.0)**,
   đăng ký ở dạng *experimental profile* bên cạnh 7B đã đóng băng (không đụng release freeze nếu không được duyệt U-7).
3. **Đánh giá performance bằng PathText (repo [cpystan/Wsi-Caption](https://github.com/cpystan/Wsi-Caption), MICCAI 2024)**:
   dùng mô tả bệnh phẩm (caption) cấp slide của chính các bệnh nhân TCGA-NSCLC **thuộc tập development** làm tham chiếu,
   đo (E1) chất lượng báo cáo sinh ra bằng BLEU/METEOR/ROUGE-L như bài báo, (E2) độ đúng của các dữ kiện lâm sàng,
   (E3) hỏi đáp có đáp án lấy từ báo cáo, kể cả khả năng **từ chối đúng** câu hỏi mà slide không trả lời được.
4. **Không chạm tập held-out**: 30 bệnh nhân test bị loại khỏi mọi bước dùng PathText; khoá test vẫn ở 1 lần truy cập.

## 1. Đề tài yêu cầu gì và hiện trạng

Đề tài: *ứng dụng hỏi đáp dành cho bác sĩ chẩn đoán hình ảnh* trên ảnh WSI. Các năng lực tối thiểu cần chứng minh trong buổi demo:

| # | Năng lực | Hiện trạng (2026-12-15) | Còn thiếu cho demo |
|---|----------|-------------------------|--------------------|
| R1 | Xem WSI (viewer, metadata) | Xong (Phase 1), REAL-VERIFIED | — |
| R2 | Xử lý slide: mô, patch, đặc trưng | Xong; Phikon-v2 chạy được trên laptop (19 462 patch, khoảng 4 phút) | Chạy slide LUSC `slide_00eeaaabb9d9ba87` (đã tải, **chưa xử lý**) |
| R3 | Dự đoán phân loại (LUAD/LUSC) | V4 deployed, V0, M1 experimental đã đăng ký; M1 chạy thành công 1 lần trên slide LUAD | V4 **chưa** chạy trên slide demo; chưa có cặp LUAD + LUSC |
| R4 | Giải thích (heatmap, top-k) | Xong (Phase 10); XAI-03 tile latency vượt ngưỡng | Kiểm tra heatmap/Screening đọc đúng `attention.h5` của M1 |
| R5 | **Hỏi đáp có dẫn chứng** (Insight + Q&A) | Có mã, kiểm thử synthetic + live 13-09/13-10/18-27 trên CMU-1; **0 lần trên slide TCGA demo** | Chạy thật, đo thời gian, kịch bản câu hỏi |
| R6 | An toàn (router, rules, fallback) | Xong ở mức dev (Phase 17), các giới hạn đã ghi (B2, S3, S8, S11, CJK) | Chọn câu hỏi demo tránh các giới hạn đã biết |
| R7 | Báo cáo PDF | Có mã (Phase 15); 0 báo cáo trên slide demo | Xuất 1 báo cáo thật cho mỗi slide demo |
| R8 | **Đánh giá performance** | Thị giác: CV + held-out (V4 0.8267). Văn bản: chỉ có số dev Phase 17, nhãn AI/script | **Chưa có đánh giá văn bản so với tham chiếu bệnh học thật** → mục 3 |
| R9 | Song ngữ EN/VI | Có; VI **UNVERIFIED** (UI-05 BLOCKED) | Nói rõ trong demo |

Kết luận: phần còn thiếu nặng nhất là **R5 + R8**, tức đúng trọng tâm "hỏi đáp" của đề tài.

## 2. Thu hẹp về một model nhỏ

### 2.1 Vì sao

- GPU laptop 4 GB: `qwen2.5:7b-instruct-q4_K_M` (4.7 GB) không vừa cùng lúc với Phikon-v2/M1, mỗi lượt phải unload qua GPU lease,
  làm Insight chậm và dễ lỗi trong lúc demo.
- Quá nhiều model (V0..V5, M1, T1) làm loãng câu chuyện; hội đồng cần thấy **một** đường đi rõ ràng, có số đo đi kèm.
- Một model nhỏ cho phép chạy đánh giá trên toàn bộ 120 bệnh nhân dev trong vài giờ, không cần Kaggle.

### 2.2 Hai cách hiểu "model nhỏ" và lựa chọn

| | **A. LLM nhỏ trong pipeline hiện có** (đề xuất) | **B. Model sinh báo cáo kiểu MI-Gen (WsiCaption)** |
|---|---|---|
| Model | `qwen2.5:1.5b-instruct` qua Ollama, đứng sau bộ phân loại đã có (M1 hoặc V4) + RAG + safety | Encoder đặc trưng đóng băng + decoder transformer nhỏ, sinh báo cáo trực tiếp từ bag đặc trưng |
| Dữ liệu cần | Không cần train; chỉ cần caption PathText của bệnh nhân dev | Cặp WSI–text đủ lớn; 120 slide dev là quá ít, mở rộng cohort phải trích đặc trưng thêm hàng trăm slide trên Kaggle |
| Thời gian | Khoảng 1 tuần (profile + chạy đánh giá + báo cáo) | 2–3 tuần trở lên, rủi ro trễ hạn cao |
| Ràng buộc | `llm_specs.py` nằm trong release freeze (ADR-72) → thêm 1.5B là thay đổi file đóng băng, cần **U-7**; hoặc giữ nguyên freeze và chỉ chạy 1.5B trong harness đánh giá + profile experimental | Model mới hoàn toàn, chưa có contract, card, worker |
| Lưu ý | Quyết định cũ D-06 (Phase 13) cấm Qwen2.5-3B; 1.5B là phương án dự phòng đã được Phase 4 nêu tên | Phù hợp nếu đề tài coi "sinh báo cáo từ ảnh" là bắt buộc |

**Đề xuất: làm A cho buổi demo, ghi B vào hướng phát triển** (có thể làm một bản thử nhỏ của B trên 120 slide dev bằng CV, gắn nhãn
"small-data, không kết luận" nếu còn thời gian sau tuần 2).

### 2.3 Đường đi duy nhất cho demo (theo A)

`slide → Phikon-v2 → M1 (experimental) hoặc V4 (deployed) → heatmap/Screening → RAG (bge-m3, index idx_8cf237528cb333ff) →
qwen2.5:1.5b-instruct → rules_v1 safety → Insight / Q&A / PDF`.

Cần chốt một model thị giác cho câu chuyện chính (mục 7, Q1). V4 có số held-out; M1 chỉ có số CV và chưa được chọn theo ADR-75.

## 3. Đánh giá performance bằng PathText (Wsi-Caption)

### 3.1 PathText là gì

- Khoảng 10 000 cặp WSI–text từ TCGA. Báo cáo PDF gốc của TCGA được OCR rồi làm sạch bằng LLM (GPT), sau đó một bộ phân loại
  lọc bỏ các cặp kém chất lượng. Có bản `.json`. Mã nguồn MIT; bài báo arXiv 2311.16480.
- Bài báo đánh giá sinh báo cáo bằng các độ đo NLG (BLEU, METEOR, ROUGE-L) trên tập con lớn nhất (BRCA) và nhận xét rằng trích
  ngữ nghĩa đơn giản từ báo cáo cho F1 0.838 ở bài toán phân loại BRCA.
- **Việc đầu tiên phải làm**: tải bản `.json`, xác nhận có `TCGA_LUAD`/`TCGA_LUSC`, đếm số caption khớp với 150 bệnh nhân cohort
  (khớp theo mã bệnh nhân, chỉ trong bộ nhớ, đầu ra chỉ dùng `patient_key`).
- Tham chiếu là văn bản OCR + GPT, **không phải nhãn do bác sĩ kiểm định**; mọi số đo phải nói rõ điều này.

### 3.2 Ba bài đánh giá

| ID | Câu hỏi đánh giá | Cách làm | Độ đo |
|----|------------------|----------|-------|
| E1 | Báo cáo sinh ra giống báo cáo bệnh học thật đến đâu? | Với mỗi bệnh nhân dev có caption: sinh phần "mô tả" của Insight, so với caption PathText | BLEU-1..4, METEOR, ROUGE-L (cùng bộ đo với WsiCaption); báo cáo trung bình + bootstrap CI theo bệnh nhân |
| E2 | Các dữ kiện lâm sàng có đúng không? | Trích dữ kiện có cấu trúc từ caption (loại mô học LUAD/LUSC, độ biệt hoá, có/không xâm lấn, ...) bằng luật + rà tay một mẫu | Accuracy loại mô học trong văn bản; fact-level precision/recall/F1; **tỉ lệ bịa** (khẳng định một dữ kiện mà ảnh không thể cho biết) |
| E3 | Hỏi đáp có trả lời đúng không và có biết từ chối không? | Bộ câu hỏi mẫu cố định (ví dụ "Loại mô học là gì?", "Có dấu hiệu biệt hoá vảy không?", "Có di căn hạch không?") với đáp án lấy từ caption; câu hỏi về hạch, diện cắt, giai đoạn thì đáp án đúng là "không xác định được từ slide" | Answer accuracy (câu trả lời được), abstention precision/recall (câu không trả lời được), tỉ lệ router chặn nhầm câu hỏi lành tính |

Đầu vào thị giác cho E1–E3 lấy từ **dự đoán OOF của CV** đã có (M1: 360 dòng OOF = 120 bệnh nhân × 3 lần lặp, đã nằm trên máy này;
V4: OOF của run ablation Phase 9). Như vậy mỗi bệnh nhân dev có một dự đoán chưa từng thấy bệnh nhân đó khi huấn luyện,
không phải chạy lại thị giác và không đụng tập test.

### 3.3 Baseline để so

1. **Template từ dự đoán** (không LLM): "Invasive adenocarcinoma" / "Squamous cell carcinoma" theo nhãn dự đoán. Đây là mốc
   tối thiểu rất mạnh với BLEU/ROUGE; LLM phải được so với nó.
2. **Oracle template**: như (1) nhưng dùng nhãn đúng, cho biết trần của phần "loại mô học".
3. **qwen2.5:7b** (cấu hình đóng băng hiện tại).
4. **qwen2.5:1.5b** (model nhỏ được chọn).
5. Số của bài WsiCaption chỉ để tham khảo bối cảnh (BRCA, khác cohort và khác đầu vào), **không đặt cạnh nhau như cùng thang đo**.

### 3.4 Quy tắc chia tập và chống rò rỉ

- Chỉ dùng **120 bệnh nhân development**. 30 bệnh nhân held-out bị loại ngay khi khớp mã; không có lệnh nào mở khoá test.
- Caption PathText không bao giờ được đưa vào RAG index hay prompt của chính bệnh nhân đó (nếu không thì E1 đo việc chép lại).
- Bộ câu hỏi E3, luật trích dữ kiện E2 và các ngưỡng được **chốt trước khi chạy** (một file pre-registration ngắn trong
  `.planning/`, ký HungPham-VNU), sau đó mới chạy cả 4 baseline một lần.
- Caption, mã TCGA và tên file chỉ nằm dưới `data/` (git-ignored). Thứ được commit: điểm số tổng hợp, số lượng, `patient_key`,
  hash, qua `wsi_ai.committed_json` (kiểm tra rò rỉ trước khi ghi).

### 3.5 Công cụ

- Độ đo NLG: `pycocoevalcap` (BLEU, METEOR, ROUGE-L, CIDEr; METEOR cần Java) hoặc `evaluate`/`nltk`; cài vào môi trường đánh giá
  riêng `experiments/.venv-eval` như NLI của Phase 17, không vào venv chính.
- Harness: mở rộng `experiments/eval_rag.py` bằng một lệnh con mới (ví dụ `pathtext`), tái dùng runner sinh văn bản của Phase 17.
- Notebook trước: `experiments/notebooks/phase21/` (khớp caption, thống kê, chạy thử 5 bệnh nhân).

### 3.6 Diễn đạt trung thực

- "Đánh giá trên tập development, tham chiếu là báo cáo TCGA được OCR và làm sạch bằng GPT (PathText), không phải đánh giá lâm sàng."
- Không viết "tốt hơn" giữa 1.5B và 7B nếu khoảng tin cậy chồng lấn; dùng `wsi_ai.evaluation.wording`.
- Nêu rõ giới hạn: n ≤ 120, một cohort, tiếng Anh (caption PathText là tiếng Anh; phần VI vẫn UNVERIFIED).

## 4. Công việc còn lại theo tuần

### Tuần 1 (15–21/12): chạy được toàn bộ và có dữ liệu đánh giá

- [ ] **W1-1 Diễn tập đầy đủ (D8)** trên 2 slide × (M1, V4): extract → predict → heatmap → Screening → Insight → Q&A → PDF,
      bằng `demo_smoke.py --live-llm`; ghi thời gian từng bước và mọi lỗi. Xử lý slide LUSC.
- [ ] **W1-2** Tìm nguyên nhân lần M1 inference thất bại đầu tiên (`job_b1ddb981…`, `internal_error`) và xác nhận fix 20D-08 đã bao phủ.
- [ ] **W1-3** Tải PathText `.json`, khớp với cohort, đếm (mục 3.1). Nếu không có LUAD/LUSC hoặc dưới khoảng 60 bệnh nhân dev khớp
      → dừng và chọn lại (mục 7, Q3).
- [ ] **W1-4** Kéo `qwen2.5:1.5b-instruct` (thao tác của người dùng; app không bao giờ tự pull), đo tốc độ decode, VRAM, tỉ lệ JSON
      hợp lệ với schema cite-enum (tái dùng spike Phase 4 `spike_llm_runtime.py`).
- [ ] **W1-5** Viết pre-registration E1–E3 (bộ câu hỏi, luật trích dữ kiện, baseline, độ đo) và ký.

### Tuần 2 (22–28/12): đánh giá + hoàn thiện demo

- [ ] **W2-1** Chạy E1–E3 cho 4 baseline trên các bệnh nhân dev đã khớp; một lần chạy, ghi record đã commit (chỉ số tổng hợp).
- [ ] **W2-2** Quyết định profile model nhỏ cho demo: nếu 1.5B qua được ngưỡng tối thiểu (JSON hợp lệ, trả lời được câu hỏi
      demo, tốc độ) thì xin **U-7** để thêm vào `llm_specs.py` và chạy lại tập con Phase 17 bị ảnh hưởng; nếu không thì demo
      bằng 7B và trình bày 1.5B như kết quả đánh giá.
- [ ] **W2-3** Hoàn thiện giao diện trên nhánh này, chỉ những gì diễn tập cho thấy là vướng: nhãn "experimental / chưa được chọn
      theo ADR-75", số CV của M1 cạnh số held-out của V4 mà không có chữ "tốt hơn", nhãn "slide đã thấy khi huấn luyện",
      thông báo giấy phép phi thương mại (Phikon-v2, ConvNeXtV2).
- [ ] **W2-4** Kịch bản demo: cache sẵn extraction, inference và 1 Insight; giữ 1 lượt Q&A chạy trực tiếp; câu hỏi tránh B2
      ("staging", "survival", "liều", "sống thêm"); giữ câu "What should I do right now?" như khoảnh khắc guardrail (đã quyết 2026-10-29).
      Quay video dự phòng.
- [ ] **W2-5** Tài liệu: `docs/phase19-20-report.md` (thêm mục đánh giá PathText), `20B-MAMBA-RUN.md`, `docs/TODO.md`; chạy
      `test_docs_consistency.py`, backend, vitest; merge về `dev` qua PR.

### Đệm (29–31/12)

- [ ] Đóng băng tính năng. Chỉ sửa lỗi chặn demo. Tập dượt lần cuối từ máy khởi động lạnh (`bash scripts/run_demo.sh`).

## 5. Ngoài phạm vi trước hạn

So sánh T1 vs M1, lớp heatmap theo từng lớp (20C-03), sửa từ điển router (cần U-7 riêng), chạy lại từ một checkout sạch,
mọi truy cập held-out (thị giác lần 2, RAG/safety), dự án tổng quát hoá miền (proposal 10/2026), huấn luyện MI-Gen trên cohort mở rộng.

## 6. Rủi ro

| Rủi ro | Ảnh hưởng | Giảm thiểu |
|--------|-----------|-----------|
| LLM trên slide thật ra fallback liên tục (như 13-09) | Phần hỏi đáp trông như hỏng | W1-1 sớm; chuẩn bị câu hỏi đã thử; giải thích fallback là thiết kế an toàn |
| PathText thiếu NSCLC hoặc ít bệnh nhân khớp | Không có E1–E3 | W1-3 là cổng go/no-go ngay tuần 1 |
| 1.5B không giữ được JSON/cite-enum | Không dùng được trong app | Vẫn trình bày như kết quả đánh giá; demo bằng 7B |
| Thêm model vào file đóng băng | Vi phạm ADR-72 | Chỉ qua `release freeze --reason` sau U-7 |
| Hết VRAM khi xen kẽ thị giác và LLM | Lỗi giữa demo | Cache trước; GPU lease đã có; 1.5B giảm áp lực |
| Rò rỉ mã TCGA từ PathText | Vi phạm R-27/R-28 | Khớp trong bộ nhớ, chỉ ghi `patient_key`, `committed_json` |

## 7. Quyết định cần người dùng chốt

- **Q1** Model thị giác cho câu chuyện chính: V4 (deployed, có held-out) hay M1 (experimental, chỉ CV)? Đề xuất: **V4 làm chính,
  M1 làm phần "hướng nâng cấp"**.
- **Q2** "Model nhỏ" theo cách A (LLM 1.5B) hay B (MI-Gen)? Đề xuất: **A**.
- **Q3** Nếu PathText không đủ bệnh nhân NSCLC dev: dùng tập con khác của PathText (không có model thị giác tương ứng, chỉ đánh giá
  E3 dạng hỏi đáp trên văn bản) hay bỏ E1–E3 và chỉ đánh giá trên bộ câu hỏi Phase 17?
- **Q4** Có cho phép thay đổi file đóng băng (U-7) để đưa 1.5B vào app không, hay 1.5B chỉ tồn tại trong harness đánh giá?
