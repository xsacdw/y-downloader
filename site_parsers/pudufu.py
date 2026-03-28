from __future__ import annotations
import re
from bs4 import BeautifulSoup
from site_parsers import LectureItem, LectureSection, register_parser


class PudufuParser:
    """pudufu.co.kr 강의 페이지 파서

    HTML structure:
      .vod-curriculum > .vod-section (per chapter)
        .vod-section__header > .vod-section__title
        .vod-section__lessons > .vod-lesson[data-lesson-id]
          .vod-lesson__title
          .vod-lesson__duration (optional)

    URL pattern: /lecture/{course_id}/{lesson_id}
    """

    def can_handle(self, url: str) -> bool:
        return "pudufu.co.kr" in url

    def _extract_course_id(self, url: str) -> str:
        """URL에서 course_id 추출. e.g. /lecture/686/17731 -> 686"""
        match = re.search(r"/lecture/(\d+)", url)
        return match.group(1) if match else ""

    def parse(self, html: str, base_url: str) -> list[LectureSection]:
        soup = BeautifulSoup(html, "html.parser")
        sections: list[LectureSection] = []

        course_id = self._extract_course_id(base_url)
        base = base_url.split("/lecture/")[0] if "/lecture/" in base_url else base_url.rstrip("/")

        for section_el in soup.select(".vod-section"):
            title_el = section_el.select_one(".vod-section__title")
            title = title_el.get_text(strip=True) if title_el else "Untitled"

            items: list[LectureItem] = []
            for lesson in section_el.select(".vod-lesson[data-lesson-id]"):
                lesson_id = lesson.get("data-lesson-id", "")
                if not lesson_id:
                    continue

                title_span = lesson.select_one(".vod-lesson__title")
                item_title = title_span.get_text(strip=True) if title_span else ""
                if not item_title:
                    continue

                url = f"{base}/lecture/{course_id}/{lesson_id}" if course_id else f"{base}/lecture/{lesson_id}"

                duration_el = lesson.select_one(".vod-lesson__duration")
                duration = duration_el.get_text(strip=True) if duration_el else None

                items.append(LectureItem(title=item_title, url=url, duration=duration))

            if items:
                sections.append(LectureSection(title=title, items=items))

        return sections


# Auto-register
register_parser(PudufuParser())
