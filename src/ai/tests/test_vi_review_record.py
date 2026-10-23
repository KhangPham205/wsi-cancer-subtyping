"""Vietnamese review-record gate (Phase 15, UI-05, D-69, D-70).

Absent record: every scoped marker stays UNVERIFIED and UI-05 is BLOCKED.
Present record: every scoped file sha256 equals ``sha256_after`` and every
marker is reviewed. The tmp-based logic tests prove the verify procedure
both ways regardless of the live record state.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml

from wsi_ai.runtime.paths import repo_root

RECORD = repo_root() / "knowledge" / "reviews" / "language" / "vi_wording_v1.yaml"

TEXT_SETS = (
    "safety_texts.v1",
    "report_ui.v1",
    "assistant_ui.v1",
)


def _text_path(name: str) -> Path:
    return repo_root() / "src" / "ai" / "wsi_ai" / "generation" / "texts" / f"{name}.vi.yaml"


def _marker_statuses() -> dict[str, str]:
    """Every scoped VI marker: path plus ``unverified``/``reviewed``."""
    markers: dict[str, str] = {}
    for name in TEXT_SETS:
        data = yaml.safe_load(_text_path(name).read_text(encoding="utf-8"))
        markers[f"texts/{name}"] = str(data.get("review_status"))
    suggested = yaml.safe_load(
        (repo_root() / "src" / "ai" / "wsi_ai" / "generation" / "texts"
         / "suggested_questions.v1.yaml").read_text(encoding="utf-8")
    )
    markers["texts/suggested_questions.v1"] = str(suggested.get("vi_review")).lower()
    glossary = yaml.safe_load(
        (repo_root() / "knowledge" / "glossary" / "nsclc_terms.en-vi.yaml").read_text(encoding="utf-8")
    )
    markers["glossary/nsclc_terms"] = str((glossary.get("review") or {}).get("status")).lower()
    review_ts = (repo_root() / "src" / "frontend" / "src" / "i18n" / "review.ts").read_text(encoding="utf-8")
    markers["frontend/review.ts"] = (
        "unverified" if 'status: "UNVERIFIED"' in review_ts else "reviewed"
    )
    return markers


def _verify_record(record_path: Path, root: Path | None = None) -> list[str]:
    """Hash mismatches of a ``vi-review/1.0`` record (empty when clean)."""
    base = root if root is not None else repo_root()
    record = yaml.safe_load(record_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    if record.get("schema") != "vi-review/1.0":
        problems.append("schema")
    for entry in record.get("scope", []):
        target = base / entry["path"]
        if not target.is_file():
            problems.append(f"missing:{entry['path']}")
            continue
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest != entry.get("sha256_after"):
            problems.append(f"stale:{entry['path']}")
    return problems


def test_record_absent_all_unverified() -> None:
    """No reviewer yet: the record is absent and every marker is unverified (UI-05 BLOCKED)."""
    if RECORD.is_file():
        pytest.skip("review record landed; the present-record test owns this state")
    assert not RECORD.is_file()
    markers = _marker_statuses()
    assert markers, "no scoped markers found"
    assert all(status == "unverified" for status in markers.values()), markers


def test_record_present_hashes_match() -> None:
    """With a reviewer record: hashes match and every marker is reviewed."""
    if not RECORD.is_file():
        pytest.skip("review blocked: no native Vietnamese medical reviewer arranged yet")
    assert _verify_record(RECORD) == []
    assert all(status == "reviewed" for status in _marker_statuses().values())


def test_verify_logic_accepts_matching_record(tmp_path: Path) -> None:
    scoped = tmp_path / "scoped.vi.yaml"
    scoped.write_text("review_status: reviewed\ntexts:\n  a:\n    b: x\n", encoding="utf-8")
    digest = hashlib.sha256(scoped.read_bytes()).hexdigest()
    record = tmp_path / "vi_wording_v1.yaml"
    record.write_text(
        yaml.safe_dump({"schema": "vi-review/1.0", "scope": [{"path": "scoped.vi.yaml", "sha256_after": digest}]}),
        encoding="utf-8",
    )
    assert _verify_record(record, tmp_path) == []


def test_verify_logic_rejects_tampered_file(tmp_path: Path) -> None:
    scoped = tmp_path / "scoped.vi.yaml"
    scoped.write_text("review_status: reviewed\n", encoding="utf-8")
    record = tmp_path / "vi_wording_v1.yaml"
    record.write_text(
        yaml.safe_dump(
            {"schema": "vi-review/1.0", "scope": [{"path": "scoped.vi.yaml", "sha256_after": "0" * 64}]}
        ),
        encoding="utf-8",
    )
    assert _verify_record(record, tmp_path) == ["stale:scoped.vi.yaml"]
