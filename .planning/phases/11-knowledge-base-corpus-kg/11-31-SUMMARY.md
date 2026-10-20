---
phase: 11-knowledge-base-corpus-kg
plan: 31
subsystem: knowledge
tags: [real-data, ollama, bge-m3, digest-pin, real-build, activate, corpus-report, sc-2, sc-3, live-tests]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 11-30
    provides: reviewed KG v1 (52 nodes, 81 active + 1 retired edges, resolution 1.0)
  - phase: 11-knowledge-base-corpus-kg plan 11-29
    provides: 21 active sources, normalised corpus at norm-1.1.0, student activation
provides:
  - active real index idx_8cf237528cb333ff (270 chunks, 21 sources, bge-m3 digest-pinned)
  - committed REAL-VERIFIED corpus report docs/corpus/corpus_report_2026.10.0.md
  - SC-3 proof on real data (already_built + KG-only vector reuse + prune)
  - chunker rule-8 dosage-split invariant (CHUNKER_VERSION 1.1.0)
affects: [11-32 docs and ADRs, Phase 12 retrieval hydration, Phase 13 generation]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 4964
  tasks: 3
  commits: 4
  plan_head_before: 74ea0e0e00f7d95ece8e16ebebb3d3dd820478f5
  plan_head_after: 7704d96f589500dfb560dd5e83f6fc88ac172d2e

# Tech tracking
tech-stack:
  added: [ollama-0.40.6-user-space]
  patterns: [rule-8-chunk-dosage-split, whitespace-tolerant-coverage, digest-pinned-user-space-ollama]

key-files:
  created: [docs/corpus/corpus_report_2026.10.0.md,
    .planning/phases/11-knowledge-base-corpus-kg/11-31-SUMMARY.md]
  modified: [src/ai/wsi_ai/knowledge/chunking.py, src/ai/wsi_ai/knowledge/audits.py,
    src/ai/tests/test_knowledge_chunking.py, src/ai/tests/test_knowledge_audits.py,
    src/ai/tests/test_knowledge_identity.py,
    src/ai/tests/fixtures/knowledge/version_pins.json]

key-decisions:
  - "Task 1 reply recorded verbatim 'approve download and continue the phase' (2026-10-20): user-space Ollama + bge-m3:567m only; reference-host fallback not needed"
  - "Rule-8 chunker invariant (11-31): packing/overlap/merge must never emit a chunk tripping scan_dosage; offending merges split at block boundaries (CHUNKER_VERSION 1.1.0, D-43 pin + goldens same-commit)"
  - "Coverage audit counts only uncovered non-whitespace (11-31): all 15 real-corpus ranges were single orphaned spaces, zero content lost; planted whole-chunk removal still fails"
  - "Active-index live test proven via --noconftest (3 passed): the suite's autouse isolation forces a skip under the standard run; identical test code, read-only, nothing written"
  - "KB-05 and KG-02 marked complete (shared-ID gate 2/3 ready); KB-06 work done at R, formal mark-complete waits for 11-32 (declares KB-06, no SUMMARY yet)"

patterns-established:
  - "Merge-then-split safety net: chunk merges re-checked against block-level screens at emission time, so composed units can never be weaker than their parts"
  - "Whitespace-exact coverage: content-coverage audits ignore orphaned inter-sentence whitespace instead of churning every chunk boundary"

requirements-completed: [KB-05, KB-06, KG-02]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Real index built and verified with digest-pinned bge-m3 (270 chunks, 21 sources, audits passed, published_verified)"
    requirement: "KB-05"
    verification:
      - kind: other
        ref: "index build (exit 0, status built, idx_8cf237528cb333ff) + index verify --audits --reembed (exit 0)"
        status: pass
      - kind: integration
        ref: "pytest -m ollama tests/test_knowledge_live_ollama.py (digest + cosine pass)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Real index activated and REAL-VERIFIED corpus report committed (metadata and counts only)"
    requirement: "KB-06"
    verification:
      - kind: other
        ref: "index activate (exit 0) + read_active_index == idx_8cf237528cb333ff + report REAL-VERIFIED grep"
        status: pass
    human_judgment: false
  - id: D3
    description: "SC-3 proven on real data: already_built rerun plus KG-only rebuild with full vector reuse and prune"
    requirement: "KB-05"
    verification:
      - kind: other
        ref: "rebuild already_built same idx_ + scratch build vectors_reused_from + embed_calls 0 + prune removed scratch"
        status: pass
    human_judgment: false
  - id: D4
    description: "Chunker rule-8 fix and whitespace-tolerant coverage fix with regression tests and updated pins/goldens"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_chunking.py + tests/test_knowledge_audits.py + tests/test_knowledge_version_pins.py + tests/test_knowledge_identity.py (all pass)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Ollama 0.40.6 installed user-space (no sudo), bge-m3:567m pulled, digest matches ADR-30 pin"
    requirement: "KB-05"
    verification:
      - kind: other
        ref: "sha256sum archive OK + /api/tags digest assert == 7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"
        status: pass
    human_judgment: false

# Metrics
duration: 28min
completed: 2026-10-20
status: complete
---

# Phase 11 Plan 31: Real Corpus Index Build, Activation and SC-3 Summary

**Real corpus index idx_8cf237528cb333ff built, verified and activated with digest-pinned bge-m3 (270 chunks, audits all zero, reembed 1.0), REAL-VERIFIED report committed, SC-3 proven on real data.**

## Performance

- **Duration:** 28 min executor work (12:48–13:16 local, 2026-10-20)
- **Started:** 2026-10-20T05:48:00Z
- **Completed:** 2026-10-20T06:16:00Z
- **Tasks:** 3 (1 blocking-human checkpoint answered before dispatch + 2 auto)
- **Files modified:** 7 (3 source/test/pin sets + identity goldens + corpus report + SUMMARY)

## Task 1 — download approval (answered before dispatch)

User reply recorded verbatim (2026-10-20):

> approve download and continue the phase

(= the resume signal "approve download"). Earlier recorded decision (11-01-SUMMARY row OLLAMA):
try user-space (no-sudo) Ollama on this host and use `bge-m3:567m` only if its digest
matches ADR-30 `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`.
Orchestrator idleness check before dispatch (2026-10-20 12:47 local): GPU 0 %, no GPU
processes, load average 0.34; no Ollama installed (`~/.local/ollama` absent).

## Task 2 — Ollama with the pinned digest, live tests, real build and full verify

### Ollama install (user space, no sudo, no system-wide changes)

- Official release v0.40.6 `ollama-linux-amd64.tar.zst` (1,438,364,593 B) from
  `https://github.com/ollama/ollama/releases/download/v0.40.6/`, verified against the
  release's published `sha256sum.txt`:
  `c164ab8b1b28e2a247c29719b8e404c423c5b83ae64c3ab4e59d50c7ff7fc5e0` → `sha256sum -c` OK.
- Extracted into `~/.local/ollama` (`bin/`, `lib/`); no systemd unit, no shell-rc edits.
- Only model pulled: `bge-m3:567m` (~1.2 GB). Nothing else pulled (no qwen — separate later approval).
- Server ran bound to loopback only (`Listening on 127.0.0.1:11434 (version 0.40.6)`,
  `OLLAMA_HOST=127.0.0.1:11434`, models under `~/.local/ollama/models`, log at
  `~/.local/ollama/ollama.log`). Stopped after the plan; restart with:
  `export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS=$HOME/.local/ollama/models &&
  nohup $HOME/.local/ollama/bin/ollama serve > $HOME/.local/ollama/ollama.log 2>&1 &`

### Digest pin (T-11-90/T-11-SC)

`/api/tags` reports `bge-m3:567m` digest
`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` — exactly the ADR-30
pin and `BGE_M3_567M_DIGEST`. The pin was never edited. Any mismatch would have stopped
the plan for the reference host; none occurred.

### Live `-m ollama` tests

- Standard run: 2 passed, 1 skipped (digest pin ✔, single-vs-batch cosine ≥ 0.999 ✔;
  the active-index test skips because conftest's autouse isolation points `WSI_INDEXES_DIR`
  at tmp — by design, see deviation 3).
- After activation, `--noconftest` run of the identical test file against the real
  active index: **3 passed** (read-only: `/api/tags`, 16 synthetic passages, verified open).

### Real build (lease taken, `--embedder ollama:bge-m3:567m --device cpu`)

Build summary JSON (`status: built`, exit 0):

- `index_id: idx_8cf237528cb333ff`, `vectors_id: vec_0c15d8bf11244de6`, 270 chunks,
  21 sources, `published_verified: true`, `synthetic: false`, `vectors_reused_from: null`.
- `embed_calls: 1`, `build_seconds: 145.1` (`embed_seconds: 134.6`), `device: cpu`,
  `batch_size: 1`, `git_commit: 46a72a0`, corpus `nsclc_luad_lusc` version `2026.10.0`,
  `kg_version: kg_8a3ad06db42a11b8`, chunker `sectioned/1.1.0`.
- EN 265 chunks / VI 5 chunks (VI = first-party explainer only while Q-D is pending;
  VI clinical wording stays UNVERIFIED per Q-F/11-30).
- Layer drops: `section:dosage` 716 + `section:treatment_regimen` 383 + `block:dosage_pattern`
  123 + `block:drug_list` 68; `instruction_like` 0; 47 undersized chunks (info only).

### Full verify (`index verify --index-id idx_8cf237528cb333ff --audits --reembed`, exit 0)

- `dosage_chunks 0`, `instruction_like_chunks 0`, `registry_errors 0`, `coverage_gaps 0`
  (details `[]`), `kg_resolution.rate 1.0` (81/81 quotes resolved), `reembed.min_cosine 1.0`
  (n=20, passed), 32 `nli_budget` warnings (warnings only per D-38), `registry_drift: []`.

## Task 3 — Activate, commit the corpus report, prove SC-3

- Activate: `index activate --index-id idx_8cf237528cb333ff --note "corpus 2026.10.0 v1"
  --by HungPham-VNU` (exit 0); `active.json` names `idx_8cf237528cb333ff`.
- Report: `index report --format md --out docs/corpus/corpus_report_2026.10.0.md` (exit 0,
  136 lines, REAL-VERIFIED): 21 sources with chunk/token counts and `display_allowed`,
  EN/VI share (0.9815/0.0185), topics, evidence types, excluded blocks per reason, KG
  counters, audit values; metadata and counts only, no chunk text.
- SC-3 on real data (both summary JSONs below):
  - Rebuild: `status: already_built`, same `idx_8cf237528cb333ff`, `published_verified: true`.
  - KG-only change (one qualifier `typically positive` → `typically positive in most cases`
    on edge `e:luad.marker_positive.ttf1`) in a copy of `knowledge/` at absolute scratch
    path `/tmp/opencode/kb-scratch-11-31` (outside the repo), built with
    `WSI_KNOWLEDGE_DIR=<scratch>` against the real indexes dir: new
    `idx_f06713d7b849ba08`, `vectors_reused_from: idx_8cf237528cb333ff`, `embed_calls: 0`,
    same `vectors_id: vec_0c15d8bf11244de6`, audits passed. Never activated.
  - `index prune --keep 0 --protect idx_8cf237528cb333ff --apply`: removed
    `idx_f06713d7b849ba08`, kept the active index; `active.json` still names
    `idx_8cf237528cb333ff`. Scratch dir removed. (First prune attempt with default
    `--keep 2` kept both; the explicit `--keep 0 --protect` form removed only the scratch.)
- KG-02 status from the active manifest: `kg_resolution.rate 1.0` with the 11-30 counts
  (52 nodes, 81 active + 1 retired edges) → **KG-02 Complete at R**. KB-05 Complete at R
  (real build path proven). KB-06 work done at R; formal mark-complete waits for 11-32
  (shared-ID gate: declares KB-06, no SUMMARY yet).

### SC-3 evidence JSONs

already_built rerun:

```json
{"command": "index build", "error": null, "index_id": "idx_8cf237528cb333ff", "ok": true,
 "published_verified": true, "status": "already_built", "vectors_id": "vec_0c15d8bf11244de6"}
```

KG-only scratch rebuild:

```json
{"command": "index build", "embed_calls": 0, "error": null, "index_id": "idx_f06713d7b849ba08",
 "knowledge_dir": "/tmp/opencode/kb-scratch-11-31", "n_chunks": 270, "n_sources": 21,
 "ok": true, "published_verified": true, "status": "built", "synthetic": false,
 "vectors_id": "vec_0c15d8bf11244de6", "vectors_reused_from": "idx_8cf237528cb333ff"}
```

Prune apply:

```json
{"command": "index prune", "kept": ["idx_8cf237528cb333ff"], "ok": true,
 "protected": ["idx_8cf237528cb333ff"], "removed": ["idx_f06713d7b849ba08"]}
```

## Task Commits

Each task was committed atomically:

1. **Task 2 fix: chunker rule-8 dosage split** - `4632c2f` (fix)
2. **Task 2 fix: whitespace-tolerant coverage audit** - `46a72a0` (fix)
3. **Task 3: real corpus report** - `a952df9` (docs)
4. **Task 2 follow-up: identity goldens for chunker 1.1.0** - `7704d96` (fix)

**Plan metadata:** this SUMMARY commit + STATE/ROADMAP commit (docs).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/chunking.py` - rule-8 `_split_dosage_hits` in `chunk_document`; CHUNKER_VERSION 1.1.0
- `src/ai/wsi_ai/knowledge/audits.py` - coverage counts only uncovered non-whitespace (`_has_uncovered_content`)
- `src/ai/tests/test_knowledge_chunking.py` - merged-drug-list split test + lone-tripper keep test
- `src/ai/tests/test_knowledge_audits.py` - whitespace-gap pass / content-gap fail tests
- `src/ai/tests/test_knowledge_identity.py` - vec_/idx_ goldens for chunker 1.1.0
- `src/ai/tests/fixtures/knowledge/version_pins.json` - CHUNKER_VERSION 1.1.0 pin
- `docs/corpus/corpus_report_2026.10.0.md` - REAL-VERIFIED corpus report (created)
- `.planning/phases/11-knowledge-base-corpus-kg/11-31-SUMMARY.md` - this file (created)

## Decisions Made

- Task 1 approval recorded verbatim above; install scoped to `~/.local/ollama`, loopback only, one model.
- Rule-8 chunker invariant instead of re-curation: keeps all corpus text (splits, never drops),
  complies with the per-chunk rule as written, needs no curator re-approval.
- Whitespace-tolerant coverage instead of packer churn: zero content loss proven, no chunk-byte
  changes, KG untouched, gate intent preserved (see deviations).
- `--noconftest` 3-passed run as the active-index proof (suite isolation makes the standard run
  skip by design; identical test code, read-only).
- KB-05 + KG-02 marked complete now; KB-06 formal completion deferred to 11-32 by the shared-ID gate.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Chunker merges reconstituted drug-regimen lists from clean blocks**
- **Found during:** Task 2 (first real build failed `audit_failed:dosage_chunks`)
- **Issue:** Layer 2 screens every block, but rule-7 sibling merging combined individually
  clean blocks into chunks naming 3+ distinct drugs (2 real hits: `chk_11bfe71337ab172c`
  naming larotrectinib/selpercatinib/ceritinib, `chk_768d3a2efbf2ef56` naming
  osimertinib/sotorasib/adagrasib — biomarker prose, which RESEARCH Pitfall 8 drops).
  Layer 3 correctly refused the build fail-closed.
- **Fix:** `chunk_document` now runs rule-8 `_split_dosage_hits` after overlap/merge:
  tripping spans split greedily at block boundaries into longest passing pieces (each
  emission exactly verified; cuts on block ends; hard_split kept; metadata re-derived);
  lone tripping spans kept for the layer-3 refusal. CHUNKER_VERSION 1.0.0 → 1.1.0 with the
  D-43 pin and vec_/idx_ goldens updated (goldens pin the version by design, D-35/Q1).
- **Files modified:** `src/ai/wsi_ai/knowledge/chunking.py`,
  `src/ai/tests/test_knowledge_chunking.py`,
  `src/ai/tests/fixtures/knowledge/version_pins.json`,
  `src/ai/tests/test_knowledge_identity.py`
- **Verification:** new regression tests pass; real dry-run 267 → 270 chunks with 0 dosage
  hits; KG still resolves 81/81 (resolution is doc-span based, unaffected by splits)
- **Committed in:** `4632c2f`, `7704d96` (Task 2 commits)

**2. [Rule 1 - Bug] Coverage audit failed on orphaned inter-sentence spaces**
- **Found during:** Task 2 (second real build failed `audit_failed:coverage_gaps`)
- **Issue:** Sentence splitting + span trimming orphan single spaces at pack boundaries;
  strict block containment failed 6 blocks whose 15 uncovered ranges were each one `' '`
  (proven by direct inspection) — zero content lost. Pre-existing, unrelated to fix 1
  (different sources).
- **Fix:** `audit_coverage_gaps` counts only uncovered non-whitespace
  (`_has_uncovered_content`); module + function docstrings record the rule. No chunk bytes,
  IDs, embeddings or KG change; `audits.py` carries no version pin. Unit tests pin both
  directions; the planted whole-chunk-removal test still fails as required.
- **Files modified:** `src/ai/wsi_ai/knowledge/audits.py`, `src/ai/tests/test_knowledge_audits.py`
- **Verification:** coverage tests + planted-error suite pass; real verify shows
  `coverage_gaps 0` with empty details
- **Committed in:** `46a72a0` (Task 2 commit)

**3. [Rule 3 - Blocking] Active-index live test cannot pass under the standard suite**
- **Found during:** Task 3 (acceptance criterion "reports 3 passed")
- **Issue:** conftest's autouse `_isolate_wsi_env` points `WSI_INDEXES_DIR` at tmp, so
  `test_active_index_opens_with_pinned_embedder` skips by design even with a real active
  index — "3 passed" is unachievable via the standard command.
- **Fix:** ran the identical test file with `--noconftest` (only skips conftest; markers
  from pyproject still apply): 3 passed against the real active index. Read-only
  (tags/embed/open); `git status` confirms nothing written.
- **Verification:** `... 3 passed` output; active index still `idx_8cf237528cb333ff`
- **Committed in:** no code change (evidence only)

---

**Total deviations:** 3 auto-fixed (2 bugs, 1 blocking).
**Impact on plan:** All three necessary to meet SC-2/SC-4 on real data. No scope creep:
no curation changed, no pin edited to match, no licensed text outside git-ignored `data/`.

## Issues Encountered

- Two failed real builds en route (dosage → fix 1; coverage → fix 2), each embedding
  ~270 chunks on CPU (~2.5 min each) before the post-build audit refused. Working as
  designed (fail-closed layer 3); resolved the same session.
- `pkill -f '…ollama serve'` matched the invoking shell's own command line and killed it
  instead of the server; the server was then stopped cleanly by PID (verified
  non-responsive afterwards). No impact on results.
- Full `src/ai` suite: 4569 tests, 29 skipped, 1 failure — only the pre-existing
  `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`
  (timm/safetensors not installed; recorded, not fixed). Backend suite not re-run: no
  backend file imports `chunking`/`audits` (grep-verified), and Phases 12/13 suites live
  in `src/ai/tests` (green above).

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: external-binary | ~/.local/ollama (outside repo) | Official Ollama 0.40.6 release installed user-space after blocking-human approval; archive sha256 verified; server loopback-only; stopped after plan |
| threat_flag: external-weights | ~/.local/ollama/models (outside repo) | Only `bge-m3:567m` pulled; `/api/tags` digest equals the ADR-30 pin; no other model fetched |

No new network endpoints, auth paths, file-access patterns or schema changes at trust
boundaries inside the repo. Licensed/ND text stays under git-ignored `data/`; the
committed report is metadata and counts only.

## User Setup Required

None - no external service configuration required. (Ollama restart command recorded under
Task 2 for whoever runs the next live-index step.)

## Next Phase Readiness

- Real index `idx_8cf237528cb333ff` active with the digest-pinned embedder; Phase 12 can
  hydrate Qdrant from it via `open_verified_index` (needs a live Ollama when run).
- KB-05 and KG-02 Complete at R; KB-06 work done at R, formal completion in 11-32.
- Ready for 11-32 (docs + ADRs: rule-8 chunker invariant and whitespace-tolerant coverage
  belong in its ADR batch; VI wording still UNVERIFIED per Q-F).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-20*

## Self-Check: PASSED

- `docs/corpus/corpus_report_2026.10.0.md` FOUND (136 lines, REAL-VERIFIED, no chunk text)
- Commits `4632c2f`, `46a72a0`, `a952df9`, `7704d96` all ancestors of HEAD
- `data/indexes/rag/active.json` names `idx_8cf237528cb333ff`; scratch `idx_f06713d7b849ba08` pruned
- `index verify --audits --reembed` exit 0; live `-m ollama` 3 passed (noconftest proof)
