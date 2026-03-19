#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YouTube Downloader Web API Server v5.0
FastAPI backend wrapping existing downloader/transcriber modules.
"""

import os
import sys
import uuid
import time
import json
import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import (
    FastAPI, UploadFile, File, Query, HTTPException,
    BackgroundTasks, Request, Form
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from config import Config, Status, DLItem, TRItem, SearchResult
from downloader import Downloader
from transcriber import Transcriber
from dependencies import deps
from utils import is_playlist_url
from logging_config import get_logger

logger = get_logger(__name__)

try:
    from cloud_uploader import CloudUploader
    _has_cloud_uploader = True
except ImportError:
    _has_cloud_uploader = False

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "yt_web_downloads"
UPLOAD_DIR = Path(tempfile.gettempdir()) / "yt_web_uploads"
TRANSCRIBE_DIR = Path(tempfile.gettempdir()) / "yt_web_transcribe"
MAX_UPLOAD_BYTES = 500 * 1024 * 1024       # 500 MB
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
FILE_TTL_SECONDS = 3600                      # 1 hour
ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "youtu.be", "music.youtube.com",
}
MAX_CONCURRENT_DOWNLOADS = 3
MAX_CONCURRENT_TRANSCRIBES = 1
SETTINGS_FILE = Path(tempfile.gettempdir()) / "yt_web_settings.json"
QUEUE_FILE = Path(tempfile.gettempdir()) / "yt_web_queue.json"

DEFAULT_SETTINGS = {
    "cookie_path": "",
    "youtube_api_key": "",
    "hf_token": "",
    "default_quality": "1080p",
    "default_model": "base",
    "default_language": "auto",
}

SENSITIVE_KEYS = {"youtube_api_key", "hf_token"}


def _load_settings() -> dict:
    if SETTINGS_FILE.is_file():
        try:
            with open(SETTINGS_FILE, "r") as f:
                stored = json.load(f)
            return {**DEFAULT_SETTINGS, **stored}
        except (json.JSONDecodeError, OSError):
            pass
    return dict(DEFAULT_SETTINGS)


def _save_settings(settings: dict):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(settings, f, indent=2)


def _mask_value(key: str, value: str) -> str:
    if key in SENSITIVE_KEYS and value:
        if len(value) <= 8:
            return "****"
        return value[:4] + "****" + value[-4:]
    return value


# Ensure directories exist
for d in (DOWNLOAD_DIR, UPLOAD_DIR, TRANSCRIBE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Semaphores for concurrency control
download_sem = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)
transcribe_sem = asyncio.Semaphore(MAX_CONCURRENT_TRANSCRIBES)

# In-memory task store  {task_id: dict}
tasks: dict = {}

# ---------------------------------------------------------------------------
# Rate Limiter
# ---------------------------------------------------------------------------
limiter = Limiter(key_func=get_remote_address)

# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------
class DownloadRequest(BaseModel):
    url: str
    quality: str = "1080p"
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    skip_existing: bool = False
    auto_transcribe: bool = False
    auto_transcribe_model: str = "base"
    auto_transcribe_language: str = "auto"

    @field_validator("url")
    @classmethod
    def validate_youtube_url(cls, v: str) -> str:
        from urllib.parse import urlparse
        parsed = urlparse(v)
        host = parsed.hostname or ""
        host = host.lower()
        if host not in ALLOWED_YOUTUBE_HOSTS:
            raise ValueError(f"Only YouTube URLs are allowed (got {host})")
        return v

    @field_validator("quality")
    @classmethod
    def validate_quality(cls, v: str) -> str:
        allowed = set(Config.QUALITY_FORMATS.keys())
        if v not in allowed:
            raise ValueError(f"Quality must be one of {allowed}")
        return v


class PlaylistRequest(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def validate_youtube_url(cls, v: str) -> str:
        from urllib.parse import urlparse
        parsed = urlparse(v)
        host = (parsed.hostname or "").lower()
        if host not in ALLOWED_YOUTUBE_HOSTS:
            raise ValueError(f"Only YouTube URLs are allowed (got {host})")
        return v


class SettingsUpdate(BaseModel):
    cookie_path: Optional[str] = None
    youtube_api_key: Optional[str] = None
    hf_token: Optional[str] = None
    default_quality: Optional[str] = None
    default_model: Optional[str] = None
    default_language: Optional[str] = None


class QueueData(BaseModel):
    items: list[dict] = []


class CloudUploadRequest(BaseModel):
    task_id: str


class TranscribeRequest(BaseModel):
    model: str = "base"
    language: str = "auto"
    formats: list[str] = ["SRT"]
    include_timestamp: bool = True
    diarization: bool = False
    translation: bool = False
    translation_target: str = "en"

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        if v not in Config.WHISPER_LANGS:
            raise ValueError(f"Language must be one of {list(Config.WHISPER_LANGS.keys())}")
        return v

    @field_validator("formats")
    @classmethod
    def validate_formats(cls, v: list[str]) -> list[str]:
        for f in v:
            if f not in Config.OUTPUT_FMTS:
                raise ValueError(f"Format must be one of {Config.OUTPUT_FMTS}")
        return v


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _validate_youtube_url(url: str) -> bool:
    from urllib.parse import urlparse
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in ALLOWED_YOUTUBE_HOSTS


def _new_task(kind: str) -> dict:
    task_id = str(uuid.uuid4())[:8]
    task = {
        "id": task_id,
        "kind": kind,
        "status": "pending",
        "progress": 0,
        "status_text": "",
        "logs": [],
        "error": "",
        "output_file": "",
        "output_files": [],
        "created_at": time.time(),
        "title": "",
    }
    tasks[task_id] = task
    return task


def _cleanup_old_tasks():
    """Remove tasks and files older than FILE_TTL_SECONDS."""
    now = time.time()
    to_remove = []
    for tid, t in tasks.items():
        if now - t["created_at"] > FILE_TTL_SECONDS:
            # Clean up files
            if t.get("output_file") and os.path.isfile(t["output_file"]):
                try:
                    os.remove(t["output_file"])
                except OSError:
                    pass
            for f in t.get("output_files", []):
                if os.path.isfile(f):
                    try:
                        os.remove(f)
                    except OSError:
                        pass
            # Clean task dir if exists
            task_dir = DOWNLOAD_DIR / tid
            if task_dir.is_dir():
                shutil.rmtree(task_dir, ignore_errors=True)
            task_dir = TRANSCRIBE_DIR / tid
            if task_dir.is_dir():
                shutil.rmtree(task_dir, ignore_errors=True)
            to_remove.append(tid)
    for tid in to_remove:
        tasks.pop(tid, None)


async def _periodic_cleanup():
    """Background loop: clean up expired tasks every 10 minutes."""
    while True:
        await asyncio.sleep(600)
        _cleanup_old_tasks()


# ---------------------------------------------------------------------------
# Download Worker
# ---------------------------------------------------------------------------
async def _do_download(task: dict, req: DownloadRequest):
    async with download_sem:
        logger.info("Download task started: id={}, url={}, quality={}", task["id"], req.url, req.quality)
        task["status"] = "downloading"
        task_dir = DOWNLOAD_DIR / task["id"]
        task_dir.mkdir(parents=True, exist_ok=True)

        settings = _load_settings()

        item = DLItem(
            url=req.url,
            start_time=req.start_time,
            end_time=req.end_time,
        )

        def on_progress(value):
            task["progress"] = value

        def on_log(msg):
            task["logs"].append(msg)

        def on_status(msg):
            task["status_text"] = msg

        def on_item_progress(dl_item, progress):
            task["progress"] = progress

        downloader = Downloader(
            save_path=str(task_dir),
            cookie_path=settings.get("cookie_path", ""),
            on_log=on_log,
            on_progress=on_progress,
            on_status=on_status,
            on_item_progress=on_item_progress,
        )

        loop = asyncio.get_event_loop()
        try:
            success = await loop.run_in_executor(
                None,
                lambda: downloader.download_item(item, req.quality, req.skip_existing)
            )

            if success:
                task["status"] = "completed"
                task["progress"] = 100
                task["title"] = item.title
                if item.output and os.path.isfile(item.output):
                    file_size = os.path.getsize(item.output)
                    if file_size > MAX_DOWNLOAD_BYTES:
                        logger.warning("Download file too large ({} bytes), task={}", file_size, task["id"])
                        task["status"] = "failed"
                        task["error"] = "File exceeds 2GB size limit"
                        os.remove(item.output)
                    else:
                        task["output_file"] = item.output
                        logger.info("Download task completed: id={}, file={}", task["id"], item.output)

                        # Auto-transcribe if requested
                        if req.auto_transcribe and task["status"] == "completed":
                            tr_task = _new_task("transcribe")
                            tr_task["title"] = task["title"] or "auto-transcribe"
                            tr_req = TranscribeRequest(
                                model=req.auto_transcribe_model,
                                language=req.auto_transcribe_language,
                            )
                            asyncio.create_task(
                                _do_transcribe(tr_task, item.output, tr_req)
                            )
                            task["auto_transcribe_task_id"] = tr_task["id"]
                            logger.info("Auto-transcribe task created: id={}", tr_task["id"])
                else:
                    logger.error("Download output file not found: task={}", task["id"])
                    task["status"] = "failed"
                    task["error"] = "Output file not found"
            else:
                logger.error("Download task failed: id={}, error={}", task["id"], item.error)
                task["status"] = "failed"
                task["error"] = item.error or "Download failed"

        except Exception as e:
            logger.exception("Download task exception: id={}", task["id"])
            task["status"] = "failed"
            task["error"] = str(e)[:300]


# ---------------------------------------------------------------------------
# Transcribe Worker
# ---------------------------------------------------------------------------
async def _do_transcribe(task: dict, filepath: str, req: TranscribeRequest):
    async with transcribe_sem:
        logger.info("Transcribe task started: id={}, file={}, model={}", task["id"], filepath, req.model)
        task["status"] = "transcribing"
        out_dir = TRANSCRIBE_DIR / task["id"]
        out_dir.mkdir(parents=True, exist_ok=True)

        settings = _load_settings()
        item = TRItem(filepath=filepath)

        def on_log(msg):
            task["logs"].append(msg)

        def on_progress(value):
            task["progress"] = value

        def on_status(msg):
            task["status_text"] = msg

        def on_detail(info):
            task["status_text"] = f"[{info.get('stage', '')}] {info.get('elapsed', 0):.0f}s"

        def on_preview(text):
            task["logs"].append(f"[preview] {text}")

        def on_segments(done, total):
            task["status_text"] = f"Segments: {done}/{total}"

        def on_item_progress(tr_item, progress):
            task["progress"] = progress

        transcriber = Transcriber(
            save_path=str(out_dir),
            hf_token=settings.get("hf_token", ""),
            on_log=on_log,
            on_progress=on_progress,
            on_status=on_status,
            on_detail=on_detail,
            on_preview=on_preview,
            on_segments=on_segments,
            on_item_progress=on_item_progress,
        )

        loop = asyncio.get_event_loop()
        try:
            # 모델을 먼저 로드 (transcribe_item은 자체 로드하지 않음)
            model_loaded = await loop.run_in_executor(
                None, lambda: transcriber._load_whisper_model(req.model)
            )
            if not model_loaded:
                logger.error("Whisper model load failed for task={}, model={}", task["id"], req.model)
                task["status"] = "failed"
                task["error"] = f"Whisper 모델 '{req.model}' 로드 실패"
                return

            if req.diarization:
                await loop.run_in_executor(
                    None, lambda: transcriber._load_diarization()
                )

            success = await loop.run_in_executor(
                None,
                lambda: transcriber.transcribe_item(
                    item,
                    model_name=req.model,
                    lang=req.language,
                    formats=req.formats,
                    inc_timestamp=req.include_timestamp,
                    do_diarization=req.diarization,
                    do_translation=req.translation,
                    trans_target=req.translation_target,
                    start_time=time.time(),
                )
            )

            if success:
                task["status"] = "completed"
                task["progress"] = 100
                task["output_files"] = item.outputs
                logger.info("Transcribe task completed: id={}, outputs={}", task["id"], len(item.outputs))
            else:
                logger.error("Transcribe task failed: id={}, error={}", task["id"], item.error)
                task["status"] = "failed"
                task["error"] = item.error or "Transcription failed"

        except Exception as e:
            logger.exception("Transcribe task exception: id={}", task["id"])
            task["status"] = "failed"
            task["error"] = str(e)[:300]


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    cleanup_task = asyncio.create_task(_periodic_cleanup())
    _cleanup_old_tasks()
    yield
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="YouTube Downloader API",
    version="5.0",
    lifespan=lifespan,
)

app.state.limiter = limiter

@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "Rate limit exceeded. Please try again later."},
    )

# CORS — allow Cloudflare Pages domains + localhost for dev
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:8000,http://127.0.0.1:8000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
@limiter.limit("30/minute")
async def health(request: Request):
    return {
        "status": "ok",
        "version": Config.APP_VERSION,
        "dependencies": {
            "yt_dlp": deps.has_ytdlp,
            "yt_dlp_version": deps.ytdlp_version,
            "whisper": deps.has_whisper,
            "whisper_backend": deps.whisper_backend,
            "ffmpeg": deps.has_ffmpeg,
            "cuda": deps.has_cuda,
        },
        "active_tasks": len([t for t in tasks.values() if t["status"] in ("downloading", "transcribing", "pending")]),
    }


@app.post("/api/download")
@limiter.limit("10/minute")
async def start_download(request: Request, body: DownloadRequest):
    task = _new_task("download")
    logger.info("API /api/download: url={}, quality={}, task_id={}", body.url, body.quality, task["id"])
    asyncio.create_task(_do_download(task, body))
    return {"task_id": task["id"], "status": "pending"}


@app.get("/api/download/{task_id}/status")
@limiter.limit("60/minute")
async def download_status(request: Request, task_id: str):
    task = tasks.get(task_id)
    if not task or task["kind"] != "download":
        raise HTTPException(404, "Task not found")
    return {
        "task_id": task_id,
        "status": task["status"],
        "progress": round(task["progress"], 1),
        "status_text": task["status_text"],
        "title": task["title"],
        "error": task["error"],
        "has_file": bool(task["output_file"] and os.path.isfile(task.get("output_file", ""))),
    }


@app.get("/api/download/{task_id}/file")
@limiter.limit("10/minute")
async def download_file(request: Request, task_id: str):
    task = tasks.get(task_id)
    if not task or task["kind"] != "download":
        raise HTTPException(404, "Task not found")
    if task["status"] != "completed":
        raise HTTPException(400, "Download not completed")
    fpath = task.get("output_file", "")
    if not fpath or not os.path.isfile(fpath):
        raise HTTPException(404, "File not found")
    return FileResponse(
        fpath,
        filename=os.path.basename(fpath),
        media_type="application/octet-stream",
    )


@app.delete("/api/download/{task_id}")
@limiter.limit("10/minute")
async def cancel_download(request: Request, task_id: str):
    task = tasks.get(task_id)
    if not task or task["kind"] != "download":
        raise HTTPException(404, "Task not found")
    task["status"] = "cancelled"
    # Clean up files
    if task.get("output_file") and os.path.isfile(task["output_file"]):
        try:
            os.remove(task["output_file"])
        except OSError:
            pass
    task_dir = DOWNLOAD_DIR / task_id
    if task_dir.is_dir():
        shutil.rmtree(task_dir, ignore_errors=True)
    return {"task_id": task_id, "status": "cancelled"}


@app.get("/api/search")
@limiter.limit("10/minute")
async def search_youtube(request: Request, q: str = Query(..., min_length=1, max_length=200)):
    settings = _load_settings()
    downloader = Downloader(
        save_path=str(DOWNLOAD_DIR),
        youtube_api_key=settings.get("youtube_api_key", ""),
    )
    loop = asyncio.get_event_loop()
    results = await loop.run_in_executor(
        None,
        lambda: downloader.search_youtube(q, max_results=20)
    )
    return {
        "query": q,
        "count": len(results),
        "results": [
            {
                "url": r.url,
                "title": r.title,
                "channel": r.channel,
                "duration": r.duration,
                "thumbnail": r.thumbnail,
                "view_count": r.view_count,
                "upload_date": r.upload_date,
            }
            for r in results
        ],
    }


@app.post("/api/transcribe")
@limiter.limit("5/minute")
async def start_transcribe(
    request: Request,
    file: UploadFile = File(...),
    model: str = Form("base"),
    language: str = Form("auto"),
    formats: str = Form("SRT"),
    include_timestamp: bool = Form(True),
    diarization: bool = Form(False),
    translation: bool = Form(False),
    translation_target: str = Form("en"),
):
    # Validate file extension
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in Config.SUPPORTED_EXT:
        raise HTTPException(400, f"Unsupported file type: {ext}")

    # Validate request params
    req = TranscribeRequest(
        model=model,
        language=language,
        formats=[f.strip().upper() for f in formats.split(",")],
        include_timestamp=include_timestamp,
        diarization=diarization,
        translation=translation,
        translation_target=translation_target,
    )

    # Save uploaded file
    task = _new_task("transcribe")
    task["title"] = file.filename or "unknown"
    upload_path = UPLOAD_DIR / f"{task['id']}_{file.filename}"

    total_read = 0
    try:
        with open(upload_path, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                total_read += len(chunk)
                if total_read > MAX_UPLOAD_BYTES:
                    f.close()
                    os.remove(upload_path)
                    raise HTTPException(413, "File too large (max 500MB)")
                f.write(chunk)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"File upload failed: {str(e)[:100]}")

    logger.info("API /api/transcribe: file={}, model={}, task_id={}", file.filename, req.model, task["id"])
    asyncio.create_task(_do_transcribe(task, str(upload_path), req))
    return {"task_id": task["id"], "status": "pending"}


@app.get("/api/transcribe/{task_id}/status")
@limiter.limit("60/minute")
async def transcribe_status(request: Request, task_id: str):
    task = tasks.get(task_id)
    if not task or task["kind"] != "transcribe":
        raise HTTPException(404, "Task not found")
    output_files = task.get("output_files", [])
    return {
        "task_id": task_id,
        "status": task["status"],
        "progress": round(task["progress"], 1),
        "status_text": task["status_text"],
        "title": task["title"],
        "error": task["error"],
        "output_count": len(output_files),
        "output_files": [
            {"index": i, "name": os.path.basename(f)}
            for i, f in enumerate(output_files)
        ],
    }


@app.get("/api/transcribe/{task_id}/file")
@limiter.limit("10/minute")
async def transcribe_file(request: Request, task_id: str, index: int = 0):
    task = tasks.get(task_id)
    if not task or task["kind"] != "transcribe":
        raise HTTPException(404, "Task not found")
    if task["status"] != "completed":
        raise HTTPException(400, "Transcription not completed")
    files = task.get("output_files", [])
    if index < 0 or index >= len(files):
        raise HTTPException(404, "File index out of range")
    fpath = files[index]
    if not os.path.isfile(fpath):
        raise HTTPException(404, "File not found")
    return FileResponse(
        fpath,
        filename=os.path.basename(fpath),
        media_type="application/octet-stream",
    )


# ---------------------------------------------------------------------------
# Playlist Extraction
# ---------------------------------------------------------------------------
@app.post("/api/playlist/extract")
@limiter.limit("10/minute")
async def extract_playlist(request: Request, body: PlaylistRequest):
    settings = _load_settings()
    cookie_path = settings.get("cookie_path", "")

    def _extract():
        import yt_dlp
        opts = {
            "extract_flat": "in_playlist",
            "quiet": True,
            "no_warnings": True,
        }
        if cookie_path and os.path.isfile(cookie_path):
            opts["cookiefile"] = cookie_path
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(body.url, download=False)

        playlist_title = info.get("title", "Playlist")
        items = []
        entries = info.get("entries", [])
        if not entries:
            entries = [info]

        for idx, entry in enumerate(entries or []):
            if not entry:
                continue
            vid = entry.get("id", "")
            items.append({
                "url": entry.get("url") or entry.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}",
                "title": entry.get("title", f"Video {idx + 1}"),
                "index": idx + 1,
                "thumbnail": entry.get("thumbnails", [{}])[-1].get("url", "") if entry.get("thumbnails") else "",
                "duration": entry.get("duration") or 0,
                "duration_string": entry.get("duration_string", ""),
                "view_count": entry.get("view_count") or 0,
                "upload_date": entry.get("upload_date", ""),
                "channel": entry.get("channel") or entry.get("uploader", ""),
            })
        return {"url": body.url, "playlist_title": playlist_title, "count": len(items), "items": items}

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _extract)


# ---------------------------------------------------------------------------
# Server Settings
# ---------------------------------------------------------------------------
@app.get("/api/settings")
@limiter.limit("30/minute")
async def get_settings(request: Request):
    settings = _load_settings()
    masked = {k: _mask_value(k, v) for k, v in settings.items()}
    return masked


@app.post("/api/settings")
@limiter.limit("10/minute")
async def update_settings(request: Request, body: SettingsUpdate):
    settings = _load_settings()
    update_data = body.model_dump(exclude_none=True)
    if "default_quality" in update_data:
        allowed = set(Config.QUALITY_FORMATS.keys())
        if update_data["default_quality"] not in allowed:
            raise HTTPException(400, f"Quality must be one of {allowed}")
    merged = {**settings, **update_data}
    _save_settings(merged)
    masked = {k: _mask_value(k, v) for k, v in merged.items()}
    return {"status": "ok", "settings": masked}


# ---------------------------------------------------------------------------
# Queue Persistence
# ---------------------------------------------------------------------------
@app.get("/api/queue")
@limiter.limit("30/minute")
async def get_queue(request: Request):
    if QUEUE_FILE.is_file():
        try:
            with open(QUEUE_FILE, "r") as f:
                data = json.load(f)
            return {"items": data}
        except (json.JSONDecodeError, OSError):
            pass
    return {"items": []}


@app.post("/api/queue")
@limiter.limit("30/minute")
async def save_queue(request: Request, body: QueueData):
    with open(QUEUE_FILE, "w") as f:
        json.dump(body.items, f, ensure_ascii=False, indent=2)
    return {"status": "ok", "count": len(body.items)}


# ---------------------------------------------------------------------------
# Cloud Upload
# ---------------------------------------------------------------------------
@app.get("/api/cloud/status")
@limiter.limit("30/minute")
async def cloud_status(request: Request):
    if not _has_cloud_uploader:
        return {
            "available": False,
            "error": "Cloud upload dependencies not installed",
            "gdrive": {"available": False, "authenticated": False},
            "dropbox": {"available": False, "authenticated": False},
        }
    uploader = CloudUploader()
    status = uploader.get_status()
    return {"available": True, **status}


@app.post("/api/upload/gdrive")
@limiter.limit("5/minute")
async def upload_gdrive(request: Request, body: CloudUploadRequest):
    if not _has_cloud_uploader:
        raise HTTPException(501, "Cloud upload dependencies not installed")
    task = tasks.get(body.task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    fpath = task.get("output_file", "")
    if not fpath or not os.path.isfile(fpath):
        output_files = task.get("output_files", [])
        if not output_files:
            raise HTTPException(400, "No output file available for upload")
        fpath = output_files[0]
    if not os.path.isfile(fpath):
        raise HTTPException(404, "Output file not found on disk")
    uploader = CloudUploader()
    loop = asyncio.get_event_loop()
    link = await loop.run_in_executor(None, lambda: uploader.upload_to_gdrive(fpath))
    if link:
        return {"status": "ok", "link": link, "file": os.path.basename(fpath)}
    raise HTTPException(500, "Google Drive upload failed")


@app.post("/api/upload/dropbox")
@limiter.limit("5/minute")
async def upload_dropbox(request: Request, body: CloudUploadRequest):
    if not _has_cloud_uploader:
        raise HTTPException(501, "Cloud upload dependencies not installed")
    task = tasks.get(body.task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    fpath = task.get("output_file", "")
    if not fpath or not os.path.isfile(fpath):
        output_files = task.get("output_files", [])
        if not output_files:
            raise HTTPException(400, "No output file available for upload")
        fpath = output_files[0]
    if not os.path.isfile(fpath):
        raise HTTPException(404, "Output file not found on disk")
    uploader = CloudUploader()
    loop = asyncio.get_event_loop()
    link = await loop.run_in_executor(None, lambda: uploader.upload_to_dropbox(fpath))
    if link:
        return {"status": "ok", "link": link, "file": os.path.basename(fpath)}
    raise HTTPException(500, "Dropbox upload failed")


# ---------------------------------------------------------------------------
# Static file serving (index.html)
# ---------------------------------------------------------------------------
STATIC_DIR = Path(__file__).parent

@app.get("/")
async def serve_index():
    index_path = STATIC_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(str(index_path), media_type="text/html")
    return JSONResponse({"detail": "index.html not found"}, status_code=404)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    logger.info("Starting server on {}:{}", host, port)
    for line in deps.get_status_text().split("\n"):
        logger.info("  {}", line)
    uvicorn.run(app, host=host, port=port)
