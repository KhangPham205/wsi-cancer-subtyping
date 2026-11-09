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

18-25 adds the DEV_GUIDE tests: ``test_dev_guide_clean_setup_uses_shipped_scripts`` (section 14 names the shipped scripts in
order and only their flags), ``test_every_setting_is_documented`` (one section 10 row per ``Settings`` field, with its real
default), ``test_documented_wsi_keys_exist`` (every ``WSI_*`` name is defined, with ``WSI_KEY_ALLOWLIST`` giving a reason for
each key outside ``Settings``), ``test_every_api_error_code_is_documented`` (section 15 lists every ``WsiError`` and worker
code) and ``test_dev_guide_lint_command_matches_ruff_gate_argv`` (the section 11 lint command is ``RUFF_GATE_ARGV``).

18-26 adds the ADR tests: ``test_adr_numbers_unique_and_contiguous`` (the ``## ADR-N: `` headings of ``docs/DECISIONS.md``
are unique and contiguous from 1, and a gap names the missing number and the plan that owns it) and
``test_adr_references_resolve`` (every ``ADR-<number>`` mentioned in ``docs/*.md``, ``README.md``, ``AGENTS.md`` and
``experiments/README.md`` has a heading).

18-28 adds the four general docs tests: ``test_readme_required_notices`` (screening-support notice, non-commercial notice and
the five-level honesty legend), ``test_readme_lists_registered_licences`` (every registered encoder, LLM and active corpus
licence appears in the README), ``test_relative_links_resolve`` (every relative markdown link of the documentation exists) and
``test_docs_contain_no_absolute_paths_or_barcodes`` (no host path, TCGA barcode or GDC UUID in any documentation file).

18-29 adds the report-structure test: ``test_v1_report_has_required_sections`` (``docs/v1-report.md`` has the 22 required D-40
headings, verbatim, in order, each once and no other level-2 heading), with ``test_v1_report_heading_check_is_not_blind``.

18-30 adds the count-quote test: ``test_quoted_test_counts_match_record`` (every ``<!-- count:<suite_id> -->N<!-- /count -->``
marker in ``AGENTS.md``, ``docs/DEV_GUIDE.md`` and ``docs/TODO.md`` equals ``suites[id].passed`` of ``docs/test-counts.json``, and
the default suites are quoted in ``AGENTS.md``), with ``test_count_marker_check_is_not_blind``.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest
import yaml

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
    sys.modules[spec.name] = module  # dataclasses with postponed annotations look their module up by name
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


# --------------------------------------------------------------------------- DEV_GUIDE settings, keys, codes
CONFIG_HEADER = ("Variable", "Default", "Description")
ERROR_TABLE_HEADER = ("Code", "Where", "Cause", "Fix")

_WSI_KEY = re.compile(r"WSI_[A-Z0-9_]*[A-Z0-9]")

#: ``WSI_*`` names DEV_GUIDE documents that ``app.core.config.Settings`` and ``wsi_ai.runtime.paths`` do not own, each with the
#: reason it is legitimate.  Every entry must still be read by some source file (checked below), so a key that is renamed or
#: removed cannot linger here.  Prefix patterns such as ``WSI_KB_*`` are documented as a prefix and skipped by the scan.
WSI_KEY_ALLOWLIST: dict[str, str] = {
    "WSI_API_PROXY_TARGET": "read by src/frontend/vite.config.ts for the Vite /api proxy; the backend never reads it",
    "WSI_E2E_REPORT": "record path of the live assistant E2E test (src/backend/tests/test_assistant_live_ollama.py)",
    "WSI_E2E_FIXTURE_JSON": "fixture JSON path read by the Playwright seeded specs (src/frontend/tests/browser)",
    "WSI_REPO_ROOT": "repository-root override read by wsi_ai (cohort_io and the evaluation test world), not a Settings field",
    "WSI_NCBI_TOOL": "E-utilities identification read by wsi_ai.knowledge.settings",
    "WSI_NCBI_EMAIL": "E-utilities identification read by wsi_ai.knowledge.settings",
    "WSI_NCBI_API_KEY": "E-utilities API key read by wsi_ai.knowledge.settings (never logged)",
    "WSI_KB_EMBED_TIMEOUT_S": "Ollama embed timeout of the knowledge CLI (wsi_ai.knowledge.settings)",
    "WSI_KB_HTTP_TIMEOUT_S": "fetch HTTP timeout of the knowledge CLI (wsi_ai.knowledge.settings)",
    "WSI_RAG_EMBED_TIMEOUT_S": "Ollama embed timeout of the retrieval CLI (wsi_ai.retrieval.config)",
    "WSI_TEST_WRITE_GOLDEN": "switch of the encoder golden test that regenerates its fixture (src/ai/tests/test_timm_encoders.py)",
}

#: Where a documented ``WSI_*`` name must be read for an allowlist entry to stay valid.
_KEY_SOURCE_ROOTS = (
    "src/ai/wsi_ai",
    "src/ai/tests",
    "src/backend/app",
    "src/backend/tests",
    "src/frontend/vite.config.ts",
    "src/frontend/playwright.config.ts",
    "src/frontend/tests",
    "experiments",
)
_SKIPPED_DIRS = ("__pycache__", "node_modules", "runs", "benchmarks")


def _source_files() -> list[Path]:
    files: list[Path] = []
    for relative in _KEY_SOURCE_ROOTS:
        root = REPO / relative
        if root.is_file():
            files.append(root)
            continue
        for path in root.rglob("*"):
            parts = path.relative_to(root).parts
            if any(part in _SKIPPED_DIRS or part.startswith(".venv") for part in parts):
                continue
            if path.is_file() and path.suffix in {".py", ".ts", ".tsx"}:
                files.append(path)
    return files


def settings_field_keys() -> dict[str, object]:
    """``{WSI_<FIELD>: field info}`` of ``app.core.config.Settings`` (the env prefix is ``WSI_``)."""
    from app.core.config import Settings

    return {f"WSI_{name.upper()}": info for name, info in Settings.model_fields.items()}


def default_matches(default: object, cell: str) -> bool:
    """Does the documented default cell state *default*?  ``None`` is documented as ``unset``."""
    if default is None:
        return cell.strip().lower().startswith("unset")
    text = strip_code(cell)
    if isinstance(default, bool):
        return text.lower() == str(default).lower()
    if isinstance(default, (int, float)):
        try:
            return float(text) == float(default)
        except ValueError:
            return False
    return text == str(default)


def test_every_setting_is_documented() -> None:
    """One row per ``Settings`` field in DEV_GUIDE section 10, with the field's real default (D-27, D-29)."""
    fields = settings_field_keys()
    assert len(fields) >= 50, len(fields)
    assert "WSI_DATA_DIR" in fields and "WSI_LLM_MODEL" in fields
    table = table_with_header(numbered_section(dev_guide_text(), 10), CONFIG_HEADER)
    names = [strip_code(row[0]) for row in table.rows if row]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    assert not duplicates, f"settings listed more than once in DEV_GUIDE section 10: {duplicates}"
    rows = {strip_code(row[0]): row for row in table.rows if len(row) == len(CONFIG_HEADER)}
    missing = sorted(set(fields) - set(rows))
    stale = sorted(set(rows) - set(fields))
    assert not missing and not stale, (
        "DEV_GUIDE section 10 table and Settings.model_fields differ:\n"
        f"  settings without a row: {missing}\n"
        f"  rows without a setting: {stale}"
    )
    wrong = [
        f"{key}: documented {rows[key][1]!r}, code default {fields[key].default!r}"
        for key in sorted(fields)
        if not default_matches(fields[key].default, rows[key][1])
    ]
    assert not wrong, "DEV_GUIDE section 10 states a default the code does not have:\n" + "\n".join(wrong)
    empty = sorted(key for key, row in rows.items() if not row[2].strip())
    assert not empty, f"settings without a description: {empty}"


def test_documented_wsi_keys_exist() -> None:
    """Every ``WSI_*`` name in DEV_GUIDE is a Settings field, a ``runtime.paths`` directory variable or an allowlisted key."""
    from wsi_ai.runtime import paths as runtime_paths

    text = dev_guide_text()
    known = set(settings_field_keys()) | set(runtime_paths._DIR_ENV_VARS) | set(WSI_KEY_ALLOWLIST)
    documented: set[str] = set()
    for match in _WSI_KEY.finditer(text):
        if text.startswith("_*", match.end()):
            continue  # a documented prefix such as WSI_KB_*
        documented.add(match.group())
    assert len(documented) >= 50, len(documented)
    unknown = sorted(documented - known)
    assert not unknown, (
        f"DEV_GUIDE names WSI_* keys that no code defines: {unknown}\n"
        "Fix the name, or add the key to WSI_KEY_ALLOWLIST with the reason it is read outside Settings."
    )
    sources = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in _source_files())
    unread = sorted(key for key in WSI_KEY_ALLOWLIST if key not in sources)
    assert not unread, f"allowlisted keys that no source file reads any more: {unread}"
    missing_reason = sorted(key for key, reason in WSI_KEY_ALLOWLIST.items() if not reason.strip())
    assert not missing_reason, f"allowlist entries without a reason: {missing_reason}"


def _subclasses(cls: type) -> list[type]:
    found: list[type] = []
    for sub in cls.__subclasses__():
        found.append(sub)
        found.extend(_subclasses(sub))
    return found


def api_error_codes() -> set[str]:
    """Every ``WsiError`` subclass code plus ``KNOWN_ERROR_CODES``; fails (never skips) when the worker taxonomy is absent."""
    from app import errors

    codes = {cls.code for cls in _subclasses(errors.WsiError)} | {errors.WsiError.code}
    try:
        from wsi_ai.workers import errors as worker_errors
    except ImportError as exc:  # pragma: no cover - the module exists since Phase 14
        pytest.fail(f"wsi_ai.workers.errors is missing (owner 14-03): {exc}")
    known = getattr(worker_errors, "KNOWN_ERROR_CODES", None)
    if known is None:  # pragma: no cover - the constant exists since Phase 14
        pytest.fail("wsi_ai.workers.errors.KNOWN_ERROR_CODES is missing (owner 14-03)")
    return codes | set(known)


def test_every_api_error_code_is_documented() -> None:
    """DEV_GUIDE section 15 has exactly one row per API and worker error code, each with a cause and a fix (D-27, D-29)."""
    codes = api_error_codes()
    assert len(codes) >= 60, len(codes)
    assert {"slide_not_found", "gpu_busy", "llm_digest_mismatch", "report_busy"} <= codes
    table = table_with_header(numbered_section(dev_guide_text(), 15), ERROR_TABLE_HEADER)
    listed = [strip_code(row[0]) for row in table.rows if row]
    duplicates = sorted({code for code in listed if listed.count(code) > 1})
    assert not duplicates, f"error codes listed more than once in DEV_GUIDE section 15: {duplicates}"
    missing = sorted(codes - set(listed))
    stale = sorted(set(listed) - codes)
    assert not missing and not stale, (
        "DEV_GUIDE section 15 and the error taxonomies differ:\n"
        f"  codes without a row: {missing}\n"
        f"  rows without a code: {stale}"
    )
    incomplete = sorted(
        strip_code(row[0]) for row in table.rows if len(row) != len(ERROR_TABLE_HEADER) or not all(cell.strip() for cell in row)
    )
    assert not incomplete, f"rows with an empty cell: {incomplete}"


def test_dev_guide_lint_command_matches_ruff_gate_argv() -> None:
    """The lint command of section 11 is ``collect_test_counts.RUFF_GATE_ARGV`` token for token, and is called non-gating."""
    gate = load_script("collect_test_counts").RUFF_GATE_ARGV
    section = numbered_section(dev_guide_text(), 11)
    blocks = [block for block in re.findall(r"```bash\n(.*?)```", section, re.DOTALL) if "-m ruff check" in block]
    assert len(blocks) == 1, f"expected one ruff command block in section 11, found {len(blocks)}"
    documented = tuple(shlex.split(blocks[0].replace("\\\n", " ")))
    assert documented == tuple(gate), f"section 11 lint command differs from RUFF_GATE_ARGV:\n  doc: {documented}\n  code: {tuple(gate)}"
    assert "non-gating" in section


# --------------------------------------------------------------------------- ADR log (18-26)
DECISIONS = DOCS / "DECISIONS.md"
_ADR_HEADING = re.compile(r"^## ADR-(\d+): ", re.MULTILINE)
_ADR_MENTION = re.compile(r"\bADR-(\d+)\b")

#: ADR numbers whose absence points at the plan that was supposed to land them (a gap fails naming it).
ADR_OWNERS = {25: "Phase 14, plan 14-03"} | {number: "Phase 17, plan 17-04 (dev-only closure)" for number in range(65, 71)} | {
    74: "Phase 19, plan 19-S1 (context_mil contract)",
    75: "Phase 19, plan 19-S3 (pre-registration)",
    76: "Phase 19, plan 19-06 (pathology encoder, Kaggle)",
    77: "Phase 20, plan 20C-04 (TransMIL)",
    78: "Phase 20, plan 20C-04 (MambaMIL)",
}


def adr_numbers() -> list[int]:
    """The ADR numbers of the ``## ADR-N: `` headings of DECISIONS.md, in document order."""
    return [int(number) for number in _ADR_HEADING.findall(DECISIONS.read_text(encoding="utf-8"))]


def test_adr_numbers_unique_and_contiguous() -> None:
    """The ADR headings are unique and run 1..max without a gap (D-36); a gap names the missing number and its owner."""
    numbers = adr_numbers()
    assert len(numbers) >= 70, f"only {len(numbers)} ADR headings found: the heading regex is blind or the log was truncated"
    duplicates = sorted({number for number in numbers if numbers.count(number) > 1})
    assert not duplicates, f"ADR numbers used by more than one heading: {duplicates}"
    missing = sorted(set(range(1, max(numbers) + 1)) - set(numbers))
    assert not missing, "ADR numbers missing from docs/DECISIONS.md: " + ", ".join(
        f"ADR-{number} (owner: {ADR_OWNERS.get(number, 'an earlier phase')})" for number in missing
    )


def test_adr_references_resolve() -> None:
    """Every ``ADR-<number>`` mentioned in the documentation names an existing heading (D-27, D-36)."""
    known = set(adr_numbers())
    files = sorted(DOCS.glob("*.md")) + [REPO / "README.md", REPO / "AGENTS.md", REPO / "experiments" / "README.md"]
    assert len(files) >= 8, "documentation file list is unexpectedly short"
    dangling: dict[str, list[int]] = {}
    for path in files:
        assert path.is_file(), f"documentation file is missing: {path.relative_to(REPO).as_posix()}"
        cited = {int(number) for number in _ADR_MENTION.findall(path.read_text(encoding="utf-8"))}
        unknown = sorted(cited - known)
        if unknown:
            dangling[path.relative_to(REPO).as_posix()] = unknown
    assert not dangling, f"ADR numbers cited without a heading in docs/DECISIONS.md: {dangling}"


# --------------------------------------------------------------------------- README, links, identifiers (18-28)
README = REPO / "README.md"
AGENTS = REPO / "AGENTS.md"
EXPERIMENTS_README = REPO / "experiments" / "README.md"
SOURCES_YAML = REPO / "knowledge" / "sources.yaml"

#: The five honesty levels of the README legend (D-30); a status row may only use these names.
HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")


def doc_files() -> list[Path]:
    """Every documentation file the general docs tests cover: ``docs/*.md``, README, AGENTS and the experiments README."""
    files = sorted(DOCS.glob("*.md")) + [README, AGENTS, EXPERIMENTS_README]
    for path in files:
        assert path.is_file(), f"documentation file is missing: {path.relative_to(REPO).as_posix()}"
    assert len(files) >= 8, "documentation file list is unexpectedly short"
    return files


def readme_text() -> str:
    return README.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The body of the ``## <heading>`` section of a markdown document (to the next ``## `` heading)."""
    match = re.search(rf"^## {re.escape(heading)}\s*$", text, re.MULTILINE)
    assert match is not None, f"no '## {heading}' section found"
    following = _ANY_H2.search(text, match.end())
    return text[match.end() : following.start() if following else len(text)]


def test_readme_required_notices() -> None:
    """The README states the screening-support scope, the non-commercial restriction and the honesty legend (D-30, D-27).

    The TCGA acknowledgement and the GDC citation are not checked here: they are single-sourced in
    ``wsi_ai.datasets.tcga_nsclc`` and guarded by ``src/ai/tests/test_datasets_docs.py`` (R-39).
    """
    text = readme_text()
    lowered = " ".join(text.lower().split())

    # screening support, never diagnosis, and no clinical-validity claim
    assert "screening support" in lowered, "README must say the system is screening support"
    assert "not a diagnos" in lowered or "does not diagnose" in lowered, "README must say it is not a diagnostic tool"
    assert "clinic" in lowered and ("not been clinically validated" in lowered or "not clinically validated" in lowered), (
        "README must say the system has not been clinically validated"
    )

    # non-commercial notice: the ConvNeXt V2-T weights licence propagates to the checkpoints trained on its features
    assert "cc-by-nc-4.0" in lowered, "README must name the CC-BY-NC-4.0 licence of the ConvNeXt V2-T weights"
    assert "non-commercial" in lowered, "README must carry a non-commercial notice"
    assert "propagates" in lowered, "README must say the non-commercial restriction propagates to derived checkpoints"

    # the legend defines each of the five levels as a table row of the honesty section
    legend = _section(text, "Honesty levels")
    rows = {strip_code(row[0]).strip("*"): row for row in parse_md_tables(legend)[0].rows}
    assert set(rows) == set(HONESTY_LEVELS), f"honesty legend rows {sorted(rows)} differ from {sorted(HONESTY_LEVELS)}"
    for level, row in rows.items():
        assert len(row) == 2 and row[1].strip(), f"legend row of {level} has no meaning"

    # every level a status row uses belongs to the legend (the table is the first one of the status section)
    status = _section(text, "v1.0 status")
    table = parse_md_tables(status)[0]
    assert table.header[0] == "Capability" and len(table.rows) >= 8, table.header
    for row in table.rows:
        used = set(re.findall(r"[A-Z]+(?:-[A-Z]+)*", row[1]))
        unknown = used - set(HONESTY_LEVELS)
        assert used and not unknown, f"status row {row[0]!r} uses levels outside the legend: {sorted(unknown)}"


#: README token that states each licence id found in the active sources of ``knowledge/sources.yaml``.
CORPUS_LICENCE_TOKENS = {
    "CC-BY-4.0": "CC-BY-4.0",
    "CC-BY-NC-4.0": "CC-BY-NC-4.0",
    "CC-BY-NC-ND-4.0": "CC-BY-NC-ND-4.0",
    "MIT": "MIT",
    "LicenseRef-NCI-free-of-copyright": "National Cancer Institute",
    "LicenseRef-CDC-public-domain": "CDC",
    "OGL-UK-3.0": "Open Government Licence v3.0",
}


def _licence_token(licence: str) -> str:
    """The SPDX-style leading token of a registered licence string (``BSD-3-Clause (torchvision ...)`` -> ``BSD-3-Clause``)."""
    return licence.split(" (")[0].strip()


def test_readme_lists_registered_licences() -> None:
    """Every licence registered in code or in the corpus registry appears in the README (D-30, R-39).

    The licences are enumerated from ``EncoderSpec.license``, ``LLM_SPECS`` and the active sources of
    ``knowledge/sources.yaml``, never retyped, so a new encoder, model or source cannot ship without a README line.
    """
    from wsi_ai.features.encoder_specs import ENCODER_SPECS
    from wsi_ai.generation.llm_specs import LLM_SPECS

    text = readme_text()
    lowered = text.lower()
    assert ENCODER_SPECS and LLM_SPECS, "the registries are empty: this test would pass vacuously"

    missing: list[str] = []
    for spec in ENCODER_SPECS.values():
        token = _licence_token(spec.license)
        if token not in text or spec.encoder_id not in text:
            missing.append(f"encoder {spec.encoder_id}: {token}")
    for spec in LLM_SPECS.values():
        if spec.licence not in text:
            missing.append(f"model {spec.tag}: {spec.licence}")

    # the corpus: every licence of an active source maps to a README token, and the token is present
    registry = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))
    active = [source for source in registry["sources"] if source.get("status") == "active"]
    assert len(active) >= 15, f"only {len(active)} active sources found: the registry reader is blind"
    unmapped = sorted({s["licence"]["id"] for s in active} - set(CORPUS_LICENCE_TOKENS))
    assert not unmapped, f"active corpus licences with no README token (extend CORPUS_LICENCE_TOKENS and the README): {unmapped}"
    for licence_id in sorted({s["licence"]["id"] for s in active}):
        if CORPUS_LICENCE_TOKENS[licence_id].lower() not in lowered:
            missing.append(f"corpus licence {licence_id}")

    # fixed licences the README states beside the registries (code, fonts, evaluator, tooling)
    for token in ("MIT", "OFL-1.1", "bge-m3", "Noto Sans", "mDeBERTa", "knowledge/sources.yaml"):
        if token not in text:
            missing.append(f"fixed notice: {token}")
    assert not missing, "README is missing licence statements:\n  " + "\n  ".join(missing)


# --------------------------------------------------------------------------- relative links (D-27)
_FENCED_BLOCK = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_INLINE_LINK = re.compile(r"!?\[[^\]\n]*\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
_REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*<?(\S+?)>?\s*$", re.MULTILINE)
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def relative_link_targets(text: str) -> list[str]:
    """The relative targets of the markdown links of *text*, code blocks and inline code excluded, fragments stripped."""
    prose = _INLINE_CODE.sub("", _FENCED_BLOCK.sub("", text))
    targets: list[str] = []
    for target in _INLINE_LINK.findall(prose) + _REFERENCE_LINK.findall(prose):
        if _URL_SCHEME.match(target) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0].split("?", 1)[0]
        if path:
            targets.append(path)
    return targets


def test_relative_link_extraction_is_not_blind() -> None:
    sample = (
        "[a](docs/x.md) ![i](img/p.png \"t\") [b](https://example.org/z) [c](#top) [d](../y.md#frag)\n"
        "`[e](ignored.md)`\n```\n[f](ignored2.md)\n```\n[ref]: other.md\n"
    )
    assert relative_link_targets(sample) == ["docs/x.md", "img/p.png", "../y.md", "other.md"]


def test_relative_links_resolve() -> None:
    """Every relative link of ``docs/*.md``, README, AGENTS and ``experiments/README.md`` names an existing file or directory.

    A forward reference to a document a later plan writes (``docs/v1-report.md``, plan 18-34) is written as inline code,
    never as a link, so no exception to this test is needed and a placeholder file is never created.
    """
    broken: dict[str, list[str]] = {}
    checked = 0
    for path in doc_files():
        for target in relative_link_targets(path.read_text(encoding="utf-8")):
            checked += 1
            if not (path.parent / target).exists():
                broken.setdefault(path.relative_to(REPO).as_posix(), []).append(target)
    assert checked >= 20, f"only {checked} relative links found: the link extractor is blind"
    assert not broken, f"relative links that do not resolve: {broken}"


# --------------------------------------------------------------------------- host paths and identifiers (D-27, R-27, R-28)
#: Forbidden in every documentation file: host home and mount points, URL file scheme, a Windows drive path.
_HOST_PATH = re.compile(r"/home/|/media/|/Users/|file://|(?<![A-Za-z0-9])[A-Za-z]:\\")

#: Lines that may match ``_HOST_PATH``, allowlisted by exact content with the reason (never by file or by pattern).
ABSOLUTE_PATH_ALLOWLIST: dict[tuple[str, str], str] = {
    ("docs/DECISIONS.md", "| `file:///` URL | flag | clean |"): (
        "the ADR-33 leak-scanner pattern table lists the URL scheme the scanner flags; it is the scanner's own vocabulary, not a path"
    ),
}


def host_path_findings(text: str, relative: str, repo_root: str) -> list[str]:
    """``<file>:<line>`` of every line with a host path or the repository root, allowlisted lines excluded."""
    findings: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if (relative, line.strip()) in ABSOLUTE_PATH_ALLOWLIST:
            continue
        if _HOST_PATH.search(line) or (repo_root and repo_root in line):
            findings.append(f"{relative}:{number}")
    return findings


def test_host_path_scan_is_not_blind() -> None:
    assert host_path_findings("see /home/someone/x", "d.md", "/r") == ["d.md:1"]
    assert host_path_findings("see /media/disk/x", "d.md", "/r") == ["d.md:1"]
    assert host_path_findings("see /Users/me/x or file:///x", "d.md", "/r") == ["d.md:1"]
    assert host_path_findings("at C:\\data", "d.md", "/r") == ["d.md:1"]
    assert host_path_findings("/srv/repo/data", "d.md", "/srv/repo") == ["d.md:1"]
    assert host_path_findings("/usr/bin/python3.12 and 1:1 and https://x.org", "d.md", "/r") == []
    assert host_path_findings("| `file:///` URL | flag | clean |", "docs/DECISIONS.md", "/r") == []
    assert host_path_findings("| `file:///` URL | flag | clean |", "other.md", "/r") == ["other.md:1"]


def test_docs_contain_no_absolute_paths_or_barcodes() -> None:
    """No documentation file carries a host path, a TCGA barcode or a GDC UUID (D-27, R-27, R-28, T-18-28-01).

    System paths such as ``/usr/bin/python3.12`` are allowed; the one allowlisted line is named in
    ``ABSOLUTE_PATH_ALLOWLIST`` with its reason, and an allowlist entry that no longer matches a line fails the test.
    """
    from wsi_ai import privacy

    repo_root = str(REPO)
    path_findings: list[str] = []
    identifier_findings: dict[str, list[str]] = {}
    seen_allowlisted: set[tuple[str, str]] = set()
    for path in doc_files():
        relative = path.relative_to(REPO).as_posix()
        text = path.read_text(encoding="utf-8")
        path_findings.extend(host_path_findings(text, relative, repo_root))
        patterns = (("TCGA_BARCODE", privacy.TCGA_BARCODE), ("GDC_UUID", privacy.GDC_UUID))
        kinds = [name for name, pattern in patterns if pattern.search(text)]
        if kinds:
            identifier_findings[relative] = kinds
        keys = {(relative, line.strip()) for line in text.splitlines()}
        seen_allowlisted.update(keys & set(ABSOLUTE_PATH_ALLOWLIST))
    assert not path_findings, "host paths or the repository root in the documentation:\n  " + "\n  ".join(path_findings)
    assert not identifier_findings, f"barcodes or GDC UUIDs in the documentation: {identifier_findings}"
    stale = sorted(set(ABSOLUTE_PATH_ALLOWLIST) - seen_allowlisted)
    assert not stale, f"allowlisted lines that no longer exist (remove the entry): {stale}"


# --------------------------------------------------------------------------- the final report structure (D-40, 18-29)
V1_REPORT = DOCS / "v1-report.md"

#: The 22 level-2 headings of ``docs/v1-report.md`` (D-40), in order.  The report body is Vietnamese.
V1_REPORT_HEADINGS: tuple[str, ...] = (
    "## Tóm tắt trạng thái",
    "## 1. Mục tiêu, phạm vi và các quyết định D1–D4",
    "## 2. Kiến trúc hệ thống",
    "## 3. So sánh bài báo và hệ thống",
    "## 4. Dữ liệu TCGA-NSCLC",
    "## 5. Mô hình thị giác, ablation kiểu Table 5 và đánh giá held-out",
    "## 6. Heatmap attention và màn hình Screening",
    "## 7. Kho tri thức, knowledge graph và GraphRAG",
    "## 8. Sinh văn bản có căn cứ và cơ chế an toàn",
    "## 9. AI Insight, hỏi đáp và báo cáo PDF",
    "## 10. Đánh giá RAG, an toàn và hệ thống",
    "## 11. Hiệu năng, tối ưu hóa và hardening",
    "## 12. Tái lập từ bản checkout sạch",
    "## 13. Khác biệt so với bài báo (P1–P11)",
    "## 14. Giới hạn",
    "## 15. Kiểm thử và các lệnh đã thực sự chạy",
    "## 16. Kịch bản demo",
    "## 17. Blocker, việc còn lại và v2",
    "## Phụ lục A — Nguồn số liệu",
    "## Phụ lục B — Mức trung thực theo yêu cầu",
    "## Phụ lục C — ADR và artefact",
    "## Lời cảm ơn và giấy phép",
)


def v1_report_headings(text: str) -> list[str]:
    """The level-2 headings of *text*, fenced code blocks excluded."""
    return [line.rstrip() for line in _FENCED_BLOCK.sub("", text).splitlines() if line.startswith("## ")]


def v1_report_heading_problems(found: list[str], required: tuple[str, ...] = V1_REPORT_HEADINGS) -> list[str]:
    """What differs between the headings *found* and the *required* ones: missing, repeated, unexpected, out of order."""
    problems = [f"missing heading: {heading}" for heading in required if heading not in found]
    problems += [f"repeated heading: {heading}" for heading in dict.fromkeys(found) if found.count(heading) > 1]
    problems += [f"unexpected heading: {heading}" for heading in found if heading not in required]
    if not problems and found != list(required):
        problems.append("headings are not in the required order")
    return problems


def test_v1_report_heading_check_is_not_blind() -> None:
    required = V1_REPORT_HEADINGS
    assert len(required) == 22 and len(set(required)) == 22
    assert v1_report_heading_problems(list(required)) == []
    assert v1_report_heading_problems(list(required[:-1])) == [f"missing heading: {required[-1]}"]
    assert v1_report_heading_problems([*required, "## Thêm"]) == ["unexpected heading: ## Thêm"]
    assert v1_report_heading_problems([*required, required[3]]) == [f"repeated heading: {required[3]}"]
    swapped = list(required)
    swapped[4], swapped[5] = swapped[5], swapped[4]
    assert v1_report_heading_problems(swapped) == ["headings are not in the required order"]
    fenced = "```\n## 99. inside a fence\n```\n## 1. real\n"
    assert v1_report_headings(fenced) == ["## 1. real"]


def test_v1_report_has_required_sections() -> None:
    """``docs/v1-report.md`` has the 22 D-40 headings verbatim and in order (the later sections are written by 18-32, 18-34)."""
    assert V1_REPORT.is_file(), "docs/v1-report.md does not exist"
    problems = v1_report_heading_problems(v1_report_headings(V1_REPORT.read_text(encoding="utf-8")))
    assert not problems, "docs/v1-report.md headings differ from the D-40 list:\n  " + "\n  ".join(problems)


# --------------------------------------------------------------------------- quoted test counts (18-30, D-48)
TEST_COUNTS = DOCS / "test-counts.json"
TODO = DOCS / "TODO.md"

#: ``<!-- count:<suite_id> -->N<!-- /count -->``: the one way a document may quote the passed count of a suite.
_COUNT_MARKER = re.compile(r"<!-- count:([a-z][a-z0-9_]*) -->(\d+)<!-- /count -->")
_COUNT_OPENER = re.compile(r"<!-- count:")

#: The suites whose passed count AGENTS.md must quote (the default suites with a test count).
QUOTED_DEFAULT_SUITES = ("wsi_ai", "backend", "experiments", "vitest", "playwright")


def count_markers(text: str) -> list[tuple[str, int]]:
    """``(suite id, N)`` of every count marker of *text*, in document order (fenced code is not excluded: the dev commands sit in it)."""
    return [(match.group(1), int(match.group(2))) for match in _COUNT_MARKER.finditer(text)]


def count_marker_problems(text: str, passed: dict[str, int], name: str, required: tuple[str, ...] = ()) -> list[str]:
    """What is wrong with the markers of *text* against the recorded *passed* counts: malformed, unknown id, different N, not quoted."""
    problems: list[str] = []
    found = count_markers(text)
    if len(_COUNT_OPENER.findall(text)) != len(found):
        problems.append(f"{name}: a '<!-- count:' marker is malformed (expected '<!-- count:<id> -->N<!-- /count -->')")
    for suite_id, quoted in found:
        if suite_id not in passed:
            problems.append(f"{name}: marker for unknown suite {suite_id!r}")
        elif quoted != passed[suite_id]:
            problems.append(f"{name}: {suite_id} quotes {quoted} but docs/test-counts.json records {passed[suite_id]} passed")
    quoted_ids = {suite_id for suite_id, _ in found}
    problems += [f"{name}: the passed count of {suite_id!r} is not quoted with a marker" for suite_id in required if suite_id not in quoted_ids]
    return problems


def test_count_marker_check_is_not_blind() -> None:
    passed = {"backend": 10, "vitest": 4}
    text = "ten <!-- count:backend -->10<!-- /count --> and <!-- count:vitest -->4<!-- /count -->"
    assert count_markers(text) == [("backend", 10), ("vitest", 4)]
    assert count_marker_problems(text, passed, "doc", ("backend", "vitest")) == []
    assert count_marker_problems("<!-- count:backend -->11<!-- /count -->", passed, "doc") == [
        "doc: backend quotes 11 but docs/test-counts.json records 10 passed"
    ]
    assert count_marker_problems("<!-- count:ghost -->1<!-- /count -->", passed, "doc") == ["doc: marker for unknown suite 'ghost'"]
    assert len(count_marker_problems("<!-- count:backend -->ten<!-- /count -->", passed, "doc")) == 1
    assert count_marker_problems("no markers", passed, "doc", ("vitest",)) == ["doc: the passed count of 'vitest' is not quoted with a marker"]


def test_quoted_test_counts_match_record() -> None:
    """Every marked count of AGENTS.md, DEV_GUIDE and TODO equals ``suites[id].passed`` of the committed record (D-48, F-10)."""
    assert TEST_COUNTS.is_file(), "docs/test-counts.json does not exist; run src/backend/scripts/collect_test_counts.py"
    record = json.loads(TEST_COUNTS.read_text(encoding="utf-8"))
    assert record.get("schema") == "test-counts/1"
    passed = {suite["id"]: int(suite["passed"]) for suite in record["suites"]}
    problems: list[str] = []
    for path in (AGENTS, DEV_GUIDE, TODO):
        required = QUOTED_DEFAULT_SUITES if path == AGENTS else ()
        problems += count_marker_problems(path.read_text(encoding="utf-8"), passed, path.relative_to(REPO).as_posix(), required)
    assert not problems, "quoted test counts differ from docs/test-counts.json:\n  " + "\n  ".join(problems)
