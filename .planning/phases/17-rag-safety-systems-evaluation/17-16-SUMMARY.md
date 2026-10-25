---
phase: 17-rag-safety-systems-evaluation
plan: 16
subsystem: evaluation
tags: [nli, mdeberta, stub-nli, offline-load, label-order, nli-cache, d-28, d-29]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-15 evaluator_specs (pinned mDeBERTa revision, file sha256, NLI_LABEL_ORDER) and evaluator_weights.verify_evaluator_dir; 17-08 EvalError and EXIT_BY_CODE (rag_config); 17-05 dynamic import guard"
provides:
  - "wsi_ai.evaluation.nli: LABELS, NliResult, NliScorer (runtime-checkable Protocol), StubNliScorer (identity stub: True), argmax_label (lowest-index ties), count_truncations, NliCache (append-only fsync'd JSONL), score_cached, pair_key, sha256_text"
  - "wsi_ai.evaluation.nli_mdeberta: MDebertaNliScorer (verified offline CPU load, batch 16, attention mask, only_first truncation at 512, truncation counting), NliLabelOrderError, check_label_order, BATCH_SIZE, MAX_LENGTH, CPU_THREADS"
  - "src/ai/tests/conftest.py: EVALUATOR_WEIGHTS_DIR, nli_model_available(), requires_nli_model skip marker"
  - "src/ai/tests/test_eval_nli_mdeberta.py: seven eval-env tests (four plan tests, one parametrized into four) ready for 17-17"
affects: [17-17, 17-23, 17-38, every Phase 17 plan that scores generation with NLI]

actuals:
  tokens: 9550
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "NLI cache keyed by (sha256 premise, sha256 hypothesis, canonical scorer identity): a stub judgment can never be served to the real scorer and a new revision re-scores"
    - "Runtime check before file verification before load: the cheap refusals fire first and nothing is read from unverified files"
    - "Eval-env-only code tested in the backend venv through fake torch/transformers modules in sys.modules, so load kwargs, ordering and refusals are proven before the real env exists"
    - "Skip marker short-circuits on find_spec(transformers, torch) so the backend venv never re-hashes the 557 MB weights at collection"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/nli.py
    - src/ai/wsi_ai/evaluation/nli_mdeberta.py
    - src/ai/tests/test_eval_nli_mdeberta.py
  modified:
    - src/ai/tests/conftest.py
    - src/ai/tests/test_eval_nli_judge.py

key-decisions:
  - "17-16 tracer gate ran the auto-mode branch by the user's earlier choice (approved, no more stops): tracer verify re-run after its commit passed before Task 2 started"
  - "nli_label_order_mismatch is not in rag_config.EXIT_BY_CODE (17-08), so EvalError refuses it as an unknown code; NliLabelOrderError(EvalError) in nli_mdeberta carries that error_code with exit 4 instead of editing the 17-08 table. 17-23 should catch NliLabelOrderError or EvalError and read error_code/exit_code"
  - "Order inside MDebertaNliScorer: runtime import check, then verify_evaluator_dir, then load (the plan lists the re-hash first but test_nli_runtime_missing_exit_4 builds the scorer on an empty directory and expects nli_runtime_missing, so the import check must come first)"
  - "Missing pinned files raise evaluator_missing (exit 4), mismatching files evaluator_digest_mismatch (exit 4); messages name file names only, never a directory path"
  - "Tokenizer loads with local_files_only and trust_remote_code=False; use_safetensors=True is passed to the model only (it is a weights option, not a tokenizer one)"
  - "Cache rows are matched on the full scorer identity, an addition to the plan's (premise, hypothesis) key, so stub rows cannot leak to real runs (T-17-16-04); StubNliScorer identity also carries a rule name"
  - "HF_HUB_OFFLINE=1 is forced process-wide before transformers is imported; TRANSFORMERS_OFFLINE is not set (local_files_only plus HF_HUB_OFFLINE already block fetches, and the plan names only the first)"

requirements-completed: [EVR-02]

coverage:
  - id: D1
    description: "NliScorer protocol, StubNliScorer (identity stub: True), argmax with deterministic lowest-index ties"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_stub_nli_protocol, #test_argmax_ties_resolve_to_lowest_label_index"
        status: pass
    human_judgment: false
  - id: D2
    description: "NliCache dedupes pairs by (sha256 premise, sha256 hypothesis) and scorer identity, survives reopen and a torn last line, never re-scores a cached pair; truncation counting helper"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_nli_cache_dedupes_pairs, #test_nli_truncation_counted"
        status: pass
    human_judgment: false
  - id: D3
    description: "MDebertaNliScorer refuses a missing runtime (exit 4, names sys.executable), missing or tampered files before any load, and a wrong id2label; loads offline with local_files_only, safetensors and no remote code on 8 CPU threads (proven with fake torch and transformers)"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_nli_runtime_missing_exit_4, #test_mdeberta_refuses_tampered_or_missing_files_before_load, #test_mdeberta_loads_offline_with_pinned_kwargs, #test_mdeberta_refuses_wrong_label_order, #test_mdeberta_accepts_string_keyed_label_order"
        status: pass
    human_judgment: false
  - id: D4
    description: "requires_nli_model marker is true only when transformers and torch import and the pinned files verify"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_requires_nli_model_needs_transformers"
        status: pass
    human_judgment: false
  - id: D5
    description: "Real-model behaviour: label order of the loaded checkpoint, socket-blocked offline load and scoring, EN and VI toy entailment and contradiction, padded batch equals single pair within 1e-4, truncation flag on a 3000-word premise"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_mdeberta.py (7 tests, SKIPPED here: no eval env and no weights until 17-17)"
        status: unknown
    human_judgment: true
    rationale: "These tests need transformers, torch and the 557 MB weights, installed only by 17-17; the scorer's score() path, the toy-pair expectations and the only_first behaviour on an over-long hypothesis were never executed in this plan"

duration: 6min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 16: NLI scoring layer Summary

**NLI protocol with a deterministic stub and an identity-keyed fsync'd pair cache, plus the pinned mDeBERTa scorer that checks its runtime, re-hashes the pinned files, loads offline from safetensors on 8 CPU threads and refuses a wrong label order, with eval-env tests that skip through a new `requires_nli_model` marker until 17-17.**

## Performance

- **Duration:** 6 min (first commit 2026-10-25T18:43:43Z, last code commit 18:46:07Z; the plan started at about 18:41Z)
- **Tasks:** 2 (one tracer, one TDD task with RED and GREEN commits)
- **Files:** 5 (3 created, 2 modified)

## Accomplishments

- **Tracer (Task 1).** `nli.py` is the seam every NLI consumer calls: `NliScorer` Protocol (`score(pairs) -> list[NliResult]`, `identity()`), `StubNliScorer` (word-overlap rule, identity `{"evaluator_id": "stub_nli", "stub": True, "rule": ...}`), `argmax_label` (exact ties go to the lowest label index), `count_truncations`, `NliCache` and `score_cached`. The cache is append-only JSONL, fsync'd once per batch, tolerant of a torn last line (damage anywhere else raises). `score_cached` de-duplicates inside a call, never calls the scorer when everything is cached, and keeps results aligned with the input.
- **Pinned scorer (Task 2).** `MDebertaNliScorer(model_dir)`: forces `HF_HUB_OFFLINE=1`, imports torch and transformers (else `nli_runtime_missing`, exit 4, message names `sys.executable`), re-hashes every pinned file through `verify_evaluator_dir` (mismatch gives `evaluator_digest_mismatch`, missing gives `evaluator_missing`, both exit 4), then `torch.set_num_threads(8)`, tokenizer with `local_files_only=True, trust_remote_code=False`, model with `local_files_only=True, use_safetensors=True, trust_remote_code=False`, `id2label` check, `.eval()` on CPU. `score` runs batches of 16 with padding and `attention_mask`, `truncation="only_first"`, `max_length=512`, flags truncated pairs (length measured on an untruncated tokenisation) and keeps a running `truncated_count`.
- **Marker.** `conftest.py` gains `EVALUATOR_WEIGHTS_DIR` (env override `WSI_TEST_EVALUATOR_WEIGHTS_DIR`), `nli_model_available()` and `requires_nli_model`, next to `requires_real_encoder`. Purely additive: no existing fixture or marker changed.
- **Tests.** Four tracer tests, nine backend-venv tests for the scorer and marker (three planned, six added: tampered or missing files before load, offline kwargs, label-order refusal x4, string-keyed `id2label`), and `test_eval_nli_mdeberta.py` with the four planned tests (the toy-pairs test is parametrized into four cases).

## Task Commits

1. **Task 1 (tracer): stub NLI, protocol, cache** - `616c7d4` (feat)
2. **Task 2: failing tests (RED)** - `1190d3f` (test)
3. **Task 2: scorer, marker (GREEN)** - `963e810` (feat)

No refactor commit was needed. **Plan metadata:** the docs commit of this SUMMARY alone (STATE, ROADMAP and REQUIREMENTS are written by the orchestrator).

## Tracer gate

Task 1 was `type="tracer"`. By the user's earlier choice ("approved, no more stops") the interactive checkpoint was skipped and the autonomous branch ran: after commit `616c7d4` the tracer `<verify>` (`pytest -q tests/test_eval_nli_judge.py` in `src/ai`, backend venv) was re-run and passed (exit 0, 26 passed at that point, all 17-15 tests plus the four new ones). Logged: "Tracer verified end-to-end - expanding". Task 2 then started.

## Verification

`cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_eval_nli_judge.py tests/test_eval_nli_mdeberta.py tests/test_eval_import_guard.py` (backend venv): 46 collected, **39 passed, 7 skipped, 0 failed** (junit: `tests="46" skipped="7"`).

- **Skip count of `test_eval_nli_mdeberta.py`: 7 of 7 skipped** (label order, socket-blocked load, four toy-pair cases, batch equals single). Reason, verbatim from the marker: "mDeBERTa NLI evaluator unavailable: needs transformers and torch (eval env experiments/.venv-eval, built in 17-17) and the verified pinned weights in data/models/evaluators (python -m wsi_ai.evaluation.evaluator_weights status)". 17-17 must run this file in the eval env and confirm 0 skipped.
- Import guard passes: `nli.py` is torch-free, and `nli_mdeberta` is also torch-free at import (checked: neither `torch` nor `transformers` in `sys.modules`); the guard exempts it by name.
- `ruff check` on `nli.py`, `nli_mdeberta.py`, `test_eval_nli_judge.py`, `test_eval_nli_mdeberta.py`: clean. `conftest.py` reports 6 pre-existing findings (I001 x2, RUF100 x2, BLE001 x2); the same 6 exist at HEAD before this plan and none are in the new block.
- No file deletions in the three commits.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/nli.py` - protocol, stub, argmax, truncation count, cache, `score_cached`
- `src/ai/wsi_ai/evaluation/nli_mdeberta.py` - the pinned scorer (only evaluation module importing torch/transformers, function-local)
- `src/ai/tests/conftest.py` - `EVALUATOR_WEIGHTS_DIR`, `nli_model_available`, `requires_nli_model` (additive)
- `src/ai/tests/test_eval_nli_judge.py` - 13 tests appended after the 17-15 tests
- `src/ai/tests/test_eval_nli_mdeberta.py` - eval-env tests behind `requires_nli_model`

## Decisions Made

See `key-decisions` in the frontmatter. In short: the tracer ran in the autonomous branch; the unknown `nli_label_order_mismatch` code is carried by a local `EvalError` subclass instead of editing the 17-08 table; the runtime check precedes the file re-hash; the cache key includes the scorer identity.

## Deviations from Plan

**1. [Rule 3 - Blocking] `nli_label_order_mismatch` is not a registered `EvalError` code**
- **Found during:** Task 2 (designing the label-order refusal)
- **Issue:** The plan says the scorer refuses with `nli_label_order_mismatch`, but `rag_config.EXIT_BY_CODE` (17-08) has no such code, and `EvalError.__init__` raises `ValueError` on an unknown code. `EvalError("nli_label_order_mismatch", ...)` would therefore crash instead of refuse.
- **Fix:** `NliLabelOrderError(EvalError)` in `nli_mdeberta.py` builds the error through the table and then sets `error_code = "nli_label_order_mismatch"` and `exit_code = 4` (same class as a wrong evaluator). `to_json()` emits the new code. The 17-08 table and its exact-table test were left alone.
- **Files modified:** `src/ai/wsi_ai/evaluation/nli_mdeberta.py`
- **Verification:** `test_mdeberta_refuses_wrong_label_order` (4 cases) asserts `isinstance(..., EvalError)`, the code, exit 4 and the JSON line.
- **Committed in:** `963e810`

**2. [Rule 1 - Ordering fix] Runtime check before file re-hash**
- **Found during:** Task 2
- **Issue:** The must_haves list the re-hash first, but `test_nli_runtime_missing_exit_4` constructs the scorer on an empty directory and expects `nli_runtime_missing`; with the re-hash first it would get `evaluator_missing`.
- **Fix:** import check, then `verify_evaluator_dir`, then load. Files are still verified before anything is read by the loader.
- **Committed in:** `963e810`

**3. [Rule 2 - Missing critical] Cache lookups match the scorer identity**
- **Found during:** Task 1
- **Issue:** A cache keyed only by `(sha256 premise, sha256 hypothesis)` would serve a stub judgment to the real scorer, the exact spoofing threat T-17-16-04.
- **Fix:** the index key is `(premise sha, hypothesis sha, canonical identity JSON)`; `test_stub_nli_protocol` proves a stub row does not satisfy another identity.
- **Committed in:** `616c7d4`

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 ordering bug, 1 missing critical). **Impact on plan:** all necessary for correctness or security; no scope creep, no file outside the plan's list was touched.

## Issues Encountered

None blocking. The scorer's `score()` path (tokenise, pad, attention mask, softmax) could not be executed here (no transformers, torch or weights, by design), so it was written against the documented transformers API and is covered only by the skipped eval-env tests.

## Known Stubs

`StubNliScorer` is an intentional test double, not an unwired stub: its identity carries `stub: True` so the report refuses it outside dry runs (17-38, D-50). No other stubs.

## Threat Flags

None. The only trust boundary (local third-party files to the loader) is the one in the plan's threat model; each `mitigate` is implemented: re-hash before load and `evaluator_digest_mismatch` (T-17-16-01), `trust_remote_code=False`, `local_files_only=True`, `HF_HUB_OFFLINE=1` plus the socket-blocked eval-env test (T-17-16-02), `id2label` assertion (T-17-16-03), `stub: True` identity (T-17-16-04). T-17-16-02's socket test is among the skipped tests.

## User Setup Required

None. (The eval env and the weights install are 17-17's user actions.)

## Next Phase Readiness

- 17-17 builds `experiments/.venv-eval`, installs the weights, and must run `tests/test_eval_nli_mdeberta.py` there with 0 skipped. Items not observed yet: the EN/VI toy-pair expectations on the real model (generic sentences chosen to be unambiguous, but unverified), the `only_first` behaviour if a hypothesis alone exceeds 512 tokens (units and nuggets are short, so unlikely), and the real model's `id2label` key type (handled both as int and string).
- 17-23 should construct `MDebertaNliScorer` only in the eval interpreter, map `EvalError` (including `NliLabelOrderError`) to its `error_code` and `exit_code`, and pass a `NliCache` at `judgments/nli/cache.jsonl` to `score_cached`.
- The 17-38 report must read `identity()["stub"]` from cache rows and judgment files to refuse stub numbers.

## Self-Check: PASSED

- Files exist: `nli.py`, `nli_mdeberta.py`, `test_eval_nli_mdeberta.py` (created); `conftest.py`, `test_eval_nli_judge.py` (modified).
- Commits `616c7d4`, `1190d3f`, `963e810` exist in `git log`.
- Plan verification: 39 passed, 7 skipped (all in `test_eval_nli_mdeberta.py`), 0 failed; ruff clean on the four owned files; the artifact greps `class StubNliScorer`, `local_files_only=True` (docstring) and `verify_evaluator_dir(` match.
- TDD gate: `test(17-16)` commit `1190d3f` precedes `feat(17-16)` commit `963e810`; RED failed on `ModuleNotFoundError` and the missing conftest names before GREEN.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
