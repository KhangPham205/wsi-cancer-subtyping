# Research — DATASET: TCGA-NSCLC LUAD vs LUSC (diagnostic FFPE slides)

> **Area:** dataset acquisition, labels, grouping/site confounding, scan heterogeneity,
> download, licensing, subset selection, label CSV + task config.
> **Researched:** 2026-09-28 against **GDC Data Release 46.0 (2026-08-10)**, API tag 8.5.0.
> **Scope:** planning only. No repo file other than this one was changed; nothing was
> installed; no slide pixel data was downloaded (only GDC metadata and ≤1 KB TIFF
> header reads per sampled slide, see §4.1).
> Locked decision D3: TCGA-NSCLC, LUAD vs LUSC, DX (FFPE) slides, open-access GDC,
> subset ≈100–150 slides, labels from GDC metadata only.

---

## 0. Decisions at a glance

| Topic | Recommendation |
|---|---|
| Cohort filter | `cases.project.project_id ∈ {TCGA-LUAD, TCGA-LUSC}` ∧ `data_type = Slide Image` ∧ `experimental_strategy = Diagnostic Slide` ∧ `data_format = SVS` ∧ `access = open` ∧ sample type **Primary Tumor** (barcode sample code `01`) |
| Available pool (DR46) | **1,053 DX slides / 956 patients** (LUAD 541/478, LUSC 512/478), 823.7 GB total |
| Primary label | `cases.project.project_id` → `LUAD` / `LUSC`; cross-checked against the primary-disease diagnosis (ICD-O-3 morphology) |
| Exclusions | non-Primary-Tumor samples; contradicting / mixed / non-NSCLC morphologies; case-level TCGA annotations that change morphology or identity (47 patients); slides failing QC (no MPP, unreadable, no tissue) |
| Unit | **One DX slide per patient** (lowest DX index), still `grouping: patient` |
| Site handling | Institution-level `site_id` (TSS codes are **project-specific**, see §3.2); **within-site class-balanced sampling** + **site-disjoint test** + **site-preserved 5-fold CV** |
| Subset v1 | **150 patients (75 LUAD / 75 LUSC) from 28 institutions**, seed 1337, ≈127 GB; 100-patient fallback ≈89 GB |
| Download | Own manifest-driven, idempotent downloader: GDC `GET /data/{file_id}` + HTTP Range resume + MD5 verify + atomic rename; `gdc-client` 2.3 (Apache-2.0) as fallback |
| Layout | `data/raw/tcga_nsclc/slides/<file_id>/<file_name>` → `slide_ref = tcga_nsclc/slides/<file_id>/<file_name>` |
| **Blocker found** | Our `target_mpp=0.5` mode **rejects every 20× Aperio slide whose MPP is slightly > 0.5** (observed 0.5005, 0.5023) as "upsampling" — all 3 sampled 20× slides would fail. Must be fixed (MPP tolerance) before feature extraction (§4.2) |
| Scan mix | Header sample n=49: 46 × 40×-class (MPP 0.2265–0.2527), 3 × 20× (all LUSC); JPEG + some JPEG 2000 (MIRAX-converted) SVS; `AppMag` unreliable, MPP always present (§4.1) |
| Normal tissue | Excluded: in DR46 **all 591 LUAD/LUSC "Solid Tissue Normal" slides are frozen "Tissue Slides"; 0 are DX/FFPE** (§9) |

---

## 1. Cohort facts measured on the GDC API (DR 46.0)

### 1.1 Filter JSON (files endpoint)

```json
{"op":"and","content":[
  {"op":"in","content":{"field":"cases.project.project_id","value":["TCGA-LUAD","TCGA-LUSC"]}},
  {"op":"in","content":{"field":"data_type","value":["Slide Image"]}},
  {"op":"in","content":{"field":"experimental_strategy","value":["Diagnostic Slide"]}},
  {"op":"in","content":{"field":"data_format","value":["SVS"]}},
  {"op":"in","content":{"field":"access","value":["open"]}}
]}
```

For the **cases** endpoint the same filter is written with the `files.` prefix
(`project.project_id`, `files.data_type`, `files.experimental_strategy`,
`files.data_format`, `files.access`).

Fields to fetch (files endpoint; all verified to be returned):

```
file_id,file_name,md5sum,file_size,state,access,data_format,experimental_strategy,data_type,
cases.case_id,cases.submitter_id,cases.project.project_id,
cases.samples.sample_type,cases.samples.submitter_id,cases.samples.tissue_type,cases.samples.preservation_method,
cases.samples.portions.slides.submitter_id,cases.samples.portions.slides.slide_id,
cases.diagnoses.primary_diagnosis,cases.diagnoses.morphology,cases.diagnoses.tissue_or_organ_of_origin
```

Cases endpoint (for label cross-check and site): `case_id,submitter_id,project.project_id,
primary_site,disease_type,tissue_source_site.code,tissue_source_site.name,
diagnoses.primary_diagnosis,diagnoses.morphology,diagnoses.diagnosis_is_primary_disease,
diagnoses.classification_of_tumor,diagnoses.tissue_or_organ_of_origin,diagnoses.prior_malignancy,
diagnoses.synchronous_malignancy`.

> **Gotcha (observed):** a case carries several `diagnoses` entries (e.g. prior breast
> cancer, recurrence records, "Not Reported" rows). The label cross-check must use the
> entry with `diagnosis_is_primary_disease = true` — in DR46 every one of the 956 cases
> has exactly one such entry.
>
> **Gotcha (observed):** a facet on a field that is also filtered ignores its own filter
> (the `cases.project.project_id` facet listed all TCGA projects). Get per-project counts
> with one query per project or from the listing, not from that facet.

### 1.2 Commands run (2026-09-28) and key outputs

```bash
GDC=https://api.gdc.cancer.gov
curl -s $GDC/status
# {"data_release":"Data Release 46.0 - August 10, 2026", "tag":"8.5.0", "status":"OK", ...}

# Per-project counts (files and cases), size=0
for P in TCGA-LUAD TCGA-LUSC; do
  FILTERS='{"op":"and","content":[
    {"op":"in","content":{"field":"cases.project.project_id","value":["'$P'"]}},
    {"op":"in","content":{"field":"data_type","value":["Slide Image"]}},
    {"op":"in","content":{"field":"experimental_strategy","value":["Diagnostic Slide"]}},
    {"op":"in","content":{"field":"data_format","value":["SVS"]}},
    {"op":"in","content":{"field":"access","value":["open"]}}]}'
  curl -s -X POST $GDC/files -H 'Content-Type: application/json' \
       -d "{\"filters\":$FILTERS,\"size\":0}"          # -> pagination.total
  CF=$(echo "$FILTERS" | sed 's/"cases.project.project_id"/"project.project_id"/;
        s/"data_type"/"files.data_type"/; s/"experimental_strategy"/"files.experimental_strategy"/;
        s/"data_format"/"files.data_format"/; s/"access"/"files.access"/')
  curl -s -X POST $GDC/cases -H 'Content-Type: application/json' \
       -d "{\"filters\":$CF,\"size\":0}"               # -> pagination.total
done
# TCGA-LUAD files: 541   TCGA-LUAD cases: 478
# TCGA-LUSC files: 512   TCGA-LUSC cases: 478

# Size statistics via a numeric stats facet (both projects)
curl -s -X POST $GDC/files -H 'Content-Type: application/json' \
     -d "{\"filters\":$FILTERS_BOTH,\"size\":0,\"facets\":\"file_size\"}"
# "file_size":{"stats":{"count":1053,"min":6382442,"max":4085552795,
#               "avg":782204708.7,"sum":823661558245}}

# Sample-type / format / access facets (both projects)
#   cases.samples.sample_type: primary tumor 1052, recurrent tumor 1
#   data_format: svs 1053 · access: open 1053

# Full metadata listing (1,053 rows, ~1.3 MB JSON) and 956 case records
# FILTERS_BOTH = the §1.1 JSON; CASE_FILTERS_BOTH = same with the files./project. prefixes
curl -s -X POST $GDC/files -H 'Content-Type: application/json' \
     -d "{\"filters\":$FILTERS_BOTH,\"fields\":\"<fields above>\",\"size\":2000}" -o dx_files.json
curl -s -X POST $GDC/cases -H 'Content-Type: application/json' \
     -d "{\"filters\":$CASE_FILTERS_BOTH,\"fields\":\"<case fields>\",\"size\":2000}" -o dx_cases.json
# -> pagination.total 1053 files / 956 cases; every file has exactly one case

# Solid Tissue Normal slides in both projects (§9)
curl -s -X POST $GDC/files -H 'Content-Type: application/json' -d '{"filters":{"op":"and","content":[
  {"op":"in","content":{"field":"cases.project.project_id","value":["TCGA-LUAD","TCGA-LUSC"]}},
  {"op":"in","content":{"field":"data_type","value":["Slide Image"]}},
  {"op":"in","content":{"field":"cases.samples.sample_type","value":["Solid Tissue Normal"]}}]},
  "size":0,"facets":"experimental_strategy,cases.samples.preservation_method"}'
# total 591 · experimental_strategy: Tissue Slide 591 · preservation_method: unknown 574, oct 17

# Annotations (§1.6)
curl -s -X POST $GDC/annotations -H 'Content-Type: application/json' -d '{"filters":{"op":"and","content":[
  {"op":"in","content":{"field":"project.project_id","value":["TCGA-LUAD","TCGA-LUSC"]}},
  {"op":"in","content":{"field":"entity_type","value":["case","sample","slide","portion"]}}]},
  "size":2000,"fields":"case_submitter_id,entity_submitter_id,entity_type,category,classification"}'

# Data endpoint probes (§5.1)
curl -s -I $GDC/data/f28b9a47-68b8-4549-abfd-06e3038dad7b                 # HTTP 400
curl -s -r 0-15 -D - -o /dev/null $GDC/data/f28b9a47-68b8-4549-abfd-06e3038dad7b
# HTTP/1.1 206 PARTIAL CONTENT · Content-Range: 0-15/230713723 · Content-MD5: 02ad15c5e1fcb45175f9b9e3cf4b7d31
curl -s -X POST $GDC/manifest -H 'Content-Type: application/json' -d '{"ids":["f28b9a47-68b8-4549-abfd-06e3038dad7b"]}'
# id  filename  md5  size  state   (TSV, gdc-client compatible)

# TCGA dbGaP accession
curl -s -X POST $GDC/projects -H 'Content-Type: application/json' \
  -d '{"filters":{"op":"in","content":{"field":"project_id","value":["TCGA-LUAD"]}},"fields":"program.dbgap_accession_number"}'
# "program": {"dbgap_accession_number": "phs000178", "name": "TCGA"}
```

### 1.3 Counts and sizes (computed from the listing)

| Project | DX slides | Patients | Total | Median | Mean | Min | P90 | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| TCGA-LUAD | 541 | 478 | 415.1 GB | 621 MB | 767 MB | 6.4 MB | 1,681 MB | 4,086 MB |
| TCGA-LUSC | 512 | 478 | 408.6 GB | 661 MB | 798 MB | 24.9 MB | 1,692 MB | 3,139 MB |
| **Both** | **1,053** | **956** | **823.7 GB** | **644 MB** | **782 MB** | 6.4 MB | — | 4,086 MB |

All 1,053 are `state = released`, `preservation_method = FFPE`, `tissue_type = Tumor`;
sample codes: 1,052 × `01Z` (Primary Tumor) and 1 × `02Z` (Recurrent Tumor, LUAD).
The whole pool (824 GB) does **not** fit the 589 GB free disk — a subset is mandatory anyway.

### 1.4 Slides per patient

| Project | 1 slide | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| LUAD (478) | 457 | 9 | 1 | 5 | 1 | 1 | 2 | 1 | – | 1 |
| LUSC (478) | 468 | 3 | 2 | – | 2 | 1 | 1 | – | 1 | – |

DX index distribution: LUAD DX1 479 (one patient has a DX1 on both its `01Z` and `02Z`
sample), DX2 20 … DX10 1; LUSC DX1 478, DX2 10 … DX9 1. **925 / 956 = 96.8 % of patients
have exactly one DX slide.**

### 1.5 Primary-disease diagnosis per project (entry with `diagnosis_is_primary_disease=true`)

| TCGA-LUAD (478) | n | ICD-O-3 | | TCGA-LUSC (478) | n | ICD-O-3 |
|---|---:|---|---|---|---:|---|
| Adenocarcinoma, NOS | 292 | 8140/3 | | Squamous cell carcinoma, NOS | 445 | 8070/3 |
| Adenocarcinoma with mixed subtypes | 97 | 8255/3 | | Basaloid squamous cell carcinoma | 13 | 8083/3 |
| Acinar cell carcinoma | 21 | 8550/3 | | SCC, keratinizing, NOS | 13 | 8071/3 |
| Papillary adenocarcinoma, NOS | 20 | 8260/3 | | Papillary squamous cell carcinoma | 4 | 8052/3 |
| Bronchiolo-alveolar ca., non-mucinous | 16 | 8252/3 | | SCC, large cell, nonkeratinizing | 3 | 8072/3 |
| Mucinous adenocarcinoma | 13 | 8480/3 | | | | |
| Bronchio-alveolar ca., mucinous | 5 | 8253/3 | | | | |
| Solid carcinoma, NOS | 5 | 8230/3 | | | | |
| Invasive micropapillary carcinoma | 3 | 8507/3 | | | | |
| Bronchiolo-alveolar adenocarcinoma, NOS | 3 | 8250/3 | | | | |
| Clear cell adenocarcinoma, NOS | 2 | 8310/3 | | | | |
| Signet ring cell carcinoma | 1 | 8490/3 | | | | |

**Cross-check result:** 956/956 primary diagnoses are consistent with their project
(no squamous morphology in LUAD, no glandular morphology in LUSC, no adenosquamous or
combined small-cell in the primary-disease entries). The adenosquamous/combined/other
values seen in the unfiltered `diagnoses.primary_diagnosis` facet come from *non-primary*
diagnosis rows (prior/other malignancies) and must not be used as labels.

### 1.6 TCGA annotations relevant to eligibility

`POST /annotations` (entity types case/sample/slide/portion, both projects) → 626 rows;
patients among the 956 DX patients affected (category → patients): Item is noncanonical
(portion, molecular) 393 · Prior malignancy 91 · Synchronous malignancy 19 · History of
*unacceptable* prior treatment 19 · History of acceptable prior treatment 13 · Neoadjuvant
therapy 8 · Qualification metrics changed 3 · General (slide) 2 · single cases of:
recurrence after submission, item does not / may not meet study protocol, BCR
notification, molecular analysis outside specification. (Genotype mismatch, tumor tissue
origin incorrect, sample compromised and duplicate case exist in the projects but not
among DX patients in DR46.) Applying the exclusion list in §2.2 removes **47 patients
(union) → 909 eligible**.

---

## 2. Label definition and exclusion policy

### 2.1 Label

- **Primary label = `cases.project.project_id`**: `TCGA-LUAD → LUAD`, `TCGA-LUSC → LUSC`.
  TCGA project membership was assigned after BCR pathology review of the submitted
  case; it is the label used by CLAM, TransMIL and Coudray et al. (§7.3).
- **Cross-check (must pass, else exclude):** the primary-disease diagnosis morphology must be
  in the class allowlist:
  - LUAD: 8140/3, 8255/3, 8550/3, 8260/3, 8252/3, 8250/3, 8253/3, 8480/3, 8230/3, 8507/3
  - LUSC: 8070/3, 8071/3, 8072/3, 8083/3, 8052/3
- Record `primary_diagnosis` and `morphology_icdo3` in the CSV (metadata columns) so a
  sensitivity analysis can drop mucinous / BAC-type LUAD variants later.
- Never derived from filenames, folders or pixels (project rule). Note that the TCGA
  barcode's TSS code *does* encode the project (§3.2) — the builder must still read the
  label from GDC metadata, and the model sees only pixels.

### 2.2 Exclusions (applied by the builder, each logged with a reason code)

| Code | Rule | DR46 effect |
|---|---|---|
| `X_SAMPLE_TYPE` | sample type ≠ Primary Tumor (barcode sample code ≠ `01`) | 1 slide (`02Z`, recurrent) |
| `X_NOT_DX` | slide barcode not `-DX<n>` / not FFPE | 0 (filter already) |
| `X_MORPH` | morphology not in class allowlist, or contradicts project, or mixed (adenosquamous 8560/3, combined SCLC 8045/3), or non-NSCLC (carcinoid, etc.), or "Not Reported" | 0 of 956 today; kept for future releases |
| `X_METASTASIS_MIMIC` | 8490/3 signet ring, 8310/3 clear-cell adenocarcinoma (possible metastasis mimics; tiny n) | 3 patients (optional; recommended) |
| `X_ANNOT` | case/sample/slide annotation in: Neoadjuvant therapy; History of unacceptable prior treatment; Synchronous malignancy; Recurrence after submission; Item (may) not meet study protocol; Item flagged DNU; Biospecimen identity unknown; Tumor tissue origin incorrect; Sample compromised; Duplicate case; Genotype mismatch | 47 patients |
| `X_QC_*` (post-download) | OpenSlide cannot open; no `openslide.mpp-x/y`; MPP outside [0.20, 0.30] ∪ [0.45, 0.55]; MD5 mismatch after 3 retries; < 50 tissue patches | replaced from a pre-drawn reserve list of the same (site, class) stratum |

Kept (recorded, not excluded): Prior malignancy (other organ, before this tumour),
History of *acceptable* prior treatment, molecular-only annotations ("Item is
noncanonical", "Qualification metrics changed", "Molecular analysis outside specification").

---

## 3. Patient grouping, multiple slides and site confounding

### 3.1 Barcode anatomy (GDC Encyclopedia, [TCGA Barcode](https://docs.gdc.cancer.gov/Encyclopedia/pages/TCGA_Barcode/))

`TCGA-91-A4BD-01Z-00-DX1` = project `TCGA` · **TSS `91`** (chars 6–7) · participant
`A4BD` · sample `01` (01–09 tumour, 10–19 normal) + vial `Z` · portion `00` · slide
`DX1`. `TS`/`BS`/`MS` = frozen top/bottom/middle section slides; `DX` = diagnostic FFPE
slide submitted by the TSS to confirm the histological diagnosis
([Janowczyk](https://andrewjanowczyk.com/download-tcga-digital-pathology-images-ffpe/),
[Cooper et al. 2018, J Pathol](https://pathsocjournals.onlinelibrary.wiley.com/doi/10.1002/path.5028)).
**`patient_id` = `cases.submitter_id` = first 12 characters (`TCGA-XX-YYYY`).**

### 3.2 Finding: TSS codes are project-specific (perfect label proxy)

In DR46, LUAD uses **33** TSS codes and LUSC **35**, and **no TSS code occurs in both
projects** — the same institution received a different code per project (IGC 55↔56,
Asterand 86↔85, Prince Charles 78↔77, Indivumed 05↔66, Christiana 44↔43, Johns Hopkins
49↔33, Roswell Park 73↔60, …). Consequences:

1. "Stratify by TSS code" is impossible (every code is single-class) — **site must be the
   institution** (`tissue_source_site.name`, normalised), not the code.
2. The filename/display name reveals the class to a human (TSS code) — irrelevant to the
   model, but keep it in mind for any blinded human review.
3. Any shortcut that recognises a submitting batch predicts the label perfectly.

Institution names need normalisation (observed duplicates): "Ontario Institute for Cancer
Research" ≡ "… (OICR)"; "Fox Chase" ≡ "Fox Chase Cancer Center"; "St Joseph's …" ≡
"St. Joseph's …". "Mayo Clinic - Rochester" (LUSC only) and "Washington University - Mayo
Clinic" (LUAD only) are kept distinct (different submission channels; UNVERIFIED whether
the same tissue bank). After normalisation: **39 institutions, 29 contributing both
classes** (28 after §2.2 exclusions); single-class institutions: Mayo Clinic-Rochester
(LUSC 37), Princess Margaret (LUSC 18), MSKCC (LUSC 17), WashU-CHUV (LUSC 16), WashU-Mayo
(LUAD 19), BLN-Baylor (LUAD 3) and five with 1 case.

Largest dual-class institutions (patients LUAD/LUSC): IGC 91/41 · Asterand 34/50 ·
Prince Charles 31/44 · Indivumed 34/38 · Christiana 47/20 · Johns Hopkins 28/17 · OICR
19/25 · Roswell Park 12/25 · Pittsburgh 18/13 · Fox Chase 12/18.

### 3.3 Evidence that site matters

- Howard et al. 2021, *Nat Commun* 12:4423,
  ["The impact of site-specific digital histology signatures on deep learning model accuracy and bias"](https://www.nature.com/articles/s41467-021-24698-1)
  ([bioRxiv full text](https://www.biorxiv.org/content/10.1101/2020.12.03.410845v1.full)):
  >3,000 TCGA patients, 6 cancer types incl. LUAD/LUSC; site is identifiable from
  histology (e.g. KIRC AUROC 0.998, HNSC 0.966; mean one-vs-rest AUROC > 0.85 *even after*
  stain normalisation); site-specific signatures bias accuracy for survival, mutation
  and stage prediction. They recommend that "models should not be trained and assessed
  for accuracy on patients from the same contributing site" and propose
  **preserved-site cross-validation**: each site isolated to one fold, folds stratified by
  quadratic programming (CPLEX 12.10) so class counts differ by ≤ 1 between folds.
- Dehkharghanian et al. 2023, *Diagn Pathol* 18:67
  ([PMID 37198691](https://pubmed.ncbi.nlm.nih.gov/37198691)): on 8,579 TCGA FFPE slides
  from >140 institutions, ImageNet DenseNet121 features identify the acquisition site with
  **70 %** accuracy and KimiaNet with **>86 %**; a subtype classifier "exploited such
  medically irrelevant patterns".

### 3.4 Recommended site-aware design

1. **Within-site class balance at sampling time** (§7.1): from each dual-class institution
   take the *same number* of LUAD and LUSC patients. Site then carries no label
   information in the subset, so fold construction needs no QP solver — greedy bin packing
   of whole sites gives class-balanced folds by construction.
2. **Site-disjoint held-out test**: whole institutions (both their LUAD and LUSC codes)
   reserved for the one-time test.
3. **Site-preserved 5-fold CV** on the rest (each institution in exactly one fold) —
   needed for the paper-style CV/ablation (PAPER.md P3). The repo's `stratified_group`
   splitter is patient-grouped but not site-aware; use `strategy: predefined` with the
   builder's `split` column now, and add a `site_preserved_kfold` strategy (reads `fold`)
   in the training phase.
4. **Residual batch confound (scanner / scan date):** TCGA-LUSC accrued earlier than
   LUAD, and scanner IDs/scan dates in the SVS header differ by project (see §4.1). Site
   balancing does not remove this. Record `scanner_id`, `scan_date`, `app_mag`, `mpp`,
   `compression` per slide and report: (a) a scanner×class table, (b) a "site probe"
   (logistic regression predicting institution from mean-pooled features, Howard-style),
   (c) test metrics stratified by scanner/magnification.

---

## 4. Scan heterogeneity and pipeline consequences

### 4.1 Header sample (TIFF ImageDescription read via HTTP Range, no pixels)

Method: for randomly sampled DX slides (seed 42/99), 4 Range requests per file (8-byte
TIFF header → first IFD entry count → IFD entries → `ImageDescription`), < 1 KB each.
Example (full): `Aperio Image Library v11.0.37 · 68608x35072 (256x256) J2K/KDU Q=70;Mirax
Digital Slide|AppMag = 20|MPP = 0.23250` (TCGA-05-4249, Indivumed).

Random sample, **n = 49** (LUAD 25, LUSC 24), 0 read errors:

| | TCGA-LUAD (25) | TCGA-LUSC (24) |
|---|---|---|
| 40×-class (MPP 0.2265–0.2527) | **25 (100 %)** | 21 (88 %) |
| 20×-class (MPP ≈ 0.50) | **0** | **3 (12 %)** — MPP 0.5005, 0.5005, 0.5023 |
| MPP values | 0.2520 ×16, 0.2527 ×4, 0.2456 ×2, 0.2325, 0.2265, 0.2525 | 0.2520 ×10, 0.2462/0.2485/0.2468 ×2 each, 0.5005 ×2, 0.5023, 0.2265, 0.2517, 0.2456, 0.2527, 0.2457 |
| AppMag | 40 ×24, 20 ×1 (the MIRAX case, MPP 0.2325) | 40 ×21, 20 ×3 |
| ScanScope ID | SS1302 ×16, SS1764CNTLR ×4, SS1534CNTLR ×2, SS1763CNTLR, none ×2 | SS1302 ×10, SS1546 ×3, SS1281 ×2, SS1436CNTLR ×2, SS1552CNTLR ×2, SS1309, SS1534CNTLR, SS1764CNTLR, W1073404, none ×1 |
| Scan year | 2011 ×8, 2012 ×6, 2013 ×7, 2014 ×2, n/a ×2 | 2009 ×2, 2010 ×1, 2011 ×4, 2012 ×14, 2013, 2014, n/a ×1 |
| Grid cells @ 0.5 mpp / 256 px (bounding box) | median 30,196 (2,842–68,390) | median 20,744 (3,101–39,804) |

All sampled headers carry `MPP`; 3/49 carry no ScanScope ID (one confirmed MIRAX→SVS
J2K conversion, TCGA-05-4249; the two MPP-0.2265 WashU-Emory slides are likely the same
kind — UNVERIFIED). **Class-correlated acquisition (small n, treat as a warning):**
20× scans appeared only in LUSC, LUSC includes the 2009–2010 scans and more distinct
scanners. Resampling to 0.5 mpp removes the pixel-size difference but not texture /
JPEG-artefact differences between native-20× and downsampled-40× patches.

Observations:

- `MPP` is present in every sampled header, so OpenSlide will expose `aperio.MPP` →
  `openslide.mpp-x/y` ([OpenSlide Aperio format](https://openslide.org/formats/aperio/)).
- **`AppMag` is not trustworthy on its own:** MIRAX-converted slides report
  `AppMag = 20` with `MPP ≈ 0.23` (a 20× objective on a fine-pixel camera). Our pipeline
  already uses MPP only (ADR-15) — correct. Add a QC flag when AppMag and MPP disagree.
- **Two compressions:** Aperio JPEG (most) and **JPEG 2000 (`J2K/KDU`)** for converted
  MIRAX slides. OpenSlide supports Aperio JPEG 2000 (compression 33003/33005, decoded by
  OpenJPEG); decode is typically much slower than JPEG (UNVERIFIED on this machine —
  measure in the pilot).
- 40× slides at 0.5 mpp need a ≈508×508 level-0 read per 256² patch (Aperio level 1 is
  4× → 1.0 mpp, too coarse), i.e. ~4× more pixels decoded than for a 20× slide.

### 4.2 Blocker: `target_mpp = 0.5` rejects real 20× slides (verified)

`select_native_level` raises when the effective downsample is < 1.0 and
`allow_upsampling=False`. Running the repo's own `compute_level0_footprint` (256 px,
target 0.5 mpp):

| slide MPP | result |
|---|---|
| 0.499 (CMU-1) | footprint 257 px, level 0 ✅ |
| 0.5005 / 0.5023 / 0.504 (observed TCGA 20×) | **ValueError: "Requested resolution (downsample=0.99…) is finer than the finest native level"** ❌ |
| 0.2520 / 0.2325 / 0.2265 (TCGA 40×/MIRAX) | footprint 508 / 551 / 565 px ✅ |

**Fix (dataset phase, before any extraction):** add `mpp_tolerance` (default 0.05) to
`PatchExtractionConfig`: if `1 − tol ≤ eff_ds < 1`, read at level 0 with footprint =
output size and record the true `actual_mpp` (≤ 1 % scale error), include the tolerance
in `cache_key()`, and test it. Do **not** silently set `allow_upsampling=True` globally.

Related guard: `_grid_positions` silently truncates at `max_patch_count` (100,000
candidates, row-major → drops the bottom of the slide). The largest sampled slide
(191,352×97,078 px @ 0.2456) gives ≈ 68,000 candidates at 0.5 mpp — under the cap, but
make reaching the cap an explicit error/report.

### 4.3 Expected tissue patches per slide (0.5 mpp, 256 px, non-overlapping)

| Source | Setting | Patches / slide |
|---|---|---:|
| [Shao et al. 2021 TransMIL](https://arxiv.org/html/2106.00908v2) | TCGA-NSCLC 993 DX, 20×, 256 px | mean **15,371** |
| [Wong et al. 2024](https://arxiv.org/html/2408.01167v2) | TCGA-NSCLC 1,046 slides, 20×, 224 px | ≈ **5,000** (5.2 M total) |
| Other MIL papers (search summary; UNVERIFIED which) | TCGA-NSCLC 20× | 5,000–11,038 |
| This repo, CMU-1 (not TCGA) | HSV-Otsu, `min_tissue_fraction` 0.1 | 4,524 (≈ 20 % of the 23,010-cell grid) |

Header-based upper bound for the 49 sampled TCGA slides: bounding grid at 0.5 mpp /
256 px has median **28,070** cells (P25 9,770, P75 34,333, max 68,390). If tissue covers
20–45 % of the grid (CMU-1: 20 %), the median slide yields ≈ 5,600–12,600 tissue patches,
consistent with the literature range. **Planning figure: mean 10,000 patches/slide,
budget for 15,000; tail up to ~30,000.** Measure on a 10-slide pilot and replace this
estimate.

### 4.4 Feature-extraction time budget

Measured: `resnet50_trunc_imagenet` fp16, batch 32, 2 loader workers, 256 px from a
**20×** slide ≈ **467–504 patches/s**; DataLoader alone 730 (2 workers) / 1,233
(4 workers) patches/s at 256² reads. ConvNeXtV2 / Swin throughputs are **UNVERIFIED**
(similar FLOPs to ResNet-50-trunc at the Tiny size, but depthwise-conv / window
attention are less GPU-efficient; 40× slides also quadruple decode work) — plan with
**300 p/s** and **200 p/s** pessimistic until benchmarked.

| Slides × patches | 470 p/s | 300 p/s | 200 p/s |
|---|---:|---:|---:|
| 100 × 10k = 1.0 M | 0.6 h | 0.9 h | 1.4 h |
| 150 × 10k = 1.5 M | 0.9 h | 1.4 h | 2.1 h |
| 150 × 15k = 2.25 M | 1.3 h | 2.1 h | 3.1 h |

Per encoder. Three encoders (ResNet-50 baseline + ConvNeXtV2 + Swin) for 150 slides:
**≈ 3–9 GPU-hours total**. Use `num_workers=4` for 40× cohorts (watch RAM: ~4–5 GiB free),
and never run extraction while Ollama holds VRAM (4 GB GPU; set `OLLAMA_KEEP_ALIVE=0`
or stop the model before batch extraction).

### 4.5 Disk budget (150-patient subset)

| Item | Estimate |
|---|---:|
| Raw SVS (simulated v1 selection, DR46 sizes) | **126.9 GB** (median 721 MB, P90 1.72 GB, max 2.71 GB) |
| 100-patient fallback | 89.2 GB |
| Phase 2 manifests (coords only) | < 0.2 GB |
| Features, float32, 1.5 M patches: ResNet-trunc 1024-d / ConvNeXtV2-T 768-d / Swin-T 768-d | 6.1 / 4.6 / 4.6 GB (Base 1024-d: 6.1 GB each) |
| Metadata, logs, inference results | < 0.5 GB |
| **Total** | **≈ 145 GB of 589 GB free** (room for a later ~300-patient v2) |

---

## 5. Download method

### 5.1 GDC data endpoint behaviour (verified 2026-09-28)

| Probe | Result |
|---|---|
| `curl -I $GDC/data/<id>` (HEAD) | **400 BAD REQUEST** → do not rely on HEAD |
| `curl -r 0-15 $GDC/data/<id>` | **206 PARTIAL CONTENT**, `Accept-Ranges: bytes`, `Content-Range: 0-15/230713723` (**no `bytes ` unit prefix** — parse leniently), `Content-MD5: 02ad15c5…` (**hex MD5 of the whole file**, equals the metadata `md5sum`) |
| Latency | TTFB 1.4–1.8 s per request; sequential small-range probes took 6–60 s per slide (variable) |
| `POST /manifest {"ids":[…]}` | TSV `id filename md5 size state` (gdc-client format), state `validated` |
| `POST /data {"ids":[…]}` | returns one tar.gz, "limited number of files" ([docs](https://docs.gdc.cancer.gov/API/Users_Guide/Downloading_Files/)) — **not** resumable per file → do not use |
| Rate limit | "applied to any IP address that exceeds 250 or more concurrent connections" ([GDC policies](https://gdc.cancer.gov/about-gdc/gdc-policies); wording seen in search snippet) |
| Throughput | UNVERIFIED — measure on the first slide (at 20 MB/s, 127 GB ≈ 1.8 h; at 5 MB/s ≈ 7 h) |

### 5.2 gdc-client (GDC Data Transfer Tool)

Latest **2.3** (GitHub release 2024-09-11; binary `gdc-client_2.3.0_Ubuntu_x64-py3.8-ubuntu-20.04`,
binary MD5 `18591d74de07cdcd396dab71c52663da`), **Apache-2.0**, not on PyPI (download +
unzip, or build from source with PyInstaller). Supports resume and MD5 checking; the GDC
recommends it for large volumes ([tool page](https://gdc.cancer.gov/access-data/gdc-data-transfer-tool),
[repo](https://github.com/NCI-GDC/gdc-client)). Usage: `gdc-client download -m manifest.tsv
-d <dir> -n 4`; writes `<dir>/<file_id>/<file_name>` + logs. Its partial-file naming is
UNVERIFIED — if used, download into `data/staging/gdc/` (outside the slide registry root)
and move after MD5 verification.

**Recommendation:** implement our own small downloader (stdlib `hashlib` + `httpx` 0.28.1,
already in the backend venv; no new dependency, torch-free), keep `gdc-client` as a
documented fallback. Reasons: exact control over atomic publish (the slide registry
discovers any `*.svs` under `data/raw`), resume semantics, and a JSONL audit log.

### 5.3 Downloader design (manifest-driven, idempotent)

Input: the frozen **selection manifest** (`selection_v1.csv`: `gdc_file_id, file_name,
md5sum, file_size, patient_id, class_label, site_id, …`). Per row:

1. `final = data/raw/tcga_nsclc/slides/<file_id>/<file_name>`;
   `part = final + ".part"` (extension not in `SUPPORTED_EXTENSIONS`, so never discovered).
2. **Skip** if `final` exists, size == `file_size` and sidecar `<file_id>/.verified.json`
   records the same MD5 (re-hash only with `--reverify`).
3. **Resume:** `GET /data/<file_id>` with `Range: bytes=<len(part)>-`; require 206 and a
   matching start offset (parse `Content-Range` with or without the `bytes` prefix); on
   200 or mismatch, truncate and restart; stream in 8 MiB chunks; fsync at the end.
4. **Verify:** MD5 of the complete `part` == manifest `md5sum` (also == `Content-MD5`);
   on mismatch delete and retry (max 3, exponential backoff 5→80 s; same on 429/5xx/timeouts).
5. **Publish:** `os.replace(part, final)`, write `.verified.json` {file_id, md5,
   size, gdc_data_release, verified_at}, fsync the directory.
6. **Post-download QC** (separate step, torch-free): `openslide.OpenSlide(final)` →
   vendor, level count/dims/downsamples, `openslide.mpp-x/y`, `objective-power`,
   ImageDescription `ScanScope ID`/`Date`/compression → `slides_qc.csv`; apply `X_QC_*`.
7. Guards: free-disk check (remaining bytes + 10 % margin) before starting; max **2–4
   concurrent** downloads; descriptive `User-Agent`; `--dry-run`; `--limit N`; JSONL log
   in `data/raw/tcga_nsclc/_logs/download.jsonl`. Runs as a CLI (experiments), never inside
   FastAPI, never at app start-up.

### 5.4 Storage layout (all under git-ignored `data/raw/`)

```
data/raw/tcga_nsclc/
  metadata/   gdc_files_dr46.json  gdc_cases_dr46.json  gdc_annotations_dr46.json  gdc_status.json
  manifest/   selection_v1.csv  reserve_v1.csv  exclusions_v1.csv  selection_v1.sha256
  labels/     tcga_nsclc_luad_lusc_v1.csv          # validated label CSV (§8)
  qc/         slides_qc.csv  headers.jsonl
  slides/<file_id>/<file_name>.svs  (+ .verified.json)
  _logs/      download.jsonl
```

`slide_ref` = `tcga_nsclc/slides/<file_id>/<file_name>` (relative to `data/raw`, POSIX);
`slide_id` = `compute_slide_id(slide_ref)`. The class is never part of the path.

---

## 6. Data use, citation and acknowledgement (exact wording)

- **Open access:** "Some data in the GDC is open access, which means that no authentication
  or authorization is necessary to access it." ([GDC access](https://gdc.cancer.gov/access-data/data-access-processes-and-tools)).
  DX slide images are `access = open` (1,053/1,053).
- **Obligations for open-access users** ([GDC data access policies](https://gdc.cancer.gov/access-data/data-access-policies)):
  "Not attempt to identify individual human research participants from whom the data were
  obtained" and "Acknowledge in all oral or written presentations, disclosures, or
  publications the specific dataset(s) or applicable accession number(s) and the
  NIH-designated data repositories."
- **TCGA acknowledgement** ([NCI, Citing TCGA](https://www.cancer.gov/ccg/research/genome-sequencing/tcga/using-tcga-data/citing)):
  > "The results <published or shown> here are in whole or part based upon data generated
  > by the TCGA Research Network: https://www.cancer.gov/tcga."

  and "Moratoria on all cancer types are now lifted and all TCGA data are available
  without restrictions on their use in publications or presentations."
- **GDC citation:** Grossman RL, Heath AP, Ferretti V, Varmus HE, Lowy DR, Kibbe WA,
  Staudt LM. *Toward a Shared Vision for Cancer Genomic Data.* N Engl J Med 2016;375:1109–1112.
  doi:10.1056/NEJMp1607591.
- **Project wording to use** (README, report PDF footer, UI "About data"):
  "Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release
  46.0 (dbGaP phs000178). The results shown here are in whole or part based upon data
  generated by the TCGA Research Network: https://www.cancer.gov/tcga." (`phs000178` =
  `program.dbgap_accession_number` of TCGA-LUAD in `POST /projects`, verified 2026-09-28.)
- No licence restricts derived features/checkpoints beyond the above; the checkpoint's
  `training provenance` must record dataset = TCGA-NSCLC DR46 + selection hash.

---

## 7. Subset selection, sample size and honest expectations

### 7.1 Recommendation (v1)

- **One DX slide per patient** (lowest DX index; ties → lexicographic file name; sample
  code `01` only). Rationale: 96.8 % of patients have one DX slide anyway; slide-level
  metrics then equal patient-level metrics; patients with 7–10 slides cannot dominate
  training or evaluation; disk/extraction budget goes to more patients instead of more
  slides of the same patient. Keep `grouping: patient` regardless (free leakage guard).
- **Sampling frame:** 909 eligible patients (after §2.2), of which **794 (LUAD 427 /
  LUSC 367) are at the 28 dual-class institutions** — this is the frame.
- **Within-site balanced draw:** per institution `k_s = min(3, n_LUAD, n_LUSC)` patients
  of *each* class (seeded `random.Random(1337)` over sorted patient IDs); top up / trim
  deterministically (largest institutions first) to exactly 75 + 75.
  Simulated on DR46: **150 patients, 28 institutions, 126.9 GB**; IGC contributes 4+4,
  most others 3+3, small ones 1–2 per class. (The simulation applied `X_SAMPLE_TYPE` and
  `X_ANNOT` only; `X_METASTASIS_MIMIC` concerns TCGA-49-6743, TCGA-55-1595, TCGA-MP-A4TJ.)
- **Reserve list:** for each (institution, class) stratum draw 2 extra patients with the
  same seed, used only to replace `X_QC_*` failures (logged).
- **Test split:** whole institutions with `k_s = 3` chosen by the same seed until 15 + 15
  patients (simulated: 5 institutions, 30 patients = 20 %). **CV:** remaining 120
  patients in 5 site-preserved folds (simulated fold sizes 24/24/24/24/22, each
  class-balanced). For the single-split baseline, fold 0 = `val`, folds 1–4 = `train`.
- **100-patient fallback:** `k_s = min(2, …)` → 100 patients, 25 institutions, 89.2 GB.
- Freeze everything (GDC release, seed, exclusions, selection, reserve, split) in
  `manifest/`; the builder is deterministic given the frozen metadata JSON.

### 7.2 Sample size vs confidence-interval width (95 %)

Accuracy (Wilson), half-width in percentage points:

| n (test) | acc 0.80 | acc 0.85 | acc 0.90 |
|---:|---:|---:|---:|
| 20 | ±16.8 | ±15.4 | ±13.7 |
| 30 | ±13.9 | ±12.7 | ±11.1 |
| 50 | ±10.9 | ±9.9 | ±8.5 |
| 100 | ±7.8 | ±7.0 | ±6.0 |
| 150 | ±6.4 | ±5.7 | ±4.8 |
| 300 | ±4.5 | ±4.0 | ±3.4 |

AUC (Hanley–McNeil), balanced classes, half-width:

| n per class (N) | AUC 0.85 | AUC 0.90 | AUC 0.95 |
|---:|---:|---:|---:|
| 15 (30) | ±0.142 | ±0.117 | ±0.083 |
| 25 (50) | ±0.109 | ±0.090 | ±0.064 |
| 50 (100) | ±0.077 | ±0.063 | ±0.045 |
| 75 (150) | ±0.062 | ±0.051 | ±0.036 |
| 150 (300) | ±0.044 | ±0.036 | ±0.026 |

Minimum detectable paired AUC difference (α 0.05, power 0.8, AUC ≈ 0.90, inter-model
correlation 0.6, approximate): 0.149 (15/class), 0.115 (25/class), 0.080 (50/class),
0.066 (75/class). **Implication:** with the 30-patient test set the accuracy CI is ±11–13
pp; the paper's Table-5 ablation gaps (0.5–1.8 pp accuracy) are **far below detectable**
at 150 patients. Report ablations on pooled out-of-fold CV predictions (N = 120) with
bootstrap CIs and paired DeLong tests, described as underpowered; the one-time test is a
sanity check, not a ranking tool. If the user later wants power for ~0.05 AUC effects,
v2 ≈ 300 patients (`k_s` cap 6–8; ≈ 250 GB; still fits the disk).

### 7.3 Published reference performance (LUAD vs LUSC)

| Study | Features / model | Data & protocol | Result |
|---|---|---|---|
| [Lu et al. 2021, *Nat Biomed Eng* (CLAM)](https://pmc.ncbi.nlm.nih.gov/articles/PMC8711640/) | **ImageNet ResNet-50 truncated, 1024-d, 256 px @ 20×** (same as our baseline) + CLAM | TCGA 993 DX (507 LUAD/444 cases, 486 LUSC/452 cases) + CPTAC = 1,967 slides; 10-fold Monte-Carlo CV 80/10/10 by case | test AUC **0.956 ± 0.020**; independent BWH (131 slides) **0.975 ± 0.007** |
| [Shao et al. 2021 (TransMIL)](https://arxiv.org/html/2106.00908v2) | ImageNet ResNet-50 (1024→512) | 993 DX, 60/15/25 patient-level | **ABMIL acc 0.772 / AUC 0.866**; CLAM-SB 0.818/0.882; CLAM-MB 0.842/0.938; DSMIL 0.806/0.893; TransMIL 0.884/0.960 |
| [Wong, Hong, Yi 2024](https://arxiv.org/abs/2408.01167) | ImageNet-1K ResNet-50 + ABMIL; IN-21K ConvNeXt-B / Swin-B + ABMIL | 1,046 slides, 836/210 split, 20×, 224 px | ResNet-50 **85.1 % / 0.899**; ConvNeXt-B **87.9 % / 0.930**; Swin-B **85.7 % / 0.901** |
| [Coudray et al. 2018, *Nat Med*](https://www.nature.com/articles/s41591-018-0177-5) ([bioRxiv](https://www.biorxiv.org/content/10.1101/197574v1.full)) | Inception v3 tile classifier, 512 px @ 20× | TCGA 1,176 tumour (567 LUAD / 608 LUSC) + 459 normal slides (preparation type not stated in the text read — UNVERIFIED; normals must be frozen, §9) | LUAD vs LUSC AUC 0.947–0.950 (bioRxiv); 3-class average AUC 0.97 (abstract) |

**Honest expectation for v1** (≈ 96 training patients per fold, ImageNet ResNet-50-trunc +
gated ABMIL, site-preserved evaluation): AUC **≈ 0.85–0.93**, accuracy **≈ 0.78–0.88**,
with CIs from §7.2; results above ~0.95 on 30 test patients should trigger a leakage /
batch-shortcut review (scanner table, site probe) before being reported. Dual-path
ImageNet features may add a few points (Wong 2024: ConvNeXt-B +3 AUC points over
ResNet-50) — not detectable at this N.

---

## 8. Label CSV and task config (validated against the repo loaders)

### 8.1 CSV (`data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`)

Required by `wsi_ai.tasks.labels`: `slide_id, slide_ref, class_label, patient_id`
(grouping=patient); optional `split ∈ {train,val,test}`; every other column is preserved in
`LabeledSample.extra`. Rows below are real DR46 slides from the simulated selection; the
`slide_id`s were computed with `wsi_ai.slide_identity.compute_slide_id`, and the file
(with a scratch copy of the YAML in §8.2) passed `load_task_config` +
`load_labeled_dataset(..., data_dir=…)` (slide_id ↔ slide_ref check included). Both rows
are from the same institution, so they share a partition.

```csv
slide_id,slide_ref,patient_id,class_label,split,fold,site_id,tss_code,gdc_file_id,gdc_case_id,md5sum,file_size,sample_submitter_id,slide_submitter_id,project_id,primary_diagnosis,morphology_icdo3,gdc_data_release,selection_version
slide_0dcfde0ff703329d,tcga_nsclc/slides/7cd9562c-a336-4891-a690-81971a9746f0/TCGA-91-A4BD-01Z-00-DX1.2E575CAC-6AEB-4049-972A-EA43457A9C9D.svs,TCGA-91-A4BD,LUAD,train,2,abs_iupui,91,7cd9562c-a336-4891-a690-81971a9746f0,0d980584-4484-4063-8243-c3cd67f6f588,7eeb00d3426b4fcb30a01531e9e63ce5,620023933,TCGA-91-A4BD-01Z,TCGA-91-A4BD-01Z-00-DX1,TCGA-LUAD,"Adenocarcinoma, NOS",8140/3,46.0,v1
slide_ba10c78515eb7445,tcga_nsclc/slides/13a240c0-578b-492c-9577-3308b24d2d0a/TCGA-90-A4EE-01Z-00-DX1.3FC7A945-7D20-4A50-9D9E-436924F1A103.svs,TCGA-90-A4EE,LUSC,train,2,abs_iupui,90,13a240c0-578b-492c-9577-3308b24d2d0a,aa02aa9b-5786-463f-9db4-a9c20d31dc73,970ec09da41453dba34097f1507f2a3d,271461503,TCGA-90-A4EE-01Z,TCGA-90-A4EE-01Z-00-DX1,TCGA-LUSC,"Squamous cell carcinoma, NOS",8070/3,46.0,v1
```

(`split`/`fold` values above are illustrative.) Column rules: `patient_id` = case
`submitter_id`; `site_id` = slug of the normalised institution; `fold` ∈ 0–4 for CV rows,
empty for `split=test`; `split` = `test` for test institutions, `val` for fold 0, `train`
otherwise. Builder assertions (in addition to the loader's): one row per patient; no
institution in two partitions; per-partition class balance; md5/size match the manifest.

### 8.2 Task config (`experiments/configs/tcga_nsclc_luad_lusc.yaml`)

```yaml
# Real task: NSCLC histological subtype on TCGA open-access diagnostic slides.
task_id: tcga_nsclc_luad_lusc
task_name: "NSCLC histological subtype: LUAD vs LUSC (TCGA diagnostic FFPE H&E WSIs)"
description: >-
  Slide-level binary classification of primary lung adenocarcinoma (LUAD) vs lung
  squamous cell carcinoma (LUSC) on TCGA diagnostic (DX, FFPE) H&E whole-slide images,
  one slide per patient. Research / screening-support use only; not a diagnostic device.
label_source: >-
  NCI Genomic Data Commons open-access metadata, Data Release 46.0 (2026-08-10).
  class = cases.project.project_id (TCGA-LUAD -> LUAD, TCGA-LUSC -> LUSC), cross-checked
  against diagnoses.primary_diagnosis / diagnoses.morphology (ICD-O-3) of the diagnosis
  with diagnosis_is_primary_disease = true (allowlists in .planning/research/DATASET.md §2).
  Never derived from filenames, folder names or image content.
label_mapping:
  LUAD: 0
  LUSC: 1
prediction_unit: slide
grouping: patient          # one DX slide per patient, but patient grouping kept as a guard
dataset_manifest: ../../data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv

# ---- extra keys (preserved in TaskConfig.extra; used by builder, reports, UI "About data")
dataset:
  name: tcga_nsclc_luad_lusc_v1
  source: "NCI GDC, projects TCGA-LUAD + TCGA-LUSC"
  gdc_data_release: "46.0"
  gdc_filters: {data_type: "Slide Image", experimental_strategy: "Diagnostic Slide",
                data_format: SVS, access: open, sample_type: "Primary Tumor"}
  one_slide_per_patient: lowest_dx_index
  selection_seed: 1337
  per_site_per_class_cap: 3
  target_per_class: 75
  site_column: site_id
  fold_column: fold
  selection_manifest: ../../data/raw/tcga_nsclc/manifest/selection_v1.csv
  selection_manifest_sha256: null        # written by the builder; trainer should verify
  exclusions: [X_SAMPLE_TYPE, X_NOT_DX, X_MORPH, X_METASTASIS_MIMIC, X_ANNOT, X_QC]
  excluded_classes_note: "Solid Tissue Normal excluded: all TCGA lung normal slides are frozen (see DATASET.md §9)."
acknowledgement: >-
  The results shown here are in whole or part based upon data generated by the TCGA
  Research Network: https://www.cancer.gov/tcga.
```

Companion training config: copy `train_abmil.yaml` with `task_config:
tcga_nsclc_luad_lusc.yaml`, `features.patch_extraction` = `target_mpp` 0.5 / 256 px (plus the
new `mpp_tolerance`), `split.strategy: predefined`, `model_id: tcga_nsclc_abmil_resnet50trunc_v1`.

---

## 9. Why TCGA "Normal" (Solid Tissue Normal) is excluded

1. **Preparation-type shortcut (measured):** among TCGA-LUAD/LUSC slide images (3,220 in
   DR46: 2,167 "Tissue Slide", 1,053 "Diagnostic Slide"), all **591 Solid Tissue Normal
   slides (LUAD 244, LUSC 347) are `experimental_strategy = Tissue Slide`** (frozen
   TS/BS sections; `preservation_method` unknown 574, OCT 17). **Zero normal slides are DX
   (FFPE).** Every DX slide is tumour. A Normal class would therefore be identical to
   "frozen vs FFPE" — a model could score near-perfectly by detecting freezing artefacts.
2. Frozen sections show ice-crystal artefacts and poorer morphology than FFPE, and
   classifiers transfer poorly between the two domains (see the cryosection→FFPE
   style-transfer work, [Ozyoruk et al. 2022, PubMed 36564629](https://pubmed.ncbi.nlm.nih.gov/36564629/)).
3. Coudray et al. 2018 trained Normal/LUAD/LUSC on TCGA with 459 normal slides; their
   near-perfect normal-vs-tumour AUC (0.99) cannot separate biology from preparation type
   (our inference; the paper's own discussion of this was not verified).
4. D3 locks a binary DX/FFPE LUAD-vs-LUSC task; the paper's CT "Normal" class has no FFPE
   WSI counterpart in TCGA. Normal-vs-tumour would need an FFPE normal source (e.g.
   CPTAC or in-house) — out of scope, recorded as future work.

---

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| `target_mpp` rejects 20× slides with MPP > 0.5 | many slides fail extraction | `mpp_tolerance` fix + test before extraction (§4.2) |
| Scanner / scan-date batch correlated with project | inflated metrics even with site-disjoint test | record scanner/date/compression; scanner×class table; site/scanner probe; stratified test metrics |
| Magnification correlated with class (20× seen only in LUSC, 3/24 vs 0/25; small n) | native-20× vs downsampled-40× texture shortcut | header probe before selection and balance magnification within site × class, or exclude 20× slides in v1 and report; metrics stratified by magnification |
| J2K (MIRAX-converted) slides decode slowly | extraction time ↑ | pilot benchmark; `num_workers` 4; accept longer runs |
| GDC throughput/latency variable (1.4–60 s per small request observed) | download hours/days | resumable, idempotent downloader; run overnight; 2–4 parallel |
| GDC metadata changes between releases | irreproducible selection | freeze raw metadata JSON + selection manifest + release number + SHA-256 |
| Small N (150) | wide CIs, ablation underpowered | report CIs, pooled OOF CV, paired tests; option v2 ≈ 300 |
| Pen marks, folds, bubbles on DX slides detected as tissue | noisy bags | thumbnail contact-sheet QC; pen-ink hue filter as later improvement (frequency UNVERIFIED) |
| Silent candidate truncation at 100,000 | missing tissue | explicit error when cap reached |
| Disk fills while other work runs | failed writes | free-space guard in downloader; ~145 GB budget |
| GPU contention with Ollama (4 GB) | OOM | never co-run extraction and LLM; worker max-1 already |

---

## 11. Open questions for the user

1. Commit the frozen selection manifest + label CSV (public, de-identified GDC metadata,
   < 100 KB) to git for reproducibility, or keep them under git-ignored `data/raw/` and
   commit only the builder + SHA-256 (default here)?
2. 150 (default) or 100 patients for v1? Accept an optional v2 ≈ 300 for adequately
   powered ablations?
3. Include the rare metastasis-mimic morphologies (signet ring, clear cell; 3 patients)?
4. Run the pre-download header probe (4 Range requests, < 1 KB, per candidate) on all 909
   eligible patients (≈ 0.5–4 h of slow metadata requests at 4 parallel) so selection can
   balance magnification/scanner within site × class? Recommended, given the 20×-only-in-LUSC
   signal. If 20× proves rare (≈ 6 % in the sample), the simplest v1 is **40×-class only**
   (`X_MAG20`, MPP > 0.3 excluded) — the MPP-tolerance fix is still needed for app inference.

---

## 12. Recommendations for the roadmap

**Phase D1 — Dataset builder & pipeline fixes (torch-free, before any download)**
- Add torch-free `wsi_ai/datasets/gdc.py` (query, manifest TSV parsing, MD5, Content-Range
  parsing) + CLI `experiments/datasets/tcga_nsclc/build_selection.py`: fetch & freeze DR
  metadata JSON (files, cases, annotations, status), apply §2 policy, normalise
  institutions, draw the within-site balanced 150 (+ reserve), assign site-disjoint test +
  5 site-preserved folds, write `selection_v1.csv`, `exclusions_v1.csv`, label CSV (§8.1),
  SHA-256; unit tests on a synthetic metadata fixture (label mapping, exclusions,
  site-disjointness, class balance, determinism).
- Header probe (`probe_headers.py`, Range reads of the TIFF ImageDescription only): MPP,
  AppMag, ScanScope ID, scan date, compression for every eligible candidate →
  `qc/headers.jsonl`; selection then stratifies on (site, class, magnification) or applies
  `X_MAG20` (user decision, §11 Q4).
- Fix `target_mpp` tolerance (§4.2) and make candidate-cap truncation an error; tests.
- Add `experiments/configs/tcga_nsclc_luad_lusc.yaml` (§8.2).
- Status: IMPLEMENTED / SYNTHETIC-TESTED.

**Phase D2 — Download & QC**
- `experiments/datasets/tcga_nsclc/download.py` (§5.3): Range resume, MD5, atomic publish,
  sidecars, JSONL log, disk guard, 2–4 concurrent; `--limit 2` pilot first to measure MB/s.
- `qc_slides.py`: OpenSlide open, MPP/objective/levels, ImageDescription scanner/date/
  compression → `slides_qc.csv`; AppMag–MPP consistency flag; reserve replacement.
- Thumbnail contact sheet for manual QC; scanner×class and magnification×class tables.
- Add the TCGA acknowledgement + GDC citation to README/docs.
- Status target: REAL-VERIFIED (slides present, MD5 verified, QC table complete).

**Phase D3 — Patch manifests & feature caches (shared with Vision)**
- 10-slide pilot: tissue patches/slide, loader throughput at 20× vs 40× vs J2K, per-encoder
  patches/s; replace the §4.3–4.4 estimates.
- Run `prepare_features.py` for ResNet-50-trunc (baseline) then ConvNeXtV2 + Swin; the report
  lists failures per slide; no GPU overlap with Ollama.
- Status target: REAL-VERIFIED (feature caches for all 150).

**Phase D4 — Training / evaluation protocol**
- Add `site_preserved_kfold` split strategy (reads `fold`, asserts site-disjointness) next to
  `predefined`; pooled out-of-fold metrics with bootstrap CIs; paired DeLong for ablations.
- Baseline ResNet-50-trunc + ABMIL first; then the D1 ablation arms on the same folds.
- Bias checks: site probe, scanner probe, metrics stratified by scanner/magnification.
- One-time test on the 30 site-disjoint patients after model selection; report with CIs
  and §7.3 context. Status target: TRAINED-ON-REAL.

**Phase D5 — Productisation hooks**
- Register the selected checkpoint with provenance (DR46, selection SHA-256, split hash).
- UI "About data" panel + PDF footer: dataset name, release, TCGA acknowledgement,
  "screening support, not diagnosis"; never expose file paths (IDs only).
