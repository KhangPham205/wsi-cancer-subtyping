"""Phase 18 (18-10, D-08 part b): the vision-predict benchmark's plan, selection, refusal and wiring.

Nothing here is a measurement and nothing starts a server: the processed tree, the frozen split and the model are
fixtures under ``tmp_path`` and ``subprocess.Popen`` is replaced wherever the run would reach it.  No assertion message
carries a slide id.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from wsi_ai.committed_json import active_test_doubles, write_committed_json

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "benchmarks" / "benchmark_inference_e2e.py"
SLIDE_ID = re.compile(r"slide_[0-9a-f]{16}")
TASK_ID = "tcga_nsclc_luad_lusc"
ENCODER = "enc_fixture"
DOUBLE_SWITCHES = (
    "WSI_ALLOW_SYNTHETIC_CORPUS", "WSI_ALLOW_SYNTHETIC_MODELS", "WSI_ALLOW_FAKE_LLM", "WSI_LLM_PROVIDER",
    "WSI_RETRIEVER", "WSI_ASSISTANT_QUERY_EMBEDDER",
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("benchmark_inference_e2e_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def bench() -> ModuleType:
    return _load()


def _ids() -> list[str]:
    return [f"slide_{index:016x}" for index in range(1, 9)]


def _add_slide(processed: Path, slide_id: str, serial: int, *, features: bool = True) -> tuple[str, str]:
    extraction_id = f"ext_{serial:016x}"
    feature_id = f"feat_{serial:016x}"
    extraction = processed / slide_id / extraction_id
    extraction.mkdir(parents=True)
    (extraction / "patch_manifest.json").write_text(
        json.dumps({"slide_id": slide_id, "extraction_id": extraction_id, "created_at": "2026-10-01T00:00:00Z"}),
        encoding="utf-8",
    )
    (extraction / "patches.h5").write_bytes(b"x")
    if features:
        cache = processed / slide_id / "features" / feature_id
        cache.mkdir(parents=True)
        (cache / "feature_manifest.json").write_text(
            json.dumps({
                "feature_id": feature_id, "status": "completed", "created_at": "2026-10-01T00:00:00Z",
                "identity": {"encoder_id": ENCODER}, "source_patch_manifest": {"extraction_id": extraction_id},
            }),
            encoding="utf-8",
        )
        (cache / "features.h5").write_bytes(b"x")
    return extraction_id, feature_id


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bench: ModuleType) -> dict:
    """A frozen split, a processed tree and a model stub.  The lowest id and one more slide are held-out (test)."""
    ids = _ids()
    test_ids = [ids[0], ids[5]]
    dev_ids = [i for i in ids if i not in test_ids]
    processed = tmp_path / "processed"
    for serial, slide_id in enumerate(ids, start=1):
        _add_slide(processed, slide_id, serial, features=slide_id != ids[1])  # ids[1]: a dev slide without features
    split = tmp_path / "splits" / TASK_ID / "cv_split_v1.json"
    split.parent.mkdir(parents=True)
    split.write_text(
        json.dumps({
            "schema": "cv-split/1.0",
            "refit": {"train_slide_ids": dev_ids[:4], "inner_val_slide_ids": dev_ids[4:]},
            "test": {"slide_ids": test_ids},
        }),
        encoding="utf-8",
    )
    for name in DOUBLE_SWITCHES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(processed))
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setattr(bench, "model_encoder_ids", lambda models_dir, model_id, **kwargs: [ENCODER])
    return {"ids": ids, "test_ids": test_ids, "dev_ids": dev_ids, "processed": processed, "tmp": tmp_path}


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


# --------------------------------------------------------------------------- the dry-run plan
def test_benchmark_inference_e2e_dry_run_plan(
    bench: ModuleType, world: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _tree(world["tmp"])
    out = world["tmp"] / "out" / "inference_e2e.json"
    assert bench.main(["--model-id", "model_fixture", "--slides", "3", "--runs", "3", "--out", str(out), "--dry-run"]) == 0
    printed = capsys.readouterr().out
    plan = json.loads(printed)

    assert plan["mode"] == "dry-run" and plan["partition"] == "development"
    assert plan["slides"] == ["dev_slide_1", "dev_slide_2", "dev_slide_3"]  # role labels, never ids
    assert plan["runs"] == 3 and plan["jobs"] == 9 and plan["dispatcher"] == "on"
    assert plan["encoders_per_slide"] == [1, 1, 1] and plan["active_test_doubles"] == [] and plan["writes"] == "nothing"
    # no slide id of any kind, and in particular no test-partition slide, appears in the plan output
    assert SLIDE_ID.search(printed) is None
    for held_out in world["test_ids"]:
        assert held_out not in printed
    assert "ext_" not in printed and "feat_" not in printed
    # a dry run writes nothing: no output file and an unchanged tree
    assert not out.exists() and _tree(world["tmp"]) == before


def test_benchmark_inference_e2e_dry_run_names_active_switches_and_still_writes_nothing(
    bench: ModuleType, world: dict, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WSI_ALLOW_FAKE_LLM", "1")
    out = world["tmp"] / "never.json"
    assert bench.main(["--model-id", "model_fixture", "--out", str(out), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["active_test_doubles"] == ["WSI_ALLOW_FAKE_LLM"]
    assert not out.exists()


# --------------------------------------------------------------------------- selection and the held-out partition
def test_benchmark_inference_e2e_selects_lowest_development_slides_and_never_a_test_slide(
    bench: ModuleType, world: dict
) -> None:
    development, test = bench.load_partitions(world["tmp"] / "splits" / TASK_ID / "cv_split_v1.json")
    assert test == set(world["test_ids"]) and development == set(world["dev_ids"])
    selected = bench.select_slides(world["processed"], development, test, [ENCODER], 3)
    ids = world["ids"]
    # ids[0] is the lowest id but held-out; ids[1] is development without features: both are skipped
    assert [item.slide_id for item in selected] == [ids[2], ids[3], ids[4]]
    assert not {item.slide_id for item in selected} & test
    assert [item.role for item in selected] == ["dev_slide_1", "dev_slide_2", "dev_slide_3"]
    assert all(SLIDE_ID.search(repr(item)) is None for item in selected)  # a Selection never prints an id

    with pytest.raises(bench.BenchmarkError) as refused:
        bench.select_slides(world["processed"], development, test, [ENCODER], 6)  # only five qualify
    assert refused.value.code == "not_enough_slides"
    with pytest.raises(bench.BenchmarkError) as no_cache:
        bench.select_slides(world["processed"], development, test, ["another_encoder"], 1)
    assert no_cache.value.code == "not_enough_slides"


def test_benchmark_inference_e2e_split_must_be_consistent(bench: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"schema": "cv-split/1.0", "refit": {"train_slide_ids": ["a"], "inner_val_slide_ids": []},
                                "test": {"slide_ids": ["a"]}}), encoding="utf-8")
    with pytest.raises(bench.BenchmarkError) as overlap:
        bench.load_partitions(path)
    assert overlap.value.code == "split_inconsistent"
    path.write_text(json.dumps({"schema": "other/1"}), encoding="utf-8")
    with pytest.raises(bench.BenchmarkError) as wrong:
        bench.load_partitions(path)
    assert wrong.value.code == "split_unreadable"
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(bench.BenchmarkError):
        bench.load_partitions(path)


def test_benchmark_inference_e2e_copies_only_manifests_and_feature_caches(bench: ModuleType, world: dict) -> None:
    development, test = bench.load_partitions(world["tmp"] / "splits" / TASK_ID / "cv_split_v1.json")
    selected = bench.select_slides(world["processed"], development, test, [ENCODER], 1)
    inference = world["processed"] / selected[0].slide_id / "inference" / "inf_0000000000000001"
    inference.mkdir(parents=True)
    (inference / "result.json").write_text("{}", encoding="utf-8")
    destination = world["tmp"] / "copy"
    bench.copy_selection(selected, world["processed"], destination)
    slide_dir = destination / selected[0].slide_id
    assert sorted(p.name for p in slide_dir.iterdir()) == sorted(["features", selected[0].extraction_id])
    assert (slide_dir / selected[0].extraction_id / "patch_manifest.json").is_file()
    assert (slide_dir / "features" / selected[0].feature_ids[0] / "features.h5").is_file()
    assert not (slide_dir / "inference").exists()  # a result-cache miss is forced
    assert [p.name for p in destination.iterdir()] == [selected[0].slide_id]  # only the selected slide


# --------------------------------------------------------------------------- the honesty gate (R-32)
def test_benchmark_inference_e2e_refuses_with_test_doubles(
    bench: ModuleType, world: dict, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_MODELS", "1")

    def popen_forbidden(*args, **kwargs):
        raise AssertionError("no child process may start while a test double is on")

    def touched(*args, **kwargs):
        raise AssertionError("the refusal must come before any split, model or processed directory is read")

    monkeypatch.setattr(bench.subprocess, "Popen", popen_forbidden)
    monkeypatch.setattr(bench, "load_partitions", touched)
    monkeypatch.setattr(bench, "model_encoder_ids", touched)
    monkeypatch.setattr(bench, "select_slides", touched)
    out = world["tmp"] / "refused.json"
    assert bench.main(["--model-id", "model_fixture", "--out", str(out)]) == 1
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error_code"] == "test_doubles_active" and error["switches"] == ["WSI_ALLOW_SYNTHETIC_MODELS"]
    assert not out.exists()


def test_benchmark_inference_e2e_child_env_is_scrubbed_of_every_wsi_key(bench: ModuleType, tmp_path: Path) -> None:
    inherited = {
        "PATH": "/usr/bin", "HOME": "/home/x", "WSI_ALLOW_FAKE_LLM": "1", "WSI_LLM_PROVIDER": "fake",
        "WSI_RETRIEVER": "fixture", "WSI_DATA_DIR": "/elsewhere", "WSI_UNKNOWN_FUTURE_KEY": "1",
    }
    assert active_test_doubles(inherited) == ["WSI_ALLOW_FAKE_LLM", "WSI_LLM_PROVIDER", "WSI_RETRIEVER"]
    env = bench.build_child_env(
        inherited, data_dir=tmp_path / "raw", processed_dir=tmp_path / "proc", models_dir=tmp_path / "models",
        encoders_dir=tmp_path / "enc", scratch=tmp_path / "scratch", gpu_lock=tmp_path / "gpu.lock",
    )
    assert env["PATH"] == "/usr/bin" and env["HOME"] == "/home/x"
    assert active_test_doubles(env) == []  # the child can never carry a double
    assert "WSI_UNKNOWN_FUTURE_KEY" not in env
    assert env["WSI_DATA_DIR"] == str(tmp_path / "raw") and env["WSI_PROCESSED_DIR"] == str(tmp_path / "proc")
    assert env["WSI_JOBS_DIR"] == str(tmp_path / "scratch" / "jobs")
    assert env["WSI_AI_WORKER_ENABLED"] == "true" and env["WSI_GPU_LOCK_PATH"] == str(tmp_path / "gpu.lock")
    assert env["WSI_ALLOW_SYNTHETIC_MODELS"] == "false"
    argv = bench.child_argv(8123, tmp_path / "backend")
    assert argv[1:4] == ["-m", "uvicorn", "app.main:app"] and "--reload" not in argv
    assert argv[argv.index("--app-dir") + 1] == str(tmp_path / "backend")
    assert argv[argv.index("--host") + 1] == "127.0.0.1"


def test_benchmark_inference_e2e_real_run_starts_the_child_with_a_temp_cwd_and_scrubbed_env(
    bench: ModuleType, world: dict, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("WSI_GPU_LEASE_WAIT_S", "999")  # an inherited WSI key that must not reach the child
    seen: dict = {}

    def fake_popen(argv, **kwargs):
        seen.update(argv=argv, **kwargs)
        raise bench.BenchmarkError("server_exited", "stopped by the test before a server could start")

    monkeypatch.setattr(bench.subprocess, "Popen", fake_popen)
    out = world["tmp"] / "never.json"
    assert bench.main(["--model-id", "model_fixture", "--slides", "2", "--runs", "1", "--out", str(out)]) == 1
    assert json.loads(capsys.readouterr().err.strip().splitlines()[-1])["error_code"] == "server_exited"
    cwd = Path(seen["cwd"])
    assert cwd.name.startswith("wsi-bench-e2e-") and cwd != EXPERIMENTS.parent  # a temp cwd, never the repository
    assert not cwd.exists()  # removed in the finally block
    assert seen["env"]["WSI_GPU_LEASE_WAIT_S"] == bench.GPU_LEASE_WAIT_S
    assert seen["env"]["WSI_PROCESSED_DIR"].startswith(str(cwd)) and seen["start_new_session"] is True
    assert "--app-dir" in seen["argv"] and not out.exists()


# --------------------------------------------------------------------------- stage times, summary and output
def test_benchmark_inference_e2e_stage_times_and_spawn_share(bench: ModuleType) -> None:
    observations = [(0.0, "queued"), (0.25, "queued"), (0.5, "loading_encoder"), (1.5, "loading_encoder"),
                    (2.0, "mil_inference"), (2.25, "mil_inference"), (2.5, "completed")]
    assert bench.stage_times(observations, end=2.6) == {
        "queued": 0.5, "loading_encoder": 1.5, "mil_inference": 0.5, "completed": 0.1,
    }
    assert bench.spawn_load_seconds(observations) == 2.0
    assert bench.spawn_load_seconds([(0.0, "queued"), (0.25, "loading_encoder")]) is None  # never reached compute

    rows = [
        {"run": 1, "role": "dev_slide_1", "wall_s": 4.0, "spawn_load_s": 3.0, "peak_rss_mib": 900.0,
         "vram_used_peak_mib": 1200},
        {"run": 1, "role": "dev_slide_2", "wall_s": 2.0, "spawn_load_s": 1.0, "peak_rss_mib": 950.0,
         "vram_used_peak_mib": None},
        {"run": 2, "role": "dev_slide_1", "wall_s": 3.0, "spawn_load_s": None, "peak_rss_mib": None,
         "vram_used_peak_mib": None},
    ]
    summary = bench.summarize(rows)
    assert summary["jobs"] == 3 and summary["jobs_with_stage_observed"] == 2
    assert summary["spawn_load_share_pct"] == pytest.approx(66.7, abs=0.05)  # 4 s of 6 s over the observed jobs
    assert summary["wall_s"]["max"] == 4.0 and summary["peak_rss_mib"] == 950.0 and summary["vram_used_peak_mib"] == 1200


def test_benchmark_inference_e2e_payload_is_guard_clean_and_marks_absent_fields(
    bench: ModuleType, tmp_path: Path
) -> None:
    rows = [{"run": 1, "role": "dev_slide_1", "wall_s": 2.0, "stage_s": {"mil_inference": 0.5}, "spawn_load_s": 1.0,
             "peak_rss_mib": 800.0, "vram_used_before_mib": None, "vram_used_peak_mib": None}]
    payload = bench.build_payload(rows, slides=1, runs=1, honesty=bench.honesty_for(synthetic_model=False),
                                  sampler_name="proc_nvidia_smi", repo_root=tmp_path)
    assert payload["schema"] == payload["schema_version"] == "inference-e2e/1"
    assert payload["honesty_level"] == "REAL-VERIFIED" and bench.honesty_for(synthetic_model=True) == "SYNTHETIC-TESTED"
    assert payload["resources"] == {"sampler": "proc_nvidia_smi", "not_measured": ["vram_used_peak_mib"]}
    target = write_committed_json(tmp_path / "e2e.json", payload)  # passes the committed-JSON scan
    text = target.read_text(encoding="utf-8")
    assert SLIDE_ID.search(text) is None and "dev_slide_1" in text


def test_benchmark_inference_e2e_resource_fallback_samples_rss_and_marks_absent_gpu(
    bench: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    monkeypatch.setattr(bench, "nvidia_used_mib", lambda: None)
    with bench.ResourceTracker(os.getpid(), tmp_path / "trace.csv", None) as tracker:
        pass
    result = tracker.result()
    assert result["peak_rss_mib"] is not None and result["peak_rss_mib"] > 1.0
    assert result["vram_used_peak_mib"] is None and result["vram_used_before_mib"] is None

    values = iter([300, 450, 400, 300, 300, 300, 300, 300])
    monkeypatch.setattr(bench, "nvidia_used_mib", lambda: next(values, 300))
    monkeypatch.setattr(bench, "SAMPLE_INTERVAL_S", 0.01)
    monkeypatch.setattr(bench, "GPU_POLL_EVERY_TICKS", 1)
    with bench.ResourceTracker(os.getpid(), tmp_path / "trace2.csv", None) as tracker:
        import time

        time.sleep(0.2)
    seen = tracker.result()
    assert seen["vram_used_before_mib"] == 300 and seen["vram_used_peak_mib"] == 450


def test_benchmark_inference_e2e_uses_phase17_sampler_when_importable(bench: ModuleType) -> None:
    module = bench.load_resource_sampler()
    assert module is None or hasattr(module, "ResourceSampler")  # importable by path, or the fallback applies


def test_benchmark_inference_e2e_module_imports_no_torch() -> None:
    """The benchmark initialises no CUDA: the worker job holds the lease (R-26), this process never imports torch."""
    code = (
        "import importlib.util, sys\n"
        f"spec = importlib.util.spec_from_file_location('b', {str(SCRIPT)!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules['b'] = module\n"
        "spec.loader.exec_module(module)\n"
        "assert 'torch' not in sys.modules, 'torch was imported'\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-400:]
