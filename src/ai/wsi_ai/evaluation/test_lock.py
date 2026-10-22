"""Content-keyed held-out test lock (D-39, EVL-02; R-10, R-41, XR-01).

One counter exists per (task, test-set membership). The lock file is
``<eval_locks_dir()>/<task_id>/<test_set_sha256>.json`` where ``test_set_sha256`` is the
cv-split ``test.slide_ids_sha256``: it changes only when the test membership changes, never
with the split-file sha, fold layout, seeds or serialisation (the file sha is provenance only).

The lock is advisory: it records and gates honest access, it is not a tamper-proof boundary.

Standard library plus ``wsi_ai.runtime`` / ``wsi_ai.tasks.task_config`` /
``wsi_ai.evaluation.run_manifest`` only; importing it must not pull in numpy or torch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS, git_state
from wsi_ai.runtime.filelock import FileLock
from wsi_ai.runtime.paths import (
    assert_no_absolute_paths,
    assert_run_dir_allowed,
    eval_locks_dir,
    relative_to_repo,
)
from wsi_ai.tasks.task_config import TASK_ID_PATTERN

TEST_LOCK_SCHEMA = "test-lock/1.0"
TEST_ACCESS_SCHEMA = "test-access/1.0"
CV_SPLIT_SCHEMA = "cv-split/1.0"
MIN_REASON_CHARS = 10
LOCK_TIMEOUT_S = 30

_SHA_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class TestAccessRefused(RuntimeError):
    """A held-out access was refused; the refusal is already logged in the lock file."""

    __test__ = False
    error_code = "test_access_refused"

    def __init__(self, message: str, *, reason_code: str, access_count: int) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.access_count = access_count


@dataclass(frozen=True)
class TestAccessGrant:
    __test__ = False

    task_id: str
    test_set_sha256: str
    access_index: int
    test_access_count: int
    subject_sha256: str
    is_new: bool
    acquired_at: str
    reason: str | None
    lock_file_rel: str
    lock_file_sha256_after: str


def canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def subject_sha256(subject: Mapping) -> str:
    """Phase 16 D-06 subject hash: sha256 of the canonical JSON of the subject."""
    return hashlib.sha256(canonical_json(subject).encode("utf-8")).hexdigest()


def _test_set_sha256(slide_ids) -> str:
    """Stdlib copy of ``CrossValidationSplit.test_set_sha256`` (sha256 of newline-joined sorted ids)."""
    return hashlib.sha256("\n".join(sorted(slide_ids)).encode("utf-8")).hexdigest()


def access_count_line(count: int) -> str:
    return f"Held-out test accessed {count} time(s)"


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _valid_reason(reason: str | None) -> bool:
    return len("".join((reason or "").split())) >= MIN_REASON_CHARS


class TestLock:
    __test__ = False

    def __init__(self, task_id: str, test_set_sha256: str, *, root: Path | None = None) -> None:
        if not isinstance(task_id, str) or not TASK_ID_PATTERN.fullmatch(task_id):
            raise ValueError("task_id does not match the task id pattern.")
        if not isinstance(test_set_sha256, str) or not _SHA_PATTERN.fullmatch(test_set_sha256):
            raise ValueError("test_set_sha256 must be 64 lowercase hex characters.")
        self.task_id = task_id
        self.test_set_sha256 = test_set_sha256
        base = Path(root) if root is not None else eval_locks_dir()
        self.path = base / task_id / f"{test_set_sha256}.json"

    @classmethod
    def from_cv_split_dict(cls, cv_split: Mapping, *, root: Path | None = None) -> TestLock:
        if not isinstance(cv_split, Mapping) or cv_split.get("schema") != CV_SPLIT_SCHEMA:
            raise ValueError(f"cv_split schema must be '{CV_SPLIT_SCHEMA}'.")
        test = cv_split.get("test")
        if not isinstance(test, Mapping):
            raise ValueError("cv_split has no 'test' block.")  # noqa: TRY004 - contract is ValueError
        slide_ids = test.get("slide_ids")
        recorded = test.get("slide_ids_sha256")
        if not isinstance(slide_ids, list) or not slide_ids:
            raise ValueError("cv_split test.slide_ids must be a non-empty list.")
        if _test_set_sha256(slide_ids) != recorded:
            raise ValueError("cv_split test.slide_ids_sha256 does not match test.slide_ids.")
        return cls(cv_split.get("task_id"), recorded, root=root)

    # ---------------------------------------------------------------- reads
    def _read(self) -> dict | None:
        if not self.path.is_file():
            return None
        return json.loads(self.path.read_text(encoding="utf-8"))

    def access_count(self) -> int:
        doc = self._read()
        return int(doc["access_count"]) if doc else 0

    def accesses(self) -> list[dict]:
        doc = self._read()
        return list(doc["accesses"]) if doc else []

    # ---------------------------------------------------------------- write
    def _write(self, doc: dict) -> str:
        data = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode("utf-8")
        tmp = self.path.with_name(self.path.name + f".tmp{os.getpid()}")
        tmp.write_bytes(data)
        os.replace(tmp, self.path)
        return hashlib.sha256(data).hexdigest()

    def _grant(self, doc: dict, access: dict, *, is_new: bool, sha_after: str) -> TestAccessGrant:
        return TestAccessGrant(
            task_id=self.task_id,
            test_set_sha256=self.test_set_sha256,
            access_index=int(access["access_index"]),
            test_access_count=int(doc["access_count"]),
            subject_sha256=access["subject_sha256"],
            is_new=is_new,
            acquired_at=_now_iso(),
            reason=access.get("reason"),
            lock_file_rel=relative_to_repo(self.path),
            lock_file_sha256_after=sha_after,
        )

    def acquire(
        self,
        subject: Mapping,
        *,
        subject_kind: str,
        run_id: str,
        honesty_level: str,
        protocol_sha256: str | None = None,
        new_access: bool = False,
        reason: str | None = None,
        confirm_first_access: bool = False,
    ) -> TestAccessGrant:
        if honesty_level not in HONESTY_LEVELS:
            raise ValueError(f"honesty_level must be one of {HONESTY_LEVELS}.")
        sub_sha = subject_sha256(subject)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(self.path.with_name(self.path.name + ".lock"))
        lock.acquire(timeout_s=LOCK_TIMEOUT_S)
        try:
            doc = self._read() or {
                "schema": TEST_LOCK_SCHEMA,
                "task_id": self.task_id,
                "test_set_sha256": self.test_set_sha256,
                "created_at": _now_iso(),
                "access_count": 0,
                "accesses": [],
                "refusals": [],
            }
            now = _now_iso()
            count = int(doc["access_count"])

            for access in doc["accesses"]:  # rule 1: same subject is the same access
                if access["subject_sha256"] == sub_sha:
                    access["evaluations"].append({"run_id": run_id, "at": now})
                    sha_after = self._write(doc)
                    return self._grant(doc, access, is_new=False, sha_after=sha_after)

            refusal: str | None = None
            if count == 0:  # rule 2
                if honesty_level == "TRAINED-ON-REAL" and not (
                    confirm_first_access or (new_access and _valid_reason(reason))
                ):
                    refusal = "first_access_requires_confirmation"
            elif not new_access:  # rule 3
                refusal = "new_test_access_requires_reason"
            elif not _valid_reason(reason):
                refusal = "reason_too_short"
            if refusal is not None:
                doc["refusals"].append(
                    {"at": now, "run_id": run_id, "reason_code": refusal, "subject_sha256": sub_sha}
                )
                self._write(doc)
                raise TestAccessRefused(
                    f"Held-out test access refused ({refusal}); access count is {count}.",
                    reason_code=refusal,
                    access_count=count,
                )

            access = {
                "access_index": count + 1,
                "subject_kind": subject_kind,
                "subject_sha256": sub_sha,
                "subject": dict(subject),
                "protocol_sha256": protocol_sha256,
                "honesty_level": honesty_level,
                "reason": reason,
                "new_access_flag": bool(new_access),
                "first_run_id": run_id,
                "at": now,
                "git_commit": git_state().get("commit"),
                "evaluations": [{"run_id": run_id, "at": now}],
            }
            doc["accesses"].append(access)
            doc["access_count"] = count + 1
            sha_after = self._write(doc)
            return self._grant(doc, access, is_new=True, sha_after=sha_after)
        finally:
            lock.release()


def _validated_access_relpath(relpath: str) -> PurePosixPath:
    """Return *relpath* as a confined ``test/**.json`` path or raise ``ValueError`` (T-16-14)."""
    if not isinstance(relpath, str) or not relpath or "\\" in relpath:
        raise ValueError("relpath must be a non-empty POSIX path string")
    rel = PurePosixPath(relpath)
    if rel.is_absolute() or rel.anchor:
        raise ValueError("relpath must be relative")
    if ".." in rel.parts:
        raise ValueError("relpath must not contain '..' segments")
    if len(rel.parts) < 2 or rel.parts[0] != "test":
        raise ValueError("relpath must lie under 'test/'")
    if rel.suffix != ".json":
        raise ValueError("relpath must end in '.json'")
    return rel


def write_test_access_record(
    run_dir: Path, grant: TestAccessGrant, *, relpath: str = "test/test_access.json"
) -> Path:
    """Write ``<run_dir>/<relpath>`` (``test-access/1.0``); the default is ``test/test_access.json``.

    *relpath* (16-07, D-07 amendment 2026-10-19) lets rerun and attention records live at
    ``test/rerun_<n>/test_access.json`` and ``test/attention_access.json``. It must be a relative
    POSIX path under ``test/`` without ``..`` segments, ending in ``.json``; anything else raises
    ``ValueError`` before a directory is created. This stays the only access-record writer.

    The record of an access is evidence and is never replaced: when *relpath* already holds the record of the same
    ``access_index`` and ``subject_sha256`` (a restart after an incomplete publish), the original record is kept and the new
    grant is appended to its ``evaluations`` list (``acquired_at``, ``is_new``, ``lock_file_sha256_after``). The file is
    written through a temporary file and ``os.replace``, so a crash leaves the old record or the new one, never a truncated file.
    """
    rel = _validated_access_relpath(relpath)
    record = {"schema": TEST_ACCESS_SCHEMA, **asdict(grant)}
    assert_no_absolute_paths(record, where="test_access.json")
    root = assert_run_dir_allowed(Path(run_dir))
    test_dir = (root / "test").resolve()
    out = (root / Path(*rel.parts)).resolve()
    if not out.is_relative_to(test_dir) or out == test_dir:
        raise ValueError("relpath must stay inside <run_dir>/test")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = None
    if (
        isinstance(existing, dict)
        and existing.get("schema") == TEST_ACCESS_SCHEMA
        and existing.get("access_index") == record["access_index"]
        and existing.get("subject_sha256") == record["subject_sha256"]
    ):
        evaluations = list(existing.get("evaluations") or [])
        evaluations.append({
            "acquired_at": record["acquired_at"], "is_new": record["is_new"],
            "lock_file_sha256_after": record["lock_file_sha256_after"],
        })
        record = {**existing, "evaluations": evaluations}
    tmp = out.with_name(out.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def recorded_access_count(manifest: Mapping) -> int | None:
    """The access count the LOCK records for the test of a held-out run manifest (read only), or ``None`` when unknown.

    A run manifest carries the count of the moment its last stage ran, so after a counted second access in another run
    directory it is stale. The card and report writers take the larger of the two, so a label can never say fewer
    accesses than the lock holds (16-REVIEW WR-01). The lock is located by the manifest's ``test_lock`` block
    (``task_id`` and ``test_set_sha256``); nothing is created and no lock is taken.
    """
    block = manifest.get("test_lock") if isinstance(manifest, Mapping) else None
    if not isinstance(block, Mapping):
        return None
    try:
        return TestLock(block.get("task_id"), block.get("test_set_sha256")).access_count()
    except (ValueError, OSError, KeyError, TypeError):  # ValueError covers PathConfigError and bad JSON
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wsi_ai.evaluation.test_lock")
    sub = parser.add_subparsers(dest="command", required=True)
    status = sub.add_parser("status", help="print the access count (read-only)")
    status.add_argument("--task-id")
    status.add_argument("--test-set-sha256")
    status.add_argument("--cv-split", type=Path)
    status.add_argument("--root", type=Path)
    args = parser.parse_args(argv)
    by_key = args.task_id is not None or args.test_set_sha256 is not None
    if by_key == (args.cv_split is not None):
        parser.error("give either --task-id with --test-set-sha256, or --cv-split")
    try:
        if args.cv_split is not None:
            lock = TestLock.from_cv_split_dict(
                json.loads(args.cv_split.read_text(encoding="utf-8")), root=args.root
            )
        else:
            if args.task_id is None or args.test_set_sha256 is None:
                parser.error("--task-id and --test-set-sha256 are required together")
            lock = TestLock(args.task_id, args.test_set_sha256, root=args.root)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "task_id": lock.task_id,
                "test_set_sha256": lock.test_set_sha256,
                "lock_file_rel": relative_to_repo(lock.path),
                "access_count": lock.access_count(),
            },
            sort_keys=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
