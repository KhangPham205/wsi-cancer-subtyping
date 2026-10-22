"""Shared stdlib-only test doubles for the assistant phase (D-17).

:mod:`wsi_ai.testing.fake_ollama` is the one fake Ollama server both suites
use; :mod:`wsi_ai.testing.lease_scripts` drives the real :class:`GpuLease`
(and, in batch mode, the real :class:`PriorityYielder`) from a CLI so backend
tests need no cross-suite ``sys.path`` import.  Everything here is stdlib
only: importing this package must not import torch, httpx or qdrant_client.
"""
