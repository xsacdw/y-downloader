#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
downloader.py 모듈 단위 테스트
- 외부 의존성(yt-dlp) 없이 실행 가능한 순수 로직 테스트
- Downloader 초기화, 콜백 기본값, _parse_iso_duration, cancel 검증
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from channel_cache import ChannelVideoCache

# dependencies 모듈과 logging_config 모듈(loguru 의존)이 초기화 시 외부 패키지를
# import하므로 downloader.py import 전에 mock한다.
mock_deps = MagicMock()
mock_deps.has_ytdlp = False
mock_deps.has_whisper = False
mock_deps.has_faster_whisper = False
mock_deps.has_cuda = False
mock_deps.has_diarization = False
mock_deps.has_translator = False
mock_deps.has_ffmpeg = False

mock_logging_config = MagicMock()
mock_logging_config.get_logger = MagicMock(return_value=MagicMock())

with patch.dict("sys.modules", {
    "dependencies": MagicMock(deps=mock_deps),
    "loguru": MagicMock(),
    "logging_config": mock_logging_config,
}):
    from downloader import DLItem, Downloader, Status


# ---------------------------------------------------------------------------
# Downloader callback defaults (no callbacks = no-ops)
# ---------------------------------------------------------------------------
class TestDownloaderCallbackDefaults:
    """콜백을 전달하지 않았을 때 기본 no-op lambda가 설정되는지 검증"""

    def test_no_callbacks_does_not_raise(self):
        """콜백 없이 인스턴스 생성 가능"""
        dl = Downloader(save_path="/tmp")
        # 모든 기본 콜백이 호출되어도 오류 없어야 함
        dl._on_log("test")
        dl._on_progress(50)
        dl._on_status("status")
        dl._on_complete(1, 0)
        dl._on_item_progress(None, 50)
        dl._on_queue_update()

    def test_on_log_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        # 반환값은 None (lambda x: None)
        assert dl._on_log("anything") is None

    def test_on_progress_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        assert dl._on_progress(100) is None

    def test_on_status_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        assert dl._on_status("test") is None

    def test_on_complete_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        assert dl._on_complete(5, 2) is None

    def test_on_item_progress_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        assert dl._on_item_progress("item", 75) is None

    def test_on_queue_update_default_is_noop(self):
        dl = Downloader(save_path="/tmp")
        assert dl._on_queue_update() is None

    def test_custom_callback_is_used(self):
        """커스텀 콜백을 전달하면 해당 콜백이 호출됨"""
        log_messages = []
        dl = Downloader(save_path="/tmp", on_log=lambda msg: log_messages.append(msg))
        dl._on_log("hello")
        assert log_messages == ["hello"]

    def test_save_path_is_stored(self):
        dl = Downloader(save_path="/my/path")
        assert dl.save_path == "/my/path"

    def test_cookie_path_default_empty(self):
        dl = Downloader(save_path="/tmp")
        assert dl.cookie_path == ""

    def test_cookie_path_custom(self):
        dl = Downloader(save_path="/tmp", cookie_path="/cookies.txt")
        assert dl.cookie_path == "/cookies.txt"

    def test_youtube_api_key_default_empty(self):
        dl = Downloader(save_path="/tmp")
        assert dl.youtube_api_key == ""

    def test_youtube_api_key_custom(self):
        dl = Downloader(save_path="/tmp", youtube_api_key="AIza_test_key")
        assert dl.youtube_api_key == "AIza_test_key"


# ---------------------------------------------------------------------------
# _parse_iso_duration
# ---------------------------------------------------------------------------
class TestParseIsoDuration:
    """_parse_iso_duration: ISO 8601 duration 문자열을 읽기 쉬운 형식으로 변환"""

    def setup_method(self):
        self.dl = Downloader(save_path="/tmp")

    def test_seconds_only(self):
        assert self.dl._parse_iso_duration("PT30S") == "0:30"

    def test_minutes_only(self):
        assert self.dl._parse_iso_duration("PT5M") == "5:00"

    def test_minutes_and_seconds(self):
        assert self.dl._parse_iso_duration("PT3M45S") == "3:45"

    def test_hours_minutes_seconds(self):
        assert self.dl._parse_iso_duration("PT1H2M3S") == "1:02:03"

    def test_hours_only(self):
        assert self.dl._parse_iso_duration("PT2H") == "2:00:00"

    def test_hours_and_seconds(self):
        assert self.dl._parse_iso_duration("PT1H30S") == "1:00:30"

    def test_hours_and_minutes(self):
        assert self.dl._parse_iso_duration("PT1H15M") == "1:15:00"

    def test_zero_duration(self):
        assert self.dl._parse_iso_duration("PT0S") == "0:00"

    def test_invalid_format(self):
        assert self.dl._parse_iso_duration("INVALID") == "?"

    def test_empty_string(self):
        assert self.dl._parse_iso_duration("") == "?"

    def test_pt_only(self):
        """PT만 있고 시/분/초가 없는 경우"""
        assert self.dl._parse_iso_duration("PT") == "0:00"

    def test_large_values(self):
        assert self.dl._parse_iso_duration("PT10H59M59S") == "10:59:59"

    def test_single_digit_seconds_padded(self):
        result = self.dl._parse_iso_duration("PT1M5S")
        assert result == "1:05"

    def test_single_digit_minutes_padded_with_hours(self):
        result = self.dl._parse_iso_duration("PT1H5M5S")
        assert result == "1:05:05"


# ---------------------------------------------------------------------------
# cancel() sets _cancel flag
# ---------------------------------------------------------------------------
class TestDownloaderCancel:
    """cancel(): _cancel 플래그를 True로 설정"""

    def test_initial_cancel_is_false(self):
        dl = Downloader(save_path="/tmp")
        assert dl._cancel is False

    def test_cancel_sets_flag_true(self):
        dl = Downloader(save_path="/tmp")
        dl.cancel()
        assert dl._cancel is True

    def test_cancel_idempotent(self):
        """cancel()을 여러 번 호출해도 문제없음"""
        dl = Downloader(save_path="/tmp")
        dl.cancel()
        dl.cancel()
        assert dl._cancel is True

    def test_cancel_flag_after_new_instance(self):
        """새 인스턴스의 _cancel은 항상 False"""
        dl1 = Downloader(save_path="/tmp")
        dl1.cancel()
        dl2 = Downloader(save_path="/tmp")
        assert dl2._cancel is False


# ---------------------------------------------------------------------------
# Downloader has a threading lock
# ---------------------------------------------------------------------------
class TestDownloaderLock:
    """Downloader 인스턴스에 threading.Lock이 있는지 검증"""

    def test_has_lock(self):
        import threading
        dl = Downloader(save_path="/tmp")
        assert isinstance(dl._lock, type(threading.Lock()))


class TestDownloaderSceneCallback:
    """다운로드 완료 후 장면 이미지 추출 콜백"""

    def test_download_queue_calls_scene_callback_for_marked_completed_items(self):
        dl = Downloader(save_path="/tmp")
        item = DLItem(
            url="https://youtube.com/watch?v=abc",
            auto_scene_extract=True,
        )
        seen = []

        def fake_download_item(dl_item, quality, skip_existing):
            dl_item.output = "/tmp/video.mp4"
            dl_item.status = Status.COMPLETED
            return True

        dl.download_item = fake_download_item
        dl.download_queue(
            [item],
            quality="1080p",
            skip_existing=False,
            auto_scene_callback=lambda items: seen.extend(items),
        )

        assert seen == [item]

    def test_download_queue_does_not_call_scene_callback_for_unmarked_items(self):
        dl = Downloader(save_path="/tmp")
        item = DLItem(url="https://youtube.com/watch?v=abc")
        seen = []

        def fake_download_item(dl_item, quality, skip_existing):
            dl_item.output = "/tmp/video.mp4"
            dl_item.status = Status.COMPLETED
            return True

        dl.download_item = fake_download_item
        dl.download_queue(
            [item],
            quality="1080p",
            skip_existing=False,
            auto_scene_callback=lambda items: seen.extend(items),
        )

        assert seen == []


class TestDownloaderSubtitleRouting:
    """작업 목적/자막 방식별 후처리 분기"""

    def test_auto_subtitle_falls_back_to_ai_when_youtube_caption_is_missing(self):
        dl = Downloader(save_path="/tmp")
        item = DLItem(
            url="https://youtube.com/watch?v=abc",
            auto_subtitle=True,
            download_mode="video_subtitle",
            subtitle_source="auto",
            subtitle_fallback_ai=True,
        )
        seen = []

        def fake_download_item(dl_item, quality, skip_existing):
            dl_item.output = "/tmp/video.mp4"
            dl_item.status = Status.COMPLETED
            return True

        dl.download_item = fake_download_item
        dl._download_youtube_subtitles_for_item = MagicMock(return_value=False)
        dl.download_queue(
            [item],
            quality="1080p",
            skip_existing=False,
            auto_subtitle_callback=lambda items: seen.extend(items),
        )

        assert seen == [item]
        assert item._ai_subtitle_needed is True

    def test_youtube_subtitle_success_does_not_add_ai_transcribe_item(self):
        dl = Downloader(save_path="/tmp")
        item = DLItem(
            url="https://youtube.com/watch?v=abc",
            auto_subtitle=True,
            download_mode="video_subtitle",
            subtitle_source="youtube",
        )
        seen = []

        def fake_download_item(dl_item, quality, skip_existing):
            dl_item.output = "/tmp/video.mp4"
            dl_item.status = Status.COMPLETED
            return True

        dl.download_item = fake_download_item
        dl._download_youtube_subtitles_for_item = MagicMock(return_value=True)
        dl.download_queue(
            [item],
            quality="1080p",
            skip_existing=False,
            auto_subtitle_callback=lambda items: seen.extend(items),
        )

        assert seen == []
        assert item.output == "/tmp/video.mp4"

    def test_subtitle_only_youtube_success_finishes_without_ai_callback(self):
        dl = Downloader(save_path="/tmp")
        item = DLItem(
            url="https://youtube.com/watch?v=abc",
            auto_subtitle=True,
            download_mode="subtitle_only",
            subtitle_source="youtube",
        )
        seen = []

        def fake_subtitle_download(dl_item):
            dl_item.output = "/tmp/video.ko.srt"
            dl_item._ai_subtitle_needed = False
            return True

        dl._download_youtube_subtitles_for_item = fake_subtitle_download
        dl.download_queue(
            [item],
            quality="1080p",
            skip_existing=False,
            auto_subtitle_callback=lambda items: seen.extend(items),
        )

        assert seen == []
        assert item.status == Status.COMPLETED
        assert item.output == "/tmp/video.ko.srt"

    def test_subtitle_track_selection_prefers_manual_korean_before_auto(self):
        info = {
            "subtitles": {"ko": [{"url": "manual"}]},
            "automatic_captions": {"ko": [{"url": "auto"}], "en": [{"url": "auto-en"}]},
        }

        assert Downloader._pick_subtitle_track(info, "ko") == ("ko", "manual")

    def test_subtitle_track_selection_prefers_korean_auto_before_english_manual(self):
        info = {
            "subtitles": {"en": [{"url": "manual-en"}]},
            "automatic_captions": {"ko": [{"url": "auto-ko"}]},
        }

        assert Downloader._pick_subtitle_track(info, "ko") == ("ko", "automatic")

    def test_youtube_subtitle_download_writes_plain_text_output(self, tmp_path, monkeypatch):
        calls = []
        info = {
            "title": "Video",
            "ext": "mp4",
            "subtitles": {"ko": [{"url": "manual"}]},
            "automatic_captions": {},
        }

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                calls.append((download, self.opts))
                if download:
                    (tmp_path / "Video.ko.srt").write_text(
                        "1\n00:00:00,000 --> 00:00:01,000\n안녕하세요\n",
                        encoding="utf-8",
                    )
                return info

            def prepare_filename(self, video_info):
                return str(tmp_path / "Video.mp4")

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FakeYoutubeDL),
        )
        mock_deps.has_ytdlp = True
        try:
            dl = Downloader(save_path=str(tmp_path))
            item = DLItem(
                url="https://youtube.com/watch?v=abc",
                title="Video",
                auto_subtitle=True,
                subtitle_source="youtube",
                subtitle_formats=["srt", "txt"],
            )

            assert dl._download_youtube_subtitles_for_item(item) is True
        finally:
            mock_deps.has_ytdlp = False

        assert item.output == str(tmp_path / "Video.ko.srt")
        assert item.subtitle_outputs == [
            str(tmp_path / "Video.ko.srt"),
            str(tmp_path / "Video.ko.txt"),
        ]
        assert (tmp_path / "Video.ko.txt").read_text(encoding="utf-8").strip() == "안녕하세요"
        assert calls[1][1]["writesubtitles"] is True
        assert calls[1][1]["writeautomaticsub"] is False


class TestPlaylistExtraction:
    """채널 재생목록과 재생목록 영상 추출"""

    def _install_fake_ytdlp(self, monkeypatch, info):
        calls = []

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                calls.append((url, download, self.opts))
                return info

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FakeYoutubeDL),
        )
        mock_deps.has_ytdlp = True
        return calls

    def teardown_method(self):
        mock_deps.has_ytdlp = False

    def test_extract_channel_playlists_normalizes_handle_url(self, monkeypatch):
        info = {
            "channel": "Test Channel",
            "entries": [
                {
                    "id": "PLabc",
                    "title": "강의 모음",
                    "url": "https://www.youtube.com/playlist?list=PLabc",
                    "playlist_count": 12,
                },
                {
                    "id": "PLdef",
                    "title": "Bare Playlist",
                    "url": "PLdef",
                    "n_entries": 3,
                },
            ],
        }
        calls = self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp")
        playlists = dl.extract_channel_playlists("https://www.youtube.com/@test-channel")

        assert calls[0][0] == "https://www.youtube.com/@test-channel/playlists"
        assert playlists == [
            {
                "url": "https://www.youtube.com/playlist?list=PLabc",
                "title": "강의 모음",
                "id": "PLabc",
                "channel": "Test Channel",
                "video_count": 12,
                "index": 1,
            },
            {
                "url": "https://www.youtube.com/playlist?list=PLdef",
                "title": "Bare Playlist",
                "id": "PLdef",
                "channel": "Test Channel",
                "video_count": 3,
                "index": 2,
            },
        ]

    def test_extract_playlist_items_expands_video_ids_and_metadata(self, monkeypatch):
        info = {
            "entries": [
                {
                    "id": "abc123",
                    "url": "abc123",
                    "title": "첫 번째 영상",
                    "channel": "Test Channel",
                    "duration": 65,
                    "view_count": 1234,
                    "upload_date": "20240601",
                    "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
                },
                {
                    "id": "xyz789",
                    "webpage_url": "https://youtu.be/xyz789",
                    "title": "두 번째 영상",
                    "uploader": "Uploader",
                    "duration": 3661,
                    "view_count": 1000000,
                    "timestamp": 1719878400,
                    "thumbnails": [
                        {"url": "https://i.ytimg.com/vi/xyz789/default.jpg"},
                        {"url": "https://i.ytimg.com/vi/xyz789/maxresdefault.jpg"},
                    ],
                },
            ],
        }
        self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp")
        items = dl.extract_playlist_items("https://www.youtube.com/playlist?list=PLabc")

        assert items[0] == {
            "url": "https://www.youtube.com/watch?v=abc123",
            "title": "첫 번째 영상",
            "index": 1,
            "channel": "Test Channel",
            "duration": "1:05",
            "duration_seconds": 65,
            "view_count": 1234,
            "view_count_text": "1.2K",
            "upload_date": "2024-06-01",
            "upload_timestamp": 1717200000,
            "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
        }
        assert items[1]["url"] == "https://youtu.be/xyz789"
        assert items[1]["channel"] == "Uploader"
        assert items[1]["duration"] == "1:01:01"
        assert items[1]["view_count_text"] == "1.0M"
        assert items[1]["upload_date"] == "2024-07-02"
        assert items[1]["thumbnail"] == "https://i.ytimg.com/vi/xyz789/maxresdefault.jpg"

    def test_extract_playlist_items_adds_thumbnail_fallback_from_video_id(self, monkeypatch):
        info = {
            "entries": [
                {
                    "id": "fallback12",
                    "url": "fallback12",
                    "title": "썸네일 fallback 영상",
                },
            ],
        }
        self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp")
        items = dl.extract_playlist_items("https://www.youtube.com/playlist?list=PLabc")

        assert items[0]["thumbnail"] == "https://i.ytimg.com/vi/fallback12/hqdefault.jpg"

    def test_extract_channel_videos_loads_all_entries_from_plain_videos_tab(self, monkeypatch):
        info = {
            "entries": [
                {
                    "id": f"video{i}",
                    "title": f"영상 {i}",
                    "thumbnails": [{"url": f"https://i.ytimg.com/vi/video{i}/hqdefault.jpg"}],
                }
                for i in range(130)
            ],
        }
        calls = self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp", channel_cache_enabled=False)

        latest = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "latest")

        assert calls[0][0] == "https://www.youtube.com/@test-channel/videos"
        assert len(latest) == 130
        assert latest[0]["title"] == "영상 0"
        assert latest[-1]["title"] == "영상 129"

    def test_channel_tab_url_normalizes_youtube_channel_tabs(self):
        base = "https://www.youtube.com/@test-channel"

        assert Downloader._channel_tab_url(base, "videos") == (
            "https://www.youtube.com/@test-channel/videos"
        )
        assert Downloader._channel_tab_url(base + "/videos", "shorts") == (
            "https://www.youtube.com/@test-channel/shorts"
        )
        assert Downloader._channel_tab_url(base + "/shorts", "streams") == (
            "https://www.youtube.com/@test-channel/streams"
        )
        assert Downloader._channel_tab_url(base + "/featured", "community") == (
            "https://www.youtube.com/@test-channel/community"
        )

    @pytest.mark.parametrize(
        ("tab", "expected_url"),
        [
            ("videos", "https://www.youtube.com/@test-channel/videos"),
            ("shorts", "https://www.youtube.com/@test-channel/shorts"),
            ("streams", "https://www.youtube.com/@test-channel/streams"),
        ],
    )
    def test_extract_channel_tab_videos_uses_requested_youtube_tab(
        self,
        monkeypatch,
        tab,
        expected_url,
    ):
        info = {
            "entries": [
                {
                    "id": f"{tab}-1",
                    "title": f"{tab} 영상",
                    "url": f"https://www.youtube.com/watch?v={tab}-1",
                },
            ],
        }
        calls = self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp", channel_cache_enabled=False)
        items = dl.extract_channel_tab_videos("https://www.youtube.com/@test-channel", tab)

        assert calls[0][0] == expected_url
        assert items[0]["title"] == f"{tab} 영상"

    def test_extract_channel_videos_date_reverses_latest_order_when_dates_are_missing(self, monkeypatch):
        info = {
            "entries": [
                {"id": "new333", "title": "최신 영상"},
                {"id": "middle222", "title": "중간 영상"},
                {"id": "old111", "title": "오래된 영상"},
            ],
        }
        self._install_fake_ytdlp(monkeypatch, info)

        dl = Downloader(save_path="/tmp", channel_cache_enabled=False)

        date = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "date")

        assert [item["title"] for item in date] == ["오래된 영상", "중간 영상", "최신 영상"]

    def test_extract_channel_videos_popular_enriches_missing_view_counts(self, monkeypatch):
        channel_info = {
            "entries": [
                {"id": "low111", "title": "낮은 조회수", "url": "https://www.youtube.com/watch?v=low111"},
                {"id": "high222", "title": "높은 조회수", "url": "https://www.youtube.com/watch?v=high222"},
                {"id": "mid333", "title": "중간 조회수", "url": "https://www.youtube.com/watch?v=mid333"},
            ],
        }
        video_info = {
            "https://www.youtube.com/watch?v=low111": {
                "id": "low111",
                "title": "낮은 조회수",
                "webpage_url": "https://www.youtube.com/watch?v=low111",
                "view_count": 10,
                "upload_date": "20240101",
                "thumbnail": "https://i.ytimg.com/vi/low111/maxresdefault.jpg",
            },
            "https://www.youtube.com/watch?v=high222": {
                "id": "high222",
                "title": "높은 조회수",
                "webpage_url": "https://www.youtube.com/watch?v=high222",
                "view_count": 300,
                "upload_date": "20240201",
                "thumbnail": "https://i.ytimg.com/vi/high222/maxresdefault.jpg",
            },
            "https://www.youtube.com/watch?v=mid333": {
                "id": "mid333",
                "title": "중간 조회수",
                "webpage_url": "https://www.youtube.com/watch?v=mid333",
                "view_count": 100,
                "upload_date": "20240301",
                "thumbnail": "https://i.ytimg.com/vi/mid333/maxresdefault.jpg",
            },
        }
        calls = []

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                calls.append((url, download, self.opts))
                if url.endswith("/videos"):
                    return channel_info
                return video_info[url]

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FakeYoutubeDL),
        )
        mock_deps.has_ytdlp = True

        dl = Downloader(save_path="/tmp", channel_cache_enabled=False)

        popular = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "popular")

        assert calls[0][0] == "https://www.youtube.com/@test-channel/videos"
        assert {call[0] for call in calls[1:]} == set(video_info)
        assert [item["title"] for item in popular] == ["높은 조회수", "중간 조회수", "낮은 조회수"]
        assert popular[0]["view_count"] == 300
        assert popular[0]["upload_date"] == "2024-02-01"
        assert popular[0]["thumbnail"] == "https://i.ytimg.com/vi/high222/maxresdefault.jpg"

    def test_extract_channel_videos_reuses_cached_video_list(self, monkeypatch, tmp_path):
        info = {
            "entries": [
                {"id": "a", "title": "A", "url": "https://www.youtube.com/watch?v=a"},
                {"id": "b", "title": "B", "url": "https://www.youtube.com/watch?v=b"},
            ],
        }
        calls = self._install_fake_ytdlp(monkeypatch, info)
        cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=10**12)

        dl = Downloader(save_path="/tmp", channel_cache=cache)

        first = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "latest")
        second = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "latest")

        assert [item["title"] for item in first] == ["A", "B"]
        assert [item["title"] for item in second] == ["A", "B"]
        assert len(calls) == 1

    def test_extract_channel_tab_videos_keeps_cache_per_youtube_tab(self, monkeypatch, tmp_path):
        calls = []

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                calls.append(url)
                tab = url.rsplit("/", 1)[-1]
                return {
                    "entries": [
                        {
                            "id": f"{tab}-1",
                            "title": f"{tab} item",
                            "url": f"https://www.youtube.com/watch?v={tab}-1",
                        }
                    ],
                }

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FakeYoutubeDL),
        )
        mock_deps.has_ytdlp = True
        cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=10**12)
        dl = Downloader(save_path="/tmp", channel_cache=cache)

        videos_first = dl.extract_channel_tab_videos("https://www.youtube.com/@test-channel", "videos")
        shorts_first = dl.extract_channel_tab_videos("https://www.youtube.com/@test-channel", "shorts")
        videos_second = dl.extract_channel_tab_videos("https://www.youtube.com/@test-channel", "videos")
        shorts_second = dl.extract_channel_tab_videos("https://www.youtube.com/@test-channel", "shorts")

        assert [item["title"] for item in videos_first] == ["videos item"]
        assert [item["title"] for item in shorts_first] == ["shorts item"]
        assert [item["title"] for item in videos_second] == ["videos item"]
        assert [item["title"] for item in shorts_second] == ["shorts item"]
        assert calls == [
            "https://www.youtube.com/@test-channel/videos",
            "https://www.youtube.com/@test-channel/shorts",
        ]

    def test_extract_channel_videos_force_refresh_bypasses_cache(self, monkeypatch, tmp_path):
        call_count = {"value": 0}

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                call_count["value"] += 1
                return {
                    "entries": [
                        {
                            "id": f"v{call_count['value']}",
                            "title": f"영상 {call_count['value']}",
                            "url": f"https://www.youtube.com/watch?v=v{call_count['value']}",
                        }
                    ],
                }

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FakeYoutubeDL),
        )
        mock_deps.has_ytdlp = True
        cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=10**12)
        dl = Downloader(save_path="/tmp", channel_cache=cache)

        first = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "latest")
        second = dl.extract_channel_videos(
            "https://www.youtube.com/@test-channel",
            "latest",
            force_refresh=True,
        )

        assert [item["title"] for item in first] == ["영상 1"]
        assert [item["title"] for item in second] == ["영상 2"]
        assert call_count["value"] == 2

    def test_extract_channel_videos_popular_reuses_cached_view_counts(self, monkeypatch, tmp_path):
        cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=10**12)
        channel_url = "https://www.youtube.com/@test-channel/videos"
        cache.save_channel_videos(
            channel_url,
            [
                {
                    "url": "https://www.youtube.com/watch?v=low",
                    "title": "낮은 조회수",
                    "index": 1,
                    "view_count": 10,
                    "view_count_text": "10",
                    "metadata_fetched_at": 100,
                },
                {
                    "url": "https://www.youtube.com/watch?v=high",
                    "title": "높은 조회수",
                    "index": 2,
                    "view_count": 300,
                    "view_count_text": "300",
                    "metadata_fetched_at": 100,
                },
            ],
            fetched_at=100,
        )

        class FailingYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_info(self, url, download=False):
                raise AssertionError("cache hit should not call yt-dlp")

        monkeypatch.setitem(
            sys.modules,
            "yt_dlp",
            SimpleNamespace(YoutubeDL=FailingYoutubeDL),
        )
        mock_deps.has_ytdlp = True

        dl = Downloader(save_path="/tmp", channel_cache=cache)

        popular = dl.extract_channel_videos("https://www.youtube.com/@test-channel", "popular")

        assert [item["title"] for item in popular] == ["높은 조회수", "낮은 조회수"]

    def test_sort_playlist_items_supports_video_browsing_columns(self):
        items = [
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
        ]

        assert [i["title"] for i in Downloader.sort_playlist_items(items, "title")] == [
            "Alpha",
            "Beta",
        ]
        assert [i["title"] for i in Downloader.sort_playlist_items(items, "upload_date", True)] == [
            "Alpha",
            "Beta",
        ]
        assert [i["title"] for i in Downloader.sort_playlist_items(items, "duration")] == [
            "Alpha",
            "Beta",
        ]
        assert [i["title"] for i in Downloader.sort_playlist_items(items, "views", True)] == [
            "Alpha",
            "Beta",
        ]
        assert [i["title"] for i in Downloader.sort_playlist_items(items, "index")] == [
            "Alpha",
            "Beta",
        ]
