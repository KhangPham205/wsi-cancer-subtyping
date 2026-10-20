---
phase: "13"
slug: "grounded-generation-safety-engine"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-19"
---

# Phase 13 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Research: `13-RESEARCH.md` (Validation Architecture section is normative here).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (config: `src/ai/pyproject.toml` `[tool.pytest.ini_options]`; `ollama` marker + `addopts -m 'not ollama'` already registered) |
| **Config file** | `src/ai/pyproject.toml` |
| **Quick run command** | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_*.py -q` |
| **Full suite command** | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` |
| **Estimated runtime** | ~60–120 seconds (I+S; live `-m ollama` suite excluded — human-gated, minutes of GPU) |

---

## Sampling Rate

- **After every task commit:** Run the quick command scoped to the touched file, e.g. `pytest tests/test_generation_router.py -q`
- **After every plan wave:** Run the full `src/ai` suite (`-q`, live deselected by default)
- **Before `/gsd:verify-work`:** Full suite green AND live suite passed-not-skipped (`pytest -m ollama tests/test_generation_live_ollama.py -q`) AND smoke benchmark written
- **Max feedback latency:** 180 seconds (I+S)

---

## Per-Task Verification Map

 wave_0 files are created by the plans in the Wave column; Status starts ⬜ pending.
 Live rows (L-01..L-03) are automated commands behind a human checkpoint (Ollama absent until 11-31).

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 13-01-01 | 01 | 1 | GEN-01/SAFE-06 | — | Skeleton imports; no heavy modules | unit (subprocess) | `pytest tests/test_generation_import_guard.py -q` | ❌ W0 | ⬜ pending |
| 13-01-02 | 01 | 1 | GEN-01 | T-config | Unknown env keys raise; loopback-only host; `data_root()`-based paths; gates separated | unit | `pytest tests/test_generation_config.py -q` | ❌ W0 | ⬜ pending |
| 13-02-01 | 02 | 1–2 | GEN-01 | T-llm | Timeouts/cancel/digest/options/`schema=None`; Fake scenarios; status six-states | unit (MockTransport) | `pytest tests/test_generation_provider.py -q` | ❌ W0 | ⬜ pending |
| 13-02-02 | 02 | 1–2 | GEN-02/XR-05/XR-16 | T-fixture | Gate matrix 8 combos; refusal before any chat; sha=`sha256(evidence_json_bytes)`; quotas; leak-scan TP/FP | unit | `pytest tests/test_generation_grounded_input.py tests/test_generation_normalize.py tests/test_generation_schema.py -q` | ❌ W0 | ⬜ pending |
| 13-02-03 | 02 | 1–2 | GEN-04 | — | Phase-12 conformance pair un-skipped | unit | `pytest tests/test_retrieval_golden_packs.py -q` | ✅ | ⬜ pending |
| 13-03-01 | 03 | 2 | GEN-03/SAFE-01/02 | T-inject | Prompt IDs/sha; glossary ≥40/NFC; sanitiser code-points/PII; router categories × EN/VI/stripped/NFD; p95<20ms | unit | `pytest tests/test_generation_prompts.py tests/test_generation_glossary.py tests/test_generation_sanitize.py tests/test_generation_router.py -q` | ❌ W0 | ⬜ pending |
| 13-04-01 | 04 | 3 | SAFE-03 | T-unsafe | 10+/10− per rule × lang; negation window; anchored PII; LEAK n-grams; engine <10ms deterministic | unit | `pytest tests/test_generation_rules.py tests/test_generation_citations.py tests/test_generation_evidence_checks.py -q` | ❌ W0 | ⬜ pending |
| 13-05-01 | 05 | 3 | GEN-04/SAFE-03 | — | Max attempts 3/2; hard-violations never dropped; FP rates + Wilson CIs recorded | unit | `pytest tests/test_generation_repair.py tests/test_generation_fp_corpus.py -q` | ❌ W0 | ⬜ pending |
| 13-06-01 | 06 | 4 | SAFE-04/XR-11 | T-spoof | R-34 order; watermarks; attribution fields; contract snapshot; confidence == shared fixture; fixed-text allowlist exact | unit | `pytest tests/test_generation_texts.py tests/test_generation_render.py -q` | ❌ W0 | ⬜ pending |
| 13-07-01 | 07 | 4 | GEN-04/SAFE-05 | T-replay | Identity component sensitivity; cache exact-match; audit triggers/immutability; replay parity; `finish_orphaned` | unit (tmp DBs) | `pytest tests/test_generation_identity_versions.py tests/test_generation_audit.py -q` | ❌ W0 | ⬜ pending |
| 13-08a-01 | 08a | 5 | GEN-04/SAFE-06 | T-inject | T-INJ-01..14 (14 tests); pipeline outcomes; version pins; R-40 guard (real `data/assistant/*.sqlite3` untouched) | unit | `pytest tests/test_generation_pipeline.py tests/test_generation_injection.py tests/test_generation_versions.py -q` | ❌ W0 | ⬜ pending |
| L-01 | 08b | 5 | GEN-01 R | — | Live insight EN/VI cites ⊆ existing IDs; fixed blocks from texts; audit complete | live (`-m ollama`) | `pytest -m ollama tests/test_generation_live_ollama.py -q` (must PASS, not skip) | ❌ W0 | ⬜ pending |
| L-02 | 08b | 5 | GEN-01 R | — | Smoke benchmark carries TTFT/tok/s/placement/determinism/digest + REAL-VERIFIED honesty label; rows in smoke DB only | live CLI | `python -m wsi_ai.generation.cli smoke --kind insight --lang vi --allow-synthetic --allow-fake-llm --out ../../experiments/benchmarks/generation_live_smoke.json --repeat 3` | ❌ W0 | ⬜ pending |
| L-03 | 08b | 5 | GEN-04 R | — | `fp-report` benchmark written with SYNTHETIC-TESTED label | CLI | `python -m wsi_ai.generation.cli fp-report --corpus tests/fixtures/generation/fp_corpus_v1.yaml --out ../../experiments/benchmarks/rules_v1_fp_corpus.json` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_generation_{import_guard,config}.py` — Wave 1 (13-01)
- [ ] `src/ai/tests/test_generation_{provider,grounded_input,schema,normalize}.py` — Wave 1–2 (13-02)
- [ ] `src/ai/wsi_ai/generation/testing/packs/*.json` + `testing/{results,sources_snapshot}` fixtures — Wave 1–2 (un-skips Phase-12 conformance)
- [ ] `src/ai/tests/test_generation_{prompts,glossary,sanitize,router}.py` + `fixtures/generation/router_cases.yaml` — Wave 2 (13-03)
- [ ] `src/ai/tests/test_generation_{rules,citations,evidence_checks,repair,fp_corpus}.py` + `fixtures/generation/{rule_examples.rules_v1.yaml,rule_cases.py,fp_corpus_v1.yaml,fixed_text_expected_hits.yaml}` — Wave 3 (13-04/05)
- [ ] `src/ai/tests/test_generation_{texts,render,identity_versions,audit,pipeline,injection,versions,live_ollama}.py` + `fixtures/generation/{answer_contract.schema.json,version_pins.json}` — Waves 4–5 (13-06/07/08)
- [ ] `src/ai/tests/conftest.py` R-40 session guard (fail if real `data/assistant/*.sqlite3` change) — Wave 1 if absent

*Framework install: none — pytest 9.1.1 + `ollama` marker + `addopts` already configured.*

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live Ollama suite + smoke on GPU (L-01/L-02), incl. quiet-window re-measure note (ADR-29 risk) | GEN-01 R | Needs installed Ollama + pinned model (11-31, user approval) + exclusive GPU lease; unloads foreign models | Human checkpoint: confirm 11-31 done and model pull verified (`/api/tags` digest == `845dbda0…697e`); run the two commands; confirm live tests PASS (not skip) and smoke JSON carries digest + placement |
| Optional trained-result smoke (`--result` of a trained model) | GEN-04 / R-47 | Needs registered trained model (verify V0/V4 at execution); refuses stale `pipeline_version` with exit 4 | With 11-31 done: run `cli smoke --result <trained result.json>`; expect success on 1.1.0, exit 4 `inference_pipeline_stale` on a 1.0.0 fixture |
| VI text quality spot-check | GEN-03 (UNVERIFIED clause) | No native reviewer in Phase 13 (Q-F) | Eyeball VI fixed texts for encoding/NFC issues only; do NOT sign off quality (deferred to UI-05) |

*All other phase behaviors have automated verification (I+S via FakeProvider/MockTransport/fixture packs).*

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 180s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
