"""
Training Data Manager - Manages storage and retrieval of training data
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List
from loguru import logger


class TrainingDataManager:
    """
    Manages storage of training data from successful and failed attempts.
    """

    def __init__(self, config: Dict):
        self.config = config
        self.data_path = Path(config['learning']['training_data_path'])
        self.successes_path = self.data_path / 'successes'
        self.failures_path = self.data_path / 'failures'

        # Create directories
        self.successes_path.mkdir(parents=True, exist_ok=True)
        self.failures_path.mkdir(parents=True, exist_ok=True)

    def save_attempt(self, issue: Dict, context: Dict, solution: Dict,
                    validation_results: Dict, outcome: str, **kwargs):
        """
        Save a solution attempt to training data.

        Args:
            issue: Issue dictionary
            context: Context dictionary
            solution: Solution dictionary
            validation_results: Validation results
            outcome: 'success' or 'failure'
            **kwargs: Additional metadata
        """
        attempt_data = {
            'id': f"{issue['issue_id'].replace('/', '_').replace('#', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            'timestamp': datetime.now().isoformat(),
            'issue': {
                'issue_id': issue['issue_id'],
                'url': issue['url'],
                'title': issue['title'],
                'complexity_tier': issue['complexity_tier'],
                'complexity_score': issue['complexity_score'],
            },
            'context': {
                'files': [f['path'] for f in context.get('relevant_files', [])],
                'total_tokens': context.get('total_context_tokens', 0),
            },
            'solution': {
                'code_changes': solution.get('code_changes', []),
                'explanation': solution.get('analysis', ''),
                'model_confidence': solution.get('confidence', 0.0),
                'attempts': kwargs.get('attempts', 1),
            },
            'validation': validation_results,
            'outcome': outcome,
            'error_log': validation_results.get('error_log'),
            **kwargs
        }

        # Save to appropriate directory
        if outcome == 'success':
            file_path = self.successes_path / f"{attempt_data['id']}.json"
        else:
            file_path = self.failures_path / f"{attempt_data['id']}.json"

        try:
            with open(file_path, 'w') as f:
                json.dump(attempt_data, f, indent=2)
            logger.info(f"Saved {outcome} attempt: {file_path.name}")
        except Exception as e:
            logger.error(f"Failed to save attempt: {e}")

    def load_recent_attempts(self, days: int = 1) -> Dict[str, List[Dict]]:
        """
        Load recent training attempts.

        Args:
            days: Number of days to look back

        Returns:
            Dictionary with 'successes' and 'failures' lists
        """
        cutoff = datetime.now().timestamp() - (days * 86400)

        successes = self._load_attempts_from_dir(self.successes_path, cutoff)
        failures = self._load_attempts_from_dir(self.failures_path, cutoff)

        logger.info(f"Loaded {len(successes)} successes, {len(failures)} failures from last {days} days")

        return {
            'successes': successes,
            'failures': failures
        }

    def _load_attempts_from_dir(self, directory: Path, cutoff_timestamp: float) -> List[Dict]:
        """Load attempts from directory newer than cutoff."""
        attempts = []

        for file_path in directory.glob('*.json'):
            try:
                # Check file modification time
                if file_path.stat().st_mtime < cutoff_timestamp:
                    continue

                with open(file_path, 'r') as f:
                    attempt = json.load(f)
                    attempts.append(attempt)
            except Exception as e:
                logger.warning(f"Failed to load {file_path}: {e}")

        return attempts
