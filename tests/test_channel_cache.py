#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""채널 영상 SQLite 캐시 테스트"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from channel_cache import ChannelVideoCache


def test_channel_cache_round_trips_video_list(tmp_path):
    cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=3600)
    channel_url = "https://www.youtube.com/@test/videos"
    videos = [
        {
            "url": "https://www.youtube.com/watch?v=a",
            "title": "A",
            "index": 1,
            "duration": "1:00",
            "duration_seconds": 60,
            "thumbnail": "https://i.ytimg.com/vi/a/hqdefault.jpg",
        },
        {
            "url": "https://www.youtube.com/watch?v=b",
            "title": "B",
            "index": 2,
            "duration": "2:00",
            "duration_seconds": 120,
            "thumbnail": "https://i.ytimg.com/vi/b/hqdefault.jpg",
        },
    ]

    cache.save_channel_videos(channel_url, videos, fetched_at=100)

    cached = cache.get_channel_videos(channel_url, now=200)

    assert [item["title"] for item in cached] == ["A", "B"]
    assert cached[0]["url"] == "https://www.youtube.com/watch?v=a"
    assert cached[0]["thumbnail"] == "https://i.ytimg.com/vi/a/hqdefault.jpg"


def test_channel_cache_expires_video_list(tmp_path):
    cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=60)
    channel_url = "https://www.youtube.com/@test/videos"

    cache.save_channel_videos(
        channel_url,
        [{"url": "https://www.youtube.com/watch?v=a", "title": "A", "index": 1}],
        fetched_at=100,
    )

    assert cache.get_channel_videos(channel_url, now=161) is None


def test_channel_cache_updates_single_video_metadata_without_losing_position(tmp_path):
    cache = ChannelVideoCache(tmp_path / "cache.db", list_ttl_seconds=3600)
    channel_url = "https://www.youtube.com/@test/videos"
    cache.save_channel_videos(
        channel_url,
        [
            {"url": "https://www.youtube.com/watch?v=a", "title": "A", "index": 1},
            {"url": "https://www.youtube.com/watch?v=b", "title": "B", "index": 2},
        ],
        fetched_at=int(time.time()),
    )

    cache.save_video_metadata(
        channel_url,
        {
            "url": "https://www.youtube.com/watch?v=b",
            "title": "B full",
            "index": 2,
            "view_count": 500,
            "view_count_text": "500",
            "upload_date": "2026-01-01",
            "upload_timestamp": 1767225600,
            "thumbnail": "https://i.ytimg.com/vi/b/maxresdefault.jpg",
        },
        fetched_at=200,
    )

    cached = cache.get_channel_videos(channel_url, now=int(time.time()))

    assert [item["title"] for item in cached] == ["A", "B full"]
    assert cached[1]["index"] == 2
    assert cached[1]["view_count"] == 500
    assert cached[1]["metadata_fetched_at"] == 200
