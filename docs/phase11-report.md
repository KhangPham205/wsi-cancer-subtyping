# Báo cáo Phase 11 — Cơ sở tri thức, ngữ liệu & đồ thị tri thức (Knowledge base, corpus & KG)

> Ngày: 2026-10-20 · Ngôn ngữ báo cáo: Tiếng Việt · Code/API/tài liệu kỹ thuật: Tiếng Anh
> Mọi số liệu dưới đây đều đã thực sự chạy trên máy này. Không có số liệu ước lượng hay bịa đặt.
> Báo cáo này chỉ ghi số lượng và mã định danh — không trích nội dung ngữ liệu. Chi tiết số liệu từng nguồn:
> [`docs/corpus/corpus_report_2026.10.0.md`](corpus/corpus_report_2026.10.0.md) (REAL-VERIFIED, chỉ metadata và số lượng).

## Tóm tắt trạng thái

| Mức | Trạng thái |
|-----|-----------|
| IMPLEMENTED (I) | ✅ Registry `sources/1.0`, CLI `sources`/`normalize`/`kg`/`index`, bộ chuẩn hoá, chunker, KG schema/compile, embedder, index builder hai tầng định danh, audit, corpus report |
| TESTED WITH SYNTHETIC FIXTURES (S) | ✅ wsi_ai 4539 pass · backend 209 pass · experiments 562 pass · vitest 71 (xem §9) |
| VERIFIED ON REAL DATA (R) | ✅ Ngữ liệu thật 21 nguồn → 270 chunk → index thật `idx_8cf237528cb333ff` đã build, verify và activate; KG v1 81 cạnh resolve 1.0 |
| Từ vựng lâm sàng tiếng Việt | ⛔ **UNVERIFIED (Q-F)**: tên/bí danh VI do sinh viên review, chưa có bác sĩ nói tiếng Việt kiểm chứng |

Phase 11 **hoàn thành ở mức bằng chứng đã có, không làm tròn lên**: KB-01 I,S · KB-02/KB-03/KB-05 I,S,R ·
KB-04 và KG-01 I,S · KB-06 R · KG-02 R (81 cạnh, trong ngưỡng 80–140, không thiếu hụt).

---

## 1. Phạm vi

- **Registry và quản trị** (`knowledge/`): `sources.yaml`, `sources.lock.yaml` (pin do máy ghi), 22 bản ghi
  review + biên bản giám sát, glossary `gloss_v1`, 2 explainer nội bộ (MIT), KG YAML, `CHANGELOG.md`.
- **Thu thập**: fetch (http/efetch/API NCI) → staging → pin bất biến → `verify` đọc-salt offline → `check`/`diff`
  theo dõi thay đổi upstream. 5 nguồn tải bằng trình duyệt (CDC ×3, StatPearls ×2) + 2 pin repo nội bộ.
- **Chuẩn hoá** (`norm-1.1.0`): HTML/JATS/JSON-API/PDF/DOCX/Markdown, luật section fail-closed, loại liều 3 lớp,
  cách ly instruction-like, `exclusions.json` chỉ ghi số lượng.
- **Chunk** (chunker `sectioned/1.1.0` + luật an toàn rule-8) → **KG v1** (trích dẫn nguyên văn, resolve chính xác
  1 lần) → **index RAG bất biến** (định danh hai tầng `vec_`/`idx_`, embedder bge-m3 ghim digest).
- **Bản v1 chỉ tiếng Anh** (Q-D hoãn: BYT 4825/QĐ-BYT ở `pending_acquisition`, không thu thập). 5 chunk tiếng Việt
  duy nhất là explainer nội bộ, từ vựng UNVERIFIED.

## 2. Ngữ liệu (corpus 2026.10.0)

21 nguồn active · 270 chunk · xem file corpus report đã commit ở đầu báo cáo.

| Nhóm nguồn | Số lượng | Giấy phép |
|---|---|---|
| NCI (5 trang + 1 API từ điển, 31 thuật ngữ đã kiểm chứng qua API) | 6 | LicenseRef-NCI-free-of-copyright |
| CDC (basics, symptoms, treatment — tải thủ công) | 3 | LicenseRef-CDC-public-domain (`display_translation: false`, `no_endorsement`) |
| PMC (Inamura 2018/2017, KCPSG 2021, Hofman 2024, Guirado 2022, Lalic 2023) | 6 | CC-BY-4.0 ×5, CC-BY-NC-4.0 ×1 (KR) |
| StatPearls LUAD/LUSC (tải thủ công, đã thấy thông báo CC BY-NC-ND 4.0) | 2 | CC-BY-NC-ND-4.0 (chỉ lưu trữ/cục bộ) |
| NHS symptoms + tests/next steps | 2 | OGL-UK-3.0 (`display_allowed: false` cho symptoms) |
| Explainer nội bộ EN + VI | 2 | MIT (`project_statement`) |
| Loại trừ có bằng chứng | 14 | (NCCN, ESMO, WHO Blue Book, MedlinePlus, ACS, hub/link-only, Wikipedia, bài chỉ-trích-dẫn) |
| Chờ thu thập | 1 | BYT 4825/QĐ-BYT (VN-IPL-Art15 UNVERIFIED, Q-D hoãn) |

Tỉ lệ ngôn ngữ: EN 265 chunk (0.9815) / VI 5 chunk (0.0185). **Lưu ý**: tỉ lệ VI thấp vì bản v1 EN-only —
không phải vì thiếu sót chuẩn hoá; VI sẽ tăng khi BYT được chấp nhận (mục Mở §8).

## 3. Chuẩn hoá và loại liều

- Dry-run trên cả 21 nguồn đã pin: **0 heading lạ, 0 luật include không khớp**; `normalize --all-active` exit 0.
- Loại liều 3 lớp (số block đã loại, từ `exclusions.json`): section `dosage` 716 + `treatment_regimen` 383,
  pattern 123, drug-list 68; cách ly instruction-like 0. Các loại khác: boilerplate 293, off_topic 494,
  off_label 40, prognosis 81, third_party_copyright 58, jurisdiction 9, figure/image/caption/navigation còn lại.
- 7 nguồn upstream báo `changed` đã được `sources diff` kiểm chứng: tỉ lệ thay đổi section 0.0, không thêm/bớt
  heading, licence không đổi — chỉ là nhiễu template, **không re-pin, không review lại**.
- `NORMALIZER_VERSION` norm-1.0.0 → norm-1.1.0 (pin và golden cập nhật cùng commit, đúng luật D-43).

## 4. Chunk (270 chunk)

- Chunker `sectioned/1.1.0`: target 320 / max 420 / min 120 token ước lượng; không bao giờ vượt max, không cắt
  ngang section, id `chk_` ổn định, byte-deterministic giữa các tiến trình.
- Luật an toàn rule-8 (sửa trong 11-31): merge từng gộp các block sạch thành danh sách phác đồ (2 ca thật:
  larotrectinib/selpercatinib/ceritinib, osimertinib/sotorasib/adagrasib) — nay merge nào chạm `scan_dosage`
  sẽ tách ở biên block; span lẻ vi phạm giữ lại để lớp 3 từ chối fail-closed. Chunk tăng 267 → 270, KG không ảnh hưởng.
- 47 chunk `undersized` (chỉ ghi nhận, không lỗi). Payload `chunk-payload/1.0` validate toàn bộ.

## 5. Đồ thị tri thức KG v1

- **52 node** (Subtype 3, HistologicFeature 10, IHCMarker 5, MolecularTest 11, DiagnosticProcedure 11,
  SpecialistRole 7, CarePathwayStep 5) · **81 cạnh active + 1 retired** (is_a 2, has_feature 10,
  marker_positive 5, marker_negative 3, confirmed_by 22, typically_tested_for 13, referred_to 22, next_step 4).
- Mọi quote active resolve **đúng 1 lần** (tỉ lệ 1.0); 20 mã NCIt kiểm chứng qua EVS REST (phiên bản EVS trả về
  `26.09d`, code chỉ kiểm định dạng); không va chạm alias (không có ngoại lệ, R-48).
- Review: sinh viên duyệt toàn bộ 82 cạnh nháp (trả lời nguyên văn "Yes, all of it"), reviewer HungPham-VNU
  2026-10-20; executor retired 1 cạnh đã duyệt để giữ `next_step` DAG (ghi rõ lý do). Nhãn KG: "AI-drafted /
  student-reviewed; quotes verified by the compiler; not clinician-validated."
- **Không thiếu hụt** (luật KGS): 81 cạnh nằm trong ngưỡng v1 80–140; 11 ứng viên nháp bị loại có lý do, không độn số.
- Tên/bí danh tiếng Việt: sinh viên chấp nhận như đã soạn, **vẫn UNVERIFIED** cho đến khi bác sĩ nói tiếng Việt
  duyệt (Q-F); `display_allowed: true` trên đúng 18 nguồn trích được.

## 6. Index RAG thật

- `index_id: idx_8cf237528cb333ff` · `vectors_id: vec_0c15d8bf11244de6` · 270 chunk · 21 nguồn ·
  `kg_version: kg_8a3ad06db42a11b8` · chunker `sectioned/1.1.0`.
- Embedder `ollama:bge-m3:567m`, digest `790764642607…` khớp pin ADR-30 (Ollama 0.40.6 user-space, loopback, chỉ pull
  1 model; không cần reference host). Định danh hai tầng ghim cả `full_text_sha256` từng nguồn (Q1) — cùng `idx_`
  nghĩa là cùng bytes chunk.
- Verify đầy đủ (`--audits --reembed`, exit 0): dosage 0, instruction-like 0, registry 0, coverage 0,
  `kg_resolution.rate` 1.0 (81/81), re-embed min cosine 1.0 (n=20); 32 cảnh báo ngân sách NLI (chỉ cảnh báo).
- Activate bởi HungPham-VNU (`active.json` trỏ đúng `idx_…`); báo cáo corpus REAL-VERIFIED đã commit.
- SC-3 trên dữ liệu thật: rebuild → `already_built` cùng `idx_`; sửa 1 qualifier KG ở scratch ngoài repo →
  `idx_f06713d7b849ba08` mới với `vectors_reused_from` và 0 embed call; prune chỉ xoá scratch, giữ active.

## 7. Bằng chứng SC-1..SC-4

- **SC-1 (registry)**: 21 active + 14 excluded (có bằng chứng từng mục) + 1 pending (BYT); `sources validate`
  và `sources verify` (21/21) exit 0; mọi active có review record, pin, approval và second approval theo đúng diện.
- **SC-2 (index thật)**: manifest audits dosage 0 / registry 0 / KG 1.0 / re-embed ≥ 0.999 / instruction-like 0 /
  coverage 0; `index verify --audits --reembed` exit 0; `active.json` đúng index.
- **SC-3 (an toàn crash/rebuild)**: xem 3 JSON ở §6 (already_built, KG-only reuse, prune); SIGKILL ở mọi giai đoạn
  publish chỉ để lại `.tmp-*`/`.lock-*` (có test).
- **SC-4 (báo cáo ngữ liệu)**: `docs/corpus/corpus_report_2026.10.0.md` đã commit — nguồn, chunk, tỉ lệ EN/VI,
  block loại theo lý do; chỉ metadata và số lượng, không có text chunk.

## 8. Việc còn mở

- [ ] **BYT (Q-D)**: chờ giám sát chấp nhận cơ sở Điều 15(2) — sau đó pin, bật `active`, rebuild index (không đổi code).
- [ ] **Tiếng Việt lâm sàng (Q-F)**: cần bác sĩ nói tiếng Việt duyệt glossary + alias KG; hiện UNVERIFIED.
- [ ] Phase 12 hydrate Qdrant từ index này qua `open_verified_index` (cần Ollama sống khi chạy); ADR Qdrant của
      Phase 12 sẽ bổ sung ADR-53. Phase 13 grounding trên ngữ liệu này.
- [ ] Nguồn v1.1 (MedlinePlus Genetics, PMC4417108, PMC11899415, PMC13171280, WHO 2021) và ý tưởng v2 ở 11-CONTEXT.md.

## 9. Suite kiểm thử (đo tại 11-32)

- wsi_ai: **4539 pass**, 29 skip, 1 lỗi có sẵn (`test_timm_encoders` — timm/safetensors chưa cài; cấm cài thêm).
- backend: **209 pass**, 20 skip (thiếu model/SVS thật trên máy này).
- experiments: **562 pass**, 39 skip, 3 lỗi có sẵn (độ lệch dist-metadata của `test_spike_constraints`:
  torch/torchvision/pydantic).
- vitest: **71 pass**. Lỗi intermittent `test_gdc_test_doubles` và test wall-clock `dual_path` lần này không fail.

## 10. Quản trị con người (trung thực)

- Thu thập thủ công do HungPham-VNU thực hiện ngày 2026-10-19 (CDC ×3, StatPearls ×2, thấy thông báo CC BY-NC-ND 4.0).
- Biên bản `knowledge/reviews/approvals/supervisor_2026-10-20.md`: Q-C **approve** (dùng phi thương mại, giữ
  StatPearls, phái sinh ND chỉ lưu cục bộ), Q-D **defer**, SA-1..SA-7 approve — do sinh viên quyết định theo ủy quyền
  email ngày 2026-10-19 của TS. Bùi Cao Doanh. **Vì ủy quyền này, lượt approve thứ hai không độc lập** với review của
  chính sinh viên ở 11-29 (đã ghi trong biên bản).
- Sinh viên duyệt 21 nguồn (nguyên văn "aprrove all as HungPham-VNU", giữ nguyên lỗi gõ) và 82 cạnh KG
  (nguyên văn "Yes, all of it"). Không có lượt approve nào của AI (denylist V11 pass).

---

*Phase: 11-knowledge-base-corpus-kg · Hoàn thành: 2026-10-20 · Honesty: KB-01 I,S · KB-02/KB-03/KB-05 I,S,R ·
KB-04 I,S · KB-06 R · KG-01 I,S · KG-02 R · VI lâm sàng UNVERIFIED*
