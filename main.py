#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
유튜브/강의 멀티 다운로더 & 자막 생성기 (GUI) v5.0

v5.0 주요 기능:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

[핵심 기능]
• 다운로드 후 자동 자막 생성 - 영상 다운로드 완료 시 자동으로 자막 생성
• 플레이리스트/채널 다운로드 - 전체 재생목록 또는 채널 영상 일괄 다운로드
• 특정 구간 다운로드/변환 - 시작/종료 시간 지정하여 원하는 부분만 처리
• 인앱 유튜브 검색 - 앱 내에서 직접 검색하고 대기열에 추가

[UI/UX 개선]
• 다크 모드 지원 - 라이트/다크/시스템 설정 테마 선택
• 드래그 앤 드롭 - URL 및 파일을 드래그하여 추가 (tkinterdnd2 필요)
• 개별 항목 진행률 - 각 항목별 진행 상태 실시간 표시
• 대기열 추가/시작 버튼 분리 - 여러 항목을 모아서 한 번에 처리

[고급 기능]
• 화자 이름 편집 - SPEAKER_00 등을 실제 이름으로 변경
• 클라우드 업로드 연동 - Google Drive, Dropbox 자동 업로드
• 화질별 중복 건너뛰기 - 같은 영상도 다른 화질로 다운로드 가능

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

모듈 구조:
├── main.py          - 진입점
├── config.py        - 설정 및 상수
├── utils.py         - 유틸리티 함수
├── dependencies.py  - 의존성 체크
├── downloader.py    - 다운로드 워커
├── transcriber.py   - 자막 변환 워커
├── cloud_uploader.py - 클라우드 업로드
└── gui.py           - GUI 애플리케이션

필수 의존성:
• yt-dlp: pip install yt-dlp
• tkinter: 파이썬 기본 포함

선택적 의존성:
• faster-whisper: pip install faster-whisper (권장, 빠른 자막 생성)
• openai-whisper: pip install openai-whisper (대안)
• pyannote.audio: pip install pyannote.audio (화자 분리)
• deep-translator: pip install deep-translator (번역)
• tkinterdnd2: pip install tkinterdnd2 (드래그앤드롭)
• google-api-python-client: pip install google-api-python-client (Google Drive)
• dropbox: pip install dropbox (Dropbox)

실행 방법:
    python main.py
"""

import os
import sys
import tkinter as tk
from tkinter import messagebox

# .app 번들에서 PATH가 제한적이므로 Homebrew 경로 추가
for _brew_path in ['/opt/homebrew/bin', '/usr/local/bin']:
    if _brew_path not in os.environ.get('PATH', '') and os.path.isdir(_brew_path):
        os.environ['PATH'] = _brew_path + ':' + os.environ.get('PATH', '')

# 의존성 체크
from dependencies import deps

try:
    from logging_config import get_logger
    logger = get_logger(__name__)
except ImportError:
    import logging
    logger = logging.getLogger(__name__)
    logging.basicConfig(level=logging.INFO)


def check_dependencies():
    """필수 의존성 체크"""
    if not deps.has_ytdlp:
        logger.error("yt-dlp is not installed")
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "필수 의존성 누락",
                "yt-dlp가 설치되지 않았습니다.\n\n"
                "설치 방법:\n"
                "pip install yt-dlp\n\n"
                "설치 후 다시 실행해주세요."
            )
            root.destroy()
        except Exception:
            logger.error("Failed to show GUI error dialog for missing yt-dlp")
        return False
    return True


def print_startup_info():
    """시작 정보 출력"""
    logger.info("=" * 60)
    logger.info("유튜브/강의 다운로더 & 자막 생성기 v5.0")
    logger.info("=" * 60)
    for line in deps.get_status_text().split("\n"):
        logger.info(line)
    logger.info("=" * 60)


def main():
    """메인 함수"""
    # 시작 정보 출력
    print_startup_info()

    # 필수 의존성 체크
    if not check_dependencies():
        sys.exit(1)

    # 드래그앤드롭 지원 시 TkinterDnD 사용
    if deps.has_tkdnd:
        try:
            import tkinterdnd2
            root = tkinterdnd2.TkinterDnD.Tk()
            logger.info("Drag-and-drop support: enabled")
        except Exception:
            root = tk.Tk()
            logger.warning("Drag-and-drop support: disabled (initialization failed)")
    else:
        root = tk.Tk()
        logger.info("Drag-and-drop support: disabled (tkinterdnd2 not installed)")

    # GUI 시작
    from gui import App

    app = App(root)

    logger.info("=" * 60)
    logger.info("GUI started")
    logger.info("=" * 60)

    root.mainloop()


if __name__ == "__main__":
    main()
