"""Test doubles of the Phase 17 evaluation (17-09): the synthetic RAG world every evaluation CLI test builds on.

Production modules must never import this package: it builds synthetic corpora, a synthetic gold set and a tmp git
repository, none of which may reach a production code path. An acceptance grep (and the import guard of the evaluation
package) pins that rule. Only tests and the synthetic-world builders import it.

Contents
--------
* ``rag_world.py``: :class:`RagWorld`, :func:`build_rag_world` and :func:`write_synthetic_joint_freeze`.
"""
