"""
Review Queue - Manages human review of PRs
"""

import json
from pathlib import Path
from typing import List, Dict
from loguru import logger


class ReviewQueue:
    """
    Manages queue of PRs awaiting human review.
    """

    def __init__(self, config: Dict):
        self.config = config
        self.queue_file = Path("data/pr_review_queue.json")
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        self.queue = []

    def add_to_queue(self, pr_data: Dict):
        """Add PR to review queue."""
        self.load_queue()

        self.queue.append({
            **pr_data,
            'queued_at': str(Path(__file__).stat().st_mtime),
            'status': 'pending_review'
        })

        self.save_queue()
        logger.info(f"Added PR to review queue: {pr_data.get('pr_title', 'Unknown')}")

    def get_pending_prs(self) -> List[Dict]:
        """Get all pending PRs."""
        self.load_queue()
        return [pr for pr in self.queue if pr.get('status') == 'pending_review']

    def approve_pr(self, pr_id: str):
        """Mark PR as approved."""
        self.load_queue()

        for pr in self.queue:
            if pr.get('id') == pr_id:
                pr['status'] = 'approved'
                break

        self.save_queue()
        logger.info(f"PR approved: {pr_id}")

    def reject_pr(self, pr_id: str, reason: str):
        """Mark PR as rejected."""
        self.load_queue()

        for pr in self.queue:
            if pr.get('id') == pr_id:
                pr['status'] = 'rejected'
                pr['rejection_reason'] = reason
                break

        self.save_queue()
        logger.info(f"PR rejected: {pr_id}, reason: {reason}")

    def save_queue(self):
        """Save queue to disk."""
        try:
            with open(self.queue_file, 'w') as f:
                json.dump(self.queue, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save queue: {e}")

    def load_queue(self):
        """Load queue from disk."""
        try:
            if self.queue_file.exists():
                with open(self.queue_file, 'r') as f:
                    self.queue = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load queue: {e}")
            self.queue = []
