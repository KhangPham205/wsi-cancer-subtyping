---
phase: "11"
slug: "knowledge-base-corpus-kg"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-15"
---

# Phase 11 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `11-RESEARCH.md` § Validation Architecture. `$REPO` = repo root, `$PY` = `src/backend/.venv/bin/python`.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 — three suites: wsi_ai (`src/ai`), backend (`src/backend`), experiments (`experiments/`) |
| **Config file** | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `addopts = "-ra -q"`; 11-01 adds the `ollama` marker and `-m 'not ollama'`) |
| **Quick run command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q -x tests/test_text_normalize.py tests/test_knowledge_*.py` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` |
| **Estimated runtime** | targeted task files < 30 s each; full src/ai suite ~25–110 s on this host |

---

## Sampling Rate

- **After every task commit:** the task's own test files (`-x -q`), under 30 s each; subprocess kill/crash tests use the fake embedder.
- **After every plan wave:** `src/ai` full suite + backend `tests/test_paths_parity.py` (full backend suite after 11-01).
- **Before `/gsd:verify-work`:** all three suites green; `-m ollama` live tests green on the reference host or skipped with a recorded reason; R evidence recorded in the 11-0x SUMMARYs.
- **Max feedback latency:** 30 seconds (targeted runs).

---

## Per-Task Verification Map

Rows are bound to task IDs once the PLAN.md files exist (planner fills `<automated>` per task). Requirement → test map from research:

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| TBD | TBD | TBD | KB-01 | T-11-* | strict registry validation, guards G1–G4, no licensed text tracked | unit + repo-content | `pytest -q tests/test_knowledge_registry.py tests/test_knowledge_guards.py tests/test_knowledge_repo_content.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-01 (XR-08) | — | absolute-only `WSI_*` dirs, one path policy | unit + backend matrix | `pytest -q tests/test_knowledge_settings_paths.py tests/test_runtime_paths.py`; backend `pytest -q tests/test_paths_parity.py` | ❌ / ✅ extend | ⬜ pending |
| TBD | TBD | TBD | KB-02 | T-11-* | MockTransport fetch/pin/verify/check/diff; read-only verify; redirect host check | unit | `pytest -q tests/test_knowledge_fetch.py tests/test_knowledge_pin_verify.py tests/test_knowledge_sources_cli.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-02 | T-11-* | JATS `ali:license_ref`; bot/challenge page refused | unit | `pytest -q tests/test_knowledge_fetch.py -k "license or challenge"` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-03 | T-11-* | XXE-safe parsing; dosage drop; quarantine | unit (needs `rag-build`) | `pytest -q -rs tests/test_knowledge_normalizers.py tests/test_knowledge_sections.py tests/test_knowledge_dosage_quarantine.py` (0 skips) | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-04 | — | payload schema, deterministic ids | unit | `pytest -q tests/test_knowledge_chunking.py tests/test_knowledge_payload.py tests/test_knowledge_ids.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-05 | T-11-* | embedder digest pin; atomic publish; strict open matrix; activate/prune | unit + subprocess | `pytest -q tests/test_knowledge_embedders.py tests/test_knowledge_identity.py tests/test_knowledge_index_build.py tests/test_knowledge_index_open.py tests/test_knowledge_index_activate_prune.py tests/test_knowledge_audits_report.py tests/test_knowledge_index_cli.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KB-05 (R) | T-11-* | live digest + re-embed cosine ≥ 0.999 | live (`-m ollama`, reference host) | `pytest -q -m ollama tests/test_knowledge_live_ollama.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | KG-01 | — | KG rules, 3 alias-collision fixtures, compile determinism | unit | `pytest -q tests/test_knowledge_kg.py tests/test_knowledge_quotes.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | all | — | version pins, import guards, AST boundaries | unit (subprocess) | `pytest -q tests/test_knowledge_version_pins.py tests/test_knowledge_import_guard.py` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/fixtures/knowledge/` tree (registries per V-rule, alias-collision KGs, recorded efetch/glossary/Europe PMC JSON/XML with an `ali:license_ref`-only case and a challenge-page HTML case, `version_pins.json`)
- [ ] Extend `src/ai/tests/conftest.py` `_isolate_wsi_env` (`WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR` → tmp) + the session R-40 guard
- [ ] Extend `tests/test_runtime_paths.py::ENV_HELPERS`; extend `src/backend/tests/test_paths_parity.py` (new row + 6 expected rows)
- [ ] `src/ai/pyproject.toml`: pydantic core dep, `ollama` marker + addopts, `rag-build` extra, package-data
- [ ] Framework install: `pip install -e "src/ai[ml,dev,rag-build]"` (USER approve)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Real normalise, 0 unknown headings | KB-03 (R) | needs the real pinned corpus (manual acquisitions) | `"$PY" -m wsi_ai.knowledge.cli normalize --all-active` |
| Real build / verify / activate / report | KB-05 (R), KB-06 | needs Ollama + digest-pinned `bge-m3:567m` (reference host only) | `index build … && index verify --audits --reembed && index activate && index report` |
| Real KG resolves 100% | KG-02 (R) | curated KG + real normalised corpus; student review of edges and VI aliases | `"$PY" -m wsi_ai.knowledge.cli kg validate --resolve --v1-size` |
| Licence decisions recorded | KB-01/KB-02 | supervisor decisions Q-C, Q-D | review records per active source |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
