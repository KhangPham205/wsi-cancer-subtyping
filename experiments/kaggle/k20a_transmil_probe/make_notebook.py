"""Build the two-fold T1 resource notebook from the shared T1 CV input cells."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CV_NOTEBOOK = HERE.parent / "k20a_transmil_cv" / "k20a_transmil_cv.ipynb"


def cell(kind: str, source: str, number: int) -> dict:
    result = {"cell_type": kind, "id": f"k20a-probe-{number:02d}", "metadata": {},
              "source": source.splitlines(keepends=True)}
    if kind == "code":
        result.update({"execution_count": None, "outputs": []})
    return result


def build() -> None:
    base = json.loads(CV_NOTEBOOK.read_text(encoding="utf-8"))
    source = ["".join(c["source"]) for c in base["cells"]]

    setup = source[1]
    setup = setup.replace('f"{KWORK}/k20a"', 'f"{KWORK}/t1-real-fold-probe"')
    setup = setup.replace('"k20a-transmil-cv/1", "task": "20A-03"',
                          '"k20a-real-fold-resource/1", "task": "20A-02"')
    setup += '\nassert "context-cv-resource/1.0" in open(f"{CODE}/experiments/run_context_cv.py", encoding="utf-8").read(), "bundle lacks the resource recorder"\n'
    setup += 'RESULTS.update({"synthetic": False, "dev_only": True, "protocol_status": "unsigned_deviation", "performance_result_released": False})\n'

    inputs = source[4]
    inputs = inputs.replace('shutil.copy2(f"{PINS}/dev_subset_proof.json", OUT)',
                            '# Proof stays in /tmp; only resource numbers are published.')
    inputs = inputs.replace('shutil.copy2(EMAP, OUT)', '')
    inputs += '\nRESULTS["inputs"]["split_sha256"] = hashlib.sha256(open(SPLIT, "rb").read()).hexdigest()\n'

    run = """# 4. Two real development folds solely for resource measurement (fixed lr, no selection).
assert torch.cuda.device_count() == 2, "This preflight needs two T4 GPUs"
RUN = "/tmp/t1-real-fold-probe/runs"; os.makedirs(RUN, exist_ok=True)
RCV = f"{CODE}/experiments/run_context_cv.py"
COMMON = ["--pins-dir", PINS, "--split", SPLIT, "--run-dir", RUN, "--extraction-map", EMAP]
FOLDS = (("r0f0", 0), ("r0f1", 1))
processes = []
for unit, gpu in FOLDS:
    jobs = f"/tmp/t1-real-fold-probe/jobs{gpu}"; os.makedirs(jobs, exist_ok=True)
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs, "WSI_REPO_ROOT": CODE}
    cmd = [sys.executable, RCV, "train", *COMMON, "--variant", "T1", "--lr", "1e-4",
           "--processed-dir", FEAT, "--units", unit, "--device", "cuda",
           "--protocol", f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml",
           "--cache-manifest", MANIFEST[0], "--allow-unsigned-deviation"]
    log_path = f"/tmp/t1-real-fold-probe/{unit}.log"
    log = open(log_path, "w", encoding="utf-8")
    processes.append((unit, subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env,
                                             stdout=log, stderr=subprocess.STDOUT), log, log_path))
failures = []
for unit, proc, log, log_path in processes:
    rc = proc.wait(); log.close()
    if rc:
        tail = open(log_path, encoding="utf-8", errors="replace").read()[-1000:]
        failures.append(f"resource fold {unit} failed with exit {rc}: {tail}")
assert not failures, " | ".join(failures)
print("resource folds completed:", [unit for unit, *_ in processes])
"""

    collect = """# 5. Publish only counts, hashes, time and VRAM. Fold predictions/checkpoints stay in /tmp.
resources = []
for unit, _ in FOLDS:
    p = f"{RUN}/T1/lr1e-4/{unit}/resource.json"
    assert os.path.isfile(p), f"missing resource record for {unit}"
    record = json.load(open(p, encoding="utf-8"))
    assert record["schema"] == "context-cv-resource/1.0"
    assert record["max_instances_train"] == 8192
    assert record["gpu_name"] == "Tesla T4"
    assert record["peak_reserved_mib"] > 0 and record["unit_seconds"] > 0
    resources.append(record)
RESULTS["resources"] = resources
RESULTS["environment"] = {"kaggle_image": os.environ.get("KAGGLE_DOCKER_IMAGE"),
                          "torch": torch.__version__, "cuda": torch.version.cuda,
                          "gpu_names": [torch.cuda.get_device_name(i) for i in range(2)]}
worst_s = max(x["unit_seconds"] for x in resources)
RESULTS["quota_scenario"] = {"assumption": "20 T1 fold runs: 10 pilot + 10 remaining CV; 1.5x the slower measured unit for planning only",
                              "t1_gpu_hours": round(20 * worst_s * 1.5 / 3600, 2),
                              "t1_two_t4_wall_hours": round(10 * worst_s * 1.5 / 3600, 2)}
RESULTS["notes"] = "Resource-only preflight on two dev folds; no AUC or model comparison is published. 19-S3 remains unsigned."
out = f"{OUT}/t1_real_fold_resource.json"
with open(out, "w", encoding="utf-8") as f: json.dump(RESULTS, f, indent=2, sort_keys=True)
from wsi_ai import privacy
txt = open(out, encoding="utf-8").read()
assert not privacy.TCGA_BARCODE.search(txt) and not privacy.GDC_UUID.search(txt), "identifier in resource record"
assert sorted(os.listdir(OUT)) == ["t1_real_fold_resource.json"], "unexpected saved output"
print(json.dumps({"resource_output": out, "resources": resources,
                  "quota_scenario": RESULTS["quota_scenario"]}, indent=2))
"""

    notebook = {"cells": [
        cell("markdown", "# K-20A T1 real-fold resource preflight\n\nRun two frozen development folds on separate T4 GPUs at a fixed resource-only learning rate. Save only time, VRAM, code/cache/split hashes and a quota scenario. The pilot and CV notebook is a later task. TV3 authorized the dev-only unsigned 19-S3 deviation on 2026-11-20; no held-out data is mounted.\n", 0),
        cell("code", setup, 1), cell("code", source[2], 2), cell("code", inputs, 3),
        cell("code", run, 4), cell("code", collect, 5),
    ], "metadata": base["metadata"], "nbformat": 4, "nbformat_minor": 5}
    (HERE / "k20a_transmil_probe.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    metadata = {"id": "dinhtri950/wsi-k20a-transmil-probe", "title": "wsi-k20a-transmil-probe",
                "code_file": "k20a_transmil_probe.ipynb", "language": "python", "kernel_type": "notebook",
                "is_private": "true", "enable_gpu": "true", "enable_internet": "true",
                "machine_shape": "NvidiaTeslaT4",
                "dataset_sources": ["dinhtri950/wsi-code-t1-contract", "honolulu0630/wsi-cohort-meta",
                                    "honolulu0630/wsi-feat-phikon2-dev"],
                "competition_sources": [], "kernel_sources": [], "model_sources": [],
                "docker_image_pinning_type": "original"}
    (HERE / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build()
