"""
CXLLM - Main Orchestration System

Autonomous GitHub Contributor that discovers issues, solves them,
validates solutions, and submits PRs.
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from loguru import logger

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from utils.config_loader import ConfigLoader

# Configure logging to file
def setup_logging():
    """Configure loguru to write to both console and file."""
    log_dir = Path("c:/Users/darkt/cxllm/logs/system_logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    # Create daily log file
    log_file = log_dir / f"cxllm_{datetime.now().strftime('%Y%m%d')}.log"

    # Remove default handler
    logger.remove()

    # Add console handler with colors
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level="INFO",
        colorize=True
    )

    # Add file handler
    logger.add(
        log_file,
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
        level="DEBUG",
        rotation="500 MB",
        retention="30 days",
        compression="zip"
    )

    logger.info(f"Logging initialized. Log file: {log_file}")

# Setup logging on import
setup_logging()

# Import all modules
from modules.issue_discovery import IssueDiscoverer, ComplexityScorer, PriorityScorer, QueueManager
from modules.context_extraction import ContextExtractor, RepositoryHandler, VectorEmbeddings
from modules.solution_generation import ModelManager, PromptBuilder, SolutionGenerator
from modules.validation import StaticAnalyzer, DockerTester, Validator
from modules.learning import TrainingDataManager, Retrainer
from modules.pr_submission import PRManager, ReviewQueue


class CXLLM:
    """
    Main orchestration system for autonomous GitHub contributions.
    """

    def __init__(self, config_path: str = "config/config.yaml"):
        """
        Initialize CXLLM system.

        Args:
            config_path: Path to configuration file
        """
        logger.info("Initializing CXLLM system...")

        # Load configuration
        self.config = ConfigLoader.load(config_path)
        ConfigLoader.validate(self.config)

        # Get GitHub token (from environment or config)
        self.github_token = os.getenv('GITHUB_TOKEN')
        if not self.github_token:
            # Fall back to config.yaml token
            config_token = self.config.get('github', {}).get('token', '')
            # Remove ${} wrapper if present
            if config_token.startswith('${') and config_token.endswith('}'):
                config_token = config_token[2:-1]
            if config_token and config_token != 'your_github_token_here':
                self.github_token = config_token
                logger.info("Using GitHub token from config.yaml")
            else:
                logger.error("GITHUB_TOKEN not found in environment or config.yaml")
                sys.exit(1)

        # Initialize Module 1: Issue Discovery
        logger.info("Initializing Module 1: Issue Discovery...")
        self.issue_discoverer = IssueDiscoverer(self.config, self.github_token)
        self.complexity_scorer = ComplexityScorer(self.config)
        self.priority_scorer = PriorityScorer(self.config, self.issue_discoverer)
        self.queue_manager = QueueManager(self.config, self.complexity_scorer, self.priority_scorer)

        # Initialize Module 2: Context Extraction
        logger.info("Initializing Module 2: Context Extraction...")
        self.context_extractor = ContextExtractor(self.config, self.github_token)
        self.repo_handler = RepositoryHandler(self.config)
        self.vector_embeddings = VectorEmbeddings(self.config)

        # Initialize Module 3: Solution Generation
        logger.info("Initializing Module 3: Solution Generation...")
        self.model_manager = ModelManager(self.config)
        self.prompt_builder = PromptBuilder()
        self.solution_generator = SolutionGenerator(self.config, self.model_manager, self.prompt_builder)

        # Initialize Module 4: Validation
        logger.info("Initializing Module 4: Validation...")
        self.static_analyzer = StaticAnalyzer(self.config)
        self.docker_tester = DockerTester(self.config)
        self.validator = Validator(self.config, self.static_analyzer, self.docker_tester)

        # Initialize Module 5: Learning
        logger.info("Initializing Module 5: Learning...")
        self.training_data_manager = TrainingDataManager(self.config)
        self.retrainer = Retrainer(self.config)

        # Initialize Module 6: PR Submission
        logger.info("Initializing Module 6: PR Submission...")
        self.pr_manager = PRManager(self.config, self.github_token)
        self.review_queue = ReviewQueue(self.config)

        logger.info("✅ CXLLM system initialized successfully")

    def _process_single_issue(self, issue_id_for_logging: str):
        """
        Process a single issue from queue to completion.

        Args:
            issue_id_for_logging: String identifier for logging (e.g., "thread-1")

        Returns:
            Dict with processing results
        """
        thread_id = threading.current_thread().name

        try:
            # Step 2: Get next issue from queue (with tier fallback)
            logger.info(f"[{thread_id}] Getting next issue from queue...")
            issue = None

            # Try tier 1 first, then fallback to tier 2, then tier 3
            for tier in [1, 2, 3]:
                issue = self.queue_manager.get_next_issue(complexity_tier=tier)
                if issue:
                    logger.info(f"[{thread_id}] Found tier {tier} issue: {issue['issue_id']}")
                    break

            # If still no issue, try without tier filter
            if not issue:
                issue = self.queue_manager.get_next_issue()

            if not issue:
                logger.info(f"[{thread_id}] No issues available in queue")
                return {'status': 'no_issue'}

            # Issue is now automatically marked as 'processing' by get_next_issue()

            # Step 3: Extract context
            logger.info(f"[{thread_id}] Step 3: Extracting context for {issue['issue_id']}...")
            context = self.context_extractor.extract_context(issue)

            # Step 4: Generate solution
            logger.info(f"[{thread_id}] Step 4: Generating solution for {issue['issue_id']}...")
            solution = self.solution_generator.generate_solution(issue, context)

            # Step 5: Validate solution (with refinement if needed)
            logger.info(f"[{thread_id}] Step 5: Validating solution for {issue['issue_id']}...")
            validation_results, final_solution = self._validate_with_refinement(
                issue, context, solution
            )

            # Step 6: Handle results
            if validation_results['passed']:
                self._handle_success(issue, context, final_solution, validation_results)
                return {'status': 'success', 'issue_id': issue['issue_id']}
            else:
                self._handle_failure(issue, context, final_solution, validation_results)
                return {'status': 'failure', 'issue_id': issue['issue_id']}

        except Exception as e:
            logger.error(f"[{thread_id}] Error processing issue: {e}")
            import traceback
            traceback.print_exc()
            return {'status': 'error', 'error': str(e)}

    def run_autonomous(self, duration_hours: int = 8):
        """
        Run autonomous mode with concurrent issue processing.

        Args:
            duration_hours: Hours to run autonomously
        """
        concurrent_issues = self.config['system'].get('concurrent_issues', 5)
        logger.info(f"Starting autonomous mode for {duration_hours} hours")
        logger.info(f"Processing up to {concurrent_issues} issues concurrently")

        start_time = datetime.now()
        end_time = start_time + timedelta(hours=duration_hours)

        # Load model
        logger.info("Loading model...")
        self.model_manager.load_model()

        iteration = 0

        with ThreadPoolExecutor(max_workers=concurrent_issues, thread_name_prefix="Worker") as executor:
            while datetime.now() < end_time:
                iteration += 1
                logger.info(f"\n{'='*60}")
                logger.info(f"Iteration {iteration} - {datetime.now()}")
                logger.info(f"{'='*60}\n")

                try:
                    # Step 1: Discover new issues
                    logger.info("Step 1: Discovering new issues...")
                    new_issues = self.issue_discoverer.discover_issues(target_count=10)

                    if new_issues:
                        ranked_issues = self.queue_manager.process_and_rank_issues(new_issues)
                        self.queue_manager.update_queue(ranked_issues)

                    # Step 2: Launch concurrent workers to process issues
                    logger.info(f"Step 2: Launching {concurrent_issues} concurrent workers...")

                    futures = []
                    for i in range(concurrent_issues):
                        future = executor.submit(self._process_single_issue, f"worker-{i}")
                        futures.append(future)

                    # Wait for all workers to complete and collect results
                    results = []
                    for future in as_completed(futures):
                        try:
                            result = future.result()
                            results.append(result)

                            if result['status'] == 'success':
                                logger.info(f"Worker completed: SUCCESS - {result.get('issue_id')}")
                            elif result['status'] == 'failure':
                                logger.info(f"Worker completed: FAILURE - {result.get('issue_id')}")
                            elif result['status'] == 'no_issue':
                                logger.debug("Worker completed: No issue available")
                            else:
                                logger.warning(f"Worker completed: {result['status']}")
                        except Exception as e:
                            logger.error(f"Worker exception: {e}")

                    # Check if any issues were processed
                    processed = sum(1 for r in results if r['status'] in ['success', 'failure'])
                    if processed == 0:
                        logger.info("No issues available, waiting...")
                        time.sleep(60)  # Wait 1 minute (reduced from 5 for concurrent mode)

                except Exception as e:
                    logger.error(f"Error in iteration {iteration}: {e}")
                    import traceback
                    traceback.print_exc()

                # Check if we should continue
                remaining = (end_time - datetime.now()).total_seconds()
                logger.info(f"Remaining time: {remaining/3600:.1f} hours")

        logger.info("Autonomous mode completed")
        self.model_manager.unload_model()

    def _validate_with_refinement(self, issue, context, solution):
        """
        Validate solution with iterative refinement if needed.

        Returns:
            (validation_results, final_solution)
        """
        # Get tier-based max attempts, with fallback to default
        tier = issue.get('complexity_tier', 1)
        refinement_config = self.config['solution_generation'].get('refinement_attempts_by_tier', {})
        max_attempts = refinement_config.get(f'tier_{tier}',
                                             self.config['solution_generation']['max_refinement_attempts'])

        logger.info(f"Issue tier {tier}: Allowing up to {max_attempts} refinement attempts")

        for attempt in range(max_attempts):
            logger.info(f"Validation attempt {attempt + 1}/{max_attempts}")

            # Get repo path (clone if needed)
            if context.get('repo_path'):
                repo_path = context['repo_path']
            else:
                repo_path = self.repo_handler.clone_repository(issue['repo_full_name'])

            if not repo_path:
                logger.error("Failed to get repository")
                return {'passed': False, 'error_log': 'Failed to clone repository'}, solution

            # Validate
            validation_results = self.validator.validate_solution(issue, solution, repo_path)

            if validation_results['passed']:
                logger.info("✅ Validation passed!")
                return validation_results, solution

            # Refine if failed
            if attempt < max_attempts - 1:
                logger.info(f"Validation failed, refining solution (attempt {attempt + 2})...")
                error_log = validation_results.get('error_log', '')
                solution = self.solution_generator.refine_solution(
                    issue, context, solution, error_log, attempt + 1
                )

                if not solution:
                    break

        # All attempts failed
        return validation_results, solution

    def _handle_success(self, issue, context, solution, validation_results):
        """Handle successful solution."""
        logger.info(f"✅ SUCCESS: {issue['issue_id']}")

        # Save to training data
        self.training_data_manager.save_attempt(
            issue, context, solution, validation_results, outcome='success'
        )

        # Check if should submit PR
        if self.validator.should_submit_pr(validation_results, issue):
            # Prepare PR
            pr_data = self.pr_manager.prepare_pr(issue, solution, validation_results)

            # Check if human review is enabled
            if self.config['pr_submission']['human_review']['enabled']:
                logger.info("Adding to human review queue...")
                self.review_queue.add_to_queue(pr_data)
            else:
                # Auto-submit
                pr_url = self.pr_manager.submit_pr(pr_data)
                logger.info(f"PR submitted: {pr_url}")

        # Mark as success
        self.queue_manager.mark_issue_status(issue['issue_id'], 'success')

    def _handle_failure(self, issue, context, solution, validation_results):
        """Handle failed solution."""
        logger.warning(f"❌ FAILURE: {issue['issue_id']}")

        # Save to training data
        self.training_data_manager.save_attempt(
            issue, context, solution, validation_results, outcome='failure'
        )

        # Mark as failed
        self.queue_manager.mark_issue_status(issue['issue_id'], 'failed')

    def run_retraining(self):
        """Run retraining cycle."""
        logger.info("Starting retraining cycle...")

        # Load recent training data
        training_data = self.training_data_manager.load_recent_attempts(days=1)

        successes = training_data['successes']
        failures = training_data['failures']

        total_examples = len(successes) + len(failures)

        if self.retrainer.should_retrain(total_examples):
            logger.info(f"Retraining with {total_examples} new examples...")
            self.retrainer.retrain(training_data)
        else:
            logger.info(f"Insufficient new examples ({total_examples}), skipping retraining")

        logger.info("Retraining cycle complete")

    def show_stats(self):
        """Show system statistics."""
        logger.info("\n" + "="*60)
        logger.info("CXLLM STATISTICS")
        logger.info("="*60)

        # Queue stats
        queue_stats = self.queue_manager.get_queue_stats()
        logger.info(f"\nIssue Queue:")
        logger.info(f"  Total issues: {queue_stats['total']}")
        logger.info(f"  By tier: {queue_stats['by_tier']}")
        logger.info(f"  By status: {queue_stats['by_status']}")

        # Review queue stats
        pending_prs = self.review_queue.get_pending_prs()
        logger.info(f"\nPR Review Queue:")
        logger.info(f"  Pending reviews: {len(pending_prs)}")

        logger.info("="*60 + "\n")


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="CXLLM - Autonomous GitHub Contributor")
    parser.add_argument('--mode', choices=['autonomous', 'manual', 'review', 'train', 'stats'],
                       default='autonomous', help='Operation mode')
    parser.add_argument('--duration', type=int, default=8, help='Duration in hours (autonomous mode)')
    parser.add_argument('--issue', help='Specific issue URL (manual mode)')
    parser.add_argument('--config', default='config/config.yaml', help='Config file path')

    args = parser.parse_args()

    # Initialize system
    cxllm = CXLLM(config_path=args.config)

    # Run based on mode
    if args.mode == 'autonomous':
        cxllm.run_autonomous(duration_hours=args.duration)
    elif args.mode == 'stats':
        cxllm.show_stats()
    elif args.mode == 'train':
        cxllm.run_retraining()
    elif args.mode == 'review':
        pending = cxllm.review_queue.get_pending_prs()
        logger.info(f"Pending PRs for review: {len(pending)}")
        for pr in pending:
            logger.info(f"  - {pr.get('pr_title', 'Unknown')}")
    else:
        logger.error(f"Mode '{args.mode}' not fully implemented yet")


if __name__ == "__main__":
    main()
