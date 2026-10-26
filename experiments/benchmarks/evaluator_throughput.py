"""P7: evaluator throughput (Phase 17, D-45 P7, EVR-05).

Measures the two evaluators of the generation evaluation, 1 repeat each, under the ``eval_systems`` lease::

    NLI     the pinned mDeBERTa scorer on a fixed pair set, CPU only (``CUDA_VISIBLE_DEVICES=''``): pairs/s and the peak RSS of this
            process (``VmHWM`` of ``/proc/self/status``, which includes the model load)
    Selene  ``SeleneJudge`` (Selene-1-Mini through the local Ollama): items/s of timed ``relevance`` judgments, after ``verify()``
            has checked the pinned digest and one unmeasured warm-up call has loaded the model

Run it in the eval environment (the NLI part needs torch and transformers)::

    "$EPY" experiments/benchmarks/evaluator_throughput.py --run "$RAG"

The output is a FLAT file (the ``_FLAT_EVALUATOR`` form of ``systems_summary.py``), not a scenario record::

    systems/evaluator_throughput.json   {schema, run_id, commit, measured_at, honesty_level, host, background, options,
                                         nli: {pairs_per_s, peak_rss_mib, ...}, selene: {items_per_s, ...}}

A part that cannot run (the weights are not installed, the Selene tag is missing or its digest differs, the GPU lease is
held, Ollama is down) is written as ``{"status": "not_run", "reason": <code>}`` and the exit status is 1: a number is never
invented. ``--dry-run-fake`` runs the same code on ``StubNliScorer`` and the Ollama double you point ``--ollama-host`` at
(``src/ai/tests/fake_selene.py``): the file is ``SYNTHETIC-TESTED`` plumbing, goes to ``--systems-dir`` (never a run
directory, never ``experiments/benchmarks``) and says nothing about speed.

Exit codes: 0 ok; 1 a part did not run; 2 usage or refused; 4 the GPU lease is busy; 5 internal error.

The Selene part uses the GPU through Ollama and unloads every loaded Ollama model first (a real run only), so it belongs to
17-44 after the joint freeze, with the production lease held by this driver.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name (llm_latency.py does the same)
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.runtime import paths

FILE_SCHEMA = "evaluator-throughput/1.0"
FILE_NAME = "evaluator_throughput.json"
HONESTY_REAL = "REAL-VERIFIED"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
DEFAULT_PAIRS = 64
DEFAULT_SELENE_ITEMS = 20
JUDGE_TASK = "relevance"
EXIT_OK, EXIT_PART_MISSING, EXIT_USAGE, EXIT_BUSY, EXIT_INTERNAL = 0, 1, 2, 4, 5


class UsageProblem(ValueError):
    """A missing or refused input; the run exits 2 before anything is measured."""


# ------------------------------------------------------------------------------------------------ the fixed inputs
#: Synthetic, neutral sentences (no patient, slide or source data): the pair set is identical in every run.
_PREMISES = (
    (
        "Lung cancer screening aims to find disease early, and a screening result is not a diagnosis; every finding is reviewed by a "
        "qualified pathologist before any decision about care is made, and the model only highlights regions that deserve a closer look."
    ),
    (
        "Adenocarcinoma and squamous cell carcinoma are the two most common subtypes of non small cell lung cancer, and they differ in the "
        "way the tumour cells grow, in the glands they form and in the keratin that squamous cells produce under the microscope."
    ),
    (
        "A whole slide image is a very large digital scan of a tissue section, so it is divided into many small patches, each patch is "
        "described by a feature vector, and the vectors are combined by an attention based model into one slide level prediction."
    ),
    (
        "The retrieved evidence comes from a curated knowledge base of public guidance, and every sentence of an explanation must point to "
        "at least one source passage that supports it; a sentence without a supporting passage is removed before the text is shown."
    ),
    (
        "Model confidence describes how sure the classifier is about its own output on this slide, and it does not describe how severe the "
        "disease is, how far it has spread or what treatment would be suitable for the person."
    ),
    (
        "The attention heatmap shows which patches carried the most weight for the prediction, but attention is not an explanation of the "
        "biology, and a bright region should be read as a place to look at first rather than as proof of tumour."
    ),
    (
        "Tissue sections are stained with haematoxylin and eosin so that nuclei appear blue and the surrounding cytoplasm appears pink, and "
        "differences in staining between laboratories are one reason why a model can behave differently on a new site."
    ),
    (
        "A held out test set is used once at the end of a study to estimate how the final model performs on patients it has never seen, "
        "and it must not influence any choice of model, threshold or setting made earlier in the study."
    ),
)
_HYPOTHESES = (
    "A screening result is not a diagnosis.",
    "The two common subtypes differ under the microscope.",
    "Each patch is described by a feature vector.",
    "Every sentence of the explanation needs a supporting passage.",
    "Model confidence says how severe the disease is.",
    "A bright attention region proves that a tumour is present.",
    "Staining differences between laboratories can change model behaviour.",
    "The test set may be used to choose the threshold.",
)
_SELENE_ITEMS = (
    ("What does this screening result mean?", "The result is a screening aid that points to regions worth a closer look; a pathologist reviews it."),
    ("How reliable is this result?", "The model reports a confidence for this slide, which is not a measure of severity, and it needs review."),
    ("Why was this region highlighted?", "The attention of the model was highest on patches in this region, which is only a hint for the reviewer."),
    ("Who should review the result?", "A qualified pathologist should review the slide and the highlighted regions before any decision."),
    ("What is the difference between the two subtypes?", "They differ in growth pattern and in the keratin produced by squamous cells."),
)


def fixed_pairs(count: int) -> list[tuple[str, str]]:
    """``count`` deterministic ``(premise, hypothesis)`` pairs, cycling the fixed sentences."""
    return [(_PREMISES[i % len(_PREMISES)], _HYPOTHESES[(i * 3) % len(_HYPOTHESES)]) for i in range(count)]


def fixed_selene_items(count: int) -> list[tuple[str, str]]:
    """``count`` deterministic ``(question, answer)`` items for the ``relevance`` judgment."""
    return [_SELENE_ITEMS[i % len(_SELENE_ITEMS)] for i in range(count)]


# ------------------------------------------------------------------------------------------------ measurements
def force_cpu_only(environ: dict[str, str] | None = None) -> None:
    """``CUDA_VISIBLE_DEVICES=''``: the NLI part is CPU-only and never creates a CUDA context (set before torch is imported)."""
    (os.environ if environ is None else environ)["CUDA_VISIBLE_DEVICES"] = ""


def peak_rss_mib(pid: int | None = None, proc_root: str | os.PathLike[str] = "/proc") -> float | None:
    """The peak resident set (``VmHWM``) of a process in MiB, ``None`` when ``/proc`` cannot say (never a fake 0)."""
    status = Path(proc_root) / (str(os.getpid()) if pid is None else str(pid)) / "status"
    try:
        text = status.read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    for field in ("VmHWM", "VmRSS"):
        for line in text.splitlines():
            if line.startswith(field + ":"):
                parts = line.split()
                if len(parts) >= 2:
                    return round(float(parts[1]) / 1024.0, 1)
    return None


def _rate(count: int, seconds: float) -> float | None:
    return round(count / seconds, 3) if seconds > 0 else None


def measure_nli(scorer: Any, pairs: Sequence[tuple[str, str]], *, clock: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """Pairs/s of one scoring call over the fixed pair set, after one unmeasured warm-up call, and the peak RSS afterwards."""
    scorer.score(list(pairs[:1]))
    started = clock()
    results = scorer.score(list(pairs))
    seconds = clock() - started
    if len(results) != len(pairs):
        raise RuntimeError("the NLI scorer returned a different number of results than pairs")
    identity = dict(scorer.identity())
    block: dict[str, Any] = {
        "pairs_per_s": _rate(len(pairs), seconds),
        "peak_rss_mib": peak_rss_mib(),
        "pairs": len(pairs),
        "seconds": round(seconds, 4),
        "device": "cpu",
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "evaluator": {key: identity[key] for key in ("evaluator_id", "revision", "max_length", "stub") if key in identity},
    }
    truncated = getattr(scorer, "truncated_count", None)
    if isinstance(truncated, int) and not isinstance(truncated, bool):
        block["truncated_pairs"] = truncated
    return block


def measure_selene(judge: Any, items: Sequence[tuple[str, str]], *, clock: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """Items/s of timed judge calls; ``verify()`` (the digest check) and one warm-up call come first and are not timed."""
    identity = judge.verify()
    judge.score(JUDGE_TASK, items[0][0], items[0][1])  # loads the model; excluded from the timing
    parse_failures = 0
    started = clock()
    for question, answer in items:
        if not judge.score(JUDGE_TASK, question, answer).parse_ok:
            parse_failures += 1
    seconds = clock() - started
    return {
        "items_per_s": _rate(len(items), seconds),
        "items": len(items),
        "seconds": round(seconds, 4),
        "parse_failures": parse_failures,
        "task": JUDGE_TASK,
        "evaluator_id": judge.spec.evaluator_id,
        "digest": str(getattr(identity, "model_digest", "") or "")[:12],
        "ollama_version": getattr(identity, "server_version", None),
    }


def _not_run(error: EvalError) -> dict[str, Any]:
    return {"status": "not_run", "reason": error.error_code}


# ------------------------------------------------------------------------------------------------ command line
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="evaluator_throughput.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run id or run directory: output goes to <run>/systems/ (a real run)")
    ap.add_argument("--dry-run-fake", dest="dry_run_fake", action="store_true",
                    help="StubNliScorer plus the Ollama double at --ollama-host (SYNTHETIC-TESTED plumbing check)")
    ap.add_argument("--systems-dir", type=Path, default=None, help="absolute output directory of a dry run (outside experiments/benchmarks)")
    ap.add_argument("--ollama-host", default=None, help="loopback Ollama URL (default $WSI_OLLAMA_HOST; required for a dry run)")
    ap.add_argument("--evaluators-dir", type=Path, default=None, help="installed evaluator weights (default <data>/models/evaluators)")
    ap.add_argument("--pairs", type=int, default=DEFAULT_PAIRS, help="NLI pairs in the timed call")
    ap.add_argument("--selene-items", type=int, default=DEFAULT_SELENE_ITEMS, help="timed Selene judgments")
    ap.add_argument("--gpu-lock", type=Path, default=None, help="eval_systems lease path (default: the production gpu_lock_path())")
    ap.add_argument("--lease-wait-s", type=float, default=0.0)
    ap.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)
    return ap


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}}) + "\n"


def resolve_output(args: argparse.Namespace) -> tuple[Path, str]:
    """``(systems dir, run id)``. A real run writes into its run directory, a dry run into an explicit scratch directory."""
    if args.dry_run_fake:
        if args.run is not None:
            raise UsageProblem("--dry-run-fake never writes into a run directory: use --systems-dir")
        if args.systems_dir is None or not args.systems_dir.is_absolute():
            raise UsageProblem("--dry-run-fake needs an absolute --systems-dir")
        if args.systems_dir.resolve().is_relative_to((paths.repo_root() / "experiments" / "benchmarks").resolve()):
            raise UsageProblem("--systems-dir must not lie under experiments/benchmarks")
        if args.ollama_host is None:
            raise UsageProblem("--dry-run-fake needs --ollama-host (the double); the default Ollama is never contacted in a dry run")
        return args.systems_dir, f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}_p7"
    if args.run is None or args.systems_dir is not None:
        raise UsageProblem("a real run needs --run (and takes no --systems-dir)")
    run_dir = paths.resolve_run_dir(args.run)
    return paths.assert_run_dir_allowed(run_dir / "systems"), run_dir.name


def validate(args: argparse.Namespace) -> tuple[Path, str, str]:
    """Every refusal, before anything is created or measured; returns ``(systems dir, run id, Ollama host)``."""
    from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, resolve_ollama_host

    if args.pairs < 1 or args.selene_items < 1:
        raise UsageProblem("--pairs and --selene-items must be at least 1")
    systems_dir, run_id = resolve_output(args)
    try:
        host = resolve_ollama_host(args.ollama_host)
    except GpuLeaseConfigError as exc:
        raise UsageProblem(str(exc)) from None
    return systems_dir, run_id, host


def make_real_scorer(args: argparse.Namespace) -> Any:
    """The pinned mDeBERTa scorer on CPU from the verified local files (eval environment only)."""
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.evaluator_weights import evaluator_dir
    from wsi_ai.evaluation.nli_mdeberta import DEFAULT_EVALUATOR_ID, MDebertaNliScorer

    spec = get_evaluator_spec(DEFAULT_EVALUATOR_ID)
    root = Path(args.evaluators_dir) if args.evaluators_dir is not None else paths.data_root() / "models" / "evaluators"
    return MDebertaNliScorer(evaluator_dir(spec, root), spec=spec)


def run_parts(args: argparse.Namespace, host: str, scorer: Any | None) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Both parts under the lease; returns ``(nli block, selene block, nli is a stub)``. A part that cannot run says why."""
    from wsi_ai.evaluation.judge import SeleneJudge

    stub = False
    try:
        if scorer is None:
            scorer = make_stub_scorer() if args.dry_run_fake else make_real_scorer(args)
        stub = bool(scorer.identity().get("stub"))
        nli = measure_nli(scorer, fixed_pairs(args.pairs))
    except EvalError as exc:
        nli = _not_run(exc)
    try:
        if not args.dry_run_fake:
            from wsi_ai.runtime.gpu_lease import unload_ollama_models

            unload_ollama_models(host, timeout_s=30.0)  # the judge starts from an empty GPU; the driver owns the lease
        selene = measure_selene(SeleneJudge(host), fixed_selene_items(args.selene_items))
    except EvalError as exc:
        selene = _not_run(exc)
    return nli, selene, stub


def make_stub_scorer() -> Any:
    """The dry run's NLI scorer (``StubNliScorer``: a word-overlap rule, plumbing only)."""
    from wsi_ai.evaluation.nli import StubNliScorer

    return StubNliScorer()


def main(argv: Sequence[str] | None = None, *, scorer: Any | None = None) -> int:
    """``scorer`` is the test seam (a probe scorer in a dry run); the command line never reaches it."""
    args = build_parser().parse_args(argv)
    try:
        systems_dir, run_id, host = validate(args)
    except (UsageProblem, paths.RunDirError, paths.PathConfigError) as exc:
        sys.stdout.write(_error("usage", str(exc) if isinstance(exc, UsageProblem) else type(exc).__name__))
        return EXIT_USAGE
    force_cpu_only()
    try:
        with rs.eval_systems_lease(args.gpu_lock, timeout_s=args.lease_wait_s):
            background = rs.background_block(rs.start_snapshot(args.proc_root))
            nli, selene, stub = run_parts(args, host, scorer)
        dry = bool(args.dry_run_fake or stub)
        payload = {
            "schema": FILE_SCHEMA,
            "run_id": run_id,
            "commit": rs.git_commit(paths.repo_root()),
            "measured_at": rs.utc_now(),
            "honesty_level": HONESTY_SYNTHETIC if dry else HONESTY_REAL,
            "host": rs.host_block(proc_root=args.proc_root, gpu=None if dry else rs.query_gpu_info()),
            "background": background,
            "options": {"pairs": args.pairs, "selene_items": args.selene_items, "repeats": 1, "device_nli": "cpu", "lease": rs.EVAL_SYSTEMS_PURPOSE},
            "nli": nli,
            "selene": selene,
        }
        systems_dir.mkdir(parents=True, exist_ok=True)
        rs.write_systems_json(systems_dir / FILE_NAME, payload)
    except Exception as exc:  # noqa: BLE001 - mapped to the documented exit codes
        code = str(getattr(exc, "error_code", "") or "")
        if code == "gpu_busy":
            sys.stdout.write(_error(code, str(getattr(exc, "reason", "") or type(exc).__name__)))
            return EXIT_BUSY
        if isinstance(exc, rs.PrivacyRefusal):
            sys.stdout.write(_error("refused", type(exc).__name__))
            return EXIT_USAGE
        sys.stdout.write(_error("internal_error", type(exc).__name__))
        return EXIT_INTERNAL
    missing = [name for name, part in (("nli", nli), ("selene", selene)) if part.get("status") == "not_run"]
    sys.stdout.write(json.dumps({"file": FILE_NAME, "honesty_level": payload["honesty_level"], "not_run": missing}) + "\n")
    return EXIT_PART_MISSING if missing else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
