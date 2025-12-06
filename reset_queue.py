"""Quick script to reset failed issues to queued status."""
import json
from pathlib import Path

queue_file = Path("data/issue_queue.json")

# Load queue
with open(queue_file, 'r') as f:
    queue = json.load(f)

# Reset failed issues to queued
count = 0
for issue in queue:
    if issue['status'] == 'failed':
        issue['status'] = 'queued'
        count += 1
        print(f"Reset {issue['issue_id']} to queued")

# Save updated queue
with open(queue_file, 'w') as f:
    json.dump(queue, f, indent=2)

print(f"\nReset {count} issues to queued status")
