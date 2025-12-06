"""
Solution Generator - Main solution generation orchestrator
"""

import re
from typing import Dict, Optional
from loguru import logger


class SolutionGenerator:
    """
    Generates solutions for GitHub issues using CodeLlama.
    """

    def __init__(self, config: Dict, model_manager, prompt_builder):
        """
        Initialize Solution Generator.

        Args:
            config: Configuration dictionary
            model_manager: ModelManager instance
            prompt_builder: PromptBuilder instance
        """
        self.config = config
        self.model_manager = model_manager
        self.prompt_builder = prompt_builder
        self.max_refinement_attempts = config['solution_generation']['max_refinement_attempts']

    def generate_solution(self, issue: Dict, context: Dict) -> Dict:
        """
        Generate solution for an issue.

        Args:
            issue: Issue dictionary
            context: Context dictionary

        Returns:
            Solution dictionary
        """
        logger.info(f"Generating solution for {issue['issue_id']}")

        # Extract complexity tier from issue
        complexity_tier = issue.get('complexity_tier', 1)

        # Set complexity tier in model manager (for tier-based model selection)
        self.model_manager.set_complexity_tier(complexity_tier)

        # Build prompt
        prompt = self.prompt_builder.build_prompt(issue, context)

        # Generate with model (uses tier-appropriate model)
        generated_text = self.model_manager.generate(prompt, tier=complexity_tier)

        # Parse generated output
        solution = self._parse_solution(generated_text)
        solution['prompt'] = prompt
        solution['raw_output'] = generated_text

        logger.info(f"Solution generated with confidence: {solution.get('confidence', 0):.2f}")

        return solution

    def refine_solution(self, issue: Dict, context: Dict, failed_solution: Dict,
                       error_log: str, attempt_number: int) -> Optional[Dict]:
        """
        Refine a failed solution.

        Args:
            issue: Issue dictionary
            context: Context dictionary
            failed_solution: Previous failed solution
            error_log: Error log from validation
            attempt_number: Current attempt number

        Returns:
            Refined solution or None if max attempts reached
        """
        if attempt_number >= self.max_refinement_attempts:
            logger.warning(f"Max refinement attempts reached for {issue['issue_id']}")
            return None

        logger.info(f"Refining solution for {issue['issue_id']}, attempt {attempt_number}")

        # Build refinement prompt
        original_prompt = failed_solution.get('prompt', '')
        failed_solution_text = failed_solution.get('raw_output', '')

        refinement_prompt = self.prompt_builder.build_refinement_prompt(
            original_prompt, failed_solution_text, error_log
        )

        # Generate refined solution
        generated_text = self.model_manager.generate(refinement_prompt)

        # Parse
        solution = self._parse_solution(generated_text)
        solution['prompt'] = refinement_prompt
        solution['raw_output'] = generated_text
        solution['is_refinement'] = True
        solution['refinement_attempt'] = attempt_number

        return solution

    def _parse_solution(self, generated_text: str) -> Dict:
        """
        Parse generated text into structured solution.

        Args:
            generated_text: Raw model output

        Returns:
            Parsed solution dictionary
        """
        # DEBUG: Log raw model output
        logger.debug("="*80)
        logger.debug("RAW MODEL OUTPUT:")
        logger.debug(generated_text[:2000] if len(generated_text) > 2000 else generated_text)
        logger.debug("="*80)

        solution = {
            'analysis': '',
            'code_changes': [],
            'confidence': 0.0,
            'reasoning': '',
        }

        # Extract analysis
        analysis_match = re.search(r'<ANALYSIS>(.*?)</ANALYSIS>', generated_text, re.DOTALL)
        if analysis_match:
            solution['analysis'] = analysis_match.group(1).strip()
            logger.debug(f"✓ Found ANALYSIS section ({len(solution['analysis'])} chars)")
        else:
            logger.warning("✗ No ANALYSIS section found in model output")

        # Extract solution
        solution_match = re.search(r'<SOLUTION>(.*?)</SOLUTION>', generated_text, re.DOTALL)
        if solution_match:
            solution_text = solution_match.group(1).strip()
            logger.debug(f"✓ Found SOLUTION section ({len(solution_text)} chars)")
            logger.debug(f"Solution text preview: {solution_text[:500]}")
            solution['code_changes'] = self._extract_code_changes(solution_text)
        else:
            logger.warning("✗ No SOLUTION section found in model output")

        # Extract confidence
        confidence_match = re.search(r'<CONFIDENCE>\s*(\d*\.?\d+)\s*</CONFIDENCE>', generated_text)
        if confidence_match:
            try:
                solution['confidence'] = float(confidence_match.group(1))
                logger.debug(f"✓ Found CONFIDENCE: {solution['confidence']}")
            except:
                solution['confidence'] = 0.5
                logger.warning("✗ Failed to parse confidence value")
        else:
            logger.warning("✗ No CONFIDENCE section found in model output")

        # Extract reasoning
        reasoning_match = re.search(r'<REASONING>(.*?)</REASONING>', generated_text, re.DOTALL)
        if reasoning_match:
            solution['reasoning'] = reasoning_match.group(1).strip()
            logger.debug(f"✓ Found REASONING section ({len(solution['reasoning'])} chars)")
        else:
            logger.warning("✗ No REASONING section found in model output")

        return solution

    def _extract_code_changes(self, solution_text: str) -> list:
        """
        Extract code changes from solution text.

        Args:
            solution_text: Solution section text

        Returns:
            List of code change dictionaries
        """
        code_changes = []

        # Find all file sections
        file_pattern = r'File:\s*([^\n]+)\n.*?```python\n(.*?)```'
        matches = re.findall(file_pattern, solution_text, re.DOTALL)

        logger.debug(f"Searching for pattern: 'File: <path>\\n...```python\\n<code>```'")
        logger.debug(f"Found {len(matches)} code change blocks")

        if not matches:
            # Try alternative patterns
            logger.warning("No matches found with standard pattern, trying alternatives...")

            # Try without "File:" prefix
            alt_pattern1 = r'```python\n(.*?)```'
            alt_matches = re.findall(alt_pattern1, solution_text, re.DOTALL)
            logger.debug(f"Alternative pattern 1 (just ```python blocks): {len(alt_matches)} matches")

            # Try with different spacing
            alt_pattern2 = r'File:\s*([^\n]+).*?```python(.*?)```'
            alt_matches2 = re.findall(alt_pattern2, solution_text, re.DOTALL)
            logger.debug(f"Alternative pattern 2 (File: with flexible spacing): {len(alt_matches2)} matches")

        for file_path, code_content in matches:
            # Strip backticks and whitespace from file path
            clean_path = file_path.strip().strip('`').strip()
            code_changes.append({
                'file_path': clean_path,
                'code': code_content.strip(),
            })
            logger.debug(f"  - Extracted code for: {clean_path} ({len(code_content.strip())} chars)")

        if not code_changes:
            logger.error("⚠️  NO CODE CHANGES EXTRACTED!")

        return code_changes
