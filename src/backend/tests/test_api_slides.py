"""API: health, slide listing, metadata, error handling."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

from tests.conftest import make_corrupt_svs


def test_health(client) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["openslide_version"] is not None
    assert isinstance(body["slides_count"], int)
    assert "data_dir" not in body  # HYG-03 / D-15: no host path in /api/health
    assert isinstance(body["app_version"], str) and body["app_version"]
    assert body["data_dir_ok"] is True
    assert set(body) == {"status", "openslide_version", "slides_count", "app_version", "data_dir_ok"}


def test_health_reports_app_version(client) -> None:
    body = client.get("/api/health").json()
    assert body["app_version"] == metadata.version("wsi-backend")


def test_health_data_dir_ok_false_when_dir_missing(data_dir: Path, client) -> None:
    data_dir.rmdir()
    body = client.get("/api/health").json()
    assert body["data_dir_ok"] is False
    assert body["slides_count"] == 0
    assert str(data_dir) not in str(body)


def test_list_slides_empty(data_dir: Path, client) -> None:
    resp = client.get("/api/slides")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_slides_with_wsi(client, wsi_path) -> None:
    resp = client.get("/api/slides")
    assert resp.status_code == 200
    slides = resp.json()
    assert len(slides) == 1
    s = slides[0]
    assert s["slide_id"].startswith("slide_")
    assert s["display_name"] == "sample"
    assert s["file_size_bytes"] > 0
    assert s["status"] == "ready"


def test_metadata_schema(client, wsi_path, slide_id) -> None:
    resp = client.get(f"/api/slides/{slide_id}")
    assert resp.status_code == 200
    m = resp.json()
    assert m["slide_id"] == slide_id
    assert m["width"] == 4096 and m["height"] == 4096
    assert m["level_count"] >= 1
    assert m["level_dimensions"][0] == [4096, 4096]
    assert len(m["level_downsamples"]) == m["level_count"]
    assert m["dzi_url"] == f"/api/slides/{slide_id}/slide.dzi"
    # mpp / objective_power may be null for generic TIFFs — must be null or float.
    for k in ("mpp_x", "mpp_y", "objective_power"):
        assert m[k] is None or isinstance(m[k], (int, float))


def test_metadata_unknown_slide(client) -> None:
    resp = client.get("/api/slides/slide_nope0000000000")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "slide_not_found"


def test_metadata_corrupt(client, data_dir: Path) -> None:
    make_corrupt_svs(data_dir / "broken.svs")
    resp = client.get("/api/slides")
    sid = resp.json()[0]["slide_id"]
    r = client.get(f"/api/slides/{sid}")
    assert r.status_code in (422, 500)
    assert r.json()["error"]["code"] in ("slide_unsupported", "slide_corrupted")


def test_list_slides_marks_development_cohort(client, data_dir: Path) -> None:
    """Slides in the dev selection manifest are tagged; nothing identifying leaks into the payload."""
    gid = "11111111-2222-3333-4444-555555555555"
    name = "TCGA-BB-BBBB-01Z-00-DX1.aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.svs"
    cohort_file = data_dir / "tcga_nsclc" / "slides" / gid / name
    cohort_file.parent.mkdir(parents=True)
    cohort_file.write_bytes(b"fake svs bytes for stat-only discovery")
    (data_dir / "sample.tif").write_bytes(b"fake tif bytes")
    (data_dir / "tcga_nsclc" / "manifest").mkdir(parents=True, exist_ok=True)
    (data_dir / "tcga_nsclc" / "manifest" / "selection_v1.csv").write_text(
        "patient_id,class_label,site_id,split,fold,gdc_file_id,file_name\n"
        f"TCGA-BB-BBBB,LUAD,synthetic_site,train,1,{gid},{name}\n",
        encoding="utf-8",
    )
    resp = client.get("/api/slides")
    assert resp.status_code == 200
    slides = {s["display_name"]: s for s in resp.json()}
    assert len(slides) == 2
    by_id = {s["slide_id"]: s for s in resp.json()}
    from wsi_ai.slide_identity import compute_slide_id

    cohort_id = compute_slide_id(f"tcga_nsclc/slides/{gid}/{name}")
    assert by_id[cohort_id]["cohort_partition"] == "development"
    for sid, summary in by_id.items():
        if sid != cohort_id:
            assert summary["cohort_partition"] is None
    body = resp.text
    assert gid not in body and name not in body and "TCGA-BB-BBBB" not in body


def test_list_slides_cohort_partition_none_without_manifest(client, data_dir: Path, wsi_path) -> None:
    (s,) = client.get("/api/slides").json()
    assert s["cohort_partition"] is None
