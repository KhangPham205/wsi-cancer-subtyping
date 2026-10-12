"""D-56 pattern contract for ``wsi_ai.privacy`` (DATA-06, R-28).

SYNTHETIC identifiers only: ``TCGA-Z9-A001`` is not an assigned tissue-source site and the
UUID below is made up.  Findings never carry matched text, so these tests also assert that
nothing a finding or error prints contains the leaked value.
"""

from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor

import pytest
from fixtures.committed_artifact_shapes import PHASE7_PILOT

from wsi_ai import privacy
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.privacy import (
    GDC_UUID,
    PATH_LIKE,
    TCGA_BARCODE,
    PrivacyFinding,
    PrivacyLeakError,
    artifact_ref,
    assert_committed_json_clean,
    assert_public_payload_clean,
    scan_committed_json,
    scan_public_payload,
)
from wsi_ai.runtime.paths import is_absolute_path_string
from wsi_ai.slide_identity import compute_slide_id, public_display_name

SHA = "0123456789abcdef" * 4
SLIDE_ID = "slide_0123456789abcdef"
BARCODE = "TCGA-Z9-A001"
UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"

DZI_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Image TileSize="254" Overlap="1" Format="jpeg" xmlns="http://schemas.microsoft.com/deepzoom/2008">'
    '<Size Width="2048" Height="2048" /></Image>'
)


def kinds(findings: list[PrivacyFinding]) -> set[str]:
    return {f.kind for f in findings}


# --------------------------------------------------------------------------- barcode / uuid
def test_barcode_matches_but_project_ids_do_not() -> None:
    assert TCGA_BARCODE.search(BARCODE)
    assert TCGA_BARCODE.search(f"{BARCODE}-01Z-00-DX1.svs")
    assert not TCGA_BARCODE.search("TCGA-LUAD")
    assert not TCGA_BARCODE.search("TCGA-LUSC")
    filled = tcga_nsclc.attribution_text("46.0", "phs000178")
    assert not TCGA_BARCODE.search(filled)
    assert scan_public_payload({"attribution": filled}, url_fields=tcga_nsclc.PUBLIC_TEXT_FIELDS) == []


def test_gdc_uuid_matches() -> None:
    assert GDC_UUID.search(UUID)
    assert GDC_UUID.search(UUID.upper())
    assert not GDC_UUID.search("0f1e2d3c-4b5a-4968-8778")  # truncated
    assert not GDC_UUID.search("0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e0")  # one hex digit too long


def test_barcode_and_uuid_after_underscore_flagged() -> None:
    # \b does not fire after "_"; the ASCII lookarounds do (RESEARCH C4).
    assert TCGA_BARCODE.search(f"slide_{BARCODE}")
    assert GDC_UUID.search(f"x_{UUID}")
    assert kinds(scan_public_payload({"name": f"slide_{BARCODE}"})) == {"TCGA_BARCODE"}
    assert kinds(scan_public_payload({"name": f"x_{UUID}"})) == {"GDC_UUID"}


# --------------------------------------------------------------------------- PATH_LIKE
@pytest.mark.parametrize(
    "text",
    [
        "/home/u/x",
        "/mnt/data/raw/x.tif",
        "C:\\x",
        "C:/x",
        "\\\\host\\share",
        "~/x",
        "data/raw",
        "tcga_nsclc/slides",
        "slide.svs",
        "labels.csv",
        "features.h5",
        "checkpoint.pt",
        "weights.safetensors",
        "see (/var/log/app.log) for details",
        'path="/etc/hosts/x"',
    ],
)
def test_path_like_anchored_positive_cases(text: str) -> None:
    assert PATH_LIKE.search(text), text
    assert kinds(scan_public_payload({"v": text})) >= {"PATH_LIKE"}


@pytest.mark.parametrize(
    "text",
    [
        "LUAD/LUSC",
        "1/2",
        "and/or",
        "/api/slides/slide_0123456789abcdef/slide.dzi",
        "/api/health",
        "https://www.cancer.gov/tcga",
        "Data Release 46.0",
        "a ratio of 3/4 was observed",
    ],
)
def test_no_bare_slash_rule(text: str) -> None:
    assert PATH_LIKE.search(text) is None, text


def test_dzi_xml_passes_with_url_fields() -> None:
    assert scan_public_payload({"xml": DZI_XML}, url_fields={"xml"}) == []
    # The only thing that needs the allowance is the xmlns URL itself.
    assert kinds(scan_public_payload({"xml": DZI_XML})) == {"URL_OUTSIDE_ALLOWED_FIELD"}
    assert PATH_LIKE.search(DZI_XML.replace("http://schemas.microsoft.com/deepzoom/2008", "")) is None


def test_prose_data_slash_cases() -> None:
    # Documented limitation: "data/" at a token boundary is a repo data root, even in prose.
    assert kinds(scan_public_payload({"note": "training data/labels"})) == {"PATH_LIKE"}
    assert scan_public_payload({"note": "metadata/freeze_v1.json"}) == []


def test_path_like_parity_with_paths_is_absolute_path_string() -> None:
    shared = ["/home/u/x", "~/x", "C:\\x", "C:/x", "\\\\host\\share"]
    for sample in shared:
        assert PATH_LIKE.search(sample), sample
        assert is_absolute_path_string(sample), sample
    # The one documented difference: app-relative API routes are legitimate public text.
    assert is_absolute_path_string("/api/slides")
    assert PATH_LIKE.search("/api/slides") is None


# --------------------------------------------------------------------------- URLs, ids, keys
def test_urls_and_dois_allowed_only_in_url_fields() -> None:
    fields = {"acknowledgement", "gdc_citation"}
    ack, cite = tcga_nsclc.TCGA_ACKNOWLEDGEMENT, tcga_nsclc.GDC_CITATION
    assert scan_public_payload({"acknowledgement": ack, "gdc_citation": cite}, url_fields=fields) == []
    assert scan_public_payload({"about": {"acknowledgement": [ack]}}, url_fields=fields) == []
    assert kinds(scan_public_payload({"summary": ack}, url_fields=fields)) == {"URL_OUTSIDE_ALLOWED_FIELD"}
    assert kinds(scan_public_payload({"summary": cite}, url_fields=fields)) == {"URL_OUTSIDE_ALLOWED_FIELD"}
    # Without any allowance the real texts are rejected everywhere.
    assert kinds(scan_public_payload({"acknowledgement": ack})) == {"URL_OUTSIDE_ALLOWED_FIELD"}
    # An allowed URL field does not excuse a barcode hidden next to the URL.
    leaky = f"{ack} {BARCODE}"
    assert kinds(scan_public_payload({"acknowledgement": leaky}, url_fields=fields)) == {"TCGA_BARCODE"}


def test_internal_ids_flagged_only_when_forbidden() -> None:
    payload = {"slide_id": "slide_0123456789abcdef", "jobs": ["job_0123456789abcdef"]}
    assert scan_public_payload(payload) == []
    forbidden = scan_public_payload(payload, forbid_internal_ids=True)
    assert kinds(forbidden) == {"INTERNAL_ID"}
    assert {f.pointer for f in forbidden} == {"/slide_id", "/jobs/0"}


def test_keys_are_scanned() -> None:
    findings = scan_public_payload({BARCODE: 1, "ok": {"/home/u/x": 2}})
    assert PrivacyFinding("/*key0", "TCGA_BARCODE") in findings
    assert PrivacyFinding("/ok/*key0", "PATH_LIKE") in findings


# --------------------------------------------------------------------------- findings carry no text
def test_findings_carry_pointer_not_matched_text() -> None:
    payload = {
        BARCODE: {"inner": [UUID, "/home/u/secret/x"]},
        "plain": f"see {BARCODE}",
        "a/b": UUID.upper(),
    }
    findings = scan_public_payload(payload)
    assert findings
    rendered = repr(findings) + " ".join(f.pointer for f in findings)
    for secret in (BARCODE, BARCODE.lower(), UUID, UUID.upper(), "/home/u", "secret"):
        assert secret not in rendered
    # A key that itself leaks is replaced by its position; ordinary keys are escaped like paths.py does.
    assert PrivacyFinding("/*key0/inner/0", "GDC_UUID") in findings
    assert PrivacyFinding("/a~1b", "GDC_UUID") in findings


def test_assert_public_payload_clean_raises() -> None:
    assert_public_payload_clean({"display_name": "TCGA slide 0123abcd"})
    with pytest.raises(PrivacyLeakError) as exc_info:
        assert_public_payload_clean({"display_name": f"{BARCODE}-01Z"})
    assert exc_info.value.findings == [PrivacyFinding("/display_name", "TCGA_BARCODE")]
    message = str(exc_info.value)
    assert "/display_name:TCGA_BARCODE" in message
    assert BARCODE not in message
    assert isinstance(exc_info.value, ValueError)


def test_finding_kinds_cover_every_emitted_kind() -> None:
    emitted = kinds(
        scan_public_payload(
            {"a": BARCODE, "b": UUID, "c": "/home/u/x", "d": "https://x.org", "e": "slide_0123456789abcdef"},
            forbid_internal_ids=True,
        )
    )
    assert emitted <= set(privacy.FINDING_KINDS)
    assert emitted == {"TCGA_BARCODE", "GDC_UUID", "PATH_LIKE", "URL_OUTSIDE_ALLOWED_FIELD", "INTERNAL_ID"}


# --------------------------------------------------------------------------- edges
def test_scan_empty_and_scalar_inputs() -> None:
    for value in ({}, [], "", None, {"n": 3, "ok": True}, (), 3.5):
        assert scan_public_payload(value) == [], value
    sid = compute_slide_id("sample-a.tif")
    assert public_display_name("sample-a.tif", sid) == "sample-a"


def test_patterns_case_and_non_ascii() -> None:
    assert TCGA_BARCODE.search(BARCODE.lower())
    assert GDC_UUID.search(UUID.upper())
    # Only ASCII letters and digits are word characters: a non-ASCII neighbour does not hide a leak.
    assert TCGA_BARCODE.search(f"đ{BARCODE}")
    assert GDC_UUID.search(f"{UUID}đ")
    assert scan_public_payload({"name": "Lam-dong-đồng-1"}) == []
    sid = compute_slide_id("Lam-dong-đồng-1.svs")
    assert public_display_name("Lam-dong-đồng-1.svs", sid) == "Lam-dong-đồng-1"


def test_scan_is_pure_and_thread_safe() -> None:
    payload = {
        "a": [BARCODE, UUID, "/home/u/x"],
        "b": {"c": "https://example.org", "d": "slide_0123456789abcdef"},
        "ok": "LUAD/LUSC",
    }
    expected = scan_public_payload(payload, forbid_internal_ids=True)
    assert expected

    def run(_: int) -> list[PrivacyFinding]:
        return scan_public_payload(payload, forbid_internal_ids=True)

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, range(64)))
    assert all(result == expected for result in results)


# --------------------------------------------------------------------------- R-43 committed-JSON profile
def inject(shape: dict, pointer: str, value: object) -> dict:
    """Deep copy of ``shape`` with ``value`` set at the JSON ``pointer`` (the last token may be new)."""
    out = copy.deepcopy(shape)
    tokens = [t.replace("~1", "/").replace("~0", "~") for t in pointer.split("/")[1:]]
    node = out
    for token in tokens[:-1]:
        node = node[int(token)] if isinstance(node, list) else node[token]
    if isinstance(node, list):
        node[int(tokens[-1])] = value
    else:
        node[tokens[-1]] = value
    return out


def test_artifact_ref_validates_name_and_sha() -> None:
    assert artifact_ref("cv_split_v1", SHA) == {"artifact": "cv_split_v1", "sha256": SHA}
    assert artifact_ref("a" * 64, SHA)["artifact"] == "a" * 64
    for bad_name in ("data/splits/x.json", "cv_split_v1.json", "../x", "CV_Split", "a" * 65, "", "_x", "x__y"):
        with pytest.raises(ValueError):
            artifact_ref(bad_name, SHA)
    for bad_sha in ("0" * 63, "0" * 65, "G" * 64, SHA.upper(), ""):
        with pytest.raises(ValueError):
            artifact_ref("cv_split_v1", bad_sha)
    with pytest.raises(ValueError) as exc_info:
        artifact_ref("/home/u/secret", SHA)
    assert "secret" not in str(exc_info.value)


COMMITTED_SHAPES = {"PHASE7_PILOT": PHASE7_PILOT}

#: (id, pointer suffix under the shape's injection root, value, expected kind)
INJECTIONS = {
    "slide_id": ("slide_id", SLIDE_ID, "INTERNAL_ID"),
}


@pytest.mark.parametrize("shape_name", sorted(COMMITTED_SHAPES))
def test_committed_json_allowed_shapes_pass(shape_name: str) -> None:
    shape = COMMITTED_SHAPES[shape_name]
    assert scan_committed_json(shape) == []
    assert scan_public_payload(shape, forbid_internal_ids=True) == []
    assert_committed_json_clean(shape)


@pytest.mark.parametrize("injection", sorted(INJECTIONS))
@pytest.mark.parametrize("shape_name", sorted(COMMITTED_SHAPES))
def test_committed_json_rejects_ids_and_identifiers(shape_name: str, injection: str) -> None:
    field, value, expected = INJECTIONS[injection]
    root = "/rows/pilot_01" if shape_name == "PHASE7_PILOT" else ""
    leaky = inject(COMMITTED_SHAPES[shape_name], f"{root}/{field}", value)
    findings = scan_committed_json(leaky)
    assert expected in {f.kind for f in findings}
    assert any(f.pointer.startswith(f"{root}/{field}") for f in findings)
    assert all(f.pointer.startswith(f"{root}/{field}") for f in findings)
    with pytest.raises(PrivacyLeakError) as exc_info:
        assert_committed_json_clean(leaky)
    assert exc_info.value.findings == findings
    assert SLIDE_ID not in str(exc_info.value)
