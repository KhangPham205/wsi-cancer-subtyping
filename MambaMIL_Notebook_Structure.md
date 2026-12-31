Tên đề xuất cho đề tài nghiên cứu
Tiếng Việt: Nghiên cứu phương pháp phân loại ung thư phổi LUAD và LUSC trên ảnh toàn tiêu bản mô bệnh học (WSI) kết hợp hệ thống hỏi đáp hỗ trợ bác sĩ.

Tiếng Anh: Lung Cancer Subtype Classification on Whole Slide Images with an AI-powered Question Answering System.

### **I. Environment & Configuration**

| STT | Section           | Nội dung                                                 |
| --- | ----------------- | -------------------------------------------------------- |
| 01  | Environment Setup | Cài đặt thư viện, kiểm tra GPU, CUDA, PyTorch và Mamba   |
| 02  | Configuration     | Input mode, dataset paths, model config, training config |
| 03  | General Utilities | Seed, logger, device, file management                    |

### **II. Data Ingestion & Preprocessing**

| STT | Section              | Nội dung                                             | Chế độ    |
| --- | -------------------- | ---------------------------------------------------- | --------- |
| 04  | Dataset Loading      | Đọc metadata, labels và kiểm tra dataset             | Cả hai    |
| 05  | Tissue Segmentation  | Xác định vùng mô trên WSI                            | `raw_wsi` |
| 06  | Patch Extraction     | Cắt patches và lưu coordinates                       | `raw_wsi` |
| 07  | Feature Extraction   | Trích xuất embedding bằng TRIDENT và feature encoder | `raw_wsi` |
| 08  | Feature Loading      | Đọc features và coordinates từ H5                    | Cả hai    |
| 09  | Dataset Validation   | Kiểm tra feature dimensions, coordinates và labels   | Cả hai    |
| 10  | Dataset Splitting    | Patient-level Train/Val/Test split                   | Cả hai    |
| 11  | Dataset & DataLoader | Full-bag WSI, batch loading                          | Cả hai    |

### **III. Model Architecture**

| STT | Section                   | Nội dung                                                                     |
| --- | ------------------------- | ---------------------------------------------------------------------------- |
| 12  | Hilbert Spatial Ordering  | Sắp xếp patch theo không gian, inverse permutation                           |
| 13  | Positional Encoding       | Fixed 2D Fourier positional encoding                                         |
| 14  | Mamba Selective Scan      | Reference scan và CUDA kernel                                                |
| 15  | Mamba Mixer               | Unidirectional, bidirectional, pre-norm, residual                            |
| 16  | MIL Classification Head   | Class-specific gated attention và classification                             |
| 17  | MambaMIL Model & Variants | M1, M1-uni, M1-pe                                                            |
| 18  | Model Verification        | Synthetic tests, parameter count, permutation equivariance, contribution sum |

### **IV. Training**

| STT | Section               | Nội dung                                                        |
| --- | --------------------- | --------------------------------------------------------------- |
| 19  | Training Utilities    | Loss, optimizer, scheduler, metrics, train/validation functions |
| 20  | Checkpoint Manager    | Save, load, resume, best checkpoint                             |
| 21  | Training & Validation | Training loop, validation loop, early stopping                  |

### **V. Inference & Evaluation**

| STT | Section                  | Nội dung                                                    |
| --- | ------------------------ | ----------------------------------------------------------- |
| 22  | Inference                | Load best checkpoint và chạy test set                       |
| 23  | Overall Evaluation       | Accuracy, AUC, F1, Precision, Sensitivity, Specificity, MCC |
| 24  | Per-class Evaluation     | Metrics theo từng lớp, support, TP, TN, FP, FN              |
| 25  | Patient-level Evaluation | Tổng hợp dự đoán theo bệnh nhân                             |
| 26  | Predictor                | Dự đoán một hoặc nhiều WSI, xuất attention và contributions |

### **VI. Visualization & Outputs**

| STT | Section                       | Nội dung                                                         |
| --- | ----------------------------- | ---------------------------------------------------------------- |
| 27  | Training Curves               | Loss, Accuracy, F1-score                                         |
| 28  | Confusion Matrix              | Confusion matrix dạng số lượng và chuẩn hóa                      |
| 29  | ROC & Precision-Recall Curves | ROC-AUC, PR curves theo từng lớp                                 |
| 30  | Attention Visualization       | Attention distribution, WSI heatmap, contribution map            |
| 31  | Experiment Summary            | Tổng quan kết quả, thời gian train, parameters, so sánh variants |
| 32  | Export Outputs                | Tổng hợp và lưu toàn bộ kết quả                                  |
