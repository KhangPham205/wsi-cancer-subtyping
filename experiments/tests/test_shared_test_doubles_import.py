"""The synthetic GDC test doubles are ONE copy under ``src/ai/tests`` (Phase 6, 06-04).

``experiments/tests/conftest.py`` puts ``<repo>/src/ai/tests`` on ``sys.path`` (computed from
``__file__``), so the experiments suite imports the same ``gdc_fixtures`` / ``fake_gdc_server``
modules instead of keeping a duplicate. Everything they serve is SYNTHETIC.
"""

from __future__ import annotations

from pathlib import Path


def test_gdc_fixtures_and_fake_server_importable_from_experiments() -> None:
    import fake_gdc_server
    import gdc_fixtures

    shared = Path(__file__).resolve().parents[2] / "src" / "ai" / "tests"
    assert Path(gdc_fixtures.__file__).resolve() == shared / "gdc_fixtures.py"
    assert Path(fake_gdc_server.__file__).resolve() == shared / "fake_gdc_server.py"
    cohort = gdc_fixtures.make_cohort(gdc_fixtures.PRESET_SMALL)
    assert cohort.files and cohort.status["synthetic"] is True
    assert not list((Path(__file__).resolve().parent).glob("*gdc_fixtures*"))
    assert not list((Path(__file__).resolve().parent).glob("fake_gdc_server*"))
