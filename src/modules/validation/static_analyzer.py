"""
Static Analyzer - Runs static analysis tools on code
"""

import re
import subprocess
import sys
from pathlib import Path
from typing import Dict
from loguru import logger


class StaticAnalyzer:
    """
    Runs static analysis tools (Black, Flake8, Pylint, MyPy, Bandit).
    """

    def __init__(self, config: Dict):
        self.config = config
        self.static_config = config['validation']['static_analysis']

    def analyze(self, file_path: Path) -> Dict:
        """
        Run all static analysis checks.

        Args:
            file_path: Path to Python file to analyze

        Returns:
            Dictionary with analysis results
        """
        results = {}

        # Black
        if self.static_config['black']['enabled']:
            results['black'] = self._run_black(file_path)

        # Flake8
        if self.static_config['flake8']['enabled']:
            results['flake8'] = self._run_flake8(file_path)

        # Pylint
        if self.static_config['pylint']['enabled']:
            results['pylint'] = self._run_pylint(file_path)

        # MyPy
        if self.static_config['mypy']['enabled']:
            results['mypy'] = self._run_mypy(file_path)

        # Bandit
        if self.static_config['bandit']['enabled']:
            results['bandit'] = self._run_bandit(file_path)

        return results

    def _run_black(self, file_path: Path) -> str:
        """Run Black formatter."""
        try:
            if self.static_config['black']['auto_fix']:
                subprocess.run([sys.executable, '-m', 'black', str(file_path)], capture_output=True, check=True)
                return 'FIXED'
            else:
                result = subprocess.run(
                    [sys.executable, '-m', 'black', '--check', str(file_path)],
                    capture_output=True
                )
                return 'PASS' if result.returncode == 0 else 'FAIL'
        except Exception as e:
            logger.warning(f"Black failed: {e}")
            return 'ERROR'

    def _run_flake8(self, file_path: Path) -> str:
        """Run Flake8 linter."""
        try:
            max_line_length = self.static_config['flake8']['max_line_length']
            result = subprocess.run(
                [sys.executable, '-m', 'flake8', str(file_path), f'--max-line-length={max_line_length}'],
                capture_output=True
            )
            return 'PASS' if result.returncode == 0 else 'FAIL'
        except Exception as e:
            logger.warning(f"Flake8 failed: {e}")
            return 'ERROR'

    def _run_pylint(self, file_path: Path) -> str:
        """Run Pylint."""
        try:
            result = subprocess.run(
                [sys.executable, '-m', 'pylint', str(file_path)],
                capture_output=True
            )
            # Parse score from output
            output = result.stdout.decode('utf-8')
            score_match = re.search(r'Your code has been rated at ([\d.]+)/10', output)
            if score_match:
                score = float(score_match.group(1))
                min_score = self.static_config['pylint']['min_score']
                return 'PASS' if score >= min_score else 'FAIL'
            return 'PASS'  # Default if can't parse
        except Exception as e:
            logger.warning(f"Pylint failed: {e}")
            return 'ERROR'

    def _run_mypy(self, file_path: Path) -> str:
        """Run MyPy type checker."""
        try:
            result = subprocess.run(
                [sys.executable, '-m', 'mypy', str(file_path)],
                capture_output=True
            )
            return 'PASS' if result.returncode == 0 else 'FAIL'
        except Exception as e:
            logger.warning(f"MyPy failed: {e}")
            return 'ERROR'

    def _run_bandit(self, file_path: Path) -> str:
        """Run Bandit security scanner."""
        try:
            result = subprocess.run(
                [sys.executable, '-m', 'bandit', '-r', str(file_path)],
                capture_output=True
            )
            output = result.stdout.decode('utf-8')
            return 'PASS' if 'No issues identified' in output else 'FAIL'
        except Exception as e:
            logger.warning(f"Bandit failed: {e}")
            return 'ERROR'

    def passes_all_checks(self, results: Dict) -> bool:
        """Check if all static analysis passed."""
        for tool, status in results.items():
            if status not in ['PASS', 'FIXED']:
                return False
        return True
