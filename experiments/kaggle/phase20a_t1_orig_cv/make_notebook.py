"""Generate supplementary T1-orig CV from the signed T1 workflow."""

from __future__ import annotations

import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "phase20a_signed_t1_cv" / "phase20a_signed_t1_cv.ipynb"
base = json.loads(SOURCE.read_text(encoding="utf-8"))
cells = copy.deepcopy(base["cells"])
cells[0]["source"] = [
    "# 20A-03: supplementary T1-orig CV\n", "\n",
    "Square-grid TransMIL with CLS token, using the shared ContextMIL head.\n",
    "This is descriptive and outside the four primary Holm comparisons in ADR-75.\n",
    "The same 15 development folds, Phikon-v2 cache and LR `1e-4` are used.\n",
]
first = "".join(cells[1]["source"])
first = first.replace('REQUIRED_COMMIT = "497ef5e9"', 'REQUIRED_COMMIT = "96bf771d"')
first = first.replace('phase20a-signed-t1-cv', 'phase20a-t1-orig-cv')
cells[1]["source"] = first.splitlines(True)

train = "".join(cells[4]["source"])
train = train.replace("T1", "T1-orig").replace("t1-jobs", "t1orig-jobs")
train = train.replace("    started = time.time()", "    started = time.time()")
cells[4]["source"] = train.splitlines(True)

analyze = "".join(cells[5]["source"])
analyze = analyze.replace("T1", "T1-orig")
analyze = analyze.replace("phase20a-signed-t1-cv/1", "phase20a-t1-orig-cv/1")
analyze = analyze.replace('assert run_config["protocol_status"] == "signed"',
                          'assert run_config["protocol_status"] == "signed"\n'
                          'assert run_config["comparison_scope"] == "supplementary_descriptive"')
analyze = analyze.replace('"roc_auc": summary["metrics"]["roc_auc"]',
                          '"roc_auc": summary["metrics"]["roc_auc"],\n'
                          '                "comparison_scope": "supplementary_descriptive"')
cells[5]["source"] = analyze.splitlines(True)

for index, cell in enumerate(cells, 1):
    cell["id"] = f"t1-orig-cv-{index}"
notebook = {"cells": cells, "metadata": base["metadata"], "nbformat": 4, "nbformat_minor": 5}
(HERE / "phase20a_t1_orig_cv.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
metadata = {"id": "dinhtri950/wsi-phase20a-t1-orig-cv",
            "title": "wsi-phase20a-t1-orig-cv", "code_file": "phase20a_t1_orig_cv.ipynb",
            "language": "python", "kernel_type": "notebook", "is_private": "true",
            "enable_gpu": "true", "enable_internet": "true", "machine_shape": "NvidiaTeslaT4",
            "dataset_sources": ["dinhtri950/wsi-code-t1-contract", "honolulu0630/wsi-cohort-meta",
                                "honolulu0630/wsi-feat-phikon2-dev"],
            "competition_sources": [], "kernel_sources": [], "model_sources": [],
            "docker_image_pinning_type": "original"}
(HERE / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
