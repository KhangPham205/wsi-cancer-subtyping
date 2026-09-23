"""Promote a trained checkpoint into the trusted local model registry.

The backend only loads checkpoints from its configured registry directory
(``WSI_MODELS_DIR``, default ``data/models/checkpoints``). This script is the
deliberate step that puts one there: it validates the contract and the weights
checksum, refuses synthetic test fixtures, and never overwrites an existing
model (bump ``model_id``/``model_version`` instead).

Example::

    python experiments/register_model.py \\
        --checkpoint experiments/runs/<run>/checkpoint/<model_id> \\
        --models-dir data/models/checkpoints
"""

from __future__ import annotations

import argparse
import shutil
import sys
import uuid
from pathlib import Path

from wsi_ai.models.checkpoint import load_checkpoint, read_contract


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", required=True, type=Path)
    ap.add_argument("--models-dir", required=True, type=Path)
    ap.add_argument("--allow-synthetic", action="store_true", help="tests only")
    args = ap.parse_args(argv)

    contract = read_contract(args.checkpoint)
    if contract.is_synthetic and not args.allow_synthetic:
        print(f"Refusing to register '{contract.model_id}': it is a synthetic test fixture.", file=sys.stderr)
        return 2
    # Full load verifies the SHA-256 and that the weights match the architecture.
    load_checkpoint(args.checkpoint, allow_synthetic=args.allow_synthetic)

    target = args.models_dir / contract.model_id
    if target.exists():
        print(f"Refusing to overwrite existing model '{contract.model_id}'. Use a new model_id.", file=sys.stderr)
        return 3
    args.models_dir.mkdir(parents=True, exist_ok=True)
    tmp = args.models_dir / f".{contract.model_id}.tmp-{uuid.uuid4().hex[:8]}"
    shutil.copytree(args.checkpoint, tmp)
    tmp.rename(target)
    print(f"Registered {contract.model_id} v{contract.model_version} "
          f"(task {contract.task['task_id']}, classes {contract.class_names}) -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
