"""
Configuration Loader - Loads and validates configuration
"""

import os
import yaml
from pathlib import Path
from typing import Dict
from loguru import logger


class ConfigLoader:
    """
    Loads configuration from YAML file with environment variable substitution.
    """

    @staticmethod
    def load(config_path: str = "config/config.yaml") -> Dict:
        """
        Load configuration file.

        Args:
            config_path: Path to config file

        Returns:
            Configuration dictionary
        """
        try:
            with open(config_path, 'r') as f:
                config_text = f.read()

            # Substitute environment variables
            config_text = os.path.expandvars(config_text)

            config = yaml.safe_load(config_text)

            logger.info(f"Configuration loaded from {config_path}")
            return config

        except Exception as e:
            logger.error(f"Failed to load configuration: {e}")
            raise

    @staticmethod
    def validate(config: Dict) -> bool:
        """
        Validate configuration.

        Args:
            config: Configuration dictionary

        Returns:
            True if valid
        """
        required_sections = [
            'github',
            'issue_discovery',
            'context_extraction',
            'solution_generation',
            'validation',
            'learning',
            'pr_submission'
        ]

        for section in required_sections:
            if section not in config:
                logger.error(f"Missing required config section: {section}")
                return False

        logger.info("Configuration validation passed")
        return True
