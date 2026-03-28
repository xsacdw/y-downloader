# Lecture Scraper Design

## Overview

로그인이 필요한 강의 사이트에서 영상 목록을 자동 추출하고, 선택한 영상을 다운로드 큐에 연동하는 기능.

## Target Site

- 초기 대상: `pudufu.co.kr` (강의 플랫폼)
- 사이트별 파서를 `SiteParser` 인터페이스로 분리하여, 향후 다른 사이트 추가 가능하도록 설계
- 첫 구현은 pudufu 전용 파서 1개만 작성

## Core Flow

```
URL 입력 → Chrome 쿠키를 Netscape 쿠키 파일로 추출 (yt-dlp 내부 모듈)
→ requests + 쿠키로 페이지 요청 → BeautifulSoup으로 강의 목차 파싱
→ GUI 트리뷰에 표시 (체크박스) → 선택 항목을 DLItem으로 변환
→ 기존 다운로드 큐에 전달 (기존 cookie_path 메커니즘 사용)
```

## Components

### 1. LectureScraper (`lecture_scraper.py`)

**Cookie Extraction:**
- `yt_dlp.cookies` 모듈로 Chrome 쿠키 추출 → Netscape 형식 임시 파일로 저장
- 이 파일을 `requests.Session`에도 로드하고, 다운로드 시 기존 `cookie_path`로 전달
- `yt_dlp.cookies` 호출을 try/except로 감싸고, 실패 시 수동 쿠키 파일 경로 입력 fallback
- macOS 전용 (Keychain 복호화). 플랫폼 제한 명시

**Page Fetching & Parsing:**
- `requests.Session` + 쿠키로 인증된 HTTP 요청
- `BeautifulSoup`으로 HTML 파싱
- 사이트별 파서: `SiteParser` 프로토콜 → `PudufuParser` 구현

**Data Model:**
```python
@dataclass
class LectureItem:
    title: str           # 강의 제목
    url: str             # 영상 URL
    duration: str | None # 재생시간 (있으면)

@dataclass
class LectureSection:
    title: str                  # 섹션 제목
    items: list[LectureItem]    # 섹션 내 강의들

class SiteParser(Protocol):
    def can_handle(self, url: str) -> bool: ...
    def parse(self, html: str, base_url: str) -> list[LectureSection]: ...
```

**Public API:**
```python
class LectureScraper:
    def scrape(self, url: str, cancel_event: threading.Event | None = None) -> list[LectureSection]:
        """URL에서 강의 목록 추출. 실패 시 ScraperError 발생. cancel_event로 취소 가능."""

    def get_cookie_path(self) -> str:
        """추출된 쿠키 파일 경로 반환. 다운로드 큐 연동에 사용."""

    def export_to_file(self, sections: list[LectureSection], path: str, fmt: str = "txt") -> None:
        """목록을 파일로 저장 (txt/csv). UTF-8 with BOM for CSV."""
```

### 2. GUI Integration — 새 탭 "강의 추출"

기존 4개 탭 (다운로드, 검색, 자막, 설정) 뒤에 5번째 탭 추가.

**UI 요소:**
- URL 입력 필드 + "강의 추출" 버튼 + "취소" 버튼
- 트리뷰: 섹션 > 강의 항목 (체크박스)
- "전체 선택/해제" 버튼
- "선택 항목 다운로드" 버튼 → 기존 다운로드 큐 연동
- "파일 저장" 버튼 (부가 옵션)
- 상태 표시 (로딩, 에러 메시지)

**Threading:**
- `scrape()` 호출은 워커 스레드에서 실행 (기존 Downloader 패턴과 동일)
- 완료/에러 시 `root.after()`로 GUI 업데이트
- `cancel_event`로 취소 지원

### 3. Download Queue Integration

- `LectureItem` → `DLItem` 변환:
  ```python
  DLItem(url=item.url, title=item.title)  # 나머지 필드는 기본값
  ```
- 스크래퍼가 저장한 쿠키 파일을 `settings['cookie_path']`에 자동 설정
- 기존 다운로드 진행률/상태 UI 그대로 활용

## Dependencies

**추가:**
- `beautifulsoup4` — HTML 파싱
- `requests` — HTTP 요청

**재사용:**
- `yt-dlp` — 쿠키 추출 + 다운로드 (이미 의존성)

## Error Handling

- 쿠키 추출 실패 → "Chrome에서 해당 사이트에 로그인 후 재시도" 안내 + 수동 쿠키 파일 입력 fallback
- 페이지 요청 실패 (401/403) → 쿠키 만료 안내 + 재로그인 유도
- 파싱 실패 (HTML 구조 변경) → 일반 에러 메시지 + raw HTML 디버그 로깅
- JS 렌더링 필요한 사이트 → 향후 Playwright fallback 검토 (현재 미구현)

## Scope & Constraints

**In Scope:**
- Chrome 쿠키 자동 추출 (macOS 전용)
- pudufu.co.kr 강의 목차/영상 링크 파싱
- GUI 트리뷰 표시 + 체크박스 선택 + 취소
- 다운로드 큐 연동 (기존 cookie_path 메커니즘)
- 파일 저장 (txt/csv)

**Non-Goals (향후 검토):**
- Safari/Firefox 등 다른 브라우저 지원
- Windows/Linux 지원
- Playwright fallback
- 자동 로그인
