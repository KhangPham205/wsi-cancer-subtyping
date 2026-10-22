---
phase: 06
slug: tcga-nsclc-cohort-acquisition-qc
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-15
---

# Phase 06 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

Privacy note: no TCGA barcode, GDC UUID or slide file name appears in this file. Everything under `data/` was only
read, never changed.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| GDC API / `/data` (remote) → client, probe, downloader | Untrusted JSON/TSV, HTTP behaviour and partial or full slide bytes over TLS; endpoint overridable by env/flag | Public GDC metadata, open-access slide bytes (~127 GB) |
| GDC metadata strings → file-system paths | `file_id` and `file_name` are remote strings used to build paths under `data/raw/tcga_nsclc/` | Identifiers (barcodes, UUIDs) |
| Downloaded slides / partial TIFF bytes → native parsers | MD5-verified bytes parsed by OpenSlide (C) and the in-house IFD walker | Untrusted binary structure |
| Frozen metadata on disk → cohort eligibility, draw, label CSV | Remote metadata decides who enters a research cohort; a tampered snapshot must not silently change it | Labels, sites, partitions |
| Reviewer / Phase 7 / CLI failure reports → cohort membership | Manual fails, QC fails and `add-failure` reports trigger replacements | Free-text detail, identifiers |
| Cohort artifacts, docs, measurement JSON → git (public) | Only identifier-free configs, sums and docs may be committed | YAML, `SHA256SUMS.v1`, docs |
| `data/raw/tcga_nsclc` → backend registry → API JSON and logs | Anything discoverable is served by the app; file names carry barcodes/UUIDs | Display names, API bodies, server logs |
| Test doubles → test processes | Fake GDC server binds a local port | Synthetic fixtures only |

---

## Threat Register

Plan-time register (22 plans, `<threat_model>` in every PLAN). Evidence is L1 (grep-level presence of the named
control and its test), which is sufficient at `asvs_level: 1`; behaviour is additionally backed by the passing suites
and the independent re-checks recorded in `06-VERIFICATION.md`.

| Threat ID | Category | Component | Severity | Disposition | Mitigation (evidence) | Status |
|-----------|----------|-----------|----------|-------------|------------------------|--------|
| T-06-01 | Information Disclosure | registry display name | high | mitigate | `public_display_name` in `wsi_ai/slide_identity.py`, used by `slide_registry.py`; `test_tcga_display_name_redacted_in_list_and_metadata` | closed |
| T-06-02 | Information Disclosure | every GET route body | high | mitigate | OpenAPI-enumerated scan; `test_openapi_enumeration_not_blind` (`src/backend/tests/test_tcga_redaction.py`) | closed |
| T-06-03 | Information Disclosure | `PrivacyFinding` / `PrivacyLeakError` | medium | mitigate | pointer + kind only (`privacy.py`); `test_findings_carry_pointer_not_matched_text` | closed |
| T-06-04 | Denial of Service | regex scan of large payloads | low | accept | see AR-06-01 | closed |
| T-06-05 | Spoofing | FakeGdc listening socket | low | mitigate | binds `127.0.0.1` ephemeral port, per-test context manager (`fake_gdc_server.py`) | closed |
| T-06-06 | Information Disclosure | fixture identifiers | low | mitigate | synthetic `TCGA-Z*` barcodes and `uuid5` ids (`gdc_fixtures.py`) | closed |
| T-06-07 | Information Disclosure | committed benchmark / pilot JSON | high | mitigate | `scan_committed_json` + `artifact_ref` (`privacy.py`) | closed |
| T-06-08 | Tampering | writer weakening its check | medium | mitigate | named scanner profiles in `privacy.py`; `test_phase4_sanitize_and_privacy_agree_on_shared_samples`, `test_documented_difference_sets` | closed |
| T-06-09 | Spoofing | `WSI_GDC_API_URL` / `--gdc-url` override | medium | mitigate | https required except loopback, `follow_redirects=False`, TLS verify on (`gdc.py`) | closed |
| T-06-10 | Tampering | incomplete/inconsistent listings | high | mitigate | `E_GDC_PAGINATION` (`gdc.py`), `E_METADATA_INCONSISTENT` cross-checks | closed |
| T-06-11 | Tampering | file id in URL path | medium | mitigate | `stream_range` validates against `privacy.GDC_UUID` (`gdc.py`) | closed |
| T-06-12 | Tampering | slide paths from remote names | high | mitigate | `validate_file_identity` + `slide_ref_for` (`tcga_nsclc.py`) + `ensure_within` with `..` and symlink refusal (`cohort_io.py:55-80`) | closed |
| T-06-13 | Information Disclosure | `public_dataset_summary` | high | mitigate | allowlist + constant texts + `assert_public_payload_clean` (`tcga_nsclc.py`) | closed |
| T-06-14 | Tampering | annotation eligibility | medium | mitigate | fail-closed `unknown`, whole-string/prefix matching, user sign-off (06-16); residual ordering gap tracked as T-06-67 | closed |
| T-06-15 | Tampering | label derivation | high | mitigate | label from `project_id` + morphology cross-check (`selection.py`); swapped-TSS test | closed |
| T-06-16 | Tampering | unsafe identifiers in rows | high | mitigate | `X_UNSAFE_NAME` evaluated first (`selection.py`) | closed |
| T-06-17 | Repudiation | silent eligibility changes | medium | mitigate | one coded exclusion row per excluded file; real run: 271 rows, 0 without reason code | closed |
| T-06-18 | Denial of Service | IFD walk on hostile offsets | medium | mitigate | read budget, `MAX_IFD_ENTRIES`, `MAX_DESCRIPTION_BYTES`, `TiffParseError` (`tiff_header.py`) | closed |
| T-06-19 | Information Disclosure | ImageDescription free text | high | mitigate | allowlisted keys only; `test_parsed_header_drops_identifying_keys` | closed |
| T-06-20 | Tampering | download path construction | high | mitigate | identity validation + `ensure_within` for final/part/sidecar before I/O (`download.py`, `cohort_io.py`) | closed |
| T-06-21 | Tampering | content / metadata drift | high | mitigate | size + md5 vs frozen manifest, Content-MD5 and Content-Range checks → `E_METADATA_DRIFT` (`download.py`) | closed |
| T-06-22 | Denial of Service | disk exhaustion | medium | mitigate | `check_free_space` with 10% margin (`download.py`); `.part` never discovered | closed |
| T-06-23 | Information Disclosure | JSONL log / failures CSV | medium | mitigate | fixed log keys, file id only, under git-ignored `_logs/` (`download.py`) | closed |
| T-06-24 | Tampering | partition integrity (site/patient leakage) | high | mitigate | `assert_selection_invariants` on every draw; injected-leak test (`test_datasets_selection.py`) | closed |
| T-06-25 | Repudiation | non-reproducible draw | medium | mitigate | sha256 hash rank (`selection.py`); `PYTHONHASHSEED` subprocess tests | closed |
| T-06-26 | Tampering | magnification batch confounding | medium | mitigate | `balance` / `40x_only` policies, `magnification_policy` recorded in summary | closed |
| T-06-27 | Denial of Service | libopenslide on a corrupt file | medium | mitigate | open errors → `X_QC_OPEN` (`slide_qc.py`); `--only-new` resume (`qc_slides.py`) | closed |
| T-06-28 | Tampering | path to slide (QC) | high | mitigate | `qc_path_for` → `ensure_within` (`slide_qc.py`) | closed |
| T-06-29 | Information Disclosure | ImageDescription in QC rows | medium | mitigate | parsed fields only; `test_no_raw_description_fields_in_slides_qc` | closed |
| T-06-30 | Tampering | `metadata/` and manifest CSVs | high | mitigate | sha256 re-hash on load `E_METADATA_TAMPERED` (`cohort_io.py`); `verify` byte-compare `E_NOT_REPRODUCIBLE` (`build_selection.py`) | closed |
| T-06-31 | Information Disclosure | committed YAML / `SHA256SUMS.v1` | high | mitigate | D-57 scan tests; re-checked in this audit: no barcode, UUID or `.svs` in either file | closed |
| T-06-32 | Spoofing | synthetic data passed off as cohort | medium | mitigate | `check_write_targets` → `E_SYNTHETIC_GUARD` (`cohort_io.py`); `synthetic: true` marker | closed |
| T-06-33 | Tampering | `manual_review.csv` | medium | mitigate | create-only template, separate tool-owned missing-rows file, strict line-numbered reader (`slide_qc.py`) | closed |
| T-06-34 | Information Disclosure | contact sheet captions/order | medium | mitigate | slide_id-hash order and captions; blinded-caption and permutation tests (`test_datasets_qc.py`) | closed |
| T-06-35 | Tampering | CLI output locations | high | mitigate | absolute-only flags/env, `check_write_targets` (`E_SYNTHETIC_GUARD` / `E_NONCANONICAL_LAYOUT`), `ensure_within` | closed |
| T-06-36 | Tampering | re-run integrity | high | mitigate | `verify` → exit 3 `E_NOT_REPRODUCIBLE`; tamper tests (`test_tcga_nsclc_selection_cli.py`) | closed |
| T-06-37 | Information Disclosure | selection CLI stdout/stderr | medium | mitigate | summary JSON limited to ids/keys/counts; stdout scan test (`test_tcga_nsclc_selection_cli.py`) | closed |
| T-06-38 | Denial of Service | probe load on GDC / local | medium | mitigate | ≤ 4 Range reads / 64 KiB per file, abort on 200, bounded concurrency (`header_probe.py`, `probe_headers.py`) | closed |
| T-06-39 | Information Disclosure | header records | high | mitigate | parsed fields only; privacy scan on every record (`test_tcga_nsclc_probe_cli.py`, `test_datasets_tiff_header.py`) | closed |
| T-06-40 | Tampering | incomplete headers used by draw | medium | mitigate | `E_HEADERS_MISSING` (`header_probe.py`, `selection.py`, CLIs) | closed |
| T-06-41 | Tampering | engineering failures reshaping cohort | medium | mitigate | `NOT_REPLACEABLE` codes refused → `E_NOT_REPLACEABLE` (`replacement.py`) | closed |
| T-06-42 | Tampering | balance after replacement | high | mitigate | within-unit candidates, `X_BALANCE_DROP`, invariants re-asserted (`replacement.py`, `selection.py`) | closed |
| T-06-43 | Repudiation | unexplained cohort changes | medium | mitigate | `replacements_v1.csv` logs every change, hashed in `SHA256SUMS.v1` | closed |
| T-06-44 | Tampering | eligibility rules | high | mitigate | unknown categories fail closed (`selection.py`); blocking-human sign-off before the draw (06-16) | closed |
| T-06-45 | Information Disclosure | runbook text | high | mitigate | `test_docs_have_no_barcodes_uuids_filenames` + `test_docs_scan_is_not_blind` (`test_datasets_docs.py`) | closed |
| T-06-46 | Repudiation | which GDC release was used | medium | mitigate | `freeze_v1.json` records release, tag, date, sha256s (`cohort_io.py`); hashed in `SHA256SUMS.v1` | closed |
| T-06-47 | Tampering | `--only` ids / selection rows | high | mitigate | `GDC_UUID` / `validate_file_identity` → `E_UNSAFE_NAME` (`download.py` lib and CLI) | closed |
| T-06-48 | Denial of Service / data loss | prune | medium | mitigate | dry-run default, move-only, symlink/non-UUID skip, `ensure_within` (`download.py:850-924`) | closed |
| T-06-49 | Information Disclosure | partial/quarantined files in the app | medium | mitigate | non-discoverable suffixes; `test_cohort_file_discovery.py` with the real registry | closed |
| T-06-50 | Information Disclosure | committed YAML / sums | high | mitigate | identifier scan in `verify`; `test_git_ls_files_data_lists_only_readmes`; re-checked: `git ls-files data/` = `data/raw/README.txt` only | closed |
| T-06-51 | Tampering | cohort definition | medium | mitigate | blocking-human decision before the draw (06-16/06-18); `verify` exit 0 before commit (06-18, re-run in 06-VERIFICATION) | closed |
| T-06-52 | Tampering | `add-failure` input | medium | mitigate | identifier validation, unique-row resolution, refusals, append-only file, `_clean_detail` strips control chars + 500-char cap (`qc_slides.py:336`); formula-prefix gap tracked as T-06-63 | closed |
| T-06-53 | Repudiation | overstated completion | medium | mitigate | `finalize` counts unreviewed over every selected slide, exits 1 when incomplete; real `qc_final_v1.json`: complete, 0 unreviewed | closed |
| T-06-54 | Denial of Service | QC crash on a corrupt slide | low | mitigate | incremental `qc_records.jsonl` + `--only-new` resume | closed |
| T-06-55 | Information Disclosure | README / runbook / ADR | high | mitigate | `test_docs_have_no_barcodes_uuids_filenames` over every Phase 6 doc | closed |
| T-06-56 | Repudiation | acknowledgement drift | low | mitigate | exact-constant tests on `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` (`test_datasets_docs.py`) | closed |
| T-06-57 | Tampering | downloaded bytes | high | mitigate | md5 vs frozen manifest + `.verified.json` sidecars (`download.py`); 06-VERIFICATION independent re-hash 150/150 | closed |
| T-06-58 | Denial of Service | disk exhaustion in a multi-day run | medium | mitigate | disk guard with margin, resumable fetch, status ETA (`download.py` CLI) | closed |
| T-06-59 | Information Disclosure | runbook pilot numbers / commits | medium | mitigate | role labels and counts only; docs identifier-scan test | closed |
| T-06-60 | Repudiation | overstated requirement levels | medium | mitigate | levels from evidence files; DATA-06 still `[ ]` and "Partial" in `REQUIREMENTS.md` | closed |
| T-06-61 | Information Disclosure | final commit | high | mitigate | identifier scan of YAML + sums (re-checked clean); `git ls-files data/` README-only | closed |
| T-06-62 | Tampering | failed patient silently reinstated | medium | mitigate | `qc_failures.csv` merged from append-only `qc_records.jsonl` history (`replacement.py`, `slide_qc.py`) | closed |
| T-06-SC | Tampering | package installs (all 22 plans) | low | accept | see AR-06-02 | closed |

### Threats from SUMMARY flags and canon referrals

Plans 06-01, 06-07 and 06-19, `06-REVIEW.md` and `06-VERIFICATION.md` referred these items to `/gsd-secure-phase`.
None is at or above the `high` block threshold, and none changes the committed cohort.

| Threat ID | Category | Component | Severity | Disposition | Mitigation (evidence) | Status |
|-----------|----------|-----------|----------|-------------|------------------------|--------|
| T-06-63 | Tampering (CSV formula injection) | free-text cells: `add-failure --detail` → `external_failures.csv` / `qc_failures.csv`; GDC 4xx message → `_logs/download_failures.csv` (06-19 referral, REVIEW IN-01) | low | mitigate | not yet: `_clean_detail` strips control chars and caps length, but a leading `= + - @` is not neutralised; `csv_bytes` (`cohort_io.py:159`) writes cells verbatim. Files are git-ignored and operator-supplied | open — below high threshold (non-blocking) |
| T-06-64 | Information Disclosure | download CLI stdout: `fetch --dry-run` `planned_ids`, `prune` `planned`/`moved` lists print GDC UUIDs (REVIEW WR-04) | medium | mitigate | not yet: `experiments/datasets/tcga_nsclc/download.py:238`; contradicts D-57 / AGENTS.md; test asserts only "no barcode, no .svs" | open — below high threshold (non-blocking) |
| T-06-65 | Information Disclosure | backend registry logs the TCGA file name and absolute path on a stat error (REVIEW WR-08) | medium | mitigate | not yet: `src/backend/app/services/slide_registry.py:88`; redaction tests cover API bodies only | open — below high threshold (non-blocking) |
| T-06-66 | Information Disclosure | privacy scanner completeness: `PATH_LIKE` misses common path shapes; walker ignores `Mapping`/`set`/`bytes` (REVIEW WR-02, WR-03) | medium | mitigate | not yet: `privacy.py:67-77, 161-182`. Current exposure nil (only runtime consumer is the allowlisted `public_dataset_summary`); future-facing for Phases 7-15 | open — below high threshold (non-blocking) |
| T-06-67 | Tampering | annotation classifier: keep-name prefix is checked before exclude terms (REVIEW WR-06) | medium | mitigate | not yet: `tcga_nsclc.py:432-441`. All 17 DR46 categories are classified, so no patient is mis-kept today; latent for a future release | open — below high threshold (non-blocking) |
| T-06-68 | Information Disclosure | 9 public TCGA identifiers in committed pre-Phase-6 files (Phase 4/5 notes, `.planning/research/DATASET.md`, `src/ai/tests/test_labels_sites_folds.py`) (06-VERIFICATION INFO) | low | mitigate | not yet: not introduced by Phase 6; open-access GDC identifiers; conflicts with the project rule "no TCGA identifiers in committed files" | open — below high threshold (non-blocking) |
| T-06-69 | Tampering / DoS | log injection and ReDoS in scanner regexes (06-01 canon referral) | low | mitigate | ReDoS: patterns have no nested quantifiers (accepted, AR-06-01). Log injection: CLI and log output is `json.dumps`-encoded (control chars escaped); `_clean_detail` strips control chars | closed |
| T-06-70 | Tampering | path traversal from remote names (06-07 canon referral) | high | mitigate | same controls as T-06-12 / T-06-20 / T-06-28: `ensure_within` refuses `..` escape and any symlinked component (`cohort_io.py:55-80`) | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-06-01 | T-06-04 | Scanner regexes have no nested quantifiers (linear scans) and run over small API/JSON bodies, so a ReDoS is not reachable. | User (06-01 plan threat register, `accept` disposition) | 2026-10-15 |
| AR-06-02 | T-06-SC | No Phase 6 plan installed a package. httpx 0.28.1 was promoted to a runtime dependency without a new install (already present from the Phase 4 spike); PyYAML and tifffile were existing dependencies. | User (all 22 plan threat registers, `accept` disposition) | 2026-10-15 |

*Accepted risks do not resurface in future audit runs.*

---

## Recommended Follow-Ups (non-blocking)

Fix T-06-63 to T-06-68 before Phase 7 starts passing exception text and job payloads through the privacy scanner
(06-VERIFICATION recommends a code-review-fix pass for the WR items). Suggested fixes are in `06-REVIEW.md`
(IN-01, WR-02, WR-03, WR-04, WR-06, WR-08). For T-06-68, replace the identifiers with synthetic `TCGA-Z*` / `uuid5`
values or slide_ids, and extend the docs identifier-scan test to those files.

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-15 | 71 (63 plan-time incl. shared T-06-SC, 8 from flags/referrals) | 65 | 6 (all below `high`; 0 blocking) | orchestrator (`/gsd-secure-phase 06`, L1 grep evidence; ASVS 1 short-circuit, no auditor spawned) |

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed (6 open threats are below the `high` block threshold)
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-15
