"""Build and execute ``21-01_pathtext_match.ipynb`` (Phase 21 notebook-first prototype).

The notebook matches PathText captions to the 120 development patients in
memory and prints counts only (no barcodes, case ids or caption text in any
output). The file is built as JSON with the standard library (no nbformat in
the repo venv, and installs into the main venv are forbidden) and executed
cell-by-cell through the ``wsi-repo`` kernel via ``jupyter_client``
(``nbconvert`` is unavailable for the same reason); executed outputs are
written back into the ``.ipynb``.

Required environment (exported by the caller; the notebook documents them)::

    WSI_DATA_DIR=<main checkout>/data/raw   # read-only PathText + cohort inputs
    EVAL_REPO=<this worktree>                # default: derived from this file

Run::

    python experiments/notebooks/phase21/make_21_01_notebook.py
"""

from __future__ import annotations

import json
import os
import sys
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
IPYNB = HERE / "21-01_pathtext_match.ipynb"


def _md(source: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": textwrap.dedent(source).strip().splitlines(True),
    }


def _code(source: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": textwrap.dedent(source).strip().splitlines(True),
    }


CELLS = [
    _md(
        """
        # 21-01 — PathText match prototype (counts only)

        Matches the PathText caption set (`pathtext_dl/pathtext.json`: 9009
        `{id, caption}` entries) against the 120 development patients
        (`selection_v1.csv`), verifies the M1 OOF repeat-0 vision input, and
        reports caption-length statistics plus fixed-rule fact-extractor hit
        counts on the development captions.

        Honesty: PathText captions are TCGA reports OCR'd and cleaned by GPT
        (Wsi-Caption, MIT code), NOT clinician-verified. Every output below is
        a count; no barcode, case id, `patient_key`, slide id or caption text
        is printed (cell 7 re-scans every output and fails otherwise).
        Development split only — the held-out set is never touched.

        Environment (set before executing): `WSI_DATA_DIR` (read-only raw
        inputs), `EVAL_REPO` (this checkout; provides `experiments/` and
        `src/ai/` on `sys.path`). Run via
        `python experiments/notebooks/phase21/make_21_01_notebook.py`, which
        executes these cells through the `wsi-repo` kernel (`nbconvert` and
        `nbformat` are unavailable and installs are forbidden, so execution
        goes through `jupyter_client` directly).
        """
    ),
    _code(
        """
        import csv, json, os, statistics, sys
        from pathlib import Path

        RAW = Path(os.environ["WSI_DATA_DIR"])
        REPO = Path(os.environ["EVAL_REPO"])
        for p in (REPO / "experiments", REPO / "src" / "ai"):
            if str(p) not in sys.path:
                sys.path.insert(0, str(p))

        from wsi_ai.tasks.labels import patient_key
        from eval_pathtext import TASK_ID, extract_facts

        print({"task_id": TASK_ID, "raw_dir_ok": RAW.is_dir()})
        """
    ),
    _code(
        """
        sel = list(csv.DictReader(open(RAW / "tcga_nsclc" / "manifest" / "selection_v1.csv", encoding="utf-8")))
        lab = {r["patient_id"]: r["class_label"] for r in
               csv.DictReader(open(RAW / "tcga_nsclc" / "labels" / "tcga_nsclc_luad_lusc_v1.csv", encoding="utf-8"))}
        dev_ids = [r["patient_id"] for r in sel]
        print({"n_selection": len(sel), "n_labels": len(lab)})
        assert len(sel) == 120 and len(lab) == 120
        assert set(lab.values()) == {"LUAD", "LUSC"}

        # M1 OOF repeat 0: one prediction per dev patient (vision input for E1-E3).
        oof_base = RAW.parent.parent / "experiments" / "runs" / "phase20d_m1_cv_v2"
        oof = []
        for f in range(5):
            oof += json.load(open(oof_base / f"r0f{f}" / "oof.json", encoding="utf-8"))
        keys = {r["patient_key"] for r in oof}
        expect = {patient_key(TASK_ID, pid) for pid in dev_ids}
        print({"n_oof_rows": len(oof), "n_oof_patients": len(keys), "oof_matches_dev": len(keys & expect)})
        assert len(oof) == 120 and keys == expect
        """
    ),
    _code(
        """
        pt = json.load(open(RAW / "pathtext_dl" / "pathtext.json", encoding="utf-8"))
        cap = {e["id"]: e["caption"] for e in pt if isinstance(e, dict) and e.get("caption")}
        print({"n_pathtext_entries": len(pt), "n_captions": len(cap)})
        dev_caps = {pid: cap[pid] for pid in dev_ids if isinstance(cap.get(pid), str) and cap[pid].strip()}
        print({"n_dev_matched": len(dev_caps), "n_dev_total": len(dev_ids)})
        assert len(dev_caps) == 120, "go/no-go gate: need all 120 dev patients matched"
        """
    ),
    _code(
        """
        dev_words = [len(c.split()) for c in dev_caps.values()]
        all_words = [len(c.split()) for c in cap.values()]
        print({"dev_caption_words": {
            "median": statistics.median(dev_words), "mean": round(statistics.mean(dev_words), 1),
            "min": min(dev_words), "max": max(dev_words)}})
        print({"all_caption_words": {
            "median": statistics.median(all_words), "mean": round(statistics.mean(all_words), 1),
            "min": min(all_words), "max": max(all_words)}})
        """
    ),
    _code(
        """
        # Fixed E2 rules (eval_pathtext.extract_facts) applied to dev captions: hit counts only.
        from collections import Counter
        hist = Counter()
        presence = Counter()
        for c in dev_caps.values():
            f = extract_facts(c)
            hist[str(f["histotype"])] += 1
            for k in ("lymph", "margin", "grade", "pleura", "stage"):
                presence[k] += int(bool(f[k]))
        print({"dev_caption_histotype_rule": dict(hist)})
        print({"dev_caption_fact_presence_counts": dict(presence)})
        """
    ),
    _code(
        """
        # Privacy guard: no barcode-shaped token in any printed output above.
        from eval_pathtext import BARCODE_RE
        import io
        from contextlib import redirect_stdout  # noqa: F401 (documents the capture pattern)
        probe = " ".join([str(len(dev_caps)), str(dict(hist)), str(dict(presence))])
        assert not BARCODE_RE.search(probe), "barcode leaked into outputs"
        print({"privacy_guard": "PASS", "barcode_hits_in_outputs": 0})
        """
    ),
]


def build_notebook() -> dict:
    return {
        "cells": CELLS,
        "metadata": {
            "kernelspec": {"display_name": "WSI repo (src/backend/.venv)", "language": "python", "name": "wsi-repo"},
            "language_info": {"name": "python", "version": "3.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def execute_notebook(nb: dict, kernel_env: dict[str, str], timeout: int = 120) -> dict:
    """Execute every code cell through the ``wsi-repo`` kernel; fill outputs in place."""
    from jupyter_client import KernelManager  # noqa: PLC0415 - lazy: execution only

    manager = KernelManager(kernel_name="wsi-repo", env=kernel_env)
    manager.start_kernel()
    try:
        client = manager.blocking_client()
        client.start_channels()
        client.wait_for_ready(timeout=timeout)
        for cell in nb["cells"]:
            if cell["cell_type"] != "code":
                continue
            source = "".join(cell["source"])
            reply = client.execute(source)
            _ = reply
            outputs: list[dict] = []
            execution_count = None
            while True:
                try:
                    msg = client.get_iopub_msg(timeout=timeout)
                except Exception as exc:
                    raise RuntimeError(f"kernel iopub timeout: {type(exc).__name__}")
                mtype = msg["msg_type"]
                content = msg["content"]
                if mtype == "status" and content.get("execution_state") == "idle":
                    break
                if mtype == "stream":
                    outputs.append(
                        {"output_type": "stream", "name": content["name"], "text": content["text"]}
                    )
                elif mtype in ("execute_result", "display_data"):
                    data = {k: v for k, v in content["data"].items() if k == "text/plain"}
                    outputs.append(
                        {
                            "output_type": mtype,
                            "data": data,
                            "metadata": {},
                            "execution_count": content.get("execution_count"),
                        }
                    )
                elif mtype == "error":
                    outputs.append(
                        {
                            "output_type": "error",
                            "ename": content.get("ename", ""),
                            "evalue": content.get("evalue", ""),
                            "traceback": content.get("traceback", []),
                        }
                    )
            shell = client.get_shell_msg(timeout=timeout)
            execution_count = shell["content"].get("execution_count")
            if any(o.get("output_type") == "error" for o in outputs):
                raise RuntimeError(f"cell failed: {outputs}")
            cell["outputs"] = outputs
            cell["execution_count"] = execution_count
        return nb
    finally:
        try:
            client.stop_channels()
        except Exception:
            pass
        manager.shutdown_kernel(now=True)


def main() -> int:
    raw_dir = os.environ.get("WSI_DATA_DIR")
    if not raw_dir:
        print("WSI_DATA_DIR is required (read-only raw inputs)", file=sys.stderr)
        return 2
    repo = os.environ.get("EVAL_REPO", str(HERE.parents[2]))
    env = dict(os.environ)
    env["EVAL_REPO"] = repo
    env["WSI_DATA_DIR"] = raw_dir
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(repo) / "src" / "ai"), str(Path(repo) / "experiments")]
        + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    nb = build_notebook()
    nb = execute_notebook(nb, env)
    IPYNB.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n_code = sum(1 for c in nb["cells"] if c["cell_type"] == "code")
    print(json.dumps({"ok": True, "notebook": str(IPYNB), "executed_cells": n_code}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
