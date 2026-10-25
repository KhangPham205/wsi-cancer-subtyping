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
