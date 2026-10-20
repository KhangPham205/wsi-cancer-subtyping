# Knowledge corpus changelog

Corpus `nsclc_luad_lusc`. One `## <corpus_version>` heading per version (V14).

## 2026.10.0

- Initial curated registry: the 20 v1 allowlist entries drafted as proposed (BYT pending acquisition), two first-party explainers, excluded entries with evidence, review records, glossary gloss_v1, lock file and README.
- Activated 2026-10-20 (11-29, student approval "approve all as HungPham-VNU"; supervisor record `reviews/approvals/supervisor_2026-10-20.md` under the 2026-10-19 email delegation): 21 sources `active` — 6 NCI pages, NCI dictionary terms, 3 CDC pages, 6 PMC reviews, 2 StatPearls chapters (CC BY-NC-ND 4.0, local-only), 2 NHS pages and both first-party explainers (U-4); BYT 4825 stays `pending_acquisition` (Q-D deferred, EN-only v1); 14 entries excluded with reasons. Section rules verified by dry run (0 unknown headings, 0 unmatched includes); treatment, dosage, prognosis and AJCC/TNM content excluded; dosage counts in review records. Normaliser `norm-1.1.0`.
- KG v1 reviewed 2026-10-20 (11-30, student reply "approve all", scope "Yes, all of it (Recommended)", reviewer HungPham-VNU): `kg/nsclc_luad_lusc.kg.yaml` with 52 nodes and 81 active + 1 retired edges, every active quote resolving exactly once (`kg validate --resolve --v1-size` exits 0; resolution 1.0); `display_allowed: true` asserted on the 18 quotable active sources under that approval (NHS symptoms page stays grounding-only, first-party explainers never evidence); 19 KG-driven glossary terms added (VI UNVERIFIED); NCIt version 26.09d per EVS. One approved edge (`tumor_board.next_step.specialist_referral`) retired by the executor to keep the `next_step` subgraph a DAG (D-31).
