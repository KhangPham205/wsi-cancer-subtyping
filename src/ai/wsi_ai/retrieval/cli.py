"""Vector-free retrieval CLI subset: formulate, link, check-templates (D-35 part).

``main(argv) -> int`` never raises :exc:`SystemExit`, so Phase 11's
``index search`` stub and in-process callers can invoke it directly.
Successful commands print one JSON object on stdout and log to stderr;
failures print one JSON error object on stdout and return a D-35 exit
code (0 ok; 2 usage/refused; 3 unavailable/incompatible; 4
llm/gpu — unused here; 5 internal error).

The ``formulate`` path needs no vectors, no index and no Ollama.  ``search``
and ``open`` stay for 12-07.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.config import RetrieverConfig, resolve_dir_flag
from wsi_ai.retrieval.errors import (
    QueryFormulationError,
    RequestValidationError,
    TaskUnsupportedError,
)
from wsi_ai.retrieval.forbidden_terms import check_clean
from wsi_ai.retrieval.kg_runtime import load_kg
from wsi_ai.retrieval.linking import AliasIndex, link_entities, normalize_question
from wsi_ai.retrieval.query_formulation import formulate
from wsi_ai.retrieval.request import ConfidenceInput, RetrievalRequest
from wsi_ai.retrieval.templates import QueryTemplates
from wsi_ai.runtime import paths

__all__ = ["main", "build_parser"]

DEFAULT_TASK_ID = "tcga_nsclc_luad_lusc"


def _default_templates() -> Path:
    """The repo ``knowledge/queries/templates.yaml`` (never CWD-relative)."""
    return paths.repo_root() / "knowledge" / "queries" / "templates.yaml"


def build_parser() -> argparse.ArgumentParser:
    """The ``formulate | link | check-templates`` parser (D-35 part)."""
    parser = argparse.ArgumentParser(
        prog="wsi_ai.retrieval.cli",
        description="Inspect deterministic query formulation qf-1.0.0 (no vectors, no Ollama).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    form = sub.add_parser("formulate", help="Print the QueryPlan for a label/intent.")
    form.add_argument("--label", required=True, help="Predicted label, e.g. LUAD.")
    form.add_argument("--intent", required=True, choices=["summary", "next_steps", "follow_up"])
    form.add_argument("--question", default=None, help="Follow-up question (follow_up only).")
    form.add_argument("--confidence", type=float, default=None, help="Model confidence in [0, 1].")
    form.add_argument("--calibrated", action="store_true", help="The confidence is calibrated.")
    form.add_argument("--task-id", default=DEFAULT_TASK_ID)
    form.add_argument("--kg", required=True, help="Authored *.kg.yaml path.")
    form.add_argument("--templates", default=None, help="Templates YAML (default: repo file).")
    form.add_argument("--lang", default="en", choices=["en", "vi"], help="Output language (recorded only).")

    link = sub.add_parser("link", help="Print the linked entities for a question.")
    link.add_argument("--question", required=True)
    link.add_argument("--kg", required=True, help="Authored *.kg.yaml path.")

    check = sub.add_parser("check-templates", help="Validate templates against the KG schema.")
    check.add_argument("--templates", default=None, help="Templates YAML (default: repo file).")
    check.add_argument("--kg", default=None, help="Optional authored *.kg.yaml to load alongside.")
    return parser


def _stdout(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _log(payload: dict[str, Any]) -> None:
    sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _error(code: str, reason: str, detail: str = "") -> dict[str, Any]:
    return {"error": {"code": code, "reason": reason, "detail": detail}}


def _load_templates(path: Path) -> tuple[QueryTemplates | None, dict[str, Any] | None]:
    try:
        templates = QueryTemplates.load(
            path,
            topics=knowledge_io.payload_topics(),
            relation_names=knowledge_io.kg_relation_names(),
        )
    except QueryFormulationError as exc:
        return None, _error("templates_incompatible", exc.reason or "invalid_templates", exc.detail or "")
    return templates, None


def _load_kg(path: str) -> tuple[Any, dict[str, Any] | None]:
    try:
        kg_file = knowledge_io.load_kg_file(path)
        kg = load_kg(kg_file)
    except Exception as exc:  # noqa: BLE001 — CLI boundary: every load failure is exit 3
        return None, _error("index_unavailable", "kg_unreadable", f"{type(exc).__name__}: {exc}")
    return (kg, kg_file), None


def _cmd_formulate(args: argparse.Namespace) -> int:
    templates_path = Path(args.templates) if args.templates else _default_templates()
    templates, failure = _load_templates(templates_path)
    if failure is not None:
        _stdout(failure)
        return 3
    assert templates is not None
    loaded, failure = _load_kg(args.kg)
    if failure is not None:
        _stdout(failure)
        return 3
    assert loaded is not None
    kg, kg_file = loaded
    try:
        confidence = (
            ConfidenceInput(value=args.confidence, calibrated=args.calibrated)
            if args.confidence is not None
            else None
        )
        req = RetrievalRequest(
            task_id=args.task_id,
            predicted_label=args.label,
            intent=args.intent,
            question=args.question,
            confidence=confidence,
            output_language=args.lang,
        )
    except RequestValidationError as exc:
        _stdout(_error("invalid_request", exc.reason or "invalid_request", exc.detail or ""))
        return 2
    except Exception as exc:  # noqa: BLE001 — pydantic wraps contract violations here
        from pydantic import ValidationError as _ValidationError

        if isinstance(exc, _ValidationError):
            _stdout(_error("invalid_request", "invalid_request", str(exc.errors()[0].get("msg", exc))))
            return 2
        _stdout(_error("internal_error", "internal_error", f"{type(exc).__name__}"))
        return 5
    try:
        plan = formulate(
            req, kg, AliasIndex.build(kg_file), templates, RetrieverConfig()
        )
    except TaskUnsupportedError as exc:
        _stdout(_error("task_unsupported", exc.reason or "kg_label_unmapped", exc.detail or ""))
        return 3
    except (QueryFormulationError, RequestValidationError) as exc:
        code = "invalid_request" if isinstance(exc, RequestValidationError) else "internal_error"
        _stdout(_error(code, exc.reason or code, exc.detail or ""))
        return 2 if isinstance(exc, RequestValidationError) else 5
    _log({"resolved_paths": {"templates": str(templates_path), "kg": str(resolve_dir_flag(args.kg))}})
    out = plan.to_dict()
    out["plan_sha256"] = plan.plan_sha256
    _stdout(out)
    return 0


def _cmd_link(args: argparse.Namespace) -> int:
    loaded, failure = _load_kg(args.kg)
    if failure is not None:
        _stdout(failure)
        return 3
    assert loaded is not None
    kg, kg_file = loaded
    try:
        normalised = normalize_question(args.question)
        entities = link_entities(args.question, AliasIndex.build(kg_file))
    except RequestValidationError as exc:
        _stdout(_error("invalid_request", exc.reason or "invalid_request", exc.detail or ""))
        return 2
    _stdout(
        {
            "question": normalised.text,
            "question_sha256": normalised.question_sha256,
            "linked_entities": [
                {
                    "node_id": entity.node_id,
                    "matched_key": entity.matched_key,
                    "lang": entity.lang,
                    "start": entity.start,
                    "end": entity.end,
                    "via": entity.via,
                }
                for entity in entities
            ],
        }
    )
    return 0


def _cmd_check_templates(args: argparse.Namespace) -> int:
    templates_path = Path(args.templates) if args.templates else _default_templates()
    templates, failure = _load_templates(templates_path)
    if failure is not None:
        _stdout(failure)
        return 3
    assert templates is not None
    try:
        check_clean(str(templates.confidence["low_band_facet"]["t"]), scope="confidence-template")
    except QueryFormulationError as exc:
        _stdout(_error("templates_incompatible", exc.reason or "forbidden_term", exc.detail or ""))
        return 3
    counts: dict[str, Any] = {}
    if args.kg:
        loaded, kg_failure = _load_kg(args.kg)
        if kg_failure is not None:
            _stdout(kg_failure)
            return 3
        assert loaded is not None
        kg, _ = loaded
        counts = {"kg_nodes": len(kg), "kg_edges": int(kg.graph.number_of_edges())}
    _stdout(
        {
            "ok": True,
            "qf_version": templates.qf_version,
            "templates_sha256": templates.sha256,
            "intents": sorted(templates.intents),
            **counts,
        }
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI subset; return the D-35 exit code, never raise SystemExit."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    try:
        if args.command == "formulate":
            return _cmd_formulate(args)
        if args.command == "link":
            return _cmd_link(args)
        if args.command == "check-templates":
            return _cmd_check_templates(args)
    except Exception as exc:  # noqa: BLE001 — CLI boundary: unexpected failures are exit 5
        _stdout(_error("internal_error", "internal_error", f"{type(exc).__name__}: {exc}"))
        return 5
    _stdout(_error("invalid_request", "unknown_command", f"search/open land in 12-07: {args.command}"))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
