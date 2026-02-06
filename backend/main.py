"""
Movie Subtitle Platform - FastAPI Backend
A production-leaning platform for transcribing and translating movie subtitles.
"""

import os
import shutil
import subprocess
import json
import asyncio
import platform
from pathlib import Path
from typing import Optional, List
from datetime import datetime
import logging
import aiofiles

from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

# Paths
BASE_DIR = Path(__file__).parent.parent
UPLOADS_DIR = BASE_DIR / 'uploads'
OUTPUTS_DIR = BASE_DIR / 'outputs'
MODELS_DIR = BASE_DIR / 'models'
LOGS_DIR = BASE_DIR / 'logs'
WHISPER_CPP_DIR = BASE_DIR / 'whisper.cpp'

# Create directories
for dir_path in [UPLOADS_DIR, OUTPUTS_DIR, MODELS_DIR, LOGS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)

# Configure logging (after creating logs directory)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOGS_DIR / 'app.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Settings
class Settings(BaseSettings):
    glm_api_token: str = ""
    glm_api_base: str = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    whisper_model: str = "base"
    max_upload_size: int = 500 * 1024 * 1024  # 500MB
    allowed_video_extensions: set = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm'}
    allowed_audio_extensions: set = {'.mp3', '.wav', '.m4a', '.flac', '.aac', '.ogg'}

    class Config:
        env_file = BASE_DIR / '.env'
        env_file_encoding = 'utf-8'

settings = Settings()

# Check for required dependencies
FFMPEG_AVAILABLE = shutil.which('ffmpeg') is not None
WHISPER_AVAILABLE = (WHISPER_CPP_DIR / 'build' / 'bin' / 'whisper-cli').exists()

logger.info(f"FFmpeg available: {FFMPEG_AVAILABLE}")
logger.info(f"Whisper.cpp available: {WHISPER_AVAILABLE}")

# Initialize FastAPI
app = FastAPI(
    title="Movie Subtitle Platform",
    description="Transcribe and translate movie subtitles with local whisper.cpp",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Templates (for dev mode)
templates = None
if (BASE_DIR / 'frontend' / 'templates').exists():
    templates = Jinja2Templates(directory=str(BASE_DIR / 'frontend' / 'templates'))

# Pydantic models
class SubtitleRequest(BaseModel):
    target_language: str = Field(default="auto", description="Target language for translation (or 'auto' to keep original)")
    translate: bool = Field(default=False, description="Whether to translate the subtitles")
    model_size: str = Field(default="base", description="Whisper model size (tiny, base, small, medium, large)")

class ProcessingStatus(BaseModel):
    job_id: str
    status: str  # pending, processing, completed, failed
    progress: int  # 0-100
    message: str
    output_files: Optional[List[str]] = None
    error: Optional[str] = None

# Job storage (in production, use Redis/DB)
jobs = {}

# Helper functions
def generate_job_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")

def get_file_extension(filename: str) -> str:
    return Path(filename).suffix.lower()

def is_valid_video_file(filename: str) -> bool:
    return get_file_extension(filename) in settings.allowed_video_extensions

def is_valid_audio_file(filename: str) -> bool:
    return get_file_extension(filename) in settings.allowed_audio_extensions

def format_timestamp(seconds: float) -> str:
    """Convert seconds to SRT timestamp format (HH:MM:SS,mmm)"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_timestamp_vtt(seconds: float) -> str:
    """Convert seconds to WebVTT timestamp format (HH:MM:SS.mmm)"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

async def extract_audio(video_path: Path, audio_path: Path) -> bool:
    """Extract audio from video using ffmpeg"""
    try:
        logger.info(f"Extracting audio from {video_path}")
        cmd = [
            'ffmpeg', '-i', str(video_path),
            '-vn', '-acodec', 'pcm_s16le',
            '-ar', '16000', '-ac', '1',
            '-y', str(audio_path)
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            logger.error(f"FFmpeg error: {stderr.decode()}")
            return False

        logger.info(f"Audio extracted successfully to {audio_path}")
        return True
    except Exception as e:
        logger.error(f"Error extracting audio: {e}")
        return False

async def transcribe_with_whisper(audio_path: Path, model_size: str) -> Optional[dict]:
    """Transcribe audio using whisper.cpp"""
    try:
        logger.info(f"Transcribing with whisper.cpp using model: {model_size}")

        # Check if model exists, download if needed
        model_path = MODELS_DIR / f"ggml-{model_size}.bin"
        if not model_path.exists():
            logger.info(f"Model not found, downloading: {model_size}")
            download_cmd = [
                str(WHISPER_CPP_DIR / 'models' / 'download-ggml-model.sh'),
                model_size
            ]
            download_process = await asyncio.create_subprocess_exec(
                *download_cmd,
                cwd=str(WHISPER_CPP_DIR),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await download_process.communicate()
            # Copy model to our models directory
            if (WHISPER_CPP_DIR / f"ggml-{model_size}.bin").exists():
                shutil.copy(
                    WHISPER_CPP_DIR / f"ggml-{model_size}.bin",
                    model_path
                )

        # Run whisper.cpp
        cmd = [
            str(WHISPER_CPP_DIR / 'build' / 'bin' / 'whisper-cli'),
            '-m', str(model_path),
            '-f', str(audio_path),
            '-of', str(audio_path.parent / audio_path.stem),
            '-otxt', '-osrt', '-ovtt',
            '-l', 'auto'  # Auto-detect language
        ]

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            logger.error(f"Whisper error: {stderr.decode()}")
            return None

        # Read the transcript
        txt_path = audio_path.parent / f"{audio_path.stem}.txt"
        srt_path = audio_path.parent / f"{audio_path.stem}.srt"
        vtt_path = audio_path.parent / f"{audio_path.stem}.vtt"

        result = {
            'text': '',
            'segments': [],
            'detected_language': 'unknown'
        }

        # Read transcript text
        if txt_path.exists():
            async with aiofiles.open(txt_path, 'r', encoding='utf-8') as f:
                result['text'] = await f.read()

        # Parse SRT for segments
        if srt_path.exists():
            async with aiofiles.open(srt_path, 'r', encoding='utf-8') as f:
                srt_content = await f.read()
                result['segments'] = parse_srt(srt_content)

        # Try to detect language from whisper output
        stderr_text = stderr.decode()
        if 'detected language:' in stderr_text.lower():
            for line in stderr_text.split('\n'):
                if 'detected language:' in line.lower():
                    result['detected_language'] = line.split(':')[-1].strip().lower()
                    break

        logger.info(f"Transcription complete. Detected language: {result['detected_language']}")
        return result

    except Exception as e:
        logger.error(f"Error transcribing: {e}")
        return None

def parse_srt(srt_content: str) -> List[dict]:
    """Parse SRT content into segments"""
    segments = []
    blocks = srt_content.strip().split('\n\n')

    for block in blocks:
        lines = block.strip().split('\n')
        if len(lines) >= 3:
            try:
                index = int(lines[0])
                time_line = lines[1]
                text = '\n'.join(lines[2:])

                # Parse timestamp: 00:00:00,000 --> 00:00:05,000
                times = time_line.split(' --> ')
                if len(times) == 2:
                    def parse_time(t):
                        parts = t.replace(',', '.').split(':')
                        hours = int(parts[0])
                        minutes = int(parts[1])
                        seconds = float(parts[2])
                        return hours * 3600 + minutes * 60 + seconds

                    start = parse_time(times[0].strip())
                    end = parse_time(times[1].strip())

                    segments.append({
                        'index': index,
                        'start': start,
                        'end': end,
                        'text': text.strip()
                    })
            except Exception as e:
                logger.warning(f"Error parsing SRT block: {e}")
                continue

    return segments

async def translate_text(text: str, target_language: str, source_language: str = "auto") -> Optional[str]:
    """Translate text using GLM API"""
    if not settings.glm_api_token:
        logger.error("GLM API token not configured")
        return None

    try:
        import httpx

        lang_names = {
            'en': 'English',
            'zh': 'Chinese',
            'es': 'Spanish',
            'fr': 'French',
            'de': 'German',
            'ja': 'Japanese',
            'ko': 'Korean',
            'ru': 'Russian',
            'pt': 'Portuguese',
            'it': 'Italian'
        }

        target_lang_name = lang_names.get(target_language.lower(), target_language)
        source_lang_name = lang_names.get(source_language.lower(), "the original language")

        prompt = f"""Translate the following movie subtitles from {source_lang_name} to {target_lang_name}. Keep the meaning natural and suitable for subtitles (concise, readable). Only return the translated text, no explanations.

{text}"""

        async with httpx.AsyncClient() as client:
            response = await client.post(
                settings.glm_api_base,
                headers={
                    "Authorization": f"Bearer {settings.glm_api_token}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "glm-4",
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 4000
                },
                timeout=120.0
            )

            if response.status_code == 200:
                data = response.json()
                translated = data['choices'][0]['message']['content']
                logger.info(f"Translation completed for {target_language}")
                return translated
            else:
                logger.error(f"GLM API error: {response.status_code} - {response.text}")
                return None

    except Exception as e:
        logger.error(f"Error translating text: {e}")
        return None

async def translate_segments(segments: List[dict], target_language: str, source_language: str) -> List[dict]:
    """Translate subtitle segments in batches"""
    if not segments:
        return segments

    try:
        # Group segments into batches for better translation context
        batch_size = 10
        translated_segments = []

        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            batch_text = '\n'.join([seg['text'] for seg in batch])

            translated_batch_text = await translate_text(batch_text, target_language, source_language)

            if translated_batch_text:
                translated_lines = translated_batch_text.split('\n')

                # Map translated lines back to segments
                for j, seg in enumerate(batch):
                    translated_seg = seg.copy()
                    if j < len(translated_lines):
                        translated_seg['text'] = translated_lines[j]
                    translated_segments.append(translated_seg)
            else:
                # If translation fails, keep original
                translated_segments.extend(batch)

            # Update job progress
            progress = int((i + len(batch)) / len(segments) * 100)
            # We'll update this from the main process function

        return translated_segments

    except Exception as e:
        logger.error(f"Error translating segments: {e}")
        return segments

def write_srt(segments: List[dict], output_path: Path):
    """Write segments to SRT file"""
    with open(output_path, 'w', encoding='utf-8') as f:
        for i, seg in enumerate(segments, 1):
            f.write(f"{i}\n")
            f.write(f"{format_timestamp(seg['start'])} --> {format_timestamp(seg['end'])}\n")
            f.write(f"{seg['text']}\n\n")

def write_vtt(segments: List[dict], output_path: Path):
    """Write segments to WebVTT file"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("WEBVTT\n\n")
        for seg in segments:
            f.write(f"{format_timestamp_vtt(seg['start'])} --> {format_timestamp_vtt(seg['end'])}\n")
            f.write(f"{seg['text']}\n\n")

async def burn_subtitles_to_video(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    font_name: str = "Arial",
    font_size: int = 24
) -> bool:
    """Burn subtitles into video using ffmpeg"""
    try:
        logger.info(f"Burning subtitles from {subtitle_path} into {output_path}")

        # For subtitles filter with paths, we need to escape properly
        # Use filename= prefix to specify the subtitle file
        sub_path_str = str(subtitle_path).replace('\\', '\\\\').replace(':', '\\:')

        # Build the subtitles filter
        # Try to avoid special characters in path by using filename=
        subtitles_filter = f"subtitles={sub_path_str}"

        cmd = [
            'ffmpeg', '-i', str(video_path),
            '-vf', subtitles_filter,
            '-c:a', 'copy',  # Copy audio without re-encoding
            '-c:v', 'libx264',  # Use H.264 codec
            '-preset', 'medium',  # Balance between speed and quality
            '-crf', '23',  # Good quality
            '-y', str(output_path)
        ]

        logger.info(f"Running ffmpeg with command: {' '.join(cmd)}")

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            logger.error(f"FFmpeg burn-in error: {stderr.decode()}")
            return False

        logger.info(f"Video with burned-in subtitles created: {output_path}")
        return True

    except Exception as e:
        logger.error(f"Error burning subtitles: {e}")
        return False

async def process_subtitles(
    job_id: str,
    video_path: Path,
    target_language: str,
    translate: bool,
    model_size: str
):
    """Main subtitle processing pipeline"""
    try:
        # Update job status
        jobs[job_id]['status'] = 'processing'
        jobs[job_id]['progress'] = 5
        jobs[job_id]['message'] = 'Starting processing...'

        # Step 1: Extract audio
        jobs[job_id]['message'] = 'Extracting audio...'
        jobs[job_id]['progress'] = 10

        if video_path.suffix.lower() in settings.allowed_video_extensions:
            audio_path = OUTPUTS_DIR / f"{job_id}.wav"
            success = await extract_audio(video_path, audio_path)
            if not success:
                raise Exception("Failed to extract audio from video")
        else:
            # It's already an audio file
            audio_path = video_path

        # Step 2: Transcribe
        jobs[job_id]['message'] = 'Transcribing audio...'
        jobs[job_id]['progress'] = 30

        transcription = await transcribe_with_whisper(audio_path, model_size)
        if not transcription:
            raise Exception("Failed to transcribe audio")

        detected_language = transcription['detected_language']
        segments = transcription['segments']

        # Step 3: Translate if needed
        if translate and target_language != 'auto' and target_language != detected_language:
            jobs[job_id]['message'] = f'Translating to {target_language}...'
            jobs[job_id]['progress'] = 60

            segments = await translate_segments(segments, target_language, detected_language)

        # Step 4: Generate subtitle files
        jobs[job_id]['message'] = 'Generating subtitle files...'
        jobs[job_id]['progress'] = 80

        base_name = f"{job_id}_{target_language if translate else 'original'}"

        # Write SRT
        srt_path = OUTPUTS_DIR / f"{base_name}.srt"
        write_srt(segments, srt_path)

        # Write VTT
        vtt_path = OUTPUTS_DIR / f"{base_name}.vtt"
        write_vtt(segments, vtt_path)

        # Step 5: Burn subtitles into video (if input was video)
        video_output_path = None
        if video_path.suffix.lower() in settings.allowed_video_extensions:
            jobs[job_id]['message'] = 'Burning subtitles into video...'
            jobs[job_id]['progress'] = 90

            video_output_path = OUTPUTS_DIR / f"{base_name}.mp4"
            success = await burn_subtitles_to_video(video_path, srt_path, video_output_path)

            if not success:
                logger.warning(f"Failed to burn subtitles for job {job_id}")
                video_output_path = None

        # Clean up temporary audio file
        if video_path.suffix.lower() in settings.allowed_video_extensions and audio_path.exists():
            audio_path.unlink()

        # Update job status to completed
        jobs[job_id]['status'] = 'completed'
        jobs[job_id]['progress'] = 100
        jobs[job_id]['message'] = 'Processing complete!'
        output_files = [str(srt_path), str(vtt_path)]
        if video_output_path and video_output_path.exists():
            output_files.append(str(video_output_path))
        jobs[job_id]['output_files'] = output_files
        jobs[job_id]['detected_language'] = detected_language

        logger.info(f"Job {job_id} completed successfully")

    except Exception as e:
        logger.error(f"Job {job_id} failed: {e}")
        jobs[job_id]['status'] = 'failed'
        jobs[job_id]['progress'] = 0
        jobs[job_id]['message'] = f'Processing failed: {str(e)}'
        jobs[job_id]['error'] = str(e)

# API Routes
@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "ffmpeg": FFMPEG_AVAILABLE,
        "whisper": WHISPER_AVAILABLE,
        "glm_configured": bool(settings.glm_api_token)
    }

@app.get("/api/jobs/{job_id}")
async def get_job_status(job_id: str):
    """Get the status of a processing job"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    return jobs[job_id]

@app.post("/api/upload")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    target_language: str = Form("auto"),
    translate: bool = Form(False),
    model_size: str = Form("base")
):
    """Upload a video/audio file for subtitle processing"""

    # Check dependencies
    if not FFMPEG_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="FFmpeg is not installed. Please run scripts/setup.sh"
        )

    if not WHISPER_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="Whisper.cpp is not installed. Please run scripts/setup.sh"
        )

    # Validate file type
    file_ext = get_file_extension(file.filename)
    if not (is_valid_video_file(file.filename) or is_valid_audio_file(file.filename)):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(settings.allowed_video_extensions | settings.allowed_audio_extensions)}"
        )

    # Create job
    job_id = generate_job_id()
    jobs[job_id] = {
        "job_id": job_id,
        "status": "pending",
        "progress": 0,
        "message": "Upload received, processing...",
        "output_files": None,
        "error": None,
        "filename": file.filename
    }

    # Save uploaded file
    upload_path = UPLOADS_DIR / f"{job_id}{file_ext}"
    async with aiofiles.open(upload_path, 'wb') as f:
        content = await file.read()
        await f.write(content)

    # Start background processing
    background_tasks.add_task(
        process_subtitles,
        job_id,
        upload_path,
        target_language,
        translate,
        model_size
    )

    return {
        "job_id": job_id,
        "status": "pending",
        "message": "File uploaded successfully. Processing started."
    }

@app.post("/api/process-local")
async def process_local_file(
    background_tasks: BackgroundTasks,
    file_path: str = Form(...),
    target_language: str = Form("auto"),
    translate: bool = Form(False),
    model_size: str = Form("base")
):
    """Process a local file by path"""

    # Check dependencies
    if not FFMPEG_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="FFmpeg is not installed. Please run scripts/setup.sh"
        )

    if not WHISPER_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="Whisper.cpp is not installed. Please run scripts/setup.sh"
        )

    # Validate file exists
    path = Path(file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if not (is_valid_video_file(path.name) or is_valid_audio_file(path.name)):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type"
        )

    # Create job
    job_id = generate_job_id()
    jobs[job_id] = {
        "job_id": job_id,
        "status": "pending",
        "progress": 0,
        "message": "Processing started...",
        "output_files": None,
        "error": None,
        "filename": path.name
    }

    # Start background processing
    background_tasks.add_task(
        process_subtitles,
        job_id,
        path,
        target_language,
        translate,
        model_size
    )

    return {
        "job_id": job_id,
        "status": "pending",
        "message": "Processing started."
    }

@app.get("/api/download/{job_id}/{file_type}")
async def download_subtitle(job_id: str, file_type: str):
    """Download a generated subtitle file or video"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    if job['status'] != 'completed':
        raise HTTPException(status_code=400, detail="Job not completed yet")

    # Find the requested file
    target_lang = job.get('target_language', 'original')
    if file_type == 'srt':
        file_path = OUTPUTS_DIR / f"{job_id}_{target_lang}.srt"
        media_type = 'text/plain'
    elif file_type == 'vtt':
        file_path = OUTPUTS_DIR / f"{job_id}_{target_lang}.vtt"
        media_type = 'text/plain'
    elif file_type == 'video':
        file_path = OUTPUTS_DIR / f"{job_id}_{target_lang}.mp4"
        media_type = 'video/mp4'
    else:
        raise HTTPException(status_code=400, detail="Invalid file type")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path=str(file_path),
        filename=file_path.name,
        media_type=media_type
    )

@app.get("/api/jobs")
async def list_jobs():
    """List all jobs"""
    return {"jobs": list(jobs.values())}

@app.get("/api/preview/{job_id}")
async def preview_video(job_id: str):
    """Preview video with burned-in subtitles"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    if job['status'] != 'completed':
        raise HTTPException(status_code=400, detail="Job not completed yet")

    # Find the video file
    target_lang = job.get('target_language', 'original')
    file_path = OUTPUTS_DIR / f"{job_id}_{target_lang}.mp4"

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Video file not found. Input may have been audio only.")

    return FileResponse(
        path=str(file_path),
        media_type='video/mp4'
    )

@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    """Delete a job and its files"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    # Delete output files
    job = jobs[job_id]
    if job.get('output_files'):
        for file_path in job['output_files']:
            path = Path(file_path)
            if path.exists():
                path.unlink()

    # Delete uploaded file
    upload_path = UPLOADS_DIR / f"{job_id}{Path(job['filename']).suffix}"
    if upload_path.exists():
        upload_path.unlink()

    # Remove from jobs dict
    del jobs[job_id]

    return {"message": "Job deleted successfully"}

# Mount static files (AFTER all API routes are defined)
if (BASE_DIR / 'frontend' / 'dist').exists():
    # Production: serve Vite build
    app.mount("/", StaticFiles(directory=str(BASE_DIR / 'frontend' / 'dist'), html=True), name="frontend")
else:
    # Development: serve static assets if they exist
    if (BASE_DIR / 'frontend' / 'static').exists():
        app.mount("/static", StaticFiles(directory=str(BASE_DIR / 'frontend' / 'static')), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
