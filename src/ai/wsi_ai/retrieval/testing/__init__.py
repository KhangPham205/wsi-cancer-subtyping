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
* ``synthetic.py`` — :func:`build_synthetic_index` (thin wrapper over Phase
  11's builder), :func:`make_index` (in-memory unverified instances) and
  :class:`ScriptedQueryEmbedder`.
* ``corpus/sources.yaml`` — the 4-source synthetic registry
  (``synthetic_guideline_a``, ``synthetic_review_b``,
  ``synthetic_glossary_c`` EN plus ``synthetic_patient_vi_d`` VI).
* ``corpus/raw/*.md`` — the four project-authored raw documents (every KG
  evidence quote resolves verbatim in them).
* ``corpus/reviews/*.md`` + ``corpus/CHANGELOG.md`` — review records and the
  changelog the Phase 11 registry validation requires.
"""
