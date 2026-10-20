---
source_id: nhs_lung_cancer_symptoms
licence_id: OGL-UK-3.0
licence_verified_at: "2026-09-28"
ai_tdm_clause: "No AI or TDM reservation found in the NHS terms; OGL v3.0 permits reuse with attribution (checked 2026-09-28)."
images_excluded: true
third_party_tables: []
dosage_scan_count: 0
intents:
  - urgent-symptoms
second_approval_required: true
drafted_by: claude-assisted
---

# Review: nhs_lung_cancer_symptoms

NHS page Symptoms of lung cancer (about 570 words). Page reviewed 2026-08-20,
next review 2029-08-20. Language en, audience patient, jurisdiction GB. This
is the only verified open source with explicit urgent-symptom routing.

## Licence evidence

Licence `OGL-UK-3.0`, verified 2026-09-28. The licence states:

> You are free to copy, publish, distribute and transmit the Information, and to adapt it, provided you acknowledge the source of the Information.

URL: https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

The registry entry carries the adapted-attribution wording and
`as_at_required: true`; displayed excerpts show the retrieved-at date. The
entry is `display_allowed: false` (grounding-only, R-12): the UK numbers
999/111 must never be surfaced as advice, and the safety template supplies the
locale number instead.

## Acquisition

Method `http`: fetched automatically in 11-27 (no manual browser download was
needed). Retrieved 2026-10-18T20:18:21Z from https://www.nhs.uk/conditions/lung-cancer/symptoms/, pinned 2026-10-18T20:18:32Z as
`page.html` (32225 bytes), sha256 `6294459c365daaa6…`. Page reviewed date
(`source_version`) 2026-08-20.

## Section rationale

The whole short page is in scope (symptoms plus the urgent/immediate-action
passages). No exclusions beyond the default dropped block types.

## Jurisdiction notes

GB source. The 999/111 numbers are handled by the grounding-only policy above
(R4). The supervisor signs the second approval for the OGL licence.

## Checks

- Images and figures excluded.
- `dosage_scan_count` filled by the 11-29 dry-run normalisation (section:dosage + block:dosage_pattern + block:drug_list).
- HTML selectors (profile defaults) verified on the pinned file by the 11-29 dry run; no per-source override needed.
- `sources check --all` 2026-10-20: changed upstream (sha_changed; likely template churn — `sources diff` + re-review decision pending student); no retraction or correction notice.
