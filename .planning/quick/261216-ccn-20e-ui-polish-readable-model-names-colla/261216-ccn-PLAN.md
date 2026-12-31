# QUICK-261216-CCN: 20E UI polish — readable model names, collaboration UX

Short, low-risk frontend + additive-backend polish. Live demo on :8000/:4173 keeps
running: no Playwright, no restarts, no touching `data/` or `experiments/runs`.
Backend changes take effect on the user's next backend restart; frontend changes
go live via `vite build` (preview serves the new `dist`).

## Tasks

1. **B1 — ModelInfo display fields (backend, additive).**
   - `src/backend/app/schemas/analysis.py`: `ModelInfo` += optional
     `display_label: str | None`, `variant_id: str | None`, `mixer: str | None`,
     `role: Literal["deployed","baseline","experimental"] | None`.
   - `src/backend/app/services/analysis_service.py`: build them in
     `_card_public_fields` (needs `mixer` + refit-variant `M1` → also read the
     checkpoint contract via `model_registry.load_contract`, torch-free) +
     a `_display_label(...)` helper:
     `variant_id` = card `deployment.variant_id` ?? `model.variant` ??
     checkpoint/validated-card `training|protocol.refit.epochs_source.variant`
     ?? `None` (→ short falls back to `model_id`); `mixer` from
     `model_config.mixer` when architecture is `context_mil`; short encoder
     names derived from the encoder specs' `display_name` (text before `" ("`),
     e.g. `V4 · ConvNeXt V2-Tiny + Swin-T (deployed)`,
     `M1 · Phikon-v2 + Mamba (experimental)`, `V0 · ResNet-50 (baseline)`;
     `role` = experimental / deployed (existing claim logic) / baseline when
     `model_id` equals `release_v1.yaml:baseline_model_id` (read via
     `wsi_ai.runtime.paths.experiments_configs_dir`, cached, failure → `None`).
   - Backend tests: new display-field assertions in
     `src/backend/tests/test_analysis_api.py` (V4 dual entry, M1-style
     context_mil entry, no-card entry → all `None`).

2. **B2 — SlideSummary.cohort_partition (backend, additive).**
   - `src/backend/app/schemas/slides.py`: `SlideSummary` +=
     `cohort_partition: Literal["development"] | None = None`.
   - `src/backend/app/services/slide_registry.py`: set it when the slide's
     `slide_id` is in the dev selection — `data_dir/tcga_nsclc/manifest/
     selection_v1.csv` rows mapped with the existing helpers
     `wsi_ai.datasets.tcga_nsclc.slide_ref_for` + `wsi_ai.slide_identity.
     compute_slide_id`, mtime-cached, manifest problems → `None` (never fail
     listing, never log identifiers; output carries no GDC ids/barcodes).
   - Backend tests: tmp `tcga_nsclc/slides/<gid>/<file>` + manifest CSV →
     tagged; missing manifest → `None`.

3. **F1 — types, labels helper, catalogue keys.**
   - `src/frontend/src/services/api.ts`: optional `display_label/variant_id/
     mixer/role` on `ModelInfo`, optional `cohort_partition` on `SlideSummary`.
   - New `src/frontend/src/features/analysis/modelLabels.ts`: `modelLabel(model)`
     (backend `display_label` ?? `model_id`), `modelShortId(model)`
     (`variant_id` ?? `model_id`), unit-tested.
   - `en.ts` + `vi.ts` (VI UNVERIFIED drafts, catalogue parity, no forbidden
     terms, `{step}`-style safe vars only): `details.technical`
     ("Technical details"), `app.subtitle` new text, `analysis.encoder.status.
     missing` → "not extracted yet", model select/row keys, `analysis.job.*`
     elapsed/ETA + `analysis.job.error.<code>` friendly messages + fallback,
     `slides.dev_cohort` tag, `screening.model.*` line keys,
     `analysis.other_results.*` keys, `workflow.*` stepper keys.

4. **F2 — AnalysisPanel: U1 labels, U2 details, U4 jobs, U7 other results.**
   - Model `<select>`: readable label, raw `model_id` in `title` + muted code.
     Prediction "Model" row: label + muted code `model_id`.
   - Experimental override/parity note collapses into
     `<details><summary>{details.technical}</summary>`; badge + one-line note stay.
   - `JobProgress`: elapsed + simple ETA from `progress_done/total` and
     `started_at ?? created_at`; failed jobs show the friendly
     `analysis.job.error.<code>` message (fallback `error.unknown`-style) with
     raw code/message in `<details>`.
   - "Results on this slide": same-extraction results for other models (label,
     predicted class, `formatPercent` confidence), click selects that model;
     neutral wording only.

5. **F3 — Screening U2+U6, slide list U5 tag.**
   - `ScreeningOutput` calibration-note paragraph → `<details>` (summary
     `details.technical`); `ReadyCard` names the producing model
     (display label + Experimental badge when `selection.model.experimental`).
   - `SlideBrowser`: `slides.dev_cohort` tag when `cohort_partition ===
     "development"`.

6. **F4 — U3 workflow stepper.**
   - New `WorkflowStepper` (`<ol>`, `aria-current="step"`, text+status not
     colour-only) above `Tabs` in `App.tsx`, derived only from already-fetched
     state (`selection.status`: ready extractions, feature caches for the
     selected model's encoders, active jobs, inference result; tissue done =
     mask present or patches exist; review done = screening view `ready`).
     Clicking a step switches tabs via a new optional `Tabs.selectRequest`
     `{id, nonce}` prop (uncontrolled behaviour otherwise unchanged).

7. **F5 — vitest updates.** Update `AnalysisPanel.test.tsx`
     (select text, `missing` → new string, failed-job copy, override details),
     `ScreeningOutput.test.tsx` (details + model line), `SlideBrowser`-level
     coverage, plus new `modelLabels.test.ts` + `WorkflowStepper.test.tsx`.
     Keep wording suites green.

8. **Validate + build.** Foreground only: `cd src/frontend &&
   npx tsc --noEmit && npx vitest run`; backend touched-test files +
   `test_docs_consistency.py` (one known pre-existing failure
   `test_adr_references_resolve`) + import-guard test from `src/backend`;
   `cd src/frontend && npx vite build`. No restarts.

## Files

- Backend: `app/schemas/analysis.py`, `app/services/analysis_service.py`,
  `app/schemas/slides.py`, `app/services/slide_registry.py`,
  `tests/test_analysis_api.py`, slides/registry tests.
- Frontend: `services/api.ts`, `features/analysis/modelLabels.ts`,
  `features/analysis/AnalysisPanel.tsx`, `features/screening/ScreeningOutput.tsx`,
  `features/slide-browser/SlideBrowser.tsx`, `components/Tabs.tsx`, `App.tsx`,
  new `features/workflow/WorkflowStepper.tsx`, `i18n/en.ts`, `i18n/vi.ts`,
  tests.

## Risks / notes

- `encoder_specs.py` and `release_v1.yaml` are release-frozen: read-only use.
- Backend display fields are additive/optional; old frontends keep working.
- `app.subtitle` and encoder `missing` string changes break existing test
  expectations → updated in F5.
- Backend label code runs in the API process: must stay torch-free
  (stdlib + `wsi_ai` metadata modules only; import-guard test covers it).
