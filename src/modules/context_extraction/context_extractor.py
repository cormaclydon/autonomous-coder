"""
Context Extractor - Main context extraction pipeline
"""

import re
from typing import Dict, List, Optional
from pathlib import Path
from loguru import logger
from github import Github


class ContextExtractor:
    """
    Extracts relevant context from repositories for solving issues.
    """

    def __init__(self, config: Dict, github_token: str):
        """
        Initialize Context Extractor.

        Args:
            config: Configuration dictionary
            github_token: GitHub API token
        """
        self.config = config
        self.github = Github(github_token)
        self.token_limits = {
            1: config['context_extraction']['tier_1_max_tokens'],
            2: config['context_extraction']['tier_2_max_tokens'],
            3: config['context_extraction']['tier_3_max_tokens'],
        }

    def extract_context(self, issue: Dict) -> Dict:
        """
        Extract context for an issue based on its complexity tier.

        Args:
            issue: Issue dictionary with metadata

        Returns:
            Context dictionary with all necessary information
        """
        complexity_tier = issue['complexity_tier']
        logger.info(f"Extracting context for {issue['issue_id']}, tier={complexity_tier}")

        # Step 1: Analyze issue to identify relevant files
        mentioned_files = self._extract_mentioned_files(issue)
        mentioned_functions = self._extract_mentioned_functions(issue)

        # Step 2: Fetch relevant files
        if complexity_tier in [1, 2]:
            # Selective scrape via GitHub API
            context = self._selective_scrape(issue, mentioned_files, mentioned_functions)
        else:
            # Full clone for Tier 3
            context = self._full_clone_context(issue, mentioned_files, mentioned_functions)

        # Step 3: Find test files
        test_files = self._find_test_files(context['relevant_files'], issue)

        # Step 4: Extract historical context
        similar_issues = self._find_similar_issues(issue)

        # Compile final context
        final_context = {
            'issue_id': issue['issue_id'],
            'complexity_tier': complexity_tier,
            'repo_path': context.get('repo_path'),
            'issue_text': self._format_issue_text(issue),
            'relevant_files': context['relevant_files'],
            'test_files': test_files,
            'dependencies': context.get('dependencies', []),
            'similar_issues': similar_issues,
            'total_context_tokens': self._estimate_tokens(context, test_files, similar_issues),
        }

        logger.info(f"Context extracted: {len(final_context['relevant_files'])} files, "
                   f"{final_context['total_context_tokens']} tokens")

        return final_context

    def _extract_mentioned_files(self, issue: Dict) -> List[str]:
        """
        Extract file paths mentioned in issue description.

        Args:
            issue: Issue dictionary

        Returns:
            List of file paths
        """
        text = issue['title'] + "\n" + issue['description']

        # Pattern for Python files
        file_pattern = r'`?([a-zA-Z0-9_/]+\.py)`?'
        files = re.findall(file_pattern, text)

        # Pattern for module paths (e.g., module.submodule)
        module_pattern = r'`([a-zA-Z0-9_\.]+)`'
        modules = re.findall(module_pattern, text)

        # Convert module paths to file paths
        for module in modules:
            if '.' in module:
                file_path = module.replace('.', '/') + '.py'
                files.append(file_path)

        logger.debug(f"Found {len(files)} mentioned files: {files}")
        return list(set(files))

    def _extract_mentioned_functions(self, issue: Dict) -> List[str]:
        """
        Extract function/class names mentioned in issue.

        Args:
            issue: Issue dictionary

        Returns:
            List of function/class names
        """
        text = issue['title'] + "\n" + issue['description']

        # Pattern for Python identifiers in code formatting
        identifier_pattern = r'`([a-zA-Z_][a-zA-Z0-9_]*)`'
        identifiers = re.findall(identifier_pattern, text)

        logger.debug(f"Found {len(identifiers)} mentioned identifiers: {identifiers}")
        return list(set(identifiers))

    def _selective_scrape(self, issue: Dict, mentioned_files: List[str],
                          mentioned_functions: List[str]) -> Dict:
        """
        Selective scrape: fetch only necessary files via GitHub API.

        Args:
            issue: Issue dictionary
            mentioned_files: List of mentioned file paths
            mentioned_functions: List of mentioned functions/classes

        Returns:
            Context dictionary with relevant files
        """
        repo = self.github.get_repo(issue['repo_full_name'])
        relevant_files = []
        dependencies = set()

        # Fetch explicitly mentioned files
        for file_path in mentioned_files:
            try:
                content = repo.get_contents(file_path)
                if content.type == 'file':
                    file_content = content.decoded_content.decode('utf-8')
                    relevant_files.append({
                        'path': file_path,
                        'content': file_content,
                        'source': 'mentioned'
                    })

                    # Extract imports
                    file_deps = self._extract_imports(file_content)
                    dependencies.update(file_deps)

            except Exception as e:
                logger.warning(f"Could not fetch {file_path}: {e}")

        # If no files mentioned, try to find relevant files by searching
        if not relevant_files:
            logger.info("No files mentioned, searching repository...")
            relevant_files = self._search_repository(repo, mentioned_functions, issue)

        return {
            'repo_path': None,  # No local clone
            'relevant_files': relevant_files,
            'dependencies': list(dependencies),
        }

    def _full_clone_context(self, issue: Dict, mentioned_files: List[str],
                            mentioned_functions: List[str]) -> Dict:
        """
        Full clone: clone entire repository and use embeddings.

        Args:
            issue: Issue dictionary
            mentioned_files: List of mentioned file paths
            mentioned_functions: List of mentioned functions/classes

        Returns:
            Context dictionary with relevant files
        """
        # This would be implemented with git clone + FAISS embeddings
        # For now, fall back to selective scrape
        logger.warning("Full clone not yet implemented, using selective scrape")
        return self._selective_scrape(issue, mentioned_files, mentioned_functions)

    def _search_repository(self, repo, mentioned_functions: List[str], issue: Dict) -> List[Dict]:
        """
        Search repository for relevant files using GitHub Code Search.

        Args:
            repo: PyGithub Repository object
            mentioned_functions: List of function names to search for
            issue: Issue dictionary

        Returns:
            List of relevant file dictionaries
        """
        relevant_files = []
        seen_paths = set()

        # Search for mentioned functions
        for func_name in mentioned_functions[:3]:  # Limit searches
            try:
                # Search code
                query = f"{func_name} repo:{repo.full_name} language:python"
                results = self.github.search_code(query)

                for result in list(results)[:5]:  # Limit results
                    try:
                        if result.path not in seen_paths:
                            content = result.decoded_content.decode('utf-8')
                            relevant_files.append({
                                'path': result.path,
                                'content': content,
                                'source': 'search'
                            })
                            seen_paths.add(result.path)
                    except:
                        pass

            except Exception as e:
                logger.warning(f"Search error for '{func_name}': {e}")

        # If no functions mentioned, extract keywords from issue title/description
        if not relevant_files and not mentioned_functions:
            logger.info("No functions found, searching by issue keywords...")
            keywords = self._extract_keywords(issue)

            for keyword in keywords[:3]:  # Limit keyword searches
                try:
                    query = f"{keyword} repo:{repo.full_name} language:python"
                    results = self.github.search_code(query)

                    for result in list(results)[:3]:  # Fewer results per keyword
                        try:
                            if result.path not in seen_paths:
                                content = result.decoded_content.decode('utf-8')
                                relevant_files.append({
                                    'path': result.path,
                                    'content': content,
                                    'source': 'keyword_search'
                                })
                                seen_paths.add(result.path)
                        except:
                            pass

                except Exception as e:
                    logger.warning(f"Keyword search error for '{keyword}': {e}")

        return relevant_files

    def _extract_keywords(self, issue: Dict) -> List[str]:
        """
        Extract relevant keywords from issue title and description.

        Args:
            issue: Issue dictionary

        Returns:
            List of keywords
        """
        import re

        # Combine title and description
        text = f"{issue.get('title', '')} {issue.get('description', '')}"

        # Extract technical terms (camelCase, snake_case, or multiple words)
        # Look for function names, class names, module names
        keywords = []

        # Extract CamelCase words (class names, etc.)
        camel_case = re.findall(r'\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b', text)
        keywords.extend(camel_case)

        # Extract snake_case words
        snake_case = re.findall(r'\b[a-z]+(?:_[a-z]+)+\b', text)
        keywords.extend(snake_case)

        # Extract words that appear in code blocks (between ` `)
        code_words = re.findall(r'`([^`]+)`', text)
        keywords.extend([w.strip() for w in code_words if len(w.strip()) > 2])

        # Remove duplicates and common words
        stopwords = {'the', 'a', 'an', 'and', 'or', 'but', 'is', 'are', 'was', 'were', 'be', 'been', 'being'}
        keywords = [k for k in set(keywords) if k.lower() not in stopwords and len(k) > 2]

        return keywords[:10]  # Return top 10 keywords

    def _extract_imports(self, file_content: str) -> List[str]:
        """
        Extract import statements from Python file.

        Args:
            file_content: Python file content

        Returns:
            List of imported modules
        """
        import_pattern = r'^\s*(?:from\s+([a-zA-Z0-9_.]+)|import\s+([a-zA-Z0-9_.]+))'
        imports = re.findall(import_pattern, file_content, re.MULTILINE)

        # Flatten tuples and filter
        modules = []
        for imp in imports:
            module = imp[0] if imp[0] else imp[1]
            if module and not module.startswith('.'):
                modules.append(module)

        return modules

    def _find_test_files(self, relevant_files: List[Dict], issue: Dict) -> List[Dict]:
        """
        Find test files related to the relevant files.

        Args:
            relevant_files: List of relevant file dictionaries
            issue: Issue dictionary

        Returns:
            List of test file dictionaries
        """
        repo = self.github.get_repo(issue['repo_full_name'])
        test_files = []

        for file_dict in relevant_files:
            file_path = file_dict['path']

            # Try common test file patterns
            test_patterns = [
                f"test_{Path(file_path).name}",
                f"{Path(file_path).stem}_test.py",
                f"tests/test_{Path(file_path).name}",
                f"tests/{Path(file_path).stem}_test.py",
            ]

            for test_pattern in test_patterns:
                try:
                    content = repo.get_contents(test_pattern)
                    if content.type == 'file':
                        test_files.append({
                            'path': test_pattern,
                            'content': content.decoded_content.decode('utf-8'),
                        })
                        break
                except:
                    pass

        return test_files

    def _find_similar_issues(self, issue: Dict) -> List[Dict]:
        """
        Find similar resolved issues in the same repository.

        Args:
            issue: Issue dictionary

        Returns:
            List of similar issue summaries
        """
        similar_issues = []

        try:
            repo = self.github.get_repo(issue['repo_full_name'])

            # Search closed issues with similar labels
            for label in issue['labels'][:2]:  # Limit to 2 labels
                closed_issues = repo.get_issues(state='closed', labels=[label])

                for closed_issue in list(closed_issues)[:3]:  # Limit to 3
                    similar_issues.append({
                        'issue_id': f"{repo.full_name}#{closed_issue.number}",
                        'title': closed_issue.title,
                        'solution_summary': closed_issue.body[:200] if closed_issue.body else "",
                    })

        except Exception as e:
            logger.warning(f"Error finding similar issues: {e}")

        return similar_issues

    def _format_issue_text(self, issue: Dict) -> str:
        """
        Format issue text for context.

        Args:
            issue: Issue dictionary

        Returns:
            Formatted issue text
        """
        text = f"**Title**: {issue['title']}\n\n"
        text += f"**Description**:\n{issue['description']}\n\n"

        if issue.get('comments'):
            text += "**Comments**:\n"
            for comment in issue['comments']:
                text += f"- {comment['author']}: {comment['body'][:200]}\n"

        return text

    def _estimate_tokens(self, context: Dict, test_files: List[Dict],
                         similar_issues: List[Dict]) -> int:
        """
        Estimate total token count for context.

        Args:
            context: Context dictionary
            test_files: List of test files
            similar_issues: List of similar issues

        Returns:
            Estimated token count
        """
        # Rough estimation: 1 token ≈ 4 characters
        total_chars = 0

        for file_dict in context.get('relevant_files', []):
            total_chars += len(file_dict.get('content', ''))

        for test_file in test_files:
            total_chars += len(test_file.get('content', ''))

        for similar in similar_issues:
            total_chars += len(str(similar))

        return total_chars // 4
