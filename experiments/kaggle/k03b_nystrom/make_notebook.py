"""Build the self-contained Kaggle K-03b Nyström resource spike notebook.

This generator uses only the standard library, so the notebook can be prepared
locally without PyTorch. The actual T4 measurements happen inside Kaggle.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def markdown(value: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": textwrap.dedent(value).strip().splitlines(keepends=True),
    }


def code(value: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": textwrap.dedent(value).strip().splitlines(keepends=True),
    }


cells = [
    markdown(
        """
        # K-03b — Nyström attention resource spike on Kaggle T4

        Phase 19–20 working plan, task K-03b. Measure time and GPU memory on a
        **synthetic** bag of 28,345 tokens, the maximum development bag size
        reported by the Phase 7 manifests. No slide, feature cache, label or
        private dataset is read. This is a compute measurement, not model
        performance.

        The candidate for Phase 20 T1 uses d=256, 8 heads, 256 landmarks and
        two Nyström attention layers. This notebook measures one and two
        attention layers. Projection, PPEG, class-specific head, optimizer
        state and data loading are outside this spike, so the two-layer
        measurement is not the final T1 training footprint.

        Run with GPU T4 and Internet enabled. The notebook fails visibly on a
        non-T4 host. It writes only counts, configuration, timings and VRAM to
        /kaggle/working/k03b/k03b_results.json.

        Library API: https://github.com/lucidrains/nystrom-attention
        Wheel and SHA-256: https://pypi.org/project/nystrom-attention/0.0.14/
        """
    ),
    code(
        """
        # 1. Host gate and counts-only run record
        import gc
        import importlib.metadata
        import json
        import os
        import statistics
        import subprocess
        import sys
        import time
        from contextlib import nullcontext
        from pathlib import Path

        import torch
        from torch import nn

        OUT = Path("/kaggle/working/k03b")
        OUT.mkdir(parents=True, exist_ok=True)
        if not torch.cuda.is_available():
            raise RuntimeError("K-03b requires a Kaggle T4 GPU; no CPU substitute is recorded.")
        DEVICE = torch.device("cuda:0")
        CAPABILITY = tuple(torch.cuda.get_device_capability(DEVICE))
        if CAPABILITY != (7, 5):
            raise RuntimeError(f"K-03b requires T4 sm_75, got CUDA capability {CAPABILITY}.")

        torch.manual_seed(19)
        torch.cuda.manual_seed_all(19)
        torch.backends.cudnn.benchmark = False
        BAG_SIZE = 28_345
        D_MODEL = 256
        HEADS = 8
        LANDMARKS = 256
        PINV_ITERATIONS = 6
        WARMUP = 1
        REPEATS = 3
        RESULTS = {
            "schema": "k03b-nystrom-spike/1",
            "task": "K-03b",
            "synthetic": True,
            "bag_size_source": "Phase 7 development manifests, counts only",
            "input": {"batch": 1, "tokens": BAG_SIZE, "dim": D_MODEL},
            "configuration": {
                "heads": HEADS, "dim_head": D_MODEL // HEADS,
                "landmarks": LANDMARKS, "pinv_iterations": PINV_ITERATIONS,
                "attention_value_residual": True, "residual_conv_kernel": 33,
                "depths": [1, 2], "warmup": WARMUP, "repeats": REPEATS,
                "precisions": ["fp32", "fp16_autocast"],
            },
            "host": {
                "python": sys.version.split()[0],
                "torch": torch.__version__,
                "torch_cuda": torch.version.cuda,
                "gpu": torch.cuda.get_device_name(DEVICE),
                "capability": list(CAPABILITY),
                "gpu_total_mib": round(torch.cuda.get_device_properties(DEVICE).total_memory / 2**20),
                "kaggle_image": os.environ.get("KAGGLE_DOCKER_IMAGE"),
            },
            "package": {},
            "bench": [],
            "complete": False,
        }
        print(json.dumps({"host": RESULTS["host"], "input": RESULTS["input"]}, indent=2))
        """
    ),
    code(
        """
        # 2. Install only the pinned library into scratch; retain Kaggle's torch
        import einops
        if tuple(int(part) for part in einops.__version__.split(".")[:2]) < (0, 7):
            raise RuntimeError("nystrom-attention 0.0.14 requires einops >= 0.7.0.")

        TARGET = Path("/tmp/k03b-packages")
        TARGET.mkdir(parents=True, exist_ok=True)
        WHEEL_SHA256 = "d7e33a7d963e235dd7b862c4a1463bb049554487e4313851e832a0185d73094b"
        requirement = Path("/tmp/k03b-nystrom-requirement.txt")
        requirement.write_text(
            f"nystrom-attention==0.0.14 --hash=sha256:{WHEEL_SHA256}\\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                "--no-deps", "--only-binary=:all:", "--require-hashes",
                "--upgrade", "--target", str(TARGET), "-r", str(requirement),
            ],
            check=True,
        )
        sys.path.insert(0, str(TARGET))
        from nystrom_attention import NystromAttention

        package_version = importlib.metadata.version("nystrom-attention")
        assert package_version == "0.0.14"
        RESULTS["package"] = {
            "name": "nystrom-attention",
            "version": package_version,
            "wheel_sha256": WHEEL_SHA256,
            "einops": einops.__version__,
        }
        print(json.dumps(RESULTS["package"], indent=2))
        """
    ),
    code(
        """
        # 3. Candidate attention block and small smoke check
        class NystromStack(nn.Module):
            def __init__(self, depth):
                super().__init__()
                self.norms = nn.ModuleList(nn.LayerNorm(D_MODEL) for _ in range(depth))
                self.layers = nn.ModuleList(
                    NystromAttention(
                        dim=D_MODEL, dim_head=D_MODEL // HEADS, heads=HEADS,
                        num_landmarks=LANDMARKS, pinv_iterations=PINV_ITERATIONS,
                        residual=True, residual_conv_kernel=33, dropout=0.0,
                    )
                    for _ in range(depth)
                )

            def forward(self, tokens, mask):
                for norm, attention in zip(self.norms, self.layers):
                    tokens = tokens + attention(norm(tokens), mask=mask)
                return tokens

        smoke_model = NystromStack(2).to(DEVICE).eval()
        smoke_tokens = torch.randn(1, 512, D_MODEL, device=DEVICE)
        smoke_mask = torch.ones(1, 512, device=DEVICE, dtype=torch.bool)
        with torch.inference_mode():
            for precision in ("fp32", "fp16_autocast"):
                with torch.autocast("cuda", dtype=torch.float16, enabled=precision == "fp16_autocast"):
                    smoke_output = smoke_model(smoke_tokens, smoke_mask)
                assert smoke_output.shape == smoke_tokens.shape
                assert bool(torch.isfinite(smoke_output).all())
        del smoke_model, smoke_tokens, smoke_mask, smoke_output
        gc.collect()
        torch.cuda.empty_cache()
        print("Small-bag shape and finiteness checks passed.")
        """
    ),
    code(
        """
        # 4. Synchronized forward/backward and inference timing on the max bag
        def one_pass(model, precision, mode):
            training = mode == "forward_backward"
            model.train(training)
            model.zero_grad(set_to_none=True)
            tokens = torch.randn(
                1, BAG_SIZE, D_MODEL, device=DEVICE, dtype=torch.float32,
                requires_grad=training,
            )
            mask = torch.ones(1, BAG_SIZE, device=DEVICE, dtype=torch.bool)
            torch.cuda.synchronize(DEVICE)
            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            wall_start = time.perf_counter()
            start.record()
            grad_context = nullcontext() if training else torch.inference_mode()
            with grad_context:
                with torch.autocast("cuda", dtype=torch.float16, enabled=precision == "fp16_autocast"):
                    output = model(tokens, mask)
                    if training:
                        loss = output.float().square().mean()
                if training:
                    loss.backward()
            end.record()
            end.synchronize()
            gpu_seconds = start.elapsed_time(end) / 1000.0
            wall_seconds = time.perf_counter() - wall_start
            finite = bool(torch.isfinite(output).all())
            return gpu_seconds, wall_seconds, finite

        def publish():
            RESULTS["created_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            target = OUT / "k03b_results.json"
            temporary = OUT / "k03b_results.json.tmp"
            temporary.write_text(json.dumps(RESULTS, indent=2) + "\\n", encoding="utf-8")
            os.replace(temporary, target)

        for depth in (1, 2):
            for precision in ("fp32", "fp16_autocast"):
                for mode in ("forward_backward", "inference"):
                    record = {
                        "depth": depth, "precision": precision, "mode": mode,
                        "tokens": BAG_SIZE, "status": "pending",
                    }
                    model = None
                    try:
                        gc.collect()
                        torch.cuda.empty_cache()
                        model = NystromStack(depth).to(DEVICE)
                        record["parameters"] = sum(p.numel() for p in model.parameters())
                        for _ in range(WARMUP):
                            one_pass(model, precision, mode)
                        torch.cuda.synchronize(DEVICE)
                        torch.cuda.reset_peak_memory_stats(DEVICE)
                        baseline = torch.cuda.memory_allocated(DEVICE)
                        gpu_times, wall_times, finite = [], [], True
                        for _ in range(REPEATS):
                            gpu_time, wall_time, ok = one_pass(model, precision, mode)
                            gpu_times.append(gpu_time)
                            wall_times.append(wall_time)
                            finite = finite and ok
                        peak = torch.cuda.max_memory_allocated(DEVICE)
                        record.update({
                            "status": "ok" if finite else "non_finite",
                            "gpu_seconds_median": round(statistics.median(gpu_times), 5),
                            "wall_seconds_median": round(statistics.median(wall_times), 5),
                            "gpu_seconds_samples": [round(v, 5) for v in gpu_times],
                            "baseline_allocated_mib": round(baseline / 2**20, 1),
                            "peak_allocated_mib": round(peak / 2**20, 1),
                            "incremental_peak_mib": round((peak - baseline) / 2**20, 1),
                            "peak_reserved_mib": round(torch.cuda.max_memory_reserved(DEVICE) / 2**20, 1),
                        })
                    except torch.cuda.OutOfMemoryError:
                        record["status"] = "oom"
                    except Exception as exc:
                        record["status"] = "error"
                        record["error_type"] = type(exc).__name__
                        record["error_message"] = str(exc)[:160]
                    finally:
                        if model is not None:
                            model.zero_grad(set_to_none=True)
                        del model
                        gc.collect()
                        torch.cuda.empty_cache()
                        RESULTS["bench"].append(record)
                        publish()
                        print(record)
        """
    ),
    code(
        """
        # 5. Counts-only summary; K-03b requires usable max-bag resource rows
        needed = {
            (precision, mode)
            for precision in ("fp32", "fp16_autocast")
            for mode in ("forward_backward", "inference")
        }
        measured = {
            (row["precision"], row["mode"])
            for row in RESULTS["bench"]
            if row["depth"] == 2 and row["status"] == "ok"
        }
        RESULTS["complete"] = bool(measured == needed)
        RESULTS["limitations"] = [
            "Synthetic tokens; no slide or label data.",
            "Attention block only; excludes projection, PPEG, class head, optimizer and data loading.",
            "Single T4 device 0; not a two-GPU scaling measurement.",
        ]
        publish()
        print("K-03b two-layer max-bag measurements:", len(measured), "/", len(needed))
        for row in RESULTS["bench"]:
            print(
                f"depth={row['depth']} {row['precision']} {row['mode']}: "
                f"{row['status']} {row.get('gpu_seconds_median', '-')} s "
                f"peak={row.get('peak_allocated_mib', '-')} MiB"
            )
        print("Saved:", OUT / "k03b_results.json")
        """
    ),
]


notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

(HERE / "k03b_nystrom.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n",
    encoding="utf-8",
)
