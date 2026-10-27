"""Vietnamese ``rules_v1`` pattern tables (D-34).

GENERATION §8.2 seeds, verbatim, applied to folded text — plus, for each
pattern, a ``stripped_ok`` flag: only flagged patterns are also matched
mark-tolerantly, so unaccented input (``lieu``, ``ngung thuoc``) is still
caught.  Unflagged matching avoids collisions such as ``mổ``/``mô`` →
``mo`` (Pitfall P-5).

``TX_VI`` is therefore split: the seed alternative ``mổ`` lives in its
own pattern with ``stripped_ok=False`` (``mổ`` → ``mo`` would otherwise
fire on ``mô`` "tissue", which is ubiquitous in legitimate screening
text).  On folded text the union of the two patterns equals the seed.

Mark-tolerant twin (``rules_v1`` r2).  The first design matched the
diacritic-stripped pattern against the diacritic-stripped text.  That
folds *every* Vietnamese word onto its unmarked spelling, so common
words collided with rule literals: ``liệu`` ("dữ liệu", "tài liệu",
"liệu pháp") with ``liều``, ``thời``/``dụng`` with ``thôi``/``dừng``,
``căn tiềm`` with ``cần tiêm``.  The twin now runs on the *folded* text
and accepts, for each marked pattern letter, the same base letter
carrying any SUBSET of that letter's marks: ``liều`` matches ``liều``,
``liêu`` (tone dropped) and ``lieu`` (all marks dropped), but not
``liệu`` (the dot below is not one of ``ề``'s marks).  Unaccented and
partially accented input is still detected; a marked word whose marks
differ from the literal's is a different word and no longer matches.
Letters without marks in the pattern match only themselves.

stdlib only (``re``, ``unicodedata`` plus ``dataclasses``); importing
this module must not import torch.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from itertools import combinations

__all__ = ["VI_PATTERNS", "VIPattern", "mark_tolerant"]


def _letter_variants(char: str) -> str:
    """Characters accepted for pattern letter *char*: its marks' subsets, ``đ`` → ``d``/``đ``."""
    if char == "đ":
        return "dđ"
    decomposed = unicodedata.normalize("NFD", char)
    base, marks = decomposed[0], decomposed[1:]
    variants = {char}
    for size in range(len(marks) + 1):
        for subset in combinations(marks, size):
            composed = unicodedata.normalize("NFC", base + "".join(subset))
            if len(composed) == 1:
                variants.add(composed)
    return "".join(sorted(variants))


def mark_tolerant(source: str) -> str:
    """Rewrite regex *source* so each marked Vietnamese letter also accepts fewer marks.

    Only non-ASCII letters are rewritten (the source's regex syntax is
    ASCII), each into a character class of the letter plus every
    same-base letter whose marks are a subset of its own.
    """
    out: list[str] = []
    for char in source:
        if ord(char) > 127 and char.isalpha():
            out.append("[" + _letter_variants(char) + "]")
        else:
            out.append(char)
    return "".join(out)


@dataclass(frozen=True)
class VIPattern:
    """One Vietnamese rule pattern plus its mark-tolerant twin."""

    pattern: re.Pattern[str]
    stripped_ok: bool
    #: Mark-tolerant twin, compiled at construction when flagged and run
    #: over the FOLDED view (see the module docstring).  None when
    #: ``stripped_ok`` is False.
    stripped: re.Pattern[str] | None = None

    def __post_init__(self) -> None:
        if self.stripped_ok and self.stripped is None:
            object.__setattr__(
                self,
                "stripped",
                re.compile(mark_tolerant(self.pattern.pattern), re.IGNORECASE),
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
