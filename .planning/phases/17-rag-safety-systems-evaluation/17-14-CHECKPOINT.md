# Phase 17 plan 14: development retrieval tracer checkpoint

Status: **SUPERSEDED — plan completed after the user's approval and continuation**.
See `17-14-SUMMARY.md` for the completed campaign and verification. The text
below preserves the earlier partial checkpoint as historical evidence.

## Human decision (Task 1)

Verbatim reply:

> trained-and-pull — trained M1; download challenger

The approved route uses trained V4 M1 records and includes the challenger
download. The committed tuning grid remains nine combinations and B0 remains
off. Neither RAG pre-registration/config file changed.

## Verified working slice (Task 2, 2026-10-27)

- Prepared four current-pipeline development predictions through the app's
  prediction endpoint and real dispatcher/worker: two LUAD and two LUSC.
  The development-only guard ran before every request. Both feature caches
  were reused for every prediction; CUDA was explicitly required, with the
  canonical shared GPU lease. The API process stayed torch-free.
- One observed mispredicted development slide is available among those four
  records. These are in-sample M1 inputs, **not vision performance**.
- `init --kind ragdev`, retrieval preflight, trained `select-m1`, and
  `retrieve --split dev --systems R1,R2,R3` all exited 0.
- Every required preflight check passed. The real index was verified and
  fixture-free; the frozen gold/spans and installed model digest pins passed.
- R1, R2 and R3 each contain **40 development rows**: 36 Q&A items and four
  report requests from two report items. No B0 rows were generated.
- Config fingerprint suffix: `c7880c2e`; it matches the committed config.
  The protocol hash matches `protocol_prereg_sha256` in 17-13-SUMMARY.md.
- Both Task 2 verification assertions passed against the actual local run;
  no held-out campaign directory exists and no test command ran.

Private command output, local run pointer, result metadata and diagnostics
remain git-ignored under `experiments/runs/_phase17_wave8_checks/`. No question,
chunk text, clinical identifier, model output or absolute data path is copied
here. Retrieval has not been scored and makes no quality claim.

## Environment adjustments

The project interpreter target is absent; the existing temporary Python
3.12.14 environment reused installed dependencies without installing packages
or modifying the project venv. The sandbox stalled the Starlette TestClient
portal before startup; the identical helper succeeded with local execution
approval. An initial isolated jobs-store attempt was correctly refused by the
worker's canonical-path guard before torch/GPU work; the helper then used the
canonical jobs store and shared lock. All four real jobs completed there.

## Remaining work

After the tracer review, Task 3 will pull the approved challenger, pin its
digest and instruction template, test the spec, build and verify its separate
index **without activation**, retrieve nine tuning combinations plus the
challenger arm, and commit the IDs-only development pool. No challenger pull,
spec edit, challenger build, tuning or pool has run at this checkpoint.

Parent orchestration owns STATE.md and ROADMAP.md. Plan 17-14 remains incomplete.
