# SE374: MambaMIL end to end in one notebook

`se374_m1.ipynb` goes from raw slides to a trained M1 model: tissue detection, patches, Phikon-v2 features, training,
validation, and one final test. It is based on `MambaMIL.ipynb` (same model and training recipe) and is independent of the
signed Phase 20 protocol: do not put its numbers in the same table as the signed CV results.

Edit `make_notebook.py`, then run `python make_notebook.py`; never edit the notebook by hand.

## Run it

`kernel-metadata.json` attaches both datasets, selects GPU T4 x2 and pins the image the Mamba wheels were built for.
Pushing starts the **pilot** and uses GPU quota:

    kaggle kernels push -p experiments/kaggle/se374_m1

After the pilot, work in the Kaggle editor: change section 1, attach the earlier output, then Save & Run All. Do not push again
for steps 2 and 3: the file still says `PILOT = True`, and a push may drop inputs you attached in the editor.

| Step | Settings in section 1 | Attach (Add Input -> Your Work) |
|---|---|---|
| 1. Pilot, 4 slides | `PILOT = True` | nothing |
| 2. Full run | `PILOT = False` | the pilot's output |
| 2b. Only if it ran out of time | same | the latest output |
| 3. Final test, once | `PILOT = False`, `RUN_TEST = True` | only the trained run's output |

**With teammates:** everyone runs step 2 with `NUM_PARTS = 3` and their own `PART` (0, 1 or 2). One person then attaches the
three outputs and runs with `NUM_PARTS = 1`; training starts because every slide is done. Extraction settings and dataset version must be identical;
others are skipped with a warning. Teammates import the `.ipynb` into their own account (GPU T4 x2, Internet on, the image pinned in
`kernel-metadata.json`), need read access to `wsi-wheels-t4`, and share their output with you as a private dataset.

## Results (`se374_run/`)

`model/best.pt`, `model/training_report.json`, `validation_predictions.csv`, `figures/`, `contours.zip` (tissue outlines to
check by eye), `features/`, and after step 3 `test_results.json`.

## Limits

- Slides without resolution data (3 in the current dataset) are excluded and listed in both reports.
- The second-test refusal only works when the earlier test output is attached. Not testing twice is up to you.
- Validation chooses the epoch, so its scores are slightly optimistic. The test covers two hospitals.
- Phikon-v2, GrandQC and TRIDENT have non-commercial licences. Attention maps do not locate tumours.
