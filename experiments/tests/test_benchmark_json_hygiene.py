"""Global guard over every committed ``experiments/benchmarks/*.json`` (D-04, R-43).

The tests are plain loops over the sorted file list: with no benchmark JSON yet
they pass, and every later phase's file (07, 08, 10, 13, 15, 17) is scanned
automatically. A failure names the file and the JSON pointer, never the matched
text.
"""

from __future__ import annotations

import json
from pathlib import Path

import spikelib

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


def _benchmark_files() -> list[Path]:
    return sorted(BENCHMARKS.glob("*.json"))


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_benchmark_json_files_have_no_paths_barcodes_or_uuids():
    for path in _benchmark_files():
        try:
            spikelib.sanitize(_load(path))
        except spikelib.SanitizeError as err:
            raise AssertionError(f"{path.name}: {err}") from None


def test_benchmark_json_files_have_no_internal_ids():
    """R-43: committed JSON carries role labels and aggregates, not slide_/ext_/feat_/inf_/job_ IDs."""
    for path in _benchmark_files():
        try:
            spikelib.sanitize(_load(path), forbid_internal_ids=True)
        except spikelib.SanitizeError as err:
            raise AssertionError(f"{path.name}: {err}") from None


def test_spike_results_have_valid_envelope():
    """Every spike result (``schema`` key present) must be a valid spike-result/1.0 envelope."""
    for path in _benchmark_files():
        data = _load(path)
        if not isinstance(data, dict) or "schema" not in data:
            continue  # measurement files of other phases carry their own format
        if data["schema"] == "estimates-ledger/1.0":
            continue  # the estimates ledger (D-38) is a document, not a spike envelope
        if data["schema"] != spikelib.SPIKE_RESULT_SCHEMA:
            raise AssertionError(f"{path.name}: unknown schema")
        try:
            spikelib.validate_envelope(data)
        except ValueError as err:
            raise AssertionError(f"{path.name}: {err}") from None
