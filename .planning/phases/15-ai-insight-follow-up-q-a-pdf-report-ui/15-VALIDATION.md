---
phase: "15"
slug: "ai-insight-follow-up-q-a-pdf-report-ui"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-22"
---

# Phase 15 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `15-RESEARCH.md` §Validation Architecture. Greenfield phase: every
> `features/assistant` vitest file, every `test_reporting_*` / `test_vi_review_record`
> / `test_reports_api` / `test_answer_contract_fixtures` / `test_report_ui_texts` file,
> the four-backend harness extension and the `wsi_ai/reporting/` package are Wave 0.
> Assumption A1: all Phase 14 seam names verified by 15-01 Task 0 against 14-0x-SUMMARYs.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (ai/backend/experiments) + vitest 2.0.3 + Playwright 1.63.0 (Chromium) + tsc |
| **Config file** | `src/ai/pyproject.toml` (`-m 'not ollama'`), `src/backend/pyproject.toml` (`-ra -q`), `src/frontend/vite.config.ts` (jsdom, excludes `tests/browser/**`), `src/frontend/playwright.config.ts` (`workers: 1`, `timeout: 45_000`) |
| **Quick run command** | `cd src/frontend && npx vitest run src/features/assistant` / `cd src/backend && .venv/bin/python -m pytest tests/test_reports_api.py -q` |
| **Full suite command** | `cd src/backend && .venv/bin/python -m pytest` + `cd src/ai && ../backend/.venv/bin/python -m pytest` (alone) + `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | ~60–180 s synthetic per area; Playwright four-backend ≈5–10 min; live R-level UAT human-gated |

---

## Sampling Rate

- **After every task commit:** Run quick run command for the touched area (`vitest run src/features/assistant`, targeted pytest file)
- **After every plan wave:** Run full area suite (`npx vitest run && npx tsc --noEmit`; `pytest` per package)
- **Before `/gsd:verify-work`:** Full suites green + `vite build` + `playwright test` (build first: previews serve dist/); counts recorded in AGENTS.md + `15-VERIFICATION.md`
- **Max feedback latency:** 300 seconds (600 s for Playwright-gated runs)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 15-01-00 | 01 | 1 | UI-01/02 | — | Task 0 seam audit vs 14-0x-SUMMARYs; adapters-only fix rule | other | doc review `15-01-SUMMARY.md` | ❌ W0 | ⬜ pending |
| 15-01-01 | 01 | 1 | UI-01 | T-15-01 | whitelist `parseAnswer`; unknown fields dropped; non-https→null; drift pinned to schema | vitest + pytest | `npx vitest run src/features/assistant` (`parseAnswer`, `contractKeys`) + `pytest tests/test_answer_contract_fixtures.py -q` | ❌ W0 | ⬜ pending |
| 15-01-02 | 01 | 1 | UI-01 | T-15-01 | text nodes only; no `dangerouslySetInnerHTML`; XSS fixture renders literally | vitest | `npx vitest run src/features/assistant` (`AnswerRenderer`, `noUnsafeHtml`) | ❌ W0 | ⬜ pending |
| 15-01-03 | 01 | 1 | UI-01 | — | user-initiated insight; no POST on mount; no regenerate; stage+tokens, never % | vitest + Playwright | `npx vitest run src/features/assistant` (`useInsight`, `InsightPanel`, `availability`) + `npx playwright test --project=seeded assistant.spec.ts` | ❌ W0 | ⬜ pending |
| 15-01-04 | 01 | 1 | UI-02 | — | drawer attribution verbatim; `lang`; fixture badge; Esc returns focus | vitest + Playwright | `npx vitest run src/features/assistant` (`EvidenceDrawer`) + drawer step in `assistant.spec.ts` | ❌ W0 | ⬜ pending |
| 15-01-05 | 01 | 1 | UI-01/02 | — | `report_ui.v1` texts; EN/VI parity; VI UNVERIFIED; no duplicate keys; identity ignores `report_ui` | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_report_ui_texts.py -q` | ❌ W0 | ⬜ pending |
| 15-02-01 | 02 | 2 | UI-03 | T-15-02 | suggestions API order; 500-char NFC limit; stateless notice; badge precedence; history + delete | vitest | `npx vitest run src/features/assistant` (`QAChat`, `QuestionInput`, `availability`) | ❌ W0 | ⬜ pending |
| 15-02-02 | 02 | 2 | UI-03 | — | stale inference keeps router answers; pipeline-stale disables insight+report only | vitest + Playwright | `QAChat.test.tsx › stale inference keeps router answers` + `assistant.spec.ts` pipeline-stale case (fault-injected `page.route`) | ❌ W0 | ⬜ pending |
| 15-02-03 | 02 | 2 | UI-04 | — | vitest axe zero violations (contrast rule off) | vitest | `npx vitest run src/features/assistant` (axe) | ❌ W0 | ⬜ pending |
| 15-03-01 | 03 | 3 | RPT-01 | — | C1 WeasyPrint 70 probe (fetcher/`write_pdf`/`attr()`); fonts vendored + verified | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_fonts.py tests/test_reporting_fetcher.py -q` | ❌ W0 | ⬜ pending |
| 15-03-02 | 03 | 3 | RPT-01 | T-15-03 | snapshot identity (`rep_` from `content_sha256`); no paths/raw; renumber global; format delegate | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_snapshot.py tests/test_reporting_references.py tests/test_reporting_formatting.py tests/test_reporting_imports.py -q` | ❌ W0 | ⬜ pending |
| 15-03-03 | 03 | 3 | RPT-01/03 | T-15-04 | render checks on fixtures (`requires_weasyprint`, `requires_poppler`); Noto-subsets-only; watermark iff synthetic; parity | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_render.py -q` | ❌ W0 | ⬜ pending |
| 15-03-04 | 03 | 3 | RPT-02 | T-15-05 | 202/200 dedup; pdf headers; list/delete; 404/409/422; cpu lane; R-47 gate delegates to Phase 14 (0-hit grep) | integration | `cd src/backend && .venv/bin/python -m pytest tests/test_reports_api.py tests/test_import_guard.py -q` | ❌ W0 | ⬜ pending |
| 15-03-05 | 03 | 3 | RPT-01 | — | `report_pdf` job publishes pdf+render.json; stale-slide/pipeline refuse; torch-free log line | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_job.py -q` | ❌ W0 | ⬜ pending |
| 15-03-06 | 03 | 3 | UI-04 | — | 4-backend E2E green; Playwright axe zero violations; `pdf_checks check` exits 0 | Playwright + CLI | `npx playwright test` (build first) | ❌ W0 (specs + harness ext.) | ⬜ pending |
| 15-03-07 | 03 | 3 | UI-05 | — | hash-bound VI record; absent→all-unverified; packet lists every scoped string | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_vi_review_record.py -q` + `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_vi_review_packet.py -q` | ❌ W0 | ⬜ pending |
| 15-03-08 | 03 | 3 | RPT-01/03 R | — | one real `rep_` via `report_pdf` job + `report_render.json` REAL-VERIFIED row (gated on 09-02 + TRAINED-ON-REAL + Qwen + real index) | live | manual UAT → `experiments/benchmarks/report_render.json` | ❌ W0 + BLOCKED (env) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

Threat refs (Phase 15 register, planner expands into `<threat_model>` blocks): T-15-01 stored/reflected XSS via model or evidence text · T-15-02 user PII in shared PDF · T-15-03 second percent formatter (R-44 divergence) · T-15-04 identifier/PII leak into PDFs or logs · T-15-05 stale-pipeline report persisted (R-47 bypass) · PDF asset exfiltration (`file:`/`http:`) mitigated by `data:`-only fetcher.

---

## Wave 0 Requirements

- [ ] `src/frontend/src/features/assistant/` — all modules/hooks/components/fixtures/tests (UI-01..03 + UI-04 vitest part)
- [ ] `src/ai/wsi_ai/reporting/` — all 12 modules + `templates/` + `fonts/` (RPT-01/03)
- [ ] `src/ai/tests/test_reporting_{snapshot,references,formatting,imports,fonts,fetcher,render,job}.py` + `test_vi_review_record.py` + `test_report_ui_texts.py` + `fixtures/reporting/` (RPT-01/03, UI-05)
- [ ] `src/backend/app/{api/routes/reports.py,services/report_service.py,schemas/reports.py}` + `tests/test_reports_api.py` + `test_answer_contract_fixtures.py` (RPT-02)
- [ ] `src/frontend/tests/browser/{assistant,assistant-states,report,a11y}.spec.ts` + harness extension (UI-04)
- [ ] `experiments/{benchmarks/benchmark_report_render.py,i18n/}` + `src/frontend/scripts/export-i18n.ts` (RPT-03 bench, UI-05)
- [ ] Framework installs: `pip install -e "../ai[report]"` + `npm install -D axe-core@4.13.0 @axe-core/playwright@4.13.0` — both `checkpoint:human-verify`, never agent-executed
- [ ] Source/adapter completions (Phase 14 `TEXT_SETS` append, `REPORT_ID_PATTERN` + migration 2 + DAO, error codes, `e2e_mixed` scenario, seeder `--only`, harness ext.) — implementation Wave 0

*(No gaps: existing `pytest`/`vitest`/`playwright` configs already cover the phase; `tsc` excludes `tests/browser` + `scripts` by design.)*

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| `weasyprint>=70,<71` + `jinja2>=3.1` install approval (no sudo/apt) | RPT-01 | User must approve new packages; Pango already present | Approve `pip install -e "../ai[report]"` in `src/backend`; executor shows PyPI audit first |
| axe-core + @axe-core/playwright pin (4.13.0 vs 4.14.0 decision) | UI-04 | Version drift needs planner/human pin | Decide exact pin, approve `npm install -D`; record in `package.json` |
| VI medical reviewer sign-off (`vi_wording_v1.yaml`, Q-F) | UI-05 | Human authorship + clinical governance | Send packet after 15-02 merges; reviewer returns CSV; apply; record hashes; flip markers; else BLOCKED and phase stays open |
| Real-data UAT (TRAINED-ON-REAL + post-09-02 inference + Qwen + real index) | RPT-01/03 R | Human-gated runtime state | Build one real `rep_` via `report_pdf` job; record REAL-VERIFIED row in `report_render.json` or BLOCKED with prerequisite |
| Keyboard-only pass recorded in `15-UAT.md` | UI-04 | Human motor/AT judgement | Tab/Esc through insight → drawer → chat → report; log pass/fail |

*All other phase behaviors have automated verification.*

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 300s (600 s Playwright-gated)
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
