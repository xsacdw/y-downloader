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
