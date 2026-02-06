#!/bin/bash

# Movie Subtitle Platform - Setup Script
# This script installs whisper.cpp, ffmpeg, and sets up the environment

set -e

echo "========================================"
echo "Movie Subtitle Platform Setup"
echo "========================================"
echo ""

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_DIR"

# Check if Homebrew is installed (macOS)
if [[ "$OSTYPE" == "darwin"* ]]; then
    echo "🔍 Checking for Homebrew..."
    if ! command -v brew &> /dev/null; then
        echo "❌ Homebrew not found. Installing..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    else
        echo "✅ Homebrew is installed"
    fi

    # Install FFmpeg
    echo ""
    echo "🔍 Checking for FFmpeg..."
    if ! command -v ffmpeg &> /dev/null; then
        echo "⬇️ Installing FFmpeg via Homebrew..."
        brew install ffmpeg
    else
        echo "✅ FFmpeg is already installed: $(ffmpeg -version | head -n 1)"
    fi

    # Install python3 if needed
    echo ""
    echo "🔍 Checking for Python 3..."
    if ! command -v python3 &> /dev/null; then
        echo "⬇️ Installing Python 3 via Homebrew..."
        brew install python
    else
        echo "✅ Python 3 is installed: $(python3 --version)"
    fi
else
    # Linux instructions
    echo "⚠️  You are not on macOS. Please install FFmpeg manually:"
    echo "   Ubuntu/Debian: sudo apt-get install ffmpeg"
    echo "   Fedora: sudo dnf install ffmpeg"
    echo "   Arch: sudo pacman -S ffmpeg"
    echo ""

    if ! command -v ffmpeg &> /dev/null; then
        echo "❌ FFmpeg not found. Please install it before continuing."
        exit 1
    fi
fi

# Create virtual environment
echo ""
echo "🔨 Setting up Python virtual environment..."
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi

# Activate virtual environment
echo "🔌 Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo "⬆️  Upgrading pip..."
pip install --upgrade pip

# Install Python dependencies
echo ""
echo "📦 Installing Python dependencies..."
cd backend
pip install -r requirements.txt
cd ..
echo "✅ Python dependencies installed"

# Clone and build whisper.cpp
echo ""
echo "🔨 Installing whisper.cpp..."
if [ ! -d "whisper.cpp" ]; then
    echo "⬇️ Cloning whisper.cpp repository..."
    git clone https://github.com/ggerganov/whisper.cpp.git
else
    echo "✅ whisper.cpp already cloned"
fi

cd whisper.cpp

# Check if already built
if [ ! -f "main" ]; then
    echo "🔧 Building whisper.cpp..."
    make clean
    make
    echo "✅ whisper.cpp built successfully"
else
    echo "✅ whisper.cpp is already built"
fi

# Download a default model
echo ""
echo "📥 Downloading Whisper 'base' model..."
./models/download-ggml-model.sh base

# Copy model to models directory
if [ ! -d "../models" ]; then
    mkdir -p ../models
fi

if [ -f "ggml-base.bin" ]; then
    cp ggml-base.bin ../models/
    echo "✅ Model copied to models directory"
fi

cd "$PROJECT_DIR"

# Create .env file if it doesn't exist
echo ""
echo "🔧 Setting up environment configuration..."
if [ ! -f ".env" ]; then
    echo "Creating .env file..."
    cat > .env << 'EOF'
# GLM API Configuration (for translation)
# Get your token from: https://open.bigmodel.cn/
GLM_API_TOKEN=your_glm_api_token_here

# Whisper Configuration
WHISPER_MODEL=base

# Server Configuration
MAX_UPLOAD_SIZE=524288000
EOF
    echo "✅ .env file created"
    echo "⚠️  IMPORTANT: Edit .env and add your GLM API token for translation support"
else
    echo "✅ .env file already exists"
fi

# Create necessary directories
echo ""
echo "📁 Creating directories..."
mkdir -p uploads outputs models logs

# Set proper permissions
chmod +x scripts/*.sh 2>/dev/null || true

echo ""
echo "========================================"
echo "✅ Setup Complete!"
echo "========================================"
echo ""
echo "Next steps:"
echo "1. Edit .env and add your GLM API token for translation"
echo "2. Run: ./scripts/run.sh"
echo "3. Open http://localhost:8000 in your browser"
echo ""
echo "For manual activation of the virtual environment:"
echo "  source venv/bin/activate"
echo ""
