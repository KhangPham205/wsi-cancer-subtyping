"""Feature-encoder specifications (metadata only, no PyTorch import).

Kept separate from ``encoder.py`` so the FastAPI process can report encoder
availability and compute feature-cache identities without importing torch.

Four encoders are registered (Phase 3 resnet, Phase 8 dual-path pair, Phase 19 phikon-v2):

``resnet50_trunc_imagenet``
    torchvision ResNet-50 with ImageNet-1K supervised weights
    (``IMAGENET1K_V1``), truncated after ``layer3`` and followed by global
    average pooling -> 1024-d patch embeddings. This truncation is a widely
    used engineering baseline in MIL pipelines for WSIs.

    It is an **ImageNet-pretrained engineering baseline**, NOT a
    pathology-pretrained foundation model. Pathology foundation models
    (e.g. UNI, CONCH) require gated access / license acceptance and are not
    bundled; adding one later only requires registering another spec.

``convnextv2_tiny_in22k_imagenet`` / ``swin_tiny_in22k_imagenet``
    The two frozen timm backbones of the dual-path (AGDPF-WSI) fusion, both
    768-d, both ImageNet engineering baselines. Their weights are pinned by
    the full SHA-256 of ``model.safetensors`` at a fixed Hugging Face revision.
    The ConvNeXt V2 weights are CC-BY-NC-4.0: they are unavailable until the
    user accepts the licence through the weights CLI, and that acceptance is
    recorded next to the file and bound to the file digest.

``phikon_v2`` (Phase 19, PFM-01)
    Owkin Phikon-v2 pathology foundation model (ViT-L/16, Dinov2, 1024-d CLS).
    Weights are pinned by the full SHA-256 of ``model.safetensors`` at the
    fixed revision ``2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd`` plus the pinned
    ``config.json`` aux file needed to build the model offline. The Owkin
    non-commercial licence (``owkin-phikon-v2-nc``) gates installation through
    the weights CLI exactly like the ConvNeXtV2 CC-BY-NC-4.0 gate.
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
    antialias: bool | None = None
    """Only meaningful with ``resize_backend == "torch"``."""
    resize_backend: str | None = None
    """None / "pil" (legacy PIL path) or "torch" (``preprocess_uint8_batch``)."""

    def __post_init__(self) -> None:
        if self.resize_backend not in (None, "pil", "torch"):
            raise ValueError(f"resize_backend must be None, 'pil' or 'torch', got {self.resize_backend!r}")
        if self.resize_backend == "torch" and (
            self.resize_to is None or self.interpolation not in ("bilinear", "bicubic")
        ):
            raise ValueError("resize_backend 'torch' requires resize_to and interpolation 'bilinear' or 'bicubic'")
        if self.antialias is not None and self.resize_backend != "torch":
            raise ValueError("antialias requires resize_backend 'torch'")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["mean"] = list(self.mean)
        d["std"] = list(self.std)
        # Omitted when unset so existing fingerprints (resnet 527fffca099d25b1) stay byte-stable.
        for key in ("antialias", "resize_backend"):
            if d[key] is None:
                del d[key]
        return d

    def fingerprint(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()[:16]


DUAL_PATH_PREPROCESSING = PreprocessingConfig(
    resize_to=224,
    interpolation="bicubic",
    mean=IMAGENET_MEAN,
    std=IMAGENET_STD,
    antialias=True,
    resize_backend="torch",
)
"""Shared by both dual-path timm encoders: 256 -> 224 bicubic antialiased resize on the device."""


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
    library: str = "torchvision"
    library_model_name: str | None = None
    weights_revision: str | None = None
    weights_size_bytes: int | None = None
    license_id: str | None = None
    license_url: str | None = None
    license_requires_acceptance: bool = False
    pooling: str = "gap"
    auto_precision: str | None = None
    aux_filename: str | None = None
    """Optional aux file (e.g. config.json) needed to build the model offline."""
    aux_sha256: str | None = None
    """Full SHA-256 of the aux file when ``aux_filename`` is set."""
    aux_url: str | None = None
    """Pinned download URL of the aux file at ``weights_revision``."""
    aux_size_bytes: int | None = None
    """Expected byte size of the aux file."""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["preprocessing"] = self.preprocessing.to_dict()
        # Omit aux pins when empty so existing specs' dicts stay byte-stable
        # (same omitted-when-None pattern as PreprocessingConfig).
        for key in ("aux_filename", "aux_sha256", "aux_url", "aux_size_bytes"):
            if d.get(key) is None:
                d.pop(key, None)
        return d


_DUAL_PATH_NOTES = (
    "AGDPF-WSI branch (D1); frozen ImageNet backbone; not a pathology foundation model; "
    "256\u2192224 resize keeps the full field of view (\u22480.571 \u00b5m/px)."
)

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
        library="torchvision",
        license_id="bsd-3-clause",
    ),
    "convnextv2_tiny_in22k_imagenet": EncoderSpec(
        encoder_id="convnextv2_tiny_in22k_imagenet",
        encoder_version="1.0.0",
        display_name="ConvNeXt V2-Tiny (FCMAE, IN-22k\u21921k) \u2014 dual-path CNN branch",
        category="ImageNet-pretrained engineering baseline",
        pretraining_domain="natural_images",
        architecture="timm convnextv2_tiny.fcmae_ft_in22k_in1k frozen backbone + gap_prelogits (768-d)",
        embedding_dim=768,
        weights_filename="model.safetensors",
        weights_url=(
            "https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k/resolve/"
            "b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817/model.safetensors"
        ),
        weights_sha256_prefix="6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9",
        license="CC-BY-NC-4.0 (Meta ConvNeXt-V2 ImageNet weights; non-commercial use only)",
        source="timm/convnextv2_tiny.fcmae_ft_in22k_in1k@b1dd4623 (Hugging Face)",
        preprocessing=DUAL_PATH_PREPROCESSING,
        notes=_DUAL_PATH_NOTES,
        library="timm",
        library_model_name="convnextv2_tiny.fcmae_ft_in22k_in1k",
        weights_revision="b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817",
        weights_size_bytes=114561694,
        license_id="cc-by-nc-4.0",
        license_url="https://creativecommons.org/licenses/by-nc/4.0/",
        license_requires_acceptance=True,
        pooling="gap_prelogits",
    ),
    "swin_tiny_in22k_imagenet": EncoderSpec(
        encoder_id="swin_tiny_in22k_imagenet",
        encoder_version="1.0.0",
        display_name="Swin-T (IN-22k\u21921k) \u2014 dual-path transformer branch",
        category="ImageNet-pretrained engineering baseline",
        pretraining_domain="natural_images",
        architecture="timm swin_tiny_patch4_window7_224.ms_in22k_ft_in1k frozen backbone + gap (768-d)",
        embedding_dim=768,
        weights_filename="model.safetensors",
        weights_url=(
            "https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k/resolve/"
            "d80a6aa3419a7f825d780d7dfe7fbf78f4a65039/model.safetensors"
        ),
        weights_sha256_prefix="ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f",
        license="MIT (Microsoft Swin Transformer weights via timm)",
        source="timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k@d80a6aa3 (Hugging Face)",
        preprocessing=DUAL_PATH_PREPROCESSING,
        notes=_DUAL_PATH_NOTES,
        library="timm",
        library_model_name="swin_tiny_patch4_window7_224.ms_in22k_ft_in1k",
        weights_revision="d80a6aa3419a7f825d780d7dfe7fbf78f4a65039",
        weights_size_bytes=114286722,
        license_id="mit",
        license_url="https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k",
        license_requires_acceptance=False,
        pooling="gap",
    ),
    "phikon_v2": EncoderSpec(
        encoder_id="phikon_v2",
        encoder_version="1.0.0",
        display_name="Phikon-v2 (Owkin pathology foundation model) \u2014 ViT-L/16 CLS branch",
        category="Pathology foundation model",
        pretraining_domain="pathology",
        architecture=(
            "transformers Dinov2Model ViT-L/16 (owkin/phikon-v2) frozen backbone + CLS token (1024-d)"
        ),
        embedding_dim=1024,
        weights_filename="model.safetensors",
        weights_url=(
            "https://huggingface.co/owkin/phikon-v2/resolve/"
            "2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd/model.safetensors"
        ),
        weights_sha256_prefix="261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569",
        license=(
            "Owkin Non-Commercial Licence for Phikon-v2 "
            "(non-commercial use only; any checkpoint trained on these features inherits the restriction)"
        ),
        source="owkin/phikon-v2@2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd (Hugging Face)",
        preprocessing=DUAL_PATH_PREPROCESSING,
        notes=(
            "Pathology foundation model (D1); frozen Dinov2 ViT-L/16; "
            "256\u2192224 resize keeps the full field of view (\u22480.571 \u00b5m/px)."
        ),
        library="transformers",
        library_model_name="owkin/phikon-v2",
        weights_revision="2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd",
        weights_size_bytes=1213455560,
        license_id="owkin-phikon-v2-nc",
        license_url="https://huggingface.co/owkin/phikon-v2",
        license_requires_acceptance=True,
        pooling="cls",
        aux_filename="config.json",
        aux_sha256="31b069a93e6b68741aba703e9b44b01c2e0d00a251023fde2af8e6fd80bc77fc",
        aux_url=(
            "https://huggingface.co/owkin/phikon-v2/resolve/"
            "2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd/config.json"
        ),
        aux_size_bytes=1214,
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


def aux_weights_path(spec: EncoderSpec, weights_dir: Path) -> Path | None:
    """Local path of the optional aux file (e.g. config.json), or None when the spec has none."""
    if not spec.aux_filename:
        return None
    return Path(weights_dir) / spec.encoder_id / spec.aux_filename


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


LICENSE_RECORD_FILENAME = "LICENSE_ACCEPTED.json"
LICENSE_RECORD_SCHEMA = "license-acceptance/1.0"
_ACCEPTED_VIA = ("download", "accept")


def verify_weights_file(spec: EncoderSpec, weights_dir: Path) -> str | None:
    """Checksum-only verification: the file digest when the file exists and matches the pin, else None.

    Never licence-aware (D-14): the weights CLI uses it to decide whether a download is needed and whether
    a fresh download is intact, independent of whether the licence has been accepted yet.
    """
    path = encoder_weights_path(spec, weights_dir)
    if not path.is_file():
        return None
    digest = file_sha256(path)
    if spec.weights_sha256_prefix and not digest.startswith(spec.weights_sha256_prefix):
        return None
    return digest


def verify_aux_file(spec: EncoderSpec, weights_dir: Path) -> str | None:
    """Checksum-only verification of the optional aux file (e.g. config.json).

    Returns the digest when the spec declares an aux file and it exists and
    matches ``aux_sha256``, else None. Specs without an aux file return None
    (no aux to verify); callers treat that as "no aux required".
    """
    if not spec.aux_filename:
        return None
    path = aux_weights_path(spec, weights_dir)
    assert path is not None
    if not path.is_file():
        return None
    digest = file_sha256(path)
    if spec.aux_sha256 and not digest.startswith(spec.aux_sha256):
        return None
    return digest


def license_record_path(spec: EncoderSpec, weights_dir: Path) -> Path:
    return Path(weights_dir) / spec.encoder_id / LICENSE_RECORD_FILENAME


def build_license_record(
    spec: EncoderSpec,
    weights_sha256: str,
    *,
    accepted_via: str,
    accepted_at: str,
    aux_sha256: str | None = None,
) -> dict[str, Any]:
    """The D-15 acceptance record for ``spec`` bound to the installed file digest(s).

    ``aux_sha256`` binds the optional aux file (e.g. config.json) when the spec
    declares one; specs without an aux file keep the exact 9-key record.
    """
    if accepted_via not in _ACCEPTED_VIA:
        raise ValueError(f"accepted_via must be one of {_ACCEPTED_VIA}, got {accepted_via!r}")
    record: dict[str, Any] = {
        "schema": LICENSE_RECORD_SCHEMA,
        "encoder_id": spec.encoder_id,
        "license_id": spec.license_id,
        "license": spec.license,
        "license_url": spec.license_url,
        "weights_url": spec.weights_url,
        "weights_sha256": weights_sha256,
        "accepted_at": accepted_at,
        "accepted_via": accepted_via,
    }
    if spec.aux_filename:
        if aux_sha256 is None:
            raise ValueError(f"aux_sha256 is required for encoder '{spec.encoder_id}' with aux file.")
        record["aux_sha256"] = aux_sha256
    return record


_RECORD_CACHE: dict[tuple[str, int, int, int], dict[str, Any] | None] = {}
_RECORD_LOCK = threading.Lock()


def read_license_record(spec: EncoderSpec, weights_dir: Path) -> dict[str, Any] | None:
    """The acceptance record as written, or None when absent or unparseable.

    Memoised by (path, size, mtime_ns, inode) so the status endpoint, which polls every second, does not
    re-read the file; the weights CLI writes the record with ``os.replace`` (a new inode every time).
    """
    path = license_record_path(spec, weights_dir)
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns, st.st_ino)
    with _RECORD_LOCK:
        if key in _RECORD_CACHE:
            return _RECORD_CACHE[key]
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        record = loaded if isinstance(loaded, dict) else None
    except (OSError, ValueError):
        record = None
    with _RECORD_LOCK:
        _RECORD_CACHE[key] = record
    return record


def _license_accepted(spec: EncoderSpec, weights_dir: Path, digest: str) -> bool:
    record = read_license_record(spec, weights_dir)
    if not (bool(record) and record.get("weights_sha256") == digest and record.get("license_id") == spec.license_id):
        return False
    if spec.aux_filename:
        aux_digest = verify_aux_file(spec, weights_dir)
        if aux_digest is None or record.get("aux_sha256") != aux_digest:
            return False
    return True


def encoder_availability(spec: EncoderSpec, weights_dir: Path) -> dict[str, Any]:
    """Whether the encoder's weights are installed, pass the checksum and (if required) the licence gate.

    Reason precedence: not installed, checksum failed, aux not installed/checksum
    failed (specs with an aux file only), licence not accepted. No reason contains a path.
    """
    path = encoder_weights_path(spec, weights_dir)
    info: dict[str, Any] = {
        "encoder_id": spec.encoder_id,
        "available": False,
        "weights_sha256": None,
        "reason": None,
        "license_accepted": None,
    }
    if not path.is_file():
        info["reason"] = (
            "Encoder weights are not installed. Download them explicitly with: "
            f"python -m wsi_ai.features.weights download --encoder {spec.encoder_id} --dest <weights_dir>"
        )
        return info
    digest = verify_weights_file(spec, weights_dir)
    if digest is None:
        info["reason"] = "Encoder weights file failed checksum verification."
        return info
    if spec.aux_filename:
        aux_digest = verify_aux_file(spec, weights_dir)
        if aux_digest is None:
            aux_path = aux_weights_path(spec, weights_dir)
            if aux_path is not None and not aux_path.is_file():
                info["reason"] = (
                    "Encoder aux file is not installed. Download it explicitly with: "
                    f"python -m wsi_ai.features.weights download --encoder {spec.encoder_id} --dest <weights_dir>"
                )
            else:
                info["reason"] = "Encoder aux file failed checksum verification."
            return info
    if spec.license_requires_acceptance:
        info["license_accepted"] = _license_accepted(spec, weights_dir, digest)
        if not info["license_accepted"]:
            info["reason"] = (
                f"Licence {spec.license_id} has not been accepted. Run: python -m wsi_ai.features.weights "
                f"accept --encoder {spec.encoder_id} --dest <weights_dir> --accept-license {spec.license_id}"
            )
            return info
    info["available"] = True
    info["weights_sha256"] = digest
    return info
