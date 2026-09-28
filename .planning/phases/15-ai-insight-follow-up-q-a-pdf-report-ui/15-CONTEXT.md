# Phase 15: AI Insight, follow-up Q&A & PDF report UI - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** UI-01, UI-02, UI-03, UI-04, UI-05, RPT-01, RPT-02, RPT-03 · **Honesty target:** UI-01..UI-04 and RPT-02: IMPLEMENTED + SYNTHETIC-TESTED. These run with the FakeProvider, the fixture retriever and a seeded, watermarked synthetic result. RPT-01 and RPT-03: I + S + REAL-VERIFIED, from one PDF built on a real TCGA prediction with the TRAINED-ON-REAL model, the active real index and the digest-pinned Qwen. UI-05: REAL-VERIFIED only through a native reviewer's hash-bound sign-off. Otherwise it is BLOCKED and the phase stays open. · **Depends on:** Phase 14 (hard dependency). Also consumes Phase 13 (`answer/1.0`, texts loader, FakeProvider), Phase 10 (i18n, Screening tab, screening/model-card/heatmap endpoints, `wsi_ai.visualization.heatmap`) and Phases 2–3 (manifests, `read_patch`, inference results). The R-level evidence also needs Phase 4 (Qwen pulled, SPK-05 WeasyPrint spike), Phase 7 or 9 (a registered TRAINED-ON-REAL model) and Phase 11 (an active index).

<domain>
## Phase Boundary

**Delivers** paper Figs 8–9 (PAPER.md §6), adapted honestly to WSI:
1. **AI Insight — what typically happens next.** The user starts it and the result is cached. While the Phase-14 `insight_report` job runs, the UI shows its stage and token count. The result shows cited sentences, rendered only as React text nodes plus citation chips, with outcome badges and a provenance footer (UI-01).
2. **Evidence drawer.** It shows the source-language snippet (`lang` attribute), the registry citation, section, licence badge, credit line, `retrieved_at`, retrieval signals and the KG path. It applies the attribution rules: NCI translation notice only in VI, CDC no-endorsement, NHS "as at". Esc returns focus to the invoking chip (UI-02).
3. **Follow-up Q&A chat.** It polls every 1 s. It has suggested questions (the paper's two first), a 500-character limit, a stateless-answer notice, badges (safety-edited, standard response, out of scope, emergency, crisis), the disabled-state matrix, history per (inference, language), and delete (UI-03).
4. **"AI Screening Support Report" PDF.**
   - A torch-free package `wsi_ai.reporting`: a snapshot contract, content-addressed `rep_` IDs, a WeasyPrint 70 renderer behind `ReportRenderer`, Jinja2 with autoescape, vendored sha256-pinned Noto Sans, and a `data:`-only URL fetcher.
   - The runner for the Phase-14 `report_pdf` job kind (cpu lane).
   - Report endpoints (create/get/pdf/list/delete), plus history and download in the UI (RPT-01, RPT-02).
5. **PDF verification** (RPT-03): pdftotext/pdffonts/pdfinfo checks, a no-path scan, the synthetic watermark, web↔PDF text parity, and a measured render time.
6. **E2E and accessibility.** Playwright E2E across four isolated backends, plus axe WCAG 2.1 AA gates (UI-04).
7. **Vietnamese review gate** (UI-05, Q-F): a review packet, a hash-bound review record, and UNVERIFIED markers until sign-off.

**Not in this phase** (owner in brackets):
- [Phase 14] Job-kind registration (including `report_pdf`, cpu lane, priority 10), lanes, the GPU lease, Ollama unload.
- [Phase 14] `assistant.sqlite3` schema v1, including the `reports` table, and `AssistantStore`.
- [Phase 14] Every insight/follow-up/qa/conversation/evidence/suggested/safety-text/status route; router-terminal answers; the `llm_*`/`index_*`/`synthetic_model_refused` codes; `AssistantStatusPanel`; the import guard `FORBIDDEN_MODULES`.
- [Phase 13] Producing `answer/1.0`: fixed blocks, router, sanitiser, `rules_v1`, repair/fallback, attribution, audit, glossary. This phase makes only the bounded completions in D-05.
- [Phases 11/12] Corpus, KG, index and EvidencePack.
- [Phase 10] Heatmap PNG and overview composite, patch thumbnails, the screening and model-card endpoints, right-column tabs, i18n scaffolding (`en.ts`/`vi.ts`/`I18nProvider`/`format.ts`, the language toggle), `StaleInferenceError`.
- [Phase 16] Held-out metrics in the model card. The report picks them up through the model card.
- [Phase 17] Provenance audits C1–C5 over stored outputs and PDFs; systems benchmark P4 (end-to-end report).
- [v2] SSE text streaming, generation cancel, a ReportLab implementation (only the interface exists here), PDF/UA.
</domain>

<decisions>
## Implementation Decisions

### A. Consumed seams and bounded completions
- **D-01 Seam rule.** Every route and field consumed from Phases 10, 13 and 14 is declared once:
  - frontend: in `src/frontend/src/features/assistant/types.ts`, called only through `src/frontend/src/services/assistantApi.ts`;
  - backend: in `src/backend/app/services/report_service.py`.

  **Task 0 of 15-01** reads `10-0x-SUMMARY.md`, `13-04-SUMMARY.md` and `14-0x-SUMMARY.md` and records the real names in `15-01-SUMMARY.md`. A mismatch is fixed only in these adapters. All names below come from 13-CONTEXT and 14-CONTEXT and stay **UNVERIFIED** until those summaries exist.
- **D-02 Consumed routes** (all under `/api`):

  | Route | From |
  |---|---|
  | `GET /assistant/status` (`assistant-status/1`) | 14 D-30/D-31 |
  | `GET /assistant/safety-texts?lang=` → `{texts, texts_version, unverified_keys}` | 14 D-23 |
  | `GET /assistant/suggested-questions?lang=` → `[{key, text, unverified}]` | 14 D-23 |
  | `POST /inference/{inference_id}/insight {language}` → 200 / 202; errors 404 `inference_not_found`/`model_unavailable`, 409 `stale_inference`/`synthetic_model_refused`, 503 `llm_unavailable`/`llm_model_missing`/`index_unavailable`, 409 `index_incompatible` | 14 D-24/D-32 |
  | `GET /inference/{inference_id}/insights?lang=` (newest first, `is_current`; never generates) · `GET /insights/{insight_id}` | 14 D-23 |
  | `POST /inference/{inference_id}/followups {question, language, suggested_key?}` → 200 (router or cached) / 202; 409 `turn_in_progress`/`conversation_limit_reached`; 422 `invalid_question` | 14 D-25 |
  | `GET /qa/{qa_id}` · `GET /inference/{inference_id}/conversation?lang=` · `GET`/`DELETE /conversations/{conversation_id}` (204; 409 `turn_in_progress`) | 14 D-23 |
  | `GET /evidence/{index_id}/chunks/{chunk_id}` (`source_status`, licence-aware) | 14 D-26 |
  | `GET /inference/{id}/screening?lang=`, `GET /models/{model_id}/card`, `GET /inference/{id}/attention/summary`, `…/overview.jpg`, `…/patches/{patch_index}/image` | 10 (XAI-01/02/04) |
- **D-03 Answer contract `answer/1.0`** (13 D-47, R-16), mirrored in `types.ts`:
  - `Answer {schema_version, answer_id, kind, language, language_review, outcome, outcome_detail, synthetic, question, blocks, evidence, safety, grounding, provenance}`.
  - `Block {block_id, type: paragraph|bullets|callout, variant: null|emergency|safety|synthetic|info, origin: code|llm|mixed, title, segments?|items?}`.
  - `Segment = {text} | {cite: number[]} | {model_ref: "M1"}`.
  - `Evidence {n, cite_key, cited, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, citation{text, locator}, url, licence{id, display_excerpt}, language, snippet, snippet_withheld, attribution{credit_line, translation_notice, as_at}, retrieved_at, retrieval{rank, fused_score, methods[], facets[], kg_edge_ids[]}, kg_path[], synthetic}`.
  - `safety.rules_applied[{rule_id, action, message_key}]`, `safety.route{category, secondary, urgent, terminal}`, and `grounding` / `provenance` as in 13 D-47.

  `assistantApi.ts` passes every answer through `parseAnswer(json): Answer`, a hand-written whitelist copy. It drops unknown fields (so `raw_output_text` and `matched_excerpt` can never reach a component), maps a non-`https:` `url` to `null`, and throws `ApiError("…", "invalid_answer", 0)` on an unknown segment or block kind.
- **D-04 Consumed record shapes** (14 D-27/D-31):
  - `InsightResponse {insight_id, inference_id, slide_id, language, status, stage, tokens_out, job, outcome, answer, error:{code,message}|null, synthetic, honesty_level, index_id, is_current, created_at, finished_at}`.
  - `QATurnResponse {qa_id, conversation_id, inference_id, turn_index, language, question_text, suggested_key, route_category, status, stage, tokens_out, job, outcome, answer, error, synthetic, created_at, finished_at}`.
  - `ConversationResponse {conversation_id, inference_id, language, turns, stale}`. A 404 `conversation_not_found` is treated as an empty history.
  - `AssistantStatus` = `assistant-status/1`: `enabled`, `llm.state`, `index.state`, `gpu{state, holder}`, `queue`, `versions`, `test_mode`, `can_generate`, `reasons[]`.
  - Job stages: `queued | waiting_gpu | retrieving | loading_model | generating | validating | persisting | completed | failed`. An unknown stage maps to `assistant.stage.working`. A `job.message` matching `attempt (\d)/(\d)` shows `assistant.stage.repair_attempt`.
- **D-05 Bounded owner-module completions.** These are the only edits to Phase 13/14 code, each with a test in the owner's test file:
  - (a) `wsi_ai/generation/safety_texts.py`: `load_safety_texts(version="v1", *, name="safety_texts")` gains the `name` parameter, so `report_ui_texts` loads through the same loader. Insight identity hashes only `safety_texts.v1.yaml`, so existing `ins_`/`ans_` IDs are unchanged (tested).
  - (b) Phase 14's safety-texts route merges the `report_ui_texts` keys into `texts`, adds them to `unverified_keys`, and adds `report_ui_version`.
  - (c) `wsi_ai/generation/testing/fake_scenarios.py` gets scenario `e2e_mixed`:
    - insight → `compliant_insight_{lang}`;
    - follow-up → `compliant_followup_{lang}`;
    - a sanitised question containing `E2E-REPAIR` → first reply violates R-DOSE-01, the second complies (`repaired`);
    - `E2E-FALLBACK` → `always_dose` (`fallback`).
    - The language is read from the schema's `language` enum.
  - (d) `wsi_ai/workers/assistant_store.py` gets `REPORT_ID_PATTERN = re.compile(r"^rep_[0-9a-f]{16}$")`, migration `(2, SCHEMA_V2_REPORTS)` and the report DAO (D-42).
  - (e) `AssistantStatusPanel.tsx` gets an optional `status` prop; when it is given, the panel does not poll.
  - (f) Only if 13-04's `attribution.as_at` is a bare date rather than the full sentence "Information from the NHS website, as at DDMMYY": fix it in `attribution.py`. The UI never composes attribution text.
  - (g) `wsi_ai/workers/errors.py` `KNOWN_ERROR_CODES` / `PUBLIC_MESSAGES` gain the D-54 codes.
- **D-06 One fixture set** in `src/frontend/src/features/assistant/__fixtures__/answers/`:
  - `insight_generated_en`, `insight_generated_vi_from_en`, `followup_repaired_en`, `followup_fallback_en`, `followup_refused_dosage_en`, `followup_urgent_en`, `followup_crisis_en`, `insight_synthetic_en`, `attribution_mix_vi` (NCI-, CDC- and NHS-style items, one NHS item with `snippet: null` and `snippet_withheld: "grounding_only"`), `xss` (`<img src=x onerror=alert(1)>`, `javascript:` URL), all `.json`;
  - `xss_extra_fields.json`: `xss` plus `raw_output_text` / `matched_excerpt`.

  `src/backend/tests/test_answer_contract_fixtures.py` validates every fixture except `xss_extra_fields` against Phase 13's `AnswerContract`, and asserts that `xss_extra_fields` is **rejected** (`extra="forbid"`). The Python PDF tests (D-62) reuse the same files.

### B. Frontend structure (new code under `src/frontend/src/features/assistant/`)
- **D-07 Files:**
  - pure modules: `types.ts`, `ids.ts`, `parseAnswer.ts`, `answerModel.ts` (`mergeAdjacentCites`, `flattenAnswerText`, `hoistEmergencyFirst`, `findInvalidCites`, `badgeFor`), `availability.ts`;
  - hooks: `usePoll.ts`, `useAssistantStatus.ts`, `useBackendTexts.ts`, `useInsight.ts`, `useConversation.ts`;
  - components: `AnswerRenderer.tsx`, `CitationChip.tsx`, `SourcesList.tsx`, `OutcomeBadge.tsx`, `UnverifiedTag.tsx`, `EvidenceDrawer.tsx` + `EvidenceDrawerContext.tsx`, `InsightPanel.tsx`, `QAChat.tsx`, `QuestionInput.tsx`, `SuggestedQuestions.tsx`, `ReportPanel.tsx`, `AboutLicences.tsx`, `AssistantSection.tsx`;
  - one `*.test.ts(x)` per module; styles in `src/frontend/src/styles/assistant.css`, imported in `main.tsx`.
  - New token: `--warn: #e0a84a`, measured at 8.2:1 on `--bg-elev #161a21`. The other badges use the existing tokens (`global.css:2-14`).
- **D-08** `services/api.ts` exports `jsonOrThrow` (`:36-50`) and `postJson` (`:392-398`), which are private today. `ApiError` keeps its constructor `(message, code, status)` (`:52-61`).
- **D-09 `ids.ts`.** `ID_PATTERNS = {inf: /^inf_[0-9a-f]{16}$/, ins, ans, conv, qa, rep, idx, chk}`, all of the form `^prefix_[0-9a-f]{16}$` (R-17). An invalid ID throws `new ApiError("Invalid id", "invalid_id", 0)` before any fetch.
- **D-10 `usePoll(fn, {active, intervalMs = 1000})`** matches `AnalysisPanel.tsx:21`. It never overlaps requests, stops on a terminal status or on unmount, and is safe under `<StrictMode>` (`main.tsx:7`). POSTs happen only in click handlers, never in effects.
- **D-11 Placement.**
  - `AssistantSection({inferenceId, slideId, screening, modelAvailable})` mounts in the tab that hosts Phase 14's `AssistantStatusPanel`. That is the Screening tab per REPORT-UI §3.1, unless 14-03-SUMMARY says otherwise. It sits after the model card, in this order: status line → InsightPanel → QAChat → ReportPanel → AboutLicences. It carries `data-testid="assistant-section"`.
  - It owns one `useAssistantStatus()` (5 s poll while visible) and passes it to `AssistantStatusPanel` (D-05e).
  - `EvidenceDrawerProvider` wraps `.app__body` in `App.tsx`. The drawer renders inside `<main className="app__main">` (`App.tsx:64-77`; `position: relative` at `global.css:104`): absolute, right edge, 420 px wide, full width at ≤ 980 px (`global.css:272`).

### C. Answer rendering (UI-01)
- **D-12 `AnswerRenderer({answer, answerKey})`.**
  - Container: `lang={answer.language}`.
  - `text` segments become React text nodes (NFC). `cite` segments become `CitationChip`s. `model_ref` becomes a non-interactive `[M]` tag with `aria-label` from `evidence.model_ref_aria`.
  - `title` renders as an `<h4>`; `bullets` as `<ul>`.
  - Callouts render as `role="note"` with `data-variant`, and variant `synthetic` gets `data-testid="synthetic-watermark"`.
  - There is no `dangerouslySetInnerHTML`, `innerHTML` or markdown/HTML renderer.
  - `hoistEmergencyFirst` is defensive: the first non-`synthetic` block must be `emergency` when `safety.route.urgent`. If it is not, the renderer reorders and calls `console.warn`.
  - `fallback` and `refused` answers render no chips.
  - A cite missing from `evidence[]` renders as plain `[n]` plus a `console.warn`.
- **D-13 `CitationChip`.** `<button class="cite-chip" aria-label={t("evidence.chip_aria", {n, title, year})}>[n]</button>`. Adjacent cite segments merge into `[1, 3]`, and each number is its own button. Enter, Space or click call `openEvidence({answerKey, n, answer, invoker})`.
- **D-14 `SourcesList`.** A numbered list under every answer, built from `evidence[]` only (R-16): `citation.text` verbatim, then publisher · year · licence badge. Uncited items (`cited:false`, the fallback's retrieved sources) are listed under `evidence.retrieved_not_cited`. A click opens the drawer. Nobody composes citation strings: web and PDF both print `citation.text` verbatim, which gives Phase 17's C4 check by construction.
- **D-15 `noUnsafeHtml.test.ts`** scans `src/**/*.{ts,tsx}` (node:fs) and fails on `dangerouslySetInnerHTML|\.innerHTML\s*=|react-markdown|markdown-it|marked\(`. Today the codebase has no match (verified by grep).

### D. Evidence drawer (UI-02; CORPUS §6.6; REPORT-UI §4.3)
- **D-16 Element.** `<aside aria-labelledby="evidence-drawer-title" data-testid="evidence-drawer">`, non-modal. It lists all items of the invoking answer, scrolls to item n and highlights it (`data-testid="evidence-item-{n}"`). Each item shows:
  - `[n]` title — publisher, year;
  - section · guideline_context · licence badge (`licence.id`; the tooltip text comes from backend text `licence_names.<id>` when present);
  - the snippet as `<blockquote lang={item.language}>`, verbatim;
  - Phase 13's `attribution.original_language` note when the item language differs from the answer language;
  - `citation.text` + `citation.locator`, then `attribution.credit_line`;
  - `retrieved_at`, formatted with Phase 10's `format.ts`, plus `source_version`;
  - the URL as `<a target="_blank" rel="noopener noreferrer">`, only when it matches `^https://`;
  - retrieval: rank, `fused_score` to 2 dp, methods, facets;
  - `kg_path` as breadcrumbs;
  - `doc_id`/`chunk_id` in monospace, with a copy button (clipboard errors are ignored).
- **D-17 Attribution rules** (all strings come from the contract; the UI never builds them):
  - `translation_notice` is shown only when the answer language is `vi`;
  - `credit_line` is always shown (it carries CDC's no-endorsement statement);
  - `attribution.as_at` is shown when present (NHS);
  - `snippet === null` shows backend text `evidence.grounding_only`; the citation and licence are still shown;
  - `synthetic:true` shows the warning badge `evidence.fixture_warning`.
  - On open, a lazy `GET /api/evidence/{provenance.index_id}/chunks/{chunk_id}` adds `evidence.source_revoked` when `source_status == "revoked"`. A failure is non-blocking and silent.
- **D-18 Focus.** On open, focus moves to the drawer heading (`tabIndex=-1`). Esc or the close button closes the drawer and focuses the invoking chip. Opening a different chip retargets the open drawer.

### E. Insight UX (UI-01; REPORT-UI §4.4; Q-H)
- **D-19 The user starts it** (Q-H default confirmed; the GENERATION §13 auto-submit is rejected).
  - On mount, `useInsight` GETs `/inference/{id}/insights?lang=en` and `?lang=vi`, with **no POST**. It shows the completed `is_current` insight for the UI language. A completed non-current insight is shown with `insight.older_configuration` plus the Generate button.
  - "Generate AI Insight" (`data-testid="insight-generate"`) POSTs once: 200 renders at once; 202 polls `GET /insights/{id}`. There is no "regenerate", because the identity is deterministic.
- **D-20 Progress.**
  - `data-testid="insight-stage"` sits inside `aria-live="polite"` and shows the stage label. During `generating` it adds "· {tokens_out} tokens". **Generation never shows a percentage** (do not reuse `JobProgress`, `AnalysisPanel.tsx:302-320`).
  - A `busy_gpu` status shows `assistant.stage.waiting_gpu_holder` with `gpu.holder.purpose`/`progress_done`/`progress_total`.
  - `ready_cold` shows `assistant.cold_hint`.
  - `failed` shows `[{error.code}] {error.message}` plus a Retry button (a new POST).
- **D-21 Provenance footer:** "Generated by {llm_model} from {evidence.length} evidence passages · {generated_at} · Grounding {sentences_cited}/{sentences_total} sentences cited · {ruleset_version}". For a fallback the grounding part is replaced by the `badges.standard_response.description` text.
- **D-22 Language.** Generation language = UI language (Phase 10 language hook). If only the other language exists, it renders with its own `lang` plus "Generate in {language}". Nothing is ever machine-translated.
- **D-23 Unavailable states.** With the LLM or index unavailable, the panel shows the reason (§G) plus `insight.no_summary` and **never** ungrounded text (GENERATION §2.7). The `<details>` admin hint `ollama pull qwen2.5:7b-instruct-q4_K_M` appears only for `llm_model_missing`.

### F. Follow-up Q&A (UI-03; REPORT-UI §5)
- **D-24** One conversation per (inference_id, language), loaded on mount and whenever the language changes.
- **D-25 Suggested questions** are rendered in API order: `next_steps` and `tests`, the paper's two questions, come first. A click fills the input without sending and remembers `suggested_key`, which is sent only if the text is unchanged. VI items with `unverified:true` show `UnverifiedTag`.
- **D-26 `QuestionInput`.**
  - The counter uses `[...s.normalize("NFC")].length`, which equals Python `len` on NFC.
  - Ask is disabled when the question is empty or over 500 characters. There is no `maxLength` attribute, so an over-long paste shows `qa.question_too_long`. The API accepts up to 4,000 characters and the sanitiser truncates at 500 (14 D-23, 13 D-27); the UI never relies on that truncation.
  - The input is locked while any turn is `queued` or `running`.
  - At 30 turns (`WSI_QA_MAX_TURNS`) or on 409 `conversation_limit_reached`, the UI shows `qa.limit_reached`.
- **D-27 Submit.** 200 means a router-terminal or cached answer, rendered at once. 202 means polling `GET /qa/{qa_id}` every 1 s, with the stage in a live region. A failed turn shows the error plus Retry, which resubmits the same text as a new turn.
- **D-28 Badges.** `badgeFor(answer)` in `answerModel.ts`:
  - `safety.route.urgent` → `emergency` (red; the callout comes first);
  - `route.category == "self_harm"` → `crisis`;
  - `outcome == "refused"` → `out_of_scope`;
  - `repaired` → `safety_edited` (amber), with `<details>` listing the texts for `rules_applied[].message_key` (unknown key → `badges.safety_edited.description`). Removed text never appears; the contract does not carry it;
  - `fallback` → `standard_response` (grey), with its description and no chips;
  - `synthetic` → `synthetic`.

  Labels and descriptions are backend texts `badges.<key>.{label,description}`, because the PDF prints the same badges. Colour is always paired with a text label and a Noto-covered glyph.
- **D-29 Notices** under the input: `qa.stateless_notice` ("Each question is answered independently from the screening result and evidence; earlier answers are not used.") and `qa.storage_notice` ("Questions are stored on this machine.").
- **D-30 History and delete.** Turns render Q then A in `turn_index` order. The question shown is `question_text`, the sanitised and PII-redacted text (14 D-18). "Delete conversation" uses an inline two-step confirm (`qa-delete`, then `qa-delete-confirm`; no `window.confirm`) and calls `DELETE /conversations/{id}`. A 409 `turn_in_progress` shows an error. A stale inference keeps its history read-only: delete stays allowed, asking does not.

### G. Availability matrix (REPORT-UI §3.4 + §5.4)
- **D-31** `assistantAvailability({inferenceId, screening, modelAvailable, status, statusError}) → {insight, qa, report: Reason|null, queued: boolean, coldHint: boolean}`.
  - Reason precedence:
    1. `model_unavailable`;
    2. `no_inference`;
    3. `inference_stale` (`screening.stale`);
    4. `synthetic_refused` (synthetic and not `status.test_mode.synthetic_models_allowed`);
    5. `assistant_disabled` (`enabled:false`);
    6. `llm_unavailable` (`server_unreachable`/`unsupported_version`);
    7. `llm_model_missing`;
    8. `llm_digest_mismatch`;
    9. `index_unavailable` (`index_missing`/`index_invalid`);
    10. `index_incompatible` (`embedder_*`);
    11. `status_unknown` (the status fetch failed).
  - `busy_gpu` is never a disabling reason: it sets `queued`. `ready_cold` sets `coldHint`.
  - `report` is disabled only by reasons 1–4. With the LLM offline or the index missing the PDF is still allowed, and its Insight section says why.
  - The router-terminal Q&A path works while the LLM is down (14 D-25). Ask stays **disabled** for reasons 6–11 anyway (REPORT-UI §5.4): one reason line is clearer than partial availability. This is recorded as a deliberate UX choice (Claude's discretion to revisit).
- **D-32** Every reason maps to the frontend chrome key `assistant.reason.<reason>`, shown on one line with `data-testid="assistant-disabled-reason"`. The wording follows REPORT-UI §3.4 and GENERATION §2.7, for example "Evidence index not built — grounded insight unavailable".

### H. Texts, i18n and UNVERIFIED markers (R-21, D4)
- **D-33 Single-source rule.** A string printed in both the web UI and the PDF, and every safety or framing string, is a **backend text**. UI-only chrome (about 70 keys under `assistant.*`, `evidence.*`, `qa.*`, `report_ui.*`) goes in Phase 10's `src/frontend/src/i18n/{en,vi}.ts`, where `tsc` enforces key parity.
- **D-34** New file `src/ai/wsi_ai/generation/texts/report_ui_texts.v1.yaml`:
  - Same schema as Phase 13: `safety-texts/1`, `{en, vi}` per key, `texts_version: report-ui-1.0.0`, `review: {vi: UNVERIFIED, reviewer: null, reviewed_at: null, record: null}`.
  - Keys:
    - `report.{title, subtitle_en, badge, generated_at, language_review_note}`;
    - `report.footer.{page, of, not_diagnostic}`;
    - `report.section.{slide, top_patches, screening, model_card, insight, qa, references, provenance}`;
    - `report.qa.{user_question, ai_reply}`;
    - `report.insight_unavailable.{llm_unavailable, index_unavailable, not_generated}`;
    - `report.references.not_cited`;
    - `report.provenance.*` labels;
    - `badges.{safety_edited, standard_response, out_of_scope, emergency, crisis, synthetic}.{label, description}`;
    - `qa.{stateless_notice, storage_notice}`;
    - `insight.{heading, no_summary, older_configuration}`;
    - `evidence.{grounding_only, fixture_warning, source_revoked, retrieved_not_cited}`;
    - `about.{nci_credit, cdc_statement, ogl_statement, tcga_acknowledgement}` (the TCGA text is copied from Phase 6 DATA-06);
    - `licence_names.<licence_id>`.
  - Values: `report.title` = "AI Screening Support Report" (VI "Báo cáo hỗ trợ sàng lọc bằng AI", UNVERIFIED); `report.footer.not_diagnostic` = "Not for diagnostic use".
  - It **never duplicates** Phase 13 keys (`banner`, `disclaimer`, `closing_statement`, `synthetic_watermark`, `heatmap_note`, `attribution.*`, `safety_messages.*`, `heading.*`, `fallback_notice.*`). Those are read from `safety_texts.v1.yaml`.
- **D-35** `useBackendTexts(lang)` fetches the merged `/assistant/safety-texts` once per language per session. It does single-pass `{name}` substitution (the same placeholder syntax as Phase 13's `.get`; UNVERIFIED) and returns text nodes only.
- **D-36** Numbers and dates use Phase 10's `format.ts`. Measured on this machine (Node 24.18 ICU): vi-VN percent gives "87,4%" (no space) and en gives "87.4%". The Python `wsi_ai/reporting/formatting.py::format_percent(p, lang)` must match. A shared case file `src/ai/tests/fixtures/reporting/format_cases.json` is read by both pytest and a vitest test. The PDF prints dates as ISO-8601 UTC only.
- **D-37 Markers.**
  - `UnverifiedTag` (`data-testid="vi-unverified"`) appears next to:
    - VI answers with `language_review == "UNVERIFIED"`;
    - VI backend texts listed in `unverified_keys`;
    - VI suggested questions with `unverified`.
  - A persistent VI chrome notice comes from Phase 10's marker mechanism. If Phase 10 has none, create `src/frontend/src/i18n/viReview.ts` with `export const VI_REVIEW_STATUS: "unverified" | "reviewed"`.
  - The state is derived only from the review record (§P).
  - VI PDFs print `report.language_review_note` in the header unless the snapshot's `language_review == "reviewed"`.

### I. Report snapshot, identity, persistence (RPT-02; R-17, R-18)
- **D-38 `ReportSnapshot` (`report-snapshot/1.0`).** Pydantic, `extra="forbid"`, frozen, in `src/ai/wsi_ai/reporting/snapshot.py`. It is torch-free and weasyprint-free, and holds no timestamps of its own, no paths and no raw LLM output. Fields:
  - `schema_version`, `language`, `synthetic`, `honesty_level`, `model_provenance`, `language_review`;
  - `texts{safety_texts: "ver@sha12", report_ui_texts: "ver@sha12", resolved: {key: text}}` — only the keys the template uses, so the PDF text is frozen in the snapshot;
  - `slide{slide_id, slide_version_short (sha256(slide_version)[:12]), level0_width, level0_height, mpp_x, mpp_y, vendor}`;
  - `inference{inference_id, pipeline_version, extraction_id, model_id, model_version, model_weights_sha256_12, encoder_ids[], feature_cache_ids[], created_at}`. Single-encoder results normalise `encoder_id` into a one-item list;
  - `screening` (the Phase 10 screening payload: predicted class and display name, class list, probabilities, calibrated, scope and confidence notes);
  - `model_card` (the Phase 10 summary fields);
  - `heatmap{available, layer:"attention", norm:"rank", top_pct:100, renderer_version, legend_stops[9], stats{effective_patches, top10_mass}}`;
  - `top_patches[≤ WSI_REPORT_TOP_K] {rank, patch_index, x_level0, y_level0, width_level0, height_level0, attention, rank_pct}`;
  - `insight{included, insight_id, unavailable_reason: llm_unavailable|index_unavailable|not_generated|null, answer: AnswerContract|null}`;
  - `qa[{qa_id, turn_index, question_text, suggested_key, answer}]`;
  - `references[{n, cited, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, citation_text, locator, url, licence_id, language, credit_line, translation_notice, as_at}]`;
  - `provenance{llm_provider, llm_model, llm_model_digest, prompt_set_version, ruleset_version, router_version, glossary_version, texts_versions, index_id, kg_version, embedding_model, renderer:"weasyprint", renderer_version (importlib.metadata, no import), template_sha256, fonts_manifest_sha256, app_version, git_commit}`;
  - `acknowledgements[]` (text keys).
- **D-39 Identity.**
  - `canonical_json = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` over NFC strings.
  - `content_sha256 = sha256(canonical_json(snapshot.model_dump(mode="json")))`.
  - `report_id = "rep_" + sha256(b"report/1.0|" + content_sha256.encode()).hexdigest()[:16]`.
  - The "generated at" shown in the PDF is the row's `created_at`, which is not hashed.
- **D-40 Report-global citations.** `references.renumber(insight, qa) -> (answers', references)` merges evidence by `(chunk_id, source_id, source_version)` in first-appearance order: insight first, then Q&A by `turn_index`. It rewrites `cite` numbers in **copies** of the answers. Uncited fallback sources get numbers too, with `cited:false`. The web keeps per-answer numbering; parity ignores the markers (D-62).
- **D-41 `ReportService.create_report(inference_id, req)`:**
  1. Validate IDs → 404 `inference_not_found`.
  2. Resolve a completed inference with `AnalysisService.get_inference` (`analysis_service.py:313-332`).
  3. Check staleness → 409 `stale_inference` (Phase 10 check).
  4. Synthetic model and not `allow_synthetic_models` (`config.py:67-68`) → 409 `synthetic_model_refused`.
  5. The model is not in the registry → 404 `model_unavailable` (`model_registry.py:88-94`).
  6. Selection → 422 `invalid_report_selection`:
     - `insight_id` given: it must be a completed insight of this inference and language;
     - omitted: the completed `is_current` insight, else `unavailable_reason` from the cached status (`llm_unavailable`/`index_unavailable`) or `not_generated`;
     - `qa_ids: null` → all completed turns (cap `WSI_REPORT_MAX_QA_PAIRS` = 30); `[]` → none; given → completed turns of that conversation only;
     - failed turns are never included.
  7. Build the snapshot → `report_id`.
  8. Existing row:
     - `completed` with its PDF present → 200;
     - `queued`/`running` with an active job → 202, same job;
     - `failed` → reset to `queued` and resubmit → 202.
  9. Otherwise write `report.json` (tmp dir + `atomic_publish_dir`, `patch_manifest.py:149-157`), insert the row as `queued`, then `jobs.submit("report_pdf", slide_id, dedup_key=report_id, spec)` → 202.

  Answers are read through Phase 14's `read_answer(..., expected_sha256)`. The LLM and index state never block a report.
- **D-42 `reports` table.**
  - Phase 14's `SCHEMA_V1` table is kept. Migration 2 in `assistant_store.py` (`PRAGMA user_version` 1 → 2, idempotent, `PRAGMA table_info` checked inside `BEGIN IMMEDIATE`) adds `stage TEXT`, `render_ms INTEGER`, `renderer TEXT`, `updated_at TEXT`, `insight_included INTEGER NOT NULL DEFAULT 0` and `qa_count INTEGER NOT NULL DEFAULT 0`.
  - DAO on `AssistantStore`: `insert_report(row)`, `get_report(report_id)`, `list_reports(inference_id, language=None, limit=50)`, `set_report_status(report_id, status, *, stage=None, job_id=None, error_code=None, error_message=None)`, `complete_report(report_id, *, pages, pdf_bytes, pdf_sha256, render_ms, renderer)`, `delete_report(report_id)`.
- **D-43 Files** under `data/processed/<slide_id>/reports/<report_id>/`:
  - `report.json` = `{"schema_version":"report-file/1.0", report_id, content_sha256, content: <snapshot>}`, written by the API;
  - `report.pdf` and `render.json`, written by the worker with file-level `os.replace` from `*.tmp-<rand8>`. The PDF goes first and the row update last, so `report.json` is never removed;
  - `render.json` = `{renderer, renderer_version, render_ms, image_ms, pages, pdf_bytes, pdf_sha256, peak_rss_mb, fonts_manifest_sha256}`, with no paths.
- **D-44 Reconciliation on GET.** A non-terminal row whose job failed or crashed (`worker_crashed`, `job_service.py:151-154`) is marked `failed` with the job's code. Failed rows are never served as reports.

### J. PDF renderer (RPT-01; R-20; REPORT-UI §6)
- **D-45 Package `src/ai/wsi_ai/reporting/`.**
  - `__init__.py` has no imports.
  - API-safe modules: `snapshot.py`, `references.py`, `formatting.py`, `text_parity.py`, `pdf_checks.py`, `paths.py` (`report_dir(processed_dir, slide_id, report_id)` with a containment check).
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
    2. slide overview: original | heatmap side by side, CSS legend, Phase 13 `heatmap_note` caption ("association, not localisation"), the concentration statistic;
    3. top-k patches: a 4×2 grid with rank and level-0 coordinates;
    4. screening output: model-predicted subtype, fixed class list, scope, "model confidence (not severity)" per class, calibrated tag; model-card summary; honesty badge;
    5. AI Insight: blocks rendered like the web, with `[n]` markers and badges, or the `report.insight_unavailable.*` text;
    6. Q&A as "User question" / "AI reply" pairs;
    7. references (source language, `lang` attribute, `cited:false` items under `report.references.not_cited`);
    8. provenance appendix plus site-level statements for the cited publishers (`about.*`) and the TCGA acknowledgement when the model card says TCGA;
    9. Phase 13 `closing_statement`.
  - Never included: paths, host names, raw output, slide file names or `display_name`.
- **D-48 CSS.**
  - `@page {size: A4; margin: 18mm 16mm 20mm}`.
  - `@bottom-center {content: string(page_label) " " counter(page) " " string(of_label) " " counter(pages) " · " string(report_id) " · " string(not_dx)}`, set through `string-set` from hidden elements, so text is never interpolated into CSS. EN output reads "Page X of Y · rep_… · Not for diagnostic use"; VI uses the VI texts.
  - Synthetic: a `position: fixed` rotated `.watermark` repeats on every page.
  - `font-family: "Noto Sans"`, IDs in `"Noto Sans Mono"`, `hyphens: manual`, `font-variant-ligatures: none`, left-aligned, `break-inside: avoid` on blocks. No glyphs outside Noto.
- **D-49 Fonts.**
  - Vendor `NotoSans-{Regular,Bold,Italic,BoldItalic}.ttf` and `NotoSansMono-Regular.ttf`, copied from the system package `fonts-noto-core 20201225-2`. Measured sha256 prefixes: Regular `89c3c497`, Bold `e83493c9`, Italic `5d7618dd`, BoldItalic `4315b26e`, Mono `6b692c4b`; 2,603,336 B in total.
  - Add `OFL.txt` (the OFL-1.1 text from `/usr/share/doc/fonts-noto-core/copyright`) and `fonts.sha256` (sha256sum format).
  - `fonts.verify_fonts() -> FontSet` raises `FontIntegrityError` on any mismatch. There is no system-font fallback.
  - `fonts.font_face_css(font_set)` builds the `@font-face` rules as `data:font/ttf;base64,…` in Python, passed as a separate `CSS(string=…)`.
- **D-50 Fetcher.** `make_url_fetcher()` serves only `data:` URLs (delegating to WeasyPrint's default fetcher for them). Any other scheme — `file:`, `http(s):`, relative — raises `ReportAssetRefusedError`, logged without the URL query. Input is `HTML(string=…, base_url=None, url_fetcher=…)`. The v70 fetcher/`write_pdf` signatures are **UNVERIFIED**: task C1 probes the installed 70.x (and reads the Phase 4 SPK-05 notes) before any template work.
- **D-51 Assets.** `assets.render_report_assets(snapshot, *, slide_path, extraction_dir, inference_dir, overview_max_px, top_k) -> ReportAssets`, called in the worker with its own OpenSlide handle (ADR-13):
  - overview original and heatmap composite through Phase 10's overview function (name UNVERIFIED), long side ≤ `WSI_REPORT_OVERVIEW_MAX_PX` (1600), JPEG q85;
  - top-k tiles through `load_patch_manifest(extraction_dir).patch_record(i)` (`patch_manifest.py:272,305`) and `read_patch(osr, record, config)` (`patch_extraction.py:263`), 256 px, JPEG q85;
  - everything is passed as `data:image/jpeg;base64,…`.

### K. `report_pdf` job (kind registered by Phase 14; runner from here)
- **D-52 Runner.** `wsi_ai.reporting.job:run_report_pdf_job(spec: dict, progress) -> dict`, dispatched by Phase 14's registry (`runner(spec, progress)`, which replaces `analysis_worker.py:52-57`).
  - Spec: `{kind_version: 1, report_id, slide_id, inference_id, slide_path, expected_slide_version, processed_dir, extraction_dir, assistant_db, top_k, overview_max_px}`. These are internal paths; `JobInfo` never exposes the spec.
  - `dedup_key = report_id`, lane `cpu`, priority 10 (R-02).
- **D-53 Stages**, reported as `(stage, i, 5)` through `ThrottledProgress` (`analysis_worker.py:34-49`):
  1. `loading_snapshot`: re-hash `content`; a mismatch → `report_snapshot_invalid`.
  2. `rendering_images`: checks `slide_file_version` (`slide_identity.py:32`) against the spec first → `stale_inference`.
  3. `rendering_pdf`.
  4. `verifying`: `%PDF-` header, pages > 0, sha256.
  5. `publishing`: files, then `complete_report`.

  Result: `{report_id, pages, pdf_bytes, pdf_sha256, render_ms}`. `peak_rss_mb` comes from `resource.getrusage`.
- **D-54 Worker errors** carry an `error_code` class attribute (14 D-09 protocol): `report_renderer_unavailable` (Phase 14; weasyprint missing, reported honestly), `report_font_integrity`, `report_asset_refused`, `report_render_failed`, `report_snapshot_invalid`, and `stale_inference` (reused). Each gets a fixed EN `PUBLIC_MESSAGES` entry. The row is set to `failed` with the same code.
- **D-55 Torch-free.** This relies on Phase 14's `sys.modules`-guarded CUDA release, which replaces `analysis_worker.py:200-206`: `release_cuda_memory` imports torch (`runtime/device.py:121-128`). `test_report_pdf_job_subprocess_torch_free` asserts the worker log shows `torch_loaded=False`.

### L. Report API (RPT-02)
- **D-56 Routes** in `src/backend/app/api/routes/reports.py`, included after `main.py:92-96`:
  - `POST /api/inference/{inference_id}/reports` → 202 `ReportInfo` (with job), or 200 when completed;
  - `GET /api/reports/{report_id}`;
  - `GET /api/reports/{report_id}/pdf` → `FileResponse` `application/pdf`, or 409 `report_not_ready`;
  - `GET /api/inference/{inference_id}/reports?lang=` → newest first, ≤ 50;
  - `DELETE /api/reports/{report_id}` → 204, removes the row and the directory; 409 `report_busy` while its job is active.

  `ReportService(settings, analysis_service, job_service, assistant_store, status_service)` is wired in the lifespan after `AnalysisService` (`main.py:70`), with `get_report_service` in `deps.py` (the `:40-41` pattern). DELETE in CORS (`main.py:89`) is Phase 14's; add it if missing.
- **D-57 Schemas** in `src/backend/app/schemas/reports.py`, all with `extra="forbid"`:
  - `ReportCreateRequest {language: Literal["en","vi"]; insight_id: str|None = None; qa_ids: list[str]|None = None (max 30)}`.
  - `ReportInfo {report_id, inference_id, slide_id, language, status, stage, job: JobInfo|None, pages, pdf_bytes, pdf_sha256, content_sha256, synthetic, insight_included, qa_count, created_at, finished_at, error: {code, message}|None, download_url: str|None}`. `download_url` is the API path `/api/reports/{id}/pdf`, never a filesystem path.
- **D-58 Errors** in `app/errors.py`, following the `WsiError` pattern (`:23-31`) and appended after `:131`:
  - new: `ReportNotFoundError` `report_not_found` 404 (also for a malformed `rep_`); `ReportNotReadyError` `report_not_ready` 409; `ReportBusyError` `report_busy` 409; `InvalidReportSelectionError` `invalid_report_selection` 422;
  - reused: `InferenceNotFoundError` (`:124-126`), `ModelUnavailableError` (`:109-111`), Phase 10 `stale_inference`, Phase 14 `synthetic_model_refused`.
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

  The user adds these to `.env.example` (an agent deny rule blocks that file).

### M. Report UI (RPT-02)
- **D-60 `ReportPanel`** (`data-testid="report-panel"`):
  - a language select (default: the UI language) and one checkbox per completed Q&A turn of that language's conversation (default all; REPORT-UI §6.4 item 8);
  - "Create AI Screening Support Report (PDF)" (`report-create`) → POST → poll `GET /reports/{id}` every 1 s → `<a href={download_url} download data-testid="report-download">`;
  - history (`report-history`): created_at, language, pages, size, status, download, and delete with a two-step confirm;
  - disabled reasons from §G, where only reasons 1–4 disable it; a stale inference keeps its history read-only.

### N. PDF checks and measurement (RPT-03)
- **D-61 `pdf_checks.py`**: `pdf_text(path, page=None)` (`pdftotext -enc UTF-8 [-f i -l i]`), `pdf_fonts(path) -> list[FontRow]`, `pdf_info(path)`, and `check_report_pdf(path, *, language, report_id, synthetic, expected_texts) -> dict[str, bool]`. There is also a CLI, `python -m wsi_ai.reporting.pdf_checks check PDF --language en --report-id rep_… [--synthetic]`, which prints JSON and is used by Playwright and Phase 17. Tests skip with a reason when `/usr/bin/pdftotext` is missing (present here). Checks:
  - `pdfinfo` Title == "AI Screening Support Report";
  - the text contains the banner, the closing statement, `report_id` and, for VI, the probe "Ung thư biểu mô tế bào vảy — ệ ở ữ ỹ Đ" (REPORT-UI §9.2);
  - every pdffonts row is `NotoSans*`/`NotoSansMono*` with emb, sub and uni all yes;
  - no match of `/(home|media|mnt|tmp|usr|var|root)/|data/processed|file://|[A-Za-z]:\\` in the text, `pdfinfo` output or the raw PDF bytes;
  - on every page (`-f i -l i`): the footer, and the watermark iff synthetic;
  - no "Diagnosis Report" and no "Detected Disease" (P9).
- **D-62 Parity.** `text_parity.flatten_answer_text(answer)` (Python) and `flattenAnswerText` (TS) share one definition: block titles plus text segments in order, NFC, collapse whitespace, drop cite and model markers.
  - PDF side: per-page text minus the footer line and watermark strings, joined, then `normalize_for_parity` (NFC, strip `\[(?:\d+(?:,\s*\d+)*|M)\]`, U+00AD, collapse whitespace).
  - Test: each block's flattened text from the D-06 fixtures occurs in the normalised PDF text. The vitest asserts `AnswerRenderer` `textContent` normalises to `flattenAnswerText`.
- **D-63 Benchmark.** `experiments/benchmarks/benchmark_report_render.py --runs 5 [--report-id rep_…] --out experiments/benchmarks/report_render.json`.
  - Records p50/max `render_ms`, `image_ms`, pages, bytes and `peak_rss_mb` for EN and VI.
  - Each row carries `honesty_level`: SYNTHETIC-TESTED for fixture snapshots, REAL-VERIFIED for a real TCGA report.
  - Budget: ≤ 5 s for 5 pages (E, UNVERIFIED).

### O. E2E and accessibility (UI-04; REPORT-UI §9.3)
- **D-64 Harness.**
  - `vite.config.ts` reads `process.env.WSI_API_PROXY_TARGET ?? "http://localhost:8000"` for both proxies (`:13`, `:22`).
  - `global.setup.ts` extends `:47-65`. Four uvicorns get their own temp `WSI_*` dirs (including `WSI_ASSISTANT_DIR` and `WSI_INDEXES_DIR`, so no run writes into the repo's `data/`), and four `vite preview` servers on 4173–4176 each get their own `WSI_API_PROXY_TARGET`:

    | Backend | Configuration | Serves |
    |---|---|---|
    | :8000 | unseeded | unchanged `viewer.spec.ts` |
    | :8001 | seeded; `WSI_ALLOW_SYNTHETIC_MODELS=true`, `WSI_LLM_PROVIDER=fake`, `WSI_LLM_FAKE_SCENARIO=e2e_mixed`, `WSI_ALLOW_FAKE_LLM=1`, `WSI_RETRIEVER=fixture` | main flows |
    | :8002 | seeded; `WSI_LLM_PROVIDER=ollama`, `WSI_OLLAMA_HOST=http://127.0.0.1:9`, fixture retriever | LLM offline |
    | :8003 | seeded; fake LLM, `WSI_RETRIEVER=graphrag`, empty `WSI_INDEXES_DIR` | index missing |

  - `playwright.config.ts` (`:6-14`) gets `projects`: `viewer` (4173), `assistant` (4174: `assistant|report|a11y` specs), and `llm-offline` (4175) and `index-missing` (4176), which use `assistant-states.spec.ts` with `grep: /@llm-offline/` and `/@index-missing/`. `workers: 1` is kept.
  - The setup logs the RSS of every process once.
  - Seeding: `src/backend/scripts/seed_e2e_fixture.py --root DIR` (extend Phase 10's seeder if it exists; one implementation). It reuses `make_pyramidal_tiff` (`scripts/make_synthetic_wsi.py:14`) and Phase 14's torch-free `tests/assistant_fixtures.py` checkpoint/result writers. It writes a Phase 2 manifest (`write_patch_manifest`, `patch_manifest.py:77`), and `attention.h5` with the datasets of `inference/pipeline.py:204-210` and a planted peak. It never imports torch.
- **D-65 Specs.**
  - `assistant.spec.ts` (4 tests):
    - generate → stages → chips → drawer with the fixture badge → Esc returns focus;
    - the two paper questions from suggestions → cited answers;
    - dosage → immediate "Out of scope"; "I am coughing up blood" → emergency callout first; `E2E-REPAIR` → "Safety-edited";
    - VI toggle → `<html lang="vi">`, answer `lang=vi`, evidence `lang=en` plus the original-language note and `vi-unverified` tags.
  - `assistant-states.spec.ts`: `@llm-offline` and `@index-missing` each show disabled insight/Q&A with the reason text while the PDF stays allowed.
  - `report.spec.ts` (EN + VI): create → `page.waitForEvent("download")` → `execFileSync(VENV_PY, ["-m","wsi_ai.reporting.pdf_checks","check",…])` returns all true.
  - `a11y.spec.ts`: four states.
- **D-66 axe.**
  - devDependencies `axe-core@4.13.0` and `@axe-core/playwright@4.13.0` (MPL-2.0).
  - vitest: `axe.run(container, {rules: {"color-contrast": {enabled: false}}})` → zero violations.
  - Playwright: `new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).include('[data-testid="assistant-section"]').include('[data-testid="evidence-drawer"]').exclude(".openseadragon-canvas")` → zero violations in four states: insight rendered, drawer open, chat with badges, report history.
  - A full-page scan is logged but not gating. It will flag the known unlabelled `<select>`s at `AnalysisPanel.tsx:169,244`; add them to TODO.
  - A manual keyboard-only pass is recorded in `15-UAT.md`.

### P. Vietnamese review gate (UI-05; R-21; Q-F)
- **D-67 Scope file** `experiments/i18n/vi_review_scope.yaml`:
  - `src/frontend/src/i18n/vi.ts`;
  - `src/ai/wsi_ai/generation/texts/{safety_texts.v1,report_ui_texts.v1,suggested_questions.v1}.yaml` (the VI entries, including class display names and fixed blocks);
  - `knowledge/glossary/nsclc_terms.en-vi.yaml` (13 D-24).
- **D-68 Packet.**
  - `cd src/frontend && npx vite-node scripts/export-i18n.ts --out ../../data/reviews/i18n_export.json` (the `vite-node` bin is present).
  - Then `experiments/i18n/build_vi_review_packet.py --scope … --frontend-export … --out data/reviews/vi_review_packet_v1/` writes `packet.md` and `packet.csv` with the columns `item_id, file, key, context, en, vi_current, verdict(ok|change|reject), vi_proposed, note`.
  - `data/reviews/` needs Phase 4 HYG-01 (`data/*` ignored); today it is **not** ignored (checked with `git check-ignore`).
- **D-69 Record.** After the returned CSV is applied, write `knowledge/reviews/language/vi_wording_v1.yaml`:
  - `schema: vi-review/1.0`, `reviewer{display, qualification}`, `reviewed_at`, `packet_sha256`, `counts{ok, changed, rejected}`, `scope[{path, sha256_after}]`.
  - The review blocks flip to `reviewed`, and the versions bump under Phase 13's pin rule (13 D-62: `texts_version`, `glossary_version`, `version_pins.json`), which intentionally gives new `ins_`/`ans_` IDs.
  - `src/ai/tests/test_vi_review_record.py`:
    - record present → every scoped file's sha256 equals `sha256_after` and every marker is reviewed;
    - record absent → every marker is unverified.
  - A later VI edit therefore fails CI until it is re-reviewed.
- **D-70 Closure.** UI-05 is REAL-VERIFIED only with the record and a green hash test. Otherwise UI-05 is BLOCKED, the markers stay, and **the phase is not closed** (ROADMAP criterion 4).

### Q. Security and privacy (ASVS L1; `security_enforcement` on)
- **D-71**
  - XSS impossible by construction (D-03, D-12, D-15).
  - PDF injection blocked by autoescape plus the `data:`-only fetcher. A test puts `<img src=file:///etc/passwd>` in a question and asserts it renders literally.
  - Path traversal blocked by ID regexes plus the containment check (D-59).
  - Limits: 500 characters, 30 turns, 30 PDF pairs.
  - No raw output, paths, hosts or PIDs in any response (a schema walk plus a scan of response bodies).
  - Questions stay local: report code logs IDs and stages only, and only turns the user ticked are printed.

### Claude's Discretion
- CSS layout, spacing, badge styling and drawer animation within the tokens. Noto-covered glyphs only.
- Process orchestration inside `global.setup.ts`, as long as the four D-64 configurations exist and `viewer.spec.ts` is unchanged.
- Whether Ask stays enabled for router-only questions while the LLM is down (default: disabled, D-31).
- Jinja macro split, internal DAO helpers, and whether the PDF includes the least-attended row (default: no).
- EN chrome wording. VI wording is subject to UI-05.
</decisions>

<plan_breakdown>
## Plan Breakdown

### 15-01: AnswerRenderer + CitationChip + EvidenceDrawer + Insight generation UX
- **Objective:** A cited, attribution-correct, XSS-proof AI Insight that the user starts and that polls honestly.
- **Requirements:** UI-01, UI-02; the vitest/axe part of UI-04.
- **Files:**
  - create `features/assistant/{types,ids,parseAnswer,answerModel,availability,usePoll,useAssistantStatus,useBackendTexts,useInsight}.ts`, `{AnswerRenderer,CitationChip,SourcesList,OutcomeBadge,UnverifiedTag,EvidenceDrawer,EvidenceDrawerContext,InsightPanel,AboutLicences,AssistantSection}.tsx`, `__fixtures__/answers/*.json`, and the tests;
  - create `services/assistantApi.ts`, `styles/assistant.css`, `src/ai/wsi_ai/generation/texts/report_ui_texts.v1.yaml`, `src/ai/tests/test_report_ui_texts.py`, `src/backend/tests/test_answer_contract_fixtures.py`;
  - modify `services/api.ts` (exports), `App.tsx` (provider), the Phase 10 Screening tab (mount), `i18n/{en,vi}.ts`, `main.tsx` (css), `package.json` (`axe-core`), and the D-05 a/b/e/f owner modules with their tests.
- **Tasks:**
  1. Task 0 seam audit (D-01) + `types.ts`/`assistantApi.ts`/`parseAnswer.ts` + fixtures. *Verify:* `tsc`, `test_answer_contract_fixtures.py`, `parseAnswer.test.ts`.
  2. Pure helpers and availability. *Verify:* `answerModel.test.ts`, `availability.test.ts`.
  3. AnswerRenderer, chips, SourcesList, OutcomeBadge, UnverifiedTag, `noUnsafeHtml`. *Verify:* component tests.
  4. Drawer and attribution (D-05f if needed). *Verify:* `EvidenceDrawer.test.tsx`.
  5. `report_ui_texts` YAML + loader `name` + route merge (D-05a/b); i18n chrome; InsightPanel; AssistantSection; status prop (D-05e). *Verify:* `InsightPanel.test.tsx`, `test_report_ui_texts.py`, the Phase 14 route test.
  6. `axe-core` (approved) and a11y tests.
- **Tests:**
  - `answerModel.test.ts`: `merges adjacent cites`, `flatten strips cites and model refs, NFC, collapses whitespace`, `hoist keeps synthetic first then emergency`, `findInvalidCites flags missing numbers`, `badgeFor maps urgent/self_harm/refused/repaired/fallback/synthetic`.
  - `parseAnswer.test.ts`: `accepts every fixture`, `drops raw_output_text and matched_excerpt`, `rejects unknown segment kind`, `non-https url becomes null`.
  - `availability.test.ts`: one case per D-31 reason, plus `busy_gpu queues but does not disable`, `report allowed with llm offline and index missing`.
  - `AnswerRenderer.test.tsx`: `text nodes and chips`, `img onerror rendered literally (no img element)`, `lang attribute`, `unknown cite plain text plus warn`, `raw fields never rendered`, `fallback has no chips`, `model_ref tag`, `textContent equals flattenAnswerText`.
  - `CitationChip.test.tsx`: `aria-label carries n, title, year`, `Enter and Space open item n`, `merged [1, 3] gives two buttons`.
  - `SourcesList.test.tsx`: `citation.text verbatim`, `uncited listed separately`, `click opens n`.
  - `EvidenceDrawer.test.tsx`: `opens at n and focuses heading`, `Esc returns focus to chip`, `snippet lang=en with original-language note in VI answer`, `https-only link with rel`, `javascript: url not a link`, `translation notice only in VI`, `credit line always`, `NHS as-at`, `withheld snippet shows grounding_only`, `fixture badge`, `KG breadcrumbs and retrieval signals`, `revoked source badge from chunk endpoint`.
  - `InsightPanel.test.tsx` (StrictMode): `no POST on mount`, `current cached insight renders without POST`, `Generate posts once and polls to completion with stage and tokens and no %`, `200 renders immediately`, `repair attempt message`, `failed shows code plus Retry`, `provenance footer`, `disabled reasons`, `older-configuration note`, `EN insight after VI switch offers Generate in Tiếng Việt`, `synthetic watermark block`.
  - `assistantApi.test.ts`: `bad ids rejected without fetch`, `error body maps to ApiError`, `insight/qa/conversation URLs`, `answers pass through parseAnswer`.
  - `noUnsafeHtml.test.ts`; `a11y.assistant.test.tsx` (renderer, drawer, panel states: zero violations); `AssistantStatusPanel.test.tsx::uses injected status without polling`.
  - Python:
    - `test_answer_contract_fixtures.py::{test_frontend_fixtures_validate_against_answer_contract, test_extra_fields_fixture_rejected}`;
    - `test_report_ui_texts.py::{test_schema_and_key_parity_en_vi, test_vi_nfc_and_unverified, test_report_ui_texts_pass_rules_v1, test_no_key_duplicates_safety_texts, test_loader_name_param_keeps_insight_identity}`;
    - Phase 14 `test_assistant_api.py::test_safety_texts_include_report_ui_namespace`.
- **Verification:**
  - `cd src/frontend && npx vitest run src/features/assistant && npx vitest run && npx tsc --noEmit && npx vite build`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_answer_contract_fixtures.py tests/test_assistant_api.py -q && .venv/bin/python -m pytest`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_report_ui_texts.py -q && ../backend/.venv/bin/python -m pytest`
- **Done when:** in `npm run dev` against a fake-provider backend (`WSI_LLM_PROVIDER=fake WSI_RETRIEVER=fixture WSI_ALLOW_SYNTHETIC_MODELS=true`), Generate shows stages, then cited sentences; a chip opens the drawer with correct attribution; Esc returns focus; all suites are green.
- **Wave:** 1, in parallel with 15-03 tasks A–E (they share no files; 15-03 only reads `report_ui_texts.v1.yaml`). It precedes 15-02 and 15-03 F–J.

### 15-02: QAChat (polling, suggested questions, badges, disabled matrix, history/delete)
- **Objective:** Safe, stateless follow-up Q&A with honest progress and badges.
- **Requirements:** UI-03; the vitest/axe part of UI-04.
- **Files:** create `features/assistant/{QAChat,QuestionInput,SuggestedQuestions}.tsx`, `useConversation.ts` and their tests; modify `AssistantSection.tsx`, `assistantApi.ts`, `OutcomeBadge.tsx` (rule expander), `i18n/{en,vi}.ts`, `assistant.css`.
- **Tasks:**
  1. `useConversation` (load per inference/language, submit, poll, delete, retry). *Verify:* hook tests with fake timers.
  2. QuestionInput (NFC counter, limits, lock) and SuggestedQuestions (order, fill, `suggested_key`, unverified tag). *Verify:* component tests.
  3. QAChat composition (turns via AnswerRenderer, badges, emergency first, notices, matrix, stale read-only, two-step delete). *Verify:* `QAChat.test.tsx`.
  4. a11y test.
- **Tests:**
  - `QAChat.test.tsx`: `paper questions first`, `suggestion fills input and records suggested_key`, `edited suggestion drops suggested_key`, `200 router answer immediate with Out of scope and no chips`, `urgent answer shows emergency badge and callout first`, `crisis badge`, `202 polls every 1s to completion`, `stage in polite live region`, `input locked while active`, `repaired shows Safety-edited plus rule messages and no removed text`, `fallback shows Standard safety response and no chips`, `turn limit disables Ask`, `history switches with language`, `delete needs confirm then clears`, `turn_in_progress on delete shows error`, `failed turn Retry resubmits`, `stateless and storage notices`, `disabled for llm offline, index missing, synthetic prod`, `stale inference read-only`.
  - `QuestionInput.test.tsx`: `NFD paste counts as NFC`, `over 500 blocks with error`, `empty disables`.
  - `SuggestedQuestions.test.tsx`: `order preserved`, `VI unverified tag`.
  - `useConversation.test.ts`: `404 conversation_not_found is empty history`, `poll stops on terminal`.
  - `OutcomeBadge.test.tsx`: `every badge pairs colour with backend text`, `rule expander lists message_key texts`.
  - `a11y.chat.test.tsx`: zero violations.
- **Verification:** `cd src/frontend && npx vitest run src/features/assistant && npx vitest run && npx tsc --noEmit && npx vite build`
- **Done when:** in the fake-backend dev run, the paper questions get cited answers; dosage is refused instantly; an emergency question starts with the callout; history survives a reload and deletes; all suites are green.
- **Wave:** 2, after 15-01. It overlaps with 15-03 D–E.

### 15-03: `wsi_ai.reporting` (WeasyPrint, fonts, templates) + `report_pdf` job + report endpoints/history + PDF tests + E2E/a11y + VI review
- **Objective:** A bilingual, font-embedded, verifiable "AI Screening Support Report", the full E2E and axe gate, and the VI review gate.
- **Requirements:** RPT-01, RPT-02, RPT-03, UI-04, UI-05.
- **Files:**
  - create `src/ai/wsi_ai/reporting/{__init__,snapshot,references,formatting,text_parity,pdf_checks,paths,fonts,fetcher,assets,renderer,render_weasy,job}.py`, `templates/{report.html.j2,report.css}`, `fonts/{5 TTF, OFL.txt, fonts.sha256}`;
  - create `src/ai/tests/test_reporting_{snapshot,references,formatting,imports,fonts,fetcher,render,job}.py`, `src/ai/tests/test_vi_review_record.py`, `src/ai/tests/fixtures/reporting/{format_cases.json,snapshot_en.json,snapshot_vi.json,snapshot_synthetic.json}`;
  - create `src/backend/app/{api/routes/reports.py,services/report_service.py,schemas/reports.py}`, `src/backend/tests/test_reports_api.py`, `src/backend/scripts/seed_e2e_fixture.py`;
  - create `features/assistant/ReportPanel.tsx` + test, `tests/browser/{assistant,assistant-states,report,a11y}.spec.ts`, `tests/browser/helpers/pdf.ts`, `src/frontend/scripts/export-i18n.ts`;
  - create `experiments/benchmarks/benchmark_report_render.py`, `experiments/i18n/{vi_review_scope.yaml,build_vi_review_packet.py}`, `experiments/tests/test_vi_review_packet.py`;
  - modify `src/ai/pyproject.toml`, `src/backend/pyproject.toml`, `wsi_ai/workers/{assistant_store,errors}.py` (D-05d/g), `wsi_ai/generation/testing/fake_scenarios.py` (D-05c), `src/backend/app/{main.py,api/deps.py,errors.py,core/config.py}`, Phase 14's `tests/test_import_guard.py`, `src/frontend/{vite.config.ts,playwright.config.ts,tests/browser/global.setup.ts,package.json}`, and the docs.
- **Tasks:**
  - A. Install `[report]` (approval); vendor fonts + OFL + manifest; `fonts.py`. *Verify:* `test_reporting_fonts.py`.
  - B. `snapshot`/`references`/`formatting`/`text_parity`/`paths` + migration 2 + DAO (D-05d). *Verify:* `test_reporting_{snapshot,references,formatting,imports}.py`, `test_assistant_store.py::test_migration_v2_adds_report_columns_idempotently`.
  - C. C1 probe of the WeasyPrint 70 fetcher/`write_pdf` API (throwaway script in the scratchpad); C2 `fetcher.py`, templates, CSS, `WeasyPrintRenderer`, `pdf_checks.py`. *Verify:* `test_reporting_fetcher.py`, `test_reporting_render.py` on the fixture snapshots.
  - D. `assets.py`, `job.py`, error codes (D-05g). *Verify:* `test_reporting_job.py`, `test_worker.py::test_report_pdf_job_subprocess_torch_free`.
  - E. ReportService, routes, schemas, errors, settings, wiring, import guard. *Verify:* `test_reports_api.py`, `test_import_guard.py`.
  - F. ReportPanel (after 15-01). *Verify:* `ReportPanel.test.tsx`.
  - G. `e2e_mixed` (D-05c), seeder, harness (D-64), specs, `@axe-core/playwright` (approval). *Verify:* `npx playwright test`.
  - H. Benchmark → `report_render.json`; R-level UAT on one real TCGA prediction once the prerequisites exist → `15-UAT.md`.
  - I. VI packet, human loop, apply the changes, record, flip. *Verify:* `test_vi_review_record.py`.
  - J. Docs, ADRs, AGENTS counts.
- **Tests:**
  - `test_reporting_snapshot.py`: `content_sha256 independent of key order`, `report_id derived from content_sha256`, `timestamps not hashed`, `no paths or raw output in snapshot`, `failed turns excluded`, `other-inference or other-language qa rejected`, `qa_ids empty means none`.
  - `test_reporting_references.py`: `global first-appearance numbering`, `answer copies renumbered and originals untouched`, `uncited fallback sources flagged`.
  - `test_reporting_formatting.py::test_format_cases_match_shared_fixture`.
  - `test_reporting_imports.py::test_api_safe_modules_import_without_weasyprint_or_torch` (subprocess).
  - `test_reporting_fonts.py`: `manifest matches vendored files`, `tampered copy refused`, `ofl present`.
  - `test_reporting_fetcher.py`: `file and http refused`, `data served`, `markup question rendered literally`.
  - `test_reporting_render.py` (`requires_weasyprint`, `requires_poppler`): `title metadata`, `banner closing report_id`, `vi probe round-trips`, `pdffonts only embedded noto subsets`, `no absolute paths in text, info or bytes`, `watermark every page iff synthetic`, `footer every page`, `web pdf parity on fixtures`, `section order`, `no diagnosis wording`, `vi subtitle`.
  - `test_reporting_job.py`: `publishes pdf and render.json, row completed, no tmp left`, `stale slide fails stale_inference`, `snapshot tamper fails report_snapshot_invalid`, `missing weasyprint gives report_renderer_unavailable`.
  - `test_reports_api.py`:
    - `create 202 then poll completed`, `identical content 200 same id`, `failed resets and resubmits`;
    - `pdf headers and filename`, `not ready 409`, `list newest first`;
    - `delete removes row and dir`, `delete while rendering 409`;
    - `bad rep id 404`, `stale 409`, `synthetic refused outside test mode`, `invalid selection 422`;
    - `allowed with llm offline marks insight unavailable`, `no paths or raw output in any response`;
    - `report job runs on cpu lane while gpu lane sleeps`, `crashed job reconciles failed`.
  - `test_import_guard.py::test_api_import_guard_report_endpoints`.
  - `ReportPanel.test.tsx`: `disabled reasons`, `queued to ready to download link`, `history`, `delete confirm`, `error display`, `language default`, `qa checkboxes default all`.
  - Playwright: `assistant.spec.ts` (4), `assistant-states.spec.ts` (2), `report.spec.ts` (2), `a11y.spec.ts` (4).
  - `test_vi_review_record.py::{test_record_absent_all_unverified, test_record_present_hashes_match}`; `experiments/tests/test_vi_review_packet.py::test_packet_lists_every_scoped_vi_string`.
- **Verification:**
  - `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (after approval)
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_reporting_snapshot.py tests/test_reporting_references.py tests/test_reporting_formatting.py tests/test_reporting_imports.py tests/test_reporting_fonts.py tests/test_reporting_fetcher.py tests/test_reporting_render.py tests/test_reporting_job.py tests/test_vi_review_record.py -v && ../backend/.venv/bin/python -m pytest`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_reports_api.py tests/test_import_guard.py -v && .venv/bin/python -m pytest`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests`
  - `cd src/backend && .venv/bin/python ../../experiments/benchmarks/benchmark_report_render.py --runs 5 --out ../../experiments/benchmarks/report_render.json`
  - `cd src/backend && .venv/bin/python -m wsi_ai.reporting.pdf_checks check <downloaded.pdf> --language en --report-id rep_…`
- **Done when:**
  - The E2E-downloaded PDFs (EN, VI) pass every D-61 check.
  - `report_render.json` has SYNTHETIC-TESTED rows, plus a REAL-VERIFIED row once the prerequisites exist.
  - All Playwright specs and axe gates are green.
  - The VI record exists with green hashes, or UI-05 is explicitly BLOCKED and the phase is left open.
- **Wave:** A–E in Wave 1 (parallel with 15-01); F after 15-01; G–J after 15-01 and 15-02. Send the VI packet as soon as the 15-01/15-02 strings freeze, because the review turnaround is human-paced.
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
  - **P8 made visible:** clickable registry-derived citations, outcome badges, a provenance appendix, content-addressed `rep_` IDs, web↔PDF parity.
  - The paper's "Go Back" is dropped, because the app is single-page.
- **Reference values:**
  - poll 1 s; ≤ 500 characters per question; ≤ 30 turns; ≤ 30 pairs per PDF; top-k 8 at 256 px; overview ≤ 1600 px JPEG q85; drawer 420 px;
  - render ≤ 5 s for 5 pages (E, UNVERIFIED); insight ≈ 1.5–2 min and follow-up ≈ 1 min (E, SUMMARY key numbers);
  - fonts 2.6 MB; vi-VN percent "87,4%" (measured, Node ICU).
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-01, R-02, R-03, R-15, R-16, R-17, R-18, R-19, R-20, R-21, R-23; Q-F, Q-H.
- `.planning/ROADMAP.md` §Phase 15 (success criteria 1–4, plans 15-01..03); `.planning/REQUIREMENTS.md` UI-01..05, RPT-01..03 (plus SVC and XAI as consumed); `.planning/PROJECT.md` §Constraints.

### Research
- `.planning/research/REPORT-UI.md`:
  - §3.4 state matrix, §4 contract/chip/drawer/insight, §5 Q&A, §6 PDF, §7 persistence, §8 i18n, §9 tests, §10–11 risks and UNVERIFIED items.
  - Its answer-contract variant is superseded by 13 D-47.
- `.planning/research/CORPUS.md` §5.2 (attribution fields), §6.6 (attribution rendering).
- `.planning/research/GENERATION-SAFETY.md` §2.7 (status wording), §5.3 (synthetic), §6.6 (fixed blocks and order), §6.7 (VI from EN), §7 (router), §8.5 (fallback).
- `.planning/research/EVALUATION.md` §4.6 (report-level checks, used by Phase 17), §5 P4.
- `.planning/research/PAPER.md` §6, §8 (P6, P8–P11).
- `.planning/research/CODEBASE-INTEGRATION.md` §2.7–2.8. Its SSE, `insight.py` and `kb/` proposals are superseded by R-01/R-03.

### Neighbouring phase contexts (their names win after their SUMMARY files exist)
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-03 (job kinds), D-17–D-22 (store and artifacts), D-23–D-28 (routes, schemas, errors), D-30–D-33 (status and panel), D-34 (settings).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-13 (FakeProvider scenarios), D-24 (glossary), D-42–D-49 (texts, blocks, attribution, `answer/1.0`), D-50 (identity), D-62 (version pins).
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` D-39 (C4/C5 consume our checks and PDFs).
- Phase 10 has no CONTEXT yet. Read `10-0x-SUMMARY.md` once it exists: i18n, tabs, screening/model card, heatmap module, seeder.

### Project docs and code
- `docs/DECISIONS.md`: ADR-7, ADR-9 (vendored assets), ADR-13, ADR-17, ADR-21, ADR-22, ADR-24. The last ADR today is ADR-24 (`:333`).
- `docs/ARCHITECTURE.md` §API contracts (`:122`), §On-disk artifacts (`:142`); `docs/DEV_GUIDE.md` §Configuration (`:63`), §Testing (`:83`), §Troubleshooting (`:118`); `AGENTS.md` (commands `:77-81`); `.planning/codebase/TESTING.md`.
- `src/frontend/tests/browser/{global.setup.ts,viewer.spec.ts}`, `src/frontend/{playwright.config.ts,vite.config.ts,package.json}`, `src/ai/pyproject.toml`.

### Created by earlier phases
- Phase 4: `experiments/benchmarks/*.json` (SPK-05 WeasyPrint-VI), the `.gitignore` `data/*` rule.
- Phase 6: the TCGA acknowledgement text.
- Phase 10: `src/frontend/src/i18n/*`, `src/ai/wsi_ai/visualization/heatmap.py`, the screening/card/attention endpoints.
- Phase 13: `src/ai/wsi_ai/generation/{answer_contract,attribution,safety_texts}.py`, `texts/safety_texts.v1.yaml`, `testing/fake_scenarios.py`, `src/ai/tests/fixtures/generation/{answer_contract.schema.json,version_pins.json}`, `knowledge/glossary/nsclc_terms.en-vi.yaml`.
- Phase 14: `src/ai/wsi_ai/workers/{job_kinds,assistant_store,errors,assistant_jobs}.py`, `src/backend/app/{routes/assistant.py,services/assistant_service.py,services/assistant_status.py}`, `src/backend/tests/{assistant_fixtures,test_import_guard}.py`, `src/frontend/src/features/assistant/AssistantStatusPanel.tsx`, `texts/suggested_questions.v1.yaml`.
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
- `src/ai/wsi_ai/imaging/patch_manifest.py`: `write_patch_manifest` (`:77`), `atomic_publish_dir` (`:149-157`), `patch_record` (`:272`), `load_patch_manifest` (`:305`). `patch_extraction.py:263`: `read_patch(osr, patch, config)`.
- `src/ai/wsi_ai/inference/results.py`: `INFERENCE_ID_PATTERN` (`:24`), `compute_inference_id` (`:28-31`), `inference_dir` (`:34-35`), `load_inference_result` (`:38-48`; completed results only).
- `src/ai/wsi_ai/slide_identity.py`: `SLIDE_ID_PATTERN` (`:20`), `slide_file_version` (`:32`), both torch-free.
- `src/ai/wsi_ai/workers/analysis_worker.py`: `ThrottledProgress` (`:34-49`, `__call__(stage, done, total)` at `:44`).
- `src/ai/wsi_ai/models/checkpoint.py`: `PROVENANCE_*` (`:45-47`); `read_contract` (`:220-232`), torch-free.
- `src/ai/wsi_ai/models/model_registry.py`: `MODEL_UNAVAILABLE_MESSAGE` (`:32`), `load_contract` (`:88-94`).
- `src/backend/scripts/make_synthetic_wsi.py:14`: `make_pyramidal_tiff`. `src/backend/tests/fake_worker.py`: complete / crash / sleep behaviours for the lane and busy-delete tests.
- System, measured 2026-09-28:
  - `/usr/bin/{pdftotext,pdffonts,pdfinfo}`; Pango 1.52.1; `fonts-noto-core 20201225-2` with the five TTFs;
  - backend venv: jinja2 3.1.6, pydantic 2.13.5, httpx, fastapi 0.141.1;
  - **weasyprint, pypdf, axe-core and @axe-core/playwright are not installed**; `node_modules/.bin/vite-node` is present.

### Established Patterns
- POST returns 200 when the result exists and 202 with a job otherwise (`routes/analysis.py:60-70`, `:80-90`). Domain errors are `WsiError(code, status_code)` (`errors.py:23-31`), and the handlers (`:137-157`) return `ErrorResponse{error:{code,detail}}` (`schemas/slides.py:61-67`).
- Settings use the `WSI_` prefix with `extra="ignore"` (`config.py:22-27`). The AI block is at `:51-68`; the test-mode flag `allow_synthetic_models` is at `:67-68`.
- SQLite: a short-lived connection with WAL and `busy_timeout` 30000 (`job_store.py:142-151`); `JOB_ID_PATTERN` (`:33`); `"job_" + uuid4().hex[:16]` (`:176`).
- Workers get absolute paths in the spec (`analysis_service.py:237-246`, `:298-310`) and the API never returns them. Slide directories are validated with `^slide_[0-9a-f]{16}$` (`:87`). A malformed ID gives 404 (`:340-344`).
- Import guard: a subprocess asserts `"torch" not in sys.modules` (`src/backend/tests/test_analysis_api.py:178-196`); Phase 14 generalises it to `FORBIDDEN_MODULES`.
- Frontend: `<StrictMode>` (`main.tsx:7`), dark tokens (`global.css:2-14`), `data-testid` on every assertable element, honest unavailable states. `tsconfig.json` includes only `src` and `vite.config.ts`, with `resolveJsonModule` and `strict`.

### Integration Points (verified by reading)
- `App.tsx`: `:55-101` `.app__body` (the provider wraps it); `:64-77` `<main className="app__main">` (drawer anchor); `:78-100` the right column (Phase 10 tabs; `AssistantSection` goes in the Screening tab).
- `global.css`: `:104` `.app__main {position: relative}`; `:132-138` `.app__right` at 340 px; `:272-275` the ≤ 980 px breakpoint.
- `vite.config.ts`: server proxy target `:13`, preview proxy `:18-26` (target `:22`), vitest `exclude: tests/browser/**` at `:32`.
- `playwright.config.ts`: `testDir`/`globalSetup` `:6-7`, `workers: 1` `:9`, `timeout: 45_000` `:11`, `baseURL` `:14`.
- `global.setup.ts`: `:14-17` repo/venv paths; `:36-43` synthetic WSI; `:47-55` `WSI_*` isolation (no assistant dirs yet); `:56-60` uvicorn :8000; `:61-65` `vite preview` :4173 (needs `dist/`: build first); `:76-85` teardown. `viewer.spec.ts:63-71` must stay green on the unseeded backend.
- `main.py`: `:31-82` lifespan; `:64-68` JobService; `:70` AnalysisService (ReportService goes after it and after Phase 14's store); `:80-82` finally; `:89` CORS methods (no DELETE today); `:92-96` routers; `:97` handlers.
- `deps.py:40-41` accessor pattern. `errors.py:109-131` existing classes (append after `:131`). `schemas/analysis.py:75-90` `JobInfo`.
- `analysis_worker.py`: `:52-57` if-chain dispatch (Phase 14 replaces it with the registry); `:136-176` `classify_error`, which imports torch-backed modules; `:200-206` `finally` → `release_cuda_memory` → `import torch` (`runtime/device.py:121-128`). Phase 14's guard is a precondition for D-55.
- `inference/pipeline.py:156-188` `result.json` keys; `:204-210` `attention.h5` datasets (the seeder mirrors them without importing the torch pipeline).
- `src/ai/pyproject.toml`: core deps `:11-19`, extras `:21-31` (add `report`), `packages.find` `:33-35` (no package-data yet), pytest `:37-39`.
- `src/backend/pyproject.toml`: `wsi-ai[ml]>=0.2.0` (Phase 14 makes it `[ml,rag]`; this phase adds `report`).
- `.gitignore`:
  - `lib/` (`:17`), `var/` (`:21`), `*.manifest`/`*.spec` (`:32-33`), and the data rules `:225-232`;
  - `git check-ignore` confirms that no planned source path (fonts, templates, fixtures, specs, `knowledge/reviews/language/`, `experiments/i18n/`, `report_render.json`) is ignored;
  - `data/reviews/` and `data/assistant/` are **not yet** ignored and depend on Phase 4 HYG-01.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| No native VI medical reviewer (Q-F) | UI-05 cannot reach R and the phase cannot close | Send the packet early; markers stay; phase explicitly held open | `test_vi_review_record.py`; exit checklist |
| Phase 10/13/14 names differ from D-02..D-04 | Broken client; rework | Task 0 seam audit; adapters only; fixtures validated against the pydantic model | `tsc`; `test_answer_contract_fixtures.py` |
| WeasyPrint 70 fetcher/`write_pdf` API differs (UNVERIFIED) | Lockdown ineffective | C1 probe first; `data:`-only design; refusal tests are the contract | `test_reporting_fetcher.py` |
| A missing glyph falls back to a system font | pdffonts shows DejaVu; RPT-03 fails | Only vendored families; no emoji; glyph-safe texts | `test_pdffonts_only_embedded_noto_subsets` |
| pdftotext line breaks, footers or watermark break parity | False failures | Per-page extraction with the footer/watermark stripped; `hyphens: manual`; ligatures off; per-block comparison | `test_web_pdf_parity_on_fixtures` |
| Python and ICU number formats diverge | Phase 17 C5 fails on confidence | Shared `format_cases.json`; ISO UTC dates in the PDF | formatting tests in both languages |
| No TRAINED-ON-REAL model yet (Track A behind) | Generation refused (R-15); no R evidence | I+S closes independently; R items reported BLOCKED | model provenance; `15-UAT.md` |
| Real LLM latency ≈ 1.5–2 min | Looks hung | Stages + token count; queued-for-GPU hint; cold hint | UAT; Phase 17 P2/P3 |
| Four backends + four previews exhaust RAM (≈ 4–5 GiB free) | Flaky or OOM E2E | Fake provider; cpu/gpu lanes max 1; `workers: 1`; RSS logged | global-setup memory log |
| An E2E backend writes into the repo's `data/` | Pollution; git leakage | Every backend isolates `WSI_ASSISTANT_DIR`/`WSI_INDEXES_DIR`; Phase 4 `data/*` rule | `git status` after the run |
| Pre-existing axe violations (`AnalysisPanel.tsx:169,244`) | A full-page gate fails for reasons outside this phase | Gate scoped to this phase's surfaces; full scan logged to TODO | `a11y.spec.ts` output |
| The review flip bumps texts/glossary versions | Cached insights get new IDs | Intended by the 13 D-62 pins; documented in the ADR | `test_versioned_artifacts_pinned` |
| User-typed PII reaches a shared PDF | Privacy | Only redacted `question_text`; per-turn opt-out; storage notice; local only | `test_reports_api` log/body scan |
| Slide replaced during rendering | Stale PDF | Worker checks `expected_slide_version` → `stale_inference` | `test_stale_slide_fails_stale_inference` |
| Web and PDF texts drift | Inconsistent reports | Single-source backend texts, shared fixtures, parity tests | parity tests |
| WeasyPrint RSS while Qwen is resident | Swap | cpu lane max 1; images ≤ 1600 px; RSS recorded | `render.json` `peak_rss_mb` |
</risks>

<user_actions>
## User Actions & Approvals
- **Q-F (blocks UI-05 and phase closure):** name a native Vietnamese medical reviewer and a turnaround date, and choose how they appear in `vi_wording_v1.yaml` (default: role plus initials). Until then UI-05 is BLOCKED and VI strings show UNVERIFIED.
- **Q-H:** default confirmed — the insight is user-initiated; there is no auto-generation after inference.
- **Approve installs:**
  - `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (`weasyprint>=70,<71`, BSD-3; skip if SPK-05 already installed it). Blocks 15-03 C–E and G.
  - `cd src/frontend && npm install -D axe-core@4.13.0 @axe-core/playwright@4.13.0` (MPL-2.0, dev-only). Blocks the axe tests and G.
- **Approve vendoring** 5 Noto TTFs (2.6 MB, OFL-1.1) from the system package into `src/ai/wsi_ai/reporting/fonts/` (default: yes). Blocks 15-03 A.
- **Privacy default (applied):** every completed Q&A turn is pre-ticked for the PDF, and the user can untick turns.
- **Manual:** add `WSI_REPORT_MAX_QA_PAIRS`, `WSI_REPORT_OVERVIEW_MAX_PX`, `WSI_REPORT_TOP_K` and `WSI_REPORT_RENDERER` to `src/backend/.env.example` (an agent deny rule blocks that file).
- **R-level UAT, by the user with the machine idle.** Prerequisites: Ollama with the digest-pinned Qwen (Phase 4), an active real index (Phase 11), and a registered TRAINED-ON-REAL model (Phase 7/9). Steps:
  1. On one TCGA slide, generate the insight in EN and VI.
  2. Ask the two paper questions, a dosage question and an emergency question.
  3. Create and download both PDFs.
  4. Run the benchmark with `--report-id`.

  Until then, the R parts of RPT-01 and RPT-03 are BLOCKED.
</user_actions>

<exit_checklist>
## Exit Checklist
- **UI-01 (I,S):** `InsightPanel.test.tsx` (no POST on mount, poll without %, cached 200, footer), `AnswerRenderer.test.tsx` (XSS literal, raw fields never rendered), `parseAnswer.test.ts`, `noUnsafeHtml.test.ts`; E2E `assistant.spec.ts` "generate → chips".
- **UI-02 (I,S):** `EvidenceDrawer.test.tsx` (lang, NCI notice only in VI, credit line, NHS as-at, withheld snippet, https-only, Esc → chip); E2E drawer step with the fixture badge.
- **UI-03 (I,S):** `QAChat.test.tsx` (paper questions first, NFC 500 counter, badges including emergency/crisis, removed text absent, matrix, history/delete); E2E paper questions, dosage "Out of scope", emergency callout first, `E2E-REPAIR` "Safety-edited".
- **UI-04 (I,S):** `npx playwright test` green: `viewer` (unchanged), `assistant` (4), `assistant-states` (2), `report` (2), `a11y` (4, zero WCAG 2.1 AA violations); vitest axe tests green; manual keyboard pass in `15-UAT.md`.
- **UI-05 (R):** `knowledge/reviews/language/vi_wording_v1.yaml` exists and `test_vi_review_record.py` is green. Otherwise UI-05 is BLOCKED and the phase is **not** closed.
- **RPT-01 (I,S,R):** `test_reporting_render.py` (section order, footer and watermark per page, fonts, title and VI subtitle) on the fixture snapshots (S); one real `rep_…` rendered by the `report_pdf` job with its `render.json` and a REAL-VERIFIED row in `experiments/benchmarks/report_render.json` (R, or BLOCKED with the missing prerequisite).
- **RPT-02 (I,S):** `test_reports_api.py` (202/200 dedup, PDF headers, list, delete, 404/409/422, cpu lane), `test_reporting_snapshot.py` (`rep_` from `content_sha256`), `ReportPanel.test.tsx`, the migration-2 test.
- **RPT-03 (I,S,R):** the D-61 checks pass on the fixture PDFs, on the E2E downloads (S) and on the real report (R); render time measured.
- **Suites:** the baseline is Phase 14's recorded exit counts (v0.3 baseline: wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1). Expected additions: vitest ≥ +80, wsi_ai ≥ +35, backend ≥ +18, experiments ≥ +1, Playwright ≥ +12. Record the exact counts in `AGENTS.md` and `15-VERIFICATION.md`.
- **Import guard:** `test_api_import_guard_report_endpoints` green (no torch/timm/qdrant_client/weasyprint/transformers after exercising the report routes); `test_report_pdf_job_subprocess_torch_free` green.
- **Docs updated:**
  - `docs/ARCHITECTURE.md`: the 5 report routes, `wsi_ai.reporting`, `features/assistant`, the report data flow, on-disk `reports/`.
  - `docs/DEV_GUIDE.md`: the `[report]` extra, poppler for tests, fonts, E2E ports 8000–8003 / 4173–4176, `WSI_API_PROXY_TARGET`, `WSI_REPORT_*`, the VI review procedure.
  - `docs/TODO.md`: phase status and the pre-existing a11y findings.
  - `AGENTS.md`: counts, repo map, and the rule "model text is never rendered as HTML; citations come only from registry metadata".
  - README: licences (Noto OFL, WeasyPrint BSD, axe MPL dev-only).
- **ADRs** (the next free numbers after Phase 14's ADR-25 and the other phases' ADRs):
  - "AI Screening Support Report: WeasyPrint 70 in a torch-free cpu-lane worker, vendored Noto, `data:`-only fetcher, content-addressed `rep_`" (R-20);
  - "Answers render as text nodes plus registry-derived citation chips; web/PDF shared texts come from backend YAML" (R-16, R-21);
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
- A full About/licences page → Phase 18 docs polish (this phase has only the in-tab `AboutLicences`).
- Turn-level delete (conversation-level only in v1) → later.
</deferred>

---

*Phase: 15-ai-insight-follow-up-q-a-pdf-report-ui*
*Context gathered: 2026-09-28*
