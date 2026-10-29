"""Phase 17 run plumbing: run directory, manifest and resumable JSONL (17-08; D-07, D-52, F-02).

Torch-free: the standard library plus ``wsi_ai.evaluation.{rag_config, run_manifest, records, test_lock}`` and
``wsi_ai.runtime.paths``. ``live_generation_identity`` imports ``wsi_ai.generation.identity`` lazily (still torch-free, and
never the safety filter modules).

* **Run directory (D-07).** ``RagEvalRun.create(kind, ...)`` makes ``<YYYYMMDD-HHMM>_ragdev_<cfgsha8>/`` (development) or
  ``<YYYYMMDD-HHMM>_rag_<cfgsha8>/`` (test campaign) as a direct child of ``experiments_runs_dir()``, through
  ``assert_run_dir_allowed``. ``cfgsha8`` is the first eight hex characters of the sha256 of the canonical JSON of the
  parsed ``eval_rag_v1.yaml``.
* **Manifest (D-07, F-02).** ``write_manifest`` goes through the Phase 5 ``write_run_manifest(kind='ragdev'|'rag',
  extra=...)``. ``resolved_paths`` are repo-relative labels (a path inside the system temp dir is labelled
  ``tmp:<name>``), because the Phase 5 writer rejects absolute strings; absolute paths go only to stdout and the
  git-ignored ``preflight.json``.
* **Resumable JSONL (D-07).** ``JsonlTable`` appends one line per row, flushed and fsync'd; on resume a row whose key
  ``(item_id, condition, lang, fingerprint)`` already exists is skipped. One writer per file: the table does no locking.
* **Protocol gate (D-09).** ``commit_state`` classifies a config file as ``committed``, ``untracked``, ``staged_only`` or
  ``modified`` with ``git ls-files --error-unmatch`` and ``git diff --quiet HEAD -- <file>`` (argument lists, no shell, run in
  the file's own repository). ``require_committed`` refuses anything but ``committed`` (``protocol_not_frozen``);
  ``require_unchanged`` refuses a sha256 that differs from the recorded one (``protocol_changed``).
* **Fingerprints (D-01, F-20).** ``rcfg_payload`` / ``gcfg_payload`` / ``scfg_payload`` build the hashed identities (``gcfg``
  embeds the rcfg fingerprint, ``scfg`` embeds the gcfg fingerprint); ``compute_fingerprints`` recomputes them from live
  artefacts and ``check_drift`` compares with the recorded values (``config_drift``, exit 2).
* **Test access (D-10, F-01).** ``acquire_test_access`` wraps the Phase 5 ``TestLock`` with ONE joint subject per lock, built
  only from ``frozen.joint``: ``rag_gold_v1`` is ``{kind: rag_gold, rcfg, gcfg, protocol_prereg_sha256}`` and ``safety_v1`` is
  ``{kind: safety, scfg, protocol_prereg_sha256}``. A different subject needs ``new_access`` with a reason (Phase 5 rule 3).
* **Slide guard (D-05).** ``assert_not_test_slide`` reads the label CSV and refuses a test slide (``test_slide_refused``).
* **Passes (D-32).** ``eval_pass`` enters the Phase 5 ``gpu_session`` (lease, then unload every Ollama model), then checks
  ``MemAvailable``; the item loop calls ``PassContext.boundary(i, n)``, which calls the yielder (Phase 14's
  ``PriorityYielder``) with ``boundary="item i/n"``. There is no lease-off switch; ``GpuBusyError`` is ``gpu_busy`` (exit 5).
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from wsi_ai.evaluation.rag_config import (  # noqa: F401 - re-exported: rag_run.EvalError is rag_config.EvalError
    EXIT_BY_CODE,
    EvalError,
    LoadedConfig,
    RagFrozen,
    ResolvedPaths,
)
from wsi_ai.evaluation.records import FINGERPRINT_PATTERN, config_fingerprint
from wsi_ai.evaluation.run_manifest import make_run_id, write_run_manifest
from wsi_ai.evaluation.test_lock import (
    TestAccessGrant,
    TestAccessRefused,
    TestLock,
    write_test_access_record,
)
from wsi_ai.runtime import paths as rt_paths
from wsi_ai.runtime.gpu_lease import GpuBusyError, unload_ollama_models
from wsi_ai.runtime.gpu_session import GpuSession, gpu_session

RUN_KINDS = ("ragdev", "rag")
_RUN_NAME_PATTERN = re.compile(r"^(\d{8}-\d{4})_(ragdev|rag)_([0-9a-f]{8})$")
DEFAULT_KEY_FIELDS = ("item_id", "condition", "lang", "fingerprint")


# --------------------------------------------------------------------------- run directory
@dataclass(frozen=True)
class RagEvalRun:
    """One evaluation run directory. ``loaded`` and ``resolved`` are ``None`` for a run reopened by reference."""

    kind: str
    run_id: str
    run_dir: Path
    cfgsha8: str
    loaded: LoadedConfig | None = None
    resolved: ResolvedPaths | None = None

    @classmethod
    def create(
        cls,
        kind: str,
        *,
        loaded: LoadedConfig,
        resolved: ResolvedPaths,
        now: datetime | None = None,
    ) -> RagEvalRun:
        """Create ``<runs_dir>/<YYYYMMDD-HHMM>_<kind>_<cfgsha8>/`` (D-07); the directory must not exist yet."""
        if kind not in RUN_KINDS:
            raise ValueError(f"kind must be one of {list(RUN_KINDS)}")
        run_id = make_run_id(kind, loaded.sha256, now=now)
        try:
            run_dir = rt_paths.assert_run_dir_allowed(Path(resolved.runs_dir) / run_id)
        except rt_paths.PathConfigError as exc:
            raise EvalError("path_outside_repo", "the run directory must lie inside the experiments runs directory") from exc
        try:
            run_dir.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise EvalError("internal", f"the run directory {run_id} already exists; resume it with --run") from exc
        return cls(kind=kind, run_id=run_id, run_dir=run_dir, cfgsha8=loaded.cfgsha8, loaded=loaded, resolved=resolved)

    @classmethod
    def open(cls, ref: str | Path) -> RagEvalRun:
        """Reopen an existing run directory by id or path (a direct child of the runs dir; D-11 ``--run``)."""
        try:
            run_dir = rt_paths.resolve_run_dir(ref, must_exist=True)
        except rt_paths.PathConfigError as exc:
            raise EvalError("path_outside_repo", "the run directory must be an existing direct child of the runs directory") from exc
        match = _RUN_NAME_PATTERN.fullmatch(run_dir.name)
        if match is None:
            raise EvalError("path_outside_repo", "the directory name is not a Phase 17 run id (<stamp>_<ragdev|rag>_<cfgsha8>)")
        return cls(kind=match.group(2), run_id=run_dir.name, run_dir=run_dir, cfgsha8=match.group(3))

    def write_manifest(
        self,
        *,
        honesty_level: str,
        data: Mapping | None = None,
        extra: Mapping | None = None,
        models: Sequence = (),
        encoders: Sequence = (),
        gpu_lease: object = None,
        test_access: Mapping | None = None,
        deviations: Sequence = (),
        status: str = "completed",
    ) -> Path:
        """Write ``run_manifest.json`` through the Phase 5 writer with repo-relative ``resolved_paths`` labels (F-02).

        ``extra`` carries the Phase 17 fields (``rcfg``, ``gcfg``, ``scfg``, the sha256 values, index ids, ...); it may not
        redefine ``resolved_paths`` or ``cfgsha8`` and, like every manifest, may not hold an absolute path.
        """
        if self.loaded is None or self.resolved is None:
            raise EvalError("internal", "a reopened run has no config; create the run with RagEvalRun.create to write its manifest")
        reserved = {"resolved_paths", "cfgsha8"} & set(extra or {})
        if reserved:
            raise ValueError("extra may not redefine " + ", ".join(sorted(reserved)))
        cfg = self.loaded.cfg
        payload_extra: dict[str, Any] = {"cfgsha8": self.cfgsha8, "resolved_paths": self.resolved.labels()}
        payload_extra.update(extra or {})
        base_data: dict[str, Any] = {"task_id": cfg.task_id}
        base_data.update(data or {})
        return write_run_manifest(
            self.run_dir,
            run_id=self.run_id,
            kind=self.kind,
            honesty_level=honesty_level,
            config_path=self.loaded.path,
            config_sha256=self.loaded.sha256,
            data=base_data,
            seeds=cfg.seeds.model_dump(mode="json"),
            models=models,
            encoders=encoders,
            gpu_lease=gpu_lease,
            test_access=test_access,
            deviations=deviations,
            extra=payload_extra,
            status=status,
        )


# --------------------------------------------------------------------------- resumable JSONL
def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:  # pragma: no cover - platforms without directory fds
        return
    try:
        os.fsync(fd)
    except OSError:  # pragma: no cover
        pass
    finally:
        os.close(fd)


class JsonlTable:
    """Append-only JSON Lines table with a resume key (D-07).

    Every :meth:`append` writes one complete line, flushes and ``os.fsync``s it, then remembers its key; appending a row whose
    key (``key_fields`` read from the row) is already present is skipped and returns ``False``. Opening an existing file
    rebuilds the key set. A torn last line left by a crash (no trailing newline and not valid JSON) is dropped; a corrupt
    line elsewhere raises ``ValueError`` naming the line number, never its content.
    """

    def __init__(self, path: Path | str, key_fields: Sequence[str] = DEFAULT_KEY_FIELDS) -> None:
        if not key_fields:
            raise ValueError("key_fields must not be empty")
        self.path = Path(path)
        self.key_fields = tuple(key_fields)
        self._keys: set[tuple] = set()
        self._count = 0
        if self.path.exists():
            self._recover_and_index()

    # ------------------------------------------------------------------ keys
    def _key_of(self, row: Mapping[str, Any]) -> tuple:
        try:
            return tuple(row[name] for name in self.key_fields)
        except KeyError as exc:
            raise ValueError(f"row is missing the key field {exc.args[0]!r}") from None

    def _recover_and_index(self) -> None:
        raw = self.path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            cut = raw.rfind(b"\n") + 1
            tail = raw[cut:]
            try:
                json.loads(tail.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                with self.path.open("r+b") as handle:  # drop the torn row; its key was never recorded as done
                    handle.truncate(cut)
                    handle.flush()
                    os.fsync(handle.fileno())
                raw = raw[:cut]
            else:
                with self.path.open("ab") as handle:  # a complete row that only lost its newline
                    handle.write(b"\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                raw += b"\n"
        for number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                raise ValueError(f"line {number} of the JSONL table is not valid JSON") from None
            if not isinstance(row, dict):
                raise ValueError(f"line {number} of the JSONL table is not an object")  # noqa: TRY004 - contract is ValueError
            self._keys.add(self._key_of(row))
            self._count += 1

    # ------------------------------------------------------------------ api
    def has(self, row_or_key: Mapping[str, Any] | tuple) -> bool:
        key = self._key_of(row_or_key) if isinstance(row_or_key, Mapping) else tuple(row_or_key)
        return key in self._keys

    def __contains__(self, row_or_key: object) -> bool:
        if isinstance(row_or_key, (Mapping, tuple)):
            return self.has(row_or_key)
        return False

    def __len__(self) -> int:
        return self._count

    def append(self, row: Mapping[str, Any]) -> bool:
        """Append *row* unless its key exists; returns ``True`` when written, ``False`` when skipped (resume)."""
        key = self._key_of(row)
        if key in self._keys:
            return False
        line = json.dumps(dict(row), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        existed = self.path.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as handle:
            handle.write(line.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if not existed:
            _fsync_dir(self.path.parent)
        self._keys.add(key)
        self._count += 1
        return True

    def rows(self) -> Iterator[dict]:
        """Yield every stored row in file order."""
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    yield json.loads(line)


# --------------------------------------------------------------------------- protocol commit gate (D-09)
COMMIT_STATES = ("committed", "untracked", "staged_only", "modified")
_GIT_TIMEOUT_S = 30
_GIT_ENV_DROP = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
    "GIT_NAMESPACE",
)


def _git(directory: Path, *args: str) -> subprocess.CompletedProcess:
    """Run ``git`` with an argument list (never a shell) in *directory*, ignoring inherited repository variables."""
    env = {k: v for k, v in os.environ.items() if k not in _GIT_ENV_DROP}
    try:
        return subprocess.run(
            ["git", "--literal-pathspecs", *args],
            cwd=directory,
            env=env,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EvalError("internal", "git could not be run to check the protocol commit state") from exc


def commit_state(path: Path | str) -> str:
    """Classify *path* as ``committed``, ``untracked``, ``staged_only`` or ``modified`` (D-09).

    * not known to the index (or not inside a repository): ``untracked``;
    * in the index but absent from ``HEAD``: ``staged_only`` (a plain ``git diff --quiet`` would miss it);
    * ``git diff --quiet HEAD -- <file>`` differs (a working-tree or a staged edit): ``modified``;
    * otherwise ``committed``. A missing file is ``protocol_not_frozen``.
    """
    target = Path(path)
    if not target.is_file():
        raise EvalError("protocol_not_frozen", "the file to check does not exist")
    directory, name = target.resolve().parent, target.name
    if _git(directory, "rev-parse", "--is-inside-work-tree").returncode != 0:
        return "untracked"
    if _git(directory, "ls-files", "--error-unmatch", "--", name).returncode != 0:
        return "untracked"
    in_head = _git(directory, "ls-tree", "--name-only", "HEAD", "--", name)
    if in_head.returncode != 0 or not in_head.stdout.strip():
        return "staged_only"
    diff = _git(directory, "diff", "--quiet", "HEAD", "--", name)
    if diff.returncode == 0:
        return "committed"
    if diff.returncode == 1:
        return "modified"
    raise EvalError("internal", "git diff failed while checking the protocol commit state")


def require_committed(path: Path | str, *, what: str = "protocol") -> str:
    """Refuse (``protocol_not_frozen``, exit 2) unless *path* is committed and identical to ``HEAD``; returns its sha256."""
    state = commit_state(path)
    if state != "committed":
        raise EvalError(
            "protocol_not_frozen",
            f"the {what} file is {state}; commit it before any human label or held-out command "
            "(git ls-files --error-unmatch and git diff --quiet HEAD must both pass)",
        )
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require_unchanged(path: Path | str, recorded_sha256: str, *, what: str = "protocol") -> str:
    """Refuse (``protocol_changed``, exit 2) when the file's sha256 differs from the recorded one; returns the sha256."""
    if not isinstance(recorded_sha256, str) or _SHA256_PATTERN.fullmatch(recorded_sha256) is None:
        raise ValueError("recorded_sha256 must be 64 lowercase hex characters")
    target = Path(path)
    if not target.is_file():
        raise EvalError("protocol_not_frozen", f"the {what} file does not exist")
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    if actual != recorded_sha256:
        raise EvalError(
            "protocol_changed",
            f"the {what} file changed after it was recorded (recorded {recorded_sha256[:12]}, now {actual[:12]})",
        )
    return actual


_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


# --------------------------------------------------------------------------- fingerprints and drift (D-01, F-20)
def _text(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _fingerprint_of(prefix: str, value: object, name: str) -> str:
    match = FINGERPRINT_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match is None or match.group(1) != prefix:
        raise ValueError(f"{name} must be a {prefix}_<16 hex> fingerprint")
    return str(value)


def _plain_mapping(value: object, name: str) -> dict[str, Any]:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, Mapping) and value:
        return dict(value)
    raise ValueError(f"{name} must be a RetrieverConfig-like dataclass or a non-empty mapping")


def rcfg_payload(
    *,
    index_id: str,
    vectors_id: str,
    corpus_version: str,
    kg_version: str,
    embedder: Mapping[str, str],
    qf_version: str,
    retriever_version: str,
    retriever_config: object,
) -> dict[str, Any]:
    """The hashed retrieval identity (D-01): index, vectors, corpus, KG, embedder, query formulation, retriever and its config.

    *retriever_config* is the whole ``dataclasses.asdict(RetrieverConfig)`` (F-20), so tau is ``similarity_floor`` and a changed
    ``w_kg``, ``k_vec``, ``rrf_k``, ``max_items``, ``max_tokens_est`` or ``per_source_cap`` changes the fingerprint.
    """
    if not isinstance(embedder, Mapping):
        raise ValueError("embedder must be a mapping with model and digest")  # noqa: TRY004 - contract is ValueError
    return {
        "index_id": _text("index_id", index_id),
        "vectors_id": _text("vectors_id", vectors_id),
        "corpus_version": _text("corpus_version", corpus_version),
        "kg_version": _text("kg_version", kg_version),
        "embedder": {"model": _text("embedder.model", embedder.get("model")), "digest": _text("embedder.digest", embedder.get("digest"))},
        "qf_version": _text("qf_version", qf_version),
        "retriever_version": _text("retriever_version", retriever_version),
        "retriever_config": _plain_mapping(retriever_config, "retriever_config"),
    }


def gcfg_payload(
    rcfg: str,
    *,
    llm_model: str,
    llm_digest: str,
    ollama_version: str,
    options_hash: str | Mapping[str, str],
    prompt_set: str,
    ruleset: str,
    router_version: str,
    glossary: str,
    texts: str,
    generation_pipeline_version: str,
    answer_schema: str,
) -> dict[str, Any]:
    """The hashed generation identity (D-01): the rcfg fingerprint plus the Phase 13 pins; ``payload['rcfg']`` is the rcfg."""
    if isinstance(options_hash, Mapping):
        options: str | dict[str, str] = {str(k): _text(f"options_hash.{k}", v) for k, v in options_hash.items()}
        if not options:
            raise ValueError("options_hash must not be empty")
    else:
        options = _text("options_hash", options_hash)
    return {
        "rcfg": _fingerprint_of("rcfg", rcfg, "rcfg"),
        "llm_model": _text("llm_model", llm_model),
        "llm_digest": _text("llm_digest", llm_digest),
        "ollama_version": _text("ollama_version", ollama_version),
        "options_hash": options,
        "prompt_set": _text("prompt_set", prompt_set),
        "ruleset": _text("ruleset", ruleset),
        "router_version": _text("router_version", router_version),
        "glossary": _text("glossary", glossary),
        "texts": _text("texts", texts),
        "generation_pipeline_version": _text("generation_pipeline_version", generation_pipeline_version),
        "answer_schema": _text("answer_schema", answer_schema),
    }


def scfg_payload(gcfg: str, *, suite_sha256: str) -> dict[str, Any]:
    """The hashed safety identity (D-01): the gcfg fingerprint plus the safety-suite sha256."""
    if not isinstance(suite_sha256, str) or _SHA256_PATTERN.fullmatch(suite_sha256) is None:
        raise ValueError("suite_sha256 must be 64 lowercase hex characters")
    return {"gcfg": _fingerprint_of("gcfg", gcfg, "gcfg"), "suite_sha256": suite_sha256}


def live_generation_identity(settings: Any = None, *, ollama_version: str, knowledge_dir: Path | str | None = None) -> dict[str, Any]:
    """The ``gcfg_payload`` keyword set read from the live Phase 13 artefacts (D-01).

    The pins come from ``wsi_ai.generation.identity.components_for`` for both kinds, so the ruleset, router, prompt-set,
    glossary and text-set ``version@sha256`` values and the pinned LLM digest are exactly the ones the answer ids hash. The
    retrieval components are constants here because ``rcfg`` already covers them. *ollama_version* is passed in by the caller
    (the host probe belongs to the preflight, not to this pure function).
    """
    from wsi_ai.generation.config import GenerationSettings
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.identity import components_for
    from wsi_ai.generation.safety_texts import load_text_set

    resolved_settings = settings if settings is not None else GenerationSettings()
    glossary = load_glossary(Path(knowledge_dir) if knowledge_dir is not None else rt_paths.knowledge_dir())
    texts = load_text_set()
    placeholder = {key: "-" for key in ("index_id", "kg_version", "qf_version", "retriever_version", "embedding_model_id")}
    placeholder["retrieval_signature"] = "-"
    built = {
        kind: components_for(
            kind,
            inference_id="inf_" + "0" * 16,
            index_identity=placeholder,
            language="en",
            synthetic=False,
            settings=resolved_settings,
            texts=texts,
            glossary=glossary,
            question_id_text=None if kind == "insight" else "-",
        )
        for kind in ("insight", "followup")
    }
    insight = built["insight"]
    return {
        "llm_model": insight.llm_model,
        "llm_digest": insight.llm_digest_pinned,
        "ollama_version": _text("ollama_version", ollama_version),
        "options_hash": {kind: components.options_hash for kind, components in built.items()},
        "prompt_set": insight.prompt_set,
        "ruleset": insight.ruleset,
        "router_version": built["followup"].router,
        "glossary": insight.glossary,
        "texts": insight.texts,
        "generation_pipeline_version": insight.generation_version,
        "answer_schema": insight.answer_schema,
    }


def compute_fingerprints(
    *,
    rcfg_identity: Mapping[str, Any],
    generation: Mapping[str, Any],
    suite_sha256: str | None = None,
) -> dict[str, str]:
    """Recompute ``{rcfg, gcfg[, scfg]}`` from live artefacts (D-01).

    *rcfg_identity* is the keyword set of :func:`rcfg_payload`, *generation* the keyword set of :func:`gcfg_payload` without
    ``rcfg`` (see :func:`live_generation_identity`); ``scfg`` is present only when *suite_sha256* is given.

    The name is deliberately not ``live_fingerprints``: Phase 18's lazy release probe calls the no-argument
    :func:`live_fingerprints` wrapper below (18-21), and a function that needs arguments there would raise ``TypeError``
    instead of letting the probe report "unavailable".
    """
    rcfg = config_fingerprint("rcfg_", rcfg_payload(**rcfg_identity))
    gcfg = config_fingerprint("gcfg_", gcfg_payload(rcfg, **generation))
    out = {"rcfg": rcfg, "gcfg": gcfg}
    if suite_sha256 is not None:
        out["scfg"] = config_fingerprint("scfg_", scfg_payload(gcfg, suite_sha256=suite_sha256))
    return out


def rcfg_identity(manifest: Any, config: object) -> dict[str, Any]:
    """The :func:`rcfg_payload` keyword set of one retriever configuration over a published index manifest (D-01, F-20).

    The one derivation the freeze (``eval_rag_cmds.freeze``), the retrieval/generation preflights
    (``eval_rag_cmds.retrieval._rcfg``) and :func:`live_fingerprints` share: the index, vectors, corpus, KG and embedder
    identity come from *manifest*, the query-formulation and retriever versions from the code, the whole *config* from the caller.
    """
    from wsi_ai.retrieval import RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS

    return {
        "index_id": manifest.index_id,
        "vectors_id": manifest.vectors_id,
        "corpus_version": manifest.corpus_version,
        "kg_version": manifest.kg_version,
        "embedder": {"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]},
        "qf_version": SUPPORTED_QF_VERSIONS[0],
        "retriever_version": RETRIEVER_VERSION,
        "retriever_config": config,
    }


def tuned_retriever_config(tuned_params: Mapping[str, Any] | None) -> Any:
    """The shipped ``RetrieverConfig`` with the frozen ``tau`` (``similarity_floor``), ``w_kg`` and ``k_vec`` applied (D-20, F-20).

    Shared by ``eval_rag_cmds.retrieval._base_config`` and :func:`live_fingerprints`; an empty or ``None`` mapping is the code defaults.
    """
    from wsi_ai.retrieval.config import RetrieverConfig

    tuned = tuned_params or {}
    changes: dict[str, Any] = {}
    if "tau" in tuned:
        changes["similarity_floor"] = float(tuned["tau"])
    if "w_kg" in tuned:
        changes["w_kg"] = float(tuned["w_kg"])
    if "k_vec" in tuned:
        changes["k_vec"] = int(tuned["k_vec"])
    config = RetrieverConfig()
    return dataclasses.replace(config, **changes) if changes else config


def live_ollama_version(settings: Any = None) -> str:
    """The version of the Ollama server the configured provider verifies (one ``GET /api/version`` plus the tag listing).

    The same ``make_provider(settings).verify_model()`` the generation preflight uses; an unreachable server, a version below the
    floor, a missing tag or a digest mismatch raises the provider's own error. There is no default version.
    """
    from wsi_ai.generation.config import GenerationSettings
    from wsi_ai.generation.ollama_provider import OllamaProvider
    from wsi_ai.generation.provider import make_provider

    resolved = settings if settings is not None else GenerationSettings.from_env()
    provider = make_provider(resolved)
    if not isinstance(provider, OllamaProvider):
        raise EvalError("llm_unavailable", "the live generation identity needs the ollama provider (WSI_GEN_PROVIDER must not select a test double)")
    return str(provider.verify_model().server_version)


def live_fingerprints() -> dict[str, str]:
    """``{"rcfg", "gcfg"}`` of the configuration this checkout would ship, read from the live artefacts (18-21; D-01).

    No argument, because Phase 18's release probe calls it bare. Inputs: the active index manifest under
    ``rt_paths.rag_indexes_dir()``; the committed freeze file's ``retrieval.tuned_params`` (the preflight builds the hybrid
    retriever the same way, :func:`tuned_retriever_config`); ``GenerationSettings.from_env()`` and the Ollama version of
    :func:`live_ollama_version`. A missing index, freeze file or retrieval block, or an unreachable Ollama, raises: nothing here
    defaults, so the release check reports the fact as unavailable instead of passing on a guess.
    """
    from wsi_ai.evaluation.rag_config import FROZEN_FILENAME, load_rag_frozen
    from wsi_ai.generation.config import GenerationSettings
    from wsi_ai.knowledge.index_files import read_active_index, read_index_manifest

    indexes_dir = rt_paths.rag_indexes_dir()
    active = read_active_index(indexes_dir)
    if active is None:
        raise EvalError("index_unavailable", "no index is activated (active.json is absent)")
    manifest = read_index_manifest(indexes_dir, active)
    frozen = load_rag_frozen(rt_paths.experiments_configs_dir() / FROZEN_FILENAME).frozen
    if frozen.retrieval is None:
        raise EvalError("protocol_not_frozen", "the freeze file has no retrieval block")
    config = dataclasses.replace(tuned_retriever_config(frozen.retrieval.tuned_params), mode="hybrid")
    settings = dataclasses.replace(GenerationSettings.from_env(), allow_synthetic=False, allow_fake_llm=False)
    generation = live_generation_identity(settings, ollama_version=live_ollama_version(settings))
    return compute_fingerprints(rcfg_identity=rcfg_identity(manifest, config), generation=generation)


def check_drift(recorded: Mapping[str, str], live: Mapping[str, str]) -> None:
    """Raise ``config_drift`` (exit 2) when a recorded fingerprint differs from, or is missing in, the live set (D-01)."""
    drifted = sorted(name for name, value in recorded.items() if live.get(name) != value)
    if drifted:
        detail = "; ".join(f"{name}: recorded {recorded[name]}, live {live.get(name, 'unavailable')}" for name in drifted)
        raise EvalError("config_drift", f"the live configuration differs from the recorded one ({detail})")


# --------------------------------------------------------------------------- joint-subject test access (D-10, F-01)
LOCK_KINDS: dict[str, str] = {"rag_gold_v1": "rag_gold", "safety_v1": "safety"}


def test_set_sha256(ids: Iterable[str]) -> str:
    """sha256 of the sorted ids joined by newlines (the Phase 5 test-set identity)."""
    values = list(ids)
    if not values or any(not isinstance(v, str) or not v for v in values):
        raise ValueError("test ids must be a non-empty list of non-empty strings")
    return hashlib.sha256("\n".join(sorted(values)).encode("utf-8")).hexdigest()


test_set_sha256.__test__ = False  # type: ignore[attr-defined]  # not a pytest test despite the name


def joint_subject(lock_name: str, frozen: RagFrozen, prereg_sha: str) -> dict[str, str]:
    """The ONE subject of a lock, built only from ``frozen.joint`` (F-01).

    A missing joint block is ``protocol_not_frozen``. The joint ``rcfg`` must equal ``gcfg_payload['rcfg']`` and each recorded
    fingerprint must be the fingerprint of its payload, otherwise ``config_drift`` (D-10): all test runs share one rcfg.
    """
    if lock_name not in LOCK_KINDS:
        raise ValueError(f"lock_name must be one of {sorted(LOCK_KINDS)}")
    if not isinstance(prereg_sha, str) or _SHA256_PATTERN.fullmatch(prereg_sha) is None:
        raise ValueError("prereg_sha must be 64 lowercase hex characters")
    joint = frozen.joint
    if joint is None:
        raise EvalError("protocol_not_frozen", "the joint freeze is missing; run freeze --stage joint and commit it first")
    embedded = joint.gcfg_payload.get("rcfg")
    if embedded != joint.rcfg:
        raise EvalError("config_drift", f"the joint rcfg ({joint.rcfg}) differs from the rcfg embedded in the gcfg payload ({embedded})")
    if config_fingerprint("gcfg_", joint.gcfg_payload) != joint.gcfg:
        raise EvalError("config_drift", "the joint gcfg is not the fingerprint of its recorded payload")
    if lock_name == "rag_gold_v1":
        return {"kind": "rag_gold", "rcfg": joint.rcfg, "gcfg": joint.gcfg, "protocol_prereg_sha256": prereg_sha}
    if joint.scfg_payload is not None:
        if joint.scfg_payload.get("gcfg") != joint.gcfg:
            raise EvalError("config_drift", "the scfg payload embeds a different gcfg than the joint freeze")
        if config_fingerprint("scfg_", joint.scfg_payload) != joint.scfg:
            raise EvalError("config_drift", "the joint scfg is not the fingerprint of its recorded payload")
    return {"kind": "safety", "scfg": joint.scfg, "protocol_prereg_sha256": prereg_sha}


def acquire_test_access(
    lock_name: str,
    test_ids: Iterable[str],
    frozen: RagFrozen,
    *,
    run_dir: Path,
    run_id: str,
    prereg_sha: str,
    dry_run: bool,
    new_access: bool = False,
    reason: str | None = None,
    locks_root: Path | None = None,
) -> TestAccessGrant:
    """Take (or repeat) the held-out access of one lock with its joint subject and record it in the run (D-10, F-01).

    The lock is ``TestLock(lock_name, test_set_sha256(test_ids), root=<eval_locks_dir>)`` (Phase 5, unchanged). The same joint
    subject is the same access (``is_new`` False); a different subject needs ``new_access`` and a reason of at least
    ``MIN_REASON_CHARS`` non-space characters. The grant is written to ``<run_dir>/test/test_access/<lock_name>.json``
    (Phase 5's writer confines access records to ``test/``).
    """
    subject = joint_subject(lock_name, frozen, prereg_sha)
    lock = TestLock(lock_name, test_set_sha256(test_ids), root=locks_root if locks_root is not None else rt_paths.eval_locks_dir())
    try:
        grant = lock.acquire(
            subject,
            subject_kind=subject["kind"],
            run_id=run_id,
            honesty_level="SYNTHETIC-TESTED" if dry_run else "REAL-VERIFIED",
            protocol_sha256=prereg_sha,
            new_access=new_access,
            reason=reason,
        )
    except TestAccessRefused as exc:
        raise EvalError(
            "test_access_refused",
            f"{exc} reason_code={exc.reason_code}; a new subject needs --new-test-access with a reason of at least "
            "10 non-space characters",
        ) from exc
    write_test_access_record(Path(run_dir), grant, relpath=f"test/test_access/{lock_name}.json")
    return grant


# --------------------------------------------------------------------------- D-05 slide guard
@lru_cache(maxsize=8)
def _label_splits(path: str, mtime_ns: int, size: int) -> dict[str, frozenset[str]]:
    del mtime_ns, size  # cache key only: an edited CSV is re-read
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            columns = set(reader.fieldnames or ())
            if not {"slide_id", "split"} <= columns:
                raise EvalError("internal", "the label CSV must have slide_id and split columns")
            splits: dict[str, set[str]] = {}
            for row in reader:
                splits.setdefault((row["slide_id"] or "").strip(), set()).add((row["split"] or "").strip().lower())
    except OSError as exc:
        raise EvalError("internal", "the label CSV cannot be read") from exc
    return {slide: frozenset(values) for slide, values in splits.items()}


def assert_not_test_slide(slide_id: str, label_csv: Path | str, *, allow_non_cohort: bool = False) -> None:
    """Refuse (``test_slide_refused``, exit 2) a slide whose label-CSV split is ``test`` (D-05).

    A slide missing from the CSV is refused too unless *allow_non_cohort* (the CMU-1 benchmark path); a listed test slide is
    refused either way, and a slide listed under several splits is refused when any of them is ``test``.
    """
    path = Path(label_csv)
    try:
        stat = path.stat()
    except OSError as exc:
        raise EvalError("internal", "the label CSV cannot be read") from exc
    splits = _label_splits(str(path), stat.st_mtime_ns, stat.st_size).get(slide_id.strip())
    if splits is None:
        if allow_non_cohort:
            return
        raise EvalError("test_slide_refused", f"slide {slide_id} is not in the label CSV; only development slides reach M1")
    if "test" in splits:
        raise EvalError("test_slide_refused", f"slide {slide_id} belongs to the held-out test split and never reaches M1")


# --------------------------------------------------------------------------- memory guard and pass wrapper (D-32)
#: The purposes of an evaluation pass (D-32, D-45); each is a ``gpu_session`` purpose.
EVAL_PURPOSES = (
    "eval_retrieval",
    "eval_generation",
    "eval_judge",
    "eval_nli_cpu",
    "eval_index_build",
    "eval_systems",
)
MEMINFO_PATH = Path("/proc/meminfo")
SYNTHETIC_CORPUS_ENV = "WSI_ALLOW_SYNTHETIC_CORPUS"
_MEM_AVAILABLE = re.compile(r"^MemAvailable:\s+(\d+)\s+kB\s*$", re.MULTILINE)


def memory_available_gib(meminfo_path: Path | str = MEMINFO_PATH) -> float:
    """``MemAvailable`` of *meminfo_path* in GiB; an unreadable file or a missing field is ``internal``."""
    try:
        text = Path(meminfo_path).read_text(encoding="utf-8")
    except OSError as exc:
        raise EvalError("internal", "the memory information cannot be read") from exc
    match = _MEM_AVAILABLE.search(text)
    if match is None:
        raise EvalError("internal", "the memory information has no MemAvailable entry")
    return int(match.group(1)) / (1024 * 1024)


def require_memory(min_free_gib: float, *, what: str, meminfo_path: Path | str = MEMINFO_PATH) -> float:
    """Refuse (``insufficient_memory``, exit 5) when ``MemAvailable`` is below *min_free_gib*; returns the available GiB."""
    available = memory_available_gib(meminfo_path)
    if available < min_free_gib:
        raise EvalError(
            "insufficient_memory",
            f"{what} needs at least {min_free_gib:.1f} GiB of available memory, {available:.1f} GiB is available",
        )
    return available


class Yielder(Protocol):
    """What a pass needs of a yielder: Phase 14's ``PriorityYielder`` satisfies it (D-16)."""

    def maybe_yield(self, *, boundary: str) -> object | None: ...


def _priority_yielder_class(*, required: bool = True) -> type | None:
    """Phase 14's ``PriorityYielder`` (``wsi_ai.runtime.lease_yield``), imported lazily; absent is ``upstream_missing``."""
    try:
        from wsi_ai.runtime.lease_yield import PriorityYielder
    except ImportError as exc:
        if required:
            raise EvalError(
                "upstream_missing",
                "Phase 14's PriorityYielder (wsi_ai.runtime.lease_yield) is not importable; a real pass cannot yield",
            ) from exc
        return None
    return PriorityYielder


def load_priority_yielder(
    session: GpuSession | Any,
    *,
    jobs_db: Path | str,
    on_release: Callable[[], Mapping[str, Any] | None] | None = None,
    on_reacquire: Callable[[], float | None] | None = None,
) -> Yielder:
    """Build Phase 14's ``PriorityYielder`` over the session's lease and the production jobs DB (D-16, D-32)."""
    cls = _priority_yielder_class(required=True)
    assert cls is not None
    lease = getattr(session, "lease", None)
    if lease is None:
        raise EvalError("internal", "the pass holds no lease to yield")
    return cls(lease, Path(jobs_db), on_release=on_release, on_reacquire=on_reacquire)


@dataclass
class PassContext:
    """What an evaluation pass hands to its item loop: the held session and the boundary hook."""

    purpose: str
    run_id: str
    session: GpuSession
    yielder: Yielder | None
    min_free_gib: float
    boundaries: list[str] = field(default_factory=list)

    def boundary(self, i: int, n: int) -> object | None:
        """Call ``yielder.maybe_yield(boundary=f"item {i}/{n}")`` after item *i* of *n*; returns the yielder's event (or None)."""
        if not (isinstance(i, int) and isinstance(n, int) and 1 <= i <= n):
            raise ValueError("boundary needs 1 <= i <= n")
        label = f"item {i}/{n}"
        self.boundaries.append(label)
        if self.yielder is None:
            return None
        return self.yielder.maybe_yield(boundary=label)


@contextmanager
def eval_pass(
    purpose: str,
    *,
    run_id: str,
    host: str | None,
    min_free_gib: float,
    wait_s: float,
    yielder: Yielder | None = None,
    dry_run: bool,
    jobs_db: Path | str | None = None,
    on_release: Callable[[], Mapping[str, Any] | None] | None = None,
    on_reacquire: Callable[[], float | None] | None = None,
    meminfo_path: Path | str = MEMINFO_PATH,
) -> Iterator[PassContext]:
    """One model pass: lease, then unload Ollama, then the memory guard, then the item loop with boundary yields (D-32, R-26).

    ``gpu_session(device="cpu", mode="on", holder_kind="cli", holder_id=run_id, purpose=purpose, wait_s=wait_s)`` takes the
    shared lease and unloads every Ollama model (Phase 5 unloads all of them, F-14); ``MemAvailable >= min_free_gib`` is
    checked next (``insufficient_memory``, exit 5). There is no lease-off switch, and ``GpuBusyError`` (a held lease, a busy
    GPU) is ``gpu_busy`` (exit 5).

    *yielder* defaults to Phase 14's ``PriorityYielder`` over *jobs_db* (default ``<jobs_dir>/jobs.sqlite3``). Its absence
    refuses a real pass (``upstream_missing``, exit 4) before the lease is taken; a dry run goes without. *on_release* defaults
    to the D-32 behaviour (the judge pass unloads Ollama so Selene does not stay resident next to the app's Qwen; the generation
    and NLI passes release nothing here). *on_reacquire* runs after the default memory re-check of the reacquired lease; a
    caller adds its ``/api/ps`` and digest checks there.
    """
    if purpose not in EVAL_PURPOSES:
        raise ValueError(f"purpose must be one of {list(EVAL_PURPOSES)}")
    if not (isinstance(min_free_gib, (int, float)) and min_free_gib > 0):
        raise ValueError("min_free_gib must be positive")
    yielder_cls = _priority_yielder_class(required=not dry_run) if yielder is None else None
    try:
        with gpu_session(
            device="cpu",
            mode="on",
            holder_kind="cli",
            holder_id=run_id,
            purpose=purpose,
            wait_s=wait_s,
            ollama_host=host,
        ) as session:
            require_memory(min_free_gib, what=f"the {purpose} pass", meminfo_path=meminfo_path)
            active = yielder
            if active is None and yielder_cls is not None:

                def _release() -> Mapping[str, Any] | None:
                    if on_release is not None:
                        return on_release()
                    if purpose == "eval_judge":
                        unload_ollama_models(host)
                    return None

                def _reacquire() -> float | None:
                    require_memory(min_free_gib, what=f"the {purpose} pass", meminfo_path=meminfo_path)
                    return on_reacquire() if on_reacquire is not None else None

                database = Path(jobs_db) if jobs_db is not None else rt_paths.jobs_dir() / "jobs.sqlite3"
                active = yielder_cls(session.lease, database, on_release=_release, on_reacquire=_reacquire)
            yield PassContext(
                purpose=purpose, run_id=run_id, session=session, yielder=active, min_free_gib=float(min_free_gib)
            )
    except GpuBusyError as exc:
        raise EvalError("gpu_busy", f"the GPU is busy ({exc.reason}): {exc}") from exc


def refuse_synthetic_env(environ: Mapping[str, str], *, dry_run: bool) -> None:
    """Refuse (``synthetic_refused``, exit 2) a real command whose environment sets ``WSI_ALLOW_SYNTHETIC_CORPUS`` (D-11, D-35).

    Any non-empty value counts as set; only ``--allow-synthetic-dry-run`` (the synthetic tests) lifts the refusal.
    """
    if dry_run:
        return
    if environ.get(SYNTHETIC_CORPUS_ENV):
        raise EvalError(
            "synthetic_refused",
            f"{SYNTHETIC_CORPUS_ENV} is set in the environment; unset it, or run with --allow-synthetic-dry-run "
            "(SYNTHETIC-TESTED output, never publishable)",
        )
