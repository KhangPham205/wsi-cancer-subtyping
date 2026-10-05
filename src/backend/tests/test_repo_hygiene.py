"""HYG-01: the repository data boundary, proven with read-only git commands.

Only ``data/raw/README.txt`` may ever be tracked under ``data/``. Slides, derived
artifacts, weights, indexes, databases, reviews, staging and spike outputs stay local.

Why ``check-ignore --no-index``: without it git consults the index and reports an
already-tracked file as "not ignored", which would hide a leaking rule (the R-04
literal-block bug). ``--no-index`` matches path strings against ``.gitignore`` only, so
the paths below need not exist. Every command here is read-only: nothing is created,
touched or modified, so parallel or interrupted runs cannot change repository state.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(REPO), *args], capture_output=True, text=True
    )


if shutil.which("git") is None:
    pytest.skip("git executable not available", allow_module_level=True)
_probe = _git("rev-parse", "--is-inside-work-tree")
if _probe.returncode != 0 or _probe.stdout.strip() != "true":
    pytest.skip("repository is not a git work tree", allow_module_level=True)


def _ignored(path: str) -> bool:
    proc = _git("check-ignore", "--no-index", "-q", path)
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    # 128 = e.g. path outside the repository (RESEARCH Pitfall 2): never a silent pass.
    pytest.fail(
        f"git check-ignore failed for {path!r} (exit {proc.returncode}): {proc.stderr.strip()}"
    )


DATA_ARTIFACTS = [
    "data/raw/CMU-1.svs",
    "data/raw/tcga_nsclc/slides/f/x.svs",
    "data/raw/tcga_nsclc/slides/f/x.svs.part",
    "data/processed/slide_x/ext_y/patches.h5",
    "data/models/encoders/e/model.safetensors",
    "data/jobs/gpu.lock",
    "data/knowledge/raw/s/v/a.html",
    "data/indexes/rag/active.json",
    "data/assistant/assistant.sqlite3",
    "data/audit/a.sqlite3",
    "data/staging/tcga_nsclc/quarantine/x",
    "data/reviews/x.csv",
    "data/cache/x",
    "data/splits/x.json",
    "data/spikes/x.pdf",
]

SOURCE_PATHS = [
    "src/frontend/src/lib/util.ts",
    "src/ai/wsi_ai/lib/helpers.py",
    "src/backend/app/lib/x.py",
    "knowledge/sources.yaml",
    "knowledge/kg/nsclc_luad_lusc.kg.yaml",
    "experiments/spikes/spike_llm_runtime.py",
    "experiments/benchmarks/llm_runtime.json",
    "experiments/configs/eval_protocol.yaml",
    "src/ai/wsi_ai/reporting/fonts/NotoSans-Regular.ttf",
    "src/ai/wsi_ai/generation/texts/safety_texts_v1.yaml",
]


def test_git_ls_files_data_lists_only_readmes():
    proc = _git("ls-files", "data/")
    assert proc.returncode == 0, proc.stderr
    lines = {line for line in proc.stdout.splitlines() if line.strip()}
    assert lines == {"data/raw/README.txt"}, sorted(lines)
    assert all(Path(line).name.startswith("README") for line in lines)


@pytest.mark.parametrize("path", DATA_ARTIFACTS)
def test_data_artifacts_are_ignored(path: str):
    assert _ignored(path), f"{path} must be git-ignored"


def test_data_raw_readme_not_ignored():
    assert not _ignored("data/raw/README.txt")


@pytest.mark.parametrize("path", SOURCE_PATHS)
def test_source_paths_not_ignored(path: str):
    assert not _ignored(path), (
        f"{path} must not be ignored; run `git check-ignore --no-index -v {path}` "
        "to name the rule"
    )


@pytest.mark.parametrize("path", ["lib/python3.12/site.py", "lib64/x"])
def test_root_build_artifacts_still_ignored(path: str):
    assert _ignored(path)
