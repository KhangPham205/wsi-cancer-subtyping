---
source_id: nci_pdq_nsclc_treatment_hp
licence_id: LicenseRef-NCI-free-of-copyright
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the NCI reuse policy (checked 2026-09-28); the PDQ trademark rule applies."
images_excluded: true
third_party_tables:
  - "AJCC TNM tables 1-4 (reprinted with permission, excluded)"
dosage_scan_count: 869
intents:
  - subtype-explanation
  - confirmation-next-steps
  - testing-ihc-molecular
second_approval_required: false
drafted_by: claude-assisted
---

# Review: nci_pdq_nsclc_treatment_hp

NCI PDQ Non-Small Cell Lung Cancer Treatment, Health Professional version
(PMID 26389304; Bookshelf NBK65865). Page updated 2025-05-15. Language en,
audience health_professional, jurisdiction US.

## Licence evidence

Licence `LicenseRef-NCI-free-of-copyright`, verified 2026-09-28 at the NCI
copyright and reuse page:

> Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission.

URL: https://www.cancer.gov/policies/copyright-reuse

The PDQ trademark rule applies to how the text is labelled:

> PDQ is a registered trademark. Although the content of PDQ documents can be used freely as text, it cannot be identified as an NCI PDQ cancer information summary unless it is presented in its entirety and is regularly updated.

The UI labels excerpts from this source as excerpts, never as the PDQ summary,
and shows the preferred citation with the credit line. A VI view also shows the
NCI non-endorsement statement from the registry entry.

## Section rationale

Included: General Information (Pathogenesis, Risk Factors, Clinical
Presentation, Diagnosis), the Squamous cell carcinoma and Adenocarcinoma tumour
types plus Molecular Features, and General Staging Evaluation. These cover the
subtype-explanation, confirmation and testing intents without treatment detail.

Excluded: Incidence and Mortality, Prognostic Factors, Screening, Anatomy
(off-topic for screening support); large cell, neuroendocrine and sarcomatoid
types (off-label); the AJCC TNM tables (third-party copyright, reprinted with
permission); the Revised International Staging text; all treatment sections and
the Treatment Option Overview (dosage and regimens); Current Clinical Trials
blocks; About and Latest Updates boilerplate; figures and reference lists.

## Jurisdiction notes

US source. Practice descriptions are general pathology and staging work-up, so
no jurisdiction-specific exclusion beyond the treatment sections.

## Checks

- Images and figures excluded (PDQ images are permission-only).
- Third-party tables excluded (AJCC tables 1-4).
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: changed upstream (sha_changed; likely template churn — `sources diff` + re-review decision pending student); no retraction or correction notice.
