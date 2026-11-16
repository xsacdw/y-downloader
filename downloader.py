#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
다운로드 워커 모듈 v5.0
- 플레이리스트/채널 다운로드 지원
- 구간 다운로드 지원
- 유튜브 검색 기능
"""

import os
import threading
from math import isfinite
from typing import Callable, Optional, List

from config import Config, Status, DLItem, SearchResult
from utils import is_login_err, fmt_eta, parse_time_str, is_playlist_url
from dependencies import deps
from threads_downloader import ThreadsDownloader, ThreadsDownloadError
from logging_config import get_logger

logger = get_logger(__name__)


class Downloader:
    """다운로드 관리자"""

    def __init__(self,
                 save_path: str,
                 cookie_path: str = "",
                 youtube_api_key: str = "",
                 on_log: Optional[Callable] = None,
                 on_progress: Optional[Callable] = None,
                 on_status: Optional[Callable] = None,
                 on_complete: Optional[Callable] = None,
                 on_item_progress: Optional[Callable] = None,
                 on_queue_update: Optional[Callable] = None):

        self.save_path = save_path
        self.cookie_path = cookie_path
        self.youtube_api_key = youtube_api_key
        self._on_log = on_log or (lambda x: None)
        self._on_progress = on_progress or (lambda x: None)
        self._on_status = on_status or (lambda x: None)
        self._on_complete = on_complete or (lambda ok, fail: None)
        self._on_item_progress = on_item_progress or (lambda item, progress: None)
        self._on_queue_update = on_queue_update or (lambda: None)

        self._cancel = False
        self._lock = threading.Lock()
        logger.debug("Downloader initialized: save_path={}", save_path)
    
    def cancel(self):
        """다운로드 취소"""
        self._cancel = True

    @staticmethod
    def is_threads_url(url: str) -> bool:
        """Threads URL 여부"""
        return ThreadsDownloader.is_threads_url(url)

    def _download_threads_item(self, item: DLItem) -> bool:
        """Threads 게시글 다운로드 (yt-dlp 미지원 우회)"""
        if not ThreadsDownloader.is_threads_post_url(item.url):
            item.error = (
                "Threads는 개별 게시글 URL만 지원합니다. "
                "검색/프로필 URL이 아니라 /@사용자/post/게시글ID 형식의 게시글 URL을 넣어주세요."
            )
            item.status = Status.FAILED
            # 재시도해도 성공할 수 없는 입력 오류이므로 download_queue 재시도 방지
            item.retry = Config.MAX_RETRY
            self._on_log(f"  ✗ {item.error}")
            logger.warning("Unsupported Threads URL type: {}", item.url)
            return False

        try:
            threads = ThreadsDownloader(
                self.save_path,
                on_log=self._on_log,
                on_progress=lambda value: self._on_item_progress(item, value),
            )
            item.output = threads.download(item.url, title=item.title)
            item.status = Status.COMPLETED
            item.progress = 100
            self._on_item_progress(item, 100)
            logger.info("Threads download completed: {} -> {}", item.url, item.output)
            return True
        except ThreadsDownloadError as e:
            item.error = str(e)[:300]
            logger.error("Threads download failed for {}: {}", item.url, item.error)
            return False
    
    def extract_playlist_items(self, url: str) -> List[dict]:
        """플레이리스트/채널에서 개별 영상 URL 추출"""
        if not deps.has_ytdlp:
            logger.warning("yt-dlp not available for playlist extraction")
            return []

        import yt_dlp

        logger.info("Extracting playlist items from: {}", url)
        items = []

        opts = {
            'extract_flat': True,
            'quiet': True,
            'no_warnings': True,
        }

        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts['cookiefile'] = self.cookie_path

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)

                if 'entries' in info:
                    for idx, entry in enumerate(info['entries']):
                        if entry:
                            items.append({
                                'url': entry.get('url') or f"https://www.youtube.com/watch?v={entry.get('id')}",
                                'title': entry.get('title', f'Video {idx + 1}'),
                                'index': idx + 1
                            })
                else:
                    # 단일 영상
                    items.append({
                        'url': url,
                        'title': info.get('title', 'Video'),
                        'index': 1
                    })
            logger.info("Extracted {} items from playlist", len(items))
        except Exception as e:
            logger.error("Playlist extraction failed for {}: {}", url, str(e)[:200])
            self._on_log(f"플레이리스트 추출 실패: {str(e)[:100]}")

        return items
    
    def search_youtube(self, query: str, max_results: int = 20) -> List[SearchResult]:
        """유튜브 검색 - YouTube API 사용 가능 시 API 사용, 아니면 yt-dlp 사용"""
        logger.info("YouTube search: query='{}', max_results={}", query, max_results)
        # YouTube API 키가 있으면 API 사용
        if self.youtube_api_key:
            logger.debug("Using YouTube Data API for search")
            return self._search_with_api(query, max_results)

        # API 키가 없으면 yt-dlp 사용
        logger.debug("Using yt-dlp for search (no API key)")
        return self._search_with_ytdlp(query, max_results)
    
    def _search_with_api(self, query: str, max_results: int = 20) -> List[SearchResult]:
        """유튜브 API로 검색 (날짜 정보 포함)"""
        from datetime import datetime
        import urllib.request
        import urllib.parse
        import json
        
        results = []
        
        try:
            # YouTube Data API v3 검색 요청
            base_url = 'https://www.googleapis.com/youtube/v3/search'
            params = {
                'part': 'snippet',
                'q': query,
                'type': 'video',
                'maxResults': min(max_results, 50),  # API 최대 50개
                'key': self.youtube_api_key
            }
            url = f"{base_url}?{urllib.parse.urlencode(params)}"
            
            with urllib.request.urlopen(url, timeout=10) as response:
                data = json.loads(response.read().decode())
            
            if 'items' not in data:
                self._on_log("API 검색 결과 없음")
                return []
            
            # 비디오 ID 목록 추출
            video_ids = [item['id']['videoId'] for item in data['items']]
            
            # 비디오 상세 정보 가져오기 (재생시간, 조회수 등)
            videos_url = 'https://www.googleapis.com/youtube/v3/videos'
            videos_params = {
                'part': 'snippet,contentDetails,statistics',
                'id': ','.join(video_ids),
                'key': self.youtube_api_key
            }
            videos_full_url = f"{videos_url}?{urllib.parse.urlencode(videos_params)}"
            
            with urllib.request.urlopen(videos_full_url, timeout=10) as response:
                videos_data = json.loads(response.read().decode())
            
            for item in videos_data.get('items', []):
                snippet = item['snippet']
                content = item['contentDetails']
                stats = item.get('statistics', {})
                
                # 재생시간 파싱 (ISO 8601 duration: PT1H2M3S)
                duration_iso = content.get('duration', 'PT0S')
                duration_str = self._parse_iso_duration(duration_iso)
                
                # 조회수 포맷팅
                view_count = int(stats.get('viewCount', 0))
                if view_count >= 1000000:
                    view_str = f"{view_count / 1000000:.1f}M"
                elif view_count >= 1000:
                    view_str = f"{view_count / 1000:.1f}K"
                else:
                    view_str = str(view_count) if view_count else ""
                
                # 업로드 날짜 파싱
                published_at = snippet.get('publishedAt', '')
                upload_date_str = ""
                upload_timestamp = 0
                if published_at:
                    try:
                        # ISO 8601: 2024-01-15T12:00:00Z
                        dt = datetime.fromisoformat(published_at.replace('Z', '+00:00'))
                        upload_date_str = dt.strftime('%Y-%m-%d')
                        upload_timestamp = int(dt.timestamp())
                    except Exception:
                        upload_date_str = published_at[:10] if len(published_at) >= 10 else ""
                
                results.append(SearchResult(
                    url=f"https://www.youtube.com/watch?v={item['id']}",
                    title=snippet.get('title', 'Unknown'),
                    channel=snippet.get('channelTitle', 'Unknown'),
                    duration=duration_str,
                    thumbnail=snippet.get('thumbnails', {}).get('high', {}).get('url', ''),
                    view_count=view_str,
                    upload_date=upload_date_str,
                    upload_timestamp=upload_timestamp
                ))
            
            logger.info("YouTube API search completed: {} results", len(results))
            self._on_log(f"YouTube API로 {len(results)}개 검색 완료")

        except Exception as e:
            logger.error("YouTube API search failed: {}", str(e)[:200])
            self._on_log(f"API 검색 실패: {str(e)[:100]}")
            # API 실패 시 yt-dlp로 펴백
            return self._search_with_ytdlp(query, max_results)

        return results
    
    def _parse_iso_duration(self, duration: str) -> str:
        """ISO 8601 duration (PT1H2M3S) 파싱"""
        import re
        match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration)
        if not match:
            return "?"
        
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        seconds = int(match.group(3) or 0)
        
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        else:
            return f"{minutes}:{seconds:02d}"
    
    def _search_with_ytdlp(self, query: str, max_results: int = 20) -> List[SearchResult]:
        """yt-dlp로 검색 (날짜 정보 없음)"""
        if not deps.has_ytdlp:
            logger.warning("yt-dlp not available for search")
            return []
        
        import yt_dlp
        from datetime import datetime
        
        results = []
        
        opts = {
            'extract_flat': 'in_playlist',
            'quiet': True,
            'no_warnings': True,
            'default_search': 'ytsearch',
        }
        
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                search_url = f"ytsearch{max_results}:{query}"
                info = ydl.extract_info(search_url, download=False)
                
                if 'entries' in info:
                    for entry in info['entries']:
                        if entry:
                            # 재생시간 포맷팅
                            duration = entry.get('duration', 0)
                            if duration:
                                mins, secs = divmod(int(duration), 60)
                                hours, mins = divmod(mins, 60)
                                if hours:
                                    duration_str = f"{hours}:{mins:02d}:{secs:02d}"
                                else:
                                    duration_str = f"{mins}:{secs:02d}"
                            else:
                                duration_str = "?"
                            
                            # 조회수 포맷팅
                            view_count = entry.get('view_count', 0)
                            if view_count:
                                if view_count >= 1000000:
                                    view_str = f"{view_count / 1000000:.1f}M"
                                elif view_count >= 1000:
                                    view_str = f"{view_count / 1000:.1f}K"
                                else:
                                    view_str = str(view_count)
                            else:
                                view_str = ""
                            
                            # 업로드 날짜 포맷팅
                            # extract_flat 모드에서는 upload_date가 없으므로 다양한 필드 시도
                            upload_date = entry.get('upload_date', '')
                            upload_timestamp = entry.get('release_timestamp') or entry.get('timestamp') or 0
                            
                            if upload_date:
                                try:
                                    # YYYYMMDD 형식을 YYYY-MM-DD로 변환
                                    dt = datetime.strptime(upload_date, '%Y%m%d')
                                    upload_date_str = dt.strftime('%Y-%m-%d')
                                    upload_timestamp = int(dt.timestamp())
                                except Exception:
                                    upload_date_str = upload_date
                            elif upload_timestamp:
                                # timestamp로부터 날짜 변환
                                try:
                                    dt = datetime.fromtimestamp(upload_timestamp)
                                    upload_date_str = dt.strftime('%Y-%m-%d')
                                except Exception:
                                    upload_date_str = ""
                            else:
                                upload_date_str = ""
                            
                            results.append(SearchResult(
                                url=entry.get('url') or f"https://www.youtube.com/watch?v={entry.get('id')}",
                                title=entry.get('title', 'Unknown'),
                                channel=entry.get('channel', entry.get('uploader', 'Unknown')),
                                duration=duration_str,
                                thumbnail=entry.get('thumbnail', ''),
                                view_count=view_str,
                                upload_date=upload_date_str,
                                upload_timestamp=upload_timestamp
                            ))
        except Exception as e:
            logger.error("yt-dlp search failed: {}", str(e)[:200])
            self._on_log(f"검색 실패: {str(e)[:100]}")

        return results
    
    def download_item(self, item: DLItem, quality: str, skip_existing: bool) -> bool:
        """단일 항목 다운로드"""
        if self.is_threads_url(item.url):
            logger.info("Threads URL detected, using browser extractor: {}", item.url)
            return self._download_threads_item(item)

        if not deps.has_ytdlp:
            logger.error("yt-dlp not installed, cannot download")
            item.error = "yt-dlp 미설치"
            item.status = Status.FAILED
            return False

        import yt_dlp

        logger.info("Download started: url={}, quality={}", item.url, quality)
        is_mp3 = quality == 'MP3'

        # 파일명 결정: item.title이 있으면 그대로 사용 (강의 사이트 등)
        if item.title and not item.title.startswith('http'):
            from utils import sanitize_filename
            safe_title = sanitize_filename(item.title)
            outtmpl = os.path.join(self.save_path, f'{safe_title}.%(ext)s')
        else:
            outtmpl = os.path.join(self.save_path, '%(title)s.%(ext)s')

        # yt-dlp 옵션 설정
        opts = {
            'outtmpl': outtmpl,
            'format': Config.QUALITY_FORMATS.get(quality, 'best'),
            'progress_hooks': [lambda d: self._progress_hook(d, item)],
            'quiet': True,
            'no_warnings': True,
            'restrictfilenames': False,
            'windowsfilenames': False,
        }

        # .app 번들에서 ffmpeg PATH 누락 대응
        if deps.ffmpeg_path:
            opts['ffmpeg_location'] = os.path.dirname(deps.ffmpeg_path)

        # MP3 변환 설정
        if is_mp3:
            opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }]
        else:
            opts['merge_output_format'] = 'mp4'
        
        # 쿠키 설정
        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts['cookiefile'] = self.cookie_path
        
        has_range = bool(item.start_time or item.end_time)
        if has_range:
            start_sec = parse_time_str(item.start_time) if item.start_time else 0
            end_sec = parse_time_str(item.end_time) if item.end_time else None
            if (start_sec is None or not isfinite(start_sec) or start_sec < 0
                    or (item.end_time and (end_sec is None or not isfinite(end_sec) or end_sec <= start_sec))):
                item.error = "구간 시간을 확인하세요. 시작은 0 이상, 종료는 시작보다 뒤여야 합니다."
                return False

            def make_range(info_dict, _ydl):
                duration = info_dict.get('duration')
                if duration and start_sec >= duration:
                    raise ValueError("구간 시작 시간이 영상 길이를 벗어났습니다.")
                return [{
                    'start_time': start_sec,
                    'end_time': end_sec if end_sec is not None else float('inf'),
                }]

            opts['download_ranges'] = make_range
            opts['force_keyframes_at_cuts'] = True
            start_label = str(start_sec).removesuffix('.0')
            end_label = str(end_sec).removesuffix('.0') if end_sec is not None else 'end'
            base, ext = os.path.splitext(outtmpl)
            opts['outtmpl'] = f'{base} [%(id)s {start_label}-{end_label}s]{ext}'
        elif skip_existing:
            # yt-dlp's archive keys by video ID, so only whole videos share it.
            archive_name = f'.downloaded_{quality}.txt'
            opts['download_archive'] = os.path.join(self.save_path, archive_name)
        
        try:
            # 다운로드 실제 발생 여부 추적
            download_occurred = False
            original_hooks = opts.get('progress_hooks', [])

            def track_download(d):
                nonlocal download_occurred
                if d['status'] in ('downloading', 'finished'):
                    download_occurred = True
                for hook in original_hooks:
                    hook(d)

            opts['progress_hooks'] = [track_download]

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(item.url, download=True)

                if info:
                    # 기존 title이 없거나 URL인 경우만 yt-dlp 제목으로 갱신
                    if not item.title or item.title.startswith('http'):
                        item.title = info.get('title', item.title)[:50]

                    # 정확한 출력 파일 경로 계산
                    downloads = info.get('requested_downloads') if has_range else None
                    clip_path = downloads[0].get('filepath') if downloads else None
                    base_path = ydl.prepare_filename(info)
                    if clip_path:
                        item.output = clip_path
                    elif is_mp3:
                        item.output = os.path.splitext(base_path)[0] + '.mp3'
                    else:
                        item.output = os.path.splitext(base_path)[0] + '.mp4'

            # 중복 건너뛰기로 스킵된 경우
            if not download_occurred and skip_existing and not has_range:
                if item.output and os.path.exists(item.output):
                    logger.info("Skipped (already downloaded, file exists): {}", item.url)
                    self._on_log(f"  ⏭ 이미 다운로드됨 (기존 파일 사용)")
                else:
                    logger.info("Skipped (already in archive): {}", item.url)
                    self._on_log(f"  ⏭ 이미 다운로드됨 (아카이브 기록)")
                    item.output = ""

            item.status = Status.COMPLETED
            item.progress = 100
            self._on_item_progress(item, 100)
            logger.info("Download completed: {} -> {}", item.url, item.output)
            return True

        except Exception as e:
            err = str(e)
            if is_login_err(err):
                item.error = "로그인 필요 (쿠키 설정 필요)"
                logger.warning("Login required for {}", item.url)
            else:
                item.error = err[:300]
                logger.error("Download failed for {}: {}", item.url, err[:200])
            return False
    
    def download_queue(self, queue: list, quality: str, skip_existing: bool,
                       auto_subtitle_callback: Optional[Callable] = None,
                       auto_scene_callback: Optional[Callable] = None):
        """대기열 전체 다운로드"""
        self._cancel = False

        with self._lock:
            pending = [i for i in queue if i.status == Status.PENDING]

        total = len(pending)
        logger.info("Download queue started: {} items, quality={}", total, quality)
        ok_count = 0
        fail_count = 0
        completed_items = []  # 자동 자막 생성용
        scene_items = []      # 자동 장면 이미지 추출용
        
        for idx, item in enumerate(pending, 1):
            if self._cancel:
                item.status = Status.CANCELLED
                continue
            
            item.status = Status.DOWNLOADING
            item.progress = 0
            self._on_queue_update()
            self._on_status(f"[{idx}/{total}] {item.title[:30]}")
            self._on_log(f"[{idx}/{total}] {item.url}")
            
            if item.start_time or item.end_time:
                time_info = f" (구간: {item.start_time or '처음'} ~ {item.end_time or '끝'})"
                self._on_log(f"  {time_info}")
            
            success = self.download_item(item, quality, skip_existing)
            
            if success:
                self._on_log(f"  ✓ 완료: {item.output}")
                ok_count += 1
                
                # 자동 자막 생성 대상 수집
                if item.auto_subtitle and item.output:
                    completed_items.append(item)
                if item.auto_scene_extract and item.output:
                    scene_items.append(item)
            else:
                # 재시도 로직
                if item.retry < Config.MAX_RETRY and not is_login_err(item.error):
                    item.retry += 1
                    item.status = Status.PENDING
                    self._on_log(f"  재시도 예정 {item.retry}/{Config.MAX_RETRY}")
                else:
                    item.status = Status.FAILED
                    self._on_log(f"  ✗ {item.error[:80]}")
                    fail_count += 1
            
            self._on_queue_update()
            self._on_progress((idx / total) * 100)
        
        # 재시도 대상 처리 (MAX_RETRY까지 반복)
        while not self._cancel:
            retry_items = [i for i in queue if i.status == Status.PENDING and i.retry > 0]
            if not retry_items:
                break

            for item in retry_items:
                if self._cancel:
                    break

                self._on_log(f"  재시도 중 ({item.retry}/{Config.MAX_RETRY}): {item.title[:30]}")
                item.status = Status.DOWNLOADING
                self._on_queue_update()

                success = self.download_item(item, quality, skip_existing)

                if success:
                    ok_count += 1
                    if item.auto_subtitle and item.output:
                        completed_items.append(item)
                    if item.auto_scene_extract and item.output:
                        scene_items.append(item)
                else:
                    if item.retry < Config.MAX_RETRY and not is_login_err(item.error):
                        item.retry += 1
                        item.status = Status.PENDING
                        self._on_log(f"  재시도 예정 {item.retry}/{Config.MAX_RETRY}")
                    else:
                        item.status = Status.FAILED
                        self._on_log(f"  ✗ 최종 실패: {item.error[:80]}")
                        fail_count += 1

                self._on_queue_update()
        
        # 자동 자막 생성 콜백 호출
        if auto_subtitle_callback and completed_items:
            logger.info("Auto-subtitle queue: adding {} completed items", len(completed_items))
            self._on_log(f"자동 자막 생성 대기열에 {len(completed_items)}개 추가")
            auto_subtitle_callback(completed_items)

        if auto_scene_callback and scene_items:
            logger.info("Auto-scene extraction: adding {} completed items", len(scene_items))
            self._on_log(f"자동 장면 이미지 추출 대상 {len(scene_items)}개")
            auto_scene_callback(scene_items)

        logger.info("Download queue finished: success={}, failed={}", ok_count, fail_count)
        self._on_complete(ok_count, fail_count)
    
    def _progress_hook(self, d: dict, item: DLItem):
        """다운로드 진행률 훅"""
        if d['status'] == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
            downloaded = d.get('downloaded_bytes', 0)
            
            if total > 0:
                item.progress = (downloaded / total) * 100
                self._on_item_progress(item, item.progress)
            
            item.speed = d.get('_speed_str', '')
            eta = d.get('eta', -1)
            
            eta_str = fmt_eta(eta) if eta and eta >= 0 else '--:--'
            self._on_status(f"속도: {item.speed} | 남은시간: {eta_str}")
        
        elif d['status'] == 'finished':
            item.progress = 100
            self._on_item_progress(item, 100)
