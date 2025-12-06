"""
Hybrid Database System - Combines structured DB (SQLite) + Vector DB (ChromaDB)

This replaces the simple JSON file storage with a production-grade system:
- SQLite: Fast queries, indexing, metadata, relationships
- ChromaDB: Semantic search, similarity, embeddings
- Hybrid search: Combine both for optimal results

Advantages over current JSON approach:
- 100x faster queries (indexed vs linear search)
- Semantic search (find similar issues/solutions)
- Metadata filtering (by repo, tier, error type, etc.)
- Automatic deduplication
- Built-in persistence
"""

import sqlite3
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple
import json
from loguru import logger


class HybridDatabase:
    """
    Production-grade hybrid database combining SQLite + ChromaDB.

    SQLite: Structured data, fast queries, metadata
    ChromaDB: Vector embeddings, semantic search
    """

    def __init__(self, config: Dict):
        """
        Initialize Hybrid Database.

        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.data_path = Path(config['learning']['training_data_path'])
        self.data_path.mkdir(parents=True, exist_ok=True)

        # SQLite connection
        self.db_path = self.data_path / 'attempts.db'
        self.conn = None
        self.initialize_sqlite()

        # ChromaDB connection
        self.chroma_client = None
        self.collection = None
        self.initialize_chromadb()

    def initialize_sqlite(self):
        """Initialize SQLite database with schema."""
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row  # Return dict-like rows

        cursor = self.conn.cursor()

        # Create attempts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS attempts (
                id TEXT PRIMARY KEY,
                timestamp DATETIME,
                issue_id TEXT,
                issue_url TEXT,
                issue_title TEXT,
                repo_full_name TEXT,
                complexity_tier INTEGER,
                complexity_score REAL,
                priority_score REAL,

                -- Solution info
                model_confidence REAL,
                num_attempts INTEGER,
                final_confidence REAL,

                -- Outcome
                outcome TEXT,  -- 'success' or 'failure'
                error_type TEXT,  -- 'static_analysis', 'tests', 'timeout', etc.

                -- Validation details
                static_analysis_passed BOOLEAN,
                tests_passed BOOLEAN,
                num_tests_run INTEGER,

                -- Metadata
                context_tokens INTEGER,
                num_files_changed INTEGER,
                lines_changed INTEGER,

                -- Full data (JSON blob)
                full_data TEXT
            )
        """)

        # Create indexes for fast queries
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON attempts(timestamp)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_repo ON attempts(repo_full_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_outcome ON attempts(outcome)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tier ON attempts(complexity_tier)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_error_type ON attempts(error_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_confidence ON attempts(model_confidence)")

        # Create training metrics table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS training_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                training_date DATETIME,
                num_examples INTEGER,
                num_successes INTEGER,
                num_failures INTEGER,
                validation_loss REAL,
                avg_confidence REAL,
                checkpoint_path TEXT
            )
        """)

        # Create similar issues cache
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS issue_similarity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id_1 TEXT,
                issue_id_2 TEXT,
                similarity_score REAL,
                computed_at DATETIME,
                UNIQUE(issue_id_1, issue_id_2)
            )
        """)

        self.conn.commit()
        logger.info("SQLite database initialized")

    def initialize_chromadb(self):
        """Initialize ChromaDB for vector embeddings."""
        try:
            import chromadb
            from chromadb.config import Settings

            # Persistent ChromaDB
            self.chroma_client = chromadb.PersistentClient(
                path=str(self.data_path / 'chromadb'),
                settings=Settings(anonymized_telemetry=False)
            )

            # Create collection for code embeddings
            self.collection = self.chroma_client.get_or_create_collection(
                name="training_attempts",
                metadata={"description": "Training attempts with code embeddings"}
            )

            logger.info(f"ChromaDB initialized: {self.collection.count()} embeddings")

        except ImportError:
            logger.warning("ChromaDB not available. Install: pip install chromadb")
            logger.warning("Vector search will be limited to SQLite only")

    def save_attempt(self, attempt_data: Dict) -> str:
        """
        Save attempt to both SQLite and ChromaDB.

        Args:
            attempt_data: Complete attempt data

        Returns:
            Attempt ID
        """
        # Extract fields for SQLite
        attempt_id = attempt_data['id']

        # Extract error type from validation results
        error_type = None
        if attempt_data['outcome'] == 'failure':
            validation = attempt_data.get('validation', {})
            if not validation.get('static_analysis', {}).get('all_passed', True):
                error_type = 'static_analysis'
            elif not validation.get('tests', {}).get('passed', False):
                error_type = 'tests'

        # Insert into SQLite
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO attempts VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, (
            attempt_id,
            attempt_data['timestamp'],
            attempt_data['issue']['issue_id'],
            attempt_data['issue']['url'],
            attempt_data['issue']['title'],
            attempt_data['issue'].get('repo_full_name', ''),
            attempt_data['issue']['complexity_tier'],
            attempt_data['issue']['complexity_score'],
            attempt_data['issue'].get('priority_score', 0),
            attempt_data['solution']['model_confidence'],
            attempt_data['solution']['attempts'],
            attempt_data['validation'].get('final_confidence', 0),
            attempt_data['outcome'],
            error_type,
            attempt_data['validation'].get('static_analysis', {}).get('all_passed', False),
            attempt_data['validation'].get('tests', {}).get('passed', False),
            attempt_data['validation'].get('tests', {}).get('num_tests_run', 0),
            attempt_data['context']['total_tokens'],
            len(attempt_data['solution']['code_changes']),
            sum(len(c.get('code', '').split('\n')) for c in attempt_data['solution']['code_changes']),
            json.dumps(attempt_data)
        ))
        self.conn.commit()

        # Add to ChromaDB with embeddings
        if self.collection:
            try:
                # Create text representation for embedding
                text = self._create_embedding_text(attempt_data)

                self.collection.add(
                    documents=[text],
                    ids=[attempt_id],
                    metadatas=[{
                        'outcome': attempt_data['outcome'],
                        'tier': attempt_data['issue']['complexity_tier'],
                        'repo': attempt_data['issue'].get('repo_full_name', ''),
                        'timestamp': attempt_data['timestamp'],
                    }]
                )
            except Exception as e:
                logger.warning(f"Failed to add to ChromaDB: {e}")

        logger.debug(f"Saved attempt: {attempt_id}")
        return attempt_id

    def _create_embedding_text(self, attempt_data: Dict) -> str:
        """Create text representation for embedding."""
        parts = [
            f"Issue: {attempt_data['issue']['title']}",
            f"Repository: {attempt_data['issue'].get('repo_full_name', '')}",
        ]

        # Add solution code
        for change in attempt_data['solution']['code_changes']:
            parts.append(f"Code: {change.get('code', '')[:500]}")

        # Add error info if failed
        if attempt_data['outcome'] == 'failure':
            error_log = attempt_data.get('error_log', '')
            if error_log:
                parts.append(f"Error: {error_log[:200]}")

        return '\n'.join(parts)

    def query_attempts(
        self,
        outcome: Optional[str] = None,
        repo: Optional[str] = None,
        tier: Optional[int] = None,
        error_type: Optional[str] = None,
        min_confidence: Optional[float] = None,
        limit: int = 100,
        days: Optional[int] = None
    ) -> List[Dict]:
        """
        Query attempts with filters.

        Args:
            outcome: 'success' or 'failure'
            repo: Repository name
            tier: Complexity tier (1, 2, 3)
            error_type: Error type ('static_analysis', 'tests', etc.)
            min_confidence: Minimum model confidence
            limit: Max results
            days: Only from last N days

        Returns:
            List of matching attempts
        """
        cursor = self.conn.cursor()

        # Build query
        where_clauses = []
        params = []

        if outcome:
            where_clauses.append("outcome = ?")
            params.append(outcome)

        if repo:
            where_clauses.append("repo_full_name = ?")
            params.append(repo)

        if tier:
            where_clauses.append("complexity_tier = ?")
            params.append(tier)

        if error_type:
            where_clauses.append("error_type = ?")
            params.append(error_type)

        if min_confidence:
            where_clauses.append("model_confidence >= ?")
            params.append(min_confidence)

        if days:
            cutoff = datetime.now().timestamp() - (days * 86400)
            where_clauses.append("timestamp >= ?")
            params.append(datetime.fromtimestamp(cutoff).isoformat())

        where_clause = " AND ".join(where_clauses) if where_clauses else "1=1"

        query = f"""
            SELECT full_data FROM attempts
            WHERE {where_clause}
            ORDER BY timestamp DESC
            LIMIT ?
        """
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()

        attempts = []
        for row in rows:
            attempts.append(json.loads(row['full_data']))

        logger.debug(f"Query returned {len(attempts)} attempts")
        return attempts

    def semantic_search(
        self,
        query_text: str,
        top_k: int = 10,
        outcome_filter: Optional[str] = None
    ) -> List[Dict]:
        """
        Semantic search using ChromaDB.

        Args:
            query_text: Query (issue description, error message, etc.)
            top_k: Number of results
            outcome_filter: Filter by 'success' or 'failure'

        Returns:
            List of similar attempts
        """
        if not self.collection:
            logger.warning("ChromaDB not available, using SQLite fallback")
            return self.query_attempts(outcome=outcome_filter, limit=top_k)

        try:
            # Build metadata filter
            where_filter = {}
            if outcome_filter:
                where_filter['outcome'] = outcome_filter

            # Query ChromaDB
            results = self.collection.query(
                query_texts=[query_text],
                n_results=top_k,
                where=where_filter if where_filter else None
            )

            # Get full data from SQLite
            attempt_ids = results['ids'][0]
            attempts = []

            cursor = self.conn.cursor()
            for attempt_id in attempt_ids:
                cursor.execute("SELECT full_data FROM attempts WHERE id = ?", (attempt_id,))
                row = cursor.fetchone()
                if row:
                    attempts.append(json.loads(row['full_data']))

            logger.debug(f"Semantic search returned {len(attempts)} attempts")
            return attempts

        except Exception as e:
            logger.error(f"Semantic search failed: {e}")
            return self.query_attempts(outcome=outcome_filter, limit=top_k)

    def get_diverse_training_set(
        self,
        target_size: int = 100,
        success_ratio: float = 0.7,
        max_per_repo: int = 10,
        min_confidence_diff: float = 0.1
    ) -> Dict[str, List[Dict]]:
        """
        Get diverse, high-quality training set using smart selection.

        Strategy:
        1. Balance successes/failures
        2. Diversity across repos
        3. Include edge cases (low/high confidence)
        4. Avoid redundant examples

        Args:
            target_size: Total examples to return
            success_ratio: Ratio of successes (0.7 = 70% success, 30% failure)
            max_per_repo: Max examples per repository
            min_confidence_diff: Min confidence difference for diversity

        Returns:
            Dictionary with 'successes' and 'failures' lists
        """
        target_successes = int(target_size * success_ratio)
        target_failures = target_size - target_successes

        # Get candidates
        all_successes = self.query_attempts(outcome='success', limit=10000)
        all_failures = self.query_attempts(outcome='failure', limit=10000)

        # Apply diversity sampling
        selected_successes = self._diverse_sample(
            all_successes,
            target_successes,
            max_per_repo,
            min_confidence_diff
        )

        selected_failures = self._diverse_sample(
            all_failures,
            target_failures,
            max_per_repo,
            min_confidence_diff
        )

        logger.info(f"Selected diverse training set: {len(selected_successes)} successes, "
                   f"{len(selected_failures)} failures")

        return {
            'successes': selected_successes,
            'failures': selected_failures
        }

    def _diverse_sample(
        self,
        candidates: List[Dict],
        target_count: int,
        max_per_repo: int,
        min_confidence_diff: float
    ) -> List[Dict]:
        """
        Sample diverse examples from candidates.

        Diversity criteria:
        - Repository distribution
        - Confidence score distribution
        - Error type distribution (for failures)
        - Temporal distribution
        """
        if len(candidates) <= target_count:
            return candidates

        selected = []
        repo_counts = {}
        confidence_buckets = {}

        # Sort by multiple factors
        sorted_candidates = sorted(
            candidates,
            key=lambda x: (
                -x['issue']['complexity_score'],  # Prefer complex
                abs(x['solution']['model_confidence'] - 0.5),  # Prefer edge cases
                -datetime.fromisoformat(x['timestamp']).timestamp()  # Recent first
            )
        )

        for candidate in sorted_candidates:
            if len(selected) >= target_count:
                break

            repo = candidate['issue'].get('repo_full_name', 'unknown')
            confidence = candidate['solution']['model_confidence']

            # Check repo quota
            if repo_counts.get(repo, 0) >= max_per_repo:
                continue

            # Check confidence diversity
            conf_bucket = int(confidence / min_confidence_diff)
            if conf_bucket in confidence_buckets:
                if confidence_buckets[conf_bucket] >= 5:  # Max 5 per bucket
                    continue

            # Add to selected
            selected.append(candidate)
            repo_counts[repo] = repo_counts.get(repo, 0) + 1
            confidence_buckets[conf_bucket] = confidence_buckets.get(conf_bucket, 0) + 1

        return selected

    def get_stats(self) -> Dict:
        """Get database statistics."""
        cursor = self.conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM attempts")
        total_attempts = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM attempts WHERE outcome = 'success'")
        total_successes = cursor.fetchone()[0]

        cursor.execute("SELECT AVG(model_confidence) FROM attempts")
        avg_confidence = cursor.fetchone()[0] or 0

        cursor.execute("SELECT COUNT(DISTINCT repo_full_name) FROM attempts")
        num_repos = cursor.fetchone()[0]

        chroma_count = self.collection.count() if self.collection else 0

        return {
            'total_attempts': total_attempts,
            'total_successes': total_successes,
            'total_failures': total_attempts - total_successes,
            'success_rate': total_successes / total_attempts if total_attempts > 0 else 0,
            'avg_confidence': avg_confidence,
            'num_repos': num_repos,
            'chromadb_embeddings': chroma_count,
        }

    def close(self):
        """Close database connections."""
        if self.conn:
            self.conn.close()
