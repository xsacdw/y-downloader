#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""다운로드 탭 UI 소스 레벨 회귀 테스트"""

import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gui import download_tab


def test_download_url_entry_explicitly_accepts_focus_on_click():
    source = inspect.getsource(download_tab.create_download_tab)

    assert "app.dl_url_entry = ttk.Entry(url_row, takefocus=True)" in source
    assert "app.dl_url_entry.focus_set()" in source


def test_download_time_entries_explicitly_accept_focus_on_click():
    source = inspect.getsource(download_tab.create_download_tab)

    assert "app.dl_start_time = ttk.Entry(time_row, width=10, takefocus=True)" in source
    assert "app.dl_start_time.focus_set()" in source
    assert "app.dl_end_time = ttk.Entry(time_row, width=10, takefocus=True)" in source
    assert "app.dl_end_time.focus_set()" in source
