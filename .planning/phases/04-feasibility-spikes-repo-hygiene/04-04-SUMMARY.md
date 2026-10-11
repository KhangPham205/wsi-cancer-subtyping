---
phase: 04-feasibility-spikes-repo-hygiene
plan: 04
subsystem: infra
tags: [timm, gdc, weasyprint, estimates-ledger, adr-decisions, spike, vietnamese-report]

requires:
  - phase: 04-feasibility-spikes-repo-hygiene
    provides: "04-01 spikelib and benchmark JSON guard; 04-02 tolerance-aware prepare_manifest; 04-03 llm/embedder/qdrant JSONs, ADR-28..30 drafts, installed spike packages"
  - phase: 03-feature-extraction-mil-inference
    provides: "CMU-1 slide, ext_8517d0cebf0b6e74 manifest, the real extractor path measured by SPK-03"
provides:
  - "SPK-03 timm_encoders.json (REAL-VERIFIED, verdict go, fp16 for both encoders, bf16 fails 0.999)"
  - "SPK-04 gdc_download.json (REAL-VERIFIED, verdict direct_api, J2K usable, 0.512 / 1.402 MB/s)"
  - "SPK-05 weasyprint_vi.json (REAL-VERIFIED, verdict go, embedded Noto subsets only, data-only fetcher)"
  - "estimates_ledger.json (estimates-ledger/1.0, 19 entries: 11 measured, 3 derived, 2 analytic, 3 deferred)"
  - "ADR-31 and the user's decisions on ADR-28..31 (28/30/31 Accepted, 29 Accepted amended, D2 kept)"
  - "docs/phase4-report.md (Vietnamese) and final suite counts in AGENTS.md and DEV_GUIDE"
affects: [phase-06-download, phase-08-encoders, phase-12-retrieval, phase-13-llm, phase-15-pdf, phase-16-evaluation]

actuals:
  tokens: 72000
  tasks: 10
  commits: 11

tech-stack:
  added: []
  patterns:
    - "Licence-gated weight fetch (exit 3 without the exact flag) and offline-only encoder run with patched sockets"
    - "Range-resume download with MD5 + Content-MD5 check, verified sidecar, role labels only in committed JSON"
    - "WeasyPrint in a torch-free child process with URLFetcher(allowed_protocols=['data'])"
    - "Estimates ledger whose measured entries are resolving pointers into committed JSON"

key-files:
  created:
    - experiments/spikes/spike_weasyprint_vi.py
    - experiments/spikes/spike_timm_encoders.py
    - experiments/spikes/spike_gdc_download.py
    - experiments/spikes/build_estimates_ledger.py
    - experiments/tests/test_spike_pdf_logic.py
    - experiments/tests/test_spike_encoder_logic.py
    - experiments/tests/test_spike_gdc_logic.py
    - experiments/tests/test_estimates_ledger.py
    - experiments/benchmarks/timm_encoders.json
    - experiments/benchmarks/gdc_download.json
    - experiments/benchmarks/weasyprint_vi.json
    - experiments/benchmarks/estimates_ledger.json
    - docs/phase4-report.md
  modified:
    - experiments/tests/test_benchmark_json_hygiene.py
    - experiments/spikes/README.md
    - docs/DECISIONS.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md
    - AGENTS.md
    - .planning/PROJECT.md

key-decisions:
  - "ADR-28, ADR-30, ADR-31 Accepted as written (user, 2026-10-11)"
  - "ADR-29 Accepted amended (user, 2026-10-11): the measured R-15 verdict stays fallback in the JSON, D2 is kept (q4_K_M, num_ctx 8192, num_thread 12, KV default, keep_alive 10m), the swap failure is an open risk to re-measure before Phase 13 sets LLMSpec pins, q4_K_S stays an unmeasured alternative"
  - "SPK-03 go: fp16 for both encoders (cosine min 0.99998033 and 0.99992288); bf16 fails the 0.999 rule (0.99529687 and 0.99827155), so Phase 8's fallback is fp32, not bf16"
  - "SPK-04 direct_api: the direct GDC API resumed with 206 and matching MD5 on both roles; throughput is low (0.512 and 1.402 MB/s), so the cohort download is a multi-day background job"
  - "SPK-05 go: WeasyPrint 70.0 with embedded Noto subsets only and a data-only URL fetcher in a torch-free child"

patterns-established:
  - "A user-directed deviation from a never-rule is recorded in the README, the report and the SUMMARY, not hidden"
  - "Committed docs cite each number as experiments/benchmarks/<file>.json#/<pointer>, and every pointer is resolved before commit"

requirements-completed: [SPK-03, SPK-04, SPK-05]

coverage:
  - id: D1
    description: "SPK-03: both timm encoders load offline from pinned safetensors with 768-d output, throughput measured on the real extractor path, fp16/bf16 precision against fp32"
    requirement: SPK-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_encoder_logic.py"
        status: pass
      - kind: other
        ref: "jq envelope assertion on experiments/benchmarks/timm_encoders.json plus test_benchmark_json_hygiene.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "SPK-04: two TCGA slides (roles A_j2k, B_jpeg40x) downloaded with Range resume, MD5 and Content-MD5 matched, opened in OpenSlide, decode rates and manifest measured"
    requirement: SPK-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_gdc_logic.py"
        status: pass
      - kind: other
        ref: "experiments/benchmarks/gdc_download.json (role labels only; barcode/UUID grep returns no file)"
        status: pass
    human_judgment: false
  - id: D3
    description: "SPK-05: Vietnamese PDF with only embedded Noto subsets, NFC round trip, remote and local-file probes refused, torch not imported in the child"
    requirement: SPK-05
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_pdf_logic.py"
        status: pass
      - kind: other
        ref: "experiments/benchmarks/weasyprint_vi.json#/results/checks and #/results/fetcher"
        status: pass
    human_judgment: false
  - id: D4
    description: "Estimates ledger: every SUMMARY E row present, measured entries resolve to committed JSON, honesty vocabulary enforced"
    verification:
      - kind: unit
        ref: "experiments/tests/test_estimates_ledger.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "ADR-28..31 statuses match the user's 2026-10-11 reply; phase4-report.md is identifier-clean with 56 resolving pointers; final suites green with counts recorded"
    verification:
      - kind: other
        ref: "Task 10 verify (suites, /api/ps empty, git ls-files data/, identifier regex, 'ADR-31' and 'Tóm tắt trạng thái' present)"
        status: pass
    human_judgment: true
    rationale: "Wording of the ADRs and of the Vietnamese report; only structure, pointers and identifiers are checked mechanically"

duration: "1h 29m (first 04-04 commit 14:51:59Z to last task commit 16:20:57Z, including user checkpoints and the measurement windows)"
completed: 2026-10-11
status: complete
---

# Phase 4 Plan 04: Encoder, GDC and PDF Spikes, Estimates Ledger and ADR Decisions Summary

**timm ConvNeXtV2-T and Swin-T load offline on torch 2.14 and meet the fp16 cosine rule (bf16 does not), the GDC direct API resumes with matching MD5 but delivers only 0.5-1.4 MB/s, WeasyPrint renders Vietnamese with embedded Noto subsets and a data-only fetcher; a 19-entry estimates ledger, the Vietnamese Phase 4 report and the user's ADR-28..31 decisions (ADR-29 amended, D2 kept) close the phase**

## Performance

- **Duration:** about 1h 29m wall-clock (first 04-04 commit `ef47482` at 14:51:59Z, last task commit `4a03842` at 16:20:57Z); this includes the user checkpoints and the measurement windows
- **Tasks:** 10 (1 tracer, 6 auto/tdd including three RED/GREEN pairs, 3 user checkpoints: Tasks 3, 6, 9)
- **Files:** 20 (13 created, 7 modified); 11 task commits
- Executed across three agent segments; this final segment did Task 10 and the plan close-out.

## User replies (verbatim, all 2026-10-11)

- **Tracer gate:** "approved".
- **Task 3 (licence and weights fetch):** the user first replied "fetched", then interrupted with "you fetch for me". On that explicit instruction the **orchestrator** ran `fetch --accept-license cc-by-nc-4.0` at 2026-10-11T15:04:59Z (exit 0, 11 s, `torch_hub` for both pins). This is recorded as the user's acceptance of CC-BY-NC-4.0 for **strictly non-commercial course use**. It is a user-directed deviation from the Task 3 acceptance criterion and from the threat-model mitigation T-04-23 ("the flag is typed by the user"). Weights verified: 114561694 B (sha256 `6652fd90...c2a9`) and 114286722 B (`ccf22229...aa1f`). `--unload-ollama` consent was not explicitly given; `/api/ps` was empty, so it was a no-op (`ollama_models_unloaded_count` 0).
- **Task 6 (download decision):** "a-b (Recommended)" (roles A and B, no slide C) and "--min-slide-mib 100 (Recommended)".
- **Task 9 (ADR decision):** the user selected "Accept 28/30/31, amend 29 (Recommended)". The accepted option text, used as the amendment: "Accept ADR-28, 30 and 31 as written. Amend ADR-29 to keep D2 (qwen2.5:7b-instruct-q4_K_M with num_ctx 8192, 12 threads, keep_alive 10m), record the swap failure as an open risk to re-measure before Phase 13 sets its pins, keep q4_K_S as an unmeasured alternative, then accept it."

## Per-spike verdicts (copied from the committed JSON)

| Spike | JSON | Verdict | Key facts |
|-------|------|---------|-----------|
| SPK-03 timm | `experiments/benchmarks/timm_encoders.json#/decision` | `go` | offline load ok for both, shape [2, 768], `head_equivalence_max_abs_diff` 0.0, `torch_hub` download, precision fp16 for both; real-path 283.25 (ConvNeXtV2-T) and 357.75 (Swin-T) patches/s against a 519.94 ResNet-50 baseline |
| SPK-04 GDC | `experiments/benchmarks/gdc_download.json#/decision` | `direct_api`, `j2k_usable` true | `A_j2k` 375480752 B at 0.512 MB/s, `B_jpeg40x` 167494880 B at 1.402 MB/s; both resumed with 206 at the exact offset; MD5 and Content-MD5 match; J2K read 38.7 vs JPEG 165.4 regions/s |
| SPK-05 WeasyPrint | `experiments/benchmarks/weasyprint_vi.json#/decision` | `go` | `only_embedded_noto_subsets` true, `vi_roundtrip_ok` true, `refused_count` 2, render 265.2 ms (1 page) and 238.5 ms (5 pages), child RSS 112.3 MB, `torch_imported_in_child` false |
| Ledger | `experiments/benchmarks/estimates_ledger.json` | n/a | 19 entries: 11 measured, 3 derived, 2 analytic, 3 deferred |

All numbers above are measurements on this machine, not product evaluation results.

## ADR status table (as written in docs/DECISIONS.md)

| ADR | Status line |
|-----|-------------|
| ADR-26 | `Accepted (04-01; implements R-04)` (unchanged) |
| ADR-27 | `Accepted (04-02; implements DATASET §4.2; amends ADR-15)` (unchanged) |
| ADR-28 | `Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/llm_runtime.json#/results/preflight` |
| ADR-29 | `Accepted (user, 2026-10-11) — amended — evidence: experiments/benchmarks/llm_runtime.json#/decision` |
| ADR-30 | `Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/embedder_runtime.json#/decision and experiments/benchmarks/qdrant_memory.json#/decision` |
| ADR-31 | `Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/timm_encoders.json#/decision, experiments/benchmarks/gdc_download.json#/decision, experiments/benchmarks/weasyprint_vi.json#/decision` |

ADR-25 is untouched (reserved for Phase 14). ADR-29 keeps every measured fact and caveat; its Decision now states the verdict stayed `fallback` in the JSON, D2 is kept by the user's decision, the swap failure is an open risk to re-measure in a quieter window before Phase 13 sets its LLMSpec pins, and `q4_K_S` is an unmeasured alternative. The Rationale says the user's decision overrides the R-15 verdict on the basis of the recorded caveats (decode 10.515 tok/s against the 2.0 minimum, the 8905289728-byte MemAvailable minimum during the stage, a system-wide swap counter). PROJECT.md D2 outcome notes the amendment.

## Final suite counts (no measurement window open, Ollama idle)

| Suite | Exact result line |
|-------|-------------------|
| `src/ai` pytest | `234 passed in 12.15s` |
| `src/backend` pytest | `127 passed in 63.44s (0:01:03)` |
| `src/backend` `tests/test_phase2_real_svs.py -rs` | `8 passed in 1.37s` (0 skipped; CMU-1 is slides[0]) |
| `experiments` pytest | `212 passed in 27.51s` |
| vitest | `Test Files  4 passed (4)`, `Tests  16 passed (16)` |
| `tsc --noEmit` | clean |
| `vite build` | `built in 804ms` |
| Playwright | `1 passed (2.7s)` |

Data boundary: `/api/ps` returns `{"models":[]}`; `git ls-files data/` prints `data/raw/README.txt`; the CMU-1 manifest fingerprint is still `a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da` (4524 patches); no benchmark JSON matches the barcode/UUID regexes; `docs/phase4-report.md` passes the identifier regex and all 56 `experiments/benchmarks/<file>.json#/<pointer>` references resolve through `spikelib.resolve_evidence_pointer`.

## Task Commits

1. **Task 1 (tracer): SPK-05 torch-free WeasyPrint render with a data-only fetcher** - `ef47482` (feat)
2. **Task 2: SPK-03 timm encoder spike** - `fcfe473` (test, RED), `2758076` (feat, GREEN)
3. **Task 3: [USER] licence and weights fetch** - no commit (checkpoint; fetch run by the orchestrator on the user's request)
4. **Task 4: SPK-03 measured** - `8c870f0` (feat)
5. **Task 5: SPK-04 GDC download spike** - `9ef8c9d` (test, RED), `feda680` (feat, GREEN)
6. **Task 6: [USER] download decision** - no commit (checkpoint)
7. **Task 7: SPK-04 and SPK-05 measured** - `8875bf2` (feat)
8. **Task 8: estimates ledger and ADR-31 draft** - `af9a57f` (test, RED), `662240b` (feat, GREEN)
9. **Task 9: [USER] ADR decision** - no commit (checkpoint)
10. **Task 10: ADR decisions, report, docs, suites** - `81aeb2f` (docs: ADR-28..31 statuses and PROJECT.md D2 note), `4a03842` (docs: Vietnamese report, README, TODO, AGENTS.md and DEV_GUIDE counts)

**Plan metadata:** the final `docs(04-04)` commit.

## Decisions Made

See `key-decisions` above. The user's three-way decision at Task 9 accepted ADR-28, 30 and 31 as written and amended ADR-29. No JSON was edited to match a decision: `llm_runtime.json#/decision/verdict` is still `fallback`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Plan defect] Task 1 font-subset regex** - the plan's pattern missed the real subset prefixes; the check is `^[A-Z]{6}\+Noto-?Sans`. Also: a real-file `file:` probe with a control render (to prove the lock is what blocks it), `refused_count` counts distinct probes, and the smoke test sets `WSI_DATA_DIR=tmp_path`. Commit `ef47482`.

**2. [Rule 2 - Hardening] Task 2 extras** - frozen `PinnedWeights` plus helpers, `--ollama-url`, `slide_ref`/`extraction_id` validation, an untimed page-cache warm-up pass, TF32 disabled for the fp32 reference, and missing or mismatched weights falling back to random init with a BLOCKED record rather than a number. Commits `fcfe473`, `2758076`.

**3. [User-directed] Task 3 fetch run by the orchestrator** - see "User replies". The plan and T-04-23 require the user to type the flag; on the user's explicit instruction the orchestrator did. Recorded as the user's acceptance for strictly non-commercial course use; documented in `experiments/spikes/README.md`, `docs/phase4-report.md` and ADR-31.

**4. [Rule 1 - Plan defect] Task 4 verify** - the plan's jq used `.results.slide_role`; the tested layout is `.results.slide.slide_role` (the equivalent expression passed). D-20 disclosure: one trivial CPU-only import ran during the measurement window. Commit `8c870f0`.

**5. [Rule 2 - Extras] Task 5** - `select --min-slide-mib`, `--dest`, `--max-slide-gib`, additional BLOCKED reasons, `interrupt_clamped`, manifest and `read_rate` keys, RED to GREEN test edits (MockTransport `stream=`, an AF_INET/AF_INET6-only socket guard after a DataLoader deadlock, CMU-1 end-to-end and blocked-role tests), and the temp suffix reworded to `.part` for the sanitizer. Commits `9ef8c9d`, `feda680`.

**6. [Rule 3 - Blocking] Task 7 select re-run** - the default 20 probes with `--min-slide-mib 100` found no JPEG 40x (BLOCKED `no_jpeg40x_candidate`); `select` was re-run once with `--max-probes 80`. `download` was re-run once after a transient server-side `RemoteProtocolError` on role B (role A skipped as already verified; A's network figures are from run 1 and B's from run 2). The rerun is noted in ADR-31, not in the JSON. Commit `8875bf2`.

**7. [Rule 1 - Plan defect] Task 8 hygiene envelope check** - `test_benchmark_json_hygiene.py` was narrowed to accept the D-38 ledger schema (`estimates-ledger/1.0`). Ledger additions: `unit`, `assumptions`, `note`, per-label dicts, an honesty vocabulary and five extra tests. Commits `af9a57f`, `662240b`.

**8. [Rule 2 - Truthfulness] Task 10 text consistency** - with ADR-30 and ADR-31 accepted, their draft sentences ("takes effect only after the user accepts") and "Decision (proposed)" headings were rewritten to match, and the Phase 4 section intro in `docs/DECISIONS.md` now records the decision. The ADR-29 Revisit list was converted from options to the user-accepted conditions. Commit `81aeb2f`.

**Total deviations:** 8 (one user-directed). **Impact:** no scope creep; no measured number changed by any fix.

## Findings for later phases

- **Phase 6:** GDC throughput 0.512 and 1.402 MB/s against the 5-20 MB/s plan, so the cohort download is a multi-day resumable background job (about 25 to 69 hours for the 127 GB figure, arithmetic not a measurement).
- **Phase 8:** bf16 fails the 0.999 rule on this card (cosine minimum 0.99529687 and 0.99827155); the fallback is fp32 (speed not measured). Both encoders are slower than the ResNet-50 baseline (283.25 and 357.75 against 519.94 patches/s on the real path).
- **Phase 12:** bge-m3 warm p50 205.649 ms is outside the 50-150 ms planning range; about 0.924 s per 320-token passage on CPU makes indexing an offline step.
- **Phase 13:** Qwen cold load 24.303 s is outside the 3-15 s planning range; overflow is truncated silently; outputs are not deterministic at seed 42; the ADR-29 swap risk must be re-measured before the LLMSpec pins are set.
- **Phase 16:** detectable delta AUROC at 80 % power is 0.064-0.073, against 0.04 planned; the test-set interval is 11.77-14.31 pp against 11-13 planned.
- **HYG-02:** the tolerance path was not exercised on a real 20x slide (no role C); HYG-02 stays I, S, R from the real CMU-1 identity gate, without an extra R for the tolerance path.
- **Operator rule:** until Phase 6 D-49, do not run the backend or UI manually against `data/raw` while the TCGA spike slides exist.

## Authentication Gates

Task 3 (licence acceptance) and Task 6 (TCGA download approval) were planned user interaction points; see "User replies". No credential gate occurred.

## Known Stubs

None. The only deferred items are the three `deferred` ledger entries (patches per slide, expected AUC, corpus size), which are owned by Phases 7, 11 and 16 by design and carry `deferred_to`.

## Threat Flags

None. Mitigations T-04-20 to T-04-27 hold: role labels only in committed JSON and report (identifier regex and grep return nothing), MD5 and Content-MD5 matched before the atomic replace, the WeasyPrint fetcher refused both probes, the torch-free child is asserted, and ADR statuses changed only after the Task 9 reply. T-04-23 was met in substance (explicit user acceptance, recorded) but not in form (see deviation 3).

## User Setup Required

None remaining for this plan. Open for later: re-measure SPK-01 in a quieter window before Phase 13 sets its pins (ADR-29 open risk).

## Next Phase Readiness

All four Phase 4 plans are complete. Phase verification, code review and phase completion are run by the orchestrator. ADR-28..31 are decided; no Phase 4 item is BLOCKED.

## Self-Check: PASSED

- Created files exist: the four spike scripts, four test modules, four benchmark JSONs and `docs/phase4-report.md` (checked with `[ -f ]`).
- Task commits `ef47482`, `fcfe473`, `2758076`, `8c870f0`, `9ef8c9d`, `feda680`, `8875bf2`, `af9a57f`, `662240b`, `81aeb2f`, `4a03842` are present in `git log`.

---
*Phase: 04-feasibility-spikes-repo-hygiene*
*Completed: 2026-10-11*
