"""Test configuration for ``experiments/tests``.

This is the first ``conftest.py`` under ``experiments/tests`` (the older tests
import only installed packages and resolve scripts from ``__file__``). The
Phase 4 spike framework lives outside any package, so this file puts

* ``experiments/spikes`` on ``sys.path`` (``import spikelib``),
* ``experiments`` on ``sys.path`` (``import prepare_features``, used from 04-02), and
* ``src/ai/tests`` on ``sys.path`` (Phase 6, 06-04: ``import gdc_fixtures`` and
  ``import fake_gdc_server``, the one shared copy of the synthetic GDC test doubles, so
  the experiments suite never keeps a duplicate)

at the front of the path, computed from ``__file__`` (never the CWD, R-25) so it works
from any CWD.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_EXPERIMENTS = Path(__file__).resolve().parents[1]

for _path in (_EXPERIMENTS, _EXPERIMENTS / "spikes", _EXPERIMENTS.parent / "src" / "ai" / "tests"):
    _text = str(_path)
    if _text not in sys.path:
        sys.path.insert(0, _text)


# ----------------------------------------------------------------- the Phase 16 held-out world (16-08, R-40)
@pytest.fixture(scope="session")
def heldout_world_template(tmp_path_factory):
    """The Phase-9-shaped synthetic held-out world, built ONCE per session under its own tmp directory.

    Built with the real Phase 9 chain (see ``heldout_world.build_heldout_world``); the build points every ``WSI_*``
    directory at the template root itself, so even this session-scoped fixture (which runs outside the per-test
    isolation) can never touch the real ``data/`` tree. Tests never use the template directly: ``heldout_world``
    hands out a private copy.
    """
    import heldout_world as hw

    return hw.build_heldout_world(tmp_path_factory.mktemp("heldout_template") / "world")


@pytest.fixture
def real_dirs_unchanged():
    """Fail the test when it changed the REAL held-out state of the source checkout (T-16-17, R-40).

    Snapshots, before the test, the listing of ``data/eval_locks/`` (absence included), the top-level entries and mtimes
    of ``experiments/runs/``, the sha256 of ``docs/vision-heldout-report.md`` (absence included) and of every
    ``data/models/checkpoints/*/model_card.json``, and compares them after it. The checkout is located from
    ``heldout_world.__file__``, never from ``repo_root()`` (tests override ``WSI_REPO_ROOT``). ``heldout_world`` depends
    on it, so every test that runs in the synthetic world is guarded.
    """
    import heldout_world as hw

    with hw.guard_real_state(hw.real_checkout_root()):
        yield


@pytest.fixture
def heldout_world(tmp_path, monkeypatch, heldout_world_template, real_dirs_unchanged):
    """A private copy of the held-out world under ``tmp_path`` with every ``WSI_*`` directory pointed at it (R-40).

    Every path of the returned namespace is inside ``tmp_path``. ``world.monkeypatch`` is the test's monkeypatch
    (``commit_world_repo`` sets ``WSI_REPO_ROOT`` through it).
    """
    import heldout_world as hw
    from test_ablation import point_env

    world = hw.copy_heldout_world(heldout_world_template, tmp_path / "world")
    point_env(monkeypatch, world.root)
    monkeypatch.setenv("WSI_DATA_DIR", str(world.raw_dir))
    world.monkeypatch = monkeypatch
    return world
