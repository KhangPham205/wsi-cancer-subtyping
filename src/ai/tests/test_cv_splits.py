"""CV split tests; the pin is written before any edit to wsi_ai.tasks - 05-05/05-01.

The pin guards ``make_split`` against the Generator-stream drift that a CV refactor could
introduce. It is a regression pin for assignments only: no bootstrap or CI values are pinned.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import SplitConfig, make_split
from wsi_ai.tasks.task_config import TaskConfig

# sha256 of the sorted-key JSON of the train/val/test slide-id lists for the 40-patient
# synthetic cohort below with SplitConfig(seed=5). Recorded on unmodified code.
MAKE_SPLIT_SEED5_SHA256 = "7642a14911e09730c8650c4074f75c623d2f8a0f39384eb47c29fea17fc20534"


def _forty_patient_dataset(tmp_path):
    task = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    for p in range(40):
        label = p % 2
        for s in range(2 if p % 5 == 0 else 1):
            ref = f"synthetic/p{p}_s{s}.tif"
            rows.append(f"{compute_slide_id(ref)},{ref},P{p},{task.class_names[label]}")
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return load_labeled_dataset(csv, task)


def test_make_split_assignments_pinned(tmp_path):
    ds = _forty_patient_dataset(tmp_path)
    split = make_split(ds, SplitConfig(seed=5))
    payload = json.dumps(
        {"train": list(split.train), "val": list(split.val), "test": list(split.test)},
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert digest == MAKE_SPLIT_SEED5_SHA256, (
        f"make_split assignments drifted (numpy {np.__version__}): {digest}"
    )
