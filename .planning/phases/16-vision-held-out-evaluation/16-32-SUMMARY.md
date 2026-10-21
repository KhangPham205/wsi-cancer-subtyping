---
phase: 16-vision-held-out-evaluation
plan: 32
subsystem: frontend
tags: [gap-closure, g-1, g-3, frontend, i18n, attention-lines, ci-of-the-mean, in-05, d-36]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-31 card endpoint serving attention_uv_median_rho and the allowlisted randomisation_stage, randomisation_level, attention_uv_level tokens"
provides:
  - "Rho lines render their bracket as '95 % CI of the per-slide mean' (EN and VI); the deletion line keeps '95 % CI lo to hi'"
  - "Attention lines built from the card tokens: level-named randomisation line, attention_head line, deletion, fold (fixed order, up to four)"
  - "HeldOutAttentionChecks typed with attention_uv_median_rho, randomisation_stage, randomisation_level, attention_uv_level"
  - "heldOutGuard rule 5 fails closed when the card has a weights prefix and the block has none (IN-05a)"
  - "16-UI-SPEC.md amendment note (gap closure 16-32)"
affects: [16-33, 16-34, 16-38]

estimate:
  tokens: 50000
  raw_tokens: 50000
  tasks: 3
  confidence: low
actuals:
  tokens: 7500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "A backend level token only selects a catalogue key; the token string is never rendered (unknown token gives the generic text)"
    - "attentionValue(raw, lang, t, ciKey): the CI label is a parameter, so the mean label and the plain CI label share one formatter"

key-files:
  created: []
  modified:
    - "src/frontend/src/features/screening/HeldOutBlock.tsx"
    - "src/frontend/src/features/screening/heldOut.ts"
    - "src/frontend/src/services/api.ts"
    - "src/frontend/src/i18n/en.ts"
    - "src/frontend/src/i18n/vi.ts"
    - "src/frontend/src/features/screening/ModelCard.test.tsx"
    - "src/frontend/src/features/screening/heldOut.test.ts"
    - "src/frontend/src/i18n/i18n.test.tsx"
    - "src/frontend/src/services/api.test.ts"
    - ".planning/phases/16-vision-held-out-evaluation/16-UI-SPEC.md"

key-decisions:
  - "16-32: the 95 % bracket after a median rho is labelled 'of the per-slide mean' (the interval is of the mean, not of the median); the mean label takes a colon, the deletion label does not, so the deletion line is byte-identical to before."
  - "16-32: the pre-registered flag is named only on the encoder_and_head line; the attention_head line (V4 median rho -0.497, just under the 0.5 flag rule) states a direction sentence with no flag and no threshold."
  - "16-32: IN-05a fails closed. A non-empty card weights prefix requires the block prefix to be present and equal; a null or undefined card prefix (AnalysisPanel) still skips rule 5."

requirements-completed: [EVV-02, EVV-03]

coverage:
  - id: D1
    description: "Median rho lines show the interval as the 95 % CI of the per-slide mean in EN and VI (decimal comma); the deletion line keeps the plain 95 % CI; no rho line contains '(95 % CI ' directly followed by a number"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#labels the rho intervals as the CI of the per-slide mean and keeps the deletion CI plain"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#VI: the rho interval label uses the VI catalogue and the decimal comma"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#attention lines render with a CI, with a bare number and with a missing number, then the caveat"
        status: pass
    human_judgment: false
  - id: D2
    description: "A view with the 16-31 keys renders four lines in order (encoder-and-head randomisation, attention-head randomisation, deletion, fold); the head line carries no flag and no threshold; a view without the tokens renders the three-line 16-02 shape; an unknown token selects the generic text and is never rendered; a null attention_uv rho renders n/a with its direction sentence"
    requirement: EVV-02
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#randomisation level and the attention_head line (5 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "heldOutGuard rule 5 fails (weights) when the card has a weights prefix and the block prefix is null, undefined, empty or absent; a card prefix null or undefined still skips it"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#rule 5 fails when the card has a weights prefix and the block has none"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#member weights prefix differing from the card prefix or missing -> weights; a card prefix null or undefined skips the rule"
        status: pass
    human_judgment: false
  - id: D4
    description: "The three new catalogue keys are under every catalogue rule (EN/VI parity, NFC, one {value} variable, banned patterns and forbidden terms) and the UI-SPEC records the change"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx and src/frontend/src/features/screening/heldOut.test.ts (PHASE16_KEYS, REQUIRED_KEYS)"
        status: pass
      - kind: other
        ref: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build: 421 passed (22 files), tsc clean, build ok"
        status: pass
    human_judgment: false
  - id: D5
    description: "The VI wording of the three new keys is a draft; a medical translator reviews it in Phase 15"
    verification: []
    human_judgment: true
    rationale: "VI strings stay UNVERIFIED until reviewed (global VI_REVIEW); no test can judge medical-translation adequacy"

duration: 7min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 32: UI shows the card attention keys with the CI-of-the-mean label and a fail-closed weights guard Summary

**The held-out block now labels every median-rho bracket as the 95 % CI of the per-slide mean, names the randomisation level, shows the attention_head rho as a fourth line (token-selected, never rendered), and the client guard rejects a block with no weights prefix when the card has one (IN-05a).**

## Performance

- **Duration:** about 7 min (about 21:31Z to 21:38Z)
- **Tasks:** 3 (a tracer, a TDD auto task, an auto task)
- **Files modified:** 10 (none created); 270 insertions, 24 deletions across the plan's commits and the UI-SPEC

## Accomplishments

- Task 1 (tracer, 636bcf9): catalogue key `modelcard.held_out.ci_of_mean` (EN `95 % CI of the per-slide mean`, VI draft `KTC 95 % của giá trị trung bình theo slide`); `attentionValue(raw, lang, t, ciKey)` takes the CI label key. Randomisation and fold lines render `{number} (95 % CI of the per-slide mean: lo to hi)`; the deletion line renders `{number} (95 % CI lo to hi)` as before. The first assertion of the existing attention test moved to the corrected fragment (a label correction, not a weaker assertion). Two new tests: the EN label with the plain deletion CI and the `/\(95 % CI [-−\d]/` absence check on both rho lines, and the VI label with the decimal comma.
- Task 2 (62e5ded): `HeldOutAttentionChecks` gains `attention_uv_median_rho`, `randomisation_stage`, `randomisation_level`, `attention_uv_level`. `attentionLines(checks)` replaces the fixed list: line 1 randomisation (the `attention_randomisation_encoder` text only for stage `instance_encoder` with level `encoder_and_head`, else the generic text), line 2 `attention_randomisation_head` (only when the key is present), then deletion and fold. Two EN keys with the plan's target text and VI drafts with the single `{value}`. Five behavior tests (four-line order, pre-registered wording on line 1 and no flag or `0.5` on the head line, three-line 16-02 shape, unknown token never rendered, null uv rho gives `n/a` with its direction sentence). The banned-pattern, forbidden-term and variable tests pass for both languages on the new keys.
- Task 3 (576db9d): `heldOutGuard` rule 5 now fails (`weights`) whenever `context.weightsPrefix` is a non-empty string and the view prefix is missing, empty or different; a null or undefined card prefix skips it. The code comment and the `HeldOutGuardContext` doc say so. `api.test.ts` evaluated view carries the uv rho and the three tokens. The 16-UI-SPEC amendment note (gap closure 16-32) records the three keys, item 8, the typed keys, H6 "one to four lines" and rule 5.

## Task Commits

1. **Task 1: CI-of-the-mean label on the rho lines** - `636bcf9` (feat)
2. **Task 2: randomisation level and attention_head line** - `62e5ded` (feat)
3. **Task 3: IN-05a guard rule 5, test lists, UI-SPEC amendment** - `576db9d` (fix)

**Plan metadata:** the docs commits that follow this file (summary, then state and roadmap).

## Guard test rename and flipped expectation (IN-05a)

- The test formerly named `member weights prefix differing from the card prefix -> weights; absent on either side skips the rule` is renamed `member weights prefix differing from the card prefix or missing -> weights; a card prefix null or undefined skips the rule`.
- Its second expectation (block prefix `null` against `GUARD_CONTEXT`, whose card prefix is set) flipped from `{ ok: true }` to `{ ok: false, reason: "weights", synthetic: false }`. The differing-prefix expectation and the two card-prefix null and undefined expectations (`{ ok: true }`) are unchanged.
- New test `rule 5 fails when the card has a weights prefix and the block has none` covers the key removed, `undefined` and `""`.
- One further fixture needed the matching prefix (never a weaker rule): the ModelCard test `no usable metric: the table is omitted, the block keeps its heading and the small-n note (S6)` built a held-out block without `member_weights_sha256_prefix` against a card with a prefix; it now carries `WEIGHTS_PREFIX`. No other frontend test paired a missing block prefix with a set card prefix (full vitest run).

## Deviations from Plan

**1. [Rule 3 - Blocking] Catalogue coverage lists moved from Task 3 into Task 2's commit**
- **Found during:** Task 2 verify (`vitest run src/features/screening src/i18n`)
- **Issue:** the key-set test in `heldOut.test.ts` ("no other key lives under the held-out prefixes") fails as soon as a key is added to the catalogue without `PHASE16_KEYS`, so Task 2's own verify could not pass.
- **Fix:** the three keys went into `PHASE16_KEYS` (`heldOut.test.ts`) and the two Task 2 keys into `REQUIRED_KEYS` (`i18n.test.tsx`) in the Task 2 commit instead of Task 3. Same content as the plan asks.
- **Files modified:** `src/frontend/src/features/screening/heldOut.test.ts`, `src/frontend/src/i18n/i18n.test.tsx`
- **Committed in:** 62e5ded

**2. [Process] TDD RED not observed separately for Task 2**
- The builder and the behavior tests were written in the same pass, so a failing run of the five tests before the builder was not captured. The tests assert the new order, wording and token behavior, and fail against the old fixed list by construction (no head line, generic first line).

**3. [Process] Tracer gate**
- Task 1 is a tracer and auto mode is off (`workflow.auto_advance` false), so the protocol asks for an interactive stop after the tracer commit. The run continued because the orchestrator asked for the whole plan in one sequential run; the tracer `<verify>` (vitest of the two files plus tsc) had passed before the commit and the full gates pass at the end.

**Total deviations:** 1 auto-fixed (Rule 3), 2 process notes. **Impact:** no scope change; same files and assertions as planned.

## Issues Encountered

- Negative numbers render with an ASCII hyphen-minus (`-0.497`), not U+2212, through `formatNumber`; the new tests assert that form. The plan's `/\(95 % CI [-−\d]/` check covers both.
- The first draft of Task 1 put a colon after the plain `95 % CI` label of the deletion line too; the VI test caught it before commit, and the colon now applies to the mean label only.

## Known Stubs

None.

## Threat Flags

None. The change reads existing card JSON and renders React text nodes; T-16-111 (CI-of-the-mean label, vitest asserts label and absence of a bare `(95 % CI <number>` on rho lines), T-16-112 (tokens only select catalogue keys, unknown token gives the generic text, never rendered) and T-16-113 (rule 5 fails closed, S5 without numbers) are mitigated as planned.

## Verification

- `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build`: 421 passed (22 files; 413 before this wave plus the plan's new tests), tsc clean, build ok. No Playwright run (not asked by the plan).
- Acceptance greps: `modelcard.held_out.ci_of_mean` 1 in `en.ts`, 1 in `vi.ts`, 4 in `HeldOutBlock.tsx`; `attention_randomisation_encoder` 1 in `en.ts`; `attention_randomisation_head` 1 in `vi.ts` and 1 in `heldOut.test.ts`; `attention_uv_median_rho` 1 in `api.ts`; `16-32` 1 in `16-UI-SPEC.md`; `a card prefix null or undefined skips the rule` 1 in `heldOut.test.ts`.
- No command accessed the held-out test or touched the lock or the registered cards; the frontend tests use fixtures.

## Next Phase Readiness

Ready for 16-33 (re-applies the six real cards with the new keys; until then the real cards carry none of them and the UI shows the three-line shape with the corrected label) and 16-34 (EVV-02 and EVV-03 return to Complete after the user's approval). 16-38 records the ADR and CONTEXT amendment notes. The VI texts of the three new keys are drafts (UNVERIFIED) for the Phase 15 translator review.

## Self-Check: PASSED

- Commits 636bcf9, 62e5ded and 576db9d exist; the ten modified files are present; the full frontend gates exit 0.
