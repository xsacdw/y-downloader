from __future__ import annotations
import csv
import os
import tempfile
import threading
from http.cookiejar import MozillaCookieJar
from typing import Optional

import requests
from logging_config import get_logger

logger = get_logger(__name__)


class ScraperError(Exception):
    pass


class LectureScraper:
    """로그인 필요 강의 사이트에서 영상 목록 추출"""

    def __init__(self):
        self._cookie_path: str | None = None
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/131.0.0.0 Safari/537.36"
        })

    def _extract_cookies(self, domain: str, fallback_cookie_path: str = "") -> None:
        """Chrome에서 쿠키를 추출하여 Netscape 쿠키 파일로 저장. 실패 시 fallback 사용."""
        try:
            from yt_dlp.cookies import extract_cookies_from_browser
            cookie_jar = extract_cookies_from_browser("chrome")

            # Save to temp Netscape cookie file
            fd, path = tempfile.mkstemp(suffix=".txt", prefix="lecture_cookies_")
            os.close(fd)

            mcj = MozillaCookieJar(path)
            for cookie in cookie_jar:
                mcj.set_cookie(cookie)
            mcj.save(ignore_discard=True, ignore_expires=True)

            self._cookie_path = path
            self._session.cookies.update(cookie_jar)
            logger.info("Cookies extracted to {}", path)
        except Exception as e:
            logger.warning("Chrome cookie extraction failed: {}", e)
            # Fallback: use existing cookie file from settings
            if fallback_cookie_path and os.path.isfile(fallback_cookie_path):
                logger.info("Falling back to existing cookie file: {}", fallback_cookie_path)
                self._cookie_path = fallback_cookie_path
                mcj = MozillaCookieJar(fallback_cookie_path)
                mcj.load(ignore_discard=True, ignore_expires=True)
                self._session.cookies.update(mcj)
            else:
                raise ScraperError(
                    "Chrome 쿠키 추출 실패. Chrome에서 해당 사이트에 로그인했는지 확인하세요.\n"
                    "또는 설정 탭에서 쿠키 파일 경로를 직접 지정하세요.\n"
                    f"오류: {e}"
                )

    def scrape(self, url: str, cancel_event: Optional[threading.Event] = None,
               fallback_cookie_path: str = ""):
        """URL에서 강의 목록 추출"""
        # Import parsers (triggers auto-registration)
        try:
            import site_parsers.pudufu  # noqa: F401
        except ImportError:
            pass
        from site_parsers import get_parser

        parser = get_parser(url)
        if parser is None:
            raise ScraperError(f"지원하지 않는 사이트입니다: {url}")

        if cancel_event and cancel_event.is_set():
            return []

        # Extract cookies
        self._extract_cookies(url, fallback_cookie_path=fallback_cookie_path)

        if cancel_event and cancel_event.is_set():
            return []

        # Fetch page
        try:
            resp = self._session.get(url, timeout=30, allow_redirects=True)
            resp.raise_for_status()
        except requests.RequestException as e:
            raise ScraperError(f"페이지 요청 실패: {e}")

        if len(resp.text) < 100:
            raise ScraperError(
                "페이지 내용이 비어있습니다. 쿠키가 만료되었을 수 있습니다.\n"
                "Chrome에서 다시 로그인 후 재시도하세요."
            )

        if cancel_event and cancel_event.is_set():
            return []

        # Parse
        sections = parser.parse(resp.text, url)
        if not sections:
            logger.warning("No sections parsed from {}", url)
            raise ScraperError("강의 목록을 찾을 수 없습니다. 사이트 구조가 변경되었을 수 있습니다.")

        logger.info("Scraped {} sections, {} items total", len(sections),
                     sum(len(s.items) for s in sections))
        return sections

    def get_cookie_path(self) -> str:
        """추출된 쿠키 파일 경로 반환"""
        return self._cookie_path or ""

    def cleanup(self) -> None:
        """임시 쿠키 파일 삭제"""
        if self._cookie_path and os.path.exists(self._cookie_path):
            try:
                os.unlink(self._cookie_path)
                logger.debug("Cleaned up cookie file: {}", self._cookie_path)
            except OSError:
                pass
            self._cookie_path = None

    def export_to_file(self, sections, path: str, fmt: str = "txt") -> None:
        """목록을 파일로 저장"""
        if fmt == "csv":
            self._export_csv(sections, path)
        else:
            self._export_txt(sections, path)

    def _export_txt(self, sections, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for section in sections:
                f.write(f"## {section.title}\n\n")
                for i, item in enumerate(section.items, 1):
                    duration = f" ({item.duration})" if item.duration else ""
                    f.write(f"  {i}. {item.title}{duration}\n")
                    f.write(f"     {item.url}\n")
                f.write("\n")

    def _export_csv(self, sections, path: str) -> None:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["섹션", "번호", "제목", "URL", "재생시간"])
            for section in sections:
                for i, item in enumerate(section.items, 1):
                    writer.writerow([section.title, i, item.title, item.url, item.duration or ""])
