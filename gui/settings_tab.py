#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""설정 탭 UI 모듈"""

import tkinter as tk
from tkinter import ttk

from config import Config
from dependencies import deps


def create_settings_tab(app):
    """설정 탭 생성"""
    tab = ttk.Frame(app.notebook)
    app.notebook.add(tab, text="⚙️ 설정")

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

    def on_canvas_configure(event):
        canvas.itemconfigure(canvas_window, width=event.width)
    canvas.bind('<Configure>', on_canvas_configure)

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

    app.save_path_entry = ttk.Entry(path_row)
    app.save_path_entry.insert(0, app.settings.get('save_path', ''))
    app.save_path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    ttk.Button(path_row, text="찾아보기",
               command=app._browse_save_path).pack(side=tk.LEFT)

    # === 쿠키 설정 ===
    cookie_frame = ttk.LabelFrame(scrollable_frame, text="쿠키 설정 (로그인 필요 영상용)", padding=10)
    cookie_frame.pack(fill=tk.X, padx=10, pady=5)

    cookie_row = ttk.Frame(cookie_frame)
    cookie_row.pack(fill=tk.X)

    app.cookie_path_entry = ttk.Entry(cookie_row)
    app.cookie_path_entry.insert(0, app.settings.get('cookie_path', ''))
    app.cookie_path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    ttk.Button(cookie_row, text="찾아보기",
               command=app._browse_cookie_path).pack(side=tk.LEFT)

    # === 테마 설정 ===
    theme_frame = ttk.LabelFrame(scrollable_frame, text="테마", padding=10)
    theme_frame.pack(fill=tk.X, padx=10, pady=5)

    app.theme_var = tk.StringVar(value=app.settings.get('theme', 'system'))

    themes = [('시스템 설정', 'system'), ('라이트', 'light'), ('다크', 'dark')]
    for text, value in themes:
        ttk.Radiobutton(theme_frame, text=text, variable=app.theme_var,
                       value=value, command=app._change_theme).pack(side=tk.LEFT, padx=10)

    # === 클라우드 설정 ===
    cloud_frame = ttk.LabelFrame(scrollable_frame, text="클라우드 업로드", padding=10)
    cloud_frame.pack(fill=tk.X, padx=10, pady=5)

    cloud_row1 = ttk.Frame(cloud_frame)
    cloud_row1.pack(fill=tk.X, pady=2)

    ttk.Label(cloud_row1, text="서비스:").pack(side=tk.LEFT)
    app.cloud_service = ttk.Combobox(cloud_row1, values=Config.CLOUD_SERVICES,
                                      width=15, state='readonly')
    app.cloud_service.set(app.settings.get('cloud_service', '없음'))
    app.cloud_service.pack(side=tk.LEFT, padx=5)

    app.auto_upload = tk.BooleanVar(value=app.settings.get('auto_upload', False))
    ttk.Checkbutton(cloud_row1, text="작업 완료 후 자동 업로드",
                    variable=app.auto_upload).pack(side=tk.LEFT, padx=10)

    cloud_row2 = ttk.Frame(cloud_frame)
    cloud_row2.pack(fill=tk.X, pady=5)

    ttk.Button(cloud_row2, text="Google Drive 인증",
               command=app._auth_gdrive).pack(side=tk.LEFT, padx=2)
    ttk.Button(cloud_row2, text="Dropbox 인증",
               command=app._auth_dropbox).pack(side=tk.LEFT, padx=2)

    app.cloud_status_label = ttk.Label(cloud_row2, text="")
    app.cloud_status_label.pack(side=tk.LEFT, padx=10)
    app._update_cloud_status()

    # === YouTube API 키 ===
    yt_api_frame = ttk.LabelFrame(scrollable_frame, text="YouTube API 키 (검색 날짜 정보용)", padding=10)
    yt_api_frame.pack(fill=tk.X, padx=10, pady=5)

    yt_api_row = ttk.Frame(yt_api_frame)
    yt_api_row.pack(fill=tk.X)

    app.youtube_api_entry = ttk.Entry(yt_api_row, show='*')
    app.youtube_api_entry.insert(0, app.settings.get('youtube_api_key', ''))
    app.youtube_api_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

    ttk.Button(yt_api_row, text="테스트",
               command=app._test_youtube_api).pack(side=tk.LEFT, padx=2)

    ttk.Label(yt_api_frame, text="키가 없으면 검색 결과에 날짜가 표시되지 않습니다. Google Cloud Console에서 발급받으세요.",
              foreground=Config.COLORS['muted'], wraplength=500).pack(anchor='w', pady=2)

    # === HuggingFace 토큰 ===
    hf_frame = ttk.LabelFrame(scrollable_frame, text="HuggingFace 토큰 (화자 분리용)", padding=10)
    hf_frame.pack(fill=tk.X, padx=10, pady=5)

    app.hf_token_entry = ttk.Entry(hf_frame, show='*')
    app.hf_token_entry.insert(0, app.settings.get('hf_token', ''))
    app.hf_token_entry.pack(fill=tk.X, padx=5)

    # === 의존성 상태 ===
    dep_frame = ttk.LabelFrame(scrollable_frame, text="의존성 상태", padding=10)
    dep_frame.pack(fill=tk.X, padx=10, pady=5)

    dep_text = deps.get_status_text()
    ttk.Label(dep_frame, text=dep_text, justify=tk.LEFT).pack(anchor=tk.W)

    # === 저장 버튼 ===
    ttk.Button(scrollable_frame, text="💾 설정 저장",
               command=app._save_settings).pack(pady=20)

    bind_wheel(scrollable_frame)
