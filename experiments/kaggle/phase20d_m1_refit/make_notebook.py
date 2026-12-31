"""Generate the Phase 20D M1 refit Kaggle notebook (D3 preparation only; never pushed here).

Built from ``phase20b_m1_cv/make_notebook.py`` (wheel-install + pin-assert pattern) and the
19-05 refit template (refit + manifest + identifier scan): the same bundle, image, split,
cache and binding checks, the refit of M1 only on one T4, kernel-backend parity logits on
3 development bags, and the compact run manifest. No Kaggle upload happens in this repo.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent


def markdown(source: str) -> dict:
    return {"cell_type": "markdown", "metadata": {},
            "source": textwrap.dedent(source).strip().splitlines(True)}


def code(source: str) -> dict:
    return {
        "cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
        "source": textwrap.dedent(source).strip().splitlines(True),
    }


cells = [
    markdown("""
    # 20D-D3: refit M1 under the signed 19-S3 protocol (human-checkpoint push)

    Refits M1 (Phikon-v2 features, shared `context_mil` base, Hilbert-ordered bidirectional
    Mamba mixer) from the signed 20B CV output at the frozen shared learning rate 1e-4
    (`experiments/configs/phase19_run_binding.json`), then records kernel vs reference-scan logits on
    3 development bags for the D2 parity check. No held-out slide is mounted; the refit
    train/inner-val sets partition the proven 120-slide development cohort.

    Attach the private datasets `honolulu0630/wsi-code-20d` (a NEW code bundle: a git bundle
    of the push-time branch, created at push time), `honolulu0630/wsi-cohort-meta`,
    `honolulu0630/wsi-feat-phikon2-dev` version 1, `honolulu0630/wsi-wheels-t4`, and the saved
    output of `honolulu0630/wsi-k20b-mamba-cv`. T4 x1 is enough; Internet on; original
    environment pinned (the image is asserted in cell 2). Owner: HungPham-VNU.

    REQUIRED_COMMIT (cell 2) MUST be filled with the push-time bundle's short commit before
    pushing; the notebook fails fast otherwise. A human approves the push and the run.
    """),
    code("""
    # 1. Select and verify the exact immutable code bundle (created from the push-time branch).
    import glob, hashlib, json, os, shutil, subprocess, sys, time

    REQUIRED_COMMIT = "71310ea"      # push-time bundle commit (honolulu0630/wsi-code-20d v4)
    KIN, KWORK = "/kaggle/input", "/kaggle/working"
    OUT, RUN = f"{KWORK}/phase20d-m1-refit", f"{KWORK}/runs"
    CODE, W = "/tmp/wsi-code", "/tmp/wsi"
    T0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    bundles = sorted(glob.glob(f"{KIN}/**/wsi-code-*.bundle", recursive=True))
    assert len(bundles) == 1, f"expected exactly one code bundle; found {len(bundles)}"
    if os.path.isdir(CODE):
        shutil.rmtree(CODE)
    subprocess.run(["git", "clone", "-q", bundles[0], CODE], check=True)
    SHA = subprocess.check_output(["git", "-C", CODE, "rev-parse", "HEAD"], text=True).strip()
    assert REQUIRED_COMMIT, "BLOCKED: set REQUIRED_COMMIT to the push-time bundle commit before pushing"
    assert SHA.startswith(REQUIRED_COMMIT), f"bundle is {SHA[:12]}, expected {REQUIRED_COMMIT}"
    assert not subprocess.check_output(["git", "-C", CODE, "status", "--porcelain"], text=True).strip()
    BUNDLE_SHA = hashlib.sha256(open(bundles[0], "rb").read()).hexdigest()
    BINDING = f"{CODE}/experiments/configs/phase19_run_binding.json"
    assert os.path.isfile(BINDING) and json.load(open(BINDING, encoding="utf-8"))["status"] == "frozen"
    print({"code_sha": SHA, "bundle_sha256": BUNDLE_SHA,
           "binding_sha256": hashlib.sha256(open(BINDING, "rb").read()).hexdigest()})
    """),
    code("""
    # 2. Install the package from the checked-out bundle and assert the pinned Kaggle runtime.
    install = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", "-e",
                              f"{CODE}/src/ai[ml]"], capture_output=True, text=True)
    print(install.stderr[-1500:])
    assert install.returncode == 0, "wsi_ai[ml] install failed"
    import importlib, torch
    if f"{CODE}/src/ai" not in sys.path:
        sys.path.insert(0, f"{CODE}/src/ai")
    importlib.invalidate_caches()
    import wsi_ai
    assert wsi_ai.__file__.startswith(CODE), wsi_ai.__file__
    EXPECTED_IMAGE = "gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf"
    IMAGE = os.environ.get("KAGGLE_DOCKER_IMAGE")
    assert IMAGE == EXPECTED_IMAGE, f"Kaggle image mismatch: {IMAGE}"
    assert torch.cuda.device_count() >= 1, "no CUDA GPU attached"
    assert all("T4" in torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count()))
    ENV = {"image": IMAGE, "torch": torch.__version__, "cuda": torch.version.cuda,
           "gpu_names": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]}
    print(ENV)
    """),
    code("""
    # 3. Mamba only: install the saved sm_75 wheels (wsi-wheels-t4, sha256-checked) and prove kernel == reference scan.
    WHEELS = {"causal_conv1d-1.7.0": None, "mamba_ssm-2.3.2.post1": None}
    found = sorted(glob.glob(f"{KIN}/**/*.whl", recursive=True))
    sums_files = sorted(glob.glob(f"{KIN}/**/wsi-wheels-t4/SHA256SUMS.txt", recursive=True)) or \\
                 [p for p in sorted(glob.glob(f"{KIN}/**/SHA256SUMS.txt", recursive=True))
                  if any(os.path.dirname(w) == os.path.dirname(p) for w in found)]
    assert sums_files, "BLOCKED: attach honolulu0630/wsi-wheels-t4 (its SHA256SUMS.txt is missing)"
    pinned = dict(line.split()[::-1] for line in open(sums_files[0], encoding="utf-8") if line.strip())
    for prefix in WHEELS:
        hits = [w for w in found if os.path.basename(w).startswith(prefix)]
        assert len(hits) == 1, f"BLOCKED: expected one {prefix} wheel, found {len(hits)}"
        digest = hashlib.sha256(open(hits[0], "rb").read()).hexdigest()
        assert pinned.get(os.path.basename(hits[0])) == digest, f"{prefix} wheel sha256 differs from SHA256SUMS.txt"
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", hits[0]], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-1500:]
        WHEELS[prefix] = digest
    env_pt = {**os.environ, "TMPDIR": "/tmp/pt"}; os.makedirs("/tmp/pt", exist_ok=True)
    k = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-v", "-rs", "-p", "no:cacheprovider",
                        "tests/test_mamba_mixer.py::test_kernel_matches_reference_when_available"],
                       cwd=f"{CODE}/src/ai", capture_output=True, text=True, env=env_pt)
    assert "PASSED" in k.stdout, "the kernel-vs-reference parity test did not pass: " + k.stdout[-800:]
    KERNEL = {"wheels_sha256": WHEELS, "kernel_parity": "passed"}
    print(KERNEL)
    """),
    code("""
    # 4. Re-prove the development-only split, pin the K-04 feature cache, and assert the signed M1 CV pins.
    IN_META = sorted(glob.glob(f"{KIN}/**/cohort-meta/data", recursive=True))
    SUMS = sorted(glob.glob(f"{KIN}/**/handoff-SHA256SUMS.txt", recursive=True))
    assert len(IN_META) == len(SUMS) == 1, "missing or duplicate cohort metadata handoff"
    for sub in ("raw", "splits"):
        if not os.path.isdir(f"{W}/data/{sub}"):
            shutil.copytree(f"{IN_META[0]}/{sub}", f"{W}/data/{sub}")
    SPLIT = f"{W}/data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json"
    PINS = f"{W}/data/splits/tcga_nsclc_luad_lusc/dev_subset"
    proof_cmd = [sys.executable, f"{CODE}/experiments/datasets/tcga_nsclc/derive_dev_pins.py", "derive",
                 "--task-config", f"{CODE}/experiments/configs/tcga_nsclc_luad_lusc.yaml",
                 "--label-csv", f"{W}/data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv",
                 "--selection-csv", f"{W}/data/raw/tcga_nsclc/manifest/selection_v1.csv", "--split", SPLIT,
                 "--registry", f"{W}/data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json",
                 "--handoff-sums", SUMS[0], "--out-dir", PINS]
    proof = subprocess.run(proof_cmd, cwd=f"{CODE}/src/ai", capture_output=True, text=True)
    print(proof.stdout[-1200:], proof.stderr[-1200:])
    assert proof.returncode == 0, "dev-subset proof failed"
    shutil.copy2(f"{PINS}/dev_subset_proof.json", OUT)

    def feature_root(path):
        return os.path.isdir(path) and any(os.path.isdir(f"{slide}/features")
                                            for slide in glob.glob(f"{path}/slide_*"))
    feature_inputs = [p for p in sorted(glob.glob(f"{KIN}/**/wsi-feat-phikon2-dev*", recursive=True)) if feature_root(p)]
    manifests = sorted(glob.glob(f"{KIN}/**/k04/k04_manifest.json", recursive=True))
    coverages = sorted(glob.glob(f"{KIN}/**/k04/cohort_features_dev_v1.json", recursive=True))
    maps = sorted(glob.glob(f"{KIN}/**/k04/extraction_map_v1.json", recursive=True))
    assert len(feature_inputs) == len(manifests) == len(coverages) == len(maps) == 1
    coverage = json.load(open(coverages[0], encoding="utf-8"))
    assert coverage["summary"]["n_ok"] == coverage["summary"]["n_slides"] == 120
    EMAP = f"{PINS}/extraction_map_v1.json"
    shutil.copy2(maps[0], EMAP)
    emap = json.load(open(EMAP, encoding="utf-8"))
    assert emap["complete"] and emap["n_slides"] == 120
    assert coverage["cohort_extractions_sha256"] == emap["rehosted_registry_sha256"]
    FEAT = f"{W}/feat"
    if not os.path.isdir(FEAT):
        shutil.copytree(feature_inputs[0], FEAT)
    MANIFEST = manifests[0]
    MANIFEST_SHA = hashlib.sha256(open(MANIFEST, "rb").read()).hexdigest()
    assert MANIFEST_SHA == "0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920"
    SPLIT_SHA = hashlib.sha256(open(SPLIT, "rb").read()).hexdigest()
    assert SPLIT_SHA == "1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e"
    shutil.copy2(EMAP, OUT)

    CV_SUMMARIES = sorted(glob.glob(f"{KIN}/**/runs/M1/lr1e-4/summary.json", recursive=True))
    assert len(CV_SUMMARIES) == 1, f"expected one M1 CV output; found {len(CV_SUMMARIES)}"
    CV_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(CV_SUMMARIES[0])))
    CV_MANIFESTS = sorted(glob.glob(f"{KIN}/**/phase20b-m1-cv/run_manifest.json", recursive=True))
    assert len(CV_MANIFESTS) == 1
    prior = json.load(open(CV_MANIFESTS[0], encoding="utf-8"))
    assert prior["schema"] == "phase20b-m1-cv-run/1" and prior["variant"] == "M1"
    assert prior["n_units_completed"] == prior["n_units_expected"] == 15
    assert prior["binding_sha256"] == "373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996"
    assert prior["protocol_sha256"] == "7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799"
    assert prior["split_sha256"] == SPLIT_SHA and prior["cache_manifest_sha256"] == MANIFEST_SHA
    assert prior["selected_learning_rate"] == 1e-4
    cv_summary = json.load(open(CV_SUMMARIES[0], encoding="utf-8"))
    assert cv_summary["variant"] == "M1" and cv_summary["test_access_count"] == 0
    assert cv_summary["n_units_completed"] == cv_summary["n_units_expected"] == 15
    print({"m1_cv_units": cv_summary["n_units_completed"], "test_access_count": 0,
           "mean_auc": round(cv_summary["metrics"]["roc_auc"]["mean"], 4)})
    """),
    code("""
    # 5. Refit M1 only, on one T4 (single-GPU command, --variant M1, --device cuda).
    REFIT = f"{CODE}/experiments/refit_context_baselines.py"
    MODEL_ID = "tcga_nsclc_m1_context_mil_mamba_phikonv2_v1"   # registry id (20D-DEMO-PLAN D4)
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    jobs_dir = "/tmp/wsi-refit-jobs-0"
    os.makedirs(jobs_dir, exist_ok=True)
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "0", "WSI_JOBS_DIR": jobs_dir, "WSI_REPO_ROOT": CODE}
    cmd = [sys.executable, REFIT, "--variant", "M1", "--pins-dir", PINS, "--split", SPLIT,
           "--extraction-map", EMAP, "--processed-dir", FEAT, "--cache-manifest", MANIFEST,
           "--protocol", PROTOCOL, "--binding", BINDING,
           "--cv-dir", f"{CV_ROOT}/M1/lr1e-4", "--out-dir", f"{OUT}/M1", "--device", "cuda",
           "--scan-backend", "kernel",  # must equal the signed M1 CV run (checked by the script)
           "--model-id", MODEL_ID]
    started = time.time()
    refit = subprocess.run(cmd, cwd=f"{CODE}/src/ai", env=env, capture_output=True, text=True)
    print(refit.stdout[-2500:], refit.stderr[-1500:])
    assert refit.returncode == 0, f"M1 refit failed or guard refused: {refit.returncode}"
    result = json.load(open(f"{OUT}/M1/refit_result.json", encoding="utf-8"))
    assert result["status"] == "completed" and result["guard"]["passed"]
    RESULTS = {"refit_seconds": round(time.time() - started, 1)}
    RESULTS["refit"] = result
    print({"E": result["epochs"], "T": round(result["temperature"], 4)})
    """),
    code("""
    # 6. D2 parity: kernel vs reference scan on the refit checkpoint, 3 development bags (no ids in output).
    import torch
    from pathlib import Path as _Path
    from wsi_ai.models.checkpoint import load_checkpoint

    sys.path.insert(0, f"{CODE}/experiments")
    import run_context_cv
    from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags

    contract, model = load_checkpoint(_Path(f"{OUT}/M1/checkpoint/{MODEL_ID}"), device="cuda")
    assert contract.architecture == "context_mil", contract.architecture
    scan = ((contract.model_config or {}).get("mixer_config") or {}).get("scan_backend")
    assert scan == "kernel", f"refit checkpoint must run the kernel scan, got {scan}"
    inputs = run_context_cv.load_inputs(_Path(PINS), _Path(SPLIT), _Path(EMAP))
    dev_ids = sorted(inputs["dataset"].by_slide_id())
    bags, missing, _notes = resolve_bags(
        _Path(FEAT), inputs["dataset"], dev_ids, FeatureSelector(encoder_id="phikon_v2"),
        extraction_ids=inputs["extraction_ids"])
    assert not missing, f"dev bags missing: {len(missing)}"
    # Smallest bag with >= 100 patches, the median bag and the largest bag (the memory-heavy case).
    ordered = [b for b in sorted(bags, key=lambda b: b.patch_count) if b.patch_count >= 100]
    picked = [ordered[0], ordered[len(ordered) // 2], ordered[-1]]
    assert len({id(b) for b in picked}) == 3, "need three distinct development bags with >= 100 patches"
    ds = FeatureBagDataset(picked, with_coords=True)
    # The same weights with the pure-PyTorch reference scan: what the demo laptop (no mamba_ssm) will run.
    import copy as _copy
    from wsi_ai.models.factory import build_model
    ref_cfg = _copy.deepcopy(contract.model_config)
    ref_cfg["mixer_config"]["scan_backend"] = "reference"
    ref_model = build_model(contract.architecture, ref_cfg).to("cuda")
    ref_model.load_state_dict(model.state_dict(), strict=True)
    PARITY_ATOL = 2e-3  # the K-03a kernel vs reference tolerance
    parity = []
    model.eval(); ref_model.eval()
    with torch.no_grad():
        for i in range(3):
            emb, coords, _label, _sid = ds[i]
            emb, coords = emb.to("cuda", dtype=torch.float32), coords.to("cuda")
            k_logits = model(emb, coords=coords).logits.detach().cpu().to(torch.float32)
            r_logits = ref_model(emb, coords=coords).logits.detach().cpu().to(torch.float32)
            diff = float((k_logits - r_logits).abs().max())
            parity.append({"bag_rank": ["smallest>=100", "median", "largest"][i], "n_patches": int(emb.shape[0]),
                           "kernel_logits": [float(v) for v in k_logits.numpy().ravel()],
                           "reference_logits": [float(v) for v in r_logits.numpy().ravel()],
                           "max_abs_diff": diff,
                           "same_argmax": bool(k_logits.argmax() == r_logits.argmax())})
    worst = max(p["max_abs_diff"] for p in parity)
    parity_path = _Path(f"{OUT}/parity_kernel_vs_reference.json")
    parity_path.write_text(json.dumps({"schema": "phase20d-parity/1", "atol": PARITY_ATOL, "max_abs_diff": worst,
                                       "passed": worst <= PARITY_ATOL and all(p["same_argmax"] for p in parity),
                                       "bags": parity}, indent=1, sort_keys=True) + "\\n", encoding="utf-8")
    print({"n_bags": len(parity), "patch_counts": [p["n_patches"] for p in parity], "max_abs_diff": worst})
    assert worst <= PARITY_ATOL and all(p["same_argmax"] for p in parity), "kernel vs reference parity failed"
    """),
    code("""
    # 7. Save a compact provenance record and scan exported files for real identifiers.
    result = RESULTS["refit"]
    RESULTS.update({"schema": "phase20d-m1-refit-run/1", "code_sha": SHA, "bundle_sha256": BUNDLE_SHA,
                    "binding_sha256": hashlib.sha256(open(BINDING, "rb").read()).hexdigest(),
                    "protocol_sha256": prior["protocol_sha256"], "split_sha256": SPLIT_SHA,
                    "cache_manifest_sha256": MANIFEST_SHA, "environment": ENV, "kernel": KERNEL,
                    "elapsed_seconds": round(time.time() - T0, 1), "variant": "M1",
                    "parity_sha256": hashlib.sha256(open(f"{OUT}/parity_kernel_vs_reference.json", "rb").read()).hexdigest()})
    import csv
    from wsi_ai import privacy
    real_ids = set()
    for rel in ("tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv", "tcga_nsclc/manifest/selection_v1.csv"):
        for row in csv.DictReader(open(f"{W}/data/raw/{rel}", encoding="utf-8")):
            for value in row.values():
                if value:
                    real_ids.update(x.lower() for x in privacy.GDC_UUID.findall(value))
                    real_ids.update(x.lower() for x in privacy.TCGA_BARCODE.findall(value))
    hits = []
    for root, _, files in os.walk(KWORK):
        for filename in files:
            path = os.path.join(root, filename)
            if filename.endswith((".pt", ".whl", ".h5")):
                continue
            try:
                content = open(path, errors="ignore").read()
            except OSError:
                continue
            found = {x.lower() for x in set(privacy.TCGA_BARCODE.findall(content)) | set(privacy.GDC_UUID.findall(content))}
            if found & real_ids:
                hits.append(os.path.relpath(path, KWORK))
    assert not hits, f"real identifiers found in exported files: {hits}"
    json.dump(RESULTS, open(f"{OUT}/refit_manifest.json", "w"), indent=1, sort_keys=True)
    print({k: RESULTS[k] for k in ("variant", "elapsed_seconds", "refit_seconds")})
    print({"E": result["epochs"], "T": round(result["temperature"], 4)})
    """),
]

notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
for index, cell in enumerate(cells, start=1):
    cell["id"] = f"phase20d-m1-refit-{index}"
(HERE / "phase20d_m1_refit.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("wrote", HERE / "phase20d_m1_refit.ipynb")
