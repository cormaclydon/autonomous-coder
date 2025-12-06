"""
Docker Tester - Runs tests in isolated Docker containers
"""

import warnings
from typing import Dict
from loguru import logger

# Suppress Docker credential warnings on Windows
warnings.filterwarnings('ignore', message='.*docker-credential-desktop.*')
warnings.filterwarnings('ignore', category=UserWarning, module='docker.credentials.store')


class DockerTester:
    """
    Runs repository tests in isolated Docker containers.
    """

    def __init__(self, config: Dict):
        self.config = config
        self.docker_config = config['validation']['docker']

    def run_tests(self, repo_path: str, solution_files: list) -> Dict:
        """
        Run tests in Docker container.

        Args:
            repo_path: Path to repository
            solution_files: List of solution file paths

        Returns:
            Test results dictionary
        """
        if not self.docker_config['enabled']:
            logger.warning("Docker testing disabled, skipping")
            return {'passed': True, 'output': 'Docker disabled', 'num_tests_run': 0}

        try:
            import docker
            import os
            import json
            import tempfile
            from pathlib import Path

            # Create Docker client without credential store to avoid docker-credential-desktop error
            # We don't need authentication for building local images
            import platform

            # Create temp config first
            temp_dir = Path(tempfile.mkdtemp())
            docker_config = {
                "auths": {},
                "credsStore": "",
                "credHelpers": {}
            }
            config_path = temp_dir / "config.json"
            with open(config_path, 'w') as f:
                json.dump(docker_config, f)

            # Set environment variable BEFORE importing/using docker
            os.environ['DOCKER_CONFIG'] = str(temp_dir)

            # Now create client - it should use our temp config
            client = docker.from_env()

            # Build Dockerfile content
            dockerfile_content = self._build_dockerfile(repo_path)

            # Build image
            logger.info("Building test Docker image...")
            # Create valid Docker tag from repo path (only repo name, lowercase, alphanumeric)
            import re
            from pathlib import Path
            repo_name = Path(repo_path).name  # Get just the directory name
            safe_tag = re.sub(r'[^a-z0-9_.-]', '_', repo_name.lower())  # Sanitize
            docker_tag = f"test-{safe_tag}"

            image, logs = client.images.build(
                path=repo_path,
                dockerfile=dockerfile_content,
                tag=docker_tag
            )

            # Run tests
            logger.info("Running tests in container...")
            container = client.containers.run(
                image=image.id,
                command="pytest -v --tb=short",
                remove=True,
                stdout=True,
                stderr=True
            )

            output = container.decode('utf-8')
            passed = "failed" not in output.lower()

            return {
                'passed': passed,
                'output': output,
                'num_tests_run': self._parse_test_count(output)
            }

        except Exception as e:
            logger.error(f"Docker testing failed: {e}")
            return {'passed': False, 'output': str(e), 'num_tests_run': 0}

    def _build_dockerfile(self, repo_path: str) -> str:
        """Build Dockerfile content."""
        base_image = self.docker_config['base_image']

        return f"""
FROM {base_image}

WORKDIR /repo

COPY {repo_path} /repo

RUN pip install -r requirements.txt || true
RUN pip install pytest pytest-cov

CMD ["pytest", "-v", "--cov"]
"""

    def _parse_test_count(self, output: str) -> int:
        """Parse number of tests run from output."""
        import re
        match = re.search(r'(\d+) passed', output)
        if match:
            return int(match.group(1))
        return 0
