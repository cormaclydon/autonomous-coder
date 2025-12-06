"""
Module 2: Context Extraction

Gathers minimal necessary context for solving each issue.
"""

from .context_extractor import ContextExtractor
from .repository_handler import RepositoryHandler
from .vector_embeddings import VectorEmbeddings

__all__ = [
    'ContextExtractor',
    'RepositoryHandler',
    'VectorEmbeddings',
]
