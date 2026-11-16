#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""장면 이미지 추출 탭 UI 모듈"""

import tkinter as tk
from tkinter import ttk

from gui.scrollable import ScrollablePage
from config import Config


def create_frame_extract_tab(app):
    """장면 이미지 추출 탭 생성"""
    tab = ScrollablePage(app.notebook, "🖼 장면 이미지 추출").body


    input_frame = ttk.LabelFrame(tab, text="YouTube URL → 장면 이미지", padding=10)
    input_frame.pack(fill=tk.X, padx=10, pady=5)

    url_row = ttk.Frame(input_frame)
    url_row.pack(fill=tk.X, pady=2)

    ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
    app.scene_url_entry = ttk.Entry(url_row, takefocus=True)
    app.scene_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    app.scene_url_entry.bind("<Button-1>", lambda e: app.scene_url_entry.focus_set())
    app.scene_url_entry.bind("<Return>", lambda e: (app._start_scene_extract(), "break")[-1])
    ttk.Button(url_row, text="붙여넣기",
               command=app._paste_scene_url).pack(side=tk.LEFT, padx=2)

    path_row = ttk.Frame(input_frame)
    path_row.pack(fill=tk.X, pady=2)

    ttk.Label(path_row, text="장면 이미지 폴더:").pack(side=tk.LEFT)
    app.scene_save_path = ttk.Entry(path_row)
    app.scene_save_path.insert(
        0,
        app.settings.get("scene_save_path", app.settings.get("save_path", "")),
    )
    app.scene_save_path.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    ttk.Button(path_row, text="찾아보기",
               command=app._browse_scene_save_path).pack(side=tk.LEFT, padx=2)

    mode_row = ttk.Frame(input_frame)
    mode_row.pack(fill=tk.X, pady=2)

    ttk.Label(mode_row, text="추출 대상:").pack(side=tk.LEFT)
    app.scene_extract_mode = ttk.Combobox(
        mode_row,
        values=["전체 장면", "PPT 화면만"],
        width=12,
        state="readonly",
    )
    app.scene_extract_mode.set(app.settings.get("scene_extract_mode", "전체 장면"))
    app.scene_extract_mode.pack(side=tk.LEFT, padx=5)

    ttk.Label(
        input_frame,
        text="PPT 화면만은 텍스트/도형이 많은 정적인 화면을 우선 남기는 실험적 필터입니다.",
        foreground=Config.COLORS["muted"],
    ).pack(anchor=tk.W, pady=(6, 0))

    btn_row = ttk.Frame(tab)
    btn_row.pack(fill=tk.X, padx=10, pady=5)

    app.scene_start_btn = ttk.Button(
        btn_row,
        text="장면 이미지 추출",
        command=app._start_scene_extract,
    )
    app.scene_start_btn.pack(side=tk.LEFT, padx=2)

    app.scene_cancel_btn = ttk.Button(
        btn_row,
        text="취소",
        command=app._cancel_scene_extract,
        state=tk.DISABLED,
    )
    app.scene_cancel_btn.pack(side=tk.LEFT, padx=2)

    app.scene_status_label = ttk.Label(btn_row, text="")
    app.scene_status_label.pack(side=tk.RIGHT, padx=5)

    app.scene_progress = ttk.Progressbar(
        tab,
        mode="determinate",
        style="green.Horizontal.TProgressbar",
    )
    app.scene_progress.pack(fill=tk.X, padx=10, pady=5)

    info_frame = ttk.LabelFrame(tab, text="사용 방식", padding=10)
    info_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    ttk.Label(
        info_frame,
        text=(
            "1. 링크를 넣고 추출하면 장면 전환 후보 이미지가 먼저 임시로 만들어집니다.\n"
            "2. 동일한 이미지는 자동으로 제외됩니다.\n"
            "3. 완료 팝업에서 전체 선택하거나 필요한 이미지만 체크합니다.\n"
            "4. 선택한 이미지만 장면 이미지 폴더 안의 영상명별 폴더로 가져옵니다."
        ),
        justify=tk.LEFT,
    ).pack(anchor=tk.NW)
