#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""플레이리스트 탐색 팝업의 순수 상태 로직 테스트"""

import os
import sys
from io import BytesIO
import inspect

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gui.playlist_explorer as playlist_explorer
from gui.playlist_explorer import PlaylistExplorerModel


def test_model_sorts_playlist_videos_by_selected_column():
    model = PlaylistExplorerModel()
    model.set_videos([
        {
            "title": "Beta",
            "index": 2,
            "upload_timestamp": 10,
            "duration_seconds": 60,
            "view_count": 300,
        },
        {
            "title": "Alpha",
            "index": 1,
            "upload_timestamp": 20,
            "duration_seconds": 30,
            "view_count": 1000,
        },
    ])

    model.sort_videos("title")
    assert [item["title"] for item in model.videos] == ["Alpha", "Beta"]

    model.sort_videos("title")
    assert [item["title"] for item in model.videos] == ["Beta", "Alpha"]

    model.sort_videos("views", reverse=True)
    assert [item["title"] for item in model.videos] == ["Alpha", "Beta"]


def test_model_converts_selected_videos_to_download_items():
    model = PlaylistExplorerModel()
    model.set_videos([
        {"url": "https://youtu.be/a", "title": "A", "index": 1},
        {"url": "", "title": "Missing URL", "index": 2},
        {"url": "https://youtu.be/c", "title": "C", "index": 3},
    ])

    items = model.to_download_items([0, 1, 2], auto_subtitle=True, auto_scene=True)

    assert [item.url for item in items] == ["https://youtu.be/a", "https://youtu.be/c"]
    assert [item.title for item in items] == ["A", "C"]
    assert [item.playlist_index for item in items] == [1, 3]
    assert all(item.is_playlist for item in items)
    assert all(item.auto_subtitle for item in items)
    assert all(item.auto_scene_extract for item in items)
    assert all(item.download_mode == "video_subtitle" for item in items)
    assert all(item.subtitle_source == "auto" for item in items)


def test_model_preserves_task_purpose_for_subtitle_only_items():
    model = PlaylistExplorerModel()
    model.set_videos([
        {"url": "https://youtu.be/a", "title": "A", "index": 1},
    ])

    items = model.to_download_items(
        [0],
        auto_subtitle=False,
        auto_scene=True,
        task_mode="subtitle_only",
        subtitle_source="youtube",
        subtitle_language="ko",
        subtitle_formats=["srt", "txt"],
        subtitle_fallback_ai=False,
    )

    assert len(items) == 1
    assert items[0].download_mode == "subtitle_only"
    assert items[0].auto_subtitle is True
    assert items[0].auto_scene_extract is False
    assert items[0].subtitle_source == "youtube"
    assert items[0].subtitle_formats == ["srt", "txt"]
    assert items[0].subtitle_fallback_ai is False


def test_model_turns_off_subtitles_for_video_only_items():
    model = PlaylistExplorerModel()
    model.set_videos([
        {"url": "https://youtu.be/a", "title": "A", "index": 1},
    ])

    items = model.to_download_items(
        [0],
        auto_subtitle=True,
        auto_scene=True,
        task_mode="video",
        subtitle_source="auto",
    )

    assert items[0].download_mode == "video"
    assert items[0].auto_subtitle is False
    assert items[0].auto_scene_extract is True


def test_model_returns_selected_video_thumbnail_url():
    model = PlaylistExplorerModel()
    model.set_videos([
        {
            "url": "https://youtu.be/a",
            "title": "A",
            "index": 1,
            "thumbnail": "https://i.ytimg.com/vi/a/hqdefault.jpg",
        },
        {
            "url": "https://youtu.be/b",
            "title": "B",
            "index": 2,
            "thumbnail": "",
        },
    ])

    assert model.thumbnail_for_video(0) == "https://i.ytimg.com/vi/a/hqdefault.jpg"
    assert model.thumbnail_for_video(1) == ""
    assert model.thumbnail_for_video(99) == ""


def test_read_thumbnail_bytes_sends_browser_user_agent(monkeypatch):
    seen = {}

    class FakeResponse:
        def __enter__(self):
            return BytesIO(b"image-bytes")

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["user_agent"] = request.headers.get("User-agent")
        seen["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(playlist_explorer.urllib.request, "urlopen", fake_urlopen)

    data = playlist_explorer.read_thumbnail_bytes("https://i.ytimg.com/vi/a/hqdefault.jpg")

    assert data == b"image-bytes"
    assert seen == {
        "url": "https://i.ytimg.com/vi/a/hqdefault.jpg",
        "user_agent": playlist_explorer.THUMBNAIL_USER_AGENT,
        "timeout": 10,
    }


def test_dialog_footer_is_reserved_before_expandable_body():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._create_ui)

    assert source.index("footer.pack") < source.index("body.pack")
    assert "side=tk.BOTTOM" in source


def test_dialog_footer_reserves_buttons_before_status_text():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._create_ui)

    assert "button_bar.pack(side=tk.RIGHT" in source
    assert source.index("button_bar.pack") < source.index("textvariable=self.status_var")


def test_dialog_exposes_task_purpose_before_subtitle_options():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._create_ui)

    assert 'text="작업 목적"' in source
    assert "self.task_mode_combo" in source
    assert 'text="자막 방식"' in source
    assert "self.subtitle_source_combo" in source
    assert "▸ 고급 자막 설정" in source


def test_video_tree_layout_prioritizes_thumbnail_title_views_and_duration():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._create_ui)

    assert 'video_columns = ("index", "title", "views", "duration")' in source
    assert 'self.video_tree.heading("#0", text="썸네일")' in source
    assert 'show="tree headings"' in source
    assert 'text="업로드"' not in source
    assert 'text="썸네일"' not in source.replace('text="썸네일"', "", 1)


def test_video_tree_uses_hover_thumbnail_preview_instead_of_bottom_preview():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._create_ui)

    assert 'preview_frame = ttk.LabelFrame' not in source
    assert 'self.video_tree.bind("<Motion>", self._on_video_hover)' in source
    assert 'self.video_tree.bind("<B1-Motion>", self._on_video_hover)' in source
    assert 'self.video_tree.bind("<Leave>", lambda event: self._hide_thumbnail_preview())' in source


def test_video_hover_preview_only_opens_from_thumbnail_column():
    source = inspect.getsource(playlist_explorer.PlaylistExplorerDialog._on_video_hover)

    assert 'self.video_tree.identify_column(event.x) != "#0"' in source
    assert source.index("identify_column") < source.index("identify_row")
