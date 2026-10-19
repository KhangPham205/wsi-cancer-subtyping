---
phase: 10-explainability-screening-output-ui
plan: 05
subsystem: api
tags: [safety-texts, yaml, i18n, torch-free, forbidden-terms]

requires:
  - phase: 07-inference
    provides: "pipeline.DISCLAIMER constant read via ast for the allowed_data_terms check"
provides:
  - "wsi_ai.generation.safety_texts: load_safety_texts, SafetyTexts, SafetyTextsError, REQUIRED_V0_KEYS, FORBIDDEN_EN_PATTERN, FORBIDDEN_VI_TERMS"
  - "Packaged safety_texts.v0.yaml (12 D-45 keys, EN + VI drafts UNVERIFIED) in JSON-compatible YAML"
  - "Content-rule test suite (parity, NFC, sha, forbidden terms only negated, disclaimer allowlist, torch-free)"
affects: [10-10, 10-15, 10-23, 13-01]

actuals:
  tokens: 7000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Packaged data file read with importlib.resources + yaml.safe_load, strict schema validation at load"
    - "JSON-compatible YAML so the frontend reads the same file as raw text + JSON.parse (one source)"
    - "Shared D-37 forbidden-term definitions exported from the loader module"

key-files:
  created:
    - src/ai/wsi_ai/generation/__init__.py
    - src/ai/wsi_ai/generation/safety_texts.py
    - src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml
    - src/ai/tests/test_safety_texts_v0.py
  modified:
    - src/ai/pyproject.toml

key-decisions:
  - "Ownership branch (D-45): safety_texts.py did not exist (Phase 13 not landed), so this plan created the loader; Phase 13 extends it instead of replacing it"
  - "VI drafts are UNVERIFIED (review.vi, Q-F open); unverified_keys('vi') returns all 12 keys, 'en' is the SOURCE language"
  - "FORBIDDEN_EN_PATTERN is case-insensitive and FORBIDDEN_VI_TERMS is compared against lower-cased NFC text; both live in safety_texts.py so API tests share one definition"
  - "Tests use as_dict(lang) for raw templates; no extra public accessor was added beyond the planned API"

patterns-established:
  - "Forbidden-term check: strip allowed_negations (longest first, case-insensitive), then assert no pattern/term remains"
  - "Torch-free guard via fresh-interpreter subprocess import"

requirements-completed: [XAI-05]

duration: ~25min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 05: Safety Texts v0 Summary

**Packaged, versioned safety texts v0 (12 D-45 keys, EN source plus UNVERIFIED VI drafts) behind a strict torch-free `load_safety_texts` loader, with D-37 forbidden-term, NFC, parity, sha and disclaimer-allowlist rules under test.**

## Performance

- **Duration:** ~25 min (Task 1 in the previous executor, Task 2 and close-out here)
- **Wave:** 1, depends_on: []
- **Tasks:** 2 (tracer + TDD content rules)
- **Files modified:** 5

## Accomplishments

- `load_safety_texts("v0")` reads `wsi_ai/generation/texts/safety_texts.v0.yaml` through `importlib.resources`, parses with `yaml.safe_load`, validates schema `safety-texts/0`, version `texts-0.1.0`, exactly the 12 keys and non-empty NFC `en`/`vi` strings, and exposes a 16-hex sha256 of the file bytes.
- `SafetyTexts.get(key, lang, **vars)` interpolates strictly: unknown key, unsupported lang or a missing `{variable}` raises `SafetyTextsError`.
- The YAML is JSON-compatible (`json.loads == yaml.safe_load`) so the frontend (10-15) reads the same file without a copy.
- Content rules enforced by tests: EN/VI key and placeholder parity, VI marked UNVERIFIED, NFC for texts/negations/data terms, no D-37 forbidden wording outside `allowed_negations`, template variable names never forbidden words, pipeline `DISCLAIMER` (read via `ast`) present as an escaped `allowed_data_terms.en` pattern, torch-free import.

## Task Commits

1. **Task 1 (tracer): Packaged v0 texts load through load_safety_texts and render a scope note** - `17e3455` (feat). Human-approved at the tracer checkpoint ("approved").
2. **Task 2 (TDD): Content rules**
   - RED: `c7709d4` (test) - failing content-rule tests (collection failed on the missing `FORBIDDEN_*` exports)
   - GREEN: `84d50cf` (feat) - export `FORBIDDEN_EN_PATTERN` / `FORBIDDEN_VI_TERMS`; the YAML needed no change, all tests passed against the Task 1 content

**Plan metadata:** recorded by the docs(10-05) close-out commit.

## Files Created/Modified

- `src/ai/wsi_ai/generation/__init__.py` - import-light package marker
- `src/ai/wsi_ai/generation/safety_texts.py` - loader, `SafetyTexts`, errors, D-37 forbidden-term definitions
- `src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml` - the 12 texts (EN, VI UNVERIFIED), `allowed_negations`, `allowed_data_terms`
- `src/ai/pyproject.toml` - `"wsi_ai.generation" = ["texts/*.yaml"]` package-data entry
- `src/ai/tests/test_safety_texts_v0.py` - 11 tests (loader + content rules)

## Decisions Made

See `key-decisions` above. No `.env.example` change was needed (no new `WSI_*` setting), so there is no user action for that file.

## Amendment for Phase 13 (13-01)

13-01 must keep all 12 keys (`banner`, `scope_note`, `confidence_label`, `confidence_note`, `model_confidence_meaning.uncalibrated`, `model_confidence_meaning.calibrated`, `heatmap_note`, `heatmap_caption`, `contribution_note`, `gallery_note`, `encoder_note_imagenet`, `synthetic_watermark`), their names and meanings, and the `allowed_negations` / `allowed_data_terms` semantics (negations are stripped from authored text before the D-37 check; data terms are regexes for data the phase does not author). Phase 13 owns `test_v0_keys_preserved` to guard this. v0 -> v1 needs no key rename because the dotted spelling is already v1's.

## Deviations from Plan

None - plan executed exactly as written. The GREEN step required no YAML adjustment because the Task 1 drafts already satisfied every rule.

**Total deviations:** 0. **Impact:** none.

## Issues Encountered

- The two known pre-existing failures noted for this phase (`test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` and three `test_dual_path.py` wall-time-budget tests) did not fail in the final full run: `1767 passed, 1 skipped` in 240 s. They remain logged in `deferred-items.md` as timing/environment-sensitive.

## Known Stubs

None. The VI texts are real drafts, intentionally UNVERIFIED pending native clinical review (Q-F, D-44); this is a tracked open question, not a stub.

## Threat Flags

None. `yaml.safe_load` only (T-10-05-01), exact EN D-45 text plus `test_forbidden_terms_only_negated` and VI UNVERIFIED (T-10-05-02), `texts_version` and content sha256 exposed (T-10-05-03).

## Self-Check: PASSED

- Files found: safety_texts.py, `texts/safety_texts.v0.yaml`, `__init__.py`, `tests/test_safety_texts_v0.py`.
- Commits found: 17e3455, c7709d4, 84d50cf.
- `tests/test_safety_texts_v0.py` 11 passed; full `src/ai` suite 1767 passed, 1 skipped.
- Acceptance: `grep -c FORBIDDEN_EN_PATTERN safety_texts.py` = 1; `safe_load` present, no `yaml.load(`.
