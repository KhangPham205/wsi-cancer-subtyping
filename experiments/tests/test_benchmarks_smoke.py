"""Phase 17 (17-35, D-44, D-45) systems-benchmark smoke tests: the sampler, the record format and the LLM/retrieval scripts.

Nothing here is a measurement. The scripts run on ``FakeProvider``, the packaged fixture packs and captured ``/proc`` and
``nvidia-smi`` text (a fake ``/proc`` tree and a fake ``nvidia-smi`` executable); no test loads or unloads a real model,
takes the production GPU lease or writes a committed benchmark record. Every output lands in ``tmp_path``. Records from the
dry runs are SYNTHETIC-TESTED plumbing checks and are never speed evidence.
"""

from __future__ import annotations

import csv
import importlib
import json
import stat
import sys
import time
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"

#: The D-44 trace header, spelled out here on purpose (not imported from the module under test).
D44_COLUMNS = ["t_ms", "gpu_mem_mib", "gpu_util_pct", "mem_available_mib", "swap_free_mib", "rss_ollama_mib", "rss_worker_mib"]
D44_RECORD_KEYS = {
    "scenario", "run_id", "commit", "measured_at", "host", "background", "ollama", "options", "repeats", "summary", "honesty_level",
}

MEMINFO = """MemTotal:       16384000 kB
MemFree:         1024000 kB
MemAvailable:    9437184 kB
Buffers:          102400 kB
SwapTotal:       4194304 kB
SwapFree:        3145728 kB
"""


@pytest.fixture(scope="module", autouse=True)
def _benchmarks_on_path():
    sys.path.insert(0, str(BENCHMARKS))
    yield
    sys.path.remove(str(BENCHMARKS))


@pytest.fixture(scope="module")
def rs(_benchmarks_on_path):
    return importlib.import_module("resource_sampler")


@pytest.fixture(scope="module")
def ll(_benchmarks_on_path):
    return importlib.import_module("llm_latency")


def _write_proc(root: Path, pid: int, *, comm: str, ppid: int, argv: list[str], rss_kib: int | None) -> None:
    directory = root / str(pid)
    directory.mkdir(parents=True)
    (directory / "stat").write_text(f"{pid} ({comm}) S {ppid} {pid} {pid} 0 -1 4194560\n", encoding="ascii")
    (directory / "cmdline").write_bytes(b"\0".join(part.encode() for part in argv) + (b"\0" if argv else b""))
    lines = [f"Name:\t{comm.split()[0]}"]
    if rss_kib is not None:
        lines.append(f"VmRSS:\t{rss_kib} kB")
    (directory / "status").write_text("\n".join(lines) + "\n", encoding="ascii")


@pytest.fixture()
def fake_proc(tmp_path: Path) -> Path:
    """A captured /proc: ollama serve (100) with a runner child (200) and its own child (400); a worker (300)."""
    root = tmp_path / "proc"
    root.mkdir()
    (root / "meminfo").write_text(MEMINFO, encoding="ascii")
    _write_proc(root, 1, comm="systemd", ppid=0, argv=["/sbin/init"], rss_kib=12_000)
    _write_proc(root, 100, comm="ollama", ppid=1, argv=["/usr/local/bin/ollama", "serve"], rss_kib=51_200)
    # the runner's own command line is deliberately unrecognisable: it is found only through its parent links
    _write_proc(root, 200, comm="ollama (runner)", ppid=100, argv=["/tmp/x/llama_server", "--port", "4242"], rss_kib=3_072_000)
    _write_proc(root, 400, comm="helper", ppid=200, argv=["/tmp/x/helper"], rss_kib=1_024)
    _write_proc(root, 300, comm="python", ppid=1, argv=["python", "bench.py"], rss_kib=204_800)
    _write_proc(root, 500, comm="kworker", ppid=2, argv=[], rss_kib=None)
    return root


@pytest.fixture()
def fake_smi(tmp_path: Path) -> Path:
    """A fake nvidia-smi: prints ``426, 35`` lines like ``-lms`` does and records its argument list."""
    script = tmp_path / "bin" / "nvidia-smi"
    script.parent.mkdir()
    script.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$@\" > '{script.parent / 'argv.txt'}'\n"
        "while true; do\n"
        "  echo '426, 35'\n"
        "  sleep 0.02\n"
        "done\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


# ------------------------------------------------------------------------------------------------ parsers
def test_meminfo_parse(rs) -> None:
    parsed = rs.parse_meminfo(MEMINFO)
    assert parsed["mem_available_mib"] == 9216.0  # 9437184 kB
    assert parsed["swap_free_mib"] == 3072.0  # 3145728 kB
    assert parsed["mem_total_mib"] == 16000.0
    assert rs.parse_meminfo("MemTotal: 1 kB\n")["mem_available_mib"] is None  # a missing field is None, never 0


def test_nvidia_smi_csv_parse(rs) -> None:
    assert rs.parse_nvidia_smi_line("426, 35") == (426, 35)  # comma + space, as nvidia-smi prints it
    assert rs.parse_nvidia_smi_line("426, 35\n") == (426, 35)
    assert rs.parse_nvidia_smi_line("426, [N/A]") == (426, None)
    for bad in ("", "426", "1, 2, 3", "abc, 4"):
        with pytest.raises(ValueError):
            rs.parse_nvidia_smi_line(bad)


def test_runner_is_found_among_the_descendants_of_ollama_serve(rs, fake_proc: Path) -> None:
    """RESEARCH A3: the runner has no recognisable command line; it is a descendant of ``ollama serve``."""
    assert rs.find_ollama_serve_pids(fake_proc) == [100]
    assert rs.ollama_runner_pids(fake_proc) == [200, 400]
    assert rs.sum_rss_mib([200, 400], fake_proc) == 3001.0  # 3,072,000 + 1,024 kB
    assert rs.sum_rss_mib([500, 9999], fake_proc) is None  # unreadable pids give None, not 0


def test_start_snapshot_flags_high_background_load(rs, fake_proc: Path) -> None:
    snapshot = rs.start_snapshot(fake_proc)
    assert snapshot["background_load"] == "normal"  # 9216 MiB available
    assert [row["name"] for row in snapshot["top_rss"]][:2] == ["ollama", "python"]  # sorted by RSS (the runner's comm is 'ollama')
    assert len(snapshot["top_rss"]) <= 5
    (fake_proc / "meminfo").write_text(MEMINFO.replace("9437184", "3145728"), encoding="ascii")  # 3 GiB
    assert rs.start_snapshot(fake_proc)["background_load"] == "high"


# ------------------------------------------------------------------------------------------------ sampler
def test_sampler_writes_trace_csv_columns(rs, fake_proc: Path, fake_smi: Path, tmp_path: Path) -> None:
    trace = tmp_path / "out" / "resource_trace_p2.csv"
    seen: list[dict] = []

    def hook(row: dict) -> str | None:
        seen.append(row)
        return "stop" if row["rss_worker_mib"] == 0.0 else None

    sampler = rs.ResourceSampler(trace, interval_ms=50, proc_root=fake_proc, worker_pid=300, nvidia_smi=str(fake_smi), on_sample=hook)
    with sampler:
        time.sleep(0.3)
    with trace.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == D44_COLUMNS  # exactly the D-44 header
    assert len(rows) >= 4  # one on enter, ticks, one on exit
    first = dict(zip(rows[0], rows[1], strict=True))
    assert first["gpu_mem_mib"] == "426" and first["gpu_util_pct"] == "35"
    assert float(first["mem_available_mib"]) == 9216.0 and float(first["swap_free_mib"]) == 3072.0
    assert float(first["rss_ollama_mib"]) == 3001.0 and float(first["rss_worker_mib"]) == 200.0
    times = [int(row[0]) for row in rows[1:]]
    assert times == sorted(times) and times[0] == 0
    assert (fake_smi.parent / "argv.txt").read_text(encoding="utf-8").split("\n")[:-1] == [
        "--query-gpu=memory.used,utilization.gpu",
        "--format=csv,noheader,nounits",
        "-lms",
        "50",
    ]
    assert sampler.gpu_available is True and sampler.rows_written == len(rows) - 1
    assert sampler.start_snapshot["background_load"] == "normal"
    assert seen and not sampler.abort_event.is_set()


def test_sampler_leaves_cells_empty_without_a_runner_or_a_gpu_tool(rs, fake_proc: Path, tmp_path: Path) -> None:
    """No runner and no nvidia-smi: the cells are empty, never a fake 0; the abort hook can stop the driver."""
    for pid in (200, 400):
        for name in ("stat", "cmdline", "status"):
            (fake_proc / str(pid) / name).unlink()
        (fake_proc / str(pid)).rmdir()
    trace = tmp_path / "trace.csv"
    sampler = rs.ResourceSampler(
        trace, interval_ms=50, proc_root=fake_proc, worker_pid=300, nvidia_smi=str(tmp_path / "missing-nvidia-smi"),
        on_sample=lambda row: "low memory",
    )
    with sampler:
        pass
    rows = list(csv.DictReader(trace.open(encoding="utf-8", newline="")))
    assert rows and rows[0]["gpu_mem_mib"] == "" and rows[0]["rss_ollama_mib"] == "" and rows[0]["rss_worker_mib"] == "200.0"
    assert sampler.gpu_available is False
    assert sampler.abort_event.is_set() and sampler.abort_reason == "low memory"


# ------------------------------------------------------------------------------------------------ dry run
def _dry_run(ll, tmp_path: Path, fake_proc: Path, fake_smi: Path, *extra: str) -> tuple[int, Path]:
    systems = tmp_path / "systems"
    code = ll.main(
        [
            "--dry-run-fake",
            "--systems-dir", str(systems),
            "--proc-root", str(fake_proc),
            "--nvidia-smi", str(fake_smi),
            "--interval-ms", "50",
            *extra,
        ]
    )
    return code, systems


def test_llm_latency_dry_run_writes_systems_json(ll, rs, fake_proc: Path, fake_smi: Path, tmp_path: Path) -> None:
    code, systems = _dry_run(ll, tmp_path, fake_proc, fake_smi, "--scenario", "p2", "--repeats", "2")
    assert code == 0
    data = json.loads((systems / "llm_latency.json").read_text(encoding="utf-8"))
    assert data["schema"] == "llm-latency/1.0"
    assert list(data["scenarios"]) == ["p1", "p2", "p3", "p9"]
    record = data["scenarios"]["p2"]
    assert D44_RECORD_KEYS <= set(record)
    assert record["schema"] == "systems-benchmark/1.0" and record["scenario"] == "p2"
    assert record["honesty_level"] == "SYNTHETIC-TESTED"  # a dry run is plumbing, never speed evidence
    assert record["summary"]["n"] == 8 == len(record["repeats"])  # 2 labels x 2 languages x 2 repeats, warm-up excluded
    assert {item["label"] for item in record["repeats"]} == {"LUAD", "LUSC"}
    # the scripted FakeProvider reply is a compliant EN answer and falls back in VI: either way the request ran end to end
    assert {item["outcome"] for item in record["repeats"]} <= {"generated", "fallback"}
    assert all(1 <= item["chat_calls"] <= 3 for item in record["repeats"])  # a repair adds a call
    assert record["ollama"]["models"][0]["name"] == "fake-provider"
    # the other scenarios are honest placeholders, not invented numbers
    for name in ("p1", "p3", "p9"):
        placeholder = data["scenarios"][name]
        assert placeholder["status"] == "not_run" and placeholder["summary"]["n"] == 0
    with (systems / "resource_trace_p2.csv").open(encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == D44_COLUMNS
    # nothing was written next to the committed benchmarks
    assert not list((BENCHMARKS).glob("systems*.json")) and not list(BENCHMARKS.glob("llm_latency*.json"))


def test_dry_run_refuses_an_output_dir_under_the_committed_benchmarks(ll, fake_proc: Path, fake_smi: Path, tmp_path: Path, capsys) -> None:
    code = ll.main(["--scenario", "p2", "--dry-run-fake", "--systems-dir", str(BENCHMARKS / "tmp_systems")])
    assert code == 2 and not (BENCHMARKS / "tmp_systems").exists()
    assert "invalid_output_dir" in capsys.readouterr().out
