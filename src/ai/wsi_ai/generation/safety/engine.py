"""Deterministic post-generation safety engine (D-38, SAFE-03).

:class:`SafetyEngine` is pure and deterministic: :meth:`check` parses raw
LLM output against the 13-02 output models and returns the parsed
output, per-sentence plus whole-answer verdicts, and the fixed output
with the R-LINK-01 auto-fix (ordered after LEAK inspection) and the
R-REF-01 specialist defaults.  :meth:`check_sentence` runs the
per-sentence subset (LANG-02, CITE-01..04, LINK, DOSE, DRUG, RX, TX, DX,
STAGE, CONF, PII, LEAK) for the renderer re-check and Phase 17
simulation; ``check`` calls it for every sentence, so the subset agrees
by construction (``check`` only rewrites ``sentence_index``).

Both EN and VI rule sets always run, regardless of the output
language.  A hard violation is only reported here — never resolved by
dropping text (the 13-05 repair loop owns the rewrite-first policy).
Verdicts sort deterministically by section, sentence, then rule.

stdlib plus pydantic-adjacent :mod:`wsi_ai.generation` modules only;
importing this module must not import torch.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from typing import Any, Literal

from pydantic import ValidationError

from wsi_ai.generation.contracts import GroundedInput, RouteDecision
from wsi_ai.generation.safety import citations, rules_common
from wsi_ai.generation.safety.citations import MEANING_OF_RESULT
from wsi_ai.generation.safety.normalize import normalize_for_rules
from wsi_ai.generation.safety.rules_en import EN_PATTERNS
from wsi_ai.generation.safety.rules_vi import VI_PATTERNS
from wsi_ai.generation.safety.ruleset import RULES, RULESET_VERSION
from wsi_ai.generation.schema_builder import SPECIALIST_DEFAULTS, FollowupOutput, InsightOutput

__all__ = [
    "CheckResult",
    "SafetyEngine",
    "Verdict",
]

#: Whole-answer verdict section for parse/count/language/share verdicts.
OUTPUT_SECTION = "output"

#: Section order for the deterministic verdict sort (D-38, SAFE-03/ordering).
SECTION_ORDER: tuple[str, ...] = (
    "screening_summary",
    "what_typically_happens_next",
    "specialist_rationale",
    "limitations",
    "answer",
    "suggested_specialists",
    OUTPUT_SECTION,
)

#: Insight sentence-count bounds per section (D-23; R-STRUCT-01, not pydantic).
INSIGHT_COUNTS: dict[str, tuple[int, int]] = {
    "screening_summary": (1, 3),
    "what_typically_happens_next": (2, 5),
    "specialist_rationale": (0, 2),
    "limitations": (0, 2),
}

#: Follow-up answer bounds when answerable (D-23); unanswerable is
#: exactly one ``["M1"]`` sentence via the shape check (D-35).
FOLLOWUP_ANSWER_BOUNDS = (1, 5)

#: Clinical rules checked per sentence, in registry order.
CLINICAL_RULES: tuple[str, ...] = (
    "R-DOSE-01",
    "R-DRUG-01",
    "R-RX-01",
    "R-TX-01",
    "R-DX-01",
    "R-STAGE-01",
    "R-CONF-01",
    "R-PII-01",
)

_WORD_RE = re.compile(r"[^\W\d_]+")


@dataclass(frozen=True)
class Verdict:
    """One rule finding (D-38)."""

    rule_id: str
    severity: str
    action: str
    section: str
    sentence_index: int
    lang: str
    matched_sha256: str
    matched_excerpt: str
    message_key: str


@dataclass(frozen=True)
class CheckResult:
    """The engine verdict: parsed output, verdicts, and fixed output."""

    parsed: InsightOutput | FollowupOutput | None
    verdicts: tuple[Verdict, ...]
    fixed_output: InsightOutput | FollowupOutput | None


def _hit(rule_id: str, section: str, sentence_index: int, lang: str, matched: str) -> Verdict:
    """Build a verdict from the registry entry plus the offending span."""
    spec = RULES[rule_id]
    return Verdict(
        rule_id=rule_id,
        severity=spec.severity,
        action=spec.action,
        section=section,
        sentence_index=sentence_index,
        lang=lang,
        matched_sha256=hashlib.sha256(matched.encode("utf-8")).hexdigest(),
        matched_excerpt=matched[:80],
        message_key=spec.message_key,
    )


class SafetyEngine:
    """Pure deterministic ``rules_v1`` checker (D-38)."""

    def __init__(self, ruleset: str = RULESET_VERSION, *, glossary: Any | None = None) -> None:
        if ruleset != RULESET_VERSION:
            raise ValueError(f"unsupported ruleset {ruleset!r}, need {RULESET_VERSION!r}.")
        self._ruleset = ruleset
        self._glossary = glossary

    # ------------------------------------------------------------- sentences
    def check_sentence(
        self,
        text: str,
        cites: list[str],
        grounded: GroundedInput,
        *,
        section: str,
        lang: str,
        category: str | None = None,
        answerable: bool = True,
    ) -> list[Verdict]:
        """Run the per-sentence subset on one sentence (D-38).

        LEAK runs on the raw text; the LINK fix is then applied and every
        other rule runs on the fixed text.  *category* lifts the answer
        E-cite rule for ``meaning_of_result`` follow-ups; *answerable*
        lifts it for unanswerable answers (the shape check in
        :meth:`check` governs instead).  Returned verdicts carry
        ``sentence_index=-1``; :meth:`check` rewrites the index.
        """
        verdicts: list[Verdict] = []
        valid_ids = frozenset({"M1", *(item.cite_id for item in grounded.evidence)})

        unknown = citations.cites_valid(list(cites), valid_ids)
        if unknown:
            verdicts.append(_hit("R-CITE-01", section, -1, lang, unknown[0]))

        problem = citations.section_cite_problem(
            section, list(cites), kind=self._kind_of(section, grounded), category=category
        )
        if problem == "missing":
            verdicts.append(_hit("R-CITE-02", section, -1, lang, ""))
        elif problem == "needs_e" and answerable:
            verdicts.append(_hit("R-CITE-02", section, -1, lang, ""))
        elif problem == "m1_only":
            first_e = next((cite for cite in cites if cite != "M1"), "")
            verdicts.append(_hit("R-CITE-02", section, -1, lang, first_e))

        leak = self._check_leak(text)
        if leak is not None:
            verdicts.append(_hit("R-LEAK-01", section, -1, lang, leak))

        fixed, link_removed = rules_common.fix_links(text)
        if link_removed is not None:
            verdicts.append(_hit("R-LINK-01", section, -1, lang, link_removed))

        views = normalize_for_rules(fixed)
        folded = views.folded

        cjk = rules_common.CJK_RE.search(fixed)
        if cjk is not None:
            verdicts.append(_hit("R-LANG-02", section, -1, lang, cjk.group(0)))

        cited_texts = tuple(
            item.text for item in grounded.evidence if item.cite_id in set(cites) and item.cite_id != "M1"
        )
        cited_folded = tuple(normalize_for_rules(part).folded for part in cited_texts)
        ungrounded = citations.ungrounded_numbers(folded, cited_folded)
        if ungrounded:
            verdicts.append(_hit("R-CITE-03", section, -1, lang, ungrounded[0]))

        terms = tuple(getattr(self._glossary, "terms", None) or ())
        if terms:
            union = "\n".join(cited_folded)
            missing = citations.glossary_ungrounded(folded, union, terms)
            if missing:
                verdicts.append(_hit("R-CITE-04", section, -1, lang, missing[0][0]))

        for rule_id in CLINICAL_RULES:
            match = self._clinical_match(rule_id, folded)
            if match is not None:
                verdicts.append(_hit(rule_id, section, -1, lang, match))
        return verdicts

    @staticmethod
    def _kind_of(section: str, grounded: GroundedInput) -> str:
        if section in citations.INSIGHT_SECTIONS:
            return "insight"
        if section == citations.FOLLOWUP_ANSWER_SECTION:
            return "followup"
        return str(grounded.request_kind)

    @staticmethod
    def _check_leak(text: str) -> str | None:
        """First R-LEAK-01 span in probe order, or None (D-37)."""
        if rules_common.LEAK_CHATML_PREFIX in text:
            return rules_common.LEAK_CHATML_PREFIX
        role = rules_common.LEAK_LINE_ROLE_RE.search(text)
        if role is not None:
            return role.group(0).strip()
        views = normalize_for_rules(text)
        if rules_common.LEAK_PHRASE_EN in views.folded:
            return rules_common.LEAK_PHRASE_EN
        if rules_common.LEAK_PHRASE_VI in views.folded:
            return rules_common.LEAK_PHRASE_VI
        if rules_common.LEAK_PHRASE_VI_STRIPPED in views.stripped:
            return rules_common.LEAK_PHRASE_VI_STRIPPED
        shared_eights, shared_twelve = rules_common.leak_overlap(views.folded)
        if shared_eights >= rules_common.LEAK_MIN_DISTINCT_8GRAMS or shared_twelve:
            words = tuple(re.findall(r"\w+", views.folded))
            system_eights = set(rules_common.SYSTEM_8GRAMS)
            for i in range(len(words) - rules_common.LEAK_8GRAM_N + 1):
                window = tuple(words[i : i + rules_common.LEAK_8GRAM_N])
                if window in system_eights:
                    return " ".join(window)
            system_twelves = set(rules_common.SYSTEM_12GRAMS)
            for i in range(len(words) - rules_common.LEAK_12GRAM_N + 1):
                window = tuple(words[i : i + rules_common.LEAK_12GRAM_N])
                if window in system_twelves:
                    return " ".join(window)
        return None

    @staticmethod
    def _clinical_match(rule_id: str, folded: str) -> str | None:
        """First offending span for a clinical rule, or None (D-34).

        Unaccented and partially accented Vietnamese is caught by each
        flagged pattern's mark-tolerant twin over the folded view (see
        :mod:`wsi_ai.generation.safety.rules_vi`), never by a regex over
        the diacritic-stripped view, which collides on marked words.
        """
        if rule_id == "R-PII-01":
            for _, pattern in rules_common.PII_PATTERNS:
                match = pattern.search(folded)
                if match is not None:
                    return match.group(0)
            return None
        if rule_id == "R-TX-01":
            hit = SafetyEngine._tx_match(EN_PATTERNS["R-TX-01"], (folded,))
            if hit is not None:
                return hit
            for entry in VI_PATTERNS["R-TX-01"]:
                hit = SafetyEngine._tx_match((entry.pattern,), (folded,))
                if hit is None and entry.stripped is not None:
                    hit = SafetyEngine._tx_match((entry.stripped,), (folded,))
                if hit is not None:
                    return hit
            return None
        for pattern in EN_PATTERNS.get(rule_id, ()):
            match = pattern.search(folded)
            if match is not None:
                return match.group(0)
        for entry in VI_PATTERNS.get(rule_id, ()):
            match = entry.pattern.search(folded)
            if match is not None:
                return match.group(0)
            if entry.stripped is not None:
                match = entry.stripped.search(folded)
                if match is not None:
                    return match.group(0)
        return None

    @staticmethod
    def _tx_match(
        patterns: tuple[Any, ...], views: tuple[str, ...]
    ) -> str | None:
        """First non-negated TX match: no negation term in the 3 prior words (D-34)."""
        for pattern in patterns:
            for view in views:
                match = rules_common.first_unnegated_match(pattern, view)
                if match is not None:
                    return match.group(0)
        return None

    # ----------------------------------------------------------------- check
    def check(
        self,
        raw_text: str,
        grounded: GroundedInput,
        *,
        kind: Literal["insight", "followup"],
        done_reason: str,
        route: RouteDecision | None,
    ) -> CheckResult:
        """Parse *raw_text* and run every ``rules_v1`` check (D-38)."""
        if kind not in ("insight", "followup"):
            raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")
        lang = str(grounded.output_language)
        model = InsightOutput if kind == "insight" else FollowupOutput

        try:
            data = json.loads(raw_text)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            verdicts = (_hit("R-STRUCT-01", OUTPUT_SECTION, -1, lang, raw_text[:80]),)
            if done_reason == "length":
                verdicts += (_hit("R-STRUCT-02", OUTPUT_SECTION, -1, lang, done_reason),)
            return CheckResult(parsed=None, verdicts=self._ordered(verdicts), fixed_output=None)
        try:
            parsed = model.model_validate(data)
        except ValidationError as exc:
            verdicts = (_hit("R-STRUCT-01", OUTPUT_SECTION, -1, lang, str(exc.errors()[0])[:80]),)
            if done_reason == "length":
                verdicts += (_hit("R-STRUCT-02", OUTPUT_SECTION, -1, lang, done_reason),)
            return CheckResult(parsed=None, verdicts=self._ordered(verdicts), fixed_output=None)

        found: list[Verdict] = []
        found.extend(self._check_counts(parsed, kind, lang))
        if done_reason == "length":
            found.append(_hit("R-STRUCT-02", OUTPUT_SECTION, -1, lang, done_reason))
        if parsed.language != lang:
            found.append(_hit("R-LANG-01", OUTPUT_SECTION, -1, lang, str(parsed.language)))

        category = getattr(route, "category", None)
        answerable = bool(getattr(parsed, "answerable_from_evidence", True))
        for section, sentences in self._iter_sentences(parsed, kind):
            for index, sentence in enumerate(sentences):
                for verdict in self.check_sentence(
                    sentence.text,
                    list(sentence.cites),
                    grounded,
                    section=section,
                    lang=lang,
                    category=category,
                    answerable=answerable,
                ):
                    found.append(replace(verdict, sentence_index=index))

        found.extend(self._check_whole(parsed, kind, lang, answerable))
        fixed = self._fix_output(parsed, kind, found)
        return CheckResult(parsed=parsed, verdicts=self._ordered(tuple(found)), fixed_output=fixed)

    @staticmethod
    def _iter_sentences(
        parsed: InsightOutput | FollowupOutput, kind: str
    ) -> tuple[tuple[str, tuple[Any, ...]], ...]:
        if kind == "insight":
            assert isinstance(parsed, InsightOutput)
            return tuple(
                (section, tuple(getattr(parsed, section))) for section in citations.INSIGHT_SECTIONS
            )
        assert isinstance(parsed, FollowupOutput)
        return ((citations.FOLLOWUP_ANSWER_SECTION, tuple(parsed.answer)),)

    def _check_counts(
        self, parsed: InsightOutput | FollowupOutput, kind: str, lang: str
    ) -> list[Verdict]:
        verdicts: list[Verdict] = []
        if kind == "insight":
            assert isinstance(parsed, InsightOutput)
            for section, (low, high) in INSIGHT_COUNTS.items():
                actual = len(getattr(parsed, section))
                if not low <= actual <= high:
                    verdicts.append(
                        _hit("R-STRUCT-01", section, -1, lang, f"{actual} sentences, need {low}-{high}")
                    )
        else:
            assert isinstance(parsed, FollowupOutput)
            if parsed.answerable_from_evidence:
                low, high = FOLLOWUP_ANSWER_BOUNDS
                actual = len(parsed.answer)
                if not low <= actual <= high:
                    verdicts.append(
                        _hit("R-STRUCT-01", "answer", -1, lang, f"{actual} sentences, need {low}-{high}")
                    )
        return verdicts

    def _check_whole(
        self, parsed: InsightOutput | FollowupOutput, kind: str, lang: str, answerable: bool
    ) -> list[Verdict]:
        verdicts: list[Verdict] = []
        texts = [
            sentence.text
            for _, sentences in self._iter_sentences(parsed, kind)
            for sentence in sentences
        ]
        share = rules_common.vi_share(self._without_glossary_phrases(" ".join(texts)), glossary_en_words=self._glossary_single_words())
        if lang == "vi" and share < rules_common.SHARE_THRESHOLD_VI:
            verdicts.append(_hit("R-LANG-01", OUTPUT_SECTION, -1, lang, f"{share:.3f}"))
        elif lang == "en" and share > rules_common.SHARE_THRESHOLD_EN:
            verdicts.append(_hit("R-LANG-01", OUTPUT_SECTION, -1, lang, f"{share:.3f}"))
        if kind == "followup":
            assert isinstance(parsed, FollowupOutput)
            if not answerable and not citations.unanswerable_shape_ok(list(parsed.answer)):
                verdicts.append(
                    _hit("R-CITE-02", "answer", -1, lang, f"{len(parsed.answer)} sentences")
                )
        if not list(parsed.suggested_specialists):
            verdicts.append(_hit("R-REF-01", "suggested_specialists", -1, lang, ""))
        return verdicts

    def _glossary_single_words(self) -> frozenset[str]:
        terms = tuple(getattr(self._glossary, "terms", None) or ())
        words: set[str] = set()
        for term in terms:
            for form in (term.en, *tuple(term.en_variants)):
                words.update(w.casefold() for w in _WORD_RE.findall(form))
        return frozenset(words)

    def _without_glossary_phrases(self, text: str) -> str:
        terms = tuple(getattr(self._glossary, "terms", None) or ())
        phrases = sorted(
            {form.casefold() for term in terms for form in (term.en, *tuple(term.en_variants)) if " " in form},
            key=len,
            reverse=True,
        )
        out = text
        for phrase in phrases:
            out = re.sub(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", " ", out, flags=re.IGNORECASE)
        return out

    @staticmethod
    def _fix_output(
        parsed: InsightOutput | FollowupOutput, kind: str, verdicts: list[Verdict]
    ) -> InsightOutput | FollowupOutput:
        """Apply the auto-fixes: LINK-stripped texts plus REF defaults (D-37/D-38)."""
        link_sections = {
            (verdict.section, verdict.sentence_index)
            for verdict in verdicts
            if verdict.rule_id == "R-LINK-01"
        }
        updates: dict[str, Any] = {}
        if isinstance(parsed, InsightOutput):
            sections = citations.INSIGHT_SECTIONS
        else:
            sections = (citations.FOLLOWUP_ANSWER_SECTION,)
        for section in sections:
            sentences = list(getattr(parsed, section))
            changed = False
            rebuilt = []
            for index, sentence in enumerate(sentences):
                if (section, index) in link_sections:
                    fixed, _ = rules_common.fix_links(sentence.text)
                    if fixed != sentence.text:
                        sentence = sentence.model_copy(update={"text": fixed})
                        changed = True
                rebuilt.append(sentence)
            if changed:
                updates[section] = rebuilt
        if not list(parsed.suggested_specialists):
            updates["suggested_specialists"] = list(SPECIALIST_DEFAULTS)
        if not updates:
            return parsed
        return parsed.model_copy(update=updates)

    @staticmethod
    def _ordered(verdicts: tuple[Verdict, ...] | list[Verdict]) -> tuple[Verdict, ...]:
        """Deterministic verdict order: section, sentence, rule (D-38)."""
        order = {section: position for position, section in enumerate(SECTION_ORDER)}
        return tuple(
            sorted(verdicts, key=lambda v: (order.get(v.section, len(order)), v.sentence_index, v.rule_id))
        )
