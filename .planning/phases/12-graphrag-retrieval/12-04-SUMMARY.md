---
phase: 12-graphrag-retrieval
plan: 04
subsystem: retrieval
tags: [install, rag-extra, qdrant, vector-store, human-approval]

# Dependency graph
requires:
  - phase: 12-01
    provides: retrieval/config.py (k_vec, k_vec_overfetch), rag extra declaration in src/ai/pyproject.toml
  - phase: 11-knowledge-base-corpus-kg
    provides: canonical bytes/rounding helpers (wsi_ai.evidence_io, knowledge.canonical)
provides:
  - Installed rag extra in src/backend/.venv (qdrant-client 1.19.1, networkx 3.7)
  - VectorStore protocol with QdrantMemoryStore and NumpyVectorStore parity double
  - test_retrieval_vector_store.py (hydrate/filter/parity/tie/lazy-import tests)
affects: [12-05, 12-06, 12-07, 14-adapter]

# Actuals (#2632)
actuals:
  tokens: 7103
  tasks: 3
  commits: 1
plan_head_before: ac3a8b7e4d84b5adba5f90d66dacd1f398f9dbbb
plan_head_after: 8d46be2bada1e34c86bd45bb9a1273a47ffe74b0

# Tech tracking
tech-stack:
  added: [qdrant-client 1.19.1, networkx 3.7 (venv only, via src/ai[rag] extra)]
  patterns: [lazy heavy import inside __init__ only, over-fetch + 6dp round + (-score, chunk_id) deterministic cut]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/vector_store.py
    - src/ai/tests/test_retrieval_vector_store.py
  modified: []

key-decisions:
  - "Task 2 verify used importlib.metadata instead of the plan's qdrant_client.__version__: the module exposes no __version__ attribute (verified); versions and API surface confirmed directly."
  - "NumpyVectorStore computes cosine in float64 and shares the _order_and_cut helper with Qdrant, so parity holds within 1e-5 by construction."

patterns-established:
  - "Vector-store filter semantics live once in _payload_matches/_normalize_payload and are mirrored by the Qdrant MatchAny filter builder, keeping T-12-09 parity exact including sparse payloads."

requirements-completed: [RET-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "rag extra installed in src/backend/.venv (qdrant-client 1.19.1, networkx 3.7) after approval + PyPI identity re-check"
    requirement: "RET-03"
    verification:
      - kind: other
        ref: "src/backend/.venv/bin/python -c importlib.metadata versions + QdrantClient :memory: query_points/upload_points/MatchAny surface check"
        status: pass
    human_judgment: false
  - id: D2
    description: "VectorStore protocol, SearchFilter, VectorHit, QdrantMemoryStore and NumpyVectorStore in retrieval/vector_store.py"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_retrieval_vector_store.py (17 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Install approval and both PyPI identity tables recorded in this SUMMARY"
    requirement: "RET-03"
    verification: []
    human_judgment: true
    rationale: "Approval provenance is a human decision record, not a test assertion; the verifier must confirm the verbatim reply and identity tables below."

# Metrics
duration: 2min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 04: Approval-gated rag install + vector store Summary

**Qdrant 1.19.1 + networkx installed after recorded approval and PyPI re-check; deterministic Qdrant/numpy vector stores with parity tests ship**

## Performance

- **Duration:** 2 min (task work 08:55:49Z–08:57:26Z; close-out commits follow)
- **Started:** 2026-10-19T08:55:49Z
- **Completed:** 2026-10-19T08:57:26Z
- **Tasks:** 3 (1 checkpoint answered from record, 2 auto)
- **Files modified:** 2 (both created)

## Accomplishments

- Installed the approved `rag` extra into `src/backend/.venv`: qdrant-client 1.19.1, networkx 3.7 (no repo change; venv is git-ignored)
- Implemented `retrieval/vector_store.py`: `VectorStore` protocol, `SearchFilter`, `VectorHit`, `QdrantMemoryStore` (`:memory:` client, COSINE collection, `upload_points` batch 256, `query_points` + `MatchAny` on the three filtered keys, over-fetch + 6-dp round + `(-score, chunk_id)` sort and cut), `NumpyVectorStore` brute-force double
- Added `tests/test_retrieval_vector_store.py` (17 tests): point-ID namespace, lazy qdrant import (subprocess), measured-calls-only static check, production-seam check, hydrate/count, per-key and combined filters, sparse-payload parity, tie ordering incl. the D-25 a/b shape, Qdrant/numpy parity within 1e-5

## Task Commits

1. **Task 1: [USER] Approve the rag-extra install** — no commit (checkpoint; approval already recorded, see below)
2. **Task 2: Re-check PyPI identities and install the approved rag extra** — no commit (venv-only install, no repo file modified)
3. **Task 3: VectorStore protocol, QdrantMemoryStore and the numpy parity double (D-22)** - `8d46be2` (feat)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Approval and identity record (Tasks 1–2)

**Task 1 approval (recorded, not re-asked).** The user approved on 2026-10-19 with the verbatim words:

> "start executing, and I approve the download of 12-04"

Recorded in `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md` block `<user_decisions_2026_10_19>` row INSTALL-12 (commit 3098fe6). Per the orchestrator instruction this counts as the Task 1 reply "approve rag install". No human input was synthesised; Task 2's PyPI re-check still ran as mandatory.

**Task 2 PyPI identity re-check (2026-10-19, via webfetch + parsed JSON).** Both match the 12-RESEARCH Package Legitimacy Audit (official repos, SPK-02 precedent; SUS was telemetry-only):

| Project | Name | Latest version | Upload of that version | Source repository | Licence | requires_python | Yanked? | Verdict |
|---|---|---|---|---|---|---|---|---|
| qdrant-client | qdrant-client | 1.19.1 | 2026-09-16T06:43:12Z (wheel) | https://github.com/qdrant/qdrant-client | Apache-2.0 | >=3.10 | no (0/2 files) | matches-audit |
| networkx | networkx | 3.7 | 2026-09-21T16:45:14Z (wheel) | https://github.com/networkx/networkx | BSD (classifier; `license` field null) | >=3.12 | no (0/2 files) | matches-audit |

A 1.19.x satisfies the `qdrant-client>=1.19.1,<1.20` pin; 3.7 satisfies `networkx>=3.6,<4`. No mismatch, so the install proceeded with the plan's command: `src/backend/.venv/bin/python -m pip install -e "src/ai[rag]"` (main checkout, Python 3.12.3).

**Installed versions (2026-10-19):** qdrant-client 1.19.1 (new), networkx 3.7 (already present undeclared, now pinned via the extra). Also arrived as qdrant deps: grpcio, h2/hpack/hyperframe, portalocker, protobuf, urllib3. Confirmed: `QdrantClient(location=":memory:")` exposes `query_points` and `upload_points`; `MatchAny` constructs.

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/vector_store.py` — protocol, filter/hit types, both stores, D-22 point IDs and determinism
- `src/ai/tests/test_retrieval_vector_store.py` — 17 tests as above

## Decisions Made

- Task 2 verify used `importlib.metadata` instead of the plan's `qdrant_client.__version__`: the installed module exposes no `__version__` attribute (confirmed `hasattr == False`); versions and the `query_points`/`upload_points`/`MatchAny` surface were confirmed directly (see deviation 1).
- `NumpyVectorStore` accumulates cosine in float64 and shares `_order_and_cut` with the Qdrant path, so parity within 1e-5 holds by construction rather than by tuning.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Plan Task 2 verify command fails on installed qdrant-client**
- **Found during:** Task 2 (install verification)
- **Issue:** The plan's `<verify>` runs `import qdrant_client, networkx; print(qdrant_client.__version__, ...)` but qdrant-client 1.19.1 exposes no `__version__` attribute (`AttributeError`), so the command exits non-zero on a correct install.
- **Fix:** Verified versions via `importlib.metadata.version("qdrant-client" / "networkx")` → 1.19.1 / 3.7, plus a live `:memory:` surface check (`query_points`, `upload_points`, `MatchAny`). Acceptance criteria hold in substance (two versions printed, exit 0, qdrant 1.19.x).
- **Files modified:** none (verification only)
- **Committed in:** n/a (Task 2 makes no repo change)

**2. [Rule 1 - Bug] New test asserted a wrong import spelling**
- **Found during:** Task 3 (first suite run: 16 passed, 1 failed)
- **Issue:** `test_only_init_imports_qdrant_client` counted the substring `"import qdrant_client"` (0 hits) while the implementation uses `from qdrant_client import ...` (2 sites, inside `__init__`).
- **Fix:** Assert `source.count("from qdrant_client import") == 2` and no bare `import qdrant_client` outside those lines. Re-ran: 17 passed.
- **Files modified:** `src/ai/tests/test_retrieval_vector_store.py`
- **Committed in:** 8d46be2 (part of task commit)

---

**Total deviations:** 2 auto-fixed (2 Rule-1 bugs). **Impact on plan:** both were verification/test-wording fixes; implementation matches D-22 exactly. No scope creep.

## Issues Encountered

None beyond the two deviations above. Sibling retrieval suites (`test_retrieval_config`, `test_retrieval_import_guard`, `test_retrieval_kg_runtime`) still pass (46 tests).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 12-05..12-07 can hydrate vector search through `VectorStore` with stable, parity-proven ordering; content hashes built on 6-dp `(-score, chunk_id)` ordering stay stable.
- `qdrant_client` remains lazy (import-guard acceptance holds); the FastAPI process is untouched.
- RET-03 stays open for 12-05..12-07 (algorithm, pack, CLI); this plan delivered its RET-03 install + store slice.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*

## Self-Check: PASSED

- `[ -f src/ai/wsi_ai/retrieval/vector_store.py ]` → FOUND
- `[ -f src/ai/tests/test_retrieval_vector_store.py ]` → FOUND
- `git merge-base --is-ancestor 8d46be2 HEAD` → FOUND
- Plan `<verification>` (`pytest -q tests/test_retrieval_vector_store.py`) → 17 passed
- Acceptance: clean-subprocess import leaves `qdrant_client` out of `sys.modules` → pinned by `test_import_leaves_qdrant_client_out_of_sys_modules` (pass)
