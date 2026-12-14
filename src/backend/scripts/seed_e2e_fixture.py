"""Seed synthetic slides and inferences for the Phase 10 backend tests and the browser (E2E) harness (D-51).

Usage::

    python scripts/seed_e2e_fixture.py --root DIR
    python scripts/seed_e2e_fixture.py --data-dir D --processed-dir P --models-dir M --out FIXTURE_JSON

``--root DIR`` is the shorthand for ``--data-dir DIR/raw --processed-dir DIR/processed --models-dir DIR/models
--out DIR/fixture.json``. A relative path is resolved against ``wsi_ai.runtime.paths.repo_root()``, never the
current directory (R-25).

Every slide is a synthetic pyramidal TIFF written with ``make_synthetic_wsi.make_pyramidal_tiff`` and every model
is a ``synthetic_test_fixture`` checkpoint, so the results are only visible to an API started with
``allow_synthetic_models`` and must never be reported as performance. The fixture JSON lists ids only, never
paths: ``{slides: {name: {slide_id, extraction_id, inference_id, model_id, peak_patch_index, low_patch_index,
patch_count}}}``. The ``m1ctx`` slide carries the M1-shaped ``context_mil`` model (format 1.2, ``requires_coords``,
single ``phikon_v2`` entry, shape only). This is the one seeder (Phase 15 extends it, it does not fork it).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from make_synthetic_wsi import make_pyramidal_tiff  # noqa: E402
from wsi_ai.inference.synthetic_fixture import (  # noqa: E402
    SyntheticInferenceFixture,
    write_synthetic_inference,
    write_synthetic_manifest,
)
from wsi_ai.runtime.paths import repo_root  # noqa: E402
from wsi_ai.slide_identity import compute_slide_id  # noqa: E402

SAMPLE = "sample"
DENSE = "dense"
STALE = "stale"
NOINFER = "noinfer"
NOATTN = "noattn"
NOCARD = "nocard"
BADCARD = "badcard"
M1CTX = "m1ctx"

#: Slide names in seeding order; the fixture JSON key of a slide is its name, its file is ``<name>.tif``.
SEEDED_SLIDES: tuple[str, ...] = (SAMPLE, DENSE, STALE, NOINFER, NOATTN, NOCARD, BADCARD, M1CTX)

#: Pyramid depth of every seeded slide (the viewer needs more than one level).
PYRAMID_LEVELS = 4
#: Base edge (pixels) and patch footprint of the ordinary slides: 2048 / 128 = 16 x 16 = 256 patches.
BASE_SIZE = 2048
FOOTPRINT = 128

#: dense.tif: base 4096, output 32 px at stride 23 (overlapping), (4096 - 32) // 23 + 1 = 177 cells per axis.
#: The extraction config accepts both values, so these are the D-51 values unchanged (recorded in ``notes``).
DENSE_BASE_SIZE = 4096
DENSE_OUTPUT_SIZE = 32
DENSE_STRIDE = 23

#: Models of the seeded results. The ordinary slides share one; the dense slide has its own because its
#: contract (patch extraction signature) differs; nocard and badcard exist to exercise the card error states.
MODEL_ID = "synthetic_fixture_abmil"
DENSE_MODEL_ID = "synthetic_fixture_dense"
NOCARD_MODEL_ID = "synthetic_fixture_nocard"
BADCARD_MODEL_ID = "synthetic_fixture_badcard"
#: The M1-shaped synthetic model (20D-D5): a format-1.2 ``context_mil`` contract, never loaded here.
M1CTX_MODEL_ID = "synthetic_fixture_context_mil"

#: The task id every seeded inference carries. This is the Phase 13 fixture
#: task (the same ``FIXTURE_TASK_ID`` the backend assistant API tests seed
#: with): the D-08 grounded-input gate only serves tasks with a
#: ``tasks.<id>.scope`` entry in the served texts, and the
#: ``write_synthetic_inference`` default (``synthetic_fixture_task``) has
#: none, so seeded insight/follow-up jobs would refuse with
#: ``task_unsupported`` (surfaced as ``grounding_failed``).
FIXTURE_TASK_ID = "tcga_nsclc_luad_lusc"

#: How far the stale slide's mtime is moved forward (seconds), so its recorded slide version no longer matches.
STALE_MTIME_BUMP_SECONDS = 3600


# --------------------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------------------


def resolve_path(value: str | Path) -> Path:
    """An absolute path as given; a relative one joined to ``repo_root()`` (R-25), never the CWD."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else repo_root() / path


# --------------------------------------------------------------------------------------
# Seeding
# --------------------------------------------------------------------------------------


def _write_slide(data_dir: Path, name: str, base: int) -> Path:
    """Write ``<data_dir>/<name>.tif``, replacing an earlier copy and the artifacts derived from it."""
    path = data_dir / f"{name}.tif"
    path.unlink(missing_ok=True)
    make_pyramidal_tiff(path, base=base, num_levels=PYRAMID_LEVELS)
    return path


def _reset_processed(processed_dir: Path, slide_path: Path, data_dir: Path) -> None:
    """Remove this slide's earlier artifacts (only ``processed/<slide_id>``), so a re-run is idempotent."""
    slide_id = compute_slide_id(slide_path.relative_to(data_dir))
    shutil.rmtree(processed_dir / slide_id, ignore_errors=True)


def _entry(fixture: SyntheticInferenceFixture) -> dict[str, Any]:
    return {
        "slide_id": fixture.slide_id,
        "extraction_id": fixture.extraction_id,
        "inference_id": fixture.inference_id,
        "model_id": fixture.model_id,
        "peak_patch_index": fixture.peak_patch_index,
        "low_patch_index": fixture.low_patch_index,
        "patch_count": fixture.patch_count,
    }


def _seed_one(
    name: str,
    data_dir: Path,
    processed_dir: Path,
    models_dir: Path,
    *,
    base: int = BASE_SIZE,
    output_size: int = FOOTPRINT,
    stride: int | None = None,
    **fixture_kwargs: Any,
) -> tuple[Path, SyntheticInferenceFixture]:
    path = _write_slide(data_dir, name, base)
    _reset_processed(processed_dir, path, data_dir)
    fixture = write_synthetic_inference(
        slide_path=path,
        data_dir=data_dir,
        processed_dir=processed_dir,
        models_dir=models_dir,
        output_size=output_size,
        stride=stride,
        task_id=FIXTURE_TASK_ID,
        **fixture_kwargs,
    )
    return path, fixture


def _seed_sample(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """sample.tif: 2048 px, footprint 128, 16 x 16 = 256 patches with a peak and a low patch."""
    _, fixture = _seed_one(SAMPLE, data_dir, processed_dir, models_dir, model_id=MODEL_ID)
    return _entry(fixture)


def _seed_dense(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """dense.tif: 4096 px, output 32 at stride 23, 177 x 177 = 31,329 overlapping patches."""
    _, fixture = _seed_one(
        DENSE,
        data_dir,
        processed_dir,
        models_dir,
        base=DENSE_BASE_SIZE,
        output_size=DENSE_OUTPUT_SIZE,
        stride=DENSE_STRIDE,
        model_id=DENSE_MODEL_ID,
    )
    return _entry(fixture)


def _seed_stale(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """stale.tif: a complete result, then the slide file's mtime is moved forward.

    The recorded slide version (size, mtime_ns, inode) no longer matches, so the manifest and the result are both
    stale and every inference route answers 409 ``stale_inference``.
    """
    path, fixture = _seed_one(STALE, data_dir, processed_dir, models_dir, model_id=MODEL_ID)
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + STALE_MTIME_BUMP_SECONDS * 1_000_000_000))
    return _entry(fixture)


def _seed_noinfer(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """noinfer.tif: a patch manifest only, so there is no result and no model."""
    del models_dir
    path = _write_slide(data_dir, NOINFER, BASE_SIZE)
    _reset_processed(processed_dir, path, data_dir)
    manifest = write_synthetic_manifest(
        slide_path=path, data_dir=data_dir, processed_dir=processed_dir, output_size=FOOTPRINT
    )
    return {
        "slide_id": manifest.slide_id,
        "extraction_id": manifest.extraction_id,
        "inference_id": None,
        "model_id": None,
        "peak_patch_index": None,
        "low_patch_index": None,
        "patch_count": len(manifest.patch_ids),
    }


def _seed_noattn(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """noattn.tif: a completed result without ``attention.h5``, so the heatmap is unavailable."""
    _, fixture = _seed_one(NOATTN, data_dir, processed_dir, models_dir, model_id=MODEL_ID, write_attention=False)
    return _entry(fixture)


def _seed_nocard(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """nocard.tif: a result from a model without ``model_card.json`` (card 404)."""
    _, fixture = _seed_one(NOCARD, data_dir, processed_dir, models_dir, model_id=NOCARD_MODEL_ID, card="missing")
    return _entry(fixture)


def _seed_badcard(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """badcard.tif: a result from a model whose card fails validation (card 409)."""
    _, fixture = _seed_one(BADCARD, data_dir, processed_dir, models_dir, model_id=BADCARD_MODEL_ID, card="invalid")
    return _entry(fixture)


def _seed_m1ctx(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """m1ctx.tif: a completed result from the M1-shaped synthetic model (20D-D5).

    2048 px, footprint 128, 16 x 16 = 256 patches; the model contract is format 1.2
    (``context_mil``, ``requires_coords``, single ``phikon_v2`` entry) with schema 1.1
    contributions, so the select → predict → heatmap path is exercised for an M1-shaped model.
    """
    _, fixture = _seed_one(
        M1CTX, data_dir, processed_dir, models_dir, model_id=M1CTX_MODEL_ID, architecture="context_mil"
    )
    return _entry(fixture)


_SEEDERS: dict[str, Callable[[Path, Path, Path], dict[str, Any]]] = {
    SAMPLE: _seed_sample,
    DENSE: _seed_dense,
    STALE: _seed_stale,
    NOINFER: _seed_noinfer,
    NOATTN: _seed_noattn,
    NOCARD: _seed_nocard,
    BADCARD: _seed_badcard,
    M1CTX: _seed_m1ctx,
}


def seed(
    data_dir: Path, processed_dir: Path, models_dir: Path, only: str | None = None
) -> dict[str, Any]:
    """Seed every slide of :data:`SEEDED_SLIDES` and return the fixture document (ids only).

    ``only`` seeds a single slide (Phase 15 D-05h/D-64: the llm-offline and
    index-missing backends seed ``sample`` only). The one implementation is
    reused; there is no fork.
    """
    if only is not None and only not in _SEEDERS:
        raise ValueError(f"unknown seed slide {only!r} (expected one of {sorted(_SEEDERS)}).")
    data_dir, processed_dir, models_dir = Path(data_dir), Path(processed_dir), Path(models_dir)
    for directory in (data_dir, processed_dir, models_dir):
        directory.mkdir(parents=True, exist_ok=True)
    names = (only,) if only is not None else SEEDED_SLIDES
    slides = {name: _SEEDERS[name](data_dir, processed_dir, models_dir) for name in names}
    notes = {
        DENSE: {
            "output_size": DENSE_OUTPUT_SIZE,
            "stride": DENSE_STRIDE,
            "grid": f"{(DENSE_BASE_SIZE - DENSE_OUTPUT_SIZE) // DENSE_STRIDE + 1}x"
            f"{(DENSE_BASE_SIZE - DENSE_OUTPUT_SIZE) // DENSE_STRIDE + 1}",
        }
    }
    return {"notes": notes, "processed_dir": str(processed_dir), "slides": slides}


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Seed synthetic slides, patch manifests and inferences (D-51). Relative paths resolve "
        "against the repository root."
    )
    parser.add_argument("--root", help="shorthand for DIR/raw, DIR/processed, DIR/models and DIR/fixture.json")
    parser.add_argument("--data-dir", help="directory that receives the slide files")
    parser.add_argument("--processed-dir", help="directory that receives manifests and inference results")
    parser.add_argument("--models-dir", help="directory that receives the synthetic model checkpoints")
    parser.add_argument("--out", help="path of the fixture JSON")
    parser.add_argument("--only", choices=sorted(_SEEDERS), help="seed one slide only (Phase 15 D-05h)")
    return parser


def resolve_targets(args: argparse.Namespace, parser: argparse.ArgumentParser) -> tuple[Path, Path, Path, Path]:
    """The four target paths from either invocation form; errors exit through ``parser.error``."""
    individual = {
        "--data-dir": args.data_dir,
        "--processed-dir": args.processed_dir,
        "--models-dir": args.models_dir,
        "--out": args.out,
    }
    if args.root is not None:
        used = [flag for flag, value in individual.items() if value is not None]
        if used:
            parser.error(f"--root cannot be combined with {', '.join(used)}")
        root = resolve_path(args.root)
        return root / "raw", root / "processed", root / "models", root / "fixture.json"
    missing = [flag for flag, value in individual.items() if value is None]
    if missing:
        parser.error(f"give --root DIR, or all of --data-dir, --processed-dir, --models-dir and --out (missing {', '.join(missing)})")
    return (
        resolve_path(args.data_dir),
        resolve_path(args.processed_dir),
        resolve_path(args.models_dir),
        resolve_path(args.out),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir, processed_dir, models_dir, out = resolve_targets(args, parser)
    document = seed(data_dir, processed_dir, models_dir, only=args.only)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"seeded {len(document['slides'])} synthetic slide(s): data={data_dir} processed={processed_dir} "
        f"models={models_dir} fixture={out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
