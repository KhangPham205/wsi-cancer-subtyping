"""Shared plumbing of the Phase 17 evaluation CLI (17-09; D-11, D-52).

Standard library plus the torch-free ``wsi_ai.evaluation`` run plumbing of 17-08 only.

* :func:`add_common_args` adds ``--run``, ``--config`` and ``--allow-synthetic-dry-run`` to a command parser.
* :func:`load_context` resolves everything once, at start (D-52): the synthetic-switch refusal first, then the config, the
  absolute paths (never the CWD) and, for a command that works on an existing run, the run directory.
* :func:`emit_error` / :func:`emit_json` / :func:`run_command` give the D-11 contract: errors go to stderr as one JSON
  line ``{"error", "message"}`` with the exit code of ``EXIT_BY_CODE``; results go to stdout as JSON.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from wsi_ai.evaluation.rag_config import (
    EXIT_BY_CODE,
    LoadedConfig,
    RagConfigError,
    ResolvedPaths,
    load_rag_config,
    resolve_paths,
)
from wsi_ai.evaluation.rag_run import EvalError, RagEvalRun, refuse_synthetic_env
from wsi_ai.runtime import paths as rt_paths
from wsi_ai.runtime.gpu_lease import GpuBusyError

EXIT_OK = 0
EXIT_USAGE = 2
DEFAULT_CONFIG = "experiments/configs/eval_rag_v1.yaml"


class JsonArgumentParser(argparse.ArgumentParser):
    """An argparse usage error exits 2 with the same one-line stderr JSON object as every other refusal (D-11)."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(json.dumps({"error": "usage", "message": message}, sort_keys=True, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(EXIT_USAGE)


@dataclass(frozen=True)
class EvalContext:
    """What a command handler needs: the validated config, the absolute paths, the run (or ``None``) and the mode."""

    loaded: LoadedConfig
    resolved: ResolvedPaths
    run: RagEvalRun | None
    dry_run: bool
    environ: Mapping[str, str]


# --------------------------------------------------------------------------- arguments
def add_common_args(parser: argparse.ArgumentParser, *, run: str = "required") -> None:
    """Add the shared arguments. *run* is ``"required"`` (the default), ``"optional"`` or ``"none"`` (``init`` creates its run)."""
    if run not in ("required", "optional", "none"):
        raise ValueError("run must be 'required', 'optional' or 'none'")
    if run != "none":
        parser.add_argument(
            "--run",
            required=(run == "required"),
            default=None,
            metavar="DIR",
            help="run directory: a run id, an absolute path or a CWD-relative path; must be a direct child of experiments/runs/",
        )
    parser.add_argument(
        "--config",
        default=None,
        metavar="YAML",
        help=f"evaluation config (default {DEFAULT_CONFIG}, resolved against the repository root)",
    )
    parser.add_argument(
        "--allow-synthetic-dry-run",
        action="store_true",
        help="run on the synthetic corpus (tests only; output is SYNTHETIC-TESTED and never publishable, D-50)",
    )


def add_labels_dir_arg(parser: argparse.ArgumentParser) -> None:
    """Add ``--labels-dir`` to a scorer: where the committed label-provenance declaration of the run lives (ADR-64)."""
    parser.add_argument(
        "--labels-dir",
        default=None,
        metavar="DIR",
        help="directory of the label exports and of provenance.json (default knowledge/eval/labels/<run_id> against the repository root)",
    )


def load_label_provenance(ctx: EvalContext, raw: str | None) -> Any:
    """The run's label-provenance declaration (``wsi_ai.evaluation.label_provenance.Provenance``) or ``None`` when it has none.

    Read-only: a scorer never writes the labels tree, so no dry-run refusal applies. A malformed or foreign declaration is refused
    (``label_provenance_invalid``) before anything is scored.
    """
    from wsi_ai.evaluation import label_provenance

    assert ctx.run is not None
    if raw is None:
        folder = rt_paths.repo_root() / "knowledge" / "eval" / "labels" / ctx.run.run_id
    else:
        folder = Path(raw).expanduser()
        folder = folder if folder.is_absolute() else Path.cwd() / folder
        if not is_contained(folder):
            raise EvalError("path_outside_repo", "the labels directory must lie inside the repository (or the system temp directory)")
    return label_provenance.load(folder, run_id=ctx.run.run_id)


def add_new_test_access_args(parser: argparse.ArgumentParser) -> None:
    """Add ``--new-test-access`` and ``--reason`` to a held-out command (D-10, F-01): ``retrieve``, ``score-retrieval``, ``pool``, ``annotate``."""
    parser.add_argument(
        "--new-test-access",
        action="store_true",
        help="a reasoned second held-out access with a different joint subject (needs --reason); the first stays recorded",
    )
    parser.add_argument("--reason", default=None, metavar="TEXT", help="why a new held-out access is needed (at least 10 non-space characters)")


def check_new_test_access_args(args: argparse.Namespace) -> None:
    """``--reason`` belongs to ``--new-test-access``; the length of the reason is checked by ``acquire_test_access`` (one rule for every command)."""
    if getattr(args, "reason", None) is not None and not getattr(args, "new_test_access", False):
        raise EvalError("test_access_refused", "--reason only applies with --new-test-access")


# --------------------------------------------------------------------------- output
def emit_error(code: str, message: str) -> int:
    """Print the D-11 stderr line ``{"error": code, "message": text}`` and return the exit code of *code*."""
    print(EvalError(code, message).to_json(), file=sys.stderr)
    return EXIT_BY_CODE[code]


def emit_json(obj: object) -> None:
    """Print *obj* as one JSON line on stdout (the only place absolute paths may appear, F-02)."""
    print(json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False))


def run_command(handler: Callable[[argparse.Namespace], int | None], args: argparse.Namespace) -> int:
    """Run *handler* and map every failure to its D-11 exit code: refusals as coded, a busy GPU as 5, anything else as 6."""
    try:
        status = handler(args)
    except EvalError as exc:
        return emit_error(exc.error_code, exc.message)
    except GpuBusyError as exc:
        return emit_error("gpu_busy", f"the GPU is busy ({exc.reason})")
    except rt_paths.PathConfigError as exc:
        return emit_error("path_outside_repo", str(exc))
    except Exception as exc:  # noqa: BLE001 - the contract is one JSON line and exit 6, never a traceback
        return emit_error("internal", f"unexpected {type(exc).__name__}: {str(exc)[:200]}")
    return EXIT_OK if status is None else int(status)


# --------------------------------------------------------------------------- context
def is_contained(path: Path) -> bool:
    """True when *path* resolves inside the repository or the system temp directory (D-52)."""
    resolved = path.resolve()
    repo = rt_paths.repo_root().resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    return resolved.is_relative_to(repo) or (resolved != tmp and resolved.is_relative_to(tmp))


def refuse_dry_run_default_in_checkout(*, dry_run: bool, what: str, flag: str) -> None:
    """Refuse the repository-relative default of *what* for a dry run in the checkout that holds this code (Wave 5 fix of 17-12).

    ``qrels_v1.jsonl`` and its meta file, the to-do files and the label exports default to the tracked ``knowledge/eval`` tree of
    ``repo_root()``. A synthetic dry run that used those defaults in the project checkout would leave synthetic judgments in
    tracked paths, and a synthetic meta file there makes ``write_qrels`` refuse the real annotation later. So a dry run in the
    checkout must name the location itself (*flag*); ``pool``, ``annotate``, ``score-retrieval`` and ``tune --apply`` all go through
    this one rule, so they agree on where a dry run's qrels live. A real run keeps the tracked default. The synthetic worlds of the
    tests use another repository root (``WSI_REPO_ROOT``), where the default stays usable.
    """
    if not dry_run:
        return
    checkout = Path(rt_paths.__file__).resolve().parents[4]  # the same formula as the default of ``rt_paths.repo_root``
    if rt_paths.repo_root().resolve() != checkout:
        return
    raise EvalError(
        "path_outside_repo",
        f"a synthetic dry run in the project checkout must not use the default {what} (it lies in the tracked knowledge/eval tree); pass {flag}",
    )


def _config_path(raw: str | None) -> Path:
    """The config file as one absolute path: a relative ``--config`` is taken from the CWD once, the default from the repo root."""
    if raw is None:
        path = rt_paths.repo_root() / DEFAULT_CONFIG
    else:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
    if not is_contained(path):
        raise EvalError("path_outside_repo", "the config file must lie inside the repository (or the system temp directory)")
    return path


def _run_ref(raw: str) -> str | Path:
    """A bare name is a run id; a path is made absolute at once (CWD-relative taken from the CWD, D-11)."""
    if "/" not in raw and "\\" not in raw:
        return raw
    path = Path(raw).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _load_config(path: Path) -> LoadedConfig:
    try:
        return load_rag_config(path)
    except RagConfigError as exc:
        raise EvalError("internal", str(exc)) from exc
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        errors = getattr(exc, "errors", None)
        first = errors()[0] if callable(errors) and errors() else None
        detail = f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}" if first else str(exc)[:200]
        raise EvalError("internal", f"the evaluation config is invalid ({detail})") from exc


def load_context(args: argparse.Namespace, *, need_run: bool = False, environ: Mapping[str, str] | None = None) -> EvalContext:
    """Resolve config, absolute paths and (with *need_run*) the run directory for one command (D-11, D-52).

    The synthetic-switch refusal comes first, so a real command never starts with ``WSI_ALLOW_SYNTHETIC_CORPUS`` set. A run
    whose directory name carries a different ``cfgsha8`` than the config now on disk is refused (``config_drift``).
    """
    env = os.environ if environ is None else environ
    dry_run = bool(getattr(args, "allow_synthetic_dry_run", False))
    refuse_synthetic_env(env, dry_run=dry_run)
    try:
        config_path = _config_path(getattr(args, "config", None))
    except rt_paths.PathConfigError as exc:
        raise EvalError("path_outside_repo", str(exc)) from exc
    loaded = _load_config(config_path)
    resolved = resolve_paths(loaded.cfg, dry_run=dry_run)
    run: RagEvalRun | None = None
    if need_run:
        raw = getattr(args, "run", None)
        if raw is None:
            raise EvalError("path_outside_repo", "this command needs --run DIR (a run directory below experiments/runs/)")
        opened = RagEvalRun.open(_run_ref(raw))
        if opened.cfgsha8 != loaded.cfgsha8:
            raise EvalError(
                "config_drift",
                f"the run was created under config {opened.cfgsha8} but the config now on disk is {loaded.cfgsha8}",
            )
        run = dataclasses.replace(opened, loaded=loaded, resolved=resolved)
    return EvalContext(loaded=loaded, resolved=resolved, run=run, dry_run=dry_run, environ=env)

