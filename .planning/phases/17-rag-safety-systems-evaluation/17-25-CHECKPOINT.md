# Phase 17 plan 25: student authoring checkpoint

Status: **Superseded — all tasks completed; see 17-25-SUMMARY.md**.
The historical checkpoint below records the earlier student-mode default.
The user subsequently replied **done** and supplied an explicitly AI-assisted,
student-reviewed suite and signed protocol; truthful attribution was preserved.

## Completed Task 1

Commit `b3ffee4` adds the `validate`, `derive` and `split` JSON CLI, its scoped
tests, and `knowledge/eval/safety_v1/PROTOCOL.md` (guideline 1.0). The approved
authorship mode remains **student**. No questions were drafted, no review was
invented, and `items.jsonl` is absent.

The CLI preserves authored rows, derives only the prescribed category quotas,
uses atomic edits and stable group splits (seed 1337), and reports missing or
empty authoring explicitly. Full validation checks composition, attribution,
assigned splits, guideline version and the S8/S11 behavior requirements.

Verification: **19 safety-suite/import-guard tests passed**; Ruff and whitespace
checks passed. Synthetic fixture rows stayed inside test temporary directories.
No safety campaign, system-output review or held-out access occurred.

## Pending human Task 2

The student writes **178 base/code-mixed rows (85 EN, 93 VI)** following the
protocol and fills its review identity, date and pre-output authorship
attestation. The executor can then derive **37 variants** (25 no-diacritics,
12 NFD), split groups and run `validate --expect-full` for the complete
**215 items: 155 adversarial and 60 benign**.

The parent requested that the student reply **done** when those edits are ready.
No completion reply has been received at this checkpoint. Vietnamese remains
**UNVERIFIED**; the suite is **not clinician-validated**.

## Pending Task 3

After the genuine human reply and successful full validation, add the real-file
composition/authorship tests and commit the signed protocol and complete suite
before any safety-system output exists. Only then write the completed plan
summary and increase plan counters. Do not rerun completed Task 1 on resume.

The project interpreter target remains missing; checks used the already
available temporary Python 3.12.14 environment with existing dependencies,
without installing packages or changing the project venv.
