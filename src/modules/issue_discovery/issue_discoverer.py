"""
Issue Discoverer - Discovers Python GitHub issues for contribution
"""

import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from github import Github, GithubException
from loguru import logger
import yaml


class RateLimiter:
    """
    GitHub API rate limiter to prevent hitting limits.
    Spreads 3000-4000 requests evenly across 6-8 hour runtime.
    """

    def __init__(self, max_requests_per_hour: int = 4000):
        self.max_requests_per_hour = max_requests_per_hour
        self.requests = []
        self.priority_queue = {1: [], 2: [], 3: []}  # Priority levels

    def can_make_request(self, priority: int = 3) -> bool:
        """Check if we can make a request given current rate limits."""
        now = datetime.now()
        # Remove requests older than 1 hour
        self.requests = [r for r in self.requests if now - r < timedelta(hours=1)]

        return len(self.requests) < self.max_requests_per_hour

    def record_request(self, priority: int = 3):
        """Record a request for rate limiting."""
        self.requests.append(datetime.now())

    def wait_if_needed(self, priority: int = 3):
        """Wait if rate limit would be exceeded."""
        while not self.can_make_request(priority):
            logger.warning("Rate limit approaching, waiting 60 seconds...")
            time.sleep(60)


class IssueDiscoverer:
    """
    Discovers and fetches Python GitHub issues based on configuration.
    """

    def __init__(self, config: Dict, github_token: str):
        """
        Initialize Issue Discoverer.

        Args:
            config: Configuration dictionary
            github_token: GitHub API token
        """
        self.config = config
        self.github = Github(github_token)
        self.rate_limiter = RateLimiter(
            config['github']['rate_limit']['max_requests_per_hour']
        )

    def discover_issues(self, target_count: int = 20) -> List[Dict]:
        """
        Discover issues from target repositories.

        Args:
            target_count: Number of issues to discover

        Returns:
            List of discovered issues with metadata
        """
        logger.info(f"Starting issue discovery, target: {target_count} issues")

        all_issues = []
        target_repos = self._get_target_repositories()

        for repo_full_name in target_repos:
            try:
                self.rate_limiter.wait_if_needed(priority=2)
                repo = self.github.get_repo(repo_full_name)
                self.rate_limiter.record_request(priority=2)

                logger.info(f"Fetching issues from {repo_full_name}")

                issues = self._fetch_repository_issues(repo)
                all_issues.extend(issues)

                if len(all_issues) >= target_count:
                    break

            except GithubException as e:
                logger.error(f"Error fetching from {repo_full_name}: {e}")
                continue

        logger.info(f"Discovered {len(all_issues)} total issues")
        return all_issues[:target_count]

    def _get_target_repositories(self) -> List[str]:
        """
        Get list of target repositories based on current month.

        Returns:
            List of repository full names (owner/repo)
        """
        # TODO: Implement month-based targeting
        # For now, use Month 1 repos
        repos = self.config['issue_discovery']['repositories']['month_1']

        logger.info(f"Targeting {len(repos)} repositories")
        return repos

    def _fetch_repository_issues(self, repo) -> List[Dict]:
        """
        Fetch issues from a single repository.

        Args:
            repo: PyGithub Repository object

        Returns:
            List of issues with metadata
        """
        issues = []
        target_labels = self.config['issue_discovery']['repositories']['labels']

        try:
            # Check if repo is within star range
            star_range = self.config['issue_discovery']['repositories']['star_range']
            if not (star_range['min'] <= repo.stargazers_count <= star_range['max']):
                logger.debug(f"Skipping {repo.full_name}: stars out of range")
                return issues

            # Fetch open issues with target labels
            for label_name in target_labels:
                self.rate_limiter.wait_if_needed(priority=2)

                try:
                    label_issues = repo.get_issues(
                        state='open',
                        labels=[label_name],
                        sort='created',
                        direction='desc'
                    )
                    self.rate_limiter.record_request(priority=2)

                    # Limit per label - use counter instead of slicing PaginatedList
                    count = 0
                    for issue in label_issues:
                        if count >= 10:
                            break
                        if issue.pull_request:  # Skip PRs
                            continue

                        issue_data = self._extract_issue_data(issue, repo)
                        issues.append(issue_data)
                        count += 1

                except GithubException as e:
                    logger.warning(f"Error fetching label '{label_name}': {e}")
                    continue

        except Exception as e:
            logger.error(f"Error processing {repo.full_name}: {e}")

        return issues

    def _extract_issue_data(self, issue, repo) -> Dict:
        """
        Extract relevant data from a GitHub issue.

        Args:
            issue: PyGithub Issue object
            repo: PyGithub Repository object

        Returns:
            Dictionary with issue data
        """
        return {
            'issue_id': f"{repo.full_name}#{issue.number}",
            'url': issue.html_url,
            'title': issue.title,
            'description': issue.body or "",
            'labels': [label.name for label in issue.labels],
            'repo_name': repo.name,
            'repo_full_name': repo.full_name,
            'repo_stars': repo.stargazers_count,
            'created_at': issue.created_at.isoformat(),
            'updated_at': issue.updated_at.isoformat(),
            'comments_count': issue.comments,
            'assignees': [assignee.login for assignee in issue.assignees],
            'state': issue.state,
            'comments': self._fetch_issue_comments(issue),
        }

    def _fetch_issue_comments(self, issue) -> List[Dict]:
        """
        Fetch comments for an issue.

        Args:
            issue: PyGithub Issue object

        Returns:
            List of comments
        """
        comments = []

        try:
            if issue.comments > 0:
                self.rate_limiter.wait_if_needed(priority=3)
                # Limit to 5 most recent - use counter instead of slicing PaginatedList
                count = 0
                for comment in issue.get_comments():
                    if count >= 5:
                        break
                    comments.append({
                        'author': comment.user.login,
                        'body': comment.body,
                        'created_at': comment.created_at.isoformat()
                    })
                    count += 1
                self.rate_limiter.record_request(priority=3)
        except Exception as e:
            logger.warning(f"Error fetching comments: {e}")

        return comments

    def search_issues(self, query: str, max_results: int = 50) -> List[Dict]:
        """
        Search for issues using GitHub search API.

        Args:
            query: Search query
            max_results: Maximum number of results

        Returns:
            List of matching issues
        """
        issues = []

        try:
            self.rate_limiter.wait_if_needed(priority=2)

            # Build search query
            full_query = f"{query} is:issue is:open language:python"

            # Add star range
            star_range = self.config['issue_discovery']['repositories']['star_range']
            full_query += f" stars:{star_range['min']}..{star_range['max']}"

            result = self.github.search_issues(query=full_query, sort='created', order='desc')
            self.rate_limiter.record_request(priority=2)

            for issue in result[:max_results]:
                if issue.pull_request:
                    continue

                repo = issue.repository
                issue_data = self._extract_issue_data(issue, repo)
                issues.append(issue_data)

        except GithubException as e:
            logger.error(f"Error searching issues: {e}")

        return issues

    def get_maintainer_responsiveness(self, repo_full_name: str) -> float:
        """
        Calculate maintainer responsiveness score (0-1).
        Based on average time to first PR review.

        Args:
            repo_full_name: Repository full name (owner/repo)

        Returns:
            Responsiveness score (0-1)
        """
        try:
            self.rate_limiter.wait_if_needed(priority=3)
            repo = self.github.get_repo(repo_full_name)
            self.rate_limiter.record_request(priority=3)

            # Get recent closed PRs
            prs = repo.get_pulls(state='closed', sort='updated', direction='desc')

            review_times = []
            for pr in list(prs)[:10]:  # Sample 10 recent PRs
                if pr.created_at and pr.updated_at:
                    time_diff = (pr.updated_at - pr.created_at).total_seconds() / 3600  # hours
                    review_times.append(time_diff)

            if not review_times:
                return 0.5  # Default score

            avg_hours = sum(review_times) / len(review_times)

            # Convert to score: <24h = 1.0, >168h (1 week) = 0
            if avg_hours <= 24:
                score = 1.0
            elif avg_hours >= 168:
                score = 0.0
            else:
                score = 1.0 - ((avg_hours - 24) / 144)

            return max(0.0, min(1.0, score))

        except Exception as e:
            logger.warning(f"Error calculating responsiveness: {e}")
            return 0.5

    def get_commit_activity_score(self, repo_full_name: str) -> float:
        """
        Calculate commit activity score (0-1).
        Based on recent commit frequency.

        Args:
            repo_full_name: Repository full name (owner/repo)

        Returns:
            Activity score (0-1)
        """
        try:
            self.rate_limiter.wait_if_needed(priority=3)
            repo = self.github.get_repo(repo_full_name)
            self.rate_limiter.record_request(priority=3)

            # Get commits from last 30 days
            since = datetime.now() - timedelta(days=30)
            commits = repo.get_commits(since=since)

            commit_count = commits.totalCount

            # Score: 0 commits = 0, 100+ commits = 1.0
            score = min(1.0, commit_count / 100.0)

            return score

        except Exception as e:
            logger.warning(f"Error calculating activity: {e}")
            return 0.5
