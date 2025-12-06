"""
Prompt Builder - Builds prompts for solution generation
"""

from typing import Dict
from loguru import logger


class PromptBuilder:
    """
    Builds structured prompts for CodeLlama model.
    """

    def build_prompt(self, issue: Dict, context: Dict) -> str:
        """
        Build a complete prompt for solution generation.

        Args:
            issue: Issue dictionary
            context: Context dictionary

        Returns:
            Formatted prompt string
        """
        prompt = self._build_system_prompt()
        prompt += self._build_issue_section(issue, context)
        prompt += self._build_code_context_section(context)
        prompt += self._build_tests_section(context)
        prompt += self._build_similar_issues_section(context)
        prompt += self._build_instructions_section()

        return prompt

    def _build_system_prompt(self) -> str:
        """Build system prompt."""
        return """<SYSTEM>
You are an expert Python developer contributing to open-source projects.
Your goal: Solve GitHub issues completely while maintaining code quality and passing all tests.
Provide minimal, precise solutions that follow the repository's coding style.
</SYSTEM>

"""

    def _build_issue_section(self, issue: Dict, context: Dict) -> str:
        """Build issue section."""
        return f"""<ISSUE>
Title: {issue['title']}

Description:
{issue['description']}

{self._format_comments(issue.get('comments', []))}
</ISSUE>

"""

    def _format_comments(self, comments: list) -> str:
        """Format issue comments."""
        if not comments:
            return ""

        formatted = "Comments:\n"
        for comment in comments[:3]:  # Limit to 3 comments
            formatted += f"- {comment['author']}: {comment['body'][:200]}\n"
        return formatted

    def _build_code_context_section(self, context: Dict) -> str:
        """Build code context section."""
        section = "<CODE_CONTEXT>\n"

        for file_dict in context['relevant_files'][:5]:  # Limit to 5 files
            section += f"\nFile: {file_dict['path']}\n"
            section += "```python\n"
            section += self._add_line_numbers(file_dict['content'])
            section += "\n```\n"

        section += "</CODE_CONTEXT>\n\n"
        return section

    def _add_line_numbers(self, content: str) -> str:
        """Add line numbers to code."""
        lines = content.split('\n')
        numbered = []
        for i, line in enumerate(lines, 1):
            numbered.append(f"{i:4d} | {line}")
        return '\n'.join(numbered)

    def _build_tests_section(self, context: Dict) -> str:
        """Build tests section."""
        if not context.get('test_files'):
            return ""

        section = "<TESTS>\n"

        for test_file in context['test_files'][:3]:  # Limit to 3 test files
            section += f"\nFile: {test_file['path']}\n"
            section += "```python\n"
            section += test_file['content'][:1000]  # Limit length
            section += "\n```\n"

        section += "</TESTS>\n\n"
        return section

    def _build_similar_issues_section(self, context: Dict) -> str:
        """Build similar issues section."""
        if not context.get('similar_issues'):
            return ""

        section = "<SIMILAR_ISSUES>\n"

        for similar in context['similar_issues'][:3]:
            section += f"- {similar['issue_id']}: {similar['title']}\n"
            section += f"  Solution: {similar.get('solution_summary', 'N/A')}\n"

        section += "</SIMILAR_ISSUES>\n\n"
        return section

    def _build_instructions_section(self) -> str:
        """Build instructions section."""
        return """<INSTRUCTIONS>
1. Analyze the issue carefully and identify the root cause
2. Propose a minimal solution that fixes the issue
3. Ensure your solution passes all existing tests
4. Write new tests if the issue requires it
5. Follow the repository's coding style and conventions
6. Provide step-by-step reasoning for your approach
</INSTRUCTIONS>

Generate your solution following this exact format:

<ANALYSIS>
Step 1: [Reasoning about the issue]
Step 2: [Root cause identification]
Step 3: [Proposed solution approach]
</ANALYSIS>

<SOLUTION>
File: [path/to/file.py]
Changes:
```python
[Your code changes here]
```
</SOLUTION>

<CONFIDENCE>
[0.0 to 1.0]
</CONFIDENCE>

<REASONING>
[Explanation of why this solution works and why confidence score is X]
</REASONING>

Now generate the solution:
"""

    def build_refinement_prompt(self, original_prompt: str, solution: str, error_log: str) -> str:
        """
        Build refinement prompt for failed solutions.

        Args:
            original_prompt: Original prompt
            solution: Failed solution
            error_log: Error log from validation

        Returns:
            Refinement prompt
        """
        return f"""{original_prompt}

<PREVIOUS_ATTEMPT>
{solution}
</PREVIOUS_ATTEMPT>

<ERROR_LOG>
{error_log}
</ERROR_LOG>

<REFINEMENT_INSTRUCTIONS>
The previous solution failed. Analyze the error and provide a corrected solution.
Focus on fixing the specific errors shown in the log.

IMPORTANT: You MUST use the EXACT SAME FORMAT as specified in the original instructions above:
- Use <ANALYSIS>, <SOLUTION>, <CONFIDENCE>, and <REASONING> XML tags
- Include "File: <path>" in the SOLUTION section
- Include code in ```python blocks inside the SOLUTION section
- Do NOT use markdown headers (### ) or other formats

Follow the format precisely!
</REFINEMENT_INSTRUCTIONS>

Generate your refined solution following the format above:
"""
