"""Frozen patch feature encoder (PyTorch).

Interface
---------
``load_encoder(config, device)``      build the encoder once per process
``preprocess_patch(image, config)``   PIL RGB patch -> normalized CHW tensor
``Encoder.encode_batch(batch)``       [B, 3, H, W] -> [B, embedding_dim]
``Encoder.embedding_dim`` / ``encoder_id`` / ``encoder_version``

The encoder is loaded once, put in ``eval()`` mode with gradients disabled,
and reused for every batch. Weights are read only from the configured local
weights directory (see ``wsi_ai.features.weights`` to install them); the
loader never downloads anything.
"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn

from wsi_ai.features.encoder_specs import (
    EncoderSpec,
    PreprocessingConfig,
    encoder_availability,
    encoder_weights_path,
    get_encoder_spec,
)
from wsi_ai.runtime.device import ResolvedDevice, resolve_device

_INTERPOLATION = {"bilinear": Image.BILINEAR, "bicubic": Image.BICUBIC, "lanczos": Image.LANCZOS}


class EncoderUnavailableError(RuntimeError):
    """The encoder cannot be loaded (weights missing or failing checksum)."""


class UnsupportedPreprocessingError(EncoderUnavailableError):
    """The preprocessing config cannot be applied by this code path (e.g. a resize without the torch backend)."""


@dataclass(frozen=True)
class EncoderConfig:
    encoder_id: str
    weights_dir: Path


def preprocess_patch(image: Image.Image, config: PreprocessingConfig) -> torch.Tensor:
    """Convert a PIL patch to a normalized float32 CHW tensor."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    if config.resize_backend == "torch":
        # Shared device-side path (D-08): one implementation for previews, extraction and tests.
        arr = np.asarray(image, dtype=np.uint8)
        chw = torch.from_numpy(arr.copy()).permute(2, 0, 1).unsqueeze(0).contiguous()
        return preprocess_uint8_batch(chw, config)[0].cpu()
    if config.resize_to is not None and image.size != (config.resize_to, config.resize_to):
        interp = _INTERPOLATION[config.interpolation]
        image = image.resize((config.resize_to, config.resize_to), interp)
    arr = np.asarray(image, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(arr).permute(2, 0, 1).contiguous()
    mean = torch.tensor(config.mean, dtype=torch.float32).view(3, 1, 1)
    std = torch.tensor(config.std, dtype=torch.float32).view(3, 1, 1)
    return (tensor - mean) / std


def preprocess_uint8_batch(batch: torch.Tensor, config: PreprocessingConfig) -> torch.Tensor:
    """uint8 ``[B, 3, H, W]`` -> normalised float32 batch, on the batch's own device (D-08).

    The single preprocessing implementation for the torch-backend encoders: CPU previews, GPU extraction
    and tests all go through it. Always fp32 and outside autocast: ``x/255`` -> bicubic (antialiased)
    resize -> clamp to [0, 1] -> ImageNet normalisation.
    """
    if batch.dtype != torch.uint8 or batch.ndim != 4 or batch.shape[1] != 3:
        raise ValueError(
            f"Expected a uint8 [B, 3, H, W] batch, got dtype={batch.dtype} shape={tuple(batch.shape)}."
        )
    resize_to = config.resize_to
    if resize_to is not None and config.resize_backend != "torch":
        raise UnsupportedPreprocessingError(
            "The uint8 batch path only supports resizing with resize_backend='torch'; "
            f"got resize_to={resize_to} with resize_backend={config.resize_backend!r}."
        )
    x = batch.float() / 255.0
    if resize_to is not None and (x.shape[-2] != resize_to or x.shape[-1] != resize_to):
        x = F.interpolate(
            x,
            size=(resize_to, resize_to),
            mode=config.interpolation,
            antialias=bool(config.antialias),
            align_corners=False,
        ).clamp_(0, 1)
    mean = torch.tensor(config.mean, dtype=x.dtype, device=x.device).view(1, 3, 1, 1)
    std = torch.tensor(config.std, dtype=x.dtype, device=x.device).view(1, 3, 1, 1)
    return (x - mean) / std


class Encoder:
    """A frozen backbone plus the metadata that defines its embeddings."""

    def __init__(
        self,
        spec: EncoderSpec,
        module: nn.Module,
        device: ResolvedDevice,
        weights_sha256: str,
    ) -> None:
        self.spec = spec
        self.resolved_device = device
        self.device = torch.device(device.device)
        self.weights_sha256 = weights_sha256
        self.module = module.to(self.device).eval()
        for p in self.module.parameters():
            p.requires_grad_(False)

    @property
    def encoder_id(self) -> str:
        return self.spec.encoder_id

    @property
    def encoder_version(self) -> str:
        return self.spec.encoder_version

    @property
    def embedding_dim(self) -> int:
        return self.spec.embedding_dim

    @property
    def preprocessing(self) -> PreprocessingConfig:
        return self.spec.preprocessing

    def preprocess_patch(self, image: Image.Image) -> torch.Tensor:
        return preprocess_patch(image, self.spec.preprocessing)

    @torch.inference_mode()
    def encode_batch(self, batch: torch.Tensor, autocast_dtype: torch.dtype | None = None) -> torch.Tensor:
        """Encode a preprocessed batch; returns float32 embeddings on the device."""
        if batch.ndim != 4 or batch.shape[1] != 3:
            raise ValueError(f"Expected a [B, 3, H, W] batch, got {tuple(batch.shape)}.")
        batch = batch.to(self.device, non_blocking=True)
        ctx = (
            torch.autocast(device_type=self.device.type, dtype=autocast_dtype)
            if autocast_dtype is not None
            else nullcontext()
        )
        with ctx:
            out = self.module(batch)
        out = out.float()
        if out.shape != (batch.shape[0], self.embedding_dim):
            raise RuntimeError(
                f"Encoder produced shape {tuple(out.shape)}, expected ({batch.shape[0]}, {self.embedding_dim})."
            )
        return out

    def identity(self) -> dict[str, Any]:
        return {
            "encoder_id": self.encoder_id,
            "encoder_version": self.encoder_version,
            "encoder_weights_sha256": self.weights_sha256,
            "preprocessing_fingerprint": self.preprocessing.fingerprint(),
            "preprocessing": self.preprocessing.to_dict(),
            "embedding_dim": self.embedding_dim,
            "category": self.spec.category,
            "pretraining_domain": self.spec.pretraining_domain,
        }


class ResNetTrunk(nn.Module):
    """ResNet stem + layer1..layer3 + global average pooling (1024-d for ResNet-50)."""

    def __init__(self, resnet: nn.Module) -> None:
        super().__init__()
        self.stem = nn.Sequential(resnet.conv1, resnet.bn1, resnet.relu, resnet.maxpool)
        self.layer1 = resnet.layer1
        self.layer2 = resnet.layer2
        self.layer3 = resnet.layer3
        self.pool = nn.AdaptiveAvgPool2d(1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.layer3(self.layer2(self.layer1(self.stem(x))))
        return torch.flatten(self.pool(x), 1)


def build_resnet50_trunk() -> nn.Module:
    from torchvision.models import resnet50

    return ResNetTrunk(resnet50(weights=None))


def load_encoder(config: EncoderConfig, device: ResolvedDevice | str = "auto") -> Encoder:
    spec = get_encoder_spec(config.encoder_id)
    resolved = device if isinstance(device, ResolvedDevice) else resolve_device(device)
    availability = encoder_availability(spec, config.weights_dir)
    if not availability["available"]:
        raise EncoderUnavailableError(availability["reason"])
    path = encoder_weights_path(spec, config.weights_dir)

    if spec.library == "torchvision":
        if spec.encoder_id == "resnet50_trunc_imagenet":
            from torchvision.models import resnet50

            backbone = resnet50(weights=None)
            # weights_only=True: only tensors / primitive containers are unpickled.
            state = torch.load(str(path), map_location="cpu", weights_only=True)
            backbone.load_state_dict(state, strict=True)
            module: nn.Module = ResNetTrunk(backbone)
        else:  # pragma: no cover - guarded by the registry
            raise EncoderUnavailableError(f"No builder for encoder '{spec.encoder_id}'.")
    elif spec.library == "timm":
        # Lazy: importing timm_backbones forces HF offline mode and imports timm.
        from wsi_ai.features.timm_backbones import build_timm_backbone

        module = build_timm_backbone(spec, path)
    elif spec.library == "transformers":
        # Lazy: importing hf_dinov2 forces HF offline mode and imports transformers.
        # The API process never calls load_encoder, so it never imports transformers.
        from wsi_ai.features.hf_dinov2 import build_dinov2_backbone

        module = build_dinov2_backbone(spec, path)
    else:
        raise EncoderUnavailableError(f"Encoder '{spec.encoder_id}' uses unsupported library '{spec.library}'.")

    return Encoder(spec, module, resolved, availability["weights_sha256"])
