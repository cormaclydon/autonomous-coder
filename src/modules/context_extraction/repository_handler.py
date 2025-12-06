"""
Repository Handler - Manages repository cloning and local file access
"""

import subprocess
from pathlib import Path
from typing import Optional
from loguru import logger


class RepositoryHandler:
    """
    Handles repository cloning and local file operations.
    """

    def __init__(self, config):
        self.config = config
        self.repos_path = Path(config['context_extraction']['repos_path'])
        self.repos_path.mkdir(parents=True, exist_ok=True)

    def clone_repository(self, repo_full_name: str) -> Optional[Path]:
        """
        Clone a repository to local storage.

        Args:
            repo_full_name: Repository full name (owner/repo)

        Returns:
            Path to cloned repository or None if failed
        """
        repo_path = self.repos_path / repo_full_name.replace('/', '_')

        if repo_path.exists():
            logger.info(f"Repository already cloned: {repo_path}")
            return repo_path

        try:
            logger.info(f"Cloning {repo_full_name}...")
            subprocess.run(
                ['git', 'clone', '--depth', '1',
                 f'https://github.com/{repo_full_name}.git',
                 str(repo_path)],
                check=True,
                capture_output=True
            )
            logger.info(f"Successfully cloned to {repo_path}")
            return repo_path

        except subprocess.CalledProcessError as e:
            logger.error(f"Failed to clone {repo_full_name}: {e}")
            return None

    def delete_repository(self, repo_full_name: str):
        """Delete a cloned repository."""
        repo_path = self.repos_path / repo_full_name.replace('/', '_')
        if repo_path.exists():
            import shutil
            shutil.rmtree(repo_path)
            logger.info(f"Deleted repository: {repo_path}")
