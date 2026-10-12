"""GDC client and metadata snapshot (Phase 6, 06-06).

Everything here is SYNTHETIC: the tracer tests query a live ``FakeGdc`` (a stdlib HTTP server on
127.0.0.1 serving ``gdc_fixtures`` payloads).  No test touches the real GDC and none of them says
anything about the real cohort.
"""

from __future__ import annotations

import dataclasses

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
