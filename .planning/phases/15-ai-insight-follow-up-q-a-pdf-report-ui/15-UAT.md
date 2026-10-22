# 15-UAT: Phase 15 user acceptance record

**Phase:** 15-ai-insight-follow-up-q-a-pdf-report-ui · **Plan:** 15-03 Task 6
**Status:** BLOCKED (real-data gate) — recorded 2026-10-23

## Real-data UAT (RPT-01 R, RPT-03 R, ROADMAP criteria 1–2)

**Reply:** `real blocked: no trained model, no TCGA slides, Qwen not pulled, Ollama stopped (user deferred live runs on 2026-10-22)`

**Prerequisite check (2026-10-23, this host):**

| Prerequisite | State |
|---|---|
| 09-02 merged + real inference re-run with `pipeline_version == INFERENCE_PIPELINE_VERSION` | Not met — no real inference exists on this host |
| Registered TRAINED-ON-REAL model (V0, or V4 once 09-03 registers it) | Not met — `data/models/` is empty |
| TCGA slides under `data/raw/tcga_nsclc/` | Not met — `data/raw/` holds only `README.txt` |
| Digest-pinned Qwen pulled + Ollama running | Not met — Ollama is stopped / not on PATH |
| Active real index | Active (`idx_8cf237528cb333ff`), but insufficient alone |
| Idle machine | n/a (gate blocked before scheduling) |

**Consequences (honest, per plan):**

- RPT-01 R, RPT-03 R and ROADMAP criteria 1–2 stay explicitly BLOCKED.
- No REAL-VERIFIED row predates 09-02; `experiments/benchmarks/report_render.json`
  holds SYNTHETIC-TESTED fixture rows only.
- UI-01..03 stay I+S on synthetic fixtures regardless; only the R rows move
  through this gate.
- A pre-bump 1.0.0 `inference_pipeline_stale` 409, when a real inference
  eventually exists, is correct behaviour, not a defect.

## What unblocks this file

When the prerequisites hold, the executor (or user) runs, on one real TCGA
slide with the machine otherwise idle: EN+VI insights, the two paper
questions plus a dosage plus an emergency question, both PDF downloads,
`pdf_checks check` on each, and the benchmark with `--report-id`; then this
file records the 09-02 commit, the inference `pipeline_version`, and the
ROADMAP criterion 1–2 observations as REAL-VERIFIED.

## Other manual checks (open)

- Keyboard-only pass (insight → drawer → chat → report): not yet recorded.
- Playwright browser runs need Node 20 (host has Node 18): not run, never faked.
- VI medical review (UI-05, Q-F): blocked — no native Vietnamese medical
  reviewer arranged yet; see 15-03-SUMMARY.md Task 7.
