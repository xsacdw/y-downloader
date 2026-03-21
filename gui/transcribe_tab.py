#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""자막 생성 탭 UI 모듈"""

import tkinter as tk
from tkinter import ttk

from config import Config, WHISPER_MODELS, DEFAULT_WHISPER_MODEL
from dependencies import deps


def create_transcribe_tab(app):
    """자막 생성 탭 생성"""
    tab = ttk.Frame(app.notebook)
    app.notebook.add(tab, text="📝 자막 생성")

    # === URL 입력 영역 ===
    url_frame = ttk.LabelFrame(tab, text="YouTube URL → 자막", padding=10)
    url_frame.pack(fill=tk.X, padx=10, pady=5)

    url_row = ttk.Frame(url_frame)
    url_row.pack(fill=tk.X)

    ttk.Label(url_row, text="URL:").pack(side=tk.LEFT)
    app.tr_url_entry = ttk.Entry(url_row)
    app.tr_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    ttk.Button(url_row, text="+ 추가",
               command=app._add_url_to_tr_queue).pack(side=tk.LEFT, padx=2)

    url_opt_row = ttk.Frame(url_frame)
    url_opt_row.pack(fill=tk.X, pady=(5, 0))

    app.tr_keep_audio = tk.BooleanVar(value=False)
    ttk.Checkbutton(url_opt_row, text="오디오 파일 보관",
                    variable=app.tr_keep_audio).pack(side=tk.LEFT, padx=5)
    app.tr_url_status = ttk.Label(url_opt_row, text="", foreground="gray")
    app.tr_url_status.pack(side=tk.LEFT, padx=10)

    # === 파일 선택 영역 ===
    file_frame = ttk.LabelFrame(tab, text="로컬 파일 선택", padding=10)
    file_frame.pack(fill=tk.X, padx=10, pady=5)

    file_row = ttk.Frame(file_frame)
    file_row.pack(fill=tk.X)

    ttk.Button(file_row, text="📁 파일 선택",
               command=app._select_tr_files).pack(side=tk.LEFT, padx=2)
    ttk.Button(file_row, text="📂 폴더 선택",
               command=app._select_tr_folder).pack(side=tk.LEFT, padx=2)

    # 드래그앤드롭 영역
    if app.dnd_enabled:
        app.tr_drop_zone = app._create_drop_zone(
            file_frame, "📂", "파일 / 폴더를 여기에 드래그하세요",
            "mp3, mp4, wav, m4a, flac, ogg, webm, mkv, avi, mov 지원",
            'DND_Files', app._on_file_drop
        )
        app.tr_drop_zone.pack(fill=tk.X, pady=(8, 2))

    # 구간 설정
    time_row = ttk.Frame(file_frame)
    time_row.pack(fill=tk.X, pady=5)

    ttk.Label(time_row, text="구간 (선택):").pack(side=tk.LEFT)
    ttk.Label(time_row, text="시작:").pack(side=tk.LEFT, padx=(10, 0))
    app.tr_start_time = ttk.Entry(time_row, width=10)
    app.tr_start_time.pack(side=tk.LEFT, padx=2)

    ttk.Label(time_row, text="종료:").pack(side=tk.LEFT, padx=(10, 0))
    app.tr_end_time = ttk.Entry(time_row, width=10)
    app.tr_end_time.pack(side=tk.LEFT, padx=2)

    # === 옵션 영역 ===
    opt_frame = ttk.LabelFrame(tab, text="변환 옵션", padding=10)
    opt_frame.pack(fill=tk.X, padx=10, pady=5)

    model_row = ttk.Frame(opt_frame)
    model_row.pack(fill=tk.X, pady=2)

    ttk.Label(model_row, text="Whisper 모델:").pack(side=tk.LEFT)
    model_labels = [v["label"] for v in WHISPER_MODELS.values()]
    app.tr_model = ttk.Combobox(model_row, values=model_labels, width=25, state='readonly')
    saved_key = app.settings.get('whisper_model', DEFAULT_WHISPER_MODEL)
    if saved_key in WHISPER_MODELS:
        app.tr_model.set(WHISPER_MODELS[saved_key]["label"])
    else:
        app.tr_model.set(WHISPER_MODELS[DEFAULT_WHISPER_MODEL]["label"])
    app.tr_model.pack(side=tk.LEFT, padx=5)

    ttk.Label(model_row, text="언어:").pack(side=tk.LEFT, padx=(20, 0))
    lang_values = [f"{v} ({k})" for k, v in Config.WHISPER_LANGS.items()]
    app.tr_lang = ttk.Combobox(model_row, values=lang_values, width=15, state='readonly')
    saved_lang = app.settings.get('language', '자동 (auto)')
    if saved_lang in Config.WHISPER_LANGS:
        saved_lang = f"{Config.WHISPER_LANGS[saved_lang]} ({saved_lang})"
    app.tr_lang.set(saved_lang)
    app.tr_lang.pack(side=tk.LEFT, padx=5)

    # 출력 형식
    fmt_row = ttk.Frame(opt_frame)
    fmt_row.pack(fill=tk.X, pady=5)

    ttk.Label(fmt_row, text="출력 형식:").pack(side=tk.LEFT)

    app.tr_formats = {}
    for fmt in Config.OUTPUT_FMTS:
        var = tk.BooleanVar(value=fmt in app.settings.get('output_formats', ['SRT', 'TXT']))
        app.tr_formats[fmt] = var
        ttk.Checkbutton(fmt_row, text=fmt, variable=var).pack(side=tk.LEFT, padx=5)

    # 추가 옵션
    extra_row = ttk.Frame(opt_frame)
    extra_row.pack(fill=tk.X, pady=2)

    app.tr_timestamp = tk.BooleanVar(value=app.settings.get('include_timestamp', True))
    ttk.Checkbutton(extra_row, text="타임스탬프 포함 (TXT)",
                    variable=app.tr_timestamp).pack(side=tk.LEFT, padx=5)

    app.tr_diarization = tk.BooleanVar(value=app.settings.get('diarization', False))
    diar_cb = ttk.Checkbutton(extra_row, text="화자 분리", variable=app.tr_diarization)
    diar_cb.pack(side=tk.LEFT, padx=5)
    if not deps.has_diarization:
        diar_cb.configure(state='disabled')

    app.tr_translation = tk.BooleanVar(value=app.settings.get('translation', False))
    trans_cb = ttk.Checkbutton(extra_row, text="번역", variable=app.tr_translation)
    trans_cb.pack(side=tk.LEFT, padx=5)
    if not deps.has_translator:
        trans_cb.configure(state='disabled')

    ttk.Label(extra_row, text="→").pack(side=tk.LEFT)
    trans_langs = ['en', 'ko', 'ja', 'zh-CN', 'es', 'fr', 'de']
    app.tr_trans_target = ttk.Combobox(extra_row, values=trans_langs, width=8, state='readonly')
    app.tr_trans_target.set(app.settings.get('trans_target', 'en'))
    app.tr_trans_target.pack(side=tk.LEFT, padx=2)

    # 버튼 행
    btn_row = ttk.Frame(opt_frame)
    btn_row.pack(fill=tk.X, pady=5)

    ttk.Button(btn_row, text="+ 대기열 추가",
               command=app._add_to_tr_queue_btn).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="▶ 시작",
               command=app._start_transcribe).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="⏹ 중지",
               command=app._stop_transcribe).pack(side=tk.LEFT, padx=2)
    ttk.Button(btn_row, text="🔄 모델 언로드",
               command=app._unload_models).pack(side=tk.LEFT, padx=2)

    # === 대기열 영역 ===
    queue_frame = ttk.LabelFrame(tab, text="자막 생성 대기열", padding=10)
    queue_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    columns = ('filename', 'status', 'progress', 'segments')
    app.tr_tree = ttk.Treeview(queue_frame, columns=columns, show='headings', height=8)

    app.tr_tree.heading('filename', text='파일명')
    app.tr_tree.heading('status', text='상태')
    app.tr_tree.heading('progress', text='진행률')
    app.tr_tree.heading('segments', text='세그먼트')

    app.tr_tree.column('filename', width=350)
    app.tr_tree.column('status', width=80, anchor='center')
    app.tr_tree.column('progress', width=100, anchor='center')
    app.tr_tree.column('segments', width=100, anchor='center')

    tr_scroll = ttk.Scrollbar(queue_frame, orient=tk.VERTICAL, command=app.tr_tree.yview)
    app.tr_tree.configure(yscrollcommand=tr_scroll.set)

    app.tr_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    tr_scroll.pack(side=tk.RIGHT, fill=tk.Y)

    app.tr_tree.tag_configure('completed', foreground=Config.COLORS['ok'])
    app.tr_tree.tag_configure('failed', foreground=Config.COLORS['err'])
    app.tr_tree.tag_configure('active', foreground=Config.COLORS['transcribe'])

    # 드래그앤드롭 바인딩
    if app.dnd_enabled:
        app._register_dnd_target(app.tr_tree, 'DND_Files', app._on_file_drop)
        app._register_dnd_target(queue_frame, 'DND_Files', app._on_file_drop)

    # 대기열 버튼
    queue_btn_row = ttk.Frame(tab)
    queue_btn_row.pack(fill=tk.X, padx=10, pady=2)

    ttk.Button(queue_btn_row, text="선택 삭제",
               command=app._remove_selected_tr).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="완료 항목 삭제",
               command=app._clear_completed_tr).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="전체 삭제",
               command=app._clear_all_tr).pack(side=tk.LEFT, padx=2)
    ttk.Button(queue_btn_row, text="✏️ 화자 이름 편집",
               command=app._edit_speaker_names).pack(side=tk.LEFT, padx=2)

    # 미리보기
    preview_frame = ttk.LabelFrame(tab, text="실시간 미리보기", padding=5)
    preview_frame.pack(fill=tk.X, padx=10, pady=5)

    app.tr_preview = ttk.Label(preview_frame, text="", wraplength=800)
    app.tr_preview.pack(fill=tk.X)

    # 진행률 바
    app.tr_progress = ttk.Progressbar(tab, mode='determinate',
                                       style='green.Horizontal.TProgressbar')
    app.tr_progress.pack(fill=tk.X, padx=10, pady=5)

    # URL 입력란 Enter 바인딩
    app.tr_url_entry.bind('<Return>', app._add_url_to_tr_queue)

    # 대기열 트리뷰 키 바인딩
    app.tr_tree.bind('<Return>', lambda e: app._start_transcribe())
    app.tr_tree.bind('<Delete>', app._on_tr_tree_delete)
    app.tr_tree.bind('<BackSpace>', app._on_tr_tree_delete)

    # Esc 중지 바인딩 (탭 전체)
    tab.bind_all('<Escape>', lambda e: app._stop_transcribe())

    # 기존 글로벌 Enter 바인딩
    tab.bind_all('<Return>', app._on_global_enter)
