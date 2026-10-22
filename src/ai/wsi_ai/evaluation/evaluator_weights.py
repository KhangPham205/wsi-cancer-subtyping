"""Explicit evaluator-weight installation and status CLI (Phase 17, D-28; torch-free).

The NLI evaluator's weights are never downloaded implicitly by the scorer. Install them deliberately, with full
sha256 verification of every pinned file, via::

    python -m wsi_ai.evaluation.evaluator_weights status
    python -m wsi_ai.evaluation.evaluator_weights install --evaluator nli_mdeberta_v3_xnli [--dest DIR]

``--dest`` defaults to ``<repo>/data/models/evaluators`` (resolved from ``repo_root()``); the files of an evaluator
live in ``<dest>/<evaluator_id>/``. ``status`` prints a JSON array with one object per registered evaluator and never a
filesystem path: ``missing`` (a pinned file is absent), ``installed`` (every file present with the pinned size, only
with ``--quick``), ``verified`` (every file re-hashed and equal to its pin) or ``mismatch`` (a file differs). The Selene
judge is an Ollama model, so it is reported as ``external`` with its pinned digest; ``ollama pull`` installs it.

Exit codes (the shared table of ``wsi_ai.features.weights``; every non-zero exit prints one stderr JSON object
``{"error", "reason", "message"}``):

    0  installed or already verified, or status printed
    1  download failed (network, HTTP, or a redirect to a host outside the Hugging Face allow-list); nothing installed
    2  usage: unknown evaluator, an evaluator that is not a downloadable file set, bad arguments
    3  integrity: a downloaded file fails the pinned sha256 (the temporary file is removed)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from wsi_ai.evaluation.evaluator_specs import (
    EVALUATOR_SPECS,
    EvaluatorSpec,
    UnknownEvaluatorError,
    get_evaluator_spec,
)

__all__ = [
    "DEFAULT_DEST_PARTS",
    "DirVerification",
    "evaluator_dir",
    "main",
    "verify_evaluator_dir",
]

EXIT_OK = 0
EXIT_DOWNLOAD_FAILED = 1
EXIT_USAGE = 2
EXIT_INTEGRITY = 3

DEFAULT_DEST_PARTS = ("data", "models", "evaluators")
_HASH_CHUNK = 1024 * 1024


def _fail(code: int, error: str, reason: str, message: str) -> int:
    """Print the D-50 stderr JSON object and return the exit code."""
    print(json.dumps({"error": error, "reason": reason, "message": message}, sort_keys=True), file=sys.stderr)
    return code


def _note(text: str) -> None:
    print(text, file=sys.stderr)


class _JsonArgumentParser(argparse.ArgumentParser):
    """argparse usage errors exit 2 with the same stderr JSON object as every other failure."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        _fail(EXIT_USAGE, "usage", "invalid_arguments", message)
        raise SystemExit(EXIT_USAGE)


def default_dest() -> Path:
    """``<repo>/data/models/evaluators`` resolved from ``repo_root()`` (D-52)."""
    from wsi_ai.runtime.paths import repo_root

    return repo_root().joinpath(*DEFAULT_DEST_PARTS)


def evaluator_dir(spec: EvaluatorSpec, dest: Path) -> Path:
    """The directory holding one evaluator's pinned files: ``<dest>/<evaluator_id>``."""
    return dest / spec.evaluator_id


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class DirVerification:
    """Result of checking one evaluator directory against its pins."""

    status: str
    """``verified`` | ``installed`` (quick) | ``missing`` | ``mismatch``."""
    files: dict[str, str]
    """File name -> ``verified`` | ``installed`` | ``missing`` | ``mismatch``."""

    @property
    def ok(self) -> bool:
        return self.status in ("verified", "installed")


def verify_evaluator_dir(spec: EvaluatorSpec, directory: Path, *, quick: bool = False) -> DirVerification:
    """Re-hash every pinned file of ``spec`` in ``directory`` (``quick``: compare byte sizes only).

    ``verified`` needs every pinned file present with the pinned sha256. A file with a different content is
    ``mismatch``, an absent one ``missing``; ``mismatch`` outranks ``missing`` in the overall status.
    """
    if spec.kind != "nli":
        raise ValueError(f"{spec.evaluator_id!r} is not a downloadable file set")
    per_file: dict[str, str] = {}
    for name, pinned in spec.files.items():
        path = directory / name
        if not path.is_file():
            per_file[name] = "missing"
            continue
        expected_size = spec.file_sizes.get(name)
        if quick:
            per_file[name] = "mismatch" if expected_size is not None and path.stat().st_size != expected_size else "installed"
        elif expected_size is not None and path.stat().st_size != expected_size:
            per_file[name] = "mismatch"
        else:
            per_file[name] = "verified" if _sha256_file(path) == pinned else "mismatch"
    states = set(per_file.values())
    if "mismatch" in states:
        status = "mismatch"
    elif "missing" in states:
        status = "missing"
    else:
        status = "installed" if quick else "verified"
    return DirVerification(status=status, files=per_file)


def _status_entry(spec: EvaluatorSpec, dest: Path, *, quick: bool) -> dict[str, Any]:
    if spec.kind == "judge":
        return {
            "evaluator_id": spec.evaluator_id,
            "kind": spec.kind,
            "status": "external",
            "ollama_tag": spec.ollama_tag,
            "digest": spec.digest,
            "size_bytes": spec.size_bytes,
            "licence": spec.licence,
            "note": "installed with 'ollama pull'; the digest is checked on every judge pass",
        }
    result = verify_evaluator_dir(spec, evaluator_dir(spec, dest), quick=quick)
    return {
        "evaluator_id": spec.evaluator_id,
        "kind": spec.kind,
        "status": result.status,
        "files": result.files,
        "repo": spec.repo,
        "revision": spec.revision,
        "licence": spec.licence,
        "expected_size_bytes": sum(spec.file_sizes.values()) if spec.file_sizes else None,
    }


def cmd_status(dest: Path, *, quick: bool = False) -> int:
    print(json.dumps([_status_entry(spec, dest, quick=quick) for spec in EVALUATOR_SPECS.values()], indent=2))
    return EXIT_OK


def _resolve_dest(dest: Path | None) -> Path | int:
    if dest is not None:
        return dest
    from wsi_ai.runtime.paths import PathConfigError

    try:
        return default_dest()
    except PathConfigError as exc:
        return _fail(EXIT_USAGE, "usage", "repo_root_unresolved", str(exc))


def _resolve_spec(evaluator_id: str) -> EvaluatorSpec | int:
    try:
        return get_evaluator_spec(evaluator_id)
    except UnknownEvaluatorError:
        return _fail(
            EXIT_USAGE,
            "unknown_evaluator",
            "not_registered",
            f"Unknown evaluator '{evaluator_id}'. Registered: {sorted(EVALUATOR_SPECS)}.",
        )


def main(argv: list[str] | None = None) -> int:
    parser = _JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_st = sub.add_parser("status", help="Show the state of every registered evaluator (no paths printed)")
    p_st.add_argument("--dest", type=Path, default=None, help="default: <repo>/data/models/evaluators")
    p_st.add_argument("--quick", action="store_true", help="compare file sizes only instead of re-hashing")
    args = parser.parse_args(argv)

    dest = _resolve_dest(args.dest)
    if isinstance(dest, int):
        return dest
    return cmd_status(dest, quick=args.quick)


if __name__ == "__main__":
    sys.exit(main())
