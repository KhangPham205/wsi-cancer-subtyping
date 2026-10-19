"""Evaluation library (NumPy/SciPy, no torch).

Modules:

* ``metrics``      classification metrics, balanced accuracy, average precision,
                   Brier, NLL
* ``calibration``  ECE (equal-width / equal-mass), reliability bins, temperature scaling
* ``uncertainty``  bootstrap / interval estimates
* ``stats``        paired and permutation statistics
* ``protocol``     evaluation protocol definitions
* ``run_manifest`` per-run provenance manifest
* ``test_lock``    test-set access lock
* ``gold``         gold-set models, loader, labels and authoring CLI

Nothing is imported here; import the submodule you need.
"""
