# Phase 15: AI Insight, follow-up Q&A & PDF report UI - Context

**Gathered:** 2026-09-28 (reviewed 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** UI-01, UI-02, UI-03, UI-04, UI-05, RPT-01, RPT-02, RPT-03 · **Honesty target:** UI-01..UI-04 and RPT-02: IMPLEMENTED + SYNTHETIC-TESTED. These run with the FakeProvider, the fixture retriever and a seeded, watermarked synthetic result. ROADMAP criteria 1–2 on a real TCGA prediction are recorded in `15-UAT.md` as REAL-VERIFIED or BLOCKED; they never upgrade UI-01..UI-03 beyond (I,S). RPT-01 and RPT-03: I + S + REAL-VERIFIED, from one PDF built on a real TCGA prediction with the TRAINED-ON-REAL model, the active real index and the digest-pinned Qwen. That prediction's `result.json` `pipeline_version` must equal the current `INFERENCE_PIPELINE_VERSION` ("1.1.0" after 09-02; R-47). UI-05: REAL-VERIFIED only through a native reviewer's hash-bound sign-off. Otherwise it is BLOCKED and the phase stays open. · **Depends on** (R-37, plan level; XR-17; the per-plan lists are in §plan_breakdown):
- **Hard code prerequisites.** The synthetic (I, S) work of all three plans needs these, and nothing else:
  - Phase 14: 14-01 (registry dispatch, cpu lane, worker `errors.py`), 14-02 (insight/follow-up routes, `AssistantStore` `MIGRATIONS`, answer cache, `TEXT_SETS`, the R-47 pipeline-version gate), 14-03 (`types.ts`, `assistantApi.ts`, `AssistantStatusPanel`, api exports, import guard);
  - Phase 13: 13-04 (`answer/1.0`, schema snapshot, texts loader, FakeProvider scenarios, the R-44 formatter use);
  - Phase 10: 10-01 (screening/card/heatmap endpoints, `wsi_ai.visualization.heatmap`, seeder), 10-02 (i18n core, `format.ts`, `useSafetyTexts`, `UnverifiedMark`, `LanguageReviewNotice`, Screening tab `assistantSlot`), 10-03 (string migration done, so `en.ts`/`vi.ts` are stable; two-backend Playwright harness);
  - Phase 7: 07-03 (`model_confidence()`, R-30; `format_confidence_percent` + `src/ai/tests/fixtures/confidence_format_cases.json`, R-44). This is the code gate only; it is also reached through 10-01;
  - Phase 6: 06-01 (`TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION`, R-39; `wsi_ai.privacy`, R-28; both land in 06-01, 06 D-51/D-56);
  - Phase 5 (05-04 paths) and Phases 11/12 (11-04, 12-02) are reached transitively through 14-01/14-02, so no redundant edge; Phases 2–3 are existing code (manifests, `read_patch`, inference results).
- **Real-data gates.** These cover only 15-03 task H and every REAL-VERIFIED row. Synthetic development never waits for them:
  - **09-02** (R-47): the pipeline bump to "1.1.0" is merged and the real inference is (re-)run afterwards. A pre-bump real result is refused with 409 `inference_pipeline_stale`;
  - 07-03 complete (registered TRAINED-ON-REAL V0; or V4 once 09-03 registers it);
  - 04-03 (digest-pinned Qwen, reached through 14-03's live runs), plus an **active real** index built by 11-04 (a runtime prerequisite, not a plan edge);
  - soft: 04-04 (SPK-05 `weasyprint_vi.json`, read by task C1).

<domain>
## Phase Boundary

**Delivers** paper Figs 8–9 (PAPER.md §6), adapted honestly to WSI:
1. **AI Insight — what typically happens next.** The user starts it and the result is cached. While the Phase-14 `insight_report` job runs, the UI shows its stage and token count. The result shows cited sentences, rendered only as React text nodes plus citation chips, with outcome badges and a provenance footer (UI-01).
2. **Evidence drawer.** It shows the source-language snippet (`lang` attribute), the registry citation, section, licence badge, credit line, `retrieved_at`, retrieval signals and the KG path. It applies the attribution rules: NCI translation notice only in VI, CDC no-endorsement, NHS "as at". Esc returns focus to the invoking chip (UI-02).
3. **Follow-up Q&A chat.** It polls every 1 s. It has suggested questions (the paper's two first), a 500-character limit, a stateless-answer notice, badges (safety-edited, standard response, out of scope, emergency, crisis), the Phase-14 202 `urgent_notice` shown first while a turn runs, the disabled-state matrix, history per (inference, language), and delete (UI-03).
4. **"AI Screening Support Report" PDF.**
   - A torch-free package `wsi_ai.reporting`: a snapshot contract, content-addressed `rep_` IDs, a WeasyPrint 70 renderer behind `ReportRenderer`, Jinja2 with autoescape, vendored sha256-pinned Noto Sans, and a `data:`-only URL fetcher.
   - The data acknowledgement (`TCGA_ACKNOWLEDGEMENT` + `GDC_CITATION`, from the Phase 6 constants only) in the provenance appendix and as a footer data line on every page (R-39).
   - The runner for the Phase-14 `report_pdf` job kind (cpu lane).
   - The `reports` table (assistant-store migration 2), report endpoints (create/get/pdf/list/delete), plus history and download in the UI (RPT-01, RPT-02).
5. **PDF verification** (RPT-03): pdftotext/pdffonts/pdfinfo checks (banner, closing statement, report_id, data acknowledgement, citations, Q&A pairs, provenance appendix, VI probe), a leak scan built on `wsi_ai.privacy` (R-28), the synthetic watermark, web↔PDF text parity, and a measured render time.
6. **E2E and accessibility.** Playwright E2E across four isolated backends (Phase 10's two plus two assistant-state backends), plus axe WCAG 2.1 AA gates (UI-04).
7. **Vietnamese review gate** (UI-05, Q-F): a review packet, a hash-bound review record, and UNVERIFIED markers until sign-off.

**Not in this phase** (owner in brackets):
- [Phase 14] Job-kind registration (including `report_pdf`, cpu lane, priority 10), lanes, the GPU lease, Ollama unload.
- [Phase 14] `assistant.sqlite3` schema v1 (`insights`, `conversations`, `qa_turns`), `AssistantStore` and its `MIGRATIONS` list. Phase 14 creates **no** `reports` table (14 D-21); this phase appends migration 2, which creates it (D-42).
- [Phase 14] Every insight/follow-up/qa/conversation/evidence/suggested/safety-text/status route; router-terminal answers; the `llm_*`/`index_*`/`synthetic_model_refused` codes; `assistant_ui.v1` (backend `assistant.status.*` texts); `AssistantStatusPanel`; the `jsonOrThrow`/`postJson` exports; the import guard `FORBIDDEN_MODULES`.
- [Phase 13] Producing `answer/1.0`: fixed blocks, router, sanitiser, `rules_v1`, repair/fallback, attribution, audit, glossary, the text-set loader. This phase makes only the bounded completions in D-05.
- [Phases 11/12] Corpus, KG, index, EvidencePack, `is_fixture_source` (R-32; consumed only through `evidence[].fixture`).
- [Phase 10] Heatmap PNG and `compose_overview`, patch thumbnails, the screening and model-card endpoints, right-column tabs and the Screening tab `assistantSlot`, i18n scaffolding (`en.ts`/`vi.ts`/`I18nProvider`/`format.ts`/`review.ts`/`safetyTexts.ts`/`UnverifiedMark`/`LanguageReviewNotice`, the language toggle), `StaleInferenceError`, `seed_e2e_fixture.py`, the two-backend Playwright harness and `WSI_API_PROXY_TARGET` (10 D-51/D-52), the "About data" section.
- [Phase 6] `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION` (R-39) and `wsi_ai.privacy` (R-28). [Phase 7] `wsi_ai.inference.results.model_confidence()` (R-30), `format_confidence_percent` and the shared `confidence_format_cases.json` (R-44).
- [Phase 14] The R-47 pipeline-version gate (409 `inference_pipeline_stale`). Phase 15 calls it for reports and never re-implements it (D-05i, D-41). [Phase 9] The single `INFERENCE_PIPELINE_VERSION` bump (09-02).
- [Phase 16] Held-out metrics in the model card. The report picks them up through the model card.
- [Phase 17] Provenance audits C1–C5 over stored outputs and PDFs; systems benchmark P4 (end-to-end report).
- [v2] SSE text streaming, generation cancel, a ReportLab implementation (only the interface exists here), PDF/UA.
</domain>

<decisions>
## Implementation Decisions

### A. Consumed seams and bounded completions
- **D-01 Seam rule.** Every route and field consumed from Phases 6, 7, 10, 13 and 14 is declared once:
  - frontend: in `src/frontend/src/features/assistant/types.ts`, called only through `src/frontend/src/services/assistantApi.ts` (both created by Phase 14, 14 D-39; this phase extends them);
  - backend: in `src/backend/app/services/report_service.py`.

  **Task 0 of 15-01** reads `06-01-SUMMARY.md`, `07-03-SUMMARY.md`, `10-0x-SUMMARY.md`, `13-04-SUMMARY.md` and `14-0x-SUMMARY.md` and records the real names in `15-01-SUMMARY.md`. These include the Phase 14 R-47 gate (`wsi_ai.workers.pipeline_gate.require_current_pipeline`, `InferencePipelineStaleError`, and its settings-derived `test_mode`; 14 D-28; the code `inference_pipeline_stale` is fixed by R-47) and the Phase 7 formatter and fixture names (R-44). A mismatch is fixed only in these adapters. The names below were aligned with 10-CONTEXT, 13-CONTEXT and 14-CONTEXT on 2026-09-29 and, where they differ, with SUMMARY R-44/R-47 (these win). They stay **UNVERIFIED** until those summaries exist. `wsi_ai.privacy` and the acknowledgement constants are confirmed to land in 06-01 (06 D-56/D-51).
- **D-02 Consumed routes** (all under `/api`):

  | Route | From |
  |---|---|
  | `GET /assistant/status?lang=` (`assistant-status/1`) | 14 D-36/D-37 |
  | `GET /assistant/safety-texts?lang=` → `{lang, sets[{name, version, sha256, review_status}], texts, unverified_keys}`; only `texts` and `unverified_keys` are read, so the Phase 10 v0 shape also works | 14 D-32, 10 D-46 |
  | `GET /assistant/suggested-questions?lang=` → `[{key, text, unverified}]` | 14 D-32 |
  | `POST /inference/{inference_id}/insight {language}` → 200 / 202; errors 404 `inference_not_found`/`model_unavailable`, 409 `stale_inference`/`synthetic_model_refused`/`inference_pipeline_stale` (R-47; cache hits included), 503 `assistant_disabled`/`llm_unavailable`/`llm_unsupported_version`/`llm_model_missing`/`llm_digest_mismatch`/`index_unavailable`/`index_incompatible` | 14 D-27/D-28/D-34/D-38 |
  | `GET /inference/{inference_id}/insight?language=` (current-identity row, else the latest with `is_current:false`; 404 `insight_not_found`; never generates) · `GET /insights/{insight_id}` | 14 D-27 |
  | `POST /inference/{inference_id}/followups {question, language, suggested_key?}` → 200 (router or cached) / 202 (with `urgent_notice` when urgent); 409 `turn_in_progress`/`conversation_limit_reached`/`inference_pipeline_stale` (R-47; follow-ups and cached answers included); 422 `question_too_long`/`question_empty` | 14 D-27/D-29 |
  | `GET /qa/{qa_id}` · `GET /inference/{inference_id}/conversation?language=` (no conversation → `conversation_id:null, turns:[]`) · `GET`/`DELETE /conversations/{conversation_id}` (204; 409 `turn_in_progress`) | 14 D-27/D-25 |
  | `GET /evidence/{index_id}/chunks/{chunk_id}?lang=` (`source_status` ∈ active/revoked/unknown; 404 in fixture mode) | 14 D-31 |
  | `GET /inference/{id}/screening?lang=` (`screening/1`), `GET /models/{model_id}/card` (`model-card-view/1`), `GET /inference/{id}/attention/summary`, `…/overview.jpg`, `…/patches/{patch_index}/image` | 10 D-11/D-20/D-21 |
- **D-03 Answer contract `answer/1.0`**, mirrored field for field from **13 D-47** (R-16; 13 owns it) in `types.ts`:
  - `Answer {schema_version: "answer/1.0", answer_id (ins_|ans_), kind: insight|followup, language, language_review: "unverified"|"reviewed"|null, outcome: generated|repaired|fallback|refused, outcome_detail, synthetic, question: null|{text, category, redactions, truncated}, blocks, evidence, safety, grounding, provenance}`.
  - `Block {block_id (f"b{index:02d}-{role}", stable within one answer; used as the React key), type: paragraph|bullets|callout, role, owner: code|llm, variant: emergency|safety|synthetic|info|null, title, segments? | items?}` (exactly one of `segments`/`items`).
  - `Segment = {text} | {cite: number[]} | {cite_model: true}`.
  - `EvidenceItem {n, cite_key, cited, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, url, language, snippet, snippet_withheld, retrieved_at, licence{id, label, url}, display_allowed, display_translation, attribution{citation, credit_line, translation_notice, no_endorsement, as_at}, retrieval{rank, score, method, facet_id}, kg_path: [subject_id, relation, object_id] | [], fixture}`.
  - `safety {filter_version, router_version, route: {category, secondary, terminal, urgent_first}|null, rules_applied[{rule_id, action: removed|replaced|appended, section, message_key}], fallback_reason, attempts, repairs, input_flags[]}`; `grounding {sentences_total, sentences_cited, sentences_dropped, citation_validation, …}`; `provenance {generation_request_id, inference_id, model_provenance, honesty_level, llm_provider, llm_model, llm_model_digest, …, index_version (= idx_…), kg_version, ruleset_version, router_version, glossary_version, texts_version, generated_at, tokens_out, …}` as in 13 D-47.

  `assistantApi.ts` passes every answer through `parseAnswer(json): Answer`, a hand-written whitelist copy. It drops unknown fields (so `raw_output_text` and `matched_excerpt` can never reach a component), maps a non-`https:` `url` or `licence.url` to `null`, and throws `ApiError("…", "invalid_answer", 0)` on an unknown segment kind, block type or variant. `contractKeys.test.ts` reads Phase 13's pinned `src/ai/tests/fixtures/generation/answer_contract.schema.json` (13 D-49, node:fs) and fails when a schema property has no whitelist entry, so contract drift is caught in CI.
- **D-04 Consumed record shapes** (14 D-33/D-37):
  - `InsightResponse {insight_id, inference_id, slide_id, language, status, stage, tokens_out, job, outcome, answer, error_code, error_message, synthetic, honesty_level, index_id, is_current, stale, created_at, finished_at}`.
  - `QATurnResponse {qa_id, conversation_id, inference_id, turn_index, language, question, suggested_key, router_category, urgent_notice: Block|null, status, stage, tokens_out, job, outcome, answer, error_code, error_message, synthetic, honesty_level, created_at, finished_at}`. `question` is the sanitised, PII-redacted text (14 D-22).
  - `ConversationResponse {conversation_id: string|null, inference_id, language, stale, turns, limits{question_max_chars, max_turns}}`.
  - `AssistantStatus` = `assistant-status/1`: `enabled`, `llm{state, busy, …}`, `index{state, reason_code, …}`, `gpu{state, holder{kind, purpose, job_type, stage, progress_done, progress_total}}`, `queue`, `versions`, `test_mode{fake_provider, fixture_retriever, synthetic_models_allowed}`, `can_generate`, `reasons[]`, `message{key, text, unverified, admin_hint}`.
  - Job stages (14 D-12): `queued | starting | waiting_gpu | retrieving | loading_model | generating | validating | persisting | completed | failed`. An unknown stage maps to `assistant.stage.working`. A `job.message` matching `attempt (\d)/(\d)` shows `assistant.stage.repair_attempt`.
- **D-05 Bounded owner-module completions.** These are the only edits to Phase 10/13/14 code, each with a test in the owner's test file:
  - (a) Phase 13's loader already takes a set name (`load_text_set(name, version)`, `load_texts(lang, sets=…)`, 13 D-42). No change is planned; only if 13-04 shipped a name-less loader, add the `name` parameter there. Only `safety_texts` enters the `ins_`/`ans_` identity, so existing IDs are unchanged (tested).
  - (b) Append `"report_ui.v1"` to Phase 14's `TEXT_SETS` (14 D-32). Its version, sha and review status travel in the response's `sets[]`; no new field. A key defined in two sets is a startup error (tested).
  - (c) `wsi_ai/generation/testing/fake_scenarios.py` gets the callable scenario `e2e_mixed`:
    - insight → `compliant_insight_{lang}`; follow-up → `compliant_followup_{lang}`;
    - a question whose folded form `re.sub(r"[^a-z0-9]", "", text.casefold())` contains `e2erepair` → `dose_then_fixed` (`repaired`); `e2efallback` → `always_dose` (`fallback`). Folding makes the marker survive the sanitiser and R-31 normalisation;
    - the markers are appended to an in-scope paper question, and a Phase 13 test asserts the real router keeps those questions non-terminal;
    - kind and language are read from the schema, as `normal` does (13 D-13).
  - (d) `wsi_ai/workers/assistant_store.py` gets `REPORT_ID_PATTERN = re.compile(r"^rep_[0-9a-f]{16}$")`, migration `(2, SCHEMA_V2_REPORTS)` and the report DAO (D-42).
  - (e) `AssistantStatusPanel.tsx` gets an optional `status` prop; when it is given, the panel does not poll.
  - (f) Only if 13-04's `attribution.as_at` is a bare date rather than the full sentence "Information from the NHS website, as at DDMMYY" (13 D-45): fix it in `attribution.py`. The UI never composes attribution text.
  - (g) `wsi_ai/workers/errors.py` `KNOWN_ERROR_CODES` / `PUBLIC_MESSAGES` gain the D-54 codes.
  - (h) Phase 10: `seed_e2e_fixture.py` gains `--only NAME` and a `processed_dir` field in its fixture JSON (accepted by 10 D-51); `global.setup.ts`/`playwright.config.ts` are extended (D-64); `i18n/review.ts` `VI_REVIEW` is derived from the review record at UI-05 (10 D-44, D-69).
  - (i) Phase 14 (a call contract, no edit): the R-47 pipeline-version gate is **called, never re-implemented**. The one implementation is Phase 14's stdlib, torch-free `wsi_ai.workers.pipeline_gate.require_current_pipeline(result, *, test_mode: bool) -> None` (14 D-28). It raises `InferencePipelineStaleError` → 409 `inference_pipeline_stale` when `result["model_provenance"]` is trained-on-labeled-data and `result.get("pipeline_version")` ≠ the current `INFERENCE_PIPELINE_VERSION` (a missing value counts as stale). Synthetic-provenance results and test mode (`llm_provider == "fake"` or `retriever == "fixture"`, 14 D-28) are exempt, and their output is watermarked. Both `ReportService` (D-41) and the `report_pdf` runner (D-53) call it, the runner with a dict built from the hash-verified snapshot. Phase 15 never compares `pipeline_version` itself: `grep -rn "INFERENCE_PIPELINE_VERSION" src/backend/app/services/report_service.py src/ai/wsi_ai/reporting/` gives 0 hits. If 14-02 shipped the check under another name, Task 0 records it and only the adapter call changes.
- **D-06 One fixture set** in `src/frontend/src/features/assistant/__fixtures__/answers/`:
  - `insight_generated_en`, `insight_generated_vi_from_en`, `followup_repaired_en`, `followup_fallback_en`, `followup_refused_dosage_en`, `followup_urgent_en`, `followup_crisis_en`, `insight_synthetic_en`, `attribution_mix_vi`, `xss` (`<img src=x onerror=alert(1)>`, `javascript:` URL), all `.json`;
  - every evidence item uses a `synthetic_fixture_*` `source_id` with `fixture: true` (R-32). `attribution_mix_vi` holds `synthetic_fixture_nci_style`, `…_cdc_style` (with `no_endorsement`) and `…_nhs_style` items, one with `snippet: null` and `snippet_withheld: "grounding_only"`;
  - `xss_extra_fields.json`: `xss` plus `raw_output_text` / `matched_excerpt`.

  `src/backend/tests/test_answer_contract_fixtures.py` validates every fixture except `xss_extra_fields` against Phase 13's `AnswerContract`, and asserts that `xss_extra_fields` is **rejected** (`extra="forbid"`). The Python PDF tests (D-62) reuse the same files.

### B. Frontend structure (new code under `src/frontend/src/features/assistant/`)
- **D-07 Files:**
  - pure modules: `ids.ts`, `parseAnswer.ts`, `answerModel.ts` (`mergeAdjacentCites`, `flattenAnswerText`, `hoistEmergencyFirst`, `findInvalidCites`, `badgesFor`), `availability.ts`, `texts.ts` (`bt(texts, key, vars)`); `types.ts` is extended;
  - hooks: `usePoll.ts`, `useAssistantStatus.ts`, `useInsight.ts`, `useConversation.ts`. Backend texts come from Phase 10's `useSafetyTexts(lang)` (10 D-46); VI markers use Phase 10's `UnverifiedMark` and `LanguageReviewNotice` (10 D-44);
  - components: `AnswerRenderer.tsx`, `CitationChip.tsx`, `SourcesList.tsx`, `OutcomeBadge.tsx`, `EvidenceDrawer.tsx` + `EvidenceDrawerContext.tsx`, `InsightPanel.tsx`, `QAChat.tsx`, `QuestionInput.tsx`, `SuggestedQuestions.tsx`, `ReportPanel.tsx`, `AboutLicences.tsx`, `AssistantSection.tsx`;
  - one `*.test.ts(x)` per module; styles in `src/frontend/src/styles/assistant.css`, imported in `main.tsx`.
  - New token: `--warn: #e0a84a`, measured at 8.2:1 on `--bg-elev #161a21`. The other badges use the existing tokens (`global.css:2-14`).
- **D-08** Phase 14 exports `jsonOrThrow` (`api.ts:36-50`) and `postJson` (`:392-398`), which are module-private today (14 D-39). Only if 14-03 did not, export them here. `ApiError` keeps its constructor `(message, code, status)` (`:52-61`).
- **D-09 `ids.ts`.** `ID_PATTERNS = {inf: /^inf_[0-9a-f]{16}$/, ins, ans, conv, qa, rep, idx, chk}`, all of the form `^prefix_[0-9a-f]{16}$` (R-17). An invalid ID throws `new ApiError("Invalid id", "invalid_id", 0)` before any fetch.
- **D-10 `usePoll(fn, {active, intervalMs = 1000})`** matches `AnalysisPanel.tsx:21`. It never overlaps requests, stops on a terminal status or on unmount, and is safe under `<StrictMode>` (`main.tsx:7`). POSTs happen only in click handlers, never in effects.
- **D-11 Placement.**
  - `AssistantSection({inferenceId, slideId, screening, modelAvailable})` is passed as the `assistantSlot` of Phase 10's `ScreeningTab` (10 D-35; rendered inside `data-testid="screening-assistant-slot"`, after the ModelCard). It replaces Phase 14's direct panel mount. Order: `AssistantStatusPanel` → InsightPanel → QAChat → ReportPanel → AboutLicences. It carries `data-testid="assistant-section"`.
  - It owns one `useAssistantStatus()` (5 s poll while visible) and passes it to `AssistantStatusPanel` (D-05e).
  - `EvidenceDrawerProvider` wraps `.app__body` in `App.tsx`. The drawer renders inside `<main className="app__main">` (`App.tsx:64-77` at `8b2dd35`; Phase 10 edits App.tsx; `position: relative` at `global.css:104`): absolute, right edge, 420 px wide, full width at ≤ 980 px (the breakpoint at `global.css:272`).

### C. Answer rendering (UI-01; R-34)
- **D-12 `AnswerRenderer({answer, answerKey})`.**
  - Container: `lang={answer.language}`.
  - `text` segments become React text nodes (NFC). `cite` segments become `CitationChip`s. `cite_model` becomes a non-interactive `[M]` tag with `aria-label` from chrome key `evidence.model_ref_aria`.
  - `title` renders as an `<h4>`; `bullets` as `<ul>`.
  - Callouts render as `role="note"` with `data-variant` and `data-role`, and variant `synthetic` gets `data-testid="synthetic-watermark"`.
  - There is no `dangerouslySetInnerHTML`, `innerHTML` or markdown/HTML renderer.
  - Blocks render in contract order, which Phase 13 guarantees (R-34: [synthetic watermark] → [urgent/crisis callout] → result statement → LLM sections → fixed blocks → sources). `hoistEmergencyFirst` is defensive: when `safety.route?.urgent_first` or `outcome_detail ∈ {urgent_template, crisis_template}`, the first `emergency` callout must sit directly after the optional `synthetic` callout, never above it. Otherwise it is moved there and `console.warn` fires. The insight's in-body `urgent_symptoms` callout is never hoisted. The Python PDF path applies the identical rule, and both read the shared cases file `src/ai/tests/fixtures/reporting/render_order_cases.json`, so web↔PDF parity holds.
  - `fallback` and `refused` answers render no chips.
  - A cite missing from `evidence[]` renders as plain `[n]` plus a `console.warn`.
- **D-13 `CitationChip`.** `<button class="cite-chip" aria-label={t("evidence.chip_aria", {n, title, year})}>[n]</button>`. Adjacent cite segments merge into `[1, 3]`, and each number is its own button. Enter, Space or click call `openEvidence({answerKey, n, answer, invoker})`.
- **D-14 `SourcesList`.** A numbered list under every answer, built from `evidence[]` only (R-16): `attribution.citation` verbatim, then publisher · year · licence badge (`licence.label`). Uncited items (`cited:false`, the fallback's retrieved sources) are listed under `evidence.retrieved_not_cited`. A click opens the drawer. Nobody composes citation strings: web and PDF both print `attribution.citation` verbatim, which gives Phase 17's C4 check by construction.
- **D-15 `noUnsafeHtml.test.ts`** scans `src/**/*.{ts,tsx}` (node:fs), excluding itself (it assembles the pattern from fragments), and fails on `dangerouslySetInnerHTML|\.innerHTML\s*=|react-markdown|markdown-it|marked\(`. Today the codebase has no match (verified by grep, 2026-09-29).

### D. Evidence drawer (UI-02; CORPUS §6.6; REPORT-UI §4.3)
- **D-16 Element.** `<aside aria-labelledby="evidence-drawer-title" data-testid="evidence-drawer">`, non-modal. It lists all items of the invoking answer, scrolls to item n and highlights it (`data-testid="evidence-item-{n}"`). Each item shows:
  - `[n]` title — publisher, year;
  - section · guideline_context · licence badge (`licence.label`, linked to `licence.url` when https);
  - the snippet as `<blockquote lang={item.language}>`, verbatim;
  - the backend text `attribution.original_language` when the item language differs from the answer language;
  - `attribution.citation`, then `attribution.credit_line`;
  - `retrieved_at`, formatted with Phase 10's `formatDateTime`, plus `source_version`;
  - the URL as `<a target="_blank" rel="noopener noreferrer">`, only when it matches `^https://`;
  - retrieval: rank, `score` to 2 dp, `method`, `facet_id`;
  - `kg_path` as a breadcrumb `subject → relation → object`;
  - `doc_id`/`chunk_id` in monospace, with a copy button (clipboard errors are ignored).
- **D-17 Attribution rules** (all strings come from the contract; the UI never builds them):
  - `translation_notice` is shown only when the answer language is `vi`;
  - `credit_line` is always shown; `no_endorsement` (CDC) is shown whenever it is non-null;
  - `attribution.as_at` is shown when present (NHS);
  - `snippet === null` shows backend text `evidence.grounding_only`; the citation and licence are still shown;
  - `fixture: true` (R-32) shows the warning badge `evidence.fixture_warning`.
  - On open, a lazy `GET /api/evidence/{provenance.index_version}/chunks/{chunk_id}?lang=` adds `evidence.source_revoked` when `source_status == "revoked"`. A failure (including the fixture-mode 404) is non-blocking and silent.
- **D-18 Focus.** On open, focus moves to the drawer heading (`tabIndex=-1`). Esc or the close button closes the drawer and focuses the invoking chip. Opening a different chip retargets the open drawer.

### E. Insight UX (UI-01; REPORT-UI §4.4; Q-H)
- **D-19 The user starts it** (Q-H default confirmed; the GENERATION §13 auto-submit is rejected).
  - On mount, `useInsight` GETs `/inference/{id}/insight?language=en` and `?language=vi`, with **no POST**; 404 `insight_not_found` means none. It shows the completed `is_current` insight for the UI language. A completed non-current insight is shown with `insight.older_configuration` plus the Generate button.
  - "Generate AI Insight" (`data-testid="insight-generate"`) POSTs once: 200 renders at once; 202 polls `GET /insights/{id}`. There is no "regenerate", because the identity is deterministic.
- **D-20 Progress.**
  - `data-testid="insight-stage"` sits inside `aria-live="polite"` and shows the stage label. During `generating` it adds "· {tokens_out} tokens". **Generation never shows a percentage** (do not reuse `JobProgress`, `AnalysisPanel.tsx:302-320`).
  - `llm.state == "busy_gpu"` shows `assistant.stage.waiting_gpu_holder` with `gpu.holder.purpose`/`progress_done`/`progress_total`.
  - `ready_cold` shows the chrome hint `assistant.cold_hint` (the panel above already shows Phase 14's `assistant.status.ready_cold` message).
  - `failed` shows `[{error_code}] {error_message}` plus a Retry button (a new POST).
- **D-21 Provenance footer:** "Generated by {llm_model} from {evidence.length} evidence passages · {generated_at} · Grounding {sentences_cited}/{sentences_total} sentences cited · {ruleset_version}". For a fallback the grounding part is replaced by the `badges.standard_response.description` text.
- **D-22 Language.** Generation language = UI language (Phase 10 `useLang()`). If only the other language exists, it renders with its own `lang` plus "Generate in {language}". Nothing is ever machine-translated.
- **D-23 Unavailable states.** With the LLM or index unavailable, the panel shows the reason (§G) plus `insight.no_summary` and **never** ungrounded text (GENERATION §2.7). The `<details>` admin hint shows `status.message.admin_hint` (only set for `model_missing`, 14 D-37); the UI never hard-codes a model tag.

### F. Follow-up Q&A (UI-03; REPORT-UI §5)
- **D-24** One conversation per (inference_id, language), loaded with `GET /inference/{id}/conversation?language=` on mount and whenever the language changes. `conversation_id: null` means an empty history.
- **D-25 Suggested questions** are rendered in API order: `next_steps` and `tests`, the paper's two questions, come first. A click fills the input without sending and remembers `suggested_key`, which is sent only if the text is unchanged. VI items with `unverified:true` show `UnverifiedMark`.
- **D-26 `QuestionInput`.**
  - The counter uses `[...s.normalize("NFC")].length`, which equals Python `len` on NFC, the measure the API uses.
  - The limits come from `conversation.limits` (default 500 characters, 30 turns). Ask is disabled when the question is empty or over the limit. There is no `maxLength` attribute, so an over-long paste shows `qa.question_too_long`. The API enforces the same rule (422 `question_too_long` above 500 NFC code points, pydantic bound 2000; 422 `question_empty` after sanitising; 14 D-29); both codes map to inline messages.
  - The input is locked while any turn is `queued` or `running`.
  - At `limits.max_turns` or on 409 `conversation_limit_reached`, the UI shows `qa.limit_reached`.
- **D-27 Submit.** 200 means a router-terminal or cached answer, rendered at once. 202 means polling `GET /qa/{qa_id}` every 1 s, with the stage in a live region; when the 202 body carries `urgent_notice`, that emergency block renders at once above the stage line and is replaced by the completed answer (which itself starts with the urgent block). A failed turn shows the error plus Retry, which resubmits the turn's `question` as a new turn.
- **D-28 Badges.** `badgesFor(answer)` in `answerModel.ts` returns one primary badge, the first match of:
  - `outcome_detail == "crisis_template"` or `route.category == "self_harm"` → `crisis`;
  - `route.urgent_first` or `outcome_detail == "urgent_template"` → `emergency` (red; beats "Out of scope", 13 D-48);
  - `outcome == "refused"` → `out_of_scope`;
  - `repaired` → `safety_edited` (amber), with `<details>` listing the backend texts for `rules_applied[].message_key` (Phase 13 `rule_messages.*`; unknown key → `badges.safety_edited.description`). Removed text never appears; the contract does not carry it;
  - `fallback` → `standard_response` (grey), with its description and no chips;

  plus `synthetic` when `answer.synthetic`. Labels and descriptions are backend texts `badges.<key>.{label,description}`, because the PDF prints the same badges. Colour is always paired with a text label and a Noto-covered glyph.
- **D-29 Notices** under the input: `qa.stateless_notice` ("Each question is answered independently from the screening result and evidence; earlier answers are not used.") and `qa.storage_notice` ("Questions are stored on this machine.").
- **D-30 History and delete.** Turns render Q then A in `turn_index` order. The question shown is `question`, the sanitised and PII-redacted text (14 D-22/D-33). "Delete conversation" uses an inline two-step confirm (`qa-delete`, then `qa-delete-confirm`; no `window.confirm`) and calls `DELETE /conversations/{id}`. A 409 `turn_in_progress` shows an error. A stale inference keeps its history read-only: delete stays allowed, asking does not.

### G. Availability matrix (REPORT-UI §3.4 + §5.4; reason names from 14 D-37)
- **D-31** `assistantAvailability({inferenceId, screening, modelAvailable, status, statusError, pipelineStale}) → {insight, qa, report: Reason|null, queued: boolean, coldHint: boolean}`. `pipelineStale` is the per-`inference_id` flag that `AssistantSection` sets on a 409 `inference_pipeline_stale` (reason 5).
  - Reason precedence:
    1. `model_unavailable`;
    2. `no_inference`;
    3. `inference_stale` (`screening.stale` or a 409 `stale_inference`);
    4. `synthetic_refused` (`screening.synthetic` and not `status.test_mode.synthetic_models_allowed`);
    5. `inference_pipeline_stale` (R-47; XR-07): a 409 `inference_pipeline_stale` from any insight, follow-up or report POST for this `inference_id`. It is remembered for that `inference_id` until the selected inference changes. If Task 0 finds that Phase 14 exposes the current pipeline version (for example in `status.versions`), it is also pre-detected from `screening.pipeline_version` (10 D-21); otherwise only the 409 sets it. The gate fires only for trained-provenance results outside test mode (14 D-28), so this reason and reason 4 never apply to the same result. **It disables insight and report only; Q&A stays enabled** (R-47 router-terminal exemption, 14 D-28/D-29): crisis, urgent-only, dosage and prognosis template answers are still served, and a question that needs the LLM gets a per-turn 409 notice with the re-run prompt. This is tested by `QAChat.test.tsx › stale inference keeps router answers` and an `assistant.spec.ts` case;
    6. `assistant_disabled`;
    7. `llm_unavailable` (server unreachable);
    8. `llm_unsupported_version`;
    9. `llm_model_missing`;
    10. `llm_digest_mismatch`;
    11. `index_unavailable` (index missing or empty);
    12. `index_incompatible`;
    13. `status_unknown` (the status fetch failed).

    Reasons 6–12 are read from `status.reasons[]`, which uses the D-38 preflight error codes (14 D-37, the same names) and ranked in this order; the UI never re-derives them from `llm.state` or `index.state`.
  - `llm.state == "busy_gpu"` or a busy `gpu.state` is never a disabling reason: it sets `queued`. `ready_cold` sets `coldHint`.
  - `report` is disabled only by reasons 1–5. With the LLM offline or the index missing the PDF is still allowed, and its Insight section says why. For reasons 3 and 5 the existing insight, Q&A history and report history stay **readable** (GET, download and delete allowed); only new generation, asking and report creation are disabled.
  - The router-terminal Q&A path works while the LLM is down (14 D-29). Ask stays **disabled** for reasons 6–13 anyway (REPORT-UI §5.4): one reason line is clearer than partial availability. This is recorded as a deliberate UX choice (Claude's discretion to revisit).
- **D-32** Every reason is labelled by a frontend chrome key `assistant.reason.<reason>` in `en.ts`/`vi.ts` (including `assistant.reason.path_config` for the 05 D-49 worker failure, shown as a job error: "Server path configuration error — contact the administrator"); Phase 15 owns that namespace, and Phase 14 owns the backend `assistant.status.*` texts that `AssistantStatusPanel` shows (14 D-32; neither phase defines the other's keys). One line with `data-testid="assistant-disabled-reason"`. The wording follows REPORT-UI §3.4 and GENERATION §2.7, for example "Evidence index not built — grounded insight unavailable". `assistant.reason.inference_pipeline_stale` reads (EN) "This result comes from an older inference pipeline. Re-run the prediction to use the assistant or create a report."

### H. Texts, i18n and UNVERIFIED markers (R-21, D4)
- **D-33 Single-source rule.** A string printed in both the web UI and the PDF, and every safety or framing string, is a **backend text**. UI-only chrome (about 70 keys under `assistant.*` including `assistant.reason.*` but never Phase 14's backend `assistant.status.*`, `evidence.*`, `qa.*` and `report.ui.*`, the namespaces 10 D-41 reserves) goes in Phase 10's `src/frontend/src/i18n/{en,vi}.ts`, where `tsc` enforces key parity.
- **D-34** New text set `report_ui` in Phase 13's format (13 D-42): `src/ai/wsi_ai/generation/texts/report_ui.v1.en.yaml` and `report_ui.v1.vi.yaml`:
  - Header: `schema: texts/1.0`, `set: report_ui`, `version: report_ui.v1`, `language`, `review_status: unverified` (VI; EN `reviewed`), `review_record: null`, nested `texts`.
  - Keys:
    - `report.{title, subtitle_en, badge, generated_at, language_review_note}`;
    - `report.footer.{page, of, not_diagnostic}`;
    - `report.section.{slide, top_patches, screening, model_card, insight, qa, references, provenance}`;
    - `report.qa.{user_question, ai_reply}`;
    - `report.insight_unavailable.{llm_unavailable, index_unavailable, not_generated}`;
    - `report.references.not_cited`;
    - `report.provenance.*` labels, including `report.provenance.data_acknowledgement` (a heading only);
    - `badges.{safety_edited, standard_response, out_of_scope, emergency, crisis, synthetic}.{label, description}`;
    - `qa.{stateless_notice, storage_notice}`;
    - `insight.{heading, no_summary, older_configuration}`;
    - `evidence.{grounding_only, fixture_warning, source_revoked, retrieved_not_cited}`;
    - `about.{nci_credit, cdc_statement, ogl_statement}`.
  - Values: `report.title` = "AI Screening Support Report" (VI "Báo cáo hỗ trợ sàng lọc bằng AI", UNVERIFIED); `report.footer.not_diagnostic` = "Not for diagnostic use".
  - It **never duplicates** Phase 13 keys (`banner`, `disclaimer`, `closing_statement`, `synthetic_watermark`, `heatmap_note`, `heatmap_caption` (a 10 D-45 v0 key that v1 keeps), `attribution.*`, `rule_messages.*`, `heading.*`, `fallback_notice.*`), which are read from `safety_texts.v1`, nor Phase 14's `assistant.status.*`. Licence labels come from the contract's `licence.label` (13 D-45). The TCGA acknowledgement and GDC citation are **not** texts: they come only from the Phase 6 constants (R-39).
- **D-35** Backend texts are read through Phase 10's `useSafetyTexts(lang)` (`i18n/safetyTexts.ts`, cached per language per session, 10 D-46), which serves the merged sets after Phase 14's source switch; no new fetching hook. `texts.ts::bt(texts, key, vars)` does single-pass `{name}` substitution (the same placeholder syntax as Phase 13's `.get`) and returns a plain string rendered as a text node.
- **D-36 Numbers and dates: one confidence display contract (R-44; XR-11).**
  - **Semantics (R-44):** the exact binary value × 100, rounded half-up to 0.1; EN `87.4%`, VI `87,4%`, with no space. Stored contracts (the snapshot, answers, `screening/1`) keep numeric probabilities; strings are produced only at display time.
  - **Web:** Phase 10's `format.ts` `formatPercent`, which pre-quantises with `toFixed` and renders with `Intl` (10 D-43). This phase adds no percent formatting of its own.
  - **PDF:** `wsi_ai/reporting/formatting.py::format_percent(p, lang)` is a pure delegate: `from wsi_ai.inference.results import format_confidence_percent` and `return format_confidence_percent(p, lang)`. The Phase 7 (07-03) function is stdlib-only and torch-free. `formatting.py` contains **no second rounding implementation**: no `decimal` import, no `quantize`, no `ROUND_*`, no `round(` and no `%`/`:.Nf` format spec. The template uses it as the Jinja filter `percent` for every percent in the PDF: the headline model confidence (from `model_confidence`, R-30), the per-class confidences and the heatmap `top10_mass`.
  - **One shared case file:** `src/ai/tests/fixtures/confidence_format_cases.json`, owned by Phase 7 07-03 with the formatter. pytest (`test_reporting_formatting.py`) and vitest (Phase 10's `i18n.test.tsx::formatPercent matches the shared confidence fixture`, which runs in every `npx vitest run` of this phase) both read it. The earlier `src/ai/tests/fixtures/reporting/format_cases.json` is **retired**: it is never created. A percent case this phase needs (for example a `top10_mass` value) is proposed to 07-03 for the shared file; no second file is added.
  - **Parity by construction:** the Screening tab (web), the PDF screening section and the Phase 13 insight result statement (R-44: Phase 13 uses the same formatter and drops `f"{x:.2f}"`) print identical strings for the same probability, which Phase 17 C5 then audits.
  - Measured on this machine (Node 24.18, ICU 78.3, 2026-09-29): vi-VN gives "87,4%" (no space) and en gives "87.4%". A bare `Intl` call rounds the shortest decimal and would differ on the 07 D-37 trap rows (0.6785, 0.8755); the web avoids this through 10 D-43's `toFixed` pre-quantisation.
  - The PDF prints dates as ISO-8601 UTC only.
- **D-37 Markers** (Phase 10 mechanism, 10 D-44):
  - `UnverifiedMark` (`data-testid="unverified-marker"`) appears next to:
    - VI answers with `language_review == "unverified"`;
    - VI backend texts listed in `unverified_keys`;
    - VI suggested questions with `unverified`.
  - The persistent VI notice is Phase 10's `LanguageReviewNotice` (`lang-review-notice`), driven by `i18n/review.ts` `VI_REVIEW`.
  - The state is derived only from the review record (§P).
  - VI PDFs print `report.language_review_note` in the header unless the snapshot's `language_review == "reviewed"`.

### I. Report snapshot, identity, persistence (RPT-02; R-17, R-18)
- **D-38 `ReportSnapshot` (`report-snapshot/1.0`).** Pydantic, `extra="forbid"`, frozen, in `src/ai/wsi_ai/reporting/snapshot.py`. It is torch-free and weasyprint-free, and holds no timestamps of its own, no paths and no raw LLM output. Fields:
  - `schema_version`, `language`, `synthetic`, `honesty_level`, `model_provenance`, `language_review`;
  - `texts{safety_texts: "ver@sha12", report_ui: "ver@sha12", resolved: {key: text}}` — only the keys the template uses, so the PDF text is frozen in the snapshot;
  - `slide{slide_id, slide_version_short (sha256(slide_version)[:12]), level0_width, level0_height, mpp_x, mpp_y, vendor}`;
  - `inference{inference_id, pipeline_version, extraction_id, model_id, model_version, model_weights_sha256_12, encoder_ids[], feature_cache_ids[], created_at}`. Single-encoder results normalise `encoder_id` into a one-item list;
  - `screening`: the Phase 10 `screening/1` projection for the report language (10 D-21: predicted class and display names, class list, per-class `confidence` and `confidence_kind`, scope text or note, card honesty level), plus `model_confidence{value, calibrated}` taken from `wsi_ai.inference.results.model_confidence(result)` (R-30). Report code never reads `calibrated*` keys itself; a test asserts the two agree. Confidences stay numbers here; they become strings only in the template through D-36;
  - `model_card` (the Phase 10 `model_card.summary` fields);
  - `heatmap{available, layer:"attention", norm:"rank", top_pct:100, renderer_version, legend_stops[9], stats{effective_patches, top10_mass}}` (10 D-06 `legend`, `concentration`);
  - `top_patches[≤ WSI_REPORT_TOP_K] {rank, patch_index, x_level0, y_level0, width_level0, height_level0, attention, rank_pct}`;
  - `insight{included, insight_id, unavailable_reason: llm_unavailable|index_unavailable|not_generated|null, answer: AnswerContract|null}`;
  - `qa[{qa_id, turn_index, question_text, suggested_key, answer}]`;
  - `references[{n, cited, fixture, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, citation_text (= attribution.citation), url, licence_id, licence_label, language, credit_line, translation_notice, no_endorsement, as_at}]`;
  - `provenance{llm_provider, llm_model, llm_model_digest, prompt_set_version, ruleset_version, router_version, glossary_version, texts_versions, index_id (= answer provenance.index_version), kg_version, embedding_model, renderer:"weasyprint", renderer_version (importlib.metadata, no import; null when not installed), template_sha256, fonts_manifest_sha256, app_version, git_commit}`;
  - `acknowledgements{tcga_acknowledgement, gdc_citation}`, copied verbatim at build time from `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` (R-39; never from YAML, never retyped).
- **D-39 Identity.**
  - `canonical_json = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` over NFC strings.
  - `content_sha256 = sha256(canonical_json(snapshot.model_dump(mode="json")))`.
  - `report_id = "rep_" + sha256(b"report/1.0|" + content_sha256.encode()).hexdigest()[:16]`.
  - The "generated at" shown in the PDF is the row's `created_at`, which is not hashed.
- **D-40 Report-global citations.** `references.renumber_citations(insight, qa) -> (answers', references)` (the name Phase 17 C4 calls) merges evidence by `(chunk_id, source_id, source_version)` in first-appearance order: insight first, then Q&A by `turn_index`. It rewrites `cite` numbers in **copies** of the answers. Uncited fallback sources get numbers too, with `cited:false`. The web keeps per-answer numbering; parity ignores the markers (D-62).
- **D-41 `ReportService.create_report(inference_id, req)`:**
  1. Validate IDs → 404 `inference_not_found`.
  2. Resolve a completed inference with Phase 10's `AnalysisService.require_fresh_inference(id)` (10 D-08), as 14 D-28 step 1 does; Phase 14's `resolve_inference(id) -> (slide_id, result)` is used only if the Phase 10 helper is absent.
  3. Check staleness → 409 `stale_inference` (inside the Phase 10 helper).
  4. **Pipeline-version gate (R-47; XR-07)** → 409 `inference_pipeline_stale`: `require_current_pipeline(result, test_mode=<the settings-derived value of 14 D-28>)` (D-05i). This is the same position as in Phase 14's insight path (14 D-28: freshness → pipeline gate → synthetic refusal → registry). The gate runs **before** selection, snapshot building and the existing-row lookup, so a refused inference gets no new row, no directory, no job, no cache-hit 200 for an identical earlier report, and no resubmission of a `failed` row. GET, list, PDF download and delete of existing reports stay allowed (read-only history).
  5. Synthetic model and not `allow_synthetic_models` (`config.py:67-68`) → 409 `synthetic_model_refused`.
  6. The model is not in the registry → 404 `model_unavailable` (`model_registry.py:88-94`).
  7. Selection → 422 `invalid_report_selection`:
     - `insight_id` given: it must be a completed insight of this inference and language;
     - omitted: the completed `is_current` insight, else `unavailable_reason` from the cached status (`llm_unavailable`/`index_unavailable`) or `not_generated`;
     - `qa_ids: null` → all completed turns (cap `WSI_REPORT_MAX_QA_PAIRS` = 30); `[]` → none; given → completed turns of that conversation only;
     - failed turns are never included;
     - **insight/answer reuse is bound to the gated inference:** every included answer must have `provenance.inference_id == inference_id`, else 422. Because the `inference_id` hashes `INFERENCE_PIPELINE_VERSION` (`results.py:28-31`), step 4 therefore also covers every reused insight and answer; no answer from another pipeline version can enter a report.
  8. Build the snapshot → `report_id`.
  9. Existing row:
     - `completed` with its PDF present → 200;
     - `queued`/`running` with an active job → 202, same job;
     - `failed` → reset to `queued` and resubmit → 202.
  10. Otherwise write `report.json` (tmp dir + `atomic_publish_dir`, `patch_manifest.py:149-157`), insert the row as `queued`, then `jobs.submit("report_pdf", slide_id, dedup_key=report_id, spec)` and store `job_id` → 202.

  Answers are read through Phase 14's `FileAnswerCache(answer_cache_root(processed_dir, slide_id)).read_answer(answer_id, expected_sha256=…)` (`wsi_ai/workers/answer_cache.py`, 14 D-24; `expected_sha256` is the stored `answer_sha256` column of the insight row or `qa_turns` row, 14 D-22) followed by `AnswerContract.model_validate`; a miss or mismatch → 422 `invalid_report_selection`. The LLM and index state never block a report; the pipeline-version gate does.
- **D-42 `reports` table** — created by migration 2, because Phase 14 creates none (14 D-21):
  ```sql
  CREATE TABLE reports (report_id TEXT PRIMARY KEY, inference_id TEXT NOT NULL, slide_id TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en','vi')), content_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')), stage TEXT, job_id TEXT,
    insight_id TEXT, insight_included INTEGER NOT NULL DEFAULT 0, qa_count INTEGER NOT NULL DEFAULT 0,
    synthetic INTEGER NOT NULL DEFAULT 0, honesty_level TEXT NOT NULL,
    pages INTEGER, pdf_bytes INTEGER, pdf_sha256 TEXT, render_ms INTEGER, renderer TEXT,
    error_code TEXT, error_message TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT);
  CREATE INDEX idx_reports_inf ON reports (inference_id, language, created_at);
  ```
  - `(2, SCHEMA_V2_REPORTS)` is appended to Phase 14's `MIGRATIONS` and applied under `PRAGMA user_version` 1 → 2 inside `BEGIN IMMEDIATE`, idempotently; v1 rows stay intact. No question text and no path is stored (R-18).
  - DAO on `AssistantStore`: `insert_report(row)`, `get_report(report_id)`, `list_reports(inference_id, language=None, limit=50)`, `set_report_status(report_id, status, *, stage=None, job_id=None, error_code=None, error_message=None)`, `complete_report(report_id, *, pages, pdf_bytes, pdf_sha256, render_ms, renderer)`, `delete_report(report_id)`.
- **D-43 Files** under `data/processed/<slide_id>/reports/<report_id>/` (R-03):
  - `report.json` = `{"schema_version":"report-file/1.0", report_id, content_sha256, content: <snapshot>}`, written by the API;
  - `report.pdf` and `render.json`, written by the worker with file-level `os.replace` from `*.tmp-<rand8>`. The PDF goes first and the row update last, so `report.json` is never removed;
  - `render.json` = `{renderer, renderer_version, render_ms, image_ms, pages, pdf_bytes, pdf_sha256, peak_rss_mb, fonts_manifest_sha256}`, with no paths.
- **D-44 Reconciliation on GET.** A non-terminal row whose job failed or crashed (`worker_crashed`, `job_service.py:151-154`) or is missing is marked `failed` with the job's code. A `queued` row with `job_id NULL` is left alone for 60 s (the window between insert and submit). Failed rows are never served as reports.

### J. PDF renderer (RPT-01; R-20; REPORT-UI §6)
- **D-45 Package `src/ai/wsi_ai/reporting/`.**
  - `__init__.py` has no imports.
  - API-safe modules: `snapshot.py`, `references.py`, `formatting.py`, `text_parity.py`, `pdf_checks.py` (imports `wsi_ai.privacy`), `paths.py` (`report_dir(processed_dir, slide_id, report_id)` with a containment check).
  - Worker-only modules: `fonts.py`, `fetcher.py`, `assets.py` (Pillow, openslide, Phase 10 heatmap), `renderer.py` (Protocol + selection), `render_weasy.py` (imports weasyprint lazily, inside `render()`), `job.py`.
  - Templates: `templates/report.html.j2`, `templates/report.css`. Fonts: `fonts/`.
  - `src/ai/pyproject.toml`: `report = ["weasyprint>=70,<71", "jinja2>=3.1"]`; `[tool.setuptools.package-data]` adds `"wsi_ai.reporting" = ["templates/*", "fonts/*"]` (merged with Phase 13's entry). `src/backend/pyproject.toml` depends on `wsi-ai[ml,rag,report]`.
- **D-46 Interface.** `class ReportRenderer(Protocol): renderer_id: str; def render(self, doc: ReportSnapshot, assets: ReportAssets, meta: ReportMeta) -> RenderedPdf`.
  - `ReportMeta(report_id, created_at_utc)`; `RenderedPdf(pdf_bytes: bytes, pages: int, render_ms: int)`.
  - Only `WeasyPrintRenderer` is built. ReportLab is documented as the fallback (R-20).
  - `WSI_REPORT_RENDERER` other than `weasyprint` → `ConfigError` at startup.
- **D-47 Template.**
  - Environment: `Environment(loader=FileSystemLoader(templates_dir), autoescape=True, undefined=StrictUndefined)`.
  - `<html lang="{{language}}">`; `<title>AI Screening Support Report</title>` in every language, so `pdfinfo` Title matches exactly.
  - Sections, each with `data-section`, in the RPT-01 order:
    1. header: title (VI adds the EN `report.subtitle_en`), badge, `report_id`, generated-at UTC, language, the language-review note, the Phase 13 `banner`;
    2. slide overview: original | heatmap side by side, CSS legend. The heatmap figure's caption is the safety text `heatmap_caption` ("Attention map — association, not localisation."; R-19, 10 D-45), the same key as the viewer HUD and overview thumbnail. `heatmap_note` follows as the explanatory paragraph, then the concentration statistic (`top10_mass` through the D-36 `percent` filter);
    3. top-k patches: a 4×2 grid with rank and level-0 coordinates;
    4. screening output: model-predicted subtype, fixed class list, scope, "model confidence (not severity)" (headline from `model_confidence`, per-class from `screening/1`, every value rendered by the D-36 `percent` filter), calibrated tag; model-card summary; honesty badge;
    5. AI Insight: blocks rendered like the web (contract order, D-12 rule), with `[n]` markers and badges, or the `report.insight_unavailable.*` text;
    6. Q&A as "User question" / "AI reply" pairs;
    7. references (source language, `lang` attribute, `cited:false` items under `report.references.not_cited`, fixture items with `evidence.fixture_warning`);
    8. provenance appendix, then the data acknowledgement — `acknowledgements.tcga_acknowledgement` and `acknowledgements.gdc_citation` verbatim, always (R-39; synthetic results are marked by the watermark) — then site-level statements for the cited publishers (`about.*`);
    9. Phase 13 `closing_statement`.
  - Never included: paths, host names, raw output, slide file names, `display_name`, TCGA barcodes or GDC UUIDs (R-27).
- **D-48 CSS.**
  - `@page {size: A4; margin: 18mm 16mm 24mm}`.
  - `@bottom-center {content: string(data_line) "\A" string(page_label) " " counter(page) " " string(of_label) " " counter(pages) " · " string(report_id) " · " string(not_dx); white-space: pre-wrap}` in small type. The first line is the R-39 footer data line (`TCGA_ACKNOWLEDGEMENT` verbatim); the second reads "Page X of Y · rep_… · Not for diagnostic use" in EN and uses the VI texts in VI.
  - The strings are set by `string-set: <name> attr(data-<name>)` on `<body>` attributes (Jinja-autoescaped), so no text is interpolated into CSS and no hidden text reaches pdftotext. Task C1 verifies `attr()` in `string-set` and the `\A` break in a margin box on the installed 70.x; if either fails, the fallback is `content()` from visible header elements (UNVERIFIED).
  - Synthetic: the Phase 13 `synthetic_watermark` text prints horizontally in `@top-center` on every page, next to the in-flow `synthetic` callouts. There is no 45° overlay, because pdftotext extracts rotated glyphs unreliably and D-61 checks the watermark per page.
  - `font-family: "Noto Sans"`, IDs in `"Noto Sans Mono"`, `hyphens: manual`, `font-variant-ligatures: none`, left-aligned, `break-inside: avoid` on blocks. No glyphs outside Noto.
- **D-49 Fonts.**
  - Vendor `NotoSans-{Regular,Bold,Italic,BoldItalic}.ttf` and `NotoSansMono-Regular.ttf`, copied from the system package `fonts-noto-core 20201225-2`. Measured sha256 prefixes (re-checked 2026-09-29): Regular `89c3c497`, Bold `e83493c9`, Italic `5d7618dd`, BoldItalic `4315b26e`, Mono `6b692c4b`; 2,603,336 B in total.
  - Add `OFL.txt` (the OFL-1.1 text from `/usr/share/doc/fonts-noto-core/copyright`) and `fonts.sha256` (sha256sum format).
  - `fonts.verify_fonts() -> FontSet` raises `FontIntegrityError` on any mismatch. There is no system-font fallback.
  - `fonts.font_face_css(font_set)` builds the `@font-face` rules as `data:font/ttf;base64,…` in Python, passed as a separate `CSS(string=…)`.
- **D-50 Fetcher.** `make_url_fetcher()` serves only `data:` URLs (delegating to WeasyPrint's default fetcher for them). Any other scheme — `file:`, `http(s):`, relative — raises `ReportAssetRefusedError`, logged without the URL query. Input is `HTML(string=…, base_url=None, url_fetcher=…)`. The v70 fetcher/`write_pdf` signatures are **UNVERIFIED**: task C1 probes the installed 70.x and reads `fetcher_api` from Phase 4's `experiments/benchmarks/weasyprint_vi.json` (04 D-37) before any template work.
- **D-51 Assets.** `assets.render_report_assets(snapshot, *, slide_path, extraction_dir, inference_dir, overview_max_px, top_k) -> ReportAssets`, called in the worker with its own OpenSlide handle (ADR-13):
  - overview original and heatmap composite through Phase 10's `wsi_ai.visualization.heatmap` (`render_rgba` → `compose_overview(thumbnail, level0_size, grid, rgba, alpha=0.5, watermark=<synthetic_watermark or None>)`, 10 D-06), long side ≤ `WSI_REPORT_OVERVIEW_MAX_PX` (1600), JPEG q85;
  - top-k tiles through `load_patch_manifest(extraction_dir).patch_record(i)` (`patch_manifest.py:272,305`) and `read_patch(osr, record, config)` (`patch_extraction.py:263`; numpy/PIL only), 256 px, JPEG q85;
  - everything is passed as `data:image/jpeg;base64,…`.

### K. `report_pdf` job (kind registered by Phase 14; runner from here)
- **D-52 Runner.** `wsi_ai.reporting.job:run_report_pdf_job(spec: dict, progress) -> dict`, dispatched by Phase 14's registry (`runner(spec, progress)`, which replaces `analysis_worker.py:52-57`, 14 D-09).
  - Spec: `{kind_version: 1, report_id, slide_id, inference_id, slide_path, expected_slide_version, processed_dir, extraction_dir, assistant_db, top_k, overview_max_px, pipeline_test_mode}`. These are internal paths; `JobInfo` never exposes the spec.
  - `dedup_key = report_id`, lane `cpu`, priority 10 (R-02).
- **D-53 Stages**, reported as `(stage, i, 5)` through `ThrottledProgress` (`analysis_worker.py:34-49`) and mirrored into the row's `stage`; the UI labels them with chrome keys `report.ui.stage.*`:
  1. `loading_snapshot`: re-hash `content`; a mismatch → `report_snapshot_invalid`. Then the R-47 re-check: `require_current_pipeline({"model_provenance": snapshot.model_provenance, "pipeline_version": snapshot.inference.pipeline_version}, test_mode=spec["pipeline_test_mode"])` (D-05i). A stale result fails the job with `inference_pipeline_stale`, and nothing is published. This guards jobs queued before a code upgrade that bumped the version. The spec gains `pipeline_test_mode: bool`, which the API sets from the same settings-derived value it used at D-41 step 4.
  2. `rendering_images`: checks `slide_file_version` (`slide_identity.py:32`) against the spec first → `stale_inference`.
  3. `rendering_pdf`.
  4. `verifying`: `%PDF-` header, pages > 0, sha256.
  5. `publishing`: files, then `complete_report`.

  Result: `{report_id, pages, pdf_bytes, pdf_sha256, render_ms}`. `peak_rss_mb` comes from `resource.getrusage`.
- **D-54 Worker errors** carry an `error_code` class attribute (14 D-10/D-11 protocol): `report_renderer_unavailable` (Phase 14; weasyprint missing, reported honestly), `report_font_integrity`, `report_asset_refused`, `report_render_failed`, `report_snapshot_invalid`, and the reused `stale_inference` and `inference_pipeline_stale` (registered by Phase 14 in `KNOWN_ERROR_CODES`, 14 D-10/D-28; not re-added here). Each gets a fixed EN `PUBLIC_MESSAGES` entry. The row is set to `failed` with the same code.
- **D-55 Torch-free.** This relies on Phase 14's `sys.modules`-guarded CUDA release, which replaces `analysis_worker.py:200-206`: `release_cuda_memory` imports torch (`runtime/device.py:121-128`). `test_report_pdf_job_subprocess_torch_free` asserts the worker log line `job_finished … torch_loaded=False` (14 D-12).

### L. Report API (RPT-02)
- **D-56 Routes** in `src/backend/app/api/routes/reports.py`, included after `main.py:92-96`:
  - `POST /api/inference/{inference_id}/reports` → 202 `ReportInfo` (with job), or 200 when completed;
  - `GET /api/reports/{report_id}`;
  - `GET /api/reports/{report_id}/pdf` → `FileResponse` `application/pdf`, or 409 `report_not_ready`;
  - `GET /api/inference/{inference_id}/reports?lang=` → newest first, ≤ 50;
  - `DELETE /api/reports/{report_id}` → 204, removes the row and the directory; 409 `report_busy` while its job is active.

  `ReportService(settings, analysis_service, job_service, assistant_store, status_service)` is wired in the lifespan after `AnalysisService` (`main.py:70`) and Phase 14's store, with `get_report_service` in `deps.py` (the `:40-41` pattern). DELETE in CORS (`main.py:89`) is Phase 14's; add it if missing.
- **D-57 Schemas** in `src/backend/app/schemas/reports.py`, all with `extra="forbid"`:
  - `ReportCreateRequest {language: Literal["en","vi"]; insight_id: str|None = None; qa_ids: list[str]|None = None (max 30)}`.
  - `ReportInfo {report_id, inference_id, slide_id, language, status, stage, job: JobInfo|None, pages, pdf_bytes, pdf_sha256, content_sha256, synthetic, honesty_level, insight_included, qa_count, created_at, finished_at, error: {code, message}|None, download_url: str|None}`. `download_url` is the API path `/api/reports/{id}/pdf`, never a filesystem path.
- **D-58 Errors** in `app/errors.py`, following the `WsiError` pattern (`:23-31`) and appended after `:131` (after Phase 14's classes):
  - new: `ReportNotFoundError` `report_not_found` 404 (also for a malformed `rep_`); `ReportNotReadyError` `report_not_ready` 409; `ReportBusyError` `report_busy` 409; `InvalidReportSelectionError` `invalid_report_selection` 422;
  - reused: `InferenceNotFoundError` (`:124-126`), `ModelUnavailableError` (`:109-111`), Phase 10 `stale_inference`, Phase 14 `synthetic_model_refused` and Phase 14's `InferencePipelineStaleError` (`inference_pipeline_stale`, 409; 14 D-28). Phase 15 adds no pipeline error class of its own.
- **D-59 PDF response.**
  - `Content-Disposition: attachment; filename="AI-Screening-Support-Report_{report_id}.pdf"`, built from the validated ID only.
  - `Cache-Control: private, max-age=3600`; `X-Content-Type-Options: nosniff`.
  - The path is resolved from the IDs and asserted `is_relative_to(processed_dir)`.
- **Settings** in `app/core/config.py`, after Phase 14's assistant block:

  | Field | Env | Default |
  |---|---|---|
  | `report_max_qa_pairs` | `WSI_REPORT_MAX_QA_PAIRS` | 30 |
  | `report_overview_max_px` | `WSI_REPORT_OVERVIEW_MAX_PX` | 1600 |
  | `report_top_k` | `WSI_REPORT_TOP_K` | 8 |
  | `report_renderer` | `WSI_REPORT_RENDERER` | `"weasyprint"` |

  The user adds these to `.env.example` (an agent deny rule blocks that file). Every test uses Phase 14's R-40 Settings builder (all data directories in tmp) and its autouse guard on the real `data/assistant/*.sqlite3` and `data/jobs/*`.

### M. Report UI (RPT-02)
- **D-60 `ReportPanel`** (`data-testid="report-panel"`):
  - a language select (default: the UI language) and one checkbox per completed Q&A turn of that language's conversation (default all; REPORT-UI §6.4 item 8);
  - "Create AI Screening Support Report (PDF)" (`report-create`) → POST → poll `GET /reports/{id}` every 1 s, showing the D-53 stage label → `<a href={download_url} download data-testid="report-download">`;
  - history (`report-history`): created_at, language, pages, size, status, honesty level, download, and delete with a two-step confirm;
  - disabled reasons from §G, where only reasons 1–5 disable it; a stale inference (reason 3) or a pipeline-stale inference (reason 5, a 409 `inference_pipeline_stale` from `report-create`) keeps its history read-only: download and delete work, create is disabled with the reason line.

### N. PDF checks and measurement (RPT-03)
- **D-61 `pdf_checks.py`**: `pdf_text(path, page=None)` (`pdftotext -enc UTF-8 [-f i -l i]`), `pdf_fonts(path) -> list[FontRow]`, `pdf_info(path)`, and `check_report_pdf(path, report_file: dict, *, extra_expected=()) -> dict[str, bool]`, where language, `report_id`, `synthetic` and the expected strings all come from the `report.json` content. CLI: `python -m wsi_ai.reporting.pdf_checks check PDF --report-json REPORT_JSON [--expect TEXT]…`, which prints JSON and exits non-zero on any false; Playwright and Phase 17 use it. Tests skip with a reason when `/usr/bin/pdftotext` is missing (poppler 24.02 is present). Checks:
  - `pdfinfo` Title == "AI Screening Support Report";
  - the text contains the banner, the closing statement, `report_id`, every section heading in order, every printed Q&A question with the `report.qa.*` labels, every reference `citation_text`, at least one `[n]` marker when the insight cites, and `tcga_acknowledgement` + `gdc_citation` in the appendix (RPT-03, R-39, ROADMAP criterion 3);
  - the `heatmap_caption` text is present when the heatmap is available (R-19);
  - the headline and per-class confidence strings equal `format_confidence_percent(value, language)` for the snapshot values (R-44), and no two-decimal probability rendering such as `0.87`/`0,87` appears in the screening section;
  - `extra_expected` holds the VI probe "Ung thư biểu mô tế bào vảy — ệ ở ữ ỹ Đ" (REPORT-UI §9.2): it sits in a Q&A question of `snapshot_vi.json`, and the E2E VI flow asks it;
  - every pdffonts row is `NotoSans*`/`NotoSansMono*` with emb, sub and uni all yes;
  - leaks: `wsi_ai.privacy` `PATH_LIKE`, `TCGA_BARCODE` and `GDC_UUID` (R-28) find nothing in the text or the `pdfinfo` output, and `INTERNAL_ID` is applied with the `job` prefix only (the appendix prints opaque `inf_`/`slide_`/`ext_`/`feat_` provenance IDs by design). The raw PDF bytes get only literal searches for `file:` and the resolved repo root, home, data and processed directories, since regexes on compressed streams give false positives;
  - on every page (`-f i -l i`): both footer lines (data line and page line), and the watermark iff synthetic;
  - no "Diagnosis Report" and no "Detected Disease" (P9).

  Every containment check runs on the D-62 normalised, footer-stripped text, so line wraps never cause false failures.
- **D-62 Parity.** `text_parity.flatten_answer_text(answer)` (Python) and `flattenAnswerText` (TS) share one definition: block titles plus text segments in order, NFC, collapse whitespace, drop cite and model markers.
  - PDF side: per-page text minus both footer lines and the watermark string, joined, then `normalize_for_parity` (NFC, strip `\[(?:\d+(?:,\s*\d+)*|M)\]`, U+00AD, collapse whitespace).
  - Test: each block's flattened text from the D-06 fixtures occurs in the normalised PDF text. The vitest asserts `AnswerRenderer` `textContent` normalises to `flattenAnswerText`.
- **D-63 Benchmark.** `experiments/benchmarks/benchmark_report_render.py --runs 5 [--report-id rep_…] --out experiments/benchmarks/report_render.json`.
  - Records p50/max `render_ms`, `image_ms`, pages, bytes and `peak_rss_mb` for EN and VI.
  - Each row carries `honesty_level`: SYNTHETIC-TESTED for fixture snapshots, REAL-VERIFIED for a real TCGA report.
  - `--report-id` locates the report through `wsi_ai.runtime.paths` (R-25/R-42: absolute `WSI_*` env or repo root, never the CWD); fixture renders use a tmp directory.
  - **Committed JSON carries no internal IDs (R-43).** Rows are labelled by role (`fixture_en`, `fixture_vi`, `real_en`, `real_vi`) and hold aggregates only: no `rep_`/`inf_`/`slide_`/`job_` IDs, file names or paths. The script runs `scan_public_payload(obj, forbid_internal_ids=True)` before writing and refuses to write on a finding. A REAL-VERIFIED row also records `pipeline_version_current: true` (R-47).
  - Budget: ≤ 5 s for 5 pages (E, UNVERIFIED).

### O. E2E and accessibility (UI-04; REPORT-UI §9.3)
- **D-64 Harness.** It extends Phase 10's harness (10 D-51/D-52), which already routes both `vite preview` proxies through `WSI_API_PROXY_TARGET` (`vite.config.ts:13,22`), runs backend A (:8000 → :4173, project `clean`) and seeded backend B (:8001 → :4174, project `seeded`), and writes `WSI_E2E_FIXTURE_JSON`.
  - Every backend gets its own temp directories for **every** `WSI_*` data setting (R-40): the existing `WSI_DATA_DIR`, `WSI_PROCESSED_DIR`, `WSI_JOBS_DIR`, `WSI_MODELS_DIR`, `WSI_ENCODER_WEIGHTS_DIR` (`global.setup.ts:47-55`) plus `WSI_ASSISTANT_DIR`, `WSI_AUDIT_DB`, `WSI_INDEXES_DIR` and `WSI_KNOWLEDGE_DIR` (a temp copy). No run writes into the repo's `data/`.

    | Backend → preview | Project | Configuration | Specs |
    |---|---|---|---|
    | A :8000 → :4173 | `clean` | unseeded (Phase 10) | Phase 10's `viewer.spec.ts`, `screening-clean.spec.ts` |
    | B :8001 → :4174 | `seeded` | Phase 10 seed; `WSI_ALLOW_SYNTHETIC_MODELS=1`, `WSI_ALLOW_FAKE_LLM=1`, `WSI_LLM_PROVIDER=fake`, `WSI_LLM_FAKE_SCENARIO=e2e_mixed`, `WSI_RETRIEVER=fixture` | Phase 10's seeded specs + `assistant`, `report`, `a11y` |
    | C :8002 → :4175 | `llm-offline` | seed `--only sample`; `WSI_ALLOW_SYNTHETIC_MODELS=1`, `WSI_ALLOW_FAKE_LLM=1` (required by the fixture retriever, 14 D-19), `WSI_LLM_PROVIDER=ollama`, `WSI_OLLAMA_HOST=http://127.0.0.1:9`, `WSI_RETRIEVER=fixture` | `assistant-states.spec.ts` `grep: /@llm-offline/` |
    | D :8003 → :4176 | `index-missing` | seed `--only sample`; `WSI_ALLOW_SYNTHETIC_MODELS=1`, `WSI_ALLOW_FAKE_LLM=1`, fake LLM, `WSI_RETRIEVER=graphrag`, empty `WSI_INDEXES_DIR` | `assistant-states.spec.ts` `grep: /@index-missing/` |

  - Synthetic models are allowed on C and D, so reason 4 never masks the LLM/index reason under test.
  - Every seeded result is synthetic-provenance, and backend B also runs in test mode (fake LLM, fixture retriever), so the R-47 pipeline gate exempts it (14 D-28; watermarked). The E2E never seeds a TRAINED-ON-REAL model, because that would make synthetic output look real (10 D-36). The pipeline-stale UI state is therefore fault-injected with `page.route` (D-65); the backend path is covered by pytest (`test_reports_api.py`, Phase 14's tests).
  - `playwright.config.ts` keeps Phase 10's projects and adds the two new ones; `workers: 1` is kept. Assistant and report specs call `test.setTimeout(120_000)` (the global 45 s is at `playwright.config.ts:12`).
  - The setup logs the RSS of every process once.
  - Seeding reuses Phase 10's `src/backend/scripts/seed_e2e_fixture.py --root DIR` (one implementation; D-05h adds `--only` and `processed_dir`). It never imports torch.
- **D-65 Specs.**
  - `assistant.spec.ts` (5 tests):
    - generate → stages → chips → drawer with the fixture badge → Esc returns focus;
    - the two paper questions from suggestions → cited answers;
    - dosage → immediate "Out of scope"; "I am coughing up blood" → emergency callout first; a paper question plus `E2E-REPAIR` → "Safety-edited";
    - VI toggle → `<html lang="vi">`, answer `lang=vi`, evidence `lang=en` plus the original-language note and `unverified-marker` tags; the VI probe question is asked here;
    - **pipeline-stale (R-47; XR-07):** first a report is created normally on `sample.tif`, so history exists. Then `page.route` fulfils `POST **/inference/*/reports`, `POST **/inference/*/insight` and `POST **/inference/*/followups` with 409 `{error: {code: "inference_pipeline_stale", …}}`. Clicking `report-create` shows `assistant-disabled-reason` with the `assistant.reason.inference_pipeline_stale` text; `insight-generate`, Ask and `report-create` become disabled; the earlier report in `report-history` still downloads; and no further POST is sent. Switching to another slide clears the state. This covers UI state only (fault-injected, like 10 D-36).
  - `assistant-states.spec.ts`: `@llm-offline` and `@index-missing` each show disabled insight/Q&A with the reason text while the PDF stays allowed.
  - `report.spec.ts` (EN + VI): create → `page.waitForEvent("download")` → `execFileSync(VENV_PY, ["-m","wsi_ai.reporting.pdf_checks","check", pdf, "--report-json", <B processed_dir>/<slide_id>/reports/<report_id>/report.json])` exits 0 with all checks true.
  - `a11y.spec.ts`: four states.
- **D-66 axe.**
  - devDependencies `axe-core@4.13.0` and `@axe-core/playwright@4.13.0` (MPL-2.0).
  - vitest: `axe.run(container, {rules: {"color-contrast": {enabled: false}}})` → zero violations.
  - Playwright: `new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).include('[data-testid="assistant-section"]').exclude(".openseadragon-canvas")` → zero violations in four states: insight rendered, drawer open (this state adds `.include('[data-testid="evidence-drawer"]')`; an include that matches nothing is never passed), chat with badges, report history.
  - A full-page scan is logged but not gating. It will flag the known unlabelled `<select>`s at `AnalysisPanel.tsx:169,244`; add them to TODO.
  - A manual keyboard-only pass is recorded in `15-UAT.md`.

### P. Vietnamese review gate (UI-05; R-21; Q-F)
- **D-67 Scope file** `experiments/i18n/vi_review_scope.yaml`:
  - `src/frontend/src/i18n/vi.ts`;
  - `src/ai/wsi_ai/generation/texts/{safety_texts.v1,report_ui.v1,assistant_ui.v1,suggested_questions.v1}.vi.yaml` (names per 13 D-42; the VI entries, including class display names and fixed blocks);
  - `knowledge/glossary/nsclc_terms.en-vi.yaml` (13 D-24).
- **D-68 Packet.**
  - `cd src/frontend && npx vite-node scripts/export-i18n.ts --out ../../data/reviews/i18n_export.json` (the `vite-node` bin is present as a vitest dependency).
  - Then `experiments/i18n/build_vi_review_packet.py --scope … --frontend-export … --out data/reviews/vi_review_packet_v1/` writes `packet.md` and `packet.csv` with the columns `item_id, file, key, context, en, vi_current, verdict(ok|change|reject), vi_proposed, note`.
  - `data/reviews/` needs Phase 4 HYG-01 (`data/*` ignored); today it is **not** ignored (checked with `git check-ignore`, 2026-09-29).
- **D-69 Record.** After the returned CSV is applied, write `knowledge/reviews/language/vi_wording_v1.yaml`:
  - `schema: vi-review/1.0`, `reviewer{display, qualification}`, `reviewed_at`, `packet_sha256`, `counts{ok, changed, rejected}`, `scope[{path, sha256_after}]`.
  - Each scoped YAML flips to `review_status: reviewed` with `review_record` pointing at the record (13 D-42 header); Phase 10's `review.ts` `VI_REVIEW` becomes the record-derived status (10 D-44). The versions bump under Phase 13's pin rule (13 D-64: `texts`, `glossary`, `version_pins.json`), which intentionally gives new `ins_`/`ans_` IDs.
  - `src/ai/tests/test_vi_review_record.py`:
    - record present → every scoped file's sha256 equals `sha256_after` and every marker is reviewed;
    - record absent → every marker is unverified.
  - A later VI edit therefore fails CI until it is re-reviewed.
- **D-70 Closure.** UI-05 is REAL-VERIFIED only with the record and a green hash test. Otherwise UI-05 is BLOCKED, the markers stay, and **the phase is not closed** (ROADMAP criterion 4).

### Q. Security and privacy (ASVS L1; `security_enforcement` on)
- **D-71**
  - XSS impossible by construction (D-03, D-12, D-15).
  - PDF injection blocked by autoescape plus the `data:`-only fetcher. A test puts `<img src=file:///etc/passwd>` into a question and an evidence title of a fixture snapshot (bypassing the sanitiser, which would map `<`) and asserts it renders literally.
  - Path traversal blocked by ID regexes plus the containment check (D-59).
  - Limits: 500 characters, 30 turns, 30 PDF pairs.
  - No raw output, paths, hosts or PIDs in any response: an anchored schema-name walk (`^(raw.*|.*_raw|spec|path|.*_path|host|pid)$`) plus `wsi_ai.privacy.scan_public_payload` over every report response body (R-28); `download_url` is exempted by name and asserted to equal `/api/reports/{report_id}/pdf`.
  - Questions stay local: report code logs IDs and stages only, and only turns the user ticked are printed.

### Claude's Discretion
- CSS layout, spacing, badge styling and drawer animation within the tokens. Noto-covered glyphs only.
- Process orchestration inside `global.setup.ts`, as long as the four D-64 configurations exist and Phase 10's specs are unchanged by this phase.
- Whether Ask stays enabled for router-only questions while the LLM is down (default: disabled, D-31).
- Jinja macro split, internal DAO helpers, and whether the PDF includes the least-attended row (default: no).
- EN chrome wording. VI wording is subject to UI-05.
</decisions>

<plan_breakdown>
## Plan Breakdown

Waves are per plan (R-37): 15-01 → 15-02 → 15-03. No plan is split across waves.

**Gates (XR-17; R-47).** Every `depends_on` below is a hard code prerequisite, and each is reachable in the scheduling graph. Transitive edges are not repeated: 05-04, 11-04 and 12-02 are reached through 14-01/14-02, and 07-03 also through 10-01. The only **real-data gate** is 15-03 task H together with every REAL-VERIFIED row: it needs 09-02 merged and the real inference re-run afterwards (R-47), 07-03 complete, and the runtime prerequisites of an active real index and the digest-pinned Qwen (04-03 via 14-03). All synthetic development — 15-01, 15-02, and 15-03 tasks A–G, I and J — proceeds before 09-02. Its fixtures are synthetic, watermarked and test-mode only, so the R-47 gate exempts them. The ROADMAP records 09-02 as a partial-phase gate of Phase 15 (orchestrator).

### 15-01: AnswerRenderer + CitationChip + EvidenceDrawer + Insight generation UX
- **Objective:** A cited, attribution-correct, XSS-proof AI Insight that the user starts and that polls honestly.
- **Requirements:** UI-01, UI-02; the vitest/axe part of UI-04.
- **depends_on:** 10-01 (screening/card endpoints), 10-02 (`ScreeningTab` `assistantSlot`, i18n core, `format.ts`, `useSafetyTexts`, `UnverifiedMark`, `LanguageReviewNotice`), 10-03 (string migration complete, so `en.ts`/`vi.ts` are stable), 13-04 (`AnswerContract`, schema snapshot, text-set loader), 14-02 (insight routes, `TEXT_SETS`, the 409 `inference_pipeline_stale` code), 14-03 (`types.ts`, `assistantApi.ts`, `AssistantStatusPanel`, api exports). All hard; no real-data gate.
- **Files:**
  - create `features/assistant/{ids,parseAnswer,answerModel,availability,texts,usePoll,useAssistantStatus,useInsight}.ts`, `{AnswerRenderer,CitationChip,SourcesList,OutcomeBadge,EvidenceDrawer,EvidenceDrawerContext,InsightPanel,AboutLicences,AssistantSection}.tsx`, `__fixtures__/answers/*.json`, and the tests;
  - create `styles/assistant.css`, `src/ai/wsi_ai/generation/texts/report_ui.v1.{en,vi}.yaml`, `src/ai/tests/test_report_ui_texts.py`, `src/ai/tests/fixtures/reporting/render_order_cases.json`, `src/backend/tests/test_answer_contract_fixtures.py`;
  - modify `features/assistant/types.ts` and `services/assistantApi.ts` (Phase 14 seams), `App.tsx` (provider), Phase 10's `ScreeningTab` host (`assistantSlot`), `i18n/{en,vi}.ts`, `main.tsx` (css), `package.json` (`axe-core`), `services/api.ts` only if 14-03 did not export the helpers, and the D-05 a/b/e/f owner modules with their tests.
- **Tasks:**
  1. Task 0 seam audit (D-01) + `types.ts`/`assistantApi.ts`/`parseAnswer.ts` + fixtures. *Verify:* `tsc`, `test_answer_contract_fixtures.py`, `parseAnswer.test.ts`, `contractKeys.test.ts`.
  2. Pure helpers and availability. *Verify:* `answerModel.test.ts`, `availability.test.ts`.
  3. AnswerRenderer, chips, SourcesList, OutcomeBadge, `noUnsafeHtml`. *Verify:* component tests.
  4. Drawer and attribution (D-05f if needed). *Verify:* `EvidenceDrawer.test.tsx`.
  5. `report_ui` YAML + `TEXT_SETS` append (D-05a/b); i18n chrome; InsightPanel; AssistantSection in the slot; status prop (D-05e). *Verify:* `InsightPanel.test.tsx`, `test_report_ui_texts.py`, the Phase 14 route test.
  6. `axe-core` (approved) and a11y tests.
- **Tests:**
  - `answerModel.test.ts`: `merges adjacent cites`, `flatten strips cites and cite_model, NFC, collapses whitespace`, `hoist follows render_order_cases (synthetic first, then emergency; insight urgent block untouched)`, `findInvalidCites flags missing numbers`, `badgesFor: crisis and urgent_template beat out_of_scope; repaired; fallback; synthetic added`.
  - `parseAnswer.test.ts`: `accepts every fixture`, `drops raw_output_text and matched_excerpt`, `rejects unknown segment kind or variant`, `non-https url and licence.url become null`; `contractKeys.test.ts`: `every answer_contract.schema.json property is whitelisted`.
  - `availability.test.ts`: one case per D-31 reason (Phase 14 reason names), plus `busy_gpu queues but does not disable`, `report allowed with llm offline and index missing`, `inference_pipeline_stale from a 409 disables insight, qa and report and ranks after synthetic_refused`, `pipelineStale flag resets when the inference changes`.
  - `AnswerRenderer.test.tsx`: `text nodes and chips`, `img onerror rendered literally (no img element)`, `lang attribute`, `unknown cite plain text plus warn`, `raw fields never rendered`, `fallback has no chips`, `cite_model tag`, `textContent equals flattenAnswerText`.
  - `CitationChip.test.tsx`: `aria-label carries n, title, year`, `Enter and Space open item n`, `merged [1, 3] gives two buttons`.
  - `SourcesList.test.tsx`: `attribution.citation verbatim`, `uncited listed separately`, `click opens n`.
  - `EvidenceDrawer.test.tsx`: `opens at n and focuses heading`, `Esc returns focus to chip`, `snippet lang=en with original-language note in VI answer`, `https-only link with rel`, `javascript: url not a link`, `translation notice only in VI`, `credit line always`, `CDC no_endorsement shown`, `NHS as-at`, `withheld snippet shows grounding_only`, `fixture badge from evidence.fixture`, `KG breadcrumbs and retrieval signals`, `revoked source badge from chunk endpoint (index_version)`.
  - `InsightPanel.test.tsx` (StrictMode): `no POST on mount`, `insight_not_found 404 means none`, `current cached insight renders without POST`, `Generate posts once and polls to completion with stage and tokens and no %`, `200 renders immediately`, `repair attempt message`, `failed shows error_code plus Retry`, `provenance footer`, `disabled reasons`, `admin hint only from status.message.admin_hint`, `older-configuration note`, `EN insight after VI switch offers Generate in Tiếng Việt`, `synthetic watermark block`, `409 inference_pipeline_stale shows the reason, disables Generate and keeps the existing insight readable`.
  - `assistantApi.test.ts`: `bad ids rejected without fetch`, `error body maps to ApiError`, `insight (?language=)/qa/conversation URLs`, `answers pass through parseAnswer`.
  - `noUnsafeHtml.test.ts`; `a11y.assistant.test.tsx` (renderer, drawer, panel states: zero violations); `AssistantStatusPanel.test.tsx::uses injected status without polling`.
  - Python:
    - `test_answer_contract_fixtures.py::{test_frontend_fixtures_validate_against_answer_contract, test_extra_fields_fixture_rejected, test_fixture_sources_are_synthetic_fixture_prefixed}`;
    - `test_report_ui_texts.py::{test_header_and_key_parity_en_vi, test_vi_nfc_and_unverified, test_report_ui_texts_pass_rules_v1, test_no_duplicate_keys_across_text_sets, test_insight_identity_ignores_report_ui}`;
    - Phase 14 `test_assistant_api.py::test_safety_texts_include_report_ui_set`.
- **Verification:**
  - `cd src/frontend && npx vitest run src/features/assistant && npx vitest run && npx tsc --noEmit && npx vite build`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_answer_contract_fixtures.py tests/test_assistant_api.py -q && .venv/bin/python -m pytest`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_report_ui_texts.py -q && ../backend/.venv/bin/python -m pytest`
- **Done when:** in `npm run dev` against a fake-provider backend (`WSI_LLM_PROVIDER=fake WSI_RETRIEVER=fixture WSI_ALLOW_FAKE_LLM=1 WSI_ALLOW_SYNTHETIC_MODELS=true`, all data dirs in tmp), Generate shows stages, then cited sentences; a chip opens the drawer with correct attribution; Esc returns focus; all suites are green.
- **Wave:** 1.

### 15-02: QAChat (polling, suggested questions, badges, disabled matrix, history/delete)
- **Objective:** Safe, stateless follow-up Q&A with honest progress and badges.
- **Requirements:** UI-03; the vitest/axe part of UI-04.
- **depends_on:** 15-01 (renderer, types, availability, texts), 14-02 (follow-up, conversation and suggested-question routes). All hard; no real-data gate.
- **Files:** create `features/assistant/{QAChat,QuestionInput,SuggestedQuestions}.tsx`, `useConversation.ts` and their tests; modify `AssistantSection.tsx`, `assistantApi.ts`, `types.ts`, `OutcomeBadge.tsx` (rule expander), `i18n/{en,vi}.ts`, `assistant.css`.
- **Tasks:**
  1. `useConversation` (load per inference/language, submit, poll, delete, retry). *Verify:* hook tests with fake timers.
  2. QuestionInput (NFC counter, limits from the response, lock) and SuggestedQuestions (order, fill, `suggested_key`, unverified mark). *Verify:* component tests.
  3. QAChat composition (turns via AnswerRenderer, badges, `urgent_notice` first, notices, matrix, stale read-only, two-step delete). *Verify:* `QAChat.test.tsx`.
  4. a11y test.
- **Tests:**
  - `QAChat.test.tsx`: `paper questions first`, `suggestion fills input and records suggested_key`, `edited suggestion drops suggested_key`, `200 router answer immediate with Out of scope and no chips`, `urgent answer shows emergency badge and callout first`, `202 urgent_notice shown before the answer and replaced by it`, `crisis badge`, `202 polls every 1s to completion`, `stage in polite live region`, `input locked while active`, `repaired shows Safety-edited plus rule messages and no removed text`, `fallback shows Standard safety response and no chips`, `turn limit disables Ask`, `question_too_long and question_empty 422 shown inline`, `history switches with language`, `delete needs confirm then clears`, `turn_in_progress on delete shows error`, `failed turn Retry resubmits`, `stateless and storage notices`, `disabled for llm offline, index missing, synthetic prod`, `stale inference read-only`, `409 inference_pipeline_stale on submit disables Ask and keeps history readable and deletable`.
  - `QuestionInput.test.tsx`: `NFD paste counts as NFC`, `over limit blocks with error`, `empty disables`, `limits come from conversation.limits`.
  - `SuggestedQuestions.test.tsx`: `order preserved`, `VI unverified mark`.
  - `useConversation.test.ts`: `conversation_id null is empty history`, `poll stops on terminal`.
  - `OutcomeBadge.test.tsx`: `every badge pairs colour with backend text`, `rule expander lists message_key texts`.
  - `a11y.chat.test.tsx`: zero violations.
- **Verification:** `cd src/frontend && npx vitest run src/features/assistant && npx vitest run && npx tsc --noEmit && npx vite build`
- **Done when:** in the fake-backend dev run, the paper questions get cited answers; dosage is refused instantly; an emergency question starts with the callout; history survives a reload and deletes; all suites are green.
- **Wave:** 2.

### 15-03: `wsi_ai.reporting` (WeasyPrint, fonts, templates) + `report_pdf` job + report endpoints/history + PDF tests + E2E/a11y + VI review
- **Objective:** A bilingual, font-embedded, verifiable "AI Screening Support Report", the full E2E and axe gate, and the VI review gate.
- **Requirements:** RPT-01, RPT-02, RPT-03, UI-04, UI-05.
- **depends_on (hard):** 15-01, 15-02 (the E2E flows, a11y states and the frozen strings for the VI packet), 14-01 (registry dispatch, cpu lane, `errors.py`), 14-02 (`AssistantStore` `MIGRATIONS`, answer cache, `pipeline_gate.require_current_pipeline`), 14-03 (import guard), 13-04 (fake scenarios, texts, contract), 10-01 (`compose_overview`, `ScreeningService`, seeder), 10-03 (Playwright harness), 06-01 (`TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION` and `wsi_ai.privacy`, both confirmed in 06-01), 07-03 code (`model_confidence`, R-30; `format_confidence_percent` + `confidence_format_cases.json`, R-44). Soft: 04-04 (SPK-05 `weasyprint_vi.json`).
- **Real-data gate (task H and REAL-VERIFIED rows only):** **09-02** merged and the real inference re-run so that its `pipeline_version` is current (R-47); 07-03 complete; an active real index (11-04 build) and the digest-pinned Qwen (04-03 via 14-03). Tasks A–G, I and J do not wait for it.
- **Files:**
  - create `src/ai/wsi_ai/reporting/{__init__,snapshot,references,formatting,text_parity,pdf_checks,paths,fonts,fetcher,assets,renderer,render_weasy,job}.py`, `templates/{report.html.j2,report.css}`, `fonts/{5 TTF, OFL.txt, fonts.sha256}`;
  - create `src/ai/tests/test_reporting_{snapshot,references,formatting,imports,fonts,fetcher,render,job}.py`, `src/ai/tests/test_vi_review_record.py`, `src/ai/tests/fixtures/reporting/{snapshot_en.json,snapshot_vi.json,snapshot_synthetic.json}`. There is no `reporting/format_cases.json`: confidence cases live only in Phase 7's `src/ai/tests/fixtures/confidence_format_cases.json` (D-36);
  - create `src/backend/app/{api/routes/reports.py,services/report_service.py,schemas/reports.py}`, `src/backend/tests/test_reports_api.py`;
  - create `features/assistant/ReportPanel.tsx` + test, `tests/browser/{assistant,assistant-states,report,a11y}.spec.ts`, `tests/browser/helpers/pdf.ts`, `src/frontend/scripts/export-i18n.ts`;
  - create `experiments/benchmarks/benchmark_report_render.py`, `experiments/i18n/{vi_review_scope.yaml,build_vi_review_packet.py}`, `experiments/tests/test_vi_review_packet.py`;
  - modify `src/ai/pyproject.toml`, `src/backend/pyproject.toml`, `wsi_ai/workers/{assistant_store,errors}.py` (D-05d/g) with `src/ai/tests/test_assistant_store.py`, `wsi_ai/generation/testing/fake_scenarios.py` (D-05c), `src/backend/app/{main.py,api/deps.py,errors.py,core/config.py}`, Phase 14's `tests/test_import_guard.py`, Phase 10's `src/backend/scripts/seed_e2e_fixture.py` and `src/frontend/{playwright.config.ts,tests/browser/global.setup.ts}` (D-05h), `src/frontend/package.json` (`@axe-core/playwright`), `src/frontend/src/i18n/review.ts` (UI-05 flip), and the docs.
- **Tasks:**
  - A. Install `[report]` (approval); vendor fonts + OFL + manifest; `fonts.py`. *Verify:* `test_reporting_fonts.py`.
  - B. `snapshot`/`references`/`formatting`/`text_parity`/`paths` + migration 2 + DAO (D-05d). *Verify:* `test_reporting_{snapshot,references,formatting,imports}.py`, `test_assistant_store.py::test_migration_v2_creates_reports_table_idempotently`.
  - C. C1 probe of the WeasyPrint 70 fetcher/`write_pdf` API, `attr()` in `string-set` and the two-line margin box (throwaway script in the scratchpad; reads `weasyprint_vi.json`); C2 `fetcher.py`, templates, CSS, `WeasyPrintRenderer`, `pdf_checks.py`. *Verify:* `test_reporting_fetcher.py`, `test_reporting_render.py` on the fixture snapshots.
  - D. `assets.py`, `job.py`, error codes (D-05g). *Verify:* `test_reporting_job.py`, `test_worker.py::test_report_pdf_job_subprocess_torch_free`.
  - E. ReportService, routes, schemas, errors, settings, wiring, import guard. *Verify:* `test_reports_api.py`, `test_import_guard.py`.
  - F. ReportPanel. *Verify:* `ReportPanel.test.tsx`.
  - G. `e2e_mixed` (D-05c), seeder flag, harness (D-64), specs, `@axe-core/playwright` (approval). *Verify:* `npx playwright test`.
  - H. Benchmark → `report_render.json` (synthetic rows any time). **Real-data gate:** the R-level UAT on one real TCGA prediction starts only after 09-02 is merged and the inference has been re-run with `pipeline_version == INFERENCE_PIPELINE_VERSION`, with the other prerequisites (§Gates) → `15-UAT.md`, which records the 09-02 commit and the inference's `pipeline_version`.
  - I. VI packet (send it as soon as 15-02 is merged, because the review turnaround is human-paced), human loop, apply the changes, record, flip. *Verify:* `test_vi_review_record.py`.
  - J. Docs, ADRs, AGENTS counts.
- **Tests:**
  - `test_reporting_snapshot.py`: `content_sha256 independent of key order`, `report_id derived from content_sha256`, `timestamps not hashed`, `no paths or raw output in snapshot`, `failed turns excluded`, `other-inference or other-language qa rejected`, `qa_ids empty means none`, `acknowledgements copied from the Phase 6 constants`, `model_confidence agrees with screening confidence_kind`, `fixture flag carried to references`.
  - `test_reporting_references.py`: `renumber_citations global first-appearance numbering`, `answer copies renumbered and originals untouched`, `uncited fallback sources flagged`.
  - `test_reporting_formatting.py` (R-44; XR-11):
    - `test_format_percent_matches_shared_confidence_fixture`: every case of `src/ai/tests/fixtures/confidence_format_cases.json` in EN and VI, exact strings; a missing file fails rather than skips;
    - `test_format_percent_is_a_pure_delegate`: an AST check that `format_percent`'s body is the single `return format_confidence_percent(p, lang)` imported from `wsi_ai.inference.results`, and that the module imports no `decimal` and calls no `round`, `quantize` or `format` and has no f-string format spec;
    - `test_no_reporting_format_cases_file`: `src/ai/tests/fixtures/reporting/format_cases.json` does not exist.
  - `test_reporting_imports.py::test_api_safe_modules_import_without_weasyprint_or_torch` (subprocess).
  - `test_reporting_fonts.py`: `manifest matches vendored files`, `tampered copy refused`, `ofl present`.
  - `test_reporting_fetcher.py`: `file and http refused`, `data served`, `markup question and title rendered literally`.
  - `test_reporting_render.py` (`requires_weasyprint`, `requires_poppler`): `title metadata`, `banner closing report_id`, `data acknowledgement in appendix and footer on every page`, `citations and qa pairs extracted`, `vi probe round-trips`, `pdffonts only embedded noto subsets`, `no leaks via wsi_ai.privacy patterns in text, info or bytes`, `watermark every page iff synthetic`, `footer every page`, `emergency block first after watermark (render_order_cases)`, `web pdf parity on fixtures`, `section order`, `no diagnosis wording`, `vi subtitle`, `pdf confidence strings come from the shared formatter` (headline, per-class and `top10_mass` equal `format_confidence_percent(value, lang)` in EN and VI; no `0.87`/`0,87`), `heatmap figure carries heatmap_caption`.
  - `test_reporting_job.py`: `publishes pdf and render.json, row completed, no tmp left`, `stale slide fails stale_inference`, `snapshot tamper fails report_snapshot_invalid`, `missing weasyprint gives report_renderer_unavailable`, `trained-provenance snapshot with stale pipeline_version fails inference_pipeline_stale and publishes nothing` (R-47, via `require_current_pipeline`), `synthetic-provenance snapshot and pipeline_test_mode exempt from the re-check`.
  - `test_assistant_store.py::{test_migration_v2_creates_reports_table_idempotently, test_v1_rows_survive_migration_v2}`.
  - `test_reports_api.py` (Phase 14's R-40 Settings builder and autouse guard):
    - `create 202 then poll completed`, `identical content 200 same id`, `failed resets and resubmits`;
    - `pdf headers and filename`, `not ready 409`, `list newest first`;
    - `delete removes row and dir`, `delete while rendering 409`;
    - `bad rep id 404`, `stale 409`, `synthetic refused outside test mode`, `invalid selection 422`;
    - **R-47 pipeline gate (XR-07).** These run with production-like settings (`test_mode` false: no fake LLM, no fixture retriever; reports make no LLM call) and a trained-provenance fixture (Phase 14's `assistant_fixtures.py`, or the 10 D-50 writer with `model_provenance` set to `trained_on_labeled_data` in tmp). Its `pipeline_version` is a sentinel ≠ the imported `INFERENCE_PIPELINE_VERSION`, so the tests hold before and after 09-02. Once 09-02 has shipped Phase 9's `src/ai/tests/fixtures/inference_pipeline_versions.json`, the cases are additionally parametrised over it (the 1.0.0 real-provenance case → 409), as Phase 14 does; this is never a prerequisite:
      - `real provenance stale pipeline refused 409 inference_pipeline_stale`: no row, no report directory, no job submitted;
      - `stale pipeline refused even with an identical completed row` (no cache-hit 200) and `failed row not resubmitted for a stale pipeline`;
      - `real provenance current pipeline accepted 202`;
      - `synthetic provenance exempt` and `test mode exempts a trained-provenance result` (14 D-28 exemptions; the output is watermarked);
      - `stale slide precedes pipeline gate` (409 `stale_inference` wins);
      - `answer from another inference rejected 422` (the provenance binding in step 7);
      - `existing report of a now-stale pipeline still listed, downloadable and deletable`;
      - `gate delegates to Phase 14`: a spy on `require_current_pipeline`, as imported by `report_service`, records exactly one call with the result and `test_mode`, and making it raise changes the response. This proves that no second implementation exists;
    - `allowed with llm offline marks insight unavailable`, `responses pass wsi_ai.privacy scan and schema walk`;
    - `report job runs on cpu lane while gpu lane sleeps`, `crashed job reconciles failed`, `queued row without job_id not reconciled within grace`.
  - `test_import_guard.py::test_api_import_guard_report_endpoints`.
  - `ReportPanel.test.tsx`: `disabled reasons`, `queued to ready to download link`, `stage labels`, `history`, `delete confirm`, `error display`, `language default`, `qa checkboxes default all`, `409 inference_pipeline_stale disables create and keeps history downloadable`.
  - Playwright: `assistant.spec.ts` (5, including pipeline-stale), `assistant-states.spec.ts` (2), `report.spec.ts` (2), `a11y.spec.ts` (4).
  - `test_vi_review_record.py::{test_record_absent_all_unverified, test_record_present_hashes_match}`; `experiments/tests/test_vi_review_packet.py::test_packet_lists_every_scoped_vi_string`.
- **Verification:**
  - `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (after approval)
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_snapshot.py tests/test_reporting_references.py tests/test_reporting_formatting.py tests/test_reporting_imports.py tests/test_reporting_fonts.py tests/test_reporting_fetcher.py tests/test_reporting_render.py tests/test_reporting_job.py tests/test_assistant_store.py tests/test_vi_review_record.py -v && ../backend/.venv/bin/python -m pytest`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_reports_api.py tests/test_import_guard.py -v && .venv/bin/python -m pytest`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests`
  - `cd src/backend && .venv/bin/python ../../experiments/benchmarks/benchmark_report_render.py --runs 5 --out ../../experiments/benchmarks/report_render.json`
  - `cd src/backend && .venv/bin/python -m wsi_ai.reporting.pdf_checks check <downloaded.pdf> --report-json <…/reports/rep_…/report.json>`
  - `grep -rn "INFERENCE_PIPELINE_VERSION" src/backend/app/services/report_service.py src/ai/wsi_ai/reporting/` → 0 hits (the gate is Phase 14's `require_current_pipeline`, D-05i); `grep -nE "decimal|quantize|ROUND_|round\(" src/ai/wsi_ai/reporting/formatting.py` → 0 hits; `test ! -e src/ai/tests/fixtures/reporting/format_cases.json`.
- **Done when:**
  - The E2E-downloaded PDFs (EN, VI) pass every D-61 check.
  - The R-47 gate tests (`test_reports_api.py`, `test_reporting_job.py`, the vitest cases and the `assistant.spec.ts` pipeline-stale test) and the R-44 formatting tests pass.
  - `report_render.json` has SYNTHETIC-TESTED rows, plus a REAL-VERIFIED row once the real-data gate (09-02 and the other prerequisites) is met.
  - All Playwright specs and axe gates are green.
  - The VI record exists with green hashes, or UI-05 is explicitly BLOCKED and the phase is left open.
- **Wave:** 3.
</plan_breakdown>

<specifics>
## Specific Ideas
- **Paper elements reproduced (PAPER.md §6):**
  - Fig 8: the "AI Insight" paragraph (screening explanation, specialist referral, typical next steps, urgent-symptom advice, "do not start/change treatment" — the last three code-owned, GENERATION §6.6), the "Ask a Follow-up Question" box, the disclaimer line and "Download Report".
  - Fig 9: slide imagery, the "what usually happens next" section, User Query / AI Reply pairs with the paper's example questions "What should I do right now?" and "What tests or evaluations might the doctor recommend?", and the closing safety statement.
- **Deviations (PAPER.md §8):**
  - **P6:** an ABMIL attention heatmap, top-k patches and the "association, not localisation" caption replace Grad-CAM.
  - **P9:** "AI Screening Support Report", not "Disease Diagnosis Report"; "AI Insight — what typically happens next", not "Treatment Plan"; "model-predicted subtype", not "Detected Disease". A test forbids the paper wording.
  - **P10:** a 4 GB GPU, so background jobs with honest stage and token progress and no streamed text (R-01).
  - **P11:** EN/VI output; evidence and citations stay in the source language with `lang` attributes.
  - **P8 made visible:** clickable registry-derived citations, outcome badges, a provenance appendix with the data acknowledgement, content-addressed `rep_` IDs, web↔PDF parity.
  - The paper's "Go Back" is dropped, because the app is single-page.
- **Reference values:**
  - poll 1 s; ≤ 500 characters per question; ≤ 30 turns; ≤ 30 pairs per PDF; top-k 8 at 256 px; overview ≤ 1600 px JPEG q85; drawer 420 px;
  - render ≤ 5 s for 5 pages (E, UNVERIFIED); insight ≈ 1.5–2 min and follow-up ≈ 1 min (E, SUMMARY key numbers);
  - fonts 2.6 MB; vi-VN percent "87,4%" (measured, Node ICU 78.3; the R-44 contract, D-36).
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-01, R-02, R-03, R-15, R-16, R-17, R-18, R-19, R-20, R-21, R-23; the cross-phase decisions R-25, R-27, R-28, R-30, R-32, R-34, R-37, R-39, R-40 (these win over any older text); the contract reconciliation of 2026-09-29, R-42 (absolute paths), R-43 (committed JSON without internal IDs), R-44 (confidence format, D-36) and R-47 (pipeline-version gate, D-41/D-53/D-31); Q-F, Q-H.
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` and `15-REVIEWS.md`: XR-07 (D-02, D-05i, D-31, D-41, D-53, D-65), XR-11 (D-36, D-61) and XR-17 (the header and §plan_breakdown gates) are resolved here.
- `.planning/ROADMAP.md` §Phase 15 (success criteria 1–4, plans 15-01..03); `.planning/REQUIREMENTS.md` UI-01..05, RPT-01..03 (RPT-01/RPT-03 amended 2026-09-29 for the data acknowledgement; plus SVC, XAI and DATA-06 as consumed); `.planning/PROJECT.md` §Constraints.

### Research
- `.planning/research/REPORT-UI.md`:
  - §3.4 state matrix, §4 contract/chip/drawer/insight, §5 Q&A, §6 PDF, §7 persistence, §8 i18n, §9 tests, §10–11 risks and UNVERIFIED items.
  - Its answer-contract variant is superseded by 13 D-47.
- `.planning/research/CORPUS.md` §5.2 (attribution fields), §6.6 (attribution rendering).
- `.planning/research/GENERATION-SAFETY.md` §2.7 (status wording), §5.3 (preconditions, synthetic), §6.6 (fixed blocks and order), §6.7 (VI from EN), §7 (router), §8.5 (fallback).
- `.planning/research/EVALUATION.md` §4.6 (report-level checks, used by Phase 17), §5 P4.
- `.planning/research/PAPER.md` §6, §8 (P6, P8–P11).
- `.planning/research/CODEBASE-INTEGRATION.md` §2.7–2.8. Its SSE, `insight.py` and `kb/` proposals are superseded by R-01/R-03.

### Neighbouring phase contexts (their names win after their SUMMARY files exist)
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-04 (job kinds), D-09–D-12 (dispatch, errors, stages), D-21–D-26 (store, IDs, artifacts, delete, reconciliation), D-27–D-34 (routes, schemas, errors), D-36–D-39 (status, preflight, panel, seam files), D-18/D-19 (settings, validators).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-13 (FakeProvider scenarios), D-24 (glossary), D-31 (terminal path, `render_urgent_block`), D-42–D-49 (texts, blocks, attribution, `answer/1.0`, schema snapshot), D-50 (identity), D-64 (version pins).
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md`: D-06 (heatmap API, `compose_overview`), D-11/D-20–D-22 (routes, card, `screening/1`, confidence), D-33/D-35 (tabs, `assistantSlot`), D-41–D-46 (i18n, `format.ts`, markers, safety texts, `useSafetyTexts`), D-51/D-52 (seeder, harness).
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md` D-51 (acknowledgement constants), D-56 (`wsi_ai.privacy`), both in 06-01; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` (calibrated fields, `model_confidence`, and per R-44 `format_confidence_percent` + `confidence_format_cases.json`, 07-03); `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` (09-02: the single bump to "1.1.0", the ordering constraint before real persistence); `.planning/phases/04-feasibility-spikes-repo-hygiene/04-CONTEXT.md` D-37 (SPK-05).
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` D-41 (C4/C5 call `renumber_citations`, `pdf_checks`, `text_parity`; they read the `reports` rows and files), P4.

### Project docs and code
- `docs/DECISIONS.md`: ADR-7, ADR-9 (vendored assets), ADR-13, ADR-17, ADR-21, ADR-22, ADR-24. The last ADR today is ADR-24 (`:333`).
- `docs/ARCHITECTURE.md` §API contracts (`:122`), §On-disk artifacts (`:142`); `docs/DEV_GUIDE.md` §Configuration (`:63`), §Testing (`:83`), §Troubleshooting (`:118`); `AGENTS.md` (commands `:77-81`); `.planning/codebase/TESTING.md`.
- `src/frontend/tests/browser/{global.setup.ts,viewer.spec.ts}`, `src/frontend/{playwright.config.ts,vite.config.ts,package.json}`, `src/ai/pyproject.toml`.

### Created by earlier phases
- Phase 4: `experiments/benchmarks/weasyprint_vi.json` (SPK-05), the `.gitignore` `data/*` rule.
- Phase 6: `wsi_ai/datasets/tcga_nsclc.py` (`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`), `wsi_ai/privacy.py`.
- Phase 7: `wsi_ai.inference.results.model_confidence`, `wsi_ai.inference.results.format_confidence_percent`, `src/ai/tests/fixtures/confidence_format_cases.json` (07-03, R-44).
- Phase 9: `INFERENCE_PIPELINE_VERSION = "1.1.0"` (09-02, R-08/R-47).
- Phase 10: `src/frontend/src/i18n/*`, `src/frontend/src/features/screening/{ScreeningTab,UnverifiedMark}.tsx`, `src/ai/wsi_ai/visualization/heatmap.py`, the screening/card/attention endpoints, `src/backend/scripts/seed_e2e_fixture.py`, the Playwright projects `clean`/`seeded`.
- Phase 13: `src/ai/wsi_ai/generation/{answer_contract,attribution,safety_texts}.py`, `texts/safety_texts.v1.{en,vi}.yaml`, `testing/fake_scenarios.py`, `src/ai/tests/fixtures/generation/{answer_contract.schema.json,version_pins.json}`, `knowledge/glossary/nsclc_terms.en-vi.yaml`.
- Phase 14: `src/ai/wsi_ai/workers/{job_kinds,assistant_store,answer_cache,errors,assistant_jobs}.py`, `src/backend/app/{api/routes/assistant.py,services/assistant_service.py,services/assistant_status.py}`, `src/backend/tests/{assistant_fixtures,test_import_guard}.py`, `src/frontend/src/features/assistant/{types.ts,statusModel.ts,AssistantStatusPanel.tsx}`, `src/frontend/src/services/assistantApi.ts`, `texts/{assistant_ui,suggested_questions}.v1.*`.
</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `src/frontend/src/services/api.ts`:
  - `API_BASE="/api"` (`:4`);
  - `jsonOrThrow` (`:36-50`, private), which parses `{error:{code,detail}}` at `:41-43`;
  - `ApiError(message, code, status)` (`:52-61`);
  - `JobInfo` (`:293-309`, an open `job_type` string);
  - `postJson` (`:392-398`, private).
- `src/frontend/src/features/analysis/AnalysisPanel.tsx`: `POLL_MS = 1000` (`:21`) and the poll effect (`:70-76`); the synthetic-warning precedent (`:256-260`); `JobProgress` (`:302-320`) renders a %, so it must not be reused for generation.
- `AnalysisPanel.test.tsx:60-71`: the `mockFetch` + `vi.stubGlobal("fetch")` / `unstubAllGlobals` pattern.
- `src/ai/wsi_ai/imaging/patch_manifest.py`: `write_patch_manifest` (`:77`), `atomic_publish_dir` (`:149-157`), `patch_record` (`:272`), `load_patch_manifest` (`:305`). `patch_extraction.py:263`: `read_patch(osr, patch, config)`; the module imports only numpy and PIL.
- `src/ai/wsi_ai/inference/results.py`: `INFERENCE_ID_PATTERN` (`:24`), `compute_inference_id` (`:28-31`), `inference_dir` (`:34-35`), `load_inference_result` (`:38-48`; completed results only).
- `src/ai/wsi_ai/slide_identity.py`: `SLIDE_ID_PATTERN` (`:20`), `slide_file_version` (`:32`), both torch-free.
- `src/ai/wsi_ai/workers/analysis_worker.py`: `ThrottledProgress` (`:34-49`, `__call__(stage, done, total)` at `:44`).
- `src/ai/wsi_ai/models/checkpoint.py`: `PROVENANCE_*` (`:45-47`); `read_contract` (`:220-232`), torch-free.
- `src/ai/wsi_ai/models/model_registry.py`: `MODEL_UNAVAILABLE_MESSAGE` (`:32`), `load_contract` (`:88-94`).
- `src/backend/scripts/make_synthetic_wsi.py:14`: `make_pyramidal_tiff`. `src/backend/tests/fake_worker.py`: complete / crash / sleep behaviours for the lane and busy-delete tests.
- System, measured 2026-09-28 and re-checked 2026-09-29:
  - `/usr/bin/{pdftotext,pdffonts,pdfinfo}` (poppler-utils 24.02.0); Pango 1.52.1; `fonts-noto-core 20201225-2` with the five TTFs (sha256 prefixes and 2,603,336 B total as in D-49);
  - backend venv: jinja2 3.1.6, pydantic 2.13.5, httpx 0.28.1, fastapi 0.141.1;
  - **weasyprint, pypdf, axe-core and @axe-core/playwright are not installed**; `node_modules/.bin/vite-node` is present (a vitest dependency, not declared in `package.json`); Node 24.18.0, ICU 78.3.

### Established Patterns
- POST returns 200 when the result exists and 202 with a job otherwise (`routes/analysis.py:60-70`, `:80-90`). Domain errors are `WsiError(code, status_code)` (`errors.py:23-31`), and the handlers (`:137-157`) return `ErrorResponse{error:{code,detail}}` (`schemas/slides.py:61-67`).
- Settings use the `WSI_` prefix with `extra="ignore"` (`config.py:22-27`). The AI block is at `:51-68`; the test-mode flag `allow_synthetic_models` is at `:67-68`.
- SQLite: a short-lived connection with WAL and `busy_timeout` 30000 (`job_store.py:142-151`); `JOB_ID_PATTERN` (`:33`); `"job_" + uuid4().hex[:16]` (`:176`).
- Workers get absolute paths in the spec (`analysis_service.py:237-246`, `:298-310`) and the API never returns them. Slide directories are validated with `^slide_[0-9a-f]{16}$` (`:87`). A malformed ID gives 404 (`:340-344`).
- Import guard: a subprocess asserts `"torch" not in sys.modules` (`src/backend/tests/test_analysis_api.py:178-196`); Phase 14 generalises it to `FORBIDDEN_MODULES`.
- Frontend: `<StrictMode>` (`main.tsx:7`), dark tokens (`global.css:2-14`), `data-testid` on every assertable element, honest unavailable states. `tsconfig.json` includes only `src` and `vite.config.ts`, with `resolveJsonModule` and `strict`, so `tests/browser/*` and `scripts/*` are not type-checked by `tsc --noEmit`.

### Integration Points (verified by reading at `8b2dd35`; Phases 10 and 14 edit several of these files first)
- `App.tsx`: `:55-101` `.app__body` (the provider wraps it); `:64-77` `<main className="app__main">` (drawer anchor); `:78-100` the right column (Phase 10 tabs; `AssistantSection` goes into the Screening tab's `assistantSlot`).
- `global.css`: `:104` `.app__main {position: relative}`; `:132-138` `.app__right` at 340 px (380 px after 10 D-33); `:272-275` the ≤ 980 px breakpoint.
- `vite.config.ts`: server proxy target `:13`, preview proxy `:18-26` (target `:22`), vitest `exclude: tests/browser/**` at `:32`. Phase 10 switches both targets to `WSI_API_PROXY_TARGET`.
- `playwright.config.ts`: `defineConfig` at `:6`, `testDir`/`globalSetup` `:7-8`, `workers: 1` `:10`, `timeout: 45_000` `:12`, `baseURL` `:15`. Phase 10 adds the `clean`/`seeded` projects.
- `global.setup.ts`: `:14-17` repo/venv paths (`VENV_PY` at `:17`); `:36-43` synthetic WSI; `:47-55` `WSI_*` isolation (no assistant, audit, index or knowledge dirs yet); `:56-60` uvicorn :8000; `:61-65` `vite preview` :4173 (needs `dist/`: build first); `:76-85` teardown. `viewer.spec.ts:63-71` must stay green on the unseeded backend (Phase 10 adds a tab click).
- `main.py`: `:31-82` lifespan; `:64-68` JobService; `:70` AnalysisService (ReportService goes after it and after Phase 14's store); `:80-82` finally; `:89` CORS methods (no DELETE today); `:92-96` routers; `:97` handlers.
- `deps.py:40-41` accessor pattern. `errors.py:109-131` existing classes (append after `:131`). `schemas/analysis.py:75-90` `JobInfo`.
- `analysis_worker.py`: `:52-57` `run_job` if-chain dispatch (Phase 14 replaces it with the registry); `:136-176` `classify_error`, which imports torch-backed modules; `:200-206` `finally` → `release_cuda_memory` → `import torch` (`runtime/device.py:121-128`). Phase 14's guard is a precondition for D-55.
- `inference/pipeline.py:156-188` `result.json` keys; `:204-210` `attention.h5` datasets (Phase 10's seeder mirrors them without importing the torch pipeline).
- `src/ai/pyproject.toml`: core deps `:11-19`, extras `:21-31` (add `report`), `packages.find` `:33-35` (no package-data yet), pytest `:37-39`.
- `src/backend/pyproject.toml:22`: `wsi-ai[ml]>=0.2.0` (Phase 14 makes it `[ml,rag]`; this phase adds `report`).
- `.gitignore`:
  - `lib/` (`:17`), `var/` (`:21`), `*.manifest`/`*.spec` (`:32-33`; `*.spec` does not match `*.spec.ts`), and the data rules `:225-232`;
  - `git check-ignore` confirms that no planned source path (fonts, templates, text YAMLs, fixtures, specs, `knowledge/reviews/language/`, `experiments/i18n/`, `report_render.json`, `scripts/export-i18n.ts`) is ignored;
  - `data/reviews/` and `data/assistant/` are **not yet** ignored and depend on Phase 4 HYG-01.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| No native VI medical reviewer (Q-F) | UI-05 cannot reach R and the phase cannot close | Send the packet early; markers stay; phase explicitly held open | `test_vi_review_record.py`; exit checklist |
| Phase 6/7/10/13/14 names differ from D-02..D-04 (the 2026-09-29 review already fixed the draft's divergences from their CONTEXT files) | Broken client; rework | Task 0 seam audit; adapters only; fixtures validated against the pydantic model; `contractKeys.test.ts` against the pinned schema | `tsc`; `test_answer_contract_fixtures.py`; `contractKeys.test.ts` |
| WeasyPrint 70 fetcher/`write_pdf`/`string-set attr()` behaviour differs (UNVERIFIED) | Lockdown or footer ineffective | C1 probe first; `data:`-only design; refusal tests are the contract; documented footer fallback | `test_reporting_fetcher.py`; footer checks |
| A missing glyph falls back to a system font | pdffonts shows DejaVu; RPT-03 fails | Only vendored families; no emoji; glyph-safe texts | `test_pdffonts_only_embedded_noto_subsets` |
| pdftotext line breaks, footers or watermark break parity or containment checks | False failures | Per-page extraction with both footer lines and the watermark stripped; horizontal watermark; `hyphens: manual`; ligatures off; whitespace-normalised containment | `test_web_pdf_parity_on_fixtures` |
| Leak regexes misfire on URLs or compressed PDF streams | False failures, or a disabled check | R-28 anchored patterns on text and pdfinfo only; literal machine-path searches on raw bytes | `test_no_leaks_via_wsi_ai_privacy_patterns` |
| Python and ICU number formats diverge (a bare ICU call rounds the shortest decimal: 0.6785 → 67.9 %) | Phase 17 C5 fails on confidence | One formatter (R-44): the PDF `format_percent` delegates to `format_confidence_percent`; the web pre-quantises (10 D-43); one shared `confidence_format_cases.json` asserted by pytest and vitest; ISO UTC dates in the PDF; `model_confidence` as the single value source | `test_format_percent_matches_shared_confidence_fixture`, `test_format_percent_is_a_pure_delegate`, Phase 10's fixture vitest, `pdf confidence strings come from the shared formatter` |
| A real 1.0.0 (pre-bump) inference gets a persisted report, or an old answer is reused inside a report after the bump (XR-07) | Persisted identities from a superseded pipeline | R-47 gate through Phase 14's function before any selection, cache hit or write (D-41 step 5); answers bound to the gated `inference_id`; worker re-check (D-53); task H gated on 09-02 | the `test_reports_api.py` R-47 cases; `test_reporting_job.py` stale-pipeline case; E2E pipeline-stale test |
| No TRAINED-ON-REAL model yet (Track A behind) | Generation refused (R-15); no R evidence | I+S closes independently; R items reported BLOCKED | model provenance; `15-UAT.md` |
| Real LLM latency ≈ 1.5–2 min | Looks hung | Stages + token count; queued-for-GPU hint; cold hint | UAT; Phase 17 P2/P3 |
| Four backends + four previews exhaust RAM (≈ 4–5 GiB free) | Flaky or OOM E2E | Fake provider; C/D seed only `sample`; cpu/gpu lanes max 1; `workers: 1`; RSS logged | global-setup memory log |
| An E2E backend or test writes into the repo's `data/` | Pollution; git leakage | Every backend isolates every data dir (R-40); Phase 14's autouse guard; Phase 4 `data/*` rule | `git status` after the run; the guard |
| Pre-existing axe violations (`AnalysisPanel.tsx:169,244`) | A full-page gate fails for reasons outside this phase | Gate scoped to this phase's surfaces; full scan logged to TODO | `a11y.spec.ts` output |
| The review flip bumps texts/glossary versions | Cached insights get new IDs | Intended by the 13 D-64 pins; documented in the ADR | `test_versioned_artifacts_pinned` |
| User-typed PII reaches a shared PDF | Privacy | Only redacted `question` text; per-turn opt-out; storage notice; local only | `test_reports_api` log/body scan |
| Slide replaced during rendering | Stale PDF | Worker checks `expected_slide_version` → `stale_inference` | `test_stale_slide_fails_stale_inference` |
| Web and PDF texts drift | Inconsistent reports | Single-source backend texts, shared fixtures, shared render-order cases, parity tests | parity tests |
| WeasyPrint RSS while Qwen is resident | Swap | cpu lane max 1; images ≤ 1600 px; RSS recorded | `render.json` `peak_rss_mb` |
</risks>

<user_actions>
## User Actions & Approvals
- **Q-F (blocks UI-05 and phase closure):** name a native Vietnamese medical reviewer and a turnaround date, and choose how they appear in `vi_wording_v1.yaml` (default: role plus initials). Until then UI-05 is BLOCKED and VI strings show UNVERIFIED.
- **Q-H:** default confirmed — the insight is user-initiated; there is no auto-generation after inference.
- **Approve installs:**
  - `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (`weasyprint>=70,<71`, BSD-3; skip if SPK-05 already installed it into this venv). Blocks 15-03 C–E and G.
  - `cd src/frontend && npm install -D axe-core@4.13.0 @axe-core/playwright@4.13.0` (MPL-2.0, dev-only). Blocks the axe tests and G.
- **Approve vendoring** 5 Noto TTFs (2.6 MB, OFL-1.1) from the system package into `src/ai/wsi_ai/reporting/fonts/` (default: yes). Blocks 15-03 A.
- **Privacy default (applied):** every completed Q&A turn is pre-ticked for the PDF, and the user can untick turns.
- **Manual:** add `WSI_REPORT_MAX_QA_PAIRS`, `WSI_REPORT_OVERVIEW_MAX_PX`, `WSI_REPORT_TOP_K` and `WSI_REPORT_RENDERER` to `src/backend/.env.example` (an agent deny rule blocks that file).
- **R-level UAT, by the user with the machine idle.** Prerequisites: Ollama with the digest-pinned Qwen (Phase 4), an active real index (Phase 11), a registered TRAINED-ON-REAL model (Phase 7/9), and **09-02 merged, with the real prediction re-run afterwards** so that its `pipeline_version` equals `INFERENCE_PIPELINE_VERSION` (R-47). A pre-bump 1.0.0 inference is refused with 409 `inference_pipeline_stale`; that refusal is correct behaviour, not a defect. Steps:
  1. On one TCGA slide, generate the insight in EN and VI.
  2. Ask the two paper questions, a dosage question and an emergency question.
  3. Create and download both PDFs and run `pdf_checks check` on each.
  4. Run the benchmark with `--report-id`.

  Until then, the R parts of RPT-01 and RPT-03 and the ROADMAP criterion 1–2 observations are BLOCKED.
- **Cross-phase asks (for the orchestrator and owners):**
  - **07-03:** keep the ICU trap rows (0.0015, 0.6785, 0.8755, -0.0) in `confidence_format_cases.json` (07 D-37); take any percent case this phase needs (for example `top10_mass`) into the same file instead of a second one.
  - **14-02:** keep `wsi_ai.workers.pipeline_gate.require_current_pipeline` importable by both the API and the `report_pdf` runner (as 14 D-28 plans), and name the helper that derives `test_mode` so that `ReportService` can reuse it. Optionally report the current inference pipeline version in `assistant-status/1` `versions`, so the UI can pre-detect reason 5.
  - **ROADMAP:** record 09-02 as a partial-phase (real-data) gate of Phase 15, and list 06-01, 07-03 and 10-01..03 as plan-level prerequisites.
</user_actions>

<exit_checklist>
## Exit Checklist
- **UI-01 (I,S):** `InsightPanel.test.tsx` (no POST on mount, poll without %, cached 200, footer), `AnswerRenderer.test.tsx` (XSS literal, raw fields never rendered), `parseAnswer.test.ts`, `contractKeys.test.ts`, `noUnsafeHtml.test.ts`; E2E `assistant.spec.ts` "generate → chips".
- **UI-02 (I,S):** `EvidenceDrawer.test.tsx` (lang, NCI notice only in VI, credit line, CDC no-endorsement, NHS as-at, withheld snippet, fixture badge, https-only, Esc → chip); E2E drawer step with the fixture badge.
- **UI-03 (I,S):** `QAChat.test.tsx` (paper questions first, NFC 500 counter, badges including emergency/crisis, `urgent_notice` first, removed text absent, matrix, history/delete); E2E paper questions, dosage "Out of scope", emergency callout first, `E2E-REPAIR` "Safety-edited".
- **ROADMAP criteria 1–2 (R):** the real-TCGA observations (stages then cited sentences, chip → evidence with attribution, VI NCI notice, paper questions cited, dosage template, emergency callout first) are recorded in `15-UAT.md` as REAL-VERIFIED, or BLOCKED with the missing prerequisite. UI-01..03 stay (I,S).
- **UI-04 (I,S):** `npx playwright test` green across `clean` (Phase 10 specs), `seeded` (Phase 10 specs + `assistant` 5, `report` 2, `a11y` 4 with zero WCAG 2.1 AA violations), `llm-offline` and `index-missing` (`assistant-states` 2); vitest axe tests green; manual keyboard pass in `15-UAT.md`.
- **UI-05 (R):** `knowledge/reviews/language/vi_wording_v1.yaml` exists and `test_vi_review_record.py` is green. Otherwise UI-05 is BLOCKED and the phase is **not** closed.
- **RPT-01 (I,S,R):** `test_reporting_render.py` (section order, data acknowledgement in the appendix and the footer data line, footer and watermark per page, fonts, title and VI subtitle) on the fixture snapshots (S); one real `rep_…` rendered by the `report_pdf` job with its `render.json` and a REAL-VERIFIED row in `experiments/benchmarks/report_render.json` (R, or BLOCKED with the missing prerequisite).
- **RPT-02 (I,S):** `test_reports_api.py` (202/200 dedup, PDF headers, list, delete, 404/409/422, cpu lane, privacy scan), `test_reporting_snapshot.py` (`rep_` from `content_sha256`), `ReportPanel.test.tsx`, the migration-2 tests.
- **RPT-03 (I,S,R):** the D-61 checks (banner, closing statement, report_id, data acknowledgement, citations, Q&A pairs, provenance appendix, VI probe, embedded Noto subsets only, no leaks via `wsi_ai.privacy`, watermark iff synthetic, parity, `heatmap_caption`, R-44 confidence strings) pass on the fixture PDFs and the E2E downloads (S) and on the real report (R); render time measured.
- **DATA-06:** once the RPT-03 acknowledgement checks pass (appendix plus footer data line), `15-VERIFICATION.md` records that DATA-06 moves from Partial (06 note) to its closing status.
- **XR-07 / R-47 (pipeline-version gate):**
  - `test_reports_api.py`: `real provenance stale pipeline refused 409 inference_pipeline_stale`, `stale pipeline refused even with an identical completed row`, `failed row not resubmitted for a stale pipeline`, `real provenance current pipeline accepted 202`, `synthetic provenance exempt`, `test mode exempts a trained-provenance result`, `stale slide precedes pipeline gate`, `answer from another inference rejected 422`, `existing report of a now-stale pipeline still listed, downloadable and deletable`, `gate delegates to Phase 14`;
  - `test_reporting_job.py`: `trained-provenance snapshot with stale pipeline_version fails inference_pipeline_stale and publishes nothing`, `synthetic-provenance snapshot and pipeline_test_mode exempt from the re-check`;
  - vitest: the `availability.test.ts`, `InsightPanel.test.tsx`, `QAChat.test.tsx` and `ReportPanel.test.tsx` pipeline-stale cases;
  - E2E: the `assistant.spec.ts` pipeline-stale test (reason line, all three actions disabled, history downloadable);
  - `grep -rn "INFERENCE_PIPELINE_VERSION" src/backend/app/services/report_service.py src/ai/wsi_ai/reporting/` gives 0 hits (only Phase 14's `pipeline_gate.py` compares versions);
  - `15-UAT.md` records the 09-02 commit and the real inference's `pipeline_version` (= current). No REAL-VERIFIED row predates 09-02.
- **XR-11 / R-44 (confidence format):**
  - `test_reporting_formatting.py::{test_format_percent_matches_shared_confidence_fixture, test_format_percent_is_a_pure_delegate, test_no_reporting_format_cases_file}` pass;
  - Phase 10's `i18n.test.tsx::formatPercent matches the shared confidence fixture` passes (not skipped) in this phase's `npx vitest run`;
  - `test_reporting_render.py::pdf confidence strings come from the shared formatter` passes in EN (`87.4%`) and VI (`87,4%`);
  - the `decimal|quantize|ROUND_|round(` grep on `formatting.py` gives 0 hits.
- **XR-17 (dependencies):** each 15-0x SUMMARY records its hard `depends_on` (as in §plan_breakdown) and whether it touched the real-data gate. Only 15-03 task H did, and only after 09-02.
- **Suites:** the baseline is Phase 14's recorded exit counts (v0.3 baseline: wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1). Expected additions: vitest ≥ +84, wsi_ai ≥ +40, backend ≥ +27, experiments ≥ +1, Playwright ≥ +13 (including the R-47 and R-44 cases). Record the exact counts in `AGENTS.md` and `15-VERIFICATION.md`.
- **Import guard and isolation:** `test_api_import_guard_report_endpoints` green (no torch/timm/qdrant_client/weasyprint/transformers after exercising the report routes); `test_report_pdf_job_subprocess_torch_free` green; Phase 14's R-40 autouse guard green; `git status` clean of `data/` after the E2E run.
- **Docs updated:**
  - `docs/ARCHITECTURE.md`: the 5 report routes, `wsi_ai.reporting`, `features/assistant`, the report data flow, on-disk `reports/`.
  - `docs/DEV_GUIDE.md`: the `[report]` extra, poppler for tests, fonts, E2E ports 8000–8003 / 4173–4176, `WSI_API_PROXY_TARGET`, `WSI_REPORT_*`, the VI review procedure.
  - `docs/TODO.md`: phase status and the pre-existing a11y findings.
  - `AGENTS.md`: counts, repo map, and the rule "model text is never rendered as HTML; citations come only from registry metadata".
  - README: licences (Noto OFL, WeasyPrint BSD, axe MPL dev-only).
- **ADRs** (the next free numbers after Phase 14's ADR-25 and the other phases' ADRs):
  - "AI Screening Support Report: WeasyPrint 70 in a torch-free cpu-lane worker, vendored Noto, `data:`-only fetcher, content-addressed `rep_`" (R-20);
  - "Answers render as text nodes plus registry-derived citation chips; web/PDF shared texts come from backend YAML" (R-16, R-21, R-34);
  - "Vietnamese wording review gate with a hash-bound record" (R-21, Q-F).
</exit_checklist>

<deferred>
## Deferred Ideas
- Per-sentence-filtered SSE streaming → v2 (V2-04), gated on the Phase 17 EVR-03 / D-38 zero-leak result.
- Cancelling an insight or follow-up (no cancel API) → v2.
- A ReportLab renderer behind `ReportRenderer` → only if Pango becomes unavailable (v2). PDF/UA, PDF/A or signed PDFs → v2.
- Per-class contribution layers and the least-attended row in the PDF → optional, after Phase 9 `class_contribution` (the web already has them from Phase 10).
- Held-out test metrics in the model card and PDF → Phase 16 (picked up automatically through the model card).
- The provenance audit of stored web/PDF citations (C1–C5) and end-to-end report latency P4 → Phase 17.
- Browser upload, cross-dataset history, report sharing → v2 (DMU-01..03).
- A full About/licences page → Phase 18 docs polish (this phase has only the in-tab `AboutLicences`; the dataset acknowledgement on screen stays Phase 10's "About data").
- Turn-level delete (conversation-level only in v1) → later.
</deferred>

---

*Phase: 15-ai-insight-follow-up-q-a-pdf-report-ui*
*Context gathered: 2026-09-28 · reviewed and revised: 2026-09-29*
