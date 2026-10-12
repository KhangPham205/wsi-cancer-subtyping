"""Pin the behaviour of the shared synthetic GDC test doubles (Phase 6, 06-04).

Everything here is SYNTHETIC: ``gdc_fixtures`` and ``fake_gdc_server`` contain no real TCGA
identifier or GDC payload, and these tests only check that the doubles behave as the later
Phase 6 suites (selection, probe, downloader, QC, CLIs) rely on.
"""

from __future__ import annotations

import re

import httpx
from fake_gdc_server import FakeGdc
from gdc_fixtures import (
    PRESET_DR46_LIKE,
    PRESET_SMALL,
    SYNTHETIC_RELEASE,
    CohortSpec,
    make_cohort,
)

UUID_LOWER = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# ------------------------------------------------------------------ the generator (tracer)
def test_cohort_is_deterministic() -> None:
    first, second = make_cohort(PRESET_SMALL), make_cohort(PRESET_SMALL)
    assert first.files == second.files
    assert first.cases == second.cases
    assert first.annotations == second.annotations
    assert first.manifest_tsv == second.manifest_tsv
    assert first == second
    for hit in first.files:
        assert UUID_LOWER.match(hit["file_id"])
        assert UUID_LOWER.match(hit["cases"][0]["case_id"])
        assert hit["cases"][0]["submitter_id"].startswith("TCGA-Z")
    for case in first.cases:
        assert case["submitter_id"].startswith("TCGA-Z")


def test_status_marks_synthetic() -> None:
    status = make_cohort(PRESET_SMALL).status
    assert status["synthetic"] is True
    assert status["data_release"] == SYNTHETIC_RELEASE == "Data Release 0.0 - SYNTHETIC"


def test_served_bytes_match_manifest_md5_and_size() -> None:
    import hashlib

    cohort = make_cohort(PRESET_SMALL)
    assert {row["id"] for row in cohort.manifest_rows} == set(cohort.file_bytes)
    for row in cohort.manifest_rows:
        data = cohort.file_bytes[row["id"]]
        assert len(data) >= 256
        assert row["size"] == len(data)
        assert row["md5"] == hashlib.md5(data, usedforsecurity=False).hexdigest()


def test_empty_cohort_has_no_files_and_header_only_manifest() -> None:
    cohort = make_cohort(CohortSpec(sites=()))
    assert cohort.files == [] and cohort.cases == [] and cohort.headers == {}
    assert cohort.manifest_tsv == b"id\tfilename\tmd5\tsize\tstate"
    assert cohort.expected["by_file"] == {}


# ------------------------------------------------------------------ the fake server (tracer)
def _post(client: httpx.Client, endpoint: str, payload: dict) -> dict:
    response = client.post(f"/{endpoint}", json=payload)
    assert response.status_code == 200
    return response.json()["data"]


def test_fake_server_paginates_and_reports_total() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort) as server, httpx.Client(base_url=server.url) as client:
        assert client.get("/status").json() == cohort.status
        seen: list[str] = []
        start, total = 0, None
        while total is None or start < total:
            page = _post(client, "files", {"size": 3, "from": start})
            total = page["pagination"]["total"]
            assert page["pagination"]["from"] == start
            assert page["pagination"]["count"] == len(page["hits"]) <= 3
            seen += [hit["file_id"] for hit in page["hits"]]
            start += 3
        assert total == len(cohort.files)
        assert sorted(seen) == sorted(hit["file_id"] for hit in cohort.files)
        assert len(set(seen)) == len(seen)
        for endpoint, expected in (
            ("cases", cohort.cases),
            ("annotations", cohort.annotations),
            ("projects", cohort.projects),
        ):
            data = _post(client, endpoint, {"size": 2000, "from": 0})
            assert data["pagination"]["total"] == len(expected) == len(data["hits"])
        recorded = [r for r in server.requests if r.method == "POST" and r.path == "/files"]
        assert recorded and recorded[0].body == {"size": 3, "from": 0}


def test_short_pagination_reports_a_larger_total_than_it_serves() -> None:
    cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(cohort, short_pagination={"files"}) as server:
        with httpx.Client(base_url=server.url) as client:
            data = _post(client, "files", {"size": 2000, "from": 0})
            assert data["pagination"]["total"] == len(cohort.files) + 1
            assert len(data["hits"]) == len(cohort.files)
            assert _post(client, "files", {"size": 2000, "from": len(cohort.files)})["hits"] == []
            cases = _post(client, "cases", {"size": 2000, "from": 0})
            assert cases["pagination"]["total"] == len(cases["hits"])


def test_unavailable_server_answers_503_everywhere() -> None:
    with FakeGdc(make_cohort(PRESET_SMALL), unavailable=True) as server:
        with httpx.Client(base_url=server.url) as client:
            assert client.get("/status").status_code == 503
            assert client.post("/files", json={"size": 1}).status_code == 503


def test_dr46_like_files_are_served_over_http_in_one_page() -> None:
    cohort = make_cohort(PRESET_DR46_LIKE)
    with FakeGdc(cohort) as server, httpx.Client(base_url=server.url) as client:
        data = _post(client, "files", {"size": 2000, "from": 0})
        assert data["pagination"]["total"] == len(cohort.files) == len(data["hits"])
