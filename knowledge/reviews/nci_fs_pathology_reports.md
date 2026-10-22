---
source_id: nci_fs_pathology_reports
licence_id: LicenseRef-NCI-free-of-copyright
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the NCI reuse policy (checked 2026-09-28)."
images_excluded: true
third_party_tables: []
dosage_scan_count: 0
intents:
  - confirmation-next-steps
  - testing-ihc-molecular
  - specialists-mdt
second_approval_required: false
drafted_by: claude-assisted
---

# Review: nci_fs_pathology_reports

NCI fact sheet Surgical Pathology Reports (about 2,242 words). Page reviewed
2022-08-08. Language en, audience patient, jurisdiction US.

## Licence evidence

Licence `LicenseRef-NCI-free-of-copyright`, verified 2026-09-28 at the NCI
copyright and reuse page:

> Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission.

URL: https://www.cancer.gov/policies/copyright-reuse

## Section rationale

Included: the pathology-report Q-and-A (how tissue is obtained and examined,
gross and microscopic findings, the diagnosis, molecular results) and the
second-opinion passage. These cover the confirmation, testing and MDT intents.

Excluded: treatment mentions (treatment_regimen) only; the page is otherwise
fully in scope. Section headings are verified by the 11-29 dry run (0 unknown headings, 0 unmatched includes); the
match rules are refined there.

## Jurisdiction notes

US source. The included material is general pathology workflow, so no
jurisdiction-specific exclusion.

## Checks

- Images and figures excluded.
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: changed upstream (sha_changed; likely template churn — `sources diff` + re-review decision pending student); no retraction or correction notice.
