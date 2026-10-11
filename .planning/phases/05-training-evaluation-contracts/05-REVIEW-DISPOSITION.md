---
phase: 05
review: 05-REVIEW.md
titles: json
findings:
  - id: CR-01
    severity: critical
    disposition: fixed
    title: "`class_weighting: inverse_frequency` has no effect (batch size 1 cancels the weights)"
  - id: CR-02
    severity: critical
    disposition: fixed
    title: "`run_training` lets an `eval_sets` key silently replace the train or val set"
  - id: CR-03
    severity: critical
    disposition: fixed
    title: "Run manifest can leak absolute paths and user names through `argv`"
  - id: WR-01
    severity: warning
    disposition: skipped
    title: "Test lock honesty level is self-declared, so the first-access gate is bypassable and burns the slot"
  - id: WR-02
    severity: warning
    disposition: fixed
    title: "`run_training` does not check train, val and eval id disjointness"
  - id: WR-03
    severity: warning
    disposition: fixed
    title: "Name-validation regexes use `.match` with `$`, so a trailing newline is accepted"
  - id: WR-04
    severity: warning
    disposition: fixed
    title: "`classification_metrics` silently returns numbers for non-finite probabilities"
  - id: WR-05
    severity: warning
    disposition: fixed
    title: "`resolve_bags` only tolerates `FeatureCacheError`, but `open_feature_cache` raises other exceptions"
  - id: WR-06
    severity: warning
    disposition: fixed
    title: "`GpuLease.acquire` leaks the held lock if the sidecar write fails"
  - id: WR-07
    severity: warning
    disposition: skipped
    title: "Same-process re-entry of the GPU lease self-deadlocks"
  - id: WR-08
    severity: warning
    disposition: fixed
    title: "`update_run_manifest` can rewrite core provenance fields without validation or locking"
  - id: WR-09
    severity: warning
    disposition: fixed
    title: "Protocol validation can raise `TypeError`, and a real run may be stamped against a template protocol"
  - id: WR-10
    severity: warning
    disposition: fixed
    title: "`CheckpointContract.validate()` can raise on malformed JSON instead of returning errors"
  - id: WR-11
    severity: warning
    disposition: fixed
    title: "Calibration provenance is not constrained, so \"never fit on test\" is not enforced"
  - id: WR-12
    severity: warning
    disposition: fixed
    title: "`write_test_access_record` writes to an unvalidated directory"
  - id: WR-13
    severity: warning
    disposition: fixed
    title: "Labels CSV loading breaks quoted multi-line fields"
  - id: WR-14
    severity: warning
    disposition: fixed
    title: "Browser global setup leaks the Vite process and the temp data directory"
  - id: IN-01
    severity: info
    disposition: open
    title: "`LOCK_TIMEOUT_S` is defined but unused"
  - id: IN-02
    severity: info
    disposition: open
    title: "Every Ollama model is logged as \"not owned by this app\""
  - id: IN-03
    severity: info
    disposition: open
    title: "Module documentation claims stdlib-only but imports YAML transitively"
  - id: IN-04
    severity: info
    disposition: open
    title: "Minor input-hardening gaps"
open: 4
total: 21
recorded: 2026-10-11T16:34:42.139Z
---

# Phase 05: Code Review Disposition

| Finding | Severity | Disposition | Source |
|---------|----------|-------------|--------|
| CR-01 | critical | fixed | 05-REVIEW-FIX.md |
| CR-02 | critical | fixed | 05-REVIEW-FIX.md |
| CR-03 | critical | fixed | 05-REVIEW-FIX.md |
| WR-01 | warning | skipped | 05-REVIEW-FIX.md |
| WR-02 | warning | fixed | 05-REVIEW-FIX.md |
| WR-03 | warning | fixed | 05-REVIEW-FIX.md |
| WR-04 | warning | fixed | 05-REVIEW-FIX.md |
| WR-05 | warning | fixed | 05-REVIEW-FIX.md |
| WR-06 | warning | fixed | 05-REVIEW-FIX.md |
| WR-07 | warning | skipped | 05-REVIEW-FIX.md |
| WR-08 | warning | fixed | 05-REVIEW-FIX.md |
| WR-09 | warning | fixed | 05-REVIEW-FIX.md |
| WR-10 | warning | fixed | 05-REVIEW-FIX.md |
| WR-11 | warning | fixed | 05-REVIEW-FIX.md |
| WR-12 | warning | fixed | 05-REVIEW-FIX.md |
| WR-13 | warning | fixed | 05-REVIEW-FIX.md |
| WR-14 | warning | fixed | 05-REVIEW-FIX.md |
| IN-01 | info | open | - |
| IN-02 | info | open | - |
| IN-03 | info | open | - |
| IN-04 | info | open | - |

Dispositions: `open` (recorded, not yet triaged), `fixed`, `skipped`, `deferred`.
Set `deferred` by hand and put the reason in the Source cell; both are preserved. A `|` in the reason is kept as prose and escaped on the next run.
Re-running the gate keeps every row it can. A row the current review no longer reports is kept and its Source cell flagged, so a finding does not leave this record silently. ONE exception: when a finding id is REUSED by a different finding, the earlier decision cannot keep a row — the id is taken — and it is dropped. A RECORDED decision (anything but `open`) is named on the console when that happens; a row still at `open` is replaced silently, because `open` records no decision to lose.
