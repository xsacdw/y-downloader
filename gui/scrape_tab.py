#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""강의 스크래핑 탭 UI 모듈"""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from gui.scrollable import ScrollablePage
from config import Config, DLItem


def create_scrape_tab(app):
    """강의 스크래핑 탭 생성 — app은 App 인스턴스"""
    tab = ScrollablePage(app.notebook, "📚 강의 추출").body


    # === URL 입력 영역 ===
    input_frame = ttk.LabelFrame(tab, text="강의 페이지 URL", padding=10)
    input_frame.pack(fill=tk.X, padx=10, pady=5)

    url_row = ttk.Frame(input_frame)
    url_row.pack(fill=tk.X, pady=2)

    ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
    app.scrape_url_entry = ttk.Entry(url_row)
    app.scrape_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    btn_row = ttk.Frame(input_frame)
    btn_row.pack(fill=tk.X, pady=2)

    app.scrape_start_btn = ttk.Button(btn_row, text="강의 추출",
                                       command=app._start_scrape)
    app.scrape_start_btn.pack(side=tk.LEFT, padx=2)

    app.scrape_cancel_btn = ttk.Button(btn_row, text="취소",
                                        command=app._cancel_scrape, state=tk.DISABLED)
    app.scrape_cancel_btn.pack(side=tk.LEFT, padx=2)

    # === 결과 트리뷰 ===
    result_frame = ttk.LabelFrame(tab, text="강의 목록", padding=5)
    result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    # 전체 선택/해제
    check_row = ttk.Frame(result_frame)
    check_row.pack(fill=tk.X, pady=2)

    app.scrape_select_all_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(check_row, text="전체 선택/해제",
                     variable=app.scrape_select_all_var,
                     command=app._toggle_scrape_select_all).pack(side=tk.LEFT)

    # Treeview with checkboxes
    tree_frame = ttk.Frame(result_frame)
    tree_frame.pack(fill=tk.BOTH, expand=True)

    app.scrape_tree = ttk.Treeview(tree_frame,
                                    columns=("check", "title", "duration", "url"),
                                    show="tree headings", selectmode="none")
    app.scrape_tree.heading("#0", text="")
    app.scrape_tree.heading("check", text="")
    app.scrape_tree.heading("title", text="제목")
    app.scrape_tree.heading("duration", text="시간")
    app.scrape_tree.heading("url", text="URL")

    app.scrape_tree.column("#0", width=30, stretch=False)
    app.scrape_tree.column("check", width=30, stretch=False)
    app.scrape_tree.column("title", width=400)
    app.scrape_tree.column("duration", width=80, stretch=False)
    app.scrape_tree.column("url", width=300)

    scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL,
                               command=app.scrape_tree.yview)
    app.scrape_tree.configure(yscrollcommand=scrollbar.set)
    app.scrape_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    # Click to toggle check
    app.scrape_tree.bind("<Button-1>", app._on_scrape_tree_click)

    # Track checked items: set of item IDs
    app._scrape_checked = set()
    app._scrape_sections = []  # Current scraped data
    app._scrape_cancel_event = None

    # === 저장 경로 ===
    path_frame = ttk.LabelFrame(tab, text="다운로드 폴더", padding=5)
    path_frame.pack(fill=tk.X, padx=10, pady=2)

    path_row = ttk.Frame(path_frame)
    path_row.pack(fill=tk.X)

    app.scrape_save_path = ttk.Entry(path_row)
    app.scrape_save_path.insert(0, app.settings.get('save_path', ''))
    app.scrape_save_path.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    ttk.Button(path_row, text="찾아보기",
               command=app._browse_scrape_save_path).pack(side=tk.LEFT)

    # === 하단 버튼 ===
    action_row = ttk.Frame(tab)
    action_row.pack(fill=tk.X, padx=10, pady=5)

    ttk.Button(action_row, text="선택 항목 다운로드",
               command=app._scrape_to_download).pack(side=tk.LEFT, padx=2)
    ttk.Button(action_row, text="파일 저장",
               command=app._scrape_export).pack(side=tk.LEFT, padx=2)

    # Info label
    app.scrape_info_label = ttk.Label(action_row, text="")
    app.scrape_info_label.pack(side=tk.RIGHT, padx=5)
