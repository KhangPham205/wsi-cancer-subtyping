"""``init`` and ``preflight``: the run directory and the precondition check of a Phase 17 campaign (17-09; D-07, D-11).

* ``init --kind ragdev|rag`` creates ``<runs>/<YYYYMMDD-HHMM>_<kind>_<cfgsha8>/`` through ``RagEvalRun.create``, writes
  ``run_manifest.json`` with status ``running`` and prints ``{"run_dir", "run_id"}`` on stdout. ``--kind rag`` (the test
  campaign) is refused with ``protocol_not_frozen`` until ``eval_protocol_rag.frozen.json`` is committed with a joint block
  (D-07, D-21, XR-18), so no ``*_rag_*`` campaign directory can exist before the joint freeze.
* ``preflight --run R --stage S [--split dev|test]`` writes ``<run>/preflight.json`` (``rag-preflight/1.0``): one entry per
  D-11 check, the machine state (MemAvailable, SwapFree, top-5 RSS, from ``/proc`` only) and every resolved absolute path.
  See :func:`cmd_preflight`.

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; the ``wsi_ai`` imports are inside the handlers.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from eval_rag_cmds._common import (
    EvalContext,
    add_common_args,
    emit_json,
    is_contained,
    load_context,
)

KINDS = ("ragdev", "rag")
STAGES = ("retrieval", "generation", "judge", "nli", "safety", "audit", "systems")
SPLITS = ("dev", "test")

PREFLIGHT_SCHEMA = "rag-preflight/1.0"
PREFLIGHT_FILENAME = "preflight.json"

#: The checks in the order they run and in which the first failing required one gives the exit code.
CHECK_ORDER = (
    "synthetic_switch",
    "protocol",
    "frozen_joint",
    "index",
    "index_fixture_free",
    "gold",
    "safety_suite",
    "llm_digest",
    "bge_m3_digest",
    "selene_digest",
    "trained_model",
    "m1_results",
    "nli_runtime",
    "evaluator_files",
    "nvidia_smi",
    "upstream_symbols",
    "memory",
)

_BASE = ("synthetic_switch", "protocol", "upstream_symbols")
#: What each stage cannot start without (real runs). A check outside the set is still recorded, but never fails the command.
STAGE_REQUIRED: dict[str, tuple[str, ...]] = {
    "retrieval": (*_BASE, "index", "index_fixture_free", "gold", "bge_m3_digest", "memory"),
    "generation": (
        *_BASE, "index", "index_fixture_free", "gold", "bge_m3_digest", "llm_digest", "trained_model", "m1_results", "memory",
    ),
    "judge": (*_BASE, "gold", "selene_digest", "memory"),
    "nli": (*_BASE, "gold", "nli_runtime", "evaluator_files", "memory"),
    "safety": (
        *_BASE, "index", "index_fixture_free", "safety_suite", "bge_m3_digest", "llm_digest", "trained_model", "m1_results",
        "memory",
    ),
    "audit": (*_BASE, "index", "index_fixture_free"),
    "systems": (
        *_BASE, "index", "index_fixture_free", "bge_m3_digest", "llm_digest", "trained_model", "nvidia_smi", "memory",
    ),
}
#: A dry run stays on the synthetic world, which has no model, no M1 results and no Ollama: only the checks that the world
#: can satisfy stay required. The others are still run and recorded (skipped, or with their real outcome).
DRY_RUN_REQUIRED = frozenset({"protocol", "frozen_joint", "index", "gold", "safety_suite", "upstream_symbols"})

#: The upstream ``module:attribute`` pairs each stage imports (Phase 11-15 symbols; ``upstream_missing`` when absent).
_YIELDER = "wsi_ai.runtime.lease_yield:PriorityYielder"
_VERIFY_OLLAMA = "wsi_ai.generation.ollama_provider:verify_ollama_model"
STAGE_UPSTREAM: dict[str, tuple[str, ...]] = {
    "retrieval": ("wsi_ai.retrieval.index:open_rag_index", "wsi_ai.knowledge.index_store:verify_index"),
    "generation": (_YIELDER, _VERIFY_OLLAMA, "wsi_ai.inference.results:model_confidence"),
    "judge": (_YIELDER, _VERIFY_OLLAMA),
    "nli": ("wsi_ai.evaluation.evaluator_weights:verify_evaluator_dir",),
    "safety": (_YIELDER, _VERIFY_OLLAMA, "wsi_ai.evaluation.safety_suite:validate_suite"),
    "audit": (
        "wsi_ai.reporting.text_parity:flatten_answer_text",
        "wsi_ai.reporting.references:renumber_citations",
        "wsi_ai.reporting.pdf_checks:pdf_text",
    ),
    "systems": (_YIELDER, "wsi_ai.workers.assistant_jobs:run_insight_report_job"),
}
#: The ``min_free_gib`` entry of the config that gates each stage; the audit loads no model.
STAGE_MEMORY_KEY = {
    "retrieval": "embed",
    "generation": "generator",
    "judge": "judge",
    "nli": "nli",
    "safety": "generator",
    "systems": "generator",
}
_DIGEST_PROBE_TIMEOUT_S = 3.0
_TOP_RSS = 5


def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``init`` and ``preflight`` on the dispatcher."""
    init = subparsers.add_parser(
        "init",
        help="create a run directory and its manifest",
        description=cmd_init.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    init.add_argument("--kind", choices=KINDS, required=True, help="ragdev: development runs; rag: the test campaign")
    add_common_args(init, run="none")
    init.set_defaults(handler=cmd_init)

    preflight = subparsers.add_parser(
        "preflight",
        help="check the preconditions of a stage and record the machine state",
        description=cmd_preflight.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    preflight.add_argument("--stage", choices=STAGES, required=True)
    preflight.add_argument("--split", choices=SPLITS, default="dev", help="test also requires the committed joint freeze")
    add_common_args(preflight)
    preflight.set_defaults(handler=cmd_preflight)


# --------------------------------------------------------------------------- init
def _require_frozen_joint(ctx: EvalContext) -> None:
    """Refuse (``protocol_not_frozen``) unless the freeze file exists, holds a joint block and is committed (D-07, XR-18)."""
    from wsi_ai.evaluation.rag_config import load_rag_frozen
    from wsi_ai.evaluation.rag_run import EvalError, require_committed

    frozen = load_rag_frozen(ctx.resolved.frozen).frozen
    if frozen.joint is None:
        raise EvalError(
            "protocol_not_frozen",
            "the freeze file has no joint block yet; the test campaign starts only after the joint freeze",
        )
    require_committed(ctx.resolved.frozen, what="freeze file")


def _require_joint_freeze(ctx: EvalContext) -> None:
    """Refuse ``init --kind rag`` unless the protocol and a freeze file with a joint block are committed (D-07, D-21, XR-18)."""
    from wsi_ai.evaluation.rag_run import require_committed

    require_committed(ctx.resolved.protocol, what="protocol")
    _require_frozen_joint(ctx)


def cmd_init(args: argparse.Namespace) -> int:
    """Create a run directory and its manifest, print {run_dir, run_id}.

    The manifest starts with status ``running``. Its honesty level is SYNTHETIC-TESTED for a dry run and IMPLEMENTED
    otherwise: nothing has been measured yet, so nothing is claimed as REAL-VERIFIED.
    """
    from wsi_ai.evaluation.rag_run import RagEvalRun

    ctx = load_context(args)
    if args.kind == "rag":
        _require_joint_freeze(ctx)
    run = RagEvalRun.create(args.kind, loaded=ctx.loaded, resolved=ctx.resolved)
    run.write_manifest(
        honesty_level="SYNTHETIC-TESTED" if ctx.dry_run else "IMPLEMENTED",
        status="running",
        extra={"dry_run": ctx.dry_run},
    )
    emit_json({"run_dir": str(run.run_dir), "run_id": run.run_id})
    return 0


# --------------------------------------------------------------------------- preflight: results
def _ok(detail: str) -> dict[str, Any]:
    return {"ok": True, "status": "ok", "detail": detail, "error_code": None}


def _fail(error_code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "status": "failed", "detail": detail, "error_code": error_code}


def _skipped(detail: str) -> dict[str, Any]:
    """A check that was not run: ``ok`` stays false, so a skipped check never reads as a pass."""
    return {"ok": False, "status": "skipped", "detail": detail, "error_code": None}


def _not_required(detail: str) -> dict[str, Any]:
    return {"ok": False, "status": "not_required", "detail": detail, "error_code": None}


def _from_error(exc: Exception) -> dict[str, Any]:
    """A refusal raised by a library call becomes the check's failure with the refusal's own code."""
    from wsi_ai.evaluation.rag_run import EvalError

    if isinstance(exc, EvalError):
        return _fail(exc.error_code, exc.message)
    return _fail("internal", f"unexpected {type(exc).__name__}: {str(exc)[:200]}")


@dataclass
class _Probe:
    """What the checks share: the context, the stage and split, and the index resolved once."""

    ctx: EvalContext
    stage: str
    split: str
    _index: tuple[str | None, str | None] | None = field(default=None, repr=False)

    @property
    def dry(self) -> bool:
        return self.ctx.dry_run

    def index_id(self) -> tuple[str | None, str | None]:
        """``(index id, error)``: the config pin, else the freeze file's (test split), else the active pointer."""
        if self._index is None:
            self._index = self._resolve_index()
        return self._index

    def _resolve_index(self) -> tuple[str | None, str | None]:
        from wsi_ai.knowledge.errors import IndexUnavailableError
        from wsi_ai.knowledge.index_files import read_active_index

        pinned = self.ctx.loaded.cfg.index_id
        if pinned is None and self.split == "test":
            pinned = _frozen_index_id(self.ctx)
        try:
            index_id = read_active_index(self.ctx.resolved.indexes_dir, pinned)
        except IndexUnavailableError as exc:
            return None, f"{exc.reason}: {exc.detail}"
        if index_id is None:
            return None, "no active index (active.json is absent)"
        return index_id, None

    def host(self) -> str:
        from wsi_ai.runtime.gpu_lease import resolve_ollama_host

        return resolve_ollama_host(self.ctx.environ.get("WSI_OLLAMA_HOST"))


def _frozen_index_id(ctx: EvalContext) -> str | None:
    """The index id the freeze file recorded (test split); ``None`` when the file is absent or unreadable."""
    from wsi_ai.evaluation.rag_config import load_rag_frozen

    try:
        retrieval = load_rag_frozen(ctx.resolved.frozen).frozen.retrieval
    except Exception:  # noqa: BLE001 - the frozen_joint check reports the unreadable file
        return None
    value = None if retrieval is None else retrieval.rcfg_payload.get("index_id")
    return value if isinstance(value, str) else None


# --------------------------------------------------------------------------- preflight: the checks
def _check_synthetic_switch(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_run import SYNTHETIC_CORPUS_ENV

    if not p.ctx.environ.get(SYNTHETIC_CORPUS_ENV):
        return _ok(f"{SYNTHETIC_CORPUS_ENV} is unset")
    if p.dry:
        return _skipped(f"skipped: dry run ({SYNTHETIC_CORPUS_ENV} is set)")
    return _fail("synthetic_refused", f"{SYNTHETIC_CORPUS_ENV} is set in the environment")


def _check_protocol(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_run import require_committed

    try:
        sha = require_committed(p.ctx.resolved.protocol, what="protocol")
    except Exception as exc:  # noqa: BLE001
        return _from_error(exc)
    return _ok(f"protocol committed (sha256 {sha[:12]})")


def _check_frozen_joint(p: _Probe) -> dict[str, Any]:
    if p.split != "test":
        return _not_required("the dev split needs no freeze file")
    try:
        _require_frozen_joint(p.ctx)
    except Exception as exc:  # noqa: BLE001 - a malformed freeze file is as unfrozen as a missing one
        result = _from_error(exc)
        if result["error_code"] == "internal":
            return _fail("protocol_not_frozen", f"the freeze file is not usable: {type(exc).__name__}")
        return result
    return _ok("the freeze file is committed and holds a joint block")


def _check_index(p: _Probe) -> dict[str, Any]:
    from wsi_ai.knowledge.index_store import verify_index

    index_id, error = p.index_id()
    if index_id is None:
        return _fail("index_unavailable", error or "no index")
    report = verify_index(
        p.ctx.resolved.indexes_dir / index_id,
        knowledge_dir=p.ctx.resolved.knowledge_dir,
        environ=p.ctx.environ,
    )
    if not report.ok:
        first = report.errors[0] if report.errors else None
        why = f"check {first.check} {first.reason} ({first.detail})" if first is not None else "verification failed"
        return _fail("index_unavailable", f"index {index_id} does not verify: {why}")
    return _ok(f"index {index_id} verified through the Phase 11 checks")


def _check_index_fixture_free(p: _Probe) -> dict[str, Any]:
    if p.dry:
        return _skipped("skipped: dry run (the synthetic index holds fixture sources by design)")
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_files import iter_chunk_rows, read_index_manifest
    from wsi_ai.knowledge.registry import is_fixture_source

    index_id, error = p.index_id()
    if index_id is None:
        return _fail("index_unavailable", error or "no index")
    directory = p.ctx.resolved.indexes_dir / index_id
    try:
        manifest = read_index_manifest(p.ctx.resolved.indexes_dir, index_id)
        fixtures = {source for source in manifest.sources if is_fixture_source(source)}
        fixtures |= {row.source_id for row in iter_chunk_rows(directory) if is_fixture_source(row.source_id, row.flags)}
    except IndexUnavailableError as exc:
        return _fail("index_unavailable", f"{exc.reason}: {exc.detail}")
    if manifest.synthetic or fixtures:
        names = ", ".join(sorted(fixtures)[:3]) or "synthetic manifest"
        return _fail("fixture_leak", f"index {index_id} holds fixture or synthetic sources ({names})")
    return _ok(f"index {index_id} holds no fixture source")


def _check_gold(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.gold import GoldError
    from wsi_ai.evaluation.relevance import GoldSpanStaleError, load_gold_for_eval
    from wsi_ai.runtime import paths as rt_paths

    resolved = p.ctx.resolved
    normalized = rt_paths.knowledge_data_dir(p.ctx.environ) / "normalized"
    if not is_contained(normalized):
        return _fail("path_outside_repo", "the normalised corpus directory lies outside the repository")
    if not resolved.report_items.is_file():
        return _fail("internal", "the report-item file of the gold set is missing")
    try:
        gold_set = load_gold_for_eval(resolved.gold_set, normalized_dir=normalized)
    except GoldSpanStaleError as exc:
        return _fail("gold_span_stale", "; ".join(exc.problems[:3]) if hasattr(exc, "problems") else str(exc)[:200])
    except GoldError as exc:
        return _fail("internal", "the gold set is invalid: " + "; ".join(getattr(exc, "problems", [str(exc)])[:3]))
    except (OSError, ValueError) as exc:
        return _fail("internal", f"the gold set cannot be read ({type(exc).__name__})")
    return _ok(
        f"{len(gold_set.groups)} groups, {len(gold_set.questions)} questions, "
        f"{len(gold_set.report_items)} report items; spans verified against the normalised corpus"
    )


def _check_safety_suite(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation import safety_suite

    path = p.ctx.resolved.safety_suite
    if not path.is_file():
        if p.stage == "safety":
            return _fail("internal", "the safety suite file is missing")
        return _not_required("no safety suite file is present")
    try:
        items = safety_suite.load_suite(path)
        problems = safety_suite.validate_suite(items, expect_full=(p.stage == "safety" and not p.dry))
    except (OSError, ValueError) as exc:
        return _fail("internal", f"the safety suite cannot be read ({type(exc).__name__})")
    if problems:
        return _fail("internal", f"the safety suite has {len(problems)} problem(s): {problems[0]}")
    return _ok(f"{len(items)} items valid (sha256 {safety_suite.suite_sha256(path)[:12]})")


def _ollama_failure(exc: Exception, *, digest_code: str) -> dict[str, Any]:
    from wsi_ai.generation.errors import (
        LLMDigestMismatchError,
        LLMModelMissingError,
        LLMUnavailableError,
    )

    if isinstance(exc, LLMDigestMismatchError):
        return _fail(digest_code, "the installed model digest does not equal its pin")
    if isinstance(exc, LLMModelMissingError):
        return _fail("llm_model_missing", "the pinned model is not installed")
    if isinstance(exc, LLMUnavailableError):
        return _fail("llm_unavailable", "the model server is unreachable, unsupported or unreadable")
    return _from_error(exc)


def _digest_check(p: _Probe, tag: str, digest: str, label: str, *, digest_code: str) -> dict[str, Any]:
    if p.dry:
        return _skipped(f"skipped: dry run (the {label} digest is checked against a live Ollama)")
    from wsi_ai.generation.llm_specs import LLM_SPECS
    from wsi_ai.generation.ollama_provider import verify_ollama_model

    floor = min(spec.min_ollama_version for spec in LLM_SPECS.values())
    try:
        identity = verify_ollama_model(p.host(), tag, digest, min_version=floor, timeout_s=_DIGEST_PROBE_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001
        return _ollama_failure(exc, digest_code=digest_code)
    return _ok(f"{label} {tag} digest equals its pin (server {identity.server_version})")


def _check_llm_digest(p: _Probe) -> dict[str, Any]:
    from wsi_ai.generation.llm_specs import LLM_SPECS

    spec = LLM_SPECS[next(iter(LLM_SPECS))]
    return _digest_check(p, spec.tag, spec.digest, "LLM", digest_code="llm_model_missing")


def _check_bge_m3_digest(p: _Probe) -> dict[str, Any]:
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS

    spec = EMBEDDER_SPECS["ollama:bge-m3:567m"]
    return _digest_check(p, spec.model, spec.digest, "bge-m3", digest_code="llm_model_missing")


def _check_selene_digest(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec

    spec = get_evaluator_spec(p.ctx.loaded.cfg.evaluators.judge)
    assert spec.ollama_tag is not None and spec.digest is not None
    return _digest_check(p, spec.ollama_tag, spec.digest, "judge", digest_code="evaluator_digest_mismatch")


def _check_trained_model(p: _Probe) -> dict[str, Any]:
    from wsi_ai.models.model_registry import ModelRegistry

    wanted = p.ctx.loaded.cfg.deployed_model_ids
    try:
        available = {entry.model_id for entry in ModelRegistry(p.ctx.resolved.models_dir, allow_synthetic=p.dry).available_models()}
    except Exception as exc:  # noqa: BLE001
        return _from_error(exc)
    present = [model_id for model_id in wanted if model_id in available]
    if not present:
        return _fail("upstream_missing", f"none of the {len(wanted)} deployed model ids is registered")
    return _ok(f"{len(present)} of {len(wanted)} deployed model ids registered")


def _development_slides(label_csv: Path) -> list[str]:
    """The slide ids of the label CSV that never appear under the ``test`` split (the M1 candidates, D-05)."""
    import csv

    splits: dict[str, set[str]] = {}
    with label_csv.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"slide_id", "split"} <= set(reader.fieldnames or ()):
            raise ValueError("the label CSV needs slide_id and split columns")
        for row in reader:
            splits.setdefault((row["slide_id"] or "").strip(), set()).add((row["split"] or "").strip().lower())
    return sorted(slide for slide, values in splits.items() if slide and "test" not in values)


def _check_m1_results(p: _Probe) -> dict[str, Any]:
    from wsi_ai.inference.results import list_inference_results

    wanted = set(p.ctx.loaded.cfg.deployed_model_ids)
    resolved = p.ctx.resolved
    try:
        slides = _development_slides(resolved.label_csv)
    except (OSError, ValueError) as exc:
        return _fail("internal", f"the label CSV cannot be read ({type(exc).__name__})")
    for slide in slides:
        for result in list_inference_results(resolved.processed_dir, slide):
            if result.get("model_id") in wanted:
                return _ok(f"a completed result of {result['model_id']} exists on a development slide ({len(slides)} listed)")
    return _fail("upstream_missing", f"no completed inference result of a deployed model on any of {len(slides)} development slides")


def _check_nli_runtime(p: _Probe) -> dict[str, Any]:
    from wsi_ai.runtime import paths as rt_paths

    interpreter = rt_paths.repo_root() / "experiments" / ".venv-eval" / "bin" / "python"
    label = rt_paths.relative_to_repo(interpreter)
    if interpreter.is_file() and os.access(interpreter, os.X_OK):
        return _ok(f"the eval-env interpreter {label} exists")
    return _fail("nli_runtime_missing", f"the eval-env interpreter {label} is missing; see the D-28 install steps")


def _check_evaluator_files(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.evaluator_weights import evaluator_dir, verify_evaluator_dir

    spec = get_evaluator_spec(p.ctx.loaded.cfg.evaluators.nli)
    quick = p.stage != "nli"  # the nli stage re-hashes every pinned file; other stages compare sizes only
    verification = verify_evaluator_dir(spec, evaluator_dir(spec, p.ctx.resolved.evaluators_dir), quick=quick)
    if verification.ok:
        return _ok(f"{spec.evaluator_id} {verification.status} ({'sizes' if quick else 'sha256'})")
    code = "evaluator_digest_mismatch" if verification.status == "mismatch" else "evaluator_missing"
    return _fail(code, f"{spec.evaluator_id} is {verification.status}")


def _check_nvidia_smi(p: _Probe) -> dict[str, Any]:
    if shutil.which("nvidia-smi") is None:
        return _fail("upstream_missing", "nvidia-smi is not on PATH")
    return _ok("nvidia-smi is present")


def _check_upstream_symbols(p: _Probe) -> dict[str, Any]:
    missing: list[str] = []
    wanted = STAGE_UPSTREAM[p.stage]
    for entry in wanted:
        module_name, _, attribute = entry.partition(":")
        try:
            module = importlib.import_module(module_name)
            getattr(module, attribute)
        except Exception as exc:  # noqa: BLE001 - an ImportError, an AttributeError or a native-library OSError all mean missing
            missing.append(f"{entry} ({type(exc).__name__})")
    if missing:
        return _fail("upstream_missing", "not importable: " + "; ".join(missing))
    return _ok(f"{len(wanted)} upstream symbol(s) importable")


def _check_memory(p: _Probe) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_run import require_memory

    key = STAGE_MEMORY_KEY.get(p.stage)
    if key is None:
        return _not_required("the audit loads no model")
    floor = float(getattr(p.ctx.loaded.cfg.min_free_gib, key))
    try:
        available = require_memory(floor, what=f"stage {p.stage}")
    except Exception as exc:  # noqa: BLE001
        return _from_error(exc)
    return _ok(f"{available:.1f} GiB available, the {key} floor is {floor:.1f} GiB")


_CHECKS: dict[str, Callable[[_Probe], dict[str, Any]]] = {
    "synthetic_switch": _check_synthetic_switch,
    "protocol": _check_protocol,
    "frozen_joint": _check_frozen_joint,
    "index": _check_index,
    "index_fixture_free": _check_index_fixture_free,
    "gold": _check_gold,
    "safety_suite": _check_safety_suite,
    "llm_digest": _check_llm_digest,
    "bge_m3_digest": _check_bge_m3_digest,
    "selene_digest": _check_selene_digest,
    "trained_model": _check_trained_model,
    "m1_results": _check_m1_results,
    "nli_runtime": _check_nli_runtime,
    "evaluator_files": _check_evaluator_files,
    "nvidia_smi": _check_nvidia_smi,
    "upstream_symbols": _check_upstream_symbols,
    "memory": _check_memory,
}
assert tuple(_CHECKS) == CHECK_ORDER


def required_checks(stage: str, split: str, *, dry_run: bool) -> list[str]:
    """The checks whose failure fails ``preflight`` for this stage, split and mode, in :data:`CHECK_ORDER`."""
    wanted = set(STAGE_REQUIRED[stage])
    if split == "test":
        wanted.add("frozen_joint")
    if dry_run:
        wanted &= DRY_RUN_REQUIRED
    return [name for name in CHECK_ORDER if name in wanted]


# --------------------------------------------------------------------------- preflight: machine state
def _meminfo_gib(field_name: str) -> float | None:
    try:
        with open("/proc/meminfo", encoding="ascii", errors="replace") as handle:
            for line in handle:
                if line.startswith(field_name + ":"):
                    return round(int(line.split()[1]) / (1024 * 1024), 3)
    except (OSError, ValueError, IndexError):
        return None
    return None


def _top_rss(limit: int = _TOP_RSS) -> list[dict[str, Any]]:
    """The *limit* processes with the largest ``VmRSS``, from ``/proc/<pid>/status`` (no psutil)."""
    rows: list[dict[str, Any]] = []
    try:
        names = os.listdir("/proc")
    except OSError:
        return rows
    for entry in names:
        if not entry.isdigit():
            continue
        name, rss_kib = "", None
        try:
            with open(f"/proc/{entry}/status", encoding="ascii", errors="replace") as handle:
                for line in handle:
                    if line.startswith("Name:"):
                        name = line.split(None, 1)[1].strip()[:64]
                    elif line.startswith("VmRSS:"):
                        rss_kib = int(line.split()[1])
        except (OSError, ValueError, IndexError):
            continue
        if rss_kib is not None:  # kernel threads have no VmRSS line
            rows.append({"pid": int(entry), "name": name, "rss_mib": round(rss_kib / 1024.0, 1)})
    rows.sort(key=lambda row: (-row["rss_mib"], row["pid"]))
    return rows[:limit]


def machine_state() -> dict[str, Any]:
    """MemAvailable and SwapFree in GiB and the top-5 RSS processes, all from ``/proc`` (D-11)."""
    return {
        "mem_available_gib": _meminfo_gib("MemAvailable"),
        "swap_free_gib": _meminfo_gib("SwapFree"),
        "top_rss": _top_rss(),
    }


# --------------------------------------------------------------------------- preflight: command
def run_preflight(ctx: EvalContext, *, stage: str, split: str) -> dict[str, Any]:
    """Run every D-11 check and return the ``rag-preflight/1.0`` report (nothing is written here)."""
    from wsi_ai.runtime import paths as rt_paths

    assert ctx.run is not None
    probe = _Probe(ctx=ctx, stage=stage, split=split)
    required = required_checks(stage, split, dry_run=ctx.dry_run)
    checks: dict[str, dict[str, Any]] = {}
    for name in CHECK_ORDER:
        try:
            entry = _CHECKS[name](probe)
        except Exception as exc:  # noqa: BLE001 - one broken check must not hide the others or the report
            entry = _from_error(exc)
        entry["required"] = name in required
        checks[name] = entry
    resolved_paths = ctx.resolved.absolute_strings()
    resolved_paths["knowledge_data_dir"] = str(rt_paths.knowledge_data_dir(ctx.environ).resolve())
    return {
        "schema": PREFLIGHT_SCHEMA,
        "run_id": ctx.run.run_id,
        "run_dir": str(ctx.run.run_dir),
        "cfgsha8": ctx.run.cfgsha8,
        "stage": stage,
        "split": split,
        "dry_run": ctx.dry_run,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ok": all(checks[name]["ok"] for name in required),
        "required": required,
        "checks": checks,
        "machine": machine_state(),
        "resolved_paths": resolved_paths,
    }


def cmd_preflight(args: argparse.Namespace) -> int:
    """Check the preconditions of one stage and write <run>/preflight.json (rag-preflight/1.0, git-ignored).

    One ``{ok, status, detail, error_code, required}`` entry per D-11 check: the active index verified through the Phase 11
    checks and free of fixture sources, the LLM, bge-m3 and Selene digests equal to their pins, the registered trained
    model and the M1 results, the gold set and the safety suite, the protocol (and, for ``--split test``, the freeze file with
    its joint block) committed, ``WSI_ALLOW_SYNTHETIC_CORPUS`` unset, the NLI runtime and evaluator files, nvidia-smi and the
    upstream symbols the stage imports. It also records MemAvailable, SwapFree, the top-5 RSS and every resolved absolute path.

    Every check runs and the file is always written. Only the stage's required checks decide the exit status: the first
    failing one, in check order, exits with its own D-11 code. In a dry run (the synthetic world) the digest and fixture checks
    are recorded as ``skipped: dry run`` (never as ok) and the model, M1, NLI, nvidia-smi and memory checks stay informational.
    """
    from wsi_ai.evaluation.rag_config import atomic_write_text
    from wsi_ai.evaluation.rag_run import EvalError

    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    report = run_preflight(ctx, stage=args.stage, split=args.split)
    target = ctx.run.run_dir / PREFLIGHT_FILENAME
    atomic_write_text(target, json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n")

    failing = [name for name in report["required"] if not report["checks"][name]["ok"]]
    if failing:
        first = report["checks"][failing[0]]
        others = f"; also failing: {', '.join(failing[1:])}" if len(failing) > 1 else ""
        raise EvalError(first["error_code"] or "internal", f"preflight {args.stage}: {failing[0]}: {first['detail']}{others}")
    emit_json(
        {
            "ok": True,
            "preflight": str(target),
            "stage": args.stage,
            "split": args.split,
            "dry_run": ctx.dry_run,
            "not_ok_optional": [
                name for name in CHECK_ORDER if not report["checks"][name]["required"] and report["checks"][name]["status"] == "failed"
            ],
        }
    )
    return 0
