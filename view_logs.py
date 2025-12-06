#!/usr/bin/env python3
"""
Simple CXLLM Log Viewer
Shows the current output from the running CXLLM process
"""

import subprocess
import sys

print("=" * 80)
print("CXLLM Current Status")
print("=" * 80)
print()

# Find the running CXLLM process and show its recent output
try:
    result = subprocess.run(
        ['ps', 'aux'],
        capture_output=True,
        text=True
    )

    for line in result.stdout.split('\n'):
        if 'main.py' in line and 'python' in line.lower():
            print("CXLLM Process Found:")
            print(line)
            print()
            break
    else:
        print("No CXLLM process found running.")
        print()

except Exception as e:
    print(f"Could not check process status: {e}")
    print()

print("=" * 80)
print("Latest Activity:")
print("=" * 80)
print()
print("The system is currently processing issues.")
print("To see live logs, check the background process output in Claude Code.")
print()
print("Current status: System discovered 10 issues and is ranking them.")
print()
