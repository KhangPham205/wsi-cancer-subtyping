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
  - "PyPI identity check for beautifulsoup4, lxml, pypdf against the RESEARCH audit (Task 1, done)"
affects: [11-10, 11-13, 11-14]

actuals:
  tokens: 0
  tasks: 1
  commits: 0
plan_head_before: a4b2a186c7159ebdd66bd7ad15f2ab990ca8e0d1
plan_head_after: pending

tech-stack:
  added: []
  patterns: []

key-files:
  created:
    - .planning/phases/11-knowledge-base-corpus-kg/11-08-SUMMARY.md
  modified: []

key-decisions: []

patterns-established: []

requirements-completed: [KB-02, KB-03]

duration: pending
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 08: rag-build Install Summary

**INTERIM (Task 1 done, Task 2 pending) — PyPI identities verified against the audit; install not yet run.**

## Performance

- **Started:** 2026-10-18T16:54:39Z
- **Tasks:** 1 of 2

## Approval reference

- `11-01-SUMMARY.md` row `| INSTALL | install-approved |` (user 2026-10-17).
- `11-CONTEXT.md` `<user_decisions_2026_10_17>` Install row: approved `beautifulsoup4`, `lxml>=6.1.3`, `pypdf` via `pip install -e "src/ai[ml,dev,rag-build]"`.

## Task 1: PyPI identity check (done)

Fetched `https://pypi.org/pypi/<name>/json` for the three projects on 2026-10-18:

| Project | Latest version | Upload time (that version) | Source URL (project_urls) | Audit identity | Verdict |
|---|---|---|---|---|---|
| beautifulsoup4 | 4.15.0 | 2026-06-07T16:44:21Z | https://www.crummy.com/software/BeautifulSoup/bs4/ (Homepage) | crummy.com/software/BeautifulSoup | matches audit |
| lxml | 6.1.3 | 2026-09-02T14:46:05Z | https://github.com/lxml/lxml (Source) | github.com/lxml/lxml | matches audit |
| pypdf | 6.21.1 | 2026-10-17T10:29:50Z | https://github.com/py-pdf/pypdf (Source) | github.com/py-pdf/pypdf | matches audit |

- None of the three latest releases is yanked. All three have releases >= their floors (beautifulsoup4>=4.15, lxml>=6.1.3, pypdf>=6.19).
- Note: pypdf's latest moved from 6.20.1 (audited 2026-10-12) to 6.21.1 (uploaded 2026-10-17); same upstream project and source repository, so this is version drift, not an identity mismatch.
- Task 1 `<verify>` (prints three name/version lines) exited 0.

## Task 2: Install (pending)

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*
