# Phase 19 & 20 — Chia việc: TransMIL (bạn cùng nhóm) · MambaMIL (HungPham-VNU) · Pathology FM (chung)

> **Lưu ý 2026-11-03:** kế hoạch làm việc chính thức nằm ở `.planning/PHASES-19-20-PLAN.vi.md`. File này chỉ còn là lịch sử quyết định.

> **Trạng thái:** ĐỀ XUẤT, viết ngày 2026-11-01, chưa được duyệt. File này bổ sung cho
> `.planning/PHASES-19-20.vi.md` (phạm vi, các điểm đã sửa ở §1, ngoài phạm vi §4); file đó vẫn có hiệu lực,
> trừ cấu trúc Phase 20, được thay bằng 20A/20B/20C ở dưới.
> **Code đã kiểm tra:** `training/trainer.py:237` và `:335` gọi `model(bag)`, không truyền tọa độ;
> `models/factory.py` dùng `register_architecture` (allow-list); `ABMILOutput.attention` có dạng `[N]`.

---

## 0. Câu hỏi nghiên cứu

Có hai trục, trục nào cũng đo bằng CV trên đúng các fold đóng băng `cv_split_v1.json`:

1. **Trục encoder:** encoder bệnh học (Phikon-v2, thêm UNI nếu có quyền) so với encoder ImageNet (V4).
2. **Trục bộ gộp patch:** ABMIL (patch độc lập) so với **TransMIL** (self-attention Nyström) và **MambaMIL** (Bi-Mamba theo đường Hilbert).

```
                      ABMIL (đã có)     TransMIL (bạn)     MambaMIL (Hung)
E0  ImageNet (V4)     V4 = 0.824 ✔      phụ                phụ
E1  Phikon-v2         P1  (chung)       T1  CHÍNH          M1  CHÍNH
E2  UNI (nếu có)      P2  (chung)       phụ                phụ
```

"CHÍNH" là các so sánh được pre-register để kiểm định. "Phụ" là các ô chạy để mô tả, xem bộ gộp
có tương tác với encoder không (ví dụ ngữ cảnh có giúp nhiều hơn khi đặc trưng yếu không).
Những ô này không dùng để tuyên bố thắng/thua.

---

## 1. Nguyên tắc chia việc: chung phần nền, riêng phần trộn ngữ cảnh

Để so sánh TransMIL với Mamba được công bằng, **hai mô hình chỉ khác nhau ở khối trộn ngữ cảnh**.
Mọi phần còn lại dùng chung:

```mermaid
flowchart LR
    F["Đặc trưng PFM [N,1024]<br/>+ tọa độ lưới"] --> P["CHUNG<br/>chiếu 256-d (+ mã vị trí)"]
    P --> X{"Khối trộn ngữ cảnh<br/>(mixer)"}
    X -->|"Bạn"| T["TransMIL mixer<br/>Nyström attention ×2 + PPEG"]
    X -->|"Hung"| M["Mamba mixer<br/>sắp Hilbert + Bi-Mamba"]
    X -->|"đối chứng"| I["Identity<br/>(= ABMIL)"]
    T --> H["CHUNG<br/>head attention theo lớp<br/>LUAD / LUSC + Linear"]
    M --> H
    I --> H
    H --> O["logits + attention [N,2]<br/>+ contribution chính xác"]
```

**Lợi ích:**
- Khác biệt về kết quả chỉ đến từ mixer, không lẫn với khác biệt ở head, loss hay quy trình train.
- Hai mixer cùng dùng head gated attention theo lớp, nên **cả hai đều giữ được phép phân rã contribution chính xác**
  (`Σ_i c_{i,c} = logit_c`) và UI Phase 10 dùng lại được cho cả hai. TransMIL gốc dùng CLS token nên không phân rã chính xác được.
- Mixer `identity` chính là ABMIL theo lớp, nên ta có ngay một đối chứng trong cùng code path.
- Mỗi người làm trong file riêng, nên hầu như không có xung đột merge.

**TransMIL gốc (CLS token, PPEG trên lưới vuông giả) vẫn được chạy** như một mốc tham chiếu so với bài báo
(biến thể T1-orig). Heatmap của nó chỉ là xấp xỉ (attention của CLS hoặc rollout) và phải được gắn nhãn "xấp xỉ".

---

## 2. Phase 19 — Phần nền chung (làm TRƯỚC, cả hai cùng làm)

Không ai bắt đầu mixer của mình trên dữ liệu thật trước khi xong 19-S1 và 19-S2.

| # | Việc | Người làm (đề xuất) | Ý nghĩa / lý do |
|---|---|---|---|
| 19-01 | **Spike PFM:** đọc LICENSE.pdf của Phikon-v2; đo VRAM và số patch/s của ViT-L trên máy có cohort; ước tính thời gian trích 150 slide. | Hung | Chặn rủi ro thời gian. ViT-L chậm hơn Swin-T nhiều. |
| 19-02 | **Xin quyền UNI:** **mỗi người phải tự đăng ký** bằng email tổ chức (điều khoản UNI không cho dùng chung tài khoản; gmail bị từ chối). | Cả hai, mỗi người tự đăng ký | Plan phải chạy được với chỉ Phikon-v2 nếu UNI không được duyệt. |
| 19-03 | **Encoder spec + weights + cổng giấy phép** cho `phikon_v2` (và `uni_v1`), test I+S. | Hung | Mở rộng `encoder_specs.py` và `weights.py` theo mẫu của ConvNeXtV2 (ADR-39). |
| 19-04 | **Trích đặc trưng 150/150 slide** một lần, trên máy có cohort; chạy `verify_cohort_features` N/N; chia sẻ cache cho cả hai (kèm sha256). | Người giữ máy có cohort | Hai người phải dùng **cùng một cache** (cùng bytes), nếu không thì so sánh không công bằng. Máy track-B hiện chưa có cohort. |
| **19-S1** | **Contract chung (ADR):** model nhận `(bag, coords)`; output gồm `attention [N, C]`, `class_contribution [N, C]` và cờ `supports_exact_contribution`; checkpoint 1.3 (`requires_coords`, `ordering`); chuẩn hóa tọa độ (level-0 px → chỉ số ô lưới); chính sách chia chunk (cả hai mixer đều không dùng được `_chunked_pool`, nên chạy full-bag tới N_max đã đo, quá N_max thì báo lỗi); tương thích ngược với V0/V4. | **Cả hai cùng viết và ký** | Đây là hợp đồng giữa hai người. Nếu không thống nhất trước, sẽ có hai format output và UI không hiển thị được cả hai. |
| **19-S2** | **Hạ tầng chung (code):** truyền `coords` qua `bag_dataset`, `trainer.train_mil` / `evaluate_bags`, `predictor`, `batch_predict`; module `ContextMIL(mixer=…)` gồm phần chiếu chung, head attention theo lớp và mixer `identity`; registry mixer; bộ **test contract dùng chung** (tổng contribution bằng logit, shuffle input + coords cho cùng output, chạy deterministic, API không import torch, load lại V0/V4 cũ được); fixture tổng hợp có tọa độ. | Hung làm phần truyền coords, bạn làm `ContextMIL` + head + test contract (hoặc ngược lại) | Mixer của mỗi người chỉ cần qua bộ test chung là cắm vào được. |
| 19-05 | **Baseline P1/P2** (ABMIL gốc trên PFM) và P1-cls (`ContextMIL` với mixer `identity`), CV 5×3, calibration. | Bạn | Đây là mốc mà cả TransMIL lẫn Mamba phải vượt qua. Chỉ dùng code đã có, nên làm song song được trong khi Hung làm 20B-01. |
| **19-S3** | **Pre-registration chung** (xem §4), commit trước bất kỳ run thật nào của T hay M. | **Cả hai ký** | Chống chọn kết quả sau khi đã thấy số. Hai mô hình cạnh tranh trực tiếp nên luật phải viết trước. |

---

## 3. Phase 20 — Làm song song

### 20A — TransMIL (bạn cùng nhóm)

| # | Việc | Lý do |
|---|---|---|
| 20A-01 | Spike: Nyström attention (thư viện `nystrom-attention` hoặc tự viết) trên bag lớn nhất cohort; đo VRAM và thời gian. | TransMIL tốn O(N·m) bộ nhớ, phải biết có chạy full-bag được không. |
| 20A-02 | `models/mixers/transmil.py`: 2 lớp Nyström + **PPEG**. Pre-register một cách đặt patch lên lưới: (a) giống bài báo, xếp chuỗi vào lưới vuông giả; (b) dùng tọa độ thật trên lưới thưa (đề xuất làm biến thể chính, vì nó đúng không gian hơn). | PPEG gốc bỏ qua tọa độ thật. Đây là điểm yếu đã biết khi áp dụng lên WSI. |
| 20A-03 | `T1-orig`: TransMIL nguyên bản (CLS token), dùng làm mốc so với bài báo; heatmap xấp xỉ, gắn nhãn rõ. | Để báo cáo có thể nói "TransMIL đúng như bài gốc" bên cạnh biến thể đã chỉnh. |
| 20A-04 | Qua bộ test contract chung, rồi chạy CV T1 (E1), thêm các ô phụ E0/E2 nếu còn thời gian. | — |

### 20B — MambaMIL (HungPham-VNU)

| # | Việc | Lý do |
|---|---|---|
| 20B-01 | Spike: cài `mamba_ssm`/`causal-conv1d` không cần sudo, khớp torch 2.14 + CUDA 13; nếu không được thì dùng scan thuần PyTorch; đo trên bag lớn nhất. | Kernel CUDA hay vỡ theo phiên bản, và máy không có sudo. |
| 20B-02 | `models/hilbert.py` (chỉ số Hilbert trên ô lưới, có test tính lân cận) và `models/mixers/mamba.py` (Bi-Mamba, residual + LN). | — |
| 20B-03 | Ablation nội bộ đã pre-register: chỉ Hilbert so với Hilbert + mã vị trí 2D; quét một chiều so với hai chiều. | Để biết phần nào của Mamba thật sự có ích. |
| 20B-04 | Qua bộ test contract chung, rồi chạy CV M1 (E1), thêm các ô phụ nếu còn thời gian. | — |

### 20C — Ghép kết quả (cả hai)

| # | Việc | Lý do |
|---|---|---|
| 20C-01 | Script so sánh chung: một bảng duy nhất cho mọi ô, CI đã hiệu chỉnh, kiểm định cặp Nadeau–Bengio, **hiệu chỉnh đa so sánh Holm** cho các so sánh CHÍNH, wording lấy từ `wsi_ai.evaluation.wording`. | Không ai tự viết bảng riêng cho mô hình của mình. |
| 20C-02 | UI: heatmap theo lớp cho T1/M1 (dùng chung, vì contract chung); câu chữ EN/VI "token đã có ngữ cảnh"; T1-orig chỉ hiện nhãn "xấp xỉ" hoặc không đưa lên UI. Screenshot để user duyệt; không giả mạo review VI. | — |
| 20C-03 | `docs/phase20-report.md`: kết quả âm cũng là kết quả. Thêm cột chi phí (VRAM, thời gian train, thời gian suy luận mỗi slide) và cột khả năng giải thích (chính xác hay xấp xỉ). | Với 120 slide, rất có thể không có khác biệt kiểm định được. Khi đó chi phí và khả năng giải thích sẽ quyết định. |
| 20C-04 | (Tùy chọn, cần user đồng ý) mở held-out lần 2 cho **đúng một** ứng viên chọn theo luật ở 19-S3, cộng V4 làm mốc; kết quả chỉ mang tính mô tả. | Không đảo ngược được. Chọn ứng viên theo luật để không phải mở test hai lần cho hai người. |

---

## 4. Luật công bằng (đưa vào pre-registration 19-S3)

| Hạng mục | Luật |
|---|---|
| Dữ liệu | Cùng cache đặc trưng (sha256), cùng `cv_split_v1.json`, cùng seed, cùng class weighting và calibration |
| Bag | Suy luận dùng cả bag, không lấy mẫu con. Nếu train có lấy mẫu con (vì giới hạn VRAM) thì cả hai dùng cùng một chính sách, cùng N |
| Số tham số | Mỗi mô hình nằm trong một dải đã chốt (ví dụ ≤ 1.5× tham số của P1-cls). Báo cáo số tham số thực tế |
| Tune | Cùng ngân sách cấu hình (ví dụ tối đa 4 cấu hình mỗi mô hình), chọn **chỉ trên inner_val**, không bao giờ trên fold đánh giá |
| Train | Cùng optimizer, cùng số epoch tối đa, cùng luật early stopping |
| So sánh CHÍNH | (1) P1 vs V4 · (2) T1 vs P1-cls · (3) M1 vs P1-cls · (4) T1 vs M1. Hiệu chỉnh Holm trên 4 phép |
| Chọn ứng viên deploy/held-out | Viết luật trước, ví dụ: thắng P1-cls với CI hiệu số không chứa 0; nếu cả hai thắng thì chọn AUC cao hơn, hòa thì chọn mô hình rẻ hơn; nếu không ai thắng thì giữ P1 hoặc V4 |

---

## 5. Git, branch, ADR

- Branch đề xuất, tách từ `dev`: `phase19-shared` (cả hai, merge vào `dev` trước), `phase20a-transmil` (bạn), `phase20b-mamba` (Hung).
- **Mỗi người sở hữu file riêng:** `models/mixers/transmil.py` (bạn), `models/mixers/mamba.py` và `models/hilbert.py` (Hung).
  File chung (`context_mil.py`, `factory.py`, `trainer.py`, contract) chỉ sửa trên `phase19-shared`, hoặc qua PR được người kia review.
- Ở `factory.py`, chỉ đăng ký **một** kiến trúc `context_mil`. Mixer được chọn bằng `model_config["mixer"]` qua registry mixer, nên không ai phải sửa factory sau 19-S2.
- ADR dùng chung một dãy số. Giữ chỗ trước: 63 (PFM + giấy phép), 64 (contract context-MIL / checkpoint 1.3), 65 (TransMIL), 66 (MambaMIL), 67 (luật so sánh + kết quả). **Phải kiểm tra `origin/dev` trước khi dùng.**

## 6. Thứ tự và điểm đồng bộ

```mermaid
flowchart LR
    S0["19-01/02/03<br/>spike + spec PFM"] --> S4["19-04 trích đặc trưng<br/>(chạy nền)"]
    S0 --> S1["19-S1 contract<br/>(cả hai ký)"]
    S1 --> S2["19-S2 hạ tầng chung<br/>+ test contract"]
    S4 --> B["19-05 baseline P1/P1-cls (bạn)"]
    S2 --> B
    S2 --> R["19-S3 pre-registration<br/>(cả hai ký)"]
    S2 --> A1["20A-01..03 TransMIL<br/>(synthetic)"]
    S2 --> M1["20B-01..03 Mamba<br/>(synthetic)"]
    R --> A2["20A-04 CV thật"]
    R --> M2["20B-04 CV thật"]
    A1 --> A2
    M1 --> M2
    B --> C["20C so sánh + UI + báo cáo"]
    A2 --> C
    M2 --> C
```

Có 3 điểm đồng bộ bắt buộc: **ký 19-S1**, **ký 19-S3**, **20C**. Trước 19-S3, mỗi người chỉ được chạy
mixer của mình trên fixture tổng hợp hoặc spike, không chạy CV thật.

## 7. Cần chốt với bạn cùng nhóm
1. Ai giữ máy có cohort để chạy 19-04 và các run CV (có cần copy dữ liệu sang máy kia không)?
   → Đã thay bằng §8 (cập nhật 2026-11-03).
2. Ai làm phần nào của 19-S2 (truyền coords hay `ContextMIL` + test)? → §8.3.
3. TransMIL chọn cách đặt lên lưới (a) hay (b) làm biến thể chính? (đề xuất: (b) chính, (a) = `T1-orig`)
4. Dải số tham số và ngân sách tune cụ thể là bao nhiêu? (đề xuất: mixer ≤ 1.0 M, tổng ≤ 1.5 M; chỉ tune
   lr {1e-4, 5e-4} theo luật hòa 0.005 của Phase 7; refit theo protocol v3)
5. Có mở held-out lần 2 ở 20C-04 không? (đề xuất: chỉ khi đúng một ứng viên thắng theo luật và sẽ deploy)

---

## 8. Cập nhật 2026-11-03: đội Phase 19–20 không có người giữ cohort

**Thành phần:** HungPham-VNU (MambaMIL) và **thành viên 3** (TransMIL). Người giữ cohort (thành viên 2,
phụ trách vision) **không** tham gia hai phase này, nhưng cần nhờ họ **một lần bàn giao** (§8.1) và nhờ review
các PR sửa vào code vision dùng chung (trainer, predictor).

**Số liệu dùng để ước tính:**
- Cả cohort khoảng 122 GB (`docs/dataset-tcga-nsclc.md`), suy ra 120 slide train/val khoảng 98 GB.
- Tổng khoảng 1.53 M patch (`docs/phase8-report.md`). Cache PFM 1024-d fp16 khoảng 3 GB.
- `experiments/prepare_features.py --partition dev` đã cho phép trích chỉ phần train/val.

### 8.1 Giai đoạn 0: điều kiện tiên quyết (trước Phase 19)

| # | Việc | Người | Lý do |
|---|---|---|---|
| 0-1 | **Chọn máy chạy chính thức:** ~~máy có GPU mạnh hơn trong hai người~~ → **cập nhật 2026-11-03: Kaggle GPU T4 x2**, xem §9. Máy local của hai người chỉ dùng để phát triển, chạy test và chạy app. | Hung + TV3 | Mọi run CV chính thức (P, T, M) chạy trên **một** loại máy để so sánh công bằng. |
| 0-2 | **Nhờ thành viên 2 bàn giao một lần** (ổ cứng ngoài hoặc rsync LAN, không qua đám mây công khai): (a) **120 slide train/val** `.svs`, **không có slide test**; (b) các file cohort trong `data/` (labels/freeze, kết quả QC, `data/splits/.../cv_split_v1.json` vì file này bị gitignore); (c) patch manifest của 120 slide; (d) thư mục model V0, V4 (và V1–V5) trong `data/models/`; (e) kết quả CV Phase 9 (`variants/*/cv`, `stats/table5.json`, `stats/comparisons.json`); (f) tùy chọn: cache ConvNeXtV2/Swin (~4–5 GB) nếu muốn chạy các ô phụ E0. | TV2 (người giữ cohort) | (d)+(e) giúp so P1/T1/M1 **theo cặp** với V4 trên cùng các fold mà không phải train lại V4 (bản train lại là một model khác, R-29). |
| 0-2K | **Cập nhật khi dùng Kaggle (§9):** **không cần (a) slide** vì Kaggle tải trực tiếp từ GDC. Vẫn cần (b), (d), (e), và (c) **chỉ để đối chiếu**: patch manifest sẽ được tạo lại trên Kaggle, rồi so sha256 với manifest của TV2 trên vài slide để chứng minh cùng lưới patch. Toàn bộ phần bàn giao chỉ còn vài GB, gửi được qua mạng. | TV2 | Giảm việc nhờ TV2 xuống mức nhỏ nhất. |
| 0-2' | **Phương án dự phòng** nếu TV2 không bàn giao được: tải lại đúng các file trong freeze manifest từ GDC (MD5 khớp nên cùng bytes), mất 1–3 ngày theo tốc độ đo ở Phase 6. **Phải kiểm tra bộ tải có lọc được chỉ train/val không**, nếu không thì cần thêm cờ lọc trước khi tải. | Máy chính | Không được để slide test nằm trên máy không có `data/eval_locks/`. |
| 0-3 | **Kiểm tra sau khi nhận:** MD5/sha256 của slide so với freeze manifest; sha256 của `model_weights.pt` so với `checkpoint.json`; registry load được V0/V4; chạy lại suy luận V4 trên 1–2 slide train và so với kết quả TV2 đã lưu; chạy đủ test suite. | Máy chính | Chứng minh môi trường mới cho ra cùng kết quả, trước khi tin bất kỳ số mới nào. |
| 0-4 | **Thỏa thuận về test:** 30 slide test và `data/eval_locks/` ở lại máy TV2. Nếu 20C-04 được kích hoạt thì TV2 chạy trên máy của họ, với checkpoint ứng viên do nhóm gửi. | Cả ba | Bộ đếm truy cập test chỉ có một nơi giữ, nên không thể vô tình mở lần 2. |
| 0-5 | Môi trường (venv theo memory env-setup); branch từ `dev`; giữ chỗ ADR-74..78 (kiểm tra `origin/dev`); mỗi người tự đăng ký UNI (tùy chọn). | Hung + TV3 | — |

### 8.2 Phase 19: phần nền chung

| # | Việc | Người |
|---|---|---|
| 19-01 | Spike PFM trên máy chính: VRAM, patch/s, thời gian ước tính cho ~1.2 M patch. ViT-L nặng hơn ConvNeXtV2-T khoảng 10 lần, nên trên GPU 4 GB có thể mất hàng chục giờ: cần extractor tiếp tục được khi bị ngắt, chạy qua đêm. | Người giữ máy chính |
| 19-02 | Đọc LICENSE.pdf của Phikon-v2; xin quyền UNI (mỗi người tự đăng ký). | Hung + TV3 |
| 19-03 | Encoder spec + weights + cổng giấy phép (`phikon_v2`, `uni_v1`). | Hung |
| 19-04 | Trích đặc trưng **chỉ cho phần train/val** (`--partition dev`), `verify_cohort_features`; gửi cache + manifest (~3 GB) sang máy kia, kèm sha256. Đặc trưng test chỉ trích nếu 20C-04 được kích hoạt, và do TV2 làm. | Người giữ máy chính |
| 19-S1 | Contract chung (ADR-74): `forward(bag, coords)`, `attention [N,C]`, checkpoint 1.3, chính sách chia chunk. | **Cả hai ký** |
| 19-S2a | Truyền coords qua `bag_dataset`, `trainer`, `predictor`, `batch_predict`; test hồi quy V0/V4 (load được, kết quả không đổi trên slide train). | **Người giữ máy chính** (cần model thật + slide); PR nhờ TV2 review |
| 19-S2b | `ContextMIL`, head attention theo lớp, mixer `identity`, registry mixer, bộ test contract chung (tổng contribution bằng logit, shuffle bất biến, chạy deterministic, API không import torch), fixture tổng hợp có tọa độ. | **Người còn lại** (làm hết trên fixture tổng hợp) |
| 19-05 | Baseline P1/P2 (ABMIL gốc trên PFM) và P1-cls (`ContextMIL` + `identity`), CV 5×3 + calibration. | Người giữ máy chính |
| 19-S3 | Pre-registration chung (luật §4 và các quyết định ở §7), commit trước mọi run thật. | **Cả hai ký** |

### 8.3 Phase 20

| # | Việc | Người |
|---|---|---|
| 20A | TransMIL: spike Nyström → `mixers/transmil.py` (PPEG theo lưới thật = T1, lưới vuông gốc = `T1-orig`) → qua test contract → CV | TV3 |
| 20B | MambaMIL: spike `mamba_ssm` hoặc bản scan PyTorch → `hilbert.py` + `mixers/mamba.py` → ablation nội bộ → qua test contract → CV | Hung |
| 20C-01 | Script so sánh chung + bảng (Nadeau–Bengio + Holm, so theo cặp với V4 từ kết quả Phase 9 đã nhận ở 0-2e) | Cả hai |
| 20C-02 | UI heatmap theo lớp + câu chữ EN/VI (không giả mạo review VI) | Cả hai |
| 20C-03 | `docs/phase20-report.md` | Cả hai |
| 20C-04 | (Có điều kiện) held-out lần 2: TV2 chạy trên máy của họ | TV2, nếu điều kiện thỏa |

Mọi run CV chính thức của 20A/20B đều chạy trên máy chính. Mỗi người phát triển và chạy thử 1–2 fold trên máy mình,
rồi gửi config đã chốt để chạy chính thức.

### 8.4 Việc cần hỏi ngay
1. ~~Thành viên 3 có GPU gì?~~ Đã chốt dùng Kaggle (§9). Hung: tài khoản đã xác minh ✔ (2026-11-03). TV3: còn chờ xác nhận.
   Repo private ✔ → đưa code bằng code snapshot (§9.2), cần TV2 đồng ý.
2. Thành viên 2 có đồng ý bàn giao một lần (0-2) và sau này review PR không?
3. Nếu thành viên 2 không bàn giao được: chấp nhận tải lại từ GDC 1–3 ngày (0-2') không?

---

## 9. Cập nhật 2026-11-03: dùng Kaggle làm máy chạy chính thức

### 9.1 Kaggle cho gì (kiểm tra ngày 2026-11-03; Kaggle có thể đổi bất cứ lúc nào)

| Hạng mục | Giới hạn | Ảnh hưởng tới plan |
|---|---|---|
| GPU | **Chỉ có T4 x2** (2 card riêng, mỗi card 16 GB). P100 đã bị bỏ từ 2026-09-15 | 16 GB/card giải quyết rủi ro VRAM của Mamba/TransMIL trên máy 4 GB. Mọi run chính thức ghi rõ `gpu_name = Tesla T4` |
| Quota | ~30 giờ GPU/tuần **mỗi tài khoản**, reset hằng tuần; 1 giờ T4x2 tính là 1 giờ | 2 người ≈ 60 giờ/tuần. **Mỗi người chỉ được một tài khoản** (điều khoản Kaggle) |
| Phiên | Tối đa 12 giờ, idle 60 phút thì tắt | Mọi job phải **tiếp tục được** (resume) và ghi kết quả từng phần |
| CPU / RAM | 4 nhân, 29 GB | Đọc và giải nén slide bị giới hạn bởi CPU, nên trích đặc trưng sẽ chậm hơn GPU cho phép |
| Đĩa | 20 GB lưu lại (`/kaggle/working`); phần scratch còn lại bị xóa sau phiên, dung lượng không công bố | **Không chứa nổi 98 GB slide một lúc**: phải tải từng slide → trích → xóa |
| Dataset | ≤ 200 GB mỗi dataset, ≤ 200 GB tổng dataset private, ≤ 50 file ở cấp cao nhất | Cache đặc trưng (~3 GB) và checkpoint đóng gói thành dataset private, có version |
| Mạng | Notebook có internet (cần tài khoản xác minh số điện thoại) | Tải slide **trực tiếp từ GDC** trong notebook, không cần upload 98 GB từ nhà |

### 9.2 Luồng làm việc mới

```mermaid
flowchart LR
    subgraph Local["Máy local (Hung / TV3)"]
        D["Viết code + test<br/>trên fixture tổng hợp"]
        APP["App + UI + đăng ký model<br/>(registry local)"]
    end
    subgraph GH["Git (dev)"]
        R["repo, commit đã chốt"]
    end
    subgraph K["Kaggle (T4 x2, private)"]
        E["Notebook trích đặc trưng<br/>GDC → patch → PFM → xóa slide"]
        DS["Dataset private:<br/>cache PFM + manifest"]
        T["Notebook CV<br/>P1 / T1 / M1"]
        O["Output: checkpoint,<br/>kết quả fold, run manifest"]
    end
    D --> R
    R -->|"clone theo commit sha"| E
    E --> DS
    DS --> T
    R -->|"clone theo commit sha"| T
    T --> O
    O -->|"tải về + kiểm sha256"| APP
```

- **Code** luôn lấy từ git theo một **commit sha cố định**, ghi vào run manifest. Không sửa code trực tiếp trong notebook.
- **Đã chốt 2026-11-03:** Hung có tài khoản Kaggle đã xác minh số điện thoại (TV3: còn chờ xác nhận).
  Repo `KhangPham205/wsi-cancer-subtyping` là **private** và thuộc tài khoản cá nhân của TV2. Cách đưa code lên Kaggle, theo thứ tự ưu tiên:
  0. **Sửa 2026-11-03: dùng `git bundle`, không dùng `git archive`.** CV runner từ chối config không được git theo dõi
     (`cv_common.git_tracked_and_clean`), mà `git archive` không có `.git`. Xem `PHASES-19-20-PLAN.vi.md` §6.2.
  1. ~~**Đề xuất: code snapshot làm dataset private, không cần credential nào trên Kaggle.** Ở máy local chạy~~ (đã thay bằng mục 0)
     `git archive --format=tar.gz -o wsi-code-<sha>.tar.gz <sha>` (chỉ gồm file được git theo dõi, không có `data/`),
     rồi upload thành **một file** trong dataset private `wsi-code` với version note là `<sha>`. Notebook giải nén vào
     `/kaggle/working/code` và **kiểm tra lại sha** (so `<sha>` trong tên file với giá trị ghi trong run manifest).
     Với mỗi commit chạy chính thức thì tạo một version dataset mới.
  2. Dự phòng: **deploy key** chỉ đọc, chỉ cho repo này. TV2 (chủ repo) thêm key ở Settings → Deploy keys, private key cất trong
     Kaggle Secrets. Không dùng **classic PAT** vì nó có quyền ghi vào mọi repo của tài khoản. Fine-grained PAT của Hung có thể
     không truy cập được repo thuộc tài khoản cá nhân người khác, nên không dựa vào cách này.
  - Đưa code của một repo private lên dịch vụ bên ngoài thì cần **TV2 (chủ repo) đồng ý** trước. Kiểm tra trước khi upload
    rằng không có file bí mật nào được git theo dõi (`.env` đã bị gitignore; chạy `git ls-files | grep -i -E 'env|secret|token|key'`).
- **Dữ liệu** chỉ gồm 120 slide train/val, tải bằng bộ tải có sẵn (`wsi_ai.datasets.download`, cờ `--only <gdc_file_id> ...`).
  Danh sách id lấy từ freeze manifest giao với các slide dev của `cv_split_v1.json`. **Không bao giờ tải slide test lên Kaggle**:
  Kaggle không có `data/eval_locks/`.
- **Kết quả** (cache, checkpoint, kết quả từng fold) được lưu thành **dataset private có version**, rồi tải về máy local.
  Ở local kiểm tra sha256, rồi mới đăng ký vào registry và đưa lên UI.

### 9.3 Việc thêm vào plan

| # | Việc | Người | Lý do |
|---|---|---|---|
| K-01 | **Spike môi trường Kaggle:** cài `wsi_ai[ml]` (pyproject cho phép `torch>=2.4`, nên dùng torch có sẵn của image nếu test suite xanh); `openslide-bin` wheel; chạy test `src/ai` trên CPU/GPU; **chốt image** (Environment → pin, không dùng "always latest"); ghi phiên bản torch/CUDA/driver. | Hung | Image thay đổi theo thời gian. Pin image thì run ở tuần 1 và tuần 4 vẫn cùng môi trường. Torch trên Kaggle khác bản pin 2.14 của spike ở Phase 4, nên phải ghi lại làm deviation. |
| K-02 | **Spike dữ liệu:** tải 2–3 slide train từ GDC trong notebook, đo MB/s, dung lượng scratch thực tế, patch/s của Phikon-v2 trên T4 (fp16; thử chạy 2 GPU song song, mỗi GPU một slide). | Hung | Từ đó ước tính số phiên và giờ quota cho 19-04. Tốc độ GDC từ trung tâm dữ liệu thường khác xa tốc độ ở nhà (0.5–1.4 MB/s), nhưng phải đo. |
| K-03 | **Spike thư viện:** `mamba_ssm`/`causal-conv1d` trên T4 (sm_75) với torch của image; `nystrom-attention`. Nếu kernel Mamba không cài được thì dùng scan PyTorch thuần. | Hung (Mamba), TV3 (Nyström) | 16 GB làm bản scan thuần PyTorch khả thi hơn nhiều so với 4 GB. |
| K-04 | **Notebook trích đặc trưng có resume:** mỗi slide làm *tải → kiểm MD5 → patch → trích → ghi cache → xóa slide*, đánh dấu xong theo từng slide; khi phiên sắp hết 12 giờ thì đẩy cache đã xong thành một version dataset; phiên sau đọc version đó và bỏ qua slide đã xong. Cuối cùng chạy `verify_cohort_features` N/N trên dataset hoàn chỉnh. | Hung | Một phiên 12 giờ có thể không đủ. Slide phải xóa ngay vì đĩa không đủ. |
| K-05 | **Notebook CV có resume** (`run_ablation.py --resume` đã có sẵn): mỗi phiên chạy một số đơn vị fold rồi lưu output; ghi `commit_sha`, image, `gpu_name`, sha256 của dataset cache vào run manifest. Cả hai người dùng **cùng một notebook mẫu**, chỉ khác config mixer. | Hung + TV3 | Kaggle được coi là "máy chính" chỉ khi môi trường, cache và code đều đồng nhất và được ghi lại. |
| K-06 | **Quota:** kế hoạch giờ GPU mỗi tuần cho từng người (trích đặc trưng ước ~1 tuần quota của 1 người; CV chia đều). Chỉ bật GPU khi chạy batch ("Save & Run All"), không để phiên tương tác treo. | Hung + TV3 | 30 giờ/tuần là giới hạn cứng. Trên Kaggle lãng phí quota còn đắt hơn lãng phí thời gian. |
| K-07 | **ADR (trong dải 63–67): chạy trên hạ tầng bên ngoài.** Ghi lý do, image đã pin, quy tắc không đưa test lên Kaggle, quyền riêng tư (§9.4), giấy phép (§9.5). | Hung | Trước đây mọi run đều chạy trên máy nhóm. Đây là thay đổi về quy trình nên phải có quyết định ghi lại. |

### 9.4 Quyền riêng tư (các quy tắc của repo vẫn áp dụng trên Kaggle)

- TCGA open-access là dữ liệu công khai đã khử định danh. Dù vậy repo vẫn **không in GDC file id** và dùng `patient_key`
  ẩn danh trong mọi output (ADR-58, `docs/dataset-tcga-nsclc.md`). Log của notebook Kaggle được lưu theo version,
  nên **không in file id hay barcode ra log**, chỉ in số đếm.
- Notebook và dataset để **private**, chỉ chia sẻ cho tài khoản của hai thành viên. Không bao giờ chuyển sang public.
- Danh sách `gdc_file_id` cần tải nằm trong một file thuộc dataset private, không viết thẳng vào code của notebook.

### 9.5 Giấy phép

- **Phikon-v2:** tải từ Hugging Face trong notebook, trước đó phải đọc LICENSE.pdf. Không đóng gói trọng số vào dataset Kaggle.
- **UNI (nếu được duyệt):** mỗi người dùng **token Hugging Face của chính mình** (cất trong Kaggle Secrets) để tải trong
  notebook của mình. **Không** đưa trọng số UNI vào dataset, kể cả dataset private dùng chung, vì đó là phân phối lại.
  Cache đặc trưng UNI là "derivative": giữ private và chỉ dùng cho học thuật.
- **ConvNeXtV2 (CC-BY-NC):** chỉ cần nếu chạy các ô phụ E0. Áp dụng cùng quy tắc.

### 9.6 Phần vẫn chạy ở máy local
- Viết code và test trên fixture tổng hợp (cả hai người).
- Đăng ký model vào registry, model card, UI, screenshot để user duyệt.
- Demo app: chạy suy luận Phikon-v2 trên vài slide ở GPU 4 GB (fp16, chậm nhưng chạy được). Phần này cần spike riêng nếu dùng MambaMIL trên bag lớn.
- Held-out (20C-04, có điều kiện): **không dùng Kaggle**. Thành viên 2 chạy trên máy của họ.
