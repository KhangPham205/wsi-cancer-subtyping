---
phase: 18
slug: hardening-packaging-final-documentation
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-11-03
---

# Phase 18 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

Scope: the 29 executed plans (18-01..14, 18-20, 18-21, 18-24..30, 18-32, 18-34..38). The 9 plans with `status: superseded` (18-15..19, 18-22, 18-23, 18-31, 18-33; user de-scope of 2026-10-28, never executed) are out of scope: the components their threat models cover were not built in v1. Re-audit their threats if those plans are revived (v2 or Phases 19-20).

Register: 102 threats (37 high, 45 medium, 20 low), all authored at plan time.

---

## Trust Boundaries

| Boundary | Description | Plan(s) |
|----------|-------------|---------|
| exit record → milestone status | DOC-01's level is a public claim | 18-01 |
| PyPI → scratch venv (optional Task 3) | third-party code enters a throwaway environment | 18-01 |
| final docs and records → milestone sign-off | completeness and honesty claims | 18-02 |
| user-edited env examples → new users | secrets must never be committed | 18-02 |
| measurement scripts → committed JSON | host paths, ids and URLs can leak into git history | 18-03 |
| artefact honesty strings → Phase 18 rows | free-text labels can be mis-normalised into a higher level | 18-03 |
| evaluated configuration (Phases 16/17) → shipped tree | post-evaluation edits can silently change evaluated behaviour | 18-04 |
| release_v1.yaml (committed) → readers | the manifest must not carry paths, barcodes or slide ids | 18-04 |
| CLI user input (--data-root) → filesystem deletes | a wrong root or a crafted symlink could delete live data | 18-05 |
| API → browser (health) | public response body | 18-06 |
| filesystem tree → registry cache | symlinks and deep trees under data_dir | 18-06 |
| package metadata → identities | a version string inside an identity would change every cached id | 18-07 |
| browser/client → API path parameters | untrusted ids reach route handlers | 18-08 |
| API → client bodies and headers | filesystem and identifier leaks | 18-08 |
| doctor → Ollama server | a probe must never change the shared model store | 18-09 |
| environment (.env, WSI_*) → doctor output | secrets and misspelt keys | 18-09 |
| measurement scripts → real data dirs | profiling must stay read-only | 18-10 |
| benchmark → held-out partition | a test slide must never be used outside Phase 16 | 18-10 |
| measurements → committed JSON | ids and paths must not leak | 18-10 |
| run artefacts (git-ignored) → committed report | numbers must stay verifiable from a clean clone | 18-11 |
| report text → readers | privacy, raw LLM text and canaries must not be published | 18-11 |
| suite runs → committed record | counts become documentation claims | 18-12 |
| machine info → committed JSON | host or user names could leak | 18-12 |
| stored held-out predictions → demo selection | must stay display, never evaluation | 18-13 |
| demo client → API | loopback only; doubles must not pass as real | 18-13 |
| demo results → committed JSON/YAML | slide ids and paths must not leak | 18-13 |
| shell scripts → filesystem/package installs | paths with spaces; wrong interpreter; network installs | 18-14 |
| demo processes → network | exposure beyond loopback | 18-14 |
| PyPI → main venv | third-party code enters the environment that runs the API, worker and evaluation | 18-20 |
| main venv → evaluated behaviour | upgrading an evaluated package would change numerics after evaluation | 18-20 |
| evaluated artefacts (Phases 9, 11, 16, 17) → release manifest | values must be copied, not estimated | 18-21 |
| frozen files → post-freeze edits | byte edits need a reason and a green semantic check (none in this plan) | 18-21 |
| code → public docs | docs may leak host paths or describe behaviour that does not exist | 18-24 |
| docs → new users' shells | wrong commands or host paths | 18-25 |
| decision log → future maintainers | broken or colliding ADR references | 18-26 |
| held-out predictions → demo | display only | 18-27 |
| demo app → audience | doubles or synthetic output shown as real | 18-27 |
| repository docs → public readers | licences, acknowledgements, identifiers, honesty claims | 18-28 |
| run artefacts → published report | numbers, honesty levels, privacy, raw LLM text | 18-29 |
| test runs → committed counts and docs | counts are public claims | 18-30 |
| final evidence → public report and README | levels and numbers are claims | 18-32 |
| run artefacts and phase records → published report | requirement levels, limitations, demo claims | 18-34 |
| git-ignored data tree -> test assertions | the re-derivation record and split files are untracked inputs the tests now trust only through a recomputed proof | 18-35 |
| tests -> DOC-04 claim | a green suite is a public claim in the docs and the report | 18-35 |
| src/backend/.env -> running API | settings the doctor never sees (D-35 forbids opening the file) | 18-36 |
| running API status -> launcher decision | the launcher trusts assistant-status/1 to report the doubles it can see | 18-36 |
| launcher output -> terminal and logs | must hold switch names only | 18-36 |
| suite runs -> committed record | counts are public claims (README, AGENTS, report) | 18-37 |
| record -> report and quotes | every quoted number must resolve to the record | 18-37 |
| committed record -> phase verification | the DOC-04 claim rests on this run | 18-38 |

---

## Threat Register

Evidence shorthands: CJ = `src/ai/wsi_ai/committed_json.py` · REL = `src/ai/wsi_ai/release.py` · MNT = `src/ai/wsi_ai/maintenance.py` · RS = `src/ai/wsi_ai/evaluation/report_sources.py` · DOC = `src/backend/scripts/doctor.py` · DS = `src/backend/scripts/demo_smoke.py` · CTC = `src/backend/scripts/collect_test_counts.py` · TSS = `src/backend/tests/test_setup_scripts.py` · TDC = `src/backend/tests/test_docs_consistency.py` · BENCH = `experiments/benchmarks/benchmark_inference_e2e.py`. SUMMARY references are to files in this phase directory.

| Threat ID | Plan | Category | Component | Severity | Disposition | Mitigation | Evidence | Status |
|-----------|------|----------|-----------|----------|-------------|------------|----------|--------|
| T-18-01-01 | 18-01 | Repudiation | DOC-01 level | high | mitigate | level I derived from the asserted kept checklist; deferred items listed with owners; prohibition on R | 18-01-SUMMARY.md:74-87 (DOC-01 at I, R not reached, deferred items with owners); README.md:44, docs/TODO.md:33, docs/v1-report.md:743 | closed |
| T-18-01-02 | 18-01 | Spoofing | the optional bootstrap presented as a reproduction | medium | mitigate | SUMMARY labels it supporting evidence for I; the report (18-32) states the scripted reproduction is deferred | docs/v1-report.md:236 (supporting evidence, not reproduction), :240, :433 defer scripted reproduction to v2 | closed |
| T-18-01-03 | 18-01 | Tampering | packages in the scratch venv | low | mitigate | installs only with -c requirements/constraints-linux-py312.txt (user-approved pins from 18-20); scratch venv removed afterwards; main venv untouched | 18-01-SUMMARY.md:108-110: no scratch venv created, nothing installed | closed |
| T-18-02-01 | 18-02 | Repudiation | test counts after the final commit | medium | mitigate | collect_test_counts --check on the clean final tree | 18-38 `--check` printed `drifted: []` on 5e786ea; CTC:882-905 | closed |
| T-18-02-02 | 18-02 | Information Disclosure | .env.example | low | transfer | user-edited (D-35); agents never read them; examples hold no secrets by convention | rationale holds: no Phase 18 code reads `.env`/`.env.example` (DOC:961 `is_file()` only); docs/DEV_GUIDE.md:365, :839 | closed |
| T-18-02-03 | 18-02 | Repudiation | report accuracy | medium | mitigate | provenance checker with --verify-origins; U-9 human review | report checker `--verify-origins` exit 0 (18-02, 18-38); RS:870-930; U-9 pass in 18-UAT.md | closed |
| T-18-02-04 | 18-02 | Repudiation | test counts after a venv recreate (U-5) | medium | mitigate | U-5 asked last; doctor install scope and collect_test_counts --check re-run in the recreated venv | 18-02-SUMMARY.md:140: U-5 answered keep, no recreate | closed |
| T-18-03-01 | 18-03 | Information Disclosure | write_committed_json | high | mitigate | assert_committed_json_clean before the write; atomic tmp + os.replace so a refused payload leaves no file; guard registration makes the Phase 4 test scan every new file | CJ:119-148 (schema key, clean-scan before write, mkstemp + os.replace); test_committed_json.py:48,71; test_benchmark_json_hygiene.py:22,277-296 | closed |
| T-18-03-02 | 18-03 | Information Disclosure | placeholderize | medium | mitigate | longest-root replacement then is_absolute_path_string refusal; tests for leftover paths and the rejected angle-bracket spelling | CJ:81-116 (longest root first, absolute-path refusal); test_committed_json.py:89,102; hygiene test :299 | closed |
| T-18-03-03 | 18-03 | Repudiation | normalize_honesty | medium | mitigate | tokens only from HONESTY_LEVELS; mixed labels reported, so consumers treat them as the lower level | CJ:197-222 (tokens only from HONESTY_LEVELS); test_committed_json.py:163 | closed |
| T-18-03-04 | 18-03 | Tampering | git_state | low | accept | argv-only git calls with timeout; output is only a sha and a boolean | rationale holds: CJ:233-248 argv-list git, no shell, timeout=30, sha + bool only; test_committed_json.py:178,206 | closed |
| T-18-04-01 | 18-04 | Tampering | frozen identity files | high | mitigate | sha256 tree over DEFAULT_FROZEN_PATTERNS plus the fingerprint recompute (check 2) through Phase 17's own functions; freeze needs a written reason recorded in history | REL:97-156, :751-764, :781-791, :900-931 (freeze needs reason); release_v1.yaml:26 sha recomputed by auditor, equal; 18-38 release check exit 0 | closed |
| T-18-04-02 | 18-04 | Repudiation | freeze history | medium | mitigate | freeze appends {at, reason}; nothing else in the YAML changes (tested) | REL:900-931 only `frozen_tree` rewritten, appends {at, reason}; test_release.py:619,648,662 | closed |
| T-18-04-03 | 18-04 | Information Disclosure | release_v1.yaml demo block | medium | mitigate | roles + sha256 only (user decision 6); load_release runs assert_committed_json_clean | REL:488, :550-560, :944-968; demo block roles + sha256 only; test_release.py:748,794,833 | closed |
| T-18-04-04 | 18-04 | Spoofing | missing upstream artefact | medium | mitigate | probes report "unavailable (owner ...)" as an issue, never a default value (D-01) | REL:588-593 ProbeUnavailable with owner, :767-775 `_ask` never defaults; test_release.py:475,502,521 | closed |
| T-18-05-01 | 18-05 | Tampering | prune-tmp --apply | high | mitigate | name allowlist regexes, dry run default, resolved-path containment check before every removal, no symlink following (tested) | MNT:57-62 allowlist, :239-284 containment + lstat symlink refusal, :318 dry run unless --apply; test_maintenance.py:214,252,287 | closed |
| T-18-05-02 | 18-05 | Denial of Service | removing a live staging dir | high | mitigate | non-blocking flock probe on the sibling .lock-<id> and a 24 h minimum age (tested) | MNT:126-149 flock probe, :54 min age 24 h, :268-278 re-check before removal; test_maintenance.py:172,309 | closed |
| T-18-05-03 | 18-05 | Information Disclosure | du --json output | low | mitigate | $DATA_ROOT-relative paths in the file; absolute paths only on stdout | MNT:447-455 `$DATA_ROOT`; test_maintenance.py:386 | closed |
| T-18-06-01 | 18-06 | Information Disclosure | /api/health | medium | mitigate | boolean data_dir_ok only; no-data_dir assertion kept; path-leak test in 18-08 covers health | schemas/slides.py:30-33 `data_dir_ok: bool`; test_api_slides.py:18-21,34; test_no_path_leaks.py:148 | closed |
| T-18-06-02 | 18-06 | Denial of Service | tree signature walk | low | mitigate | directory stats only, follow_symlinks=False, bounded-cost test; TTL fallback if B11 fails (18-23) | slide_registry.py:123-139 follow_symlinks=False; test_registry.py:130,142 | closed |
| T-18-07-01 | 18-07 | Tampering | identity functions | medium | mitigate | test_version_identity_invariance (F-8) | src/ai/tests/test_version_identity_invariance.py:77-97 | closed |
| T-18-07-02 | 18-07 | Tampering | editable reinstall | low | mitigate | --no-deps --no-build-isolation local install; stop on any download; precondition: no other plan or test run uses the venv | 18-07-SUMMARY.md:101,152,164 `--no-deps --no-build-isolation`, ps/lsof precheck | closed |
| T-18-08-01 | 18-08 | Tampering | path parameters (traversal) | high | mitigate | fuzz with traversal and oversize values over the full OpenAPI inventory; 500 never allowed; route fix on failure | test_route_id_validation.py:34-61, :136-148 (no 500), :151 inventory | closed |
| T-18-08-02 | 18-08 | Information Disclosure | response bodies/headers | high | mitigate | scan_public_payload API profile plus tmp/repo-root literal checks on success and error bodies | test_no_path_leaks.py:13-25,71-92,115,134,155 | closed |
| T-18-08-03 | 18-08 | Information Disclosure | tracebacks in errors | medium | mitigate | body must not contain "Traceback" | test_route_id_validation.py:145 no Traceback in body | closed |
| T-18-09-01 | 18-09 | Tampering | Ollama store | high | mitigate | GET-only probes on three endpoints; MockTransport test fails on any other request | DOC:530-536, :555-576 GET-only allowlisted paths; test_doctor.py:229-237,306 | closed |
| T-18-09-02 | 18-09 | Information Disclosure | .env contents | medium | mitigate | never opened; existence only; static grep in acceptance | DOC:24-25,961 existence only; test_doctor.py:266-276 spies builtins.open | closed |
| T-18-09-03 | 18-09 | Spoofing | test doubles shown as real | high | mitigate | env.test_doubles_off required check (R-32); run_demo requires a passing runtime doctor (18-14) | DOC:971-987,1126 `env.test_doubles_off` required; run_demo.sh:130-131; test_doctor.py:350,370 | closed |
| T-18-09-04 | 18-09 | Information Disclosure | doctor JSON | low | mitigate | repo-relative paths only, asserted by test | DOC:175-183 Context.rel; test_doctor.py:136 | closed |
| T-18-10-01 | 18-10 | Tampering | real data/processed dirs | high | mitigate | explicit temp jobs/assistant/audit; before/after (relpath, size, mtime_ns) snapshot fails the run | profile_api.py:98-130,161-182,384-396; BENCH:575-583 temp processed dir; test_profile_api.py:101,125 | closed |
| T-18-10-02 | 18-10 | Elevation of Privilege | held-out test partition | high | mitigate | development-partition filter from the frozen split; test slides refused (tested) | BENCH:104-124,161 development minus test; test_benchmark_inference_e2e.py:142,163 | closed |
| T-18-10-03 | 18-10 | Information Disclosure | committed measurement JSON | medium | mitigate | write_committed_json scan; role labels and route templates only | write_committed_json in BENCH:600, profile_api.py, perf_triage.py:519; test_benchmark_inference_e2e.py:287 | closed |
| T-18-10-04 | 18-10 | Repudiation | honesty of triage rows | medium | mitigate | per-source extractor + normalize_honesty; not_measured with owner instead of estimates | perf_triage.py:9-13,317,384-459 honesty tokens, not_measured with owner; TSS:73,143,154,167 | closed |
| T-18-10-05 | 18-10 | Spoofing | fixture-backed measurement labelled REAL-VERIFIED | high | mitigate | active_test_doubles refusal in real mode (shared with doctor); Settings _env_file=None and WSI_*-scrubbed child env with a temp cwd; two refusal tests | BENCH:611-613, profile_api.py:343-349 test-double refusal; BENCH:211-212 scrubbed env; test_profile_api.py:145; test_benchmark_inference_e2e.py:196,218,241 | closed |
| T-18-11-01 | 18-11 | Repudiation | report numbers | high | mitigate | S-ID provenance with tracked artefacts or sha256-pinned snapshot origins; value and honesty equality checks | RS:493-603, :870-930; test_report_sources.py:85,105,333; 18-38 checker exit 0 | closed |
| T-18-11-02 | 18-11 | Information Disclosure | report body | high | mitigate | privacy patterns, path list and Phase 17 scan_published; issues never echo text | RS:698-760; test_report_sources.py:243,286 | closed |
| T-18-11-03 | 18-11 | Spoofing | synthetic numbers as performance | high | mitigate | SYNTHETIC/IMPLEMENTED/BLOCKED artefacts cannot back performance rows or section 3 cells | RS:99, :597-600 synthetic_backs_performance; test_report_sources.py:446,471 | closed |
| T-18-11-04 | 18-11 | Tampering | snapshot origin | medium | mitigate | origin = artifact_ref; --verify-origins matches by sha256, ambiguity is an issue | RS:870-930 sha256 origins; test_report_sources.py:333; test_check_report_sources.py:153 | closed |
| T-18-12-01 | 18-12 | Repudiation | quoted counts | medium | mitigate | counts only from reporter files; empty/missing output is an error; --check after the final commit | CTC:13,319-396 missing reporter output raises; tests :387,397 | closed |
| T-18-12-02 | 18-12 | Information Disclosure | machine block | medium | mitigate | cpu model, RAM, GPU name, driver, OS only; write_committed_json scan plus the 18-03 docs/test-counts.json guard test | CTC:763-798 machine_info, :944 write_committed_json; hygiene :309 | closed |
| T-18-12-03 | 18-12 | Denial of Service | port contention with a running app | low | mitigate | free-port preflight before Playwright (F-11) | CTC:546-551, :686-690 connect-only probe; tests :458,483 | closed |
| T-18-12-04 | 18-12 | Information Disclosure | skip messages carrying paths or ids | medium | mitigate | normalize_skip_reason (placeholders, [path], [id], 160-char cap) before write_committed_json; tested | CTC:471-492 normalize_skip_reason; tests :550,600,606 | closed |
| T-18-13-01 | 18-13 | Elevation of Privilege | held-out access | high | mitigate | select reads stored predictions only; no lock API is called | DS:12, :72-73 no lock API imported; test_demo_smoke.py:278; lock access_count 1 | closed |
| T-18-13-02 | 18-13 | Information Disclosure | release demo block, demo_smoke_v1.json | medium | mitigate | roles + sha256 (user decision 6); write_committed_json scan; privacy test | DS:953-968 base_url loopback; demo_smoke_v1.json clean; test_demo_smoke.py:180,199 | closed |
| T-18-13-03 | 18-13 | Spoofing | test doubles in the demo | high | mitigate | refusal when status reports doubles or synthetic corpus (R-32) | DS:476-517 `_guard_real_app`, :622-623, :742; tests :655,695,977 | closed |
| T-18-13-04 | 18-13 | Information Disclosure | non-loopback target | low | mitigate | non-loopback --base-url refused (exit 2) | DS:1046-1063 validate_base_url; tests :745,769,773 | closed |
| T-18-14-01 | 18-14 | Tampering | bootstrap.sh argument handling | high | mitigate | set -euo pipefail, every expansion quoted, dry-run test from a CWD with spaces | bootstrap.sh:2, run_demo.sh:2 `set -euo pipefail`, quoting, `printf %q`; TSS:273,791 | closed |
| T-18-14-02 | 18-14 | Information Disclosure | run_demo.sh bind address | high | mitigate | --host 127.0.0.1 on both servers; static check for an all-interfaces address | run_demo.sh:33 HOST=127.0.0.1, :114-190; TSS:481-502 no 0.0.0.0 | closed |
| T-18-14-03 | 18-14 | Tampering | dependency drift | medium | mitigate | pip install -c constraints; version-check in doctor pkg.constraints | bootstrap.sh:208 pip -c constraints; DOC:314-340 pkg.constraints | closed |
| T-18-14-SC | 18-14 | Tampering | pip/npm installs from bootstrap | high | mitigate | installs only with the committed constraints file (generated after the blocking-human legitimacy checkpoint in 18-20) and npm ci from the lockfile | bootstrap.sh:208 constraints, :212 npm ci; constraints-linux-py312.txt 105 exact pins; package-lock.json present | closed |
| T-18-14-04 | 18-14 | Spoofing | demo with doubles on | high | mitigate | run_demo.sh requires doctor --scope runtime exit 0 (env.test_doubles_off) | run_demo.sh:130-131 doctor --scope runtime or die; DOC:1126; TSS:512 | closed |
| T-18-SC | 18-20 | Tampering | pip installs of beautifulsoup4, lxml, pypdf | high | mitigate | package-legitimacy gate: blocking-human checkpoint with pypi.org verification and exact approved versions (pypdf at least 14 days old); constraints file pins them | 18-20-SUMMARY Task 1 blocking checkpoint, user approved bs4 4.15.0 / lxml 6.1.3 / pypdf 6.21.2; constraints :16,:48,:84; installed dist-info equal (age clause waived by user, see AR-04) | closed |
| T-18-20-01 | 18-20 | Tampering | evaluated packages (torch, numpy, timm, qdrant-client) | high | mitigate | pass 1 seeded with the current freeze; stop if pip wants to move a seeded package; post-install diff equals the file | pass 1 skipped; installed torch/numpy/timm/qdrant-client equal constraints; pkg.constraints 105 pinned, 0 drifted | closed |
| T-18-20-02 | 18-20 | Tampering | lxml XXE | medium | mitigate | lxml floor 6.1.3 kept (Phase 11); approved version must be inside the range | constraints:48 lxml==6.1.3; src/ai/pyproject.toml:42; installed 6.1.3 | closed |
| T-18-20-03 | 18-20 | Denial of Service | shared venv during another phase's tests | medium | mitigate | precondition: no other phase or test run active | 18-20-SUMMARY: src/ai suite run alone, detached (5517/0/0) | closed |
| T-18-21-01 | 18-21 | Spoofing | release values | high | mitigate | check_release re-verifies registry == Phase 16 == release (R-29), fingerprints via Phase 17's functions, active index | REL:781-822; rag_run.py:594-618; test_eval_rag_live_fingerprints.py; 18-38 release check exit 0 | closed |
| T-18-21-02 | 18-21 | Tampering | frozen files after the freeze | medium | mitigate | no frozen file edited in this plan; later edits need freeze --reason and a green check item 2; version-pin test run | frozen-tree recompute equals recorded sha; no non-.planning diff since 5e786ea | closed |
| T-18-21-03 | 18-21 | Repudiation | lint exemption | low | mitigate | history entry quoting the recorded exemption reason (user decision 1) | release_v1.yaml:307-308 history quotes D-17 reason | closed |
| T-18-21-04 | 18-21 | Elevation of Privilege | held-out lock | medium | mitigate | read-only lock inspection; test_access_count must be 1 | release_v1.yaml:23 test_access_count 1; lock access_count 1 | closed |
| T-18-21-05 | 18-21 | Repudiation | first freeze (one-way-door-like binding) | medium | mitigate | preview freeze and check outside the repository; blocking human review before the committed freeze; clean working tree required | 18-21-SUMMARY.md:117,133 preview freeze outside repo, user approved, then 9307bc4 | closed |
| T-18-24-01 | 18-24 | Repudiation | stale API docs | medium | mitigate | route-set equality test against the OpenAPI inventory | TDC:192,200 route-set equality with OpenAPI inventory | closed |
| T-18-24-02 | 18-24 | Information Disclosure | docs content | low | mitigate | no host paths; the absolute-path/barcode docs test arrives in 18-28 and covers this file | TDC:733 no absolute paths or barcodes in docs | closed |
| T-18-25-01 | 18-25 | Repudiation | clean-setup section drift | medium | mitigate | ordered script-name and file-existence test; deferral sentence for the scripted reproduction | TDC:269; DEV_GUIDE.md:1360-1361 reproduce_v1 deferral | closed |
| T-18-25-02 | 18-25 | Information Disclosure | docs paths | low | mitigate | placeholders; grep gate; 18-28 absolute-path test | TDC:733; grep clean | closed |
| T-18-25-03 | 18-25 | Tampering | users editing .env.example | low | accept | D-35: user-edited (U-2 in 18-02); docs table is the source | rationale holds: code never reads `.env.example`; DEV_GUIDE.md:365,839 (D-35) | closed |
| T-18-26-01 | 18-26 | Repudiation | ADR numbering collisions | low | mitigate | uniqueness/contiguity and reference-resolution tests; numbers taken at landing | TDC:501,513 ADR numbering and references; ADR-70..73 present | closed |
| T-18-27-01 | 18-27 | Spoofing | test doubles in the demo | high | mitigate | run_demo.sh requires doctor --scope runtime (env.test_doubles_off); demo_smoke refuses doubles | run_demo.sh:130,213; DS:476-517; TSS:699,726 | closed |
| T-18-27-02 | 18-27 | Information Disclosure | slide ids in committed files | medium | mitigate | roles + sha256 only; SUMMARY uses roles | release demo block roles + sha256; demo_smoke_v1.json clean | closed |
| T-18-27-03 | 18-27 | Elevation of Privilege | held-out lock | medium | mitigate | stored predictions only; no lock call | test_demo_smoke.py:278; DS:12; lock access_count 1 | closed |
| T-18-28-01 | 18-28 | Information Disclosure | docs identifiers and paths | medium | mitigate | wsi_ai.privacy patterns and the absolute-path test over every doc | TDC:722,733 host-path, TCGA barcode and GDC UUID scans | closed |
| T-18-28-02 | 18-28 | Repudiation | licence and acknowledgement wording | medium | mitigate | licences enumerated from code; acknowledgement constants via Phase 6 test | TDC:559,614; RS:766-784; test_report_sources.py:313 | closed |
| T-18-28-03 | 18-28 | Spoofing | overstated status | medium | mitigate | levels from evidence pointers; DOC rows finalised after the reproduction | README.md:44-46, TODO.md:33, v1-report.md:743-746; RS:647-678 | closed |
| T-18-29-01 | 18-29 | Repudiation | report numbers | high | mitigate | [Sxx] provenance with tracked artefacts or sha256-verified snapshot origins (user decision 3) | RS:493-603, :870-930; v1_report_sources.json 124 rows with sha256; 18-38 checker exit 0 | closed |
| T-18-29-02 | 18-29 | Spoofing | synthetic results presented as performance | high | mitigate | checker forbids SYNTHETIC/IMPLEMENTED/BLOCKED sources behind section 3 cells and performance rows | RS:99, :597-600; test_report_sources.py:446 | closed |
| T-18-29-03 | 18-29 | Information Disclosure | report body | high | mitigate | check_forbidden_content (privacy patterns, path list, Phase 17 scan_published) | RS:698-760; TDC:733; v1-report.md grep clean | closed |
| T-18-29-04 | 18-29 | Spoofing | clinical overclaim | medium | mitigate | D-43 content rules; "not clinician-validated" label; screening-support wording | v1-report.md:5,17,27,101,102,172,271 screening-support, not diagnostic | closed |
| T-18-30-01 | 18-30 | Repudiation | quoted counts | medium | mitigate | markers + equality test; record from reporter files; --check after the final commit (18-02) | TDC:860,873; 18-38 `--check` | closed |
| T-18-30-02 | 18-30 | Information Disclosure | machine block in docs/test-counts.json | low | mitigate | committed-JSON scan (18-03 test) | hygiene test_docs_test_counts_json_is_clean (:309-315) | closed |
| T-18-30-03 | 18-30 | Repudiation | lint gate silently weakened | medium | mitigate | the non-gating change is a named deviation in the conditions text, the SUMMARY and DEV_GUIDE section 11; the findings count stays in the record; RUFF_GATE_ARGV unchanged; tests pin the new gating set | CTC:248,260 gating=False; test_collect_test_counts.py:264,297,431; DEV_GUIDE.md:1043-1048 | closed |
| T-18-32-01 | 18-32 | Repudiation | final requirement levels | high | mitigate | levels read from 18-01-SUMMARY.md (DOC-01 at I), test-counts.json and the checker; checker requires a reason below target | v1-report.md:743-746 levels; RS:647-678; 18-38 checker exit 0 | closed |
| T-18-32-02 | 18-32 | Information Disclosure | report sections 12/15 | medium | mitigate | placeholders from the committed JSON; checker forbidden-content pass | RS:698-760; v1-report.md grep clean | closed |
| T-18-34-01 | 18-34 | Repudiation | Appendix B requirement levels | high | mitigate | levels from phase VERIFICATION/SUMMARY evidence; checker requires all 96 IDs exactly once; DOC-01/03/04 deferred to 18-32's evidence | RS:647-678 each REQ-ID exactly once; test_report_sources.py:197,221 | closed |
| T-18-34-02 | 18-34 | Spoofing | clinical overclaim or synthetic results as performance | high | mitigate | D-43 content rules; checker forbids SYNTHETIC/IMPLEMENTED/BLOCKED sources behind performance statements | RS:597-600; v1-report.md:27,271 D-43 wording | closed |
| T-18-34-03 | 18-34 | Information Disclosure | demo script | medium | mitigate | role labels only (user decision 6); check_forbidden_content | v1-report.md:370-385 role labels only; RS:698-760 | closed |
| T-18-35-01 | 18-35 | Tampering | split assertions in test_evaluate_test.py and test_ablation.py | high | mitigate | a differing split is accepted only via cv_common.rederived_original_split_sha (byte-for-byte recomputation); synthetic tests prove no-record -> None (fails) and membership change -> CliError; the test-set sha assertion is unchanged | experiments/cv_common.py:806-860 rederived_original_split_sha; test_split_rederivation.py:60-104 | closed |
| T-18-35-02 | 18-35 | Tampering | frozen-pattern files and Phase 16 records | high | mitigate | none is in files_modified; release check exit 0 with frozen tree 8cfad94a...; git diff over experiments/configs, src/ai/wsi_ai and knowledge is empty | 84e6e61/75ee63f touch tests and DECISIONS.md only; frozen-tree sha equal; 18-38 release check exit 0 | closed |
| T-18-35-03 | 18-35 | Tampering | real data/splits directory via the staging helper | medium | mitigate | helper reads the source only, writes into the tmp WSI_SPLITS_DIR, refuses a destination inside the repo's data tree; sha256 of the split directory before/after identical | split_rederivation_staging.py:32-56 refuses <repo>/data; test_split_rederivation.py:148-178 | closed |
| T-18-35-04 | 18-35 | Repudiation | history of the original pins | low | mitigate | ADR-73; ORIGINAL constants asserted against the protocol's pilot-G pin | DECISIONS.md:3227-3249 ADR-73; test_ablation.py:55-56,158-161 | closed |
| T-18-35-05 | 18-35 | Information Disclosure | ADR text and skip reasons | low | mitigate | docs test for absolute paths and barcodes; skip reason holds no path or extension token (18-03 hygiene scan) | TDC:733; skip reason path-free | closed |
| T-18-36-01 | 18-36 | Spoofing | demo shows test-double output as real (R-32) because a switch is set only in src/backend/.env | high | mitigate | guard step after /api/health refuses on any reported double; end-to-end test with a stub API reporting fake_provider | run_demo.sh:212-216; DS:476-517,1170-1180; TSS:699-760; test_demo_smoke.py:977 | closed |
| T-18-36-02 | 18-36 | Denial of Service (fail-open) | guard cannot read the status | high | mitigate | status_unavailable and api_unreachable exit 1; launcher dies and stops both groups; tests for 404, 503, wrong schema and unreachable | DS:461-472,501-512; run_demo.sh:213 die + EXIT trap; test_demo_smoke.py:1006,1012,1020 | closed |
| T-18-36-03 | 18-36 | Information Disclosure | switch values or .env contents printed | medium | mitigate | active_doubles returns names only; names-only regex test; nobody opens .env* (D-35) | DS:476-487 names only; test_demo_smoke.py:1070 | closed |
| T-18-36-04 | 18-36 | Elevation of Privilege | guard contacting a non-loopback host | low | mitigate | validate_base_url loopback only (exit 2 before any client); httpx trust_env False | DS:1046-1063, :1158-1165 trust_env=False; test_demo_smoke.py:785,1032 | closed |
| T-18-36-05 | 18-36 | Repudiation | docs claim more than the code checks | medium | mitigate | wording verified against assistant_status.py; not-visible switches named in DEV_GUIDE and ADR-71; SUMMARY cites the code lines | DEV_GUIDE.md:562, DECISIONS.md:3187 three not-visible switches stated | closed |
| T-18-36-06 | 18-36 | Denial of Service | orphan servers after a refusal | low | mitigate | die -> EXIT trap -> stop_group for both groups; test checks both pids gone and port 8000 free | run_demo.sh:160-180 stop_group/cleanup EXIT trap; TSS `_assert_stub_processes_gone` | closed |
| T-18-37-01 | 18-37 | Repudiation | seeded (predicted) values committed as measured | high | mitigate | seeds only between Task 1 and Task 3; the driver overwrites them with measured entries before the single commit; Task 3 acceptance compares the driver output with the committed entries | 18-37-SUMMARY.md:26,58 single commit f35b064; 18-38 `--check` drifted [] | closed |
| T-18-37-02 | 18-37 | Repudiation | DOC-04 level rounded up | medium | mitigate | I,S only when every gating suite measures 0 failed and 0 errors; otherwise the passages are rewritten to "I, partly met"; checker and Appendix B reason | docs/test-counts.json 7 gating suites failed 0, errors 0; v1-report.md:746 | closed |
| T-18-37-03 | 18-37 | Tampering | overlapping runs distort counts | medium | mitigate | one suite at a time, detached, nothing else running; interrupted runs re-run whole | 18-37 run discipline; 18-38 re-run reproduced counts | closed |
| T-18-37-04 | 18-37 | Information Disclosure | host paths or ids in the record or report | low | mitigate | test_benchmark_json_hygiene on the record; checker forbidden-content scan; docs absolute-path test | hygiene :309; checker forbidden-content pass; TDC:733 | closed |
| T-18-38-01 | 18-38 | Tampering | drift absorbed by editing the record or the docs | high | mitigate | files_modified is empty; on drift the plan stops and reports; git status checked after the run | 18-38 `modified: []`; `git diff 5e786ea HEAD -- . ':!.planning'` empty | closed |
| T-18-38-02 | 18-38 | Repudiation | --check exit 0 read as "no failures" | medium | mitigate | the record's gating failed/errors are asserted separately; the SUMMARY states the --check limitation | 18-38 SUMMARY asserts failed/errors == 0 and states `--check` limit (CTC:842-855) | closed |
| T-18-38-03 | 18-38 | Repudiation | the record does not reproduce on the final commit | medium | mitigate | the full re-run on the clean final commit; release check and report checker on the same commit | 18-38 full 9-suite `--check` + release check + report checker on 5e786ea | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-01 | T-18-02-02 (transfer) | `.env.example` files are user-edited (D-35); agents never read them; examples hold no secrets by convention. Audit found no Phase 18 code that opens `.env` or `.env.example` (doctor only calls `is_file()`). | user (D-35, plan 18-02) | 2026-11-03 |
| AR-02 | T-18-03-04 (accept) | `git_state` runs argv-list git calls with no shell and a 30 s timeout; output is only a sha and a boolean (CJ:233-248). | plan 18-03 register | 2026-11-03 |
| AR-03 | T-18-25-03 (accept) | users edit `.env.example` by hand (D-35, U-2 in 18-02); the docs table is the source. | user (D-35, plan 18-25) | 2026-11-03 |
| AR-04 | T-18-SC (age clause only) | the package-legitimacy gate asked for pypdf pinned to a release at least 14 days old; at the 18-20 blocking checkpoint the user saw the newest such release was 6.20.1, chose "Keep installed" and approved `pypdf==6.21.2` (uploaded 2026-10-21, ~8 days old). The human gate, exact-version approval and constraints pin are in place; only the age clause was waived. | user (18-20 checkpoint) | 2026-10-29 |

*Accepted risks do not resurface in future audit runs.*

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-11-03 | 102 | 102 | 0 | gsd-security-auditor (sonnet), ASVS L1, block_on high; verdict SECURED |

Audit method and limits (2026-11-03):

- Evidence is read-level (ASVS L1): the auditor read the implementing code and the named tests and confirmed each asserts the property.
- No test was executed during the audit; the auditor's pytest call was denied by the permission system and not retried. Execution evidence is the recorded green runs of 18-37 and 18-38 (full 9-suite `--check` on 5e786ea).
- Independent checks the auditor did run (read-only): frozen-tree sha256 of `experiments/configs/release_v1.yaml` recomputed over 114 files and equal to the recorded value; `git diff 5e786ea HEAD` outside `.planning/` empty; held-out lock `access_count: 1`; grep of README.md, AGENTS.md and docs/*.md for host paths, `file://`, TCGA barcodes and GDC UUIDs clean.
- SUMMARY threat flags: one (18-10 `benchmark_inference_e2e.py` uvicorn child). Confirmed loopback-only: `LOOPBACK = "127.0.0.1"` (BENCH:68), `--host LOOPBACK` (BENCH:230-233), ephemeral port bound on loopback (BENCH:235-238), scrubbed `WSI_*` env, stopped in `finally`.
- Doc lag (no threat impact): docs/v1-report.md, README.md and docs/TODO.md still describe U-9 and the demo rehearsal as pending; 18-UAT.md (2026-11-03) records both as pass.

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-11-03
