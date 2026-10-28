# Phase 18: Hardening, packaging & final documentation - Research

**Researched:** 2026-10-21 (read-only session; Phase 16 was executing in the same checkout, so no suite, benchmark, profiler, server, model load or install was run)
**Domain:** Release engineering for a Python 3.12 + Node app on one local workstation (profiling triage, reproducible setup scripts, documentation-as-tested, provenance-checked Vietnamese report, test-count recording).
**Confidence:** MEDIUM-HIGH. In-repo interfaces and guards were opened and quoted this session (HIGH). Items owned by Phases 14, 15, 16, 17 and the unexecuted Phase 11 plans 11-29..11-32 exist only as CONTEXT/PLAN contracts (MEDIUM, flagged per item below).

<user_constraints>
## User Constraints (from CONTEXT.md)

The full bodies of D-01..D-49 are locked and live in `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md` lines 49-577 (the CONTEXT is the authority; this file does not restate them, to stay within the planner's budget). Their headings are copied verbatim so the planner can cite them. Cross-phase rules R-25..R-40 and the reconciliation R-41..R-51 win over older wording (CONTEXT D-05a, header "Reconciliation 2026-09-29").

### Locked Decisions (headings, verbatim)
- A. **D-01 Consumed artefacts** · **D-02 `experiments/configs/release_v1.yaml`** · **D-03 Post-evaluation change policy (release freeze; ADR-B)** · **D-04 Semantic-equivalence evidence** · **D-05 Honesty of Phase 18 outputs** · **D-05a Cross-phase rules for every Phase 18 script, CLI and test**
- B. **D-06 `src/backend/scripts/perf_triage.py`** · **D-07 Budgets** (B1..B11) · **D-08 New measurements** · **D-09 Tools** · **D-10 Fix selection** (at most 3 fixes) · **D-11 Pre-analysed candidates** (PF-1..PF-6)
- C. **D-12 H-1 `/api/health`** · **D-13 H-2 Nested slide discovery** · **D-14 H-3 Path-leak tests** · **D-15 H-4 ID fuzz** · **D-16 H-5 `python -m wsi_ai.maintenance`** · **D-17 H-6 Lint gate**
- D. **D-18 Deployment target (ADR-A)** · **D-19 Version 1.0.0** · **D-20 `requirements/constraints-linux-py312.txt`** · **D-21 `scripts/bootstrap.sh`** · **D-22 `src/backend/scripts/doctor.py`** · **D-23 `scripts/run_demo.sh`** · **D-24 `src/backend/scripts/reproduce_v1.py`** (R01..R12) · **D-25 Reproduction scope wording** · **D-26 Ollama documentation**
- E. **D-27 `src/backend/tests/test_docs_consistency.py`** · **D-28 `docs/ARCHITECTURE.md` rewritten as the "v1.0" architecture** · **D-29 `docs/DEV_GUIDE.md` sections** · **D-30 `README.md`** · **D-31 `AGENTS.md`** · **D-32 `docs/PLAN.md`** · **D-33 `docs/TODO.md`** · **D-34** (`experiments/README.md` pointer) · **D-35** (`.env.example` files are user-edited)
- F. **D-36 ADR audit** · **D-37 ADR-A "v1 packaging and deployment target"** · **D-38 ADR-B "Post-evaluation change policy (release freeze)"**
- G. **D-39 `docs/v1-report.md`** · **D-40 Required headings** (22 headings) · **D-41 Paper-vs-ours table** · **D-42 Number provenance** · **D-43 Content rules**
- H. **D-44 Demo slides** · **D-45 `demo_smoke.py {select, prepare, run}`** · **D-46 Demo script (report §16)**
- I. **D-47 `collect_test_counts.py`** · **D-48 Where counts are quoted** · **D-49 Baselines**

### Claude's Discretion (verbatim)
- Internal structure of the scripts, the table layout of doctor and triage output, and the exact wording of prose in English docs.
- Whether `doctor.py` reuses `LLMStatusService` or calls the provider directly (D-22).
- Which ≤ 3 fixes to apply among triaged candidates, and how, within D-10/D-11.
- The final list of frozen-tree patterns, as long as it covers every identity-bearing file (D-03).
- Vietnamese phrasing of the report (content rules in D-40..D-43 are fixed), Mermaid vs ASCII diagrams, and extra appendix tables.
- Adding a synthetic smoke test for `benchmark_inference_e2e.py`.
- Where to condense the historical v0.3 TODO items.

### Deferred Ideas (OUT OF SCOPE, verbatim headings)
- Containers or Docker, remote or multi-user deployment, authentication: v2 or out of scope (ADR-A "Revisit if").
- Semantic tuning (Ollama `num_thread`/`num_ctx`/KV cache type, retriever k, evidence budget, prompts): v2 with re-evaluation (U-7/U-10).
- fp16 feature-cache format and an in-RAM per-fold bag cache (Phase 9 deferral): v2.
- Moving tissue-mask and patch persistence into worker jobs (CONCERNS): v2 (DMU), unless triage shows tile failures.
- Other job and process items: the `kb_index_build` job kind; an assistant-data prune CLI; a job cancel endpoint; PID-reuse-robust worker liveness: v2.
- An About/licences UI page: v2 (README plus the `AboutLicences` block suffice).
- The `file_size_bytes` quasi-identifier (a Phase 6 deferral): accepted for v1; ARCHITECTURE §8 documents it; removal goes to v2 DMU-02.
- Stricter tooling: a hash-locked requirements file (`--require-hashes`), a mypy gate, a full-rule ruff gate: v2.
- Report formats: PDF or DOCX export of `docs/v1-report.md`, at the user's request (open question).
- Milestone housekeeping: refreshing `.planning/codebase/*` and `.planning/OVERVIEW.vi.md`, the git tag and the milestone archive go to `/gsd-complete-milestone`.
- Model and RAG extensions: SSE streaming (V2-04), reranker (V2-05), guard model (V2-06), CPTAC external test (V2-02), a ~300-patient cohort (V2-03), pathology foundation encoders (V2-01), FFPE Normal class (V2-07), CT reproduction track (V2-08), VI patient corpus (V2-09), patient-level prediction (V2-10).
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md:507-517) | Research Support |
|----|----------------------------------------|------------------|
| DOC-01 (R) | Measured bottlenecks are profiled and fixed. Setup reproducible from a clean venv: extras, weights CLI, Ollama pulls with digests, dataset builder and downloader, index build and activate, model registration. | Phase 11/12 interface ledger (XR-06/XR-13); committed-JSON guard findings F-1; lint-gate reality F-2; real-artefact absence F-3; R09 env gap F-4; two-pass constraints F-7; profiling expectations F-12; env audit; budgets read from existing benchmark JSON. |
| DOC-02 (I) | Docs updated: ARCHITECTURE, DECISIONS (ADR-25+), DEV_GUIDE, PLAN (pointer), TODO, AGENTS (counts, rules), README (acknowledgements, licences, honesty levels). | Docs-test parse conventions F-10; ADR numbering F-6; existing doc anchors and the one pre-existing false positive (`docs/DECISIONS.md:1143`); README gaps. |
| DOC-03 (I) | Vietnamese final report `docs/v1-report.md`: paper-vs-ours table, TRAINED-ON-REAL vs SYNTHETIC-TESTED, P1-P11, limitations, demo script. | D-42 snapshot schema must use `artifact_ref` shape F-9; honesty-string normalisation; 96 requirement IDs verified; style template `docs/phase3-report.md`. |
| DOC-04 (I,S) | All suites green, counts recorded: wsi_ai, backend, experiments, vitest, Playwright. | Test baseline and rag-build gap F-7; JSON-reporter field names (vitest verified, Playwright partly assumed); port and ordering constraints F-11; counts-record markers F-10. |
</phase_requirements>

## Project Constraints (from CLAUDE.md / AGENTS.md)

`CLAUDE.md` delegates to `AGENTS.md`, then `docs/TODO.md`, then task docs. Directives that bind research and plans [VERIFIED: AGENTS.md:92-163, 210-215]:
- Docs are navigation aids; verify code before modifying. If code and docs disagree, inspect code, fix the discrepancy, update docs. One source of truth per topic; link instead of duplicating.
- IDs, never paths, in APIs. The FastAPI process must not import torch (tested). Algorithms live in `wsi_ai`; backend orchestrates; `experiments/` imports.
- TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`. Acknowledgement and citation texts come from `wsi_ai.datasets.tcga_nsclc` constants, never retyped.
- Paths come from `WSI_*` (absolute only) or the repo root via `wsi_ai.runtime.paths`; never CWD-relative. Every GPU consumer holds the lease (`gpu_session`: lease, unload Ollama, headroom, CUDA init). Scripts match on `error_code: "gpu_busy"`, never the number.
- Synthetic fixtures must never be reported as performance. Never commit secrets, patient data, slides, embeddings or checkpoints.
- Run the `src/ai` suite on its own (20 s wall-time budgets in `tests/test_dual_path.py` are load-sensitive).
- Project memory: no concurrent GSD phases in one checkout; path-limited commits; defer STATE.md while another phase executes; a user-picked "research in run" is the norm for CONTEXT+REVIEWS-only phases.

## Summary

Phase 18 adds no infrastructure; its risk is not "how to build a script" but **contract collisions with guards that earlier phases already merged**, and **inputs that do not exist yet on this host**. Reading the code this session surfaced twelve such collisions (F-1..F-12 below). The most consequential: (1) Phase 4's committed-JSON hygiene guard rejects URLs, internal IDs, `data/` paths, `<placeholder>/a/b` paths, `/usr/bin/...` and `../` in every `experiments/benchmarks/*.json`, and rejects unregistered `schema` names, so the CONTEXT's `<repo>/<clone>/<data-root>` placeholder convention and `--python /usr/bin/python3.12` command strings would fail; (2) the ruff F/B gate has **76** findings today (not 14), two of them inside `generation/safety/engine.py`, whose bytes feed `RULESET_SHA256` and a pinned fixture, so "0 findings" cannot be reached by editing that file; (3) the real pinned corpus (`data/knowledge/raw`), the real index (`data/indexes/rag`), the KG and the gold set do not exist on this checkout (Phase 11 plans 11-29..32 are unexecuted and the 11-28 pins were acquired elsewhere), so R05/R06 and `release.index_id` are blocked until those land; (4) `register_model.py` refuses any model whose test lock records an access, so R09 after Phase 16's single unlock only works with a temp `WSI_EVAL_LOCKS_DIR`, which D-24's environment table omits.

Everything XR-06/XR-13 needs from Phase 11/12 **exists in code today** (CLI modules, flags, public readers, the private staged validator, the rename boundary); only the real-data runs and the Phase 11-31 activation are missing. The reproduction script and its tests can therefore be built and fully tested on fixtures now, with the real-integration gate deferred to when 11-31 lands (see the ledger and the gates table).

Phase 18 is a closeout phase whose inputs (14, 15, 16, 17) are contract-only. The efficient plan shape is: build tooling and tests that run on fixtures first (dev-now), then fill release/triage/report values once the owning phases land (real-gate), with every missing input becoming `not_measured` or BLOCKED naming its owner (CONTEXT D-01). Planning granularity is `fine`; natural plan seams are listed in "Planning seams and gates".

**Primary recommendation:** Plan Phase 18 as ~10-12 plans in two waves: build and fixture-test every script, guard and doc-test first against today's code (including a hygiene-guard schema registration plan and a lint plan with an explicit hashed-file exemption), then run the real gates in a final plan sequence after Phases 11-31, 14, 15, 16 and 17 have landed, using `$REPO/$CLONE/$DATA_ROOT/$TMP` placeholders (verified to pass the committed-JSON scan) instead of the `<...>` forms.

## Top findings the planner must act on

| ID | Finding | Evidence | Action |
|----|---------|----------|--------|
| F-1 | Committed-JSON guards constrain every new `experiments/benchmarks/*.json` (and `docs/test-counts.json` if scanned). | `experiments/tests/test_benchmark_json_hygiene.py` loops over all benchmark JSON with `spikelib.sanitize` (URL, `^data/`, `tcga_nsclc/`, `/home/`, `/media/`, host and user name tokens, file-extension tokens) and, for registered `MEASUREMENT_SCHEMAS`, `assert_committed_json_clean` (adds `INTERNAL_ID`, `PATIENT_KEY`, `URL_OUTSIDE_ALLOWED_FIELD`, anchored `PATH_LIKE`). Unknown `schema` => "unknown schema" failure. Empirical probe results below. | Register each new schema (`bottlenecks/1`, `api-latency/1`, `repro-run/1`, `demo-smoke/1`, `report-sources/1`, plus names for `phase18_perf_v1.json` and `inference_e2e_v1.json`) in `MEASUREMENT_SCHEMAS` before writing any file (precedent: 10-26). Use `$REPO/$CLONE/$DATA_ROOT/$TMP/$RUNS` placeholders, no URLs, no `/usr/bin/...`, no `../`, role labels instead of IDs. Add a test that routes `docs/test-counts.json` through `assert_committed_json_clean` (it is outside the Phase 4 glob). |
| F-2 | The lint gate reports **76** findings today (baseline in CONTEXT D-17 is 14 at an older commit). | `ruff check --isolated --select F,B --ignore B008 ...` run this session: F811 26, F401 24, B905 15, B007 5, F841 2, B904 2, F821 1, B010 1. Two findings (`generation/safety/engine.py:34` F401, `:314` F841) are in a file in `RULESET_FILES`. | See Pitfall 2 and Open Question 1: exempt the hashed `safety/` files in the gate command (CLI `--per-file-ignores`, allowed with `--isolated`) or take U-7; do not edit them. Re-measure at execution time; Phases 16/17 add code. |
| F-3 | The real knowledge inputs are absent on this host. | `ls data/knowledge data/indexes` => No such file; `knowledge/` has no `kg/` or `eval/`; 11-29..11-32 have PLANs and no SUMMARYs; pins were acquired by `HungPham-VNU` (`knowledge/sources.lock.yaml`). | R05/R06, `release.index_id`, doctor `index.active`/`knowledge.registry` and the demo are real-gates, blocked until 11-31 executes here or the user supplies the raw store. Keep tooling fixture-testable. |
| F-4 | R09 (`register_model.py`) is refused by the live test-lock check once Phase 16 has unlocked the test set; D-24's env table omits three directories R09 needs. | `experiments/register_model.py:119-130, 244-263`: "a model with a touched held-out set is never registered"; the recorded split is resolved through `cv_common.resolve_recorded_path`; `--cv-run/--refit-run/--ablation-run` must be inside `experiments_runs_dir()`. | In R09 set `WSI_EVAL_LOCKS_DIR=$TMP/eval-locks` (empty: access count 0), `WSI_SPLITS_DIR` and `WSI_EXPERIMENTS_RUNS_DIR` to the real directories (read-only), `--models-dir $TMP/models`, `--checkpoint` the real checkpoint dir. Never point the lock dir at the real `data/eval_locks`. Derive the run names from the registered `model_card.json`. |
| F-5 | Phases 14, 15, 16, 17 are contract-only for Phase 18. | Ledger below: `wsi_ai/workers/errors.py`, `settings_factory.py`, `assistant_status.py`, `reporting/`, `experiments/benchmarks/resource_sampler.py`, `evaluation/rag_run.py`, `report_render.json`, `systems_v1.json`, `paper_reference_values.yaml` do not exist. | Every consumer task carries a "code-gate" note naming the owner plan; tests that need them are written against the contract with injectable seams, marked skip-with-reason until the owner lands. |
| F-6 | ADR-25 has no heading; the "R-01..R-40" ledger is now R-01..R-52. | `grep '^## ADR' docs/DECISIONS.md` => ADR-1..24, ADR-26..48 (47 headings); `docs/DECISIONS.md:343` "ADR-25 is reserved for Phase 14". STATE.md: "R-01..R-52". | Number ADR-A/B at execution as max+1 after every earlier phase landed; the contiguity test passes only after Phase 14 writes ADR-25 and Phases 11/12/16/17 add theirs. The traceability table should cover R-01..R-52, not R-40. |
| F-7 | The default `src/ai` suite is not green in the working venv, and the constraints file has a chicken-and-egg. | AGENTS.md:171 "218 failed or errored" (missing `[rag-build]`: beautifulsoup4, lxml, pypdf); `pip list` shows none of them installed. Constraints generated from this venv would leave them unpinned. | Generate constraints with a two-pass flow (unconstrained install into a scratch venv, freeze, then constrained re-install and diff). Record `docs/test-counts.json` on a venv with all extras installed (user-approved install). |
| F-8 | `wsi_ai.__version__` is not only in `software` blocks. | `knowledge/index_build.py:36,755` (`"wsi_ai_version": _WSI_AI_VERSION` in the manifest `runtime` block), `evaluation/run_manifest.py:186`, `inference/synthetic_fixture.py:242`. `RagIndexIdentity` fields (`knowledge/identity.py:169-179`) exclude it, so `idx_` is safe. | Keep D-19; add a regression test that patches `wsi_ai.__version__` and asserts `index_id`, `feature_id`, `inference_id` are unchanged; refresh editable installs (`importlib.metadata` reads installed metadata, stale until reinstall). |
| F-9 | D-42's snapshot schema and honesty-level equality clash with the privacy profiles and real artefact strings. | `privacy.artifact_ref` (`privacy.py:291-304`): committed JSON cites ignored artefacts only as exactly `{artifact, sha256}`; `experiments/runs/` as a path is `PATH_LIKE` (`privacy.py:115`, `:311-313`). Honesty strings seen: `"REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"` (12 D-44), `"SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"` (14 plan). | Snapshot rows: `origin: {artifact, sha256}` plus a separate `pointer`; the checker maps logical name to path via `wsi_ai.runtime.paths`. Normalise honesty strings to their leading enum token and flag mixed-label artefacts explicitly. |
| F-10 | Docs tests need machine anchors the current docs do not have. | `docs/ARCHITECTURE.md:580-601` groups routes with shorthand (`/slides/{id}/tissue-mask[/{mask_id}[/overlay]]`, "POST/GET"); counts are free prose in AGENTS.md:170-173, DEV_GUIDE "Testing". | Rewrite the API table as one row per route with the exact FastAPI path pattern (`{param}` names normalised); wrap quoted counts in explicit markers (e.g. an HTML comment key per suite) that `test_quoted_test_counts_match_record` reads. |
| F-11 | Port, GPU and ordering contention. | Playwright `global.setup.ts` binds 8000, 8001, 4173, 4174 and needs `dist/`; `run_demo.sh` and R12 use 8000/4173; experiments suite is ~14 min (AGENTS.md:172). | R11 (suites) and R12 (demo) run sequentially; nothing else on those ports; `collect_test_counts.py --check` re-runs everything, budget accordingly. |
| F-12 | Profiling expectations. | Registry tree signature over the real raw layout: 164 dirs, 151 slides, signature walk 0.8 ms (indicative, warm cache, read-only probe this session). Qdrant hydrate spike: 0.59 s for 5000 points (`qdrant_memory.json`). Phase 3: ABMIL forward 0.94 ms (`docs/phase3-report.md:228`). | Expect B11 and P8 within budget; B10 (spawn + model load <= 50% of job wall time) is probably over budget by construction because compute is milliseconds and torch import plus CUDA init dominate: that is an architecture limit (resident worker) that D-10 forbids fixing, so plan verdict `defer`/`accept`, not a fix hunt. [ASSUMED until measured] |

Additional drift to correct in plans: CONTEXT cites `feature_store.py:187` as the publication boundary; the actual checks are at `feature_store.py:198-211` (pattern at `:55`, `STATUS_COMPLETED` at `:72`). `__version__` is at `src/ai/wsi_ai/__init__.py:26` (CONTEXT: `:19`); `FastAPI(version=...)` is at `app/main.py:98` (CONTEXT: `:84`); tmp names are at `feature_store.py:337`, `patch_manifest.py:103`, `checkpoint.py:497`, and `_FileLock` at `feature_store.py:276` (CONTEXT: `:330`, `:94`, `:243`, `:259-284`). The disk has 353 GB free on `/media/Data` and 207 GB on `/` (CONTEXT: 589 GB).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Environment bootstrap, doctor, demo launcher, reproduction orchestrator | CLI / ops scripts (`scripts/`, `src/backend/scripts/`) | Storage (temp trees) | Stdlib-only, outside the API process; torch-free; run from any CWD via `wsi_ai.runtime.paths`. |
| Release manifest, frozen-tree hash, fingerprint recheck | `wsi_ai` library (torch-free `release.py`) | CLI (`python -m wsi_ai.release`) | One implementation in `wsi_ai`; reuses Phase 17's `records.config_fingerprint` / `rag_run.*_payload`. |
| Temp-dir cleanup and disk usage | `wsi_ai` library CLI (`maintenance.py`) | Storage | Operates on the data root; never at app start; never a job kind. |
| Health `app_version`, nested slide discovery | API / Backend | Browser (type only) | `routes/slides.py`, `schemas/slides.py`, `slide_registry.py`; the TS type has no consumer. |
| Path-leak and ID-fuzz tests | API / Backend (tests) | `wsi_ai.privacy` | Route inventory enumerated from `app.routes`; scanning reuses `scan_public_payload`. |
| Bottleneck triage and budgets | CLI script reading committed JSON | `experiments/benchmarks` | Pure aggregation, never measures model quality (R-23). |
| API latency, vision predict e2e | CLI scripts (in-process TestClient; worker subprocess) | Worker / GPU lease | Measurements need the lease order (R-26) and temp jobs/assistant/audit dirs. |
| Docs consistency, report provenance, test-count record | Test + CLI (`report_sources.py` library, `check_report_sources.py`) | Git (tracked-ness check) | Docs are verified by parsing; numbers resolve to tracked artefacts or the committed snapshot. |
| Demo (select/prepare/run) | CLI script + running API | Frontend preview, Ollama | API-level rehearsal; UI steps stay manual in the report. |
| Frontend serving in demo | Frontend dev/preview server (`vite preview` + `/api` proxy) | API | No FastAPI static mount (D-18). |

## Standard Stack

No new runtime dependency is added (CONTEXT domain boundary). Versions below were read from the installed environment this session.

### Core
| Library / tool | Version | Purpose | Why Standard |
|----------------|---------|---------|--------------|
| Python | 3.12.3 (`/usr/bin/python3.12`) | One venv for API, worker, experiments | `python3.12 -c "import venv, ensurepip"` works [VERIFIED: probe this session]. |
| pip | 26.2.1 | `pip install -c constraints`, `pip freeze --exclude-editable` | `--exclude-editable` flag present [VERIFIED: `pip freeze --help`]. |
| pytest | 9.1.1 | All three Python suites, junitxml | [VERIFIED: `pip list`]. |
| ruff | 0.16.8 | F/B lint gate | [VERIFIED: `pip list`; gate run this session]. |
| FastAPI / Starlette TestClient | fastapi 0.141.1, httpx 0.28.1 | Route inventory (`app.routes`), `profile_api.py`, leak and fuzz tests | [VERIFIED: `pip list`]. |
| PyYAML | 6.0.3 | `release_v1.yaml` | Already a core `wsi-ai` dependency (`src/ai/pyproject.toml`). |
| Node / npm | 24.18.0 / 11.16.0 | `npm ci`, vite build, vitest, Playwright | [VERIFIED: `--version`]. |
| vite / vitest / Playwright | 5.4.21 / 2.1.9 / 1.63.0 | Frontend build, unit tests, browser tests | [VERIFIED: `node_modules/*/package.json`]. |
| Ollama | 0.32.4 | External digest-pinned runtime | [VERIFIED: `ollama --version`]; `ollama list` shows `qwen2.5:7b-instruct-q4_K_M` (`845dbda0ea48`) and `bge-m3:567m` (`790764642607`). |
| torch / torchvision | 2.14.0 / 0.29.0 | Worker only | [VERIFIED: `pip list`]; `nvidia-*` 13.x wheels present. |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| WeasyPrint / Jinja2 | 70.0 / 3.1.6 | PDF report | Installed from the Phase 4 spike; the `report` extra is declared by 15-CONTEXT D-45 (`15-CONTEXT.md:316`: `report = ["weasyprint>=70,<71", "jinja2>=3.1"]`, contract-only) and absent from `src/ai/pyproject.toml` today. |
| qdrant-client / networkx | 1.19.1 / 3.6.1 | `rag` extra | Installed [VERIFIED: `pip list`]. |
| beautifulsoup4, lxml, pypdf | not installed | `rag-build` extra | Declared in `src/ai/pyproject.toml` (`rag-build = [...]`); needed by index build normalisers; see Package Legitimacy Audit. |
| `pdftotext`, `pdffonts`, `pdftoppm` | poppler-utils | D-04(d) PDF equivalence | Present at `/usr/bin` [VERIFIED]. |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Hand-written JSON-pointer resolver | `jsonpointer` package | New dependency is forbidden; RFC 6901 is ~15 lines (`~0`, `~1` unescape). This is the one acceptable hand-roll. |
| `--ignore B905` in the gate | `strict=False` edits | CONTEXT D-17 fixes the gate command; `strict=False` is behaviour-identical to today's default. |
| py-spy / scalene | `cProfile`, `-X importtime`, `ResourceSampler` | Rejected by D-09. |
| `uv` | pip + venv | `uv` exists but is not part of the documented setup (CONTEXT). A second `uv`-made venv at the repo-root `.venv` exists (3.12.3); it is not the app venv. |

**Installation:** none for Phase 18 itself. Users run `bash scripts/bootstrap.sh` (D-21).

**Version verification:** versions above come from `pip list`, `node_modules` metadata and `--version` probes in this session, not from training memory.

## Package Legitimacy Audit

Phase 18 installs nothing new. The only packages the phase's reproduction path newly pulls into the *main* venv (via the declared `rag-build` extra, Phase 11 `src/ai/pyproject.toml`) were checked with the seam:

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| beautifulsoup4 | PyPI | long-lived; latest release 2026-06-07 | unknown to the seam | crummy.com BS4 page | SUS (`unknown-downloads`) | Keep. Seam lacks PyPI download stats; package is declared by Phase 11. Planner: install is already a user-gated step; add a `checkpoint:human-verify` before installing. |
| lxml | PyPI | long-lived; latest release 2026-09-02 | unknown to the seam | github.com/lxml/lxml | SUS (`unknown-downloads`) | Keep; same gate. Phase 11 raised the floor to 6.1.3 for an XXE fix (`pyproject` comment). |
| pypdf | PyPI | latest release 2026-10-17 (4 days old) | unknown to the seam | github.com/py-pdf/pypdf | SUS (`too-new`, `unknown-downloads`) | Keep; same gate. The constraints file will pin whatever resolves at install time: check the pinned version is not a brand-new release. |

**Packages removed due to [SLOP] verdict:** none.
**Packages flagged as suspicious [SUS]:** beautifulsoup4, lxml, pypdf (seam signal is missing download statistics, not a legitimacy defect; flagged per protocol). `httpx2 2.13.1` is a transitive dependency of `huggingface_hub` (pulled by timm) that will appear in the freeze [VERIFIED: `pip show httpx2` "Required-by: huggingface_hub"]; it is not a project dependency.
*The constraints file records already-installed packages only; no package name in this research came from web search or training memory.*

## Architecture Patterns

### System Architecture Diagram

```
                       (frozen after Phases 16/17)
 Phase 4..17 artefacts ──────────────────────────────────────────────┐
  code + committed JSON/YAML + git-ignored data/runs                  │
        │                                                             ▼
        │            ┌──────────────────────────────┐   release_v1.yaml (IDs, digests, sha256 only)
        ├──────────► │ wsi_ai.release               │◄──── frozen_tree hash, rcfg/gcfg recheck,
        │            │ freeze | check               │      registry sha == Phase 16 sha (R-29)
        │            └──────────────┬───────────────┘
        │                           │ check must stay exit 0 after every Phase 18 edit
        │                           ▼
        │   ┌─────────────── hardening + fixes (≤3, non-semantic) ───────────────┐
        │   │ health app_version · tree-signature discovery · path-leak/ID-fuzz  │
        │   │ maintenance du/prune-tmp · lint gate · version 1.0.0               │
        │   └──────────────┬─────────────────────────────────────────────────────┘
        │                  ▼
        │   perf_triage ──► bottlenecks_v1.json   profile_api ──► api_latency_v1.json
        │   (SOURCES table, budgets B1..B11)       inference_e2e ─► inference_e2e_v1.json
        │                  │ before/after + D-04 evidence ──► phase18_perf_v1.json
        │                  ▼
        │   bootstrap.sh ► doctor.py ► run_demo.sh      freeze_constraints.py ► constraints-linux-py312.txt
        │                  │
        │                  ▼
        │   reproduce_v1.py  (refuses dirty tree / busy GPU; clone at HEAD; temp roots)
        │     R01 bootstrap ─ R02 doctor ─ R03 weights ─ R04 Ollama digests
        │     R05 sources validate+verify (offline, raw read-only)
        │     R06 index build ► index verify --audits --reembed ► activate(temp) ► retrieval.cli open
        │     R07 cohort verify ─ R08 feature identity ─ R09 register(temp) ─ R10 doctor full
        │     R11 collect_test_counts ─ R12 app + demo_smoke ──► repro_v1.json (REAL-VERIFIED?)
        ▼
 docs (ARCHITECTURE, DEV_GUIDE, DECISIONS, README, AGENTS, TODO, PLAN)
   ▲ checked by test_docs_consistency (routes, settings, error codes, ADRs, links, counts, STEPS)
 docs/v1-report.md ◄─ [Sxx] markers ─► report_sources.parse/check ◄─ v1_report_sources.json (snapshot)
   ▲                                                                   ▲ artifact_ref + sha256 of ignored runs
 docs/test-counts.json ◄── collect_test_counts.py (junitxml, vitest json, playwright json, tsc, vite, ruff)
```

### Recommended Project Structure (new files; CONTEXT D-06..D-47)
```
scripts/                         bootstrap.sh, run_demo.sh
requirements/                    constraints-linux-py312.txt
src/ai/wsi_ai/                   release.py, maintenance.py, evaluation/report_sources.py   (torch-free, stdlib+PyYAML)
src/ai/tests/                    test_release.py, test_maintenance.py, test_report_sources.py
src/backend/scripts/             doctor.py, perf_triage.py, profile_api.py, freeze_constraints.py,
                                 reproduce_v1.py, collect_test_counts.py, demo_smoke.py
src/backend/tests/               test_doctor.py, test_setup_scripts.py, test_no_path_leaks.py,
                                 test_route_id_validation.py, test_docs_consistency.py,
                                 test_collect_test_counts.py, test_demo_smoke.py
experiments/                     check_report_sources.py, tests/test_check_report_sources.py,
                                 benchmarks/benchmark_inference_e2e.py,
                                 configs/release_v1.yaml
experiments/benchmarks/*.json    bottlenecks_v1, api_latency_v1, inference_e2e_v1, phase18_perf_v1,
                                 repro_v1, demo_smoke_v1, v1_report_sources
docs/                            v1-report.md, test-counts.json
```
Scripts under `src/backend/scripts/` are not a package; tests load them by path with `importlib.util.spec_from_file_location` (precedent: `src/backend/tests/test_seed_e2e_fixture.py:20-32`), and `test_docs_consistency.py` imports `reproduce_v1.STEPS` the same way.

### Pattern 1: Torch-free stdlib CLI with one JSON object and a fixed exit table
**What:** Phase 11's `errors.run_cli` prints exactly one stdout JSON object `{ok, command, error{code, reason, message}|null, paths{absolute}, ...}` and returns a typed exit code [VERIFIED: `knowledge/errors.py:298-345`; constants `EXIT_OK = 0`, `EXIT_USAGE = 2`, `EXIT_INTEGRITY = 3`, `EXIT_UNAVAILABLE = 4`, `EXIT_INTERNAL = 5` at `:47-51`]. Phase 18 scripts (`doctor`, `perf_triage`, `release`, `maintenance`) should follow the same shape and exit tables listed in their decisions (0/1/2).
**When:** every new CLI. **Consequence for the reproduction:** parse the child's JSON (`ok`, `error.code`), match `gpu_busy` by code, and **never copy a child's `paths` block into `repro_v1.json`** (it is absolute by design).

### Pattern 2: Reproduction orchestrator as data
`STEPS` is a module-level tuple of step records (id, title, command template, env builder, post-condition checker). `--dry-run` renders every step's argv and env without running; tests assert on that plan (D-24 tests). `reproduce_v1.STEPS` is imported by `test_docs_consistency.py::test_dev_guide_reproduce_section_matches_steps`. Commands are stored as argv lists, printed through `shlex.quote`, and normalised with placeholders before they reach committed JSON (F-1).

### Pattern 3: Public-boundary-only index verification (XR-06, R-46)
After `index build` returns `published_verified: true` (builder-internal staged validation already ran), the reproduction only calls public readers: `index verify --audits --reembed`, `index activate` in the temp dir, `read_active_index`, `retrieval.cli open`. No planned command or test references `verify_staged_index` or a `.tmp-*` path.

### Pattern 4: Committed-JSON profile (R-43)
Write path: build the dict, run `wsi_ai.privacy.assert_committed_json_clean` **before** writing (same as every earlier writer), then also pass the Phase 4 guard.

### Pattern 5: Docs as tested artefacts
Parse docs with explicit anchors (one row per route; marked counts; `## ADR-N:` headings, same regex family as `src/ai/tests/test_datasets_docs.py` `ADR_HEADING = ^## ADR-(\d+): ...`).

### Pattern 6: Report provenance
`[Sxx]` markers in the body; Appendix A rows `| Sxx | value | unit | artefact | pointer | honesty | note |`; git-ignored sources reach the report only through the committed snapshot (`origin: {artifact, sha256}`).

### Anti-Patterns to Avoid
- **Editing hashed files to satisfy lint:** `generation/safety/*.py`, `privacy.py`, `text/normalize.py`, `router*.py`, `sanitize.py` feed `RULESET_SHA256`/`ROUTER_SHA256` (`safety/ruleset.py:97-120`, hashed with `read_bytes` at `:133`) and are pinned by `tests/fixtures/generation/version_pins.json` (`test_generation_versions.py:32-54`).
- **Pointing `WSI_KNOWLEDGE_DATA_DIR` or `WSI_INDEXES_DIR` at the real data root** during R05/R06 (the builder writes `normalized/`, `staging/` and the published index there).
- **Using `--keep-failed-tmp`** in the reproduction (it would leave the `.tmp-idx_*` the post-condition forbids).
- **Writing a measurement and calling it performance:** system measurements are never model performance (R-23).
- **Resolving data dirs from the CWD:** `Settings` defaults are CWD-relative (`app/core/config.py:30-31` "Relative paths resolve against the process CWD"); scripts pass helper-derived absolute dirs.

## Phase 11/12 interface ledger for the reproduction (XR-06 and XR-13)

Verified this session by opening the files; "exists" means present in this checkout's code.

| # | Interface | State | Evidence (file:line) and verbatim values | Reproduction / test usage |
|---|-----------|-------|------------------------------------------|---------------------------|
| 1 | `python -m wsi_ai.knowledge.sources validate` | **exists** | `knowledge/sources.py:62-63` `prog="python -m wsi_ai.knowledge.sources"`; `:69-79` flags `--knowledge-dir`, `--allow-fixtures`; `_cmd_validate` `:340-367` raises `RegistryError` on any registry, guard, glossary or KG issue; exit table `:9-12` "0 ok; 2 usage, validation or refusal ...; 3 integrity; 4 runtime unavailable; 5 internal error" | R05 step 1: `validate --knowledge-dir $CLONE/knowledge`, expect exit 0 and `ok: true`. Not runnable green here until the KG v1 (11-30) exists: `knowledge/` has no `kg/`. |
| 2 | `sources verify` | **exists** | `:180-201` flags `--knowledge-dir`, `--allow-fixtures`, `--raw-dir` (`action="append"`, "raw root to check (repeatable, first match wins; default knowledge_data_dir/raw)"), `--source-id`; `_cmd_verify` `:545-575`; default `raw_dirs = [settings.knowledge_data_dir / "raw"]` (`:551-554`); failures raise `RawIntegrityError` with `REASONS = frozenset({"raw_missing", "raw_sha_mismatch", "raw_version_conflict"})` (`errors.py:169-171`) | R05 step 2: `verify --knowledge-dir $CLONE/knowledge --raw-dir $DATA_ROOT/knowledge/raw`. `_cmd_verify` calls `KnowledgeSettings.from_env()` unconditionally (`:546`), so a relative `WSI_*` directory in the environment aborts it: export absolute values only. Read-only on the raw tree. |
| 3 | Pins live in the lock | **exists** | `knowledge/sources.lock.yaml` begins `pins:`; 21 pins [VERIFIED: `grep -c source_version` => 21; 11-28 summary "verify 21/21 exit 0"] | The reproduction re-hashes against the clone's copy, never `sources.yaml`. |
| 4 | Umbrella CLI `python -m wsi_ai.knowledge.cli sources|normalize|kg|index` | **exists** | `knowledge/cli.py:44-66`, `main` `:503-516`; `sources` delegates to `sources.main` (`:506-507`) | Equivalent entry; D-24's `-m wsi_ai.knowledge.sources` also works. |
| 5 | `index build` | **exists** | `cli.py:85-116`: `--embedder`, `--device {cpu,gpu}` default `cpu`, `--batch-size`, `--gpu-lease {on,off}`, `--raw-dir` (append), `--normalized-dir`, `--indexes-dir`, `--knowledge-dir`, `--reembed`, `--dry-run`, `--keep-failed-tmp`; `_cmd_index_build` `:244-288`; `BuildRequest` docstring "No `activate` field" (`index_build.py:116`) | R06: `index build --device cpu --knowledge-dir $CLONE/knowledge --raw-dir $DATA_ROOT/knowledge/raw --normalized-dir $TMP/knowledge-data/normalized --indexes-dir $TMP/indexes/rag`. Summary keys: `"index_id"`, `"published_verified": True` (`index_build.py:984-992`); an existing valid index returns `"status": "already_built"` with `published_verified` and no `n_chunks` (`:786-791`): in an empty temp dir the status must be `built`. |
| 6 | Staged validation is private and inside the builder | **exists** | `_index_checks.py:62` `STAGING_NAME_RE = re.compile(r"^\.tmp-(idx_[0-9a-f]{16})-[0-9a-f]{8}$")`; `verify_staged_index(staging_dir, expected_index_id, *, registry, embedder_spec, environ=None)` `:389-431` (staging lifecycle replaces checks 1-2; a `completed` manifest is never accepted); imported at `index_build.py:38`, called at `:872`; shared checks `SHARED_CHECKS` `:360-370` | Reproduction never calls it (test `::test_reproduce_verifies_index_only_via_public_opener`). |
| 7 | Publication boundary | **exists** | manifest rewritten with `STATUS_COMPLETED` (`index_build.py:941-956`), then `os.rename(tmp, final)` (`:966`), then public `verify_index(final, ...)` (`:970-975`); failure before rename removes the tmp dir unless `keep_failed_tmp` (`:976-979`); crash hooks `_publish_checkpoint` at `:870, 886, 924, 957` | R06 post-condition: no `.tmp-idx_*` left in `$TMP/indexes/rag`. A SIGKILL mid-build leaves `.tmp-idx_*` and `.lock-idx_*`: expected and correctly fails R06. |
| 8 | Public reader checks 1-2 | **exists** | `knowledge/index_files.py:151-200` `read_index_manifest(indexes_dir, index_id)`: pattern `^idx_[0-9a-f]{16}$` (`ids.py:27`), directory exists, manifest parses, `status != STATUS_COMPLETED` => `"status_not_completed"` (`:190-193`), `manifest.index_id != index_id` => `"index_id_mismatch"` (`:194-199`) | Doctor `index.active`: `read_active_index` (`:203-237`) + `read_index_manifest` succeed, no hashing (D-22). |
| 9 | Public verifier | **exists** | `index_store.py:309-423` `verify_index(index_dir, *, knowledge_dir=None, audits=False, reembed_embedder=None, environ=None) -> VerifyReport`, never raises; with `audits` it reads normalised docs from `KnowledgeSettings.from_env(environ).knowledge_data_dir` (`:384-398`) | CLI `index verify --index-id <idx> --audits --reembed --indexes-dir $TMP/indexes/rag --knowledge-dir $CLONE/knowledge` (`cli.py:118-128`, `_cmd_index_verify` `:291-353`). **`index verify` has no `--normalized-dir` flag**: its audits find normalised docs only through `WSI_KNOWLEDGE_DATA_DIR`, so R06 must export `WSI_KNOWLEDGE_DATA_DIR=$TMP/knowledge-data` for the verify step too (D-24 already sets it for R05-R06). With `--reembed` it holds `gpu_session(device="cpu", mode="on", ...)` (`cli.py:321-329`) on the temp `gpu.lock`. |
| 10 | Activation | **exists** | `index_store.py:439-541` `activate_index(...)` writes `active.json` atomically under `FileLock(root / ".lock-active")` (`:536-540`); refuses fixtures unless `synthetic_corpus_allowed(environ)` and the dir differs from production (`:509-522`); requires stored audits to pass (`:499-508`); CLI `activate --index-id --note --by --indexes-dir --knowledge-dir` (`cli.py:130-134`) | R06 activates inside `$TMP/indexes/rag`; the real `active.json` is never touched; record its sha256 before and after. |
| 11 | Public opener (Phase 12 wrapper) | **exists** | `retrieval/index.py:168-241` `open_rag_index(settings, index_id=None, *, embedder=None)` delegates to `knowledge_io.open_verified_index` (`:201-208`), then template check and Qdrant hydration; CLI `python -m wsi_ai.retrieval.cli open [--index-id] [--indexes-dir] [--knowledge-dir]` (`retrieval/cli.py:107-110`); `_cmd_open` `:559-587` prints `ok, command, index_id, synthetic, verified, hydrate_ms, n_chunks, embedder, paths`; exit 0, 3 index unavailable/incompatible, 5 internal (`:3-9`, `:567-572`) | R06 final check. Needs a reachable Ollama (query embedder digest check, `index.py:192-200`). `hydrate_ms` is the P8 cold-hydration number that PF-1 would improve. Pass `--indexes-dir`/`--knowledge-dir` flags (exist) as well as the env. |
| 12 | Directory helpers | **exists** | `runtime/paths.py:192-204`: `knowledge_dir`, `knowledge_data_dir`, `rag_indexes_dir` (env `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR`); `_env_dir` `:83-101` raises `PathConfigError` for a relative value | Reproduction exports absolute values only; `resolve_dir_flag` (`knowledge/settings.py:61-72`) resolves relative **flags** against the repo root, never the CWD. |
| 13 | Feature-cache reader (the strict boundary the XR-06 evidence cites) | **exists** | `features/feature_store.py:198` "is not a published feature cache.", `:204-205` `manifest.get("status") != STATUS_COMPLETED`, `:207` feature_id mismatch; `FEATURE_ID_PATTERN = re.compile(r"^feat_[0-9a-f]{16}$")` (`:55`) | Cite `:198-211`, not `:187`. |
| 14 | Real corpus inputs and the real active index | **missing on this host / contract-only** | `data/knowledge/` and `data/indexes/` absent; `knowledge/kg/`, `knowledge/eval/` absent; Phase 11 plans 11-29 (real normalisation approvals), 11-30 (KG v1), 11-31 (real build, activate, `docs/corpus/corpus_report_2026.10.0.md`), 11-32 (docs/ADRs) have PLANs only | `release.index_id`, R05/R06 and `index.active` cannot be filled or run for real until 11-31 lands here (or the user copies the 21 raw files and the KG decisions). Until then run them against the Phase 11 fixture corpus (`wsi_ai/knowledge/testing/corpus`) with `WSI_ALLOW_SYNTHETIC_CORPUS=1` and label the result SYNTHETIC-TESTED. |

Existing Phase 11 CLI summaries print absolute paths in `paths{}`: the reproduction records `checks{}` booleans and sha256 listings, never those blocks.

## Upstream artefact ledger (D-01 consumers)

| Artefact (consumer) | Authority | State today | Planning risk |
|---------------------|-----------|-------------|---------------|
| `experiments/benchmarks/{llm_runtime, embedder_runtime, qdrant_memory, timm_encoders, gdc_download, weasyprint_vi, estimates_ledger}.json` (triage) | Phase 4, committed | **exist** (read this session); shapes vary: spike envelope (`spike-result/1.0`, `honesty_level` at root) or ad hoc | Triage `SOURCES` needs a per-source honesty extractor, not "root `honesty_level`". |
| `heatmap_frame_time.json`, `heatmap_overhead.json` (B1, B4) | Phase 10, committed | **exist**; `heatmap-frame-time/1.0` root honesty `SYNTHETIC-TESTED` (role `dense`); `heatmap-overhead/1.1` has per-entry honesty (`cmu1` REAL-VERIFIED, `dense` SYNTHETIC-TESTED). cmu1 `idle_p95_ms` 11.651, `traffic_p95_ms` 11.879, ratio 1.0196, `ratio_met` true; dense `ratio_upper95` 1.1113 vs limit 1.1, `ratio_met` false | B1 = 11.651 ms against the 14.3 ms budget is within; the dense gate is recorded not met, and REQUIREMENTS still lists XAI-03 as Deferred: report it as the artefact says. |
| `gpu_lease_live.json` (B7) | Phase 5 | **exists**; no `schema` key, `passed`, `scenarios` | B7 source row. |
| `weasyprint_vi.json`, later `report_render.json` (B6) | Phase 4 / 15 | spike **exists**: `render_ms_5p` 238.5 ms, 5 pages; `report_render.json` contract-only | B6 within on the spike; replace when 15 lands. |
| `tcga_resnet_pilot.json` | Phase 7 | **exists**: 171.74 patches/s median, read-wait share median 0.68 | Informative only. |
| `retrieval_real_smoke.json`, `generation_live_smoke.json`, `assistant_e2e_cmu1.json`, `rules_v1_fp_corpus.json` | Phases 12, 13, 14 | only `rules_v1_fp_corpus.json` exists (SYNTHETIC-TESTED); the others are contract-only and carry non-enum honesty strings | `not_measured` with owner; honesty extractor must normalise. |
| `systems_v1.json`, `docs/phase17-report.md`, `eval_protocol_rag.yaml`, `eval_protocol_rag.frozen.json`, `eval_rag_v1.yaml` | Phase 17 (17-04, 17-08, 17-47) | contract-only | D-03 frozen patterns must include `eval_protocol_rag.yaml` and `eval_protocol_rag.frozen.json` (CONTEXT lists `eval_protocol.yaml` and `eval_rag_v1.yaml` only). **Deferred 2026-10-28 (dated note):** `systems_v1.json` and `docs/phase17-report.md` are not produced in v1 (17-47 deferred; 17-04 closes Phase 17 dev-only); the two RAG protocol files exist (joint freeze 48fcac9). |
| `records.config_fingerprint(prefix, obj)`, `rag_run.{rcfg_payload, gcfg_payload, scfg_payload, check_drift}` | Phase 17 (17-05, 17-08 PLANs) | contract-only | `release check` item 2 must call these, not re-assemble the payloads (17-CONTEXT D-01 defines `rcfg_`/`gcfg_` contents; the assembly lives in 17-08). Inject them behind a seam so the check is testable now. |
| `experiments/benchmarks/resource_sampler.py` (D-08(b)) | Phase 17 (17-35) | contract-only | Fall back to `/proc` RSS and `nvidia-smi` sampling with a clear `not_measured` if absent. |
| `paper_reference_values.yaml`, `docs/vision-heldout-report.md`, `test/{test_access.json, ...}`, `model_cards/*.{before,after}.json` | Phase 16 (16-09, 16-02) | contract-only; 16 is executing | Report numbers and demo selection wait for it. |
| `wsi_ai/workers/errors.py` (`KNOWN_ERROR_CODES`), `tests/settings_factory.py::make_test_settings`, `app/services/assistant_status.py::LLMStatusService`, assistant routes and settings (`WSI_ASSISTANT_DIR`, `WSI_AUDIT_DB`, ...) | Phase 14 (14 D-11, D-17, D-18, D-36) | contract-only (only `GET /api/assistant/safety-texts` exists, `routes/assistant.py:29`) | `test_every_api_error_code_is_documented`, `test_every_setting_is_documented`, the isolated Settings builder and the doctor's Ollama probes depend on it. |
| `wsi_ai/reporting/`, `report` extra, `report_pdf` job, UI-05 record | Phase 15 | contract-only; `weasyprint 70.0` + `Jinja2 3.1.6` already in the venv | `bootstrap.sh --extras ...report` must read extras from `pyproject.toml`, not hard-code them. |
| Registered models | Phases 7, 9 | **exist**: `data/models/checkpoints/` holds `tcga_nsclc_v0_abmil_resnet50trunc_v1` and `tcga_nsclc_v1..v5_dual_path_abmil_*` | Deployed id from CONTEXT D-01: `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` (present). |
| Pinned constants | Phases 9, 13, 11 | **exist** | `INFERENCE_PIPELINE_VERSION = "1.1.0"` (`inference/results.py:31`); `LLM_SPECS` entry `tag="qwen2.5:7b-instruct-q4_K_M"`, `digest="845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"`, `licence="Apache-2.0"` (`generation/llm_specs.py:34-40`); bge-m3 digest in `embedder_runtime.json` `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`. |

## Planning seams and gates

CONTEXT proposes two plans; R-37 ("a plan is never split across waves") forbids splitting *a plan* across waves, not producing more plans. `fine` granularity supports splitting along these seams (file sets are independent). Keep the plan IDs 18-01 and 18-02 meaningful for other documents that cite them ("18-01 T1", "18-01" in the XR-06/XR-13 plan lists): publish a consumer plan-ID map in the first plan, as Phase 16 did.

**Wave A, dev-now (runs today on synthetic data and current code):**
1. Hygiene-guard registration: add the new schemas to `MEASUREMENT_SCHEMAS` (and any shape fixtures) in `experiments/tests/test_benchmark_json_hygiene.py` (F-1). Everything else that writes JSON depends on it.
2. `wsi_ai.release` + `release_v1.yaml` skeleton + `test_release.py` (check 2 behind an injectable seam; real values later).
3. `wsi_ai.maintenance` + `test_maintenance.py` (reuse the non-blocking lock probe `index_store._lock_file_is_free` at `:554` and the `_FileLock` pattern at `feature_store.py:276-284`; Phase 11's `index prune --clean-tmp` already reaps `.tmp-idx_*`, so delegate or at least probe the same `.lock-idx_*`).
4. Hardening: `/api/health` `app_version` + `data_dir_ok` (`routes/slides.py:16-22`, `schemas/slides.py:25-28`, `api.ts:31-35`); tree-signature discovery (`slide_registry.py`); `test_no_path_leaks.py`; `test_route_id_validation.py`.
5. Lint plan (F-2) with the explicit hashed-file exemption.
6. Version bump + `freeze_constraints.py` + `bootstrap.sh` + `doctor.py` + `run_demo.sh` + `test_doctor.py` + `test_setup_scripts.py` (dry-run level).
7. `perf_triage.py` (+ tests) and `profile_api.py` (+ synthetic smoke).
8. `reproduce_v1.py` skeleton: `STEPS`, env builder, dry-run, refusal checks, post-condition checkers, tests including the two review tests (fixture-level).
9. `report_sources.py`, `check_report_sources.py` and tests on a fixture report; `collect_test_counts.py` parsers and tests; `demo_smoke.py select` on fixture predictions.
10. Docs tests first (expected to fail), then rewrite docs against the code that exists.

**Wave B, real-gates (need other phases or the user):**
- Real triage inputs and `bottlenecks_v1.json`: need 14/15/17 outputs; otherwise rows are `not_measured`.
- `release_v1.yaml` real values and `release freeze`: after 17-04 and 11-31.
- Fix selection and D-04 evidence: needs GPU lease, Ollama idle, real dev slides and index.
- Clean-checkout reproduction (U-1): needs F-3 resolved, commits of the Wave A work (the script refuses a dirty tree), GPU/Ollama idle, user approval.
- Demo `prepare/run`, report numbers and Appendix A snapshot: need 14, 15, 16, 17 and U-3.
- `docs/test-counts.json`: after everything else, from a venv with all extras; `--check` after the final commit.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Leak / path / barcode scanning | a private regex | `wsi_ai.privacy.scan_public_payload`, `scan_committed_json`, `assert_committed_json_clean`, `TCGA_BARCODE`, `GDC_UUID`, `PATH_LIKE` | Pattern changes are additive and hashed by Phase 13; private regexes drift. Phase 18 must not edit `privacy.py` (CONTEXT D-05a). |
| Config fingerprints | `hashlib` of ad hoc JSON | Phase 17 `records.config_fingerprint` and `rag_run.*_payload` | `ensure_ascii=False` and `sort_keys` details are fixed there (17-05 plan `:26`). |
| Non-blocking lock probe for tmp pruning | `os.path.exists` | `wsi_ai.runtime.filelock.FileLock` / `index_store._lock_file_is_free` | flock with `LOCK_EX|LOCK_NB` is the established protocol (`feature_store.py:276-284`). |
| Atomic publish of docs/JSON | write in place | `wsi_ai.knowledge._fsio.atomic_write_bytes` pattern (tmp + `os.replace`) | Used by `activate_index`. |
| Repo/dirs resolution | `Path.cwd()` | `wsi_ai.runtime.paths` (`repo_root`, `knowledge_dir`, `rag_indexes_dir`, `gpu_lock_path`, ...) | CWD-independence is a cross-phase rule (R-25/R-42). |
| GPU/Ollama idle check | `nvidia-smi` parsing | `wsi_ai.runtime.gpu_lease.read_holder(<lock path>)` (never probes the flock) and Ollama `/api/ps` | `read_holder` takes the lock file path and reads the `.json` sidecar (`gpu_lease.py:91-121`). |
| Test-count parsing | scraping console output | pytest `--junitxml`; vitest `--reporter=json` (`numTotalTests`, `numPassedTests`, `numFailedTests`, `numPendingTests` [VERIFIED: vitest 2.1.9 source `dist/chunks/index.DsZFoqi9.js:4316-4389`]); Playwright `--reporter=json` | Console formats change. |
| Frozen-tree / sha256 / canonical JSON | custom hashing schemes | `hashlib.sha256` over the D-03 line format; `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":"))` | One canonical form (R-50 style). |
| Version string | a second constant | `importlib.metadata.version("wsi-backend")` | CONTEXT D-19. |
| RFC 6901 pointer resolution | `jsonpointer` package | a 15-line local resolver | New dependencies are out of scope. |
| Shell command quoting | f-strings | `shlex.quote` / argv lists, `subprocess.run([...])` with no `shell=True` | Repo path contains `02. project`. |

**Key insight:** this phase is mostly glue around guards that already exist; every hand-rolled variant is a second definition that the next phase's freeze will not protect.

## Runtime State Inventory

Phase 18 is not a rename, but D-19's version bump touches metadata that lives outside the tracked files.

| Category | Items Found | Action Required |
|----------|-------------|-----------------|
| Stored data | `wsi_ai_version` appears in index manifests' `runtime` block (`index_build.py:755`), run manifests' software snapshot (`run_manifest.py:186`), synthetic fixture and feature manifests' `software` blocks. None is part of `idx_`/`feat_`/`inf_` identity (`knowledge/identity.py:169-179`; CONTEXT D-19 for the other two). | None (code edit only); add the identity-invariance regression test (F-8). |
| Live service config | None: Ollama store and models are untouched (digest-checked only). | None. |
| OS-registered state | None (no service manager, per ADR-A). | None. |
| Secrets / env vars | `src/backend/.env` is loaded by pydantic-settings (`config.py:24`) and can change effective values; it must not be read or echoed. `.env.example` files are user-edited (D-35, U-2). | Doctor reports only whether `.env` exists. |
| Build artifacts / installed packages | Editable-install metadata: venv reports `wsi-ai==0.2.0` and `wsi-backend==0.3.0`; `importlib.metadata.version("wsi-backend")` stays stale until `pip install -e` is re-run. `package-lock.json` carries `"version": "0.1.0"`. Built `dist/` of the frontend. | Refresh editables (`--no-deps`, user-gated like any install) and `npm version 1.0.0 --no-git-tag-version`; rebuild `dist/`. Test expectations compare against installed metadata, so run them after the refresh. |

## Common Pitfalls

### Pitfall 1: Committed JSON fails the Phase 4 guard
**What goes wrong:** `repro_v1.json`/`demo_smoke_v1.json`/`api_latency_v1.json` land and `test_benchmark_json_hygiene.py` fails ("unknown schema", `url`, `path`, `INTERNAL_ID`).
**Why:** the guard globs every benchmark JSON. Probe results this session (`scan_committed_json` / `spikelib.sanitize(forbid_internal_ids=True)`): `<repo>/src/backend/scripts/doctor.py` and `<data-root>/knowledge/raw` => `PATH_LIKE` (the `>` before `/` counts as a boundary and two segments follow); `<clone>/knowledge` ok; `$DATA_ROOT/knowledge/raw`, `$CLONE/knowledge`, `$REPO/src/backend/scripts/doctor.py`, `src/backend/scripts/doctor.py` ok; `--python /usr/bin/python3.12` => `PATH_LIKE`; `../backend/.venv/bin/python` => `PATH_LIKE`; `http://127.0.0.1:8000` => URL in both profiles; `slide_0123456789abcdef` => `INTERNAL_ID`; `pat_0123456789abcdef` => `PATIENT_KEY`; `experiments/runs/<run>/...` => `PATH_LIKE` in the committed profile; `data/models/checkpoints` and `label.csv` => path in both.
**How to avoid:** placeholders `$REPO`, `$CLONE`, `$DATA_ROOT`, `$TMP`, `$RUNS`; `--python python3.12` in recorded commands; no URLs (record "loopback" instead); role labels (`demo_luad`, `dev_slide_1`); register schemas first.
**Warning signs:** the failure message names the JSON pointer, never the text.

### Pitfall 2: The lint gate touches a hashed file
**What goes wrong:** removing the unused import at `generation/safety/engine.py:34` (F401) or the unused `exc` at `:314` (F841) changes `RULESET_SHA256`, fails `test_versioned_artifacts_pinned`, and (via `identity.py:261`) changes `ins_`/`ans_` identities and `gcfg_`.
**Why:** `RULESET_FILES` includes `("wsi_ai.generation.safety", "engine.py")` (`ruleset.py:104`) and the digest reads bytes (`:133`); CONTEXT D-17 says a frozen-file byte edit needs only a `freeze --reason` and check 2, which is wrong for these files because check 2 would fail.
**How to avoid:** keep the gate command exactly as D-17 but add one CLI `--per-file-ignores` per rule code, `--per-file-ignores "src/ai/wsi_ai/generation/safety/engine.py:F401" --per-file-ignores "src/ai/wsi_ai/generation/safety/engine.py:F841"` (works with `--isolated`), with a recorded reason, or obtain U-7. (Corrected 2026-10-21, plan-check iteration 2: ruff 0.16.8 refuses a comma-joined code list after the colon with exit 2, "Expected <FilePattern>:<RuleCode> pattern"; the repeated-flag form passes `engine.py` and the full gate then reports 74 findings, all in files owned by the lint plans.) Do the same for any later finding in the hashed set (`safety/*.py`, `privacy.py`, `text/normalize.py`, `router.py`, `router_patterns.py`, `sanitize.py`).
**Classification of the other 74 (measured):** 29 in `experiments/tests` (26 are F811 from a fixture imported then used as a parameter: `test_train_mil_contracts.py`), 5 in `experiments/spikes`; the rest in `src/ai/wsi_ai` and `src/backend/app`. Mechanical and non-semantic: unused imports (note `lxml.etree` at `knowledge/_jats.py:17` is under `TYPE_CHECKING`), B905 via `strict=False` (identical to today's default), B007 loop-variable renames (`_`), B904 `from None`, one byte-identical duplicate `glossary_vi_warnings` definition (`knowledge/kg.py:1035` and `:1053`; delete one), unused local `alive` (`retrieval/selection.py:206`). **Not mechanical:** `evaluation/gold.py:1056` F821 `repo_root` is undefined, but the call sits in `try: ... except Exception: # noqa: BLE001` returning None, so it silently never finds `data/eval/gold_v1_drafts/quotes.yaml`; adding the import changes behaviour when that git-ignored file exists. Treat as a defect owned by Phase 11/12/17 (fix with a test and a recorded deviation, or `# noqa: F821` plus a defect note).

### Pitfall 3: Reproduction writes into the real stores or verifies nothing (XR-13)
**What goes wrong:** defaults point at `<clone>/data/...`, which is empty, so `sources verify` fails `raw_missing`; or the real data root is exported and `normalized/`/`staging/`/the index land in it.
**How to avoid:** the D-24 split exactly: real raw only as `--raw-dir`, `WSI_KNOWLEDGE_DATA_DIR=$TMP/knowledge-data`, `--normalized-dir $TMP/knowledge-data/normalized`, `--indexes-dir $TMP/indexes/rag` (also `WSI_INDEXES_DIR`), `WSI_KNOWLEDGE_DIR=$CLONE/knowledge`; unset `WSI_RAG_INDEX_ID` and `WSI_ALLOW_SYNTHETIC_CORPUS`; no `sources check`/`fetch`. Record before/after sha256 of the raw listing, the clone lock and the real `active.json`; assert nothing was created under `$DATA_ROOT/knowledge`.

### Pitfall 4: Clone-relative defaults for non-knowledge steps
`data_root()` is `repo_root() / "data"` and is **not overridable** (`paths.py:120-122`; `WSI_DATA_DIR` means the raw slide dir). In the clone `repo_root()` derives from `Path(__file__).resolve().parents[4]` (`:111`), so the clone's `data/` is empty. Every step that reads real data must export the matching `WSI_*` variable (all listed in `_DIR_ENV_VARS`, `paths.py:53-65`): R03 `WSI_ENCODER_WEIGHTS_DIR`; R07 `WSI_DATA_DIR`; R08 `WSI_PROCESSED_DIR` (read-only copy or the real one with an mtime snapshot guard); R09 per F-4; R12 per D-24.

### Pitfall 5: R09 refused after the held-out unlock
See F-4. `_live_lock_problems` (`register_model.py:244-263`) refuses any model whose lock records an access. Use a temp `WSI_EVAL_LOCKS_DIR`; the registrar then reads count 0 from an empty dir (`TestLock` only creates directories on the write path, `test_lock.py:179`). The card produced by this reproduction says "Held-out test: not yet evaluated" and is not byte-equal to the real evaluated card: compare `model_id` and weights sha256 only.

### Pitfall 6: Doctor and gate semantics on a mixed venv
`src/backend/.venv/pyvenv.cfg` says `version = 3.14.6` (miniconda home) while `bin/python` is a symlink to `/usr/bin/python3.12` [VERIFIED]. `python.venv_config` must compare `pyvenv.cfg` `version` with the running interpreter and warn, not fail. A second, uv-created `.venv` exists at the repo root (3.12.3): doctor and docs must name `src/backend/.venv` as canonical.

### Pitfall 7: Constraints file built from the wrong venv
See F-7. Also `freeze` includes `httpx2` and the whole `nvidia-*` set (105 distributions in this venv). `pip freeze --exclude-editable` drops `wsi-ai`/`wsi-backend`; drop `pip`, `setuptools`, `wheel` too (D-20). The CUDA header comment must say torch 2.14.0 matches `==2.14.0` under PEP 440 regardless of the `+cu130` runtime suffix (precedent: `experiments/spikes/constraints-spikes.txt:1-9`).

### Pitfall 8: In-process API profiling is "read-only" only by convention
`create_app` lifespan does `data_dir.mkdir(parents=True, exist_ok=True)` (`main.py:42`) and `processed_dir.mkdir(parents=True, exist_ok=True)` (`main.py:58`) and the app can write caches. Pass explicit temp `jobs`, `assistant`, `audit`; for the real `data_dir`/`processed_dir`, snapshot listings and mtimes before and after (the Phase 14 autouse-guard pattern, 14 D-17) and fail the script if they changed.

### Pitfall 9: Port and process contention
See F-11. Add free-port preflights to `collect_test_counts.py`, `run_demo.sh` and R12; kill process groups on exit (`trap`); never run the Phase 16 or dev app concurrently (`gpu_busy_elsewhere`).

### Pitfall 10: Docs tests that parse prose
`test_quoted_test_counts_match_record` needs explicit markers; `test_every_api_route_is_documented` needs one normalised path per row; `test_documented_wsi_keys_exist` needs an allowlist for non-Settings keys (`WSI_API_PROXY_TARGET` is read by `vite.config.ts`, `WSI_E2E_REPORT` by Phase 14 tests, plus Phase 4/5 spike keys). One pre-existing false positive for the absolute-path check: `docs/DECISIONS.md:1143` contains `file:///` inside a pattern table.

### Pitfall 11: Honesty-level string equality
Artefacts carry non-enum strings (F-9). `check_sources` must compare the normalised leading token and treat mixed labels as the lower level for performance numbers; a `SYNTHETIC-TESTED` row never backs a performance number.

### Pitfall 12: `build_selection.py verify` and `download.py status` in the clone
`verify` takes `--data-dir` (default `$WSI_DATA_DIR` or `<repo>/data/raw`) and re-renders in memory against the clone's committed `SHA256SUMS.v1` and task YAML [VERIFIED: `build_selection.py:393-395, 435`]; export `WSI_DATA_DIR` or pass `--data-dir`. Check each CLI's own exit table (Phase 6 uses 1/2/3).

### Pitfall 13: Time and size surprises
Constraints-based `pip install` into a fresh venv pulls torch and the CUDA wheels; the pip cache here is 7.3 GB and the working venv 6.0 GB (so a reinstall with a warm cache is feasible; a cold one is several GB). `index build` embeds every chunk through CPU Ollama in an empty temp dir (no vector reuse candidate): measure the chunk count first with `--dry-run` (`plan_build` prints `counts`). The experiments suite alone is ~14 min; `--check` repeats all suites.

### Pitfall 14: Demo and vite proxy host
`vite.config.ts` proxies `/api` to `WSI_API_PROXY_TARGET` defaulting to `http://localhost:8000`, while uvicorn binds `127.0.0.1`. `preview.host` inherits `server.host` [CITED: vite.dev/config/preview-options, "Default: server.host"]. Export `WSI_API_PROXY_TARGET=http://127.0.0.1:8000` and pass `--host 127.0.0.1` in `run_demo.sh` so loopback resolution is unambiguous. [ASSUMED: `localhost` resolution order on this host was not probed.]

### Pitfall 15: `test_access_count` is per lock, and there are several locks
Phase 16's vision lock lives at `<eval_locks_dir>/<task_id>/<test_set_sha256>.json` (`evaluation/test_lock.py:4`). Phase 17 adds separate `rag_gold_v1` and `safety_v1` locks (17-08 plan `:32`; a documented second access is possible). `release_v1.yaml: test_access_count: 1` and the exit-checklist invariant must name the vision lock explicitly and report the Phase 17 locks separately.

## Code Examples

### Reproduction environment for R05-R06 (placeholders safe for the committed profile)
Values below are the verified names in `runtime/paths.py:53-65`, `knowledge/settings.py:33-35`, and `cli.py` flags quoted in the ledger.
```python
# Source: ledger rows 1-12 above (verified file:line); placeholder spelling verified against
# privacy.scan_committed_json this session.
def knowledge_env(tmp: Path, clone: Path) -> dict[str, str]:
    return {
        "WSI_KNOWLEDGE_DIR": str(clone / "knowledge"),
        "WSI_KNOWLEDGE_DATA_DIR": str(tmp / "knowledge-data"),
        "WSI_INDEXES_DIR": str(tmp / "indexes" / "rag"),
        "WSI_JOBS_DIR": str(tmp / "jobs"),
        # WSI_RAG_INDEX_ID and WSI_ALLOW_SYNTHETIC_CORPUS are removed from the child env.
    }

R06_BUILD = [
    "python", "-m", "wsi_ai.knowledge.cli", "index", "build", "--device", "cpu",
    "--knowledge-dir", "$CLONE/knowledge",
    "--raw-dir", "$DATA_ROOT/knowledge/raw",              # real, read-only input only
    "--normalized-dir", "$TMP/knowledge-data/normalized",
    "--indexes-dir", "$TMP/indexes/rag",
]
R06_VERIFY = ["python", "-m", "wsi_ai.knowledge.cli", "index", "verify", "--index-id", "{idx}",
              "--audits", "--reembed", "--indexes-dir", "$TMP/indexes/rag",
              "--knowledge-dir", "$CLONE/knowledge"]
R06_ACTIVATE = ["python", "-m", "wsi_ai.knowledge.cli", "index", "activate", "--index-id", "{idx}",
                "--indexes-dir", "$TMP/indexes/rag", "--knowledge-dir", "$CLONE/knowledge"]
R06_OPEN = ["python", "-m", "wsi_ai.retrieval.cli", "open",
            "--indexes-dir", "$TMP/indexes/rag", "--knowledge-dir", "$CLONE/knowledge"]
```
Dry-run test assertions: R05 is exactly `sources validate` then `sources verify`; no argv contains `check`, `fetch`, `verify_staged_index` or `.tmp-`; the real raw dir appears only after `--raw-dir`; no env value for `WSI_KNOWLEDGE_DATA_DIR`/`WSI_INDEXES_DIR` starts with `$DATA_ROOT`; every `WSI_*` directory value is absolute.

### Frozen-tree hash (CONTEXT D-03 line format)
```python
# Source: 18-CONTEXT D-03; hashlib stdlib.
def compute_frozen_tree(repo_root: Path, patterns: list[str]) -> FrozenTree:
    rel = sorted({p.relative_to(repo_root).as_posix()
                  for pat in patterns for p in repo_root.glob(pat) if p.is_file() and not p.is_symlink()})
    files = [(r, hashlib.sha256((repo_root / r).read_bytes()).hexdigest()) for r in rel]
    blob = "".join(f"{r}\0{h}\n" for r, h in files).encode("utf-8")
    return FrozenTree(sha256=hashlib.sha256(blob).hexdigest(), files=files)
```
Exclude `__pycache__`; `knowledge/**` and `experiments/configs/*` patterns are plain globs. Order independence comes from `sorted`; path sensitivity from including the relpath.

### Tree-signature discovery (D-13); measured 0.8 ms for 164 directories on the real layout (indicative)
```python
# Source: probe run this session (os.scandir recursion, follow_symlinks=False).
def tree_signature(root: str) -> int:
    sig: list[tuple[str, int]] = []
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    sig.append((e.path, e.stat(follow_symlinks=False).st_mtime_ns))
                    stack.append(e.path)
    return hash(tuple(sorted(sig)))
```
A new file in an existing nested dir changes only that directory's mtime; this catches it. The current code keys on the top-level mtime only (`slide_registry.py` `discover`: `dir_stat.st_mtime_ns`).

### Route-inventory-driven fuzz (D-15)
```python
# Source: app.routes enumeration; APIRoute from fastapi.routing.
from fastapi.routing import APIRoute
def fuzz_cases(app):
    for r in app.routes:
        if isinstance(r, APIRoute) and r.methods & {"GET", "DELETE"} and r.param_convertors:
            for name in r.param_convertors:
                for bad in ("..%2F..%2Fetc%2Fpasswd", "slide_../../x", "x" * 300, "inf_0000000000000000'"):
                    yield r.path, name, bad
```
Expected status in {400, 404, 405, 422}, never 500, body free of `Traceback` and of `str(tmp_path)`. There are 30 route decorators today (grep across `app/api/routes/*.py`); roughly 20 are parametrised GETs.

### Health extension (D-12)
Current model [VERIFIED: `schemas/slides.py:25-28`]: `class HealthResponse(BaseModel): status: str = "ok"; openslide_version: str | None = None; slides_count: int`. Add `app_version: str` and `data_dir_ok: bool`; the route is `routes/slides.py:16-22`; the TS interface is `api.ts:31-35` and `fetchHealth` has no consumer (`grep -rn fetchHealth src tests` shows only its definition).

### Test-count parsing
```python
# Source: pytest junitxml / vitest JSON field names verified above.
def parse_junit(xml_bytes: bytes) -> dict[str, int]:
    root = ET.fromstring(xml_bytes)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    tot = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for s in suites:
        for k in tot: tot[k] += int(s.get(k, 0))
    return {"collected": tot["tests"], "failed": tot["failures"], "errors": tot["errors"],
            "skipped": tot["skipped"], "passed": tot["tests"] - tot["failures"] - tot["errors"] - tot["skipped"]}
vitest = {"collected": j["numTotalTests"], "passed": j["numPassedTests"],
          "failed": j["numFailedTests"], "skipped": j["numPendingTests"]}
```
For ET parsing of tool output use stdlib only; junit files are generated locally (not untrusted downloads).

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Free-prose test counts in docs | Machine record `docs/test-counts.json` plus marked quotes | this phase | `test_quoted_test_counts_match_record` becomes possible. |
| Tracking pins in `sources.yaml` | Pins in `knowledge/sources.lock.yaml` (`sources-lock/1.0`) | Phase 11 (R-51) | Reproduction R05 targets the lock. |
| Staged check via the public opener | Private `verify_staged_index` + strict public reader | Phase 11 (R-46) | XR-06 resolved in code. |
| CWD-relative path defaults | `wsi_ai.runtime.paths`, absolute-only env | Phase 5 (R-25/R-42) | Scripts must export absolute dirs. |
| Playwright JSON stats | `stats.{expected, unexpected, flaky, skipped}` with `suites[]` [CITED: community reporter and Playwright repo spec; not shown in official docs] | n/a | Parser must tolerate missing fields; verify with `npx playwright test --list --reporter=json` (does not launch browsers) before relying on it. |

**Deprecated/outdated in the CONTEXT:** the "14 findings" lint baseline, the `589 GB` disk figure, several line citations (see drift list), and `WSI_RUN_OLLAMA_TESTS` (dropped for the `ollama` marker, 13 D-04/D-62; pyproject `markers = ["ollama: ..."]`, `addopts = "-ra -q -m 'not ollama'"` in `src/ai/pyproject.toml`).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | B10 (spawn + model load <= 50% of job wall time) will measure over budget because compute is ~1 ms and torch import + CUDA init dominate. | F-12 | If it is within budget there is simply no fix to schedule; if it is over and a user wants a fix, it needs a resident worker (out of scope). |
| A2 | Playwright JSON stats field names `expected/unexpected/flaky/skipped`. | State of the Art | Parser returns zeros; mitigated by a `--list --reporter=json` probe and a fixture test. |
| A3 | `localhost` may resolve to `::1` before `127.0.0.1` on this host (reason for pinning the proxy target and `--host`). | Pitfall 14 | None if wrong; the pin is harmless. |
| A4 | `.lock-idx_*` files remain after a successful build (only `.tmp-idx_*` must be absent). | Ledger row 7 | If they are deleted, the maintenance/du classification is simpler; not verified. |
| A5 | Phases 11-29..32, 14, 15, 16, 17 will land before Phase 18 executes (ROADMAP order). | Planning seams | If not, Wave B tasks become BLOCKED rows with owners (CONTEXT D-01 handles this). |
| A6 | Durations: R01 install, `index build` embed time, suite wall times beyond the ~14 min experiments figure. | Pitfall 13 | Scheduling only. |
| A7 | pypdf's very recent release (4 days old) will be what the constraints file pins if it is installed fresh. | Package audit | Pin a prior stable version after human verification. |
| A8 | The `v1_report_sources.json` redesign (artifact_ref shape) is acceptable to the user in place of D-42's `origin{path,...}`. | F-9 | It is a deviation from the locked wording of D-42; record it as such or ask. |

## Open Questions (RESOLVED)

All eight questions are settled: Q1, Q3, Q4, Q5, Q7 and Q8 by the user's decisions of 2026-10-21 at plan-phase
("user decision N" in the plans), Q2 and Q6 by the plans themselves (planner discretion, no user decision needed).

1. **Lint gate vs the frozen hashed files (F-2, Pitfall 2).**
   - Known: 2 of 76 findings are in `generation/safety/engine.py`, whose bytes are version-pinned.
   - Unclear: whether the user prefers a per-file exemption in the gate command or a U-7 bump (which re-opens Phase 17's freeze).
   - Recommendation: exemption with a recorded reason (no semantic change, no U-7), listed in DEV_GUIDE and in the frozen-tree history note.
   - **RESOLVED (user decision 1, 2026-10-21):** per-file `--per-file-ignores` exemption for `engine.py` (F401, F841; one `--per-file-ignores PATH:CODE` flag per code, see Pitfall 2), no byte edit, no U-7 bump; implemented in 18-12 (`RUFF_GATE_ARGV`, `RUFF_GATE_EXEMPTION_REASON`), applied by the lint plans 18-17/18-18/18-33, recorded in the frozen-tree history by 18-21. Other source-hash-pinned files found later (Phase 11 `fixtures/knowledge/version_pins.json`) follow the D-03 byte-edit rule in 18-18, not this exemption.
2. **Real corpus availability (F-3).**
   - Known: pinned raw, KG, gold and the real index are not on this host.
   - Unclear: whether 11-29..11-31 will be executed here, or whether the user copies `data/knowledge/raw` (21 files) and the KG/gold decisions from the acquiring machine.
   - Recommendation: schedule the reproduction after 11-31; before that run R05/R06 as SYNTHETIC-TESTED against the fixture corpus and say so in `repro_v1.json`.
   - **RESOLVED (plans):** every real gate that needs the corpus depends on 11-31 and halts on an unmet precondition instead of degrading: 18-21 Task 1 (real active index readable) and 18-31 (`data/knowledge/raw` and `data/indexes/rag/active.json` present; `depends_on` includes 11-31). Until then R05/R06 are proven only at fixture level (18-15) and nothing is labelled REAL-VERIFIED.
3. **D-24 environment completeness (F-4, Pitfall 4).** Confirm adding `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` (real, read-only) and a temp `WSI_EVAL_LOCKS_DIR` to D-24's table. Recommendation: yes; record as a CONTEXT clarification, not a new decision.
   - **RESOLVED (user decision 4, 2026-10-21):** added as recommended; R09's environment in 18-16 (`test_r09_env_uses_temp_eval_locks_dir`), with the full per-step environment table in 18-15.
4. **`placeholders` and `--python` in committed JSON (F-1).** D-05a names `<repo>`, `<clone>`, `<data-root>`; the guard rejects two of those forms. Recommendation: `$REPO/$CLONE/$DATA_ROOT/$TMP`; update D-05a wording in DEV_GUIDE, keep the same intent.
   - **RESOLVED (user decision 2, 2026-10-21):** `$REPO`, `$CLONE`, `$DATA_ROOT`, `$TMP` (plus `$RUNS`); implemented in 18-03 (`PLACEHOLDERS`, `placeholderize`, `test_angle_bracket_placeholder_forms_are_rejected_by_committed_scan`), documented in DEV_GUIDE by 18-25.
5. **`demo` block in `release_v1.yaml` (D-02, D-44).** Slide IDs are pseudonymous but derive from a path containing the GDC file id; R-43 forbids internal IDs in committed JSON (YAML is outside that guard). Recommendation: commit role labels and a sha256 over the sorted IDs; resolve IDs at runtime with the D-44 rule. Default to CONTEXT if the user does not object.
   - **RESOLVED (user decision 6, 2026-10-21):** roles + `slide_ids_sha256` + languages only; writer and test in 18-04 (`write_demo_block`, `test_write_demo_block_has_no_slide_ids`), selection and runtime round trip in 18-13 (`demo_smoke select --verify-release`), real block written after U-3 in 18-27.
6. **`phase18_perf_v1.json`, `inference_e2e_v1.json` schema names.** Unspecified in CONTEXT. Recommendation: `phase18-perf/1`, `inference-e2e/1`, registered with the others.
   - **RESOLVED (planner discretion):** `phase18-perf/1` and `inference-e2e/1`, registered with the six other Phase 18 schema names in 18-03 (`PHASE18_SCHEMAS`, `MEASUREMENT_SCHEMAS`) before any writer runs.
7. **`docs/test-counts.json` source environment (F-7).** Main venv after an approved `[rag-build]` install, or a rebuilt venv (U-5)? Recommendation: record from a venv with all extras; keep the clone's R11 result separately in `repro_v1.json` (the clone has no `data/`, so real-data tests skip with reasons while the main checkout has 0 skipped).
   - **RESOLVED (user decision 7, 2026-10-21):** recorded from the main venv after the user-approved `[rag-build]` install (18-20 legitimacy checkpoint and install), by 18-30; the clone's R11 result stays in `repro_v1.json` (18-31). U-5 (keep or recreate the venv) is asked last, at the end of 18-02, with a re-check if the venv is recreated.
8. **ADR coverage table range.** D-36 says R-01..R-40; the ledger now ends at R-52. Recommendation: cover R-01..R-52 ("SUMMARY only" with a reason where no ADR exists).
   - **RESOLVED (user decision 5, 2026-10-21):** the D-36 table covers R-01..R-52, written and tested in 18-26.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12 | bootstrap, all suites | yes | 3.12.3 (`/usr/bin/python3.12`; `venv`+`ensurepip` import OK) | none (3.14 miniconda must be refused, D-21) |
| System Python default | doctor warning | present (miniconda 3.14) | 3.14.6 per `pyvenv.cfg` `home` | n/a |
| Node / npm | frontend, vitest, Playwright | yes | 24.18.0 / 11.16.0 | none |
| Ollama server | R04, R06 (`open`, `verify --reembed`), R12 | binary present | 0.32.4; models `qwen2.5:7b-instruct-q4_K_M` (`845dbda0ea48`), `bge-m3:567m` (`790764642607`) listed | R04/R06/R12 become BLOCKED rows when the server is down |
| NVIDIA GPU | vision predict, lease | yes | RTX 3050 Laptop, 4096 MiB, driver 595.91.07 | CPU is never a silent fallback |
| libopenslide, libpango | openslide, WeasyPrint | yes | `libopenslide.so.0.4.1`, `libpango-1.0.so.0` | none |
| poppler-utils | D-04(d), PDF checks | yes | `pdftotext`, `pdffonts`, `pdftoppm` | none |
| Disk | clone + venv + temp index | yes | 353 GB free on `/media/Data`, 207 GB on `/` | warn < 20 GiB (doctor) |
| RAM | index build, LLM | 15 GiB total, ~6 GiB available at probe | n/a | stop the dev app first |
| `[rag-build]` packages | `index build` normalisers, 218 `src/ai` tests | **no** (bs4, lxml, pypdf absent) | n/a | user-approved install (F-7) |
| Real knowledge raw / index / KG / gold | R05, R06, `index.active`, demo | **no** (F-3) | n/a | fixture corpus for development |
| pip / npm caches | install time | yes | 7.3 GB / 1.2 GB | cold download is several GB |
| `~/wsi-repro-v1` | clone target | does not exist | n/a | script creates it; never deletes |

**Missing dependencies with no fallback:** the real corpus store and the active real index for the real-gate runs.
**Missing dependencies with fallback:** `[rag-build]` (approved install), Phase 14-17 artefacts (rows become `not_measured`/BLOCKED with owners).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (three Python suites), vitest 2.1.9, Playwright 1.63.0, `tsc`, `vite build`, ruff 0.16.8 |
| Config file | `src/ai/pyproject.toml` (`addopts = "-ra -q -m 'not ollama'"`), `src/backend/pyproject.toml` (`testpaths = ["tests"]`, `asyncio_mode = "auto"`), `experiments/pytest.ini` (marker-only; loads `experiments/conftest.py`), `src/frontend/vite.config.ts`, `src/frontend/playwright.config.ts` |
| Quick run command | per task: the touched files only, e.g. `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_release.py` |
| Full suite command | the five AGENTS.md commands below, run sequentially, `src/ai` alone |

There is no single root test command [VERIFIED: AGENTS.md:165-177]:
```bash
cd src/backend && .venv/bin/python -m pytest
cd src/ai && ../backend/.venv/bin/python -m pytest
cd experiments && ../src/backend/.venv/bin/python -m pytest tests
cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build
cd src/frontend && npx playwright test        # build first; ports 8000, 8001, 4173, 4174 free
```
plus the ruff gate from D-17 (with the F-2 exemption) and `python -m wsi_ai.release check`.

### Phase Requirements to Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DOC-01 | frozen tree order-independent, path-sensitive; release check reports changed file; no abs paths/barcodes in YAML; no torch import | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_release.py` | Wave 0 |
| DOC-01 | prune-tmp patterns, young/locked skip, no symlink follow, `du` classes, no torch | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_maintenance.py` | Wave 0 |
| DOC-01 | `/api/health` has `app_version`, `data_dir_ok`, no `data_dir` | integration | `cd src/backend && .venv/bin/python -m pytest -q tests/test_api_slides.py -k health` | exists (update) |
| DOC-01 | nested slide discovery without restart; cache reuse; bounded signature cost | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_registry.py` | exists (extend) |
| DOC-01 | no filesystem paths in any GET or error body; every path param rejects malformed IDs; route inventory complete | integration | `cd src/backend && .venv/bin/python -m pytest -q tests/test_no_path_leaks.py tests/test_route_id_validation.py` | Wave 0 |
| DOC-01 | doctor schema/exit codes, no abs paths, unknown `WSI_*` keys, no mutating Ollama calls, test doubles fail, no torch | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_doctor.py` | Wave 0 |
| DOC-01 | bootstrap dry-run quoting and 3.12 refusal; run_demo binds loopback; constraints filter; reproduce dry-run, dirty-tree refusal, XR-13 offline/read-only/temp test, XR-06 public-opener-only test, GPU-busy refusal; triage budgets and `not_measured`; CWD independence | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_setup_scripts.py` | Wave 0 |
| DOC-01 | every committed benchmark JSON passes the guard | guard | `cd experiments && ../src/backend/.venv/bin/python -m pytest -q tests/test_benchmark_json_hygiene.py` | exists (register schemas) |
| DOC-01 | lint gate | static | `"$PY" -m ruff check --isolated --select F,B --ignore B008 --per-file-ignores "src/ai/wsi_ai/generation/safety/engine.py:F401" --per-file-ignores "src/ai/wsi_ai/generation/safety/engine.py:F841" src/ai/wsi_ai src/backend/app src/backend/scripts experiments` (collect_test_counts.RUFF_GATE_ARGV, 18-12) | n/a |
| DOC-01 | release check on the real tree | real gate | `"$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | after 17-04, 11-31 |
| DOC-01 (R) | clean-checkout reproduction | real gate | `"$PY" src/backend/scripts/reproduce_v1.py --clone-to "$HOME/wsi-repro-v1" --data-root "$REPO/data" --out experiments/benchmarks/repro_v1.json` | after F-3, U-1 |
| DOC-02 | 14 docs-consistency tests | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_docs_consistency.py` | Wave 0 |
| DOC-03 | report source parsing, pointer/value/percent/unused-undefined, requirement coverage, forbidden content, acknowledgement, untracked artefact, no torch | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_report_sources.py` | Wave 0 |
| DOC-03 | CLI exit codes on a fixture report | unit | `cd experiments && ../src/backend/.venv/bin/python -m pytest -q tests/test_check_report_sources.py` | Wave 0 |
| DOC-03 | the real report resolves | real gate | `"$PY" experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | after 16/17 |
| DOC-03 | demo selection deterministic; no barcodes or paths | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_demo_smoke.py` | Wave 0 |
| DOC-04 | junit and vitest parsers, record schema | unit | `cd src/backend && .venv/bin/python -m pytest -q tests/test_collect_test_counts.py` | Wave 0 |
| DOC-04 | all suites green, counts recorded and re-checked | real gate | `"$PY" src/backend/scripts/collect_test_counts.py --out docs/test-counts.json`; then `--check docs/test-counts.json` | last |

### Sampling Rate
- **Per task commit:** the touched test files (each under 30 s; never the `src/ai` or experiments full suites while another phase runs).
- **Per wave merge:** the backend suite and the new `src/ai`/`experiments` test files; the hygiene guard; the ruff gate.
- **Phase gate:** the five suites sequentially plus tsc, vite build, ruff, release check, then `/gsd-verify-work`.

### Wave 0 Gaps
- [ ] `experiments/tests/test_benchmark_json_hygiene.py`: register the new schema names (and shape fixtures) before any benchmark JSON is written (F-1).
- [ ] New test files listed in the map (`test_release.py`, `test_maintenance.py`, `test_report_sources.py`, `test_check_report_sources.py`, `test_doctor.py`, `test_setup_scripts.py`, `test_no_path_leaks.py`, `test_route_id_validation.py`, `test_docs_consistency.py`, `test_collect_test_counts.py`, `test_demo_smoke.py`).
- [ ] A fixture report and fixture artefact set for `report_sources` and a fixture predictions file for `demo_smoke select`.
- [ ] A stub seam for Phase 17 `rag_run.*_payload` and Phase 14 `settings_factory.make_test_settings` (use the existing `conftest.py` `settings` fixture until 14 lands).
- [ ] Framework install: none; `[rag-build]` install needed for a green `src/ai` suite (user-gated).

## Security Domain

`security_enforcement` is enabled (ASVS level 1, block on high) [VERIFIED: `.planning/config.json`].

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (single-user localhost, no auth; ADR-A documents it) | n/a |
| V3 Session Management | no | n/a |
| V4 Access Control | yes (bind and exposure) | uvicorn on `127.0.0.1`, `vite preview --host 127.0.0.1`; `test_run_demo_binds_localhost_only` |
| V5 Input Validation | yes | ID-fuzz test over every parametrised route; typed converters exempt with reasons; `argparse` typed flags; `resolve_dir_flag` for relative flags |
| V6 Cryptography | yes (integrity only) | `hashlib.sha256` for frozen tree, digests; no custom crypto |
| V7 Error handling and logging | yes | error bodies carry no traceback or path (`test_error_responses_contain_no_filesystem_paths`); worker logs never echo question or LLM text (Phase 14) |
| V8 Data protection | yes | `wsi_ai.privacy` scans on responses, committed JSON, report; `patient_key` only |
| V10 Malicious code / supply chain | yes | `pip install -c constraints` (no hashes in v1, deferred), `npm ci` from lockfile, `npm view`/legitimacy audit above; no postinstall beyond the existing `copy-osd-images.js` |
| V12 Files and resources | yes | `prune-tmp` dry-run by default, regex-allowlisted names, no symlink following, flock probe, confined to `--data-root` |
| V14 Configuration | yes | never open or echo `.env*`; report only existence; `env.test_doubles_off` doctor check; `env.unknown_wsi_keys` (`extra="ignore"` hides typos) |

### Known Threat Patterns for this stack
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal / malformed IDs through route params | Tampering, Info disclosure | opaque IDs, 404/422 never 500, fuzz test, no path in bodies |
| Absolute-path or barcode leak into committed JSON/docs/report | Info disclosure | committed profile scan before write; forbidden-content test; placeholders (F-1) |
| Command injection through a path with spaces or metacharacters (`02. project`) | Tampering, EoP | argv lists, `shlex.quote`, `shell=True` never, `set -euo pipefail`, quoted expansions; `test_bootstrap_dry_run_quotes_paths_with_spaces` |
| Destructive prune following a symlink or matching a live staging dir | Tampering, DoS | name regex allowlist, `lstat`, no follow, lock probe, min-age, dry-run default |
| Reproduction clobbers the real registry, locks, raw store or `active.json` | Tampering | clone with `--no-hardlinks`, temp roots, before/after sha256 listings, temp `WSI_EVAL_LOCKS_DIR`, refuse a dirty tree or busy GPU, never delete |
| `ollama pull` replaces a pinned digest | Tampering | no pull by default; `--pull-models` fails closed on a digest mismatch; doctor compares digests with read-only endpoints (`/api/version`, `/api/tags`, `/api/ps`) |
| Test doubles shown as real | Spoofing / Repudiation | doctor `env.test_doubles_off` fails; `run_demo.sh` requires the doctor |
| Exposure beyond loopback | Info disclosure | explicit `--host 127.0.0.1`; CORS stays as configured (`allow_headers=["*"]` is existing and noted in ARCHITECTURE §8) |
| Unpinned dependency drift | Tampering | constraints file, version/age check of fresh pins (A7) |

## Sources

### Primary (HIGH confidence; opened or run this session)
- `.planning/phases/18-.../18-CONTEXT.md` (read in full), `18-REVIEWS.md`, `.planning/REQUIREMENTS.md`, `.planning/STATE.md` (partial), `.planning/research/SUMMARY.md` rows R-37, R-43, R-46, R-51, R-52, `.planning/reviews/2026-09-29-cross-phase/findings.json` (XR-06, XR-13).
- Code: `src/ai/wsi_ai/knowledge/{sources,cli,errors,settings,index_files,index_store,_index_checks,index_build}.py`, `retrieval/{cli,index}.py`, `runtime/{paths,gpu_lease}.py`, `privacy.py`, `features/feature_store.py`, `generation/{llm_specs,versions}.py`, `generation/safety/ruleset.py`, `evaluation/test_lock.py`, `experiments/register_model.py`, `experiments/datasets/tcga_nsclc/build_selection.py`, `experiments/spikes/spikelib.py`, `experiments/tests/test_benchmark_json_hygiene.py`, `src/backend/app/{main,errors}.py`, `app/core/config.py`, `app/api/routes/*`, `app/schemas/slides.py`, `app/services/slide_registry.py`, `src/backend/tests/{conftest,test_paths_parity,test_seed_e2e_fixture,test_api_slides}.py`, `src/frontend/{package.json,vite.config.ts,playwright.config.ts,tests/browser/global.setup.ts,src/services/api.ts}`, `pyproject.toml` files, `AGENTS.md`, `README.md`, `docs/{DECISIONS,ARCHITECTURE,DEV_GUIDE}.md` structure.
- Existing benchmark JSON under `experiments/benchmarks/` (read-only).
- Commands run: `ruff check --isolated --select F,B --ignore B008` (76 findings), `pip list`, `pip show`, `ollama list` (read-only), `git ls-files`, `git check-ignore --no-index`, a regex probe of `scan_committed_json`/`spikelib.sanitize`, a read-only directory-signature timing, `npm`/`node` version probes, `package-legitimacy check`.

### Secondary (MEDIUM confidence)
- Phase 11, 14, 15, 16, 17 CONTEXT and PLAN files for contract-only interfaces (14 D-11/D-17/D-18; 15 D-63 and `report` extra; 16-09 `paper_reference_values.yaml`; 17-05, 17-08, 17-35, 17-47).
- [vite.dev/config/preview-options](https://vite.dev/config/preview-options) (preview.host defaults to server.host).
- [Playwright reporters](https://playwright.dev/docs/test-reporters) (output-file options only; stats names not documented there) and the Playwright repo JSON reporter spec found by search (field names).

### Tertiary (LOW confidence)
- Duration and size estimates (A6); `localhost` resolution (A3).

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH, every version read from the environment.
- Architecture and interface ledger: HIGH for Phases 4-13 code; MEDIUM for Phases 14-17 contracts.
- Pitfalls: HIGH for F-1, F-2, F-4, F-8 (executed or quoted); MEDIUM for F-12 and timing.

**Research date:** 2026-10-21
**Valid until:** about 7 days or until Phase 16 or any Phase 11 plan lands; re-run the ruff baseline, the route inventory and the `ls data/knowledge data/indexes` check at execution time, because Phases 16 and 17 add code and artefacts.
