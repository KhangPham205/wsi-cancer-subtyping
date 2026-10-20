---
source_id: cdc_lung_cancer_basics
licence_id: LicenseRef-CDC-public-domain
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM prohibition found in the CDC agency-materials policy (checked 2026-09-28)."
images_excluded: true
third_party_tables: []
dosage_scan_count: 0
intents:
  - subtype-explanation
second_approval_required: true
drafted_by: claude-assisted
---

# Review: cdc_lung_cancer_basics

CDC page Lung Cancer Basics (about 400 words). Page updated 2026-05-12.
Language en, audience patient, jurisdiction US. Acquisition is manual (browser
save) because CDC returned HTTP 403 to scripted requests on 2026-09-28.

## Licence evidence

Licence `LicenseRef-CDC-public-domain`, verified 2026-09-28 at the CDC
agency-materials page:

> Most CDC public health information is public domain; credit Source: CDC and note the material is available at no charge on the agency website.

URL: https://www.cdc.gov/other/agencymaterials.html

Attribution carries the no-endorsement statement from the registry entry, and
the page is displayed verbatim only (`display_translation: false`).

## Acquisition

Method `manual`: the student (HungPham-VNU) saved the page in a browser
("Save page as, HTML only") on 2026-10-19 from https://www.cdc.gov/lung-cancer/about/index.html ;
the saved file's canonical link names the same URL and the file is the article, not a bot page.
Pinned 2026-10-19T07:55:08Z as `page.html` (53014 bytes), sha256 `f05f2eaa81c96f58…`. The page's
`cdc:last_updated` meta is May 12, 2026, matching `source_version` 2026-05-12.

## Section rationale

Included: the NSCLC type descriptions (adenocarcinoma in mucus-making alveolar
cells; squamous cell carcinoma in the flat cells lining the large airways).
The whole short page is in scope.

## Jurisdiction notes

US source. The included type descriptions are jurisdiction-neutral.

## Checks

- Images and figures excluded.
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- Manual acquisition needs a supervisor second approval (recorded in
  `reviews/approvals/` on explicit instruction, 11-28).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: unchanged (manual: re-acquire by hand); no retraction or correction notice.
