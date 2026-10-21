---
phase: 16-vision-held-out-evaluation
plan: 22
subsystem: evaluation
tags: [heldout-report, paper-comparison, publish, privacy, banned-phrases, d-30, d-31, d-32, d-02, d-04, t-16-72, t-16-73, t-16-74, t-16-75]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py stages and run layout (16-17, 16-20, 16-21): test/{metrics,calibration,strata,comparisons,cv_vs_test,aux_metrics}.json, test/attention_checks.json, test/rerun_<n>/, run_manifest.reruns[], prior_test_inferences, lock_file_sha256_after, manifest.attention"
  - phase: 16-vision-held-out-evaluation
    provides: "experiments/configs/paper_reference_values.yaml (16-09: every entry comparable false with page, modality, protocol and config notes)"
  - phase: 16-vision-held-out-evaluation
    provides: "wsi_ai.evaluation.wording (16-03: held_out_label, held_out_access_line, SYNTHETIC_FIXTURE_BANNER, R24_CONFOUND_NOTE, check_heldout_text) and the synthetic held-out world (16-08)"
  - phase: 09-fusion-ablation
    provides: "stats/comparisons.json and stats/table5.json of the ablation run the plan names (CV numbers and the confirmatory wording)"
provides:
  - "experiments/heldout_report.py: torch-free CLI --run-dir RUN [--paper-values PATH] [--publish]; writes <run>/REPORT.md (14 D-30 sections) from the run's JSON, the paper values and the Phase 9 stats"
  - "heldout_report.PUBLISHED_REPORT_REL, load_run_outputs, load_paper_values, render_report(outputs, paper, published=), build_parser, main, ReportError and the reason codes run_dir_outside_runs, config_invalid, synthetic_run_refused, sanitisation_failed, frozen_set_mismatch, no_recorded_access"
  - "--publish: the aggregates-only, full-privacy-scanned copy at <repo root>/docs/vision-heldout-report.md (Phase 18 input); refuses a SYNTHETIC-TESTED run; every text is rendered and scanned before any file is written"
  - "experiments/tests/test_heldout_report.py: 12 tests, a module-scoped synthetic run and a module-scoped trained-provenance run (with a run rerun and an attention rerun)"
affects: [16-23 card update (same wording constants), 16-25 docs (document heldout_report.py), 16-02 and 16-27 real run (REPORT.md and the one real --publish), Phase 18 (reads docs/vision-heldout-report.md)]

actuals:
  tokens: 23450
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Render everything, scan everything, then write: REPORT.md (run profile: barcodes, GDC UUIDs, absolute paths) and the published copy (full scan_public_payload with forbid_internal_ids) are both checked before the first file is written, so a finding writes nothing"
    - "Section builders are looked up by name at render time, so a test can replace one builder to prove a gate (banned phrase, path, barcode)"
    - "Latest file per name wins and access 1 is kept: each test/*.json is read from the highest test/rerun_<n>/ that holds it, and the access-1 deployed ROC-AUC is printed next to the latest one"
    - "A module that must stay torch-free keeps its own error class, exit constants and atomic write instead of importing cv_common or analyze_cv, which pull torch in"

key-files:
  created:
    - experiments/heldout_report.py
    - experiments/tests/test_heldout_report.py
  modified: []

key-decisions:
  - "The 14 section headings are always present, in order; the shortcut-review section (12) holds 'Not triggered: ...' unless cv_vs_test.json says the review is required, and only then holds the review text (the plan's tracer wants 14 headings in a run where the review is not triggered, its shortcut test wants the review only when triggered)"
  - "REPORT.md is always written into the run directory, also with --publish, and --publish adds the one docs file; if any text fails a gate nothing at all is written"
  - "R, the 'recomputed R time(s)' count, is len(run_manifest.reruns) (run reruns and attention reruns together, one shared numbering); N is the manifest's test_access_count"
  - "The published copy shows the lock sha as a 12-hex prefix, disclosure as counts per model, rerun files as a count, no model-file list, and strata levels with fewer than 5 slides by size only (a smaller level would be a per-slide row)"
  - "Paper values that are not comparable: false, lack a page or are not the paper-reference-values/1.0 schema are refused (exit 2) so a hand-edited file cannot make the report present a paper number as comparable"
  - "Table 4 statistics are shown next to ours only where a comparison exists: ResNet50 against H3 (V4 vs V0) and T-H3; the ConvNeXt-Tiny and Swin rows say 'not computed: not in the pre-registered family H1 to H3', ResNet50 + MobileNetV2 says 'not reproduced'"

patterns-established:
  - "Tests that change a run file work on a copy of the run directory as another direct child of the tmp runs dir and render it there"
  - "Module-scoped synthetic worlds re-point the WSI_* directories per test through a function-scoped fixture, because the autouse isolation resets them to tmp_path; WSI_REPO_ROOT is set only after the plan commit has made the tmp root a repository"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "REPORT.md is generated from the run's JSON alone: a SYNTHETIC-TESTED run starts with the synthetic banner and never carries the held-out label, the 14 D-30 headings are present in order, the header carries 'test accessed 1 time(s); recomputed 0 time(s)', V0-V5 rows with V4 marked deployed, and no slide or patient id"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_rendered_from_json_prints_access_and_rerun_counts"
        status: pass
    human_judgment: false
  - id: D2
    description: "Paper Tables 3, 4, 5 and the per-class AUC and AUPRC (D-31, D-32): all 45 Table 3 rows with optimiser, lr and batch, Table 4 mapped ResNet50 to V0, ConvNeXt-Tiny to V1 (ours ConvNeXtV2-T), Swin to V2, AGDPF-Net to V4 with ResNet50 + MobileNetV2 'not reproduced', Table 5 with the V5 control, every paper row ending with its page and 'not comparable', the config, modality and protocol notes"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_paper_values_not_comparable_with_row_configs"
        status: pass
    human_judgment: false
  - id: D3
    description: "Deviations P1-P6 and R-24, the D-23/D-24 RNG amendment sentence, both 2026-10-19 amendments from attention_checks.json, limitations naming no gallery review and no localisation accuracy, the four D-26 caveats and 'The test cannot rank variants.'"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_states_rng_deviation_limitations_and_small_n"
        status: pass
    human_judgment: false
  - id: D4
    description: "After a run rerun and an attention rerun the header reads recomputed 2 time(s), the held-out table comes from the latest rerun, 'Deployed variant ROC-AUC: access 1 ... latest recompute (rerun 1) ...' is printed, every rerun is listed with reason, code commit and files changed, and the attention section says it was recomputed (rerun 2); a trained run carries the held-out label and no banner"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_renders_latest_rerun_next_to_access1"
        status: pass
    human_judgment: false
  - id: D5
    description: "No D-30 banned phrase in a rendered body (synthetic and trained), 'not clinically validated' passes, a section adding 'outperforms' exits 3 sanitisation_failed naming the phrase and writes no REPORT.md"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_banned_phrases_absent_negations_allowed"
        status: pass
    human_judgment: false
  - id: D6
    description: "Section 12 holds 'Not triggered' by default and the shortcut-review text with the JSON's threshold only when cv_vs_test.json says the review is required; the 14 headings keep their numbers"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_shortcut_section_only_when_triggered"
        status: pass
    human_judgment: false
  - id: D7
    description: "--publish refuses a SYNTHETIC-TESTED run (exit 2, nothing written) and on a trained-provenance tmp run writes only docs/vision-heldout-report.md under the tmp repository root, with no slide, patient or inference id, barcode, path, URL or attention.h5, passing scan_public_payload(forbid_internal_ids=True); the real docs file is never created"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_publish_refuses_synthetic_run_and_passes_privacy_scan"
        status: pass
    human_judgment: false
  - id: D8
    description: "A path in an aggregate (published scan) or a barcode (REPORT scan) exits 3 sanitisation_failed naming only the finding kind and writes neither REPORT.md nor the published file; the published disclosure holds counts per model and no inference id, strata levels under 5 slides are suppressed and rerun files are a count"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_publish_scan_failure_writes_nothing"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_published_copy_counts_prior_peeks_per_model_and_suppresses_small_strata"
        status: pass
    human_judgment: false
  - id: D9
    description: "Importing heldout_report loads no torch, cv_common, analyze_cv, h5py or timm (subprocess in isolated mode)"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_is_torch_free"
        status: pass
    human_judgment: false
  - id: D10
    description: "Numbers are rounded only at render time with Python's format specification (0.0625 reads 0.062), an undefined value reads 'undefined (reason)' and never 0, a run dir outside the runs dir exits 2, a run with no recorded access exits 4 and paper values claiming comparable exit 2"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_numbers_round_at_render_and_undefined_is_never_zero"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_heldout_report.py#test_report_refusals_run_dir_no_access_and_comparable_paper_values"
        status: pass
    human_judgment: false
  - id: D11
    description: "Behaviour on the real held-out run: the real REPORT.md and the one real --publish of docs/vision-heldout-report.md, whether the wording reads well to a person and whether the paper comparison section is useful for Phase 18"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "Every test runs on the synthetic world under tmp; the real run happens after the user-approved unlock (16-01, 16-27, 16-28) and the real publish is plan 16-02. data/eval_locks/ is still absent and docs/vision-heldout-report.md does not exist."

duration: 90min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 22: held-out report renderer Summary

**`experiments/heldout_report.py` renders a held-out run's JSON into a 14-section REPORT.md (latest rerun shown beside the access-1 value, paper Tables 3 to 5 and per-class AUC and AUPRC on every row marked "not comparable" with its page and notes, both RNG amendments, banned-phrase gate) and `--publish` writes only an aggregates-only, privacy-scanned copy to `docs/vision-heldout-report.md`, refusing synthetic runs, all torch-free**

## Performance

- **Duration:** 90 min (the start time was not read at the beginning of the run; estimated as 01:50Z from the first command, 36 min of it the experiments suite)
- **Started:** 2026-10-21T01:50:00Z
- **Completed:** 2026-10-21T03:20:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (both new)

## Accomplishments

- `heldout_report.py --run-dir RUN [--paper-values PATH] [--publish]`: resolves the run dir with `paths.resolve_run_dir` (exit 2 `run_dir_outside_runs`), the paper values against `repo_root()`, refuses a run without a recorded access (exit 4 `no_recorded_access`) and writes `<run>/REPORT.md`. Per file it reads the newest `test/rerun_<n>/` that holds it and keeps the access-1 file; stdout ends with `Held-out test accessed N time(s)`.
- The 14 D-30 sections: header with `held_out_access_line(N, R)`, lock sha, counts and the label; the V0 to V5 table (registered marked, V4 deployed), per-class results, confusion matrix, selective prediction and the auxiliary fold and seed summary; CV beside test with `MODEL_SELECTION_LABEL`; the descriptive comparisons with the Phase 9 confirmatory wording and the R-24 confound; calibration; strata for V4 and V0; attention (randomisation, deletion, fold and seed stability, channel gate, both 2026-10-19 amendments and the four caveats); the paper section; the small-n statement; deviations and reruns; limitations; the shortcut review; disclosure; provenance.
- The paper section follows D-32: Table 3 (all 45 rows with optimiser, lr and batch, labelled model-selection, not test, beside our pilot G), Table 4 (ResNet50 to V0, ConvNeXt-Tiny to V1 "ours ConvNeXtV2-T", Swin to V2, AGDPF-Net to V4, ResNet50 + MobileNetV2 not reproduced; paper Welch, Holm and d beside our Phase 9 corrected t, Holm and d_z and the descriptive test ΔAUC where one exists), Table 5 for V1 to V4 plus the V5 control, per-class AUC and AUPRC next to our binary AUC and PR-AUC. Every paper row ends with its page and "not comparable".
- `--publish`: refuses SYNTHETIC-TESTED (exit 2), renders the aggregates-only copy, scans it with the full `scan_public_payload(forbid_internal_ids=True)` and writes it only under `repo_root()/docs/`; a finding in any text (banned phrase, barcode, absolute path, id, path or URL) writes nothing.
- Verified on the synthetic and trained-provenance tmp worlds: 12 tests in `test_heldout_report.py`, experiments suite 777 passed in 36 min 22 s, `data/eval_locks/` still absent, `git status --porcelain data/ experiments/runs/ docs/` empty, `docs/vision-heldout-report.md` not created.

## Task Commits

1. **Task 1 (tracer): render REPORT.md from a completed run's JSON** - `9714199` (feat). The tracer feedback gate re-ran `-k rendered_from_json` (1 passed) after the lint edits and before the expansion task.
2. **Task 2 (TDD): paper mapping, deviations and reruns, small-n, limitations and wording rules**
   - RED - `7bc1781` (test): 3 failed on the section placeholders and 2 errored (the trained-run fixture, fixed in the same commit and then failing on content); the tracer and the two rule tests passed.
   - GREEN - `7bfd86c` (feat): all 8 pass; no refactor commit.
3. **Task 3 (TDD): aggregates-only publish with the full privacy scan**
   - RED - `9000bb6` (test): 3 failed (no `--publish` flag, argparse exit 2); the torch-free test already passed because the tracer module was torch-free from the start (see TDD Gate Compliance).
   - GREEN - `db00d15` (feat): all 12 pass; no refactor commit.

**Plan metadata:** the docs(16-22) commit that holds this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/heldout_report.py` - the CLI, `load_run_outputs`, `load_paper_values`, `render_report` with the 14 section builders, the run-profile and published scans, `ReportError`
- `experiments/tests/test_heldout_report.py` - 12 tests, the module-scoped `synthetic_run` and `trained_run` fixtures and the helpers `quiet`, `copy_run`, `edit_json`, `section`, `table_rows`

## Decisions Made

See `key-decisions`. The two that go beyond the plan's text are the always-present section 12 and the small-cell suppression of the published strata (below).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] The plan's helpers to copy would break the torch-free requirement**
- **Found during:** Task 1
- **Issue:** the interfaces name `analyze_cv._atomic_write_text` and the `_fail` shape on `cv_common.CliError`; importing `cv_common` or `analyze_cv` loads torch (measured: `import cv_common` puts `torch` in `sys.modules`), while the must-have says importing `heldout_report` leaves torch out.
- **Fix:** a local `ReportError` with the same stderr shape `{error, reason, message, exit_code}` and the same exit codes (2, 3, 4), and a local atomic write (temp file then `os.replace`). `wsi_ai.privacy`, `wsi_ai.runtime.paths`, `wsi_ai.evaluation.{wording,cv_analysis,heldout,test_lock}` are torch-free and used as planned.
- **Files modified:** `experiments/heldout_report.py`
- **Verification:** `test_report_is_torch_free` (isolated subprocess checks torch, cv_common, analyze_cv, h5py, timm)
- **Committed in:** `9714199`

**2. [Rule 2 - Missing critical] Paper values are validated before they are rendered**
- **Found during:** Task 1
- **Issue:** the plan says every paper value carries `comparable: false`, but a hand-edited or wrong file would otherwise be rendered as is, possibly presenting a paper number as comparable (T-16-74).
- **Fix:** `load_paper_values` requires the `paper-reference-values/1.0` schema, the five tables, `comparable is False` and an integer page on every entry (exit 2 `config_invalid`).
- **Files modified:** `experiments/heldout_report.py`
- **Verification:** `test_report_refusals_run_dir_no_access_and_comparable_paper_values`
- **Committed in:** `9714199`

**3. [Rule 2 - Missing critical] Nothing is written when any text fails a gate; REPORT.md is scanned too**
- **Found during:** Task 3
- **Issue:** the plan scans the published text only. A REPORT.md carrying a barcode, a GDC UUID or an absolute path would sit in the run directory, and writing REPORT.md first would leave a file behind when the publish scan then fails.
- **Fix:** REPORT.md gets the run-directory profile (barcode and UUID kinds plus `assert_no_absolute_paths`, RESEARCH C7); both texts are rendered and scanned before the first write, so a finding writes no file (exit 3 `sanitisation_failed`, the message names the kind, never the text).
- **Files modified:** `experiments/heldout_report.py`
- **Verification:** `test_publish_scan_failure_writes_nothing` (path in the published copy, barcode in REPORT.md)
- **Committed in:** `db00d15`

**4. [Rule 2 - Missing critical] The published copy suppresses small strata cells**
- **Found during:** Task 3
- **Issue:** a stratum level with one to four slides reports the accuracy or AUC of those slides, which for n = 1 is that slide's correctness: a per-slide row in a committed file, against the plan's "no per-slide row".
- **Fix:** the published copy shows levels with fewer than `PUBLISHED_MIN_STRATUM_N` = 5 slides by size only ("suppressed (n < 5)") and says so; REPORT.md shows every number. The published copy also shows the lock sha as a 12-hex prefix, rerun files as a count and no file list.
- **Files modified:** `experiments/heldout_report.py`
- **Verification:** `test_published_copy_counts_prior_peeks_per_model_and_suppresses_small_strata`
- **Committed in:** `db00d15`

**5. [Rule 2 - Missing critical] A run file of another subject is refused**
- **Found during:** Task 1
- **Issue:** a `test/*.json` copied from another run would be rendered under this run's manifest and label.
- **Fix:** every file read carries `subject_sha256`; one that differs from the manifest's is exit 3 `frozen_set_mismatch`.
- **Files modified:** `experiments/heldout_report.py`
- **Verification:** the subject check runs on every successful render (all tests); it has no dedicated refusal test
- **Committed in:** `9714199`

**6. [Process note - interpretation of the plan]** The plan's tracer wants the 14 section headings in a synthetic run, and its shortcut test wants the shortcut review only when triggered. Both hold when the heading of section 12 is always there and its body is "Not triggered: ..." or, only when `cv_vs_test.json` says so, "Shortcut review required: ...". The test asserts exactly that.

**7. [Process note - TDD gate]** Task 3's torch-free test passed at its first run because the tracer module already avoided `cv_common` and `analyze_cv` (deviation 1); there is a `test(16-22)` commit and no later `feat(16-22)` commit for it alone. Soundness was checked by a mutation: replacing the published scan call by `pass` makes `test_publish_scan_failure_writes_nothing` fail; the mutation was reverted (the working file equals `HEAD`).

**8. [Process note - tests beyond the plan's nine]** Three more tests: `test_report_numbers_round_at_render_and_undefined_is_never_zero` and `test_report_refusals_run_dir_no_access_and_comparable_paper_values` (the plan's must-haves on rounding, `run_dir_outside_runs`, `no_recorded_access`) and `test_published_copy_counts_prior_peeks_per_model_and_suppresses_small_strata` (D-04 published counts, deviation 4). They sit in the Task 2 and Task 3 commits.

**9. [Process note - Task 2 RED fixture]** The first RED run errored in the trained-run fixture: `WSI_REPO_ROOT` was set before the tmp root was a repository, so `make_trained_provenance` (which runs the Phase 9 freeze) refused the root. `point_world_env(repo=False)` leaves it alone until `tev.prepare` has committed the plan; fixed in the Task 2 RED commit.

---

**Total deviations:** 5 auto-fixed (1 Rule 3, 4 Rule 2) plus 4 process notes
**Impact on plan:** All five protect the torch-free import, the honesty of the paper comparison or the privacy of the committed copy; no file outside the plan's two was touched and no `src/ai` change was needed.

## Issues Encountered

- Each module run builds two worlds and takes about 3 minutes (the synthetic template is built once per session); the experiments suite took 36 min 22 s (16-21 measured 34 min 44 s; 12 tests were added).
- A background command ended with `&` reported completion as soon as its shell returned, as warned in 16-21; the exploration run was read from its output directory, not from the notification.
- The strata, calibration and attention numbers in the synthetic world are fixtures (for example every variant predicts one class); they only exercise the layout.

## Known Stubs

None. The section placeholders of the tracer commit (`This section is rendered by a later step of plan 16-22.`) were replaced in `7bfd86c`; `grep -c "later step" experiments/heldout_report.py` prints 0. Undefined statistics read `undefined (reason)`, a Phase 9 statistic that does not exist reads "not computed: ... not in the pre-registered family H1 to H3".

## Threat Flags

None. T-16-72 (identifiers or paths in the committed report: aggregates-only render, small-cell suppression, the full `scan_public_payload(forbid_internal_ids=True)` before any write, exit 3), T-16-73 (a synthetic run published as performance: `--publish` refuses SYNTHETIC-TESTED, banner rule, the held-out label only from the counts of a trained run), T-16-74 (over-claiming or comparable paper values: `check_heldout_text` on every body, `comparable: false` enforced, every paper row marked not comparable) and T-16-75 (path traversal: `resolve_run_dir`, exit 2) are mitigated as planned. The real held-out test was not touched: no lock acquired outside tmp worlds, `data/eval_locks/` absent, no real stage run, `docs/vision-heldout-report.md` not created, `--publish` exercised only against a tmp repository root.

## Hand-offs

- 16-02 (real publish) and 16-27/16-28 (real run): after the real unlock and attention run, `src/backend/.venv/bin/python experiments/heldout_report.py --run-dir <the real run> --publish` writes `REPORT.md` and, for a TRAINED-ON-REAL run only, `docs/vision-heldout-report.md`; read the REPORT before committing the docs file, and expect exit 3 if a rerun reason or deviation text contains a path, an id or a banned phrase.
- 16-23 (card update): the label, access line and wording constants come from `wsi_ai.evaluation.wording`; the report's R (recomputed) is `len(run_manifest.reruns)`.
- 16-25 (docs): `experiments/README.md` and `docs/DEV_GUIDE.md` do not describe `heldout_report.py` yet; document its flags, reason codes, that `--publish` also writes REPORT.md and nothing else outside the run dir, and the small-cell suppression.
- Phase 18: the published copy has 14 numbered sections, the paper rows each end with "p. N, not comparable", and strata levels under 5 slides show size only.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-23 (same wave, no shared files) and the docs and real-run plans: the report and its published copy are rendered from JSON, tested on the synthetic and trained-provenance worlds, and gated against banned wording and identifiers.
- The held-out test is unspent: `data/eval_locks/` does not exist, `git status --porcelain data/ experiments/runs/ docs/` is empty and `docs/vision-heldout-report.md` does not exist after the experiments suite.

## TDD Gate Compliance

Task 2: `test(16-22)` commit `7bc1781` precedes `feat(16-22)` commit `7bfd86c` (RED had 5 failing tests). Task 3: `test(16-22)` commit `9000bb6` precedes `feat(16-22)` commit `db00d15` (RED had 3 failing tests); its torch-free test passed at RED because the tracer module was already torch-free (deviation 7), a warning, not a failure. Task 1 is a tracer (single feat commit that includes its test).

## Test Counts

- `experiments/tests/test_heldout_report.py`: 12 passed (new file).
- Full experiments suite: 777 passed in 36 min 22 s (765 after 16-21 plus 12). The `src/ai` suite was not run: no `src/ai` file was touched.

## Self-Check: PASSED

- Files: `experiments/heldout_report.py` and `experiments/tests/test_heldout_report.py` exist; `grep -c "def render_report"` 1, `grep -c 'PUBLISHED_REPORT_REL = "docs/vision-heldout-report.md"'` 1, `grep -c "check_heldout_text("` 1, `grep -c "synthetic_run_refused"` 3.
- Commits: `9714199`, `7bc1781`, `7bfd86c`, `9000bb6`, `db00d15` are in `git log`.
- Acceptance: the tracer, the five Task 2 tests and the three Task 3 tests pass together with the three extra tests (12 in the module, 777 in the suite); `ruff check` on both files is clean.
- Real state: `data/eval_locks/` absent; `git status --porcelain data/ experiments/runs/ docs/` empty; `docs/vision-heldout-report.md` absent.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
