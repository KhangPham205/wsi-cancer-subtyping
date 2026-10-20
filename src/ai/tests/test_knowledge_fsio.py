"""Atomic writes and root confinement for knowledge files (_fsio)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from wsi_ai.knowledge import _fsio
from wsi_ai.knowledge._fsio import atomic_write_bytes, ensure_within
from wsi_ai.knowledge.errors import ConfigError


def test_atomic_write_bytes_replaces_and_fsyncs(tmp_path, monkeypatch):
    target = tmp_path / "sub" / "sources.lock.yaml"
    synced: list[int] = []
    real_fsync = os.fsync
    monkeypatch.setattr(_fsio.os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])

    atomic_write_bytes(target, b"first\n")
    assert target.read_bytes() == b"first\n"
    assert len(synced) >= 1
    atomic_write_bytes(target, b"second\n")
    assert target.read_bytes() == b"second\n"
    assert sorted(p.name for p in target.parent.iterdir()) == ["sources.lock.yaml"]


def test_atomic_write_bytes_failure_keeps_previous(tmp_path, monkeypatch):
    target = tmp_path / "f.json"
    atomic_write_bytes(target, b"old")

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(_fsio.os, "replace", boom)
    with pytest.raises(OSError):
        atomic_write_bytes(target, b"new")
    assert target.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["f.json"]


def _assert_unsafe(root: Path, target: Path) -> None:
    with pytest.raises(ConfigError) as excinfo:
        ensure_within(root, target)
    assert excinfo.value.reason == "unsafe_path"
    message = str(excinfo.value)
    assert str(root) not in message and str(target) not in message
    assert target.name not in message


def test_ensure_within_accepts_inside(tmp_path):
    root = tmp_path / "root"
    (root / "a").mkdir(parents=True)
    assert ensure_within(root, root / "a" / "new.txt") == (root / "a" / "new.txt").resolve()
    assert ensure_within(root, root) == root.resolve()


def test_ensure_within_refuses_dotdot_symlink_escape(tmp_path):
    root = tmp_path / "root"
    (root / "a").mkdir(parents=True)
    outside = tmp_path / "outside-secret"
    outside.mkdir()

    _assert_unsafe(root, outside / "x.txt")
    _assert_unsafe(root, root / ".." / "outside-secret" / "x.txt")
    _assert_unsafe(root, root / "a" / ".." / "a" / "x.txt")
    _assert_unsafe(root, Path("relative-secret") / "x.txt")

    link = root / "link-secret"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this host")
    _assert_unsafe(root, link / "x.txt")
    inner = root / "inner-link"
    inner.symlink_to(root / "a", target_is_directory=True)
    _assert_unsafe(root, inner / "x.txt")
    dangling = root / "dangling-secret"
    dangling.symlink_to(tmp_path / "missing")
    _assert_unsafe(root, dangling)
