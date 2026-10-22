"""The strict curated-YAML loader (RESEARCH Pattern 1, Pitfall 1)."""

from __future__ import annotations

import pytest
from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.errors import RegistryError


def _issue(exc: RegistryError):
    assert len(exc.issues) == 1
    return exc.issues[0]


def test_yaml_duplicate_key_rejected():
    text = "sources:\n  - id: a\n    title: first-secret-title\n    title: second-secret-title\n"
    with pytest.raises(RegistryError) as excinfo:
        load_strict(text, origin="sources.yaml")
    issue = _issue(excinfo.value)
    assert issue.code == "yaml_invalid"
    assert issue.source_id is None
    assert issue.detail == "sources.yaml:4"


def test_yaml_duplicate_top_level_key_rejected():
    with pytest.raises(RegistryError) as excinfo:
        load_strict(b"dup: 1\ndup: 2\n", origin="kg.yaml")
    assert _issue(excinfo.value).detail == "kg.yaml:2"


def test_yaml_no_bool_or_date_coercion():
    data = load_strict(
        "jurisdiction: NO\nsource_version: 2025-05-15\nflag: off\nyes_word: yes\ntitled: True\n"
        "ok: true\nnot_ok: false\ncount: 3\nversion: '26.08'\n",
        origin="sources.yaml",
    )
    assert data == {
        "jurisdiction": "NO",
        "source_version": "2025-05-15",
        "flag": "off",
        "yes_word": "yes",
        "titled": "True",
        "ok": True,
        "not_ok": False,
        "count": 3,
        "version": "26.08",
    }
    assert type(data["ok"]) is bool and type(data["source_version"]) is str


def test_yaml_bytes_and_empty_document():
    assert load_strict("hóa mô: miễn dịch\n".encode(), origin="glossary.yaml") == {"hóa mô": "miễn dịch"}
    assert load_strict("", origin="empty.yaml") is None


def test_yaml_error_message_has_no_value():
    secret = "s3cr3t-value"
    bad_inputs = [
        f"a: [unclosed, {secret}\n",
        f"key: {secret}\nkey: other\n",
        f"x: !!python/object:os.system {secret}\n",
        b"title: \xff" + secret.encode() + b"\n",
    ]
    for text in bad_inputs:
        with pytest.raises(RegistryError) as excinfo:
            load_strict(text, origin="sources.yaml")
        message = str(excinfo.value)
        assert secret not in message
        assert "other" not in message
        assert _issue(excinfo.value).detail.startswith("sources.yaml:")
        assert excinfo.value.__cause__ is None
