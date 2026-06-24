#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
다운로드 워커 모듈 v5.0
- 플레이리스트/채널 다운로드 지원
- 구간 다운로드 지원
- 유튜브 검색 기능
"""

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable, Optional, List
from urllib.parse import parse_qs, urlparse, urlunparse

from config import Config, Status, DLItem, SearchResult
from utils import is_login_err, fmt_eta, parse_time_str, is_playlist_url, sanitize_filename
from dependencies import deps
from threads_downloader import ThreadsDownloader, ThreadsDownloadError
from logging_config import get_logger

logger = get_logger(__name__)


class Downloader:
    """다운로드 관리자"""

    CHANNEL_TAB_PATHS = {
        "videos": "videos",
        "shorts": "shorts",
        "streams": "streams",
        "live": "streams",
        "playlists": "playlists",
        "community": "community",
        "posts": "community",
    }

    def __init__(self,
                 save_path: str,
                 cookie_path: str = "",
                 youtube_api_key: str = "",
                 on_log: Optional[Callable] = None,
                 on_progress: Optional[Callable] = None,
                 on_status: Optional[Callable] = None,
                 on_complete: Optional[Callable] = None,
                 on_item_progress: Optional[Callable] = None,
                 on_queue_update: Optional[Callable] = None,
                 channel_cache=None,
                 channel_cache_enabled: bool = True):

        self.save_path = save_path
        self.cookie_path = cookie_path
        self.youtube_api_key = youtube_api_key
        self._on_log = on_log or (lambda x: None)
        self._on_progress = on_progress or (lambda x: None)
        self._on_status = on_status or (lambda x: None)
        self._on_complete = on_complete or (lambda ok, fail: None)
        self._on_item_progress = on_item_progress or (lambda item, progress: None)
        self._on_queue_update = on_queue_update or (lambda: None)
        self._channel_cache = channel_cache
        self._channel_cache_enabled = channel_cache_enabled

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

    def _get_channel_cache(self):
        if not self._channel_cache_enabled:
            return None
        if self._channel_cache is None:
            from channel_cache import ChannelVideoCache
            self._channel_cache = ChannelVideoCache()
        return self._channel_cache

    @staticmethod
    def is_channel_url(url: str) -> bool:
        """YouTube 채널 URL 여부"""
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if "youtube.com" not in host:
            return False
        path = parsed.path.strip("/")
        if not path:
            return False
        if path.startswith(("watch", "playlist", "shorts")):
            return False
        first = path.split("/", 1)[0]
        return first.startswith("@") or first in {"channel", "c", "user"}

    @staticmethod
    def _channel_playlists_url(url: str) -> str:
        """채널 URL을 YouTube 재생목록 탭 URL로 변환"""
        return Downloader._channel_tab_url(url, "playlists")

    @staticmethod
    def _channel_videos_url(url: str, sort_mode: str = "latest") -> str:
        """채널 URL을 YouTube 영상 탭 URL로 변환"""
        return Downloader._channel_tab_url(url, "videos")

    @staticmethod
    def _channel_tab_url(url: str, tab: str = "videos") -> str:
        """채널 URL을 지정한 YouTube 채널 탭 URL로 변환"""
        tab_path = Downloader.CHANNEL_TAB_PATHS.get(tab, tab)
        parsed = urlparse(url)
        parts = [p for p in parsed.path.split("/") if p]
        known_tabs = {
            "featured",
            *Downloader.CHANNEL_TAB_PATHS,
            *Downloader.CHANNEL_TAB_PATHS.values(),
        }
        if parts and parts[-1] in known_tabs:
            parts = parts[:-1]
        parts.append(tab_path)
        return urlunparse((parsed.scheme or "https", parsed.netloc, "/" + "/".join(parts), "", "", ""))

    @staticmethod
    def _format_duration_seconds(duration) -> tuple[str, int]:
        """초 단위 duration을 표시 문자열과 정렬용 초로 변환"""
        try:
            seconds = int(duration or 0)
        except (TypeError, ValueError):
            return "?", 0
        if seconds <= 0:
            return "?", 0
        mins, secs = divmod(seconds, 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{hours}:{mins:02d}:{secs:02d}", seconds
        return f"{mins}:{secs:02d}", seconds

    @staticmethod
    def _format_view_count(view_count) -> tuple[int, str]:
        """조회수를 정렬용 숫자와 표시 문자열로 변환"""
        try:
            count = int(view_count or 0)
        except (TypeError, ValueError):
            return 0, ""
        if count >= 1000000:
            return count, f"{count / 1000000:.1f}M"
        if count >= 1000:
            return count, f"{count / 1000:.1f}K"
        return count, str(count) if count else ""

    @staticmethod
    def _format_upload_date(entry: dict) -> tuple[str, int]:
        """yt-dlp 날짜 필드를 표시 날짜와 UTC timestamp로 변환"""
        upload_date = entry.get("upload_date") or ""
        timestamp = entry.get("release_timestamp") or entry.get("timestamp") or 0
        if upload_date:
            try:
                dt = datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=timezone.utc)
                return dt.strftime("%Y-%m-%d"), int(dt.timestamp())
            except Exception:
                return upload_date, 0
        if timestamp:
            try:
                dt = datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
                return dt.strftime("%Y-%m-%d"), int(timestamp)
            except Exception:
                return "", 0
        return "", 0

    @staticmethod
    def _video_url_from_entry(entry: dict, fallback_url: str = "") -> str:
        """yt-dlp flat entry의 bare id/url을 다운로드 가능한 영상 URL로 변환"""
        raw_url = entry.get("webpage_url") or entry.get("url") or entry.get("id") or fallback_url
        if not raw_url:
            return fallback_url
        if str(raw_url).startswith(("http://", "https://")):
            return str(raw_url)
        return f"https://www.youtube.com/watch?v={raw_url}"

    @staticmethod
    def _video_id_from_entry(entry: dict) -> str:
        """yt-dlp entry에서 썸네일 fallback에 쓸 영상 ID를 추출"""
        raw_id = entry.get("id") or ""
        if raw_id and not str(raw_id).startswith(("http://", "https://")):
            return str(raw_id)

        raw_url = entry.get("webpage_url") or entry.get("url") or ""
        if str(raw_url).startswith(("http://", "https://")):
            parsed = urlparse(str(raw_url))
            video_id = parse_qs(parsed.query).get("v", [""])[0]
            if video_id:
                return video_id
            if "youtu.be" in parsed.netloc:
                return parsed.path.strip("/")
        elif raw_url:
            return str(raw_url)
        return ""

    @classmethod
    def _thumbnail_url_from_entry(cls, entry: dict) -> str:
        """yt-dlp entry에서 표시 가능한 썸네일 URL을 추출"""
        thumbnail = entry.get("thumbnail") or ""
        if thumbnail:
            return thumbnail

        thumbnails = entry.get("thumbnails") or []
        if isinstance(thumbnails, dict):
            thumbnails = list(thumbnails.values())
        if isinstance(thumbnails, list):
            for candidate in reversed(thumbnails):
                if isinstance(candidate, dict) and candidate.get("url"):
                    return candidate["url"]

        video_id = cls._video_id_from_entry(entry)
        if video_id:
            return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        return ""

    @staticmethod
    def _playlist_url_from_entry(entry: dict) -> str:
        """yt-dlp flat playlist entry의 id/url을 재생목록 URL로 변환"""
        raw_url = entry.get("webpage_url") or entry.get("url") or ""
        playlist_id = entry.get("id") or ""
        if raw_url and str(raw_url).startswith(("http://", "https://")):
            return str(raw_url)
        if raw_url:
            parsed = urlparse(str(raw_url))
            query_id = parse_qs(parsed.query).get("list", [""])[0]
            playlist_id = query_id or str(raw_url)
        if playlist_id:
            return f"https://www.youtube.com/playlist?list={playlist_id}"
        return ""

    @classmethod
    def _playlist_item_from_entry(cls, entry: dict, index: int, fallback_url: str = "") -> dict:
        duration, duration_seconds = cls._format_duration_seconds(entry.get("duration"))
        view_count, view_count_text = cls._format_view_count(entry.get("view_count"))
        upload_date, upload_timestamp = cls._format_upload_date(entry)
        return {
            "url": cls._video_url_from_entry(entry, fallback_url),
            "title": entry.get("title", f"Video {index}"),
            "index": index,
            "channel": entry.get("channel", entry.get("uploader", "")),
            "duration": duration,
            "duration_seconds": duration_seconds,
            "view_count": view_count,
            "view_count_text": view_count_text,
            "upload_date": upload_date,
            "upload_timestamp": upload_timestamp,
            "thumbnail": cls._thumbnail_url_from_entry(entry),
        }

    @staticmethod
    def sort_playlist_items(items: List[dict], column: str, reverse: bool = False) -> List[dict]:
        """재생목록 영상 목록을 GUI 정렬 기준으로 정렬"""
        def sort_key(item: dict):
            if column == "title":
                return (item.get("title") or "").lower()
            if column == "upload_date":
                return item.get("upload_timestamp") or 0
            if column == "duration":
                return item.get("duration_seconds") or 0
            if column == "views":
                return item.get("view_count") or 0
            return item.get("index") or 0

        return sorted(items, key=sort_key, reverse=reverse)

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

    def extract_channel_playlists(self, url: str) -> List[dict]:
        """채널 URL에서 재생목록 목록 추출"""
        if not self.is_channel_url(url):
            return []
        if not deps.has_ytdlp:
            logger.warning("yt-dlp not available for channel playlist extraction")
            return []

        import yt_dlp

        target_url = self._channel_playlists_url(url)
        logger.info("Extracting channel playlists from: {}", target_url)
        playlists = []

        opts = {
            'extract_flat': True,
            'quiet': True,
            'no_warnings': True,
        }

        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts['cookiefile'] = self.cookie_path

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_url, download=False)
                channel = info.get("channel") or info.get("uploader") or info.get("title", "")

                for idx, entry in enumerate(info.get("entries") or [], 1):
                    if not entry:
                        continue
                    playlist_url = self._playlist_url_from_entry(entry)
                    if not playlist_url:
                        continue
                    playlists.append({
                        "url": playlist_url,
                        "title": entry.get("title", f"Playlist {idx}"),
                        "id": entry.get("id", ""),
                        "channel": entry.get("channel", entry.get("uploader", channel)),
                        "video_count": int(
                            entry.get("playlist_count")
                            or entry.get("n_entries")
                            or entry.get("video_count")
                            or 0
                        ),
                        "index": idx,
                    })
            logger.info("Extracted {} playlists from channel", len(playlists))
        except Exception as e:
            logger.error("Channel playlist extraction failed for {}: {}", url, str(e)[:200])
            self._on_log(f"채널 재생목록 추출 실패: {str(e)[:100]}")

        return playlists

    def extract_channel_videos(
        self,
        url: str,
        sort_mode: str = "latest",
        force_refresh: bool = False,
    ) -> List[dict]:
        """채널 URL에서 전체 영상 목록 추출"""
        return self.extract_channel_tab_videos(
            url,
            tab="videos",
            sort_mode=sort_mode,
            force_refresh=force_refresh,
        )

    def extract_channel_tab_videos(
        self,
        url: str,
        tab: str = "videos",
        sort_mode: str = "latest",
        force_refresh: bool = False,
    ) -> List[dict]:
        """채널 URL에서 지정한 YouTube 탭의 영상 목록 추출"""
        if not self.is_channel_url(url):
            return []
        if not deps.has_ytdlp:
            logger.warning("yt-dlp not available for channel video extraction")
            return []

        import yt_dlp

        target_url = self._channel_tab_url(url, tab)
        cache = self._get_channel_cache()
        items = []

        if cache is not None and not force_refresh:
            cached_items = cache.get_channel_videos(target_url)
            if cached_items is not None:
                items = cached_items
                self._on_log(f"채널 {tab} 캐시 사용: {len(items)}개")

        if not items:
            items = self._fetch_channel_video_list(yt_dlp, target_url)
            if cache is not None:
                cache.save_channel_videos(target_url, items)

        return self._sort_channel_videos(items, sort_mode, cache, target_url)

    def _fetch_channel_video_list(self, yt_dlp, target_url: str) -> List[dict]:
        logger.info("Extracting channel videos from: {}", target_url)
        items = []

        opts = {
            'extract_flat': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
        }

        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts['cookiefile'] = self.cookie_path

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_url, download=False)
                for idx, entry in enumerate(info.get("entries") or [], 1):
                    if entry:
                        items.append(self._playlist_item_from_entry(entry, idx, target_url))
            logger.info("Extracted {} channel videos", len(items))
        except Exception as e:
            logger.error("Channel video extraction failed for {}: {}", target_url, str(e)[:200])
            self._on_log(f"채널 영상 추출 실패: {str(e)[:100]}")

        return items

    def _sort_channel_videos(self, items: List[dict], sort_mode: str, cache, cache_key: str) -> List[dict]:
        if sort_mode == "popular":
            if not all(item.get("view_count") for item in items):
                self._on_log(
                    "인기순 정렬을 위해 조회수 메타데이터를 확인 중입니다. "
                    "처음 한 번은 시간이 걸리고, 다음부터는 캐시를 사용합니다."
                )
                items = self._enrich_video_metadata(items, cache, cache_key)
            return self.sort_playlist_items(items, "views", True)

        if sort_mode in {"date", "oldest"}:
            if any(item.get("upload_timestamp") for item in items):
                return self.sort_playlist_items(items, "upload_date", False)
            return list(reversed(items))

        if any(item.get("upload_timestamp") for item in items):
            return self.sort_playlist_items(items, "upload_date", True)
        return items

    def _enrich_video_metadata(self, items: List[dict], cache=None, cache_key: str = "") -> List[dict]:
        """flat 채널 항목에 없는 조회수/업로드일/고해상도 썸네일을 보강"""
        if not items:
            return []

        enriched: List[Optional[dict]] = [None] * len(items)
        to_fetch = [
            (idx, item)
            for idx, item in enumerate(items)
            if not item.get("view_count")
        ]
        for idx, item in enumerate(items):
            if item.get("view_count"):
                enriched[idx] = item

        if not to_fetch:
            return items

        max_workers = min(4, len(items))

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(self._extract_single_video_metadata, item): idx
                for idx, item in to_fetch
            }
            for done_count, future in enumerate(as_completed(futures), 1):
                idx = futures[future]
                try:
                    enriched[idx] = future.result()
                    if cache is not None and cache_key and enriched[idx]:
                        cache.save_video_metadata(cache_key, enriched[idx])
                except Exception as e:
                    logger.warning(
                        "Video metadata enrichment failed for {}: {}",
                        items[idx].get("url", ""),
                        str(e)[:120],
                    )
                    enriched[idx] = items[idx]

                if done_count % 20 == 0 or done_count == len(to_fetch):
                    self._on_log(f"조회수 메타데이터 확인 중... {done_count}/{len(to_fetch)}")

        return [item if item is not None else items[idx] for idx, item in enumerate(enriched)]

    def _extract_single_video_metadata(self, item: dict) -> dict:
        url = item.get("url", "")
        if not url:
            return item

        import yt_dlp

        opts = {
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
            'noplaylist': True,
            'ignoreerrors': True,
        }

        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts['cookiefile'] = self.cookie_path

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        if not info:
            return item

        enriched = self._playlist_item_from_entry(info, int(item.get("index") or 0), url)
        enriched["index"] = int(item.get("index") or enriched.get("index") or 0)
        return enriched
    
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
                            items.append(self._playlist_item_from_entry(entry, idx + 1, url))
                else:
                    # 단일 영상
                    items.append(self._playlist_item_from_entry(info, 1, url))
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
    
    @staticmethod
    def _subtitle_language_priority(language: str) -> List[str]:
        if language == "en":
            return ["en", "en-US", "en-GB", "ko", "ko-KR"]
        return ["ko", "ko-KR", "en", "en-US", "en-GB"]

    @staticmethod
    def _pick_subtitle_track(info: dict, language: str):
        subtitles = info.get("subtitles") or {}
        automatic = info.get("automatic_captions") or {}
        priority = Downloader._subtitle_language_priority(language)

        def find_track(tracks, wanted):
            if wanted in tracks:
                return wanted
            for lang in tracks:
                if lang.lower().startswith(wanted.lower()):
                    return lang
            return ""

        for wanted in priority:
            manual_lang = find_track(subtitles, wanted)
            if manual_lang:
                return manual_lang, "manual"
            automatic_lang = find_track(automatic, wanted)
            if automatic_lang:
                return automatic_lang, "automatic"

        for tracks, kind in ((subtitles, "manual"), (automatic, "automatic")):
            for wanted in priority:
                fallback_lang = find_track(tracks, wanted)
                if fallback_lang:
                    return fallback_lang, kind
            if tracks:
                return next(iter(tracks)), kind
        return "", ""

    @staticmethod
    def _subtitle_text_from_file(path: str) -> str:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                raw = f.read()
        except OSError:
            return ""

        lines = []
        previous = ""
        for line in raw.splitlines():
            text = line.strip()
            if not text:
                continue
            if text.isdigit() or "-->" in text:
                continue
            if text.upper().startswith("WEBVTT") or text.startswith(("NOTE", "Kind:", "Language:")):
                continue
            text = re.sub(r"<[^>]+>", "", text)
            text = re.sub(r"\{\\.*?\}", "", text).strip()
            if not text or text == previous:
                continue
            lines.append(text)
            previous = text
        return "\n".join(lines).strip()

    @staticmethod
    def _subtitle_outputs_near(base_path: str, lang: str) -> List[str]:
        directory = os.path.dirname(base_path) or "."
        stem = os.path.splitext(os.path.basename(base_path))[0]
        outputs = []
        if not os.path.isdir(directory):
            return outputs
        for filename in os.listdir(directory):
            if not filename.startswith(stem + "."):
                continue
            if not filename.endswith((".srt", ".vtt", ".ttml", ".srv3")):
                continue
            if f".{lang}." not in filename and lang not in filename:
                continue
            outputs.append(os.path.join(directory, filename))
        outputs.sort(key=lambda path: os.path.getmtime(path), reverse=True)
        return outputs

    def _subtitle_outtmpl(self, item: DLItem) -> str:
        target_dir = self.save_path or os.path.join(os.path.expanduser("~"), "Downloads")
        if item.title and not item.title.startswith("http"):
            safe_title = sanitize_filename(item.title)
            return os.path.join(target_dir, f"{safe_title}.%(ext)s")
        return os.path.join(target_dir, "%(title)s.%(ext)s")

    def _download_youtube_subtitles_for_item(self, item: DLItem) -> bool:
        if not deps.has_ytdlp:
            item.error = "yt-dlp 미설치"
            return False

        import yt_dlp

        os.makedirs(self.save_path or os.path.join(os.path.expanduser("~"), "Downloads"), exist_ok=True)
        info_opts = {
            "quiet": True,
            "no_warnings": True,
        }
        if self.cookie_path and os.path.isfile(self.cookie_path):
            info_opts["cookiefile"] = self.cookie_path

        try:
            with yt_dlp.YoutubeDL(info_opts) as ydl:
                info = ydl.extract_info(item.url, download=False)
        except Exception as e:
            item.error = str(e)[:300]
            return False

        lang, caption_kind = self._pick_subtitle_track(info or {}, item.subtitle_language)
        if not lang:
            item.error = "YouTube 자막 없음"
            return False

        outtmpl = self._subtitle_outtmpl(item)
        download_opts = {
            "outtmpl": outtmpl,
            "skip_download": True,
            "writesubtitles": caption_kind == "manual",
            "writeautomaticsub": caption_kind == "automatic",
            "subtitleslangs": [lang],
            "subtitlesformat": "srt/vtt/best",
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": False,
            "windowsfilenames": False,
        }
        if self.cookie_path and os.path.isfile(self.cookie_path):
            download_opts["cookiefile"] = self.cookie_path

        try:
            with yt_dlp.YoutubeDL(download_opts) as ydl:
                downloaded_info = ydl.extract_info(item.url, download=True) or info
                base_path = ydl.prepare_filename(downloaded_info)
        except Exception as e:
            item.error = str(e)[:300]
            return False

        subtitle_outputs = self._subtitle_outputs_near(base_path, lang)
        if not subtitle_outputs:
            item.error = "YouTube 자막 파일 생성 실패"
            return False

        outputs = list(subtitle_outputs)
        formats = [fmt.lower() for fmt in getattr(item, "subtitle_formats", ["srt", "txt"])]
        if "txt" in formats:
            text = self._subtitle_text_from_file(subtitle_outputs[0])
            if text:
                txt_path = os.path.splitext(subtitle_outputs[0])[0] + ".txt"
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
                outputs.append(txt_path)

        if not item.output or getattr(item, "download_mode", "video") == "subtitle_only":
            item.output = outputs[0]
        item.progress = 100
        setattr(item, "subtitle_outputs", outputs)
        setattr(item, "_ai_subtitle_needed", False)
        source_label = "수동" if caption_kind == "manual" else "자동"
        self._on_log(f"  ✓ YouTube {source_label} 자막 저장: {os.path.basename(outputs[0])}")
        return True

    def _prepare_post_download_subtitles(self, item: DLItem) -> bool:
        source = getattr(item, "subtitle_source", "ai")
        if source == "ai":
            setattr(item, "_ai_subtitle_needed", True)
            return True

        if self._download_youtube_subtitles_for_item(item):
            return False

        if source == "auto" and getattr(item, "subtitle_fallback_ai", True):
            self._on_log("  YouTube 자막 없음 → AI 자막 생성으로 전환")
            setattr(item, "_ai_subtitle_needed", True)
            return True

        self._on_log(f"  YouTube 자막 건너뜀: {item.error or '사용 가능한 자막 없음'}")
        setattr(item, "_ai_subtitle_needed", False)
        return False

    def _download_subtitle_only_item(self, item: DLItem, skip_existing: bool) -> bool:
        source = getattr(item, "subtitle_source", "auto")
        if source in ("auto", "youtube") and self._download_youtube_subtitles_for_item(item):
            item.status = Status.COMPLETED
            self._on_item_progress(item, 100)
            return True

        if source == "youtube":
            return False

        if source == "auto" and not getattr(item, "subtitle_fallback_ai", True):
            return False

        self._on_log("  AI 자막 생성을 위해 오디오만 다운로드")
        item.auto_subtitle = True
        setattr(item, "_ai_subtitle_needed", True)
        return self._download_media_item(item, "MP3", skip_existing)

    def download_item(self, item: DLItem, quality: str, skip_existing: bool) -> bool:
        """단일 항목 다운로드"""
        if getattr(item, "download_mode", "video") == "subtitle_only":
            return self._download_subtitle_only_item(item, skip_existing)
        return self._download_media_item(item, quality, skip_existing)

    def _download_media_item(self, item: DLItem, quality: str, skip_existing: bool) -> bool:
        """단일 미디어 다운로드"""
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
        
        # 중복 건너뛰기 (화질별 분리)
        if skip_existing:
            archive_name = f'.downloaded_{quality}.txt'
            opts['download_archive'] = os.path.join(self.save_path, archive_name)
        
        # 구간 다운로드 설정
        if item.start_time or item.end_time:
            download_ranges = []
            start_sec = parse_time_str(item.start_time) if item.start_time else 0
            end_sec = parse_time_str(item.end_time) if item.end_time else None
            
            if start_sec is not None or end_sec is not None:
                # yt-dlp의 download_ranges 사용
                def make_range(info_dict, ydl):
                    ranges = []
                    if start_sec is not None and end_sec is not None:
                        ranges.append((start_sec, end_sec))
                    elif start_sec is not None:
                        ranges.append((start_sec, float('inf')))
                    elif end_sec is not None:
                        ranges.append((0, end_sec))
                    return ranges
                
                opts['download_ranges'] = make_range
                opts['force_keyframes_at_cuts'] = True
        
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
                    base_path = ydl.prepare_filename(info)
                    if is_mp3:
                        item.output = os.path.splitext(base_path)[0] + '.mp3'
                    else:
                        item.output = os.path.splitext(base_path)[0] + '.mp4'

            # 중복 건너뛰기로 스킵된 경우
            if not download_occurred and skip_existing:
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
                
                # 자막 요청 처리: YouTube 자막을 먼저 시도하고 필요한 경우만 AI 큐로 넘긴다.
                if item.auto_subtitle and item.output:
                    if getattr(item, "download_mode", "video") == "subtitle_only":
                        if getattr(item, "_ai_subtitle_needed", False):
                            completed_items.append(item)
                    elif self._prepare_post_download_subtitles(item):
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
                        if getattr(item, "download_mode", "video") == "subtitle_only":
                            if getattr(item, "_ai_subtitle_needed", False):
                                completed_items.append(item)
                        elif self._prepare_post_download_subtitles(item):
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
