# Phase 15: AI Insight, follow-up Q&A & PDF report UI - Pattern Map

**Mapped:** 2026-10-22
**Files analyzed:** 48
**Analogs found:** 40 / 48

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| `src/frontend/src/features/assistant/ids.ts` | utility | request-response | `src/frontend/src/services/api.ts:514-523` (`INFERENCE_ID_RE`/`guardInferenceId`) | exact |
| `src/frontend/src/features/assistant/parseAnswer.ts` | utility | transform | `src/frontend/src/services/api.ts:37-62` (`jsonOrThrow` + `ApiError`) | role-match |
| `src/frontend/src/features/assistant/answerModel.ts` | utility | transform | `src/frontend/src/services/api.ts:422-427` (`modelConfidence`) + `src/ai/wsi_ai/generation/answer_contract.py:47-57` (`OUTCOME_DETAILS`) | role-match |
| `src/frontend/src/features/assistant/availability.ts` | utility | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:196-198` (readiness derivation) | role-match |
| `src/frontend/src/features/assistant/texts.ts` | utility | transform | `src/frontend/src/i18n/safetyTexts.ts:80-96` (`safetyText` substitution) | exact |
| `src/frontend/src/features/assistant/usePoll.ts` | hook | event-driven | `src/frontend/src/features/analysis/AnalysisPanel.tsx:32,114-120` (`POLL_MS`, poll effect) | exact |
| `src/frontend/src/features/assistant/useAssistantStatus.ts` | hook | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:96-120` (load + poll effects) | role-match |
| `src/frontend/src/features/assistant/useInsight.ts` | hook | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:199-236` (POST in click handler + tick) | role-match |
| `src/frontend/src/features/assistant/useConversation.ts` | hook | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:96-120` + `useInsight.ts` (new) | role-match |
| `src/frontend/src/features/assistant/AnswerRenderer.tsx` | component | transform | `src/frontend/src/features/analysis/AnalysisPanel.tsx:491-528` (`ProbabilityList`, text-node-only) | role-match |
| `src/frontend/src/features/assistant/CitationChip.tsx` | component | event-driven | `src/frontend/src/features/screening/TopPatchGallery.tsx` (button per tile w/ aria-label) | role-match |
| `src/frontend/src/features/assistant/SourcesList.tsx` | component | transform | `src/frontend/src/features/screening/ModelCard.tsx` (verbatim card rows) | role-match |
| `src/frontend/src/features/assistant/OutcomeBadge.tsx` | component | transform | `src/frontend/src/features/analysis/AnalysisPanel.tsx:614-625` (calibrated badge) | role-match |
| `src/frontend/src/features/assistant/EvidenceDrawer.tsx` + `EvidenceDrawerContext.tsx` | component + provider | event-driven | `src/frontend/src/features/screening/ScreeningTab.tsx:109-113` (slot mount) + `src/frontend/src/i18n/safetyTexts.ts` | partial |
| `src/frontend/src/features/assistant/InsightPanel.tsx` | component | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:247-419` (panel states) | exact |
| `src/frontend/src/features/assistant/QAChat.tsx` | component | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:349-407` (model/predict section) | role-match |
| `src/frontend/src/features/assistant/QuestionInput.tsx` | component | transform | `src/frontend/src/features/analysis/AnalysisPanel.tsx:264-275` (select + counter pattern) | partial |
| `src/frontend/src/features/assistant/SuggestedQuestions.tsx` | component | transform | `src/frontend/src/features/screening/TopPatchGallery.tsx` (ordered list render) | partial |
| `src/frontend/src/features/assistant/ReportPanel.tsx` | component | request-response | `src/frontend/src/features/analysis/AnalysisPanel.tsx:199-236,463-482` (submit + `JobProgress`) | role-match |
| `src/frontend/src/features/assistant/AboutLicences.tsx` | component | transform | `src/frontend/src/features/screening/AboutData.tsx` | exact |
| `src/frontend/src/features/assistant/AssistantSection.tsx` | component | request-response | `src/frontend/src/features/screening/ScreeningTab.tsx:40-116` | exact |
| `src/frontend/src/features/assistant/__fixtures__/answers/*.json` | test | batch | `src/ai/tests/fixtures/confidence_format_cases.json` (Phase 7 shared fixture) | role-match |
| `src/frontend/src/styles/assistant.css` | config | — | `src/frontend/src/styles/global.css` (tokens, breakpoints) | exact |
| `src/frontend/src/services/assistantApi.ts` (extend; Phase 14 seam) | service | request-response | `src/frontend/src/services/api.ts:460-492` (`postJson`, `fetchInference`, `fetchJob`) | exact |
| `src/frontend/src/features/assistant/types.ts` (extend; Phase 14 seam) | model | request-response | `src/frontend/src/services/api.ts:368-451` (`InferenceResult`, `ScreeningResponse`) | exact |
| `src/ai/wsi_ai/generation/texts/report_ui.v1.{en,vi}.yaml` | config | batch | `src/ai/wsi_ai/generation/texts/safety_texts.v1.{en,vi}.yaml` + `suggested_questions.v1.yaml` | exact |
| `src/ai/wsi_ai/reporting/snapshot.py` | model | transform | `src/backend/app/schemas/analysis.py:177-221` (`InferenceResult`, `extra` discipline) + `src/ai/wsi_ai/inference/results.py:100-135` | role-match |
| `src/ai/wsi_ai/reporting/references.py` | utility | transform | `src/ai/wsi_ai/visualization/heatmap.py:554-570` (`top_k`/`bottom_k` pure functions) | role-match |
| `src/ai/wsi_ai/reporting/formatting.py` | utility | transform | `src/ai/wsi_ai/inference/results.py:60-79` (`format_confidence_percent`) | exact |
| `src/ai/wsi_ai/reporting/text_parity.py` | utility | transform | `src/ai/wsi_ai/visualization/heatmap.py:370-404` (`normalize`, pure + tested) | role-match |
| `src/ai/wsi_ai/reporting/pdf_checks.py` | utility | file-I/O | `src/ai/wsi_ai/inference/results.py:179-277` (`verify_inference_artifacts`, problems-list style) | role-match |
| `src/ai/wsi_ai/reporting/paths.py` | utility | file-I/O | `src/ai/wsi_ai/inference/results.py:106-108` (`inference_dir`) | exact |
| `src/ai/wsi_ai/reporting/fonts.py` | utility | file-I/O | `src/ai/wsi_ai/visualization/heatmap.py:462-470` (`encode_png`, deterministic bytes) | partial |
| `src/ai/wsi_ai/reporting/fetcher.py` | utility | request-response | `src/ai/wsi_ai/privacy.py:149-165` (`_scan_string` allowlist shape) | partial |
| `src/ai/wsi_ai/reporting/assets.py` | service | file-I/O | `src/ai/wsi_ai/visualization/heatmap.py:591-631` (`compose_overview`) + `src/ai/wsi_ai/imaging/patch_manifest.py:321-338` (`patch_record`) | exact |
| `src/ai/wsi_ai/reporting/renderer.py` + `render_weasy.py` | service | transform | `src/ai/wsi_ai/visualization/heatmap.py:432-470` (`render_rgba` + `encode_png`) | role-match |
| `src/ai/wsi_ai/reporting/job.py` | service | batch | `src/ai/wsi_ai/workers/analysis_worker.py:34-49` (`ThrottledProgress`) + `src/ai/wsi_ai/imaging/patch_manifest.py:161-169` (`atomic_publish_dir`) | role-match |
| `src/backend/app/api/routes/reports.py` | route | request-response | `src/backend/app/api/routes/analysis.py:60-100` + `src/backend/app/api/routes/explainability.py:32-51` | exact |
| `src/backend/app/services/report_service.py` | service | request-response | `src/backend/app/services/screening_service.py:1-52` + `src/backend/app/services/analysis_service.py:459-497` (`require_fresh_inference`) | exact |
| `src/backend/app/schemas/reports.py` | model | request-response | `src/backend/app/schemas/analysis.py:99-175` (`JobInfo`, `FeatureStatusResponse`, `extra` discipline) | exact |
| `src/backend/app/errors.py` (append) | utility | request-response | `src/backend/app/errors.py:23-31,139-165` (`WsiError` + Phase 10 block) | exact |
| `src/backend/app/core/config.py` (append `WSI_REPORT_*`) | config | — | `src/backend/app/core/config.py:15-27,51-70` (`Settings`, `WSI_` prefix) | exact |
| `src/frontend/tests/browser/{assistant,assistant-states,report,a11y}.spec.ts` | test | request-response | `src/frontend/tests/browser/screening.spec.ts:1-60` + `global.setup.ts:41-53` | exact |
| `experiments/benchmarks/benchmark_report_render.py` | test | batch | `experiments/benchmarks/heatmap_overhead.py:1-60` | exact |
| `experiments/i18n/{vi_review_scope.yaml,build_vi_review_packet.py}` | utility | batch | `src/backend/scripts/seed_e2e_fixture.py` (CLI script shape) + `src/frontend/src/i18n/review.ts:1-19` | partial |
| `src/frontend/scripts/export-i18n.ts` | utility | file-I/O | `src/frontend/tests/browser/global.setup.ts:12-26` (repo-root resolution) | partial |
| `src/backend/tests/test_reports_api.py` | test | request-response | `src/backend/tests/test_analysis_api.py:830-873` (subprocess import-guard + seeded TestClient) | exact |
| `src/ai/tests/test_reporting_*.py` | test | batch | `src/ai/tests/test_dual_path.py` / `test_inference_results.py` (pure-function pytest) | role-match |

## Pattern Assignments

### Frontend A — IDs, parsing, pure helpers (`ids.ts`, `parseAnswer.ts`, `answerModel.ts`, `availability.ts`, `texts.ts`)

**Analogs:** `src/frontend/src/services/api.ts`, `src/ai/wsi_ai/generation/answer_contract.py`, `src/frontend/src/i18n/safetyTexts.ts`

**ID-guard pattern** (`src/frontend/src/services/api.ts:514-523`):

```typescript
export const INFERENCE_ID_RE = /^inf_[0-9a-f]{16}$/;
export function guardInferenceId(id: string): string {
  if (typeof id !== "string" || !INFERENCE_ID_RE.test(id)) {
    throw new ApiError("invalid_id", "invalid_id", 0);
  }
  return id;
}
```

Copy for `ids.ts`: one `ID_PATTERNS` map with the same `^prefix_[0-9a-f]{16}$` shape per D-09; throw `new ApiError("Invalid id", "invalid_id", 0)` before any fetch. `inferenceUrl` (`api.ts:724-726`) shows the guard-then-build call order to copy.

**Error-envelope pattern** (`src/frontend/src/services/api.ts:37-62`):

```typescript
async function jsonOrThrow<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let code = "http_error";
    let detail = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      code = body?.error?.code ?? code;
      detail = body?.error?.detail ?? detail;
    } catch { /* non-JSON error body */ }
    throw new ApiError(detail, code, resp.status);
  }
  return (await resp.json()) as T;
}
export class ApiError extends Error {
  constructor(message: string, readonly code: string, readonly status: number) {
    super(message); this.name = "ApiError";
  }
}
```

`parseAnswer` throws `ApiError("…", "invalid_answer", 0)` on unknown segment/block/variant — same constructor, status 0 for client-side failures. `postJson` is module-private (`api.ts:460-466`); D-08 export-if-missing follows the same 6-line shape.

**Pure-helper pattern** (`src/frontend/src/services/api.ts:422-427` + `answer_contract.py:47-57`):

```typescript
export function modelConfidence(result: InferenceResult) {
  const probs = result.calibrated_class_probabilities;
  const calibrated = probs != null;
  const value = calibrated ? probs[result.predicted_class] : result.class_probabilities[result.predicted_class];
  return { value, calibrated };
}
```

`answerModel.ts` (`mergeAdjacentCites`, `flattenAnswerText`, `hoistEmergencyFirst`, `findInvalidCites`, `badgesFor`) copies this: pure functions over the contract, single-decision rule, unit-tested per case. Badge precedence reads `OUTCOME_DETAILS` (`answer_contract.py:47-57`) — crisis/urgent beat `out_of_scope`, never re-derived in the component.

**Substitution pattern** (`src/frontend/src/i18n/safetyTexts.ts:80-96`): `safetyText(payload, key, vars)` does single-pass `{name}` replacement, unknown tokens stay visible, missing key returns null. `texts.ts::bt(texts, key, vars)` is the same function over the merged safety-texts payload — copy the regex `/\{([A-Za-z_][A-Za-z0-9_]*)\}/g` verbatim.

---

### Frontend B — Polling hooks (`usePoll.ts`, `useAssistantStatus.ts`, `useInsight.ts`, `useConversation.ts`)

**Analog:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:32,96-120,199-236`

**Poll-tick pattern** (`AnalysisPanel.tsx:32,114-120`):

```typescript
const POLL_MS = 1000;
const [tick, setTick] = useState(0);
const hasActiveJobs = (statusForSlide?.active_jobs.length ?? 0) > 0;
useEffect(() => {
  if (!hasActiveJobs) return;
  const t = setInterval(() => setTick((x) => x + 1), POLL_MS);
  return () => clearInterval(t);
}, [hasActiveJobs]);
```

`usePoll(fn, {active, intervalMs = 1000})` generalises exactly this: `setInterval` gated on `active`, cleanup on unmount, no overlapping requests, StrictMode-safe (`main.tsx:7`). Fetch-on-`tick` lives in a separate effect (`AnalysisPanel.tsx:96-112`) with a `cancelled` flag — copy that split, never fetch inside the interval callback.

**POST-only-in-handlers pattern** (`AnalysisPanel.tsx:199-236`):

```typescript
const handlePredict = useCallback(async () => {
  if (!slideId || !selectedExtraction || !selectedModel) return;
  setSubmitting(true); setActionError(null);
  try {
    const res = await startPrediction(slideId, {...});
    if (res.job) setTrackedJobIds((ids) => [...ids, res.job!.job_id]);
    setTick((x) => x + 1);
  } catch (e) {
    setActionError(e instanceof Error ? e.message : t("analysis.predict.failed"));
  } finally { setSubmitting(false); }
}, [...]);
```

`useInsight`/`useConversation` submit copy this shape: guard → POST in click handler → 200 renders at once, 202 starts the poll → error mapped to inline message + Retry re-POSTs. Never POST in an effect (D-10, D-19: mount does GET only, 404 `insight_not_found` means none).

---

### Frontend C — Rendering components (`AnswerRenderer`, `CitationChip`, `SourcesList`, `OutcomeBadge`, `InsightPanel`, `QAChat`, `ReportPanel`, `AssistantSection`)

**Analogs:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:463-528,605-686`, `src/frontend/src/features/screening/ScreeningTab.tsx:40-116`

**Text-nodes-only pattern** (`AnalysisPanel.tsx:491-528`): `ProbabilityList` renders every value as a React text node via `confidenceText` → `formatPercent(p, lang)` with `"n/a"` fallback; no `dangerouslySetInnerHTML` anywhere. `AnswerRenderer` copies this: `text` segments → text nodes (NFC), `cite` → `CitationChip`, `cite_model` → non-interactive `[M]`; `title` → `<h4>`, `bullets` → `<ul>`, callouts → `role="note"` with `data-variant`/`data-role`.

**Badge pattern** (`AnalysisPanel.tsx:614-625`):

```tsx
{calibrated ? (
  <span className="analysis-badge" data-testid="analysis-confidence-calibrated">{t("analysis.result.calibrated")}</span>
) : (
  <span className="analysis-badge" data-testid="analysis-confidence-uncalibrated">{t("analysis.result.uncalibrated")}</span>
)}
```

`OutcomeBadge` copies this: colour class + backend `badges.<key>.{label,description}` text, never frontend-composed wording. Labels come from safety texts (PDF prints the same strings).

**Panel-state pattern** (`AnalysisPanel.tsx:238-251,409-414`): `data-testid` on every assertable element, `loadError` → `.error`, loading → `.muted`, failed job → `[code]: message` + Retry. `InsightPanel`/`QAChat`/`ReportPanel` copy the four states (loading / ready / failed+Retry / disabled-reason) with `aria-live="polite"` stage lines; generation shows stage + tokens, never `%` (do not reuse `JobProgress`, `AnalysisPanel.tsx:463-482`).

**Slot-mount pattern** (`ScreeningTab.tsx:109-113`):

```tsx
{assistantSlot !== undefined && assistantSlot !== null && (
  <div className="screening-assistant-slot" data-testid="screening-assistant-slot">
    {assistantSlot}
  </div>
)}
```

`AssistantSection` renders into this slot in order `AssistantStatusPanel → InsightPanel → QAChat → ReportPanel → AboutLicences` with `data-testid="assistant-section"`, owning one `useAssistantStatus()` (5 s poll) passed down as the `status` prop (D-05e). `EvidenceDrawerProvider` wraps `.app__body` in `App.tsx`; the drawer renders inside `<main className="app__main">` (`position: relative`, `global.css:104`), 420 px, full width ≤ 980 px (`global.css:272`).

**`AboutLicences` analog:** `src/frontend/src/features/screening/AboutData.tsx` — verbatim acknowledgement/citation render, loading + error states, no copied wording.

**UNVERIFIED marker analog** (`src/frontend/src/features/screening/UnverifiedMark.tsx:1-11`):

```tsx
export function UnverifiedMark() {
  const t = useT();
  return (
    <span className="unverified-mark" data-testid="unverified-marker" title={t("i18n.unverified_title")}>
      {t("i18n.unverified")}
    </span>
  );
}
```

Reuse as-is for VI answers/suggestions/texts; persistent notice is `LanguageReviewNotice` driven by `i18n/review.ts` (`VI_REVIEW`, hard-coded `UNVERIFIED`, `review.ts:14-19`).

---

### Frontend D — i18n catalogue + safety-texts hook

**Analogs:** `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/format.ts:30-39`, `src/frontend/src/i18n/safetyTexts.ts:14-78`

New `assistant.*` / `evidence.*` / `qa.*` / `report.ui.*` chrome keys (~70) go in `en.ts`/`vi.ts` where `tsc` enforces key parity; EN migration keeps byte-identical existing strings (D-42 precedent, `en.ts:1-18` header comment). Percent rendering stays `formatPercent(v, lang)` (`format.ts:30-39`, `toFixed` pre-quantise + `Intl` localisation) — this phase adds no percent formatter. Backend texts come through `useSafetyTexts(lang)` (per-language session cache, `safetyTexts.ts:14-29`, cancelled-effect guard `:53-69`); no new fetching hook.

---

### Reporting A — snapshot, references, formatting, parity, paths

**Analogs:** `src/ai/wsi_ai/inference/results.py`, `src/backend/app/schemas/analysis.py`, `src/ai/wsi_ai/visualization/heatmap.py`

**Deterministic-ID pattern** (`results.py:100-108`):

```python
def compute_inference_id(feature_id, model_id, model_weights_sha256):
    raw = f"{feature_id}|{model_id}|{model_weights_sha256}|{INFERENCE_PIPELINE_VERSION}"
    return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

def inference_dir(processed_dir, slide_id, inference_id):
    return Path(processed_dir) / slide_id / INFERENCE_DIRNAME / inference_id
```

`snapshot.py` (`report-snapshot/1.0`, frozen, `extra="forbid"`) + `paths.py::report_dir` copy this: `canonical_json` (`sort_keys, ensure_ascii=False, separators=(",",":")`, NFC) → `content_sha256` → `report_id = "rep_" + sha256(b"report/1.0|" + content).hexdigest()[:16]`; layout `data/processed/<slide_id>/reports/<report_id>/` with a containment check. Pydantic shape copies `schemas/analysis.py:177-221` (`InferenceResult`: typed fields, `extra` discipline, optional 1.1 additions defaulting so old rows validate).

**Delegate-not-duplicate pattern** (`results.py:60-79`): `format_confidence_percent` is the single implementation (exact-binary `Decimal(value)`, `ROUND_HALF_UP`, VI comma swap). `formatting.py::format_percent(p, lang)` is a one-line delegate (`return format_confidence_percent(p, lang)`); the AST test forbids `decimal`/`round`/`quantize`/format-specs in the module. Shared cases live only in Phase 7's `confidence_format_cases.json`.

**Pure-function pattern** (`heatmap.py:554-570`, `top_k`/`bottom_k`): `references.renumber_citations` and `text_parity.flatten_answer_text`/`normalize_for_parity` are stdlib+`re` pure functions with the same docstring-plus-doctest style; `verify_inference_artifacts` (`results.py:179-207`, problems-list report dict) is the shape for `check_report_pdf`'s `{check: bool}` report.

---

### Reporting B — assets, renderer, job (worker-only)

**Analogs:** `src/ai/wsi_ai/visualization/heatmap.py:591-631`, `src/ai/wsi_ai/imaging/patch_manifest.py:149-169`, `src/ai/wsi_ai/workers/analysis_worker.py:34-49`

**Asset pattern** (`heatmap.py:591-631` `compose_overview` + `patch_manifest.py:321-338` `patch_record`): `assets.render_report_assets` uses `render_rgba → compose_overview(thumbnail, level0_size, grid, rgba, alpha=0.5, watermark=…)` for the overview pair (long side ≤ `WSI_REPORT_OVERVIEW_MAX_PX`, JPEG q85) and `load_patch_manifest(dir).patch_record(i)` + `read_patch(osr, record, config)` (numpy/PIL only) for top-k tiles; everything leaves the worker as `data:image/jpeg;base64,…`. Own OpenSlide handle per ADR-13; torch-free.

**Atomic-publish pattern** (`patch_manifest.py:149-169`):

```python
def atomic_publish_dir(tmp_dir, final_dir):
    if final_dir.exists():
        old = final_dir.parent / f".{final_dir.name}.old-{uuid.uuid4().hex[:8]}"
        os.replace(final_dir, old)
        os.replace(tmp_dir, final_dir)
        shutil.rmtree(old, ignore_errors=True)
    else:
        os.replace(tmp_dir, final_dir)
```

`report.json` (API) uses `atomic_publish_dir`; `report.pdf` + `render.json` (worker) use file-level `os.replace` from `*.tmp-<rand8>`; PDF first, row update last, so `report.json` is never removed.

**Progress pattern** (`analysis_worker.py:34-49` `ThrottledProgress.__call__(stage, done, total)`): `run_report_pdf_job` reports the 5 D-53 stages `(stage, i, 5)` through the same object, mirrored into the row's `stage`; UI labels via `report.ui.stage.*` chrome keys.

---

### Backend — routes, service, schemas, errors, config

**Analogs:** `src/backend/app/api/routes/analysis.py:60-100`, `src/backend/app/api/routes/explainability.py:32-51`, `src/backend/app/services/screening_service.py:1-52`, `src/backend/app/services/analysis_service.py:459-497`, `src/backend/app/errors.py:23-31`, `src/backend/app/core/config.py:15-70`

**Route pattern** (`analysis.py:60-70` + `explainability.py:40-51`):

```python
@router.post("/slides/{slide_id}/features/extract", response_model=FeatureStatusResponse)
def extract_features(slide_id: str, request: FeatureExtractionRequest, response: Response, ...) -> FeatureStatusResponse:
    result = service.submit_feature_extraction(slide_id, request)
    if result.status != ProcessingStatus.COMPLETED:
        response.status_code = status.HTTP_202_ACCEPTED
    return result
```

`reports.py` copies this 200-vs-202 shape for `POST /api/inference/{id}/reports` (200 completed-with-PDF, 202 with job), with `require_fresh_inference` as the first statement of every handler (`explainability.py:40`: `fresh = svc.analysis.require_fresh_inference(inference_id)`). Wired after `main.py:92-96` routers; service constructed in the lifespan after `AnalysisService` (`main.py:70-78`) with `get_report_service` in `deps.py` (`deps.py:40-53` accessor pattern); DELETE added to CORS (`main.py:89`) iff Phase 14 did not.

**Service pattern** (`analysis_service.py:459-497` docstring order + `screening_service.py:1-12` module contract): `ReportService.create_report` runs freshness → R-47 `require_current_pipeline(result, test_mode=…)` → synthetic refusal (`config.py:67-68` `allow_synthetic_models`) → registry (`model_registry.py:88-94`) → selection (422) → snapshot → dedup, reading answers only via `FileAnswerCache.read_answer(answer_id, expected_sha256=…)` + `AnswerContract.model_validate`. `screening_service.py:33-52` shows the import block to copy (settings, errors, schemas, `wsi_ai` torch-free modules, `scan_public_payload`).

**Schema/error/config patterns:** `schemas/reports.py` copies `schemas/analysis.py:99-175` (`JobInfo`, `Field(pattern=…)`, `extra="forbid"` everywhere, `download_url` as API path only); `errors.py` appends `ReportNotFoundError`/`ReportNotReadyError`/`ReportBusyError`/`InvalidReportSelectionError` after `:131` following `class StaleInferenceError(WsiError): code = "stale_inference"; status_code = 409` (`errors.py:140-142`); handlers return `ErrorResponse{error:{code,detail}}` (`errors.py:170-178`); settings append `report_max_qa_pairs`/`report_overview_max_px`/`report_top_k`/`report_renderer` after the assistant block following the `WSI_` + `extra="ignore"` shape (`config.py:22-27`).

---

### Texts — `report_ui.v1` set

**Analog:** `src/ai/wsi_ai/generation/safety_texts.py:374-402` + `texts/suggested_questions.v1.yaml`

```python
def load_text_set(name: str = TEXT_SET_NAME, version: str = "v1") -> TextSet: ...
def load_texts(lang: str, sets: tuple[str, ...] = (TEXT_SET_NAME,)) -> dict[str, str]: ...
```

`report_ui.v1.{en,vi}.yaml` copies the header shape (`schema: texts/1.0`, `set: report_ui`, `version: report_ui.v1`, `language`, `review_status`, `review_record`, nested `texts`); read through the existing loader via `TEXT_SETS` append (D-05b), later sets win. Never duplicates Phase 13/14 keys; acknowledgement/citation stay Phase 6 constants (`tcga_nsclc.py:34-39`, imported never retyped). Python tests copy `test_report_ui_texts.py` gates: header + key parity en/vi, VI NFC + unverified, `rules_v1` pass, no cross-set duplicate keys.

---

### Tests — backend, AI, frontend, E2E, benchmark

**Backend analog** (`src/backend/tests/test_analysis_api.py:830-873`): `test_reports_api.py` copies the seeded-TestClient shape plus the subprocess import-guard tail:

```python
assert "torch" not in sys.modules, "torch was imported by the API process"
assert "weasyprint" not in sys.modules, "weasyprint was imported by the API process"
# … + torchvision, timm, qdrant_client, transformers …
```

extended to exercise the report routes (`test_api_import_guard_report_endpoints`).

**AI analogs:** `snapshot`/`references`/`formatting` tests copy pure-function pytest style (`test_inference_results.py`); `pdf_checks` CLI copies `python -m wsi_ai.reporting.pdf_checks check PDF --report-json JSON` with poppler-skip pattern (skip with reason when `/usr/bin/pdftotext` missing); privacy scans use `scan_public_payload(obj, forbid_internal_ids=True)` (`privacy.py:240-280`).

**Frontend analog:** `AnalysisPanel.test.tsx:60-71` `mockFetch` + `vi.stubGlobal("fetch")` / `unstubAllGlobals` pattern for every hook/component test; axe vitest copies `axe.run(container, {rules: {"color-contrast": {enabled: false}}})` → zero violations.

**E2E analogs** (`screening.spec.ts:1-60`, `global.setup.ts:41-53,62-174`): `assistant`/`assistant-states`/`report`/`a11y` specs copy the fixture-JSON load (`loadFixture()` via `WSI_E2E_FIXTURE_JSON` → `test-results/e2e-fixture-path.txt` fallback), `test.setTimeout(120_000)`, scoped `AxeBuilder(...).include('[data-testid="assistant-section"]')` with `.exclude(".openseadragon-canvas")`; harness extends `isolatedDirEnv` with `WSI_ASSISTANT_DIR`/`WSI_AUDIT_DB`/`WSI_INDEXES_DIR`/`WSI_KNOWLEDGE_DIR` plus backends C (`:8002→:4175`, llm-offline) and D (`:8003→:4176`, index-missing), keeping `workers: 1`.

**Benchmark analog** (`experiments/benchmarks/heatmap_overhead.py:1-35`): `benchmark_report_render.py` copies the header contract (roles, gates, schema line), role-labelled aggregates only, `scan_public_payload(obj, forbid_internal_ids=True)` refusal before write, no internal IDs in committed JSON (R-43).

## Shared Patterns

### Authentication
Not applicable — single-user local app, no auth layer (per 15-RESEARCH §Security Domain, ASVS V2/V3 out of scope).

### Error Handling
**Source:** `src/backend/app/errors.py:23-31,170-189` — applies to `reports.py`, `report_service.py`, `job.py`.
`WsiError(code, status_code)` subclasses with fixed codes; `wsi_error_handler` returns `ErrorResponse{error:{code,detail}}`; catch-all logs server-side, returns generic `internal_error`. Worker errors carry an `error_code` class attribute (D-54 codes) and set the row to `failed` with the same code. Frontend maps `body.error.{code,detail}` via `jsonOrThrow` (`api.ts:37-51`) to inline messages; `assistant.reason.<reason>` chrome keys label the D-31 matrix.

### Validation
**Source:** `src/backend/app/schemas/analysis.py:126-143` + `src/ai/wsi_ai/generation/answer_contract.py:63-96` — applies to `schemas/reports.py`, `snapshot.py`, `parseAnswer.ts`.
Backend: `Field(pattern=…)` + `extra="forbid"` + `model_validator` cross-checks (422 on violation). Contract: exactly-one-shape validators (segments/cite, blocks segments/items). Frontend mirror: `parseAnswer` whitelist copy drops unknown fields, nulls non-`https:` URLs, throws `invalid_answer`; `contractKeys.test.ts` pins the whitelist to `answer_contract.schema.json`.

### Atomicity & reconciliation
**Source:** `src/ai/wsi_ai/imaging/patch_manifest.py:161-169` — applies to `report_service.py`, `job.py`.
Tmp-dir + `os.replace` publishing; `report.json` (API) then `report.pdf` + `render.json` (worker), row update last. GET reconciles: crashed/missing job → `failed`; `queued` + NULL `job_id` < 60 s left alone; failed rows never served.

### Privacy scanning
**Source:** `src/ai/wsi_ai/privacy.py:240-280` — applies to `report_service.py`, `pdf_checks.py`, `benchmark_report_render.py`, `test_reports_api.py`.
`scan_public_payload(obj, forbid_internal_ids=True)` over every report response body / PDF text+info / committed JSON; anchored `^(raw.*|.*_raw|spec|path|.*_path|host|pid)$` schema walk; `download_url` allowlisted and asserted equal to `/api/reports/{id}/pdf`. Leak findings carry pointer+kind only, never matched text.

### Import guard (torch-free API)
**Source:** `src/backend/tests/test_analysis_api.py:862-873` — applies to `reporting/*`, `report_service.py`, `reports.py`.
Subprocess asserts `torch`, `torchvision`, `timm`, `safetensors.torch`, `qdrant_client`, `weasyprint`, `transformers` all absent from `sys.modules` after exercising the report endpoints. API-safe reporting modules (`snapshot`, `references`, `formatting`, `text_parity`, `pdf_checks`, `paths`) import stdlib + pydantic + `wsi_ai.privacy` only; `weasyprint` imports lazily inside `render_weasy.render()`; `Pillow`/`openslide` live in worker-only `assets.py`.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/frontend/src/features/assistant/types.ts` + `services/assistantApi.ts` content (Phase 14 seams) | model/service | request-response | Phase 14 code does not exist yet on this branch (only safety-texts route serves); 15-01 Task 0 reconciles against 14-0x-SUMMARYs, adapters-only fix (assumption A1) |
| `wsi_ai.workers.pipeline_gate.require_current_pipeline` call shape | utility | request-response | Same Phase 14 dependency; call contract in D-05i, name verified at Task 0 |
| WeasyPrint 70 `write_pdf`/fetcher/`string-set attr()` usage in `render_weasy.py` + `report.css` | service/config | file-I/O | Upstream docs unreachable; SPK-05 proves `URLFetcher(allowed_protocols=['data'])` on 70.0 but margin-box `attr()` needs the C1 probe task |
| `AssistantStore` migration 2 + report DAO shape | model | CRUD | `assistant_store.py` is Phase 14 code (absent); closest generic analog is `job_store.py:142-176` (WAL + `busy_timeout` 30000, `"job_" + uuid4().hex[:16]`) |

## Metadata

**Analog search scope:** `src/frontend/src/{services,i18n,features/analysis,features/screening,tests/browser}`, `src/backend/app/{api/routes,api,schemas,services,core}`, `src/backend/tests`, `src/ai/wsi_ai/{inference,privacy,imaging,visualization,datasets,generation}`, `src/ai`, `experiments/benchmarks`
**Files scanned:** ~30 (stopped at strong matches per persona early-stopping rule)
**Tracked-source check:** `git ls-files` confirms all 28 cited analog paths tracked (non-empty output)
**Project context:** `CLAUDE.md` → `AGENTS.md` entry point; no `.claude/skills` or `.agents/skills` directories present
**Pattern extraction date:** 2026-10-22
