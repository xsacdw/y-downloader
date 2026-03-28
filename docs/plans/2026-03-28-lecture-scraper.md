# Lecture Scraper Implementation Plan

> **For agentic workers:** REQUIRED: Use dev-workflow:subagent-driven-development (if subagents available) or dev-workflow:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chrome 쿠키를 자동 추출하여 로그인 필요 강의 사이트에서 영상 목록을 스크래핑하고, GUI에서 선택 후 다운로드 큐에 연동

**Architecture:** `LectureScraper` 모듈이 쿠키 추출 + HTTP 요청 + HTML 파싱을 담당. `SiteParser` 프로토콜로 사이트별 파서 분리. GUI는 기존 탭 패턴(`gui/scrape_tab.py`)을 따라 5번째 탭 추가. 다운로드 연동은 기존 `DLItem` + `cookie_path` 메커니즘 재사용.

**Tech Stack:** yt-dlp (cookie extraction), requests, beautifulsoup4, tkinter

**Spec:** `docs/specs/2026-03-28-lecture-scraper-design.md`

---

## File Structure

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `lecture_scraper.py` | Cookie extraction, HTTP fetch, parser dispatch |
| Create | `site_parsers/__init__.py` | SiteParser protocol, parser registry |
| Create | `site_parsers/pudufu.py` | pudufu.co.kr HTML parser |
| Create | `gui/scrape_tab.py` | Lecture scraping tab UI |
| Create | `tests/test_lecture_scraper.py` | Scraper unit tests |
| Create | `tests/test_site_parsers.py` | Parser unit tests |
| Create | `tests/fixtures/pudufu_sample.html` | Sample HTML for parser tests |
| Modify | `gui/__init__.py:26-31,246-249` | Import + register scrape tab |
| Modify | `requirements.txt` | Add beautifulsoup4, requests |

---

### Task 1: Add dependencies

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: Add beautifulsoup4 and requests to requirements.txt**

```
fastapi
uvicorn[standard]
yt-dlp
faster-whisper
python-multipart
slowapi
loguru
keyring
beautifulsoup4
requests
```

- [ ] **Step 2: Install dependencies**

Run: `pip install beautifulsoup4 requests`
Expected: Successfully installed

- [ ] **Step 3: Commit**

```bash
git add requirements.txt
git commit -m "deps: add beautifulsoup4 and requests for lecture scraper"
```

---

### Task 2: Data models and SiteParser protocol

**Files:**
- Create: `site_parsers/__init__.py`
- Create: `tests/test_site_parsers.py`

- [ ] **Step 1: Write the test for data models**

```python
# tests/test_site_parsers.py
from site_parsers import LectureItem, LectureSection

def test_lecture_item_creation():
    item = LectureItem(title="강의 1", url="https://example.com/video1")
    assert item.title == "강의 1"
    assert item.url == "https://example.com/video1"
    assert item.duration is None

def test_lecture_section_creation():
    items = [LectureItem(title="강의 1", url="https://example.com/1")]
    section = LectureSection(title="챕터 1", items=items)
    assert section.title == "챕터 1"
    assert len(section.items) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_site_parsers.py -v`
Expected: FAIL (ModuleNotFoundError)

- [ ] **Step 3: Implement data models and protocol**

```python
# site_parsers/__init__.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

@dataclass
class LectureItem:
    title: str
    url: str
    duration: str | None = None

@dataclass
class LectureSection:
    title: str
    items: list[LectureItem]

@runtime_checkable
class SiteParser(Protocol):
    def can_handle(self, url: str) -> bool: ...
    def parse(self, html: str, base_url: str) -> list[LectureSection]: ...

# Parser registry
_parsers: list[SiteParser] = []

def register_parser(parser: SiteParser) -> None:
    _parsers.append(parser)

def get_parser(url: str) -> SiteParser | None:
    for p in _parsers:
        if p.can_handle(url):
            return p
    return None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_site_parsers.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add site_parsers/__init__.py tests/test_site_parsers.py
git commit -m "feat: add lecture scraper data models and SiteParser protocol"
```

---

### Task 3: Pudufu parser

**Files:**
- Create: `site_parsers/pudufu.py`
- Create: `tests/fixtures/pudufu_sample.html`
- Modify: `tests/test_site_parsers.py`

- [ ] **Step 1: Capture sample HTML**

Before writing the parser, we need real HTML from pudufu.co.kr to understand the structure. This requires manual steps:

1. Open Chrome → pudufu.co.kr lecture page (logged in)
2. Right-click → View Page Source → Copy all
3. Save to `tests/fixtures/pudufu_sample.html`

Alternatively, implement a minimal placeholder and refine after scraper can fetch real pages (Task 4).

- [ ] **Step 2: Write parser tests using sample HTML**

```python
# Add to tests/test_site_parsers.py
import os
from site_parsers.pudufu import PudufuParser

def test_pudufu_can_handle():
    parser = PudufuParser()
    assert parser.can_handle("https://pudufu.co.kr/lecture/686/17731")
    assert not parser.can_handle("https://youtube.com/watch?v=abc")

def test_pudufu_parse_sample():
    fixture = os.path.join(os.path.dirname(__file__), "fixtures", "pudufu_sample.html")
    if not os.path.exists(fixture):
        import pytest
        pytest.skip("Sample HTML not available yet")

    with open(fixture, "r", encoding="utf-8") as f:
        html = f.read()

    parser = PudufuParser()
    sections = parser.parse(html, "https://pudufu.co.kr/lecture/686/17731")
    assert len(sections) > 0
    assert all(len(s.items) > 0 for s in sections)
    assert all(item.title for s in sections for item in s.items)
    assert all(item.url for s in sections for item in s.items)
```

- [ ] **Step 3: Run tests**

Run: `python -m pytest tests/test_site_parsers.py -v`
Expected: can_handle test FAIL, parse test SKIP

- [ ] **Step 4: Implement PudufuParser skeleton**

```python
# site_parsers/pudufu.py
from __future__ import annotations
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from site_parsers import LectureItem, LectureSection, register_parser

class PudufuParser:
    """pudufu.co.kr 강의 페이지 파서"""

    def can_handle(self, url: str) -> bool:
        return "pudufu.co.kr" in url

    def parse(self, html: str, base_url: str) -> list[LectureSection]:
        soup = BeautifulSoup(html, "html.parser")
        sections: list[LectureSection] = []

        # NOTE: Actual selectors will be refined after inspecting real HTML.
        # This is a best-effort skeleton targeting common lecture page patterns.
        for section_el in soup.select(".curriculum-section, .lecture-section, section"):
            title_el = section_el.select_one("h2, h3, .section-title, .title")
            title = title_el.get_text(strip=True) if title_el else "Untitled"

            items: list[LectureItem] = []
            for link in section_el.select("a[href]"):
                href = link.get("href", "")
                if not href or href == "#":
                    continue
                item_title = link.get_text(strip=True)
                if not item_title:
                    continue
                full_url = urljoin(base_url, href)
                duration_el = link.select_one(".duration, .time")
                duration = duration_el.get_text(strip=True) if duration_el else None
                items.append(LectureItem(title=item_title, url=full_url, duration=duration))

            if items:
                sections.append(LectureSection(title=title, items=items))

        # Fallback: no sections found, try flat link list
        if not sections:
            items = []
            for link in soup.select("a[href*='lecture'], a[href*='video'], a[href*='play']"):
                href = link.get("href", "")
                item_title = link.get_text(strip=True)
                if item_title and href:
                    items.append(LectureItem(title=item_title, url=urljoin(base_url, href)))
            if items:
                sections.append(LectureSection(title="전체 강의", items=items))

        return sections

# Auto-register
register_parser(PudufuParser())
```

- [ ] **Step 5: Run tests**

Run: `python -m pytest tests/test_site_parsers.py -v`
Expected: can_handle PASS, parse SKIP (no fixture yet)

- [ ] **Step 6: Commit**

```bash
git add site_parsers/pudufu.py tests/test_site_parsers.py
git commit -m "feat: add PudufuParser with skeleton selectors"
```

---

### Task 4: LectureScraper core (cookie extraction + fetch)

**Files:**
- Create: `lecture_scraper.py`
- Create: `tests/test_lecture_scraper.py`

- [ ] **Step 1: Write tests**

```python
# tests/test_lecture_scraper.py
import os
import tempfile
from unittest.mock import patch, MagicMock
from lecture_scraper import LectureScraper, ScraperError

def test_scraper_init():
    scraper = LectureScraper()
    assert scraper is not None

def test_scraper_export_txt(tmp_path):
    from site_parsers import LectureItem, LectureSection
    sections = [
        LectureSection(title="챕터 1", items=[
            LectureItem(title="강의 1", url="https://example.com/1"),
            LectureItem(title="강의 2", url="https://example.com/2", duration="10:30"),
        ])
    ]
    out = tmp_path / "output.txt"
    scraper = LectureScraper()
    scraper.export_to_file(sections, str(out), fmt="txt")
    content = out.read_text(encoding="utf-8")
    assert "챕터 1" in content
    assert "강의 1" in content
    assert "https://example.com/1" in content

def test_scraper_export_csv(tmp_path):
    from site_parsers import LectureItem, LectureSection
    sections = [
        LectureSection(title="섹션", items=[
            LectureItem(title="제목", url="https://example.com/v"),
        ])
    ]
    out = tmp_path / "output.csv"
    scraper = LectureScraper()
    scraper.export_to_file(sections, str(out), fmt="csv")
    content = out.read_text(encoding="utf-8-sig")
    assert "섹션" in content
    assert "제목" in content

def test_scraper_error_on_unknown_site():
    scraper = LectureScraper()
    # No parser registered for this domain
    try:
        scraper.scrape("https://unknown-site.com/lecture/1")
    except ScraperError as e:
        assert "지원하지 않는" in str(e)
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest tests/test_lecture_scraper.py -v`
Expected: FAIL (ModuleNotFoundError)

- [ ] **Step 3: Implement LectureScraper**

```python
# lecture_scraper.py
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
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_lecture_scraper.py -v`
Expected: PASS (export tests pass, error test passes, init passes)

- [ ] **Step 5: Commit**

```bash
git add lecture_scraper.py tests/test_lecture_scraper.py
git commit -m "feat: implement LectureScraper with cookie extraction and export"
```

---

### Task 5: GUI scrape tab

**Files:**
- Create: `gui/scrape_tab.py`
- Modify: `gui/__init__.py:26-31` (add import)
- Modify: `gui/__init__.py:246-249` (add tab creation)

- [ ] **Step 1: Create scrape_tab.py**

```python
# gui/scrape_tab.py
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""강의 스크래핑 탭 UI 모듈"""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from config import Config, DLItem


def create_scrape_tab(app):
    """강의 스크래핑 탭 생성 — app은 App 인스턴스"""
    tab = ttk.Frame(app.notebook)
    app.notebook.add(tab, text="📚 강의 추출")

    # === URL 입력 영역 ===
    input_frame = ttk.LabelFrame(tab, text="강의 페이지 URL", padding=10)
    input_frame.pack(fill=tk.X, padx=10, pady=5)

    url_row = ttk.Frame(input_frame)
    url_row.pack(fill=tk.X, pady=2)

    ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
    app.scrape_url_entry = ttk.Entry(url_row)
    app.scrape_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    btn_row = ttk.Frame(input_frame)
    btn_row.pack(fill=tk.X, pady=2)

    app.scrape_start_btn = ttk.Button(btn_row, text="강의 추출",
                                       command=app._start_scrape)
    app.scrape_start_btn.pack(side=tk.LEFT, padx=2)

    app.scrape_cancel_btn = ttk.Button(btn_row, text="취소",
                                        command=app._cancel_scrape, state=tk.DISABLED)
    app.scrape_cancel_btn.pack(side=tk.LEFT, padx=2)

    # === 결과 트리뷰 ===
    result_frame = ttk.LabelFrame(tab, text="강의 목록", padding=5)
    result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    # 전체 선택/해제
    check_row = ttk.Frame(result_frame)
    check_row.pack(fill=tk.X, pady=2)

    app.scrape_select_all_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(check_row, text="전체 선택/해제",
                     variable=app.scrape_select_all_var,
                     command=app._toggle_scrape_select_all).pack(side=tk.LEFT)

    # Treeview with checkboxes
    tree_frame = ttk.Frame(result_frame)
    tree_frame.pack(fill=tk.BOTH, expand=True)

    app.scrape_tree = ttk.Treeview(tree_frame,
                                    columns=("check", "title", "duration", "url"),
                                    show="tree headings", selectmode="none")
    app.scrape_tree.heading("#0", text="")
    app.scrape_tree.heading("check", text="")
    app.scrape_tree.heading("title", text="제목")
    app.scrape_tree.heading("duration", text="시간")
    app.scrape_tree.heading("url", text="URL")

    app.scrape_tree.column("#0", width=30, stretch=False)
    app.scrape_tree.column("check", width=30, stretch=False)
    app.scrape_tree.column("title", width=400)
    app.scrape_tree.column("duration", width=80, stretch=False)
    app.scrape_tree.column("url", width=300)

    scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL,
                               command=app.scrape_tree.yview)
    app.scrape_tree.configure(yscrollcommand=scrollbar.set)
    app.scrape_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    # Click to toggle check
    app.scrape_tree.bind("<Button-1>", app._on_scrape_tree_click)

    # Track checked items: set of item IDs
    app._scrape_checked = set()
    app._scrape_sections = []  # Current scraped data
    app._scrape_cancel_event = None

    # === 하단 버튼 ===
    action_row = ttk.Frame(tab)
    action_row.pack(fill=tk.X, padx=10, pady=5)

    ttk.Button(action_row, text="선택 항목 다운로드",
               command=app._scrape_to_download).pack(side=tk.LEFT, padx=2)
    ttk.Button(action_row, text="파일 저장",
               command=app._scrape_export).pack(side=tk.LEFT, padx=2)

    # Info label
    app.scrape_info_label = ttk.Label(action_row, text="")
    app.scrape_info_label.pack(side=tk.RIGHT, padx=5)
```

- [ ] **Step 2: Add handler methods to App class in gui/__init__.py**

Add import at `gui/__init__.py:30` (after settings_tab import):

```python
from gui.scrape_tab import create_scrape_tab
```

Add tab creation at `gui/__init__.py:249` (after `create_settings_tab(self)`):

```python
        create_scrape_tab(self)
```

Add handler methods to the App class (at the end, before `_on_close`):

```python
    # === Lecture Scraping Methods ===

    def _start_scrape(self):
        url = self.scrape_url_entry.get().strip()
        if not url:
            messagebox.showwarning("경고", "URL을 입력하세요.")
            return

        from lecture_scraper import LectureScraper, ScraperError

        self.scrape_start_btn.config(state=tk.DISABLED)
        self.scrape_cancel_btn.config(state=tk.NORMAL)
        self._update_status("강의 목록 추출 중...")
        self._scrape_cancel_event = threading.Event()

        def run():
            scraper = LectureScraper()
            try:
                existing_cookie = self.settings.get('cookie_path', '')
                sections = scraper.scrape(url, self._scrape_cancel_event,
                                          fallback_cookie_path=existing_cookie)
                cookie_path = scraper.get_cookie_path()

                def on_done():
                    self._scrape_sections = sections
                    if cookie_path:
                        self.settings['cookie_path'] = cookie_path
                        # Sync the settings tab cookie_path entry widget
                        self.cookie_path_entry.delete(0, tk.END)
                        self.cookie_path_entry.insert(0, cookie_path)
                    self._populate_scrape_tree(sections)
                    total = sum(len(s.items) for s in sections)
                    self.scrape_info_label.config(text=f"{len(sections)}개 섹션, {total}개 강의")
                    self._update_status(f"강의 추출 완료: {total}개")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)

                self.root.after(0, on_done)
            except ScraperError as e:
                def on_error():
                    messagebox.showerror("추출 실패", str(e))
                    self._update_status("추출 실패")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)
                self.root.after(0, on_error)
            except Exception as e:
                def on_error():
                    messagebox.showerror("오류", f"예상치 못한 오류: {e}")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)
                self.root.after(0, on_error)

        threading.Thread(target=run, daemon=True).start()

    def _cancel_scrape(self):
        if self._scrape_cancel_event:
            self._scrape_cancel_event.set()
        self.scrape_cancel_btn.config(state=tk.DISABLED)
        self.scrape_start_btn.config(state=tk.NORMAL)
        self._update_status("추출 취소됨")

    def _populate_scrape_tree(self, sections):
        self.scrape_tree.delete(*self.scrape_tree.get_children())
        self._scrape_checked.clear()

        for section in sections:
            sid = self.scrape_tree.insert("", tk.END, text="", values=("", section.title, "", ""))
            for item in section.items:
                iid = self.scrape_tree.insert(sid, tk.END, text="",
                    values=("✓", item.title, item.duration or "", item.url))
                self._scrape_checked.add(iid)
            self.scrape_tree.item(sid, open=True)

    def _on_scrape_tree_click(self, event):
        region = self.scrape_tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return
        item_id = self.scrape_tree.identify_row(event.y)
        if not item_id:
            return
        # Only toggle leaf items (not section headers)
        if self.scrape_tree.get_children(item_id):
            return
        if item_id in self._scrape_checked:
            self._scrape_checked.discard(item_id)
            vals = list(self.scrape_tree.item(item_id, "values"))
            vals[0] = ""
            self.scrape_tree.item(item_id, values=vals)
        else:
            self._scrape_checked.add(item_id)
            vals = list(self.scrape_tree.item(item_id, "values"))
            vals[0] = "✓"
            self.scrape_tree.item(item_id, values=vals)

    def _toggle_scrape_select_all(self):
        select = self.scrape_select_all_var.get()
        for section_id in self.scrape_tree.get_children():
            for item_id in self.scrape_tree.get_children(section_id):
                vals = list(self.scrape_tree.item(item_id, "values"))
                if select:
                    self._scrape_checked.add(item_id)
                    vals[0] = "✓"
                else:
                    self._scrape_checked.discard(item_id)
                    vals[0] = ""
                self.scrape_tree.item(item_id, values=vals)

    def _scrape_to_download(self):
        if not self._scrape_checked:
            messagebox.showinfo("알림", "선택된 항목이 없습니다.")
            return

        count = 0
        for item_id in self._scrape_checked:
            vals = self.scrape_tree.item(item_id, "values")
            title = vals[1]
            url = vals[3]
            if url:
                self.dl_queue.append(DLItem(url=url, title=title))
                count += 1

        if count:
            self._update_dl_tree()
            self.notebook.select(0)  # Switch to download tab
            self._update_status(f"{count}개 항목을 다운로드 큐에 추가했습니다")
            self._log(f"강의 스크래핑: {count}개 항목 다운로드 큐에 추가")

    def _scrape_export(self):
        if not self._scrape_sections:
            messagebox.showinfo("알림", "추출된 강의 목록이 없습니다.")
            return

        path = filedialog.asksaveasfilename(
            title="강의 목록 저장",
            defaultextension=".txt",
            filetypes=[("텍스트 파일", "*.txt"), ("CSV 파일", "*.csv")]
        )
        if not path:
            return

        from lecture_scraper import LectureScraper
        fmt = "csv" if path.endswith(".csv") else "txt"
        scraper = LectureScraper()
        scraper.export_to_file(self._scrape_sections, path, fmt=fmt)
        self._update_status(f"강의 목록 저장 완료: {path}")
        messagebox.showinfo("완료", f"저장 완료: {os.path.basename(path)}")
```

- [ ] **Step 3: Run the app to verify tab appears**

Run: `python main.py`
Expected: 5th tab "📚 강의 추출" visible

- [ ] **Step 4: Commit**

```bash
git add gui/scrape_tab.py gui/__init__.py
git commit -m "feat: add lecture scraping GUI tab with download queue integration"
```

---

### Task 6: Integration test with real site

**Files:** None (manual testing)

- [ ] **Step 1: Login to pudufu.co.kr in Chrome**

- [ ] **Step 2: Run the app and test scraping**

1. Launch `python main.py`
2. Go to "📚 강의 추출" tab
3. Paste `https://pudufu.co.kr/lecture/686/17731`
4. Click "강의 추출"
5. Verify lecture list appears in treeview

- [ ] **Step 3: Refine PudufuParser selectors**

Based on real HTML structure, update CSS selectors in `site_parsers/pudufu.py`.
Save the real HTML to `tests/fixtures/pudufu_sample.html` for regression tests.

- [ ] **Step 4: Test download queue integration**

1. Select some lectures with checkboxes
2. Click "선택 항목 다운로드"
3. Verify items appear in download tab
4. Verify cookies are passed correctly

- [ ] **Step 5: Test file export**

1. Click "파일 저장"
2. Save as .txt and .csv
3. Verify file contents

- [ ] **Step 6: Final commit**

```bash
git add -A
git commit -m "feat: refine pudufu parser with real site selectors"
```

---

### Task 7: Run all tests and cleanup

- [ ] **Step 1: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 2: Verify no regressions in existing features**

Run app, test download tab, search tab, transcribe tab — verify nothing broke.

- [ ] **Step 3: Final commit if any fixes needed**

```bash
git add -A
git commit -m "fix: address test/integration issues from lecture scraper"
```
