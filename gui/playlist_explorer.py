#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""플레이리스트 탐색 팝업"""

from io import BytesIO
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, List, Optional
import urllib.request

from config import DLItem
from downloader import Downloader

try:
    from PIL import Image, ImageTk
except Exception:
    Image = None
    ImageTk = None

THUMBNAIL_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36"
)

CHANNEL_VIDEO_TABS = (
    ("videos", "동영상"),
    ("shorts", "숏츠"),
    ("streams", "라이브"),
)

LIST_THUMBNAIL_SIZE = (72, 40)
HOVER_THUMBNAIL_SIZE = (240, 135)

TASK_MODE_OPTIONS = (
    ("video", "영상 저장"),
    ("video_subtitle", "영상+자막"),
    ("subtitle_only", "자막만"),
)
TASK_MODE_LABELS = dict(TASK_MODE_OPTIONS)
TASK_MODE_BY_LABEL = {label: value for value, label in TASK_MODE_OPTIONS}

SUBTITLE_SOURCE_OPTIONS = (
    ("auto", "자동 선택"),
    ("youtube", "YouTube 자막"),
    ("ai", "AI 생성"),
)
SUBTITLE_SOURCE_LABELS = dict(SUBTITLE_SOURCE_OPTIONS)
SUBTITLE_SOURCE_BY_LABEL = {label: value for value, label in SUBTITLE_SOURCE_OPTIONS}


def read_thumbnail_bytes(url: str, timeout: int = 10) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": THUMBNAIL_USER_AGENT,
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


class PlaylistExplorerModel:
    """플레이리스트 탐색 팝업의 테스트 가능한 상태 모델"""

    def __init__(self):
        self.playlists: List[dict] = []
        self.videos: List[dict] = []
        self.sort_column = "index"
        self.sort_reverse = False

    def set_playlists(self, playlists: List[dict]):
        self.playlists = playlists

    def set_videos(self, videos: List[dict]):
        self.videos = videos
        self.sort_column = "index"
        self.sort_reverse = False

    def sort_videos(self, column: str, reverse: Optional[bool] = None):
        if reverse is None:
            if self.sort_column == column:
                self.sort_reverse = not self.sort_reverse
            else:
                self.sort_reverse = False
        else:
            self.sort_reverse = reverse
        self.sort_column = column
        self.videos = Downloader.sort_playlist_items(self.videos, column, self.sort_reverse)

    def thumbnail_for_video(self, index: int) -> str:
        if index < 0 or index >= len(self.videos):
            return ""
        return self.videos[index].get("thumbnail", "") or ""

    def to_download_items(
        self,
        indices: List[int],
        auto_subtitle: bool,
        auto_scene: bool,
        task_mode: str = "video_subtitle",
        subtitle_source: str = "auto",
        subtitle_language: str = "ko",
        subtitle_formats: Optional[List[str]] = None,
        subtitle_fallback_ai: bool = True,
    ) -> List[DLItem]:
        items = []
        subtitle_formats = subtitle_formats or ["srt", "txt"]
        for idx in indices:
            if idx >= len(self.videos):
                continue
            video = self.videos[idx]
            if not video.get("url"):
                continue
            item = DLItem(url=video.get("url", ""), title=video.get("title", ""))
            item.download_mode = task_mode
            item.auto_subtitle = task_mode in ("video_subtitle", "subtitle_only")
            item.auto_scene_extract = auto_scene and task_mode != "subtitle_only"
            item.subtitle_source = subtitle_source if item.auto_subtitle else "ai"
            item.subtitle_language = subtitle_language
            item.subtitle_formats = list(subtitle_formats)
            item.subtitle_fallback_ai = subtitle_fallback_ai
            item.is_playlist = True
            item.playlist_index = int(video.get("index") or 0)
            items.append(item)
        return items


class PlaylistExplorerDialog:
    """채널/재생목록 추출 결과를 탐색하고 다운로드 대기열로 보내는 팝업"""

    def __init__(
        self,
        root,
        url: str,
        downloader_factory: Callable[[], Downloader],
        on_add_items: Callable[[List[DLItem]], None],
        auto_subtitle: bool,
        auto_scene: bool,
        on_status: Optional[Callable[[str], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        self.root = root
        self.url = url
        self.downloader_factory = downloader_factory
        self.on_add_items = on_add_items
        self.auto_subtitle = auto_subtitle
        self.auto_scene = auto_scene
        self.on_status = on_status or (lambda text: None)
        self.on_log = on_log or (lambda text: None)
        self.model = PlaylistExplorerModel()
        self.is_channel = Downloader.is_channel_url(url)
        self._video_request_id = 0
        self._thumbnail_request_id = 0
        self._thumbnail_cache = {}
        self._thumbnail_loads = {}
        self._row_thumbnail_images = {}
        self._video_index_by_item = {}
        self._visible_thumbnail_after_id = None
        self._hover_preview = None
        self._hover_preview_image = None
        self._hover_preview_url = ""
        self.video_tab_labels = dict(CHANNEL_VIDEO_TABS)
        self.channel_tab_videos = {tab_key: [] for tab_key, _ in CHANNEL_VIDEO_TABS}
        self.loaded_channel_tabs = set()
        self.current_channel_tab = "videos"
        self.source_tab_keys = {}
        self.channel_load_buttons = {}
        self.channel_refresh_buttons = {}
        self.channel_sort_buttons = []

        self.dialog = tk.Toplevel(root)
        self.dialog.title("채널/플레이리스트 탐색")
        self.dialog.geometry("1120x680")
        self.dialog.minsize(900, 560)
        self.dialog.transient(root)

        self.channel_sort_var = tk.StringVar(value="latest")
        self.task_mode_var = tk.StringVar(value=TASK_MODE_LABELS["video_subtitle"])
        self.subtitle_source_var = tk.StringVar(value=SUBTITLE_SOURCE_LABELS["auto"])
        self.subtitle_language_var = tk.StringVar(value="한국어 우선")
        self.subtitle_formats_var = tk.StringVar(value="srt + txt")
        self.subtitle_fallback_ai_var = tk.BooleanVar(value=True)
        self.advanced_visible_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="추출 준비 중...")
        self._create_ui()
        self._extract_initial()

    def _create_ui(self):
        header = ttk.Frame(self.dialog, padding=(10, 10, 10, 4))
        header.pack(fill=tk.X)

        ttk.Label(header, text="URL:").pack(side=tk.LEFT)
        url_label = ttk.Label(header, text=self.url, anchor=tk.W)
        url_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))

        footer = ttk.Frame(self.dialog, padding=(10, 0, 10, 10))
        footer.pack(side=tk.BOTTOM, fill=tk.X)

        option_bar = ttk.Frame(footer)
        option_bar.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        ttk.Label(option_bar, text="작업 목적").pack(side=tk.LEFT)
        self.task_mode_combo = ttk.Combobox(
            option_bar,
            textvariable=self.task_mode_var,
            values=[label for _, label in TASK_MODE_OPTIONS],
            state="readonly",
            width=12,
        )
        self.task_mode_combo.pack(side=tk.LEFT, padx=(6, 16))
        self.task_mode_combo.bind("<<ComboboxSelected>>", self._sync_subtitle_controls)

        self.subtitle_option_frame = ttk.Frame(option_bar)
        self.subtitle_option_frame.pack(side=tk.LEFT)
        ttk.Label(self.subtitle_option_frame, text="자막 방식").pack(side=tk.LEFT)
        self.subtitle_source_combo = ttk.Combobox(
            self.subtitle_option_frame,
            textvariable=self.subtitle_source_var,
            values=[label for _, label in SUBTITLE_SOURCE_OPTIONS],
            state="readonly",
            width=14,
        )
        self.subtitle_source_combo.pack(side=tk.LEFT, padx=(6, 12))

        self.advanced_toggle = ttk.Button(
            self.subtitle_option_frame,
            text="▸ 고급 자막 설정",
            command=self._toggle_advanced_options,
        )
        self.advanced_toggle.pack(side=tk.LEFT)

        self.advanced_frame = ttk.Frame(footer)
        ttk.Label(self.advanced_frame, text="언어").pack(side=tk.LEFT)
        ttk.Combobox(
            self.advanced_frame,
            textvariable=self.subtitle_language_var,
            values=["한국어 우선", "영어 우선"],
            state="readonly",
            width=10,
        ).pack(side=tk.LEFT, padx=(6, 14))
        ttk.Label(self.advanced_frame, text="파일 형식").pack(side=tk.LEFT)
        ttk.Label(self.advanced_frame, textvariable=self.subtitle_formats_var).pack(side=tk.LEFT, padx=(6, 14))
        ttk.Checkbutton(
            self.advanced_frame,
            text="YouTube 자막 없으면 AI 생성",
            variable=self.subtitle_fallback_ai_var,
        ).pack(side=tk.LEFT)

        action_bar = ttk.Frame(footer)
        action_bar.pack(side=tk.TOP, fill=tk.X)

        button_bar = ttk.Frame(action_bar)
        button_bar.pack(side=tk.RIGHT)
        ttk.Button(
            button_bar,
            text="선택 재생목록 보기",
            command=self._load_selected_playlist,
        ).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(
            button_bar,
            text="현재 목록 전체 추가",
            command=self._add_all_videos,
        ).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(
            button_bar,
            text="선택 항목 추가",
            command=self._add_selected_videos,
        ).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(button_bar, text="닫기", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Label(
            action_bar,
            textvariable=self.status_var,
            anchor=tk.W,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self._sync_subtitle_controls()

        body = ttk.Frame(self.dialog, padding=(10, 4, 10, 8))
        body.pack(fill=tk.BOTH, expand=True)

        source_frame = ttk.LabelFrame(body, text="소스", padding=6)
        source_frame.pack(side=tk.LEFT, fill=tk.BOTH, padx=(0, 5))
        source_frame.configure(width=360)
        source_frame.pack_propagate(False)

        self.source_notebook = ttk.Notebook(source_frame)
        self.source_notebook.pack(fill=tk.BOTH, expand=True)

        for tab_key, tab_label in CHANNEL_VIDEO_TABS:
            tab_frame = ttk.Frame(self.source_notebook, padding=8)
            self._register_source_tab(tab_frame, tab_key)
            self.source_notebook.add(tab_frame, text=tab_label)
            self._create_channel_tab_controls(tab_frame, tab_key, tab_label)

        playlist_frame = ttk.Frame(self.source_notebook, padding=6)
        self.playlist_frame = playlist_frame
        self._register_source_tab(playlist_frame, "playlists")
        self.source_notebook.add(playlist_frame, text="재생목록")

        posts_frame = ttk.Frame(self.source_notebook, padding=8)
        self._register_source_tab(posts_frame, "posts")
        self.source_notebook.add(posts_frame, text="게시물")
        ttk.Label(
            posts_frame,
            text="게시물 탭은 현재 준비 중입니다.",
            wraplength=310,
        ).pack(anchor=tk.W)
        ttk.Label(
            posts_frame,
            text="YouTube 커뮤니티 게시물은 영상/숏츠/라이브처럼 안정적으로 추출되지 않아 목록에 표시하지 않습니다.",
            wraplength=310,
        ).pack(anchor=tk.W, pady=(8, 0))
        self.source_notebook.bind("<<NotebookTabChanged>>", self._on_source_tab_changed)

        playlist_columns = ("title", "video_count", "channel")
        self.playlist_tree = ttk.Treeview(
            playlist_frame,
            columns=playlist_columns,
            show="headings",
            height=15,
        )
        self.playlist_tree.heading("title", text="재생목록")
        self.playlist_tree.heading("video_count", text="영상 수")
        self.playlist_tree.heading("channel", text="채널")
        self.playlist_tree.column("title", width=250)
        self.playlist_tree.column("video_count", width=70, anchor="center")
        self.playlist_tree.column("channel", width=120)

        playlist_scroll = ttk.Scrollbar(
            playlist_frame,
            orient=tk.VERTICAL,
            command=self.playlist_tree.yview,
        )
        self.playlist_tree.configure(yscrollcommand=playlist_scroll.set)
        self.playlist_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        playlist_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.playlist_tree.bind("<Double-1>", lambda event: self._load_selected_playlist())
        self.playlist_tree.bind("<Return>", lambda event: self._load_selected_playlist())

        video_frame = ttk.LabelFrame(body, text="영상 목록", padding=6)
        video_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0))

        tree_frame = ttk.Frame(video_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)

        style = ttk.Style(self.dialog)
        style.configure("PlaylistExplorer.Treeview", rowheight=46)

        video_columns = ("index", "title", "views", "duration")
        self.video_tree = ttk.Treeview(
            tree_frame,
            columns=video_columns,
            show="tree headings",
            height=15,
            selectmode="extended",
            style="PlaylistExplorer.Treeview",
        )
        self.video_tree.heading("#0", text="썸네일")
        self.video_tree.heading("index", text="순서", command=lambda: self._sort_videos("index"))
        self.video_tree.heading("title", text="제목", command=lambda: self._sort_videos("title"))
        self.video_tree.heading("views", text="조회수", command=lambda: self._sort_videos("views"))
        self.video_tree.heading("duration", text="길이", command=lambda: self._sort_videos("duration"))
        self.video_tree.column("#0", width=86, minwidth=76, anchor="center", stretch=False)
        self.video_tree.column("index", width=45, anchor="center")
        self.video_tree.column("title", width=430)
        self.video_tree.column("views", width=80, anchor="center")
        self.video_tree.column("duration", width=70, anchor="center")

        video_scroll = ttk.Scrollbar(
            tree_frame,
            orient=tk.VERTICAL,
            command=self._scroll_video_tree,
        )
        self.video_scroll = video_scroll
        self.video_tree.configure(yscrollcommand=self._set_video_scroll)
        self.video_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        video_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.video_tree.bind("<Double-1>", lambda event: self._add_selected_videos())
        self.video_tree.bind("<Motion>", self._on_video_hover)
        self.video_tree.bind("<B1-Motion>", self._on_video_hover)
        self.video_tree.bind("<Leave>", lambda event: self._hide_thumbnail_preview())

    def _selected_task_mode(self) -> str:
        return TASK_MODE_BY_LABEL.get(self.task_mode_var.get(), "video_subtitle")

    def _selected_subtitle_source(self) -> str:
        return SUBTITLE_SOURCE_BY_LABEL.get(self.subtitle_source_var.get(), "auto")

    def _selected_subtitle_language(self) -> str:
        return "en" if self.subtitle_language_var.get() == "영어 우선" else "ko"

    def _selected_subtitle_formats(self) -> List[str]:
        return ["srt", "txt"]

    def _sync_subtitle_controls(self, event=None):
        if self._selected_task_mode() == "video":
            self.subtitle_option_frame.pack_forget()
            self.advanced_frame.pack_forget()
            return

        if not self.subtitle_option_frame.winfo_ismapped():
            self.subtitle_option_frame.pack(side=tk.LEFT)
        if self.advanced_visible_var.get():
            self.advanced_frame.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

    def _toggle_advanced_options(self):
        visible = not self.advanced_visible_var.get()
        self.advanced_visible_var.set(visible)
        self.advanced_toggle.configure(text="▾ 고급 자막 설정" if visible else "▸ 고급 자막 설정")
        if visible and self._selected_task_mode() != "video":
            self.advanced_frame.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))
        else:
            self.advanced_frame.pack_forget()

    def _register_source_tab(self, frame, key: str):
        self.source_tab_keys[str(frame)] = key

    def _selected_source_key(self) -> str:
        return self.source_tab_keys.get(str(self.source_notebook.select()), "")

    def _create_channel_tab_controls(self, parent, tab_key: str, tab_label: str):
        ttk.Label(parent, text=f"{tab_label} 정렬").pack(anchor=tk.W)
        for label, value in (
            ("최신순", "latest"),
            ("인기순", "popular"),
            ("날짜순(오래된순)", "date"),
        ):
            button = ttk.Radiobutton(
                parent,
                text=label,
                value=value,
                variable=self.channel_sort_var,
                command=lambda key=tab_key: self._load_channel_videos(tab=key),
            )
            button.pack(anchor=tk.W, pady=(6, 0))
            self.channel_sort_buttons.append(button)

        button_frame = ttk.Frame(parent)
        button_frame.pack(fill=tk.X, pady=(14, 0))
        load_button = ttk.Button(
            button_frame,
            text="불러오기",
            command=lambda key=tab_key: self._load_channel_videos(tab=key),
        )
        load_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
        refresh_button = ttk.Button(
            button_frame,
            text="새로고침",
            command=lambda key=tab_key: self._load_channel_videos(tab=key, force_refresh=True),
        )
        refresh_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
        self.channel_load_buttons[tab_key] = load_button
        self.channel_refresh_buttons[tab_key] = refresh_button

        channel_hint = (
            f"채널 URL에서 {tab_label} 목록을 불러옵니다."
            if self.is_channel
            else "일반 플레이리스트 URL에서는 사용할 수 없습니다."
        )
        ttk.Label(parent, text=channel_hint, wraplength=310).pack(anchor=tk.W, pady=(10, 0))

        if not self.is_channel:
            load_button.configure(state=tk.DISABLED)
            refresh_button.configure(state=tk.DISABLED)
            for button in self.channel_sort_buttons:
                button.configure(state=tk.DISABLED)

    def _set_status(self, text: str):
        self.status_var.set(text)
        self.on_status(text)

    def _extract_initial(self):
        if self.is_channel:
            self._load_channel_videos(sort_mode="latest", tab="videos")
            self._load_channel_playlists()
            return

        self._set_status("플레이리스트 탐색 중...")
        def run():
            downloader = self.downloader_factory()
            videos = downloader.extract_playlist_items(self.url)
            self.root.after(0, lambda: self._show_videos(videos))

        threading.Thread(target=run, daemon=True).start()

    def _load_channel_playlists(self):
        def run():
            downloader = self.downloader_factory()
            playlists = downloader.extract_channel_playlists(self.url)
            self.root.after(0, lambda: self._show_playlists(playlists))

        threading.Thread(target=run, daemon=True).start()

    def _load_channel_videos(
        self,
        sort_mode: Optional[str] = None,
        force_refresh: bool = False,
        tab: Optional[str] = None,
    ):
        if not self.is_channel:
            self._set_status("채널 URL에서만 채널 탭을 불러올 수 있습니다.")
            return

        tab_key = tab or self._selected_source_key() or self.current_channel_tab
        if tab_key not in self.video_tab_labels:
            tab_key = self.current_channel_tab
        self.current_channel_tab = tab_key
        source_label = self.video_tab_labels.get(tab_key, "채널 영상")
        mode = sort_mode or self.channel_sort_var.get()
        self.channel_sort_var.set(mode)
        self._video_request_id += 1
        request_id = self._video_request_id
        labels = {
            "latest": "최신순",
            "popular": "인기순",
            "date": "날짜순",
        }
        suffix = "조회수 확인 때문에 시간이 걸릴 수 있습니다." if mode == "popular" else ""
        refresh_text = "새로고침" if force_refresh else "불러오기"
        self._set_status(
            f"{source_label} {refresh_text} 중... ({labels.get(mode, '최신순')}) {suffix}".strip()
        )

        def run():
            downloader = self.downloader_factory()
            videos = downloader.extract_channel_tab_videos(
                self.url,
                tab=tab_key,
                sort_mode=mode,
                force_refresh=force_refresh,
            )
            self.root.after(
                0,
                lambda: self._show_channel_tab_videos(tab_key, videos, request_id),
            )

        threading.Thread(target=run, daemon=True).start()

    def _show_channel_tab_videos(self, tab_key: str, videos: List[dict], request_id: int):
        if request_id != self._video_request_id:
            return
        self.channel_tab_videos[tab_key] = videos
        self.loaded_channel_tabs.add(tab_key)
        self._show_videos(videos, self.video_tab_labels.get(tab_key, "채널 영상"), request_id)

    def _show_playlists(self, playlists: List[dict]):
        self.model.set_playlists(playlists)
        self._refresh_playlist_tree()
        if not self.model.videos:
            self._set_status(f"{len(playlists)}개 재생목록 추출 완료")
        self.on_log(f"채널에서 {len(playlists)}개 재생목록 추출")

    def _on_source_tab_changed(self, event=None):
        tab_key = self._selected_source_key()
        if tab_key in self.video_tab_labels:
            self.current_channel_tab = tab_key
            videos = self.channel_tab_videos.get(tab_key) or []
            if tab_key in self.loaded_channel_tabs:
                self._show_videos(videos, self.video_tab_labels[tab_key])
            elif self.is_channel:
                self._load_channel_videos(tab=tab_key)
            else:
                self._set_status("일반 플레이리스트 URL에서는 채널 탭을 사용할 수 없습니다.")
            return

        if tab_key == "playlists":
            if self.model.playlists:
                self._set_status(f"{len(self.model.playlists)}개 재생목록 표시 중")
            return

        if tab_key == "posts":
            self._show_posts_placeholder()

    def _show_posts_placeholder(self):
        self._video_request_id += 1
        self.model.set_videos([])
        self._refresh_video_tree()
        self._set_status("게시물 탭은 현재 준비 중입니다.")

    def _show_videos(
        self,
        videos: List[dict],
        source_label: str = "플레이리스트",
        request_id: Optional[int] = None,
    ):
        if request_id is not None and request_id != self._video_request_id:
            return
        self.model.set_videos(videos)
        self._refresh_video_tree()
        self._set_status(f"{source_label} {len(videos)}개 추출 완료")
        self.on_log(f"{source_label}에서 {len(videos)}개 영상 추출")

    def _refresh_playlist_tree(self):
        self.playlist_tree.delete(*self.playlist_tree.get_children())
        for playlist in self.model.playlists:
            self.playlist_tree.insert("", tk.END, values=(
                playlist.get("title", "")[:45],
                playlist.get("video_count") or "",
                playlist.get("channel", "")[:20],
            ))

    def _refresh_video_tree(self):
        self._hide_thumbnail_preview()
        self._row_thumbnail_images.clear()
        self._video_index_by_item.clear()
        self.video_tree.delete(*self.video_tree.get_children())
        for row_index, video in enumerate(self.model.videos):
            item_id = f"video-{row_index}"
            self._video_index_by_item[item_id] = row_index
            self.video_tree.insert("", tk.END, iid=item_id, text="", values=(
                video.get("index") or "",
                video.get("title", "")[:55],
                video.get("view_count_text", ""),
                video.get("duration", ""),
            ))
        self._schedule_visible_thumbnail_loads()

    def _load_selected_playlist(self):
        selection = self.playlist_tree.selection()
        if not selection:
            return
        idx = self.playlist_tree.index(selection[0])
        if idx >= len(self.model.playlists):
            return
        playlist = self.model.playlists[idx]
        self.source_notebook.select(self.playlist_frame)
        self._video_request_id += 1
        request_id = self._video_request_id
        self._set_status("재생목록 영상 추출 중...")

        def run():
            downloader = self.downloader_factory()
            videos = downloader.extract_playlist_items(playlist.get("url", ""))
            self.root.after(
                0,
                lambda: self._show_videos(videos, playlist.get("title", "재생목록"), request_id),
            )

        threading.Thread(target=run, daemon=True).start()

    def _sort_videos(self, column: str):
        self.model.sort_videos(column)
        if self._selected_source_key() in self.video_tab_labels:
            self.channel_tab_videos[self.current_channel_tab] = list(self.model.videos)
        self._refresh_video_tree()

    def _set_video_scroll(self, *args):
        self.video_scroll.set(*args)
        self._schedule_visible_thumbnail_loads()

    def _scroll_video_tree(self, *args):
        self.video_tree.yview(*args)
        self._schedule_visible_thumbnail_loads()

    def _schedule_visible_thumbnail_loads(self):
        if Image is None or ImageTk is None:
            return
        if self._visible_thumbnail_after_id is not None:
            try:
                self.root.after_cancel(self._visible_thumbnail_after_id)
            except Exception:
                pass
        self._visible_thumbnail_after_id = self.root.after(80, self._load_visible_video_thumbnails)

    def _load_visible_video_thumbnails(self):
        self._visible_thumbnail_after_id = None
        loaded = 0
        for item_id in self.video_tree.get_children():
            if loaded >= 40:
                break
            if not self.video_tree.bbox(item_id, "#0"):
                continue
            if item_id in self._row_thumbnail_images:
                continue
            row_index = self._video_index_by_item.get(item_id)
            if row_index is None:
                continue
            thumbnail_url = self.model.thumbnail_for_video(row_index)
            if not thumbnail_url:
                continue
            self._load_row_thumbnail(item_id, thumbnail_url)
            loaded += 1

    def _load_row_thumbnail(self, item_id: str, thumbnail_url: str):
        def apply_photo(photo):
            if not self.video_tree.exists(item_id):
                return
            self._row_thumbnail_images[item_id] = photo
            self.video_tree.item(item_id, image=photo, text="")

        self._load_thumbnail_photo(thumbnail_url, LIST_THUMBNAIL_SIZE, apply_photo)

    def _on_video_hover(self, event):
        self._schedule_visible_thumbnail_loads()
        if self.video_tree.identify_column(event.x) != "#0":
            self._hide_thumbnail_preview()
            return
        item_id = self.video_tree.identify_row(event.y)
        if not item_id:
            self._hide_thumbnail_preview()
            return
        row_index = self._video_index_by_item.get(item_id)
        if row_index is None:
            self._hide_thumbnail_preview()
            return
        thumbnail_url = self.model.thumbnail_for_video(row_index)
        if not thumbnail_url:
            self._hide_thumbnail_preview()
            return
        self._show_thumbnail_preview(thumbnail_url, event.x_root, event.y_root)

    def _show_thumbnail_preview(self, thumbnail_url: str, x_root: int, y_root: int):
        key = (thumbnail_url, HOVER_THUMBNAIL_SIZE)
        if key in self._thumbnail_cache:
            self._display_thumbnail_preview(thumbnail_url, self._thumbnail_cache[key], x_root, y_root)
            return

        self._ensure_thumbnail_preview()
        self._hover_preview_label.configure(text="썸네일 불러오는 중...", image="")
        self._move_thumbnail_preview(x_root, y_root)
        self._hover_preview_url = thumbnail_url

        def apply_photo(photo):
            if self._hover_preview_url != thumbnail_url:
                return
            self._display_thumbnail_preview(thumbnail_url, photo, x_root, y_root)

        self._load_thumbnail_photo(thumbnail_url, HOVER_THUMBNAIL_SIZE, apply_photo)

    def _ensure_thumbnail_preview(self):
        if self._hover_preview is not None and self._hover_preview.winfo_exists():
            self._hover_preview.deiconify()
            return
        self._hover_preview = tk.Toplevel(self.dialog)
        self._hover_preview.overrideredirect(True)
        self._hover_preview.transient(self.dialog)
        self._hover_preview_label = ttk.Label(
            self._hover_preview,
            padding=4,
            relief=tk.SOLID,
            borderwidth=1,
            anchor=tk.CENTER,
        )
        self._hover_preview_label.pack()

    def _display_thumbnail_preview(self, thumbnail_url: str, photo, x_root: int, y_root: int):
        self._ensure_thumbnail_preview()
        self._hover_preview.deiconify()
        self._hover_preview_url = thumbnail_url
        self._hover_preview_image = photo
        self._hover_preview_label.configure(image=photo, text="")
        self._move_thumbnail_preview(x_root, y_root)

    def _move_thumbnail_preview(self, x_root: int, y_root: int):
        if self._hover_preview is None:
            return
        self._hover_preview.geometry(f"+{x_root + 16}+{y_root + 16}")

    def _hide_thumbnail_preview(self):
        self._hover_preview_url = ""
        self._hover_preview_image = None
        if self._hover_preview is not None and self._hover_preview.winfo_exists():
            self._hover_preview.withdraw()

    def _load_thumbnail_photo(self, url: str, size: tuple[int, int], on_ready: Callable):
        if Image is None or ImageTk is None:
            return

        key = (url, size)
        if key in self._thumbnail_cache:
            on_ready(self._thumbnail_cache[key])
            return

        if key in self._thumbnail_loads:
            self._thumbnail_loads[key].append(on_ready)
            return

        self._thumbnail_loads[key] = [on_ready]

        def run():
            try:
                data = read_thumbnail_bytes(url)
                image = Image.open(BytesIO(data)).convert("RGB")
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                image.thumbnail(size, resample)
                self.root.after(0, lambda: self._finish_thumbnail_load(key, image))
            except Exception:
                self.root.after(0, lambda: self._thumbnail_loads.pop(key, None))

        threading.Thread(target=run, daemon=True).start()

    def _finish_thumbnail_load(self, key, image):
        callbacks = self._thumbnail_loads.pop(key, [])
        if not callbacks:
            return
        photo = ImageTk.PhotoImage(image)
        self._thumbnail_cache[key] = photo
        for callback in callbacks:
            callback(photo)

    def _selected_video_indices(self) -> List[int]:
        return [self.video_tree.index(item_id) for item_id in self.video_tree.selection()]

    def _build_download_items(self, indices: List[int]) -> List[DLItem]:
        return self.model.to_download_items(
            indices,
            self.auto_subtitle,
            self.auto_scene,
            task_mode=self._selected_task_mode(),
            subtitle_source=self._selected_subtitle_source(),
            subtitle_language=self._selected_subtitle_language(),
            subtitle_formats=self._selected_subtitle_formats(),
            subtitle_fallback_ai=self.subtitle_fallback_ai_var.get(),
        )

    def _add_selected_videos(self):
        items = self._build_download_items(self._selected_video_indices())
        self._add_items(items)

    def _add_all_videos(self):
        items = self._build_download_items(list(range(len(self.model.videos))))
        self._add_items(items)

    def _add_items(self, items: List[DLItem]):
        if not items:
            messagebox.showinfo("알림", "추가할 영상이 없습니다.")
            return
        self.on_add_items(items)
        self._set_status(f"{len(items)}개 항목 대기열 추가")
        self.on_log(f"{len(items)}개 항목 대기열에 추가")
