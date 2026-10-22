---
phase: 11-knowledge-base-corpus-kg
plan: 27
subsystem: knowledge
tags: [real-data, fetch, pin, nci, pmc, efetch, nci-glossary, nhs, r-level]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 11-01
    provides: registry schema, WSI_NCBI_TOOL/WSI_NCBI_EMAIL convention, exit tables
  - phase: 11-knowledge-base-corpus-kg plan 11-09
    provides: the 22-entry v1 registry with automated/manual split
  - phase: 11-knowledge-base-corpus-kg plan 11-11
    provides: pin --from-staging and the V12 lock rules
provides:
  - 14 real pinned raws (5 NCI HTML, NCI glossary bundle, 6 PMC JATS, 2 NHS) with verify exit 0
  - fetch host-check fix for efetch/api service hosts + regression tests
affects: [11-28 manual acquisition, 11-29 normalisation, 11-30 KG/index build]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
# Same estimateTokens scale (chars/4 over the realized diff), never a harness token count.
actuals:
  tokens: 6000
  tasks: 2
  commits: 2
  plan_head_before: 8d3f304af10239b7cca6d962549ae0d3aff3f590
  plan_head_after: 1a0d84dcab36242ef49d2cb97e3576dea9fded82

# Tech tracking
tech-stack:
  added: []
  patterns: ["acquisition service-host allowlist keyed by entry.acquisition"]

key-files:
  created: []
  modified: [src/ai/wsi_ai/knowledge/fetch.py, src/ai/tests/test_knowledge_fetch.py, knowledge/sources.lock.yaml]

key-decisions:
  - "Fixed _check_final_host to allow the efetch/api service hosts instead of reporting the 7 fetches as refused (Rule 1 bug; docstring and V12 already blessed those hosts)"
  - "KB-02 stays open: requirements-completed is [] because 11-28 shares KB-02 and has no SUMMARY yet (same convention as 11-12)"

patterns-established:
  - "Fetch host policy: entry url/alt_urls hosts plus the acquisition's own service host (eutils for efetch, webapis for api)"

requirements-completed: []

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "14 automated sources fetched into staging with ok, sha256, bytes, licence URL/quote and bot_check recorded"
    verification:
      - kind: other
        ref: "PYTHONPATH=src/ai src/backend/.venv/bin/python -m wsi_ai.knowledge.sources fetch --all-auto (exit 0, failed 0, staged 14)"
        status: pass
    human_judgment: false
  - id: D2
    description: "fetch host-check fix for efetch/api service hosts with 3 regression tests"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_fetch.py (33 passed, incl. 3 new 11-27 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "14 sources pinned by HungPham-VNU; sources verify and validate exit 0 on the real lock"
    verification:
      - kind: other
        ref: "PYTHONPATH=src/ai src/backend/.venv/bin/python -m wsi_ai.knowledge.sources verify (exit 0) + validate (exit 0)"
        status: pass
    human_judgment: false

# Metrics
duration: 8min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 27: Real Automated Source Fetch and Pin Summary

**14 real sources fetched, pinned and verified (5 NCI HTML, NCI glossary bundle, 6 PMC JATS, 2 NHS); one Rule-1 fetch bug fixed with regression tests.**

## Performance

- **Duration:** 8 min
- **Started:** 2026-10-18T20:15:18Z
- **Completed:** 2026-10-18T20:23:00Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments

- `sources fetch --all-auto` staged all 14 automated sources with 0 failures (exit 0)
- All 14 staged fetches pinned by HungPham-VNU into `knowledge/sources.lock.yaml` (sorted keys, one pin per source)
- `sources verify` and `sources validate` both exit 0 on the real lock
- Fixed the fetch host check that refused every real efetch/api fetch; 33/33 fetch tests pass
- `git status --porcelain data/` is empty: all raws/staging stay under ignored `data/`

## Task Commits

Each task was committed atomically:

1. **Task 1: Fetch every automated source into staging and record the summary** - `ae296a1` (fix: service-host allowlist + 3 regression tests; the fetch itself writes only ignored `data/`)
2. **Task 2: Pin every accepted staged fetch and verify the real lock** - `1a0d84d` (feat: 14 pins in `knowledge/sources.lock.yaml`)

**Plan metadata:** committed separately (docs: complete plan, see STATE/ROADMAP update).

## Fetch Summary (Task 1 record; metadata only, no source text)

`sources fetch --all-auto` run 2026-10-18, exit 0, `failed: 0`, `staged: 14`. WSI_NCBI_TOOL/WSI_NCBI_EMAIL unset, so the 3 req/s polite limit applied. No source was refused, so nothing moves to a manual list for a refusal reason.

| source_id | staging_ts | sha256 (short) | bytes | licence | bot_check |
|---|---|---|---|---|---|
| nci_pdq_nsclc_treatment_hp | 2026-10-18T201735Z | 796611c71652 | 819938 | NCI free-of-copyright + quote | pass |
| nci_pdq_nsclc_treatment_patient | 2026-10-18T201735Z | 725d7c928d59 | 209684 | NCI free-of-copyright + quote | pass |
| nci_fs_pathology_reports | 2026-10-18T201736Z | 0ae0d5066558 | 65914 | NCI free-of-copyright + quote | pass |
| nci_biomarker_testing | 2026-10-18T201737Z | ae19894cad3b | 64980 | NCI free-of-copyright + quote | pass |
| nci_cancer_staging | 2026-10-18T201738Z | a5b9d3fb0670 | 43894 | NCI free-of-copyright + quote | pass |
| nci_dictionary_terms | 2026-10-18T201811Z | 13d681398d73 | 16189 | NCI free-of-copyright + quote | not_applicable |
| pmc5876647_inamura2018_ihc | 2026-10-18T201813Z | 07818de4878f | 182252 | CC-BY-4.0 + MDPI quote | not_applicable |
| pmc5581350_inamura2017_who | 2026-10-18T201814Z | 45183ad10f17 | 99332 | CC-BY-4.0 (JATS licence check passed) | not_applicable |
| pmc8141968_kcpsg2021_biomarker | 2026-10-18T201815Z | a57ce4be0f20 | 127447 | CC-BY-NC-4.0 (JATS licence check passed) | not_applicable |
| pmc10948551_hofman2024_molpath | 2026-10-18T201817Z | 719e6bd8a018 | 231132 | CC-BY-4.0 (JATS licence check passed) | not_applicable |
| pmc8525055_guirado2022_mdt | 2026-10-18T201819Z | 96ee9b7c7988 | 119411 | CC-BY-4.0 (JATS licence check passed) | not_applicable |
| pmc10608158_lalic2023_sampling | 2026-10-18T201820Z | 95bbeed33143 | 125406 | CC-BY-4.0 (JATS licence check passed) | not_applicable |
| nhs_lung_cancer_symptoms | 2026-10-18T201821Z | 6294459c365d | 32225 | OGL-UK-3.0 + quote | pass |
| nhs_lung_cancer_tests_next_steps | 2026-10-18T201822Z | e3e30c886c24 | 26770 | OGL-UK-3.0 + quote | pass |

Licence URLs: NCI `https://www.cancer.gov/policies/copyright-reuse`; JATS `https://creativecommons.org/licenses/by/4.0/` (CC-BY-NC item: `.../by-nc/4.0/`); NHS `https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/`. NCI quote: "Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission." OGL quote: "You are free to copy, publish, distribute and transmit the Information, and to adapt it, provided you acknowledge the source of the Information." MDPI quote: "Licensee MDPI, Basel, Switzerland. This article is an open access article distributed under the terms and conditions of the Creative Commons Attribution (CC BY) license".

Pinned full shas (from the verified lock): hp `796611c716528ab060d116f8927a07d1df29b3b277dab09630ba145f2b18d976`, patient `725d7c928d5972fae479a5021fb1bc82d63804109f8ba348799d941ccd365c9b`, pathology `0ae0d506655840ad344522133936ad6e24bd852e714f2f8e8d3bbaa5b7f1ff2f`, biomarker `ae19894cad3b8a0e52d44f2d17b3d0b6b8a148ca3a729af866bb9f33bc3cfcc7`, staging `a5b9d3fb06705fd0f62b2fa758ae2fd5aafe1bec81c1616844de2643ea37ee69`, dictionary `13d681398d7330a88a24ca76bcb9c06dd73656d70858a522eb06e2cb1ec80431`, pmc5876647 `07818de4878f5057bd95aaf6f859a76eabf549a604d07ffdf06eb5f9d6fdd7f2`, pmc5581350 `45183ad10f17976b9590e387e8f0619a4afdff74bdb20e863f8c20e1697d8bb7`, pmc8141968 `a57ce4be0f20671692cc0ec2c6ccc1e7e86efedf066aa24624f6794ad583ccac`, pmc10948551 `719e6bd8a018f6afd2ca103eb0a5efad77d4f969131fe9fac53101fa72238315`, pmc8525055 `96ee9b7c7988d38811cb839906f3e0c1c3547f861c76ac7b4c3919f4d0830ccf`, pmc10608158 `95bbeed33143e48cbd3438fd97dc0c127fbc1be0c21d62767e4f329ebcf53cbf`, nhs-symptoms `6294459c365d2c6fd68ea912d7c51ffbce3806c9f5c1d20021d275aaa1e0366`, nhs-tests `e3e30c886c246fc095b3c3f3726ea9e8560bf5a2fec43a55a1fff0c2519504`.

Notes: all pins carry `pinned_by: HungPham-VNU` (pinning is not an approval, D-15). The lock holds 14 pins with sorted keys; `grep -c "^    sha256:" knowledge/sources.lock.yaml` prints 14 (bare `grep -c "sha256:"` prints 28 because each pin also carries a null `original_sha256`). BYT was never fetched (11-01 row Q-D). No other source was acquired here. The two NHS pages fetched cleanly, so no refused NHS page moves to the 11-28 manual list (11-01 row Q5 not triggered). Staging holds extra timestamp dirs from the pre-fix probe run and one redundant re-run; all are ignored and the pins reference the latest ts above.

## Manual hand-off for 11-28

Non-automated sources untouched by this plan (manual + repo acquisitions): `cdc_lung_cancer_basics`, `cdc_lung_cancer_symptoms`, `cdc_lung_cancer_treatment`, `statpearls_nbk519578_luad`, `statpearls_nbk564510_lusc`, `byt_qd4825_2018_nsclc_vi` (pending_acquisition), `firstparty_ai_output_explainer_en`, `firstparty_ai_output_explainer_vi` (repo pins).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/fetch.py` - `_check_final_host` allows the efetch/api service hosts for their own acquisition
- `src/ai/tests/test_knowledge_fetch.py` - 3 regression tests (real-style urls for efetch/api, off-host refusal)
- `knowledge/sources.lock.yaml` - 14 real pins (was `pins: {}`)
- `.planning/phases/11-knowledge-base-corpus-kg/11-27-SUMMARY.md` - this file

## Decisions Made

- Fixed the fetch host check instead of reporting 7 refused sources: the module docstring and the V12 pin rules already blessed the eutils/webapis hosts, so the implementation was missing documented intent, not enforcing a policy choice.
- `requirements-completed: []`: KB-02 is shared with 11-28 (manual acquisition, no SUMMARY yet), so per the shared-ID gate it is not marked complete here.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `_check_final_host` refused every real efetch/api fetch with `redirect_host`**
- **Found during:** Task 1 (first `fetch --all-auto`: 7 ok, 7 refused `redirect_host`)
- **Issue:** efetch requests always go to `eutils.ncbi.nlm.nih.gov` and glossary api requests to `webapis.cancer.gov`, but the check only allowed the entry `url`/`alt_urls` hosts (article/dictionary pages). Unit tests never caught it because they used service-host urls in the fixture entries.
- **Fix:** `_check_final_host` additionally allows the E-utilities host for `efetch` acquisitions and the webapis host for `api` acquisitions; added 3 regression tests with real-style registry urls plus an off-host refusal test.
- **Files modified:** src/ai/wsi_ai/knowledge/fetch.py, src/ai/tests/test_knowledge_fetch.py
- **Verification:** `test_knowledge_fetch.py` 33 passed; re-ran `fetch --all-auto` → exit 0, 14 staged, 0 failed; broader knowledge suite 667 passed, 2 skipped
- **Committed in:** ae296a1 (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (1 bug)
**Impact on plan:** The fix was required to achieve the plan objective at all; no scope creep (no registry, schema or CLI-surface change).

## Issues Encountered

- First fetch run refused the dictionary bundle + 6 PMC articles with `redirect_host` (the deviation above). Re-ran once after the fix per the plan's retry budget and reached 14/14.
- The NHS symptom page bytes were identical across runs but the sha differed between the probe run and the pinned run (dynamic page content); pinning the exact staged bytes keeps `verify` green.

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: tampering-guard-narrowing | src/ai/wsi_ai/knowledge/fetch.py | `_check_final_host` now allows one extra service host per acquisition; mitigated by keying strictly on `entry.acquisition` (efetch/api only, never http) and covered by the off-host refusal test |

T-11-80 mitigations hold: only bot-check-passing HTML and licence-checked JATS were pinned; no challenge page or unlicensed article entered the lock. T-11-81 holds: raws/staging are git-ignored (`git status --porcelain data/` empty) and this SUMMARY carries metadata only.

## User Setup Required

None - no external service configuration required. (WSI_NCBI_TOOL/WSI_NCBI_EMAIL remain optionally unset; fetches ran under the 3 req/s polite limit.)

## Next Phase Readiness

- Automated half of the real corpus is pinned and verifiable; 11-28 (manual acquisition) can proceed — its `depends_on: ["11-27"]` is satisfied.
- KB-02 completes with 11-28; normalisation/KG/index plans consume `data/knowledge/raw/` via `sources verify`.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: `.planning/phases/11-knowledge-base-corpus-kg/11-27-SUMMARY.md` on disk.
- FOUND: commits `ae296a1`, `1a0d84d` (ancestors of HEAD).
- Task 1 acceptance: `sources validate` exit 0, `data/knowledge/staging` exists, `git status --porcelain data/` empty.
- Task 2 acceptance: `grep -c "^    sha256:" knowledge/sources.lock.yaml` prints 14; SUMMARY lists 14 pinned + 8 manual hand-off ids, 0 refused.
- Plan `<verification>`: `sources verify` exit 0; `sources validate` exit 0.
