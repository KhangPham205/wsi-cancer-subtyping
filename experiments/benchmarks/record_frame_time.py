"""Phase 10 frame-time record: the scanned copy of the Playwright spec output (D-53, R-43).

``src/frontend/tests/browser/heatmap-perf.spec.ts`` measures ``frame_main_ms`` on the 31k-cell dense fixture at device
pixel ratios 1 and 2, with the heatmap on and with the heatmap off as the baseline, and writes
``src/frontend/test-results/heatmap-perf.json`` (git-ignored). This script turns that file into the committed
``experiments/benchmarks/heatmap_frame_time.json`` (schema ``heatmap-frame-time/1.0``, ``SYNTHETIC-TESTED``, role
``dense``):

* adds the schema and the filtered hardware block (CPU model, CPU count, RAM in GiB, GPU models; no browser path, host
  or user);
* keeps the role label only and recomputes the D-53 status of every device pixel ratio from the two p95 values, so an
  edited status string cannot overclaim: ``MET`` when the heatmap-on ``frame_main_ms`` p95 is under 16 ms, ``NOT MET,
  environment-limited`` when the heatmap-off baseline p95 already misses the gate, otherwise ``NOT MET``. Criterion 2 is
  never reported as met on overlay-only timing (``overlay_ms`` is a diagnostic);
* refuses to write unless ``scan_public_payload(obj, forbid_internal_ids=True)`` and the committed-JSON scan are empty
  (it prints JSON pointers and kinds, never the matched text), and writes with sorted keys.

Exit codes: 0 written, 1 refused by the privacy scan, 2 invalid or unreadable measurement.

Example::

    python experiments/benchmarks/record_frame_time.py
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import heatmap_overhead
from wsi_ai.runtime.paths import relative_to_repo

HEATMAP_FRAME_TIME_SCHEMA = "heatmap-frame-time/1.0"
DEFAULT_INPUT = "src/frontend/test-results/heatmap-perf.json"
DEFAULT_OUTPUT = "experiments/benchmarks/heatmap_frame_time.json"
HONESTY_LEVEL = "SYNTHETIC-TESTED"
ROLE = "dense"
GATE_MS = 16.0
MIN_FRAMES = 300
REQUIRED_DPRS = (1, 2)
#: Keys of the raw spec output that are not part of the committed document.
_RAW_ONLY_KEYS = frozenset({"schema_note"})


class InvalidMeasurement(ValueError):
    """The spec output is not a valid measurement (too few frames, no ``t0_source``, a missing DPR, another role)."""


def frame_status(on_p95: float | None, off_p95: float | None) -> str:
    """The D-53 status of one device pixel ratio, from the heatmap-on and heatmap-off ``frame_main_ms`` p95."""
    if on_p95 is not None and on_p95 < GATE_MS:
        return "MET"
    if off_p95 is not None and off_p95 >= GATE_MS:
        return "NOT MET, environment-limited"
    return "NOT MET"


def _p95(run: dict[str, Any]) -> float | None:
    value = run["frames"]["p95"]
    return float(value) if isinstance(value, (int, float)) else None


def _validate(raw: dict[str, Any]) -> None:
    if raw.get("role") != ROLE:
        raise InvalidMeasurement("the role label is not 'dense'")
    per_dpr = raw.get("per_dpr")
    if not isinstance(per_dpr, list) or sorted(entry.get("dpr") for entry in per_dpr) != list(REQUIRED_DPRS):
        raise InvalidMeasurement("per_dpr must hold exactly DPR 1 and DPR 2")
    if not raw.get("t0_source"):
        raise InvalidMeasurement("t0_source is missing")
    for entry in per_dpr:
        for key in ("heatmap_on", "heatmap_off"):
            run = entry.get(key)
            if not isinstance(run, dict):
                raise InvalidMeasurement(f"DPR {entry['dpr']} has no {key} run")
            if run["frames"]["n"] < MIN_FRAMES:
                raise InvalidMeasurement(f"DPR {entry['dpr']} {key}: fewer than {MIN_FRAMES} frames")
            if not run.get("t0_source"):
                raise InvalidMeasurement(f"DPR {entry['dpr']} {key}: t0_source is missing")
        if entry["heatmap_on"].get("overlay_painted_samples_after", 0) <= 0:
            raise InvalidMeasurement(f"DPR {entry['dpr']}: the heatmap was not drawn")


def build_document(raw: dict[str, Any], hardware: dict[str, Any]) -> dict[str, Any]:
    """The ``heatmap-frame-time/1.0`` document from the spec output and a hardware block."""
    _validate(raw)
    document = {key: copy.deepcopy(value) for key, value in raw.items() if key not in _RAW_ONLY_KEYS}
    document["schema"] = HEATMAP_FRAME_TIME_SCHEMA
    document["honesty_level"] = HONESTY_LEVEL
    document["role"] = ROLE
    document["hardware"] = hardware
    document["per_dpr"] = sorted(document["per_dpr"], key=lambda entry: entry["dpr"])
    statuses: list[tuple[int, str]] = []
    for entry in document["per_dpr"]:
        on_p95, off_p95 = _p95(entry["heatmap_on"]), _p95(entry["heatmap_off"])
        entry["gate_ms"] = GATE_MS
        entry["status"] = frame_status(on_p95, off_p95)
        entry["delta_p95_on_minus_off_ms"] = round(on_p95 - off_p95, 3) if on_p95 is not None and off_p95 is not None else None
        statuses.append((entry["dpr"], entry["status"]))
    if all(status == "MET" for _, status in statuses):
        document["frame_half_status"] = "MET at DPR 1 and DPR 2"
    else:
        document["frame_half_status"] = "; ".join(f"DPR {dpr}: {status}" for dpr, status in statuses)
    document["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # Sorted keys, recursively, for a stable committed diff.
    return json.loads(json.dumps(document, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=Path(DEFAULT_INPUT), help="the spec output (default %(default)s)")
    parser.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT), help="output JSON (default %(default)s)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source = heatmap_overhead.resolve_path(args.input)
    output = heatmap_overhead.resolve_path(args.output)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("cannot read the spec output as JSON", file=sys.stderr)
        return 2
    try:
        document = build_document(raw, heatmap_overhead.hardware_block())
    except (InvalidMeasurement, KeyError, TypeError) as err:
        print(f"invalid measurement: {type(err).__name__}: {err}" if isinstance(err, InvalidMeasurement) else "invalid measurement: unexpected shape", file=sys.stderr)
        return 2
    try:
        heatmap_overhead.write_result(document, output)
    except heatmap_overhead.PrivacyRefusal as err:
        print(str(err), file=sys.stderr)
        return 1
    print(f"{document['frame_half_status']}; wrote {relative_to_repo(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
