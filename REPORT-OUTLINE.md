# Đề cương báo cáo MambaMIL

## Mục tiêu và phạm vi

Báo cáo tập trung vào MambaMIL cho phân loại LUAD/LUSC từ ảnh whole-slide image (WSI). TransMIL được dùng làm phương pháp benchmark. Câu hỏi chính là: trong cùng pipeline ContextMIL, với cùng feature, split và cấu hình huấn luyện, mixer Bi-Mamba cho kết quả thế nào so với mixer TransMIL?

Trong báo cáo, cần định nghĩa rõ M1 theo triển khai của dự án: **ContextMIL với Hilbert-ordered bidirectional Mamba mixer**. Không nên hàm ý rằng M1 là bản sao nguyên trạng của kiến trúc MambaMIL trong một bài báo khác.

## Bố cục đề xuất

### Abstract

Tóm tắt trong một đoạn, khoảng 150–250 từ:

1. Bối cảnh và bài toán phân loại LUAD/LUSC từ WSI.
2. Phương pháp: feature Phikon-v2 đã trích xuất, ContextMIL và mixer Hilbert-ordered Bi-Mamba.
3. Dữ liệu và giao thức: 120 slide phát triển, đánh giá 5-fold × 3 repeats; held-out không được dùng trong các run CV này.
4. Kết quả chính: M1 đạt ROC-AUC CV trung bình 0,8417, corrected 95% CI [0,7664; 0,9169].
5. Kết luận giới hạn: so sánh paired theo protocol với TransMIL chưa hoàn tất, nên chưa xác định phương pháp nào tốt hơn.

Viết Abstract sau khi các bảng kết quả cuối cùng đã được xác minh.

### 1. Introduction

1. Giới thiệu WSI và nhu cầu phân loại LUAD/LUSC ở mức slide.
2. Giải thích khó khăn: WSI có kích thước lớn, nhãn thường chỉ có ở mức toàn slide, còn các patch trong slide có quan hệ không gian và ngữ cảnh.
3. Giới thiệu MIL như cách học từ nhãn slide và động lực khảo sát một mixer có thể truyền thông tin giữa các patch.
4. Nêu câu hỏi nghiên cứu và phạm vi đánh giá MambaMIL với TransMIL trong cùng pipeline.
5. Liệt kê đóng góp đã thực hiện, chẳng hạn tích hợp Bi-Mamba vào ContextMIL, dùng Hilbert order từ tọa độ patch, và đánh giá theo giao thức CV chung.

Không mô tả hệ thống như công cụ chẩn đoán lâm sàng; kết quả hiện tại là đánh giá nghiên cứu trên cohort phát triển.

### 2. Related Work

#### 2.1 Multiple Instance Learning cho WSI

Giải thích bag, instance, nhãn slide và attention pooling. Dùng Attention-based Deep MIL làm nền tảng cho cách tổng hợp patch.

#### 2.2 Transformer-based MIL

Tóm tắt TransMIL: mô hình hóa tương quan giữa patch bằng Transformer và khai thác thông tin không gian.

#### 2.3 Mamba và State Space Model cho WSI

Giới thiệu selective state-space model và các nghiên cứu đã áp dụng Mamba/SSM vào MIL cho WSI. Nêu các khác biệt về thứ tự chuỗi, cách dùng tọa độ và kiến trúc phụ trợ nếu có liên quan.

#### 2.4 Vị trí của nghiên cứu này

Mô tả khoảng trống cụ thể của thí nghiệm: khảo sát mixer Bi-Mamba trong ContextMIL và đối chiếu với TransMIL khi giữ chung feature, split, head và cấu hình train. Không tuyên bố lĩnh vực chưa từng dùng Mamba hoặc TransMIL cho WSI.

### 3. Proposed Method

#### 3.1 Tổng quan pipeline

Đưa sơ đồ: **WSI → patch và manifest → feature Phikon-v2 → tọa độ lưới → Hilbert ordering → Bi-Mamba → class-specific attention → dự đoán LUAD/LUSC**.

#### 3.2 Feature patch

Mô tả mỗi patch được biểu diễn bằng embedding Phikon-v2 1.024 chiều. Encoder được dùng để trích xuất feature đầu vào; M1 không fine-tune Phikon-v2 trong run CV được báo cáo.

#### 3.3 Tọa độ và Hilbert ordering

Mô tả tọa độ patch ở dạng ô lưới nguyên `(row, col)` và cách Hilbert curve sắp patch thành chuỗi trước khi đưa vào mixer.

#### 3.4 ContextMIL và Mamba mixer

Mô tả các bước chính:

1. Chiếu feature 1.024 chiều xuống hidden dimension 256, qua ReLU và dropout 0,25.
2. LayerNorm và Bi-Mamba mixer: một lượt xuôi, một lượt ngược, kết hợp residual.
3. Trả token về thứ tự patch ban đầu.
4. Gated attention riêng theo lớp để tạo logits LUAD/LUSC.

Ghi cấu hình M1: `d_model=256`, `d_state=16`, `d_conv=4`, `expand=2`, không dùng Fourier positional encoding. Nếu trình bày attention map, ghi rõ attention không phải bằng chứng định vị khối u.

### 4. EXPERIMENTS AND RESULTS

#### 4.1 Dataset và split

Nêu cohort phát triển gồm 120 slide/120 bệnh nhân và việc held-out được giữ riêng, không gắn vào các run CV. Giải thích đây là repeated cross-validation, không phải một phép chia cố định train/validation/test.

#### 4.2 Benchmark methods

Mô tả vai trò của từng model:

1. P1: ABMIL với feature Phikon-v2.
2. P1-cls: ContextMIL với identity mixer.
3. T1: ContextMIL với TransMIL dùng tọa độ lưới thật.
4. M1: ContextMIL với Hilbert-ordered Bi-Mamba.
5. T1-orig: biến thể bổ sung, trình bày riêng nếu cần.

Nếu đưa V4 vào, ghi rõ đây là model tham chiếu từ Phase 9 với encoder và kiến trúc khác; không diễn giải như so sánh mixer trực tiếp.

#### 4.3 Training setup và metrics

Ghi repeated CV 5 folds × 3 repeats, các pin chung của protocol, learning rate `1e-4`, dropout `0.25`, tối đa 8.192 patch mỗi bag khi train, optimizer, early stopping và thiết lập scheduler. Báo cáo ROC-AUC cùng corrected CI; thêm balanced accuracy, Macro-F1, Brier và ECE khi có kết quả đã xác minh.

Nêu rằng training dùng bag được lấy mẫu theo cấu hình, còn validation và inference dùng full bag. ContextMIL không được chia thành các chunk khi inference.

#### 4.4 Kết quả chính

Bảng kết quả hiện có trong hồ sơ run:

| Model | ROC-AUC trung bình | Corrected 95% CI | Vai trò |
|---|---:|---:|---|
| T1 | 0,8421 | [0,7571; 0,9272] | TransMIL benchmark |
| M1 | 0,8417 | [0,7664; 0,9169] | Phương pháp trọng tâm |

Diễn giải đây là các ước lượng CV trên tập phát triển. Hồ sơ 20C hiện ghi paired comparison theo protocol chưa được tính; không kết luận M1 tốt hơn hay kém hơn T1 từ hai giá trị trung bình này.

#### 4.5 Kết quả phụ

M1 hiện có balanced accuracy 0,7250, Macro-F1 0,7185, Brier 0,2032 và ECE 0,1914 trước calibration. Có thể thêm tài nguyên GPU và thời gian chạy nếu xác nhận được phép đo dùng cùng phương pháp. Chỉ đưa M1-uni hoặc M1-pe vào bảng nếu có run CV hoàn tất và artefact đã xác minh.

#### 4.6 Hình và bảng nên có

1. Sơ đồ pipeline WSI-to-prediction.
2. Sơ đồ Hilbert ordering và hai chiều scan của Mamba.
3. Bảng cohort, split và cấu hình train.
4. Biểu đồ ROC-AUC theo fold/repeat hoặc điểm trung bình kèm CI.
5. Ví dụ heatmap trên slide phát triển, có chú thích attention và không phải localization.

### 5. Discussion

1. Diễn giải kết quả M1 trong phạm vi cohort và giao thức CV đang có.
2. Thảo luận việc M1 và T1 có mean ROC-AUC gần nhau, đồng thời CI còn rộng.
3. Chỉ diễn giải ưu thế hoặc khác biệt sau khi có paired tests đã đăng ký và kiểm định đa so sánh.
4. Nêu giới hạn: chỉ 120 slide phát triển, held-out chưa được đánh giá, kết quả phụ thuộc feature Phikon-v2, và chưa có paired comparison hoàn chỉnh.
5. Nêu rằng heatmap attention mô tả tín hiệu mô hình, không xác nhận vùng mô học hay định vị ung thư.
6. Ghi hạn chế giấy phép Phikon-v2 theo hồ sơ dự án khi bàn về khả năng tái sử dụng.

### 6. Conclusion

Tóm tắt phương pháp M1, giao thức đánh giá và kết quả chính. Kết luận rằng M1 đã được đánh giá bằng repeated CV trên cohort phát triển; chưa xếp hạng M1 với TransMIL do paired comparison chưa hoàn tất. Nêu bước tiếp theo: hoàn tất kiểm định theo protocol, rồi chỉ đánh giá held-out nếu điều kiện đã đăng ký được đáp ứng.

### References

Đặt danh mục tài liệu tham khảo sau Conclusion. Các nguồn nền tảng nên gồm:

1. Ilse et al., *Attention-based Deep Multiple Instance Learning*, ICML 2018: https://proceedings.mlr.press/v80/ilse18a.html
2. Shao et al., *TransMIL: Transformer based Correlated Multiple Instance Learning for Whole Slide Image Classification*, NeurIPS 2021: https://proceedings.neurips.cc/paper_files/paper/2021/file/10c272d06794d3e5785d5e7c5356e9ff-Paper.pdf
3. Gu and Dao, *Mamba: Linear-Time Sequence Modeling with Selective State Spaces*: https://arxiv.org/abs/2312.00752
4. Yang et al., *MambaMIL: Enhancing Long Sequence Modeling with Sequence Reordering in Computational Pathology*, MICCAI 2024: https://papers.miccai.org/miccai-2024/paper/3255_paper.pdf
5. Filiot et al., *Phikon-v2, A large and public feature extractor for biomarker prediction*: https://arxiv.org/abs/2409.09173

## Hướng dẫn giữ tính chính xác

1. Phân biệt run M1 đã ký với run cũ có protocol deviation; không gộp các số liệu của hai run.
2. Gọi ROC-AUC CV là **ước lượng trên development set**, không gọi là held-out/test performance.
3. Không tuyên bố model thắng khi paired comparison và hiệu chỉnh Holm chưa được báo cáo.
4. Trước khi nộp, đối chiếu số liệu với run manifest và hồ sơ Phase 20 mới nhất.

## Hồ sơ dự án tham khảo

- [Hồ sơ tổng hợp Phase 19–20 trên nhánh phase20c-compare](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/docs/phase19-20-report.md)
- [Hồ sơ CV Mamba và refit M1](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/.planning/phases/20-transmil-vs-mambamil/20B-MAMBA-RUN.md)
- [Hồ sơ so sánh 20C](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/.planning/phases/20-transmil-vs-mambamil/20C-COMPARE-RUN.md)
