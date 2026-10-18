---
source_id: nci_pdq_nsclc_treatment_patient
licence_id: LicenseRef-NCI-free-of-copyright
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the NCI reuse policy (checked 2026-09-28); the PDQ trademark rule applies."
images_excluded: true
third_party_tables: []
dosage_scan_count: null
intents:
  - subtype-explanation
  - confirmation-next-steps
  - urgent-symptoms
second_approval_required: false
drafted_by: claude-assisted
---

# Review: nci_pdq_nsclc_treatment_patient

NCI PDQ Non-Small Cell Lung Cancer Treatment, Patient version (PMID 26389355).
Page updated 2025-05-16. Language en, audience patient, jurisdiction US.

## Licence evidence

Licence `LicenseRef-NCI-free-of-copyright`, verified 2026-09-28 at the NCI
copyright and reuse page:

> Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission.

URL: https://www.cancer.gov/policies/copyright-reuse

The PDQ trademark rule applies:

> PDQ is a registered trademark. Although the content of PDQ documents can be used freely as text, it cannot be identified as an NCI PDQ cancer information summary unless it is presented in its entirety and is regularly updated.

The UI labels excerpts as excerpts, never as the PDQ summary, and shows the
preferred citation with the credit line. A VI view also shows the NCI
non-endorsement statement from the registry entry.

## Section rationale

Included: General Information key points (NSCLC types, smoking risk factor,
signs and symptoms, lung tests, biopsy, spread tests, second opinion). These
cover the subtype-explanation, confirmation and urgent-symptom intents in plain
patient language.

Excluded: prognosis, Stages (stage definitions invite stage speculation), the
Treatment Option Overview (drug list) and all treatment sections (dosage and
regimens), plus the About boilerplate.

## Jurisdiction notes

US source. The included key points are general and jurisdiction-neutral.

## Checks

- Images and figures excluded.
- `dosage_scan_count` is null until the 11-02 dry-run normalisation fills it in.
- HTML selectors stay unset until the dry run confirms them.
