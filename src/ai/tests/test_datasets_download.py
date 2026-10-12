"""Downloader engine (Phase 6, 06-02): D-34..D-39 against the SYNTHETIC fake GDC.

Everything here is SYNTHETIC: ``FakeGdc`` serves a deterministic fake cohort over HTTP on 127.0.0.1
(or an ``httpx.MockTransport`` replaces the network).  No test touches the real GDC or the real
``data/raw`` directory, and nothing here says anything about the real cohort.
"""

from __future__ import annotations

import collections
import csv
import json
import time
from pathlib import Path

import httpx
import pytest
from fake_gdc_server import FakeGdc, streaming_response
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


# ================================================================== Task 2: resume, HTTP edges, drift, retries
def _seed_part(env: _Env, task: DownloadTask, data: bytes) -> Path:
    part = _final(env, task).with_name(task.file_name + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(data)
    return part


def _only_file(cohort: SyntheticGdc) -> DownloadTask:
    return _tasks(cohort)[0]


def _mock_client(handler, sleeps: list[float] | None = None) -> GdcClient:
    return GdcClient(
        "http://127.0.0.1:9",
        transport=httpx.MockTransport(handler),
        sleep=(sleeps or []).append,
    )


def test_resume_uses_range_offset(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    k = len(data) // 2
    _seed_part(env, task, data[:k])
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified"
    assert outcome.bytes == len(data) - k and outcome.attempts == 1
    assert [r.headers.get("range") for r in requests] == [f"bytes={k}-"]
    assert _final(env, task).read_bytes() == data
    assert not _final(env, task).with_name(task.file_name + ".part").exists()
    resume = [e for e in env.events() if e["event"] == "resume"]
    assert [(e["offset"], e["attempt"]) for e in resume] == [(k, 1)]


@pytest.mark.parametrize("prefix", ["", "bytes "])
def test_content_range_without_bytes_prefix(tmp_path: Path, prefix: str) -> None:
    """The GDC omits the ``bytes `` unit; both spellings resume (D-36)."""
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    k = 100
    _seed_part(env, task, data[:k])

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Range"] == f"bytes={k}-"
        return streaming_response(
            206,
            data[k:],
            headers={"Content-Range": f"{prefix}{k}-{len(data) - 1}/{len(data)}"},
        )

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "verified"
    assert _final(env, task).read_bytes() == data


def test_200_instead_of_206_restarts(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    _seed_part(env, task, b"garbage-that-is-not-a-prefix")
    with FakeGdc(cohort, faults={task.gdc_file_id: ["ignore_range"]}) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified"
    assert outcome.bytes == len(data)
    assert len(requests) == 1 and requests[0].headers["range"].startswith("bytes=")
    assert _final(env, task).read_bytes() == data


def test_offset_mismatch_restarts(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    k = len(data) // 2
    _seed_part(env, task, data[:k])
    with FakeGdc(cohort, faults={task.gdc_file_id: ["wrong_offset"]}) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified" and outcome.attempts == 2
    assert [r.headers.get("range") for r in requests] == [f"bytes={k}-", None]
    assert _final(env, task).read_bytes() == data
    assert env.sleeps == []  # a protocol restart is not a backoff retry


def test_416_full_part_verifies(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    _seed_part(env, task, data)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified" and outcome.bytes == 0 and outcome.attempts == 1
    assert [(r.headers.get("range"), r.status) for r in requests] == [(f"bytes={len(data)}-", 416)]
    assert _final(env, task).read_bytes() == data


def test_416_on_partial_part_restarts_from_zero(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    _seed_part(env, task, data[:50])
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Range"))
        if "Range" in request.headers:
            return streaming_response(416, b'{"message": "unsatisfiable range"}')
        return streaming_response(200, data)

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "verified"
    assert seen == ["bytes=50-", None]


def test_malformed_content_range_restarts(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    _seed_part(env, task, data[:50])

    def handler(request: httpx.Request) -> httpx.Response:
        if "Range" in request.headers:
            return streaming_response(206, data[50:], headers={"Content-Range": "garbage"})
        return streaming_response(200, data)

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "verified" and outcome.attempts == 2
    assert _final(env, task).read_bytes() == data


def test_part_longer_than_size_restarts(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    _seed_part(env, task, data + b"extra")
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified" and outcome.bytes == len(data)
    assert [r.headers.get("range") for r in requests] == [None]
    assert _final(env, task).read_bytes() == data


def test_zero_length_part_sends_no_range(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    _seed_part(env, task, b"")
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified"
    assert [r.headers.get("range") for r in requests] == [None]
    assert not [e for e in env.events() if e["event"] == "resume"]


def test_reset_mid_stream_resumes_from_part_length(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    with FakeGdc(cohort, faults={task.gdc_file_id: ["reset:100"]}) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified" and outcome.attempts == 2
    assert env.sleeps == [5]
    offset = int(requests[1].headers["range"].removeprefix("bytes=").removesuffix("-"))
    assert 0 < offset <= 100
    retry = [e for e in env.events() if e["event"] == "retry"]
    assert len(retry) == 1 and retry[0]["offset"] == offset
    assert _final(env, task).read_bytes() == data


def test_md5_mismatch_three_restarts_then_X_QC_MD5(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    faults = {task.gdc_file_id: ["corrupt:5"] * 4}
    with FakeGdc(cohort, faults=faults) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "failed"
    assert outcome.reason_code == "X_QC_MD5" and outcome.error_code == "E_MD5_MISMATCH"
    assert len(requests) == 4 and outcome.attempts == 4
    assert not _final(env, task).exists()
    assert not _final(env, task).with_name(task.file_name + ".part").exists()
    assert not (_final(env, task).parent / ".verified.json").exists()
    events = [e["event"] for e in env.events()]
    assert events.count("md5_mismatch") == 4 and events[-1] == "failed"


def test_md5_mismatch_recovers_within_restart_budget(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    faults = {task.gdc_file_id: ["corrupt:5"] * 3}
    with FakeGdc(cohort, faults=faults) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())

    assert outcome.status == "verified" and outcome.attempts == 4
    assert _final(env, task).read_bytes() == cohort.file_bytes[task.gdc_file_id]


def test_429_5xx_backoff_injected_sleep(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    faults = {task.gdc_file_id: ["429", "503"]}
    with FakeGdc(cohort, faults=faults) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified" and len(requests) == 3
    assert env.sleeps == [5, 10]
    retry = [e for e in env.events() if e["event"] == "retry"]
    assert [e["http_status"] for e in retry] == [429, 503]


def test_retries_exhausted_fail_E_NETWORK(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    faults = {task.gdc_file_id: ["503"] * 6}
    with FakeGdc(cohort, faults=faults) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "failed" and outcome.error_code == "E_NETWORK"
    assert outcome.reason_code is None
    assert len(requests) == 6
    assert env.sleeps == [5, 10, 20, 40, 80]
    assert not _final(env, task).exists()


def test_transport_error_is_transient(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom")
        return streaming_response(200, data)

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "verified" and calls["n"] == 2
    assert env.sleeps == [5]
    assert "boom" not in env.log_path.read_text("utf-8")


@pytest.mark.parametrize("status", ["404", "410"])
def test_404_X_QC_UNAVAILABLE(tmp_path: Path, status: str) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort, faults={task.gdc_file_id: [status]}) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "failed"
    assert outcome.reason_code == "X_QC_UNAVAILABLE" and outcome.error_code is None
    assert len(requests) == 1 and env.sleeps == []
    assert not _final(env, task).exists()
    failed = env.events()[-1]
    assert failed["event"] == "failed" and failed["http_status"] == int(status)
    assert failed["detail"] in {"not found", "gone"}  # the JSON "message" of the 4xx body


def test_error_message_is_scrubbed_of_identifiers(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"message": f"File {task.file_name} ({task.gdc_file_id}) of {task.patient_id}"})
        return streaming_response(404, body.encode())

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    text = env.log_path.read_text("utf-8")
    assert outcome.reason_code == "X_QC_UNAVAILABLE"
    assert task.file_name not in text and task.patient_id not in text
    assert task.file_name not in (outcome.detail or "")
    assert task.patient_id not in (outcome.detail or "")


@pytest.mark.parametrize("fault", ["drift_total", "drift_md5"])
def test_metadata_drift_size_or_content_md5(tmp_path: Path, fault: str) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    if fault == "drift_total":
        _seed_part(env, task, data[:50])  # drift_total shows only in a 206 Content-Range
    with FakeGdc(cohort, faults={task.gdc_file_id: [fault]}) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "failed" and outcome.error_code == "E_METADATA_DRIFT"
    assert outcome.reason_code is None
    assert len(requests) == 1  # drift is never retried
    assert not _final(env, task).exists()
    assert not _final(env, task).with_name(task.file_name + ".part").exists()
    assert not (_final(env, task).parent / ".verified.json").exists()
    assert env.events()[-1]["error_code"] == "E_METADATA_DRIFT"


def test_other_http_status_fails_without_retry(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return streaming_response(403, b'{"message": "forbidden"}')

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "failed" and outcome.error_code == "E_NETWORK"
    assert outcome.attempts == 1 and env.sleeps == []


def test_short_body_is_retried_from_part_length(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Range"))
        if len(seen) == 1:
            return streaming_response(200, data[:90])  # ends early without an error
        start = int(request.headers["Range"].removeprefix("bytes=").removesuffix("-"))
        return streaming_response(
            206, data[start:], headers={"Content-Range": f"{start}-{len(data) - 1}/{len(data)}"}
        )

    with _mock_client(handler) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
    assert outcome.status == "verified"
    assert seen == [None, "bytes=90-"]
    assert env.sleeps == [5]


def test_disk_full_while_writing_raises_E_DISK_SPACE(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import errno

    from wsi_ai.datasets.errors import DownloadError

    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(download, "_write_body", full)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(DownloadError) as raised:
            download.download_one(client, task, env.slides_root, **env.kwargs())
    assert raised.value.code == "E_DISK_SPACE"
    assert not _final(env, task).exists()


# ================================================================== Task 3: skip, adopt, reverify, disk guard, runner
Usage = collections.namedtuple("Usage", "total used free")


def _usage(free: int):
    return lambda _path: Usage(10**12, 0, free)


def _run_kwargs(env: _Env, **extra):
    return {
        **env.kwargs(),
        "failures_csv": env.log_path.with_name("download_failures.csv"),
        "disk_usage": _usage(10**12),
        **extra,
    }


def _write_sidecar(env: _Env, task: DownloadTask, **overrides) -> Path:
    payload = {
        "gdc_file_id": task.gdc_file_id,
        "file_name": task.file_name,
        "md5": task.md5,
        "size": task.size,
        "gdc_data_release": RELEASE,
        "verified_at": FIXED_TS,
        "downloader": "download/1",
        **overrides,
    }
    path = _final(env, task).with_name(".verified.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _place_final(env: _Env, task: DownloadTask, data: bytes) -> Path:
    final = _final(env, task)
    final.parent.mkdir(parents=True, exist_ok=True)
    final.write_bytes(data)
    return final


def test_skip_when_sidecar_matches(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        first = download.download_one(client, task, env.slides_root, **env.kwargs())
        before = len(server.requests)
        second = download.download_one(client, task, env.slides_root, **env.kwargs())
        assert len(server.requests) == before  # no request for a verified file

    assert first.status == "verified" and second.status == "verified_skip"
    assert second.bytes == 0 and second.attempts == 0
    assert [e["event"] for e in env.events()] == ["start", "verified", "verified_skip"]


def test_spike_sidecar_accepted_for_skip(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    _place_final(env, task, cohort.file_bytes[task.gdc_file_id])
    _write_sidecar(env, task, downloader="spike/1")
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        assert server.requests == []
    assert outcome.status == "verified_skip"


def test_unknown_downloader_sidecar_is_not_trusted(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    _place_final(env, task, cohort.file_bytes[task.gdc_file_id])
    _write_sidecar(env, task, downloader="somebody/else")
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        assert server.requests == []  # hashed and adopted, never downloaded
    assert outcome.status == "adopted"
    sidecar = json.loads(_final(env, task).with_name(".verified.json").read_text("utf-8"))
    assert sidecar["downloader"] == "download/1"


def test_adopt_existing_without_sidecar(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    final = _place_final(env, task, cohort.file_bytes[task.gdc_file_id])
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        assert server.requests == []

    assert outcome.status == "adopted" and outcome.bytes == 0
    sidecar = json.loads(final.with_name(".verified.json").read_text("utf-8"))
    assert sidecar["downloader"] == "download/1" and sidecar["md5"] == task.md5
    assert [e["event"] for e in env.events()] == ["adopted"]


@pytest.mark.parametrize("variant", ["wrong_content", "wrong_size"])
def test_unusable_existing_final_is_downloaded_again(tmp_path: Path, variant: str) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    bad = bytes(b ^ 0xFF for b in data) if variant == "wrong_content" else data[:-3]
    _place_final(env, task, bad)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcome = download.download_one(client, task, env.slides_root, **env.kwargs())
        requests = _data_requests(server, task.gdc_file_id)

    assert outcome.status == "verified"
    assert [r.headers.get("range") for r in requests] == [None]
    assert _final(env, task).read_bytes() == data
    assert not _final(env, task).with_name(task.file_name + ".part").exists()


def test_reverify_rehashes(tmp_path: Path) -> None:
    cohort = _cohort()
    task = _only_file(cohort)
    env = _Env(tmp_path)
    data = cohort.file_bytes[task.gdc_file_id]
    with FakeGdc(cohort) as server, _client(server) as client:
        download.download_one(client, task, env.slides_root, **env.kwargs())
        final = _final(env, task)
        final.write_bytes(bytes([data[0] ^ 0xFF]) + data[1:])  # tampered, same size, valid sidecar

        skipped = download.download_one(client, task, env.slides_root, **env.kwargs())
        assert skipped.status == "verified_skip"  # a size + sidecar check cannot see it
        assert final.read_bytes() != data
        before = len(_data_requests(server, task.gdc_file_id))

        fixed = download.download_one(client, task, env.slides_root, **env.kwargs(reverify=True))
        assert fixed.status == "verified"
        assert len(_data_requests(server, task.gdc_file_id)) == before + 1
        assert final.read_bytes() == data

        clean = download.download_one(client, task, env.slides_root, **env.kwargs(reverify=True))
        assert clean.status == "verified_skip"
        assert len(_data_requests(server, task.gdc_file_id)) == before + 1


def test_read_sidecar_tolerates_bad_files(tmp_path: Path) -> None:
    good = tmp_path / "good.json"
    good.write_text('{"a": 1}', encoding="utf-8")
    broken = tmp_path / "broken.json"
    broken.write_text("{nope", encoding="utf-8")
    listing = tmp_path / "list.json"
    listing.write_text("[1, 2]", encoding="utf-8")
    assert download.read_sidecar(good) == {"a": 1}
    assert download.read_sidecar(broken) is None
    assert download.read_sidecar(listing) is None
    assert download.read_sidecar(tmp_path / "missing.json") is None


# ------------------------------------------------------------------ disk guard
def _manual_task(index: int, size: int) -> DownloadTask:
    file_id = f"{index:08x}-0000-4000-8000-000000000000"
    return DownloadTask(file_id, f"SYNTH-{index}.svs", "0" * 32, size, f"pat{index}")


def test_check_free_space_margin_is_exact_not_float_rounded(tmp_path: Path) -> None:
    root = tmp_path / "data" / "tcga_nsclc" / "slides"
    tasks = [_manual_task(1, 60), _manual_task(2, 40)]
    check = download.check_free_space(root, tasks, disk_usage=_usage(10**9))
    assert check.required == 110  # 100 * 1.10 exactly, not 111
    assert check.ok and check.free == 10**9
    assert download.check_free_space(root, tasks, margin=0, disk_usage=_usage(10**9)).required == 100
    with pytest.raises(ValueError):
        download.check_free_space(root, tasks, margin=-0.1, disk_usage=_usage(10**9))


def test_disk_guard_boundary_exact_free_space(tmp_path: Path) -> None:
    root = tmp_path / "data" / "tcga_nsclc" / "slides"
    tasks = [_manual_task(1, 1001), _manual_task(2, 2003)]
    required = download.check_free_space(root, tasks, disk_usage=_usage(0)).required
    assert required == 3305  # ceil(3004 * 1.10)
    at = download.check_free_space(root, tasks, disk_usage=_usage(required))
    below = download.check_free_space(root, tasks, disk_usage=_usage(required - 1))
    assert at.ok and at == download.DiskCheck(required, required, True)
    assert not below.ok and below.free == required - 1


def test_check_free_space_counts_part_remaining_and_skips_verified(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    data = {t.gdc_file_id: cohort.file_bytes[t.gdc_file_id] for t in tasks}
    _seed_part(env, tasks[0], data[tasks[0].gdc_file_id][:100])  # 100 bytes already here
    _seed_part(env, tasks[1], data[tasks[1].gdc_file_id] + b"x")  # longer than size: restarts, full cost
    _place_final(env, tasks[2], data[tasks[2].gdc_file_id])
    _write_sidecar(env, tasks[2])  # verified: nothing to fetch
    rest = tasks[:3]
    expected = (
        (tasks[0].size - 100) + tasks[1].size + 0
    )
    check = download.check_free_space(env.slides_root, rest, disk_usage=_usage(0))
    assert check.required == -(-expected * 11 // 10)


def test_check_free_space_uses_nearest_existing_directory(tmp_path: Path) -> None:
    seen: list[Path] = []

    def usage(path):
        seen.append(Path(path))
        return Usage(1, 0, 1)

    root = tmp_path / "not" / "created" / "tcga_nsclc" / "slides"
    download.check_free_space(root, [_manual_task(1, 10)], disk_usage=usage)
    assert seen and seen[0].exists()
    assert not (tmp_path / "not").exists()


def test_disk_guard_refuses(tmp_path: Path) -> None:
    from wsi_ai.datasets.errors import DownloadError

    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(DownloadError) as raised:
            download.run_downloads(
                client, tasks, env.slides_root, **_run_kwargs(env, disk_usage=_usage(10))
            )
        assert server.requests == []

    assert raised.value.code == "E_DISK_SPACE"
    assert not env.data.exists()
    events = env.events()
    assert [e["event"] for e in events] == ["disk_guard"]
    assert events[0]["gdc_file_id"] is None and events[0]["error_code"] == "E_DISK_SPACE"


def test_disk_guard_is_checked_again_before_each_file(tmp_path: Path) -> None:
    from wsi_ai.datasets.errors import DownloadError

    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    calls = {"n": 0}

    def shrinking(_path):
        calls["n"] += 1
        return Usage(1, 0, 10**12 if calls["n"] == 1 else 1)  # fine before the run, full before file 1

    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(DownloadError) as raised:
            download.run_downloads(
                client,
                tasks,
                env.slides_root,
                **_run_kwargs(env, concurrency=1, disk_usage=shrinking),
            )
        assert server.requests == []
    assert raised.value.code == "E_DISK_SPACE"
    guard = [e for e in env.events() if e["event"] == "disk_guard"]
    assert [e["gdc_file_id"] for e in guard] == [tasks[0].gdc_file_id]


# ------------------------------------------------------------------ the runner
def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcomes = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, dry_run=True))
        assert server.requests == []

    assert [o.status for o in outcomes] == ["dry_run"] * len(tasks)
    assert not env.data.exists()  # no slide file, no directory
    assert not env.log_path.with_name("download_failures.csv").exists()
    events = env.events()
    assert [e["event"] for e in events] == ["dry_run"] * len(tasks)
    assert [e["gdc_file_id"] for e in events] == [t.gdc_file_id for t in tasks]
    assert all(e["bytes"] == t.size for e, t in zip(events, tasks, strict=True))


def test_dry_run_still_refuses_unsafe_identity(tmp_path: Path) -> None:
    cohort = _cohort()
    good = _tasks(cohort)
    bad = DownloadTask(good[0].gdc_file_id, "a/b.svs", good[0].md5, good[0].size, "p")
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(SelectionError):
            download.run_downloads(client, [*good[1:], bad], env.slides_root, **_run_kwargs(env, dry_run=True))
    assert not env.data.exists() and not env.log_path.exists()


def test_unsafe_task_aborts_before_any_download(tmp_path: Path) -> None:
    cohort = _cohort()
    good = _tasks(cohort)
    bad = DownloadTask(good[0].gdc_file_id, "../x.svs", good[0].md5, good[0].size, "p")
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(SelectionError) as raised:
            download.run_downloads(client, [*good[1:], bad], env.slides_root, **_run_kwargs(env))
        assert server.requests == []
    assert raised.value.code == "E_UNSAFE_NAME"
    assert not env.data.exists()


def test_duplicate_file_ids_are_refused(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(ValueError):
            download.run_downloads(client, [tasks[0], tasks[0]], env.slides_root, **_run_kwargs(env))
        assert server.requests == []


def test_limit_n(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcomes = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, limit=2))
        requested = {r.extra["file_id"] for r in server.requests if r.path.startswith("/data/")}

    assert [o.gdc_file_id for o in outcomes] == [t.gdc_file_id for t in tasks[:2]]
    assert [o.status for o in outcomes] == ["verified", "verified"]
    assert requested == {t.gdc_file_id for t in tasks[:2]}
    for task in tasks[2:]:
        assert not _final(env, task).parent.exists()


def test_limit_counts_only_unverified_tasks(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        download.download_one(client, tasks[0], env.slides_root, **env.kwargs())
        outcomes = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, limit=2))

    assert [(o.gdc_file_id, o.status) for o in outcomes] == [
        (tasks[0].gdc_file_id, "verified_skip"),
        (tasks[1].gdc_file_id, "verified"),
        (tasks[2].gdc_file_id, "verified"),
    ]
    assert not _final(env, tasks[3]).parent.exists()


def test_limit_zero_downloads_nothing(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcomes = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, limit=0))
        assert server.requests == []
    assert outcomes == []


@pytest.mark.parametrize("bad", [0, 5, -1, True, 2.0])
def test_concurrency_out_of_bounds_raises(tmp_path: Path, bad) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        with pytest.raises(ValueError):
            download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, concurrency=bad))
        assert server.requests == []
    assert not env.data.exists()


@pytest.mark.parametrize("concurrency", [1, 4])
def test_concurrency_bounds(tmp_path: Path, concurrency: int) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        outcomes = download.run_downloads(
            client, tasks, env.slides_root, **_run_kwargs(env, concurrency=concurrency)
        )
    assert [o.status for o in outcomes] == ["verified"] * len(tasks)
    for task in tasks:
        assert _final(env, task).read_bytes() == cohort.file_bytes[task.gdc_file_id]


def test_empty_task_list(tmp_path: Path) -> None:
    cohort = _cohort()
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        assert download.run_downloads(client, [], env.slides_root, **_run_kwargs(env)) == []
        assert download.run_downloads(client, [], env.slides_root, **_run_kwargs(env, dry_run=True)) == []
        assert server.requests == []
    assert not env.data.exists() and not env.log_path.exists()
    assert not env.log_path.parent.exists()


def test_outcomes_in_task_order(tmp_path: Path) -> None:
    """The first task finishes last; outcomes still follow the task order, log lines stay whole."""
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    slow = tasks[0].gdc_file_id

    def handler(request: httpx.Request) -> httpx.Response:
        file_id = request.url.path.rsplit("/", 1)[-1]
        if file_id == slow:
            time.sleep(0.4)
        return streaming_response(200, cohort.file_bytes[file_id])

    with _mock_client(handler) as client:
        outcomes = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env, concurrency=4))

    assert [o.gdc_file_id for o in outcomes] == [t.gdc_file_id for t in tasks]
    verified = [e["gdc_file_id"] for e in env.events() if e["event"] == "verified"]
    assert sorted(verified) == sorted(t.gdc_file_id for t in tasks)
    assert verified[-1] == slow and verified != [t.gdc_file_id for t in tasks]
    for line in env.log_path.read_text("utf-8").splitlines():
        assert set(json.loads(line)) == set(download.EVENT_KEYS)


def test_mb_s_rounding(tmp_path: Path) -> None:
    log = DownloadLog(tmp_path / "log.jsonl", clock=lambda: FIXED_TS)
    log.write("verified", "f1", bytes=1_234_567, elapsed_s=3.0)
    log.write("verified", "f2", bytes=2_500_000, elapsed_s=2.0)
    log.write("verified", "f3", bytes=123, elapsed_s=0)
    log.write("start", "f4", offset=7)
    lines = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text("utf-8").splitlines()]
    assert [x["mb_s"] for x in lines] == [0.412, 1.25, None, None]
    assert [x["elapsed_s"] for x in lines] == [3.0, 2.0, 0.0, None]
    assert download.mb_per_s(1_000_000, 0.3333333) == 3.0  # 3.0000003 -> 3 decimals
    assert download.mb_per_s(1, 1e9) == 0.0
    with pytest.raises(ValueError):
        log.write("chunk", "f5")


def test_failures_csv_appends_terminal_failures(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    csv_path = env.log_path.with_name("download_failures.csv")
    faults = {tasks[1].gdc_file_id: ["404"], tasks[3].gdc_file_id: ["corrupt:5"] * 4}
    with FakeGdc(cohort, faults=faults) as server, _client(server) as client:
        outcomes = download.run_downloads(
            client, tasks, env.slides_root, **_run_kwargs(env, concurrency=1)
        )

    statuses = {o.gdc_file_id: o.status for o in outcomes}
    assert statuses[tasks[1].gdc_file_id] == "failed" and statuses[tasks[3].gdc_file_id] == "failed"
    assert sum(s == "verified" for s in statuses.values()) == len(tasks) - 2
    lines = csv_path.read_text("utf-8").splitlines()
    assert lines[0] == ",".join(download.FAILURES_COLUMNS)
    rows = list(csv.DictReader(lines))
    assert [(r["gdc_file_id"], r["patient_id"], r["reason_code"], r["error_code"]) for r in rows] == [
        (tasks[1].gdc_file_id, tasks[1].patient_id, "X_QC_UNAVAILABLE", ""),
        (tasks[3].gdc_file_id, tasks[3].patient_id, "X_QC_MD5", "E_MD5_MISMATCH"),
    ]
    assert rows[0]["detail"] == "not found"
    assert all(task.file_name not in csv_path.read_text("utf-8") for task in tasks)

    # a rerun resumes: only the failed files are fetched, and a new failure appends without a second header
    with FakeGdc(cohort, faults={tasks[1].gdc_file_id: ["410"]}) as server, _client(server) as client:
        again = download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env))
    assert {o.gdc_file_id: o.status for o in again}[tasks[3].gdc_file_id] == "verified"
    rows = list(csv.DictReader(csv_path.read_text("utf-8").splitlines()))
    assert len(rows) == 3 and rows[2]["gdc_file_id"] == tasks[1].gdc_file_id
    assert csv_path.read_text("utf-8").count("gdc_file_id,patient_id") == 1


def test_successful_run_writes_no_failures_csv(tmp_path: Path) -> None:
    cohort = _cohort()
    tasks = _tasks(cohort)
    env = _Env(tmp_path)
    with FakeGdc(cohort) as server, _client(server) as client:
        download.run_downloads(client, tasks, env.slides_root, **_run_kwargs(env))
    assert not env.log_path.with_name("download_failures.csv").exists()
