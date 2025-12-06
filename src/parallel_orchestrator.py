"""
Parallel Orchestrator - Process multiple issues concurrently across different repos

This enhancement adds true parallel processing to CXLLM.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import List, Dict, Optional
from loguru import logger


class ParallelOrchestrator:
    """
    Orchestrates parallel processing of multiple issues across different repositories.

    Features:
    - Process N issues concurrently (configurable)
    - One issue per repository at a time (avoid conflicts)
    - Automatic load balancing
    - Error isolation (one failure doesn't crash others)
    """

    def __init__(self, cxllm_instance, max_concurrent: int = 5):
        """
        Initialize Parallel Orchestrator.

        Args:
            cxllm_instance: Main CXLLM instance
            max_concurrent: Maximum concurrent issues to process
        """
        self.cxllm = cxllm_instance
        self.max_concurrent = max_concurrent
        self.active_repos = set()  # Track which repos are being worked on
        self.executor = ThreadPoolExecutor(max_workers=max_concurrent)

    def run_parallel_autonomous(self, duration_hours: int = 8):
        """
        Run autonomous mode with parallel issue processing.

        Args:
            duration_hours: Hours to run autonomously
        """
        from datetime import timedelta

        logger.info(f"Starting PARALLEL autonomous mode for {duration_hours} hours")
        logger.info(f"Max concurrent issues: {self.max_concurrent}")

        start_time = datetime.now()
        end_time = start_time + timedelta(hours=duration_hours)

        # Load model once (shared across all threads)
        logger.info("Loading CodeLlama model...")
        self.cxllm.model_manager.load_model()

        iteration = 0

        while datetime.now() < end_time:
            iteration += 1
            logger.info(f"\n{'='*60}")
            logger.info(f"Parallel Iteration {iteration} - {datetime.now()}")
            logger.info(f"{'='*60}\n")

            try:
                # Step 1: Discover new issues
                logger.info("Step 1: Discovering new issues...")
                new_issues = self.cxllm.issue_discoverer.discover_issues(target_count=20)

                if new_issues:
                    ranked_issues = self.cxllm.queue_manager.process_and_rank_issues(new_issues)
                    self.cxllm.queue_manager.update_queue(ranked_issues)

                # Step 2: Get next batch of issues (different repos)
                logger.info(f"Step 2: Getting next {self.max_concurrent} issues from queue...")
                issue_batch = self._get_next_issue_batch()

                if not issue_batch:
                    logger.info("No issues available, waiting...")
                    import time
                    time.sleep(300)  # Wait 5 minutes
                    continue

                logger.info(f"Processing {len(issue_batch)} issues in parallel:")
                for issue in issue_batch:
                    logger.info(f"  - {issue['issue_id']} (Tier {issue['complexity_tier']})")

                # Step 3: Process issues in parallel
                futures = []
                for issue in issue_batch:
                    future = self.executor.submit(self._process_single_issue, issue)
                    futures.append((future, issue['issue_id']))

                # Step 4: Wait for all to complete
                for future, issue_id in futures:
                    try:
                        result = future.result(timeout=3600)  # 1 hour timeout per issue
                        logger.info(f"✅ Completed: {issue_id} - {result['status']}")
                    except Exception as e:
                        logger.error(f"❌ Failed: {issue_id} - {e}")
                        self._mark_issue_failed(issue_id, str(e))

                # Remove completed repos from active set
                self.active_repos.clear()

            except Exception as e:
                logger.error(f"Error in parallel iteration {iteration}: {e}")
                import traceback
                traceback.print_exc()

            # Check if we should continue
            remaining = (end_time - datetime.now()).total_seconds()
            logger.info(f"Remaining time: {remaining/3600:.1f} hours")

        logger.info("Parallel autonomous mode completed")
        self.executor.shutdown(wait=True)
        self.cxllm.model_manager.unload_model()

    def _get_next_issue_batch(self) -> List[Dict]:
        """
        Get next batch of issues ensuring one per repository.

        Returns:
            List of issues to process in parallel
        """
        self.cxllm.queue_manager.load_queue()
        available_issues = [
            issue for issue in self.cxllm.queue_manager.queue
            if issue['status'] == 'queued'
        ]

        # Select issues from different repos
        batch = []
        seen_repos = set()

        for issue in available_issues:
            repo = issue['repo_full_name']

            # Skip if repo is already being processed or in batch
            if repo in self.active_repos or repo in seen_repos:
                continue

            batch.append(issue)
            seen_repos.add(repo)
            self.active_repos.add(repo)

            if len(batch) >= self.max_concurrent:
                break

        return batch

    def _process_single_issue(self, issue: Dict) -> Dict:
        """
        Process a single issue (runs in thread).

        Args:
            issue: Issue dictionary

        Returns:
            Result dictionary with status
        """
        issue_id = issue['issue_id']
        logger.info(f"[{issue_id}] Starting processing...")

        try:
            # Mark as processing
            self.cxllm.queue_manager.mark_issue_status(issue_id, 'processing')

            # Extract context
            logger.info(f"[{issue_id}] Extracting context...")
            context = self.cxllm.context_extractor.extract_context(issue)

            # Generate solution
            logger.info(f"[{issue_id}] Generating solution...")
            solution = self.cxllm.solution_generator.generate_solution(issue, context)

            # Validate solution (with refinement)
            logger.info(f"[{issue_id}] Validating solution...")
            validation_results, final_solution = self.cxllm._validate_with_refinement(
                issue, context, solution
            )

            # Handle results
            if validation_results['passed']:
                logger.info(f"[{issue_id}] ✅ SUCCESS")
                self.cxllm._handle_success(issue, context, final_solution, validation_results)
                return {'status': 'success', 'issue_id': issue_id}
            else:
                logger.warning(f"[{issue_id}] ❌ FAILED")
                self.cxllm._handle_failure(issue, context, final_solution, validation_results)
                return {'status': 'failed', 'issue_id': issue_id}

        except Exception as e:
            logger.error(f"[{issue_id}] Exception: {e}")
            self.cxllm.queue_manager.mark_issue_status(issue_id, 'error')
            return {'status': 'error', 'issue_id': issue_id, 'error': str(e)}

        finally:
            # Remove from active repos
            if issue['repo_full_name'] in self.active_repos:
                self.active_repos.remove(issue['repo_full_name'])

    def _mark_issue_failed(self, issue_id: str, error: str):
        """Mark issue as failed due to error."""
        self.cxllm.queue_manager.mark_issue_status(
            issue_id,
            'error',
            metadata={'error': error}
        )

    def get_stats(self) -> Dict:
        """Get parallel processing statistics."""
        return {
            'active_repos': len(self.active_repos),
            'max_concurrent': self.max_concurrent,
            'repos_being_processed': list(self.active_repos),
        }


# Add to main.py for easy usage
def run_parallel_mode(config_path: str = "config/config.yaml", duration_hours: int = 8):
    """
    Convenience function to run parallel mode.

    Args:
        config_path: Path to configuration file
        duration_hours: Hours to run autonomously
    """
    from main import CXLLM

    # Initialize CXLLM
    cxllm = CXLLM(config_path=config_path)

    # Get max concurrent from config
    max_concurrent = cxllm.config['system']['concurrent_issues']

    # Create parallel orchestrator
    orchestrator = ParallelOrchestrator(cxllm, max_concurrent=max_concurrent)

    # Run in parallel mode
    orchestrator.run_parallel_autonomous(duration_hours=duration_hours)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="CXLLM - Parallel Autonomous Mode")
    parser.add_argument('--duration', type=int, default=8, help='Duration in hours')
    parser.add_argument('--concurrent', type=int, default=5, help='Max concurrent issues')
    parser.add_argument('--config', default='config/config.yaml', help='Config file path')

    args = parser.parse_args()

    run_parallel_mode(
        config_path=args.config,
        duration_hours=args.duration
    )
