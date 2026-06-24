#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py 모듈 단위 테스트
- DLItem, TRItem, Status, Config, SearchResult 검증
"""

import sys
import os

# 프로젝트 루트를 sys.path에 추가하여 import 가능하게 만듦
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from config import Config, Status, DLItem, TRItem, SearchResult


# ---------------------------------------------------------------------------
# Status enum
# ---------------------------------------------------------------------------
class TestStatus:
    """Status enum 값 검증"""

    def test_status_pending_value(self):
        assert Status.PENDING.value == "대기"

    def test_status_downloading_value(self):
        assert Status.DOWNLOADING.value == "다운로드"

    def test_status_extracting_value(self):
        assert Status.EXTRACTING.value == "추출"

    def test_status_transcribing_value(self):
        assert Status.TRANSCRIBING.value == "변환"

    def test_status_diarizing_value(self):
        assert Status.DIARIZING.value == "화자분리"

    def test_status_translating_value(self):
        assert Status.TRANSLATING.value == "번역"

    def test_status_uploading_value(self):
        assert Status.UPLOADING.value == "업로드"

    def test_status_completed_value(self):
        assert Status.COMPLETED.value == "완료"

    def test_status_failed_value(self):
        assert Status.FAILED.value == "실패"

    def test_status_cancelled_value(self):
        assert Status.CANCELLED.value == "취소"

    def test_status_retrying_value(self):
        assert Status.RETRYING.value == "재시도"

    def test_status_member_count(self):
        """Status enum은 11개의 멤버를 가져야 한다"""
        assert len(Status) == 11

    def test_status_lookup_by_name(self):
        assert Status["PENDING"] is Status.PENDING
        assert Status["COMPLETED"] is Status.COMPLETED

    def test_status_invalid_name_raises(self):
        with pytest.raises(KeyError):
            _ = Status["NONEXISTENT"]


# ---------------------------------------------------------------------------
# Config constants
# ---------------------------------------------------------------------------
class TestConfig:
    """Config 클래스의 상수 검증"""

    def test_quality_formats_contains_expected_keys(self):
        expected = {"720p", "1080p", "4K", "MP3"}
        assert set(Config.QUALITY_FORMATS.keys()) == expected

    def test_quality_formats_mp3_is_bestaudio(self):
        assert "bestaudio" in Config.QUALITY_FORMATS["MP3"]

    def test_supported_ext_is_frozenset(self):
        assert isinstance(Config.SUPPORTED_EXT, frozenset)

    def test_supported_ext_contains_common_formats(self):
        for ext in (".mp3", ".mp4", ".wav", ".m4a", ".flac"):
            assert ext in Config.SUPPORTED_EXT, f"{ext} should be in SUPPORTED_EXT"

    def test_supported_ext_does_not_contain_txt(self):
        assert ".txt" not in Config.SUPPORTED_EXT

    def test_login_errors_is_frozenset(self):
        assert isinstance(Config.LOGIN_ERRORS, frozenset)

    def test_login_errors_contains_expected_patterns(self):
        for pattern in ("login", "403", "401", "private"):
            assert pattern in Config.LOGIN_ERRORS

    def test_output_fmts(self):
        assert Config.OUTPUT_FMTS == ["SRT", "TXT", "VTT", "JSON"]

    def test_whisper_langs_contains_auto(self):
        assert "auto" in Config.WHISPER_LANGS

    def test_whisper_langs_contains_ko(self):
        assert "ko" in Config.WHISPER_LANGS

    def test_max_retry(self):
        assert Config.MAX_RETRY == 3

    def test_batch_size(self):
        assert Config.BATCH_SIZE == 5

    def test_themes_has_light_and_dark(self):
        assert "light" in Config.THEMES
        assert "dark" in Config.THEMES

    def test_themes_light_has_bg_fg(self):
        assert "bg" in Config.THEMES["light"]
        assert "fg" in Config.THEMES["light"]

    def test_themes_dark_has_bg_fg(self):
        assert "bg" in Config.THEMES["dark"]
        assert "fg" in Config.THEMES["dark"]

    def test_cloud_services(self):
        assert "없음" in Config.CLOUD_SERVICES
        assert "Google Drive" in Config.CLOUD_SERVICES


# ---------------------------------------------------------------------------
# DLItem
# ---------------------------------------------------------------------------
class TestDLItem:
    """DLItem 데이터클래스 검증"""

    def test_creation_with_url_only(self):
        item = DLItem(url="https://example.com/video")
        assert item.url == "https://example.com/video"
        assert item.status == Status.PENDING
        assert item.progress == 0
        assert item.retry == 0

    def test_creation_with_title(self):
        item = DLItem(url="https://example.com", title="My Video")
        assert item.title == "My Video"

    def test_post_init_truncates_url_as_title(self):
        """title이 비어있으면 url의 처음 45자 + '...'로 설정"""
        long_url = "https://www.youtube.com/watch?v=abcdefghijklmnop1234567890extra"
        assert len(long_url) > 45
        item = DLItem(url=long_url)
        assert item.title == long_url[:45] + "..."
        assert len(item.title) == 48

    def test_post_init_short_url_no_truncation(self):
        """짧은 url은 그대로 title로 사용"""
        short_url = "https://youtu.be/abc"
        item = DLItem(url=short_url)
        assert item.title == short_url

    def test_post_init_exact_45_chars_no_truncation(self):
        """정확히 45자인 url은 잘리지 않음"""
        url_45 = "a" * 45
        item = DLItem(url=url_45)
        assert item.title == url_45

    def test_post_init_46_chars_truncated(self):
        """46자인 url은 잘림"""
        url_46 = "a" * 46
        item = DLItem(url=url_46)
        assert item.title == "a" * 45 + "..."

    def test_to_dict(self):
        item = DLItem(
            url="https://example.com",
            title="Test",
            status=Status.COMPLETED,
            output="/tmp/test.mp4",
            retry=1,
            start_time="00:01:00",
            end_time="00:05:00",
            auto_subtitle=True,
            auto_scene_extract=True,
            download_mode="video_subtitle",
            subtitle_source="auto",
            subtitle_language="ko",
            subtitle_formats=["srt", "txt"],
            subtitle_fallback_ai=True,
        )
        d = item.to_dict()
        assert d["url"] == "https://example.com"
        assert d["title"] == "Test"
        assert d["status"] == "COMPLETED"
        assert d["output"] == "/tmp/test.mp4"
        assert d["retry"] == 1
        assert d["start_time"] == "00:01:00"
        assert d["end_time"] == "00:05:00"
        assert d["auto_subtitle"] is True
        assert d["auto_scene_extract"] is True
        assert d["download_mode"] == "video_subtitle"
        assert d["subtitle_source"] == "auto"
        assert d["subtitle_language"] == "ko"
        assert d["subtitle_formats"] == ["srt", "txt"]
        assert d["subtitle_fallback_ai"] is True

    def test_to_dict_pending_status(self):
        item = DLItem(url="https://example.com", title="T")
        d = item.to_dict()
        assert d["status"] == "PENDING"

    def test_from_dict_minimal(self):
        d = {"url": "https://example.com"}
        item = DLItem.from_dict(d)
        assert item.url == "https://example.com"
        assert item.status == Status.PENDING
        assert item.retry == 0
        assert item.auto_subtitle is False
        assert item.auto_scene_extract is False
        assert item.download_mode == "video"
        assert item.subtitle_source == "ai"
        assert item.subtitle_language == "ko"
        assert item.subtitle_formats == ["srt", "txt"]
        assert item.subtitle_fallback_ai is True

    def test_from_dict_full(self):
        d = {
            "url": "https://example.com",
            "title": "Video",
            "status": "COMPLETED",
            "output": "/tmp/v.mp4",
            "retry": 2,
            "start_time": "00:00:10",
            "end_time": "00:01:00",
            "auto_subtitle": True,
            "auto_scene_extract": True,
            "download_mode": "subtitle_only",
            "subtitle_source": "youtube",
            "subtitle_language": "en",
            "subtitle_formats": ["srt", "txt"],
            "subtitle_fallback_ai": False,
        }
        item = DLItem.from_dict(d)
        assert item.title == "Video"
        assert item.status == Status.COMPLETED
        assert item.output == "/tmp/v.mp4"
        assert item.retry == 2
        assert item.start_time == "00:00:10"
        assert item.end_time == "00:01:00"
        assert item.auto_subtitle is True
        assert item.auto_scene_extract is True
        assert item.download_mode == "subtitle_only"
        assert item.subtitle_source == "youtube"
        assert item.subtitle_language == "en"
        assert item.subtitle_formats == ["srt", "txt"]
        assert item.subtitle_fallback_ai is False

    def test_from_dict_invalid_status_falls_back_to_pending(self):
        d = {"url": "https://example.com", "status": "INVALID_STATUS"}
        item = DLItem.from_dict(d)
        assert item.status == Status.PENDING

    def test_from_dict_missing_status_defaults_to_pending(self):
        d = {"url": "https://example.com"}
        item = DLItem.from_dict(d)
        assert item.status == Status.PENDING

    def test_roundtrip_to_dict_from_dict(self):
        original = DLItem(
            url="https://test.com",
            title="Roundtrip",
            start_time="01:00:00",
            end_time="01:30:00",
            auto_subtitle=True,
            auto_scene_extract=True,
            download_mode="video_subtitle",
            subtitle_source="auto",
        )
        restored = DLItem.from_dict(original.to_dict())
        assert restored.url == original.url
        assert restored.title == original.title
        assert restored.start_time == original.start_time
        assert restored.end_time == original.end_time
        assert restored.auto_subtitle == original.auto_subtitle
        assert restored.auto_scene_extract == original.auto_scene_extract
        assert restored.download_mode == original.download_mode
        assert restored.subtitle_source == original.subtitle_source


# ---------------------------------------------------------------------------
# TRItem
# ---------------------------------------------------------------------------
class TestTRItem:
    """TRItem 데이터클래스 검증"""

    def test_creation_with_filepath_only(self):
        item = TRItem(filepath="/tmp/audio.wav")
        assert item.filepath == "/tmp/audio.wav"
        assert item.filename == "audio.wav"
        assert item.status == Status.PENDING
        assert item.progress == 0
        assert item.outputs == []
        assert item.speaker_map == {}

    def test_creation_with_explicit_filename(self):
        item = TRItem(filepath="/tmp/audio.wav", filename="custom.wav")
        assert item.filename == "custom.wav"

    def test_post_init_extracts_filename(self):
        item = TRItem(filepath="/home/user/music/song.mp3")
        assert item.filename == "song.mp3"

    def test_to_dict(self):
        item = TRItem(
            filepath="/tmp/audio.wav",
            status=Status.COMPLETED,
            outputs=["/tmp/audio.srt", "/tmp/audio.txt"],
            retry=1,
            start_time="00:00:30",
            end_time="00:05:00",
            speaker_map={"SPEAKER_00": "Alice"},
            auto_scene_extract=True,
        )
        d = item.to_dict()
        assert d["filepath"] == "/tmp/audio.wav"
        assert d["status"] == "COMPLETED"
        assert d["outputs"] == ["/tmp/audio.srt", "/tmp/audio.txt"]
        assert d["retry"] == 1
        assert d["start_time"] == "00:00:30"
        assert d["end_time"] == "00:05:00"
        assert d["speaker_map"] == {"SPEAKER_00": "Alice"}
        assert d["auto_scene_extract"] is True

    def test_from_dict_minimal(self):
        d = {"filepath": "/tmp/test.m4a"}
        item = TRItem.from_dict(d)
        assert item.filepath == "/tmp/test.m4a"
        assert item.status == Status.PENDING
        assert item.outputs == []
        assert item.speaker_map == {}
        assert item.auto_scene_extract is False

    def test_from_dict_full(self):
        d = {
            "filepath": "/tmp/test.m4a",
            "status": "COMPLETED",
            "outputs": ["/tmp/test.srt"],
            "retry": 1,
            "start_time": "00:01:00",
            "end_time": "00:10:00",
            "speaker_map": {"SPEAKER_01": "Bob"},
            "auto_scene_extract": True,
        }
        item = TRItem.from_dict(d)
        assert item.status == Status.COMPLETED
        assert item.outputs == ["/tmp/test.srt"]
        assert item.retry == 1
        assert item.start_time == "00:01:00"
        assert item.end_time == "00:10:00"
        assert item.speaker_map == {"SPEAKER_01": "Bob"}
        assert item.auto_scene_extract is True

    def test_from_dict_invalid_status_falls_back_to_pending(self):
        d = {"filepath": "/tmp/x.wav", "status": "BOGUS"}
        item = TRItem.from_dict(d)
        assert item.status == Status.PENDING

    def test_roundtrip_to_dict_from_dict(self):
        original = TRItem(
            filepath="/data/lecture.mp4",
            start_time="00:10:00",
            end_time="00:20:00",
            speaker_map={"SPEAKER_00": "Prof", "SPEAKER_01": "Student"},
            auto_scene_extract=True,
        )
        original.outputs = ["/data/lecture.srt"]
        restored = TRItem.from_dict(original.to_dict())
        assert restored.filepath == original.filepath
        assert restored.start_time == original.start_time
        assert restored.end_time == original.end_time
        assert restored.speaker_map == original.speaker_map
        assert restored.outputs == original.outputs
        assert restored.auto_scene_extract == original.auto_scene_extract

    def test_outputs_default_factory_independent(self):
        """각 TRItem의 outputs 리스트는 독립적이어야 함"""
        a = TRItem(filepath="/tmp/a.wav")
        b = TRItem(filepath="/tmp/b.wav")
        a.outputs.append("test.srt")
        assert b.outputs == []

    def test_speaker_map_default_factory_independent(self):
        """각 TRItem의 speaker_map 딕셔너리는 독립적이어야 함"""
        a = TRItem(filepath="/tmp/a.wav")
        b = TRItem(filepath="/tmp/b.wav")
        a.speaker_map["SPEAKER_00"] = "Alice"
        assert b.speaker_map == {}


# ---------------------------------------------------------------------------
# SearchResult
# ---------------------------------------------------------------------------
class TestSearchResult:
    """SearchResult 데이터클래스 검증"""

    def test_creation(self):
        sr = SearchResult(
            url="https://youtube.com/watch?v=abc",
            title="Test Video",
            channel="TestChannel",
            duration="3:45",
        )
        assert sr.url == "https://youtube.com/watch?v=abc"
        assert sr.title == "Test Video"
        assert sr.channel == "TestChannel"
        assert sr.duration == "3:45"
        assert sr.thumbnail == ""
        assert sr.view_count == ""
        assert sr.upload_date == ""
        assert sr.upload_timestamp == 0

    def test_str_representation(self):
        sr = SearchResult(
            url="https://youtube.com/watch?v=abc",
            title="My Video",
            channel="MyChannel",
            duration="10:30",
        )
        result = str(sr)
        assert result == "My Video - MyChannel (10:30)"

    def test_str_with_long_title(self):
        sr = SearchResult(
            url="https://youtube.com/watch?v=abc",
            title="A" * 100,
            channel="Ch",
            duration="1:00",
        )
        expected = f"{'A' * 100} - Ch (1:00)"
        assert str(sr) == expected

# ---------------------------------------------------------------------------
# WHISPER_MODELS presets
# ---------------------------------------------------------------------------
class TestWhisperModels:
    """WHISPER_MODELS 프리셋 검증"""

    def test_whisper_models_has_required_keys(self):
        from config import WHISPER_MODELS
        assert "large-v3-turbo-8bit" in WHISPER_MODELS
        assert "large-v3" in WHISPER_MODELS
        assert "medium-ko" in WHISPER_MODELS

    def test_whisper_model_presets_have_required_fields(self):
        from config import WHISPER_MODELS
        for key, preset in WHISPER_MODELS.items():
            assert "label" in preset
            assert "mlx_repo" in preset  # can be None
            assert "faster_name" in preset
            assert "openai_name" in preset

    def test_default_whisper_model_exists(self):
        from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
        assert DEFAULT_WHISPER_MODEL in WHISPER_MODELS

    def test_medium_ko_has_no_mlx_repo(self):
        from config import WHISPER_MODELS
        assert WHISPER_MODELS["medium-ko"]["mlx_repo"] is None
        assert WHISPER_MODELS["medium-ko"]["faster_name"] is not None
        assert WHISPER_MODELS["medium-ko"]["openai_name"] is not None

    def test_default_is_large_v3_turbo_8bit(self):
        from config import DEFAULT_WHISPER_MODEL
        assert DEFAULT_WHISPER_MODEL == "large-v3-turbo-8bit"


    def test_creation_with_all_fields(self):
        sr = SearchResult(
            url="https://youtube.com/watch?v=abc",
            title="Full Video",
            channel="FullChannel",
            duration="1:23:45",
            thumbnail="https://img.youtube.com/vi/abc/hq.jpg",
            view_count="1.5M",
            upload_date="2024-01-15",
            upload_timestamp=1705305600,
        )
        assert sr.thumbnail == "https://img.youtube.com/vi/abc/hq.jpg"
        assert sr.view_count == "1.5M"
        assert sr.upload_date == "2024-01-15"
        assert sr.upload_timestamp == 1705305600
