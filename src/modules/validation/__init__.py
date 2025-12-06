"""
Module 4: Automated Validation

Validates solutions through static analysis and automated testing.
"""

from .static_analyzer import StaticAnalyzer
from .docker_tester import DockerTester
from .validator import Validator

__all__ = [
    'StaticAnalyzer',
    'DockerTester',
    'Validator',
]
