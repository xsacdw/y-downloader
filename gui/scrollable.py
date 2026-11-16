import tkinter as tk
from tkinter import ttk

from config import Config


class ScrollablePage(ttk.Frame):
    """Keep a page's controls at their requested sizes inside a resizable viewport."""

    def __init__(self, parent, title=None):
        super().__init__(parent)
        if title is not None:
            parent.add(self, text=title)
        self.canvas = tk.Canvas(self, width=1, height=1, highlightthickness=0,
                                bg=Config.COLORS['frame_bg'],
                                xscrollincrement=8, yscrollincrement=8)
        self.body = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor=tk.NW)
        self.vertical = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.horizontal = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.horizontal.set, yscrollcommand=self.vertical.set)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vertical.grid(row=0, column=1, sticky="ns")
        self.horizontal.grid(row=1, column=0, sticky="ew")
        self.bind("<Configure>", self._layout)
        self.body.bind("<Configure>", self._layout)

    def _layout(self, _event=None):
        width = self.winfo_width()
        height = self.winfo_height()
        required_width = self.body.winfo_reqwidth()
        required_height = self.body.winfo_reqheight()
        if required_height > height - (self.horizontal.winfo_reqheight() if required_width > width else 0):
            self.vertical.grid()
            width -= self.vertical.winfo_reqwidth()
        else:
            self.vertical.grid_remove()
        if required_width > width:
            self.horizontal.grid()
            height -= self.horizontal.winfo_reqheight()
        else:
            self.horizontal.grid_remove()
        content_width = max(width, required_width)
        content_height = max(height, required_height)
        self.canvas.itemconfigure(self.window, width=content_width, height=content_height)
        self.canvas.configure(scrollregion=(0, 0, content_width, content_height),
                              bg=Config.COLORS['frame_bg'])

    def bind_contents(self):
        for sequence in ("<MouseWheel>", "<Shift-MouseWheel>", "<Button-4>", "<Button-5>",
                         "<Shift-Button-4>", "<Shift-Button-5>"):
            self.bind(sequence, self._wheel)
        self.bind("<FocusIn>", self._reveal_focus)
        widgets = [self.canvas, self.body]
        while widgets:
            widget = widgets.pop()
            tags = widget.bindtags()
            widget.bindtags((tags[0], str(self), *tags[1:]))
            widgets.extend(child for child in widget.winfo_children() if child is not self.body)

    def _wheel(self, event):
        horizontal = bool(event.state & 1)
        delta = {4: 1, 5: -1}.get(event.num, event.delta)
        if not delta:
            return
        direction = -1 if delta > 0 else 1
        if event.widget.winfo_class() in ("Treeview", "Text", "Listbox"):
            view = event.widget.xview() if horizontal else event.widget.yview()
            if (direction < 0 and view[0] > 0) or (direction > 0 and view[1] < 1):
                return
        scroll = self.canvas.xview_scroll if horizontal else self.canvas.yview_scroll
        units = max(1, round(abs(delta) / 120)) if abs(delta) >= 120 else min(abs(delta), 8)
        scroll(direction * units * 3, "units")
        return "break"

    def _reveal_focus(self, event):
        widget = event.widget
        if widget is self or not widget.winfo_viewable():
            return
        x = widget.winfo_rootx() - self.body.winfo_rootx()
        y = widget.winfo_rooty() - self.body.winfo_rooty()
        for start, size, origin, viewport, extent, move in (
            (x, widget.winfo_width(), self.canvas.canvasx(0), self.canvas.winfo_width(),
             self.body.winfo_width(), self.canvas.xview_moveto),
            (y, widget.winfo_height(), self.canvas.canvasy(0), self.canvas.winfo_height(),
             self.body.winfo_height(), self.canvas.yview_moveto),
        ):
            if start < origin or start >= origin + viewport:
                move(max(0, start - 8) / extent)
            elif size < viewport and start + size > origin + viewport:
                move((start + size + 8 - viewport) / extent)
