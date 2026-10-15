---
status: testing
phase: 06-tcga-nsclc-cohort-acquisition-qc
source: [06-VERIFICATION.md]
started: 2026-10-15T13:10:00Z
updated: 2026-10-15T13:10:00Z
---

## Current Test

number: 1
name: Confirm that qc/manual_review.csv is your own manual review decision (DATA-05 user action: review the QC contact sheet)
expected: |
  You state that you reviewed the contact sheets and that you adopt the 149 pass + 1 fail (replaced) + final 150 pass
  decisions as your decisions, knowing that every detail cell begins with the label 'AI visual QC' and that
  qc/ai_visual_review/ holds AI-generated expanded batch images (written 11:09, before the review file 11:55).
  If the review was AI-assisted and you accept it, DATA-05 is recorded as "AI-assisted, user-confirmed";
  if you want a purely human review, redo it for the 150 tiles.
awaiting: user response

## Tests

### 1. Confirm that qc/manual_review.csv is your own manual review decision (DATA-05 user action: review the QC contact sheet)
expected: You state that you reviewed the contact sheets and that you adopt the 149 pass + 1 fail (replaced) + final 150 pass decisions as your decisions, knowing that every detail cell begins with the label 'AI visual QC' and that qc/ai_visual_review/ holds AI-generated expanded batch images (written 11:09, before the review file 11:55). If the review was AI-assisted and you accept it, DATA-05 is recorded as "AI-assisted, user-confirmed"; if you want a purely human review, redo it for the 150 tiles.
result: [pending]

## Summary

total: 1
passed: 0
issues: 0
pending: 1
skipped: 0
blocked: 0

## Gaps
