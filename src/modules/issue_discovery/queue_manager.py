"""
Queue Manager - Manages the issue queue and ranking
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
import threading
from loguru import logger


class QueueManager:
    """
    Manages the queue of discovered and ranked issues.
    Thread-safe for concurrent access.
    """

    def __init__(self, config: Dict, complexity_scorer, priority_scorer):
        """
        Initialize Queue Manager.

        Args:
            config: Configuration dictionary
            complexity_scorer: ComplexityScorer instance
            priority_scorer: PriorityScorer instance
        """
        self.config = config
        self.complexity_scorer = complexity_scorer
        self.priority_scorer = priority_scorer
        self.queue = []
        self.queue_file = Path("data/issue_queue.json")
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()  # Thread safety for concurrent access

    def process_and_rank_issues(self, issues: List[Dict]) -> List[Dict]:
        """
        Process and rank a list of issues.

        Args:
            issues: List of raw issue dictionaries

        Returns:
            List of ranked issues with scores
        """
        logger.info(f"Processing and ranking {len(issues)} issues")

        ranked_issues = []

        for issue in issues:
            try:
                # Calculate complexity
                complexity_data = self.complexity_scorer.calculate_complexity(issue)

                # Calculate priority
                priority_data = self.priority_scorer.calculate_priority(issue)

                # Calculate final ranking score
                final_score = self.priority_scorer.calculate_final_score(
                    issue, complexity_data, priority_data
                )

                # Merge all data
                ranked_issue = {
                    **issue,
                    **complexity_data,
                    **priority_data,
                    'final_score': final_score,
                    'processed_at': datetime.now().isoformat(),
                    'status': 'queued',
                }

                ranked_issues.append(ranked_issue)

            except Exception as e:
                logger.error(f"Error processing issue {issue.get('issue_id', 'unknown')}: {e}")
                continue

        # Sort by final score (descending)
        ranked_issues.sort(key=lambda x: x['final_score'], reverse=True)

        logger.info(f"Ranked {len(ranked_issues)} issues successfully")

        return ranked_issues

    def update_queue(self, new_issues: List[Dict]):
        """
        Update the queue with new issues.

        Args:
            new_issues: List of newly discovered and ranked issues
        """
        # Load existing queue
        existing_queue = self.load_queue()

        # Filter out duplicates
        existing_ids = {issue['issue_id'] for issue in existing_queue}
        unique_new_issues = [
            issue for issue in new_issues
            if issue['issue_id'] not in existing_ids
        ]

        logger.info(f"Adding {len(unique_new_issues)} new unique issues to queue")

        # Merge and re-sort
        self.queue = existing_queue + unique_new_issues
        self.queue.sort(key=lambda x: x['final_score'], reverse=True)

        # Limit queue size
        max_size = self.config['issue_discovery']['queue_size']
        self.queue = self.queue[:max_size]

        # Save updated queue
        self.save_queue()

        logger.info(f"Queue updated. Total issues: {len(self.queue)}")

    def get_next_issue(self, complexity_tier: Optional[int] = None) -> Optional[Dict]:
        """
        Get the next issue from the queue (thread-safe).
        Automatically marks the issue as 'processing' before returning.

        Args:
            complexity_tier: Optional filter by complexity tier (1, 2, or 3)

        Returns:
            Next issue or None if queue is empty
        """
        with self._lock:
            self.load_queue()

            if not self.queue:
                logger.warning("Queue is empty")
                return None

            # Filter by tier if specified
            if complexity_tier:
                available_issues = [
                    issue for issue in self.queue
                    if issue['complexity_tier'] == complexity_tier and issue['status'] == 'queued'
                ]
            else:
                available_issues = [
                    issue for issue in self.queue
                    if issue['status'] == 'queued'
                ]

            if not available_issues:
                logger.warning(f"No available issues for tier {complexity_tier}")
                return None

            # Get highest-ranked available issue
            next_issue = available_issues[0]

            # Atomically mark as processing before returning (prevents race condition)
            next_issue['status'] = 'processing'
            next_issue['status_updated_at'] = datetime.now().isoformat()
            self.save_queue()

            logger.info(f"Assigned issue {next_issue['issue_id']} to worker (status: processing)")

            # Return highest-ranked available issue
            return next_issue

    def mark_issue_status(self, issue_id: str, status: str, metadata: Optional[Dict] = None):
        """
        Mark an issue with a new status (thread-safe).

        Args:
            issue_id: Issue ID (e.g., "owner/repo#123")
            status: New status (queued, processing, success, failed, skipped)
            metadata: Optional additional metadata
        """
        with self._lock:
            self.load_queue()

            for issue in self.queue:
                if issue['issue_id'] == issue_id:
                    issue['status'] = status
                    issue['status_updated_at'] = datetime.now().isoformat()

                    if metadata:
                        issue['metadata'] = {**issue.get('metadata', {}), **metadata}

                    logger.info(f"Issue {issue_id} status updated to: {status}")
                    break

            self.save_queue()

    def remove_issue(self, issue_id: str):
        """
        Remove an issue from the queue.

        Args:
            issue_id: Issue ID to remove
        """
        self.load_queue()

        original_len = len(self.queue)
        self.queue = [issue for issue in self.queue if issue['issue_id'] != issue_id]

        if len(self.queue) < original_len:
            logger.info(f"Removed issue {issue_id} from queue")
            self.save_queue()

    def get_queue_stats(self) -> Dict:
        """
        Get statistics about the current queue.

        Returns:
            Dictionary with queue statistics
        """
        self.load_queue()

        if not self.queue:
            return {
                'total': 0,
                'by_tier': {},
                'by_status': {},
                'avg_complexity': 0,
                'avg_priority': 0,
            }

        by_tier = {}
        by_status = {}

        for issue in self.queue:
            tier = issue['complexity_tier']
            by_tier[tier] = by_tier.get(tier, 0) + 1

            status = issue['status']
            by_status[status] = by_status.get(status, 0) + 1

        avg_complexity = sum(issue['complexity_score'] for issue in self.queue) / len(self.queue)
        avg_priority = sum(issue['priority_score'] for issue in self.queue) / len(self.queue)

        return {
            'total': len(self.queue),
            'by_tier': by_tier,
            'by_status': by_status,
            'avg_complexity': avg_complexity,
            'avg_priority': avg_priority,
        }

    def save_queue(self):
        """Save queue to disk."""
        try:
            with open(self.queue_file, 'w') as f:
                json.dump(self.queue, f, indent=2)
            logger.debug(f"Queue saved to {self.queue_file}")
        except Exception as e:
            logger.error(f"Error saving queue: {e}")

    def load_queue(self) -> List[Dict]:
        """
        Load queue from disk.

        Returns:
            List of issues in queue
        """
        try:
            if self.queue_file.exists():
                with open(self.queue_file, 'r') as f:
                    self.queue = json.load(f)
                logger.debug(f"Loaded {len(self.queue)} issues from queue")
            else:
                self.queue = []
        except Exception as e:
            logger.error(f"Error loading queue: {e}")
            self.queue = []

        return self.queue

    def export_queue(self, output_file: Path):
        """
        Export queue to a file.

        Args:
            output_file: Path to output file
        """
        self.load_queue()

        try:
            with open(output_file, 'w') as f:
                json.dump(self.queue, f, indent=2)
            logger.info(f"Queue exported to {output_file}")
        except Exception as e:
            logger.error(f"Error exporting queue: {e}")

    def import_queue(self, input_file: Path):
        """
        Import queue from a file.

        Args:
            input_file: Path to input file
        """
        try:
            with open(input_file, 'r') as f:
                imported_queue = json.load(f)

            self.update_queue(imported_queue)
            logger.info(f"Queue imported from {input_file}")
        except Exception as e:
            logger.error(f"Error importing queue: {e}")
