"""
Advanced RAG Pipeline - Production-Grade Multi-Stage Retrieval

Pipeline Architecture:
1. Layout Parsing → Parse code structure (AST-based)
2. Hierarchical Chunking → Section-level chunks (functions, classes)
3. Abstract → Generate summaries and metadata
4. Retrieval Pipeline:
   a. Sparse Search (BM25) → Fast keyword matching
   b. Dense Vector Search → Semantic similarity
   c. Cross-Encoder Re-ranker → Precise re-scoring
5. Post-Retrieval Optimization → Dedup, reorder, context management
6. LLM → Final generation with optimized context

This replaces simple FAISS with a sophisticated multi-stage approach.
"""

import ast
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from loguru import logger
import hashlib


@dataclass
class CodeChunk:
    """
    Represents a hierarchical code chunk with metadata.
    """
    chunk_id: str
    chunk_type: str  # 'function', 'class', 'method', 'module'
    name: str
    code: str
    docstring: Optional[str]
    start_line: int
    end_line: int
    parent_chunk_id: Optional[str]  # For hierarchical structure
    file_path: str
    language: str = 'python'

    # Extracted metadata
    parameters: List[str] = None
    return_type: Optional[str] = None
    decorators: List[str] = None
    complexity_score: float = 0.0

    # Summaries
    abstract: Optional[str] = None  # AI-generated summary


class LayoutParser:
    """
    Parse code layout using AST for structure-aware chunking.
    """

    def __init__(self):
        self.chunks = []

    def parse_python_file(self, file_path: Path, content: str) -> List[CodeChunk]:
        """
        Parse Python file into hierarchical code chunks.

        Args:
            file_path: Path to file
            content: File content

        Returns:
            List of CodeChunk objects
        """
        try:
            tree = ast.parse(content)
            self.chunks = []

            # Create module-level chunk
            module_id = self._generate_chunk_id(str(file_path), 'module')
            module_chunk = CodeChunk(
                chunk_id=module_id,
                chunk_type='module',
                name=file_path.stem,
                code=content,
                docstring=ast.get_docstring(tree),
                start_line=1,
                end_line=len(content.split('\n')),
                parent_chunk_id=None,
                file_path=str(file_path)
            )
            self.chunks.append(module_chunk)

            # Parse classes and functions
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    self._parse_class(node, content, file_path, module_id)
                elif isinstance(node, ast.FunctionDef):
                    # Top-level function (not in a class)
                    if not self._is_method(node, tree):
                        self._parse_function(node, content, file_path, module_id)

            logger.debug(f"Parsed {len(self.chunks)} chunks from {file_path}")
            return self.chunks

        except SyntaxError as e:
            logger.error(f"Syntax error parsing {file_path}: {e}")
            return []

    def _parse_class(self, node: ast.ClassDef, content: str, file_path: Path, parent_id: str):
        """Parse class definition into chunks."""
        # Extract class code
        class_code = self._extract_node_code(node, content)

        class_id = self._generate_chunk_id(f"{file_path}:{node.name}", 'class')

        chunk = CodeChunk(
            chunk_id=class_id,
            chunk_type='class',
            name=node.name,
            code=class_code,
            docstring=ast.get_docstring(node),
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            parent_chunk_id=parent_id,
            file_path=str(file_path),
            decorators=[d.id if isinstance(d, ast.Name) else str(d) for d in node.decorator_list]
        )

        self.chunks.append(chunk)

        # Parse methods
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                self._parse_function(item, content, file_path, class_id, is_method=True)

    def _parse_function(
        self,
        node: ast.FunctionDef,
        content: str,
        file_path: Path,
        parent_id: str,
        is_method: bool = False
    ):
        """Parse function/method definition into chunk."""
        func_code = self._extract_node_code(node, content)

        chunk_type = 'method' if is_method else 'function'
        func_id = self._generate_chunk_id(f"{file_path}:{node.name}", chunk_type)

        # Extract parameters
        parameters = [arg.arg for arg in node.args.args]

        # Extract return type
        return_type = None
        if node.returns:
            return_type = ast.unparse(node.returns) if hasattr(ast, 'unparse') else str(node.returns)

        chunk = CodeChunk(
            chunk_id=func_id,
            chunk_type=chunk_type,
            name=node.name,
            code=func_code,
            docstring=ast.get_docstring(node),
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            parent_chunk_id=parent_id,
            file_path=str(file_path),
            parameters=parameters,
            return_type=return_type,
            decorators=[d.id if isinstance(d, ast.Name) else str(d) for d in node.decorator_list],
            complexity_score=self._calculate_complexity(node)
        )

        self.chunks.append(chunk)

    def _extract_node_code(self, node: ast.AST, content: str) -> str:
        """Extract source code for an AST node."""
        lines = content.split('\n')
        start = node.lineno - 1
        end = (node.end_lineno or node.lineno)
        return '\n'.join(lines[start:end])

    def _generate_chunk_id(self, identifier: str, chunk_type: str) -> str:
        """Generate unique chunk ID."""
        hash_input = f"{identifier}:{chunk_type}"
        return hashlib.md5(hash_input.encode()).hexdigest()[:16]

    def _is_method(self, node: ast.FunctionDef, tree: ast.AST) -> bool:
        """Check if function is a method (inside a class)."""
        for parent in ast.walk(tree):
            if isinstance(parent, ast.ClassDef):
                if node in parent.body:
                    return True
        return False

    def _calculate_complexity(self, node: ast.FunctionDef) -> float:
        """Calculate cyclomatic complexity of function."""
        complexity = 1  # Base complexity

        for child in ast.walk(node):
            # Count decision points
            if isinstance(child, (ast.If, ast.While, ast.For, ast.ExceptHandler)):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1

        return float(complexity)


class AbstractGenerator:
    """
    Generate abstracts (summaries) for code chunks using LLM.
    """

    def __init__(self, model_manager):
        """
        Initialize Abstract Generator.

        Args:
            model_manager: ModelManager instance for LLM
        """
        self.model_manager = model_manager

    def generate_abstract(self, chunk: CodeChunk) -> str:
        """
        Generate abstract summary for code chunk.

        Args:
            chunk: CodeChunk to summarize

        Returns:
            Abstract summary string
        """
        # Build prompt for summarization
        prompt = f"""Summarize this {chunk.chunk_type} in 1-2 sentences:

Name: {chunk.name}
{'Docstring: ' + chunk.docstring if chunk.docstring else ''}
Parameters: {', '.join(chunk.parameters or [])}
{'Return type: ' + chunk.return_type if chunk.return_type else ''}

Code:
{chunk.code[:500]}

Summary:"""

        try:
            summary = self.model_manager.generate(prompt)
            # Extract first 1-2 sentences
            sentences = summary.split('.')[:2]
            abstract = '.'.join(sentences).strip() + '.'
            return abstract
        except Exception as e:
            logger.warning(f"Failed to generate abstract: {e}")
            # Fallback: use docstring or first line
            if chunk.docstring:
                return chunk.docstring.split('\n')[0]
            return f"{chunk.chunk_type} {chunk.name}"


class MultiStageRetriever:
    """
    Multi-stage retrieval pipeline:
    1. Sparse search (BM25)
    2. Dense vector search
    3. Cross-encoder re-ranker
    """

    def __init__(self, config: Dict):
        """
        Initialize Multi-Stage Retriever.

        Args:
            config: Configuration dictionary
        """
        self.config = config

        # Stage 1: BM25 (sparse)
        self.bm25_index = None
        self._initialize_bm25()

        # Stage 2: Dense vectors
        self.dense_model = None
        self.vector_store = None
        self._initialize_dense()

        # Stage 3: Cross-encoder
        self.cross_encoder = None
        self._initialize_cross_encoder()

    def _initialize_bm25(self):
        """Initialize BM25 for sparse search."""
        try:
            from rank_bm25 import BM25Okapi
            self.BM25 = BM25Okapi
            logger.info("BM25 initialized")
        except ImportError:
            logger.warning("rank-bm25 not installed. Install: pip install rank-bm25")

    def _initialize_dense(self):
        """Initialize dense vector search."""
        try:
            from sentence_transformers import SentenceTransformer
            import chromadb

            # Use code-specific model
            model_name = self.config.get('embedding_model', 'microsoft/unixcoder-base')
            self.dense_model = SentenceTransformer(model_name)

            # ChromaDB for vector storage
            self.vector_store = chromadb.PersistentClient(
                path=str(Path(self.config['embeddings_path']) / 'vectors')
            )

            logger.info(f"Dense search initialized: {model_name}")

        except ImportError:
            logger.warning("Dense search dependencies missing. "
                          "Install: pip install sentence-transformers chromadb")

    def _initialize_cross_encoder(self):
        """Initialize cross-encoder for re-ranking."""
        try:
            from sentence_transformers import CrossEncoder

            # Use cross-encoder model
            model_name = self.config.get('cross_encoder_model', 'cross-encoder/ms-marco-MiniLM-L-6-v2')
            self.cross_encoder = CrossEncoder(model_name)

            logger.info(f"Cross-encoder initialized: {model_name}")

        except ImportError:
            logger.warning("Cross-encoder not available. Re-ranking will be limited.")

    def index_chunks(self, chunks: List[CodeChunk]):
        """
        Index code chunks for retrieval.

        Args:
            chunks: List of CodeChunk objects
        """
        # Prepare documents
        documents = []
        metadatas = []
        ids = []

        for chunk in chunks:
            # Create searchable text
            text_parts = [
                f"Name: {chunk.name}",
                f"Type: {chunk.chunk_type}",
            ]

            if chunk.docstring:
                text_parts.append(f"Docstring: {chunk.docstring}")

            if chunk.abstract:
                text_parts.append(f"Summary: {chunk.abstract}")

            if chunk.parameters:
                text_parts.append(f"Parameters: {', '.join(chunk.parameters)}")

            text_parts.append(f"Code:\n{chunk.code}")

            doc_text = '\n'.join(text_parts)
            documents.append(doc_text)

            metadatas.append({
                'chunk_type': chunk.chunk_type,
                'name': chunk.name,
                'file_path': chunk.file_path,
                'complexity': chunk.complexity_score,
            })

            ids.append(chunk.chunk_id)

        # Index in BM25
        if self.BM25:
            tokenized_docs = [doc.lower().split() for doc in documents]
            self.bm25_index = self.BM25(tokenized_docs)
            self.bm25_docs = chunks  # Store original chunks

        # Index in vector store
        if self.vector_store and self.dense_model:
            collection = self.vector_store.get_or_create_collection('code_chunks')
            collection.add(
                documents=documents,
                metadatas=metadatas,
                ids=ids
            )

        logger.info(f"Indexed {len(chunks)} code chunks")

    def retrieve(
        self,
        query: str,
        top_k: int = 20,
        rerank_top_k: int = 5
    ) -> List[Tuple[CodeChunk, float]]:
        """
        Multi-stage retrieval pipeline.

        Args:
            query: Search query
            top_k: Number of candidates to retrieve
            rerank_top_k: Number to return after re-ranking

        Returns:
            List of (CodeChunk, score) tuples
        """
        # Stage 1: Sparse search (BM25) - Fast, keyword-based
        sparse_results = self._sparse_search(query, top_k * 2)

        # Stage 2: Dense search - Semantic similarity
        dense_results = self._dense_search(query, top_k * 2)

        # Stage 3: Fusion - Combine sparse + dense
        fused_results = self._reciprocal_rank_fusion(
            sparse_results,
            dense_results,
            top_k=top_k
        )

        # Stage 4: Cross-encoder re-ranking - Precise scoring
        reranked_results = self._cross_encoder_rerank(
            query,
            fused_results,
            top_k=rerank_top_k
        )

        logger.debug(f"Retrieved {len(reranked_results)} chunks for query")
        return reranked_results

    def _sparse_search(self, query: str, top_k: int) -> List[Tuple[CodeChunk, float]]:
        """BM25 sparse search."""
        if not self.bm25_index:
            return []

        tokenized_query = query.lower().split()
        scores = self.bm25_index.get_scores(tokenized_query)

        # Get top-k
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]

        results = [(self.bm25_docs[i], scores[i]) for i in top_indices]
        return results

    def _dense_search(self, query: str, top_k: int) -> List[Tuple[CodeChunk, float]]:
        """Dense vector search."""
        if not self.vector_store or not self.dense_model:
            return []

        try:
            collection = self.vector_store.get_collection('code_chunks')

            results = collection.query(
                query_texts=[query],
                n_results=top_k
            )

            # Convert to (chunk, score) format
            # Note: ChromaDB returns distances, lower is better
            chunks_with_scores = []
            for i, chunk_id in enumerate(results['ids'][0]):
                distance = results['distances'][0][i]
                # Convert distance to similarity (0-1, higher is better)
                similarity = 1 / (1 + distance)

                # Retrieve chunk (simplified - would need chunk storage)
                # For now, create placeholder
                chunk = CodeChunk(
                    chunk_id=chunk_id,
                    chunk_type=results['metadatas'][0][i]['chunk_type'],
                    name=results['metadatas'][0][i]['name'],
                    code=results['documents'][0][i],
                    docstring=None,
                    start_line=0,
                    end_line=0,
                    parent_chunk_id=None,
                    file_path=results['metadatas'][0][i]['file_path']
                )
                chunks_with_scores.append((chunk, similarity))

            return chunks_with_scores

        except Exception as e:
            logger.error(f"Dense search failed: {e}")
            return []

    def _reciprocal_rank_fusion(
        self,
        sparse_results: List[Tuple[CodeChunk, float]],
        dense_results: List[Tuple[CodeChunk, float]],
        top_k: int,
        k: int = 60
    ) -> List[Tuple[CodeChunk, float]]:
        """
        Reciprocal Rank Fusion (RRF) to combine sparse + dense results.

        Formula: RRF_score = sum(1 / (k + rank))
        """
        chunk_scores = {}

        # Process sparse results
        for rank, (chunk, _) in enumerate(sparse_results, 1):
            chunk_id = chunk.chunk_id
            chunk_scores[chunk_id] = chunk_scores.get(chunk_id, 0) + (1 / (k + rank))

        # Process dense results
        for rank, (chunk, _) in enumerate(dense_results, 1):
            chunk_id = chunk.chunk_id
            chunk_scores[chunk_id] = chunk_scores.get(chunk_id, 0) + (1 / (k + rank))

        # Sort by fused score
        sorted_ids = sorted(chunk_scores.keys(), key=lambda x: chunk_scores[x], reverse=True)

        # Get top-k chunks
        results = []
        all_chunks = {c.chunk_id: c for c, _ in sparse_results + dense_results}

        for chunk_id in sorted_ids[:top_k]:
            if chunk_id in all_chunks:
                results.append((all_chunks[chunk_id], chunk_scores[chunk_id]))

        return results

    def _cross_encoder_rerank(
        self,
        query: str,
        candidates: List[Tuple[CodeChunk, float]],
        top_k: int
    ) -> List[Tuple[CodeChunk, float]]:
        """
        Re-rank candidates using cross-encoder.

        Cross-encoders jointly encode query + document for precise scoring.
        """
        if not self.cross_encoder:
            return candidates[:top_k]

        try:
            # Prepare pairs
            pairs = []
            for chunk, _ in candidates:
                # Create text representation
                text = f"{chunk.name}\n{chunk.docstring or ''}\n{chunk.code[:500]}"
                pairs.append([query, text])

            # Score with cross-encoder
            scores = self.cross_encoder.predict(pairs)

            # Re-sort by cross-encoder scores
            reranked = sorted(
                zip(candidates, scores),
                key=lambda x: x[1],
                reverse=True
            )

            results = [(chunk, float(score)) for (chunk, _), score in reranked[:top_k]]
            return results

        except Exception as e:
            logger.error(f"Cross-encoder re-ranking failed: {e}")
            return candidates[:top_k]


class PostRetrievalOptimizer:
    """
    Post-retrieval optimization:
    - Deduplication
    - Relevance reordering
    - Context window management
    - Hierarchical expansion
    """

    def __init__(self, max_context_tokens: int = 8000):
        self.max_context_tokens = max_context_tokens

    def optimize(
        self,
        retrieved_chunks: List[Tuple[CodeChunk, float]],
        query: str
    ) -> List[CodeChunk]:
        """
        Optimize retrieved chunks before sending to LLM.

        Args:
            retrieved_chunks: List of (chunk, score) tuples
            query: Original query

        Returns:
            Optimized list of chunks
        """
        # Step 1: Deduplication
        deduplicated = self._deduplicate(retrieved_chunks)

        # Step 2: Hierarchical expansion (include parent/child chunks)
        expanded = self._hierarchical_expansion(deduplicated)

        # Step 3: Context window management (fit in token limit)
        optimized = self._fit_context_window(expanded)

        # Step 4: Reorder for optimal placement
        reordered = self._reorder_for_llm(optimized)

        logger.debug(f"Optimized {len(retrieved_chunks)} → {len(reordered)} chunks")
        return reordered

    def _deduplicate(
        self,
        chunks: List[Tuple[CodeChunk, float]]
    ) -> List[Tuple[CodeChunk, float]]:
        """Remove duplicate chunks."""
        seen_ids = set()
        deduplicated = []

        for chunk, score in chunks:
            if chunk.chunk_id not in seen_ids:
                seen_ids.add(chunk.chunk_id)
                deduplicated.append((chunk, score))

        return deduplicated

    def _hierarchical_expansion(
        self,
        chunks: List[Tuple[CodeChunk, float]]
    ) -> List[Tuple[CodeChunk, float]]:
        """
        Include parent/child chunks for context.

        If a method is retrieved, include its class.
        If a class is retrieved, include key methods.
        """
        # TODO: Implement hierarchical expansion
        # Would need access to chunk hierarchy
        return chunks

    def _fit_context_window(
        self,
        chunks: List[Tuple[CodeChunk, float]]
    ) -> List[Tuple[CodeChunk, float]]:
        """Fit chunks within token limit."""
        total_tokens = 0
        fitted = []

        for chunk, score in chunks:
            # Estimate tokens (rough: 1 token ≈ 4 chars)
            chunk_tokens = len(chunk.code) // 4

            if total_tokens + chunk_tokens <= self.max_context_tokens:
                fitted.append((chunk, score))
                total_tokens += chunk_tokens
            else:
                break

        return fitted

    def _reorder_for_llm(
        self,
        chunks: List[Tuple[CodeChunk, float]]
    ) -> List[CodeChunk]:
        """
        Reorder chunks for optimal LLM processing.

        Strategy: Most relevant in middle (Lost in the Middle effect)
        """
        if len(chunks) <= 2:
            return [c for c, _ in chunks]

        # Extract chunks
        chunk_list = [c for c, _ in chunks]

        # Reorder: 2nd best, 3rd best, ..., worst, best
        # This puts best at end (most recent in context)
        if len(chunk_list) > 1:
            reordered = chunk_list[1:] + [chunk_list[0]]
            return reordered

        return chunk_list


# Example usage
if __name__ == "__main__":
    # Demo: Parse a Python file
    parser = LayoutParser()
    chunks = parser.parse_python_file(
        Path("example.py"),
        """
def hello(name: str) -> str:
    '''Say hello to someone.'''
    return f"Hello, {name}!"

class Greeter:
    '''A class for greeting people.'''

    def greet(self, name: str) -> str:
        return f"Greetings, {name}!"
"""
    )

    print(f"Parsed {len(chunks)} chunks:")
    for chunk in chunks:
        print(f"  - {chunk.chunk_type}: {chunk.name} (lines {chunk.start_line}-{chunk.end_line})")
