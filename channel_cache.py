#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""채널 영상 목록/메타데이터 SQLite 캐시"""

import sqlite3
import threading
import time
from pathlib import Path
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

DEFAULT_DB_PATH = Path.home() / ".youtube_downloader.db"


class ChannelVideoCache:
    """채널 영상 목록과 조회수 메타데이터를 저장하는 작은 SQLite 캐시"""

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        list_ttl_seconds: int = 6 * 60 * 60,
    ):
        self.db_path = str(db_path or DEFAULT_DB_PATH)
        self.list_ttl_seconds = list_ttl_seconds
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._create_tables()

    def _create_tables(self):
        with self._lock:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS channel_video_cache (
                    channel_url TEXT PRIMARY KEY,
                    fetched_at  INTEGER NOT NULL,
                    video_count  INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS channel_video_items (
                    channel_url         TEXT NOT NULL,
                    video_id            TEXT NOT NULL,
                    url                 TEXT NOT NULL,
                    title               TEXT,
                    channel             TEXT,
                    position            INTEGER DEFAULT 0,
                    duration            TEXT,
                    duration_seconds    INTEGER DEFAULT 0,
                    view_count          INTEGER DEFAULT 0,
                    view_count_text     TEXT,
                    upload_date         TEXT,
                    upload_timestamp    INTEGER DEFAULT 0,
                    thumbnail           TEXT,
                    metadata_fetched_at INTEGER DEFAULT 0,
                    PRIMARY KEY (channel_url, video_id)
                );

                CREATE INDEX IF NOT EXISTS idx_channel_video_items_position
                    ON channel_video_items(channel_url, position);
                CREATE INDEX IF NOT EXISTS idx_channel_video_items_views
                    ON channel_video_items(channel_url, view_count);
            """)
            self._conn.commit()

    def get_channel_videos(self, channel_url: str, now: Optional[int] = None) -> Optional[List[dict]]:
        now = int(now or time.time())
        header = self._conn.execute(
            "SELECT fetched_at FROM channel_video_cache WHERE channel_url = ?",
            (channel_url,),
        ).fetchone()
        if header is None:
            return None
        if now - int(header["fetched_at"]) > self.list_ttl_seconds:
            return None

        rows = self._conn.execute(
            """SELECT * FROM channel_video_items
               WHERE channel_url = ?
               ORDER BY position ASC""",
            (channel_url,),
        ).fetchall()
        return [self._row_to_video(row) for row in rows]

    def save_channel_videos(
        self,
        channel_url: str,
        videos: List[dict],
        fetched_at: Optional[int] = None,
    ) -> None:
        fetched_at = int(fetched_at or time.time())
        video_ids = [self._video_id(video) for video in videos if self._video_id(video)]

        with self._lock:
            self._conn.execute(
                """INSERT INTO channel_video_cache(channel_url, fetched_at, video_count)
                   VALUES (?, ?, ?)
                   ON CONFLICT(channel_url) DO UPDATE SET
                       fetched_at = excluded.fetched_at,
                       video_count = excluded.video_count""",
                (channel_url, fetched_at, len(video_ids)),
            )

            for position, video in enumerate(videos, 1):
                video_id = self._video_id(video)
                if not video_id:
                    continue
                self._upsert_video(channel_url, video_id, video, position)

            if video_ids:
                placeholders = ",".join("?" for _ in video_ids)
                self._conn.execute(
                    f"""DELETE FROM channel_video_items
                        WHERE channel_url = ?
                          AND video_id NOT IN ({placeholders})""",
                    [channel_url, *video_ids],
                )
            else:
                self._conn.execute(
                    "DELETE FROM channel_video_items WHERE channel_url = ?",
                    (channel_url,),
                )
            self._conn.commit()

    def save_video_metadata(
        self,
        channel_url: str,
        video: dict,
        fetched_at: Optional[int] = None,
    ) -> None:
        video_id = self._video_id(video)
        if not video_id:
            return
        fetched_at = int(fetched_at or time.time())
        with self._lock:
            self._upsert_video(
                channel_url,
                video_id,
                {**video, "metadata_fetched_at": fetched_at},
                int(video.get("index") or 0),
            )
            self._conn.commit()

    def _upsert_video(self, channel_url: str, video_id: str, video: dict, position: int) -> None:
        metadata_fetched_at = int(video.get("metadata_fetched_at") or 0)
        self._conn.execute(
            """INSERT INTO channel_video_items (
                   channel_url, video_id, url, title, channel, position,
                   duration, duration_seconds, view_count, view_count_text,
                   upload_date, upload_timestamp, thumbnail, metadata_fetched_at
               )
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(channel_url, video_id) DO UPDATE SET
                   url = excluded.url,
                   title = COALESCE(NULLIF(excluded.title, ''), channel_video_items.title),
                   channel = COALESCE(NULLIF(excluded.channel, ''), channel_video_items.channel),
                   position = CASE
                       WHEN excluded.position > 0 THEN excluded.position
                       ELSE channel_video_items.position
                   END,
                   duration = COALESCE(NULLIF(excluded.duration, ''), channel_video_items.duration),
                   duration_seconds = CASE
                       WHEN excluded.duration_seconds > 0 THEN excluded.duration_seconds
                       ELSE channel_video_items.duration_seconds
                   END,
                   view_count = CASE
                       WHEN excluded.view_count > 0 THEN excluded.view_count
                       ELSE channel_video_items.view_count
                   END,
                   view_count_text = COALESCE(
                       NULLIF(excluded.view_count_text, ''),
                       channel_video_items.view_count_text
                   ),
                   upload_date = COALESCE(NULLIF(excluded.upload_date, ''), channel_video_items.upload_date),
                   upload_timestamp = CASE
                       WHEN excluded.upload_timestamp > 0 THEN excluded.upload_timestamp
                       ELSE channel_video_items.upload_timestamp
                   END,
                   thumbnail = COALESCE(NULLIF(excluded.thumbnail, ''), channel_video_items.thumbnail),
                   metadata_fetched_at = CASE
                       WHEN excluded.metadata_fetched_at > 0 THEN excluded.metadata_fetched_at
                       ELSE channel_video_items.metadata_fetched_at
                   END""",
            (
                channel_url,
                video_id,
                video.get("url", ""),
                video.get("title", ""),
                video.get("channel", ""),
                int(position or video.get("index") or 0),
                video.get("duration", ""),
                int(video.get("duration_seconds") or 0),
                int(video.get("view_count") or 0),
                video.get("view_count_text", ""),
                video.get("upload_date", ""),
                int(video.get("upload_timestamp") or 0),
                video.get("thumbnail", ""),
                metadata_fetched_at,
            ),
        )

    @staticmethod
    def _row_to_video(row: sqlite3.Row) -> dict:
        return {
            "url": row["url"],
            "title": row["title"] or "",
            "index": int(row["position"] or 0),
            "channel": row["channel"] or "",
            "duration": row["duration"] or "",
            "duration_seconds": int(row["duration_seconds"] or 0),
            "view_count": int(row["view_count"] or 0),
            "view_count_text": row["view_count_text"] or "",
            "upload_date": row["upload_date"] or "",
            "upload_timestamp": int(row["upload_timestamp"] or 0),
            "thumbnail": row["thumbnail"] or "",
            "metadata_fetched_at": int(row["metadata_fetched_at"] or 0),
        }

    @staticmethod
    def _video_id(video: dict) -> str:
        raw_id = video.get("id") or ""
        if raw_id and not str(raw_id).startswith(("http://", "https://")):
            return str(raw_id)

        raw_url = video.get("url") or video.get("webpage_url") or ""
        if not raw_url:
            return ""
        parsed = urlparse(str(raw_url))
        video_id = parse_qs(parsed.query).get("v", [""])[0]
        if video_id:
            return video_id
        if "youtu.be" in parsed.netloc:
            return parsed.path.strip("/")
        return str(raw_url)
