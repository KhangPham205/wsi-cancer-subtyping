# ADR draft: addresses for every screen, and one-click analysis on the existing prediction job (Phase 22)

Status: draft, no number yet. ADR-76 to ADR-78 are reserved by the Phase 19-20 drafts and `docs/DECISIONS.md` must stay
contiguous, so this one gets its number when those are promoted.

## Context

The app kept slide, tab and model in memory, so a reload lost them. An analysis took four manual steps, two of them inside
an API request, and a running job could not be stopped.

## Decisions

1. **The URL holds slide, view, results section and model** (`react-router-dom`, the only new dependency). One route pattern
   covers every view of a slide, so the viewer is never remounted. An unknown address shows "not found".
2. **"Analyze slide" adds no job kind.** `POST /api/slides/{id}/analyze` reuses or creates the whole-tissue patches with the
   same settings as the manual controls, then submits the existing `inference` job, which already extracts missing features
   and predicts in one process. Same ids as the manual path, so caches and results are shared. The plan had proposed a new
   `slide_analysis` job; reading the pipeline showed it was not needed.
3. **The fallback to the CPU is refused** in the prediction job too when `device=auto` and a timm or transformers encoder
   has to run, as the feature-extraction job already did (R-26).
4. **Cancel is stored as `failed` with code `cancelled`**, so there is no database migration. One conditional update decides
   between the worker's result and the cancel. The worker gets SIGTERM, cleans up and releases the GPU lease; after 10 s its
   process group is killed. The lane stays occupied until the process is gone. Assistant and report jobs are not cancellable.
5. **The manual controls stay**, in the Advanced tab.

## Evidence (one laptop, RTX 3050 Ti 4 GB, one 442 MB slide with 3 605 patches, 2026-12-29; not a benchmark)

| | V4 (deployed) | M1 (experimental) |
|---|---|---|
| Click to result, nothing cached | 26 s | 48 s |
| Peak GPU memory in use | 1.1 GB | 1.6 GB |

The inference ids equal those of the stored results. A cancel at 320 of 3 605 patches ended the worker in about 1 s and left
no temporary or partial files.

## Consequences

- Tissue detection and patch creation still run inside the request (under 1 s on that slide), so they cannot be cancelled.
- A cancel in the last moment can leave a finished result on disk; it is complete and valid, and is shown.
