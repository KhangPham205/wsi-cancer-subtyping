"""Persistent, versioned patch-embedding cache (HDF5 + JSON, no PyTorch).

Layout::

    <processed_dir>/<slide_id>/features/<feature_id>/
        features.h5            embeddings [N, D] float32 + per-row patch table
        feature_manifest.json  identity, encoder/preprocessing metadata, runtime

Identity
--------
``feature_id`` is a hash of everything that determines the embedding values:
slide ID + file version, the Phase 2 manifest (content fingerprint of the
patch geometry and extraction configuration), encoder ID/version, the exact
encoder weights (SHA-256), the preprocessing configuration, and the feature
extraction algorithm version. Any change produces a different ``feature_id``
so embeddings are never reused across incompatible encoders or patch sets.
Runtime choices (device, batch size, workers, fp16/fp32 autocast) are
recorded in the manifest but are not part of the identity.

Integrity
---------
* Embedding row ``i`` always corresponds to Phase 2 manifest row ``i``
  (``patch_index`` is stored explicitly and checked).
* Embeddings are written incrementally into a preallocated, chunked dataset
  inside a temporary directory; only a fully written, verified cache is
  renamed to ``<feature_id>`` with ``status: completed``. An interrupted run
  leaves only a ``.tmp-*`` directory, which is never treated as a cache entry.
* An exclusive per-feature lock prevents concurrent writers.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.imaging.patch_manifest import PatchManifest, atomic_publish_dir
from wsi_ai.runtime.filelock import FileLock, LockBusyError

FEATURE_ALGORITHM = "frozen_encoder_patch_features"
FEATURE_ALGORITHM_VERSION = "1.0.0"
FEATURE_FORMAT_VERSION = "1.0"
FEATURES_DIRNAME = "features"
FEATURES_H5 = "features.h5"
FEATURE_MANIFEST = "feature_manifest.json"
FEATURE_ID_PATTERN = re.compile(r"^feat_[0-9a-f]{16}$")


def feature_job_key(feature_ids: Sequence[str]) -> str:
    """Dedup key of a (possibly multi-encoder) feature job (D-30).

    One feature id yields the id itself, so single-encoder keys stay byte-identical;
    several yield the sorted unique ids joined by ``+``. Torch-free.
    """
    ids = list(feature_ids)
    if not ids:
        raise ValueError("feature_job_key needs at least one feature id")
    for fid in ids:
        if not isinstance(fid, str) or not FEATURE_ID_PATTERN.fullmatch(fid):
            raise ValueError(f"not a feature id (expected feat_ + 16 hex): {fid!r}")
    unique = sorted(set(ids))
    return unique[0] if len(unique) == 1 else "+".join(unique)
STATUS_COMPLETED = "completed"


class FeatureCacheError(RuntimeError):
    """A feature cache is missing, incomplete, or inconsistent."""


class FeatureCacheBusyError(FeatureCacheError):
    """Another process is currently writing this feature cache."""


@dataclass(frozen=True)
class FeatureCacheIdentity:
    slide_id: str
    slide_version: str
    extraction_id: str
    manifest_fingerprint: str
    encoder_id: str
    encoder_version: str
    encoder_weights_sha256: str
    preprocessing_fingerprint: str
    feature_algorithm: str = FEATURE_ALGORITHM
    feature_algorithm_version: str = FEATURE_ALGORITHM_VERSION

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    def feature_id(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")
        return "feat_" + hashlib.sha256(blob).hexdigest()[:16]

    @classmethod
    def build(
        cls,
        manifest: PatchManifest,
        *,
        encoder_id: str,
        encoder_version: str,
        encoder_weights_sha256: str,
        preprocessing_fingerprint: str,
    ) -> FeatureCacheIdentity:
        return cls(
            slide_id=manifest.slide_id,
            slide_version=manifest.slide_version,
            extraction_id=manifest.extraction_id,
            manifest_fingerprint=manifest.fingerprint,
            encoder_id=encoder_id,
            encoder_version=encoder_version,
            encoder_weights_sha256=encoder_weights_sha256,
            preprocessing_fingerprint=preprocessing_fingerprint,
        )


def features_root(processed_dir: Path, slide_id: str) -> Path:
    return Path(processed_dir) / slide_id / FEATURES_DIRNAME


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
@dataclass
class FeatureCacheEntry:
    feature_id: str
    directory: Path
    manifest: dict[str, Any]

    @property
    def patch_count(self) -> int:
        return int(self.manifest["patch_count"])

    @property
    def embedding_dim(self) -> int:
        return int(self.manifest["embedding_dim"])

    @property
    def identity(self) -> dict[str, str]:
        return dict(self.manifest["identity"])

    def load_embeddings(self) -> np.ndarray:
        import h5py

        with h5py.File(str(self.directory / FEATURES_H5), "r") as f:
            return np.asarray(f["embeddings"][()], dtype=np.float32)

    def load_patch_table(self) -> dict[str, Any]:
        import h5py

        with h5py.File(str(self.directory / FEATURES_H5), "r") as f:
            return {
                "patch_index": np.asarray(f["patch_index"][()], dtype=np.int64),
                "patch_id": [p.decode() if isinstance(p, bytes) else str(p) for p in f["patch_id"][()]],
                "x_level0": np.asarray(f["x_level0"][()], dtype=np.int64),
                "y_level0": np.asarray(f["y_level0"][()], dtype=np.int64),
                "width_level0": np.asarray(f["width_level0"][()], dtype=np.int64),
                "height_level0": np.asarray(f["height_level0"][()], dtype=np.int64),
            }

    def summary(self) -> dict[str, Any]:
        """JSON-safe metadata without filesystem paths."""
        m = self.manifest
        return {
            "feature_id": self.feature_id,
            "status": m.get("status"),
            "slide_id": m["identity"]["slide_id"],
            "extraction_id": m["identity"]["extraction_id"],
            "patch_count": self.patch_count,
            "embedding_dim": self.embedding_dim,
            "encoder": m.get("encoder"),
            "identity": self.identity,
            "runtime": m.get("runtime"),
            "created_at": m.get("created_at"),
        }


def open_feature_cache(
    directory: Path,
    *,
    expected_identity: FeatureCacheIdentity | None = None,
    expected_patch_count: int | None = None,
    expected_dim: int | None = None,
) -> FeatureCacheEntry:
    """Open a completed cache directory and validate it."""
    import h5py

    directory = Path(directory)
    if not FEATURE_ID_PATTERN.fullmatch(directory.name):
        raise FeatureCacheError(f"'{directory.name}' is not a published feature cache.")
    manifest_path = directory / FEATURE_MANIFEST
    h5_path = directory / FEATURES_H5
    if not manifest_path.is_file() or not h5_path.is_file():
        raise FeatureCacheError(f"Feature cache '{directory.name}' is incomplete.")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("status") != STATUS_COMPLETED:
        raise FeatureCacheError(f"Feature cache '{directory.name}' is not completed.")
    if manifest.get("feature_id") != directory.name:
        raise FeatureCacheError("Feature cache directory name does not match its feature_id.")

    identity = manifest.get("identity", {})
    if FeatureCacheIdentity(**identity).feature_id() != directory.name:
        raise FeatureCacheError("Feature cache identity hash does not match its feature_id.")
    if expected_identity is not None and identity != expected_identity.to_dict():
        raise FeatureCacheError("Feature cache identity does not match the requested configuration.")

    n = int(manifest["patch_count"])
    d = int(manifest["embedding_dim"])
    if expected_patch_count is not None and n != expected_patch_count:
        raise FeatureCacheError(f"Feature cache has {n} rows, expected {expected_patch_count}.")
    if expected_dim is not None and d != expected_dim:
        raise FeatureCacheError(f"Feature cache has embedding_dim {d}, expected {expected_dim}.")
    with h5py.File(str(h5_path), "r") as f:
        if f["embeddings"].shape != (n, d):
            raise FeatureCacheError(
                f"Embeddings shape {f['embeddings'].shape} does not match manifest ({n}, {d})."
            )
        patch_index = np.asarray(f["patch_index"][()])
        if patch_index.shape != (n,) or not np.array_equal(patch_index, np.arange(n)):
            raise FeatureCacheError("Embedding rows are not aligned with patch-manifest rows.")
    return FeatureCacheEntry(feature_id=directory.name, directory=directory, manifest=manifest)


def find_feature_cache(
    processed_dir: Path,
    identity: FeatureCacheIdentity,
    *,
    expected_patch_count: int,
    expected_dim: int | None = None,
) -> FeatureCacheEntry | None:
    """Return the valid cache for ``identity`` or None (never a partial one)."""
    directory = features_root(processed_dir, identity.slide_id) / identity.feature_id()
    if not directory.is_dir():
        return None
    try:
        return open_feature_cache(
            directory,
            expected_identity=identity,
            expected_patch_count=expected_patch_count,
            expected_dim=expected_dim,
        )
    except (FeatureCacheError, OSError, KeyError, TypeError, ValueError):
        return None


def list_feature_caches(processed_dir: Path, slide_id: str) -> list[dict[str, Any]]:
    """Manifests of all published, completed caches for a slide (newest first)."""
    root = features_root(processed_dir, slide_id)
    if not root.is_dir():
        return []
    found = []
    for child in root.iterdir():
        if not child.is_dir() or not FEATURE_ID_PATTERN.fullmatch(child.name):
            continue
        try:
            manifest = json.loads((child / FEATURE_MANIFEST).read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if manifest.get("status") == STATUS_COMPLETED and manifest.get("feature_id") == child.name:
            found.append(manifest)
    found.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    return found


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
class _FileLock(FileLock):
    """Feature-cache writer lock: the shared ``FileLock`` raising ``FeatureCacheBusyError`` (D-40)."""

    def acquire(self, timeout_s: float = 0.0, poll_s: float = 0.1) -> _FileLock:
        try:
            super().acquire(timeout_s=timeout_s, poll_s=poll_s)
        except LockBusyError:
            if not self.uses_flock():  # pragma: no cover - non-POSIX fallback
                raise FeatureCacheBusyError(f"Feature cache '{self.path.name}' is locked.") from None
            raise FeatureCacheBusyError(
                f"Another process is writing feature cache '{self.path.name[len('.lock-'):]}'."
            ) from None
        return self


class FeatureCacheWriter:
    """Incrementally write one slide's embeddings, then publish atomically.

    Usage::

        with FeatureCacheWriter(processed_dir, identity, manifest, dim, encoder_meta) as w:
            for rows, emb in batches:
                w.write_batch(rows, emb)
            entry = w.commit(runtime_metadata)

    Two-phase form (all-or-nothing publish across several writers, D-22)::

        with ExitStack() as stack:
            writers = [stack.enter_context(FeatureCacheWriter(...)) for ...]
            ...  # write_batch on every writer
            for w in writers:
                w.finalize(runtime_metadata)   # flush, verify, write the manifest
            entries = [w.publish() for w in writers]  # atomic rename, in order

    ``commit(runtime)`` is exactly ``finalize(runtime)`` followed by ``publish()``.
    A finalized but unpublished writer is aborted on context exit (tmp dir
    removed, lock released). A crash between two ``publish()`` calls leaves
    complete, independently valid caches plus ``.tmp-*`` directories for the
    rest; a rerun cache-hits the finished ones and recomputes only the others.
    """

    CHUNK_ROWS = 256

    def __init__(
        self,
        processed_dir: Path,
        identity: FeatureCacheIdentity,
        manifest: PatchManifest,
        embedding_dim: int,
        encoder_metadata: dict[str, Any],
    ) -> None:
        if manifest.slide_id != identity.slide_id or manifest.extraction_id != identity.extraction_id:
            raise FeatureCacheError("Writer identity does not match the patch manifest.")
        self.processed_dir = Path(processed_dir)
        self.identity = identity
        self.feature_id = identity.feature_id()
        self.manifest = manifest
        self.embedding_dim = int(embedding_dim)
        self.encoder_metadata = encoder_metadata
        self.root = features_root(self.processed_dir, identity.slide_id)
        self.final_dir = self.root / self.feature_id
        self.tmp_dir = self.root / f".tmp-{self.feature_id}-{uuid.uuid4().hex[:8]}"
        self._lock = _FileLock(self.root / f".lock-{self.feature_id}")
        self._h5 = None
        self._emb = None
        self._written = np.zeros(manifest.patch_count, dtype=bool)
        self._committed = False
        self._finalized = False

    # -- lifecycle ------------------------------------------------------------
    def __enter__(self) -> FeatureCacheWriter:
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None or not self._committed:
            self.abort()

    def open(self) -> None:
        import h5py

        self._lock.acquire()
        try:
            self.tmp_dir.mkdir(parents=True)
            n, d = self.manifest.patch_count, self.embedding_dim
            self._h5 = h5py.File(str(self.tmp_dir / FEATURES_H5), "w")
            self._emb = self._h5.create_dataset(
                "embeddings", shape=(n, d), dtype="float32",
                chunks=(max(1, min(n, self.CHUNK_ROWS)), d),
            )
            m = self.manifest
            self._h5.create_dataset("patch_index", data=np.arange(n, dtype=np.int64))
            self._h5.create_dataset(
                "patch_id", data=np.array(m.patch_ids, dtype=object).reshape(n),
                dtype=h5py.string_dtype(),
            )
            self._h5.create_dataset("x_level0", data=m.x_level0)
            self._h5.create_dataset("y_level0", data=m.y_level0)
            self._h5.create_dataset("width_level0", data=m.width_level0)
            self._h5.create_dataset("height_level0", data=m.height_level0)
            self._h5.attrs["feature_id"] = self.feature_id
            self._h5.attrs["embedding_dim"] = d
        except BaseException:
            self.abort()
            raise

    def write_batch(self, rows: np.ndarray, embeddings: np.ndarray) -> None:
        if self._emb is None:
            raise FeatureCacheError("Writer is not open.")
        rows = np.asarray(rows, dtype=np.int64)
        embeddings = np.asarray(embeddings, dtype=np.float32)
        if embeddings.shape != (rows.shape[0], self.embedding_dim):
            raise FeatureCacheError(
                f"Batch shape {embeddings.shape} does not match ({rows.shape[0]}, {self.embedding_dim})."
            )
        if rows.size == 0:
            return
        if rows.min() < 0 or rows.max() >= self.manifest.patch_count:
            raise FeatureCacheError("Batch row index is outside the patch manifest.")
        if np.any(self._written[rows]) or len(np.unique(rows)) != rows.size:
            raise FeatureCacheError("A patch row was written more than once.")
        if not np.all(np.isfinite(embeddings)):
            raise FeatureCacheError("Encoder produced non-finite embeddings (NaN/Inf).")
        order = np.argsort(rows, kind="stable")
        rows, embeddings = rows[order], embeddings[order]
        if rows[-1] - rows[0] + 1 == rows.size:  # contiguous fast path
            self._emb[int(rows[0]):int(rows[-1]) + 1] = embeddings
        else:
            self._emb[rows] = embeddings
        self._written[rows] = True

    @property
    def rows_written(self) -> int:
        return int(self._written.sum())

    def commit(self, runtime: dict[str, Any]) -> FeatureCacheEntry:
        self.finalize(runtime)
        return self.publish()

    def finalize(self, runtime: dict[str, Any]) -> None:
        """Verify every row is written, close the h5 and write the manifest into ``tmp_dir``.

        Nothing becomes visible to readers until ``publish()``.
        """
        if self._finalized:
            raise FeatureCacheError("Writer is already finalized.")
        if self._h5 is None:
            raise FeatureCacheError("Writer is not open.")
        if not np.all(self._written):
            missing = int((~self._written).sum())
            raise FeatureCacheError(f"Cannot commit: {missing} patch rows have no embedding.")
        self._h5.flush()
        self._h5.close()
        self._h5 = None
        self._emb = None
        manifest = {
            "feature_id": self.feature_id,
            "status": STATUS_COMPLETED,
            "format_version": FEATURE_FORMAT_VERSION,
            "identity": self.identity.to_dict(),
            "patch_count": self.manifest.patch_count,
            "embedding_dim": self.embedding_dim,
            "row_order": "embedding row i == patch manifest row i",
            "coordinate_system": "level0_wsi_pixels",
            "source_patch_manifest": {
                "extraction_id": self.manifest.extraction_id,
                "manifest_fingerprint": self.manifest.fingerprint,
                "extraction_config": self.manifest.extraction_config,
                "native_level": self.manifest.native_level,
                "native_level_downsample": self.manifest.native_level_downsample,
            },
            "encoder": self.encoder_metadata,
            "runtime": runtime,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (self.tmp_dir / FEATURE_MANIFEST).write_text(json.dumps(manifest, indent=2))
        self._finalized = True

    def publish(self) -> FeatureCacheEntry:
        """Atomically rename the finalized tmp dir to ``final_dir`` and verify it."""
        if not self._finalized:
            raise FeatureCacheError("Cannot publish: finalize() has not been called.")
        if self._committed:
            raise FeatureCacheError("Writer is already published.")
        atomic_publish_dir(self.tmp_dir, self.final_dir)
        self._committed = True
        self._lock.release()
        return open_feature_cache(
            self.final_dir,
            expected_identity=self.identity,
            expected_patch_count=self.manifest.patch_count,
            expected_dim=self.embedding_dim,
        )

    def abort(self) -> None:
        if self._h5 is not None:
            try:
                self._h5.close()
            except Exception:
                pass
            self._h5 = None
            self._emb = None
        if not self._committed:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        self._lock.release()
