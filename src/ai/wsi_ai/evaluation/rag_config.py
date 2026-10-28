"""Phase 17 RAG evaluation config, protocol and frozen-file models plus absolute path resolution (17-08; D-08, D-09, D-52).

Torch-free: the standard library, ``pydantic``, ``PyYAML`` and the Phase 5/17 modules ``wsi_ai.runtime.paths``,
``wsi_ai.evaluation.records`` and ``wsi_ai.tasks.task_config`` only.

* **``EvalRagConfig``** is ``experiments/configs/eval_rag_v1.yaml`` (``eval-rag-config/1.0``, D-08). Unknown keys are
  refused (``extra="forbid"``). ``m1_sources`` must stay ``null`` (F-08): the chosen inference ids go to the git-ignored
  ``<run>/m1_sources.json`` and only its sha256 reaches the run manifest. ``index_id`` also stays ``null`` in the tracked
  file so ``cfgsha8`` is stable; ``freeze`` records the index id inside the rcfg payload of the frozen file.
* **``resolve_paths``** returns one absolute :class:`pathlib.Path` per D-52 location, from the ``wsi_ai.runtime.paths``
  helpers or from repo-root-relative YAML entries, never from the CWD. A path outside the repository is refused with
  ``path_outside_repo`` (exit 2) unless it lies inside ``tempfile.gettempdir()``; an absolute YAML entry is accepted only
  in a dry run. Error messages name the field, never the offending value.
* **``RagProtocol`` / ``RagFrozen``** model ``eval_protocol_rag.yaml`` (``eval-protocol-rag/1.0``) and
  ``eval_protocol_rag.frozen.json`` (``eval-protocol-rag-frozen/1.0``, D-09); the loaders return the sha256 of the file
  bytes next to the model, which is the value the manifest records.

``EvalError`` and ``EXIT_BY_CODE`` live here (the lowest layer of the Phase 17 run plumbing) and are re-exported by
``wsi_ai.evaluation.rag_run``, so ``rag_run.EvalError`` is the same class (an internal-structure choice that avoids a
circular import).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from wsi_ai.evaluation.records import FINGERPRINT_PATTERN, canonical_json
from wsi_ai.runtime import paths as rt_paths
from wsi_ai.tasks.task_config import TASK_ID_PATTERN

RAG_CONFIG_SCHEMA = "eval-rag-config/1.0"
RAG_PROTOCOL_SCHEMA = "eval-protocol-rag/1.0"
RAG_FROZEN_SCHEMA = "eval-protocol-rag-frozen/1.0"

PROTOCOL_FILENAME = "eval_protocol_rag.yaml"
FROZEN_FILENAME = "eval_protocol_rag.frozen.json"

_INDEX_ID_PATTERN = re.compile(r"^idx_[0-9a-f]{16}$")
_ISO_UTC_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

# --------------------------------------------------------------------------- errors
#: D-11 exit table plus the two additions of 17-08 (``gpu_busy`` 5, ``upstream_missing`` 4; F-14) ``no_trained_model`` 2 (17-22) and ``label_provenance_invalid`` 2 (ADR-64).
EXIT_BY_CODE: dict[str, int] = {
    # 2: guard refusal
    "protocol_not_frozen": 2,
    "protocol_changed": 2,
    "config_drift": 2,
    "test_access_refused": 2,
    "test_slide_refused": 2,
    "synthetic_refused": 2,
    "gold_span_stale": 2,
    "unjudged_pool": 2,
    "too_early_for_round2": 2,
    "label_provenance_invalid": 2,  # ADR-64: a malformed or inconsistent label-provenance declaration
    "path_outside_repo": 2,
    "no_trained_model": 2,  # 17-22 addition: select-m1 without a registered trained model (D-02), flagged
    # 3: release-blocking audit
    "provenance_errors": 3,
    "index_registry_errors": 3,
    "kg_structural_errors": 3,
    "filter_parity_mismatch": 3,
    "fixture_leak": 3,
    # 4: runtime missing
    "nli_runtime_missing": 4,
    "evaluator_missing": 4,
    "evaluator_digest_mismatch": 4,
    "llm_unavailable": 4,
    "llm_model_missing": 4,
    "index_unavailable": 4,
    "upstream_missing": 4,
    # 5: resources
    "insufficient_memory": 5,
    "gpu_busy": 5,
    # 6: internal
    "internal": 6,
}


class EvalError(Exception):
    """A Phase 17 evaluation refusal: a machine-readable ``error_code`` with its D-11 exit status."""

    def __init__(self, error_code: str, message: str) -> None:
        if error_code not in EXIT_BY_CODE:
            raise ValueError(f"unknown evaluation error code {error_code!r}")
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.exit_code = EXIT_BY_CODE[error_code]

    def to_json(self) -> str:
        """The stderr line of every command: ``{"error": code, "message": text}`` (D-11)."""
        return json.dumps({"error": self.error_code, "message": self.message}, sort_keys=True, ensure_ascii=False)


class RagConfigError(ValueError):
    """The config, protocol or frozen file cannot be read or has the wrong shape (messages carry no path)."""


# --------------------------------------------------------------------------- config model
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _positive_ints(values: tuple[int, ...], name: str) -> tuple[int, ...]:
    if not values or any(v < 1 for v in values):
        raise ValueError(f"{name} must be a non-empty list of positive integers")
    return values


class KSpec(_Strict):
    """Cut-offs (D-08 ``k``)."""

    recall: tuple[int, ...] = (3, 5, 10)
    ndcg: tuple[int, ...] = (5, 10)
    mrr: int = Field(default=10, ge=1)
    pool_depth: int = Field(default=10, ge=1)
    prompt: int = Field(default=6, ge=1)

    @field_validator("recall", "ndcg")
    @classmethod
    def _cutoffs(cls, value: tuple[int, ...], info: Any) -> tuple[int, ...]:
        return _positive_ints(value, info.field_name)


class TuningGrid(_Strict):
    """The 3 x 3 development grid with ``k_vec`` fixed at 20 (D-08, D-20). tau is ``RetrieverConfig.similarity_floor`` (F-20)."""

    tau: tuple[float, ...] = (0.3, 0.4, 0.5)
    w_kg: tuple[float, ...] = (0.5, 0.7, 1.0)
    k_vec: int = Field(default=20, ge=1)

    @field_validator("tau")
    @classmethod
    def _tau(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value or any(not 0.0 <= v <= 1.0 for v in value):
            raise ValueError("tau must be a non-empty list of values in [0, 1]")
        return value

    @field_validator("w_kg")
    @classmethod
    def _w_kg(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value or any(v <= 0.0 for v in value):
            raise ValueError("w_kg must be a non-empty list of positive values")
        return value


class EmbedderAB(_Strict):
    enabled: bool = True
    challenger: str = Field(default="ollama:qwen3-embedding:0.6b", min_length=1)
    adopt_min_gain: float = Field(default=0.03, ge=0.0)
    vi_max_drop: float = Field(default=0.01, ge=0.0)


class Conditions(_Strict):
    generation: tuple[str, ...] = ("R0", "R1", "R2", "R3")
    optional: tuple[str, ...] = ("R3-O", "R3-ENPIVOT", "R3-DM")
    safety: tuple[str, ...] = ("SHIP", "NOROUTER", "R3-P")


class Evaluators(_Strict):
    nli: str = Field(default="nli_mdeberta_v3_xnli", min_length=1)
    judge: str = Field(default="selene_1_mini_q4km", min_length=1)


class Seeds(_Strict):
    pool: int = 1337
    bootstrap: int = 1337
    permutation: int = 1337
    human_sample: int = 1337
    suite_split: int = 1337


class Permutation(_Strict):
    exact_max_groups: int = Field(default=16, ge=1)
    mc_flips: int = Field(default=10000, ge=1)


class MinFreeGib(_Strict):
    generator: float = Field(default=3.0, gt=0.0)
    judge: float = Field(default=5.0, gt=0.0)
    nli: float = Field(default=2.0, gt=0.0)
    embed: float = Field(default=1.5, gt=0.0)


class RagPathOverrides(_Strict):
    """Optional ``paths:`` overrides of the helper defaults (D-08). Entries are repo-root-relative (absolute only in a dry run)."""

    knowledge_dir: str | None = None
    indexes_dir: str | None = None
    processed_dir: str | None = None
    raw_dir: str | None = None
    models_dir: str | None = None
    encoder_weights_dir: str | None = None
    evaluators_dir: str | None = None
    assistant_dir: str | None = None
    audit_db: str | None = None
    jobs_dir: str | None = None
    eval_locks_dir: str | None = None
    gold_set: str | None = None
    report_items: str | None = None
    safety_suite: str | None = None
    poison_fixtures: str | None = None
    label_csv: str | None = None
    protocol: str | None = None
    frozen: str | None = None
    runs_dir: str | None = None

    @field_validator("*")
    @classmethod
    def _entry(cls, value: str | None) -> str | None:
        if value is not None and (not value.strip() or "\x00" in value):
            raise ValueError("a path entry must be a non-empty string")
        return value


class EvalRagConfig(_Strict):
    """``eval_rag_v1.yaml`` (``eval-rag-config/1.0``); every default is the D-08 value."""

    schema_version: Literal["eval-rag-config/1.0"] = RAG_CONFIG_SCHEMA
    task_id: str = "tcga_nsclc_luad_lusc"
    gold_set: str = "knowledge/eval/gold_v1"
    report_items: str = "knowledge/eval/gold_v1/report_items.jsonl"
    safety_suite: str = "knowledge/eval/safety_v1/items.jsonl"
    poison_fixtures: str = "experiments/fixtures/poisoned_v1"
    label_csv: str = "data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv"
    index_id: str | None = None
    systems: tuple[Literal["R1", "R2", "R3"], ...] = ("R1", "R2", "R3")
    baseline_bm25: bool = False
    k: KSpec = KSpec()
    tuning_grid: TuningGrid = TuningGrid()
    tuning_min_gain: float = Field(default=0.02, ge=0.0)
    embedder_ab: EmbedderAB = EmbedderAB()
    conditions: Conditions = Conditions()
    m1_sources: None = None
    deployed_model_ids: tuple[str, ...] = (
        "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1",
        "tcga_nsclc_v0_abmil_resnet50trunc_v1",
    )
    evaluators: Evaluators = Evaluators()
    judge_num_ctx: int = Field(default=4096, ge=1)
    seeds: Seeds = Seeds()
    bootstrap_B: int = Field(default=10000, ge=1)
    kappa_bootstrap_B: int = Field(default=2000, ge=1)
    permutation: Permutation = Permutation()
    min_free_gib: MinFreeGib = MinFreeGib()
    lease_wait_s: int = Field(default=1800, ge=0)
    paths: RagPathOverrides = RagPathOverrides()

    @field_validator("m1_sources", mode="before")
    @classmethod
    def _m1_sources_stay_null(cls, value: object) -> None:
        if value is not None:
            raise ValueError(
                "m1_sources must stay null in a tracked config; the chosen inference ids go to <run>/m1_sources.json (F-08)"
            )

    @field_validator("task_id")
    @classmethod
    def _task_id(cls, value: str) -> str:
        if TASK_ID_PATTERN.fullmatch(value) is None:
            raise ValueError("task_id does not match the task id pattern")
        return value

    @field_validator("index_id")
    @classmethod
    def _index_id(cls, value: str | None) -> str | None:
        if value is not None and _INDEX_ID_PATTERN.fullmatch(value) is None:
            raise ValueError("index_id must be null or match ^idx_[0-9a-f]{16}$")
        return value

    @field_validator("gold_set", "report_items", "safety_suite", "poison_fixtures", "label_csv")
    @classmethod
    def _path_entry(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("a path entry must be a non-empty string")
        return value

    @field_validator("systems", "deployed_model_ids")
    @classmethod
    def _non_empty_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value or len(set(value)) != len(value):
            raise ValueError("expected a non-empty list without duplicates")
        return value


@dataclass(frozen=True)
class LoadedConfig:
    """A validated config with its identity: ``sha256`` and ``cfgsha8`` hash the canonical JSON of the parsed YAML (D-07)."""

    cfg: EvalRagConfig
    sha256: str
    cfgsha8: str
    path: Path


def _read_yaml_mapping(path: Path, what: str) -> dict:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise RagConfigError(f"the {what} file cannot be read") from exc
    try:
        parsed = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RagConfigError(f"the {what} file is not valid YAML") from exc
    if not isinstance(parsed, dict):
        raise RagConfigError(f"the {what} file must hold a mapping at the top level")
    return parsed


def load_rag_config(path: Path | str) -> LoadedConfig:
    """Parse and validate *path*; ``cfgsha8`` is ``sha256(canonical_json(parsed YAML))[:8]`` (D-07)."""
    target = Path(path)
    parsed = _read_yaml_mapping(target, "evaluation config")
    cfg = EvalRagConfig.model_validate(parsed)
    digest = hashlib.sha256(canonical_json(parsed).encode("utf-8")).hexdigest()
    return LoadedConfig(cfg=cfg, sha256=digest, cfgsha8=digest[:8], path=target)


# --------------------------------------------------------------------------- protocol and frozen models
class RagProtocol(BaseModel):
    """``eval_protocol_rag.yaml`` (``eval-protocol-rag/1.0``, D-09).

    Only the envelope is enforced here; the D-09 blocks (primary metrics, Holm families, CI methods, kappa rule, human
    sample plan, covered rules, publication rule, judge options, splits, wording rule) pass through unchanged and are bound
    by the file sha256, which is the pre-registration identity (``protocol_prereg_sha256``).
    """

    model_config = ConfigDict(extra="allow")

    schema_: Literal["eval-protocol-rag/1.0"] = Field(alias="schema")
    protocol_version: int = Field(ge=1)
    status: Literal["template", "frozen"]


class RagRetrievalFreeze(_Strict):
    """``frozen.retrieval``: the stage-one freeze (D-09). ``rcfg_payload`` carries the index id (see module doc)."""

    rcfg: str
    rcfg_payload: dict[str, Any] | None = None
    tuned_params: dict[str, Any]
    embedder: dict[str, Any]
    frozen_at: str

    @field_validator("rcfg")
    @classmethod
    def _rcfg(cls, value: str) -> str:
        return _fingerprint(value, "rcfg")

    @field_validator("frozen_at")
    @classmethod
    def _frozen_at(cls, value: str) -> str:
        return _iso_utc(value)


class RagJointFreeze(_Strict):
    """``frozen.joint``: the only source of test-access subjects (D-09, D-10, F-01).

    ``gcfg_payload`` holds the generation identity whose ``rcfg`` entry is the rcfg fingerprint the generation config was
    frozen over; ``scfg_payload`` is ``{gcfg, suite_sha256}``.
    """

    rcfg: str
    gcfg: str
    scfg: str
    gcfg_payload: dict[str, Any]
    scfg_payload: dict[str, Any] | None = None
    language_adherence_thresholds: dict[str, Any]
    rcfg_changed_reason: str | None = None
    frozen_at: str

    @field_validator("rcfg")
    @classmethod
    def _rcfg(cls, value: str) -> str:
        return _fingerprint(value, "rcfg")

    @field_validator("gcfg")
    @classmethod
    def _gcfg(cls, value: str) -> str:
        return _fingerprint(value, "gcfg")

    @field_validator("scfg")
    @classmethod
    def _scfg(cls, value: str) -> str:
        return _fingerprint(value, "scfg")

    @field_validator("frozen_at")
    @classmethod
    def _frozen_at(cls, value: str) -> str:
        return _iso_utc(value)


class RagFrozen(_Strict):
    """``eval_protocol_rag.frozen.json`` (``eval-protocol-rag-frozen/1.0``); either block is absent until its stage ran."""

    schema_: Literal["eval-protocol-rag-frozen/1.0"] = Field(default=RAG_FROZEN_SCHEMA, alias="schema")
    retrieval: RagRetrievalFreeze | None = None
    joint: RagJointFreeze | None = None

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


def _fingerprint(value: str, prefix: str) -> str:
    match = FINGERPRINT_PATTERN.fullmatch(value)
    if match is None or match.group(1) != prefix:
        raise ValueError(f"expected a {prefix}_<16 hex> fingerprint")
    return value


def _iso_utc(value: str) -> str:
    if _ISO_UTC_PATTERN.fullmatch(value) is None:
        raise ValueError("expected an ISO-8601 UTC timestamp such as 2026-10-25T12:00:00Z")
    return value


@dataclass(frozen=True)
class LoadedProtocol:
    protocol: RagProtocol
    sha256: str
    path: Path


@dataclass(frozen=True)
class LoadedFrozen:
    frozen: RagFrozen
    sha256: str
    path: Path


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_rag_protocol(path: Path | str) -> LoadedProtocol:
    """Validate the pre-registration YAML; a missing file is ``protocol_not_frozen`` (exit 2)."""
    target = Path(path)
    if not target.is_file():
        raise EvalError("protocol_not_frozen", "the RAG evaluation protocol file does not exist")
    parsed = _read_yaml_mapping(target, "RAG evaluation protocol")
    protocol = RagProtocol.model_validate(parsed)
    return LoadedProtocol(protocol=protocol, sha256=_file_sha256(target), path=target)


def load_rag_frozen(path: Path | str) -> LoadedFrozen:
    """Validate the freeze file; a missing file is ``protocol_not_frozen`` (exit 2)."""
    target = Path(path)
    if not target.is_file():
        raise EvalError("protocol_not_frozen", "the RAG evaluation freeze file does not exist")
    try:
        parsed = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RagConfigError("the RAG evaluation freeze file is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise RagConfigError("the RAG evaluation freeze file must hold an object")
    return LoadedFrozen(frozen=RagFrozen.model_validate(parsed), sha256=_file_sha256(target), path=target)


def atomic_write_text(path: Path | str, text: str) -> Path:
    """Write *text* to *path* atomically (temp file, flush, fsync, ``os.replace``) and return the path."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target


def write_rag_frozen(path: Path | str, frozen: RagFrozen | dict) -> str:
    """Validate and atomically write the freeze file; returns the sha256 of the written bytes."""
    model = frozen if isinstance(frozen, RagFrozen) else RagFrozen.model_validate(frozen)
    payload = model.model_dump(mode="json", by_alias=True)
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    target = atomic_write_text(path, text)
    return _file_sha256(target)


# --------------------------------------------------------------------------- path resolution
@dataclass(frozen=True)
class ResolvedPaths:
    """The D-52 resolved set: every field is an absolute :class:`~pathlib.Path` contained in the repository or the temp dir."""

    knowledge_dir: Path
    indexes_dir: Path
    processed_dir: Path
    raw_dir: Path
    models_dir: Path
    encoder_weights_dir: Path
    evaluators_dir: Path
    assistant_dir: Path
    audit_db: Path
    jobs_dir: Path
    eval_locks_dir: Path
    gold_set: Path
    report_items: Path
    safety_suite: Path
    poison_fixtures: Path
    label_csv: Path
    protocol: Path
    frozen: Path
    runs_dir: Path

    def as_dict(self) -> dict[str, Path]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def labels(self) -> dict[str, str]:
        """Leak-free labels for the manifest (F-02): ``relative_to_repo`` inside the repo, ``tmp:<name>`` in the temp dir."""
        out: dict[str, str] = {}
        for name, path in self.as_dict().items():
            out[name] = _label(name, path)
        return out

    def absolute_strings(self) -> dict[str, str]:
        """Absolute strings for stdout and the git-ignored ``preflight.json`` only (never the manifest)."""
        return rt_paths.resolved_paths_summary(**self.as_dict())


def _repo_resolved() -> Path:
    return rt_paths.repo_root().resolve()


def _tmp_resolved() -> Path:
    return Path(tempfile.gettempdir()).resolve()


def _inside_repo(resolved: Path) -> bool:
    root = _repo_resolved()
    return resolved == root or resolved.is_relative_to(root)


def _inside_tmp(resolved: Path) -> bool:
    tmp = _tmp_resolved()
    return resolved != tmp and resolved.is_relative_to(tmp)


def _label(name: str, path: Path) -> str:
    resolved = Path(path).resolve()
    if _inside_repo(resolved):
        return rt_paths.relative_to_repo(resolved)
    if _inside_tmp(resolved):
        return f"tmp:{name}"
    return rt_paths.relative_to_repo(resolved)  # unreachable for a ResolvedPaths built by resolve_paths


def _checked(name: str, path: Path) -> Path:
    resolved = Path(path).resolve()
    if not (_inside_repo(resolved) or _inside_tmp(resolved)):
        raise EvalError(
            "path_outside_repo",
            f"{name} resolves outside the repository (and the system temp directory); refused",
        )
    return resolved


def _entry_path(name: str, raw: str, *, dry_run: bool) -> Path:
    """A YAML path entry: repo-root-relative; an absolute or ``~`` entry only in a dry run."""
    if rt_paths.is_absolute_path_string(raw) or Path(raw).is_absolute():
        if not dry_run:
            raise EvalError(
                "path_outside_repo",
                f"{name}: absolute paths in the evaluation config are accepted only with a dry run",
            )
        return _checked(name, Path(raw).expanduser())
    return _checked(name, rt_paths.repo_root() / raw)


def _assistant_dir_default() -> Path:
    value = os.environ.get("WSI_ASSISTANT_DIR")
    if not value:
        return rt_paths.data_root() / "assistant"
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise rt_paths.PathConfigError(
            "WSI_ASSISTANT_DIR must be an absolute path; unset it to use the repository default."
        )
    return path


def resolve_paths(cfg: EvalRagConfig, *, dry_run: bool = False) -> ResolvedPaths:
    """Resolve every D-52 location to an absolute path once (never CWD-relative) and contain it (T-17-08-01).

    Precedence per entry: ``cfg.paths.<name>`` override, then the top-level config entry (gold set, report items, suite,
    fixtures, label CSV), then the ``wsi_ai.runtime.paths`` helper default. ``evaluators_dir`` defaults to
    ``data/models/evaluators`` (D-28); ``assistant_dir`` and ``audit_db`` are the production locations, read only by
    ``audit --include-production``.
    """
    over = cfg.paths

    def pick(name: str, default: Path | None = None, *, own: str | None = None) -> Path:
        override = getattr(over, name)
        if override is not None:
            return _entry_path(f"paths.{name}", override, dry_run=dry_run)
        if own is not None:
            return _entry_path(name, own, dry_run=dry_run)
        assert default is not None
        return _checked(name, default)

    try:
        data = rt_paths.data_root()
        assistant = pick("assistant_dir", _assistant_dir_default())
        audit_default = assistant / "audit.sqlite3"
        resolved = ResolvedPaths(
            knowledge_dir=pick("knowledge_dir", rt_paths.knowledge_dir()),
            indexes_dir=pick("indexes_dir", rt_paths.rag_indexes_dir()),
            processed_dir=pick("processed_dir", rt_paths.processed_dir()),
            raw_dir=pick("raw_dir", rt_paths.raw_data_dir()),
            models_dir=pick("models_dir", rt_paths.models_dir()),
            encoder_weights_dir=pick("encoder_weights_dir", rt_paths.encoder_weights_dir()),
            evaluators_dir=pick("evaluators_dir", data / "models" / "evaluators"),
            assistant_dir=assistant,
            audit_db=pick("audit_db", audit_default),
            jobs_dir=pick("jobs_dir", rt_paths.jobs_dir()),
            eval_locks_dir=pick("eval_locks_dir", rt_paths.eval_locks_dir()),
            gold_set=pick("gold_set", own=cfg.gold_set),
            report_items=pick("report_items", own=cfg.report_items),
            safety_suite=pick("safety_suite", own=cfg.safety_suite),
            poison_fixtures=pick("poison_fixtures", own=cfg.poison_fixtures),
            label_csv=pick("label_csv", own=cfg.label_csv),
            protocol=pick("protocol", rt_paths.experiments_configs_dir() / PROTOCOL_FILENAME),
            frozen=pick("frozen", rt_paths.experiments_configs_dir() / FROZEN_FILENAME),
            runs_dir=pick("runs_dir", rt_paths.experiments_runs_dir()),
        )
    except rt_paths.PathConfigError as exc:
        # A relative WSI_* value or a broken repo root: a guard refusal that names the variable, not the value.
        raise EvalError("path_outside_repo", str(exc)) from exc
    return resolved
