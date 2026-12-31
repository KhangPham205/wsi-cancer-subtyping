"""Job store state machine and the AI worker process."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
import time

import pytest
from conftest import (
    REAL_ENCODER_WEIGHTS_DIR,
    make_tiny_encoder,
    requires_cuda,
    requires_dual_weights,
    requires_real_encoder,
)
from wsi_ai.features.encoder_specs import ENCODER_SPECS, encoder_weights_path, file_sha256
from wsi_ai.features.extractor import FeatureExtractionConfig, extract_features_multi
from wsi_ai.features.feature_store import list_feature_caches
from wsi_ai.slide_identity import slide_file_version
from wsi_ai.workers import analysis_worker
from wsi_ai.workers.analysis_worker import ThrottledProgress, classify_error
from wsi_ai.workers.job_store import JobStore


@pytest.fixture
def store(tmp_path):
    return JobStore(tmp_path / "jobs" / "jobs.sqlite3")


def extraction_spec(manifest, slide_path, processed_dir, weights_dir=REAL_ENCODER_WEIGHTS_DIR, **extraction):
    return {
        "slide_id": manifest.slide_id,
        "slide_path": str(slide_path),
        "expected_slide_version": slide_file_version(slide_path),
        "extraction_dir": str(manifest.directory),
        "encoder_id": "resnet50_trunc_imagenet",
        "encoder_weights_dir": str(weights_dir),
        "processed_dir": str(processed_dir),
        # 14-01 D-14/D-17: worker specs point Ollama at the dead port; legacy
        # runners read only named keys and ignore the extra entry.
        "ollama_host": "http://127.0.0.1:9",
        "extraction": {"batch_size": 8, "num_workers": 0, "device": "cpu", "precision": "auto", **extraction},
    }


class TestJobStore:
    def test_lifecycle(self, store):
        job, created = store.submit("feature_extraction", "slide_x", "feat_1", {"secret_path": "/data/x.svs"})
        assert created and job.status == "queued"
        dup, created2 = store.submit("feature_extraction", "slide_x", "feat_1", {})
        assert not created2 and dup.job_id == job.job_id  # duplicate-job protection

        claimed = store.claim_next()
        assert claimed.job_id == job.job_id and claimed.status == "running"
        assert store.claim_next() is None
        store.update_progress(job.job_id, "feature_extraction", 10, 40)
        mid = store.get(job.job_id)
        assert (mid.stage, mid.progress_done, mid.progress_total) == ("feature_extraction", 10, 40)

        store.complete(job.job_id, {"feature_id": "feat_1"})
        done = store.get(job.job_id)
        assert done.status == "completed" and done.result == {"feature_id": "feat_1"} and done.finished_at
        public = done.public_dict()
        assert "spec" not in public and "worker_pid" not in public
        assert "/data/x.svs" not in str(public)

        again, created3 = store.submit("feature_extraction", "slide_x", "feat_1", {})
        assert created3 and again.job_id != job.job_id  # finished jobs don't block resubmission
        assert store.latest("feat_1").job_id == again.job_id

    def test_job_store_latest_containing_exact_token(self, store):
        a = "feat_" + "a" * 16
        b = "feat_" + "b" * 16
        a_longer = a + "0"  # shares the prefix of a, but is a different token
        j_a, _ = store.submit("feature_extraction", "s", a, {})
        j_ab, _ = store.submit("feature_extraction", "s", f"{a}+{b}", {})
        store.submit("feature_extraction", "s", a_longer, {})
        d = "feat_" + "d" * 16
        store.submit("inference", "s", f"{a}+{d}", {})  # other job_type, same token (dedup spans job types)
        assert store.latest_containing(a, job_type="feature_extraction").job_id == j_ab.job_id
        assert store.latest_containing(b, job_type="feature_extraction").job_id == j_ab.job_id
        assert store.latest_containing(a_longer, job_type="feature_extraction").dedup_key == a_longer
        assert store.latest_containing("feat_" + "c" * 16, job_type="feature_extraction") is None
        assert store.latest_containing(a[:-1], job_type="feature_extraction") is None  # prefix never matches
        assert store.latest_containing(a, job_type="inference").dedup_key == f"{a}+{d}"
        assert store.latest_containing(b, job_type="inference") is None
        # newest wins, including a single-id key submitted after a composite one
        assert store.claim_next().job_id == j_a.job_id  # oldest queued job
        store.complete(j_a.job_id, {})
        newest, created = store.submit("feature_extraction", "s", a, {})
        assert created
        assert store.latest_containing(a, job_type="feature_extraction").job_id == newest.job_id
        for bad in (f"{a}+{b}", "feat_%", "%"):
            with pytest.raises(ValueError):
                store.latest_containing(bad, job_type="feature_extraction")
        # SQL metacharacters are inert bound parameters
        assert store.latest_containing("x' OR '1'='1", job_type="feature_extraction") is None

    def test_fail_and_terminal_states(self, store):
        job, _ = store.submit("inference", "s", "inf_1", {})
        store.claim_next()
        store.fail(job.job_id, "model_unavailable", "Model unavailable — training/checkpoint required.")
        failed = store.get(job.job_id)
        assert failed.status == "failed" and failed.error_code == "model_unavailable"
        store.complete(job.job_id, {"x": 1})  # no transition out of a terminal state
        assert store.get(job.job_id).status == "failed"
        store.update_progress(job.job_id, "x", 1, 1)
        assert store.get(job.job_id).stage == "failed"

    def test_recover_interrupted(self, store):
        job, _ = store.submit("inference", "s", "inf_2", {})
        store.claim_next()
        store.set_worker_pid(job.job_id, 999_999_999)
        assert store.recover_interrupted(lambda pid: False) == [job.job_id]
        rec = store.get(job.job_id)
        assert rec.status == "failed" and rec.error_code == "interrupted"

    def test_fifo_claim_order(self, store):
        ids = [store.submit("inference", "s", f"k{i}", {})[0].job_id for i in range(3)]
        assert [store.claim_next().job_id for _ in range(3)] == ids

    def test_list_by_slide(self, store):
        store.submit("inference", "a", "k1", {})
        store.submit("inference", "b", "k2", {})
        assert [j.slide_id for j in store.list_jobs("a")] == ["a"]


def test_throttled_progress(store):
    job, _ = store.submit("feature_extraction", "s", "k", {})
    store.claim_next()
    p = ThrottledProgress(store, job.job_id, interval=60)
    p("feature_extraction", 1, 100)
    p("feature_extraction", 2, 100)  # throttled
    assert store.get(job.job_id).progress_done == 1
    p("feature_extraction", 100, 100)  # final update always written
    assert store.get(job.job_id).progress_done == 100


def test_worker_refuses_unclaimed_job(store):
    job, _ = store.submit("feature_extraction", "s", "k", {})
    assert analysis_worker.main(["--db", str(store.db_path), "--job-id", job.job_id]) == 2
    assert store.get(job.job_id).status == "queued"


def test_worker_records_encoder_unavailable(store, manifest, slide_path, processed_dir, tmp_path):
    job, _ = store.submit(
        "feature_extraction", manifest.slide_id, "k",
        extraction_spec(manifest, slide_path, processed_dir, weights_dir=tmp_path / "none"),
    )
    store.claim_next()
    assert analysis_worker.main(["--db", str(store.db_path), "--job-id", job.job_id]) == 1
    rec = store.get(job.job_id)
    assert rec.status == "failed" and rec.error_code == "encoder_unavailable"


def test_worker_records_missing_manifest(store, manifest, slide_path, processed_dir, tmp_path):
    spec = extraction_spec(manifest, slide_path, processed_dir)
    spec["extraction_dir"] = str(tmp_path / "missing")
    job, _ = store.submit("feature_extraction", manifest.slide_id, "k", spec)
    store.claim_next()
    assert analysis_worker.main(["--db", str(store.db_path), "--job-id", job.job_id]) == 1
    assert store.get(job.job_id).error_code == "invalid_patch_manifest"


def test_classify_unknown_error_hides_details():
    code, msg = classify_error(KeyError("/home/user/secret/path"))
    assert code == "internal_error" and "/home/user" not in msg


@requires_real_encoder
def test_worker_subprocess_extracts_features(store, manifest, slide_path, processed_dir):
    job, _ = store.submit(
        "feature_extraction", manifest.slide_id, "k", extraction_spec(manifest, slide_path, processed_dir)
    )
    store.claim_next()
    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "wsi_ai.workers.analysis_worker", "--db", str(store.db_path), "--job-id", job.job_id],
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    rec = store.get(job.job_id)
    assert rec.status == "completed" and rec.worker_pid and rec.worker_pid != __import__("os").getpid()
    assert rec.progress_done == rec.progress_total == manifest.patch_count
    assert rec.result["embedding_dim"] == 1024 and rec.result["cache_hit"] is False
    caches = list_feature_caches(processed_dir, manifest.slide_id)
    assert [c["feature_id"] for c in caches] == [rec.result["feature_id"]]
    assert time.time() - t0 < 600


# --------------------------------------------------------------------------- multi-encoder job (08-08)
SYNTHETIC_DIMS = {"syn_enc_a": 16, "syn_enc_b": 8, "syn_enc_c": 4}


class Synthetic:
    """Registers synthetic encoders (dummy weight files pinned by sha) and records ``load_encoder`` calls."""

    def __init__(self, monkeypatch, tmp_path, ids=tuple(SYNTHETIC_DIMS), **spec_overrides):
        self.monkeypatch = monkeypatch
        self.weights_dir = tmp_path / "weights"
        self.loaded: list[str] = []
        self.encoders: dict[str, object] = {}
        for encoder_id in ids:
            overrides = spec_overrides.get(encoder_id, {})
            tiny = make_tiny_encoder(
                "cpu", SYNTHETIC_DIMS[encoder_id], encoder_id=encoder_id, resize_to=64, resize_backend="torch"
            )
            spec = dataclasses.replace(tiny.spec, weights_filename="weights.bin", **overrides)
            path = encoder_weights_path(spec, self.weights_dir)
            path.parent.mkdir(parents=True)
            path.write_bytes(f"synthetic weights of {encoder_id}".encode())
            sha = file_sha256(path)
            spec = dataclasses.replace(spec, weights_sha256_prefix=sha)
            monkeypatch.setitem(ENCODER_SPECS, encoder_id, spec)
            self.encoders[encoder_id] = (spec, sha)
        monkeypatch.setattr("wsi_ai.features.encoder.load_encoder", self._load)

    def build(self, encoder_id, device="cpu"):
        spec, sha = self.encoders[encoder_id]
        return make_tiny_encoder(
            device, spec.embedding_dim, encoder_id=encoder_id, resize_to=64, resize_backend="torch", weights_sha256=sha
        )

    def _load(self, config, device="auto"):
        self.loaded.append(config.encoder_id)
        return self.build(config.encoder_id, "cpu")

    def precache(self, encoder_id, manifest, slide_path, processed_dir):
        extract_features_multi(
            slide_path=slide_path, current_slide_version=slide_file_version(slide_path), manifest=manifest,
            encoders=[self.build(encoder_id)], processed_dir=processed_dir,
            config=FeatureExtractionConfig(batch_size=8, num_workers=0, device="cpu"),
        )

    def spec(self, manifest, slide_path, processed_dir, ids, **extra):
        spec = extraction_spec(manifest, slide_path, processed_dir, weights_dir=self.weights_dir)
        spec["encoder_id"] = ids[0]
        spec["encoder_ids"] = list(ids)
        spec.update(extra)
        return spec


@pytest.fixture
def synthetic(monkeypatch, tmp_path):
    return Synthetic(monkeypatch, tmp_path)


LEGACY_KEYS = ["feature_id", "cache_hit", "patch_count", "embedding_dim", "encoder_id", "extraction_id", "runtime"]
LIST_KEYS = ["feature_ids", "encoder_ids", "cache_hits", "embedding_dims"]


def test_worker_multi_encoder_job_result_shape(synthetic, manifest, slide_path, processed_dir):
    ids = list(SYNTHETIC_DIMS)
    synthetic.precache(ids[0], manifest, slide_path, processed_dir)
    events: list[tuple[str, int, int]] = []
    result = analysis_worker.run_feature_extraction_job(
        synthetic.spec(manifest, slide_path, processed_dir, ids), lambda *a: events.append(a)
    )

    assert synthetic.loaded == ids[1:]  # only the missing encoders are loaded, in spec order
    assert [e for e in events if e[0] == "loading_encoder"] == [("loading_encoder", 0, manifest.patch_count)]
    assert events.index(("loading_encoder", 0, manifest.patch_count)) == 0
    assert list(result) == [*LEGACY_KEYS, *LIST_KEYS]
    assert result["cache_hits"] == [True, False, False]
    assert result["encoder_ids"] == ids
    assert result["embedding_dims"] == [16, 8, 4]
    caches = {m["feature_id"]: m for m in list_feature_caches(processed_dir, manifest.slide_id)}
    assert sorted(result["feature_ids"]) == sorted(caches) and len(set(result["feature_ids"])) == 3
    assert [caches[f]["identity"]["encoder_id"] for f in result["feature_ids"]] == ids
    assert len({m["identity"]["extraction_id"] for m in caches.values()}) == 1
    # legacy part-0 keys describe the first encoder (a cache hit here)
    assert result["feature_id"] == result["feature_ids"][0] and result["cache_hit"] is True
    assert result["encoder_id"] == ids[0] and result["embedding_dim"] == 16
    assert result["extraction_id"] == manifest.extraction_id and result["patch_count"] == manifest.patch_count
    pass_info = caches[result["feature_ids"][1]]["runtime"]["multi_encoder_pass"]
    assert pass_info["written_encoder_ids"] == ids[1:] and pass_info["rows_loaded"] == manifest.patch_count


def test_worker_legacy_encoder_id_spec_unchanged(synthetic, manifest, slide_path, processed_dir, tmp_path):
    only = "syn_enc_a"
    legacy = extraction_spec(manifest, slide_path, processed_dir, weights_dir=synthetic.weights_dir)
    legacy["encoder_id"] = only
    assert "encoder_ids" not in legacy and "feature_ids" not in legacy
    legacy_result = analysis_worker.run_feature_extraction_job(legacy, lambda *a: None)

    other_processed = tmp_path / "processed_other"
    other_processed.mkdir()
    listed = synthetic.spec(manifest, slide_path, other_processed, [only])
    listed_result = analysis_worker.run_feature_extraction_job(listed, lambda *a: None)

    assert list(legacy_result) == [*LEGACY_KEYS, *LIST_KEYS]
    assert legacy_result["cache_hit"] is False and legacy_result["cache_hits"] == [False]
    assert legacy_result["feature_ids"] == [legacy_result["feature_id"]]
    assert legacy_result["encoder_ids"] == [only] and legacy_result["embedding_dims"] == [16]
    assert {k: v for k, v in legacy_result.items() if k != "runtime"} == {
        k: v for k, v in listed_result.items() if k != "runtime"
    }


def run_job(spec, events=None):
    sink = events if events is not None else []
    return analysis_worker.run_feature_extraction_job(spec, lambda *a: sink.append(a))


def test_worker_rejects_weights_changed_after_submit(synthetic, manifest, slide_path, processed_dir):
    from wsi_ai.features.encoder import EncoderUnavailableError

    ids = ["syn_enc_a", "syn_enc_b"]
    fresh = run_job(synthetic.spec(manifest, slide_path, processed_dir, ids))
    synthetic.loaded.clear()

    # The ids the API computed at submit time are accepted ...
    matching = synthetic.spec(manifest, slide_path, processed_dir, ids, feature_ids=fresh["feature_ids"])
    assert run_job(matching)["feature_ids"] == fresh["feature_ids"]
    # ... a different list (weights changed after submit), even one that is fully cached, is refused before any load.
    stale = synthetic.spec(
        manifest, slide_path, processed_dir, ids, feature_ids=["feat_" + "0" * 16, fresh["feature_ids"][1]]
    )
    with pytest.raises(EncoderUnavailableError) as excinfo:
        run_job(stale)
    assert str(excinfo.value) == "Installed encoder weights changed after the job was submitted."
    assert classify_error(excinfo.value) == (
        "encoder_unavailable", "Installed encoder weights changed after the job was submitted.",
    )
    wrong_length = synthetic.spec(manifest, slide_path, processed_dir, ids, feature_ids=fresh["feature_ids"][:1])
    with pytest.raises(EncoderUnavailableError, match="changed after the job was submitted"):
        run_job(wrong_length)
    assert synthetic.loaded == []


def test_worker_all_hit_loads_nothing(synthetic, manifest, slide_path, processed_dir, monkeypatch):
    ids = ["syn_enc_a", "syn_enc_b"]
    first = run_job(synthetic.spec(manifest, slide_path, processed_dir, ids))
    synthetic.loaded.clear()
    resolved: list[str] = []
    monkeypatch.setattr("wsi_ai.runtime.device.resolve_device", lambda pref="auto": resolved.append(pref))
    events: list[tuple[str, int, int]] = []
    again = run_job(synthetic.spec(manifest, slide_path, processed_dir, ids), events)
    assert synthetic.loaded == [] and resolved == []
    assert again["cache_hits"] == [True, True] and again["cache_hit"] is True
    assert again["feature_ids"] == first["feature_ids"]
    assert events == [("cache_hit", manifest.patch_count, manifest.patch_count)]


def _inference_spec(env, model_id, **extra):
    from wsi_ai.slide_identity import slide_file_version as version

    spec = {
        "slide_id": env.manifest.slide_id,
        "slide_path": str(env.slide_path),
        "expected_slide_version": version(env.slide_path),
        "extraction_dir": str(env.manifest.directory),
        "model_id": model_id,
        "models_dir": str(env.models),
        "encoder_weights_dir": str(env.syn.weights_dir),
        "processed_dir": str(env.processed_dir),
        "extraction": {"batch_size": 8, "num_workers": 0, "device": "cpu", "precision": "auto"},
        "allow_synthetic_models": True,
    }
    spec.update(extra)
    return spec


INFERENCE_JOB_KEYS = [
    "inference_id", "feature_cache_id", "feature_cache_ids", "encoder_ids", "has_class_contribution",
    "predicted_class", "model_id", "reused_existing_result",
]


def test_inference_job_returns_feature_cache_ids(monkeypatch, tmp_path, manifest, slide_path, processed_dir):
    """09-08 tracer: the job result reports every part (D-22); a V0 job reports exactly its one part."""
    from test_inference import DualEnv

    env = DualEnv(monkeypatch, tmp_path, manifest, slide_path, processed_dir)
    env.save_single("synthetic_v0")
    env.save("synthetic_dual")

    single = analysis_worker.run_inference_job(_inference_spec(env, "synthetic_v0"), lambda *a: None)
    assert list(single) == INFERENCE_JOB_KEYS
    assert single["feature_cache_ids"] == [single["feature_cache_id"]]
    assert single["encoder_ids"] == [env.IDS[0]] and single["has_class_contribution"] is True
    assert single["reused_existing_result"] is False

    # the informational job-spec ``feature_ids`` never changes the dedup key (inference id)
    ids = single["feature_cache_ids"]
    again = analysis_worker.run_inference_job(_inference_spec(env, "synthetic_v0", feature_ids=ids), lambda *a: None)
    assert again["inference_id"] == single["inference_id"] and again["reused_existing_result"] is True

    dual = analysis_worker.run_inference_job(_inference_spec(env, "synthetic_dual"), lambda *a: None)
    assert list(dual) == INFERENCE_JOB_KEYS
    assert dual["encoder_ids"] == list(env.IDS) and len(dual["feature_cache_ids"]) == 2
    assert dual["feature_cache_id"] == dual["feature_cache_ids"][0] and dual["feature_cache_ids"][0] == ids[0]
    assert dual["inference_id"] != single["inference_id"]


def test_worker_refuses_timm_encoder_on_cpu_fallback(synthetic, manifest, slide_path, processed_dir, monkeypatch):
    from wsi_ai.runtime.device import DeviceUnavailableError

    timm_id = "syn_enc_b"
    synthetic.monkeypatch.setitem(
        ENCODER_SPECS, timm_id, dataclasses.replace(ENCODER_SPECS[timm_id], library="timm")
    )
    monkeypatch.setattr("torch.cuda.is_available", lambda: False)

    auto = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a", timm_id], extraction={
        "batch_size": 8, "num_workers": 0, "device": "auto", "precision": "auto",
    })
    with pytest.raises(DeviceUnavailableError, match="set device=cpu explicitly") as excinfo:
        run_job(auto)
    assert classify_error(excinfo.value)[0] == "device_unavailable"
    assert synthetic.loaded == []  # refused before anything is loaded

    # A non-timm encoder may still use the documented auto fallback to the CPU.
    non_timm = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a"], extraction=auto["extraction"])
    assert run_job(non_timm)["cache_hits"] == [False]
    synthetic.loaded.clear()

    # An explicit cpu is allowed for the timm encoder, and a cached timm encoder is never refused.
    explicit = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a", timm_id])
    assert run_job(explicit)["cache_hits"] == [True, False]
    assert run_job(auto)["cache_hits"] == [True, True]


def test_worker_refuses_transformers_encoder_on_cpu_fallback(synthetic, manifest, slide_path, processed_dir, monkeypatch):
    """20D-D5: a transformers-library encoder (Phikon-v2) on auto without CUDA refuses like timm (R-26 spirit)."""
    from wsi_ai.runtime.device import DeviceUnavailableError

    tr_id = "syn_enc_b"
    synthetic.monkeypatch.setitem(
        ENCODER_SPECS, tr_id, dataclasses.replace(ENCODER_SPECS[tr_id], library="transformers")
    )
    monkeypatch.setattr("torch.cuda.is_available", lambda: False)

    auto = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a", tr_id], extraction={
        "batch_size": 8, "num_workers": 0, "device": "auto", "precision": "auto",
    })
    with pytest.raises(DeviceUnavailableError, match="set device=cpu explicitly") as excinfo:
        run_job(auto)
    assert classify_error(excinfo.value)[0] == "device_unavailable"
    assert synthetic.loaded == []  # refused before anything is loaded

    # A neither-timm-nor-transformers encoder may still use the documented auto fallback to the CPU.
    non_tr = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a"], extraction=auto["extraction"])
    assert run_job(non_tr)["cache_hits"] == [False]
    synthetic.loaded.clear()

    # An explicit cpu is allowed for the transformers encoder, and a cached transformers encoder is never refused.
    explicit = synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a", tr_id])
    assert run_job(explicit)["cache_hits"] == [True, False]
    assert run_job(auto)["cache_hits"] == [True, True]


def test_worker_relies_on_gpu_session_headroom(synthetic, manifest, slide_path, processed_dir, monkeypatch):
    import inspect

    from wsi_ai.features.extractor import MULTI_ENCODER_MIN_FREE_BYTES
    from wsi_ai.runtime import gpu_lease, gpu_session
    from wsi_ai.runtime import device as device_module

    assert MULTI_ENCODER_MIN_FREE_BYTES == gpu_lease.DEFAULT_MIN_FREE_BYTES
    assert "check_cuda_headroom" not in inspect.getsource(analysis_worker.run_feature_extraction_job)

    headroom: list[object] = []
    monkeypatch.setattr(gpu_lease, "check_cuda_headroom", lambda *a, **k: headroom.append(a))
    monkeypatch.setattr(gpu_session, "check_cuda_headroom", lambda *a, **k: headroom.append(a))
    resolved: list[str] = []
    real_resolve = device_module.resolve_device

    def recording_resolve(pref="auto"):
        # Only the job function's own calls count (the synthetic encoder builder resolves a device too).
        if sys._getframe(1).f_code.co_name == "run_feature_extraction_job":
            resolved.append(pref)
        return real_resolve(pref)

    monkeypatch.setattr(device_module, "resolve_device", recording_resolve)

    ids = ["syn_enc_a", "syn_enc_b"]
    run_job(synthetic.spec(manifest, slide_path, processed_dir, ids))
    assert resolved == ["cpu"] and headroom == []  # a job with missing parts resolves the device once
    run_job(synthetic.spec(manifest, slide_path, processed_dir, ids))
    assert resolved == ["cpu"] and headroom == []  # an all-hit job never touches the device


def test_classify_unsupported_preprocessing_as_encoder_unavailable(
    synthetic, manifest, slide_path, processed_dir, tmp_path
):
    from wsi_ai.features.encoder import EncoderUnavailableError, UnsupportedPreprocessingError

    error = UnsupportedPreprocessingError("Encoder 'x' resizes with resize_backend='pil'.")
    assert classify_error(error) == ("encoder_unavailable", str(error))

    # An unaccepted licence reaches the same job error through the availability check.
    licensed = Synthetic(
        synthetic.monkeypatch, tmp_path / "licensed", ids=("syn_enc_c",),
        syn_enc_c={"license_requires_acceptance": True, "license_id": "cc-by-nc-4.0"},
    )
    with pytest.raises(EncoderUnavailableError, match="cc-by-nc-4.0") as excinfo:
        run_job(licensed.spec(manifest, slide_path, processed_dir, ["syn_enc_c"]))
    assert classify_error(excinfo.value)[0] == "encoder_unavailable"
    assert licensed.loaded == []


def test_worker_releases_encoders_on_failure(synthetic, manifest, slide_path, processed_dir, monkeypatch):
    released: list[int] = []
    monkeypatch.setattr("wsi_ai.runtime.device.release_cuda_memory", lambda: released.append(1))

    def boom(**kwargs):
        raise RuntimeError("extraction exploded")

    monkeypatch.setattr("wsi_ai.features.extractor.extract_features_multi", boom)
    with pytest.raises(RuntimeError, match="extraction exploded"):
        run_job(synthetic.spec(manifest, slide_path, processed_dir, ["syn_enc_a", "syn_enc_b"]))
    assert synthetic.loaded == ["syn_enc_a", "syn_enc_b"]
    assert released == [1]
    assert list_feature_caches(processed_dir, manifest.slide_id) == []


class TestFakeOllamaServer:
    """The shared stdlib fake Ollama (14-01 D-17): endpoints, unload eviction, recording."""

    def _get(self, url):
        import urllib.request

        with urllib.request.urlopen(url, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def _post(self, url, payload):
        import urllib.request

        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_serves_version_tags_ps_generate(self):
        from wsi_ai.testing.fake_ollama import FakeOllamaServer

        with FakeOllamaServer(loaded=["qwen2.5:7b-instruct-q4_K_M"]) as server:
            assert server.port != 11434
            assert self._get(server.url + "/api/version")["version"] == "0.40.6"
            tags = self._get(server.url + "/api/tags")["models"]
            assert {tag["name"] for tag in tags} >= {"qwen2.5:7b-instruct-q4_K_M", "bge-m3:567m"}
            loaded = self._get(server.url + "/api/ps")["models"]
            assert [entry["name"] for entry in loaded] == ["qwen2.5:7b-instruct-q4_K_M"]
            answer = self._post(
                server.url + "/api/generate",
                {"model": "bge-m3:567m", "prompt": "hello", "keep_alive": "5m"},
            )
            assert answer["done"] is True and answer["response"] == "fake response"
            methods = {(entry["method"], entry["path"]) for entry in server.requests()}
            assert ("GET", "/api/version") in methods
            assert ("GET", "/api/tags") in methods
            assert ("GET", "/api/ps") in methods
            assert ("POST", "/api/generate") in methods

    def test_keep_alive_zero_evicts_from_ps(self):
        from wsi_ai.testing.fake_ollama import FakeOllamaServer

        with FakeOllamaServer(loaded=["qwen2.5:7b-instruct-q4_K_M", "bge-m3:567m"]) as server:
            self._post(server.url + "/api/generate", {"model": "bge-m3:567m", "keep_alive": 0})
            remaining = self._get(server.url + "/api/ps")["models"]
            assert [entry["name"] for entry in remaining] == ["qwen2.5:7b-instruct-q4_K_M"]

    def test_recorder_observes_no_call_to_port_11434(self):
        from wsi_ai.testing.fake_ollama import REAL_OLLAMA_PORT, FakeOllamaServer

        with FakeOllamaServer() as server:
            assert server.port not in (9, REAL_OLLAMA_PORT)
            self._get(server.url + "/api/version")
            self._get(server.url + "/api/tags")
            self._post(server.url + "/api/generate", {"model": "bge-m3:567m", "keep_alive": 0})
            for entry in server.requests():
                assert entry["port"] == server.port
                assert entry["port"] != REAL_OLLAMA_PORT

    def test_unknown_model_answers_404(self):
        import urllib.error

        from wsi_ai.testing.fake_ollama import FakeOllamaServer

        with FakeOllamaServer() as server:
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                self._post(server.url + "/api/generate", {"model": "no-such-model"})
            assert exc_info.value.code == 404


# --------------------------------------------------------------------------- SC2 (real weights, real CUDA)
@requires_dual_weights
@requires_real_encoder
@requires_cuda
def test_real_worker_multi_encoder_extraction_end_to_end(gpu_lease_free, cmu1_manifest, processed_dir):
    """SC2: one worker job extracts ResNet-50, ConvNeXtV2-T and Swin-T for CMU-1 in a single shared-read pass.

    Runs the job function in process into a tmp ``processed_dir`` (the real caches are never touched); the
    ``gpu_session`` lease/unload/headroom order belongs to ``main()`` and is covered by the arbitration tests.
    """
    slide, real_manifest = cmu1_manifest
    ids = ["resnet50_trunc_imagenet", "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet"]
    spec = {
        "slide_id": real_manifest.slide_id,
        "slide_path": str(slide),
        "expected_slide_version": slide_file_version(slide),
        "extraction_dir": str(real_manifest.directory),
        "encoder_id": ids[0],
        "encoder_ids": ids,
        "encoder_weights_dir": str(REAL_ENCODER_WEIGHTS_DIR),
        "processed_dir": str(processed_dir),
        "extraction": {"batch_size": 32, "num_workers": 2, "device": "cuda", "precision": "auto"},
    }
    events: list[tuple[str, int, int]] = []
    result = analysis_worker.run_feature_extraction_job(spec, lambda *a: events.append(a))

    assert result["cache_hits"] == [False, False, False]
    assert result["encoder_ids"] == ids and result["embedding_dims"] == [1024, 768, 768]
    pass_info = result["runtime"]["multi_encoder_pass"]
    assert pass_info["rows_loaded"] == 4524 == real_manifest.patch_count
    assert pass_info["shared_read"] is True
    assert pass_info["written_encoder_ids"] == ids
    assert result["feature_id"] == result["feature_ids"][0] == "feat_4f087f39734f8c14"
    caches = list_feature_caches(processed_dir, real_manifest.slide_id)
    assert sorted(m["feature_id"] for m in caches) == sorted(result["feature_ids"])
    assert {m["identity"]["extraction_id"] for m in caches} == {real_manifest.extraction_id}
    assert [e for e in events if e[0] == "loading_encoder"] == [("loading_encoder", 0, real_manifest.patch_count)]
    # Numbers only (no ids, paths or names): the SC2 evidence copied into docs/phase8-report.md (run with -s).
    by_feature = {m["feature_id"]: m for m in caches}
    print("SC2 multi_encoder_pass:", {k: v for k, v in pass_info.items() if k != "pass_id"})
    for encoder_id, feature_id in zip(ids, result["feature_ids"]):
        rt = by_feature[feature_id]["runtime"]
        print(
            f"SC2 encode_seconds[{encoder_id}] = {rt['encode_seconds']} "
            f"(job runtime_seconds {rt['runtime_seconds']}, {rt['patches_per_second']} patches/s, "
            f"precision {rt['precision']})"
        )


def test_sigterm_runs_cleanup_and_records_nothing(store, monkeypatch):
    """Cancel and shutdown send SIGTERM: temporary files must go, and the sender (not the worker) records the reason."""
    import os
    import signal

    cleaned = []

    def runner(_job, _progress):
        try:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(5)
        finally:
            cleaned.append(True)

    monkeypatch.setattr(analysis_worker, "_run_with_lease", lambda _s, job, _k, progress, _l: runner(job, progress))
    monkeypatch.setattr("wsi_ai.runtime.paths.worker_gpu_lock_path", lambda _db: None)
    before = signal.signal(signal.SIGTERM, analysis_worker._on_sigterm)  # as the process entry point does
    job, _ = store.submit("inference", "slide_x", "inf_term", {})
    store.claim_next()
    try:
        assert analysis_worker.main(["--db", str(store.db_path), "--job-id", job.job_id]) == 1
    finally:
        signal.signal(signal.SIGTERM, before)
    assert cleaned == [True]
    assert store.get(job.job_id).status == "running"
