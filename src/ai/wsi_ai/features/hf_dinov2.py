"""Offline transformers Dinov2 backbone for the phikon-v2 encoder (Phase 19, PFM-01).

Importing this module forces Hugging Face offline mode *before* ``transformers``
(and therefore ``huggingface_hub``) is imported, so that nothing in the loader
can reach the Hub or send telemetry. Weights are read only from the pinned
local ``model.safetensors`` plus the pinned local ``config.json`` through
``Dinov2Model.from_pretrained`` on the local directory (never by repo id at
runtime), with ``local_files_only=True`` and an empty loading-info refusal —
the strict-load guarantee for transformers 5.x, whose Dinov2 key names were
renamed from the 4.40 checkpoint (a raw ``load_state_dict(strict=True)``
fails).

``wsi_ai.features.encoder`` imports this module lazily, only inside the
transformers branch of ``load_encoder``, so the API process (which never
imports torch or transformers) is unaffected.
"""

from __future__ import annotations

import os

# Plain assignments (not setdefault): offline mode must hold even if the
# environment says otherwise. Must run before the first transformers / huggingface_hub import.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

from pathlib import Path  # noqa: E402

import torch  # noqa: E402
from torch import nn  # noqa: E402

from transformers import Dinov2Model  # noqa: E402

from wsi_ai.features.encoder import EncoderUnavailableError  # noqa: E402
from wsi_ai.features.encoder_specs import (  # noqa: E402
    EncoderSpec,
    file_sha256,
    verify_aux_file,
    verify_weights_file,
)

SUPPORTED_POOLING = ("cls",)


class Dinov2CLSBackbone(nn.Module):
    """A frozen Dinov2 model returning the CLS token (``last_hidden_state[:, 0]``, 1024-d)."""

    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.model(pixel_values=x).last_hidden_state[:, 0]


def build_dinov2_backbone(spec: EncoderSpec, weights_path: Path) -> nn.Module:
    """Build the phikon-v2 backbone strictly from the local pinned files.

    ``weights_path`` is the local ``model.safetensors``; the pinned
    ``config.json`` is its sibling ``spec.aux_filename`` in the same encoder
    directory. Both files must exist and match their pins (checked here as a
    loader-side refusal, independent of the availability gate). The model is
    built with ``Dinov2Model.from_pretrained(encoder_dir, local_files_only=True,
    output_loading_info=True)`` and refused unless missing/unexpected/mismatched
    keys are all empty. The returned module is in ``eval`` mode; freezing is
    applied by ``Encoder``.
    """
    if spec.pooling not in SUPPORTED_POOLING:
        raise EncoderUnavailableError(
            f"Encoder '{spec.encoder_id}' uses unsupported pooling '{spec.pooling}'; "
            f"supported: {', '.join(SUPPORTED_POOLING)}."
        )
    if spec.library != "transformers":
        raise EncoderUnavailableError(
            f"Encoder '{spec.encoder_id}' uses library '{spec.library}', not 'transformers'."
        )
    if not spec.library_model_name:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' has no library_model_name for transformers.")
    weights_path = Path(weights_path)
    encoder_dir = weights_path.parent
    aux_name = spec.aux_filename or "config.json"
    config_path = encoder_dir / aux_name
    if not weights_path.is_file() or not config_path.is_file():
        raise EncoderUnavailableError(
            f"Encoder '{spec.encoder_id}' is not installed in {encoder_dir.name} "
            "(model.safetensors and config.json are both required)."
        )
    # Loader-side pin refusal: never build from mismatched bytes. The layout is
    # <weights_dir>/<encoder_id>/<filename>, so verify against the grandparent.
    weights_dir = encoder_dir.parent
    if verify_weights_file(spec, weights_dir) is None:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' weights file failed checksum verification.")
    if spec.aux_filename and verify_aux_file(spec, weights_dir) is None:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' aux file failed checksum verification.")
    try:
        model, info = Dinov2Model.from_pretrained(
            str(encoder_dir), local_files_only=True, output_loading_info=True
        )
    except OSError as exc:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' could not be built offline: {exc}") from None
    missing = list(info.get("missing_keys", []))
    unexpected = list(info.get("unexpected_keys", []))
    mismatched = list(info.get("mismatched_keys", []))
    if missing or unexpected or mismatched:
        raise EncoderUnavailableError(
            f"Encoder '{spec.encoder_id}' offline load reported "
            f"missing={len(missing)} unexpected={len(unexpected)} mismatched={len(mismatched)}."
        )
    model.eval()
    backbone = Dinov2CLSBackbone(model)
    backbone.eval()
    return backbone
