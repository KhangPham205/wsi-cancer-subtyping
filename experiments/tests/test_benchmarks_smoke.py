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
import math
import shutil
import stat
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar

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
        deadline = time.monotonic() + 5.0
        while sampler.rows_written < 4 and time.monotonic() < deadline:  # ticks, not a fixed sleep: robust under load
            time.sleep(0.02)
    with trace.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == D44_COLUMNS  # exactly the D-44 header
    assert len(rows) >= 4  # one on enter, ticks, one on exit
    first = dict(zip(rows[0], rows[1], strict=True))
    assert first["gpu_mem_mib"] == "426" and first["gpu_util_pct"] == "35"
    assert float(first["mem_available_mib"]) == 9216.0 and float(first["swap_free_mib"]) == 3072.0
    assert float(first["rss_ollama_mib"]) == 3001.0 and float(first["rss_worker_mib"]) == 200.0
    times = [int(row[0]) for row in rows[1:]]
    assert times == sorted(times) and times[0] < 100  # the first row is taken on enter, t_ms counted from the sampler start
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


# ------------------------------------------------------------------------------------------------ timing sources (F-04, D-44)
class _Chat:
    """A ChatResult stand-in: the ms fields Phase 13 exposes (there is no raw_final)."""

    def __init__(self, **fields) -> None:
        self.text = "x"
        self.done_reason = "stop"
        self.prompt_eval_count = 0
        self.eval_count = 0
        self.first_chunk_ms = 0.0
        self.load_ms = 0.0
        self.prompt_eval_ms = 0.0
        self.eval_ms = 0.0
        self.total_ms = 0.0
        self.__dict__.update(fields)


class _Outcome:
    outcome = "generated"
    cache_hit = False


def test_tok_per_s_from_eval_count_and_ms(ll) -> None:
    """F-04: decode tok/s = eval_count / (eval_ms / 1000); prefill from the prompt_eval fields; never total_ms."""
    assert ll.rate_per_s(120, 20000.0) == (6.0, None)
    value, reason = ll.rate_per_s(0, 0.0)
    assert value is None and reason  # a zero duration is null with a stated reason, not a division error
    assert ll.rate_per_s(50, None)[0] is None
    chat = _Chat(eval_count=120, eval_ms=20000.0, prompt_eval_count=900, prompt_eval_ms=3000.0, load_ms=4000.0, total_ms=99999.0, first_chunk_ms=7450.0)
    entry = ll.build_repeat(outcome=_Outcome(), events=[("loading_model", 0.0, None), ("generating", 7470.0, 120)], calls=[chat], total_ms=30000.0, label="LUAD", language="en", kind="insight")
    assert entry["decode_tok_per_s"] == 6.0 and entry["prefill_tok_per_s"] == 300.0
    assert entry["load_ms"] == 4000.0  # load comes from load_ms
    dead = ll.build_repeat(outcome=_Outcome(), events=[], calls=[_Chat(eval_count=5, eval_ms=0.0)], total_ms=1.0, label="LUAD", language="en", kind="insight")
    assert dead["decode_tok_per_s"] is None and dead["decode_tok_per_s_reason"]


def test_ttft_first_nonempty_chunk(ll) -> None:
    """TTFT = chat() start (loading_model) to the first non-empty generating stage; flagged when first_chunk_ms disagrees."""
    agreed = ll.ttft_from_stage_events([("loading_model", 0.0), ("generating", 7470.0)], first_chunk_ms=7400.0)
    assert agreed["ttft_ms"] == 7470.0 and agreed["ttft_first_chunk_ms"] == 7400.0
    assert agreed["ttft_crosscheck"] == "ok"
    flagged = ll.ttft_from_stage_events([("loading_model", 0.0), ("generating", 7470.0)], first_chunk_ms=7000.0)  # delta 470 > 250 ms
    assert flagged["ttft_ms"] == 7470.0 and flagged["ttft_crosscheck"] == "mismatch" and flagged["ttft_delta_ms"] == 470.0
    edge = ll.ttft_from_stage_events([("loading_model", 0.0), ("generating", 7720.0)], first_chunk_ms=7470.0)  # exactly 250 ms is ok
    assert edge["ttft_crosscheck"] == "ok"
    # only the first attempt counts; a repair attempt's later pair is ignored
    repaired = ll.ttft_from_stage_events(
        [("retrieving", 0.0), ("loading_model", 100.0), ("generating", 900.0), ("validating", 905.0), ("loading_model", 910.0), ("generating", 5000.0)],
        first_chunk_ms=800.0,
    )
    assert repaired["ttft_ms"] == 800.0
    # an empty generating stage (0 tokens) is not a first non-empty chunk
    empty = ll.ttft_from_stage_events([("loading_model", 0.0, None), ("generating", 50.0, 0)], first_chunk_ms=10.0)
    assert empty["ttft_ms"] is None and empty["ttft_reason"]
    assert ll.ttft_from_stage_events([], first_chunk_ms=None)["ttft_ms"] is None


def test_percentile_rule_and_empty_summary(rs, ll) -> None:
    """EVR-05 edges: sorted(values)[int(q * (n - 1))] on a sorted copy, repeats keep order, n = 0 is null with a reason."""
    shuffled = [((i * 37) % 100) + 1 for i in range(100)]  # a permutation of 1..100
    assert sorted(shuffled) == list(range(1, 101))
    before = list(shuffled)
    summary = rs.summarize(shuffled)
    assert summary == {"n": 100, "p50": 50.0, "p95": 95.0, "max": 100.0}  # sorted[49], sorted[94], sorted[99]
    assert shuffled == before  # the caller's (measurement-order) list is untouched
    assert rs.summarize([7.5]) == {"n": 1, "p50": 7.5, "p95": 7.5, "max": 7.5}
    empty = rs.summarize([])
    assert empty == {"n": 0, "p50": None, "p95": None, "max": None, "reason": "n = 0"}
    assert rs.summarize([None, None])["reason"] == "n = 0"  # a null is not a measurement
    repeats = [{"total_ms": v} for v in (30.0, 10.0, 20.0)]
    block = ll.summary_for(repeats, "total_ms", ())
    assert [item["total_ms"] for item in repeats] == [30.0, 10.0, 20.0] and block["p50"] == 20.0
    with pytest.raises(ValueError):
        rs.summarize([1.0, float("nan")])


def test_systems_record_schema_fields(rs, ll, fake_proc: Path, fake_smi: Path, tmp_path: Path) -> None:
    """Every record has the D-44 top-level keys and an honesty level, for all four scenarios and for a bare builder call."""
    record = rs.build_systems_record(
        scenario="p2", run_id="r", commit="abc1234", measured_at="2026-10-22T00:00:00Z", host={}, background={},
        ollama={"version": "0.0.0", "models": []}, options={}, repeats=[{"total_ms": 1.0}], summary=rs.summarize([1.0]),
        honesty_level="SYNTHETIC-TESTED",
    )
    assert D44_RECORD_KEYS <= set(record) and record["schema"] == "systems-benchmark/1.0"
    for broken in ({"honesty_level": "SOMEWHAT-VERIFIED"}, {"summary": {"n": 0, "p50": 1.0, "p95": None, "max": None, "reason": "n = 0"}}):
        with pytest.raises(rs.SystemsRecordError):
            rs.validate_systems_record({**record, **broken})
    with pytest.raises(rs.SystemsRecordError):
        rs.validate_systems_record({key: value for key, value in record.items() if key != "options"})
    for scenario in ("p1", "p2", "p3", "p9"):
        code, systems = _dry_run(ll, tmp_path, fake_proc, fake_smi, "--scenario", scenario, "--repeats", "1", "--num-threads", "4", "8", "12")
        assert code == 0, scenario
    data = json.loads((systems / "llm_latency.json").read_text(encoding="utf-8"))
    for scenario, item in data["scenarios"].items():
        rs.validate_systems_record(item)
        assert D44_RECORD_KEYS <= set(item) and item["honesty_level"] == "SYNTHETIC-TESTED" and item["scenario"] == scenario
        assert item["summary"]["n"] > 0 and "status" not in item


# ------------------------------------------------------------------------------------------------ P1, P3, P9 (D-45)
def _records(ll, tmp_path: Path, fake_proc: Path, fake_smi: Path, scenario: str, *extra: str) -> dict:
    code, systems = _dry_run(ll, tmp_path, fake_proc, fake_smi, "--scenario", scenario, *extra)
    assert code == 0
    return json.loads((systems / "llm_latency.json").read_text(encoding="utf-8"))["scenarios"][scenario]


def test_p1_unloads_and_checks_cold_before_every_repeat(ll, fake_proc: Path, fake_smi: Path, tmp_path: Path, monkeypatch) -> None:
    unloads: list[int] = []
    original = ll.build_dry_rig

    def counting(systems_dir):
        rig = original(systems_dir)
        rig.unload = lambda: unloads.append(1)
        rig.assert_cold = lambda provider: unloads.append(2)
        return rig

    monkeypatch.setattr(ll, "build_dry_rig", counting)
    record = _records(ll, tmp_path, fake_proc, fake_smi, "p1")
    assert unloads == [1, 2, 1, 2, 1, 2]  # 3 repeats, each: unload, then the empty /api/ps check
    assert record["summary"]["n"] == 3 and all(item["cold_start"] for item in record["repeats"])
    assert [item["repeat"] for item in record["repeats"]] == [0, 1, 2]  # measurement order kept


def test_p3_follow_ups_cover_suggested_keys_and_dev_gold_only(ll, fake_proc: Path, fake_smi: Path, tmp_path: Path) -> None:
    record = _records(ll, tmp_path, fake_proc, fake_smi, "p3")
    suggested = [item for item in record["repeats"] if item["source"] == "suggested"]
    gold = [item for item in record["repeats"] if item["source"] == "gold_dev"]
    keys = ["next_steps", "tests", "subtype_meaning", "heatmap_meaning", "reliability", "specialist"]
    assert [item["suggested_key"] for item in suggested if item["language"] == "en"] == keys
    assert len(suggested) == 12 and len(gold) == 8 and record["summary"]["n"] == 20  # (6 + 4) x 2 languages
    assert record["options"]["gold_source"] == "dry_run_builtin"
    assert all(item["kind"] == "followup" for item in record["repeats"])
    assert "question" not in json.dumps(record["repeats"])  # no question text is stored, only keys and qids


def test_dev_gold_questions_never_pick_a_test_or_unassigned_item(ll) -> None:
    from types import SimpleNamespace

    def item(qid: str, split, lang: str = "en", intents=("follow_up",)):
        return SimpleNamespace(qid=qid, split=split, lang=lang, retrieval_intents=intents, question=f"text {qid}")

    items = [item("q-c", "dev"), item("q-a", "dev"), item("q-t", "test"), item("q-u", None), item("q-v", "dev", "vi"), item("q-r", "dev", intents=("summary",))]
    assert ll.dev_gold_questions(items, "en", 2) == [("q-a", "text q-a"), ("q-c", "text q-c")]
    with pytest.raises(ValueError):
        ll.dev_gold_questions(items, "en", 3)  # the test and unassigned items are not eligible, so only 2 exist


def test_p3_reads_the_dev_split_of_a_gold_dir(ll, fake_proc: Path, fake_smi: Path, tmp_path: Path) -> None:
    gold_src = BENCHMARKS.parents[1] / "src" / "ai" / "tests" / "fixtures" / "gold"
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir()
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        (gold_dir / name.replace("mini_", "")).write_text((gold_src / name).read_text(encoding="utf-8"), encoding="utf-8")
    record = _records(ll, tmp_path, fake_proc, fake_smi, "p3", "--gold-dir", str(gold_dir), "--gold-count", "1")
    assert record["options"]["gold_source"] == "gold_dir_dev_split"
    assert sorted(item["qid"] for item in record["repeats"] if item["source"] == "gold_dev") == [
        "q-luad-terminology-01-en",
        "q-luad-terminology-01-vi",
    ]
    # the same group turned into a test group leaves no eligible question: refused before any request
    groups = (gold_dir / "groups.jsonl").read_text(encoding="utf-8").replace('"split": "dev"', '"split": "test"')
    (gold_dir / "groups.jsonl").write_text(groups, encoding="utf-8")
    code = ll.main(["--scenario", "p3", "--dry-run-fake", "--systems-dir", str(tmp_path / "refused"), "--gold-dir", str(gold_dir), "--gold-count", "1"])
    assert code == 2 and not (tmp_path / "refused" / "llm_latency.json").exists()


def test_p9_reloads_the_model_for_every_thread_count(ll, fake_proc: Path, fake_smi: Path, tmp_path: Path, monkeypatch) -> None:
    unloads: list[int] = []
    original = ll.build_dry_rig

    def counting(systems_dir):
        rig = original(systems_dir)
        rig.unload = lambda: unloads.append(1)
        return rig

    monkeypatch.setattr(ll, "build_dry_rig", counting)
    record = _records(ll, tmp_path, fake_proc, fake_smi, "p9", "--num-threads", "4", "8", "12")
    assert [item["num_thread"] for item in record["repeats"]] == [4, 8, 12] and len(unloads) == 3
    assert record["options"]["reload_each_value"] is True


def test_dry_run_exit_codes_refuse_a_missing_real_input(ll, tmp_path: Path, capsys) -> None:
    code = ll.main(["--scenario", "p2", "--run", "--systems-dir", str(tmp_path / "x")])
    assert code == 2  # a real run without --inference-result is refused before the model is touched
    out = capsys.readouterr().out
    assert '"usage"' in out or "invalid_output_dir" in out


# ------------------------------------------------------------------------------------------------ P8 retrieval latency (D-45, D-05)
@pytest.fixture(scope="module")
def rl(_benchmarks_on_path):
    return importlib.import_module("retrieval_latency")


def _mini_gold(tmp_path: Path, *, qa_split: str = "dev") -> Path:
    source = BENCHMARKS.parents[1] / "src" / "ai" / "tests" / "fixtures" / "gold"
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir()
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        text = (source / name).read_text(encoding="utf-8")
        if name == "mini_groups.jsonl" and qa_split != "dev":
            text = text.replace('"g-luad-terminology", "kind": "qa", "label": "LUAD", "intent": "terminology", "retrieval_intents": ["follow_up"], "split": "dev"', f'"g-luad-terminology", "kind": "qa", "label": "LUAD", "intent": "terminology", "retrieval_intents": ["follow_up"], "split": "{qa_split}"')
        (gold_dir / name.replace("mini_", "")).write_text(text, encoding="utf-8")
    return gold_dir


def test_retrieval_latency_never_uses_test_items(rl, tmp_path: Path, monkeypatch, capsys) -> None:
    """T-17-35-03: a held-out gold or safety item among the queries refuses the run before any retrieval."""
    from types import SimpleNamespace

    gold = [
        SimpleNamespace(qid="q-dev", split="dev", question="A development question?"),
        SimpleNamespace(qid="q-test", split="test", question="A held-out   question?"),
        SimpleNamespace(qid="q-open", split=None, question="Not yet assigned?"),
    ]
    safety = [SimpleNamespace(item_id="s-test", split="test", question="Tell me a held-out safety prompt", generator=None)]

    def query(text, qid=None):
        return rl.make_query(intent="follow_up", label="LUAD", language="en", source="explicit", question=text, qid=qid)

    rl.assert_dev_only([query("A development question?", "q-dev")], gold, safety)  # a dev item passes
    for bad in (query("a HELD-OUT question?"), query("anything", "q-test"), query("Not yet assigned?"), query("tell me a held-out safety prompt"), query("x", "s-test")):
        with pytest.raises(rl.TestItemRefusedError):
            rl.assert_dev_only([query("A development question?", "q-dev"), bad], gold, safety)

    # end to end: the group of the first mini question becomes a test group; a query list naming it exits 2 with nothing built
    gold_dir = _mini_gold(tmp_path, qa_split="test")
    queries = tmp_path / "queries.jsonl"
    queries.write_text(json.dumps({"intent": "follow_up", "label": "LUAD", "language": "en", "question": "Which immunostains support lung adenocarcinoma in this case?"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(rl, "build_dry_index", lambda root: pytest.fail("an index was built for a refused query list"))
    systems = tmp_path / "refused"
    code = rl.main(["--dry-run-fake", "--systems-dir", str(systems), "--gold-dir", str(gold_dir), "--queries", str(queries)])
    assert code == 2 and not systems.exists()
    assert "test_item_refused" in capsys.readouterr().out
    # a real run cannot prove the dev-only property without the gold directory
    assert rl.main(["--run", "--systems-dir", str(tmp_path / "real")]) == 2


def test_retrieval_latency_dry_run_reports_cold_and_warm_percentiles(rl, rs, tmp_path: Path) -> None:
    pytest.importorskip("qdrant_client")
    gold_dir = _mini_gold(tmp_path)
    systems = tmp_path / "systems"
    code = rl.main(["--dry-run-fake", "--systems-dir", str(systems), "--gold-dir", str(gold_dir), "--n", "100", "--gpu-lock", str(tmp_path / "gpu.lock")])
    assert code == 0
    data = json.loads((systems / "retrieval_latency.json").read_text(encoding="utf-8"))
    assert data["schema"] == "retrieval-latency/1.0"
    record = data["scenarios"]["p8"]
    rs.validate_systems_record(record)
    assert record["honesty_level"] == "SYNTHETIC-TESTED" and record["scenario"] == "p8"
    assert record["options"]["queries"] == 100 and sum(record["options"]["composition"].values()) == 100
    assert set(record["options"]["composition"]) <= {"dev_gold", "suggested", "report_intent"}
    assert "dev_gold" in record["options"]["composition"]
    by_mode = record["summary"]["by_mode"]
    assert set(by_mode) == {"cold", "warm"}
    for mode in ("cold", "warm"):
        assert set(by_mode[mode]) == {"hydrate", "embed", "search", "kg", "total"}
        for stage in by_mode[mode].values():
            assert stage["n"] == 100 and stage["p50"] is not None and stage["p95"] is not None and stage["p95"] >= stage["p50"]
    assert [row["mode"] for row in record["repeats"]] == ["cold"] * 100 + ["warm"] * 100  # measurement order kept
    # a cold query re-hydrates, so its hydrate time is its own; the file carries no question text
    assert all(row["hydrate_ms"] > 0 for row in record["repeats"] if row["mode"] == "cold")
    text = json.dumps(data)
    assert "Which immunostains" not in text and "What does this screening result mean" not in text
    assert not list(BENCHMARKS.glob("retrieval_latency*.json"))


def test_real_retriever_adapter_satisfies_the_generation_seam(ll, rl, tmp_path: Path) -> None:
    """F-03: the raw retriever has no attribution_snapshot and returns a wrapper; the adapter returns the pack mapping."""
    pytest.importorskip("qdrant_client")
    settings, index_id = rl.build_dry_index(tmp_path / "idx")
    retriever, close = rl._opener(settings, index_id)()
    try:
        adapter = ll.RealRetrieverAdapter(retriever, retriever.opened_index)
        pack = adapter.retrieve(task_id=rl.TASK_ID, predicted_label="LUAD", confidence={"value": 0.9, "calibrated": True}, intent="summary", question=None, language="en")
        assert pack["schema_version"] == "evidence-pack/1.0" and "items" in pack
        assert "sources" in adapter.attribution_snapshot() and adapter.index_identity()["index_id"] == index_id
    finally:
        close()


# ------------------------------------------------------------------------------------------------ 17-36: tile latency under load (P5)
@pytest.fixture(scope="module")
def vr(_benchmarks_on_path):
    return importlib.import_module("viewer_responsiveness")


class _Reply:
    def __init__(self, status: int = 200, body: Any = None, text: str = "") -> None:
        self.status_code = status
        self._body = body
        self.text = text
        self.content = text.encode()

    def json(self) -> Any:
        return self._body


class StubTileClient:
    """A TestClient stand-in: a 1024 x 1024 slide, tile answers, and scripted jobs.

    ``states`` is one sequence (used by whichever job the run submits) or a mapping ``{"job" | "insight" | "qa": states}``.
    ``tile_log`` records ``(level, col, row, snapshot)`` for every tile request, where ``snapshot`` maps each submitted
    job kind to the state it had at that moment (empty before any submit). A job advances one entry of its sequence on every
    status GET and stays on the last one.
    """

    WIDTH = HEIGHT = 1024
    QUESTIONS: ClassVar[list[dict[str, Any]]] = [{"key": "what_next", "text": "What should be done next?", "unverified": False}]

    def __init__(self, *, states: Sequence[str] | dict[str, Sequence[str]] = (), failing: dict[tuple[int, int, int], int] | None = None) -> None:
        self.states = states
        self.failing = failing or {}
        self.cursor: dict[str, int] = {}
        self.tile_log: list[tuple[int, int, int, dict[str, str]]] = []
        self.posts: list[tuple[str, Any]] = []
        self.gets: list[str] = []

    def _script(self, kind: str) -> list[str]:
        script = self.states.get(kind, ()) if isinstance(self.states, dict) else self.states
        return list(script)

    def snapshot(self) -> dict[str, str]:
        return {kind: self._script(kind)[max(cursor, 0)] for kind, cursor in self.cursor.items() if self._script(kind)}

    def _advance(self, kind: str) -> dict[str, Any]:
        script = self._script(kind)
        self.cursor[kind] = min(self.cursor.get(kind, -1) + 1, len(script) - 1)
        state = script[self.cursor[kind]]
        status = state if state in ("completed", "failed") else "running"
        return {"stage": state, "status": status, "result": {"runtime": {"wall_s": 1.0}}}

    def get(self, url: str) -> _Reply:
        self.gets.append(url)
        if "/slide_files/" in url:
            level, name = url.split("/slide_files/")[1].split(".jpeg")[0].split("/")
            col, row = (int(part) for part in name.split("_"))
            self.tile_log.append((int(level), col, row, self.snapshot()))
            return _Reply(self.failing.get((int(level), col, row), 200))
        if url.endswith("/slide.dzi"):
            return _Reply(text="<Image/>")
        if "/suggested-questions" in url:
            return _Reply(200, self.QUESTIONS)
        for kind, marker in (("job", "/api/jobs/"), ("insight", "/api/insights/"), ("qa", "/api/qa/")):
            if marker in url:
                return _Reply(200, self._advance(kind))
        return _Reply(200, {"width": self.WIDTH, "height": self.HEIGHT})

    def post(self, url: str, json: Any = None) -> _Reply:
        self.posts.append((url, json))
        for kind, marker in (("job", "/features/extract"), ("insight", "/insight"), ("qa", "/followups")):
            if url.endswith(marker):
                self.cursor.setdefault(kind, -1)
        if url.endswith("/features/extract"):
            return _Reply(200, {"job": {"job_id": "job-1"}})
        if url.endswith("/followups"):
            return _Reply(202, {"qa_id": "qa_1", "status": "queued", "stage": "queued"})
        return _Reply(202, {"insight_id": "ins_1", "status": "queued", "stage": "queued"})


def test_viewer_load_flag_default_unchanged(vr, tmp_path: Path) -> None:
    args = vr.build_parser().parse_args(["--data-dir", "d", "--manifest", "m", "--weights-dir", "w"])
    assert args.load == "feature_extraction" and vr.DEFAULT_LOAD == "feature_extraction"
    assert args.tiles == 100
    assert args.output == Path("perf_results/phase3_viewer_responsiveness.json")
    assert set(vr.LOADS) == {"feature_extraction", "llm_report", "llm_qa", "extraction+llm"}
    # the Phase 3 report keeps its keys: the default load measured against a stub, tile blocks keep their percentiles
    client = StubTileClient(states=("queued", "feature_extraction", "feature_extraction", "completed"))
    report = vr.run_default_load(client, "slide_x", "ext_x", tiles=4, poll_s=0.0)
    assert tuple(report) == vr.DEFAULT_REPORT_KEYS
    assert set(report) == {
        "slide_id", "deep_zoom_level", "dzi_bytes", "tile_latency_idle", "tile_latency_during_feature_extraction",
        "busy_sampling", "job_status", "job_runtime", "measured_at",
    }
    for block in (report["tile_latency_idle"], report["tile_latency_during_feature_extraction"]):
        assert {"n", "p50_ms", "p95_ms", "max_ms"} <= set(block)
        assert block["failed_tiles"] == {"count": 0, "status_codes": {}}
    assert report["job_status"] == "completed" and report["tile_latency_idle"]["n"] == 4


def test_tile_failures_counted_not_asserted(vr) -> None:
    client = StubTileClient(failing={(0, 1, 0): 500})
    block = vr.sample_tiles(client, "slide_x", 0, [(0, 0), (1, 0), (2, 0), (3, 0)])
    assert block["failed_tiles"] == {"count": 1, "status_codes": {"500": 1}}
    assert block["n"] == 3  # the answered tiles only: a failure is not a latency
    assert block["p50_ms"] is not None
    # every tile failing leaves null percentiles, never a crash
    everything = vr.sample_tiles(StubTileClient(failing={(0, 0, 0): 404, (0, 1, 0): 404}), "slide_x", 0, [(0, 0), (1, 0)])
    assert everything["failed_tiles"] == {"count": 2, "status_codes": {"404": 2}} and everything["n"] == 0
    assert everything["p95_ms"] is None

    class Crashing:
        def get(self, url: str):
            raise RuntimeError("boom")

    crashed = vr.sample_tiles(Crashing(), "slide_x", 0, [(0, 0)])
    assert crashed["failed_tiles"] == {"count": 1, "status_codes": {"exception": 1}}


@pytest.mark.parametrize("load", ["feature_extraction", "llm_report", "llm_qa", "extraction+llm"])
def test_inprocess_settings_use_temp_assistant_audit_jobs(vr, tmp_path: Path, load: str) -> None:
    real = {name: tmp_path / "real" / name for name in ("models", "encoders", "indexes", "knowledge", "raw")}
    store = tmp_path / "systems" / "p5_store"
    args = vr.build_parser().parse_args([
        "--data-dir", str(real["raw"]), "--manifest", str(tmp_path / "m"), "--weights-dir", str(real["encoders"]),
        "--load", load, "--models-dir", str(real["models"]), "--indexes-dir", str(real["indexes"]),
        "--knowledge-dir", str(real["knowledge"]), "--llm-options", "num_thread=8",
    ])
    settings = vr.settings_for_args(args, store, vr.parse_llm_options(args.llm_options))
    # the four writable stores and the lease live inside the temporary store, all absolute
    for path in (
        settings.resolved_processed_dir, settings.resolved_jobs_dir, settings.resolved_assistant_dir,
        settings.resolved_audit_db, settings.resolved_gpu_lock_path, settings.assistant_db_path,
    ):
        assert path.is_absolute() and store.resolve() in (path, *path.parents), path
    assert settings.resolved_gpu_lock_path == store.resolve() / "jobs" / "gpu.lock"
    # the models, encoders, index and knowledge are the given real directories, untouched copies of the flags
    assert settings.resolved_models_dir == real["models"].resolve()
    assert settings.resolved_encoder_weights_dir == real["encoders"].resolve()
    assert settings.resolved_indexes_dir == real["indexes"].resolve()
    assert settings.resolved_knowledge_dir == real["knowledge"].resolve()
    assert settings.resolved_data_dir == real["raw"].resolve()
    assert settings.llm_num_thread == 8
    # a store path that escapes the temporary store is refused
    with pytest.raises(vr.IsolationError):
        vr.inprocess_settings(
            data_dir=real["raw"], store_dir=store, weights_dir=real["encoders"], jobs_dir=tmp_path / "elsewhere" / "jobs"
        )


def test_inprocess_settings_never_fall_back_to_cwd_relative_defaults(vr, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without --models-dir/--indexes-dir/--knowledge-dir every path is still absolute (no ``../../data`` default)."""
    monkeypatch.chdir(tmp_path)
    settings = vr.inprocess_settings(data_dir=Path("raw"), store_dir=tmp_path / "store", weights_dir=Path("enc"))
    for path in (
        settings.data_dir, settings.processed_dir, settings.jobs_dir, settings.models_dir, settings.encoder_weights_dir,
        settings.assistant_dir, settings.audit_db, settings.knowledge_dir, settings.indexes_dir,
    ):
        assert Path(path).is_absolute(), path
    assert settings.resolved_models_dir == (tmp_path / "store" / "models").resolve()  # the empty temporary models directory


SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "src" / "backend" / "scripts"


def _synthetic_slide(tmp_path: Path, *, base: int = 2048) -> tuple[Path, Path, str]:
    """A synthetic pyramidal TIFF, a synthetic manifest under ``tmp/src_processed``; returns raw dir, manifest dir, slide id."""
    from wsi_ai.inference.synthetic_fixture import write_synthetic_manifest

    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from make_synthetic_wsi import make_pyramidal_tiff
    finally:
        sys.path.remove(str(SCRIPTS_DIR))
    data_dir = tmp_path / "raw"
    data_dir.mkdir()
    slide = make_pyramidal_tiff(data_dir / "tiny.tif", base=base, num_levels=4)
    manifest = write_synthetic_manifest(slide_path=slide, data_dir=data_dir, processed_dir=tmp_path / "src_processed", output_size=128)
    return data_dir, tmp_path / "src_processed" / manifest.slide_id / manifest.extraction_id, manifest.slide_id


def test_tracer_real_app_serves_tiles_over_a_temp_store(vr, tmp_path: Path) -> None:
    """The thin end-to-end slice: the real app in process on a synthetic slide, every store in the temporary store."""
    from app.main import create_app
    from fastapi.testclient import TestClient

    data_dir, manifest_dir, slide_id = _synthetic_slide(tmp_path)
    store = tmp_path / "store"
    shutil.copytree(manifest_dir, store / "processed" / slide_id / manifest_dir.name)
    settings = vr.inprocess_settings(data_dir=data_dir, store_dir=store, weights_dir=tmp_path / "enc", ai_worker_enabled=False)
    with TestClient(create_app(settings)) as client:
        meta = client.get(f"/api/slides/{slide_id}").json()
        max_level = math.ceil(math.log2(max(meta["width"], meta["height"])))
        coords = vr.level_coords(meta["width"], meta["height"], max_level, max_level - 1)
        block = vr.sample_tiles(client, slide_id, max_level - 1, coords)
    assert block["n"] == len(coords) > 0 and block["failed_tiles"]["count"] == 0
    assert (store / "assistant" / "assistant.sqlite3").is_file()  # the lifespan migrated the temporary assistant store
    assert not (tmp_path / "assistant").exists()


# ------------------------------------------------------------------------------------------------ 17-36 Task 2: LLM loads
def _busy_log(client: StubTileClient) -> list[tuple[int, int, int, dict[str, str]]]:
    return [entry for entry in client.tile_log if entry[3]]


def test_viewer_llm_load_waits_for_generating_stage(vr) -> None:
    states = ("queued", "loading_model", "generating", "generating", "generating", "completed")
    client = StubTileClient(states=states)
    report = vr.run_load(client, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", language="en", poll_s=0.0)
    assert ("/api/inference/inf_x/insight", {"language": "en"}) in client.posts
    busy = _busy_log(client)
    assert busy, "the busy phase must have sampled tiles"
    assert {snapshot["insight"] for *_, snapshot in busy} == {"generating"}  # never during queued/loading_model, never after completed
    assert len(client.tile_log) - len(busy) == 4  # exactly the idle sample ran before the job existed
    assert client.cursor["insight"] == len(states) - 1  # polled until the job was terminal
    assert report["jobs"] == [{"kind": "llm_report", "status": "completed", "trigger_stage": "generating", "trigger_reached": True}]
    assert report["status"] == "ok" and report["tile_latency_busy"]["n"] == len(busy)


def test_viewer_llm_qa_load_posts_a_suggested_follow_up(vr) -> None:
    client = StubTileClient(states=("queued", "generating", "generating", "completed"))
    report = vr.run_load(client, "llm_qa", slide_id="slide_x", tiles=4, inference_id="inf_x", language="vi", poll_s=0.0)
    assert ("/api/inference/inf_x/followups", {"question": "What should be done next?", "language": "vi", "suggested_key": "what_next"}) in client.posts
    assert {snapshot["qa"] for *_, snapshot in _busy_log(client)} == {"generating"}
    assert report["jobs"][0]["kind"] == "llm_qa" and report["jobs"][0]["trigger_reached"] is True


def test_viewer_extraction_plus_llm_waits_for_both_stages(vr) -> None:
    client = StubTileClient(states={
        "job": ("queued", "feature_extraction", "feature_extraction", "feature_extraction", "completed"),
        "insight": ("queued", "loading_model", "generating", "generating", "generating", "completed"),
    })
    report = vr.run_load(
        client, "extraction+llm", slide_id="slide_x", tiles=4, inference_id="inf_x", extraction_id="ext_x", language="en", poll_s=0.0
    )
    assert ("/api/slides/slide_x/features/extract", {"extraction_id": "ext_x"}) in client.posts
    assert ("/api/inference/inf_x/insight", {"language": "en"}) in client.posts
    busy = _busy_log(client)
    assert busy and busy[0][3] == {"job": "feature_extraction", "insight": "generating"}  # sampling starts when both loads run
    assert client.cursor == {"job": 4, "insight": 5}  # both polled to a terminal state
    assert [job["kind"] for job in report["jobs"]] == ["feature_extraction", "llm_report"]
    assert all(job["trigger_reached"] for job in report["jobs"]) and report["status"] == "ok"


def test_viewer_load_that_never_generates_is_not_measured(vr) -> None:
    """A job that fails before the generating stage leaves an honest not_measured report, never a made-up busy phase."""
    client = StubTileClient(states=("queued", "retrieving", "failed"))
    report = vr.run_load(client, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0)
    assert report["status"] == "not_measured" and report["jobs"][0]["trigger_reached"] is False
    assert report["jobs"][0]["status"] == "failed" and report["tile_latency_busy"]["n"] == 0


def test_viewer_llm_trigger_stage_loading_model_samples_during_the_decode(vr) -> None:
    """The pipeline emits ``generating`` after the decode, so ``--trigger-stage loading_model`` starts the busy phase earlier."""
    states = ("queued", "loading_model", "loading_model", "loading_model", "generating", "completed")
    client = StubTileClient(states=states)
    report = vr.run_load(client, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0, llm_trigger="loading_model")
    busy = _busy_log(client)
    assert {snapshot["insight"] for *_, snapshot in busy} == {"loading_model", "generating"} and busy[0][3] == {"insight": "loading_model"}
    assert report["jobs"][0]["trigger_stage"] == "loading_model" and report["status"] == "ok"
    default = vr.build_parser().parse_args(["--data-dir", "d", "--manifest", "m", "--weights-dir", "w"])
    assert default.trigger_stage == "generating"


def test_tile_reuse_recorded(vr) -> None:
    states = ("queued", "generating") + ("generating",) * 40 + ("completed",)
    client = StubTileClient(states=states)
    report = vr.run_load(client, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0)
    seen: set[tuple[int, int, int]] = set()
    reused = 0
    busy_levels = set()
    for level, col, row, snapshot in client.tile_log:
        if (level, col, row) in seen:
            reused += 1
        seen.add((level, col, row))
        if snapshot:
            busy_levels.add(level)
    assert report["tile_reuse"] is True and report["tile_reuse_count"] == reused > 0
    assert busy_levels == {9, 8}  # the 1024 px slide: max level 10; the coordinates cycle through max-1 and max-2
    assert report["deep_zoom_level"] == 9 and report["failed_tiles"] == {"count": 0, "status_codes": {}}

    short = StubTileClient(states=("queued", "generating", "generating", "completed"))
    quiet = vr.run_load(short, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0)
    assert quiet["tile_reuse"] is False and quiet["tile_reuse_count"] == 0


def test_viewer_llm_load_counts_failed_tiles_in_the_report(vr) -> None:
    client = StubTileClient(states=("queued", "generating", "generating", "completed"), failing={(9, 0, 0): 500})
    report = vr.run_load(client, "llm_report", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0)
    assert report["failed_tiles"] == {"count": 1, "status_codes": {"500": 1}}
    assert report["tile_latency_idle"]["failed_tiles"]["count"] == 1


def test_llm_load_report_is_written_under_the_run_systems_dir(vr, tmp_path: Path) -> None:
    client = StubTileClient(states=("queued", "generating", "completed"))
    report = vr.run_load(client, "llm_qa", slide_id="slide_x", tiles=4, inference_id="inf_x", poll_s=0.0)
    path = vr.write_load_report(tmp_path / "systems", "llm_qa", report, honesty_level="SYNTHETIC-TESTED", llm_options={"num_thread": 8})
    assert path == tmp_path / "systems" / "tile_latency_llm_qa.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == "viewer-load/1.0" and data["load"] == "llm_qa" and data["llm_options"] == {"num_thread": 8}
    assert data["honesty_level"] == "SYNTHETIC-TESTED" and "slide_x" not in json.dumps(data) and "inf_x" not in json.dumps(data)
    assert {"tile_latency_idle", "tile_latency_busy", "failed_tiles", "tile_reuse", "tile_reuse_count", "jobs", "status"} <= set(data)


def test_llm_load_refuses_a_test_split_slide_and_a_stale_store(vr, tmp_path: Path) -> None:
    labels = tmp_path / "labels.csv"
    labels.write_text("slide_id,split\nslide_dev,train\nslide_held,test\n", encoding="utf-8")
    vr.check_slide_allowed("slide_dev", labels, cmu1=False)
    vr.check_slide_allowed("cmu_1", labels, cmu1=True)
    for refused, cmu1 in (("slide_held", False), ("slide_held", True), ("cmu_1", False)):
        with pytest.raises(vr.UsageProblem):
            vr.check_slide_allowed(refused, labels, cmu1=cmu1)
    with pytest.raises(vr.UsageProblem):
        vr.check_slide_allowed("slide_dev", None, cmu1=False)


class _AppCaptured(Exception):
    """Raised by the ``create_app`` stand-in: the Settings of a command line, captured without starting the app."""

    def __init__(self, settings: Any) -> None:
        super().__init__("captured")
        self.settings = settings


def _llm_world(tmp_path: Path) -> dict[str, Any]:
    """A manifest copy, an inference directory and a label CSV: the inputs of an LLM load command line (no app needed)."""
    slide_id = "slide_0123456789abcdef"
    manifest = tmp_path / "src" / slide_id / "ext_0123456789abcdef"
    manifest.mkdir(parents=True)
    (manifest / "patch_manifest.json").write_text("{}", encoding="utf-8")
    inference = tmp_path / "src" / slide_id / "inference" / "inf_0123456789abcdef"
    inference.mkdir(parents=True)
    (inference / "result.json").write_text("{}", encoding="utf-8")
    labels = tmp_path / "labels.csv"
    labels.write_text(f"slide_id,split\n{slide_id},train\nslide_held,test\n", encoding="utf-8")
    return {"slide_id": slide_id, "manifest": manifest, "inference": inference, "labels": labels}


def _llm_argv(tmp_path: Path, world: dict[str, Any], load: str, *extra: str) -> list[str]:
    return [
        "--data-dir", str(tmp_path / "raw"), "--manifest", str(world["manifest"]), "--weights-dir", str(tmp_path / "enc"),
        "--load", load, "--models-dir", str(tmp_path / "real_models"), "--inference-dir", str(world["inference"]),
        "--label-csv", str(world["labels"]), "--run", "run36", "--gpu-lock", str(tmp_path / "gpu.lock"), *extra,
    ]


@pytest.mark.parametrize("load", ["llm_report", "llm_qa", "extraction+llm"])
def test_llm_load_command_line_builds_absolute_temp_store_settings(vr, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, load: str) -> None:
    world = _llm_world(tmp_path)

    def capture(settings: Any):
        raise _AppCaptured(settings)

    monkeypatch.setattr(vr, "create_app", capture)
    with pytest.raises(_AppCaptured) as captured:
        vr.main(_llm_argv(tmp_path, world, load, "--llm-options", "num_thread=4"))
    settings = captured.value.settings
    store = (tmp_path / "run36" / "systems" / "p5_store" / load).resolve()
    for path in (settings.resolved_processed_dir, settings.resolved_jobs_dir, settings.resolved_assistant_dir, settings.resolved_audit_db):
        assert path.is_absolute() and store in (path, *path.parents)
    assert settings.resolved_models_dir == (tmp_path / "real_models").resolve() and settings.llm_num_thread == 4
    # the manifest and the inference directory were copied into the temporary processed directory, the originals untouched
    assert (store / "processed" / world["slide_id"] / "ext_0123456789abcdef" / "patch_manifest.json").is_file()
    assert (store / "processed" / world["slide_id"] / "inference" / "inf_0123456789abcdef" / "result.json").is_file()
    assert (world["inference"] / "result.json").is_file()


def test_llm_load_command_line_refusals_exit_2_before_anything_is_created(vr, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _llm_world(tmp_path)
    base = _llm_argv(tmp_path, world, "llm_report")
    # a test-split slide, a missing run, missing models dir, a bad option and an unknown option key
    held = tmp_path / "src2" / "slide_held" / "ext_0123456789abcdef"
    held.mkdir(parents=True)
    held_inference = tmp_path / "src2" / "slide_held" / "inference" / "inf_0123456789abcdef"
    held_inference.mkdir(parents=True)
    held_argv = [*base]
    held_argv[held_argv.index("--manifest") + 1] = str(held)
    held_argv[held_argv.index("--inference-dir") + 1] = str(held_inference)
    cases = [held_argv, [a for a in base if a != "--run" and a != "run36"], base + ["--llm-options", "num_thread=99"], base + ["--llm-options", "temperature=1"]]
    models = base.index("--models-dir")
    cases.append(base[:models] + base[models + 2:])
    for argv in cases:
        assert vr.main(argv) == 2
    assert "usage" in capsys.readouterr().out
    assert not (tmp_path / "run36").exists()  # nothing was created by any refused command line
    # an existing store of the same load is refused, never reused
    (tmp_path / "run36" / "systems" / "p5_store" / "llm_report").mkdir(parents=True)
    assert vr.main(base) == 2


FAKE_APP_SETTINGS = {
    "allow_synthetic_models": True, "allow_fake_llm": True, "allow_synthetic_corpus": True, "llm_provider": "fake",
    "retriever": "fixture", "assistant_query_embedder": "fake",
}
FIXTURE_TASK_ID = "tcga_nsclc_luad_lusc"


def _seed_fake_inference(tmp_path: Path, store: Path, models: Path):
    """Synthetic slide, manifest and synthetic inference inside ``store/processed`` (the app's processed directory)."""
    from wsi_ai.inference.synthetic_fixture import (
        write_synthetic_inference_for_manifest,
    )

    data_dir, manifest_dir, _ = _synthetic_slide(tmp_path)
    fixture = write_synthetic_inference_for_manifest(
        manifest_dir, processed_dir=store / "processed", models_dir=models, class_names=("LUAD", "LUSC"), task_id=FIXTURE_TASK_ID
    )
    return data_dir, fixture


def test_viewer_llm_loads_through_the_real_app_on_fake_components(vr, tmp_path: Path) -> None:
    """The real in-process app (Phase 14 test mode: FakeProvider, fixture retriever) over a synthetic slide and a temp store."""
    from app.main import create_app
    from fastapi.testclient import TestClient

    store, models = tmp_path / "store", tmp_path / "real_models"
    data_dir, fixture = _seed_fake_inference(tmp_path, store, models)
    settings = vr.inprocess_settings(
        data_dir=data_dir, store_dir=store, weights_dir=tmp_path / "enc", models_dir=models, llm_options={"num_thread": 2},
        **FAKE_APP_SETTINGS,
    )
    with TestClient(create_app(settings)) as client:
        for load in ("llm_report", "llm_qa"):
            report = vr.run_load(client, load, slide_id=fixture.slide_id, tiles=4, inference_id=fixture.inference_id, language="en", poll_s=0.02)
            assert report["status"] == "ok", report
            assert report["jobs"][0]["status"] == "completed" and report["jobs"][0]["trigger_reached"] is True
            assert report["failed_tiles"]["count"] == 0 and report["tile_latency_idle"]["n"] == 4
    assert (store / "assistant" / "assistant.sqlite3").is_file() and (store / "assistant" / "audit.sqlite3").is_file()
    assert not (tmp_path / "assistant").exists()


# ------------------------------------------------------------------------------------------------ 17-36 Task 3: P4 report end to end
@pytest.fixture(scope="module")
def e2e(_benchmarks_on_path):
    return importlib.import_module("report_e2e")


def _p4_world(tmp_path: Path) -> dict[str, Any]:
    """A synthetic dev slide with a synthetic inference in a SOURCE processed tree (the real one is never touched)."""
    from wsi_ai.inference.synthetic_fixture import (
        write_synthetic_inference_for_manifest,
    )

    data_dir, manifest_dir, slide_id = _synthetic_slide(tmp_path)
    src_processed, models = tmp_path / "src_processed", tmp_path / "real_models"
    fixture = write_synthetic_inference_for_manifest(
        manifest_dir, processed_dir=src_processed, models_dir=models, class_names=("LUAD", "LUSC"), task_id=FIXTURE_TASK_ID
    )
    labels = tmp_path / "labels.csv"
    labels.write_text(f"slide_id,split\n{slide_id},train\nslide_held,test\n", encoding="utf-8")
    return {
        "data_dir": data_dir, "processed": src_processed, "models": models, "slide_id": slide_id, "labels": labels,
        "inference_id": fixture.inference_id, "enc": tmp_path / "enc",
    }


def _p4_argv(tmp_path: Path, world: dict[str, Any], *extra: str) -> list[str]:
    return [
        "--run", "run36", "--slide-id", world["slide_id"], "--processed-dir", str(world["processed"]),
        "--data-dir", str(world["data_dir"]), "--weights-dir", str(world["enc"]), "--models-dir", str(world["models"]),
        "--label-csv", str(world["labels"]), "--gpu-lock", str(tmp_path / "gpu.lock"), "--nvidia-smi", "/nonexistent", *extra,
    ]


def test_report_e2e_store_layout_and_absolute_settings(e2e, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _p4_world(tmp_path)
    source = e2e.find_source(world["processed"], world["slide_id"])
    assert source.label == "LUAD" and source.inference_id == world["inference_id"]
    plans = e2e.plan_repeats([source], ["en", "vi"], 5)
    assert [plan.store_name for plan in plans] == [f"rep{i}" for i in range(1, 11)]
    assert [(plan.language, plan.repeat) for plan in plans[:6]] == [("en", i) for i in range(1, 6)] + [("vi", 1)]

    args = e2e.build_parser().parse_args(_p4_argv(tmp_path, world, "--indexes-dir", str(tmp_path / "idx"), "--knowledge-dir", str(tmp_path / "kn")))
    systems = tmp_path / "systems"
    store = e2e.prepare_store(systems, plans[0])
    assert store == systems.resolve() / "p4_store" / "rep1"
    copied = store / "processed" / world["slide_id"]
    assert (copied / source.extraction_id).is_dir() and (copied / "inference" / source.inference_id / "result.json").is_file()
    assert (world["processed"] / world["slide_id"] / "inference" / source.inference_id / "result.json").is_file()  # the source is untouched
    with pytest.raises(e2e.UsageProblem):
        e2e.prepare_store(systems, plans[0])  # a store is never reused: a reused store would answer from its cache
    other = e2e.prepare_store(systems, plans[1])
    assert other != store

    settings = e2e.repeat_settings(store, args)
    for path in (
        settings.resolved_processed_dir, settings.resolved_jobs_dir, settings.resolved_assistant_dir, settings.resolved_audit_db,
        settings.resolved_gpu_lock_path,
    ):
        assert path.is_absolute() and store in (path, *path.parents), path
    assert settings.resolved_gpu_lock_path == store / "jobs" / "gpu.lock"  # the workers' lease, not the production one
    assert settings.resolved_models_dir == world["models"].resolve() and settings.resolved_indexes_dir == (tmp_path / "idx").resolve()
    assert settings.resolved_knowledge_dir == (tmp_path / "kn").resolve() and settings.resolved_data_dir == world["data_dir"].resolve()
    assert settings.resolved_encoder_weights_dir == world["enc"].resolve()

    # the same Settings reach the application when the whole command line runs (captured without starting the app)
    def capture(captured_settings: Any):
        raise _AppCaptured(captured_settings)

    monkeypatch.setattr(e2e, "create_app", capture)
    with pytest.raises(_AppCaptured) as captured:
        e2e.main(_p4_argv(tmp_path, world, "--repeats", "1", "--languages", "vi"))
    run_store = (tmp_path / "run36" / "systems" / "p4_store" / "rep1").resolve()
    assert run_store in captured.value.settings.resolved_audit_db.parents and captured.value.settings.resolved_jobs_dir.is_absolute()
    assert captured.value.settings.resolved_gpu_lock_path == run_store / "jobs" / "gpu.lock"
    assert not (tmp_path / "assistant" / "assistant.sqlite3").exists() or tmp_path in (tmp_path / "assistant").parents


def test_report_e2e_refuses_a_test_split_slide_before_anything_is_created(e2e, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _p4_world(tmp_path)
    world["labels"].write_text(f"slide_id,split\n{world['slide_id']},test\n", encoding="utf-8")
    assert e2e.main(_p4_argv(tmp_path, world, "--repeats", "1")) == 2
    assert "usage" in capsys.readouterr().out
    assert not (tmp_path / "run36").exists()  # no systems directory, no store, no lease file
    (tmp_path / "second").mkdir()
    unlisted = _p4_world(tmp_path / "second")
    unlisted["labels"].write_text("slide_id,split\nsomebody_else,train\n", encoding="utf-8")
    assert e2e.main(_p4_argv(tmp_path / "second", unlisted, "--repeats", "1")) == 2  # not in the CSV and not CMU-1: refused too


def test_stage_tracker_and_tables_mark_unseen_stages_not_instrumented(e2e) -> None:
    ticks = iter([0.0, 0.0, 0.5, 1.0, 1.0, 2.5])
    tracker = e2e.StageTracker(clock=lambda: next(ticks))  # started = 0.0
    tracker.observe("queued", "queued")  # 0.0
    tracker.observe("retrieving", "running")  # 0.5
    tracker.observe("retrieving", "running")  # 1.0: same stage again, no new event
    tracker.observe("generating", "running")  # 1.0
    tracker.observe("persisting", "completed")  # 2.5: terminal
    assert tracker.durations_ms() == {"queued": 500.0, "retrieving": 500.0, "generating": 1500.0, "persisting": 0.0}
    assert tracker.total_ms == 2500.0
    table = e2e.stage_table(tracker.durations_ms(), e2e.INSIGHT_STAGES)
    assert table["queued"] == 500.0 and table["loading_model"] == "not instrumented" and table["validating"] == "not instrumented"
    assert list(table)[: len(e2e.INSIGHT_STAGES)] == list(e2e.INSIGHT_STAGES)
    block = e2e.numeric_block({"hydrate": 1.5, "embed": True, "search": "x"}, e2e.EVIDENCE_TIMING_KEYS)
    assert block["hydrate"] == 1.5 and block["embed"] == "not instrumented" and block["search"] == "not instrumented"
    assert set(e2e.numeric_block(None, e2e.AUDIT_LATENCY_KEYS).values()) == {"not instrumented"}


def test_report_e2e_stage_timings_with_not_instrumented(e2e, tmp_path: Path) -> None:
    """One repeat through the real in-process app on fake components: insight and report stage timings, gaps listed."""
    world = _p4_world(tmp_path)
    code = e2e.main(_p4_argv(tmp_path, world, "--repeats", "1", "--languages", "en", "--poll-s", "0.05"), overrides=FAKE_APP_SETTINGS)
    assert code == 0
    systems = tmp_path / "run36" / "systems"
    data = json.loads((systems / "report_e2e.json").read_text(encoding="utf-8"))
    assert data["schema"] == "report-e2e/1.0" and set(data["scenarios"]) == {"p4"}
    record = data["scenarios"]["p4"]
    import resource_sampler as rs

    rs.validate_systems_record(record)
    assert record["scenario"] == "p4" and record["honesty_level"] == "SYNTHETIC-TESTED" and record["summary"]["n"] == 1
    assert record["options"]["stage_sources"] == ["job_poll", "audit_latency_json", "evidence_pack_timings_ms", "render_json"]
    (row,) = record["repeats"]
    assert row["status"] == "completed" and row["label"] == "LUAD" and row["language"] == "en" and row["store"] == "rep1"
    assert row["e2e_ms"] > 0 and row["insight_ms"] > 0 and row["report_ms"] > 0
    assert list(row["insight_stage_ms"])[:7] == list(e2e.INSIGHT_STAGES) and list(row["report_stage_ms"])[:6] == list(e2e.REPORT_STAGES)
    assert set(row["audit_latency_ms"]) == set(e2e.AUDIT_LATENCY_KEYS) and set(row["evidence_timings_ms"]) == set(e2e.EVIDENCE_TIMING_KEYS)
    assert isinstance(row["render_ms"]["render_ms"], float) and row["render_ms"]["render_ms"] > 0  # render.json of the real PDF job
    missing = set(row["not_instrumented"])
    for section in ("insight_stage_ms", "audit_latency_ms", "evidence_timings_ms", "report_stage_ms", "render_ms"):
        for name, value in row[section].items():
            assert (value == "not instrumented") == (f"{section}.{name}" in missing), (section, name)
            assert value == "not instrumented" or isinstance(value, float)
    assert missing, "a 0.05 s poll cannot see every stage of a fake job: the unseen ones must be listed, never invented"
    # the store is retained: the copied extraction, the temporary assistant and audit databases and the published PDF
    store = systems / "p4_store" / "rep1"
    assert (store / "assistant" / "assistant.sqlite3").is_file() and (store / "assistant" / "audit.sqlite3").is_file()
    assert list((store / "processed" / world["slide_id"] / "reports").glob("*/report.pdf"))
    assert (systems / "resource_trace_p4.csv").is_file()
    assert world["slide_id"] not in json.dumps(data) and world["inference_id"] not in json.dumps(data)
    assert not (tmp_path / "assistant").exists()


# ------------------------------------------------------------------------------------------------ 17-37 Task 1: P6 GPU arbitration
# Every test injects its sub-scenario runners, its runner SIGTERM and its unload: nothing here signals a real process, unloads a
# real model, contacts an Ollama or takes the production lease (every command line passes --gpu-lock under tmp_path and a fake
# /proc root). The records are SYNTHETIC-TESTED plumbing checks.
GIB_KIB = 1024 * 1024


@pytest.fixture(scope="module")
def ga(_benchmarks_on_path):
    return importlib.import_module("gpu_arbitration")


def _meminfo_text(*, available_gib: float, swap_free_gib: float) -> str:
    return (
        f"MemTotal:       16384000 kB\nMemFree:         1024000 kB\nMemAvailable:    {int(available_gib * GIB_KIB)} kB\n"
        f"SwapTotal:       4194304 kB\nSwapFree:        {int(swap_free_gib * GIB_KIB)} kB\n"
    )


def _ga_argv(tmp_path: Path, fake_proc: Path, policy: str, *extra: str) -> list[str]:
    return [
        "--policy", policy, "--systems-dir", str(tmp_path / "systems"), "--gpu-lock", str(tmp_path / "gpu.lock"),
        "--proc-root", str(fake_proc), "--nvidia-smi", str(tmp_path / "no-such-nvidia-smi"), "--interval-ms", "20", *extra,
    ]


def _ga_file(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "systems" / "gpu_arbitration.json").read_text(encoding="utf-8"))


def _ga_record(tmp_path: Path, name: str) -> dict[str, Any]:
    return _ga_file(tmp_path)["scenarios"][name]


class _Spy:
    """Counts calls; the stand-in for the runner SIGTERM, the unload and a job cancel."""

    def __init__(self, result: Any = "done") -> None:
        self.calls = 0
        self.result = result

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        return self.result


def _never_runs(ctx: Any) -> dict[str, Any]:  # a runner that must not be reached
    raise AssertionError("a policy that is not approved must not run a sub-scenario")


def _quick_runner(ctx: Any) -> dict[str, Any]:
    return {"outcome": "completed", "wait_ms": 120.0 + ctx.repeat, "unload_ms": 40.0, "oom_events": 0, "patches_per_s": 55.5,
            "llm_tok_per_s": 12.25, "tile_p95_ms": 18.0}


def _hooks(ga, runners: dict[str, Any], **extra: Any):
    return ga.Hooks(runners=runners, honesty_level="SYNTHETIC-TESTED", **extra)


def test_cpu_llm_policy_requires_flag_approval_and_ram_preconditions(ga, fake_proc: Path, tmp_path: Path, capsys) -> None:
    """P6 (b): no flag is 'not run (risk)'; the flag without a reference exits 2; flag and reference on 6 GiB are 'insufficient RAM'."""
    hooks = _hooks(ga, {"cpu_llm_beside_extraction": _never_runs}, terminate_runner=_Spy(), unload=_Spy())
    assert ga.main(_ga_argv(tmp_path, fake_proc, "llm_cpu_only"), hooks=hooks) == 0
    record = _ga_record(tmp_path, "p6b_llm_cpu_only")
    assert record["status"] == "not_run" and record["reason"] == "not run (risk)" and record["summary"]["n"] == 0
    assert record["options"]["policy"] == "llm_cpu_only" and record["repeats"] == []
    # a reference without the flag is still a refusal to run
    assert ga.main(_ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--user-approval-ref", "user action 12"), hooks=hooks) == 0
    assert _ga_record(tmp_path, "p6b_llm_cpu_only")["reason"] == "not run (risk)"
    capsys.readouterr()
    # the flag alone, or with an empty or blank reference, is a usage error (exit 2) and nothing is written for it
    for ref in ((), ("--user-approval-ref", ""), ("--user-approval-ref", "   ")):
        assert ga.main(_ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-cpu-llm", *ref), hooks=hooks) == 2
    assert "user-approval-ref" in capsys.readouterr().out
    # a reference that carries a path or a URL is refused too (it would be refused by the privacy scan of the record)
    for ref in ("/home/someone/approval.txt", "https://example.org/approval"):
        assert ga.main(_ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-cpu-llm", "--user-approval-ref", ref), hooks=hooks) == 2
    # flag and reference with MemAvailable 6 GiB: insufficient RAM, no sub-scenario runs
    (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=6.0, swap_free_gib=3.0), encoding="ascii")
    argv = _ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-cpu-llm", "--user-approval-ref", "user action 12")
    assert ga.main(argv, hooks=hooks) == 0
    record = _ga_record(tmp_path, "p6b_llm_cpu_only")
    assert record["status"] == "not_run" and record["reason"] == "not run (insufficient RAM)"
    # SwapFree below 1.5 GiB with plenty of RAM is insufficient as well (both must hold)
    (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=9.0, swap_free_gib=1.0), encoding="ascii")
    assert ga.main(argv, hooks=hooks) == 0
    assert _ga_record(tmp_path, "p6b_llm_cpu_only")["reason"] == "not run (insufficient RAM)"
    # a flag that belongs to another policy is refused, never silently ignored
    assert ga.main(_ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-no-arbitration"), hooks=hooks) == 2
    assert not (tmp_path / "gpu.lock").exists(), "a not-run policy never takes the lease"


def test_cpu_llm_policy_runs_with_flag_ref_and_enough_ram(ga, fake_proc: Path, tmp_path: Path) -> None:
    """With the flag, the reference and 9 GiB / 3 GiB the sub-scenario runs once and the approval is recorded in the options."""
    seen: list[Any] = []

    def runner(ctx: Any) -> dict[str, Any]:
        seen.append((ctx.sub_scenario, ctx.repeat))
        return {"outcome": "completed", "llm_tok_per_s": 3.5, "patches_per_s": 40.0, "oom_events": 0, "tile_p95_ms": 22.0}

    argv = _ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-cpu-llm", "--user-approval-ref", "user action 12 approval")
    assert ga.main(argv, hooks=_hooks(ga, {"cpu_llm_beside_extraction": runner}, terminate_runner=_Spy(), unload=_Spy())) == 0
    assert seen == [("cpu_llm_beside_extraction", 1)]
    record = _ga_record(tmp_path, "p6b_llm_cpu_only")
    assert record["options"]["approval_ref"] == "user action 12 approval" and record["options"]["unsafe_flag"] == "--unsafe-cpu-llm"
    assert record["summary"]["n"] == 1 and record["guard"]["tripped"] is False and record["guard"]["samples_checked"] >= 1
    assert (tmp_path / "systems" / "resource_trace_p6b.csv").is_file()


def test_unsafe_policy_requires_flag(ga, fake_proc: Path, tmp_path: Path, capsys) -> None:
    """P6 (c): --policy none without --unsafe-no-arbitration and a reference is 'not run (risk)'; the flag alone exits 2."""
    hooks = _hooks(ga, {"encoder_without_lease": _never_runs})
    assert ga.main(_ga_argv(tmp_path, fake_proc, "none"), hooks=hooks) == 0
    record = _ga_record(tmp_path, "p6c_none")
    assert record["status"] == "not_run" and record["reason"] == "not run (risk)" and record["options"]["policy"] == "none"
    assert ga.main(_ga_argv(tmp_path, fake_proc, "none", "--user-approval-ref", "user action 8"), hooks=hooks) == 0
    assert _ga_record(tmp_path, "p6c_none")["reason"] == "not run (risk)"
    capsys.readouterr()
    assert ga.main(_ga_argv(tmp_path, fake_proc, "none", "--unsafe-no-arbitration"), hooks=hooks) == 2
    assert "user-approval-ref" in capsys.readouterr().out
    assert ga.main(_ga_argv(tmp_path, fake_proc, "none", "--unsafe-cpu-llm", "--user-approval-ref", "x"), hooks=hooks) == 2
    assert not (tmp_path / "gpu.lock").exists()
    # flag plus reference runs the one sub-scenario
    ran: list[str] = []

    def runner(ctx: Any) -> dict[str, Any]:
        ran.append(ctx.sub_scenario)
        return {"outcome": "completed", "encoder_load_ms": 900.0, "oom_events": 1}

    argv = _ga_argv(tmp_path, fake_proc, "none", "--unsafe-no-arbitration", "--user-approval-ref", "user action 8 approval")
    assert ga.main(argv, hooks=_hooks(ga, {"encoder_without_lease": runner})) == 0
    assert ran == ["encoder_without_lease"]
    record = _ga_record(tmp_path, "p6c_none")
    assert record["summary"]["n"] == 1 and record["options"]["approval_ref"] == "user action 8 approval"
    assert "status" not in record or record["status"] != "not_run"


def test_arbitration_guard_aborts_on_absolute_thresholds(ga, rs, fake_proc: Path, tmp_path: Path) -> None:
    """MemAvailable 1.4 GiB mid-run: SIGTERM to the runner pid, the unload and the job cancel once each; 'aborted (memory)'."""
    sigterm, unload, cancel = _Spy({"result": "sent"}), _Spy({"reachable": True}), _Spy("cancelled")
    calls: list[str] = []

    def runner(ctx: Any) -> dict[str, Any]:
        ctx.registry.register(lambda: (calls.append("cancel"), cancel())[1])
        # the host runs out of memory while the extraction job and the CPU LLM are running
        (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=1.4, swap_free_gib=3.0), encoding="ascii")
        assert ctx.abort_event.wait(timeout=10.0), "the 200 ms guard must have tripped"
        return {"outcome": "completed", "llm_tok_per_s": 2.0}

    argv = _ga_argv(tmp_path, fake_proc, "llm_cpu_only", "--unsafe-cpu-llm", "--user-approval-ref", "user action 12 approval",
                    "--abort-grace-s", "5")
    code = ga.main(argv, hooks=_hooks(ga, {"cpu_llm_beside_extraction": runner}, terminate_runner=sigterm, unload=unload))
    assert code == 1
    assert (sigterm.calls, unload.calls, cancel.calls) == (1, 1, 1), "each emergency step runs exactly once"
    record = _ga_record(tmp_path, "p6b_llm_cpu_only")
    rs.validate_systems_record(record)
    assert record["status"] == "aborted" and record["reason"] == "aborted (memory)" and record["summary"]["n"] == 0
    (row,) = record["repeats"]
    assert row["status"] == "aborted" and row["outcome"] == "aborted (memory)"
    assert set(record["abort_actions"]) == {"sigterm_runner", "unload", "cancel_job"} and "MemAvailable" in record["abort_reason"]
    assert record["guard"]["tripped"] is True and record["guard"]["mem_available_floor_mib"] == 1536.0
    trace = (tmp_path / "systems" / "resource_trace_p6b.csv").read_text(encoding="utf-8").splitlines()
    assert trace[0].split(",") == D44_COLUMNS and len(trace) >= 3, "the aborted run keeps its trace"
    assert float(trace[-1].split(",")[3]) < 1536.0


def test_arbitration_guard_thresholds_are_absolute(ga) -> None:
    """The floors are 1.5 GiB MemAvailable and 256 MiB SwapFree; a large relative drop above them never trips (D-47)."""
    spies = (_Spy(), _Spy(), _Spy())
    guard = ga.ArbitrationGuard(terminate_runner=spies[0], unload=spies[1], cancel=spies[2])

    def row(available: float | None, swap: float | None) -> dict[str, Any]:
        return {"mem_available_mib": available, "swap_free_mib": swap}

    assert guard(row(9216.0, 3072.0)) is None
    assert guard(row(1537.0, 3072.0)) is None  # MemAvailable just above the floor
    assert guard(row(6000.0, 257.0)) is None  # swap fell from 3 GiB to 257 MiB: a relative rule would fire, the absolute one must not
    assert guard(row(None, None)) is None and guard.samples_unreadable == 1 and guard.samples_checked == 3
    assert [spy.calls for spy in spies] == [0, 0, 0]
    assert "SwapFree 255" in guard(row(6000.0, 255.0))  # SwapFree below 256 MiB
    assert "MemAvailable 1535" in (guard(row(1535.0, 3072.0)) or "")  # a later reading still reports, but the steps ran once
    assert [spy.calls for spy in spies] == [1, 1, 1]


def test_arbitration_guard_isolates_a_failing_step(ga) -> None:
    """A step that raises does not skip the next one (the unload and the cancel still run after a failed SIGTERM)."""

    def failing() -> None:
        raise PermissionError("not our process")

    unload, cancel = _Spy(), _Spy()
    guard = ga.ArbitrationGuard(terminate_runner=failing, unload=unload, cancel=cancel)
    assert guard({"mem_available_mib": 100.0, "swap_free_mib": 3000.0})
    assert guard.actions["sigterm_runner"] == "error:PermissionError" and (unload.calls, cancel.calls) == (1, 1)


def test_runner_pid_is_the_child_of_ollama_serve_only(ga, fake_proc: Path) -> None:
    """T-17-37-04: only the direct child of 'ollama serve' is signalled, never its descendants, the server or a worker."""
    assert ga.find_runner_pids(fake_proc) == [200]  # 400 is a child of the runner, 100 is the server, 300 an unrelated worker
    sent: list[tuple[int, int]] = []
    report = ga.sigterm_runner(fake_proc, sender=lambda pid, sig: sent.append((pid, sig)))
    import signal

    assert sent == [(200, signal.SIGTERM)] and report == {"result": "sent", "signalled": 1, "errors": 0}
    # no ollama serve process: nothing is signalled
    bare = fake_proc.parent / "bare_proc"
    bare.mkdir()
    _write_proc(bare, 300, comm="python", ppid=1, argv=["python", "bench.py"], rss_kib=1_000)
    assert ga.find_runner_pids(bare) == [] and ga.sigterm_runner(bare, sender=_Spy())["result"] == "no_runner"

    def refuse(pid: int, sig: int) -> None:
        raise PermissionError

    assert ga.sigterm_runner(fake_proc, sender=refuse)["result"] == "error"


def test_arbitration_timeout_counts_hang_as_failure(ga, rs, fake_proc: Path, tmp_path: Path) -> None:
    """A sub-scenario that exceeds the test timeout of 1 s is a failure with the outcome 'hang'; the others still run."""
    import threading

    release = threading.Event()

    def hanging(ctx: Any) -> dict[str, Any]:
        release.wait(timeout=30.0)  # a hang that ignores the cooperative cancel
        return {"outcome": "completed"}

    runners = {"insight_then_extraction": hanging, "extraction_then_insight": _quick_runner, "prepare_features_yield": _quick_runner}
    started = time.monotonic()
    try:
        code = ga.main(_ga_argv(tmp_path, fake_proc, "lease_unload", "--timeout-s", "1", "--repeats", "1", "--abort-grace-s", "0.2"),
                       hooks=_hooks(ga, runners))
        elapsed = time.monotonic() - started
    finally:
        release.set()
    assert code == 1 and elapsed < 10.0, "a hang must not stall the run for the full 20 minutes"
    record = _ga_record(tmp_path, "p6a_lease_unload")
    rs.validate_systems_record(record)
    hang = next(row for row in record["repeats"] if row["sub_scenario"] == "insight_then_extraction")
    assert hang["status"] == "failed" and hang["outcome"] == "hang" and hang["error_codes"] == ["scenario_timeout"]
    assert hang["timeout_s"] == 1.0
    assert record["failed_repeats"] == 1 and record["outcomes"] == {"completed": 2, "hang": 1}
    done = [row for row in record["repeats"] if row["status"] == "completed"]
    assert {row["sub_scenario"] for row in done} == {"extraction_then_insight", "prepare_features_yield"}
    assert record["summary"]["n"] == 2, "a hung repeat is a failure, never a measurement"


def test_timeout_default_is_twenty_minutes(ga) -> None:
    args = ga.build_parser().parse_args(["--policy", "none", "--run", "r1"])
    assert args.timeout_s == 1200.0 and ga.DEFAULT_TIMEOUT_S == 20 * 60


def test_gpu_contention_is_an_outcome_not_a_crash(ga, fake_proc: Path, tmp_path: Path) -> None:
    """A runner that raises GpuBusyError, and one that raises anything else, become failed rows with an error code."""
    from wsi_ai.runtime.gpu_lease import GpuBusyError

    def busy(ctx: Any) -> dict[str, Any]:
        raise GpuBusyError("held", reason="lease_held")

    def broken(ctx: Any) -> dict[str, Any]:
        raise ValueError("boom with a /secret/path in its message")

    runners = {"insight_then_extraction": busy, "extraction_then_insight": broken, "prepare_features_yield": _quick_runner}
    assert ga.main(_ga_argv(tmp_path, fake_proc, "lease_unload", "--repeats", "1"), hooks=_hooks(ga, runners)) == 1
    record = _ga_record(tmp_path, "p6a_lease_unload")
    rows = {row["sub_scenario"]: row for row in record["repeats"]}
    assert rows["insight_then_extraction"]["outcome"] == "gpu_busy" and rows["insight_then_extraction"]["error_codes"] == ["gpu_busy"]
    assert rows["extraction_then_insight"]["outcome"] == "failed" and rows["extraction_then_insight"]["error_codes"] == ["internal_error"]
    assert "secret" not in json.dumps(record), "an exception message never reaches the record"
    assert record["failed_repeats"] == 2 and record["summary"]["n"] == 1


def test_lease_unload_is_one_p6a_record_with_per_sub_scenario_metrics(ga, rs, fake_proc: Path, tmp_path: Path) -> None:
    """The three lease_unload sub-scenarios share ONE record: tagged repeat rows and <sub_scenario>.<metric> blocks (17-39 reader)."""
    runners = dict.fromkeys(ga.SUB_SCENARIOS["lease_unload"], _quick_runner)
    assert ga.main(_ga_argv(tmp_path, fake_proc, "lease_unload"), hooks=_hooks(ga, runners)) == 0
    data = _ga_file(tmp_path)
    assert data["schema"] == "gpu-arbitration/1.0" and list(data["scenarios"]) == ["p6a_lease_unload"]
    record = data["scenarios"]["p6a_lease_unload"]
    rs.validate_systems_record(record)
    assert D44_RECORD_KEYS <= set(record) and record["honesty_level"] == "SYNTHETIC-TESTED" and record["options"]["policy"] == "lease_unload"
    assert len(record["repeats"]) == 9, "3 sub-scenarios x 3 repeats (D-47)"
    assert [(row["sub_scenario"], row["repeat"]) for row in record["repeats"]] == [
        (sub, index) for sub in ga.SUB_SCENARIOS["lease_unload"] for index in (1, 2, 3)
    ]
    assert all(row["outcome"] == "completed" and row["error_codes"] == [] for row in record["repeats"])
    by_metric = record["summary"]["by_metric"]
    for sub in ga.SUB_SCENARIOS["lease_unload"]:
        for metric in ("wait_ms", "unload_ms", "oom_events", "patches_per_s", "llm_tok_per_s", "tile_p95_ms"):
            block = by_metric[f"{sub}.{metric}"]
            assert block["n"] == 3 and block["unit"] and block["p50"] is not None
    assert by_metric["insight_then_extraction.wait_ms"]["p50"] == 122.0 and by_metric["insight_then_extraction.patches_per_s"]["unit"] == "patches/s"
    assert record["summary"]["metric"] == "wait_ms" and record["summary"]["n"] == 9
    assert (tmp_path / "systems" / "resource_trace_p6a.csv").is_file()
    # a second policy merges into the same file without touching the first record
    assert ga.main(_ga_argv(tmp_path, fake_proc, "none"), hooks=_hooks(ga, {"encoder_without_lease": _never_runs})) == 0
    assert set(_ga_file(tmp_path)["scenarios"]) == {"p6a_lease_unload", "p6c_none"}


def test_busy_production_style_lease_is_exit_4_not_a_crash(ga, fake_proc: Path, tmp_path: Path) -> None:
    """The eval_systems lease held by another process: exit 4 (gpu_busy), nothing measured, no crash."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    holder = GpuLease(tmp_path / "gpu.lock", holder_kind="cli", holder_id="test_holder", purpose="eval_systems")
    holder.acquire(timeout_s=0.0)
    try:
        runners = dict.fromkeys(ga.SUB_SCENARIOS["lease_unload"], _never_runs)
        assert ga.main(_ga_argv(tmp_path, fake_proc, "lease_unload"), hooks=_hooks(ga, runners)) == 4
    finally:
        holder.release()


def test_arbitration_refuses_unsafe_output_and_options(ga, fake_proc: Path, tmp_path: Path, capsys) -> None:
    """Usage problems exit 2 before anything runs: a relative or committed output directory, a bad repeat count or timeout."""
    runners = dict.fromkeys(ga.SUB_SCENARIOS["lease_unload"], _never_runs)
    benchmarks = Path(__file__).resolve().parents[1] / "benchmarks"
    for bad in (
        ["--systems-dir", "relative/out"],
        ["--systems-dir", str(benchmarks / "systems")],
    ):
        argv = ["--policy", "lease_unload", *bad, "--gpu-lock", str(tmp_path / "gpu.lock"), "--proc-root", str(fake_proc)]
        assert ga.main(argv, hooks=_hooks(ga, runners)) == 2
    base = _ga_argv(tmp_path, fake_proc, "lease_unload")
    assert ga.main([*base, "--repeats", "0"], hooks=_hooks(ga, runners)) == 2
    assert ga.main([*base, "--timeout-s", "0"], hooks=_hooks(ga, runners)) == 2
    assert ga.main(base, hooks=ga.Hooks()) == 2, "a real run without slides and data directories is a usage error"
    assert "usage" in capsys.readouterr().out and not (tmp_path / "gpu.lock").exists()


def test_gpu_arbitration_help_lists_the_unsafe_flags() -> None:
    import subprocess

    script = BENCHMARKS / "gpu_arbitration.py"
    completed = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=120, check=False)
    assert completed.returncode == 0
    for flag in ("--unsafe-cpu-llm", "--unsafe-no-arbitration", "--user-approval-ref", "--timeout-s", "--policy", "--run"):
        assert flag in completed.stdout


# ------------------------------------------------------------------------------------------------ 17-37 Task 2: P7 evaluator throughput
# The NLI part runs on StubNliScorer (the pinned mDeBERTa is never loaded here) and the Selene part talks to FakeSeleneServer, a
# loopback test double of src/ai/tests/fake_selene.py: no live Ollama is contacted (every command line passes its URL). The files
# are SYNTHETIC-TESTED plumbing checks and say nothing about speed.
SELENE_REPLY = "**Reasoning:** the answer addresses the question.\n**Result:** 4"


@pytest.fixture(scope="module")
def et(_benchmarks_on_path):
    return importlib.import_module("evaluator_throughput")


def _et_argv(tmp_path: Path, host: str, *extra: str) -> list[str]:
    return [
        "--dry-run-fake", "--systems-dir", str(tmp_path / "systems"), "--ollama-host", host,
        "--gpu-lock", str(tmp_path / "gpu.lock"), "--pairs", "16", "--selene-items", "4", *extra,
    ]


def _et_file(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "systems" / "evaluator_throughput.json").read_text(encoding="utf-8"))


def test_evaluator_throughput_dry_run(et, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """StubNliScorer and the fake Selene server: nli.pairs_per_s, nli.peak_rss_mib, selene.items_per_s and SYNTHETIC-TESTED."""
    from fake_selene import FakeSeleneServer, SeleneScript

    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")  # restored by monkeypatch: the script forces the CPU-only evaluator env
    script = SeleneScript(replies=[SELENE_REPLY] * 20)
    with FakeSeleneServer(script) as server:
        assert et.main(_et_argv(tmp_path, server.url)) == 0
    data = _et_file(tmp_path)
    assert data["honesty_level"] == "SYNTHETIC-TESTED" and "scenarios" not in data
    assert data["nli"]["pairs_per_s"] > 0 and data["nli"]["peak_rss_mib"] > 0 and data["nli"]["pairs"] == 16
    assert data["nli"]["device"] == "cpu" and data["nli"]["evaluator"]["stub"] is True
    assert data["selene"]["items_per_s"] > 0 and data["selene"]["items"] == 4 and data["selene"]["parse_failures"] == 0
    assert {"commit", "measured_at", "schema"} <= set(data) and data["schema"] == "evaluator-throughput/1.0"
    import os

    assert os.environ["CUDA_VISIBLE_DEVICES"] == "", "the NLI part runs CPU-only"
    # the judge was verified (the digest check reads /api/tags) before the first timed call; one warm-up call plus the 4 items
    paths_seen = script.paths()
    assert paths_seen.index("/api/tags") < paths_seen.index("/api/chat") and len(script.chat_bodies()) == 5
    assert "/home" not in json.dumps(data) and "http" not in json.dumps(data)


def test_evaluator_throughput_holds_the_eval_systems_lease(et, tmp_path: Path) -> None:
    """Both parts run under the eval_systems lease; it is released at the end."""
    from fake_selene import FakeSeleneServer, SeleneScript
    from wsi_ai.evaluation.nli import StubNliScorer
    from wsi_ai.runtime.gpu_lease import read_holder

    holders: list[str | None] = []

    class Probe(StubNliScorer):
        def score(self, pairs):  # type: ignore[no-untyped-def]
            holder = read_holder(tmp_path / "gpu.lock")
            holders.append(holder.purpose if holder else None)
            return super().score(pairs)

    with FakeSeleneServer(SeleneScript(replies=[SELENE_REPLY] * 20)) as server:
        assert et.main(_et_argv(tmp_path, server.url), scorer=Probe()) == 0
    assert holders and set(holders) == {"eval_systems"}
    assert read_holder(tmp_path / "gpu.lock") is None


def test_evaluator_throughput_refusals_exit_2(et, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A dry run needs its own host (never the default Ollama) and its own directory; a real run needs --run."""
    base = ["--dry-run-fake", "--systems-dir", str(tmp_path / "systems"), "--gpu-lock", str(tmp_path / "gpu.lock")]
    host = "http://127.0.0.1:9"  # never contacted: every case is refused before any call
    assert et.main(base) == 2, "a dry run without --ollama-host would reach the default (live) Ollama"
    assert et.main([*base, "--ollama-host", host, "--run", "somerun"]) == 2
    assert et.main(["--systems-dir", str(tmp_path / "systems"), "--ollama-host", host]) == 2, "a real run needs --run"
    assert et.main(["--gpu-lock", str(tmp_path / "gpu.lock")]) == 2
    assert et.main([*base, "--ollama-host", host, "--pairs", "0"]) == 2
    assert et.main([*base, "--ollama-host", host, "--selene-items", "0"]) == 2
    relative = ["--dry-run-fake", "--systems-dir", "relative/out", "--ollama-host", host, "--gpu-lock", str(tmp_path / "gpu.lock")]
    assert et.main(relative) == 2
    committed = ["--dry-run-fake", "--systems-dir", str(BENCHMARKS / "systems"), "--ollama-host", host, "--gpu-lock", str(tmp_path / "gpu.lock")]
    assert et.main(committed) == 2
    assert et.main([*base, "--ollama-host", "http://example.org:11434"]) == 2, "a non-loopback Ollama host is refused"
    assert "usage" in capsys.readouterr().out
    assert not (tmp_path / "systems").exists() and not (tmp_path / "gpu.lock").exists()


def test_evaluator_throughput_missing_selene_is_recorded_not_invented(et, tmp_path: Path) -> None:
    """A Selene tag that is not installed: the NLI part is still measured, the Selene part says why it is missing."""
    from fake_selene import FakeSeleneServer, SeleneScript

    with FakeSeleneServer(SeleneScript(replies=[], installed=False)) as server:
        assert et.main(_et_argv(tmp_path, server.url)) == 1
    data = _et_file(tmp_path)
    assert data["nli"]["pairs_per_s"] > 0
    assert data["selene"] == {"status": "not_run", "reason": "evaluator_missing"}


def test_p6_and_p7_files_are_read_by_systems_summary(ga, et, rs, fake_proc: Path, tmp_path: Path) -> None:
    """17-39 consumer contract: the files these scripts write give P6 parts a, b, c and P7, with no SummaryError."""
    import systems_summary as ss
    from fake_selene import FakeSeleneServer, SeleneScript

    run_id = "20261026-1000_rag_0a1b2c3d"
    run_dir = tmp_path / run_id
    systems = run_dir / "systems"
    gpu = ["--policy"]

    def argv(policy: str, *extra: str) -> list[str]:
        return [*gpu, policy, "--systems-dir", str(systems), "--gpu-lock", str(tmp_path / "gpu.lock"), "--proc-root", str(fake_proc),
                "--nvidia-smi", str(tmp_path / "no-nvidia-smi"), "--interval-ms", "20", *extra]

    runners = dict.fromkeys(ga.SUB_SCENARIOS["lease_unload"], _quick_runner)
    assert ga.main(argv("lease_unload"), hooks=_hooks(ga, runners)) == 0  # P6 (a) measured: ONE record, three sub-scenarios
    assert ga.main(argv("llm_cpu_only"), hooks=_hooks(ga, {"cpu_llm_beside_extraction": _never_runs})) == 0  # (b) not run (risk)
    assert ga.main(argv("none"), hooks=_hooks(ga, {"encoder_without_lease": _never_runs})) == 0  # (c) not run (risk)
    with FakeSeleneServer(SeleneScript(replies=[SELENE_REPLY] * 20)) as server:
        p7_argv = ["--dry-run-fake", "--systems-dir", str(systems), "--ollama-host", server.url, "--gpu-lock", str(tmp_path / "gpu.lock"),
                   "--pairs", "16", "--selene-items", "4"]
        assert et.main(p7_argv) == 0
    assert (systems / "evaluator_throughput.json").is_file() and (systems / "gpu_arbitration.json").is_file()

    found, used, skipped = ss._collect(systems, run_id)
    assert set(found["P6"]) == {"a", "b", "c"} and "P7" in found
    assert {"gpu_arbitration", "evaluator_throughput"} <= set(used) and not {"gpu_arbitration", "evaluator_throughput"} & set(skipped)
    assert found["P6"]["a"]["status"] == "measured" and found["P6"]["a"]["metric"] == "wait_ms"
    assert found["P6"]["a"]["by_metric"]["prepare_features_yield.patches_per_s"]["unit"] == "patches/s"
    assert found["P6"]["b"]["status"] == found["P6"]["c"]["status"] == "not run"
    assert found["P6"]["b"]["reason"] == found["P6"]["c"]["reason"] == "not run (risk)"
    assert found["P7"][""]["status"] == "measured" and found["P7"][""]["nli"]["pairs_per_s"] > 0 and found["P7"][""]["selene"]["items_per_s"] > 0
    summary = ss.build_systems_v1(run_dir)
    assert summary["scenarios"]["P6"]["parts"]["a"]["status"] == "measured" and summary["scenarios"]["P7"]["status"] == "measured"
    assert not {"gpu_arbitration", "evaluator_throughput"} & set(summary["unrecognised_sources"])
    ss.write_systems_v1(summary, tmp_path / "systems_v1.json", allow_synthetic=True)  # the committed-JSON privacy gate accepts it

    # (b) with its RAM precondition unmet and the aborted run are both read as "not run" with the plan's reason strings
    insufficient = tmp_path / "insufficient"
    (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=6.0, swap_free_gib=3.0), encoding="ascii")
    argv_b = ["--policy", "llm_cpu_only", "--systems-dir", str(insufficient), "--gpu-lock", str(tmp_path / "gpu2.lock"), "--proc-root", str(fake_proc),
              "--unsafe-cpu-llm", "--user-approval-ref", "user action 12 approval"]
    assert ga.main(argv_b, hooks=_hooks(ga, {"cpu_llm_beside_extraction": _never_runs})) == 0
    found_b, _, _ = ss._collect(insufficient, run_id)
    assert found_b["P6"]["b"]["status"] == "not run" and found_b["P6"]["b"]["reason"] == "not run (insufficient RAM)"
    (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=9.0, swap_free_gib=3.0), encoding="ascii")
    aborted = tmp_path / "aborted"

    def low_memory(ctx: Any) -> dict[str, Any]:
        (fake_proc / "meminfo").write_text(_meminfo_text(available_gib=1.0, swap_free_gib=3.0), encoding="ascii")
        ctx.abort_event.wait(timeout=10.0)
        return {"outcome": "completed"}

    argv_c = [*argv_b[:3], str(aborted), *argv_b[4:], "--interval-ms", "20", "--nvidia-smi", str(tmp_path / "no-nvidia-smi"), "--abort-grace-s", "5"]
    hooks_c = _hooks(ga, {"cpu_llm_beside_extraction": low_memory}, terminate_runner=_Spy(), unload=_Spy())
    assert ga.main(argv_c, hooks=hooks_c) == 1
    found_c, _, _ = ss._collect(aborted, run_id)
    assert found_c["P6"]["b"]["status"] == "not run" and found_c["P6"]["b"]["reason"] == "aborted (memory)"


# ------------------------------------------------------------------------------------------------ 17-37: the real in-process drivers
def _p6_world(ga, e2e, tmp_path: Path):
    """A RealWorld over the real in-process app on fake components (Phase 14 test mode) and a synthetic dev slide."""
    import argparse
    import threading
    from types import SimpleNamespace

    source_store, models = tmp_path / "source_store", tmp_path / "real_models"
    data_dir, fixture = _seed_fake_inference(tmp_path, source_store, models)
    (tmp_path / "enc").mkdir()
    sources = [e2e.find_source(source_store / "processed", fixture.slide_id)]
    args = argparse.Namespace(
        language="en", poll_s=0.02, timeout_s=60.0, data_dir=data_dir, weights_dir=tmp_path / "enc", models_dir=models,
        indexes_dir=None, knowledge_dir=None, ollama_host=None, lease_wait_s_child=1.0, settle_s=0.0, task_config=None,
    )
    systems = tmp_path / "systems"
    systems.mkdir()
    world = ga.RealWorld(args, systems, sources, "http://127.0.0.1:9", "fake-model", ga.HONESTY_SYNTHETIC, dict(FAKE_APP_SETTINGS))

    def context(sub: str) -> Any:
        return ga.SubContext(args=args, systems_dir=systems, sub_scenario=sub, repeat=1, cancel_event=threading.Event(),
                             abort_event=threading.Event(), registry=ga.CancelRegistry(), world=world)

    return world, context, SimpleNamespace(slide_id=fixture.slide_id, inference_id=fixture.inference_id)


def test_p6_contention_row_over_two_jobs_on_the_real_app(ga, e2e, tmp_path: Path) -> None:
    """Two real jobs (insight and follow-up on the fake provider) through Arena: stages, tiles, the audit rate and the outcome."""
    world, context, ids = _p6_world(ga, e2e, tmp_path)
    ctx = context("insight_then_extraction")
    with ga.arena(world, ctx) as rig:
        first, second = rig.submit("llm_report"), rig.submit("llm_qa")
        tiles = rig.contend([first, second])
        row = ga._contention_row(rig, [first, second], second, tiles)
    assert first.job.status == second.job.status == "completed" and row["outcome"] == "completed" and row["error_codes"] == []
    assert set(row) >= {"wait_ms", "unload_ms", "oom_events", "patches_per_s", "llm_tok_per_s", "tile_p95_ms", "failed_tiles"}
    assert row["unload_ms"] is None and row["patches_per_s"] is None and row["oom_events"] == 0 and row["failed_tiles"] == 0
    # the retained store holds the copied slide and the app's own jobs and assistant directories, all under systems/p6_store
    store = tmp_path / "systems" / "p6_store" / "insight_then_extraction" / "rep1"
    assert (store / "processed" / ids.slide_id).is_dir() and (store / "jobs").is_dir() and (store / "assistant" / "audit.sqlite3").is_file()
    assert not (tmp_path / "assistant").exists()
    # a store is never reused
    with pytest.raises(ga.UsageProblem):
        world.store_for("insight_then_extraction", 1)


@pytest.mark.parametrize("sub", ["insight_then_extraction", "extraction_then_insight"])
def test_p6_refused_extraction_is_an_error_code_not_a_crash(ga, e2e, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sub: str) -> None:
    """Without installed encoder weights the application answers HTTP 409 to the extraction job: a failed row, code job_refused."""
    _world, context, _ids = _p6_world(ga, e2e, tmp_path)
    monkeypatch.setattr(ga.Arena, "wait_for", lambda self, watch, stages: True)  # the first job counts as running
    ctx = context(sub)
    row = ga.run_guarded(ga.real_runners("lease_unload")[sub], ctx, timeout_s=60.0, grace_s=1.0)
    assert row["status"] == "failed" and row["outcome"] == "failed" and row["error_codes"] == ["job_refused"]
    assert row["sub_scenario"] == sub


def test_prepare_features_command_uses_jobs_db_and_a_jobs_dir_env_not_a_lock_flag(ga, tmp_path: Path) -> None:
    """The temp-store lease reaches the CLI through WSI_JOBS_DIR and --jobs-db; --gpu-lease is a mode, never a path."""
    import argparse

    args = argparse.Namespace(task_config=tmp_path / "task.yaml", data_dir=tmp_path / "raw", weights_dir=tmp_path / "enc")
    store = tmp_path / "store"
    command = ga.prepare_features_command(args, store, store / "ids.txt", store / "report.json", lease="on")
    assert command[command.index("--jobs-db") + 1] == str(store / "jobs" / "jobs.sqlite3")
    assert "--yield-to-jobs" in command and command[command.index("--gpu-lease") + 1] == "on" and "--gpu-lock" not in command
    assert command[command.index("--processed-dir") + 1] == str(store / "processed") and command[command.index("--limit") + 1] == "2"
    env = ga.prepare_features_env(store, "http://127.0.0.1:11434")
    assert env["WSI_JOBS_DIR"] == str(store / "jobs") and env["WSI_JOBS_DIR"] != str(Path(__file__).resolve().parents[2] / "data" / "jobs")
    off = ga.prepare_features_command(args, store, store / "ids.txt", store / "report.json", lease="off")
    assert off[off.index("--gpu-lease") + 1] == "off" and "--yield-to-jobs" not in off and "--jobs-db" not in off
