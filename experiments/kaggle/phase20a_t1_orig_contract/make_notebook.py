"""Build a CPU-only synthetic contract check while GPU jobs are queued."""

from __future__ import annotations

import copy
import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "phase20a_t1_orig_resource" / "phase20a_t1_orig_resource.ipynb"
base = json.loads(SOURCE.read_text(encoding="utf-8"))
cells = copy.deepcopy(base["cells"][:2])
cells[0]["source"] = ["# T1-orig synthetic contract check\n", "\n",
                      "CPU only, synthetic bags; no labels, fold or performance result.\n"]
first = "".join(cells[1]["source"]).replace("phase20a-t1-orig-resource", "phase20a-t1-orig-contract")
cells[1]["source"] = first.splitlines(True)
body = textwrap.dedent("""
    install = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", f"{CODE}/src/ai[ml]"],
                             capture_output=True, text=True)
    assert install.returncode == 0, install.stderr[-1200:]
    check = subprocess.run([sys.executable, "-m", "pytest", "-q",
                            "tests/test_transmil_orig_mixer.py", "tests/test_context_mil_contract.py"],
                           cwd=f"{CODE}/src/ai", capture_output=True, text=True)
    print(check.stdout[-2000:], check.stderr[-1200:])
    assert check.returncode == 0, "synthetic contract failed"
    result = {"schema": "phase20a-t1-orig-contract/1", "synthetic": True,
              "code_sha": SHA, "bundle_sha256": BUNDLE_SHA, "status": "passed"}
    json.dump(result, open(f"{OUT}/contract.json", "w"), indent=1, sort_keys=True)
""").strip()
cells.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
              "source": body.splitlines(True)})
for index, cell in enumerate(cells, 1):
    cell["id"] = f"t1-orig-contract-{index}"
notebook = {"cells": cells, "metadata": base["metadata"], "nbformat": 4, "nbformat_minor": 5}
(HERE / "phase20a_t1_orig_contract.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
metadata = {"id": "dinhtri950/wsi-phase20a-t1-orig-contract",
            "title": "wsi-phase20a-t1-orig-contract", "code_file": "phase20a_t1_orig_contract.ipynb",
            "language": "python", "kernel_type": "notebook", "is_private": "true",
            "enable_gpu": "false", "enable_internet": "true",
            "dataset_sources": ["dinhtri950/wsi-code-t1-orig"],
            "competition_sources": [], "kernel_sources": [], "model_sources": []}
(HERE / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
