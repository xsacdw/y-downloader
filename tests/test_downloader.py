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


@pytest.mark.parametrize(("start", "end", "expected"), [
    ("00:44", "00:48", {"start_time": 44, "end_time": 48}),
    (None, "5", {"start_time": 0, "end_time": 5}),
    ("5", None, {"start_time": 5, "end_time": float("inf")}),
    ("9", "5", None),
    ("invalid", "5", None),
])
def test_download_item_section(tmp_path, start, end, expected):
    item = DLItem(url="https://www.youtube.com/watch?v=abc", start_time=start, end_time=end)
    client = MagicMock()
    ydl = client.return_value.__enter__.return_value
    ydl.extract_info.return_value = {"title": "Sample", "requested_downloads": [
        {"filepath": str(tmp_path / "Sample clip.mp4")},
    ]}
    with patch.object(mock_deps, "has_ytdlp", True), patch.dict(
        sys.modules, {"yt_dlp": MagicMock(YoutubeDL=client)}
    ):
        assert Downloader(str(tmp_path)).download_item(item, "720p", True) is (expected is not None)

    if expected is None:
        client.assert_not_called()
    else:
        opts = client.call_args.args[0]
        assert opts["download_ranges"]({"duration": 60}, ydl) == [expected]
        assert "download_archive" not in opts
        assert opts["force_keyframes_at_cuts"]
        assert item.output == str(tmp_path / "Sample clip.mp4")
