"""Knowledge umbrella CLI (KB-01, KB-02, KB-03, KB-05).

Never runs at app start or at request time: it groups the curator/CI tools
(``sources``, ``normalize``, ``kg`` and ``index``) behind one entry point.
Each group delegates to its own module's ``main`` — one implementation, so
``python -m wsi_ai.knowledge.cli sources validate …`` prints the same JSON
as ``python -m wsi_ai.knowledge.sources validate …``.

Exit codes (D-06): 0 ok; 2 usage, validation or refusal; 3 integrity; 4 runtime
unavailable; 5 internal error. Stdout carries exactly one JSON object.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from wsi_ai.knowledge import kg as kg_mod
from wsi_ai.knowledge import sources
from wsi_ai.knowledge.normalizers import run as normalize_run
from wsi_ai.knowledge.settings import KnowledgeSettings, resolve_dir_flag


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one stdout JSON object, exit 2."""

    def error(self, message: str) -> Any:
        payload = {
            "ok": False,
            "command": "cli",
            "error": {"code": "usage", "reason": None, "message": message},
            "paths": {},
        }
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    """The umbrella parser: the ``sources``, ``normalize``, ``kg`` and ``index`` groups."""
    parser = _Parser(
        prog="python -m wsi_ai.knowledge.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="group", required=True)
    src = sub.add_parser("sources", help="registry commands (validate, list)")
    src.add_argument(
        "sources_args",
        nargs=argparse.REMAINDER,
        help="arguments for wsi_ai.knowledge.sources",
    )
    nrm = sub.add_parser("normalize", help="normalise pinned raw sources (verify, parse, screen)")
    normalize_run.add_normalize_flags(nrm)
    kgp = sub.add_parser("kg", help="knowledge-graph commands (validate, find-quote)")
    kg_mod.add_kg_commands(kgp.add_subparsers(dest="command", required=True))
    idx = sub.add_parser(
        "index", help="RAG index commands (build, verify, activate, list)"
    )
    add_index_commands(idx.add_subparsers(dest="command", required=True))
    return parser


def _add_index_dir_flags(parser: argparse.ArgumentParser) -> None:
    """The ``--indexes-dir``/``--knowledge-dir`` overrides every index command takes."""
    parser.add_argument(
        "--indexes-dir",
        default=None,
        help="RAG indexes directory; relative resolves against the repo root, never the CWD",
    )
    parser.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD",
    )


def add_index_commands(sub: Any) -> None:
    """Attach the ``build``, ``verify``, ``activate`` and ``list`` commands to *sub*."""
    build = sub.add_parser("build", help="build a RAG index from the pinned corpus")
    build.add_argument(
        "--embedder",
        default=None,
        help="embedder key (default ollama:bge-m3:567m; fake:hash-v1 is synthetic-only)",
    )
    build.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    build.add_argument("--batch-size", type=int, default=1)
    build.add_argument("--gpu-lease", choices=("on", "off"), default="on")
    build.add_argument(
        "--raw-dir",
        action="append",
        default=None,
        help="pinned-raw root, first match wins (repeatable; relative resolves against the repo root)",
    )
    build.add_argument("--normalized-dir", default=None)
    _add_index_dir_flags(build)
    build.add_argument(
        "--reembed",
        action="store_true",
        help="re-run the re-embed audit even when vectors are reused",
    )
    build.add_argument(
        "--dry-run",
        action="store_true",
        help="print identities and counts without writing anything",
    )
    build.add_argument(
        "--keep-failed-tmp",
        action="store_true",
        help="keep the .tmp-* directory when the build fails",
    )

    verify = sub.add_parser("verify", help="verify a published index (exit 3 on any error)")
    verify.add_argument("--index-id", required=True)
    verify.add_argument(
        "--audits", action="store_true", help="also run the stored D-38 audits"
    )
    verify.add_argument(
        "--reembed",
        action="store_true",
        help="re-embed the audit sample (holds the GPU lease like a build)",
    )
    _add_index_dir_flags(verify)

    activate = sub.add_parser("activate", help="make an index the active index")
    activate.add_argument("--index-id", required=True)
    activate.add_argument("--note", default=None)
    activate.add_argument("--by", default=None)
    _add_index_dir_flags(activate)

    listed = sub.add_parser("list", help="list completed published indexes")
    _add_index_dir_flags(listed)
    return sub


def _index_settings(
    args: argparse.Namespace,
) -> tuple[KnowledgeSettings, Path, Path]:
    """``(settings, knowledge_dir, indexes_dir)`` for an index command (D-05).

    Explicit flags resolve against the repo root, never the CWD; unset flags
    fall back to the ``WSI_*`` settings (relative env values stay refused).
    The resolved dirs are written back into the returned settings so the
    builder (which reads its registry from ``settings``) sees the same dirs.
    """
    import dataclasses

    settings = KnowledgeSettings.from_env()
    knowledge_dir = (
        resolve_dir_flag(args.knowledge_dir)
        if args.knowledge_dir is not None
        else settings.knowledge_dir
    )
    indexes_dir = (
        resolve_dir_flag(args.indexes_dir)
        if args.indexes_dir is not None
        else settings.indexes_dir
    )
    settings = dataclasses.replace(
        settings, knowledge_dir=knowledge_dir, indexes_dir=indexes_dir
    )
    return settings, knowledge_dir, indexes_dir


def _index_paths(
    settings: KnowledgeSettings, knowledge_dir: Path, indexes_dir: Path
) -> dict[str, Path]:
    """The absolute paths block every index summary prints (D-05)."""
    return {
        "knowledge_dir": knowledge_dir,
        "knowledge_data_dir": settings.knowledge_data_dir,
        "indexes_dir": indexes_dir,
    }


def _cmd_index_build(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge.index_build import BuildRequest, build_index, plan_build

    settings, knowledge_dir, indexes_dir = _index_settings(args)
    raw_dirs = (
        tuple(resolve_dir_flag(value) for value in args.raw_dir)
        if args.raw_dir
        else None
    )
    normalized_dir = (
        resolve_dir_flag(args.normalized_dir)
        if args.normalized_dir is not None
        else None
    )
    request = BuildRequest(
        settings=settings,
        embedder_key=args.embedder,
        device=args.device,
        batch_size=args.batch_size,
        raw_dirs=raw_dirs,
        normalized_dir=normalized_dir,
        indexes_dir=indexes_dir,
        gpu_lease=(args.gpu_lease == "on"),
        reembed=True if args.reembed else None,
        keep_failed_tmp=bool(args.keep_failed_tmp),
    )
    paths = _index_paths(settings, knowledge_dir, indexes_dir)
    extra: dict[str, Any] = {}
    if raw_dirs is not None:
        extra["raw_dirs"] = [str(part) for part in raw_dirs]
    if normalized_dir is not None:
        paths["normalized_dir"] = normalized_dir
    if args.dry_run:
        plan = plan_build(request)
        return {
            "paths": paths,
            "dry_run": True,
            "index_id": plan.index_id,
            "vectors_id": plan.vectors_id,
            "counts": dict(plan.counts),
            "reuse_candidate": plan.reuse_candidate,
            **extra,
        }
    result = build_index(request)
    return {"paths": paths, **dict(result.summary), **extra}


def _cmd_index_verify(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_files import read_index_manifest
    from wsi_ai.knowledge.index_store import verify_index

    settings, knowledge_dir, indexes_dir = _index_settings(args)
    paths = _index_paths(settings, knowledge_dir, indexes_dir)
    directory = indexes_dir / args.index_id
    reembed_embedder: Any = None
    if args.reembed:
        from wsi_ai.knowledge.embedders import make_embedder
        from wsi_ai.knowledge.index_build import BUILD_LEASE_WAIT_S
        from wsi_ai.runtime.gpu_session import gpu_session

        try:
            manifest = read_index_manifest(indexes_dir, args.index_id)
        except IndexUnavailableError as exc:
            raise IndexUnavailableError(
                "index verification failed",
                reason="index_corrupt",
                detail=exc.detail or exc.reason,
            ) from exc
        key = (manifest.embedder or {}).get("key")
        reembed_embedder = make_embedder(
            key,
            host=settings.ollama_host,
            timeout_s=settings.embed_timeout_s,
            device="cpu",
            environ=None,
        )
        with gpu_session(
            device="cpu",
            mode="on",
            holder_kind="cli",
            holder_id=f"kb_index_verify:{args.index_id}",
            purpose="kb_index_verify",
            ollama_host=settings.ollama_host,
            wait_s=BUILD_LEASE_WAIT_S,
        ):
            report = verify_index(
                directory,
                knowledge_dir=knowledge_dir,
                audits=args.audits,
                reembed_embedder=reembed_embedder,
                environ=None,
            )
    else:
        report = verify_index(
            directory,
            knowledge_dir=knowledge_dir,
            audits=args.audits,
            environ=None,
        )
    if not report.ok:
        first = report.errors[0] if report.errors else None
        exc = IndexUnavailableError(
            "index verification failed",
            reason="index_corrupt",
            detail=first.detail if first is not None else "verification_failed",
        )
        exc.payload_extra = {"index_id": args.index_id, **report.to_dict()}  # type: ignore[attr-defined]
        raise exc
    return {"paths": paths, "index_id": args.index_id, **report.to_dict()}


def _cmd_index_activate(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge.index_store import activate_index

    settings, knowledge_dir, indexes_dir = _index_settings(args)
    pointer = activate_index(
        indexes_dir,
        args.index_id,
        knowledge_dir=knowledge_dir,
        note=args.note,
        by=args.by,
        environ=None,
    )
    return {"paths": _index_paths(settings, knowledge_dir, indexes_dir), **pointer}


def _cmd_index_list(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge.index_files import list_indexes

    settings, knowledge_dir, indexes_dir = _index_settings(args)
    entries = [
        {
            "index_id": manifest.index_id,
            "status": manifest.status,
            "created_at": manifest.runtime.get("created_at"),
            "n_chunks": manifest.counts.get("n_chunks"),
            "n_sources": manifest.counts.get("n_sources"),
            "synthetic": bool(manifest.synthetic),
        }
        for manifest in list_indexes(indexes_dir)
    ]
    return {
        "paths": _index_paths(settings, knowledge_dir, indexes_dir),
        "indexes": entries,
    }


def run_index_command(args: argparse.Namespace) -> int:
    """Run a parsed ``index`` command through ``run_cli`` (shared entry point)."""
    from wsi_ai.knowledge.errors import run_cli

    command = f"index {args.command}"
    if args.command == "build":
        return run_cli(command, lambda: _cmd_index_build(args))
    if args.command == "verify":
        return run_cli(command, lambda: _cmd_index_verify(args))
    if args.command == "activate":
        return run_cli(command, lambda: _cmd_index_activate(args))
    if args.command == "list":
        return run_cli(command, lambda: _cmd_index_list(args))
    raise AssertionError("unreachable")  # pragma: no cover


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: delegate each group to its module's ``main``."""
    args = build_parser().parse_args(argv)
    if args.group == "sources":
        return sources.main(args.sources_args)
    if args.group == "normalize":
        from wsi_ai.knowledge.errors import run_cli as _run_cli

        return _run_cli("normalize", lambda: normalize_run.normalize_from_namespace(args))
    if args.group == "kg":
        return kg_mod.run_kg_command(args)
    if args.group == "index":
        return run_index_command(args)
    raise AssertionError("unreachable")  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
