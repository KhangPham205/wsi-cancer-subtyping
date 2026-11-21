"""Generate the signed Phase 19 P1-cls learning-rate pilot notebook."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def markdown(source: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": textwrap.dedent(source).strip().splitlines(True)}


def code(source: str) -> dict:
    return {
        "cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
        "source": textwrap.dedent(source).strip().splitlines(True),
    }


cells = [
    markdown("""
    # 19-05: P1-cls learning-rate pilot (signed 19-S3)

    Runs only the pre-registered repeat-0 selector pilot for `P1-cls` (`ContextMIL` + identity mixer) on the
    120-slide development cohort. It compares the fixed rates `1e-4` and `5e-4`; if their mean fold AUROC gap
    is at most `0.005`, it selects the lower rate. This pilot is used only to bind the shared rate before the
    remaining CV units. Its AUROC is not reported as a final model estimate.

    The signed ADR-75 is committed on `dev` before this labelled run. No test split is mounted or accessed.
    Attach these private Kaggle datasets: `dinhtri950/wsi-code-t1-contract` (new bundle containing the signed
    runner), `honolulu0630/wsi-cohort-meta`, and `honolulu0630/wsi-feat-phikon2-dev` version 1. Select **T4 x2**,
    enable Internet, and use the original pinned Kaggle environment.
    """),
    code("""
    # 1. Clone the immutable code bundle and record its revision.
    import glob, hashlib, json, os, shutil, subprocess, sys, time

    REQUIRED_COMMIT = "118fd07e"
    KIN, KWORK = "/kaggle/input", "/kaggle/working"
    OUT = f"{KWORK}/phase19-p1cls-pilot"
    CODE, W = "/tmp/wsi-code", "/tmp/wsi"
    RUN = f"{KWORK}/runs"
    T0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    bundles = sorted(glob.glob(f"{KIN}/**/wsi-code-{REQUIRED_COMMIT}*.bundle", recursive=True))
    assert len(bundles) == 1, f"expected exactly one bundle for {REQUIRED_COMMIT}; found {len(bundles)}"
    if not os.path.isdir(CODE):
        subprocess.run(["git", "clone", "-q", "--branch", "phase19-shared", bundles[0], CODE], check=True)
    SHA = subprocess.check_output(["git", "-C", CODE, "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "-C", CODE, "merge-base", "--is-ancestor", REQUIRED_COMMIT, SHA], check=True)
    assert not subprocess.check_output(["git", "-C", CODE, "status", "--porcelain"], text=True).strip()
    assert os.path.isfile(f"{CODE}/experiments/run_context_cv.py")
    RESULTS = {"schema": "phase19-p1cls-pilot/1", "code_sha": SHA,
               "code_bundle_sha256": hashlib.sha256(open(bundles[0], "rb").read()).hexdigest()}
    print({"code_sha": SHA, "bundle_sha256": RESULTS["code_bundle_sha256"]})
    """),
    code("""
    # 2. Install the checked-out AI package and assert the pinned Kaggle runtime.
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
    assert torch.cuda.device_count() == 2, f"expected T4 x2, got {torch.cuda.device_count()} GPU(s)"
    RESULTS["environment"] = {"image": IMAGE, "torch": torch.__version__, "cuda": torch.version.cuda,
                              "gpu_names": [torch.cuda.get_device_name(i) for i in range(2)]}
    print(RESULTS["environment"])
    """),
    code("""
    # 3. Re-prove the dev-only split and pin the mounted K-04 feature cache (120/120).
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
    manifest_sha = hashlib.sha256(open(MANIFEST, "rb").read()).hexdigest()
    assert manifest_sha == "0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920"
    shutil.copy2(EMAP, OUT)
    RESULTS["inputs"] = {"k04_version": 1, "k04_manifest_sha256": manifest_sha,
                         "n_ok": coverage["summary"]["n_ok"],
                         "split_sha256": hashlib.sha256(open(SPLIT, "rb").read()).hexdigest()}
    print(RESULTS["inputs"])
    """),
    code("""
    # 4. Run only the two registered P1-cls repeat-0 pilot arms, one arm on each T4.
    os.makedirs(RUN, exist_ok=True)
    RCV = f"{CODE}/experiments/run_context_cv.py"
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    COMMON = ["--pins-dir", PINS, "--split", SPLIT, "--run-dir", RUN, "--extraction-map", EMAP]
    LR_GRID = (1.0e-4, 5.0e-4)
    BUDGET_H = 10.5

    def launch(gpu, lr):
        jobs = f"/tmp/wsi-jobs-{gpu}"
        os.makedirs(jobs, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs, "WSI_REPO_ROOT": CODE}
        cmd = [sys.executable, RCV, "train", *COMMON, "--variant", "P1-cls", "--lr", str(lr),
               "--processed-dir", FEAT, "--units", "pilot", "--device", "cuda",
               "--protocol", PROTOCOL, "--cache-manifest", MANIFEST, "--budget-h", str(BUDGET_H)]
        log = open(f"{OUT}/train_lr{lr:.0e}_gpu{gpu}.log", "w")
        return subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env, stdout=log, stderr=subprocess.STDOUT)

    start = time.time()
    jobs = [launch(0, LR_GRID[0]), launch(1, LR_GRID[1])]
    codes = [job.wait() for job in jobs]
    for path in sorted(glob.glob(f"{OUT}/train_*.log")):
        print(os.path.basename(path), open(path, encoding="utf-8", errors="replace").read()[-2500:])
    assert codes == [0, 0], f"pilot training failed: {codes}"
    RESULTS["pilot_elapsed_seconds"] = round(time.time() - start, 1)
    """),
    code("""
    # 5. Apply the signed selector rule, create the immutable binding, and scan exported files for identifiers.
    def runner(*args):
        cmd = [sys.executable, RCV, *args, *COMMON]
        if args[0] in ("pilot", "bind"):
            cmd += ["--protocol", PROTOCOL, "--cache-manifest", MANIFEST]
        result = subprocess.run(cmd, cwd=f"{CODE}/src/ai", capture_output=True, text=True,
                                env={**os.environ, "WSI_REPO_ROOT": CODE})
        print(result.stdout[-1800:], result.stderr[-1200:])
        assert result.returncode == 0, f"{args[0]} failed: {result.returncode}"
        return json.loads(result.stdout)

    RESULTS["pilot"] = runner("pilot", "--variant", "P1-cls")
    binding_path = f"{OUT}/phase19_run_binding.json"
    binding_result = runner("bind", "--out", binding_path)
    RESULTS["binding"] = binding_result
    RESULTS["elapsed_hours"] = round((time.time() - T0) / 3600, 3)
    json.dump(RESULTS, open(f"{OUT}/p1cls_pilot_results.json", "w"), indent=1, sort_keys=True)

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
                text = open(path, errors="ignore").read()
            except OSError:
                continue
            found = {x.lower() for x in set(privacy.TCGA_BARCODE.findall(text)) | set(privacy.GDC_UUID.findall(text))}
            if found & real_ids:
                hits.append(os.path.relpath(path, KWORK))
    print({"identifier_scan_files_with_real_ids": hits})
    assert not hits, "real identifiers found in Kaggle outputs"
    print(json.dumps({"selected_learning_rate": RESULTS["binding"]["selected_learning_rate"],
                      "binding_sha256": RESULTS["binding"]["binding_sha256"],
                      "elapsed_hours": RESULTS["elapsed_hours"]}, indent=1))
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
    cell["id"] = f"p1cls-pilot-{index}"
(HERE / "phase19_p1cls_pilot.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
