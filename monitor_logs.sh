#!/bin/bash
#
# CXLLM Log Monitor
# Displays live logs from the running CXLLM pipeline
#

echo "================================================================================"
echo "CXLLM Live Log Monitor"
echo "================================================================================"
echo ""
echo "Monitoring CXLLM system logs in real-time..."
echo "Press Ctrl+C to exit"
echo ""
echo "================================================================================"
echo ""

# Check if log directory exists
LOG_DIR="c:/Users/darkt/cxllm/logs/system_logs"

if [ -d "$LOG_DIR" ]; then
    # Find the most recent log file
    LATEST_LOG=$(ls -t "$LOG_DIR"/*.log 2>/dev/null | head -1)

    if [ -n "$LATEST_LOG" ]; then
        echo "Following log file: $LATEST_LOG"
        echo ""
        tail -f "$LATEST_LOG" | while IFS= read -r line; do
            # Color-code log levels for better readability
            if [[ "$line" == *"ERROR"* ]]; then
                echo -e "\033[1;31m$line\033[0m"  # Red for errors
            elif [[ "$line" == *"WARNING"* ]]; then
                echo -e "\033[1;33m$line\033[0m"  # Yellow for warnings
            elif [[ "$line" == *"INFO"* ]]; then
                echo -e "\033[1;32m$line\033[0m"  # Green for info
            elif [[ "$line" == *"DEBUG"* ]]; then
                echo -e "\033[1;36m$line\033[0m"  # Cyan for debug
            else
                echo "$line"
            fi
        done
    else
        echo "No log files found yet. System may still be starting..."
        echo ""
        echo "Waiting for logs to be created..."

        # Wait for log file to be created
        while [ ! -f "$LOG_DIR"/*.log ]; do
            sleep 1
        done

        # Restart monitoring
        exec "$0"
    fi
else
    echo "Log directory not found: $LOG_DIR"
    echo ""
    echo "The system might be logging to stderr instead."
    echo "Checking for running CXLLM process..."
    echo ""

    # Try to find and follow the process output
    CXLLM_PID=$(pgrep -f "python.*src/main.py" | head -1)

    if [ -n "$CXLLM_PID" ]; then
        echo "Found CXLLM process (PID: $CXLLM_PID)"
        echo "Note: Process output monitoring requires running the script as the same user."
        echo ""
    else
        echo "No running CXLLM process found."
        echo ""
        echo "Please start CXLLM first with:"
        echo "  export GITHUB_TOKEN=\"your_token\""
        echo "  python src/main.py"
    fi
fi
