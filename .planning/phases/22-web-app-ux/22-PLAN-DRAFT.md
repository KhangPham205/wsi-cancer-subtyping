# Phase 22 (draft): from demo tool to web app

Status: **approved 2026-12-28; steps 1-5 done; EN and VI screenshots approved by the user 2026-12-29.** Base: `phase21-demo-ready` at `889beb37`. Written 2026-12-28.

## Goal

A user can open a slide library, pick a slide, press one button to analyse it, leave or reload the page, and return to
the same result by its URL.

**Assumption to confirm:** the app stays a local, single-user course demo. If other people will reach it over a network,
do "Later B" (login, HTTPS) before anything else is exposed.

## Out of scope

- Upload, login, Docker, multi-user data (see "Later").
- Models, prompts, safety rules, knowledge base, or any file in `wsi_ai.release.DEFAULT_FROZEN_PATTERNS`.
- Replacing FastAPI, the worker processes, SQLite, or OpenSeadragon.
- Any new performance claim.

## Target screens

| URL | Screen |
|---|---|
| `/` | Slide library: thumbnail, name, size, "seen in training" tag, analysis state, search box |
| `/slides/:slideId` | Viewer with the **Analyze slide** button; manual steps under "Advanced" |
| `/slides/:slideId/results/:section?model=<model_id>` | Viewer beside a wide results pane |

Results sections: **Summary**, **Heatmap & patches**, **Assistant**, **Report**, **Model details**.

The viewer stays beside the results instead of using a results-only page, because "Show in viewer" and the heatmap
need both visible. The pane is about half the window rather than 380 px. The viewer sits in a shared parent route, so
changing section does not reload tiles.

## UI/UX direction

Basis: screenshots of the running app and the installed `frontend-design` skill. The `impeccable` skill was
read afterwards (text only, not installed); it adds: no label above a heading, no coloured bar on one side of a rounded
box, drawn icons instead of symbol characters.

- **Slide first.** Light, cool-neutral interface that matches the slide's own white background, so stained tissue is the
  strongest colour on screen. Dark theme as a switch.
- **One accent, one caution.** Hematoxylin indigo `#463c96` for actions and selection; amber only for cautions. No pink
  in controls, because it competes with the stain. Page `#eef1f5`, surface `#ffffff`, text `#1b2130`, secondary `#525c6e`.
- **Type.** Be Vietnam Pro, bundled locally, for English and Vietnamese. Sizes 13 / 14 / 16 / 18 / 23 px; nothing under
  13 px (today over 100 of 122 declared sizes are 12 px or less).
- **Answer, then evidence, then detail.** Summary shows the predicted subtype, both class scores on one bar, the scope
  and the next actions. Reliability and technical details open on request.
- **No invented confidence label.** Do not add "low" or "uncertain" unless the model card defines thresholds; showing
  both scores side by side makes a near-even result visible.
- **One main action per screen**: Open slide, Analyze slide, or See what the model weighted.
- **Plain, sentence-case words.** No phase numbers or internal ids in the main flow.
- **States are designed**: empty, analysing, cancelled, failed, and assistant offline each say what happened and what to do.
- **Accessibility:** WCAG AA contrast, visible focus, full keyboard use, reduced motion, state never by colour alone.

Colours, type and spacing become CSS variables in step 1, so steps 2-4 are built in the new style once. Step 5 adds a
walkthrough with 3-5 people who have not used the app: open a slide, find the result, say what it does **not** mean.

## Work, in order

Each step is its own commit and leaves the app working.

### 1. URLs and page structure

- Add `react-router-dom` (the only new dependency).
- Split `App.tsx` (281 lines, holds all shared state) into a library page and a slide workspace.
- Move slide, model and view into the URL (the five results sections join it in step 3).
- Unknown slide or section shows a clear "not found" page with a link home.

Done when: reload, Back/Forward and a pasted link all restore the same slide, model and section.

### 2. Slide library

- `GET /api/slides/{slide_id}/thumbnail.jpg`: size-limited, cached by file version, rendered from the slide pyramid.
  **Never the embedded label or macro image**, which can show patient identifiers.
- Add an analysis state to each slide in the list: not analysed, running, ready. The predicted class is not shown here,
  because it would appear without its scope and disclaimer.
- Client-side search, plus loading, empty and error states.

Done when: all 5 local slides show thumbnails, and one broken slide does not break the list.

### 3. Results layout

- Rearrange the existing Screening components into the five sections; reuse them rather than rewrite them.
- Move internal ids, encoder names and runtime details into collapsed "Technical details".
- Remove "Phase 2" wording from the UI; style the training tag; fix truncated class names.
- Below about 900 px wide, stack the viewer above the results.

Done when: the Summary fits a 1440x900 window without scrolling, and nothing overflows sideways at 390 px.

### 4. Analyze slide, with cancel

Today tissue detection and patch extraction run inside the API request; features and prediction are two worker jobs.

- `POST /api/slides/{slide_id}/analyze` takes an optional `model_id` (default: the deployed model). It reuses the
  existing tissue and patch services with default settings, then queues **one** new `slide_analysis` job that calls the
  existing feature and prediction runners in turn. Closing the browser does not stop it. Cached stages are skipped.
- `POST /api/jobs/{job_id}/cancel`: a queued job is never started; a running worker is terminated.
  Stored as `failed` with code `cancelled`, so the job database needs no migration.
- One progress view: current stage, real patch counts, elapsed time, Cancel, Retry.
- Keep the manual controls and existing endpoints under "Advanced".

Check first: that the two runners can share one process within 4 GB of GPU memory. If not, chain the two existing jobs
on the server; the UI and endpoint stay the same.

Done when: a slide with no cached features goes from one click to a result; a cancelled job leaves no partial cache and
frees the GPU; pressing the button twice creates one job.

### 5. Verification and docs

- Update `ARCHITECTURE.md` (routes, screens), `DEV_GUIDE.md`, `demo-run-sheet.md` and test counts.
- Add an ADR for routing and the combined job. Drafts already use ADR-76 and ADR-77, so choose the number at write time.
- Retake screenshots in English and Vietnamese for your approval.

## Rules that must survive

- The "not a diagnosis" banner shows in **every** results section, and a heatmap never shows without its caption.
- Safety texts come from the backend; model text is never rendered as HTML.
- "Seen in training" and "experimental" labels stay visible in the library, model picker and results.
- The API process never imports PyTorch.
- Every new string exists in English and Vietnamese; Vietnamese stays marked unverified.

## Tests

- Per step: vitest, `tsc`, build, and the matching backend tests.
- New backend tests: thumbnail (including "label image is never used"), analyse (cached, partly cached, duplicate),
  cancel (queued, running, already finished), and no paths or identifiers in responses.
- New browser tests: deep link, reload, Back/Forward, analyse, cancel, phone width, accessibility.
- Existing browser tests use the `right-tab-*` ids about 45 times, so step 3 has to update them. Assertions about safety
  text must not be weakened.
- At the end: full backend, `wsi_ai`, vitest and Playwright suites, `wsi_ai.release check` (needs Ollama running), and one real run
  on the GPU with a copy of the databases.

## Risks

| Risk | Response |
|---|---|
| The demo breaks | Work on a new branch; `phase21-demo-ready` stays as the fallback |
| Moving state out of `App.tsx` shows one slide's result on another | Keep the existing slide-id checks and their tests; add a fast slide-switch test |
| Cancel races with a job finishing | Decide the outcome in one database transaction; test both orders |
| The shared Python environment loads `wsi_ai` from the main checkout | Set `PYTHONPATH` in this worktree and check the loaded path before testing |

## Later (separate plans)

- **A. Slide management:** resumable upload with validation, disk limits, delete, analysis history.
- **B. Network deployment:** one server for UI and API, Docker with GPU, login, HTTPS, rate limits. Required before sharing.

## Decisions for you

1. **Audience:** local demo (recommended assumption) or shared over a network?
2. **Scope:** steps 1-5 (recommended), or stop after step 3 for a lower-risk visual upgrade?
3. **Dependency:** is adding `react-router-dom` acceptable? Recommended over a hand-written router.
4. **Theme:** light by default with a dark switch (recommended), or dark by default?
5. **Branch:** new `phase22-web-app` from `phase21-demo-ready` (recommended)?
