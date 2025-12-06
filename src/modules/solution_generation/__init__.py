"""
Module 3: Solution Generation

Generates code solutions using Ollama models (qwen2.5-coder, DeepSeek-Coder-V2).
Replaced Hugging Face with Ollama for local, efficient deployment.
"""

from .model_manager import ModelManager
from .solution_generator import SolutionGenerator
from .prompt_builder import PromptBuilder
from .ollama_client import OllamaClient, TierBasedModelSelector

__all__ = [
    'ModelManager',
    'SolutionGenerator',
    'PromptBuilder',
    'OllamaClient',
    'TierBasedModelSelector',
]
