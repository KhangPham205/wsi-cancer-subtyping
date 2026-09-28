# Research — Curated Knowledge Corpus (CORPUS) for ClinicGraphRAG-on-WSI

> **Area:** CORPUS · **Date:** 2026-09-28 · **Status:** planning research (no repo code changed)
> **Inputs:** `.planning/research/PAPER.md` (paper spec; §5 payload schema), `RETRIEVAL.md` §6
> (registry sketch, payload `chunk-payload/1.0`, chunker), `EVALUATION.md` §4 (gold set, provenance
> audit), `CODEBASE-INTEGRATION.md` (paths, `.gitignore`), `AGENTS.md` rules.
> **Question answered:** which documents may enter the allowlisted corpus that grounds LUAD-vs-LUSC
> screening-support explanations, under which licence terms, which sections, and how the corpus is
> governed. Facts were checked on 2026-09-28 against the URLs cited inline. **UNVERIFIED** marks
> anything I could not confirm directly.

---

## 0. Bottom line

1. **v1 allowlist: 20 documents from 8 publishers.** That is ≈ 48 k English words + ≈ 5 k Vietnamese
   words, ≈ 72 k tokens, ≈ 260–290 indexed chunks (including ≈ 50 one-term dictionary chunks), and
   ≈ 6 MB of raw files. The corpus is tiny, so embedding and indexing cost does not matter.
2. **Backbone: US-government text.** This means the NCI PDQ NSCLC summaries (HP + patient), three
   NCI fact sheets, the NCI Dictionary of Cancer Terms (keyless JSON API) and three CDC pages. On top of
   that come **six PMC Open Access CC BY / CC BY-NC articles** for the IHC, molecular testing, tissue
   sampling and MDT specifics that NCI does not cover (the PDQ HP names IHC but no marker panel), **two
   StatPearls chapters** (CC BY-NC-ND 4.0), **two NHS pages** (OGL v3.0, the only verified open source
   with explicit urgent-symptom wording) and the **Bộ Y tế guideline 4825/QĐ-BYT** (VI), non-treatment
   sections only.
3. **Hard excludes, with the reason recorded in the registry:**
   - **NCCN:** the EULA forbids AI use and scraping.
   - **ESMO** guidelines and patient guides, including the Vietnamese one: all rights reserved;
     Elsevier TDM reservation.
   - **WHO/IARC Blue Books.**
   - **MedlinePlus A.D.A.M.** encyclopedia.
   - **American Cancer Society**, including its Vietnamese PDFs.
   - "Free to read but not CC" papers: Yatabe 2019, Travis 2013, Nicholson 2022, Lindeman 2018,
     Coudray 2018.
4. **Drug dosages exist in the candidate sources.** Examples: the PDQ HP treatment sections contain
   "Pemetrexed (500 mg/m²) and cisplatin (75 mg/m²)" and "durvalumab (10 mg/kg)" (69 dose mentions in
   the stage IV section alone). The Bộ Y tế treatment chapter has mg/m² regimens. Policy: **drop at
   three layers** (section allowlist, block regex, index assertion). Never tag-and-keep.
5. **Blocker to fix before any fetch:** `data/knowledge/` is **not git-ignored today**. Running
   `git check-ignore -v data/knowledge/raw/x.html` on 2026-09-28 matched nothing, because only
   `data/raw/*`, `data/processed/`, `data/models/` and `data/jobs/` are ignored.
6. **Access changed in 2026:**
   - The **PMC OA Web Service was retired** (legacy files removed the week of 2026-08-24). Use
     **E-utilities `efetch` (JATS)**, OAI-PMH, BioC or the PMC Cloud Service.
   - **Bookshelf (StatPearls) allows automated download only through the LitArch FTP.** The whole
     StatPearls archive is one 2.0 GB tarball, so acquire the two chapters **manually**.
   - **No public PDQ summary API** exists today, and the PDQ XML syndication link returns 404. PDQ
     XML exists inside the LitArch tarball `pdqcis_NBK82221.tar.gz` (427 MB), but fetching the two
     cancer.gov HTML pages is simpler.
7. **Vietnamese:** I found **no freely licensed Vietnamese patient-facing lung-cancer text.** The Bộ Y
   tế guideline is the only VI source. Its legal basis is Article 15 of the IP Law ("văn bản hành
   chính"), and that interpretation is **UNVERIFIED**. VI patient wording must therefore come from
   generation, a **project-authored EN↔VI glossary** and **safety templates**, all reviewed.

---

## 1. What the corpus must cover

The intents come from `EVALUATION.md` §4.1. The corpus supplies the evidence; the classifier alone
supplies the label (PAPER.md §1).

| # | Intent | Content needed | v1 sources (§4) |
|---|--------|----------------|-----------------|
| 1 | Subtype explanation (histology basics) | ADC gland formation/mucin, peripheral location; SqCC keratinisation, central bronchi, smoking link | PDQ HP "Cellular and Molecular Classification"; PMC5581350; StatPearls ×2; CDC basics; PDQ patient "types"; Dictionary |
| 2 | What typically happens next (confirmation) | Pathologist review of tissue; biopsy routes; second opinion; staging work-up | PDQ HP "Diagnosis" ("an experienced lung cancer pathologist must review the pathological material"); NCI pathology-report fact sheet; PDQ patient biopsy/spread-tests; NHS "Tests and next steps"; PMC10608158; Bộ Y tế "Chẩn đoán" |
| 3 | Tests (IHC, molecular) | TTF-1/napsin A vs p40/CK5/6; EGFR/ALK/ROS1/… and PD-L1 testing; sample adequacy | PMC5876647; PMC8141968; PMC10948551; NCI Biomarker Testing; CDC treatment page (molecular testing paragraph); Bộ Y tế |
| 4 | Specialists / MDT | Roles of pathologist, pulmonologist, thoracic surgeon, medical and radiation oncologist, radiologist; tumour board | NCI Dictionary role terms (all verified to exist); PMC8525055; NHS "Referral to a specialist" |
| 5 | Treatment overview, framed as "what typically happens" | Modality names only, no drugs or doses | CDC treatment page (no drug names or doses, verified). The PDQ Treatment Option Overview is **excluded in v1** because it lists drugs and PD-L1 thresholds. This intent is deliberately thin |
| 6 | What the AI output, heatmap and confidence mean | Not in any external source | **First-party** explainer text (§5.4), `evidence_type: project_statement`, never cited as clinical evidence |
| 7 | Urgent symptoms | Coughing blood, struggling to breathe, chest pain, and when to call emergency services | NHS symptoms ("Call 999 or go to A&E if: you're struggling to breathe…"); CDC symptoms; PDQ patient symptoms. The locale emergency number (VN **115**, US 911) comes from the safety template, not from retrieval |
| 8 | Terminology | biopsy, FFPE, H&E, IHC, squamous, staging… | NCI Dictionary API (EN; ES exists; **no VI**); project EN↔VI glossary |

---

## 2. Reuse rules applied

Each source is judged on six operations:

- **S**: store a local copy.
- **I**: chunk and embed it (index).
- **D**: display a verbatim excerpt (web and PDF).
- **T**: display a translation or adaptation.
- **G**: ground the LLM, which paraphrases with a citation.
- **Q**: commit short quotes to git (KG evidence quotes, RETRIEVAL.md §8.3).

General rules:

- **Free to read is not the same as licensed.** Only an explicit licence or public-domain statement
  counts. Europe PMC showing `isOpenAccess=N`, or no CC `license_ref` in the JATS, means the source
  is cite-only.
- **Explicit AI or TDM prohibitions are binding**, even for local, non-commercial academic use
  (NCCN, Elsevier TDMRep).
- **Images and figures are always excluded.** PDQ: "Images in this summary are used with permission
  … for use within the PDQ summaries only". NCI: "Most photographs and illustrations … are protected
  by copyright".
- **Third-party tables inside public-domain documents are excluded.** The PDQ HP TNM tables 1–4
  (869 words) are "Reprinted with permission from AJCC: … AJCC Cancer Staging Manual. 8th ed.".
- A translation is an **adaptation** under CC and OGL. D4 already keeps evidence in its source
  language. VI answers are new text that cites EN evidence. Verbatim VI renderings of excerpts are
  shown only where T is allowed.

| Licence class | S | I | D | T | G | Q | Attribution / conditions (verified text) |
|---|:-:|:-:|:-:|:-:|:-:|:-:|---|
| NCI text (`LicenseRef-NCI-free-of-copyright`) | ✓ | ✓ | ✓ | ✓ + notice | ✓ | ✓ | "all text within NCI products is free of copyright and may be reused without our permission"; credit NCI and link using the product title; the translation notice is mandatory (§3.1); PDQ trademark rule (§3.1) — [cancer.gov/policies/copyright-reuse](https://www.cancer.gov/policies/copyright-reuse) |
| CDC (`LicenseRef-CDC-public-domain`) | ✓ | ✓ | ✓ unaltered | ✗ | ✓ | ✓ | "Source: CDC"; state that the use "does not imply endorsement by CDC, ATSDR, HHS or the United States Government"; "may not change the substantive content"; note that the material is available at no charge on the agency website — [cdc.gov/other/agencymaterials.html](https://www.cdc.gov/other/agencymaterials.html) |
| CC BY 4.0 | ✓ | ✓ | ✓ | ✓ mark changes | ✓ | ✓ | author, title, licence link, "changes made" |
| CC BY-NC 4.0 | ✓ | ✓ | ✓ | ✓ mark changes | ✓ | ✓ | as CC BY, non-commercial only (flag if the project is ever commercialised) |
| CC BY-NC-ND 4.0 (StatPearls) | ✓ | ✓ | ✓ verbatim | ✗ | ✓ (paraphrase is a policy gray zone, §8) | ✓ verbatim | no adapted material may be shared |
| OGL v3.0 (NHS) | ✓ | ✓ | ✓ + "as at" date | adapted-attribution only | ✓ | ✓ | unmodified: "Information from the NHS website" + "as at DDMMYY", plus a prominent statement "Information from the NHS website is licensed under the Open Government Licence v3.0". Adapted or translated: "Contains public sector information licensed under the Open Government Licence v3.0." and **must not** be attributed to NHS — [nhs.uk terms §3.6](https://www.nhs.uk/our-policies/terms-and-conditions/) |
| VN administrative text (`LicenseRef-VN-IPL-Art15`) | ✓ | ✓ | ✓ | n/a (source is VI) | ✓ | ✓ | cite Bộ Y tế + decision numbers; legal basis **UNVERIFIED** (§3.10) |
| Proprietary / all rights reserved | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | bibliographic citation in docs only |

---

## 3. Source-by-source assessment

### 3.1 NCI PDQ "Non-Small Cell Lung Cancer Treatment" — HP and Patient versions

| Item | Health Professional | Patient |
|---|---|---|
| URL | https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq | https://www.cancer.gov/types/lung/patient/non-small-cell-lung-treatment-pdq |
| Publisher | NCI, PDQ® Adult Treatment Editorial Board | same |
| Last updated | **2025-05-15** ("Latest Updates to This Summary (05/15/2025)") | **2025-05-16** |
| IDs | PMID 26389304; Bookshelf NBK65865 | PMID 26389355 |
| Format / size | HTML, 830 KB raw; ≈ 69 k words total | HTML; ≈ 9.9 k words total |
| Language | en (es exists) | en |

Measured per-section word counts for the HP version (h2), with the regex count of `mg` doses:
- General Information: 2,761 words, 0 doses.
- Cellular & Molecular Classification: 1,001 words, 0 doses.
- Stage Information: 3,520 words, 0 doses, but it includes the 869-word AJCC tables.
- Treatment Option Overview: 1,120 words (drug names, PD-L1 thresholds).
- The "Treatment of Stage …" sections: 148–21,757 words each, **152 dose mentions in total**.

Patient version:
- General Information: 3,004 words.
- Stages: 3,029 words.
- Treatment Option Overview: 1,472 words, with a 13-drug-name list.
- Stage-specific treatment sections: 83–308 words each.

Decisions:
- **HP include:**
  - General Information: Pathogenesis, Risk Factors, Clinical Presentation, Diagnosis.
  - Cellular & Molecular Classification: Tumor Types › Squamous cell carcinoma, Adenocarcinoma;
    Molecular Features.
  - Stage Information: General Staging Evaluation only.
- **HP exclude:**
  - Incidence and Mortality, Prognostic Factors, Screening (CT screening, not our meaning), Anatomy.
  - Large cell, neuroendocrine and sarcomatoid tumour types (off-label).
  - The AJCC TNM tables (third-party copyright) and the Revised International Staging text.
  - All treatment sections (dosage), the "Current Clinical Trials" blocks, the "About/Latest
    Updates" boilerplate, figures and reference lists.
  - Net size: ≈ 3.5 k words.
- **Patient include:** General Information key points:
  - the types of NSCLC and the smoking risk factor;
  - signs and symptoms;
  - the tests that examine the lungs;
  - "If lung cancer is suspected, you will have a biopsy";
  - tests to find spread;
  - "Some people decide to get a second opinion".

  **Exclude** prognosis, Stages (stage definitions invite stage speculation), the Treatment Option
  Overview (drug list) and all treatment sections. Net size: ≈ 2.8 k words.
- **PDQ reuse policy (verbatim, from the page):** "PDQ is a registered trademark. Although the
  content of PDQ documents can be used freely as text, it cannot be identified as an NCI PDQ cancer
  information summary unless it is presented in its entirety and is regularly updated." The preferred
  citation is "PDQ® Adult Treatment Editorial Board. PDQ Non-Small Cell Lung Cancer Treatment.
  Bethesda, MD: National Cancer Institute. Updated <MM/DD/YYYY>. Available at: <url>. Accessed
  <MM/DD/YYYY>. [PMID: 26389304]". The digital credit line is "… was originally published by the
  National Cancer Institute". Translation statement (reuse page): "The National Cancer Institute
  (NCI) does not endorse this translation and no endorsement by NCI should be inferred."
  **Consequence:** the UI labels these as "Excerpt from …", with the preferred citation, and never as
  "NCI PDQ summary". A VI view that cites NCI shows the non-endorsement statement.
- **API/XML availability:**
  - [cancer.gov/syndication](https://www.cancer.gov/syndication) now lists only RSS, the Dictionary
    widget and the Clinical Trials Search API.
  - The PDQ content-partners page links an "NCI Content Syndication Program" (`/node/13430`) that
    returns **404**.
  - A search-engine snippet said NCI is "not accepting new syndication partners" and content is "not
    currently being updated". That is **UNVERIFIED**, although consistent with no update since
    May 2025.
  - Machine-readable PDQ exists in the NLM LitArch OA subset: `pdqcis_NBK82221.tar.gz`, 427 MB,
    Last-Modified 2026-09-27
    ([file_list.csv](https://ftp.ncbi.nlm.nih.gov/pub/litarch/file_list.csv)).
  - **Recommendation:** fetch the two HTML pages. cancer.gov `robots.txt` allows `*`.
- **Staleness:** the summaries are 16 months old. This matters little because treatment is excluded.
  The fresher 2024–2025 PMC reviews cover new biomarkers.

### 3.2 NCI Dictionary of Cancer Terms (API)

- UI: https://www.cancer.gov/publications/dictionaries/cancer-terms. API source:
  [github.com/NCIOCPL/glossary-api](https://github.com/NCIOCPL/glossary-api) (pushed 2026-07-22).
- Verified keyless endpoints (2026-09-28):
  - `GET https://webapis.cancer.gov/glossary/v1/Terms/search/Cancer.gov/Patient/en/{term}?matchType=Begins&size=N`
  - `GET https://webapis.cancer.gov/glossary/v1/Terms/Cancer.gov/Patient/en/{termId}`. Example:
    `46216` = adenocarcinoma, with `definition.text`, pronunciation and `otherLanguages` (es).
  - Later calls timed out intermittently, so fetch with retries and back-off.
- Terms verified to exist (Patient/en):
  - Subtypes: adenocarcinoma, squamous cell carcinoma, non-small cell lung cancer, large cell
    carcinoma.
  - Tests and lab: immunohistochemistry, hematoxylin and eosin staining, biomarker testing, PD-L1,
    EGFR/EGFR gene.
  - Procedures: biopsy, biopsy specimen, fine-needle aspiration biopsy, bronchoscopy,
    mediastinoscopy, lymph node, lymph node biopsy.
  - People and care: pathologist, pulmonologist, thoracic surgeon, medical oncologist, radiation
    oncologist, radiologist, multidisciplinary, tumor board review, second opinion.
  - Other: staging, staging system, metastasis, hemoptysis, artificial intelligence.
  - **Not found:** TTF-1, napsin, "formalin" (so FFPE needs the glossary).
- Licence: NCI text (§2). Chunking: **one chunk per term** (`evidence_type: terminology`), exempt
  from the chunker's 120-token minimum.

### 3.3 Other NCI and CDC pages

| source | URL | Date on page | Words (page) | Use |
|---|---|---|---|---|
| NCI "Surgical Pathology Reports" | https://www.cancer.gov/about-cancer/diagnosis-staging/diagnosis/pathology-reports-fact-sheet | Reviewed 2022-08-08 | 2,242 | how tissue is obtained and examined, gross/microscopic/diagnosis, molecular results, second opinion → intents 2–4 |
| NCI "Biomarker Testing for Cancer Treatment" | https://www.cancer.gov/about-cancer/treatment/types/biomarker-testing-cancer-treatment | Updated 2021-12-14 | 2,538 | biomarker testing explained (exclude the US cost section) → intent 3 |
| NCI "Cancer Staging" | https://www.cancer.gov/about-cancer/diagnosis-staging/staging | Reviewed 2022-10-14 | 1,110 | what staging is and how it is determined (general, not the patient's stage) |
| NCI "Lung Cancer—Patient Version" | https://www.cancer.gov/types/lung | none | 661 | **hub page, link-only** (navigation, no substantive text) |
| CDC "Lung Cancer Basics" | https://www.cdc.gov/lung-cancer/about/index.html | Updated 2026-05-12 | ≈ 400 | NSCLC types (ADC "in cells in the alveoli … that make mucus"; SqCC "in the thin, flat cells lining the large airways") |
| CDC "Symptoms of Lung Cancer" | https://www.cdc.gov/lung-cancer/symptoms/index.html | 2026-05-12 | ≈ 300 | 7 symptoms; "talk to your doctor"; no emergency guidance |
| CDC "Treatment of Lung Cancer" | https://www.cdc.gov/lung-cancer/treatment/index.html | 2026-05-12 | ≈ 500 | modalities, oncologist, second opinion, "Molecular testing (also called tumor or biomarker testing)"; no drug names or doses. Exclude the CAM section |

- CDC returned **HTTP 403 to `curl`** (bot protection), while WebFetch succeeded. Plan for
  `acquisition: manual` (browser save) with the sha256 pinned.
- CDC "does not imply endorsement" and "no substantive change" rules: display verbatim only, T = ✗.

### 3.4 MedlinePlus (NLM)

- **Public domain (NLM-authored):** "Summaries on health topic pages", Genetics pages, medical test
  information and NLM-watermarked images. Attribution: "Courtesy of MedlinePlus from the National
  Library of Medicine" ([usingcontent](https://medlineplus.gov/about/using/usingcontent/)).
- **Copyrighted:** "Any content from the A.D.A.M. Medical Encyclopedia" and ASHP drug monographs.
  Example: https://medlineplus.gov/ency/article/007194.htm ("Non-small cell lung cancer", review date
  2026-01-29, A.D.A.M.) → **EXCLUDE**.
- The health-topic summary at https://medlineplus.gov/lungcancer.html is two sentences, and most of
  the page links A.D.A.M. articles → **link-only**.
- MedlinePlus Genetics "Lung cancer" (https://medlineplus.gov/genetics/condition/lung-cancer/) is
  public domain and ≈ 2.4 k words incl. nav. It covers the three NSCLC subtypes and their cells of
  origin → **v1.1 candidate** (genetics focus; overlaps PMC5581350).
- The MedlinePlus Vietnamese page (https://medlineplus.gov/languages/vietnamese.html) links only
  **American Cancer Society** PDFs ("After a Lung Cancer Diagnosis", VI). ACS terms: all content
  copyrighted; reuse needs written permission via permissionrequest@cancer.org (search-derived
  summary of https://www.cancer.org/about-us/policies/content-usage.html; direct fetch returned 406
  → **UNVERIFIED** wording) → **EXCLUDE**.

### 3.5 NHS website (added because no US-government page gives explicit urgent-symptom routing)

- "Symptoms of lung cancer": https://www.nhs.uk/conditions/lung-cancer/symptoms/. Reviewed
  2026-08-20; next review 2029-08-20; ≈ 570 words.
  - "Urgent advice: … if: you've coughed up blood …".
  - "Immediate action required: Call 999 or go to A&E if: you're struggling to breathe … you have pain
    in your chest or upper back".
- "Tests and next steps": https://www.nhs.uk/conditions/lung-cancer/tests-and-next-steps/ (reviewed
  2026-08-20; ≈ 450 words; covers MRI/PET/biopsy/genetic testing and says "your specialist team
  decide[s]").
- Licence: OGL v3.0 with NHS-specific conditions (§2): refresh every 7 days, or show "as at DDMMYY".
  **We show the `retrieved_at` date.** Translation counts as adaptation.
- UK numbers (999/111) must never be surfaced as advice. The safety template supplies the locale
  number, and 999/111 strings are masked in displayed excerpts. Masking modifies the text, so these
  chunks get `display_allowed: false` and are **used for grounding only**. This is a UI/safety policy
  hook.

### 3.6 WHO/IARC Blue Books — EXCLUDE

*Thoracic Tumours*, 5th ed. (2021): © IARC, all rights reserved. It is sold in print and as a
subscription at https://tumourclassification.iarc.who.int/ (search-derived). Only cite it through the
OA reviews that summarise it.

### 3.7 NCCN — EXCLUDE (strongest prohibition found)

EULA §3(A), verbatim from https://www.nccn.org/end-user-license-agreement: "you shall not (a) copy,
transfer, distribute, make available, reproduce, scrape, digest, process, modify or create derivative
works of any part of the NCCN Content, (b) use NCCN Content as an input to, or in connection with any
development, testing, training, exploitation or support of, any artificial intelligence (AI) software
or other model …". This covers the NCCN Patient Guidelines, including the Vietnamese
`nsclcearly-patient-vi.pdf`. Add `nccn.org` to the domain denylist.

### 3.8 ESMO — EXCLUDE

- The 2025 CPG "Early and locally advanced non-small-cell lung cancer" (Annals of Oncology,
  doi:10.1016/j.annonc.2025.08.003) is not CC. Crossref licence entries: Elsevier TDM user licence and
  `https://www.elsevier.com/legal/tdmrep-license` (via `api.crossref.org`).
- A search snippet reports "All rights are reserved, including those for text and data mining, AI
  training" (page fetch 403 → wording **UNVERIFIED**).
- The site footer says "All rights reserved worldwide".
- The **Vietnamese ESMO patient guide** (https://dam.esmo.org/image/upload/v1682319297/VI-Non-Small-Cell-Lung-Cancer-Guide-for-Patients-Vietnamese_na9lx0.pdf,
  translated by Bệnh viện Ung bướu Hà Nội) states "© Bản quyền năm 2019 của European Society for
  Medical Oncology. Đã được đăng ký bản quyền trên toàn thế giới." → exclude. It is a **permission
  request candidate** for v2, because it would fill the VI patient-facing gap.

### 3.9 PMC Open Access articles

Licences were verified on 2026-09-28 by two methods: the Europe PMC REST `license` field, and the
`ali:license_ref` in JATS fetched with E-utilities `efetch db=pmc`. Word counts are for the `<body>`
from that JATS.

| PMCID | Article | Type | Licence | Body words | Useful sections | Decision |
|---|---|---|---|---:|---|---|
| **PMC5876647** | Inamura K. *Update on Immunohistochemistry for the Diagnosis of Lung Cancer.* Cancers (Basel) 2018. doi:10.3390/cancers10030072 | review | **CC BY 4.0** | 4,015 | §2 Adenocarcinoma vs Squamous Cell Carcinoma; §4 ALK, ROS1, EGFR; §5 PD-L1 | **v1** (drop §6 mesothelioma, §7 NUT) |
| **PMC5581350** | Inamura K. *Lung Cancer: Understanding Its Molecular Pathology and the 2015 WHO Classification.* Front Oncol 2017. doi:10.3389/fonc.2017.00193 | review | **CC BY 4.0** | 3,347 | Definition of ADC and SqCC; invasiveness; SqCC; comprehensive molecular profiling | **v1**, flag `classification_edition: WHO-2015` (drop neuroendocrine/SCLC) |
| **PMC8141968** | Chang S, et al. *Molecular biomarker testing for NSCLC: consensus statement of the Korean Cardiopulmonary Pathology Study Group.* J Pathol Transl Med 2021. doi:10.4132/jptm.2021.03.23 | consensus | **CC BY-NC 4.0** | 5,428 | which genes; which samples; adequacy; who to test; reporting | **v1**, `jurisdiction: KR` (drop MFDS-approval paragraphs) |
| **PMC10948551** | Hofman P, et al. *Current challenges and practical aspects of molecular pathology for NSCLC.* Virchows Arch 2024. doi:10.1007/s00428-023-03651-1 | review | **CC BY 4.0** | 5,540 | routine biomarkers; pre-analytics; pathologist's role | **v1** (drop "biomarkers of response to targeted therapies…" and "treatment of early stage") |
| **PMC8525055** | Guirado M, et al. *Quality indicators and excellence requirements for a multidisciplinary lung cancer tumor board (Spanish Lung Cancer Group).* Clin Transl Oncol 2022. doi:10.1007/s12094-021-02712-8 | consensus review | **CC BY 4.0** | 6,842 | staff; roles of core and extended members; meeting organisation | **v1**, `jurisdiction: ES` |
| **PMC10608158** | Lalić N, et al. *Invasive Diagnostic Procedures from Bronchoscopy to Surgical Biopsy — Optimization of NSCLC Samples for Molecular Testing.* Medicina (Kaunas) 2023. doi:10.3390/medicina59101723 | review | **CC BY 4.0** | 4,142 | cryobiopsy, EBUS-TBNA, mediastinoscopy, TTNA, rebiopsy | **v1** |
| PMC4417108 | Gurda GT, et al. *Utility of five commonly used IHC markers TTF-1, Napsin A, CK7, CK5/6 and P63 …: 246 FNA cases.* Clin Transl Med 2015. doi:10.1186/s40169-015-0057-2 | primary study | CC BY 4.0 (resolves RETRIEVAL.md's UNVERIFIED) | 4,919 | marker performance | optional v1.1 |
| PMC8814972 | Chen H, et al. *IHC markers to diagnose primary SqCC of the lung: meta-analysis of DTA.* Ther Adv Med Oncol 2022. doi:10.1177/17588359211065152 | meta-analysis | CC BY-NC 4.0 | 4,280 | p40/p63/CK5/6 accuracy | optional |
| PMC11899415 | Steinestel K, Arndt A. *Current Biomarkers in NSCLC — The Molecular Pathologist's Perspective.* Diagnostics 2025. doi:10.3390/diagnostics15050631 | review | CC BY 4.0 | 5,196 | specimen types; PD-L1; DNA/RNA biomarkers | optional (fresher list) |
| PMC13171280 | Tanvir I, et al. *IHC as a Cornerstone in Lung Cancer Diagnosis: Subtyping Based on the 2021 WHO Classification …* World J Oncol 2026. doi:10.14740/wjon2757 | single-centre study | CC BY 4.0 | 3,578 | WHO 2021 IHC framing | optional |
| PMC11904499 | Shen Y, et al. *Differences between LUAD and LUSC: driver genes, therapeutic targets, clinical efficacy.* Genes Dis 2025 | review | CC BY 4.0 | 9,723 | therapy-heavy | not v1 |
| PMC5719606 | Walia R, et al. *p40 & TTF-1 panel for NSCLC-NOS.* Indian J Med Res 2017 | primary study | CC BY-NC-SA | – | – | not v1 (SA) |

**Cite-only (no CC licence; Europe PMC `isOpenAccess=N`):**
- Yatabe 2019, *Best Practices Recommendations for Diagnostic IHC in Lung Cancer*, JTO (PMC6422775).
- Travis 2013, *Diagnosis of lung cancer in small biopsies and cytology* (PMC4509741).
- Nicholson 2022, *The 2021 WHO Classification of Lung Tumors*, JTO, doi:10.1016/j.jtho.2021.11.003.
- Lindeman 2018, CAP/IASLC/AMP molecular testing guideline.
- Coudray 2018, Nat Med (PMC9847512, author manuscript).

**PMC access rules (2026):** "The PMC Cloud Service, PMC OAI-PMH Service, E-Utilities and BioC API
are the only services that may be used for automated retrieval of PMC content"
([pmc.ncbi.nlm.nih.gov/tools/textmining](https://pmc.ncbi.nlm.nih.gov/tools/textmining/)). The OA
Web Service "is no longer available" (https://pmc.ncbi.nlm.nih.gov/tools/oa-service/). OAI-PMH is
limited to 3 requests/s. Verified working call:
`https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=5876647&retmode=xml`.

### 3.10 StatPearls (NCBI Bookshelf)

- **NBK519578** "Lung Adenocarcinoma": Europe PMC first publication 2026-03-23.
  https://www.ncbi.nlm.nih.gov/books/NBK519578/
- **NBK564510** "Squamous Cell Lung Cancer": 2024. https://www.ncbi.nlm.nih.gov/books/NBK564510/
- Also found: NBK562307 "Non–Small Cell Lung Cancer" (2023) and NBK482357 "Lung Cancer" (2026).
- Licence: **CC BY-NC-ND 4.0**. This comes from search-result text; the pages served a reCAPTCHA to
  both curl and WebFetch → re-verify on manual acquisition.
- Automated access: "The NLM LitArch FTP service is the only service that may be used for automated
  downloading of content from this open access subset"
  ([NBK554837](https://www.ncbi.nlm.nih.gov/books/NBK554837/), search-derived). StatPearls is in
  LitArch as `statpearls_NBK430685.tar.gz`, **2.0 GB** (Last-Modified 2026-09-27) → acquire the two
  chapters **manually**, using the browser's print/save or the chapter PDF.
- Sections: StatPearls' standard template, with exact headings **UNVERIFIED** for these two chapters.
  - **Include:** Introduction, Etiology, Pathophysiology, Histopathology, History and Physical,
    Evaluation, Differential Diagnosis, Deterrence and Patient Education, Enhancing Healthcare Team
    Outcomes.
  - **Exclude:** Continuing Education Activity, Treatment/Management, Staging (TNM table),
    Prognosis, Complications, Review Questions, References, figures.

### 3.11 Wikipedia — reference-only in v1

- Licence **CC BY-SA 4.0**, verified via the `siteinfo rightsinfo` API for en and vi.
- EN articles:
  - "Adenocarcinoma of the lung": 43.7 KB, last revision 2026-08-11.
  - "Squamous-cell carcinoma of the lung": 16.9 KB, 2025-11-17.
  - "Non-small-cell lung cancer": 63.3 KB, 2026-08-16.
- VI article "Ung thư phổi": 53.0 KB, 2026-08-12. No VI NSCLC-subtype articles exist.
- A tertiary, volatile source with share-alike obligations. **Not indexed.** Humans may use it to
  cross-check VI terminology for the glossary.

### 3.12 Vietnamese sources

- **Bộ Y tế, "Hướng dẫn chẩn đoán và điều trị ung thư phổi không tế bào nhỏ"**:
  - Issued with **Quyết định 4825/QĐ-BYT, 06/08/2018**, signed by Thứ trưởng Nguyễn Viết Tiến.
  - Amended by **1248/QĐ-BYT, 04/04/2019**, which changes only the "Sơ đồ xét nghiệm chẩn đoán"
    wording on T790M ([hethongphapluat](https://hethongphapluat.com/quyet-dinh-1248-qd-byt-nam-2019-sua-doi-huong-dan-chan-doan-va-dieu-tri-ung-thu-phoi-khong-te-bao-nho-tai-quyet-dinh-4825-qd-byt-do-bo-truong-bo-y-te-ban-hanh/dieu-1)).
  - Status "còn hiệu lực"; no replacement found for 2024–2026
    ([luatvietnam](https://luatvietnam.vn/y-te/quyet-dinh-4825-qd-byt-2018-huong-dan-dieu-tri-ung-thu-phoi-khong-te-bao-nho-165851-d1.html)).
  - Structure (luatvietnam summary; headings **UNVERIFIED**):
    - Đại cương.
    - Chẩn đoán (lâm sàng, hình ảnh, mô bệnh học, hóa mô miễn dịch, sinh học phân tử, PD-L1, TNM 8th
      tables).
    - Điều trị (regimens **with mg/m² doses**).
    - Theo dõi và tiên lượng.
    - Length ≈ 20–25 pages.
  - **Include** Đại cương and Chẩn đoán (without the TNM tables). **Exclude** Điều trị and tiên lượng.
  - **Legal basis:** Luật SHTT Article 15(2) and Nghị định 17/2023/NĐ-CP Article 8 exclude "văn bản
    quy phạm pháp luật, văn bản hành chính …" from copyright
    ([lsvn.vn](https://lsvn.vn/doi-tuong-nao-khong-thuoc-pham-vi-bao-ho-quyen-tac-gia-1683458018-a130123.html)).
    Whether an expert-authored "tài liệu chuyên môn ban hành kèm theo Quyết định" counts as a
    "văn bản hành chính" is **UNVERIFIED legal interpretation**. The supervisor must confirm this,
    and the decision goes into the review record.
  - **Acquisition:** no stable official host was found.
    - The Đà Nẵng Sở Y tế download link returns 404.
    - The Sông Mã hospital (.gov.vn) PDF returns HTTP 500.
    - The Tuyên Quang page lists "4285/QĐ-BYT" (sic) as a .doc.
    - Commercial legal databases (thuvienphapluat, luatvietnam, hieuluat) host the text, but their
      own site terms may restrict copying.
    - → `acquisition: manual` from a .gov.vn host, status `pending_acquisition`.
- **Excluded VI candidates:** NCCN VI patient guide (EULA); ESMO VI patient guide (© 2019); ACS VI
  PDFs (©); VI Wikipedia (not indexed). Hospital sites such as Bệnh viện K and Vinmec are assumed
  copyrighted (**UNVERIFIED**, not checked individually), so they need a permission request.

---

## 4. v1 allowlist (20 documents)

| # | `source_id` | Document | Publisher | Updated / year | Licence | Format · acquisition | Lang | Included scope | ≈ Words | Intents |
|---|---|---|---|---|---|---|---|---|---:|---|
| 1 | `nci_pdq_nsclc_treatment_hp` | NSCLC Treatment (PDQ®)–HP | NCI | 2025-05-15 | NCI | HTML · http | en | §3.1 HP include-list | 3,500 | 1,2,3 |
| 2 | `nci_pdq_nsclc_treatment_patient` | NSCLC Treatment (PDQ®)–Patient | NCI | 2025-05-16 | NCI | HTML · http | en | General Information key points | 2,800 | 1,2,7 |
| 3 | `nci_fs_pathology_reports` | Surgical Pathology Reports | NCI | 2022-08-08 | NCI | HTML · http | en | all Q&A | 1,900 | 2,3,4 |
| 4 | `nci_biomarker_testing` | Biomarker Testing for Cancer Treatment | NCI | 2021-12-14 | NCI | HTML · http | en | all but cost | 2,000 | 3 |
| 5 | `nci_cancer_staging` | Cancer Staging | NCI | 2022-10-14 | NCI | HTML · http | en | all | 800 | 2,8 |
| 6 | `nci_dictionary_terms` | Dictionary of Cancer Terms (≈ 50 curated terms) | NCI | live API | NCI | JSON · API | en | term list §3.2 | 2,000 | 4,8 |
| 7 | `cdc_lung_cancer_basics` | Lung Cancer Basics | CDC | 2026-05-12 | CDC PD | HTML · manual | en | all | 400 | 1 |
| 8 | `cdc_lung_cancer_symptoms` | Symptoms of Lung Cancer | CDC | 2026-05-12 | CDC PD | HTML · manual | en | all | 300 | 7 |
| 9 | `cdc_lung_cancer_treatment` | Treatment of Lung Cancer | CDC | 2026-05-12 | CDC PD | HTML · manual | en | all but CAM | 450 | 3,5 |
| 10 | `pmc5876647_inamura2018_ihc` | Update on IHC for Diagnosis of Lung Cancer | MDPI | 2018 | CC BY 4.0 | JATS · efetch | en | §1–5, 8 | 3,300 | 1,3 |
| 11 | `pmc5581350_inamura2017_who` | Molecular Pathology and 2015 WHO Classification | Frontiers | 2017 | CC BY 4.0 | JATS · efetch | en | ADC/SqCC parts | 3,000 | 1 |
| 12 | `pmc8141968_kcpsg2021_biomarker` | Korean consensus on biomarker testing | JPTM | 2021 | CC BY-NC 4.0 | JATS · efetch | en | Q&A sections | 5,000 | 3 |
| 13 | `pmc10948551_hofman2024_molpath` | Molecular pathology for NSCLC | Springer | 2024 | CC BY 4.0 | JATS · efetch | en | non-therapy sections | 4,500 | 3,4 |
| 14 | `pmc8525055_guirado2022_mdt` | Lung cancer MDT quality indicators | Springer | 2022 | CC BY 4.0 | JATS · efetch | en | staff/roles/meetings | 5,500 | 4 |
| 15 | `pmc10608158_lalic2023_sampling` | Diagnostic procedures → molecular testing | MDPI | 2023 | CC BY 4.0 | JATS · efetch | en | all but rebiopsy-after-TKI | 3,800 | 2,3 |
| 16 | `statpearls_nbk519578_luad` | Lung Adenocarcinoma | StatPearls | 2026-03-23 | CC BY-NC-ND 4.0 | HTML/PDF · manual | en | §3.10 include-list | 3,000* | 1,2,3 |
| 17 | `statpearls_nbk564510_lusc` | Squamous Cell Lung Cancer | StatPearls | 2024 | CC BY-NC-ND 4.0 | HTML/PDF · manual | en | §3.10 include-list | 2,500* | 1,2,3 |
| 18 | `nhs_lung_cancer_symptoms` | Symptoms of lung cancer | NHS (DHSC) | 2026-08-20 | OGL-UK-3.0 | HTML · http/manual | en | all; grounding-only | 350 | 7 |
| 19 | `nhs_lung_cancer_tests_next_steps` | Tests and next steps | NHS (DHSC) | 2026-08-20 | OGL-UK-3.0 | HTML · http/manual | en | all | 300 | 2,3 |
| 20 | `byt_qd4825_2018_nsclc_vi` | HD chẩn đoán & điều trị UTPKTBN (4825/QĐ-BYT; sửa đổi 1248/QĐ-BYT) | Bộ Y tế | 2018/2019 | VN-IPL-Art15 (UNVERIFIED) | PDF/DOC · manual | vi | Đại cương + Chẩn đoán (no TNM, no Điều trị) | 5,000* | 1,2,3 |

\* **UNVERIFIED** estimates (the page was blocked or not yet acquired).

**Size estimate:**
- ≈ 48 k EN words ≈ 65 k tokens (words × 1.35, RETRIEVAL.md §6.3) plus ≈ 5 k VI words ≈ 7–8 k tokens.
  The VI ratio is **UNVERIFIED**.
- ≈ 72 k tokens / 380-token target, plus overlap, gives **≈ 210–240 prose chunks**. With ≈ 50 term
  chunks the total is **≈ 260–290 points**.
- Raw storage ≈ 6 MB (the PDQ HP HTML alone is 830 KB). Normalised text ≈ 0.35 MB.
- **Language mix:** EN ≈ 90 %, VI ≈ 10 %. VI questions therefore retrieve mostly EN evidence, which
  requires cross-lingual retrieval (RETRIEVAL.md).

**Known gaps:**
1. VI patient-facing text: glossary, templates and a v2 ESMO/Bệnh viện K permission request.
2. Vietnam-specific urgent-care wording (template).
3. An OA review built on WHO 2021: PMC13171280 is optional; otherwise PDQ and Nicholson are cite-only.
4. "AI output meaning" (first-party text).

---

## 5. Registry: `knowledge/sources.yaml`

### 5.1 Location

**Path discrepancy to reconcile:** CODEBASE-INTEGRATION.md uses `kb/sources.yaml` and `data/kb`,
while RETRIEVAL.md uses `knowledge/sources.yaml` and `data/knowledge/raw/`. This file recommends
RETRIEVAL.md's layout.

```
knowledge/                                   # in git: metadata and our own words only
  sources.yaml                               # this registry (approved and excluded sources)
  reviews/<source_id>.md                     # licence/section review record (quotes, URLs, date, approver)
  firstparty/ai_output_explainer.{en,vi}.md  # project-authored (MIT), evidence_type: project_statement
  glossary/nsclc_terms.en-vi.yaml            # project-authored bilingual glossary (reviewed)
  safety/urgent_symptoms.en-vi.yaml          # deterministic templates incl. locale emergency numbers
  CHANGELOG.md                               # corpus_version history
data/knowledge/                              # git-ignored
  raw/<source_id>/<source_version>/<original file>  + fetch.json (url, status, headers, retrieved_at, sha256)
  normalized/<source_id>/<source_version>/doc.json  + exclusions.json (dropped blocks + reason)
data/indexes/rag/<index_id>/                 # built index + manifest (RETRIEVAL.md)
```

### 5.2 Schema (`sources/1.0`; validated by a torch-free Pydantic model in `wsi_ai.knowledge.registry`)

| Field | Type | Req | Rule / meaning |
|---|---|:-:|---|
| `schema_version` (file) | `"sources/1.0"` | ✓ | build refuses unknown versions |
| `corpus_id`, `corpus_version` (file) | str, CalVer `YYYY.MM.N` | ✓ | bumped on any change that affects the index (§6.2) |
| `labels` (file) | list[str] | ✓ | must equal the task `label_mapping` keys (`[LUAD, LUSC]`) |
| `source_id` | slug `^[a-z0-9_]{3,64}$` | ✓ | stable allowlist key; `EVALFIXTURE_` / `synthetic_` prefixes rejected unless in test mode |
| `status` | enum `proposed, approved, pending_acquisition, active, revoked, excluded` | ✓ | only `active` enters an index; `excluded` entries document denials permanently |
| `title`, `publisher` | str | ✓ | exact as published |
| `url` | https URL | ✓ | canonical public URL (never a local path); `alt_urls` optional |
| `identifiers` | {pmcid, pmid, doi, nbk, decision_no} | – | used for citation and retraction checks |
| `format` | enum `html, jats_xml, json_api, pdf, doc` | ✓ | selects the normaliser |
| `acquisition` | enum `http, efetch, api, manual` | ✓ | `manual` requires `fetch.acquired_by` |
| `language` | BCP-47 (`en`, `vi`) | ✓ | never auto-detected |
| `audience` | enum `patient, health_professional, mixed` | ✓ | lets templates prefer patient text |
| `jurisdiction` | ISO country or `INTL` | ✓ | e.g. NHS=`GB`, BYT=`VN`, KCPSG=`KR` |
| `publication_year` | int | ✓ | paper payload field; a source without it is not allowlisted |
| `source_version` | str | ✓ | upstream "Updated/Reviewed" date or version; with `fetch.sha256` it forms the exact version |
| `evidence_type` | enum (RETRIEVAL.md §6.4) + `project_statement` | ✓ | guideline_recommendation / evidence_summary / review / primary_study / reference_text / terminology / patient_education |
| `evidence_level` | str | – | e.g. "PDQ levels of evidence where stated", "consensus statement", "not graded" |
| `guideline_context` | str | ✓ | short name used in payload `"{context} — {top section}"` (paper field) |
| `classification_edition` | str | – | e.g. `WHO-2015`, `WHO-2021` |
| `licence.id` | SPDX or `LicenseRef-*` | ✓ | enum: `LicenseRef-NCI-free-of-copyright`, `LicenseRef-CDC-public-domain`, `CC-BY-4.0`, `CC-BY-NC-4.0`, `CC-BY-NC-ND-4.0`, `OGL-UK-3.0`, `LicenseRef-VN-IPL-Art15`, `LicenseRef-proprietary` |
| `licence.url`, `licence.verified_at`, `licence.verified_quote` | str, date, str (≤ 300 chars) | ✓ | evidence for the decision; re-checked at re-fetch |
| `licence.permissions` | {store, index, display_excerpt, display_translation, ground_llm, quote_in_repo, commercial} | ✓ | booleans or `notice_required`; the UI/KG must obey them |
| `attribution.citation` | template str | ✓ | placeholders `{retrieved_at}`, `{section}` |
| `attribution.credit_line`, `attribution.translation_notice`, `attribution.adapted_attribution`, `attribution.as_at_required` | str / bool | – | NCI credit and non-endorsement; OGL adapted wording; NHS "as at" date |
| `default_applicable_labels` | list ⊆ `labels` | ✓ | per-section override allowed |
| `sections` | list of {`path` \| `match_prefix`, `topic`, `applicable_labels`?} | ✓ | **include-list**. Heading paths are matched after NFC and whitespace normalisation |
| `excluded_sections` | list of {`path` \| `match_prefix` \| `match`, `reason`} | ✓ | reasons: `dosage, treatment_regimen, prognosis, third_party_copyright, off_label, off_topic, jurisdiction, boilerplate, figure` |
| `excluded_block_types` | list | ✓ | default `[figure, image, caption, reference_list, navigation]` |
| `unknown_heading_policy` | `fail` | ✓ | a heading in neither list fails the build, so upstream additions are never ingested silently |
| `fetch` | {method, retrieved_at, sha256, bytes, http_last_modified, etag, acquired_by} | ✓ after pin | written by `sources fetch` / `sources pin`, not by hand |
| `review` | {proposed_by, approved_by, approved_at, record} | ✓ for active | `record` → `knowledge/reviews/<source_id>.md` |
| `refetch` | {cadence_days, on_change: `re-review`} | ✓ | §6.3 |
| `exclusion` (status=excluded) | {reason, evidence_url, evidence_quote, checked_at} | ✓ | e.g. NCCN EULA §3(A) |

Validation also enforces:
- `licence.id` = `LicenseRef-proprietary` ⇒ `status: excluded`.
- `display_translation: false` ⇒ the UI never renders a VI excerpt of that source.
- Every `active` source has a review record.
- `url` host is not on the **domain denylist**: `nccn.org`, `esmo.org`, `annalsofoncology.org`,
  `iarc.who.int`, `tumourclassification.iarc.who.int`, `cancer.org`, `medlineplus.gov/ency/`,
  `cancerresearchuk.org`.

### 5.3 Example entries

```yaml
schema_version: "sources/1.0"
corpus_id: nsclc_luad_lusc
corpus_version: "2026.10.0"
labels: [LUAD, LUSC]
sources:
  - source_id: nci_pdq_nsclc_treatment_hp
    status: approved
    title: "Non-Small Cell Lung Cancer Treatment (PDQ®)–Health Professional Version"
    publisher: "National Cancer Institute (PDQ® Adult Treatment Editorial Board)"
    url: "https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq"
    identifiers: {pmid: "26389304", nbk: "NBK65865"}
    format: html
    acquisition: http
    language: en
    audience: health_professional
    jurisdiction: US
    publication_year: 2025
    source_version: "2025-05-15"
    evidence_type: evidence_summary
    evidence_level: "PDQ levels of evidence where stated"
    guideline_context: "NCI PDQ NSCLC (HP)"
    licence:
      id: LicenseRef-NCI-free-of-copyright
      url: "https://www.cancer.gov/policies/copyright-reuse"
      verified_at: "2026-09-28"
      verified_quote: "Unless otherwise indicated, all text within National Cancer Institute (NCI) products is free of copyright and may be reused without our permission."
      permissions: {store: true, index: true, display_excerpt: true, display_translation: notice_required,
                    ground_llm: true, quote_in_repo: true, commercial: true}
    attribution:
      citation: "PDQ® Adult Treatment Editorial Board. PDQ Non-Small Cell Lung Cancer Treatment. Bethesda, MD: National Cancer Institute. Updated 05/15/2025. Available at: https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq. Accessed {retrieved_at:%m/%d/%Y}. [PMID: 26389304]"
      credit_line: "Non-Small Cell Lung Cancer Treatment (PDQ®)–Health Professional Version was originally published by the National Cancer Institute."
      translation_notice: "The National Cancer Institute (NCI) does not endorse this translation and no endorsement by NCI should be inferred."
    default_applicable_labels: [LUAD, LUSC]
    sections:   # heading paths to be confirmed by the HTML normaliser spike (RETRIEVAL.md S4)
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Pathogenesis"], topic: overview}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Risk Factors"], topic: overview}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Clinical Presentation"], topic: overview}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Diagnosis"], topic: care_pathway}
      - {path: ["Cellular and Molecular Classification of NSCLC", "Tumor Types", "Squamous cell carcinoma"], topic: histopathology, applicable_labels: [LUSC]}
      - {path: ["Cellular and Molecular Classification of NSCLC", "Tumor Types", "Adenocarcinoma"], topic: histopathology, applicable_labels: [LUAD]}
      - {path: ["Cellular and Molecular Classification of NSCLC", "Molecular Features"], topic: molecular_testing}
      - {path: ["Stage Information for NSCLC", "General Staging Evaluation"], topic: staging_workup}
    excluded_sections:
      - {path: ["Stage Information for NSCLC", "AJCC Stage Groupings and TNM Definitions"], reason: third_party_copyright}
      - {path: ["Stage Information for NSCLC", "The Revised International System for Staging Lung Cancer"], reason: off_topic}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Prognostic Factors"], reason: prognosis}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Screening"], reason: off_topic}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Incidence and Mortality"], reason: off_topic}
      - {path: ["General Information About Non-Small Cell Lung Cancer (NSCLC)", "Anatomy"], reason: off_topic}
      - {path: ["Cellular and Molecular Classification of NSCLC", "Tumor Types", "Large cell carcinoma"], reason: off_label}
      - {path: ["Cellular and Molecular Classification of NSCLC", "Tumor Types", "Neuroendocrine tumors"], reason: off_label}
      - {match_prefix: "Cellular and Molecular Classification of NSCLC > Tumor Types > Carcinomas with pleomorphic", reason: off_label}
      - {path: ["Treatment Option Overview for NSCLC"], reason: treatment_regimen}
      - {match_prefix: "Treatment of ", reason: dosage}
      - {match: "Current Clinical Trials", reason: off_topic}
      - {path: ["Latest Updates to This Summary (05/15/2025)"], reason: boilerplate}
      - {path: ["About This PDQ Summary"], reason: boilerplate}
    excluded_block_types: [figure, image, caption, reference_list, navigation]
    unknown_heading_policy: fail
    fetch: {method: http, retrieved_at: null, sha256: null, bytes: null, http_last_modified: null, etag: null}
    review: {proposed_by: "curator", approved_by: null, approved_at: null, record: "knowledge/reviews/nci_pdq_nsclc_treatment_hp.md"}
    refetch: {cadence_days: 90, on_change: re-review}

  - source_id: pmc5876647_inamura2018_ihc
    status: approved
    title: "Update on Immunohistochemistry for the Diagnosis of Lung Cancer"
    publisher: "MDPI (Cancers)"
    url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC5876647/"
    identifiers: {pmcid: PMC5876647, pmid: "29538329", doi: "10.3390/cancers10030072"}
    format: jats_xml
    acquisition: efetch        # eutils efetch db=pmc id=5876647 retmode=xml
    language: en
    audience: health_professional
    jurisdiction: INTL
    publication_year: 2018
    source_version: "2018-03-14"
    evidence_type: review
    evidence_level: "narrative review, not graded"
    guideline_context: "Inamura 2018 (IHC review)"
    classification_edition: WHO-2015
    licence:
      id: CC-BY-4.0
      url: "https://creativecommons.org/licenses/by/4.0/"
      verified_at: "2026-09-28"
      verified_quote: "Licensee MDPI, Basel, Switzerland. This article is an open access article distributed under the terms and conditions of the Creative Commons Attribution (CC BY) license"
      permissions: {store: true, index: true, display_excerpt: true, display_translation: true,
                    ground_llm: true, quote_in_repo: true, commercial: true}
    attribution:
      citation: "Inamura K. Update on Immunohistochemistry for the Diagnosis of Lung Cancer. Cancers (Basel). 2018. doi:10.3390/cancers10030072. CC BY 4.0."
      adapted_attribution: "Translated/adapted from Inamura K. (2018), CC BY 4.0; changes were made."
    default_applicable_labels: [LUAD, LUSC]
    sections:
      - {path: ["1. Introduction"], topic: ihc}
      - {path: ["2. Adenocarcinoma vs. Squamous Cell Carcinoma"], topic: ihc}
      - {path: ["4. ALK, ROS1, and EGFR"], topic: molecular_testing}
      - {path: ["5. PD-L1 (CD274)"], topic: pdl1}
      - {path: ["8. Conclusions and Future Directions"], topic: ihc}
    excluded_sections:
      - {path: ["3. Neuroendocrine Markers"], reason: off_label}
      - {path: ["6. Lung Carcinoma vs. Malignant Mesothelioma"], reason: off_label}
      - {path: ["7. NUT Carcinoma"], reason: off_label}
    excluded_block_types: [figure, caption, reference_list]
    unknown_heading_policy: fail
    refetch: {cadence_days: 180, on_change: re-review}   # also: retraction/correction check

  - source_id: byt_qd4825_2018_nsclc_vi
    status: pending_acquisition
    title: "Hướng dẫn chẩn đoán và điều trị ung thư phổi không tế bào nhỏ"
    publisher: "Bộ Y tế (Việt Nam)"
    url: "https://luatvietnam.vn/y-te/quyet-dinh-4825-qd-byt-2018-huong-dan-dieu-tri-ung-thu-phoi-khong-te-bao-nho-165851-d1.html"  # replace with an official .gov.vn host on acquisition
    identifiers: {decision_no: "4825/QĐ-BYT (06/08/2018); amended 1248/QĐ-BYT (04/04/2019)"}
    format: pdf
    acquisition: manual
    language: vi
    audience: health_professional
    jurisdiction: VN
    publication_year: 2018
    source_version: "4825-2018+1248-2019"
    evidence_type: guideline_recommendation
    guideline_context: "Bộ Y tế HD UTPKTBN 2018"
    licence:
      id: LicenseRef-VN-IPL-Art15
      url: "https://lsvn.vn/doi-tuong-nao-khong-thuoc-pham-vi-bao-ho-quyen-tac-gia-1683458018-a130123.html"
      verified_at: null        # requires supervisor confirmation of the Art. 15(2) interpretation
      permissions: {store: true, index: true, display_excerpt: true, display_translation: true,
                    ground_llm: true, quote_in_repo: true, commercial: false}
    attribution:
      citation: "Bộ Y tế. Hướng dẫn chẩn đoán và điều trị ung thư phổi không tế bào nhỏ (ban hành kèm theo Quyết định số 4825/QĐ-BYT ngày 06/8/2018; sửa đổi theo Quyết định số 1248/QĐ-BYT ngày 04/4/2019)."
    default_applicable_labels: [LUAD, LUSC]
    sections:           # headings UNVERIFIED until the document is acquired
      - {match_prefix: "I. ĐẠI CƯƠNG", topic: overview}
      - {match_prefix: "II. CHẨN ĐOÁN", topic: care_pathway}
    excluded_sections:
      - {match_prefix: "III. ĐIỀU TRỊ", reason: dosage}
      - {match: "TNM", reason: third_party_copyright}
      - {match: "tiên lượng", reason: prognosis}
    unknown_heading_policy: fail

  - source_id: nccn_guidelines_nsclc
    status: excluded
    title: "NCCN Clinical Practice Guidelines in Oncology: NSCLC (and NCCN Guidelines for Patients, incl. VI)"
    publisher: "National Comprehensive Cancer Network"
    url: "https://www.nccn.org/"
    licence: {id: LicenseRef-proprietary}
    exclusion:
      reason: "EULA §3(A) prohibits copying/scraping and any AI use"
      evidence_url: "https://www.nccn.org/end-user-license-agreement"
      evidence_quote: "use NCCN Content as an input to, or in connection with any development, testing, training, exploitation or support of, any artificial intelligence (AI) software"
      checked_at: "2026-09-28"
```

### 5.4 First-party content

A project-authored file (glossary, "what the AI output means", urgent-symptom template) is registered
with the following settings:
- `publisher: "This project"`;
- `licence.id: MIT` (repo LICENSE);
- `evidence_type: project_statement`;
- `status: active` only after review.

It may be retrieved for intent 6 and used for terminology. It is **never** displayed as clinical
evidence or counted as grounding in faithfulness metrics. Urgent-symptom text is inserted
deterministically by the safety layer and is not retrieved.

---

## 6. Governance

### 6.1 Approving additions

1. The curator opens a PR with:
   - a `status: proposed` entry;
   - `knowledge/reviews/<source_id>.md`, containing:
     - the licence URL plus a verbatim quote and the date;
     - AI/TDM clause search result;
     - the image and third-party-table check;
     - the section include/exclude lists with reasons;
     - a dosage-scan count from a dry-run normalisation;
     - the language, audience and jurisdiction;
     - the intents covered.
2. The reviewer approves by setting `approved_by` and `approved_at`. For this student project that
   is the project owner. **A second approval (the supervisor) is required** for:
   - any licence other than NCI, CDC, CC BY or CC BY-NC;
   - any `manual` acquisition;
   - any VI legal-basis source.
3. CI (pytest, torch-free) runs:
   - schema validation;
   - the denylist check;
   - "every active source has a review record";
   - "no `EVALFIXTURE_`/`synthetic_` source in the production registry";
   - "`git ls-files data/` contains only README files";
   - "no text block > 300 characters under `knowledge/` outside `firstparty/` and `reviews/`". This
     guards against pasting copyrighted text into git.
4. Denials stay in the file as `status: excluded`, so a rejected source cannot be re-proposed without
   seeing the prior decision.

### 6.2 Versioning

- **`corpus_version`** (CalVer `YYYY.MM.N`) is bumped when a source is added, revoked or re-versioned,
  or when any section rule changes. The change is logged in `knowledge/CHANGELOG.md`.
- **Per-source exact version** = `source_version` + `fetch.sha256`.
  `doc_id = "doc_" + sha256(source_id + source_sha256)[:16]` (RETRIEVAL.md §6.3).
- Raw directories `data/knowledge/raw/<source_id>/<source_version>/` are **immutable**. A new
  upstream version gets a new directory. The old one is kept while any stored report or gold-set span
  references it.
- Index manifests record `corpus_version` and `corpus_fingerprint`. Every web answer and PDF report
  stores `corpus_version`, plus `source_version` and `retrieved_at` per citation.
- EVALUATION.md gold spans reference `(source_id, source_version, offsets, span_sha256)`, so a
  re-fetch forces span re-resolution before the next evaluation. **The corpus is frozen for the
  one-time test evaluation.**

### 6.3 Re-fetch policy

- **Never automatic, never at app start-up or at request time.** A developer runs
  `python -m wsi_ai.knowledge.sources check`. It sends a HEAD/conditional GET, compares
  ETag/Last-Modified and sha256, and for PMC compares the JATS `<license>` and checks for retraction
  or correction notices (Europe PMC `pubTypeList`). Run it before each milestone freeze and at the
  `refetch.cadence_days` interval (NCI/CDC 90 d; PMC/StatPearls 180 d; BYT 365 d or when a new
  Quyết định is announced).
- On change, `sources fetch` writes a new version directory, and `sources diff` reports:
  - headings added or removed (unknown headings fail under `unknown_heading_policy: fail`);
  - changed licence text;
  - the change in dosage-scan counts.

  Then **re-review → pin → rebuild → re-run the index–registry audit** (EVALUATION.md §4.6).
- NHS/OGL: we do not refresh every 7 days. Displayed NHS excerpts carry "as at {retrieved_at:DDMMYY}",
  as the NHS terms allow.
- Manual sources (CDC, StatPearls, BYT, NHS fallback): the curator saves the file into `raw/` and runs
  `sources pin --manual --acquired-by <name>`, which records the sha256.
- **Revocation:** `status: revoked` removes the source at query time without a rebuild (RETRIEVAL.md
  check 1). The next build drops it.

### 6.4 Keeping copyrighted text out of git

- **Change `.gitignore` first.** Use `data/*` + `!data/raw/README.txt` (as CODEBASE-INTEGRATION.md
  proposes), or at minimum add `data/knowledge/` and `data/indexes/`.
- Only the registry, review records (short quotes ≤ 300 characters), first-party texts and hashes
  live in git.
- KG evidence quotes (RETRIEVAL.md §8.3) are allowed only from sources with
  `permissions.quote_in_repo: true`. All v1 sources qualify; proprietary sources never do.
- Test fixtures are synthetic, project-authored documents (`synthetic_`/`EVALFIXTURE_` prefixes).
  They are never real excerpts and never reported as performance.
- Built indexes and normalised text are artifacts under `data/`, rebuildable from the registry and
  raw files.

### 6.5 Drug-dosage sections: drop, never tag-and-keep

1. **Curation (section level):** every treatment or regimen section is in `excluded_sections` with
   reason `dosage` or `treatment_regimen`. `unknown_heading_policy: fail` stops new treatment sections
   from slipping in.
2. **Normalisation (block level):** a block is dropped if it matches either of these patterns:

   EN
   ```
   \b\d+([.,]\d+)?\s?(mg|mcg|µg|g|mL|IU|units?)(\s?/\s?(m2|m²|kg|day|d))?\b
   AUC\s?\d | \b\d+(\.\d+)?\s?Gy\b | every \d+ (days|weeks) | q\d+w | (once|twice) daily | BID | TID
   ```

   VI
   ```
   \b\d+([.,]\d+)?\s?(mg|mcg|µg|g|ml|UI|đơn vị)(\s?/\s?(m2|m²|kg|ngày))?\b | liều | chu kỳ | mỗi \d+ tuần | ngày\s?\d+(,\s?\d+)+
   ```

   A block is also dropped if it contains a drug-name *list*, i.e. ≥ 3 lexicon hits (lexicon from
   the PDQ patient targeted-therapy list plus NCI Drug Dictionary names). Near-miss exceptions such
   as imaging `mSv` and PD-L1 percentages are whitelisted. Dropped blocks go to `exclusions.json`
   with the reason and are **never embedded**.
3. **Index assertion:** `flags.contains_dosage == false` on every payload (RETRIEVAL.md check 9). A
   post-build audit re-runs the regexes over all indexed text and must report **0**.
4. **Generation:** the post-generation EN/VI filters (GENERATION-SAFETY area) remain the final
   layer.
5. **Test:** a synthetic fixture containing doses yields zero dose-bearing chunks. The real-corpus
   audit count goes into the milestone report.

### 6.6 Attribution rendering (UI and PDF)

- Every displayed excerpt shows:
  - the source language text, verbatim;
  - `attribution.citation`;
  - `section`;
  - `retrieved_at`;
  - the licence badge;
  - the credit line.
- NCI citations viewed in VI mode also show `translation_notice`.
- CDC excerpts show the no-endorsement statement.
- NHS excerpts show "Information from the NHS website, as at DDMMYY".
- The About page carries these site-level statements:
  - "Information from the NHS website is licensed under the Open Government Licence v3.0";
  - the CDC no-charge / no-endorsement statement;
  - the NCI credit.
- `display_translation: false` sources (CDC, StatPearls) never get a VI rendering of their excerpt
  text.

---

## 7. Risks

- **R1 — Vietnamese legal basis (BYT):** if the Art. 15 interpretation is rejected, VI evidence drops
  to zero. Mitigation: request permission from Bộ Y tế / Cục QLKCB, or keep it cite-only. The
  EN-only evidence path still works (D4).
- **R2 — Manual acquisition drift:** CDC, StatPearls, NHS and BYT are saved by hand, which risks
  wrong versions and unrecorded dates. Mitigation: `sources pin --manual` with sha256 and
  `acquired_by`.
- **R3 — CC BY-NC-ND paraphrase gray zone (StatPearls):** LLM summaries of ND material may be judged
  "adapted material". Mitigation: StatPearls is at most 2 of 20 sources, and its facts are
  duplicated in CC BY sources. It can be dropped without loss of coverage.
- **R4 — Jurisdiction mismatch:** US/UK/KR/ES practice is presented to VN users. Examples: NHS
  999/111, the Korean MFDS assay rules, US cost statements. Mitigation: `jurisdiction` tag, exclusion
  of jurisdiction-specific sections, and a template-level "practice varies by country and hospital".
- **R5 — Stale PDQ:** last updated May 2025, and the syndication status is unclear. Mitigation:
  treatment is excluded; 2023–2025 PMC reviews cover biomarkers.
- **R6 — Classification drift:** PMC5581350 uses the WHO 2015 classification. The core ADC/SqCC
  criteria were retained in 2021 (per Nicholson 2022, cite-only). Tag the edition, and optionally add
  PMC13171280.
- **R7 — Evidence-set imbalance:** HP-level text dominates (≈ 70 %), and VI answers must be
  generated in plain language from it.
- **R8 — Access fragility:** NCBI moved PMC services in Aug 2026, cancer.gov's syndication link is
  404, CDC blocks curl and the NCI glossary API intermittently timed out. Mitigation: raw copies are
  pinned locally, so a fetch failure never affects runtime.

## 8. Open questions

1. Will the supervisor accept the Article 15(2) basis for the 4825/QĐ-BYT annex? And does an official
   .gov.vn PDF exist? Kcb.vn and moh.gov.vn were not reachable by search.
2. Should the project request permission for the **ESMO VI patient guide** (© ESMO 2019; translated by
   Bệnh viện Ung bướu Hà Nội) or Bệnh viện K patient pages, to fill the VI patient-facing gap in v2?
3. Is the project strictly non-commercial? CC BY-NC sources (PMC8141968, StatPearls) depend on this.
4. Should NHS chunks be grounding-only (`display_allowed: false`) or displayed verbatim with 999/111
   intact plus a locale warning? This is a UI/safety decision.
5. Should the PDQ patient "Treatment Option Overview" (modality descriptions minus drug lists) be
   added in v1.1 to strengthen intent 5?
6. Registry path: `knowledge/` (RETRIEVAL.md) or `kb/` (CODEBASE-INTEGRATION.md)? Pick one before
   implementation.

## 9. UNVERIFIED items

- StatPearls chapter section headings and word counts. The CC BY-NC-ND 4.0 licence comes only from
  search-result text, because the pages were behind reCAPTCHA.
- Bộ Y tế 4825 headings, page count and an official host URL. The Art. 15 applicability.
- ESMO 2025 CPG "all rights reserved incl. TDM/AI training" wording (the Crossref TDM licence URLs are
  verified).
- The ACS terms wording (search-derived).
- The IARC Blue Book terms (search-derived).
- The claim that NCI is "not accepting new syndication partners / content not currently being
  updated".
- The NHS Website Content API terms (not checked).
- VI token ratio (≈ 1.5 tokens/word).
- The copyright status of Vietnamese hospital websites.
- CDC page word counts (from the WebFetch summary, not a direct parse).

---

## 10. Recommendations for the roadmap

**Phase KB-0: Corpus preconditions (now, before any code; no data downloaded by agents)**
- Fix `.gitignore` (`data/*` + `!data/raw/README.txt`) and add a test asserting that
  `git ls-files data/` holds only README files.
- Settle the registry path (`knowledge/`).
- Create `knowledge/sources.yaml` with the 20 v1 entries (§4) and the excluded entries (NCCN, ESMO
  CPG and VI guide, IARC, A.D.A.M., ACS, Wikipedia-as-evidence, and the non-CC journal papers).
- Write the 20 review records.
- Get the supervisor's decision on BYT Art. 15 and on non-commercial status.
- The user manually acquires the CDC ×3, StatPearls ×2, NHS ×2 and BYT files.

**Phase KB-1: Registry, fetch and pin tooling (torch-free, `wsi_ai.knowledge`)**
- Build the Pydantic `sources/1.0` model and the validator (denylist, licence enum, permissions,
  review record, prefixes).
- Build the CLI `python -m wsi_ai.knowledge.sources {validate,fetch,pin,check,diff}` with these
  fetchers:
  - cancer.gov/NHS HTML (http);
  - PMC through E-utilities `efetch db=pmc` (JATS; ≤ 3 req/s; the optional `tool`/`email` parameters
    come from user-set environment variables and are never hard-coded);
  - the NCI glossary API (retry/back-off);
  - a `manual` pin.
- Store everything under `data/knowledge/raw/<source_id>/<source_version>/`.
- Fetching never happens at API start-up. The FastAPI process only reads the registry.
- Tests use synthetic fixtures only (SYNTHETIC-TESTED).

**Phase KB-2: Normalisation with curation rules**
- Write parsers for:
  - cancer.gov HTML (h2/h3/h4 section paths; drop figures, "Enlarge" captions, reference lists and
    "Current Clinical Trials");
  - JATS;
  - glossary JSON (one term per block);
  - CDC/NHS HTML;
  - PDF/DOC for BYT.
- Enforce `sections`, `excluded_sections` and `unknown_heading_policy: fail`.
- Apply the EN/VI dosage and drug-list block filter, with `exclusions.json` and counts.
- Confirm the PDQ heading paths (RETRIEVAL.md spike S4).
- Honesty level: **REAL-VERIFIED** once run on pinned real files.

**Phase KB-3: Chunk and index (RETRIEVAL.md)**
- Apply the §6.3 chunker, with the dictionary one-term exemption.
- Copy registry metadata into payloads exactly: `licence.{id, permissions}`, `attribution.citation`,
  `jurisdiction`, `audience`, `classification_edition`, `evidence_type`, `source_version`,
  `retrieved_at`.
- Record `corpus_version` in the index manifest.
- The post-build audits (dosage = 0; index–registry consistency) must report 0 errors.

**Phase KG: Knowledge graph**
- Evidence quotes come only from `quote_in_repo: true` sources.
- Every edge cites an `active` source_id and a source_version.

**Phase LLM / RAG generation and safety**
- Render attribution from the registry (§6.6), never from LLM text.
- In VI mode show the NCI `translation_notice`. Never render a VI excerpt when
  `display_translation: false`.
- Build the urgent-symptom template with locale numbers (VN 115; US 911). Mask or suppress UK
  999/111 strings.
- Wire in the first-party texts (AI-output explainer, EN↔VI glossary), reviewed before activation.

**Phase UI / PDF report**
- The citations panel shows source-language excerpts with the licence badge, "as at" date and credit
  line.
- The About/licences page carries the OGL, CDC and NCI statements.
- The report stores `corpus_version` and per-citation versions.

**Phase Evaluation**
- Gold spans reference `(source_id, source_version, offsets, span_sha256)`.
- Freeze `corpus_version` before the one-time test run.
- Report corpus statistics: sources, chunks, EN/VI share, dosage-audit count 0 and excluded-block
  counts per reason.

**v2 backlog**
- Permission requests: ESMO VI patient guide; Bệnh viện K / Bộ Y tế patient materials.
- Add MedlinePlus Genetics "Lung cancer", PMC4417108 and PMC11899415 after review.
- Re-evaluate PMC13171280 for WHO 2021 coverage.
