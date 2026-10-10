"""Pre-registration template and protocol validator (EVL-03; D-36, D-37). SYNTHETIC-free."""

from __future__ import annotations

import hashlib

import yaml
from wsi_ai.evaluation.protocol import (
    PROTOCOL_SCHEMA,
    protocol_file_sha256,
    validate_protocol,
)
from wsi_ai.runtime.paths import eval_protocol_path


def _template() -> dict:
    return yaml.safe_load(eval_protocol_path().read_text(encoding="utf-8"))


def test_template_validates_as_template() -> None:
    data = _template()
    assert validate_protocol(data, require_frozen=False) == []
    assert data["schema"] == PROTOCOL_SCHEMA == "eval-protocol/1.0"
    assert data["status"] == "template"


def test_protocol_sha_is_file_bytes(tmp_path) -> None:
    path = eval_protocol_path()
    assert protocol_file_sha256() == hashlib.sha256(path.read_bytes()).hexdigest()
    copy = tmp_path / "eval_protocol.yaml"
    copy.write_bytes(path.read_bytes() + b"# one extra comment line\n")
    assert yaml.safe_load(copy.read_text()) == _template()
    assert protocol_file_sha256(copy) != protocol_file_sha256()
    same = tmp_path / "same.yaml"
    same.write_bytes(path.read_bytes())
    assert protocol_file_sha256(same) == protocol_file_sha256()
