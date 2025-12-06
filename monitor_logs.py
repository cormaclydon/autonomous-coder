#!/usr/bin/env python3
"""
CXLLM Log Monitor
Displays live logs from the running CXLLM pipeline with color-coded output
"""

import sys
import time
import os
from pathlib import Path
from datetime import datetime

# ANSI color codes
COLORS = {
    'RED': '\033[1;31m',
    'YELLOW': '\033[1;33m',
    'GREEN': '\033[1;32m',
    'CYAN': '\033[1;36m',
    'BLUE': '\033[1;34m',
    'MAGENTA': '\033[1;35m',
    'WHITE': '\033[1;37m',
    'RESET': '\033[0m',
    'BOLD': '\033[1m',
}

# Disable colors on Windows if not supported
if sys.platform == 'win32':
    import os
    os.system('color')  # Enable ANSI colors on Windows 10+


def colorize(text, level):
    """Add color to log text based on level"""
    if 'ERROR' in level.upper():
        return f"{COLORS['RED']}{text}{COLORS['RESET']}"
    elif 'WARNING' in level.upper() or 'WARN' in level.upper():
        return f"{COLORS['YELLOW']}{text}{COLORS['RESET']}"
    elif 'INFO' in level.upper():
        return f"{COLORS['GREEN']}{text}{COLORS['RESET']}"
    elif 'DEBUG' in level.upper():
        return f"{COLORS['CYAN']}{text}{COLORS['RESET']}"
    elif 'SUCCESS' in level.upper() or 'PASS' in level.upper():
        return f"{COLORS['BLUE']}{text}{COLORS['RESET']}"
    else:
        return text


def print_header():
    """Print monitor header"""
    print("=" * 80)
    print(f"{COLORS['BOLD']}CXLLM Live Log Monitor{COLORS['RESET']}")
    print("=" * 80)
    print()
    print("Monitoring CXLLM system logs in real-time...")
    print(f"{COLORS['CYAN']}Press Ctrl+C to exit{COLORS['RESET']}")
    print()
    print("=" * 80)
    print()


def tail_file(filepath, lines=50):
    """
    Tail a file and follow new lines (like tail -f)

    Args:
        filepath: Path to log file
        lines: Number of initial lines to show
    """
    print(f"Following: {filepath}")
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    try:
        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            # Go to end of file
            f.seek(0, 2)
            file_size = f.tell()

            # Read last N lines
            if file_size > 0:
                # Simple approach: read last 10KB and split
                seek_pos = max(0, file_size - 10240)
                f.seek(seek_pos)
                initial_lines = f.readlines()

                # Print last N lines
                for line in initial_lines[-lines:]:
                    line = line.rstrip()
                    # Detect log level
                    if 'ERROR' in line:
                        print(colorize(line, 'ERROR'))
                    elif 'WARNING' in line or 'WARN' in line:
                        print(colorize(line, 'WARNING'))
                    elif 'INFO' in line:
                        print(colorize(line, 'INFO'))
                    elif 'DEBUG' in line:
                        print(colorize(line, 'DEBUG'))
                    elif 'PASS' in line or 'SUCCESS' in line:
                        print(colorize(line, 'SUCCESS'))
                    else:
                        print(line)

            print()
            print(f"{COLORS['MAGENTA']}--- Live tail started ---{COLORS['RESET']}")
            print()

            # Now follow the file
            while True:
                line = f.readline()
                if line:
                    line = line.rstrip()
                    # Detect log level
                    if 'ERROR' in line:
                        print(colorize(line, 'ERROR'))
                    elif 'WARNING' in line or 'WARN' in line:
                        print(colorize(line, 'WARNING'))
                    elif 'INFO' in line:
                        print(colorize(line, 'INFO'))
                    elif 'DEBUG' in line:
                        print(colorize(line, 'DEBUG'))
                    elif 'PASS' in line or 'SUCCESS' in line:
                        print(colorize(line, 'SUCCESS'))
                    else:
                        print(line)
                    sys.stdout.flush()
                else:
                    time.sleep(0.1)  # Wait a bit before checking again

    except KeyboardInterrupt:
        print()
        print(f"{COLORS['YELLOW']}Monitoring stopped by user{COLORS['RESET']}")
        sys.exit(0)
    except Exception as e:
        print(f"{COLORS['RED']}Error reading log file: {e}{COLORS['RESET']}")
        sys.exit(1)


def find_latest_log(log_dir):
    """Find the most recent log file"""
    log_path = Path(log_dir)

    if not log_path.exists():
        return None

    log_files = list(log_path.glob('*.log'))

    if not log_files:
        return None

    # Sort by modification time
    log_files.sort(key=lambda x: x.stat().st_mtime, reverse=True)

    return log_files[0]


def main():
    """Main entry point"""
    print_header()

    # Check for log directory
    log_dir = Path("c:/Users/darkt/cxllm/logs/system_logs")

    if not log_dir.exists():
        print(f"{COLORS['YELLOW']}Log directory not found: {log_dir}{COLORS['RESET']}")
        print()
        print("Creating log directory...")
        log_dir.mkdir(parents=True, exist_ok=True)
        print(f"{COLORS['GREEN']}Created: {log_dir}{COLORS['RESET']}")
        print()

    # Find latest log file
    latest_log = find_latest_log(log_dir)

    if latest_log:
        tail_file(latest_log)
    else:
        print(f"{COLORS['YELLOW']}No log files found yet.{COLORS['RESET']}")
        print()
        print("Waiting for CXLLM to create log files...")
        print(f"{COLORS['CYAN']}(Checking every 2 seconds...){COLORS['RESET']}")
        print()

        # Wait for log file to be created
        try:
            while True:
                latest_log = find_latest_log(log_dir)
                if latest_log:
                    print(f"{COLORS['GREEN']}Found log file: {latest_log}{COLORS['RESET']}")
                    print()
                    tail_file(latest_log)
                    break
                time.sleep(2)
        except KeyboardInterrupt:
            print()
            print(f"{COLORS['YELLOW']}Monitoring stopped by user{COLORS['RESET']}")
            sys.exit(0)


if __name__ == '__main__':
    main()
