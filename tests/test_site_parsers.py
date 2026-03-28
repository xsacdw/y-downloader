import os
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
