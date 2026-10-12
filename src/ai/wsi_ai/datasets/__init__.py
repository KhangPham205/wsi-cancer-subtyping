"""TCGA-NSCLC cohort tooling (Phase 6): GDC metadata, selection, download and slide QC.

Torch-free by design (D-01): this package imports nothing at package level, and the API
process imports only ``wsi_ai.datasets.tcga_nsclc`` (stdlib constants).  Heavy or networked
dependencies belong in the individual modules that need them, never here.
"""
