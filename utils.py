#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
유틸리티 함수 모듈 v5.0
"""

import os
import sys
import json
import subprocess
import re
from pathlib import Path
from typing import Optional, Any, Tuple

from config import Config
from logging_config import get_logger

logger = get_logger(__name__)


def fmt_time(sec: float, fmt: str = 'srt') -> str:
    """시간을 포맷팅된 문자열로 변환"""
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int((sec - int(sec)) * 1000)
    
    if fmt == 'srt':
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    elif fmt == 'vtt':
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    return f"{h * 60 + m:02d}:{s:02d}"


def fmt_eta(sec: float) -> str:
    """남은 시간 포맷팅"""
    if sec < 0:
        return "--:--"
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


def fmt_duration(sec: float) -> str:
    """지속 시간을 읽기 쉬운 형식으로 변환"""
    if sec < 60:
        return f"{int(sec)}초"
    elif sec < 3600:
        return f"{int(sec // 60)}분 {int(sec % 60)}초"
    return f"{int(sec // 3600)}시간 {int((sec % 3600) // 60)}분"


def parse_time_str(time_str: str) -> Optional[float]:
    """시간 문자열을 초 단위로 변환 (HH:MM:SS 또는 MM:SS 형식)"""
    if not time_str or not time_str.strip():
        return None
    
    time_str = time_str.strip()
    
    # HH:MM:SS 형식
    match = re.match(r'^(\d{1,2}):(\d{2}):(\d{2})$', time_str)
    if match:
        h, m, s = map(int, match.groups())
        return h * 3600 + m * 60 + s
    
    # MM:SS 형식
    match = re.match(r'^(\d{1,2}):(\d{2})$', time_str)
    if match:
        m, s = map(int, match.groups())
        return m * 60 + s
    
    # 초 단위
    try:
        return float(time_str)
    except ValueError:
        return None


def seconds_to_time_str(seconds: float) -> str:
    """초를 HH:MM:SS 형식으로 변환"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def is_login_err(msg: str) -> bool:
    """로그인 필요 에러인지 확인"""
    return any(p in msg.lower() for p in Config.LOGIN_ERRORS)


def unique_path(path: str) -> str:
    """중복되지 않는 파일 경로 생성"""
    if not os.path.exists(path):
        return path
    
    base, ext = os.path.splitext(path)
    counter = 1
    while os.path.exists(f"{base}({counter}){ext}"):
        counter += 1
    return f"{base}({counter}){ext}"


def json_load(path: Path, default: Optional[Any] = None) -> Any:
    """JSON 파일 로드"""
    try:
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        logger.error("Failed to load JSON from {}: {}", path, e)
    return default if default is not None else {}


def json_save(path: Path, data: Any) -> bool:
    """JSON 파일 저장"""
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error("Failed to save JSON to {}: {}", path, e)
        return False


def play_sound(sound_type: str = 'ok') -> None:
    """시스템 사운드 비동기 재생 (UI 블로킹 방지)"""
    try:
        if sys.platform == 'darwin':
            sound_name = "Glass" if sound_type == "ok" else "Basso"
            sound_path = f'/System/Library/Sounds/{sound_name}.aiff'
            subprocess.Popen(
                ['afplay', sound_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
    except Exception as e:
        logger.debug("Failed to play sound: {}", e)


def open_location(path: str) -> None:
    """파일 탐색기에서 파일 위치 열기"""
    try:
        if sys.platform == 'darwin':
            subprocess.run(['open', '-R', path])
        elif sys.platform == 'win32':
            subprocess.run(['explorer', '/select,', path])
        else:
            subprocess.run(['xdg-open', os.path.dirname(path)])
    except Exception as e:
        logger.error("Failed to open file location {}: {}", path, e)


def open_file(path: str) -> None:
    """기본 프로그램으로 파일 열기"""
    try:
        if sys.platform == 'darwin':
            subprocess.run(['open', path])
        elif sys.platform == 'win32':
            os.startfile(path)
        else:
            subprocess.run(['xdg-open', path])
    except Exception as e:
        logger.error("Failed to open file {}: {}", path, e)


def get_file_duration(filepath: str) -> float:
    """ffprobe를 사용하여 미디어 파일 길이 확인"""
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', filepath],
            capture_output=True,
            text=True,
            timeout=10
        )
        return float(result.stdout.strip())
    except Exception as e:
        logger.debug("Failed to get file duration for {}: {}", filepath, e)
        return 0


def sanitize_filename(filename: str) -> str:
    """파일명에서 특수문자 제거"""
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    return filename.strip()


def is_playlist_url(url: str) -> bool:
    """플레이리스트 URL인지 확인"""
    playlist_patterns = [
        r'youtube\.com/playlist\?list=',
        r'youtube\.com/watch\?.*list=',
        r'youtube\.com/channel/',
        r'youtube\.com/@',
        r'youtube\.com/c/',
        r'youtube\.com/user/',
    ]
    return any(re.search(pattern, url) for pattern in playlist_patterns)


def get_system_theme() -> str:
    """시스템 테마 감지 (light/dark)"""
    try:
        if sys.platform == 'darwin':
            result = subprocess.run(
                ['defaults', 'read', '-g', 'AppleInterfaceStyle'],
                capture_output=True,
                text=True
            )
            if 'Dark' in result.stdout:
                return 'dark'
        elif sys.platform == 'win32':
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
            )
            value, _ = winreg.QueryValueEx(key, 'AppsUseLightTheme')
            return 'dark' if value == 0 else 'light'
    except Exception as e:
        logger.debug("Failed to detect system theme: {}", e)
    return 'light'


def extract_audio_segment(input_path: str, output_path: str,
                          start_time: Optional[str] = None,
                          end_time: Optional[str] = None) -> bool:
    """FFmpeg를 사용하여 오디오 구간 추출"""
    try:
        cmd = ['ffmpeg', '-y', '-i', input_path]

        if start_time:
            start_sec = parse_time_str(start_time)
            if start_sec is not None:
                cmd.extend(['-ss', str(start_sec)])

        if end_time:
            end_sec = parse_time_str(end_time)
            if end_sec is not None:
                if start_time:
                    start_sec = parse_time_str(start_time) or 0
                    duration = end_sec - start_sec
                    cmd.extend(['-t', str(duration)])
                else:
                    cmd.extend(['-to', str(end_sec)])

        cmd.extend(['-vn', '-acodec', 'copy', output_path])

        logger.debug("Extracting audio segment: {}", ' '.join(cmd))
        result = subprocess.run(cmd, capture_output=True, timeout=300)
        if result.returncode != 0:
            logger.error("FFmpeg audio extraction failed (rc={}): {}", result.returncode, result.stderr[:200] if result.stderr else "")
        return result.returncode == 0
    except Exception as e:
        logger.error("Audio segment extraction error: {}", e)
        return False
