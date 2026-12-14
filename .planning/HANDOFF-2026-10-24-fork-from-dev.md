# Handoff 2026-10-24 — start a new branch from `dev`

For the next track-B session (human or AI). Read this, then `AGENTS.md`, `.planning/STATE.md`, and only the docs for the
task in hand.

## 1. Where things are

| Ref | Head | Note |
|-----|------|------|
| `origin/dev` | `ae82210` | **Integration branch** (user decision 2026-10-24). PR #2 merged track B into it on 2026-10-24 13:32. Contains everything below. |
| `origin/planning/phase13-clinicgraphrag` | `afdb8c8` | Old track-B branch, fully inside `dev`. Do not keep working here. |
| `origin/main` | `5267b48` | Moves only by PR from `dev` at milestones. Behind `dev`. |
| `origin/planning/v1-clinicgraphrag` | `a3d684c` | Teammate (KhangPham205) branch with **Phase 18 wave 2 (18-05..18-12), not yet in `dev`** — the teammate merges it. |

## 2. Create the new branch

```bash
cd /home/honolulu0630/dev/school/cancer-subtyping
git fetch origin
git status                      # must be clean
git switch -c <new-branch> origin/dev     # e.g. track-b/phase14-cite-fix or track-b/phase17
git push -u origin <new-branch>
```

Working rules (agreed with the teammate):
- Before new work: `git fetch origin && git merge origin/dev` into your branch.
- Finished plan or wave → PR from your branch into `dev`. No direct merges between your branch and the teammate's.
- On merge conflicts the user prefers the teammate's (`dev`) side, keeping track-B content only where `dev` lacks it or a test would break.
- **ADR numbers:** used 25 (Phase 14), 43-62. Map: 10 = 43-45 · 13 = 46-48 · 11 = 49-53 · 12 = 54-56 · 16 = 57-58 · 15 = 59-61 · 13-10 = 62. Next free **63** — first check `git show origin/dev:docs/DECISIONS.md` and `git show origin/planning/v1-clinicgraphrag:docs/DECISIONS.md` (Phase 18 wave 2 may add some). Proposed: reserve a block per track (e.g. track B 63-79, vision 80-99) with the teammate.

## 3. Host environment (track-B laptop, no sudo)

| Thing | Where / how |
|-------|-------------|
| Python venv | `src/backend/.venv` (Python 3.12; `wsi_ai` editable with `[ml,dev,rag-build,report]`); `timm`/`safetensors` **not** installed |
| Node 20 (Playwright) | `export PATH=~/.local/node20/bin:$PATH` (system Node is 18); Chromium in `~/.cache/ms-playwright` |
| Ollama 0.40.6 (user space) | start: `export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS=$HOME/.local/ollama/models; setsid nohup $HOME/.local/ollama/bin/ollama serve > $HOME/.local/ollama/ollama.log 2>&1 < /dev/null &` · stop: `kill $(pgrep -x ollama)` (**never `pkill -f`/`pgrep -f` with a pattern that matches your own shell**) |
| Models in Ollama | `qwen2.5:7b-instruct-q4_K_M` digest `845dbda0…697e` (= `LLM_SPECS` pin), `bge-m3:567m` digest `79076464…2146bab` (= ADR-30 pin) |
| GPU | RTX 3050 Ti Laptop 4 GB; check it is idle before live runs (`nvidia-smi`; a desktop game may hold ~750 MiB) |
| Git-ignored data present (`data/`, ~300 MB) | `raw/CMU-1.svs` + `raw/CMU-1-Small-Region.svs` (OpenSlide test data, sha256-verified); `models/encoders/resnet50_trunc_imagenet`; `knowledge/{raw,normalized}` (21 sources); `indexes/rag/idx_8cf237528cb333ff` (active); `eval/gold_v1_drafts`; `reviews/` |
| **Not on this host** | TCGA-NSCLC cohort + task YAML, trained/registered V0–V5 models (teammate host only) |

## 4. Test commands and current baseline (this host, 2026-10-24, after the `dev` merge)

```bash
cd src/backend && .venv/bin/python -m pytest                       # 514 passed, 6 skipped, 3 live-deselected
cd src/ai && ../backend/.venv/bin/python -m pytest                  # 5030 passed, 12 skipped, 1 failed* — run ALONE (timing tests)
cd experiments && ../src/backend/.venv/bin/python -m pytest tests   # 857 passed, 2 skipped, 3 failed** — ~70 min, run in background with a pid file
export PATH=~/.local/node20/bin:$PATH
cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build   # 602 passed, clean, ok
cd src/frontend && npx playwright test                                    # 33 passed (build first)
```

\* `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (timm/safetensors not installed).
\** `test_spike_constraints.py` ×3 (venv torch 2.14.1 / torchvision 0.29.1 vs pins 2.14.0 / 0.29.0, plus pydantic).
Both are known, not merge-caused, and listed as open items in `docs/TODO.md`. Any other failure is new.

Live suites (need Ollama running + idle GPU): `cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_generation_live_ollama.py tests/test_gpu_arbitration_live.py`;
`cd src/backend && .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py`.
Tests must never leave files under the real `data/` (watch `data/assistant/`).

## 5. How the user works (AI sessions)

- GSD **plan → execute only** (no plan-checker/verifier; another model verifies later). Real human checkpoints still pause.
- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — covers sign-offs and
  install approvals, **not** facts: no fake live results, no claimed clinician or medical-translator review, VI stays UNVERIFIED.
- Agents may not edit `.env.example` — list the lines for the user.
- Run long commands in the foreground (or background with a pid file and short polling); push only when the user says so.
- GSD helper: `~/.claude/gsd-core/bin/gsd_run` (not on PATH); executor-prompt builders in `~/.cache/gsd1{2,4,5}/`, live-run notes in `~/.cache/gsdlive/`.

## 6. Phase status and blockers

| Phase | Plans | State |
|-------|-------|-------|
| 13 Grounded generation & safety | 10/10 | **Executed; GEN-01 closed I,S,R** (13-10, `prompts-1.1.0`, ADR-62). Only formal verification left. |
| 14 Assistant service | 3/3 | Executed; live (R) parts of SVC-02, SVC-03, SVC-06 partly open |
| 15 Insight, Q&A, PDF UI | 3/3 | Executed at I+S; **held open by design** until real UAT + VI review |

### Phase 13 — to finish
1. **Formal verification** (`gsd-verifier`, by another model per the user's workflow). Nothing else blocks.
2. Caveat carried forward (not a Phase 13 blocker): live EN follow-up "What should I do right now?" is served as
   `generated/unanswerable` (safe abstention), not a cited answer — matters for Phase 15 criterion 2.

### Phase 14 — blockers
1. **R-CITE-02 fallback on the live CMU-1 E2E** (blocks SVC-03 R and SVC-06 R). `cd src/backend && .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py`:
   status test passes; the E2E serves `fallback/validation_failed` because Qwen leaves the second limitations sentence
   (`limitations[1]`) uncited on every attempt (R-CITE-02 ×3; the R-DX-01 problem is gone after 13-10). Fix = a 13-10-style
   gap plan (14-04): generation-side only (prompt/schema guidance that limitations cite the evidence they rely on; repair
   message naming the uncited sentence), rule patterns byte-identical, offline FakeProvider scenario first, then live re-run
   with a pre-stated threshold. Should also address the "unanswerable" EN follow-up. **Doable on this host.**
2. **Batch-CLI yield live test** (SVC-02 R, success criterion 1 yield half) skips: needs the TCGA cohort task YAML + cohort
   slides under `data/`. Run it on the teammate host, or copy the cohort here. (The unload half passed live: 2731 → 4 MiB, 104 ms.)
3. **Status-panel screenshots** (14-03 Task 3 human-check): no capture spec exists; write a Playwright capture for the ten
   states + VI and have the user approve. **Doable on this host.**
4. **`.env.example`**: ~30 Phase 14 keys listed in `14-02-SUMMARY.md` — user adds them.
5. Formal verification.

### Phase 15 — blockers
1. **Real-data UAT** (criteria 1-2; RPT-01 R, RPT-03 R; 15-03 Task 6): needs a **trained registered model (V0/V4) + a TCGA
   slide with a fresh inference + live Qwen + active index**. Not on this host → teammate host, or copy a model + slide here.
   Depends on Phase 14 blocker 1 first (otherwise the real insight falls back on R-CITE-02).
2. **Vietnamese medical review (UI-05, Q-F; 15-03 Task 7)**: needs a named native Vietnamese medical reviewer. Packet ready:
   `experiments/i18n/build_vi_review_packet.py` (554 items) → reviewer CSV → hash-bound record (ADR-61) → flip status.
   Until then VI stays UNVERIFIED and the phase stays open (criterion 4).
3. **Manual keyboard-only pass** of the assistant UI (record in `15-UAT.md`).
4. **`.env.example`**: `WSI_REPORT_MAX_QA_PAIRS=30`, `WSI_REPORT_OVERVIEW_MAX_PX=1600`, `WSI_REPORT_TOP_K=8`,
   `WSI_REPORT_RENDERER=weasyprint` — user adds them.
5. Formal verification.

### Suggested order on the new branch
1. Phase 14 gap plan for R-CITE-02 (+ EN follow-up) → live re-run → closes SVC-03/06 R and unblocks Phase 15 UAT.
2. Status-panel screenshot capture.
3. With the teammate: run the yield test and the Phase 15 real UAT on their host (or copy data).
4. User: VI reviewer, `.env.example` lines; then formal verification of 11-15.
5. Phase 17 (RAG/safety/systems evaluation): coordinate plan ownership with the teammate first — `dev` already has their
   17-35 wave-1 work.

## 7. Key references
- Phase docs: `.planning/phases/{13,14,15}-*/` (CONTEXT, PLANs, SUMMARYs; live sections dated 2026-10-23).
- Earlier comparison: `.planning/HANDOFF-2026-10-24-dev-vs-track-b.md`.
- Live records: `experiments/benchmarks/{generation_live_smoke,generation_live_smoke_en_13_10,generation_live_followup_en_13_10,assistant_arbitration_live_unload}.json`.
- Open non-merge failures: `docs/TODO.md`, section "Open after the 2026-10-24 `origin/dev` merge".
