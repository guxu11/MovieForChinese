#!/bin/bash

# Movie Subtitle Platform - Run Script
# This script starts the FastAPI server

set -e

echo "========================================"
echo "Movie Subtitle Platform"
echo "========================================"
echo ""

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_DIR"

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "❌ Virtual environment not found. Run ./scripts/setup.sh first."
    exit 1
fi

# Activate virtual environment
echo "🔌 Activating virtual environment..."
source venv/bin/activate

# Check if whisper.cpp exists
if [ ! -d "whisper.cpp" ] || [ ! -f "whisper.cpp/main" ]; then
    echo "⚠️  Warning: whisper.cpp not found or not built. Some features may not work."
    echo "   Run ./scripts/setup.sh to install it."
fi

# Check if FFmpeg is available
if ! command -v ffmpeg &> /dev/null; then
    echo "⚠️  Warning: FFmpeg not found. Some features may not work."
    echo "   Run ./scripts/setup.sh to install it."
fi

# Create necessary directories
mkdir -p uploads outputs models logs

# Start the server
echo ""
echo "🚀 Starting server..."
echo "📍 Web UI: http://localhost:8000"
echo "📍 API Docs: http://localhost:8000/docs"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Run the server
cd backend
python main.py
