---
source_id: nci_dictionary_terms
licence_id: LicenseRef-NCI-free-of-copyright
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the NCI reuse policy (checked 2026-09-28). The glossary API is keyless and documented at the NCI glossary-api repository."
images_excluded: true
third_party_tables: []
dosage_scan_count: 0
intents:
  - specialists-mdt
  - terminology
second_approval_required: false
drafted_by: claude-assisted
---

# Review: nci_dictionary_terms

NCI Dictionary of Cancer Terms via the keyless glossary API (Patient, en).
31 curated terms verified to exist on 2026-09-28 (subtypes, tests and lab,
procedures, people and care, staging and other). Language en, audience patient,
jurisdiction US.

## Licence evidence

Licence `LicenseRef-NCI-free-of-copyright`, verified 2026-09-28 at the NCI
copyright and reuse page:

> Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission.

URL: https://www.cancer.gov/policies/copyright-reuse

API source: https://github.com/NCIOCPL/glossary-api (pushed 2026-07-22).
Example verified term: id 46216 is adenocarcinoma.

## Section rationale

One chunk per term (`evidence_type: terminology`), exempt from the chunker
minimum. The include rule covers the dictionary root and its descendant term
sections. TTF-1, napsin and formalin were not found in the dictionary, so FFPE
and related terms live in the project glossary instead.

## Jurisdiction notes

US source. Term definitions are jurisdiction-neutral.

## Checks

- No images or tables in API term payloads.
- `dosage_scan_count` filled by the 11-29 dry run: the count is zero (definitions carry no dosage).
- Fetch uses retries with back-off; the API timed out intermittently on 2026-09-28.
- `sources check --all` 2026-10-20: unchanged (same_sha); no retraction or correction notice.
