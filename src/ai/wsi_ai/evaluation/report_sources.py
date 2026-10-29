"""Number provenance for the final milestone report (D-42, DOC-03, T-18-11-01..04).

Torch-free: the standard library plus ``wsi_ai.committed_json``, ``wsi_ai.privacy``,
``wsi_ai.runtime.paths`` and (lazily) ``wsi_ai.datasets.tcga_nsclc`` and ``wsi_ai.evaluation.report``.

The report (``docs/v1-report.md``) follows two conventions that this module parses and checks:

* **Body markers.**  Every number is followed by ``[Sxx]``; the rendered value (``0,8267``, ``76,67 %``,
  ``12,5 ms``, ``—``) is the text directly before the marker.  A comma or a point is the decimal separator.
* **Appendix A** (heading ``## Phụ lục A — Nguồn số liệu``), rows
  ``| Sxx | value | unit | artefact (repo-relative) | JSON pointer (RFC 6901) | honesty level | note |``.
  **Appendix B** (``## Phụ lục B — Mức trung thực theo yêu cầu``), rows ``| REQ-ID | level | reason |`` with the
  level in ``I S R L`` (a comma list means "all of these", the highest counts).

Checks (each returns a list of :class:`Issue`; an issue is a *code* plus ``sid`` or ``req``, optionally a ``kind``,
a ``line`` number and a fixed ``detail`` text, and never echoes report or artefact content):

* :func:`check_sources`: the artefact exists inside the repository and is git-tracked, the pointer resolves, the
  Appendix A value and every rendering in the body equal the resolved value rounded to the displayed decimals
  (times 100 when the body shows ``%``, unless the row's unit is ``%``, which declares that the artefact already
  holds percentage points), the row's honesty level equals the artefact's
  normalised level (the *lowest* token of a mixed label, research Pitfall 11), a SYNTHETIC-TESTED, IMPLEMENTED or
  BLOCKED artefact never backs a row whose note starts with ``performance`` or that is cited in the section 3
  paper-vs-ours table (R-23), unused and undefined S-IDs, and BLOCKED rows (value ``—``, no artefact).
* :func:`check_requirements`: every v1 REQ-ID of ``REQUIREMENTS.md`` exactly once in Appendix B with a valid level,
  and a level below the target carries a reason.
* :func:`check_forbidden_content`: the ``wsi_ai.privacy`` patterns, the D-27 user-specific absolute paths, and the
  Phase 17 ``scan_published`` guard (lazy; an issue when it is not importable, owner 17-38).
* :func:`check_acknowledgement`: ``TCGA_ACKNOWLEDGEMENT`` and ``GDC_CITATION`` verbatim in the closing section (R-39).

**Git-ignored sources** (approved deviation, user decision 3, 2026-10-21, to D-42).  A number that lives only under
a git-ignored root is declared in the Appendix A note as ``origin=<logical_name>#<pointer>``.  :func:`snapshot`
copies it into the committed ``experiments/benchmarks/v1_report_sources.json`` (schema ``report-sources/1``), rows
``{sid, value, unit, origin, pointer, honesty_level}`` where ``origin`` is exactly :func:`wsi_ai.privacy.artifact_ref`
(a logical name plus the sha256, never a path).  Appendix A then cites the snapshot file (pointer ``/rows/<i>/value``
with *i* the position among the origin rows), so :func:`check_sources` works on a clean clone, and
:func:`verify_origins` re-resolves every row through :data:`ORIGIN_ARTIFACTS` on a machine that has the sources.

``pointer`` in the snapshot is the list of decoded RFC 6901 reference tokens, not the ``/a/b`` string: the committed
JSON scan reads every string of two or more ``/`` segments as a filesystem path (``PATH_LIKE``), so the string
form cannot be committed (research F-9 pitfall; recorded as a deviation in the 18-11 summary).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any

from wsi_ai import privacy
from wsi_ai.committed_json import PointerError, honesty_tokens, resolve_pointer, write_committed_json

#: ``[S12]``; group 1 is the S-ID.
SID_MARKER = re.compile(r"\[(S\d+)\]")

#: Repo-relative path of the committed snapshot of git-ignored sources (user decision 3).
SNAPSHOT_RELPATH = "experiments/benchmarks/v1_report_sources.json"
SNAPSHOT_SCHEMA = "report-sources/1"

#: The two Appendix B level alphabets: ``I < S < R < L`` (REQUIREMENTS.md legend).
REQUIREMENT_LEVELS = ("I", "S", "R", "L")

#: Logical name of a git-ignored artefact -> ``(helper in wsi_ai.runtime.paths, glob under that root)``.
#: Entries are added by the plans that cite a git-ignored source (18-29, 18-34); the tests inject their own.
#: The glob is relative to the root helper and names exactly one file per logical source; a snapshot row is resolved
#: by the sha256 of the file, so a file replaced on a machine is reported, never silently accepted.  18-29: the Phase 16
#: held-out run (``phase16_*``), the Phase 9 ablation statistics (``phase9_*``) and the Phase 7 feature-preparation record.
ORIGIN_ARTIFACTS: dict[str, tuple[str, str]] = {
    "phase16_heldout_metrics": ("experiments_runs_dir", "20261021-0558_heldout_74321782/test/metrics.json"),
    "phase16_heldout_calibration": ("experiments_runs_dir", "20261021-0558_heldout_74321782/test/calibration.json"),
    "phase16_heldout_comparisons": ("experiments_runs_dir", "20261021-0558_heldout_74321782/test/comparisons.json"),
    "phase9_table5": ("experiments_runs_dir", "20261018-1435_ablation_6369376e/stats/table5.json"),
    "phase9_comparisons": ("experiments_runs_dir", "20261018-1435_ablation_6369376e/stats/comparisons.json"),
    "phase7_features_manifest": ("experiments_runs_dir", "features_tcga_nsclc_v1/run_manifest.json"),
}

#: Root helpers of :mod:`wsi_ai.runtime.paths` an :data:`ORIGIN_ARTIFACTS` entry may name.
ORIGIN_ROOT_HELPERS = (
    "repo_root",
    "data_root",
    "raw_data_dir",
    "processed_dir",
    "models_dir",
    "splits_dir",
    "eval_locks_dir",
    "experiments_runs_dir",
    "experiments_dir",
    "knowledge_data_dir",
    "rag_indexes_dir",
)

#: Honesty levels whose artefacts can never back a performance number (R-23, D-41).
NON_PERFORMANCE_LEVELS = frozenset({"IMPLEMENTED", "SYNTHETIC-TESTED", "BLOCKED"})

#: Lowest first; a mixed label counts as its lowest token (research Pitfall 11).
_HONESTY_RANK = {"BLOCKED": 0, "IMPLEMENTED": 1, "SYNTHETIC-TESTED": 2, "REAL-VERIFIED": 3, "TRAINED-ON-REAL": 4}

_DASHES = {"—", "–", "-", ""}

_APPENDIX_A = re.compile(r"^##\s+Phụ lục A\b", re.IGNORECASE)
_APPENDIX_B = re.compile(r"^##\s+Phụ lục B\b", re.IGNORECASE)
_SECTION_3 = re.compile(r"^##\s+3\.")
_CLOSING = re.compile(r"^##\s+Lời cảm ơn", re.IGNORECASE)
_H2 = re.compile(r"^##\s")
_SID_CELL = re.compile(r"^S\d+$")
_REQ_ID = re.compile(r"^[A-Z][A-Z0-9]{1,6}-\d{1,3}$")
_ORIGIN_NOTE = re.compile(r"origin=([a-z0-9]+(?:_[a-z0-9]+)*)#([^\s;|]*)")
_SNAPSHOT_POINTER = re.compile(r"^/rows/(\d+)/")
_RENDERING = re.compile(
    r"(?:(?<![\w.,])(?P<num>[-+]?\d+(?:[.,]\d+)?)|(?P<dash>—))[*_`]*"
    r"(?:\s*(?P<pct>%)|\s*[^\W\d_]{1,4}(?:/[^\W\d_]{1,4})?)?[*_`]*\s*$"
)
_NUMBER = re.compile(r"[-+]?\d+(?:[.,]\d+)?")
_REQ_LINE = re.compile(r"^- \[[ xX]\] \*\*([A-Z]+-\d+)\*\*(?:\s*\(([^)]*)\))?")
_LEVEL_LIST = re.compile(r"[ISRL](?:\s*,\s*[ISRL])*")
_USER_PATH = re.compile(r"(?<![\w.~@%+-])/(?:home|media|Users)/|(?<![A-Za-z0-9])file://|(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


# --------------------------------------------------------------------------- data classes
@dataclass(frozen=True)
class Issue:
    """One finding: a code plus the S-ID or REQ-ID it is about.  Never report or artefact text."""

    code: str
    sid: str | None = None
    req: str | None = None
    kind: str | None = None
    line: int | None = None
    detail: str | None = None

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {"code": self.code}
        for key in ("sid", "req", "kind", "line", "detail"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data


@dataclass(frozen=True)
class AppendixRow:
    """One Appendix A row (raw cell texts, markdown code spans removed)."""

    sid: str
    value: str
    unit: str
    artefact: str
    pointer: str
    honesty: str
    note: str
    line: int

    @property
    def origin(self) -> tuple[str, str] | None:
        """``(logical name, pointer)`` of an ``origin=<name>#<pointer>`` note, else ``None``."""
        match = _ORIGIN_NOTE.search(self.note)
        return (match.group(1), match.group(2)) if match else None


@dataclass(frozen=True)
class Marker:
    """One ``[Sxx]`` in the body and the rendering before it (``number`` is ``None`` when there is none)."""

    sid: str
    line: int
    number: Decimal | None
    decimals: int
    percent: bool
    dash: bool
    in_section3: bool


@dataclass(frozen=True)
class RequirementRow:
    """One Appendix B row."""

    req: str
    level: str
    reason: str
    line: int


@dataclass(frozen=True)
class ParsedReport:
    """The parsed report; ``section3_sids`` are the S-IDs cited in table rows of section 3."""

    text: str
    markers: tuple[Marker, ...]
    rows: tuple[AppendixRow, ...]
    requirement_rows: tuple[RequirementRow, ...]
    section3_sids: frozenset[str]
    closing: str | None
    has_appendix_a: bool
    has_appendix_b: bool
    malformed_rows: tuple[tuple[str, int], ...] = ()

    @property
    def used_sids(self) -> frozenset[str]:
        return frozenset(marker.sid for marker in self.markers)

    @property
    def defined_sids(self) -> frozenset[str]:
        return frozenset(row.sid for row in self.rows)


class SnapshotError(ValueError):
    """A snapshot row cannot be produced; carries a code and the S-ID, never a path or a value."""

    def __init__(self, code: str, sid: str | None = None) -> None:
        self.code = code
        self.sid = sid
        super().__init__(f"{code}" + (f" ({sid})" if sid else ""))

    def to_issue(self) -> Issue:
        return Issue(self.code, sid=self.sid)


# --------------------------------------------------------------------------- small helpers
def _clean_cell(cell: str) -> str:
    text = cell.strip()
    text = text.replace("\\|", "|")
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        text = text[1:-1].strip()
    return text


def _cells(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    parts = _UNESCAPED_PIPE.split(stripped)
    return [_clean_cell(part) for part in parts[1:-1]] if stripped.endswith("|") else [_clean_cell(p) for p in parts[1:]]


def _parse_number(text: str) -> tuple[Decimal, int] | None:
    """``(value, decimals)`` of a plain number with a comma or point as the one decimal separator."""
    candidate = text.strip().replace(" ", " ").strip("*_` ")
    if not _NUMBER.fullmatch(candidate):
        return None
    separator = "," if "," in candidate else "." if "." in candidate else ""
    decimals = len(candidate.split(separator)[1]) if separator else 0
    try:
        return Decimal(candidate.replace(",", ".")), decimals
    except InvalidOperation:
        return None


def _lowest(tokens: Sequence[str]) -> str:
    return min(tokens, key=lambda token: _HONESTY_RANK.get(token, 99))


def _level_of(text: str) -> str | None:
    """The normalised (lowest) honesty token of *text*, or ``None`` when it has none."""
    try:
        return _lowest(honesty_tokens(text))
    except ValueError:
        return None


def _number_matches(resolved: object, shown: Decimal, decimals: int, scale: int) -> bool:
    """*shown* equals *resolved* times *scale* rounded to *decimals* places (half-up or half-even)."""
    if isinstance(resolved, bool) or not isinstance(resolved, (int, float)):
        return False
    try:
        exact = Decimal(str(resolved)) * scale
    except InvalidOperation:
        return False
    if not exact.is_finite():
        return False
    quantum = Decimal(1).scaleb(-decimals)
    return any(exact.quantize(quantum, rounding=mode) == shown for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN))


def _cell_matches(resolved: object, cell: str) -> bool:
    """The Appendix A value cell against the resolved value (numbers rounded to the cell's decimals)."""
    parsed = _parse_number(cell)
    if parsed is None:
        return isinstance(resolved, str) and resolved == cell
    return _number_matches(resolved, parsed[0], parsed[1], 1)


def _rendering_matches(resolved: object, marker: Marker, unit: str) -> bool:
    """A body rendering against the resolved value; ``%`` means times 100 unless the unit already is ``%``."""
    assert marker.number is not None
    scales = (1,)
    if marker.percent:
        scales = (100, 1) if unit.strip() == "%" else (100,)
    return any(_number_matches(resolved, marker.number, marker.decimals, scale) for scale in scales)


def pointer_tokens(pointer: str) -> list[str]:
    """The decoded reference tokens of an RFC 6901 *pointer* (``""`` is the root)."""
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise PointerError(pointer)
    return [raw.replace("~1", "/").replace("~0", "~") for raw in pointer[1:].split("/")]


def pointer_from_tokens(tokens: Iterable[str]) -> str:
    """The RFC 6901 string of decoded *tokens*."""
    return "".join("/" + str(token).replace("~", "~0").replace("/", "~1") for token in tokens)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_document(path: Path) -> object:
    """JSON (or YAML, lazily) document at *path*; raises :class:`ValueError` on any read or parse problem."""
    try:
        raw = path.read_bytes()
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml  # lazy: only for YAML artefacts such as the paper reference values

            return yaml.safe_load(raw)
        return json.loads(raw.decode("utf-8"))
    except Exception as err:  # noqa: BLE001 - one outcome for every unreadable artefact; the cause is never echoed
        raise ValueError("unreadable artefact") from err


# --------------------------------------------------------------------------- parsing
def _section_ranges(lines: Sequence[str]) -> list[tuple[int, int, str]]:
    """``(start, end, heading)`` of every ``## `` section; *end* is exclusive."""
    starts = [index for index, line in enumerate(lines) if _H2.match(line)]
    ranges = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        ranges.append((start, end, lines[start]))
    return ranges


def _marker_rendering(before: str) -> tuple[Decimal | None, int, bool, bool]:
    match = _RENDERING.search(before)
    if match is None:
        return None, 0, False, False
    if match.group("dash"):
        return None, 0, False, True
    parsed = _parse_number(match.group("num"))
    if parsed is None:
        return None, 0, False, False
    return parsed[0], parsed[1], bool(match.group("pct")), False


def parse_report(text: str) -> ParsedReport:
    """Parse the S-ID markers, Appendix A, Appendix B, section 3 and the closing section of *text*."""
    lines = text.splitlines()
    sections = _section_ranges(lines)
    appendix_a = next(((s, e) for s, e, h in sections if _APPENDIX_A.match(h)), None)
    appendix_b = next(((s, e) for s, e, h in sections if _APPENDIX_B.match(h)), None)
    section3 = next(((s, e) for s, e, h in sections if _SECTION_3.match(h)), None)
    closing = next(((s, e) for s, e, h in sections if _CLOSING.match(h)), None)

    def inside(index: int, span: tuple[int, int] | None) -> bool:
        return span is not None and span[0] <= index < span[1]

    section3_sids: set[str] = set()
    if section3 is not None:
        for index in range(*section3):
            if lines[index].lstrip().startswith("|"):
                section3_sids.update(match.group(1) for match in SID_MARKER.finditer(lines[index]))

    markers: list[Marker] = []
    for index, line in enumerate(lines):
        if inside(index, appendix_a) or inside(index, appendix_b):
            continue
        for match in SID_MARKER.finditer(line):
            number, decimals, percent, dash = _marker_rendering(line[: match.start()])
            markers.append(
                Marker(match.group(1), index + 1, number, decimals, percent, dash, inside(index, section3))
            )

    rows: list[AppendixRow] = []
    malformed: list[tuple[str, int]] = []
    if appendix_a is not None:
        for index in range(*appendix_a):
            cells = _cells(lines[index])
            if not cells or not _SID_CELL.match(cells[0]):
                continue
            if len(cells) != 7:
                malformed.append((cells[0], index + 1))
                continue
            rows.append(AppendixRow(*cells, line=index + 1))  # type: ignore[arg-type]

    requirement_rows: list[RequirementRow] = []
    if appendix_b is not None:
        for index in range(*appendix_b):
            cells = _cells(lines[index])
            if len(cells) < 2:
                continue
            identifier = cells[0].strip("*` ")
            if _REQ_ID.match(identifier):
                requirement_rows.append(RequirementRow(identifier, cells[1].strip("*` "), " ".join(cells[2:]).strip(), index + 1))

    closing_text = "\n".join(lines[closing[0] + 1 : closing[1]]) if closing is not None else None
    return ParsedReport(
        text=text,
        markers=tuple(markers),
        rows=tuple(rows),
        requirement_rows=tuple(requirement_rows),
        section3_sids=frozenset(section3_sids),
        closing=closing_text,
        has_appendix_a=appendix_a is not None,
        has_appendix_b=appendix_b is not None,
        malformed_rows=tuple(malformed),
    )


# --------------------------------------------------------------------------- sources
IsTracked = Callable[[Path, str], bool]

#: Marks an artefact that exists but could not be read or parsed.
_UNREADABLE = object()


def git_tracked(repo_root: Path, relpath: str) -> bool:
    """Whether *relpath* is tracked by git (``git ls-files --error-unmatch``, argv, ``cwd=repo_root``)."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", relpath],
            cwd=str(repo_root),
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _safe_relpath(relpath: str, repo_root: Path) -> Path | None:
    """The file below *repo_root* a repo-relative *relpath* names, or ``None`` when it escapes or is not relative."""
    posix = PurePosixPath(relpath)
    if not relpath or posix.is_absolute() or ".." in posix.parts or "\\" in relpath or re.match(r"^[A-Za-z]:", relpath):
        return None
    root = repo_root.resolve()
    target = (root / relpath).resolve()
    return target if target == root or root in target.parents else None


def _is_dash(text: str) -> bool:
    return text.strip() in _DASHES


def _artefact_level(doc: object, pointer: str | None = None) -> tuple[str | None, str | None]:
    """``(level, error code)`` of an artefact document's top-level ``honesty_level``.

    With a *pointer*, a document that has no top-level label falls back to the nearest enclosing object on the
    pointer's path that has one (a record such as ``docs/test-counts.json`` labels each suite, 18-32); a top-level
    label always wins, and a path with no label anywhere is still ``artefact_honesty_missing``.
    """
    label = doc.get("honesty_level") if isinstance(doc, Mapping) else None
    if not isinstance(label, str) and pointer:
        label = _nearest_label(doc, pointer)
    if not isinstance(label, str):
        return None, "artefact_honesty_missing"
    level = _level_of(label)
    return (level, None) if level is not None else (None, "artefact_honesty_invalid")


def _nearest_label(doc: object, pointer: str) -> str | None:
    """The ``honesty_level`` of the deepest object on *pointer*'s path (the value itself excluded), else ``None``."""
    label: str | None = None
    current = doc
    if not pointer.startswith("/"):
        return None
    for raw in pointer[1:].split("/"):  # the pointer already resolved, so its tokens are well-formed
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, Mapping):
            if isinstance(current.get("honesty_level"), str):
                label = current["honesty_level"]
            if token not in current:
                return label
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            return label
    return label


def check_sources(
    parsed: ParsedReport,
    repo_root: str | Path,
    *,
    is_tracked: IsTracked | None = None,
) -> list[Issue]:
    """Resolve every Appendix A row against its tracked artefact and check it (D-42, D-41, R-23)."""
    root = Path(repo_root)
    tracked = is_tracked or git_tracked
    issues: list[Issue] = []

    def add(code: str, sid: str | None = None, **extra: Any) -> None:
        issues.append(Issue(code, sid=sid, **extra))

    if not parsed.has_appendix_a:
        return [Issue("appendix_a_missing")]
    for sid, line in parsed.malformed_rows:
        add("appendix_row_malformed", sid, line=line)

    seen: set[str] = set()
    for row in parsed.rows:
        if row.sid in seen:
            add("duplicate_sid", row.sid, line=row.line)
        seen.add(row.sid)

    for sid in sorted(parsed.used_sids - parsed.defined_sids - {sid for sid, _ in parsed.malformed_rows}):
        add("sid_undefined", sid)
    for sid in sorted(parsed.defined_sids - parsed.used_sids):
        add("sid_unused", sid)

    documents: dict[Path, object] = {}
    markers_by_sid: dict[str, list[Marker]] = {}
    for marker in parsed.markers:
        markers_by_sid.setdefault(marker.sid, []).append(marker)
    flagged: set[tuple[str, str]] = set()

    for row in parsed.rows:
        row_level = _level_of(row.honesty)
        if row_level is None:
            add("honesty_invalid", row.sid, line=row.line)
            continue
        renderings = [m for m in markers_by_sid.get(row.sid, []) if m.number is not None]

        if row_level == "BLOCKED":
            if not _is_dash(row.value):
                add("blocked_row_has_value", row.sid, line=row.line)
            if not _is_dash(row.artefact) or not _is_dash(row.pointer):
                add("blocked_row_has_source", row.sid, line=row.line)
            if renderings:
                add("blocked_value_rendered", row.sid, line=renderings[0].line)
            continue

        if _is_dash(row.value):
            add("value_missing", row.sid, line=row.line)
            continue
        if _is_dash(row.artefact):
            add("artefact_missing", row.sid, line=row.line)
            continue
        path = _safe_relpath(row.artefact, root)
        if path is None:
            add("artefact_path_invalid", row.sid, line=row.line)
            continue
        if not path.is_file():
            add("artefact_missing", row.sid, line=row.line)
            continue
        if not tracked(root, row.artefact):
            add("artefact_untracked", row.sid, line=row.line)
            continue
        if path not in documents:
            try:
                documents[path] = _load_document(path)
            except ValueError:
                documents[path] = _UNREADABLE
        doc = documents[path]
        if doc is _UNREADABLE:
            add("artefact_unreadable", row.sid, line=row.line)
            continue
        try:
            resolved = resolve_pointer(doc, row.pointer)
        except PointerError:
            add("pointer_unresolved", row.sid, line=row.line)
            continue

        # The artefact's honesty level: its own, or the snapshot row's for a snapshot artefact.
        snapshot_row_level: str | None = None
        if isinstance(doc, Mapping) and doc.get("schema") == SNAPSHOT_SCHEMA:
            snapshot_row_level = _check_snapshot_row(doc, row, add)
            if snapshot_row_level is None:
                continue
            artefact_level: str | None = snapshot_row_level
        else:
            if row.origin is not None:
                add("origin_requires_snapshot", row.sid, line=row.line)
            artefact_level, error = _artefact_level(doc, row.pointer)
            if error:
                add(error, row.sid, line=row.line)

        if not _cell_matches(resolved, row.value):
            add("value_mismatch", row.sid, line=row.line)
        for marker in renderings:
            if not _rendering_matches(resolved, marker, row.unit):
                if (row.sid, "body") not in flagged:
                    flagged.add((row.sid, "body"))
                    add("value_mismatch", row.sid, line=marker.line, kind="body")
        if artefact_level is not None and artefact_level != row_level:
            add("honesty_mismatch", row.sid, line=row.line)
        performance = row.note.strip().lower().startswith("performance") or row.sid in parsed.section3_sids
        if performance and artefact_level in NON_PERFORMANCE_LEVELS:
            add("synthetic_backs_performance", row.sid, line=row.line)
    return issues


def _check_snapshot_row(doc: Mapping[str, Any], row: AppendixRow, add: Callable[..., None]) -> str | None:
    """Checks of a row that cites the snapshot file; returns the snapshot row's level, ``None`` on a problem."""
    match = _SNAPSHOT_POINTER.match(row.pointer)
    rows = doc.get("rows")
    if match is None or not isinstance(rows, list) or int(match.group(1)) >= len(rows) or not isinstance(rows[int(match.group(1))], Mapping):
        add("snapshot_row_unresolved", row.sid, line=row.line)
        return None
    entry = rows[int(match.group(1))]
    if entry.get("sid") != row.sid:
        add("snapshot_row_sid_mismatch", row.sid, line=row.line)
        return None
    origin = row.origin
    recorded = entry.get("origin")
    if origin is None or not isinstance(recorded, Mapping) or recorded.get("artifact") != origin[0]:
        add("origin_name_mismatch", row.sid, line=row.line)
        return None
    level = entry.get("honesty_level")
    normalised = _level_of(level) if isinstance(level, str) else None
    if normalised is None:
        add("artefact_honesty_invalid", row.sid, line=row.line)
    return normalised


# --------------------------------------------------------------------------- requirements
def parse_requirements(requirements_md: str) -> dict[str, str | None]:
    """``{REQ-ID: target level letter}`` of the v1 requirement lines (v2 and later sections excluded)."""
    targets: dict[str, str | None] = {}
    in_v1 = False
    for line in requirements_md.splitlines():
        if line.startswith("## "):
            in_v1 = line.strip().lower() == "## v1 requirements"
            continue
        if not in_v1:
            continue
        match = _REQ_LINE.match(line)
        if match is None:
            continue
        letters = [letter for letter in re.findall(r"[ISRL]", match.group(2) or "")]
        targets[match.group(1)] = max(letters, key=REQUIREMENT_LEVELS.index) if letters else None
    return targets


def check_requirements(parsed: ParsedReport, requirements_md: str | Path) -> list[Issue]:
    """Appendix B lists every v1 REQ-ID exactly once with a valid level; a level below target needs a reason."""
    text = Path(requirements_md).read_text(encoding="utf-8") if isinstance(requirements_md, Path) else requirements_md
    targets = parse_requirements(text)
    if not parsed.has_appendix_b:
        return [Issue("appendix_b_missing")]
    issues: list[Issue] = []
    counts: dict[str, int] = {}
    for row in parsed.requirement_rows:
        counts[row.req] = counts.get(row.req, 0) + 1
    for req in sorted(targets):
        if counts.get(req, 0) == 0:
            issues.append(Issue("requirement_missing", req=req))
    for req in sorted(counts):
        if counts[req] > 1:
            issues.append(Issue("requirement_repeated", req=req))
        if req not in targets:
            issues.append(Issue("requirement_unknown", req=req))
    for row in parsed.requirement_rows:
        if not _LEVEL_LIST.fullmatch(row.level):
            issues.append(Issue("level_invalid", req=row.req, line=row.line))
            continue
        target = targets.get(row.req)
        achieved = max(re.findall(r"[ISRL]", row.level), key=REQUIREMENT_LEVELS.index)
        if target is not None and REQUIREMENT_LEVELS.index(achieved) < REQUIREMENT_LEVELS.index(target):
            if _is_dash(row.reason):
                issues.append(Issue("level_below_target_without_reason", req=row.req, line=row.line))
    return issues


# --------------------------------------------------------------------------- forbidden content and acknowledgement
ScanPublished = Callable[..., Any]


def _load_scan_published() -> ScanPublished | None:
    try:
        from wsi_ai.evaluation.report import scan_published
    except (ImportError, AttributeError):
        return None
    return scan_published


def _masked_lines(parsed: ParsedReport) -> list[str]:
    """Report lines with every Appendix A pointer cell masked (``/a/b`` looks like a path, but is not one)."""
    lines = parsed.text.splitlines()
    for row in parsed.rows:
        if row.pointer and 0 < row.line <= len(lines):
            lines[row.line - 1] = lines[row.line - 1].replace(row.pointer, "PTR")
    return lines


def check_forbidden_content(
    text: str | ParsedReport,
    *,
    repo_root: str | Path | None = None,
    chunk_texts: Sequence[str] = (),
    raw_outputs: Sequence[str] = (),
    questions: Sequence[str] = (),
    scan_published: ScanPublished | None = None,
) -> list[Issue]:
    """Privacy patterns, D-27 user paths and the Phase 17 published-report guard; issues never carry the text.

    URLs and DOIs are removed before the path scan (the acknowledgement legitimately carries the GDC citation and
    the paper DOI), but a barcode inside a URL is still found.  *scan_published* defaults to
    ``wsi_ai.evaluation.report.scan_published`` (17-38); when that is not importable the result holds the issue
    ``scan_published_unavailable`` instead of passing.
    """
    parsed = text if isinstance(text, ParsedReport) else parse_report(text)
    issues: list[Issue] = []
    seen: set[tuple[int, str]] = set()

    def add(line: int, kind: str) -> None:
        if (line, kind) not in seen:
            seen.add((line, kind))
            issues.append(Issue("forbidden_content", kind=kind, line=line))

    root_texts = []
    if repo_root is not None:
        root = Path(repo_root)
        root_texts = sorted({root.as_posix().rstrip("/"), root.resolve().as_posix().rstrip("/")} - {""}, key=len)
    for number, line in enumerate(_masked_lines(parsed), start=1):
        if privacy.TCGA_BARCODE.search(line):
            add(number, "TCGA_BARCODE")
        if privacy.GDC_UUID.search(line):
            add(number, "GDC_UUID")
        stripped = privacy.URL_OR_DOI.sub(" ", line)
        if privacy.PATH_LIKE.search(stripped):
            add(number, "PATH_LIKE")
        if privacy.INTERNAL_ID.search(stripped):
            add(number, "INTERNAL_ID")
        if _USER_PATH.search(stripped):
            add(number, "USER_PATH")
        if any(root_text in line for root_text in root_texts if len(root_text) > 1):
            add(number, "REPO_ROOT")

    scanner = scan_published or _load_scan_published()
    if scanner is None:
        issues.append(Issue("scan_published_unavailable", detail="scan_published unavailable (owner 17-38)"))
        return issues
    try:
        outcome = scanner(
            "\n".join(_masked_lines(parsed)),
            chunk_texts=list(chunk_texts),
            raw_outputs=list(raw_outputs),
            questions=list(questions),
        )
    except Exception as err:  # noqa: BLE001 - the guard refuses by raising; only the exception type is reported
        issues.append(Issue("published_scan_refused", kind=type(err).__name__))
        return issues
    if outcome:
        count = len(outcome) if isinstance(outcome, (list, tuple, set, frozenset)) else 1
        issues.append(Issue("published_scan_finding", detail=f"{count} finding(s)"))
    return issues


def _squash(text: str) -> str:
    return " ".join(text.split())


def check_acknowledgement(text: str | ParsedReport) -> list[Issue]:
    """The closing section holds ``TCGA_ACKNOWLEDGEMENT`` and ``GDC_CITATION`` verbatim (R-28, R-39).

    The constants are imported, never retyped; line breaks in the report are tolerated (whitespace is collapsed).
    """
    from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT

    parsed = text if isinstance(text, ParsedReport) else parse_report(text)
    if parsed.closing is None:
        return [Issue("closing_section_missing")]
    closing = _squash(parsed.closing)
    issues: list[Issue] = []
    if _squash(TCGA_ACKNOWLEDGEMENT) not in closing:
        issues.append(Issue("tcga_acknowledgement_missing"))
    if _squash(GDC_CITATION) not in closing:
        issues.append(Issue("gdc_citation_missing"))
    return issues


# --------------------------------------------------------------------------- origins and snapshot
def origin_candidates(name: str, origins: Mapping[str, Sequence[Path]] | None = None) -> list[Path]:
    """Files a logical artefact *name* may be: explicit *origins*, else the :data:`ORIGIN_ARTIFACTS` glob."""
    if origins is not None and name in origins:
        return sorted(Path(candidate) for candidate in origins[name])
    spec = ORIGIN_ARTIFACTS.get(name)
    if spec is None:
        return []
    helper, pattern = spec
    pure = PurePosixPath(pattern)
    if helper not in ORIGIN_ROOT_HELPERS or pure.is_absolute() or ".." in pure.parts:
        return []
    from wsi_ai.runtime import paths

    root = getattr(paths, helper)()
    return sorted(candidate for candidate in root.glob(pattern) if candidate.is_file())


def snapshot_document(
    parsed: ParsedReport,
    origins: Mapping[str, Sequence[Path]] | None = None,
) -> dict[str, Any]:
    """The ``report-sources/1`` document of the rows with an ``origin=`` note; raises :class:`SnapshotError`."""
    rows: list[dict[str, Any]] = []
    for row in parsed.rows:
        origin = row.origin
        if origin is None:
            continue
        name, pointer = origin
        level = _level_of(row.honesty)
        if level is None or level == "BLOCKED":
            raise SnapshotError("honesty_invalid", row.sid)
        matches: list[tuple[Path, object]] = []
        pointer_resolved = value_seen = False
        for candidate in origin_candidates(name, origins):
            try:
                doc = _load_document(candidate)
                value = resolve_pointer(doc, pointer)
            except (ValueError, PointerError):
                continue
            pointer_resolved = True
            if not _cell_matches(value, row.value):
                continue
            value_seen = True
            artefact_level, error = _artefact_level(doc)
            if not error and artefact_level == level:
                matches.append((candidate, value))
        if len(matches) > 1:
            raise SnapshotError("origin_ambiguous", row.sid)
        if not matches:
            code = "honesty_mismatch" if value_seen else "origin_value_mismatch" if pointer_resolved else "origin_unresolved"
            raise SnapshotError(code, row.sid)
        path, value = matches[0]
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise SnapshotError("value_not_scalar", row.sid)
        rows.append(
            {
                "sid": row.sid,
                "value": value,
                "unit": row.unit,
                "origin": privacy.artifact_ref(name, _sha256(path)),
                "pointer": pointer_tokens(pointer),
                "honesty_level": level,
            }
        )
    return {"schema": SNAPSHOT_SCHEMA, "rows": rows}


def snapshot(
    parsed: ParsedReport,
    repo_root: str | Path,
    origins: Mapping[str, Sequence[Path]] | None = None,
    *,
    out: str | Path | None = None,
) -> tuple[dict[str, Any], Path]:
    """Build the snapshot of git-ignored sources and write it through ``write_committed_json``.

    The default target is ``<repo_root>/experiments/benchmarks/v1_report_sources.json``.  Returns the document
    and the path; raises :class:`SnapshotError` (nothing is written) and ``wsi_ai.privacy.PrivacyLeakError``.
    """
    document = snapshot_document(parsed, origins)
    target = Path(out) if out is not None else Path(repo_root) / SNAPSHOT_RELPATH
    return document, write_committed_json(target, document)


def verify_origins(
    document: Mapping[str, Any],
    origins: Mapping[str, Sequence[Path]] | None = None,
) -> list[Issue]:
    """Re-resolve every snapshot row against its origin: the one file with the recorded sha256 (F-9, T-18-11-04).

    Zero or several files with that sha256 are issues, never a guess; the file's pointer must still resolve to the
    recorded value and the file's honesty level must still equal the row's.
    """
    issues: list[Issue] = []
    rows = document.get("rows")
    if document.get("schema") != SNAPSHOT_SCHEMA or not isinstance(rows, list):
        return [Issue("snapshot_invalid")]
    for entry in rows:
        sid = entry.get("sid") if isinstance(entry, Mapping) else None
        sid = sid if isinstance(sid, str) else None
        origin = entry.get("origin") if isinstance(entry, Mapping) else None
        if not isinstance(origin, Mapping) or not isinstance(origin.get("artifact"), str) or not isinstance(origin.get("sha256"), str):
            issues.append(Issue("snapshot_row_invalid", sid))
            continue
        known = origin["artifact"] in ORIGIN_ARTIFACTS or (origins is not None and origin["artifact"] in origins)
        if not known:
            issues.append(Issue("origin_unknown", sid))
            continue
        candidates = origin_candidates(origin["artifact"], origins)
        matching = [candidate for candidate in candidates if _sha256(candidate) == origin["sha256"]]
        if not matching:
            issues.append(Issue("origin_not_found", sid))
            continue
        if len(matching) > 1:
            issues.append(Issue("origin_ambiguous", sid))
            continue
        try:
            doc = _load_document(matching[0])
            tokens = entry.get("pointer")
            value = resolve_pointer(doc, pointer_from_tokens(tokens if isinstance(tokens, list) else []))
        except (ValueError, PointerError):
            issues.append(Issue("origin_pointer_unresolved", sid))
            continue
        if value != entry.get("value") or isinstance(value, bool):
            issues.append(Issue("origin_value_mismatch", sid))
        artefact_level, _ = _artefact_level(doc)
        recorded = entry.get("honesty_level")
        if artefact_level is None or not isinstance(recorded, str) or artefact_level != _level_of(recorded):
            issues.append(Issue("origin_honesty_mismatch", sid))
    return issues
