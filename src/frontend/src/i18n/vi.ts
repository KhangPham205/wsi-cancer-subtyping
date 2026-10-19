import type { MessageKey } from "./en";

/**
 * VI drafts written by the executor. UNVERIFIED: not reviewed by a medical translator (D-44, Q-F open).
 * "bước" is used for a prediction step; never "giai đoạn", "chẩn đoán", "mức độ nặng" or "nguy cơ" (UI-SPEC E-2, D-37).
 */
export const vi = {
  // Tabs and language
  "tabs.processing": "Xử lý",
  "tabs.analysis": "Phân tích AI",
  "tabs.screening": "Sàng lọc",
  "tabs.aria_label": "Các mục của bảng bên phải",
  "lang.label": "Ngôn ngữ",
  "lang.review_notice":
    "Văn bản tiếng Việt là bản nháp và chưa được dịch giả y khoa rà soát (UNVERIFIED).",
  "i18n.unverified": "UNVERIFIED",
  "i18n.unverified_title": "Văn bản tiếng Việt chưa được dịch giả y khoa rà soát.",

  // App header and status bar
  "app.title": "Trình xem WSI",
  "app.subtitle": "Phần 3 · Mô, các mảnh & Phân tích AI",
  "status.no_slide": "Chưa chọn slide",
  "status.slide": "Slide đang mở: {name}",
  "status.zoom": "Thu phóng: {zoom}×",

  // Slide browser and metadata panel
  "slides.title": "Slide",
  "slides.refresh_title": "Làm mới danh sách slide",
  "slides.refresh_aria": "Làm mới",
  "slides.loading": "Đang tải danh sách slide…",
  "slides.empty": "Không tìm thấy slide nào. Hãy đặt các tệp .svs vào {path} rồi khởi động lại backend.",
  "metadata.title": "Siêu dữ liệu",
  "metadata.loading": "Đang tải siêu dữ liệu…",
  "metadata.select": "Chọn một slide để xem.",
  "metadata.slide": "Tên slide",
  "metadata.width": "Chiều rộng",
  "metadata.height": "Chiều cao",
  "metadata.native_levels": "Số mức gốc",
  "metadata.mpp_x": "MPP theo X",
  "metadata.mpp_y": "MPP theo Y",
  "metadata.objective_power": "Độ phóng đại vật kính",
  "metadata.vendor": "Hãng sản xuất",
  "metadata.file_size": "Dung lượng tệp",
  "metadata.px": "{value} điểm ảnh",
  "metadata.pyramid": "Các mức kim tự tháp ({count})",
  "metadata.col_level": "Mức",
  "metadata.col_dimensions": "Kích thước",
  "metadata.col_downsample": "Hệ số thu nhỏ",

  // Viewer
  "viewer.grid_dense_hint": "phóng to để xem tất cả các mảnh",
  "viewer.heatmap_rotated": "Bản đồ nhiệt bị ẩn khi khung nhìn đang xoay",
  "viewer.heatmap_size_mismatch": "Kích thước bản đồ nhiệt không khớp với lưới mảnh; không được vẽ",
  "viewer.tooltip.attention": "Hạng {rank}/{n} · chú ý {value}",
  "viewer.tooltip.contribution": "Hạng {rank}/{n} · đóng góp {value}",

  // Screening tab
  "screening.predicted_subtype": "Phân nhóm do mô hình dự đoán",
  "screening.class_list": "Các lớp đầu ra của mô hình",
  "screening.select_slide": "Chọn một slide",
  "screening.loading": "Đang tải kết quả sàng lọc…",
  "screening.load_error":
    "Không tải được trạng thái phân tích ({code}). Hãy tải lại trang hoặc kiểm tra xem backend có đang chạy không.",
  "screening.no_patch_data":
    "Slide này chưa có dữ liệu mảnh đã lưu. Hãy tạo mảnh ở tab Xử lý, rồi chạy dự đoán ở tab Phân tích AI.",
  "screening.no_inference": "Chưa có dự đoán. Hãy chạy một dự đoán ở tab Phân tích AI.",
  "screening.extract_first": "Hãy trích xuất đặc trưng trước, ở tab Phân tích AI.",
  "screening.stale": "Kết quả đã cũ — hãy chạy lại xử lý và dự đoán",
  "screening.inference_queued": "Dự đoán đang chờ · {step}",
  "screening.inference_running": "Dự đoán đang chạy · {step}",
  "screening.no_model": "Chưa có mô hình — cần huấn luyện hoặc checkpoint.",
  "screening.card_missing": "Chưa đăng ký thẻ mô hình — chưa rõ hiệu năng",
  "screening.card_invalid": "Không xác thực được thẻ mô hình — chưa rõ hiệu năng.",
  "screening.honesty_unknown": "KHÔNG RÕ — chưa có thẻ mô hình",
  "screening.honesty_meaning.trained":
    "Được huấn luyện trên các slide thật có nhãn. Không phải bằng chứng về hiệu năng lâm sàng.",
  "screening.honesty_meaning.synthetic":
    "Được tạo từ dữ liệu kiểm thử tổng hợp. Đầu ra không có ý nghĩa.",
  "screening.honesty_meaning.unknown":
    "Chưa đăng ký thẻ mô hình nên không rõ mô hình được huấn luyện như thế nào.",
  "screening.tag.calibrated": "đã hiệu chỉnh",
  "screening.tag.calibrated_t": "đã hiệu chỉnh theo nhiệt độ (T = {t})",
  "screening.tag.uncalibrated": "softmax chưa hiệu chỉnh",
  "screening.raw_softmax": "Softmax thô",
  "screening.calibration_note": "Ghi chú hiệu chỉnh",
  "screening.error":
    "Không tải được kết quả sàng lọc ({code}). Hãy thử lại; nếu vẫn lỗi, hãy kiểm tra nhật ký backend.",
  "screening.texts_unavailable": "Không tải được các văn bản an toàn — đã ẩn kết quả sàng lọc.",
  "screening.texts_unavailable_hint": "Hãy tải lại trang; nếu vẫn lỗi, hãy kiểm tra nhật ký backend.",

  // Heatmap
  "heatmap.title": "Bản đồ nhiệt chú ý",
  "heatmap.toggle": "Hiện bản đồ nhiệt trên slide",
  "heatmap.layer": "Lớp",
  "heatmap.layer.attention": "Chú ý",
  "heatmap.layer.contribution": "Đóng góp cho {class}",
  "heatmap.norm": "Thang",
  "heatmap.norm.rank": "Thứ hạng (tương đối)",
  "heatmap.norm.linear": "Tuyến tính",
  "heatmap.norm_fixed_hint": "Các lớp đóng góp luôn dùng thang đối xứng cố định.",
  "heatmap.opacity": "Độ mờ",
  "heatmap.top_pct": "Hiện top",
  "heatmap.outlines": "Viền các mảnh hàng đầu",
  "heatmap.legend.low": "Thấp hơn",
  "heatmap.legend.high": "Cao hơn",
  "heatmap.legend.pos": "Ủng hộ {class}",
  "heatmap.legend.neg": "Ủng hộ lớp còn lại",
  "heatmap.legend.neg_multiclass": "Ủng hộ các lớp khác",
  "heatmap.legend.norm_rank": "Thứ hạng trong slide này",
  "heatmap.legend.norm_linear": "Thang tuyến tính",
  "heatmap.legend.norm_symmetric": "Thang tuyến tính đối xứng",
  "heatmap.stats":
    "Số mảnh hiệu dụng {n_eff} trên {n} · 10% mảnh hàng đầu chiếm {mass} lượng chú ý",
  "heatmap.near_uniform":
    "Mức chú ý gần như đồng đều trên slide này nên bản đồ chỉ phân biệt các vùng rất yếu. Đây là một heuristic hiển thị, không phải kiểm định đã được xác thực.",
  "heatmap.unavailable": "Không có bản đồ nhiệt ({reason})",
  "heatmap.reason.attention_missing": "không có dữ liệu chú ý nào được lưu cho dự đoán này",
  "heatmap.reason.attention_invalid": "dữ liệu chú ý đã lưu không qua được bước xác thực",
  "heatmap.reason.manifest_missing": "thiếu manifest các mảnh",
  "heatmap.reason.manifest_mismatch": "dữ liệu chú ý không khớp với manifest các mảnh",
  "heatmap.reason.grid_misaligned": "vị trí các mảnh không tạo thành lưới đều",
  "heatmap.reason.no_class_contribution": "kết quả này không có lớp đóng góp theo từng lớp",
  "heatmap.loading": "Đang tải bản đồ nhiệt…",
  "heatmap.image_error":
    "Không tải được ảnh bản đồ nhiệt. Hãy tắt rồi bật lại bản đồ nhiệt để thử lại.",

  // Patch gallery
  "gallery.title": "Các mảnh được chú ý nhiều nhất",
  "gallery.least": "Các mảnh được chú ý ít nhất",
  "gallery.least_overlap_note":
    "Slide này có ít mảnh nên một số ô ở đây cũng có thể xuất hiện trong danh sách được chú ý nhiều nhất.",
  "gallery.tile_alt": "Mảnh hạng {rank}/{n}",
  "gallery.rank_pct": "hàng đầu {pct}",
  "gallery.coords": "x {x}, y {y}",
  "gallery.supports_tab": "Ủng hộ {class} nhiều nhất",
  "gallery.show_in_viewer": "Xem trong trình xem",
  "gallery.image_unavailable": "Không có ảnh mảnh",

  // Slide overview
  "overview.original": "Gốc",
  "overview.heatmap": "Bản đồ nhiệt",
  "overview.alt.original": "Ảnh tổng quan slide",
  "overview.alt.heatmap": "Ảnh tổng quan slide kèm bản đồ nhiệt chú ý",
  "overview.unavailable": "Không có ảnh tổng quan",

  // Model card
  "modelcard.title": "Thẻ mô hình",
  "modelcard.card_statement": "Tuyên bố của thẻ mô hình",
  "modelcard.license_nc": "Giấy phép phi thương mại: CC-BY-NC-4.0",
  "modelcard.na": "không có",
  "modelcard.loading": "Đang tải thẻ mô hình…",
  "modelcard.metrics.name": "Chỉ số",
  "modelcard.metrics.value": "Giá trị",
  "modelcard.ci95": "KTC 95%",
  "modelcard.held_out.not_evaluated": "chưa đánh giá",
  "modelcard.held_out.evaluated": "đã đánh giá",
  "modelcard.row.version": "Phiên bản",
  "modelcard.row.architecture": "Kiến trúc",
  "modelcard.row.encoders": "Bộ mã hóa đặc trưng",
  "modelcard.row.training_data": "Dữ liệu huấn luyện",
  "modelcard.row.patients": "Số bệnh nhân",
  "modelcard.row.slides": "Số slide",
  "modelcard.row.institutions": "Số cơ sở",
  "modelcard.row.cv_roc_auc": "ROC-AUC kiểm định chéo",
  "modelcard.row.held_out_test": "Kiểm thử giữ lại",
  "modelcard.row.calibration": "Hiệu chỉnh",
  "modelcard.row.limitations": "Hạn chế",
  "modelcard.row.protocol": "Giao thức",
  "modelcard.row.provenance": "Nguồn gốc",
  "modelcard.row.weights_sha": "SHA-256 trọng số (12 ký tự đầu)",
  "modelcard.row.label_source": "Nguồn nhãn",

  // About data
  "about.title": "Về dữ liệu",
  "about.ack": "Ghi nhận",
  "about.citation": "Trích dẫn",
  "about.loading": "Đang tải…",
  "about.error": "Không tải được văn bản về dữ liệu. Hãy tải lại để thử lại.",

  // Backend error codes
  "error.unknown": "Đã xảy ra lỗi ({code}). Hãy thử lại.",
  "error.inference_not_found":
    "Không tìm thấy dự đoán đã lưu cho slide này. Hãy chạy một dự đoán ở tab Phân tích AI.",
  "error.slide_not_found": "Không tìm thấy slide này. Hãy tải lại danh sách slide và chọn lại.",
  "error.model_unavailable": "Chưa có mô hình — cần huấn luyện hoặc checkpoint.",
  "error.patch_not_found":
    "Không tìm thấy mảnh đó trong dữ liệu mảnh đã lưu. Hãy chạy lại bước xử lý cho slide này.",
  "error.stale_inference": "Kết quả đã cũ — hãy chạy lại xử lý và dự đoán",
  "error.heatmap_unavailable":
    "Không dựng được bản đồ nhiệt cho dự đoán này. Hãy chạy lại dự đoán ở tab Phân tích AI.",
  "error.invalid_heatmap_params":
    "Các thiết lập bản đồ nhiệt đó không hợp lệ. Hãy đặt lại các điều khiển bản đồ nhiệt rồi thử lại.",
  "error.model_card_not_found": "Chưa đăng ký thẻ mô hình — chưa rõ hiệu năng",
  "error.model_card_invalid": "Không xác thực được thẻ mô hình — chưa rõ hiệu năng.",
  "error.invalid_id": "Mã định danh đó không hợp lệ. Hãy tải lại trang và chọn lại slide.",
} satisfies Record<MessageKey, string>;
