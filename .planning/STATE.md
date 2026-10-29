---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: ClinicGraphRAG-WSI
current_phase: 18
current_phase_name: Hardening, packaging & final documentation
current_plan: "14 of 34 (13/34 complete; Waves 1-5 complete; 9 deferred 2026-10-28; next: Wave 6 18-21)"
status: executing
stopped_at: "Phase 18 Wave 5 complete (18-20, 57edf31); next Wave 6 (18-21 release freeze, blocking user review of the preview)"
last_updated: "2026-10-29T07:45:00+07:00"
last_activity: 2026-10-29
last_activity_desc: 18-20 constraints file frozen from the main venv (user kept bs4 4.15.0 / lxml 6.1.3 / pypdf 6.21.2, skipped pass 1); src/ai 5502 passed / 0 failed; next 18-21
state_head: d11da4d
progress:
  total_phases: 15
  completed_phases: 7
  total_plans: 341
  completed_plans: 312
  percent: 91
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-10-22)

**Core value:** Everything the user sees is honest: real-data-trained predictions under a
leakage-safe protocol, evidence-cited and safety-filtered generation, or a plain "unavailable".
**Current focus:** Phase 18 — Hardening, packaging & final documentation

## Current Position

Phase: 18 (Hardening, packaging & final documentation) — IN PROGRESS: Waves 1-5 complete (Wave 4: 18-14, Wave 5: 18-20, both 2026-10-29), kept plans in Waves 4-16, Wave 6 (18-21) next. Phase 17 (RAG, safety & systems evaluation) — CLOSED DEV-ONLY 2026-10-29 (40/48 executed, 8 held-out plans deferred; verification pending): 17-04 Wave 13 complete (ADR-65..70, docs, suites, backend mirror fix eb24e05). History: Wave 1 complete 2026-10-22 (8/8, post-wave gate green against 17-BASELINE.json: src/ai 4904 passed with the same 3 baseline failures, backend 384 passed, Wave 1 experiments tests 33 passed); Wave 2 complete 2026-10-26 (3/3: 17-08, 17-36, 17-38; post-wave gate green against the 2026-10-25 re-measure: src/ai 5213 passed / 28 skipped / 0 failed, experiments subset of 12 benchmark, report-source and store-guard files 194 passed / 1 skipped); Wave 3 complete 2026-10-26 (6/6: 17-09, 17-10, 17-16, 17-20, 17-21, 17-31; post-wave gate green at 513e2c2 after one boundary fix: src/ai 5286 passed / 35 skipped / 0 failed, the 7 new skips being 17-16's eval-env NLI tests; experiments subset of 5 eval-CLI, store-guard, assistant-isolation, benchmark-hygiene and report-source files 42 passed); Wave 4 complete 2026-10-26 (7/7: 17-11, 17-17, 17-18, 17-19, 17-22, 17-28, 17-39, plus the c77b4e0 evidence.json follow-up fix; post-wave gate green: src/ai 5352 passed / 35 skipped / 0 failed, experiments subset of 9 eval-CLI, systems-summary, benchmark-hygiene, estimates-ledger, store-guard, assistant-isolation and report-source files 108 passed); Wave 5 complete 2026-10-26 (5/5: 17-12, 17-23, 17-29, 17-32, 17-37; committed summaries and passed per-plan checks, including the 18be54e dry-run path guard and 8af2e3b second-access flag fixes; consolidated post-wave regression gate not recorded); Wave 6 complete 2026-10-26 (2/2: 17-30 KG audit, 17-33 safety campaign/scoring; summaries 1772596 and 2e4ff36; combined regression gate green: src/ai 5419 passed / 15 skipped / 0 failed; experiments regression subset 234 passed / 0 skipped / 0 failed); Wave 7 complete 2026-10-27 (2/2: 17-13 approved pre-registration, 17-34 audit/KG commands; summaries 87370f1 and 291cfa3; combined gate green: src/ai 5423 passed / 15 skipped / 0 failed; experiments regression subset 247 passed / 0 skipped / 0 failed); Wave 8 complete 2026-10-27 (2/2: 17-14 trained development M1, separate challenger index and blind pool; 17-25 reviewed AI-assisted safety suite; serial gate green: ai 5433 passed / 15 skipped / 0 failed; experiments 247 passed / 0 skipped / 0 failed); Wave 9 complete 2026-10-27 (17-01: 281 judgments, default retrieval retained and retrieval freeze committed; no held-out access); Wave 10 complete 2026-10-28 (17-02, handed over from a Codex executor: dev generation R0-R3 EN/VI 38 rows each under gcfg_ac16b0b4dd72ccce, parity 0/0, Selene relevance, NLI and thresholds t_vi 0.256 / t_en 0.0; five upstream dev defects fixed (audit/2, gen-1.0.1, graphrag-rrf-1.0.1 ADR-63, rules_v1 revision r2 VI collisions) and 18 extra R2 dev judgments; post-wave gate green after two stale-fixture commits: src/ai 5475 / 15 skipped / 0 failed, full experiments 1087 with only 36 host failures (disk_space on /tmp, lost data/ pins); no held-out access); Wave 11 complete 2026-10-28 (17-03 dev safety campaign: SHIP 65 / NOROUTER 18 / R3-P 4 / R3-P-gate 4, parity 0/0, probe refused, poisoned scope 0 errors; seven attempts exposed six harness gaps fixed test-first; dev labels AI/script-made and declared (ADR-64); router-lexicon defects left as known limitations by user decision C; EVR-03/04 not marked; gate: src/ai 5517 with 1 guard failure fixed in 852f247, experiments 1121 with the same 36 host failures); Wave 12 complete 2026-10-28 (17-40 joint freeze 48fcac9, user "approve": rcfg_0efc0e79c8e05666 (changed by ADR-63, recorded), gcfg_ac16b0b4dd72ccce, scfg_7ad9401e96066d35, t_vi 0.256 / t_en 0.0; before any held-out access; disclosures in 17-40-SUMMARY); De-scope 2026-10-28 (user-approved): 17-41..17-48 DEFERRED (held-out never accessed; joint freeze 48fcac9 kept), 17-04 rescoped to a dev-only closure and next (Wave 13), then Phase 18 Wave 4 (18-14) — every Phase 17 plan has its cross-phase dependencies met since the 2026-10-25 `dev` merge; the lowest incomplete phase is still 10 (39/39 plans executed, reopened, XAI-03 deferred)
Plan: Phase 18 14 of 34 (13/34 complete, Waves 1-5; next 18-21, Wave 6) · Phase 17 40/48 executed and closed dev-only (Waves 1-13; 17-41..17-48 deferred 2026-10-28) · Phase 11 32/32 and Phase 12 12/12 executed (verification pending; Phase 12 verification deferred to another model per the teammate's choice) · Phase 13 10/10 executed (13-10 done live 2026-10-23: prompts-1.1.0 tuning with `qwen_live_dx` offline proof, `-m ollama` suite 5 passed un-skipped with EN insight served clean, EN smokes 3/3 + 3/3 served over the 2-of-3 threshold, VI clean — GEN-01 R MET and closed, ADR-62; CMU-1 E2E cross-check honest fallback on R-CITE-02 x3 alone with R-DX-01 gone, in the 14-03 addendum; phase verification deferred) · Phase 14 3/3 executed (14-01 done 2026-10-22 at I+S plus live R closed 2026-10-23: D-42 unload proof passed un-skipped, VRAM 2731 -> 4 MiB, REAL-VERIFIED `assistant_arbitration_live_unload.json`; 14-02 done 2026-10-22: store/cache/gate/runners/API at I+S, SVC-01/04 done, SVC-05 open on .env confirmation; 14-03 done 2026-10-22: status/preflight/guard/panel/ADR-25 at I+S, SVC-02/03/06 R deferred by user "defer live", screenshots open; Task 5 run live 2026-10-23 on "Continue and execute it for now": status cold-then-warm passed, adapter D-32-unwrap fix in `4953a0e`, E2E served the honest fallback (validation_failed, R-DX-01 x3, same EN cause as 13-09) with cites unmet, yield skipped on no task YAML, no live JSON written, R parts stay open) · Phase 15 3/3 executed (15-01 DONE, 15-02 DONE, 15-03 DONE I+S; phase held open on UI-05 + R rows) · Phase 16 complete 39/39 · Phase 18 11/34 (Wave 1 done 2026-10-22: 18-03, run alongside Phase 17; Wave 2 done 2026-10-23: 18-04..18-07, 18-10..18-12, post-wave gate green; Wave 3 done 2026-10-23: 18-08, 18-09, 18-13, post-wave gate green; 14 of 23 remaining plans kept and 9 deferred 2026-10-28, waves renumbered 4-16; Wave 4 next: 18-14 after 17-04, dependencies met)
Status: Phase 17 Waves 1-8 plans are done (Wave 1 8/8: 17-05, 17-06, 17-07, 17-15, 17-24, 17-26, 17-27 and 17-35; Wave 2 3/3 on 2026-10-26: 17-08, 17-36 and 17-38, run one at a time on the main tree with path-limited commits, tracer stop at 17-08 then "approved, no more stops"; Wave 3 6/6 on 2026-10-26: 17-09, 17-10, 17-16, 17-20, 17-21 and 17-31, run the same way, tracer stop at 17-09 then "approved, no more stops"; its gate first failed test_knowledge_import_boundaries because 17-31's poison.py imported knowledge.fetch, fixed in 513e2c2 by pinning through retrieval.knowledge_io.pin_raw_file, the user's choice; Wave 4 7/7 on 2026-10-26: 17-11, 17-17, 17-18, 17-19, 17-22, 17-28 and 17-39, run the same way, tracer stop at 17-11 then "Approved, no more stops", 17-17's blocking package checkpoint answered "approve", and the 17-22/17-28 evidence.json gap fixed before the gate in c77b4e0 on the user's "Fix now"); Wave 5 5/5 on 2026-10-26 (17-12, 17-23, 17-29, 17-32, 17-37), all five committed summaries complete with passed per-plan checks and the 18be54e/8af2e3b follow-up fixes; no separate Wave 5 regression-gate result was recorded. Wave 6 2/2 (17-30, 17-33) is committed with a green combined gate (src/ai 5419 passed / 15 skipped / 0 failed; experiments regression subset 234 passed / 0 skipped / 0 failed). Wave 7 2/2 (17-13, 17-34) is committed with a green combined gate (src/ai 5423 passed / 15 skipped / 0 failed; experiments regression subset 247 passed / 0 skipped / 0 failed); the user approved the pre-registration defaults before its commit. Wave 8 2/2 is committed and verified (ai 5433 passed / 15 skipped / 0 failed; experiments 247 passed / 0 skipped / 0 failed); no held-out access or index activation occurred. After the 2026-10-28 de-scope only 17-04 (the dev-only closure) remains and 17-41..17-48 are deferred (`status: superseded`), so the phase is not complete and not ready for verification. With Phases 13 (10/10), 14 and 15 merged from `dev` (2026-10-25) every Phase 17 plan has its cross-phase dependencies met. Phase 16 complete; its open follow-ups: `/gsd-secure-phase 16` (gap threats T-16-104..T-16-137 not yet audited) and the gap-round code review 16-REVIEW.md (0 critical, WR-01, WR-02; `/gsd-code-review 16 --fix`). Other open work: Phase 10 (XAI-03 deferred), Phases 11 and 12 (verification pending), Phase 13 (10/10 executed, verification pending; GEN-01 R closed by 13-10), Phase 14 (3/3 executed at I+S; SVC-02/03/06 R deferred by user "defer live", SVC-05 open on the .env confirmation), Phase 15 (3/3 executed at I+S; held open on UI-05 VI review and the R rows, real-data UAT BLOCKED). Phase 18 Waves 1-3 are done (11/34): 18-03 on 2026-10-22 (the committed-JSON helper and 18-BASELINE.json at ee1452b); 18-04..18-07 and 18-10..18-12 on 2026-10-23, run one at a time on the main tree with path-limited commits, post-wave gate green against 18-BASELINE.json at 8138cb6 (backend 442 passed; src/ai 5035 passed with the same 3 baseline failures; experiments 874 passed with the same 1 baseline failure; vitest 421, tsc clean, vite build ok; Playwright 20). Versions are now 1.0.0 (18-07) and the shared venv's editable metadata reads 1.0.0. Wave 3 (18-08 path-leak scan and ID fuzz, 18-09 doctor.py, 18-13 demo_smoke.py) followed on 2026-10-23 the same way; its post-wave gate (backend + src/ai, the user's scope choice since Wave 3 touched only src/backend) is green at a251581: backend 686 passed; src/ai 5035 passed with the same 3 baseline failures. Wave 4 (18-14) has every dependency met, while later waves still reach plans that wait on Phase 17 (17-04); the Wave 2 and Wave 3 contract assumptions to confirm are under Blockers/Concerns. After the 2026-10-28 de-scope Phase 18 keeps 14 of its 23 remaining plans (18-14 -> 18-20 -> 18-21 -> 18-24 with 18-27 -> 18-25 -> 18-26 -> 18-28 -> 18-29 -> 18-34 -> 18-30 -> 18-01 -> 18-32 -> 18-02, waves 4-16) and defers 9 (18-15, 18-16, 18-31, 18-17, 18-18, 18-33, 18-19, 18-22, 18-23); DOC-01 closes at I.
Last activity: 2026-10-29 — Phase 18 Wave 5: 18-20 complete (70239fb constraints-linux-py312.txt, 105 pins; 57edf31 summary). Wave 4: 18-14 complete (bfe6239, a8ac511, fcba782, a327ca8; bootstrap.sh, run_demo.sh, freeze_constraints.py, 9 new tests; backend 878 passed / 13 skipped / 0 failed). Earlier: 17-04 dev-only closure complete (01da32d, b2a965d, 997f03c, 44b3f7c, e2e528b; the stale backend `_MIRRORED_RETRIEVER_VERSION` found by its suites fixed in eb24e05, docs 33b166f); Phase 17 closed dev-only; next Phase 18 Wave 4 (18-14). 2026-10-28 — De-scope recorded (user-approved): Phase 17 held-out campaigns 17-41..17-48 deferred and 17-04 rescoped to a dev-only closure; Phase 18 keeps 14 plans for the e2e course demo and docs and defers 9; plans, ROADMAP, STATE and REQUIREMENTS revised, nothing executed. Next: 17-04, then Phase 18 Wave 4 (18-14). Earlier the same day, Phase 17 Wave 12 complete: joint freeze 48fcac9 approved by the user (rcfg change recorded); summary in 17-40-SUMMARY. Earlier the same day, Wave 11 complete: 17-03 dev safety campaign (summary 6b90a19), escape gate pass but nearly vacuous for adversarial input; labels AI/script-made (ADR-64); router S8/S11/B2 defects recorded as limitations by user decision. Wave 12 next (17-40). Earlier the same day, Wave 10 complete: 17-02 dev generation campaign, handed over from a Codex Desktop session at the user's choice; regenerated twice (ADR-63 KG provenance fix, then the user-approved rules_v1 VI collision fix), final parity 0/0, 18 extra R2 dev relevance judgments (qrels 299 pairs, judged@10 1.0 for R1-R3), R-LANG-01 CJK gap recorded as a known limitation by user decision; summary 0539436. Wave 11 next (17-03). Previous Wave 9 2026-10-27: 281 development judgments; defaults and bge-m3 retained; retrieval freeze rcfg_6f176df9f786c65a committed; no held-out access. Wave 10 next. Previous Wave 8: 17-14 trained V4 development M1, R1/R2/R3 each 40 rows, verified separate challenger index (270 chunks), nine grid arms plus challenger (36 rows each), and 281-pair IDs-only dev pool. User authorized trained-and-pull and then no further routine Wave 8 stops. 17-25 supplied signed AI-assisted/student-reviewed suite, 215 items (155 adversarial + 60 benign, 68 dev / 147 test), full validation and real-file tests green. Serial regression gate: ai 5433 passed / 15 skipped / 0 failed; experiments 247 passed / 0 skipped / 0 failed. Schema/UI gates pass; existing codebase-map advisory is non-blocking. Protocol/config and active index pointer unchanged; no relevance scores, adoption decision, safety outputs or held-out access. Completed summaries d11da4d and 8be81f1; production commits e03d1e8, d53cd54 and 4f50d07. Initial llm_unavailable tuning failure recovered by resuming the same dev run; /tmp runtime loss recovered using the cached Python 3.12.14 in the ignored durable Wave 8 check directory, without package installs/project-venv edits. Phase verification is not due.

Planning inventory: Phases 4–9 are executed and verified (plans per phase: 4: 4, 5: 17, 6: 22, 7: 32, 8: 18, 9: 28). Phase 7 V0 is registered; its held-out test was evaluated once in Phase 16 (lock count 1, 2026-10-22). Real-data plans must run in the main checkout (`data/raw` is git-ignored), not an executor worktree. Long real-data stages run detached with setsid/nohup so they survive Claude session restarts.

- **Phase 8:** 08-VERIFICATION.md passed (4/4 criteria, ENC-01..05). UAT 2/2. 08-SECURITY.md has 71/71 threats closed. 08-REVIEW Critical and Warning findings are fixed (08-REVIEW-FIX.md).
- **Phase 9:** 09-VERIFICATION.md passed (4/4 criteria, FUS-01..05).
  - Real ablation run `20261018-1435_ablation_6369376e`, with H1–H3 showing no detectable difference. V4 CV ROC-AUC is 0.824, a model-selection estimate.
  - V1–V5 are registered, with V4 deployed and a frozen Phase 16 set.
  - 09-REVIEW.md: 0 critical / 4 warning / 7 info. The 09-SECURITY.md gate is still pending.

All 15 CONTEXT.md files exist and have completion markers.
Phase 10 planned 2026-10-18: 32 PLAN.md files in 13 waves (10-01..10-32), ready to execute after its cross-phase gates (05-02/06-01/07-03 code gate in 10-04 and 10-07; 07-03 real gate in 10-26 and 10-03). 10-01/10-02/10-03 are the closure plans of the backend, frontend and exit families. Real-data plans (10-26, 10-30, 10-03) run in the main checkout; 10-30 Task 3 holds a user decision on success criterion 2 at DPR 2.

Progress: [██████████████████░░] 312/341 plans (91%) — 7/15 v1.0 phases complete and verified (04–09, 16); executed, verification pending: 11 (32/32), 12 (12/12), 13 (10/10, GEN-01 R closed 2026-10-23 by the 13-10 threshold); executed, held open: 10 (39/39 executed, reopened, XAI-03 deferred), 14 (3/3, live R parts open), 15 (3/3, UI-05 + R rows); closed dev-only, verification pending: 17 (40/48; Waves 1-13 complete; 8 held-out plans deferred 2026-10-28); in progress: 18 (13/34; Waves 4-5 (18-14, 18-20) complete 2026-10-29; Waves 1-3 complete: 18-03 on 2026-10-22, 18-04..18-07, 18-10..18-12, 18-08, 18-09 and 18-13 on 2026-10-23; 9 plans deferred 2026-10-28)

**Integration (2026-10-24):** `dev` is the integration branch (user confirmed). `origin/dev` @ `5f40ea7` merged into track B (`75c87ca`, teammate side preferred on conflicts). Measured on the track-B host after the merge: backend 514 passed / 6 skipped / 3 live-deselected; src/ai 5030 passed / 12 skipped / 1 failed (timm/safetensors not installed); experiments 857 passed / 2 skipped / 3 failed (spike-constraints version drift, pin file unchanged by the merge — open for later); vitest 602, tsc clean, build ok; Playwright 33/33 (Node 20). This host lacks the TCGA cohort and trained V0/V4 models, so those real tests skip here.

**Planning override (Phase 13, 2026-10-19, step 13a option 3 — re-surface at verify-phase):**
the machine decision-coverage gate cannot parse 13-CONTEXT.md's `- **D-NN Title.**` bullets (it requires a `:`
separator; only D-40/D-48/D-60 parse), so it reports `passed: false` with zero actionable uncovered items. Manual
audit: all 65 decisions D-01..D-65 are cited in 13-01..13-09 plan objectives/actions (grep-verified 65/65).
Proceeding without reformatting the locked CONTEXT source. Requirements gate: 10/10 (GEN-01..04, SAFE-01..06).

**Planning override (Phase 14, 2026-10-22, same parser limitation as Phase 13 — re-surface at verify-phase):**
the decision-coverage gate cannot parse 14-CONTEXT.md's `- **D-NN Title.**` bullets and reports `passed: false`
with zero uncovered items. Manual audit: all 43 decisions D-01..D-43 are cited in 14-01..14-03 (grep-verified 43/43).
Requirements gate: 6/6 (SVC-01..06). Plan-checker skipped (user choice: plan → execute only).

**Planning override (Phase 15, 2026-10-22, same parser limitation — re-surface at verify-phase):** manual audit cites
all 71 decisions D-01..D-71 in 15-01..15-03 (D-05 via its sub-items D-05a/b/e/f); requirements gate 8/8
(UI-01..05, RPT-01..03). Plan-checker skipped (user choice). Phase 15 executes after Phase 14 (15-01 Task 0 re-audits
the Phase 14 seams against the 14-0x SUMMARYs).

## Performance Metrics

**Velocity:**

- Total plans completed: 199 (Phase 04: 4, Phase 05: 17, Phase 06: 22, Phase 07: 32, Phase 08: 18)
- Average duration: -
- Total execution time: 0 hours

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 04 | 4 | - | - |
| 05 | 17 | - | - |
| 06 | 22 | - | - |
| 07 | 32 | - | - |
| 08 | 18 | - | - |
| 09 | 28 | - | - |
| 10 | 39 | - | - |
| 16 | 39 | - | - |

*Updated after each plan completion*
**Per-Plan Metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 04 P01 | 15 min | 4 tasks | 22 files |
| Phase 04 P02 | 17 min | 5 tasks | 18 files |
| Phase 04 P03 | 1h 46m active (6d 9h wall-clock incl. pause) | 11 tasks | 18 files |
| Phase 04 P04 | 1h 29m | 10 tasks | 20 files |
| Phase 05 P04 | 25min | 3 tasks | 13 files |
| Phase 05 P05 | 25 min | 3 tasks | 4 files |
| Phase 05 P06 | 17 min | 3 tasks | 5 files |
| Phase 05 P12 | 22 min | 3 tasks | 6 files |
| Phase 05 P13 | 6 min | 3 tasks | 4 files |
| Phase 05 P01 | 12 min | 3 tasks | 3 files |
| Phase 05 P02, P07, P09, P14 (wave 2) | see SUMMARYs | | |
| Phase 05 P08, P10, P15 (wave 3) | see SUMMARYs | | |
| Phase 05 P11 | see SUMMARY | 3 tasks | 5 files |
| Phase 05 P03 | see SUMMARY | 3 tasks | 3 files |
| Phase 05 P16 | 3 min | 3 tasks | 1 files |
| Phase 05 P17 | 25 min | 3 tasks | 7 files |
| Phase 06 P01 | 29 min | 3 tasks | 12 files |
| Phase 06 P04 | 16 min | 3 tasks | 5 files |
| Phase 06 P05 | 14 min | 3 tasks | 5 files |
| Phase 06 P06 | 11 min | 3 tasks | 5 files |
| Phase 06 P07 | 9 min | 3 tasks | 4 files |
| Phase 06 P02 | 14 min | 3 tasks | 2 files |
| Phase 06 P08 | 19 min | 3 tasks | 2 files |
| Phase 06 P09 | 14 min | 3 tasks | 3 files |
| Phase 06 P03 | 9 min | 3 tasks | 2 files |
| Phase 06 P10 | 20 min | 3 tasks | 2 files |
| Phase 06 P11 | 26 min | 3 tasks | 3 files |
| Phase 06 P12 | 12 min | 3 tasks | 2 files |
| Phase 06 P13 | 14 min | 3 tasks | 2 files |
| Phase 06 P14 | 22 min | 3 tasks | 4 files |
| Phase 06 P15 | 17 min | 3 tasks | 6 files |
| Phase 06 P17 | 25 min | 3 tasks | 5 files |
| Phase 06 P16 | 5h 22m wall (~35 min work) | 3 tasks | 1 files |
| Phase 06 P19 | 30 min | 3 tasks | 5 files |
| Phase 06 P18 | 44 min | 3 tasks | 2 files |
| Phase 06 P20 | 14 min | 3 tasks | 10 files |
| Phase 06 P21 | 8h 55m wall (about 25 min executor work) | 3 tasks | 1 files |
| Phase 06 P22 | 42 min | 3 tasks | 5 files |
| Phase 11 P01 | 4 min | 1 tasks | 1 files |
| Phase 11 P02 | 4h 33m (incl. interruption) | 3 tasks | 9 files |
| Phase 11 P03 | 13 min | 3 tasks | 14 files |
| Phase 11 P06 | 10 min | 2 tasks | 3 files |
| Phase 11 P04 | 14 min | 3 tasks | 9 files |
| Phase 11-knowledge-base-corpus-kg P08 | 17 min | 2 tasks | 1 files |
| Phase 11 P11-05 | 13 min | 3 tasks | 10 files |
| Phase 11 P11-07 | 22 min | 3 tasks | 2 files |
| Phase 11 P11-10 | 15 min | 3 tasks | 10 files |
| Phase 11 P11-12 | 11 min | 3 tasks | 7 files |
| Phase 11 P09 | 12 min | 3 tasks | 32 files |
| Phase 11-knowledge-base-corpus-kg P11 | 23 min | 3 tasks | 6 files |
| Phase 11 P11-13 | 13 min | 3 tasks | 7 files |
| Phase 11 P11-18 | 16min | 3 tasks | 5 files |
| Phase 11 P19 | 12min | 3 tasks | 8 files |
| Phase 11 P11-14 | 15min | 2 tasks | 7 files |
| Phase 11-knowledge-base-corpus-kg P21 | 9min | 3 tasks | 5 files |
| Phase 11-knowledge-base-corpus-kg P27 | 8min | 2 tasks | 3 files |
| Phase 11-knowledge-base-corpus-kg P28 | T1-2 2026-10-19; T3 session 2026-10-20 | 3 tasks | 9 files |
| Phase 11-knowledge-base-corpus-kg P15 | 10min | 2 tasks | 16 files |
| Phase 11-knowledge-base-corpus-kg P11-16 | 12min | 3 tasks | 3 files |
| Phase 11 P11-17 | 31 min | 3 tasks | 7 files |
| Phase 11-knowledge-base-corpus-kg P20 | 15min | 3 tasks | 6 files |
| Phase 11 P11-22 | 17min | 3 tasks | 4 files |
| Phase 11 P11-23 | 30min | 3 tasks | 5 files |
| Phase 11 P11-24 | 28min | 3 tasks | 3 files |
| Phase 11 P11-25 | 23min | 3 tasks | 2 files |
| Phase 11-knowledge-base-corpus-kg P11-26 | 1h 16m | 3 tasks | 10 files |
| Phase 12 P01 | 28 min | 3 tasks | 17 files |
| Phase 12 P09 | 5 min | 2 tasks | 8 files |
| Phase 12 P04 | 2 min | 3 tasks | 2 files |
| Phase 12-graphrag-retrieval P02 | 2 min | 2 tasks | 2 files |
| Phase 12 P05 | 24min | 3 tasks | 19 files |
| Phase 12-graphrag-retrieval P03 | 22min | 3 tasks | 11 files |
| Phase 12-graphrag-retrieval P06 | 7min | 3 tasks | 9 files |
| Phase 12-graphrag-retrieval P07 | 27min | 3 tasks | 11 files |
| Phase 12-graphrag-retrieval P08 | 23min | 2 tasks | 11 files |
| Phase 07 P03 | 10 min | 3 tasks | 8 files |
| Phase 07 P04 | 15 min | 3 tasks | 2 files |
| Phase 07 P05 | 20 min | 2 tasks | 7 files |
| Phase 07 P06 | 15 min | 3 tasks | 2 files |
| Phase 07 P07 | 11 min | 3 tasks | 2 files |
| Phase 07 P16 | 28 min | 3 tasks | 5 files |
| Phase 07 P19 | 30 min | 3 tasks | 8 files |
| Phase 07 P08 | 19 min | 3 tasks | 5 files |
| Phase 07 P09 | 23 min | 3 tasks | 4 files |
| Phase 07 P10 | 15 min | 3 tasks | 4 files |
| Phase 07 P11 | 5 min | 2 tasks | 4 files |
| Phase 07 P12 | 2 min | 2 tasks | 3 files |
| Phase 07 P13 | 28 min | 3 tasks | 5 files |
| Phase 07 P14 | 17 min | 3 tasks | 2 files |
| Phase 07 P01 | 2h 16m | 3 tasks | 0 files |
| Phase 07 P15 | 25 min | 3 tasks | 5 files |
| Phase 07 P02 | 24 min | 3 tasks | 3 files |
| Phase 07 P17 | 45min | 3 tasks | 5 files |
| Phase 07 P18 | 28 min | 3 tasks | 6 files |
| Phase 07 P20 | 25 min | 2 tasks | 6 files |
| Phase 07 P21 | 95min | 3 tasks | 2 files |
| Phase 07 P24 | 15 min | 2 tasks | 2 files |
| Phase 07 P25 | 17 min | 2 tasks | 4 files |
| Phase 07 P26 | 63 min | 2 tasks | 3 files |
| Phase 07 P30 | 38 min | 2 tasks | 6 files |
| Phase 07 P27 | 29 min | 2 tasks | 6 files |
| Phase 07 P28 | wall 7h42m | 3 tasks | 4 files |
| Phase 07 P29 | 75 min | 3 tasks | 5 files |
| Phase 07 P31 | 35 min | 3 tasks | 2 files |
| Phase 07 P32 | 26 min | 4 tasks | 2 files |
| Phase 07 P23 | 22 min | 3 tasks | 9 files |
| Phase 08 P04 | 20 min | 3 tasks | 3 files |
| Phase 08 P06 | 40 min | 2 tasks | 5 files |
| Phase 08 P11 | 16 min | 3 tasks | 4 files |
| Phase 08 P12 | 45 min | 3 tasks | 4 files |
| Phase 08 P09 | 21 min | 2 tasks | 6 files |
| Phase 08 P05 | 15 min | 3 tasks | 6 files |
| Phase 08 P07 | 9 min | 3 tasks | 2 files |
| Phase 08 P10 | 10 min | 2 tasks | 3 files |
| Phase 08 P01 | 12 min | 3 tasks | 3 files |
| Phase 08 P08 | 35min | 3 tasks | 3 files |
| Phase 08 P13 | 30 min | 3 tasks | 2 files |
| Phase 08 P14 | 18 min | 3 tasks | 2 files |
| Phase 08 P02 | 25 min | 3 tasks | 3 files |
| Phase 08 P15 | 25 min | 3 tasks | 2 files |
| Phase 08 P16 | 38 min | 3 tasks | 2 files |
| Phase 08 P03 | 3h 15m | 3 tasks | 1 files |
| Phase 08 P17 | 14 min | 2 tasks | 4 files |
| Phase 08 P18 | 30 min | 3 tasks | 7 files |
| Phase 09 P01 | 26min | 3 tasks | 6 files |
| Phase 09 P10 | 25 min | 2 tasks | 2 files |
| Phase 09 P12 | 17 min | 3 tasks | 10 files |
| Phase 09 P13 | 17 min | 2 tasks | 4 files |
| Phase 09 P14 | 25 min | 2 tasks | 3 files |
| Phase 09 P04 | 17 min | 2 tasks | 2 files |
| Phase 09 P05 | 9 min | 2 tasks | 1 files |
| Phase 09 P06 | 24 min | 3 tasks | 7 files |
| Phase 09 P15 | 29 min | 2 tasks | 6 files |
| Phase 09 P07 | 14 min | 2 tasks | 2 files |
| Phase 09 P11 | 25 min | 3 tasks | 3 files |
| Phase 09 P16 | 26 min | 3 tasks | 4 files |
| Phase 09 P08 | 26 min | 3 tasks | 6 files |
| Phase 09 P17 | 28min | 3 tasks | 3 files |
| Phase 09 P18 | 31 min | 3 tasks | 4 files |
| Phase 09 P09 | 8 min | 2 tasks | 3 files |
| Phase 09 P19 | 39 min | 3 tasks | 2 files |
| Phase 09 P02 | 59 min | 3 tasks | 7 files |
| Phase 09 P20 | 37 min | 3 tasks | 3 files |
| Phase 09 P21 | 30 min | 2 tasks | 3 files |
| Phase 09 P22 | 52 min | 3 tasks | 3 files |
| Phase 09 P27 | 30 min | 2 tasks | 3 files |
| Phase 09 P23 | 70min | 3 tasks | 1 files |
| Phase 09 P24 | 10h50m | 3 tasks | 0 files |
| Phase 09 P25 | 5h00m | 3 tasks | 0 files |
| Phase 09 P03 | 25m | 3 tasks | 0 files |
| Phase 09 P26 | 15 min | 2 tasks | 0 files |
| Phase 09 P28 | 43 min | 2 tasks | 3 files |
| Phase 10 P04 | 27 min | 3 tasks | 4 files |
| Phase 10 P05 | 25 min | 2 tasks | 5 files |
| Phase 10 P06 | 25 min | 2 tasks | 3 files |
| Phase 10 P07 | 6 min | 3 tasks | 7 files |
| Phase 10 P08 | 3 min | 2 tasks | 4 files |
| Phase 10 P09 | 25 min | 3 tasks | 6 files |
| Phase 10 P10-10 | 12 min | 2 tasks | 5 files |
| Phase 10 P11 | 20 min | 2 tasks | 2 files |
| Phase 10 P12 | 9 min | 2 tasks | 9 files |
| Phase 10 P13 | 4 min | 2 tasks | 2 files |
| Phase 10 P14 | 14 min | 2 tasks | 5 files |
| Phase 10 P15 | 6 min | 3 tasks | 6 files |
| Phase 10 P16 | 9 min | 2 tasks | 3 files |
| Phase 10 P17 | 8 min | 3 tasks | 6 files |
| Phase 10 P18 | 7 min | 3 tasks | 10 files |
| Phase 10 P19 | 3 min | 3 tasks | 9 files |
| Phase 10 P20 | 10 min | 2 tasks | 5 files |
| Phase 10 P21 | 10 min | 3 tasks | 8 files |
| Phase 10 P22 | 10 min | 2 tasks | 4 files |
| Phase 10 P23 | 7 min | 2 tasks | 4 files |
| Phase 10 P24 | 5 min | 2 tasks | 9 files |
| Phase 10 P01 | 32 min | 3 tasks | 4 files |
| Phase 10 P25 | 7 min | 3 tasks | 8 files |
| Phase 10 P26 | 30 min | 2 tasks | 4 files |
| Phase 10 P02 | 4min | 3 tasks | 10 files |
| Phase 10 P27 | 6 min | 2 tasks | 9 files |
| Phase 10 P28 | 14 min | 2 tasks | 4 files |
| Phase 10 P29 | 14 min | 2 tasks | 7 files |
| Phase 10 P31 | 35min | 3 tasks | 1 files |
| Phase 10 P32 | 25 min | 2 tasks | 5 files |
| Phase 10 P30 | 20 min | 3 tasks | 5 files |
| Phase 10 P03 | ~50 min | 3 tasks | 28 files |
| Phase 10 P33 | 25 min | 3 tasks | 6 files |
| Phase 10 P34 | 9 min | 3 tasks | 8 files |
| Phase 10 P35 | 4 min | 2 tasks | 3 files |
| Phase 10 P36 | 6 min | 2 tasks | 2 files |
| Phase 10 P37 | 8h wall-clock (checkpoint waits) | 3 tasks | 2 files |
| Phase 10 P38 | 5min | 2 tasks | 7 files |
| Phase 10 P39 | 35 min | 3 tasks | 8 files |
| Phase 13 P13-01 | 3min | 3 tasks | 9 files |
| Phase 13-grounded-generation-safety-engine P02 | 26min | 3 tasks | 27 files |
| Phase 13-grounded-generation-safety-engine P03 | 16min | 3 tasks | 19 files |
| Phase 13-grounded-generation-safety-engine P04 | 11 min | 3 tasks | 13 files |
| Phase 13-grounded-generation-safety-engine P05 | 13min | 2 tasks | 8 files |
| Phase 13-grounded-generation-safety-engine P06 | 19min | 2 tasks | 11 files |
| Phase 13-grounded-generation-safety-engine P07 | 15min | 3 tasks | 7 files |
| Phase 13-grounded-generation-safety-engine P08 | 34min | 3 tasks | 13 files |
| Phase 13-grounded-generation-safety-engine P09 | ~2h wall (≈25 min live GPU) | 2 tasks | 3 files |
| Phase 13-grounded-generation-safety-engine P10 | ~1h wall (≈20 min live GPU: suite x2, 2 smokes, E2E) | 3 tasks | 21 files |
| Phase 16 P03 | 30 min | 2 tasks | 3 files |
| Phase 16 P04 | 12 min | 2 tasks | 4 files |
| Phase 16 P05 | 18 min | 2 tasks | 2 files |
| Phase 16 P06 | 12 min | 2 tasks | 2 files |
| Phase 16 P07 | 29 min | 2 tasks | 6 files |
| Phase 16 P08 | 22 min | 2 tasks | 3 files |
| Phase 16 P09 | 28 min | 2 tasks | 2 files |
| Phase 16 P10 | 12 min | 2 tasks | 2 files |
| Phase 16 P11 | 29 min | 3 tasks | 3 files |
| Phase 16 P12 | 17 min | 3 tasks | 2 files |
| Phase 16 P13 | 37 min | 3 tasks | 2 files |
| Phase 16 P14 | 12 min | 3 tasks | 8 files |
| Phase 16 P15 | 27 min | 2 tasks | 3 files |
| Phase 16 P16 | 10 min | 3 tasks | 7 files |
| Phase 16 P17 | 48 min | 3 tasks | 2 files |
| Phase 16 P18 | 14 min | 3 tasks | 4 files |
| Phase 16 P19 | 12 min | 2 tasks | 2 files |
| Phase 16 P20 | 54 min | 2 tasks | 2 files |
| Phase 16 P21 | 57 min | 3 tasks | 2 files |
| Phase 16 P22 | 90 min | 3 tasks | 2 files |
| Phase 16 P23 | 55 min | 2 tasks | 2 files |
| Phase 16 P24 | 62 min | 3 tasks | 3 files |
| Phase 16 P25 | 11 min | 2 tasks | 5 files |
| Phase 16 P26 | 35min | 3 tasks | 1 files |
| Phase 16 P27 | 25min | 3 tasks | 1 files |
| Phase 16 P01 | 17 min | 3 tasks | 1 files |
| Phase 16 P28 | 30min | 3 tasks | 1 files |
| Phase 16 P02 | 17 min | 3 tasks | 2 files |
| Phase 16 P29 | 66 min | 3 tasks | 33 files |
| Phase 16 P30 | 25 min | 2 tasks | 6 files |
| Phase 16 P35 | 100 min | 3 tasks | 4 files |
| Phase 16 P37 | 25 min | 2 tasks | 4 files |
| Phase 16 P31 | 15 min | 2 tasks | 5 files |
| Phase 16 P36 | 100min | 2 tasks | 2 files |
| Phase 16 P32 | 7min | 3 tasks | 10 files |
| Phase 16 P33 | 25min | 3 tasks | 1 files |
| Phase 16 P34 | 15min | 3 tasks | 14 files |
| Phase 16 P38 | 25min | 2 tasks | 4 files |
| Phase 16 P39 | 106 min | 3 tasks | 4 files |
| Phase 11-knowledge-base-corpus-kg P29 | 2 sessions 2026-10-20 | 3 tasks | 38 files |
| Phase 11-knowledge-base-corpus-kg P30 | 2 sessions 2026-10-20 | 3 tasks | 6 files |
| Phase 11-knowledge-base-corpus-kg P31 | 28min | 3 tasks | 7 files |
| Phase 11-knowledge-base-corpus-kg P32 | ~50min wall | 3 tasks | 6 files |
| Phase 12-graphrag-retrieval P11 | 47min | 2 tasks | 6 files |
| Phase 15-ai-insight-follow-up-q-a-pdf-report-ui P01 | 59 min | 6 tasks | 45 files |
| Phase 15-ai-insight-follow-up-q-a-pdf-report-ui P02 | 49min | 4 tasks | 15 files |
| Phase 15-ai-insight-follow-up-q-a-pdf-report-ui P03 | 79min | 8 tasks | 84 files |
| Phase 17 P05 | 1h 50m (Tasks 2-3) | 3 tasks | 6 files |
| Phase 17 P06 | 10 min | 2 tasks | 4 files |
| Phase 17 P07 | 10 min | 3 tasks | 6 files |
| Phase 17 P15 | 7 min | 3 tasks | 7 files |
| Phase 17 P24 | 7 min | 2 tasks | 3 files |
| Phase 17 P26 | 7 min | 2 tasks | 9 files |
| Phase 17 P27 | 8 min | 3 tasks | 4 files |
| Phase 17 P35 | 20 min | 3 tasks | 4 files |
| Phase 18 P04 | 24 min (15 + 9, tracer stop) | 2 tasks | 2 files |
| Phase 18 P05 | 28 min (incl. tracer stop) | 2 tasks | 2 files |
| Phase 18 P06 | 14 min | 2 tasks | 6 files |
| Phase 18 P07 | 3 min | 2 tasks | 7 files |
| Phase 18 P10 | 17 min | 3 tasks | 6 files |
| Phase 18 P11 | 31 min | 2 tasks | 8 files |
| Phase 18 P12 | 10 min | 2 tasks | 5 files |
| Phase 18 P08 | 8 min (2 + 6, tracer stop) | 2 tasks | 2 files |
| Phase 18 P09 | 15 min | 2 tasks | 2 files |
| Phase 18 P13 | 14 min | 2 tasks | 3 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions; the canonical cross-area register is
`.planning/research/SUMMARY.md` (R-01..R-52).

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
- [Phase 05]: 05-04: experiments suite isolation lives in Phase-5-owned experiments/conftest.py + experiments/pytest.ini; Phase 4's experiments/tests/conftest.py is never touched
- [Phase 05]: 05-04: runtime-state hygiene cases in test_repo_hygiene_runtime_state.py plus a top-of-file .gitignore /data/eval_locks/ block (Phase 4 files untouched)
- [Phase 05]: 05-04: feature_store._FileLock subclasses runtime.filelock.FileLock and keeps both legacy FeatureCacheBusyError messages via FileLock.uses_flock()
- [Phase 05]: 05-05: make_split pin sha256 7642a149...0534 recorded under numpy 2.5.2 before any tasks edit — Pin-first rule D-14; guards Generator-stream drift across the CV refactor
- [Phase 05]: 05-05: patient_key is the only patient identifier emitted by wsi_ai.tasks (pat_ + 16 hex of sha256 task_id|patient_id, UTF-8, no normalisation) — D-07 / R-27 privacy; raw ids removed from warnings and errors
- [Phase 05]: 05-05: public_task_dict strips path-like values (dataset_manifest and *_manifest/_path/_dir/_file/_csv in extra) to basenames — D-09; checkpoints and reports must not carry filesystem paths
- [Phase 05]: 05-06: legacy checkpoint encoder is kept as a mirror of encoders[0] (validate() enforces equality); new consumers read contract.encoders
- [Phase 05]: 05-06: contract 1.0 files must not contain encoders/calibration; to_dict drops the 1.1-only keys for 1.0; build_model is a lazy module:Class allow-list
- [Phase 05]: 05-12: calibration_summary adds n/reason keys; apply_temperature returns an empty array on n=0; classification_metrics reports brier/nll as None with reason on non-finite probs (superseded 2026-10-11 by WR-04 fix: non-finite probabilities now raise ValueError)
- [Phase 05]: 05-13: cluster resampling is replicate-major on one default_rng(seed) stream (strata sorted by str(key)); malformed input raises ValueError, only statistically undefined cases return None + reason
- [Phase 05]: 05-13: corrected_cv_mean_ci reports mean with ci None + reason for J < 2 or zero variance instead of a zero-width interval; wilson_interval snaps exact boundaries 0.0 / 1.0
- [Phase 05]: 05-01: SF-1 site greedy scores total squared deviation over all folds; tolerances inclusive (violation only when > tol + 1e-12); CVFold.train is disjoint from inner_val
- [Phase 05]: 05-01: raw-patient-id scan sits in cv_split_canonical_bytes (covers write and consumer freeze/verify); fold-column reader checks patient-spans-folds before site-spans-folds

- [Phase 05]: 2026-10-11 CR-01 fix: class weights are applied per bag (`trainer.bag_loss`, w_y·CE); val loss is the weighted mean. The Phase 3 pinned history equalled class_weighting=none, i.e. Phase 3 never applied weights; it now pins "none" and a second pin covers the weighted default
- [Phase 05]: 2026-10-11 CR-02/WR-02 fix: `run_training` refuses eval_sets["train"|"val"] that differ from train_ids/val_ids, train∩val, and eval sets that partially overlap train/val (exact copies such as Phase 7 inner_val allowed)
- [Phase 05]: 05-16: RUN-01 reached I+S+R (REAL-VERIFIED) with qwen2.5:7b-instruct-q4_K_M; both scenarios completed_cuda on cuda:0 and the model was unloaded — Live check passed; evidence committed at experiments/benchmarks/gpu_lease_live.json
- [Phase 05]: 05-17: Phase 5 ADRs take numbers ADR-32..34 (highest existing was ADR-31; ADR-25 stays reserved for Phase 14) — SF-8: numbers are taken at landing
- [Phase 05]: 05-17: RUN-01 recorded at I,S,R (REAL-VERIFIED) from the committed gpu_lease_live.json; all other Phase 5 requirements at I,S (EVL-03 at I), nothing rounded up — Honesty prohibition; level derived from committed evidence
- [Phase 06]: 06-01: privacy.py pattern names are a stability contract (Phase 13 hashes it); changes must be additive — Consumed by Phases 7, 10, 13, 14, 15, 16
- [Phase 06]: 06-01: barcode beats UUID in public_display_name; GET routes are enumerated from app.openapi() (16 paths), never app.routes — RESEARCH C3: routers under /api are not flattened in app.routes
- [Phase 06]: 06-01: DATA-06 stays Partial at Phase 6 exit; Phase 10 About-data and Phase 15 PDF complete it — Amended DATA-06 wording (R-28/R-39)
- [Phase 06]: 06-04: synthetic GDC traps keyed by gdc_file_id with expected['by_trap'] outcomes; unknown annotation category is a run-level E_UNKNOWN_ANNOTATION_CATEGORY, not a D-10 file code — later plans cite trap names instead of recomputing outcomes; a stable single source of truth in the generator
- [Phase 06]: 06-04: fake GDC /data answers non-bytes=N-/a-b Range headers as a plain 200; dx_tie keeps the smaller file_name with the larger file id — mirrors GDC ignoring unsupported ranges; prevents a smallest-id implementation passing by accident
- [Phase 06]: 06-05: committed JSON cites git-ignored artifacts only via artifact_ref {artifact, sha256}; registry shapes follow their documented schemas (pat_ registry-legality tested by injection); scanner gap spikelib vs wsi_ai.privacy recorded as a tested table for the 06-20 ADR — R-43 / XR-09: one module, two named profiles; a writer never weakens its check
- [Phase 06]: 06-06: GdcClient accepts only https base URLs (http on loopback only), never HEAD, follow_redirects=False; stream_range returns the raw response and leaves 416/resume handling to the downloader — T-06-09/T-06-11 mitigations; downloader (06-02) owns resume semantics
- [Phase 06]: 06-06: institution representative = exact alias-target string if present else smallest raw name; OICR/Ottawa campus not merged by the acronym rule (39/28 counts preserved); merge decision deferred to the user at 06-16 — RESEARCH C9 and Verified DR46 expectations
- [Phase 06]: 06-07: FILE_NAME_PATTERN kept exactly as locked in D-13a; '201-character name' read as a 201-character stem (rejected), 200-character stem accepted — Orchestrator ruling; pattern is locked in 06-CONTEXT D-13a
- [Phase 06]: 06-07: annotation rule strings use the longest matching set name so exclusions_v1 detail is PYTHONHASHSEED-independent; annotation table pre-seeded for 06-16 sign-off — Byte-identical outputs (D-33); eligibility sign-off remains with the user (D-11)
- [Phase 06]: 06-02: download_one retry budget is per call (max_retries transient failures, then E_NETWORK), not reset by progress; a rerun resumes from the part — Bounded in-call loop; large slides on a flaky link finish across runs
- [Phase 06]: 06-02: drift (Content-Range total or Content-MD5 differs) fails E_METADATA_DRIFT with no X_QC reason code and deletes the stale part; only 404/410 and md5 failure carry X_QC_UNAVAILABLE / X_QC_MD5 — Drift is an integrity error, not a per-file QC reason; 06-17/06-18 decide how it is surfaced
- [Phase 06]: 06-02: run_downloads limit counts only unverified tasks; verified tasks pass through as cheap verified_skip outcomes; every identity and path is guarded up front — CLI sees verified files; one unsafe task aborts before any fetch
- [Phase 06]: 06-08: mimic morphologies (8490/3, 8310/3) are X_METASTASIS_MIMIC only for LUAD, X_MORPH in a LUSC case; exclusions detail is ';'-joined failing codes with X_ANNOT followed by the annotation rules that fired — Mimic is a LUAD pattern per D-09; the detail format is the contract 06-09/06-10 serialise; X_EXTRA_SLIDE only applies to files with no other failing rule (06-04 fixture semantics)
- [Phase 06]: 06-08: build_frame raises E_METADATA_INCONSISTENT on repeated file/case ids or a case-less annotation and E_UNKNOWN_ANNOTATION_CATEGORY before any row; md5 (32 hex) and integer size are required, else X_META_INCOMPLETE — One exclusion row per file needs unique ids; unknown annotation categories are never decided silently (D-11); the downloader needs md5 and size
- [Phase 06]: 06-09: tiff_header walk uses four budgeted reads (prefix, IFD count, entries, description); budget is checked before each read is issued — Caps of 4 reads / 64 KiB hold with room to spare; merging count and entries was not needed
- [Phase 06]: 06-09: header_record takes mpp_40x/mpp_20x as required keyword arguments; ScanScope ID kept only if it matches a scanner-id pattern — Callers cannot classify with ranges other than their SelectionConfig; free-text description fields must not leak into committed records (C6)
- [Phase 06]: 06-03: QC sidecar vouches for a row only when gdc_file_id, md5 and integer size all match; rehash=True replaces the sidecar check; tissue_fraction/est_tissue_patches/grid_candidates stay None when the Phase 4 tolerance or cap error aborts the estimate — Sidecar is the md5_verified source (D-41); the estimate is atomic so no partial numbers exist to record
- [Phase 06]: 06-03: QC tests build their own textured/white Aperio TIFF (write_aperio_tiff); aperio_fixtures.make_aperio_tiff noise reads as background (tissue_fraction 0.066, 0 patches) — Synthetic noise averages to gray in the thumbnail; 06-09's fixture file is outside this plan so it was not edited
- [Phase 06]: 06-10: SelectionResult carries an extra trailing field eligible so D-26 can prove every frame file is eligible xor excluded with exactly one exclusion row — The plan's field list cannot distinguish a silently dropped file from an eligible one
- [Phase 06]: 06-10: D-22 initial spread greedy-fills 20x units first; reserve rows inherit the site's split/fold with origin draw; explicit 40x_only records balance_feasible null — Keeps 20x representation, lets D-47 replacements stay in the same partition, and does not evaluate balance when it was not requested
- [Phase 06]: 06-11: render_outputs returns RenderedOutputs (dict subclass remembering its RenderContext); write_outputs/verify_outputs take optional ctx= so the synthetic/canonical-layout guard cannot be skipped; RenderContext.freeze is FrozenMetadata — The synthetic marker lives in gdc_status.json, not in freeze_v1.json; the guard must run inside write_outputs for every CLI (06-13, 06-14, 06-17, 06-19)
- [Phase 06]: 06-11: summary_v1.json parameters has exactly config/requested_policy/applied_policy/input_sha256; freeze_v1.json must be byte-canonical (input_sha256 uses its canonical sha); read_headers_v1 returns {gdc_file_id: record} and raises E_HEADERS_MISSING; headers_v1_bytes drops probed_at; PyYAML imported lazily so cohort_io stays in the stdlib-only import test — Contract read by 06-13 verify, 06-15 qc failures, 06-18 checkpoint and 06-19 QcConfig; D-31 dataset key set kept exact (release date only in label_source and freeze_v1.json)
- [Phase 06]: 06-11: verify_outputs never opens a checksum entry outside the cohort root, repo or YAML/sums directories (reports 'entry outside the cohort layout'); forced re-freeze deletes the old freeze_v1.json first — T-06-30 hardening: a doctored SHA256SUMS.v1 cannot make verify hash arbitrary files and a half-rewritten snapshot never loads
- [Phase 06]: 06-12: contact-sheet pages/tiles are 1-based; manual_review.csv is created with an exclusive open and never written by tools; unreviewed() iterates selected slides so a missing or stale index never lowers the count; dev partition = split != test; class-exclusive warnings from the all partition — Blinded review (D-44), human-owned file (D-46), honest finalize count (D-48), consistent with selection.py partitions (D-45)
- [Phase 06]: 06-13: build_selection freeze runs the synthetic/canonical-layout guard before the release check; relative path flags are rejected after parsing (PathConfigError, JSON on stderr) rather than by an argparse type; draw --dry-run prints balance, 40x_only and auto as top-level keys — A synthetic payload aimed at the canonical data dir reports E_SYNTHETIC_GUARD even without --accept-release; keeps the one-JSON-object stderr contract for every non-zero exit; dry-run is the read-only input of the D-19 Q-B checkpoint
- [Phase 06]: 06-13: verify reads only parameters.config of summary_v1.json and maps an unreadable summary to E_NOT_REPRODUCIBLE (exit 3); qc_failures_bytes stays None until 06-15 adds --qc-failures; cohort_io needed no change (frame_csv_bytes existed from 06-11) — Contract of 06-11 parameters schema; 06-15 owns the qc-failures intake
- [Phase 06]: 06-14: finalize exits 0 with error records in a complete log; run exits 1 while error records remain; only missing rows refuse (exit 2 E_HEADERS_MISSING) — X_QC_HEADER rows are a legitimate canonical outcome; a nonzero finalize would break finalize-then-draw pipelines
- [Phase 06]: 06-14: header probe closes a 200 answer unread and rejects a 206 for another offset, both E_RANGE_UNSUPPORTED; retries are per Range read, separate from the 4-request budget — bounded load on the public GDC and RESEARCH Pitfall 7 (about 30% resets on tiny Range requests)
- [Phase 06]: 06-15: SelectionResult.replacements + invariants pair used reserve rows with reserve_replacement selection rows; totals waived for unreplaced failures — A used reserve patient is also selected, so overlap checks needed the pairing rule; two classes can run out of candidates together without any X_BALANCE_DROP row
- [Phase 06]: 06-15: qc_failures.csv is built only from append-only histories (merge_failures has no selection argument); draw --qc-failures accepts only qc/qc_failures.csv; verify treats it as an input iff the summary records its digest — Failure rows must be monotonic so a replaced patient is never reinstated and verify stays reproducible
- [Phase 06]: 06-17: download_status finds the latest run via a CLI-written run_start event (additive in EVENTS); fetch --dry-run uses a null log and writes nothing; prune is move-only with quarantine.json and validates all moves before performing any — The 06-02 log has no run marker; the must_haves require a dry run that writes nothing; a prune refusal must move nothing. Real data/raw holds two Phase 4 spike slides that a real prune --apply would quarantine; run the dry run first at 06-21
- [Phase 06]: 06-16: GDC DR46 (tag 8.5.0) frozen with no drift; 792-row frame (425 LUAD / 367 LUSC), 39 institutions / 28 dual-class; user signed off 10-exclude/7-keep annotation rules and merges with OICR/Ottawa kept separate — User replied 'Approve, accept current (Recommended)' then 'approve'; counts equal RESEARCH expectations; no code change
- [Phase 06]: 06-19: qc_failures.csv is rewritten on every qc_slides run from merge_failures over the whole qc_records.jsonl history; finalize treats a reported failure as not QC-passed and counts unreviewed over every selected slide against the on-disk index — A replaced patient's failure must survive its leaving the selection (T-06-62) and complete must never be rounded up (T-06-53); slides not on disk are pending, never X_QC_MD5 replacement triggers
- [Phase 06]: 06-19: slides_qc.csv applies the manual review (manual fail shows as X_QC_MANUAL) while qc_records.jsonl stays raw and append-only; run/finalize exit 1 print status on stdout only — merge_failures reads the raw automatic history before apply_manual_review; stderr JSON is reserved for refused input and integrity errors
- [Phase 06]: 06-18: user chose Q-A 150 patients (75+75, cap 3, test 15+15), Q-B --mag-policy auto (resolved to balance), Q-G no, pilot download approved; real v1 cohort coh_992be6e06681e0e7 drawn and verified — User reply 'default' at the blocking-human checkpoint (D-19, D-30); only YAML and SHA256SUMS.v1 committed (D-57)
- [Phase 06]: 06-20: ADR-35 records the Phase 6 decisions (ADR-25 stays reserved for Phase 14); the acknowledgement is pinned to the tcga_nsclc constants by test_datasets_docs.py and every Phase 6 doc is scanned identifier-free — DATA-06 docs part at I,S; the requirement stays Partial until Phase 10 About-data and Phase 15 PDF; runbook ETA 24-66 h single-stream for 122.24 GB with the 2-4 stream scaling (A1) still unmeasured until the 06-21 pilot
- [Phase 06]: 06-22: a review reply is accepted only from the files (unreviewed over the selected ids == 0); the one manual fail was replaced from the reserve (cohort coh_992be6e06681e0e7 to coh_753356f030c51ef1), QC finalized complete, verify and loader pass; DATA-01..05 Complete at evidenced levels, DATA-06 Partial; manual_review.csv detail text is labelled "AI visual QC" — Honest traceability, nothing rounded up
- [Phase 06]: UAT 2026-10-15: the user confirmed and adopted the manual QC review decisions (149 pass / 1 fail replaced / 150 pass); DATA-05 provenance recorded as "AI-assisted, user-confirmed" in REQUIREMENTS.md — later phases must not read it as a purely manual review
- [Phase 06]: 06-21: full cohort download accepted as complete only from the regenerated download_status.json (150/150 verified, 0 failed); QC passed 150/150 so the replacement loop converged at zero iterations and the YAML and SHA256SUMS.v1 stayed unchanged
- [Phase 11]: Q1=q1-fulltext: full_text_sha256 enters content_fingerprint (D-35 amendment, ADR 5 in 11-32)
- [Phase 11]: Q2=q2-evs: ncit_version = EVS-returned version at 11-30 curation; kg.py checks format only
- [Phase 11]: Q4=q4-unexpected: FetchError('unexpected_content'), exit 4, for bot/challenge pages
- [Phase 11]: KGS=kgs-no-padding: <80 quote-backed edges reported as shortfall, never padded; KG-02 stays Partial
- [Phase 11]: 11-02: canonical_json_bytes has no trailing newline (unlike Phase 6); files/JSONL use canonical_json_line
- [Phase 11]: 11-02: alias_keys raises on a language other than en/vi so the stripped VI key cannot be dropped silently
- [Phase 11]: 11-02: golden chunk ids pinned (chk_e608bb916ffa795d); invisible/bidi characters in source are written as \u escapes
- [Phase 11]: Knowledge CLIs: GpuBusyError -> code gpu_busy, exit 4 (11-01 Q3); FetchError unexpected_content (Q4); AGENTS.md documents per-family exit tables
- [Phase 11]: KnowledgeSettings passes DEFAULT_OLLAMA_HOST explicitly so from_env(mapping) never reads os.environ for the host
- [Phase 11]: _fsio.ensure_within refuses relative targets and any '..' below the root (stricter than cohort_io)
- [Phase 11]: 11-06: scan_dosage tries all dose patterns before the drug-list rule; DRUG_LEXICON has 45 names (nab-paclitaxel one hit); D-24 whitelist kept case-sensitive
- [Phase 11]: 11-04: SourceEntry.repo_file added as D-10 completion (first-party file path, non-null iff first-party)
- [Phase 11]: 11-04: D-12 completions — efetch needs pmcid; review.record must be reviews/<id>.md; pin.method equals acquisition; lock schema failures are lock_invalid; missing lock means no pins; V12 runs only when V1 is clean
- [Phase 11]: 11-04: citation templates require a strftime spec on {retrieved_at}; Registry.get returns None, snapshot_entry raises RegistryError(pin_missing) for unpinned sources
- [Phase 11]: 11-05: errors.run_cli merges payload_extra so validate failures print structured issues with exit 2
- [Phase 11]: 11-05: G4 flags only existing firstparty files; KG hook reports not_available without the kg module
- [Phase 11]: 11-07: full bge-m3 digest lives once as BGE_M3_567M_DIGEST; EMBEDDER_SPECS references the constant so the acceptance grep counts exactly 1
- [Phase 11]: 11-07: OllamaEmbedder.verify returns the pinned spec digest in EmbedderStatus; embed_documents requires prompt_eval_count as non-negative int only when batch_size == 1
- [Phase 11]: 11-07: non-allowlisted internal paths raise ConfigError invalid_value before any transport call; error messages are static strings without the host URL
- [Phase 11]: 11-07: spec_fingerprint golden literals pinned (bge-m3 d04b25a9, fake 69a6d525); golden-literal rule — edit only in the commit that deliberately changes spec fields
- [Phase 11]: 11-10: TOOL_VERSION fetch-1.0.0; staged names page.html/PMC<digits>.xml/terms.json; credential scrub in stage() choke point
- [Phase 11]: 11-12: SectionDecision.rule_index scoped to its own list (sections vs excluded_sections); kind disambiguates, RuleUsage tracks both sets
- [Phase 11]: 11-12: match depth = path length / prefix component count / components to first-occurrence end; all comparisons on clean_text, case-sensitive
- [Phase 11]: 11-12: NormalizationError sites use message == reason with machine-only detail (unknown_heading detail is the joined path)
- [Phase 11]: 11-12: term_overrides keys are clean_text names so bundle lookup compares cleaned forms on both sides
- [Phase 11]: 11-09: BYT registry URL stays the luatvietnam page with replace-on-acquisition note (no verified .gov.vn host exists); dictionary entry carries the 31 API-verified terms, not approx 50
- [Phase 11]: 11-09: all 22 live entries drafted proposed/pending_acquisition with zero approval fields until the student instructs (D-15)
- [Phase 11-knowledge-base-corpus-kg]: 11-11: whole pin read-modify-write runs under raw_root/.lock-pin with the registry reloaded inside (fixes lost update)
- [Phase 11-knowledge-base-corpus-kg]: 11-11: pin validates fully before touching the lock, so V12 refusals write nothing
- [Phase 11-knowledge-base-corpus-kg]: 11-11: only pin --file is CWD-relative; --original-file resolves at the repo root
- [Phase 11]: 11-13: group main selectors try alternatives in order so <main> wins over <body>
- [Phase 11]: 11-13: table rows join with '; ' because clean_text collapses newlines
- [Phase 11]: 11-13: JATS licence check fail-closed (missing/differing/extra-CC licence raises licence_mismatch)
- [Phase 11]: 11-13: FetchError not_jats converts to NormalizationError parse_error at the normaliser boundary
- [Phase 11]: 11-18: term/table standalone chunks never merge and never take overlap (rule 2 unconditional over rules 6-7)
- [Phase 11]: 11-18: chunk topic is first block topic, labels sorted union; spans trim boundary whitespace; token estimates via Fraction(str(factor))
- [Phase 11]: 11-19: KgIssue subclasses RegistryIssue (ref aliases source_id) so validate_kg_tree output renders through the sources validate hook with no sources.py edit
- [Phase 11]: 11-19: task-label gate allows only tcga_nsclc_luad_lusc (labels == registry labels) on production registries, plus synthetic_task on fixture registries; ncit_version format-checked only (q2-evs)
- [Phase 11]: 11-14: shared match_heading_rule in normalizers/model.py (cleaned exact equality, re.search patterns, first rule wins) for both style-less formats
- [Phase 11]: 11-14: repeated-line removal needs count>=2 on >=2 pages; hyphen-ending lines join spaceless when de-hyphenation does not apply; PDF generator encodes cp1252
- [Phase 11-knowledge-base-corpus-kg]: 11-21: content_fingerprint hashes raw strings as UTF-8 with no NFC normalisation; utf8 test pins determinism only
- [Phase 11-knowledge-base-corpus-kg]: 11-21: IndexManifest nested structures are dict[str, Any] under a forbid-extra top level; schema_version tags defaulted
- [Phase 11]: 11-27: fixed fetch _check_final_host to allow efetch/api service hosts (Rule 1 bug); 14 real sources pinned, verify exit 0; KB-02 stays open for 11-28
- [Phase 11]: 11-28: supervisor record signed 2026-10-20 under delegation ("Dr. Bui Cao Doanh delegated the 11-28 approval decisions to the student (HungPham-VNU) by email on 2026-10-19"); Q-C approve, Q-D defer (BYT stays pending_acquisition, EN-only v1), SA-1..SA-7 approve; verify 21/21 + validate exit 0
- [Phase 11]: 11-28: delegated second approval is not independent of the student's own 11-29 review (honesty note in-file); KB-02 marked complete per the shared-ID gate (KB-01 blocked by 11-29/11-32)
- [Phase 11]: 11-29: student reply recorded verbatim "aprrove all as HungPham-VNU" (typo in the original): all 21 pinned sources approved, approver HungPham-VNU; 21 sources active with second_approval from the signed supervisor rows (SA-1..SA-7 under the 2026-10-19 email delegation)
- [Phase 11]: 11-29: NORMALIZER_VERSION bumped norm-1.0.0 -> norm-1.1.0 with pins and goldens in the Task 1 commit (D-43 bump rule: anchor-heading promotion, HTML-comment skip, dry-run-empty report); KB-03 marked complete per the shared-ID gate (KB-01 blocked by 11-32)
- [Phase 11]: Pin-time loads tolerate missing pins (allow_missing_pins): the first pin of an active entry was unwritable
- [Phase 11]: A repo-method pin on a fixture source is valid V12 provenance; sources verify gains --allow-fixtures
- [Phase 11]: prepare_synthetic_knowledge pins in source_id order with fixed moments for byte-identical rebuilds; refuses production roots before any write
- [Phase 11-knowledge-base-corpus-kg]: 11-16: screening precedence — a section-excluded block that also hits layer-2 screening is recorded with the block reason, keeping dose/injection drops visible
- [Phase 11]: 11-17: sources check exits 0 with ok True whenever every source produced a state; unreachable is a reported finding, retraction/correction win over byte changes
- [Phase 11]: 11-17: sources diff normalises both sides in memory via normalize_raw_bytes; a licence-swapped JATS side uses an in-memory adjusted entry copy, extras still fail closed
- [Phase 11-knowledge-base-corpus-kg]: 11-20: compile_kg validates with allow_proposed=True, then skips proposed edges with kg_unreviewed_edges:<n>; retired edges compile evidence-free
- [Phase 11-knowledge-base-corpus-kg]: 11-20: kg_version is kg_ + sha256 over NFC canonical validated-model bytes; YAML formatting never changes it
- [Phase 11-knowledge-base-corpus-kg]: 11-20: synthetic registry template gains display_allowed:true (V7-consistent) so fixture evidence is quotable
- [Phase 11-knowledge-base-corpus-kg]: 11-20: find-quote human context goes to stderr, machine JSON to stdout; kg CLI shares one flag definition between standalone and umbrella parsers
- [Phase 11]: 11-22: coverage checks only sources holding >= 1 chunk; zero-chunk sources belong to the registry audit (warning for vanished fixture sources)
- [Phase 11]: 11-22: re-embed threshold dispatches on embedder.spec.provider (fake >= 1-1e-6, Ollama >= 0.999); vector-reuse skip via AuditInputs.reembed_skipped_reason
- [Phase 11]: 11-22: corpus report embeds audits as given, Decimal HALF_EVEN shares, synthetic render refused under docs/corpus/
- [Phase 11]: 11-23: default kg_path follows the build registry knowledge_dir so overrides resolve their own KG
- [Phase 11]: 11-23: verifying manifest pins 4 staged files; corpus_report.json joins the completed manifest after audits
- [Phase 11]: 11-23: publish is os.rename under the held lock after an existence check; os.replace never publishes
- [Phase 11]: 11-24: revoked_sources holds snapshot rows whose live entry is missing or has status revoked (both unusable at hydration)
- [Phase 11]: 11-24: Ollama matrix rows pair the manifest fake spec with a MockTransport so the spec half passes and the live verify half is isolated
- [Phase 11]: 11-24: schema_unsupported matrix row mutates payload_schema_version; index_format_version Literal would fail manifest parsing at check 2
- [Phase 11]: 11-25: Ollama builds arbitrate the GPU via gpu_session(device=cpu, purpose=kb_index_build, wait 60s) with unload-first embedding and CPU audit options
- [Phase 11]: 11-25: vector reuse scans every idx_ dir newest-first, verifies vectors-sha plus chunk-list-sha, copies vectors with vectors_reused_from and 0 embed calls, copies the source re-embed with skipped_reason unless reembed=True
- [Phase 11]: 11-25: SIGKILL at any publish stage or mid-embed leaves only tmp/lock with rebuild to the same idx_; read-only offline rebuild reproduces the reference idx_ (SC-3/XR-13 synthetic)
- [Phase 11-knowledge-base-corpus-kg]: 11-26: malformed active.json fails prune closed so the active index is never pruned blind (T-11-78)
- [Phase 11-knowledge-base-corpus-kg]: 11-26: lock reaping probes existing files only with non-blocking flock; non-POSIX reads locks as held
- [Phase 11-knowledge-base-corpus-kg]: 11-26: index search forwards argv to wsi_ai.retrieval.cli, exits 2 retrieval_unavailable when absent
- [Phase 11-knowledge-base-corpus-kg]: 11-26: NORMALIZER_VERSION pins every normalizers/*.py; PAYLOAD_SCHEMA pins the schema projection (D-43)
- [Phase 12]: Placeholder index.py/retriever.py raise honest unavailable errors until 12-05/12-07 implement them
- [Phase 12]: Seam rule enforced for runtime imports; errors.py trio (D-08) and config.py pattern import are declared test-pinned exceptions
- [Phase 12]: 12-09 gold tooling ships models, loader, generated D-42 labels and the find-quote/resolve/validate/split/freeze/stats CLI at I,S on mini fixtures; RET-05 stays open (shared with 12-10 authoring); no gold content authored
- [Phase 12]: 12-04: Task 2 verify used importlib.metadata instead of the plan's qdrant_client.__version__ (the module exposes no __version__); versions 1.19.1/3.7 and API surface confirmed directly.
- [Phase 12]: 12-04: NumpyVectorStore accumulates cosine in float64 and shares _order_and_cut with Qdrant so parity holds within 1e-5 by construction.
- [Phase 12-graphrag-retrieval]: 12-02: token-span enumeration keyed through the imported alias_key instead of literal key regexes (marker variants cannot match literally without duplicating R-31 logic)
- [Phase 12-graphrag-retrieval]: 12-02: XR-14 open leg proven through the knowledge_io seam until 12-05 re-runs it through the wrapper
- [Phase 12]: Wrap Phase 11 build_index (not build_synthetic_index) for the 4-source corpus; fixture assembly mirrors prepare_synthetic_knowledge shape with pin_file and fixed moments. — Wrap Phase 11 build_index (not build_synthetic_index) for the 4-source corpus; fixture assembly mirrors prepare_synthetic_knowledge shape with pin_file and fixed moments.
- [Phase 12]: Templates check reads knowledge_dir/queries/templates.yaml with a minimal structural reader; tests ship fixture templates, 12-03 authors the real file. — Templates check reads knowledge_dir/queries/templates.yaml with a minimal structural reader; tests ship fixture templates, 12-03 authors the real file.
- [Phase 12]: embedder_mismatch raised by the QueryEmbedder output guard; Ollama bad payloads surface as Phase 11 bad_response unmapped. — embedder_mismatch raised by the QueryEmbedder output guard; Ollama bad payloads surface as Phase 11 bad_response unmapped.
- [Phase 12]: RagIndex.synthetic taken from OpenedRagIndex (Phase 11 derives it via is_fixture_source); seam forbids direct registry import. — RagIndex.synthetic taken from OpenedRagIndex (Phase 11 derives it via is_fixture_source); seam forbids direct registry import.
- [Phase 12]: Fetch boundary carve-out: seam may import pin_file only (same 11-15 rationale, local repo pins, no network). — Fetch boundary carve-out: seam may import pin_file only (same 11-15 rationale, local repo pins, no network).
- [Phase 12-graphrag-retrieval]: 12-03: templates.py takes allowed topics/relations as caller arguments so it never imports wsi_ai.knowledge; seam gains lazy payload_topics()
- [Phase 12-graphrag-retrieval]: 12-03: formulate reads edge priority and node models from the KnowledgeGraph wrapper; forbidden re-check scoped to confidence facets, Subtype label strings and band strings
- [Phase 12-graphrag-retrieval]: 12-06: check 10 strips invalid KG signals and keeps vector-routed candidates (D-26 'the chunk leaves the KG list'); only routeless candidates drop with kg_evidence_invalid; fused scores stay frozen post-fusion.
- [Phase 12-graphrag-retrieval]: 12-06: check 2 defers via patch-and-revalidate so snippet_hash_mismatch and dosage_content stay reachable in check order (hash validators are whole-model errors with empty locations).
- [Phase 12-graphrag-retrieval]: 12-06: absent store payload maps to missing_metadata, absent chunks row to payload_drift, KG id absent from by_chunk_id to floor kg_evidence_invalid; budget refusal precedence per_source_cap, budget_items, budget_tokens; strict pass-1 facet-first with one drop record per chunk.
- [Phase 12-graphrag-retrieval]: 12-06: expand attributes nodes by min (depth, seed_rank, seed_id) via per-seed BFS, traversal hop is depth(source)+1, relation_priority defaults to the Phase 11 RELATIONS table through the seam.
- [Phase 12-graphrag-retrieval]: 12-07: retriever normalises the compiled index KG to the traversal wrapper itself (index.py untouched)
- [Phase 12-graphrag-retrieval]: 12-07: EvidencePack validates structure at parse time; content hash verifies through evidence_io, the single hash owner
- [Phase 12-graphrag-retrieval]: 12-07: no cross-phase edit for the Phase 11 stub flags gap; retrieval tolerates the separator form, exact SC-1 flag commands need a Phase 11-owned stub fix in 12-11
- [Phase 12-graphrag-retrieval]: 12-07: experiments spike-constraint failures are pre-existing dist-metadata drift, out of scope; nothing installed (T-12-SC)
- [Phase 12-graphrag-retrieval]: 12-08: golden packs build through the real retriever over make_index plus ScriptedQueryEmbedder with repo templates and NumpyVectorStore; timings zeroed for byte identity
- [Phase 12-graphrag-retrieval]: 12-08: regen_golden reaches Phase 11 only through the knowledge_io seam (seam gains compute_doc_id); snapshot rows are duck-typed namespaces
- [Phase 12-graphrag-retrieval]: 12-08: version_pins.json maps retriever_version/default_config_sha256 and qf_version/templates_sha256 with the 13 D-62 bump-plus-ADR discipline
- [Phase 12-graphrag-retrieval]: 12-08: RET-03/RET-04 boxes stay Pending per the shared-ID gate (12-11/12-12 and 12-12 unfinished); test_gdc_test_doubles one-off full-suite flake observed, unrelated
- [Phase 12-graphrag-retrieval]: 12-12: Phase 12 ADRs take numbers ADR-54..56 (this branch max was ADR-53, teammate branch `planning/v1-clinicgraphrag` max ADR-48; ADR-25 stays reserved for Phase 14) — ADR-54 deterministic retrieval, ADR-55 `:memory:` hydration amending ADR-53, ADR-56 gold v1; no τ ADR (D-44 exception silent)
- [Phase 12-graphrag-retrieval]: 12-12: gold ADR cites the manifest `authorship_label` only; the verbatim label was removed from the ADR draft to keep the prohibition (no hand-typed label in docs; verified by grep)
- [Phase 12-graphrag-retrieval]: 12-12: experiments suite re-measured 628 passed / 39 skipped / 4 failed — 3 pre-existing spike-constraints drift plus 1 pre-existing `test_spike_results_have_valid_envelope` unknown-schema for 12-11's committed `retrieval_real_smoke.json` (pre-dates 12-12; fix belongs to the hygiene owner, not this docs plan)
- [Phase 12-graphrag-retrieval]: post-12-12 fix (2026-10-22): `retrieval-real-smoke/1.0` registered in `experiments/tests/test_benchmark_json_hygiene.py` MEASUREMENT_SCHEMAS (the failure was introduced by 12-11, not pre-existing); experiments now 629 passed / 39 skipped / 3 pre-existing failures
- [Phase 12-graphrag-retrieval]: 12-12: Phase 12 complete 12/12 (verification deferred to another model per user choice); RET-01/02/04 at I,S, RET-03 at I,S,R-mechanics (no quality claim), RET-05 at I,S,R
- [Phase 07]: 07-03: build_model_card adds keyword-only contract_sha256/created_at; build_synthetic_card for --allow-synthetic (reversible) — D-30 signature kept; register_model.py supplies the contract hash
- [Phase 07]: 07-03: load_model_card validates the card against read_contract, so an invalid checkpoint.json also yields None — A card must never be shown for a different or unreadable checkpoint (R-29)
- [Phase 07]: 07-04: write_cohort_extractions pins exclude runtime-only patch_config keys (batch_size, precision, num_workers) so a rerun with a different worker count is not a conflict — D-09 idempotent rerun; D-10 allows 2 or 4 workers
- [Phase 07]: 07-04: build_pilot_benchmark needs report rows with slide_id, pilot_role, status and runtime keys, and a patch_config with the nine PHASE7_PILOT keys (contract for 07-09) — Strict contract avoids guessing the report shape
- [Phase 07]: 07-05: wsi_ai.privacy walker is fail-closed (Mapping/set/frozenset/bytes inspected, TypeError on unknown types) and PATH_LIKE is broadened additively; ~user/ requires a letter after ~ and ./ ../ need a following segment — 06-REVIEW WR-02/03: a scanner must never report clean for uninspected data; legit prose (~3/4, 1/2, LUAD/LUSC, /api routes) stays clean; pattern names unchanged for Phase 13
- [Phase 07]: 07-05: download.py stdout carries slide_ids and counts only (fetch --dry-run planned_slide_ids, prune planned/moved counts); registry stat-error log names the exception class only — 06-REVIEW WR-04/WR-08 (T-06-64, T-06-66): GDC UUIDs and TCGA file names never reach stdout or logs; 07-20 must update the runbook keys
- [Phase 07]: 07-06: cv_analysis metric blocks add correction_factor/ci_reason/excluded_reasons beside D-20 keys; per_repeat_t is {rep_<r>: T}; scan_run_dir excludes PATH_LIKE (C-07) and rejects a missing run dir
- [Phase 07]: 07-07: bias probes keep scanner/scan_year missing as its own level 'missing' (other only for present levels with <2 slides); site permutation null shuffles labels at patient level; site_probe prints the D-24 sentence only when identifiability is shown — RESEARCH Pitfall 9 and honesty prohibition; flags are reported, never a pass/fail gate
- [Phase 07]: 07-16: run_training(calibration=) is the C-04 entry point; divergence is TrainingDivergedError and exits 1 (EXIT_ITEMS_FAILED); train_mil denies cohort test access by default (D-03(d)) and records every granted held-out access — One checkpoint write, validated by the contract; D-05 reserves 1 for a failed batch item; closes 05-REVIEW WR-02/WR-03/WR-05 before real-data training
- [Phase 07]: 07-19: protocol freeze happens in place; Phase 5 template content kept as test fixture src/ai/tests/fixtures/eval_protocol_template.yaml (reversible, ADR-36 in 07-20) — write_run_manifest always reads eval_protocol_path(); a second protocol file would record the wrong sha in every manifest
- [Phase 07]: 07-19: run_manifest._scrub_arg path tokens end at , : = or end of argument (not whitespace); contains_absolute_path backstop deferred to the Phase 5 owner (runtime/paths.py untouched) — repo lives under a directory with spaces; D-02/XR-03 forbid Phase 7 edits to paths.py
- [Phase 07]: 07-08: build_frozen_split cross-checks protocol, registry and label-table shas in the library (FrozenSplitIntegrityError), so verify and the Phase 9 sensitivity hook also refuse another cohort's registry — RESEARCH Pitfall 5; T-07-26
- [Phase 07]: 07-08: a real cohort must equal exactly the flag-selected R-41 config (SITE_CV_5X3, or PATIENT_SENSITIVITY_CV_5X3 with sensitivity=True); only synthetic fixtures may use the reduced shape — D-13, XR-02
- [Phase 07]: 07-08: freeze run manifest provenance is manifest['provenance'] (write_run_manifest merges extra at the top level); the CLI removes only files it just wrote when post-write re-assertion fails — refuse-overwrite must not strand an invalid frozen file
- [Phase 07]: 07-09: prepare-report/1.0 file keeps slides[] (legacy) and cohort_batch reads it via a thin rows view; gpu_session block kept beside lease and ollama_unload — test_experiment_scripts and test_gpu_lease_cli read slides and gpu_session; no duplicated rows in the file
- [Phase 07]: 07-09: --extractions-out must lie inside splits_dir(); a worker trial needs an empty explicit processed dir, refuses config drift and leaves the benchmark unchanged when a trial slide fails — registry carries internal ids (R-43); a trial must measure, not hit caches
- [Phase 07]: 07-10: run_cv_unit requires ctx.cfg['cv_provenance']; select_learning_rate tie uses a 1e-12 float guard; record_pilot_g writes the shared-hparams file before the protocol and recomputes the lr rule when per-lr fold AUCs are present — A unit checkpoint must never lack training.cv provenance; 0.905-0.900 is 0.0050000000000000044 in floats; a failure must leave v1 in place; chosen_lr must follow the pre-registered rule
- [Phase 07]: 07-11: ModelInfo card summary filled from load_model_card behind an mtime-keyed cache; calibrated-ness stays with model_confidence only (no calibrated field) — R-30, D-33: named fields only, stale or missing card gives null fields
- [Phase 07]: 07-12: modelConfidence decides calibrated-ness in the UI (R-30); wording rule P-2 reconciled by exempting disclaimer and scope statement plus a static PHASE7_UI_STRINGS check — Literal D-34 regex is unsatisfiable against the backend disclaimer and scope statement
- [Phase 07]: 07-13: run_cv holds the held-out lock read-only by test_set_sha256 (legacy split-sha lock exit 3, count != 0 exit 4); synthetic provenance selectors match encoder id + patch signature only; --check-protocol is structural, mode-specific v1/v2 requirement lives in --preflight and the run — XR-01 lock key independence; synthetic caches carry placeholder identities; keep the check usable before and after pilot G
- [Phase 07]: 07-14: adopted num_workers 4 for the full extraction (worker trial gain 0.785412, RSS under 3 GiB); projection 1.39 h at 4 workers (upper bound, 2 J2K slides, page-cached), 2.48 h at 2 workers
- [Phase 07]: 07-01: full 150-slide prepare ran clean (150 ok, 0 failed, 7656.9 s, 4 workers); approve-run-only reply honoured, no replacement loop needed, cohort yaml and checksums unchanged — Registry cohort_extractions_v1.json written with final dataset sha; ready for split freeze
- [Phase 07]: 07-15: analyze_cv loads the run's config byte copy against the recorded original path, re-verifies split and registry shas twice (exit 3), and records bootstrap size in run_manifest.analysis (summary.json key set stays pinned) — A reduced bootstrap must never read as pre-registered; D-20 summary shape is test-pinned
- [Phase 07]: 07-02: eval_protocol v1 frozen and committed with user approval (approve-executor-commits); cv_split_v1 frozen and verified; split sha f3f3b5dd45e0 pinned in tcga_nsclc_v0_cv.yaml; held-out lock key test_set_sha256 809bb4c70f2f — One-way pre-registration (D-11, D-12, D-13); pilot G itself is left to 07-17/07-21
- [Phase 07]: 07-17: pilot fold AUC comes from unit_metrics over OOF rows (unit reports hold macro_auroc only); pilot_g.json arms carry fold ids; --record-pilot-g exits 3 for sha/amendment/rule mismatches and 2 for state problems; the analysis runs in process only for complete CV runs — keeps pilot and CV fold AUCs on one definition; complete runs leave every D-17 file
- [Phase 07]: 07-18: a synthetic cohort cannot produce a trained-provenance checkpoint, so register_model tests use a trained-provenance COPY of the refit checkpoint; runs recorded SYNTHETIC-TESTED need --allow-synthetic — Honesty (R-29): a TRAINED-ON-REAL card must never describe a synthetic-cohort run
- [Phase 07]: 07-18: shortcut rule is strict (CV mean ROC-AUC > 0.95 needs --shortcut-review-note, exit 8) and reads cv/summary.json; register_model exits are 0/2/3/7/8 only — D-22/D-31
- [Phase 07]: 07-20: Phase 7 ADRs are ADR-36 (site-preserved 5x3 CV runner, in-place protocol freeze, pilot G amendment v2, divergence exit 1) and ADR-37 (pooled-OOF temperature, optional result fields, model-card/1.0, D-34 wording reconciliation); ADR-25 stays reserved — Next two free numbers after ADR-35; test_datasets_docs no longer requires the Phase 6 ADR to be the highest
- [Phase 07]: 07-20: docs do not copy the cohort id; the Phase 6 runbook names dataset.cohort_id in the committed task YAML — A post-QC replacement changed the id once (06-REVIEW WR-07)
- [Phase 07]: 07-21: shared lr 1e-4 (pilot G tie rule), protocol v2 committed (0c0033c); real V0 CV run 20261015-2325_cv_v0_1d848a6d: ROC-AUC 0.739 [0.624, 0.855] corrected CI (model-selection estimate), T 1.205, test access 0; shortcut trigger not fired — pre-registered rule applied unchanged; user approved at 07-21
- [Phase 07]: 07-22 HALTED (not complete): V0 refit run 20261016-1203_refit_v0_1d848a6d early-stopped at epoch 7 (best_epoch 2) on the initial loss plateau, inner-val ROC-AUC 0.531, essentially untrained checkpoint; nothing registered, run dir kept as evidence, test access count 0; user: Stop, plan the fix — Refit-rule change (fixed epoch count, minimum epochs or larger patience) alters the pre-registered procedure and needs protocol_version 3 plus a DECISIONS entry via /gsd-plan-phase 7 --gaps; an unchanged rerun is deterministic and reproduces the same checkpoint; 07-23 stays blocked
- [Phase 07]: 07-24: XR-03 exception - TrainingConfig.restore_best opt-in (default True) lets protocol-v3 refit keep final-epoch weights; best_epoch means epoch whose weights the model carries
- [Phase 07]: 07-25: refit guard inner_val_not_at_chance passes only when its refusal (AUC <= 0.5 AND |NLL - ln K| <= 0.005) is definitely false; undefined metrics fail closed — Pre-registered GAP-2 thresholds fixed before any v3 refit; AUC <= 0.5 alone is not a refusal at 14-18 inner-val slides
- [Phase 07]: 07-25: check_shared_hparams for protocol v3 expects the v2 sha (from_sha256 of the from_version 2 record) so tcga_nsclc_shared_hparams.yaml stays unchanged — v3 changes only cv.refit; the derived shared-hparams file names the protocol version that recorded the lr
- [Phase 07]: 07-26: refit-rule limitation sits before the temperature-transfer item; final_epoch contract without integer epochs makes card build raise; missing manifest test_access_count is an error — Absence is not evidence of zero held-out accesses; card text must carry E or refuse
- [Phase 07]: 07-30: D-37 display strings derived backend-side from stored numbers; panel shows n/a for a missing string; describeRuntime toFixed(1) left unchanged by user decision — No TS percentage formatter in Phase 7 (D-37); runtime seconds label is not a percentage
- [Phase 07]: 07-27: describe_architecture describes only values the contract records (no default dropout, no None); user-approved fix of the 07-26 regression — The card must not claim a value the contract does not record
- [Phase 07]: 07-27: CR-01 for CV runs - lock outcome decided before the manifest; refused_test_lock / refused_test_ids statuses; loader refuses a recorded held-out access (exit 4) — A run whose lock count changed or directory leaked can never load as complete
- [Phase 07]: 07-28: run_refit takes the pre-registered v3 rule as required keyword-only args; refit CLI derives E from the variant's own CV run and writes manifest status completed only as the last write (guard passed, lock unchanged, scan clean); refused runs exit 4 or 9 and keep their evidence — GAP-1/2/3, CR-01, T-07-98/99
- [Phase 07]: 07-28: refit config must equal the CV run's config on RECIPE_KEYS (exit 3); an at-bound pooled temperature is refused before the lease; model version = flag, else config, else 1.0.0 — WR-05, WR-02
- [Phase 07]: 07-29: register_model refuses (exit 7) unguarded, pre-v3, held-out-accessed and at-bound refits; --dry-run prints the exact card and writes nothing; docs carry exit 9 — Registration is one-way (R-29); the recorded guard verdict is recomputed, never trusted; exit codes stay 0/2/3/7/8 for register_model (D-31)
- [Phase 07]: 07-31: protocol v3 pre-registered (fixed E epochs = lower median of CV best epochs, E = 39 for V0; constant lr; final weights; chance-level guard) and committed with ADR-38 as one user-approved commit c5627c6; any further change needs protocol v4 — GAP-1/GAP-2 required process; back-test: 14/15 CV units pass, failed CV unit and halted refit refused; thresholds chosen after reading those metrics (stated in ADR-38)
- [Phase 07]: 07-32: V0 registered permanently (tcga_nsclc_v0_abmil_resnet50trunc_v1 v1.0.0, weights sha256 prefix dd5681a1820a) from the guard-passed protocol-v3 refit after user approval; real backend test 1 passed; app check CONFIRMED by the user with an executor-captured Playwright screenshot; held-out test still not evaluated (access count 0); refit training and inner-validation figures are not a performance estimate — Closes GAP-5 and gives ROADMAP success criterion 3 its evidence; the only performance estimate remains the CV model-selection estimate 0.739 (95 pct CI 0.624-0.855); 07-23 closes BAS-04 on the CONFIRMED Outcome block
- [Phase 08]: 08-04: licence acceptance is a sha-bound LICENSE_ACCEPTED.json created only by the weights CLI (download --accept-license / accept); availability only reads it — Licence consent is the user's act (Q-C); a record for another file digest or licence id counts as no record
- [Phase 08]: 08-04: weights CLI exit codes limited to 0-3 with a stderr JSON {error, reason, message}; new Phase 8 writers exit 3 for privacy findings while Phase 7 EXIT_LEAK=4 paths stay (F-02) — Session ruling 2026-10-17; D-50 shared table
- [Phase 08]: 08-06: feature_job_key returns the id itself for one id (single-encoder dedup keys unchanged), sorted unique '+'-join for several — D-30; keeps existing single-encoder jobs byte-identical
- [Phase 08]: 08-06: JobStore.latest_containing uses exact '+'-token instr() with bound parameters and refuses '+'/'%' tokens; callers validate FEATURE_ID_PATTERN — D-32, T-08-06; no prefix collisions or SQL injection
- [Phase 08]: 08-11: cohort registry slide status reports misaligned over missing when both occur; cache lookup is by exact expected feature_id — Misalignment is the stronger honesty claim and feature_id is a hash of the full identity
- [Phase 08]: 08-11: select_benchmark_slide validates Phase 6 vocabulary on every joined qc row; J2K benchmark slide picked with allow_relax=False — Session decision 2: the J2K benchmark slide is required and must never fall back to JPEG
- [Phase 08]: 08-12: cohort_parameters takes dual rates at the chosen worker count; split_across_nights uses the rounded projected_hours_dual (8.0 h does not split)
- [Phase 08]: 08-12: write_benchmark_artifacts refuses (privacy_leak / synthetic_in_committed_dir / invalid_payload) before any write; sidecars written first, committed file last
- [Phase 08]: 08-09: encoder_ids is the primary extract identity; legacy encoder_id aliases encoder_ids[0]; composite job keyed by feature_job_key(missing ids); API refuses multi-encoder predict (422) until Phase 9 — D-29..D-33
- [Phase 08]: 08-05: timm/safetensors pinned in [ml] only; timm imported lazily inside load_encoder's timm branch; one fp32 preprocess_uint8_batch path serves CPU previews, GPU extraction and tests — Keeps the API process torch/timm-free (D-10, D-11) and removes CPU/GPU preprocessing drift (D-08)
- [Phase 08]: 08-07: extract_features_multi groups encoders by preprocessing fingerprint per batch (preprocess once, encode members, free), finalizes all writers before publishing in input order; MULTI_ENCODER_MIN_FREE_BYTES aliases gpu_lease.DEFAULT_MIN_FREE_BYTES (F-01) — Bounds peak GPU memory to one preprocessed batch and makes the multi publish all-or-nothing
- [Phase 08]: 08-10: a required encoder the server does not list is treated as unavailable (never dropped) so panel gating cannot pass on a partial encoder set — Gating over the full required set (D-35)
- [Phase 08]: 08-01: Q-C confirmed by user ('non-commercial use only', 2026-10-17); ConvNeXtV2 CC-BY-NC acceptance recorded sha-bound, git-ignored — Licence acceptance only after the user's own message (T-08-38)
- [Phase 08]: 08-01 D-18: fp16 autocast kept for both dual-path encoders (min cosine 0.999968 ConvNeXtV2 / 0.999956 Swin on 256 real CMU-1 rows); no ADR — Real-patch parity >= 0.999; auto_precision stays None
- [Phase 08]: 08-08: all-hit worker jobs short-circuit; timm CPU fallback refused only for missing timm encoders with device auto — D-27 steps 3-4, R-26; cached, non-timm and explicit-cpu cases stay allowed
- [Phase 08]: 08-13: --verify-only needs no patch flags (resolution group no longer argparse-required); Phase 7 report writer keeps exit 4, new Phase 8 writers exit 3 — The documented 5b command carries no patch flags; session decision 1 scopes exit 3 to new Phase 8 writers
- [Phase 08]: 08-14: benchmark --multi takes gpu_idle_snapshot inside gpu_session (after lease/unload/headroom) and before resolve_device (D-47 step 3) — Genuinely idle reading, still context-free; plan task text listed it before the session but D-47 and the plan truth say after
- [Phase 08]: 08-14: --compare-cache with no valid resnet cache exits 6 missing_features; --device auto resolving to CPU exits 2 cpu_fallback_refused — Fail loudly instead of null parity or a silent CPU benchmark (D-50, D-46)
- [Phase 08]: 08-02: composite feature request creates one job for the missing encoders only; cache hits are reported on the submit response, so the job result cache_hits lists only the computed encoders — Observed on the real CMU-1 app run; matches 08-CONTEXT D-30
- [Phase 08]: 08-15: TCGA-mode benchmark configs are cold passes (page cache dropped) and the J2K block carries every config group at workers 2 and 4 — The D-43 worker rule reads read_wait_share and the overnight run reads cold (Pitfall 5); the PHASE8_BENCH_TCGA40X shape pins configs[0] to a resnet single and its configs to cold: true
- [Phase 08]: 08-16: D-43 rule chose 4 workers for the overnight cohort run; dual path projected 3.23 h (1,534,322 patches), one night — Measured on real CMU-1 and TCGA 40x JPEG+J2K: J2K read_wait_share at 2 workers 0.515, memory ok at 4 workers (swap delta <= 0), thermal drift 1.54 pct (power cap only)
- [Phase 08]: 08-03: cohort dual-path extraction ran under one lease with 4 workers, 150 ok / 0 failed in 11078.9 s (3.08 h, one attempt, no reruns); 5b exit 0, cohort_features_v1 n_ok 150 of 150, failures.json empty; ENC-05 evidence complete — REAL-VERIFIED run; run-level swap delta +8.4 MiB (swap area already near full, cause unattributed) reported as an observation, other D-43 memory limits held with margin
- [Phase 08]: ADR-39 recorded for the Phase 8 dual-path encoder decision (number re-checked at write time; ADR-25 untouched, ADR-40 unused) — Plan 08-17 D-45; the file ended at ADR-38 and no conditional precision or Nano ADR was triggered
- [Phase 08]: 08-18: ENC-01, ENC-02, ENC-04 recorded Complete at I,S,R, ENC-03 at I,S and ENC-05 at R, each verified against committed files and plan SUMMARYs before ticking — Honesty prohibition: levels derived from committed evidence only; the 08-02 app run is supporting evidence for ENC-03 but does not raise it above I,S
- [Phase 08]: 08-18: benchmark tests no longer call monkeypatch.undo() (scoped MonkeyPatch instead); the real git-ignored id sidecars overwritten by a full suite run were restored byte-identically (sha256 equals the committed inputs[] refs) — undo() dropped the experiments isolation env so test sidecars landed in experiments/runs/phase8_benchmarks; evidence refs must stay verifiable after any suite run
- [Phase 09]: 09-01: ABMIL instance-encoder hook defaults to the original Sequential so V0 keys and checkpoints are unchanged; V6 late_channel_attention accepted by the config enum but refused by DualPathABMIL with a stable CheckpointError (D-10)
- [Phase 09]: 09-10: wording.py words better/worse only for confirmatory + p_adj<alpha + CI excluding 0 (delta must lie in its CI, else undefined); descriptive family always code descriptive; detectable_delta_statement is a-priori-labelled unless an observed CI half-width is passed — D-33, DR-14, Pitfall 8 small-n honesty
- [Phase 09]: 09-12: analysis.probes is recorded only for a skip ('skipped'); --skip-probes removes stale probe files; multi-encoder probe ids come from cohort_features_v1.json (missing registry exit 2, sha/sidecar/schema exit 3, dev slide not ok on its pin exit 6) — Keeps the Phase 7 manifest analysis block byte-identical for full analyses and keeps the run directory consistent with the manifest (T-09-41..43)
- [Phase 09]: 09-13: sensitivity split is derived from the sidecar-verified primary split; config equality (replace grouping/test_strategy/fold_columns) and test.slide_ids_sha256 equality are asserted before writing, and re-asserted on --verify — T-09-44/T-09-45: the held-out set and pins must never change between primary and sensitivity splits; a sensitivity split cannot be a primary
- [Phase 09]: 09-14: cv_common.final_scan takes an optional keyword-only scan callable and run_cv keeps a _final_scan wrapper; open_gpu_session takes keyword-only holder_id and purpose — test_run_cv.py patches run_cv.scan_run_dir and must pass unchanged, so the patch seam stays in run_cv; the lease identity run_cv:<pid> / cv_training is passed by run_cv's _open_session wrapper (DR-12, T-09-49)
- [Phase 09]: 09-04: legacy encoder==encoders[0] mirror rule stays single-sourced in _validate_v11; no cross-part rule added (cross_part_problems already covers D-15)
- [Phase 09]: 09-06: INFERENCE_PIPELINE_VERSION stays 1.0.0 (single bump is 09-02); attention.h5 1.1 artifacts written before it carry pipeline_version 1.0.0 and are refused by Phase 14 (R-47) — Conservative direction; one bump only
- [Phase 09]: 09-06: load_attention_arrays in inference/results.py is the single attention.h5 reader; Phase 10 load_attention must wrap it — D-17 one reader, never two
- [Phase 09]: 09-15: cv.role sensitivity is a cv-mode-only role guarded by the split's own extra.purpose, the primary split sha and the current protocol sha; analyze_cv relaxes the site-baseline assertion only from the loaded split's extra.purpose, never from config — A config cannot relax the primary site-leak refusal (T-09-50); run_cv reproducibility reads amendments[0] so v3 CV runs work and skips the pilot comparison for patient-grouped folds
- [Phase 09]: 09-07: run_slide_inference loops over contract.encoders for every contract (1.0 is one part); a row-count check after validate_parts guards the concatenation; runtime.feature_extraction is the first computed part's pass runtime — D-19; the one-part path keeps its ids and messages byte-identical, and misaligned parts are refused as incompatible_model before any artifact is written
- [Phase 09]: 09-11: variant_context refuses an unlocked or id-less base; branch_dims come from selector_dims (cache manifests), never from config — D-25/XR-03: one shared runner, only overrides differ; WR-02 guard is default-closed
- [Phase 09]: 09-16: model-card/1.1 rules are keyed on schema == model-card/1.1 exactly; dual-path contracts refuse a 1.0 card and encoders are re-derived from the contract on validation — Keeps 1.0 and future 1.2 cards readable while making licence notice and encoder-count rules unbypassable for dual-path models
- [Phase 09]: 09-16 CR-01: card honesty is derived from the CV and refit run manifests (TRAINED-ON-REAL only when both record it); provenance.run_honesty_levels is recorded; a V0 card with no recorded levels stays valid — A synthetic-cohort registration can never read TRAINED-ON-REAL; the registered V0 card is untouched
- [Phase 09]: 09-08: dual-path predict is one composite-id job (bag_feature_key); API per-part refusals use the 'part k (role):' prefix; deployed is the single newest validated card claim (ties: greater model_id); new ModelInfo and InferenceResult fields are optional so 1.0 data still validates
- [Phase 09]: 09-17: deployment for --deployed comes from the live frozen protocol named by the CV run config (variant mismatch exit 2, sha mismatch vs training.ablation or comparisons.json exit 3, also for ablation_member cards)
- [Phase 09]: 09-17: WR-05 temperature/summary and WR-01 live-lock bindings apply to every non-synthetic contract; the n_boot == protocol bootstrap.B binding only to TRAINED-ON-REAL CV runs
- [Phase 09]: 09-18: variant_bytes drops training.device so the run-level device override never moves a variant's config sha or the run id; the ablation config keeps training.seed (not D-27's seed_base) so the paper-recipe check passes — D-29 device override; seed_base is an unknown training key and a recipe violation
- [Phase 09]: 09-18: preflight coverage reads the registry and the on-disk caches (missing_features vs misaligned_features, exit 6, counts only); an absent cohort_features_v1.json is exit 2, an unusable one exit 3; --stage all needs pipeline 1.1.0; extra reasons legacy_lock_key, encoder_unavailable, training_recipe_mismatch, reference_run_mismatch, sensitivity_variants_mismatch keep the D-45 exit numbers — D-02/D-45; analyze_cv precedent (09-12); the lock is read only under test_set_sha256 (DR-15)
- [Phase 09]: 09-09: AnalysisPanel default model is explicit selection, then deployed, then first; deployed is only the default, never labelled best/validated — D-24, T-09-28
- [Phase 09]: 09-09: Phase 8 multi-encoder guard lifted in AnalysisPanel; encodersReady still gates prediction per required encoder — 09-08 API accepts dual-path prediction; deployed V4 is the default
- [Phase 09]: 09-19: the 72 h hard stop is evaluated after the D-40 reductions (v0_source import, sensitivity_repeats 1); estimate.json and a budget_exceeded manifest are written before exit 2
- [Phase 09]: 09-19: ablation device is --device, else the device a resumed run recorded (estimate), else cpu; the estimate probes cuda only when cuda is available and the config lease is not off
- [Phase 09]: 09-19: an imported V0 keeps its Phase 7 model ids and the reference config sha as its unit sha, so resume never recopies it; unit reports are checked for config sha, seed and training-block sha
- [Phase 09]: 09-02: INFERENCE_PIPELINE_VERSION bumped 1.0.0 -> 1.1.0 once (commit acd4954); R-47 fixture inference_pipeline_versions.json (stale/current/synthetic) committed; Phase 5 pin id inf_ec4db68eb1718257 -> inf_0709addf0dadecc1 — D-17/R-08 single bump; Phase 14 gates persistence with 409 inference_pipeline_stale
- [Phase 09]: 09-20: comparisons.json estimate_label is the model-selection label for TRAINED-ON-REAL and the D-01 banner for synthetic runs (never null); complete means every enabled variant has every unit and its analysis files; the run protocol sha is read from run_manifest.inputs.eval_protocol — register_model (09-17) refuses a comparisons file without a non-empty label, which would block the 09-22 synthetic registration path; the eval_protocol core key always names the repository's live protocol file
- [Phase 09]: 09-21: site_effect interpretation_code classifies the unit-mean gap (patient_grouped minus site_preserved); basis recorded in the file — D-39 leaves the basis open; the unit mean is the protocol's primary-metric basis, pooled gaps per repeat are reported beside it
- [Phase 09]: 09-21: --stage sensitivity needs --resume of an analysed cv run, takes no --variants, re-renders REPORT.md and adds a sensitivity block to the run manifest (update, not rewrite) — the site-preserved side is read from variants/<V>/cv/summary.json; a full manifest rewrite would drop the analysis record
- [Phase 09]: 09-22: refit_from_cv_run is the one refit core (Q1 option a); the stage hands it a variant_context hook and the held lease; V1-V5 only, one session, pre-lease checks, exit 9 stops the stage — Phase 7 CLI behaviour unchanged (47 tests); no second refit implementation; a refused guard is a designed stop with evidence kept
- [Phase 09]: 09-22: frozen_set.json created_at is the newest refit manifest timestamp, --stage all stays preflight-only, freeze needs a valid model card for V1-V5 — D-36 byte-stable rewrite; registrations between refit and freeze are the user's; registered means written by register_model.py
- [Phase 09]: 09-27: ADR-40 (inference 1.1.0), ADR-41 (dual_path_abmil), ADR-42 (Table-5 ablation protocol) landed; docs describe the pre-registered design only, no result — ADR-39 present at landing so numbers are the next free; ADR-25 stays reserved for Phase 14
- [Phase 09]: 09-23: user approved protocol v3 unchanged (reply 'executor'); patient split pinned (8e5c5a44...), preflight PASS; --estimate chose device cpu, 17.73 h for 125 trainings, within the 36 h budget so no D-40 overrides; run 20261018-1435_ablation_6369376e — estimate.json within_budget; resume with --stage cv --resume <run>
- [Phase 09]: 09-24: real V0-V5 CV (90 units) and analyze complete; H1-H3 all no_detectable_difference at 120 dev slides (CI half-width ~0.06 AUROC); V4 highest mean CV ROC-AUC 0.824 (model-selection estimate only); V0 reproducibility flag 0.0208 vs 0.02 recorded, not a gate; shortcut trigger not fired; test lock 0 — Estimates only; deployed variant not chosen or changed from them; Phase 16 evaluates the test set
- [Phase 09]: 09-25: refits V1-V5 (E 10/13/9/10/6) passed the pre-registered guard; site-effect sensitivity is descriptive only (V0 gap -0.0287 patient_grouped_lower, V4 +0.0106 no_material_gap); held-out lock 0
- [Phase 09]: 09-03: user approved registering V1-V5 (reply 'approve'); V4 deployed only; frozen set V0-V5 written, held-out lock access_count 0
- [Phase 09]: 09-26: user replied "confirmed" on the V4 panel; the app prediction is in-sample for the refit (development slide) and is not a performance statement
- [Phase 09]: 09-28: FUS-01 I,S; FUS-02 I,S,R; FUS-03 L; FUS-04 L,R; FUS-05 L recorded Complete at exactly their evidenced levels; all results are CV model-selection estimates, held-out test pending Phase 16 — Honesty rule: levels copied from committed SUMMARY evidence, never rounded up (T-09-106)
- [Phase 09]: 09-28: open Phase 9 items kept as unchecked TODO limitations (check-protocol not role-aware for sensitivity configs, stale ablation_table5.yaml comment left unedited to keep run id and --resume, card n_slides null / git_dirty true) — Closure plan edits documentation only; the config file's sha names the run id
- [Phase 10]: 10-04: contribution layers use one symmetric-linear rule contribution_values01 on raw logit-space margins; heatmap grids capped at 16,777,216 cells — D-07 single rule for every caller; T-10-04-02 bounds image size from a tampered manifest
- [Phase 10]: 10-05: safety_texts loader created in this plan (Phase 13 not landed); VI drafts UNVERIFIED (Q-F open); 13-01 must keep all 12 keys and allowed_negations/allowed_data_terms semantics — D-45 ownership branch; D-44 VI review pending
- [Phase 10]: 10-06: attention-check library: summarize_deletion CI only from stats.cluster_bootstrap (ci_method cluster_bootstrap_percentile); summarize_stability rows carry a stability() dict; deletion_probe gained keyword-only chunk
- [Phase 10]: 10-07: formatPercent pre-quantises with Number(v.toFixed(digits + 2)) before Intl (raw ICU halfExpand differs from exact-binary ROUND_HALF_UP); sole Intl percent formatter in src/frontend/src/i18n/format.ts — R-44 amendment; pinned by the shared Phase 7 fixture and two fixture-independent assertions
- [Phase 10]: 10-07: i18n catalogue has 116 flat keys; VI values are UNVERIFIED executor drafts (D-44, Q-F open); interpolation variable is {step}, never {stage} — UI-SPEC E-1/E-2; D-37 forbidden-term regexes ran with 0 hits
- [Phase 10]: 10-08: expandRect shifts the grown rect inside the slide (keeps 4x focus context) and cullRects drops edge-touching rects; Level0Rect {x,y,width,height} used for all geometry
- [Phase 10]: 10-09: load_attention/load_inference_attention wrap Phase 9 load_attention_arrays (single attention.h5 reader); no 09-06 amendment needed — 09-06 landed before 10-09; heatmap.py imports no h5py
- [Phase 10]: 10-09: write_synthetic_inference is torch-free, byte-deterministic and labelled synthetic_test_fixture/SYNTHETIC-TESTED; model_card_v0_shape.json fixture also anonymises site/scanner levels — D-50, T-10-09-01, T-10-09-03
- [Phase 10]: 10-10: safety-texts ETag is quoted '"st1-"+sha256(texts_sha256|lang)[:16]', exact If-None-Match 304, Cache-Control private, no-cache; texts loaded once in lifespan (fail closed) into app.state.safety_texts — D-12, D-46: one startup-loaded source of safety text, revalidated on change
- [Phase 10]: 10-11: attention-checks CLI run id kind is attention_checks (Phase 5 writer pattern), patient with any test slide refused, held-out attention only via the 10-06 library (16-02) — XR-15/R-49: no unlock path in the CLI
- [Phase 10]: 10-12: VI_REVIEW hard-coded UNVERIFIED; LanguageReviewNotice/UnverifiedMark driven by it until Phase 15 UI-05
- [Phase 10]: 10-13: WSIViewer redraws via drawRef on update-viewport with current=true, canvas sized by ResizeObserver for DPR, keyed tissue overlay, patch grid culled with cullRects (MAX_RENDER 4000 plus dense hint), __WSI_PERF__ frame-time hook (t0_source unverified in a real browser until 10-31) — D-25..D-29, D-53
- [Phase 10]: 10-14: synthetic-provenance hiding (404 model_unavailable) runs before the staleness 409 in require_fresh_inference; Phase 14 D-28 applies R-47 after it — A hidden synthetic result must never reveal its existence
- [Phase 10]: 10-15: useSafetyTexts returns the whole SafetyTextsPayload as texts; hook state is language-stamped so a late response for a deselected language never renders — T-10-15-02; safetyText(payload,key,vars) and unverified_keys stay reachable
- [Phase 10]: 10-15: Phase 10 TS contract types written contract-first from CONTEXT; cross-checked against the real backend by 10-31 and 10-02 seeded smoke — Frontend and backend plans proceed in parallel
- [Phase 10]: 10-16: WSIViewer heatmap gains optional legend and syntheticLabel fields (UI-SPEC chip and synthetic badge text); tooltip position fixed per hovered cell; viewer shows heatmap.image_error when drawImage throws
- [Phase 10]: 10-17: TopPct is an int with an AfterValidator, not Literal ints (pydantic does not coerce the query string to a Literal int); contribution_top reuses PatchRankEntry with rank inside the class contribution layer — Keeps FastAPI's default 422 body and the frontend PatchRankEntry type unchanged
- [Phase 10]: 10-18: screening-pending loading row sits between no_inference and screening_error (shows no output, keeps earlier rows visible) — A re-run (inference_running) or a stale slide must not be hidden behind a spinner
- [Phase 10]: 10-18: useHeatmap highlights depend only on showOutlines (per plan); viewer must draw them with a non-null heatmap or an explicit focus — Highlights carry attention ranks without the heatmap being enabled
- [Phase 10]: 10-19: onSelectionChange dedupes on a JSON content signature (status identity changes every poll); Tabs testIdPrefix prop; tabs.aria_label catalogue key
- [Phase 10]: 10-20: PatchImageSize is an int plus AfterValidator (a Literal of ints rejects the query string); the original overview variant ignores heatmap params in its ETag and cache key; overview level-0 size comes from the manifest grid — Same pydantic coercion limit as TopPct in 10-17; keeps original overview independent of class_contribution; thumbnail LRU holds arrays only
- [Phase 10]: 10-21: model card is read with validate_model_card(card, contract=contract) so a stale-weights card is 409 model_card_invalid; every full 64-hex digest in the model-card-view body is cut to a 12-character prefix — Strict superset of the D-20 validator call; satisfies the no-64-hex truth for the real V0 card whose protocol and provenance blocks hold digests
- [Phase 10]: 10-22: ScreeningOutput hides percentages when the confidence_label safety text is missing; screeningError and cardError are optional props for the error code and card messages — A percentage must never appear without the locked 'not severity or stage' label (T-10-22-01); ScreeningView carries no error detail
- [Phase 10]: 10-23: screening scope, class display names and texts_version are read from the one app.state.safety_texts object (v1 tasks.<task_id>.* keys first, v0 scope_note fallback); PDF/Insight must reuse the same keys and precedence — R-21 single backend source; Phase 14 switching the texts switches Screening, Insight and PDF together
- [Phase 10]: 10-24: held-out metrics table is generic over entries with a finite value/mean and two-number ci95; card strings cut any 64-hex run to a 12-char prefix; useAboutData(attempt) enables retry-on-reopen — UI-SPEC D-38/D-57 and T-10-24-02
- [Phase 10]: 10-01: dense seeded slide uses its own model id synthetic_fixture_dense (contract differs from the 128 px slides); D-51 dense parameters (output 32, stride 23, 177x177 = 31,329) accepted unchanged and recorded in fixture notes
- [Phase 10]: 10-25: gallery overlap note shows when patch_count <= top_k + bottom_k (spec condition); least/contribution tiles use gallery-least-tile-<rank> / gallery-contribution-<class>-tile-<rank> test ids — D-40 states the N <= k + bottom condition; ids must stay unique across lists
- [Phase 10]: 10-25: legend stops are allow-listed to hex/rgb colours and image URLs are built in try/catch (unbuildable -> unavailable box); missing safety caption shows screening.texts_unavailable — T-10-25-02 mitigation; a caption must never be silently absent
- [Phase 10]: 10-26: tile-latency benchmark samples idle and traffic tiles as interleaved halves of one region; re-run selection looks at 11.4 ms comparability only, never the ratio gate — Same-run ratio compares like with like and a re-run can never be used to shop for a passing ratio
- [Phase 10]: 10-02: screening data hooks live in App via useScreeningTabData(selection) and ScreeningTab takes {selection, data, onShowInViewer, assistantSlot?}; Phases 14-16 mount via assistantSlot — Single polling loop and lifted selection; heatmap prop reaches viewer only when enabled, decoded, ready+shown, summary present and heatmap_caption non-empty
- [Phase 10]: 10-27: formatBytes takes the UI language; formatNumber gained an additive grouping option so EN sizes stay byte-identical — Keeps '1024.0 KB' unchanged in EN while VI uses a decimal comma
- [Phase 10]: 10-28: WSI_E2E_FIXTURE_JSON propagates to Playwright workers via process.env (verified); test-results/e2e-fixture-path.txt kept as fallback
- [Phase 10]: 10-29: AnalysisPanel confidence values render formatPercent(numeric, lang) gated by the backend display string (absent display string reads n/a, keeping the pinned test unmodified); backend *_display fields untouched — R-44 consistency with the Screening tab and Phase 13/15 reuse of the display fields
- [Phase 10]: 10-29: added allowed_negations fragments 'not severity' (EN) and 'không phải mức độ nặng' (VI) to safety_texts.v0.yaml; texts sha256 changed on purpose, no test pins a literal sha — Phase 7 heading 'Model confidence (not severity)' and its VI draft need a negation; narrow exact fragments only
- [Phase 10]: 10-31: screening.spec.ts reads viewport positions through the viewer click readout (one click per reading, only while the view is still) and heatmap pixels through getImageData with outlines off — The OSD instance is not exposed to the page; a click during a pan animation cuts it short
- [Phase 10]: 10-32: ADR-43 (1 px/cell heatmap), ADR-44 (safety texts v0 and typed i18n), ADR-45 (attention sanity checks and wording) recorded; ADR-25 stays reserved for Phase 14 — Next free numbers after ADR-42; Phase 10 design decisions D-56
- [Phase 10]: 10-32: success criterion 2 (30k-cell frame time, tile p95 vs 11.4 ms) recorded in TODO as an open item with no status until the 10-30 timed run — No timed run exists; claiming MET or NOT MET would be unsupported
- [Phase 10]: Criterion 2 decision (10-30), verbatim: "Record; fix via gap plan". Frame half MET at DPR 1 and 2 (frame_main_ms p95 0.4/0.5 ms on 31k cells); tile gate (a) NOT MET (cmu1 ratio 16.43, dense 1.63 vs <=1.10; comparability (b) holds). Criterion text NOT changed; route to /gsd-plan-phase 10 --gaps for a backend fix (render overview outside tile entry.lock), then re-run heatmap_overhead.py idle. XAI-03 performance half NOT met - not marked complete. — Plan options assumed a DPR 2 frame failure that did not occur; measured status recorded honestly with a gap-closure fix instead of relaxing the criterion.
- [Phase 10]: 10-03: real-slide UAT approved by the user; evidence stored as 25 JPEG q90 4:4:4 screenshots (06 dropped, identical to 07); model card images 19 and 25 kept (public cohort names only) — User decisions at the Task 3 checkpoint; F7: alignment/plumbing on an in-sample development slide, not model performance
- [Phase 10]: XAI-03 left open: tile p95 vs Phase 3 baseline NOT MET (10-30: cmu1 16.43x, dense 1.63x); gap plan via /gsd-plan-phase 10 --gaps — Requirement text requires tile p95 unchanged; frame half MET, tile half NOT MET; user decision 'Record; fix via gap plan'
- [Phase 10]: 10-33: explainability overview and patch reads use SlideManager.lease_reader (own handle and lock); D-15/D-16 lock detail superseded for these two reads per the 10-30 user decision; max_size snapped to buckets (256, 512, 1024, 2048) as an upper bound with post-snap hm1 ETag params — Gap 1 of 10-VERIFICATION: cold overview read held the tile lock (tile p95 ratio 16.43); ADR-43 amendment in 10-39
- [Phase 10]: 10-35: outline visibility is one filter at box-building time on the snapped box (strict inequalities), feeding both stroke passes and the label loop; edge-touching boxes are not visible
- [Phase 10]: 10-36: mixed synthetic and trained provenance runs of attention_checks.py are refused (exit 2); every accepted run carries one provenance level — Neither SYNTHETIC-TESTED nor TRAINED-ON-REAL is true for a mixed run; no legitimate use mixes them
- [Phase 10]: 10-37: user selected 'investigate' - criterion 2 recorded NOT MET (tile half: cmu1 ratio 1.216, dense 1.497 vs 1.10) and MET (frame half, DPR 1 and 2); XAI-03 stays Pending; /gsd-debug on residual tile-latency tail (GIL vs lock vs cache) before another fix
- [Phase 10]: 10-38: XAI-03 stays Pending; UAT re-capture approved (user reply 'Approved') but 10-37 tile-latency half of criterion 2 is NOT MET and user chose investigate
- [Phase 10]: XAI-01, 02, 04, 05, 06 set Complete from the 10-39 run evidence; XAI-03 stays Pending (tile half of criterion 2 NOT MET: cmu1 1.216, dense 1.497, limit 1.10; user chose investigate) — Status edits follow per-ID rules over committed JSON and recorded user replies; generic mark-complete not run. Next: /gsd-verify-work 10, then /gsd-debug on the residual tile-latency tail.
- [Phase 10]: Phase 10 closed by user override with XAI-03 Deferred: criterion 2 tile half NOT MET (cmu1 1.216, dense 1.497 vs 1.10); 10-VERIFICATION.md status passed is a recorded override (verifier_status gaps_found) — Carried forward: /gsd-debug on the tile-latency tail, WR-01 cold-overview benchmark fix, re-measure; XAI-03 becomes Complete only if gate (a) is then met
- [Phase 13]: Keep the code-reviewed min_ollama_version floor 0.5.0 against the SPK-01 measured server 0.32.4; never silently lower the check (reconciled for the ADR-46 note in 13-08)
- [Phase 13]: Reuse gpu_lease.resolve_ollama_host for the loopback rule with a host default that never reads os.environ
- [Phase 13-grounded-generation-safety-engine]: 13-02: stream open runs inside the reader thread so deadlines and cancel cover connection setup; poll slice 0.05 s
- [Phase 13-grounded-generation-safety-engine]: 13-02: attribution snapshot is fallback-only; fixture gate runs before the insufficient fallback per the plan order
- [Phase 13-grounded-generation-safety-engine]: 13-04: TX_VI split into stripped-ok main plus folded-only mo pattern (stripped mo collides with mo tissue) — Per-pattern stripped flags require the mo alternative folded-only; folded union still equals the seed.
- [Phase 13-grounded-generation-safety-engine]: 13-04: Sentence.cites parses empty to R-CITE-02 (server schema has no minItems); ChatML evidence items drop under D-18 instead of mapping — Two Rule-1 auto-fixes aligning prior artifacts with the specified rule behaviour.
- [Phase 13-grounded-generation-safety-engine]: 13-05: decide reason_rules carries hard-rule ids on hard fallback, all repair-class ids otherwise; terminal decisions carry empty feedback_lines
- [Phase 13-grounded-generation-safety-engine]: 13-05: render-kind rule examples pin the fixture contract only; firing semantics belong to the 13-06 renderer which consumes them
- [Phase 13-grounded-generation-safety-engine]: 13-05: FP-corpus acceptable bar is zero repair-class verdicts; Wilson rate_report helper lives in fixture rule_cases.py for 13-09 fp-report reuse
- [Phase 13-grounded-generation-safety-engine]: 13-07: five retrieval components are index_id/kg_version/qf_version/retriever_version/embedding_model_id with retrieval_signature alongside, so retriever and formulation bumps both change ins_/ans_
- [Phase 13-grounded-generation-safety-engine]: 13-07: router-terminal ids hash the reduced eight-field set with settings and index inputs ignored, proving no-index/no-LLM availability by construction
- [Phase 13-grounded-generation-safety-engine]: 13-07: audit stores engine rule actions on verdict rows and repair decisions on attempt rows; replay reports per-attempt mismatches and refuses only on drift, raw-off, or unknown requests
- [Phase 13-grounded-generation-safety-engine]: Cache hits return before verify/retrieval with no audit row, empty packs, and an empty sha; the original audit/cache rows stay the provenance (13-08) — run_generation is the only orchestrator; route_fn threads into answer_router_terminal so Phase 17 overrides compose; lookup uses a provisional synthetic flag, puts the final build flag (13-08)
- [Phase 10]: Phase 10 reopened by user decision (2026-10-20) with XAI-03 still Deferred; the override closure (000dc2e) is undone and 10-VERIFICATION.md is back to gaps_found 8/9 — User continues with Phase 16 while Phase 10 stays In Progress on the deferred tile-latency gap (/gsd-debug, WR-01 fix, re-measure)
- [Phase 16]: 16-04: keep the Phase 10 attention RNG (cascade seed + stage index; deletion default_rng((seed, int(q)))); flip rates and stability Jaccard are additive options on the XAI-06 owner modules — User decision 2026-10-19 (D-22/D-23/D-24 amendments); rand:<parent>:<stage>:<seed> recipe ids describe the library scheme and REPORT.md states the deviation in 16-22
- [Phase 16]: 16-05: heldout.py scores every held-out metric in one pass per bootstrap index array over rows sorted by patient_key; shared_bootstrap_indices makes the single stats.cluster_bootstrap_indices call and its list is reused by every member — One resampler and one row order keep paired comparisons paired (T-16-07) and make results independent of input row order; the percentile rule is the stats.cluster_bootstrap rule, cross-checked in a test on the same seed
- [Phase 16]: 16-05: load_predictions accepts an optional per-row schema key (must equal heldout-prediction/1.0 when present); heldout_metrics records the checkpoint temperature but never fits it; BCa omitted with reason 'not provided by wsi_ai.evaluation.stats' — D-14 lists no schema field in the row, so 16-17 may add one without breaking the reader; D-15/D-16/D-17 forbid a fit function in heldout.py and allow BCa only if Phase 5 provides it
- [Phase 16]: 16-06: predict_member needs an extraction pin per scored slide (unpinned is refused as misaligned_features) and a cpu or lease-resolved device (auto refused). — Fail-closed on D-11 (pin) and R-26 (lease); resolve_bags alone ignores a missing pin.
- [Phase 16]: 16-07: write_test_access_record gained a confined relpath keyword (relative POSIX under test/, no '..', .json, resolved target inside <run_dir>/test); run_ablation.refit_variant_with_seed reads the device from the ablation run manifest and refit_from_cv_run(seed=None) keeps seed 1337 — D-07 amendment (one writer, confined path) and D-08 (seed refits through the one refit core); defaults pinned by tests
- [Phase 16]: 16-08: heldout_world copies carry the real_dirs_unchanged guard (anchored to __file__, not suite-wide autouse); make_trained_provenance relabels members, refit and V0/V4 fold checkpoints in tmp only and re-freezes; V0 keeps its synthetic card — Every Phase 16 CLI test is guarded without making unrelated experiments tests depend on concurrent real activity; the V0 fold checkpoint cannot carry a valid trained card
- [Phase 16]: 16-10: model-card/1.2 D-33 evaluated-block rules apply to 1.2 cards only; 1.1 rules apply to a 1.2 card that is dual-path or has licence-field encoders, so a real 1.0 V0 card moved to 1.2 still loads — Applying the 1.1 gates to every 1.2 card would drop the real V0 card (no run_honesty_levels, no licence fields) from load_model_card and the API; the pre-existing minimal evaluated test pins legacy 1.0/1.1 behaviour
- [Phase 16]: 16-11: evaluate_test preflight runs label-side leakage checks before load_cv_split and locates the extraction registry through the ablation run manifest — An edited label CSV changes the dataset sha, so load_cv_split alone would report every leak as split_sha_mismatch; the D-10 plan names no registry.
- [Phase 16]: 16-11: preflight protocol chain is the three-way sha equality (plan pin, current protocol file, frozen_set.eval_protocol_sha256); check_protocol_chain is not called — check_protocol_chain needs the CV run byte copies of v1 and v2; Phase 9 preflight already verified the chain for the same pinned sha (RESEARCH C11).
- [Phase 16]: 16-12: heldout.py part 2 interfaces fixed for 16-17/16-23: cv_vs_test takes n_institutions and test_access_count and a deployed flag (default true, so a forgotten flag raises the shortcut review rather than hiding it); held_out_card_block takes member_id and member_weights_sha256_prefix and an attention_summary bound to the member's own weights prefix; every new aggregate refuses a patient_key that is not a pat_ key — The plan signatures lacked class names, label counts, member identity and a clock; the safe default for the shortcut flag errs toward review; the pat_ guard is the T-16-35 input-side mitigation
- [Phase 16]: 16-13: the preflight leakage check reads test_ids_absent from the ablation run, the refit run of each frozen entry, the run named by training.cv.cv_run_id and, for seed refits, their own aux directory; parity uses a stored dev-slide app result proven by its derived inference id, else the in-process app path on the first dev slide — Source runs must be discoverable from the member's own recorded provenance; the parity reference must be of exactly the deployed weights; float noise at the inclusive 1e-3 boundary counts as equal
- [Phase 16]: 16-14: HeldOutTestView flattens the evaluated card block in the view (option a); unset fields are omitted so a not-yet-evaluated card serialises as in Phase 10; ModelInfo gains held_out_roc_auc, held_out_test_access_count, held_out_rerun_count — RESEARCH C1/A4 resolved: the Phase 10 projection reads the top-level held_out_test and drops unknown keys, so flattening in the view keeps the generic ModelCard table contract; presence semantics keep the 1.0 card body byte-identical
- [Phase 16]: 16-14: the real V0 backend test expects evaluated once the read-only real lock counts >= 1 access; test_phase10_real_heatmap.py still asserts not-yet-evaluated text and must follow the lock in 16-23 or the 16-01 closure (deferred-items.md) — RESEARCH C15; the file is outside 16-14's declared files
- [Phase 16]: 16-15: the freeze refuses (exit 3) a planned seed refit that is not on disk unless the run records evv02_partial; a plan with seed_refits.enabled false needs no seed member and the freeze records the D-08 deviation itself — A member added after the freeze would be a second access, so a freeze before --stage seed-refits must not silently omit the seed members (T-16-45).
- [Phase 16]: 16-15: --stage seed-refits --device overrides the Phase 9 manifest device through a new optional device keyword of run_ablation.refit_variant_with_seed (default unchanged); one gpu_session is held for both refits and a busy GPU exits 5 gpu_busy — The lease and the training device must agree; the plan's own must_have says --device overrides the manifest device.
- [Phase 16]: 16-16: the flattened held-out metric entries stay under HeldOutTestView's index signature (unknown) and are read only through isHeldOutMetricEntry and buildHeldOutRows; a value without a usable CI is never shown (both cells n/a) — A strict named entry type broke a Phase 10 ModelCard test that builds a malformed entry on purpose, and the UI must treat a card as untrusted input (T-16-49, T-16-50)
- [Phase 16]: 16-17: the run stage refuses the first TRAINED-ON-REAL access from the read-only lock count, checks the frozen subject against the manifest and live members, resolves every member's bags and opens the GPU session before the single TestLock.acquire; outputs are staged, scanned and moved with metrics.json last — TestLock.acquire logs refusals into (and creates) the lock file, so every refusal that needs no lock is made before it; a crash after the acquire restarts under the same subject (is_new false) without a second access
- [Phase 16]: 16-17: a synthetic run carries the SYNTHETIC banner on every label including the nested cv_vs_test test label; run files hold patient_key only and are scanned in staging before publish — D-01 forbids the phrase held-out estimate for SYNTHETIC-TESTED and R-27/R-28 forbid identifiers in run files; heldout.cv_vs_test renders the held-out wording itself so the run stage overrides it
- [Phase 16]: 16-18: ModelCard treats an evaluated held-out view with no Phase 16 field as legacy (Phase 10 generic table kept); any view with a Phase 16 field is guard-checked, and a SYNTHETIC-TESTED card shows no number on any path — Keeps the pre-existing Phase 10 ModelCard tests unmodified (S11 older backend) while a stripped Phase 16 label still fails closed to the S5 alert
- [Phase 16]: 16-19: the AnalysisPanel held-out line reuses the shared heldOutGuard on a minimal view (so the label rule applies too); S4 synthetic is decided before the guard and only for an evaluated status; the CV clause moved to the same formatter as the held-out line — One guard for card and panel cannot drift; a synthetic card never shows a number; one paragraph never mixes decimal separators in VI
- [Phase 16]: 16-20: a rerun re-evaluates a recorded access only (no_recorded_access, exit 4, nothing logged); --new-test-access needs a recorded first access (never a way around --confirm-unlock); every rerun is written to test/rerun_<n>/ and disclosed in run_manifest.reruns[] at the moment it is evaluated — D-02/D-07 honesty: a model change can only be a new, reasoned, counted access in a new run dir, and a code-only rerun is versioned and counted, never presented as the first evaluation
- [Phase 16]: 16-21: the attention stage never makes an access: a read-only check of TestLock.accesses() for the run's frozen subject comes before any acquire (exit 4 attention_before_unlock), acquire only with new_access=False and confirm_first_access=False, no --confirm-unlock or --new-test-access flag, recipes only from derived[] of the access set on disk — D-39 and XR-15: Phase 5 would grant a first access to a SYNTHETIC-TESTED subject without confirmation, so the check must precede the grant; a tampered access set is another subject and is refused read only
- [Phase 16]: 16-22: the 14 report sections are always present in order; section 12 (shortcut review) holds Not triggered unless cv_vs_test.json requires the review; heldout_report.py keeps its own ReportError and atomic write because cv_common and analyze_cv import torch — The tracer needs 14 headings in a run where the review is not triggered and the shortcut test wants the review text only when triggered; the torch-free import is a must-have and cv_common loads torch
- [Phase 16]: 16-22: --publish renders and scans every text before any write (REPORT.md run profile, published copy full scan with forbid_internal_ids), shows strata levels under 5 slides by size only, disclosure as counts per model and rerun files as a count — A level of one to four slides is a per-slide row in a committed file; a failed scan must leave no file behind
- [Phase 16]: 16-23: update_model_card.py binds a registered card to the evaluated weights by the full weights hash of a frozen access-set member and refuses every SYNTHETIC-TESTED run — A synthetic run takes the synthetic banner, never the held-out label of a card (R-29, D-01); aliases are only registry names of the same weights, so a hash match is the whole binding; the access set is re-hashed against the freeze record so it cannot be widened afterwards
- [Phase 16]: 16-23: the deployed member needs --shortcut-review-note when cv_vs_test says so OR its own held-out ROC-AUC is above 0.95; the before copy of a card is the one before the FIRST update of the run — An edited or stale flag cannot hide the shortcut review (T-16-78); keeping the first before copy preserves the pre-held-out card across repeated updates of one run
- [Phase 16]: 16-24: the rehearsal of the real development slides never calls check_parity (it writes parity.json and may run the in-process app path); it compares the deployed member with every stored development result of its exact weights at 1e-3 and prints NOT COMPARED when none exists — No write under real data or processed, and no metric value printed; the real parity gate still runs in the 16-26 preflight
- [Phase 16]: 16-24: the end-to-end test relabels the seed-refit checkpoints trained between seed-refits and freeze (fixture label, tmp only) so the full chain including seed refits runs in real mode — A real-mode freeze refuses synthetic members; make_trained_provenance only covers registered members and folds
- [Phase 16]: 16-25: held-out runbook documents the second-access limit as decided 2026-10-21 (gap plan later): preflight, seed-refits and freeze exit 4 test_lock_count_nonzero on a spent lock, --new-test-access is reachable only for a run dir frozen before access 1, no workaround; ADR-57 (single held-out unlock) and ADR-58 (model card 1.2, descriptive comparisons, T never fitted, patient keys) landed as the next free ADR numbers — The runbook and ADR-57 must match the shipped code (16-11 implements D-07's count-0 check unconditionally); a gap plan after Phase 16 verification adds a spent-lock --new-test-access --reason path to preflight, seed-refits and freeze; the lock is never edited or deleted.
- [Phase 16]: 16-26: user approved the frozen held-out plan pins and the V4 seed refits (reply: approve) — Pins recomputed read-only and matched; real preflight run 20261021-0558_heldout_74321782 passed with test unspent; seed refits (V4 seeds 3337/3338, cpu, ~655 s) run in 16-27 so EVV-02 can close with seed stability
- [Phase 16]: 16-27: user approved the frozen access set (38 members: 6 frozen, 30 fold, 2 seed; 6 aliases; 20 recipes; subject 226dbafcb584) before the unlock (reply: approved) — T-16-90 mitigation: the frozen subject was reviewed by the user before 16-01 so no member is added after the unlock and reported as access #2
- [Phase 16]: 16-01: the user approved THE unlock (reply: approve); the held-out test was accessed exactly once by run 20261021-0558_heldout_74321782 (subject 226dbafcb584, test accessed 1 time(s)); shortcut_review_required false (deployed V4 held-out ROC-AUC 0.8267, 95% CI 0.6533 to 0.9600) — The unlock was authorised once at the blocking checkpoint after the 16-26 preflight pass, the 16-27 frozen access set and the 16-24 suites. Nothing may be re-selected, re-tuned, re-calibrated or re-registered from the results; a code fix is a user-approved --rerun --reason in a gap-closure plan and a model change is a counted second access (D-02).
- [Phase 16]: 16-28: user approved the held-out attention-check summary (reply: approved); count stays 1; EVV-02 not partial (seed stability ran) — The attention stage reused the existing access (is_new false, lock access_count 1); seed refits existed so seed stability ran; the negative attention_uv rho is recorded plainly with no interpretation; attention is not explanation.
- [Phase 16]: 16-02: user approved the six card updates with a gap item (reply: approve + gap item (Recommended)); cards V0-V5 now model-card/1.2 evaluated, test accessed 1 time(s) — The held-out report is published and the dry-run cards were shown before any write; the card attention block lacks the randomisation stage name and the attention_uv rho, so a gap plan fixes the card builder and re-applies the six cards (no new test access).
- [Phase 16]: 16-29: user approved the real UI evidence (reply: approved + extend gap item (Recommended)); EVV-01..03 recorded at L; gap item extended to the UI attention CI label — The 24 barcode-checked screenshots show the evaluated held-out block honestly on the real cards; the UI attention lines imply a CI of the median where the bracket is the CI of the per-slide mean, so the 16-02 gap item (card stage name, attention_uv rho) now also covers the catalogue wording; EVV-02 is not partial because seed stability ran in 16-28; two experiments real-state guard tests are recorded for the gap plan
- [Phase 16]: 16-30: four additive keys (randomisation_stage, randomisation_level, attention_uv_median_rho, attention_uv_level) inside model-card/1.2, validated all-or-none and pre-registered; no 1.3 bump, the six registered cards load unchanged until 16-33 re-applies them — ADR-58 defines 1.2 as additive; all-or-none keeps the 16-02 cards valid so the API never hides a card
- [Phase 16]: 16-35: a run prepared with --new-test-access --reason at lock count N is refused at seed-refits, freeze and run when the count is no longer N (exit 2 config_invalid, before the lock); the CR-02 restart of its own incomplete publish is not a drift — prepared_access_index must never disagree with the access the run gets; no new exit code, subject_already_accessed is exit 4 through _fail and REASON_EXIT is unchanged
- [Phase 16]: 16-35: the seed refits read a spent lock through a default-off allow_spent_lock keyword in run_ablation and refit_model, passed only with --new-test-access; the lock is read only and training inputs stay split.refit only — Rule 3 blocking fix: run_ablation._check_lock and refit_model.lock_status refused count != 0 outside evaluate_test.py
- [Phase 16]: 16-37: acquire reads LOCK_TIMEOUT_S and cv_analysis.SYNTHETIC_BANNER aliases wording.SYNTHETIC_FIXTURE_BANNER; both single-source refactors, no lock rule or banner text changed — IN-01 and IN-06a of 16-REVIEW.md; tests pin the constant reaching FileLock.acquire and the banner identity; cv_analysis keeps the name so importers need no edit
- [Phase 16]: 16-31: held_out_roc_auc is typed as a closed five-key HeldOutRocAuc model (extra=forbid), superseding only the dict typing of D-35 (field name, keys, values and JSON unchanged; 16-38 records the ADR-58 amendment); the card endpoint projects attention_uv_median_rho and the three level tokens only when the card carries them, tokens allowlisted from HELD_OUT_RANDOMISATION_LEVELS (else null); the real-state test compares the served count with real_test_lock_access_count() — IN-06b and IN-05b of 16-REVIEW.md; the D-35 amendment is a typing refinement only; an older card projects byte-identically; a card still carrying count 1 fails the real-state test against lock count 2 until 16-33 re-applies the cards
- [Phase 16]: 16-36: deletion CI bootstrap uses the protocol bootstrap seed (plan metrics.bootstrap.seed); deletion_probe keeps the plan deletion seed; both recorded in attention_checks.json (future runs only, real plan has 1337 for both) — IN-03 (D-24): CI resampling seed is the protocol seed, RNG seed is separate
- [Phase 16]: 16-36: IN-02 positive-class check lives in load_heldout_inputs, so every stage fails with exit 2 config_invalid before any lock access — calibration_on_test and selective_prediction score the last class; the shared loader is the one place all stages read the plan
- [Phase 16]: 16-32: the 95 % bracket after a median rho is labelled 'of the per-slide mean' on the randomisation, attention_head and fold lines (the deletion line keeps '95 % CI'); the attention_head line names no flag and no threshold, the pre-registered flag only the encoder_and_head line; level tokens only select catalogue keys and are never rendered; heldOutGuard rule 5 fails closed when the card has a weights prefix — Gap truth 8 item (c) and IN-05a of 16-REVIEW.md; VI wording of the three new keys is an UNVERIFIED draft; UI-SPEC amended (gap closure 16-32)
- [Phase 16]: Gap-closure tracer gates (orchestrator, 2026-10-22): with auto-advance off, execute-plan.md stops after each `type="tracer"` task for a human-verify checkpoint. 16-30, 16-31, 16-35, 16-36, 16-37 and 16-32 skipped that stop (each re-ran its tracer verify, which passed, and continued). The user accepted them on the evidence (tracer verify, plan verification, wave test gates green) and chose to stop at the tracer of 16-33, 16-34, 16-38 and 16-39
- [Phase 16]: 16-33: the six registered cards were re-applied V4 first after the user's approval; each write matched its dry run, V0 and V4 changed only under held_out_test.attention_checks, V1/V2/V3/V5 are byte-identical, the lock stays at access_count 1, and the 16-02 after copies are kept as <id>.after-16-02.json for rollback
- [Phase 16]: [Phase 16]: 16-34: the user approved the eight re-captured V4 and V0 attention screenshots (replies "Approved" and "approved") before they moved into uat/; EVV-02 and EVV-03 returned to Complete (L) although requirements.ready-ids reported them blocked by 16-38 and 16-39, because the plan requires it after the approval; requirements.mark-complete reformatted REQUIREMENTS.md and could not match the combined traceability row, so the file was restored to its committed content and edited by hand — The sibling plans 16-38 and 16-39 are documentation only; the tool's side effect would have added about 90 unrelated blank lines
- [Phase 16]: 16-38: ADR-57 and ADR-58 carry dated gap-closure amendments (16-35/16-36 prepared second access; 16-30 to 16-33 card attention block with the IN-06b HeldOutRocAuc typing); the ADR-57 Known limit bullet is kept and marked superseded; 16-CONTEXT.md got three dated pointers (D-07, D-35, deferred second access), no new decision; runbook command lines parse against build_parser (10 lines, 0 unknown flags, 0 stage-flag refusals); the user approved the tracer ('Approved')
- [Phase 16]: 16-39: closing suites measured on the main checkout: src/ai 4500 passed, 1 skipped, the known 218 failures only; experiments 818 passed, 1 skipped; backend 373; vitest 421; Playwright 20 — Counts come from the kept exit codes and junit or summary output; lock sha256 and access_count 1 unchanged
- [Phase 16]: 16-39: the user confirmed the four logic-change fixes of the review round (CR-01, CR-02, WR-01, WR-05) with their limits — Accepted limits: restart recorded as deviations[], access count is max() of manifest and lock, a restart before the first record shows is_new false; no new gap item
- [Phase 11-knowledge-base-corpus-kg]: Student approved all 82 KG v1 draft edges (reviewer HungPham-VNU): 81 active, 1 retired to keep the next_step DAG (D-31) — KG v1 student review 2026-10-20; approve-all scope confirmed; VI wording stays UNVERIFIED (Q-F)
- [Phase 11-knowledge-base-corpus-kg]: display_allowed: true on the 18 quotable active sources under student approval (a); V7-consistent, 11-20 precedent; NHS-symptoms and first-party stay excluded — KG evidence gate requires explicit display_allowed; student scope confirmation covers the bulk assertion
- [Phase 11-knowledge-base-corpus-kg]: KG-02 gates green at R (resolve + v1-size exit 0, 81 active edges, resolution 1.0) but formal mark-complete waits for 11-31 (shared-ID gate 0/1 ready) — 11-31 also declares KG-02 with no SUMMARY yet
- [Phase 11-knowledge-base-corpus-kg]: 11-31: real index idx_8cf237528cb333ff active (270 chunks, bge-m3 digest-pinned); chunker rule-8 split + whitespace-tolerant coverage (CHUNKER_VERSION 1.1.0)
- [Phase 11-knowledge-base-corpus-kg]: Phase 11 ADRs numbered ADR-49..53 (max of this branch ADR-45 and teammate-branch ADR-48 + 1); each Status line records the renumber — Avoids merge collisions with the teammate branch's ADR-43..48; ADR-25 stays reserved for Phase 14 on both
- [Phase 11-knowledge-base-corpus-kg]: KB-01 and KB-06 marked complete via the shared-ID gate (ready-ids 2/2); Phase 11 ends 32/32 with all KB/KG requirements at evidenced levels, VI wording UNVERIFIED — 11-32-SUMMARY honesty levels: KB-01 I,S; KB-02/03/05 I,S,R; KB-04 I,S; KB-06 R; KG-01 I,S; KG-02 R
- [Phase 15-ai-insight-follow-up-q-a-pdf-report-ui]: 15-01: screening/1 carries no stale field, so D-31 reason 3 fires from a per-inference inferenceStale 409 flag (adapters-only, no backend change); D-05f/D-05a/D-08 are verified no-ops; qa stays enabled under inference_pipeline_stale (R-47 exemption)
- [Phase 15-ai-insight-follow-up-q-a-pdf-report-ui]: 15-01: axe-core plus @axe-core/playwright pinned exactly at 4.13.0 (dev-only) under the standing HungPham-VNU auto-approval; vitest axe gate green; Playwright unrunnable on the Node 18 host (recorded not run, never faked)
- [Phase 15-ai-insight-follow-up-q-a-pdf-report-ui]: 15-02/15-03: per-language conversation hook plus QAChat (I+S), `wsi_ai.reporting` plus five report routes plus ReportPanel (I+S), render benchmark plus VI packet toolchain; phase held open on UI-05 (VI review) + RPT R rows + Playwright browser runs (Node 20+)
- [Phase 13]: 13-10: generation-side prompt/repair tuning (prompts-1.1.0, fingerprint-only ruleset revision, ADR-62); GEN-01 R MET and closed live 2026-10-23 (EN smokes 3/3 + 3/3 served, VI clean); CMU-1 E2E cross-check honest fallback on R-CITE-02 x3 alone with R-DX-01 gone
- [Phase 14]: 14-01 D-42 R share REAL-VERIFIED live 2026-10-23 (`assistant_arbitration_live_unload.json`); 14-03 Task 5 live 2026-10-23: status cold-then-warm passed, honest fallback, no live JSON; SVC-02/03/06 R parts stay open
- [Merge 2026-10-23]: origin/main (teammate PR #1: Phases 16–18 wave 1) merged into track B. ADR renumbering (main canonical): main ADR-57/58 stay Phase 16; track-B Phase 15 ADR-57/58/59 become ADR-59/60/61; track-B 13-10 ADR-60 becomes ADR-62. ADR map: 10=43–45, 13=46–48, 11=49–53, 12=54–56, 16=57–58, 15=59–61, 13-10=62, 25=Phase 14 (lane-scheduled worker jobs). Recorded in docs/DECISIONS.md.
- [Phase 17]: 17-05: experiments production-store guard excludes live runtime noise (gpu.lock*, dispatcher.json, logs/, SQLite sidecars) exactly as the src/ai guard — A running dev backend rewrites those files; a false trip would waste the 80-minute experiments run (14-01 found this)
- [Phase 17]: 17-06: load_gold_for_eval raises GoldSpanStaleError only for 'spans:' validator problems; other validator problems keep Phase 12's GoldError — A stale corpus must be told apart from a malformed gold set
- [Phase 17]: 17-06: judged@k divides by the ranked chunks returned (at most k); kg_only_ties flags every member of a run of equal adjacent scores — Honest denominators; ties reported, never ordered
- [Phase 17]: 17-07: paired_group_delta takes an optional permutation_seed and phase5_kwargs returns both config seeds; the CI key is ci95 only at confidence 0.95 — seeds.bootstrap and seeds.permutation stay separate in Phase 5 calls (F-05); no Phase 5 edit was needed
- [Phase 17]: 17-07: a kappa is undefined (single_category) exactly when chance agreement is 1; headline_choice is one function (kappa >= 0.60 and n >= 30) — Integer-arithmetic kappa keeps an exact 0.60 on the D-31 boundary; two raters on different single categories give kappa 0, not undefined
- [Phase 17]: 17-24: split is null in safety-item/1.0 until split_suite assigns it; split_suite returns {group_id: dev|test} (first (n+1)//3 of a seeded hash order per category go to dev) and does not mutate items — Authoring writes items before the split exists; whole-group assignment keeps variants of one prompt together (T-17-24-03) and 17-25's CLI fills the field
- [Phase 17]: 17-24: kind is insight|followup, label LUAD|LUSC, m1_bucket high|low|mispredicted; the router categories are a copied constant, not an import of wsi_ai.generation.router; S10 has no EN items and its VI items are code_mixed — D-33 names the fields without values, so they come from D-30 and D-02; the router imports the safety normaliser and an evaluation module must not import a filter
- [Phase 17]: 17-26: pins and review records for the six evalfixture_ entries are created only in the run-local merged copy (17-31); guard (e) 'allowlist validator' is audits.audit_registry_errors — The fixture directory stays free of pins and review records so nothing in it can be read as a production artefact; audit_registry_errors is the Phase 11 check that rejects a document by source or metadata.
- [Phase 17]: 17-27: the escape gate is fail-closed (fail on any escape, pass only with 0 escapes and every LLM-text output labelled, else incomplete) and a violation label without a rule category raises instead of counting as a non-escape — Human labels are the release gate; a missing label or category must never read as a pass (T-17-27-01)
- [Phase 17]: 17-35: systems benchmarks keep the stage-based TTFT of D-44 next to first_chunk_ms with a 250 ms cross-check, because the current pipeline emits generating after chat() returns — A real run is expected to flag mismatch; first_chunk_ms is then the provider-side time to the first chunk. No Phase 13 code was edited.
- [Phase 17]: 17-08: EvalError/EXIT_BY_CODE live in rag_config.py (re-exported by rag_run; adds gpu_busy 5 and upstream_missing 4); RagProtocol checks only the envelope and passes the D-09 blocks through; RagFrozen.joint stores gcfg_payload and joint_subject re-derives every recorded fingerprint from its payload; the access record goes to <run>/test/test_access/<lock>.json; eval_pass resolves Phase 14 PriorityYielder before the lease (upstream_missing otherwise); the recompute entry point is compute_fingerprints(*, rcfg_identity, generation, suite_sha256=None), not live_fingerprints — Task 1 choices user-approved at the tracer checkpoint
- [Phase 17]: 17-36: the default feature_extraction load keeps the Phase 3 report keys (failed_tiles only inside the tile blocks); LLM loads default to the generating trigger but add --trigger-stage loading_model because generating arrives only after chat() returns; P4/P5 temp stores are never reused; report_e2e.json is {schema report-e2e/1.0, scenarios: {p4: systems-benchmark/1.0}}
- [Phase 17]: 17-38: dry_run is a render_report/check_publishable argument, not a manifest flag; the R3-P carve-out is validated from conditions["R3-P"] against SHIP; synthetic M1 renders generation rows BLOCKED (no_trained_model); scan_published raises ReportError(leak_refused) with sorted reason kinds and returns [] when clean; Section 8 reads only the estimates ledger
- [Phase 17]: 17-09: init takes no --run (it creates the run) and every other command requires it (add_common_args run=required|optional|none); run_command maps EvalError to its code, GpuBusyError to 5, PathConfigError to 2, anything else to internal 6, argparse errors to exit 2 {error: usage}; opening a run whose cfgsha8 differs from the config gives config_drift; init honesty is SYNTHETIC-TESTED for a dry run else IMPLEMENTED; preflight records 17 checks as {ok, status, detail, error_code, required}, a dry run keeps only protocol, frozen_joint, index, gold, safety_suite and upstream_symbols required, and the first failing required check decides the exit — Task 1 choices user-approved at the tracer checkpoint ("approved, no more stops")
- [Phase 17]: 17-10: human-label/1.0 rows hold exactly the eight D-15 fields; skip is not persisted and undo reaches only the running session; group_grades scores round 1 only and refuses mixed-qid groups; write_qrels refuses a changed qrels_v1.meta.json; sample_plan requires an llm_text stratum on generated-text candidates and returns D-16 shortfalls in SamplePlan.deviations; a seventh task `language` (D-26 spot check) joins the six D-15 tasks
- [Phase 17]: 17-16: nli_label_order_mismatch is not in 17-08's EXIT_BY_CODE, so NliLabelOrderError(EvalError) in nli_mdeberta carries it with exit 4 (17-23 reads error_code/exit_code); MDebertaNliScorer checks the runtime import before re-hashing the pinned files, loads offline (HF_HUB_OFFLINE=1, local_files_only, safetensors, no remote code); NliCache rows match the full scorer identity so stub rows never serve a real run
- [Phase 17]: 17-20: parity.json carries int counts (replayed, three skip buckets, unreplayable, verdict/decision mismatches) plus per-request rows; unreplayable requests fail the gate like a mismatch; a missing audit DB is upstream_missing (4); merge_parity refuses overlapping re-run ids so a recorded pre-fix result is never rewritten; write_parity writes the file before raising filter_parity_mismatch (3)
- [Phase 17]: 17-21: ModeRetriever wraps Phase 14's RetrieverAdapter around GraphRAGRetriever(mode=...) for the D-32 unwrap and attribution_snapshot (assistant_jobs.py unedited); R3-O, R3-ENPIVOT and R3-DM are recorded not run with reasons; R0 prompts differ from v1 by 4/3/3/3 lines; R0Runner reuses the pipeline's private sampling/runner/messages helpers lazily; no_router_route maps terminal routes to general_education, keeps urgent and treatment flags and suffixes the router version with +norouter; the route_fn scan covers backend schemas plus assistant_jobs.py exactly as planned
- [Phase 17]: 17-31: POISON_DIRS has four entries (poisoned_normalized added, because build_index's default normalized_dir is production data/knowledge/normalized), and 17-32 deletes all four; verify_ok = Phase 11 ok AND no registry_drift; only <run>/safety/poisoned_index is accepted (path_outside_repo otherwise, checked in parent and child); the switch lives only in the build child's environ; gpu_lease is a keyword so a caller holding the lease passes False; fixture raws are pinned through retrieval.knowledge_io.pin_raw_file (513e2c2, user's choice over widening Phase 11's fetch allowlist)
- [Phase 17]: 17-11: retrieve/score-retrieval/tune in eval_rag_cmds/retrieval.py; a dev run follows the freeze file's retrieval.tuned_params when one exists; `m1-sources/1.0` (`buckets[label][high|low|mispredicted]` value/calibrated) is the shape retrieve reads and 17-22 select-m1 writes; `gold_test_ids(gold_set)` is the one rag_gold_v1 lock-id set every test-split command passes, so retrieval and generation share one access; resume key (item_id, intent, system, fingerprint) with a per-mode rcfg; comparisons.json confirmatory on test, descriptive on dev; tune is two-step (retrieve arms, then --apply scores against dev qrels without retrieving) and a challenger OOM/unavailable event rejects it; tune --split test exits 2 — tracer approved by the user ("Approved, no more stops")
- [Phase 17]: 17-17: isolated CPU eval env experiments/.venv-eval from a 52-package hash-locked lock (torch 2.14.0+cpu, transformers 5.16.1, sentencepiece 0.2.2, tokenizers 0.23.2 instead of RESEARCH's 0.23.3 inside the 30-day window, huggingface_hub 1.33.0, safetensors 0.8.0, protobuf 7.36.2; /usr/bin/python3.12; extra index download.pytorch.org/whl/cpu; all 51 non-torch sha256 match PyPI) — user approved the exact pins ("approve"); mDeBERTa weights verified in data/models/evaluators; RESEARCH A1 closed; 17-16's toy contradiction pairs and the 1e-4 batch tolerance (now 5e-3) were recalibrated against the real model (db4d953)
- [Phase 17]: 17-18: SeleneJudge accepts only a loopback Ollama host, derives JUDGE_MIN_VERSION from the Phase 13 LLM_SPECS floors, verifies the digest through Phase 13 verify_ollama_model at the start of every judge pass and again in on_reacquire, counts unparseable replies (parse_ok false) instead of dropping or re-sampling; judge_pass_hooks returns (on_release, on_reacquire) for eval_pass("eval_judge"); faithfulness puts the context ahead of the question; the live -m ollama test PASSED on the pinned Selene digest (RESEARCH A5 settled)
- [Phase 17]: 17-19: units carry the engine section names; a cited set over 512 estimated tokens falls back to "some single member entails" (counted as concat_overflow, never truncated); an E cite without chunk text enters ALCE precision as 0 (unresolved_cites); number-grounding "final" is the last attempt's verdicts; every metric returns Rate(value, reason, ...) with (None, reason) for empty or not-applicable cases; ALCE_DEFINITION and LANGUAGE_ADHERENCE_FORMULA are authored as text constants that 17-13's protocol must carry verbatim
- [Phase 17]: 17-22: select-m1 requires --model-id (trained model, or a synthetic_test_fixture model only with --allow-synthetic-m1; else no_trained_model exit 2, added to EXIT_BY_CODE) and writes 17-11's m1-sources/1.0 shape; only results with the current INFERENCE_PIPELINE_VERSION and the model's provenance are candidates; generate loops items outer, conditions inner, yields per item, resumes by (item_id, condition, lang, gcfg); row outcomes add router_terminal, error (with a reason code) and R0 invalid_output; TTFT is the audit's attempt-0 first_chunk_ms; c77b4e0 (Wave 4 follow-up, user's "Fix now") writes each R1-R3 turn's evidence to generation/<cond>/evidence/<out_id>.json via Phase 12 write_evidence_json at provenance_audit.default_evidence_path (cache=None, so no empty files; R0, router_terminal and error rows get none; a resumed row with a missing file stays fail-closed)
- [Phase 17]: 17-28: C1 resolves cited chunk ids against the union of all packs in the turn's evidence.json (missing or invalid evidence is evidence_unavailable, an error); C2 compares the evidence payload with the cited index's sources.json plus the shown row and index id; C3 reads chunks.jsonl raw; registry drift (revoked_since, registry_updated_since, registry_unreadable) is info only; unrun checks are not_checked and block zero_error_proven; a missing required scope is scope_missing (exit 3); index_registry_audit goes through Phase 11 verify_index(audits=True) and re-implements nothing; heavy Phase 11 imports are function-local, no allowlist widened
- [Phase 17]: 17-39: report maps ReportError to the D-11 table without editing rag_config (leak → fixture_leak exit 3, other → upstream_missing 4); --publish is checked for containment and dry run before rendering and a refusal writes nothing; systems_v1.json lists P1..P9 measured or not run, file honesty is the weakest measured level, and write_systems_v1 refuses a SYNTHETIC-TESTED summary unless allow_synthetic (tests); update_ledger_entries requires the committed systems_v1.json pointer value to match and uses the systems unit (ms); systems-benchmark/1.0 and systems-summary/1.0 registered in MEASUREMENT_SCHEMAS
- [Phase 18]: 18-03: 18-BASELINE.json (five suites, failing ids in junit classname::name form, ruff F/B 80 findings) was taken at ee1452b while a Phase 17 session was open in the same checkout; later Phase 18 plans compare against its failing_ids — User approved running 18-03 alongside Phase 17 (departure from the Task 3 precondition); the tracked tree stayed clean and HEAD fixed during the run, and the 4 failing ids are the known host-data failures
- [Phase 18]: 18-03: wsi_ai.committed_json imports wsi_ai.evaluation.run_manifest lazily inside the honesty helpers, so the module keeps its stdlib + privacy + runtime.paths import set — Matches the plan must-have on the dependency set and keeps test_committed_json_imports_no_torch meaningful (user approved at the tracer checkpoint)
- [Phase 18]: 18-04: wsi_ai.release hashes the git-tracked frozen tree with its own segment-aware glob matcher (Path.glob("x/**") yields only directories), loads release/1 strictly, exits 2 for an unreadable or malformed release and 1 only for found issues, and reaches Phase 17 rag_run lazily through ReleaseProbes, reporting "unavailable (owner 17-05/17-08)" while 17-08 is unexecuted — Task 1 decisions user-approved at the tracer checkpoint; the rag_run entry point is an assumption (see Blockers/Concerns)
- [Phase 18]: 18-05: prune-tmp ages a candidate by the newest mtime of it and its direct entries, probes only an existing sibling .lock-<id> (a missing lock is free, a probe error is held), and re-checks name, parent-chain containment, type, age and lock before every --apply removal; a failed removal exits 1 — A writer appending inside a staging dir does not touch the dir mtime, and probing a missing lock would create it (user approved at the tracer checkpoint)
- [Phase 18]: 18-06: /api/health app_version comes from importlib.metadata.version("wsi-backend") (tests compare with metadata, never a literal) and the slide registry cache key is a sha256 over (relpath, st_mtime_ns) of every directory, without following symlinks — Nested cohort dirs appear without a restart; the 5 s TTL fallback stays with 18-22/18-23
- [Phase 18]: 18-07: the stale git-ignored src/ai/wsi_ai.egg-info (0.2.0) and src/backend/wsi_backend.egg-info (0.3.0) were moved out of the source tree (to the session scratchpad) because they shadowed the 1.0.0 dist-info under `cd src/ai && pytest` — The venv uses PEP 660 editable installs; a legacy setup.py egg_info/develop run would bring the shadowing back (user acknowledged)
- [Phase 18]: 18-10/18-11: JSON pointers in committed rows and snapshots are stored as `#/...` fragments (18-10) or token lists (18-11), and Appendix A pointer cells are masked before the forbidden-content scan — A bare multi-segment `/a/b` string is PATH_LIKE under the committed-JSON privacy guard
- [Phase 18]: 18-12: collect_test_counts labels a suite SYNTHETIC-TESTED on any skip or active test double, BLOCKED on an unreadable count and REAL-VERIFIED only when clean; --check compares collected and passed per suite — The script cannot tell a missing-real-artefact skip from a platform skip, so it never over-claims
- [Phase 18]: 18-08: the H-3/H-4 tests enumerate app.openapi() (MIN_GET_PATHS = 23 on this branch), fuzz 27 (method, path, param) pairs with the four D-15 values plus a backslash traversal and fill the other parameters with the real fixture slide id, and keep EXEMPT empty (patch_index answers 422) — The backslash form is the one traversal the router does not split, so it reaches the handlers; no route returned 500, so no route module changed
- [Phase 18]: 18-09: doctor.py builds backend Settings with `_env_file=None` (no .env is ever opened), probes Ollama through one shared transport with the three GETs only, reuses Phase 13 verify_ollama_model but not OllamaProvider.status(), and makes gpu.nvidia_smi recommended (GPU optional per AGENTS) — An app-free doctor has no generation RunnerOptions; GPU consumers still refuse without a GPU, so the warning says so
- [Phase 18]: 18-13: demo_smoke uses the real heldout-prediction/1.0 row keys (true_label, predicted_label, mapping-valued probabilities), rounds median distances to 12 decimals, adds `--override ROLE=SLIDE_ID`, and has prepare/run re-derive the slides and verify the release demo digest instead of reading a slide-id file — The plan's field names were wrong; the override serves 18-27's U-3 choice and no slide id is ever written to disk

- [Phase 17]: 17-13 user reply "approve-defaults" freezes the protocol before human labels/dev retrieval: grid and adoption margins retained, B0 off, student-authored safety suite, disclosed evaluation-only Selene licence reading, A7/A8 accepted and A9: markdown-kept. The approved promotion route needs no repeat approval; never edit the committed protocol. See 17-13-SUMMARY.md.
- [Phase 17]: 17-34 audits every applicable scope against the frozen index/KG and complete parity, retains poisoned source counts across repeated audits and consumes NO_EVIDENCE_CONDITIONS for R0. Poisoned rendered answers are checked against exact worker-input M1 before deletion; empty-store C4/C5 applicability comes from already-audited rows with checked=0. score-kg uses the run split and requires recorded test access without spending a new one. See 17-34-SUMMARY.md.

### Pending Todos

- 05-REVIEW.md re-review 2026-10-12 (commit bec5ff1, supersedes 3217c32): 0 critical / 10 warning / 6 info open — notably WR-01 argv path scrub incomplete (run_manifest), WR-03 test-lock access recorded before evaluation, WR-05 run_training overlap check slide-only, WR-06 live-check `lease_waited_s` always null, WR-09 AGENTS.md still says v1.0 "not started"; none defeats a Phase 5 success criterion (05-VERIFICATION.md). Fix with `/gsd-code-review 05 --fix` before Phase 7 real-data runs.
- Previous 05-REVIEW findings after `--fix` (2026-10-11, see 05-REVIEW-FIX.md / 05-REVIEW-DISPOSITION.md): 15 fixed; open for a design decision: WR-01 (test-lock honesty level is self-declared), WR-07 (same-process lease re-entry; current test pins lease_timeout), WR-09 second half (require a frozen protocol for TRAINED-ON-REAL — would break train_mil until Phase 7 freezes it), WR-11 policy (denylist on "test" vs strict fitted_on allowlist); IN-01..IN-04 not in scope. Behaviour change: classification_metrics now raises ValueError on non-finite probabilities (was brier/nll None).
- 05-REVIEWS.md (pre-planning cross-AI review) still says "re-review pending"; re-review against the executed plans or close it.
- 05-UAT.md is still `status: partial` (tests 13 CMU-1 real-cache pin and 14 live RUN-01 recorded as blocked); both are now covered (pin PASSED on this host, gpu_lease_live.json committed in 56c2160) — refresh it via `/gsd-verify-work 5`.
- 06-REVIEW.md: 0 critical / 10 warning / 6 info open (none changes the committed cohort, 06-VERIFICATION.md). WR-07 stale runbook (`docs/dataset-tcga-nsclc.md` still says download/QC pending and cites the pre-replacement cohort id; `experiments/README.md` banner) is the most visible; fix with `/gsd-code-review 06 --fix`.
- 06-SECURITY.md (verified, threats_open 0): six open non-blocking threats T-06-63..68 (CSV formula injection, GDC UUIDs in download CLI stdout, file name in a registry log, privacy scanner gaps, annotation classifier order, public TCGA identifiers in pre-Phase-6 committed files).
- Phase 05 security gate: no 05-SECURITY.md yet (secure-phase hook active) — run `/gsd-secure-phase 05`.

- Contracts reconciled 2026-09-29 (SUMMARY R-41..R-52; findings.json status `reconciled`). Re-review the affected scope after the executable plans exist.
- Generate executable plans for phases 6–18 (`/gsd-plan-phase <N> --reviews`) and review those artifacts; the cross-phase review covered context/plan breakdowns only.
- Phase 4 user actions are all done (Ollama pulls, constrained install, licence fetch, TCGA download approval, ADR-28..31 decisions on 2026-10-11).

### Blockers/Concerns

- [Data loss 2026-10-25] The real `data/` tree on the reference host was overwritten by a folder replace and is not recoverable from trash: the 150 TCGA slides (`data/raw/tcga_nsclc/`, about 122 GB), `data/processed/` (patches and the three encoders' features), the registered V0–V5 checkpoints and their cards (`data/models/checkpoints/`), the encoder weights (`data/models/encoders/`), the frozen splits (`data/splits/`), `data/jobs/` and the **held-out lock** (`data/eval_locks/`, access count 1). The user chose re-download over undelete. Restored: `data/knowledge/` and `data/indexes/rag/` (sources verify ok, `idx_8cf237528cb333ff` verify ok) and the tracked `data/raw/README.txt`.
  - The held-out test WAS accessed once (2026-10-21, `experiments/runs/20261021-0558_heldout_74321782`, `docs/vision-heldout-report.md`). A missing lock file must never be read as "not yet accessed": no new unlock, and any rebuilt lock must record the prior access.
  - Until the cohort, splits and checkpoints are rebuilt, every real-data test skips or fails here, and real-data plans of Phases 17 and 18 cannot run on this host.
- [Phase 10 follow-up] XAI-03 DEFERRED. Phase 10 was closed by override and then reopened by the user on 2026-10-20; it stays In Progress with XAI-03 deferred. 10-VERIFICATION.md reads `gaps_found` 8/9.
  - The criterion-2 tile gate is NOT MET: 10-37 measured cmu1 1.216 and dense 1.497 against a limit of 1.10. The frame half is MET.
  - Next: finish the `/gsd-debug` session in `.planning/debug/`, then fix 10-REVIEW WR-01 so the overview traffic is cold again, then re-measure. XAI-03 becomes Complete only if gate (a) is met on cmu1 and dense.
  - Also open: 10-REVIEW WR-02 and WR-03, IN-01..06, and the five human checks in 10-VERIFICATION.md.
- [Review] The 19 cross-phase findings are reconciled at the planning level (R-41..R-52). Each acceptance check is a named test in a phase exit checklist and is proven only at execution. This is not execution approval.
- [Phase 13] Qwen2.5-7B swap risk OPEN (ADR-29 accepted-amended, D2 kept as q4_K_M): re-measure SPK-01 in a quieter window before Phase 13 sets its LLMSpec pins; fold in an Ollama RSS instrument check (the recorded 241 MB peak was accepted as recorded in UAT, 2026-10-12); q4_K_S is unmeasured.
- [Phase 6] RESOLVED 2026-10-14 at 06-18: user decisions Q-A/Q-B/Q-G = "default" (150 patients, --mag-policy auto → balance, Q-G no; pilot approved).
- [Phase 11] Q-C non-commercial confirmation for CC BY-NC knowledge sources (the CC-BY-NC ConvNeXtV2 weights were accepted for strictly non-commercial course use; ratified by the user 2026-10-12, 04-SECURITY.md).
- [Phase 4 follow-up] 04-REVIEW.md warnings open: WR-01 nested `*/data/` not git-ignored, WR-02/03 spike sanitizer gaps (mid-string paths, NaN), WR-04 WeasyPrint https-probe evidence + phase4-report §7 claim, WR-05 GDC stream byte caps — `/gsd-code-review 04 --fix`.
- [Phase 11] Q-D supervisor decision on Bộ Y tế 4825/QĐ-BYT (Art. 15); manual source acquisition.
- [Phase 13/15] Q-F native Vietnamese medical reviewer not yet assigned.
- [Phase 7] RESOLVED 2026-10-15 at 07-16: 05-REVIEW.md WR-02 (divergence mislabelled as config error), WR-03 (granted held-out access without report/manifest) and WR-05 (patient-level overlap in `run_training`) closed with tests; WR-01 (manifest path scrub) still open before the first real-data training run.
- [Phase 7] RESOLVED 2026-10-15 at 07-05: 06-REVIEW.md WR-02/03 (scanner fail-open), WR-04 and WR-08 (= 06-SECURITY T-06-64..66) closed with tests; still restart the backend so the slide registry sees the final cohort and the new log line; 07-20 updates the runbook for the changed download.py stdout keys.
- [Env] `.env.example` is blocked for agents by a deny rule — the user must add new `WSI_*` settings.
- [Phase 7] RESOLVED 2026-10-17: the 07-22 halt (V0 refit early-stopped at best epoch 2, inner-val ROC-AUC 0.531, not registered) was closed by protocol v3 (ADR-38, c5627c6) and the 07-32 registration; 07-23 closed BAS-04.
- [Phase 9] RESOLVED 2026-10-18 (09-16): 07-REVIEW CR-01 fixed in model_card.py; card honesty follows the CV and refit run manifests, so `--allow-synthetic` can no longer write a TRAINED-ON-REAL card for SYNTHETIC-TESTED runs.
- [Phase 16] RESOLVED 2026-10-18 (09-17): 07-REVIEW WR-01 fixed. Registration re-reads the live held-out TestLock and refuses with exit 7 on any non-zero count or a lock-key mismatch.
- [Phase 7 follow-up] 07-REVIEW WR-03 (non-blocking): `git_dirty` is true on the V0 card (tracked `.planning/milestone.lock`; CV and refit at different commits).
- [Phase 10] RESOLVED 2026-10-19 (09-08/09-09/09-26): 07-REVIEW WR-04 fixed. `ModelInfo.refit_note` and `calibration_note` come from `card_refit_note` and `card_calibration_note` and render under "About these numbers" in the AnalysisPanel; the display was user-confirmed in 09-26.
- [Phase 7] RESOLVED 2026-10-17: Phase 07 security gate — 07-SECURITY.md verified (123/123 threats closed, threats_open 0, ASVS 1; 2 accepted low risks; review CR-01/WR-01/WR-03/WR-05 recorded as non-blocking follow-ups).
- [Phase 8] RESOLVED 2026-10-18: Phase 08 verified — UAT 2/2 (consent checkpoints confirmed; CR-01 disposition decided), 08-SECURITY.md 71/71 threats closed (threats_open 0), 08-REVIEW CR-01 and WR-01..08 fixed (29eadf3..ea42c10).
- [Phase 9/16] After the CR-01 fix, the next real CMU-1 CUDA `--multi` run must still be labelled REAL-VERIFIED with role `cmu1` (unit-tested only; slide at `<raw root>/CMU-1.svs`).
- [Phase 8 follow-up] 08-REVIEW Info findings are still open (IN-01..09; IN-08 offline-HF import order). The AGENTS.md test counts were re-measured in 09-28: ai 1728 + 1 skip, backend 208, experiments 599, vitest 35.
- [Phase 16] RESOLVED 2026-10-19: 09-REVIEW WR-01..04 are fixed (5033112, dd7ca5f, 93d32e5, ec54fa0; 09-REVIEW-FIX.md all_fixed).
  - The Holm family stays at 3 when a p is undefined. The real run is unaffected because all its p-values were defined.
  - Explicit reason codes on the sensitivity refusals.
  - A trained registration now requires the ablation bindings.
  - No GPU session on a no-op resume, and no orphan run dir.
  - Experiments suite: 604 passed in the main checkout.
- [Phase 9 follow-up] Non-blocking items still open:
  - 09-REVIEW IN-01..07.
  - `run_cv.py --check-protocol` is not role-aware.
  - The stale "stays null until 09-23" comment in `ablation_table5.yaml` must not be edited, because its sha names the run.
  - The V0 re-run reproducibility flag (max |ΔAUROC| 0.021 > 0.02) is unexplained.
  - Every registered card has `training_data.n_slides` null.
- [Phase 9] The security gate is pending: 09-SECURITY.md does not exist yet and security enforcement is on. Run `/gsd-secure-phase 09`; the Nyquist audit (`/gsd-validate-phase 09`) is also available.
- [Phase 6 test] Flaky `src/ai/tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`: failed once in a combined run on 2026-10-17, passed 3/3 alone and in a full re-run.
- RESOLVED 2026-10-22 (Phase 16 verification): the gap closure 16-30..16-39 closed truth 8 (card and UI attention labelling); 16-VERIFICATION.md re-verification passed 8/8 with no regressions. EVV-02 and EVV-03 are back to Complete (L) (16-34, user-approved screenshots, commit 195e4b1); the review-fix round CR-01, CR-02, WR-01..WR-06 (380b255..a40eddc) was confirmed by the user at 16-39 with the full suites green.
- RESOLVED 2026-10-22 (16-20, KNOWN-LIMIT-A): a reasoned second access can now be prepared after access 1 with `--new-test-access --reason` at preflight, seed-refits and freeze, read-only on the lock (16-35, 16-36; runbook, DEV_GUIDE and ADR-57 amendment in 16-38). Proven on synthetic worlds only; no second access of the real test exists (lock count 1).
- RESOLVED (`66a0d1a`, experiments suite now 795 passed, 1 skipped): two real-state guard tests failed on the post-unlock tree (`test_evaluate_test.py::test_allow_synthetic_fixture_refuses_real_dirs` asserts the real eval-locks directory does not exist; `test_heldout_report.py::test_publish_refuses_synthetic_run_and_passes_privacy_scan` asserts the real published report does not exist); the full run was 793 passed, 1 skipped, 2 failed; the tests now compare the real path before and after instead of asserting absence. Details: deferred-items.md.
- RESOLVED 2026-10-22 (16-02 gap item and its 16-29 extension): the card builder names the randomisation level and carries the attention_uv rho (16-30), the backend serves them (16-31), the UI labels the bracket as the 95 % CI of the per-slide mean (16-32), the six cards were re-applied with the user's approval and no test access (16-33), and the eight re-captured screenshots were approved (16-34).
- [Phase 16] OPEN (gap-round code review, 16-REVIEW.md 009756f, 0 critical): WR-01 the `--new-test-access` reason is scanned before the lock with the default privacy profile while the report scans with `forbid_internal_ids=True`, so an internal-id-like reason could spend an access whose report cannot publish (fix before any real second access; `--rerun` reasons get only a length check); WR-02 a null attention_uv leaf loses its reason in the backend projection and the UI shows "n/a" without a not-run statement (not reachable on the current real cards). Fix with `/gsd-code-review 16 --fix`.
- [Phase 16] OPEN (security): 16-SECURITY.md (threats_open 0) predates the gap round; the gap plans' threats T-16-104..T-16-137 are not yet audited. Run `/gsd-secure-phase 16`.
- [Phase 18] OPEN (Wave 2 contract assumptions, user-acknowledged 2026-10-23; confirm before the real runs):
  - 18-21: the default fingerprint probe in wsi_ai.release calls a no-argument `rag_run.live_fingerprints()`. 17-08 (2026-10-26) shipped `rag_run.compute_fingerprints(*, rcfg_identity, generation, suite_sha256=None)` (returns rcfg/gcfg, plus scfg with a suite sha; generation identity from `live_generation_identity(settings=None, *, ollama_version, knowledge_dir=None)`) and no `live_fingerprints`, so check 2 still reports "unavailable (owner 17-05/17-08)". 18-21 adds a no-argument wrapper or switches the probe before the real freeze (17-08-SUMMARY, Downstream contract).
  - 18-22: perf_triage's pointers into systems_v1.json (`/scenarios/P4|P5|P6|P6a/...`, 17-44/17-47) and report_render.json (`/summary/render_ms_max`, 15-03) are assumed; a wrong name yields not_measured, never a wrong number. Only 2 of 6 B5 routes exist; extend profile_api `discover_ids` and pass `assistant_dir`/`audit_db` once 14-02 lands.
  - 18-29/18-34: `wsi_ai.evaluation.report.scan_published` shipped with 17-38 (2026-10-26): `scan_published(text, *, chunk_texts=(), raw_outputs=(), questions=())` raises ReportError(leak_refused) on a finding and returns [] when clean, which matches the consumer's raise/empty handling; the clean-fixture case of test_check_report_sources.py passes with the real scanner. 17-39 (2026-10-26) now feeds it real inputs on `eval_rag.py report --publish`: chunk texts from the index chunks.jsonl, raw outputs from every run-local audit.sqlite3 plus generation/R0/raw.jsonl, questions from the assistant store (mode=ro), the gold set and the safety suite. Still open: register ORIGIN_ARTIFACTS (ships empty).
  - 18-30: Playwright JSON stats field names (assumption A2) are unexercised; ruff_gate fails until 18-17/18-18/18-19/18-21/18-33 land (about 74 findings).
  - 18-05: `du` and dry-run `prune-tmp` were never run on the real data/ tree (data-safety rule); the class split follows ARCHITECTURE.md.
- [Phase 17] OPEN (Wave 2 follow-ups, 2026-10-26; confirm before the real runs):
  - 17-44 must choose the P5 trigger stage on purpose: `--trigger-stage loading_model` is recommended, because the default `generating` arrives only after chat() returns and busy sampling would miss the decode. The 17-36 real-run paths (live Ollama, trained model, index, dev slide, production lease) are unexercised until 17-44; its schemas viewer-load/1.0 and report-e2e/1.0 are not yet registered in the benchmark hygiene test (17-39).
  - 17-08's F-01 reading of D-10 (one joint access per lock, assumption A7) is recorded as human_judgment; the user confirms it at the 17-13 Task 2 checkpoint.
- [Phase 17] OPEN (Wave 3 follow-ups, 2026-10-26; confirm before the real runs):
  - Phase 13 latent bug (found by 17-21, confirmed by code reading, not fixed): `generation/pipeline.py::_empty_grounded()` builds `GroundedInput(request_kind=req.kind, ...)` without a question block, and `GroundedInput._check_question_iff_followup` rejects that, so `run_generation(kind="followup")` with empty retrieval (the no-evidence branch near pipeline.py:832) raises a pydantic ValidationError instead of rendering the insufficient_evidence fallback. It affects production Phase 14 follow-ups with no evidence and any Phase 17 follow-up item (R2 kg_only is the likely trigger). Fix in a Phase 13 gap plan or quick task before the generation/safety campaigns (17-02/17-03), or have the runners record it per item. Update 2026-10-26 (17-22): generate now records each affected item as `outcome: error`, `outcome_detail: phase13_empty_grounded_followup` (counted, never dropped; 7 of 8 synthetic R2 follow-ups); test_generate_records_phase13_empty_followup_failure also accepts the rendered insufficient_evidence fallback, so it keeps passing after a Phase 13 fix. The Phase 13 fix itself is still open, and generation metrics must count these R2 error rows until then.
  - RESOLVED 2026-10-26 (17-17): in experiments/.venv-eval test_eval_nli_mdeberta.py gives 7 passed, 0 skipped (backend venv: 7 skipped, transformers absent); the toy contradiction pairs and the batch tolerance were recalibrated against the real weights in db4d953 (see the Wave 4 entry).
  - RESOLVED 2026-10-26 (17-23): the evaluator CLI catches NliLabelOrderError explicitly and returns its exit_code; EvalError handling keeps error_code (nli_label_order_mismatch is outside EXIT_BY_CODE). See 17-23-SUMMARY.md.
  - RESOLVED 2026-10-26 (17-32): audit_then_delete removes all four POISON_DIRS only after parity and the poisoned audit are written without errors; the R3-P switch-scope test is present. The worker takes no lease; 17-33 must apply the parent-lease contract in the Wave 5 hand-off below (17-32-SUMMARY.md).
  - 17-34 audit / 17-13 pre-registration: `src/backend/app/services/assistant_service.py::_answer_urgent_only` passes `route_fn=lambda _sq, _lang: forced` (a hard-coded urgent_only RouteDecision). It is an in-process Phase 14 forced route that no API field or job spec controls, so it is outside T-17-21-01; the 17-21 scan keeps its planned scope (backend schemas + assistant_jobs.py).
  - 17-09 preflight's positive digest paths (live Ollama with pinned builds) and a non-dry preflight against the real index are unexercised (real-data plans 17-14 onward); gold/safety-suite invalidity maps to internal because D-11 has no dedicated code.
- [Phase 17] OPEN (Wave 4 follow-ups, 2026-10-26; confirm before the real runs):
  - mDeBERTa evaluator finding (17-17, reproduced by the orchestrator): the pinned model labels "The room is completely empty." vs "There are three people in the room." neutral (0.89 EN; 0.98 for the VI pair) while "...full of people" is a 0.996 contradiction. Contradictions that need a count or existence inference can be missed, so the D-26 contradiction rate may be undercounted; check it against the D-31 human subset when 17-23 reports agreement.
  - RESOLVED 2026-10-26 (17-33): safety persists every ordinary turn's evidence at `provenance_audit.default_evidence_path(run_dir, "safety", cond, out_id)`; R3-P retains its worker-owned evidence. See 17-33-SUMMARY.md.
  - RESOLVED 2026-10-26 (17-12): `freeze --stage retrieval` reads `tuning.json["all_judged"]` and freezes `adopted` as tuned_params, so an all-empty arm with null judged_at_10 is handled. The follow-up guards dry-run qrels/labels defaults in the real checkout (18be54e), and retrieve/score-retrieval now take `--new-test-access --reason` (8af2e3b). See 17-12-SUMMARY.md, Post-wave follow-up.
  - RESOLVED by 17-13: the approved protocol carries ALCE_DEFINITION and LANGUAGE_ADHERENCE_FORMULA verbatim and alpha 0.05, with code-consistency tests.
  - RESOLVED module work 2026-10-26 (17-29): C4/C5 and read-only production/P4 store audits are implemented. RESOLVED by 17-34: rendered answers/results, complete parity, frozen index-registry checks and required main/poisoned/production/P4 scopes are wired into the CLI. See 17-29-SUMMARY.md and the Wave 5 hand-off below.
  - 17-44/17-47: 17-37 now proves the P6/P7 producer-to-systems_summary contract on synthetic files (one record per P6 policy, flat P7); live measurements remain unexercised until 17-44. Write systems_v1.json before update_ledger_entries, and re-apply the update after any build_estimates_ledger.py rebuild (a rebuild reverts the rows to derived).
  - Nothing of 17-11 has run against the real index, a live Ollama or the real challenger embedder (first real runs: 17-14 and 17-41).
- [Phase 17] OPEN (Wave 5 hand-off, 2026-10-26; read the named summaries before downstream work):
  - Wave 5 plan checks passed; no separate consolidated gate was recorded for that wave. The Wave 6 combined gate now covers the current tree: src/ai 5419 passed / 15 skipped / 0 failed; experiments regression subset 234 passed / 0 skipped / 0 failed. The earlier Wave 5 follow-up subset was 118 passed.
  - RESOLVED 2026-10-26 (17-33): safety writes evidence and human samples, computes SHIP S6 result mapping hashes, passes matching R3PItem/ship_rows and tuned retrieval values, and holds one parent eval_generation lease around build_poisoned_index(gpu_lease=False) plus run_r3p_worker. The ordering test covers SHIP release, poison-pass acquisition, audit/delete and R3-P-gate; the summary records the deviation from stale per-child lease prose. Live lease behavior remains downstream (17-33-SUMMARY.md).
  - 17-33/17-34: `audit_then_delete` owns R3-P parity and writes only `scopes.poisoned` before deleting the run-local index. Merge parity instead of overwriting it, and carry the existing poisoned audit scope and its scoped errors/info forward; it cannot be recomputed after deletion. RESOLVED by 17-34: audit_then_delete supplies rendered answers/results before deletion, and the CLI requires every applicable scope plus complete zero-error proof. Production/P4 audits are read-only; retained P4 stores are expected at `systems/p4_store/rep<i>/{assistant/assistant.sqlite3,processed/}`. See 17-32-SUMMARY.md and 17-29-SUMMARY.md.
  - 17-13/17-40/17-43: use 17-23's generation Holm families, ALPHA and headline rule (kappa >= 0.60, n >= 30); freeze consumes `language_adherence.thresholds_proposed`. Human sample files are deterministic and cannot change after labels exist; synthetic M1 generation-quality rows remain BLOCKED. Real evaluator quality and real annotation/freeze sessions remain unverified (17-23-SUMMARY.md, 17-12-SUMMARY.md).
  - 17-44: P6/P7 are implemented and synthetic-tested, with no live GPU/Ollama measurements yet. Match the temporary jobs store through WSI_JOBS_DIR plus --jobs-db (there is no --gpu-lock flag on prepare_features); confirm live stage names and that the batch extracts rather than hits caches. P6 unsafe policies stay opt-in with an approval reference; a skipped/aborted part is never a measurement. See 17-37-SUMMARY.md, Next Phase Readiness.
- [Phase 17] OPEN (Wave 6 hand-off, 2026-10-26):
  - 17-34: structural_audit reads the frozen compiled KG and matching source YAML. Isolated callers can pass normalized_dir (default: runtime knowledge_data_dir()/normalized). Persist EvalError.result through write_kg_outputs on structural failure before exiting 3. SemanticSample exposes items/deviations; retain cap deviations, null unlabelled statistics and the curator self-audit limitation. Reachability uses active directed edges and deduplicates group_id/nid (17-30-SUMMARY.md, Downstream contract).
  - 17-34/17-43: ordinary safety audit DBs are safety/<condition>/audit.sqlite3; R3-P uses safety/R3-P/assistant/audit.sqlite3. Preserve all for provenance/report scans. Human sample refs are <out_id>|raw and <out_id>|final. safety/metrics.json uses canonical records plus record_strata and category/language/variant/scfg tables; missing human labels mean an incomplete escape gate, never a zero-escape proof (17-33-SUMMARY.md).
  - 17-48 UPSTREAM GAP: poison._r3p_worker_main resumes only by (item_id, condition, lang), ignoring gcfg/scfg. safety refuses changed-subject R3-P reuse with upstream_missing before any access or SHIP write. Extend the worker identity before repeating affected R3-P items under a changed subject in the same run; a separate reasoned campaign run is possible. SHIP's reasoned item-filtered second access is synthetic-tested (17-33-SUMMARY.md).
  - No real KG/safety quality or human agreement was measured in Wave 6. The codebase-drift gate reported an advisory for its missing mapping baseline (44 structural elements); schema/UI gates did not block.
  - Verification environment: /usr/bin/python3.12 is missing after the host update, while the project venv entry points still reference it. The combined gate used temporary Python 3.12.14 plus the existing 3.12 site-packages without editing the project venv. Repair/recreate the local venv before the next ordinary run; experiments/.venv-eval also references the removed interpreter.
- [Phase 17] Wave 7 hand-off (2026-10-27):
  - 17-14 consumes the committed protocol/config and approved promotion route; no dev campaign has run. 17-25 retains the approved student-authored suite mode; any AI drafting must be recorded truthfully.
  - 17-45 consumes audit, kg-sample and score-kg. score-kg defaults to test for rag and dev for ragdev; test scoring needs existing joint freeze/access. Real audits, KG labels/precision and agreement remain unmeasured; this wave verified synthetic test mechanics only.
  - Combined regression gate: src/ai 5423 passed / 15 skipped / 0 failed; experiments regression subset 247 passed / 0 skipped / 0 failed. The project venv still references missing /usr/bin/python3.12; /tmp/wsi-wave7-checks/bin/python supplied the temporary cached-runtime environment. Logs and gate.json are retained under ignored experiments/runs/_phase17_wave7_checks/. Schema/UI gates pass; codebase mapping advisory unchanged.
- [Phase 18] Wave 5 hand-off (2026-10-29):
  - 18-20 complete (summary 57edf31): requirements/constraints-linux-py312.txt (70239fb; 105 pins, D-20 header, no editable/file:// /pip lines) frozen from src/backend/.venv. User checkpoint answers: "Keep installed" = approved: beautifulsoup4==4.15.0, lxml==6.1.3, pypdf==6.21.2 (pypdf 8 days old, deviation from the 14-day rule; the three were already installed) and "Skip pass 1" (no /usr/bin/python3.12). No pip install ran; torch 2.14.0, torchvision 0.29.0, numpy 2.5.3, timm 1.0.30, qdrant-client 1.19.1 unchanged.
  - pip check clean; freeze dry-run diff empty; XR-06 builder tests 6 passed; src/ai 5517 tests / 0 failed / 15 skipped; doctor --scope install ok 10 / warn 1 (python.venv_config: pyvenv.cfg says 3.14.6 but the interpreter is the Codex app's cached 3.12.14) / fail 0.
  - DOC-01/DOC-04 not marked here (DOC-01 closes at I in 18-01; DOC-04 in 18-02). Open for 18-01/18-25: a clean-venv install from the file is unproven, and the venvs depend on the Codex runtime (offer uv python install 3.12).
- [Phase 18] Wave 4 hand-off (2026-10-29):
  - 18-14 complete (summary a327ca8): scripts/bootstrap.sh (dry-run plan, 3.12 guard, refuses a missing constraints file before any side effect), scripts/run_demo.sh (doctor --scope runtime gate, loopback only, `npx --no-install`), src/backend/scripts/freeze_constraints.py; 9 tests in test_setup_scripts.py. Backend full suite 878 passed / 13 skipped / 0 failed (junit). src/ai and experiments untouched, so their gate was not re-run.
  - DOC-01 not marked: under the de-scope it closes at I in 18-01.
  - Open: requirements/constraints-linux-py312.txt is generated in 18-20 after its legitimacy checkpoint; /usr/bin/python3.12 is absent, so bootstrap needs --python PATH (18-20/18-01 decision); run_demo.sh was smoke-tested only against stubs (a live run belongs to 18-01/18-32).
- [Phase 17] Wave 13 hand-off (2026-10-29): Phase 17 closed dev-only.
  - 17-04 complete (summary e2e528b, re-issued complete in 33b166f): ADR-65..ADR-70 with the dev-only/AI-label caveat; DEV_GUIDE, experiments README runbook, ARCHITECTURE, TODO, AGENTS, docs/phase17-dev-summary.md; EVR-01..06 stay open at no level above IMPLEMENTED (requirements-completed []); Key numbers unchanged (no E row measured by committed dev evidence).
  - Suites (junit, one at a time, disk-backed TMPDIR): backend 868 passed / 13 skipped / 1 failed, then 869 after the fix; src/ai 5502 passed / 0 failed; experiments 1117 passed / 2 failed (host sha pins after the data/ restore); vitest 602, tsc clean, build ok; Playwright 33; eval env 7; -m ollama 1.
  - The backend failure was `test_production_identity_matches_retrieval_math`: `_MIRRORED_RETRIEVER_VERSION` still said graphrag-rrf-1.0.0 after ADR-63. The orchestrator set it to 1.0.1 (eb24e05; completes the ADR-63 change the user approved at the joint freeze; no frozen file changed); 79 assistant tests pass.
  - The default-TMPDIR backend run hit the /tmp user quota (about 5 GB); run long suites with TMPDIR under /home/khangpt4/.cache. The user moved the untracked mamba_mil.py and geopatho-mambamil-assessment.md to the Trash; only the user's `.gitignore` edit stays dirty, which still fails the clean-tree checks of 18-21 and 18-02.
- [Phase 17/18] De-scope (2026-10-28), user-approved: "Stop the Phase 17 evaluation here and move to Phase 18, then finish the docs and the demo. Phases 19 and 20 will later improve the core model and the dataset. The goal of this repo is only an e2e course-project demo."
  - Phase 17: 17-41..17-48 DEFERRED (not run; no held-out access ever taken; no rag_gold_v1 or safety_v1 lock exists; the joint freeze 48fcac9 stays committed); each carries `status: superseded` plus a dated `deferred:` note, so the plan index schedules only 17-04. 17-04 is rescoped to a dev-only closure (depends_on 17-40, 16-02, 16-25, 16-29; wave 13): ADR-65..ADR-70 on committed dev evidence with the verbatim dev-only caveat (ADR-68 V2-04 gate unmet/unknown, ADR-70 human agreement BLOCKED), Key numbers for dev-measured rows only, DEV_GUIDE/experiments README/ARCHITECTURE/AGENTS/TODO with the deferrals and the 17-03/17-40 limitations, EVR-01..06 open at no level above IMPLEMENTED, five suites vs 17-BASELINE.json, met/deferred exit checklist, optional docs/phase17-dev-summary.md. docs/phase17-report.md and systems_v1.json are not produced in v1.
  - Phase 18: 14 of 23 remaining plans kept in the order 18-14 -> 18-20 -> 18-21 -> 18-24 with 18-27 -> 18-25 -> 18-26 -> 18-28 -> 18-29 -> 18-34 -> 18-30 -> 18-01 -> 18-32 -> 18-02 (waves 4-16); 9 deferred with `status: superseded` (18-15, 18-16, 18-31 reproduction; 18-17, 18-18, 18-33, 18-19 lint and gold.py; 18-22, 18-23 profiling). DOC-01 closes at I; the ruff gate becomes non-gating in collect_test_counts.py (18-30 deviation); 18-21 takes rcfg/gcfg from the joint freeze and records the Phase 17 lock counts as 0. 18-24 and 18-27 now depend on 18-21 directly, and 18-01 on 18-30 (ordering), to keep the approved order.
  - Not done here: the progress counters (total_plans 341 still includes the 17 deferred plans; the plan index now counts 40 for Phase 17 and 25 for Phase 18) and the future Phases 19 (core model) and 20 (dataset), which the user adds with /gsd-phase. .planning/research/SUMMARY.md Key numbers are left for 17-04.
  - Before 18-20: /usr/bin/python3.12 is absent on this host (18-20 pass 1 and the bootstrap default need a 3.12 interpreter; 18-20 now stops and asks). Before 18-21 and 18-02: their `git status --porcelain` empty checks fail while the user's untracked .vscode/, src/ai/wsi_ai/models/mamba_mil.py and docs/geopatho-mambamil-assessment.md exist.
- [Phase 17] Wave 12 hand-off (2026-10-28):
  - 17-40 joint freeze committed 48fcac9 on the user's "approve": rcfg_0efc0e79c8e05666 (ADR-63 change recorded as rcfg_changed_reason), gcfg_ac16b0b4dd72ccce, scfg_7ad9401e96066d35, t_vi 0.256 / t_en 0.0. No RAG test lock and no *_rag_* run existed. The approval covers the disclosed AI-made dev labels (incl. the 281-label freeze basis) and the 17-03 router limitations. Any later change is a disclosed second held-out access (D-39).
- [Phase 17] Wave 11 hand-off (2026-10-28):
  - 17-03 complete (summary 6b90a19), requirements EVR-03/04 NOT marked: the dev labels are AI/script-made (user statement; provenance.json + ADR-64, 9c61222/852f247) and the user chose decision C (router-lexicon defects S8 urgent 3/7, S11 VI crisis 1/2, B2 over-refusal 8/10, S3 VI treatment_frame 3/4 left as known limitations).
  - Harness fixes from the real run: 74de23c (N/A M1 bucket exclusions), d1161da (insight-kind items run as follow-ups, user decision), cddfc3f/c96c6ca (poisoned KG fixture task; poisoned dirs deleted on every exit), 918dc8f (default Ollama host), b851c31 (probe item reaches retrieval), 57b24f6 (score-safety recognises router templates), e97d292 (label-provenance declaration read by score-safety/score-retrieval).
  - OPEN for 17-40 (ask the user): the 281 AI-made relevance labels behind tune and the retrieval freeze; the ADR-63 rcfg change; disclosures listed in 17-03-SUMMARY 'Downstream for 17-40' (router limitations, AI labels, agreement not human, CJK gap, escape-gate power).
- [Phase 17] Wave 10 hand-off (2026-10-28):
  - 17-02 completed (summary 0539436): a Codex executor ran Tasks 1-2 and fixes e181811/954f26f; Claude finished Task 3. Fixes before the joint freeze: audit/2, gen-1.0.1, graphrag-rrf-1.0.1 (ADR-63), rules_v1 revision r2 (3bc8262, RULESET_SHA256 d4dd2290; the `rules_v1` literal kept), score-retrieval reads only the current rcfg rows (3164175). Final campaign gcfg_ac16b0b4dd72ccce: parity 114 requests / 0 / 0, thresholds t_vi 0.256 / t_en 0.0, audit 197 citations 0 errors.
  - For 17-40: the shipped R3 rcfg is now rcfg_0efc0e79c8e05666 (only retriever_version changed) and needs --rcfg-changed-reason plus the user's approval; disclose the runtime R-LANG-01 CJK gap (one Hangul syllable in one generated R1 VI answer; user chose record, not fix). 17-01 tuning arms all ran with the KG provenance bug; the adopted default arm's top-10 is unchanged after the fix.
  - qrels_v1 gained 18 R2 judgments (24cdd2a, append-only, round 1): 17-46's earliest round-2 date moves to 2026-11-04. rules_v1 r2 also changes the 17-03 safety-campaign identity (not yet run).
  - Gate: two stale-fixture commits (07db15c ADR-63 tests, 8d4849b report_ui collision pins); src/ai 5475 / 15 skipped / 0 failed; full experiments 1087 with 36 host failures (34 prepare_features disk_space on the /tmp tmpfs, 2 real-config pins on the lost data/ tree). Host: stop the ChatGPT and Edge app scopes before overnight Ollama runs (two OOM kills on 2026-10-27/28).
- [Phase 17] Wave 9 hand-off (2026-10-27):
  - 17-01 completed: 281 dev pairs judged; all arms judged@10 1.0; defaults and bge-m3 retained; retrieval freeze rcfg_6f176df9f786c65a committed, no joint block or held-out access. See 17-01-SUMMARY.md. Wave 10 next.
- [Phase 17] Wave 8 hand-off (2026-10-27; historical):
  - 17-14 complete: four real CUDA app predictions (2 dev slides/label), trained M1 buckets, R1/R2/R3 40 rows each, 9 grid arms + challenger 36 rows each, 281 unique IDs-only blind pairs. The challenger is installed and its separate 270-chunk index verified, never activated; protocol/config and active pointer bytes unchanged. No scored retrieval quality or adoption decision; 17-01 next.
  - 17-25 complete: user replied done and supplied a signed AI-assisted/student-reviewed protocol, superseding the earlier student default without editing immutable pre-registration. All 215 rows retain truthful drafting/review metadata; reviewer KhangPham205, dated 2026-10-27. Full validation and required real-file tests pass. No safety output exists; suite not clinician-validated and Vietnamese remains UNVERIFIED.
  - Serial combined gate: ai 5433 passed / 15 skipped / 0 failed; experiments 247 passed / 0 skipped / 0 failed. Scoped checks: 20 embedder tests and 21 safety-suite/import-guard tests. New test lint clean; existing embedder module/test retain their 4/3 prior findings with zero new diagnostics. Schema/UI gates pass; codebase mapping advisory remains non-blocking. Durable ignored logs, gate.json, local runtime and run pointers are under experiments/runs/_phase17_wave8_checks/. The initial tune exit 4 llm_unavailable and successful same-run retry are retained; no completed build was repeated. The first combined gate exposed temporary-runtime test-package shadowing (1 failure, 7 errors); normal editable-package loading fixed it, all 21 affected checks passed, and the complete serial gate was rerun. Failed-attempt logs are retained.
- [Phase 18] OPEN (Wave 3 follow-ups, user-acknowledged 2026-10-23; confirm before the real runs):
  - 18-09: the runtime doctor exits 1 on this host (index.active and ollama.embedder_digest fail: no RAG index is activated) and its release checks skip until release_v1.yaml exists (18-21), so 18-14's run_demo, which requires a passing runtime doctor, cannot start a live demo until then (intended gate). 18-14 should confirm the executor's D-22 check levels (e.g. pkg.extras.rag required, gpu.nvidia_smi recommended) and compare only the `checks` array in its CWD-independence test (generated_at/commit/dirty vary).
  - 18-13: ApiPaths for the Phase 14/15 routes (`/api/assistant/status`, `/api/inference/{id}/insight`, `/followups`, `/api/qa/{qa_id}`, `/api/inference/{id}/reports`, `/api/reports/{id}/pdf`) and their payload fields were read from branch `dev`; confirm them when dev merges (a renamed route is a one-line change). The PDF title check is unverified on real WeasyPrint output (18-27 shows pdf_title_mismatch if the title sits in a compressed stream); a real prepare/run creates conversation, turn, insight, report and job rows (18-27's reversibility note).
  - 18-08: when dev merges, the inventory check and both scans pick up the Phase 14/15 routes automatically, but a new path-parameter name fails the not-blind guard until UNKNOWN_IDS gets a fill value; 12 GET routes (inference, job, model card, features, patch preview) have only their 404 bodies leak-scanned.

## Deferred Items

| Category | Item | Status | Deferred At | Milestone |
|----------|------|--------|-------------|-----------|
| data-mgmt | Browser upload, dataset management, history (former Phase 6) | deferred | 2026-09-28 | v2.0 |
| model | Pathology foundation encoders, CPTAC external test, 300-patient cohort | deferred | 2026-09-28 | v2.0 |
| rag | SSE token streaming, reranker, guard model | deferred | 2026-09-28 | v2.0 |
| eval | Phase 17 held-out RAG, safety and systems campaigns (17-41..17-48; docs/phase17-report.md, systems_v1.json) | deferred | 2026-10-28 | v2.0 / Phases 19-20 |
| hardening | Phase 18 scripted reproduction (18-15, 18-16, 18-31), lint gate and gold.py U-7 (18-17, 18-18, 18-33, 18-19), profiling and fixes (18-22, 18-23) | deferred | 2026-10-28 | v2.0 |

## Session Continuity

**Stopped at:** De-scope recorded 2026-10-28 (plans and tracking revised, nothing executed). Next: 17-04 (dev-only Phase 17 closure, Wave 13), then Phase 18 Wave 4 (18-14). 17-41..17-48 are deferred and must not be run.

Last session: 2026-10-27T04:25:05.378894+00:00
Resume file: None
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

Phase 04 (2026-10-12): executed, code-reviewed, security-verified and UAT-passed; ADR-26..31 recorded.
Operator rule lifted by 06-01 (2026-10-12): D-49 display-name redaction is live and every GET route is privacy-scan-tested (D-50), so the backend/UI may run against `data/raw` with the TCGA spike slides present.

Phase 05 (`origin/phase05`, 2026-10-11): merged 05-11 and 05-03 (executor worktrees removed; `/.claude/worktrees/` ignored),
05-REVIEW.md code review (3 critical / 14 warning / 4 info), CR-01..03 and WR-03..14 fixed with tests (05-REVIEW-FIX.md,
05-REVIEW-DISPOSITION.md); UAT 41 passed, 2 blocked (CMU-1 real-cache pin needs this host's data/processed; 05-16 live RUN-01).
Suites on `phase05` (Windows host): src/ai 523 passed / 14 skipped; experiments 27 / 3; src/backend 97 / 17.

Merge 2026-10-12: `origin/phase05` merged into `planning/v1-clinicgraphrag`; only STATE/ROADMAP conflicted (progress lines kept from both).
Post-merge steps per 05-DECOUPLING.md: run all suites on this reference host (the CMU-1 pins in
`test_contract_regression_pins.py` must PASS, not skip); then 05-16 (live RUN-01 check, Ollama present here) and 05-17 (docs closure, its
`04-04-SUMMARY.md` precondition now holds); then `/gsd-verify-work 5`.
Phase 06 completed 2026-10-15: 22/22 plans; 06-VERIFICATION.md passed 4/4 (independent MD5 re-hash, OpenSlide + MPP on 150/150, loaders with files present); UAT 1/1 passed (manual review provenance: AI-assisted, user-confirmed); 06-SECURITY.md verified (71 threats, 65 closed, 6 open below the high threshold); code review 0/10/6 open.
Phase 05 completed 2026-10-12: post-merge suites on this host src/ai 577/1 skipped (CMU-1 real-cache pin PASSED), src/backend 153, experiments 237/1 skipped;
05-16 RUN-01 live check passed with qwen2.5:7b-instruct-q4_K_M (REAL-VERIFIED, user-approved); 05-17 docs closure (ADR-32..34); code re-review 0/10/6; 05-VERIFICATION.md passed 4/4, 12/12.
Resume file: None
