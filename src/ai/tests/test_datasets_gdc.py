"""GDC client and metadata snapshot (Phase 6, 06-06).

Everything here is SYNTHETIC: the tracer tests query a live ``FakeGdc`` (a stdlib HTTP server on
127.0.0.1 serving ``gdc_fixtures`` payloads).  No test touches the real GDC and none of them says
anything about the real cohort.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

import httpx
import pytest
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_SMALL, CohortSpec, make_cohort
from wsi_ai.datasets import gdc
from wsi_ai.datasets.errors import GdcError

PROJECTS = ("TCGA-LUAD", "TCGA-LUSC")


def _client(server: FakeGdc, **kwargs) -> gdc.GdcClient:
    return gdc.GdcClient(server.url, sleep=lambda _s: None, **kwargs)


# ------------------------------------------------------------------ the tracer
def test_fetch_metadata_snapshot_against_fake_server() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, _client(server) as client:
        snapshot = gdc.fetch_metadata_snapshot(client, PROJECTS)

    assert snapshot.status == cohort.status
    assert snapshot.projects == sorted(cohort.projects, key=lambda hit: hit["project_id"])
    assert len(snapshot.files) == len(cohort.files)
    assert len(snapshot.cases) == len(cohort.cases)
    assert len(snapshot.annotations) == len(cohort.annotations)
    assert len(snapshot.manifest_rows) == len(cohort.manifest_rows)

    file_ids = [hit["file_id"] for hit in snapshot.files]
    assert file_ids == sorted(file_ids)
    # The live GDC repeats file_id as "id"; the snapshot keeps file_id only.
    assert all("id" not in hit for hit in snapshot.files)
    assert snapshot.files == sorted(cohort.files, key=lambda hit: hit["file_id"])
    assert [hit["case_id"] for hit in snapshot.cases] == sorted(hit["case_id"] for hit in cohort.cases)
    keys = [(a["case_submitter_id"], a["entity_submitter_id"], a["category"]) for a in snapshot.annotations]
    assert keys == sorted(keys)
    assert [row.id for row in snapshot.manifest_rows] == sorted(row["id"] for row in cohort.manifest_rows)
    by_id = {row.id: row for row in snapshot.manifest_rows}
    for hit in snapshot.files:
        assert (by_id[hit["file_id"]].md5, by_id[hit["file_id"]].size) == (hit["md5sum"], hit["file_size"])


def test_snapshot_is_deterministic_across_runs() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, _client(server) as client:
        first = gdc.fetch_metadata_snapshot(client, PROJECTS)
        second = gdc.fetch_metadata_snapshot(client, PROJECTS)
    assert first == second


def test_query_paginates_until_total() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, _client(server) as client:
        hits = client.query("cases", gdc.cases_filter(PROJECTS), gdc.CASE_FIELDS, page_size=3)
        pages = [r for r in server.requests if r.path == "/cases"]
    assert [hit["case_id"] for hit in hits] == [case["case_id"] for case in cohort.cases]
    assert len(pages) == -(-len(cohort.cases) // 3)
    assert [r.body["from"] for r in pages] == list(range(0, len(cohort.cases), 3))
    assert all(r.body["size"] == 3 for r in pages)


def test_query_short_pagination_raises() -> None:
    with FakeGdc(make_cohort(PRESET_SMALL), short_pagination={"files"}) as server, _client(server) as client:
        with pytest.raises(GdcError) as raised:
            client.query("files", gdc.dx_files_filter(PROJECTS), gdc.FILE_FIELDS)
    assert raised.value.code == "E_GDC_PAGINATION"


def test_query_duplicate_hit_ids_raise() -> None:
    cohort = make_cohort(PRESET_SMALL)
    duplicated = dataclasses.replace(cohort, files=[*cohort.files, cohort.files[0]])
    with FakeGdc(duplicated) as server, _client(server) as client:
        with pytest.raises(GdcError) as raised:
            client.query("files", gdc.dx_files_filter(PROJECTS), gdc.FILE_FIELDS)
    assert raised.value.code == "E_GDC_PAGINATION"
    assert cohort.files[0]["file_id"] not in raised.value.message


def test_query_empty_total_zero() -> None:
    empty = make_cohort(CohortSpec(sites=()))
    assert empty.files == [] and empty.cases == []
    with FakeGdc(empty) as server, _client(server) as client:
        assert client.query("files", gdc.dx_files_filter(PROJECTS), gdc.FILE_FIELDS) == []
        assert len([r for r in server.requests if r.path == "/files"]) == 1


def test_fetch_metadata_snapshot_empty_cohort() -> None:
    empty = make_cohort(CohortSpec(sites=()))
    with FakeGdc(empty) as server, _client(server) as client:
        snapshot = gdc.fetch_metadata_snapshot(client, PROJECTS)
        manifest_calls = [r for r in server.requests if r.path == "/manifest"]
    assert snapshot.files == [] and snapshot.cases == [] and snapshot.annotations == []
    assert snapshot.manifest_rows == []
    assert manifest_calls == []


# ------------------------------------------------------------------ manifest cross-check
def test_cross_check_manifest_inconsistent() -> None:
    cohort = make_cohort(PRESET_SMALL)
    tampered_id = cohort.manifest_rows[0]["id"]
    rows = [
        {**row, "md5": "0" * 32 if row["id"] == tampered_id else row["md5"]}
        for row in cohort.manifest_rows
    ]
    tampered = dataclasses.replace(cohort, manifest_rows=rows)
    with FakeGdc(tampered) as server, _client(server) as client:
        with pytest.raises(GdcError) as raised:
            gdc.fetch_metadata_snapshot(client, PROJECTS)
    assert raised.value.code == "E_METADATA_INCONSISTENT"
    assert "1 md5 mismatches" in raised.value.message
    assert tampered_id not in raised.value.message


def test_cross_check_manifest_counts_missing_unlisted_and_size() -> None:
    files = [
        {"file_id": "a", "md5sum": "m1", "file_size": 1},
        {"file_id": "b", "md5sum": "m2", "file_size": 2},
    ]
    rows = [gdc.ManifestRow("a", "n", "m1", 99, "validated"), gdc.ManifestRow("c", "n", "m3", 3, "validated")]
    with pytest.raises(GdcError) as raised:
        gdc.cross_check_manifest(files, rows)
    message = raised.value.message
    assert raised.value.code == "E_METADATA_INCONSISTENT"
    assert "1 ids without a manifest row" in message
    assert "1 manifest rows not listed" in message
    assert "1 size mismatches" in message
    gdc.cross_check_manifest(files[:1], [gdc.ManifestRow("a", "n", "M1", 1, "validated")])  # md5 case-insensitive


def test_parse_manifest_tsv_sorts_rows_and_accepts_missing_trailing_newline() -> None:
    body = "id\tfilename\tmd5\tsize\tstate\nb\tf2.svs\tm2\t2\tvalidated\na\tf1.svs\tm1\t1\tvalidated"
    rows = gdc.parse_manifest_tsv(body.encode())
    assert [row.id for row in rows] == ["a", "b"]
    assert rows[0] == gdc.ManifestRow("a", "f1.svs", "m1", 1, "validated")
    with pytest.raises(GdcError) as raised:
        gdc.parse_manifest_tsv("id\tfilename\nx\ty\n")
    assert raised.value.code == "E_METADATA_INCONSISTENT"


# ------------------------------------------------------------------ open-access prohibition
def test_snapshot_requests_open_access_metadata_only_never_notes() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, _client(server) as client:
        gdc.fetch_metadata_snapshot(client, PROJECTS)
        requests = list(server.requests)
    assert not any("notes" in field for field in (*gdc.ANNOTATION_FIELDS, *gdc.FILE_FIELDS, *gdc.CASE_FIELDS))
    listing = [r for r in requests if r.path in {"/projects", "/files", "/cases", "/annotations"}]
    assert {r.path for r in listing} == {"/projects", "/files", "/cases", "/annotations"}
    for request in listing:
        assert "notes" not in request.body["fields"]
        assert request.method == "POST"
    files_request = next(r for r in listing if r.path == "/files")
    assert {"op": "in", "content": {"field": "access", "value": ["open"]}} in files_request.body["filters"]["content"]
    assert all(r.method != "HEAD" for r in requests)
    assert all(r.headers.get("user-agent") == gdc.USER_AGENT for r in requests)
    assert all(r.headers.get("accept-encoding") == "identity" for r in requests)


# ------------------------------------------------------------------ MockTransport helpers
FILE_ID = "0a1b2c3d-0000-4000-8000-0123456789ab"


def _mock_client(handler, *, sleeps: list[float] | None = None, **kwargs) -> gdc.GdcClient:
    record = sleeps if sleeps is not None else []
    return gdc.GdcClient(
        "https://gdc.example.test",
        transport=httpx.MockTransport(handler),
        sleep=record.append,
        **kwargs,
    )


def _listing(hits: list[dict], total: int | None = None) -> httpx.Response:
    return httpx.Response(
        200, json={"data": {"hits": hits, "pagination": {"total": len(hits) if total is None else total}}}
    )


# ------------------------------------------------------------------ filters
def test_dx_files_filter_matches_research_json() -> None:
    literal = {
        "op": "and",
        "content": [
            {"op": "in", "content": {"field": "cases.project.project_id", "value": ["TCGA-LUAD", "TCGA-LUSC"]}},
            {"op": "in", "content": {"field": "data_type", "value": ["Slide Image"]}},
            {"op": "in", "content": {"field": "experimental_strategy", "value": ["Diagnostic Slide"]}},
            {"op": "in", "content": {"field": "data_format", "value": ["SVS"]}},
            {"op": "in", "content": {"field": "access", "value": ["open"]}},
        ],
    }
    assert gdc.dx_files_filter(PROJECTS) == literal
    assert json.dumps(gdc.dx_files_filter(PROJECTS), sort_keys=True) == json.dumps(literal, sort_keys=True)


def test_cases_filter_uses_files_prefix() -> None:
    fields = [clause["content"]["field"] for clause in gdc.cases_filter(PROJECTS)["content"]]
    assert fields == [
        "project.project_id",
        "files.data_type",
        "files.experimental_strategy",
        "files.data_format",
        "files.access",
    ]
    annotation_fields = [c["content"]["field"] for c in gdc.annotations_filter(PROJECTS)["content"]]
    assert annotation_fields == ["project.project_id", "entity_type"]
    assert gdc.annotations_filter(PROJECTS)["content"][1]["content"]["value"] == ["case", "sample", "slide", "portion"]
    assert gdc.projects_filter(PROJECTS) == {"op": "in", "content": {"field": "project_id", "value": list(PROJECTS)}}


# ------------------------------------------------------------------ release guard
def test_parse_release() -> None:
    assert gdc.parse_release({"data_release_version": {"major": 46, "minor": 0}}) == "46.0"
    assert gdc.parse_release({"data_release": "Data Release 46.0 - August 10, 2026"}) == "46.0"
    assert gdc.parse_release({"data_release": "Data Release 47 - Later"}) == "47.0"
    assert gdc.parse_release(
        {"data_release": "Data Release 9.9", "data_release_version": {"major": 46, "minor": 1}}
    ) == "46.1"
    with pytest.raises(GdcError) as raised:
        gdc.parse_release({"tag": "8.5.0"})
    assert raised.value.code == "E_RELEASE_MISMATCH"


def test_check_release_mismatch_and_accept() -> None:
    status = {"data_release_version": {"major": 47, "minor": 0}}
    with pytest.raises(GdcError) as raised:
        gdc.check_release(status, expect="46.0")
    assert raised.value.code == "E_RELEASE_MISMATCH"
    assert "--accept-release 47.0" in raised.value.message
    assert gdc.check_release(status, expect="46.0", accept="47.0") == "47.0"
    assert gdc.check_release(status, expect="47.0") == "47.0"
    with pytest.raises(GdcError):
        gdc.check_release(status, expect="46.0", accept="48.0")
    assert gdc.check_release({"data_release_version": {"major": 46, "minor": 0}}) == "46.0"


# ------------------------------------------------------------------ Content-Range
def test_parse_content_range_with_and_without_bytes_prefix() -> None:
    expected = gdc.ContentRange(start=0, end=15, total=6382442)
    assert gdc.parse_content_range("0-15/6382442") == expected
    assert gdc.parse_content_range("bytes 0-15/6382442") == expected
    assert gdc.parse_content_range(" bytes 100-199/*  ") == gdc.ContentRange(100, 199, None)
    assert dataclasses.is_dataclass(expected) and expected.total == 6382442


@pytest.mark.parametrize("value", [None, "", "garbage", "bytes 15-0/100", "0-15", "bytes=0-15/100", "0-15/x", 7])
def test_parse_content_range_rejects_garbage(value) -> None:
    with pytest.raises(ValueError):
        gdc.parse_content_range(value)


# ------------------------------------------------------------------ manifest TSV
def test_manifest_tsv_parse() -> None:
    body = (
        "id\tfilename\tmd5\tsize\tstate\r\n"
        "b-2\tslide_b.svs\t" + "b" * 32 + "\t2000\tvalidated\r\n"
        "a-1\tslide_a.svs\t" + "a" * 32 + "\t1000\tvalidated\r\n"
    )
    rows = gdc.parse_manifest_tsv(body)
    assert rows == [
        gdc.ManifestRow("a-1", "slide_a.svs", "a" * 32, 1000, "validated"),
        gdc.ManifestRow("b-2", "slide_b.svs", "b" * 32, 2000, "validated"),
    ]
    with pytest.raises(dataclasses.FrozenInstanceError):
        rows[0].size = 5  # type: ignore[misc]


def test_manifest_tsv_sorted_and_trailing_newline_normalised() -> None:
    unsorted_without_newline = "id\tfilename\tmd5\tsize\tstate\nb\tf2.svs\tm2\t2\tvalidated\na\tf1.svs\tm1\t1\tvalidated"
    rows = gdc.parse_manifest_tsv(unsorted_without_newline)
    payload = gdc.manifest_tsv_bytes(rows)
    assert payload == b"id\tfilename\tmd5\tsize\tstate\na\tf1.svs\tm1\t1\tvalidated\nb\tf2.svs\tm2\t2\tvalidated\n"
    assert gdc.manifest_tsv_bytes(reversed(rows)) == payload  # input order never matters
    assert gdc.manifest_tsv_bytes(gdc.parse_manifest_tsv(payload)) == payload  # idempotent
    assert gdc.manifest_tsv_bytes([]) == b"id\tfilename\tmd5\tsize\tstate\n"
    assert not payload.endswith(b"\n\n") and b"\r" not in payload


def test_manifest_tsv_bytes_normalises_a_live_manifest_body() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, _client(server) as client:
        rows = client.manifest(row["id"] for row in cohort.manifest_rows)
    # The fake serves the GDC shape (unsorted, no trailing newline); the normal form is sorted + one newline.
    expected_lines = ["id\tfilename\tmd5\tsize\tstate"] + [
        f"{r['id']}\t{r['filename']}\t{r['md5']}\t{r['size']}\t{r['state']}"
        for r in sorted(cohort.manifest_rows, key=lambda r: r["id"])
    ]
    assert not cohort.manifest_tsv.endswith(b"\n")
    assert gdc.manifest_tsv_bytes(rows) == ("\n".join(expected_lines) + "\n").encode()


def test_md5_file_matches_hashlib(tmp_path) -> None:
    path = tmp_path / "blob.bin"
    chunk = bytes(range(256)) * 4096  # 1 MiB
    with path.open("wb") as handle:
        for _ in range(20):
            handle.write(chunk)
        handle.write(b"tail")
    expected = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
    assert path.stat().st_size > 20 * 2**20
    assert gdc.md5_file(path) == expected
    assert gdc.md5_file(str(path), chunk_bytes=1000) == expected
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert gdc.md5_file(empty) == "d41d8cd98f00b204e9800998ecf8427e"


# ------------------------------------------------------------------ headers, redirects, HEAD
def test_client_headers_user_agent_identity_encoding_never_head() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/status":
            return httpx.Response(200, json={"status": "OK"})
        if request.url.path == "/manifest":
            return httpx.Response(200, content=b"id\tfilename\tmd5\tsize\tstate\n")
        if request.url.path.startswith("/data/"):
            return httpx.Response(206, content=b"xx", headers={"Content-Range": "0-1/2"})
        return _listing([])

    with _mock_client(handler) as client:
        client.status()
        client.query("files", gdc.dx_files_filter(PROJECTS), gdc.FILE_FIELDS)
        client.manifest([FILE_ID])
        with client.stream_range(FILE_ID, start=1) as response:
            response.read()
    assert [r.method for r in seen] == ["GET", "POST", "POST", "GET"]
    assert all(r.method != "HEAD" for r in seen)
    for request in seen:
        assert request.headers["user-agent"] == "wsi-cancer-subtyping/1.0 (research; GDC open-access)"
        assert request.headers["accept-encoding"] == "identity"
    assert gdc.USER_AGENT == "wsi-cancer-subtyping/1.0 (research; GDC open-access)"


def test_redirects_are_not_followed() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://elsewhere.example.test/status"})

    with _mock_client(handler) as client, pytest.raises(GdcError) as raised:
        client.status()
    assert raised.value.code == "E_GDC_UNAVAILABLE"
    assert len(seen) == 1  # no retry and no hop


# ------------------------------------------------------------------ retries
def test_metadata_retries_then_unavailable() -> None:
    calls: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503, json={"message": "busy"})

    with _mock_client(handler, sleeps=sleeps) as client, pytest.raises(GdcError) as raised:
        client.status()
    assert raised.value.code == "E_GDC_UNAVAILABLE"
    assert sleeps == [5, 10, 20]
    assert len(calls) == 4


def test_metadata_503_then_200_succeeds_and_429_and_transport_errors_retry() -> None:
    script: list[object] = [
        httpx.Response(503),
        httpx.Response(429),
        httpx.ConnectError("reset"),
        httpx.Response(200, json={"status": "OK"}),
    ]
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step  # type: ignore[return-value]

    with _mock_client(handler, sleeps=sleeps) as client:
        assert client.status() == {"status": "OK"}
    assert sleeps == [5, 10, 20]
    assert script == []


def test_client_error_is_final_without_retry() -> None:
    sleeps: list[float] = []
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400, json={"message": "bad request"})

    with _mock_client(handler, sleeps=sleeps) as client, pytest.raises(GdcError) as raised:
        client.status()
    assert raised.value.code == "E_GDC_UNAVAILABLE"
    assert sleeps == [] and len(calls) == 1


# ------------------------------------------------------------------ stream_range
def test_stream_range_sends_range_and_rejects_unsafe_id() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(206, content=b"abc", headers={"Content-Range": "100-102/200"})

    with _mock_client(handler) as client:
        with client.stream_range(FILE_ID) as response:
            response.read()
        with client.stream_range(FILE_ID, start=100) as response:
            assert response.status_code == 206
            response.read()
        with client.stream_range(FILE_ID, start=100, end=102) as response:
            response.read()
        with client.stream_range(FILE_ID, end=15) as response:
            response.read()
        assert [r.headers.get("range") for r in seen] == [None, "bytes=100-", "bytes=100-102", "bytes=0-15"]
        assert all(r.url.path == f"/data/{FILE_ID}" for r in seen)

        before = len(seen)
        for unsafe in (FILE_ID.upper(), "../status", f"{FILE_ID}/x", "not-a-uuid", "", f"{FILE_ID}\n", f"{FILE_ID}?a=1"):
            with pytest.raises(GdcError) as raised, client.stream_range(unsafe):
                pass
            assert raised.value.code == "E_UNSAFE_NAME"
            assert unsafe == "" or unsafe not in raised.value.message
        assert len(seen) == before  # refused before any request
        with pytest.raises(ValueError):
            client.stream_range(FILE_ID, start=-1).__enter__()


def test_stream_range_against_live_fake_server() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, data = next(iter(cohort.file_bytes.items()))
    with FakeGdc(cohort) as server, _client(server) as client:
        with client.stream_range(file_id) as response:
            assert response.status_code == 200
            assert response.read() == data
        with client.stream_range(file_id, start=4) as response:
            assert response.status_code == 206
            assert gdc.parse_content_range(response.headers["Content-Range"]).start == 4
            assert response.read() == data[4:]
        requests = [r for r in server.requests if r.path.startswith("/data/")]
    assert [r.headers.get("range") for r in requests] == [None, "bytes=4-"]
    assert all(r.method == "GET" for r in requests)


# ------------------------------------------------------------------ base URL
def test_gdc_url_scheme_guard(monkeypatch) -> None:
    monkeypatch.delenv(gdc.GDC_URL_ENV, raising=False)
    with pytest.raises(ValueError):
        gdc.GdcClient("http://example.org")
    with pytest.raises(ValueError):
        gdc.GdcClient("ftp://127.0.0.1")
    with pytest.raises(ValueError):
        gdc.GdcClient("https://")
    for url in ("http://127.0.0.1:1234", "http://localhost:8080", "http://[::1]:9000", "https://api.gdc.cancer.gov"):
        with gdc.GdcClient(url) as client:
            assert client.base_url == url
    with gdc.GdcClient() as client:
        assert client.base_url == "https://api.gdc.cancer.gov"
    monkeypatch.setenv(gdc.GDC_URL_ENV, "http://127.0.0.1:4321/")
    with gdc.GdcClient() as client:
        assert client.base_url == "http://127.0.0.1:4321"
    with gdc.GdcClient("https://override.example.test") as client:
        assert client.base_url == "https://override.example.test"
    monkeypatch.setenv(gdc.GDC_URL_ENV, "http://example.org")
    with pytest.raises(ValueError):
        gdc.GdcClient()


def test_client_never_issues_head_and_follows_no_redirects_in_source() -> None:
    import inspect

    source = inspect.getsource(gdc)
    assert '"HEAD"' not in source and "'HEAD'" not in source
    assert source.count("follow_redirects=False") == 1
