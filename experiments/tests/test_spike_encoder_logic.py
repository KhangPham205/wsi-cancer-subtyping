"""Offline logic tests for SPK-03 (``spike_timm_encoders``).

Nothing here touches the network, a GPU or the real encoder weights: the
network callables are monkeypatched to raise, and the GPU measurements are
operator-run (04-04 Task 4), never pytest.
"""

from __future__ import annotations

import socket
import urllib.request

import pytest
import spike_timm_encoders as s
import spikelib

D31_TABLE = (
    (
        "convnextv2_tiny_in22k_imagenet",
        "convnextv2_tiny.fcmae_ft_in22k_in1k",
        "b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817",
        "6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9",
        114561694,
        "CC-BY-NC-4.0",
    ),
    (
        "swin_tiny_in22k_imagenet",
        "swin_tiny_patch4_window7_224.ms_in22k_ft_in1k",
        "d80a6aa3419a7f825d780d7dfe7fbf78f4a65039",
        "ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f",
        114286722,
        "MIT",
    ),
)


def test_pinned_weights_table_matches_r05():
    got = tuple(
        (p.encoder_id, p.timm_name, p.revision, p.sha256, p.size_bytes, p.license_id) for p in s.PINNED_WEIGHTS
    )
    assert got == D31_TABLE
    assert s.LICENSE_ACCEPT_VALUE == "cc-by-nc-4.0"
    nc = [p.encoder_id for p in s.PINNED_WEIGHTS if p.non_commercial]
    assert nc == ["convnextv2_tiny_in22k_imagenet"]
    # the URL form lives in code only; it embeds the pinned revision
    url = s.weights_url(s.PINNED_WEIGHTS[1])
    assert url.endswith("/resolve/d80a6aa3419a7f825d780d7dfe7fbf78f4a65039/model.safetensors")
    assert "swin_tiny_patch4_window7_224.ms_in22k_ft_in1k" in url


def _block_network(monkeypatch):
    """Patch every network entry point to raise and return the call log."""
    import torch

    calls: list[str] = []

    def boom(name):
        def _raise(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"network call attempted: {name}")

        return _raise

    monkeypatch.setattr(torch.hub, "download_url_to_file", boom("torch.hub.download_url_to_file"))
    monkeypatch.setattr(urllib.request, "urlopen", boom("urllib.request.urlopen"))
    monkeypatch.setattr(socket, "socket", boom("socket.socket"))
    return calls


def test_fetch_refuses_nc_without_accept_license_before_network(monkeypatch, tmp_path):
    monkeypatch.setenv("WSI_ENCODER_WEIGHTS_DIR", str(tmp_path))
    calls = _block_network(monkeypatch)
    rc = s.main(["fetch", "--dest", str(tmp_path / "encoders")])
    assert rc == 3
    assert calls == []
    # a wrong value is refused as well, and still before any network access
    rc = s.main(["fetch", "--accept-license", "cc-by-nc", "--dest", str(tmp_path / "encoders")])
    assert rc == 3
    assert calls == []
    assert not any((tmp_path / "encoders").rglob("*")) if (tmp_path / "encoders").exists() else True


def test_fetch_swin_only_proceeds_without_the_flag(monkeypatch, tmp_path):
    import torch

    monkeypatch.setenv("WSI_ENCODER_WEIGHTS_DIR", str(tmp_path))
    reached: list[str] = []

    def fake_download(url, dst, hash_prefix=None, progress=True):
        reached.append(str(dst))
        raise RuntimeError("patched: no network in tests")

    def no_urlopen(*args, **kwargs):
        reached.append("urlopen")
        raise OSError("patched: no network in tests")

    monkeypatch.setattr(torch.hub, "download_url_to_file", fake_download)
    monkeypatch.setattr(urllib.request, "urlopen", no_urlopen)
    monkeypatch.setattr(socket, "socket", lambda *a, **k: (_ for _ in ()).throw(AssertionError("socket")))
    rc = s.main(["fetch", "--encoder", "swin_tiny_in22k_imagenet", "--dest", str(tmp_path / "encoders")])
    # the MIT weights are allowed to reach the (patched) download call, which fails -> exit 1, nothing left behind
    assert rc == 1
    assert reached and reached[0].endswith("swin_tiny_in22k_imagenet/model.safetensors.part")
    assert not list((tmp_path / "encoders").rglob("*.part"))
    assert not list((tmp_path / "encoders").rglob("model.safetensors"))


def test_fetch_skips_a_verified_existing_file(monkeypatch, tmp_path):
    """An existing file whose size and sha256 match the pin is never downloaded again."""
    monkeypatch.setenv("WSI_ENCODER_WEIGHTS_DIR", str(tmp_path))
    calls = _block_network(monkeypatch)
    payload = b"synthetic weights"
    import hashlib

    pin = s.PinnedWeights(
        encoder_id="swin_tiny_in22k_imagenet",
        timm_name="swin_tiny_patch4_window7_224.ms_in22k_ft_in1k",
        revision="d80a6aa3419a7f825d780d7dfe7fbf78f4a65039",
        sha256=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
        license_id="MIT",
    )
    target = tmp_path / "encoders" / pin.encoder_id / "model.safetensors"
    target.parent.mkdir(parents=True)
    target.write_bytes(payload)
    assert s.verify_pin_file(pin, tmp_path / "encoders") == {
        "present": True,
        "size_ok": True,
        "sha256_ok": True,
        "size_bytes": len(payload),
    }
    record = s.fetch_pin(pin, tmp_path / "encoders")
    assert record["download_method"] == "already_present"
    assert calls == []
    target.write_bytes(payload + b"x")
    assert s.verify_pin_file(pin, tmp_path / "encoders")["sha256_ok"] is False


def test_cosine_min_rule():
    assert s.cosine_rule({"min": 0.999}) is True  # inclusive
    assert s.cosine_rule({"min": 0.9989}) is False
    assert s.cosine_rule({"min": 1.0}) is True
    # the rule uses the minimum, not the mean
    assert s.cosine_rule({"min": 0.99, "mean": 0.99999}) is False
    stats = s.precision_entry(spikelib.cosine_stats([[1.0, 0.0], [1.0, 0.0]], [[1.0, 0.0], [1.0, 0.0]]))
    assert stats["meets_min_0999"] is True and stats["min"] == pytest.approx(1.0)


def test_recommend_precision_follows_phase8_d18():
    assert s.recommend_precision(fp16_meets=True, bf16_meets=True) == "fp16"
    assert s.recommend_precision(fp16_meets=False, bf16_meets=True) == "bf16"
    assert s.recommend_precision(fp16_meets=False, bf16_meets=False) == "fp32"
    assert s.recommend_precision(fp16_meets=None, bf16_meets=None) is None


def test_golden_recipe_input_is_deterministic():
    a = s.golden_recipe_input()
    b = s.golden_recipe_input()
    assert tuple(a.shape) == (2, 3, 256, 256)
    assert str(a.dtype) == "torch.uint8"
    assert bool((a == b).all())
    assert not bool((a == s.golden_recipe_input(seed=1235)).all())


def test_run_results_use_role_label():
    block = s.slide_block("CMU-1.svs", "ext_8517d0cebf0b6e74", patch_count=4524)
    assert block["slide_role"] == "cmu1"
    results = {"slide": block, "encoders": {}}
    spikelib.sanitize(results, forbid_internal_ids=True)  # no ext_/slide_ value, no file name
    assert "ext_" not in repr(block) and "CMU" not in repr(block)
    assert s.slide_block("other.svs", "ext_0123456789abcdef", patch_count=1)["slide_role"] == "custom"


def test_window_verdict_thresholds_are_inclusive():
    gib = 2**30
    ok = s.window_verdict(gpu_used_mib=1024, mem_available=int(3.5 * gib), ps_models=[])
    assert ok["reasons"] == [] and ok["warn_low_memory"] is True
    assert s.window_verdict(gpu_used_mib=1025, mem_available=8 * gib, ps_models=[])["reasons"] == ["gpu_busy"]
    low = s.window_verdict(gpu_used_mib=400, mem_available=int(3.5 * gib) - 1, ps_models=[])
    assert low["reasons"] == ["mem_available_low"]
    resident = s.window_verdict(gpu_used_mib=400, mem_available=8 * gib, ps_models=["m"])
    assert resident["reasons"] == ["ollama_models_resident"]
    assert resident["warn_low_memory"] is False
    # unknown telemetry never blocks, it is reported
    unknown = s.window_verdict(gpu_used_mib=None, mem_available=None, ps_models=[])
    assert unknown["reasons"] == [] and unknown["gpu_telemetry"] is False


def test_decision_verdicts():
    good = {"honesty_level": "REAL-VERIFIED", "offline_load_ok": True}
    both = {"convnextv2_tiny_in22k_imagenet": good, "swin_tiny_in22k_imagenet": good}
    d = s.decide(both, {"convnextv2_tiny_in22k_imagenet": "fp16", "swin_tiny_in22k_imagenet": "fp16"}, "torch_hub")
    assert d["verdict"] == "go" and d["adr"] == "ADR-31"
    assert d["recommended"]["download_method"] == "torch_hub"
    declined = {
        "convnextv2_tiny_in22k_imagenet": {"honesty_level": "BLOCKED", "blocked_reason": "licence_not_accepted"},
        "swin_tiny_in22k_imagenet": good,
    }
    d = s.decide(declined, {}, None)
    assert d["verdict"] == "fallback" and "licence_not_accepted" in d["reasons"][0]
    broken = {
        "convnextv2_tiny_in22k_imagenet": {"honesty_level": "BLOCKED", "blocked_reason": "timm_incompatible"},
        "swin_tiny_in22k_imagenet": {"honesty_level": "BLOCKED", "blocked_reason": "timm_incompatible"},
    }
    assert s.decide(broken, {}, None)["verdict"] == "blocked"
