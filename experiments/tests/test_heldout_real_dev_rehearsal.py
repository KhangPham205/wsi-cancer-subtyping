"""Opt-in rehearsal of the held-out chain on the REAL development slides (16-24; RESEARCH dry-run strategy step 3).

Switch: ``HELDOUT_REAL_DEV_REHEARSAL=1`` (a test-only switch, not a ``WSI_*`` setting). Without it, or when a real artifact is
missing, every test of this module is skipped and the skip reason names the switch or the missing artifact.

What it does, on the 120 development slides ONLY:

* loads the real plan and inputs read only (``evaluate_test.load_heldout_plan`` / ``load_heldout_inputs``; nothing opens a
  test feature or the lock);
* scores the six registered members and the V0/V4 fold checkpoints through ``evaluate_test.score_members`` (the function the
  ``run`` stage uses) and asserts the scored slide set is a subset of the development ids and disjoint from the split's
  ``test.slide_ids``;
* compares the deployed member with every stored development ``result.json`` of its weights (at most 1e-3 in logit);
* times the prediction and ``evaluate_test.compute_artifacts`` with the plan's B = 10 000 bootstrap, and records peak memory;
* renders the REPORT sections, the published copy and the ``held_out_test`` card block into a tmp directory, applies both scan
  profiles (run directory and published) and validates the resulting cards in memory against their checkpoint contracts;
* proves that nothing under the real data, models, runs or locks directories changed.

HONESTY: the output is labelled ``development, in-sample for refit members - not performance``. The refit members were trained
on these very slides, so no number computed here is an estimate of anything; **no metric value is printed or returned**, only
timings, memory, counts and the parity residual. The rendered text under tmp carries the held-out wording only because the
renderer cannot tell; it is a rendering rehearsal and is never copied anywhere.

``rehearse`` takes the plan path as an argument so ``test_evaluate_test.py`` can run the same code on the synthetic world
(``test_development_rehearsal_logic_on_the_synthetic_world``): the real run happens with the user in 16-26.
"""

from __future__ import annotations

import copy
import hashlib
import os
import resource
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import evaluate_test as ev
import heldout_report as hr
import pytest
from wsi_ai.evaluation import heldout
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.models.model_card import (
    apply_held_out_results,
    load_model_card,
    validate_model_card,
)
from wsi_ai.runtime import paths

OPT_IN = "HELDOUT_REAL_DEV_REHEARSAL"
LABEL = "development, in-sample for refit members — not performance"
PARITY_TOLERANCE = 1.0e-3
REAL_N_DEVELOPMENT = 120
REPO = Path(__file__).resolve().parents[2]
REAL_PLAN = REPO / "experiments" / "configs" / "heldout_eval.yaml"
REHEARSAL_RUN_ID = "20261021-1200_heldout_00000000"  # the real run-dir shape, never a run that exists
CARD_MEMBERS = ("frozen:V4", "frozen:V0")

#: The ``WSI_*`` variables as the shell had them at collection time, before the autouse isolation of ``experiments/conftest.py``
#: points them at tmp directories (the real rehearsal must read the real data).
_REAL_ENV = {key: value for key, value in os.environ.items() if key.startswith("WSI_")}


# ------------------------------------------------------------------------------------------------ skip logic
def _skip_reason() -> str | None:
    """``None`` when the rehearsal may run, else the reason (the switch or the first missing real artifact)."""
    if os.environ.get(OPT_IN) != "1":
        return f"{OPT_IN}=1 is not set: the real development-slide rehearsal is opt-in (it runs with the user in 16-26)"
    try:
        plan, _ = ev.load_heldout_plan(REAL_PLAN)
        needed = {
            "the real held-out plan": REAL_PLAN,
            "the frozen cv split": REAL_PLAN.parent / plan["cv_split"],
            "the Phase 9 frozen set": paths.experiments_runs_dir() / str(plan["ablation_run_id"]) / "refit" / "frozen_set.json",
            "the registered model directory": paths.models_dir(),
            "the processed feature caches": paths.processed_dir(),
            "the raw data directory": paths.raw_data_dir(),
        }
    except Exception as exc:  # noqa: BLE001 - any failure to read the plan is a reason to skip, never a crash at collection
        return f"{OPT_IN}=1 but the real plan cannot be read ({type(exc).__name__})"
    for what, path in needed.items():
        if not Path(path).exists():
            return f"{OPT_IN}=1 but {what} does not exist"
    for variant in ("v0", "v1", "v2", "v3", "v4", "v5"):
        if not list(paths.models_dir().glob(f"*_{variant}_*/checkpoint.json")):
            return f"{OPT_IN}=1 but the registered {variant.upper()} model is missing"
    return None


_SKIP = _skip_reason()
pytestmark = pytest.mark.skipif(_SKIP is not None, reason=_SKIP or "")


# ------------------------------------------------------------------------------------------------ helpers
def tree_snapshot(root: Path, *, max_depth: int | None = None) -> dict[str, tuple[int, int]] | None:
    """``{relative path: (size, mtime_ns)}`` of every entry under ``root`` down to ``max_depth`` levels (``None`` = absent)."""
    if not root.exists():
        return None
    found: dict[str, tuple[int, int]] = {}
    base = len(root.parts)
    for current, directories, files in os.walk(root, followlinks=False):
        depth = len(Path(current).parts) - base
        if max_depth is not None and depth >= max_depth:
            directories[:] = []
        for name in (*directories, *files):
            path = Path(current) / name
            info = path.lstat()
            found[path.relative_to(root).as_posix()] = (info.st_size, info.st_mtime_ns)
    return found


def real_state_snapshot() -> dict[str, Any]:
    """The real trees a rehearsal must not change: models, runs and locks in full, the data tree and the processed slides shallow."""
    data = paths.data_root()
    return {
        "models": tree_snapshot(paths.models_dir()),
        "runs": tree_snapshot(paths.experiments_runs_dir()),
        "eval_locks": tree_snapshot(paths.eval_locks_dir()),
        "data_top": tree_snapshot(data, max_depth=1),
        "splits": tree_snapshot(paths.splits_dir()),
        "processed": tree_snapshot(paths.processed_dir(), max_depth=3),
        "published_report": (REPO / hr.PUBLISHED_REPORT_REL).exists(),
    }


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _stored_references(inputs: ev.HeldoutInputs, deployed: ev.Member, development: list[str]) -> list[tuple[str, dict[str, Any]]]:
    """Every development slide holding a completed app result of EXACTLY the deployed weights (the id must re-derive)."""
    found = []
    for slide_id in development:
        for result in ev.list_inference_results(paths.processed_dir(), slide_id):
            key = result.get("bag_feature_key")
            if result.get("model_id") != deployed.model_id or not isinstance(key, str):
                continue
            if ev.compute_inference_id(key, deployed.model_id, deployed.weights_sha256) == result.get("inference_id"):
                found.append((slide_id, result))
                break
    return found


def _development_ids(inputs: ev.HeldoutInputs) -> list[str]:
    """The development slide ids as the frozen split itself names them (refit and folds), checked against the label table."""
    split = inputs.split
    from_split: set[str] = set(split.refit.train) | set(split.refit.inner_val)
    for fold in split.folds:
        from_split |= set(fold.train) | set(fold.inner_val) | set(fold.val)
    test = set(inputs.test_ids)
    assert from_split.isdisjoint(test), "the split's development ids intersect its test ids"
    assert from_split <= set(inputs.dev_ids), "the split names a development slide the label table does not"
    return sorted(from_split)


# ------------------------------------------------------------------------------------------------ the rehearsal
def rehearse(
    plan_path: Path, out_dir: Path, *, allow_synthetic_fixture: bool = False, card_members: tuple[str, ...] = CARD_MEMBERS,
    emit: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run the rehearsal and return counts, timings and booleans (never a metric value); every output goes under ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    emit(f"[rehearsal] {LABEL}")
    plan, _plan_sha = ev.load_heldout_plan(plan_path)
    inputs = ev.load_heldout_inputs(plan, plan_path, allow_synthetic_fixture=allow_synthetic_fixture)
    development = _development_ids(inputs)
    scored_set = set(development)
    assert scored_set <= set(inputs.dev_ids) and scored_set.isdisjoint(set(inputs.test_ids))
    emit(f"[rehearsal] development slides {len(development)}, test slides {len(inputs.test_ids)} (never scored)")

    members = ev.enumerate_members(inputs, plan, out_dir / "no_seed_refits")
    deployed = next(m for m in members if m.deployed)
    roles = {role: sum(m.role == role for m in members) for role in ("frozen", "fold", "seed")}
    emit(f"[rehearsal] members {len(members)} (frozen {roles['frozen']}, fold {roles['fold']}, seed {roles['seed']})")

    started = time.perf_counter()
    with ev._inference_device(
        str(plan["inference"]["device"]), run_id=REHEARSAL_RUN_ID, lease_timeout=None, purpose="heldout_rehearsal"
    ) as device:
        scored = ev.score_members(members, development, inputs, device)
    predict_seconds = time.perf_counter() - started
    assert set(scored.slide_ids) <= set(inputs.dev_ids) and set(scored.slide_ids).isdisjoint(set(inputs.test_ids))
    assert scored_set.issubset(set(inputs.dev_ids)) and scored_set.isdisjoint(inputs.test_ids)
    assert {row["slide_id"] for row in scored.rows} == scored_set
    emit(
        f"[rehearsal] predicted {len(scored.rows)} rows in {predict_seconds:.1f} s "
        f"({predict_seconds / max(len(members), 1):.2f} s per member, device {scored.device})"
    )
    ev._identifier_check(scored.rows, "development predictions")

    # parity of the deployed member with the stored development results of its exact weights
    references = _stored_references(inputs, deployed, development)
    classes = list(read_contract(deployed.checkpoint_dir).class_names)
    by_slide = {p.slide_id: p for p in scored.predictions[deployed.member_id]}
    residuals = []
    for slide_id, result in references:
        stored = [float(result["class_logits"][name]) for name in classes]
        residuals.append(max(abs(float(a) - b) for a, b in zip(by_slide[slide_id].logits, stored, strict=True)))
    parity = max(residuals) if residuals else None
    if parity is None:
        emit("[rehearsal] parity: NOT COMPARED (no stored development result of the deployed weights)")
    else:
        emit(f"[rehearsal] parity: {len(residuals)} stored result(s), max |dlogit| {parity:.3g} (limit {PARITY_TOLERANCE:g})")
        assert parity <= PARITY_TOLERANCE, f"parity {parity:.3g} above {PARITY_TOLERANCE:g}"

    # the statistics: every artifact over one shared bootstrap of the plan's B
    document = ev.build_access_set(inputs, plan, members, inputs.plan_sha256)
    access = {
        "run_id": REHEARSAL_RUN_ID, "test_access_count": 1, "rerun_count": 0, "subject_sha256": _sha("rehearsal subject"),
        "honesty_level": inputs.honesty_level,
        "members": [{**entry, "temperature": m.temperature} for entry, m in zip(document["members"], members, strict=True)],
    }
    started = time.perf_counter()
    artifacts = ev.compute_artifacts(scored.rows, inputs, plan, access)
    artifact_seconds = time.perf_counter() - started
    boot = plan["metrics"]["bootstrap"]
    emit(f"[rehearsal] artifacts {len(artifacts)} computed in {artifact_seconds:.1f} s (bootstrap B={int(boot['B'])})")
    for name, payload in artifacts.items():
        ev._identifier_check(payload, name)

    # the report sections and both scan profiles, rendered into tmp
    manifest = {
        "run_id": REHEARSAL_RUN_ID, "honesty_level": inputs.honesty_level, "test_access_count": 1, "reruns": [],
        "subject_sha256": access["subject_sha256"], "inputs": {"ablation_run_id": plan["ablation_run_id"]},
    }
    comparisons9, table5, reason9 = hr._phase9_stats(manifest)
    outputs = hr.RunOutputs(
        run_id=REHEARSAL_RUN_ID, manifest=manifest, latest=artifacts, access1=artifacts, latest_n=dict.fromkeys(artifacts, 0),
        access_record=None, protocol=inputs.protocol, phase9_comparisons=comparisons9, phase9_table5=table5,
        phase9_reason=reason9, rerun_numbers=(),
    )
    paper = hr.load_paper_values(paths.repo_root() / hr.DEFAULT_PAPER_VALUES)
    report = hr.render_report(outputs, paper)
    published = hr.render_report(outputs, paper, published=True)
    hr._scan_run_text(report)
    hr._scan_published_text(published)
    (out_dir / "REHEARSAL_NOT_PERFORMANCE.txt").write_text(LABEL + "\n", encoding="utf-8")
    (out_dir / hr.REPORT_FILE).write_text(report, encoding="utf-8")
    (out_dir / "published_copy.md").write_text(published, encoding="utf-8")
    sections = sum(line.startswith("## ") for line in report.splitlines())
    emit(f"[rehearsal] report sections {sections}; run-directory and published scan profiles passed")

    # the card block of each requested member, applied to the registered card IN MEMORY and validated against its contract
    metrics, calibration = artifacts["metrics.json"], artifacts["calibration.json"]
    validated = []
    for member_id in card_members:
        entry = metrics["members"][member_id]
        member = next(m for m in members if m.member_id == member_id)
        access_record = {
            "test_access_count": 1, "rerun_count": 0, "evaluated_at": ev._now_iso(),
            "test_run_id": REHEARSAL_RUN_ID, "subject_sha256": access["subject_sha256"],
            "lock_file_sha256_after": _sha("rehearsal lock"),
        }
        counts = {name: block["support"] for name, block in entry["per_class"].items()}
        n = {
            "n_patients": metrics["n_patients"], "n_slides": entry["n_slides"], "n_institutions": metrics["n_institutions"],
            "class_counts": counts,
        }
        block = heldout.held_out_card_block(
            entry, calibration["members"][member_id], None, access_record, n,
            member_id=member_id, member_weights_sha256_prefix=member.weights_sha256[:12],
        )
        directory = paths.models_dir() / member.model_id
        card = load_model_card(directory)
        assert card is not None, f"{member.model_id}: the registered card does not load"
        updated = apply_held_out_results(copy.deepcopy(card), block)
        problems = validate_model_card(updated, contract=read_contract(directory))
        assert problems == [], problems[:5]
        validated.append(member_id)
    emit(f"[rehearsal] card blocks built and validated in memory for {', '.join(validated)} (nothing written)")

    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    emit(f"[rehearsal] peak resident memory {peak_mb:.0f} MB")
    return {
        "label": LABEL, "slide_ids": scored.slide_ids, "n_members": len(members), "roles": roles, "n_rows": len(scored.rows),
        "predict_seconds": predict_seconds, "artifact_seconds": artifact_seconds, "bootstrap_B": int(boot["B"]),
        "parity_slides": len(residuals), "parity_max_abs_logit_diff": parity, "report_sections": sections,
        "card_members_validated": validated, "peak_rss_mb": peak_mb, "out_dir": out_dir,
    }


# ------------------------------------------------------------------------------------------------ the real test
@pytest.fixture
def real_environment(monkeypatch):
    """The ``WSI_*`` variables as the shell had them: the autouse isolation of ``experiments/conftest.py`` is undone."""
    for key in {k for k in os.environ if k.startswith("WSI_")} | set(_REAL_ENV):
        if key in _REAL_ENV:
            monkeypatch.setenv(key, _REAL_ENV[key])
        else:
            monkeypatch.delenv(key, raising=False)


def test_real_development_slide_rehearsal(real_environment, tmp_path):
    """Score, summarise, render and scan the real chain on the development slides only; write nothing real (T-16-81..83)."""
    before = real_state_snapshot()
    plan, _sha = ev.load_heldout_plan(REAL_PLAN)
    assert plan["inference"]["parity_tolerance_logit"] <= PARITY_TOLERANCE
    result = rehearse(REAL_PLAN, tmp_path / "rehearsal")
    assert len(result["slide_ids"]) == REAL_N_DEVELOPMENT
    # independent of the code under test: the scored set against the raw split file's test.slide_ids
    test_ids = set(ev._read_json_file(ev.plan_ref(REAL_PLAN, plan["cv_split"]))["test"]["slide_ids"])
    assert test_ids and set(result["slide_ids"]).isdisjoint(test_ids)
    assert result["roles"]["frozen"] == 6 and result["report_sections"] == len(hr.SECTION_TITLES)
    assert real_state_snapshot() == before, "the rehearsal changed the real data, models, runs or locks"
    print(f"[rehearsal] real data, models, runs and locks unchanged; {LABEL}")
