#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUI 애플리케이션 모듈 v5.1
리팩토링: 탭별 모듈 분리, 스레드 안전성 강화
"""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import List, Optional

from config import Config, Status, DLItem, TRItem, SearchResult
from utils import (json_load, json_save, play_sound, open_location, open_file,
                   is_playlist_url, get_system_theme, sanitize_filename)
from dependencies import deps
from downloader import Downloader
from transcriber import Transcriber
from cloud_uploader import CloudUploader
from scene_extractor import (SceneExtractionError, SceneExtractor,
                             copy_candidates)
from error_log_reader import read_error_logs, format_error_logs_for_clipboard
from logging_config import get_logger

logger = get_logger(__name__)

from gui.theme import apply_theme
from gui.download_tab import create_download_tab
from gui.search_tab import create_search_tab
from gui.transcribe_tab import create_transcribe_tab
from gui.frame_extract_tab import create_frame_extract_tab
from gui.settings_tab import create_settings_tab
from gui.scrape_tab import create_scrape_tab
from gui.dialogs import (show_speaker_edit_dialog,
                          show_global_speaker_edit_dialog,
                          show_dropbox_auth_dialog)


class App:
    """메인 애플리케이션"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"{Config.APP_NAME} v{Config.APP_VERSION}")
        self.root.geometry("1050x800")
        self.root.minsize(900, 650)

        # 설정 로드
        defaults = self._default_settings()
        loaded_settings = json_load(Config.CONFIG_FILE, defaults.copy())
        self.settings = {**defaults, **(loaded_settings or {})}

        # Migrate old whisper model names to new presets
        from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
        if self.settings.get('whisper_model') not in WHISPER_MODELS:
            old = self.settings.get('whisper_model', '')
            self.settings['whisper_model'] = DEFAULT_WHISPER_MODEL
            logger.info("Migrated whisper_model '{}' → '{}'", old, DEFAULT_WHISPER_MODEL)

        # 테마 적용
        self.current_theme = self.settings.get('theme', 'system')
        apply_theme(self.root, self.current_theme)

        # 대기열
        self.dl_queue: List[DLItem] = []
        self.tr_queue: List[TRItem] = []

        # 워커
        self.downloader = None
        self.transcriber = None
        self.scene_extractor = None
        self.cloud_uploader = CloudUploader(
            on_log=self._log,
            on_progress=self._update_progress,
            on_status=self._update_status
        )

        # 상태
        self.is_downloading = False
        self.is_transcribing = False
        self.is_scene_extracting = False
        self._scene_popup_images = []
        self.error_log_entries = []

        # 드래그앤드롭
        self.dnd_enabled = False
        self._setup_dnd()

        # UI 생성 (탭 모듈 위임)
        self._create_ui()

        # 저장된 대기열 로드
        self._load_queue()

        # 자동 저장 바인딩
        self._bind_auto_save()

        # 종료 핸들러
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _default_settings(self) -> dict:
        return {
            'save_path': str(Path.home() / "Downloads"),
            'cookie_path': '',
            'quality': '1080p',
            'skip_existing': True,
            'auto_subtitle': False,
            'whisper_model': 'large-v3-turbo',
            'language': 'auto',
            'output_formats': ['SRT'],
            'include_timestamp': True,
            'diarization': False,
            'translation': False,
            'trans_target': 'en',
            'hf_token': '',
            'theme': 'system',
            'cloud_service': '없음',
            'auto_upload': False,
            'auto_scene_extract': False,
            'auto_scene_after_transcribe': False,
            'scene_save_path': str(Path.home() / "Downloads" / "scene_images"),
            'scene_extract_mode': '전체 장면'
        }

    def _setup_dnd(self):
        if deps.has_tkdnd:
            try:
                # Add tkinterdnd2's bundled tkdnd to Tcl's search path
                import tkinterdnd2, platform
                tkdnd_dir = os.path.join(os.path.dirname(tkinterdnd2.__file__), 'tkdnd')
                arch = 'osx-arm64' if platform.machine() == 'arm64' else 'osx-x64'
                tkdnd_platform = os.path.join(tkdnd_dir, arch)
                if os.path.isdir(tkdnd_platform):
                    self.root.tk.eval(f'lappend auto_path {{{tkdnd_platform}}}')
                self.root.tk.eval('package require tkdnd')
                self.dnd_enabled = True
                logger.info("DnD setup: enabled")
                # macOS fix: modern macOS sends NSPasteboardTypeFileURL but
                # tkdnd_macosx.tcl only maps NSFilenamesPboardType and
                # public.file-url. Add the missing type mapping.
                if self.root.tk.call('tk', 'windowingsystem') == 'aqua':
                    self.root.tk.eval(
                        'dict set ::tkdnd::generic::_platform2tkdnd'
                        ' NSPasteboardTypeFileURL DND_Files'
                    )
                    self.root.tk.eval(
                        'dict lappend ::tkdnd::generic::_tkdnd2platform'
                        ' DND_Files NSPasteboardTypeFileURL'
                    )
                    logger.info("DnD macOS fix: NSPasteboardTypeFileURL mapping added")
            except Exception as e:
                logger.warning("DnD setup failed: {}", e)
        else:
            logger.info("DnD setup: skipped (tkinterdnd2 not available)")

    def _create_drop_zone(self, parent, icon, text, subtext, dnd_type, drop_callback):
        """시각적 드롭 영역 생성"""
        colors = Config.COLORS
        normal_bg = colors.get('frame_bg', '#f0f0f0')
        normal_fg = colors.get('muted', '#999999')
        hover_bg = '#dceeff' if self.current_theme != 'dark' else '#1a3a5c'
        hover_fg = colors.get('info', '#0066cc')
        border_color = colors.get('muted', '#cccccc')
        hover_border = colors.get('info', '#0066cc')

        border_frame = tk.Frame(parent, bg=border_color, padx=2, pady=2)
        zone = tk.Frame(border_frame, bg=normal_bg)
        zone.pack(fill=tk.BOTH, expand=True)

        icon_label = tk.Label(zone, text=icon, font=('', 22), bg=normal_bg, fg=normal_fg)
        icon_label.pack(pady=(12, 2))
        text_label = tk.Label(zone, text=text, font=('', 12, 'bold'), bg=normal_bg, fg=normal_fg)
        text_label.pack()
        sub_label = tk.Label(zone, text=subtext, font=('', 9), bg=normal_bg, fg=normal_fg)
        sub_label.pack(pady=(0, 10))

        for widget in [zone, icon_label, text_label, sub_label]:
            widget.drop_target_register(dnd_type)

        def _on_enter(event):
            try:
                border_frame.configure(bg=hover_border)
                for w in [zone, icon_label, text_label, sub_label]:
                    w.configure(bg=hover_bg)
                text_label.configure(fg=hover_fg)
                icon_label.configure(fg=hover_fg)
            except Exception as e:
                logger.error("DnD enter visual error: {}", e)
            return event.action or 'copy'

        def _on_leave(event):
            try:
                border_frame.configure(bg=border_color)
                for w in [zone, icon_label, text_label, sub_label]:
                    w.configure(bg=normal_bg)
                text_label.configure(fg=normal_fg)
                icon_label.configure(fg=normal_fg)
            except Exception as e:
                logger.error("DnD leave visual error: {}", e)

        def _on_position(event):
            return event.action or 'copy'

        def _on_drop(event):
            _on_leave(event)
            try:
                drop_callback(event)
            except Exception as e:
                logger.error("DnD drop callback error: {}", e)
            return event.action or 'copy'

        for widget in [zone, icon_label, text_label, sub_label]:
            widget.dnd_bind('<<DropEnter>>', _on_enter)
            widget.dnd_bind('<<DropLeave>>', _on_leave)
            widget.dnd_bind('<<DropPosition>>', _on_position)
            widget.dnd_bind('<<Drop>>', _on_drop)

        return border_frame

    def _register_dnd_target(self, widget, dnd_type, drop_callback):
        widget.drop_target_register(dnd_type)

        def _on_enter(event):
            return event.action or 'copy'
        def _on_position(event):
            return event.action or 'copy'
        def _wrapped_drop(event):
            try:
                drop_callback(event)
            except Exception as e:
                logger.error("DnD drop callback error: {}", e)
            return event.action or 'copy'

        widget.dnd_bind('<<DropEnter>>', _on_enter)
        widget.dnd_bind('<<DropPosition>>', _on_position)
        widget.dnd_bind('<<Drop>>', _wrapped_drop)

    def _bind_auto_save(self):
        for var in [self.dl_auto_subtitle, self.dl_auto_scene,
                    self.dl_skip_existing, self.tr_auto_scene,
                    self.tr_timestamp, self.tr_diarization,
                    self.tr_translation, self.auto_upload]:
            var.trace_add('write', self._auto_save_settings)

        for var in self.tr_formats.values():
            var.trace_add('write', self._auto_save_settings)

        def on_combo_change(event):
            event.widget.selection_clear()
            self._auto_save_settings()

        for combo in [self.dl_quality, self.tr_model, self.tr_lang,
                      self.tr_trans_target, self.scene_extract_mode,
                      self.cloud_service]:
            combo.bind('<<ComboboxSelected>>', on_combo_change)

    def _create_ui(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        create_download_tab(self)
        create_search_tab(self)
        create_transcribe_tab(self)
        create_frame_extract_tab(self)
        create_settings_tab(self)
        create_scrape_tab(self)

        self._bind_global_keys()

        self._create_statusbar()

    def _create_statusbar(self):
        status_frame = ttk.Frame(self.root)
        status_frame.pack(fill=tk.X, side=tk.BOTTOM)

        self.status_label = ttk.Label(status_frame, text="준비", anchor=tk.W)
        self.status_label.pack(side=tk.LEFT, padx=10, pady=5)

        self.detail_label = ttk.Label(status_frame, text="", anchor=tk.E)
        self.detail_label.pack(side=tk.RIGHT, padx=10, pady=5)

    # ========== 이벤트 핸들러 ==========

    def _on_file_drop(self, event):
        logger.debug("Drop event received: data={}", repr(event.data))
        try:
            files = self.root.tk.splitlist(event.data)
        except Exception:
            # macOS sometimes gives space-separated paths with braces
            raw = event.data.strip()
            if raw.startswith('{') and raw.endswith('}'):
                raw = raw[1:-1]
            files = [raw] if raw else []
        logger.debug("Parsed drop files: {}", files)
        added = 0
        skipped = 0
        for filepath in files:
            filepath = filepath.strip()
            if not filepath:
                continue
            if os.path.isfile(filepath):
                ext = os.path.splitext(filepath)[1].lower()
                if ext in Config.SUPPORTED_EXT:
                    self._add_to_tr_queue(filepath)
                    added += 1
                else:
                    skipped += 1
                    logger.debug("Skipped unsupported file: {} (ext={})", filepath, ext)
            elif os.path.isdir(filepath):
                for filename in sorted(os.listdir(filepath)):
                    fext = os.path.splitext(filename)[1].lower()
                    if fext in Config.SUPPORTED_EXT:
                        self._add_to_tr_queue(os.path.join(filepath, filename))
                        added += 1
            else:
                logger.debug("Drop path not found: {}", filepath)
        if added > 0:
            self._log(f"드래그앤드롭으로 {added}개 파일 추가")
            self._update_status(f"{added}개 파일 추가됨")
        elif skipped > 0:
            self._log(f"지원하지 않는 파일 형식입니다 ({skipped}개)")
        else:
            self._log("드래그앤드롭: 추가할 파일이 없습니다")

    def _change_theme(self):
        self.current_theme = self.theme_var.get()
        apply_theme(self.root, self.current_theme)
        messagebox.showinfo("테마 변경", "테마가 변경되었습니다.\n일부 변경사항은 앱 재시작 후 적용됩니다.")

    def _bind_global_keys(self):
        """모든 탭에 공통 단축키 바인딩"""
        self.root.bind_all('<Return>', self._on_global_enter)
        self.root.bind_all('<Escape>', self._on_global_escape)
        self.root.bind_all('<Delete>', self._on_global_delete)
        self.root.bind_all('<BackSpace>', self._on_global_delete)

    def _current_tab_index(self) -> int:
        try:
            return self.notebook.index(self.notebook.select())
        except Exception:
            return -1

    def _on_global_enter(self, event):
        widget = event.widget
        if isinstance(widget, (ttk.Entry, tk.Entry, ttk.Combobox)):
            return
        if isinstance(widget, ttk.Treeview):
            return
        tab = self._current_tab_index()
        if tab == 0:
            self._start_download()
        elif tab == 1:
            self._add_search_to_queue()
        elif tab == 2:
            self._start_transcribe()
        elif tab == 3:
            self._start_scene_extract()

    def _on_global_escape(self, event):
        tab = self._current_tab_index()
        if tab == 0:
            self._stop_download()
        elif tab == 2:
            self._stop_transcribe()
        elif tab == 3:
            self._cancel_scene_extract()

    def _on_global_delete(self, event):
        widget = event.widget
        if isinstance(widget, (ttk.Entry, tk.Entry)):
            return
        tab = self._current_tab_index()
        if tab == 0:
            self._on_dl_tree_delete()
        elif tab == 2:
            self._on_tr_tree_delete()

    def _on_tr_tree_delete(self, event=None):
        """자막 대기열 선택 항목 삭제 (Delete/BackSpace 키)"""
        selection = self.tr_tree.selection()
        if not selection:
            return
        count = len(selection)
        if messagebox.askyesno("삭제 확인", f"선택한 {count}개 항목을 삭제하시겠습니까?"):
            self._remove_selected_tr()

    def _on_dl_tree_delete(self, event=None):
        """다운로드 대기열 선택 항목 삭제 (Delete/BackSpace 키)"""
        selection = self.dl_tree.selection()
        if not selection:
            return
        count = len(selection)
        if messagebox.askyesno("삭제 확인", f"선택한 {count}개 항목을 삭제하시겠습니까?"):
            self._remove_selected_dl()

    # ========== 다운로드 기능 ==========

    def _add_to_dl_queue(self):
        url = self.dl_url_entry.get().strip()
        if not url:
            return
        if not (url.startswith('http://') or url.startswith('https://')):
            messagebox.showwarning("경고", "유효한 URL을 입력하세요.\n(http:// 또는 https://로 시작해야 합니다)")
            return

        item = DLItem(url=url)
        item.start_time = self.dl_start_time.get().strip() or None
        item.end_time = self.dl_end_time.get().strip() or None
        item.auto_subtitle = self.dl_auto_subtitle.get()
        item.auto_scene_extract = self.dl_auto_scene.get()

        self.dl_queue.append(item)
        self._update_dl_tree()

        self.dl_url_entry.delete(0, tk.END)
        self.dl_start_time.delete(0, tk.END)
        self.dl_end_time.delete(0, tk.END)

        self._log(f"대기열 추가: {url[:50]}")

    def _extract_playlist(self):
        url = self.dl_url_entry.get().strip()
        if not url:
            messagebox.showwarning("경고", "URL을 입력하세요.")
            return

        self._update_status("플레이리스트 추출 중...")
        auto_subtitle = self.dl_auto_subtitle.get()
        auto_scene = self.dl_auto_scene.get()

        def extract():
            downloader = Downloader(
                save_path=self.settings.get('save_path', ''),
                cookie_path=self.settings.get('cookie_path', ''),
                on_log=self._log
            )
            items = downloader.extract_playlist_items(url)
            if items:
                new_items = []
                for item_data in items:
                    item = DLItem(url=item_data['url'], title=item_data['title'])
                    item.auto_subtitle = auto_subtitle
                    item.auto_scene_extract = auto_scene
                    item.is_playlist = True
                    item.playlist_index = item_data['index']
                    new_items.append(item)

                count = len(new_items)
                def add_items():
                    self.dl_queue.extend(new_items)
                    self._update_dl_tree()
                    self._update_status(f"{count}개 영상 추출 완료")
                self.root.after(0, add_items)
                self._log(f"플레이리스트에서 {count}개 영상 추출")
            else:
                self.root.after(0, lambda: self._update_status("추출 실패"))

        threading.Thread(target=extract, daemon=True).start()

    def _start_download(self):
        # Reset CANCELLED/FAILED items so Enter can restart after Esc stop
        for item in self.dl_queue:
            if item.status in (Status.CANCELLED, Status.FAILED):
                item.status = Status.PENDING
        self._update_dl_tree()
        pending = [i for i in self.dl_queue if i.status == Status.PENDING]
        if not pending:
            messagebox.showinfo("알림", "다운로드할 항목이 없습니다.")
            return
        if self.is_downloading:
            return

        self.is_downloading = True
        self.downloader = Downloader(
            save_path=self.settings.get('save_path', ''),
            cookie_path=self.settings.get('cookie_path', ''),
            on_log=self._log,
            on_progress=self._update_progress,
            on_status=self._update_status,
            on_complete=self._on_download_complete,
            on_item_progress=self._on_item_progress,
            on_queue_update=lambda: self.root.after(0, self._update_dl_tree)
        )

        quality = self.dl_quality.get()
        skip_existing = self.dl_skip_existing.get()
        auto_subtitle = self.dl_auto_subtitle.get()
        auto_scene = self.dl_auto_scene.get()
        for item in pending:
            item.auto_subtitle = auto_subtitle
            item.auto_scene_extract = auto_scene

        def run():
            self.downloader.download_queue(
                self.dl_queue, quality, skip_existing,
                auto_subtitle_callback=self._auto_add_to_transcribe if auto_subtitle else None,
                auto_scene_callback=self._auto_extract_scenes_from_downloads if auto_scene else None
            )

        threading.Thread(target=run, daemon=True).start()

    def _stop_download(self):
        if self.downloader:
            self.downloader.cancel()
        self.is_downloading = False
        for item in self.dl_queue:
            if item.status in (Status.CANCELLED, Status.DOWNLOADING):
                item.status = Status.PENDING
                item.progress = 0
        self._update_dl_tree()
        self._update_status("중지됨 — ▶ 시작 또는 Enter로 재개")

    def _on_download_complete(self, ok: int, fail: int):
        def _complete_on_main():
            self.is_downloading = False
            self._update_status(f"완료: 성공 {ok}, 실패 {fail}")
            self._update_dl_tree()
            play_sound('ok' if fail == 0 else 'err')
        self.root.after(0, _complete_on_main)

    def _auto_add_to_transcribe(self, completed_items: List[DLItem]):
        new_items = []
        for item in completed_items:
            if item.output and os.path.exists(item.output):
                tr_item = TRItem(filepath=item.output)
                tr_item.source_url = item.url
                tr_item.auto_scene_extract = (
                    self.tr_auto_scene.get() and not item.auto_scene_extract
                )
                new_items.append(tr_item)

        def _add_on_main_thread():
            self.tr_queue.extend(new_items)
            self._update_tr_tree()
            self._log(f"자막 생성 대기열에 {len(new_items)}개 추가됨")
            if not self.is_transcribing:
                self.root.after(1000, self._start_transcribe)
        self.root.after(0, _add_on_main_thread)

    # ========== 검색 기능 ==========

    def _do_search(self):
        query = self.search_entry.get().strip()
        if not query:
            return
        self._update_status(f"검색 중: {query}")
        youtube_api_key = self.settings.get('youtube_api_key', '')

        def search():
            downloader = Downloader(
                save_path=self.settings.get('save_path', ''),
                youtube_api_key=youtube_api_key,
                on_log=self._log
            )
            results = downloader.search_youtube(query, Config.SEARCH_RESULTS_LIMIT)
            def update_results():
                self.search_results = results
                self._update_search_tree()
                self._update_status(f"{len(results)}개 결과")
            self.root.after(0, update_results)

        threading.Thread(target=search, daemon=True).start()

    def _update_search_tree(self):
        for item in self.search_tree.get_children():
            self.search_tree.delete(item)
        for result in self.search_results:
            self.search_tree.insert('', tk.END, values=(
                result.title[:55], result.channel[:15],
                result.upload_date, result.duration, result.view_count
            ))

    def _sort_search(self, column: str, reverse: Optional[bool] = None):
        if not self.search_results:
            return
        if reverse is None:
            if self.search_sort_column == column:
                self.search_sort_reverse = not self.search_sort_reverse
            else:
                self.search_sort_reverse = False
        else:
            self.search_sort_reverse = reverse
        self.search_sort_column = column

        def sort_key(item):
            if column == 'title':
                return item.title.lower()
            elif column == 'channel':
                return item.channel.lower()
            elif column == 'upload_date':
                return item.upload_timestamp
            elif column == 'duration':
                try:
                    parts = item.duration.split(':')
                    if len(parts) == 3:
                        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
                    elif len(parts) == 2:
                        return int(parts[0]) * 60 + int(parts[1])
                    return 0
                except Exception:
                    return 0
            elif column == 'views':
                try:
                    view_str = item.view_count.replace(',', '')
                    if 'M' in view_str:
                        return float(view_str.replace('M', '')) * 1000000
                    elif 'K' in view_str:
                        return float(view_str.replace('K', '')) * 1000
                    return float(view_str) if view_str else 0
                except Exception:
                    return 0
            return 0

        self.search_results.sort(key=sort_key, reverse=self.search_sort_reverse)
        self._update_search_tree()

    def _add_search_to_queue(self):
        selection = self.search_tree.selection()
        if not selection:
            return
        for sel in selection:
            idx = self.search_tree.index(sel)
            if idx < len(self.search_results):
                result = self.search_results[idx]
                item = DLItem(url=result.url, title=result.title)
                item.auto_subtitle = self.dl_auto_subtitle.get()
                item.auto_scene_extract = self.dl_auto_scene.get()
                self.dl_queue.append(item)
        self._update_dl_tree()
        self._log(f"검색 결과 {len(selection)}개 대기열에 추가")

    def _add_all_search_to_queue(self):
        for result in self.search_results:
            item = DLItem(url=result.url, title=result.title)
            item.auto_subtitle = self.dl_auto_subtitle.get()
            item.auto_scene_extract = self.dl_auto_scene.get()
            self.dl_queue.append(item)
        self._update_dl_tree()
        self._log(f"검색 결과 {len(self.search_results)}개 전체 대기열에 추가")

    # ========== 자막 생성 기능 ==========

    def _add_url_to_tr_queue(self, event=None):
        """YouTube URL에서 오디오를 다운로드하여 자막 대기열에 추가"""
        url = self.tr_url_entry.get().strip()
        if not url:
            return
        if not (url.startswith('http://') or url.startswith('https://')):
            messagebox.showwarning("경고", "유효한 URL을 입력하세요.")
            return

        # 저장 경로 선택 다이얼로그
        default_dir = self.settings.get('save_path', str(Path.home() / "Downloads"))
        save_dir = filedialog.askdirectory(
            title="자막 및 오디오 저장 위치 선택",
            initialdir=default_dir
        )
        if not save_dir:
            return

        keep_audio = self.tr_keep_audio.get()
        cookie_path = self.settings.get('cookie_path', '')

        self.tr_url_entry.delete(0, tk.END)
        self.tr_url_status.configure(text="오디오 다운로드 중...", foreground="blue")

        def download_and_add():
            transcriber = Transcriber(
                save_path=save_dir,
                on_log=self._log,
                on_status=self._update_status
            )
            audio_path = transcriber.download_audio_from_url(url, save_dir, cookie_path)

            def add_on_main():
                if audio_path and os.path.exists(audio_path):
                    item = TRItem(filepath=audio_path)
                    item.source_url = url
                    item.temp_file = not keep_audio
                    item.auto_scene_extract = self.tr_auto_scene.get()
                    self.tr_queue.append(item)
                    self._update_tr_tree()
                    self.tr_url_status.configure(
                        text=f"추가됨: {os.path.basename(audio_path)[:40]}",
                        foreground="green"
                    )
                    self._log(f"URL → 자막 대기열 추가: {os.path.basename(audio_path)}")
                    # 자동으로 자막 생성 시작
                    if not self.is_transcribing:
                        self.root.after(500, self._start_transcribe)
                else:
                    self.tr_url_status.configure(text="다운로드 실패", foreground="red")

            self.root.after(0, add_on_main)

        threading.Thread(target=download_and_add, daemon=True).start()

    def _select_tr_files(self):
        filetypes = [
            ("미디어 파일", " ".join(f"*{ext}" for ext in Config.SUPPORTED_EXT)),
            ("모든 파일", "*.*")
        ]
        files = filedialog.askopenfilenames(filetypes=filetypes)
        for filepath in files:
            self._add_to_tr_queue(filepath)

    def _select_tr_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            for filename in os.listdir(folder):
                ext = os.path.splitext(filename)[1].lower()
                if ext in Config.SUPPORTED_EXT:
                    self._add_to_tr_queue(os.path.join(folder, filename))

    def _add_to_tr_queue(self, filepath: str):
        if any(i.filepath == filepath for i in self.tr_queue):
            return
        item = TRItem(filepath=filepath)
        item.auto_scene_extract = self.tr_auto_scene.get()
        self.tr_queue.append(item)
        self._update_tr_tree()

    def _add_to_tr_queue_btn(self):
        self._select_tr_files()

    def _start_transcribe(self):
        # Reset CANCELLED/FAILED items so Enter can restart after Esc stop
        for item in self.tr_queue:
            if item.status in (Status.CANCELLED, Status.FAILED):
                item.status = Status.PENDING
        self._update_tr_tree()
        pending = [i for i in self.tr_queue if i.status == Status.PENDING]
        if not pending:
            messagebox.showinfo("알림", "변환할 항목이 없습니다.")
            return
        if self.is_transcribing:
            return

        self.is_transcribing = True

        formats = [fmt for fmt, var in self.tr_formats.items() if var.get()]
        if not formats:
            formats = ['SRT']

        lang_text = self.tr_lang.get()
        lang = 'auto'
        for k, v in Config.WHISPER_LANGS.items():
            if f"({k})" in lang_text:
                lang = k
                break

        self.transcriber = Transcriber(
            save_path=self.settings.get('save_path', ''),
            hf_token=self.settings.get('hf_token', ''),
            on_log=self._log,
            on_progress=self._update_progress,
            on_status=self._update_status,
            on_detail=self._update_detail,
            on_preview=self._update_preview,
            on_segments=self._update_segments,
            on_complete=self._on_transcribe_complete,
            on_queue_update=lambda: self.root.after(0, self._update_tr_tree),
            on_item_progress=self._on_item_progress,
            on_speakers_detected=self._on_speakers_detected
        )

        # Convert displayed label to model key
        from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
        _tr_label = self.tr_model.get()
        model_name = DEFAULT_WHISPER_MODEL
        for _k, _p in WHISPER_MODELS.items():
            if _p["label"] == _tr_label:
                model_name = _k
                break
        inc_timestamp = self.tr_timestamp.get()
        do_diarization = self.tr_diarization.get()
        do_translation = self.tr_translation.get()
        trans_target = self.tr_trans_target.get()
        auto_upload = self.auto_upload.get()
        cloud_service = self.cloud_service.get()
        auto_scene = self.tr_auto_scene.get()
        for item in pending:
            item.auto_scene_extract = auto_scene

        def run():
            cloud_callback = None
            if auto_upload and cloud_service != '없음':
                cloud_callback = lambda items: self._upload_completed_files(items, cloud_service)
            self.transcriber.transcribe_queue(
                self.tr_queue, model_name=model_name, lang=lang,
                formats=formats, inc_timestamp=inc_timestamp,
                do_diarization=do_diarization, do_translation=do_translation,
                trans_target=trans_target, cloud_upload_callback=cloud_callback,
                scene_extract_callback=(
                    self._auto_extract_scenes_from_transcribes if auto_scene else None
                )
            )

        threading.Thread(target=run, daemon=True).start()

    def _stop_transcribe(self):
        if self.transcriber:
            self.transcriber.cancel()
        self.is_transcribing = False
        # 취소/진행중 항목을 대기 상태로 리셋 → 재시작 가능
        for item in self.tr_queue:
            if item.status in (Status.CANCELLED, Status.TRANSCRIBING,
                               Status.DIARIZING, Status.TRANSLATING):
                item.status = Status.PENDING
                item.progress = 0
        self._update_tr_tree()
        self._update_status("중지됨 — ▶ 시작 또는 Enter로 재개")

    def _unload_models(self):
        if self.transcriber:
            self.transcriber.unload_models()
        self._log("모델 언로드됨")
        self._update_status("모델 언로드됨")

    def _on_transcribe_complete(self, ok: int, fail: int, total_time: float):
        from utils import fmt_duration
        def _complete_on_main():
            self.is_transcribing = False
            self._update_status(f"완료: 성공 {ok}, 실패 {fail} ({fmt_duration(total_time)})")
            self._update_tr_tree()
            play_sound('ok' if fail == 0 else 'err')
        self.root.after(0, _complete_on_main)

    def _on_speakers_detected(self, item: TRItem, speakers: List[str]):
        def _update_on_main():
            if self.transcriber:
                for speaker in speakers:
                    if speaker in self.transcriber.global_speaker_map:
                        item.speaker_map[speaker] = self.transcriber.global_speaker_map[speaker]
        self.root.after(0, _update_on_main)

    def _edit_speaker_names(self):
        selection = self.tr_tree.selection()
        if not selection:
            if not self.transcriber:
                self.transcriber = Transcriber(
                    save_path=self.settings.get('save_path', ''),
                    on_log=self._log
                )
            show_global_speaker_edit_dialog(
                self.root, self.transcriber,
                on_save=lambda: self._log("전역 화자 이름 저장됨")
            )
            return

        idx = self.tr_tree.index(selection[0])
        if idx >= len(self.tr_queue):
            return
        item = self.tr_queue[idx]
        show_speaker_edit_dialog(self.root, item)

    # ========== 장면 이미지 추출 기능 ==========

    def _browse_scene_save_path(self):
        path = filedialog.askdirectory(
            title="장면 이미지 저장 폴더 선택",
            initialdir=self.settings.get('scene_save_path') or self.settings.get('save_path', '')
        )
        if path:
            self.scene_save_path.delete(0, tk.END)
            self.scene_save_path.insert(0, path)

    def _paste_scene_url(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if not text:
            return
        self.scene_url_entry.delete(0, tk.END)
        self.scene_url_entry.insert(0, text)
        self.scene_url_entry.focus_set()

    def _start_scene_extract(self):
        url = self.scene_url_entry.get().strip()
        if not url:
            messagebox.showwarning("경고", "유튜브 URL을 입력하세요.")
            return
        if not (url.startswith('http://') or url.startswith('https://')):
            messagebox.showwarning("경고", "유효한 URL을 입력하세요.")
            return
        self._start_scene_extraction_batch([{"url": url, "title": ""}])

    def _cancel_scene_extract(self):
        if self.scene_extractor:
            self.scene_extractor.cancel()
        self.is_scene_extracting = False
        if hasattr(self, 'scene_start_btn'):
            self.scene_start_btn.config(state=tk.NORMAL)
        if hasattr(self, 'scene_cancel_btn'):
            self.scene_cancel_btn.config(state=tk.DISABLED)
        if hasattr(self, 'scene_status_label'):
            self.scene_status_label.config(text="취소 요청됨")
        self._update_status("장면 이미지 추출 취소 요청됨")

    def _auto_extract_scenes_from_downloads(self, completed_items: List[DLItem]):
        sources = []
        for item in completed_items:
            if item.output and os.path.exists(item.output):
                sources.append({
                    "path": item.output,
                    "title": item.title,
                    "url": item.url,
                })
        if sources:
            self.root.after(0, lambda: self._start_scene_extraction_batch(sources))

    def _auto_extract_scenes_from_transcribes(self, completed_items: List[TRItem]):
        video_exts = {'.mp4', '.webm', '.mkv', '.avi', '.mov'}
        sources = []
        for item in completed_items:
            ext = os.path.splitext(item.filepath)[1].lower()
            if ext in video_exts and os.path.exists(item.filepath):
                sources.append({
                    "path": item.filepath,
                    "title": item.filename,
                    "url": item.source_url,
                })
            elif item.source_url:
                sources.append({
                    "url": item.source_url,
                    "title": item.filename,
                })
            else:
                self._log(f"장면 이미지 추출 건너뜀: 영상 원본 없음 ({item.filename})")
        if sources:
            self.root.after(0, lambda: self._start_scene_extraction_batch(sources))

    def _start_scene_extraction_batch(self, sources: List[dict]):
        if self.is_scene_extracting:
            messagebox.showinfo("알림", "이미 장면 이미지 추출이 진행 중입니다.")
            return

        scene_save_path = self.scene_save_path.get().strip() if hasattr(self, 'scene_save_path') else ''
        if scene_save_path:
            self.settings['scene_save_path'] = scene_save_path
        scene_mode = (
            self.scene_extract_mode.get()
            if hasattr(self, 'scene_extract_mode')
            else self.settings.get('scene_extract_mode', '전체 장면')
        )
        self.settings['scene_extract_mode'] = scene_mode
        slide_only = scene_mode == 'PPT 화면만'

        json_save(Config.CONFIG_FILE, self.settings)

        self.is_scene_extracting = True
        if hasattr(self, 'scene_start_btn'):
            self.scene_start_btn.config(state=tk.DISABLED)
        if hasattr(self, 'scene_cancel_btn'):
            self.scene_cancel_btn.config(state=tk.NORMAL)
        if hasattr(self, 'scene_progress'):
            self.scene_progress['value'] = 0
        if hasattr(self, 'scene_status_label'):
            self.scene_status_label.config(text="추출 중...")

        def run():
            results = []
            error_messages = []
            extractor = None
            try:
                extractor = SceneExtractor(
                    save_path=self.settings.get('scene_save_path', ''),
                    cookie_path=self.settings.get('cookie_path', ''),
                    on_log=self._log,
                    on_progress=self._update_scene_progress,
                    on_status=self._update_status,
                )
                self.scene_extractor = extractor
                for source in sources:
                    if extractor._cancel:
                        break
                    try:
                        if source.get("path"):
                            result = extractor.extract_from_file(
                                source["path"],
                                source=source.get("url") or source["path"],
                                title=source.get("title") or None,
                                slide_only=slide_only,
                            )
                        else:
                            result = extractor.extract_from_url(
                                source["url"],
                                slide_only=slide_only,
                            )
                        results.append(result)
                    except SceneExtractionError as e:
                        error_messages.append(str(e))

                def on_done():
                    self.is_scene_extracting = False
                    self.scene_extractor = None
                    if hasattr(self, 'scene_start_btn'):
                        self.scene_start_btn.config(state=tk.NORMAL)
                    if hasattr(self, 'scene_cancel_btn'):
                        self.scene_cancel_btn.config(state=tk.DISABLED)
                    if hasattr(self, 'scene_status_label'):
                        self.scene_status_label.config(text=f"{len(results)}개 영상 분석 완료")

                    candidates_count = sum(len(r.candidates) for r in results)
                    if candidates_count:
                        self._show_scene_selection_dialog(results)
                    else:
                        for result in results:
                            result.cleanup()
                        message = "\n".join(error_messages) if error_messages else "추출된 장면 이미지가 없습니다."
                        messagebox.showinfo("장면 이미지 추출", message)

                self.root.after(0, on_done)
            except Exception as e:
                def on_error():
                    self.is_scene_extracting = False
                    self.scene_extractor = None
                    if hasattr(self, 'scene_start_btn'):
                        self.scene_start_btn.config(state=tk.NORMAL)
                    if hasattr(self, 'scene_cancel_btn'):
                        self.scene_cancel_btn.config(state=tk.DISABLED)
                    messagebox.showerror("장면 이미지 추출 실패", str(e))
                self.root.after(0, on_error)

        threading.Thread(target=run, daemon=True).start()

    def _update_scene_progress(self, value: float):
        def update():
            if hasattr(self, 'scene_progress'):
                self.scene_progress['value'] = value
        self.root.after(0, update)

    def _scene_destination_dir(self, title: str) -> str:
        base_path = self.scene_save_path.get().strip() if hasattr(self, 'scene_save_path') else ''
        base_path = base_path or self.settings.get(
            'scene_save_path',
            str(Path.home() / "Downloads" / "scene_images")
        )
        folder_name = sanitize_filename(title) or "video"
        return os.path.join(base_path, folder_name)

    def _format_scene_timestamp(self, timestamp: float) -> str:
        total = int(timestamp)
        hours, rem = divmod(total, 3600)
        minutes, seconds = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def _show_scene_image_preview(self, candidate):
        preview = tk.Toplevel(self.root)
        preview.title(f"장면 이미지 크게 보기 - {self._format_scene_timestamp(candidate.timestamp)}")
        preview.geometry("1000x720")
        preview.transient(self.root)

        try:
            image = tk.PhotoImage(file=candidate.path)
            scale = max(1, (image.width() + 959) // 960, (image.height() + 639) // 640)
            if scale > 1:
                image = image.subsample(scale, scale)
            preview._scene_image = image
            ttk.Label(preview, image=image).pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        except tk.TclError:
            ttk.Label(preview, text="이미지를 불러올 수 없습니다.").pack(
                fill=tk.BOTH, expand=True, padx=12, pady=12
            )

        footer = ttk.Frame(preview)
        footer.pack(fill=tk.X, padx=12, pady=(0, 12))
        ttk.Label(
            footer,
            text=f"{candidate.index:03d} | {self._format_scene_timestamp(candidate.timestamp)}",
        ).pack(side=tk.LEFT)
        ttk.Button(footer, text="닫기", command=preview.destroy).pack(side=tk.RIGHT)

    def _show_scene_selection_dialog(self, results):
        dialog = tk.Toplevel(self.root)
        dialog.title("추출된 장면 이미지")
        dialog.geometry("1100x760")
        dialog.transient(self.root)

        header = ttk.Label(
            dialog,
            text="이런 이미지들을 추출했습니다. 가져올 이미지를 선택하세요.",
            font=("", 13, "bold"),
        )
        header.pack(fill=tk.X, padx=12, pady=(12, 4))

        count = sum(len(result.candidates) for result in results)
        ttk.Label(dialog, text=f"후보 이미지 {count}개").pack(fill=tk.X, padx=12, pady=(0, 8))

        content = ttk.Frame(dialog)
        content.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        canvas = tk.Canvas(content, bg=Config.COLORS['frame_bg'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(content, orient=tk.VERTICAL, command=canvas.yview)
        body = ttk.Frame(canvas)
        window = canvas.create_window((0, 0), window=body, anchor="nw")

        def on_configure(event):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas_configure(event):
            canvas.itemconfigure(window, width=event.width)

        body.bind("<Configure>", on_configure)
        canvas.bind("<Configure>", on_canvas_configure)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(12, 0), pady=4)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 12), pady=4)

        def on_mousewheel(event):
            if getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")
            else:
                delta = getattr(event, "delta", 0)
                if delta:
                    canvas.yview_scroll(-1 if delta > 0 else 1, "units")
            return "break"

        def bind_mousewheel(event=None):
            canvas.bind_all("<MouseWheel>", on_mousewheel)
            canvas.bind_all("<Button-4>", on_mousewheel)
            canvas.bind_all("<Button-5>", on_mousewheel)

        def unbind_mousewheel(event=None):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", bind_mousewheel)
        body.bind("<Enter>", bind_mousewheel)
        canvas.bind("<Leave>", unbind_mousewheel)
        dialog.bind("<Destroy>", unbind_mousewheel, add="+")

        selections = []
        self._scene_popup_images = []
        columns_per_row = 3

        for result in results:
            section = ttk.LabelFrame(body, text=result.title or "video", padding=8)
            section.pack(fill=tk.X, padx=4, pady=6)

            grid = ttk.Frame(section)
            grid.pack(fill=tk.X)
            for idx, candidate in enumerate(result.candidates):
                var = tk.BooleanVar(value=True)
                card = ttk.Frame(grid)
                card.grid(row=idx // columns_per_row, column=idx % columns_per_row,
                          padx=8, pady=8, sticky=tk.N)

                try:
                    image = tk.PhotoImage(file=candidate.path)
                    scale = max(1, (image.width() + 299) // 300, (image.height() + 179) // 180)
                    if scale > 1:
                        image = image.subsample(scale, scale)
                    self._scene_popup_images.append(image)
                    image_label = ttk.Label(card, image=image, cursor="hand2")
                    image_label.pack()
                    image_label.bind(
                        "<Button-1>",
                        lambda event, selected=candidate: self._show_scene_image_preview(selected)
                    )
                except tk.TclError:
                    ttk.Label(card, text="미리보기 없음", width=18).pack()

                label = f"{candidate.index:03d} | {self._format_scene_timestamp(candidate.timestamp)}"
                ttk.Checkbutton(card, text=label, variable=var).pack(anchor=tk.W)
                selections.append((result, candidate, var))

        button_row = ttk.Frame(dialog)
        button_row.pack(fill=tk.X, padx=12, pady=12)

        def set_all(value: bool):
            for _, _, var in selections:
                var.set(value)

        def cleanup_and_close():
            for result in results:
                result.cleanup()
            dialog.destroy()

        def import_selected():
            selected_by_result = []
            for result, candidate, var in selections:
                if not var.get():
                    continue

                for selected_result, candidates in selected_by_result:
                    if selected_result is result:
                        candidates.append(candidate)
                        break
                else:
                    selected_by_result.append((result, [candidate]))

            selected_count = sum(len(items) for _, items in selected_by_result)
            if selected_count == 0:
                messagebox.showinfo("알림", "선택된 이미지가 없습니다.")
                return

            copied = []
            for result, candidates in selected_by_result:
                copied.extend(copy_candidates(candidates, self._scene_destination_dir(result.title)))

            cleanup_and_close()
            self._update_status(f"장면 이미지 {len(copied)}개 저장 완료")
            self._log(f"장면 이미지 {len(copied)}개 저장 완료")
            messagebox.showinfo("저장 완료", f"{len(copied)}개 이미지를 저장했습니다.")

        ttk.Button(button_row, text="전체 선택",
                   command=lambda: set_all(True)).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_row, text="전체 해제",
                   command=lambda: set_all(False)).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_row, text="선택한 이미지 가져오기",
                   command=import_selected).pack(side=tk.RIGHT, padx=2)
        ttk.Button(button_row, text="취소",
                   command=cleanup_and_close).pack(side=tk.RIGHT, padx=2)

        dialog.protocol("WM_DELETE_WINDOW", cleanup_and_close)

    # ========== 클라우드 기능 ==========

    def _auth_gdrive(self):
        filepath = filedialog.askopenfilename(
            title="Google Cloud credentials.json 선택",
            filetypes=[("JSON 파일", "*.json")]
        )
        if filepath:
            if self.cloud_uploader.authenticate_gdrive(filepath):
                messagebox.showinfo("성공", "Google Drive 인증 완료")
                self._update_cloud_status()
            else:
                messagebox.showerror("실패", "Google Drive 인증 실패")

    def _auth_dropbox(self):
        show_dropbox_auth_dialog(
            self.root, self.cloud_uploader,
            on_success=self._update_cloud_status
        )

    def _update_cloud_status(self):
        status = self.cloud_uploader.get_status()
        parts = []
        if status['gdrive']['authenticated']:
            parts.append("GDrive ✓")
        if status['dropbox']['authenticated']:
            parts.append("Dropbox ✓")
        if parts:
            self.cloud_status_label.configure(text=" | ".join(parts), foreground=Config.COLORS['ok'])
        else:
            self.cloud_status_label.configure(text="연결된 서비스 없음", foreground=Config.COLORS['muted'])

    def _upload_completed_files(self, completed_items: List[TRItem], service: str = None):
        if service is None:
            def _get_service_and_upload():
                svc = self.cloud_service.get()
                self._do_cloud_upload(completed_items, svc)
            self.root.after(0, _get_service_and_upload)
            return
        self._do_cloud_upload(completed_items, service)

    def _do_cloud_upload(self, completed_items: List[TRItem], service: str):
        if service == '없음':
            return
        files_to_upload = []
        for item in completed_items:
            files_to_upload.extend(item.outputs)
        if files_to_upload:
            self._log(f"클라우드 업로드 시작: {len(files_to_upload)}개 파일")
            def upload():
                self.cloud_uploader.upload_files(files_to_upload, service)
            threading.Thread(target=upload, daemon=True).start()

    # ========== UI 업데이트 (스레드 안전) ==========

    def _update_dl_tree(self):
        for item in self.dl_tree.get_children():
            self.dl_tree.delete(item)
        for dl_item in self.dl_queue:
            title = dl_item.title[:Config.MAX_TITLE_DISPLAY]
            status = dl_item.status.value
            progress = f"{dl_item.progress:.0f}%" if dl_item.progress > 0 else ""
            speed = dl_item.speed
            item_id = self.dl_tree.insert('', tk.END, values=(title, status, progress, speed))
            if dl_item.status == Status.COMPLETED:
                self.dl_tree.item(item_id, tags=('completed',))
            elif dl_item.status == Status.FAILED:
                self.dl_tree.item(item_id, tags=('failed',))
            elif dl_item.status == Status.DOWNLOADING:
                self.dl_tree.item(item_id, tags=('active',))

    def _update_tr_tree(self):
        for item in self.tr_tree.get_children():
            self.tr_tree.delete(item)
        for tr_item in self.tr_queue:
            filename = tr_item.filename[:Config.MAX_FILENAME_DISPLAY]
            status = tr_item.status.value
            progress = f"{tr_item.progress:.0f}%" if tr_item.progress > 0 else ""
            segments = f"{tr_item.segments_done}/{tr_item.segments_total}" if tr_item.segments_total > 0 else ""
            item_id = self.tr_tree.insert('', tk.END, values=(filename, status, progress, segments))
            if tr_item.status == Status.COMPLETED:
                self.tr_tree.item(item_id, tags=('completed',))
            elif tr_item.status == Status.FAILED:
                self.tr_tree.item(item_id, tags=('failed',))
            elif tr_item.status in (Status.TRANSCRIBING, Status.DIARIZING, Status.TRANSLATING):
                self.tr_tree.item(item_id, tags=('active',))

    def _on_item_progress(self, item, progress: float):
        item.progress = progress
        def update():
            if isinstance(item, DLItem):
                try:
                    idx = self.dl_queue.index(item)
                    children = self.dl_tree.get_children()
                    if idx < len(children):
                        iid = children[idx]
                        self.dl_tree.set(iid, 'progress', f"{progress:.0f}%")
                        if item.speed:
                            self.dl_tree.set(iid, 'speed', item.speed)
                    # 다운로드 프로그레스바: 현재 항목 진행률 반영
                    if self.is_downloading:
                        total = len([i for i in self.dl_queue if i.status != Status.PENDING or i == item])
                        if total > 0:
                            completed = sum(1 for i in self.dl_queue if i.status == Status.COMPLETED)
                            overall = (completed + progress / 100) / total * 100
                            self.dl_progress['value'] = min(overall, 100)
                except (ValueError, IndexError, tk.TclError):
                    pass
            elif isinstance(item, TRItem):
                try:
                    idx = self.tr_queue.index(item)
                    children = self.tr_tree.get_children()
                    if idx < len(children):
                        iid = children[idx]
                        self.tr_tree.set(iid, 'progress', f"{progress:.0f}%")
                        if item.segments_total > 0:
                            self.tr_tree.set(iid, 'segments', f"{item.segments_done}/{item.segments_total}")
                    # 자막 프로그레스바: 현재 항목 진행률 반영
                    if self.is_transcribing:
                        pending_and_active = [i for i in self.tr_queue
                                              if i.status in (Status.PENDING, Status.TRANSCRIBING,
                                                              Status.DIARIZING, Status.TRANSLATING,
                                                              Status.COMPLETED, Status.FAILED)]
                        total = len(pending_and_active)
                        if total > 0:
                            completed = sum(1 for i in pending_and_active if i.status == Status.COMPLETED)
                            overall = (completed + progress / 100) / total * 100
                            self.tr_progress['value'] = min(overall, 100)
                except (ValueError, IndexError, tk.TclError):
                    pass
        self.root.after(0, update)

    def _update_progress(self, value: float):
        def update():
            if self.is_downloading:
                self.dl_progress['value'] = value
            if self.is_transcribing:
                self.tr_progress['value'] = value
        self.root.after(0, update)

    def _update_status(self, text: str):
        self.root.after(0, lambda: self.status_label.configure(text=text))

    def _update_detail(self, detail: dict):
        stage = detail.get('stage', '')
        elapsed = detail.get('elapsed', 0)
        from utils import fmt_duration
        text = f"{stage} | 경과: {fmt_duration(elapsed)}"
        self.root.after(0, lambda: self.detail_label.configure(text=text))

    def _update_preview(self, text: str):
        self.root.after(0, lambda: self.tr_preview.configure(text=text[:200]))

    def _update_segments(self, done: int, total):
        pass

    def _log(self, message: str):
        logger.info(message)

    # ========== 대기열 관리 ==========

    def _remove_selected_dl(self):
        selection = self.dl_tree.selection()
        indices = [self.dl_tree.index(s) for s in selection]
        for idx in sorted(indices, reverse=True):
            if idx < len(self.dl_queue):
                del self.dl_queue[idx]
        self._update_dl_tree()

    def _clear_completed_dl(self):
        self.dl_queue = [i for i in self.dl_queue if i.status != Status.COMPLETED]
        self._update_dl_tree()

    def _clear_all_dl(self):
        if messagebox.askyesno("확인", "모든 항목을 삭제하시겠습니까?"):
            self.dl_queue.clear()
            self._update_dl_tree()

    def _remove_selected_tr(self):
        selection = self.tr_tree.selection()
        indices = [self.tr_tree.index(s) for s in selection]
        for idx in sorted(indices, reverse=True):
            if idx < len(self.tr_queue):
                del self.tr_queue[idx]
        self._update_tr_tree()

    def _clear_completed_tr(self):
        self.tr_queue = [i for i in self.tr_queue if i.status != Status.COMPLETED]
        self._update_tr_tree()

    def _clear_all_tr(self):
        if messagebox.askyesno("확인", "모든 항목을 삭제하시겠습니까?"):
            self.tr_queue.clear()
            self._update_tr_tree()

    def _open_dl_folder(self):
        path = self.settings.get('save_path', '')
        if path and os.path.isdir(path):
            open_file(path)

    # ========== 설정 ==========

    def _set_error_log_detail(self, text: str):
        if not hasattr(self, 'error_log_detail'):
            return
        self.error_log_detail.delete("1.0", tk.END)
        self.error_log_detail.insert("1.0", text)

    def _refresh_error_logs(self):
        if not hasattr(self, 'error_log_tree'):
            return

        self.error_log_tree.delete(*self.error_log_tree.get_children())
        try:
            self.error_log_entries = read_error_logs(Config.LOG_DIR)
        except Exception as e:
            self.error_log_entries = []
            message = f"오류 로그를 읽을 수 없습니다: {e}"
            self.error_log_tree.insert("", tk.END, values=("-", "ERROR", "-", message))
            self._set_error_log_detail(message)
            if hasattr(self, 'error_log_count_label'):
                self.error_log_count_label.config(text="읽기 실패")
            logger.error("Failed to read error logs: {}", e)
            return

        for idx, entry in enumerate(self.error_log_entries):
            message = entry.message.replace("\n", " ")
            if len(message) > 180:
                message = message[:177] + "..."
            self.error_log_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(entry.timestamp, entry.level, entry.location, message),
            )

        count = len(self.error_log_entries)
        if hasattr(self, 'error_log_count_label'):
            self.error_log_count_label.config(text=f"오류 {count}개")

        if count:
            first = self.error_log_tree.get_children()[0]
            self.error_log_tree.selection_set(first)
            self.error_log_tree.focus(first)
            self._show_error_log_entry(self.error_log_entries[0])
        else:
            self._set_error_log_detail("오류 로그가 없습니다.")

    def _show_error_log_entry(self, entry):
        self._set_error_log_detail(entry.to_clipboard_text())

    def _on_error_log_select(self, event=None):
        if not hasattr(self, 'error_log_tree'):
            return
        selection = self.error_log_tree.selection()
        if not selection:
            return
        first = selection[0]
        if not str(first).isdigit():
            return
        idx = int(first)
        if idx < len(self.error_log_entries):
            self._show_error_log_entry(self.error_log_entries[idx])

    def _selected_error_log_entries(self):
        if not hasattr(self, 'error_log_tree'):
            return []
        entries = []
        for item_id in self.error_log_tree.selection():
            if str(item_id).isdigit():
                idx = int(item_id)
                if idx < len(self.error_log_entries):
                    entries.append(self.error_log_entries[idx])
        return entries

    def _copy_error_log_entries(self, entries):
        if not entries:
            messagebox.showinfo("오류 로그", "복사할 오류 로그가 없습니다.")
            return
        text = format_error_logs_for_clipboard(entries)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._update_status(f"오류 로그 {len(entries)}개 복사됨")

    def _copy_selected_error_logs(self, event=None):
        self._copy_error_log_entries(self._selected_error_log_entries())
        return "break"

    def _copy_all_error_logs(self):
        self._copy_error_log_entries(self.error_log_entries)

    def _select_all_error_log_detail(self, event=None):
        if not hasattr(self, 'error_log_detail'):
            return "break"
        self.error_log_detail.tag_add("sel", "1.0", "end-1c")
        self.error_log_detail.mark_set("insert", "1.0")
        self.error_log_detail.see("insert")
        return "break"

    def _browse_save_path(self):
        path = filedialog.askdirectory()
        if path:
            self.save_path_entry.delete(0, tk.END)
            self.save_path_entry.insert(0, path)

    def _browse_cookie_path(self):
        path = filedialog.askopenfilename(filetypes=[("텍스트 파일", "*.txt"), ("모든 파일", "*.*")])
        if path:
            self.cookie_path_entry.delete(0, tk.END)
            self.cookie_path_entry.insert(0, path)

    def _test_youtube_api(self):
        api_key = self.youtube_api_entry.get().strip()
        if not api_key:
            messagebox.showwarning("경고", "API 키를 입력하세요.")
            return

        def test():
            import urllib.request
            import urllib.parse
            import urllib.error
            import json

            try:
                base_url = 'https://www.googleapis.com/youtube/v3/search'
                params = {
                    'part': 'snippet', 'q': 'test', 'type': 'video',
                    'maxResults': 1, 'key': api_key
                }
                url = f"{base_url}?{urllib.parse.urlencode(params)}"
                with urllib.request.urlopen(url, timeout=10) as response:
                    data = json.loads(response.read().decode())
                if 'items' in data:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "성공", "YouTube API 키가 정상적으로 작동합니다!\n검색 결과에 날짜가 표시됩니다."))
                else:
                    self.root.after(0, lambda: messagebox.showerror("실패", "API 응답이 예상과 다릅니다."))
            except urllib.error.HTTPError as e:
                error_msg = f"HTTP 오류 {e.code}"
                if e.code == 400:
                    error_msg = "API 키가 잘못되었습니다."
                elif e.code == 403:
                    error_msg = "API 키가 비활성화되었거나 할당량을 초과했습니다."
                self.root.after(0, lambda: messagebox.showerror("실패", error_msg))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("실패", f"테스트 실패: {str(e)[:100]}"))

        threading.Thread(target=test, daemon=True).start()
        self._update_status("API 키 테스트 중...")

    def _auto_save_settings(self, *args):
        self._collect_settings()
        json_save(Config.CONFIG_FILE, self.settings)

    def _collect_settings(self):
        self.settings['quality'] = self.dl_quality.get()
        self.settings['skip_existing'] = self.dl_skip_existing.get()
        self.settings['auto_subtitle'] = self.dl_auto_subtitle.get()
        # Convert displayed label back to model key for storage
        from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
        _label = self.tr_model.get()
        _model_key = DEFAULT_WHISPER_MODEL
        for _k, _p in WHISPER_MODELS.items():
            if _p["label"] == _label:
                _model_key = _k
                break
        self.settings['whisper_model'] = _model_key
        self.settings['language'] = self.tr_lang.get()
        self.settings['output_formats'] = [fmt for fmt, var in self.tr_formats.items() if var.get()]
        self.settings['include_timestamp'] = self.tr_timestamp.get()
        self.settings['diarization'] = self.tr_diarization.get()
        self.settings['translation'] = self.tr_translation.get()
        self.settings['trans_target'] = self.tr_trans_target.get()
        self.settings['theme'] = self.theme_var.get()
        self.settings['cloud_service'] = self.cloud_service.get()
        self.settings['auto_upload'] = self.auto_upload.get()
        self.settings['auto_scene_extract'] = self.dl_auto_scene.get()
        self.settings['auto_scene_after_transcribe'] = self.tr_auto_scene.get()
        self.settings['scene_extract_mode'] = self.scene_extract_mode.get()

        for attr, key in [('save_path_entry', 'save_path'),
                          ('cookie_path_entry', 'cookie_path'),
                          ('scene_save_path', 'scene_save_path'),
                          ('hf_token_entry', 'hf_token'),
                          ('youtube_api_entry', 'youtube_api_key')]:
            try:
                self.settings[key] = getattr(self, attr).get()
            except Exception:
                pass

    def _save_settings(self):
        self._collect_settings()
        json_save(Config.CONFIG_FILE, self.settings)
        messagebox.showinfo("저장", "설정이 저장되었습니다.")

    def _load_queue(self):
        data = json_load(Config.QUEUE_FILE, {})
        for d in data.get('downloads', []):
            try:
                item = DLItem.from_dict(d)
                if item.status not in (Status.COMPLETED, Status.FAILED):
                    item.status = Status.PENDING
                self.dl_queue.append(item)
            except Exception:
                pass
        for d in data.get('transcribes', []):
            try:
                item = TRItem.from_dict(d)
                if item.status not in (Status.COMPLETED, Status.FAILED):
                    item.status = Status.PENDING
                self.tr_queue.append(item)
            except Exception:
                pass
        self._update_dl_tree()
        self._update_tr_tree()

    def _save_queue(self):
        data = {
            'downloads': [i.to_dict() for i in self.dl_queue],
            'transcribes': [i.to_dict() for i in self.tr_queue]
        }
        json_save(Config.QUEUE_FILE, data)

    # === Lecture Scraping Methods ===

    def _start_scrape(self):
        url = self.scrape_url_entry.get().strip()
        if not url:
            messagebox.showwarning("경고", "URL을 입력하세요.")
            return

        from lecture_scraper import LectureScraper, ScraperError

        self.scrape_start_btn.config(state=tk.DISABLED)
        self.scrape_cancel_btn.config(state=tk.NORMAL)
        self._update_status("강의 목록 추출 중...")
        self._scrape_cancel_event = threading.Event()

        def run():
            scraper = LectureScraper()
            try:
                existing_cookie = self.settings.get('cookie_path', '')
                sections = scraper.scrape(url, self._scrape_cancel_event,
                                          fallback_cookie_path=existing_cookie)
                cookie_path = scraper.get_cookie_path()

                def on_done():
                    self._scrape_sections = sections
                    if cookie_path:
                        self.settings['cookie_path'] = cookie_path
                        # Sync the settings tab cookie_path entry widget
                        self.cookie_path_entry.delete(0, tk.END)
                        self.cookie_path_entry.insert(0, cookie_path)
                    self._populate_scrape_tree(sections)
                    total = sum(len(s.items) for s in sections)
                    self.scrape_info_label.config(text=f"{len(sections)}개 섹션, {total}개 강의")
                    self._update_status(f"강의 추출 완료: {total}개")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)

                self.root.after(0, on_done)
            except ScraperError as e:
                def on_error():
                    messagebox.showerror("추출 실패", str(e))
                    self._update_status("추출 실패")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)
                self.root.after(0, on_error)
            except Exception as e:
                def on_error():
                    messagebox.showerror("오류", f"예상치 못한 오류: {e}")
                    self.scrape_start_btn.config(state=tk.NORMAL)
                    self.scrape_cancel_btn.config(state=tk.DISABLED)
                self.root.after(0, on_error)

        threading.Thread(target=run, daemon=True).start()

    def _cancel_scrape(self):
        if self._scrape_cancel_event:
            self._scrape_cancel_event.set()
        self.scrape_cancel_btn.config(state=tk.DISABLED)
        self.scrape_start_btn.config(state=tk.NORMAL)
        self._update_status("추출 취소됨")

    def _populate_scrape_tree(self, sections):
        self.scrape_tree.delete(*self.scrape_tree.get_children())
        self._scrape_checked.clear()

        global_idx = 1
        for sec_idx, section in enumerate(sections, 1):
            sec_label = f"{sec_idx}. {section.title}"
            sid = self.scrape_tree.insert("", tk.END, text="", values=("", sec_label, "", ""))
            for item in section.items:
                numbered_title = f"{global_idx:02d}. {item.title}"
                iid = self.scrape_tree.insert(sid, tk.END, text="",
                    values=("✓", numbered_title, item.duration or "", item.url))
                self._scrape_checked.add(iid)
                global_idx += 1
            self.scrape_tree.item(sid, open=True)

    def _on_scrape_tree_click(self, event):
        region = self.scrape_tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return
        item_id = self.scrape_tree.identify_row(event.y)
        if not item_id:
            return
        # Only toggle leaf items (not section headers)
        if self.scrape_tree.get_children(item_id):
            return
        if item_id in self._scrape_checked:
            self._scrape_checked.discard(item_id)
            vals = list(self.scrape_tree.item(item_id, "values"))
            vals[0] = ""
            self.scrape_tree.item(item_id, values=vals)
        else:
            self._scrape_checked.add(item_id)
            vals = list(self.scrape_tree.item(item_id, "values"))
            vals[0] = "✓"
            self.scrape_tree.item(item_id, values=vals)

    def _toggle_scrape_select_all(self):
        select = self.scrape_select_all_var.get()
        for section_id in self.scrape_tree.get_children():
            for item_id in self.scrape_tree.get_children(section_id):
                vals = list(self.scrape_tree.item(item_id, "values"))
                if select:
                    self._scrape_checked.add(item_id)
                    vals[0] = "✓"
                else:
                    self._scrape_checked.discard(item_id)
                    vals[0] = ""
                self.scrape_tree.item(item_id, values=vals)

    def _browse_scrape_save_path(self):
        path = filedialog.askdirectory(title="다운로드 폴더 선택")
        if path:
            self.scrape_save_path.delete(0, tk.END)
            self.scrape_save_path.insert(0, path)

    def _scrape_to_download(self):
        if not self._scrape_checked:
            messagebox.showinfo("알림", "선택된 항목이 없습니다.")
            return

        # Update save_path if user specified a custom path
        scrape_path = self.scrape_save_path.get().strip()
        if scrape_path:
            self.settings['save_path'] = scrape_path
            # Sync settings tab save_path entry
            if hasattr(self, 'save_path_entry'):
                self.save_path_entry.delete(0, tk.END)
                self.save_path_entry.insert(0, scrape_path)

        count = 0
        # Iterate tree in display order to preserve numbering
        for section_id in self.scrape_tree.get_children():
            for item_id in self.scrape_tree.get_children(section_id):
                if item_id not in self._scrape_checked:
                    continue
                vals = self.scrape_tree.item(item_id, "values")
                title = vals[1]
                url = vals[3]
                if url:
                    self.dl_queue.append(DLItem(url=url, title=title))
                    count += 1

        if count:
            self._update_dl_tree()
            self.notebook.select(0)  # Switch to download tab
            self._update_status(f"{count}개 항목을 다운로드 큐에 추가했습니다")
            self._log(f"강의 스크래핑: {count}개 항목 다운로드 큐에 추가")

    def _scrape_export(self):
        if not self._scrape_sections:
            messagebox.showinfo("알림", "추출된 강의 목록이 없습니다.")
            return

        path = filedialog.asksaveasfilename(
            title="강의 목록 저장",
            defaultextension=".txt",
            filetypes=[("텍스트 파일", "*.txt"), ("CSV 파일", "*.csv")]
        )
        if not path:
            return

        from lecture_scraper import LectureScraper
        fmt = "csv" if path.endswith(".csv") else "txt"
        scraper = LectureScraper()
        scraper.export_to_file(self._scrape_sections, path, fmt=fmt)
        self._update_status(f"강의 목록 저장 완료: {path}")
        messagebox.showinfo("완료", f"저장 완료: {os.path.basename(path)}")

    def _on_close(self):
        if self.is_downloading and self.downloader:
            self.downloader.cancel()
        if self.is_transcribing and self.transcriber:
            self.transcriber.cancel()
        self._save_queue()
        self._auto_save_settings()
        self.root.destroy()
