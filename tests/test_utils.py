#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
utils.py 모듈 단위 테스트
- 순수 함수 위주 테스트 (외부 의존성 불필요)
"""

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from pathlib import Path
from utils import (
    fmt_time,
    fmt_eta,
    fmt_duration,
    parse_time_str,
    seconds_to_time_str,
    is_login_err,
    unique_path,
    json_load,
    json_save,
    sanitize_filename,
    is_playlist_url,
)


# ---------------------------------------------------------------------------
# fmt_time
# ---------------------------------------------------------------------------
class TestFmtTime:
    """fmt_time: 시간(초)을 다양한 포맷 문자열로 변환"""

    # -- SRT 형식 (기본) --
    def test_srt_zero(self):
        assert fmt_time(0, "srt") == "00:00:00,000"

    def test_srt_seconds_only(self):
        assert fmt_time(5.0, "srt") == "00:00:05,000"

    def test_srt_with_milliseconds(self):
        assert fmt_time(1.234, "srt") == "00:00:01,234"

    def test_srt_minutes_and_seconds(self):
        assert fmt_time(125.5, "srt") == "00:02:05,500"

    def test_srt_hours(self):
        assert fmt_time(3661.0, "srt") == "01:01:01,000"

    def test_srt_is_default_format(self):
        assert fmt_time(10.0) == fmt_time(10.0, "srt")

    # -- VTT 형식 --
    def test_vtt_zero(self):
        assert fmt_time(0, "vtt") == "00:00:00.000"

    def test_vtt_with_milliseconds(self):
        assert fmt_time(1.234, "vtt") == "00:00:01.234"

    def test_vtt_hours(self):
        assert fmt_time(7200.5, "vtt") == "02:00:00.500"

    def test_vtt_uses_dot_not_comma(self):
        result = fmt_time(0.1, "vtt")
        assert "." in result
        assert "," not in result

    # -- simple (기타) 형식 --
    def test_simple_zero(self):
        assert fmt_time(0, "simple") == "00:00"

    def test_simple_seconds(self):
        assert fmt_time(30.0, "simple") == "00:30"

    def test_simple_minutes(self):
        assert fmt_time(150.0, "simple") == "02:30"

    def test_simple_hours(self):
        """시간대를 분으로 환산하여 MM:SS 형태"""
        assert fmt_time(3661.0, "simple") == "61:01"

    def test_simple_large_value(self):
        # 2시간 = 7200초 -> 120:00
        assert fmt_time(7200.0, "simple") == "120:00"


# ---------------------------------------------------------------------------
# fmt_eta
# ---------------------------------------------------------------------------
class TestFmtEta:
    """fmt_eta: 남은 시간(초)을 MM:SS로 포맷팅"""

    def test_zero(self):
        assert fmt_eta(0) == "00:00"

    def test_seconds_only(self):
        assert fmt_eta(45) == "00:45"

    def test_minutes_and_seconds(self):
        assert fmt_eta(125) == "02:05"

    def test_exact_minute(self):
        assert fmt_eta(60) == "01:00"

    def test_large_value(self):
        assert fmt_eta(600) == "10:00"

    def test_negative_returns_dashes(self):
        assert fmt_eta(-1) == "--:--"

    def test_negative_large_returns_dashes(self):
        assert fmt_eta(-100) == "--:--"


# ---------------------------------------------------------------------------
# fmt_duration
# ---------------------------------------------------------------------------
class TestFmtDuration:
    """fmt_duration: 지속 시간을 한국어 읽기 쉬운 형식으로 변환"""

    def test_zero_seconds(self):
        assert fmt_duration(0) == "0초"

    def test_seconds_only(self):
        assert fmt_duration(45) == "45초"

    def test_under_60_shows_seconds(self):
        assert fmt_duration(59) == "59초"

    def test_exactly_60_shows_minutes(self):
        assert fmt_duration(60) == "1분 0초"

    def test_minutes_and_seconds(self):
        assert fmt_duration(125) == "2분 5초"

    def test_under_3600_shows_minutes(self):
        assert fmt_duration(3599) == "59분 59초"

    def test_exactly_3600_shows_hours(self):
        assert fmt_duration(3600) == "1시간 0분"

    def test_hours_and_minutes(self):
        assert fmt_duration(5400) == "1시간 30분"

    def test_large_hours(self):
        assert fmt_duration(36000) == "10시간 0분"


# ---------------------------------------------------------------------------
# parse_time_str
# ---------------------------------------------------------------------------
class TestParseTimeStr:
    """parse_time_str: 다양한 시간 문자열을 초 단위로 변환"""

    # -- HH:MM:SS --
    def test_hhmmss_zero(self):
        assert parse_time_str("00:00:00") == 0

    def test_hhmmss_basic(self):
        assert parse_time_str("01:02:03") == 3723.0

    def test_hhmmss_hours_only(self):
        assert parse_time_str("02:00:00") == 7200.0

    def test_hhmmss_single_digit_hour(self):
        assert parse_time_str("1:30:00") == 5400.0

    # -- MM:SS --
    def test_mmss_basic(self):
        assert parse_time_str("05:30") == 330.0

    def test_mmss_zero(self):
        assert parse_time_str("00:00") == 0

    def test_mmss_single_digit_minute(self):
        assert parse_time_str("3:45") == 225.0

    # -- seconds (bare number) --
    def test_bare_integer(self):
        assert parse_time_str("120") == 120.0

    def test_bare_float(self):
        assert parse_time_str("30.5") == 30.5

    def test_bare_zero(self):
        assert parse_time_str("0") == 0.0

    # -- empty / invalid --
    def test_empty_string(self):
        assert parse_time_str("") is None

    def test_whitespace_only(self):
        assert parse_time_str("   ") is None

    def test_none_input(self):
        """None이 아닌 빈 문자열을 기대하지만, 함수 시그니처가 str이므로 빈문자열로 테스트"""
        assert parse_time_str("") is None

    def test_invalid_text(self):
        assert parse_time_str("abc") is None

    def test_invalid_format(self):
        assert parse_time_str("xx:yy:zz") is None

    def test_whitespace_padding(self):
        """앞뒤 공백이 있어도 정상 파싱"""
        assert parse_time_str("  01:30  ") == 90.0


# ---------------------------------------------------------------------------
# seconds_to_time_str
# ---------------------------------------------------------------------------
class TestSecondsToTimeStr:
    """seconds_to_time_str: 초를 HH:MM:SS 형식으로 변환"""

    def test_zero(self):
        assert seconds_to_time_str(0) == "00:00:00"

    def test_seconds_only(self):
        assert seconds_to_time_str(45) == "00:00:45"

    def test_minutes_and_seconds(self):
        assert seconds_to_time_str(125) == "00:02:05"

    def test_hours(self):
        assert seconds_to_time_str(3661) == "01:01:01"

    def test_large_value(self):
        assert seconds_to_time_str(36000) == "10:00:00"

    def test_float_truncates(self):
        assert seconds_to_time_str(59.9) == "00:00:59"


# ---------------------------------------------------------------------------
# is_login_err
# ---------------------------------------------------------------------------
class TestIsLoginErr:
    """is_login_err: 에러 메시지에 로그인 관련 패턴이 포함되어 있는지 확인"""

    def test_login_keyword(self):
        assert is_login_err("Please login to continue") is True

    def test_logged_in_keyword(self):
        assert is_login_err("You must be logged-in") is True

    def test_sign_in_keyword(self):
        assert is_login_err("Sign in required") is True

    def test_private_keyword(self):
        assert is_login_err("This video is private") is True

    def test_403_keyword(self):
        assert is_login_err("HTTP Error 403: Forbidden") is True

    def test_401_keyword(self):
        assert is_login_err("HTTP Error 401: Unauthorized") is True

    def test_korean_login(self):
        assert is_login_err("로그인이 필요합니다") is True

    def test_korean_private(self):
        assert is_login_err("비공개 동영상입니다") is True

    def test_case_insensitive(self):
        assert is_login_err("LOGIN REQUIRED") is True
        assert is_login_err("PRIVATE video") is True

    def test_no_match(self):
        assert is_login_err("Network timeout error") is False

    def test_empty_string(self):
        assert is_login_err("") is False

    def test_unrelated_error(self):
        assert is_login_err("Video format not available") is False


# ---------------------------------------------------------------------------
# unique_path
# ---------------------------------------------------------------------------
class TestUniquePath:
    """unique_path: 중복되지 않는 파일 경로 생성"""

    def test_no_conflict(self, tmp_path):
        """파일이 존재하지 않으면 원본 경로 반환"""
        path = str(tmp_path / "video.mp4")
        assert unique_path(path) == path

    def test_with_one_conflict(self, tmp_path):
        """파일이 이미 존재하면 (1)을 붙인 경로 반환"""
        original = tmp_path / "video.mp4"
        original.touch()
        result = unique_path(str(original))
        expected = str(tmp_path / "video(1).mp4")
        assert result == expected

    def test_with_multiple_conflicts(self, tmp_path):
        """여러 개의 파일이 존재하면 다음 번호를 붙임"""
        original = tmp_path / "video.mp4"
        original.touch()
        (tmp_path / "video(1).mp4").touch()
        (tmp_path / "video(2).mp4").touch()
        result = unique_path(str(original))
        expected = str(tmp_path / "video(3).mp4")
        assert result == expected

    def test_preserves_extension(self, tmp_path):
        """확장자가 보존됨"""
        original = tmp_path / "audio.wav"
        original.touch()
        result = unique_path(str(original))
        assert result.endswith(".wav")

    def test_no_extension(self, tmp_path):
        """확장자가 없는 파일도 처리"""
        original = tmp_path / "README"
        original.touch()
        result = unique_path(str(original))
        expected = str(tmp_path / "README(1)")
        assert result == expected


# ---------------------------------------------------------------------------
# json_load / json_save
# ---------------------------------------------------------------------------
class TestJsonLoadSave:
    """json_load / json_save: JSON 파일 로드 및 저장"""

    def test_save_and_load_dict(self, tmp_path):
        path = tmp_path / "data.json"
        data = {"key": "value", "number": 42}
        assert json_save(path, data) is True
        loaded = json_load(path)
        assert loaded == data

    def test_save_and_load_list(self, tmp_path):
        path = tmp_path / "list.json"
        data = [1, 2, 3, "four"]
        assert json_save(path, data) is True
        loaded = json_load(path)
        assert loaded == data

    def test_save_and_load_unicode(self, tmp_path):
        path = tmp_path / "unicode.json"
        data = {"name": "한국어 테스트", "emoji": "OK"}
        assert json_save(path, data) is True
        loaded = json_load(path)
        assert loaded == data

    def test_load_nonexistent_returns_default(self, tmp_path):
        path = tmp_path / "nonexistent.json"
        assert json_load(path) == {}

    def test_load_nonexistent_with_custom_default(self, tmp_path):
        path = tmp_path / "nonexistent.json"
        assert json_load(path, default=[]) == []

    def test_load_nonexistent_with_none_default(self, tmp_path):
        path = tmp_path / "nonexistent.json"
        result = json_load(path, default=None)
        # default가 None이면 {}를 반환
        assert result == {}

    def test_load_corrupt_json_returns_default(self, tmp_path):
        path = tmp_path / "corrupt.json"
        path.write_text("not valid json {{{", encoding="utf-8")
        assert json_load(path) == {}

    def test_load_corrupt_json_with_custom_default(self, tmp_path):
        path = tmp_path / "corrupt.json"
        path.write_text("{broken", encoding="utf-8")
        assert json_load(path, default={"fallback": True}) == {"fallback": True}

    def test_save_returns_true_on_success(self, tmp_path):
        path = tmp_path / "test.json"
        assert json_save(path, {}) is True

    def test_save_creates_valid_json(self, tmp_path):
        path = tmp_path / "valid.json"
        data = {"a": 1, "b": [2, 3]}
        json_save(path, data)
        # 직접 파일 읽기로 검증
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        assert raw == data

    def test_save_to_invalid_path_returns_false(self):
        # 존재하지 않는 디렉토리
        invalid_path = Path("/nonexistent_dir_xyz/test.json")
        assert json_save(invalid_path, {"key": "value"}) is False


# ---------------------------------------------------------------------------
# sanitize_filename
# ---------------------------------------------------------------------------
class TestSanitizeFilename:
    """sanitize_filename: 파일명에서 특수문자 제거"""

    def test_normal_filename(self):
        assert sanitize_filename("video.mp4") == "video.mp4"

    def test_removes_angle_brackets(self):
        assert sanitize_filename("file<name>.txt") == "file_name_.txt"

    def test_removes_colon(self):
        assert sanitize_filename("time:stamp.txt") == "time_stamp.txt"

    def test_removes_quotes(self):
        assert sanitize_filename('say"hello".txt') == "say_hello_.txt"

    def test_removes_backslash(self):
        assert sanitize_filename("path\\file.txt") == "path_file.txt"

    def test_removes_pipe(self):
        assert sanitize_filename("a|b.txt") == "a_b.txt"

    def test_removes_question_mark(self):
        assert sanitize_filename("what?.txt") == "what_.txt"

    def test_removes_asterisk(self):
        assert sanitize_filename("star*.txt") == "star_.txt"

    def test_removes_slash(self):
        assert sanitize_filename("path/file.txt") == "path_file.txt"

    def test_strips_whitespace(self):
        assert sanitize_filename("  file.txt  ") == "file.txt"

    def test_multiple_invalid_chars(self):
        result = sanitize_filename('<test>:"file"|name?.mp4')
        assert "<" not in result
        assert ">" not in result
        assert ":" not in result
        assert '"' not in result
        assert "|" not in result
        assert "?" not in result

    def test_empty_string(self):
        assert sanitize_filename("") == ""

    def test_korean_characters_preserved(self):
        assert sanitize_filename("한국어 파일.mp4") == "한국어 파일.mp4"


# ---------------------------------------------------------------------------
# is_playlist_url
# ---------------------------------------------------------------------------
class TestIsPlaylistUrl:
    """is_playlist_url: URL이 플레이리스트/채널인지 판별"""

    def test_playlist_url(self):
        url = "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf"
        assert is_playlist_url(url) is True

    def test_watch_with_list_param(self):
        url = "https://www.youtube.com/watch?v=abc123&list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf"
        assert is_playlist_url(url) is True

    def test_channel_url(self):
        url = "https://www.youtube.com/channel/UCxxxxxxxxxxxxxx"
        assert is_playlist_url(url) is True

    def test_handle_url(self):
        url = "https://www.youtube.com/@channelname"
        assert is_playlist_url(url) is True

    def test_custom_channel_url(self):
        url = "https://www.youtube.com/c/channelname"
        assert is_playlist_url(url) is True

    def test_user_url(self):
        url = "https://www.youtube.com/user/username"
        assert is_playlist_url(url) is True

    def test_single_video_url(self):
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert is_playlist_url(url) is False

    def test_short_url(self):
        url = "https://youtu.be/dQw4w9WgXcQ"
        assert is_playlist_url(url) is False

    def test_non_youtube_url(self):
        url = "https://www.example.com/video"
        assert is_playlist_url(url) is False

    def test_empty_url(self):
        assert is_playlist_url("") is False

    def test_watch_without_list_param(self):
        url = "https://www.youtube.com/watch?v=abc123&t=120"
        assert is_playlist_url(url) is False
