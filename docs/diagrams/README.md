# Diagram của dự án

Mã nguồn Mermaid nằm trong `src/`, ảnh đã render nằm trong `svg/` (dùng cho web, phóng to không vỡ) và `png/` (độ phân giải ×2, dùng để chèn vào Word/PDF). Sửa file `.mmd` rồi chạy `./render.sh` để render lại.

| # | Diagram | Nội dung |
|---|---|---|
| 01 | [Kiến trúc hệ thống](png/01-kien-truc-he-thong.png) | Frontend, backend FastAPI, worker, lưu trữ, GPU lease, Ollama, CLI |
| 02 | [Luồng xử lý tổng quan](png/02-luong-xu-ly-tong-quan.png) | Từ ảnh WSI tới dự đoán, GraphRAG, LLM và báo cáo PDF |
| 03 | [Pipeline thị giác](png/03-pipeline-thi-giac.png) | Phát hiện mô, lưới patch, encoder, cache đặc trưng, MIL, heatmap |
| 04 | [Mô hình dual_path_abmil V4](png/04-mo-hinh-dual-path-v4.png) | Hai nhánh encoder, channel attention, gated attention, các biến thể V1–V5 |
| 05 | [Dữ liệu và quy trình đánh giá](png/05-du-lieu-va-danh-gia.png) | Cohort 150 slide, CV 5×3 theo bệnh viện, đăng ký trước, khóa tập test |
| 06 | [Xây dựng kho tri thức](png/06-xay-dung-kho-tri-thuc.png) | Danh mục nguồn, chuẩn hóa, loại liều thuốc, KG, embedding, audit, index bất biến |
| 07 | [GraphRAG retrieval](png/07-graphrag-retrieval.png) | Truy vấn xác định, vector + KG, RRF, kiểm tra nguồn gốc, EvidencePack |
| 08 | [Sinh văn bản và an toàn](png/08-sinh-van-ban-an-toan.png) | Router, cache, LLM, rule engine, vòng sửa, dự phòng, audit |
| 09 | [Sequence: tạo AI Insight](png/09-sequence-ai-insight.png) | Tương tác người dùng → frontend → API → worker → GraphRAG → Ollama |
| 10 | [Sequence: phân xử GPU](png/10-phan-xu-gpu.png) | GPU lease, giải phóng Ollama trước job CUDA |
| 11 | [Tiến độ (Gantt)](png/11-tien-do-gantt.png) | Phase 1–20 theo thời gian |
| 12 | [Hạ tầng Kaggle](png/12-ha-tang-kaggle.png) | git bundle, dataset private, notebook, tập test không lên Kaggle |
| 13 | [Kiến trúc context_mil](png/13-context-mil.png) | Mixer identity / TransMIL / MambaMIL dùng chung phần chiếu và head |

## Bản Archify

Các diagram 01, 02, 08, 09 và 12 đã được vẽ lại bằng [Archify](https://github.com/tt-a1i/archify) và được báo cáo tổng quan dùng thay cho bản Mermaid.

| Diagram | Ảnh xuất (PNG · SVG) | HTML tương tác |
|---|---|---|
| 01 Kiến trúc runtime | `archify/kien-truc-runtime.{png,svg}` | `.archify/architecture-kien-truc-runtime-*/` |
| 02 Luồng xử lý tổng quan | `archify/luong-xu-ly-tong-quan.{png,svg}` | `.archify/dataflow-luong-xu-ly-tong-quan-*/` |
| 08 Sinh văn bản và an toàn | `archify/sinh-van-ban-an-toan.{png,svg}` | `.archify/workflow-sinh-van-ban-an-toan-*/` |
| 09 Sequence AI Insight | `archify/tao-ai-insight.{png,svg}` | `.archify/sequence-tao-ai-insight-*/` |
| 12 Hạ tầng Kaggle | `archify/ha-tang-kaggle.{png,svg}` | `.archify/architecture-ha-tang-kaggle-*/` |

`.archify/` không nằm trong git (`.git/info/exclude`). Mỗi thư mục có `candidate.json` (nguồn) và file HTML; sửa `candidate.json` rồi chạy lại `archify finalize`, sau đó xuất lại ảnh bằng nút Export.
