"""Generation settings from ``WSI_*`` env or Phase 14 job-spec mappings (D-05).

stdlib plus ``wsi_ai.runtime`` and ``wsi_ai.generation`` modules only; API-safe.

Paths never depend on the CWD (R-25, R-42): unset values come from
:mod:`wsi_ai.runtime.paths` (``data_root``, never a ``data_dir`` spelling); an
env value passes through ``expanduser()`` and must then be absolute, else Phase
5's :class:`~wsi_ai.runtime.paths.PathConfigError`.  Library settings are
strict: an unknown ``WSI_LLM_*``/``WSI_OLLAMA_*`` key raises
:class:`~wsi_ai.generation.errors.GenerationConfigError` (T-13-01), because the
backend's ``extra="ignore"`` would silently drop typos.

``allow_fixture_evidence`` is deliberately **not** a setting (R-45): it has no
env key, no ``from_mapping`` key (an attempt raises), and no ``KNOWN_ENV_KEYS``
entry.  It exists only as ``GenerationRequest.allow_fixture_evidence``.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.generation.errors import GenerationConfigError
from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.runtime import paths
from wsi_ai.runtime.gpu_lease import DEFAULT_OLLAMA_HOST, GpuLeaseConfigError, resolve_ollama_host
from wsi_ai.runtime.paths import PathConfigError

PROVIDER_ENV = "WSI_LLM_PROVIDER"
FAKE_SCENARIO_ENV = "WSI_LLM_FAKE_SCENARIO"
MODEL_ENV = "WSI_LLM_MODEL"
NUM_CTX_ENV = "WSI_LLM_NUM_CTX"
NUM_THREAD_ENV = "WSI_LLM_NUM_THREAD"
KEEP_ALIVE_ENV = "WSI_LLM_KEEP_ALIVE"
MAX_REPAIRS_REPORT_ENV = "WSI_LLM_MAX_REPAIRS_REPORT"
MAX_REPAIRS_FOLLOWUP_ENV = "WSI_LLM_MAX_REPAIRS_FOLLOWUP"
NUM_PREDICT_REPORT_ENV = "WSI_LLM_NUM_PREDICT_REPORT"
NUM_PREDICT_FOLLOWUP_ENV = "WSI_LLM_NUM_PREDICT_FOLLOWUP"
FIRST_CHUNK_TIMEOUT_ENV = "WSI_LLM_FIRST_CHUNK_TIMEOUT_S"
IDLE_TIMEOUT_ENV = "WSI_LLM_IDLE_TIMEOUT_S"
TOTAL_TIMEOUT_ENV = "WSI_LLM_TOTAL_TIMEOUT_S"
OLLAMA_HOST_ENV = "WSI_OLLAMA_HOST"
PROBE_TIMEOUT_ENV = "WSI_OLLAMA_PROBE_TIMEOUT_S"
ASSISTANT_DIR_ENV = "WSI_ASSISTANT_DIR"
AUDIT_STORE_RAW_ENV = "WSI_AUDIT_STORE_RAW"
KNOWLEDGE_DIR_ENV = "WSI_KNOWLEDGE_DIR"
ALLOW_SYNTHETIC_ENV = "WSI_ALLOW_SYNTHETIC_MODELS"
ALLOW_FAKE_LLM_ENV = "WSI_ALLOW_FAKE_LLM"

#: Every ``WSI_LLM_*``/``WSI_OLLAMA_*`` key this module reads.  An env mapping
#: holding any other key with those prefixes is rejected (T-13-01).
KNOWN_ENV_KEYS = frozenset(
    {
        PROVIDER_ENV,
        FAKE_SCENARIO_ENV,
        MODEL_ENV,
        NUM_CTX_ENV,
        NUM_THREAD_ENV,
        KEEP_ALIVE_ENV,
        MAX_REPAIRS_REPORT_ENV,
        MAX_REPAIRS_FOLLOWUP_ENV,
        NUM_PREDICT_REPORT_ENV,
        NUM_PREDICT_FOLLOWUP_ENV,
        FIRST_CHUNK_TIMEOUT_ENV,
        IDLE_TIMEOUT_ENV,
        TOTAL_TIMEOUT_ENV,
        OLLAMA_HOST_ENV,
        PROBE_TIMEOUT_ENV,
        ASSISTANT_DIR_ENV,
        AUDIT_STORE_RAW_ENV,
        KNOWLEDGE_DIR_ENV,
        ALLOW_SYNTHETIC_ENV,
        ALLOW_FAKE_LLM_ENV,
    }
)

#: The exact ``from_mapping``/``to_mapping`` key set (D-05).  ``probe_timeout_s``,
#: the directory defaults, and the two test-double gates have no mapping key;
#: ``allow_fixture_evidence`` must never gain one (R-45).
MAPPING_KEYS = frozenset(
    {
        "provider",
        "fake_scenario",
        "host",
        "model",
        "num_ctx",
        "num_thread",
        "keep_alive",
        "timeouts",
        "max_repairs",
        "num_predict",
        "audit_store_raw",
    }
)

DEFAULT_PROVIDER = "ollama"
DEFAULT_FAKE_SCENARIO = "normal"
DEFAULT_MODEL = "qwen2.5:7b-instruct-q4_K_M"
DEFAULT_NUM_CTX = 8192
DEFAULT_KEEP_ALIVE = "10m"
DEFAULT_PROBE_TIMEOUT_S = 1.0
DEFAULT_MAX_REPAIRS_REPORT = 2
DEFAULT_MAX_REPAIRS_FOLLOWUP = 1
DEFAULT_NUM_PREDICT_REPORT = 700
DEFAULT_NUM_PREDICT_FOLLOWUP = 400
DEFAULT_FIRST_CHUNK_TIMEOUT_S = 180.0
DEFAULT_IDLE_TIMEOUT_S = 60.0
DEFAULT_TOTAL_TIMEOUT_S = 300.0

MIN_NUM_CTX = 4096
MAX_NUM_CTX = 32768
MIN_NUM_THREAD = 1
MAX_NUM_THREAD = 16

_TRUE_WORDS = frozenset({"true", "1", "yes"})
_FALSE_WORDS = frozenset({"false", "0", "no"})


def _parse_bool(raw: Any, var: str) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in _TRUE_WORDS:
        return True
    if text in _FALSE_WORDS:
        return False
    raise GenerationConfigError(f"{var} must be a boolean (true/false/1/0/yes/no).")


def _parse_int(raw: Any, var: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        raise GenerationConfigError(f"{var} must be an integer.")
    try:
        value = int(str(raw).strip())
    except ValueError:
        raise GenerationConfigError(f"{var} must be an integer.") from None
    return value


def _parse_float(raw: Any, var: str) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise GenerationConfigError(f"{var} must be a number of seconds.")
    try:
        value = float(str(raw).strip())
    except ValueError:
        raise GenerationConfigError(f"{var} must be a number of seconds.") from None
    if not math.isfinite(value) or value <= 0:
        raise GenerationConfigError(f"{var} must be a positive number of seconds.")
    return value


def _check_unknown_env_keys(env: Mapping[str, str]) -> None:
    unknown = sorted(
        k
        for k in env
        if (k.startswith("WSI_LLM_") or k.startswith("WSI_OLLAMA_")) and k not in KNOWN_ENV_KEYS
    )
    if unknown:
        raise GenerationConfigError(f"Unknown setting {unknown[0]}.")


def _resolve_assistant_dir(env: Mapping[str, str]) -> Path:
    """``$WSI_ASSISTANT_DIR`` or ``<data>/assistant``; env values must be absolute."""
    value = env.get(ASSISTANT_DIR_ENV)
    if value is None or value == "":
        return paths.data_root() / "assistant"
    expanded = Path(value).expanduser()
    if not expanded.is_absolute():
        raise PathConfigError(
            f"{ASSISTANT_DIR_ENV} must be an absolute path; unset it to use the repository default."
        )
    return expanded


def _resolve_host(raw: Any) -> str:
    """Loopback-only host; a missing value falls back to the default (never os.environ)."""
    if raw is None:
        raw = DEFAULT_OLLAMA_HOST
    try:
        return resolve_ollama_host(str(raw))
    except GpuLeaseConfigError:
        raise GenerationConfigError(
            f"{OLLAMA_HOST_ENV} must be an http(s) loopback URL."
        ) from None


def _check_model(model: Any) -> str:
    name = str(model)
    if name not in LLM_SPECS:
        raise GenerationConfigError(f"Unknown model {name!r}; not a registered LLM spec.")
    return name


@dataclass(frozen=True)
class GenerationSettings:
    """Frozen generation configuration (D-05)."""

    provider: str = DEFAULT_PROVIDER
    fake_scenario: str = DEFAULT_FAKE_SCENARIO
    host: str = DEFAULT_OLLAMA_HOST
    probe_timeout_s: float = DEFAULT_PROBE_TIMEOUT_S
    model: str = DEFAULT_MODEL
    num_ctx: int = DEFAULT_NUM_CTX
    num_thread: int | None = None
    keep_alive: str = DEFAULT_KEEP_ALIVE
    max_repairs_report: int = DEFAULT_MAX_REPAIRS_REPORT
    max_repairs_followup: int = DEFAULT_MAX_REPAIRS_FOLLOWUP
    num_predict_report: int = DEFAULT_NUM_PREDICT_REPORT
    num_predict_followup: int = DEFAULT_NUM_PREDICT_FOLLOWUP
    first_chunk_timeout_s: float = DEFAULT_FIRST_CHUNK_TIMEOUT_S
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S
    total_timeout_s: float = DEFAULT_TOTAL_TIMEOUT_S
    assistant_dir: Path = field(default_factory=lambda: paths.data_root() / "assistant")
    audit_store_raw: bool = True
    knowledge_dir: Path = field(default_factory=lambda: paths.repo_root() / "knowledge")
    allow_synthetic: bool = False
    allow_fake_llm: bool = False

    def __post_init__(self) -> None:
        if self.provider not in ("ollama", "fake"):
            raise GenerationConfigError("provider must be 'ollama' or 'fake'.")
        if not isinstance(self.fake_scenario, str) or not self.fake_scenario:
            raise GenerationConfigError("fake_scenario must be a non-empty scenario name.")
        _check_model(self.model)
        if not (MIN_NUM_CTX <= self.num_ctx <= MAX_NUM_CTX):
            raise GenerationConfigError(f"num_ctx must be within {MIN_NUM_CTX}-{MAX_NUM_CTX}.")
        if self.num_thread is not None and not (MIN_NUM_THREAD <= self.num_thread <= MAX_NUM_THREAD):
            raise GenerationConfigError(
                f"num_thread must be within {MIN_NUM_THREAD}-{MAX_NUM_THREAD}."
            )
        if not isinstance(self.keep_alive, str) or not self.keep_alive:
            raise GenerationConfigError("keep_alive must be a non-empty duration string.")
        for value in (
            self.probe_timeout_s,
            self.first_chunk_timeout_s,
            self.idle_timeout_s,
            self.total_timeout_s,
        ):
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise GenerationConfigError("timeouts must be positive numbers of seconds.")
        if not 0 <= self.max_repairs_report <= 2:
            raise GenerationConfigError("max_repairs report must be within 0-2.")
        if not 0 <= self.max_repairs_followup <= 1:
            raise GenerationConfigError("max_repairs followup must be within 0-1.")
        if self.num_predict_report < 1 or self.num_predict_followup < 1:
            raise GenerationConfigError("num_predict values must be positive integers.")
        try:
            _resolve_host(self.host)
        except GenerationConfigError as exc:
            raise GenerationConfigError(str(exc)) from None
        for directory in (self.assistant_dir, self.knowledge_dir):
            if not Path(directory).is_absolute():
                raise PathConfigError("assistant_dir and knowledge_dir must be absolute paths.")

    @property
    def audit_db(self) -> Path:
        """Append-only audit database (R-18): ``<assistant_dir>/audit.sqlite3``."""
        return Path(self.assistant_dir) / "audit.sqlite3"

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> GenerationSettings:
        """Settings from *environ* (default ``os.environ``); see D-05 for the table."""
        env: Mapping[str, str] = os.environ if environ is None else environ
        _check_unknown_env_keys(env)

        def _optional(var: str) -> str | None:
            value = env.get(var)
            return value if value else None

        num_thread_raw = _optional(NUM_THREAD_ENV)
        return cls(
            provider=env.get(PROVIDER_ENV, DEFAULT_PROVIDER),
            fake_scenario=env.get(FAKE_SCENARIO_ENV, DEFAULT_FAKE_SCENARIO),
            host=_resolve_host(_optional(OLLAMA_HOST_ENV)),
            probe_timeout_s=(
                _parse_float(env[PROBE_TIMEOUT_ENV], PROBE_TIMEOUT_ENV)
                if PROBE_TIMEOUT_ENV in env and env[PROBE_TIMEOUT_ENV] != ""
                else DEFAULT_PROBE_TIMEOUT_S
            ),
            model=env.get(MODEL_ENV, DEFAULT_MODEL),
            num_ctx=(
                _parse_int(env[NUM_CTX_ENV], NUM_CTX_ENV)
                if NUM_CTX_ENV in env and env[NUM_CTX_ENV] != ""
                else DEFAULT_NUM_CTX
            ),
            num_thread=(
                _parse_int(num_thread_raw, NUM_THREAD_ENV) if num_thread_raw is not None else None
            ),
            keep_alive=env.get(KEEP_ALIVE_ENV, DEFAULT_KEEP_ALIVE),
            max_repairs_report=(
                _parse_int(env[MAX_REPAIRS_REPORT_ENV], MAX_REPAIRS_REPORT_ENV)
                if MAX_REPAIRS_REPORT_ENV in env and env[MAX_REPAIRS_REPORT_ENV] != ""
                else DEFAULT_MAX_REPAIRS_REPORT
            ),
            max_repairs_followup=(
                _parse_int(env[MAX_REPAIRS_FOLLOWUP_ENV], MAX_REPAIRS_FOLLOWUP_ENV)
                if MAX_REPAIRS_FOLLOWUP_ENV in env and env[MAX_REPAIRS_FOLLOWUP_ENV] != ""
                else DEFAULT_MAX_REPAIRS_FOLLOWUP
            ),
            num_predict_report=(
                _parse_int(env[NUM_PREDICT_REPORT_ENV], NUM_PREDICT_REPORT_ENV)
                if NUM_PREDICT_REPORT_ENV in env and env[NUM_PREDICT_REPORT_ENV] != ""
                else DEFAULT_NUM_PREDICT_REPORT
            ),
            num_predict_followup=(
                _parse_int(env[NUM_PREDICT_FOLLOWUP_ENV], NUM_PREDICT_FOLLOWUP_ENV)
                if NUM_PREDICT_FOLLOWUP_ENV in env and env[NUM_PREDICT_FOLLOWUP_ENV] != ""
                else DEFAULT_NUM_PREDICT_FOLLOWUP
            ),
            first_chunk_timeout_s=(
                _parse_float(env[FIRST_CHUNK_TIMEOUT_ENV], FIRST_CHUNK_TIMEOUT_ENV)
                if FIRST_CHUNK_TIMEOUT_ENV in env and env[FIRST_CHUNK_TIMEOUT_ENV] != ""
                else DEFAULT_FIRST_CHUNK_TIMEOUT_S
            ),
            idle_timeout_s=(
                _parse_float(env[IDLE_TIMEOUT_ENV], IDLE_TIMEOUT_ENV)
                if IDLE_TIMEOUT_ENV in env and env[IDLE_TIMEOUT_ENV] != ""
                else DEFAULT_IDLE_TIMEOUT_S
            ),
            total_timeout_s=(
                _parse_float(env[TOTAL_TIMEOUT_ENV], TOTAL_TIMEOUT_ENV)
                if TOTAL_TIMEOUT_ENV in env and env[TOTAL_TIMEOUT_ENV] != ""
                else DEFAULT_TOTAL_TIMEOUT_S
            ),
            assistant_dir=_resolve_assistant_dir(env),
            audit_store_raw=(
                _parse_bool(env[AUDIT_STORE_RAW_ENV], AUDIT_STORE_RAW_ENV)
                if AUDIT_STORE_RAW_ENV in env and env[AUDIT_STORE_RAW_ENV] != ""
                else True
            ),
            knowledge_dir=paths.knowledge_dir(env),
            allow_synthetic=(
                _parse_bool(env[ALLOW_SYNTHETIC_ENV], ALLOW_SYNTHETIC_ENV)
                if ALLOW_SYNTHETIC_ENV in env and env[ALLOW_SYNTHETIC_ENV] != ""
                else False
            ),
            allow_fake_llm=(
                _parse_bool(env[ALLOW_FAKE_LLM_ENV], ALLOW_FAKE_LLM_ENV)
                if ALLOW_FAKE_LLM_ENV in env and env[ALLOW_FAKE_LLM_ENV] != ""
                else False
            ),
        )

    @classmethod
    def from_mapping(cls, llm: Mapping[str, Any]) -> GenerationSettings:
        """Settings from a Phase 14 job-spec ``spec["llm"]`` mapping (exact D-05 key set)."""
        unknown = sorted(k for k in llm if k not in MAPPING_KEYS)
        if unknown:
            raise GenerationConfigError(f"Unknown setting {unknown[0]}.")
        timeouts = llm.get("timeouts", {}) or {}
        max_repairs = llm.get("max_repairs", {}) or {}
        num_predict = llm.get("num_predict", {}) or {}
        for section_name, section in (
            ("timeouts", timeouts),
            ("max_repairs", max_repairs),
            ("num_predict", num_predict),
        ):
            if not isinstance(section, Mapping):
                raise GenerationConfigError(f"{section_name} must be a mapping.")
        num_thread_raw = llm.get("num_thread")
        return cls(
            provider=str(llm.get("provider", DEFAULT_PROVIDER)),
            fake_scenario=str(llm.get("fake_scenario", DEFAULT_FAKE_SCENARIO)),
            host=_resolve_host(llm.get("host")),
            model=str(llm.get("model", DEFAULT_MODEL)),
            num_ctx=(
                _parse_int(llm["num_ctx"], "num_ctx") if "num_ctx" in llm else DEFAULT_NUM_CTX
            ),
            num_thread=(
                _parse_int(num_thread_raw, "num_thread") if num_thread_raw is not None else None
            ),
            keep_alive=str(llm.get("keep_alive", DEFAULT_KEEP_ALIVE)),
            max_repairs_report=(
                _parse_int(max_repairs["report"], "max_repairs.report")
                if "report" in max_repairs
                else DEFAULT_MAX_REPAIRS_REPORT
            ),
            max_repairs_followup=(
                _parse_int(max_repairs["followup"], "max_repairs.followup")
                if "followup" in max_repairs
                else DEFAULT_MAX_REPAIRS_FOLLOWUP
            ),
            num_predict_report=(
                _parse_int(num_predict["report"], "num_predict.report")
                if "report" in num_predict
                else DEFAULT_NUM_PREDICT_REPORT
            ),
            num_predict_followup=(
                _parse_int(num_predict["followup"], "num_predict.followup")
                if "followup" in num_predict
                else DEFAULT_NUM_PREDICT_FOLLOWUP
            ),
            first_chunk_timeout_s=(
                _parse_float(timeouts["first_chunk_s"], "timeouts.first_chunk_s")
                if "first_chunk_s" in timeouts
                else DEFAULT_FIRST_CHUNK_TIMEOUT_S
            ),
            idle_timeout_s=(
                _parse_float(timeouts["idle_s"], "timeouts.idle_s")
                if "idle_s" in timeouts
                else DEFAULT_IDLE_TIMEOUT_S
            ),
            total_timeout_s=(
                _parse_float(timeouts["total_s"], "timeouts.total_s")
                if "total_s" in timeouts
                else DEFAULT_TOTAL_TIMEOUT_S
            ),
            audit_store_raw=(
                _parse_bool(llm["audit_store_raw"], "audit_store_raw")
                if "audit_store_raw" in llm
                else True
            ),
        )

    def to_mapping(self) -> dict[str, Any]:
        """The exact inverse of :meth:`from_mapping` (same keys), for job specs."""
        return {
            "provider": self.provider,
            "fake_scenario": self.fake_scenario,
            "host": self.host,
            "model": self.model,
            "num_ctx": self.num_ctx,
            "num_thread": self.num_thread,
            "keep_alive": self.keep_alive,
            "timeouts": {
                "first_chunk_s": self.first_chunk_timeout_s,
                "idle_s": self.idle_timeout_s,
                "total_s": self.total_timeout_s,
            },
            "max_repairs": {
                "report": self.max_repairs_report,
                "followup": self.max_repairs_followup,
            },
            "num_predict": {
                "report": self.num_predict_report,
                "followup": self.num_predict_followup,
            },
            "audit_store_raw": self.audit_store_raw,
        }
