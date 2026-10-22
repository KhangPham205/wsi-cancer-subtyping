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
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import httpx

from wsi_ai.evaluation.evaluator_specs import (
    EVALUATOR_SPECS,
    EvaluatorSpec,
    UnknownEvaluatorError,
    get_evaluator_spec,
)

__all__ = [
    "DEFAULT_DEST_PARTS",
    "DirVerification",
    "EvaluatorInstallError",
    "evaluator_dir",
    "install_evaluator",
    "is_allowed_download_url",
    "main",
    "verify_evaluator_dir",
]

EXIT_OK = 0
EXIT_DOWNLOAD_FAILED = 1
EXIT_USAGE = 2
EXIT_INTEGRITY = 3

DEFAULT_DEST_PARTS = ("data", "models", "evaluators")
_HASH_CHUNK = 1024 * 1024
_HF_ROOT = "https://huggingface.co"
_MAX_REDIRECTS = 5
_TIMEOUT = httpx.Timeout(30.0, read=120.0)
_ALLOWED_HOST = "huggingface.co"
_ALLOWED_HOST_SUFFIXES = (".hf.co", ".huggingface.co")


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


# ------------------------------------------------------------------ install
class EvaluatorInstallError(Exception):
    """An install step failed; ``exit_code`` follows the shared exit-code table."""

    def __init__(self, exit_code: int, error: str, reason: str, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.error = error
        self.reason = reason
        self.message = message


def is_allowed_download_url(url: httpx.URL) -> bool:
    """True for https on ``huggingface.co`` or a host ending in ``.hf.co`` / ``.huggingface.co`` (RESEARCH A4).

    The resolve URLs redirect to a CDN host; anything else, a plain-http hop or a non-default port is refused.
    """
    host = (url.host or "").lower()
    if url.scheme != "https" or url.port not in (None, 443):
        return False
    return host == _ALLOWED_HOST or host.endswith(_ALLOWED_HOST_SUFFIXES)


def _guard_request(request: httpx.Request) -> None:
    """Request hook: runs before every hop, so a foreign redirect target never receives a request."""
    if not is_allowed_download_url(request.url):
        raise EvaluatorInstallError(
            EXIT_DOWNLOAD_FAILED,
            "download_failed",
            "foreign_redirect_host",
            f"Refused a download hop to host '{request.url.host}': only huggingface.co, *.hf.co and "
            "*.huggingface.co are allowed.",
        )


def _download_file(client: httpx.Client, url: str, target: Path, sha256_hex: str, expected_size: int | None) -> None:
    """Stream ``url`` into ``<dir>/.tmp-<name>``, verify the sha256, rename atomically; always clean up."""
    tmp = target.with_name(f".tmp-{target.name}")
    try:
        digest = hashlib.sha256()
        written = 0
        with client.stream("GET", url) as response:
            response.raise_for_status()
            if not is_allowed_download_url(response.url):  # defence in depth: the final URL, after all redirects
                raise EvaluatorInstallError(
                    EXIT_DOWNLOAD_FAILED, "download_failed", "foreign_redirect_host", "The final download host is not allowed."
                )
            with open(tmp, "wb") as handle:
                for chunk in response.iter_bytes(_HASH_CHUNK):
                    written += len(chunk)
                    if expected_size is not None and written > expected_size:
                        raise EvaluatorInstallError(
                            EXIT_INTEGRITY, "checksum_failed", "download_size_mismatch", f"'{target.name}' is larger than pinned."
                        )
                    digest.update(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
        if digest.hexdigest() != sha256_hex:
            raise EvaluatorInstallError(
                EXIT_INTEGRITY, "checksum_failed", "download_digest_mismatch", f"'{target.name}' failed the pinned sha256."
            )
        os.replace(tmp, target)
    except EvaluatorInstallError:
        raise
    except httpx.HTTPError as exc:
        raise EvaluatorInstallError(
            EXIT_DOWNLOAD_FAILED, "download_failed", "transport", f"Download of '{target.name}' failed ({type(exc).__name__})."
        ) from None
    except OSError as exc:
        raise EvaluatorInstallError(
            EXIT_DOWNLOAD_FAILED, "download_failed", "filesystem", f"Writing '{target.name}' failed ({type(exc).__name__})."
        ) from None
    finally:
        tmp.unlink(missing_ok=True)


def install_evaluator(spec: EvaluatorSpec, dest: Path, *, transport: httpx.BaseTransport | None = None) -> dict[str, str]:
    """Download every pinned file of ``spec`` into ``<dest>/<evaluator_id>/``; verify each, never keep a bad file.

    Returns ``{file: "already_verified" | "installed"}``. One ``httpx.Client`` with ``follow_redirects=True`` (the resolve
    URLs redirect to the CDN) and ``trust_env=False`` (no proxy or netrc credentials); a request hook refuses any hop
    outside the Hugging Face host allow-list. Raises ``EvaluatorInstallError`` (exit 1 transport/host, 3 integrity).
    """
    if spec.kind != "nli":
        raise EvaluatorInstallError(
            EXIT_USAGE,
            "not_installable",
            "ollama_model",
            f"'{spec.evaluator_id}' is an Ollama model; install it with: ollama pull {spec.ollama_tag}",
        )
    directory = evaluator_dir(spec, dest)
    directory.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    with httpx.Client(
        follow_redirects=True,
        trust_env=False,
        transport=transport,
        timeout=_TIMEOUT,
        max_redirects=_MAX_REDIRECTS,
        event_hooks={"request": [_guard_request]},
    ) as client:
        for name, sha256_hex in spec.files.items():
            target = directory / name
            if target.is_file() and _sha256_file(target) == sha256_hex:
                results[name] = "already_verified"
                continue
            url = f"{_HF_ROOT}/{spec.repo}/resolve/{spec.revision}/{name}"
            _note(f"Downloading {name} ({spec.licence})")
            _download_file(client, url, target, sha256_hex, spec.file_sizes.get(name))
            results[name] = "installed"
    return results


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


def cmd_install(evaluator_id: str, dest: Path | None, *, transport: httpx.BaseTransport | None) -> int:
    spec = _resolve_spec(evaluator_id)
    if isinstance(spec, int):
        return spec
    resolved = _resolve_dest(dest)
    if isinstance(resolved, int):
        return resolved
    try:
        results = install_evaluator(spec, resolved, transport=transport)
    except EvaluatorInstallError as exc:
        return _fail(exc.exit_code, exc.error, exc.reason, exc.message)
    print(json.dumps({"evaluator_id": spec.evaluator_id, "status": "verified", "files": results}, indent=2))
    return EXIT_OK


def main(argv: list[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    parser = _JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_in = sub.add_parser("install", help="Download and verify the pinned files of one evaluator")
    p_in.add_argument("--evaluator", required=True)
    p_in.add_argument("--dest", type=Path, default=None, help="default: <repo>/data/models/evaluators")
    p_st = sub.add_parser("status", help="Show the state of every registered evaluator (no paths printed)")
    p_st.add_argument("--dest", type=Path, default=None, help="default: <repo>/data/models/evaluators")
    p_st.add_argument("--quick", action="store_true", help="compare file sizes only instead of re-hashing")
    args = parser.parse_args(argv)

    if args.command == "install":
        return cmd_install(args.evaluator, args.dest, transport=transport)
    dest = _resolve_dest(args.dest)
    if isinstance(dest, int):
        return dest
    return cmd_status(dest, quick=args.quick)


if __name__ == "__main__":
    sys.exit(main())
