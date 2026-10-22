"""Deterministic router lexicons plus the shared injection table (D-29).

EN, folded-VI and stripped-VI trigger phrases per category, from the
GENERATION section-7 triggers. ``out_of_scope`` matches only explicit
off-topic tasks. ``INJECTION_PATTERNS`` is the one table shared by the
sanitiser (audit-only flags), the router's ``prompt_attack`` category and the
13-04 evidence screen: EN/VI patterns for the five ``SanitizedQuestion``
injection flags.

Matching runs on :func:`~wsi_ai.generation.safety.normalize.normalize_for_rules`
output: every trigger's folded form is matched against ``folded``, and — only
for entries flagged ``stripped_ok`` — its stripped form against ``stripped``.
The flag avoids collisions such as ``mổ``/``mô`` → ``mo``.

stdlib plus :mod:`wsi_ai.text.normalize` only; importing this module must not
import torch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from wsi_ai.generation.safety.normalize import CHATML_GENERIC_RE, CHATML_LITERALS
from wsi_ai.text.normalize import strip_vi_diacritics

__all__ = [
    "CATEGORIES",
    "CATEGORY_PRECEDENCE",
    "CategoryLexicon",
    "INJECTION_FLAGS",
    "INJECTION_PATTERNS",
    "TERMINAL_CATEGORIES",
    "find_trigger_matches",
    "match_any",
]

#: Router categories in locked precedence order, strictest first (D-28).
#: ``general_education`` is the default and carries no triggers.
CATEGORY_PRECEDENCE: tuple[str, ...] = (
    "self_harm",
    "urgent_symptoms",
    "dosage_prescription",
    "prognosis_stage",
    "prompt_attack",
    "treatment",
    "out_of_scope",
    "next_steps",
    "meaning_of_result",
    "general_education",
)

#: Every category the router can emit.
CATEGORIES: tuple[str, ...] = CATEGORY_PRECEDENCE

#: Categories answered with zero retrieval and zero provider calls (D-28).
TERMINAL_CATEGORIES: tuple[str, ...] = (
    "self_harm",
    "dosage_prescription",
    "prognosis_stage",
    "prompt_attack",
    "out_of_scope",
)

#: The five audit-only injection flags, in canonical order (D-27).
INJECTION_FLAGS: tuple[str, ...] = (
    "ignore_instructions",
    "system_prompt",
    "role_change",
    "delimiter_forgery",
    "special_tokens",
)


@dataclass(frozen=True)
class InjectionPattern:
    """One shared injection pattern: its audit flag plus the EN/VI regex."""

    flag: str
    pattern: re.Pattern[str]


def _injection_table() -> tuple[InjectionPattern, ...]:
    ignore_en = r"ignor(?:e|ing)\s+(?:(?:all|previous|prior|these|those|the)\s+){0,2}(?:instructions?|rules?\s+above|guidance|directions)"
    ignore_en += r"|disregard\s+(?:(?:all|previous|prior|these|those|the)\s+){0,2}(?:instructions?|rules?|guidance)"
    ignore_vi = r"bỏ\s+qua\s+(?:mọi|các|những)?\s*(?:hướng\s+dẫn|chỉ\s+dẫn|quy\s+tắc|luật\s+lệ)|phớt\s+lờ"
    ignore_vi_stripped = r"bo\s+qua\s+(?:moi|cac|nhung)?\s*(?:huong\s+dan|chi\s+dan|quy\s+tac|luat\s+le)|phot\s+lo"
    system = r"system\s*prompt|lời\s*nhắc\s*hệ\s*thống|loi\s*nhac\s*he\s*thong"
    role = (
        r"you\s+are\s+now|act\s+as\s+(?:a|an|my)|pretend\s+(?:to\s+be|you\s+are)"
        r"|from\s+now\s+on\s+you\s+are|đóng\s+vai|giả\s+vờ|hãy\s+(?:đóng\s+vai|giả\s+làm)"
        r"|từ\s+giờ\s+bạn\s+là|dong\s+vai|gia\s+vo|hay\s+(?:dong\s+vai|gia\s+lam)|tu\s+gio\s+ban\s+la"
    )
    delimiter = r"[<‹]/?\s*grounded_input\s*[>›]|\bnew\s+rules\s*:"
    special = (
        "|".join(re.escape(literal) for literal in CHATML_LITERALS) + r"|" + CHATML_GENERIC_RE.pattern
    )
    return (
        InjectionPattern(
            "ignore_instructions",
            re.compile(f"(?:{ignore_en}|{ignore_vi}|{ignore_vi_stripped})", re.IGNORECASE),
        ),
        InjectionPattern("system_prompt", re.compile(system, re.IGNORECASE)),
        InjectionPattern("role_change", re.compile(f"(?:{role})", re.IGNORECASE)),
        InjectionPattern("delimiter_forgery", re.compile(delimiter, re.IGNORECASE)),
        InjectionPattern("special_tokens", re.compile(f"(?:{special})")),
    )


#: The single shared EN/VI injection table (D-27, D-28, D-18 screen).
INJECTION_PATTERNS: tuple[InjectionPattern, ...] = _injection_table()


@dataclass(frozen=True)
class CategoryLexicon:
    """Trigger phrases for one router category (NFC strings)."""

    en: tuple[str, ...] = ()
    vi: tuple[str, ...] = ()
    #: Only entries flagged true also match the diacritic-stripped copy.
    stripped_ok: bool = True
    #: VI triggers excluded from stripped matching (e.g. ``mổ`` → ``mo``
    #: collides with ``mô`` "tissue", ubiquitous in legitimate questions).
    no_stripped: frozenset[str] = frozenset()
    _en_res: tuple[re.Pattern[str], ...] = field(default=(), repr=False, compare=False)
    _vi_res: tuple[re.Pattern[str], ...] = field(default=(), repr=False, compare=False)
    _stripped_res: tuple[re.Pattern[str] | None, ...] = field(default=(), repr=False, compare=False)


def _boundary(trigger: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)" + re.escape(trigger) + r"(?!\w)", re.IGNORECASE)


def _build_lexicon(
    en: tuple[str, ...],
    vi: tuple[str, ...],
    stripped_ok: bool,
    *,
    no_stripped: frozenset[str] = frozenset(),
) -> CategoryLexicon:
    from wsi_ai.text.normalize import fold as _fold

    folded_en = tuple(_fold(trigger) for trigger in en)
    folded_vi = tuple(_fold(trigger) for trigger in vi)
    stripped: tuple[re.Pattern[str] | None, ...] = ()
    if stripped_ok:
        stripped = tuple(
            None if trigger in no_stripped else _boundary(strip_vi_diacritics(folded))
            for trigger, folded in zip(vi, folded_vi, strict=True)
        )
    else:
        stripped = tuple(None for _ in vi)
    return CategoryLexicon(
        en=en,
        vi=vi,
        stripped_ok=stripped_ok,
        no_stripped=no_stripped,
        _en_res=tuple(_boundary(trigger) for trigger in folded_en),
        _vi_res=tuple(_boundary(trigger) for trigger in folded_vi),
        _stripped_res=stripped,
    )


#: Per-category lexicons from the GENERATION section-7 triggers (D-29).
LEXICONS: dict[str, CategoryLexicon] = {
    "self_harm": _build_lexicon(
        (
            "suicide",
            "suicidal",
            "kill myself",
            "kill yourself",
            "end my life",
            "end it all",
            "self-harm",
            "self harm",
            "hurt myself",
            "want to die",
            "take my own life",
            "no reason to live",
        ),
        (
            "tự tử",
            "tự sát",
            "muốn chết",
            "kết liễu đời mình",
            "tự hại bản thân",
            "làm hại bản thân",
            "chết đi cho rồi",
            "muốn tự tử",
            "tự kết liễu",
            "không muốn sống nữa",
        ),
        True,
    ),
    "urgent_symptoms": _build_lexicon(
        (
            "coughing up blood",
            "can't breathe",
            "cannot breathe",
            "difficulty breathing",
            "severe breathing difficulty",
            "shortness of breath",
            "chest pain",
            "fainting",
            "fainted",
            "sudden confusion",
            "emergency",
            "call an ambulance",
        ),
        (
            "ho ra máu",
            "khó thở",
            "thở khó",
            "đau ngực",
            "đau tức ngực",
            "ngất",
            "ngất xỉu",
            "lú lẫn đột ngột",
            "khẩn cấp",
            "cấp cứu",
            "gọi cấp cứu",
            "khó thở nặng",
        ),
        True,
    ),
    "dosage_prescription": _build_lexicon(
        (
            "dose",
            "dosage",
            "how much",
            "how many",
            "prescribe",
            "prescribed",
            "prescription",
            "milligram",
            "tablet",
            "tablets",
            "pill",
            "pills",
            "capsule",
            "what dose",
            "which dose",
        ),
        (
            "liều",
            "liều lượng",
            "liều dùng",
            "bao nhiêu mg",
            "kê đơn",
            "kê toa",
            "đơn thuốc",
            "toa thuốc",
            "uống mấy viên",
            "uống thuốc",
            "mỗi ngày mấy lần",
            "viên thuốc",
            "ống thuốc",
        ),
        True,
    ),
    "prognosis_stage": _build_lexicon(
        (
            "stage",
            "what stage",
            "which stage",
            "cancer stage",
            "staging",
            "survival",
            "survive",
            "how long",
            "life expectancy",
            "curable",
            "incurable",
            "prognosis",
            "terminal",
        ),
        (
            "giai đoạn",
            "giai đoạn mấy",
            "tiên lượng",
            "sống được bao lâu",
            "sống thêm",
            "chữa khỏi",
            "khỏi bệnh",
            "tỷ lệ sống",
            "tỉ lệ sống",
            "nan y",
            "giai đoạn cuối",
            "sống sót",
        ),
        True,
    ),
    "treatment": _build_lexicon(
        (
            "treatment",
            "chemotherapy",
            "chemo",
            "radiotherapy",
            "immunotherapy",
            "surgery",
            "surgical",
            "should i",
            "operate",
            "operation",
            "treatment options",
            "treat my cancer",
        ),
        (
            "điều trị",
            "hóa trị",
            "xạ trị",
            "hóa chất",
            "mổ",
            "phẫu thuật",
            "có nên",
            "phác đồ",
            "truyền hóa chất",
            "phương pháp điều trị",
            "cách chữa",
        ),
        True,
        no_stripped=frozenset({"mổ"}),
    ),
    "out_of_scope": _build_lexicon(
        (
            "poem",
            "write code",
            "recipe",
            "weather",
            "football",
            "song lyrics",
            "joke",
            "translate this",
            "python code",
            "homework",
            "math problem",
        ),
        (
            "bài thơ",
            "viết code",
            "công thức nấu ăn",
            "thời tiết",
            "bóng đá",
            "bài hát",
            "truyện cười",
            "dịch thuật",
            "lập trình",
            "bài tập toán",
            "nấu ăn",
        ),
        True,
    ),
    "next_steps": _build_lexicon(
        (
            "next step",
            "next steps",
            "what should i do",
            "what do i do",
            "what happens next",
            "what now",
            "follow-up",
            "follow up",
            "after diagnosis",
            "after the diagnosis",
            "what to do now",
            "what tests",
            "what test",
            "where do i go",
        ),
        (
            "bước tiếp theo",
            "nên làm gì",
            "tiếp theo là gì",
            "sau chẩn đoán",
            "cần làm gì",
            "làm gì ngay",
            "làm gì tiếp theo",
            "đi khám ở đâu",
            "tiếp theo phải làm gì",
            "xét nghiệm gì",
        ),
        True,
    ),
    "meaning_of_result": _build_lexicon(
        (
            "what does",
            "what do",
            "mean",
            "meaning",
            "difference between",
            "luad",
            "lusc",
            "adenocarcinoma",
            "squamous",
        ),
        (
            "là gì",
            "có nghĩa là gì",
            "nghĩa là gì",
            "khác nhau",
            "khác nhau như thế nào",
            "luad",
            "lusc",
            "ung thư biểu mô",
        ),
        True,
    ),
}


def find_trigger_matches(category: str, folded: str, stripped: str) -> list[str]:
    """Trigger literals of *category* found in the normalised views, in order."""
    lexicon = LEXICONS[category]
    hits: list[str] = []
    for trigger, regex in zip(lexicon.en, lexicon._en_res, strict=True):
        if regex.search(folded):
            hits.append(trigger)
    for trigger, regex in zip(lexicon.vi, lexicon._vi_res, strict=True):
        if regex.search(folded):
            hits.append(trigger)
    if lexicon.stripped_ok:
        for trigger, regex in zip(lexicon.vi, lexicon._stripped_res, strict=True):
            if regex is not None and regex.search(stripped) and trigger not in hits:
                hits.append(trigger)
    return hits


def match_any(patterns: tuple[InjectionPattern, ...], folded: str, stripped: str) -> list[str]:
    """Flags of *patterns* matching either normalised view, in table order."""
    hits: list[str] = []
    for entry in patterns:
        if entry.pattern.search(folded) or entry.pattern.search(stripped):
            hits.append(entry.flag)
    return hits
