---
phase: 10-explainability-screening-output-ui
reviewed: 2026-10-20T00:00:00Z
depth: standard
files_reviewed: 19
files_reviewed_list:
  - experiments/attention_checks.py
  - experiments/benchmarks/heatmap_overhead.py
  - experiments/tests/test_attention_checks_cli.py
  - src/backend/app/api/routes/explainability.py
  - src/backend/app/services/explainability_service.py
  - src/backend/app/services/slide_manager.py
  - src/backend/tests/test_explainability_api.py
  - src/backend/tests/test_explainability_tile_isolation.py
  - src/backend/tests/test_slide_manager.py
  - src/frontend/src/App.slideSwitch.test.tsx
  - src/frontend/src/App.test.tsx
  - src/frontend/src/App.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/features/screening/OverviewThumbs.test.tsx
  - src/frontend/src/features/screening/OverviewThumbs.tsx
  - src/frontend/src/features/screening/fixtures.ts
  - src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx
  - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
findings:
  critical: 0
  warning: 3
  info: 6
  total: 9
status: issues_found
---

# Phase 10: Code Review Report (delta review of the gap closure)

**Reviewed:** 2026-10-20
**Depth:** standard
**Files Reviewed:** 19
**Status:** issues_found

**This is a delta review of the Phase 10 gap-closure changes (plans 10-33..10-39, `git diff 661fa3d..HEAD`).** It replaces the earlier full-phase review (120 files, status issues_found) on disk. That earlier review remains in git at `b1e37ef` (`git show b1e37ef:.planning/phases/10-explainability-screening-output-ui/10-REVIEW.md`).

## Summary

The gap closure is sound. I found no BLOCKER. The reader-handle pool has no deadlock, no use-after-close and no double-close on the paths I traced. The retire-on-version-change logic closes a handle only when `in_use == 0`. The cache re-check under the reader lock is correct, so concurrent cold requests read the slide once. `snap_overview_size`, the post-snap ETag params, and the summary 304 ordering behave as documented. The frontend slide-consistency chain (`statusForSlide` plus the App payload-slide check) works for every status payload. The attention-check CLI guard is correct for the accepted and refused cases that are tested.

Three WARNINGs remain:
- The overhead benchmark's traffic generator no longer produces cold overview reads, because of the bucket snap. This undercuts the evidence for success criterion 2.
- The documented "known residual" (a stale `load_error` of slide A) is still reachable and is easy to close.
- The CLI runs the mixed-provenance guard after the fold-compatibility check, and its regression test does not pin the rule it names.

## Prior findings

| ID | Status | Note |
|----|--------|------|
| CR-FE-01 | Resolved, one residual | `statusForSlide` gates every derived value and the report. App also requires `status.slide_id === selectedId`. Residual: a stale `loadError` is still reported for one commit (WR-02). |
| CR-FE-02 | Resolved | The off-canvas filter runs on the snapped box. Strict inequalities and NaN (comparisons are false, so the box is dropped) are handled. Tests cover edges, 1 px overlap, DPR 2 and ghost chips. Minor stroke-sliver trade-off (IN-02). |
| CR-AI-01 | Resolved | The mixed-provenance exit-2 guard closes the bypass. See WR-03 for ordering and test precision. |
| WR-BE-01 | Resolved for a cold cache | `load_validated` runs before the summary ETag compare. Validation is cached in process (IN-01). |
| WR-BE-04 | Resolved | Four buckets, post-snap ETag params, cache re-check under the reader lock. Tests cover buckets, the HTTP 422 boundary, a single read, and tile non-blocking. A side effect on the benchmark: WR-01. |
| WR-FS-01 | Resolved | No heatmap URL without a non-empty `heatmap_caption`. The unavailable box uses `screening.texts_unavailable`. Tests cover a missing key, null texts and an empty string. Whitespace-only text is still accepted (IN-04). |
| WR-AI-08 | Resolved | `test_cli_refuses_patient_with_a_test_slide` exercises the patient-level rule: the probed slides are train or val, and the patient has a test slide. |
| WR-AI-09 | Resolved | The run id is pinned. The assertions are unconditional (exit code, `run_exists`, bytes unchanged, one run directory). |
| WR-BE-05 | Docs only, outside this file list | A spot check of `AGENTS.md` shows consistent suite counts. Not reviewed further. |
| WR-BE-06 | Docs resolved, code unchanged | `docs/ARCHITECTURE.md` no longer claims an unknown layer gives 422. `validate_layer` still has the unreachable `Unknown layer.` branch with no comment (IN-05). |

## Warnings

### WR-01: Benchmark traffic no longer produces cold overview reads after the bucket snap

**File:** `experiments/benchmarks/heatmap_overhead.py:94-95, 445-451, 495-500`
**Issue:** `OVERVIEW_SIZES = tuple(range(2048, 255, -64))` is still commented "each size is one new thumbnail read". The route now snaps `max_size` to four buckets (256, 512, 1024, 2048). After at most four cycles, both `overview.jpg` calls in every cycle are answered from the rendered cache. They no longer hit the reader handle and no longer read the slide.

The updated docstring says the overview and patch reads "keep going through the explainability reader handle instead of being answered from the render cache". That is false for overview reads.

Only the 12 uncached patch reads per cycle still reach the slide. The thumbnail read is the heaviest slide read (a whole pyramid level) and is the exact case D-54 and success criterion 2 care about. A tile-latency-under-traffic number from this script therefore under-represents overview load. Any re-measurement on the new code is optimistic.
**Fix:** Make each overview request cold, or measure the realistic cold case once per cycle. One option is to purge the render and thumbnail caches between cycles (`client.app.state` caches). Another is to alternate `variant`, `layer` and `norm` combinations so the thumbnail key changes. The thumbnail key is `(slide_id, slide_version, bucket)`, so only the slide version (touch mtime) or a cache purge forces a cold read.

Then correct the constant comment and the `TrafficWorker` docstring. For example, "overview reads are cold only on the first request per bucket; the traffic purges the caches each cycle" (if you add the purge). Otherwise state that only patch reads stay cold.

### WR-02: The documented residual is easy to close: a slide A `loadError` is reported under slide B

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:82-91, 178-194`
**Issue:** In the commit where `slideId` changes A to B:
- `statusForSlide` correctly becomes `null`.
- `loadError` still holds A's message, because the reset effect runs after render.
- The report effect then reports `{slideId: B, status: null, loadError: <A's message>}`.

`App.tsx` accepts it, because `status === null` passes the new slide check. The error text is also rendered in `analysis-load-error` for that commit.

The signature dedupe makes the next commit (loadError reset to null) report again, so it self-heals in one render. But this is the same class of cross-slide leak that CR-FE-01 fixed, and it can drive a Screening state for the wrong slide for one paint.
**Fix:** Tag the error with its slide and derive a slide-consistent view, the same as for `status`:
```tsx
const [loadError, setLoadError] = useState<{ slideId: string; message: string } | null>(null);
const loadErrorForSlide = loadError !== null && loadError.slideId === slideId ? loadError.message : null;
// .catch: setLoadError({ slideId, message: ... }); success: setLoadError(null)
```
Use `loadErrorForSlide` in the render, in the report, and in the effect deps. Add a test using the existing A to B pattern: A's fetch rejects, switch to B, and assert every report has `loadError === null` for `slideId === "slide_b"`.

### WR-03: The mixed-provenance guard runs after the fold-compatibility check, and the CR-AI-01 regression test does not pin the label rule

**File:** `experiments/attention_checks.py:350-361`, `experiments/tests/test_attention_checks_cli.py:314-327`
**Issue:**
1. Order. The fold-mismatch check (`EXIT_INTEGRITY`, 4) runs before `len(provenances) > 1` (`EXIT_CONFIG`, 2). A real mixed run (a synthetic main model with trained folds) will often differ in encoders or label mapping. It then exits 4 `fold_mismatch`, not the documented exit 2. The new tests pass only because both synthetic worlds share encoders and labels.
2. Redundancy. After the mixed guard, `len(provenances) == 1`. `provenances != {PROVENANCE_SYNTHETIC}` is therefore equivalent to the old `contract.provenance != PROVENANCE_SYNTHETIC`. The real CR-AI-01 fix is the mixed guard. The rewritten label condition and its comment ("every model counts") suggest more than the code does.
3. Test precision. `test_cli_refuses_trained_fold_with_synthetic_main_without_labels` is described as the CR-AI-01 bypass test. It exits 2 through the mixed guard and never reaches the label rule. It would still pass if the label rule were deleted. It does fail if the mixed guard is removed, so the bypass is guarded. Only the docstring is imprecise.
**Fix:** Move the mixed-provenance check up, directly after `provenances` is built and before the fold-mismatch loop. Keep the `--allow-synthetic` check first, if that error is preferred. Add a test where the trained fold has different encoders or label mapping, and assert exit 2.

Reword the docstring to say the mixed guard is what is being pinned. Optionally simplify the label rule back to `contract.provenance != PROVENANCE_SYNTHETIC` with a comment that the mixed guard makes it cover every model.

## Info

### IN-01: The summary 304 guarantee holds only until the attention data is cached in process

**File:** `src/backend/app/api/routes/explainability.py:40-42`, `src/backend/app/services/explainability_service.py:152-174`, `src/backend/tests/test_explainability_api.py` (`test_summary_304_requires_valid_attention`)
**Issue:** `load_validated` goes through the `manifests` and `attention` caches. On a warm app, deleting or corrupting `attention.h5` after the first validation still returns 304 and 200. The comment "a 304 only confirms data that still validates" overstates this. The test works around it by building a fresh `TestClient`.

The files are documented as immutable per `inference_id`, so the practical risk is low. It is the same behaviour as the sibling routes.
**Fix:** Reword the comment to "validated at first use per process; attention.h5 is immutable per inference". Or add a cheap `stat` revalidation of `attention.h5` and the manifest to the cache hit.

### IN-02: The strict off-screen filter ignores stroke width and the focused ring offset

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:696`
**Issue:** The filter is on the snapped rect only. A box whose edge is 0 to 3 px outside the canvas has nothing drawn, although its 4 to 6 px underlay and the focused dashed ring (offset 4 px outward) would have reached 1 to 4 px onto the canvas. A box that only touches an edge also loses a stroke sliver of about 2 to 3 px that would have been visible.

This is a deliberate trade-off (documented in the comment and tests). It is unnoticeable for ordinary boxes, but a focused box scrolled just past the edge loses its ring early.
**Fix:** Optional. Inflate the visibility test by half the widest stroke for the focused box, for example `pad = focused ? 7 : 3`, while keeping the strict test for the label. Or note the trade-off in the comment.

### IN-03: `close_all` closes pooled reader handles regardless of `in_use`

**File:** `src/backend/app/services/slide_manager.py:138-146`
**Issue:** Pooled readers are closed even when leased (`in_use > 0`). A concurrent explainability read would then hit a closed handle. Retired-but-leased entries are not in the pool, so they close at their last release.

The tile cache has the same behaviour. It happens only at shutdown (`main.py`), after the job service stops, and uvicorn normally drains requests first. It is therefore benign, but it is inconsistent with the "never mid-read" statement in the module docstring.
**Fix:** Mark leased pooled entries `retired = True` and drop them from the pool instead of closing. Close idle ones immediately.

### IN-04: Whitespace-only `heatmap_caption` counts as present

**File:** `src/frontend/src/features/screening/OverviewThumbs.tsx:90`
**Issue:** `caption.length > 0` accepts `"   "`. The heatmap image would then render with an invisible safety caption, which the gate was added to prevent (R-19).
**Fix:** `const captionPresent = caption !== null && caption.trim().length > 0;`, plus one test.

### IN-05: The unreachable `Unknown layer.` branch is still undocumented in code

**File:** `src/backend/app/services/explainability_service.py:201-202`
**Issue:** `LAYER_PATTERN` already rejects non-`attention` and non-`contribution:` strings with FastAPI's 422. The `raise InvalidHeatmapParamsError("Unknown layer.")` branch is dead for HTTP callers. The docs were corrected for WR-BE-06, but the code has no comment saying it is defensive.
**Fix:** Add `# defensive: the route pattern already guarantees a known prefix`.

### IN-06: Two frontend tests rely on real timers, and one cannot detect its target regression

**File:** `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` ("switching away ... stops polling", about 1.3 s real wait), `src/frontend/src/App.test.tsx`, `src/frontend/src/App.slideSwitch.test.tsx` (30 ms and 50 ms waits)
**Issue:**
- The "stops polling" test hard-codes the `POLL_MS` value in a comment and waits 1.3 s in real time. It also passes without the `statusForSlide` change. The reset effect nulls `status` right after the slide switch, which ends polling anyway. The test protects behaviour that was not broken.
- The 30 ms and 50 ms "nothing appears" sleeps are negative assertions on a timer. They can pass vacuously on a slow machine.
**Fix:** Use `vi.useFakeTimers()` and advance by `POLL_MS`, exporting the constant. Replace the fixed sleeps with `waitFor` on an observable positive condition (for example B's `screening-state-*` testid) before asserting absence.

---

_Reviewed: 2026-10-20_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
