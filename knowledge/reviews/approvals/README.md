# Supervisor approvals

This directory holds the supervisor decision records for the knowledge corpus.
Each file is named `supervisor_<YYYY-MM-DD>.md` and holds one table with a row
per decision: the Q-C non-commercial confirmation (with the StatPearls
keep/drop choice), the Q-D BYT Article 15 decision, and the second approvals
for the manual, OGL, ND and VN sources.

Rules:

- Approval metadata lives only in `knowledge/sources.yaml` (single source).
  These files are the human-readable record the entries reference.
- Records are written only on explicit instruction from the student or the
  supervisor, naming them. Automation drafts entries as `proposed` or
  `pending_acquisition` and never self-approves.
- A declined BYT or StatPearls entry becomes `excluded` with its reason, plus
  an ADR note.
