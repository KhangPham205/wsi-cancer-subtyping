"""Generate a small pyramidal TIFF for local testing/perf without a real SVS.

Usage: python scripts/make_synthetic_wsi.py OUT_PATH [--base 4096] [--levels 4]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


def make_pyramidal_tiff(path: Path, base: int = 4096, num_levels: int = 4) -> Path:
    import tifffile

    yy, xx = np.mgrid[0:base, 0:base]
    arr = np.empty((base, base, 3), dtype=np.uint8)
    arr[..., 0] = (xx * 255 // base).astype(np.uint8)
    arr[..., 1] = (yy * 255 // base).astype(np.uint8)
    arr[..., 2] = ((xx + yy) * 255 // (2 * base)).astype(np.uint8)

    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256))
        for i in range(1, num_levels):
            f = 2 ** i
            tif.write(arr[::f, ::f, :], photometric="rgb", tile=(256, 256), subfiletype=1)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--base", type=int, default=4096)
    ap.add_argument("--levels", type=int, default=4)
    args = ap.parse_args()
    p = make_pyramidal_tiff(Path(args.out), args.base, args.levels)
    print(f"wrote {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
