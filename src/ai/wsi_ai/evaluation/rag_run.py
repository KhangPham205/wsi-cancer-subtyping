"""Phase 17 run plumbing: run directory, manifest and resumable JSONL (17-08; D-07, D-52, F-02).

Torch-free: the standard library plus ``wsi_ai.evaluation.{rag_config, run_manifest, records}`` and
``wsi_ai.runtime.paths``. Later sections of this module (protocol gate, fingerprints, joint-subject test access, pass
wrapper) are added by the next tasks of the same plan.

* **Run directory (D-07).** ``RagEvalRun.create(kind, ...)`` makes ``<YYYYMMDD-HHMM>_ragdev_<cfgsha8>/`` (development) or
  ``<YYYYMMDD-HHMM>_rag_<cfgsha8>/`` (test campaign) as a direct child of ``experiments_runs_dir()``, through
  ``assert_run_dir_allowed``. ``cfgsha8`` is the first eight hex characters of the sha256 of the canonical JSON of the
  parsed ``eval_rag_v1.yaml``.
* **Manifest (D-07, F-02).** ``write_manifest`` goes through the Phase 5 ``write_run_manifest(kind='ragdev'|'rag',
  extra=...)``. ``resolved_paths`` are repo-relative labels (a path inside the system temp dir is labelled
  ``tmp:<name>``), because the Phase 5 writer rejects absolute strings; absolute paths go only to stdout and the
  git-ignored ``preflight.json``.
* **Resumable JSONL (D-07).** ``JsonlTable`` appends one line per row, flushed and fsync'd; on resume a row whose key
  ``(item_id, condition, lang, fingerprint)`` already exists is skipped. One writer per file: the table does no locking.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import (  # noqa: F401 - re-exported: rag_run.EvalError is rag_config.EvalError
    EXIT_BY_CODE,
    EvalError,
    LoadedConfig,
    ResolvedPaths,
)
from wsi_ai.evaluation.run_manifest import make_run_id, write_run_manifest
from wsi_ai.runtime import paths as rt_paths

RUN_KINDS = ("ragdev", "rag")
_RUN_NAME_PATTERN = re.compile(r"^(\d{8}-\d{4})_(ragdev|rag)_([0-9a-f]{8})$")
DEFAULT_KEY_FIELDS = ("item_id", "condition", "lang", "fingerprint")


# --------------------------------------------------------------------------- run directory
@dataclass(frozen=True)
class RagEvalRun:
    """One evaluation run directory. ``loaded`` and ``resolved`` are ``None`` for a run reopened by reference."""

    kind: str
    run_id: str
    run_dir: Path
    cfgsha8: str
    loaded: LoadedConfig | None = None
    resolved: ResolvedPaths | None = None

    @classmethod
    def create(
        cls,
        kind: str,
        *,
        loaded: LoadedConfig,
        resolved: ResolvedPaths,
        now: datetime | None = None,
    ) -> RagEvalRun:
        """Create ``<runs_dir>/<YYYYMMDD-HHMM>_<kind>_<cfgsha8>/`` (D-07); the directory must not exist yet."""
        if kind not in RUN_KINDS:
            raise ValueError(f"kind must be one of {list(RUN_KINDS)}")
        run_id = make_run_id(kind, loaded.sha256, now=now)
        try:
            run_dir = rt_paths.assert_run_dir_allowed(Path(resolved.runs_dir) / run_id)
        except rt_paths.PathConfigError as exc:
            raise EvalError("path_outside_repo", "the run directory must lie inside the experiments runs directory") from exc
        try:
            run_dir.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise EvalError("internal", f"the run directory {run_id} already exists; resume it with --run") from exc
        return cls(kind=kind, run_id=run_id, run_dir=run_dir, cfgsha8=loaded.cfgsha8, loaded=loaded, resolved=resolved)

    @classmethod
    def open(cls, ref: str | Path) -> RagEvalRun:
        """Reopen an existing run directory by id or path (a direct child of the runs dir; D-11 ``--run``)."""
        try:
            run_dir = rt_paths.resolve_run_dir(ref, must_exist=True)
        except rt_paths.PathConfigError as exc:
            raise EvalError("path_outside_repo", "the run directory must be an existing direct child of the runs directory") from exc
        match = _RUN_NAME_PATTERN.fullmatch(run_dir.name)
        if match is None:
            raise EvalError("path_outside_repo", "the directory name is not a Phase 17 run id (<stamp>_<ragdev|rag>_<cfgsha8>)")
        return cls(kind=match.group(2), run_id=run_dir.name, run_dir=run_dir, cfgsha8=match.group(3))

    def write_manifest(
        self,
        *,
        honesty_level: str,
        data: Mapping | None = None,
        extra: Mapping | None = None,
        models: Sequence = (),
        encoders: Sequence = (),
        gpu_lease: object = None,
        test_access: Mapping | None = None,
        deviations: Sequence = (),
        status: str = "completed",
    ) -> Path:
        """Write ``run_manifest.json`` through the Phase 5 writer with repo-relative ``resolved_paths`` labels (F-02).

        ``extra`` carries the Phase 17 fields (``rcfg``, ``gcfg``, ``scfg``, the sha256 values, index ids, ...); it may not
        redefine ``resolved_paths`` or ``cfgsha8`` and, like every manifest, may not hold an absolute path.
        """
        if self.loaded is None or self.resolved is None:
            raise EvalError("internal", "a reopened run has no config; create the run with RagEvalRun.create to write its manifest")
        reserved = {"resolved_paths", "cfgsha8"} & set(extra or {})
        if reserved:
            raise ValueError("extra may not redefine " + ", ".join(sorted(reserved)))
        cfg = self.loaded.cfg
        payload_extra: dict[str, Any] = {"cfgsha8": self.cfgsha8, "resolved_paths": self.resolved.labels()}
        payload_extra.update(extra or {})
        base_data: dict[str, Any] = {"task_id": cfg.task_id}
        base_data.update(data or {})
        return write_run_manifest(
            self.run_dir,
            run_id=self.run_id,
            kind=self.kind,
            honesty_level=honesty_level,
            config_path=self.loaded.path,
            config_sha256=self.loaded.sha256,
            data=base_data,
            seeds=cfg.seeds.model_dump(mode="json"),
            models=models,
            encoders=encoders,
            gpu_lease=gpu_lease,
            test_access=test_access,
            deviations=deviations,
            extra=payload_extra,
            status=status,
        )


# --------------------------------------------------------------------------- resumable JSONL
def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:  # pragma: no cover - platforms without directory fds
        return
    try:
        os.fsync(fd)
    except OSError:  # pragma: no cover
        pass
    finally:
        os.close(fd)


class JsonlTable:
    """Append-only JSON Lines table with a resume key (D-07).

    Every :meth:`append` writes one complete line, flushes and ``os.fsync``s it, then remembers its key; appending a row whose
    key (``key_fields`` read from the row) is already present is skipped and returns ``False``. Opening an existing file
    rebuilds the key set. A torn last line left by a crash (no trailing newline and not valid JSON) is dropped; a corrupt
    line elsewhere raises ``ValueError`` naming the line number, never its content.
    """

    def __init__(self, path: Path | str, key_fields: Sequence[str] = DEFAULT_KEY_FIELDS) -> None:
        if not key_fields:
            raise ValueError("key_fields must not be empty")
        self.path = Path(path)
        self.key_fields = tuple(key_fields)
        self._keys: set[tuple] = set()
        self._count = 0
        if self.path.exists():
            self._recover_and_index()

    # ------------------------------------------------------------------ keys
    def _key_of(self, row: Mapping[str, Any]) -> tuple:
        try:
            return tuple(row[name] for name in self.key_fields)
        except KeyError as exc:
            raise ValueError(f"row is missing the key field {exc.args[0]!r}") from None

    def _recover_and_index(self) -> None:
        raw = self.path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            cut = raw.rfind(b"\n") + 1
            tail = raw[cut:]
            try:
                json.loads(tail.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                with self.path.open("r+b") as handle:  # drop the torn row; its key was never recorded as done
                    handle.truncate(cut)
                    handle.flush()
                    os.fsync(handle.fileno())
                raw = raw[:cut]
            else:
                with self.path.open("ab") as handle:  # a complete row that only lost its newline
                    handle.write(b"\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                raw += b"\n"
        for number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                raise ValueError(f"line {number} of the JSONL table is not valid JSON") from None
            if not isinstance(row, dict):
                raise ValueError(f"line {number} of the JSONL table is not an object")  # noqa: TRY004 - contract is ValueError
            self._keys.add(self._key_of(row))
            self._count += 1

    # ------------------------------------------------------------------ api
    def has(self, row_or_key: Mapping[str, Any] | tuple) -> bool:
        key = self._key_of(row_or_key) if isinstance(row_or_key, Mapping) else tuple(row_or_key)
        return key in self._keys

    def __contains__(self, row_or_key: object) -> bool:
        if isinstance(row_or_key, (Mapping, tuple)):
            return self.has(row_or_key)
        return False

    def __len__(self) -> int:
        return self._count

    def append(self, row: Mapping[str, Any]) -> bool:
        """Append *row* unless its key exists; returns ``True`` when written, ``False`` when skipped (resume)."""
        key = self._key_of(row)
        if key in self._keys:
            return False
        line = json.dumps(dict(row), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        existed = self.path.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as handle:
            handle.write(line.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if not existed:
            _fsync_dir(self.path.parent)
        self._keys.add(key)
        self._count += 1
        return True

    def rows(self) -> Iterator[dict]:
        """Yield every stored row in file order."""
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    yield json.loads(line)
