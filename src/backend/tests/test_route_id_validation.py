"""H-4 (18-08, D-15): every path parameter of every GET/DELETE route rejects malformed ids cleanly.

The case list is built from ``app.openapi()["paths"]`` (never the app's route list: the routers are included with
prefix ``/api`` and the route list does not flatten them on this FastAPI version, 18-PATTERNS discrepancy 1) for the
``get`` and ``delete`` operations and every ``{param}`` in the path template.  One bad value is substituted at a time;
the other parameters are filled with ids that let the request reach the handler (the real fixture slide for
``slide_id``, a well-formed unknown id otherwise).  Each case must answer 400, 404, 405 or 422, never 500, with a
body that holds no ``Traceback``, no tmp path and no repository root.

``EXEMPT`` maps ``(path, param)`` to a written reason and is for typed converters only.  Nothing is exempt today:
the one typed parameter (``patch_index``, an integer) is still fuzzed because pydantic answers 422 before the handler
and the case documents it.  ``test_route_inventory_is_complete`` fails when a GET/DELETE route with a path parameter
is neither fuzzed nor exempt, so routes added by later phases are covered automatically or must be argued for.

Failure messages name the case (method, path, parameter, value label) and the status or finding kind, never the
response body, so a leak is not reprinted in CI logs.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest
from app.main import create_app
from wsi_ai.runtime.paths import repo_root

from tests.settings_factory import make_test_settings

# --------------------------------------------------------------------------- helpers
# Copied from tests/test_tcga_redaction.py (PARAM_PATTERN, UNKNOWN_IDS); a test module is not imported from
# another test module.  Unknown parameter names fall back to FALLBACK_ID so a new name is fuzzed, not a KeyError.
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
FALLBACK_ID = "unknown_0"

# The D-15 values (the first four, verbatim) plus a backslash traversal, the one separator form that is not
# decoded into a path split by the router and so reaches the handler.
BAD_VALUES: dict[str, str] = {
    "traversal-encoded": "..%2F..%2Fetc%2Fpasswd",
    "traversal-prefix": "slide_../../x",
    "oversize": "x" * 300,
    "quote": "inf_0000000000000000'",
    "backslash": "..\\..\\x",
}
ALLOWED_STATUSES = {400, 404, 405, 422}
METHODS = ("get", "delete")

# (path template, parameter name) -> reason.  Typed converters only (D-15); each entry needs a non-empty reason and
# must name a route that exists.  Empty on this branch: every parametrised GET route takes a string id or an integer
# whose rejection (422) is itself a case worth keeping.
EXEMPT: dict[tuple[str, str], str] = {}


def _openapi_paths(app) -> dict[str, dict]:
    return app.openapi()["paths"]


def enumerate_routes(openapi_paths: dict[str, dict]) -> list[tuple[str, str, str]]:
    """Every ``(METHOD, path, param)`` for a GET/DELETE operation with a ``{param}`` in its path template."""
    routes = [
        (method.upper(), path, param)
        for path, operations in openapi_paths.items()
        for method in METHODS
        if method in operations
        for param in PARAM_PATTERN.findall(path)
    ]
    return sorted(routes)


def uncovered_routes(
    routes: list[tuple[str, str, str]],
    fuzzed: set[tuple[str, str, str]],
    exempt: dict[tuple[str, str], str],
) -> list[tuple[str, str, str]]:
    """Routes that are neither fuzzed nor exempt (the inventory rule, separated so it can be self-tested)."""
    return [route for route in routes if route not in fuzzed and (route[1], route[2]) not in exempt]


def _collect_cases() -> list[tuple[str, str, str, str]]:
    """Cases ``(METHOD, path, param, value_label)`` at collection time.

    ``app.openapi()`` needs only the routes, so the app is built over a throwaway tmp tree; nothing is served.
    """
    with tempfile.TemporaryDirectory(prefix="wsi-fuzz-collect-") as raw_tmp:
        tmp = Path(raw_tmp)
        data_dir = tmp / "raw"
        data_dir.mkdir()
        app = create_app(make_test_settings(tmp, data_dir))
        routes = enumerate_routes(_openapi_paths(app))
    return [
        (method, path, param, label)
        for method, path, param in routes
        if (path, param) not in EXEMPT
        for label in BAD_VALUES
    ]


CASES = _collect_cases()


def _case_id(case: tuple[str, str, str, str]) -> str:
    method, path, param, label = case
    return f"{method} {path} {param} {label}"


def _url(template: str, bad_param: str, bad_value: str, slide_id: str) -> str:
    values = {**UNKNOWN_IDS, "slide_id": slide_id}
    values[bad_param] = bad_value
    return PARAM_PATTERN.sub(lambda m: values.get(m.group(1), FALLBACK_ID), template)


# --------------------------------------------------------------------------- the fuzz
@pytest.mark.parametrize("case", CASES, ids=[_case_id(c) for c in CASES])
def test_every_path_parameter_rejects_malformed_ids(case, client, slide_id: str, tmp_path: Path) -> None:
    method, path, param, label = case
    url = _url(path, param, BAD_VALUES[label], slide_id)
    try:
        response = client.request(method, url)
    except Exception as exc:  # TestClient re-raises an unhandled server error instead of returning the 500
        pytest.fail(f"{_case_id(case)}: unhandled server exception {type(exc).__name__} (a 500)")
    assert response.status_code in ALLOWED_STATUSES, f"{_case_id(case)}: status {response.status_code}"
    body = response.content
    assert b"Traceback" not in body, f"{_case_id(case)}: traceback in body"
    assert str(tmp_path).encode() not in body, f"{_case_id(case)}: tmp path in body"
    assert str(repo_root()).encode() not in body, f"{_case_id(case)}: repository root in body"


# --------------------------------------------------------------------------- inventory
def test_route_inventory_is_complete(app) -> None:
    routes = enumerate_routes(_openapi_paths(app))
    assert routes, "no GET/DELETE route with a path parameter was enumerated: the enumeration is blind"
    assert any(method == "GET" and path == "/api/slides/{slide_id}" for method, path, _ in routes)

    for key, reason in EXEMPT.items():
        assert isinstance(reason, str) and reason.strip(), f"EXEMPT entry {key} has no written reason"
    known = {(path, param) for _, path, param in routes}
    stale = [key for key in EXEMPT if key not in known]
    assert not stale, f"EXEMPT names routes that do not exist: {stale}"

    fuzzed = {(method, path, param) for method, path, param, _ in CASES}
    missing = uncovered_routes(routes, fuzzed, EXEMPT)
    assert not missing, f"parametrised routes neither fuzzed nor exempt: {missing}"

    # Every fuzzed (route, param) pair carries every bad value.
    for route in fuzzed:
        assert {label for method, path, param, label in CASES if (method, path, param) == route} == set(BAD_VALUES)
    assert len(BAD_VALUES) >= 4


def test_inventory_check_detects_an_unfuzzed_route() -> None:
    """The rule is live: a route that is neither fuzzed nor exempt is reported; an exempt one is not."""
    routes = [("DELETE", "/api/slides/{slide_id}", "slide_id"), ("GET", "/api/jobs/{job_id}", "job_id")]
    fuzzed = {("GET", "/api/jobs/{job_id}", "job_id")}
    assert uncovered_routes(routes, fuzzed, {}) == [("DELETE", "/api/slides/{slide_id}", "slide_id")]
    assert uncovered_routes(routes, fuzzed, {("/api/slides/{slide_id}", "slide_id"): "typed converter"}) == []
