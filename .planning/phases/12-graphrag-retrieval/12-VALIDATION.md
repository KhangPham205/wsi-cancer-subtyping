---
phase: "12"
slug: "graphrag-retrieval"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-19"
---

# Phase 12 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `12-RESEARCH.md` §Validation Architecture. Greenfield phase: every
> `test_retrieval_*` / `test_eval_gold_set` file is Wave 0 except the backend guard.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest ≥8.0 (`dev` extra) |
| **Config file** | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q -m 'not ollama'"`, `ollama` marker registered) |
| **Quick run command** | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_*.py tests/test_eval_gold_set.py` |
| **Full suite command** | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (+ `cd src/backend && .venv/bin/python -m pytest -q`, `cd experiments && ../src/backend/.venv/bin/python -m pytest -q`) |
| **Estimated runtime** | ~60–120 s synthetic; live `-m ollama` ≈5–10 min (human-gated) |

---

## Sampling Rate

- **After every task commit:** Run quick run command
- **After every plan wave:** Run full `src/ai` suite + backend `test_analysis_api.py -k does_not_import`
- **Before `/gsd:verify-work`:** Full suite must be green (wsi_ai, backend, experiments; vitest/Playwright unchanged-but-green)
- **Max feedback latency:** 300 seconds (600 s for live-gated runs)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 12-01-* | 01 | 1 | RET-01/02/04 | — | abs-only dirs; unknown-key reject; lazy import | unit+guard | `pytest -q tests/test_retrieval_config.py tests/test_retrieval_import_guard.py` + backend `test_paths_parity.py` | ❌ W0 | ⬜ pending |
| 12-02-* | 02 | 1 | RET-02 | T-12-01 | no second normaliser; collision triple-outcome | unit | `pytest -q tests/test_retrieval_linking.py` | ❌ W0 | ⬜ pending |
| 12-03-* | 03 | 1 | RET-01 | T-12-02 | no forbidden terms from confidence; deterministic plan hash | unit | `pytest -q tests/test_retrieval_templates.py tests/test_retrieval_query_formulation.py tests/test_retrieval_forbidden_terms.py` | ❌ W0 | ⬜ pending |
| 12-04-* | 04 | 1 | RET-03 | — | Qdrant↔numpy parity ≤1e-5; tie total order | unit | `pytest -q tests/test_retrieval_vector_store.py` (`importorskip` qdrant until approved install) | ❌ W0 | ⬜ pending |
| 12-05-* | 05 | 1 | RET-03 | T-12-03 | 23-row matrix identical class/reason/code; one batched embed call | unit | `pytest -q tests/test_retrieval_index_open.py tests/test_retrieval_embedding.py` | ❌ W0 | ⬜ pending |
| 12-06-* | 06 | 2 | RET-03 | — | RRF hand vectors; 11 reason codes; facet-first budget | unit | `pytest -q tests/test_retrieval_kg_expansion.py tests/test_retrieval_fusion.py tests/test_retrieval_provenance.py tests/test_retrieval_selection.py` | ❌ W0 | ⬜ pending |
| 12-07-* | 07 | 2 | RET-03/04 | T-12-04/05 | backed-facts invariant; no torch/qdrant in API; testing never in prod | unit+subprocess | `pytest -q tests/test_retrieval_retriever.py tests/test_retrieval_evidence_pack.py tests/test_retrieval_cli.py` | ❌ W0 | ⬜ pending |
| 12-08-* | 08 | 3 | RET-03/04 | T-12-04 | golden bytes identical; snapshot pinned; reason/failure/stage coverage meta | unit+meta | `pytest -q tests/test_retrieval_suite_coverage.py tests/test_retrieval_golden_packs.py tests/test_retrieval_version_pins.py` | ❌ W0 | ⬜ pending |
| 12-09-* | 09 | 1 | RET-05 | T-12-06 | find-quote has no retrieval import; spans resolve | unit | `pytest -q tests/test_eval_gold_set.py -k "mini or resolve or find_quote"` | ❌ W0 | ⬜ pending |
| 12-10-* | 10 | 3 | RET-05 | T-12-06/07 | truthful generated label; test split never run in Phase 12 | unit | `gold validate --require-spans` + `pytest -q tests/test_eval_gold_set.py` | ❌ W0 | ⬜ pending |
| 12-11-* | 11 | 4 | RET-03 R | T-12-04 | smoke JSON IDs+hashes only (scanned); 100% provenance; plan-hash ×3 | live | `pytest -m ollama tests/test_retrieval_live_ollama.py` + smoke script + SC-1 ×2 | ❌ W0 | ⬜ pending |
| 12-12-* | 12 | 5 | DOC | — | docs greps; ADR numbering (≥ADR-36, ADR-25 reserved) | other | full suites + doc-grep checks | ✅ (suites) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

Threat refs (Phase 12 register, planner expands into `<threat_model>` blocks): T-12-01 alias/normaliser divergence · T-12-02 forbidden-term leak from confidence · T-12-03 index-verification bypass · T-12-04 licence-text leakage into git · T-12-05 heavy imports in API process · T-12-06 gold contamination (test split / pre-freeze outputs) · T-12-07 untruthful authorship label.

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_retrieval_{config,linking,templates,query_formulation,forbidden_terms,import_guard}.py` — RET-01/02/04 (plan 12-01..12-03)
- [ ] `src/ai/tests/test_retrieval_{vector_store,embedding,index_open,kg_expansion,fusion,provenance,selection,retriever,evidence_pack,cli}.py` — RET-03/04 (plans 12-04..12-07)
- [ ] `src/ai/tests/{test_eval_gold_set,test_retrieval_suite_coverage,test_retrieval_golden_packs,test_retrieval_version_pins,test_retrieval_live_ollama}.py` — RET-05/R (plans 12-08..12-11)
- [ ] `src/ai/tests/fixtures/{retrieval,gold}/` + `wsi_ai/retrieval/testing/{corpus,regen_golden}.py` — shared fixtures
- [ ] `experiments/benchmarks/retrieval_real_smoke.py` + `experiments/tests/test_retrieval_smoke_script.py` — R verification (plan 12-11)
- [ ] Framework install: `pip install -e "../ai[rag]"` (qdrant-client 1.19.1 + networkx) — APPROVAL-GATED human checkpoint; Qdrant tests `importorskip` until present
- [ ] `src/backend/tests/test_paths_parity.py` — append `RetrievalSettings` cells (existing file, plan 12-01)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| qdrant-client + networkx install approval | RET-03 | User must approve new packages (no sudo; venv install) | Approve `pip install -e "../ai[rag]"`; executor shows `pip index versions`/PyPI audit first |
| Q-J gold authorship decision + student drafting/sign-off + `no_system_outputs_viewed` attestation | RET-05 | Human authorship + governance (cannot be automated) | Answer Q-J at 12-10 start; author in `data/eval/gold_v1_drafts/`; review, sign, attest at `gold freeze` |
| Supervisor sign 11-28 Task 3; Ollama + bge-m3 approval (11-31 Task 1); live R runs (12-11) | RET-03 R | Human-owned environment + credentials + GPU-arbitration window | Confirm no GPU job / large Ollama model active; allow `pytest -m ollama`, smoke, SC-1 ×2 after gold freeze |
| PROTOCOL.md prose approval (label + limitations generated/fixed) | RET-05 | Student accountability for evaluation design | Read `knowledge/eval/gold_v1/PROTOCOL.md`; confirm first-line label matches manifest modes |

*All other phase behaviors have automated verification.*

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 300s (600 s live-gated)
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
