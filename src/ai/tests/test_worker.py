"""Job store state machine and the AI worker process."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest
from conftest import REAL_ENCODER_WEIGHTS_DIR, requires_real_encoder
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
