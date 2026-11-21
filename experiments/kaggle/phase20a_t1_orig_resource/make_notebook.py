"""Build a two-fold, resource-only T1-orig Kaggle probe."""

from __future__ import annotations

import copy
import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "phase20a_signed_t1_cv" / "phase20a_signed_t1_cv.ipynb"


def code(source: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": textwrap.dedent(source).strip().splitlines(True)}


base = json.loads(SOURCE.read_text(encoding="utf-8"))
cells = copy.deepcopy(base["cells"][:4])
cells[0]["source"] = [
    "# 20A-02: T1-orig resource probe\n", "\n",
    "Two frozen development folds on two T4s. Publishes only time, VRAM and pins;\n",
    "no AUC or checkpoint. T1-orig is supplementary and descriptive per ADR-75.\n",
]
first = "".join(cells[1]["source"])
first = first.replace('REQUIRED_COMMIT = "497ef5e9"', 'REQUIRED_COMMIT = "96bf771d"')
first = first.replace('phase20a-signed-t1-cv', 'phase20a-t1-orig-resource')
cells[1]["source"] = first.splitlines(True)
inputs = "".join(cells[3]["source"])
inputs = inputs.replace('shutil.copy2(f"{PINS}/dev_subset_proof.json", OUT)',
                        '# Proof remains under /tmp; only resource counts are published.')
inputs = inputs.replace('shutil.copy2(EMAP, OUT)',
                        '# Extraction map remains under /tmp.')
cells[3]["source"] = inputs.splitlines(True)
cells += [
    code("""
    # 4. Synthetic contract check before any labelled resource work.
    check = subprocess.run([sys.executable, "-m", "pytest", "-q",
                            "tests/test_transmil_orig_mixer.py", "tests/test_context_mil_contract.py"],
                           cwd=f"{CODE}/src/ai", capture_output=True, text=True)
    print(check.stdout[-1800:], check.stderr[-1000:])
    assert check.returncode == 0, "T1-orig synthetic contract failed"
    """),
    code("""
    # 5. Measure two real dev folds. AUC and checkpoints remain under /tmp.
    assert torch.cuda.device_count() == 2
    RUN = "/tmp/t1orig-resource/runs"
    os.makedirs(RUN, exist_ok=True)
    RCV = f"{CODE}/experiments/run_context_cv.py"
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    BINDING = f"{CODE}/experiments/configs/phase19_run_binding.json"
    COMMON = ["--pins-dir", PINS, "--split", SPLIT, "--run-dir", RUN,
              "--extraction-map", EMAP]
    CONFIG_PATH = f"{RUN}/T1-orig/lr1e-4/run_config.json"

    def launch(unit, gpu):
        jobs = f"/tmp/t1orig-resource/jobs{gpu}"
        os.makedirs(jobs, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs,
               "WSI_REPO_ROOT": CODE}
        cmd = [sys.executable, RCV, "train", *COMMON, "--variant", "T1-orig", "--lr", "1e-4",
               "--processed-dir", FEAT, "--units", unit, "--device", "cuda", "--budget-h", "1",
               "--protocol", PROTOCOL, "--cache-manifest", MANIFEST,
               "--binding", BINDING]
        log = open(f"/tmp/t1orig-resource/{unit}.log", "w")
        return subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env,
                                stdout=log, stderr=subprocess.STDOUT), log

    started = time.time()
    first_job, first_log = launch("r0f0", 0)
    while not os.path.isfile(CONFIG_PATH):
        assert first_job.poll() is None, open("/tmp/t1orig-resource/r0f0.log").read()[-1200:]
        time.sleep(1)
    json.load(open(CONFIG_PATH, encoding="utf-8"))
    second_job, second_log = launch("r0f1", 1)
    exits = [first_job.wait(), second_job.wait()]
    first_log.close(); second_log.close()
    if exits != [0, 0]:
        raise RuntimeError({unit: open(f"/tmp/t1orig-resource/{unit}.log").read()[-1500:]
                            for unit in ("r0f0", "r0f1")})
    MEASURE_SECONDS = round(time.time() - started, 1)
    """),
    code("""
    # 6. Save only resource measures, identifiers and fold scores stay in /tmp.
    resources = [json.load(open(f"{RUN}/T1-orig/lr1e-4/{unit}/resource.json"))
                 for unit in ("r0f0", "r0f1")]
    assert all(x["peak_reserved_mib"] > 0 and x["unit_seconds"] > 0 for x in resources)
    assert all(x["max_instances_train"] == 8192 and x["gpu_name"] == "Tesla T4" for x in resources)
    run_config = json.load(open(CONFIG_PATH, encoding="utf-8"))
    assert run_config["comparison_scope"] == "supplementary_descriptive"
    assert run_config["protocol_status"] == "signed"
    result = {"schema": "phase20a-t1-orig-resource/1", "code_sha": SHA,
              "bundle_sha256": BUNDLE_SHA, "protocol_sha256": run_config["protocol_sha256"],
              "binding_sha256": run_config["run_binding_sha256"],
              "split_sha256": SPLIT_SHA, "cache_manifest_sha256": MANIFEST_SHA,
              "environment": ENV, "resource_wall_seconds": MEASURE_SECONDS,
              "resources": resources, "test_access_count": 0,
              "comparison_scope": "supplementary_descriptive"}
    import csv
    from wsi_ai import privacy
    output = f"{OUT}/resource.json"
    json.dump(result, open(output, "w"), indent=1, sort_keys=True)
    content = open(output).read()
    assert not privacy.TCGA_BARCODE.search(content) and not privacy.GDC_UUID.search(content)
    print({"peak_reserved_mib": [r["peak_reserved_mib"] for r in resources],
           "unit_seconds": [r["unit_seconds"] for r in resources]})
    """),
]
for index, cell in enumerate(cells, 1):
    cell["id"] = f"t1-orig-resource-{index}"
notebook = {"cells": cells, "metadata": base["metadata"], "nbformat": 4, "nbformat_minor": 5}
(HERE / "phase20a_t1_orig_resource.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
metadata = {"id": "dinhtri950/wsi-phase20a-t1-orig-resource",
            "title": "wsi-phase20a-t1-orig-resource", "code_file": "phase20a_t1_orig_resource.ipynb",
            "language": "python", "kernel_type": "notebook", "is_private": "true",
            "enable_gpu": "true", "enable_internet": "true", "machine_shape": "NvidiaTeslaT4",
            "dataset_sources": ["dinhtri950/wsi-code-t1-orig", "honolulu0630/wsi-cohort-meta",
                                "honolulu0630/wsi-feat-phikon2-dev"],
            "competition_sources": [], "kernel_sources": [], "model_sources": [],
            "docker_image_pinning_type": "original"}
(HERE / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
