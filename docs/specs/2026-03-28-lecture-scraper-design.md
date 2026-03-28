# Lecture Scraper Design

## Overview

로그인이 필요한 강의 사이트에서 영상 목록을 자동 추출하고, 선택한 영상을 다운로드 큐에 연동하는 기능.

## Core Flow

```
URL 입력 → Chrome 쿠키 자동 추출 (yt-dlp 내부 모듈) → requests로 페이지 요청 → BeautifulSoup으로 강의 목차 파싱 → GUI 트리뷰에 표시 (체크박스) → 선택 항목 다운로드 큐 전달 → yt-dlp --cookies-from-browser chrome으로 다운로드
```

## Components

### 1. LectureScraper (`lecture_scraper.py`)

**Cookie Extraction:**
- `yt_dlp.cookies` 모듈의 `extract_cookies_from_browser()` 재사용
- Chrome 브라우저 대상, macOS Keychain 복호화 포함
- 추출한 쿠키를 `requests.Session`에 주입

**Page Fetching & Parsing:**
- `requests.Session` + 쿠키로 인증된 HTTP 요청
- `BeautifulSoup`으로 HTML 파싱
- 강의 목차 구조 추출: `List[LectureSection]`

**Data Model:**
```python
@dataclass
class LectureItem:
    title: str           # 강의 제목
    url: str             # 영상 URL
    duration: str | None # 재생시간 (있으면)
    section: str         # 소속 섹션명

@dataclass
class LectureSection:
    title: str                  # 섹션 제목
    items: list[LectureItem]    # 섹션 내 강의들
```

**Public API:**
```python
class LectureScraper:
    def scrape(self, url: str) -> list[LectureSection]:
        """URL에서 강의 목록 추출. 실패 시 ScraperError 발생."""

    def export_to_file(self, sections: list[LectureSection], path: str, fmt: str = "txt") -> None:
        """목록을 파일로 저장 (txt/csv)."""
```

### 2. GUI Integration (기존 gui.py 또는 gui/ 모듈)

**UI 요소:**
- URL 입력 필드 + "강의 추출" 버튼
- 트리뷰: 섹션 > 강의 항목 (체크박스)
- "전체 선택/해제" 버튼
- "선택 항목 다운로드" 버튼 → 기존 다운로드 큐 연동
- "파일 저장" 버튼 (부가 옵션)
- 상태 표시 (로딩, 에러 메시지)

**배치:** 기존 탭 구조에 "강의 스크래핑" 탭 추가 또는 기존 다운로드 탭 내 섹션으로 통합 (기존 GUI 구조 확인 후 결정)

### 3. Download Queue Integration

- 선택된 `LectureItem.url`들을 기존 다운로드 큐에 전달
- `yt-dlp --cookies-from-browser chrome` 옵션으로 인증 처리
- 기존 다운로드 진행률/상태 UI 그대로 활용

## Dependencies

**추가:**
- `beautifulsoup4` — HTML 파싱
- `requests` — HTTP 요청 (또는 기존 HTTP 클라이언트 재사용)

**재사용:**
- `yt-dlp` — 쿠키 추출 + 다운로드 (이미 의존성)

## Error Handling

- 쿠키 추출 실패 → "Chrome 브라우저에서 해당 사이트에 로그인해 주세요" 안내
- 페이지 요청 실패 (401/403) → 쿠키 만료 안내 + 재로그인 유도
- 파싱 실패 (HTML 구조 변경) → 일반 에러 메시지 + raw HTML 디버그 로깅
- JS 렌더링 필요한 사이트 → 향후 Playwright fallback 검토 (현재 미구현)

## Scope & Non-Goals

**In Scope:**
- Chrome 쿠키 자동 추출
- 강의 목차/영상 링크 파싱
- GUI 트리뷰 표시 + 체크박스 선택
- 다운로드 큐 연동
- 파일 저장 (txt/csv)

**Non-Goals (향후 검토):**
- Safari/Firefox 등 다른 브라우저 지원
- Playwright fallback
- 사이트별 파서 플러그인 시스템
- 자동 로그인
