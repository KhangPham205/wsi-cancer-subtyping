"""Application configuration for the WSI backend (viewer, processing, AI analysis).

All settings come from environment variables (prefix ``WSI_``) with safe defaults,
optionally overridden by a ``.env`` file next to ``pyproject.toml``. Settings are
typed via pydantic-settings so invalid values fail loudly at startup.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from wsi_ai.generation.llm_specs import LLM_SPECS
from wsi_ai.runtime import paths as _paths
from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, resolve_ollama_host
from wsi_ai.runtime.paths import PathConfigError


class Settings(BaseSettings):
    """Strongly-typed, environment-driven configuration.

    Environment variables use the ``WSI_`` prefix, e.g. ``WSI_DATA_DIR``,
    ``WSI_TILE_SIZE``, ``WSI_JPEG_QUALITY``.
    """

    model_config = SettingsConfigDict(
        env_prefix="WSI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- slide data ---------------------------------------------------------
    # Relative paths resolve against the process CWD (normally src/backend).
    data_dir: Path = Path("../../data/raw")
    # Generated artifacts (tissue masks, patch coords) — never in data/raw.
    processed_dir: Path = Path("../../data/processed")

    # --- Deep Zoom generation (OpenSeadragon convention: 254 + 2*1 = 256) --
    tile_size: int = 254
    overlap: int = 1
    # Preserve the full level-0 coordinate system so future patch/ROI overlays
    # align with native WSI pixels without an implicit cropped-bounds offset.
    limit_bounds: bool = False

    # --- tile encoding ------------------------------------------------------
    jpeg_quality: int = 85

    # --- Phase 23: slide upload -----------------------------------------------
    max_upload_bytes: int = 10 * 1024**3

    # --- Phase 23: sign-in (required before anyone else can reach the app) -----
    auth_enabled: bool = False
    # Accounts and sessions; None means <data>/auth/auth.sqlite3.
    auth_db: Path | None = None

    # --- slide handle pool --------------------------------------------------
    max_open_slides: int = 4
    # OpenSlide decoded-tile cache (bytes). 0 disables. Only used when the
    # installed openslide-python binding exposes OpenSlideCache.
    openslide_cache_bytes: int = 134_217_728

    # --- Phase 3: AI analysis ------------------------------------------------
    # Trusted local registry of trained MIL checkpoints (<models_dir>/<model_id>/).
    models_dir: Path = Path("../../data/models/checkpoints")
    # Installed encoder weights (see `python -m wsi_ai.features.weights`).
    encoder_weights_dir: Path = Path("../../data/models/encoders")
    # SQLite job store and per-job worker logs.
    jobs_dir: Path = Path("../../data/jobs")
    # Worker defaults (per-request overrides are bounded by the API schemas).
    ai_device: str = "auto"
    ai_precision: str = "auto"
    ai_batch_size: int = 32
    ai_num_workers: int = 2
    # Concurrent AI worker processes. Keep 1 on a single GPU unless measured.
    ai_max_concurrent_jobs: int = 1
    # Start the background job dispatcher with the app.
    ai_worker_enabled: bool = True
    # Synthetic test-fixture checkpoints are refused unless enabled (tests only).
    allow_synthetic_models: bool = False
    # Phase 14 (14-01 D-14/D-18): Ollama host for unload calls (loopback only,
    # server-side; workers resolve spec -> env -> this default).
    ollama_host: str = "http://127.0.0.1:11434"
    # Phase 14 (14-01 D-13): default GPU lease wait for worker jobs (seconds).
    gpu_lease_wait_s: float = 1800.0
    # Phase 14 (14-01 D-07): concurrent cpu-lane workers (report jobs).
    ai_max_concurrent_cpu_jobs: int = 1
    # Phase 14 (14-01 D-07/D-13): override for the gpu.lock path; None keeps
    # the store DB parent gpu.lock (14-02 adds the absolute-only validator).
    gpu_lock_path: Path | None = None
    # Phase 10 (D-17): byte budget of the in-memory explainability render caches (default 64 MiB).
    explain_cache_bytes: int = 67_108_864

    # --- Phase 14: assistant service (D-18) -----------------------------------
    # Keys that Phase 13's GenerationSettings reads keep Phase 13's env names
    # (WSI_LLM_*, WSI_OLLAMA_*, WSI_AUDIT_STORE_RAW, ...). Keys only Phase 14
    # uses never start with WSI_LLM_ or WSI_OLLAMA_ (Phase 13 rejects unknown
    # keys with those prefixes) and never use the WSI_RAG_ prefix (Phase 12
    # rejects unknown WSI_RAG_* keys).
    assistant_enabled: bool = True
    # The four new path settings default via wsi_ai.runtime.paths helpers,
    # never from the CWD (R-42). A set value passes through expanduser() and
    # must then be absolute, else PathConfigError (field validator below).
    assistant_dir: Path | None = None
    audit_db: Path | None = None
    knowledge_dir: Path | None = None
    indexes_dir: Path | None = None
    # Pin overriding active.json (RETRIEVAL 10.3); unset follows active.json.
    rag_index_id: str | None = None
    retriever: str = "graphrag"  # graphrag | fixture (fixture needs allow_fake_llm)
    # Test and evaluation only; requires allow_fake_llm (R-32). Only the
    # string "1" is true (Phase 11 synthetic_corpus_allowed semantics).
    allow_synthetic_corpus: bool = False
    # ollama | fake (Phase 11/12 FakeHashEmbedder). fake requires
    # allow_fake_llm and allow_synthetic_corpus.
    assistant_query_embedder: str = "ollama"
    # --- Phase 13-owned generation keys (kept names) --------------------------
    llm_provider: str = "ollama"  # ollama | fake
    llm_fake_scenario: str = "normal"
    allow_fake_llm: bool = False
    llm_model: str = "qwen2.5:7b-instruct-q4_K_M"  # must be a key of LLM_SPECS
    llm_num_ctx: int = 8192
    llm_num_thread: int | None = None
    llm_keep_alive: str = "10m"
    llm_max_repairs_report: int = 2  # validator: <= 2
    llm_max_repairs_followup: int = 1  # validator: <= 1
    llm_num_predict_report: int = 700
    llm_num_predict_followup: int = 400
    llm_first_chunk_timeout_s: float = 180.0
    llm_idle_timeout_s: float = 60.0
    llm_total_timeout_s: float = 300.0
    audit_store_raw: bool = True
    ollama_probe_timeout_s: float = 1.0  # shared with the Phase 14 status probe
    # --- Phase 14 QA/status knobs ---------------------------------------------
    assistant_status_ttl_s: int = 5
    qa_max_turns: int = 30
    qa_max_question_chars: int = 500

    # --- Phase 15: report service (15-03 D-59 settings table) ------------------
    report_max_qa_pairs: int = 30
    report_overview_max_px: int = 1600
    report_top_k: int = 8
    report_renderer: str = "weasyprint"

    @field_validator("allow_synthetic_corpus", mode="before")
    @classmethod
    def _synthetic_corpus_strict(cls, value: Any) -> bool:
        """Only the string "1" (or boolean/int 1) enables the synthetic corpus (R-32)."""
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return int(value) == 1
        if isinstance(value, str):
            return value.strip() == "1"
        raise ValueError("WSI_ALLOW_SYNTHETIC_CORPUS must be '1' or unset.")

    @field_validator("auth_db", "assistant_dir", "audit_db", "knowledge_dir", "indexes_dir")
    @classmethod
    def _assistant_path_absolute(cls, value: Path | None, info: Any) -> Path | None:
        """Phase 14 path settings: expanduser, then absolute-only (R-42)."""
        if value is None:
            return None
        expanded = Path(value).expanduser()
        if not expanded.is_absolute():
            raise PathConfigError(
                f"{info.field_name} must be an absolute path"
                " (unset it to use the repository default)."
            )
        return expanded

    @model_validator(mode="after")
    def _refuse_unsafe_assistant_combinations(self) -> Settings:
        """Startup refusal for unsafe assistant combinations (D-19)."""
        if (self.llm_provider == "fake" or self.retriever == "fixture") and not self.allow_fake_llm:
            raise ValueError(
                "llm_provider='fake' or retriever='fixture' requires WSI_ALLOW_FAKE_LLM."
            )
        if self.allow_synthetic_corpus and not self.allow_fake_llm:
            raise ValueError("WSI_ALLOW_SYNTHETIC_CORPUS requires WSI_ALLOW_FAKE_LLM.")
        if self.assistant_query_embedder == "fake" and not (
            self.allow_fake_llm and self.allow_synthetic_corpus
        ):
            raise ValueError(
                "assistant_query_embedder='fake' requires WSI_ALLOW_FAKE_LLM"
                " and WSI_ALLOW_SYNTHETIC_CORPUS."
            )
        if self.assistant_enabled and self.ai_max_concurrent_jobs != 1:
            raise ValueError(
                "assistant_enabled requires ai_max_concurrent_jobs == 1 (gpu lane max 1, R-02)."
            )
        if self.llm_model not in LLM_SPECS:
            raise ValueError(f"llm_model {self.llm_model!r} is not a registered LLM spec.")
        if self.llm_max_repairs_report > 2 or self.llm_max_repairs_followup > 1:
            raise ValueError("repair caps exceed 2 (report) / 1 (followup).")
        try:
            resolve_ollama_host(self.ollama_host)
        except GpuLeaseConfigError as exc:
            raise ValueError(f"ollama_host refused: {exc}") from None
        return self

    # --- CORS ---------------------------------------------------------------
    # Comma-separated origins. The Vite dev server defaults are included.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ------------------------------------------------------------------ helpers
    @property
    def resolved_data_dir(self) -> Path:
        """Absolute, normalized data directory."""
        return self.data_dir.resolve()

    @property
    def resolved_processed_dir(self) -> Path:
        """Absolute, normalized processed-data directory."""
        return self.processed_dir.resolve()

    @property
    def resolved_models_dir(self) -> Path:
        return self.models_dir.resolve()

    @property
    def resolved_encoder_weights_dir(self) -> Path:
        return self.encoder_weights_dir.resolve()

    @property
    def resolved_jobs_dir(self) -> Path:
        return self.jobs_dir.resolve()

    # --- Phase 14 resolved directories (R-42; never CWD-relative) -------------
    @property
    def resolved_assistant_dir(self) -> Path:
        """Absolute assistant dir: the set value, else ``<data>/assistant``."""
        if self.assistant_dir is not None:
            return Path(self.assistant_dir).expanduser()
        return _paths.data_root() / "assistant"

    @property
    def assistant_db_path(self) -> Path:
        """Absolute ``assistant.sqlite3`` path (migrated at startup)."""
        return self.resolved_assistant_dir / "assistant.sqlite3"

    @property
    def resolved_audit_db(self) -> Path:
        """Absolute audit DB: the set value, else under the assistant dir."""
        if self.audit_db is not None:
            return Path(self.audit_db).expanduser()
        return self.resolved_assistant_dir / "audit.sqlite3"

    @property
    def resolved_auth_db(self) -> Path:
        if self.auth_db is not None:
            return Path(self.auth_db).expanduser()
        return _paths.data_root() / "auth" / "auth.sqlite3"

    @property
    def resolved_knowledge_dir(self) -> Path:
        if self.knowledge_dir is not None:
            return Path(self.knowledge_dir).expanduser()
        return _paths.knowledge_dir()

    @property
    def resolved_indexes_dir(self) -> Path:
        if self.indexes_dir is not None:
            return Path(self.indexes_dir).expanduser()
        return _paths.rag_indexes_dir()

    @property
    def resolved_gpu_lock_path(self) -> Path:
        """Effective gpu.lock: the override, else under the resolved jobs dir."""
        if self.gpu_lock_path is not None:
            return Path(self.gpu_lock_path)
        return self.resolved_jobs_dir / "gpu.lock"

    @property
    def pipeline_test_mode(self) -> bool:
        """One derivation of the R-47 test-mode exemption (D-28)."""
        from wsi_ai.workers.pipeline_gate import pipeline_test_mode

        return pipeline_test_mode(
            llm_provider=self.llm_provider,
            retriever=self.retriever,
            allow_fake_llm=self.allow_fake_llm,
        )

    def generation_env(self) -> dict[str, str]:
        """Phase 13 env names for :meth:`GenerationSettings.from_env` (D-19).

        Consumed once at startup; job specs carry ``spec["llm"]`` from
        ``to_mapping()`` instead, rebuilt by workers via ``from_mapping``.
        """
        from wsi_ai.generation import config as _genconfig

        env: dict[str, str] = {
            _genconfig.PROVIDER_ENV: self.llm_provider,
            _genconfig.FAKE_SCENARIO_ENV: self.llm_fake_scenario,
            _genconfig.MODEL_ENV: self.llm_model,
            _genconfig.NUM_CTX_ENV: str(self.llm_num_ctx),
            _genconfig.KEEP_ALIVE_ENV: self.llm_keep_alive,
            _genconfig.MAX_REPAIRS_REPORT_ENV: str(self.llm_max_repairs_report),
            _genconfig.MAX_REPAIRS_FOLLOWUP_ENV: str(self.llm_max_repairs_followup),
            _genconfig.NUM_PREDICT_REPORT_ENV: str(self.llm_num_predict_report),
            _genconfig.NUM_PREDICT_FOLLOWUP_ENV: str(self.llm_num_predict_followup),
            _genconfig.FIRST_CHUNK_TIMEOUT_ENV: str(self.llm_first_chunk_timeout_s),
            _genconfig.IDLE_TIMEOUT_ENV: str(self.llm_idle_timeout_s),
            _genconfig.TOTAL_TIMEOUT_ENV: str(self.llm_total_timeout_s),
            _genconfig.OLLAMA_HOST_ENV: self.ollama_host,
            _genconfig.PROBE_TIMEOUT_ENV: str(self.ollama_probe_timeout_s),
            _genconfig.ASSISTANT_DIR_ENV: str(self.resolved_assistant_dir),
            _genconfig.AUDIT_STORE_RAW_ENV: "true" if self.audit_store_raw else "false",
            _genconfig.KNOWLEDGE_DIR_ENV: str(self.resolved_knowledge_dir),
            _genconfig.ALLOW_SYNTHETIC_ENV: "true" if self.allow_synthetic_models else "false",
            _genconfig.ALLOW_FAKE_LLM_ENV: "true" if self.allow_fake_llm else "false",
        }
        if self.llm_num_thread is not None:
            env[_genconfig.NUM_THREAD_ENV] = str(self.llm_num_thread)
        return env

    def generation_settings(self) -> Any:
        """One :class:`GenerationSettings` built from :meth:`generation_env`."""
        from wsi_ai.generation.config import GenerationSettings

        return GenerationSettings.from_env(self.generation_env())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def get_settings() -> Settings:
    """Factory used for normal startup (reads env / .env)."""
    return Settings()
