#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""검색 탭 UI 모듈"""

import tkinter as tk
from tkinter import ttk
from typing import List

from gui.scrollable import ScrollablePage
from config import SearchResult


def create_search_tab(app):
    """검색 탭 생성"""
    tab = ScrollablePage(app.notebook, "🔍 검색").body


    # 검색 입력
    search_frame = ttk.LabelFrame(tab, text="유튜브 검색", padding=10)
    search_frame.pack(fill=tk.X, padx=10, pady=5)

    search_row = ttk.Frame(search_frame)
    search_row.pack(fill=tk.X)

    ttk.Label(search_row, text="검색어:").pack(side=tk.LEFT)
    app.search_entry = ttk.Entry(search_row)
    app.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    app.search_entry.bind('<Return>', lambda e: app._do_search())

    ttk.Button(search_row, text="검색", command=app._do_search).pack(side=tk.LEFT, padx=2)

    # 검색 결과
    result_frame = ttk.LabelFrame(tab, text="검색 결과", padding=10)
    result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    columns = ('title', 'channel', 'upload_date', 'duration', 'views')
    app.search_tree = ttk.Treeview(result_frame, columns=columns, show='headings', height=15)

    app.search_tree.heading('title', text='제목', command=lambda: app._sort_search('title'))
    app.search_tree.heading('channel', text='채널', command=lambda: app._sort_search('channel'))
    app.search_tree.heading('upload_date', text='업로드', command=lambda: app._sort_search('upload_date'))
    app.search_tree.heading('duration', text='길이', command=lambda: app._sort_search('duration'))
    app.search_tree.heading('views', text='조회수', command=lambda: app._sort_search('views'))

    app.search_tree.column('title', width=195)
    app.search_tree.column('channel', width=108)
    app.search_tree.column('upload_date', width=90, anchor='center', stretch=False)
    app.search_tree.column('duration', width=70, anchor='center', stretch=False)
    app.search_tree.column('views', width=70, anchor='center', stretch=False)

    search_scroll = ttk.Scrollbar(result_frame, orient=tk.VERTICAL, command=app.search_tree.yview)
    app.search_tree.configure(yscrollcommand=search_scroll.set)

    app.search_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    search_scroll.pack(side=tk.RIGHT, fill=tk.Y)

    app.search_tree.bind('<Double-1>', lambda e: app._add_search_to_queue())

    app.search_results: List[SearchResult] = []
    app.search_sort_column = None
    app.search_sort_reverse = False

    # 정렬 버튼 행
    sort_row = ttk.Frame(tab)
    sort_row.pack(fill=tk.X, padx=10, pady=2)

    ttk.Label(sort_row, text="정렬:").pack(side=tk.LEFT)
    ttk.Button(sort_row, text="↑ 날짜 오름차순 (오래된 순)",
               command=lambda: app._sort_search('upload_date', False)).pack(side=tk.LEFT, padx=2)
    ttk.Button(sort_row, text="↓ 날짜 내림차순 (최신 순)",
               command=lambda: app._sort_search('upload_date', True)).pack(side=tk.LEFT, padx=2)
    ttk.Button(sort_row, text="↓ 조회수 순",
               command=lambda: app._sort_search('views', True)).pack(side=tk.LEFT, padx=2)

    # 버튼
    btn_row = ttk.Frame(tab)
    btn_row.pack(fill=tk.X, padx=10, pady=5)

    ttk.Button(btn_row, text="선택 항목 다운로드 대기열에 추가",
               command=app._add_search_to_queue).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="전체 추가",
               command=app._add_all_search_to_queue).pack(side=tk.LEFT, padx=2)
