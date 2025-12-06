"""
Complexity Scorer - Calculates complexity scores for issues
"""

import re
from typing import Dict
from loguru import logger


class ComplexityScorer:
    """
    Calculates complexity scores (0-100) for GitHub issues.
    """

    def __init__(self, config: Dict):
        """
        Initialize Complexity Scorer.

        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.weights = config['issue_discovery']['complexity']['weights']
        self.tiers = config['issue_discovery']['complexity']['tiers']

    def calculate_complexity(self, issue: Dict) -> Dict:
        """
        Calculate complexity score for an issue.

        Args:
            issue: Issue dictionary with metadata

        Returns:
            Dictionary with complexity_score, complexity_tier, and breakdown
        """
        # Estimate lines changed
        lines_changed = self._estimate_lines_changed(issue)

        # Estimate files affected
        files_affected = self._estimate_files_affected(issue)

        # Check if tests are required
        test_requirements = self._has_test_requirements(issue)

        # Calculate issue clarity score
        clarity_score = self._calculate_clarity_score(issue)

        # Calculate final complexity score
        complexity_score = (
            (lines_changed * self.weights['lines_changed']) +
            (files_affected * self.weights['files_affected']) +
            (test_requirements * self.weights['test_requirements']) +
            (clarity_score * self.weights['clarity_score'])
        )

        # Clamp to 0-100
        complexity_score = max(0, min(100, complexity_score))

        # Determine tier
        complexity_tier = self._determine_tier(complexity_score)

        logger.debug(f"Issue {issue['issue_id']}: complexity={complexity_score:.1f}, tier={complexity_tier}")

        return {
            'complexity_score': complexity_score,
            'complexity_tier': complexity_tier,
            'estimated_lines': lines_changed,
            'estimated_files': files_affected,
            'requires_tests': test_requirements > 0,
            'clarity_score': clarity_score,
            'breakdown': {
                'lines_contribution': lines_changed * self.weights['lines_changed'],
                'files_contribution': files_affected * self.weights['files_affected'],
                'tests_contribution': test_requirements * self.weights['test_requirements'],
                'clarity_contribution': clarity_score * self.weights['clarity_score'],
            }
        }

    def _estimate_lines_changed(self, issue: Dict) -> int:
        """
        Estimate number of lines that will be changed.

        Args:
            issue: Issue dictionary

        Returns:
            Estimated lines (0-100 scale)
        """
        title = issue['title'].lower()
        description = issue['description'].lower()
        combined = title + " " + description

        # Keywords indicating small changes
        small_keywords = ['typo', 'fix typo', 'update docs', 'small fix', 'minor', 'simple']
        medium_keywords = ['refactor', 'improve', 'enhance', 'update', 'bug fix']
        large_keywords = ['implement', 'add feature', 'major', 'redesign', 'rewrite']

        if any(kw in combined for kw in small_keywords):
            return 20
        elif any(kw in combined for kw in large_keywords):
            return 80
        elif any(kw in combined for kw in medium_keywords):
            return 50
        else:
            # Default based on description length
            desc_length = len(description)
            if desc_length < 200:
                return 30
            elif desc_length < 500:
                return 50
            else:
                return 70

    def _estimate_files_affected(self, issue: Dict) -> int:
        """
        Estimate number of files that will be affected.

        Args:
            issue: Issue dictionary

        Returns:
            Estimated files (0-20 scale)
        """
        description = issue['description'].lower()
        title = issue['title'].lower()

        # Look for file mentions
        file_pattern = r'\b\w+\.py\b'
        files_mentioned = len(set(re.findall(file_pattern, description + title)))

        if files_mentioned > 0:
            return min(20, files_mentioned * 3)

        # Keywords indicating multi-file changes
        multi_file_keywords = ['refactor', 'module', 'package', 'multiple', 'several']
        if any(kw in description or kw in title for kw in multi_file_keywords):
            return 15

        # Default: single file
        return 5

    def _has_test_requirements(self, issue: Dict) -> int:
        """
        Check if issue requires writing tests.

        Args:
            issue: Issue dictionary

        Returns:
            0 or 1 (scaled by weight in config)
        """
        description = issue['description'].lower()
        title = issue['title'].lower()
        combined = description + title

        test_keywords = ['test', 'testing', 'unit test', 'add test', 'test coverage']

        if any(kw in combined for kw in test_keywords):
            return 1

        # Check labels
        labels = [label.lower() for label in issue['labels']]
        if any('test' in label for label in labels):
            return 1

        # Bug fixes usually need tests
        if 'bug' in labels:
            return 1

        return 0

    def _calculate_clarity_score(self, issue: Dict) -> float:
        """
        Calculate clarity score based on issue description quality.
        Higher clarity = lower complexity (easier to understand).

        Args:
            issue: Issue dictionary

        Returns:
            Clarity score (0-100, but inverted for complexity calculation)
        """
        description = issue['description']
        title = issue['title']

        if not description:
            return 30  # Low clarity = higher complexity contribution

        clarity_indicators = 0
        max_indicators = 6

        # Has meaningful description (>100 chars)
        if len(description) > 100:
            clarity_indicators += 1

        # Has code blocks
        if '```' in description or '`' in description:
            clarity_indicators += 1

        # Has steps to reproduce
        reproduction_keywords = ['reproduce', 'steps', 'expected', 'actual']
        if any(kw in description.lower() for kw in reproduction_keywords):
            clarity_indicators += 1

        # Has error messages
        if 'error' in description.lower() or 'traceback' in description.lower():
            clarity_indicators += 1

        # Not too long (overwhelming)
        if len(description) < 2000:
            clarity_indicators += 1

        # Has clear title
        if len(title) > 10 and len(title.split()) >= 3:
            clarity_indicators += 1

        # Calculate clarity (0-100)
        clarity = (clarity_indicators / max_indicators) * 100

        # Invert for complexity: high clarity = low complexity contribution
        complexity_contribution = 100 - clarity

        return complexity_contribution

    def _determine_tier(self, complexity_score: float) -> int:
        """
        Determine complexity tier based on score.

        Args:
            complexity_score: Complexity score (0-100)

        Returns:
            Tier number (1, 2, or 3)
        """
        if complexity_score <= self.tiers['tier_1']['max_score']:
            return 1
        elif complexity_score <= self.tiers['tier_2']['max_score']:
            return 2
        else:
            return 3

    def get_tier_description(self, tier: int) -> str:
        """
        Get description for a complexity tier.

        Args:
            tier: Tier number

        Returns:
            Tier description
        """
        tier_key = f"tier_{tier}"
        return self.tiers[tier_key]['description']
