---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: ClinicGraphRAG-WSI
current_phase: 05
current_phase_name: Training & evaluation contracts
status: planning
stopped_at: Phase 04 complete, ready to plan Phase 05
last_updated: "2026-10-11T18:57:19.062Z"
last_activity: 2026-10-12
last_activity_desc: Phase 04 complete, transitioned to Phase 05
state_head: 6b2a41911b10fbb3f0f58fce5d7ce3b008a2d39d
progress:
  total_phases: 15
  completed_phases: 1
  total_plans: 4
  completed_plans: 4
  percent: 7
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-10-12)

**Core value:** Everything the user sees is honest: real-data-trained predictions under a
leakage-safe protocol, evidence-cited and safety-filtered generation, or a plain "unavailable".
**Current focus:** Phase 05 — Training & evaluation contracts

## Current Position

Phase: 05 — Training & evaluation contracts
Plan: Not started
Status: Ready to plan
Last activity: 2026-10-12 — Phase 04 complete, transitioned to Phase 05

Planning inventory: 48 prospective plan entries in ROADMAP.md; **4 executable PLAN.md files** on disk (Phase 4 only).
All 15 CONTEXT.md files exist and have completion markers.

Progress: [█░░░░░░░░░] 7% — 1/15 phases complete (Phase 04 verified 2026-10-12; 4/4 executable plans on disk done)

## Performance Metrics

**Velocity:**

- Total plans completed: 4
- Average duration: -
- Total execution time: 0 hours

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 04 | 4 | - | - |

*Updated after each plan completion*
**Per-Plan Metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 04 P01 | 15 min | 4 tasks | 22 files |
| Phase 04 P02 | 17 min | 5 tasks | 18 files |
| Phase 04 P03 | 1h 46m active (6d 9h wall-clock incl. pause) | 11 tasks | 18 files |
| Phase 04 P04 | 1h 29m | 10 tasks | 20 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions; the canonical cross-area register is
`.planning/research/SUMMARY.md` (R-01..R-24).

- [Planning]: D1 AGDPF adapted to WSI (ConvNeXtV2 + Swin → channel-attention fusion → ABMIL)
- [Planning]: D2 Qwen2.5-7B-Instruct via local Ollama; D3 TCGA-NSCLC LUAD vs LUSC; D4 EN/VI output
- [Planning]: R-01 all RAG/LLM/PDF work in worker jobs; R-02 flock GPU lease + Ollama unload
- [Planning]: R-10 site-preserved 5×3 CV + site-disjoint test unlocked once
- [Phase 04]: ADR-26 Accepted: ordered data/ ignore block, anchored /lib/ and /lib64/, benchmark JSON policy enforced by spikelib.sanitize + global guard — Deny-by-default boundary proven by read-only git check-ignore --no-index test (R-04)
- [Phase 04]: R-43 as write-time switch: sanitize() default allows internal IDs, write_result() and benchmark guard forbid slide_/ext_/feat_/inf_/job_ — Committed JSON carries role labels only; drop-in for Phase 6 privacy scan
- [Phase 04]: ADR-27: mpp_tolerance bounds downsample shortfall (0.5263 accepted at 0.05); tolerance enters cache key/extraction_config only when it changed geometry; caps raise PatchCountLimitError
- [Phase 04]: ADR-29 draft: SPK-01 verdict fallback on the swap criterion only (513995 swap-out pages vs 2560; warm ctx8192 decode 10.515 tok/s vs 2.0 passed); proposed q4_K_S is unmeasured; D2 changes only if the user accepts ADR-29 at phase verification — R-15 rule applied to measured numbers; pswpout is system-wide so the cause is not attributed (interpretation UNVERIFIED); user chose continue at Task 6 (no fallback pull)
- [Phase 04]: ADR-30 draft: bge-m3:567m on CPU (num_gpu 0 honoured, Qwen not evicted, truncate false errors with HTTP 400) and qdrant-client 1.19.1 :memory: (exact top-1 1.0, no torch import) both verdict go — Measured in SPK-02 embedder and qdrant windows 2026-10-11; synthetic fixtures, runtime numbers only
- [Phase 04]: constraints-spikes.txt pins torch/torchvision to distribution-metadata versions (2.14.0/0.29.0); the +cu130 spelling is only the runtime __version__ — pip matches constraints against metadata; the post-install check still asserts torch.__version__ 2.14.0+cu130
- [Phase 04]: ADR-28, ADR-30 and ADR-31 accepted as written (user, 2026-10-11) — Ollama external digest-pinned runtime; bge-m3 CPU + qdrant :memory:; timm/GDC/WeasyPrint toolchain
- [Phase 04]: ADR-29 accepted amended (user, 2026-10-11): D2 kept (qwen2.5:7b-instruct-q4_K_M, num_ctx 8192, num_thread 12, keep_alive 10m); the measured R-15 verdict stays fallback in the JSON; swap failure is an OPEN RISK to re-measure in a quieter window before Phase 13 sets LLMSpec pins; q4_K_S stays an unmeasured alternative — user decision overrides the verdict on the recorded caveats (decode 10.515 vs 2.0 tok/s, MemAvailable min 8905289728 B, system-wide unattributable swap counter)
- [Phase 04]: SPK-03 go with fp16 for both encoders (cosine min 0.99998033 / 0.99992288); bf16 fails the 0.999 rule so Phase 8's fallback is fp32 — measured offline on RTX 3050; CC-BY-NC-4.0 weights accepted for strictly non-commercial course use (fetch run by the orchestrator at the user's request)
- [Phase 04]: SPK-04 direct GDC API (not gdc-client): 206 resume, MD5 and Content-MD5 match, J2K usable, but only 0.512 / 1.402 MB/s measured, so Phase 6 plans the cohort download as a multi-day resumable background job

### Pending Todos

- Contracts reconciled 2026-09-29 (SUMMARY R-41..R-52; findings.json status `reconciled`). Re-review the affected scope after the executable plans exist.
- Generate executable plans for phases 5–18 (`/gsd-plan-phase <N> --reviews`) and review those artifacts; the cross-phase review covered context/plan breakdowns only.
- Phase 4 user actions are all done (Ollama pulls, constrained install, licence fetch, TCGA download approval, ADR-28..31 decisions on 2026-10-11).

### Blockers/Concerns

- [Review] The 19 cross-phase findings are reconciled at the planning level (R-41..R-52). Each acceptance check is a named test in a phase exit checklist and is proven only at execution. This is not execution approval.
- [Phase 13] Qwen2.5-7B swap risk OPEN (ADR-29 accepted-amended, D2 kept as q4_K_M): re-measure SPK-01 in a quieter window before Phase 13 sets its LLMSpec pins; fold in an Ollama RSS instrument check (the recorded 241 MB peak was accepted as recorded in UAT, 2026-10-12); q4_K_S is unmeasured.
- [Phase 6] Open user decisions Q-A (cohort size), Q-B (magnification policy), Q-G (commit manifest).
- [Phase 11] Q-C non-commercial confirmation for CC BY-NC knowledge sources (the CC-BY-NC ConvNeXtV2 weights were accepted for strictly non-commercial course use; ratified by the user 2026-10-12, 04-SECURITY.md).
- [Phase 4 follow-up] 04-REVIEW.md warnings open: WR-01 nested `*/data/` not git-ignored, WR-02/03 spike sanitizer gaps (mid-string paths, NaN), WR-04 WeasyPrint https-probe evidence + phase4-report §7 claim, WR-05 GDC stream byte caps — `/gsd-code-review 04 --fix`.
- [Phase 6] TCGA spike slides (roles A/B) are in data/raw/tcga_nsclc/slides — do not run the backend/UI manually against data/raw until the Phase 6 D-49 redaction lands.
- [Phase 11] Q-D supervisor decision on Bộ Y tế 4825/QĐ-BYT (Art. 15); manual source acquisition.
- [Phase 13/15] Q-F native Vietnamese medical reviewer not yet assigned.
- [Env] `.env.example` is blocked for agents by a deny rule — the user must add new `WSI_*` settings.

## Deferred Items

| Category | Item | Status | Deferred At | Milestone |
|----------|------|--------|-------------|-----------|
| data-mgmt | Browser upload, dataset management, history (former Phase 6) | deferred | 2026-09-28 | v2.0 |
| model | Pathology foundation encoders, CPTAC external test, 300-patient cohort | deferred | 2026-09-28 | v2.0 |
| rag | SSE token streaming, reranker, guard model | deferred | 2026-09-28 | v2.0 |

## Session Continuity

**Stopped at:** Phase 04 complete, ready to plan Phase 05

Last session: 2026-10-11T18:58:37Z
Source revision reviewed: `0968395d912461185c617c34bc1ac864871b4af5`.

- All 15 contexts are present with the completion markers from the previous revision round.
  `_context_status.json` is historical and stale; do not use it to rerun completed context agents.

- GSD `init.review` was run for phases 04–18, together with `roadmap analyze` and `validate health`.
- The original host review found 14 contract conflicts; Claude corroborated those and added five leads.
  The adjudicated register tracks 18 open findings and one known/deferred metadata issue (XR-19).
  Detailed evidence and acceptance checks are in `.planning/reviews/2026-09-29-cross-phase/findings.json`;
  each phase has an updated `NN-REVIEWS.md` handoff. No context or implementation fix was applied.

- Claude retry completed through `gsd-tools query review-lane invoke`; the raw response and original
  quota attempt are retained separately. Source inputs were unchanged. Claude saw the prior host
  report and inspected targeted sections; this round is **not blind consensus or execution approval**.

- Health: no errors; existing W019 for `.planning/OVERVIEW.vi.md` remains. No application tests were
  needed for review-only artifacts. The old issue files and `_crossphase_notes.md` remain until
  reconciliation is verified.

Update 2026-09-29 (reconciliation): six per-file-group agents plus orchestrator edits applied R-41..R-52 to all 15 contexts, ROADMAP (cross-track gates, plan bullets) and REQUIREMENTS (ENC-05). The temporary files `_context_status.json`, `*-REVIEW-ISSUES.json` and `_crossphase_notes.md` were removed; git history keeps them.

Update 2026-09-29 (Phase 4 planning): research → validation strategy → pattern map → planner → plan-checker (passed first iteration). The decision-coverage gate could not parse 04-CONTEXT `- **D-NN** …` bullets; they were normalized to the colon form (`- **D-NN:** …`, content unchanged) and the gate then passed 41/41. Post-planning gap analysis: 49/49 covered.

Next: Phase 04 verification (code review, verifier, phase completion by the orchestrator); then plan the next phase with
`/gsd-plan-phase 5 --reviews`. Operator rule until Phase 6 D-49: do not run the backend or UI manually against `data/raw` while the TCGA spike slides exist.
Resume file: None
