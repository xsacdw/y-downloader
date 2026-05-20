#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
transcriber.py 모듈 단위 테스트
- 외부 의존성(whisper, pyannote 등) 없이 실행 가능한 순수 로직 테스트
- Transcriber 초기화, 콜백 기본값, get_speaker_name, get_model_status,
  cancel, unload_models 검증
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from pathlib import Path

# dependencies 모듈과 logging_config 모듈(loguru 의존)이 초기화 시 외부 패키지를
# import하므로 transcriber.py import 전에 mock한다.
mock_deps = MagicMock()
mock_deps.has_ytdlp = False
mock_deps.has_whisper = False
mock_deps.has_faster_whisper = False
mock_deps.has_cuda = False
mock_deps.has_diarization = False
mock_deps.has_translator = False
mock_deps.has_ffmpeg = False
mock_deps.whisper_backend = "mock"
mock_deps.whisper_model_class = None
mock_deps.diarization_pipeline_class = None
mock_deps.translator_class = None

mock_logging_config = MagicMock()
mock_logging_config.get_logger = MagicMock(return_value=MagicMock())

with patch.dict("sys.modules", {
    "dependencies": MagicMock(deps=mock_deps),
    "loguru": MagicMock(),
    "logging_config": mock_logging_config,
}):
    from transcriber import Status, TRItem, Transcriber


# ---------------------------------------------------------------------------
# Transcriber callback defaults (no callbacks = no-ops)
# ---------------------------------------------------------------------------
class TestTranscriberCallbackDefaults:
    """콜백을 전달하지 않았을 때 기본 no-op lambda가 설정되는지 검증"""

    def test_no_callbacks_does_not_raise(self):
        """콜백 없이 인스턴스 생성 가능"""
        tr = Transcriber(save_path="/tmp")
        # 모든 기본 콜백이 호출되어도 오류 없어야 함
        tr._on_log("test")
        tr._on_progress(50)
        tr._on_status("status")
        tr._on_detail({"stage": "test"})
        tr._on_preview("preview text")
        tr._on_segments(10, "50%")
        tr._on_complete(5, 0, 120.0)
        tr._on_queue_update()
        tr._on_item_progress(None, 50)
        tr._on_speakers_detected(None, ["SPEAKER_00"])

    def test_on_log_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_log("anything") is None

    def test_on_progress_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_progress(100) is None

    def test_on_status_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_status("test") is None

    def test_on_detail_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_detail({"stage": "test"}) is None

    def test_on_preview_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_preview("text") is None

    def test_on_segments_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_segments(10, "50%") is None

    def test_on_complete_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_complete(5, 0, 60.0) is None

    def test_on_queue_update_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_queue_update() is None

    def test_on_item_progress_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_item_progress("item", 75) is None

    def test_on_speakers_detected_default_is_noop(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._on_speakers_detected("item", ["SPEAKER_00"]) is None

    def test_custom_callback_is_used(self):
        """커스텀 콜백을 전달하면 해당 콜백이 호출됨"""
        log_messages = []
        tr = Transcriber(
            save_path="/tmp", on_log=lambda msg: log_messages.append(msg)
        )
        tr._on_log("hello")
        assert log_messages == ["hello"]

    def test_save_path_is_stored(self):
        tr = Transcriber(save_path="/my/output")
        assert tr.save_path == "/my/output"

    def test_hf_token_default_empty(self):
        tr = Transcriber(save_path="/tmp")
        assert tr.hf_token == ""

    def test_hf_token_custom(self):
        tr = Transcriber(save_path="/tmp", hf_token="hf_test_token")
        assert tr.hf_token == "hf_test_token"


# ---------------------------------------------------------------------------
# get_speaker_name
# ---------------------------------------------------------------------------
class TestGetSpeakerName:
    """get_speaker_name: 화자 ID에 대한 이름 반환 (우선순위: item_map > global_map > fallback)"""

    def test_fallback_to_speaker_id(self):
        """매핑이 없으면 speaker_id 그대로 반환"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {}
        assert tr.get_speaker_name("SPEAKER_00") == "SPEAKER_00"

    def test_global_map_used(self):
        """전역 매핑에 있으면 전역 매핑 사용"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_00": "Alice"}
        assert tr.get_speaker_name("SPEAKER_00") == "Alice"

    def test_item_map_takes_priority_over_global(self):
        """항목별 매핑이 전역 매핑보다 우선"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_00": "Alice"}
        item_map = {"SPEAKER_00": "Bob"}
        assert tr.get_speaker_name("SPEAKER_00", item_map=item_map) == "Bob"

    def test_item_map_none_falls_back_to_global(self):
        """item_map이 None이면 전역 매핑 사용"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_01": "Charlie"}
        assert tr.get_speaker_name("SPEAKER_01", item_map=None) == "Charlie"

    def test_item_map_empty_falls_back_to_global(self):
        """item_map이 빈 dict이면 전역 매핑 사용"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_02": "Diana"}
        assert tr.get_speaker_name("SPEAKER_02", item_map={}) == "Diana"

    def test_item_map_partial_coverage(self):
        """item_map에 없는 키는 전역 매핑에서 찾음"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_00": "Alice", "SPEAKER_01": "Bob"}
        item_map = {"SPEAKER_00": "Custom"}
        assert tr.get_speaker_name("SPEAKER_00", item_map=item_map) == "Custom"
        assert tr.get_speaker_name("SPEAKER_01", item_map=item_map) == "Bob"

    def test_unknown_speaker_in_both_maps(self):
        """양쪽 매핑 모두에 없는 키는 키 자체 반환"""
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {"SPEAKER_00": "Alice"}
        item_map = {"SPEAKER_01": "Bob"}
        assert tr.get_speaker_name("SPEAKER_99", item_map=item_map) == "SPEAKER_99"

    def test_empty_string_speaker_id(self):
        tr = Transcriber(save_path="/tmp")
        tr.global_speaker_map = {}
        assert tr.get_speaker_name("") == ""


# ---------------------------------------------------------------------------
# get_model_status
# ---------------------------------------------------------------------------
class TestGetModelStatus:
    """get_model_status: Whisper 모델 로드 상태 문자열 반환"""

    def test_model_not_loaded(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = None
        tr.whisper_name = None
        result = tr.get_model_status()
        assert result == "Whisper 모델: 로드되지 않음"

    def test_model_loaded(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()  # truthy 객체
        tr.whisper_name = "base"
        result = tr.get_model_status()
        assert result == "Whisper 모델: base (로드됨)"

    def test_model_loaded_large_v3(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()
        tr.whisper_name = "large-v3"
        result = tr.get_model_status()
        assert result == "Whisper 모델: large-v3 (로드됨)"

    def test_model_loaded_tiny(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()
        tr.whisper_name = "tiny"
        result = tr.get_model_status()
        assert "tiny" in result
        assert "로드됨" in result


# ---------------------------------------------------------------------------
# cancel() sets _cancel flag
# ---------------------------------------------------------------------------
class TestTranscriberCancel:
    """cancel(): _cancel 플래그를 True로 설정"""

    def test_initial_cancel_is_false(self):
        tr = Transcriber(save_path="/tmp")
        assert tr._cancel is False

    def test_cancel_sets_flag_true(self):
        tr = Transcriber(save_path="/tmp")
        tr.cancel()
        assert tr._cancel is True

    def test_cancel_idempotent(self):
        """cancel()을 여러 번 호출해도 문제없음"""
        tr = Transcriber(save_path="/tmp")
        tr.cancel()
        tr.cancel()
        assert tr._cancel is True

    def test_cancel_flag_after_new_instance(self):
        """새 인스턴스의 _cancel은 항상 False"""
        tr1 = Transcriber(save_path="/tmp")
        tr1.cancel()
        tr2 = Transcriber(save_path="/tmp")
        assert tr2._cancel is False


# ---------------------------------------------------------------------------
# unload_models clears model references
# ---------------------------------------------------------------------------
class TestUnloadModels:
    """unload_models: 모델 참조를 None으로 초기화"""

    def test_unload_clears_whisper_model(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()
        tr.whisper_name = "base"
        tr.diar_pipe = MagicMock()
        tr.unload_models()
        assert tr.whisper_model is None

    def test_unload_clears_whisper_name(self):
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()
        tr.whisper_name = "base"
        tr.unload_models()
        assert tr.whisper_name is None

    def test_unload_clears_diar_pipe(self):
        tr = Transcriber(save_path="/tmp")
        tr.diar_pipe = MagicMock()
        tr.unload_models()
        assert tr.diar_pipe is None

    def test_unload_when_already_none(self):
        """이미 None인 상태에서 unload해도 오류 없음"""
        tr = Transcriber(save_path="/tmp")
        assert tr.whisper_model is None
        assert tr.diar_pipe is None
        tr.unload_models()  # 오류 없이 실행
        assert tr.whisper_model is None
        assert tr.diar_pipe is None

    def test_unload_and_reload_status(self):
        """unload 후 get_model_status가 미로드 상태 반환"""
        tr = Transcriber(save_path="/tmp")
        tr.whisper_model = MagicMock()
        tr.whisper_name = "medium"
        assert "로드됨" in tr.get_model_status()
        tr.unload_models()
        assert "로드되지 않음" in tr.get_model_status()


# ---------------------------------------------------------------------------
# Transcriber has a threading lock
# ---------------------------------------------------------------------------
class TestTranscriberLock:
    """Transcriber 인스턴스에 threading.Lock이 있는지 검증"""

    def test_has_lock(self):
        import threading
        tr = Transcriber(save_path="/tmp")
        assert isinstance(tr._lock, type(threading.Lock()))


# ---------------------------------------------------------------------------
# Initial model state
# ---------------------------------------------------------------------------
class TestTranscriberInitialState:
    """Transcriber 인스턴스 생성 직후의 모델 상태 검증"""

    def test_whisper_model_initially_none(self):
        tr = Transcriber(save_path="/tmp")
        assert tr.whisper_model is None

    def test_whisper_name_initially_none(self):
        tr = Transcriber(save_path="/tmp")
        assert tr.whisper_name is None

    def test_diar_pipe_initially_none(self):
        tr = Transcriber(save_path="/tmp")
        assert tr.diar_pipe is None


class TestTranscriberSceneCallback:
    """자막 생성 완료 후 장면 이미지 추출 콜백"""

    def test_transcribe_queue_calls_scene_callback_for_marked_completed_items(self):
        tr = Transcriber(save_path="/tmp")
        item = TRItem(filepath="/tmp/video.mp4", auto_scene_extract=True)
        seen = []

        tr._load_whisper_model = MagicMock(return_value=True)
        tr.transcribe_item = MagicMock(return_value=True)

        tr.transcribe_queue(
            [item],
            model_name="large-v3-turbo",
            lang="auto",
            formats=["SRT"],
            inc_timestamp=True,
            do_diarization=False,
            do_translation=False,
            trans_target="en",
            scene_extract_callback=lambda items: seen.extend(items),
        )

        assert item.status == Status.COMPLETED
        assert seen == [item]

    def test_transcribe_queue_does_not_call_scene_callback_for_unmarked_items(self):
        tr = Transcriber(save_path="/tmp")
        item = TRItem(filepath="/tmp/video.mp4")
        seen = []

        tr._load_whisper_model = MagicMock(return_value=True)
        tr.transcribe_item = MagicMock(return_value=True)

        tr.transcribe_queue(
            [item],
            model_name="large-v3-turbo",
            lang="auto",
            formats=["SRT"],
            inc_timestamp=True,
            do_diarization=False,
            do_translation=False,
            trans_target="en",
            scene_extract_callback=lambda items: seen.extend(items),
        )

        assert item.status == Status.COMPLETED
        assert seen == []
