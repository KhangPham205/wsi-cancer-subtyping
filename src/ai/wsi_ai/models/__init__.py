"""MIL models, checkpoint contract, and the trusted model registry.

``checkpoint`` (contract parsing) and ``model_registry`` (listing) do not
import PyTorch until weights are actually loaded.
"""
