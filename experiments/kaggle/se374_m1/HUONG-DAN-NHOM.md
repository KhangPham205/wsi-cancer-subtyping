# Notebook SE374: ý nghĩa cấu hình và cách chạy

## Ý nghĩa từng cấu hình (ô đầu tiên, mục 1)

| Cấu hình | Ý nghĩa | Giá trị |
|---|---|---|
| `PILOT` | Chạy thử hay chạy thật | `True`: chỉ 4 slide, để kiểm tra notebook chạy được. `False`: toàn bộ slide. **Mặc định: `False`** |
| `RUN_TEST` | Chấm điểm trên tập test | `False`: trích feature, train và validation. `True`: chỉ chấm test bằng model đã train, không train lại. **Mặc định: `False`** |
| `MAX_PATCHES_PER_SLIDE` | Dùng toàn bộ mô hay chỉ một phần | `None`: dùng tất cả patch của mỗi slide. Một số, ví dụ `3000`: chỉ lấy ngẫu nhiên tối đa 3000 patch, nhanh hơn. Đổi giá trị này thì phải trích feature lại. **Mặc định: `None`** |
| `NUM_PARTS` | Chia các slide thành mấy phần | `1`: không chia, một người chạy hết. `3`: chia cho 3 người. **Mặc định: `1`** |
| `PART` | Bạn chạy phần nào | Từ `0` đến `NUM_PARTS - 1`. Không chia thì để `0`. **Mặc định: `0`** |
| `STOP_AFTER_HOURS` | Sau bao nhiêu giờ thì ngừng trích thêm slide để kịp lưu kết quả | `10.0`: hợp với giới hạn khoảng 12 giờ của Kaggle. **Mặc định: `10.0`** |

## Cách tự chạy

Notebook đã đặt sẵn để chạy đầy đủ, **không cần sửa cấu hình**.

1. Mở notebook được chia sẻ → **Copy & Edit**.
2. Kiểm tra bảng bên phải:
   - Input: `dinhtri950/dataset-se374` và `honolulu0630/wsi-wheels-t4`
   - Accelerator: **GPU T4 x2**
   - Internet: **On**
   - Environment: **Pin to original environment**
3. **Save Version** → **Save & Run All**. Có thể đóng trình duyệt; ước tính 8–10 giờ.

Notebook tự trích feature, train và báo kết quả validation. Kết quả nằm trong tab **Output**.

Nếu log ghi `CHƯA XONG`: attach output của lần chạy đó (Add Input → Your Work) rồi chạy lại, giữ nguyên cấu hình.

**Chấm test:** không tự bật `RUN_TEST`. Cả nhóm chọn một model, rồi một người chấm đúng một lần: attach output đã train và đặt `RUN_TEST = True`.
