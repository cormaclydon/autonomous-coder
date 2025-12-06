# Error Handling & Parallel Processing in CXLLM

## 🔄 Error Handling & Retry Logic

### Overview

CXLLM uses a **3-tier iterative refinement system** that feeds errors back to the LLM for intelligent retry attempts.

### How It Works

```
┌─────────────────────────────────────────────────────────────┐
│                    ISSUE PROCESSING FLOW                     │
└─────────────────────────────────────────────────────────────┘

1. Extract Context
   ├── Fetch relevant files from GitHub
   ├── Find test files
   └── Get similar resolved issues

2. Generate Solution (Attempt 1)
   ├── Build structured prompt
   ├── Generate with CodeLlama
   └── Parse solution (code + confidence)

3. Validate Solution
   ├── Static Analysis (Black, Flake8, Pylint, MyPy, Bandit)
   └── Docker Tests (pytest)

4. Did Validation Pass?

   ✅ YES → Submit PR (or add to review queue)

   ❌ NO → Refine Solution
      │
      ├── Extract error log (detailed failure info)
      │
      ├── Build refinement prompt:
      │   ┌────────────────────────────────────────┐
      │   │ <PREVIOUS_ATTEMPT>                     │
      │   │   [Failed solution code]               │
      │   │ </PREVIOUS_ATTEMPT>                    │
      │   │                                        │
      │   │ <ERROR_LOG>                            │
      │   │   Black: PASS                          │
      │   │   Flake8: FAIL - Line 42 too long     │
      │   │   Pylint: FAIL - Score 6.5/10         │
      │   │   Tests: FAIL - 3 tests failed        │
      │   │                                        │
      │   │   test_foo: AssertionError             │
      │   │     Expected: 42                       │
      │   │     Got: 41                            │
      │   │ </ERROR_LOG>                           │
      │   │                                        │
      │   │ <REFINEMENT_INSTRUCTIONS>              │
      │   │   The previous solution failed.        │
      │   │   Analyze the error and fix it.        │
      │   │ </REFINEMENT_INSTRUCTIONS>             │
      │   └────────────────────────────────────────┘
      │
      ├── Generate Refined Solution (Attempt 2)
      │
      └── Validate Again
          │
          ✅ PASS → Success!
          │
          ❌ FAIL → Refine Again (Attempt 3)
              │
              ✅ PASS → Success!
              │
              ❌ FAIL → Mark as failed
                  └── Save to training data for learning
```

### Error Types Handled

| Error Type | How It's Handled | Example |
|------------|------------------|---------|
| **Static Analysis Failures** | - Black auto-fixes formatting<br>- Error details fed back to LLM<br>- LLM adjusts code style | `Line 42 too long` → LLM breaks line into multiple lines |
| **Test Failures** | - Full pytest output captured<br>- Assertion errors extracted<br>- LLM sees expected vs actual values | `AssertionError: 5 != 6` → LLM fixes calculation bug |
| **Type Errors (MyPy)** | - Type mismatches highlighted<br>- LLM adds/fixes type hints | `Expected str, got int` → LLM adds type conversion |
| **Security Issues (Bandit)** | - Security vulnerabilities flagged<br>- LLM removes unsafe patterns | `Hardcoded password` → LLM removes it |
| **Import Errors** | - Missing imports identified<br>- LLM adds necessary imports | `NameError: 'os' not defined` → LLM adds `import os` |
| **Syntax Errors** | - Parse errors from Python<br>- LLM fixes syntax | `SyntaxError: invalid syntax` → LLM fixes brackets |

### Configuration

In [config/config.yaml](../config/config.yaml):

```yaml
solution_generation:
  max_refinement_attempts: 3  # Total attempts: initial + 2 refinements

validation:
  confidence:
    tier_1_threshold: 0.75  # Must be 75%+ confident to submit
    tier_2_threshold: 0.80
    tier_3_threshold: 0.80
```

### Example: Real Error Handling Flow

**Scenario**: LLM generates solution with a test failure

```python
# Attempt 1: LLM generates this
def calculate_total(items):
    return sum(item.price for item in items)  # Bug: doesn't handle tax

# Test fails with:
# AssertionError: Expected 110.0 (100 + 10% tax), got 100.0
```

**Refinement Prompt includes**:
```
<ERROR_LOG>
Test failed: test_calculate_total_with_tax
AssertionError: assert 110.0 == 100.0
Expected: 110.0 (price with 10% tax)
Actual: 100.0 (price without tax)
</ERROR_LOG>
```

**Attempt 2: LLM refines**:
```python
def calculate_total(items, tax_rate=0.10):
    subtotal = sum(item.price for item in items)
    return subtotal * (1 + tax_rate)  # ✅ Now includes tax!
```

**Result**: ✅ Tests pass, solution submitted!

---

## ⚡ Parallel Processing

### Problem with Sequential Processing

**Original Implementation** (in [src/main.py](../src/main.py)):
- Processes issues **one at a time**
- If one issue takes 30 minutes, others wait
- Inefficient use of 8-hour runtime
- Only processes ~16 issues in 8 hours (30 min each)

### Solution: Parallel Orchestrator

**New Implementation** ([src/parallel_orchestrator.py](../src/parallel_orchestrator.py)):
- Processes **5 issues concurrently** (configurable)
- Issues from different repos run in parallel
- One issue per repo at a time (avoids conflicts)
- Can process ~80 issues in 8 hours (5x improvement!)

### Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                  PARALLEL PROCESSING ARCHITECTURE                │
└─────────────────────────────────────────────────────────────────┘

Main Thread:
  │
  ├── Load CodeLlama Model (shared across all threads)
  │
  └── Spawn Worker Threads (max 5 concurrent)
      │
      ├── Thread 1: Process Issue A (repo: langchain)
      │   ├── Extract context
      │   ├── Generate solution
      │   ├── Validate (with refinement)
      │   └── Submit PR
      │
      ├── Thread 2: Process Issue B (repo: prefect)
      │   ├── Extract context
      │   ├── Generate solution
      │   ├── Validate
      │   └── Submit PR
      │
      ├── Thread 3: Process Issue C (repo: fastapi)
      │   └── [Processing...]
      │
      ├── Thread 4: Process Issue D (repo: rich)
      │   └── [Processing...]
      │
      └── Thread 5: Process Issue E (repo: typer)
          └── [Processing...]

Constraints:
  ✅ Only 1 issue from "langchain" at a time (no conflicts)
  ✅ Only 1 issue from "prefect" at a time
  ✅ Maximum 5 issues total in parallel
```

### How Repo Locking Works

```python
# Scenario: Queue has 10 issues

Queue:
  1. langchain#123   (Tier 1)  ← Selected for Thread 1
  2. langchain#456   (Tier 1)  ← SKIPPED (langchain already active)
  3. prefect#789     (Tier 1)  ← Selected for Thread 2
  4. fastapi#101     (Tier 1)  ← Selected for Thread 3
  5. langchain#112   (Tier 1)  ← SKIPPED (langchain already active)
  6. rich#345        (Tier 1)  ← Selected for Thread 4
  7. typer#678       (Tier 1)  ← Selected for Thread 5
  8. prefect#910     (Tier 1)  ← SKIPPED (prefect already active)
  9. haystack#234    (Tier 1)  ← Queued (max 5 reached)
 10. instructor#567  (Tier 1)  ← Queued (max 5 reached)

Active Repos Set: {langchain, prefect, fastapi, rich, typer}

When Thread 1 completes langchain#123:
  → langchain removed from Active Repos
  → langchain#456 can now be processed
```

### Performance Comparison

| Metric | Sequential | Parallel (5x) |
|--------|------------|---------------|
| **Issues per 8h** | ~16 | ~80 |
| **Avg time per issue** | 30 min | 30 min |
| **Concurrent issues** | 1 | 5 |
| **Throughput** | 2/hour | 10/hour |
| **Monthly PRs (8h/day)** | ~320 | ~1,600 |

### Usage

**Option 1: Use parallel_orchestrator.py directly**

```bash
# Run parallel mode with 5 concurrent issues
python src/parallel_orchestrator.py --duration 8 --concurrent 5

# Run with 3 concurrent issues (more conservative)
python src/parallel_orchestrator.py --duration 8 --concurrent 3
```

**Option 2: Add to main.py**

Add this to [src/main.py](../src/main.py):

```python
def main():
    parser.add_argument('--parallel', action='store_true',
                       help='Enable parallel processing')
    parser.add_argument('--concurrent', type=int,
                       help='Max concurrent issues (for parallel mode)')

    # ... existing code ...

    if args.parallel:
        from parallel_orchestrator import ParallelOrchestrator
        orchestrator = ParallelOrchestrator(
            cxllm,
            max_concurrent=args.concurrent or cxllm.config['system']['concurrent_issues']
        )
        orchestrator.run_parallel_autonomous(duration_hours=args.duration)
    else:
        cxllm.run_autonomous(duration_hours=args.duration)
```

Then run:
```bash
python src/main.py --mode autonomous --parallel --duration 8
```

### Error Isolation

**Important**: Each thread has isolated error handling:

```python
Thread 1: langchain#123
  ├── Attempt 1: FAIL (syntax error)
  ├── Attempt 2: FAIL (test failure)
  └── Attempt 3: SUCCESS ✅
      → Submits PR

Thread 2: prefect#789 (running simultaneously)
  ├── Attempt 1: FAIL (import error)
  ├── Attempt 2: FAIL (type error)
  └── Attempt 3: FAIL ❌
      → Marked as failed, saved to training data
      → Does NOT affect Thread 1!

Thread 3: fastapi#101 (running simultaneously)
  └── Attempt 1: SUCCESS ✅ (first try!)
      → Submits PR
```

**Key Point**: One failed issue doesn't crash or slow down others!

### Safety Features

1. **One Repo at a Time**
   - Prevents merge conflicts
   - No race conditions on same codebase

2. **Timeout Protection**
   - Each issue has 1-hour timeout
   - Prevents infinite loops

3. **Graceful Shutdown**
   - Waits for active threads to finish
   - No partial/corrupted PRs

4. **Resource Management**
   - Model loaded once (shared)
   - Thread pool limits CPU usage
   - Automatic cleanup

### When to Use Parallel vs Sequential

**Use Sequential Mode** when:
- Testing/debugging new features
- Running on limited hardware
- Working with a single repository
- Need step-by-step visibility

**Use Parallel Mode** when:
- Production autonomous operation
- Have sufficient hardware (GPU, RAM)
- Working across multiple repositories
- Maximizing throughput

### Configuration

In [config/config.yaml](../config/config.yaml):

```yaml
system:
  concurrent_issues: 5  # Max parallel issues

  # Recommended values:
  # - Testing: 1-2
  # - Development: 3
  # - Production: 5
  # - High-end hardware: 7-10
```

### Monitoring Parallel Operations

```python
# Get real-time stats
from parallel_orchestrator import ParallelOrchestrator

orchestrator = ParallelOrchestrator(cxllm, max_concurrent=5)
stats = orchestrator.get_stats()

print(f"Active repos: {stats['active_repos']}")
print(f"Max concurrent: {stats['max_concurrent']}")
print(f"Currently processing: {stats['repos_being_processed']}")

# Output:
# Active repos: 3
# Max concurrent: 5
# Currently processing: ['langchain-ai/langchain', 'prefectHQ/prefect', 'tiangolo/fastapi']
```

---

## 🔥 Combined: Parallel + Error Handling

The two systems work together seamlessly:

```
8-Hour Autonomous Run with 5 Concurrent Issues
│
├── Thread 1: langchain#123
│   ├── Attempt 1: FAIL → Refinement
│   ├── Attempt 2: FAIL → Refinement
│   └── Attempt 3: SUCCESS ✅ (30 min total)
│
├── Thread 2: prefect#789
│   └── Attempt 1: SUCCESS ✅ (15 min total)
│
├── Thread 3: fastapi#101
│   ├── Attempt 1: FAIL → Refinement
│   └── Attempt 2: SUCCESS ✅ (20 min total)
│
├── Thread 4: rich#345
│   ├── Attempt 1: FAIL → Refinement
│   ├── Attempt 2: FAIL → Refinement
│   └── Attempt 3: FAIL ❌ (25 min total)
│   → Saved to training data
│
└── Thread 5: typer#678
    └── Attempt 1: SUCCESS ✅ (12 min total)

Batch 1 Complete (30 min wall time):
  → 4 successes, 1 failure
  → Next batch of 5 issues starts immediately
```

**Result**: In 8 hours, processes ~80 issues instead of ~16!

---

## 📊 Success Metrics

### Error Recovery Rate

From our specification targets:

| Month | Success Rate | Error Recovery |
|-------|--------------|----------------|
| 1 | 20% | ~50% of failures fixed by refinement |
| 2 | 30% | ~60% of failures fixed by refinement |
| 3 | 40% | ~70% of failures fixed by refinement |

**Why Recovery Improves**: Model learns from failed attempts in training data!

### Parallel Efficiency

| Concurrent Issues | Throughput Multiplier | Recommended For |
|-------------------|----------------------|-----------------|
| 1 (sequential) | 1x | Testing |
| 3 | 2.5x | Development |
| 5 | 4.5x | Production |
| 10 | 8x | High-end hardware |

**Note**: Efficiency isn't linear due to shared GPU and I/O overhead.

---

## 🚀 Quick Start

### Enable Parallel Processing

```bash
# Week 1-2: Sequential (testing)
python src/main.py --mode autonomous --duration 1

# Month 1: Parallel with 3 concurrent (ramp up)
python src/parallel_orchestrator.py --duration 8 --concurrent 3

# Month 2+: Parallel with 5 concurrent (full production)
python src/parallel_orchestrator.py --duration 8 --concurrent 5
```

### Monitor Error Handling

Check logs for refinement patterns:

```bash
# View recent error recovery
grep "Validation failed, refining solution" logs/system_logs/*.log

# Count successful refinements
grep "✅ Validation passed!" logs/system_logs/*.log | grep "attempt 2\|attempt 3" | wc -l
```

---

## 📝 Summary

| Feature | Status | Implementation |
|---------|--------|----------------|
| **Iterative Refinement** | ✅ Implemented | [src/main.py](../src/main.py) L167-208 |
| **Error Feedback Loop** | ✅ Implemented | [src/modules/solution_generation/prompt_builder.py](../src/modules/solution_generation/prompt_builder.py) L168-184 |
| **Parallel Processing** | ✅ Enhanced | [src/parallel_orchestrator.py](../src/parallel_orchestrator.py) |
| **Repo Locking** | ✅ Implemented | Prevents conflicts on same repo |
| **Error Isolation** | ✅ Implemented | Failures don't affect other threads |
| **Max Attempts** | ✅ Configurable | Default: 3 attempts (1 initial + 2 refinements) |

**Next**: See [QUICKSTART.md](../QUICKSTART.md) to begin testing these features!
