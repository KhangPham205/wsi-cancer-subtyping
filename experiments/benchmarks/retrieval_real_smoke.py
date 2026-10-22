"""REAL-VERIFIED retrieval-mechanics smoke (Phase 12, D-44; RET-03 R slice).

Runs the decision_eligible set — every dev gold follow-up (EN/VI) plus the
frozen dev report group at calibrated 0.9 — ``--repeat`` times in fresh
processes, plus mechanics_only configs (the other label x band combinations)
and both SC-1 commands through the knowledge CLI, then writes a hashes-only
record to ``--out``.

Honesty: this script makes no retrieval-quality claim (that belongs to
Phase 17). The committed JSON carries qids, configuration tags, chunk_ids,
E-keys, source_ids, statuses, reason codes, counts, hashes and timings only —
never chunk text, quotes or question text (T-12-24; ``scan_for_text`` fails
the run closed before writing). Full packs land under git-ignored
``experiments/runs/``. Test-split qids are never run (T-12-25): ``--split
test`` is refused, and the tau sanity exception counts decision_eligible runs
only — mechanics_only outcomes (and any synthetic run) can never trigger or
justify a parameter change.

Exit codes: 0 ok; 2 usage or refused (test split, gold not frozen, text scan
violation); 3 index unavailable/incompatible; 4 embed/LLM or lease failure;
5 internal error (including plan-hash inequality on real runs).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "retrieval-real-smoke/1.0"
HONESTY_REAL = "REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED (synthetic index; not evidence)"

TAU_FLOOR = 0.20
TAU_STEP = 0.05

TASK_ID = "tcga_nsclc_luad_lusc"
REPORT_CONFIDENCE = 0.9

#: Keys that must never appear in the committed smoke JSON (T-12-24).
_FORBIDDEN_KEYS = frozenset(
    {"text", "question", "quote", "excerpt", "chunk_text", "span", "nugget"}
)

#: Longest string value the committed JSON may hold (64-hex hashes and the
#: ``provider:model@sha256:…`` id fit; corpus text never does).
_MAX_STRING_LEN = 200


# --------------------------------------------------------------------------
# pure helpers (import-light; unit-tested without an index or Ollama)
# --------------------------------------------------------------------------

def utcnow() -> str:
    """Current UTC time in ISO-8601 ``Z`` form."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    return sha256_hex(Path(path).read_bytes())


def dev_follow_ups(gold: object) -> list[object]:
    """Every dev-split Q&A item (the 36 EN/VI follow-ups), ordered by qid."""
    items = getattr(gold, "items", ())
    dev = [
        item
        for item in items
        if getattr(item, "split", None) == "dev"
        and "follow_up" in tuple(getattr(item, "retrieval_intents", ()) or ())
    ]
    return sorted(dev, key=lambda item: getattr(item, "qid", ""))


def dev_report_group(gold: object, manifest: dict) -> tuple[str, str]:
    """The single frozen dev report group as ``(group_id, label)`` (D-44)."""
    split = manifest.get("split", {}) if isinstance(manifest, dict) else {}
    dev_groups = [name for name in split.get("dev_groups", []) if "g-report-" in name]
    if len(dev_groups) != 1:
        raise ValueError(f"expected exactly one dev report group, found {dev_groups}")
    group_id = dev_groups[0]
    for group in getattr(gold, "groups", ()):
        if getattr(group, "group_id", None) == group_id:
            return group_id, getattr(group, "label")
    raise ValueError(f"dev report group {group_id} has no group row")


def mechanics_configs() -> list[dict[str, object]]:
    """The six mechanics_only label x band configs (D-44; never decision evidence)."""
    configs: list[dict[str, object]] = []
    for label, intent, confidence in [
        ("LUAD", "summary", 0.9),
        ("LUAD", "next_steps", 0.9),
        ("LUAD", "summary", 0.6),
        ("LUAD", "next_steps", 0.6),
        ("LUSC", "summary", 0.6),
        ("LUSC", "next_steps", 0.6),
    ]:
        configs.append({"label": label, "intent": intent, "confidence": confidence})
    return configs


def summarise_drops(dropped: object) -> dict[str, dict[str, int]]:
    """Count ``dropped`` rows by stage then reason code (counts only)."""
    summary: dict[str, dict[str, int]] = {}
    if not isinstance(dropped, list):
        return summary
    for row in dropped:
        if not isinstance(row, dict):
            continue
        stage = str(row.get("stage", "unknown"))
        reason = str(row.get("reason", "unknown"))
        summary.setdefault(stage, {}).setdefault(reason, 0)
        summary[stage][reason] += 1
    return summary


def evaluate_tau_trigger(repeats: list[dict[str, object]]) -> dict[str, object]:
    """The D-44 tau sanity rule over decision_eligible repeats only.

    One repeat triggers when more than half of its dev follow-ups, or either
    pack of the dev report group, comes back ``insufficient_evidence``. The
    rule fires on a strict majority of repeats. Mechanics_only outcomes and
    synthetic runs are never inputs to this function.
    """
    per_repeat: list[dict[str, object]] = []
    triggers = 0
    for repeat in repeats:
        follow_ups = repeat.get("follow_ups", [])
        reports = repeat.get("report_packs", [])
        assert isinstance(follow_ups, list) and isinstance(reports, list)
        insufficient_fu = sum(1 for pack in follow_ups if pack.get("status") == "insufficient_evidence")
        insufficient_rep = sum(1 for pack in reports if pack.get("status") == "insufficient_evidence")
        triggered = (insufficient_fu > len(follow_ups) / 2) or (insufficient_rep > 0)
        triggers += bool(triggered)
        per_repeat.append(
            {
                "follow_ups": len(follow_ups),
                "insufficient_follow_ups": insufficient_fu,
                "report_packs": len(reports),
                "insufficient_report_packs": insufficient_rep,
                "triggered": bool(triggered),
            }
        )
    fired = triggers > len(repeats) / 2 if repeats else False
    return {
        "fired": bool(fired),
        "triggering_repeats": triggers,
        "n_repeats": len(repeats),
        "per_repeat": per_repeat,
        "rule": "majority of decision_eligible repeats: >50% dev follow-ups or any dev report pack insufficient",
        "tau_floor": TAU_FLOOR,
        "tau_step": TAU_STEP,
    }


def scan_for_text(obj: object, *, path: str = "$") -> list[str]:
    """Fail-closed T-12-24 scan: forbidden keys or over-long strings."""
    violations: list[str] = []

    def _walk(node: object, where: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _FORBIDDEN_KEYS:
                    violations.append(f"{where}.{key}: forbidden key")
                _walk(value, f"{where}.{key}")
        elif isinstance(node, list):
            for position, value in enumerate(node):
                _walk(value, f"{where}[{position}]")
        elif isinstance(node, str):
            if len(node) > _MAX_STRING_LEN:
                violations.append(f"{where}: string of {len(node)} chars exceeds {_MAX_STRING_LEN}")

    _walk(obj, path)
    return violations


# --------------------------------------------------------------------------
# index-bound helpers (heavy imports stay inside functions)
# --------------------------------------------------------------------------

def _resolve_dir(value: str | None) -> Path | None:
    if value is None:
        return None
    from wsi_ai.retrieval.config import resolve_dir_flag

    return resolve_dir_flag(value)


def _open_index(index_id: str | None, indexes_dir: Path | None, knowledge_dir: Path | None) -> object:
    import os as _os

    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.index import open_rag_index

    keywords: dict[str, object] = {}
    if indexes_dir is not None:
        keywords["indexes_dir"] = indexes_dir
    if knowledge_dir is not None:
        keywords["knowledge_dir"] = knowledge_dir
    settings = RetrievalSettings.from_env(_os.environ, **keywords)  # type: ignore[arg-type]
    return open_rag_index(settings, index_id)


def _recheck_delivered(pack: dict, index: object) -> tuple[int, int]:
    """Offline hash-chain re-check over the delivered items (D-44).

    Recomputes, from the stored index rows, the text sha and the
    content-addressed chunk id for every delivered chunk. Returns
    ``(checked, passed)``.
    """
    from wsi_ai.retrieval import knowledge_io

    by_chunk_id = getattr(index, "by_chunk_id", {})
    checked = 0
    passed = 0
    for item in pack.get("items", []):
        if not isinstance(item, dict):
            continue
        checked += 1
        metadata = item.get("metadata", {})
        if not isinstance(metadata, dict):
            continue
        row_position = by_chunk_id.get(item.get("chunk_id"))
        chunks = getattr(index, "chunks", [])
        row = chunks[row_position] if isinstance(row_position, int) and 0 <= row_position < len(chunks) else None
        dump = row.model_dump(mode="json") if hasattr(row, "model_dump") else dict(row or {})
        if not isinstance(dump, dict):
            continue
        try:
            text = item.get("text", "")
            if sha256_hex(text.encode("utf-8")) != metadata.get("text_sha256"):
                continue
            if sha256_hex(text.encode("utf-8")) != dump.get("text_sha256"):
                continue
            dup_index = int(dump.get("dup_index", 1))
            expected = knowledge_io.compute_chunk_id(
                dump.get("source_id"), dump.get("section_path"), dump.get("text"), dup_index
            )
            if expected != item.get("chunk_id"):
                continue
            if dump.get("source_id") != metadata.get("source_id"):
                continue
            if dump.get("source_version") != metadata.get("source_version"):
                continue
            passed += 1
        except (TypeError, ValueError, AttributeError):
            continue
    return checked, passed


def _record_pack(
    pack: dict, *, kind: str, ref: str, index: object
) -> dict[str, object]:
    """The hashes-only record for one delivered pack (no text retained)."""
    from wsi_ai.retrieval.evidence_pack import assert_backed_facts

    try:
        assert_backed_facts(pack)
        backed_facts_ok = True
    except Exception:  # noqa: BLE001 — any invariant failure is recorded, not raised
        backed_facts_ok = False
    checked, passed = _recheck_delivered(pack, index)
    e_keys: dict[str, dict[str, str]] = {}
    for item in pack.get("items", []):
        if isinstance(item, dict) and isinstance(item.get("key"), str):
            metadata = item.get("metadata", {})
            e_keys[item["key"]] = {
                "chunk_id": str(item.get("chunk_id", "")),
                "source_id": str(metadata.get("source_id", "")) if isinstance(metadata, dict) else "",
            }
    timings = pack.get("timings_ms", {})
    return {
        "kind": kind,
        "ref": ref,
        "status": pack.get("status"),
        "status_reason": pack.get("status_reason"),
        "plan_sha256": pack.get("plan_sha256"),
        "content_sha256": pack.get("content_sha256"),
        "n_items": len(pack.get("items", [])),
        "e_keys": e_keys,
        "drops": summarise_drops(pack.get("dropped", [])),
        "provenance_recheck": {
            "checked": checked,
            "passed": passed,
            "rate": (passed / checked) if checked else 1.0,
        },
        "backed_facts_ok": backed_facts_ok,
        "timings_ms": dict(timings) if isinstance(timings, dict) else {},
    }


def _run_child(args: argparse.Namespace) -> int:
    """One fresh-process decision_eligible repeat; the record goes to stdout."""
    import json as _json

    from wsi_ai.evaluation.gold import GoldError, load_gold_set
    from wsi_ai.retrieval.config import RetrieverConfig
    from wsi_ai.retrieval.evidence_pack import dump_pack
    from wsi_ai.retrieval.request import ConfidenceInput, RetrievalRequest
    from wsi_ai.retrieval.retriever import GraphRAGRetriever

    try:
        gold = load_gold_set(args.gold_dir)
    except GoldError as exc:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_invalid", "problems": exc.problems[:3]}}) + "\n")
        return 2
    try:
        index = _open_index(args.index_id, _resolve_dir(args.indexes_dir), _resolve_dir(args.knowledge_dir))
    except Exception as exc:  # noqa: BLE001 — open failures are exit 3 with the class name
        reason = getattr(exc, "reason", None) or type(exc).__name__
        sys.stdout.write(_json.dumps({"error": {"code": "index_open_failed", "reason": reason}}) + "\n")
        return 3
    synthetic = bool(getattr(index, "synthetic", False))
    manifest_path = Path(args.gold_dir) / "manifest.json"
    try:
        manifest = _json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        manifest = {}
    if not synthetic and not (isinstance(manifest, dict) and manifest.get("frozen_at")):
        sys.stdout.write(_json.dumps({"error": {"code": "gold_not_frozen", "reason": "gold_not_frozen"}}) + "\n")
        return 2
    try:
        group_id, label = dev_report_group(gold, manifest if isinstance(manifest, dict) else {})
    except ValueError as exc:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_invalid", "reason": str(exc)}}) + "\n")
        return 2
    follow_ups = dev_follow_ups(gold)

    config = RetrieverConfig()
    try:
        retriever = GraphRAGRetriever(index, _child_embedder(index), config=config)
    except Exception as exc:  # noqa: BLE001 — embedder failures are exit 4
        reason = getattr(exc, "reason", None) or type(exc).__name__
        sys.stdout.write(_json.dumps({"error": {"code": "embedder_failed", "reason": reason}}) + "\n")
        return 4

    pack_dir = Path(args.pack_dir) / f"repeat-{args.child}" if args.pack_dir else None
    if pack_dir is not None:
        pack_dir.mkdir(parents=True, exist_ok=True)

    follow_records: list[dict[str, object]] = []
    for item in follow_ups:
        req = RetrievalRequest(
            task_id=TASK_ID,
            predicted_label=item.label,
            intent="follow_up",
            question=item.question,
            confidence=None,
            output_language=item.lang,  # type: ignore[arg-type]
        )
        try:
            pack, _ = retriever.retrieve_with_trace(req)
        except Exception as exc:  # noqa: BLE001 — retrieval-time failures are exit 4/5
            reason = getattr(exc, "reason", None) or type(exc).__name__
            sys.stdout.write(_json.dumps({"error": {"code": "retrieval_failed", "reason": reason}}) + "\n")
            return 5 if "internal" in type(exc).__name__.lower() else 4
        dumped = dump_pack(pack)
        if pack_dir is not None:
            (pack_dir / f"{item.qid}.json").write_bytes(_canonical(dumped) + b"\n")
        follow_records.append(_record_pack(dumped, kind="follow_up", ref=item.qid, index=index))

    report_records: list[dict[str, object]] = []
    for intent in ("summary", "next_steps"):
        req = RetrievalRequest(
            task_id=TASK_ID,
            predicted_label=label,
            intent=intent,  # type: ignore[arg-type]
            question=None,
            confidence=ConfidenceInput(value=REPORT_CONFIDENCE, calibrated=True),
            output_language="en",
        )
        try:
            pack, _ = retriever.retrieve_with_trace(req)
        except Exception as exc:  # noqa: BLE001 — see above
            reason = getattr(exc, "reason", None) or type(exc).__name__
            sys.stdout.write(_json.dumps({"error": {"code": "retrieval_failed", "reason": reason}}) + "\n")
            return 5 if "internal" in type(exc).__name__.lower() else 4
        dumped = dump_pack(pack)
        if pack_dir is not None:
            (pack_dir / f"report-{label.lower()}-{intent}.json").write_bytes(_canonical(dumped) + b"\n")
        report_records.append(
            _record_pack(dumped, kind="report", ref=f"report:{label}:{intent}:conf0.9cal", index=index)
        )

    sys.stdout.write(
        _json.dumps(
            {
                "repeat_index": args.child,
                "report_group": group_id,
                "report_label": label,
                "tau_used": config.similarity_floor,
                "index_identity": retriever.index_identity(),
                "follow_ups": follow_records,
                "report_packs": report_records,
            }
        )
        + "\n"
    )
    return 0


def _child_embedder(index: object) -> object:
    """The pinned query embedder for a smoke child (D-23, same as the CLI)."""
    import os as _os

    from wsi_ai.retrieval.embedding import make_query_embedder
    from wsi_ai.retrieval.config import RetrievalSettings

    settings = RetrievalSettings.from_env(_os.environ)
    manifest = getattr(index, "manifest", None)
    mapping = getattr(manifest, "embedder", None)
    if not isinstance(mapping, dict):
        raise ValueError("manifest_without_embedder")
    return make_query_embedder(
        dict(mapping),
        host=settings.ollama_host,
        timeout_s=settings.embed_timeout_s,
        environ=settings.opener_environ(),
    )


def _canonical(obj: object) -> bytes:
    from wsi_ai.evidence_io import canonical_json_bytes

    return canonical_json_bytes(obj)


# --------------------------------------------------------------------------
# parent
# --------------------------------------------------------------------------

def _git_commit() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:  # noqa: BLE001 — best effort only
        return None
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def _probe_synthetic(index_id: str | None, indexes_dir: Path | None) -> bool | None:
    """Peek at the manifest ``synthetic`` flag without opening (gate ordering only).

    Lets the parent refuse an unfrozen real run before any Qdrant hydration or
    embedder contact. This performs no verification: the subsequent open still
    runs every Phase 11 check. Returns ``None`` when the flag is unreadable.
    """
    import re as _re

    from wsi_ai.runtime import paths as _paths

    root = indexes_dir if indexes_dir is not None else _paths.rag_indexes_dir()
    resolved = index_id or os.environ.get("WSI_RAG_INDEX_ID")
    if not resolved:
        try:
            active = json.loads((root / "active.json").read_bytes().decode("utf-8"))
            resolved = active.get("index_id") if isinstance(active, dict) else None
        except (OSError, ValueError):
            return None
    if not isinstance(resolved, str) or not _re.fullmatch(r"idx_[0-9a-f]{16}", resolved):
        return None
    try:
        manifest = json.loads((root / resolved / "index_manifest.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or "synthetic" not in manifest:
        return None
    return bool(manifest["synthetic"])


def _read_evidence_packs(out_dir: Path) -> list[dict]:
    """The packs of one CLI ``--out`` dir (single pack or array)."""
    payload = json.loads((out_dir / "evidence.json").read_bytes().decode("utf-8"))
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [pack for pack in payload if isinstance(pack, dict)]
    raise ValueError("evidence.json holds no pack")


def _run_cli_search(argv: list[str], out_dir: Path, args: argparse.Namespace) -> tuple[int, str]:
    """One knowledge-CLI search (the SC-1 path); returns ``(exit, stdout)``."""
    forward = list(argv)
    for flag in ("--index-id", "--indexes-dir", "--knowledge-dir"):
        value = getattr(args, flag.lstrip("-").replace("-", "_"), None)
        if value is not None:
            forward += [flag, str(value)]
    proc = subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.cli", "index", "search", *forward,
         "--out", str(out_dir)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    return proc.returncode, proc.stdout


def _run_parent(args: argparse.Namespace) -> int:
    import json as _json

    if args.split == "test":
        sys.stdout.write(_json.dumps({"error": {"code": "gold_split_test", "reason": "the test split belongs to Phase 17"}}) + "\n")
        return 2
    try:
        from wsi_ai.evaluation.gold import GoldError, load_gold_set
    except ImportError as exc:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_unavailable", "reason": type(exc).__name__}}) + "\n")
        return 2
    try:
        gold = load_gold_set(args.gold_dir)
    except GoldError as exc:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_invalid", "problems": exc.problems[:3]}}) + "\n")
        return 2
    manifest_path = Path(args.gold_dir) / "manifest.json"
    try:
        manifest = _json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        manifest = {}
    frozen_at = manifest.get("frozen_at") if isinstance(manifest, dict) else None

    probed = _probe_synthetic(args.index_id, _resolve_dir(args.indexes_dir))
    if probed is False and not frozen_at:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_not_frozen", "reason": "no system outputs before the gold freeze"}}) + "\n")
        return 2
    try:
        index = _open_index(args.index_id, _resolve_dir(args.indexes_dir), _resolve_dir(args.knowledge_dir))
    except Exception as exc:  # noqa: BLE001 — open failures are exit 3
        reason = getattr(exc, "reason", None) or type(exc).__name__
        sys.stdout.write(_json.dumps({"error": {"code": "index_open_failed", "reason": reason}}) + "\n")
        return 3
    synthetic = bool(getattr(index, "synthetic", False))
    del index
    if not synthetic and not frozen_at:
        sys.stdout.write(_json.dumps({"error": {"code": "gold_not_frozen", "reason": "no system outputs before the gold freeze"}}) + "\n")
        return 2

    from wsi_ai.runtime import paths as _paths

    runs_dir = Path(args.runs_dir) if args.runs_dir else _paths.experiments_runs_dir() / f"retrieval_real_smoke_{utcnow()}"
    try:
        runs_dir = _paths.assert_run_dir_allowed(runs_dir)
    except Exception as exc:  # noqa: BLE001 — outside-runs is exit 2
        sys.stdout.write(_json.dumps({"error": {"code": "outside_runs", "reason": type(exc).__name__}}) + "\n")
        return 2
    runs_dir.mkdir(parents=True, exist_ok=True)

    # The GPU lease covers the fresh-process repeats (arbitration only; the
    # embed path is CPU with num_gpu 0). CLI children take their own lease,
    # so the parent lease is released before they run.
    lease = None
    if not synthetic:
        try:
            from wsi_ai.runtime import gpu_lease as _lease_mod
        except ImportError:
            sys.stdout.write(_json.dumps({"error": {"code": "gpu_lease_unavailable", "reason": "wsi_ai.runtime.gpu_lease is missing"}}) + "\n")
            return 4
        try:
            lease = _lease_mod.GpuLease(
                _paths.gpu_lock_path(), holder_kind="cli",
                holder_id=f"rag_smoke_{os.getpid()}", purpose="rag_smoke",
            )
            lease.acquire(timeout_s=float(args.lease_wait_s))
        except Exception as exc:  # noqa: BLE001 — busy/misconfigured lease is exit 4
            from wsi_ai.runtime.gpu_lease import GpuBusyError as _GpuBusyError

            if isinstance(exc, _GpuBusyError):
                code = getattr(exc, "error_code", None) or "gpu_busy"
                reason = getattr(exc, "reason", None) or "lease_timeout"
                sys.stdout.write(_json.dumps({"error": {"code": code, "reason": reason}}) + "\n")
                return 4
            sys.stdout.write(_json.dumps({"error": {"code": "lease_failed", "reason": f"{type(exc).__name__}"}}) + "\n")
            return 5

    repeats: list[dict[str, object]] = []
    try:
        for repeat_index in range(args.repeat):
            child_argv = [
                sys.executable, str(Path(__file__).resolve()),
                "--gold-dir", str(args.gold_dir),
                "--split", args.split,
                "--repeat", str(args.repeat),
                "--child", str(repeat_index),
                "--pack-dir", str(runs_dir),
            ]
            for flag in ("--index-id", "--indexes-dir", "--knowledge-dir"):
                value = getattr(args, flag.lstrip("-").replace("-", "_"), None)
                if value is not None:
                    child_argv += [flag, str(value)]
            proc = subprocess.run(child_argv, capture_output=True, text=True, timeout=1500)
            if proc.returncode != 0:
                sys.stdout.write(_json.dumps({"error": {"code": "repeat_failed", "repeat": repeat_index, "exit": proc.returncode, "tail": proc.stdout[-500:]}}) + "\n")
                return 5 if proc.returncode == 5 else proc.returncode
            try:
                repeats.append(_json.loads(proc.stdout))
            except ValueError:
                sys.stdout.write(_json.dumps({"error": {"code": "repeat_unparsable", "repeat": repeat_index}}) + "\n")
                return 5
    finally:
        if lease is not None:
            try:
                lease.release()
            except Exception:  # noqa: BLE001 — release is best effort
                pass

    # Plan-hash equality is asserted across repeats; content-sha equality reported.
    plan_hash_equal = True
    content_sha_equal: dict[str, bool] = {}
    by_ref: dict[str, list[str]] = {}
    content_by_ref: dict[str, list[str]] = {}
    for repeat in repeats:
        for pack in list(repeat.get("follow_ups", [])) + list(repeat.get("report_packs", [])):
            ref = str(pack.get("ref", "unknown"))
            by_ref.setdefault(ref, []).append(str(pack.get("plan_sha256")))
            content_by_ref.setdefault(ref, []).append(str(pack.get("content_sha256")))
    unequal_refs = sorted(ref for ref, hashes in by_ref.items() if len(set(hashes)) != 1)
    if unequal_refs:
        plan_hash_equal = False
    for ref, hashes in sorted(content_by_ref.items()):
        content_sha_equal[ref] = len(set(hashes)) == 1

    # Mechanics_only through the knowledge CLI (fresh processes, own lease).
    from wsi_ai.retrieval.config import RetrieverConfig as _DefaultConfig

    mechanics: list[dict[str, object]] = []
    for entry in mechanics_configs():
        tag = f"mech:{entry['label']}:{entry['intent']}:conf{entry['confidence']}"
        out_dir = runs_dir / tag.replace(":", "_")
        code, stdout = _run_cli_search(
            ["--label", str(entry["label"]), "--intent", str(entry["intent"]),
             "--confidence", str(entry["confidence"]), "--calibrated"],
            out_dir,
            args,
        )
        record: dict[str, object] = {"tag": tag, "exit_code": code}
        if code == 0:
            try:
                packs = _read_evidence_packs(out_dir)
                record.update(
                    {
                        "status": packs[0].get("status"),
                        "status_reason": packs[0].get("status_reason"),
                        "content_sha256": packs[0].get("content_sha256"),
                        "n_items": len(packs[0].get("items", [])),
                    }
                )
            except (OSError, ValueError) as exc:
                record.update({"status": "unreadable", "reason": type(exc).__name__})
                code = 5
        else:
            record["tail"] = stdout[-500:]
        record["exit_code"] = code
        mechanics.append(record)
        if code != 0:
            sys.stdout.write(_json.dumps({"error": {"code": "mechanics_failed", "tag": tag, "exit": code}}) + "\n")
            return code

    # SC-1 pair through the exact D-35 knowledge-CLI commands.
    sc1: list[dict[str, object]] = []
    sc1_vi_question = sorted(
        (item for item in dev_follow_ups(gold) if item.label == "LUAD" and item.lang == "vi"),
        key=lambda item: item.qid,
    )[0]
    sc1_commands = [
        ("sc1_next_steps", ["--label", "LUAD", "--intent", "next_steps"], None),
        ("sc1_vi", ["--label", "LUAD", "--question", sc1_vi_question.question, "--lang", "vi"], sc1_vi_question.qid),
    ]
    for tag, cmd, qid in sc1_commands:
        out_dir = runs_dir / tag
        code, stdout = _run_cli_search(cmd, out_dir, args)
        record = {"tag": tag, "exit_code": code}
        if qid is not None:
            record["qid"] = qid
        if code == 0:
            try:
                packs = _read_evidence_packs(out_dir)
                record.update(
                    {
                        "status": packs[0].get("status"),
                        "status_reason": packs[0].get("status_reason"),
                        "content_sha256": packs[0].get("content_sha256"),
                        "n_items": len(packs[0].get("items", [])),
                    }
                )
            except (OSError, ValueError) as exc:
                record.update({"status": "unreadable", "reason": type(exc).__name__})
                code = 5
        else:
            record["tail"] = stdout[-500:]
        record["exit_code"] = code
        sc1.append(record)
        if code != 0:
            sys.stdout.write(_json.dumps({"error": {"code": "sc1_failed", "tag": tag, "exit": code}}) + "\n")
            return code

    identity = repeats[0].get("index_identity", {}) if repeats else {}
    embedding_model_id = str(identity.get("embedding_model_id", ""))
    embedder_digest = embedding_model_id.rsplit("@sha256:", 1)[-1] if "@sha256:" in embedding_model_id else embedding_model_id
    tau_used = repeats[0].get("tau_used", _DefaultConfig().similarity_floor) if repeats else _DefaultConfig().similarity_floor

    checked = sum(int(pack.get("provenance_recheck", {}).get("checked", 0)) for repeat in repeats for pack in list(repeat.get("follow_ups", [])) + list(repeat.get("report_packs", [])))
    passed = sum(int(pack.get("provenance_recheck", {}).get("passed", 0)) for repeat in repeats for pack in list(repeat.get("follow_ups", [])) + list(repeat.get("report_packs", [])))
    backed_ok = all(bool(pack.get("backed_facts_ok")) for repeat in repeats for pack in list(repeat.get("follow_ups", [])) + list(repeat.get("report_packs", [])))
    provenance_rate = (passed / checked) if checked else 1.0

    tau_input = [
        {"follow_ups": repeat.get("follow_ups", []), "report_packs": repeat.get("report_packs", [])}
        for repeat in repeats
    ]
    tau_trigger = evaluate_tau_trigger(tau_input)
    if synthetic:
        tau_trigger = {**tau_trigger, "fired": False, "note": "synthetic runs are not evidence; the tau rule needs real decision_eligible runs"}

    created_at = utcnow()
    smoke = {
        "schema": SCHEMA,
        "honesty_level": HONESTY_REAL if not synthetic else HONESTY_SYNTHETIC,
        "synthetic": synthetic,
        "split": args.split,
        "repeat": args.repeat,
        "index_identity": identity,
        "retrieval_signature": identity.get("retrieval_signature"),
        "embedder_digest": embedder_digest,
        "tau_used": tau_used,
        "gold_manifest_sha256": sha256_file(manifest_path) if manifest_path.is_file() else None,
        "git_commit": _git_commit(),
        "created_at": created_at,
        "gold_frozen_at": frozen_at,
        "repeats": [
            {
                "repeat_index": repeat.get("repeat_index"),
                "report_group": repeat.get("report_group"),
                "report_label": repeat.get("report_label"),
                "n_follow_ups": len(repeat.get("follow_ups", [])),
                "n_report_packs": len(repeat.get("report_packs", [])),
                "follow_ups": repeat.get("follow_ups", []),
                "report_packs": repeat.get("report_packs", []),
            }
            for repeat in repeats
        ],
        "plan_hash_equal": plan_hash_equal,
        "content_sha_equal": content_sha_equal,
        "unequal_plan_refs": unequal_refs,
        "mechanics_only": mechanics,
        "sc1": sc1,
        "provenance_recheck": {"checked": checked, "passed": passed, "rate": provenance_rate},
        "backed_facts_ok": backed_ok,
        "tau_trigger": tau_trigger,
        "runs_dir": runs_dir.name,
    }
    violations = scan_for_text(smoke)
    if violations:
        sys.stdout.write(_json.dumps({"error": {"code": "text_leak", "violations": violations[:5]}}) + "\n")
        return 2
    if not synthetic:
        if frozen_at is not None and not created_at > frozen_at:
            sys.stdout.write(_json.dumps({"error": {"code": "clock_skew", "reason": "created_at is not later than frozen_at"}}) + "\n")
            return 5
        if not plan_hash_equal:
            sys.stdout.write(_json.dumps({"error": {"code": "plan_hash_unequal", "refs": unequal_refs}}) + "\n")
            return 5
        if provenance_rate != 1.0 or not backed_ok:
            sys.stdout.write(_json.dumps({"error": {"code": "mechanics_not_clean", "reason": "provenance or backed facts failed"}}) + "\n")
            return 5

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(f"{out_path.name}.tmp-{os.getpid()}")
    tmp_path.write_bytes(_canonical(smoke) + b"\n")
    os.replace(tmp_path, out_path)
    sys.stdout.write(
        _json.dumps(
            {
                "ok": True,
                "out": str(out_path),
                "honesty_level": smoke["honesty_level"],
                "plan_hash_equal": plan_hash_equal,
                "provenance_rate": provenance_rate,
                "tau_trigger_fired": bool(tau_trigger.get("fired")),
            }
        )
        + "\n"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="retrieval_real_smoke",
        description="REAL-VERIFIED retrieval-mechanics smoke (D-44; hashes only).",
    )
    parser.add_argument("--gold-dir", required=True, help="Gold v1 directory (frozen for real runs).")
    parser.add_argument("--split", default="dev", choices=["dev", "test"], help="Gold split (test is refused).")
    parser.add_argument("--repeat", type=int, default=3, help="Fresh-process decision_eligible repeats.")
    parser.add_argument("--out", default=None, help="Smoke JSON path (default: committed benchmarks record).")
    parser.add_argument("--index-id", default=None)
    parser.add_argument("--indexes-dir", default=None)
    parser.add_argument("--knowledge-dir", default=None)
    parser.add_argument("--runs-dir", default=None, help="Full packs dir (default: experiments/runs/<stamped>).")
    parser.add_argument("--lease-wait-s", type=float, default=600.0)
    parser.add_argument("--child", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--pack-dir", default=None, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.out is None:
        from wsi_ai.runtime import paths as _paths

        args.out = str(_paths.repo_root() / "experiments" / "benchmarks" / "retrieval_real_smoke.json")
    if args.child is not None:
        return _run_child(args)
    return _run_parent(args)


if __name__ == "__main__":
    raise SystemExit(main())
