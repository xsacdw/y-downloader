#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Threads.com 영상 다운로드 보조 모듈.

yt-dlp는 현재 Threads 게시글 URL을 지원하지 않으므로, 공개 페이지를
headless browser로 렌더링한 뒤 <video> src를 추출해서 직접 저장한다.
"""

import os
import re
import time
from typing import Callable, Optional
from urllib.parse import urlparse

import requests

from utils import sanitize_filename
from logging_config import get_logger

logger = get_logger(__name__)


class ThreadsDownloadError(Exception):
    """Threads 다운로드 실패"""


class ThreadsDownloader:
    """Threads 공개 게시글에서 video src를 추출해 파일로 저장."""

    USER_AGENT = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )

    def __init__(self,
                 save_path: str,
                 on_log: Optional[Callable[[str], None]] = None,
                 on_progress: Optional[Callable[[float], None]] = None):
        self.save_path = save_path
        self._on_log = on_log or (lambda msg: None)
        self._on_progress = on_progress or (lambda value: None)

    @staticmethod
    def is_threads_url(url: str) -> bool:
        """threads.com / threads.net URL 여부."""
        host = urlparse(url).netloc.lower()
        return host in {"threads.com", "www.threads.com", "threads.net", "www.threads.net"}

    @staticmethod
    def is_threads_post_url(url: str) -> bool:
        """다운로드 가능한 Threads 게시글 permalink 여부."""
        parsed = urlparse(url)
        path = parsed.path.rstrip("/")
        # /@user/post/SHORTCODE 형식만 지원. search/profile/media 등은 제외.
        return bool(re.match(r"^/@[^/]+/post/[A-Za-z0-9_-]+$", path))

    def download(self, url: str, title: Optional[str] = None) -> str:
        """Threads 게시글의 첫 번째 video를 MP4로 저장하고 경로 반환."""
        if not self.is_threads_post_url(url):
            raise ThreadsDownloadError(
                "Threads는 /@사용자/post/게시글ID 형식의 게시글 URL만 다운로드할 수 있습니다. "
                "검색/프로필 URL은 먼저 개별 게시글을 열어 복사하세요."
            )

        self._on_log("  Threads 페이지 렌더링 중...")
        video_url, page_title = self._extract_video_url_with_playwright(url)
        filename_title = title if title and not title.startswith("http") else page_title
        if not filename_title:
            filename_title = self._shortcode_from_url(url) or "threads_video"
        safe_title = sanitize_filename(filename_title)[:120] or "threads_video"
        output_path = os.path.join(self.save_path, f"{safe_title}.mp4")
        output_path = self._dedupe_path(output_path)

        self._on_log("  Threads 영상 URL 추출 완료, 다운로드 중...")
        self._download_file(video_url, output_path)
        return output_path

    def _extract_video_url_with_playwright(self, url: str) -> tuple[str, str]:
        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
        except Exception as exc:
            raise ThreadsDownloadError(
                "Threads 다운로드에는 playwright가 필요합니다. "
                "프로젝트 폴더에서 `./venv/bin/python -m pip install playwright` 후 "
                "`./venv/bin/python -m playwright install chromium`을 실행하세요."
            ) from exc

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(user_agent=self.USER_AGENT, locale="ko-KR")
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                try:
                    page.wait_for_selector("video[src]", timeout=30000)
                except PlaywrightTimeoutError as exc:
                    browser.close()
                    raise ThreadsDownloadError(
                        "Threads 페이지에서 video 태그를 찾지 못했습니다. "
                        "비공개/삭제된 게시글이거나 로그인이 필요한 게시글일 수 있습니다."
                    ) from exc

                video_url = page.eval_on_selector("video[src]", "el => el.currentSrc || el.src")
                title = page.title() or ""
                browser.close()
        except ThreadsDownloadError:
            raise
        except Exception as exc:
            msg = str(exc)
            if "Executable doesn't exist" in msg or "playwright install" in msg:
                raise ThreadsDownloadError(
                    "Playwright 브라우저가 설치되어 있지 않습니다. "
                    "프로젝트 폴더에서 `./venv/bin/python -m playwright install chromium`을 실행하세요."
                ) from exc
            raise ThreadsDownloadError(f"Threads 페이지 렌더링 실패: {msg[:200]}") from exc

        if not video_url or ".mp4" not in video_url:
            raise ThreadsDownloadError("Threads 영상 URL을 찾지 못했습니다.")
        return video_url, title

    def _download_file(self, url: str, output_path: str) -> None:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        headers = {"User-Agent": self.USER_AGENT, "Referer": "https://www.threads.com/"}
        with requests.get(url, headers=headers, stream=True, timeout=60) as response:
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            downloaded = 0
            last_emit = 0.0
            with open(output_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=1024 * 512):
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        now = time.time()
                        if now - last_emit > 0.2:
                            self._on_progress(min(downloaded / total * 100, 99))
                            last_emit = now
        self._on_progress(100)

    @staticmethod
    def _dedupe_path(path: str) -> str:
        if not os.path.exists(path):
            return path
        base, ext = os.path.splitext(path)
        idx = 1
        while True:
            candidate = f"{base}_{idx}{ext}"
            if not os.path.exists(candidate):
                return candidate
            idx += 1

    @staticmethod
    def _shortcode_from_url(url: str) -> str:
        match = re.search(r"/post/([A-Za-z0-9_-]+)", urlparse(url).path)
        return match.group(1) if match else ""
