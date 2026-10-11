"""Unit tests for the torch-free spike framework (``experiments/spikes/spikelib.py``)."""

from __future__ import annotations

import getpass
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import spikelib

REPO = Path(__file__).resolve().parents[2]


def _decision(**over):
    base = {"verdict": "GO", "reasons": ["measured"], "recommended": {}, "adr": "ADR-28"}
    base.update(over)
    return base


def _envelope(**over):
    kwargs = dict(
        spike_id="SPK-01",
        name="unit",
        results={"cmu1": {"honesty_level": "REAL-VERIFIED", "value": 1}},
        decision=_decision(),
    )
    kwargs.update(over)
    return spikelib.make_envelope(**kwargs)


# --------------------------------------------------------------------------- envelope
def test_envelope_required_keys():
    env = _envelope()
    assert set(spikelib.ENVELOPE_KEYS) <= set(env)
    assert env["schema"] == "spike-result/1.0"
    assert env["honesty_level"] == "REAL-VERIFIED"
    assert set(env["conditions"]) >= {
        "gpu_used_mib_before",
        "mem_available_bytes_before",
        "swap_used_bytes_before",
        "notes",
    }


def test_conditions_snapshot_samples_the_given_probes():
    snap = spikelib.conditions_snapshot(
        gpu_probe=lambda: 123,
        mem_probe=lambda: {"MemAvailable": 5000, "SwapTotal": 10_000, "SwapFree": 4000},
    )
    assert snap == {
        "gpu_used_mib_before": 123,
        "mem_available_bytes_before": 5000,
        "swap_used_bytes_before": 6000,
    }


def test_envelope_before_values_come_from_the_start_snapshot_not_write_time(monkeypatch):
    """Regression (04-03 Rule 1): ``*_before`` was sampled when the envelope was built, i.e. after the run."""
    monkeypatch.setattr(spikelib, "gpu_used_mib", lambda: 100)
    monkeypatch.setattr(spikelib, "meminfo", lambda: {"MemAvailable": 9000, "SwapTotal": 50, "SwapFree": 40})
    start = spikelib.conditions_snapshot()
    # the measurement ran: by the time the envelope is written the machine looks different
    monkeypatch.setattr(spikelib, "gpu_used_mib", lambda: 900)
    monkeypatch.setattr(spikelib, "meminfo", lambda: {"MemAvailable": 1000, "SwapTotal": 50, "SwapFree": 5})
    env = _envelope(start_snapshot=start)
    cond = env["conditions"]
    assert cond["gpu_used_mib_before"] == 100
    assert cond["mem_available_bytes_before"] == 9000
    assert cond["swap_used_bytes_before"] == 10


def test_envelope_without_snapshot_never_reports_write_time_values_as_before(monkeypatch):
    monkeypatch.setattr(spikelib, "gpu_used_mib", lambda: 900)
    monkeypatch.setattr(spikelib, "meminfo", lambda: {"MemAvailable": 1000, "SwapTotal": 50, "SwapFree": 5})
    cond = _envelope()["conditions"]
    assert cond["gpu_used_mib_before"] is None
    assert cond["mem_available_bytes_before"] is None
    assert cond["swap_used_bytes_before"] is None
    assert 900 not in cond.values() and 1000 not in cond.values()


def test_envelope_blocked_requires_reason():
    with pytest.raises(ValueError):
        _envelope(honesty_level="BLOCKED")
    env = _envelope(honesty_level="BLOCKED", blocked_reason="licence not accepted")
    assert env["blocked_reason"] == "licence not accepted"


def test_envelope_honesty_defaults_to_weakest_item_level():
    results = {
        "a": {"honesty_level": "REAL-VERIFIED"},
        "b": [{"honesty_level": "BLOCKED"}],
    }
    env = _envelope(results=results, blocked_reason="b blocked")
    assert env["honesty_level"] == "BLOCKED"


def test_envelope_decision_must_have_keys_verdict_and_adr():
    with pytest.raises(ValueError):
        _envelope(decision={"verdict": "GO"})
    with pytest.raises(ValueError):
        _envelope(decision=_decision(verdict=" "))
    with pytest.raises(ValueError):
        _envelope(decision=_decision(adr="26"))


# --------------------------------------------------------------------------- sanitize
@pytest.mark.parametrize(
    "value",
    ["/home/x/y", "/etc/passwd", "/ ", "/apix/foo", "/api/../etc/passwd", "/api/chat and /home/u"],
)
def test_sanitize_rejects_absolute_posix_path(value):
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"k": value})
    assert err.value.pointer == "/k" and err.value.kind == "path"
    assert value not in str(err.value)


@pytest.mark.parametrize("value", ["C:\\Users\\x", "D:/data", "\\\\share\\x", "~/data", "file:///x"])
def test_sanitize_rejects_windows_path(value):
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize([value])
    assert err.value.pointer == "/0" and err.value.kind == "path"


def test_sanitize_rejects_tcga_barcode():
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"a": {"b": "case TCGA-05-4244 here"}})
    assert err.value.pointer == "/a/b" and err.value.kind == "tcga_barcode"
    assert "TCGA" not in str(err.value)


def test_sanitize_rejects_gdc_uuid():
    uid = "0A1B2C3D-0000-4abc-8def-0123456789ab"
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"x": uid})
    assert err.value.kind == "gdc_uuid" and uid not in str(err.value)


@pytest.mark.parametrize(
    "value",
    [
        "data/raw/x",
        "tcga_nsclc/slides",
        "a /home/u b",
        "a /media/u b",
        "a /Users/u b",
        "CMU-1.svs",
        "x.TIF",
        "x.tiff",
        "labels.csv",
        "patches.h5",
        "ckpt.pt",
        "m.safetensors",
        "x.svs.part",
    ],
)
def test_sanitize_rejects_data_relative_paths_and_slide_extensions(value):
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"v": value})
    assert err.value.kind == "path"


def test_sanitize_rejects_urls():
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"u": "see https://huggingface.co/timm/x"})
    assert err.value.kind == "url"


def test_sanitize_rejects_bad_keys_without_echoing_them():
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"ok": {"/home/secret": 1}})
    assert err.value.pointer == "/ok" and err.value.kind == "path:key"
    assert "secret" not in str(err.value)


def test_sanitize_rejects_non_json_values():
    with pytest.raises(spikelib.SanitizeError) as err:
        spikelib.sanitize({"p": Path("x")})
    assert err.value.kind == "type"


def test_sanitize_rejects_host_and_user_name():
    for kind, name in (("host_name", socket.gethostname()), ("user_name", getpass.getuser())):
        if len(name) < 4:
            continue
        with pytest.raises(spikelib.SanitizeError) as err:
            spikelib.sanitize({"note": f"run by {name} today"})
        assert err.value.kind in {"host_name", "user_name", kind}
        assert name not in str(err.value)


def test_sanitize_allows_endpoints_digests_ids_and_evidence_pointers():
    allowed = {
        "endpoint": "/api/chat",
        "templated": "/api/slides/{slide_id}/patches/extract",
        "digest": "sha256:845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e",
        "model": "qwen2.5:7b-instruct-q4_K_M",
        "role": "A_j2k",
        "internal": "slide_f1b85e66658ec8c9",
        "evidence": "experiments/benchmarks/llm_runtime.json#/decision",
        "labels": ["LUAD/LUSC", "1/2"],
        "release": "Data Release 46.0 - August 10, 2026",
        "number": 3.5,
        "flag": True,
        "none": None,
    }
    assert spikelib.sanitize(allowed) is allowed


def test_sanitize_internal_ids_forbidden_on_request():
    for value in ("slide_f1b85e66658ec8c9", "ext_8517d0cebf0b6e74", "feat_" + "a" * 16, "inf_" + "b" * 16, "job_" + "c" * 16):
        with pytest.raises(spikelib.SanitizeError) as err:
            spikelib.sanitize({"i": value}, forbid_internal_ids=True)
        assert err.value.kind == "internal_id"


# --------------------------------------------------------------------------- write_result
def test_write_result_rejects_internal_ids(tmp_path):
    env = _envelope(results={"cmu1": {"honesty_level": "REAL-VERIFIED", "extraction": "ext_8517d0cebf0b6e74"}})
    out = tmp_path / "x.json"
    with pytest.raises(spikelib.SanitizeError):
        spikelib.write_result(out, env, allowed_root=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_write_result_refuses_path_outside_allowed_root(tmp_path):
    with pytest.raises(spikelib.SpikePathError):
        spikelib.write_result(tmp_path / "x.json", _envelope())  # default root = benchmarks_dir()


def test_write_result_validates_envelope(tmp_path):
    env = _envelope()
    del env["decision"]
    with pytest.raises(ValueError):
        spikelib.write_result(tmp_path / "x.json", env, allowed_root=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_write_result_atomic_roundtrip(tmp_path, monkeypatch):
    env = _envelope()
    out = tmp_path / "r.json"
    written = spikelib.write_result(out, env, allowed_root=tmp_path)
    assert written == out.resolve()
    text = out.read_text(encoding="utf-8")
    assert json.loads(text) == env
    assert text.endswith("\n") and text.startswith("{\n  ")
    assert list(json.loads(text)) == sorted(json.loads(text))  # sort_keys

    previous = out.read_text(encoding="utf-8")

    def boom(*_a, **_k):
        raise OSError("replace failed")

    monkeypatch.setattr(spikelib.os, "replace", boom)
    with pytest.raises(OSError):
        spikelib.write_result(out, _envelope(name="changed"), allowed_root=tmp_path)
    assert out.read_text(encoding="utf-8") == previous
    assert [p.name for p in tmp_path.iterdir()] == ["r.json"]


# --------------------------------------------------------------------------- paths
def test_repo_root_independent_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert spikelib.repo_root() == REPO
    assert spikelib.benchmarks_dir() == REPO / "experiments" / "benchmarks"
    rel = spikelib.resolve_cli_path("experiments/benchmarks/x.json", kind="benchmark_out")
    assert rel == REPO / "experiments" / "benchmarks" / "x.json"


def test_out_outside_benchmarks_refused(tmp_path):
    for bad in (tmp_path / "x.json", "../x.json", "experiments/benchmarks/../x.json", "data/x.json", "/etc/x.json"):
        with pytest.raises(spikelib.SpikePathError):
            spikelib.resolve_cli_path(bad, kind="benchmark_out")
    with pytest.raises(spikelib.SpikePathError):
        spikelib.resolve_cli_path("experiments/benchmarks/x.txt", kind="benchmark_out")


def test_local_artifact_confined_to_data(tmp_path):
    ok = spikelib.resolve_cli_path("data/spikes/gdc/selection.json", kind="local_artifact")
    assert ok == REPO / "data" / "spikes" / "gdc" / "selection.json"
    for bad in (tmp_path / "x", "experiments/x", "data/../experiments/x", "/etc/x"):
        with pytest.raises(spikelib.SpikePathError):
            spikelib.resolve_cli_path(bad, kind="local_artifact")
    with pytest.raises(ValueError):
        spikelib.resolve_cli_path("x", kind="other")


def test_relative_wsi_env_refused(monkeypatch):
    for var, fn in (
        ("WSI_DATA_DIR", spikelib.raw_dir),
        ("WSI_PROCESSED_DIR", spikelib.processed_dir),
        ("WSI_ENCODER_WEIGHTS_DIR", spikelib.encoder_weights_dir),
    ):
        monkeypatch.setenv(var, "relative/dir")
        with pytest.raises(spikelib.SpikePathError):
            fn()
        monkeypatch.delenv(var)


def test_wsi_env_overrides_data_dirs(tmp_path, monkeypatch):
    for var in ("WSI_DATA_DIR", "WSI_PROCESSED_DIR", "WSI_ENCODER_WEIGHTS_DIR"):
        monkeypatch.delenv(var, raising=False)
    assert spikelib.raw_dir() == REPO / "data" / "raw"
    assert spikelib.processed_dir() == REPO / "data" / "processed"
    assert spikelib.encoder_weights_dir() == REPO / "data" / "models" / "encoders"
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(tmp_path / "proc"))
    monkeypatch.setenv("WSI_ENCODER_WEIGHTS_DIR", str(tmp_path / "enc"))
    assert spikelib.raw_dir() == tmp_path / "raw"
    assert spikelib.processed_dir() == tmp_path / "proc"
    assert spikelib.encoder_weights_dir() == tmp_path / "enc"
    assert spikelib.resolve_cli_path(tmp_path / "proc" / "a.bin", kind="local_artifact") == (tmp_path / "proc" / "a.bin").resolve()


def test_spike_local_dir_name_rules():
    assert spikelib.spike_local_dir("gdc") == REPO / "data" / "spikes" / "gdc"
    for bad in ("../x", "A", "a/b", ""):
        with pytest.raises(spikelib.SpikePathError):
            spikelib.spike_local_dir(bad)


# --------------------------------------------------------------------------- host, stats
def test_host_snapshot_excludes_hostname_and_user():
    snap = spikelib.host_snapshot()
    assert set(snap) == {
        "platform",
        "cpu_model",
        "logical_cpus",
        "ram_total_bytes",
        "gpu_name",
        "gpu_total_mib",
        "nvidia_driver",
    }
    blob = json.dumps(snap)
    for name in (socket.gethostname(), getpass.getuser(), str(Path.home())):
        if len(name) >= 4:
            assert name not in blob


def test_percentiles_and_cosine_stats():
    import numpy as np

    pct = spikelib.percentiles(list(range(1, 101)))
    assert pct == {"p50": pytest.approx(50.5), "p95": pytest.approx(95.05)}
    with pytest.raises(ValueError):
        spikelib.percentiles([])

    rng = np.random.default_rng(0)
    a = rng.normal(size=(16, 8))
    same = spikelib.cosine_stats(a, a)
    assert same["n"] == 16 and same["min"] == pytest.approx(1.0) and same["mean"] == pytest.approx(1.0)
    assert spikelib.cosine_stats(a, -a)["min"] == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        spikelib.cosine_stats(a, a[:, :4])
    with pytest.raises(ValueError):
        spikelib.cosine_stats(a[:0], a[:0])


def test_weakest_honesty_and_package_versions():
    assert spikelib.weakest_honesty([]) == "REAL-VERIFIED"
    assert spikelib.weakest_honesty(["REAL-VERIFIED", "BLOCKED"]) == "BLOCKED"
    with pytest.raises(ValueError):
        spikelib.weakest_honesty(["MAYBE"])
    versions = spikelib.package_versions(["numpy", "definitely-not-installed-xyz"])
    assert versions["numpy"] and versions["definitely-not-installed-xyz"] is None


def test_resource_sampler_collects_a_sample():
    with spikelib.ResourceSampler(interval_s=0.05) as sampler:
        pass
    assert sampler.mem_available_min_bytes is None or sampler.mem_available_min_bytes > 0
    assert set(sampler.ollama_rss_peak) == {"vm", "anon", "file"}


def test_spikelib_is_torch_free():
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import spikelib; "
        "assert 'torch' not in sys.modules; print(spikelib.repo_root())"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(REPO / "experiments" / "spikes")],
        capture_output=True,
        text=True,
        cwd=Path.home(),
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert Path(proc.stdout.strip()) == REPO


def test_resolve_evidence_pointer(tmp_path):
    bench = tmp_path / "experiments" / "benchmarks"
    bench.mkdir(parents=True)
    (bench / "x.json").write_text(json.dumps({"a": [{"b/c": 7}, 2], "t~": 1}))
    assert spikelib.resolve_evidence_pointer("experiments/benchmarks/x.json#/a/0", repo=tmp_path) == {"b/c": 7}
    assert spikelib.resolve_evidence_pointer("experiments/benchmarks/x.json#/a/0/b~1c", repo=tmp_path) == 7
    assert spikelib.resolve_evidence_pointer("experiments/benchmarks/x.json#/t~0", repo=tmp_path) == 1
    for bad in (
        "data/x.json#/a",
        "experiments/benchmarks/x.json",
        "experiments/benchmarks/x.json#/missing",
        "experiments/benchmarks/x.json#/a/9",
        "experiments/benchmarks/nope.json#/a",
        "experiments/benchmarks/../x.json#/a",
    ):
        with pytest.raises(ValueError):
            spikelib.resolve_evidence_pointer(bad, repo=tmp_path)


def test_git_info_shape():
    info = spikelib.git_info(REPO)
    assert set(info) == {"commit", "dirty"}
    assert info["commit"] is None or len(info["commit"]) == 40
