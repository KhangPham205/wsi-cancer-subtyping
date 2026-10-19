"""Retrieval CLI: search, open plus the vector-free formulate/link/check-templates (D-35).

``main(argv) -> int`` never raises :exc:`SystemExit`, so Phase 11's
``index search`` stub and in-process callers can invoke it directly.
Successful commands print one JSON object (or array) on stdout and log to
stderr; failures print one JSON error object on stdout and return a D-35
exit code (0 ok, including ``insufficient_evidence``; 2 usage or refused;
3 index unavailable or incompatible; 4 llm/gpu unavailable or busy;
5 internal error; 6 ``insufficient_evidence`` with ``--fail-on-insufficient``).

``search`` opens the index once, builds one pack per intent, gates
non-synthetic search on the frozen gold manifest, holds the GPU lease for
Ollama embeds only, and confines ``--out`` under the experiments runs dir.
``open``, ``formulate``, ``link`` and ``check-templates`` show no retrieval
outputs and skip the gate.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.config import RetrieverConfig, RetrievalSettings, resolve_dir_flag
from wsi_ai.retrieval.errors import (
    BackedFactsInvariantError,
    EmbedderUnavailableError,
    IndexIncompatibleError,
    IndexUnavailableError,
    QueryFormulationError,
    RequestValidationError,
    RetrievalError,
    TaskUnsupportedError,
)
from wsi_ai.retrieval.evidence_pack import dump_pack
from wsi_ai.retrieval.forbidden_terms import check_clean
from wsi_ai.retrieval.index import open_rag_index
from wsi_ai.retrieval.kg_runtime import load_kg
from wsi_ai.retrieval.linking import AliasIndex, link_entities, normalize_question
from wsi_ai.retrieval.query_formulation import formulate
from wsi_ai.retrieval.request import ConfidenceInput, RetrievalRequest
from wsi_ai.retrieval.templates import QueryTemplates
from wsi_ai.runtime import paths

__all__ = ["main", "build_parser", "check_gold_freeze"]

DEFAULT_TASK_ID = "tcga_nsclc_luad_lusc"

#: Gold-manifest location inside a knowledge dir (D-35 freeze gate).
_GOLD_MANIFEST_RELATIVE = Path("eval") / "gold_v1" / "manifest.json"

#: ``run.json`` schema tag (D-35).
_RUN_SCHEMA = "retrieval-run/1.0"


def _default_templates() -> Path:
    """The repo ``knowledge/queries/templates.yaml`` (never CWD-relative)."""
    return paths.repo_root() / "knowledge" / "queries" / "templates.yaml"


def build_parser() -> argparse.ArgumentParser:
    """The retrieval parser: ``search | open | formulate | link | check-templates`` (D-35)."""
    parser = argparse.ArgumentParser(
        prog="wsi_ai.retrieval.cli",
        description="Deterministic GraphRAG retrieval over a verified RAG index.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search", help="Retrieve one evidence pack per intent.")
    search.add_argument("--label", default=None, help="Predicted label, e.g. LUAD.")
    search.add_argument("--intent", dest="intents", action="append", default=None,
                        choices=["summary", "next_steps", "follow_up"],
                        help="Repeatable; --question without --intent means follow_up.")
    search.add_argument("--question", default=None, help="Follow-up question (follow_up only).")
    search.add_argument("--lang", default="en", choices=["en", "vi"], help="Output language (recorded only).")
    search.add_argument("--task-id", default=DEFAULT_TASK_ID)
    search.add_argument("--confidence", type=float, default=None, help="Model confidence in [0, 1].")
    search.add_argument("--calibrated", action="store_true", help="The confidence is calibrated.")
    search.add_argument("--result", default=None, help="result.json path (needs Phase 7 model_confidence).")
    search.add_argument("--slide-id", default=None)
    search.add_argument("--inference-id", default=None)
    search.add_argument("--processed-dir", default=None)
    search.add_argument("--index-id", default=None, help="Published index id (default: activation pointer).")
    search.add_argument("--indexes-dir", default=None, help="Index root (default: WSI_INDEXES_DIR).")
    search.add_argument("--knowledge-dir", default=None, help="Knowledge root (default: WSI_KNOWLEDGE_DIR).")
    search.add_argument("--mode", default="hybrid", choices=["hybrid", "vector_only", "kg_only"])
    search.add_argument("--set", dest="overrides", action="append", default=[],
                        metavar="key=value", help="RetrieverConfig override (repeatable).")
    search.add_argument("--trace", action="store_true", help="Write trace.json under --out.")
    search.add_argument("--out", default=None, help="Run directory inside the experiments runs dir.")
    search.add_argument("--lease-wait-s", type=float, default=600.0)
    search.add_argument("--gold-dir", default=None)
    search.add_argument("--gold-split", default="dev", choices=["dev", "test"])
    search.add_argument("--qid", default=None, help="Gold question id (needs --gold-dir).")
    search.add_argument("--before-gold-freeze", action="store_true",
                        help="Override the freeze gate; recorded in run.json.")
    search.add_argument("--fail-on-insufficient", action="store_true",
                        help="Exit 6 when a pack is insufficient_evidence.")

    opened = sub.add_parser("open", help="Open the index and print its status JSON.")
    opened.add_argument("--index-id", default=None)
    opened.add_argument("--indexes-dir", default=None)
    opened.add_argument("--knowledge-dir", default=None)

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


def _stdout(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _log(payload: dict[str, Any]) -> None:
    sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _error(code: str, reason: str, detail: str = "") -> dict[str, Any]:
    return {"error": {"code": code, "reason": reason, "detail": detail}}


def _settings_from_args(args: argparse.Namespace) -> RetrievalSettings:
    """Settings from the process env plus the absolute CLI directory flags (D-06)."""
    keywords: dict[str, Any] = {}
    if args.indexes_dir is not None:
        keywords["indexes_dir"] = resolve_dir_flag(args.indexes_dir)
    if args.knowledge_dir is not None:
        keywords["knowledge_dir"] = resolve_dir_flag(args.knowledge_dir)
    return RetrievalSettings.from_env(os.environ, **keywords)


def check_gold_freeze(knowledge_dir: Path | str, *, synthetic: bool, before_freeze: bool = False) -> bool:
    """The D-35 pre-freeze gate: synthetic indexes and post-freeze runs pass.

    Returns ``True`` when search may proceed; ``False`` means refused
    (``gold_not_frozen``) unless *before_freeze* records the override.  Only
    ``search`` calls this: ``open``, ``formulate``, ``link`` and
    ``check-templates`` show no retrieval outputs and skip the gate.
    """
    if synthetic or before_freeze:
        return True
    try:
        manifest = json.loads((Path(knowledge_dir) / _GOLD_MANIFEST_RELATIVE).read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(manifest, dict) and manifest.get("frozen_at"))


def _coerce_override(key: str, raw: str) -> Any:
    """Coerce one ``--set key=value`` pair against the RetrieverConfig fields (D-35)."""
    fields = {item.name: item.type for item in dataclasses.fields(RetrieverConfig)}
    if key not in fields:
        raise RequestValidationError(
            f"unknown config override {key!r}.", reason="invalid_request", detail=key
        )
    if key == "mode":
        if raw not in ("hybrid", "vector_only", "kg_only"):
            raise RequestValidationError(
                f"invalid mode {raw!r}.", reason="invalid_request", detail=raw
            )
        return raw
    if key == "reranker":
        if raw != "none":
            raise RequestValidationError(
                f"invalid reranker {raw!r}.", reason="invalid_request", detail=raw
            )
        return raw
    annotation = fields[key]
    # Dataclass field types are strings under ``from __future__ import annotations``.
    normalized = str(annotation).strip("'\"")
    try:
        if normalized == "int":
            return int(raw)
        if normalized == "float":
            return float(raw)
    except ValueError:
        raise RequestValidationError(
            f"override {key!r} needs a number.", reason="invalid_request", detail=raw
        ) from None
    return raw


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


def _result_confidence(args: argparse.Namespace) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Task/label/provenance plus confidence from ``--result`` flags (R-30).

    While Phase 7 has not landed ``model_confidence`` these flags exit 2
    (``model_confidence_unavailable``); the import is lazy so the CLI never
    depends on Phase 7 at import time.  When the helper exists, ``(value,
    calibrated)`` comes only from it — no Phase 12 code reads a
    ``calibrated`` key in ``result.json``.
    """
    if args.result is None and args.inference_id is None and args.slide_id is None:
        return None, None
    try:
        from wsi_ai.inference.results import model_confidence  # noqa: PLC0415 — R-30 lazy Phase 7 seam
    except ImportError:
        return None, _error(
            "model_confidence_unavailable", "model_confidence_unavailable",
            "wsi_ai.inference.results.model_confidence is unavailable until Phase 7 lands it",
        )
    try:
        if args.result is not None:
            result = json.loads(Path(args.result).read_bytes().decode("utf-8"))
        else:
            if args.slide_id is None or args.inference_id is None or args.processed_dir is None:
                return None, _error("invalid_request", "invalid_request",
                                     "--slide-id needs --inference-id and --processed-dir")
            from wsi_ai.inference.results import load_inference_result  # noqa: PLC0415 — lazy with the helper

            result = load_inference_result(Path(args.processed_dir), args.slide_id, args.inference_id)
            if result is None:
                return None, _error("invalid_request", "result_unavailable",
                                     "no completed inference result for the given ids")
        value, calibrated = model_confidence(result)
        info = {
            "task_id": result.get("task_id", DEFAULT_TASK_ID),
            "predicted_label": result.get("predicted_class"),
            "model_provenance": result.get("model_provenance"),
            "confidence": ConfidenceInput(value=float(value), calibrated=bool(calibrated)),
        }
        if not isinstance(info["predicted_label"], str) or not info["predicted_label"]:
            return None, _error("invalid_request", "result_unavailable", "result has no predicted_class")
    except Exception as exc:  # noqa: BLE001 — CLI boundary: unreadable results are exit 2
        return None, _error("invalid_request", "result_unreadable", f"{type(exc).__name__}")
    return info, None


def _gold_question(args: argparse.Namespace) -> tuple[str | None, dict[str, Any] | None]:
    """Resolve ``--qid`` through the gold loader (dev split only; test is refused)."""
    if args.gold_split == "test":
        return None, _error("gold_split_test", "gold_split_test", "the test split belongs to Phase 17")
    if args.qid is None:
        return None, None
    if args.gold_dir is None:
        return None, _error("invalid_request", "invalid_request", "--qid needs --gold-dir")
    try:
        from wsi_ai.evaluation.gold import GoldError, load_gold_set  # noqa: PLC0415 — lazy gold seam
    except ImportError as exc:
        return None, _error("invalid_request", "gold_unavailable", f"{type(exc).__name__}")
    try:
        gold = load_gold_set(args.gold_dir)
    except GoldError as exc:
        return None, _error("invalid_request", "gold_invalid", "; ".join(exc.problems[:3]))
    except Exception as exc:  # noqa: BLE001 — CLI boundary: unreadable gold is exit 2
        return None, _error("invalid_request", "gold_unreadable", f"{type(exc).__name__}")
    for item in gold.items:
        if item.qid == args.qid:
            if item.split != "dev":
                return None, _error("gold_split_test", "gold_split_test", f"{args.qid} is not a dev item")
            return item.question, None
    return None, _error("invalid_request", "gold_qid_unknown", args.qid)


def _git_commit() -> str | None:
    """Best-effort short HEAD for run.json; never fails the command."""
    import subprocess

    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(paths.repo_root()),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:  # noqa: BLE001 — run metadata is best effort
        return None
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def _cmd_search(args: argparse.Namespace) -> int:
    intents = list(args.intents or [])
    if args.qid is not None or args.gold_split == "test":
        gold_question, failure = _gold_question(args)
        if failure is not None:
            _stdout(failure)
            return 2
        assert gold_question is not None
        if args.question is not None:
            _stdout(_error("invalid_request", "invalid_request", "--qid and --question are exclusive"))
            return 2
        args.question = gold_question
    if args.question is not None and not intents:
        intents = ["follow_up"]
    if not intents:
        _stdout(_error("invalid_request", "invalid_request", "an --intent or --question is required"))
        return 2
    if args.question is not None and "follow_up" not in intents:
        _stdout(_error("invalid_request", "invalid_request", "--question needs --intent follow_up"))
        return 2
    result_info, failure = _result_confidence(args)
    if failure is not None:
        _stdout(failure)
        return 2
    try:
        settings = _settings_from_args(args)
    except Exception as exc:  # noqa: BLE001 — bad env/flags are exit 2
        _stdout(_error("config_invalid", "config_invalid", f"{type(exc).__name__}"))
        return 2
    try:
        index = open_rag_index(settings, args.index_id)
    except (IndexUnavailableError, IndexIncompatibleError) as exc:
        _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
        return 3
    except RetrievalError as exc:
        _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
        return 5
    if not check_gold_freeze(settings.knowledge_dir, synthetic=index.synthetic,
                              before_freeze=args.before_gold_freeze):
        _stdout(_error("gold_not_frozen", "gold_not_frozen",
                       "no system outputs before the gold freeze (use --before-gold-freeze to override)"))
        return 2
    out_dir: Path | None = None
    if args.out is not None:
        try:
            out_dir = paths.assert_run_dir_allowed(Path(args.out))
        except Exception as exc:  # noqa: BLE001 — outside-runs fails before any pack prints
            _stdout(_error("outside_runs", "outside_runs", f"{type(exc).__name__}"))
            return 2
    if args.before_gold_freeze and not index.synthetic:
        _log({"warning": "before_gold_freeze",
              "detail": "pre-freeze system output; declare at sign-off (no_system_outputs_viewed=false)"})
    try:
        overrides = {}
        for pair in args.overrides:
            if "=" not in pair:
                raise RequestValidationError(
                    f"override {pair!r} needs key=value.", reason="invalid_request", detail=pair)
            key, _, raw = pair.partition("=")
            overrides[key] = _coerce_override(key, raw)
        config = RetrieverConfig(mode=args.mode, **overrides)
    except (RequestValidationError, TypeError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or "invalid_request"
        _stdout(_error("invalid_request", reason, getattr(exc, "detail", None) or ""))
        return 2
    label = args.label or (result_info or {}).get("predicted_label")
    if label is None:
        _stdout(_error("invalid_request", "invalid_request", "--label is required"))
        return 2
    task_id = (result_info or {}).get("task_id", args.task_id)
    if result_info is not None:
        confidence = result_info["confidence"]
    else:
        confidence = (
            ConfidenceInput(value=args.confidence, calibrated=args.calibrated)
            if args.confidence is not None
            else None
        )
    model_provenance = (result_info or {}).get("model_provenance")
    lease_held = False
    lease = None
    provider = getattr(getattr(index, "embedder_spec", None), "provider", "fake")
    if provider == "ollama":
        try:
            from wsi_ai.runtime import gpu_lease as lease_mod  # noqa: PLC0415 — lazy so absence exits 4
        except ImportError:
            _stdout(_error("gpu_lease_unavailable", "gpu_lease_unavailable",
                           "wsi_ai.runtime.gpu_lease is missing; no bypass exists"))
            return 4
        try:
            lease = lease_mod.GpuLease(
                paths.gpu_lock_path(), holder_kind="cli",
                holder_id=f"rag_search_{os.getpid()}", purpose="rag_search",
            )
            lease.acquire(timeout_s=float(args.lease_wait_s))
            lease_held = True
        except Exception as exc:  # noqa: BLE001 — busy or misconfigured lease is exit 4
            code = getattr(exc, "error_code", None) or "gpu_busy"
            reason = getattr(exc, "reason", None) or "lease_timeout"
            _stdout(_error(code, reason, f"{type(exc).__name__}"))
            return 4
    try:
        from wsi_ai.retrieval.retriever import GraphRAGRetriever

        embedder = _search_embedder(index, settings)
        retriever = GraphRAGRetriever(index, embedder, config=config)
        packs: list[dict[str, Any]] = []
        traces: list[dict[str, Any]] = []
        for intent in intents:
            try:
                req = RetrievalRequest(
                    task_id=task_id,
                    predicted_label=label,
                    intent=intent,  # type: ignore[arg-type]
                    question=args.question if intent == "follow_up" else None,
                    confidence=confidence,
                    output_language=args.lang,  # type: ignore[arg-type]
                )
            except Exception as exc:  # noqa: BLE001 — pydantic wraps contract violations here
                _stdout(_error("invalid_request", "invalid_request", f"{type(exc).__name__}"))
                return 2
            try:
                pack, trace = retriever.retrieve_with_trace(req)
            except (IndexUnavailableError, IndexIncompatibleError) as exc:
                _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
                return 3
            except EmbedderUnavailableError as exc:
                _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
                return 4
            except TaskUnsupportedError as exc:
                _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
                return 3
            except (RequestValidationError, ValueError) as exc:
                _stdout(_error("invalid_request", getattr(exc, "reason", None) or "invalid_request", ""))
                return 2
            except (QueryFormulationError, BackedFactsInvariantError, RetrievalError) as exc:
                _stdout(_error("internal_error", getattr(exc, "reason", None) or "internal_error",
                               f"{type(exc).__name__}"))
                return 5
            packs.append(dump_pack(pack))
            traces.append({"intent": intent, "trace": trace.to_dict()})
    finally:
        if lease is not None and lease_held:
            try:
                lease.release()
            except Exception:  # noqa: BLE001 — release is best effort after retrieval
                pass
    _log({"resolved_paths": {
        "indexes_dir": str(settings.indexes_dir),
        "knowledge_dir": str(settings.knowledge_dir),
        **({"out": str(resolve_dir_flag(args.out))} if args.out is not None else {}),
    }})
    _stdout(packs[0] if len(packs) == 1 else packs)
    exit_code = 0
    if out_dir is not None:
        try:
            _write_out_files(out_dir, packs, traces, args, settings, index, retriever, lease_held,
                             task_id=task_id, label=label, model_provenance=model_provenance)
        except (RequestValidationError, ValueError) as exc:
            _stdout(_error("internal_error", "internal_error", f"{type(exc).__name__}"))
            return 5
    if args.fail_on_insufficient and any(pack.get("status") == "insufficient_evidence" for pack in packs):
        exit_code = 6
    return exit_code


def _search_embedder(index: Any, settings: RetrievalSettings) -> Any:
    """Build the pinned query embedder for a search (D-23).

    The opened index keeps the spec, not the backend: the CLI rebuilds the
    pinned embedder from the manifest mapping, so the digest check runs on
    every search.  Lazy import: the constructor pulls httpx/numpy.
    """
    from wsi_ai.retrieval.embedding import make_query_embedder  # noqa: PLC0415 — D-02 lazy

    manifest = getattr(index, "manifest", None)
    mapping = getattr(manifest, "embedder", None)
    if not isinstance(mapping, Mapping):
        raise RetrievalError(
            "search needs a manifest embedder mapping.",
            reason="internal_error",
            detail="manifest_without_embedder",
        )
    return make_query_embedder(
        dict(mapping),
        host=settings.ollama_host,
        timeout_s=settings.embed_timeout_s,
        environ=settings.opener_environ(),
    )


def _write_out_files(
    out_dir: Path,
    packs: list[dict[str, Any]],
    traces: list[dict[str, Any]],
    args: argparse.Namespace,
    settings: RetrievalSettings,
    index: Any,
    retriever: Any,
    lease_held: bool,
    *,
    task_id: str,
    label: str,
    model_provenance: Any = None,
) -> None:
    """Write evidence.json, trace.json (with --trace) and run.json under *out_dir* (D-35)."""
    from wsi_ai.evidence_io import write_evidence_json

    out_dir.mkdir(parents=True, exist_ok=True)
    evidence_sha = write_evidence_json(out_dir / "evidence.json", packs)
    if args.trace:
        (out_dir / "trace.json").write_text(
            json.dumps({"schema": "retrieval-trace/1.0", "traces": traces}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    run: dict[str, Any] = {
        "schema": _RUN_SCHEMA,
        "honesty_level": "SYNTHETIC-TESTED" if index.synthetic else "REAL-VERIFIED",
        "synthetic": bool(index.synthetic),
        "index_identity": retriever.index_identity(),
        "request": {
            "task_id": task_id,
            "predicted_label": label,
            "intents": list(args.intents or []),
            "output_language": args.lang,
            "question_sha256": next(
                (pack["input"]["question_sha256"] for pack in packs if pack["input"]["question_sha256"]),
                None,
            ),
        },
        "config_overrides": {pair.split("=", 1)[0]: pair.split("=", 1)[1] for pair in args.overrides if "=" in pair},
        "evidence_sha256": evidence_sha,
        "gpu_lease": "held" if lease_held else "not_needed",
        "before_gold_freeze": bool(args.before_gold_freeze),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(),
    }
    if model_provenance is not None:
        run["model_provenance"] = model_provenance
    (out_dir / "run.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _cmd_open(args: argparse.Namespace) -> int:
    try:
        settings = _settings_from_args(args)
    except Exception as exc:  # noqa: BLE001 — bad env/flags are exit 2
        _stdout(_error("config_invalid", "config_invalid", f"{type(exc).__name__}"))
        return 2
    try:
        index = open_rag_index(settings, args.index_id)
    except (IndexUnavailableError, IndexIncompatibleError) as exc:
        _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
        return 3
    except RetrievalError as exc:
        _stdout(_error(exc.error_code, exc.reason or exc.error_code, exc.detail or ""))
        return 5
    _stdout({
        "ok": True,
        "command": "open",
        "index_id": index.index_id,
        "synthetic": bool(index.synthetic),
        "verified": bool(index.verified),
        "hydrate_ms": float(index.hydrate_ms),
        "n_chunks": len(index.chunks),
        "embedder": getattr(getattr(index, "embedder_spec", None), "key", None),
        "paths": {
            "indexes_dir": str(settings.indexes_dir),
            "knowledge_dir": str(settings.knowledge_dir),
        },
    })
    return 0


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
    """Run the CLI; return the D-35 exit code, never raise SystemExit."""
    parser = build_parser()
    args_list = list(argv) if argv is not None else None
    if args_list and len(args_list) >= 2 and args_list[0] == "search" and args_list[1] == "--":
        # Tolerance for stub forwarding: Phase 11's ``index search`` parser
        # only passes ``--``-separated positionals through its REMAINDER, so
        # ``index search -- --label …`` arrives with the separator intact.
        # (Bare ``index search --label …`` is refused by that parser before
        # forwarding — a Phase 11-owned gap recorded for 12-11, which owns
        # the SC-1 runs.)
        args_list = ["search", *args_list[2:]]
    try:
        args = parser.parse_args(args_list)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    try:
        if args.command == "search":
            return _cmd_search(args)
        if args.command == "open":
            return _cmd_open(args)
        if args.command == "formulate":
            return _cmd_formulate(args)
        if args.command == "link":
            return _cmd_link(args)
        if args.command == "check-templates":
            return _cmd_check_templates(args)
    except Exception as exc:  # noqa: BLE001 — CLI boundary: unexpected failures are exit 5
        _stdout(_error("internal_error", "internal_error", f"{type(exc).__name__}: {exc}"))
        return 5
    _stdout(_error("invalid_request", "unknown_command", str(args.command)))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
