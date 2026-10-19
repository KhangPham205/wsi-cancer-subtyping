"""Generation-side (LLM/RAG) support modules.

Import-light on purpose: this package ``__init__`` imports no submodule, so the FastAPI process can
import ``wsi_ai.generation.safety_texts`` without pulling in anything heavier than PyYAML.
"""

GENERATION_PIPELINE_VERSION = "gen-1.0.0"
