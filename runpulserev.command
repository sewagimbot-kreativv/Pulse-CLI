#!/bin/bash
# Get the directory of this script
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$DIR"

echo "============================================="
echo " Starting Pulse Bot with Interactive Charts..."
echo "============================================="

# Ensure virtual env is activated
if [ ! -d ".venv" ]; then
    echo "Error: .venv virtual environment not found."
    echo "Please make sure installation completed successfully."
    read -p "Press enter to exit..."
    exit 1
fi

source .venv/bin/activate

# Clean up any orphan process running on port 8402 before starting
EXISTING_PID=$(lsof -ti :8402 2>/dev/null)
if [ -n "$EXISTING_PID" ]; then
    echo "Cleaning up previous server instance (PID: $EXISTING_PID)..."
    kill -9 $EXISTING_PID 2>/dev/null
    sleep 0.5
fi

# Start the interactive chart web server in the background
echo "Starting local chart host on http://localhost:8402..."
python3 pulse/web/server.py > /dev/null 2>&1 &
SERVER_PID=$!

# Register cleanup function to terminate the server on exit
cleanup() {
    echo ""
    echo "Stopping local chart server (PID: $SERVER_PID)..."
    kill $SERVER_PID > /dev/null 2>&1
    exit 0
}
trap cleanup EXIT INT TERM

# Wait for server to spin up, then open browser
sleep 1.5
echo "Opening browser to Interactive Charts..."
open "http://localhost:8402/?ticker=IHSG"

# Launch the terminal bot TUI
echo "Launching Pulse CLI Terminal Bot..."
python3 -m pulse.cli.app

# After TUI exits, cleanup trap runs and terminates server
