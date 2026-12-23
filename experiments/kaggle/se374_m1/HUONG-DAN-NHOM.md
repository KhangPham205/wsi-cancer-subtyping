# Notebook SE374: ý nghĩa cấu hình và cách chạy

## Ý nghĩa từng cấu hình (ô đầu tiên, mục 1)

| Cấu hình | Ý nghĩa | Giá trị |
|---|---|---|
| `PILOT` | Chạy thử hay chạy thật | `True`: chỉ 4 slide, để kiểm tra notebook chạy được. `False`: toàn bộ slide |
| `RUN_TEST` | Chấm điểm trên tập test | `False`: trích feature, train và validation. `True`: chỉ chấm test bằng model đã train, không train lại |
| `MAX_PATCHES_PER_SLIDE` | Số patch tối đa lấy ngẫu nhiên từ mỗi slide | `3000`: nhanh. Số lớn hơn: dùng nhiều mô hơn nhưng lâu hơn. `None`: dùng tất cả. Đổi số này thì phải trích feature lại |
| `NUM_PARTS` | Chia các slide thành mấy phần | `1`: không chia, một người chạy hết. `3`: chia cho 3 người |
| `PART` | Bạn chạy phần nào | Từ `0` đến `NUM_PARTS - 1`. Không chia thì để `0` |
| `STOP_AFTER_HOURS` | Sau bao nhiêu giờ thì ngừng trích thêm slide để kịp lưu kết quả | `9.5`: hợp với giới hạn khoảng 12 giờ của Kaggle |

## Cách tự chạy

**Chuẩn bị:** mở notebook → **Copy & Edit**, rồi kiểm tra:
- Input: `dinhtri950/dataset-se374` và `honolulu0630/wsi-wheels-t4`
- Accelerator: **GPU T4 x2**
- Internet: **On**
- Environment: **Pin to original environment**

Mỗi bước dưới đây: sửa cấu hình → **Save Version** → **Save & Run All**.

**Bước 1. Chạy thử**

```python
PILOT = True
RUN_TEST = False
MAX_PATCHES_PER_SLIDE = 3000
NUM_PARTS, PART = 1, 0
STOP_AFTER_HOURS = 9.5
```

**Bước 2. Chạy thật:** trích feature, train và xem kết quả validation. Chỉ đổi:

```python
PILOT = False
```

Nếu log ghi `CHƯA XONG`: attach output của lần chạy đó (Add Input → Your Work) rồi chạy lại, giữ nguyên cấu hình.

**Bước 3. Chấm test, chỉ một lần khi đã chốt model:** attach output của bước 2, rồi đổi:

```python
RUN_TEST = True
```
