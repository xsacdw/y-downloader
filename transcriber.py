#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
자막 변환 워커 모듈 v5.0
- 화자 이름 편집 기능
- 구간 변환 지원
"""

import os
import json
import time
import threading
import tempfile
from typing import Callable, Optional, List, Dict, Any

from config import Config, Status, TRItem
from utils import (fmt_time, fmt_duration, unique_path, get_file_duration,
                   parse_time_str, extract_audio_segment, json_load, json_save)
from dependencies import deps
from logging_config import get_logger

logger = get_logger(__name__)


class Transcriber:
    """자막 변환 관리자"""

    def __init__(self,
                 save_path: str,
                 hf_token: str = "",
                 on_log: Optional[Callable] = None,
                 on_progress: Optional[Callable] = None,
                 on_status: Optional[Callable] = None,
                 on_detail: Optional[Callable] = None,
                 on_preview: Optional[Callable] = None,
                 on_segments: Optional[Callable] = None,
                 on_complete: Optional[Callable] = None,
                 on_queue_update: Optional[Callable] = None,
                 on_item_progress: Optional[Callable] = None,
                 on_speakers_detected: Optional[Callable] = None):

        self.save_path = save_path
        self.hf_token = hf_token

        self._on_log = on_log or (lambda x: None)
        self._on_progress = on_progress or (lambda x: None)
        self._on_status = on_status or (lambda x: None)
        self._on_detail = on_detail or (lambda x: None)
        self._on_preview = on_preview or (lambda x: None)
        self._on_segments = on_segments or (lambda d, t: None)
        self._on_complete = on_complete or (lambda ok, fail, time: None)
        self._on_queue_update = on_queue_update or (lambda: None)
        self._on_item_progress = on_item_progress or (lambda item, progress: None)
        self._on_speakers_detected = on_speakers_detected or (lambda item, speakers: None)

        self._cancel = False
        self._lock = threading.Lock()

        # 모델 캐시
        self.whisper_model = None
        self.whisper_name = None
        self.diar_pipe = None
        self._active_backend = None  # "mlx", "faster", or "openai"

        # 전역 화자 이름 매핑 로드
        self.global_speaker_map = json_load(Config.SPEAKER_MAP_FILE, {})
        logger.debug("Transcriber initialized: save_path={}", save_path)
    
    def cancel(self):
        """변환 취소"""
        self._cancel = True
    
    def unload_models(self):
        """모델 언로드"""
        self.whisper_model = None
        self.whisper_name = None
        self.diar_pipe = None
        self._active_backend = None

        import gc
        gc.collect()
    
    def get_model_status(self) -> str:
        """모델 로드 상태 반환"""
        if self.whisper_model:
            backend = f" [{self._active_backend}]" if self._active_backend else ""
            return f"Whisper 모델: {self.whisper_name}{backend} (로드됨)"
        return "Whisper 모델: 로드되지 않음"
    
    def save_speaker_map(self, speaker_map: Dict[str, str]):
        """전역 화자 이름 매핑 저장"""
        self.global_speaker_map.update(speaker_map)
        json_save(Config.SPEAKER_MAP_FILE, self.global_speaker_map)
    
    def get_speaker_name(self, speaker_id: str, item_map: Dict[str, str] = None) -> str:
        """화자 ID에 대한 이름 반환 (항목별 매핑 우선)"""
        if item_map and speaker_id in item_map:
            return item_map[speaker_id]
        if speaker_id in self.global_speaker_map:
            return self.global_speaker_map[speaker_id]
        return speaker_id
    
    def download_audio_from_url(self, url: str, save_dir: str,
                                cookie_path: str = "") -> Optional[str]:
        """YouTube URL에서 오디오만 다운로드 (자막 생성용)"""
        if not deps.has_ytdlp:
            logger.error("yt-dlp not installed, cannot download audio")
            self._on_log("yt-dlp가 설치되지 않았습니다")
            return None

        import yt_dlp

        logger.info("Downloading audio from URL: {}", url)
        self._on_log(f"오디오 다운로드 중: {url[:60]}")
        self._on_status("오디오 다운로드 중...")

        opts = {
            'format': 'bestaudio/best',
            'outtmpl': os.path.join(save_dir, '%(title)s.%(ext)s'),
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'm4a',
            }],
            'quiet': True,
            'no_warnings': True,
        }

        # .app 번들에서 ffmpeg PATH 누락 대응
        if deps.ffmpeg_path:
            import os.path as osp
            opts['ffmpeg_location'] = osp.dirname(deps.ffmpeg_path)

        if cookie_path and os.path.isfile(cookie_path):
            opts['cookiefile'] = cookie_path

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not info:
                    return None

                title = info.get('title', 'audio')
                base_path = ydl.prepare_filename(info)
                audio_path = os.path.splitext(base_path)[0] + '.m4a'

                if os.path.exists(audio_path):
                    logger.info("Audio downloaded: {}", audio_path)
                    self._on_log(f"오디오 다운로드 완료: {title}")
                    return audio_path

                # fallback: check for other audio extensions
                for ext in ['.webm', '.opus', '.ogg', '.mp3']:
                    fallback = os.path.splitext(base_path)[0] + ext
                    if os.path.exists(fallback):
                        logger.info("Audio downloaded (fallback): {}", fallback)
                        self._on_log(f"오디오 다운로드 완료: {title}")
                        return fallback

                logger.error("Audio file not found after download")
                self._on_log("오디오 파일을 찾을 수 없습니다")
                return None

        except Exception as e:
            logger.error("Audio download failed: {}", str(e)[:200])
            self._on_log(f"오디오 다운로드 실패: {str(e)[:100]}")
            return None

    def _load_whisper_model(self, model_key: str) -> bool:
        """Load Whisper model from preset key"""
        from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
        preset = WHISPER_MODELS.get(model_key)
        if not preset:
            logger.info("Unknown model key '{}', using default '{}'",
                         model_key, DEFAULT_WHISPER_MODEL)
            model_key = DEFAULT_WHISPER_MODEL
            preset = WHISPER_MODELS[model_key]

        # Resolve model name + backend for this specific model
        if deps.has_mlx_whisper and preset.get("mlx_repo"):
            model_name = preset["mlx_repo"]
            self._active_backend = "mlx"
        elif deps.has_faster_whisper:
            model_name = preset["faster_name"]
            self._active_backend = "faster"
        else:
            model_name = preset["openai_name"]
            self._active_backend = "openai"

        if self.whisper_model and self.whisper_name == model_name:
            logger.debug("Whisper model '{}' already loaded", model_name)
            return True

        logger.info("Loading Whisper model: {} (backend={})", model_name, self._active_backend)
        self._on_status(f"모델 로딩 ({model_key})...")
        self._on_detail({"stage": "loading", "elapsed": 0})
        self._on_log(f"Whisper 로딩: {model_key} [{self._active_backend}]")

        load_start = time.time()

        try:
            if self._active_backend == "mlx":
                # mlx-whisper: transcribe() auto-loads, store repo path
                self.whisper_model = model_name
            elif self._active_backend == "faster":
                device = "cuda" if deps.has_cuda else "cpu"
                compute = "float16" if deps.has_cuda else "int8"
                logger.debug("faster-whisper: device={}, compute_type={}", device, compute)
                self.whisper_model = deps.whisper_model_class(
                    model_name, device=device, compute_type=compute
                )
                self._on_log(f"  디바이스: {device}, 연산: {compute}")
            else:
                import whisper
                self.whisper_model = whisper.load_model(model_name)

            self.whisper_name = model_name
            load_time = time.time() - load_start
            logger.info("Whisper model loaded in {:.1f} seconds", load_time)
            self._on_log(f"모델 로딩 완료 ({load_time:.1f}초)")
            return True

        except Exception as e:
            logger.error("Failed to load Whisper model '{}': {}", model_name, e)
            self._on_log(f"모델 로딩 실패: {e}")
            return False
    
    def _load_diarization(self) -> bool:
        """화자 분리 파이프라인 로드"""
        if self.diar_pipe:
            return True

        if not deps.has_diarization:
            logger.warning("Diarization not available (pyannote.audio not installed)")
            return False

        logger.info("Loading diarization pipeline")
        self._on_log("화자 분리 파이프라인 로딩...")

        try:
            token = self.hf_token if self.hf_token else True
            self.diar_pipe = deps.diarization_pipeline_class.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                use_auth_token=token
            )
            logger.info("Diarization pipeline loaded successfully")
            self._on_log("화자 분리 로딩 완료")
            return True
        except Exception as e:
            logger.error("Failed to load diarization pipeline: {}", e)
            self._on_log(f"화자 분리 로딩 실패: {e}")
            return False
    
    def _prepare_audio_file(self, item: TRItem) -> str:
        """오디오 파일 준비 (구간 추출 포함)"""
        # 구간 지정이 없으면 원본 파일 사용
        if not item.start_time and not item.end_time:
            return item.filepath

        # 임시 파일로 구간 추출
        logger.info("Extracting audio segment: {} ~ {} from {}",
                     item.start_time or 'start', item.end_time or 'end', item.filepath)
        self._on_log(f"  구간 추출: {item.start_time or '처음'} ~ {item.end_time or '끝'}")

        base_name = os.path.splitext(os.path.basename(item.filepath))[0]
        ext = os.path.splitext(item.filepath)[1]
        temp_path = os.path.join(tempfile.gettempdir(), f"{base_name}_segment{ext}")

        if extract_audio_segment(item.filepath, temp_path, item.start_time, item.end_time):
            logger.debug("Audio segment extracted to: {}", temp_path)
            return temp_path
        else:
            logger.warning("Audio segment extraction failed, using full file: {}", item.filepath)
            self._on_log("  구간 추출 실패, 전체 파일 사용")
            return item.filepath
    
    def _transcribe_faster_whisper(self, audio_path: str, item: TRItem, lang: str,
                                    file_start_time: float,
                                    resume_offset: float = 0) -> tuple:
        """faster-whisper로 변환"""
        logger.info("Starting faster-whisper transcription: {} (lang={}, resume_offset={:.1f}s)",
                     audio_path, lang, resume_offset)
        if resume_offset > 0:
            self._on_log(f"  🎤 음성 인식 이어서 시작 ({fmt_duration(resume_offset)}부터)...")
        else:
            self._on_log("  🎤 음성 인식 시작 (실시간)...")

        lang_param = None if lang == "auto" else lang

        seg_generator, info = self.whisper_model.transcribe(
            audio_path,
            language=lang_param,
            beam_size=5,
            vad_filter=True
        )

        det_lang = info.language
        chunk_duration = info.duration
        full_duration = item.duration if item.duration > 0 else (resume_offset + chunk_duration)
        segs = []
        prev_seg_count = len(item.partial_segments)

        for seg in seg_generator:
            if self._cancel:
                break

            segs.append({
                'start': seg.start,
                'end': seg.end,
                'text': seg.text.strip()
            })

            item.segments_done = prev_seg_count + len(segs)
            item.current_text = seg.text.strip()

            if full_duration > 0:
                progress = (resume_offset + seg.end) / full_duration * 100
                progress = min(progress, 100)
                elapsed = time.time() - file_start_time

                item.progress = progress
                self._on_item_progress(item, progress)
                self._on_detail({"stage": "transcribing", "elapsed": elapsed})
                self._on_segments(item.segments_done, f"{progress:.0f}%")
                self._on_preview(item.current_text)

                if len(segs) % 10 == 0:
                    eta = elapsed * (100 - progress) / progress if progress > 0 else 0
                    self._on_log(f"  📊 {item.segments_done}개 | {progress:.1f}% | ETA {fmt_duration(eta)}")

        item.segments_total = prev_seg_count + len(segs)
        logger.info("faster-whisper transcription done: {} segments, detected_lang={}", len(segs), det_lang)
        return segs, det_lang

    def _transcribe_openai_whisper(self, audio_path: str, item: TRItem, lang: str,
                                    file_start_time: float) -> tuple:
        """openai-whisper로 변환"""
        import whisper

        logger.info("Starting openai-whisper transcription: {} (lang={})", audio_path, lang)
        self._on_log("  🎤 음성 인식 시작 (배치)...")
        
        opts = {'fp16': False}
        if lang != "auto":
            opts['language'] = lang
        
        res = self.whisper_model.transcribe(audio_path, **opts)
        det_lang = res.get('language', '?')
        
        segs = []
        for s in res['segments']:
            segs.append({
                'start': s['start'],
                'end': s['end'],
                'text': s['text'].strip()
            })
        
        item.segments_total = len(segs)
        item.progress = 100
        self._on_item_progress(item, 100)
        self._on_segments(len(segs), len(segs))

        logger.info("openai-whisper transcription done: {} segments, detected_lang={}", len(segs), det_lang)
        return segs, det_lang

    # MLX 청크 분할 임계값 (초) — 이보다 긴 오디오는 청크 분할
    MLX_CHUNK_THRESHOLD = 600   # 10분
    MLX_CHUNK_DURATION = 600    # 10분 단위 청크
    MLX_CHUNK_OVERLAP = 5       # 5초 오버랩 (단어 잘림 방지)

    def _transcribe_mlx_whisper(self, audio_path: str, item: TRItem, lang: str,
                                 file_start_time: float) -> tuple:
        """mlx-whisper batch transcription (Apple Silicon optimized)
        
        긴 오디오(10분+)는 자동으로 청크 분할하여 처리:
        - 메모리 안정성 확보 (3시간+ 파일 지원)
        - 진행률 실시간 피드백
        - 할루시네이션 방지 (initial_prompt로 컨텍스트 전달)
        """
        import mlx_whisper
        import mlx.core as mx

        # Metal 캐시 메모리 누수 방지 (긴 오디오 처리 시 필수)
        # GitHub issue ml-explore/mlx-examples#1254
        mx.set_cache_limit(512 * 1024 * 1024)  # 512MB

        logger.info("Starting mlx-whisper transcription: {} (lang={})", audio_path, lang)
        lang_param = None if lang == "auto" else lang

        # 파일 길이 확인 → 청크 분할 여부 결정
        duration = item.duration if item.duration > 0 else get_file_duration(audio_path)

        if duration > self.MLX_CHUNK_THRESHOLD:
            return self._transcribe_mlx_chunked(
                audio_path, item, lang_param, duration, file_start_time)
        else:
            return self._transcribe_mlx_single(
                audio_path, item, lang_param, file_start_time)

    def _transcribe_mlx_single(self, audio_path: str, item: TRItem,
                                lang_param, file_start_time: float) -> tuple:
        """짧은 오디오 — 한 번에 처리"""
        import mlx_whisper

        self._on_log("  🍎 음성 인식 시작 (MLX Apple GPU)...")

        result = mlx_whisper.transcribe(
            audio_path,
            path_or_hf_repo=self.whisper_name,
            language=lang_param,
            condition_on_previous_text=False,
            hallucination_silence_threshold=2.0,  # 2초 이상 묵음에서 할루시네이션 차단
        )

        det_lang = result.get('language', lang_param or '?')
        segs = []
        for s in result.get('segments', []):
            segs.append({
                'start': s['start'],
                'end': s['end'],
                'text': s['text'].strip()
            })

        item.segments_total = len(segs)
        item.progress = 100
        self._on_item_progress(item, 100)
        self._on_segments(len(segs), len(segs))

        logger.info("mlx-whisper transcription done: {} segments, detected_lang={}",
                     len(segs), det_lang)
        return segs, det_lang

    def _transcribe_mlx_chunked(self, audio_path: str, item: TRItem,
                                 lang_param, total_duration: float,
                                 file_start_time: float) -> tuple:
        """긴 오디오(10분+) — 청크 분할 처리
        
        - 10분 단위로 ffmpeg 분할
        - 청크 간 5초 오버랩으로 단어 잘림 방지
        - 이전 청크 마지막 텍스트를 initial_prompt로 전달 (할루시네이션 방지)
        - 각 청크 완료 시 진행률 업데이트
        """
        import mlx_whisper
        import mlx.core as mx
        import subprocess

        chunk_dur = self.MLX_CHUNK_DURATION
        overlap = self.MLX_CHUNK_OVERLAP

        # 청크 수 계산
        num_chunks = int((total_duration + chunk_dur - 1) // chunk_dur)

        self._on_log(f"  🍎 음성 인식 시작 (MLX Apple GPU, 청크 분할)")
        self._on_log(f"  📐 총 길이: {fmt_duration(total_duration)} → "
                     f"{num_chunks}개 청크 ({chunk_dur//60}분 단위)")

        all_segs = []
        det_lang = lang_param or '?'
        prev_text = ""  # 이전 청크의 마지막 텍스트 (컨텍스트용)

        # Resume 지원: 이전에 취소된 세그먼트 복원
        start_chunk = 0
        if item.partial_segments and item.resume_from > 0:
            all_segs = list(item.partial_segments)
            start_chunk = int(item.resume_from // chunk_dur)
            # 컨텍스트 복원
            if all_segs:
                prev_text = " ".join(s['text'] for s in all_segs[-3:])
            self._on_log(f"  ▶ 이어서 변환: 청크 {start_chunk+1}/{num_chunks}부터 "
                         f"({len(all_segs)}개 세그먼트 보존)")
            # 복원 후 초기화 (이중 적용 방지)
            item.partial_segments = []
            item.resume_from = 0

        last_err = None
        for chunk_idx in range(num_chunks):
            if self._cancel:
                # 취소 시 이미 변환된 세그먼트 보존 (resume 용)
                if all_segs:
                    item.partial_segments = all_segs
                    item.resume_from = all_segs[-1]['end']
                    self._on_log(f"  ⏸ 청크 변환 일시중지: {len(all_segs)}개 세그먼트 보존 "
                                 f"({fmt_duration(item.resume_from)}까지)")
                break

            # Resume: 이미 처리된 청크 건너뛰기
            if chunk_idx < start_chunk:
                continue

            chunk_start = chunk_idx * chunk_dur
            # 첫 청크가 아니면 오버랩만큼 앞에서 시작
            if chunk_idx > 0:
                chunk_start -= overlap

            chunk_end = min((chunk_idx + 1) * chunk_dur, total_duration)

            # ffmpeg로 청크 추출
            chunk_path = os.path.join(
                tempfile.gettempdir(),
                f"mlx_chunk_{chunk_idx}.wav"
            )

            ffmpeg_cmd = [
                deps.ffmpeg_path or 'ffmpeg', '-y', '-i', audio_path,
                '-ss', str(chunk_start),
                '-t', str(chunk_end - chunk_start),
                '-ar', '16000', '-ac', '1',
                '-f', 'wav', chunk_path
            ]

            try:
                subprocess.run(ffmpeg_cmd, capture_output=True, timeout=60)
            except Exception as e:
                logger.error("Failed to extract chunk {}: {}", chunk_idx, e)
                self._on_log(f"  ❌ 청크 {chunk_idx+1} 추출 실패: {e}")
                continue

            if not os.path.exists(chunk_path):
                logger.error("Chunk file not created: {}", chunk_path)
                continue

            # 청크 변환
            self._on_log(f"  🎤 청크 {chunk_idx+1}/{num_chunks} "
                         f"({fmt_duration(chunk_start)} ~ {fmt_duration(chunk_end)})")

            try:
                kwargs = {
                    'language': lang_param,
                    'temperature': 0,  # 할루시네이션 방지
                    'condition_on_previous_text': False,  # 할루시네이션 연쇄 전파 방지
                    'hallucination_silence_threshold': 2.0,  # 2초 이상 묵음에서 할루시네이션 차단
                }
                # 이전 청크 텍스트를 컨텍스트로 전달 (문맥 유지)
                if prev_text:
                    kwargs['initial_prompt'] = prev_text[-200:]

                result = mlx_whisper.transcribe(
                    chunk_path,
                    path_or_hf_repo=self.whisper_name,
                    **kwargs,
                )

                chunk_lang = result.get('language', det_lang)
                if chunk_idx == 0:
                    det_lang = chunk_lang

                chunk_segs = result.get('segments', [])

                # 실제 타임스탬프 오프셋 적용 (오버랩 구간 제거)
                effective_start = chunk_start if chunk_idx == 0 else (chunk_idx * chunk_dur)

                for s in chunk_segs:
                    absolute_start = chunk_start + s['start']
                    absolute_end = chunk_start + s['end']

                    # 오버랩 구간의 세그먼트는 건너뜀 (이전 청크에 이미 포함)
                    if chunk_idx > 0 and absolute_start < effective_start:
                        continue

                    text = s['text'].strip()
                    if text:  # 빈 텍스트 건너뜀
                        all_segs.append({
                            'start': absolute_start,
                            'end': absolute_end,
                            'text': text
                        })

                        # 세그먼트별 세밀한 진행률 업데이트
                        seg_progress = min(absolute_end / total_duration * 100, 99.9)
                        item.progress = seg_progress
                        item.segments_done = len(all_segs)
                        item.current_text = text
                        self._on_item_progress(item, seg_progress)
                        self._on_preview(text)

                # 컨텍스트 업데이트
                if chunk_segs:
                    prev_text = " ".join(
                        s['text'].strip() for s in chunk_segs[-3:]
                    )

            except Exception as e:
                last_err = e
                logger.error("MLX chunk {} transcription failed: {}", chunk_idx, e)
                self._on_log(f"  ❌ 청크 {chunk_idx+1} 변환 실패: {e}")
            finally:
                # 청크 임시파일 정리
                try:
                    if os.path.exists(chunk_path):
                        os.remove(chunk_path)
                except Exception:
                    pass

                # Metal 캐시 정리 (메모리 안정화)
                mx.set_cache_limit(0)
                mx.set_cache_limit(512 * 1024 * 1024)

            # 청크 완료 로그 (진행률은 세그먼트별로 이미 업데이트됨)
            elapsed = time.time() - file_start_time
            chunk_progress = min(chunk_end / total_duration * 100, 99.9)
            eta = elapsed * (total_duration - chunk_end) / chunk_end if chunk_end > 0 else 0

            self._on_detail({"stage": "transcribing", "elapsed": elapsed})
            self._on_segments(len(all_segs), f"{chunk_progress:.0f}%")
            self._on_log(f"  📊 {len(all_segs)}개 세그먼트 | {chunk_progress:.0f}% | "
                         f"경과 {fmt_duration(elapsed)} | ETA {fmt_duration(eta)}")

        # Every chunk failed: fail the item instead of saving empty subtitle files
        if not all_segs and last_err is not None:
            raise RuntimeError(f"모든 청크 변환 실패: {last_err}")

        item.segments_total = len(all_segs)
        item.progress = 100
        self._on_item_progress(item, 100)
        self._on_segments(len(all_segs), len(all_segs))

        total_time = time.time() - file_start_time
        self._on_log(f"  ✅ MLX 청크 변환 완료: {len(all_segs)}개 세그먼트, "
                     f"{fmt_duration(total_time)}")
        logger.info("mlx-whisper chunked transcription done: {} segments in {:.1f}s, "
                     "detected_lang={}", len(all_segs), total_time, det_lang)
        return all_segs, det_lang

    def _do_diarization(self, audio_path: str, item: TRItem, start_time: float) -> Optional[List]:
        """화자 분리 수행"""
        if not self.diar_pipe:
            return None

        item.status = Status.DIARIZING
        self._on_queue_update()
        self._on_detail({"stage": "diarizing", "elapsed": time.time() - start_time})
        self._on_preview("화자 분리 분석 중...")
        logger.info("Starting diarization: {}", audio_path)
        self._on_log("  화자 분리...")

        try:
            diar = self.diar_pipe(audio_path)
            spks = [
                {'start': t.start, 'end': t.end, 'speaker': s}
                for t, _, s in diar.itertracks(yield_label=True)
            ]

            # 감지된 화자 목록 추출
            unique_speakers = sorted(set(s['speaker'] for s in spks))
            num_speakers = len(unique_speakers)

            logger.info("Diarization complete: {} speakers detected", num_speakers)
            self._on_log(f"  화자 {num_speakers}명 감지: {', '.join(unique_speakers)}")
            self._on_preview(f"화자 {num_speakers}명 감지됨")

            # 화자 감지 콜백 호출 (UI에서 이름 편집 가능하도록)
            self._on_speakers_detected(item, unique_speakers)

            return spks
        except Exception as e:
            logger.error("Diarization failed: {}", str(e)[:200])
            self._on_log(f"  화자 분리 실패: {str(e)[:100]}")
            return None
    
    def _do_translation(self, segs: List, target_lang: str,
                        start_time: float) -> Optional[List]:
        """번역 수행"""
        if not deps.has_translator:
            logger.warning("Translation not available (deep-translator not installed)")
            return None

        logger.info("Starting translation: {} segments -> {}", len(segs), target_lang)
        self._on_detail({"stage": "translating", "elapsed": time.time() - start_time})
        self._on_preview(f"번역 중 → {target_lang}")
        self._on_log(f"  번역 → {target_lang}")
        
        try:
            translator = deps.translator_class(source='auto', target=target_lang)
            out = []
            total = len(segs)
            batch_size = 5
            
            for i in range(0, len(segs), batch_size):
                if self._cancel:
                    break
                
                batch = segs[i:i + batch_size]
                txts = [s['text'] for s in batch]
                progress = min(i + batch_size, total)
                self._on_preview(f"번역 중... ({progress}/{total})")
                
                try:
                    combined = '\n###\n'.join(txts)
                    result = translator.translate(combined)
                    parts = result.split('\n###\n')
                    
                    for j, s in enumerate(batch):
                        t = parts[j] if j < len(parts) else s['text']
                        out.append({
                            'start': s['start'],
                            'end': s['end'],
                            'text': t.strip()
                        })
                except Exception:
                    for s in batch:
                        try:
                            t = translator.translate(s['text'])
                            out.append({
                                'start': s['start'],
                                'end': s['end'],
                                'text': t
                            })
                        except Exception:
                            out.append(s)
            
            logger.info("Translation completed: {} segments", len(out))
            self._on_log("  번역 완료")
            return out

        except Exception as e:
            logger.error("Translation failed: {}", str(e)[:200])
            self._on_log(f"  번역 실패: {str(e)[:100]}")
            return None
    
    def _save_output(self, base: str, segs: List, fmt: str, 
                     inc_ts: bool, spks: Optional[List] = None,
                     speaker_map: Dict[str, str] = None) -> str:
        """출력 파일 저장 (화자 이름 매핑 적용)"""
        def get_speaker(t):
            if not spks:
                return ""
            for s in spks:
                if s['start'] <= t < s['end']:
                    speaker_id = s['speaker']
                    speaker_name = self.get_speaker_name(speaker_id, speaker_map)
                    return f"[{speaker_name}] "
            return ""
        
        if fmt == "SRT":
            path = unique_path(f"{base}.srt")
            with open(path, 'w', encoding='utf-8') as f:
                for i, s in enumerate(segs, 1):
                    f.write(f"{i}\n")
                    f.write(f"{fmt_time(s['start'], 'srt')} --> {fmt_time(s['end'], 'srt')}\n")
                    f.write(f"{get_speaker(s['start'])}{s['text'].strip()}\n\n")
        
        elif fmt == "VTT":
            path = unique_path(f"{base}.vtt")
            with open(path, 'w', encoding='utf-8') as f:
                f.write("WEBVTT\n\n")
                for s in segs:
                    f.write(f"{fmt_time(s['start'], 'vtt')} --> {fmt_time(s['end'], 'vtt')}\n")
                    f.write(f"{get_speaker(s['start'])}{s['text'].strip()}\n\n")
        
        elif fmt == "JSON":
            path = unique_path(f"{base}.json")
            data = {
                'segments': [
                    {
                        'start': s['start'],
                        'end': s['end'],
                        'text': s['text'].strip(),
                        'speaker': get_speaker(s['start']).strip('[] ')
                    }
                    for s in segs
                ],
                'speaker_map': speaker_map or {}
            }
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        
        else:  # TXT
            path = unique_path(f"{base}.txt")
            with open(path, 'w', encoding='utf-8') as f:
                for s in segs:
                    ts = f"[{fmt_time(s['start'], 'simple')}] " if inc_ts else ""
                    f.write(f"{ts}{get_speaker(s['start'])}{s['text'].strip()}\n")
        
        return path
    
    def transcribe_item(self, item: TRItem, model_name: str, lang: str,
                        formats: List[str], inc_timestamp: bool,
                        do_diarization: bool, do_translation: bool,
                        trans_target: str, start_time: float) -> bool:
        """단일 항목 변환"""
        logger.info("Transcribing item: {} (model={}, lang={})", item.filepath, model_name, lang)
        file_start_time = time.time()

        # Resume 여부 확인
        is_resume = bool(item.partial_segments) and item.resume_from > 0
        resume_offset = item.resume_from if is_resume else 0

        # MLX backend: 청크 모드에서는 resume 지원, 단일 모드에서는 미지원
        if is_resume and self._active_backend == "mlx":
            duration = item.duration if item.duration > 0 else get_file_duration(item.filepath)
            if duration <= self.MLX_CHUNK_THRESHOLD:
                # 짧은 파일은 청크 분할 안 하므로 resume 불가
                logger.warning("MLX single-batch mode does not support resume, restarting")
                self._on_log("  MLX 단일 모드는 이어서 변환을 지원하지 않습니다. 처음부터 시작합니다.")
                item.partial_segments = []
                item.resume_from = 0
                is_resume = False
                resume_offset = 0
            else:
                # 긴 파일은 청크 분할하므로 _transcribe_mlx_chunked 내부에서 resume 처리
                # → 외부 resume 흐름(오디오 구간 추출 등) 진입 방지
                logger.info("MLX chunked mode resume: {} segments from {:.1f}s",
                           len(item.partial_segments), item.resume_from)
                self._on_log(f"  ▶ MLX 청크 이어서 변환 ({fmt_duration(resume_offset)}부터, "
                             f"{len(item.partial_segments)}개 세그먼트 보존)")
                # MLX chunked가 내부적으로 resume 처리하므로 외부 resume 비활성화
                # (partial_segments와 resume_from은 _transcribe_mlx_chunked에서 소비)
                is_resume = False
            resume_offset = 0

        if is_resume:
            # 이어서 변환: resume_from 지점부터 오디오 추출
            self._on_log(f"  ▶ 이어서 변환 ({fmt_duration(resume_offset)}부터, "
                         f"{len(item.partial_segments)}개 세그먼트 보존)")
            base_name = os.path.splitext(os.path.basename(item.filepath))[0]
            ext = os.path.splitext(item.filepath)[1]
            resume_path = os.path.join(tempfile.gettempdir(), f"{base_name}_resume{ext}")

            if extract_audio_segment(item.filepath, resume_path, str(resume_offset), None):
                audio_path = resume_path
                temp_file = True
            else:
                self._on_log("  구간 추출 실패, 처음부터 시작")
                item.partial_segments = []
                item.resume_from = 0
                is_resume = False
                resume_offset = 0
                audio_path = self._prepare_audio_file(item)
                temp_file = audio_path != item.filepath
        else:
            # 오디오 파일 준비 (구간 추출)
            audio_path = self._prepare_audio_file(item)
            temp_file = audio_path != item.filepath

        try:
            # 파일 길이 확인 (전체 파일 기준, resume 시에도 원본 길이 유지)
            if not is_resume or item.duration <= 0:
                item.duration = get_file_duration(item.filepath)
            if item.duration > 0:
                self._on_log(f"  파일 길이: {fmt_duration(item.duration)}")

            # Whisper 변환
            self._on_detail({"stage": "transcribing", "elapsed": time.time() - start_time})

            # 3-way dispatch via _active_backend (set per-model in _load_whisper_model)
            if self._active_backend == "mlx":
                segs, det_lang = self._transcribe_mlx_whisper(
                    audio_path, item, lang, file_start_time)
            elif self._active_backend == "faster":
                segs, det_lang = self._transcribe_faster_whisper(
                    audio_path, item, lang, file_start_time, resume_offset)
            else:
                segs, det_lang = self._transcribe_openai_whisper(
                    audio_path, item, lang, file_start_time)

            if self._cancel:
                # 취소 시 진행 상태 저장 (다음 재시작 때 이어서)
                # MLX chunked는 내부에서 이미 partial_segments를 저장하므로 건너뜀
                if self._active_backend != "mlx" and segs:
                    adjusted = [{'start': s['start'] + resume_offset,
                                 'end': s['end'] + resume_offset,
                                 'text': s['text']} for s in segs]
                    item.partial_segments.extend(adjusted)
                    item.resume_from = item.partial_segments[-1]['end']
                    self._on_log(f"  ⏸ 진행 저장: {len(item.partial_segments)}개 세그먼트, "
                                 f"{fmt_duration(item.resume_from)}까지")
                return False
            
            # Resume 시 세그먼트 병합
            if is_resume:
                adjusted = [{'start': s['start'] + resume_offset,
                             'end': s['end'] + resume_offset,
                             'text': s['text']} for s in segs]
                segs = item.partial_segments + adjusted
                item.partial_segments = []
                item.resume_from = 0
                self._on_log(f"  ✓ 세그먼트 병합 완료")

            self._on_log(f"  ✓ 언어: {det_lang}, 세그먼트: {len(segs)}개")
            
            # 화자 분리
            spks = None
            if do_diarization and self.diar_pipe:
                if self._cancel:
                    return False
                spks = self._do_diarization(audio_path, item, start_time)
            
            # 번역
            trans_segs = None
            if do_translation and deps.has_translator:
                if self._cancel:
                    return False
                item.status = Status.TRANSLATING
                self._on_queue_update()
                trans_segs = self._do_translation(segs, trans_target, start_time)
            
            if self._cancel:
                return False
            
            # 저장
            self._on_detail({"stage": "saving", "elapsed": time.time() - start_time})
            self._on_preview("파일 저장 중...")
            
            base = os.path.splitext(item.filepath)[0]
            for fmt in formats:
                out = self._save_output(base, segs, fmt, inc_timestamp, spks, item.speaker_map)
                item.outputs.append(out)
                self._on_log(f"  ✓ {os.path.basename(out)}")
                
                if trans_segs:
                    tout = self._save_output(f"{base}_{trans_target}", trans_segs, fmt, inc_timestamp, spks, item.speaker_map)
                    item.outputs.append(tout)
                    self._on_log(f"  ✓ {os.path.basename(tout)}")
            
            return True
            
        finally:
            # 임시 파일 정리
            if temp_file and os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except Exception:
                    pass
    
    def transcribe_queue(self, queue: list, model_name: str, lang: str,
                         formats: List[str], inc_timestamp: bool,
                         do_diarization: bool, do_translation: bool,
                         trans_target: str,
                         cloud_upload_callback: Optional[Callable] = None,
                         scene_extract_callback: Optional[Callable] = None):
        """대기열 전체 변환"""
        self._cancel = False
        start_time = time.time()

        # 모델 로드
        if not self._load_whisper_model(model_name):
            logger.error("Whisper model load failed, aborting queue")
            self._on_status("모델 로딩 실패")
            return

        # 화자 분리 로드
        if do_diarization:
            self._load_diarization()

        with self._lock:
            pending = [i for i in queue if i.status == Status.PENDING]

        total = len(pending)
        logger.info("Transcribe queue started: {} items, model={}, lang={}", total, model_name, lang)
        ok_count = 0
        fail_count = 0
        completed_items = []
        
        for idx, item in enumerate(pending, 1):
            if self._cancel:
                item.status = Status.CANCELLED
                continue
            
            item.status = Status.TRANSCRIBING
            item.progress = 0
            self._on_queue_update()
            self._on_status(f"[{idx}/{total}] 변환: {item.filename}")
            self._on_log(f"[{idx}/{total}] {item.filename}")
            
            if item.start_time or item.end_time:
                self._on_log(f"  구간: {item.start_time or '처음'} ~ {item.end_time or '끝'}")
            
            file_start = time.time()
            
            try:
                success = self.transcribe_item(
                    item, model_name, lang, formats, inc_timestamp,
                    do_diarization, do_translation, trans_target, start_time
                )
                
                if success:
                    item.status = Status.COMPLETED
                    item.progress = 100
                    self._on_item_progress(item, 100)
                    file_time = time.time() - file_start
                    self._on_log(f"  완료 ({fmt_duration(file_time)})")
                    ok_count += 1
                    completed_items.append(item)
                else:
                    item.status = Status.CANCELLED
                    
            except Exception as e:
                import traceback
                full_error = traceback.format_exc()
                logger.error("Transcription error for {}: {}", item.filepath, full_error)
                self._on_log(f"  ✗ 오류 발생:\n{full_error}")
                item.status = Status.FAILED
                item.error = str(e)[:300]
                fail_count += 1
            
            self._on_queue_update()
            self._on_progress((idx / total) * 100)
            self._on_preview("")
        
        # 임시 오디오 파일 정리 (완료된 항목만 — 취소/실패는 재시작 가능하도록 보존)
        for item in pending:
            if item.temp_file and item.status == Status.COMPLETED and os.path.exists(item.filepath):
                try:
                    os.remove(item.filepath)
                    logger.info("Temp audio file removed: {}", item.filepath)
                except Exception as e:
                    logger.warning("Failed to remove temp file {}: {}", item.filepath, e)

        total_time = time.time() - start_time
        logger.info("Transcribe queue finished: success={}, failed={}, time={:.1f}s",
                     ok_count, fail_count, total_time)

        # 클라우드 업로드 콜백
        if cloud_upload_callback and completed_items:
            logger.info("Triggering cloud upload for {} completed items", len(completed_items))
            cloud_upload_callback(completed_items)

        scene_items = [item for item in completed_items if item.auto_scene_extract]
        if scene_extract_callback and scene_items:
            logger.info("Triggering scene extraction for {} completed items", len(scene_items))
            scene_extract_callback(scene_items)

        self._on_complete(ok_count, fail_count, total_time)
