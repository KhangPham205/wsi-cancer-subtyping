"""Two committed-JSON scanners, one recorded gap (06-05, RESEARCH XR-09 item 2).

Phase 4's ``spikelib.sanitize(obj, forbid_internal_ids=True)`` guards the spike writers and the
global ``test_benchmark_json_hygiene`` loop; ``wsi_ai.privacy.scan_committed_json`` is the shared
R-43 scanner that Phases 6-8 writers use.  They were written independently, so they agree on the
core identifiers and differ on the edges.  ``SAMPLES`` below IS the recorded difference:

* both flag: TCGA barcodes, GDC UUIDs, ``slide_/ext_/feat_/inf_/job_`` ids, absolute POSIX /
  Windows / UNC / ``~/`` paths, ``data/`` and ``tcga_nsclc/`` roots, ``.svs/.csv/.h5/.pt/.safetensors``
  tokens, ``file://`` URLs (privacy since 07-05) and bare ``http(s)://`` URLs (privacy reports the
  URL as ``URL_OUTSIDE_ALLOWED_FIELD`` because committed JSON has no ``url_fields``);
* spikelib only: the ``.part/.tif/.tiff`` tokens, and the host and user name of the machine (whole
  tokens, at least 4 characters);
* privacy only: ``pat_<16 hex>`` patient keys, ``experiments/runs/`` paths, a malformed
  ``{"artifact", "sha256"}`` reference and, since 07-05 (06-REVIEW WR-02), the path shapes spikelib's
  anchored-at-start patterns miss: ``../`` and ``./`` relative paths, a ``data/`` root inside a longer
  path, ``label:/abs`` and ``[/abs]`` forms, ``~user/``, ``$HOME/`` and ``%VAR%\\`` homes.

The table is copied into the 06-20 ADR and ``docs/TODO.md``.  Phase 18 may point spikelib at
``wsi_ai.privacy`` (deferred, 06-CONTEXT).  Until then a drift in either scanner fails here
instead of going unnoticed: do not edit a row to make a test pass without recording why.
"""

from __future__ import annotations

import getpass
import socket

import pytest
import spikelib
from wsi_ai.privacy import scan_committed_json

HEX16 = "0123456789abcdef"
BARCODE = "TCGA-Z9-A001"
UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"

_HOST = socket.gethostname()
_USER = getpass.getuser()

#: (id, value, flagged by spikelib.sanitize(forbid_internal_ids=True), flagged by scan_committed_json)
SAMPLES: list[tuple[str, object, bool, bool]] = [
    # ---- flagged by both
    ("barcode", BARCODE, True, True),
    ("gdc_uuid", UUID, True, True),
    ("slide_id", f"slide_{HEX16}", True, True),
    ("extraction_id", f"ext_{HEX16}", True, True),
    ("feature_id", f"feat_{HEX16}", True, True),
    ("inference_id", f"inf_{HEX16}", True, True),
    ("job_id", f"job_{HEX16}", True, True),
    ("posix_home", "/home/u/x/y", True, True),
    ("posix_mnt", "/mnt/data/raw/x", True, True),
    ("windows_backslash", "C:\\x", True, True),
    ("windows_slash", "C:/x", True, True),
    ("unc_share", "\\\\host\\share", True, True),
    ("home_relative", "~/x", True, True),
    ("data_root", "data/raw/x", True, True),
    ("file_url", "file:///tmp/x", True, True),
    ("tcga_root_inside_path", "a/tcga_nsclc/slides/x", True, True),
    ("label_then_home_path", "path:/home/u/secret/x", True, True),
    ("bracketed_home_path", "[/home/u/x/y]", True, True),
    ("file_url_home", "file:///home/u/a/b", True, True),
    ("tcga_root", "tcga_nsclc/slides", True, True),
    ("svs_name", "x.svs", True, True),
    ("csv_name", "x.csv", True, True),
    ("h5_name", "x.h5", True, True),
    ("pt_name", "x.pt", True, True),
    ("safetensors_name", "x.safetensors", True, True),
    ("bare_url", "https://example.org", True, True),
    # ---- spikelib only
    ("part_token", "x.part", True, False),
    ("tif_token", "x.tif", True, False),
    ("tiff_token", "x.tiff", True, False),
    # ---- privacy only
    ("patient_key", f"pat_{HEX16}", False, True),
    ("runs_path", "experiments/runs/r1/x.json", False, True),
    ("malformed_artifact_ref", {"artifact": "x.json", "sha256": "0"}, False, True),
    ("relative_parent_data", "../../data/raw/x", False, True),
    ("relative_cwd_data", "./data/x", False, True),
    ("data_root_inside_path", "foo/data/raw/x", False, True),
    ("angle_root_data", "<root>/data/raw", False, True),
    ("label_then_system_path", "error:/var/log/a", False, True),
    ("tilde_user_home", "~user/x/y", False, True),
    ("dollar_home", "$HOME/x/y", False, True),
    ("percent_var_home", "%USERPROFILE%\\x", False, True),
    # ---- clean for both
    ("project_ids", "LUAD/LUSC", False, False),
    ("tcga_project", "TCGA-LUAD", False, False),
    ("role_label_cmu1", "cmu1", False, False),
    ("role_label_a_j2k", "A_j2k", False, False),
    ("measurement", "0.512", False, False),
    ("api_route", "/api/slides", False, False),
]

# The machine's own names are spikelib-only, and only from 4 characters (as spikelib does).
if len(_HOST) >= 4:
    SAMPLES.append(("host_name", _HOST, True, False))
if len(_USER) >= 4:
    SAMPLES.append(("user_name", _USER, True, False))


def _payload(value: object) -> object:
    return value if isinstance(value, dict) else {"v": value}


def _spikelib_flags(payload: object) -> bool:
    try:
        spikelib.sanitize(payload, forbid_internal_ids=True)
    except spikelib.SanitizeError:
        return True
    return False


def test_samples_table_is_large_enough() -> None:
    assert len(SAMPLES) >= 25
    assert len({sample_id for sample_id, *_ in SAMPLES}) == len(SAMPLES)


@pytest.mark.parametrize(("sample_id", "value", "spikelib_flags", "privacy_flags"), SAMPLES, ids=[s[0] for s in SAMPLES])
def test_phase4_sanitize_and_privacy_agree_on_shared_samples(
    sample_id: str, value: object, spikelib_flags: bool, privacy_flags: bool
) -> None:
    payload = _payload(value)
    assert _spikelib_flags(payload) is spikelib_flags, f"spikelib drifted on {sample_id}"
    assert (scan_committed_json(payload) != []) is privacy_flags, f"wsi_ai.privacy drifted on {sample_id}"


def test_documented_difference_sets() -> None:
    both = {s[0] for s in SAMPLES if s[2] and s[3]}
    spikelib_only = {s[0] for s in SAMPLES if s[2] and not s[3]}
    privacy_only = {s[0] for s in SAMPLES if s[3] and not s[2]}
    # The shared core: every identifier class the committed profile exists to stop.
    assert {"barcode", "gdc_uuid", "slide_id", "posix_home", "windows_slash", "unc_share", "data_root", "svs_name"} <= both
    assert {"file_url", "tcga_root_inside_path", "label_then_home_path", "bracketed_home_path"} <= both
    assert {"part_token", "tif_token", "tiff_token"} <= spikelib_only
    assert "file_url" not in spikelib_only
    assert privacy_only == {
        "patient_key",
        "runs_path",
        "malformed_artifact_ref",
        "relative_parent_data",
        "relative_cwd_data",
        "data_root_inside_path",
        "angle_root_data",
        "label_then_system_path",
        "tilde_user_home",
        "dollar_home",
        "percent_var_home",
    }
