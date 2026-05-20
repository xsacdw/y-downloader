#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUI 애플리케이션 모듈 v5.0
- 다크 모드 지원
- 드래그 앤 드롭 지원
- 인앱 유튜브 검색
- 개별 항목 진행률 표시
- 화자 이름 편집
- 클라우드 업로드
"""

import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import List, Optional, Dict

from config import Config, Status, DLItem, TRItem, SearchResult
from utils import (json_load, json_save, play_sound, open_location, open_file,
                   is_playlist_url, get_system_theme)
from dependencies import deps
from downloader import Downloader
from transcriber import Transcriber
from cloud_uploader import CloudUploader
from logging_config import get_logger

logger = get_logger(__name__)


class App:
    """메인 애플리케이션"""
    
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"{Config.APP_NAME} v{Config.APP_VERSION}")
        self.root.geometry("900x750")
        self.root.minsize(800, 600)
        
        # 설정 로드
        self.settings = json_load(Config.CONFIG_FILE, self._default_settings())
        
        # 테마 적용
        self.current_theme = self.settings.get('theme', 'system')
        self._apply_theme()
        
        # 대기열
        self.dl_queue: List[DLItem] = []
        self.tr_queue: List[TRItem] = []
        
        # 워커
        self.downloader = None
        self.transcriber = None
        self.cloud_uploader = CloudUploader(
            on_log=self._log,
            on_progress=self._update_progress,
            on_status=self._update_status
        )
        
        # 상태
        self.is_downloading = False
        self.is_transcribing = False
        
        # 드래그앤드롭 지원 체크
        self.dnd_enabled = False
        self._setup_dnd()
        
        # UI 생성
        self._create_ui()
        
        # 저장된 대기열 로드
        self._load_queue()

        # 설정 변경 시 자동 저장 바인딩
        self._bind_auto_save()

        # 종료 핸들러
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
    
    def _default_settings(self) -> dict:
        """기본 설정"""
        return {
            'save_path': str(Path.home() / "Downloads"),
            'cookie_path': '',
            'quality': '1080p',
            'skip_existing': True,
            'auto_subtitle': False,
            'whisper_model': 'base',
            'language': 'auto',
            'output_formats': ['SRT'],
            'include_timestamp': True,
            'diarization': False,
            'translation': False,
            'trans_target': 'en',
            'hf_token': '',
            'theme': 'system',
            'cloud_service': '없음',
            'auto_upload': False
        }
    
    def _apply_theme(self):
        """테마 적용"""
        if self.current_theme == 'system':
            theme_name = get_system_theme()
        else:
            theme_name = self.current_theme
        
        Config.COLORS = Config.THEMES.get(theme_name, Config.THEMES['light'])
        
        # ttk 스타일 설정
        style = ttk.Style()
        
        # 기본 스타일
        style.configure('.',
            background=Config.COLORS['bg'],
            foreground=Config.COLORS['fg'],
            fieldbackground=Config.COLORS['entry_bg']
        )
        
        style.configure('TFrame', background=Config.COLORS['frame_bg'])
        style.configure('TLabel', background=Config.COLORS['frame_bg'], foreground=Config.COLORS['fg'])
        style.configure('TButton', background=Config.COLORS['button_bg'])
        style.configure('TEntry', fieldbackground=Config.COLORS['entry_bg'])
        style.configure('TCheckbutton', background=Config.COLORS['frame_bg'], foreground=Config.COLORS['fg'])
        style.configure('TRadiobutton', background=Config.COLORS['frame_bg'], foreground=Config.COLORS['fg'])
        style.configure('TNotebook', background=Config.COLORS['frame_bg'])
        style.configure('TNotebook.Tab', background=Config.COLORS['button_bg'], foreground=Config.COLORS['fg'])
        
        # Treeview 스타일
        style.configure('Treeview',
            background=Config.COLORS['bg'],
            foreground=Config.COLORS['fg'],
            fieldbackground=Config.COLORS['bg'],
            rowheight=28
        )
        style.configure('Treeview.Heading',
            background=Config.COLORS['button_bg'],
            foreground=Config.COLORS['fg']
        )
        style.map('Treeview',
            background=[('selected', Config.COLORS['select_bg'])],
            foreground=[('selected', Config.COLORS['select_fg'])]
        )
        
        # 진행률 바 스타일
        style.configure('green.Horizontal.TProgressbar', 
            troughcolor=Config.COLORS['frame_bg'],
            background=Config.COLORS['ok']
        )
        
        # 루트 윈도우 배경
        self.root.configure(bg=Config.COLORS['frame_bg'])
    
    def _setup_dnd(self):
        """드래그앤드롭 설정"""
        if deps.has_tkdnd:
            try:
                # main.py에서 이미 TkinterDnD.Tk()로 root를 생성하므로
                # 여기서는 DnD 지원 여부만 확인
                self.root.tk.eval('package require tkdnd')
                self.dnd_enabled = True
            except Exception:
                pass

    def _create_drop_zone(self, parent, icon, text, subtext, dnd_type, drop_callback):
        """시각적 드롭 영역 생성 (DnD 호버 피드백 포함)"""
        colors = Config.COLORS
        normal_bg = colors.get('frame_bg', '#f0f0f0')
        normal_fg = colors.get('muted', '#999999')
        hover_bg = '#dceeff' if self.current_theme != 'dark' else '#1a3a5c'
        hover_fg = colors.get('info', '#0066cc')
        border_color = colors.get('muted', '#cccccc')
        hover_border = colors.get('info', '#0066cc')

        # 외곽 프레임 (테두리 역할)
        border_frame = tk.Frame(parent, bg=border_color, padx=2, pady=2)

        # 내부 영역
        zone = tk.Frame(border_frame, bg=normal_bg)
        zone.pack(fill=tk.BOTH, expand=True)

        icon_label = tk.Label(zone, text=icon, font=('', 22), bg=normal_bg, fg=normal_fg)
        icon_label.pack(pady=(12, 2))

        text_label = tk.Label(zone, text=text, font=('', 12, 'bold'), bg=normal_bg, fg=normal_fg)
        text_label.pack()

        sub_label = tk.Label(zone, text=subtext, font=('', 9), bg=normal_bg, fg=normal_fg)
        sub_label.pack(pady=(0, 10))

        # DnD 등록 (zone + 모든 자식 위젯에 등록)
        for widget in [zone, icon_label, text_label, sub_label]:
            widget.drop_target_register(dnd_type)

        def _on_enter(event):
            border_frame.configure(bg=hover_border)
            for w in [zone, icon_label, text_label, sub_label]:
                w.configure(bg=hover_bg)
            text_label.configure(fg=hover_fg)
            icon_label.configure(fg=hover_fg)
            return event.action

        def _on_leave(event):
            border_frame.configure(bg=border_color)
            for w in [zone, icon_label, text_label, sub_label]:
                w.configure(bg=normal_bg)
            text_label.configure(fg=normal_fg)
            icon_label.configure(fg=normal_fg)

        def _on_position(event):
            return event.action

        def _on_drop(event):
            _on_leave(event)
            drop_callback(event)
            return event.action

        for widget in [zone, icon_label, text_label, sub_label]:
            widget.dnd_bind('<<DropEnter>>', _on_enter)
            widget.dnd_bind('<<DropLeave>>', _on_leave)
            widget.dnd_bind('<<DropPosition>>', _on_position)
            widget.dnd_bind('<<Drop>>', _on_drop)

        return border_frame

    def _register_dnd_target(self, widget, dnd_type, drop_callback):
        """기존 위젯에 DnD 핸들러 등록 (DropEnter/Position/Leave 포함)"""
        widget.drop_target_register(dnd_type)

        def _on_enter(event):
            return event.action

        def _on_position(event):
            return event.action

        def _wrapped_drop(event):
            drop_callback(event)
            return event.action

        widget.dnd_bind('<<DropEnter>>', _on_enter)
        widget.dnd_bind('<<DropPosition>>', _on_position)
        widget.dnd_bind('<<Drop>>', _wrapped_drop)
    
    def _bind_auto_save(self):
        """모든 설정 위젯에 자동 저장 바인딩"""
        # BooleanVar 위젯들 - 변경 시 자동 저장
        for var in [self.dl_auto_subtitle, self.dl_skip_existing,
                    self.tr_timestamp, self.tr_diarization,
                    self.tr_translation, self.auto_upload]:
            var.trace_add('write', self._auto_save_settings)

        # 출력 형식 체크박스들
        for var in self.tr_formats.values():
            var.trace_add('write', self._auto_save_settings)

        # Combobox 위젯들 - 선택 변경 시 자동 저장 + 포커스 해제
        def on_combo_change(event):
            event.widget.selection_clear()
            self._auto_save_settings()

        for combo in [self.dl_quality, self.tr_model, self.tr_lang,
                      self.tr_trans_target, self.cloud_service]:
            combo.bind('<<ComboboxSelected>>', on_combo_change)

    def _create_ui(self):
        """UI 생성"""
        # 메인 노트북 (탭)
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 탭 생성
        self._create_download_tab()
        self._create_search_tab()
        self._create_transcribe_tab()
        self._create_settings_tab()
        
        # 하단 상태바
        self._create_statusbar()
    
    def _create_download_tab(self):
        """다운로드 탭 생성"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="📥 다운로드")
        
        # === URL 입력 영역 ===
        input_frame = ttk.LabelFrame(tab, text="URL 입력", padding=10)
        input_frame.pack(fill=tk.X, padx=10, pady=5)
        
        # URL 입력
        url_row = ttk.Frame(input_frame)
        url_row.pack(fill=tk.X, pady=2)
        
        ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
        self.dl_url_entry = ttk.Entry(url_row)
        self.dl_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.dl_url_entry.bind('<Return>', lambda e: self._add_to_dl_queue())


        # 구간 설정
        time_row = ttk.Frame(input_frame)
        time_row.pack(fill=tk.X, pady=2)
        
        ttk.Label(time_row, text="시작:").pack(side=tk.LEFT)
        self.dl_start_time = ttk.Entry(time_row, width=10)
        self.dl_start_time.pack(side=tk.LEFT, padx=2)
        self.dl_start_time.insert(0, "")
        
        ttk.Label(time_row, text="종료:").pack(side=tk.LEFT, padx=(10, 0))
        self.dl_end_time = ttk.Entry(time_row, width=10)
        self.dl_end_time.pack(side=tk.LEFT, padx=2)
        
        ttk.Label(time_row, text="(HH:MM:SS 또는 MM:SS)", 
                  foreground=Config.COLORS['muted']).pack(side=tk.LEFT, padx=10)
        
        # 옵션 행
        opt_row = ttk.Frame(input_frame)
        opt_row.pack(fill=tk.X, pady=5)
        
        # 화질 선택
        ttk.Label(opt_row, text="화질:").pack(side=tk.LEFT)
        self.dl_quality = ttk.Combobox(opt_row, values=list(Config.QUALITY_FORMATS.keys()), 
                                        width=10, state='readonly')
        self.dl_quality.set(self.settings.get('quality', '1080p'))
        self.dl_quality.pack(side=tk.LEFT, padx=5)
        
        # 자동 자막 생성 체크박스
        self.dl_auto_subtitle = tk.BooleanVar(value=self.settings.get('auto_subtitle', False))
        ttk.Checkbutton(opt_row, text="완료 후 자막 생성", 
                        variable=self.dl_auto_subtitle).pack(side=tk.LEFT, padx=10)
        
        # 중복 건너뛰기
        self.dl_skip_existing = tk.BooleanVar(value=self.settings.get('skip_existing', True))
        ttk.Checkbutton(opt_row, text="중복 건너뛰기", 
                        variable=self.dl_skip_existing).pack(side=tk.LEFT, padx=10)
        
        # 버튼 행
        btn_row = ttk.Frame(input_frame)
        btn_row.pack(fill=tk.X, pady=5)
        
        ttk.Button(btn_row, text="+ 대기열 추가", 
                   command=self._add_to_dl_queue).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="📋 플레이리스트 추출", 
                   command=self._extract_playlist).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="▶ 시작", 
                   command=self._start_download).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="⏹ 중지", 
                   command=self._stop_download).pack(side=tk.LEFT, padx=2)
        
        # === 대기열 영역 ===
        queue_frame = ttk.LabelFrame(tab, text="다운로드 대기열", padding=10)
        queue_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # 대기열 트리뷰
        columns = ('title', 'status', 'progress', 'speed')
        self.dl_tree = ttk.Treeview(queue_frame, columns=columns, show='headings', height=10)
        
        self.dl_tree.heading('title', text='제목')
        self.dl_tree.heading('status', text='상태')
        self.dl_tree.heading('progress', text='진행률')
        self.dl_tree.heading('speed', text='속도')
        
        self.dl_tree.column('title', width=400)
        self.dl_tree.column('status', width=80, anchor='center')
        self.dl_tree.column('progress', width=100, anchor='center')
        self.dl_tree.column('speed', width=100, anchor='center')
        
        # 스크롤바
        dl_scroll = ttk.Scrollbar(queue_frame, orient=tk.VERTICAL, command=self.dl_tree.yview)
        self.dl_tree.configure(yscrollcommand=dl_scroll.set)
        
        self.dl_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        dl_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # 상태별 색상 태그
        self.dl_tree.tag_configure('completed', foreground=Config.COLORS['ok'])
        self.dl_tree.tag_configure('failed', foreground=Config.COLORS['err'])
        self.dl_tree.tag_configure('active', foreground=Config.COLORS['info'])

        # 대기열 버튼
        queue_btn_row = ttk.Frame(tab)
        queue_btn_row.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(queue_btn_row, text="선택 삭제", 
                   command=self._remove_selected_dl).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="완료 항목 삭제", 
                   command=self._clear_completed_dl).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="전체 삭제", 
                   command=self._clear_all_dl).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="📂 폴더 열기", 
                   command=self._open_dl_folder).pack(side=tk.RIGHT, padx=2)
        
        # 진행률 바
        self.dl_progress = ttk.Progressbar(tab, mode='determinate', 
                                           style='green.Horizontal.TProgressbar')
        self.dl_progress.pack(fill=tk.X, padx=10, pady=5)
    
    def _create_search_tab(self):
        """검색 탭 생성"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="🔍 검색")
        
        # 검색 입력
        search_frame = ttk.LabelFrame(tab, text="유튜브 검색", padding=10)
        search_frame.pack(fill=tk.X, padx=10, pady=5)
        
        search_row = ttk.Frame(search_frame)
        search_row.pack(fill=tk.X)
        
        ttk.Label(search_row, text="검색어:").pack(side=tk.LEFT)
        self.search_entry = ttk.Entry(search_row)
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.search_entry.bind('<Return>', lambda e: self._do_search())
        
        ttk.Button(search_row, text="검색", command=self._do_search).pack(side=tk.LEFT, padx=2)
        
        # 검색 결과
        result_frame = ttk.LabelFrame(tab, text="검색 결과", padding=10)
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        columns = ('title', 'channel', 'upload_date', 'duration', 'views')
        self.search_tree = ttk.Treeview(result_frame, columns=columns, show='headings', height=15)
        
        self.search_tree.heading('title', text='제목', command=lambda: self._sort_search('title'))
        self.search_tree.heading('channel', text='채널', command=lambda: self._sort_search('channel'))
        self.search_tree.heading('upload_date', text='업로드', command=lambda: self._sort_search('upload_date'))
        self.search_tree.heading('duration', text='길이', command=lambda: self._sort_search('duration'))
        self.search_tree.heading('views', text='조회수', command=lambda: self._sort_search('views'))
        
        self.search_tree.column('title', width=350)
        self.search_tree.column('channel', width=120)
        self.search_tree.column('upload_date', width=90, anchor='center')
        self.search_tree.column('duration', width=70, anchor='center')
        self.search_tree.column('views', width=70, anchor='center')
        
        search_scroll = ttk.Scrollbar(result_frame, orient=tk.VERTICAL, command=self.search_tree.yview)
        self.search_tree.configure(yscrollcommand=search_scroll.set)
        
        self.search_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        search_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # 더블클릭으로 대기열 추가
        self.search_tree.bind('<Double-1>', lambda e: self._add_search_to_queue())

        # 검색 결과 저장용
        self.search_results: List[SearchResult] = []
        self.search_sort_column = None
        self.search_sort_reverse = False
        
        # 정렬 버튼 행
        sort_row = ttk.Frame(tab)
        sort_row.pack(fill=tk.X, padx=10, pady=2)
        
        ttk.Label(sort_row, text="정렬:").pack(side=tk.LEFT)
        ttk.Button(sort_row, text="↑ 날짜 오름차순 (오래된 순)", 
                   command=lambda: self._sort_search('upload_date', False)).pack(side=tk.LEFT, padx=2)
        ttk.Button(sort_row, text="↓ 날짜 내림차순 (최신 순)", 
                   command=lambda: self._sort_search('upload_date', True)).pack(side=tk.LEFT, padx=2)
        ttk.Button(sort_row, text="↓ 조회수 순", 
                   command=lambda: self._sort_search('views', True)).pack(side=tk.LEFT, padx=2)
        
        # 버튼
        btn_row = ttk.Frame(tab)
        btn_row.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(btn_row, text="선택 항목 다운로드 대기열에 추가", 
                   command=self._add_search_to_queue).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="전체 추가", 
                   command=self._add_all_search_to_queue).pack(side=tk.LEFT, padx=2)
    
    def _create_transcribe_tab(self):
        """자막 생성 탭"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="📝 자막 생성")
        
        # === 파일 선택 영역 ===
        file_frame = ttk.LabelFrame(tab, text="파일 선택", padding=10)
        file_frame.pack(fill=tk.X, padx=10, pady=5)
        
        file_row = ttk.Frame(file_frame)
        file_row.pack(fill=tk.X)
        
        ttk.Button(file_row, text="📁 파일 선택", 
                   command=self._select_tr_files).pack(side=tk.LEFT, padx=2)
        ttk.Button(file_row, text="📂 폴더 선택", 
                   command=self._select_tr_folder).pack(side=tk.LEFT, padx=2)
        
        # 드래그앤드롭 영역
        if self.dnd_enabled:
            self.tr_drop_zone = self._create_drop_zone(
                file_frame, "📂", "파일 / 폴더를 여기에 드래그하세요",
                "mp3, mp4, wav, m4a, flac, ogg, webm, mkv, avi, mov 지원",
                'DND_Files', self._on_file_drop
            )
            self.tr_drop_zone.pack(fill=tk.X, pady=(8, 2))
        
        # 구간 설정
        time_row = ttk.Frame(file_frame)
        time_row.pack(fill=tk.X, pady=5)
        
        ttk.Label(time_row, text="구간 (선택):").pack(side=tk.LEFT)
        ttk.Label(time_row, text="시작:").pack(side=tk.LEFT, padx=(10, 0))
        self.tr_start_time = ttk.Entry(time_row, width=10)
        self.tr_start_time.pack(side=tk.LEFT, padx=2)
        
        ttk.Label(time_row, text="종료:").pack(side=tk.LEFT, padx=(10, 0))
        self.tr_end_time = ttk.Entry(time_row, width=10)
        self.tr_end_time.pack(side=tk.LEFT, padx=2)
        
        # === 옵션 영역 ===
        opt_frame = ttk.LabelFrame(tab, text="변환 옵션", padding=10)
        opt_frame.pack(fill=tk.X, padx=10, pady=5)
        
        # 모델 선택
        model_row = ttk.Frame(opt_frame)
        model_row.pack(fill=tk.X, pady=2)
        
        ttk.Label(model_row, text="Whisper 모델:").pack(side=tk.LEFT)
        models = ['tiny', 'base', 'small', 'medium', 'large', 'large-v2', 'large-v3']
        self.tr_model = ttk.Combobox(model_row, values=models, width=12, state='readonly')
        self.tr_model.set(self.settings.get('whisper_model', 'base'))
        self.tr_model.pack(side=tk.LEFT, padx=5)
        
        ttk.Label(model_row, text="언어:").pack(side=tk.LEFT, padx=(20, 0))
        lang_values = [f"{v} ({k})" for k, v in Config.WHISPER_LANGS.items()]
        self.tr_lang = ttk.Combobox(model_row, values=lang_values, width=15, state='readonly')
        # 저장된 값이 코드 형태('auto')인 경우 표시 형식으로 변환
        saved_lang = self.settings.get('language', '자동 (auto)')
        if saved_lang in Config.WHISPER_LANGS:
            saved_lang = f"{Config.WHISPER_LANGS[saved_lang]} ({saved_lang})"
        self.tr_lang.set(saved_lang)
        self.tr_lang.pack(side=tk.LEFT, padx=5)
        
        # 출력 형식
        fmt_row = ttk.Frame(opt_frame)
        fmt_row.pack(fill=tk.X, pady=5)
        
        ttk.Label(fmt_row, text="출력 형식:").pack(side=tk.LEFT)
        
        self.tr_formats = {}
        for fmt in Config.OUTPUT_FMTS:
            var = tk.BooleanVar(value=fmt in self.settings.get('output_formats', ['SRT', 'TXT']))
            self.tr_formats[fmt] = var
            ttk.Checkbutton(fmt_row, text=fmt, variable=var).pack(side=tk.LEFT, padx=5)
        
        # 추가 옵션
        extra_row = ttk.Frame(opt_frame)
        extra_row.pack(fill=tk.X, pady=2)
        
        self.tr_timestamp = tk.BooleanVar(value=self.settings.get('include_timestamp', True))
        ttk.Checkbutton(extra_row, text="타임스탬프 포함 (TXT)", 
                        variable=self.tr_timestamp).pack(side=tk.LEFT, padx=5)
        
        self.tr_diarization = tk.BooleanVar(value=self.settings.get('diarization', False))
        diar_cb = ttk.Checkbutton(extra_row, text="화자 분리", variable=self.tr_diarization)
        diar_cb.pack(side=tk.LEFT, padx=5)
        if not deps.has_diarization:
            diar_cb.configure(state='disabled')
        
        self.tr_translation = tk.BooleanVar(value=self.settings.get('translation', False))
        trans_cb = ttk.Checkbutton(extra_row, text="번역", variable=self.tr_translation)
        trans_cb.pack(side=tk.LEFT, padx=5)
        if not deps.has_translator:
            trans_cb.configure(state='disabled')
        
        ttk.Label(extra_row, text="→").pack(side=tk.LEFT)
        trans_langs = ['en', 'ko', 'ja', 'zh-CN', 'es', 'fr', 'de']
        self.tr_trans_target = ttk.Combobox(extra_row, values=trans_langs, width=8, state='readonly')
        self.tr_trans_target.set(self.settings.get('trans_target', 'en'))
        self.tr_trans_target.pack(side=tk.LEFT, padx=2)
        
        # 버튼 행
        btn_row = ttk.Frame(opt_frame)
        btn_row.pack(fill=tk.X, pady=5)
        
        ttk.Button(btn_row, text="+ 대기열 추가", 
                   command=self._add_to_tr_queue_btn).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="▶ 시작", 
                   command=self._start_transcribe).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="⏹ 중지", 
                   command=self._stop_transcribe).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="🔄 모델 언로드", 
                   command=self._unload_models).pack(side=tk.LEFT, padx=2)
        
        # === 대기열 영역 ===
        queue_frame = ttk.LabelFrame(tab, text="자막 생성 대기열", padding=10)
        queue_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        columns = ('filename', 'status', 'progress', 'segments')
        self.tr_tree = ttk.Treeview(queue_frame, columns=columns, show='headings', height=8)
        
        self.tr_tree.heading('filename', text='파일명')
        self.tr_tree.heading('status', text='상태')
        self.tr_tree.heading('progress', text='진행률')
        self.tr_tree.heading('segments', text='세그먼트')
        
        self.tr_tree.column('filename', width=350)
        self.tr_tree.column('status', width=80, anchor='center')
        self.tr_tree.column('progress', width=100, anchor='center')
        self.tr_tree.column('segments', width=100, anchor='center')
        
        tr_scroll = ttk.Scrollbar(queue_frame, orient=tk.VERTICAL, command=self.tr_tree.yview)
        self.tr_tree.configure(yscrollcommand=tr_scroll.set)
        
        self.tr_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tr_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # 상태별 색상 태그
        self.tr_tree.tag_configure('completed', foreground=Config.COLORS['ok'])
        self.tr_tree.tag_configure('failed', foreground=Config.COLORS['err'])
        self.tr_tree.tag_configure('active', foreground=Config.COLORS['transcribe'])

        # 드래그앤드롭 바인딩 (트리 + 전체 대기열 프레임)
        if self.dnd_enabled:
            self._register_dnd_target(self.tr_tree, 'DND_Files', self._on_file_drop)
            self._register_dnd_target(queue_frame, 'DND_Files', self._on_file_drop)
        
        # 대기열 버튼
        queue_btn_row = ttk.Frame(tab)
        queue_btn_row.pack(fill=tk.X, padx=10, pady=2)
        
        ttk.Button(queue_btn_row, text="선택 삭제", 
                   command=self._remove_selected_tr).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="완료 항목 삭제", 
                   command=self._clear_completed_tr).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="전체 삭제", 
                   command=self._clear_all_tr).pack(side=tk.LEFT, padx=2)
        ttk.Button(queue_btn_row, text="✏️ 화자 이름 편집", 
                   command=self._edit_speaker_names).pack(side=tk.LEFT, padx=2)
        
        # 미리보기
        preview_frame = ttk.LabelFrame(tab, text="실시간 미리보기", padding=5)
        preview_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.tr_preview = ttk.Label(preview_frame, text="", wraplength=800)
        self.tr_preview.pack(fill=tk.X)
        
        # 진행률 바
        self.tr_progress = ttk.Progressbar(tab, mode='determinate',
                                           style='green.Horizontal.TProgressbar')
        self.tr_progress.pack(fill=tk.X, padx=10, pady=5)

        # Enter 키로 자막 생성 시작 (탭 내 위젯에서 Enter 입력 시)
        tab.bind_all('<Return>', self._on_global_enter)

    def _on_global_enter(self, event):
        """전역 Enter 키 핸들러 - 현재 활성 탭에 따라 동작"""
        # Entry/Combobox에서 Enter 입력 시에는 해당 위젯의 기본 동작 우선
        widget = event.widget
        if isinstance(widget, (ttk.Entry, tk.Entry)):
            return  # URL 입력 등 Entry의 기본 바인딩 유지
        if isinstance(widget, (ttk.Combobox,)):
            return

        current_tab = self.notebook.index(self.notebook.select())
        if current_tab == 2:  # 자막 생성 탭
            self._start_transcribe()
        elif current_tab == 0:  # 다운로드 탭
            self._start_download()

    def _create_settings_tab(self):
        """설정 탭"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="⚙️ 설정")
        
        # 스크롤 가능한 프레임
        canvas = tk.Canvas(tab, bg=Config.COLORS['frame_bg'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        # 캔버스 크기 변경 시 내부 프레임 너비 맞춤
        def on_canvas_configure(event):
            canvas.itemconfigure(canvas_window, width=event.width)
        canvas.bind('<Configure>', on_canvas_configure)

        # 마우스 휠 스크롤 지원
        def on_mousewheel(event):
            canvas.yview_scroll(-event.delta, "units")

        def bind_wheel(widget):
            widget.bind('<MouseWheel>', on_mousewheel)
            for child in widget.winfo_children():
                bind_wheel(child)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # === 저장 경로 ===
        path_frame = ttk.LabelFrame(scrollable_frame, text="저장 경로", padding=10)
        path_frame.pack(fill=tk.X, padx=10, pady=5)
        
        path_row = ttk.Frame(path_frame)
        path_row.pack(fill=tk.X)
        
        self.save_path_entry = ttk.Entry(path_row)
        self.save_path_entry.insert(0, self.settings.get('save_path', ''))
        self.save_path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        ttk.Button(path_row, text="찾아보기", 
                   command=self._browse_save_path).pack(side=tk.LEFT)
        
        # === 쿠키 설정 ===
        cookie_frame = ttk.LabelFrame(scrollable_frame, text="쿠키 설정 (로그인 필요 영상용)", padding=10)
        cookie_frame.pack(fill=tk.X, padx=10, pady=5)
        
        cookie_row = ttk.Frame(cookie_frame)
        cookie_row.pack(fill=tk.X)
        
        self.cookie_path_entry = ttk.Entry(cookie_row)
        self.cookie_path_entry.insert(0, self.settings.get('cookie_path', ''))
        self.cookie_path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        ttk.Button(cookie_row, text="찾아보기", 
                   command=self._browse_cookie_path).pack(side=tk.LEFT)
        
        # === 테마 설정 ===
        theme_frame = ttk.LabelFrame(scrollable_frame, text="테마", padding=10)
        theme_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.theme_var = tk.StringVar(value=self.settings.get('theme', 'system'))
        
        themes = [('시스템 설정', 'system'), ('라이트', 'light'), ('다크', 'dark')]
        for text, value in themes:
            ttk.Radiobutton(theme_frame, text=text, variable=self.theme_var, 
                           value=value, command=self._change_theme).pack(side=tk.LEFT, padx=10)
        
        # === 클라우드 설정 ===
        cloud_frame = ttk.LabelFrame(scrollable_frame, text="클라우드 업로드", padding=10)
        cloud_frame.pack(fill=tk.X, padx=10, pady=5)
        
        cloud_row1 = ttk.Frame(cloud_frame)
        cloud_row1.pack(fill=tk.X, pady=2)
        
        ttk.Label(cloud_row1, text="서비스:").pack(side=tk.LEFT)
        self.cloud_service = ttk.Combobox(cloud_row1, values=Config.CLOUD_SERVICES, 
                                          width=15, state='readonly')
        self.cloud_service.set(self.settings.get('cloud_service', '없음'))
        self.cloud_service.pack(side=tk.LEFT, padx=5)
        
        self.auto_upload = tk.BooleanVar(value=self.settings.get('auto_upload', False))
        ttk.Checkbutton(cloud_row1, text="작업 완료 후 자동 업로드", 
                        variable=self.auto_upload).pack(side=tk.LEFT, padx=10)
        
        cloud_row2 = ttk.Frame(cloud_frame)
        cloud_row2.pack(fill=tk.X, pady=5)
        
        ttk.Button(cloud_row2, text="Google Drive 인증", 
                   command=self._auth_gdrive).pack(side=tk.LEFT, padx=2)
        ttk.Button(cloud_row2, text="Dropbox 인증", 
                   command=self._auth_dropbox).pack(side=tk.LEFT, padx=2)
        
        # 클라우드 상태 표시
        self.cloud_status_label = ttk.Label(cloud_row2, text="")
        self.cloud_status_label.pack(side=tk.LEFT, padx=10)
        self._update_cloud_status()
        
        # === YouTube API 키 ===
        yt_api_frame = ttk.LabelFrame(scrollable_frame, text="YouTube API 키 (검색 날짜 정보용)", padding=10)
        yt_api_frame.pack(fill=tk.X, padx=10, pady=5)
        
        yt_api_row = ttk.Frame(yt_api_frame)
        yt_api_row.pack(fill=tk.X)
        
        self.youtube_api_entry = ttk.Entry(yt_api_row, show='*')
        self.youtube_api_entry.insert(0, self.settings.get('youtube_api_key', ''))
        self.youtube_api_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        ttk.Button(yt_api_row, text="테스트", 
                   command=self._test_youtube_api).pack(side=tk.LEFT, padx=2)
        
        ttk.Label(yt_api_frame, text="키가 없으면 검색 결과에 날짜가 표시되지 않습니다. Google Cloud Console에서 발급받으세요.",
                  foreground=Config.COLORS['muted'], wraplength=500).pack(anchor='w', pady=2)
        
        # === HuggingFace 토큰 ===
        hf_frame = ttk.LabelFrame(scrollable_frame, text="HuggingFace 토큰 (화자 분리용)", padding=10)
        hf_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.hf_token_entry = ttk.Entry(hf_frame, show='*')
        self.hf_token_entry.insert(0, self.settings.get('hf_token', ''))
        self.hf_token_entry.pack(fill=tk.X, padx=5)
        
        # === 의존성 상태 ===
        dep_frame = ttk.LabelFrame(scrollable_frame, text="의존성 상태", padding=10)
        dep_frame.pack(fill=tk.X, padx=10, pady=5)
        
        dep_text = deps.get_status_text()
        ttk.Label(dep_frame, text=dep_text, justify=tk.LEFT).pack(anchor=tk.W)
        
        # === 저장 버튼 ===
        ttk.Button(scrollable_frame, text="💾 설정 저장",
                   command=self._save_settings).pack(pady=20)

        # 설정 탭 위젯 생성 후 마우스 휠 바인딩
        bind_wheel(scrollable_frame)
    
    def _create_statusbar(self):
        """상태바 생성"""
        status_frame = ttk.Frame(self.root)
        status_frame.pack(fill=tk.X, side=tk.BOTTOM)
        
        self.status_label = ttk.Label(status_frame, text="준비", anchor=tk.W)
        self.status_label.pack(side=tk.LEFT, padx=10, pady=5)
        
        self.detail_label = ttk.Label(status_frame, text="", anchor=tk.E)
        self.detail_label.pack(side=tk.RIGHT, padx=10, pady=5)
    
    # ========== 이벤트 핸들러 ==========
    
    def _on_file_drop(self, event):
        """파일 드롭 이벤트 (자막 생성 대기열에 추가)"""
        files = self.root.tk.splitlist(event.data)
        added = 0
        for filepath in files:
            if os.path.isfile(filepath):
                ext = os.path.splitext(filepath)[1].lower()
                if ext in Config.SUPPORTED_EXT:
                    self._add_to_tr_queue(filepath)
                    added += 1
            elif os.path.isdir(filepath):
                # 폴더 드롭 시 내부 미디어 파일 자동 추가
                for filename in os.listdir(filepath):
                    fext = os.path.splitext(filename)[1].lower()
                    if fext in Config.SUPPORTED_EXT:
                        self._add_to_tr_queue(os.path.join(filepath, filename))
                        added += 1

        if added > 0:
            self._log(f"드래그앤드롭으로 {added}개 파일 추가")
            self._update_status(f"{added}개 파일 추가됨")
    
    def _change_theme(self):
        """테마 변경"""
        self.current_theme = self.theme_var.get()
        self._apply_theme()
        messagebox.showinfo("테마 변경", "테마가 변경되었습니다.\n일부 변경사항은 앱 재시작 후 적용됩니다.")
    
    # ========== 다운로드 기능 ==========
    
    def _add_to_dl_queue(self):
        """다운로드 대기열에 추가"""
        url = self.dl_url_entry.get().strip()
        if not url:
            return

        # URL 유효성 검증
        if not (url.startswith('http://') or url.startswith('https://')):
            messagebox.showwarning("경고", "유효한 URL을 입력하세요.\n(http:// 또는 https://로 시작해야 합니다)")
            return
        
        item = DLItem(url=url)
        item.start_time = self.dl_start_time.get().strip() or None
        item.end_time = self.dl_end_time.get().strip() or None
        item.auto_subtitle = self.dl_auto_subtitle.get()
        
        self.dl_queue.append(item)
        self._update_dl_tree()
        
        # 입력 필드 초기화
        self.dl_url_entry.delete(0, tk.END)
        self.dl_start_time.delete(0, tk.END)
        self.dl_end_time.delete(0, tk.END)
        
        self._log(f"대기열 추가: {url[:50]}")
    
    def _extract_playlist(self):
        """플레이리스트 추출"""
        url = self.dl_url_entry.get().strip()
        if not url:
            messagebox.showwarning("경고", "URL을 입력하세요.")
            return
        
        self._update_status("플레이리스트 추출 중...")
        
        # 메인 스레드에서 tkinter 변수 값 미리 가져오기
        auto_subtitle = self.dl_auto_subtitle.get()
        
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
                    item = DLItem(
                        url=item_data['url'],
                        title=item_data['title']
                    )
                    item.auto_subtitle = auto_subtitle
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
        """다운로드 시작"""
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
        
        # 메인 스레드에서 tkinter 변수 값 미리 가져오기
        quality = self.dl_quality.get()
        skip_existing = self.dl_skip_existing.get()
        auto_subtitle = self.dl_auto_subtitle.get()
        
        def run():
            self.downloader.download_queue(
                self.dl_queue, 
                quality, 
                skip_existing,
                auto_subtitle_callback=self._auto_add_to_transcribe if auto_subtitle else None
            )
        
        threading.Thread(target=run, daemon=True).start()
    
    def _stop_download(self):
        """다운로드 중지"""
        if self.downloader:
            self.downloader.cancel()
        self.is_downloading = False
        self._update_status("중지됨")
    
    def _on_download_complete(self, ok: int, fail: int):
        """다운로드 완료 콜백 (워커 스레드에서 호출됨)"""
        def _complete_on_main():
            self.is_downloading = False
            self._update_status(f"완료: 성공 {ok}, 실패 {fail}")
            self._update_dl_tree()
            play_sound('ok' if fail == 0 else 'err')
        self.root.after(0, _complete_on_main)
    
    def _auto_add_to_transcribe(self, completed_items: List[DLItem]):
        """자동 자막 생성 대기열 추가 (워커 스레드에서 호출됨)"""
        # 데이터를 미리 준비하고 UI 업데이트는 메인 스레드에서 수행
        new_items = []
        for item in completed_items:
            if item.output and os.path.exists(item.output):
                new_items.append(TRItem(filepath=item.output))

        def _add_on_main_thread():
            self.tr_queue.extend(new_items)
            self._update_tr_tree()
            self._log(f"자막 생성 대기열에 {len(new_items)}개 추가됨")
            if not self.is_transcribing:
                self.root.after(1000, self._start_transcribe)

        self.root.after(0, _add_on_main_thread)
    
    # ========== 검색 기능 ==========
    
    def _do_search(self):
        """유튜브 검색 수행"""
        query = self.search_entry.get().strip()
        if not query:
            return
        
        self._update_status(f"검색 중: {query}")
        
        # 메인 스레드에서 API 키 가져오기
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
        """검색 결과 트리 업데이트"""
        for item in self.search_tree.get_children():
            self.search_tree.delete(item)
        
        for result in self.search_results:
            self.search_tree.insert('', tk.END, values=(
                result.title[:55],
                result.channel[:15],
                result.upload_date,
                result.duration,
                result.view_count
            ))
    
    def _sort_search(self, column: str, reverse: Optional[bool] = None):
        """검색 결과 정렬"""
        if not self.search_results:
            return
        
        # 정렬 방향 결정
        if reverse is None:
            if self.search_sort_column == column:
                self.search_sort_reverse = not self.search_sort_reverse
            else:
                self.search_sort_reverse = False
        else:
            self.search_sort_reverse = reverse
        
        self.search_sort_column = column
        
        # 정렬 키 함수
        def sort_key(item):
            if column == 'title':
                return item.title.lower()
            elif column == 'channel':
                return item.channel.lower()
            elif column == 'upload_date':
                return item.upload_timestamp
            elif column == 'duration':
                # 시간 문자열을 초로 변환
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
                # 조회수 문자열을 숫자로 변환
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
        """선택한 검색 결과를 다운로드 대기열에 추가"""
        selection = self.search_tree.selection()
        if not selection:
            return
        
        for sel in selection:
            idx = self.search_tree.index(sel)
            if idx < len(self.search_results):
                result = self.search_results[idx]
                item = DLItem(url=result.url, title=result.title)
                item.auto_subtitle = self.dl_auto_subtitle.get()
                self.dl_queue.append(item)
        
        self._update_dl_tree()
        self._log(f"검색 결과 {len(selection)}개 대기열에 추가")
    
    def _add_all_search_to_queue(self):
        """모든 검색 결과를 대기열에 추가"""
        for result in self.search_results:
            item = DLItem(url=result.url, title=result.title)
            item.auto_subtitle = self.dl_auto_subtitle.get()
            self.dl_queue.append(item)
        
        self._update_dl_tree()
        self._log(f"검색 결과 {len(self.search_results)}개 전체 대기열에 추가")
    
    # ========== 자막 생성 기능 ==========
    
    def _select_tr_files(self):
        """자막 생성용 파일 선택"""
        filetypes = [
            ("미디어 파일", " ".join(f"*{ext}" for ext in Config.SUPPORTED_EXT)),
            ("모든 파일", "*.*")
        ]
        files = filedialog.askopenfilenames(filetypes=filetypes)
        for filepath in files:
            self._add_to_tr_queue(filepath)
    
    def _select_tr_folder(self):
        """자막 생성용 폴더 선택"""
        folder = filedialog.askdirectory()
        if folder:
            for filename in os.listdir(folder):
                ext = os.path.splitext(filename)[1].lower()
                if ext in Config.SUPPORTED_EXT:
                    self._add_to_tr_queue(os.path.join(folder, filename))
    
    def _add_to_tr_queue(self, filepath: str):
        """자막 생성 대기열에 추가"""
        # 중복 체크
        if any(i.filepath == filepath for i in self.tr_queue):
            return
        
        item = TRItem(filepath=filepath)
        item.start_time = self.tr_start_time.get().strip() or None
        item.end_time = self.tr_end_time.get().strip() or None
        
        self.tr_queue.append(item)
        self._update_tr_tree()
    
    def _add_to_tr_queue_btn(self):
        """대기열 추가 버튼 클릭"""
        self._select_tr_files()
    
    def _start_transcribe(self):
        """자막 생성 시작"""
        pending = [i for i in self.tr_queue if i.status == Status.PENDING]
        if not pending:
            messagebox.showinfo("알림", "변환할 항목이 없습니다.")
            return
        
        if self.is_transcribing:
            return
        
        self.is_transcribing = True
        
        # 선택된 형식
        formats = [fmt for fmt, var in self.tr_formats.items() if var.get()]
        if not formats:
            formats = ['SRT']
        
        # 언어 파싱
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
        
        # 메인 스레드에서 tkinter 변수 값 미리 가져오기
        model_name = self.tr_model.get()
        inc_timestamp = self.tr_timestamp.get()
        do_diarization = self.tr_diarization.get()
        do_translation = self.tr_translation.get()
        trans_target = self.tr_trans_target.get()
        auto_upload = self.auto_upload.get()
        cloud_service = self.cloud_service.get()
        
        def run():
            cloud_callback = None
            if auto_upload and cloud_service != '없음':
                # 클로저로 cloud_service 값을 캡처하여 스레드 안전하게 전달
                cloud_callback = lambda items: self._upload_completed_files(items, cloud_service)

            self.transcriber.transcribe_queue(
                self.tr_queue,
                model_name=model_name,
                lang=lang,
                formats=formats,
                inc_timestamp=inc_timestamp,
                do_diarization=do_diarization,
                do_translation=do_translation,
                trans_target=trans_target,
                cloud_upload_callback=cloud_callback
            )
        
        threading.Thread(target=run, daemon=True).start()
    
    def _stop_transcribe(self):
        """자막 생성 중지"""
        if self.transcriber:
            self.transcriber.cancel()
        self.is_transcribing = False
        self._update_status("중지됨")
    
    def _unload_models(self):
        """모델 언로드"""
        if self.transcriber:
            self.transcriber.unload_models()
        self._log("모델 언로드됨")
        self._update_status("모델 언로드됨")
    
    def _on_transcribe_complete(self, ok: int, fail: int, total_time: float):
        """자막 생성 완료 콜백 (워커 스레드에서 호출됨)"""
        from utils import fmt_duration
        def _complete_on_main():
            self.is_transcribing = False
            self._update_status(f"완료: 성공 {ok}, 실패 {fail} ({fmt_duration(total_time)})")
            self._update_tr_tree()
            play_sound('ok' if fail == 0 else 'err')
        self.root.after(0, _complete_on_main)
    
    def _on_speakers_detected(self, item: TRItem, speakers: List[str]):
        """화자 감지 콜백 (워커 스레드에서 호출됨)"""
        # speaker_map 업데이트는 데이터 조작이므로 스레드 안전하게 처리
        def _update_on_main():
            if self.transcriber:
                for speaker in speakers:
                    if speaker in self.transcriber.global_speaker_map:
                        item.speaker_map[speaker] = self.transcriber.global_speaker_map[speaker]
        self.root.after(0, _update_on_main)
    
    def _edit_speaker_names(self):
        """화자 이름 편집 다이얼로그"""
        selection = self.tr_tree.selection()
        if not selection:
            # 전역 화자 이름 편집
            self._edit_global_speaker_names()
            return
        
        idx = self.tr_tree.index(selection[0])
        if idx >= len(self.tr_queue):
            return
        
        item = self.tr_queue[idx]
        
        # 다이얼로그 생성
        dialog = tk.Toplevel(self.root)
        dialog.title("화자 이름 편집")
        dialog.geometry("400x300")
        dialog.transient(self.root)
        dialog.grab_set()
        
        ttk.Label(dialog, text=f"파일: {item.filename}").pack(pady=10)
        
        # 화자 목록
        frame = ttk.Frame(dialog)
        frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        entries = {}
        speakers = list(item.speaker_map.keys()) if item.speaker_map else ['SPEAKER_00', 'SPEAKER_01']
        
        for i, speaker in enumerate(speakers):
            row = ttk.Frame(frame)
            row.pack(fill=tk.X, pady=2)
            
            ttk.Label(row, text=f"{speaker}:").pack(side=tk.LEFT)
            entry = ttk.Entry(row)
            entry.insert(0, item.speaker_map.get(speaker, speaker))
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
            entries[speaker] = entry
        
        def save():
            for speaker, entry in entries.items():
                name = entry.get().strip()
                if name and name != speaker:
                    item.speaker_map[speaker] = name
            dialog.destroy()
        
        ttk.Button(dialog, text="저장", command=save).pack(pady=10)
    
    def _edit_global_speaker_names(self):
        """전역 화자 이름 편집"""
        if not self.transcriber:
            self.transcriber = Transcriber(
                save_path=self.settings.get('save_path', ''),
                on_log=self._log
            )
        
        dialog = tk.Toplevel(self.root)
        dialog.title("전역 화자 이름 설정")
        dialog.geometry("400x350")
        dialog.transient(self.root)
        dialog.grab_set()
        
        ttk.Label(dialog, text="자주 사용하는 화자 이름을 미리 설정하세요").pack(pady=10)
        
        frame = ttk.Frame(dialog)
        frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        entries = {}
        default_speakers = ['SPEAKER_00', 'SPEAKER_01', 'SPEAKER_02', 'SPEAKER_03']
        
        for speaker in default_speakers:
            row = ttk.Frame(frame)
            row.pack(fill=tk.X, pady=2)
            
            ttk.Label(row, text=f"{speaker}:").pack(side=tk.LEFT)
            entry = ttk.Entry(row)
            entry.insert(0, self.transcriber.global_speaker_map.get(speaker, ''))
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
            entries[speaker] = entry
        
        def save():
            new_map = {}
            for speaker, entry in entries.items():
                name = entry.get().strip()
                if name:
                    new_map[speaker] = name
            self.transcriber.save_speaker_map(new_map)
            self._log("전역 화자 이름 저장됨")
            dialog.destroy()
        
        ttk.Button(dialog, text="저장", command=save).pack(pady=10)
    
    # ========== 클라우드 기능 ==========
    
    def _auth_gdrive(self):
        """Google Drive 인증"""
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
        """Dropbox 인증"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Dropbox 인증")
        dialog.geometry("400x150")
        dialog.transient(self.root)
        dialog.grab_set()
        
        ttk.Label(dialog, text="Dropbox 액세스 토큰을 입력하세요:").pack(pady=10)
        
        token_entry = ttk.Entry(dialog, width=50)
        token_entry.pack(padx=20, pady=5)
        
        def auth():
            token = token_entry.get().strip()
            if token:
                if self.cloud_uploader.authenticate_dropbox(token):
                    messagebox.showinfo("성공", "Dropbox 인증 완료")
                    self._update_cloud_status()
                    dialog.destroy()
                else:
                    messagebox.showerror("실패", "Dropbox 인증 실패")
        
        ttk.Button(dialog, text="인증", command=auth).pack(pady=10)
    
    def _update_cloud_status(self):
        """클라우드 상태 업데이트"""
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
        """완료된 파일 클라우드 업로드 (워커 스레드에서 호출될 수 있음)"""
        if service is None:
            # cloud_service.get()은 Tkinter 위젯이므로 메인 스레드에서만 접근
            def _get_service_and_upload():
                svc = self.cloud_service.get()
                self._do_cloud_upload(completed_items, svc)
            self.root.after(0, _get_service_and_upload)
            return

        self._do_cloud_upload(completed_items, service)

    def _do_cloud_upload(self, completed_items: List[TRItem], service: str):
        """실제 클라우드 업로드 수행"""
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
    
    # ========== UI 업데이트 ==========
    
    def _update_dl_tree(self):
        """다운로드 대기열 트리 업데이트"""
        for item in self.dl_tree.get_children():
            self.dl_tree.delete(item)
        
        for dl_item in self.dl_queue:
            title = dl_item.title[:Config.MAX_TITLE_DISPLAY]
            status = dl_item.status.value
            progress = f"{dl_item.progress:.0f}%" if dl_item.progress > 0 else ""
            speed = dl_item.speed
            
            item_id = self.dl_tree.insert('', tk.END, values=(title, status, progress, speed))
            
            # 상태별 색상
            if dl_item.status == Status.COMPLETED:
                self.dl_tree.item(item_id, tags=('completed',))
            elif dl_item.status == Status.FAILED:
                self.dl_tree.item(item_id, tags=('failed',))
            elif dl_item.status == Status.DOWNLOADING:
                self.dl_tree.item(item_id, tags=('active',))
        

    def _update_tr_tree(self):
        """자막 생성 대기열 트리 업데이트"""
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
        """개별 항목 진행률 업데이트 (개별 셀 + 메인 프로그레스바)"""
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
        """진행률 바 업데이트 (활성 작업 기준)"""
        def update():
            if self.is_downloading:
                self.dl_progress['value'] = value
            if self.is_transcribing:
                self.tr_progress['value'] = value
        self.root.after(0, update)
    
    def _update_status(self, text: str):
        """상태 레이블 업데이트"""
        self.root.after(0, lambda: self.status_label.configure(text=text))
    
    def _update_detail(self, detail: dict):
        """상세 정보 업데이트"""
        stage = detail.get('stage', '')
        elapsed = detail.get('elapsed', 0)
        
        from utils import fmt_duration
        text = f"{stage} | 경과: {fmt_duration(elapsed)}"
        self.root.after(0, lambda: self.detail_label.configure(text=text))
    
    def _update_preview(self, text: str):
        """미리보기 업데이트"""
        self.root.after(0, lambda: self.tr_preview.configure(text=text[:200]))
    
    def _update_segments(self, done: int, total):
        """세그먼트 정보 업데이트"""
        pass  # 트리에서 이미 표시됨
    
    def _log(self, message: str):
        """로그 출력 (GUI 콜백 메시지를 파일/콘솔 로그로도 기록)"""
        logger.info(message)
    
    # ========== 대기열 관리 ==========
    
    def _remove_selected_dl(self):
        """선택한 다운로드 항목 삭제"""
        selection = self.dl_tree.selection()
        indices = [self.dl_tree.index(s) for s in selection]
        for idx in sorted(indices, reverse=True):
            if idx < len(self.dl_queue):
                del self.dl_queue[idx]
        self._update_dl_tree()
    
    def _clear_completed_dl(self):
        """완료된 다운로드 항목 삭제"""
        self.dl_queue = [i for i in self.dl_queue if i.status != Status.COMPLETED]
        self._update_dl_tree()
    
    def _clear_all_dl(self):
        """모든 다운로드 항목 삭제"""
        if messagebox.askyesno("확인", "모든 항목을 삭제하시겠습니까?"):
            self.dl_queue.clear()
            self._update_dl_tree()
    
    def _remove_selected_tr(self):
        """선택한 자막 항목 삭제"""
        selection = self.tr_tree.selection()
        indices = [self.tr_tree.index(s) for s in selection]
        for idx in sorted(indices, reverse=True):
            if idx < len(self.tr_queue):
                del self.tr_queue[idx]
        self._update_tr_tree()
    
    def _clear_completed_tr(self):
        """완료된 자막 항목 삭제"""
        self.tr_queue = [i for i in self.tr_queue if i.status != Status.COMPLETED]
        self._update_tr_tree()
    
    def _clear_all_tr(self):
        """모든 자막 항목 삭제"""
        if messagebox.askyesno("확인", "모든 항목을 삭제하시겠습니까?"):
            self.tr_queue.clear()
            self._update_tr_tree()
    
    def _open_dl_folder(self):
        """다운로드 폴더 열기"""
        path = self.settings.get('save_path', '')
        if path and os.path.isdir(path):
            open_file(path)
    
    # ========== 설정 ==========
    
    def _browse_save_path(self):
        """저장 경로 선택"""
        path = filedialog.askdirectory()
        if path:
            self.save_path_entry.delete(0, tk.END)
            self.save_path_entry.insert(0, path)
    
    def _browse_cookie_path(self):
        """쿠키 파일 선택"""
        path = filedialog.askopenfilename(filetypes=[("텍스트 파일", "*.txt"), ("모든 파일", "*.*")])
        if path:
            self.cookie_path_entry.delete(0, tk.END)
            self.cookie_path_entry.insert(0, path)
    
    def _test_youtube_api(self):
        """YouTube API 키 테스트"""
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
                # 간단한 테스트 요청
                base_url = 'https://www.googleapis.com/youtube/v3/search'
                params = {
                    'part': 'snippet',
                    'q': 'test',
                    'type': 'video',
                    'maxResults': 1,
                    'key': api_key
                }
                url = f"{base_url}?{urllib.parse.urlencode(params)}"
                
                with urllib.request.urlopen(url, timeout=10) as response:
                    data = json.loads(response.read().decode())
                
                if 'items' in data:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "성공", "YouTube API 키가 정상적으로 작동합니다!\n검색 결과에 날짜가 표시됩니다."))
                else:
                    self.root.after(0, lambda: messagebox.showerror(
                        "실패", "API 응답이 예상과 다릅니다."))
                    
            except urllib.error.HTTPError as e:
                error_msg = f"HTTP 오류 {e.code}"
                if e.code == 400:
                    error_msg = "API 키가 잘못되었습니다."
                elif e.code == 403:
                    error_msg = "API 키가 비활성화되었거나 할당량을 초과했습니다."
                self.root.after(0, lambda: messagebox.showerror("실패", error_msg))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "실패", f"테스트 실패: {str(e)[:100]}"))
        
        threading.Thread(target=test, daemon=True).start()
        self._update_status("API 키 테스트 중...")
    
    def _auto_save_settings(self, *args):
        """설정 변경 시 자동 저장 (메시지 없음)"""
        self._collect_settings()
        json_save(Config.CONFIG_FILE, self.settings)

    def _collect_settings(self):
        """현재 UI 위젯에서 설정값 수집"""
        # BooleanVar / StringVar - 항상 안전
        self.settings['quality'] = self.dl_quality.get()
        self.settings['skip_existing'] = self.dl_skip_existing.get()
        self.settings['auto_subtitle'] = self.dl_auto_subtitle.get()
        self.settings['whisper_model'] = self.tr_model.get()
        self.settings['language'] = self.tr_lang.get()
        self.settings['output_formats'] = [fmt for fmt, var in self.tr_formats.items() if var.get()]
        self.settings['include_timestamp'] = self.tr_timestamp.get()
        self.settings['diarization'] = self.tr_diarization.get()
        self.settings['translation'] = self.tr_translation.get()
        self.settings['trans_target'] = self.tr_trans_target.get()
        self.settings['theme'] = self.theme_var.get()
        self.settings['cloud_service'] = self.cloud_service.get()
        self.settings['auto_upload'] = self.auto_upload.get()

        # Entry 위젯 - 안전하게 접근
        for attr, key in [('save_path_entry', 'save_path'),
                          ('cookie_path_entry', 'cookie_path'),
                          ('hf_token_entry', 'hf_token'),
                          ('youtube_api_entry', 'youtube_api_key')]:
            try:
                self.settings[key] = getattr(self, attr).get()
            except Exception:
                pass

    def _save_settings(self):
        """설정 저장 (버튼 클릭)"""
        self._collect_settings()
        json_save(Config.CONFIG_FILE, self.settings)
        messagebox.showinfo("저장", "설정이 저장되었습니다.")
    
    def _load_queue(self):
        """저장된 대기열 로드"""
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
        """대기열 저장"""
        data = {
            'downloads': [i.to_dict() for i in self.dl_queue],
            'transcribes': [i.to_dict() for i in self.tr_queue]
        }
        json_save(Config.QUEUE_FILE, data)
    
    def _on_close(self):
        """종료 핸들러"""
        if self.is_downloading and self.downloader:
            self.downloader.cancel()
        if self.is_transcribing and self.transcriber:
            self.transcriber.cancel()
        self._save_queue()
        self._auto_save_settings()
        self.root.destroy()


