#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""앱 로그 파일에서 오류 항목을 읽어오는 유틸리티."""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable, Optional


LOG_LINE_RE = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})"
    r"\s+\|\s+(?P<level>[A-Z]+)\s+\|\s+"
    r"(?P<module>[^:\s]+):(?P<function>[^:\s]+):(?P<line>\d+)"
    r"\s+-\s+(?P<message>.*)$"
)


@dataclass
class ErrorLogEntry:
    """설정 탭 오류 로그 뷰에 표시할 단일 로그 항목."""

    timestamp: str
    level: str
    module: str
    function: str
    line: str
    message: str
    details: str = ""
    source_file: str = ""

    @property
    def location(self) -> str:
        return f"{self.module}:{self.function}:{self.line}"

    def to_clipboard_text(self) -> str:
        details = self.details or self.message
        return (
            f"[{self.timestamp}] {self.level}\n"
            f"위치: {self.location}\n"
            f"파일: {self.source_file or '-'}\n"
            f"내용: {details}"
        )


def parse_log_line(line: str, source_file: str = "") -> Optional[ErrorLogEntry]:
    """loguru 파일 로그 한 줄을 오류 로그 항목으로 파싱한다."""
    match = LOG_LINE_RE.match(line.rstrip("\n"))
    if not match:
        return None

    data = match.groupdict()
    message = data["message"]
    return ErrorLogEntry(
        timestamp=data["timestamp"],
        level=data["level"].strip(),
        module=data["module"],
        function=data["function"],
        line=data["line"],
        message=message,
        details=message,
        source_file=source_file,
    )


def _iter_log_files(log_dir: Path) -> Iterable[Path]:
    if not log_dir.exists():
        return []
    return sorted(log_dir.glob("app_*.log"))


def read_error_logs(
    log_dir: str | Path,
    *,
    levels: tuple[str, ...] = ("ERROR", "CRITICAL"),
    limit: int = 500,
) -> list[ErrorLogEntry]:
    """로그 디렉터리에서 오류 레벨 로그를 최신순으로 읽는다."""
    log_dir = Path(log_dir)
    wanted_levels = set(levels)
    entries: list[ErrorLogEntry] = []

    for log_file in _iter_log_files(log_dir):
        current: Optional[ErrorLogEntry] = None

        try:
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for line in lines:
            parsed = parse_log_line(line, source_file=str(log_file))
            if parsed:
                if current and current.level in wanted_levels:
                    entries.append(current)
                current = parsed
                continue

            if current and current.level in wanted_levels and line.strip():
                current.details = f"{current.details}\n{line}"

        if current and current.level in wanted_levels:
            entries.append(current)

    entries.sort(key=lambda entry: entry.timestamp, reverse=True)
    return entries[:limit]


def format_error_logs_for_clipboard(entries: Iterable[ErrorLogEntry]) -> str:
    """여러 오류 로그 항목을 클립보드에 넣기 좋은 텍스트로 만든다."""
    return "\n\n---\n\n".join(entry.to_clipboard_text() for entry in entries)
