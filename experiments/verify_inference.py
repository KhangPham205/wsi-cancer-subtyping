"""Verify the stored artifacts of one inference (FUS-02; 09 D-17, R-25).

Thin CLI over :func:`wsi_ai.inference.results.verify_inference_artifacts` and
:func:`wsi_ai.inference.results.model_confidence`; it reads ``result.json`` and ``attention.h5`` through the one
torch-free reader and never imports PyTorch::

    python experiments/verify_inference.py --inference-id inf_0123456789abcdef
    python experiments/verify_inference.py --processed-dir /abs/processed --inference-id inf_... --slide-id slide_...

``--processed-dir`` defaults to ``wsi_ai.runtime.paths.processed_dir()`` (absolute ``WSI_PROCESSED_DIR`` or the
repository's ``data/processed``; a relative ``--processed-dir`` resolves against the repository root, never the
working directory). Without ``--slide-id`` the slide is found by scanning ``<processed dir>/*/inference/<id>``; two
matches are ambiguous and fail. The inference id is matched against ``inf_[0-9a-f]{16}`` before any path is built,
and a slide id is accepted only as a single directory name.

stdout is one JSON object: ``inference_id``, ``slide_id``, absolute ``processed_dir`` / ``inference_dir`` /
``attention_path`` / ``result_path``, the verify ``report`` and ``model_confidence`` (``value`` and ``calibrated``,
null when the result cannot be read). Exit codes: 0 every check passed, 1 a check failed or the inference was not
found / is ambiguous, 2 invalid arguments or paths. Failures print one JSON object on stderr.

The report states facts about the stored files (shapes, sums, a residual). Attention weights and class
contributions are an association with the model output, not a localisation and not a clinical explanation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from wsi_ai.inference.results import (
    INFERENCE_ATTENTION,
    INFERENCE_DIRNAME,
    INFERENCE_ID_PATTERN,
    INFERENCE_RESULT,
    inference_dir,
    load_inference_result,
    model_confidence,
    verify_inference_artifacts,
)
from wsi_ai.runtime.paths import PathConfigError, processed_dir, repo_root

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


class CliError(Exception):
    """A tabled failure: one JSON object on stderr and ``code`` as the exit status."""

    def __init__(self, code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.error = error


def _resolve_processed_dir(value: Path | None) -> Path:
    if value is None:
        try:
            return processed_dir().resolve()
        except PathConfigError as exc:
            raise CliError(EXIT_USAGE, "config", str(exc)) from exc
    path = Path(value)
    return (path if path.is_absolute() else repo_root() / path).resolve()


def _is_single_name(slide_id: str) -> bool:
    return bool(slide_id) and slide_id not in (".", "..") and Path(slide_id).name == slide_id


def _find_slide(processed: Path, inference_id: str, slide_id: str | None) -> str:
    """The slide dir name holding ``inference/<id>``; the scan joins only directory names it listed itself."""
    if slide_id is not None:
        if not _is_single_name(slide_id):
            raise CliError(EXIT_USAGE, "invalid_slide_id", "--slide-id must be a single directory name")
        if not (processed / slide_id / INFERENCE_DIRNAME / inference_id).is_dir():
            raise CliError(EXIT_FAILED, "not_found", "no such inference for this slide")
        return slide_id
    matches = []
    if processed.is_dir():
        matches = sorted(
            child.name for child in processed.iterdir() if (child / INFERENCE_DIRNAME / inference_id).is_dir()
        )
    if not matches:
        raise CliError(EXIT_FAILED, "not_found", "no such inference under the processed directory")
    if len(matches) > 1:
        raise CliError(EXIT_FAILED, "ambiguous", f"{len(matches)} slides hold this inference id; pass --slide-id")
    return matches[0]


def _confidence(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    try:
        value, calibrated = model_confidence(result)
    except (KeyError, TypeError, ValueError):
        return None
    return {"value": value, "calibrated": calibrated}


def _run(args: argparse.Namespace) -> int:
    inference_id: str = args.inference_id
    if not INFERENCE_ID_PATTERN.fullmatch(inference_id):
        raise CliError(EXIT_USAGE, "invalid_inference_id", f"--inference-id must match {INFERENCE_ID_PATTERN.pattern}")
    processed = _resolve_processed_dir(args.processed_dir)
    slide_id = _find_slide(processed, inference_id, args.slide_id)

    result = load_inference_result(processed, slide_id, inference_id)
    expected = result.get("patch_count") if result is not None else None
    report = verify_inference_artifacts(
        processed, slide_id, inference_id, expected_patch_count=expected if isinstance(expected, int) else None
    )
    directory = inference_dir(processed, slide_id, inference_id).resolve()
    summary = {
        "inference_id": inference_id,
        "slide_id": slide_id,
        "processed_dir": str(processed),
        "inference_dir": str(directory),
        "attention_path": str(directory / INFERENCE_ATTENTION),
        "result_path": str(directory / INFERENCE_RESULT),
        "report": report,
        "model_confidence": _confidence(result),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return EXIT_OK if report["ok"] else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--processed-dir", default=None, type=Path, help="default: wsi_ai.runtime.paths.processed_dir()")
    ap.add_argument("--inference-id", required=True, help="inf_ followed by 16 hex digits")
    ap.add_argument("--slide-id", default=None, help="default: found by scanning the processed directory")
    args = ap.parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps({"error": exc.error, "message": str(exc), "exit_code": exc.code}), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
