"""D-16 (H-5): ``python -m wsi_ai.maintenance`` ``prune-tmp`` and ``du``.

Every test builds a synthetic data root under ``tmp_path``; nothing here ever points at the real ``data/``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from wsi_ai import maintenance
from wsi_ai.runtime.filelock import FileLock

AI_ROOT = Path(__file__).resolve().parents[1]
ANCIENT = time.time() - 30 * 24 * 3600

FEAT = "feat_0123456789abcdef"
IDX = "idx_fedcba9876543210"


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    return env


def _age(path: Path, when: float = ANCIENT) -> None:
    """Set *path* and (for a directory) its direct entries to *when*."""
    if path.is_dir() and not path.is_symlink():
        for child in path.iterdir():
            os.utime(child, (when, when), follow_symlinks=False)
    os.utime(path, (when, when), follow_symlinks=False)


def _tmp_dir(parent: Path, name: str, *, age: float | None = ANCIENT) -> Path:
    path = parent / name
    path.mkdir(parents=True)
    (path / "payload.bin").write_bytes(b"x" * 16)
    if age is not None:
        _age(path, age)
    return path


def _tmp_file(parent: Path, name: str, *, age: float | None = ANCIENT) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / name
    path.write_bytes(b"y" * 16)
    if age is not None:
        _age(path, age)
    return path


def _snapshot(root: Path) -> dict[str, bytes | None]:
    """Relpath -> file bytes (None for a directory or symlink) for every entry under *root*."""
    out: dict[str, bytes | None] = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        for name in [*dirs, *files]:
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            out[rel] = path.read_bytes() if path.is_file() and not path.is_symlink() else None
    return out


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.maintenance", *args],
        capture_output=True,
        text=True,
        env=_env(),
        cwd=AI_ROOT,
        check=False,
    )


def test_prune_tmp_dry_run_lists_only_tmp_patterns(tmp_path: Path) -> None:
    """Only the three pattern matches are listed; nothing is removed or created (D-16)."""
    root = tmp_path / "data"
    features = root / "processed" / "slide_0123456789abcdef" / "features"
    wanted = {
        _tmp_dir(features, f".tmp-{FEAT}-0a1b2c3d").relative_to(root).as_posix(),
        _tmp_dir(root / "indexes" / "rag", f".tmp-{IDX}-deadbeef").relative_to(root).as_posix(),
        _tmp_file(root / "processed" / "slide_0123456789abcdef" / "ext_aaaaaaaaaaaaaaaa", ".m.json.tmp-0badf00d")
        .relative_to(root)
        .as_posix(),
    }
    # Look-alikes and live data that must never be listed.
    _tmp_dir(features, FEAT)
    _tmp_dir(root / "processed", "slide_0123456789abcdef_copy")
    _tmp_file(root, ".tmpfoo")
    _tmp_file(root, ".tmp-feat-XYZ12345")  # upper-case hex
    _tmp_file(root, ".tmp-feat-0a1b2c3")  # 7 hex digits
    _tmp_file(root, ".tmp--0a1b2c3d")  # empty id
    _tmp_file(root, "m.json.tmp-0badf00d")  # no leading dot
    _tmp_dir(root / "processed", "slide_5ba9d48a1b38abdf")  # the U-8 leaked slide dir, user data
    before = _snapshot(root)

    result = _run_cli("prune-tmp", "--data-root", str(root))

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "prune-tmp"
    assert payload["apply"] is False
    assert payload["data_root"] == str(root.resolve())
    listed = {c["relpath"] for c in payload["candidates"]}
    assert listed == wanted
    assert {c["action"] for c in payload["candidates"]} == {"remove"}
    assert all(Path(c["path"]).is_absolute() for c in payload["candidates"])
    assert _snapshot(root) == before


def test_prune_tmp_default_min_age_marks_fresh_candidates_young(tmp_path: Path) -> None:
    root = tmp_path / "data"
    _tmp_dir(root, f".tmp-{FEAT}-0a1b2c3d", age=None)  # created just now
    payload = maintenance.prune_tmp(root)
    assert [c["action"] for c in payload["candidates"]] == ["skip_young"]
    assert payload["min_age_hours"] == 24.0


def test_prune_tmp_empty_root_reports_no_candidates(tmp_path: Path) -> None:
    result = _run_cli("prune-tmp", "--data-root", str(tmp_path))
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True and payload["apply"] is False
    assert payload["candidates"] == []


def test_prune_tmp_refuses_relative_missing_or_bad_arguments(tmp_path: Path) -> None:
    relative = _run_cli("prune-tmp", "--data-root", "relative/dir")
    assert relative.returncode == 2
    assert relative.stdout == ""
    assert json.loads(relative.stderr)["error"]["code"] == "usage"
    assert _run_cli("prune-tmp", "--data-root", str(tmp_path / "absent")).returncode == 2
    assert _run_cli("prune-tmp", "--data-root", str(tmp_path), "--min-age-hours", "-1").returncode == 2
    assert _run_cli("prune-tmp", "--data-root", str(tmp_path), "--min-age-hours", "nan").returncode == 2
    assert _run_cli("prune-tmp", "--data-root", str(tmp_path), "--bogus").returncode == 2


def test_maintenance_imports_no_torch() -> None:
    """The module stays stdlib plus ``wsi_ai`` at import time (fresh interpreter)."""
    code = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import wsi_ai.maintenance\n"
        "heavy = [m for m in ('torch', 'numpy', 'h5py', 'timm', 'cv2', 'yaml', 'httpx', 'openslide') if m in sys.modules]\n"
        "assert not heavy, f'heavy imports: {heavy}'\n"
        "new = {m.split('.')[0] for m in set(sys.modules) - before}\n"
        "extra = sorted(n for n in new if n not in sys.stdlib_module_names and n != 'wsi_ai')\n"
        "assert not extra, f'non-stdlib imports: {extra}'\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=_env(), check=False)
    assert result.returncode == 0, result.stderr[-2000:]


def _held(path: Path) -> FileLock:
    lock = FileLock(path)
    assert lock.try_acquire()
    return lock


def _actions(root: Path, **kwargs: float) -> dict[str, str]:
    return {c.relpath: c.action for c in maintenance.prune_candidates(root, **kwargs)}


def test_prune_tmp_skips_young_and_locked(tmp_path: Path) -> None:
    """Only the stale, free candidates are ``remove``; a young or lock-held one is skipped (T-18-05-02)."""
    root = tmp_path / "data"
    features = root / "processed" / "slide_0123456789abcdef" / "features"
    feat_held, feat_free, feat_nolock, feat_young = (f"feat_{n * 16}" for n in "1234")
    _tmp_dir(features, f".tmp-{feat_young}-aaaaaaaa", age=None)  # young
    _tmp_dir(features, f".tmp-{feat_held}-bbbbbbbb")  # stale, lock held
    _tmp_dir(features, f".tmp-{feat_free}-cccccccc")  # stale, lock file exists but free
    _tmp_dir(features, f".tmp-{feat_nolock}-dddddddd")  # stale, no lock file at all
    manifest_tmp = _tmp_file(features / "ext_aaaaaaaaaaaaaaaa", ".m.json.tmp-0badf00d")  # suffix kind: age only
    free_lock = FileLock(features / f".lock-{feat_free}")
    assert free_lock.try_acquire()
    free_lock.release()  # the file persists, nothing holds it
    held = _held(features / f".lock-{feat_held}")
    try:
        before = _snapshot(root)
        actions = _actions(root)
        assert actions == {
            f"processed/slide_0123456789abcdef/features/.tmp-{feat_young}-aaaaaaaa": "skip_young",
            f"processed/slide_0123456789abcdef/features/.tmp-{feat_held}-bbbbbbbb": "skip_locked",
            f"processed/slide_0123456789abcdef/features/.tmp-{feat_free}-cccccccc": "remove",
            f"processed/slide_0123456789abcdef/features/.tmp-{feat_nolock}-dddddddd": "remove",
            manifest_tmp.relative_to(root).as_posix(): "remove",
        }
        assert _snapshot(root) == before  # the probe created no lock file and wrote nothing
        assert not (features / f".lock-{feat_nolock}").exists()
        # a larger --min-age-hours turns every stale candidate young, the lock is then never consulted
        assert set(_actions(root, min_age_hours=24 * 365).values()) == {"skip_young"}
    finally:
        held.release()
    assert _actions(root)[f"processed/slide_0123456789abcdef/features/.tmp-{feat_held}-bbbbbbbb"] == "remove"


def test_prune_tmp_age_follows_newest_entry_inside_a_staging_dir(tmp_path: Path) -> None:
    """A staging dir whose own mtime is old but whose file is being written is still young."""
    root = tmp_path / "data"
    staging = _tmp_dir(root, f".tmp-{FEAT}-0a1b2c3d")
    os.utime(staging, (ANCIENT, ANCIENT))  # old directory mtime
    os.utime(staging / "payload.bin", None)  # a writer touched the file just now
    assert _actions(root) == {f".tmp-{FEAT}-0a1b2c3d": "skip_young"}


def test_prune_tmp_apply_removes_only_candidates(tmp_path: Path) -> None:
    """``--apply`` removes the stale unlocked candidates and leaves every other byte alone."""
    root = tmp_path / "data"
    features = root / "processed" / "slide_0123456789abcdef" / "features"
    gone_dir = _tmp_dir(features, f".tmp-{FEAT}-0a1b2c3d")
    gone_file = _tmp_file(root / "models" / "checkpoints" / "m1", ".checkpoint.json.tmp-0badf00d")
    gone_idx = _tmp_dir(root / "indexes" / "rag", f".tmp-{IDX}-deadbeef")
    _tmp_dir(features, f".tmp-feat_{'5' * 16}-aaaaaaaa", age=None)  # young: kept
    locked_dir = _tmp_dir(features, f".tmp-feat_{'6' * 16}-bbbbbbbb")  # lock held: kept
    _tmp_dir(features, FEAT)  # the published cache
    _tmp_dir(root / "processed", "slide_5ba9d48a1b38abdf")  # U-8 user data
    _tmp_file(root, ".tmpfoo")
    _tmp_file(root, "m.json.tmp-0badf00d")
    _tmp_file(root / "raw" / "slides", "a.svs")
    held = _held(features / f".lock-feat_{'6' * 16}")
    try:
        doomed = {p.relative_to(root).as_posix() for p in (gone_dir, gone_file, gone_idx)}
        before = _snapshot(root)
        dry = _run_cli("prune-tmp", "--data-root", str(root))
        assert dry.returncode == 0, dry.stderr
        assert _snapshot(root) == before  # no --apply: nothing changes
        result = _run_cli("prune-tmp", "--data-root", str(root), "--apply")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["ok"] is True and payload["apply"] is True
        assert set(payload["removed"]) == doomed
        assert payload["failed"] == []
        inside_doomed = tuple(f"{d}/" for d in doomed)
        survivors = {
            rel: data for rel, data in before.items() if rel not in doomed and not rel.startswith(inside_doomed)
        }
        assert _snapshot(root) == survivors  # every non-candidate entry is byte-identical, the candidates are gone
        assert locked_dir.exists()
        assert (features / f".lock-feat_{'6' * 16}").exists()
    finally:
        held.release()


def test_prune_tmp_never_follows_symlinks(tmp_path: Path) -> None:
    """Symlinks are never candidates, never descended and never followed by the removal (T-18-05-01)."""
    outside = tmp_path / "outside"
    outside_dir = outside / "keep_dir"
    outside_dir.mkdir(parents=True)
    (outside_dir / "precious.bin").write_bytes(b"precious")
    outside_file = outside / "precious.txt"
    outside_file.write_bytes(b"precious")
    hidden_tmp = _tmp_dir(outside, f".tmp-{FEAT}-0a1b2c3d")  # a real candidate, but only reachable via a link
    root = tmp_path / "data"
    root.mkdir()
    link_candidate = root / f".tmp-feat_{'7' * 16}-1a2b3c4d"
    link_candidate.symlink_to(outside_dir, target_is_directory=True)  # name matches, but it is a link
    link_suffix = root / ".m.json.tmp-0badf00d"
    link_suffix.symlink_to(outside_file)
    (root / "linked").symlink_to(outside, target_is_directory=True)  # a link to a dir that holds a candidate
    real = _tmp_dir(root, f".tmp-{FEAT}-2a2b2c2d")
    (real / "link_to_file").symlink_to(outside_file)
    (real / "link_to_dir").symlink_to(outside_dir, target_is_directory=True)
    for link in (link_candidate, link_suffix):
        os.utime(link, (ANCIENT, ANCIENT), follow_symlinks=False)
    _age(real)

    assert [c.relpath for c in maintenance.prune_candidates(root)] == [real.name]

    result = _run_cli("prune-tmp", "--data-root", str(root), "--apply")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["removed"] == [real.name]
    assert not real.exists()
    assert link_candidate.is_symlink() and link_suffix.is_symlink() and (root / "linked").is_symlink()
    assert (outside_dir / "precious.bin").read_bytes() == b"precious"
    assert outside_file.read_bytes() == b"precious"
    assert (hidden_tmp / "payload.bin").exists()


def test_prune_tmp_apply_refuses_a_path_that_left_the_data_root(tmp_path: Path) -> None:
    """A candidate whose parent chain turned into a symlink after the scan is refused, not removed."""
    outside = tmp_path / "outside"
    _tmp_dir(outside / "features", f".tmp-{FEAT}-0a1b2c3d")
    root = tmp_path / "data"
    victim = _tmp_dir(root / "processed" / "features", f".tmp-{FEAT}-0a1b2c3d")
    (candidate,) = maintenance.prune_candidates(root)
    # swap the real directory for a link to a directory outside the root holding the same relative path
    for child in sorted(victim.rglob("*"), reverse=True):
        child.unlink()
    victim.rmdir()
    (root / "processed" / "features").rmdir()
    (root / "processed" / "features").symlink_to(outside / "features", target_is_directory=True)
    status, detail = maintenance._remove_candidate(root, candidate, 24.0, None)
    assert (status, detail) == ("failed", "outside_data_root")
    assert (outside / "features" / f".tmp-{FEAT}-0a1b2c3d" / "payload.bin").exists()
    forged = maintenance.Candidate("../outside", candidate.kind, 99.0, "remove", "stale")
    assert maintenance._remove_candidate(root, forged, 24.0, None) == ("failed", "unsafe_relpath")
    renamed = maintenance.Candidate("processed/slide_0123456789abcdef", candidate.kind, 99.0, "remove", "stale")
    assert maintenance._remove_candidate(root, renamed, 24.0, None) == ("failed", "not_a_tmp_name")


def test_prune_tmp_apply_rechecks_age_and_lock_before_removing(tmp_path: Path) -> None:
    """A lock taken or a write made after the scan keeps the candidate (T-18-05-02)."""
    root = tmp_path / "data"
    stale = _tmp_dir(root, f".tmp-{FEAT}-0a1b2c3d")
    (candidate,) = maintenance.prune_candidates(root)
    assert candidate.action == "remove"
    held = _held(root / f".lock-{FEAT}")
    try:
        status, detail = maintenance._remove_candidate(root, candidate, 24.0, None)
    finally:
        held.release()
    assert (status, detail) == ("skipped", "changed_before_removal:lock_held")
    os.utime(stale / "payload.bin", None)  # a writer appended after the scan
    assert maintenance._remove_candidate(root, candidate, 24.0, None)[0] == "skipped"
    assert stale.exists()


def _write(path: Path, size: int) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"z" * size)
    return size


def _feature_cache(features: Path, feature_id: str, encoder: str | None, size: int) -> None:
    cache = features / feature_id
    _write(cache / "features.h5", size)
    if encoder is not None:
        manifest = json.dumps({"feature_id": feature_id, "identity": {"encoder_id": encoder}})
        (cache / "feature_manifest.json").write_text(manifest)


def test_du_reports_classes(tmp_path: Path) -> None:
    """``du`` sums bytes per class, groups feature caches by manifest ``encoder_id`` and counts tmp apart."""
    root = tmp_path / "data"
    slide = root / "processed" / "slide_0123456789abcdef"
    sizes = {
        "raw_slides": _write(root / "raw" / "tcga" / "slides" / "f1" / "a.svs", 1000),
        "inference_results": _write(slide / "inference" / "inf_0000000000000000" / "result.json", 7),
        "assistant": _write(root / "assistant" / "audit.sqlite3", 11),
        "indexes": _write(root / "indexes" / "rag" / "idx_fedcba9876543210" / "chunks.jsonl", 13),
        "encoders": _write(root / "models" / "encoders" / "enc_a" / "weights.bin", 17),
        "checkpoints": _write(root / "models" / "checkpoints" / "m1" / "model_weights.pt", 19),
        "job_logs": _write(root / "jobs" / "logs" / "j1.log", 23),
        "knowledge_raw": _write(root / "knowledge" / "raw" / "src" / "v1" / "page.html", 31),
    }
    manifests = _write(slide / "ext_aaaaaaaaaaaaaaaa" / "patches.h5", 20)
    manifests += _write(slide / "ext_aaaaaaaaaaaaaaaa" / "patch_manifest.json", 10)
    features = slide / "features"
    _feature_cache(features, "feat_" + "1" * 16, "enc_a", 100)
    _feature_cache(features, "feat_" + "2" * 16, "enc_a", 50)
    _feature_cache(features, "feat_" + "3" * 16, "enc_b", 70)
    _feature_cache(features, "feat_" + "4" * 16, None, 5)  # no manifest -> unknown
    manifest_sizes = [p.stat().st_size for p in features.glob("feat_*/feature_manifest.json")]
    feature_total = 100 + 50 + 70 + 5 + sum(manifest_sizes)
    tmp_total = _write(features / f".tmp-feat_{'9' * 16}-0a1b2c3d" / "features.h5", 41)
    tmp_total += _write(slide / "ext_aaaaaaaaaaaaaaaa" / ".m.json.tmp-0badf00d", 3)
    other = _write(root / "jobs" / "jobs.sqlite3", 29) + _write(root / "splits" / "t" / "cv_split.json", 5)
    big = tmp_path / "outside_big.bin"
    big.write_bytes(b"q" * 50_000)
    (root / "splits" / "link.bin").symlink_to(big)
    other += (root / "splits" / "link.bin").lstat().st_size  # the link itself, never the 50 kB target
    before = _snapshot(root)

    payload = maintenance.du(root)

    assert tuple(payload["classes"]) == maintenance.DU_CLASSES
    expected = {**sizes, "manifests": manifests, "feature_caches": feature_total, "tmp_leftovers": tmp_total, "other": other}
    assert payload["classes"] == {name: expected.get(name, 0) for name in maintenance.DU_CLASSES}
    assert payload["total_bytes"] == sum(expected.values()) < 50_000
    enc_a = 100 + 50 + 2 * len(json.dumps({"feature_id": "feat_" + "1" * 16, "identity": {"encoder_id": "enc_a"}}))
    assert payload["feature_caches_by_encoder"]["enc_a"] == enc_a
    assert payload["feature_caches_by_encoder"]["unknown"] == 5
    assert sum(payload["feature_caches_by_encoder"].values()) == feature_total
    assert payload["unreadable"] == []
    assert _snapshot(root) == before


def test_du_cli_writes_relative_json_and_refuses_unsafe_targets(tmp_path: Path) -> None:
    root = tmp_path / "data"
    _write(root / "raw" / "slides" / "a.svs", 64)
    _write(root / "processed" / "slide_0123456789abcdef" / "features" / f".tmp-{FEAT}-0a1b2c3d" / "f.h5", 8)
    report = tmp_path / "reports" / "du.json"
    report.parent.mkdir()
    result = _run_cli("du", "--data-root", str(root), "--json", str(report))
    assert result.returncode == 0, result.stderr
    stdout = json.loads(result.stdout)
    assert stdout["data_root"] == str(root.resolve()) and stdout["json"] == str(report.resolve())
    assert stdout["classes"]["raw_slides"] == 64 and stdout["classes"]["tmp_leftovers"] == 8
    text = report.read_text()
    assert str(tmp_path) not in text  # $DATA_ROOT-relative only
    document = json.loads(text)
    assert document["data_root"] == "$DATA_ROOT"
    assert document["classes"] == stdout["classes"]
    assert [p.name for p in report.parent.iterdir()] == ["du.json"]  # no temp file left behind
    inside = _run_cli("du", "--data-root", str(root), "--json", str(root / "du.json"))
    assert inside.returncode == 2 and inside.stdout == ""
    assert not (root / "du.json").exists()
    assert _run_cli("du", "--data-root", str(root), "--json", "du.json").returncode == 2
    assert _run_cli("du", "--data-root", "relative/dir").returncode == 2
    assert _run_cli("du", "--data-root", str(root), "--apply").returncode == 2  # --apply belongs to prune-tmp


@pytest.mark.parametrize("name", ["feat_1", "x"])
def test_lock_id_only_for_prefix_names(name: str) -> None:
    assert maintenance.lock_id(f".tmp-{name}-0a1b2c3d", "tmp_prefix") == name
    assert maintenance.lock_id(f".{name}.json.tmp-0a1b2c3d", "tmp_suffix") is None
