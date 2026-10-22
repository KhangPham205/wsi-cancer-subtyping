"""SPK-03: timm ConvNeXtV2-T and Swin-T encoders on this machine (ADR-31 draft).

Operator-run measurement script (not pytest, not product code). Two subcommands:

``fetch``
    Downloads the two pinned timm weight files (Phase 8 D-17 layout
    ``<weights_dir>/<encoder_id>/model.safetensors``). The ConvNeXtV2 weights are
    CC-BY-NC-4.0: the fetch refuses them, before any network access, unless the
    operator types ``--accept-license cc-by-nc-4.0`` (a non-commercial-use
    confirmation). The spike never writes ``LICENSE_ACCEPTED.json`` (Phase 8 D-15).

``run``
    Offline load, head equivalence, golden-like cross-check, GPU-only microbench,
    the real extractor path and fp16/bf16-vs-fp32 parity, per encoder, on CMU-1.

    src/backend/.venv/bin/python experiments/spikes/spike_timm_encoders.py fetch --accept-license cc-by-nc-4.0
    src/backend/.venv/bin/python experiments/spikes/spike_timm_encoders.py run --unload-ollama \\
        --slide-ref CMU-1.svs --extraction-id ext_8517d0cebf0b6e74 \\
        --out experiments/benchmarks/timm_encoders.json

Module level imports neither torch nor timm: CUDA is initialised only after the
D-20 / R-26 window checks (Ollama idle, GPU headroom, MemAvailable). Exit codes:
0 done, 1 a download failed, 2 bad argument or path, 3 licence not accepted or the
measurement window is not clean (nothing written). The committed JSON carries the
role label ``cmu1`` only: no path, URL, slide name or internal ID (D-04, R-43).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import time
import traceback
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ollamalib  # noqa: E402
import spikelib  # noqa: E402

SPIKE_ID = "SPK-03"
ADR = "ADR-31"
RESULT_NAME = "timm_encoders"
LICENSE_ACCEPT_VALUE = "cc-by-nc-4.0"
BASELINE_ENCODER_ID = "resnet50_trunc_imagenet"
EMBEDDING_DIM = 768
GIB = 2**30
CHUNK_BYTES = 8 * 2**20

GPU_FREE_MAX_MIB = 1024  # D-20 preflight: non-Ollama GPU use above this refuses the window
MEM_REFUSE_BYTES = int(3.5 * GIB)
MEM_WARN_BYTES = int(4.5 * GIB)
CUDA_FREE_MIN_BYTES = 2 * GIB  # torch.cuda.mem_get_info() free, else BLOCKED(gpu_busy)
WORKERS4_MIN_MEM_BYTES = int(4.5 * GIB)  # D-32(e) RAM guard for the num_workers 4 run
PRECISION_ROWS = 256
COSINE_MIN = 0.999  # Phase 8 D-18, inclusive, minimum over patches
GOLDEN_SEED = 1234
REAL_PATH_BATCH = 32
REAL_PATH_WORKERS = (2, 4)
MICROBENCH_BATCHES = (32, 64)
MICROBENCH_ITERS = 40
MICROBENCH_WARMUP = 8
UNLOAD_TIMEOUT_S = 30.0

# VISION §7.1: reference re-implementation, random init, GPU-only, fp16 autocast (patches/s).
VISION_REFERENCE = {
    "source": "VISION 7.1 reference re-implementation (random init, GPU-only, fp16 autocast, cudnn.benchmark)",
    "resnet50_trunc_256": {"bs32": 529, "bs64": 552},
    "convnextv2_tiny_in22k_imagenet": {"bs32": 256, "bs64": 250},
    "swin_tiny_in22k_imagenet": {"bs32": 367, "bs64": 375},
    "dual": {"bs32": [140, 151], "bs64": [149, 154]},
}

GOLDEN_LABEL = "spike-local cross-check; Phase 8 writes the committed golden"
SLIDE_REF_RE = re.compile(r"^[A-Za-z0-9._-]+\.(?:svs|tif|tiff)$")
EXTRACTION_ID_RE = re.compile(r"^ext_[0-9a-f]{16}$")


# --------------------------------------------------------------------------- pinned weights (D-31)
@dataclass(frozen=True)
class PinnedWeights:
    encoder_id: str
    timm_name: str
    revision: str
    sha256: str
    size_bytes: int
    license_id: str

    @property
    def non_commercial(self) -> bool:
        return self.license_id.upper().startswith("CC-BY-NC")


PINNED_WEIGHTS: tuple[PinnedWeights, ...] = (
    PinnedWeights(
        encoder_id="convnextv2_tiny_in22k_imagenet",
        timm_name="convnextv2_tiny.fcmae_ft_in22k_in1k",
        revision="b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817",
        sha256="6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9",
        size_bytes=114561694,
        license_id="CC-BY-NC-4.0",
    ),
    PinnedWeights(
        encoder_id="swin_tiny_in22k_imagenet",
        timm_name="swin_tiny_patch4_window7_224.ms_in22k_ft_in1k",
        revision="d80a6aa3419a7f825d780d7dfe7fbf78f4a65039",
        sha256="ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f",
        size_bytes=114286722,
        license_id="MIT",
    ),
)
PIN_BY_ID = {pin.encoder_id: pin for pin in PINNED_WEIGHTS}


def weights_url(pin: PinnedWeights) -> str:
    """Hugging Face resolve URL at the pinned revision (code only, never written to JSON)."""
    return f"https://huggingface.co/timm/{pin.timm_name}/resolve/{pin.revision}/model.safetensors"


def pin_target(pin: PinnedWeights, dest: Path) -> Path:
    """Phase 8 D-17 layout: ``<dest>/<encoder_id>/model.safetensors``."""
    return Path(dest) / pin.encoder_id / "model.safetensors"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_pin_file(pin: PinnedWeights, dest: Path) -> dict[str, Any]:
    """Presence, size and sha256 of the installed file against the pin."""
    target = pin_target(pin, dest)
    if not target.is_file():
        return {"present": False, "size_ok": False, "sha256_ok": False, "size_bytes": None}
    size = target.stat().st_size
    return {
        "present": True,
        "size_ok": size == pin.size_bytes,
        "sha256_ok": sha256_file(target) == pin.sha256,
        "size_bytes": size,
    }


class FetchError(RuntimeError):
    """A weight download failed or did not match the pin (the .part file is removed)."""


class _CountingRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def redirect_request(self, *args: Any, **kwargs: Any):  # noqa: ANN201
        self.count += 1
        return super().redirect_request(*args, **kwargs)


def _urllib_download(url: str, part: Path) -> bool:
    """Streamed fallback download into ``part``; returns whether a redirect was followed."""
    handler = _CountingRedirectHandler()
    opener = urllib.request.build_opener(handler)
    request = urllib.request.Request(url, headers={"User-Agent": "wsi-spike/1"})
    with opener.open(request, timeout=60) as response, open(part, "wb") as out:
        while True:
            chunk = response.read(CHUNK_BYTES)
            if not chunk:
                break
            out.write(chunk)
    return handler.count > 0


def fetch_pin(pin: PinnedWeights, dest: Path) -> dict[str, Any]:
    """Install one pinned weight file; returns its fetch record (no URL, no path)."""
    record: dict[str, Any] = {
        "timm_name": pin.timm_name,
        "revision": pin.revision,
        "sha256": pin.sha256,
        "bytes": pin.size_bytes,
        "licence": pin.license_id,
    }
    info = verify_pin_file(pin, dest)
    if info["present"] and info["size_ok"] and info["sha256_ok"]:
        return {**record, "download_method": "already_present", "redirect_followed": None, "derived": False}

    target = pin_target(pin, dest)
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    part.unlink(missing_ok=True)
    url = weights_url(pin)
    derived = False
    try:
        import torch

        torch.hub.download_url_to_file(url, str(part), hash_prefix=pin.sha256, progress=True)
        method, redirect = "torch_hub", True  # the resolve URL always redirects (HEAD, VISION 2.5)
        derived = True
    except Exception as exc:  # noqa: BLE001 - any hub failure falls back to the streamed download
        print(f"torch.hub download failed ({type(exc).__name__}); falling back to a streamed urllib download")
        part.unlink(missing_ok=True)
        try:
            redirect = _urllib_download(url, part)
        except Exception as exc2:  # noqa: BLE001
            part.unlink(missing_ok=True)
            raise FetchError(f"download failed ({type(exc2).__name__})") from exc2
        method = "urllib_fallback"

    size = part.stat().st_size if part.is_file() else -1
    if size != pin.size_bytes or sha256_file(part) != pin.sha256:
        part.unlink(missing_ok=True)
        raise FetchError("size or sha256 mismatch after download; the partial file was removed")
    os.replace(part, target)
    return {**record, "download_method": method, "redirect_followed": redirect, "derived": derived}


def _licence_text(pins: Sequence[PinnedWeights]) -> str:
    names = ", ".join(pin.encoder_id for pin in pins if pin.non_commercial)
    return (
        f"Refusing to download {names}: the weights are licensed CC-BY-NC-4.0 (non-commercial use only).\n"
        "A course or research project is fine; any checkpoint trained on these features inherits the restriction.\n"
        f"To confirm strictly non-commercial use, re-run with: --accept-license {LICENSE_ACCEPT_VALUE}\n"
        "(the MIT Swin-T weights alone need no flag: --encoder swin_tiny_in22k_imagenet)"
    )


def _update_fetch_record(records: dict[str, dict[str, Any]]) -> None:
    local = spikelib.spike_local_dir("timm")
    local.mkdir(parents=True, exist_ok=True)
    path = local / "fetch_record.json"
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        current = {}
    current.update(records)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_download_method() -> str | None:
    """download_method of the (local-only) fetch record, preferring the NC pin's own record."""
    path = spikelib.spike_local_dir("timm") / "fetch_record.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    methods = [
        entry.get("download_method")
        for entry in record.values()
        if isinstance(entry, dict) and entry.get("download_method") not in (None, "already_present")
    ]
    return methods[0] if methods else None


def cmd_fetch(args: argparse.Namespace) -> int:
    try:
        dest = spikelib.resolve_cli_path(args.dest or spikelib.encoder_weights_dir(), kind="local_artifact")
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    pins = [PIN_BY_ID[eid] for eid in args.encoder] if args.encoder else list(PINNED_WEIGHTS)
    # The licence gate comes first: nothing below touches the network before it passes.
    if any(pin.non_commercial for pin in pins) and args.accept_license != LICENSE_ACCEPT_VALUE:
        print(_licence_text(pins), file=sys.stderr)
        return 3
    status = 0
    records: dict[str, dict[str, Any]] = {}
    for pin in pins:
        try:
            record = fetch_pin(pin, dest)
        except FetchError as exc:
            print(f"{pin.encoder_id}: FAILED: {exc}", file=sys.stderr)
            status = 1
            continue
        records[pin.encoder_id] = record
        print(
            f"{pin.encoder_id}: ok  sha256={pin.sha256}  bytes={pin.size_bytes}  "
            f"method={record['download_method']}  licence={pin.license_id}"
        )
    if records:
        _update_fetch_record(records)
    if status == 0:
        print(f"weights directory: {dest}")
    return status


# --------------------------------------------------------------------------- pure helpers
def cosine_rule(stats: dict[str, Any]) -> bool:
    """Phase 8 D-18: the minimum over patches must be >= 0.999 (inclusive)."""
    return float(stats["min"]) >= COSINE_MIN


def precision_entry(stats: dict[str, Any]) -> dict[str, Any]:
    return {**stats, "meets_min_0999": cosine_rule(stats)}


def recommend_precision(*, fp16_meets: bool | None, bf16_meets: bool | None) -> str | None:
    """fp16 if it meets the rule, else bf16, else fp32 (Phase 8 D-18); None when unmeasured."""
    if fp16_meets is None and bf16_meets is None:
        return None
    if fp16_meets:
        return "fp16"
    if bf16_meets:
        return "bf16"
    return "fp32"


def golden_recipe_input(seed: int = GOLDEN_SEED):
    """Phase 8 D-13 recipe input: seed 1234, uint8 [2, 3, 256, 256]."""
    import torch

    generator = torch.Generator().manual_seed(seed)
    return torch.randint(0, 256, (2, 3, 256, 256), generator=generator, dtype=torch.uint8)


def preprocess_uint8_batch(batch):
    """uint8 [B,3,256,256] -> float [B,3,224,224]: torch bicubic antialias, ImageNet normalisation (no clamp)."""
    import torch
    import torch.nn.functional as F
    from wsi_ai.features.encoder_specs import IMAGENET_MEAN, IMAGENET_STD

    x = batch.float() / 255.0
    x = F.interpolate(x, size=(224, 224), mode="bicubic", antialias=True, align_corners=False)
    mean = torch.tensor(IMAGENET_MEAN, dtype=x.dtype, device=x.device).view(1, 3, 1, 1)
    std = torch.tensor(IMAGENET_STD, dtype=x.dtype, device=x.device).view(1, 3, 1, 1)
    return (x - mean) / std


def slide_block(slide_ref: str, extraction_id: str, *, patch_count: int) -> dict[str, Any]:
    """Role-labelled slide description: IDs and file names are inputs, never output (R-43)."""
    del extraction_id  # an input to the run, intentionally not echoed
    role = "cmu1" if slide_ref == "CMU-1.svs" else "custom"
    return {"slide_role": role, "patch_count": int(patch_count)}


def window_verdict(*, gpu_used_mib: int | None, mem_available: int | None, ps_models: Sequence[Any]) -> dict[str, Any]:
    """D-20 / R-26 window check; thresholds are inclusive and never lowered."""
    reasons: list[str] = []
    if ps_models:
        reasons.append("ollama_models_resident")
    if gpu_used_mib is not None and gpu_used_mib > GPU_FREE_MAX_MIB:
        reasons.append("gpu_busy")
    if mem_available is not None and mem_available < MEM_REFUSE_BYTES:
        reasons.append("mem_available_low")
    return {
        "reasons": reasons,
        "warn_low_memory": mem_available is not None and MEM_REFUSE_BYTES <= mem_available < MEM_WARN_BYTES,
        "gpu_telemetry": gpu_used_mib is not None,
        "mem_telemetry": mem_available is not None,
    }


def decide(
    items: dict[str, dict[str, Any]], precision: dict[str, str | None], download_method: str | None
) -> dict[str, Any]:
    """SPK-03 decision block (ADR-31 draft)."""
    ok = {
        eid: item.get("honesty_level") == "REAL-VERIFIED" and item.get("offline_load_ok") is True
        for eid, item in items.items()
    }
    recommended = {"precision": precision, "download_method": download_method}
    if ok and all(ok.values()):
        return {
            "verdict": "go",
            "reasons": ["both encoders load offline with 768-d outputs and throughput was measured"],
            "recommended": recommended,
            "adr": ADR,
        }
    reasons = [
        f"{eid}: {item.get('blocked_reason') or 'not verified'}" for eid, item in items.items() if not ok.get(eid)
    ]
    verdict = "fallback" if any(ok.values()) else "blocked"
    return {"verdict": verdict, "reasons": reasons, "recommended": recommended, "adr": ADR}


def read_wait_share(wait_seconds: float | None, runtime_seconds: float | None) -> float | None:
    if wait_seconds is None or not runtime_seconds:
        return None
    return round(wait_seconds / runtime_seconds, 4)


def _ratio(measured: float | None, reference: float | None) -> float | None:
    if not measured or not reference:
        return None
    return round(measured / reference, 3)


def _collect_blocked(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "blocked_reason" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_collect_blocked(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_collect_blocked(value))
    return found


def _find_levels(node: Any) -> list[str]:
    levels: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "honesty_level" and isinstance(value, str):
                levels.append(value)
            else:
                levels.extend(_find_levels(value))
    elif isinstance(node, list):
        for value in node:
            levels.extend(_find_levels(value))
    return levels


# --------------------------------------------------------------------------- window preparation
class WindowRefused(RuntimeError):
    """The measurement window is not clean (D-20); nothing is written."""

    def __init__(self, reasons: list[str], details: dict[str, Any], hint: str | None = None) -> None:
        self.reasons = reasons
        self.details = details
        self.hint = hint
        super().__init__("measurement window refused: " + ", ".join(reasons))


def prepare_window(args: argparse.Namespace, notes: list[str]) -> dict[str, Any]:
    """Ollama idle -> nvidia-smi / MemAvailable headroom, with no CUDA context in this process."""
    client = ollamalib.OllamaClient(args.ollama_url)
    unloaded: list[str] = []
    try:
        resident = [entry["name"] for entry in ollamalib.parse_ps(client.ps())]
    except ollamalib.OllamaUnavailable:
        resident = []
        notes.append("Ollama was not reachable: treated as having no resident model")
    if resident:
        if not args.unload_ollama:
            raise WindowRefused(
                ["ollama_models_resident"],
                {"resident_models": len(resident)},
                "re-run with --unload-ollama (unloads every resident Ollama model) or run `ollama stop <model>`",
            )
        unloaded = client.unload_all()
        if client.wait_ps_empty(UNLOAD_TIMEOUT_S) is None:
            raise WindowRefused(["ollama_unload_timeout"], {"resident_models": len(resident)})
        notes.append(f"unloaded {len(unloaded)} resident Ollama model(s) before the run (--unload-ollama)")
    gpu = spikelib.gpu_used_mib()
    mem = spikelib.meminfo()
    available = mem.get("MemAvailable")
    verdict = window_verdict(gpu_used_mib=gpu, mem_available=available, ps_models=[])
    baseline = {
        "gpu_used_mib": gpu,
        "mem_available_bytes": available,
        "swap_free_bytes": mem.get("SwapFree"),
        "limits": {
            "gpu_used_mib_max": GPU_FREE_MAX_MIB,
            "mem_available_bytes_min": MEM_REFUSE_BYTES,
            "mem_available_bytes_warn_below": MEM_WARN_BYTES,
        },
        "ollama_models_unloaded_count": len(unloaded),
    }
    if verdict["reasons"]:
        raise WindowRefused(verdict["reasons"], baseline)
    if verdict["warn_low_memory"]:
        notes.append("MemAvailable is below 4.5 GiB at the start of the window: expect swap pressure")
    if not verdict["gpu_telemetry"]:
        notes.append("GPU telemetry (nvidia-smi) was unavailable: the GPU baseline is null")
    return baseline


# --------------------------------------------------------------------------- measurement helpers (torch, lazy)
@contextmanager
def network_blocked() -> Iterator[dict[str, int]]:
    """``socket.socket`` raises while active; yields a counter of attempted sockets."""
    attempts = {"count": 0}
    real = socket.socket

    class _Blocked:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            attempts["count"] += 1
            raise OSError("network disabled by the spike during the offline-load check")

    socket.socket = _Blocked  # type: ignore[misc,assignment]
    try:
        yield attempts
    finally:
        socket.socket = real  # type: ignore[misc]


def _model_family(encoder_id: str) -> str:
    return "convnextv2" if encoder_id.startswith("convnextv2") else "swin"


def _manual_prelogits(family: str, model: Any, features: Any) -> Any:
    if family == "convnextv2":
        return model.forward_head(features, pre_logits=True)
    return features.mean((1, 2))  # Swin: NHWC feature map -> global average


def load_backbone(pin: PinnedWeights, weights_dir: Path, *, random_init: bool, timm: Any, torch: Any) -> dict[str, Any]:
    """Offline strict load (or random init), head removal, head equivalence and the golden-like check (CPU fp32)."""
    family = _model_family(pin.encoder_id)
    with network_blocked() as attempts:
        if random_init:
            model = timm.create_model(pin.timm_name, pretrained=False)
        else:
            path = pin_target(pin, weights_dir)
            model = timm.create_model(pin.timm_name, pretrained=True, pretrained_cfg_overlay={"file": str(path)})
    model.eval()
    for param in model.parameters():
        param.requires_grad_(False)
    x = preprocess_uint8_batch(golden_recipe_input())
    with torch.inference_mode():
        features = model.forward_features(x)
        manual = _manual_prelogits(family, model, features).float()
    model.reset_classifier(0)
    with torch.inference_mode():
        out = model(x).float()
    diff = float((out - manual).abs().max())
    norms = out.norm(dim=1)
    sums = out.sum(dim=1)
    return {
        "module": model,
        "offline_load_ok": not random_init,
        "network_attempts_during_load": attempts["count"],
        "output_shape": list(out.shape),
        "head_equivalence_max_abs_diff": diff,
        "golden_like": {
            "label": GOLDEN_LABEL,
            "seed": GOLDEN_SEED,
            "recipe": "uint8 [2,3,256,256] -> torch bicubic antialias 224 -> ImageNet normalisation (no clamp), CPU fp32",
            "row_l2": [float(v) for v in norms],
            "row_sum": [float(v) for v in sums],
            "row0_first8": [float(v) for v in out[0, :8]],
        },
    }


@contextmanager
def on_gpu(modules: Sequence[Any], device: str, torch: Any) -> Iterator[None]:
    """Move modules to the GPU for a measurement, then back to the CPU and free the cache."""
    for module in modules:
        module.to(device)
    try:
        yield
    finally:
        for module in modules:
            module.cpu()
        import gc

        gc.collect()
        torch.cuda.empty_cache()


def microbench(modules: Sequence[Any], batch_size: int, *, resize: bool, device: str, torch: Any) -> dict[str, Any]:
    """GPU-only rate: uint8 batch already on the GPU -> resize/normalise -> forward (fp16 autocast)."""
    batch = torch.randint(0, 256, (batch_size, 3, 256, 256), dtype=torch.uint8, device=device)

    def step() -> None:
        with torch.inference_mode(), torch.autocast(device_type="cuda", dtype=torch.float16):
            if resize:
                x = preprocess_uint8_batch(batch)
            else:
                from wsi_ai.features.encoder_specs import IMAGENET_MEAN, IMAGENET_STD

                mean = torch.tensor(IMAGENET_MEAN, device=device).view(1, 3, 1, 1)
                std = torch.tensor(IMAGENET_STD, device=device).view(1, 3, 1, 1)
                x = (batch.float() / 255.0 - mean) / std
            for module in modules:
                module(x)

    torch.backends.cudnn.benchmark = True  # VISION 7.1 setup; reset below for the production-path runs
    try:
        for _ in range(MICROBENCH_WARMUP):
            step()
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        started = time.perf_counter()
        for _ in range(MICROBENCH_ITERS):
            step()
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
        peak = torch.cuda.max_memory_allocated()
    finally:
        torch.backends.cudnn.benchmark = False
    return {
        "batch_size": batch_size,
        "iterations": MICROBENCH_ITERS,
        "patches_per_second": round(batch_size * MICROBENCH_ITERS / elapsed, 1),
        "peak_allocated_mib": round(peak / 2**20, 1),
    }


def warm_page_cache(slide: Path, manifest: Any, preprocessing: Any, torch: Any) -> None:
    """One untimed read pass so the first real-path run is not penalised by a cold page cache."""
    from torch.utils.data import DataLoader
    from wsi_ai.features.patch_dataset import ManifestPatchDataset

    dataset = ManifestPatchDataset(slide, manifest, preprocessing)
    try:
        for _ in DataLoader(dataset, batch_size=REAL_PATH_BATCH, num_workers=2, shuffle=False, prefetch_factor=2):
            pass
    finally:
        dataset.close()


def real_path_run(
    *, encoder: Any, slide: Path, manifest: Any, workers: int, tmp_parent: Path, torch: Any
) -> dict[str, Any]:
    """One ``extract_features`` run on the production extractor path into a throw-away processed dir (D-33)."""
    from wsi_ai.features.extractor import FeatureExtractionConfig, extract_features
    from wsi_ai.slide_identity import slide_file_version

    config = FeatureExtractionConfig(batch_size=REAL_PATH_BATCH, num_workers=workers, precision="auto")
    swap_before = spikelib.meminfo()
    with tempfile.TemporaryDirectory(dir=tmp_parent) as tmp, spikelib.ResourceSampler() as sampler:
        outcome = extract_features(
            slide_path=slide,
            current_slide_version=slide_file_version(slide),
            manifest=manifest,
            encoder=encoder,
            processed_dir=Path(tmp),
            config=config,
        )
        runtime = dict(outcome.entry.manifest["runtime"])
    if outcome.cache_hit:
        raise RuntimeError("unexpected feature cache hit in a throw-away directory")
    swap_after = spikelib.meminfo()
    swap_delta = None
    if "SwapFree" in swap_before and "SwapFree" in swap_after:
        swap_delta = swap_before["SwapFree"] - swap_after["SwapFree"]
    return {
        "num_workers": workers,
        "batch_size": REAL_PATH_BATCH,
        "precision": runtime.get("precision"),
        "patch_count": runtime.get("patch_count"),
        "runtime_seconds": runtime.get("runtime_seconds"),
        "patches_per_second": runtime.get("patches_per_second"),
        "main_process_wait_for_data_seconds": runtime.get("main_process_wait_for_data_seconds"),
        "read_wait_share": read_wait_share(
            runtime.get("main_process_wait_for_data_seconds"), runtime.get("runtime_seconds")
        ),
        "encode_seconds": runtime.get("encode_seconds"),
        "peak_gpu_memory_allocated_bytes": runtime.get("peak_gpu_memory_allocated_bytes"),
        "process_peak_rss_bytes": runtime.get("process_peak_rss_bytes"),
        "swap_pswpout_delta_pages": sampler.pswpout_delta,
        "swap_used_delta_bytes": swap_delta,
        "mem_available_min_bytes": sampler.mem_available_min_bytes,
    }


def real_path_all_workers(**kwargs: Any) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for workers in REAL_PATH_WORKERS:
        key = f"workers_{workers}"
        available = spikelib.meminfo().get("MemAvailable")
        if workers == 4 and available is not None and available < WORKERS4_MIN_MEM_BYTES:
            results[key] = {
                "skipped": True,
                "reason": f"MemAvailable {available} B is below the {WORKERS4_MIN_MEM_BYTES} B (4.5 GiB) guard",
            }
            continue
        results[key] = real_path_run(workers=workers, **kwargs)
    return results


def precision_parity(*, encoder: Any, slide: Path, manifest: Any, torch: Any) -> dict[str, Any]:
    """fp16/bf16-vs-fp32 cosine over the first 256 manifest rows (same tensors)."""
    from wsi_ai.features.patch_dataset import ManifestPatchDataset

    count = min(PRECISION_ROWS, int(manifest.patch_count))
    dataset = ManifestPatchDataset(slide, manifest, encoder.preprocessing, indices=range(count))
    try:
        tensors = [dataset[i][0] for i in range(count)]
    finally:
        dataset.close()
    batches = [torch.stack(tensors[i : i + REAL_PATH_BATCH]) for i in range(0, count, REAL_PATH_BATCH)]
    del tensors

    def embed(dtype: Any) -> Any:
        import numpy as np

        return np.concatenate([encoder.encode_batch(batch, dtype).cpu().numpy() for batch in batches], axis=0)

    tf32 = (torch.backends.cudnn.allow_tf32, torch.backends.cuda.matmul.allow_tf32)
    torch.backends.cudnn.allow_tf32 = False  # a true fp32 reference
    torch.backends.cuda.matmul.allow_tf32 = False
    try:
        reference = embed(None)
    finally:
        torch.backends.cudnn.allow_tf32, torch.backends.cuda.matmul.allow_tf32 = tf32
    result: dict[str, Any] = {
        "rows": count,
        "reference": "fp32 on the GPU with TF32 disabled",
        "fp16_vs_fp32": precision_entry(spikelib.cosine_stats(embed(torch.float16), reference)),
    }
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError("bf16_unsupported")
    result["bf16_vs_fp32"] = precision_entry(spikelib.cosine_stats(embed(torch.bfloat16), reference))
    return result


def spike_spec(pin: PinnedWeights, *, random_init: bool) -> Any:
    from wsi_ai.features.encoder_specs import (
        IMAGENET_MEAN,
        IMAGENET_STD,
        EncoderSpec,
        PreprocessingConfig,
    )

    return EncoderSpec(
        encoder_id=pin.encoder_id,
        encoder_version="spike-1",
        display_name=f"timm {pin.timm_name} (spike-local)",
        category="spike-local measurement",
        pretraining_domain="natural_images",
        architecture=pin.timm_name,
        embedding_dim=EMBEDDING_DIM,
        weights_filename="model.safetensors",
        weights_url=None,
        weights_sha256_prefix=None if random_init else pin.sha256,
        license=pin.license_id,
        source="timm",
        preprocessing=PreprocessingConfig(224, "bicubic", IMAGENET_MEAN, IMAGENET_STD),
    )


@dataclass
class Context:
    torch: Any
    timm: Any
    device: str
    resolved_device: Any
    slide: Path
    manifest: Any
    weights_dir: Path
    tmp_parent: Path


def _step(item: dict[str, Any], name: str, fn: Callable[[], Any]) -> Any:
    """Run one measurement step; a failure marks the item BLOCKED with the exception class only."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - recorded as BLOCKED, never fabricated
        traceback.print_exc(file=sys.stderr)
        item["honesty_level"] = "BLOCKED"
        item.setdefault("blocked_reason", f"{name}_failed:{type(exc).__name__}")
        return None


def measure_encoder(pin: PinnedWeights, ctx: Context) -> tuple[dict[str, Any], Any]:
    """Measure one encoder; returns (JSON item, CPU module or None)."""
    torch = ctx.torch
    probe = verify_pin_file(pin, ctx.weights_dir)
    healthy = probe["present"] and probe["size_ok"] and probe["sha256_ok"]
    item: dict[str, Any] = {
        "timm_name": pin.timm_name,
        "revision": pin.revision,
        "license": pin.license_id,
        "weights": probe,
        "random_init": not healthy,
    }
    if not healthy:
        if not probe["present"]:
            item["blocked_reason"] = "licence_not_accepted" if pin.non_commercial else "weights_absent"
        else:
            item["blocked_reason"] = "weights_sha_mismatch"
        item["honesty_level"] = "BLOCKED"
        item["offline_load_ok"] = False
        item["note"] = "throughput below is random-init and speed-only; no precision parity is claimed"

    loaded = _step(
        item,
        "timm_load",
        lambda: load_backbone(pin, ctx.weights_dir, random_init=not healthy, timm=ctx.timm, torch=torch),
    )
    if loaded is None:
        if item.get("blocked_reason", "").startswith("timm_load_failed"):
            item["blocked_reason"] = "timm_incompatible:" + item["blocked_reason"].split(":", 1)[1]
        item["offline_load_ok"] = False
        return item, None
    module = loaded.pop("module")
    if healthy:
        item["offline_load_ok"] = loaded.pop("offline_load_ok")
    else:
        loaded.pop("offline_load_ok")
    item.update(loaded)

    def bench() -> dict[str, Any]:
        out: dict[str, Any] = {}
        with on_gpu([module], ctx.device, torch):
            for batch_size in MICROBENCH_BATCHES:
                entry = microbench([module], batch_size, resize=True, device=ctx.device, torch=torch)
                reference = VISION_REFERENCE[pin.encoder_id][f"bs{batch_size}"]
                entry["vision_reference_patches_per_second"] = reference
                entry["ratio_to_reference"] = {
                    "value": _ratio(entry["patches_per_second"], reference),
                    "derived": True,
                    "formula": "measured / vision_reference",
                }
                out[f"bs{batch_size}"] = entry
        return out

    item["microbench"] = _step(item, "microbench", bench)

    def real() -> dict[str, Any]:
        from wsi_ai.features.encoder import Encoder

        sha = pin.sha256 if healthy else "random_init"
        encoder = Encoder(spike_spec(pin, random_init=not healthy), module, ctx.resolved_device, sha)
        try:
            runs = real_path_all_workers(
                encoder=encoder, slide=ctx.slide, manifest=ctx.manifest, tmp_parent=ctx.tmp_parent, torch=torch
            )
            if healthy:
                item["precision"] = precision_parity(
                    encoder=encoder, slide=ctx.slide, manifest=ctx.manifest, torch=torch
                )
            else:
                item["precision"] = {
                    "blocked_reason": "random_init_not_representative",
                    "honesty_level": "BLOCKED",
                }
        finally:
            module.cpu()
            from wsi_ai.runtime.device import release_cuda_memory

            release_cuda_memory()
        return runs

    item["real_path"] = _step(item, "real_path", real)

    precision = item.get("precision")
    if isinstance(precision, dict) and "fp16_vs_fp32" in precision:
        item["recommended_precision"] = recommend_precision(
            fp16_meets=precision["fp16_vs_fp32"]["meets_min_0999"],
            bf16_meets=precision.get("bf16_vs_fp32", {}).get("meets_min_0999"),
        )
    elif healthy:
        item["recommended_precision"] = None
    item.setdefault("honesty_level", "REAL-VERIFIED")
    return item, module


def measure_baseline(ctx: Context) -> dict[str, Any]:
    """resnet50_trunc_imagenet: calibration and baseline re-check on the same path."""
    from wsi_ai.features.encoder import EncoderConfig, load_encoder
    from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec

    item: dict[str, Any] = {"encoder_id": BASELINE_ENCODER_ID}
    availability = encoder_availability(get_encoder_spec(BASELINE_ENCODER_ID), ctx.weights_dir)
    if not availability["available"]:
        item.update({"honesty_level": "BLOCKED", "blocked_reason": "weights_absent"})
        return item
    encoder = load_encoder(EncoderConfig(BASELINE_ENCODER_ID, ctx.weights_dir), ctx.resolved_device)
    module = encoder.module
    module.cpu()

    def bench() -> dict[str, Any]:
        out: dict[str, Any] = {}
        with on_gpu([module], ctx.device, ctx.torch):
            for batch_size in MICROBENCH_BATCHES:
                entry = microbench([module], batch_size, resize=False, device=ctx.device, torch=ctx.torch)
                reference = VISION_REFERENCE["resnet50_trunc_256"][f"bs{batch_size}"]
                entry["vision_reference_patches_per_second"] = reference
                entry["ratio_to_reference"] = {
                    "value": _ratio(entry["patches_per_second"], reference),
                    "derived": True,
                    "formula": "measured / vision_reference",
                }
                out[f"bs{batch_size}"] = entry
        return out

    item["microbench"] = _step(item, "microbench", bench)

    def real() -> dict[str, Any]:
        try:
            encoder.module.to(ctx.device)
            return real_path_all_workers(
                encoder=encoder, slide=ctx.slide, manifest=ctx.manifest, tmp_parent=ctx.tmp_parent, torch=ctx.torch
            )
        finally:
            encoder.module.cpu()
            from wsi_ai.runtime.device import release_cuda_memory

            release_cuda_memory()

    item["real_path"] = _step(item, "real_path", real)
    item.setdefault("honesty_level", "REAL-VERIFIED")
    return item


# --------------------------------------------------------------------------- run
def _validate_run_args(args: argparse.Namespace) -> tuple[Path, Path, Path, Path]:
    if not SLIDE_REF_RE.match(args.slide_ref):
        raise ValueError("--slide-ref must be a bare slide file name (.svs/.tif/.tiff)")
    if not EXTRACTION_ID_RE.match(args.extraction_id):
        raise ValueError("--extraction-id must look like ext_<16 hex>")
    from wsi_ai.slide_identity import compute_slide_id

    out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
    weights_dir = spikelib.resolve_cli_path(
        args.weights_dir if args.weights_dir else spikelib.encoder_weights_dir(), kind="local_artifact"
    )
    slide = spikelib.raw_dir() / args.slide_ref
    manifest_dir = spikelib.processed_dir() / compute_slide_id(args.slide_ref) / args.extraction_id
    if not slide.is_file():
        raise ValueError("the slide referenced by --slide-ref is not under the raw data directory")
    if not manifest_dir.is_dir():
        raise ValueError("no patch manifest for --extraction-id under the processed directory")
    return out, weights_dir, slide, manifest_dir


def _blocked_envelope(
    reason: str, results: dict[str, Any], notes: list[str], start: dict[str, Any]
) -> dict[str, Any]:
    return spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision={"verdict": "blocked", "reasons": [reason], "recommended": {}, "adr": ADR},
        honesty_level="BLOCKED",
        blocked_reason=reason,
        start_snapshot=start,
        packages=("timm", "torch", "safetensors", "huggingface_hub", "numpy"),
        notes=notes,
    )


def run_measurement(args: argparse.Namespace) -> Path:
    start = spikelib.conditions_snapshot()  # before anything is unloaded, loaded or measured
    out, weights_dir, slide, manifest_dir = _validate_run_args(args)
    notes: list[str] = []
    baseline = prepare_window(args, notes)  # raises WindowRefused (nothing written)

    os.environ["HF_HUB_OFFLINE"] = "1"  # before timm is imported (D-32 b)
    results: dict[str, Any] = {"preflight": baseline, "reference_vision_7_1": VISION_REFERENCE}
    try:
        import timm
        import torch
        from wsi_ai.imaging.patch_manifest import load_patch_manifest
        from wsi_ai.runtime.device import resolve_device
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        reason = f"timm_incompatible:import_{type(exc).__name__}"
        env = _blocked_envelope(reason, results, notes, start)
        return spikelib.write_result(out, env)

    results["versions"] = {
        **spikelib.package_versions(("timm", "safetensors", "huggingface_hub", "torch")),
        "torch_runtime": torch.__version__,
        "cuda_runtime": torch.version.cuda,
    }
    if not torch.cuda.is_available():
        env = _blocked_envelope("cuda_unavailable", results, notes, start)
        return spikelib.write_result(out, env)
    torch.cuda.init()  # first CUDA context of this process, after the window checks
    free_bytes, total_bytes = torch.cuda.mem_get_info()
    results["preflight"] = {**baseline, "cuda_free_bytes": int(free_bytes), "cuda_total_bytes": int(total_bytes)}
    if free_bytes < CUDA_FREE_MIN_BYTES:
        env = _blocked_envelope("gpu_busy", results, notes, start)
        return spikelib.write_result(out, env)

    manifest = load_patch_manifest(manifest_dir)
    resolved = resolve_device("cuda")
    tmp_parent = spikelib.spike_local_dir("timm")
    tmp_parent.mkdir(parents=True, exist_ok=True)
    ctx = Context(
        torch=torch,
        timm=timm,
        device=resolved.device,
        resolved_device=resolved,
        slide=slide,
        manifest=manifest,
        weights_dir=weights_dir,
        tmp_parent=tmp_parent,
    )
    results["slide"] = slide_block(args.slide_ref, args.extraction_id, patch_count=manifest.patch_count)

    from wsi_ai.features.encoder_specs import get_encoder_spec

    warm_page_cache(slide, manifest, get_encoder_spec(BASELINE_ENCODER_ID).preprocessing, torch)
    notes.append("page cache warmed by one untimed read pass before the real-path runs; cold-start reads are slower")

    items: dict[str, dict[str, Any]] = {}
    modules: dict[str, Any] = {}
    for pin in PINNED_WEIGHTS:
        item, module = measure_encoder(pin, ctx)
        items[pin.encoder_id] = item
        if module is not None:
            modules[pin.encoder_id] = module
    results["encoders"] = items

    dual: dict[str, Any] = {"honesty_level": "REAL-VERIFIED", "reference": VISION_REFERENCE["dual"]}
    if len(modules) == len(PINNED_WEIGHTS):
        dual["random_init"] = any(item.get("random_init") for item in items.values())

        def dual_bench() -> None:
            with on_gpu(list(modules.values()), ctx.device, torch):
                for batch_size in MICROBENCH_BATCHES:
                    dual[f"bs{batch_size}"] = microbench(
                        list(modules.values()), batch_size, resize=True, device=ctx.device, torch=torch
                    )

        _step(dual, "dual_microbench", dual_bench)
    else:
        dual.update({"honesty_level": "BLOCKED", "blocked_reason": "an_encoder_failed_to_build"})
    results["dual"] = dual

    results["baseline_resnet"] = measure_baseline(ctx)
    modules.clear()

    precision = {
        eid: item.get("recommended_precision") for eid, item in items.items() if "recommended_precision" in item
    }
    decision = decide(items, precision, read_download_method())
    results["notes_on_method"] = [
        "real-path peak RSS is the process-lifetime maximum, not per run",
        "fp32 reference for parity runs on the GPU with TF32 disabled",
        "microbench: cudnn.benchmark on, uint8 batch resident on the GPU; real path: production defaults",
    ]
    levels = _find_levels(results)
    level = spikelib.weakest_honesty(levels)
    blocked = sorted(set(_collect_blocked(results)))
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        honesty_level=level,
        blocked_reason=", ".join(blocked) if level == "BLOCKED" else None,
        start_snapshot=start,
        packages=("timm", "torch", "safetensors", "huggingface_hub", "numpy"),
        unverified=[
            GOLDEN_LABEL,
            "no thermal soak was measured: rates are for a cool GPU at the logged start conditions",
            "reference numbers from VISION 7.1 are a re-implementation, not timm itself",
        ],
        notes=notes,
    )
    return spikelib.write_result(out, env)


def cmd_run(args: argparse.Namespace) -> int:
    try:
        path = run_measurement(args)
    except WindowRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        for key, value in exc.details.items():
            print(f"  {key}: {value}", file=sys.stderr)
        if exc.hint:
            print(f"  hint: {exc.hint}", file=sys.stderr)
        print("free resources and re-run; the thresholds are never lowered (D-20)", file=sys.stderr)
        return 3
    except (spikelib.SpikePathError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(path)
    return 0


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="download the pinned weights (licence-gated, user-run)")
    fetch.add_argument("--accept-license", default=None, help=f"type {LICENSE_ACCEPT_VALUE} to confirm non-commercial use")
    fetch.add_argument("--dest", default=None, help="weights directory (default: the encoder weights directory)")
    fetch.add_argument(
        "--encoder", action="append", choices=sorted(PIN_BY_ID), default=None, help="repeatable; default: all pins"
    )
    run = sub.add_parser("run", help="measure offline load, throughput and precision")
    run.add_argument("--weights-dir", default=None)
    run.add_argument("--slide-ref", required=True, help="slide file name under the raw data directory")
    run.add_argument("--extraction-id", required=True, help="Phase 2 patch-manifest extraction ID")
    run.add_argument("--unload-ollama", action="store_true", help="allow unloading resident Ollama models")
    run.add_argument("--ollama-url", default=ollamalib.DEFAULT_BASE_URL)
    run.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args)
    return cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
