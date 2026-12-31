"""Generate signed T1 CV from the Phase 19 baseline preflight notebook."""

from __future__ import annotations

import copy
import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "phase19_baselines_cv" / "phase19_baselines_cv.ipynb"


def code(source: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": textwrap.dedent(source).strip().splitlines(True)}


base = json.loads(SOURCE.read_text(encoding="utf-8"))
cells = copy.deepcopy(base["cells"][:4])
cells[0]["source"] = [
    "# 20A-03: signed T1 full CV\n", "\n",
    "Runs T1 (real-grid TransMIL mixer) on all 15 development folds under frozen 19-S3,\n",
    "using the shared P1-cls-selected LR `1e-4`. This supersedes the earlier descriptive\n",
    "T1 run with model-specific LR `5e-4`. No held-out row is mounted.\n",
    "Attach private code, cohort metadata, and K-04 Phikon-v2 cache datasets. Select T4 x2,\n",
    "enable Internet, and keep the original pinned Kaggle image.\n",
]
first = "".join(cells[1]["source"])
first = first.replace('REQUIRED_COMMIT = "2598d9db"', 'REQUIRED_COMMIT = "497ef5e9"')
first = first.replace('phase19-baselines-cv', 'phase20a-signed-t1-cv')
first = first.replace('"phase19-shared"', '"phase20a-transmil"')
cells[1]["source"] = first.splitlines(True)
cells.extend([
    code("""
    # 4. Train the 15 frozen T1 units in two disjoint shards, one per T4.
    os.makedirs(RUN, exist_ok=True)
    RCV = f"{CODE}/experiments/run_context_cv.py"
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    BINDING = f"{CODE}/experiments/configs/phase19_run_binding.json"
    bound = json.load(open(BINDING, encoding="utf-8"))
    LR = float(bound["selected_learning_rate"])
    assert LR == 1e-4
    COMMON = ["--pins-dir", PINS, "--split", SPLIT, "--run-dir", RUN, "--extraction-map", EMAP]
    CONFIG_PATH = f"{RUN}/T1/lr1e-4/run_config.json"

    def launch(gpu, shard):
        jobs_dir = f"/tmp/wsi-t1-jobs-{gpu}"
        os.makedirs(jobs_dir, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs_dir, "WSI_REPO_ROOT": CODE}
        cmd = [sys.executable, RCV, "train", *COMMON, "--variant", "T1", "--lr", str(LR),
               "--binding", BINDING, "--processed-dir", FEAT, "--protocol", PROTOCOL,
               "--cache-manifest", MANIFEST, "--units", "all", "--shard", shard,
               "--device", "cuda", "--budget-h", "1.5"]
        log = open(f"{OUT}/train_shard_{gpu}.log", "w")
        return subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env, stdout=log, stderr=subprocess.STDOUT)

    started = time.time()
    first_job = launch(0, "0/2")
    while not os.path.isfile(CONFIG_PATH):
        assert first_job.poll() is None, "T1 shard 0 stopped before writing run_config.json"
        time.sleep(1)
    json.load(open(CONFIG_PATH, encoding="utf-8"))
    second_job = launch(1, "1/2")
    exits = [first_job.wait(), second_job.wait()]
    for gpu in (0, 1):
        print(f"shard {gpu}", open(f"{OUT}/train_shard_{gpu}.log", encoding="utf-8", errors="replace").read()[-3500:])
    assert exits == [0, 0], f"T1 shard training failed: {exits}"
    TRAIN_SECONDS = round(time.time() - started, 1)
    """),
    code("""
    # 5. Require 15/15 units, analyze with the shared CV evaluator, and scan outputs.
    result = subprocess.run([sys.executable, RCV, "analyze", *COMMON, "--variant", "T1", "--lr", str(LR)],
                            cwd=f"{CODE}/src/ai", capture_output=True, text=True,
                            env={**os.environ, "WSI_REPO_ROOT": CODE})
    print(result.stdout[-2200:], result.stderr[-1200:])
    assert result.returncode == 0, "T1 analysis failed"
    summary = json.load(open(f"{RUN}/T1/lr1e-4/summary.json", encoding="utf-8"))
    assert summary["n_units_completed"] == summary["n_units_expected"] == 15
    assert summary["test_access_count"] == 0
    run_config = json.load(open(CONFIG_PATH, encoding="utf-8"))
    assert run_config["protocol_status"] == "signed"
    assert run_config["run_binding_sha256"] == hashlib.sha256(open(BINDING, "rb").read()).hexdigest()
    assert run_config["cache_manifest_sha256"] == MANIFEST_SHA
    assert run_config["split_sha256"] == SPLIT_SHA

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
    assert not hits, f"real identifiers in exported files: {hits}"
    manifest = {"schema": "phase20a-signed-t1-cv/1", "code_sha": SHA,
                "bundle_sha256": BUNDLE_SHA, "protocol_sha256": run_config["protocol_sha256"],
                "binding_sha256": run_config["run_binding_sha256"], "split_sha256": SPLIT_SHA,
                "cache_manifest_sha256": MANIFEST_SHA, "environment": ENV,
                "learning_rate": LR, "n_units": 15, "test_access_count": 0,
                "training_wall_seconds": TRAIN_SECONDS, "elapsed_seconds": round(time.time()-T0, 1),
                "roc_auc": summary["metrics"]["roc_auc"]}
    json.dump(manifest, open(f"{OUT}/run_manifest.json", "w"), indent=1, sort_keys=True)
    print({"units": 15, "mean_roc_auc": manifest["roc_auc"]["mean"],
           "corrected_ci95": manifest["roc_auc"]["ci95"]})
    """),
])
for index, cell in enumerate(cells, 1):
    cell["id"] = f"signed-t1-cv-{index}"
notebook = {"cells": cells, "metadata": base["metadata"], "nbformat": 4, "nbformat_minor": 5}
(HERE / "phase20a_signed_t1_cv.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
