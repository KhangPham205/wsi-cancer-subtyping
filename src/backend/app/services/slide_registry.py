"""Server-side slide discovery and stable, opaque slide IDs.

Design notes
------------
* The API never accepts a filesystem path — only an opaque ``slide_id``. Path
  traversal is therefore impossible at the API boundary; ``resolve`` still
  re-checks that the mapped path stays inside the data directory (defense in
  depth, e.g. a symlink retargeted after discovery).
* ``slide_id`` is derived from the slide's path relative to the data directory,
  so it is stable across restarts for an unchanged file location. Content
  changes are tracked separately by ``file_version`` (size + mtime + inode) for
  cache invalidation — see ``slide_manager``.
* Discovery is stat-only (no OpenSlide open) so listing stays cheap.
* The discovery cache is keyed on a directory-tree signature (the mtimes of the
  data directory and every subdirectory), so a slide published into a nested
  directory such as ``tcga_nsclc/slides/<file_id>/`` appears without a restart
  (18 D-13). Only directories are stat-ed, never files, and symlinks are not
  followed.
"""

from __future__ import annotations

import csv
import hashlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.errors import SlideNotFoundError
from app.schemas.slides import SlideStatus, SlideSummary
from wsi_ai.slide_identity import compute_slide_id, public_display_name

logger = logging.getLogger(__name__)

# Primary acceptance target is Aperio .svs. .tif/.tiff are also accepted because
# OpenSlide opens generic pyramidal TIFFs — this enables synthetic test fixtures
# and non-Aperio slides without a separate code path.
SUPPORTED_EXTENSIONS = frozenset({".svs", ".tif", ".tiff"})
#: Folder of the slides added from the browser (Phase 23); only these can be deleted from it.
UPLOADS_DIRNAME = "uploads"


@dataclass(frozen=True, slots=True)
class SlideRecord:
    slide_id: str
    display_name: str
    abs_path: Path
    file_size_bytes: int


@dataclass(frozen=True, slots=True)
class FileVersion:
    """Identity of a file's current content for cache invalidation."""

    size: int
    mtime_ns: int
    inode: int

    def __str__(self) -> str:
        return f"{self.size}:{self.mtime_ns}:{self.inode}"


class SlideRegistry:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir: Path = data_dir.resolve()
        self._cache: tuple[str, list[SlideRecord]] | None = None

    # --------------------------------------------------------------- discovery
    def discover(self) -> list[SlideRecord]:
        """List supported slides under the data directory (stat-only)."""
        try:
            self.data_dir.stat()
        except OSError:
            self._cache = None
            return []

        signature = self._tree_signature()
        if self._cache is not None and self._cache[0] == signature:
            return self._cache[1]

        records: list[SlideRecord] = []
        if not self.data_dir.is_dir():
            self._cache = (signature, records)
            return records

        for root, _dirs, files in os.walk(self.data_dir, followlinks=False):
            for name in files:
                ext = Path(name).suffix.lower()
                if ext not in SUPPORTED_EXTENSIONS:
                    continue
                path = Path(root) / name
                try:
                    records.append(self._make_record(path))
                except _SkipFile:
                    continue
                except OSError as exc:
                    logger.warning("Cannot stat a slide file (%s)", type(exc).__name__)
                    continue

        records.sort(key=lambda r: r.display_name.lower())
        self._cache = (signature, records)
        return records

    def list_summaries(self) -> list[SlideSummary]:
        return [self._summary(r) for r in self.discover()]

    def resolve(self, slide_id: str) -> SlideRecord:
        """Map an opaque slide_id to its record, verifying the file still exists
        and still lives inside the data directory."""
        for rec in self.discover():
            if rec.slide_id == slide_id:
                if not rec.abs_path.exists():
                    raise SlideNotFoundError(f"Slide '{slide_id}' no longer exists on disk.")
                if not self._is_within_data_dir(rec.abs_path):
                    # Symlink retargeted outside the data dir after discovery.
                    raise SlideNotFoundError(f"Slide '{slide_id}' is not accessible.")
                return rec
        raise SlideNotFoundError(f"Unknown slide id '{slide_id}'.")

    def summary(self, slide_id: str) -> SlideSummary:
        return self._summary(self.resolve(slide_id))

    def invalidate(self) -> None:
        """Forget the cached listing after the API itself changed the data directory."""
        self._cache = None

    def can_delete(self, rec: SlideRecord) -> bool:
        """Only a file directly in the uploads folder: slides placed by hand are never deleted by the API."""
        return rec.abs_path.parent == self.data_dir / UPLOADS_DIRNAME

    def file_version(self, path: Path) -> FileVersion:
        st = path.stat()
        return FileVersion(st.st_size, st.st_mtime_ns, st.st_ino)

    # --------------------------------------------------------------- internals
    def _tree_signature(self) -> str:
        """Hex sha256 over the sorted (relpath, st_mtime_ns) of the data directory and every subdirectory.

        Directory stats only (no file stats), ``follow_symlinks=False`` throughout, so a symlinked
        directory is neither entered nor stat-ed through its target. A directory that disappears or
        cannot be read while walking is left out of the signature (the next change re-keys the cache).
        """
        entries: list[tuple[str, int]] = []
        stack: list[tuple[str, str]] = [(str(self.data_dir), ".")]
        while stack:
            abs_dir, rel_dir = stack.pop()
            try:
                entries.append((rel_dir, os.stat(abs_dir, follow_symlinks=False).st_mtime_ns))
                with os.scandir(abs_dir) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                rel = entry.name if rel_dir == "." else f"{rel_dir}/{entry.name}"
                                stack.append((entry.path, rel))
                        except OSError:
                            continue
            except OSError:
                continue
        entries.sort()
        digest = hashlib.sha256()
        for rel, mtime_ns in entries:
            digest.update(f"{rel}\0{mtime_ns}\n".encode())
        return digest.hexdigest()

    def _make_record(self, path: Path) -> SlideRecord:
        # Reject symlinks that escape the data directory (resolve follows links).
        if not self._is_within_data_dir(path):
            raise _SkipFile
        st = path.stat()  # follows symlink; raises OSError upstream if broken
        rel = path.resolve().relative_to(self.data_dir)
        slide_id = self._compute_slide_id(rel)
        return SlideRecord(
            slide_id=slide_id,
            display_name=public_display_name(rel, slide_id),
            abs_path=path.resolve(),
            file_size_bytes=st.st_size,
        )

    def _compute_slide_id(self, rel_path: Path) -> str:
        return compute_slide_id(rel_path)

    def _is_within_data_dir(self, path: Path) -> bool:
        try:
            resolved = path.resolve()
            resolved.relative_to(self.data_dir)
            return True
        except ValueError:
            return False

    def _summary(self, rec: SlideRecord) -> SlideSummary:
        status = SlideStatus.READY if rec.abs_path.exists() else SlideStatus.MISSING
        return SlideSummary(
            slide_id=rec.slide_id,
            display_name=rec.display_name,
            file_size_bytes=rec.file_size_bytes,
            status=status,
            cohort_partition=self.cohort_partition(rec.slide_id),
            can_delete=self.can_delete(rec),
        )

    def cohort_partition(self, slide_id: str) -> Literal["development"] | None:
        """``development`` for a slide the models were trained on (20E-01 U5), else None."""
        return "development" if slide_id in _dev_cohort_slide_ids(self.data_dir) else None


class _SkipFile(Exception):
    """Internal control-flow signal for files that must be skipped."""


#: {str(data_dir): (manifest mtime_ns or None, slide ids)}: the development selection manifest
#: changes only when curators replace it, so one cached set per data directory is enough.
_DEV_COHORT_CACHE: dict[str, tuple[int | None, frozenset[str]]] = {}


def _dev_cohort_slide_ids(data_dir: Path) -> frozenset[str]:
    """Slide ids of the TCGA development selection (20E-01 U5).

    The manifest ``tcga_nsclc/manifest/selection_v1.csv`` lists the development slides by GDC file id
    and file name; each row is mapped with the existing helpers (``slide_ref_for`` builds the cohort
    tree path, ``compute_slide_id`` the opaque id), so the set needs no GDC id, barcode or file name
    downstream. ``frozenset()`` when the manifest is missing or unreadable — listing never fails and
    nothing identifying is logged.
    """
    from wsi_ai.datasets.tcga_nsclc import slide_ref_for

    key = str(data_dir)
    manifest = data_dir / "tcga_nsclc" / "manifest" / "selection_v1.csv"
    try:
        mtime: int | None = manifest.stat().st_mtime_ns
    except OSError:
        mtime = None
    cached = _DEV_COHORT_CACHE.get(key)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    ids: set[str] = set()
    if mtime is not None:
        try:
            with manifest.open(newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    file_id = row.get("gdc_file_id")
                    file_name = row.get("file_name")
                    if not file_id or not file_name:
                        continue
                    try:
                        ids.add(compute_slide_id(slide_ref_for(file_id, file_name)))
                    except Exception:  # noqa: BLE001 - a bad manifest row never breaks the slide list
                        continue
        except (OSError, csv.Error, UnicodeDecodeError):
            ids = set()
    out = frozenset(ids)
    _DEV_COHORT_CACHE[key] = (mtime, out)
    return out
