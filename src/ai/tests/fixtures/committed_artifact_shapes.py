"""The exact payload shapes of the R-43 artifact policy (06 D-56, XR-09).

Stdlib plus :func:`wsi_ai.privacy.artifact_ref` only; no pytest import.  Phases 7 and 8 import
these in their writer tests and assert that the writer's key tree equals the shape's, so a schema
drift fails in the writer's own suite.  The values are SYNTHETIC measurements: nothing here is a
performance number and nothing identifies a slide, patient or host.

Sources of the shapes
---------------------
* 06 D-56 "Artifact policy" (profiles, ``artifact_ref``, this fixture) and 06 D-58 (Phase 7 and
  Phase 8 handoffs: pilot rows keyed by the role labels ``pilot_01``..``pilot_10``, never by
  ``patient_key`` or ``slide_id``; the role -> id map lives in a git-ignored artifact).
* 07 D-08 (``bench-tcga-prepare/1.0``, ``tcga_resnet_pilot.json``).
* 08 D-39 / D-41 (``cohort-features/1.0``, ``phase8_multi_encoder_benchmark/1.0``,
  ``phase8-benchmark-ids/1.0``).
* 04 D-04 (``experiments/benchmarks/gdc_download.json``, roles ``A_j2k`` / ``B_jpeg40x`` / ``C_20x``).

Rule: a deliberate schema change edits this fixture in the same commit as the writer that
changes the schema.  A writer must never weaken its scanner check to make a drifted payload pass.
"""

from __future__ import annotations

from wsi_ai.privacy import artifact_ref

# Fixed 64-hex digests (synthetic).
_SHA_PREPARE_REPORT = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

_PILOT_ROLES = tuple(f"pilot_{n:02d}" for n in range(1, 11))


def _pilot_row(index: int, role: str) -> dict:
    """One measured pilot row (07 D-08): a role label and numbers, no id, key, name or path."""
    return {
        "role": role,
        "patch_count": 1200 + 37 * index,
        "grid_candidates": 4000 + 101 * index,
        "manifest_seconds": 1.5 + 0.1 * index,
        "extract_seconds": 40.0 + 2.5 * index,
        "patches_per_second": 30.0 - 0.5 * index,
        "read_wait_share": 0.05 + 0.005 * index,
        "peak_gpu_memory_allocated_bytes": 900_000_000 + 1_000_000 * index,
        "process_peak_rss_bytes": 1_800_000_000 + 2_000_000 * index,
        "from_cache": False,
        "error_code": None,
        "mpp": 0.5,
        "mag_class": "20x" if index % 4 == 0 else "40x",
        "compression": "J2K" if index % 5 == 0 else "JPEG",
    }


PHASE7_PILOT = {
    "schema": "bench-tcga-prepare/1.0",
    "honesty_level": "REAL-VERIFIED",
    "measured_at": "2026-10-11T15:47:55Z",
    "host": {
        "cpu_model": "Example CPU",
        "gpu_name": "Example GPU",
        "gpu_total_mib": 4096,
        "logical_cpus": 16,
        "ram_total_bytes": 16365973504,
    },
    "gpu_idle_snapshot": {"memory_used_mib": 404, "memory_total_mib": 4096, "utilisation_percent": 0},
    "software": {"python": "3.12.0", "torch": "2.14.0", "torchvision": "0.29.0"},
    "patch_config": {
        "target_mpp": 0.5,
        "output_size": 256,
        "mpp_tolerance": 0.05,
        "min_tissue_fraction": 0.1,
        "max_patches": 100000,
        "min_patches": 50,
        "batch_size": 32,
        "precision": "auto",
        "num_workers": 2,
    },
    "rows": {role: _pilot_row(index, role) for index, role in enumerate(_PILOT_ROLES)},
    "aggregate": {
        "patches_per_slide": {"mean": 1400.0, "median": 1390.0, "p90": 1550, "max": 1573},
        "patches_per_second": {"median": 28.0, "min": 25.5},
        "read_wait_share": {"median": 0.07, "max": 0.095},
        "peak_vram_bytes_max": 909_000_000,
        "peak_rss_bytes_max": 1_818_000_000,
        "projected_cohort_hours": 12.5,
    },
    "num_workers_trial": None,
    "adopted_num_workers": 2,
    "replaces_estimates": [],
    "sources": [artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", _SHA_PREPARE_REPORT)],
}
