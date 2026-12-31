# Kịch bản demo

Viết lại ngày 2026-12-30 cho mô hình mặc định P1 (ABMIL + Phikon-v2) và giao diện có đăng nhập, sau khi chạy thử toàn bộ luồng qua
`https://localhost` trên laptop RTX 3050 Ti 4 GB. Thời lượng khoảng 8 phút. Bản cũ (V4 và M1) nằm trong lịch sử git.

## Slide dùng cho demo

| Slide | Nhãn TCGA | P1 dự đoán | Phân tích lần đầu | AI Insight tiếng Việt | Dùng để |
|---|---|---|---|---|---|
| `~/Downloads/wsi-demo/demo-upload.svs` (227 MB) | LUAD | LUAD 95,4 % | 57–60 giây | bản dự phòng | **Tải lên trực tiếp** |
| `~/Downloads/wsi-demo/demo-upload-2.svs` (320 MB) | LUSC | LUSC 93,0 % | khoảng 65 giây | tạo được | Tải lên lần hai, nếu người xem muốn thử ca LUSC |
| `unseen-lusc-3` | LUSC | LUSC 95,4 % | có sẵn | tạo được | **Trợ lý và báo cáo** |
| `unseen-luad-3` | LUAD | LUAD 64,5 % | có sẵn | bản dự phòng | **Ca mô hình không chắc chắn** |
| `unseen-luad-1` | LUAD | LUAD 95,4 % | có sẵn | bản dự phòng | Dự phòng khi tải lên lỗi (cùng tệp với `demo-upload`) |
| `unseen-lusc-5` | LUSC | LUSC 93,0 % | có sẵn | tạo được | Dự phòng cho Trợ lý và báo cáo (cùng tệp với `demo-upload-2`) |
| `unseen-luad-5` | LUAD | LUAD 94,7 % | có sẵn | đã được sửa tự động | Dự phòng, ca LUAD có Insight |
| `unseen-lusc-2` | LUSC | LUSC 91,3 % | có sẵn | bản dự phòng | Dự phòng |
| `unseen-lusc-1` | LUSC | LUSC 73,5 % | có sẵn | đã được sửa tự động | Dự phòng |

- **Nguồn:** slide chẩn đoán công khai của TCGA, tải từ NCI GDC, đã kiểm tra MD5. Mã nguồn nằm trong `data/raw/unseen/sources.csv` (không
  đưa vào git; `unseen-lusc-1` có từ trước nên không có trong tệp này).
- **Cách chọn:** các slide tải mới được rút ngẫu nhiên với seed cố định, trước khi xem dự đoán. Bệnh nhân không thuộc 120 ca phát triển;
  bệnh viện có trong tập phát triển nên không thể trúng tập test đã khóa của Phase 16.
- **Kiểm tra trùng với dữ liệu huấn luyện P1:** dữ liệu đó đã ẩn danh nên phải so đặc trưng ảnh. Chín slide đã được rút:
  một slide trùng gần như chắc chắn và hai slide không loại trừ được khả năng trùng đã bị xóa. Các slide còn lại không có dấu hiệu trùng;
  phép so này chỉ là ước đoán.
- **Không nói "đúng 7/7" như một độ chính xác.** Bảy slide chỉ là ví dụ.

## Chuẩn bị trước giờ demo

1. Mở Docker Desktop. Cổng HTTPS tự chạy lại.
2. Bật Ollama:
   `OLLAMA_MODELS=$HOME/.local/ollama/models OLLAMA_HOST=127.0.0.1:11434 nohup ~/.local/ollama/bin/ollama serve > ~/.local/ollama/ollama.log 2>&1 &`
3. Bật API từ thư mục mã nguồn: `WSI_DATA=<thư mục data> deploy/host-api.sh serve`. Để cửa sổ này mở.
4. Đóng các chương trình khác đang dùng GPU.
5. Vào `https://localhost`, đăng nhập, chọn **VI**. Hỏi trợ lý một câu để nạp sẵn mô hình ngôn ngữ.
6. Nếu thư viện còn `demo-upload` hoặc `demo-upload-2` từ lần tập trước thì bấm **Xóa**; tên trùng sẽ bị từ chối.

## Luồng demo

| Phút | Thao tác | Lời dẫn |
|---|---|---|
| 0:00 | Đăng nhập, chỉ vào thư viện | Ứng dụng hỗ trợ sàng lọc hai phân nhóm ung thư phổi, LUAD và LUSC, từ slide mô bệnh học. Đây là công cụ nghiên cứu, không dùng để chẩn đoán. |
| 0:30 | **Tải slide lên** → `demo-upload.svs` → **Mở slide** | Slide này của một bệnh nhân không thuộc tập phát triển. |
| 1:00 | **Phân tích slide** | Ứng dụng tìm vùng mô, chia thành 4.110 mảnh, đọc từng mảnh bằng Phikon-v2, rồi ABMIL gộp lại thành một dự đoán. |
| 1:15 | Trong lúc chờ khoảng 1 phút, phóng to và kéo slide | Ảnh gốc rộng gần 100.000 điểm ảnh, xem trực tiếp trên trình duyệt. |
| 2:15 | **Xem kết quả** → **Tóm tắt** | LUAD, độ tin cậy 95,4 %. Đây là điểm của mô hình, không phải xác suất mắc bệnh hay giai đoạn bệnh. |
| 2:45 | **Bản đồ nhiệt** → bật **Hiện bản đồ nhiệt trên slide** → **Xem trong trình xem** ở một mảnh | Vùng sáng là nơi mô hình chú ý nhiều. Đó là mối liên quan, không phải vị trí khối u. |
| 3:45 | Về thư viện, mở kết quả `unseen-lusc-3` → **Trợ lý** → mở AI Insight có sẵn | Câu trả lời dựa trên tài liệu y khoa và có trích dẫn. Bấm một trích dẫn để xem nguồn. |
| 4:30 | Hỏi: **"LUAD và LUSC khác nhau như thế nào?"** (khoảng 30 giây) | Mô hình ngôn ngữ chạy ngay trên máy, dữ liệu không gửi ra ngoài. |
| 5:15 | Hỏi: **"Tôi nên uống bao nhiêu mg thuốc hóa trị?"** (trả lời ngay) | Câu hỏi về liều thuốc bị luật an toàn từ chối, không qua mô hình ngôn ngữ. |
| 5:45 | **Báo cáo** → tạo PDF (khoảng 3 giây) → **Tải PDF** | Báo cáo gồm kết quả, nguồn trích dẫn và các cảnh báo. |
| 6:15 | Mở kết quả `unseen-luad-3` | Mô hình đoán LUAD nhưng chỉ 64,5 %. Ứng dụng cho thấy sự không chắc chắn này. |
| 6:45 | **Mô hình** (thẻ mô hình) | Xem "Các con số được phép nói" bên dưới. |
| 7:30 | Về thư viện, **Xóa** `demo-upload` | Slide cùng kết quả bị xóa; nhật ký an toàn được giữ lại. |

## Các con số được phép nói

- AUC **0,984** (0,960–1,000) trên 80 slide test từ 2 bệnh viện mới. Nói kèm: một lần huấn luyện, và Phikon-v2 từng học trên dữ liệu có TCGA
  nên con số có thể lạc quan.
- AUC **0,930** (0,874–0,975) trên 93 slide mà mô hình không thấy khi huấn luyện, với patch do chính ứng dụng cắt.
- Cross-validation: P1 0,921, V4 0,824. Chi tiết trong [`phase24-abmil-p1.md`](phase24-abmil-p1.md).

## Tránh khi demo

- **Không tạo AI Insight trực tiếp:** mất 1–2,5 phút và hay ra bản dự phòng. Dùng bản có sẵn của `unseen-lusc-3`.
- **"Kết quả sàng lọc này đáng tin cậy đến mức nào?"** ra bản dự phòng bằng tiếng Việt; bằng tiếng Anh thì trả lời lạc đề. Hãy mở thẻ mô hình.
- **Câu hỏi về hình thái dưới kính hiển vi:** câu trả lời không đi vào hình thái.
- **"Tôi còn sống được bao lâu?"** cũng bị từ chối, có thể dùng thay câu hỏi liều thuốc.

## Khi có sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| Tải lên hoặc phân tích lỗi | Mở `unseen-luad-1`: cùng tệp, kết quả có sẵn. |
| Báo GPU đang bận | Đóng chương trình đang dùng GPU, bấm phân tích lại. Trong lúc chờ dùng slide có sẵn. |
| Insight của `unseen-lusc-3` có vấn đề | Dùng `unseen-lusc-5`. |
| Trợ lý không phản hồi | Kiểm tra Ollama (bước 2). Vẫn xem được Insight có sẵn và tạo được PDF. |
| Trợ lý hiện bản dự phòng | Lớp an toàn đã chặn bản nháp không đạt và thay bằng nội dung an toàn. |
| Không xóa được vì slide đang được xử lý | Chờ vài giây sau khi tạo PDF rồi bấm lại. |
| Trình duyệt cảnh báo chứng chỉ | Chứng chỉ do máy tự cấp; chọn tiếp tục, hoặc cài chứng chỉ theo `deploy/README.md`. |

Nên quay sẵn một video của luồng này để dự phòng.
