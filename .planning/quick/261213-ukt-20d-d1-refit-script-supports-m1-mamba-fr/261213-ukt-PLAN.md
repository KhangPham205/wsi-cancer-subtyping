---
phase: 20-transmil-vs-mambamil
plan: 20D-D1
type: execute
wave: 1
depends_on: []
files_modified:
  - experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb
  - experiments/refit_context_baselines.py
  - experiments/tests/test_refit_context_baselines.py
  - experiments/kaggle/phase20d_m1_refit/make_notebook.py
  - experiments/kaggle/phase20d_m1_refit/phase20d_m1_refit.ipynb
  - experiments/kaggle/phase20d_m1_refit/kernel-metadata.json
autonomous: true
requirements:
  - 20D-D1
  - 20D-D3-prep
estimate:
  tokens: 30000
  raw_tokens: 30000
  tasks: 3
  confidence: high
must_haves:
  truths:
    - "The local notebook reproduces the M1 source/calibration half (refit epochs 2, pooled-OOF temperature) from the signed M1 CV output on CPU with counts/hashes only"
    - "refit_context_baselines.py accepts M1 while P1/P1-cls behaviour is unchanged, covered by a CPU-only test on a synthetic CV dir"
    - "The Kaggle kernel directory is prepared (notebook + kernel-metadata) and NOT pushed; the refit itself stays a human checkpoint"
  artifacts:
    - "experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb"
    - "experiments/tests/test_refit_context_baselines.py"
    - "experiments/kaggle/phase20d_m1_refit/phase20d_m1_refit.ipynb"
    - "experiments/kaggle/phase20d_m1_refit/kernel-metadata.json"
  key_links:
    - "notebook asserts the same signed pins the refit script enforces (protocol/split/cache/binding/training-defaults SHAs)"
---

<objective>
Extend the Phase 19 refit path to M1 (Route 2 demo) and prepare — but not push or run — the Kaggle M1 refit kernel.

Purpose: D1 of `.planning/phases/20-transmil-vs-mambamil/20D-DEMO-PLAN.md` (refit script supports M1 from the signed M1 CV output) plus the preparation half of D3 (Kaggle refit notebook ready for the user's human-checkpoint push).
Output: a local CPU-only prototype notebook, the extended refit script with tests, and the prepared kernel directory.
</objective>

<execution_context>
@~/.claude/gsd-core/workflows/execute-plan.md
@~/.claude/gsd-core/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@AGENTS.md
@.planning/phases/20-transmil-vs-mambamil/20D-DEMO-PLAN.md
@experiments/refit_context_baselines.py
@experiments/run_context_cv.py
@experiments/kaggle/phase19_baseline_refit/make_notebook.py
@experiments/kaggle/phase20b_m1_cv/kernel-metadata.json
@.planning/phases/20-transmil-vs-mambamil/20B-MAMBA-RUN.md
</context>

<tasks>

<task type="auto">
  <name>Task 1: Prototype the M1 refit source/calibration half in a local notebook</name>
  <files>experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb</files>
  <precondition>The signed M1 CV output exists at git-ignored data/kaggle-output-phase20b-m1-cv-v2/runs/M1/lr1e-4/ with run_config.json, summary.json and r{0..2}f{0..4}/{report.json,oof.json,checkpoint/}.</precondition>
  <action>Notebook-first per 20D-DEMO-PLAN.md: write the generator script at ~/.cache/wsi-gen/make_nb20d_01.py (outside the repo; generated notebook is committed), generate experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb, then execute it in place with ~/.local/share/uv/tools/jupyterlab/bin/jupyter-nbconvert --to notebook --execute --inplace --ExecutePreprocessor.kernel_name=wsi-repo. The notebook loads ONLY the M1 CV half of experiments/refit_context_baselines.py on CPU (no run_refit, no GPU): assert the signed pins from run_config.json (variant M1, lr 1e-4, protocol_status signed, protocol_sha256 7f6d4242…, split_sha256 1809edae…, cache_manifest_sha256 0e1c4fe1…, run_binding_sha256 373ccf14…, training_defaults_sha256 a226adc6…), summary.json (15/15 units, test_access_count 0), then read the 15 units' best epochs (expected [2,4,2,2,1,3,1,3,2,1,3,1,3,4,1] — assert exact match) and compute refit epochs via wsi_ai.evaluation.refit_rule.refit_epochs (expected 2, the lower median) plus the temperature via wsi_ai.evaluation.cv_analysis.fit_and_crossfit_temperature on the pooled OOF logits. Follow the 20C-01 notebook conventions; NO matplotlib in the venv (no plots); outputs are counts and sha256 hashes ONLY — never print slide ids, patient keys or barcodes. No training run on this host (no mamba_ssm, 4 GB GPU); the notebook must not touch the Phikon-v2 features or cohort pins, which are not on this host.</action>
  <verify>
    <automated>$(pwd)/src/backend/.venv/bin/python -c "import nbformat; nb=nbformat.read('experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb', as_version=4); assert all('slide_id' not in ''.join(c.get('source','') if isinstance(c.get('source'),str) else ''.join(c.get('source',[]))) and 'patient_key' not in ''.join(c.get('source','') if isinstance(c.get('source'),str) else ''.join(c.get('source',[]))) for c in nb.cells if c.cell_type=='code'), 'id leak in sources'" && $(pwd)/src/backend/.venv/bin/python -c "import json; nb=json.load(open('experiments/notebooks/phase20/20D-01_m1_refit_source.ipynb')); outs=' '.join(''.join(o.get('text','') if isinstance(o.get('text'),str) else ''.join(o.get('text',[]))) for c in nb['cells'] for o in c.get('outputs',[]) if o.get('output_type')=='stream'); assert 'slide_id' not in outs and 'barcode' not in outs.lower(), 'id leak in outputs'"</automated>
  </verify>
  <done>Executed notebook exists with refit epochs 2 derived from the asserted best-epoch list and a fitted temperature; cell sources and outputs contain counts/hashes only, no identifiers.</done>
</task>

<task type="auto">
  <name>Task 2: Accept M1 in refit_context_baselines.py with a CPU-only test</name>
  <files>experiments/refit_context_baselines.py, experiments/tests/test_refit_context_baselines.py</files>
  <action>Extend experiments/refit_context_baselines.py minimally: add M1 to the --variant choices at line 32 (P1/P1-cls parsing, pin checks, OOF/best-epoch reading and model_id derivation refit_m1 = refit_{variant} with '-' replaced by '_' are already variant-generic — keep every P1/P1-cls path byte-identical in behaviour). Refactor the CV-output validation half (config/summary pin check plus the per-unit report.json/oof.json walk and the 360-row coverage check) into a testable function that takes parsed config/summary/best-epochs/rows and returns the validated values, leaving main() wiring unchanged. Add experiments/tests/test_refit_context_baselines.py covering: --variant choices include M1 (parse args or help text), the validation function accepts a small synthetic CV dir (2 repeats x 2 folds with fabricated report.json/oof.json, no GPU, no real data, tmp_path only) and rejects a tampered variant/config mismatch. Do NOT touch frozen files, .env*, or docs/DECISIONS.md. Commits stage explicit paths only.</action>
  <verify>
    <automated>cd experiments && TMPDIR=$HOME/.cache/wsi-pytest-tmp $(pwd)/../src/backend/.venv/bin/python -m pytest tests/test_refit_context_baselines.py tests/test_run_context_cv.py -q</automated>
  </verify>
  <done>refit_context_baselines.py accepts M1; P1/P1-cls behaviour unchanged; new test file passes alongside tests/test_run_context_cv.py (foreground run, no full 82-minute suite).</done>
</task>

<task type="auto">
  <name>Task 3: Prepare the Kaggle phase20d_m1_refit kernel directory (no push)</name>
  <files>experiments/kaggle/phase20d_m1_refit/make_notebook.py, experiments/kaggle/phase20d_m1_refit/phase20d_m1_refit.ipynb, experiments/kaggle/phase20d_m1_refit/kernel-metadata.json</files>
  <action>Create experiments/kaggle/phase20d_m1_refit/ modelled on experiments/kaggle/phase19_baseline_refit/make_notebook.py and the signed M1 CV notebook in experiments/kaggle/phase20b_m1_cv/ (wheel-install + pin-assert pattern): make_notebook.py generates phase20d_m1_refit.ipynb; kernel-metadata.json uses id honolulu0630/wsi-phase20d-m1-refit, private, GPU T4, the pinned Docker image of the phase20b_m1_cv notebook, dataset_sources honolulu0630/wsi-code-20d (NEW code bundle to create at push time from this branch) + honolulu0630/wsi-cohort-meta + honolulu0630/wsi-feat-phikon2-dev + honolulu0630/wsi-wheels-t4, and attaches the signed M1 CV output the same way the template attaches prior outputs (kernel_sources entry for the M1 CV kernel). Notebook cells: (1) REQUIRED_COMMIT placeholder for the push-time bundle sha — state in a markdown cell that it MUST be filled at push time; (2) install the Mamba wheels from wsi-wheels-t4 with sha256 check + kernel-vs-reference parity gate; (3) assert the M1 CV pins (protocol 7f6d4242…, binding 373ccf14…, split 1809edae…, cache 0e1c4fe1…, 15/15 units, test_access_count 0); (4) run experiments/refit_context_baselines.py for M1 ONLY on one T4 (single-GPU command, --variant M1, --device cuda); (5) compute kernel-backend logits of the refit checkpoint on 3 development bags for the later D2 parity check, logging hashes/counts only; (6) write the run manifest + identifier scan as in the template (counts/hashes only). Human checkpoint: the plan must PREPARE the directory only and must NOT run kaggle kernels push or create/upload any dataset.</action>
  <verify>
    <automated>$(pwd)/src/backend/.venv/bin/python experiments/kaggle/phase20d_m1_refit/make_notebook.py && $(pwd)/src/backend/.venv/bin/python -c "import json; m=json.load(open('experiments/kaggle/phase20d_m1_refit/kernel-metadata.json')); assert m['id']=='honolulu0630/wsi-phase20d-m1-refit' and 'honolulu0630/wsi-wheels-t4' in m['dataset_sources'] and 'honolulu0630/wsi-code-20d' in m['dataset_sources']; nb=json.load(open('experiments/kaggle/phase20d_m1_refit/phase20d_m1_refit.ipynb')); src=' '.join(''.join(c.get('source',[])) for c in nb['cells']); assert 'REQUIRED_COMMIT' in src and '--variant' in src and 'M1' in src, 'notebook missing refit wiring'"</automated>
  </verify>
  <done>Kernel directory contains make_notebook.py, the generated .ipynb (REQUIRED_COMMIT marked as fill-at-push) and kernel-metadata.json; generator re-runs cleanly; nothing pushed to Kaggle.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| local notebook → signed CV output | untrusted OOF/row fields cross here; pins asserted before use |
| Kaggle kernel → prior outputs | foreign artefacts (CV run, wheels) asserted by sha before install/run |

## STRIDE Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation Plan |
|-----------|----------|-----------|----------|-------------|-----------------|
| T-20D-01 | Tampering | M1 CV output reuse | high | mitigate | assert protocol/split/cache/binding/training-defaults SHAs + 15/15 units + test_access_count 0 in notebook and kernel before refit |
| T-20D-02 | Information Disclosure | notebook/kernel logs | high | mitigate | counts/hashes only; identifier scan before manifest; never print slide ids, patient keys, barcodes |
| T-20D-SC | Tampering | pip installs (mamba wheels) | high | mitigate | install only the sha256-checked wsi-wheels-t4 wheels; human checkpoint owns the Kaggle push |
</threat_model>

<verification>
Task verifies are the gate: notebook id-leak greps, the new test file plus tests/test_run_context_cv.py in experiments/ (foreground, absolute venv python), and the kernel-directory regeneration check. No full experiments suite, no Kaggle push, no local training.
</verification>

<success_criteria>
D1 done: refit script accepts M1 with CPU-only tests; prototype notebook reproduces epochs 2 + temperature from the signed M1 CV output. D3 preparation done: kernel directory ready for the user's push checkpoint.
</success_criteria>

<output>
Create .planning/quick/261213-ukt-20d-d1-refit-script-supports-m1-mamba-fr/261213-ukt-SUMMARY.md when done
</output>
