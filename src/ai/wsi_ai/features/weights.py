"""Explicit encoder-weight installation CLI.

Encoder weights are never downloaded implicitly by the loader. Install them
deliberately, with checksum verification, via::

    python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest data/models/encoders
    python -m wsi_ai.features.weights status --dest data/models/encoders
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from wsi_ai.features.encoder_specs import (
    ENCODER_SPECS,
    encoder_availability,
    encoder_weights_path,
    get_encoder_spec,
)


def download(encoder_id: str, dest: Path) -> Path:
    import torch

    spec = get_encoder_spec(encoder_id)
    if not spec.weights_url:
        raise SystemExit(
            f"Encoder '{encoder_id}' has no public download URL; install its weights manually "
            "after accepting the provider's access terms."
        )
    target = encoder_weights_path(spec, dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and encoder_availability(spec, dest)["available"]:
        print(f"Already installed and verified: {target}")
        return target
    print(f"Downloading {spec.weights_url}\n  -> {target}\n  license: {spec.license}")
    # download_url_to_file writes to a temp file, verifies the SHA-256 prefix,
    # then moves it into place.
    torch.hub.download_url_to_file(
        spec.weights_url, str(target), hash_prefix=spec.weights_sha256_prefix, progress=True
    )
    info = encoder_availability(spec, dest)
    if not info["available"]:
        target.unlink(missing_ok=True)
        raise SystemExit(f"Verification failed: {info['reason']}")
    print(f"Installed. sha256={info['weights_sha256']}")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_dl = sub.add_parser("download", help="Download and verify encoder weights")
    p_dl.add_argument("--encoder", required=True, choices=sorted(ENCODER_SPECS))
    p_dl.add_argument("--dest", required=True, type=Path)
    p_st = sub.add_parser("status", help="Show installed encoder weights")
    p_st.add_argument("--dest", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "download":
        download(args.encoder, args.dest)
        return 0
    status = [encoder_availability(spec, args.dest) for spec in ENCODER_SPECS.values()]
    print(json.dumps(status, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
