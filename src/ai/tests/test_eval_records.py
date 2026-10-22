"""Phase 17 harness records: the D-01 fingerprint and the D-49 ``metric-record/1.0`` (17-05)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from wsi_ai.evaluation import records as rec
from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS


def _fields(**over):
    base = dict(
        metric="recall_at_k",
        metric_family="retrieval",
        value=0.5,
        reason=None,
        ci95=(0.25, 0.75),
        ci_method="cluster_bootstrap_percentile",
        n_items=40,
        n_groups=20,
        unit="fraction",
        split="dev",
        lang="en",
        system_or_condition="R1",
        intent="next_steps",
        category=None,
        evaluator=None,
        honesty_level="REAL-VERIFIED",
        honesty_note="dev (used for decisions)",
        m1_provenance="trained_on_labeled_data",
        test_access_count=0,
    )
    base.update(over)
    return base


def test_config_fingerprint_canonical_and_prefixed() -> None:
    a = {"b": 1, "a": [1, 2, {"y": 2, "x": 1}]}
    b = {"a": [1, 2, {"x": 1, "y": 2}], "b": 1}
    for prefix in ("rcfg_", "gcfg_", "scfg_"):
        value = rec.config_fingerprint(prefix, a)
        assert value == rec.config_fingerprint(prefix, b)
        assert rec.FINGERPRINT_PATTERN.match(value)
        assert value.startswith(prefix) and len(value) == len(prefix) + 16
    assert rec.config_fingerprint("rcfg_", a) != rec.config_fingerprint("gcfg_", a)
    assert rec.config_fingerprint("rcfg_", a) != rec.config_fingerprint("rcfg_", {"a": 1})
    with pytest.raises(ValueError):
        rec.config_fingerprint("xcfg_", a)
    with pytest.raises(ValueError):
        rec.config_fingerprint("rcfg", a)


def test_config_fingerprint_non_ascii_stable() -> None:
    payload = {"q": "Ung thư phổi", "k": 1}
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert "\\u" not in text
    expected = "rcfg_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    assert rec.config_fingerprint("rcfg_", payload) == expected
    assert rec.canonical_json(payload) == text
    # the ASCII-escaped encoding would hash differently: this is why test_lock.canonical_json is not reused
    escaped = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert "rcfg_" + hashlib.sha256(escaped.encode("utf-8")).hexdigest()[:16] != expected


def test_metric_record_requires_ci_family_and_honesty_fields() -> None:
    ok = rec.validate_metric_record(_fields())
    assert ok.metric_family == "retrieval" and ok.ci95 == (0.25, 0.75)
    row = rec.metric_record(**_fields())
    assert row["schema"] == rec.METRIC_RECORD_SCHEMA and row["ci95"] == [0.25, 0.75]
    assert len(set(row) - {"schema"}) == 19

    # all 19 fields are required
    for name in _fields():
        partial = _fields()
        del partial[name]
        with pytest.raises(ValueError):
            rec.validate_metric_record(partial)
    # extra="forbid"
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(surprise=1))
    # value None needs a reason; a defined value needs none
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(value=None, ci95=None, ci_method=None))
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(value=None, reason="  ", ci95=None, ci_method=None))
    undefined = rec.validate_metric_record(
        _fields(value=None, reason="no_relevant_judged", ci95=None, ci_method=None)
    )
    assert undefined.value is None
    # a ci95 requires a ci_method
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(ci_method=None))
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(ci_method=""))
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(ci95=(0.9, 0.1)))
    # vocabularies
    for family in rec.METRIC_FAMILIES:
        rec.validate_metric_record(_fields(metric_family=family))
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(metric_family="vision"))
    for level in HONESTY_LEVELS:
        rec.validate_metric_record(_fields(honesty_level=level))
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(honesty_level="VERIFIED"))
    # non-finite values and a wrong schema are refused
    with pytest.raises(ValueError):
        rec.validate_metric_record(_fields(value=float("nan")))
    with pytest.raises(ValueError):
        rec.validate_metric_record({**_fields(), "schema": "metric-record/9.9"})
    assert rec.METRIC_FAMILIES == ("retrieval", "generation_quality", "safety", "audit", "systems")


def test_metrics_file_envelope_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "out" / "metrics.json"
    rows = [
        _fields(),
        _fields(metric="nli_support", metric_family="generation_quality", lang="vi", value=None,
                reason="blocked: synthetic M1", ci95=None, ci_method=None, honesty_level="BLOCKED"),
    ]
    rec.write_metrics_file(path, rows, language_adherence={"vi": {"n": 3}}, comparisons=[])
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema"] == "metric-records/1.0"
    assert len(payload["records"]) == 2
    assert all(r["schema"] == "metric-record/1.0" for r in payload["records"])
    assert payload["language_adherence"] == {"vi": {"n": 3}} and payload["comparisons"] == []
    back = rec.read_metrics_file(path)
    assert [r.metric for r in back] == ["recall_at_k", "nli_support"]
    assert back[1].value is None and back[1].honesty_level == "BLOCKED"
    assert list(path.parent.glob("*.tmp")) == []

    # one invalid row writes nothing and leaves an existing file untouched
    before = path.read_bytes()
    with pytest.raises(ValueError):
        rec.write_metrics_file(path, [_fields(), _fields(metric_family="nope")])
    assert path.read_bytes() == before
    assert list(path.parent.glob("*.tmp")) == []
    # the reserved envelope key cannot be shadowed by a family block
    with pytest.raises(ValueError):
        rec.write_metrics_file(path, [_fields()], schema="other/1.0")
    assert path.read_bytes() == before
    # a file with another schema is refused on read
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": "other/1.0", "records": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        rec.read_metrics_file(bad)
