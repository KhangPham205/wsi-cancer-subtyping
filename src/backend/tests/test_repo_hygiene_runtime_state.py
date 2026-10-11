"""Runtime state written by Phase 5 stays out of git (05-04).

Phase-5-owned file: Phase 4's ``test_repo_hygiene.py`` is deliberately not touched
(05-DECOUPLING.md). Once that phase is merged these cases may be folded into it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    "relative_path",
    ["data/eval_locks/t/x.json", "data/jobs/gpu.lock.json"],
)
def test_runtime_state_is_git_ignored(relative_path):
    result = subprocess.run(
        ["git", "check-ignore", "-q", relative_path],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"{relative_path} is not git-ignored (rc={result.returncode})"
