#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""다이얼로그 모듈"""

import tkinter as tk
from tkinter import ttk

from gui.scrollable import ScrollablePage


def show_speaker_edit_dialog(root, item, on_save=None):
    """항목별 화자 이름 편집 다이얼로그"""
    dialog = tk.Toplevel(root)
    dialog.title("화자 이름 편집")
    dialog.geometry("400x300")
    dialog.minsize(300, 180)
    dialog.transient(root)
    dialog.grab_set()

    ttk.Label(dialog, text=f"파일: {item.filename}", wraplength=270).pack(pady=10)

    page = ScrollablePage(dialog)
    page.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

    entries = {}
    speakers = list(item.speaker_map.keys()) if item.speaker_map else ['SPEAKER_00', 'SPEAKER_01']

    for speaker in speakers:
        row = ttk.Frame(page.body)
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
        if on_save:
            on_save()
        dialog.destroy()

    ttk.Button(dialog, text="저장", command=save).pack(side=tk.BOTTOM, before=page, pady=10)
    page.bind_contents()


def show_global_speaker_edit_dialog(root, transcriber, on_save=None):
    """전역 화자 이름 편집 다이얼로그"""
    dialog = tk.Toplevel(root)
    dialog.title("전역 화자 이름 설정")
    dialog.geometry("400x350")
    dialog.minsize(300, 180)
    dialog.transient(root)
    dialog.grab_set()

    ttk.Label(dialog, text="자주 사용하는 화자 이름을 미리 설정하세요").pack(pady=10)

    page = ScrollablePage(dialog)
    page.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

    entries = {}
    default_speakers = ['SPEAKER_00', 'SPEAKER_01', 'SPEAKER_02', 'SPEAKER_03']

    for speaker in default_speakers:
        row = ttk.Frame(page.body)
        row.pack(fill=tk.X, pady=2)

        ttk.Label(row, text=f"{speaker}:").pack(side=tk.LEFT)
        entry = ttk.Entry(row)
        entry.insert(0, transcriber.global_speaker_map.get(speaker, ''))
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        entries[speaker] = entry

    def save():
        new_map = {}
        for speaker, entry in entries.items():
            name = entry.get().strip()
            if name:
                new_map[speaker] = name
        transcriber.save_speaker_map(new_map)
        if on_save:
            on_save()
        dialog.destroy()

    ttk.Button(dialog, text="저장", command=save).pack(side=tk.BOTTOM, before=page, pady=10)
    page.bind_contents()


def show_dropbox_auth_dialog(root, cloud_uploader, on_success=None):
    """Dropbox 인증 다이얼로그"""
    from tkinter import messagebox

    dialog = tk.Toplevel(root)
    dialog.title("Dropbox 인증")
    dialog.geometry("400x150")
    dialog.minsize(340, 150)
    dialog.transient(root)
    dialog.grab_set()

    ttk.Label(dialog, text="Dropbox 액세스 토큰을 입력하세요:").pack(pady=10)

    token_entry = ttk.Entry(dialog, width=50)
    token_entry.pack(fill=tk.X, padx=20, pady=5)

    def auth():
        token = token_entry.get().strip()
        if token:
            if cloud_uploader.authenticate_dropbox(token):
                messagebox.showinfo("성공", "Dropbox 인증 완료")
                if on_success:
                    on_success()
                dialog.destroy()
            else:
                messagebox.showerror("실패", "Dropbox 인증 실패")

    ttk.Button(dialog, text="인증", command=auth).pack(pady=10)
