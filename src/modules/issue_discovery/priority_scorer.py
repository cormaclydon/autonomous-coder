"""
Priority Scorer - Calculates priority scores for issues
"""

from typing import Dict
from loguru import logger


class PriorityScorer:
    """
    Calculates priority scores (0-100) for GitHub issues.
    """

    def __init__(self, config: Dict, issue_discoverer=None):
        """
        Initialize Priority Scorer.

        Args:
            config: Configuration dictionary
            issue_discoverer: IssueDiscoverer instance for fetching additional data
        """
        self.config = config
        self.issue_discoverer = issue_discoverer
        self.weights = config['issue_discovery']['priority']['weights']

    def calculate_priority(self, issue: Dict) -> Dict:
        """
        Calculate priority score for an issue.

        Args:
            issue: Issue dictionary with metadata

        Returns:
            Dictionary with priority_score and breakdown
        """
        # Repo stars score
        stars_score = self._calculate_stars_score(issue['repo_stars'])

        # Commit activity score
        activity_score = self._get_commit_activity_score(issue['repo_full_name'])

        # Issue clarity score
        clarity_score = self._calculate_issue_clarity_score(issue)

        # Maintainer responsiveness score
        responsiveness_score = self._get_maintainer_responsiveness_score(issue['repo_full_name'])

        # Calculate final priority score
        priority_score = (
            (stars_score * self.weights['repo_stars']) +
            (activity_score * self.weights['commit_activity']) +
            (clarity_score * self.weights['issue_clarity']) +
            (responsiveness_score * self.weights['maintainer_responsiveness'])
        )

        # Clamp to 0-100
        priority_score = max(0, min(100, priority_score))

        logger.debug(f"Issue {issue['issue_id']}: priority={priority_score:.1f}")

        return {
            'priority_score': priority_score,
            'breakdown': {
                'stars_score': stars_score,
                'activity_score': activity_score,
                'clarity_score': clarity_score,
                'responsiveness_score': responsiveness_score,
                'stars_contribution': stars_score * self.weights['repo_stars'],
                'activity_contribution': activity_score * self.weights['commit_activity'],
                'clarity_contribution': clarity_score * self.weights['issue_clarity'],
                'responsiveness_contribution': responsiveness_score * self.weights['maintainer_responsiveness'],
            }
        }

    def _calculate_stars_score(self, stars: int) -> float:
        """
        Calculate score based on repository stars.

        Args:
            stars: Number of GitHub stars

        Returns:
            Score (0-100)
        """
        # Normalize to 0-100 based on max expected stars (10,000)
        max_stars = self.config['issue_discovery']['repositories']['star_range']['max']
        score = (stars / max_stars) * 100

        return min(100, score)

    def _get_commit_activity_score(self, repo_full_name: str) -> float:
        """
        Get commit activity score for repository.

        Args:
            repo_full_name: Repository full name

        Returns:
            Activity score (0-100)
        """
        if self.issue_discoverer:
            try:
                score = self.issue_discoverer.get_commit_activity_score(repo_full_name)
                return score * 100  # Convert 0-1 to 0-100
            except Exception as e:
                logger.warning(f"Error getting activity score: {e}")

        return 50  # Default score

    def _calculate_issue_clarity_score(self, issue: Dict) -> float:
        """
        Calculate clarity score based on issue description quality.
        Higher clarity = higher priority.

        Args:
            issue: Issue dictionary

        Returns:
            Clarity score (0-100)
        """
        description = issue['description']
        title = issue['title']

        if not description:
            return 20  # Low clarity

        clarity_indicators = 0
        max_indicators = 7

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

        # Has comments (indicates active discussion)
        if issue['comments_count'] > 0:
            clarity_indicators += 1

        # Calculate clarity (0-100)
        clarity = (clarity_indicators / max_indicators) * 100

        return clarity

    def _get_maintainer_responsiveness_score(self, repo_full_name: str) -> float:
        """
        Get maintainer responsiveness score for repository.

        Args:
            repo_full_name: Repository full name

        Returns:
            Responsiveness score (0-100)
        """
        if self.issue_discoverer:
            try:
                score = self.issue_discoverer.get_maintainer_responsiveness(repo_full_name)
                return score * 100  # Convert 0-1 to 0-100
            except Exception as e:
                logger.warning(f"Error getting responsiveness score: {e}")

        return 50  # Default score

    def calculate_final_score(self, issue: Dict, complexity_data: Dict, priority_data: Dict) -> float:
        """
        Calculate final combined score for ranking.
        Formula: (priority_score * 0.6) + ((100 - complexity_score) * 0.4)

        Prioritizes:
        1. High-priority issues
        2. Lower complexity (easier issues)

        Args:
            issue: Issue dictionary
            complexity_data: Complexity calculation results
            priority_data: Priority calculation results

        Returns:
            Final ranking score (0-100)
        """
        complexity_score = complexity_data['complexity_score']
        priority_score = priority_data['priority_score']

        # Invert complexity (lower complexity = higher score)
        ease_score = 100 - complexity_score

        final_score = (priority_score * 0.6) + (ease_score * 0.4)

        return final_score
