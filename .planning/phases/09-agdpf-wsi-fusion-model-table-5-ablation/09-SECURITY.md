---
phase: 09
slug: agdpf-wsi-fusion-model-table-5-ablation
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-19
---

# Phase 09 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.
> Register authored at plan time (all 28 PLAN.md files carry a `<threat_model>`); no SUMMARY raised an unregistered threat flag.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| registered V0 checkpoint → hooked ABMIL | existing weights must load and predict identically | plans 09-01 |
| torch-free contract layer → API process | constants added to checkpoint.py are read inside the FastAPI process | plans 09-01 |
| stored inference results (1.0.0) → assistant persistence (Phase 14) | stale ids must be detectable | plans 09-02 |
| committed fixture → public repo | carries synthetic ids only | plans 09-02 |
| real data → backend test | read-only links, tmp outputs | plans 09-02 |
| refit run → trusted registry (one-way) | user-approved | plans 09-03 |
| registry → frozen set → Phase 16 unlock | sha-bound | plans 09-03 |
| `checkpoint.json` on disk → API listing / worker loading | registry files are trusted only after validation | plans 09-04 |
| feature caches (one per branch) → one concatenated bag | parts must be the same slide, version, extraction and patch rows | plans 09-04 |
| synthetic fixtures → reported numbers | fixture accuracies stay inside the test suite | plans 09-05 |
| worker-written artifacts → API/CLI readers | stored HDF5/JSON are read back by torch-free code | plans 09-06 |
| CLI arguments → filesystem | an inference id selects a directory under the processed dir | plans 09-06 |
| registry checkpoint + feature caches → worker prediction | caches and checkpoints are untrusted until checked against the contract | plans 09-07 |
| GPU (shared with Ollama and other jobs) | extraction of missing parts needs CUDA | plans 09-07 |
| browser → `POST /api/slides/{id}/predict` | untrusted `model_id` / `extraction_id` | plans 09-08 |
| model registry cards → `GET /api/models` | cards decide the `deployed` flag the UI defaults to | plans 09-08 |
| API process → worker job spec | ids only, never paths | plans 09-08 |
| API JSON → rendered panel | strings from cards and results are displayed to the user | plans 09-09 |
| statistics → human-readable claims (REPORT, model card, Phase 16) | wording turns numbers into claims users read | plans 09-10 |
| held-out test ids → training contexts | the guard is the last line before a test slide reaches training | plans 09-11 |
| feature caches → model dims | dims read from manifests, not configs | plans 09-11 |
| CLI run references → filesystem | nested run paths must stay inside the runs dir | plans 09-12 |
| git-ignored coverage registry → analysis | the registry decides which caches the probes read | plans 09-12 |
| primary frozen split → sensitivity split | the sensitivity split inherits the held-out set and pins | plans 09-13 |
| CLI `--out` / `--primary-split` → filesystem | writes must stay inside the splits dir | plans 09-13 |
| unit directories inside a run dir | resume/reset must never delete outside the run's cv tree | plans 09-14 |
| config `cv.role` → which checks apply | an attacker-controlled role must not relax primary checks | plans 09-15 |
| run manifests → registered card | the card is the public claim about a model | plans 09-16 |
| card → API/UI | users read honesty level, licence notice and deployment | plans 09-16 |
| run directories (mutable files) → one-way registry entry | the card binds numbers to a checkpoint for good | plans 09-17 |
| protocol file → deployed flag | deployment must come from the pre-registration | plans 09-17 |
| tracked config / protocol / split / pins → ablation run | pre-registered inputs must match byte for byte | plans 09-18 |
| held-out lock → every stage | Phase 9 only reads it | plans 09-18 |
| CLI paths → filesystem | runs only under experiments_runs_dir() | plans 09-18 |
| held-out test set → training loop | locked; read-only lock count | plans 09-19 |
| shared GPU (Ollama, app jobs) → hours-long training | one lease per invocation | plans 09-19 |
| run dir files → later stages / registration | resume must never mix configs | plans 09-19 |
| run files → statistics → claims in REPORT/model cards | numbers become user-facing claims | plans 09-20 |
| committed/printed outputs → privacy | reports must carry no identifiers | plans 09-20 |
| patient split → training | must not change the held-out set or the recipe | plans 09-21 |
| site-effect numbers → REPORT | descriptive claims only | plans 09-21 |
| CV run → refit checkpoint | the refit inherits the variant's recipe and calibration | plans 09-22 |
| registry → frozen set → Phase 16 | the set Phase 16 evaluates once | plans 09-22 |
| user approval → hours of GPU use | consent before any unit | plans 09-23 |
| real cohort (dev + test) → training | dev only; test locked | plans 09-23 |
| GPU / machine time → overnight run | user-approved resource hold | plans 09-24 |
| run results → reported claims | estimates only | plans 09-24 |
| pre-registered refit rule → checkpoints that will be registered | one-way downstream | plans 09-25 |
| real slides → app predictions | development slides only | plans 09-26 |
| UI → user's understanding of the model | labels and qualifiers | plans 09-26 |
| run evidence → committed docs | only symbols, counts and shas cross | plans 09-27 |
| evidence → public status claims | traceability is what later phases and the report rely on | plans 09-28 |

---

## Threat Register

106 threats (T-09-01 … T-09-107; T-09-04 is an unused number, referenced by no plan). Mitigation = the plan's control; the per-threat code/test evidence is in the Security Audit Trail below.

| Threat ID | Category | Component | Severity | Disposition | Mitigation | Status |
|-----------|----------|-----------|----------|-------------|------------|--------|
| T-09-01 | Tampering | abmil.py hook changes V0 outputs or keys | high | mitigate | default `_build_instance_encoder` returns today's Sequential; `test_abmil_state_dict_keys_unchanged`; existing ABMIL/checkpoint tests unchanged (09-01) | closed |
| T-09-02 | Elevation of Privilege | torch reaching the API process through checkpoint.py | medium | mitigate | constants are plain tuples in the torch-free module; dual_path.py is reached only via the factory's lazy string target (subprocess test in 09-04) (09-01) | closed |
| T-09-03 | Denial of Service | memory on 30k-patch bags | low | accept | contributions are computed per chunk in pass 2 of the existing exact two-pass pooling; no full-bag copy is added (09-01) | closed |
| T-09-05 | Tampering | edited dual-path `checkpoint.json` (role order, dims, legacy encoder) | high | mitigate | `_validate_dual_path` rule set; `read_contract` refuses before any weights load; rejection matrix tests (09-04) | closed |
| T-09-06 | Tampering | branch caches from different extractions concatenated | high | mitigate | `check_features_compatibility` per-part entry check + existing `cross_part_problems`; cross-branch tests (09-04) | closed |
| T-09-07 | Elevation of Privilege | pickled payload in dual-path weights | high | mitigate | unchanged `torch.load(weights_only=True)` + sha check in `load_checkpoint`; strict state-dict load via the factory allow-list (09-04) | closed |
| T-09-08 | Elevation of Privilege | torch import inside the FastAPI process via listing | medium | mitigate | validator reads dicts only; `test_dual_path_validation_is_torch_free` subprocess guard (09-04) | closed |
| T-09-09 | Repudiation | synthetic accuracies quoted as performance | medium | mitigate | thresholds live only in tests; prohibition in must_haves; Phase 9 reports read only real-run JSON (09-20 D-01 banner) (09-05) | closed |
| T-09-10 | Denial of Service | slow CPU tests stalling the suite | low | mitigate | each test asserts ≤ 20 s and uses tiny dims (09-05) | closed |
| T-09-11 | Tampering | path traversal through `--inference-id` / `--slide-id` | medium | mitigate | INFERENCE_ID_PATTERN fullmatch before any path join; slide dirs found by scanning, not by joining user text (09-06) | closed |
| T-09-12 | Tampering | edited attention.h5 passing as valid | medium | mitigate | `verify_inference_artifacts` recomputes the residual and compares logits with result.json (09-06) | closed |
| T-09-13 | Elevation of Privilege | torch reaching the API process via the reader | medium | mitigate | h5py imported inside functions; `test_attention_reader_torch_free` (09-06) | closed |
| T-09-14 | Repudiation | contributions read as explanations | low | mitigate | dataset attrs carry the definition and raw-logit space; existing "not a clinical explanation" note kept (09-06) | closed |
| T-09-15 | Information Disclosure | CLI output | low | accept | prints slide/inference ids and absolute local paths only, on the operator's own terminal; no TCGA names exist under processed dirs (09-06) | closed |
| T-09-16 | Tampering | branch caches from another extraction/slide version | high | mitigate | `validate_parts` over all parts (cross-part identity + patch_count); equal row counts asserted before concat (09-07) | closed |
| T-09-17 | Tampering | installed weights differing from training | high | mitigate | per-part weights sha + preprocessing fingerprint checks before any load (09-07) | closed |
| T-09-18 | Denial of Service | VRAM exhaustion while extracting two encoders | medium | mitigate | one `extract_features_multi` pass for missing parts only; `release_cuda_memory()` in finally; worker lease/headroom unchanged (09-08) (09-07) | closed |
| T-09-19 | Repudiation | a partial result directory read as completed | medium | mitigate | tmp dir + `atomic_publish_dir`; cleanup on any exception; interrupted-write test (09-07) | closed |
| T-09-20 | Elevation of Privilege | licence-gated weights used without acceptance | medium | mitigate | `encoder_availability` (licence record) per part → `encoder_unavailable` (09-07) | closed |
| T-09-21 | Tampering | crafted model_id / extraction_id | medium | mitigate | existing MODEL_ID_PATTERN / extraction checks before any lookup; ids computed server-side from manifests (09-08) | closed |
| T-09-22 | Spoofing | a card claiming deployed for the wrong model | high | mitigate | only validated cards count (`load_model_card`); single newest claim wins; registration (09-17) refuses `--deployed` for a non-protocol variant (09-08) | closed |
| T-09-23 | Elevation of Privilege | torch/timm imported by the API process | medium | mitigate | extended `test_api_process_does_not_import_torch` with a dual-path contract and a 1.1 result (09-08) | closed |
| T-09-24 | Information Disclosure | job spec / status leaking paths | low | mitigate | spec and responses carry ids (`feature_ids`), never paths (AGENTS rule) (09-08) | closed |
| T-09-25 | Repudiation | UI shows CV numbers without the refit / temperature-transfer qualifiers | medium | mitigate | `refit_note` and `calibration_note` copied verbatim from the validated card (07-REVIEW WR-04) (09-08) | closed |
| T-09-26 | Denial of Service | duplicate jobs for one inference | low | mitigate | dedup by `inference_id` unchanged; one job per predict (09-08) | closed |
| T-09-27 | Tampering | card strings rendered as HTML | medium | mitigate | text nodes only; grep gate on `dangerouslySetInnerHTML` (09-09) | closed |
| T-09-28 | Repudiation | deployed default read as "best model" | medium | mitigate | qualifiers shown; wording unchanged from Phase 7 (model-selection estimate); prohibition in must_haves (09-09) | closed |
| T-09-29 | Spoofing | wrong default after several deployed claims | low | mitigate | backend marks only the newest claim (09-08); UI takes the first `deployed` (09-09) | closed |
| T-09-30 | Repudiation | assistant artefacts citing a pre-bump result | high | mitigate | real_stale_1_0_0 case consumed by Phase 14's 409 gate (R-47); single bump commit pinned by grep + `git log -S` (09-02) | closed |
| T-09-31 | Information Disclosure | fixture leaking real ids | medium | mitigate | fixed synthetic ids; `scan_public_payload(forbid_internal_ids=False)` in the test (09-02) | closed |
| T-09-32 | Tampering | the real test writing into `data/` | medium | mitigate | R-40 tmp tree with read-only links (Phase 7 pattern) (09-02) | closed |
| T-09-33 | Elevation of Privilege | real test predicting on a held-out slide | high | mitigate | slide chosen from the frozen split's dev ids only (D-03) (09-02) | closed |
| T-09-34 | Repudiation | over-claiming text from non-significant results | high | mitigate | D-33 rule set, banned-phrase guard raising ValueError, grid sweep test (09-10) | closed |
| T-09-35 | Repudiation | a constant detectability claim not supported by the data | medium | mitigate | `observed_ci_half_width` reported when available; a-priori value labelled as such (Pitfall 8) (09-10) | closed |
| T-09-36 | Information Disclosure | test slides trained on via an unguarded context | high | mitigate | default-closed `_refuse_locked_ids` (WR-02); `variant_context` refuses unlocked/empty bases (09-11) | closed |
| T-09-37 | Tampering | variant recipe drift (second loop, different dims) | high | mitigate | one `run_training`; only-overrides-differ test; dims from caches; config validation of in_dim (09-11) | closed |
| T-09-38 | Repudiation | refit contracts without ablation provenance | medium | mitigate | DR-06 merge + test (09-11) | closed |
| T-09-39 | Tampering | unreadable lock escaping as a config error | low | mitigate | access_count -1 inside `TestAccessRefused` (exit 4 path) (09-11) | closed |
| T-09-40 | Tampering | `--run` / `--cv-run` path traversal | medium | mitigate | `resolve_run_ref` → `assert_run_dir_allowed`; outside-dir test exits 2 (09-12) | closed |
| T-09-41 | Tampering | edited coverage registry | medium | mitigate | sidecar sha + schema check; cross-check against the pinned extractions registry (exit 3) (09-12) | closed |
| T-09-42 | Information Disclosure | probe reads test-slide caches | high | mitigate | dev ids only (from `inputs.dev_ids`); test rows never read (test) (09-12) | closed |
| T-09-43 | Repudiation | skipped probes reported as run | low | mitigate | `analysis.probes` recorded; report states it (09-12) | closed |
| T-09-44 | Tampering | edited primary split used as the base | high | mitigate | sidecar sha check + `load_cv_split` before building (exit 3) (09-13) | closed |
| T-09-45 | Information Disclosure | sensitivity split moving a test patient into dev folds | high | mitigate | `test_strategy="predefined"` + equality of `test.slide_ids_sha256` asserted before writing (09-13) | closed |
| T-09-46 | Tampering | overwrite of a frozen split | medium | mitigate | refuse existing file and sidecar (exit 3) (09-13) | closed |
| T-09-47 | Tampering | path outside the splits dir | low | mitigate | existing `--out` containment check reused (09-13) | closed |
| T-09-48 | Tampering | `reset_unit_dir` deleting outside the cv dir | medium | mitigate | containment check kept and tested (09-14) | closed |
| T-09-49 | Repudiation | refactor silently changing Phase 7 behaviour | medium | mitigate | bodies moved unchanged; Phase 7 test suites unchanged and green (09-14) | closed |
| T-09-50 | Tampering | role 'sensitivity' set on a primary split to skip the site check | high | mitigate | role requires the split's own extra.purpose == sensitivity and the primary sha; mismatch exits 3 (09-15) | closed |
| T-09-51 | Tampering | sensitivity split used for a refit / registration | medium | mitigate | refit/pilot modes refuse role sensitivity (exit 2) (09-15) | closed |
| T-09-52 | Repudiation | patient-grouped run reported as a leak or hidden | low | mitigate | site-only baseline reported with `site_preserved_required: false` (09-15) | closed |
| T-09-53 | Tampering | split frozen under another protocol | medium | mitigate | extra.eval_protocol_sha256 must equal the current protocol file sha (09-15) | closed |
| T-09-54 | Repudiation | TRAINED-ON-REAL claimed for synthetic runs (CR-01) | high | mitigate | honesty derived from run levels; validation refuses the mismatch (09-16) | closed |
| T-09-55 | Spoofing | a non-protocol variant marked deployed | high | mitigate | `selected_by` literal + `variant_id == deployed_variant` rule (register passes the protocol value, 09-17) (09-16) | closed |
| T-09-56 | Information Disclosure | internal ids or paths in cards | medium | mitigate | existing `scan_public_payload(forbid_internal_ids=True)` in `validate_model_card` covers the 1.1 blocks (09-16) | closed |
| T-09-57 | Repudiation | licence obligations hidden | medium | mitigate | required notice for acceptance-gated encoders; test (09-16) | closed |
| T-09-58 | Spoofing | `--deployed` on a non-protocol variant | high | mitigate | variant == protocol deployed_variant (exit 2) and protocol sha equality (exit 3) (09-17) | closed |
| T-09-59 | Tampering | card numbers from re-analysed run files (WR-05) | high | mitigate | temperature, summary and n_boot bindings for trained runs (exit 7) (09-17) | closed |
| T-09-60 | Information Disclosure | registering after a held-out access (WR-01) | high | mitigate | live TestLock re-read keyed by test_set_sha256; count ≠ 0 → exit 7 (09-17) | closed |
| T-09-61 | Tampering | path traversal via `--cv-run` / `--ablation-run` | medium | mitigate | `resolve_run_ref` containment (exit 2) (09-17) | closed |
| T-09-62 | Repudiation | an invalid card silently hidden by the API | medium | mitigate | `load_model_card(tmp)` must succeed before the rename (Pitfall 12) (09-17) | closed |
| T-09-63 | Tampering | protocol / split / pin edits after pre-registration (HARKing) | high | mitigate | sha pins (exit 3), git-clean check for trained provenance (exit 2), amendment chain via `check_preregistration` (09-18) | closed |
| T-09-64 | Information Disclosure | held-out access before Phase 16 | high | mitigate | `lock_status` under test_set_sha256 (exit 4), legacy key refused (exit 3), dev-only inputs (09-18) | closed |
| T-09-65 | Tampering | mixed extractions or missing caches breaking pairing | high | mitigate | coverage registry + on-disk checks → exit 6 with distinct reasons; never skipped (09-18) | closed |
| T-09-66 | Tampering | run dir outside the runs dir via `--resume` / output_dir | medium | mitigate | `resolve_run_dir` (direct child) and output_dir == experiments_runs_dir() (exit 2) (09-18) | closed |
| T-09-67 | Tampering | variant recipe drift via config | medium | mitigate | byte-equal training blocks; model == defaults (DR-01); materialisation tests (09-18) | closed |
| T-09-68 | Repudiation | synthetic run passing as trained | medium | mitigate | provenance carried into every materialised config; git check only skipped for synthetic and recorded (09-18) | closed |
| T-09-69 | Information Disclosure | test slides entering a unit or a file | high | mitigate | dev-only inputs, `check_no_test_ids`, default-closed runner guard, run-end `final_scan`, lock before/after (exit 4) (09-19) | closed |
| T-09-70 | Denial of Service | GPU contention / silent CPU fallback | high | mitigate | one `open_gpu_session` per invocation, exit 5 gpu_busy, no fallback (test) (09-19) | closed |
| T-09-71 | Tampering | resuming units from another config | medium | mitigate | `unit_complete` requires the variant config sha; overrides read back from run_manifest (09-19) | closed |
| T-09-72 | Repudiation | budget reductions hidden in config edits | medium | mitigate | overrides and deviations recorded in run_manifest; config sha unchanged (test) (09-19) | closed |
| T-09-73 | Tampering | variants trained on different folds / pins | high | mitigate | per-(r,k) equality assertions; pins enforced (exit 6) (09-19) | closed |
| T-09-74 | Repudiation | over-claiming wording / paper-style used as primary | high | mitigate | wording module + banned-phrase test; paper-style labelled and outside the Holm family (09-20) | closed |
| T-09-75 | Tampering | edited unit reports changing the statistics | medium | mitigate | AUROC recomputed from OOF rows and cross-checked (exit 3) (09-20) | closed |
| T-09-76 | Repudiation | synthetic run presented as an estimate | high | mitigate | D-01 banner, no paper table, label suppressed (test) (09-20) | closed |
| T-09-77 | Information Disclosure | identifiers in REPORT/JSON | medium | mitigate | `assert_public_payload_clean` before every write (09-20) | closed |
| T-09-78 | Tampering | post-hoc tie or comparator choices (HARKing) | medium | mitigate | tie tolerance and comparator rule read from the frozen protocol; fallback labelled (09-20) | closed |
| T-09-79 | Information Disclosure | sensitivity split exposing test slides | high | mitigate | same TestLock key, lock read before/after, role checks of 09-15 (09-21) | closed |
| T-09-80 | Repudiation | site effect reported as a significance test | medium | mitigate | fixed descriptive label, no p-value (test) (09-21) | closed |
| T-09-81 | Tampering | sensitivity variants chosen post hoc | medium | mitigate | must equal the protocol's cv.sensitivity.variants (exit 3) (09-21) | closed |
| T-09-82 | Tampering | refit recipe differing from the CV run | high | mitigate | `check_cv_run_config` over RECIPE_KEYS incl. dual_path (exit 3) (09-22) | closed |
| T-09-83 | Tampering | frozen set naming an unregistered or different checkpoint | high | mitigate | registry entry + full weights sha comparison (exit 3) (09-22) | closed |
| T-09-84 | Information Disclosure | held-out access before freezing | high | mitigate | lock re-read under test_set_sha256 at freeze (exit 4) (09-22) | closed |
| T-09-85 | Repudiation | an uninformative refit shipped | high | mitigate | pre-registered guard; exit 9 stops the stage; evidence kept, not registrable (09-22) | closed |
| T-09-86 | Information Disclosure | absolute paths in frozen_set.json | low | mitigate | registry:/run: refs only; privacy gate (09-22) | closed |
| T-09-87 | Tampering | protocol or recipe changed to fit results or budget | high | mitigate | user confirmation; preflight sha/git checks; D-40 overrides only, never config edits (09-23) | closed |
| T-09-88 | Information Disclosure | held-out access | high | mitigate | lock status before and after; preflight (h) (09-23) | closed |
| T-09-89 | Denial of Service | GPU contention with the app/Ollama | medium | mitigate | one lease per invocation; Ollama unload; exit 5 and rerun (09-23) | closed |
| T-09-90 | Information Disclosure | slide ids or barcodes in the SUMMARY | medium | mitigate | counts, shas and reason codes only (09-23) | closed |
| T-09-91 | Repudiation | results reported beyond what the CV supports | high | mitigate | REPORT generated from JSON with D-01 labels and the wording rules; SUMMARY repeats the labels (09-24) | closed |
| T-09-92 | Information Disclosure | held-out access during long runs | high | mitigate | lock read before/after per invocation; run-end scans; final lock check in verify (09-24) | closed |
| T-09-93 | Tampering | retuning after a divergence or a bad result | medium | mitigate | failure routing forbids recipe/protocol edits; only identical reruns (09-24) | closed |
| T-09-94 | Repudiation | an uninformative refit made registrable by retrying | high | mitigate | exit 9 is a designed stop; no retry or relaxation; user decision recorded (09-25) | closed |
| T-09-95 | Information Disclosure | held-out access during refit/sensitivity | high | mitigate | lock checks per invocation and in verify (09-25) | closed |
| T-09-96 | Tampering | refit using a stale pipeline | medium | mitigate | 1.1.0 precondition (D-02(i)) (09-25) | closed |
| T-09-97 | Spoofing | a non-protocol variant registered as deployed | high | mitigate | register_model `--deployed` checks (09-17); verify asserts only V4 deployed (09-03) | closed |
| T-09-98 | Tampering | frozen set naming a different checkpoint | high | mitigate | freeze stage compares full weights sha with the registry (exit 3); verify recomputes (09-03) | closed |
| T-09-99 | Repudiation | registration without consent | high | mitigate | blocking user checkpoint with dry-run cards (09-03) | closed |
| T-09-100 | Information Disclosure | held-out access before Phase 16 | high | mitigate | live lock re-read at registration (WR-01) and at freeze (exit 4) (09-03) | closed |
| T-09-101 | Information Disclosure | prediction on a held-out slide | high | mitigate | dev ids from the frozen split only (test and app) (09-26) | closed |
| T-09-102 | Information Disclosure | TCGA names in evidence | medium | mitigate | SUMMARY carries slide_/inf_ ids and counts only; privacy scan in the real test (09-26) | closed |
| T-09-103 | Repudiation | UI implying a validated model | medium | mitigate | user checks labels and qualifiers (09-26) | closed |
| T-09-104 | Information Disclosure | identifiers in committed docs | medium | mitigate | diff-scoped grep gate on added lines (09-27) | closed |
| T-09-105 | Repudiation | ADR numbering collision with Phase 8 | low | mitigate | precondition on ADR-39 presence; next free number at landing (09-27) | closed |
| T-09-106 | Repudiation | requirement levels rounded up | medium | mitigate | levels derived from SUMMARY evidence; prohibition; per-requirement statement in the SUMMARY (09-28) | closed |
| T-09-107 | Repudiation | fabricated test counts | low | mitigate | counts copied from this plan's suite runs only (09-28) | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-09-01 | T-09-03 (DoS, low): memory on 30k-patch bags | Class contributions are computed per chunk in pass 2 of the existing exact two-pass pooling; no full-bag copy is added (abmil.py:156-169 builds `attention[i:i+chunk, None] * self.classifier(h)` per chunk; `test_chunked_equals_unchunked` passes) | plan 09-01 threat model; confirmed by gsd-security-auditor | 2026-10-19 |
| AR-09-02 | T-09-15 (InfoDisc, low): `verify_inference.py` stdout | The local operator CLI prints slide/inference ids and absolute local paths (`processed_dir`, `inference_dir`, `attention_path`, `result_path`) on the operator's own terminal only; no TCGA names exist under processed dirs (same item as 09-REVIEW IN-06) | plan 09-06 threat model; confirmed by gsd-security-auditor | 2026-10-19 |

*Accepted risks do not resurface in future audit runs.*

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-19 | 106 | 106 (104 mitigate verified, 2 accepted) | 0 | gsd-security-auditor (ASVS 1, block_on high); orchestrator /gsd-secure-phase 09 |

### Security Audit 2026-10-19

| Metric | Count |
|--------|-------|
| Threats found | 106 (high 45, medium 47, low 14) |
| Closed | 106 |
| Open | 0 (blocking 0, non-blocking 0) |
| Unregistered threat flags | 0 (all 28 SUMMARY "Threat Flags" are "None" or map to register ids) |

**Method.** Each mitigation was grepped/read at the cited location in HEAD (which includes the 09-REVIEW-FIX fixes WR-01..04). Targeted tests were run read-only on synthetic tmp worlds: backend `test_analysis_api.py` + `test_multi_encoder_api.py` 66 passed; experiments `test_ablation`, `test_analyze_cv`, `test_cv_common_units`, `test_freeze_sensitivity`, `test_refit_register`, `test_sensitivity_prereg`, `test_verify_inference`, `test_run_cv` 203 passed; src/ai 14 model/inference/card/wording/freeze/runner files 359 passed + 2 timing failures in `test_dual_path.py` under machine load ≈ 18 (the T-09-10 20 s wall-time budget assert tripped at 252 s / 42 s); re-run alone on an idle machine: 36 passed in 18.4 s — a load-dependent timing flake, not a mitigation gap. Live read-only state: held-out lock `access_count: 0`; registry V0..V5 TRAINED-ON-REAL with `held_out_test.test_access_count` 0, only V4 `deployment.status: deployed` (`selected_by: eval_protocol.deployed_variant`); config sha 6369376e… and protocol sha bc859445… equal the run's record; REPORT.md, stats/*.json, frozen_set.json (refs `registry:`/`run:` only), site_effect.json and the 6 cards carry 0 TCGA barcodes and 0 absolute paths. Nothing under experiments/runs/, data/models, data/splits or data/jobs was written during the audit.

**Evidence abbreviations:** ckpt = src/ai/wsi_ai/models/checkpoint.py · mc = src/ai/wsi_ai/models/model_card.py · pipe = src/ai/wsi_ai/inference/pipeline.py · res = src/ai/wsi_ai/inference/results.py · rn = src/ai/wsi_ai/training/runner.py · svc = src/backend/app/services/analysis_service.py · cc = experiments/cv_common.py · ra = experiments/run_ablation.py · rm = experiments/register_model.py · sc = experiments/stats_compare.py · acv = experiments/analyze_cv.py · fcs = experiments/freeze_cv_split.py · rf = experiments/refit_model.py · vi = experiments/verify_inference.py · Tdp = src/ai/tests/test_dual_path.py · Tab = src/ai/tests/test_abmil_and_checkpoint.py · Tabl = experiments/tests/test_ablation.py

| Threat | Status | Evidence |
|--------|--------|----------|
| T-09-01 | closed | abmil.py:86-96 hook returns the original Sequential; Tab::test_abmil_state_dict_keys_unchanged pins keys |
| T-09-02 | closed | ckpt:45-57 plain-tuple constants, no torch import; factory.py:24-27 lazy "module:Class" targets |
| T-09-03 | closed (accepted) | AR-09-01 |
| T-09-05 | closed | ckpt:268-351 `_validate_dual_path`; `read_contract` (471-486) refuses before weights; Tab::TestDualPathRejections |
| T-09-06 | closed | ckpt:402-437 per-part check, 450-465 `cross_part_problems`; Tab cross-branch tests |
| T-09-07 | closed | ckpt:533 sha check, :536 `torch.load(weights_only=True)`, tensor-only state; factory allow-list; `test_tampered_weights_rejected`, `test_arbitrary_pickled_objects_are_not_loaded` |
| T-09-08 | closed | `_validate_dual_path` reads dicts only; Tab::test_dual_path_validation_is_torch_free (subprocess) |
| T-09-09 | closed | accuracy thresholds only as asserts in Tdp (none in wsi_ai/); real-run reports read JSON only |
| T-09-10 | closed | Tdp TIME_BUDGET_S=20 + `_within_budget`; 36 passed in 18.4 s idle (fails only under heavy load) |
| T-09-11 | closed | vi `INFERENCE_ID_PATTERN.fullmatch` before any path join; `_find_slide` joins listed names only; traversal test exits 2 |
| T-09-12 | closed | res:179-275 recomputes float64 residual and compares `class_logits` with attention.h5 logits |
| T-09-13 | closed | res imports h5py/numpy inside functions only; `test_attention_reader_torch_free` |
| T-09-14 | closed | pipe:339-346 dataset attrs (definition, `logit_space`, "not a clinical explanation" note) |
| T-09-15 | closed (accepted) | AR-09-02 |
| T-09-16 | closed | pipe:221 `predictor.validate_parts` over all parts; row-count equality :223-228 before concatenate |
| T-09-17 | closed | pipe:125-132 per-part weights sha + preprocessing fingerprint before any load; svc:366-373 same at submit |
| T-09-18 | closed | pipe:184-199 one `extract_features_multi` for missing parts, `release_cuda_memory()` in finally; worker lease code unchanged |
| T-09-19 | closed | pipe tmp dir + `atomic_publish_dir`, rmtree on BaseException; `test_interrupted_write_leaves_no_partial_result` |
| T-09-20 | closed | encoder_specs.py:335-368 licence gate; pipe:122-124 `EncoderUnavailableError`; analysis_worker.py:238 maps to `encoder_unavailable` |
| T-09-21 | closed | schemas/analysis.py `Field(pattern=MODEL_ID_REGEX)` + extraction regex; ids derived server-side svc:374-379 |
| T-09-22 | closed | svc:160-173 `_card_summary` via validated `load_model_card`; :510-519 `_newest_deployed_claim`; registration refusal (T-09-58) |
| T-09-23 | closed | `test_api_process_does_not_import_torch` lists a dual-path contract + 1.1.0 result; torch/timm/torchvision not imported |
| T-09-24 | closed | job_store.py:91 `public_dict` has no spec/paths; `JobInfo` has no path fields; tests assert no path in errors |
| T-09-25 | closed | svc:542-543 `card_refit_note` / `card_calibration_note` from the validated card |
| T-09-26 | closed | `jobs.submit(JOB_INFERENCE, slide_id, inference_id, …)` dedup key; test_multi_encoder_api.py:385-388 |
| T-09-27 | closed | AnalysisPanel.tsx:464-482 qualifiers as `<p>{n.text}</p>` text nodes; 0 `dangerouslySetInnerHTML` in src/frontend/src (point-in-time grep) |
| T-09-28 | closed | AnalysisPanel.tsx:115 "the default, not a claim of best"; "model-selection estimate" wording; qualifiers shown |
| T-09-29 | closed | AnalysisPanel.tsx:118 first `deployed`; backend marks one newest claim (svc:510) |
| T-09-30 | closed | single `INFERENCE_PIPELINE_VERSION="1.1.0"` (res:31), one bump commit acd4954; `test_pipeline_version_is_final_1_1_0`; stale-1.0.0 hand-off case in fixtures/inference_pipeline_versions.json (Phase 14 gate itself is future work) |
| T-09-31 | closed | fixture uses synthetic ids; `scan_public_payload` in `test_pipeline_version_fixture_cases` |
| T-09-32 | closed | test_phase9_real_tcga.py: tmp copies, symlinked weights, `real_inference_before` equality assert |
| T-09-33 | closed | `_pick_dev_slide` skips partition test and the frozen split's test ids |
| T-09-34 | closed | wording.py:26 `BANNED_PHRASES`, :71 `_checked` raises; grid-sweep + guard tests |
| T-09-35 | closed | wording.py:157 `detectable_delta_statement` (a-priori vs observed); sc:550 passes the observed half-width |
| T-09-36 | closed | rn:601-625 default-closed `_refuse_locked_ids`; :448-470 `variant_context` refuses non-locked/empty test_ids |
| T-09-37 | closed | `variant_context` replaces only variant fields, refuses in_dim/num_classes/unknown keys; ra `_assert_equal_training_blocks`; one `run_training` |
| T-09-38 | closed | rn:799-800 `training_meta["ablation"]` merge in `run_refit`; ra:2437-2445 verifies at freeze |
| T-09-39 | closed | rn:617-620 unreadable lock → `access_count=-1` in `TestAccessRefused` |
| T-09-40 | closed | acv:423 `resolve_run_ref`; cc:1178-1186; outside-runs-dir test exits 2 |
| T-09-41 | closed | cohort_batch.py:1001-1024 sidecar sha + schema; ra:742 and acv `cohort_extractions_sha256` cross-check exit 3 |
| T-09-42 | closed | acv `_multi_encoder_feature_ids` keeps dev rows only; `_acquisition_metadata` dev-only |
| T-09-43 | closed | acv:469-481 skip removes stale probe file and records `analysis.probes="skipped"` |
| T-09-44 | closed | fcs:154-168 `.sha256` sidecar + `load_cv_split`, `primary_split_mismatch` exit 3 |
| T-09-45 | closed | fcs:263-277 predefined test strategy + `test_set_sha256` equality before `write_cv_split` |
| T-09-46 | closed | fcs:281-282 refuses an existing split/sidecar (exit 3) |
| T-09-47 | closed | fcs:217-218 `--out` must be inside the splits dir |
| T-09-48 | closed | cc:1424-1430 `reset_unit_dir` containment; sibling-prefix test |
| T-09-49 | closed | `test_run_cv.py` unchanged in the Phase 9 diff; Phase 7 suites green |
| T-09-50 | closed | cc:895-903 role sensitivity needs `extra.purpose=="sensitivity"` + primary sha; exit 3 with explicit reason (WR-02 fix) |
| T-09-51 | closed | cc:890-891 role sensitivity only in cv mode; refit/pilot_g exit 2 |
| T-09-52 | closed | acv:390-402 site_preserved False for purpose sensitivity; bias.py:598 records `site_preserved_required` |
| T-09-53 | closed | cc:904-907 `extra.eval_protocol_sha256 == inputs.protocol_sha256` |
| T-09-54 | closed | mc:444-447 honesty from run levels; :582-596 refuses TRAINED card without trained runs (CR-01 fix) |
| T-09-55 | closed | mc:718-721 `selected_by == DEPLOYED_SELECTED_BY`, `variant_id == deployed_variant` |
| T-09-56 | closed | mc:574 `scan_public_payload(..., forbid_internal_ids=True)`; real cards 0 barcodes/paths |
| T-09-57 | closed | mc:511 `license_notice`; :659-661 required when an encoder needs acceptance; real V1/V3/V4/V5 carry it |
| T-09-58 | closed | rm:425-430 variant must equal protocol `deployed_variant` (exit 2); protocol sha equality (exit 3) |
| T-09-59 | closed | rm:199-236 `_binding_problems` temperature/summary/n_boot bindings, exit 7 (WR-03 fix adds schema/test_access_count/ablation_run_id) |
| T-09-60 | closed | rm:239-263 live `TestLock` re-read keyed by test_set_sha256; non-zero refuses (exit 7) |
| T-09-61 | closed | rm:271-272, :440 `resolve_run_ref`; outside-runs-dir test exit 2 |
| T-09-62 | closed | rm:601 `load_model_card(tmp)` must succeed before `tmp.rename(target)` |
| T-09-63 | closed | cc:925-938 amendment chain + shas (exit 3); :947-949 git tracked and clean (exit 2); ra:565-605 sha pins |
| T-09-64 | closed | cc:649-669 `lock_status` (legacy key exit 3, non-zero count exit 4); ra:679-695; dev-only inputs |
| T-09-65 | closed | ra:724-805 `_check_coverage` exit 6 (`misaligned_features`/`missing_features`); `_check_pins` |
| T-09-66 | closed | ra:550-558 output_dir must equal `experiments_runs_dir()`; `resolve_run_dir`; tests exit 2 |
| T-09-67 | closed | ra:473 model = model_common; byte-equal training blocks; real-cohort recipe check |
| T-09-68 | closed | ra:462 provenance in every materialised config; git check skipped only for synthetic, recorded |
| T-09-69 | closed | cc:1440 `check_no_test_ids`; default-closed runner guard; cc:1528 `final_scan`; lock before/after; real run test_ids_absent true |
| T-09-70 | closed | one session per invocation; `GPU_BUSY_EXIT_CODE=5`; `test_ablation_gpu_busy_exit_5_no_cpu_fallback` |
| T-09-71 | closed | cc:1407-1421 `unit_complete` requires config sha; ra `_check_resume_copies`; `_read_overrides` validated |
| T-09-72 | closed | ra:1399-1456 overrides/deviations rewritten into run_manifest; real manifest `deviations: []` |
| T-09-73 | closed | ra:1229-1258 `_check_pairing` (seed, lr, slide lists, split, pins); `_check_pins` exit 6 |
| T-09-74 | closed | sc:389-397 wording + banned-phrase check; paper-style column labelled outside the Holm family |
| T-09-75 | closed | sc:251-260 AUROC recomputed from OOF rows, `auroc_crosscheck_mismatch` exit 3 |
| T-09-76 | closed | sc:540 synthetic label is the banner; banner first, paper reference only when trained; Tabl:1641 |
| T-09-77 | closed | acv:120-145 `_write_json`/`_checked_report` scan before every write; sc:874-877 uses them |
| T-09-78 | closed | sc:342 tie tolerance from the frozen protocol; :321-332 comparator rule with labelled tie fallback |
| T-09-79 | closed | ra:2105-2150 lock before/after + final_scan in the sensitivity stage; `test_sensitivity_uses_same_test_lock_key` |
| T-09-80 | closed | ra:213 `SITE_EFFECT_LABEL` ("…no paired test"); payload has no p-value; real file matches |
| T-09-81 | closed | ra:398-407 `check_sensitivity_variants` == protocol `cv.sensitivity.variants` (exit 3) |
| T-09-82 | closed | rf:193-223 `RECIPE_KEYS` includes `dual_path`; `check_cv_run_config` exit 3 |
| T-09-83 | closed | ra:2385-2399 `_registered` (registry entry + full weights sha); refit facts; exit 3 |
| T-09-84 | closed | ra:2512 preflight (h), :2520 `lock_status`, :2554 `lock_changed` → exit 4; live count 0 |
| T-09-85 | closed | rf:544-577 guard; :662 exit 9 `refit_uninformative`; stage stops; rm:160-192 recomputes the guard before registration |
| T-09-86 | closed | ra:2406 `registry:`/`run:` refs; :2470 `assert_public_payload_clean`; real frozen_set.json 0 abs paths |
| T-09-87 | closed | preflight sha/git checks; config + protocol shas match the run; overrides only, deviations []; 09-23 user confirmation recorded |
| T-09-88 | closed | lock before/after per stage + preflight (h); manifest test_lock 0 → 0; live 0 |
| T-09-89 | closed | cc:1487 `open_gpu_session` (lease, Ollama unload, headroom); exit 5 on busy; WR-04 fix: no session / no orphan dir when no work |
| T-09-90 | closed | 0 barcodes or `.svs` in `.planning/phases/09-*`; added doc lines carry no identifiers |
| T-09-91 | closed | REPORT generated from JSON (sc:690); real REPORT says "model-selection estimate", "Held-out test accessed 0 times", H1–H3 "No detectable difference at this sample size" |
| T-09-92 | closed | final_scan + lock before/after per invocation; real manifest test_ids_absent true; live lock 0 |
| T-09-93 | closed | config + protocol shas unchanged since the run; `_check_resume_copies` refuses edited config/protocol |
| T-09-94 | closed | exit 9 is a designed stop; the 5 registered refits all passed the guard (re-checked at registration); no retry path |
| T-09-95 | closed | refit + sensitivity stage lock checks; manifests test_lock 0; live 0 (see 09-REVIEW IN-02) |
| T-09-96 | closed | ra:825-836 `_check_pipeline_version` requires 1.1.0 for refit and freeze (strict equality fails closed, IN-03) |
| T-09-97 | closed | rm:425-430 `--deployed` only for the protocol's deployed_variant; registry: only V4 deployed |
| T-09-98 | closed | ra:2385-2399 full weights sha compare (exit 3); frozen_set.json weights shas match the registry |
| T-09-99 | closed | rm:580 `--dry-run` writes nothing; 09-03-SUMMARY records the verbatim user reply "approve" (process evidence) |
| T-09-100 | closed | rm:239-263 `_live_lock_problems`; ra:2520 freeze `lock_status` + `lock_changed` exit 4 |
| T-09-101 | closed | `_pick_dev_slide` excludes the frozen split's test ids; privacy asserts on public payloads; access_count 0 |
| T-09-102 | closed | `_assert_public` over slides/models/inference payloads in the real test; 09-26-SUMMARY carries only slide_/inf_/feat_/ext_ ids |
| T-09-103 | closed | 09-26-SUMMARY records the verbatim user reply "confirmed" on labels and qualifiers (human judgment) |
| T-09-104 | closed | diff-scoped grep of added doc lines since 2f18fa8: 0 barcodes, 0 `.svs` |
| T-09-105 | closed | docs/DECISIONS.md: ADR-39 present, ADR-40/41/42 each defined once |
| T-09-106 | closed | 09-28-SUMMARY per-requirement level table (FUS-01 I,S; FUS-02 I,S,R; FUS-03 L; FUS-04 L,R; FUS-05 L) citing SUMMARY evidence |
| T-09-107 | closed | 09-28-SUMMARY counts from its own measured suite runs |

**Notes (informational, non-blocking).** T-09-99 and T-09-103 rest on user replies recorded verbatim in the SUMMARYs; the code-side parts (`--dry-run`, validated cards) are present. T-09-30's Phase 14 409 gate is future work; the declared mitigation (single bump + hand-off fixture) is present. Open 09-REVIEW info items with a security angle: IN-02 (a moved lock count exits 4 but leaves the top-level manifest `completed`; the next stage's preflight refuses), IN-03 (strict "1.1.0" equality, fails closed), IN-05 (null probes on probe-skipped cards, no explicit marker), IN-06 (= AR-09-02).

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-19
