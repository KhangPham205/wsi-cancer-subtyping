---
source_id: cdc_lung_cancer_treatment
licence_id: LicenseRef-CDC-public-domain
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the CDC agency-materials policy (checked 2026-09-28)."
images_excluded: true
third_party_tables: []
dosage_scan_count: null
intents:
  - testing-ihc-molecular
  - treatment-overview
second_approval_required: true
drafted_by: claude-assisted
---

# Review: cdc_lung_cancer_treatment

CDC page Treatment of Lung Cancer (about 500 words). Page updated 2026-05-12.
Language en, audience patient, jurisdiction US. Acquisition is manual (browser
save) because CDC returned HTTP 403 to scripted requests on 2026-09-28.

## Licence evidence

Licence `LicenseRef-CDC-public-domain`, verified 2026-09-28 at the CDC
agency-materials page:

> Most CDC public health information is public domain; credit Source: CDC and note the material is available at no charge on the agency website.

URL: https://www.cdc.gov/other/agencymaterials.html

Attribution carries the no-endorsement statement from the registry entry, and
the page is displayed verbatim only (`display_translation: false`).

## Section rationale

Included: modality names, the oncologist and second-opinion passages, and the
molecular-testing paragraph. The page was verified to name no drugs and no
doses, which keeps intent 5 deliberately thin. Excluded: the complementary and
alternative medicine section (off-topic).

## Jurisdiction notes

US source. Modality names are general; no jurisdiction-specific exclusion.

## Checks

- Images and figures excluded.
- `dosage_scan_count` is null until the 11-02 dry-run normalisation fills it in.
- Manual acquisition needs a supervisor second approval (recorded in
  `reviews/approvals/` on explicit instruction, 11-28).
- HTML selectors stay unset until the dry run confirms them.
