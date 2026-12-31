"""Slides added and removed from the browser (Phase 23).

Uploads live in ``<data_dir>/uploads/`` and nowhere else, and only a file directly in that folder can be deleted. Slides
placed in the data directory by hand (the study cohort included) can therefore never be removed through the API.

* A file is written under a hidden ``.part`` name, which the registry does not list, opened with OpenSlide, and only then
  renamed into place. A dropped connection or an unreadable file leaves nothing behind.
* A delete first renames the slide out of the list, so no new job can start on it, then removes everything derived from
  it, and the file last. A crash in between is finished at the next start (:meth:`UploadService.recover`).
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import unicodedata
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import openslide
from starlette.concurrency import run_in_threadpool
from wsi_ai.slide_identity import SLIDE_ID_PATTERN, compute_slide_id
from wsi_ai.workers.assistant_store import AssistantStore

from app.errors import (
    InsufficientStorageError,
    InvalidUploadNameError,
    SlideBusyError,
    SlideCorruptedError,
    SlideExistsError,
    SlideNotDeletableError,
    SlideUnsupportedError,
    UploadIncompleteError,
    UploadTooLargeError,
)
from app.schemas.slides import SlideSummary
from app.services.job_service import JobService
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SUPPORTED_EXTENSIONS, UPLOADS_DIRNAME, SlideRegistry
from app.services.tissue_service import TissueService

logger = logging.getLogger(__name__)

#: Free space that must remain after an upload: features and results need room too.
FREE_SPACE_RESERVE_BYTES = 1024**3
#: Bytes collected before each write, so a large upload is not one thread hop per network chunk.
_WRITE_BUFFER_BYTES = 4 * 1024 * 1024
_MAX_NAME_BYTES = 200
_PART_PREFIX = ".upload-"
_TRASH_PREFIX = ".deleting-"
_FORBIDDEN_CHARS = re.compile(r'[<>:"|?*]')


def stored_name(filename: str) -> str:
    """The safe file name an uploaded *filename* is stored under: its last path part, without control characters."""
    name = unicodedata.normalize("NFC", filename).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = _FORBIDDEN_CHARS.sub("_", name).strip().lstrip(".").strip()
    suffix = Path(name).suffix
    if not name or not Path(name).stem.strip():
        raise InvalidUploadNameError("The file needs a name.")
    if suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise SlideUnsupportedError("Only .svs, .tif and .tiff files can be uploaded.")
    if len(name.encode("utf-8")) > _MAX_NAME_BYTES:
        raise InvalidUploadNameError("The file name is too long.")
    return name


class UploadService:
    def __init__(
        self,
        registry: SlideRegistry,
        manager: SlideManager,
        tissue: TissueService,
        jobs: JobService,
        assistant_store: AssistantStore,
        processed_dir: Path,
        *,
        max_upload_bytes: int,
    ) -> None:
        self.registry = registry
        self.manager = manager
        self.tissue = tissue
        self.jobs = jobs
        self.assistant_store = assistant_store
        self.processed_dir = processed_dir
        self.max_upload_bytes = max_upload_bytes
        self.uploads_dir = registry.data_dir / UPLOADS_DIRNAME
        self._lock = threading.Lock()  # publish and delete: one change of the uploads folder at a time

    # ------------------------------------------------------------------ upload
    def check(self, filename: str, size_bytes: int) -> str:
        """The stored name for an upload that may start, or the reason it may not."""
        name = stored_name(filename)
        if size_bytes <= 0:
            raise UploadIncompleteError("The file is empty.")
        if size_bytes > self.max_upload_bytes:
            raise UploadTooLargeError(f"The file is larger than the {self.max_upload_bytes // 1024**2} MB limit.")
        if self._taken(name):
            raise SlideExistsError("A slide with this file name was already uploaded.")
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.uploads_dir).free < size_bytes + FREE_SPACE_RESERVE_BYTES:
            raise InsufficientStorageError("There is not enough free disk space for this file.")
        return name

    async def receive(self, filename: str, size_bytes: int, chunks: AsyncIterator[bytes]) -> SlideSummary:
        """Store the request body as a new slide; nothing is kept unless it is complete and OpenSlide can read it."""
        name = await run_in_threadpool(self.check, filename, size_bytes)
        part = self.uploads_dir / f"{_PART_PREFIX}{uuid.uuid4().hex}.part"
        try:
            received = 0
            buffer = bytearray()
            with open(part, "xb") as handle:
                async for chunk in chunks:
                    received += len(chunk)
                    if received > size_bytes:
                        raise UploadIncompleteError("More data arrived than was announced.")
                    buffer += chunk
                    if len(buffer) >= _WRITE_BUFFER_BYTES:
                        await run_in_threadpool(handle.write, buffer)
                        buffer = bytearray()
                await run_in_threadpool(handle.write, buffer)
            if received != size_bytes:
                raise UploadIncompleteError("The upload stopped before the whole file arrived.")
            await run_in_threadpool(_require_readable, part)
            return await run_in_threadpool(self._publish, part, name)
        finally:
            part.unlink(missing_ok=True)

    def _taken(self, name: str) -> bool:
        """Compared without case, so the folder also works on a file system that ignores it."""
        if not self.uploads_dir.is_dir():
            return False
        return name.casefold() in {p.name.casefold() for p in self.uploads_dir.iterdir()}

    def _publish(self, part: Path, name: str) -> SlideSummary:
        with self._lock:
            if self._taken(name):
                raise SlideExistsError("A slide with this file name was already uploaded.")
            part.rename(self.uploads_dir / name)
        slide_id = compute_slide_id(Path(UPLOADS_DIRNAME) / name)
        self.registry.invalidate()
        logger.info("Uploaded slide %s.", slide_id)  # never the file name: it may identify a patient
        return self.registry.summary(slide_id)

    # ------------------------------------------------------------------ delete
    def delete(self, slide_id: str) -> None:
        """Remove an uploaded slide with its patches, features, results, reports, conversations and jobs."""
        with self._lock:
            record = self.registry.resolve(slide_id)
            if not self.registry.can_delete(record):
                raise SlideNotDeletableError("Only slides uploaded from this page can be deleted.")
            self._require_idle(slide_id)
            trash = self.uploads_dir / f"{_TRASH_PREFIX}{slide_id}"
            record.abs_path.rename(trash)  # not listed any more: a job submitted from here on is refused
            self.registry.invalidate()
            try:
                self._require_idle(slide_id)  # a job accepted between the first check and the rename
            except SlideBusyError:
                trash.rename(record.abs_path)
                self.registry.invalidate()
                raise
            self._purge(slide_id, trash)
        logger.info("Deleted slide %s.", slide_id)

    def _require_idle(self, slide_id: str) -> None:
        if self.jobs.slide_in_use(slide_id):
            raise SlideBusyError("This slide is being processed. Wait for it to finish, or cancel it, then delete.")

    def _purge(self, slide_id: str, trash: Path) -> None:
        self.manager.forget(slide_id)
        self.tissue.clear_slide(slide_id)
        derived = self.processed_dir / slide_id
        if derived.exists():
            shutil.rmtree(derived)
        self.assistant_store.delete_slide(slide_id)
        for job_id in self.jobs.store.delete_slide(slide_id):
            (self.jobs.logs_dir / f"{job_id}.log").unlink(missing_ok=True)
        trash.unlink(missing_ok=True)

    def recover(self) -> None:
        """At start-up: drop unfinished uploads and finish interrupted deletes."""
        if not self.uploads_dir.is_dir():
            return
        for path in self.uploads_dir.iterdir():
            try:
                if path.name.startswith(_PART_PREFIX):
                    path.unlink(missing_ok=True)
                elif path.name.startswith(_TRASH_PREFIX):
                    slide_id = path.name.removeprefix(_TRASH_PREFIX)
                    if SLIDE_ID_PATTERN.fullmatch(slide_id):
                        self._purge(slide_id, path)
            except OSError as exc:  # never stops the app from starting; tried again next time
                logger.warning("Could not clean up the uploads folder (%s).", type(exc).__name__)


def _require_readable(path: Path) -> None:
    """Open the file as the viewer does and read from its first and last level."""
    try:
        with openslide.OpenSlide(str(path)) as slide:
            for level in {0, slide.level_count - 1}:
                width, height = slide.level_dimensions[level]
                scale = slide.level_downsamples[level]
                size = (min(width, 256), min(height, 256))
                corner = (int((width - size[0]) * scale), int((height - size[1]) * scale))
                slide.read_region(corner, level, size)
    except openslide.OpenSlideUnsupportedFormatError as exc:
        raise SlideUnsupportedError("This file is not a slide the viewer can open.") from exc
    except (openslide.OpenSlideError, OSError, ValueError) as exc:
        raise SlideCorruptedError("The file is damaged or incomplete and cannot be read.") from exc
