"""The VI review packet lists every scoped VI string (15-03 Task 7, D-67, D-68).

Builds the packet from the real scope file plus a fresh
``export-i18n.ts`` catalogue into tmp (never the repository ``data/``
tree) and proves CSV/MD coverage independently: the expected
``(file, key)`` set is recomputed here from the same sources, so a
dropped string fails loudly. Verdict columns stay empty until the
reviewer returns the CSV (Q-F); UI-05 stays BLOCKED meanwhile.
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
FRONTEND = REPO / "src" / "frontend"
SCOPE = REPO / "experiments" / "i18n" / "vi_review_scope.yaml"

EXPECTED_COLUMNS = (
    "item_id", "file", "key", "context", "en", "vi_current",
    "verdict", "vi_proposed", "note",
)


def _flatten(mapping, prefix, flat) -> None:
    if isinstance(mapping, dict):
        for key, value in mapping.items():
            _flatten(value, f"{prefix}.{key}" if prefix else str(key), flat)
    elif isinstance(mapping, str):
        flat[prefix] = mapping


def _expected_keys(export_path: Path) -> set[tuple[str, str]]:
    scope = yaml.safe_load(SCOPE.read_text(encoding="utf-8"))
    expected: set[tuple[str, str]] = set()
    # The fresh tmp export from _build_packet, never a stale git-ignored copy under data/reviews/.
    export = json.loads(export_path.read_text(encoding="utf-8")) if export_path.is_file() else None
    for entry in scope["files"]:
        path = str(entry["path"])
        kind = str(entry["kind"])
        if kind == "ts-catalogue":
            assert export is not None, "run export-i18n.ts first for the catalogue keys"
            for key in export["vi"]:
                expected.add((path, key))
        elif kind == "text-set":
            data = yaml.safe_load((REPO / path).read_text(encoding="utf-8"))
            flat: dict = {}
            _flatten(data.get("texts", {}), "", flat)
            for key in flat:
                expected.add((path, key))
        elif kind == "suggested-questions":
            data = yaml.safe_load((REPO / path).read_text(encoding="utf-8"))
            for question in data.get("questions", []):
                expected.add((path, f"questions.{question.get('key')}"))
        elif kind == "glossary":
            data = yaml.safe_load((REPO / path).read_text(encoding="utf-8"))
            for term in data.get("terms", []):
                expected.add((path, f"terms.{term.get('id')}"))
    return expected


def _build_packet(tmp_path: Path) -> Path:
    export_path = tmp_path / "i18n_export.json"
    proc = subprocess.run(
        [str(FRONTEND / "node_modules" / ".bin" / "vite-node"),
         "scripts/export-i18n.ts", "--out", str(export_path)],
        capture_output=True, text=True, cwd=FRONTEND, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    out = tmp_path / "packet"
    sys.path.insert(0, str(REPO / "experiments" / "i18n"))
    try:
        from build_vi_review_packet import main as build_main

        assert build_main(["build", "--scope", str(SCOPE),
                           "--frontend-export", str(export_path), "--out", str(out)]) == 0
    finally:
        sys.path.remove(str(REPO / "experiments" / "i18n"))
    return out


def test_packet_lists_every_scoped_vi_string(tmp_path: Path) -> None:
    out = _build_packet(tmp_path)
    assert (out / "packet.md").is_file()
    with open(out / "packet.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows, "packet.csv holds no rows"
    assert tuple(rows[0].keys()) == EXPECTED_COLUMNS
    packet_keys = {(row["file"], row["key"]) for row in rows}
    assert packet_keys == _expected_keys(tmp_path / "i18n_export.json")
    assert all(row["en"] for row in rows)
    assert all(row["verdict"] == "" and row["vi_proposed"] == "" for row in rows)
