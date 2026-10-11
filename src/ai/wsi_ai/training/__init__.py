"""Supervised MIL training on cached slide embeddings.

* ``trainer`` - the one training loop (``train_mil``) and full-bag evaluation.
* ``bag_dataset`` - feature selectors and (multi-part) slide bags.
* ``runner`` - the reusable seam: ``TrainingContext`` / ``run_training`` / ``evaluate_ids`` and the
  paper-default recipe loader. Consumers (CV, variants, ``experiments/train_mil.py``) call only this.
"""
