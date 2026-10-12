"""Downloader engine (Phase 6, 06-02): D-34..D-39 against the SYNTHETIC fake GDC.

Everything here is SYNTHETIC: ``FakeGdc`` serves a deterministic fake cohort over HTTP on 127.0.0.1
(or an ``httpx.MockTransport`` replaces the network).  No test touches the real GDC or the real
``data/raw`` directory, and nothing here says anything about the real cohort.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fake_gdc_server import FakeGdc
from gdc_fixtures import CohortSpec, SiteSpec, SyntheticGdc, make_cohort
from wsi_ai.datasets import download
from wsi_ai.datasets.download import DownloadLog, DownloadTask
from wsi_ai.datasets.errors import SelectionError, UnsafePathError
from wsi_ai.datasets.gdc import GdcClient, md5_file

SPEC = CohortSpec(
    sites=(SiteSpec("Synthetic Alpha Medical Center", "Z0", "Z1", luad=3, lusc=3),),
    include_traps=False,
)
RELEASE = "Data Release 0.0 - SYNTHETIC"
FIXED_TS = "2000-01-01T00:00:00Z"


# ------------------------------------------------------------------ helpers
def _cohort() -> SyntheticGdc:
    return make_cohort(SPEC)


def _tasks(cohort: SyntheticGdc) -> list[DownloadTask]:
    patient_of = cohort.expected["patient_of_file"]
    return [
        DownloadTask(row["id"], row["filename"], row["md5"], row["size"], patient_of[row["id"]])
        for row in sorted(cohort.manifest_rows, key=lambda r: r["id"])
    ]


class _Env:
    """A tmp data directory (``<data>/tcga_nsclc/slides``), its log and a fixed clock."""

    def __init__(self, tmp_path: Path) -> None:
        self.data = tmp_path / "data"
        self.slides_root = self.data / "tcga_nsclc" / "slides"
        self.log_path = tmp_path / "logs" / "download.jsonl"
        self.log = DownloadLog(self.log_path, clock=lambda: FIXED_TS)
        self.sleeps: list[float] = []

    def kwargs(self, **extra):
        return {
            "log": self.log,
            "release": RELEASE,
            "sleep": self.sleeps.append,
            "chunk_bytes": 64,
            **extra,
        }

    def events(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text("utf-8").splitlines()]


def _client(server: FakeGdc) -> GdcClient:
    return GdcClient(server.url, sleep=lambda _s: None)


def _final(env: _Env, task: DownloadTask) -> Path:
    return env.slides_root / task.gdc_file_id / task.file_name


def _data_requests(server: FakeGdc, file_id: str):
    return [r for r in server.requests if r.method == "GET" and r.path == f"/data/{file_id}"]


# ------------------------------------------------------------------ the tracer
def test_fresh_download_md5_and_atomic_publish(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _tasks(cohort)[0]
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())

    final = _final(env, task)
    assert outcome.status == "verified"
    assert outcome.reason_code is None and outcome.error_code is None
    assert outcome.bytes == task.size and outcome.attempts == 1
    assert final.read_bytes() == cohort.file_bytes[task.gdc_file_id]
    assert md5_file(final) == task.md5
    assert sorted(p.name for p in final.parent.iterdir()) == sorted([task.file_name, ".verified.json"])
    sidecar = json.loads((final.parent / ".verified.json").read_text("utf-8"))
    assert set(sidecar) == {
        "gdc_file_id",
        "file_name",
        "md5",
        "size",
        "gdc_data_release",
        "verified_at",
        "downloader",
    }
    assert sidecar["downloader"] == "download/1"
    assert sidecar["gdc_file_id"] == task.gdc_file_id
    assert sidecar["file_name"] == task.file_name
    assert sidecar["md5"] == task.md5 and sidecar["size"] == task.size
    assert sidecar["gdc_data_release"] == RELEASE


def test_jsonl_event_schema_no_filenames(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _tasks(cohort)[0]
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        download.download_one(client, task, env.slides_root, **env.kwargs())

    text = env.log_path.read_text("utf-8")
    events = env.events()
    assert [e["event"] for e in events] == ["start", "verified"]
    for event in events:
        assert tuple(sorted(event)) == tuple(sorted(download.EVENT_KEYS))
        assert event["event"] in download.EVENTS
        assert event["gdc_file_id"] == task.gdc_file_id
        assert event["ts"] == FIXED_TS
    assert task.file_name not in text
    assert task.patient_id not in text
    assert task.file_name.split(".")[0] not in text
    assert events[-1]["bytes"] == task.size


def test_download_refuses_unsafe_identity_E_UNSAFE_NAME(tmp_path: Path) -> None:
    cohort = _cohort()
    good = _tasks(cohort)[0]
    bad = DownloadTask(good.gdc_file_id, "../x.svs", good.md5, good.size, good.patient_id)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(SelectionError) as raised:
            download.download_one(client, bad, env.slides_root, **env.kwargs())
        assert server.requests == []

    assert raised.value.code == "E_UNSAFE_NAME"
    assert not env.data.exists()
    assert not env.log_path.exists()


def test_download_refuses_target_outside_slides_root_E_UNSAFE_PATH(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _tasks(cohort)[0]
    env = _Env(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    env.slides_root.mkdir(parents=True)
    (env.slides_root / task.gdc_file_id).symlink_to(outside, target_is_directory=True)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(UnsafePathError) as raised:
            download.download_one(client, task, env.slides_root, **env.kwargs())
        assert server.requests == []

    assert raised.value.code == "E_UNSAFE_PATH"
    assert list(outside.iterdir()) == []
    assert not env.log_path.exists()
