"""
Module: Storage System

Hybrid database combining SQLite (structured queries) and ChromaDB (vector search):
- Fast indexed queries for metadata filtering
- Semantic search capabilities
- Persistent storage across restarts
- Smart diverse training data selection
"""

from .hybrid_database import HybridDatabase

__all__ = ['HybridDatabase']
