# Tổng quan kế hoạch Milestone v1.0 — ClinicGraphRAG-WSI

> Bản tóm tắt tiếng Việt của kế hoạch trong `.planning/`. Chi tiết kỹ thuật (tiếng Anh) nằm ở
> `ROADMAP.md`, `REQUIREMENTS.md`, `research/SUMMARY.md` và `phases/NN-*/NN-CONTEXT.md`.
> Ngày lập: 2026-09-28. **Chưa có dòng code nào được viết cho milestone này.**

## 1. Paper cần tái hiện và cách chuyển sang WSI

Paper: Melon et al., *ClinicGraphRAG knowledge graph and LLM retrieval-augmented generation for
reliable clinical decision support summaries*, Discover AI 2026, 6:833
(`docs/s44163-026-01492-w.pdf`).

| Thành phần trong paper (ảnh CT 2D) | Ứng dụng WSI của mình |
|---|---|
| AGDPF-Net: ConvNeXtV2 (frozen) + Swin → nối đặc trưng → channel attention → softmax 4 lớp | **dual_path_abmil**: ConvNeXtV2-T và Swin-T frozen trích đặc trưng từng patch → channel attention (SE) → gated ABMIL → LUAD/LUSC |
| Grad-CAM | Heatmap attention của ABMIL và gallery top-k patch, ghi rõ "association, not localisation" |
| 5-fold CV, Welch + Holm, Cohen's d, ablation Table 5 | CV 5-fold × 3 chia theo bệnh viện (site-preserved), tập test chỉ mở một lần, t-test có hiệu chỉnh cho CV lặp; cột "paper-style" chỉ để so sánh |
| Clinical Query Formulation, embedding, Qdrant | Truy vấn tất định theo (lớp dự đoán × ý định), bge-m3 chạy qua Ollama, Qdrant `:memory:` nạp từ file index do mình quản lý |
| Corpus allowlist kèm metadata | 20 tài liệu có license rõ ràng (NCI PDQ, CDC, PMC-OA CC BY, NHS, Bộ Y tế…); NCCN, ESMO, WHO bị loại vì điều khoản cấm |
| "Knowledge graph" (paper **không mô tả** cụ thể) | Knowledge graph do mình tự curate: 40–70 node, mỗi cạnh có trích dẫn nguyên văn và được resolve tới chunk |
| Qwen2.5-7B-Instruct, input chỉ gồm dữ liệu đã grounded | Qwen2.5-7B Q4 chạy qua Ollama, khóa theo digest; input chặt (`extra=forbid`); JSON schema chỉ cho phép trích dẫn các ID có thật |
| Bộ lọc an toàn dựa trên luật | Router tất định (câu hỏi về liều thuốc, tiên lượng, tự hại → trả template, không gọi LLM); rule engine EN+VI; sửa lỗi (repair) hoặc fallback; audit log |
| Giao diện web "AI Insight" + hỏi đáp tiếp theo + PDF | Tab Screening, AI Insight kèm chip trích dẫn, ngăn bằng chứng (evidence drawer), chat hỏi đáp, PDF **"AI Screening Support Report"** (không gọi là "Diagnosis Report") |
| Không đánh giá RAG (paper tự thừa nhận) | **Có đánh giá**: chất lượng retrieval, mức độ grounded, precision/recall của trích dẫn, an toàn (red-team EN/VI), provenance, KG, độ trễ |

## 2. Bốn quyết định bạn đã chốt

1. **D1:** chuyển AGDPF sang WSI và làm ablation giống Table 5.
2. **D2:** dùng Qwen2.5-7B qua Ollama.
3. **D3:** dataset TCGA-NSCLC, LUAD vs LUSC.
4. **D4:** giao diện song ngữ EN/VI.

## 3. Lộ trình 15 phase (4–18)

Có hai track có thể chạy song song sau Phase 5:
- **A (vision):** 6 → 7 → 8 → 9 → 10 → 16
- **B (tri thức & LLM):** 11 → 12 → 13 → 14 → 15 → 17

| Phase | Tên | Kết quả chính | Mức trung thực mục tiêu |
|---|---|---|---|
| 4 | Feasibility spikes & repo hygiene | Đo thật trên máy: Qwen chạy được bao nhiêu token/s, bge-m3, timm, tốc độ tải GDC, WeasyPrint với tiếng Việt. Sửa `.gitignore` và lỗi MPP làm slide 20× bị từ chối | R |
| 5 | Training & evaluation contracts | CV chia theo site/bệnh nhân, checkpoint 1.1, bag nhiều encoder, scheduler, thư viện thống kê, khóa tập test, GPU lease | I+S |
| 6 | TCGA-NSCLC cohort | 150 bệnh nhân từ 28 bệnh viện, cân bằng lớp trong từng bệnh viện, test tách theo bệnh viện, downloader resumable có kiểm MD5, QC | R |
| 7 | Baseline trên dữ liệu thật | **Checkpoint thật đầu tiên** (resnet + ABMIL), có calibration và kiểm tra bias; gỡ chặn của Phase 3 | L |
| 8 | Dual-path encoders | ConvNeXtV2 + Swin, đọc patch một lần, cache feature cho toàn cohort | R |
| 9 | Fusion & ablation | `dual_path_abmil` V0–V5, thống kê đúng cách, triển khai V4 | L |
| 10 | Explainability UI | Heatmap, top-k, tab Screening, model card, i18n | R |
| 11 | Knowledge base | Registry nguồn, fetch/pin, chuẩn hóa, loại bỏ liều thuốc, chunk, KG, index bất biến | R |
| 12 | GraphRAG retrieval | Truy vấn tất định, RRF, 10 bước kiểm tra provenance, EvidencePack, bộ câu hỏi gold | I+S / R |
| 13 | Generation & safety | Provider Ollama, prompt, router, rule engine EN/VI, repair/fallback, audit | I+S / R |
| 14 | Tích hợp service | Job kind mới, lane GPU/CPU, điều phối Ollama với CUDA, các API | I+S / R |
| 15 | UI Insight, Q&A và PDF | Evidence drawer, chat, PDF có nhúng font tiếng Việt, E2E, a11y, **review tiếng Việt** | R |
| 16 | Đánh giá test giữ lại | **Mở tập test đúng một lần**; CI, calibration, kiểm tra attention, so sánh với paper | L |
| 17 | Đánh giá RAG, an toàn, hệ thống | Retrieval, grounding, red-team, provenance/KG, độ trễ | R |
| 18 | Hoàn thiện & tài liệu | Cài đặt tái lập được, ADR, **báo cáo cuối bằng tiếng Việt** | I/R |

Ký hiệu: I = implemented, S = synthetic-tested, R = real-verified, L = trained/evaluated on real
labeled data.

## 4. Kỳ vọng thực tế (nói trước để không "thổi phồng")

- LUAD vs LUSC với khoảng 120 bệnh nhân dev và 30 bệnh nhân test: AUC khoảng **0.85–0.93**. Khoảng
  tin cậy của accuracy trên tập test là ±11–13 điểm phần trăm.
- Chênh lệch ablation 0.5–1.4 điểm phần trăm như Table 5 **không thể phát hiện** với cỡ mẫu này.
  Báo cáo sẽ ghi "không phát hiện khác biệt ở cỡ mẫu này" chứ không ghi "không có khác biệt".
- Trên RTX 3050 4 GB (ước tính, sẽ đo ở Phase 4):
  - Qwen2.5-7B đạt khoảng 5–7 token/s, nên một báo cáo mất khoảng 1.5–2 phút;
  - mọi tác vụ LLM đều chạy nền kèm thanh tiến trình;
  - LLM và job GPU không bao giờ chạy cùng lúc.
- Encoder ImageNet **không phải** pathology foundation model. Kết quả chỉ phục vụ nghiên cứu và
  học tập, **không dùng để chẩn đoán**.

## 5. Việc cần bạn làm hoặc quyết định (đã đặt sẵn giá trị mặc định)

| ID | Việc | Mặc định | Phase |
|---|---|---|---|
| Q-A | Cỡ cohort: 150 bệnh nhân (≈127 GB) hay 100 (≈89 GB)? | 150 | 6 |
| Q-B | Slide 20×: cân bằng theo độ phóng đại hay chỉ dùng slide 40×? | Quyết sau khi dò header | 6 |
| Q-C | Xác nhận dự án phi thương mại (weights ConvNeXtV2 có license CC-BY-NC) | Có | 8, 11 |
| Q-D | Giảng viên có chấp nhận dùng tài liệu 4825/QĐ-BYT (Điều 15 Luật SHTT) không? | Chờ; tạm chỉ dùng evidence tiếng Anh | 11 |
| Q-E | Để kho model Ollama nằm ngoài `data/` | Có | 4 |
| Q-F | **Ai review thuật ngữ y khoa tiếng Việt?** | Chưa có người; các chuỗi tạm gắn UNVERIFIED | 13, 15 |
| Q-G | Commit manifest và CSV nhãn lên git? | Không (chỉ commit builder và sha256) | 6 |
| Q-H | Tự động tạo Insight sau mỗi lần dự đoán? | Không (người dùng tự bấm) | 15 |

Các thao tác cần làm tay:
- `ollama pull qwen2.5:7b-instruct-q4_K_M` và `ollama pull bge-m3:567m`.
- Cho phép cài `timm`, `qdrant-client`, `weasyprint`.
- Chạy downloader TCGA (vài giờ).
- Tự tải tài liệu CDC, StatPearls, NHS, BYT.
- Gán nhãn thủ công cho phần đánh giá (khoảng 10 giờ).
- Thêm các biến `WSI_*` mới vào `.env.example`, vì agent bị chặn truy cập file này.

## 6. Cách triển khai bằng GSD

```text
/gsd-progress              # xem trạng thái hiện tại (đang ở Phase 4)
/gsd-discuss-phase 4       # (tuỳ chọn) chỉnh CONTEXT trước khi lập kế hoạch
/gsd-plan-phase 4          # sinh các file 04-0x-PLAN.md từ ROADMAP + CONTEXT + research
/gsd-execute-phase 4       # thực thi, commit từng phần nhỏ, xác minh
/gsd-verify-work 4         # nghiệm thu (UAT)
```

Với các phase AI (11–13), có thể chạy thêm `/gsd-ai-integration-phase <N>` để sinh `AI-SPEC.md`
trước khi lập kế hoạch.
