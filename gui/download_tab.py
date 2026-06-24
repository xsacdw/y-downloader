#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""다운로드 탭 UI 모듈"""

import tkinter as tk
from tkinter import ttk

from config import Config, Status


def create_download_tab(app):
    """다운로드 탭 생성 — app은 App 인스턴스"""
    tab = ttk.Frame(app.notebook)
    app.notebook.add(tab, text="📥 다운로드")

    # === URL 입력 영역 ===
    input_frame = ttk.LabelFrame(tab, text="URL 입력", padding=10)
    input_frame.pack(fill=tk.X, padx=10, pady=5)

    url_row = ttk.Frame(input_frame)
    url_row.pack(fill=tk.X, pady=2)

    ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
    app.dl_url_entry = ttk.Entry(url_row, takefocus=True)
    app.dl_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    app.dl_url_entry.bind('<Button-1>', lambda e: app.dl_url_entry.focus_set())
    app.dl_url_entry.bind('<Return>', lambda e: app._add_to_dl_queue())

    # 구간 설정
    time_row = ttk.Frame(input_frame)
    time_row.pack(fill=tk.X, pady=2)

    ttk.Label(time_row, text="시작:").pack(side=tk.LEFT)
    app.dl_start_time = ttk.Entry(time_row, width=10, takefocus=True)
    app.dl_start_time.pack(side=tk.LEFT, padx=2)
    app.dl_start_time.bind('<Button-1>', lambda e: app.dl_start_time.focus_set())
    app.dl_start_time.insert(0, "")

    ttk.Label(time_row, text="종료:").pack(side=tk.LEFT, padx=(10, 0))
    app.dl_end_time = ttk.Entry(time_row, width=10, takefocus=True)
    app.dl_end_time.pack(side=tk.LEFT, padx=2)
    app.dl_end_time.bind('<Button-1>', lambda e: app.dl_end_time.focus_set())

    ttk.Label(time_row, text="(HH:MM:SS 또는 MM:SS)",
              foreground=Config.COLORS['muted']).pack(side=tk.LEFT, padx=10)

    # 옵션 행
    opt_row = ttk.Frame(input_frame)
    opt_row.pack(fill=tk.X, pady=5)

    ttk.Label(opt_row, text="화질:").pack(side=tk.LEFT)
    app.dl_quality = ttk.Combobox(opt_row, values=list(Config.QUALITY_FORMATS.keys()),
                                   width=10, state='readonly')
    app.dl_quality.set(app.settings.get('quality', '1080p'))
    app.dl_quality.pack(side=tk.LEFT, padx=5)

    app.dl_auto_subtitle = tk.BooleanVar(value=app.settings.get('auto_subtitle', False))
    ttk.Checkbutton(opt_row, text="완료 후 자막 생성",
                    variable=app.dl_auto_subtitle).pack(side=tk.LEFT, padx=10)

    app.dl_auto_scene = tk.BooleanVar(value=app.settings.get('auto_scene_extract', False))
    ttk.Checkbutton(opt_row, text="완료 후 장면 이미지 추출",
                    variable=app.dl_auto_scene).pack(side=tk.LEFT, padx=10)

    app.dl_skip_existing = tk.BooleanVar(value=app.settings.get('skip_existing', True))
    ttk.Checkbutton(opt_row, text="중복 건너뛰기",
                    variable=app.dl_skip_existing).pack(side=tk.LEFT, padx=10)

    # 버튼 행
    btn_row = ttk.Frame(input_frame)
    btn_row.pack(fill=tk.X, pady=5)

    ttk.Button(btn_row, text="+ 대기열 추가",
               command=app._add_to_dl_queue).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="📺 채널/플레이리스트 탐색",
               command=app._extract_playlist).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="▶ 시작",
               command=app._start_download).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="⏹ 중지",
               command=app._stop_download).pack(side=tk.LEFT, padx=2)

    # === 대기열 영역 ===
    queue_frame = ttk.LabelFrame(tab, text="다운로드 대기열", padding=10)
    queue_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    columns = ('title', 'status', 'progress', 'speed')
    app.dl_tree = ttk.Treeview(queue_frame, columns=columns, show='headings', height=10)

    app.dl_tree.heading('title', text='제목')
    app.dl_tree.heading('status', text='상태')
    app.dl_tree.heading('progress', text='진행률')
    app.dl_tree.heading('speed', text='속도')

    app.dl_tree.column('title', width=400)
    app.dl_tree.column('status', width=80, anchor='center')
    app.dl_tree.column('progress', width=100, anchor='center')
    app.dl_tree.column('speed', width=100, anchor='center')

    dl_scroll = ttk.Scrollbar(queue_frame, orient=tk.VERTICAL, command=app.dl_tree.yview)
    app.dl_tree.configure(yscrollcommand=dl_scroll.set)

    app.dl_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    dl_scroll.pack(side=tk.RIGHT, fill=tk.Y)

    app.dl_tree.tag_configure('completed', foreground=Config.COLORS['ok'])
    app.dl_tree.tag_configure('failed', foreground=Config.COLORS['err'])
    app.dl_tree.tag_configure('active', foreground=Config.COLORS['info'])

    # 대기열 트리뷰 키 바인딩
    app.dl_tree.bind('<Return>', lambda e: app._start_download())
    app.dl_tree.bind('<Delete>', app._on_dl_tree_delete)
    app.dl_tree.bind('<BackSpace>', app._on_dl_tree_delete)

    # 대기열 버튼
    queue_btn_row = ttk.Frame(tab)
    queue_btn_row.pack(fill=tk.X, padx=10, pady=5)

    ttk.Button(queue_btn_row, text="선택 삭제",
               command=app._remove_selected_dl).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="완료 항목 삭제",
               command=app._clear_completed_dl).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="전체 삭제",
               command=app._clear_all_dl).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="📂 폴더 열기",
               command=app._open_dl_folder).pack(side=tk.RIGHT, padx=2)

    # 진행률 바
    app.dl_progress = ttk.Progressbar(tab, mode='determinate',
                                       style='green.Horizontal.TProgressbar')
    app.dl_progress.pack(fill=tk.X, padx=10, pady=5)
