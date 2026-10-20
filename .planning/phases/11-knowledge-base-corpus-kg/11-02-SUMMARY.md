---
phase: 11-knowledge-base-corpus-kg
plan: 02
subsystem: knowledge
tags: [text-normalisation, alias-key, vietnamese, canonical-json, content-ids, stdlib-only]

requires: []
provides:
  - "wsi_ai.text.normalize (R-31 owner): nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, AliasKeys, syllable_count, TEXTNORM_VERSION = textnorm-1.0.0"
  - "wsi_ai.knowledge package marker (docstring only)"
  - "wsi_ai.knowledge.canonical: canonical_json_bytes (no trailing newline), canonical_json_line, sha256_hex"
  - "wsi_ai.knowledge.ids: CHUNK/DOC/VECTORS/INDEX/KG_VERSION patterns, compute_chunk_id, compute_doc_id"
affects: [11-03, 11-18, 11-19, 11-20, 12-graphrag-retrieval, 13-router, 14-assistant-service-integration]

actuals:
  tokens: 6962      # chars/4 over the added lines of the realized diff (27849 chars)
  tasks: 3
  commits: 6
plan_head_before: 0de034df56fdf7851e5b13b81ac009b76f68b170
plan_head_after: c116c5404e4f69ad6c5c9fe3876aa930b9bcc38a

tech-stack:
  added: []
  patterns:
    - "Word-final regex = (?!\\w) and not-after-q = (?<![qQ]) for the 45-entry VI tone table"
    - "Hash inputs use canonical_json_bytes without newline; files/JSONL use canonical_json_line"
    - "Content ids: prefix_ + sha256[:16] with \\x1f field and \\x1e path separators, NFC before hashing"
    - "Invisible/bidi/combining characters in source are written as \\uXXXX escapes, never literals"

key-files:
  created:
    - src/ai/wsi_ai/text/__init__.py
    - src/ai/wsi_ai/text/normalize.py
    - src/ai/wsi_ai/knowledge/__init__.py
    - src/ai/wsi_ai/knowledge/canonical.py
    - src/ai/wsi_ai/knowledge/ids.py
    - src/ai/tests/test_text_normalize.py
    - src/ai/tests/test_knowledge_canonical.py
    - src/ai/tests/test_knowledge_ids.py
  modified:
    - src/ai/wsi_ai/__init__.py

key-decisions:
  - "canonical_json_bytes has no trailing newline (differs from Phase 6 cohort_io on purpose); canonical_json_line adds exactly one"
  - "alias_keys raises ValueError for a language other than en/vi, so a typo such as 'VI' cannot silently drop the stripped key from the D-08 collision check"
  - "compute_doc_id validates the sha with fullmatch, because ^...$ with re.match accepts a trailing newline; the five public id patterns keep the spec's ^prefix_[0-9a-f]{16}$ form"
  - "Golden chunk ids pinned 2026-10-18: chk_e608bb916ffa795d (dup 1) and chk_25b257f3c67cdb44 (dup 2), measured by an independent hashlib recomputation"

patterns-established:
  - "Golden-literal rule for chunk ids: never edit except in the commit that bumps the formula"

requirements-completed: [KG-01, KB-04, KB-05]

coverage:
  - id: D1
    description: "Stdlib-only clean_text/fold/alias_key for hyphen/space marker variants (TTF-1, PD-L1), invisible-character stripping and hyphen unification"
    requirement: KG-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_text_normalize.py (alias subset, strip_invisible, unify_hyphens, clean_text, test_module_is_stdlib_only)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every D-07 contract pair (incl. p40 != p400, EGFR/ALK/ROS1 kept apart), the 45-entry VI tone table, diacritic stripping and stripped keys for multi-syllable VI aliases"
    requirement: KG-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_text_normalize.py -k contract_pairs (26 passed) and tone/strip/stripped-key tests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Canonical JSON bytes (sorted, compact, UTF-8 unescaped, NaN refused, no newline) and canonical_json_line"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_canonical.py"
        status: pass
    human_judgment: false
  - id: D4
    description: "Content-addressed chunk/doc ids with pinned golden, separator/dup_index/NFC-NFD cases and the five id patterns"
    requirement: KB-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_ids.py"
        status: pass
    human_judgment: false

duration: "≈4h33m wall-clock (14:09–18:42 +07:00), including a user stop between Task 2 RED and GREEN"
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 02: Text Normalisation, Canonical JSON and Content Ids Summary

**Stdlib-only `wsi_ai.text.normalize` (textnorm-1.0.0: clean_text → fold → alias_key with the 45-entry VI tone table and diacritic-free stripped keys; every D-07 contract pair holds), plus `wsi_ai.knowledge.canonical` (newline-free canonical JSON bytes) and `wsi_ai.knowledge.ids` (NFC, `\x1f`/`\x1e`-separated `chk_`/`doc_` ids with pinned goldens)**

## Performance

- **Duration:** ≈4h33m wall-clock, including the interruption (the active work was much shorter)
- **Started:** 2026-10-18T07:09:08Z (base commit 0de034d)
- **Completed:** 2026-10-18T11:42:30Z
- **Tasks:** 3
- **Files modified:** 9 (8 created, 1 modified)

## Accomplishments
- `alias_key` follows D-07 steps 1–5 and merges `TTF-1 = TTF1 = TTF 1 = (TTF-1) = TTF‑1 → ttf1`, `CK5/6 → ck56` and `MET exon 14 → met exon14`. It never merges `p40`/`p400` or `EGFR/ALK/ROS1`.
- The VI tone table moves the tone of a word-final oa/oe/uy onto the first vowel (`hoá → hóa`, `thuỷ → thủy`, `khoẻ → khỏe`). It leaves `quý`, `hoàng` and `ngoài` unchanged. NFD, NFC and title-case input all fold to the same key.
- `stripped_alias_key`/`alias_keys` return a diacritic-free key only for Vietnamese input of two or more syllables.
- `canonical_json_bytes`/`canonical_json_line`/`sha256_hex`, plus `compute_chunk_id`/`compute_doc_id` and the five id patterns. Golden chunk ids are pinned.
- A fresh-interpreter test proves `wsi_ai.text.normalize` is stdlib-only. The knowledge package marker, `canonical` and `ids` import nothing outside the standard library except `wsi_ai`.

## Task Commits

1. **Task 1: Text normalisation tracer** - `7765980` (feat)
2. **Task 2: VI tone table, diacritic stripping, stripped keys, D-07 pairs**: RED `7924848` (test), GREEN `2a4acad` (feat)
3. **Task 3: Knowledge marker, canonical JSON, content ids**: RED `6eb8ae3` (test), GREEN `c116c54` (feat)
- **Deviation fix:** `4dadc43` (fix): escaped invisible/combining characters in the normalisation source

**Plan metadata:** see the docs(11-02) commit that adds this file

## Files Created/Modified
- `src/ai/wsi_ai/text/__init__.py`: package docstring (R-31)
- `src/ai/wsi_ai/text/normalize.py`: shared EN/VI normalisation and alias keys
- `src/ai/wsi_ai/__init__.py`: `text` and `knowledge` rows added to the subpackage list
- `src/ai/wsi_ai/knowledge/__init__.py`: docstring only (D-01 modules, API-safe set, import budget)
- `src/ai/wsi_ai/knowledge/canonical.py`: canonical JSON bytes/line and sha256 hex
- `src/ai/wsi_ai/knowledge/ids.py`: id patterns, `compute_chunk_id`, `compute_doc_id`
- `src/ai/tests/test_text_normalize.py`, `test_knowledge_canonical.py`, `test_knowledge_ids.py`: tests

## Decisions Made
- `canonical_json_bytes` has no trailing newline; files and JSONL lines use `canonical_json_line` (documented in the module docstring as a deliberate difference from Phase 6).
- `alias_keys` refuses unknown languages instead of treating them as English.
- `compute_doc_id` uses `fullmatch` for the sha check. The five public `*_PATTERN`s keep the spec's `^…$` form, so with `re.match` they still accept one trailing `\n`. Callers that validate untrusted ids should use `fullmatch`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Invisible and bidi characters written as literals in source**
- **Found during:** Task 3 (lint pass over this plan's files)
- **Issue:** `normalize.py` (the `_INVISIBLE`, `_HYPHENS` and `_TONE_MARKS` literals) and `test_text_normalize.py` contained raw U+202E/U+2066/U+200B/U+FEFF/U+00AD, combining tone marks and Unicode dashes (ruff PLE2502/PLE2515). A bidi override in source is the "trojan source" pattern. It also makes the R-31 rules impossible to review by eye.
- **Fix:** replaced every such character inside a (non-raw) string literal with a `\uXXXX` escape. The runtime strings are identical, and the rules and `TEXTNORM_VERSION` are unchanged.
- **Files modified:** src/ai/wsi_ai/text/normalize.py, src/ai/tests/test_text_normalize.py
- **Verification:** 92 plan tests pass; full suite 1259 passed, 14 skipped
- **Committed in:** 4dadc43

**2. [Rule 2 - Missing Critical] `alias_keys` language check and trailing-newline-safe sha check**
- **Found during:** Tasks 2 and 3
- **Issue:** an unknown `lang` (e.g. `"VI"`) would silently drop the stripped key. `^[0-9a-f]{64}$` with `re.match` accepts `sha + "\n"`.
- **Fix:** `alias_keys` raises `ValueError` outside `("en", "vi")`. `compute_doc_id` validates with `fullmatch`. Both have tests.
- **Files modified:** src/ai/wsi_ai/text/normalize.py, src/ai/wsi_ai/knowledge/ids.py and the tests
- **Committed in:** 2a4acad, c116c54

---

**Total deviations:** 2 auto-fixed (both Rule 2)
**Impact on plan:** These are hardening changes only. No public signature or contract in the plan changed.

## Issues Encountered
- **Interruption (note, not a deviation):** the user stopped the previous executor after the Task 2 RED commit, with Task 2 GREEN uncommitted. This continuation reviewed that diff, kept it unchanged, ran the tests (65 passed) and committed it as `2a4acad`.
- One full-suite run failed `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`. It is intermittent and unrelated (it passed alone and in the next full run) and is logged in `deferred-items.md`.
- `src/ai` has no ruff config. Ruff's import-sorting and line-length suggestions conflict with the existing repo style, so they were not applied. Only the PLE2502 safety finding was fixed.

## Verification
- `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_text_normalize.py tests/test_knowledge_canonical.py tests/test_knowledge_ids.py`: 92 passed
- `-k contract_pairs`: 26 passed (≥ 20 required)
- Full `src/ai` suite: 1259 passed, 14 skipped (ResNet-50 weights not installed)
- `grep -c 'TEXTNORM_VERSION = "textnorm-1.0.0"'` = 1; the `text`/`knowledge` docstring rows = 2; the five `def` names = 5; `knowledge/__init__.py` import lines = 0; pinned `chk_` literals are present

## User Setup Required

None. No external service configuration is required.

## Next Phase Readiness
- Ready for 11-03. Later plans that hash text or build alias keys import `wsi_ai.text.normalize`, `wsi_ai.knowledge.canonical` and `wsi_ai.knowledge.ids`.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

All 8 created files exist. Commits 7765980, 7924848, 2a4acad, 6eb8ae3, 4dadc43 and c116c54 are ancestors of HEAD. `check evaluation-scope --plan 11-02 --commits-only` resolves with ≥ 1 commit.
