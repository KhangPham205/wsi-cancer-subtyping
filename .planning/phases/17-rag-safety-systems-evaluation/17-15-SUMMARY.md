---
phase: 17-rag-safety-systems-evaluation
plan: 15
subsystem: evaluation
tags: [evaluator-pins, mdeberta, selene, weights-cli, httpx, sha256, d-28, d-30, f-12, f-13]

requires:
  - phase: 08-feature-encoders
    provides: "features/weights.py exit-code table and features/encoder_specs.py spec pattern (08-04), the structural analog"
  - phase: 13-grounded-generation
    provides: "Ollama and the installed Selene tag (13-02 environment); the judge digest check reuses 13's verification in 17-18"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-05 dynamic import guard (covers the two new modules: both stay torch-free)"
provides:
  - "wsi_ai.evaluation.evaluator_specs: EvaluatorSpec (frozen, validated), EVALUATOR_SPECS, get_evaluator_spec, NLI_LABEL_ORDER, ALLOWED_FILE_SUFFIXES, UnknownEvaluatorError"
  - "wsi_ai.evaluation.evaluator_weights: install_evaluator, verify_evaluator_dir (DirVerification), is_allowed_download_url, EvaluatorInstallError, main with install and status subcommands"
  - "judge_templates/: official Selene classification and absolute templates (unmodified YAML) with SOURCE.md (commit, sha256, licence facts)"
  - "pyproject package-data entry for wsi_ai.evaluation judge_templates"
affects: [17-16, 17-17, 17-18, every Phase 17 plan that loads the NLI scorer or the Selene judge]

actuals:
  tokens: 10200
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Pins resolved from responses received in the run, then cross-checked: git blob ids recomputed from the downloaded small files equal the HF tree API ids"
    - "Verify-then-rename install with an httpx request hook as host allow-list (a foreign redirect target never receives a request)"
    - "Suffix allow-list (.safetensors, .json, .model) in the spec validator instead of a deny-list of pickle/ONNX names"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/evaluator_specs.py
    - src/ai/wsi_ai/evaluation/evaluator_weights.py
    - src/ai/wsi_ai/evaluation/judge_templates/selene_classification.v1.yaml
    - src/ai/wsi_ai/evaluation/judge_templates/selene_absolute.v1.yaml
    - src/ai/wsi_ai/evaluation/judge_templates/SOURCE.md
    - src/ai/tests/test_eval_nli_judge.py
  modified:
    - src/ai/pyproject.toml

key-decisions:
  - "17-15 tracer gate ran in the auto-mode branch by the user's choice 'Approved, no more stops' (given at 17-05): no human checkpoint; the tracer verify was re-run after its commit and passed before the expansion tasks started"
  - "The Selene spec licence records both facts: the installed GGUF repo card says llama3.1, the original card says apache-2.0 with base model meta-llama/Llama-3.1-8B-Instruct"
  - "Host allow-list is enforced in an httpx request hook (before each hop is sent) plus a final-URL check, stricter than the planned post-redirect check"
  - "status re-hashes by default (about 2 s for 557 MB); --quick compares byte sizes only and reports installed instead of verified"

patterns-established:
  - "EvaluatorSpec.file_sizes next to files: cheap size check and a bound on streamed bytes during install (an oversized stream exits 3 before it fills the disk)"

requirements-completed: []

coverage:
  - id: D1
    description: "Both evaluators are pinned by exact revision, per-file sha256 and digest, validated at construction (40-hex revision, 64-hex hashes, label order, no pickle/ONNX names)"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_evaluator_specs_well_formed (+ test_evaluator_spec_refuses_unsafe_file_names, test_evaluator_spec_refuses_short_revision_and_digest)"
        status: pass
    human_judgment: false
  - id: D2
    description: "evaluator_weights status reports missing/installed/verified/mismatch (judge: external) as JSON without any filesystem path; verify_evaluator_dir re-hashes every pinned file"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_evaluator_weights_status, #test_verify_evaluator_dir_detects_mismatch_and_missing"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.evaluation.evaluator_weights status (exit 0, both entries, no path)"
        status: pass
    human_judgment: false
  - id: D3
    description: "install downloads only byte-for-byte as pinned: wrong sha refused (exit 3) and removed, redirects to *.hf.co followed, foreign hosts refused (exit 1), torch-free"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_evaluator_weights_wrong_sha_refused_and_removed, #test_evaluator_weights_follows_redirects, #test_evaluator_weights_refuses_foreign_redirect_host, #test_evaluator_weights_host_allowlist, #test_evaluator_weights_install_rejects_unknown_and_judge"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_import_guard.py (evaluator_specs and evaluator_weights discovered and torch-free)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Official Selene templates vendored unmodified with upstream URL, commit, sha256 and licence facts; shipped as package data"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_nli_judge.py#test_judge_templates_match_source_sha256, #test_judge_templates_ship_as_package_data"
        status: pass
    human_judgment: false
  - id: D5
    description: "The real 557 MB install and a live download through the redirect to the HF CDN are not exercised here (deferred to user action 1 in 17-17); the host list rests on a mock and on the allow-list rule of RESEARCH A4"
    requirement: "EVR-02"
    verification: []
    human_judgment: true
    rationale: "The install itself is user action 1 in 17-17; this plan only reads metadata and hashes the small files, so the real CDN host names a live install redirects to are not observed"

duration: 7min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 15: Evaluator pins, weights CLI and Selene templates Summary

**mDeBERTa NLI (revision b5113eb3, seven sha256-pinned files) and Selene-1-Mini (Ollama digest 84feae7a...) pinned in a validated spec registry, a torch-free verify-then-rename install/status CLI with a Hugging Face host allow-list, and the official Selene YAML templates vendored byte-for-byte with their source record.**

## Performance

- **Duration:** 7 min
- **Started:** 2026-10-22T11:16:02Z
- **Completed:** 2026-10-22T11:23:00Z
- **Tasks:** 3 (tracer, then two TDD tasks; 5 task commits)
- **Files modified:** 7 (6 created, 1 modified)

## Accomplishments

- **Pins resolved in this run.** HF model API `https://huggingface.co/api/models/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` returned sha `b5113eb38ab63efdd7f280f8c144ea8b13f978ce` (licence mit, not gated); the tree API at that sha returned the LFS oids. The expectation of the plan held exactly: revision starts `b5113eb3`, `model.safetensors` sha256 starts `7c8e29f1` and ends `4a8541`, so no stop was needed. The four small files were downloaded once from `.../resolve/<sha>/<file>` and hashed (F-12); their git blob ids recomputed from the same bytes matched the tree API ids, an independent integrity check. Resolved at 2026-10-22 11:16-11:17 UTC.
- **Pinned NLI files (sha256, bytes):**
  - `model.safetensors` `7c8e29f1115986d032e92b0fbaa0bdef1062a46f658b08705f237c05014a8541`, 557652046 (LFS oid)
  - `spm.model` `13c8d666d62a7bc4ac8f040aab68e942c861f93303156cc28f5c7e885d86d6e3`, 4305025 (LFS oid)
  - `tokenizer.json` `e23095eb61ba944c7be3a5d3e8ec19e37ce7ced0daa03550bde03e83c21b3f8a`, 16316151 (LFS oid)
  - `config.json` `bc7b85f164a17c1b007d87fb99d3676f4a4d2e6511d2288dd3f5334dc0f34e6b`, 1093 (hashed)
  - `added_tokens.json` `fb697283833d25e2c711f1bc37730ecd8b20f4bd5f015db1d84aefe0adc9155a`, 23 (hashed)
  - `special_tokens_map.json` `311de3f4eed9d76a43bf0d71f10e62e086ca65ccce9f15d5da0d2098bf519ecc`, 173 (hashed)
  - `tokenizer_config.json` `25e9f84c6b43da7bff43a0aee8eeee2c8a39d246823d8464b9275ef704eab42f`, 467 (hashed)
  - The UNVERIFIED mark of D-28 is dropped. `pytorch_model.bin` (557692715 B, in the tree) and the `onnx/` directory were seen in the tree listing and are never pinned or downloaded. `config.json` id2label is 0 entailment, 1 neutral, 2 contradiction.
- **Judge pin.** Read-only `GET http://127.0.0.1:11434/api/tags` (2026-10-22): `hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest`, digest `84feae7a436463b146f593a4bf53673e95eadfd13751d5460a4ea9282cfa2d71`, 4920741522 B, as expected. No pull, generate or `/api/ps` call was made.
- **`evaluator_specs.py`:** frozen `EvaluatorSpec` that validates at construction (40-hex revision, 64-hex digests, a suffix allow-list that excludes pickle and ONNX, label order, judge fields), `EVALUATOR_SPECS`, `get_evaluator_spec`, `NLI_LABEL_ORDER`.
- **`evaluator_weights.py`:** `status` (default re-hash, `--quick` size-only) and `install --evaluator ID [--dest DIR]`. One `httpx.Client(follow_redirects=True, trust_env=False)`, a request hook that refuses any hop outside `huggingface.co`, `*.hf.co`, `*.huggingface.co` (https, default port) before it is sent, streaming into `.tmp-<file>` with a size bound, sha256 compare, `os.replace`, cleanup in `finally`; exit 3 on mismatch, exit 1 on transport or foreign host, exit 2 on unknown evaluator or the judge (points to `ollama pull`). Default `--dest` is `<repo>/data/models/evaluators` from `repo_root()`; files live in `<dest>/<evaluator_id>/`. Nothing was installed under `data/models/`.
- **Vendored templates.** Upstream commit `418c5ce2d8c4d89c5bd971ce60c7589eb8f9d8de` (2025-04-14, resolved from the GitHub API): `selene_classification.v1.yaml` sha256 `d36d65d2...f354c5` (upstream `classification.yaml`), `selene_absolute.v1.yaml` sha256 `7567c76a...b6b1ce` (upstream `absolute-scoring.yaml`); git blob ids recomputed and equal to the contents API. `SOURCE.md` holds URLs, commit, full hashes and licence facts; the package-data entry ships them.

## Task Commits

1. **Task 1 (tracer): pins resolved read-only, evaluator_specs, status** - `f443467` (feat)
2. **Task 2: install, RED** - `27fef31` (test)
3. **Task 2: install, GREEN** - `2a2c520` (feat)
4. **Task 3: templates and package data, RED** - `2266dd9` (test)
5. **Task 3: templates, SOURCE.md, pyproject, GREEN** - `4b53a17` (feat)

**Plan metadata:** the docs commit of this SUMMARY with STATE and ROADMAP.

## Tracer gate

Task 1 was a `type="tracer"`. By the user's choice ("Approved, no more stops", recorded at 17-05) the interactive checkpoint was skipped and the auto-mode branch ran: after the commit the tracer `<verify>` (pytest of `test_eval_nli_judge.py` and `evaluator_weights status`) was re-run, passed (exit 0), and the expansion tasks started.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/evaluator_specs.py` - pinned evaluator registry (D-28, D-30)
- `src/ai/wsi_ai/evaluation/evaluator_weights.py` - torch-free install/status CLI and `verify_evaluator_dir`
- `src/ai/wsi_ai/evaluation/judge_templates/selene_classification.v1.yaml`, `selene_absolute.v1.yaml` - official templates, unmodified
- `src/ai/wsi_ai/evaluation/judge_templates/SOURCE.md` - upstream URL, commit, sha256, licence facts
- `src/ai/pyproject.toml` - package-data entry `wsi_ai.evaluation` (no new dependency)
- `src/ai/tests/test_eval_nli_judge.py` - 22 tests (26 with the import guard file), all passing, no network

## Decisions Made

- Tracer gate in auto-mode branch by the user's earlier choice (see above).
- The Selene spec licence string states both facts: the installed GGUF card says `llama3.1`, the original card says `apache-2.0` (base model `meta-llama/Llama-3.1-8B-Instruct`). Plan 17-17 user action 2 should state both. This differs slightly from the plan text, which mentioned only the original card's `apache-2.0`.
- Host allow-list enforced in a request hook before each hop plus a final-URL check (stricter than the planned post-redirect check; the "foreign host" test asserts the foreign host is never contacted).
- Suffix allow-list instead of a name deny-list, so no unexpected checkpoint format can be pinned and `evaluator_specs.py` contains neither `pytorch_model.bin` nor `onnx` (acceptance grep prints 0).
- NLI `languages` lists the model card's 27 fine-tuning languages (English plus the 26 of the multilingual-NLI set, README of the pinned revision), including Vietnamese; the Selene card lists en, de, fr, it, pt, es (no Vietnamese).

## Deviations from Plan

None - plan executed exactly as written. Additions within the plan's intent: `file_sizes` field and size bound on streamed bytes, `--quick` status flag, extra tests (unsafe file names, short revision and digest, host allow-list table, unknown evaluator and judge install, package data), and the F-13 `.yaml` departure from D-30's `.txt` names (already planned, flagged in `SOURCE.md`).

**Total deviations:** 0 auto-fixed. **Impact on plan:** none.

## Issues Encountered

None. All three network sources answered as expected; the 557 MB weights and the ONNX files were not downloaded.

## Known Stubs

None.

## Threat Flags

None. The new network surface (httpx download from Hugging Face) is the one the plan's threat model covers (T-17-15-01..04), and each `mitigate` disposition is implemented and tested: pinned revision and per-file sha256 with verify-then-rename (T-17-15-01), no pickle in the spec (T-17-15-02, suffix allow-list), host allow-list and `trust_env=False` (T-17-15-03), unmodified templates with a hash test (T-17-15-04).

## User Setup Required

None - no external service configuration required. (The 557 MB install is user action 1 in 17-17: `python -m wsi_ai.evaluation.evaluator_weights install --evaluator nli_mdeberta_v3_xnli`.)

## Next Phase Readiness

- 17-16/17-17 can load `MDebertaNliScorer(<dest>/nli_mdeberta_v3_xnli)` after calling `verify_evaluator_dir`, and 17-18's judge can read the digest and tag from `EVALUATOR_SPECS["selene_1_mini_q4km"]` and build prompts from the parsed `user_template`.
- Not observed: which CDN host a live install redirects to (A4 stays an assumption until user action 1; the allow-list accepts `*.hf.co` and `*.huggingface.co` by rule; no live redirect was followed in this run, the small files resolved through `huggingface.co/api/resolve-cache/...` on the same host). If a live install is refused with `foreign_redirect_host`, the message names the host to review.
- The reply tokens `**Reasoning:**` / `**Result:**` are in the upstream template text; the parser is still to be proven against a real Selene reply (A5).

## Self-Check: PASSED

- Files exist: evaluator_specs.py, evaluator_weights.py, both templates, SOURCE.md, test_eval_nli_judge.py (all FOUND).
- Commits `f443467`, `27fef31`, `2a2c520`, `2266dd9`, `4b53a17` exist in `git log`.
- `tests/test_eval_nli_judge.py` + `tests/test_eval_import_guard.py`: 26 passed; `evaluator_weights status` exit 0; `grep -c "pytorch_model.bin\|onnx"` on evaluator_specs.py prints 0; `grep -c judge_templates pyproject.toml` prints 1; torch not in `sys.modules` after importing evaluator_weights.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-22*
