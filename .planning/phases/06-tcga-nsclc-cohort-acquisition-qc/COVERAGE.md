# API Coverage — Phase 6 TCGA-NSCLC cohort acquisition & QC (NCI GDC REST API)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.
>
> Phase 6 consumes one external service, the NCI Genomic Data Commons REST API (`https://api.gdc.cancer.gov`,
> overridable by `WSI_GDC_API_URL`), read-only and open-access only, through `wsi_ai.datasets.gdc.GdcClient`
> (06-06), the header probe (06-14) and the downloader (06-02, 06-17). The backend's own FastAPI routes are
> scanned for leaks (06-01) but are not an external integration.

## NCI GDC REST API

| capability | decision | reason |
|---|---|---|
| gdc.status (GET /status — release, tag, data_release_version) | INTEGRATE | |
| gdc.projects (POST /projects query — dbGaP accession) | INTEGRATE | |
| gdc.files (POST /files query with filters, fields, from/size pagination) | INTEGRATE | |
| gdc.cases (POST /cases query — tissue source site, diagnoses) | INTEGRATE | |
| gdc.annotations (POST /annotations query — category, classification) | INTEGRATE | |
| gdc.manifest (POST /manifest — id, filename, md5, size, state TSV) | INTEGRATE | |
| gdc.data_get_range (GET /data/{id} with HTTP Range and Content-MD5) | INTEGRATE | |
| gdc.data_bulk_post (POST /data — tar of many files) | OPT-OUT | explicitly out of scope: not resumable per file (DATASET §5.1); per-file Range GETs are used instead |
| gdc.data_head (HEAD /data/{id}) | OPT-OUT | not supported by GDC (answers 400, verified); size and md5 come from /manifest |
| gdc.entity_get (GET /files/{id}, /cases/{id}, /annotations/{id}) | OPT-OUT | not needed: one paginated query per endpoint returns every hit and is frozen once |
| gdc.mapping (GET /{endpoint}/_mapping) | OPT-OUT | not needed: field lists are fixed from DATASET §1.1 and recorded in freeze_v1.json |
| gdc.facets_aggregations (facets= on query endpoints) | OPT-OUT | not needed: counts are computed from the frozen listing (facets ignore their own filter, DATASET §1.1 gotcha) |
| gdc.export_formats (format=TSV/CSV on query endpoints) | OPT-OUT | not needed: JSON hits are frozen as canonical JSON; only /manifest is TSV |
| gdc.history (GET /history/{id} — file version history) | OPT-OUT | not needed yet: drift is caught by Content-Range/Content-MD5 checks against the frozen manifest (E_METADATA_DRIFT); history could explain a drift in a later phase |
| gdc.slicing (BAM slicing) | OPT-OUT | not needed: no sequencing data in this project |
| gdc.genomic_analysis (/genes, /ssms, /ssm_occurrences, /cnvs, /analysis/*) | OPT-OUT | explicitly out of scope: the task is slide-level LUAD vs LUSC from images and GDC metadata |
| gdc.graphql | OPT-OUT | not needed: the REST query endpoints cover every field used |
| gdc.submission (Submission API, graph writes) | OPT-OUT | explicitly out of scope: this project is a read-only open-access consumer |
| gdc.controlled_access_auth (X-Auth-Token) | OPT-OUT | explicitly out of scope: DX slides are open access (1,053/1,053); no token is ever sent |

## GDC Data Transfer Tool

| capability | decision | reason |
|---|---|---|
| gdc-client download (manifest-driven CLI) | OPT-OUT | documented fallback only (D-03, ADR-31): the own downloader gives Range resume, MD5 + Content-MD5 checks, atomic publish, sidecars and a JSONL log |
