"""
Model Manager - Manages Ollama model selection and inference

Switched from Hugging Face CodeLlama to Ollama for:
- Local deployment (no cloud APIs)
- Faster startup (no model loading into RAM)
- Tier-based model selection (different models for different complexities)
- Easy model switching and updates
"""

from typing import Dict, Optional
from loguru import logger
from .ollama_client import OllamaClient, TierBasedModelSelector


class ModelManager:
    """
    Manages Ollama model selection and inference with tier-based routing.

    Replaces the original Hugging Face implementation with Ollama API calls.
    """

    def __init__(self, config: Dict):
        """
        Initialize Ollama Model Manager.

        Args:
            config: Configuration dictionary with Ollama settings
        """
        self.config = config
        self.generation_config = config['solution_generation']['generation']
        self.ollama_config = config['solution_generation']['ollama']

        # Initialize Ollama client
        self.client = OllamaClient(
            base_url=self.ollama_config['base_url'],
            timeout=self.ollama_config['timeout']
        )

        # Initialize tier-based model selector
        self.model_selector = TierBasedModelSelector(config, self.client)

        # Current issue complexity tier (set per issue)
        self.current_tier = 1

        logger.info("Initialized Ollama Model Manager")

    def load_model(self):
        """
        Check Ollama availability and ensure primary models are available.

        Unlike Hugging Face, Ollama handles model loading automatically.
        This method just verifies connectivity and pulls required models if needed.
        """
        try:
            # Check if Ollama server is running
            if not self.client.is_available():
                logger.error("Ollama server is not running!")
                logger.error("Please start Ollama: 'ollama serve'")
                return False

            logger.info("Ollama server is available")

            # List available models
            available = self.client.list_models()
            logger.info(f"Available models: {', '.join(available) if available else 'None'}")

            # Ensure primary tier-1 model is available
            tier_1_model = self.config['solution_generation']['models']['tier_1']['primary']
            if tier_1_model not in available:
                logger.warning(f"Primary model {tier_1_model} not found")
                logger.info(f"Pulling {tier_1_model}... (this may take a few minutes)")
                success = self.client.pull_model(tier_1_model)
                if not success:
                    logger.error(f"Failed to pull {tier_1_model}")
                    return False

            logger.info("Model manager ready")
            return True

        except Exception as e:
            logger.error(f"Failed to initialize Ollama: {e}")
            return False

    def set_complexity_tier(self, tier: int):
        """
        Set the complexity tier for the current issue.

        This determines which model will be used for generation.

        Args:
            tier: Complexity tier (1, 2, or 3)
        """
        self.current_tier = max(1, min(3, tier))
        logger.debug(f"Set complexity tier to {self.current_tier}")

    def generate(self, prompt: str, tier: Optional[int] = None) -> str:
        """
        Generate solution from prompt using tier-appropriate model.

        Args:
            prompt: Input prompt
            tier: Optional complexity tier override (uses current_tier if not specified)

        Returns:
            Generated text
        """
        try:
            # Determine which tier to use
            generation_tier = tier if tier is not None else self.current_tier

            # Select appropriate model
            model = self.model_selector.select_model(generation_tier)
            logger.info(f"Generating with {model} (tier {generation_tier})")

            # Ensure model is available (pull if needed)
            if not self.model_selector.ensure_model_available(model):
                logger.error(f"Model {model} not available")
                return ""

            # Build system message for code generation
            system_message = (
                "You are a code generation AI specialized in fixing GitHub issues. "
                "Generate clean, working code following the repository's style. "
                "Always include detailed analysis and confidence scores."
            )

            # Generate using Ollama
            generated_text = self.client.generate(
                model=model,
                prompt=prompt,
                system=system_message,
                temperature=self.generation_config['temperature'],
                max_tokens=self.generation_config['max_tokens'],
                stop=self.generation_config.get('stop'),
                top_p=self.generation_config.get('top_p', 0.9),
                top_k=self.generation_config.get('top_k', 40),
                repeat_penalty=self.generation_config.get('repeat_penalty', 1.1)
            )

            logger.info(f"Generated {len(generated_text)} characters")
            return generated_text

        except Exception as e:
            logger.error(f"Generation failed: {e}")
            return ""

    def generate_with_chat(
        self,
        messages: list[Dict[str, str]],
        tier: Optional[int] = None
    ) -> str:
        """
        Generate using chat completion format (alternative to raw prompts).

        Useful for multi-turn conversations or structured prompts.

        Args:
            messages: List of message dicts with 'role' and 'content'
            tier: Optional complexity tier override

        Returns:
            Generated text
        """
        try:
            generation_tier = tier if tier is not None else self.current_tier
            model = self.model_selector.select_model(generation_tier)

            logger.info(f"Generating (chat) with {model} (tier {generation_tier})")

            # Ensure model is available
            if not self.model_selector.ensure_model_available(model):
                logger.error(f"Model {model} not available")
                return ""

            # Generate using chat API
            response = self.client.chat(
                model=model,
                messages=messages,
                temperature=self.generation_config['temperature'],
                max_tokens=self.generation_config['max_tokens']
            )

            logger.info(f"Generated {len(response)} characters (chat)")
            return response

        except Exception as e:
            logger.error(f"Chat generation failed: {e}")
            return ""

    def unload_model(self):
        """
        Unload model to free memory.

        With Ollama, this is a no-op since Ollama manages model lifecycle.
        Models are automatically unloaded when not in use.
        """
        logger.debug("Model unload requested (no-op for Ollama)")
        pass

    def get_available_models(self) -> list[str]:
        """
        Get list of models available in Ollama.

        Returns:
            List of model names
        """
        return self.client.list_models()

    def pull_model(self, model_name: str) -> bool:
        """
        Pull a specific model from Ollama registry.

        Args:
            model_name: Model name (e.g., 'qwen2.5-coder:14b')

        Returns:
            True if successful
        """
        logger.info(f"Pulling model: {model_name}")
        return self.client.pull_model(model_name)

    def is_ready(self) -> bool:
        """
        Check if the model manager is ready to generate.

        Returns:
            True if Ollama is available and at least one model is loaded
        """
        if not self.client.is_available():
            return False

        available = self.client.list_models()
        return len(available) > 0
