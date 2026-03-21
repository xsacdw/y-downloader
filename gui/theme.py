#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""테마 관리 모듈"""

import tkinter as tk
from tkinter import ttk

from config import Config
from utils import get_system_theme


def apply_theme(root: tk.Tk, theme_name: str):
    """테마 적용 및 Config.COLORS 갱신"""
    if theme_name == 'system':
        resolved = get_system_theme()
    else:
        resolved = theme_name

    Config.COLORS = Config.THEMES.get(resolved, Config.THEMES['light'])
    colors = Config.COLORS

    style = ttk.Style()

    style.configure('.',
        background=colors['bg'],
        foreground=colors['fg'],
        fieldbackground=colors['entry_bg']
    )
    style.configure('TFrame', background=colors['frame_bg'])
    style.configure('TLabel', background=colors['frame_bg'], foreground=colors['fg'])
    style.configure('TButton', background=colors['button_bg'])
    style.configure('TEntry', fieldbackground=colors['entry_bg'])
    style.configure('TCheckbutton', background=colors['frame_bg'], foreground=colors['fg'])
    style.configure('TRadiobutton', background=colors['frame_bg'], foreground=colors['fg'])
    style.configure('TNotebook', background=colors['frame_bg'])
    style.configure('TNotebook.Tab', background=colors['button_bg'], foreground=colors['fg'])

    style.configure('Treeview',
        background=colors['bg'],
        foreground=colors['fg'],
        fieldbackground=colors['bg'],
        rowheight=28
    )
    style.configure('Treeview.Heading',
        background=colors['button_bg'],
        foreground=colors['fg']
    )
    style.map('Treeview',
        background=[('selected', colors['select_bg'])],
        foreground=[('selected', colors['select_fg'])]
    )
    style.configure('green.Horizontal.TProgressbar',
        troughcolor=colors['frame_bg'],
        background=colors['ok']
    )

    root.configure(bg=colors['frame_bg'])
