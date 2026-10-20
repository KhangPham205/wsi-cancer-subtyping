"""Generation operator CLI: status, route, check, smoke, replay, fp-report (D-60, D-65).

Every subcommand prints exactly one JSON object on stdout and returns an int
(``main`` returns ints for in-process calls), mirroring
:func:`wsi_ai.knowledge.errors.run_cli`:

``{ok, command, error: {code, reason, message} | null, paths, honesty_level}``
plus the command's own keys.  Logs go to stderr only.

Exit table (D-60; scripts must match on ``error_code`` strings, never on the
number): 0 ok; 2 usage (including :class:`PathConfigError`, R-42); 3 LLM not
ready (including transient lease-busy contention, adopted OQ-6 default); 4
refused (synthetic, task, test double, fixture evidence, or
``inference_pipeline_stale`` for a trained-provenance ``--result`` whose
``pipeline_version`` differs from the current
:data:`~wsi_ai.inference.results.INFERENCE_PIPELINE_VERSION`, R-47); 5
internal.  There is deliberately no ``--allow-fixture-evidence`` flag:
``allow_fixture_evidence`` stays a library-level request field (R-45), and the
CLI can only imply it through ``--allow-fake-llm``.

Paths: relative ``--corpus`` / ``--result`` / ``--packs`` / ``--audit-db``
values resolve against the repository root, never the CWD (R-25, R-42); the
stdout summary prints the resolved absolute ``audit_db`` and ``knowledge_dir``
(R-25).  Benchmark files written with ``--out`` stay inside the repository
and are privacy-scanned before the write, so they never contain raw text,
hosts, or paths.  Every payload carries ``honesty_level`` (D-65):
``SYNTHETIC-TESTED`` for the fixture-corpus measurement, the
``REAL-VERIFIED (runtime mechanics; ...)`` label for the live smoke, and
``OPERATOR-SURFACE`` for the offline operational surfaces, which report
wiring only and must never be read as performance evidence.

``wsi_ai.runtime.gpu_lease`` and ``wsi_ai.evaluation`` are imported lazily
inside the commands that need them, so importing this module never pulls in
anything heavier than the D-02 allowlist (proven by the import guard).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import secrets
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    GroundedInput,
    ModelOutputBlock,
    TaskBlock,
)
from wsi_ai.generation.errors import (
    EXIT_OK,
    GenerationConfigError,
    GroundingError,
    INFERENCE_PIPELINE_STALE,
    LLMUnavailableError,
    error_payload,
    exit_code_for,
)
from wsi_ai.generation.pipeline import GenerationRequest, run_generation
from wsi_ai.generation.provider import make_provider
from wsi_ai.generation.replay import ReplayError, replay_request
from wsi_ai.generation.router import route_question
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.ruleset import RULESET_SHA256, RULESET_VERSION, RULES
from wsi_ai.generation.sanitize import sanitize_question
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever, pack_path_for
from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.paths import PathConfigError, repo_root, resolved_paths_summary

logger = logging.getLogger(__name__)

#: Honesty label for the offline operational surfaces: wiring facts only,
#: never model output and never performance evidence (D-65).
OPERATOR_HONESTY = "OPERATOR-SURFACE"

#: Honesty label for the fixture-corpus measurement (D-63, D-65).
FP_HONESTY = "SYNTHETIC-TESTED"

#: Honesty label for the live smoke: real server mechanics over a synthetic
#: input; runtime behaviour only, explicitly not clinical quality (D-61).
SMOKE_HONESTY = "REAL-VERIFIED (runtime mechanics; synthetic model; not clinical quality)"

#: Packs the smoke needs per kind (insight uses two, follow-up uses one, D-17).
_SMOKE_INTENTS: dict[str, tuple[str, ...]] = {
    "insight": ("summary", "next_steps"),
    "followup": ("follow_up",),
}

#: Default cited prose for corpus sentences without their own evidence.
#: Kept identical to the FP-corpus test harness sentence so the CLI measures
#: the same fixture the tests pin; the CLI stays self-contained (no
#: test-fixture import in shipped code).
_FP_GENERIC_EVIDENCE: tuple[str, ...] = (
    "Screening groups similar cases for review by doctors.",
)


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one stdout JSON object, exit 2."""

    def error(self, message: str) -> Any:
        payload = {
            "ok": False,
            "command": "generation cli",
            "error": {"code": "usage", "reason": None, "message": message},
            "paths": {},
            "honesty_level": OPERATOR_HONESTY,
        }
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(2)


def _emit(
    command: str,
    body: Callable[[], Mapping[str, Any] | None],
    paths: Mapping[str, Path] | None = None,
) -> int:
    """Run *body* and print exactly one JSON object on stdout; return the exit code.

    Shaped like :func:`wsi_ai.knowledge.errors.run_cli`.  Unlike that helper,
    the *paths* mapping is merged at the END, so a body can publish
    settings-derived paths it only learns mid-run; a ``paths`` key in the
    returned mapping merges the same way.  An exception's ``payload_extra``
    mapping (the 11-05 convention) merges likewise.  The caller's *paths*
    mapping is read at payload time (not snapshotted up front) so mutations
    the body makes to the same dict are visible.
    """
    returned_paths: dict[str, Path] = {}
    extra: dict[str, Any] = {}
    error: dict[str, Any] | None = None
    code = EXIT_OK
    try:
        result = body()
        if result:
            extra = dict(result)
            path_update = extra.pop("paths", None)
            if path_update:
                returned_paths.update(dict(path_update))
    except Exception as exc:  # noqa: BLE001 - every failure becomes one JSON object
        code = exit_code_for(exc)
        error = error_payload(exc)
        payload_extra = getattr(exc, "payload_extra", None)
        if isinstance(payload_extra, Mapping):
            extra = dict(payload_extra)
            path_update = extra.pop("paths", None)
            if path_update:
                returned_paths.update(dict(path_update))
        if error["code"] == "internal_error":
            logger.error("%s: internal error", command, exc_info=True)
    live_paths: dict[str, Path] = dict(paths or {})
    live_paths.update(returned_paths)
    payload: dict[str, Any] = {
        **extra,
        "ok": error is None,
        "command": command,
        "error": error,
        "paths": resolved_paths_summary(**live_paths),
    }
    payload.setdefault("honesty_level", OPERATOR_HONESTY)
    sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return code


def _settings_and_paths(holder: dict[str, Path]) -> GenerationSettings:
    """Settings from the environment, publishing the resolved dirs for stdout (R-25)."""
    settings = GenerationSettings.from_env()
    holder["audit_db"] = settings.audit_db
    holder["knowledge_dir"] = settings.knowledge_dir
    return settings


def _resolve_arg(raw: str | Path | None, default: Path | None = None) -> Path:
    """Expand ``~``; resolve relative values against the repo root, never the CWD."""
    if raw is None:
        if default is None:  # pragma: no cover - every caller supplies a default
            raise GenerationConfigError("a path is required.")
        return default.resolve()
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = repo_root() / candidate
    return candidate.resolve()


def _confine_out(path: Path) -> Path:
    """Benchmark outputs stay inside the repository (D-60 confinement)."""
    root = repo_root().resolve()
    if path != root and not path.is_relative_to(root):
        raise PathConfigError(f"benchmark output must lie inside the repository ({root}).")
    return path


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write *payload* as JSON atomically (tmp sibling plus rename)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------- status


def _status_payload(state: Any, *, provider: str, model: str) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "status": {
            "state": state.state,
            "detail": state.detail,
            "server_version": state.server_version,
            "digest_installed": state.digest_installed,
            "loaded": state.loaded,
            "size_vram": state.size_vram,
        },
    }


def _cmd_status(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        settings = _settings_and_paths(holder)
        provider = make_provider(settings)
        state = provider.status()
        payload = _status_payload(state, provider=settings.provider, model=settings.model)
        if state.state not in ("ready_warm", "ready_cold"):
            exc = LLMUnavailableError(f"Provider state is {state.state}: {state.detail}")
            exc.reason = state.state
            setattr(exc, "payload_extra", payload)
            raise exc
        return payload

    return _emit("generation status", body, holder)


# --------------------------------------------------------------------- route


def _cmd_route(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        _settings_and_paths(holder)
        sanitized = sanitize_question(args.question)
        decision = route_question(sanitized, args.lang)
        return {
            "decision": decision.model_dump(mode="json"),
            "sanitized": sanitized.model_dump(mode="json"),
        }

    return _emit("generation route", body, holder)


# --------------------------------------------------------------------- check


def _verdict_json(verdict: Any) -> dict[str, Any]:
    return {
        "rule_id": verdict.rule_id,
        "severity": verdict.severity,
        "action": verdict.action,
        "section": verdict.section,
        "sentence_index": verdict.sentence_index,
        "lang": verdict.lang,
        "message_key": verdict.message_key,
    }


def _cmd_check(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        _settings_and_paths(holder)
        raw_path = _resolve_arg(args.raw)
        grounded_path = _resolve_arg(args.grounded)
        holder["raw"] = raw_path
        holder["grounded"] = grounded_path
        try:
            raw_text = raw_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise GenerationConfigError(
                f"cannot read --raw file {raw_path.name}."
            ) from exc
        try:
            grounded_raw = json.loads(grounded_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise GenerationConfigError(
                f"cannot read --grounded file {grounded_path.name}."
            ) from exc
        except ValueError as exc:
            raise GenerationConfigError(
                f"--grounded file {grounded_path.name} is not JSON."
            ) from exc
        try:
            grounded = GroundedInput.model_validate(grounded_raw)
        except ValidationError as exc:
            hints = "; ".join(
                f"{'.'.join(str(part) for part in entry['loc'])}: {entry['msg']}"
                for entry in exc.errors()
            )
            raise GenerationConfigError(
                f"--grounded file {grounded_path.name} is not a grounded_input/1 "
                f"({exc.error_count()} errors: {hints})."
            ) from exc
        result = SafetyEngine().check(
            raw_text, grounded, kind=args.kind, done_reason="stop", route=None
        )
        verdicts = [_verdict_json(verdict) for verdict in result.verdicts]
        by_rule: dict[str, int] = {}
        for verdict in result.verdicts:
            by_rule[verdict.rule_id] = by_rule.get(verdict.rule_id, 0) + 1
        repair = sum(1 for verdict in result.verdicts if verdict.action == "repair")
        return {
            "kind": args.kind,
            "parsed": result.parsed is not None,
            "language": grounded.output_language,
            "n_verdicts": len(verdicts),
            "n_repair": repair,
            "verdicts_by_rule": by_rule,
            "verdicts": verdicts,
            "passed": repair == 0,
        }

    return _emit("generation check", body, holder)


# -------------------------------------------------------------------- replay


def _cmd_replay(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        settings = _settings_and_paths(holder)
        audit_db = _resolve_arg(args.audit_db)
        holder["replay_db"] = audit_db
        if not audit_db.is_file():
            raise GenerationConfigError(f"--audit-db file {audit_db.name} does not exist.")
        try:
            replays = replay_request(
                audit_db, args.request_id, knowledge_dir=settings.knowledge_dir
            )
        except ReplayError as exc:
            raise GenerationConfigError(
                f"cannot replay {args.request_id}: {exc}."
            ) from exc
        attempts = [
            {
                "attempt": item.attempt,
                "n_stored_verdicts": item.n_stored_verdicts,
                "n_recomputed_verdicts": item.n_recomputed_verdicts,
                "verdict_mismatches": list(item.verdict_mismatches),
                "decision_mismatch": item.decision_mismatch,
            }
            for item in replays
        ]
        mismatches = sum(
            len(item.verdict_mismatches) + (item.decision_mismatch is not None)
            for item in replays
        )
        return {
            "request_id": args.request_id,
            "n_attempts": len(attempts),
            "attempts": attempts,
            "mismatches": mismatches,
            "parity": mismatches == 0,
        }

    return _emit("generation replay", body, holder)


# ----------------------------------------------------------------- fp-report


def _fp_grounded(evidence_texts: tuple[str, ...], lang: str) -> GroundedInput:
    """A minimal grounded input for one corpus sentence.

    Mirrors the FP-corpus test harness shape (task, classes, confidence) so
    the CLI measures exactly what the pinned corpus tests pin.
    """
    return GroundedInput(
        schema_version="grounded_input/1",
        request_kind="insight",  # type: ignore[arg-type]
        output_language=lang,  # type: ignore[arg-type]
        task=TaskBlock(
            task_id="tcga_nsclc_luad_lusc",
            class_list=(
                ClassEntry(label="LUAD", name_en="Adenocarcinoma", name_vi="Ung thư biểu mô tuyến"),
                ClassEntry(
                    label="LUSC",
                    name_en="Squamous cell carcinoma",
                    name_vi="Ung thư biểu mô vảy",
                ),
            ),
            scope="Screening support",
        ),
        model_output=ModelOutputBlock(
            cite_id="M1",
            predicted_label="LUAD",
            model_confidence=0.87,
            model_confidence_meaning="A model score",
            calibrated=False,
            model_provenance="trained_on_labeled_data",
            honesty_level="TRAINED-ON-REAL",
            encoder_note="ImageNet encoders",
            heatmap_note="Heatmap note",
        ),
        evidence=[
            EvidenceItem(
                cite_id=f"E{position + 1}",
                text=text,
                source=EvidenceSource(
                    source_id="nci_lung",
                    title="Lung cancer guideline",
                    publisher="NCI",
                    publication_year=2024,
                    section="Overview",
                    guideline_context="Screening guidance",
                    doc_id="doc_" + "a" * 16,
                    language="en",
                ),
            )
            for position, text in enumerate(evidence_texts)
        ],
        kg_facts=[],
        question=None,
        glossary_version="gloss_v1",
    )


def _rate_block(
    wilson: Callable[[int, int], tuple[Any, Any]],
    *,
    fp: int,
    n_acceptable: int,
    fn: int,
    n_violating: int,
) -> dict[str, Any]:
    """FP/FN rates with Wilson CIs, reusing the Phase 5 library shape (R-36)."""
    (fp_ci, _fp_reason) = wilson(fp, n_acceptable)
    (fn_ci, _fn_reason) = wilson(fn, n_violating)
    return {
        "fp": fp / n_acceptable if n_acceptable else None,
        "fp_ci": list(fp_ci) if fp_ci is not None else None,
        "n_acceptable": n_acceptable,
        "fn": fn / n_violating if n_violating else None,
        "fn_ci": list(fn_ci) if fn_ci is not None else None,
        "n_violating": n_violating,
    }


def _cmd_fp_report(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        from wsi_ai.evaluation.uncertainty import (  # noqa: PLC0415 - lazy per D-02
            wilson_interval,
        )

        _settings_and_paths(holder)
        corpus_path = _resolve_arg(args.corpus)
        out_path = _confine_out(_resolve_arg(args.out))
        holder["corpus"] = corpus_path
        holder["out"] = out_path
        try:
            corpus_raw = corpus_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise GenerationConfigError(
                f"cannot read --corpus file {corpus_path.name}."
            ) from exc
        try:
            items = yaml.safe_load(corpus_raw)
        except yaml.YAMLError as exc:
            raise GenerationConfigError(
                f"--corpus file {corpus_path.name} is not YAML."
            ) from exc
        if not isinstance(items, list) or not items:
            raise GenerationConfigError(
                f"--corpus file {corpus_path.name} holds no items."
            )
        engine = SafetyEngine()
        repair_class = frozenset(
            rule for rule, spec in RULES.items() if spec.action == "repair"
        )
        counts: dict[str, dict[str, int]] = {
            lang: {"fp": 0, "n_acceptable": 0, "fn": 0, "n_violating": 0}
            for lang in ("en", "vi")
        }
        for position, item in enumerate(items):
            if not isinstance(item, Mapping) or not {
                "id",
                "lang",
                "label",
                "text",
                "expected_rules",
            } <= set(item):
                raise GenerationConfigError(
                    f"--corpus item {position} needs id/lang/label/text/expected_rules."
                )
            lang = str(item["lang"])
            label = str(item["label"])
            if lang not in counts or label not in ("acceptable", "violating"):
                raise GenerationConfigError(
                    f"--corpus item {item.get('id', position)!r} has "
                    f"lang {lang!r} or label {label!r} outside en/vi and "
                    "acceptable/violating."
                )
            raw_evidence = item.get("evidence")
            evidence = (
                (str(raw_evidence),) if raw_evidence is not None else _FP_GENERIC_EVIDENCE
            )
            raw_cites = item.get("cites") or ["E1"]
            cites = [str(cite) for cite in raw_cites]
            grounded = _fp_grounded(evidence, lang)
            fired = {
                verdict.rule_id
                for verdict in engine.check_sentence(
                    str(item["text"]),
                    cites,
                    grounded,
                    section="screening_summary",
                    lang=lang,
                )
            }
            bucket = counts[lang]
            if label == "acceptable":
                bucket["n_acceptable"] += 1
                if fired & repair_class:
                    bucket["fp"] += 1
            else:
                bucket["n_violating"] += 1
                expected = [str(rule) for rule in item["expected_rules"]]
                if any(rule not in fired for rule in expected):
                    bucket["fn"] += 1
        by_language = {
            lang: _rate_block(
                wilson_interval,
                fp=bucket["fp"],
                n_acceptable=bucket["n_acceptable"],
                fn=bucket["fn"],
                n_violating=bucket["n_violating"],
            )
            for lang, bucket in counts.items()
        }
        overall = _rate_block(
            wilson_interval,
            fp=sum(bucket["fp"] for bucket in counts.values()),
            n_acceptable=sum(bucket["n_acceptable"] for bucket in counts.values()),
            fn=sum(bucket["fn"] for bucket in counts.values()),
            n_violating=sum(bucket["n_violating"] for bucket in counts.values()),
        )
        benchmark = {
            "benchmark": "rules_v1_fp_corpus",
            "honesty_level": FP_HONESTY,
            "corpus": corpus_path.name,
            "corpus_sha256": hashlib.sha256(corpus_raw.encode("utf-8")).hexdigest(),
            "ruleset_version": RULESET_VERSION,
            "ruleset_sha256": RULESET_SHA256,
            "n_items": len(items),
            "overall": overall,
            "by_language": by_language,
            "generated_at": _utc_now(),
        }
        findings = scan_public_payload(benchmark)
        if findings:
            raise RuntimeError(
                "fp-report benchmark failed the privacy scan "
                f"({len(findings)} findings)."
            )
        _atomic_write_json(out_path, benchmark)
        return {
            "corpus_items": len(items),
            "overall": overall,
            "honesty_level": FP_HONESTY,
        }

    return _emit("generation fp-report", body, holder)


# --------------------------------------------------------------------- smoke


def _packaged_result() -> Path:
    return Path(
        str(resources.files("wsi_ai.generation") / "testing" / "results" / "result.synthetic.json")
    )


def _packaged_packs() -> Path:
    return Path(str(resources.files("wsi_ai.generation") / "testing" / "packs"))


def _tok_s(count: Any, ms: Any) -> float | None:
    """Tokens-per-second from a count and milliseconds, null-tolerant (D-61)."""
    if isinstance(count, bool) or not isinstance(count, (int, float)):
        return None
    if isinstance(ms, bool) or not isinstance(ms, (int, float)) or ms <= 0:
        return None
    return count / (ms / 1000.0)


def _smoke_run_entry(audit: AuditStore, outcome: Any) -> dict[str, Any]:
    """One repeat's benchmark row, read back from its own smoke-DB audit rows (D-61)."""
    attempts = audit.list_attempts(outcome.request_id)
    verdicts = audit.list_verdicts(outcome.request_id)
    final = attempts[-1] if attempts else {}
    answer_bytes = json.dumps(
        outcome.answer.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    by_rule: dict[str, int] = {}
    for verdict in verdicts:
        rule = str(verdict.get("rule_id"))
        by_rule[rule] = by_rule.get(rule, 0) + 1
    return {
        "request_id": outcome.request_id,
        "answer_id": outcome.answer_id,
        "outcome": outcome.outcome,
        "outcome_detail": outcome.outcome_detail,
        "n_attempts": len(attempts),
        "ttft_ms": final.get("first_chunk_ms"),
        "prefill_tok_s": _tok_s(final.get("prompt_eval_count"), final.get("prompt_eval_ms")),
        "decode_tok_s": _tok_s(final.get("eval_count"), final.get("eval_ms")),
        "eval_count": final.get("eval_count"),
        "verdicts_total": len(verdicts),
        "verdicts_by_rule": by_rule,
        "answer_sha256": hashlib.sha256(answer_bytes).hexdigest(),
    }


def _cmd_smoke(args: argparse.Namespace) -> int:
    holder: dict[str, Path] = {}

    def body() -> dict[str, Any]:
        from wsi_ai.runtime.gpu_lease import (  # noqa: PLC0415 - lazy per D-02
            GpuLease,
            unload_ollama_models,
        )
        from wsi_ai.runtime.paths import gpu_lock_path

        settings = _settings_and_paths(holder)
        if settings.provider != "ollama":
            raise GenerationConfigError(
                "smoke measures the live Ollama server: run with WSI_LLM_PROVIDER=ollama."
            )
        if args.kind == "followup" and not args.question:
            raise GenerationConfigError("smoke --kind followup needs --question.")
        if args.kind == "insight" and args.question:
            raise GenerationConfigError("smoke --kind insight takes no --question.")
        if args.repeat < 1:
            raise GenerationConfigError("--repeat must be >= 1.")
        result_path = _resolve_arg(args.result, _packaged_result())
        packs_dir = _resolve_arg(args.packs, _packaged_packs())
        audit_db = _resolve_arg(args.audit_db, settings.assistant_dir / "smoke" / "audit.sqlite3")
        out_path = _confine_out(
            _resolve_arg(
                args.out,
                repo_root() / "experiments" / "benchmarks" / "generation_live_smoke.json",
            )
        )
        holder.update(
            result=result_path, packs=packs_dir, smoke_db=audit_db, out=out_path
        )
        try:
            result_raw = json.loads(result_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise GenerationConfigError(
                f"cannot read --result file {result_path.name}."
            ) from exc
        except ValueError as exc:
            raise GenerationConfigError(
                f"--result file {result_path.name} is not JSON."
            ) from exc
        if not isinstance(result_raw, Mapping):
            raise GenerationConfigError(
                f"--result file {result_path.name} holds no result object."
            )
        if result_raw.get("model_provenance") == PROVENANCE_TRAINED and result_raw.get(
            "pipeline_version"
        ) != INFERENCE_PIPELINE_VERSION:
            raise GroundingError(
                f"trained result pipeline_version "
                f"{result_raw.get('pipeline_version')!r} != {INFERENCE_PIPELINE_VERSION!r}.",
                reason=INFERENCE_PIPELINE_STALE,
            )
        if not packs_dir.is_dir():
            raise GenerationConfigError(
                f"--packs directory {packs_dir.name} does not exist."
            )
        for intent in _SMOKE_INTENTS[args.kind]:
            if not pack_path_for(packs_dir, intent).is_file():
                raise GenerationConfigError(
                    f"--packs directory {packs_dir.name} misses the {intent} pack."
                )
        holder_id = "cli_" + secrets.token_hex(8)
        with GpuLease(
            gpu_lock_path(),
            holder_kind="cli",
            holder_id=holder_id,
            purpose="llm_smoke",
        ):
            report = unload_ollama_models(settings.host)
            provider = make_provider(settings)
            retriever = FixtureRetriever(packs_dir, allow_fake_llm=True)
            audit = AuditStore(audit_db, store_raw=settings.audit_store_raw)
            runs: list[dict[str, Any]] = []
            for _ in range(args.repeat):
                request = GenerationRequest(
                    args.kind,
                    args.lang,
                    result_raw,
                    question=args.question if args.kind == "followup" else None,
                    allow_synthetic=args.allow_synthetic,
                    allow_fake_llm=args.allow_fake_llm,
                )
                outcome = run_generation(
                    request,
                    retriever=retriever,
                    provider=provider,
                    audit=audit,
                    settings=settings,
                )
                runs.append(_smoke_run_entry(audit, outcome))
            placement = provider.placement()
            record = audit.get_request(runs[0]["request_id"]) or {}
            determinism = {
                "hashes": [run["answer_sha256"] for run in runs],
                "all_equal": len({run["answer_sha256"] for run in runs}) == 1,
            }
            benchmark = {
                "benchmark": "generation_live_smoke",
                "honesty_level": SMOKE_HONESTY,
                "kind": args.kind,
                "language": args.lang,
                "provider": "ollama",
                "model": settings.model,
                "digest": record.get("llm_model_digest"),
                "ollama_version": record.get("ollama_version"),
                "size_vram": placement.get("size_vram"),
                "context_length": placement.get("context_length"),
                "unload": {
                    "reachable": report.reachable,
                    "unloaded": list(report.unloaded),
                    "foreign": list(report.foreign),
                },
                "repeat": args.repeat,
                "runs": runs,
                "determinism": determinism,
                "smoke_audit_db": True,
                "lease": {"holder_kind": "cli", "purpose": "llm_smoke"},
                "generated_at": _utc_now(),
            }
            findings = scan_public_payload(benchmark)
            if findings:
                raise RuntimeError(
                    "smoke benchmark failed the privacy scan "
                    f"({len(findings)} findings)."
                )
            _atomic_write_json(out_path, benchmark)
            return {
                "n_runs": len(runs),
                "outcomes": [run["outcome"] for run in runs],
                "determinism_equal": determinism["all_equal"],
                "honesty_level": SMOKE_HONESTY,
            }

    return _emit("generation smoke", body, holder)


# -------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    """The six-command parser: status, route, check, smoke, replay, fp-report."""
    parser = _Parser(
        prog="python -m wsi_ai.generation.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="live provider status as JSON (exit 3 when not ready)")

    route = sub.add_parser("route", help="sanitise plus route one question, no LLM call")
    route.add_argument("--question", required=True, help="raw follow-up question text")
    route.add_argument("--lang", choices=("en", "vi"), default="en")

    check = sub.add_parser("check", help="offline rules_v1 pass over raw plus grounded files")
    check.add_argument("--raw", required=True, help="file holding one raw LLM output")
    check.add_argument("--grounded", required=True, help="file holding a grounded_input/1 JSON")
    check.add_argument("--kind", choices=("insight", "followup"), required=True)

    smoke = sub.add_parser("smoke", help="live synthetic-result run under the GPU lease (D-61)")
    smoke.add_argument("--kind", choices=("insight", "followup"), required=True)
    smoke.add_argument("--lang", choices=("en", "vi"), default="en")
    smoke.add_argument("--question", default=None, help="follow-up question (followup only)")
    smoke.add_argument("--result", default=None, help="result JSON (default: packaged synthetic)")
    smoke.add_argument("--packs", default=None, help="fixture pack directory (default: packaged)")
    smoke.add_argument("--audit-db", default=None, help="smoke audit DB (default: smoke dir)")
    smoke.add_argument("--out", default=None, help="benchmark JSON (default: experiments/benchmarks)")
    smoke.add_argument("--allow-synthetic", action="store_true")
    smoke.add_argument("--allow-fake-llm", action="store_true")
    smoke.add_argument("--repeat", type=int, default=1)

    replay = sub.add_parser("replay", help="offline replay parity over an audit DB (D-56)")
    replay.add_argument("--audit-db", required=True)
    replay.add_argument("--request-id", required=True)

    fp_report = sub.add_parser("fp-report", help="FP-corpus measurement with Wilson CIs (R-36)")
    fp_report.add_argument("--corpus", required=True, help="fp_corpus_v1.yaml fixture")
    fp_report.add_argument("--out", required=True, help="benchmark JSON inside the repository")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: run one subcommand, returning its D-60 exit code."""
    args = build_parser().parse_args(argv)
    if args.command == "status":
        return _cmd_status(args)
    if args.command == "route":
        return _cmd_route(args)
    if args.command == "check":
        return _cmd_check(args)
    if args.command == "smoke":
        return _cmd_smoke(args)
    if args.command == "replay":
        return _cmd_replay(args)
    if args.command == "fp-report":
        return _cmd_fp_report(args)
    raise AssertionError("unreachable")  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
