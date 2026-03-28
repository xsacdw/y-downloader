from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

@dataclass
class LectureItem:
    title: str
    url: str
    duration: str | None = None

@dataclass
class LectureSection:
    title: str
    items: list[LectureItem]

@runtime_checkable
class SiteParser(Protocol):
    def can_handle(self, url: str) -> bool: ...
    def parse(self, html: str, base_url: str) -> list[LectureSection]: ...

# Parser registry
_parsers: list[SiteParser] = []

def register_parser(parser: SiteParser) -> None:
    _parsers.append(parser)

def get_parser(url: str) -> SiteParser | None:
    for p in _parsers:
        if p.can_handle(url):
            return p
    return None
