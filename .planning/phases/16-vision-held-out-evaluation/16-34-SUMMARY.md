---
phase: 16-vision-held-out-evaluation
plan: 34
subsystem: evaluation
tags: [gap-closure, g-1, real-data, main-checkout, uat-screenshots, user-approval, traceability]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-30 card builder and validator, 16-31 card endpoint, 16-32 UI attention lines, 16-33 six re-applied cards (lock access_count 1)"
provides:
  - "Eight re-captured, DOM-checked screenshots of the Screening Model card held-out block (V4 and V0, EN and VI, 380 px and widened 640 px) replacing the 16-29 files of the same names, user-approved, commit 195e4b1"
  - "uat/README.md note for the 16-34 re-capture"
  - "EVV-02 and EVV-03 back to Complete (L) with the gap-plan evidence; the 16-02 card and UI attention gap item and its 16-29 extension marked RESOLVED"
affects: [16-38, 16-39, Phase 16 re-verification, Phase 18 report]

estimate:
  tokens: 40000
  raw_tokens: 40000
  tasks: 3
  confidence: low

actuals:
  tokens: 6000
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "UAT on the real evaluated cards through scratch copies of the model and processed directories, a DOM identifier check and content check on every crop before capture, sha256 snapshots before and after, captures kept in the scratchpad until the user approves"

key-files:
  created: []
  modified:
    - ".planning/phases/16-vision-held-out-evaluation/uat/ (eight PNG files replaced, README.md note added; commit 195e4b1)"
    - ".planning/REQUIREMENTS.md (EVV-02 and EVV-03 ticked, closure lines, traceability row Complete (L))"
    - ".planning/phases/16-vision-held-out-evaluation/deferred-items.md (16-02 gap item and 16-29 extension RESOLVED)"
    - "docs/TODO.md (attention labelling gap item ticked, EVV-03 line names the closure)"
    - "AGENTS.md (Phase 16 line drops the attention labelling from its open gap items)"

key-decisions:
  - "16-34: the user approved the eight re-captured attention screenshots; the replies are recorded verbatim below, and only after them were the files moved into uat/ and EVV-02 and EVV-03 set to Complete (L)"
  - "16-34: requirements.ready-ids reported EVV-02 and EVV-03 blocked (16-38 and 16-39 also declare them and have no SUMMARY yet); the plan's explicit instruction, acceptance criteria and verify command require both at Complete (L) after the user's approval, so they were marked by the plan's own edits (see Deviations)"

requirements-completed: [EVV-02, EVV-03]

coverage:
  - id: D1
    description: "Eight attention-bearing screenshots re-captured from the real app on scratch copies: V4 and V0, EN and VI, 380 px and widened 640 px; each preceded by a DOM check (no barcode prefix, GDC UUID, slide file name, internal id, path or long hex string) and a content check (CI-of-the-mean label, pre-registered-level line, attention-head line, deletion line with its plain CI, caveat); no horizontal scroll"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "scratchpad manifest: 8 of 8 dom_ok, ci_of_mean_label_count 3 on every crop, level_line, head_line, deletion_plain_ci, caveat true, no horizontal scroll, no clipped elements"
        status: pass
    human_judgment: false
  - id: D2
    description: "The user confirmed the re-captured screenshots (reply recorded verbatim)"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "A visual-acceptance decision; the verbatim reply is the audit record"
  - id: D3
    description: "VI attention lines (including the longer attention-head line) and VI text in the held-out block wrap without clipping at 380 px and at the widened column"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "Layout adequacy; the DOM check proves no horizontal scroll and no element clipping its own content, 'not clipped' is the judgment the user made on the screenshots"
  - id: D4
    description: "EVV-02 and EVV-03 are Complete (L) again in the requirements file, with evidence lines; EVV-01 unchanged; the 16-02 gap item and its extension are RESOLVED in deferred-items"
    requirement: EVV-02
    verification:
      - kind: other
        ref: "Task 3 verify commands: 24 PNG files in uat/, eight files byte-identical to the approved captures, README names 16-34, both checkboxes ticked, traceability Complete (L), RESOLVED marker present, lock access_count 1"
        status: pass
    human_judgment: false
  - id: D5
    description: "The real registry, processed and run trees and the lock keep their sha256 across the capture; the lock reports access_count 1"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "16-34-before.json equals 16-34-after.json byte for byte; lock sha256 51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b, access_count 1 before and after Task 3"
        status: pass
    human_judgment: false

duration: about 15min for the continuation (Task 3 and this summary); Task 1 and the Task 2 checkpoint ran in the earlier session
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 34: Re-captured attention screenshots and closure of the card and UI attention gap Summary

**Eight re-captured, DOM-checked and user-approved screenshots of the real V4 and V0 Model card held-out block (EN and VI, 380 px and 640 px) show the corrected attention lines (pre-registered level named, attention-head rho, 95 % CI of the per-slide mean), and EVV-02 and EVV-03 are back at Complete (L) with the 16-02 gap item resolved.**

## Performance

- **Duration:** about 15 min for the continuation (Task 3 and this summary); Task 1 and the Task 2 checkpoint ran in the earlier session
- **Tasks:** 3 (a tracer, a blocking-human checkpoint, an auto task)
- **Files modified in git:** eight PNG files and five text files, plus this SUMMARY, STATE and ROADMAP

## User responses (verbatim)

- Tracer human-verify (Task 1): "Approved"
- Task 2 confirmation (gate blocking-human): "approved"

## Task 1: re-capture on scratch copies (tracer, no commit by design)

- Captured by the earlier session into `$SCRATCH/16-34-capture/` (the scratchpad), with the app on scratch copies of the six registered model directories and the development slide's processed directory, the raw slide read only; Playwright Chromium, right-panel crops from the "Held-out test" row to the end of the held-out block, at 380 px and at a widened 640 px column.
- Before every capture the DOM text of the crop was checked: no barcode-prefix string, GDC UUID, slide file name, internal id, filesystem path or long hex string, no horizontal scroll: 8 of 8 clean. The content checks passed on all eight: the CI-of-the-mean label on three rho lines (randomisation, attention head and fold stability), the pre-registered-level line, the attention-head line with its rho value, the deletion line with its plain CI, the caveat, and no element clipping its own content.
- The sha256 snapshot taken after the capture equals the one taken before it byte for byte (`16-34-before.json` and `16-34-after.json`: lock, the six registered `model_card.json`, `checkpoint.json` and weights, and the development slide's processed directory). Both servers were stopped and the scratch copies deleted.
- At the start of this continuation the eight PNG files and the draft note were still in `$SCRATCH/16-34-capture/` with their capture timestamps, and the lock sha256 and count were unchanged, so the approved files are exactly the ones that were copied.

## Task 2: user checkpoint (blocking-human)

The user was shown the eight files and the draft note and replied "approved" (verbatim above). No problems were listed. EVV-02 and EVV-03 were set to Complete only after this reply.

## Task 3: move the screenshots, record the closure (commits 195e4b1 and 06998d8)

- **Screenshots (195e4b1):** the eight approved files were copied over the same-named files in `uat/` (no other file; 24 PNG files remain, each of the eight byte-identical to its approved capture) and the approved draft note was appended under the `uat/README.md` table. Done as its own commit so the later documents can point at its hash.
- **Requirements gate:** `requirements.ready-ids` for EVV-02 and EVV-03 reported both **blocked**, because 16-38 and 16-39 also declare them and have no SUMMARY yet. The plan's explicit action, acceptance criteria and verify command require `[x]` and Complete (L) for both after the user's approval (EVV-01 is not this plan's to close), so I ran `requirements.mark-complete EVV-02 EVV-03` as the plan says. It ticked both checkboxes but could not match the traceability row (one combined row "EVV-02, EVV-03") and reformatted the whole file (about 90 inserted blank lines elsewhere); I put the file back to its committed content and applied the plan's edits by hand, so the diff is only the lines below.
- **`.planning/REQUIREMENTS.md` (06998d8):** EVV-02 and EVV-03 ticked `[x]`; the two "Reverted to pending" notes kept as history; a "Closed by the Phase 16 gap plan (16-30..16-34)" line added to each with the evidence (the card keys and validator, the card endpoint, the UI lines, the re-applied cards, the user's verbatim approval and the screenshot commit); the traceability row set to Complete (L); EVV-01 unchanged.
- **`deferred-items.md`:** the "From 16-02" item and its 16-29 extension carry the marker `RESOLVED by the Phase 16 gap plan (16-30..16-34)` with the commits.
- **`docs/TODO.md`:** the card and UI attention labelling gap item ticked with pointers; the EVV-03 line names the closure. The spent-lock second-access path stays open.
- **`AGENTS.md`:** the Phase 16 line drops the card and UI attention labelling from its open gap items and keeps the spent-lock second-access path open until 16-39.
- Aggregates and labels only: no identifier in any committed line.

Observations already accepted (pre-existing or by design, as in 16-29): the backend-owned English row text and notes in the VI crops; a thin cut-off line of the row above at the top edge of the 640 px crops (8 px margin).

## Task Commits

1. **Task 1: re-capture (tracer)** - no commit (scratchpad only, by design)
2. **Task 2: [USER] confirm the screenshots** - no commit (decision recorded above)
3. **Task 3: screenshots and README note** - `195e4b1` (docs); **traceability and evidence lines** - `06998d8` (docs)

**Plan metadata:** the docs commit that carries this file, STATE and ROADMAP.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `requirements.mark-complete` reformatted the whole requirements file and could not update the combined traceability row**
- **Found during:** Task 3
- **Issue:** The tool wrote about 90 blank lines across unrelated requirements and reported `table_unmatched` for EVV-02 and EVV-03.
- **Fix:** Restored the file to its committed content (`git show HEAD:... >`, no restore or reset command), then made the plan's edits by hand (checkboxes, closure lines, traceability row).
- **Files modified:** `.planning/REQUIREMENTS.md`
- **Commit:** 06998d8

**2. [Plan instruction over the gate] The requirements gate blocked EVV-02 and EVV-03**
- **Found during:** Task 3
- **Issue:** `requirements.ready-ids` blocks an ID while a sibling plan that declares it (16-38, 16-39) has no SUMMARY.
- **Fix:** Followed the plan's explicit instruction to return both to Complete (L) after the user's approval. The blocking is reported here; 16-38 and 16-39 are documentation-only plans. Phase re-verification still decides whether the gap is closed.
- **Commit:** 06998d8

**Total deviations:** 2 (one auto-fixed, one gate override per the plan). **Impact:** none on the evidence; the requirements file diff is limited to the specified lines.

## Issues Encountered

- The first `ready-ids` call used the wrong argument form (the plan path is the first argument); the second call, with the plan path, gave the blocked result above.

## Known Stubs

None.

## Threat Flags

None. T-16-118 (no identifier in a screenshot: crop, DOM check, approval before commit), T-16-119 (scratch copies, identical snapshots, lock count 1) and T-16-120 (EVV status set only after the verbatim approval) are all mitigated.

## Hand-offs

1. **16-38 and 16-39** still declare EVV-01, EVV-03 and EVV-02, EVV-03 respectively; they edit DEV_GUIDE, experiments README, DECISIONS, CONTEXT, TODO, AGENTS and deferred-items again.
2. **Spent-lock second-access path** stays open until 16-39.
3. The held-out test is spent (lock access_count 1); nothing may be re-selected, re-tuned or re-registered because of these results. Vietnamese text remains an UNVERIFIED draft.

## Self-Check: PASSED

- Created and changed files exist: this SUMMARY, 24 PNG files and the README in `uat/` (eight byte-identical to the approved captures).
- Commits exist: `195e4b1` and `06998d8`.
- Task 3 verify commands exit 0; lock sha256 unchanged, access_count 1.
