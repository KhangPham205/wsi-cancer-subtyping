---
source_id: statpearls_nbk519578_luad
licence_id: CC-BY-NC-ND-4.0
licence_verified_at: "2026-10-19"
ai_tdm_clause: "No explicit AI/TDM reservation seen; CC BY-NC-ND 4.0 forbids sharing adapted material, so LLM paraphrase of this source is a policy gray zone (R3). Licence notice seen on the acquired page 2026-10-19."
images_excluded: true
third_party_tables: []
dosage_scan_count: 13
intents:
  - subtype-explanation
  - confirmation-next-steps
  - testing-ihc-molecular
second_approval_required: true
drafted_by: claude-assisted
---

# Review: statpearls_nbk519578_luad

StatPearls chapter Lung Adenocarcinoma (NBK519578, first publication
2026-03-23). Licence
CC BY-NC-ND 4.0, confirmed on the acquired page on 2026-10-19 (the pages
served a reCAPTCHA to scripted requests on 2026-09-28). Language en, audience health_professional, jurisdiction US.

## Licence evidence

Licence `CC-BY-NC-ND-4.0`, verified 2026-10-19 on the acquired page
https://www.ncbi.nlm.nih.gov/books/NBK519578/ (seen by the student and in the saved file):

> This book is distributed under the terms of the Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0) […], which permits others to distribute the work, provided that the article is not altered or used commercially.

The deed states the no-derivatives condition:

> If you remix, transform, or build upon the material, you may not distribute the modified material.

URL: https://creativecommons.org/licenses/by-nc-nd/4.0/

Consequences: verbatim display only (`display_translation: false`), the
project's strictly non-commercial use (Q-C) covers the NC condition, and the
facts duplicated in CC BY sources mean this chapter can be dropped without
loss of coverage (R3). Kept per the Q-C keep decision; the supervisor signs
the second approval.

## Acquisition

Method `manual`: the student (HungPham-VNU) saved the page in a browser
("Save page as, HTML only") on 2026-10-19 from https://www.ncbi.nlm.nih.gov/books/NBK519578/ ;
the saved file's canonical link names the same URL and the file is the article, not a bot page.
Pinned 2026-10-19T07:55:09Z as `page.html` (151747 bytes), sha256 `0a88b6215357abcf…`. The page shows
"Last Update: March 23, 2026", consistent with `source_version`.

## Section rationale

Included: Introduction, Etiology, Pathophysiology, Histopathology, History and
Physical, Evaluation, Differential Diagnosis, Deterrence and Patient Education,
Enhancing Healthcare Team Outcomes. Excluded: Continuing Education Activity,
Treatment/Management, Staging (TNM table), Prognosis, Complications, Review
Questions, References and figures. Every heading named here appears on the acquired page (2026-10-19); headings
not named (Epidemiology, Surgical/Radiation Oncology and others) are classified by
the 11-29 dry run.

## Jurisdiction notes

US source. No jurisdiction-specific exclusion beyond treatment and prognosis.

## Checks

- Images and figures excluded.
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- Manual acquisition plus the ND licence need a supervisor second approval
  (recorded in `reviews/approvals/` on explicit instruction, 11-28).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: unchanged (manual: re-acquire by hand); no retraction or correction notice.
