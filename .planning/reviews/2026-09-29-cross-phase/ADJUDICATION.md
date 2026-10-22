# Review adjudication — Claude retry

Verdict: **NEEDS REVISION**, scoped to contexts and prospective plan breakdowns. There are no execution PLAN.md artifacts.

Claude returned 19 substantive findings via the GSD review lane. It corroborated the original 14 host concerns and introduced five leads. Host verification accepts XR-15..XR-18 with qualifications below; XR-19 is existing, deferred metadata debt. The normalized register contains **18 open items (7 HIGH, 10 MEDIUM, 1 LOW)** and **1 deferred LOW item**. None is fixed by this review.

## Agreement and limits

| Findings | Disposition |
|---|---|
| XR-01..XR-14 | Original host concerns corroborated; retain the host mechanisms and corrected source citations. |
| XR-15 | Accept competing attention test-access path; narrow the acceptance check to that path. |
| XR-16 | Accept evidence serializer handoff gap; qualify identity impact. |
| XR-17 | Accept missing scheduling prerequisites; preserve partial parallelism. |
| XR-18 | Accept stale roadmap plan ownership. |
| XR-19 | Known historical metadata, deferred; STATE already identifies it as stale. |

Claude read the prior host report. This is an external second review with access to previous findings, not a blind independent replication. Both passes inspect selected interfaces across all fifteen contexts; Claude reports reading targeted sections, not all context lines, and limited current source inspection. A phase with no finding is not thereby execution-approved.

Agreed strengths are the explicit owner/consumer contracts, provenance and synthetic-data boundaries, and held-out evaluation intent. Their concrete evidence remains in the separate [host report](HOST-REVIEW.md) and [Claude report](CLAUDE-REVIEW.md); these strengths do not resolve the contradictions in the register.

## Corrections to raw reviewer recommendations

- **XR-01:** The namespace mismatch is confirmed. Do not rely on the extra assertion that pilot G necessarily changes development folds.
- **XR-02:** Use the owning Phase 5 full-dataset split contract, not Claude's proposed `dev` argument; retain its explicit test-membership strategy and shared writer.
- **XR-07:** The missing version/order gate is confirmed. Actual cache or audit corruption has not been demonstrated by this review.
- **XR-10:** Duplicate exception ownership can diverge; an unconditional `internal_error` outcome is not proven because mappings may use error codes.
- **XR-11:** Confidence strings are code-owned, not generated freely by the LLM.
- **XR-14:** Canonical R-31 remains the default authority. Keeping it requires no new user permission; any later policy amendment must be explicit.
- **XR-15:** Reject a project-wide single-TestLock-callsite requirement: Phase 5 training and Phase 17 evaluation are legitimate users. Phase 10 already requires a recorded reason for the extra access; the issue is conflicting evaluation pathways, not an unguarded silent bypass.
- **XR-16:** Phase 13 already permits `text.normalize`. Pack hashes are audit evidence, not fields of `IdentityComponents` (13-CONTEXT.md:547,576), so automatic insight/answer ID changes or inevitable cache corruption are not established. Use behavioral round-trip checks rather than a blanket ban on JSON APIs.
- **XR-17:** Some cross-track work can run in parallel and some prerequisites are transitive. Require reachable hard dependencies and explicit real-data gates, not a redundant union of every plan-level edge in every phase header.
- **XR-19:** STATE already identifies the metadata as historical and stale. Retain this as deferred cleanup, not a new blocker or evidence that current agents consume it.

The raw Claude response is preserved unchanged, including its original line references and stronger claims. [findings.json](findings.json) and the per-phase handoffs carry the adjudicated wording and acceptance checks.
