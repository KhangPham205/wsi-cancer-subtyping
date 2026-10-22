# Phase 15: AI Insight, follow-up Q&A & PDF report UI - Research

**Researched:** 2026-10-22
**Domain:** React 18 + TypeScript assistant UI (cited-answer rendering, evidence drawer, polling chat) + torch-free WeasyPrint 70 PDF reporting pipeline
**Confidence:** MEDIUM

## Summary

Phase 15 is a frontend + PDF phase that delivers the paper's Figs. 8–9 honestly: a user-initiated "AI Insight — what typically happens next" with citation chips opening an evidence drawer, a follow-up Q&A chat with safety badges and 1 s polling, and a bilingual "AI Screening Support Report" PDF rendered by WeasyPrint 70 in a torch-free `report_pdf` worker job. All strings shared between web and PDF come from backend YAML text sets; the UI never renders HTML (`dangerouslySetInnerHTML` is banned by test) and never composes attribution or confidence strings itself.

The single biggest planning risk is that **Phase 14 is being planned in parallel and none of its code exists yet** — this session verified `src/ai/wsi_ai/workers/pipeline_gate.py` absent, `src/ai/wsi_ai/reporting/` absent, `src/frontend/src/features/assistant/` absent, and the backend `assistant.py` route serving only Phase 10's `GET /assistant/safety-texts`. Every Phase 14 seam (routes, `AssistantStore` MIGRATIONS, `FileAnswerCache.read_answer`, `TEXT_SETS`, `types.ts`/`assistantApi.ts`/`AssistantStatusPanel`, the R-47 gate helper, status contract) must therefore be treated as an **assumption flagged for 15-01 Task 0 reconciliation**, exactly as 15-CONTEXT D-01 prescribes. The second risk is the WeasyPrint 70 fetcher/`write_pdf`/`string-set attr()` API surface, which 15-CONTEXT marks UNVERIFIED and gates behind a C1 probe task — the local SPK-05 evidence (`weasyprint_vi.json`, REAL-VERIFIED) confirms the `URLFetcher(allowed_protocols=['data'])` shape on 70.0 but the margin-box `attr()` path still needs probing on install.

**Primary recommendation:** Implement in the locked 15-01 → 15-02 → 15-03 order; start 15-01's Task 0 seam audit against 14-0x-SUMMARY files (not against 14-CONTEXT prose); keep every Phase 14 name behind the two adapter files (`types.ts`/`assistantApi.ts` frontend, `report_service.py` backend); run all synthetic work (15-01, 15-02, 15-03 tasks A–G/I/J) without waiting for 09-02; gate only 15-03 task H and every REAL-VERIFIED row on the R-47 prerequisites.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

The locked decisions are D-01 through D-71 of `15-CONTEXT.md` (gathered 2026-09-28, reconciled 2026-09-29), verbatim source of truth. They are not duplicated here in full; the planner reads `15-CONTEXT.md` §§A–Q directly. Load-bearing locks the plans must not renegotiate:

- **D-01 Seam rule.** Every route/field consumed from Phases 6/7/10/13/14 is declared once in `features/assistant/types.ts` + `services/assistantApi.ts` (frontend) and `services/report_service.py` (backend); Task 0 of 15-01 records real names in `15-01-SUMMARY.md`; a mismatch is fixed only in the adapters. (Names UNVERIFIED until the 06/07/10/13/14 SUMMARYs exist.)
- **D-03 `answer/1.0` whitelist.** `parseAnswer(json)` drops unknown fields (`raw_output_text`, `matched_excerpt` never reach components), maps non-`https:` URLs to `null`, throws `ApiError("…", "invalid_answer", 0)` on unknown segment/block/variant; `contractKeys.test.ts` pins the whitelist to Phase 13's `answer_contract.schema.json`.
- **D-05 Bounded completions only** (a–i): `report_ui.v1` TEXT_SET append, `e2e_mixed` fake scenario, `REPORT_ID_PATTERN` + migration 2 + report DAO, `AssistantStatusPanel` optional `status` prop, `KNOWN_ERROR_CODES` additions, seeder `--only` + harness extension, and the R-47 call contract — **Phase 15 calls `require_current_pipeline`, never compares `pipeline_version` itself** (`grep INFERENCE_PIPELINE_VERSION` over `report_service.py` + `reporting/` must give 0 hits).
- **D-12/D-15 XSS ban.** Text segments render as React text nodes (NFC); no `dangerouslySetInnerHTML`/`innerHTML`/markdown renderer; `noUnsafeHtml.test.ts` scans `src/**/*.{ts,tsx}`.
- **D-19 User-initiated insight (Q-H).** No POST on mount; "Generate AI Insight" POSTs once; no "regenerate" (deterministic identity); generation never shows a percentage.
- **D-28 Badge precedence:** crisis > emergency (beats "Out of scope") > out_of_scope > safety_edited > standard_response, plus synthetic; labels/descriptions are backend `badges.*` texts.
- **D-31 Availability matrix.** 13 ranked reasons; `inference_pipeline_stale` (reason 5) disables insight + report only, Q&A router-terminal answers stay; reasons 6–13 disable Ask too (deliberate UX choice, revisitable).
- **D-34 `report_ui.v1` text set** (`report_ui.v1.en/yaml` + `.vi.yaml`, `report_ui.v1`, VI `review_status: unverified`); never duplicates Phase 13/14 keys; acknowledgement/citation are Phase 6 constants, not texts.
- **D-36 One confidence contract (R-44/XR-11).** PDF `format_percent` is a pure delegate to Phase 7 `format_confidence_percent`; no second rounding implementation; one shared `confidence_format_cases.json`; web uses Phase 10 `formatPercent`.
- **D-38–D-44 Snapshot/identity/persistence.** `report-snapshot/1.0` (frozen, `extra="forbid"`, no timestamps/paths/raw output); `rep_` from `content_sha256`; global renumber via `references.renumber_citations`; `ReportService.create_report` order (freshness → R-47 gate → synthetic → registry → selection → snapshot → dedup); `reports` table is migration 2 (Phase 14 creates none); files under `data/processed/<slide_id>/reports/<report_id>/` (`report.json` API, `report.pdf` + `render.json` worker, `os.replace` publishing).
- **D-45–D-51 Renderer.** `wsi_ai.reporting` package split (API-safe vs worker-only modules); `ReportRenderer` protocol with only `WeasyPrintRenderer` built; Jinja2 `autoescape=True` + `StrictUndefined`; `data:`-only fetcher; vendored sha256-pinned Noto (`fonts.verify_fonts`, no system fallback); assets via Phase 10 heatmap + manifest `read_patch`, JPEG q85, `data:` URLs.
- **D-52–D-55 `report_pdf` job.** `dedup_key = report_id`, cpu lane, priority 10; 5 stages; snapshot re-hash + R-47 re-check before publishing; `report_renderer_unavailable`/`report_font_integrity`/`report_asset_refused`/`report_render_failed`/`report_snapshot_invalid` error codes; torch-free asserted via worker log line.
- **D-56–D-60 Report API + UI.** 5 routes, `extra="forbid"` schemas, `WsiError` subclasses appended after `errors.py:131`, `attachment` filename from validated ID only, `WSI_REPORT_*` settings (user edits `.env.example`), `ReportPanel` with per-turn checkboxes defaulting all on.
- **D-61–D-63 PDF checks.** `pdf_checks.py` (`pdftotext`/`pdffonts`/`pdfinfo`), VI probe string, Noto-subsets-only, `wsi_ai.privacy` leak scan, per-page footer + conditional watermark, web↔PDF parity via shared `render_order_cases.json`, benchmark `report_render.json` with R-43 role labels (no internal IDs).
- **D-64–D-66 E2E/a11y.** Four isolated backends (A clean, B seeded, C llm-offline, D index-missing); pipeline-stale UI state fault-injected via `page.route`; `axe-core@4.13.0` + `@axe-core/playwright@4.13.0`; vitest axe (contrast rule off) + Playwright scoped scans, zero violations; full-page scan logged, not gating.
- **D-67–D-70 VI review gate (Q-F).** Packet via `vite-node scripts/export-i18n.ts` + `build_vi_review_packet.py`; record `knowledge/reviews/language/vi_wording_v1.yaml`; hash test; UI-05 REAL-VERIFIED only with record + green test, else BLOCKED and phase stays open.
- **D-71 Security.** XSS-by-construction, `data:`-only fetcher, ID regex + containment, 500/30/30 limits, anchored schema-name walk + privacy scan over report bodies, questions stay local.

### Claude's Discretion

- CSS layout, spacing, badge styling and drawer animation within the tokens. Noto-covered glyphs only.
- Process orchestration inside `global.setup.ts`, as long as the four D-64 configurations exist and Phase 10's specs are unchanged by this phase.
- Whether Ask stays enabled for router-only questions while the LLM is down (default: disabled, D-31).
- Jinja macro split, internal DAO helpers, and whether the PDF includes the least-attended row (default: no).
- EN chrome wording. VI wording is subject to UI-05.

### Deferred Ideas (OUT OF SCOPE)

- Per-sentence-filtered SSE streaming → v2 (V2-04), gated on the Phase 17 EVR-03 / D-38 zero-leak result.
- Cancelling an insight or follow-up (no cancel API) → v2.
- A ReportLab renderer behind `ReportRenderer` → only if Pango becomes unavailable (v2). PDF/UA, PDF/A or signed PDFs → v2.
- Per-class contribution layers and the least-attended row in the PDF → optional, after Phase 9 `class_contribution` (the web already has them from Phase 10).
- Held-out test metrics in the model card and PDF → Phase 16 (picked up automatically through the model card).
- The provenance audit of stored web/PDF citations (C1–C5) and end-to-end report latency P4 → Phase 17.
- Browser upload, cross-dataset history, report sharing → v2 (DMU-01..03).
- A full About/licences page → Phase 18 docs polish (this phase has only the in-tab `AboutLicences`; the dataset acknowledgement on screen stays Phase 10's "About data").
- Turn-level delete (conversation-level only in v1) → later.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (from REQUIREMENTS.md) | Research Support |
|----|------------------------------------|------------------|
| UI-01 | Insight generation is user-initiated and cached; stage/token progress + provenance footer; `AnswerRenderer` outputs text nodes + cite chips only, no HTML/markdown; XSS-tested (I,S) | §Architecture Patterns P1/P3/P5; `parseAnswer` whitelist + `noUnsafeHtml` gate; `usePoll`/`useInsight` hooks; Phase 13 `AnswerContract` verified in-repo |
| UI-02 | Evidence drawer: source-language snippet with `lang`, citation, section, licence badge, credit line, retrieval signals, KG path; attribution rules (NCI VI-only, CDC no-endorsement, NHS as-at); Esc returns focus (I,S) | §P2 drawer pattern; `ContractEvidenceItem` fields verified; `fetchSafetyTexts`/`useSafetyTexts` seam verified |
| UI-03 | Follow-up chat: polling, suggested questions (paper's two first), 500-char NFC limit, stateless notice, repaired/fallback/refused/emergency badges, disabled matrix, per-(inference,language) history + delete (I,S) | §P3/P5; `OUTCOME_DETAILS` + badge precedence verified; `suggested_questions.v1.yaml` order verified |
| UI-04 | Playwright E2E on fake provider + fixture retriever + seeded synthetic result; axe WCAG 2.1 AA zero violations (I,S) | §Validation Architecture; 4-backend harness design; axe-core versions verified on npm registry |
| UI-05 | Native VI medical reviewer signs off `vi.ts`, safety texts, glossary, fixed blocks; UNVERIFIED markers until then (R) | §P6 review pipeline; `VI_REVIEW` hard-coded UNVERIFIED verified; human checkpoint Q-F blocking |
| RPT-01 | "AI Screening Support Report" via WeasyPrint 70 + Jinja2 autoescape + locked fetcher in torch-free `report_pdf` cpu-lane job; vendored sha256 Noto; ordered sections + footer on every page (I,S,R) | §Standard Stack + §P4; SPK-05 REAL-VERIFIED evidence; Jinja2 autoescape per official docs |
| RPT-02 | Report endpoints (202 + job / 200 dedup, get, pdf, list, delete) with deterministic `rep_` ID + atomic files; UI history + download (I,S) | §P4; `WsiError`/`atomic_publish_dir` patterns verified |
| RPT-03 | PDF tests: `pdftotext` banner/closing/`report_id`/acknowledgement/VI probe, `pdffonts` embedded Noto subsets only, no absolute paths, synthetic watermark iff synthetic, web↔PDF parity, render time measured (I,S,R) | §P4; poppler 24.02 + fonts present verified on host; `wsi_ai.privacy` scanner verified |
</phase_requirements>

## Project Constraints (from AGENTS.md)

- FastAPI process must not import torch (tested); Phase 15 extends the guard to `wsi_ai.retrieval`, `weasyprint`, `transformers`, `sentence_transformers` (via Phase 14's `FORBIDDEN_MODULES` + `test_api_import_guard_report_endpoints`).
- Heavy AI work runs only in worker processes owning their OpenSlide handles and CUDA context; max 1 concurrent per lane.
- IDs, never paths, in APIs; `download_url` is an API path, never a filesystem path.
- MPP/magnification from metadata only; one implementation lives in `wsi_ai` (backend orchestrates, `experiments/` imports).
- Phase 2 manifests read/written only via `patch_manifest.py` (`atomic_publish_dir`, `patch_record`/`load_patch_manifest`); feature caches keyed by slide version + manifest fingerprint + encoder weights + preprocessing, row i == manifest row i.
- `INFERENCE_PIPELINE_VERSION` bumped exactly once to `"1.1.0"` [VERIFIED: src/ai/wsi_ai/inference/results.py:31]; Phase 15 never compares versions itself (0-hit grep gate).
- Every surface showing an attention map carries "association, not localisation" from backend safety texts; never describes a region as tumour; no confidence band unless the card defines thresholds; scope statement comes from safety texts, not the card.
- UI strings via typed `en.ts`/`vi.ts` (EN byte-identical on migration); probabilities via `formatPercent` pinned to `confidence_format_cases.json`; VI UNVERIFIED until medical-translator review (Phase 15 UI-05).
- TCGA barcodes/UUIDs/file names only under `data/raw/tcga_nsclc/**` and in memory; public payloads via `wsi_ai.privacy`; acknowledgement/citation only from `wsi_ai.datasets.tcga_nsclc` constants, never retyped.
- Paths from `WSI_*` (absolute only) or repo root; never CWD-relative. Knowledge/retrieval never run at app start or request time; FastAPI never imports `wsi_ai.retrieval` (tested).
- Every GPU consumer holds the lease; never a silent CPU fallback; match scripts on `error_code: "gpu_busy"`, never the exit number.
- Test commands: backend `pytest` (327 passed/21 skipped on this host), `src/ai` pytest alone (4556/29 + 1 pre-existing timm failure), experiments pytest, frontend `vitest run` + `tsc --noEmit` + `vite build` (342 passed), Playwright after build (20 passed).
- Do not commit (orchestrator commits); do not install/download anything; run commands in the foreground.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Answer rendering + citation chips + evidence drawer + chat UI | Browser / Client | — | Pure presentation over the `answer/1.0` contract; no business logic, no HTML parsing |
| Insight/follow-up/report polling (1 s), disabled-state matrix | Browser / Client | API / Backend (state source) | Client polls; server owns job/row truth via `AssistantStore` + `JobService` |
| Answer parsing/validation (`parseAnswer` whitelist) | Browser / Client | — | Defence-in-depth at the trust boundary; server already validates via `AnswerContract` |
| Report snapshot build, selection validation, R-47 gate call, dedup | API / Backend | — | Trusted persistence path; owns `ReportService` + `assistant.sqlite3` migration 2 |
| PDF rendering (WeasyPrint) + asset rasterisation (heatmap, tiles) | Worker (cpu lane) | — | Heavy, Pango/native work off the API process; torch-free |
| Grounded generation + safety engine | Worker (gpu lane, Phase 13/14) | — | Phase 15 consumes answers only; never calls LLM/retrieval |
| Text ownership (safety/framing/shared strings) | API / Backend (YAML sets) | — | Single source for web + PDF; frontend holds chrome-only keys |
| VI review record + packet tooling | experiments/ + `knowledge/reviews/` | — | Human-gated curation workflow, not request-time code |

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `weasyprint` | `>=70,<71` (PyPI latest 70.0 [VERIFIED: `pip index versions weasyprint`]) | PDF renderer in `report_pdf` worker | Locked by R-20 + SPK-05 REAL-VERIFIED evidence (`weasyprint_vi.json`: 70.0, Pango 1.52.1, `URLFetcher(allowed_protocols=['data'])`, embedded Noto subsets only, 1p 265 ms / 5p 239 ms, torch-free child) [VERIFIED: experiments/benchmarks/weasyprint_vi.json:8-24,39-56] |
| `jinja2` | `>=3.1` (installed 3.1.6 [VERIFIED: venv import]) | Report HTML templating with `autoescape=True` + `StrictUndefined` | `Environment(loader=FileSystemLoader, autoescape=True, undefined=StrictUndefined)` is the documented secure default [CITED: https://jinja.palletsprojects.com/en/stable/api/#autoescaping] |
| `react` + `react-dom` | `^18.3.1` [VERIFIED: src/frontend/package.json:16-20] | Assistant UI components | Existing stack; `<StrictMode>` on [VERIFIED: src/frontend/src/main.tsx]; hooks must be StrictMode-safe (`usePoll` no overlapping requests) |
| `vite` + `vitest` | `^5.3.3` / `^2.0.3` [VERIFIED: src/frontend/package.json:21-33] | Build + unit tests (jsdom, `tests/browser/**` excluded [VERIFIED: src/frontend/vite.config.ts:34-40]) | Existing harness; `vite-node` binary present via vitest dep (used by `export-i18n.ts`) [ASSUMED — verify `node_modules/.bin/vite-node` at plan time] |
| `@playwright/test` | `^1.63.0` [VERIFIED: src/frontend/package.json:22] | E2E (Chromium, `workers: 1`) | Existing two-project harness (`clean`/`seeded` [VERIFIED: src/frontend/playwright.config.ts:21-32]) extended to four backends |
| `axe-core` + `@axe-core/playwright` | `4.13.0` pinned by CONTEXT (npm latest is 4.14.0 [VERIFIED: `npm view axe-core/@axe-core/playwright version`]) | WCAG 2.1 AA gates (vitest + Playwright) | De-facto standard; MPL-2.0 dev-only; version drift 4.13.0→4.14.0 is a planner decision (re-pin or accept 4.14.0) |
| `pydantic` (+ `pydantic-settings`) | v2 (`2.14.0` in venv [VERIFIED: venv import]) | `ReportSnapshot`, report schemas (`extra="forbid"`), settings | Existing backend stack; snapshot/contract validation |
| `poppler-utils` | 24.02.0 [VERIFIED: `pdftotext -v`/`pdffonts`/`pdfinfo` on host] | `pdf_checks.py` verification backend | Present on host; tests skip with reason if absent |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `Pillow` | `>=10.0` (backend dep [VERIFIED: src/backend/pyproject.toml:13-24]) | JPEG q85 overview/tiles, `data:` base64 assets, `compose_overview` blending | `assets.py` rasterisation; `render_rgba` → `compose_overview(thumbnail, level0_size, grid, rgba, alpha=0.5, watermark=…)` [CITED: src/ai/wsi_ai/visualization/heatmap.py `compose_overview` signature] |
| `openslide-python` | `>=1.3.1` | Worker-side slide reads with own handle (ADR-13) | `assets.py` only; API never opens slides in this path |
| `h5py` | `>=3.10` | `attention.h5` summary stats for the snapshot (`top10_mass`) | Snapshot build reads precomputed summary, never recomputes attention |
| `Noto Sans` TTFs (vendored) | system `fonts-noto-core 20201225-2` [VERIFIED: `dpkg -l`, this host] | Embedded PDF fonts (Regular/Bold/Italic/BoldItalic + Mono) | Vendor 5 TTFs + `OFL.txt` + `fonts.sha256`; `verify_fonts()` fail-closed, no system fallback |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| WeasyPrint 70 | ReportLab | Only via the `ReportRenderer` protocol if Pango becomes unavailable (deferred to v2); no second implementation in this phase |
| 1 s polling | SSE streaming | Rejected: raw token streaming bypasses post-generation filters (R-01); SSE is v2 (V2-04) gated on EVR-03 zero-leak |
| `page.route` fault-injection (pipeline-stale E2E) | Seeding a TRAINED-ON-REAL model in E2E | Forbidden: would make synthetic output look real (10 D-36); pytest covers the real backend path |
| New percent formatter | — | Forbidden by R-44: PDF delegates to `format_confidence_percent`, web uses `formatPercent`; verified identical over fixture + 50k samples |

**Installation (all human-gated checkpoints, never executed by the agent):**
```bash
cd src/backend && .venv/bin/pip install -e "../ai[report]"   # weasyprint>=70,<71 + jinja2>=3.1
cd src/frontend && npm install -D axe-core@4.13.0 @axe-core/playwright@4.13.0
```

## Package Legitimacy Audit

> Ran `gsd_run query package-legitimacy check` for all four packages this session. The seam returned `SUS` for every package on thin signals (`unknown-downloads` for PyPI, `too-new` for npm) despite all four being long-established, officially-documented projects. Per protocol they are kept and flagged — the planner must add a `checkpoint:human-verify` before each install.

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| `weasyprint` | PyPI (70.0 exists [VERIFIED: pip index]) | 14+ yrs (v70 published 2026-09-08 per seam) | unknown (seam) | https://weasyprint.org/ | SUS (`unknown-downloads`) | Flagged — planner adds checkpoint:human-verify; mitigated by SPK-05 REAL-VERIFIED local evidence + ADR-31 |
| `jinja2` | PyPI (3.1.6 installed [VERIFIED: venv]) | 17+ yrs | unknown (seam) | https://github.com/pallets/jinja/ | SUS (`unknown-downloads`) | Flagged — planner adds checkpoint:human-verify; mitigated by official-docs CITED autoescape API |
| `axe-core` | npm (4.14.0 latest [VERIFIED: npm view]) | 10+ yrs | ~49M/wk (seam) | https://github.com/dequelabs/axe-core.git | SUS (`too-new`: 4.14.0 published 2026-10-05) | Flagged — planner adds checkpoint:human-verify; CONTEXT pins 4.13.0, drift to resolve |
| `@axe-core/playwright` | npm (4.14.0 latest [VERIFIED: npm view]) | 5+ yrs | ~9.4M/wk (seam) | axe-core-npm monorepo | SUS (`too-new`: published 2026-10-15) | Flagged — planner adds checkpoint:human-verify; same pin decision |

**Packages removed due to [SLOP] verdict:** none.
**Packages flagged as suspicious [SUS]:** `weasyprint`, `jinja2`, `axe-core`, `@axe-core/playwright` (all kept with human-verify checkpoints; no `postinstall` scripts reported on any of them).
**Version drift note:** CONTEXT D-66 pins axe 4.13.0 but npm latest is 4.14.0 (both packages). Planner must decide: pin `4.13.0` exact, or accept `4.14.0` and amend D-66. Either is a one-line plan edit, not a research gap.

## Architecture Patterns

### System Architecture Diagram

```
Screening tab ──assistantSlot──▶ AssistantSection (inferenceId, slideId, screening, modelAvailable)
        │ owns one useAssistantStatus (5 s poll) ──▶ AssistantStatusPanel (status prop, no own poll)
        ├─▶ InsightPanel ──POST /inference/{id}/insight──▶ 200 answer │ 202 poll GET /insights/{id}
        │        │ blocks render via AnswerRenderer (text nodes + CitationChip [n])
        │        └─▶ chip click ──▶ EvidenceDrawerContext ──▶ EvidenceDrawer (aside, non-modal)
        │                                │ lazy GET /evidence/{index_id}/chunks/{chunk_id}?lang=
        ├─▶ QAChat ──POST /inference/{id}/followups──▶ 200 terminal │ 202 + urgent_notice, poll GET /qa/{qa_id}
        │        │ SuggestedQuestions (API order, next_steps + tests first) + QuestionInput (NFC count)
        │        └─▶ turns via AnswerRenderer + OutcomeBadge + rule <details>
        └─▶ ReportPanel ──POST /inference/{id}/reports──▶ 202 poll GET /reports/{id} ──▶ <a download>
                                    │
Backend: ReportService ──▶ require_fresh_inference ──▶ require_current_pipeline (Phase 14, R-47)
             ──▶ snapshot ──▶ rep_ ──▶ reports row (queued) ──▶ jobs.submit("report_pdf", cpu, prio 10)
                                    │
Worker: run_report_pdf_job ──▶ re-hash + R-47 re-check ──▶ assets (heatmap/tiles) ──▶ WeasyPrint render
             ──▶ verify ──▶ publish (os.replace) ──▶ complete_report
```

File-to-implementation mapping: frontend `src/frontend/src/features/assistant/` (new) mounted in Phase 10's `ScreeningTab` slot; backend `src/backend/app/{api/routes/reports.py, services/report_service.py, schemas/reports.py}`; worker `src/ai/wsi_ai/reporting/` (API-safe: snapshot/references/formatting/text_parity/pdf_checks/paths; worker-only: fonts/fetcher/assets/renderer/render_weasy/job).

### Recommended Project Structure

```
src/frontend/src/features/assistant/   # ids, parseAnswer, answerModel, availability, texts (pure)
                                       # usePoll, useAssistantStatus, useInsight, useConversation (hooks)
                                       # AnswerRenderer, CitationChip, SourcesList, OutcomeBadge,
                                       # EvidenceDrawer(+Context), InsightPanel, QAChat, QuestionInput,
                                       # SuggestedQuestions, ReportPanel, AboutLicences, AssistantSection (.tsx)
                                       # __fixtures__/answers/*.json + one *.test.ts(x) per module
src/ai/wsi_ai/reporting/               # snapshot, references, formatting, text_parity, pdf_checks, paths
                                       # fonts, fetcher, assets, renderer, render_weasy, job (+ templates/, fonts/)
src/backend/app/{api/routes/reports.py, services/report_service.py, schemas/reports.py}
experiments/{benchmarks/benchmark_report_render.py, i18n/{vi_review_scope.yaml, build_vi_review_packet.py}}
```

### Pattern 1: Whitelist answer parsing at the trust boundary
**What:** `assistantApi.ts` passes every answer through `parseAnswer(json): Answer` — a hand-written whitelist copy that drops `raw_output_text`/`matched_excerpt`, nulls non-`https:` URLs, and throws `ApiError("…", "invalid_answer", 0)` on unknown segment kind/block type/variant. Backend mirrors with `AnswerContract.model_validate` (`extra="forbid"`).
**When to use:** Every answer consumed by any component or the PDF path.
**Example:** existing seam — `ApiError(message, code, status)` [VERIFIED: src/frontend/src/services/api.ts:53-62]; `jsonOrThrow` parses `{error:{code,detail}}` [VERIFIED: src/frontend/src/services/api.ts:37-51]; `postJson` is module-private today [VERIFIED: src/frontend/src/services/api.ts:460-466] so 15-01 exports it iff 14-03 did not (D-08).

### Pattern 2: Non-modal evidence drawer with focus return
**What:** `<aside aria-labelledby="evidence-drawer-title" data-testid="evidence-drawer">`, lists all items of the invoking answer, scrolls to item n (`evidence-item-{n}`), focus to heading (`tabIndex=-1`) on open, Esc/close returns focus to the invoking chip; retargets when another chip opens. Snippet as `<blockquote lang={item.language}>` verbatim; attribution strings printed verbatim, never composed.
**When to use:** Every `[n]` chip interaction (drawer provider wraps `.app__body`; drawer renders inside `<main class="app__main">` which is `position: relative`).
**Example:** `ScreeningTab` already renders its slot as `<div className="screening-assistant-slot" data-testid="screening-assistant-slot">` after ModelCard [VERIFIED: src/frontend/src/features/screening/ScreeningTab.tsx:109-113].

### Pattern 3: Job + 1 s polling, never overlapping, never in effects
**What:** `usePoll(fn, {active, intervalMs = 1000})` matching `AnalysisPanel` (`POLL_MS = 1000`, poll effect; POSTs only in click handlers, never in effects; StrictMode-safe). Generation shows stage labels + tokens, never a percentage (do not reuse `JobProgress`).
**When to use:** `useInsight`, `useConversation`, `ReportPanel` (report stages), `useAssistantStatus` (5 s while visible).

### Pattern 4: Content-addressed snapshot → cpu-lane render → atomic publish
**What:** `canonical_json` (`sort_keys, ensure_ascii=False, separators=(",",":")`, NFC) → `content_sha256` → `report_id = "rep_" + sha256(b"report/1.0|" + content).hexdigest()[:16]`; `report.json` by API via `atomic_publish_dir`; `report.pdf` + `render.json` by worker via `os.replace`; row update last. Reconciliation on GET (crashed/missing job → `failed`; `queued` + NULL `job_id` younger than 60 s left alone).
**When to use:** Always; mirrors the existing `patch_manifest.atomic_publish_dir` + `JobStore.latest(dedup_key)` reconciliation idiom.

### Pattern 5: Single-source backend texts, chrome-only frontend catalogue
**What:** Shared/safety/framing strings are backend YAML (`report_ui.v1` + Phase 13 sets) read via `useSafetyTexts(lang)` + `bt(texts, key, vars)` single-pass `{name}` substitution; UI-only chrome (~70 `assistant.*`/`evidence.*`/`qa.*`/`report.ui.*` keys) lives in `en.ts`/`vi.ts` with `tsc` key parity. Licence labels come from the contract; acknowledgement/citation only from Phase 6 constants.
**When to use:** Every string decision; the `attribution.citation` verbatim rule gives Phase 17 C4 by construction.

### Pattern 6: Hash-bound VI review flip
**What:** Packet (`export-i18n.ts` + `build_vi_review_packet.py` → `packet.md`/`packet.csv`) → reviewer returns CSV → apply → write `vi_wording_v1.yaml` (`packet_sha256`, `scope[{path, sha256_after}]`, counts) → scoped YAMLs flip to `reviewed`, versions bump (new `ins_`/`ans_` IDs intended) → `VI_REVIEW` derived from record. `test_vi_review_record.py` enforces present→hashes-match / absent→all-unverified.
**When to use:** UI-05; packet sent as soon as 15-02 merges (human turnaround is the long pole). Current state is hard-coded `VI_REVIEW = {status: "UNVERIFIED", …}` [VERIFIED: src/frontend/src/i18n/review.ts:14-19].

### Anti-Patterns to Avoid
- **Rendering model text as HTML/markdown** — XSS + safety-filter bypass; text nodes + chips only, enforced by `noUnsafeHtml.test.ts`.
- **Composing attribution/citation/confidence strings in UI or template code** — breaks C4/C5 audits; print contract/YAML/constant values verbatim.
- **Comparing `pipeline_version` in Phase 15 code** — exactly one implementation (Phase 14 `pipeline_gate`); 0-hit grep gate.
- **Second rounding implementation or second fixture file** — `formatting.py` delegates; no `decimal`/`round`/format-spec; no `reporting/format_cases.json`.
- **Seeding TRAINED-ON-REAL models in E2E** — makes synthetic output look real; fault-inject 409s via `page.route` instead.
- **Writing into repo `data/` from E2E** — every backend isolates every `WSI_*` dir; `data/reviews/` is currently NOT git-ignored (verified via `git check-ignore` per CONTEXT) so the packet path needs the Phase 4 HYG-01 rule or a tmp location.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| HTML sanitisation of model text | Sanitiser + `dangerouslySetInnerHTML` | Text nodes + chips; Jinja2 `autoescape=True` + `StrictUndefined` in PDF | Rule engine already removes markup; allowlist rendering removes the whole class |
| Citation/attribution formatting | Template string composition | Verbatim `attribution.*` / `licence.label` / Phase 6 constants | Legal wording (NCI notice, CDC no-endorsement, NHS as-at) must be byte-exact |
| Percent formatting | `toFixed`/`:.1f`/bare `Intl` | Phase 7 `format_confidence_percent` (PDF) + `formatPercent` (web) + shared fixture | ICU traps (0.6785→67.9%, 0.8755→87.6%) proven; C5 parity depends on it |
| ID validation | Ad-hoc regexes | `ID_PATTERNS` (`^prefix_[0-9a-f]{16}$`, R-17) + `ApiError invalid_id` before fetch | Pattern exists: `INFERENCE_ID_RE`/`guardInferenceId` [VERIFIED: src/frontend/src/services/api.ts:515-523]; `INFERENCE_ID_PATTERN` [VERIFIED: src/ai/wsi_ai/inference/results.py:30] |
| Atomic publishing | Direct writes | `atomic_publish_dir` / tmp + `os.replace` | Crash-safety (kill-mid-publish leaves only `.tmp-*`) proven in Phases 11/12 |
| Leak scanning | Custom regexes | `wsi_ai.privacy.scan_public_payload` (+ `PATH_LIKE`/`TCGA_BARCODE`/`GDC_UUID`/`INTERNAL_ID` [VERIFIED: src/ai/wsi_ai/privacy.py:149-165,240-245]) with `forbid_internal_ids` for PDFs | Fail-closed walker; anchored patterns avoid URL/stream false positives |
| a11y auditing | Manual checklist as gate | `axe-core` (vitest) + `@axe-core/playwright` scoped to `assistant-section`/drawer/chat/history | Zero-violation gates; full-page scan logged, not gating (pre-existing `AnalysisPanel` findings) |
| Vietnamese translation | Machine translation in UI | Reviewed YAML only; every VI string UNVERIFIED until UI-05 sign-off | `UnverifiedMark` + `LanguageReviewNotice` mechanism exists [VERIFIED: i18n/index.ts exports] |

**Key insight:** Every deceptively-simple problem in this phase (XSS, legal attribution, number formatting, IDs, atomicity, leaks, a11y) already has a tested owner module; Phase 15's job is wiring + whitelists + gates, not new algorithms.

## Common Pitfalls

### Pitfall 1: Planning against 14-CONTEXT prose instead of 14-0x-SUMMARY names
**What goes wrong:** Route/field/symbol names differ; adapters target the wrong seam; `contractKeys` and fixture-validation tests fail late.
**Why it happens:** Phase 14 is planned in parallel; its CONTEXT names are explicitly UNVERIFIED until Task 0.
**How to avoid:** 15-01 Task 0 reads the 14-0x-SUMMARY files and records real names; adapters-only fix rule (D-01). Plans must carry the assumption list (§Open Questions Q1).
**Warning signs:** Any plan text citing a Phase 14 symbol without "per 14-0x-SUMMARY".

### Pitfall 2: WeasyPrint 70 API drift (fetcher / write_pdf / string-set attr())
**What goes wrong:** `data:`-only lockdown or two-line footer silently ineffective.
**Why it happens:** v70 signatures UNVERIFIED in CONTEXT; upstream docs fetch failed this session.
**How to avoid:** Task C1 probes installed 70.x first (throwaway script; reads `fetcher_api` from `weasyprint_vi.json`); refusal tests are the contract; documented `content()`-from-visible-header fallback for the footer.
**Warning signs:** Template/CSS work starting before the C1 probe commit.

### Pitfall 3: pdftotext/parity false failures
**What goes wrong:** Line wraps, footers, watermark, soft hyphens (U+00AD), ligatures break containment/parity checks.
**Why it happens:** PDF text extraction is layout-dependent.
**How to avoid:** Per-page extraction minus both footer lines and watermark; horizontal (never rotated) watermark; `hyphens: manual` + `font-variant-ligatures: none`; NFC + whitespace-normalised containment; strip `[(?:\d+(?:,\s*\d+)*|M)]` markers before parity.
**Warning signs:** A failing check on text that is visibly present in the PDF.

### Pitfall 4: web↔PDF confidence divergence
**What goes wrong:** Phase 17 C5 fails; same probability prints differently across insight/Screening/PDF.
**Why it happens:** Bare ICU rounding + a second Python implementation.
**How to avoid:** R-44 delegate rule + shared fixture asserted by pytest AND vitest; AST test on `formatting.py`; never add `reporting/format_cases.json`.
**Warning signs:** Any `%`/`:.Nf`/`round(`/`quantize` in `reporting/`.

### Pitfall 5: Glyph fallback to system fonts
**What goes wrong:** `pdffonts` shows DejaVu; RPT-03 fails.
**Why it happens:** A character (emoji, CJK, special glyph) outside vendored Noto; badge/arrow glyphs in CSS.
**How to avoid:** Vendored families only; Noto-covered glyphs only; `verify_fonts()` fail-closed; glyph-safe texts (VI probe string chosen from Noto coverage).
**Warning signs:** Any non-ASCII literal added to templates/CSS/texts without a coverage check.

### Pitfall 6: Four-backend E2E resource exhaustion
**What goes wrong:** Flaky/OOM Playwright runs (≈4–5 GiB free).
**Why it happens:** 4 uvicorn + 4 preview + Chromium on a 16 GB laptop alongside a resident Qwen.
**How to avoid:** Fake provider everywhere; C/D seed `--only sample`; lanes max 1; `workers: 1`; 120 s spec timeouts; RSS logging in setup; real-LLM UAT stays manual (`15-UAT.md`).
**Warning signs:** Timeouts only in full-suite runs, never in isolation.

### Pitfall 7: R-47 bypass via cache hit, old answer reuse, or pre-bump inference
**What goes wrong:** Persisted report/insight from superseded pipeline 1.0.0.
**Why it happens:** Gate placed after selection/lookup, or answers from another inference reused.
**How to avoid:** Gate before selection, snapshot, row lookup, and resubmission (D-41 steps 4–9); provenance binding (`provenance.inference_id == inference_id`); worker re-check; inference_id hashes pipeline version so binding extends the gate.
**Warning signs:** Any new code path that reads an answer/insight without passing through the gate.

## Code Examples

Verified patterns from in-repo sources (all Read this session):

### Whitelist error + ID guard (frontend seam to extend)
```typescript
// Source: src/frontend/src/services/api.ts:37-62,515-523 (Read 2026-10-22)
async function jsonOrThrow<T>(resp: Response): Promise<T> { /* reads body.error.{code,detail} */ }
export class ApiError extends Error {
  constructor(message: string, readonly code: string, readonly status: number) { super(message); }
}
export const INFERENCE_ID_RE = /^inf_[0-9a-f]{16}$/;
export function guardInferenceId(id: string): string {
  if (typeof id !== "string" || !INFERENCE_ID_RE.test(id)) {
    throw new ApiError("invalid_id", "invalid_id", 0);
  }
  return id;
}
```

### Confidence formatter pair (R-44, do not reimplement)
```python
# Source: src/ai/wsi_ai/inference/results.py:60-79 (Read 2026-10-22) — PDF delegates to this
def format_confidence_percent(value: float, lang: Literal["en", "vi"]) -> str:
    d = Decimal(value)  # exact binary, never Decimal(str(value))
    q = (d * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    ...
    return text.replace(".", ",") if lang == "vi" else text
```
```typescript
// Source: src/frontend/src/i18n/format.ts:30-39 (Read 2026-10-22) — web twin
export function formatPercent(v: number, lang: Lang, digits = 1): string {
  // ... RangeError unless finite in [0,1] ...
  return new Intl.NumberFormat(locale(lang), { style: "percent",
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(Number(v.toFixed(digits + 2)));  // exact-binary pre-quantise; Intl only localises
}
```

### Acknowledgement constants (R-39, never retype)
```python
# Source: src/ai/wsi_ai/datasets/tcga_nsclc.py:34-39 (Read 2026-10-22)
TCGA_ACKNOWLEDGEMENT = (
    "The results shown here are in whole or part based upon data generated by the "
    "TCGA Research Network: https://www.cancer.gov/tcga."
)
GDC_CITATION = "Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591."
```

### Answer contract shapes (Phase 13, consumed verbatim)
```python
# Source: src/ai/wsi_ai/generation/answer_contract.py (Read 2026-10-22)
ANSWER_SCHEMA_VERSION = "answer/1.0"
OUTCOME_DETAILS = {"generated": ("clean", "unanswerable"),
  "repaired": ("auto_fixed", "repaired", "redacted"),
  "fallback": ("validation_failed", "insufficient_evidence", "evidence_all_dropped", "render_invariant_failed"),
  "refused": ("router_template", "urgent_template", "crisis_template")}
# Segment: exactly one of {text}/{cite: [n]}/{cite_model: true}; Block: exactly one of segments/items
```

### Suggested-question order (paper's two first)
```yaml
# Source: src/ai/wsi_ai/generation/texts/suggested_questions.v1.yaml (Read 2026-10-22)
- {key: next_steps, en: "What should I do right now?"}
- {key: tests, en: "What tests or evaluations might the doctor recommend?"}
# then subtype_meaning, heatmap_meaning, reliability, specialist
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Phase 10 `safety_texts.v0` + `safety-texts/0` route | Merged `TEXT_SETS` (`safety_texts.v1` + `assistant_ui.v1` + `report_ui.v1`) via Phase 13 loader; route keeps `lang/texts/unverified_keys` | Phase 14 (D-32), extended by 15 D-34 | One loader, one response shape; Screening + assistant + PDF share frozen text |
| Bare `Intl` percent / `f"{x:.2f}"` | Exact-binary `format_confidence_percent` + `toFixed` pre-quantised `formatPercent`, shared fixture | 2026-09-29 R-44 | Cross-surface parity by construction; Phase 17 C5 auditable |
| `analysis_worker` if-chain dispatch | `job_kinds` registry (`report_pdf` cpu/10 registered in 14, runner in 15) | Phase 14 D-04/D-09 | `report_pdf` runs without touching the gpu lane |
| Two-backend E2E harness | Four-backend harness (+ llm-offline, + index-missing) | 15 D-64 | Offline/index-missing states tested without breaking Phase 10 specs |
| `INFERENCE_PIPELINE_VERSION = "1.0.0"` | `"1.1.0"` (single bump, 09-02) [VERIFIED: results.py:31] | Phase 9 | R-47 gate refuses pre-bump trained inferences with 409 |

**Deprecated/outdated:**
- `src/ai/tests/fixtures/reporting/format_cases.json` — must never be created (D-36); cases go to Phase 7's shared fixture.
- Paper wording ("Disease Diagnosis Report", "Detected Disease", "Treatment Plan") — forbidden by test (P9); titles are "AI Screening Support Report" / "AI Insight — what typically happens next" / "model-predicted subtype".
- `JobProgress` percent bar for generation — forbidden (D-20); stage + tokens only.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | All Phase 14 seam names (routes, `AssistantStore` methods/`MIGRATIONS`, `FileAnswerCache.read_answer`, `pipeline_gate.require_current_pipeline` + `pipeline_test_mode` helper, `TEXT_SETS`, `types.ts`/`assistantApi.ts`/`AssistantStatusPanel`, status contract `assistant-status/1` with `versions.inference_pipeline`, error codes) exist as 14-CONTEXT describes | Arch map, Patterns P1–P4 | HIGH — 15-01 Task 0 must reconcile against 14-0x-SUMMARYs; adapters absorb renames, but missing symbols (e.g. no `pipeline_test_mode` helper) force a Phase 14 follow-up plan |
| A2 | WeasyPrint 70 `HTML(string=…, base_url=None, url_fetcher=…)` / `write_pdf` signatures and `string-set: attr()` + `\A` margin-box behaviour work as D-48/D-50 assume | Pitfalls P2, Stack | MEDIUM — C1 probe task exists precisely for this; fallback documented |
| A3 | `node_modules/.bin/vite-node` present (undeclared vitest dep) for `export-i18n.ts` | Patterns P6 | LOW — check at 15-03 task I start; fallback is a plain `tsx`/node script |
| A4 | `INFERENCE_PIPELINE_VERSION` still `"1.1.0"` and 09-02 merged before 15-03 task H | Requirements RPT | MEDIUM — UAT records the 09-02 commit; pre-bump inferences correctly 409 (not a defect) |
| A5 | axe 4.13.0 vs installed 4.14.0 — planner picks one pin | Stack, Audit | LOW — one-line plan edit; behaviour delta negligible for scoped scans |
| A6 | `this host` shell `node` is v18.19.1 while CONTEXT measured Node 24.18/ICU 78.3 for the VI percent probe | Env | LOW — `formatPercent` twin logic is ICU-sensitive only via `Intl`; vitest re-verifies the trap rows in-phase |
| A7 | Digest-pinned Qwen + active real index available for R-level UAT (human-gated, Phase 13 13-09 + 11-04 runtime state) | Summary | MEDIUM — R rows record BLOCKED with missing prerequisite; I+S unaffected |

## Open Questions

1. **Phase 14 seam names (parallel planning).**
   - What we know: 14-CONTEXT D-01..D-39 specifies every symbol; repo today has only the Phase 10 safety-texts route.
   - What's unclear: final names/shapes until 14-01/14-02/14-03 SUMMARYs land.
   - Recommendation: 15-01 Task 0 does the audit; plans carry assumption A1 and adapter-only fix rule; never block synthetic work on it.

2. **WeasyPrint 70 API surface.**
   - What we know: SPK-05 proves `URLFetcher(allowed_protocols=['data'])` + render + torch-free on 70.0/Pango 1.52.1.
   - What's unclear: `write_pdf` kwargs and margin-box `attr()` support (upstream docs unreachable this session).
   - Recommendation: keep C1 probe as the first 15-03 task; refusal tests are the contract.

3. **Axe version pin (4.13.0 vs 4.14.0).**
   - What we know: both 4.14.0 latest on npm; CONTEXT pins 4.13.0.
   - What's unclear: whether to re-pin exact 4.13.0 or accept 4.14.0.
   - Recommendation: planner decides in 15-01/15-03; either way exact-pin in `package.json`.

4. **VI reviewer identity + turnaround (Q-F).**
   - What we know: blocking for UI-05 and phase closure; packet can be sent right after 15-02.
   - What's unclear: who, when, and attribution form (default role + initials).
   - Recommendation: human checkpoint at 15-03 task I start; phase stays open with markers until sign-off.

5. **Report-fallback installs without sudo/apt.**
   - What we know: WeasyPrint needs system Pango (present: 1.52.1) + pip package (user-approved); venv-local install suffices.
   - What's unclear: nothing blocking — but the install checkpoint must note no sudo is available/needed.
   - Recommendation: plan the checkpoint as `pip install -e "../ai[report]"` approval, explicitly no apt.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv (`src/backend/.venv`) | all Python work | ✓ | 3.12.3 | — |
| `jinja2` | report templates | ✓ (installed) | 3.1.6 | — |
| `weasyprint` | 15-03 C–E, G | ✗ (not in venv) | PyPI 70.0 | Human-approved `pip install -e "../ai[report]"`; no code fallback |
| Pango | WeasyPrint runtime | ✓ | 1.52.1 (`libpango-1.0-0`) | ReportLab protocol fallback is v2-deferred, not in-phase |
| `fonts-noto-core` (5 TTFs + Mono) | font vendoring | ✓ | 20201225-2, incl. `NotoSansMono-Regular.ttf` | none — fail-closed `verify_fonts` |
| `pdftotext`/`pdffonts`/`pdfinfo` | `pdf_checks.py` tests | ✓ | poppler 24.02.0 | tests skip with reason if missing |
| Node | frontend build/test | ✓ | v18.19.1 (CONTEXT measured 24.18 — see A6) | — |
| `axe-core` / `@axe-core/playwright` | axe gates | ✗ (not in `package.json`) | npm 4.14.0 latest; CONTEXT pins 4.13.0 | Human-approved `npm install -D`; no gate without it |
| Ollama + Qwen2.5-7B pin | R-level UAT only | partial (`~/.local/ollama` present, Qwen NOT pulled) | — | I+S needs none (FakeProvider); R rows BLOCKED until human pulls |
| Active real index `idx_8cf237528cb333ff` | R-level UAT only | runtime state (Phase 11) | 270 chunks | R rows BLOCKED if absent |
| Registered TRAINED-ON-REAL model + post-09-02 inference | R-level UAT only | gated on 09-02 + re-run | pipeline `1.1.0` | 409 `inference_pipeline_stale` is correct behaviour |

**Missing dependencies with no fallback:**
- `weasyprint` 70.x in the venv (blocks 15-03 C–E, G until the human-approved install).
- axe packages in `src/frontend` (blocks axe tests until the human-approved install).
- VI reviewer (blocks UI-05/R closure; I+S unaffected).

**Missing dependencies with fallback:** none — every other gap degrades to BLOCKED-with-reason rather than a workaround.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest (src/ai, src/backend, experiments) + vitest 2.0.3 + Playwright 1.63.0 (Chromium) |
| Config file | `src/ai/pyproject.toml` (`addopts "-m 'not ollama'"`), `src/backend/pyproject.toml` (`addopts "-ra -q"`), `src/frontend/vite.config.ts` (jsdom, excludes `tests/browser/**`), `src/frontend/playwright.config.ts` (`workers: 1`, `timeout: 45_000`) |
| Quick run command | `cd src/frontend && npx vitest run src/features/assistant` / `cd src/backend && .venv/bin/python -m pytest tests/test_reports_api.py -q` |
| Full suite command | `cd src/backend && .venv/bin/python -m pytest` + `cd src/ai && ../backend/.venv/bin/python -m pytest` (alone) + `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| UI-01 | Insight generate → stages → cited sentences; XSS literal; no POST on mount | vitest + Playwright | `npx vitest run src/features/assistant` + `npx playwright test --project=seeded assistant.spec.ts` | ❌ Wave 0 (15-01) |
| UI-02 | Drawer attribution/focus/`lang`/https-only/fixture badge | vitest + Playwright | same as above (`EvidenceDrawer.test.tsx`, drawer step) | ❌ Wave 0 (15-01) |
| UI-03 | Chat: suggestions/badges/limits/matrix/history/delete | vitest + Playwright | `npx vitest run src/features/assistant` (`QAChat.test.tsx`) | ❌ Wave 0 (15-02) |
| UI-04 | 4-project E2E green; axe zero violations | Playwright + vitest | `npx playwright test` (build first) | ❌ Wave 0 (15-03: specs + harness ext.) |
| UI-05 | Hash-bound VI record; markers flip | pytest | `pytest tests/test_vi_review_record.py` | ❌ Wave 0 (15-03) |
| RPT-01 | Ordered sections, ack appendix+footer, fonts, title, watermark iff synthetic | pytest (`requires_weasyprint`, `requires_poppler`) | `pytest tests/test_reporting_render.py` | ❌ Wave 0 (15-03) |
| RPT-02 | 202/200 dedup, pdf headers, list/delete, 404/409/422, cpu lane, privacy scan | pytest | `pytest tests/test_reports_api.py` | ❌ Wave 0 (15-03) |
| RPT-03 | D-61 `pdf_checks` on fixture + E2E + real PDFs; parity; benchmark | pytest + CLI | `pytest tests/test_reporting_*.py` + `python -m wsi_ai.reporting.pdf_checks check` | ❌ Wave 0 (15-03) |

### Sampling Rate
- **Per task commit:** quick run command for the touched area (`vitest run src/features/assistant`, targeted pytest file).
- **Per wave merge:** full area suite (`npx vitest run && npx tsc --noEmit`; `pytest` per package).
- **Phase gate:** Full suites green + `vite build` + `playwright test` before verify; counts recorded in AGENTS.md + `15-VERIFICATION.md`.

### Wave 0 Gaps
- [ ] `src/frontend/src/features/assistant/` — all modules/hooks/components/fixtures/tests (covers UI-01..03 + UI-04 vitest part)
- [ ] `src/ai/wsi_ai/reporting/` — all 12 modules + `templates/` + `fonts/` (covers RPT-01/03)
- [ ] `src/ai/tests/test_reporting_*.py` + `test_vi_review_record.py` + `fixtures/reporting/` (covers RPT-01/03, UI-05)
- [ ] `src/backend/app/{api/routes/reports.py, services/report_service.py, schemas/reports.py}` + `tests/test_reports_api.py` (covers RPT-02)
- [ ] `src/frontend/tests/browser/{assistant,assistant-states,report,a11y}.spec.ts` + harness extension (covers UI-04)
- [ ] `experiments/{benchmarks/benchmark_report_render.py, i18n/}` + `src/frontend/scripts/export-i18n.ts` (covers RPT-03 bench, UI-05)
- [ ] Framework installs: `pip install -e "../ai[report]"` + `npm install -D axe-core @axe-core/playwright` — both human-approved checkpoints
- (No gaps: existing `pytest`/`vitest`/`playwright` configs already cover the phase; `tsc` excludes `tests/browser` + `scripts` by design.)

## Security Domain

> `security_enforcement` is enabled (`security_asvs_level: 1`) — section required.

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | Single-user local app; no auth layer in scope |
| V3 Session Management | no | No sessions; per-request validation only |
| V4 Access Control | partial | Synthetic-model refusal (`synthetic_model_refused`, Phase 14) + test-mode gates; report creation disabled by matrix reasons 1–5 |
| V5 Input Validation | **yes** | `ID_PATTERNS` + `guardInferenceId` (frontend), `extra="forbid"` everywhere (backend + snapshot), NFC 500-char/2000-pydantic question bounds, 30-turn/30-pair caps, `StrictUndefined` templates |
| V6 Cryptography | no new crypto | Content hashes only (`content_sha256`, `rep_`, `fonts.sha256`, packet/record hashes); `weights_only` loading unchanged |
| V8 Data Protection | **yes** | `wsi_ai.privacy` scans over report bodies/PDF text; redacted `question` text only in PDFs; no raw LLM output/paths/hosts/PIDs in responses; `download_url` allowlisted |
| V10 Malicious Code (XSS/PDF injection) | **yes** | Text-node-only rendering + `noUnsafeHtml` gate; Jinja2 autoescape + `data:`-only fetcher + injection-literal test |
| V14 Configuration | **yes** | `WSI_REPORT_*` absolute-path settings; `WSI_REPORT_RENDERER != weasyprint` → `ConfigError`; import-guard extension |

### Known Threat Patterns for React 18 + FastAPI + WeasyPrint stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Stored/reflected XSS via model or evidence text | Tampering / Info disclosure | Text nodes only; autoescape; `noUnsafeHtml` scan; `https:`-only links with `rel="noopener noreferrer"` |
| PDF asset exfiltration (`file:`/`http:` URLs in templates) | Info disclosure | `data:`-only `make_url_fetcher`; `ReportAssetRefusedError`; injection test with `file:///etc/passwd` |
| Path traversal via report/inference IDs | Tampering | `^rep_[0-9a-f]{16}$` + inference/slide patterns; `report_dir` containment check; `is_relative_to(processed_dir)` assert |
| Identifier/PII leak into PDFs or logs | Info disclosure | Privacy-shape scans; redacted question text; per-turn opt-out; logs carry IDs + stages only |
| Stale-model output served as current | Tampering (integrity) | R-47 gate at API + worker; provenance binding; read-only history for stale rows |
| vieille-technique: `%`-rendered progress for LLM jobs | Spoofing (honesty) | Stage + token count only; `JobProgress` reuse banned |

## Sources

### Primary (HIGH confidence)
- `15-CONTEXT.md` D-01..D-71 + plan breakdown + exit checklist (locked scope; read in full this session)
- `src/ai/wsi_ai/inference/results.py:26-79` — `INFERENCE_PIPELINE_VERSION`, `model_confidence`, `format_confidence_percent`
- `src/frontend/src/services/api.ts:37-62,460-466,515-523` — `jsonOrThrow`, `ApiError`, `postJson`, ID guard
- `src/frontend/src/features/screening/ScreeningTab.tsx:109-113` — `assistantSlot` mount point
- `src/frontend/src/i18n/{format.ts:30-39, review.ts:14-19, index.ts}` — percent twin, UNVERIFIED record, exports
- `src/ai/wsi_ai/datasets/tcga_nsclc.py:34-39` — acknowledgement + citation verbatim
- `src/ai/wsi_ai/privacy.py:149-165,240-245` — scanner entry point + patterns
- `src/ai/wsi_ai/generation/{answer_contract.py, texts/suggested_questions.v1.yaml}` — contract shapes, question order
- `experiments/benchmarks/weasyprint_vi.json:8-24,39-56` — SPK-05 REAL-VERIFIED WeasyPrint evidence
- `.planning/research/SUMMARY.md` R-16..R-21, R-44, R-47, R-50 — canonical cross-phase contracts
- `14-CONTEXT.md` D-04..D-39 (contract source; names UNVERIFIED — see A1)
- Host tooling: poppler 24.02.0, Pango 1.52.1, fonts-noto-core 20201225-2, `pip index versions weasyprint` (70.0), `npm view axe-core/@axe-core/playwright` (4.14.0), venv `jinja2 3.1.6 / pydantic 2.14.0`

### Secondary (MEDIUM confidence)
- [CITED: https://jinja.palletsprojects.com/en/stable/api/#autoescaping] — `Environment(autoescape=True)` + `select_autoescape`; fetched this session
- `gsd_run query package-legitimacy` seam verdicts (SUS × 4 on thin signals; kept + flagged per protocol)

### Tertiary (LOW confidence)
- WeasyPrint 70 `write_pdf`/margin-box `attr()` behaviour — upstream docs unreachable this session [ASSUMED pending C1 probe]
- `vite-node` binary presence (vitest transitive dep, CONTEXT-asserted) [ASSUMED — verify at task I]
- Render budget "≤ 5 s for 5 pages (E, UNVERIFIED)" from CONTEXT specifics [ASSUMED — measured by benchmark task]

## Metadata

**Confidence breakdown:**
- Standard stack: MEDIUM — registry versions verified, but WeasyPrint API details + axe pin drift + Node version skew need plan-time resolution
- Architecture: HIGH — seams, adapters, and data flow are fully specified in locked CONTEXT and verified against the current tree
- Pitfalls: HIGH — drawn from measured SPK-05 evidence, real Phase 10 E2E experience, and explicit CONTEXT risk table

**Research date:** 2026-10-22
**Valid until:** 2026-11-21 (stable domain; re-verify only if Phase 14 SUMMARYs rename seams or WeasyPrint/axe versions move)
