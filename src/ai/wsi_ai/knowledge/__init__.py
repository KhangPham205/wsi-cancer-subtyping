"""Phase 11 knowledge registry, corpus, KG and RAG index (torch-free, D-01).

No module here imports torch, qdrant_client, networkx, transformers or
sentence_transformers.  This file holds only this docstring: importing the
package has no side effects.

Modules
-------
* Foundation: ``errors``, ``settings``, ``canonical``, ``ids``, ``registry``,
  ``guards``, ``glossary``
* CLIs: ``sources``, ``cli``
* Acquisition: ``fetch``
* Normalisation: ``normalizers/{model,sections,html,jats,glossary_json,pdf,docx,
  markdown,run}``, ``dosage``, ``quarantine``
* Chunks and KG: ``payload``, ``chunking``, ``quotes``, ``kg``
* Index: ``embedders``, ``identity``, ``index_files``, ``index_store``,
  ``index_build``, ``audits``, ``report``, ``index_refs`` and the private
  ``_index_checks`` (imported only by ``index_store`` and ``index_build``)
* Testing: ``testing/{synthetic,index_corruptions}`` and ``testing/corpus/**``

API-safe set (stdlib, pydantic and PyYAML only; Phase 14 may import these into
FastAPI): ``errors``, ``settings``, ``canonical``, ``ids``, ``registry``,
``glossary``, ``index_files``, ``payload``, plus :mod:`wsi_ai.text.normalize`.

Import budget
-------------
* httpx only in ``fetch`` and ``embedders``;
* numpy only in ``embedders``, ``index_store``, ``index_build`` and ``audits``,
  and lazily in ``index_files.load_vectors``;
* bs4, lxml and pypdf lazily inside the normaliser functions.
"""
