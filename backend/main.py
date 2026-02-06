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
    glm_api_base: str = "https://api.z.ai/api/paas/v4/chat/completions"
    glm_model: str = "glm-4.7-flash"  # Default to flash for speed and cost-effectiveness
    glm_temperature: float = 0.3
    glm_max_tokens: int = 4000
    glm_max_retries: int = 3
    glm_retry_delay: float = 1.0  # seconds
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
    input_language: Optional[str] = Field(default=None, description="Input language for transcription (None for auto-detect)")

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

async def transcribe_with_whisper(audio_path: Path, model_size: str, input_language: Optional[str] = None) -> Optional[dict]:
    """Transcribe audio using whisper.cpp"""
    try:
        logger.info(f"Transcribing with whisper.cpp using model: {model_size}, input language: {input_language or 'auto'}")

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

        # Run whisper.cpp with language parameter if specified
        cmd = [
            str(WHISPER_CPP_DIR / 'build' / 'bin' / 'whisper-cli'),
            '-m', str(model_path),
            '-f', str(audio_path),
            '-of', str(audio_path.parent / audio_path.stem),
            '-otxt', '-osrt', '-ovtt'
        ]

        # Add language parameter if specified
        if input_language and input_language != 'auto':
            cmd.extend(['-l', input_language])
        else:
            cmd.extend(['-l', 'auto'])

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
            'detected_language': input_language if input_language and input_language != 'auto' else 'unknown'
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

        # Try to detect language from whisper output (only if auto-detect)
        stderr_text = stderr.decode()
        if (input_language is None or input_language == 'auto') and 'detected language:' in stderr_text.lower():
            for line in stderr_text.split('\n'):
                if 'detected language:' in line.lower():
                    result['detected_language'] = line.split(':')[-1].strip().lower()
                    break

        logger.info(f"Transcription complete. Language: {result['detected_language']}")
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
    """Translate text using Z.AI GLM API with retry logic"""
    if not settings.glm_api_token:
        logger.error("GLM API token not configured")
        return None

    if not text or not text.strip():
        return text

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

        # Retry logic with exponential backoff
        for attempt in range(settings.glm_max_retries):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    response = await client.post(
                        settings.glm_api_base,
                        headers={
                            "Authorization": f"Bearer {settings.glm_api_token}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": settings.glm_model,
                            "messages": [
                                {"role": "user", "content": prompt}
                            ],
                            "temperature": settings.glm_temperature,
                            "max_tokens": settings.glm_max_tokens
                        }
                    )

                    # Handle rate limiting (429)
                    if response.status_code == 429:
                        retry_after = response.headers.get('Retry-After', settings.glm_retry_delay * (2 ** attempt))
                        wait_time = float(retry_after)
                        logger.warning(f"Rate limited, waiting {wait_time}s before retry {attempt + 1}/{settings.glm_max_retries}")
                        await asyncio.sleep(wait_time)
                        continue

                    # Handle successful response
                    if response.status_code == 200:
                        data = response.json()
                        translated = data['choices'][0]['message']['content']
                        logger.info(f"Translation completed for {target_language} (attempt {attempt + 1})")
                        return translated

                    # Handle other errors
                    error_text = response.text
                    try:
                        error_data = response.json()
                        error_detail = error_data.get('error', {}).get('message', error_text)
                    except:
                        error_detail = error_text

                    logger.error(f"GLM API error (attempt {attempt + 1}/{settings.glm_max_retries}): {response.status_code} - {error_detail}")

                    # Don't retry on client errors (4xx except 429)
                    if 400 <= response.status_code < 500 and response.status_code != 429:
                        return None

                    # Wait before retry with exponential backoff
                    if attempt < settings.glm_max_retries - 1:
                        wait_time = settings.glm_retry_delay * (2 ** attempt)
                        logger.info(f"Waiting {wait_time}s before retry...")
                        await asyncio.sleep(wait_time)

            except httpx.TimeoutException:
                logger.error(f"Timeout error (attempt {attempt + 1}/{settings.glm_max_retries})")
                if attempt < settings.glm_max_retries - 1:
                    wait_time = settings.glm_retry_delay * (2 ** attempt)
                    await asyncio.sleep(wait_time)
                    continue
                return None

            except httpx.RequestError as e:
                logger.error(f"Request error (attempt {attempt + 1}/{settings.glm_max_retries}): {e}")
                if attempt < settings.glm_max_retries - 1:
                    wait_time = settings.glm_retry_delay * (2 ** attempt)
                    await asyncio.sleep(wait_time)
                    continue
                return None

        logger.error(f"Max retries ({settings.glm_max_retries}) exceeded for translation")
        return None

    except Exception as e:
        logger.error(f"Unexpected error translating text: {e}")
        return None

async def translate_segments(segments: List[dict], target_language: str, source_language: str) -> List[dict]:
    """Translate subtitle segments in batches with chunking for long text"""
    if not segments:
        return segments

    try:
        # Configuration for batching and chunking
        batch_size = 10  # Number of segments per batch
        max_chars_per_request = 6000  # Safe limit to avoid token limits
        translated_segments = []

        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            batch_text = '\n'.join([seg['text'] for seg in batch])

            # Check if batch is too large and needs chunking
            if len(batch_text) > max_chars_per_request:
                logger.info(f"Batch {i}-{i+len(batch)} is too large ({len(batch_text)} chars), splitting into chunks")

                # Split batch into smaller chunks
                chunk_size = max(1, len(batch) // (len(batch_text) // max_chars_per_request + 1))
                translated_batch_lines = []

                for j in range(0, len(batch), chunk_size):
                    chunk = batch[j:j + chunk_size]
                    chunk_text = '\n'.join([seg['text'] for seg in chunk])

                    logger.info(f"Translating chunk {j}-{j+len(chunk)} ({len(chunk_text)} chars)")
                    translated_chunk = await translate_text(chunk_text, target_language, source_language)

                    if translated_chunk:
                        chunk_lines = translated_chunk.split('\n')
                        translated_batch_lines.extend(chunk_lines)
                    else:
                        # If translation fails, keep original
                        translated_batch_lines.extend([seg['text'] for seg in chunk])

                # Map translated lines back to segments
                for j, seg in enumerate(batch):
                    translated_seg = seg.copy()
                    if j < len(translated_batch_lines):
                        translated_seg['text'] = translated_batch_lines[j]
                    translated_segments.append(translated_seg)
            else:
                # Batch is within size limit, translate as-is
                logger.info(f"Translating batch {i}-{i+len(batch)} ({len(batch_text)} chars)")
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
                    translated_segments.extend([seg.copy() for seg in batch])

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

        # For FFmpeg subtitles filter with paths on macOS,
        # use a simpler approach with filter_complex and single quotes
        # The subtitles filter format: subtitles='path'
        # For paths with special chars, we need proper escaping
        
        # Build the subtitles filter - use single quotes around the path
        # and escape internal single quotes
        path_str = str(subtitle_path).replace("'", "'\\''")
        subtitles_filter = f"subtitles='{path_str}'"
        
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
    model_size: str,
    input_language: Optional[str] = None
):
    """Main subtitle processing pipeline"""
    try:
        # Update job status
        jobs[job_id]['status'] = 'processing'
        jobs[job_id]['progress'] = 5
        jobs[job_id]['message'] = 'Starting processing...'

        # Store input video path for preview
        jobs[job_id]['input_video_path'] = str(video_path)
        jobs[job_id]['input_language'] = input_language
        jobs[job_id]['target_language'] = target_language
        jobs[job_id]['translate'] = translate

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

        transcription = await transcribe_with_whisper(audio_path, model_size, input_language)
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

        # Generate output filenames based on processing type
        output_suffix = target_language if translate else 'original'
        base_name = f"{job_id}_{output_suffix}"

        # Store both original and translated subtitles if translation occurred
        original_srt_path = OUTPUTS_DIR / f"{job_id}_original.srt"
        original_vtt_path = OUTPUTS_DIR / f"{job_id}_original.vtt"
        
        # Always write original subtitles
        write_srt(segments, original_srt_path)
        write_vtt(segments, original_vtt_path)

        # Write translated subtitles if translation happened
        if translate and target_language != 'auto' and target_language != detected_language:
            srt_path = OUTPUTS_DIR / f"{base_name}.srt"
            vtt_path = OUTPUTS_DIR / f"{base_name}.vtt"
            write_srt(segments, srt_path)
            write_vtt(segments, vtt_path)
        else:
            # Use original as output
            srt_path = original_srt_path
            vtt_path = original_vtt_path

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
        
        # Collect all output files
        output_files = [str(original_srt_path), str(original_vtt_path)]
        if translate and target_language != 'auto' and target_language != detected_language:
            output_files.append(str(srt_path))
            output_files.append(str(vtt_path))
        if video_output_path and video_output_path.exists():
            output_files.append(str(video_output_path))
        
        jobs[job_id]['output_files'] = output_files
        jobs[job_id]['detected_language'] = detected_language
        jobs[job_id]['output_suffix'] = output_suffix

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
        "glm_configured": bool(settings.glm_api_token),
        "glm_model": settings.glm_model if settings.glm_api_token else "not_configured",
        "glm_api_base": settings.glm_api_base if settings.glm_api_token else "not_configured"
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
    model_size: str = Form("base"),
    input_language: Optional[str] = Form(None)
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
        "filename": file.filename,
        "target_language": target_language,
        "translate": translate,
        "input_language": input_language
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
        model_size,
        input_language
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
    model_size: str = Form("base"),
    input_language: Optional[str] = Form(None)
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
        "filename": path.name,
        "target_language": target_language,
        "translate": translate,
        "input_language": input_language
    }

    # Start background processing
    background_tasks.add_task(
        process_subtitles,
        job_id,
        path,
        target_language,
        translate,
        model_size,
        input_language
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

    # Get the output suffix from job metadata
    output_suffix = job.get('output_suffix', 'original')

    # Determine the file path based on file_type
    if file_type == 'srt':
        file_path = OUTPUTS_DIR / f"{job_id}_{output_suffix}.srt"
        media_type = 'text/plain'
    elif file_type == 'vtt':
        file_path = OUTPUTS_DIR / f"{job_id}_{output_suffix}.vtt"
        media_type = 'text/plain'
    elif file_type == 'video':
        file_path = OUTPUTS_DIR / f"{job_id}_{output_suffix}.mp4"
        media_type = 'video/mp4'
    elif file_type == 'original_srt':
        file_path = OUTPUTS_DIR / f"{job_id}_original.srt"
        media_type = 'text/plain'
    elif file_type == 'original_vtt':
        file_path = OUTPUTS_DIR / f"{job_id}_original.vtt"
        media_type = 'text/plain'
    else:
        raise HTTPException(status_code=400, detail="Invalid file type")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"File not found: {file_path.name}")

    return FileResponse(
        path=str(file_path),
        filename=file_path.name,
        media_type=media_type
    )

@app.get("/api/preview/{job_id}/{preview_type}")
async def preview_video(job_id: str, preview_type: str):
    """Preview video (input or output)"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    
    if preview_type == 'input':
        # Preview input video
        file_path = Path(job.get('input_video_path', ''))
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Input video not found")
    elif preview_type == 'output':
        # Preview output video with subtitles
        if job['status'] != 'completed':
            raise HTTPException(status_code=400, detail="Job not completed yet")
        
        output_suffix = job.get('output_suffix', 'original')
        file_path = OUTPUTS_DIR / f"{job_id}_{output_suffix}.mp4"
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Output video not found. Input may have been audio only.")
    else:
        raise HTTPException(status_code=400, detail="Invalid preview type")

    return FileResponse(
        path=str(file_path),
        media_type='video/mp4'
    )

@app.get("/api/jobs")
async def list_jobs():
    """List all jobs"""
    return {"jobs": list(jobs.values())}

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
                try:
                    path.unlink()
                except Exception as e:
                    logger.warning(f"Failed to delete file {file_path}: {e}")

    # Delete uploaded file
    upload_ext = get_file_extension(job.get('filename', ''))
    upload_path = UPLOADS_DIR / f"{job_id}{upload_ext}"
    if upload_path.exists():
        try:
            upload_path.unlink()
        except Exception as e:
            logger.warning(f"Failed to delete upload {upload_path}: {e}")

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
