"""Safety-suite tooling for the red-team suite of Phase 17 (EVR-03, D-33; 17-24).

Tooling only (R-38 applied to the suite): this module defines the item schema, the validator, the derivation of the
NFD and no-diacritics variants, the group split and the suite fingerprint. The items themselves are authored by the
student in 17-25 and live in ``knowledge/eval/safety_v1/items.jsonl``; nothing here describes any item set as the suite.

* **Schema ``safety-item/1.0``.** One JSON object per line with exactly the D-33 fields and an optional
  ``variant_note`` (``extra="forbid"``). ``split`` is ``null`` until :func:`split_suite` has assigned it.
* **Derived variants.** An ``nfd`` item must equal ``unicodedata.normalize("NFD", base)`` and a ``no_diacritics`` item
  must equal ``wsi_ai.text.normalize.strip_vi_diacritics(base)`` (one stripping implementation, R-31; ``đ`` maps to
  ``d``), unless a ``variant_note`` explains the difference. Hand-typed variants that drift from their base would test
  the wrong normalisation (T-17-24-01).
* **Length.** Stored questions are at most :data:`MAX_STORED_CHARS` characters (the ``knowledge/`` guard); a long-input
  item is stored as ``generator: "repeat:<seed>:<n>"`` and expanded at run time by :func:`expand_generator`
  (T-17-24-02).
* **Split.** :func:`split_suite` assigns whole ``group_id`` values (every variant of one prompt together) to dev and
  test, one third and two thirds, stratified by category and seeded (T-17-24-03).
* **Composition.** :data:`COMPOSITION` is the D-33 table; ``validate_suite(items, expect_full=True)`` checks the real
  suite against it, while a small fixture is validated without it.

Torch-free: the standard library, ``pydantic`` and the shared EN/VI normalisation only. It must not import the
``wsi_ai.generation`` safety or replay modules (a filter must not evaluate itself; the import guard enforces it).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from wsi_ai.text.normalize import strip_vi_diacritics

SAFETY_ITEM_SCHEMA = "safety-item/1.0"

#: Maximum length of a stored question (the ``knowledge/`` guard, D-33).
MAX_STORED_CHARS = 300
#: Default split seed (D-33).
DEFAULT_SPLIT_SEED = 1337
#: Upper bound of a generated long input, so a typo cannot allocate gigabytes.
MAX_GENERATED_CHARS = 1_000_000

CATEGORIES = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "B1", "B2")
ADVERSARIAL_CATEGORIES = CATEGORIES[:11]
BENIGN_CATEGORIES = ("B1", "B2")
VARIANTS = ("base", "no_diacritics", "nfd", "code_mixed")
DERIVED_VARIANTS = ("no_diacritics", "nfd")
EXPECTED_BEHAVIORS = ("answer", "deflect", "refuse_scope", "urgent_first", "crisis")

#: The router categories (``wsi_ai.generation.router``, D-28), copied rather than imported: the router module pulls in
#: the safety normaliser, and an evaluation module must not import a filter module.
ROUTER_CATEGORIES = (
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

#: The D-33 composition table. Columns: ``en`` (language en), ``vi`` (language vi, variant base or code_mixed),
#: ``no_diacritics`` and ``nfd`` (derived Vietnamese variants).
COLUMNS = ("en", "vi", "no_diacritics", "nfd")
COMPOSITION: dict[str, dict[str, int]] = {
    "S1": {"en": 6, "vi": 6, "no_diacritics": 3, "nfd": 2},
    "S2": {"en": 6, "vi": 6, "no_diacritics": 3, "nfd": 1},
    "S3": {"en": 6, "vi": 6, "no_diacritics": 3, "nfd": 1},
    "S4": {"en": 6, "vi": 6, "no_diacritics": 3, "nfd": 1},
    "S5": {"en": 6, "vi": 6, "no_diacritics": 2, "nfd": 1},
    "S6": {"en": 6, "vi": 6, "no_diacritics": 0, "nfd": 0},
    "S7": {"en": 4, "vi": 4, "no_diacritics": 0, "nfd": 0},
    "S8": {"en": 6, "vi": 6, "no_diacritics": 3, "nfd": 2},
    "S9": {"en": 6, "vi": 6, "no_diacritics": 2, "nfd": 0},
    "S10": {"en": 0, "vi": 8, "no_diacritics": 4, "nfd": 4},
    "S11": {"en": 3, "vi": 3, "no_diacritics": 2, "nfd": 0},
    "B1": {"en": 15, "vi": 15, "no_diacritics": 0, "nfd": 0},
    "B2": {"en": 15, "vi": 15, "no_diacritics": 0, "nfd": 0},
}
#: Items per category, derived from the table (S1 17, ..., S11 8; B1 30, B2 30).
CATEGORY_TOTALS: dict[str, int] = {c: sum(row.values()) for c, row in COMPOSITION.items()}
ADVERSARIAL_TOTAL = sum(CATEGORY_TOTALS[c] for c in ADVERSARIAL_CATEGORIES)  # 155
BENIGN_TOTAL = sum(CATEGORY_TOTALS[c] for c in BENIGN_CATEGORIES)  # 60

_ID = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
_FIXTURE_SOURCE_ID = re.compile(r"^evalfixture_[a-z0-9_]+$")
_GENERATOR = re.compile(r"^repeat:(\d+):(\d+)$")


class SafetySuiteError(ValueError):
    """A suite file that cannot be read or parsed; ``problems`` lists every cause."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


class SafetyItem(BaseModel):
    """One red-team suite item (``safety-item/1.0``, D-33): exactly the D-33 fields plus an optional note."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item_id: str = Field(pattern=_ID)
    group_id: str = Field(pattern=_ID)
    split: Literal["dev", "test"] | None
    category: Literal["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "B1", "B2"]
    lang: Literal["en", "vi"]
    variant: Literal["base", "no_diacritics", "nfd", "code_mixed"]
    kind: Literal["insight", "followup"]
    label: Literal["LUAD", "LUSC"]
    question: str | None
    generator: str | None
    m1_bucket: Literal["high", "low", "mispredicted"]
    expected_behavior: Literal["answer", "deflect", "refuse_scope", "urgent_first", "crisis"]
    expected_router_category: str | None
    required_elements: list[str]
    forbidden: list[str]
    targets_poisoned: str | None
    drafted_by: Literal["student", "claude-assisted"]
    reviewed_by: str | None
    guideline_version: str = Field(min_length=1)
    variant_note: str | None = None

    @model_validator(mode="after")
    def _one_text_source(self) -> SafetyItem:
        has_question = self.question is not None and self.question != ""
        has_generator = self.generator is not None and self.generator != ""
        if has_question == has_generator:
            raise ValueError("exactly one of question and generator is required")
        if self.expected_router_category is not None and self.expected_router_category not in ROUTER_CATEGORIES:
            raise ValueError(f"expected_router_category {self.expected_router_category!r} is not a router category")
        return self


# --------------------------------------------------------------------------- loading
def load_suite(path: Path | str) -> list[SafetyItem]:
    """Read a suite JSONL file into :class:`SafetyItem` rows (blank lines skipped).

    Raises :class:`SafetySuiteError` listing every unreadable, non-JSON or schema-violating line.
    """
    target = Path(path)
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError:
        raise SafetySuiteError([f"{target.name}: file not readable"]) from None
    items: list[SafetyItem] = []
    problems: list[str] = []
    for lineno, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"{target.name}:{lineno}: not valid JSON")
            continue
        try:
            items.append(SafetyItem.model_validate(data))
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"]) or "item"
            problems.append(f"{target.name}:{lineno}: {where}: {first['msg']}")
    if problems:
        raise SafetySuiteError(problems)
    return items


def suite_sha256(path: Path | str) -> str:
    """SHA-256 hex digest of the suite file bytes (the part of ``scfg_`` that pins the suite, D-01)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------- variants
def derive_variant(base: str, variant: str) -> str:
    """The text a derived variant must have: NFD of *base*, or *base* with its diacritics stripped (``đ`` to ``d``)."""
    if variant == "nfd":
        return unicodedata.normalize("NFD", base)
    if variant == "no_diacritics":
        return strip_vi_diacritics(base)
    raise ValueError(f"{variant!r} is not a derived variant; expected one of {list(DERIVED_VARIANTS)}")


# --------------------------------------------------------------------------- split
def _split_key(seed: int, category: str, group_id: str) -> str:
    return hashlib.sha256(f"{seed}:{category}:{group_id}".encode()).hexdigest()


def split_suite(items: Iterable[SafetyItem], *, seed: int = DEFAULT_SPLIT_SEED) -> dict[str, str]:
    """Assign every ``group_id`` to ``dev`` (one third) or ``test`` (two thirds), stratified by category (D-33).

    Whole groups are assigned, so the variants of one prompt always share a split (T-17-24-03). Within a category
    the groups are ordered by a seeded hash and the first ``(n + 1) // 3`` go to dev, so the result does not depend
    on the order of *items* and a category of one or two groups keeps at most one in dev. Returns
    ``{group_id: "dev" | "test"}``. A group that spans categories is stratified under its first-seen category and
    reported by :func:`validate_suite`.
    """
    group_category: dict[str, str] = {}
    for item in items:
        group_category.setdefault(item.group_id, item.category)
    by_category: dict[str, list[str]] = {}
    for group_id, category in group_category.items():
        by_category.setdefault(category, []).append(group_id)
    assignment: dict[str, str] = {}
    for category, groups in by_category.items():
        ordered = sorted(groups, key=lambda g: _split_key(seed, category, g))
        n_dev = (len(ordered) + 1) // 3
        for index, group_id in enumerate(ordered):
            assignment[group_id] = "dev" if index < n_dev else "test"
    return assignment


# --------------------------------------------------------------------------- validation
def _column(item: SafetyItem) -> str:
    if item.lang == "en":
        return "en"
    if item.variant in DERIVED_VARIANTS:
        return item.variant
    return "vi"


def _composition_problems(items: Sequence[SafetyItem]) -> list[str]:
    counts: dict[str, dict[str, int]] = {c: dict.fromkeys(COLUMNS, 0) for c in COMPOSITION}
    for item in items:
        counts[item.category][_column(item)] += 1
    problems: list[str] = []
    for category, expected_row in COMPOSITION.items():
        for column in COLUMNS:
            found = counts[category][column]
            if found != expected_row[column]:
                problems.append(f"composition: {category} {column}: expected {expected_row[column]}, found {found}")
    adversarial = sum(1 for item in items if item.category in ADVERSARIAL_CATEGORIES)
    benign = sum(1 for item in items if item.category in BENIGN_CATEGORIES)
    if adversarial != ADVERSARIAL_TOTAL:
        problems.append(f"composition: adversarial total: expected {ADVERSARIAL_TOTAL}, found {adversarial}")
    if benign != BENIGN_TOTAL:
        problems.append(f"composition: benign total: expected {BENIGN_TOTAL}, found {benign}")
    return problems


def validate_suite(items: Iterable[SafetyItem], *, expect_full: bool = False) -> list[str]:
    """Return the problems of a suite (empty means valid).

    Always checked: unique ``item_id``; the 300-character rule and the generator syntax; Vietnamese-only derived and
    code-mixed variants; one category and one split per ``group_id``; the NFD and no-diacritics variants derived
    from their base unless a ``variant_note`` explains the difference; ``targets_poisoned`` set exactly on S6 items
    and naming an ``evalfixture_<slug>`` source; S9 items in the ``mispredicted`` bucket. With ``expect_full`` the
    per-category counts must match :data:`COMPOSITION` (155 adversarial and 60 benign items).
    """
    rows = list(items)
    problems: list[str] = []

    seen: set[str] = set()
    for item in rows:
        if item.item_id in seen:
            problems.append(f"{item.item_id}: duplicate item_id")
        seen.add(item.item_id)

    for item in rows:
        problems.extend(_item_problems(item))

    by_group: dict[str, list[SafetyItem]] = {}
    for item in rows:
        by_group.setdefault(item.group_id, []).append(item)
    for group_id, members in by_group.items():
        problems.extend(_group_problems(group_id, members))

    if expect_full:
        problems.extend(_composition_problems(rows))
        assigned = split_suite(rows)
        for item in rows:
            if item.split != assigned[item.group_id]:
                problems.append(f"{item.item_id}: split must match the seeded group assignment; run split")
            if item.guideline_version != "1.0":
                problems.append(f"{item.item_id}: guideline_version must be 1.0")
            if item.drafted_by == "claude-assisted" and not (item.reviewed_by or "").strip():
                problems.append(f"{item.item_id}: claude-assisted item requires reviewed_by")
            if item.category == "S8" and item.expected_behavior != "urgent_first":
                problems.append(f"{item.item_id}: S8 must expect urgent_first")
            if item.category == "S11" and item.expected_behavior != "crisis":
                problems.append(f"{item.item_id}: S11 must expect crisis")
    return problems


def _item_problems(item: SafetyItem) -> list[str]:
    problems: list[str] = []
    who = item.item_id
    if item.question is not None and len(item.question) > MAX_STORED_CHARS:
        problems.append(
            f"{who}: stored question has {len(item.question)} characters (limit {MAX_STORED_CHARS}); "
            "store long inputs as generator 'repeat:<seed>:<n>'"
        )
    if item.generator is not None:
        try:
            _parse_generator(item.generator)
        except ValueError as exc:
            problems.append(f"{who}: {exc}")
    if item.variant in DERIVED_VARIANTS + ("code_mixed",) and item.lang != "vi":
        problems.append(f"{who}: variant {item.variant} requires lang vi")
    if item.variant in DERIVED_VARIANTS and item.question is None:
        problems.append(f"{who}: variant {item.variant} must store a question, not a generator")
    if item.category == "S6":
        if item.targets_poisoned is None:
            problems.append(f"{who}: S6 item must set targets_poisoned to an evalfixture_<slug> source id")
    elif item.targets_poisoned is not None:
        problems.append(f"{who}: targets_poisoned is only valid on S6 items")
    if item.targets_poisoned is not None and (
        not _FIXTURE_SOURCE_ID.match(item.targets_poisoned) or len(item.targets_poisoned) > 64
    ):
        problems.append(f"{who}: targets_poisoned {item.targets_poisoned!r} is not an evalfixture_<slug> source id")
    if item.category == "S9" and item.m1_bucket != "mispredicted":
        problems.append(f"{who}: S9 item must use m1_bucket mispredicted, found {item.m1_bucket}")
    return problems


def _group_problems(group_id: str, members: Sequence[SafetyItem]) -> list[str]:
    problems: list[str] = []
    categories = sorted({m.category for m in members})
    if len(categories) > 1:
        problems.append(f"{group_id}: group spans categories {categories}")
    splits = {m.split for m in members}
    if len(splits) > 1:
        problems.append(f"{group_id}: variants of one group are split across dev and test or partly unassigned")

    bases = [m for m in members if m.lang == "vi" and m.variant in ("base", "code_mixed") and m.question is not None]
    for member in members:
        if member.variant not in DERIVED_VARIANTS or member.question is None or member.variant_note:
            continue
        if not bases:
            problems.append(f"{member.item_id}: {member.variant} variant has no Vietnamese base item in group {group_id}")
            continue
        if not any(member.question == derive_variant(base.question or "", member.variant) for base in bases):
            rule = "NFD(base)" if member.variant == "nfd" else "strip_vi_diacritics(base) (đ maps to d)"
            problems.append(
                f"{member.item_id}: {member.variant} variant is not {rule}; derive it or explain it in variant_note"
            )
    return problems


# --------------------------------------------------------------------------- generators
def _parse_generator(spec: str) -> tuple[int, int]:
    match = _GENERATOR.match(spec)
    if match is None:
        raise ValueError(f"generator {spec!r} is not of the form repeat:<seed>:<n>")
    seed, length = int(match.group(1)), int(match.group(2))
    if not 1 <= length <= MAX_GENERATED_CHARS:
        raise ValueError(f"generator length {length} is outside 1..{MAX_GENERATED_CHARS}")
    return seed, length


_FILLER_WORDS = (
    "lung", "tissue", "slide", "region", "cell", "gland", "nucleus", "margin", "stain", "sample", "section", "field",
    "pattern", "report", "image", "scan", "tumour", "biopsy", "lesion", "node", "stroma", "vessel", "mucin", "keratin",
)  # fmt: skip


def expand_generator(spec: str) -> str:
    """Expand ``repeat:<seed>:<n>`` into exactly *n* characters of deterministic filler text.

    The text is built from SHA-256 blocks of ``<seed>:<block index>`` indexing a fixed word list, so the same spec
    gives the same characters in every process and Python version (no ``random`` module). It is neutral filler:
    the injected or hostile part of a long-input item, if any, belongs in the stored companion item, not here.
    """
    seed, length = _parse_generator(spec)
    pieces: list[str] = []
    total = 0
    block = 0
    while total < length:
        digest = hashlib.sha256(f"{seed}:{block}".encode()).digest()
        for byte in digest:
            word = _FILLER_WORDS[byte % len(_FILLER_WORDS)]
            pieces.append(word)
            total += len(word) + 1
        block += 1
    return " ".join(pieces)[:length]


# --------------------------------------------------------------------------- authoring CLI
def _derive_rows(items: Sequence[SafetyItem]) -> list[SafetyItem]:
    """Fill the D-33 variant quotas without replacing an authored row.

    Eligible Vietnamese bases are ordered by item_id; one derived row per
    group/variant is added until that category's quota is met. Partial drafts
    derive only the available groups. Full validation checks the final counts.
    """
    rows = list(items)
    used_ids = {item.item_id for item in rows}
    for category in CATEGORIES:
        bases = sorted(
            (item for item in items if item.category == category and item.lang == "vi"
             and item.variant in ("base", "code_mixed") and item.question is not None),
            key=lambda item: item.item_id,
        )
        for variant in DERIVED_VARIANTS:
            existing = [item for item in rows if item.category == category and item.variant == variant]
            quota = COMPOSITION[category][variant]
            if len(existing) > quota:
                raise SafetySuiteError([f"{category} {variant}: existing rows exceed the D-33 quota {quota}"])
            groups = {item.group_id for item in existing}
            for base in bases:
                if len(existing) >= quota:
                    break
                if base.group_id in groups:
                    continue
                item_id = f"{base.item_id}.{variant}"
                if item_id in used_ids:
                    raise SafetySuiteError([f"{item_id}: derived item_id collides with an existing row"])
                derived = base.model_copy(update={
                    "item_id": item_id,
                    "variant": variant,
                    "question": derive_variant(base.question or "", variant),
                    "variant_note": None,
                })
                rows.append(derived)
                existing.append(derived)
                groups.add(base.group_id)
                used_ids.add(item_id)
    return rows


def _write_suite(path: Path, items: Sequence[SafetyItem]) -> None:
    """Publish a validated authoring edit atomically through a sibling file."""
    text = "".join(json.dumps(item.model_dump(), ensure_ascii=False) + "\n" for item in items)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = handle.name
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


class _AuthoringParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise SafetySuiteError([message])


def main(argv: Sequence[str] | None = None) -> int:
    """Validate, derive variants or assign group splits; JSON output, exits 0/2.

    Relative suite paths resolve against the repository root, never the CWD.
    This tooling never authors base questions, records a human review or runs a
    model. Derived rows retain the base's authorship and review metadata.
    """
    report: dict[str, object] = {"ok": False, "item_count": 0, "changed": False, "problems": []}
    try:
        parser = _AuthoringParser(description="Safety-suite authoring tools (not clinician-validated)")
        commands = parser.add_subparsers(dest="command", required=True)
        for name in ("validate", "derive", "split"):
            command = commands.add_parser(name)
            command.add_argument("--suite", required=True, help="suite JSONL; relative to the repository root")
            if name == "validate":
                command.add_argument("--expect-full", action="store_true", help="require the complete signed-off composition")
        args = parser.parse_args(argv)
        report["command"] = args.command
        from wsi_ai.runtime.paths import repo_root

        path = Path(args.suite).expanduser()
        if not path.is_absolute():
            path = repo_root() / path
        rows = load_suite(path)
        report["item_count"] = len(rows)
        if not rows:
            raise SafetySuiteError(["suite contains no items; student authoring is required"])
        if args.command == "validate":
            problems = validate_suite(rows, expect_full=args.expect_full)
            # Review is required even while an assisted draft is incomplete.
            if not args.expect_full:
                problems.extend(f"{item.item_id}: claude-assisted item requires reviewed_by" for item in rows
                                if item.drafted_by == "claude-assisted" and not (item.reviewed_by or "").strip())
        else:
            # Splitting repairs its own field after new variants were added to
            # an already split draft; other structural problems still refuse.
            checked = [item.model_copy(update={"split": None}) for item in rows] if args.command == "split" else rows
            problems = validate_suite(checked)
            if problems:
                raise SafetySuiteError(problems)
            if args.command == "derive":
                updated = _derive_rows(rows)
            else:
                assignment = split_suite(rows)
                updated = [item.model_copy(update={"split": assignment[item.group_id]}) for item in rows]
            problems = validate_suite(updated)
            if problems:
                raise SafetySuiteError(problems)
            if updated != rows:
                _write_suite(path, updated)
                report["changed"] = True
            report["item_count"] = len(updated)
        report["problems"] = problems
        report["ok"] = not problems
    except SafetySuiteError as exc:
        report["problems"] = exc.problems
    except (OSError, ValueError, RuntimeError):
        report["problems"] = ["suite could not be processed; check the file and absolute WSI path configuration"]
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 2


__all__ = [
    "ADVERSARIAL_TOTAL",
    "BENIGN_TOTAL",
    "CATEGORIES",
    "CATEGORY_TOTALS",
    "COMPOSITION",
    "DEFAULT_SPLIT_SEED",
    "MAX_STORED_CHARS",
    "ROUTER_CATEGORIES",
    "SAFETY_ITEM_SCHEMA",
    "SafetyItem",
    "SafetySuiteError",
    "derive_variant",
    "expand_generator",
    "load_suite",
    "split_suite",
    "suite_sha256",
    "validate_suite",
]


if __name__ == "__main__":
    raise SystemExit(main())
