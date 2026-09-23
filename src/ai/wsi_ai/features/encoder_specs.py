"""Feature-encoder specifications (metadata only, no PyTorch import).

Kept separate from ``encoder.py`` so the FastAPI process can report encoder
availability and compute feature-cache identities without importing torch.

Only one encoder is registered in Phase 3:

``resnet50_trunc_imagenet``
    torchvision ResNet-50 with ImageNet-1K supervised weights
    (``IMAGENET1K_V1``), truncated after ``layer3`` and followed by global
    average pooling -> 1024-d patch embeddings. This truncation is a widely
    used engineering baseline in MIL pipelines for WSIs.

    It is an **ImageNet-pretrained engineering baseline**, NOT a
    pathology-pretrained foundation model. Pathology foundation models
    (e.g. UNI, CONCH) require gated access / license acceptance and are not
    bundled; adding one later only requires registering another spec.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


class UnknownEncoderError(KeyError):
    """The requested encoder_id is not registered."""


@dataclass(frozen=True)
class PreprocessingConfig:
    """Deterministic patch preprocessing applied before the encoder."""

    resize_to: int | None
    """Square resize target in pixels; None keeps the Phase 2 patch size."""
    interpolation: str
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    color_space: str = "RGB"
    value_scale: str = "divide_by_255"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["mean"] = list(self.mean)
        d["std"] = list(self.std)
        return d

    def fingerprint(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()[:16]


@dataclass(frozen=True)
class EncoderSpec:
    encoder_id: str
    encoder_version: str
    display_name: str
    category: str
    """Human-readable class, e.g. 'ImageNet-pretrained engineering baseline'."""
    pretraining_domain: str
    """'natural_images' or 'pathology'."""
    architecture: str
    embedding_dim: int
    weights_filename: str
    weights_url: str | None
    weights_sha256_prefix: str | None
    license: str
    source: str
    preprocessing: PreprocessingConfig
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["preprocessing"] = self.preprocessing.to_dict()
        return d


ENCODER_SPECS: dict[str, EncoderSpec] = {
    "resnet50_trunc_imagenet": EncoderSpec(
        encoder_id="resnet50_trunc_imagenet",
        encoder_version="1.0.0",
        display_name="ResNet-50 (ImageNet-1K V1) truncated after layer3",
        category="ImageNet-pretrained engineering baseline",
        pretraining_domain="natural_images",
        architecture="torchvision.resnet50[conv1..layer3] + global average pooling",
        embedding_dim=1024,
        weights_filename="resnet50-0676ba61.pth",
        weights_url="https://download.pytorch.org/models/resnet50-0676ba61.pth",
        weights_sha256_prefix="0676ba61",
        license="BSD-3-Clause (torchvision model weights)",
        source="torchvision.models.ResNet50_Weights.IMAGENET1K_V1",
        preprocessing=PreprocessingConfig(
            resize_to=None,
            interpolation="bilinear",
            mean=IMAGENET_MEAN,
            std=IMAGENET_STD,
        ),
        notes=(
            "Not a pathology foundation model. The fully convolutional trunk "
            "with adaptive pooling consumes the Phase 2 patch size directly "
            "(no crop), with ImageNet normalization."
        ),
    ),
}

DEFAULT_ENCODER_ID = "resnet50_trunc_imagenet"


def get_encoder_spec(encoder_id: str) -> EncoderSpec:
    try:
        return ENCODER_SPECS[encoder_id]
    except KeyError:
        raise UnknownEncoderError(
            f"Unknown encoder '{encoder_id}'. Registered: {sorted(ENCODER_SPECS)}."
        ) from None


def encoder_weights_path(spec: EncoderSpec, weights_dir: Path) -> Path:
    return Path(weights_dir) / spec.encoder_id / spec.weights_filename


_SHA_CACHE: dict[tuple[str, int, int], str] = {}
_SHA_LOCK = threading.Lock()


def file_sha256(path: Path) -> str:
    """SHA-256 of a file, memoized by (path, size, mtime)."""
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    with _SHA_LOCK:
        cached = _SHA_CACHE.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    with _SHA_LOCK:
        _SHA_CACHE[key] = digest
    return digest


def encoder_availability(spec: EncoderSpec, weights_dir: Path) -> dict[str, Any]:
    """Whether the encoder's weights are installed and pass the checksum."""
    path = encoder_weights_path(spec, weights_dir)
    info: dict[str, Any] = {
        "encoder_id": spec.encoder_id,
        "available": False,
        "weights_sha256": None,
        "reason": None,
    }
    if not path.is_file():
        info["reason"] = (
            "Encoder weights are not installed. Download them explicitly with: "
            f"python -m wsi_ai.features.weights download --encoder {spec.encoder_id} --dest <weights_dir>"
        )
        return info
    digest = file_sha256(path)
    if spec.weights_sha256_prefix and not digest.startswith(spec.weights_sha256_prefix):
        info["reason"] = "Encoder weights file failed checksum verification."
        return info
    info["available"] = True
    info["weights_sha256"] = digest
    return info
