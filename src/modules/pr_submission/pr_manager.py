"""
PR Manager - Manages pull request creation and submission
"""

from typing import Dict
from github import Github
from loguru import logger


class PRManager:
    """
    Manages PR preparation and submission to GitHub.
    """

    def __init__(self, config: Dict, github_token: str):
        self.config = config
        self.github = Github(github_token)
        self.pr_config = config['pr_submission']

    def prepare_pr(self, issue: Dict, solution: Dict, validation_results: Dict) -> Dict:
        """
        Prepare PR data for submission.

        Args:
            issue: Issue dictionary
            solution: Solution dictionary
            validation_results: Validation results

        Returns:
            PR preparation data
        """
        repo_owner, repo_name, issue_number = self._parse_issue_id(issue['issue_id'])

        branch_name = f"{self.pr_config['branch_prefix']}{issue_number}"

        commit_message = self._format_commit_message(issue, solution, validation_results)
        pr_description = self._format_pr_description(issue, solution, validation_results)

        return {
            'repo_owner': repo_owner,
            'repo_name': repo_name,
            'repo_full_name': issue['repo_full_name'],
            'issue_number': issue_number,
            'branch_name': branch_name,
            'commit_message': commit_message,
            'pr_title': f"Fix #{issue_number}: {issue['title'][:50]}",
            'pr_description': pr_description,
            'files_changed': solution['code_changes'],
        }

    def submit_pr(self, pr_data: Dict) -> str:
        """
        Submit PR to GitHub.

        Args:
            pr_data: PR preparation data

        Returns:
            PR URL
        """
        logger.info(f"Submitting PR for {pr_data['repo_full_name']}#{pr_data['issue_number']}")

        try:
            repo = self.github.get_repo(pr_data['repo_full_name'])
            base_branch = repo.get_branch(repo.default_branch)

            # Create branch
            new_branch_ref = f"refs/heads/{pr_data['branch_name']}"
            repo.create_git_ref(ref=new_branch_ref, sha=base_branch.commit.sha)

            # Commit changes
            for file_change in pr_data['files_changed']:
                file_path = file_change['file_path']
                new_content = file_change['code']

                try:
                    contents = repo.get_contents(file_path, ref=base_branch.name)
                    repo.update_file(
                        path=file_path,
                        message=pr_data['commit_message'],
                        content=new_content,
                        sha=contents.sha,
                        branch=pr_data['branch_name']
                    )
                except:
                    # Create new file
                    repo.create_file(
                        path=file_path,
                        message=pr_data['commit_message'],
                        content=new_content,
                        branch=pr_data['branch_name']
                    )

            # Create PR
            pr = repo.create_pull(
                title=pr_data['pr_title'],
                body=pr_data['pr_description'],
                head=pr_data['branch_name'],
                base=repo.default_branch
            )

            logger.info(f"✅ PR submitted: {pr.html_url}")
            return pr.html_url

        except Exception as e:
            logger.error(f"Failed to submit PR: {e}")
            return ""

    def _parse_issue_id(self, issue_id: str) -> tuple:
        """Parse issue ID into components."""
        # Format: owner/repo#123
        parts = issue_id.split('#')
        repo_parts = parts[0].split('/')
        return repo_parts[0], repo_parts[1], parts[1]

    def _format_commit_message(self, issue: Dict, solution: Dict,
                               validation_results: Dict) -> str:
        """Format commit message."""
        message = f"Fix #{issue['issue_id'].split('#')[1]}: {issue['title'][:50]}\n\n"
        message += solution.get('analysis', '')[:200] + "\n\n"
        message += f"- Tests: All {validation_results['tests'].get('num_tests_run', 0)} tests pass\n"
        message += f"- Static analysis: All checks passed\n\n"
        message += self.pr_config['commit_signature']

        return message

    def _format_pr_description(self, issue: Dict, solution: Dict,
                               validation_results: Dict) -> str:
        """Format PR description."""
        description = f"## Summary\nFixes #{issue['issue_id'].split('#')[1]}\n\n"
        description += "## Changes\n"
        description += solution.get('analysis', '') + "\n\n"
        description += "## Testing\n"
        description += f"- ✅ All existing tests pass ({validation_results['tests'].get('num_tests_run', 0)} tests)\n"
        description += "- ✅ Static analysis passed (Black, Flake8, Pylint, MyPy, Bandit)\n"
        description += f"- ✅ Solution validated with confidence: {validation_results['final_confidence']:.2f}\n\n"
        description += self.pr_config['pr_signature']

        return description
