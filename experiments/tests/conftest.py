"""Test configuration for ``experiments/tests``.

This is the first ``conftest.py`` under ``experiments/tests`` (the older tests
import only installed packages and resolve scripts from ``__file__``). The
Phase 4 spike framework lives outside any package, so this file puts

* ``experiments/spikes`` on ``sys.path`` (``import spikelib``), and
* ``experiments`` on ``sys.path`` (``import prepare_features``, used from 04-02)

at the front of the path, computed from ``__file__`` so it works from any CWD.
"""

from __future__ import annotations

import sys
from pathlib import Path

_EXPERIMENTS = Path(__file__).resolve().parents[1]

for _path in (_EXPERIMENTS, _EXPERIMENTS / "spikes"):
    _text = str(_path)
    if _text not in sys.path:
        sys.path.insert(0, _text)
