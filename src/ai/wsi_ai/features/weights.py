"""Explicit encoder-weight installation CLI.

Encoder weights are never downloaded implicitly by the loader. Install them
deliberately, with full-checksum verification, via::

    python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest data/models/encoders
    python -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet \\
        --dest data/models/encoders --accept-license cc-by-nc-4.0
    python -m wsi_ai.features.weights accept --encoder convnextv2_tiny_in22k_imagenet \\
        --dest data/models/encoders --accept-license cc-by-nc-4.0
    python -m wsi_ai.features.weights status --dest data/models/encoders

``download`` fetches and verifies one encoder. A spec whose licence requires acceptance (the CC-BY-NC
ConvNeXt V2 weights) is refused before any network access unless ``--accept-license`` equals the spec's
licence id; a successful install then writes ``<dest>/<encoder_id>/LICENSE_ACCEPTED.json``, bound to the
installed file digest. ``accept`` records the acceptance for a file that is already in place and
verified. ``status`` prints one JSON object per registered encoder, never a filesystem path.

Exit codes (the shared table, 07 D-05 / D-50; every non-zero exit prints one stderr JSON object
``{"error", "reason", "message"}``):

    0  installed or already verified (``accept``: record written)
    1  download failed (network or HTTP); nothing installed, rerun
    2  usage: licence not accepted, unknown encoder, ``accept`` without an installed file
    3  integrity: the downloaded or installed file fails the pinned checksum (a downloaded file is removed)
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from wsi_ai.features.encoder_specs import (
    ENCODER_SPECS,
    EncoderSpec,
    UnknownEncoderError,
    aux_weights_path,
    build_license_record,
    encoder_availability,
    encoder_weights_path,
    get_encoder_spec,
    license_record_path,
    verify_aux_file,
    verify_weights_file,
)

EXIT_OK = 0
EXIT_DOWNLOAD_FAILED = 1
EXIT_USAGE = 2
EXIT_INTEGRITY = 3

_NC_SENTENCE = "non-commercial use only; any checkpoint trained on these features inherits the restriction"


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


def _download_url_to_file(url: str, dst: str, sha256_hex: str) -> None:
    """Fetch ``url`` to ``dst`` through torch.hub, which verifies the full digest (D-17).

    The only place this module touches torch. ``torch.hub`` writes a temp file, compares the digest and
    moves it into place; a mismatch raises ``RuntimeError('invalid hash value ...')`` and leaves no file,
    a transport failure raises ``urllib.error.URLError`` / ``HTTPError`` (both ``OSError``).
    """
    torch = importlib.import_module("torch")  # lazy: keeps the module (and status/accept) torch-free
    torch.hub.download_url_to_file(url, dst, hash_prefix=sha256_hex, progress=True)


def _resolve_spec(encoder_id: str) -> EncoderSpec | None:
    try:
        return get_encoder_spec(encoder_id)
    except UnknownEncoderError:
        return None


def _unknown_encoder(encoder_id: str) -> int:
    return _fail(
        EXIT_USAGE,
        "unknown_encoder",
        "not_registered",
        f"Unknown encoder '{encoder_id}'. Registered: {sorted(ENCODER_SPECS)}.",
    )


def _license_flag_ok(spec: EncoderSpec, flag: str | None) -> bool:
    return (flag or "").lower() == (spec.license_id or "")


def _license_notice(spec: EncoderSpec) -> None:
    _note(
        f"Licence {spec.license_id} must be accepted before these weights can be used.\n"
        f"  licence: {spec.license}\n"
        f"  licence url: {spec.license_url}\n"
        f"  source: {spec.source}\n"
        f"  {_NC_SENTENCE}\n"
        f"Re-run with: --accept-license {spec.license_id}"
    )


def _license_refusal(spec: EncoderSpec, flag: str | None) -> int:
    _license_notice(spec)
    reason = "missing_flag" if not flag else "license_id_mismatch"
    return _fail(
        EXIT_USAGE,
        "license_not_accepted",
        reason,
        f"--accept-license must equal '{spec.license_id}' for encoder '{spec.encoder_id}'.",
    )


def _write_record(
    spec: EncoderSpec, dest: Path, weights_sha256: str, accepted_via: str, aux_sha256: str | None = None
) -> None:
    """Write ``LICENSE_ACCEPTED.json`` atomically (tmp + fsync + os.replace)."""
    if spec.aux_filename and aux_sha256 is None:
        aux_digest = verify_aux_file(spec, dest)
        if aux_digest is None:
            raise ValueError(f"aux file for encoder '{spec.encoder_id}' is missing or fails checksum.")
        aux_sha256 = aux_digest
    record = build_license_record(
        spec,
        weights_sha256,
        accepted_via=accepted_via,
        accepted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        aux_sha256=aux_sha256,
    )
    path = license_record_path(spec, dest)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _finish(spec: EncoderSpec, dest: Path) -> int:
    info = encoder_availability(spec, dest)
    print(json.dumps(info, indent=2))
    if not info["available"]:
        return _fail(EXIT_INTEGRITY, "checksum_failed", "not_available_after_install", str(info["reason"]))
    return EXIT_OK


def _download_aux_file(spec: EncoderSpec, dest: Path) -> int | None:
    """Download and verify the optional aux file; None on success, an exit code on failure.

    Called only after the licence gate has passed. An intact aux file is never
    downloaded again; a mismatch removes the downloaded file.
    """
    if not spec.aux_filename:
        return None
    if not spec.aux_url:
        return _fail(
            EXIT_USAGE,
            "no_download_url",
            "manual_install_required",
            f"Encoder '{spec.encoder_id}' aux file has no public download URL; install it manually.",
        )
    aux_target = aux_weights_path(spec, dest)
    assert aux_target is not None
    if verify_aux_file(spec, dest) is not None:
        _note(f"Encoder {spec.encoder_id} aux file {spec.aux_filename} is already installed and verified.")
        return None
    aux_target.parent.mkdir(parents=True, exist_ok=True)
    _note(f"Downloading {spec.aux_url}\n  license: {spec.license}")
    try:
        _download_url_to_file(spec.aux_url, str(aux_target), spec.aux_sha256 or "")
    except RuntimeError as exc:
        aux_target.unlink(missing_ok=True)
        if "invalid hash" in str(exc):
            return _fail(
                EXIT_INTEGRITY, "checksum_failed", "download_digest_mismatch", "The downloaded aux file failed the pinned checksum."
            )
        return _fail(EXIT_DOWNLOAD_FAILED, "download_failed", "runtime_error", f"Download failed: {exc}")
    except (OSError, ImportError) as exc:
        aux_target.unlink(missing_ok=True)
        return _fail(
            EXIT_DOWNLOAD_FAILED, "download_failed", "transport", f"Download failed ({type(exc).__name__}); nothing was installed."
        )
    if verify_aux_file(spec, dest) is None:
        aux_target.unlink(missing_ok=True)
        return _fail(
            EXIT_INTEGRITY, "checksum_failed", "download_digest_mismatch", "The downloaded aux file failed the pinned checksum."
        )
    return None


def cmd_download(encoder_id: str, dest: Path, accept_license: str | None) -> int:
    spec = _resolve_spec(encoder_id)
    if spec is None:
        return _unknown_encoder(encoder_id)
    # (1) licence gate: before any network access and before any file is touched
    if spec.license_requires_acceptance and not _license_flag_ok(spec, accept_license):
        return _license_refusal(spec, accept_license)
    if not spec.weights_url:
        return _fail(
            EXIT_USAGE,
            "no_download_url",
            "manual_install_required",
            f"Encoder '{encoder_id}' has no public download URL; install its weights manually "
            "after accepting the provider's access terms.",
        )
    target = encoder_weights_path(spec, dest)
    # (2) checksum-only check: an intact file is never downloaded again
    digest = verify_weights_file(spec, dest)
    if digest is not None:
        _note(f"Encoder {encoder_id} is already installed and verified.")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        _note(f"Downloading {spec.weights_url}\n  license: {spec.license}")
        try:
            _download_url_to_file(spec.weights_url, str(target), spec.weights_sha256_prefix or "")
        except RuntimeError as exc:
            target.unlink(missing_ok=True)
            if "invalid hash" in str(exc):
                return _fail(
                    EXIT_INTEGRITY, "checksum_failed", "download_digest_mismatch", "The downloaded file failed the pinned checksum."
                )
            return _fail(EXIT_DOWNLOAD_FAILED, "download_failed", "runtime_error", f"Download failed: {exc}")
        except (OSError, ImportError) as exc:
            target.unlink(missing_ok=True)
            return _fail(
                EXIT_DOWNLOAD_FAILED, "download_failed", "transport", f"Download failed ({type(exc).__name__}); nothing was installed."
            )
        # (3) verify again: a file that does not match the pin is removed
        digest = verify_weights_file(spec, dest)
        if digest is None:
            target.unlink(missing_ok=True)
            return _fail(
                EXIT_INTEGRITY, "checksum_failed", "download_digest_mismatch", "The downloaded file failed the pinned checksum."
            )
    # (4) download + verify the aux file(s) under the same licence gate
    aux_rc = _download_aux_file(spec, dest)
    if aux_rc is not None:
        return aux_rc
    # (5) record the acceptance, bound to the verified digest(s)
    if spec.license_requires_acceptance:
        _write_record(spec, dest, digest, "download")
    # (6) report availability
    return _finish(spec, dest)


def cmd_accept(encoder_id: str, dest: Path, accept_license: str | None) -> int:
    spec = _resolve_spec(encoder_id)
    if spec is None:
        return _unknown_encoder(encoder_id)
    if not encoder_weights_path(spec, dest).is_file():
        return _fail(
            EXIT_USAGE, "not_installed", "file_absent", f"Encoder '{encoder_id}' is not installed; run download first."
        )
    digest = verify_weights_file(spec, dest)
    if digest is None:
        return _fail(EXIT_INTEGRITY, "checksum_failed", "installed_file", "The installed file failed the pinned checksum.")
    if spec.aux_filename:
        aux_digest = verify_aux_file(spec, dest)
        if aux_digest is None:
            aux_path = aux_weights_path(spec, dest)
            if aux_path is not None and not aux_path.is_file():
                return _fail(
                    EXIT_USAGE,
                    "not_installed",
                    "file_absent",
                    f"Encoder '{encoder_id}' aux file is not installed; run download first.",
                )
            return _fail(EXIT_INTEGRITY, "checksum_failed", "installed_file", "The installed aux file failed the pinned checksum.")
    if not spec.license_requires_acceptance:
        _note(f"Encoder {encoder_id} needs no licence acceptance ({spec.license_id}); nothing was written.")
        return _finish(spec, dest)
    if not _license_flag_ok(spec, accept_license):
        return _license_refusal(spec, accept_license)
    _write_record(spec, dest, digest, "accept")
    return _finish(spec, dest)


def _status_entry(spec: EncoderSpec, dest: Path) -> dict[str, Any]:
    path = encoder_weights_path(spec, dest)
    aux_path = aux_weights_path(spec, dest)
    entry = encoder_availability(spec, dest)
    entry.update(
        {
            "license": spec.license,
            "license_id": spec.license_id,
            "license_url": spec.license_url,
            "license_requires_acceptance": spec.license_requires_acceptance,
            "expected_size_bytes": spec.weights_size_bytes,
            "installed_size_bytes": path.stat().st_size if path.is_file() else None,
            "weights_revision": spec.weights_revision,
            "library": spec.library,
            "library_model_name": spec.library_model_name,
            "aux_filename": spec.aux_filename,
            "aux_sha256": spec.aux_sha256,
            "aux_url": spec.aux_url,
            "expected_aux_size_bytes": spec.aux_size_bytes,
            "installed_aux_size_bytes": aux_path.stat().st_size if aux_path is not None and aux_path.is_file() else None,
            "aux_revision": spec.weights_revision if spec.aux_filename else None,
        }
    )
    return entry


def cmd_status(dest: Path) -> int:
    print(json.dumps([_status_entry(spec, dest) for spec in ENCODER_SPECS.values()], indent=2))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = _JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_dl = sub.add_parser("download", help="Download and verify encoder weights")
    p_dl.add_argument("--encoder", required=True)
    p_dl.add_argument("--dest", required=True, type=Path)
    p_dl.add_argument("--accept-license", default=None, metavar="LICENSE_ID", help="required for non-commercial specs")
    p_ac = sub.add_parser("accept", help="Record the licence acceptance for an installed, verified file")
    p_ac.add_argument("--encoder", required=True)
    p_ac.add_argument("--dest", required=True, type=Path)
    p_ac.add_argument("--accept-license", required=True, metavar="LICENSE_ID")
    p_st = sub.add_parser("status", help="Show installed encoder weights and licence state")
    p_st.add_argument("--dest", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "download":
        return cmd_download(args.encoder, args.dest, args.accept_license)
    if args.command == "accept":
        return cmd_accept(args.encoder, args.dest, args.accept_license)
    return cmd_status(args.dest)


if __name__ == "__main__":
    sys.exit(main())
