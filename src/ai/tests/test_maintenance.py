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

from wsi_ai import maintenance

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
