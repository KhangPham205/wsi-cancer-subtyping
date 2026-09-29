---
scope: context_and_plan_breakdown
reviewers: [codex_host, claude]
models:
  codex_host: "unknown"
  claude: "unknown"
model_sources:
  codex_host: "unknown"
  claude: "unknown"
reviewed_at: "2026-09-29T05:14:15.620030+00:00"
plans_reviewed: []
cross_ai_status: COMPLETED_NEEDS_REVISION
consensus_available: true
consensus_independence: prior_host_findings_visible
verdict: NEEDS_REVISION
---

# Cross-phase review — phases 04–18

**NEEDS REVISION.** Claude retry completed successfully with substantive feedback. The combined register tracks **19 items: 18 open (7 HIGH, 10 MEDIUM, 1 LOW), plus 1 deferred LOW metadata item**. No contract or implementation fix was applied.

Scope: 15 CONTEXT.md files and 48 prospective roadmap plan entries; **0 executable PLAN.md files**. This is a targeted design/plan-breakdown review, not execution approval or convergence. Source revision `0968395d912461185c617c34bc1ac864871b4af5`; retry HEAD `a21eefe08e63dc51a753a9a649cf421302dc045e`. All 21 checked source inputs were unchanged on retry.

## Reviewer results

| Reviewer | Result | Coverage / provenance |
|---|---|---|
| Codex host | 14 original findings; checked Claude's five additional leads | Targeted owner/consumer and existing-source inspection; [original report](HOST-REVIEW.md) retained. |
| Claude external CLI | NEEDS REVISION; corroborated XR-01..14 and added XR-15..19 | Targeted sections across all 15 contexts; limited existing-source inspection; [raw response](CLAUDE-REVIEW.md). Model identity unknown. |

Claude had access to the prior host report. Agreement is corroboration with shared prior findings, **not blind consensus**. Read [adjudication](ADJUDICATION.md) for accepted findings, narrowed claims and rejected acceptance criteria. The original quota-only attempt remains in [CLAUDE-ATTEMPT.md](CLAUDE-ATTEMPT.md); it is historical, and the external lane is no longer blocked.

## Findings

| ID | Severity | Status | Finding | Phases |
|---|---|---|---|---|
| XR-01 | HIGH | open | Held-out access uses two incompatible lock namespaces | 05, 07, 09, 16 |
| XR-02 | HIGH | open | CV consumers call fields the owning CVConfig does not provide | 05, 07, 09 |
| XR-03 | HIGH | open | CVContext is not aligned with the shared training runner | 05, 07, 09 |
| XR-04 | HIGH | open | Assistant worker calls an obsolete RAG opener signature | 11, 12, 14 |
| XR-05 | HIGH | open | Poisoned evaluation enables the wrong generation gate | 11, 13, 17 |
| XR-06 | HIGH | open | Pre-publication index verification contradicts the public opener | 11, 12, 18 |
| XR-07 | HIGH | open | Real assistant persistence has no enforced dependency on the inference-version bump | 09, 13, 14, 15 |
| XR-08 | MEDIUM | open | The shared paths module has conflicting semantics and parallel owners | 05, 11, 12 |
| XR-09 | MEDIUM | open | Committed benchmark IDs contradict the public-payload policy | 06, 07, 08 |
| XR-10 | MEDIUM | open | Index verification ownership is duplicated across knowledge and retrieval | 11, 12, 14 |
| XR-11 | MEDIUM | open | Confidence formatting differs between generation, UI and PDF | 10, 13, 15, 17 |
| XR-12 | MEDIUM | open | Held-out evaluation remaps GPU-busy and missing-feature exit codes | 05, 07, 08, 09, 16 |
| XR-13 | MEDIUM | open | Reproduction still uses the superseded corpus pin source and unresolved storage paths | 11, 18 |
| XR-14 | MEDIUM | open | Alias ambiguity exceptions contradict the canonical collision rule | 11, 12 |
| XR-15 | MEDIUM | open | Attention CLI adds a conflicting held-out test access path | 10, 16 |
| XR-16 | MEDIUM | open | Shared evidence_io contract is missing from consumer plans | 12, 13, 14 |
| XR-17 | MEDIUM | open | Roadmap dependencies omit cross-track prerequisites | 08, 10, 13, 14, 15, 16 |
| XR-18 | LOW | open | Roadmap deliverables are stale after plan ownership changes | 10, 17 |
| XR-19 | LOW | deferred | Historical context status still lists existing contexts as missing | 05, 11 |

Evidence, mechanisms, proposed resolutions and acceptance checks: [findings.json](findings.json). Per-phase NN-REVIEWS.md files contain the applicable normalized findings.

## Targeted phase coverage

| Phase | Applicable findings |
|---|---|
| 04 | No material conflict found in targeted scope |
| 05 | XR-01, XR-02, XR-03, XR-08, XR-12, XR-19 |
| 06 | XR-09 |
| 07 | XR-01, XR-02, XR-03, XR-09, XR-12 |
| 08 | XR-09, XR-12, XR-17 |
| 09 | XR-01, XR-02, XR-03, XR-07, XR-12 |
| 10 | XR-11, XR-15, XR-17, XR-18 |
| 11 | XR-04, XR-05, XR-06, XR-08, XR-10, XR-13, XR-14, XR-19 |
| 12 | XR-04, XR-06, XR-08, XR-10, XR-14, XR-16 |
| 13 | XR-05, XR-07, XR-11, XR-16, XR-17 |
| 14 | XR-04, XR-07, XR-10, XR-16, XR-17 |
| 15 | XR-07, XR-11, XR-17 |
| 16 | XR-01, XR-12, XR-15, XR-17 |
| 17 | XR-05, XR-11, XR-18 |
| 18 | XR-06, XR-13 |

## Planning handoff

1. Reconcile HIGH contracts in owning contexts and propagate signatures, gates and dependencies to consumers. Address the MEDIUM conflicts and LOW roadmap drift before generating affected execution plans.
2. Retain canonical decisions unless explicitly amended. XR-19 is known deferred metadata cleanup; STATE remains the inventory authority.
3. Feed per-phase reviews into `$gsd-plan-phase N --reviews`; generate actual PLAN.md artifacts before execution-plan review. Phase 4 remains the first execution phase.
4. Verify changes against each acceptance check, then rerun affected review scope. None of these findings is resolved by merely recording it.

Validation: source-input hashes, evidence references and local report links checked; GSD health has no errors and retains existing W019 for `.planning/OVERVIEW.vi.md`. No application tests were needed for review-only changes. See [artifact-validation.json](artifact-validation.json), [retry metadata](retry-metadata.json) and [input validation](retry-input-validation.json).

## Reconciliation (2026-09-29)

All 19 findings are **reconciled at the planning level**. The canonical decisions are
`.planning/research/SUMMARY.md` R-41..R-52. Owner and consumer contexts were updated by six
per-file-group agents, plus orchestrator edits to ROADMAP and SUMMARY. Each finding's acceptance
check now appears as named tests in the owning or consuming phase's exit checklist. It is proven
only when those plans execute.

| Findings | Decision | Main files |
|---|---|---|
| XR-01, 02, 03, 12 | R-41: Phase 5 owns the TestLock key `test_set_sha256`, the single `make_cv_split(SITE_CV_5X3)` call, `PATIENT_SENSITIVITY_CV_5X3`, `CVContext(TrainingContext)` and the shared exit codes (5 `gpu_busy`, 6 missing features) | 05, 07, 09, 16, 08 |
| XR-08 | R-42: one `runtime/paths.py` (05-04) with absolute-only `WSI_*` values; Phase 11 extends it; parity test | 05, 11, 12, 14 |
| XR-09 | R-43: committed JSON uses role labels only (`assert_committed_json_clean`); ids live in git-ignored registries | 06, 07, 08 |
| XR-11 | R-44: `format_confidence_percent` (07-03) with exact-binary half-up rounding and a shared fixture; TypeScript pre-rounds with `toFixed(3)` | 07, 10, 13, 15, 17 |
| XR-05 | R-45: `allow_fixture_evidence`, separate from `allow_fake_llm` and `allow_synthetic` | 13, 14, 17 |
| XR-04, 06, 10 | R-46: Phase 11 `verify_index` / `open_verified_index` plus a private `verify_staged_index`; Phase 12 `open_rag_index(settings, …)` delegates; Phase 14 builds `RetrievalSettings` | 11, 12, 14, 17, 18 |
| XR-07, 17 | R-47: the `pipeline_version` gate (`MIN_PERSISTABLE_PIPELINE_VERSION`) with router-terminal safety answers exempt; cross-track gates in ROADMAP | 09, 13, 14, 15, ROADMAP |
| XR-14 | R-48: no `ambiguous_ok` | 11, 12 |
| XR-15 | R-49: no held-out branch in the attention CLI | 10, 16 |
| XR-16 | R-50: `evidence_io` is the only evidence I/O | 12, 13, 14 |
| XR-13 | R-51: offline reproduction via `sources validate` / `sources verify` + the lock file | 11, 18 |
| XR-18, XR-19 | ROADMAP bullets updated; historical `_context_status.json` removed | ROADMAP |

Status: **reconciled, pending re-review** of the affected scope. The next step is to generate
executable plans with `/gsd-plan-phase <N> --reviews`, starting at Phase 4.
