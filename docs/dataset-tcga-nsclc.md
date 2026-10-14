# TCGA-NSCLC cohort (LUAD vs LUSC): dataset runbook

> **Scope.** This is the runbook for the TCGA-NSCLC cohort of milestone v1.0. It currently holds the first two
> sections (the real metadata freeze with its counts, and the annotation and institution reconciliation that
> defines which patients are eligible). Plan 06-20 completes it (commands, policy, throughput, acknowledgement).
> Nothing is drawn or downloaded by the steps recorded here. The document carries counts and category names only:
> no TCGA barcode, GDC UUID or slide file name appears in it (D-57); examples elsewhere use placeholders such as
> `<gdc_file_id>` and `<file_name>`.

## Frozen release and expected vs actual counts

The metadata was frozen from the live GDC API with `build_selection.py freeze` and the frame was rebuilt offline
with `build_selection.py frame` (D-06, D-07, D-13). Everything below is read from
`data/raw/tcga_nsclc/metadata/freeze_v1.json`, the frame output and `manifest/frame_v1.csv` (all git-ignored).

| Item | Value |
|---|---|
| GDC data release | 46.0 (DR46), the release the plan expected; no `--accept-release` was needed and there is no release drift |
| GDC API tag / release date | 8.5.0 / 2026-08-10 |
| dbGaP accession | phs000178 |
| Retrieved at | 2026-10-14T11:41:06Z |
| Frozen metadata | 1,053 files, 956 cases, 626 annotations, 2 projects (TCGA-LUAD, TCGA-LUSC), 1,053 manifest rows |
| Integrity | `freeze_v1.json` records a sha256 for every metadata file; `load_frozen_metadata` re-verifies them and succeeds |

Counts are files unless the unit says "patients". The expectation column is the RESEARCH simulation of the D-09 to D-13
rules on the live DR46 metadata ("Verified DR46 expectations").

| Quantity | RESEARCH expectation | Actual | Difference and explanation |
|---|---|---|---|
| Pool | 1,053 files / 956 patients | 1,053 files / 956 patients | none |
| `X_SAMPLE_TYPE` | 1 file | 1 file (1 patient) | none |
| `X_METASTASIS_MIMIC` | 6 files (3 patients) | 6 files (3 patients) | none; the frame is built with the mimic exclusion on (the default) |
| `X_ANNOT` | 47 patients | 47 patients (59 files) | none; the 59 files belong to those 47 patients (a patient can hold more than one DX slide) |
| `X_EXTRA_SLIDE` | 81 files | 81 files (27 patients) | none; extra DX slides of kept patients, the chosen slide per patient is deterministic (D-12) |
| Eligible patients before the site filter | 906 (453 LUAD / 453 LUSC) | 906 (453 LUAD / 453 LUSC) | none |
| Institutions | 39 total, 28 dual-class | 39 total, 28 dual-class | none; 42 raw names resolve to 39 sites (see the institution section below) |
| `X_SITE_SINGLE_CLASS` | not listed separately | 114 patients at 11 single-class institutions | the difference 906 - 114 gives the frame; these are sites with eligible patients of only one class, which cannot sit on both sides of a site-disjoint test split (D-13) |
| Frame rows | 792 (425 LUAD / 367 LUSC) | 792 (425 LUAD / 367 LUSC) | none; the 794/427 figure quoted in CONTEXT is the pre-mimic number |

Exclusion accounting (frame stage): 1,053 files - 261 excluded files (`X_SAMPLE_TYPE` 1, `X_METASTASIS_MIMIC` 6,
`X_ANNOT` 59, `X_EXTRA_SLIDE` 81, `X_SITE_SINGLE_CLASS` 114) = 792 frame rows, one per patient.

Every actual count equals the RESEARCH expectation, so no explanation of a difference is needed and no code was
changed by this reconciliation.

## Annotation and institution reconciliation

### Annotation categories (D-11)

Rules (`wsi_ai.datasets.tcga_nsclc`: `ANNOTATION_EXCLUDE`, `ANNOTATION_KEEP`, `ANNOTATION_EXCLUDE_TERMS`,
`classify_annotation`): a GDC classification of "Redaction" excludes; otherwise the whole normalised category
(whitespace-collapsed, casefolded) is looked up in `ANNOTATION_EXCLUDE` then `ANNOTATION_KEEP`; a category in
neither set that contains a consent, identity, pathology or QC term excludes; anything else is unknown and stops the
builder (`E_UNKNOWN_ANNOTATION_CATEGORY`, fail closed). Matching is never by substring, so "unacceptable" is never
read as "acceptable". The rule applies per patient. `Item flagged DNU` and `Biospecimen identity unknown` do not occur
in DR46 and stay in the exclude set for future releases.

All 17 DR46 categories were already classified by the pre-seeded sets: the frame ran without an unknown category and
no category was added by the executor. The patients column counts patients holding at least one annotation of the
category (a patient can hold several, so the column does not sum to the 47 patients excluded).

| Category (GDC) | GDC classification | Action | Rule | Rationale | Patients |
|---|---|---|---|---|---|
| BCR Notification | Notification | keep | `keep:bcr_notification` | administrative notice from the biospecimen core; no effect on the label | 2 |
| Case submitted is found to be a recurrence after submission | Notification | exclude | `exclude:case_submitted_is_found_to_be_a_recurrence_after_submission` | the tissue may not be the untreated primary tumour | 1 |
| Duplicate case | Redaction | exclude | `classification:redaction` | GDC redacted the case; identity problem | 1 |
| General | Observation | keep | `keep:general` | free-form observation; recorded in `annotation_flags` only | 3 |
| Genotype mismatch | Redaction | exclude | `classification:redaction` | specimen identity cannot be trusted | 6 |
| History of acceptable prior treatment related to a prior/other malignancy | Notification | keep | `keep:history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy` | GDC marks the prior treatment acceptable for the study; flagged | 14 |
| History of unacceptable prior treatment related to a prior/other malignancy | Notification | exclude | `exclude:history_of_unacceptable_prior_treatment_related_to_a_prior_other_malignancy` | prior therapy can alter tumour morphology; the exact opposite of the previous row | 20 |
| Item does not meet study protocol | Notification | exclude | `exclude:item_does_not_meet_study_protocol` | outside the TCGA protocol | 1 |
| Item is noncanonical | Notification | keep | `keep:item_is_noncanonical` | applies to a large share of cases and records a non-standard handling, not a diagnosis problem; flagged | 433 |
| Item may not meet study protocol | Observation | exclude | `exclude:item_may_not_meet_study_protocol` | protocol doubt; conservative exclusion | 1 |
| Molecular analysis outside specification | Notification | keep | `keep:molecular_analysis_outside_specification` | concerns the molecular assay, not the slide label; flagged | 1 |
| Neoadjuvant therapy | Notification | exclude | `exclude:neoadjuvant_therapy` | treatment before resection changes the histology | 9 |
| Prior malignancy | Notification | keep | `keep:prior_malignancy` | information only; the case still carries its GDC project label; flagged | 98 |
| Qualification metrics changed | Notification | keep | `keep:qualification_metrics_changed` | administrative; flagged | 3 |
| Sample compromised | Notification | exclude | `exclude:sample_compromised` | specimen integrity | 1 |
| Synchronous malignancy | Notification | exclude | `exclude:synchronous_malignancy` | a second primary makes the subtype label ambiguous | 21 |
| Tumor tissue origin incorrect | Redaction | exclude | `classification:redaction` | wrong tissue; identity problem | 1 |

Summary: 10 categories exclude, 7 keep. 47 patients are excluded by annotations (59 files); the remaining
annotations are only recorded in `annotation_flags`.

### Institutions (D-14, D-15)

Equality is `canonical_key` (NFKC, casefold, `&` to `and`, "saint" to "st", trailing `(ACRONYM)` stripped,
punctuation dropped), then `INSTITUTION_ALIASES`; `KEEP_DISTINCT` names are never merged. 42 raw names resolve to
40 keys by the rules and to 39 sites after the Fox Chase alias. A site is kept in the frame only when it has at least
one eligible patient of each class (D-13).

| Site | Raw names | How they merge | Rationale |
|---|---|---|---|
| Fox Chase Cancer Center | `Fox Chase`, `Fox Chase Cancer Center` | alias `Fox Chase` -> `Fox Chase Cancer Center` (mandatory) | one institution spelled two ways; without the alias the two spellings would be two single-class sites (RESEARCH: LUAD-only under one spelling, LUSC-only under the other) and both would drop out of the frame; merged it has 11 LUAD / 13 LUSC eligible patients |
| Ontario Institute for Cancer Research | `Ontario Institute for Cancer Research`, `Ontario Institute for Cancer Research (OICR)` | trailing-acronym rule | same institution; the acronym is a suffix |
| St Joseph's Medical Center (MD) | `St Joseph's Medical Center (MD)`, `St. Joseph's Medical Center (MD)` | punctuation rule | same institution; a punctuation variant |
| Ontario Institute for Cancer Research (OICR)/Ottawa | itself (kept separate by default) | not merged | the Ottawa campus is a distinct GDC submitter string (3 LUAD / 1 LUSC); the acronym rule does not strip it. Keeping it separate preserves the 39 / 28 counts. Merging it into OICR would give 38 / 27 institutions and the same 792 frame rows, because both sites are already dual-class (RESEARCH A3, Open Question 1). **This is the user's decision.** |
| Mayo Clinic - Rochester and Washington University - Mayo Clinic | not merged | `KEEP_DISTINCT` | different submitters (Mayo Clinic - Rochester has 0 LUAD / 36 LUSC, Washington University - Mayo Clinic has 18 LUAD / 0 LUSC); both are single-class and leave the frame |

Eligible patients per site (before the site filter; D = dual-class):

| Site | LUAD | LUSC | D |  | Site | LUAD | LUSC | D |
|---|---|---|---|---|---|---|---|---|
| ABS - IUPUI | 2 | 3 | yes | | Roswell Park | 8 | 19 | yes |
| ABS - Lahey Clinic | 5 | 0 | no | | St Joseph's Medical Center (MD) | 8 | 7 | yes |
| Albert Einstein Medical Center | 1 | 1 | yes | | Thoraxklinik at University Hospital Heidelberg | 9 | 5 | yes |
| Asterand | 34 | 50 | yes | | UNC | 8 | 4 | yes |
| BLN - Baylor | 3 | 0 | no | | University of Kansas | 0 | 1 | no |
| Candler | 7 | 2 | yes | | University of Miami | 4 | 5 | yes |
| CHI-Penrose Colorado | 1 | 0 | no | | University of Minnesota | 0 | 1 | no |
| Christiana Healthcare | 43 | 20 | yes | | University of Pittsburgh | 17 | 13 | yes |
| Cureline | 4 | 13 | yes | | Washington University - Alabama | 6 | 14 | yes |
| Fox Chase Cancer Center | 11 | 13 | yes | | Washington University - CALGB | 1 | 5 | yes |
| Gundersen Lutheran Health System | 2 | 2 | yes | | Washington University - CHUV | 0 | 16 | no |
| ILSBio | 2 | 2 | yes | | Washington University - Cleveland Clinic | 15 | 6 | yes |
| Indivumed | 32 | 38 | yes | | Washington University - Emory | 10 | 8 | yes |
| International Genomics Consortium | 87 | 41 | yes | | Washington University - Mayo Clinic | 18 | 0 | no |
| Johns Hopkins | 27 | 15 | yes | | Washington University - NYU | 22 | 5 | yes |
| Mary Bird Perkins Cancer Center - Our Lady of the Lake | 1 | 0 | no | | Washington University - Rush University | 9 | 4 | yes |
| Mayo Clinic - Rochester | 0 | 36 | no | | Washington University - St. Louis | 7 | 5 | yes |
| MSKCC | 0 | 17 | no | | Ontario Institute for Cancer Research | 16 | 24 | yes |
| Prince Charles Hospital | 30 | 42 | yes | | Ontario Institute for Cancer Research (OICR)/Ottawa | 3 | 1 | yes |
| Princess Margaret Hospital (Canada) | 0 | 15 | no | | | | | |

Totals: 39 sites, 28 dual-class, 11 single-class (114 patients dropped by `X_SITE_SINGLE_CLASS`).
The Fox Chase and OICR rows show the merged counts of their raw spellings.

### Sign-off

The classification table, the Fox Chase alias and the OICR/Ottawa choice above were presented to the user before any
draw (D-11) with the options `approve` (as written, OICR/Ottawa separate), `approve-merge-ottawa` and `revise`.
The user approved them as written: the categories and merges stand, OICR/Ottawa stays a separate site, and the
counts stay at 39 institutions, 28 dual-class and 792 frame rows. No alias or classification changed.

User sign-off: approve, 2026-10-14

## Acknowledgement and citation

These three texts are the only copy of the wording: they live in `wsi_ai.datasets.tcga_nsclc`
(`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`, `attribution_text`) and the generated task YAML carries them. The README and
this runbook contain them verbatim, and `src/ai/tests/test_datasets_docs.py` compares them with the constants. The Phase
10 "About data" screen and the Phase 15 PDF render them by import, never by copy (R-39, D-58).

> The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

GDC citation:

> Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.

Attribution for the frozen release and dbGaP accession:

> Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release 46.0 (dbGaP phs000178).

GDC open-access obligations: do not attempt to identify any individual research participant, and acknowledge the dataset
in every presentation, report or publication that uses it.
