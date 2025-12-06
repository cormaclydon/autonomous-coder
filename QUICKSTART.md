# CXLLM - Quick Start Guide

This guide will help you get CXLLM up and running in under 30 minutes.

## Prerequisites

- **Hardware**:
  - GPU: NVIDIA RTX 4070 (8GB VRAM) or similar
  - RAM: 32GB recommended
  - Storage: At least 100GB free (24TB drive for production)

- **Software**:
  - Python 3.11+
  - Git
  - Docker (for testing)
  - CUDA drivers (for GPU acceleration)

## Step 1: Installation

```bash
# Clone repository
git clone https://github.com/cxtai/cxllm.git
cd cxllm

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install in development mode
pip install -e .
```

## Step 2: Configuration

```bash
# Copy example environment file
cp .env.example .env

# Edit .env and add your GitHub token
# Get token from: https://github.com/settings/tokens
# Required scopes: repo, read:org
```

Edit `.env`:
```
GITHUB_TOKEN=ghp_your_token_here
```

## Step 3: Download Base Model (Optional for Week 1-2)

For immediate testing, you can skip this step and use a smaller model or mock responses.

For production:
```bash
# Download CodeLlama 13B (~26GB)
python -c "
from transformers import AutoModelForCausalLM, AutoTokenizer
model_name = 'codellama/CodeLlama-13b-instruct-hf'
print('Downloading model...')
model = AutoModelForCausalLM.from_pretrained(model_name)
tokenizer = AutoTokenizer.from_pretrained(model_name)
model.save_pretrained('data/models/base_codelama_13b')
tokenizer.save_pretrained('data/models/base_codelama_13b')
print('Model downloaded successfully!')
"
```

## Step 4: Test Issue Discovery

Test that issue discovery works:

```bash
# Run stats mode to test configuration
python src/main.py --mode stats

# This should show:
# - Queue statistics
# - PR review queue status
```

## Step 5: Discover Your First Issues

```bash
# Run issue discovery (creates queue, doesn't solve yet)
python -c "
import os
os.environ['GITHUB_TOKEN'] = 'your_token_here'

from src.main import CXLLM
cxllm = CXLLM()

# Discover issues
issues = cxllm.issue_discoverer.discover_issues(target_count=5)
ranked = cxllm.queue_manager.process_and_rank_issues(issues)
cxllm.queue_manager.update_queue(ranked)

# Show results
cxllm.show_stats()
"
```

## Step 6: Run Autonomous Mode (Full System)

**Important**: This requires the CodeLlama model to be downloaded (Step 3).

```bash
# Run for 1 hour (test mode)
python src/main.py --mode autonomous --duration 1

# Run for full 8 hours (production)
python src/main.py --mode autonomous --duration 8
```

## Expected Output

During autonomous mode, you'll see:

```
[INFO] Starting autonomous mode for 1 hours
[INFO] Loading CodeLlama model...
[INFO] ============================================================
[INFO] Iteration 1 - 2024-12-03 14:30:00
[INFO] ============================================================

[INFO] Step 1: Discovering new issues...
[INFO] Discovered 10 total issues
[INFO] Ranked 10 issues successfully
[INFO] Queue updated. Total issues: 10

[INFO] Step 2: Getting next issue from queue...
[INFO] Step 3: Extracting context for Textualize/rich#123...
[INFO] Context extracted: 3 files, 7542 tokens

[INFO] Step 4: Generating solution for Textualize/rich#123...
[INFO] Solution generated with confidence: 0.85

[INFO] Step 5: Validating solution for Textualize/rich#123...
[INFO] Validation attempt 1/3
[INFO] ✅ Validation passed!

[INFO] ✅ SUCCESS: Textualize/rich#123
[INFO] Adding to human review queue...
```

## Step 7: Review Pending PRs

After autonomous mode creates some solutions:

```bash
# View pending PRs for review
python src/main.py --mode review

# This shows all PRs awaiting human approval
```

Review PRs by editing `data/pr_review_queue.json` and changing status from `"pending_review"` to `"approved"`.

Then submit approved PRs:
```bash
python -c "
from src.main import CXLLM
cxllm = CXLLM()

approved = [pr for pr in cxllm.review_queue.get_pending_prs() if pr.get('status') == 'approved']

for pr_data in approved:
    pr_url = cxllm.pr_manager.submit_pr(pr_data)
    print(f'Submitted: {pr_url}')
"
```

## Step 8: Daily Retraining (Month 1+)

After collecting some training data:

```bash
# Run manual retraining
python src/main.py --mode train

# Or schedule automatic nightly retraining
# (Add to crontab or Windows Task Scheduler):
# 0 2 * * * cd /path/to/cxllm && python src/main.py --mode train
```

## Troubleshooting

### Issue: "GITHUB_TOKEN environment variable not set"
**Solution**: Make sure you've set `GITHUB_TOKEN` in your `.env` file and it's properly formatted.

### Issue: "Model not found" or CUDA errors
**Solution**:
- Verify GPU drivers are installed: `nvidia-smi`
- Ensure you have enough VRAM (8GB minimum)
- Try running without GPU: Edit config.yaml and set `load_in_4bit: false`

### Issue: "Rate limit exceeded"
**Solution**: The system is hitting GitHub API limits. This is normal. Wait an hour or reduce `max_requests_per_hour` in config.yaml.

### Issue: Docker tests failing
**Solution**: Ensure Docker is running: `docker ps`. If Docker is not needed, disable it in config.yaml: `docker: enabled: false`

## Next Steps

1. **Week 1-2**: Focus on Issue Discovery and Context Extraction
   - Verify issue discovery works for 3-5 target repositories
   - Test context extraction on sample issues
   - Validate static analysis tools are working

2. **Week 3-4**: Add Solution Generation
   - Download and test CodeLlama model
   - Generate solutions for Tier 1 issues
   - Iterate on prompt engineering

3. **Month 1**: Full Automation
   - Run autonomous mode daily (6-8 hours)
   - Review and submit PRs nightly
   - Enable daily retraining

4. **Month 2+**: Scale and Optimize
   - Expand to Tier 2 issues
   - Optimize context extraction
   - Track success metrics

## Configuration Tips

- **Start Conservative**: Begin with Tier 1 issues only (complexity_tier: 1)
- **Limit Concurrency**: Set `concurrent_issues: 2` initially
- **Enable Human Review**: Keep `human_review: enabled: true` until Month 4
- **Monitor Closely**: Check logs in `logs/` directory regularly

## Getting Help

- **Documentation**: See `docs/` directory for detailed module documentation
- **Issues**: Report bugs at https://github.com/cxtai/cxllm/issues
- **Contact**: engineering@cxtai.com

## Success Criteria

By end of Week 2, you should have:
- ✅ 20+ issues discovered and ranked
- ✅ Context extraction working for Tier 1 issues
- ✅ Static analysis running successfully

By end of Month 1, you should have:
- ✅ First PR submitted and pending review
- ✅ Daily autonomous runs working smoothly
- ✅ Training data being collected

Good luck! 🚀
