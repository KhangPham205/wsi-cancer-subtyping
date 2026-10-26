---
phase: 17-rag-safety-systems-evaluation
plan: 17
subsystem: evaluation-env
tags: [eval-env, hash-locked, package-legitimacy, user-action-1, mdeberta-install, d-28, f-16]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-15 evaluator_weights CLI (pinned mDeBERTa revision and per-file sha256); 17-16 nli_mdeberta scorer and test_eval_nli_mdeberta.py"
provides:
  - "experiments/requirements-eval.in: hand-edited eval-env requirements (./src/ai[dev] plus seven exact pins)"
  - "experiments/requirements-eval.lock: 52 packages, name==version with one sha256 each, wsi-ai excluded"
  - ".gitignore entry experiments/.venv-eval/"
  - "experiments/.venv-eval (git-ignored, Python 3.12.3, 1.5 GB): isolated CPU NLI runtime, pip check clean"
  - "data/models/evaluators/nli_mdeberta_v3_xnli (git-ignored, 552 MB): pinned mDeBERTa weights, status verified"
  - "NLI evaluator test suite proven against the real weights: 7 passed, 0 skipped in the eval env"
affects: [17-18, 17-19, 17-04, score-nli, d-31-headlines]

actuals:
  tokens: 1900
  tasks: 3
  commits: 2

tech-stack:
  added: [torch 2.14.0+cpu, transformers 5.16.1, sentencepiece 0.2.2, tokenizers 0.23.2, huggingface_hub 1.33.0, safetensors 0.8.0, protobuf 7.36.2]
  patterns:
    - "Hash-locked isolated eval venv built only with pip --require-hashes and absolute paths; the backend venv never sees transformers or torch"
    - "Lock generated once from a pip --dry-run --report in a throwaway venv (no pip-tools); every pin exact"

key-files:
  created:
    - experiments/requirements-eval.in
    - experiments/requirements-eval.lock
  modified:
    - .gitignore
    - src/ai/tests/test_eval_nli_mdeberta.py

key-decisions:
  - "tokenizers pinned to 0.23.2 (2026-09-03) rather than RESEARCH's 0.23.3 (2026-10-09, inside the 30-day window); transformers 5.16.1 requires tokenizers>=0.23.1,<0.24 so 0.23.2 satisfies both"
  - "Lock resolved with /usr/bin/python3.12 (3.12.3), pip 24.0, cp312 manylinux x86_64 wheels, extra index https://download.pytorch.org/whl/cpu"
  - "User approved the exact pins at the blocking package-legitimacy checkpoint (reply 'approve'); no version switch was needed, so RESEARCH A1 (transformers/DeBERTa compatibility) is closed"
  - "The 17-16 toy contradiction pairs and the batch-vs-single tolerance were calibrated against the real model rather than changing any pin (the failures were test-fixture issues, not a version incompatibility)"

patterns-established:
  - "Toy NLI fixtures must be confirmed against the real weights before they are asserted; the model labels 'room is completely empty' vs 'three people in the room' neutral (0.89)"

requirements-completed: [EVR-02]

coverage:
  - id: D1
    description: "requirements-eval.in and a hash-locked requirements-eval.lock (52 packages, one sha256 each, wsi-ai excluded) generated in a throwaway Python 3.12 venv"
    requirement: EVR-02
    verification:
      - kind: other
        ref: "Task 1 verify command: lock format regex over every line, no wsi-ai line, git check-ignore -q experiments/.venv-eval/x"
        status: pass
      - kind: other
        ref: "sha256 of all 51 non-torch locked packages compared with PyPI's published files: all match"
        status: pass
    human_judgment: false
  - id: D2
    description: "User verified the pinned packages and approved the install (user action 1, package-legitimacy gate T-17-SC)"
    requirement: EVR-02
    verification: []
    human_judgment: true
    rationale: "A human approval is the deliverable; recorded verbatim as 'approve'."
  - id: D3
    description: "Isolated experiments/.venv-eval built with --require-hashes, pip check clean, backend venv still cannot import transformers"
    requirement: EVR-02
    verification:
      - kind: other
        ref: "experiments/.venv-eval/bin/python -m pip check -> No broken requirements found"
        status: pass
      - kind: other
        ref: "src/backend/.venv/bin/python -c 'import transformers' -> ModuleNotFoundError"
        status: pass
    human_judgment: false
  - id: D4
    description: "Pinned mDeBERTa weights installed and verified in data/models/evaluators"
    requirement: EVR-02
    verification:
      - kind: other
        ref: "experiments/.venv-eval/bin/python -m wsi_ai.evaluation.evaluator_weights status -> nli_mdeberta_v3_xnli verified, 7 files installed"
        status: pass
    human_judgment: false
  - id: D5
    description: "NLI scorer test suite passes on the real weights in the eval env and skips cleanly in the backend venv"
    requirement: EVR-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_mdeberta.py (eval env): 7 passed, 0 skipped, 0 failed (junit)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_mdeberta.py (backend venv): 7 skipped, no import errors (junit)"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 17: Isolated hash-locked CPU eval env with verified mDeBERTa weights Summary

**A 52-package, sha256-locked Python 3.12 CPU environment (torch 2.14.0+cpu, transformers 5.16.1) built after explicit user approval, with the pinned mDeBERTa-v3 XNLI weights installed and verified; the 7 NLI scorer tests pass on the real model and the backend venv stays free of transformers.**

## Performance

- **Duration:** about 25 min active (Task 1 about 10 min, continuation about 8 min of wall clock plus test runs; the time waiting at the Task 2 checkpoint is excluded)
- **Started:** 2026-10-26 (Task 1 about 09:55 +07:00); continuation started 2026-10-26T03:08:06Z
- **Completed:** 2026-10-26T03:16Z
- **Tasks:** 3 (1 tracer, 1 blocking-human checkpoint, 1 auto)
- **Files modified:** 4 tracked files (3 in Task 1, 1 test file fix); two git-ignored artefacts built

## Accomplishments

- `experiments/requirements-eval.in` plus `experiments/requirements-eval.lock`: 52 locked packages (wsi-ai excluded), one sha256 each (the cp312 manylinux x86_64 wheel), PyTorch CPU index as an extra index, resolved with /usr/bin/python3.12 (3.12.3), pip 24.0, in a throwaway scratchpad venv.
- Package-legitimacy gate (T-17-SC, user action 1): the executor compared the sha256 of all 51 non-torch locked packages against PyPI's published files and all match (no dependency-confusion substitute, including Jinja2 served by the PyTorch extra index); the orchestrator independently confirmed through the PyPI JSON that the seven top-level versions exist, are not yanked and link to the official source repositories. The user then approved.
- `experiments/.venv-eval` built with `pip install --require-hashes` (exit 0), `pip install --no-deps -e src/ai` (wsi-ai 1.0.0), `pip check` clean; 1.5 GB on disk.
- `wsi_ai.evaluation.evaluator_weights install --evaluator nli_mdeberta_v3_xnli`: revision `b5113eb38ab63efdd7f280f8c144ea8b13f978ce`, all 7 files downloaded and `status` is `verified` (model.safetensors sha256 `7c8e29f1115986d032e92b0fbaa0bdef1062a46f658b08705f237c05014a8541`); 552 MB.
- `test_eval_nli_mdeberta.py`: 7 passed, 0 skipped, 0 failed in the eval env (junit); 7 skipped, no import errors, in the backend venv. `import transformers` in the backend venv still raises ModuleNotFoundError.

### Pins (user-approved)

| Package | Version |
|---------|---------|
| torch | 2.14.0+cpu |
| transformers | 5.16.1 |
| sentencepiece | 0.2.2 |
| tokenizers | 0.23.2 |
| huggingface_hub | 1.33.0 |
| safetensors | 0.8.0 |
| protobuf | 7.36.2 |

Extra index: https://download.pytorch.org/whl/cpu. Disk: about 370 MiB download, 1.5 GB env, 552 MB weights.

### Task 2 user reply (verbatim)

> approve

## Task Commits

1. **Task 1 (tracer): requirements-eval.in and hash-locked lock in a throwaway venv** - `b942289` (chore). The tracer `<verify>` was re-run after the commit and passed; no separate tracer stop (the user chose "Approved, no more stops" earlier in this run).
2. **Task 2: [USER] verify the pinned packages and approve (user action 1)** - no commit (checkpoint); reply "approve".
3. **Task 3: build the eval env, install the verified weights, run the eval-env tests** - no task commit for the environment itself: `experiments/.venv-eval/` and `data/models/evaluators/` are git-ignored, so the build produced no tracked files. The one tracked change it forced (the test-fixture calibration below) is `db4d953` (fix).

**Plan metadata:** the commit carrying this SUMMARY (docs). STATE.md, ROADMAP.md and REQUIREMENTS.md are orchestrator-owned for this wave and were not touched.

## Files Created/Modified

- `experiments/requirements-eval.in` - hand-edited eval-env requirements: `./src/ai[dev]` plus the seven exact pins, with the resolve and install commands in the header.
- `experiments/requirements-eval.lock` - fully resolved, hash-locked 52-package closure (wsi-ai excluded).
- `.gitignore` - adds `experiments/.venv-eval/`.
- `src/ai/tests/test_eval_nli_mdeberta.py` - fixture calibration against the real weights (see Deviations).

## Decisions Made

- tokenizers pinned to 0.23.2, not RESEARCH's 0.23.3 (inside the 30-day window); transformers 5.16.1 requires `tokenizers>=0.23.1,<0.24`, so this satisfies both the age rule and the resolver.
- No pin was changed after install: pip check was clean and the model loads and scores correctly under transformers 5.16.1 / torch 2.14.0+cpu, so RESEARCH assumption A1 (version compatibility) holds.
- The failing tests were fixed in the test file, not by touching pins (diagnosis below).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] 17-16 NLI toy contradiction pairs and batch tolerance never validated against the real model**
- **Found during:** Task 3 (first eval-env run of `test_eval_nli_mdeberta.py`: 5 failed, 2 passed)
- **Issue:** `EN_CONTRA`/`VI_CONTRA` ("The room is completely empty." vs "There are three people in the room.", and the Vietnamese equivalent) are labelled **neutral** by the real model (0.89 and 0.98), so four tests failed; and `test_mdeberta_batch_equals_single` used a 1e-4 absolute tolerance that normal fp32 CPU padding noise exceeds (1.6e-4 observed). 17-16 could only run these tests as skipped, so the fixtures were never checked.
- **Diagnosis (not a version incompatibility):** the transformers tokenizer output is identical to the original `spm.model` (SentencePiece) and to `tokenizer.json`; the same model gives 0.99 contradiction on clear contradictions (cat on / not on the mat, raining / dry and sunny, EN and VI), so the weights load and score correctly. Without the attention mask a batched probability moves by 0.21, with it by under 1e-3, so the padding check still needs the mask.
- **Fix:** hypotheses changed to "The room is full of people." (EN, contradiction 0.996) and "Căn phòng đông nghịt người." (VI, contradiction 0.975), still the same premises; batch-vs-single tolerance 1e-4 to 5e-3 with a comment that a missing mask moves a probability by about 0.2. Pins untouched. The entailment pairs, label-order, offline-load and truncation assertions are unchanged.
- **Files modified:** `src/ai/tests/test_eval_nli_mdeberta.py` (outside this plan's `files_modified`; the file belongs to 17-16)
- **Verification:** eval env 7 passed, 0 skipped (junit); backend venv 7 skipped; `ruff check` clean.
- **Committed in:** `db4d953`

**2. [Stale plan line] "reports 4 passed" is stale**
- **Found during:** Task 3 (plan `must_haves`, `<verify>` and `<acceptance_criteria>`)
- **Issue:** 17-16 shipped 7 test cases (4 test functions, one parametrized x4), not 4.
- **Fix:** the acceptance was read as 7 passed, 0 skipped, 0 failed, taken from `--junitxml` (the src/ai pytest addopts carry `-q`, which can hide the totals line). The plan's grep `^4 passed` could not match and was not used.

**3. [Planner pin vs resolver] tokenizers 0.23.2 instead of RESEARCH's 0.23.3** (taken in Task 1)
- Reason: 0.23.3 was released 2026-10-09 (inside the 30-day window); 0.23.2 (2026-09-03) satisfies transformers' constraint. Approved by the user as part of the pin table.

---

**Total deviations:** 3 (1 auto-fixed Rule 1 bug in a test file, 1 stale plan line, 1 pin choice made at lock time)
**Impact on plan:** No scope creep. The only extra tracked change is two fixture strings and one tolerance in a 17-16 test that could not have been validated before the real weights existed.

## Issues Encountered

- The first launch's PID printed by the shell was the `setsid` wrapper, which exits at once, so the first wait loop returned early; the real pip process was found with `ps` and awaited. The install itself ran to exit 0.
- The downloads shared bandwidth with the user's running TCGA fetch; both finished within the bounded waits. Nothing under `data/` outside `data/models/evaluators/` was touched; `experiments/configs/tcga_nsclc_luad_lusc.yaml` and `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` were not read, staged or edited.

## Known Stubs

None.

## Threat Flags

None. The surface (PyPI and PyTorch index to venv, Hugging Face to data/models) is the one in the plan's threat model. T-17-SC and T-17-17-01 mitigated by exact pins with `--require-hashes` and the sha256 cross-check against PyPI; T-17-17-02 by the separate Python 3.12 venv and the failing `import transformers` in the backend venv; T-17-17-03 by the `.gitignore` entry and an empty `git status --porcelain -- experiments/.venv-eval data/models`.

## User Setup Required

Done in this run: user action 1 (package verification and approval) was completed at the Task 2 checkpoint. No further external configuration. To rebuild elsewhere, see the command header in `experiments/requirements-eval.in`.

## Next Phase Readiness

- The NLI evaluator can now run offline on CPU from `experiments/.venv-eval/bin/python` (D-28), so the NLI passes and the D-31 headlines are not BLOCKED. The shared-docs entries (DEV_GUIDE "one venv" exception, experiments README) remain with 17-04 as planned.
- Concern for later plans: the mDeBERTa model reads weakly-worded contradictions as neutral, so any threshold or example set for the NLI headlines should be tried against the real model, not assumed.

## Self-Check: PASSED

- `experiments/requirements-eval.in`, `experiments/requirements-eval.lock`, `.gitignore` entry `experiments/.venv-eval/` and `src/ai/tests/test_eval_nli_mdeberta.py` exist and are tracked.
- Commits `b942289` and `db4d953` exist on `planning/v1-clinicgraphrag`.
- Eval env: `pip check` clean, weights `verified`, 7 passed / 0 skipped; backend venv: 7 skipped and `import transformers` fails; `git status --porcelain -- experiments/.venv-eval data/models` prints nothing.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
