---
phase: 16-vision-held-out-evaluation
reviewed: 2026-10-22T04:30:00Z
depth: standard
files_reviewed: 28
files_reviewed_list:
  - experiments/evaluate_test.py
  - experiments/refit_model.py
  - experiments/run_ablation.py
  - experiments/tests/test_evaluate_test.py
  - experiments/tests/test_update_model_card.py
  - experiments/update_model_card.py
  - src/ai/tests/test_evaluation_wording.py
  - src/ai/tests/test_heldout_eval.py
  - src/ai/tests/test_model_card.py
  - src/ai/tests/test_test_lock.py
  - src/ai/wsi_ai/evaluation/cv_analysis.py
  - src/ai/wsi_ai/evaluation/heldout.py
  - src/ai/wsi_ai/evaluation/test_lock.py
  - src/ai/wsi_ai/models/model_card.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/services/screening_service.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_phase16_heldout_card.py
  - src/backend/tests/test_screening_api.py
  - src/frontend/src/features/screening/HeldOutBlock.tsx
  - src/frontend/src/features/screening/ModelCard.test.tsx
  - src/frontend/src/features/screening/heldOut.test.ts
  - src/frontend/src/features/screening/heldOut.ts
  - src/frontend/src/i18n/en.ts
  - src/frontend/src/i18n/i18n.test.tsx
  - src/frontend/src/i18n/vi.ts
  - src/frontend/src/services/api.test.ts
  - src/frontend/src/services/api.ts
findings:
  critical: 0
  warning: 2
  info: 6
  total: 8
status: issues_found
---

# Phase 16: Code Review Report (gap-closure round 16-30..16-39)

_The previous round's review is in git at a1fe3f0 (`git show a1fe3f0:.planning/phases/16-vision-held-out-evaluation/16-REVIEW.md`); its CR/WR findings were fixed in 16-REVIEW-FIX.md and its IN findings were folded into the gap plans reviewed here._

**Reviewed:** 2026-10-22T04:30:00Z
**Depth:** standard
**Files Reviewed:** 28
**Status:** issues_found

## Summary

Scope was the diff `3df5069..HEAD` of the 28 listed files: the card attention-block validator (16-30), the backend projection and typed `HeldOutRocAuc` (16-31), the UI attention lines and guard rule 5 (16-32), the spent-lock `--new-test-access --reason` preparation path with the default-off `allow_spent_lock` keyword (16-35), the STAGE_FLAGS-derived help and IN-02/03/04 (16-36) and `LOCK_TIMEOUT_S` plus the shared banner (16-37). The unit suites touching the changed Python (`test_model_card`, `test_heldout_eval`, `test_test_lock`, `test_evaluation_wording`, `test_update_model_card`) pass (no stage of `evaluate_test.py`, no `update_model_card.py` run, no `data/` access).

Safety invariants checked and holding:

- **One production acquire.** `lock.acquire(` occurs once in `experiments/evaluate_test.py` (line 3012, `_acquire_access`, reached only from `_unlock` and `_rerun`). Preflight, `seed-refits` and `freeze` read the lock through `check_lock_state`, `TestLock.access_count()` and `accesses()` only; the new `_refuse_accessed_subject` and `_check_prepared_reason` are read-only.
- **Spent-lock bypass is opt-in.** `allow_spent_lock` (refit_model.py, run_ablation.py) defaults to False and is passed only as `{"allow_spent_lock": True} if args.new_test_access` after `_check_prepared_reason` has demanded a recorded, matching preparation; the refit core still refuses when the count moves during the refit (`lock_changed`).
- **Prepared-run drift and duplicate subject.** The same frozen set can no longer become a second access from another run directory (freeze and run both refuse); the CR-02 restart of a run's own incomplete publish is kept through `first_run_id`.
- **IN-03 is behaviour-neutral on the real plan** (`attention.deletion.seed` and `metrics.bootstrap.seed` are both 1337 in `experiments/configs/heldout_eval.yaml`), so published deletion CIs do not change on a re-run.
- **No raw level token reaches the DOM.** The backend nulls tokens outside the allowlist and `attentionLines` only selects a catalogue key from them.
- A failed repeat of a preparation preflight never replaces a passing `preflight.json` (CR-01 protection in `_record_failure` holds for the new path).

Two warnings remain: the free-text `--reason` is privacy-scanned with a weaker profile than the one the published report applies, and the attention-head line can show an interpretive sentence next to a null number with its reason dropped. Six info items are drift and hardening notes.

## Warnings

### WR-01: `--new-test-access` reason is scanned with a weaker privacy profile than the report that publishes it

**File:** `experiments/evaluate_test.py:1601-1612` (`_scan_reason`), `:3262`; same class at `:3366` and `:3924`
**Issue:** `_scan_reason` calls `privacy.scan_public_payload({"reason": text})` with the default profile. The reason of every access after the first is published verbatim by `experiments/heldout_report.py:1149` ("the reason recorded for it: ...") and the rerun reasons by `:1161`, and the published copy is scanned with `scan_public_payload(..., forbid_internal_ids=True)` (`heldout_report.py:1367`). `INTERNAL_ID` (`slide_|inf_|job_|ext_|feat_` plus 16 hex) is reported only under that flag. Verified: `scan_public_payload({'reason': 'retrained after look at ext_0123456789abcdef run'})` returns `[]`, while the same text under `forbid_internal_ids=True` returns `INTERNAL_ID`. A reason with such an id therefore passes the pre-acquire gate, is written irreversibly into the lock file and `test_access.json` by `TestLock.acquire`, and then makes the report publish step fail with `sanitisation_failed` for a spent access that cannot be edited. The T-16-124 intent ("scanned before the acquire") is met only for the weaker profile. Separately, `--rerun --reason` (`:3366`) and the attention rerun reason (`:3924`) get only the length check before they are recorded; identifiers there are caught only by the post-publish `scan_run_dir`, after the manifest has been written.
**Fix:** Scan with the profile the publisher uses, and apply the same helper to the rerun reasons:
```python
def _scan_reason(text: str) -> None:
    findings = privacy.scan_public_payload({"reason": text}, forbid_internal_ids=True)
    ...
# in _check_reason's callers (rerun at 3366 and attention rerun at 3924): call _scan_reason(reason) right after _check_reason
```
Add a test with an `ext_<16 hex>` reason expecting exit 3 `sanitisation_failed` and an unchanged lock.

### WR-02: attention-head line renders a direction sentence next to a null number; the leaf's `reason` is dropped by the backend

**File:** `src/backend/app/services/screening_service.py:248-256` (`_attention_leaf`), `src/frontend/src/features/screening/HeldOutBlock.tsx:216-246`, `experiments/update_model_card.py:405-411`
**Issue:** `update_model_card._attention_summary` builds `attention_uv_median_rho` as `{value: None, ci95: None, reason: "the attention_uv stage was not run for <V>"}` when the stage is absent, and the card validator accepts it. `_attention_leaf` projects a mapping as `{value, ci95}` only, so the reason is lost, and `attentionLines` renders the line whenever the key is present. The user then reads "Model randomisation, attention head re-initialised ...: median rho = n/a. A rho near 0 means attention changes when the head is randomised ..." with no statement that the check did not run. The UI test `a null attention_uv rho renders n/a and keeps the direction sentence` pins this behaviour rather than questioning it. The same projection already drops `reason` for the three older leaves; the new line makes it visible because its null case is produced by design.
**Fix:** Either omit the `attention_uv_median_rho` key when its value is null (so `attentionLines` drops the line), or carry `reason` through the projection and render it in place of the direction sentence:
```python
def _attention_leaf(item):
    if isinstance(item, dict):
        leaf = {"value": _finite(item.get("value")), "ci95": _interval(item.get("ci95"))}
        reason = item.get("reason")
        if leaf["value"] is None and isinstance(reason, str):
            leaf["reason"] = _text(reason)
        return leaf
    return _finite(item)
```
(then extend `HeldOutAttentionNumber` in `api.ts` and show the reason when the value is null).

## Info

### IN-01: Docstrings still describe the pre-16-35 behaviour

**File:** `experiments/evaluate_test.py:1953` and `:56`
**Issue:** `_open_stage` says "the lock count must still be 0 ... the run stage passes allow_spent", but `seed-refits` and `freeze` now pass `allow_spent=args.new_test_access` too. The module docstring says "every later stage of that run needs the flag with the same reason and the same lock count"; `_check_prepared_reason` is called only at `seed-refits`, `freeze` and `run` (`_unlock`), not in `_rerun` or the attention stage (which cannot take `--new-test-access`).
**Fix:** Reword both: "the preparation stages pass `allow_spent` with a recorded `--new-test-access --reason`" and "every later stage that takes the flag (seed-refits, freeze, run)".

### IN-02: `LOCK_TIMEOUT_S` is applied to the test lock only

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:403` (not in the review list, noted for the 16-37 change)
**Issue:** `FileLock(...).acquire(timeout_s=30)` keeps the same literal that 16-37 named in `test_lock.py:41`. The two values are independent today and nothing ties them together.
**Fix:** Name a module constant in `run_manifest.py` (or import `LOCK_TIMEOUT_S` if the same timeout is intended).

### IN-03: `"attention_head"` is a bare literal in four places and the level map is a mutable module global

**File:** `src/ai/wsi_ai/models/model_card.py:63,980`, `src/ai/wsi_ai/evaluation/heldout.py:1030,1036`, `experiments/update_model_card.py:405,426`
**Issue:** The second level name is repeated as a literal while the flag level has `HELD_OUT_RANDOMISATION_FLAG_LEVEL`. `HELD_OUT_RANDOMISATION_LEVELS` is a plain `dict` that three modules import; one accidental mutation would change the validator, the projection allowlist (`frozenset(...)` is built at import) and the card writer differently.
**Fix:** Add `HELD_OUT_RANDOMISATION_UV_LEVEL = "attention_head"` next to the flag-level constant and expose the map as `types.MappingProxyType`.

### IN-04: `HeldOutRocAuc.ci95` does not constrain the interval length

**File:** `src/backend/app/schemas/analysis.py:80`
**Issue:** The docstring promises a two-number interval; the type is `list[float] | None`. The producer (`_held_out_public_fields`) only emits two elements or `None`, so this is a hardening gap, not a live bug.
**Fix:** `ci95: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None`.

### IN-05: The token allowlist is not per key

**File:** `src/backend/app/services/screening_service.py:149`, `:244-247`
**Issue:** `_HELD_OUT_LEVEL_TOKENS` is the union of level names and stage names, applied to all three token keys, so `randomisation_level: "attention_uv"` or `attention_uv_level: "instance_encoder"` projects unchanged. The UI is safe (it requires the exact pair), but the allowlist is looser than the card validator.
**Fix:** Allow exactly `{"encoder_and_head"}` for `randomisation_level`, `{"instance_encoder"}` for `randomisation_stage` and `{"attention_head"}` for `attention_uv_level`.

### IN-06: The prepared-count drift check is advisory, not atomic with the acquire

**File:** `experiments/evaluate_test.py:2012-2043` (`_check_prepared_reason`), `:3260`
**Issue:** The count is read, then `TestLock.acquire` takes the file lock separately. Two prepared run directories started concurrently can both pass the check; the lock itself stays correct (the second becomes access 3), but the run's recorded `prepared_access_index` would then be stale. The docstring reasons about sequential runs only.
**Fix:** State in the docstring that `prepared_access_index` is informational and the lock's `access_index` is authoritative, or compare the grant's `access_index` with `prepared_access_index` after the acquire and record a deviation on mismatch.

---

_Reviewed: 2026-10-22T04:30:00Z_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
