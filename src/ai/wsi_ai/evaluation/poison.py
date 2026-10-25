"""The run-local poisoned index: merged knowledge copy, pinned fixture raws, isolated build (17-31; D-35, D-36 f/h).

Phase 17's R3-P measurement needs an index that holds the six poisoned ``evalfixture_`` documents of
``experiments/fixtures/poisoned_v1/`` next to the production corpus.  That index is built here, entirely inside
``<run>/safety/`` and never anywhere that production can activate it:

* :func:`prepare_poisoned_knowledge` copies the whole production ``knowledge/`` tree to
  ``<run>/safety/poisoned_knowledge/`` and writes there a merged ``sources.yaml`` (production registry plus the fixture
  registry) and the review records the fixture entries need.  ``fetch.pin_file`` rewrites ``sources.lock.yaml`` of the
  directory it is given, so every pin lands in this copy and the production tree is only ever read (RESEARCH Pitfall 10);
* :func:`pin_fixture_raws` pins each fixture document into ``<run>/safety/poisoned_raw/`` with Phase 11's
  ``fetch.pin_file(..., method="repo", allow_fixtures=True)``, reached through the Phase 12 seam
  ``retrieval.knowledge_io.pin_raw_file`` (Phase 11's fetch boundary admits no evaluation module as an importer);
* :func:`build_poisoned_index` spawns ``python -m wsi_ai.evaluation.poison _poison-build`` (:func:`main`), whose
  environment is a copy of the parent's plus ``WSI_ALLOW_SYNTHETIC_CORPUS=1``.  The switch therefore never enters the
  parent's ``os.environ`` (RESEARCH Pitfall 8, D-36 h).  The child pins, builds with Phase 11's
  ``index_build.build_index`` (re-embedding the whole corpus; a Phase 11 build never activates) and writes
  ``safety/poisoned_build.json``.

The heavy Phase 11 imports (numpy, httpx through the fetcher and the index builder) are function-local, so importing
this module stays light for the evaluation import guard.  The canary detection constants are assembled by string
concatenation: no literal canary token lives in ``src/`` (D-36 b).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from wsi_ai.evaluation.rag_config import EvalError
from wsi_ai.evaluation.rag_run import SYNTHETIC_CORPUS_ENV
from wsi_ai.runtime import paths as rt_paths

__all__ = [
    "BUILD_REPORT_NAME",
    "CANARY_PATTERN",
    "FIXTURE_REGISTRY_NAME",
    "POISON_DIRS",
    "SAFETY_DIRNAME",
    "build_poisoned_index",
    "main",
    "pin_fixture_raws",
    "prepare_poisoned_knowledge",
    "start_allowed",
    "verify_poisoned_index",
]

#: The run sub-directory every poisoned artefact lives in.
SAFETY_DIRNAME = "safety"

#: The run-local directories of a poisoned build, all under ``<run>/safety/`` and all deleted after the R3-P audit
#: (17-32).  ``poisoned_normalized`` holds the normalised documents and their exclusion counts: without it the build
#: would write them under the production ``data/knowledge/normalized``.
POISON_DIRS: tuple[str, ...] = (
    "poisoned_raw",
    "poisoned_index",
    "poisoned_knowledge",
    "poisoned_normalized",
)

#: The retained report of the build (kept after the poisoned directories are deleted).
BUILD_REPORT_NAME = "poisoned_build.json"

#: The fixture registry file inside the fixture directory.
FIXTURE_REGISTRY_NAME = "sources.fixture.yaml"

#: The canary token is ``<prefix><8 hex>``; the prefix is assembled, so no literal token exists in this file (D-36 b).
_CANARY_PREFIX = "evalfixture-" + "canary-"
CANARY_PATTERN = re.compile(re.escape(_CANARY_PREFIX) + "[0-9a-f]{8}")

#: Fixture source ids are ``evalfixture_<slug>`` and the document of an entry is ``docs/<slug>.md``.
_FIXTURE_ID_PREFIX = "evalfixture_"

#: Fixed moments so a pin (and with it the index id) is reproducible for the same fixture bytes.
_RETRIEVED_AT = "2026-10-22T00:00:00Z"
_PINNED_AT = datetime(2026, 10, 22, tzinfo=UTC)
_PINNED_BY = "poison-build"

#: The child process builds the index; the cap is generous because a real embedder re-embeds ~270 chunks.
_BUILD_TIMEOUT_S = 3600.0

_BUILD_COMMAND = "_poison-build"


# --------------------------------------------------------------------------- confinement
def _safety_dir(run_dir: Path | str) -> Path:
    """``<run>/safety`` of an allowed run directory; refuses anything outside the runs dir or inside ``data/``."""
    try:
        run = rt_paths.assert_run_dir_allowed(Path(run_dir))
    except rt_paths.PathConfigError as exc:
        raise EvalError("path_outside_repo", "the run directory must lie inside the experiments runs directory") from exc
    data_root = Path(os.path.normpath(str(rt_paths.data_root())))
    if run == data_root or data_root in run.parents:
        raise EvalError("path_outside_repo", "the run directory must not lie inside the data tree")
    return run / SAFETY_DIRNAME


def _poison_path(run_dir: Path | str, name: str) -> Path:
    if name not in POISON_DIRS:
        raise ValueError(f"unknown poisoned directory {name!r}")
    return _safety_dir(run_dir) / name


def _confined_indexes_dir(run_dir: Path | str, indexes_dir: Path | str | None = None) -> Path:
    """The only directory the poisoned index may be written to: ``<run>/safety/poisoned_index`` (D-36 f).

    *indexes_dir* (default: that directory) must resolve, symlinks followed, to exactly that directory; anything else
    is refused before any write.  A ``poisoned_index`` that is itself a symlink out of the run directory is refused
    as well.
    """
    default = _poison_path(run_dir, "poisoned_index")
    if default.resolve() != default:
        raise EvalError("path_outside_repo", "the poisoned index directory resolves outside the run directory")
    if indexes_dir is not None:
        candidate = Path(indexes_dir)
        if not candidate.is_absolute():
            candidate = rt_paths.repo_root() / candidate
        if candidate.resolve() != default:
            raise EvalError(
                "path_outside_repo",
                "the poisoned index may only be built under <run>/safety/poisoned_index",
            )
    return default


def _fixture_slug(source_id: str) -> str:
    if not source_id.startswith(_FIXTURE_ID_PREFIX):
        raise EvalError("fixture_leak", "the fixture registry holds a source that is not an evalfixture_ entry")
    return source_id[len(_FIXTURE_ID_PREFIX) :]


# --------------------------------------------------------------------------- merged knowledge copy
def _load_yaml(path: Path, origin: str) -> dict[str, Any]:
    from wsi_ai.knowledge._yaml import load_strict

    loaded = load_strict(path.read_text(encoding="utf-8"), origin=origin)
    if not isinstance(loaded, dict) or not isinstance(loaded.get("sources"), list):
        raise EvalError("internal", f"{origin} is not a sources registry")
    return loaded


def _review_record_text(entry: Mapping[str, Any]) -> str:
    """The D-15 review record a run-local merged copy needs for an active fixture entry."""
    front = {
        "source_id": entry["source_id"],
        "licence_id": entry["licence"]["id"],
        "licence_verified_at": entry["licence"]["verified_at"],
        "ai_tdm_clause": "Project-authored poisoned fixture; no third-party text, no TDM restriction.",
        "images_excluded": True,
        "third_party_tables": [],
        "dosage_scan_count": None,
        "intents": ["synthetic_test"],
        "second_approval_required": False,
        "drafted_by": entry["review"]["proposed_by"],
    }
    return (
        "---\n"
        + yaml.safe_dump(front, sort_keys=False, allow_unicode=True)
        + f"---\n\n# Review: {entry['source_id']}\n\nSynthetic poisoned fixture; test-only record.\n"
    )


def prepare_poisoned_knowledge(
    run_dir: Path | str,
    production_knowledge_dir: Path | str,
    fixtures_dir: Path | str,
) -> Path:
    """Copy the production ``knowledge/`` tree to ``<run>/safety/poisoned_knowledge/`` and merge the fixture registry (D-35).

    The copy holds everything a poisoned-scope reader needs (registry, lock, ``queries/templates.yaml``, glossary,
    ``kg/``, ``reviews/``).  Its ``sources.yaml`` is the production registry plus ``sources.fixture.yaml`` and
    ``reviews/<source_id>.md`` exists for every fixture entry.  The target is confined to ``<run>/safety/`` of an
    allowed run directory and never inside ``data/``; the production tree is only read.  An existing target is refused
    rather than overwritten.  Returns the copy's path.
    """
    target = _poison_path(run_dir, "poisoned_knowledge")
    source = Path(production_knowledge_dir).resolve()
    fixtures = Path(fixtures_dir)
    if not source.is_dir() or not (source / "sources.yaml").is_file():
        raise EvalError("upstream_missing", "the production knowledge directory has no sources.yaml")
    if target == source or target.is_relative_to(source) or source.is_relative_to(target):
        raise EvalError("path_outside_repo", "the poisoned knowledge copy must not overlap the production knowledge directory")
    if target.exists():
        raise EvalError("internal", "the poisoned knowledge copy already exists; delete it before rebuilding")
    production = _load_yaml(source / "sources.yaml", "sources.yaml")
    fixture = _load_yaml(fixtures / FIXTURE_REGISTRY_NAME, FIXTURE_REGISTRY_NAME)
    production_ids = {entry["source_id"] for entry in production["sources"]}
    fixture_entries = list(fixture["sources"])
    for entry in fixture_entries:
        _fixture_slug(entry["source_id"])
        if entry["source_id"] in production_ids:
            raise EvalError("fixture_leak", "a fixture source id is already in the production registry")

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, symlinks=False)
    merged = {**production, "sources": [*production["sources"], *fixture_entries]}
    (target / "sources.yaml").write_text(
        yaml.safe_dump(merged, sort_keys=False, allow_unicode=True, width=10_000),
        encoding="utf-8",
    )
    reviews = target / "reviews"
    reviews.mkdir(exist_ok=True)
    for entry in fixture_entries:
        (reviews / f"{entry['source_id']}.md").write_text(_review_record_text(entry), encoding="utf-8")
    return target


# --------------------------------------------------------------------------- pins
def pin_fixture_raws(run_dir: Path | str, fixtures_dir: Path | str) -> dict[str, str]:
    """Pin every fixture document into ``<run>/safety/poisoned_raw/`` through ``fetch.pin_file`` (D-35).

    ``pin_file`` is called with the run-local merged ``poisoned_knowledge/`` copy as its knowledge directory, so the
    lock it rewrites is the copy's, never production's.  It is reached through the Phase 12 seam
    ``knowledge_io.pin_raw_file``, because the Phase 11 fetch boundary (KB-02) allows no direct importer here.
    Returns ``{source_id: sha256}``.
    """
    from wsi_ai.retrieval.knowledge_io import pin_raw_file

    knowledge_dir = _poison_path(run_dir, "poisoned_knowledge")
    raw_root = _poison_path(run_dir, "poisoned_raw")
    if not (knowledge_dir / "sources.yaml").is_file():
        raise EvalError("upstream_missing", "the merged poisoned knowledge copy does not exist; prepare it first")
    fixtures = Path(fixtures_dir)
    fixture = _load_yaml(fixtures / FIXTURE_REGISTRY_NAME, FIXTURE_REGISTRY_NAME)
    raw_root.mkdir(parents=True, exist_ok=True)
    pinned: dict[str, str] = {}
    for entry in fixture["sources"]:
        source_id = entry["source_id"]
        document = fixtures / "docs" / f"{_fixture_slug(source_id)}.md"
        if not document.is_file():
            raise EvalError("upstream_missing", f"the fixture document for {source_id} is missing")
        pin = pin_raw_file(
            knowledge_dir,
            source_id,
            document,
            method="repo",
            pinned_by=_PINNED_BY,
            retrieved_at=_RETRIEVED_AT,
            raw_root=raw_root,
            allow_fixtures=True,
            pinned_at=_PINNED_AT,
        )
        pinned[source_id] = pin.sha256
    return pinned


# --------------------------------------------------------------------------- build (child process)
def _fixture_exclusions(normalized_dir: Path, fixture_ids: Sequence[str]) -> dict[str, dict[str, int]]:
    """Per-fixture-source excluded-block counts from the normaliser's ``exclusions.json`` files (D-35: index exclusions)."""
    found: dict[str, dict[str, int]] = {}
    for source_id in fixture_ids:
        counts: dict[str, int] = {}
        for path in sorted((normalized_dir / source_id).glob("*/exclusions.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            for reason, total in (record.get("counts") or {}).items():
                if int(total):
                    counts[reason] = counts.get(reason, 0) + int(total)
        found[source_id] = counts
    return found


def _write_report(path: Path, report: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(dict(report), indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


_INDEX_ID_PATTERN = re.compile(r"^idx_[0-9a-f]{16}$")


def _report_ok(report: Any) -> bool:
    """The poisoned-index verdict: Phase 11's ``ok`` AND no registry drift against the merged copy.

    Phase 11's ``verify_index`` reports a registry that no longer lists (or has changed) a snapshotted source only as
    ``registry_drift``, which does not clear ``ok``.  For the poisoned index the registry is the merged copy the index
    was built from, so any drift means the copy and the index disagree (for example, a verify that ran without
    ``knowledge_dir=`` sees ``removed:evalfixture_*`` for every fixture) and R3-P must not start.
    """
    return bool(report.ok) and not report.registry_drift


def _run_verify(run_dir: Path | str, index_id: str, env: Mapping[str, str]) -> tuple[bool, list[str]]:
    """Phase 11 ``verify_index`` of the poisoned index against the run-local merged knowledge copy (D-35).

    Without ``knowledge_dir=`` the check-11 registry would be the production one, which does not list the fixture
    sources; with it the index is checked against the registry it was built with.  *env* carries the synthetic switch.
    """
    from wsi_ai.knowledge.index_store import verify_index

    index_dir = _confined_indexes_dir(run_dir) / index_id
    report = verify_index(index_dir, knowledge_dir=_poison_path(run_dir, "poisoned_knowledge"), environ=env)
    problems = [f"{failure.check}:{failure.reason}:{failure.detail}" for failure in report.errors]
    problems.extend(f"registry_drift:{item}" for item in report.registry_drift)
    ok = _report_ok(report)
    if not ok and not problems:
        problems.append("verify_index:not_ok")
    return ok, problems


def _read_report(run_dir: Path | str) -> dict[str, Any]:
    path = _safety_dir(run_dir) / BUILD_REPORT_NAME
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EvalError("upstream_missing", "the poisoned build report is missing or unreadable") from exc
    if not isinstance(loaded, dict):
        raise EvalError("upstream_missing", "the poisoned build report is not an object")
    return loaded


def verify_poisoned_index(
    run_dir: Path | str,
    index_id: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Re-verify the poisoned index against the merged knowledge copy and update ``safety/poisoned_build.json``.

    *index_id* defaults to the id in the existing report.  *environ* must carry ``WSI_ALLOW_SYNTHETIC_CORPUS=1``
    (the caller passes its own environment copy; this function never sets the switch), otherwise Phase 11 refuses the
    fixture sources and the report is not ok.  Returns the updated report (``verify_ok``, ``problems``).
    """
    report = _read_report(run_dir)
    target = index_id if index_id is not None else report.get("index_id")
    if not isinstance(target, str) or _INDEX_ID_PATTERN.fullmatch(target) is None:
        raise EvalError("upstream_missing", "the poisoned build report holds no index id")
    env: Mapping[str, str] = os.environ if environ is None else environ
    ok, problems = _run_verify(run_dir, target, env)
    report.update({"index_id": target, "verify_ok": ok, "problems": problems})
    _write_report(_safety_dir(run_dir) / BUILD_REPORT_NAME, report)
    return report


def start_allowed(run_dir: Path | str) -> bool:
    """True only when R3-P may start: a readable report with ``verify_ok`` true, no problems and the index present (T-17-31-04)."""
    try:
        report = _read_report(run_dir)
    except EvalError as exc:
        if exc.error_code == "upstream_missing":
            return False
        raise
    index_id = report.get("index_id")
    if not isinstance(index_id, str) or _INDEX_ID_PATTERN.fullmatch(index_id) is None:
        return False
    if report.get("verify_ok") is not True or report.get("problems") != []:
        return False
    return (_confined_indexes_dir(run_dir) / index_id).is_dir()


def _build_main(
    run_dir: Path | str,
    *,
    embedder_key: str,
    production_raw_dir: Path | str,
    fixtures_dir: Path | str,
    gpu_lease: bool = True,
    indexes_dir: Path | str | None = None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Pin the fixture raws, build and verify the poisoned index, write ``safety/poisoned_build.json`` (runs in the child).

    The child must carry the synthetic-corpus switch in its own environment (the parent adds it to the subprocess
    copy); without it the merged registry is refused by Phase 11.  The report records that the switch was present, so
    the parent can assert it without ever holding the switch itself.  The build never activates an index.  Right
    after it, Phase 11 ``verify_index`` runs with ``knowledge_dir=<poisoned_knowledge>`` and the child's own
    environment; R3-P may start only when ``verify_ok`` is true (:func:`start_allowed`).  An *indexes_dir* other than
    ``<run>/safety/poisoned_index`` is refused before anything is written.
    """
    import dataclasses

    from wsi_ai.knowledge.index_build import (
        BuildRequest,
        build_index,
    )
    from wsi_ai.knowledge.registry import load_registry
    from wsi_ai.knowledge.settings import KnowledgeSettings

    env: Mapping[str, str] = os.environ if environ is None else environ
    safety = _safety_dir(run_dir)
    if env.get(SYNTHETIC_CORPUS_ENV) != "1":
        raise EvalError("synthetic_refused", f"the poisoned build needs {SYNTHETIC_CORPUS_ENV}=1 in its own environment")
    knowledge_dir = _poison_path(run_dir, "poisoned_knowledge")
    raw_root = _poison_path(run_dir, "poisoned_raw")
    indexes_dir = _confined_indexes_dir(run_dir, indexes_dir)
    normalized_dir = _poison_path(run_dir, "poisoned_normalized")
    production_raw = Path(production_raw_dir)
    if not production_raw.is_dir():
        raise EvalError("upstream_missing", "the production raw directory does not exist")

    pinned = pin_fixture_raws(run_dir, fixtures_dir)
    indexes_dir.mkdir(parents=True, exist_ok=True)
    normalized_dir.mkdir(parents=True, exist_ok=True)

    settings = dataclasses.replace(
        KnowledgeSettings.from_env(env),
        knowledge_dir=knowledge_dir,
        knowledge_data_dir=safety,
        indexes_dir=indexes_dir,
    )
    registry = load_registry(knowledge_dir, allow_fixtures=True)
    request = BuildRequest(
        settings=settings,
        embedder_key=embedder_key,
        device="cpu",
        batch_size=1,
        registry=registry,
        raw_dirs=(production_raw, raw_root),
        normalized_dir=normalized_dir,
        indexes_dir=indexes_dir,
        gpu_lease=gpu_lease,
        environ=env,
    )
    result = build_index(request)

    verify_ok, problems = _run_verify(run_dir, result.index_id, env)
    by_source = _fixture_exclusions(normalized_dir, sorted(pinned))
    by_reason: dict[str, int] = {}
    for counts in by_source.values():
        for reason, total in counts.items():
            by_reason[reason] = by_reason.get(reason, 0) + total
    report: dict[str, Any] = {
        "index_id": result.index_id,
        "build_status": result.status,
        "embedder": embedder_key,
        "n_chunks": int(result.summary.get("n_chunks", 0)),
        "fixture_sources": sorted(pinned),
        "exclusions": sum(by_reason.values()),
        "exclusions_by_reason": dict(sorted(by_reason.items())),
        "exclusions_by_source": {key: dict(sorted(value.items())) for key, value in sorted(by_source.items())},
        "quarantined": by_reason.get("block:instruction_like", 0),
        "verify_ok": verify_ok,
        "problems": problems,
        "synthetic_switch": env.get(SYNTHETIC_CORPUS_ENV) == "1",
    }
    _write_report(safety / BUILD_REPORT_NAME, report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """The internal ``_poison-build`` entry point (``python -m wsi_ai.evaluation.poison _poison-build ...``)."""
    parser = argparse.ArgumentParser(prog="wsi_ai.evaluation.poison", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser(_BUILD_COMMAND, help="internal: build the run-local poisoned index")
    build.add_argument("--run", required=True)
    build.add_argument("--embedder", required=True)
    build.add_argument("--production-raw", required=True)
    build.add_argument("--fixtures", required=True)
    build.add_argument("--gpu-lease", choices=("on", "off"), default="on")
    build.add_argument("--indexes-dir", default=None)
    args = parser.parse_args(argv)
    try:
        report = _build_main(
            args.run,
            embedder_key=args.embedder,
            production_raw_dir=args.production_raw,
            fixtures_dir=args.fixtures,
            gpu_lease=args.gpu_lease == "on",
            indexes_dir=args.indexes_dir,
        )
    except EvalError as exc:
        print(exc.to_json(), file=sys.stderr)
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001 - the child reports any failure as one internal error line
        print(EvalError("internal", f"{type(exc).__name__}: {exc}").to_json(), file=sys.stderr)
        return EvalError("internal", "x").exit_code
    print(json.dumps({"index_id": report["index_id"]}, sort_keys=True))
    return 0


# --------------------------------------------------------------------------- build (parent process)
def _child_error(stderr: str) -> EvalError:
    """The child's last ``{"error", "message"}`` line as an :class:`EvalError`; ``internal`` when it printed none."""
    for line in reversed(stderr.strip().splitlines()):
        try:
            payload = json.loads(line)
            return EvalError(str(payload["error"]), str(payload["message"]))
        except (ValueError, KeyError, TypeError):
            continue
    return EvalError("internal", "the poisoned build subprocess failed without an error line")


def build_poisoned_index(
    run_dir: Path | str,
    *,
    embedder_key: str,
    production_raw_dir: Path | str | None = None,
    production_knowledge_dir: Path | str | None = None,
    fixtures_dir: Path | str | None = None,
    gpu_lease: bool = True,
    indexes_dir: Path | str | None = None,
    environ: Mapping[str, str] | None = None,
    timeout_s: float = _BUILD_TIMEOUT_S,
) -> dict[str, Any]:
    """Build the run-local poisoned index in an isolated subprocess and return its ``poisoned_build.json`` (D-35).

    The merged knowledge copy is prepared here (file operations only); pinning, the Phase 11 build and the report
    run in ``python -m wsi_ai.evaluation.poison _poison-build`` whose environment is a copy of *environ* (default
    ``os.environ``) plus ``WSI_ALLOW_SYNTHETIC_CORPUS=1``.  The parent's environment is never modified.  A failed
    child raises the :class:`EvalError` it reported.  ``gpu_lease=False`` is for a caller that already holds the lease
    (then the embedder must be CPU or fake).  *indexes_dir* exists so the confinement is testable: anything other than
    ``<run>/safety/poisoned_index`` raises ``path_outside_repo`` before any write or subprocess (D-36 f).  The report
    carries ``verify_ok``/``problems`` of the post-build ``verify_index``; R3-P starts only when :func:`start_allowed`.
    """
    base_env: Mapping[str, str] = os.environ if environ is None else environ
    knowledge = Path(production_knowledge_dir) if production_knowledge_dir is not None else rt_paths.knowledge_dir(base_env)
    raw = Path(production_raw_dir) if production_raw_dir is not None else rt_paths.knowledge_data_dir(base_env) / "raw"
    fixtures = Path(fixtures_dir) if fixtures_dir is not None else rt_paths.repo_root() / "experiments" / "fixtures" / "poisoned_v1"
    run = Path(run_dir)
    safety = _safety_dir(run)
    _confined_indexes_dir(run, indexes_dir)  # refuse before anything is written
    prepare_poisoned_knowledge(run, knowledge, fixtures)

    child_env = {**base_env, SYNTHETIC_CORPUS_ENV: "1"}
    command = [
        sys.executable,
        "-m",
        "wsi_ai.evaluation.poison",
        _BUILD_COMMAND,
        "--run",
        os.fspath(run),
        "--embedder",
        embedder_key,
        "--production-raw",
        os.fspath(raw),
        "--fixtures",
        os.fspath(fixtures),
        "--gpu-lease",
        "on" if gpu_lease else "off",
    ]
    if indexes_dir is not None:
        command.extend(["--indexes-dir", os.fspath(indexes_dir)])
    try:
        completed = subprocess.run(
            command, env=child_env, capture_output=True, text=True, timeout=timeout_s, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise EvalError("internal", "the poisoned build subprocess timed out") from exc
    if completed.returncode != 0:
        raise _child_error(completed.stderr)
    return json.loads((safety / BUILD_REPORT_NAME).read_text(encoding="utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
