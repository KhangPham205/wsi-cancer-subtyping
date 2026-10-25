"""Assistant runtime status: cheap cached probe plus preflight vocabulary (14-03 Task 1, D-36..D-38).

Only ``assistant_service.py`` and this module call Phase 13 helpers on the API
side (D-01). The API never imports ``wsi_ai.retrieval`` (D-03).

The snapshot issues exactly one Phase 13 probe set (``GET /api/version``,
``/api/tags``, ``/api/ps`` through :meth:`OllamaProvider.probe`, each bounded
by ``ollama_probe_timeout_s``) per TTL window behind a ``threading.Lock``
single-flight: sync routes run in the threadpool, so concurrent requests
within the TTL share one computation and cause at most one probe set. The
probe path never issues a POST and never touches ``/api/chat``,
``/api/generate``, ``/api/embed`` or ``/api/pull``.

With the fake provider the LLM state follows the scenario via
: Meth:`FakeProvider.status` (no HTTP at all); the embedder check then
compares the manifest provider against the configured query embedder.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Literal

from wsi_ai.generation import GENERATION_PIPELINE_VERSION
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.glossary import GLOSSARY_VERSION
from wsi_ai.generation.llm_specs import LLM_SPECS, digest_matches
from wsi_ai.generation.prompt_builder import PROMPT_SET_VERSION
from wsi_ai.generation.provider import make_provider
from wsi_ai.generation.router import ROUTER_VERSION
from wsi_ai.generation.safety.ruleset import RULESET_VERSION
from wsi_ai.generation.safety_texts import TEXT_SET_VERSION, load_text_set
from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
from wsi_ai.knowledge import index_files
from wsi_ai.runtime.gpu_lease import read_holder
from wsi_ai.workers.job_kinds import get_job_kind, kinds_for_lane

from app.core.config import Settings
from app.schemas.assistant import AssistantStatusResponse

#: Preflight reason codes in state-precedence order (D-38). The status body,
#: the HTTP errors and the UI share this one vocabulary.
REASON_ORDER = (
    "assistant_disabled",
    "llm_unavailable",
    "llm_unsupported_version",
    "llm_model_missing",
    "llm_digest_mismatch",
    "index_unavailable",
    "index_incompatible",
)

#: Index ``reason_code`` values the status body may carry (D-37).
INDEX_REASONS = frozenset({
    "no_active_index",
    "dir_missing",
    "manifest_incomplete",
    "id_mismatch",
    "zero_chunks",
    "embedder_missing",
    "embedder_digest_mismatch",
    "schema_unsupported",
    "synthetic_corpus_refused",
    "fixture",
})


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _short_digest(full: str | None) -> str | None:
    """Model-card shortening rule for display: first 8 + … + last 4."""
    if not full:
        return None
    text = str(full)
    if len(text) <= 12:
        return text
    return f"{text[:8]}…{text[-4:]}"


def _version_tuple(text: str | None) -> tuple[int, ...] | None:
    """Numeric prefix of a dotted version (mirrors the Phase 13 floor check)."""
    if not isinstance(text, str) or not text.strip():
        return None
    parts: list[int] = []
    for piece in text.strip().split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


class LLMStatusService:
    """Cached LLM/embedder/index/GPU snapshot with D-38 preflight mapping."""

    def __init__(self, settings: Settings, job_store: Any) -> None:
        self.settings = settings
        self._store = job_store
        self._lock = threading.Lock()
        self._cached: dict[str, tuple[float, dict[str, Any]]] = {}

    # ------------------------------------------------------------ lifecycle
    def close(self) -> None:
        """Release cached snapshots; lifespan calls this before stopping jobs."""
        with self._lock:
            self._cached.clear()

    # ------------------------------------------------------------ snapshot
    def snapshot(self, lang: Literal["en", "vi"] = "en") -> dict[str, Any]:
        """The ``assistant-status/1`` body as plain data (single-flight TTL cache)."""
        if lang not in ("en", "vi"):
            lang = "en"
        now = time.monotonic()
        with self._lock:
            hit = self._cached.get(lang)
            if hit is not None and hit[0] > now:
                return dict(hit[1])
            body = self._compute(lang)
            # Validated through the contract: no extra keys may leak.
            validated = AssistantStatusResponse.model_validate(body).model_dump()
            self._cached[lang] = (
                now + float(self.settings.assistant_status_ttl_s),
                validated,
            )
            return dict(validated)

    # ------------------------------------------------------------ internals
    def _compute(self, lang: str) -> dict[str, Any]:
        settings = self.settings
        enabled = bool(settings.assistant_enabled)
        generation = GenerationSettings.from_env(settings.generation_env())
        provider = make_provider(generation)
        spec = LLM_SPECS[settings.llm_model]
        fake = generation.provider == "fake"
        fixture_mode = settings.retriever == "fixture"

        if fake:
            status = provider.status()
            tags: list[dict[str, Any]] = []
            ps_entries: list[dict[str, Any]] = []
            llm_state = str(status.state)
            server_version = status.server_version
            installed = status.digest_installed
            loaded = bool(status.loaded)
            size_vram = status.size_vram
            other_loaded = 0
        else:
            probe = provider.probe()
            tags = [entry for entry in probe.tags if isinstance(entry, dict)]
            ps_entries = [entry for entry in probe.ps if isinstance(entry, dict)]
            llm_state, installed, loaded, size_vram = _llm_state_from_probe(
                probe.version, tags, ps_entries,
                settings.llm_model, spec.digest, spec.min_ollama_version,
            )
            server_version = probe.version
            other_loaded = sum(
                1 for entry in ps_entries
                if (entry.get("name") or entry.get("model")) != settings.llm_model
            )

        if fixture_mode:
            # FixtureRetriever serves fixed markers (test mode); no manifest
            # exists by design, so the index reports ready/fixture instead of
            # missing and preflight lets fixture jobs through.
            index_state, index_reason = "ready", "fixture"
            index_detail = {
                "index_id": "idx_synthetic_fixture",
                "kg_version": "kg_synthetic_fixture",
                "chunk_count": None,
                "doc_count": None,
                "evidence_languages": [],
                "built_at": None,
            }
            embedder_model, embedder_state = "synthetic-fixture-embedder", "ready"
        else:
            index_state, index_reason, index_detail = self._index_state(tags if not fake else None)
            embedder_model, embedder_state = self._embedder_state(
                index_detail, tags if not fake else None)
            if embedder_state in ("missing", "mismatch") and index_state == "ready":
                index_state = "incompatible"
                index_reason = (
                    "embedder_missing"
                    if embedder_state == "missing"
                    else "embedder_digest_mismatch"
                )
        gpu_state, holder_view, llm_busy = self._gpu_state()
        if llm_state in ("ready_warm", "ready_cold") and llm_busy:
            llm_state = "busy_gpu"

        reasons = self._reasons(enabled, llm_state, index_state)
        message = self._message(lang, enabled, llm_state, index_state, settings.llm_model)

        queue = {
            lane: _counts(self._store, kinds_for_lane(lane)) for lane in ("gpu", "cpu")
        }
        return {
            "schema_version": "assistant-status/1",
            "enabled": enabled,
            "checked_at": _utc_now(),
            "cache_ttl_s": int(settings.assistant_status_ttl_s),
            "lang": lang,
            "llm": {
                "provider": generation.provider,
                "model": settings.llm_model,
                "state": llm_state,
                "digest_pinned": _short_digest(spec.digest),
                "digest_installed": _short_digest(installed),
                "server_version": server_version,
                "loaded": loaded,
                "size_vram": size_vram,
                "other_models_loaded": other_loaded,
                "busy": llm_busy,
            },
            "embedder": {"model": embedder_model, "state": embedder_state},
            "index": {
                "state": index_state,
                "reason_code": index_reason,
                "index_id": index_detail.get("index_id"),
                "kg_version": index_detail.get("kg_version"),
                "chunk_count": index_detail.get("chunk_count"),
                "doc_count": index_detail.get("doc_count"),
                "evidence_languages": index_detail.get("evidence_languages", []),
                "built_at": index_detail.get("built_at"),
            },
            "gpu": {"state": gpu_state, "holder": holder_view},
            "queue": {
                "gpu": queue["gpu"],
                "cpu": queue["cpu"],
            },
            "languages": ["en", "vi"],
            "ruleset_version": RULESET_VERSION,
            "versions": {
                "router": ROUTER_VERSION,
                "prompts": PROMPT_SET_VERSION,
                "glossary": GLOSSARY_VERSION,
                "texts": TEXT_SET_VERSION,
                "generation": GENERATION_PIPELINE_VERSION,
                "inference_pipeline": INFERENCE_PIPELINE_VERSION,
            },
            "test_mode": {
                "fake_provider": fake,
                "fixture_retriever": settings.retriever == "fixture",
                "synthetic_models_allowed": bool(settings.allow_synthetic_models),
            },
            "can_generate": not reasons,
            "reasons": reasons,
            "message": message,
        }

    def _index_state(
        self, tags: list[dict[str, Any]] | None
    ) -> tuple[str, str | None, dict[str, Any]]:
        """Manifest-level index check only; the job runs full verification."""
        detail: dict[str, Any] = {
            "index_id": None,
            "kg_version": None,
            "chunk_count": None,
            "doc_count": None,
            "evidence_languages": [],
            "built_at": None,
        }
        try:
            index_id = index_files.read_active_index(
                self.settings.resolved_indexes_dir, self.settings.rag_index_id
            )
        except OSError:
            return "missing", "no_active_index", detail
        if index_id is None:
            return "missing", "no_active_index", detail
        index_dir = Path(self.settings.resolved_indexes_dir) / index_id
        if not index_dir.is_dir():
            return "missing", "dir_missing", detail
        try:
            manifest = index_files.read_index_manifest(
                self.settings.resolved_indexes_dir, index_id
            )
        except Exception as exc:
            code = getattr(exc, "error_code", None)
            reason = getattr(exc, "reason", None)
            if code == "index_incompatible":
                mapped = (
                    reason
                    if reason in ("schema_unsupported", "synthetic_corpus_refused")
                    else "schema_unsupported"
                )
                return "incompatible", mapped, detail
            return "corrupt", "manifest_incomplete", detail
        if manifest.index_id != index_id:
            return "incompatible", "id_mismatch", detail
        if manifest.status != "completed":
            return "corrupt", "manifest_incomplete", detail
        counts = manifest.counts if isinstance(manifest.counts, dict) else {}
        n_chunks = counts.get("n_chunks")
        if not isinstance(n_chunks, int) or n_chunks <= 0:
            return "empty", "zero_chunks", detail
        if bool(manifest.synthetic) and not self.settings.allow_synthetic_corpus:
            return "incompatible", "synthetic_corpus_refused", detail
        by_language = counts.get("by_language")
        languages = sorted(by_language.keys()) if isinstance(by_language, dict) else []
        try:
            built_at = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ",
                time.gmtime((index_dir / "index_manifest.json").stat().st_mtime),
            )
        except OSError:
            built_at = None
        detail.update({
            "index_id": manifest.index_id,
            "kg_version": manifest.kg_version,
            "chunk_count": n_chunks,
            "doc_count": counts.get("n_sources"),
            "evidence_languages": languages,
            "built_at": built_at,
            "_synthetic": bool(manifest.synthetic),
        })
        if bool(manifest.synthetic):
            # Allowed synthetic corpus (test and evaluation only): no
            # reason_code; "fixture" is reserved for FixtureRetriever mode.
            return "ready", None, detail
        return "ready", None, detail

    def _embedder_state(
        self,
        index_detail: dict[str, Any],
        tags: list[dict[str, Any]] | None,
    ) -> tuple[str, str]:
        """Manifest embedder versus the probe tags (fake mode: provider name match)."""
        index_id = index_detail.get("index_id")
        if index_id is None:
            return "bge-m3:567m", "unknown"
        try:
            manifest = index_files.read_index_manifest(
                self.settings.resolved_indexes_dir, index_id
            )
        except Exception:
            return "bge-m3:567m", "unknown"
        embedder = manifest.embedder if isinstance(manifest.embedder, dict) else {}
        model = str(embedder.get("model") or "bge-m3:567m")
        if tags is None:
            # Fake provider: no tags exist; the configured query embedder must
            # name the same provider the manifest was built with.
            provider = str(embedder.get("provider") or "")
            if provider and provider == self.settings.assistant_query_embedder:
                return model, "ready"
            return model, "mismatch"
        digest = embedder.get("digest")
        for entry in tags:
            if (entry.get("name") or entry.get("model")) == model:
                installed = _normalise(entry.get("digest"))
                if digest and installed and not digest_matches(installed, str(digest)):
                    return model, "mismatch"
                if not digest or not installed:
                    return model, "missing"
                return model, "ready"
        return model, "missing"

    def _gpu_state(self) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
        """Lease-holder view: torch/CLI holders make the LLM busy (D-36)."""
        lock_path = self._lock_path()
        holder = read_holder(lock_path)
        if holder is None:
            return "free", None, None
        kind = holder.holder_kind
        job_type = holder.job_type
        torch_job = False
        llm_job = False
        if kind == "cli":
            gpu_state = "busy_cli"
        elif kind == "job" and job_type:
            try:
                job_kind = get_job_kind(job_type)
            except Exception:
                job_kind = None
            if job_kind is not None and job_kind.torch_free:
                llm_job = True
                gpu_state = "busy_llm_job"
            else:
                torch_job = True
                gpu_state = "busy_torch_job"
        else:
            torch_job = True
            gpu_state = "busy_torch_job"
        progress = holder.progress if isinstance(holder.progress, dict) else {}
        done = progress.get("done")
        total = progress.get("total")
        stage = progress.get("stage")
        if stage is None and kind == "job":
            try:
                row = self._store.get(holder.holder_id)
            except Exception:
                row = None
            if row is not None:
                stage = row.stage
                if not isinstance(done, int):
                    done = row.progress_done
                if not isinstance(total, int):
                    total = row.progress_total
        holder_view: dict[str, Any] = {
            "kind": kind,
            "purpose": holder.purpose,
            "job_type": job_type,
            "stage": stage,
            "progress_done": done if isinstance(done, int) else None,
            "progress_total": total if isinstance(total, int) else None,
        }
        llm_busy: dict[str, Any] | None = None
        if torch_job or kind == "cli":
            pct: float | None = None
            if isinstance(done, int) and isinstance(total, int) and total > 0:
                pct = done / total * 100.0
            llm_busy = {
                "purpose": holder.purpose,
                "job_type": job_type,
                "stage": stage,
                "progress_pct": pct,
            }
        return gpu_state, holder_view, llm_busy

    def _lock_path(self) -> Path | None:
        try:
            if self.settings.gpu_lock_path is not None:
                return Path(self.settings.gpu_lock_path)
            return self.settings.resolved_jobs_dir / "gpu.lock"
        except Exception:
            return None

    @staticmethod
    def _reasons(enabled: bool, llm_state: str, index_state: str) -> list[str]:
        ordered: list[str] = []
        if not enabled:
            return ["assistant_disabled"]
        llm_map = {
            "server_unreachable": "llm_unavailable",
            "unsupported_version": "llm_unsupported_version",
            "model_missing": "llm_model_missing",
            "digest_mismatch": "llm_digest_mismatch",
        }
        if llm_state in llm_map:
            ordered.append(llm_map[llm_state])
        if index_state in ("missing", "empty"):
            ordered.append("index_unavailable")
        elif index_state in ("corrupt", "incompatible"):
            ordered.append("index_incompatible")
        return [reason for reason in REASON_ORDER if reason in ordered]

    @staticmethod
    def _message(
        lang: str, enabled: bool, llm_state: str, index_state: str, model_tag: str
    ) -> dict[str, Any]:
        if not enabled:
            key = "assistant_disabled"
        elif llm_state in (
            "server_unreachable",
            "unsupported_version",
            "model_missing",
            "digest_mismatch",
        ):
            key = llm_state
        elif index_state in ("missing", "empty"):
            key = "index_missing"
        elif index_state in ("corrupt", "incompatible"):
            key = "index_incompatible"
        elif llm_state == "busy_gpu":
            key = "busy_gpu"
        elif llm_state == "ready_cold":
            key = "ready_cold"
        else:
            key = "ready_warm"
        text_set = load_text_set("assistant_ui")
        texts = text_set.as_dict(lang)
        dotted = f"assistant.status.{key}"
        admin_hint = f"ollama pull {model_tag}" if key == "model_missing" else None
        return {
            "key": dotted,
            "text": texts[dotted],
            "unverified": dotted in text_set.unverified_keys(lang),
            "admin_hint": admin_hint,
        }


def _llm_state_from_probe(
    version: str | None,
    tags: list[dict[str, Any]],
    ps: list[dict[str, Any]],
    model: str,
    pinned_digest: str,
    min_version: str,
) -> tuple[str, str | None, bool, int | None]:
    """Derive the LLM state from one probe set (D-36 precedence).

    Mirrors :meth:`OllamaProvider.status` without a second probe: unreachable,
    then the version floor, then the tag digest, then the loaded (ps) set.
    """
    if version is None and not tags and not ps:
        return "server_unreachable", None, False, None
    floor = _version_tuple(min_version)
    server = _version_tuple(version)
    if floor is None or server is None or server < floor:
        return "unsupported_version", None, False, None
    installed: str | None = None
    for entry in tags:
        if entry.get("name") == model or entry.get("model") == model:
            installed = _normalise(entry.get("digest"))
            break
    if installed is None:
        return "model_missing", None, False, None
    if not digest_matches(installed, pinned_digest):
        return "digest_mismatch", installed, False, None
    loaded = False
    size_vram: int | None = None
    for entry in ps:
        if (entry.get("name") or entry.get("model")) == model:
            loaded = True
            raw = entry.get("size_vram")
            size_vram = raw if isinstance(raw, int) else None
            break
    return ("ready_warm" if loaded else "ready_cold"), installed, loaded, size_vram


def _normalise(digest: Any) -> str | None:
    if digest is None:
        return None
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):]
    return text or None


def _counts(store: Any, job_types: Any) -> dict[str, int]:
    try:
        result = store.count_by_status(tuple(job_types))
    except Exception:
        return {"running": 0, "queued": 0}
    return {"running": int(result.get("running", 0)), "queued": int(result.get("queued", 0))}
