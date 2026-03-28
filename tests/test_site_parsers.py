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
