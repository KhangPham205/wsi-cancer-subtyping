"""D-53 error codes and the D-54 shared exit-code table for the Phase 6 CLIs (R-41)."""

from __future__ import annotations

import json

import pytest

from wsi_ai.datasets import errors
from wsi_ai.datasets.errors import (
    DatasetError,
    DownloadError,
    GdcError,
    QcError,
    SelectionError,
    SelectionInvariantError,
    UnsafePathError,
    cli_guard,
    error_payload,
    exit_code_for,
)
from wsi_ai.runtime.paths import PathConfigError

D53_CODES = {
    "E_GDC_UNAVAILABLE",
    "E_GDC_PAGINATION",
    "E_RELEASE_MISMATCH",
    "E_METADATA_TAMPERED",
    "E_METADATA_INCONSISTENT",
    "E_METADATA_DRIFT",
    "E_UNKNOWN_ANNOTATION_CATEGORY",
    "E_SITE_SLUG_COLLISION",
    "E_HEADERS_MISSING",
    "E_FRAME_TOO_SMALL",
    "E_TEST_UNREACHABLE",
    "E_INVARIANT",
    "E_NOT_REPRODUCIBLE",
    "E_RANGE_UNSUPPORTED",
    "E_DISK_SPACE",
    "E_MD5_MISMATCH",
    "E_NETWORK",
    "E_NOT_REPLACEABLE",
    "E_UNSAFE_NAME",
    "E_UNSAFE_PATH",
    "E_SYNTHETIC_GUARD",
    "E_NONCANONICAL_LAYOUT",
}

D54_TABLE = {
    1: {"E_GDC_UNAVAILABLE", "E_NETWORK", "E_RANGE_UNSUPPORTED", "E_MD5_MISMATCH"},
    2: {
        "E_SYNTHETIC_GUARD",
        "E_NONCANONICAL_LAYOUT",
        "E_RELEASE_MISMATCH",
        "E_DISK_SPACE",
        "E_NOT_REPLACEABLE",
        "E_UNSAFE_NAME",
        "E_HEADERS_MISSING",
        "E_UNKNOWN_ANNOTATION_CATEGORY",
        "E_SITE_SLUG_COLLISION",
        "E_FRAME_TOO_SMALL",
        "E_TEST_UNREACHABLE",
    },
    3: {
        "E_METADATA_TAMPERED",
        "E_METADATA_INCONSISTENT",
        "E_METADATA_DRIFT",
        "E_GDC_PAGINATION",
        "E_INVARIANT",
        "E_UNSAFE_PATH",
        "E_NOT_REPRODUCIBLE",
    },
}


def test_error_codes_match_d53() -> None:
    assert errors.ERROR_CODES == D53_CODES
    assert len(errors.ERROR_CODES) == 22


def test_exit_codes_follow_d54_table() -> None:
    assert set(errors.EXIT_CODES) == D53_CODES
    for number, codes in D54_TABLE.items():
        for code in codes:
            assert errors.EXIT_CODES[code] == number, code
    assert set(errors.EXIT_CODES.values()) == {1, 2, 3}
    assert errors.NEVER_USED_EXIT_CODES == (4, 5, 6, 7, 8)
    assert not set(errors.EXIT_CODES.values()) & set(errors.NEVER_USED_EXIT_CODES)


def test_dataset_error_rejects_unknown_code() -> None:
    with pytest.raises(ValueError):
        DatasetError("E_NOT_A_CODE", "x")
    with pytest.raises(ValueError):
        GdcError("e_network", "case matters")
    with pytest.raises(ValueError):
        GdcError()  # a base class has no default code
    err = DownloadError("E_NETWORK", "connection reset")
    assert (err.code, err.message) == ("E_NETWORK", "connection reset")
    assert SelectionInvariantError(message="x").code == "E_INVARIANT"
    assert UnsafePathError("x").code == "E_UNSAFE_PATH"
    for cls in (GdcError, SelectionError, SelectionInvariantError, DownloadError, QcError, UnsafePathError):
        assert issubclass(cls, DatasetError)
    assert issubclass(SelectionInvariantError, SelectionError)


def test_error_payload_has_code_and_message_only() -> None:
    payload = error_payload(QcError("E_FRAME_TOO_SMALL", "3 slides below the minimum frame"))
    assert payload == {"error": "E_FRAME_TOO_SMALL", "message": "3 slides below the minimum frame"}
    other = error_payload(PathConfigError("WSI_DATA_DIR must be absolute"))
    assert other == {"error": "PathConfigError", "message": "WSI_DATA_DIR must be absolute"}
    assert exit_code_for(PathConfigError("x")) == 2
    with pytest.raises(TypeError):
        exit_code_for(RuntimeError("not ours"))


def test_cli_guard_maps_errors_to_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    def raising(exc: BaseException):
        def body() -> int:
            raise exc

        return body

    cases = [
        (PathConfigError("WSI_DATA_DIR must be absolute"), 2, "PathConfigError"),
        (SelectionInvariantError(message="overlap between folds"), 3, "E_INVARIANT"),
        (DownloadError("E_NETWORK", "retries exhausted"), 1, "E_NETWORK"),
    ]
    for exc, expected_exit, expected_error in cases:
        assert cli_guard(raising(exc)) == expected_exit
        err = capsys.readouterr().err
        assert err.count("\n") == 1
        payload = json.loads(err)
        assert set(payload) == {"error", "message"}
        assert payload["error"] == expected_error

    assert cli_guard(lambda: 0) == 0
    assert capsys.readouterr().err == ""
    with pytest.raises(KeyError):  # foreign exceptions propagate untouched
        cli_guard(raising(KeyError("boom")))
