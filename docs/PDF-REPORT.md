# AI Screening Support Report — operator runbook (Phase 15, 15-03)

How to render, verify, benchmark and review the bilingual, font-embedded
"AI Screening Support Report" PDF. Everything below runs on synthetic
fixtures unless the real-data gate (Task 6) is met; synthetic output is
watermarked and is never performance evidence.

## Prerequisites

- `cd src/backend && .venv/bin/pip install -e "../ai[report]"` (WeasyPrint 70,
  Jinja2; user-approved in 15-03 Task 1).
- poppler (`pdftotext`, `pdffonts`, `pdfinfo`) for the checks.
- A backend with synthetic models allowed plus fake LLM (`seed_assistant_settings`
  in tests; backends B/C/D in the browser harness).

## Render one report (API)

```bash
# Create (202 with a job, 200 when an identical report is completed):
curl -X POST localhost:8000/api/inference/inf_<id>/reports \
  -H 'Content-Type: application/json' -d '{"language": "en"}'
# Poll, download, list, delete:
curl localhost:8000/api/reports/rep_<id>
curl -OJ localhost:8000/api/reports/rep_<id>/pdf
curl 'localhost:8000/api/inference/inf_<id>/reports?lang=en'
curl -X DELETE localhost:8000/api/reports/rep_<id>
```

Selection: `insight_id` (a completed same-inference same-language insight, else
the current-or-unavailable default), `qa_ids` (`null` = all completed capped at
`WSI_REPORT_MAX_QA_PAIRS`, `[]` = none). Failed turns never enter a report, and
every answer must carry this inference id or the request is 422. The R-47 gate
refuses trained-provenance results from older pipelines with 409
`inference_pipeline_stale` before any selection, snapshot or write; GET, list,
download and delete of existing reports stay allowed.

## Verify a PDF

```bash
cd src/backend && .venv/bin/python -m wsi_ai.reporting.pdf_checks check <report.pdf> \
  --report-json <data/processed>/<slide_id>/reports/<rep_id>/report.json \
  [--expect <extra text>]...
```

Prints every D-61 check as JSON and exits non-zero on any false: `pdfinfo`
title, banner, closing statement, `report_id`, section order, Q&A pairs,
citations plus `[n]` markers, the TCGA/GDC acknowledgement in the appendix,
the heatmap caption, shared-formatter confidence strings with no two-decimal
probability rendering, embedded Noto subsets only, no identifier leaks
(`wsi_ai.privacy`), the per-page footer plus synthetic-iff watermark, and no
paper diagnosis wording. The VI probe string (`--expect`) must survive the
round trip byte-identically.

## Benchmark

```bash
cd src/backend && .venv/bin/python ../../experiments/benchmarks/benchmark_report_render.py \
  --runs 5 --out ../../experiments/benchmarks/report_render.json
```

Fixture EN/VI rows (`SYNTHETIC-TESTED`) any time; the `REAL-VERIFIED` row only
via `--report-id` after the real-data gate, recording `pipeline_version_current`.
Committed JSON carries role labels plus aggregates only (refused otherwise).
Budget (estimate, UNVERIFIED): about 5 s for 5 pages.

## Browser E2E

```bash
cd src/frontend && npx vite build && npx playwright test   # needs Node 20+
```

Four backends (clean/seeded/llm-offline/index-missing on 8000-8003 → previews
4173-4176, `workers: 1`): Phase 10 specs untouched, `assistant.spec.ts` (5),
`assistant-states.spec.ts` (2, one per degraded backend), `report.spec.ts`
(EN+VI create-to-download with `pdf_checks` all-true) and `a11y.spec.ts` (4
scoped zero-violation states; the full-page scan is logged, not gating).

## Vietnamese review (UI-05, Q-F)

```bash
cd src/frontend && npx vite-node scripts/export-i18n.ts --out ../../data/reviews/i18n_export.json
cd src/backend && .venv/bin/python ../../experiments/i18n/build_vi_review_packet.py build \
  --scope ../../experiments/i18n/vi_review_scope.yaml \
  --frontend-export ../../data/reviews/i18n_export.json \
  --out ../../data/reviews/vi_review_packet_v1
```

Send `packet.md` plus `packet.csv` to the named native Vietnamese medical
reviewer; apply the returned CSV with `build ... apply` (writes the hash-bound
`knowledge/reviews/language/vi_wording_v1.yaml`, flips the scoped YAMLs).
Without the record UI-05 is BLOCKED and Phase 15 stays open; every VI string
stays UNVERIFIED.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| 409 `inference_pipeline_stale` | Trained result from an older pipeline (or pre-09-02) | Re-run prediction; router-terminal Q&A still answers |
| 409 `report_not_ready` | PDF not rendered yet (or the row failed) | Poll `GET /reports/{id}`; failed rows carry `error.code` |
| 409 `report_busy` on DELETE | A worker holds the report | Wait for completion, then delete |
| 422 `invalid_report_selection` | Unknown/failed/other-inference insight or turn | List the conversation and pick completed turns |
| `report_renderer_unavailable` | WeasyPrint missing in the worker build | Install the `[report]` extra |
| `report_font_integrity` | A vendored TTF changed | Re-vendor from `fonts-noto-core`, never edit in place |
| Fonts check fails in `pdf_checks` | System-font fallback | Only the two vendored families may appear; no emoji |
