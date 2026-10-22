"""DATA-06 API part: TCGA barcodes, GDC UUIDs and file names never reach an API body.

SYNTHETIC identifiers only ("TCGA-Z9-A001" is not an assigned tissue-source site).
D-49: the registry shows ``TCGA slide <8 hex>``; D-50: every GET route is scanned.
"""

from __future__ import annotations

import re
from pathlib import Path

from wsi_ai.privacy import scan_public_payload

from tests.conftest import make_corrupt_svs, make_pyramidal_tiff

UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"
BARCODE = "TCGA-Z9-A001"
TCGA_FILE_NAME = f"{BARCODE}-01Z-00-DX1.{UUID.upper()}.tif"
CORRUPT_UUID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
CORRUPT_FILE_NAME = f"TCGA-Z9-A002-01Z-00-DX1.{CORRUPT_UUID.upper()}.svs"


def make_tcga_fixture(data_dir: Path) -> Path:
    """Synthetic slide in the final Phase 6 layout: ``tcga_nsclc/slides/<uuid>/<barcode>.<UUID>.tif``."""
    slide_dir = data_dir / "tcga_nsclc" / "slides" / UUID
    slide_dir.mkdir(parents=True)
    return make_pyramidal_tiff(slide_dir / TCGA_FILE_NAME, base=1024, num_levels=3)


def test_tcga_display_name_redacted_in_list_and_metadata(data_dir: Path, client) -> None:
    make_tcga_fixture(data_dir)
    listing = client.get("/api/slides")
    assert listing.status_code == 200
    slides = listing.json()
    assert len(slides) == 1
    slide_id = slides[0]["slide_id"]
    assert slides[0]["display_name"] == f"TCGA slide {slide_id[6:14]}"

    meta = client.get(f"/api/slides/{slide_id}")
    assert meta.status_code == 200
    assert meta.json()["display_name"] == f"TCGA slide {slide_id[6:14]}"

    assert scan_public_payload(listing.json()) == []
    assert scan_public_payload(meta.json()) == []
    for text in (listing.text, meta.text):
        assert BARCODE.lower() not in text.lower()
        assert UUID not in text.lower()
        assert TCGA_FILE_NAME.lower() not in text.lower()


def test_non_tcga_names_unchanged(data_dir: Path, client) -> None:
    make_pyramidal_tiff(data_dir / "sample-a.tif", base=1024, num_levels=3)
    make_tcga_fixture(data_dir)
    names = [s["display_name"] for s in client.get("/api/slides").json()]
    assert len(names) == 2
    assert names[0] == "sample-a"  # plain stem, and it sorts before the redacted name
    assert names[1].startswith("TCGA slide ")


# --------------------------------------------------------------------------- D-50: every GET route
# RESEARCH C3 blind spot: the five routers are included with prefix "/api" and ``app.routes`` does NOT
# flatten them on this FastAPI version, so a test walking ``app.routes`` would scan almost nothing and
# still pass.  The OpenAPI document lists every GET path, so it is the enumeration source here.
PARAM_PATTERN = re.compile(r"\{(\w+)\}")
UNKNOWN_IDS = {
    "slide_id": "slide_0000000000000000",
    "mask_id": "mask_0000000000000000",
    "extraction_id": "ext_0000000000000000",
    "feature_id": "feat_0000000000000000",
    "inference_id": "inf_0000000000000000",
    "job_id": "job_0000000000000000",
    "model_id": "unknown_model_0",
    "patch_id": "0",
    "patch_index": "0",
    "level": "0",
    "tile": "0_0",
    # Phase 14 (14-02): assistant opaque ids (well-formed, unknown).
    "insight_id": "ins_0000000000000000",
    "qa_id": "qa_0000000000000000",
    "conversation_id": "conv_0000000000000000",
    "index_id": "idx_0000000000000000",
    "chunk_id": "chk_0000000000000000",
    # Phase 15 (15-03): report opaque ids (well-formed, unknown).
    "report_id": "rep_0000000000000000",
}


def get_paths(app) -> list[str]:
    return sorted(path for path, ops in app.openapi()["paths"].items() if "get" in ops)


def fill(template: str, **overrides: str) -> str:
    values = {**UNKNOWN_IDS, **overrides}
    return PARAM_PATTERN.sub(lambda m: values[m.group(1)], template)


def test_openapi_enumeration_not_blind(app, client) -> None:
    paths = get_paths(app)
    assert len(paths) >= 14, paths
    assert "/api/slides/{slide_id}" in paths
    assert "/api/health" in paths
    # Every placeholder name used by a GET path is one this test knows how to fill.
    for path in paths:
        assert set(PARAM_PATTERN.findall(path)) <= set(UNKNOWN_IDS), path
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert scan_public_payload(spec.json()) == []


def test_no_barcode_uuid_filename_or_path_in_api_bodies(data_dir: Path, app, client) -> None:
    make_tcga_fixture(data_dir)
    corrupt_dir = data_dir / "tcga_nsclc" / "slides" / CORRUPT_UUID
    corrupt_dir.mkdir(parents=True)
    make_corrupt_svs(corrupt_dir / CORRUPT_FILE_NAME)

    listing = client.get("/api/slides")
    assert listing.status_code == 200
    ids = [s["slide_id"] for s in listing.json()]
    assert len(ids) == 2
    # Both redact to "TCGA slide ...", so tell them apart by whether the slide actually opens.
    valid_id = next(sid for sid in ids if client.get(f"/api/slides/{sid}").status_code == 200)
    assert client.get(f"/api/slides/{next(sid for sid in ids if sid != valid_id)}").status_code != 200
    slide_ids = [*ids, UNKNOWN_IDS["slide_id"]]

    mask = client.post(f"/api/slides/{valid_id}/tissue-mask")
    assert mask.status_code == 200, mask.text
    mask_id = mask.json()["mask_id"]

    forbidden = [
        BARCODE.lower(),
        "tcga-z9-a002",
        UUID.lower(),
        CORRUPT_UUID.lower(),
        TCGA_FILE_NAME.lower(),
        CORRUPT_FILE_NAME.lower(),
    ]

    requested = 0
    for template in get_paths(app):
        names = set(PARAM_PATTERN.findall(template))
        candidates = slide_ids if "slide_id" in names else [UNKNOWN_IDS["slide_id"]]
        for sid in candidates:
            url = fill(template, slide_id=sid, mask_id=mask_id)
            response = client.get(url)
            requested += 1
            content_type = response.headers.get("content-type", "")
            if content_type.startswith("image/"):
                continue
            text = response.text.lower()
            for needle in forbidden:
                assert needle not in text, (template, response.status_code)
            if "json" in content_type:
                # ``license_url`` (08-09, D-31) is the encoder licence terms; ``acknowledgement`` and ``gdc_citation``
                # (10-21, D-57) are the About-data texts: the only intentional URLs and DOIs in a public body.
                assert scan_public_payload(
                    response.json(), url_fields={"license_url", "acknowledgement", "gdc_citation"}
                ) == [], (template, response.status_code)
            elif "xml" in content_type:
                assert scan_public_payload({"xml": response.text}, url_fields={"xml"}) == [], template
            else:
                assert scan_public_payload({"text": response.text}) == [], (template, content_type)
    assert requested >= len(get_paths(app))
