"""Pin the behaviour of the shared synthetic GDC test doubles (Phase 6, 06-04).

Everything here is SYNTHETIC: ``gdc_fixtures`` and ``fake_gdc_server`` contain no real TCGA
identifier or GDC payload, and these tests only check that the doubles behave as the later
Phase 6 suites (selection, probe, downloader, QC, CLIs) rely on.
"""

from __future__ import annotations

import hashlib
import re

import httpx
import pytest
from fake_gdc_server import FakeGdc
from gdc_fixtures import (
    HEADER_KEYS,
    PRESET_DR46_LIKE,
    PRESET_SMALL,
    SYNTHETIC_RELEASE,
    CohortSpec,
    make_cohort,
)

UNSAFE_FILE_ID = "../../etc"  # the one deliberately non-UUID file id (D-13a trap)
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
        if hit["file_id"] != UNSAFE_FILE_ID:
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


# ------------------------------------------------------------------ the traps (Task 2)
# Every trap the builder must handle, with its exact expected outcome (D-09..D-15, D-17).
# Each value is the outcome of the trap's own file after the metadata stage (D-10 reason code).
EXPECTED_TRAP_OUTCOMES = {
    "swapped_tss": "eligible",
    "multi_slide_sample": "eligible",
    "dx10_file": "X_EXTRA_SLIDE",
    "non_primary_diagnosis": "eligible",
    "morph_outside": "X_MORPH",
    "mixed_morph": "X_MORPH",
    "not_reported": "X_MORPH",
    "mimic": "X_METASTASIS_MIMIC",
    "recurrent": "X_SAMPLE_TYPE",
    "not_dx": "X_NOT_DX",
    "filename_inconsistent": "X_META_INCOMPLETE",
    "two_primary": "X_META_INCOMPLETE",
    "missing_tss_name": "X_META_INCOMPLETE",
    "annot_neoadjuvant": "X_ANNOT",
    "annot_unacceptable": "X_ANNOT",
    "annot_acceptable": "eligible",
    "annot_keep": "eligible",
    "annot_redaction": "X_ANNOT",
    "annot_consent": "X_ANNOT",
    "two_dx_files": "eligible",
    "two_dx_files_extra": "X_EXTRA_SLIDE",
    "dx_tie": "eligible",
    "dx_tie_extra": "X_EXTRA_SLIDE",
    "unsafe_dotdot_name": "X_UNSAFE_NAME",
    "unsafe_slash_name": "X_UNSAFE_NAME",
    "unsafe_backslash_name": "X_UNSAFE_NAME",
    "unsafe_double_dot_name": "X_UNSAFE_NAME",
    "unsafe_leading_dot_name": "X_UNSAFE_NAME",
    "unsafe_file_id": "X_UNSAFE_NAME",
    "single_class_site": "X_SITE_SINGLE_CLASS",
}
D10_CODES = {
    "X_UNSAFE_NAME",
    "X_META_INCOMPLETE",
    "X_SAMPLE_TYPE",
    "X_NOT_DX",
    "X_MORPH",
    "X_METASTASIS_MIMIC",
    "X_ANNOT",
    "X_EXTRA_SLIDE",
    "X_SITE_SINGLE_CLASS",
}
LONG_UNACCEPTABLE = "History of unacceptable prior treatment related to a prior/other malignancy"
LONG_ACCEPTABLE = "History of acceptable prior treatment related to a prior/other malignancy"


def _file_hit(cohort, file_id: str) -> dict:
    return next(hit for hit in cohort.files if hit["file_id"] == file_id)


def _annotations_of(cohort, trap: str) -> list[dict]:
    barcode = cohort.expected["trap_patient"][trap]
    return [a for a in cohort.annotations if a["case_submitter_id"] == barcode]


def test_cohort_traps_present() -> None:
    cohort = make_cohort(PRESET_SMALL)
    for name, outcome in EXPECTED_TRAP_OUTCOMES.items():
        assert name in cohort.traps, name
        assert cohort.expected["by_trap"][name] == outcome, name
        assert cohort.expected["by_file"][cohort.traps[name]] == outcome, name
        assert name in cohort.expected["trap_patient"], name

    # one sample lists the DX1, DX2 and DX10 slides; the file for DX10 is its own record
    sample = _file_hit(cohort, cohort.traps["multi_slide_sample"])["cases"][0]["samples"][0]
    listed = [s["submitter_id"] for p in sample["portions"] for s in p["slides"]]
    assert [name.rsplit("-", 1)[1] for name in listed] == ["DX1", "DX2", "DX10"]
    dx10 = _file_hit(cohort, cohort.traps["dx10_file"])
    assert dx10["cases"][0]["submitter_id"] == cohort.expected["trap_patient"]["multi_slide_sample"]
    assert ".DX10." in dx10["file_name"] or "-DX10." in dx10["file_name"]

    # the six unsafe identities of D-13a
    unsafe_names = {
        "unsafe_dotdot_name": "../x.svs",
        "unsafe_slash_name": "a/b.svs",
        "unsafe_backslash_name": "a\\b.svs",
        "unsafe_double_dot_name": "x..svs",
        "unsafe_leading_dot_name": ".x.svs",
    }
    for name, file_name in unsafe_names.items():
        assert _file_hit(cohort, cohort.traps[name])["file_name"] == file_name
    assert cohort.traps["unsafe_file_id"] == UNSAFE_FILE_ID
    assert _file_hit(cohort, UNSAFE_FILE_ID)["file_id"] == UNSAFE_FILE_ID

    # swapped TSS: a LUAD case whose barcode TSS code belongs to a LUSC site
    swapped = _file_hit(cohort, cohort.traps["swapped_tss"])["cases"][0]
    assert swapped["project"]["project_id"] == "TCGA-LUAD"
    assert cohort.expected["class_of_file"][cohort.traps["swapped_tss"]] == "LUAD"
    lusc_codes = {
        c["tissue_source_site"]["code"]
        for c in cohort.cases
        if c["project"]["project_id"] == "TCGA-LUSC"
    }
    assert swapped["submitter_id"].split("-")[1] in lusc_codes

    # the two long history spellings stay distinct, and the Redaction classification is present
    assert LONG_UNACCEPTABLE.startswith("History of unacceptable")
    unacceptable = _annotations_of(cohort, "annot_unacceptable")
    acceptable = _annotations_of(cohort, "annot_acceptable")
    assert [a["category"] for a in unacceptable] == [LONG_UNACCEPTABLE]
    assert [a["category"] for a in acceptable] == [LONG_ACCEPTABLE]
    assert [a["classification"] for a in _annotations_of(cohort, "annot_redaction")] == [
        "Redaction"
    ]
    assert [a["category"] for a in _annotations_of(cohort, "annot_keep")] == ["Prior malignancy"]
    assert "consent" in _annotations_of(cohort, "annot_consent")[0]["category"].lower()

    # the other trap payload details
    recurrent = _file_hit(cohort, cohort.traps["recurrent"])["cases"][0]["samples"][0]
    assert recurrent["sample_type"] == "Recurrent Tumor"
    assert recurrent["submitter_id"].endswith("-02Z")
    not_dx = _file_hit(cohort, cohort.traps["not_dx"])["cases"][0]["samples"][0]
    assert not_dx["preservation_method"] == "OCT"
    two_primary = [
        c
        for c in cohort.cases
        if c["submitter_id"] == cohort.expected["trap_patient"]["two_primary"]
    ][0]
    assert sum(d["diagnosis_is_primary_disease"] for d in two_primary["diagnoses"]) == 2
    non_primary = [
        c
        for c in cohort.cases
        if c["submitter_id"] == cohort.expected["trap_patient"]["non_primary_diagnosis"]
    ][0]
    assert [d["diagnosis_is_primary_disease"] for d in non_primary["diagnoses"]].count(False) >= 1
    missing = [
        c
        for c in cohort.cases
        if c["submitter_id"] == cohort.expected["trap_patient"]["missing_tss_name"]
    ][0]
    assert not missing["tissue_source_site"].get("name")
    inconsistent = _file_hit(cohort, cohort.traps["filename_inconsistent"])
    slide = inconsistent["cases"][0]["samples"][0]["portions"][0]["slides"][0]["submitter_id"]
    assert not inconsistent["file_name"].startswith(slide)

    # morphologies
    morph = {
        name: next(
            c for c in cohort.cases if c["submitter_id"] == cohort.expected["trap_patient"][name]
        )["diagnoses"][0]["morphology"]
        for name in ("morph_outside", "mixed_morph", "not_reported", "mimic")
    }
    assert morph == {
        "morph_outside": "8070/3",
        "mixed_morph": "8560/3",
        "not_reported": "Not Reported",
        "mimic": "8490/3",
    }

    # DX ties: same DX index twice; the smaller file_name is kept and is NOT the smaller file id
    kept, dropped = (_file_hit(cohort, cohort.traps[k]) for k in ("dx_tie", "dx_tie_extra"))
    assert kept["file_name"] < dropped["file_name"]
    assert kept["file_id"] > dropped["file_id"]
    assert "-DX1." in kept["file_name"] and "-DX1." in dropped["file_name"]


def test_institution_traps_present() -> None:
    cohort = make_cohort(PRESET_SMALL)
    names = {
        case["tissue_source_site"]["name"]
        for case in cohort.cases
        if case["tissue_source_site"].get("name")
    }
    for expected_name in (
        "Fox Chase",
        "Fox Chase Cancer Center",
        "Ontario Institute for Cancer Research (OICR)",
        "OICR",
        "St Joseph's",
        "St. Joseph's",
        "Mayo Clinic - Rochester",
        "Washington University - Mayo Clinic",
    ):
        assert expected_name in names, expected_name
    assert any(len(name) > 48 for name in names)
    canonical = cohort.expected["canonical_institution"]
    assert canonical["Fox Chase"] == canonical["Fox Chase Cancer Center"]
    assert canonical["OICR"] == canonical["Ontario Institute for Cancer Research (OICR)"]
    assert canonical["St Joseph's"] == canonical["St. Joseph's"]
    assert canonical["Mayo Clinic - Rochester"] != canonical["Washington University - Mayo Clinic"]
    # each alias pair is single-class per spelling but dual-class once merged
    luad_names = {
        c["tissue_source_site"]["name"]
        for c in cohort.cases
        if c["project"]["project_id"] == "TCGA-LUAD"
    }
    lusc_names = {
        c["tissue_source_site"].get("name")
        for c in cohort.cases
        if c["project"]["project_id"] == "TCGA-LUSC"
    }
    assert "Fox Chase" in luad_names and "Fox Chase" not in lusc_names
    assert "Fox Chase Cancer Center" in lusc_names and "Fox Chase Cancer Center" not in luad_names
    eligible = cohort.expected["eligible_by_site"]
    assert eligible[canonical["Fox Chase"]] == {"LUAD": 1, "LUSC": 1}


def test_expected_outcomes_are_complete() -> None:
    cohort = make_cohort(PRESET_SMALL)
    by_file = cohort.expected["by_file"]
    assert set(by_file) == {hit["file_id"] for hit in cohort.files}
    assert set(by_file.values()) <= D10_CODES | {"eligible"}
    eligible_by_site = cohort.expected["eligible_by_site"]
    assert eligible_by_site["Synthetic Beta Hospital"] == {"LUAD": 3, "LUSC": 3}
    assert eligible_by_site["Synthetic Alpha Medical Center"] == {"LUAD": 5, "LUSC": 5}
    # a single-class site keeps its patients through the metadata stage but ends at the frame
    single = [s for s, c in eligible_by_site.items() if c["LUAD"] == 0 or c["LUSC"] == 0]
    assert single
    for site in single:
        files = [f for f, name in cohort.expected["site_of_file"].items() if name == site]
        assert files
        assert {by_file[f] for f in files} == {"X_SITE_SINGLE_CLASS"}
    # unknown annotation categories appear only on request, and then fail the whole build
    assert cohort.expected["unknown_categories"] == []
    unknown = make_cohort(CohortSpec(sites=PRESET_SMALL.sites, include_unknown_annotation=True))
    assert unknown.expected["unknown_categories"] == ["Synthetic novel category"]
    assert "annot_unknown" in unknown.traps
    assert unknown.expected["by_trap"]["annot_unknown"] == "E_UNKNOWN_ANNOTATION_CATEGORY"
    assert "annot_unknown" not in cohort.traps
    # without traps the cohort is clean
    clean = make_cohort(CohortSpec(sites=PRESET_SMALL.sites, include_traps=False))
    assert clean.traps == {} and clean.annotations == []
    assert set(clean.expected["by_file"].values()) <= {"eligible", "X_SITE_SINGLE_CLASS"}


def test_manifest_tsv_unsorted_without_trailing_newline() -> None:
    cohort = make_cohort(PRESET_SMALL)
    body = cohort.manifest_tsv
    assert not body.endswith(b"\n")
    lines = body.decode("utf-8").split("\n")
    assert lines[0] == "id\tfilename\tmd5\tsize\tstate"
    ids = [line.split("\t")[0] for line in lines[1:]]
    assert len(ids) == len(cohort.files) and set(ids) == {h["file_id"] for h in cohort.files}
    assert ids != sorted(ids)


def test_headers_cover_every_file_and_use_d17_keys() -> None:
    cohort = make_cohort(PRESET_SMALL)
    assert set(cohort.headers) == {hit["file_id"] for hit in cohort.files}
    for file_id, record in cohort.headers.items():
        assert tuple(record) == HEADER_KEYS
        assert record["gdc_file_id"] == file_id
    mirax = cohort.headers[cohort.traps["mirax"]]
    assert mirax["compression"] == "J2K"
    assert mirax["app_mag"] == 20 and mirax["mpp"] == 0.2325
    assert mirax["mirax_converted"] is True and mirax["appmag_mpp_mismatch"] is True
    assert cohort.headers[cohort.traps["no_mpp"]]["mpp"] is None
    assert cohort.headers[cohort.traps["mpp_range"]]["mpp"] == 0.35
    error = cohort.headers[cohort.traps["header_error"]]
    assert error["status"] == "error" and error["error_code"] == "E_RANGE_UNSUPPORTED"
    kinds = [record["mpp"] for record in cohort.headers.values()]
    assert 0.2520 in kinds and 0.5005 in kinds
    outcomes = cohort.expected["header_outcome"]
    assert outcomes[cohort.traps["no_mpp"]] == "X_QC_NO_MPP"
    assert outcomes[cohort.traps["mpp_range"]] == "X_QC_MPP_RANGE"
    assert outcomes[cohort.traps["header_error"]] == "X_QC_HEADER"
    assert outcomes[cohort.traps["mirax"]] == "ok"
    # header outcomes exist exactly for the files that survive the metadata stage
    assert set(outcomes) == {f for f, o in cohort.expected["by_file"].items() if o == "eligible"}


def test_dr46_like_preset_shape() -> None:
    from collections import Counter

    cohort = make_cohort(PRESET_DR46_LIKE)
    eligible = cohort.expected["eligible_by_site"]
    assert len(eligible) == 28
    assert all(c["LUAD"] > 0 and c["LUSC"] > 0 for c in eligible.values())
    pairs = Counter(min(c["LUAD"], c["LUSC"]) for c in eligible.values())
    assert dict(pairs) == {6: 1, 4: 20, 2: 4, 1: 3}
    assert cohort.traps == {} and cohort.annotations == []


# ------------------------------------------------------------------ /data, faults, helper (Task 3)
def _md5_hex(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _first_file(cohort) -> tuple[str, bytes]:
    file_id = cohort.files[0]["file_id"]
    return file_id, cohort.file_bytes[file_id]


def test_fake_server_range_206_without_bytes_prefix_and_content_md5() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, data = _first_file(cohort)
    size = len(data)
    manifest_md5 = next(r["md5"] for r in cohort.manifest_rows if r["id"] == file_id)
    with FakeGdc(cohort) as server, httpx.Client(base_url=server.url) as client:
        resumed = client.get(f"/data/{file_id}", headers={"Range": "bytes=5-"})
        assert resumed.status_code == 206
        assert resumed.headers["Content-Range"] == f"5-{size - 1}/{size}"
        assert not resumed.headers["Content-Range"].startswith("bytes")
        assert resumed.headers["Content-MD5"] == manifest_md5 == _md5_hex(data)
        assert resumed.headers["Content-Length"] == str(size - 5)
        assert resumed.content == data[5:]

        head = client.get(f"/data/{file_id}", headers={"Range": "bytes=0-15"})
        assert head.status_code == 206
        assert head.headers["Content-Range"] == f"0-15/{size}"
        assert head.content == data[:16]

        last = client.get(f"/data/{file_id}", headers={"Range": f"bytes={size - 1}-"})
        assert last.status_code == 206
        assert last.headers["Content-Range"] == f"{size - 1}-{size - 1}/{size}"
        assert last.content == data[-1:]

        clamped = client.get(f"/data/{file_id}", headers={"Range": f"bytes=10-{size + 500}"})
        assert clamped.headers["Content-Range"] == f"10-{size - 1}/{size}"

        whole = client.get(f"/data/{file_id}")
        assert whole.status_code == 200
        assert whole.content == data
        assert whole.headers["Content-MD5"] == manifest_md5
        assert "Content-Range" not in whole.headers


def test_fake_server_416_past_end_and_head_400() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, data = _first_file(cohort)
    with FakeGdc(cohort) as server, httpx.Client(base_url=server.url) as client:
        past = client.get(f"/data/{file_id}", headers={"Range": f"bytes={len(data)}-"})
        assert past.status_code == 416
        assert past.json() == {"message": "unsatisfiable range"}
        assert "Content-Range" not in past.headers
        assert client.head(f"/data/{file_id}").status_code == 400
        missing = client.get("/data/00000000-0000-5000-8000-000000000000")
        assert missing.status_code == 404
        assert "message" in missing.json()


def test_fake_server_faults() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, data = _first_file(cohort)
    size = len(data)
    faults = {file_id: ["429", "reset:100", "ignore_range"]}
    with FakeGdc(cohort, faults=faults) as server, httpx.Client(base_url=server.url) as client:
        url = f"/data/{file_id}"
        range_headers = {"Range": "bytes=0-"}
        assert client.get(url, headers=range_headers).status_code == 429

        received = 0
        with pytest.raises(httpx.TransportError):
            with client.stream("GET", url, headers=range_headers) as response:
                for piece in response.iter_raw(32):
                    received += len(piece)
        assert 0 < received <= 100

        ignored = client.get(url, headers=range_headers | {"Range": "bytes=7-"})
        assert ignored.status_code == 200
        assert ignored.content == data
        assert "Content-Range" not in ignored.headers

        # the faults are used up: normal behaviour resumes
        normal = client.get(url, headers={"Range": "bytes=7-"})
        assert normal.status_code == 206 and normal.content == data[7:]

    single = {
        "404": (404, None),
        "410": (410, None),
        "503": (503, None),
        "wrong_offset": (206, None),
        "drift_total": (206, None),
        "drift_md5": (206, None),
        "corrupt:3": (200, None),
    }
    with FakeGdc(cohort, faults={file_id: list(single)}) as server:
        with httpx.Client(base_url=server.url) as client:
            url = f"/data/{file_id}"
            for fault, (status, _) in single.items():
                if fault == "corrupt:3":
                    response = client.get(url)
                else:
                    response = client.get(url, headers={"Range": "bytes=5-"})
                assert response.status_code == status, fault
                if fault in ("404", "410", "503"):
                    assert "message" in response.json(), fault
                elif fault == "wrong_offset":
                    assert response.headers["Content-Range"] == f"6-{size - 1}/{size}"
                    assert response.content == data[6:]
                elif fault == "drift_total":
                    assert response.headers["Content-Range"] == f"5-{size - 1}/{size + 1}"
                    assert response.content == data[5:]
                elif fault == "drift_md5":
                    assert response.headers["Content-MD5"] != _md5_hex(data)
                    assert len(response.headers["Content-MD5"]) == 32
                    assert response.content == data[5:]
                else:
                    corrupted = bytearray(data)
                    corrupted[3] ^= 0xFF
                    assert response.content == bytes(corrupted)
                    assert response.content != data
                    # the advertised MD5 stays the whole-file MD5 of the clean bytes
                    assert response.headers["Content-MD5"] == _md5_hex(data)
            assert client.get(url).content == data


def test_data_requests_are_recorded_with_range_and_accept_encoding() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, _ = _first_file(cohort)
    with FakeGdc(cohort, faults={file_id: ["429"]}) as server:
        with httpx.Client(base_url=server.url) as client:
            client.get(
                f"/data/{file_id}",
                headers={"Range": "bytes=1-", "Accept-Encoding": "identity"},
            )
            client.get(f"/data/{file_id}", headers={"Range": "bytes=2-"})
        data_requests = [r for r in server.requests if r.path == f"/data/{file_id}"]
        assert [r.status for r in data_requests] == [429, 206]
        assert data_requests[0].headers["range"] == "bytes=1-"
        assert data_requests[0].headers["accept-encoding"] == "identity"
        assert data_requests[1].headers["range"] == "bytes=2-"


def test_unavailable_server_also_refuses_data_and_manifest() -> None:
    cohort = make_cohort(PRESET_SMALL)
    file_id, _ = _first_file(cohort)
    with FakeGdc(cohort, unavailable=True) as server:
        with httpx.Client(base_url=server.url) as client:
            assert client.get(f"/data/{file_id}").status_code == 503
            assert client.post("/manifest", json={"ids": [file_id]}).status_code == 503


def test_manifest_endpoint_returns_requested_ids_unsorted() -> None:
    cohort = make_cohort(PRESET_SMALL)
    wanted = sorted(hit["file_id"] for hit in cohort.files)[:12]
    with FakeGdc(cohort) as server, httpx.Client(base_url=server.url) as client:
        response = client.post("/manifest", json={"ids": wanted})
        assert response.status_code == 200
        body = response.content
        assert not body.endswith(b"\n")
        lines = body.decode("utf-8").split("\n")
        assert lines[0] == "id\tfilename\tmd5\tsize\tstate"
        rows = [line.split("\t") for line in lines[1:]]
        ids = [row[0] for row in rows]
        assert sorted(ids) == wanted and len(ids) == len(wanted)
        assert ids != sorted(ids)
        by_id = {r["id"]: r for r in cohort.manifest_rows}
        for file_id, filename, md5, size, state in rows:
            assert (filename, md5, int(size)) == (
                by_id[file_id]["filename"],
                by_id[file_id]["md5"],
                by_id[file_id]["size"],
            )
            assert state == "validated"
        everything = client.post("/manifest", json={"ids": [h["file_id"] for h in cohort.files]})
        assert everything.content == cohort.manifest_tsv


def test_mock_transport_streaming_helper() -> None:
    from fake_gdc_server import streaming_response

    body = b"x" * 20000

    def handler(request: httpx.Request) -> httpx.Response:
        return streaming_response(206, body, headers={"Content-Range": "0-19999/20000"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with client.stream("GET", "http://gdc.test/data/x") as response:
            assert response.status_code == 206
            assert response.headers["Content-Range"] == "0-19999/20000"
            pieces = list(response.iter_raw(4096))
        assert b"".join(pieces) == body
        assert len(pieces) >= 4 and max(map(len, pieces)) <= 4096

    def failing(request: httpx.Request) -> httpx.Response:
        return streaming_response(200, body, chunk=1000, fail_after=5000)

    with httpx.Client(transport=httpx.MockTransport(failing)) as client:
        # un-rechunked: exactly the first 5000 bytes arrive, then the drop
        received = 0
        with pytest.raises(httpx.ReadError):
            with client.stream("GET", "http://gdc.test/data/x") as response:
                for piece in response.iter_raw():
                    received += len(piece)
        assert received == 5000
        # re-chunked to 4096: the partial last chunk is lost with the error, as on a real socket
        received = 0
        with pytest.raises(httpx.TransportError):
            with client.stream("GET", "http://gdc.test/data/x") as response:
                for piece in response.iter_raw(4096):
                    received += len(piece)
        assert 0 < received <= 5000
