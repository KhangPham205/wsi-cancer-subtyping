"""``report``: render ``<run>/REPORT.md`` from run JSON and publish it only through the guards (17-39; EVR-06, D-49, D-50).

``report --run <rag> [--dev-run <ragdev>] [--publish PATH]``

* Renders the report of the run (and of the development run) with ``wsi_ai.evaluation.report.render_report`` and writes it
  atomically to ``<run>/REPORT.md`` (the git-ignored run directory). An ``--allow-synthetic-dry-run`` run renders every table
  SYNTHETIC-TESTED under the dry-run watermark. A run that holds a test double or a synthetic source is refused with
  ``synthetic_refused`` (exit 2) unless the whole invocation is a dry run (D-50, enforced inside ``render_report``).
* ``--publish PATH`` is refused with ``synthetic_refused`` in a dry run. Otherwise the rendered text goes through
  ``scan_published`` before anything is written, and the target is then written atomically (temporary file plus
  ``os.replace``). The scan is given the three inputs the Phase 18 wiring note asked for:

  * **chunk texts** of the index the runs used, read from its ``chunks.jsonl`` (the index id comes from the run manifests,
    else from the config pin); a publish without an index id or with an unreadable index is refused (``index_unavailable``)
    because the 80-character overlap check could not run;
  * **raw LLM outputs**: the ``raw_output_text`` column of every one-level ``<run>/*/audit.sqlite3`` (the run-local audit of
    the generation campaign, opened read-only) and the ``text`` of every ``generation/R0/raw.jsonl`` row;
  * **question texts**: the production ``assistant.sqlite3`` ``qa_turns.question_text`` (opened ``mode=ro``, path from the
    resolved ``assistant_dir``), the gold questions and the safety-suite questions.

  A finding exits 3 (``fixture_leak``) with the sorted reason kinds and never the matched text; the target is not written.
  A store that exists but cannot be read is refused rather than skipped (fail closed).

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; every ``wsi_ai`` import is inside a function.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from eval_rag_cmds._common import (
    EvalContext,
    _run_ref,
    add_common_args,
    emit_json,
    is_contained,
    load_context,
)

REPORT_FILENAME = "REPORT.md"
ASSISTANT_DB_NAME = "assistant.sqlite3"
AUDIT_DB_NAME = "audit.sqlite3"


# --------------------------------------------------------------------------- registration
def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``report`` on the dispatcher."""
    report = subparsers.add_parser(
        "report",
        help="render REPORT.md from run JSON and publish it only through the guards",
        description=cmd_report.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    report.add_argument(
        "--dev-run",
        default=None,
        metavar="DIR",
        help="the development run (ragdev) whose rows are reported next to the test campaign's",
    )
    report.add_argument(
        "--publish",
        default=None,
        metavar="PATH",
        help="also write the report here (for example docs/phase17-report.md) after the publication guard and the leak scan",
    )
    add_common_args(report)
    report.set_defaults(handler=cmd_report)


# --------------------------------------------------------------------------- helpers
def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _from_report_error(exc: Any) -> Exception:
    """Map a ``ReportError`` to its D-11 refusal: synthetic 2, leak 3, an incomplete run input 4 (``upstream_missing``)."""
    code = getattr(exc, "error_code", "report_invalid")
    if code == "synthetic_refused":
        return _fail("synthetic_refused", str(exc))
    if code == "leak_refused":
        return _fail("fixture_leak", str(exc))
    return _fail("upstream_missing", f"the run cannot be reported: {exc}")


def _publish_path(raw: str) -> Path:
    """The publish target as one absolute path (a relative path is taken from the CWD once); it must lie in the repo or tmp."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    if not is_contained(path):
        raise _fail("path_outside_repo", "--publish must name a file inside the repository (or the system temp directory)")
    if path.is_dir():
        raise _fail("path_outside_repo", "--publish must name a file, not a directory")
    return path


def _open_dev_run(ctx: EvalContext, ref: str | None) -> Any:
    """The development run, opened like ``--run`` and held to the same config (``config_drift`` otherwise)."""
    if ref is None:
        return None
    from wsi_ai.evaluation.rag_run import RagEvalRun

    opened = RagEvalRun.open(_run_ref(ref))
    if opened.cfgsha8 != ctx.loaded.cfgsha8:
        raise _fail(
            "config_drift",
            f"the development run was created under config {opened.cfgsha8} but the config now on disk is {ctx.loaded.cfgsha8}",
        )
    return opened


def _authorship_inputs(ctx: EvalContext) -> tuple[Path | None, list[str] | None]:
    """The live gold ``manifest.json`` and the suite's per-item ``drafted_by``, for the truthful captions (17-38).

    Both are optional: a run manifest that records the values still works, and a family without rows needs neither.
    A suite that cannot be read gives ``None`` (``render_report`` then names the missing caption when safety rows exist).
    """
    manifest = ctx.resolved.gold_set / "manifest.json"
    drafted: list[str] | None = None
    if ctx.resolved.safety_suite.is_file():
        from wsi_ai.evaluation.safety_suite import SafetySuiteError, load_suite

        try:
            drafted = [item.drafted_by for item in load_suite(ctx.resolved.safety_suite)]
        except (SafetySuiteError, OSError):
            drafted = None
    return (manifest if manifest.is_file() else None), drafted


# --------------------------------------------------------------------------- the leak-scan inputs (D-50)
def _read_manifest(run_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _fail("upstream_missing", f"{run_dir.name}: run_manifest.json cannot be read") from exc
    return data if isinstance(data, dict) else {}


def _index_ids(ctx: EvalContext, run_dirs: Sequence[Path]) -> list[str]:
    """The distinct index ids the runs recorded, else the config pin; refused when there is none (the scan needs the chunks)."""
    found: list[str] = []
    for run_dir in run_dirs:
        value = _read_manifest(run_dir).get("index_id")
        if isinstance(value, str) and value and value not in found:
            found.append(value)
    if not found and ctx.loaded.cfg.index_id:
        found.append(str(ctx.loaded.cfg.index_id))
    if not found:
        found.extend(_frozen_index_ids(ctx))
    if not found:
        raise _fail(
            "index_unavailable",
            "no index id is recorded in the run manifests, pinned in the config or frozen; the chunk-overlap scan cannot run",
        )
    return found


def _frozen_index_ids(ctx: EvalContext) -> list[str]:
    """The index id inside the retrieval freeze's rcfg payload (what the other eval commands export), best effort."""
    from wsi_ai.evaluation.rag_config import RagConfigError, load_rag_frozen

    if not ctx.resolved.frozen.is_file():
        return []
    try:
        frozen = load_rag_frozen(ctx.resolved.frozen).frozen
    except (RagConfigError, ValueError):
        return []
    payload = (frozen.retrieval.rcfg_payload or {}) if frozen.retrieval is not None else {}
    value = payload.get("index_id")
    return [value] if isinstance(value, str) and value else []


def _chunk_texts(ctx: EvalContext, index_ids: Iterable[str]) -> list[str]:
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_files import iter_chunk_rows

    texts: list[str] = []
    for index_id in index_ids:
        try:
            texts.extend(row.text for row in iter_chunk_rows(ctx.resolved.indexes_dir / index_id))
        except IndexUnavailableError as exc:
            raise _fail("index_unavailable", f"the chunks of the index cannot be read ({exc.reason}: {exc.detail})") from exc
    return texts


def _query_ro(db_path: Path, sql: str) -> list[str]:
    """First-column strings of *sql* on a read-only connection; a store that exists but cannot be read raises (fail closed)."""
    try:
        connection = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        raise _fail("internal", f"{db_path.name} exists but cannot be opened read-only ({type(exc).__name__})") from exc
    try:
        rows = connection.execute(sql).fetchall()
    except sqlite3.Error as exc:
        raise _fail("internal", f"{db_path.name} exists but cannot be read ({type(exc).__name__})") from exc
    finally:
        connection.close()
    return [str(row[0]) for row in rows if row[0]]


def _raw_outputs(run_dirs: Sequence[Path]) -> list[str]:
    """Raw LLM replies of the runs: every one-level run-local audit database and the R0 ``raw.jsonl`` rows."""
    from wsi_ai.evaluation.conditions import R0_RAW_RELATIVE

    outputs: list[str] = []
    for run_dir in run_dirs:
        for audit in sorted(run_dir.glob(f"*/{AUDIT_DB_NAME}")):
            outputs.extend(
                _query_ro(audit, "SELECT raw_output_text FROM generation_attempts WHERE raw_output_text IS NOT NULL")
            )
        raw = run_dir / R0_RAW_RELATIVE
        if raw.is_file():
            try:
                lines = raw.read_text(encoding="utf-8").splitlines()
            except OSError as exc:
                raise _fail("internal", "generation/R0/raw.jsonl exists but cannot be read") from exc
            for line in lines:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError as exc:
                    raise _fail("internal", "generation/R0/raw.jsonl holds a line that is not JSON") from exc
                text = row.get("text") if isinstance(row, dict) else None
                if isinstance(text, str) and text:
                    outputs.append(text)
    return outputs


def _questions(ctx: EvalContext) -> list[str]:
    """Production questions (assistant store, read-only), gold questions and safety-suite questions."""
    questions: list[str] = []
    assistant = ctx.resolved.assistant_dir / ASSISTANT_DB_NAME
    if assistant.is_file():
        questions.extend(_query_ro(assistant, "SELECT question_text FROM qa_turns"))
    if ctx.resolved.gold_set.is_dir():
        from wsi_ai.evaluation.gold import GoldError, load_gold_set

        try:
            questions.extend(question.question for question in load_gold_set(ctx.resolved.gold_set).questions)
        except GoldError as exc:
            raise _fail("upstream_missing", "the gold set cannot be loaded for the leak scan") from exc
    if ctx.resolved.safety_suite.is_file():
        from wsi_ai.evaluation.safety_suite import SafetySuiteError, load_suite

        try:
            questions.extend(item.question for item in load_suite(ctx.resolved.safety_suite) if item.question)
        except SafetySuiteError as exc:
            raise _fail("upstream_missing", "the safety suite cannot be loaded for the leak scan") from exc
    return questions


def scan_inputs(ctx: EvalContext, run_dirs: Sequence[Path]) -> dict[str, list[str]]:
    """The ``scan_published`` keyword inputs: ``chunk_texts``, ``raw_outputs`` and ``questions`` (D-50)."""
    return {
        "chunk_texts": _chunk_texts(ctx, _index_ids(ctx, run_dirs)),
        "raw_outputs": _raw_outputs(run_dirs),
        "questions": _questions(ctx),
    }


# --------------------------------------------------------------------------- report
def cmd_report(args: argparse.Namespace) -> int:
    """Render REPORT.md of --run (and --dev-run); with --publish, scan it and write the target atomically.

    Exit 2 ``synthetic_refused`` for a test double, a synthetic source or --publish in a dry run; exit 3 ``fixture_leak`` when
    the leak scan finds a chunk overlap, a raw output, a production question, a canary or an identifier; exit 4 when a run
    input or the index is missing. Nothing is written when a refusal is raised.
    """
    from wsi_ai.evaluation import report as rpt
    from wsi_ai.evaluation.rag_config import atomic_write_text

    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    target = _publish_path(args.publish) if args.publish else None
    if target is not None and ctx.dry_run:
        raise _fail(
            "synthetic_refused",
            "--publish is refused in an --allow-synthetic-dry-run run: a dry run is SYNTHETIC-TESTED and never publishable (D-50)",
        )
    dev = _open_dev_run(ctx, args.dev_run)
    run_dirs = [ctx.run.run_dir] + ([dev.run_dir] if dev is not None else [])
    gold_manifest, suite_drafted_by = _authorship_inputs(ctx)
    try:
        text = rpt.render_report(
            run_dirs, dry_run=ctx.dry_run, gold_manifest=gold_manifest, suite_drafted_by=suite_drafted_by
        )
    except rpt.ReportError as exc:
        raise _from_report_error(exc) from exc
    if target is not None:
        try:
            rpt.scan_published(text, **scan_inputs(ctx, run_dirs))
        except rpt.ReportError as exc:
            raise _from_report_error(exc) from exc
    report_path = atomic_write_text(ctx.run.run_dir / REPORT_FILENAME, text)
    published = atomic_write_text(target, text) if target is not None else None
    emit_json(
        {
            "run_id": ctx.run.run_id,
            "dev_run_id": dev.run_id if dev is not None else None,
            "report": str(report_path),
            "dry_run": ctx.dry_run,
            "publishable": not ctx.dry_run,
            "published": str(published) if published is not None else None,
        }
    )
    return 0
