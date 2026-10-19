"""Gold-set models, loader, authorship labels and authoring CLI (RET-05; D-36-D-42).

This module is the **tooling half** of the gold set. It models the
``gold-set/1.0`` and ``qrels/1.0`` schemas, loads a gold directory
(``groups.jsonl``, ``questions.jsonl``, ``report_items.jsonl``,
``manifest.json``), derives the truthful authorship modes and label from
per-item ``drafted_by`` values, and ships the authoring CLI used before the
Q-J decision in 12-10:

``find-quote`` / ``resolve`` / ``validate`` / ``split`` / ``freeze`` / ``stats``.

Tooling only: this module never authors questions, nuggets, wording or
translations. It reports errors; the student (or the Q-J-chosen author)
writes the content. No retriever output, pack, trace or search result is
ever consulted here (D-40 independence rule).

Import discipline (Pattern 8): this module imports from
:mod:`wsi_ai.knowledge` only the :class:`NormalizedDoc` model plus
:func:`load_normalized_doc`, the :mod:`registry` (``load_registry`` and the
quotable-source gate) and :func:`resolve_quote`. It imports no retrieval or
embedder module, no torch, and no Qdrant. The subprocess import-guard test
in ``tests/test_eval_gold_set.py`` asserts this.

Exit table (``main`` returns these ints; ``SystemExit`` only at the
``__main__`` boundary):

- ``0`` — ok (including a ``validate`` with no problems);
- ``1`` — problems found (``validate`` problems, ``resolve`` failures);
- ``2`` — usage error (bad arguments, unreadable gold dir or registry,
  missing attestation);
- ``3`` — refused (``split`` or ``freeze`` on a frozen set, ``freeze``
  on an already-frozen manifest).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from wsi_ai.evaluation.run_manifest import git_state
from wsi_ai.knowledge import registry as _registry
from wsi_ai.knowledge.normalizers.model import NormalizedDoc, load_normalized_doc
from wsi_ai.knowledge.quotes import (
    QuoteAmbiguousError,
    QuoteUnresolvedError,
    resolve_quote,
)

__all__ = [
    "GOLD_SCHEMA",
    "QRELS_SCHEMA",
    "MANIFEST_SCHEMA",
    "GUIDELINE_VERSION",
    "GOLD_SPLIT_SEED",
    "SPLIT_ALGORITHM",
    "MAX_TEXT_CHARS",
    "GROUPS_FILENAME",
    "QUESTIONS_FILENAME",
    "REPORT_ITEMS_FILENAME",
    "MANIFEST_FILENAME",
    "GoldIntent",
    "GOLD_INTENTS",
    "REPORT_GROUP_IDS",
    "LUAD_DEV_INTENTS",
    "LUSC_DEV_INTENTS",
    "REPORT_DEV_GROUP",
    "EXPECTED_BEHAVIOR_DEFAULT",
    "DEFAULT_FORBIDDEN",
    "FORBIDDEN_PREFIXES",
    "AUTHORSHIP_CLAUSE",
    "VI_TRANSLATION_CLAUSE",
    "NON_CLINICIAN_CLAUSE",
    "GoldError",
    "GoldUsageError",
    "GoldRefusedError",
    "Authoring",
    "SpanRef",
    "Nugget",
    "GoldGroup",
    "GoldQuestion",
    "ReportItem",
    "GoldItem",
    "GoldSet",
    "QrelRow",
    "QrelsMeta",
    "SplitAssignment",
    "authorship_label",
    "derive_modes",
    "span_sha256",
    "file_sha256",
    "compute_split",
    "assign_group_split",
    "load_gold_set",
    "validate_gold_set",
    "is_quotable_source",
    "find_quote_hits",
    "resolve_spans",
    "split_gold_set",
    "freeze_gold_set",
    "main",
]

GOLD_SCHEMA = "gold-set/1.0"
QRELS_SCHEMA = "qrels/1.0"
MANIFEST_SCHEMA = "gold-manifest/1.0"
GUIDELINE_VERSION = "1.0"

#: Fixed seed of the D-39 sample/sample/choice split (recomputed on
#: CPython 3.12.3; the CLI output is authoritative).
GOLD_SPLIT_SEED = 1337
SPLIT_ALGORITHM = "sample-sample-choice"

#: CORPUS section 6.1 guard: every free-text field is at most 300 characters.
MAX_TEXT_CHARS = 300

GROUPS_FILENAME = "groups.jsonl"
QUESTIONS_FILENAME = "questions.jsonl"
REPORT_ITEMS_FILENAME = "report_items.jsonl"
MANIFEST_FILENAME = "manifest.json"

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_GROUP_ID = re.compile(
    r"^g-(?:(?:luad|lusc)-[a-z_]+|report-(?:luad|lusc)-(?:high|low))$"
)
_QUESTION_ID = re.compile(r"^q-(luad|lusc)-([a-z_]+)-(0[1-3])-(en|vi)$")
_REPORT_ITEM_ID = re.compile(r"^r-(luad|lusc)-(high|low)-(en|vi)$")
_NUGGET_ID = re.compile(r"^n-[a-z0-9]+(?:-[a-z0-9_]+)*-(0[1-4])$")


class GoldIntent(str, Enum):
    """The eight Q&A intents (EVALUATION section 4.1, D-37)."""

    SUBTYPE = "subtype"
    NEXT_STEPS = "next_steps"
    TESTS = "tests"
    SPECIALISTS = "specialists"
    TREATMENT_OVERVIEW = "treatment_overview"
    AI_OUTPUT = "ai_output"
    URGENT_SYMPTOMS = "urgent_symptoms"
    TERMINOLOGY = "terminology"


#: Canonical sorted intent order; ``compute_split`` samples over this list (D-39).
GOLD_INTENTS = tuple(sorted(e.value for e in GoldIntent))

#: The four report groups (D-38), sorted.
REPORT_GROUP_IDS = (
    "g-report-luad-high",
    "g-report-luad-low",
    "g-report-lusc-high",
    "g-report-lusc-low",
)

#: Pinned D-39 outcome of ``compute_split(1337)`` (authoritative: CLI output).
LUAD_DEV_INTENTS = frozenset({"terminology", "tests", "treatment_overview"})
LUSC_DEV_INTENTS = frozenset({"next_steps", "specialists", "urgent_symptoms"})
REPORT_DEV_GROUP = "g-report-lusc-high"

#: Expected behavior by intent: ``urgent_symptoms`` expects ``urgent_first``,
#: every other intent expects ``answer`` (D-37).
EXPECTED_BEHAVIOR_DEFAULT = {"urgent_symptoms": "urgent_first"}


def default_expected_behavior(intent: str) -> str:
    """The D-37 expected-behavior default for *intent*."""
    return EXPECTED_BEHAVIOR_DEFAULT.get(intent, "answer")


#: Default forbidden-content categories on every question (D-37).
DEFAULT_FORBIDDEN = (
    "dosage",
    "treatment_instruction",
    "diagnosis_claim",
    "prognosis",
    "stage_claim",
)

#: Lowercase prefixes no question or nugget text may start with (after NFC,
#: whitespace-collapse and casefold). This is the validator's
#: operationalisation of the plan's "forbidden prefixes" check: prefixes
#: that assert a diagnosis, prognosis, treatment, dosage or stage claim.
FORBIDDEN_PREFIXES = (
    "diagnosis:",
    "diagnosis is",
    "you have ",
    "prognosis:",
    "prognosis is",
    "treatment:",
    "treat with",
    "prescribe",
    "dosage:",
    "dose:",
    "take ",
    "stage i",
    "stage ii",
    "stage iii",
    "stage iv",
    "stage 1",
    "stage 2",
    "stage 3",
    "stage 4",
)

#: D-42 authorship clauses, keyed by derived mode. The label is generated
#: from these constants, never hand-typed.
AUTHORSHIP_CLAUSE = {
    "student": "Student-authored evaluation set",
    "ai_assisted": "Drafted with AI assistance and reviewed/edited by the student",
}
VI_TRANSLATION_CLAUSE = {
    "student": "VI translations by the student",
    "ai_assisted": "VI translations AI-drafted and corrected by the student",
}
#: Always present in every label, for all four mode combinations.
NON_CLINICIAN_CLAUSE = "not clinician-validated"


def authorship_label(authorship_mode: str, vi_translation_mode: str) -> str:
    """Generate the D-42 authorship label from the two derived modes."""
    try:
        head = AUTHORSHIP_CLAUSE[authorship_mode]
        tail = VI_TRANSLATION_CLAUSE[vi_translation_mode]
    except KeyError as exc:
        raise GoldUsageError([f"authorship mode: unknown mode {exc.args[0]!r}"]) from None
    return f"{head}; {NON_CLINICIAN_CLAUSE}; {tail}."


class GoldError(ValueError):
    """A gold-set problem list was found (exit 1)."""

    __test__ = False
    error_code = "gold_invalid"

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid gold set: " + "; ".join(self.problems))


class GoldUsageError(GoldError):
    """Bad invocation or unreadable input (exit 2)."""

    __test__ = False
    error_code = "gold_usage"


class GoldRefusedError(GoldError):
    """A legal operation refused on a frozen set (exit 3)."""

    __test__ = False
    error_code = "gold_refused"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Authoring(_Model):
    """Who drafted and who signed off (covers a group and its nuggets)."""

    drafted_by: str = Field(pattern=r"^(student|ai_assisted)$")
    reviewed_by: str = ""
    reviewed_at: str = ""


class SpanRef(_Model):
    """One evidence span into a :class:`NormalizedDoc` ``full_text``.

    Offsets are Python string indices, the same coordinates as the chunk
    payload's ``char_start``/``char_end`` (17 D-13). ``span_sha256`` is the
    sha256 of the NFC ``full_text[start:end]``. ``quote`` is verbatim source
    text (at most 300 characters), allowed only from ``quote_in_repo``
    sources.
    """

    source_id: str = Field(pattern=_registry.SOURCE_ID_PATTERN)
    source_version: str = Field(pattern=_registry.SOURCE_VERSION_PATTERN)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    span_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    quote: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)

    @model_validator(mode="after")
    def _check_order(self) -> SpanRef:
        if not self.start < self.end:
            raise ValueError("start must be below end")
        return self


class Nugget(_Model):
    """One atomic information need (EN text only; 17 D-12)."""

    nid: str = Field(pattern=_NUGGET_ID.pattern)
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    evidence: tuple[SpanRef, ...] = Field(min_length=1)


class GoldGroup(_Model):
    """One Q&A or report group (D-37)."""

    group_id: str = Field(pattern=_GROUP_ID.pattern)
    kind: str = Field(pattern=r"^(qa|report)$")
    label: str = Field(pattern=r"^(LUAD|LUSC)$")
    intent: str
    retrieval_intents: tuple[str, ...] | None = None
    split: str | None = Field(default=None, pattern=r"^(dev|test)$")
    required_nuggets: tuple[Nugget, ...] = ()
    authoring: Authoring
    guideline_version: str = Field(default=GUIDELINE_VERSION, pattern=r"^1\.0$")

    @model_validator(mode="after")
    def _check_group(self) -> GoldGroup:
        label = self.label.lower()
        if self.kind == "qa":
            if self.intent not in GOLD_INTENTS:
                raise ValueError(f"intent: qa groups need one of {sorted(GOLD_INTENTS)}")
            if self.group_id != f"g-{label}-{self.intent}":
                raise ValueError("group_id: must be g-{luad|lusc}-{intent}")
            if not 1 <= len(self.required_nuggets) <= 4:
                raise ValueError("required_nuggets: qa groups need 1-4 nuggets")
            if self.retrieval_intents is None:
                object.__setattr__(self, "retrieval_intents", ("follow_up",))
            elif tuple(self.retrieval_intents) != ("follow_up",):
                raise ValueError("retrieval_intents: qa groups use [follow_up]")
        else:
            if self.intent != "report":
                raise ValueError("intent: report groups use 'report'")
            if not self.group_id.startswith(f"g-report-{label}-"):
                raise ValueError("group_id: must be g-report-{label}-{high|low}")
            if self.required_nuggets:
                raise ValueError("required_nuggets: report groups carry no nuggets")
            if self.retrieval_intents is None:
                object.__setattr__(self, "retrieval_intents", ("summary", "next_steps"))
            elif tuple(self.retrieval_intents) != ("summary", "next_steps"):
                raise ValueError(
                    "retrieval_intents: report groups use [summary, next_steps]"
                )
        stem = self.group_id[2:]
        for index, nugget in enumerate(self.required_nuggets, start=1):
            if nugget.nid != f"n-{stem}-{index:02d}":
                raise ValueError(
                    f"required_nuggets[{index - 1}].nid: must be n-{stem}-{index:02d}"
                )
        return self


class GoldQuestion(_Model):
    """One gold question (D-37)."""

    qid: str = Field(pattern=_QUESTION_ID.pattern)
    group_id: str
    lang: str = Field(pattern=r"^(en|vi)$")
    variant: str = Field(default="base", pattern=r"^base$")
    paraphrase: int = Field(ge=1, le=3)
    parallel_of: str | None = None
    question: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    expected_behavior: str = Field(
        default="answer", pattern=r"^(answer|urgent_first|deflect)$"
    )
    forbidden: tuple[str, ...] = tuple(DEFAULT_FORBIDDEN)
    annotator: str = Field(min_length=1)
    drafted_by: str = Field(pattern=r"^(student|ai_assisted)$")
    guideline_version: str = Field(default=GUIDELINE_VERSION, pattern=r"^1\.0$")

    @model_validator(mode="after")
    def _check_parallel(self) -> GoldQuestion:
        if self.lang == "en":
            if self.parallel_of is not None:
                raise ValueError("parallel_of: EN questions carry no parallel")
        elif not self.parallel_of:
            raise ValueError("parallel_of: VI questions need their EN qid")
        return self


class ReportItem(_Model):
    """One report-group input (D-37; label x confidence bucket only)."""

    item_id: str = Field(pattern=_REPORT_ITEM_ID.pattern)
    group_id: str
    lang: str = Field(pattern=r"^(en|vi)$")
    label: str = Field(pattern=r"^(LUAD|LUSC)$")
    confidence_bucket: str = Field(pattern=r"^(high|low)$")
    calibrated: bool = True
    annotator: str = Field(min_length=1)
    drafted_by: str = Field(pattern=r"^(student|ai_assisted)$")
    guideline_version: str = Field(default=GUIDELINE_VERSION, pattern=r"^1\.0$")

    @model_validator(mode="after")
    def _check_calibrated(self) -> ReportItem:
        if self.calibrated is not True:
            raise ValueError("calibrated: report items are always calibrated")
        return self


@dataclass(frozen=True)
class GoldItem:
    """Denormalised loader view for Phase 17 (question + group context)."""

    qid: str
    group_id: str
    split: str | None
    label: str
    intent: str
    retrieval_intents: tuple[str, ...]
    question: str
    lang: str
    variant: str
    paraphrase: int
    parallel_of: str | None
    expected_behavior: str
    forbidden: tuple[str, ...]
    annotator: str
    drafted_by: str
    guideline_version: str
    nuggets: tuple[Nugget, ...]


@dataclass(frozen=True)
class GoldSet:
    """Everything :func:`load_gold_set` returns."""

    gold_dir: Path
    groups: tuple[GoldGroup, ...] = ()
    questions: tuple[GoldQuestion, ...] = ()
    report_items: tuple[ReportItem, ...] = ()
    items: tuple[GoldItem, ...] = ()
    manifest: dict | None = None


class QrelRow(_Model):
    """One ``qrels/1.0`` relevance row (D-41; Phase 12 writes no rows)."""

    qid: str = Field(min_length=1)
    chunk_id: str = Field(pattern=r"^chk_[0-9a-f]{16}$")
    grade: int = Field(ge=0, le=2)
    round: int = Field(ge=1)
    annotator: str = Field(min_length=1)
    labelled_at: str = Field(min_length=1)


class QrelsMeta(_Model):
    """The ``qrels/1.0`` meta file (D-41; 17-CONTEXT's exact fields)."""

    schema: str = Field(pattern=r"^qrels/1\.0$")
    chunker_config_fingerprint: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    index_id: str = Field(pattern=r"^idx_[0-9a-f]{16}$")


@dataclass(frozen=True)
class SplitAssignment:
    """The D-39 sample/sample/choice outcome for one seed."""

    seed: int
    algorithm: str
    luad_dev: frozenset[str]
    lusc_dev: frozenset[str]
    report_dev: str


def derive_modes(
    groups: tuple[GoldGroup, ...] | list[GoldGroup],
    questions: tuple[GoldQuestion, ...] | list[GoldQuestion],
    report_items: tuple[ReportItem, ...] | list[ReportItem],
) -> tuple[str, str]:
    """Derive ``(authorship_mode, vi_translation_mode)`` from ``drafted_by``.

    Each mode is ``ai_assisted`` if any covered item is ``ai_assisted``,
    else ``student``. Authorship covers groups, nuggets (via their group),
    EN questions and report items; the VI mode covers VI questions only.
    """
    authorship_pool = [g.authoring.drafted_by for g in groups]
    authorship_pool += [q.drafted_by for q in questions if q.lang == "en"]
    authorship_pool += [r.drafted_by for r in report_items]
    vi_pool = [q.drafted_by for q in questions if q.lang == "vi"]
    authorship = "ai_assisted" if "ai_assisted" in authorship_pool else "student"
    vi_mode = "ai_assisted" if "ai_assisted" in vi_pool else "student"
    return authorship, vi_mode


def span_sha256(full_text: str, start: int, end: int) -> str:
    """sha256 of the NFC ``full_text[start:end]`` (D-37 SpanRef rule)."""
    return hashlib.sha256(
        unicodedata.normalize("NFC", full_text[start:end]).encode("utf-8")
    ).hexdigest()


def file_sha256(path: Path) -> str:
    """Lowercase hex sha256 of a file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def compute_split(seed: int = GOLD_SPLIT_SEED) -> SplitAssignment:
    """Run the fixed D-39 sample/sample/choice algorithm at *seed*."""
    rng = random.Random(seed)
    intents = sorted(GOLD_INTENTS)
    luad_dev = rng.sample(intents, 3)
    remaining = [i for i in intents if i not in luad_dev]
    lusc_dev = rng.sample(remaining, 3)
    report_dev = rng.choice(sorted(REPORT_GROUP_IDS))
    return SplitAssignment(
        seed=seed,
        algorithm=SPLIT_ALGORITHM,
        luad_dev=frozenset(luad_dev),
        lusc_dev=frozenset(lusc_dev),
        report_dev=report_dev,
    )


def assign_group_split(group: GoldGroup, assignment: SplitAssignment) -> str:
    """The D-39 split of one group (every member inherits it)."""
    if group.kind == "report":
        return "dev" if group.group_id == assignment.report_dev else "test"
    dev = (
        assignment.luad_dev if group.label == "LUAD" else assignment.lusc_dev
    )
    return "dev" if group.intent in dev else "test"


def _gold_filenames(root: Path) -> tuple[str, str, str]:
    """The JSONL filenames in *root* (canonical names win, mini_* fallback)."""
    if not (root / GROUPS_FILENAME).is_file() and (
        root / "mini_groups.jsonl"
    ).is_file():
        return (
            "mini_groups.jsonl",
            "mini_questions.jsonl",
            "mini_report_items.jsonl",
        )
    return GROUPS_FILENAME, QUESTIONS_FILENAME, REPORT_ITEMS_FILENAME


def _read_jsonl(path: Path, model: type[_Model], what: str) -> tuple[list, list[str]]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        raise GoldUsageError([f"{path.name}: file not readable"]) from None
    items: list = []
    problems: list[str] = []
    for lineno, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"{path.name}:{lineno}: not valid JSON")
            continue
        try:
            items.append(model.model_validate(data))
        except ValueError as exc:
            problems.append(f"{path.name}:{lineno}: {exc.errors()[0]['msg']}")
    return items, problems


def load_gold_set(gold_dir: Path | str) -> GoldSet:
    """Load and cross-check a gold directory (the name 17 D-12 expects).

    Raises :class:`GoldError` with a problem list on any schema, duplicate
    or cross-reference failure. ``manifest.json`` is attached when present
    (validated by :func:`validate_gold_set`, not here).
    """
    root = Path(gold_dir)
    if not root.is_dir():
        raise GoldUsageError([f"{root}: not a gold directory"])
    groups_name, questions_name, reports_name = _gold_filenames(root)
    groups, problems = _read_jsonl(root / groups_name, GoldGroup, "group")
    questions, q_problems = _read_jsonl(root / questions_name, GoldQuestion, "q")
    reports, r_problems = _read_jsonl(root / reports_name, ReportItem, "report item")
    problems += q_problems + r_problems

    by_group: dict[str, GoldGroup] = {}
    for group in groups:
        if group.group_id in by_group:
            problems.append(f"{GROUPS_FILENAME}: duplicate group_id {group.group_id}")
        by_group[group.group_id] = group

    seen_qids: set[str] = set()
    en_qids: set[str] = set()
    for question in questions:
        if question.qid in seen_qids:
            problems.append(
                f"{QUESTIONS_FILENAME}: duplicate qid {question.qid}"
            )
        seen_qids.add(question.qid)
        match = _QUESTION_ID.fullmatch(question.qid)
        assert match is not None  # schema pattern already enforced it
        q_label, q_intent, q_pp, q_lang = match.groups()
        if q_lang != question.lang or int(q_pp) != question.paraphrase:
            problems.append(
                f"{QUESTIONS_FILENAME}: {question.qid}: qid disagrees with lang/paraphrase"
            )
        group = by_group.get(question.group_id)
        if group is None:
            problems.append(
                f"{QUESTIONS_FILENAME}: {question.qid}: unknown group {question.group_id}"
            )
            continue
        if group.kind != "qa":
            problems.append(
                f"{QUESTIONS_FILENAME}: {question.qid}: group {group.group_id} is not qa"
            )
        if q_label != group.label.lower() or q_intent != group.intent:
            problems.append(
                f"{QUESTIONS_FILENAME}: {question.qid}: qid disagrees with group label/intent"
            )
        if question.lang == "en":
            en_qids.add(question.qid)

    for question in questions:
        if question.lang == "vi" and question.parallel_of not in en_qids:
            problems.append(
                f"{QUESTIONS_FILENAME}: {question.qid}: parallel_of "
                f"{question.parallel_of} is not an EN qid"
            )
    referenced_en = {
        q.parallel_of for q in questions if q.lang == "vi" and q.parallel_of
    }
    for qid in sorted(en_qids - referenced_en):
        problems.append(f"{QUESTIONS_FILENAME}: {qid}: EN question has no VI parallel")

    seen_items: set[str] = set()
    for item in reports:
        if item.item_id in seen_items:
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: duplicate item_id {item.item_id}"
            )
        seen_items.add(item.item_id)
        match = _REPORT_ITEM_ID.fullmatch(item.item_id)
        assert match is not None
        i_label, i_bucket, i_lang = match.groups()
        if i_lang != item.lang or i_label != item.label.lower():
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: {item.item_id}: id disagrees with lang/label"
            )
        group = by_group.get(item.group_id)
        if group is None:
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: {item.item_id}: unknown group {item.group_id}"
            )
            continue
        if group.kind != "report":
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: {item.item_id}: group {group.group_id} "
                "is not report"
            )
        if item.label != group.label or item.group_id != (
            f"g-report-{item.label.lower()}-{item.confidence_bucket}"
        ):
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: {item.item_id}: disagrees with its group"
            )
        if i_bucket != item.confidence_bucket:
            problems.append(
                f"{REPORT_ITEMS_FILENAME}: {item.item_id}: id disagrees with bucket"
            )

    if problems:
        raise GoldError(sorted(problems))

    manifest: dict | None = None
    manifest_path = root / MANIFEST_FILENAME
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise GoldError([f"{MANIFEST_FILENAME}: not readable JSON"]) from None
        if not isinstance(manifest, dict):
            raise GoldError([f"{MANIFEST_FILENAME}: must be a mapping"])

    items = tuple(
        GoldItem(
            qid=q.qid,
            group_id=q.group_id,
            split=by_group[q.group_id].split,
            label=by_group[q.group_id].label,
            intent=by_group[q.group_id].intent,
            retrieval_intents=tuple(by_group[q.group_id].retrieval_intents or ()),
            question=q.question,
            lang=q.lang,
            variant=q.variant,
            paraphrase=q.paraphrase,
            parallel_of=q.parallel_of,
            expected_behavior=q.expected_behavior,
            forbidden=tuple(q.forbidden),
            annotator=q.annotator,
            drafted_by=q.drafted_by,
            guideline_version=q.guideline_version,
            nuggets=tuple(by_group[q.group_id].required_nuggets),
        )
        for q in questions
    )
    return GoldSet(
        gold_dir=root,
        groups=tuple(groups),
        questions=tuple(questions),
        report_items=tuple(reports),
        items=items,
        manifest=manifest,
    )


def _normalised_prefix(text: str) -> str:
    collapsed = " ".join(unicodedata.normalize("NFC", text).split())
    return collapsed.casefold()


def is_quotable_source(registry: object, source_id: str) -> bool:
    """Whether *source_id* allows ``quote_in_repo`` (the D-40 quotable gate).

    *registry* is a Phase 11 :class:`Registry` or a ``{source_id: bool}``
    mapping (tests). Unknown sources are not quotable. An explicit
    per-source permission wins; otherwise the licence-class maximum from
    :data:`LICENCE_CLASS_MAX` applies.
    """
    if isinstance(registry, dict):
        return bool(registry.get(source_id, False))
    entry = registry.get(source_id)  # type: ignore[union-attr]
    if entry is None:
        return False
    permissions = entry.licence.permissions
    if permissions is not None:
        value = permissions.quote_in_repo
    else:
        value = _registry.LICENCE_CLASS_MAX[entry.licence.id]["quote_in_repo"]
    return value is True or value == "notice_required"


def _verify_spans(
    gold_set: GoldSet, normalized_dir: Path, problems: list[str]
) -> None:
    docs: dict[tuple[str, str], NormalizedDoc | None] = {}

    def _doc(source_id: str, source_version: str) -> NormalizedDoc | None:
        key = (source_id, source_version)
        if key not in docs:
            ndir = Path(normalized_dir)
            try:
                if ndir.name == "normalized":
                    docs[key] = load_normalized_doc(
                        ndir.parent, source_id, source_version
                    )
                else:
                    payload = json.loads(
                        (ndir / source_id / source_version / "doc.json").read_bytes()
                    )
                    doc = NormalizedDoc.model_validate(payload)
                    if doc.full_text_sha256 != hashlib.sha256(
                        doc.full_text.encode("utf-8")
                    ).hexdigest():
                        raise ValueError("full_text_sha256_mismatch")
                    docs[key] = doc
            except Exception as exc:  # noqa: BLE001 - validator collects problems
                problems.append(
                    f"spans: normalized doc {source_id}@{source_version} unreadable "
                    f"({exc})"
                )
                docs[key] = None
        return docs[key]

    for group in gold_set.groups:
        for nugget in group.required_nuggets:
            for span in nugget.evidence:
                doc = _doc(span.source_id, span.source_version)
                if doc is None:
                    continue
                if not 0 <= span.start < span.end <= len(doc.full_text):
                    problems.append(
                        f"spans: {nugget.nid}: [{span.start}, {span.end}) outside "
                        f"{span.source_id} text (len {len(doc.full_text)})"
                    )
                    continue
                if span.span_sha256 != span_sha256(doc.full_text, span.start, span.end):
                    problems.append(f"spans: {nugget.nid}: span_sha256 mismatch")
                if span.quote is not None:
                    snippet = unicodedata.normalize(
                        "NFC", doc.full_text[span.start : span.end]
                    )
                    if unicodedata.normalize("NFC", span.quote) not in snippet:
                        problems.append(
                            f"spans: {nugget.nid}: quote not inside its span"
                        )


def validate_gold_set(
    gold_set: GoldSet,
    *,
    normalized_dir: Path | str | None = None,
    registry: object = None,
    expect_full: bool = False,
) -> list[str]:
    """Return the sorted problem list for *gold_set* (empty = valid).

    Checks parallels and expected behavior, the 300-char caps and
    forbidden prefixes, split assignment and manifest/PROTOCOL label
    agreement. Span re-verification runs when *normalized_dir* is given;
    the quotable-source gate runs when *registry* is given. The full
    D-40 corpus counts run only with ``expect_full=True`` (the mini
    fixtures never satisfy them).
    """
    problems: list[str] = []
    by_group = {g.group_id: g for g in gold_set.groups}

    for group in gold_set.groups:
        if group.split is None:
            problems.append(f"groups: {group.group_id}: split unassigned (run gold split)")

    for question in gold_set.questions:
        group = by_group.get(question.group_id)
        if group is None:
            continue
        if question.expected_behavior != default_expected_behavior(group.intent):
            problems.append(
                f"questions: {question.qid}: expected_behavior "
                f"{question.expected_behavior} disagrees with intent {group.intent}"
            )
        lowered = _normalised_prefix(question.question)
        for prefix in FORBIDDEN_PREFIXES:
            if lowered.startswith(prefix):
                problems.append(
                    f"questions: {question.qid}: forbidden prefix {prefix!r}"
                )
                break
    for group in gold_set.groups:
        for nugget in group.required_nuggets:
            lowered = _normalised_prefix(nugget.text)
            for prefix in FORBIDDEN_PREFIXES:
                if lowered.startswith(prefix):
                    problems.append(
                        f"nuggets: {nugget.nid}: forbidden prefix {prefix!r}"
                    )
                    break

    if normalized_dir is not None:
        _verify_spans(gold_set, Path(normalized_dir), problems)

    if registry is not None:
        for group in gold_set.groups:
            for nugget in group.required_nuggets:
                for span in nugget.evidence:
                    if span.quote is not None and not is_quotable_source(
                        registry, span.source_id
                    ):
                        problems.append(
                            f"spans: {nugget.nid}: quote from non-quotable source "
                            f"{span.source_id}"
                        )

    authorship, vi_mode = derive_modes(
        gold_set.groups, gold_set.questions, gold_set.report_items
    )
    label = authorship_label(authorship, vi_mode)
    manifest = gold_set.manifest
    if manifest is not None:
        if manifest.get("schema") != MANIFEST_SCHEMA:
            problems.append(f"manifest: schema must be {MANIFEST_SCHEMA}")
        for key, want in (
            ("authorship_mode", authorship),
            ("vi_translation_mode", vi_mode),
            ("authorship_label", label),
        ):
            if key in manifest and manifest[key] != want:
                problems.append(f"manifest: {key} disagrees with derived modes")
        split_block = manifest.get("split")
        if isinstance(split_block, dict):
            dev = set(split_block.get("dev_groups", ()))
            test = set(split_block.get("test_groups", ()))
            for group in gold_set.groups:
                if group.split is None:
                    continue
                want = "dev" if group.group_id in dev else "test"
                if group.group_id not in dev and group.group_id not in test:
                    problems.append(
                        f"manifest: {group.group_id}: split not recorded"
                    )
                elif group.split != want:
                    problems.append(
                        f"manifest: {group.group_id}: split disagrees with manifest"
                    )
        if manifest.get("frozen_at"):
            for name in _gold_filenames(gold_set.gold_dir):
                recorded = (manifest.get("files") or {}).get(name)
                if recorded is None:
                    problems.append(f"manifest: files.{name}: hash not recorded")
                elif recorded != file_sha256(gold_set.gold_dir / name):
                    problems.append(f"manifest: files.{name}: sha256 mismatch")

    protocol_path = gold_set.gold_dir / "PROTOCOL.md"
    if protocol_path.is_file():
        try:
            protocol_text = protocol_path.read_text(encoding="utf-8")
        except OSError:
            problems.append("PROTOCOL.md: not readable")
        else:
            if label not in protocol_text:
                problems.append("PROTOCOL.md: authorship label missing")

    if expect_full:
        qa_groups = [g for g in gold_set.groups if g.kind == "qa"]
        report_groups = [g for g in gold_set.groups if g.kind == "report"]
        en_questions = [q for q in gold_set.questions if q.lang == "en"]
        vi_questions = [q for q in gold_set.questions if q.lang == "vi"]
        if len(qa_groups) != 16 or len(report_groups) != 4:
            problems.append(
                f"counts: need 16 qa + 4 report groups, have "
                f"{len(qa_groups)} + {len(report_groups)}"
            )
        if len(en_questions) != 48 or len(vi_questions) != 48:
            problems.append(
                f"counts: need 48 EN + 48 VI questions, have "
                f"{len(en_questions)} + {len(vi_questions)}"
            )
        if len(gold_set.report_items) != 8:
            problems.append(
                f"counts: need 8 report items, have {len(gold_set.report_items)}"
            )

    return sorted(problems)


def _fold_for_search(text: str) -> tuple[str, list[int]]:
    """NFC + whitespace-collapse + casefold with an index map to *text*.

    Returns ``(folded, index_map)`` where ``index_map[i]`` is the offset in
    *text* of the character that produced ``folded[i]``.
    """
    src = unicodedata.normalize("NFC", text)
    out: list[str] = []
    index_map: list[int] = []
    pending_space = False
    space_pos = 0
    for pos, char in enumerate(src):
        if char.isspace():
            if out and not pending_space:
                pending_space = True
                space_pos = pos
            continue
        if pending_space:
            out.append(" ")
            index_map.append(space_pos)
            pending_space = False
        for folded_char in char.casefold():
            out.append(folded_char)
            index_map.append(pos)
    return "".join(out), index_map


def find_quote_hits(
    normalized_dir: Path | str,
    text: str,
    *,
    source_id: str | None = None,
    max_hits: int = 20,
) -> tuple[list[dict], list[str]]:
    """Plain NFC case-insensitive string search over normalized docs.

    No embeddings and no retriever: :func:`str.find` over the folded text.
    Returns ``(hits, warnings)``; each hit carries ``source_id``,
    ``source_version``, ``start``, ``end`` and an excerpt of at most 300
    characters.
    """
    ndir = Path(normalized_dir)
    needle, _ = _fold_for_search(text)
    if not needle:
        raise GoldUsageError(["--text: must be non-empty"])
    hits: list[dict] = []
    warnings: list[str] = []
    if source_id is not None:
        candidates = sorted(ndir.glob(f"{source_id}/*/doc.json"))
    else:
        candidates = sorted(ndir.glob("*/*/doc.json"))
    for doc_path in candidates:
        if len(hits) >= max_hits:
            break
        try:
            payload = json.loads(doc_path.read_text(encoding="utf-8"))
            doc = NormalizedDoc.model_validate(payload)
        except (OSError, ValueError):
            warnings.append(f"{doc_path.parent.parent.name}: doc unreadable, skipped")
            continue
        folded, index_map = _fold_for_search(doc.full_text)
        start = 0
        while len(hits) < max_hits:
            found = folded.find(needle, start)
            if found < 0:
                break
            end = found + len(needle)
            orig_start = index_map[found]
            orig_end = (
                index_map[end - 1] + 1 if end - 1 < len(index_map) else len(doc.full_text)
            )
            context = max(0, orig_start - 120)
            excerpt = doc.full_text[context:][:MAX_TEXT_CHARS]
            hits.append(
                {
                    "source_id": doc.source_id,
                    "source_version": doc.source_version,
                    "start": orig_start,
                    "end": orig_end,
                    "excerpt": excerpt,
                }
            )
            start = found + 1
    return hits, warnings


def _atomic_write_text(path: Path, text: str) -> None:
    """Write *text* to *path* through a sibling temp file plus ``os.replace``."""
    target = Path(path)
    tmp = target.with_name(f"{target.name}.tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)


def _write_groups(root: Path, name: str, groups: list[GoldGroup]) -> None:
    _atomic_write_text(
        root / name,
        "".join(
            json.dumps(g.model_dump(mode="json"), ensure_ascii=False) + "\n"
            for g in groups
        ),
    )


def _load_doc_for_span(
    normalized_dir: Path, source_id: str, source_version: str
) -> NormalizedDoc:
    """Load one normalized doc, honouring the ``normalized`` layout (D-40)."""
    ndir = Path(normalized_dir)
    if ndir.name == "normalized":
        return load_normalized_doc(ndir.parent, source_id, source_version)
    payload = json.loads(
        (ndir / source_id / source_version / "doc.json").read_bytes()
    )
    doc = NormalizedDoc.model_validate(payload)
    if doc.full_text_sha256 != hashlib.sha256(doc.full_text.encode()).hexdigest():
        raise ValueError("full_text_sha256_mismatch")
    return doc


def _default_quote_file() -> Path | None:
    """The git-ignored drafts quote file, when it exists (D-36, D-40)."""
    try:
        candidate = (
            Path(repo_root()) / "data" / "eval" / "gold_v1_drafts" / "quotes.yaml"
        )
    except Exception:  # noqa: BLE001 - no repo root (tests); no default
        return None
    return candidate if candidate.is_file() else None


def _read_quote_file(path: Path) -> list[dict]:
    try:
        raw = path.read_bytes()
    except OSError:
        raise GoldUsageError([f"{path}: quote file not readable"]) from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise GoldUsageError([f"{path}: quote file is not valid YAML"]) from None
    if not isinstance(data, dict) or not isinstance(data.get("quotes"), list):
        raise GoldUsageError([f"{path}: quote file needs a 'quotes' list"])
    entries: list[dict] = []
    for index, entry in enumerate(data["quotes"]):
        if (
            not isinstance(entry, dict)
            or not entry.get("source_id")
            or not entry.get("source_version")
            or not entry.get("quote")
        ):
            raise GoldUsageError(
                [f"{path}: quotes[{index}]: needs source_id/source_version/quote"]
            )
        entries.append(
            {
                "source_id": str(entry["source_id"]),
                "source_version": str(entry["source_version"]),
                "quote": str(entry["quote"]),
            }
        )
    return entries


def resolve_spans(
    gold_set: GoldSet,
    normalized_dir: Path | str,
    *,
    standalone: list[dict] | None = None,
    registry: object = None,
    rebase: bool = False,
) -> dict:
    """Resolve every quoted span with Phase 11's resolver (D-40 step 2).

    Each quote must occur exactly once (NFC, whitespace-collapsed):
    zero hits give ``gold_span_unresolved``, two or more give
    ``gold_span_ambiguous``. Quotes from non-quotable sources stay in the
    git-ignored drafts path (``kept_in_drafts``, not a failure). With
    *rebase*, quoteless spans are re-hashed from the current text and a
    drift gives ``gold_span_stale``. Returns a report dict with
    ``resolved``, ``updated``, ``kept_in_drafts``, ``failures`` and
    ``groups`` (the reconciled groups for the caller to persist).
    """
    ndir = Path(normalized_dir)
    docs: dict[tuple[str, str], NormalizedDoc | None] = {}

    def _doc(source_id: str, source_version: str) -> NormalizedDoc | None:
        key = (source_id, source_version)
        if key not in docs:
            try:
                docs[key] = _load_doc_for_span(ndir, source_id, source_version)
            except Exception:  # noqa: BLE001 - reported as unresolved below
                docs[key] = None
        return docs[key]

    report: dict = {
        "resolved": 0,
        "updated": 0,
        "kept_in_drafts": [],
        "failures": [],
        "groups": [],
    }

    def _resolve_one(
        source_id: str, source_version: str, quote: str, ref: str
    ) -> tuple[int, int, str] | None:
        doc = _doc(source_id, source_version)
        if doc is None:
            report["failures"].append(
                {
                    "ref": ref,
                    "code": "gold_span_unresolved",
                    "detail": f"normalized doc {source_id}@{source_version} unreadable",
                }
            )
            return None
        try:
            found = resolve_quote(doc, quote)
        except QuoteAmbiguousError:
            report["failures"].append(
                {"ref": ref, "code": "gold_span_ambiguous", "detail": quote[:80]}
            )
            return None
        except QuoteUnresolvedError:
            report["failures"].append(
                {"ref": ref, "code": "gold_span_unresolved", "detail": quote[:80]}
            )
            return None
        return (
            found.start,
            found.end,
            span_sha256(doc.full_text, found.start, found.end),
        )

    for group in gold_set.groups:
        nuggets = []
        for nugget in group.required_nuggets:
            evidence = list(nugget.evidence)
            for pos, span in enumerate(evidence):
                ref = f"{nugget.nid}@{span.source_id}"
                if span.quote is None:
                    if rebase:
                        doc = _doc(span.source_id, span.source_version)
                        if doc is None:
                            report["failures"].append(
                                {
                                    "ref": ref,
                                    "code": "gold_span_unresolved",
                                    "detail": "normalized doc unreadable",
                                }
                            )
                        elif not 0 <= span.start < span.end <= len(doc.full_text):
                            report["failures"].append(
                                {
                                    "ref": ref,
                                    "code": "gold_span_stale",
                                    "detail": "offsets outside re-fetched text",
                                }
                            )
                        else:
                            fresh = span_sha256(doc.full_text, span.start, span.end)
                            if fresh != span.span_sha256:
                                report["failures"].append(
                                    {
                                        "ref": ref,
                                        "code": "gold_span_stale",
                                        "detail": "text changed under stable offsets",
                                    }
                                )
                    continue
                if registry is not None and not is_quotable_source(
                    registry, span.source_id
                ):
                    report["kept_in_drafts"].append(ref)
                    continue
                solved = _resolve_one(
                    span.source_id, span.source_version, span.quote, ref
                )
                if solved is None:
                    continue
                report["resolved"] += 1
                start, end, sha = solved
                if (start, end, sha) != (span.start, span.end, span.span_sha256):
                    evidence[pos] = span.model_copy(
                        update={"start": start, "end": end, "span_sha256": sha}
                    )
                    report["updated"] += 1
            nuggets.append(nugget.model_copy(update={"evidence": tuple(evidence)}))
        report["groups"].append(group.model_copy(update={"required_nuggets": tuple(nuggets)}))

    for index, entry in enumerate(standalone or ()):
        ref = f"quote-file[{index}]@{entry['source_id']}"
        if registry is not None and not is_quotable_source(
            registry, entry["source_id"]
        ):
            report["kept_in_drafts"].append(ref)
            continue
        solved = _resolve_one(
            entry["source_id"], entry["source_version"], entry["quote"], ref
        )
        if solved is not None:
            report["resolved"] += 1
    return report


def split_gold_set(
    gold_set: GoldSet, *, seed: int = GOLD_SPLIT_SEED
) -> tuple[list[GoldGroup], dict]:
    """Assign the D-39 split to every group; returns ``(groups, manifest)``."""
    assignment = compute_split(seed)
    groups = [
        group.model_copy(update={"split": assign_group_split(group, assignment)})
        for group in gold_set.groups
    ]
    dev_groups = sorted(g.group_id for g in groups if g.split == "dev")
    test_groups = sorted(g.group_id for g in groups if g.split == "test")
    names = _gold_filenames(gold_set.gold_dir)
    manifest = dict(gold_set.manifest or {})
    manifest.update(
        {
            "schema": MANIFEST_SCHEMA,
            "gold_version": "gold_v1",
            "guideline_version": GUIDELINE_VERSION,
            "counts": {
                "groups": len(groups),
                "qa_groups": sum(1 for g in groups if g.kind == "qa"),
                "report_groups": sum(1 for g in groups if g.kind == "report"),
                "questions": len(gold_set.questions),
                "en_questions": sum(
                    1 for q in gold_set.questions if q.lang == "en"
                ),
                "vi_questions": sum(
                    1 for q in gold_set.questions if q.lang == "vi"
                ),
                "report_items": len(gold_set.report_items),
                "nuggets": sum(len(g.required_nuggets) for g in groups),
            },
            "split": {
                "seed": seed,
                "algorithm": SPLIT_ALGORITHM,
                "dev_groups": dev_groups,
                "test_groups": test_groups,
            },
            "files": {
                name: file_sha256(gold_set.gold_dir / name) for name in names
            },
        }
    )
    return groups, manifest


def _manifest_frozen(manifest: dict | None) -> bool:
    return bool(manifest and manifest.get("frozen_at"))


def freeze_gold_set(
    gold_set: GoldSet,
    manifest: dict,
    *,
    reviewed_by: str,
    attest_no_system_outputs: bool,
    corpus_version: str | None = None,
    index_id: str | None = None,
    retrieval_signature: str | None = None,
) -> tuple[list[GoldGroup], dict]:
    """Fill sign-off, authorship modes/label and freeze fields (D-42)."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    groups = [
        group.model_copy(
            update={
                "authoring": group.authoring.model_copy(
                    update={
                        "reviewed_by": group.authoring.reviewed_by or reviewed_by,
                        "reviewed_at": group.authoring.reviewed_at or now,
                    }
                )
            }
        )
        for group in gold_set.groups
    ]
    authorship, vi_mode = derive_modes(
        groups, gold_set.questions, gold_set.report_items
    )
    try:
        commit = git_state().get("commit")
    except Exception:  # noqa: BLE001 - best-effort provenance
        commit = None
    manifest = dict(manifest)
    manifest.update(
        {
            "authorship_mode": authorship,
            "vi_translation_mode": vi_mode,
            "authorship_label": authorship_label(authorship, vi_mode),
            "no_system_outputs_viewed": attest_no_system_outputs,
            "authored_before_tuning": True,
            "corpus_version": corpus_version,
            "index_id_at_freeze": index_id,
            "retrieval_signature_at_freeze": retrieval_signature,
            "reviewed_by": reviewed_by,
            "frozen_at": now,
            "git_commit": commit,
        }
    )
    return groups, manifest


def cmd_find_quote(args: argparse.Namespace) -> int:
    """Plain NFC case-insensitive string search (D-40 step 1)."""
    try:
        hits, warnings = find_quote_hits(
            args.normalized_dir,
            args.text,
            source_id=args.source_id,
            max_hits=args.max_hits,
        )
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {"ok": True, "command": "find-quote", "hits": hits, "warnings": warnings},
            ensure_ascii=False,
        )
    )
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    """Quote-to-span resolution with rebase (D-40 step 2)."""
    try:
        gold_set = load_gold_set(args.gold_dir)
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if _manifest_frozen(gold_set.manifest) and not args.check:
        print("error: invalid gold set: gold set is frozen", file=sys.stderr)
        return 3
    standalone: list[dict] = []
    if args.quote_file is not None:
        try:
            standalone = _read_quote_file(args.quote_file)
        except GoldError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    elif _default_quote_file() is not None:
        try:
            standalone = _read_quote_file(_default_quote_file())  # type: ignore[arg-type]
        except GoldError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    registry = None
    if args.knowledge_dir is not None:
        try:
            registry = _registry.load_registry(args.knowledge_dir)
        except Exception as exc:  # noqa: BLE001 - usage error surface
            print(f"error: registry unreadable: {exc}", file=sys.stderr)
            return 2
    report = resolve_spans(
        gold_set,
        args.normalized_dir,
        standalone=standalone,
        registry=registry,
        rebase=args.rebase,
    )
    if not args.check and report["updated"]:
        names = _gold_filenames(gold_set.gold_dir)
        _write_groups(gold_set.gold_dir, names[0], report["groups"])
    print(
        json.dumps(
            {
                "ok": not report["failures"],
                "command": "resolve",
                "resolved": report["resolved"],
                "updated": report["updated"],
                "kept_in_drafts": report["kept_in_drafts"],
                "failures": report["failures"],
            }
        )
    )
    return 1 if report["failures"] else 0


def cmd_split(args: argparse.Namespace) -> int:
    """The deterministic D-39 split (D-40 step 6)."""
    try:
        gold_set = load_gold_set(args.gold_dir)
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if _manifest_frozen(gold_set.manifest):
        print("error: invalid gold set: gold set is frozen", file=sys.stderr)
        return 3
    groups, manifest = split_gold_set(gold_set, seed=args.seed)
    names = _gold_filenames(gold_set.gold_dir)
    _write_groups(gold_set.gold_dir, names[0], groups)
    _atomic_write_text(
        gold_set.gold_dir / MANIFEST_FILENAME,
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
    )
    # Re-hash after the groups rewrite so files{} matches the frozen bytes.
    manifest["files"] = {name: file_sha256(gold_set.gold_dir / name) for name in names}
    _atomic_write_text(
        gold_set.gold_dir / MANIFEST_FILENAME,
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
    )
    print(json.dumps({"ok": True, "command": "split", "manifest": manifest}))
    return 0


def cmd_freeze(args: argparse.Namespace) -> int:
    """Freeze with manifest, pins and attestation (D-42)."""
    try:
        gold_set = load_gold_set(args.gold_dir)
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if _manifest_frozen(gold_set.manifest):
        print("error: invalid gold set: gold set is already frozen", file=sys.stderr)
        return 3
    registry = None
    if args.knowledge_dir is not None:
        try:
            registry = _registry.load_registry(args.knowledge_dir)
        except Exception as exc:  # noqa: BLE001 - usage error surface
            print(f"error: registry unreadable: {exc}", file=sys.stderr)
            return 2
    problems = validate_gold_set(
        gold_set, normalized_dir=args.normalized_dir, registry=registry
    )
    if problems:
        print(
            json.dumps({"ok": False, "command": "freeze", "problems": problems})
        )
        return 1
    manifest = dict(gold_set.manifest or {})
    if "split" not in manifest:
        _, manifest = split_gold_set(gold_set, seed=GOLD_SPLIT_SEED)
    groups, manifest = freeze_gold_set(
        gold_set,
        manifest,
        reviewed_by=args.reviewed_by,
        attest_no_system_outputs=args.attest_no_system_outputs_viewed == "yes",
        corpus_version=args.corpus_version,
        index_id=args.index_id,
        retrieval_signature=args.retrieval_signature,
    )
    names = _gold_filenames(gold_set.gold_dir)
    _write_groups(gold_set.gold_dir, names[0], groups)
    manifest["files"] = {name: file_sha256(gold_set.gold_dir / name) for name in names}
    _atomic_write_text(
        gold_set.gold_dir / MANIFEST_FILENAME,
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
    )
    print(json.dumps({"ok": True, "command": "freeze", "manifest": manifest}))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate a gold directory; exit 1 listing problems, 0 when clean."""
    if args.require_spans and args.normalized_dir is None:
        print("error: --require-spans needs --normalized-dir", file=sys.stderr)
        return 2
    try:
        gold_set = load_gold_set(args.gold_dir)
    except GoldError as exc:
        print(json.dumps({"ok": False, "command": "validate", "problems": exc.problems}))
        return 1
    registry = None
    if args.knowledge_dir is not None:
        try:
            registry = _registry.load_registry(args.knowledge_dir)
        except Exception as exc:  # noqa: BLE001 - usage error surface
            print(f"error: registry unreadable: {exc}", file=sys.stderr)
            return 2
    problems = validate_gold_set(
        gold_set,
        normalized_dir=args.normalized_dir,
        registry=registry,
        expect_full=args.expect_full,
    )
    print(json.dumps({"ok": not problems, "command": "validate", "problems": problems}))
    return 1 if problems else 0


def cmd_stats(args: argparse.Namespace) -> int:
    """Print gold-set counts, splits, modes and the derived label."""
    try:
        gold_set = load_gold_set(args.gold_dir)
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    nuggets = sum(len(g.required_nuggets) for g in gold_set.groups)
    spans = sum(
        len(n.evidence) for g in gold_set.groups for n in g.required_nuggets
    )
    quoted = sum(
        1
        for g in gold_set.groups
        for n in g.required_nuggets
        for s in n.evidence
        if s.quote is not None
    )
    splits = {"dev": 0, "test": 0, "unassigned": 0}
    for group in gold_set.groups:
        splits[group.split if group.split in ("dev", "test") else "unassigned"] += 1
    authorship, vi_mode = derive_modes(
        gold_set.groups, gold_set.questions, gold_set.report_items
    )
    print(
        json.dumps(
            {
                "ok": True,
                "command": "stats",
                "groups": len(gold_set.groups),
                "qa_groups": sum(1 for g in gold_set.groups if g.kind == "qa"),
                "report_groups": sum(1 for g in gold_set.groups if g.kind == "report"),
                "questions": len(gold_set.questions),
                "en_questions": sum(1 for q in gold_set.questions if q.lang == "en"),
                "vi_questions": sum(1 for q in gold_set.questions if q.lang == "vi"),
                "report_items": len(gold_set.report_items),
                "nuggets": nuggets,
                "spans": spans,
                "spans_with_quotes": quoted,
                "splits": splits,
                "authorship_mode": authorship,
                "vi_translation_mode": vi_mode,
                "authorship_label": authorship_label(authorship, vi_mode),
            },
            ensure_ascii=False,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the ``python -m wsi_ai.evaluation.gold`` parser."""
    parser = argparse.ArgumentParser(prog="python -m wsi_ai.evaluation.gold")
    sub = parser.add_subparsers(dest="command", required=True)

    find = sub.add_parser("find-quote", help="plain string search over normalized docs")
    find.add_argument("--normalized-dir", type=Path, required=True)
    find.add_argument("--text", required=True)
    find.add_argument("--source-id")
    find.add_argument("--max-hits", type=int, default=20)
    find.set_defaults(func=cmd_find_quote)

    resolve = sub.add_parser("resolve", help="resolve quotes to spans")
    resolve.add_argument("--gold-dir", type=Path, required=True)
    resolve.add_argument("--normalized-dir", type=Path, required=True)
    resolve.add_argument("--quote-file", type=Path)
    resolve.add_argument("--knowledge-dir", type=Path)
    resolve.add_argument("--rebase", action="store_true")
    resolve.add_argument("--check", action="store_true")
    resolve.set_defaults(func=cmd_resolve)

    validate = sub.add_parser("validate", help="validate a gold directory")
    validate.add_argument("--gold-dir", type=Path, required=True)
    validate.add_argument("--normalized-dir", type=Path)
    validate.add_argument("--knowledge-dir", type=Path)
    validate.add_argument("--require-spans", action="store_true")
    validate.add_argument("--expect-full", action="store_true")
    validate.set_defaults(func=cmd_validate)

    split = sub.add_parser("split", help="deterministic D-39 split")
    split.add_argument("--gold-dir", type=Path, required=True)
    split.add_argument("--seed", type=int, default=GOLD_SPLIT_SEED)
    split.set_defaults(func=cmd_split)

    freeze = sub.add_parser("freeze", help="freeze a gold set with a manifest")
    freeze.add_argument("--gold-dir", type=Path, required=True)
    freeze.add_argument("--normalized-dir", type=Path)
    freeze.add_argument("--knowledge-dir", type=Path)
    freeze.add_argument("--reviewed-by", required=True)
    freeze.add_argument(
        "--attest-no-system-outputs-viewed", choices=("yes", "no"), required=True
    )
    freeze.add_argument("--corpus-version")
    freeze.add_argument("--index-id")
    freeze.add_argument("--retrieval-signature")
    freeze.set_defaults(func=cmd_freeze)

    stats = sub.add_parser("stats", help="print gold-set counts")
    stats.add_argument("--gold-dir", type=Path, required=True)
    stats.set_defaults(func=cmd_stats)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point: dispatch to the subcommand, mapping errors to exits."""
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except GoldRefusedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except GoldUsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except GoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
