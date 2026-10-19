"""Synthetic retrieval test assets (D-43).

Production modules must never import this package (an import-guard test
pins that): only tests and the synthetic-index builders reach into it.

Contents
--------
* ``corpus/kg/synthetic.kg.yaml`` — about 15 nodes and 18 active edges over
  every RETRIEVAL section-8.2 relation, including a 3-step ``next_step`` DAG,
  collision-free EN/VI aliases with tone and hyphen variants, and
  ``task_labels`` for ``tcga_nsclc_luad_lusc`` (LUAD/LUSC) plus
  ``synthetic_task`` (synthetic_a/synthetic_b).
* (12-05 adds ``synthetic.py``, the raw corpus and ``sources.yaml``.)
"""
