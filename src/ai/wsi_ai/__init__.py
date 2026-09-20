"""Reusable WSI image-processing algorithms.

This package is independent of FastAPI, React, or any HTTP layer. It provides
deterministic, configurable algorithms for tissue detection, coordinate
transformation, and patch extraction from whole-slide images via OpenSlide.

Importable by both ``src/backend/`` (API integration) and ``experiments/``
(training/research) without duplicating algorithm code.
"""

__version__ = "0.1.0"
