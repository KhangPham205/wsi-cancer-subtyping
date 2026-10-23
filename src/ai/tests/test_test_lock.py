"""Held-out test lock tests (05-15; D-39, EVL-02, XR-01). All data is synthetic."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai.evaluation import test_lock as tl
from wsi_ai.evaluation.test_lock import (
    TestAccessRefused,
    TestLock,
    access_count_line,
    subject_sha256,
    write_test_access_record,
)

TASK = "synthetic_task"
TEST_IDS = ["s5", "s3", "s9", "s1"]


def make_cv_split_dict(test_ids=None, folds=3, seeds=(0,), indent=None, key_order=None, task_id=TASK):
    ids = list(TEST_IDS if test_ids is None else test_ids)
    doc = {
        "schema": "cv-split/1.0",
        "task_id": task_id,
        "folds": [{"fold": i, "val": [f"d{i}"]} for i in range(folds)],
        "repeat_seeds": list(seeds),
        "test": {
            "slide_ids": ids,
            "slide_ids_sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
        },
    }
    if key_order == "reversed":
        doc = dict(reversed(list(doc.items())))
    if indent is not None:
        doc = json.loads(json.dumps(doc, indent=indent))
    return doc


@pytest.fixture
def locks_root(tmp_path, monkeypatch):
    root = tmp_path / "locks"
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(root))
    return root


def subject(*shas):
    return {"checkpoint_sha256s": list(shas)}


def acquire(lock, subj, run_id="r1", honesty="SYNTHETIC-TESTED", **kw):
    return lock.acquire(subj, subject_kind="checkpoint_set", run_id=run_id, honesty_level=honesty, **kw)


def new_lock(root=None):
    return TestLock.from_cv_split_dict(make_cv_split_dict(), root=root)


# ------------------------------------------------------------------ Task 1
def test_first_synthetic_access_granted(locks_root):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    assert (grant.access_index, grant.test_access_count, grant.is_new) == (1, 1, True)
    doc = json.loads(lock.path.read_text())
    assert doc["schema"] == "test-lock/1.0"
    assert len(doc["accesses"]) == 1


def test_acquire_uses_the_module_lock_timeout(locks_root, monkeypatch):
    """IN-01: the file-lock wait comes from ``LOCK_TIMEOUT_S``, the one value in effect."""
    monkeypatch.setattr(tl, "LOCK_TIMEOUT_S", 7)
    seen: list[float] = []
    real_acquire = tl.FileLock.acquire

    def recording_acquire(self, timeout_s=0.0, poll_s=0.1):
        seen.append(timeout_s)
        return real_acquire(self, timeout_s=timeout_s, poll_s=poll_s)

    monkeypatch.setattr(tl.FileLock, "acquire", recording_acquire)
    grant = acquire(new_lock(), subject("a"))
    assert seen == [7]
    assert (grant.access_index, grant.test_access_count, grant.is_new) == (1, 1, True)


def test_grant_and_access_record_carry_task_id_and_test_set_sha256(locks_root, tmp_path):
    lock = new_lock()
    for i, run_id in enumerate(["r1", "r2"]):
        grant = acquire(lock, subject("a"), run_id=run_id)
        assert grant.is_new is (i == 0)
        assert grant.task_id == lock.task_id == TASK
        assert grant.test_set_sha256 == lock.test_set_sha256
        out = write_test_access_record(tmp_path / f"run{i}", grant)
        assert out == tmp_path / f"run{i}" / "test" / "test_access.json"
        rec = json.loads(out.read_text())
        assert rec["schema"] == "test-access/1.0"
        assert rec["task_id"] == lock.task_id
        assert rec["test_set_sha256"] == lock.test_set_sha256


def test_status_cli_json(locks_root, tmp_path):
    split = make_cv_split_dict()
    lock = TestLock.from_cv_split_dict(split)
    sha = lock.test_set_sha256
    cwd = Path(tl.__file__).resolve().parents[2]
    base = [sys.executable, "-m", "wsi_ai.evaluation.test_lock", "status", "--root", str(locks_root)]
    split_file = tmp_path / "split.json"
    split_file.write_text(json.dumps(split))
    for extra in (["--task-id", TASK, "--test-set-sha256", sha], ["--cv-split", str(split_file)]):
        out = subprocess.run(base + extra, capture_output=True, text=True, cwd=cwd, check=True)
        data = json.loads(out.stdout)
        assert data["access_count"] == 0
        assert data["task_id"] == TASK and data["test_set_sha256"] == sha
        assert data["lock_file_rel"].endswith(f"{TASK}/{sha}.json")
    assert not locks_root.exists()  # read-only: nothing created


def test_lock_path_and_key_validation(tmp_path):
    sha = "a" * 64
    assert TestLock(TASK, sha, root=tmp_path).path == tmp_path / TASK / f"{sha}.json"
    for bad_task in ("../x", "Bad Id"):
        with pytest.raises(ValueError):
            TestLock(bad_task, sha, root=tmp_path)
    for bad_sha in ("A" * 64, "a" * 63, "../" + "a" * 61, ""):
        with pytest.raises(ValueError):
            TestLock(TASK, bad_sha, root=tmp_path)


# ------------------------------------------------------------------ Task 2
def test_same_subject_idempotent(locks_root):
    lock = new_lock()
    acquire(lock, {"checkpoint_sha256s": ["a", "b"], "k": 1}, run_id="r1")
    second = acquire(lock, {"k": 1, "checkpoint_sha256s": ["a", "b"]}, run_id="r2")
    assert second.is_new is False and second.test_access_count == 1
    assert [e["run_id"] for e in lock.accesses()[0]["evaluations"]] == ["r1", "r2"]


def test_new_subject_refused_without_reason(locks_root):
    lock = new_lock()
    acquire(lock, subject("a"))
    with pytest.raises(TestAccessRefused) as exc:
        acquire(lock, subject("b"), run_id="r2")
    assert exc.value.reason_code == "new_test_access_requires_reason"
    assert exc.value.error_code == "test_access_refused"
    assert lock.access_count() == 1


def test_new_access_with_reason_counts_two(locks_root):
    lock = new_lock()
    acquire(lock, subject("a"))
    grant = acquire(lock, subject("b"), run_id="r2", new_access=True, reason="re-trained after a bug fix")
    assert (grant.access_index, grant.test_access_count, grant.reason) == (2, 2, "re-trained after a bug fix")


def test_short_reason_refused(locks_root):
    lock = new_lock()
    acquire(lock, subject("a"))
    with pytest.raises(TestAccessRefused) as exc:
        acquire(lock, subject("b"), new_access=True, reason="  too  short ")
    assert exc.value.reason_code == "reason_too_short"
    assert lock.access_count() == 1


def test_reason_exactly_ten_chars_accepted(locks_root):
    lock = new_lock()
    acquire(lock, subject("a"))
    grant = acquire(lock, subject("b"), new_access=True, reason="abcde fghij")
    assert grant.test_access_count == 2


def test_real_first_access_requires_confirmation(locks_root, tmp_path):
    lock = new_lock()
    with pytest.raises(TestAccessRefused) as exc:
        acquire(lock, subject("a"), honesty="TRAINED-ON-REAL")
    assert exc.value.reason_code == "first_access_requires_confirmation"
    assert acquire(lock, subject("a"), honesty="TRAINED-ON-REAL", confirm_first_access=True).test_access_count == 1
    other = TestLock.from_cv_split_dict(make_cv_split_dict(["x1", "x2"]))
    grant = acquire(other, subject("a"), honesty="TRAINED-ON-REAL", new_access=True, reason="first real unlock")
    assert grant.test_access_count == 1


def test_subject_sha_matches_phase16_definition():
    s = {"checkpoint_sha256s": ["b", "a"]}
    expected = hashlib.sha256(json.dumps(s, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert subject_sha256(s) == expected
    assert subject_sha256(json.loads(json.dumps(s, indent=4))) == expected
    assert subject_sha256({"x": 1, "y": 2}) == subject_sha256({"y": 2, "x": 1})


def test_refusals_logged(locks_root):
    lock = new_lock()
    acquire(lock, subject("a"))
    with pytest.raises(TestAccessRefused):
        acquire(lock, subject("b"), run_id="r9")
    doc = json.loads(lock.path.read_text())
    assert len(doc["refusals"]) == 1
    ref = doc["refusals"][0]
    assert ref["run_id"] == "r9" and ref["reason_code"] == "new_test_access_requires_reason"
    assert ref["subject_sha256"] == subject_sha256(subject("b")) and ref["at"]


_WORKER = """
import sys
from wsi_ai.evaluation.test_lock import TestLock
lock = TestLock(sys.argv[1], sys.argv[2])
for i in range(10):
    lock.acquire({"w": sys.argv[3], "i": i}, subject_kind="checkpoint_set", run_id=f"{sys.argv[3]}{i}",
                 honesty_level="SYNTHETIC-TESTED", new_access=True, reason="concurrent test access")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="fcntl semantics (RESEARCH P5)")
def test_concurrent_acquirers_no_lost_update(locks_root):
    lock = new_lock()
    cwd = Path(tl.__file__).resolve().parents[2]
    env = {**__import__("os").environ, "WSI_EVAL_LOCKS_DIR": str(locks_root)}
    procs = [
        subprocess.Popen([sys.executable, "-c", _WORKER, TASK, lock.test_set_sha256, w], cwd=cwd, env=env)
        for w in ("a", "b")
    ]
    assert [p.wait(timeout=120) for p in procs] == [0, 0]
    assert lock.access_count() == 20
    assert sorted(a["access_index"] for a in lock.accesses()) == list(range(1, 21))


def test_access_record_has_no_absolute_path(locks_root, tmp_path):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    assert grant.lock_file_rel.startswith("$WSI_EVAL_LOCKS_DIR/")
    rec = json.loads(write_test_access_record(tmp_path / "run", grant).read_text())
    from wsi_ai.runtime.paths import is_absolute_path_string

    assert not any(isinstance(v, str) and is_absolute_path_string(v) for v in rec.values())
    for key in ("task_id", "test_set_sha256", "access_index", "test_access_count", "subject_sha256", "is_new",
                "acquired_at", "reason", "lock_file_rel", "lock_file_sha256_after"):
        assert key in rec
    assert rec["lock_file_sha256_after"] == hashlib.sha256(lock.path.read_bytes()).hexdigest()


def test_access_count_line():
    assert access_count_line(2) == "Held-out test accessed 2 time(s)"


# ------------------------------------------------------------------ Task 3 (XR-01)
def test_lock_key_invariant_to_dev_folds_and_serialisation(locks_root):
    a = make_cv_split_dict(folds=3, seeds=(0,))
    b = make_cv_split_dict(folds=5, seeds=(1, 2))
    c = json.loads(json.dumps(make_cv_split_dict(key_order="reversed"), indent=7))

    def file_sha(d, indent):
        return hashlib.sha256(json.dumps(d, indent=indent, sort_keys=True).encode()).hexdigest()

    shas = {file_sha(a, 2), file_sha(b, 2), file_sha(c, 4)}
    assert len(shas) == 3
    la, lb, lc = (TestLock.from_cv_split_dict(d) for d in (a, b, c))
    assert la.path == lb.path == lc.path
    acquire(la, subject("a"))
    assert lb.access_count() == 1 and lc.access_count() == 1
    assert la.path.stem not in shas


def test_new_checkpoint_set_same_test_ids_refused_without_reason(locks_root):
    la = TestLock.from_cv_split_dict(make_cv_split_dict(folds=3))
    lb = TestLock.from_cv_split_dict(make_cv_split_dict(folds=5, seeds=(4,)))
    acquire(la, subject("S1"))
    with pytest.raises(TestAccessRefused) as exc:
        acquire(lb, subject("S2"), run_id="r2")
    assert exc.value.reason_code == "new_test_access_requires_reason"
    assert la.access_count() == 1
    assert len(json.loads(la.path.read_text())["refusals"]) == 1
    grant = acquire(lb, subject("S2"), run_id="r3", new_access=True, reason="retrained with fixed loader")
    assert grant.test_access_count == 2 and la.access_count() == 2
    assert la.accesses()[1]["reason"] == "retrained with fixed loader"


def test_from_cv_split_dict_rejects_mismatched_or_foreign_schema():
    bad = make_cv_split_dict()
    bad["test"]["slide_ids_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        TestLock.from_cv_split_dict(bad)
    foreign = make_cv_split_dict()
    foreign["schema"] = "cv-split/0.9"
    with pytest.raises(ValueError):
        TestLock.from_cv_split_dict(foreign)
    missing = make_cv_split_dict()
    del missing["schema"]
    with pytest.raises(ValueError):
        TestLock.from_cv_split_dict(missing)


def test_test_lock_module_import_is_numpy_free():
    code = "import sys, wsi_ai.evaluation.test_lock; assert 'numpy' not in sys.modules and 'torch' not in sys.modules"
    cwd = Path(tl.__file__).resolve().parents[2]
    subprocess.run([sys.executable, "-c", code], cwd=cwd, check=True)


def test_write_test_access_record_refuses_disallowed_run_dir():
    from wsi_ai.runtime.paths import RunDirError

    lock = new_lock()
    grant = acquire(lock, subject("a"))
    with pytest.raises(RunDirError):
        write_test_access_record(Path("/usr/lib/not-allowed-run-dir"), grant)


def test_write_test_access_record_default_path_unchanged(locks_root, tmp_path):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    out = write_test_access_record(tmp_path / "run", grant)
    assert out == (tmp_path / "run" / "test" / "test_access.json").resolve()
    explicit = write_test_access_record(tmp_path / "run2", grant, relpath="test/test_access.json")
    assert out.read_bytes() == explicit.read_bytes()


def test_write_test_access_record_relpath_under_test_only(locks_root, tmp_path):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    run = tmp_path / "run"
    for ok in ("test/rerun_1/test_access.json", "test/attention_access.json"):
        out = write_test_access_record(run, grant, relpath=ok)
        assert out == (run / ok).resolve()
        assert json.loads(out.read_text())["schema"] == "test-access/1.0"
    for bad in ("../x.json", "/abs.json", "other/x.json", "test/../x.json", "test/x.txt", "test", "test/", "test\\x.json", ""):
        with pytest.raises(ValueError):
            write_test_access_record(run, grant, relpath=bad)
    assert sorted(p.relative_to(run).as_posix() for p in run.rglob("*")) == [
        "test",
        "test/attention_access.json",
        "test/rerun_1",
        "test/rerun_1/test_access.json",
    ]
    assert not (tmp_path / "x.json").exists()


def test_write_test_access_record_refuses_before_creating_any_directory(locks_root, tmp_path):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    run = tmp_path / "fresh_run"
    with pytest.raises(ValueError):
        write_test_access_record(run, grant, relpath="other/x.json")
    assert not run.exists()


def test_write_test_access_record_carries_lock_key(locks_root, tmp_path):
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    out = write_test_access_record(tmp_path / "run", grant, relpath="test/rerun_1/test_access.json")
    rec = json.loads(out.read_text())
    assert rec["task_id"] == lock.task_id == TASK
    assert rec["test_set_sha256"] == lock.test_set_sha256


def test_write_test_access_record_keeps_the_first_record_of_a_restart(locks_root, tmp_path):
    """WR-05: a restart (same access, ``is_new`` false) never replaces the evidence of the first access; it appends to
    ``evaluations``. A record of another access index at the same path is still replaced."""
    lock = new_lock()
    first = acquire(lock, subject("a"))
    out = write_test_access_record(tmp_path / "run", first)
    original = json.loads(out.read_text())
    assert "evaluations" not in original and original["is_new"] is True

    again = acquire(lock, subject("a"), run_id="r2")
    assert again.is_new is False
    write_test_access_record(tmp_path / "run", again)
    kept = json.loads(out.read_text())
    assert {k: v for k, v in kept.items() if k != "evaluations"} == original  # the first record is untouched
    assert kept["evaluations"] == [{
        "acquired_at": again.acquired_at, "is_new": False, "lock_file_sha256_after": again.lock_file_sha256_after,
    }]
    write_test_access_record(tmp_path / "run", again)
    assert len(json.loads(out.read_text())["evaluations"]) == 2

    second = acquire(lock, subject("b"), run_id="r3", new_access=True, reason="a different frozen model set")
    write_test_access_record(tmp_path / "run", second)
    assert json.loads(out.read_text())["access_index"] == 2  # another access does not inherit the first one's record


def test_write_test_access_record_is_atomic(locks_root, tmp_path, monkeypatch):
    """WR-05: the record goes through a temporary file and ``os.replace``; a failed replace leaves the old file whole."""
    lock = new_lock()
    grant = acquire(lock, subject("a"))
    out = write_test_access_record(tmp_path / "run", grant)
    before = out.read_bytes()
    again = acquire(lock, subject("a"), run_id="r2")

    def broken(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(tl.os, "replace", broken)
    with pytest.raises(OSError, match="disk full"):
        write_test_access_record(tmp_path / "run", again)
    assert out.read_bytes() == before
    assert [p.name for p in out.parent.iterdir()] == ["test_access.json"]  # no temporary file is left behind


def test_recorded_access_count_reads_the_lock_of_a_manifest(locks_root):
    """WR-01: the count of the lock, found through the manifest's ``test_lock`` block, read only; unknown when absent."""
    lock = new_lock()
    block = {"test_lock": {"task_id": lock.task_id, "test_set_sha256": lock.test_set_sha256}}
    assert tl.recorded_access_count(block) == 0 and not locks_root.exists()  # read only: nothing is created
    acquire(lock, subject("a"))
    acquire(lock, subject("b"), run_id="r2", new_access=True, reason="a different frozen model set")
    assert tl.recorded_access_count(block) == 2
    assert tl.recorded_access_count({}) is None and tl.recorded_access_count({"test_lock": "x"}) is None
    assert tl.recorded_access_count({"test_lock": {"task_id": "Not A Task!", "test_set_sha256": "x"}}) is None
