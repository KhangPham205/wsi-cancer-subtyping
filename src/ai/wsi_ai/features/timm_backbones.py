"""Offline timm backbone builder for the dual-path encoders (D-11).

Importing this module forces Hugging Face offline mode *before* ``timm`` (and
therefore ``huggingface_hub``) is imported, so that nothing in the loader can
reach the Hub or send telemetry. Weights are read only from the pinned local
``model.safetensors`` through timm's own strict checkpoint path (no pickle).

``wsi_ai.features.encoder`` imports this module lazily, only inside the timm
branch of ``load_encoder``, so the API process (which never imports torch or
timm) is unaffected.
"""

from __future__ import annotations

import os

# Plain assignments (not setdefault): offline mode must hold even if the
# environment says otherwise. Must run before the first timm / huggingface_hub import.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

from pathlib import Path  # noqa: E402

import timm  # noqa: E402
import torch  # noqa: E402
from torch import nn  # noqa: E402

from wsi_ai.features.encoder import EncoderUnavailableError  # noqa: E402
from wsi_ai.features.encoder_specs import EncoderSpec  # noqa: E402

SUPPORTED_POOLING = ("gap", "gap_prelogits")


class TimmPooledBackbone(nn.Module):
    """A timm model with its classifier removed, returning the pooled pre-logits features."""

    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.model.forward_head(self.model.forward_features(x), pre_logits=True)


def build_timm_backbone(spec: EncoderSpec, weights_path: Path) -> nn.Module:
    """Build ``spec.library_model_name`` strictly from the local safetensors file."""
    if spec.pooling not in SUPPORTED_POOLING:
        raise EncoderUnavailableError(
            f"Encoder '{spec.encoder_id}' uses unsupported pooling '{spec.pooling}'; "
            f"supported: {', '.join(SUPPORTED_POOLING)}."
        )
    if not spec.library_model_name:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' has no library_model_name for timm.")
    model = timm.create_model(
        spec.library_model_name,
        pretrained=True,
        pretrained_cfg_overlay={"file": str(weights_path)},
    )
    model.reset_classifier(0)
    return TimmPooledBackbone(model)
