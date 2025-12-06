"""
Ollama Client for Local LLM Integration

Provides API interface to Ollama for code generation with:
- Multi-model support (tier-based selection)
- Streaming and non-streaming generation
- Error handling and fallback models
- Token counting and context management
"""

import requests
import json
from typing import Dict, List, Optional, Generator, Any
from dataclasses import dataclass
from loguru import logger


@dataclass
class ModelConfig:
    """Configuration for an Ollama model"""
    name: str
    max_context: int = 8192
    temperature: float = 0.7
    top_p: float = 0.9
    timeout: int = 120


class OllamaClient:
    """Client for communicating with Ollama API"""

    def __init__(self, base_url: str = "http://localhost:11434", timeout: int = 120):
        """
        Initialize Ollama client

        Args:
            base_url: Ollama server URL (default: http://localhost:11434)
            timeout: Request timeout in seconds (default: 120)
        """
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        logger.info(f"Initialized Ollama client at {self.base_url}")

    def is_available(self) -> bool:
        """Check if Ollama server is running"""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return response.status_code == 200
        except Exception as e:
            logger.warning(f"Ollama server not available: {e}")
            return False

    def list_models(self) -> List[str]:
        """Get list of available models"""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=10)
            response.raise_for_status()
            models = response.json().get('models', [])
            return [model['name'] for model in models]
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
            return []

    def pull_model(self, model_name: str) -> bool:
        """
        Pull a model from Ollama registry

        Args:
            model_name: Name of model to pull (e.g., 'qwen2.5-coder:7b')

        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Pulling model: {model_name}")
            response = requests.post(
                f"{self.base_url}/api/pull",
                json={"name": model_name},
                stream=True,
                timeout=600  # 10 minutes for large models
            )

            # Stream progress
            for line in response.iter_lines():
                if line:
                    data = json.loads(line)
                    if 'status' in data:
                        logger.debug(f"Pull status: {data['status']}")
                    if data.get('status') == 'success':
                        logger.info(f"Successfully pulled {model_name}")
                        return True

            return True
        except Exception as e:
            logger.error(f"Failed to pull model {model_name}: {e}")
            return False

    def generate(
        self,
        model: str,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stop: Optional[List[str]] = None,
        stream: bool = False,
        **kwargs
    ) -> str:
        """
        Generate text using Ollama model

        Args:
            model: Model name (e.g., 'qwen2.5-coder:7b')
            prompt: Input prompt
            system: System message (optional)
            temperature: Sampling temperature (0.0 to 1.0)
            max_tokens: Maximum tokens to generate
            stop: Stop sequences
            stream: Whether to stream response
            **kwargs: Additional Ollama parameters

        Returns:
            Generated text
        """
        try:
            payload = {
                "model": model,
                "prompt": prompt,
                "stream": stream,
                "options": {
                    "temperature": temperature,
                    **kwargs
                }
            }

            if system:
                payload["system"] = system

            if max_tokens:
                payload["options"]["num_predict"] = max_tokens

            if stop:
                payload["options"]["stop"] = stop

            logger.debug(f"Generating with model: {model}")

            if stream:
                return self._generate_stream(payload)
            else:
                response = requests.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=self.timeout
                )
                response.raise_for_status()
                result = response.json()
                return result.get('response', '')

        except Exception as e:
            logger.error(f"Generation failed with model {model}: {e}")
            raise

    def _generate_stream(self, payload: Dict) -> Generator[str, None, None]:
        """Stream generation (generator)"""
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,
                stream=True,
                timeout=self.timeout
            )
            response.raise_for_status()

            for line in response.iter_lines():
                if line:
                    data = json.loads(line)
                    if 'response' in data:
                        yield data['response']

        except Exception as e:
            logger.error(f"Streaming generation failed: {e}")
            raise

    def chat(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs
    ) -> str:
        """
        Chat completion using Ollama

        Args:
            model: Model name
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            **kwargs: Additional parameters

        Returns:
            Assistant's response
        """
        try:
            payload = {
                "model": model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    **kwargs
                }
            }

            if max_tokens:
                payload["options"]["num_predict"] = max_tokens

            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()
            result = response.json()
            return result.get('message', {}).get('content', '')

        except Exception as e:
            logger.error(f"Chat failed with model {model}: {e}")
            raise


class TierBasedModelSelector:
    """
    Selects appropriate model based on issue complexity tier

    Tier 1 (Simple): Documentation, typos, simple bugs -> qwen2.5-coder:7b
    Tier 2 (Medium): Logic bugs, refactoring -> qwen2.5-coder:14b
    Tier 3 (Complex): Architecture, algorithms, performance -> deepseek-coder-v2:16b
    """

    def __init__(self, config: Dict[str, Any], ollama_client: OllamaClient):
        """
        Initialize model selector

        Args:
            config: Configuration dict with model mappings
            ollama_client: Ollama client instance
        """
        self.config = config
        self.client = ollama_client
        self.available_models = set(ollama_client.list_models())

        # Model mappings by tier
        self.tier_models = {
            1: self._get_tier_models('tier_1'),
            2: self._get_tier_models('tier_2'),
            3: self._get_tier_models('tier_3')
        }

        logger.info(f"Initialized tier-based model selector")
        logger.info(f"Available models: {self.available_models}")

    def _get_tier_models(self, tier_key: str) -> Dict[str, str]:
        """Extract tier model configuration"""
        tier_config = self.config.get('solution_generation', {}).get('models', {}).get(tier_key, {})
        return {
            'primary': tier_config.get('primary', 'qwen2.5-coder:7b'),
            'fallback': tier_config.get('fallback', 'qwen2.5-coder:7b')
        }

    def select_model(self, complexity_tier: int) -> str:
        """
        Select best available model for given complexity tier

        Args:
            complexity_tier: Issue complexity (1, 2, or 3)

        Returns:
            Model name to use
        """
        tier = max(1, min(3, complexity_tier))  # Clamp to 1-3
        models = self.tier_models.get(tier, self.tier_models[1])

        # Try primary model
        primary = models['primary']
        if primary in self.available_models:
            logger.info(f"Selected primary model for tier {tier}: {primary}")
            return primary

        # Try fallback
        fallback = models['fallback']
        if fallback in self.available_models:
            logger.warning(f"Primary model not available, using fallback: {fallback}")
            return fallback

        # Last resort: use any available qwen2.5-coder model
        for model in self.available_models:
            if 'qwen2.5-coder' in model:
                logger.warning(f"Using available qwen2.5-coder variant: {model}")
                return model

        # Ultimate fallback
        logger.error("No suitable models available!")
        raise RuntimeError("No code generation models available in Ollama")

    def ensure_model_available(self, model_name: str) -> bool:
        """
        Ensure model is pulled and available

        Args:
            model_name: Name of model to check/pull

        Returns:
            True if model is available
        """
        if model_name in self.available_models:
            return True

        logger.info(f"Model {model_name} not found, attempting to pull...")
        success = self.client.pull_model(model_name)

        if success:
            self.available_models.add(model_name)

        return success


# Convenience function for quick generation
def generate_code(
    prompt: str,
    model: str = "qwen2.5-coder:7b",
    system: Optional[str] = None,
    temperature: float = 0.7,
    base_url: str = "http://localhost:11434"
) -> str:
    """
    Quick code generation helper

    Args:
        prompt: Code generation prompt
        model: Model name (default: qwen2.5-coder:7b)
        system: System message
        temperature: Sampling temperature
        base_url: Ollama server URL

    Returns:
        Generated code
    """
    client = OllamaClient(base_url=base_url)
    return client.generate(
        model=model,
        prompt=prompt,
        system=system,
        temperature=temperature
    )
