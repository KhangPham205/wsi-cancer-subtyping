---
source_id: nci_cancer_staging
licence_id: LicenseRef-NCI-free-of-copyright
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the NCI reuse policy (checked 2026-09-28)."
images_excluded: true
third_party_tables: []
dosage_scan_count: 0
intents:
  - confirmation-next-steps
  - terminology
second_approval_required: false
drafted_by: claude-assisted
---

# Review: nci_cancer_staging

NCI page Cancer Staging (about 1,110 words). Page reviewed 2022-10-14.
Language en, audience patient, jurisdiction US.

## Licence evidence

Licence `LicenseRef-NCI-free-of-copyright`, verified 2026-09-28 at the NCI
copyright and reuse page:

> Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission.

URL: https://www.cancer.gov/policies/copyright-reuse

## Section rationale

Included: what staging is and how it is determined (general, never the
patient's own stage). Excluded: treatment mentions (treatment_regimen).
Section headings are verified by the 11-29 dry run (0 unknown headings, 0 unmatched includes).

## Jurisdiction notes

US source. The included material is general staging method, so no
jurisdiction-specific exclusion.

## Checks

- Images and figures excluded.
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: changed upstream (sha_changed; likely template churn — `sources diff` + re-review decision pending student); no retraction or correction notice.
