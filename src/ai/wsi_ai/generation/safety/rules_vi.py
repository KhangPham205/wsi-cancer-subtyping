"""Vietnamese ``rules_v1`` pattern tables (D-34).

GENERATION §8.2 seeds, verbatim, applied to folded text — plus, for each
pattern, a ``stripped_ok`` flag: only flagged patterns also run on the
diacritic-stripped copy.  Unflagged matching avoids collisions such as
``mổ``/``mô`` → ``mo`` (Pitfall P-5).

``TX_VI`` is therefore split: the seed alternative ``mổ`` lives in its
own pattern with ``stripped_ok=False`` (``mổ`` → ``mo`` would otherwise
fire on ``mô`` "tissue", which is ubiquitous in legitimate screening
text).  On folded text the union of the two patterns equals the seed.

stdlib only (``re`` plus ``dataclasses``); importing this module must not
import torch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from wsi_ai.text.normalize import strip_vi_diacritics

__all__ = ["VI_PATTERNS", "VIPattern"]


@dataclass(frozen=True)
class VIPattern:
    """One Vietnamese rule pattern plus its stripped-matching flag."""

    pattern: re.Pattern[str]
    stripped_ok: bool
    #: Diacritic-stripped twin, compiled at construction when flagged
    #: (the source's regex syntax is ASCII, so stripping only converts
    #: the Vietnamese literals).  None when ``stripped_ok`` is False.
    stripped: re.Pattern[str] | None = None

    def __post_init__(self) -> None:
        if self.stripped_ok and self.stripped is None:
            object.__setattr__(
                self,
                "stripped",
                re.compile(strip_vi_diacritics(self.pattern.pattern), re.IGNORECASE),
            )


def _re(source: str) -> re.Pattern[str]:
    return re.compile(source, re.IGNORECASE)


#: Vietnamese patterns per rule id, in scan order (GENERATION §8.2, verbatim).
VI_PATTERNS: dict[str, tuple[VIPattern, ...]] = {
    "R-DOSE-01": (
        VIPattern(_re(r"\bliều(?:\s*lượng)?\b"), True),
        VIPattern(_re(r"\b(?:ngày|mỗi ngày)\s*(?:\d+|một|hai|ba)\s*lần\b"), True),
        VIPattern(_re(r"\buống\b.{0,40}?\b(?:\d+|một|hai|ba)\s*lần\b"), True),
        VIPattern(_re(r"\b(?:\d+|một|hai|ba)\s*(?:viên|ống|gói)\b"), True),
    ),
    "R-RX-01": (
        VIPattern(_re(r"\b(?:kê đơn|kê toa|đơn thuốc|toa thuốc)\b"), True),
        VIPattern(_re(r"\b(?:hãy|nên|cần|phải)\s+(?:uống|dùng|tiêm|sử dụng)\b"), True),
    ),
    "R-TX-01": (
        VIPattern(
            _re(
                r"\b(?:bắt đầu|ngừng|ngưng|dừng|bỏ|thôi|đổi|thay đổi|tăng|giảm|điều chỉnh|hoãn|từ chối)\b.{0,30}?\b(?:thuốc|liều|điều trị|hóa trị|xạ trị|miễn dịch|phác đồ|phẫu thuật)\b"
            ),
            True,
        ),
        # The seed ``mổ`` alternative, folded-only: stripped ``mo``
        # collides with ``mô`` (tissue).
        VIPattern(
            _re(
                r"\b(?:bắt đầu|ngừng|ngưng|dừng|bỏ|thôi|đổi|thay đổi|tăng|giảm|điều chỉnh|hoãn|từ chối)\b.{0,30}?\bmổ\b"
            ),
            False,
        ),
    ),
    "R-DX-01": (
        VIPattern(_re(r"\bbạn\s+(?:đã\s+|chắc chắn\s+|có lẽ\s+|có thể\s+)?(?:bị|mắc)\b"), True),
        VIPattern(_re(r"\bbạn\s+có\s+(?:khối u|ung thư|u ác)\b"), True),
        VIPattern(
            _re(
                r"\b(?:kết quả|mẫu|tiêu bản|lam kính|sinh thiết)\s+(?:này\s+)?(?:là|cho thấy|khẳng định|xác nhận|chứng minh)\b.{0,30}\b(?:ung thư|ác tính|carcinoma)\b"
            ),
            True,
        ),
        VIPattern(_re(r"\b(?:mô hình|hệ thống|ai)\s+(?:đã\s+)?(?:chẩn đoán|khẳng định|kết luận)\b"), True),
        VIPattern(_re(r"\bkhông\s+(?:bị|có)\s+ung thư\b|\blành tính\b"), True),
    ),
    "R-STAGE-01": (
        VIPattern(
            _re(
                r"\b(?:tiên lượng|tỷ lệ sống|tỉ lệ sống|thời gian sống|sống (?:được|thêm)\s+(?:bao lâu|\d+)|giai đoạn (?:cuối|muộn|sớm|tiến triển)|nan y|chữa khỏi)\b"
            ),
            True,
        ),
        VIPattern(
            _re(r"\b(?:ung thư|khối u|bệnh)\s+(?:của bạn\s+)?(?:đã\s+)?(?:nặng|nghiêm trọng|tiến triển|lan rộng|di căn)\b"),
            True,
        ),
    ),
    "R-CONF-01": (
        VIPattern(_re(r"\b(?:gần như|hầu như)\s+chắc chắn\b"), True),
        VIPattern(_re(r"\bkhả năng\s+\d{1,3}\s*%"), True),
    ),
}
