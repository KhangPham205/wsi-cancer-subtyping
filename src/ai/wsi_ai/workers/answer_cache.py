"""File-backed answer cache over ``data/processed/<slide_id>/insights/`` (D-24).

Implements Phase 13's :class:`AnswerCache` protocol (exact-identity hits)
plus ``delete`` and ``read_answer``. Artifacts live at
``<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}`` and are
published atomically (tmp directory + ``os.replace``).

``evidence.json`` is written **only** through :mod:`wsi_ai.evidence_io`
(R-50, XR-16): :meth:`put` requires the writer's returned sha to equal the
passed ``evidence_sha256`` (the audit's ``evidence_packs_sha256``), then
re-reads with ``expected_sha256`` — a mismatch aborts the publish and the
row is marked ``failed/artifact_missing``. Router-terminal puts (empty
``evidence_sha256``) skip ``evidence.json``.

``answer_sha256`` (sha256 of the ``answer.json`` bytes) is recorded in
``identity.json`` at publish; :meth:`read_answer` validates it. Phase 15's
report path passes the row's ``answer_sha256`` as ``expected_sha256``.

Torch-free (pydantic only); safe to import from workers and tests.
"""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from wsi_ai.evidence_io import (
    canonical_json_bytes,
    read_evidence_json,
    sha256_hex,
    write_evidence_json,
)
from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.generation.identity import IdentityComponents

__all__ = ["FileAnswerCache", "answer_cache_root"]

_LOGGER = logging.getLogger(__name__)

ANSWER_FILENAME = "answer.json"
EVIDENCE_FILENAME = "evidence.json"
IDENTITY_FILENAME = "identity.json"


def answer_cache_root(processed_dir: str | Path, slide_id: str) -> Path:
    """``<processed>/<slide_id>/insights`` (D-24)."""
    return Path(processed_dir) / slide_id / "insights"


class FileAnswerCache:
    """Persistent :class:`AnswerCache` (D-24, D-52)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    # ------------------------------------------------------------- layout
    def _entry_dir(self, answer_id: str) -> Path:
        if not isinstance(answer_id, str) or "/" in answer_id or answer_id in ("", ".", ".."):
            raise ValueError(f"invalid answer id {answer_id!r}.")
        return self.root / answer_id

    def _read_identity(self, entry: Path) -> dict[str, Any] | None:
        path = entry / IDENTITY_FILENAME
        if not path.is_file():
            return None
        try:
            import json as _json

            data = _json.loads(path.read_bytes())
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def read_identity(self, answer_id: str) -> dict[str, Any] | None:
        """The published ``identity.json`` mapping, if any (row-completion source)."""
        try:
            entry = self._entry_dir(answer_id)
        except ValueError:
            return None
        return self._read_identity(entry)

    # ------------------------------------------------------------- protocol
    def get(self, answer_id: str, components: IdentityComponents) -> AnswerContract | None:
        """Hit only on exact component equality plus valid artifacts (D-52)."""
        try:
            entry = self._entry_dir(answer_id)
        except ValueError:
            return None
        identity = self._read_identity(entry)
        if identity is None:
            return None
        stored = identity.get("components")
        if stored is None or canonical_json_bytes(stored) != canonical_json_bytes(
            components.to_dict()
        ):
            _LOGGER.info("cache_identity_mismatch answer_id=%s", answer_id)
            return None
        answer_path = entry / ANSWER_FILENAME
        if not answer_path.is_file():
            return None
        try:
            answer = AnswerContract.model_validate_json(answer_path.read_bytes())
        except (OSError, ValueError):
            return None
        if answer.answer_id != answer_id:
            return None
        expected_evidence = identity.get("evidence_sha256") or ""
        if expected_evidence:
            try:
                read_evidence_json(entry / EVIDENCE_FILENAME, expected_sha256=expected_evidence)
            except (OSError, ValueError):
                return None
        return answer

    def put(
        self,
        answer_id: str,
        components: IdentityComponents,
        answer: AnswerContract,
        evidence_packs: Sequence[Mapping[str, Any]],
        *,
        evidence_sha256: str,
    ) -> None:
        """Publish one answer atomically with checksum parity (D-24, R-50)."""
        entry = self._entry_dir(answer_id)
        if answer.answer_id != answer_id:
            raise ValueError("answer.answer_id must equal the cache key.")
        answer_bytes = canonical_json_bytes(answer.model_dump(mode="json"))
        answer_sha = sha256_hex(answer_bytes)
        tmp = entry.parent / f".{entry.name}.tmp-{uuid.uuid4().hex[:8]}"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            (tmp / ANSWER_FILENAME).write_bytes(answer_bytes)
            if evidence_sha256:
                written = write_evidence_json(tmp / EVIDENCE_FILENAME, evidence_packs)
                if written != evidence_sha256:
                    raise ValueError(
                        "evidence checksum mismatch: writer returned a sha that differs"
                        " from the passed evidence_sha256 (evidence_checksum_mismatch)."
                    )
                read_evidence_json(tmp / EVIDENCE_FILENAME, expected_sha256=evidence_sha256)
            identity = {
                "answer_id": answer_id,
                "components": components.to_dict(),
                "evidence_sha256": evidence_sha256,
                "answer_sha256": answer_sha,
            }
            (tmp / IDENTITY_FILENAME).write_bytes(canonical_json_bytes(identity))
            if entry.exists():
                backup = entry.parent / f".{entry.name}.old-{uuid.uuid4().hex[:8]}"
                os.replace(entry, backup)
                try:
                    os.replace(tmp, entry)
                finally:
                    shutil.rmtree(backup, ignore_errors=True)
            else:
                os.replace(tmp, entry)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise

    # ------------------------------------------------------------- extras
    def delete(self, answer_id: str) -> bool:
        """Remove one cached answer; True when an entry existed (D-25)."""
        try:
            entry = self._entry_dir(answer_id)
        except ValueError:
            return False
        if not entry.exists():
            return False
        shutil.rmtree(entry, ignore_errors=True)
        return not entry.exists()

    def read_answer(
        self, answer_id: str, *, expected_sha256: str | None = None
    ) -> AnswerContract | None:
        """The cached answer validated against its contract and sha (D-24).

        ``expected_sha256`` is the row's ``answer_sha256``; a mismatch is a
        miss (Phase 15's report path passes it).
        """
        try:
            entry = self._entry_dir(answer_id)
        except ValueError:
            return None
        answer_path = entry / ANSWER_FILENAME
        if not answer_path.is_file():
            return None
        try:
            raw = answer_path.read_bytes()
        except OSError:
            return None
        if expected_sha256 is not None and sha256_hex(raw) != expected_sha256:
            _LOGGER.info("cache_answer_sha_mismatch answer_id=%s", answer_id)
            return None
        try:
            answer = AnswerContract.model_validate_json(raw)
        except ValueError:
            return None
        return answer if answer.answer_id == answer_id else None
