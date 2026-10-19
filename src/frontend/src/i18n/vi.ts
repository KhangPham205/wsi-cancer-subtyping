import type { MessageKey } from "./en";

/** VI drafts written by the executor. UNVERIFIED: not reviewed by a medical translator (D-44, Q-F open). */
export const vi = {
  "tabs.processing": "Xử lý",
  "tabs.analysis": "Phân tích AI",
  "tabs.screening": "Sàng lọc",
  "lang.label": "Ngôn ngữ",
  "lang.review_notice":
    "Văn bản tiếng Việt là bản nháp và chưa được dịch giả y khoa rà soát (UNVERIFIED).",
  "i18n.unverified": "UNVERIFIED",
  "i18n.unverified_title": "Văn bản tiếng Việt chưa được dịch giả y khoa rà soát.",
  "heatmap.stats":
    "Số mảnh hiệu dụng {n_eff} trên {n} · 10% mảnh hàng đầu chiếm {mass} lượng chú ý",
} satisfies Record<MessageKey, string>;
