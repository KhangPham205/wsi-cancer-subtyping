"""Dual-path encoder specs (Phase 8 plan 08-04): pins, order, validation, licence gating, weights CLI.

Everything here is torch-free: the specs are metadata, and the weights CLI downloader is a seam that tests
replace, so no test touches the network or the real 114 MB weight files.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.error
from dataclasses import replace

import pytest
from wsi_ai.features import encoder_specs as es
from wsi_ai.features import weights
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    DUAL_PATH_PREPROCESSING,
    ENCODER_SPECS,
    IMAGENET_MEAN,
    IMAGENET_STD,
    PreprocessingConfig,
)

RESNET_ID = "resnet50_trunc_imagenet"
CONVNEXT_ID = "convnextv2_tiny_in22k_imagenet"
SWIN_ID = "swin_tiny_in22k_imagenet"
DUAL_IDS = (CONVNEXT_ID, SWIN_ID)
RESNET_FINGERPRINT = "527fffca099d25b1"
DUAL_FINGERPRINT = "9762f2843cec838d"


# --------------------------------------------------------------------------- spec registry (D-02..D-07)
def test_resnet_fingerprint_pinned():
    assert ENCODER_SPECS[RESNET_ID].preprocessing.fingerprint() == RESNET_FINGERPRINT


def test_resnet_preprocessing_dict_unchanged():
    assert ENCODER_SPECS[RESNET_ID].preprocessing.to_dict() == {
        "resize_to": None,
        "interpolation": "bilinear",
        "mean": list(IMAGENET_MEAN),
        "std": list(IMAGENET_STD),
        "color_space": "RGB",
        "value_scale": "divide_by_255",
    }
    assert set(ENCODER_SPECS[RESNET_ID].preprocessing.to_dict()) == {
        "color_space",
        "interpolation",
        "mean",
        "resize_to",
        "std",
        "value_scale",
    }


@pytest.mark.parametrize("encoder_id", DUAL_IDS)
def test_dual_encoders_share_pinned_fingerprint(encoder_id):
    assert ENCODER_SPECS[encoder_id].preprocessing.fingerprint() == DUAL_FINGERPRINT
    assert ENCODER_SPECS[encoder_id].preprocessing is DUAL_PATH_PREPROCESSING


def test_registry_order_default_first():
    assert list(ENCODER_SPECS)[:3] == [RESNET_ID, CONVNEXT_ID, SWIN_ID]
    assert list(ENCODER_SPECS)[3] == "phikon_v2"
    assert DEFAULT_ENCODER_ID == RESNET_ID
    assert next(iter(ENCODER_SPECS)) == DEFAULT_ENCODER_ID


@pytest.mark.parametrize(
    ("encoder_id", "sha", "size", "license_id", "needs_acceptance", "pooling"),
    [
        (
            CONVNEXT_ID,
            "6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9",
            114561694,
            "cc-by-nc-4.0",
            True,
            "gap_prelogits",
        ),
        (
            SWIN_ID,
            "ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f",
            114286722,
            "mit",
            False,
            "gap",
        ),
    ],
)
def test_dual_spec_pins(encoder_id, sha, size, license_id, needs_acceptance, pooling):
    spec = ENCODER_SPECS[encoder_id]
    assert spec.weights_sha256_prefix == sha
    assert len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)
    assert spec.weights_revision and spec.weights_revision in spec.weights_url
    assert spec.weights_size_bytes == size
    assert spec.embedding_dim == 768
    assert spec.library == "timm"
    assert spec.weights_filename.endswith(".safetensors")
    assert spec.library_model_name and spec.library_model_name in spec.weights_url
    assert spec.pooling in {"gap", "gap_prelogits"} and spec.pooling == pooling
    assert spec.license_id == license_id
    assert spec.license_requires_acceptance is needs_acceptance
    assert spec.license_url
    assert spec.encoder_version == "1.0.0"
    assert spec.category == "ImageNet-pretrained engineering baseline"
    assert spec.pretraining_domain == "natural_images"
    assert spec.architecture == f"timm {spec.library_model_name} frozen backbone + {spec.pooling} (768-d)"


def test_resnet_spec_gains_only_descriptive_fields():
    spec = ENCODER_SPECS[RESNET_ID]
    assert spec.library == "torchvision"
    assert spec.license_id == "bsd-3-clause"
    assert spec.license_requires_acceptance is False
    assert (spec.library_model_name, spec.weights_revision, spec.weights_size_bytes) == (None, None, None)
    assert (spec.license_url, spec.auto_precision, spec.pooling) == (None, None, "gap")


_BASE = {"mean": IMAGENET_MEAN, "std": IMAGENET_STD}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resize_to": 224, "interpolation": "bicubic", "resize_backend": "cuda"},
        {"resize_to": None, "interpolation": "bicubic", "resize_backend": "torch"},
        {"resize_to": 224, "interpolation": "lanczos", "resize_backend": "torch"},
        {"resize_to": 224, "interpolation": "bicubic", "antialias": True},
        {"resize_to": 224, "interpolation": "bicubic", "antialias": False, "resize_backend": "pil"},
    ],
)
def test_preprocessing_config_validation(kwargs):
    with pytest.raises(ValueError):
        PreprocessingConfig(**_BASE, **kwargs)


def test_preprocessing_config_valid_combinations():
    assert DUAL_PATH_PREPROCESSING.to_dict()["antialias"] is True
    assert DUAL_PATH_PREPROCESSING.to_dict()["resize_backend"] == "torch"
    assert ENCODER_SPECS[RESNET_ID].preprocessing.resize_backend is None
    PreprocessingConfig(**_BASE, resize_to=224, interpolation="bilinear", resize_backend="torch")
    PreprocessingConfig(**_BASE, resize_to=224, interpolation="bilinear", resize_backend="pil")
    PreprocessingConfig(**_BASE, resize_to=None, interpolation="bilinear", resize_backend="pil")


def test_no_contingency_specs_registered():
    assert len(ENCODER_SPECS) == 4
    assert not [k for k in ENCODER_SPECS if "nano" in k or "avg2x2" in k]


# --------------------------------------------------------------------------- licence-aware availability (D-14, D-15)

PAYLOAD = b"synthetic dual-path weights payload"
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()
NC_ID = "synthetic_nc_encoder"
MIT_ID = "synthetic_mit_encoder"


@pytest.fixture
def nc_spec(monkeypatch):
    spec = replace(
        ENCODER_SPECS[CONVNEXT_ID],
        encoder_id=NC_ID,
        weights_sha256_prefix=PAYLOAD_SHA,
        weights_size_bytes=len(PAYLOAD),
    )
    monkeypatch.setitem(ENCODER_SPECS, NC_ID, spec)
    return spec


@pytest.fixture
def mit_spec(monkeypatch):
    spec = replace(
        ENCODER_SPECS[SWIN_ID],
        encoder_id=MIT_ID,
        weights_sha256_prefix=PAYLOAD_SHA,
        weights_size_bytes=len(PAYLOAD),
    )
    monkeypatch.setitem(ENCODER_SPECS, MIT_ID, spec)
    return spec


def _install(spec, weights_dir, payload=PAYLOAD):
    path = es.encoder_weights_path(spec, weights_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _write_replace(path, text):
    """Write like the weights CLI does (tmp + os.replace), so the record cache sees a new inode."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _record(spec, weights_dir, sha, *, license_id=None):
    record = es.build_license_record(
        spec, sha, accepted_via="accept", accepted_at="2026-10-17T00:00:00+00:00"
    )
    if license_id is not None:
        record["license_id"] = license_id
    _write_replace(es.license_record_path(spec, weights_dir), json.dumps(record))


def test_verify_weights_file_checks_the_full_pin(nc_spec, tmp_path):
    assert es.verify_weights_file(nc_spec, tmp_path) is None  # absent
    _install(nc_spec, tmp_path)
    assert es.verify_weights_file(nc_spec, tmp_path) == PAYLOAD_SHA
    _install(nc_spec, tmp_path, b"another payload")
    assert es.verify_weights_file(nc_spec, tmp_path) is None


def test_tampered_weights_refused(nc_spec, tmp_path):
    _install(nc_spec, tmp_path, b"tampered bytes")
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False
    assert "checksum" in info["reason"]
    assert info["license_accepted"] is None  # checksum precedes licence
    assert info["weights_sha256"] is None


def test_nc_weights_unavailable_without_acceptance_record(nc_spec, tmp_path):
    _install(nc_spec, tmp_path)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False
    assert info["license_accepted"] is False
    assert info["reason"] == (
        f"Licence cc-by-nc-4.0 has not been accepted. Run: python -m wsi_ai.features.weights accept "
        f"--encoder {NC_ID} --dest <weights_dir> --accept-license cc-by-nc-4.0"
    )


def test_acceptance_record_bound_to_sha(nc_spec, tmp_path):
    _install(nc_spec, tmp_path)
    _record(nc_spec, tmp_path, PAYLOAD_SHA)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is True
    assert info["license_accepted"] is True
    assert info["weights_sha256"] == PAYLOAD_SHA
    assert info["reason"] is None
    # a record for a different file digest counts as no record
    _record(nc_spec, tmp_path, "0" * 64)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False and info["license_accepted"] is False
    # a record naming another licence counts as no record
    _record(nc_spec, tmp_path, PAYLOAD_SHA, license_id="mit")
    assert es.encoder_availability(nc_spec, tmp_path)["license_accepted"] is False
    # an unparseable record counts as absent
    _write_replace(es.license_record_path(nc_spec, tmp_path), "{not json")
    assert es.read_license_record(nc_spec, tmp_path) is None
    assert es.encoder_availability(nc_spec, tmp_path)["license_accepted"] is False


def test_license_record_has_exactly_the_d15_keys(nc_spec):
    record = es.build_license_record(nc_spec, PAYLOAD_SHA, accepted_via="download", accepted_at="2026-10-17T00:00:00Z")
    assert set(record) == {
        "schema",
        "encoder_id",
        "license_id",
        "license",
        "license_url",
        "weights_url",
        "weights_sha256",
        "accepted_at",
        "accepted_via",
    }
    assert record["schema"] == "license-acceptance/1.0" == es.LICENSE_RECORD_SCHEMA
    assert es.LICENSE_RECORD_FILENAME == "LICENSE_ACCEPTED.json"
    with pytest.raises(ValueError):
        es.build_license_record(nc_spec, PAYLOAD_SHA, accepted_via="api", accepted_at="x")


def test_unavailable_reason_contains_no_path(nc_spec, tmp_path):
    reasons = [es.encoder_availability(nc_spec, tmp_path)["reason"]]  # not installed
    _install(nc_spec, tmp_path, b"tampered bytes")
    reasons.append(es.encoder_availability(nc_spec, tmp_path)["reason"])  # checksum
    _install(nc_spec, tmp_path)
    reasons.append(es.encoder_availability(nc_spec, tmp_path)["reason"])  # licence
    assert all(reasons)
    for reason in reasons:
        assert str(tmp_path) not in reason
        assert tmp_path.name not in reason
        assert nc_spec.weights_filename not in reason
        assert "/tmp" not in reason


def test_mit_spec_needs_no_record(mit_spec, tmp_path):
    _install(mit_spec, tmp_path)
    info = es.encoder_availability(mit_spec, tmp_path)
    assert info["available"] is True
    assert info["license_accepted"] is None
    assert info["weights_sha256"] == PAYLOAD_SHA
    assert not es.license_record_path(mit_spec, tmp_path).exists()


def test_encoder_specs_and_weights_import_torch_free():
    code = (
        "import sys, wsi_ai.features.encoder_specs, wsi_ai.features.weights;"
        "bad = [m for m in ('torch', 'torchvision', 'timm') if m in sys.modules];"
        "assert not bad, bad"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


# --------------------------------------------------------------------------- weights CLI (D-14..D-17, D-50)
class _Downloader:
    """Replacement for ``weights._download_url_to_file``: never touches the network."""

    def __init__(self, *, payload: bytes | None = PAYLOAD, error: BaseException | None = None) -> None:
        self.payload = payload
        self.error = error
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, url: str, dst: str, sha256_hex: str) -> None:
        self.calls.append((url, dst, sha256_hex))
        if self.error is not None:
            raise self.error
        assert self.payload is not None
        with open(dst, "wb") as handle:
            handle.write(self.payload)


def _install_downloader(monkeypatch, **kwargs) -> _Downloader:
    downloader = _Downloader(**kwargs)
    monkeypatch.setattr(weights, "_download_url_to_file", downloader)
    return downloader


def _stderr_errors(captured: str) -> list[dict]:
    found = []
    for line in captured.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and "error" in obj:
            found.append(obj)
    return found


def _run(capsys, *argv):
    code = weights.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _read_record(spec, weights_dir):
    return json.loads(es.license_record_path(spec, weights_dir).read_text(encoding="utf-8"))


def test_download_nc_refused_without_accept_license(nc_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch)
    code, _out, err = _run(capsys, "download", "--encoder", NC_ID, "--dest", tmp_path)
    assert code == 2
    assert downloader.calls == []
    assert not any(tmp_path.iterdir())
    assert nc_spec.license_url in err and nc_spec.source in err
    assert "non-commercial use only; any checkpoint trained on these features inherits the restriction" in err
    errors = _stderr_errors(err)
    assert len(errors) == 1 and errors[0]["error"] == "license_not_accepted"
    assert set(errors[0]) == {"error", "reason", "message"}


def test_accept_license_value_must_match(nc_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch)
    code, _out, err = _run(capsys, "download", "--encoder", NC_ID, "--dest", tmp_path, "--accept-license", "mit")
    assert code == 2 and downloader.calls == []
    assert _stderr_errors(err)[0]["error"] == "license_not_accepted"
    # the comparison is case-insensitive against spec.license_id
    code, _out, _err = _run(capsys, "download", "--encoder", NC_ID, "--dest", tmp_path, "--accept-license", "CC-BY-NC-4.0")
    assert code == 0 and len(downloader.calls) == 1


def test_download_nc_with_accept_license_installs_and_records(nc_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch)
    code, out, _err = _run(
        capsys, "download", "--encoder", NC_ID, "--dest", tmp_path, "--accept-license", "cc-by-nc-4.0"
    )
    assert code == 0
    assert len(downloader.calls) == 1
    url, dst, sha = downloader.calls[0]
    assert url == nc_spec.weights_url and sha == PAYLOAD_SHA
    assert es.encoder_weights_path(nc_spec, tmp_path).read_bytes() == PAYLOAD
    record = _read_record(nc_spec, tmp_path)
    assert record["weights_sha256"] == PAYLOAD_SHA
    assert record["accepted_via"] == "download" and record["license_id"] == "cc-by-nc-4.0"
    assert not list((tmp_path / NC_ID).glob("*.tmp*"))
    code, out, _err = _run(capsys, "status", "--dest", tmp_path)
    entry = next(e for e in json.loads(out) if e["encoder_id"] == NC_ID)
    assert entry["available"] is True and entry["license_accepted"] is True


def test_download_nc_already_installed_only_writes_record(nc_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch, error=AssertionError("downloader must not run"))
    _install(nc_spec, tmp_path)
    assert es.encoder_availability(nc_spec, tmp_path)["available"] is False  # verified file, no record
    code, _out, _err = _run(
        capsys, "download", "--encoder", NC_ID, "--dest", tmp_path, "--accept-license", "cc-by-nc-4.0"
    )
    assert code == 0
    assert downloader.calls == []
    assert _read_record(nc_spec, tmp_path)["weights_sha256"] == PAYLOAD_SHA
    assert es.encoder_availability(nc_spec, tmp_path)["available"] is True


def test_download_mit_needs_no_flag(mit_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch)
    code, _out, _err = _run(capsys, "download", "--encoder", MIT_ID, "--dest", tmp_path)
    assert code == 0 and len(downloader.calls) == 1
    assert not es.license_record_path(mit_spec, tmp_path).exists()
    assert es.encoder_availability(mit_spec, tmp_path)["available"] is True
    # a stray flag on a spec without acceptance is accepted and ignored
    code, _out, _err = _run(capsys, "download", "--encoder", MIT_ID, "--dest", tmp_path, "--accept-license", "whatever")
    assert code == 0 and not es.license_record_path(mit_spec, tmp_path).exists()


def test_status_reports_license_and_size(nc_spec, tmp_path, capsys):
    _install(nc_spec, tmp_path)
    code, out, _err = _run(capsys, "status", "--dest", tmp_path)
    assert code == 0
    entries = {e["encoder_id"]: e for e in json.loads(out)}
    assert list(entries)[:3] == [RESNET_ID, CONVNEXT_ID, SWIN_ID]
    wanted = {
        "encoder_id",
        "available",
        "weights_sha256",
        "reason",
        "license_accepted",
        "license",
        "license_id",
        "license_url",
        "license_requires_acceptance",
        "expected_size_bytes",
        "installed_size_bytes",
        "weights_revision",
        "library",
        "library_model_name",
    }
    assert all(wanted <= set(e) for e in entries.values())
    nc = entries[NC_ID]
    assert nc["installed_size_bytes"] == len(PAYLOAD) and nc["expected_size_bytes"] == len(PAYLOAD)
    assert nc["license_requires_acceptance"] is True and nc["license_accepted"] is False
    assert nc["library"] == "timm" and nc["weights_revision"] == nc_spec.weights_revision
    resnet = entries[RESNET_ID]
    assert resnet["installed_size_bytes"] is None and resnet["expected_size_bytes"] is None
    assert resnet["license_accepted"] is None and resnet["library"] == "torchvision"
    assert str(tmp_path) not in out


def test_accept_subcommand_records_acceptance_for_verified_file(nc_spec, tmp_path, monkeypatch, capsys):
    downloader = _install_downloader(monkeypatch)
    _install(nc_spec, tmp_path)
    code, out, _err = _run(capsys, "accept", "--encoder", NC_ID, "--dest", tmp_path, "--accept-license", "cc-by-nc-4.0")
    assert code == 0 and downloader.calls == []
    assert _read_record(nc_spec, tmp_path)["accepted_via"] == "accept"
    assert json.loads(out)["available"] is True


def test_accept_on_spec_without_acceptance_writes_nothing(mit_spec, tmp_path, capsys):
    _install(mit_spec, tmp_path)
    code, _out, _err = _run(capsys, "accept", "--encoder", MIT_ID, "--dest", tmp_path, "--accept-license", "mit")
    assert code == 0
    assert not es.license_record_path(mit_spec, tmp_path).exists()


def test_weights_cli_exit_codes_follow_shared_table(nc_spec, tmp_path, monkeypatch, capsys):
    ok_flag = ("--accept-license", "cc-by-nc-4.0")

    def case(name, argv, *, expected, downloader=None, preinstall=None):
        dest = tmp_path / name
        dest.mkdir()
        if downloader is not None:
            monkeypatch.setattr(weights, "_download_url_to_file", downloader)
        if preinstall is not None:
            _install(nc_spec, dest, preinstall)
        code, _out, err = _run(capsys, *[a if a != "DEST" else dest for a in argv])
        assert code == expected, (name, code, err)
        target = es.encoder_weights_path(nc_spec, dest)
        return code, err, target

    observed = set()
    code, err, target = case(
        "transport",
        ["download", "--encoder", NC_ID, "--dest", "DEST", *ok_flag],
        expected=1,
        downloader=_Downloader(error=urllib.error.URLError("no route")),
    )
    observed.add(code)
    assert not target.exists() and _stderr_errors(err)[0]["error"] == "download_failed"

    code, err, target = case(
        "hash_runtime_error",
        ["download", "--encoder", NC_ID, "--dest", "DEST", *ok_flag],
        expected=3,
        downloader=_Downloader(error=RuntimeError("invalid hash value (expected abc, got def)")),
    )
    observed.add(code)
    assert not target.exists() and _stderr_errors(err)[0]["error"] == "checksum_failed"

    code, err, target = case(
        "wrong_bytes",
        ["download", "--encoder", NC_ID, "--dest", "DEST", *ok_flag],
        expected=3,
        downloader=_Downloader(payload=b"definitely not the pinned bytes"),
    )
    observed.add(code)
    assert not target.exists() and _stderr_errors(err)[0]["error"] == "checksum_failed"
    assert not es.license_record_path(nc_spec, tmp_path / "wrong_bytes").exists()

    code, err, target = case("accept_no_file", ["accept", "--encoder", NC_ID, "--dest", "DEST", *ok_flag], expected=2)
    observed.add(code)
    assert _stderr_errors(err)[0]["error"] == "not_installed"

    code, err, target = case(
        "accept_tampered",
        ["accept", "--encoder", NC_ID, "--dest", "DEST", *ok_flag],
        expected=3,
        preinstall=b"tampered bytes",
    )
    observed.add(code)
    assert _stderr_errors(err)[0]["error"] == "checksum_failed"
    assert target.exists()  # accept never deletes a file it did not download

    code, err, target = case(
        "accept_wrong_licence",
        ["accept", "--encoder", NC_ID, "--dest", "DEST", "--accept-license", "mit"],
        expected=2,
        preinstall=PAYLOAD,
    )
    observed.add(code)
    assert _stderr_errors(err)[0]["error"] == "license_not_accepted"

    dest = tmp_path / "unknown"
    dest.mkdir()
    code, _out, err = _run(capsys, "download", "--encoder", "no_such_encoder", "--dest", dest)
    observed.add(code)
    assert code == 2 and _stderr_errors(err)[0]["error"] == "unknown_encoder"
    assert not any(dest.iterdir())

    assert observed <= {0, 1, 2, 3}
    assert observed == {1, 2, 3}
    # every non-zero run printed exactly one parseable stderr JSON object with the three keys
    for line in (err,):
        assert all(set(e) == {"error", "reason", "message"} for e in _stderr_errors(line))
