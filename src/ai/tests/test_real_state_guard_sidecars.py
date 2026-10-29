"""The R-40 real-assistant-state guard (13-01) ignores SQLite sidecars, like the 14-01 jobs guard (18-30).

On a host whose real ``data/assistant/*.sqlite3`` files are in WAL mode (after one real app run), a read-only open
creates, rewrites or (when a leaked connection is garbage-collected) deletes ``-wal`` and ``-shm``, so the sidecars'
presence and mtimes are noise.  The guard must still see a change of the owning database file.  Commit ``1ee4d4e`` made the
same change for the 14-01 jobs guard and missed this one.
"""

from __future__ import annotations

import os
from pathlib import Path

import conftest as guard
import pytest


def _write(path: Path, data: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.fixture
def real_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(guard, "REPO_ROOT", tmp_path)
    _write(tmp_path / "data" / "assistant" / "assistant.sqlite3", b"main")
    return tmp_path / "data" / "assistant"


def test_snapshot_ignores_sqlite_sidecars(real_root: Path) -> None:
    before = guard._assistant_state_snapshot()
    _write(real_root / "assistant.sqlite3-wal", b"")
    _write(real_root / "assistant.sqlite3-shm", b"s" * 32)
    _write(real_root / "assistant.sqlite3-journal", b"j")
    os.utime(real_root / "assistant.sqlite3-shm", ns=(1, 2))
    assert guard._assistant_state_snapshot() == before
    (real_root / "assistant.sqlite3-wal").unlink()
    (real_root / "assistant.sqlite3-shm").unlink()
    assert guard._assistant_state_snapshot() == before


def test_snapshot_still_sees_a_change_of_the_database_file(real_root: Path) -> None:
    before = guard._assistant_state_snapshot()
    assert set(before) == {"data/assistant/assistant.sqlite3"}
    _write(real_root / "assistant.sqlite3", b"changed by a test")
    assert guard._assistant_state_snapshot() != before
    _write(real_root / "audit.sqlite3", b"new")
    assert "data/assistant/audit.sqlite3" in guard._assistant_state_snapshot()
