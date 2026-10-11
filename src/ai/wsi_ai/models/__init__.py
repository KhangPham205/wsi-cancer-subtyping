"""MIL models, checkpoint contract, and the trusted model registry.

``checkpoint`` (contract parsing), ``factory`` (architecture registry) and
``model_registry`` (listing) do not import PyTorch until weights are actually
loaded or a model is built.
"""

from wsi_ai.models.factory import (
    ARCHITECTURES,
    build_model,
    register_architecture,
    supported_architectures,
)

__all__ = ["ARCHITECTURES", "build_model", "register_architecture", "supported_architectures"]
