#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from config import DLItem, Status
from downloader import Downloader


def test_threads_url_is_detected_for_threads_com_and_threads_net():
    assert Downloader.is_threads_url("https://www.threads.com/@dilmerv/post/DVgmp0SAvhf/")
    assert Downloader.is_threads_url("https://threads.net/@dilmerv/post/DVgmp0SAvhf")


def test_non_threads_url_is_not_detected():
    assert not Downloader.is_threads_url("https://x.com/MetaNewsroom/status/1782798815344353340")
    assert not Downloader.is_threads_url("https://www.youtube.com/watch?v=abc123")


def test_threads_search_and_profile_urls_fail_fast_without_retry(tmp_path):
    logs = []
    downloader = Downloader(str(tmp_path), on_log=logs.append)
    item = DLItem(url="https://www.threads.com/search?q=rayban&serp_type=default")

    assert downloader.download_item(item, "1080p", skip_existing=True) is False

    assert item.status is Status.FAILED
    assert item.error
    assert "게시글 URL" in item.error
    assert item.retry == 3


def test_threads_post_uses_threads_extractor(monkeypatch, tmp_path):
    calls = []

    class FakeThreadsDownloader:
        @staticmethod
        def is_threads_url(url):
            return True

        @staticmethod
        def is_threads_post_url(url):
            return True

        def __init__(self, save_path, on_log=None, on_progress=None):
            calls.append((save_path, bool(on_log), bool(on_progress)))

        def download(self, url, title=None):
            assert url == "https://www.threads.com/@dilmerv/post/DVgmp0SAvhf/"
            return "/tmp/thread-video.mp4"

    monkeypatch.setattr("downloader.ThreadsDownloader", FakeThreadsDownloader)

    item = DLItem(url="https://www.threads.com/@dilmerv/post/DVgmp0SAvhf/", title="thread post")
    downloader = Downloader(str(tmp_path))

    assert downloader.download_item(item, "1080p", skip_existing=False) is True
    assert calls == [(str(tmp_path), True, True)]
    assert item.status is Status.COMPLETED
    assert item.progress == 100
    assert item.output == "/tmp/thread-video.mp4"
