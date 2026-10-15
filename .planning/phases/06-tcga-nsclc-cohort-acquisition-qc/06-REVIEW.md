---
phase: 06-tcga-nsclc-cohort-acquisition-qc
reviewed: 2026-10-15T12:00:00Z
depth: standard
files_reviewed: 61
files_reviewed_list:
  - AGENTS.md
  - data/raw/README.txt
  - docs/ARCHITECTURE.md
  - docs/dataset-tcga-nsclc.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/TODO.md
  - experiments/configs/tcga_nsclc_luad_lusc.yaml
  - experiments/datasets/tcga_nsclc/build_selection.py
  - experiments/datasets/tcga_nsclc/download.py
  - experiments/datasets/tcga_nsclc/probe_headers.py
  - experiments/datasets/tcga_nsclc/qc_slides.py
  - experiments/datasets/tcga_nsclc/SHA256SUMS.v1
  - experiments/README.md
  - experiments/tests/conftest.py
  - experiments/tests/test_privacy_spikelib_parity.py
  - experiments/tests/test_shared_test_doubles_import.py
  - experiments/tests/test_tcga_nsclc_download_cli.py
  - experiments/tests/test_tcga_nsclc_probe_cli.py
  - experiments/tests/test_tcga_nsclc_qc_cli.py
  - experiments/tests/test_tcga_nsclc_selection_cli.py
  - README.md
  - src/ai/pyproject.toml
  - src/ai/tests/aperio_fixtures.py
  - src/ai/tests/fake_gdc_server.py
  - src/ai/tests/fixtures/committed_artifact_shapes.py
  - src/ai/tests/fixtures/__init__.py
  - src/ai/tests/gdc_fixtures.py
  - src/ai/tests/test_datasets_docs.py
  - src/ai/tests/test_datasets_download.py
  - src/ai/tests/test_datasets_errors.py
  - src/ai/tests/test_datasets_gdc.py
  - src/ai/tests/test_datasets_institutions.py
  - src/ai/tests/test_datasets_label_csv_loaders.py
  - src/ai/tests/test_datasets_qc.py
  - src/ai/tests/test_datasets_replacement.py
  - src/ai/tests/test_datasets_selection.py
  - src/ai/tests/test_datasets_tcga_nsclc.py
  - src/ai/tests/test_datasets_tiff_header.py
  - src/ai/tests/test_datasets_torch_free.py
  - src/ai/tests/test_gdc_test_doubles.py
  - src/ai/tests/test_privacy.py
  - src/ai/tests/test_slide_display_name.py
  - src/ai/wsi_ai/datasets/cohort_io.py
  - src/ai/wsi_ai/datasets/download.py
  - src/ai/wsi_ai/datasets/errors.py
  - src/ai/wsi_ai/datasets/gdc.py
  - src/ai/wsi_ai/datasets/header_probe.py
  - src/ai/wsi_ai/datasets/__init__.py
  - src/ai/wsi_ai/datasets/institutions.py
  - src/ai/wsi_ai/datasets/replacement.py
  - src/ai/wsi_ai/datasets/selection.py
  - src/ai/wsi_ai/datasets/slide_qc.py
  - src/ai/wsi_ai/datasets/tcga_nsclc.py
  - src/ai/wsi_ai/datasets/tiff_header.py
  - src/ai/wsi_ai/__init__.py
  - src/ai/wsi_ai/privacy.py
  - src/ai/wsi_ai/slide_identity.py
  - src/backend/app/services/slide_registry.py
  - src/backend/tests/test_cohort_file_discovery.py
  - src/backend/tests/test_tcga_redaction.py
findings:
  critical: 0
  warning: 10
  info: 6
  total: 16
status: issues_found
---

# Phase 6: Code Review Report

**Reviewed:** 2026-10-15
**Depth:** standard
**Files Reviewed:** 61 (all listed; the git-ignored `data/raw/tcga_nsclc` contents were deliberately not opened)
**Status:** issues_found

## Summary

The Phase 6 library (`wsi_ai.datasets.*`), the four CLIs and their tests are carefully built: identity validation is
fail-closed (`validate_file_identity`, `ensure_within`), writes are atomic, downloads are size+MD5 gated, and the draw
and replacement logic is deterministic. I found no BLOCKER (no data-loss path, no injection or traversal reachable
today, no incorrect result on the committed 150-slide cohort). Verification run during the review: the `src/ai` suite
exits 0 (1 skipped, as documented), the 71 TCGA/privacy tests of `experiments/tests` pass, and the two backend cohort
tests pass; `experiments/tests` collects 308 tests, matching `AGENTS.md`.

The defects that remain are latent: they do not change the committed cohort but they weaken the guarantees the phase
claims (privacy control completeness, fail-closed eligibility, exactness of the final invariants), and three
documents contradict the final state recorded in `docs/TODO.md` and `AGENTS.md`.

### Judgements on the three orchestrator items

1. **`selection.py` D-26 changes made in 06-15.**
   (a) Requiring used reserve rows to pair 1:1 with `reserve_replacement` selection rows is correct and strictly
   tighter than before (it is keyed by `patient_id`, compares `used_for_patient_id` with `replaces_patient_id`, and
   runs inside `apply_qc_replacements` as well as the plain draw). Confirmed safe.
   (b) The waiver of the totals-equal-target check is **needed** (`test_both_classes_short_needs_no_balance_drop`
   ends at 9 + 9 with no `X_BALANCE_DROP` row) but is **applied too broadly**: see WR-01. It cannot create an
   LUAD/LUSC imbalance (those checks still run per partition, fold, site and unit), but it can hide a *symmetric*
   over-loss of any size. Not safe as a blanket relaxation; the exact expected total is computable.
2. **`PATH_LIKE` and `../../data/raw/x`.** Confirmed not flagged, together with other forms (WR-02, evidence by
   execution). Real exposure today is nil: the only runtime consumer of the scanners in `src/` is
   `public_dataset_summary`, which projects an allowlist of keys and builds the text itself; the one committed
   relative path (`dataset_manifest: ../../data/raw/.../*.csv`) is dropped by that allowlist and would in any case be
   caught by the `.csv` token rule. The exposure is future-facing (Phases 7-15 will pass exception text and job
   payloads through the scanner).
3. **CSV formula injection in `add-failure --detail`.** Real but low (IN-01); correctly deferred, noted below with the
   additional sinks I found.

## Warnings

### WR-01: Totals-equal-target invariant is waived wholesale once any failure is unreplaced

**File:** `src/ai/wsi_ai/datasets/selection.py:1400-1407`
**Issue:** `unreplaced = any(not getattr(r, "replacement_patient_id", "x") for r in result.replacements)` switches the
"selected totals == target_per_class" check off completely (the pre-existing `X_BALANCE_DROP` waiver does the same).
After the waiver, the only remaining protection is per-group LUAD == LUSC, which a symmetric loss satisfies. A bug
that dropped both classes of a unit (or of several units) would pass `assert_selection_invariants` as soon as one
failed patient lacks a replacement. The exact accounting is cheap: per class,
`totals[c] == target - unreplaced_failed[c] - balance_dropped[c]`, all derivable from `result.replacements` and
`result.exclusions` (stage `qc` / `balance`, `class_label` from the replacement row and the dropped row).
Secondary smell: the `getattr(..., "x")` default and `replacements: tuple[Any, ...]` exist only to avoid importing
`ReplacementRow`; a `Protocol` with `replacement_patient_id: str` would make the contract checkable, and a row type
without the attribute is currently silently treated as "replaced".
**Fix:**
```python
unreplaced = Counter(r.class_label for r in result.replacements if not r.replacement_patient_id)
dropped = Counter(_class_of(e) for e in result.exclusions if e.stage == "balance")  # class via the frame/eligible rows
totals = _class_counts(selected)
for cls in tcga_nsclc.CLASSES:
    if totals[cls] != cfg.target_per_class - unreplaced[cls] - dropped[cls]:
        _fail(f"selected total of {cls} does not equal the target minus unreplaced and balance-dropped patients")
```

### WR-02: `PATH_LIKE` misses common path shapes (R-28 / D-56 completeness)

**File:** `src/ai/wsi_ai/privacy.py:67-77`
**Issue:** The anchored alternatives require a whitespace/quote/`(`/`=`/`,`/`;` boundary, and the relative-root
alternative (`data/`, `tcga_nsclc/`) only fires at such a boundary. Executed against `_scan_string`, these all return
no finding: `../../data/raw/x`, `foo/data/raw/x`, `a/tcga_nsclc/slides/x`, `./data/x`, `path:/home/u/secret/x`,
`error:/var/log/a`, `[/home/u/x/y]`, `<root>/data/raw`, `file:///home/u/a/b`, `~user/x/y`, `$HOME/x/y`,
`%USERPROFILE%\x`, `dir/sub/file.txt`. (`x=/home/u/a/b`, `'/home/u/a/b'`, `see data/raw/x`, `C:/x` are flagged.)
The orchestrator's example is one instance of a broader gap: any exception text of the form `label:/abs/path` or any
`..`-relative path without a listed extension passes. The module header says changes must be additive, so this can be
fixed without disturbing Phase 13's hash contract only if done before it is pinned.
**Fix:** Add `:`, `[`, `{`, `<`, `>`, `|` and `` ` `` to the boundary class, add an alternative for a path that
*contains* a repo root segment (`(?:^|[\s"'(=,;:\[{<>|/\\])(?:data|tcga_nsclc|experiments/runs)/`), a leading
`\.{1,2}/` relative-parent alternative, `file://`, `\$HOME`/`%\w+%`, and `~[A-Za-z0-9._-]*/`. Extend
`experiments/tests/test_privacy_spikelib_parity.py` SAMPLES with each shape so drift is recorded.

### WR-03: The scanner fails open on unsupported container types

**File:** `src/ai/wsi_ai/privacy.py:161-182`
**Issue:** `walk` descends only into `str`, `dict`, `list` and `tuple`; "other scalars are ignored". Executed:
a `MappingProxyType`, a `set`, a `frozenset`, `bytes`, a generator and a bytes dict key containing a barcode all give
`[]` from both `scan_public_payload` and `scan_committed_json`. `tcga_nsclc.PROJECT_TO_CLASS` and
`MORPHOLOGY_ALLOWLIST` are already `MappingProxyType` / `frozenset`, so such values exist in this codebase. A
leak-scanner that reports "clean" for data it did not inspect is a false assurance for exactly the DATA-06 control.
**Fix:** Walk `collections.abc.Mapping` and `Set`/`Sequence` (non-str, non-bytes), decode `bytes` (or flag it), and
raise `TypeError` for any other non-scalar type instead of ignoring it:
```python
elif isinstance(node, Mapping): ...
elif isinstance(node, (list, tuple, set, frozenset)): ...
elif isinstance(node, (bytes, bytearray)): found.add((pointer, "PATH_LIKE")) if ... else scan node.decode("utf-8", "replace")
elif node is None or isinstance(node, (bool, int, float)): pass
else: raise TypeError(f"unscannable payload type {type(node).__name__}")
```

### WR-04: CLI stdout prints GDC file UUIDs, contradicting D-57, AGENTS.md and the runbook

**File:** `experiments/datasets/tcga_nsclc/download.py:236-238, 270-287` (docstring line 25 says "counts and GDC file ids")
**Issue:** `fetch --dry-run` emits `planned_ids` (every UUID to be fetched) and `prune` emits `planned` / `moved` lists
of GDC UUIDs. `AGENTS.md` ("CLI output ... carry counts, `slide_id` and `patient_key`"),
`docs/dataset-tcga-nsclc.md:331-334` and the other three CLIs' docstrings ("never a GDC UUID") say the opposite, and
`test_tcga_nsclc_download_cli.py:239-242,252,304-309` asserts only "no barcode, no `.svs`", so the test locks the
violation in. A pasted dry-run or prune output is a way for the GDC ids (the file identity) to reach an issue,
a chat or a doc.
**Fix:** Emit counts, and `slide_id` (`compute_slide_id(slide_ref_for(id, name))`) instead of the UUID, or decide that
file ids are allowed in stdout and change D-57 / AGENTS.md / the runbook accordingly. Either way make
`_assert_clean` in the download CLI test also reject `privacy.GDC_UUID`.

### WR-05: `_pick_test_sites` reports `E_TEST_UNREACHABLE` for feasible instances; under `auto` this silently changes the policy

**File:** `src/ai/wsi_ai/datasets/selection.py:915-934` (consumer: 1200-1205, `_BALANCE_FALLBACK_CODES` 611)
**Issue:** The picker takes only sites whose pair count equals the cap, then at most one "fill" site whose count equals
the remainder. It is not a subset-sum search, but the error text claims "no set of whole institutions sums to N".
Executed: sites `{cap1..cap4: 3, two: 2, one: 1, x: 1, y: 2}` (a valid 15-pair test set exists: four 3s + 2 + 1)
raises `E_TEST_UNREACHABLE`. With `--mag-policy auto` that error triggers the fallback to `40x_only`, i.e. a magnification
policy change (and loss of 20x slides) caused by an incomplete search, not by infeasibility. It did not trigger on the
real DR46 draw (five cap-3 sites exist), so the committed cohort is unaffected. If D-24 deliberately restricts the
picker, the message and the `auto` rule text should say so.
**Fix:** Either search exactly (small DP over `a_s.values()` with hash-rank tie-break) or reword the error to "no
cap-sized sites plus at most one remainder site sum to N" and document the restriction in D-24 / ADR-35.

### WR-06: Annotation classifier lets a "keep" name prefix override an exclusion term (fail-open)

**File:** `src/ai/wsi_ai/datasets/tcga_nsclc.py:432-441`
**Issue:** The order is exclude-names, keep-names (whole-word prefix), then exclude-terms. Executed:
`"General consent withdrawn"`, `"Prior malignancy qc failed"`, `"BCR notification identity unknown"` and
`"Item is noncanonical tumor type incorrect"` all return `keep`. The docstring and the runbook (line 385-386) promise
that "consent withdrawal and pathology/identity/QC problems never depend on a spelling reconciliation". All 17 DR46
categories are classified, so today nothing is mis-kept, but a future release with a longer spelling of a kept
category would silently keep a consent-withdrawn or identity-problem patient, which is the failure D-11 exists to
prevent.
**Fix:** Check `ANNOTATION_EXCLUDE_TERMS` before the keep-prefix match, or match keep names by equality only (keep the
prefix match for exclude names, where over-matching is the safe direction).

### WR-07: Three documents contradict the final Phase 6 state

**File:** `docs/dataset-tcga-nsclc.md:12-33, 59, 133, 292-294, 317-319`; `experiments/README.md:12-16`
**Issue:** After plan 06-22 `AGENTS.md` and `docs/TODO.md:165-199` record 150 slides downloaded, MD5-verified,
QC-passed, `qc_final_v1.json` complete, cohort id `coh_753356f030c51ef1`, spike slides pruned. The runbook still says
"Full download **pending**", "Slide QC ... **pending**", "nothing states a QC-passed slide count", "Steps 1 to 5 are
done", cites cohort id `coh_992be6e06681e0e7` (not the committed YAML's `coh_753356f0...`, which is the post-replacement
cohort) and says the two spike slides "currently" sit in `slides/`. `experiments/README.md` says the slides "are not
downloaded or quality-checked yet". The runbook is declared "the single runbook" and is linked from README,
DEV_GUIDE and ARCHITECTURE, so a reader following it will believe the cohort is unfinished and may redraw (the
runbook itself warns a redraw invalidates the cohort).
**Fix:** Update the runbook overview table, the "real v1 draw" paragraph (final cohort id, one replacement, final
reserve counts), step 7-14 status, the prune note and the `experiments/README.md` banner to the 06-22 state; add a
test that the cohort id in the runbook equals the committed YAML's `dataset.cohort_id`.

### WR-08: Registry logs the TCGA file name and the full path on a stat error

**File:** `src/backend/app/services/slide_registry.py:87-89`
**Issue:** `logger.warning("Cannot stat %s: %s", path.name, exc)` writes the slide file name (a TCGA barcode plus the
GDC UUID for every cohort slide) and, through `OSError.__str__`, the absolute path into the server log. The project
rule is "TCGA names/paths never exposed"; the redaction tests cover API bodies only, and `main.py` configures
`basicConfig(level=INFO)` to stdout. The path is also redundant: the slide has a `slide_id`.
**Fix:**
```python
logger.warning("Cannot stat a slide file (%s)", type(exc).__name__)
```
(or compute `compute_slide_id` for the relative path and log that).

### WR-09: Environment-dependent and time-bomb tests

**File:** `src/ai/tests/test_datasets_docs.py:159-168`; `src/ai/tests/test_datasets_selection.py:1503-1507`;
`experiments/tests/test_privacy_spikelib_parity.py:24-36, 81-84`
**Issue:** (1) `test_phase6_adr_is_numbered_one_above_the_previous...` asserts `adr_number == max(numbers)`, so it fails
the moment any later phase adds ADR-36; it is a landing-time check living in the permanent suite. (2)
`test_outputs_contain_no_timestamps_or_abs_paths` requires that `socket.gethostname()` and `str(Path.home())` do not
occur as substrings of any output: a host named `lab`, `data` or `box` (substrings of `labels/`, `data/raw`, ...) or
`HOME=/` fails it on a correct build. (3) The parity module calls `getpass.getuser()` and `socket.gethostname()` at
import time; `getuser()` raises in a container whose UID has no passwd entry, which turns a collection error into a
whole-module failure, and a hostname such as `a.csv`-like or `tcga_nsclc` would flip the "privacy: not flagged" row.
**Fix:** (1) Drop the `== max(numbers)` clause (keep `count == 1` and `adr_number - 1 in numbers`). (2) Only assert on
needles of length >= 6 that are not substrings of the fixed output vocabulary, or compare whole path tokens. (3) Wrap
`getuser()` in `try/except (KeyError, OSError)` and skip those samples.

### WR-10: `is_valid_slide_id` accepts a trailing newline

**File:** `src/ai/wsi_ai/slide_identity.py:24, 43`
**Issue:** `SLIDE_ID_PATTERN.match` with a `$` anchor accepts `"slide_0123456789abcdef\n"` (executed: returns `True`).
Callers that rely on it as a validator are `read_manual_review` and `read_contact_sheet_index` (cells are stripped, so
safe), `_record_from_object` (JSON string, can carry `\n`) and `resolve_failure_target` (a `--slide-id` argument). The
mismatch is harmless today (the lookup then finds no row), but a validator that passes a value which later becomes a
CSV cell or a file key is a latent hazard, and `selection._check_identity_and_fields` already uses `fullmatch` for the
same pattern.
**Fix:** `return SLIDE_ID_PATTERN.fullmatch(slide_id) is not None` (and use `\Z` or `fullmatch` in the pattern's other
users).

## Info

### IN-01: CSV formula injection through free-text cells (orchestrator item 3, deferred to `/gsd-secure-phase`)

**File:** `experiments/datasets/tcga_nsclc/qc_slides.py:336-337`; `src/ai/wsi_ai/datasets/replacement.py:284-308`;
`src/ai/wsi_ai/datasets/cohort_io.py:139-166`; `src/ai/wsi_ai/datasets/download.py:558-570`
**Issue:** `_clean_detail` removes control characters and caps length but not a leading `=`, `+`, `-`, `@` (or tab/CR
before them). The value lands in `external_failures.csv` and `qc_failures.csv`. Two further sinks the plan did not list:
`_logs/download_failures.csv` takes a 4xx `message` from the GDC (scrubbed of identifiers, not of a leading `=`), and
`manual_review.csv` is created for a human to open in a spreadsheet (its `detail` column is reviewer-owned, so only
the template is ours). Exposure: an operator or Phase 7 supplies the text and the files are git-ignored, so this is
low.
**Fix:** In `csv_bytes`, for string cells in free-text columns, prefix `'` when the first character is one of
`=+-@\t\r`; or reject such a `--detail` in `_clean_detail`. Keep numeric cells untouched (negative floats are legitimate).

### IN-02: `auto` also falls back on `E_INVARIANT`

**File:** `src/ai/wsi_ai/datasets/selection.py:611, 1200-1205`
**Issue:** `E_INVARIANT` is in `_BALANCE_FALLBACK_CODES`, so a genuine bug in the balance draw (an invariant violation)
is converted into a quiet switch to `40x_only` with `fallback_reason: "E_INVARIANT"` in the summary, instead of an
exit-3 integrity stop. It is recorded, and the text is ratified (D-19), but it trades bug visibility for availability.
**Fix:** Keep the fallback only for `E_FRAME_TOO_SMALL` / `E_TEST_UNREACHABLE`, or print the fallback reason on stderr
as a warning when it is `E_INVARIANT`.

### IN-03: `Content-MD5` is compared as lowercase hex

**File:** `src/ai/wsi_ai/datasets/download.py:358-360`
**Issue:** RFC 1864 defines `Content-MD5` as base64. The code treats any header that is not the lowercase-hex digest as
`E_METADATA_DRIFT`, which deletes the `.part` and aborts the file with exit 3. The synthetic server also sends hex, so
tests cannot detect the difference. The real run succeeded on 150 slides, so the live GDC evidently omits or hex-encodes
it; the assumption is simply unrecorded.
**Fix:** Accept either form (`hex == md5 or base64.b64decode(h).hex() == md5`) and record the observed GDC behaviour in
the ADR or the module docstring.

### IN-04: Failure rows are not normalised or cross-checked

**File:** `src/ai/wsi_ai/datasets/replacement.py:76-86, 435-437`
**Issue:** `FailureRow` accepts an upper-case UUID (`GDC_UUID` is case-insensitive) and does not lowercase it, so a
hand-edited `external_failures.csv` row for `ABCD...` never matches the lower-case `gdc_file_id` of a selected row and is
only counted in `failures_ignored`. The `patient_id` of a failure is also never compared with the patient of the
selected row it names. `--detail` is not run through `privacy` (a pasted barcode stays in `qc_failures.csv`, which is
under `data/raw`, so the rule is not broken).
**Fix:** `object.__setattr__(self, "gdc_file_id", self.gdc_file_id.lower())` in `__post_init__`; in
`apply_qc_replacements` warn when `failure.patient_id != row.patient_id`.

### IN-05: One unexpected exception aborts the whole QC run and cannot be skipped

**File:** `src/ai/wsi_ai/datasets/slide_qc.py:376-380`; `src/ai/wsi_ai/datasets/slide_qc.py:1115-1124`
**Issue:** The inner `except` catches only `OpenSlideError` and `OSError`. A `ValueError`, `cv2.error` or
`PIL.Image.DecompressionBombError` from `read_thumbnail` / `detect_tissue` / `generate_patch_grid` (other than the two
Phase 4 typed errors) escapes `run_qc` and, with `--only-new`, reproduces on every rerun because no record was written.
This follows the "engineering failures are fixed, not replaced" rule, but it leaves the operator without a way to
record the slide as failing.
**Fix:** Catch `Exception` around the estimate, record `X_QC_OPEN` with `type(exc).__name__` as the detail, and let
`KeyboardInterrupt` / `MemoryError` propagate; or document the rule in the CLI help.

### IN-06: `WSI_GDC_API_URL` is documented only in the runbook

**File:** `docs/DEV_GUIDE.md:60-100`
**Issue:** The one environment variable Phase 6 adds is absent from both DEV_GUIDE environment tables
(`WSI_*` and "Paths and environment"); only `docs/dataset-tcga-nsclc.md:339` mentions it. It also changes the host the
downloader contacts (https required, plain http only for loopback; enforced in `gdc._checked_base_url`).
**Fix:** Add a row `WSI_GDC_API_URL | https://api.gdc.cancer.gov | GDC base URL for the cohort CLIs (https, or http on loopback only)`.

---

_Reviewed: 2026-10-15_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
