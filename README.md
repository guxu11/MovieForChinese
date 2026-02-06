# Movie Subtitle Platform 🎬

A production-ready platform for transcribing and translating movie subtitles with AI. Upload videos, automatically extract audio, transcribe with Whisper.cpp, translate with GLM, and export videos with burned-in subtitles.

## Features ✨

- 🎥 **Video Upload**: Drag-and-drop or browse to upload video/audio files
- 🔊 **Audio Extraction**: Automatically extracts audio from videos for processing
- 🎤 **Whisper Transcription**: Local transcription using Whisper.cpp (no API costs!)
- 🌐 **AI Translation**: Translate subtitles to 10+ languages using GLM API
- 🔥 **Burned-in Subtitles**: Export videos with Chinese subtitles burned-in
- 📄 **Multiple Formats**: Export SRT and VTT subtitle files
- 🎨 **Modern UI**: Beautiful React + Tailwind CSS interface
- ⚡ **Fast Processing**: Async pipeline with real-time progress updates

## Supported Formats

### Video
- MP4, MKV, AVI, MOV, WMV, FLV, WebM

### Audio
- MP3, WAV, M4A, FLAC, AAC, OGG

## Screenshots

Coming soon!

## Quick Start 🚀

### Prerequisites

- **macOS**: Homebrew (for FFmpeg)
- **Linux**: FFmpeg installed via package manager
- **Python 3.9+**
- **Node.js 18+**
- **4GB+ RAM** recommended

### Installation

```bash
# Clone the repository
git clone <your-repo-url>
cd movie-subtitles

# Run setup script (installs FFmpeg, Whisper.cpp, Python venv, etc.)
./scripts/setup.sh

# or using Make
make setup
```

### Configuration

Edit `.env` file to add your GLM API token:

```bash
# Get your token from: https://open.bigmodel.cn/
GLM_API_TOKEN=your_glm_api_token_here
```

### Running the App

#### Development Mode (Backend + Frontend)

```bash
make dev
```

This starts:
- Backend API at `http://localhost:8000`
- Frontend dev server at `http://localhost:8000` (proxied)

Or run separately:

```bash
# Terminal 1: Backend
make run

# Terminal 2: Frontend
make dev-frontend
```

#### Production Build

```bash
# Build frontend
make build-frontend

# Run backend
make run
```

Access the app at `http://localhost:8000`

## Usage 💡

### Upload a Video

1. Click "Upload File" tab
2. Drag and drop a video or click to browse
3. Select output language (default: Chinese)
4. Enable/disable translation
5. Choose Whisper model size (tiny, base, small, medium, large)
6. Click "Process File"

### Process a Local File

1. Click "Local Path" tab
2. Enter the full path to your video file
3. Configure options
4. Click "Process File"

### Download Results

Once processing completes:
- **SRT**: Download subtitle file
- **VTT**: Download WebVTT subtitle file
- **Preview Video**: Watch video with burned-in subtitles in browser
- **Video**: Download video with subtitles burned-in

## API Documentation 📚

Interactive API docs available at `http://localhost:8000/docs`

### Endpoints

- `GET /` - Web UI
- `GET /health` - Health check
- `GET /api/jobs` - List all jobs
- `GET /api/jobs/{job_id}` - Get job status
- `POST /api/upload` - Upload file for processing
- `POST /api/process-local` - Process local file
- `GET /api/download/{job_id}/{file_type}` - Download output (srt, vtt, video)
- `GET /api/preview/{job_id}` - Preview video with subtitles
- `DELETE /api/jobs/{job_id}` - Delete job

## Project Structure 📁

```
movie-subtitles/
├── backend/
│   ├── main.py              # FastAPI application
│   └── requirements.txt     # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── App.tsx         # Main React component
│   │   └── index.css       # Tailwind styles
│   ├── package.json        # Node dependencies
│   └── vite.config.ts      # Vite config
├── scripts/
│   ├── setup.sh            # Initial setup
│   └── run.sh              # Run backend
├── uploads/                # Uploaded files
├── outputs/                # Generated files
├── models/                 # Whisper models
├── logs/                   # Application logs
├── whisper.cpp/            # Whisper.cpp submodule
├── Makefile               # Build commands
├── .env.example           # Environment template
└── README.md              # This file
```

## Development 👨‍💻

### Backend Development

```bash
# Activate virtual environment
source venv/bin/activate

# Install dependencies
cd backend
pip install -r requirements.txt

# Run backend
python main.py
```

### Frontend Development

```bash
cd frontend
npm install
npm run dev
```

### Code Quality

```bash
# Format backend
make format-backend

# Lint backend
make lint-backend

# Format frontend
make format-frontend

# Lint frontend
make lint-frontend
```

## Testing 🧪

```bash
# Run smoke test with test video
make test
```

This copies a test video and prepares it for processing.

## Troubleshooting 🔧

### FFmpeg not found

```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt-get install ffmpeg

# Fedora
sudo dnf install ffmpeg
```

### Whisper.cpp not built

```bash
cd whisper.cpp
make clean
make
```

### Model download failed

```bash
cd whisper.cpp
./models/download-ggml-model.sh base
cp ggml-base.bin ../models/
```

### Translation not working

- Check that `GLM_API_TOKEN` is set in `.env`
- Get token from: https://open.bigmodel.cn/
- Check logs in `logs/app.log`

### Chinese subtitles display as boxes

This is a font issue. The app automatically tries to use:
- macOS: PingFang, Hiragino Sans GB, Arial Unicode
- Linux: Droid Sans, WQY MicroHei, Noto Sans CJK

Install appropriate Chinese fonts for your system.

## Performance Tips ⚡

- **Tiny model**: Fastest, less accurate (good for testing)
- **Base model**: Good balance (default)
- **Small/Medium/Large**: Better accuracy, slower
- Use larger models for professional results
- Shorter videos process faster

## License 📄

MIT License - feel free to use this for your projects!

## Contributing 🤝

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## Credits 👏

- [Whisper.cpp](https://github.com/ggerganov/whisper.cpp) - Local transcription
- [FastAPI](https://fastapi.tiangolo.com/) - Python web framework
- [Vite](https://vitejs.dev/) - Frontend build tool
- [React](https://react.dev/) - UI library
- [Tailwind CSS](https://tailwindcss.com/) - Styling
- [FFmpeg](https://ffmpeg.org/) - Video processing
- [GLM API](https://open.bigmodel.cn/) - Translation service

## Support 💬

For issues or questions:
- Open an issue on GitHub
- Check the troubleshooting section
- Review logs in `logs/app.log`

---

Made with ❤️ for movie lovers everywhere!
