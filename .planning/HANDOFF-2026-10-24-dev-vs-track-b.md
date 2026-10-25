# Handoff 2026-10-24 — `origin/dev` vs local `planning/phase13-clinicgraphrag`

Purpose: compare the teammate's `dev` branch with the local track-B branch before deciding how track-B work
reaches `main`. Snapshot taken 2026-10-24 after `git fetch origin`. Nothing in this note has been pushed.

## 1. Branch map

| Ref | Head | Date / author | Content |
|-----|------|---------------|---------|
| `origin/main` | `5267b48` | 2026-10-22 22:14, Phạm Tuấn Khang | PR #1 = teammate Phases 16, 17 wave 1, 18 wave 1 + track B up to 14-01 |
| `origin/dev` | `5f40ea7` | 2026-10-23 14:53, KhangPham205 | `202f3c7` (= main minus the PR merge commit) + track B up to `21d4080` (15-03 done) + 5 teammate fixes |
| `origin/planning/v1-clinicgraphrag` | `a3d684c` | 2026-10-23 18:52, KhangPham205 | main + Phase 18 wave 2 (18-05..18-12, 23 commits) — **not in dev, not in local** |
| `origin/planning/phase13-clinicgraphrag` | `ca3147f` | 2026-10-23 19:00, HungPham-VNU | track B through 13-10 (pushed), without main |
| local `planning/phase13-clinicgraphrag` | `d2a07da` | 2026-10-24 | `ca3147f` + merge of `origin/main` (`1814687`) + 2 follow-ups — **not pushed** |

Graph (simplified):

```
202f3c7 (teammate Phases 16-18 wave 1)
 ├── 5267b48 origin/main  (PR #1 merge commit only)
 │     └── 1814687 local merge ── 15d79bb ── d2a07da  (local HEAD)
 │                    ↑ second parent: ca3147f (track B through 13-10)
 ├── a3d684c origin/planning/v1-clinicgraphrag (Phase 18 wave 2)
 └── 1b9135f merge ← 0e4a4a3 ← 21d4080 (track B through 15-03)
        └── 901d9f0 ── 04bb1a1 ── b7d559e ── 5f40ea7  origin/dev
```

Counts: merge-base(local, dev) = `21d4080`; **dev-only 6 commits** (1 merge + 5), **local-only 18 commits**
(16 track-B + the main merge + PR #1 merge commit). `git diff origin/dev HEAD`: 65 files, +2748 / -215.

## 2. What `dev` has that local does NOT (5 teammate commits)

| Commit | Change | Status in local HEAD | Action |
|--------|--------|----------------------|--------|
| `0e4a4a3` | Renumber Phase 15 ADRs 57-59 → 59-61 | **Same mapping done locally** (`1814687` + `15d79bb`); local additionally renumbers 13-10's ADR-60 → ADR-62 | Keep local; text differs slightly, expect a doc-only conflict |
| `901d9f0` | `test_phase16_heldout_card.py` builds `Settings` with `assistant_tmp_kwargs` (stops the test writing the real `data/assistant/`) | **Missing locally** | Take it (real fix; the test skips on this host without models, so it was not seen here) |
| `04bb1a1` | `test_vi_review_packet.py` compares against its fresh tmp export instead of a stale `data/reviews/i18n_export.json` | **Missing locally** | Take it (can fail the experiments suite on a host with a stale export) |
| `b7d559e` | `screening.spec.ts` expects the v1 synthetic watermark `"…NOT A REAL PREDICTION."` | **Fixed locally too** (`ce1c848`) plus local scopes two `%` assertions to the state row | Keep local version (superset) |
| `5f40ea7` | `package-lock.json` root specs pinned to exact `axe-core`/`@axe-core/playwright` `4.13.0` (local has `^4.13.0`) | **Missing locally** | Take it (D-66 exact pin) |

## 3. What local has that `dev` does NOT (16 track-B commits after `21d4080`)

| Group | Commits | What it adds |
|-------|---------|--------------|
| 13-09 live run | `24f0c2b`, `2f59998`, `f93487e` | live Ollama generation suite (`test_generation_live_ollama.py`), `generation_live_smoke.json`, Phase 13 9/9 |
| 14-01 Task 4 live | `dcb45c7` | `assistant_arbitration_live_unload.json` (2731 → 4 MiB, 104 ms), discard-port host fix |
| 14-03 Task 5 live | `4953a0e`, `0d49dac` | **production fix** in `assistant_jobs.py` (RetrieverAdapter passed the D-32 wrapper, not the raw pack) + live-file fixes; live record in 14-03-SUMMARY |
| Playwright on Node 20 | `833fd38`, `ce1c848`, `ad6bb4d` | 7 product fixes (seeder task id, compliant fake replies, report link contrast, PDF `→`/decimal handling, `safety.route` on accepted answers, terminal-answer cache clobber, attempt-aware `e2e_mixed`) + spec alignment; 33/33 |
| 13-10 gap closure | `2c73608`, `c73bbb3`, `f77ed33`, `2002954`, `ca3147f` | `prompts-1.1.0` (system/report/followup/repair prompts, repair messages), fingerprint-only ruleset revision, version pins, `test_generation_prompt_tuning.py`, two live EN records; **GEN-01 R MET**; ADR-62 |
| Merge follow-ups | `15d79bb`, `d2a07da` | ADR reference sweep; hygiene allowlist `assistant-arbitration-live-unload/1`; `test_phase3_real_svs.py` opens the slide behind the extraction (fails when `data/raw/` holds 2 slides) |

## 4. File-level differences `dev → local HEAD` (65 files)

- **Generation (13-10):** `src/ai/wsi_ai/generation/{pipeline,prompt_builder,render,fake_provider}.py`, `prompts/*.v1.txt`,
  `prompts/repair_messages.v1.yaml`, `safety/ruleset.py`, `testing/fake_scenarios.py`, `tests/fixtures/generation/version_pins.json`
  and the generation tests. Safety rule patterns are byte-identical (13-10 empty-diff gate).
- **Assistant runtime fixes:** `src/ai/wsi_ai/workers/assistant_jobs.py`, `src/backend/app/services/assistant_service.py`,
  `src/backend/scripts/seed_e2e_fixture.py`.
- **Reporting fixes:** `src/ai/wsi_ai/reporting/{formatting,pdf_checks,render_weasy}.py`, `templates/report.html.j2`.
- **Frontend:** `features/assistant/ReportPanel.tsx`, `styles/assistant.css`, `styles/screening.css` (assistant status
  panel rules kept from both sides), Playwright specs and `helpers/pdf.ts`.
- **Tests:** backend `test_assistant_api.py`, `test_assistant_live_ollama.py`, `test_phase3_real_svs.py`,
  `test_phase10_real_heatmap.py` (import line only), `test_phase16_heldout_card.py` (**local lacks dev's fix**);
  experiments `test_benchmark_json_hygiene.py`, `test_vi_review_packet.py` (**local lacks dev's fix**).
- **Committed records (new):** `experiments/benchmarks/{assistant_arbitration_live_unload,generation_live_smoke,
  generation_live_smoke_en_13_10,generation_live_followup_en_13_10}.json`.
- **Docs/state:** `.planning/{STATE,ROADMAP,REQUIREMENTS}.md`, 13-09/13-10 PLAN+SUMMARY, 14-01/14-03/15-03 SUMMARY,
  `AGENTS.md`, `README.md`, `docs/{ARCHITECTURE,DECISIONS,DEV_GUIDE,TODO}.md`.
  - `README.md`: local HEAD carries English licence/dataset sections (TCGA texts, model-weight licences, report and
    test-tool licences) where dev has one Vietnamese paragraph — **review**: the README is Vietnamese-first, so the
    local English block may be a merge leftover to translate or drop.
  - `docs/DECISIONS.md`: local adds the merge note and ADR-62; ADR-59..61 match dev.

## 5. ADR map (both sides agree up to 61)

10 = 43-45 · 13 = 46-48 · 11 = 49-53 · 12 = 54-56 · 16 = 57-58 (teammate) · 15 = 59-61 · 13-10 = 62 (local only) ·
ADR-25 = Phase 14. Next free: 63, unless Phase 18 wave 2 on `planning/v1-clinicgraphrag` took one — check
`git show origin/planning/v1-clinicgraphrag:docs/DECISIONS.md | grep '^## ADR-'` before numbering.

## 6. Verification state of local HEAD (this host, 2026-10-24)

| Suite | Result |
|-------|--------|
| backend | 513 passed, 6 skipped, 1 failed → fixed in `d2a07da` (`test_phase3_real_svs`, 4/4 pass) |
| `src/ai` | 5030 passed, 12 skipped, 1 failed (known: timm/safetensors not installed) |
| vitest / tsc / build | 602 passed / clean / ok |
| Playwright (Node 20) | 33/33 |
| experiments | **running** in the background (`/tmp/exp_suite.log`, ~80 min); counts not yet written to STATE/AGENTS/DEV_GUIDE |

This host has the CMU-1 slides, ResNet-50 weights, Qwen + bge-m3 and the real index, but **no TCGA cohort and no
trained V0/V4 models**, so the real-model tests skip here while they run on the teammate's host.

## 7. Suggested path

1. Cherry-pick the three real teammate fixes from dev into local: `901d9f0`, `04bb1a1`, `5f40ea7`
   (skip `0e4a4a3` and `b7d559e`, already covered locally).
2. Decide on the README English block (translate to Vietnamese or drop).
3. Finish the experiments run, write the measured counts.
4. Decide with the teammate which branch is the integration target (`dev` or `main`), then either merge local into
   `dev` (expected conflicts: docs/state and `0e4a4a3` text only) or open the PR into `main`. Also pull
   `planning/v1-clinicgraphrag` (Phase 18 wave 2) into whichever target is chosen.

## 8. Commands to reproduce the comparison

```bash
git fetch origin
git log --oneline --graph --max-count=40 HEAD origin/dev origin/main origin/planning/v1-clinicgraphrag
git log --oneline --no-merges HEAD..origin/dev        # dev-only
git log --oneline --no-merges origin/dev..HEAD        # local-only
git diff --stat origin/dev HEAD                       # file-level
git diff origin/dev HEAD -- <path>                    # one file
git cherry -v HEAD origin/dev                         # dev commits whose patch is not in HEAD
```
