"""Reusable WSI image-processing and AI package.

Independent of FastAPI, React, or any HTTP layer. Subpackages:

* ``imaging``    Phase 2 tissue detection, coordinates, patch grids, manifests
* ``features``   frozen patch encoder, streaming patch dataset, feature cache
* ``models``     ABMIL, checkpoint contract, trusted model registry
* ``tasks``      task/label contracts and leakage-free splits
* ``training``   supervised MIL training
* ``evaluation`` classification metrics, plus Phase 12 gold-set tooling
* ``inference``  WSI-level inference pipeline
* ``workers``    background job store + worker process
* ``datasets``   Phase 6 TCGA-NSCLC cohort tooling, torch-free
* ``privacy``    public-payload leak scanner, stdlib only
* ``text``       Phase 11 shared EN/VI text normalisation, stdlib only
* ``knowledge``  Phase 11 knowledge registry, corpus, KG and RAG index, torch-free
* ``retrieval``  Phase 12 deterministic GraphRAG retrieval, torch-free
* ``evidence_io`` Phase 12 canonical evidence.json bytes, stdlib only
* ``generation``  Phase 13 grounded generation + safety engine, torch-free

Imported by ``src/backend/`` (API/orchestration) and ``experiments/``
(training/evaluation) so both use one implementation. Importing this package
does not import PyTorch.
"""

__version__ = "0.2.0"
