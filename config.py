#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
설정 및 상수 정의 모듈 v5.0
"""

from pathlib import Path
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import os


class Config:
    """애플리케이션 설정"""
    APP_NAME = "유튜브/강의 다운로더 & 자막 생성기"
    APP_VERSION = "5.0"
    
    # 파일 경로
    CONFIG_FILE = Path.home() / ".youtube_downloader_config.json"
    QUEUE_FILE = Path.home() / ".youtube_downloader_queue.json"
    LOG_DIR = Path.home() / ".youtube_downloader_logs"
    SPEAKER_MAP_FILE = Path.home() / ".youtube_downloader_speakers.json"
    
    # 제한값
    MAX_LOG_FILES = 30
    MAX_RETRY = 3
    BATCH_SIZE = 5
    GUI_INTERVAL = 50  # ms
    MAX_TITLE_DISPLAY = 35
    MAX_FILENAME_DISPLAY = 30
    SEARCH_RESULTS_LIMIT = 20
    
    # 지원 확장자
    SUPPORTED_EXT = frozenset({
        '.mp3', '.mp4', '.wav', '.m4a', '.flac', '.ogg', 
        '.webm', '.mkv', '.avi', '.mov', '.aac', '.wma'
    })
    
    # 화질 포맷 (vcodec^=avc1: H.264 우선으로 macOS 호환성 확보, fallback 포함)
    QUALITY_FORMATS = {
        "720p": 'bestvideo[height<=720][vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[height<=720]+bestaudio/best',
        "1080p": 'bestvideo[height<=1080][vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[height<=1080]+bestaudio/best',
        "4K": 'bestvideo[height<=2160][vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[height<=2160]+bestaudio/best',
        "MP3": 'bestaudio/best'
    }
    
    # 로그인 필요 에러 패턴
    LOGIN_ERRORS = frozenset({
        'login', 'logged-in', 'sign in', 'private', 
        '403', '401', '비공개', '로그인'
    })
    
    # Whisper 언어
    WHISPER_LANGS = {
        "auto": "자동", "ko": "한국어", "en": "English",
        "ja": "日本語", "zh": "中文", "es": "Español",
        "fr": "Français", "de": "Deutsch", "ru": "Русский",
        "pt": "Português", "vi": "Tiếng Việt", "th": "ไทย",
        "id": "Indonesia"
    }
    
    # 출력 형식
    OUTPUT_FMTS = ["SRT", "TXT", "VTT", "JSON"]
    
    # 테마 색상
    THEMES = {
        "light": {
            "bg": "#ffffff",
            "fg": "#000000",
            "select_bg": "#0078d7",
            "select_fg": "#ffffff",
            "frame_bg": "#f0f0f0",
            "entry_bg": "#ffffff",
            "button_bg": "#e1e1e1",
            "ok": "#009900",
            "err": "#cc0000",
            "warn": "#cc6600",
            "info": "#0066cc",
            "muted": "#999999",
            "transcribe": "#6600cc",
            "diarize": "#cc6699",
            "translate": "#0099cc"
        },
        "dark": {
            "bg": "#1e1e1e",
            "fg": "#d4d4d4",
            "select_bg": "#264f78",
            "select_fg": "#ffffff",
            "frame_bg": "#252526",
            "entry_bg": "#3c3c3c",
            "button_bg": "#3c3c3c",
            "ok": "#4ec9b0",
            "err": "#f14c4c",
            "warn": "#cca700",
            "info": "#569cd6",
            "muted": "#808080",
            "transcribe": "#c586c0",
            "diarize": "#d16969",
            "translate": "#4fc1ff"
        }
    }
    
    # 기본 색상 (라이트 모드)
    COLORS = THEMES["light"]
    
    # 클라우드 서비스
    CLOUD_SERVICES = ["없음", "Google Drive", "Dropbox"]


# Whisper model presets (curated list)
WHISPER_MODELS = {
    "large-v3-turbo-8bit": {
        "label": "Large V3 Turbo 8bit (권장)",
        "mlx_repo": "mlx-community/whisper-large-v3-turbo-8bit",
        "faster_name": "large-v3-turbo",
        "openai_name": "large-v3-turbo",
    },
    "large-v3": {
        "label": "Large V3 (정확도 우선)",
        "mlx_repo": "mlx-community/whisper-large-v3-mlx",
        "faster_name": "large-v3",
        "openai_name": "large-v3",
    },
    "medium-ko": {
        "label": "Medium KO (한국어 특화)",
        "mlx_repo": None,
        "faster_name": "seastar105/whisper-medium-ko-zeroth",
        "openai_name": "seastar105/whisper-medium-ko-zeroth",
    },
}

DEFAULT_WHISPER_MODEL = "large-v3-turbo-8bit"


class Status(Enum):
    """작업 상태"""
    PENDING = "대기"
    DOWNLOADING = "다운로드"
    EXTRACTING = "추출"  # 플레이리스트 추출
    TRANSCRIBING = "변환"
    DIARIZING = "화자분리"
    TRANSLATING = "번역"
    UPLOADING = "업로드"
    COMPLETED = "완료"
    FAILED = "실패"
    CANCELLED = "취소"
    RETRYING = "재시도"


@dataclass
class DLItem:
    """다운로드 항목"""
    url: str
    title: str = ""
    status: Status = Status.PENDING
    progress: float = 0
    speed: str = ""
    eta: str = ""
    error: str = ""
    output: str = ""
    retry: int = 0
    # v5.0 신규 필드
    start_time: Optional[str] = None  # 시작 시간 (HH:MM:SS)
    end_time: Optional[str] = None    # 종료 시간 (HH:MM:SS)
    auto_subtitle: bool = False       # 자동 자막 생성 여부
    auto_scene_extract: bool = False  # 자동 장면 이미지 추출 여부
    is_playlist: bool = False         # 플레이리스트 여부
    playlist_index: int = 0           # 플레이리스트 내 인덱스
    download_mode: str = "video"      # video, video_subtitle, subtitle_only
    subtitle_source: str = "ai"       # auto, youtube, ai
    subtitle_language: str = "ko"     # YouTube 자막 우선 언어
    subtitle_formats: List[str] = field(default_factory=lambda: ["srt", "txt"])
    subtitle_fallback_ai: bool = True
    
    def __post_init__(self):
        if not self.title:
            self.title = self.url[:45] + "..." if len(self.url) > 45 else self.url
    
    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "title": self.title,
            "status": self.status.name,
            "output": self.output,
            "retry": self.retry,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "auto_subtitle": self.auto_subtitle,
            "auto_scene_extract": self.auto_scene_extract,
            "download_mode": self.download_mode,
            "subtitle_source": self.subtitle_source,
            "subtitle_language": self.subtitle_language,
            "subtitle_formats": self.subtitle_formats,
            "subtitle_fallback_ai": self.subtitle_fallback_ai,
        }
    
    @classmethod
    def from_dict(cls, d: dict) -> 'DLItem':
        item = cls(url=d["url"], title=d.get("title", ""))
        try:
            item.status = Status[d.get("status", "PENDING")]
        except KeyError:
            item.status = Status.PENDING
        item.output = d.get("output", "")
        item.retry = d.get("retry", 0)
        item.start_time = d.get("start_time")
        item.end_time = d.get("end_time")
        item.auto_subtitle = d.get("auto_subtitle", False)
        item.auto_scene_extract = d.get("auto_scene_extract", False)
        item.download_mode = d.get("download_mode", "video")
        item.subtitle_source = d.get("subtitle_source", "ai")
        item.subtitle_language = d.get("subtitle_language", "ko")
        item.subtitle_formats = d.get("subtitle_formats", ["srt", "txt"])
        item.subtitle_fallback_ai = d.get("subtitle_fallback_ai", True)
        return item


@dataclass
class TRItem:
    """자막 변환 항목"""
    filepath: str
    filename: str = ""
    status: Status = Status.PENDING
    progress: float = 0
    error: str = ""
    outputs: List[str] = field(default_factory=list)
    retry: int = 0
    segments_done: int = 0
    segments_total: int = 0
    current_text: str = ""
    duration: float = 0
    # v5.0 신규 필드
    start_time: Optional[str] = None  # 시작 시간
    end_time: Optional[str] = None    # 종료 시간
    speaker_map: Dict[str, str] = field(default_factory=dict)  # 화자 이름 매핑
    # v5.1: URL-to-subtitle
    source_url: str = ""              # 원본 YouTube URL
    temp_file: bool = False           # 자막 생성 후 오디오 파일 삭제 여부
    auto_scene_extract: bool = False  # 자막 생성 후 장면 이미지 추출 여부
    # v5.1: resume support
    partial_segments: list = field(default_factory=list)  # 취소 시 저장된 세그먼트
    resume_from: float = 0            # 이어서 시작할 위치 (초)
    
    def __post_init__(self):
        if not self.filename:
            self.filename = os.path.basename(self.filepath)
    
    def to_dict(self) -> dict:
        return {
            "filepath": self.filepath,
            "status": self.status.name,
            "outputs": self.outputs,
            "retry": self.retry,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "speaker_map": self.speaker_map,
            "auto_scene_extract": self.auto_scene_extract
        }
    
    @classmethod
    def from_dict(cls, d: dict) -> 'TRItem':
        item = cls(filepath=d["filepath"])
        try:
            item.status = Status[d.get("status", "PENDING")]
        except KeyError:
            item.status = Status.PENDING
        item.outputs = d.get("outputs", [])
        item.retry = d.get("retry", 0)
        item.start_time = d.get("start_time")
        item.end_time = d.get("end_time")
        item.speaker_map = d.get("speaker_map", {})
        item.auto_scene_extract = d.get("auto_scene_extract", False)
        return item


@dataclass
class SearchResult:
    """검색 결과 항목"""
    url: str
    title: str
    channel: str
    duration: str
    thumbnail: str = ""
    view_count: str = ""
    upload_date: str = ""  # 업로드 날짜 (YYYY-MM-DD)
    upload_timestamp: int = 0  # 정렬용 타임스탬프
    
    def __str__(self):
        return f"{self.title} - {self.channel} ({self.duration})"
