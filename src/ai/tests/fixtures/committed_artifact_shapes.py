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
* 08 D-39 / D-41 (``cohort-features/1.0``, ``phase8_multi_encoder_benchmark/1.0`` including the
  ``j2k`` block of the J2K slide measured in the same TCGA file, ``phase8-benchmark-ids/1.0``).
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


# --------------------------------------------------------------------------- Phase 8 benchmarks (08 D-41)
_SHA_IDS_CMU1 = "1111111111111111222222222222222233333333333333334444444444444444"
_SHA_IDS_TCGA40X = "5555555555555555666666666666666677777777777777778888888888888888"
_SHA_IDS_TCGA_J2K = "dddd1111dddd2222dddd3333dddd4444dddd5555dddd6666dddd7777dddd8888"
_SHA_CV_SPLIT = "99999999999999990000000000000000aaaaaaaaaaaaaaaabbbbbbbbbbbbbbbb"
_SHA_EXTRACTIONS = "ccccccccccccccccddddddddddddddddeeeeeeeeeeeeeeeeffffffffffffffff"

#: The D-02 encoder catalogue ids (names, not internal ids).
_BENCH_ENCODERS = ("resnet50_trunc_imagenet", "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet")


def _bench_host_block() -> dict:
    return {
        "cpu_model": "Example CPU",
        "gpu_name": "Example GPU",
        "gpu_total_mib": 4096,
        "logical_cpus": 16,
        "ram_total_bytes": 16365973504,
    }


def _bench_memory() -> dict:
    """The D-49 ``ProcessTreeMemorySampler.summary()`` keys (``gpu_used_peak_mib`` added by the benchmark)."""
    return {
        "sampler_interval_s": 0.25,
        "system_mem_available_min_mib": 2048.0,
        "process_tree_peak_rss_mib": 2900.0,
        "process_tree_peak_pss_mib": 2500.0,
        "swap_used_delta_mib": 0.0,
        "gpu_used_peak_mib": 2310.0,
    }


def _bench_config(encoders: tuple[str, ...], num_workers: int) -> dict:
    return {
        "encoders": list(encoders),
        "batch_size": 32,
        "num_workers": num_workers,
        "precision": {encoder: "fp16" for encoder in encoders},
        "cold": True,
        "patches": 512,
        "seconds": 14.2,
        "patches_per_second": 36.1,
        "read_wait_share": 0.08,
        "per_encoder_encode_seconds": {encoder: 3.1 for encoder in encoders},
        "preprocess_seconds": 1.2,
        "peak_gpu_memory_allocated_mib": 2100.5,
        "peak_gpu_memory_reserved_mib": 2300.0,
        "main_process_peak_rss_mib": 1900.0,
        "memory": _bench_memory(),
    }


def _bench_read_throughput() -> list[dict]:
    return [
        {
            "num_workers": workers,
            "cold": workers == 0,
            "patches": 512,
            "seconds": seconds,
            "patches_per_second": rate,
            "memory": _bench_memory(),
        }
        for workers, seconds, rate in ((0, 13.6, 37.5), (2, 7.5, 68.2), (4, 4.3, 120.2))
    ]


def _bench_configs() -> list[dict]:
    return [
        _bench_config(_BENCH_ENCODERS[:1], 2),
        _bench_config(_BENCH_ENCODERS[1:], 2),
        _bench_config(_BENCH_ENCODERS[1:], 4),
        _bench_config(_BENCH_ENCODERS, 4),
    ]


def _bench_software() -> dict:
    """The ten ``extractor.software_versions()`` keys (Phase 8)."""
    return {
        "python": "3.12.0",
        "torch": "2.14.0",
        "torchvision": "0.29.0",
        "cuda_runtime": "12.8",
        "numpy": "2.5.3",
        "openslide_python": "1.4.2",
        "openslide_library": "3.4.1",
        "wsi_ai": "0.1.0",
        "timm": "1.0.0",
        "safetensors": "0.5.0",
    }


def _bench_thermal() -> dict:
    return {
        "minutes": 10,
        "sample_interval_s": 30.0,
        "samples": [
            {
                "t_s": 30.0,
                "patches_per_second": 150.2,
                "read_wait_share": 0.06,
                "temperature_c": 71,
                "clocks_sm_mhz": 1500,
                "power_draw_w": 62.5,
                "utilization_gpu_percent": 97,
                "memory_used_mib": 2310,
                "clocks_event_reasons_active": ["gpu_idle"],
                "hw_thermal_slowdown": False,
                "sw_thermal_slowdown": False,
                "sw_power_cap": False,
            }
        ],
        "rate_first_5min": 150.2,
        "rate_last_5min": 147.9,
        "drift_pct": -1.5,
        "power": {"ac_online": True, "power_profile": "performance"},
    }


def _bench_slide(*, is_tcga: bool, compression: str = "JPEG") -> dict:
    return {
        "mpp_x": 0.2525 if is_tcga else 0.499,
        "mag_class": "40x" if is_tcga else "20x",
        "objective_power": 40.0 if is_tcga else 20.0,
        "compression": compression,
    }


def _bench_j2k_block() -> dict:
    """The J2K slide measured in the same committed TCGA file (session decision 2)."""
    return {
        "slide_role": "tcga_j2k_bench_b",
        "patch_count": 2100,
        "slide": _bench_slide(is_tcga=True, compression="J2K"),
        "selection": {
            "rule": "D-42",
            "mag_class": "40x",
            "compression": "J2K",
            "compression_relaxed": False,
            "n_candidates": 12,
        },
        "read_throughput": _bench_read_throughput(),
        "configs": _bench_configs(),
    }


def _phase8_benchmark(slide_role: str, *, is_tcga: bool, inputs: list[dict]) -> dict:
    """The committed Phase 8 benchmark: role label and measurements only (08 D-41, R-43)."""
    return {
        "schema": "phase8_multi_encoder_benchmark/1.0",
        "honesty_level": "REAL-VERIFIED",
        "measured_at": "2026-10-20T09:12:00Z",
        "slide_role": slide_role,
        "patch_count": 2966,
        "slide": _bench_slide(is_tcga=is_tcga),
        "host": _bench_host_block(),
        "software": _bench_software(),
        "gpu_idle_snapshot": {
            "memory_used_mib": 404,
            "memory_total_mib": 4096,
            "utilisation_percent": 0,
            "temperature_c": 41,
        },
        "lease": {"used": True, "wait_seconds": 0.0, "hold_seconds": 310.5},
        "read_throughput": _bench_read_throughput(),
        "configs": _bench_configs(),
        "full_extraction": {
            "cold_wall_seconds": 95.3,
            "cache_hit_seconds": 0.9,
            "rows_loaded": 2966,
            "cache_size_mb": {encoder: 12.5 for encoder in _BENCH_ENCODERS},
            "runtime": {
                "device": "cuda",
                "batch_size": 32,
                "num_workers": 2,
                "precision": {encoder: "fp16" for encoder in _BENCH_ENCODERS},
                "patches_per_second": 36.1,
                "read_wait_share": 0.08,
                "peak_gpu_memory_allocated_mib": 2100.5,
            },
        },
        "resnet_parity": {"feature_id_equal": True, "min_cos": 0.9999, "mean_cos": 1.0},
        "precision_parity": {
            encoder: {"rows": 256, "candidate": "fp16", "min_cos": 0.999, "mean_cos": 0.9999, "passes": True}
            for encoder in _BENCH_ENCODERS
        },
        "thermal": _bench_thermal() if is_tcga else None,
        "cohort_projection": (
            {
                "total_patches": 1_500_000,
                "by_compression": {
                    "JPEG": {"patches": 700_000, "dual_patches_per_second": 150.0},
                    "J2K": {"patches": 800_000, "dual_patches_per_second": 100.0},
                },
                "num_workers": 2,
                "projected_hours_dual": 3.37,
                "split_across_nights": False,
            }
            if is_tcga
            else None
        ),
        "selection": (
            {
                "rule": "D-42",
                "mag_class": "40x",
                "compression": "JPEG",
                "compression_relaxed": False,
                "n_candidates": 37,
            }
            if is_tcga
            else None
        ),
        "j2k": _bench_j2k_block() if is_tcga else None,
        "comparison_to_research": {
            "source": "VISION 7.1",
            "patches_per_second": {
                "resnet50_trunc_imagenet": 529,
                "convnextv2_tiny_in22k_imagenet": 256,
                "swin_tiny_in22k_imagenet": 367,
                "dual": [140, 151],
                "triple": [117, 118],
            },
        },
        "inputs": inputs,
    }


PHASE8_BENCH_CMU1 = _phase8_benchmark(
    "cmu1",
    is_tcga=False,
    inputs=[artifact_ref("phase8_bench_ids_cmu1", _SHA_IDS_CMU1)],
)

PHASE8_BENCH_TCGA40X = _phase8_benchmark(
    "tcga_40x_bench_a",
    is_tcga=True,
    inputs=[
        artifact_ref("phase8_bench_ids_tcga_40x_bench_a", _SHA_IDS_TCGA40X),
        artifact_ref("phase8_bench_ids_tcga_j2k_bench_b", _SHA_IDS_TCGA_J2K),
        artifact_ref("cv_split_v1", _SHA_CV_SPLIT),
        artifact_ref("cohort_extractions_v1", _SHA_EXTRACTIONS),
    ],
)


# --------------------------------------------------------------------------- Phase 4 spike (04 D-04)
def _spike_role(compression: str, mag: int, tissue_patches: int, size_bytes: int) -> dict:
    return {
        "honesty_level": "REAL-VERIFIED",
        "manifest": {
            "effective_mpp_x": 0.5004,
            "effective_mpp_y": 0.5004,
            "footprint": {"height": 551, "width": 551},
            "grid_candidates": 7812,
            "manifest_reused": False,
            "mpp_tolerance_applied": False,
            "prepare_seconds": 0.378,
            "relative_mpp_error_x": 0.00084,
            "tissue_patches": tissue_patches,
        },
        "network": {
            "bytes_transferred": size_bytes,
            "content_md5_matches": True,
            "content_range_raw": f"67108864-{size_bytes - 1}/{size_bytes}",
            "content_range_total_ok": True,
            "interrupt_at_bytes": 67108864,
            "interrupt_clamped": False,
            "mb_s_overall": 0.512,
            "mb_s_p50_10s": 0.839,
            "md5_ok": True,
            "published": True,
            "restarted_from_zero": False,
            "resume_http_status": 206,
            "resume_offset_ok": True,
            "size_bytes": size_bytes,
            "size_gib": 0.35,
            "size_ok": True,
            "stream_seconds": 732.9,
            "ttfb_resume_s": 31.7,
            "ttfb_s": 1.6,
            "windows_10s": 73,
        },
        "openslide": {
            "app_mag": mag,
            "compression": compression,
            "level0_height": 35072,
            "level0_width": 68608,
            "level_count": 4,
            "level_downsamples": [1.0, 4.0, 16.0, 32.0],
            "mpp_x": 0.2325,
            "mpp_y": 0.2325,
            "objective_power": float(mag),
            "open_ok": True,
            "thumbnail_s": 0.211,
            "vendor": "aperio",
        },
        "raw_read_region_512": {
            "ms_per_region": 25.82,
            "patches_per_second": 38.7,
            "positions": "evenly_spaced_manifest_tissue_patches",
            "region_pixels": 512,
            "regions": 64,
            "seconds": 1.653,
        },
        "read_rate": {
            "num_workers_0": {"patches": 512, "patches_per_second": 37.5, "seconds": 13.637},
            "num_workers_2": {"patches": 512, "patches_per_second": 68.2, "seconds": 7.51},
            "num_workers_4": {"patches": 512, "patches_per_second": 120.2, "seconds": 4.259},
            "page_cache_warmed": True,
            "patches": 512,
        },
    }


PHASE4_SPIKE = {
    "schema": "spike-result/1.0",
    "spike_id": "SPK-04",
    "name": "gdc_download",
    "honesty_level": "REAL-VERIFIED",
    "measured_at": "2026-10-11T15:47:55Z",
    "conditions": {
        "gpu_used_mib_before": 404,
        "mem_available_bytes_before": 11109826560,
        "notes": [],
        "swap_used_bytes_before": 4115431424,
    },
    "decision": {
        "adr": "ADR-31",
        "reasons": ["every role resumed with 206, an adjacent Content-Range and matching MD5"],
        "recommended": {"downloader": "direct_gdc_api", "j2k_usable": True},
        "verdict": "direct_api",
    },
    "git": {"commit": "feda6806c7fb045dd975deec4e09bcbcd846820a", "dirty": True},
    "host": _bench_host_block(),
    "notes": ["page cache warmed by an untimed read pass before the read-rate runs"],
    "software": {"packages": {"httpx": "0.28.1", "numpy": "2.5.3"}, "python": "3.12.3"},
    "unverified": ["one run on one network path at one time of day: rates vary with GDC load"],
    "results": {
        "data_release": "Data Release 46.0 - August 10, 2026",
        "definitions": {"mb_s": "decimal MB/s = bytes / 1e6 / seconds"},
        "head_status": 400,
        "roles": {
            "A_j2k": _spike_role("J2K", 20, 2966, 375480752),
            "B_jpeg40x": _spike_role("JPEG", 40, 5120, 812345678),
            "C_20x": _spike_role("JPEG", 20, 2100, 250123456),
        },
    },
}


# --------------------------------------------------------------------------- git-ignored registries (R-43 registry profile)
# These carry internal ids (slide_/ext_/feat_) by design and are NEVER committed; they pass
# scan_public_payload with the defaults, not scan_committed_json.  The documented schemas (07 D-09,
# 08 D-39 / D-41) hold no patient key; a pat_ value is registry-legal and is exercised by injection.
_REG_SLIDES = (
    ("slide_0123456789abcdef", "ext_aaaaaaaaaaaaaaaa", "feat_bbbbbbbbbbbbbbbb", "dev"),
    ("slide_fedcba9876543210", "ext_cccccccccccccccc", "feat_dddddddddddddddd", "test"),
)

PHASE7_COHORT_EXTRACTIONS = {
    "schema": "cohort-extractions/1.0",
    "task_id": "tcga_nsclc_luad_lusc",
    "cohort_id": "cohort_0123456789abcdef",
    "dataset_sha256": _SHA_CV_SPLIT,
    "label_csv_sha256": _SHA_EXTRACTIONS,
    "encoder_id": "resnet50_trunc_imagenet",
    "patch_config": {"target_mpp": 0.5, "output_size": 256, "mpp_tolerance": 0.05, "min_patches": 50},
    "tissue_config_key": "tissue_default",
    "prepare_report_sha256": _SHA_PREPARE_REPORT,
    "slides": [
        {
            "slide_id": slide_id,
            "partition": partition,
            "extraction_id": extraction_id,
            "patch_count": 1500 + n,
            "feature_id": feature_id,
        }
        for n, (slide_id, extraction_id, feature_id, partition) in enumerate(_REG_SLIDES)
    ],
}

PHASE8_COHORT_FEATURES = {
    "schema": "cohort-features/1.0",
    "task_id": "tcga_nsclc_luad_lusc",
    "dataset_sha256": _SHA_CV_SPLIT,
    "cohort_extractions_sha256": _SHA_EXTRACTIONS,
    "cv_split_sha256": _SHA_CV_SPLIT,
    "created_at": "2026-10-21T08:00:00Z",
    "encoders": [
        {
            "encoder_id": encoder,
            "encoder_version": "1.0",
            "weights_sha256": _SHA_IDS_CMU1,
            "preprocessing_fingerprint": _SHA_IDS_TCGA40X,
            "embedding_dim": 1024,
            "license_id": "example-license",
        }
        for encoder in _BENCH_ENCODERS
    ],
    "slides": [
        {
            "slide_id": slide_id,
            "partition": partition,
            "extraction_id": extraction_id,
            "patch_count": 1500 + n,
            "feature_ids": {encoder: feature_id for encoder in _BENCH_ENCODERS},
            "status": "ok",
            "error_code": None,
        }
        for n, (slide_id, extraction_id, feature_id, partition) in enumerate(_REG_SLIDES)
    ],
    "summary": {
        "n_slides": len(_REG_SLIDES),
        "n_ok": len(_REG_SLIDES),
        "n_failed": 0,
        "bytes_by_encoder": {encoder: 25_000_000 for encoder in _BENCH_ENCODERS},
    },
}

PHASE8_BENCH_IDS_SIDECAR = {
    "schema": "phase8-benchmark-ids/1.0",
    "slide_role": "tcga_40x_bench_a",
    "slide_id": _REG_SLIDES[0][0],
    "extraction_id": _REG_SLIDES[0][1],
    "patch_count": 2966,
    "feature_ids": {encoder: _REG_SLIDES[0][2] for encoder in _BENCH_ENCODERS},
    "resnet_parity": {"expected_feature_id": _REG_SLIDES[0][2], "feature_id": _REG_SLIDES[0][2]},
    "partition": "dev",
    "cv_split_sha256": _SHA_CV_SPLIT,
    "cohort_extractions_sha256": _SHA_EXTRACTIONS,
}
