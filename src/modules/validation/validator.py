"""
Validator - Main validation orchestrator
"""

from pathlib import Path
from typing import Dict
from loguru import logger


class Validator:
    """
    Orchestrates validation of solutions through static analysis and testing.
    """

    def __init__(self, config: Dict, static_analyzer, docker_tester):
        self.config = config
        self.static_analyzer = static_analyzer
        self.docker_tester = docker_tester

    def validate_solution(self, issue: Dict, solution: Dict, repo_path: Path) -> Dict:
        """
        Validate a solution completely.

        Args:
            issue: Issue dictionary
            solution: Solution dictionary
            repo_path: Path to repository

        Returns:
            Validation results
        """
        logger.info(f"Validating solution for {issue['issue_id']}")

        validation_results = {
            'static_analysis': {},
            'tests': {},
            'passed': False,
            'final_confidence': 0.0,
            'error_log': None
        }

        # Check for empty solution
        if not solution.get('code_changes'):
            logger.error("❌ VALIDATION FAILED: No code changes in solution!")
            validation_results['error_log'] = "Solution contains no code changes. Model may have timed out or failed to generate code."
            return validation_results

        # Stage 1: Static Analysis
        static_results = {}
        for code_change in solution['code_changes']:
            file_path = Path(repo_path) / code_change['file_path']
            file_results = self.static_analyzer.analyze(file_path)
            static_results.update(file_results)

        validation_results['static_analysis'] = static_results

        if not self.static_analyzer.passes_all_checks(static_results):
            logger.warning("Static analysis failed")
            validation_results['error_log'] = self._format_static_errors(static_results)
            return validation_results

        # Stage 2: Docker Tests
        solution_files = [c['file_path'] for c in solution['code_changes']]
        test_results = self.docker_tester.run_tests(str(repo_path), solution_files)

        validation_results['tests'] = test_results

        if not test_results['passed']:
            logger.warning("Tests failed")
            validation_results['error_log'] = test_results['output']
            return validation_results

        # Stage 3: Calculate Final Confidence
        model_confidence = solution.get('confidence', 0.5)
        adjusted_confidence = self._calculate_final_confidence(
            model_confidence, static_results, test_results
        )

        validation_results['passed'] = True
        validation_results['final_confidence'] = adjusted_confidence

        logger.info(f"Validation passed! Final confidence: {adjusted_confidence:.2f}")

        return validation_results

    def _calculate_final_confidence(self, model_confidence: float,
                                    static_results: Dict, test_results: Dict) -> float:
        """Calculate final adjusted confidence."""
        adjusted = model_confidence

        # Boost if all checks passed
        if self.static_analyzer.passes_all_checks(static_results) and test_results['passed']:
            adjusted = min(model_confidence * 1.1, 1.0)

        return adjusted

    def _format_static_errors(self, static_results: Dict) -> str:
        """Format static analysis errors for error log."""
        errors = []
        for tool, status in static_results.items():
            if status == 'FAIL':
                errors.append(f"{tool}: FAILED")
        return '\n'.join(errors)

    def should_submit_pr(self, validation_results: Dict, issue: Dict) -> bool:
        """
        Determine if solution should be submitted as PR.

        Args:
            validation_results: Validation results
            issue: Issue dictionary

        Returns:
            True if should submit
        """
        if not validation_results['passed']:
            return False

        confidence = validation_results['final_confidence']
        tier = issue['complexity_tier']

        threshold = self.config['validation']['confidence'][f'tier_{tier}_threshold']

        return confidence >= threshold
