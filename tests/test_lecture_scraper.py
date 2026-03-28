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
    try:
        scraper.scrape("https://unknown-site.com/lecture/1")
    except ScraperError as e:
        assert "지원하지 않는" in str(e)
