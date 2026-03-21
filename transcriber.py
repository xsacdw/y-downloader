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

    def _transcribe_mlx_whisper(self, audio_path: str, item: TRItem, lang: str,
                                 file_start_time: float) -> tuple:
        """mlx-whisper batch transcription (Apple Silicon optimized)"""
        import mlx_whisper

        logger.info("Starting mlx-whisper transcription: {} (lang={})", audio_path, lang)
        self._on_log("  음성 인식 시작 (MLX)...")
        lang_param = None if lang == "auto" else lang

        result = mlx_whisper.transcribe(
            audio_path,
            path_or_hf_repo=self.whisper_name,
            language=lang_param,
        )

        det_lang = result.get('language', lang or '?')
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

        logger.info("mlx-whisper transcription done: {} segments, detected_lang={}", len(segs), det_lang)
        return segs, det_lang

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

        # MLX backend does not support resume (batch mode)
        if is_resume and self._active_backend == "mlx":
            logger.warning("MLX backend does not support resume, restarting from beginning")
            self._on_log("  MLX 백엔드는 이어서 변환을 지원하지 않습니다. 처음부터 시작합니다.")
            item.partial_segments = []
            item.resume_from = 0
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
                if segs:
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
                         cloud_upload_callback: Optional[Callable] = None):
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

        self._on_complete(ok_count, fail_count, total_time)
