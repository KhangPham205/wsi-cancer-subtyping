"""On-demand patch dataset backed by a Phase 2 patch manifest.

Each item is read from the original slide with the Phase 2 ``read_patch``
function (identical pixels to the backend patch preview), then preprocessed
for the encoder. Nothing is preloaded: memory is bounded by the DataLoader's
batch size x prefetch depth.

With ``raw=True`` the dataset skips preprocessing and yields the exact Phase 2
pixels as a contiguous uint8 ``[3, H, W]`` tensor, so one slide read can feed
several encoders that each apply their own preprocessing on the device (D-19).

OpenSlide handles are process-local. The handle is opened lazily in whichever
process calls ``__getitem__`` (main process or a DataLoader worker) and is
never pickled; a forked worker detects the PID change and opens its own.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

from wsi_ai.features.encoder import preprocess_patch
from wsi_ai.features.encoder_specs import PreprocessingConfig
from wsi_ai.imaging.patch_extraction import PatchExtractionConfig, read_patch
from wsi_ai.imaging.patch_manifest import PatchManifest


class ManifestPatchDataset(Dataset):
    def __init__(
        self,
        slide_path: str | Path,
        manifest: PatchManifest,
        preprocessing: PreprocessingConfig | None = None,
        indices: Sequence[int] | None = None,
        *,
        raw: bool = False,
    ) -> None:
        if not raw and preprocessing is None:
            raise ValueError("preprocessing is required unless raw=True")
        self.raw = raw
        self.slide_path = str(slide_path)
        self.manifest = manifest
        self.preprocessing = preprocessing
        self.read_config = PatchExtractionConfig(
            output_width=manifest.output_width, output_height=manifest.output_height
        )
        self.indices = (
            np.arange(manifest.patch_count, dtype=np.int64)
            if indices is None
            else np.asarray(indices, dtype=np.int64)
        )
        self._osr = None
        self._pid: int | None = None

    def __len__(self) -> int:
        return int(self.indices.shape[0])

    def __getitem__(self, i: int) -> tuple[torch.Tensor, int]:
        row = int(self.indices[i])
        image = self.read_image(row)
        if self.raw:
            if image.mode != "RGB":
                image = image.convert("RGB")
            pixels = torch.from_numpy(np.asarray(image, dtype=np.uint8).copy())
            return pixels.permute(2, 0, 1).contiguous(), row
        return preprocess_patch(image, self.preprocessing), row

    def read_image(self, row: int) -> Image.Image:
        """Read manifest row ``row`` as an RGB PIL image (Phase 2 pixels)."""
        return read_patch(self._handle(), self.manifest.patch_record(row), self.read_config)

    def _handle(self):
        pid = os.getpid()
        if self._osr is None or self._pid != pid:
            import openslide

            # A handle inherited through fork belongs to the parent: never
            # close or reuse it here, just open this process's own handle.
            self._osr = openslide.OpenSlide(self.slide_path)
            self._pid = pid
        return self._osr

    def close(self) -> None:
        if self._osr is not None and self._pid == os.getpid():
            try:
                self._osr.close()
            except Exception:
                pass
        self._osr = None
        self._pid = None

    def __getstate__(self):
        state = self.__dict__.copy()
        state["_osr"] = None
        state["_pid"] = None
        return state

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
