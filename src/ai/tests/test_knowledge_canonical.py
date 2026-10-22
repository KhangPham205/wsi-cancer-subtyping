"""Canonical JSON bytes for every Phase 11 hash (D-36, KB-05 encoding edge).

Equality of hashed text is defined on NFC UTF-8 bytes: ``canonical_json_bytes`` never escapes
non-ASCII and never normalises (callers such as ``compute_chunk_id`` apply NFC first).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata

import pytest
from wsi_ai.knowledge.canonical import canonical_json_bytes, canonical_json_line, sha256_hex


def test_canonical_bytes_sorted_compact_utf8() -> None:
    assert canonical_json_bytes({"b": 1, "a": "hóa"}) == b'{"a":"h\xc3\xb3a","b":1}'
    assert canonical_json_bytes({"z": [1, {"y": None, "x": True}]}) == b'{"z":[1,{"x":true,"y":null}]}'


def test_canonical_bytes_utf8_not_escaped() -> None:
    data = canonical_json_bytes({"term": "hóa mô miễn dịch"})
    assert b"\\u" not in data
    assert data == '{"term":"hóa mô miễn dịch"}'.encode("utf-8")
    assert not data.endswith(b"\n")


def test_canonical_bytes_do_not_normalise() -> None:
    nfd = unicodedata.normalize("NFD", "hóa")
    assert canonical_json_bytes(nfd) != canonical_json_bytes("hóa")
    assert canonical_json_bytes(nfd) == json.dumps(nfd, ensure_ascii=False).encode("utf-8")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_canonical_refuses_nan(value: float) -> None:
    with pytest.raises(ValueError):
        canonical_json_bytes({"x": value})
    with pytest.raises(ValueError):
        canonical_json_line([value])


def test_canonical_line_newline() -> None:
    obj = {"b": [1, 2], "a": "TTF-1"}
    assert canonical_json_line(obj) == canonical_json_bytes(obj) + b"\n"
    assert canonical_json_line(obj).count(b"\n") == 1


def test_sha256_hex() -> None:
    data = canonical_json_bytes({"a": 1})
    assert sha256_hex(data) == hashlib.sha256(data).hexdigest()
    assert sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
