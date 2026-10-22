"""The one corrupt-index/fixture/digest failure matrix (KB-05, D-39, XR-10).

Consumed by Phase 11 (through :func:`open_verified_index` and
:func:`verify_index`), Phase 12 (through its wrapper) and Phase 14 (through
its error mapping): every row yields the same exception class object from
:mod:`wsi_ai.knowledge.errors`, the same ``.reason`` and the same
``error_code`` on every path.

Only copies under the caller's tmp root are ever mutated, and a production
``indexes_dir`` is refused before anything is written.  Production code never
reads the test fixtures: the ``kg_alias_collision_*`` rows take the 11-19
fixture directory as an argument and inject its colliding node pair into the
copied ``kg.json``.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder, OllamaEmbedder
from wsi_ai.knowledge.errors import (
    ConfigError,
    EmbedderUnavailableError,
    IndexIncompatibleError,
    IndexUnavailableError,
)
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.knowledge.kg import (
    CompiledAliasKeys,
    CompiledNode,
    alias_collisions,
    compiled_kg_bytes,
    load_compiled_kg,
    load_kg_file,
    node_alias_keys,
)
from wsi_ai.runtime import paths as paths_mod

#: The 11-19 two-node fixture file per alias-collision row.
_ALIAS_FIXTURES = {
    "kg_alias_collision_per_language": "per_language.kg.yaml",
    "kg_alias_collision_cross_language": "cross_language.kg.yaml",
    "kg_alias_collision_stripped_key": "stripped_key.kg.yaml",
}

#: Replacement evidence chunk id for the missing-evidence row (never a real row).
_MISSING_CHUNK_ID = "chk_0000000000000000"

#: Source id planted by the eval-fixture row (refused without the switch, D-40).
_EVALFIXTURE_SOURCE_ID = "evalfixture_probe"


@dataclass(frozen=True)
class CorruptionCase:
    """One matrix row: the setup kind and the expected failure (D-39, XR-10)."""

    case_id: str
    kind: str
    """``file`` | ``env`` | ``registry`` | ``embedder``: what the row mutates."""
    expected_error: type
    """The exact class object from :mod:`wsi_ai.knowledge.errors`."""
    expected_reason: str | None


@dataclass(frozen=True)
class CorruptionSetup:
    """The mutated copies one matrix row runs through an entry point."""

    indexes_dir: Path
    knowledge_dir: Path
    index_id: str
    environ: dict[str, str]
    embedder: Any = None


INDEX_CORRUPTION_CASES: tuple[CorruptionCase, ...] = (
    CorruptionCase("missing_dir", "file", IndexUnavailableError, "index_missing"),
    CorruptionCase("bad_pattern", "file", IndexUnavailableError, "index_missing"),
    CorruptionCase("tmp_dir_name", "file", IndexUnavailableError, "index_missing"),
    CorruptionCase("status_verifying", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("dir_name_mismatch", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("identity_mismatch", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("schema_unsupported", "file", IndexIncompatibleError, "schema_unsupported"),
    CorruptionCase("textnorm_mismatch", "file", IndexIncompatibleError, "schema_unsupported"),
    CorruptionCase("file_sha_flip", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("chunk_row_tamper", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("vector_bad_norm", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("kg_evidence_chunk_missing", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase(
        "kg_alias_collision_per_language", "file", IndexIncompatibleError, "alias_collision"
    ),
    CorruptionCase(
        "kg_alias_collision_cross_language", "file", IndexIncompatibleError, "alias_collision"
    ),
    CorruptionCase(
        "kg_alias_collision_stripped_key", "file", IndexIncompatibleError, "alias_collision"
    ),
    CorruptionCase("sources_version_mismatch", "file", IndexUnavailableError, "index_corrupt"),
    CorruptionCase("synthetic_without_switch", "env", IndexIncompatibleError, "synthetic_refused"),
    CorruptionCase("evalfixture_without_switch", "file", IndexIncompatibleError, "synthetic_refused"),
    CorruptionCase("registry_missing", "registry", IndexUnavailableError, "registry_missing"),
    CorruptionCase("embedder_spec_mismatch", "embedder", IndexIncompatibleError, "embedder_mismatch"),
    CorruptionCase(
        "embedder_digest_mismatch", "embedder", IndexIncompatibleError, "embedder_mismatch"
    ),
    CorruptionCase("embedder_model_absent", "embedder", IndexIncompatibleError, "embedder_missing"),
    CorruptionCase("embedder_unreachable", "embedder", EmbedderUnavailableError, "unreachable"),
)

_CASE_IDS = frozenset(case.case_id for case in INDEX_CORRUPTION_CASES)


def _synthetic_environ() -> dict[str, str]:
    """A fresh environ with the synthetic-corpus switch on (D-13)."""
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def _without_switch(environ: Mapping[str, str]) -> dict[str, str]:
    """A copy of *environ* with the synthetic-corpus switch removed."""
    return {key: value for key, value in environ.items() if key != "WSI_ALLOW_SYNTHETIC_CORPUS"}


def _read_manifest(index_dir: Path) -> dict[str, Any]:
    return json.loads((index_dir / "index_manifest.json").read_text(encoding="utf-8"))


def _write_manifest(index_dir: Path, data: Mapping[str, Any]) -> None:
    (index_dir / "index_manifest.json").write_text(
        json.dumps(dict(data), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _refresh_file_sha(manifest: dict[str, Any], index_dir: Path, name: str) -> None:
    """Recompute one manifest file sha after a mutation targeting a later check."""
    manifest["files"][name] = sha256_hex((index_dir / name).read_bytes())


def _other_index_id(index_id: str) -> str:
    """A second valid ``idx_`` id (for the directory-name mismatch row)."""
    tail = "0" if index_id[-1] != "0" else "1"
    return index_id[:-1] + tail


def _tamper_chunk_row_tamper(index_dir: Path, manifest: dict[str, Any]) -> None:
    """Break one chunk row's text hash (check 6); the file sha is refreshed."""
    path = index_dir / "chunks.jsonl"
    parts = path.read_bytes().split(b"\n")
    row = json.loads(parts[0])
    row["text"] = row["text"] + " tampered"
    parts[0] = json.dumps(row, ensure_ascii=False).encode("utf-8")
    path.write_bytes(b"\n".join(parts))
    _refresh_file_sha(manifest, index_dir, "chunks.jsonl")


def _tamper_vector_bad_norm(index_dir: Path, manifest: dict[str, Any]) -> None:
    """Double one stored row so its norm leaves 1 ± 1e-3 (check 7)."""
    import numpy as np

    path = index_dir / "vectors.npy"
    array = np.load(path, allow_pickle=False)
    array[0] = array[0] * 2.0
    np.save(path, array)
    _refresh_file_sha(manifest, index_dir, "vectors.npy")


def _evidence_target(data: Mapping[str, Any]) -> str:
    """The first resolved evidence chunk id in a ``kg.json`` mapping."""
    for edge in data.get("edges", []):
        for item in edge.get("evidence", []):
            if item.get("chunk_ids"):
                return item["chunk_ids"][0]
    raise ConfigError(
        "the synthetic kg has no resolved evidence", reason="invalid_value"
    )


def _rewrite_evidence(data: dict[str, Any], old: str, new: str) -> None:
    """Replace one evidence chunk id in every evidence list of a ``kg.json`` mapping."""
    for edge in data.get("edges", []):
        for item in edge.get("evidence", []):
            for key in ("chunk_ids", "chunk_ids_full"):
                item[key] = [new if chunk_id == old else chunk_id for chunk_id in item.get(key, [])]


def _tamper_kg_evidence_chunk_missing(index_dir: Path, manifest: dict[str, Any]) -> None:
    """Point one evidence entry at a chunk id that does not exist (check 8)."""
    path = index_dir / "kg.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    _rewrite_evidence(data, _evidence_target(data), _MISSING_CHUNK_ID)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _refresh_file_sha(manifest, index_dir, "kg.json")


def _tamper_kg_alias_collision(
    index_dir: Path, manifest: dict[str, Any], fixture_path: Path
) -> None:
    """Append the fixture's colliding node pair to the copied ``kg.json`` (check 8)."""
    kg_file = load_kg_file(fixture_path)
    issues, _ = alias_collisions(kg_file.nodes)
    if not issues or not issues[0].ref:
        raise ConfigError("the alias fixture has no colliding pair", reason="invalid_value")
    first_id, second_id = issues[0].ref.split(" ")
    by_id = {node.id: node for node in kg_file.nodes}
    compiled = load_compiled_kg(index_dir / "kg.json")
    for node_id in (first_id, second_id):
        node = by_id[node_id]
        compiled.nodes.append(
            CompiledNode(
                **node.model_dump(mode="json"),
                alias_keys=CompiledAliasKeys(**node_alias_keys(node)),
            )
        )
    (index_dir / "kg.json").write_bytes(compiled_kg_bytes(compiled))
    _refresh_file_sha(manifest, index_dir, "kg.json")


def _tamper_evalfixture_row(index_dir: Path, manifest: dict[str, Any]) -> str:
    """Rename row 0 to an ``evalfixture_`` source with a recomputed chunk id (check 10).

    The ``kg.json`` evidence follows the rename so checks 6-9 still pass;
    without the switch, check 10 refuses the row.  Returns the old chunk id.
    """
    path = index_dir / "chunks.jsonl"
    parts = path.read_bytes().split(b"\n")
    row = json.loads(parts[0])
    old_id = row["chunk_id"]
    row["source_id"] = _EVALFIXTURE_SOURCE_ID
    row["flags"]["synthetic"] = True
    row["chunk_id"] = compute_chunk_id(
        row["source_id"], row["section_path"], row["text"], row.get("dup_index", 1)
    )
    parts[0] = json.dumps(row, ensure_ascii=False).encode("utf-8")
    path.write_bytes(b"\n".join(parts))
    kg_path = index_dir / "kg.json"
    kg_data = json.loads(kg_path.read_text(encoding="utf-8"))
    _rewrite_evidence(kg_data, old_id, row["chunk_id"])
    kg_path.write_text(json.dumps(kg_data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _refresh_file_sha(manifest, index_dir, "chunks.jsonl")
    _refresh_file_sha(manifest, index_dir, "kg.json")
    ordered = [json.loads(line)["chunk_id"] for line in parts if line.strip()]
    manifest["chunk_id_list_sha256"] = sha256_hex(canonical_json_bytes(ordered))
    return old_id


def _mock_ollama_embedder(*, models: list[dict[str, Any]] | None, unreachable: bool = False):
    """An Ollama transport over an ``httpx.MockTransport`` (no network, D-43).

    The instance carries the manifest's fake spec so the spec half of check 12
    passes and the live ``verify()`` half is exercised: the mock answers with
    the spec's own model name, letting each row target presence/digest/reachability.
    """
    import httpx

    spec = EMBEDDER_SPECS["fake:hash-v1"]

    def handler(request: httpx.Request) -> httpx.Response:
        if unreachable:
            raise httpx.ConnectError("the embedder is unreachable", request=request)
        return httpx.Response(200, json={"models": models or []})

    return OllamaEmbedder(
        spec, host="http://127.0.0.1:9", transport=httpx.MockTransport(handler)
    )


def _mock_models(*, digest: str) -> list[dict[str, Any]]:
    """A one-model ``/api/tags`` answer for the manifest spec's model name."""
    return [{"name": EMBEDDER_SPECS["fake:hash-v1"].model, "digest": digest}]


def apply_index_corruption(
    built: Any,
    case_id: str,
    *,
    tmp_root: Path | str,
    alias_fixture_dir: Path | str | None = None,
) -> CorruptionSetup:
    """Copy a built synthetic index under *tmp_root* and apply one mutation (D-39, XR-10).

    Only the copies are mutated; a production ``indexes_dir`` is refused before
    anything is written.  Returns the :class:`CorruptionSetup` to run through
    :func:`open_verified_index` and :func:`verify_index`.
    """
    if case_id not in _CASE_IDS:
        raise ConfigError("unknown corruption case id", reason="invalid_value")
    production = Path(os.path.normpath(str(paths_mod.rag_indexes_dir())))
    if Path(os.path.normpath(str(built.indexes_dir))) == production:
        raise ConfigError(
            "corruption helpers refuse the production indexes dir", reason="unsafe_path"
        )
    root = Path(tmp_root) / case_id
    root.mkdir(parents=True, exist_ok=True)
    indexes_dir = root / "indexes"
    indexes_dir.mkdir(parents=True, exist_ok=True)
    knowledge_dir = root / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    environ = _synthetic_environ()
    target_id = built.index_id
    embedder: Any = None

    if case_id == "missing_dir":
        target_id = "idx_" + "0" * 16
    elif case_id == "bad_pattern":
        target_id = "not-a-published-index"
        shutil.copytree(built.indexes_dir / built.index_id, indexes_dir / built.index_id)
    elif case_id == "tmp_dir_name":
        target_id = f".tmp-{built.index_id}-1234abcd"
        shutil.copytree(built.indexes_dir / built.index_id, indexes_dir / target_id)
    else:
        if case_id == "dir_name_mismatch":
            target_id = _other_index_id(built.index_id)
        shutil.copytree(built.indexes_dir / built.index_id, indexes_dir / target_id)
        work = indexes_dir / target_id
        if case_id == "dir_name_mismatch":
            return CorruptionSetup(indexes_dir, knowledge_dir, target_id, environ, None)
        manifest = _read_manifest(work)
        if case_id == "status_verifying":
            manifest["status"] = "verifying"
        elif case_id == "identity_mismatch":
            manifest["identity"] = {**manifest["identity"], "mutated": True}
        elif case_id == "schema_unsupported":
            manifest["payload_schema_version"] = "chunk-payload/9.9"
        elif case_id == "textnorm_mismatch":
            manifest["textnorm_version"] = "0.0-test"
        elif case_id == "file_sha_flip":
            with open(work / "chunks.jsonl", "ab") as handle:
                handle.write(b"\n")
            _write_manifest(work, manifest)
            return CorruptionSetup(indexes_dir, knowledge_dir, target_id, environ, None)
        elif case_id == "chunk_row_tamper":
            _tamper_chunk_row_tamper(work, manifest)
        elif case_id == "vector_bad_norm":
            _tamper_vector_bad_norm(work, manifest)
        elif case_id == "kg_evidence_chunk_missing":
            _tamper_kg_evidence_chunk_missing(work, manifest)
        elif case_id in _ALIAS_FIXTURES:
            if alias_fixture_dir is None:
                raise ConfigError(
                    "the alias rows need the 11-19 fixture directory", reason="invalid_value"
                )
            _tamper_kg_alias_collision(
                work, manifest, Path(alias_fixture_dir) / _ALIAS_FIXTURES[case_id]
            )
        elif case_id == "sources_version_mismatch":
            snapshot_path = work / "sources.json"
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            snapshot["corpus_version"] = snapshot["corpus_version"] + "-mutated"
            snapshot_path.write_text(
                json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            _refresh_file_sha(manifest, work, "sources.json")
        elif case_id == "synthetic_without_switch":
            environ = _without_switch(environ)
        elif case_id == "evalfixture_without_switch":
            _tamper_evalfixture_row(work, manifest)
            environ = _without_switch(environ)
        elif case_id == "registry_missing":
            (knowledge_dir / "sources.yaml").unlink(missing_ok=True)
            (knowledge_dir / "sources.lock.yaml").unlink(missing_ok=True)
        elif case_id == "embedder_spec_mismatch":
            spec = EMBEDDER_SPECS["fake:hash-v1"]
            embedder = FakeHashEmbedder(
                dataclasses.replace(spec, key="fake:hash-v9", model="fake-hash-v9"),
                environ,
            )
        elif case_id == "embedder_digest_mismatch":
            embedder = _mock_ollama_embedder(models=_mock_models(digest="sha256:" + "0" * 64))
        elif case_id == "embedder_model_absent":
            embedder = _mock_ollama_embedder(models=[])
        elif case_id == "embedder_unreachable":
            embedder = _mock_ollama_embedder(models=None, unreachable=True)
        _write_manifest(work, manifest)
        return CorruptionSetup(indexes_dir, knowledge_dir, target_id, environ, embedder)

    return CorruptionSetup(indexes_dir, knowledge_dir, target_id, environ, embedder)
