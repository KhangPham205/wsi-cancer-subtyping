---
phase: 11-knowledge-base-corpus-kg
plan: 08
subsystem: knowledge
tags: [install, rag-build, package-legitimacy, bs4, lxml, pypdf]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-01)
    provides: "INSTALL = install-approved user decision row (2026-10-17)"
  - phase: 11-knowledge-base-corpus-kg (11-03)
    provides: "rag-build extra in src/ai/pyproject.toml"
provides:
  - "Local venv with beautifulsoup4 4.15.0, lxml 6.1.3, pypdf 6.21.1 (approved, identity-checked) for the 11-10 licence check and the 11-13/11-14 normalisers"
affects: [11-10, 11-13, 11-14]

actuals:
  tokens: 1650
  tasks: 2
  commits: 2
plan_head_before: a4b2a186c7159ebdd66bd7ad15f2ab990ca8e0d1
plan_head_after: b6883a08a9ef6b0cdc2fc7cc7b8f620403e4efe0

tech-stack:
  added: [beautifulsoup4 4.15.0, lxml 6.1.3, pypdf 6.21.1 (+ soupsieve 3.0.3 transitive dep) in src/backend/.venv only, git-ignored]
  patterns: []

key-files:
  created:
    - .planning/phases/11-knowledge-base-corpus-kg/11-08-SUMMARY.md
  modified: []

key-decisions: []

patterns-established: []

requirements-completed: [KB-02, KB-03]

coverage:
  - id: D1
    description: "PyPI identities of beautifulsoup4, lxml and pypdf verified against the RESEARCH audit (version, upload time, source URL each marked matches audit)"
    requirement: KB-02
    verification:
      - kind: other
        ref: "src/backend/.venv/bin/python PyPI JSON fetch printing three name/version lines (exit 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "rag-build extra installed in src/backend/.venv; import bs4/lxml/pypdf succeeds with lxml >= 6.1.3 and the src/ai suite still passes"
    requirement: KB-03
    verification:
      - kind: other
        ref: "import bs4, lxml, pypdf version assert command (exit 0, prints 4.15.0 6.1.3 6.21.1)"
        status: pass
      - kind: unit
        ref: "cd src/ai && ../backend/.venv/bin/python -m pytest -q (exit 0: 1543 passed, 14 skipped)"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 08: rag-build Install Summary

**The one Phase 11 dependency install: `rag-build` extra (beautifulsoup4 4.15.0, lxml 6.1.3, pypdf 6.21.1) installed in the git-ignored local venv under the recorded 2026-10-17 user approval, with PyPI identities checked against the audit first.**

## Performance

- **Duration:** ~17 min
- **Started:** 2026-10-18T16:54:39Z
- **Completed:** 2026-10-18T17:11:38Z
- **Tasks:** 2
- **Files modified:** 1 (this SUMMARY; the venv is git-ignored, no source changes)

## Approval reference

- `11-01-SUMMARY.md` row `| INSTALL | install-approved |` (user 2026-10-17).
- `11-CONTEXT.md` `<user_decisions_2026_10_17>` Install row: approved `beautifulsoup4`, `lxml>=6.1.3`, `pypdf` via `pip install -e "src/ai[ml,dev,rag-build]"` once the extra is defined.
- Extra as declared by 11-03 in `src/ai/pyproject.toml`: `beautifulsoup4>=4.15,<5`, `lxml>=6.1.3,<7`, `pypdf>=6.19,<7`.

## Accomplishments

- Task 1: all three PyPI projects confirmed to be the audited upstream projects (table below, each "matches audit"); no identity mismatch, so the install proceeded.
- Task 2: `src/backend/.venv/bin/python -m pip install -e "src/ai[ml,dev,rag-build]"` succeeded; `import bs4, lxml, pypdf` prints `4.15.0 6.1.3 6.21.1`; src/ai suite still passes (1543 passed, 14 skipped, exit 0).

## PyPI identity check (Task 1, fetched 2026-10-18)

| Project | Latest version | Upload time (that version) | Source URL (project_urls) | Audit identity | Verdict |
|---|---|---|---|---|---|
| beautifulsoup4 | 4.15.0 | 2026-06-07T16:44:21Z | https://www.crummy.com/software/BeautifulSoup/bs4/ (Homepage) | crummy.com/software/BeautifulSoup | matches audit |
| lxml | 6.1.3 | 2026-09-02T14:46:05Z | https://github.com/lxml/lxml (Source) | github.com/lxml/lxml | matches audit |
| pypdf | 6.21.1 | 2026-10-17T10:29:50Z | https://github.com/py-pdf/pypdf (Source) | github.com/py-pdf/pypdf | matches audit |

- None of the three latest releases is yanked. All three have releases >= their floors (beautifulsoup4>=4.15, lxml>=6.1.3, pypdf>=6.19).
- Install result (2026-10-18): `beautifulsoup4-4.15.0`, `lxml-6.1.3`, `pypdf-6.21.1`, plus transitive `soupsieve-3.0.3` and the `wsi-ai` editable reinstall. Nothing beyond the approved extra was installed (T-11-SC).
- Pre-install state verified: none of `bs4`/`lxml`/`pypdf` was importable before the install.

## Task Commits

1. **Task 1: Check the three PyPI identities against the audit and record the approval reference** - `05ccd43` (docs)
2. **Task 2: Install the approved rag-build extra and record the versions** - `b6883a0` (docs)

## Files Created/Modified

- `.planning/phases/11-knowledge-base-corpus-kg/11-08-SUMMARY.md` - approval reference, PyPI identity table, installed versions (this file)

## Decisions Made

None - followed plan as specified (pre-approved install + automated identity check).

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- pypdf's latest moved from 6.20.1 (audited 2026-10-12) to 6.21.1 (uploaded 2026-10-17, one day before the install). Same upstream project and source repository (`github.com/py-pdf/pypdf`), not yanked, inside the approved `pypdf>=6.19,<7` range — recorded as version drift, not an identity mismatch. No action taken.
- The pytest `-q` runs exit 0 but the final `N passed` line did not appear in the redirected log files; the count (1543 passed, 14 skipped) was established by counting progress characters (1543 `.`, 14 `s`, 0 `F`/`E`) across the full run plus the collection summary. All 14 skips are pre-existing (12 ResNet-50 weights, 1 CMU-1 cache, 1 /proc filelock).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 11-10 (JATS licence check) and 11-13/11-14 (HTML/JATS/PDF normalisers) preconditions on the parsers are now satisfiable: `bs4`, `lxml>=6.1.3`, `pypdf` importable in `src/backend/.venv`.
- KB-02/KB-03 are shared with sibling plans; the shared-ID gate keeps them open until the last declaring plan finishes.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: `.planning/phases/11-knowledge-base-corpus-kg/11-08-SUMMARY.md`
- FOUND: `05ccd43` and `b6883a0` (both ancestors of HEAD)
- Measured from ledger: `git rev-list --count a4b2a18..HEAD` = 2 (matches frontmatter `commits: 2`)
- Task 1 `<verify>` (three PyPI name/version lines) → exit 0; acceptance table above all "matches audit"
- Task 2 `<verify>` (prints `4.15.0 6.1.3 6.21.1`) → exit 0; suite exit 0 (1543 passed, 14 pre-existing skips)
