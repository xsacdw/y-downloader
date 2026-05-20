#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""오류 로그 읽기/파싱 테스트"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from error_log_reader import parse_log_line, read_error_logs


def test_parse_log_line_extracts_timestamp_location_and_message():
    line = (
        "2026-05-20 15:20:40.785 | ERROR    | "
        "gui:_setup_dnd:150 - DnD setup failed: bad drop data"
    )

    entry = parse_log_line(line)

    assert entry is not None
    assert entry.timestamp == "2026-05-20 15:20:40.785"
    assert entry.level == "ERROR"
    assert entry.module == "gui"
    assert entry.function == "_setup_dnd"
    assert entry.line == "150"
    assert entry.message == "DnD setup failed: bad drop data"


def test_read_error_logs_filters_errors_and_keeps_latest_first(tmp_path):
    log_file = tmp_path / "app_2026-05-20.log"
    log_file.write_text(
        "\n".join(
            [
                "2026-05-20 10:00:00.000 | INFO     | gui:_log:1 - normal event",
                "2026-05-20 10:01:00.000 | ERROR    | downloader:download_item:300 - failed",
                "2026-05-20 10:02:00.000 | WARNING  | gui:_setup_dnd:150 - warning",
                "2026-05-20 10:03:00.000 | CRITICAL | transcriber:run:42 - crashed",
            ]
        ),
        encoding="utf-8",
    )

    entries = read_error_logs(tmp_path)

    assert [entry.level for entry in entries] == ["CRITICAL", "ERROR"]
    assert entries[0].location == "transcriber:run:42"
    assert entries[1].message == "failed"


def test_read_error_logs_attaches_continuation_lines(tmp_path):
    log_file = tmp_path / "app_2026-05-20.log"
    log_file.write_text(
        "\n".join(
            [
                "2026-05-20 10:01:00.000 | ERROR    | gui:on_click:30 - failed",
                "Traceback line 1",
                "Traceback line 2",
            ]
        ),
        encoding="utf-8",
    )

    entries = read_error_logs(tmp_path)

    assert len(entries) == 1
    assert "Traceback line 1" in entries[0].details
    assert "Traceback line 2" in entries[0].details
