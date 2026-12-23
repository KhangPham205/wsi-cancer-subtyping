# SE374: MambaMIL end to end in one notebook

`se374_m1.ipynb` goes from raw slides to a trained M1 model: tissue detection, patches, Phikon-v2 features, training,
validation, and one final test. It is based on `MambaMIL.ipynb` (same model and training recipe) and is independent of the
signed Phase 20 protocol: do not put its numbers in the same table as the signed CV results.

Edit `make_notebook.py`, then run `python make_notebook.py`; never edit the notebook by hand.

## Run it

`kernel-metadata.json` attaches both datasets, selects GPU T4 x2 and pins the image the Mamba wheels were built for.
The defaults are the **full run** (about 8-10 h, all tissue patches, Phikon-v2 in fp16), so nothing needs editing. Pushing starts it and uses GPU quota:

    kaggle kernels push -p experiments/kaggle/se374_m1

For later steps work in the Kaggle editor; a push may drop inputs you attached there.

| Step | Settings in section 1 | Attach (Add Input -> Your Work) |
|---|---|---|
| Full run | none to change | nothing |
| Only if it ran out of time | same | the latest output |
| Final test, once | `RUN_TEST = True` | only the trained run's output |
| Optional 4-slide check | `PILOT = True` | nothing |

**Teammates** each do the full run on their own account: open the shared notebook, Copy & Edit, Save & Run All. They need read
access to both private datasets. The seed is fixed, so everyone should get nearly the same model; agree on one model and run the
final test once for the whole group. To share the extraction instead, use `NUM_PARTS = 3` with a different `PART` (0, 1, 2) each,
then one person attaches the three outputs and runs with `NUM_PARTS = 1`.

## Results (`se374_run/`)

`model/best.pt`, `model/training_report.json`, `validation_predictions.csv`, `figures/`, `contours.zip` (tissue outlines to
check by eye), `features/`, and after step 3 `test_results.json`.

## Limits

- Slides without resolution data (3 in the current dataset) are excluded and listed in both reports.
- The second-test refusal only works when the earlier test output is attached. Not testing twice is up to you.
- Validation chooses the epoch, so its scores are slightly optimistic. The test covers two hospitals.
- Phikon-v2, GrandQC and TRIDENT have non-commercial licences. Attention maps do not locate tumours.
