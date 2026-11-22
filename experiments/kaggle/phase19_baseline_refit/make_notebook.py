"""Generate the Phase 19 P1/P1-cls refit notebook from the signed pilot preflight."""

from __future__ import annotations

import copy
import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "phase19_p1cls_pilot" / "phase19_p1cls_pilot.ipynb"


def code(source: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": textwrap.dedent(source).strip().splitlines(True)}


pilot = json.loads(PILOT.read_text(encoding="utf-8"))
cells = copy.deepcopy(pilot["cells"][:4])
cells[0]["source"] = [
    "# 19-05: refit and calibrate P1/P1-cls\n",
    "\n",
    "The frozen 19-S3 protocol and shared LR binding are required. Temperature is fitted only on the\n",
    "completed 5×3 development OOF logits, then transferred to the final-epoch refit checkpoint.\n",
    "The Phase 7/9 canonical lower-median E and chance-level guard are used; no held-out data is mounted.\n",
    "Attach `dinhtri950/wsi-code-phase19-refit`, `honolulu0630/wsi-cohort-meta`,\n",
    "`honolulu0630/wsi-feat-phikon2-dev` version 1, and the saved output of\n",
    "`dinhtri950/wsi-phase19-baselines-cv`. Select T4 x2 and the original pinned image.\n",
]
first = "".join(cells[1]["source"])
first = first.replace('REQUIRED_COMMIT = "118fd07e"', 'REQUIRED_COMMIT = "3e7eaa5e"')
first = first.replace('phase19-p1cls-pilot', 'phase19-baseline-refit')
cells[1]["source"] = first.splitlines(True)

cells.extend([
    code("""
    # 4. Locate the completed baseline CV output; reject partial or foreign artefacts.
    CV_SUMMARIES = sorted(glob.glob(f"{KIN}/**/runs/P1/lr1e-4/summary.json", recursive=True))
    assert len(CV_SUMMARIES) == 1, f"expected one P1 CV output; found {len(CV_SUMMARIES)}"
    CV_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(CV_SUMMARIES[0])))
    CV_MANIFESTS = sorted(glob.glob(f"{KIN}/**/phase19-baselines-cv/run_manifest.json", recursive=True))
    assert len(CV_MANIFESTS) == 1
    prior = json.load(open(CV_MANIFESTS[0], encoding="utf-8"))
    assert prior["schema"] == "phase19-baseline-cv-run/1"
    assert prior["code_sha"] == "2598d9dbd0516bb93dcff88252a83aed1ddb5011"
    assert prior["binding_sha256"] == "373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996"
    assert prior["split_sha256"] == RESULTS["inputs"]["split_sha256"]
    assert prior["cache_manifest_sha256"] == RESULTS["inputs"]["k04_manifest_sha256"]
    for name in ("P1", "P1-cls"):
        assert prior["variants"][name]["n_units_completed"] == prior["variants"][name]["n_units_expected"] == 15
    print({"cv_code_sha": prior["code_sha"], "cv_units": {n: prior["variants"][n]["n_units_completed"] for n in ("P1", "P1-cls")}})
    """),
    code("""
    # 5. Refit P1 and P1-cls concurrently, one on each Tesla T4.
    REFIT = f"{CODE}/experiments/refit_context_baselines.py"
    PROTOCOL = f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml"
    BINDING = f"{CODE}/experiments/configs/phase19_run_binding.json"
    started = time.time()

    def launch(variant, gpu):
        jobs_dir = f"/tmp/wsi-refit-jobs-{gpu}"
        os.makedirs(jobs_dir, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "WSI_JOBS_DIR": jobs_dir, "WSI_REPO_ROOT": CODE}
        cmd = [sys.executable, REFIT, "--variant", variant, "--pins-dir", PINS, "--split", SPLIT,
               "--extraction-map", EMAP, "--processed-dir", FEAT, "--cache-manifest", MANIFEST,
               "--protocol", PROTOCOL, "--binding", BINDING,
               "--cv-dir", f"{CV_ROOT}/{variant}/lr1e-4", "--out-dir", f"{OUT}/{variant}", "--device", "cuda"]
        log = open(f"{OUT}/refit_{variant}.log", "w")
        return subprocess.Popen(cmd, cwd=f"{CODE}/src/ai", env=env, stdout=log, stderr=subprocess.STDOUT)

    jobs = [("P1", launch("P1", 0)), ("P1-cls", launch("P1-cls", 1))]
    exits = {name: job.wait() for name, job in jobs}
    for name in ("P1", "P1-cls"):
        print(name, open(f"{OUT}/refit_{name}.log", encoding="utf-8", errors="replace").read()[-3000:])
    assert all(value == 0 for value in exits.values()), f"refit failed or guard refused: {exits}"
    RESULTS["refit_seconds"] = round(time.time() - started, 1)
    """),
    code("""
    # 6. Save a compact provenance record and scan exported files for real identifiers.
    for name in ("P1", "P1-cls"):
        result = json.load(open(f"{OUT}/{name}/refit_result.json", encoding="utf-8"))
        assert result["status"] == "completed" and result["guard"]["passed"]
        RESULTS.setdefault("refits", {})[name] = result
    RESULTS["elapsed_hours"] = round((time.time() - T0) / 3600, 3)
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
    print({name: {"E": RESULTS["refits"][name]["epochs"], "T": RESULTS["refits"][name]["temperature"]}
           for name in ("P1", "P1-cls")})
    """),
])

for index, cell in enumerate(cells, 1):
    cell["id"] = f"phase19-refit-{index}"
notebook = {"cells": cells, "metadata": pilot["metadata"], "nbformat": 4, "nbformat_minor": 5}
(HERE / "phase19_baseline_refit.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
