"""Bounded, thread-safe lifecycle for opened OpenSlide handles.

A single ``SlideManager`` owns a least-recently-used cache of opened slides
(an ``OpenSlide`` plus its ``DeepZoomGenerator``). Handles are opened lazily,
reused across requests, and evicted under a configurable capacity.

Concurrency model
-----------------
* A manager-level lock guards only the cache dict and ``in_use`` counters
  (brief critical sections).
* Each opened slide has its own lock. OpenSlide handles are not assumed
  thread-safe, so a per-slide lock serializes native calls on that slide while
  *different* slides can be served in parallel.
* Eviction never closes a handle with ``in_use > 0``; if every entry is busy
  when capacity is reached, the cache is allowed to grow temporarily.
* File-content changes are detected by ``FileVersion`` (size + mtime + inode);
  a changed slide is reopened and its old handle closed.
* Explainability reads (overview thumbnails, patch images) use their own handle and lock per slide
  (:meth:`SlideManager.lease_reader`, gap closure 10-33): a slide's tile lock is never held by them, so a cold
  explainability read cannot delay tile serving. Reader handles come from a small bounded pool guarded by a
  separate lock and are opened without the shared ``OpenSlideCache``. A reader handle whose file changed while it
  was leased is retired (detached from the pool) and closed by its last release, never mid-read.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass

import openslide
from openslide import OpenSlide

from app.errors import SlideCorruptedError, SlideUnsupportedError
from app.schemas.slides import SlideMetadata
from app.services.slide_registry import FileVersion, SlideRecord, SlideRegistry
from app.services.tile_service import TileService

logger = logging.getLogger(__name__)

# OpenSlide property name constants (with fallbacks for older bindings).
_MPP_X = getattr(openslide, "PROPERTY_NAME_MPP_X", "openslide.mpp-x")
_MPP_Y = getattr(openslide, "PROPERTY_NAME_MPP_Y", "openslide.mpp-y")
_OBJ_POWER = getattr(openslide, "PROPERTY_NAME_OBJECTIVE_POWER", "openslide.objective-power")
_VENDOR = getattr(openslide, "PROPERTY_NAME_VENDOR", "openslide.vendor")


def openslide_version() -> str | None:
    try:
        return openslide.__version__
    except Exception:
        return None


@dataclass
class OpenedSlide:
    slide_id: str
    record: SlideRecord
    osr: OpenSlide
    dzg: object  # DeepZoomGenerator
    version: FileVersion
    lock: threading.Lock
    in_use: int = 0


@dataclass
class ReaderSlide:
    """A dedicated OpenSlide handle for explainability reads (no DeepZoomGenerator, own lock)."""

    slide_id: str
    osr: OpenSlide
    version: FileVersion
    lock: threading.Lock
    in_use: int = 0
    #: set when a version change detached this entry from the pool while it was still leased
    retired: bool = False


class SlideManager:
    def __init__(
        self,
        registry: SlideRegistry,
        tile_service: TileService,
        max_open_slides: int = 4,
        openslide_cache_bytes: int = 0,
        max_reader_slides: int = 2,
    ) -> None:
        self.registry = registry
        self.tile_service = tile_service
        self.max_open_slides = max(1, max_open_slides)
        self._cache: OrderedDict[str, OpenedSlide] = OrderedDict()
        self._manager_lock = threading.Lock()
        self.max_reader_slides = max(1, max_reader_slides)
        self._readers: OrderedDict[str, ReaderSlide] = OrderedDict()
        # a second pool lock: opening a reader handle never delays a tile's _acquire under _manager_lock
        self._reader_lock = threading.Lock()
        self._oscache = self._make_oscache(openslide_cache_bytes)

    # --------------------------------------------------------------- public API
    @contextmanager
    def lease(self, slide_id: str):
        """Yield an opened slide for the duration of a request."""
        entry = self._acquire(slide_id)
        try:
            yield entry
        finally:
            self._release(entry)

    @contextmanager
    def lease_reader(self, slide_id: str):
        """Yield a dedicated explainability handle (own lock, not the tile handle's ``entry.lock``)."""
        reader = self._acquire_reader(slide_id)
        try:
            yield reader
        finally:
            self._release_reader(reader)

    def get_metadata(self, slide_id: str) -> SlideMetadata:
        with self.lease(slide_id) as entry:
            with entry.lock:
                return self._extract_metadata(entry)

    def get_dzi(self, slide_id: str) -> tuple[str, FileVersion]:
        with self.lease(slide_id) as entry:
            with entry.lock:
                xml = self.tile_service.dzi_xml(entry.dzg)
        return xml, entry.version

    def get_tile(self, slide_id: str, level: int, column: int, row: int) -> tuple[bytes, FileVersion]:
        with self.lease(slide_id) as entry:
            with entry.lock:
                data = self.tile_service.tile_bytes(entry.dzg, level, column, row)
        return data, entry.version

    def forget(self, slide_id: str) -> None:
        """Drop the handles of a deleted slide. One still in use closes when its last reader lets go of it."""
        with self._manager_lock:
            entry = self._cache.pop(slide_id, None)
            if entry is not None and entry.in_use == 0:
                self._close(entry)
        with self._reader_lock:
            reader = self._readers.pop(slide_id, None)
            if reader is not None:
                if reader.in_use == 0:
                    self._close(reader)
                else:
                    reader.retired = True

    def close_all(self) -> None:
        with self._manager_lock:
            for entry in list(self._cache.values()):
                self._close(entry)
            self._cache.clear()
        with self._reader_lock:
            for reader in list(self._readers.values()):
                self._close(reader)
            self._readers.clear()
        logger.info("Slide manager closed all handles.")

    # --------------------------------------------------------------- internals
    def _make_oscache(self, nbytes: int):
        if nbytes <= 0:
            return None
        cache_cls = getattr(openslide, "OpenSlideCache", None)
        if cache_cls is None:
            logger.info("OpenSlideCache not available in this binding; using default cache.")
            return None
        try:
            return cache_cls(nbytes)
        except Exception:
            logger.warning("OpenSlideCache construction failed; using default cache.", exc_info=True)
            return None

    def _open(self, path, *, shared_cache: bool = True) -> OpenSlide:
        try:
            if shared_cache and self._oscache is not None:
                try:
                    return OpenSlide(str(path), cache=self._oscache)
                except TypeError:
                    return OpenSlide(str(path))
            return OpenSlide(str(path))
        except openslide.OpenSlideError as exc:
            msg = str(exc).lower()
            if "unsupported" in msg:
                raise SlideUnsupportedError("The file is not a supported WSI format.") from exc
            raise SlideCorruptedError("The slide file appears corrupted or unreadable.") from exc
        except OSError as exc:
            raise SlideCorruptedError("The slide file is missing or unreadable.") from exc

    def _acquire(self, slide_id: str) -> OpenedSlide:
        record = self.registry.resolve(slide_id)  # SlideNotFoundError
        version = self.registry.file_version(record.abs_path)
        with self._manager_lock:
            entry = self._cache.get(slide_id)
            if entry is not None and str(entry.version) != str(version):
                self._close(entry)
                self._cache.pop(slide_id, None)
                entry = None
            if entry is None:
                osr = self._open(record.abs_path)  # may raise; no eviction yet
                dzg = self.tile_service.build_dzg(osr)
                entry = OpenedSlide(
                    slide_id=slide_id,
                    record=record,
                    osr=osr,
                    dzg=dzg,
                    version=version,
                    lock=threading.Lock(),
                    in_use=1,
                )
                self._cache[slide_id] = entry
                self._evict()
            else:
                self._cache.move_to_end(slide_id)
                entry.in_use += 1
            return entry

    def _release(self, entry: OpenedSlide) -> None:
        with self._manager_lock:
            entry.in_use -= 1

    def _acquire_reader(self, slide_id: str) -> ReaderSlide:
        record = self.registry.resolve(slide_id)  # SlideNotFoundError
        version = self.registry.file_version(record.abs_path)
        with self._reader_lock:
            entry = self._readers.get(slide_id)
            if entry is not None and str(entry.version) != str(version):
                self._readers.pop(slide_id, None)
                if entry.in_use == 0:
                    self._close(entry)
                else:
                    # another thread may be inside entry.lock reading from it: the last release closes it
                    entry.retired = True
                entry = None
            if entry is None:
                osr = self._open(record.abs_path, shared_cache=False)  # may raise; nothing pooled yet
                entry = ReaderSlide(
                    slide_id=slide_id,
                    osr=osr,
                    version=version,
                    lock=threading.Lock(),
                    in_use=1,
                )
                self._readers[slide_id] = entry
                self._evict_readers()
            else:
                self._readers.move_to_end(slide_id)
                entry.in_use += 1
            return entry

    def _release_reader(self, entry: ReaderSlide) -> None:
        with self._reader_lock:
            entry.in_use -= 1
            if entry.retired and entry.in_use == 0:
                self._close(entry)

    def _evict_readers(self) -> None:
        """Caller holds ``_reader_lock``. Trim idle LRU reader entries to capacity."""
        while len(self._readers) > self.max_reader_slides:
            evicted = False
            for sid, ent in list(self._readers.items()):  # oldest first
                if ent.in_use == 0 and ent.lock.acquire(blocking=False):
                    try:
                        self._close(ent)
                    finally:
                        ent.lock.release()
                    self._readers.pop(sid, None)
                    evicted = True
                    break
            if not evicted:
                logger.debug("Cannot evict readers: all %d entries in use.", len(self._readers))
                break

    def _evict(self) -> None:
        """Caller holds ``_manager_lock``. Trim idle LRU entries to capacity."""
        while len(self._cache) > self.max_open_slides:
            evicted = False
            for sid, ent in list(self._cache.items()):  # oldest first
                if ent.in_use == 0 and ent.lock.acquire(blocking=False):
                    try:
                        self._close(ent)
                    finally:
                        ent.lock.release()
                    self._cache.pop(sid, None)
                    evicted = True
                    break
            if not evicted:
                logger.debug("Cannot evict: all %d entries in use.", len(self._cache))
                break

    def _close(self, entry: OpenedSlide | ReaderSlide) -> None:
        try:
            entry.osr.close()
        except Exception:
            logger.warning("Error closing slide %s.", entry.slide_id, exc_info=True)

    # --------------------------------------------------------------- metadata
    def _extract_metadata(self, entry: OpenedSlide) -> SlideMetadata:
        osr = entry.osr
        rec = entry.record
        width, height = osr.dimensions
        props = osr.properties
        return SlideMetadata(
            slide_id=entry.slide_id,
            display_name=rec.display_name,
            width=width,
            height=height,
            level_count=osr.level_count,
            level_dimensions=[[w, h] for w, h in osr.level_dimensions],
            level_downsamples=[float(d) for d in osr.level_downsamples],
            mpp_x=_parse_float(props.get(_MPP_X)),
            mpp_y=_parse_float(props.get(_MPP_Y)),
            objective_power=_parse_float(props.get(_OBJ_POWER)),
            vendor=props.get(_VENDOR),
            file_size_bytes=rec.file_size_bytes,
            dzi_url=f"/api/slides/{entry.slide_id}/slide.dzi",
            cohort_partition=self.registry.cohort_partition(entry.slide_id),
        )


def _parse_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
