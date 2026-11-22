"""Generate the signed (ADR-75) Phase 20B M1 full-CV Kaggle notebook.

Built from TV3's signed baseline notebook (``phase19_baselines_cv/make_notebook.py``): the same bundle, image, split,
cache and binding checks, the same runner and analysis. Only the model differs (M1, the Mamba mixer on the shared
``context_mil`` base), plus the two Mamba-only steps: install the saved sm_75 ``mamba-ssm`` wheels and run the
CUDA-vs-reference kernel parity test before any labelled unit.
"""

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
    # 20B: full M1 CV under the signed 19-S3 protocol (ADR-75)

    Runs all 15 registered folds of M1 (Phikon-v2 features, shared `context_mil` base, Hilbert-ordered bidirectional
    Mamba mixer) on the pinned 120-slide development cohort, at the shared learning rate frozen by TV3's P1-cls selector
    pilot (`experiments/configs/phase19_run_binding.json`, 1e-4). No model-specific pilot. The 15 folds are split
    across T4 x2 (`--shard 0/2`, `1/2`). No held-out slide is mounted.

    This replaces, for the confirmatory comparison, the 2026-11-20 M1 run (lr 5e-4, chosen on M1 before 19-S3 was
    signed), which stays a descriptive protocol-deviation result (ADR-75, Honesty).

    Attach the private datasets `honolulu0630/wsi-code-20b` (bundle of `phase20b-mamba`), `honolulu0630/wsi-cohort-meta`,
    `honolulu0630/wsi-feat-phikon2-dev` version 1 and `honolulu0630/wsi-wheels-t4`. T4 x2, Internet on, original
    environment pinned (the image is asserted in cell 2). Owner: HungPham-VNU.
    """),
    code("""
    # 1. Select and verify the exact immutable code bundle (phase20b-mamba, containing the committed LR binding).
    import glob, hashlib, json, os, shutil, subprocess, sys, time

    EXPECTED_SHA = None              # set to the bundle's short commit before pushing (fails fast on a stale version)
    BINDING_COMMIT = "2598d9db"      # TV3's commit that froze the shared learning rate; must be an ancestor
    KIN, KWORK = "/kaggle/input", "/kaggle/working"
    OUT, RUN = f"{KWORK}/phase20b-m1-cv", f"{KWORK}/runs"
    CODE, W = "/tmp/wsi-code", "/tmp/wsi"
    T0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    bundles = sorted(glob.glob(f"{KIN}/**/wsi-code-*.bundle", recursive=True))
    assert len(bundles) == 1, f"expected exactly one code bundle; found {len(bundles)}"
    if os.path.isdir(CODE):
        shutil.rmtree(CODE)
    subprocess.run(["git", "clone", "-q", "--branch", "phase20b-mamba", bundles[0], CODE], check=True)
    SHA = subprocess.check_output(["git", "-C", CODE, "rev-parse", "HEAD"], text=True).strip()
    if EXPECTED_SHA:
        assert SHA.startswith(EXPECTED_SHA), f"bundle is {SHA[:12]}, expected {EXPECTED_SHA}"
    subprocess.run(["git", "-C", CODE, "merge-base", "--is-ancestor", BINDING_COMMIT, SHA], check=True)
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
    assert torch.cuda.device_count() == 2, f"expected T4 x2, got {torch.cuda.device_count()} GPU(s)"
    assert all("T4" in torch.cuda.get_device_name(i) for i in range(2))
    ENV = {"image": IMAGE, "torch": torch.__version__, "cuda": torch.version.cuda,
           "gpu_names": [torch.cuda.get_device_name(i) for i in range(2)]}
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
    # -o addopts= drops the repo's "-q" (src/ai/pyproject.toml), which cancels -v; a skip (no kernel) prints SKIPPED
    k = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-v", "-rs", "-p", "no:cacheprovider",
                        "tests/test_mamba_mixer.py::test_kernel_matches_reference_when_available"],
                       cwd=f"{CODE}/src/ai", capture_output=True, text=True, env=env_pt)
    assert "PASSED" in k.stdout, "the kernel-vs-reference parity test did not pass: " + k.stdout[-800:]
    t = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider",
                        "tests/test_runner_context_mil.py", "tests/test_context_mil_contract.py", "tests/test_mamba_mixer.py"],
                       cwd=f"{CODE}/src/ai", capture_output=True, text=True, env=env_pt)
    print(t.stdout[-1200:]); assert t.returncode == 0, "shared-runner / contract / Mamba tests failed"
    KERNEL = {"wheels_sha256": WHEELS, "kernel_parity": "passed", "tests": t.stdout.strip().splitlines()[-1]}
    print(KERNEL)
    """),
    code("""
    # 4. Re-prove the development-only split and pin the K-04 feature cache (120/120).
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
    print({"k04_version": 1, "manifest_sha256": MANIFEST_SHA, "split_sha256": SPLIT_SHA,
           "coverage": coverage["summary"]["n_ok"]})
    """),
    code("""
    # 5. Train M1 at the bound rate: the 15 folds split across the two T4s (shards 0/2 and 1/2), CUDA scan.
    os.makedirs(RUN, exist_ok=True)
    RCV = f"{CODE}/experiments/run_context_cv.py"
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    COMMON = ["--pins-dir", PINS, "--split", SPLIT, "--run-dir", RUN, "--extraction-map", EMAP]
    TRAIN_ARGS = [*COMMON, "--protocol", PROTOCOL, "--cache-manifest", MANIFEST]
    binding = json.load(open(BINDING, encoding="utf-8"))
    LR = float(binding["selected_learning_rate"])
    assert LR == 1.0e-4
    VARIANT, BUDGET_H = "M1", 1.5

    def launch(gpu):
        jobs = f"/tmp/wsi-jobs-cv-{gpu}"
        os.makedirs(jobs, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs, "WSI_REPO_ROOT": CODE}
        cmd = [sys.executable, RCV, "train", *TRAIN_ARGS, "--variant", VARIANT, "--lr", str(LR),
               "--binding", BINDING, "--processed-dir", FEAT, "--units", "all", "--shard", f"{gpu}/2",
               "--device", "cuda", "--scan-backend", "kernel", "--budget-h", str(BUDGET_H)]
        log = open(f"{OUT}/train_{VARIANT}_gpu{gpu}.log", "w")
        return subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env, stdout=log, stderr=subprocess.STDOUT)

    started = time.time()
    jobs = [(gpu, launch(gpu)) for gpu in (0, 1)]
    exit_codes = {gpu: job.wait() for gpu, job in jobs}
    for gpu in (0, 1):
        print(f"gpu{gpu}", open(f"{OUT}/train_{VARIANT}_gpu{gpu}.log", encoding="utf-8", errors="replace").read()[-3000:])
    assert all(code == 0 for code in exit_codes.values()), f"CV training failed: {exit_codes}"
    """),
    code("""
    # 6. Analyze the complete M1 CV and save a compact run manifest plus privacy scan.
    cmd = [sys.executable, RCV, "analyze", *COMMON, "--variant", VARIANT, "--lr", str(LR)]
    result = subprocess.run(cmd, cwd=f"{CODE}/src/ai", capture_output=True, text=True,
                            env={**os.environ, "WSI_REPO_ROOT": CODE})
    print(result.stdout[-2500:], result.stderr[-1500:])
    assert result.returncode == 0, f"analyze {VARIANT} failed: {result.returncode}"
    summary = json.load(open(f"{RUN}/{VARIANT}/lr1e-4/summary.json", encoding="utf-8"))
    assert summary["n_units_completed"] == summary["n_units_expected"] == 15

    from wsi_ai import privacy
    import csv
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
    assert not hits, f"real identifiers found in Kaggle outputs: {hits}"
    manifest = {"schema": "phase20b-m1-cv-run/1", "code_sha": SHA, "bundle_sha256": BUNDLE_SHA,
                "binding_sha256": hashlib.sha256(open(BINDING, "rb").read()).hexdigest(),
                "selected_learning_rate": LR, "protocol_sha256": binding["protocol_sha256"],
                "split_sha256": SPLIT_SHA, "cache_manifest_sha256": MANIFEST_SHA, "environment": ENV,
                "kernel": KERNEL, "elapsed_seconds": round(time.time() - T0, 1),
                "training_wall_seconds": round(time.time() - started, 1),
                "variant": VARIANT, "n_units_completed": summary["n_units_completed"],
                "n_units_expected": summary["n_units_expected"],
                "roc_auc": summary.get("metrics", {}).get("roc_auc", {})}
    json.dump(manifest, open(f"{OUT}/run_manifest.json", "w"), indent=1, sort_keys=True)
    print(json.dumps(manifest, indent=1, sort_keys=True))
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
    cell["id"] = f"phase20b-m1-cv-{index}"
(HERE / "phase20b_m1_cv.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
