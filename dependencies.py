#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
의존성 체크 모듈 v5.0
"""

import os
import shutil

# NOTE: We use a late-binding logger here because this module is imported
# very early (before logging_config may be imported).  The _get_logger()
# helper lazily imports logging_config so that the circular-import guard
# in the module-level `deps = Dependencies()` line works correctly.
_logger = None


def _get_logger():
    global _logger
    if _logger is None:
        try:
            from logging_config import get_logger
            _logger = get_logger(__name__)
        except Exception:
            # Fallback: create a minimal stub so calls never crash
            class _Stub:
                def debug(self, *a, **kw): pass
                def info(self, *a, **kw): pass
                def warning(self, *a, **kw): pass
                def error(self, *a, **kw): pass
            _logger = _Stub()
    return _logger


class Dependencies:
    """의존성 상태 관리"""

    def __init__(self):
        self._check_all()

    def _check_all(self):
        """모든 의존성 체크"""
        log = _get_logger()
        log.debug("Starting dependency checks")
        self._check_ytdlp()
        self._check_whisper()
        self._check_cuda()
        self._check_diarization()
        self._check_translator()
        self._check_ffmpeg()
        self._check_cloud()
        self._check_tkdnd()
        log.debug("Dependency checks completed")

    def _check_ytdlp(self):
        """yt-dlp 체크"""
        log = _get_logger()
        try:
            import yt_dlp
            self.has_ytdlp = True
            self.ytdlp_version = yt_dlp.version.__version__
            log.debug("yt-dlp found: version {}", self.ytdlp_version)
        except ImportError:
            self.has_ytdlp = False
            self.ytdlp_version = None
            log.debug("yt-dlp not installed")

    def _check_whisper(self):
        """Whisper check (mlx-whisper > faster-whisper > openai-whisper)"""
        log = _get_logger()
        self.has_mlx_whisper = False
        self.has_faster_whisper = False
        self.has_whisper = False
        self.whisper_version = None
        self.whisper_backend = None
        self.whisper_model_class = None

        # 1) mlx-whisper (Apple Silicon only)
        import platform
        is_apple_silicon = (platform.system() == 'Darwin'
                            and platform.machine() == 'arm64')
        mlx_disabled = os.environ.get("YTDL_DISABLE_MLX", "").lower() in (
            "1", "true", "yes", "on"
        )
        if is_apple_silicon and not mlx_disabled:
            try:
                import mlx_whisper
                self.has_mlx_whisper = True
                self.has_whisper = True
                self.whisper_backend = "mlx-whisper"
                self.whisper_version = getattr(mlx_whisper, '__version__', 'unknown')
                log.debug("mlx-whisper found: version {}", self.whisper_version)
            except ImportError:
                log.debug("mlx-whisper not installed (Apple Silicon detected)")
        elif mlx_disabled:
            log.debug("mlx-whisper disabled via YTDL_DISABLE_MLX")

        # 2) faster-whisper (also loaded as fallback for models without MLX repo)
        try:
            from faster_whisper import WhisperModel
            import faster_whisper
            self.has_faster_whisper = True
            if not self.has_mlx_whisper:
                self.has_whisper = True
                self.whisper_backend = "faster-whisper"
            self.whisper_version = self.whisper_version or getattr(
                faster_whisper, '__version__', 'unknown')
            self.whisper_model_class = WhisperModel
            log.debug("faster-whisper found: version {}",
                      getattr(faster_whisper, '__version__', 'unknown'))
        except ImportError:
            log.debug("faster-whisper not installed")

        # 3) openai-whisper (fallback)
        if not self.has_whisper:
            try:
                import whisper
                self.has_whisper = True
                self.whisper_backend = "openai-whisper"
                self.whisper_version = getattr(whisper, '__version__', 'unknown')
                log.debug("openai-whisper found: version {}", self.whisper_version)
            except ImportError:
                log.debug("No whisper backend installed")

    def _check_cuda(self):
        """CUDA/GPU 체크"""
        log = _get_logger()
        self.has_cuda = False
        self.cuda_device = None

        try:
            import torch
            self.has_cuda = torch.cuda.is_available()
            if self.has_cuda:
                self.cuda_device = torch.cuda.get_device_name(0)
                log.debug("CUDA available: {}", self.cuda_device)
            else:
                log.debug("CUDA not available, using CPU")
        except Exception:
            log.debug("torch not installed, CUDA check skipped")

    def _check_diarization(self):
        """화자 분리 체크"""
        log = _get_logger()
        try:
            from pyannote.audio import Pipeline as DiarizationPipeline
            self.has_diarization = True
            self.diarization_pipeline_class = DiarizationPipeline
            log.debug("pyannote.audio diarization available")
        except ImportError:
            self.has_diarization = False
            self.diarization_pipeline_class = None
            log.debug("pyannote.audio not installed")

    def _check_translator(self):
        """번역기 체크"""
        log = _get_logger()
        try:
            from deep_translator import GoogleTranslator
            self.has_translator = True
            self.translator_class = GoogleTranslator
            log.debug("deep-translator available")
        except ImportError:
            self.has_translator = False
            self.translator_class = None
            log.debug("deep-translator not installed")

    def _check_ffmpeg(self):
        """FFmpeg 체크 (Homebrew 경로 포함)"""
        log = _get_logger()
        self.ffmpeg_path = shutil.which('ffmpeg')
        # .app 번들에서 PATH가 제한적이므로 Homebrew 경로 직접 탐색
        if not self.ffmpeg_path:
            for path in ['/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg']:
                if os.path.isfile(path):
                    self.ffmpeg_path = path
                    break
        self.has_ffmpeg = self.ffmpeg_path is not None
        log.debug("FFmpeg available: {} (path: {})", self.has_ffmpeg, self.ffmpeg_path)

    def _check_cloud(self):
        """클라우드 서비스 체크"""
        log = _get_logger()
        # Google Drive
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            self.has_gdrive = True
            log.debug("Google Drive API available")
        except ImportError:
            self.has_gdrive = False
            log.debug("Google Drive API not installed")

        # Dropbox
        try:
            import dropbox
            self.has_dropbox = True
            log.debug("Dropbox SDK available")
        except ImportError:
            self.has_dropbox = False
            log.debug("Dropbox SDK not installed")

    def _check_tkdnd(self):
        """TkDnD (드래그앤드롭) 체크"""
        log = _get_logger()
        try:
            import tkinterdnd2
            self.has_tkdnd = True
            log.debug("tkinterdnd2 available")
        except ImportError:
            self.has_tkdnd = False
            log.debug("tkinterdnd2 not installed")

    def get_status_text(self) -> str:
        """의존성 상태 텍스트 반환"""
        import sys

        whisper_line = f"Whisper: {self.whisper_version or '미설치'} ({self.whisper_backend or 'N/A'})"
        if self.has_mlx_whisper:
            whisper_line += " | MLX: ✓"

        lines = [
            f"Python: {sys.version.split()[0]}",
            f"yt-dlp: {self.ytdlp_version or '미설치'}",
            whisper_line,
            f"FFmpeg: {'✓' if self.has_ffmpeg else '✗'}",
            f"화자분리: {'✓' if self.has_diarization else '✗'}",
            f"번역: {'✓' if self.has_translator else '✗'}",
            f"GPU: {self.cuda_device if self.has_cuda else ('Apple GPU (MLX)' if self.has_mlx_whisper else 'CPU 모드')}",
            f"Google Drive: {'✓' if self.has_gdrive else '✗'}",
            f"Dropbox: {'✓' if self.has_dropbox else '✗'}",
            f"드래그앤드롭: {'✓' if self.has_tkdnd else '✗ (tkinterdnd2 필요)'}"
        ]
        return "\n".join(lines)


# 전역 의존성 인스턴스
deps = Dependencies()
