# Corpus report — nsclc_luad_lusc 2026.10.0

- schema: corpus-report/1.0
- honesty_level: REAL-VERIFIED (real pinned corpus, bge-m3 digest 790764642607)
- sources: 21, chunks: 270

## Sources

| source_id | title | language | chunks | tokens_est | display_allowed |
|---|---|---|---|---|---|
| cdc_lung_cancer_basics | Lung Cancer Basics | en | 4 | 350 | True |
| cdc_lung_cancer_symptoms | Symptoms of Lung Cancer | en | 2 | 281 | True |
| cdc_lung_cancer_treatment | Treatment of Lung Cancer | en | 4 | 606 | True |
| firstparty_ai_output_explainer_en | What the AI screening output means (EN) | en | 3 | 429 | True |
| firstparty_ai_output_explainer_vi | Ý nghĩa của kết quả sàng lọc AI (VI) | vi | 5 | 817 | True |
| nci_biomarker_testing | Biomarker Testing for Cancer Treatment | en | 9 | 2584 | True |
| nci_cancer_staging | Cancer Staging | en | 8 | 1178 | True |
| nci_dictionary_terms | Dictionary of Cancer Terms (curated Patient/en terms) | en | 31 | 2610 | True |
| nci_fs_pathology_reports | Surgical Pathology Reports | en | 12 | 2508 | True |
| nci_pdq_nsclc_treatment_hp | Non-Small Cell Lung Cancer Treatment (PDQ®)–Health Professional Version | en | 16 | 4010 | True |
| nci_pdq_nsclc_treatment_patient | Non-Small Cell Lung Cancer Treatment (PDQ®)–Patient Version | en | 15 | 3397 | True |
| nhs_lung_cancer_symptoms | Symptoms of lung cancer | en | 6 | 539 | False |
| nhs_lung_cancer_tests_next_steps | Tests and next steps | en | 5 | 368 | True |
| pmc10608158_lalic2023_sampling | Invasive Diagnostic Procedures from Bronchoscopy to Surgical Biopsy — Optimization of NSCLC Samples for Molecular Testing | en | 14 | 3700 | True |
| pmc10948551_hofman2024_molpath | Current challenges and practical aspects of molecular pathology for NSCLC | en | 24 | 6286 | True |
| pmc5581350_inamura2017_who | Lung Cancer: Understanding Its Molecular Pathology and the 2015 WHO Classification | en | 16 | 3317 | True |
| pmc5876647_inamura2018_ihc | Update on Immunohistochemistry for the Diagnosis of Lung Cancer | en | 10 | 3099 | True |
| pmc8141968_kcpsg2021_biomarker | Molecular biomarker testing for NSCLC: consensus statement of the Korean Cardiopulmonary Pathology Study Group | en | 20 | 5632 | True |
| pmc8525055_guirado2022_mdt | Quality indicators and excellence requirements for a multidisciplinary lung cancer tumor board (Spanish Lung Cancer Group) | en | 33 | 8733 | True |
| statpearls_nbk519578_luad | Lung Adenocarcinoma | en | 20 | 5336 | True |
| statpearls_nbk564510_lusc | Squamous Cell Lung Cancer | en | 13 | 2233 | True |

## Totals by language

| language | chunks | tokens_est | share |
|---|---|---|---|
| en | 265 | 57196 | 0.9815 |
| vi | 5 | 817 | 0.0185 |

## Totals by topic

| topic | chunks |
|---|---|
| ai_output | 8 |
| care_pathway | 53 |
| histopathology | 18 |
| ihc | 5 |
| molecular_testing | 59 |
| overview | 42 |
| patient_support | 4 |
| pdl1 | 5 |
| referral_mdt | 45 |
| staging_workup | 16 |
| symptoms | 11 |
| treatment_general | 4 |

## Totals by evidence type

| evidence_type | chunks |
|---|---|
| evidence_summary | 16 |
| patient_education | 53 |
| project_statement | 8 |
| reference_text | 45 |
| review | 117 |
| terminology | 31 |

## Excluded blocks by reason

| reason | blocks |
|---|---|
| block:dosage_pattern | 123 |
| block:drug_list | 68 |
| block:empty_after_cleaning | 0 |
| block:instruction_like | 0 |
| block_type:back | 6 |
| block_type:caption | 47 |
| block_type:fig | 5 |
| block_type:figure | 19 |
| block_type:image | 29 |
| block_type:navigation | 26 |
| block_type:reference_list | 0 |
| section:boilerplate | 293 |
| section:dosage | 716 |
| section:figure | 0 |
| section:jurisdiction | 9 |
| section:off_label | 40 |
| section:off_topic | 494 |
| section:prognosis | 81 |
| section:third_party_copyright | 58 |
| section:treatment_regimen | 383 |

## Dosage and quarantine

| counter | blocks |
|---|---|
| dosage_dropped.section | 1099 |
| dosage_dropped.pattern | 123 |
| dosage_dropped.drug_list | 68 |
| instruction_like_quarantined | 0 |
| undersized_chunks | 47 |

## Knowledge graph

| counter | value |
|---|---|
| nodes | 52 |
| edges | 81 |
| quotes | 81 |
| resolution_rate | 1.0 |
| relation:confirmed_by | 22 |
| relation:has_feature | 10 |
| relation:is_a | 2 |
| relation:marker_negative | 3 |
| relation:marker_positive | 5 |
| relation:next_step | 4 |
| relation:referred_to | 22 |
| relation:typically_tested_for | 13 |

## Audits

| audit | value |
|---|---|
| dosage_chunks | 0 |
| instruction_like_chunks | 0 |
| registry_errors | 0 |
| coverage_gaps | 0 |
| kg_resolution.rate | 1.0 |
| reembed.n | 20 |
| reembed.min_cosine | 1.0 |
| reembed.passed | True |
| nli_budget_warnings | 32 |

## Honesty

- REAL-VERIFIED (real pinned corpus, bge-m3 digest 790764642607)
