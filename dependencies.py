#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
의존성 체크 모듈 v5.0
"""

import shutil


class Dependencies:
    """의존성 상태 관리"""
    
    def __init__(self):
        self._check_all()
    
    def _check_all(self):
        """모든 의존성 체크"""
        self._check_ytdlp()
        self._check_whisper()
        self._check_cuda()
        self._check_diarization()
        self._check_translator()
        self._check_ffmpeg()
        self._check_cloud()
        self._check_tkdnd()
    
    def _check_ytdlp(self):
        """yt-dlp 체크"""
        try:
            import yt_dlp
            self.has_ytdlp = True
            self.ytdlp_version = yt_dlp.version.__version__
        except ImportError:
            self.has_ytdlp = False
            self.ytdlp_version = None
    
    def _check_whisper(self):
        """Whisper 체크 (faster-whisper 우선)"""
        self.has_faster_whisper = False
        self.has_whisper = False
        self.whisper_version = None
        self.whisper_backend = None
        self.whisper_model_class = None
        
        try:
            from faster_whisper import WhisperModel
            import faster_whisper
            self.has_faster_whisper = True
            self.has_whisper = True
            self.whisper_backend = "faster-whisper"
            self.whisper_version = getattr(faster_whisper, '__version__', 'unknown')
            self.whisper_model_class = WhisperModel
        except ImportError:
            try:
                import whisper
                self.has_whisper = True
                self.whisper_backend = "openai-whisper"
                self.whisper_version = getattr(whisper, '__version__', 'unknown')
            except ImportError:
                pass
    
    def _check_cuda(self):
        """CUDA/GPU 체크"""
        self.has_cuda = False
        self.cuda_device = None
        
        try:
            import torch
            self.has_cuda = torch.cuda.is_available()
            if self.has_cuda:
                self.cuda_device = torch.cuda.get_device_name(0)
        except Exception:
            pass
    
    def _check_diarization(self):
        """화자 분리 체크"""
        try:
            from pyannote.audio import Pipeline as DiarizationPipeline
            self.has_diarization = True
            self.diarization_pipeline_class = DiarizationPipeline
        except ImportError:
            self.has_diarization = False
            self.diarization_pipeline_class = None
    
    def _check_translator(self):
        """번역기 체크"""
        try:
            from deep_translator import GoogleTranslator
            self.has_translator = True
            self.translator_class = GoogleTranslator
        except ImportError:
            self.has_translator = False
            self.translator_class = None
    
    def _check_ffmpeg(self):
        """FFmpeg 체크"""
        self.has_ffmpeg = shutil.which('ffmpeg') is not None
    
    def _check_cloud(self):
        """클라우드 서비스 체크"""
        # Google Drive
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            self.has_gdrive = True
        except ImportError:
            self.has_gdrive = False
        
        # Dropbox
        try:
            import dropbox
            self.has_dropbox = True
        except ImportError:
            self.has_dropbox = False
    
    def _check_tkdnd(self):
        """TkDnD (드래그앤드롭) 체크"""
        try:
            import tkinterdnd2
            self.has_tkdnd = True
        except ImportError:
            self.has_tkdnd = False
    
    def get_status_text(self) -> str:
        """의존성 상태 텍스트 반환"""
        import sys
        
        lines = [
            f"Python: {sys.version.split()[0]}",
            f"yt-dlp: {self.ytdlp_version or '미설치'}",
            f"Whisper: {self.whisper_version or '미설치'} ({self.whisper_backend or 'N/A'})",
            f"FFmpeg: {'✓' if self.has_ffmpeg else '✗'}",
            f"화자분리: {'✓' if self.has_diarization else '✗'}",
            f"번역: {'✓' if self.has_translator else '✗'}",
            f"GPU: {self.cuda_device if self.has_cuda else 'CPU 모드'}",
            f"Google Drive: {'✓' if self.has_gdrive else '✗'}",
            f"Dropbox: {'✓' if self.has_dropbox else '✗'}",
            f"드래그앤드롭: {'✓' if self.has_tkdnd else '✗ (tkinterdnd2 필요)'}"
        ]
        return "\n".join(lines)


# 전역 의존성 인스턴스
deps = Dependencies()
