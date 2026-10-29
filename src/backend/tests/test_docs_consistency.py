"""DOC-02 (D-27, 18-24): the docs match the code, enforced by the backend suite.

Torch-free.  The tests read only ``docs/*.md``, ``README.md``, ``AGENTS.md`` and ``experiments/README.md`` and the
code they are compared with; never ``.planning/`` and never ``.env*``.  This module holds the shared helpers (the
repository root, a markdown-table parser and a by-path script loader) and the first two tests; later Phase 18 plans
add their tests to the same file and reuse the helpers.

* ``test_every_api_route_is_documented``: the set of ``(METHOD, path)`` of ``app.openapi()["paths"]`` equals the rows
  of the ARCHITECTURE section 4 API table.  The OpenAPI document is the source, never ``app.routes``: the routers are
  included with the prefix ``/api`` and the route list does not flatten them on this FastAPI version, so a walk over it
  would see almost nothing and still pass (18-PATTERNS discrepancy 1; same reason as ``test_no_path_leaks.py``).
* ``test_architecture_lists_every_wsi_ai_package``: every ``wsi_ai`` package directory and every top-level module has a
  row in the ARCHITECTURE section 2 package table (with its torch column), and no row names something that is gone.
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[3]
DOCS = REPO / "docs"
ARCHITECTURE = DOCS / "ARCHITECTURE.md"
WSI_AI = REPO / "src" / "ai" / "wsi_ai"
SCRIPTS = REPO / "src" / "backend" / "scripts"

#: The only methods an OpenAPI path item can carry that are operations (the rest are ``parameters`` and the like).
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")

#: ``## 4. API contracts`` style heading of a numbered ARCHITECTURE section.
_SECTION_HEADING = re.compile(r"^## (\d+)\. .*$", re.MULTILINE)
_ANY_H2 = re.compile(r"^## .*$", re.MULTILINE)
_TABLE_SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")


# --------------------------------------------------------------------------- helpers
@dataclass(frozen=True)
class MarkdownTable:
    """One pipe table: the header cells and the body rows, every cell stripped."""

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def split_row(line: str) -> list[str]:
    """Cells of one ``| a | b |`` row; a pipe inside backticks is not a separator."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    cells: list[str] = []
    current: list[str] = []
    in_code = False
    for char in body:
        if char == "`":
            in_code = not in_code
        if char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    cells.append("".join(current).strip())
    return cells


def parse_md_tables(text: str) -> list[MarkdownTable]:
    """Every pipe table of *text*, in order (a table is a header row, a separator row and the rows that follow)."""
    lines = text.splitlines()
    tables: list[MarkdownTable] = []
    index = 0
    while index < len(lines) - 1:
        head, separator = lines[index], lines[index + 1]
        if head.lstrip().startswith("|") and separator.lstrip().startswith("|"):
            sep_cells = split_row(separator)
            if sep_cells and all(_TABLE_SEPARATOR_CELL.match(cell) for cell in sep_cells):
                rows: list[tuple[str, ...]] = []
                cursor = index + 2
                while cursor < len(lines) and lines[cursor].lstrip().startswith("|"):
                    rows.append(tuple(split_row(lines[cursor])))
                    cursor += 1
                tables.append(MarkdownTable(tuple(split_row(head)), tuple(rows)))
                index = cursor
                continue
        index += 1
    return tables


def numbered_section(text: str, number: int) -> str:
    """The body of the ``## <number>. ...`` section of an ARCHITECTURE-style document (to the next ``## `` heading of any kind)."""
    for match in _SECTION_HEADING.finditer(text):
        if int(match.group(1)) == number:
            following = _ANY_H2.search(text, match.end())
            end = following.start() if following else len(text)
            return text[match.end() : end]
    raise AssertionError(f"no '## {number}. ' section found")


def table_with_header(text: str, header: tuple[str, ...]) -> MarkdownTable:
    """The one table of *text* whose header cells equal *header*."""
    found = [table for table in parse_md_tables(text) if table.header == header]
    assert len(found) == 1, f"expected exactly one table with header {header}, found {len(found)}"
    return found[0]


def strip_code(cell: str) -> str:
    """A cell without its surrounding backticks."""
    return cell.strip().strip("`").strip()


def load_script(name: str) -> ModuleType:
    """Import ``src/backend/scripts/<name>.py`` by path (the scripts directory is not a package)."""
    path = SCRIPTS / f"{name}.py"
    assert path.is_file(), f"no such script: src/backend/scripts/{name}.py"
    spec = importlib.util.spec_from_file_location(f"_docs_script_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def architecture_text() -> str:
    return ARCHITECTURE.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- routes
API_TABLE_HEADER = ("Method", "Path", "Purpose", "Response / errors")


def openapi_operations(app) -> set[tuple[str, str]]:
    """``(METHOD, path)`` of every operation of ``app.openapi()["paths"]`` (the path keeps its ``/api`` prefix)."""
    return {
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in HTTP_METHODS
    }


def documented_operations() -> tuple[list[tuple[str, str]], list[str]]:
    """The ``(METHOD, path)`` pairs of the section 4 API table in document order, plus the malformed-row messages."""
    section = numbered_section(architecture_text(), 4)
    table = table_with_header(section, API_TABLE_HEADER)
    pairs: list[tuple[str, str]] = []
    problems: list[str] = []
    for row in table.rows:
        if len(row) != len(API_TABLE_HEADER):
            problems.append(f"row has {len(row)} cells, expected {len(API_TABLE_HEADER)}: {row[:2]}")
            continue
        method, path = strip_code(row[0]), strip_code(row[1])
        if method != method.upper() or method.lower() not in HTTP_METHODS:
            problems.append(f"method {method!r} is not an upper-case HTTP method")
        if not path.startswith("/api/") or " " in path:
            problems.append(f"path {path!r} is not one exact route path starting with /api/")
        pairs.append((method, path))
    return pairs, problems


def test_openapi_inventory_is_not_blind(app) -> None:
    """The comparison below is only meaningful when the OpenAPI document lists the whole API."""
    operations = openapi_operations(app)
    assert len(operations) >= 40, len(operations)
    assert ("GET", "/api/health") in operations
    assert ("POST", "/api/slides/{slide_id}/predict") in operations


def test_every_api_route_is_documented(app) -> None:
    pairs, problems = documented_operations()
    assert not problems, "malformed API table rows:\n" + "\n".join(problems)
    duplicates = sorted({pair for pair in pairs if pairs.count(pair) > 1})
    assert not duplicates, f"routes listed more than once in the ARCHITECTURE API table: {duplicates}"
    documented = set(pairs)
    actual = openapi_operations(app)
    missing = sorted(actual - documented)
    stale = sorted(documented - actual)
    assert not missing and not stale, (
        "ARCHITECTURE section 4 API table and app.openapi() differ:\n"
        f"  routes without a row: {missing}\n"
        f"  rows without a route: {stale}"
    )


# --------------------------------------------------------------------------- wsi_ai packages
PACKAGE_TABLE_HEADER = ("Package or module", "Torch?", "Responsibility")


def wsi_ai_names() -> list[str]:
    """Every package directory (with an ``__init__.py``) and every top-level module of ``src/ai/wsi_ai``."""
    names: list[str] = []
    for entry in sorted(WSI_AI.iterdir()):
        if entry.is_dir() and (entry / "__init__.py").is_file():
            names.append(entry.name)
        elif entry.is_file() and entry.suffix == ".py" and entry.name != "__init__.py":
            names.append(entry.stem)
    return names


def test_wsi_ai_inventory_is_not_blind() -> None:
    names = wsi_ai_names()
    assert len(names) >= 20, names
    for expected in ("retrieval", "reporting", "release", "maintenance", "committed_json"):
        assert expected in names, expected


def test_architecture_lists_every_wsi_ai_package() -> None:
    section = numbered_section(architecture_text(), 2)
    table = table_with_header(section, PACKAGE_TABLE_HEADER)
    listed = {strip_code(row[0]) for row in table.rows if row}
    missing = [name for name in wsi_ai_names() if f"wsi_ai.{name}" not in listed]
    stale = sorted(
        cell for cell in listed if cell.startswith("wsi_ai.") and cell.removeprefix("wsi_ai.") not in wsi_ai_names()
    )
    assert not missing and not stale, (
        "ARCHITECTURE section 2 package table and src/ai/wsi_ai differ:\n"
        f"  packages or modules without a row: {missing}\n"
        f"  rows without a package or module: {stale}"
    )
    for row in table.rows:
        assert len(row) == len(PACKAGE_TABLE_HEADER), row
        assert row[1] in {"no", "yes", "mixed", "lazy"}, f"torch column of {row[0]} must be no, yes, mixed or lazy"


# --------------------------------------------------------------------------- DEV_GUIDE (18-25)
DEV_GUIDE = DOCS / "DEV_GUIDE.md"
BOOTSTRAP_SH = REPO / "scripts" / "bootstrap.sh"
RUN_DEMO_SH = REPO / "scripts" / "run_demo.sh"
DOCTOR_PY = SCRIPTS / "doctor.py"

_FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def dev_guide_text() -> str:
    return DEV_GUIDE.read_text(encoding="utf-8")


def test_dev_guide_clean_setup_uses_shipped_scripts() -> None:
    """Section 14 is a manual path built only from shipped scripts, in the order bootstrap, doctor, demo (D-27, D-29).

    The scripted clean-checkout reproduction (``reproduce_v1``) is deferred (2026-10-28), so the guide cannot
    be checked against its step list; this test keeps the manual sequence from drifting from the scripts instead:
    the section names the three scripts in order, the runtime doctor sits between bootstrap and the demo launcher,
    each named script exists, and every ``--flag`` written on a line that names a script is a flag of that script.
    """
    for script in (BOOTSTRAP_SH, DOCTOR_PY, RUN_DEMO_SH):
        assert script.is_file(), f"section 14 names {script.relative_to(REPO)} but the file does not exist"
    section = numbered_section(dev_guide_text(), 14)

    positions = {name: section.find(name) for name in ("scripts/bootstrap.sh", "doctor.py", "scripts/run_demo.sh")}
    assert all(position >= 0 for position in positions.values()), f"section 14 must name all three scripts: {positions}"
    assert positions["scripts/bootstrap.sh"] < positions["doctor.py"] < positions["scripts/run_demo.sh"], (
        f"section 14 must name bootstrap.sh, doctor.py and run_demo.sh in that order: {positions}"
    )
    runtime_match = re.search(r"doctor\.py[\"']?\s+--scope runtime", section)
    runtime_doctor = runtime_match.start() if runtime_match else -1
    assert positions["scripts/bootstrap.sh"] < runtime_doctor < positions["scripts/run_demo.sh"], (
        "section 14 must run 'doctor.py --scope runtime' after bootstrap.sh and before run_demo.sh"
    )

    sources = {
        "scripts/bootstrap.sh": BOOTSTRAP_SH.read_text(encoding="utf-8"),
        "doctor.py": DOCTOR_PY.read_text(encoding="utf-8"),
        "scripts/run_demo.sh": RUN_DEMO_SH.read_text(encoding="utf-8"),
    }
    unknown: list[str] = []
    for line in section.splitlines():
        for name, source in sources.items():
            if name in line:
                unknown.extend(f"{name} {flag}" for flag in _FLAG.findall(line) if flag not in source)
    assert not unknown, f"section 14 writes flags the scripts do not define: {unknown}"
