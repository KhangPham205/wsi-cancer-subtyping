"""H-3 (18-08, D-14): no filesystem path, TCGA barcode or GDC UUID in any GET response.

Complements four existing leak tests (Phase 4 ``test_no_filesystem_paths_in_phase2_json_responses``, Phase 6
``test_tcga_redaction.py``, Phase 10 ``test_no_paths_in_responses``, Phase 14 ``test_no_raw_output_in_any_response``)
with route-inventory completeness: every GET path in the OpenAPI document is requested, on a success pass (real
fixture ids where the synthetic fixture can fill them) and on an error pass (unknown ids, so 404/409/422 bodies are
scanned too).

Enumeration source is ``app.openapi()["paths"]``, never the app's route list: the routers are included with prefix
``/api`` and the route list does not flatten them on this FastAPI version, so a walk over it would scan almost
nothing and still pass (18-PATTERNS discrepancy 1).  A route the later phases add is covered automatically.

One scanner, no private regex (R-28): ``wsi_ai.privacy.scan_public_payload`` in the API profile (opaque ids are
allowed; ``PATH_LIKE``, ``TCGA_BARCODE`` and ``GDC_UUID`` are findings), plus a literal check for ``str(tmp_path)``
and the repository root in every body and header.  Failure messages name the route and the finding kind, never the
matched text, so a leak is not reprinted in CI logs.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.paths import repo_root

# --------------------------------------------------------------------------- helpers
# Copied from tests/test_tcga_redaction.py (PARAM_PATTERN, UNKNOWN_IDS, get_paths, fill); a test module is not
# imported from another test module.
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

# Measured on planning/v1-clinicgraphrag at 18-08 execution: 23 GET paths in app.openapi()["paths"].  A lower bound,
# so the later merge of the Phase 14/15 routes (more paths) still passes.
MIN_GET_PATHS = 23

# The only intentional URLs and DOIs in a public body (same set as test_tcga_redaction.py).
URL_FIELDS = {"license_url", "acknowledgement", "gdc_citation"}


def get_paths(app) -> list[str]:
    return sorted(path for path, ops in app.openapi()["paths"].items() if "get" in ops)


def fill(template: str, **overrides: str) -> str:
    values = {**UNKNOWN_IDS, **overrides}
    return PARAM_PATTERN.sub(lambda m: values[m.group(1)], template)


def _literal_needles(tmp_path: Path) -> list[str]:
    return [str(tmp_path), str(repo_root())]


def _leak_kinds(response, needles: list[str]) -> list[str]:
    """Finding kinds for one response (body and headers); never the matched text."""
    kinds: list[str] = []
    content_type = response.headers.get("content-type", "")
    body = response.content
    if any(needle.encode() in body for needle in needles):
        kinds.append("LITERAL_PATH_IN_BODY")
    header_text = "\n".join(f"{name}: {value}" for name, value in response.headers.items())
    if any(needle in header_text for needle in needles):
        kinds.append("LITERAL_PATH_IN_HEADER")
    if content_type.startswith("image/"):
        return kinds
    if "json" in content_type:
        findings = scan_public_payload(response.json(), url_fields=URL_FIELDS)
    elif "xml" in content_type:
        findings = scan_public_payload({"xml": response.text}, url_fields={"xml"})
    else:
        findings = scan_public_payload({"text": response.text})
    kinds.extend(sorted({finding.kind for finding in findings}))
    return kinds


def _assert_clean(responses: list[tuple[str, int, list[str]]]) -> None:
    leaks = [f"{template} [{status}]: {', '.join(kinds)}" for template, status, kinds in responses if kinds]
    assert not leaks, "response leak findings (route [status]: kinds):\n" + "\n".join(leaks)


# --------------------------------------------------------------------------- not-blind guard
def test_openapi_enumeration_is_not_blind(app) -> None:
    paths = get_paths(app)
    assert len(paths) >= MIN_GET_PATHS, len(paths)
    assert "/api/health" in paths
    assert "/api/slides/{slide_id}" in paths
    # Every placeholder name used by a GET path is one this test knows how to fill, so a new parameter name
    # fails here loudly instead of raising KeyError mid-scan.
    for path in paths:
        assert set(PARAM_PATTERN.findall(path)) <= set(UNKNOWN_IDS), path


# --------------------------------------------------------------------------- success pass
def test_get_responses_contain_no_filesystem_paths(app, client, slide_id: str, tmp_path: Path) -> None:
    mask = client.post(f"/api/slides/{slide_id}/tissue-mask")
    assert mask.status_code == 200, mask.status_code
    mask_id = mask.json()["mask_id"]

    needles = _literal_needles(tmp_path)
    results: list[tuple[str, int, list[str]]] = []
    ok = 0
    for template in get_paths(app):
        response = client.get(fill(template, slide_id=slide_id, mask_id=mask_id))
        if response.status_code == 200:
            ok += 1
        results.append((template, response.status_code, _leak_kinds(response, needles)))
    assert ok >= 1, "no GET route answered 200 on the success pass"
    assert len(results) == len(get_paths(app))
    _assert_clean(results)


# --------------------------------------------------------------------------- error pass
def test_error_responses_contain_no_filesystem_paths(app, client, wsi_path: Path, tmp_path: Path) -> None:
    needles = _literal_needles(tmp_path)
    results: list[tuple[str, int, list[str]]] = []
    errors = 0
    for template in get_paths(app):
        response = client.get(fill(template))
        if response.status_code in (404, 409, 422):
            errors += 1
        results.append((template, response.status_code, _leak_kinds(response, needles)))
    # Most routes take a slide, inference, job or model id, so unknown ids must produce error bodies to scan.
    assert errors >= 10, errors
    _assert_clean(results)


def test_health_is_covered_and_clean(app, client, tmp_path: Path) -> None:
    assert "/api/health" in get_paths(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert _leak_kinds(response, _literal_needles(tmp_path)) == []


def test_leak_check_detects_a_planted_path(tmp_path: Path) -> None:
    """The scanner is live: a body carrying the tmp path is reported, without echoing it."""

    class Planted:
        headers = {"content-type": "application/json"}
        content = f'{{"detail": "{tmp_path}/x"}}'.encode()

        @staticmethod
        def json() -> dict[str, str]:
            return {"detail": f"{tmp_path}/x"}

    kinds = _leak_kinds(Planted, _literal_needles(tmp_path))
    assert "LITERAL_PATH_IN_BODY" in kinds
    assert "PATH_LIKE" in kinds
    _assert_clean_message = pytest.raises(AssertionError)
    with _assert_clean_message as caught:
        _assert_clean([("/api/x", 200, kinds)])
    assert str(tmp_path) not in str(caught.value)
