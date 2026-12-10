"""Shared cut-edge buttons with mouse, keyboard and disabled-state behavior."""
import tkinter as tk
from tkinter import font as tkfont

from ui_theme import BUTTON_FONT, WHITE, MUTED, CYAN, BUTTON, ACTIVE, INPUT


class CutEdgeButton(tk.Canvas):
    """Button-compatible configuration over a responsive polygon surface."""
    def __init__(self, parent, text='', command=None, primary=False, **kwargs):
        self.options = dict(text=text, command=command, primary=primary,
                            font=(BUTTON_FONT, 12), state='normal', padx=20, pady=12,
                            width=0, fg='#10233a' if primary else WHITE,
                            bg='#c5e4ef' if primary else BUTTON,
                            activebackground='#d8eef8' if primary else ACTIVE,
                            activeforeground='#10233a' if primary else WHITE,
                            disabledforeground='#8090a6', anchor='center')
        for key in tuple(kwargs):
            if key in self.options:
                self.options[key] = kwargs.pop(key)
        self.hovered = self.pressed = self.focused = False
        self._font = tkfont.Font(root=parent, font=self.options['font'])
        super().__init__(parent, bg=parent.cget('bg'), bd=0, highlightthickness=0,
                         takefocus=1, cursor='hand2', **kwargs)
        super().bind('<Configure>', lambda e: self.draw())
        super().bind('<Enter>', self.enter)
        super().bind('<Leave>', self.leave)
        super().bind('<ButtonPress-1>', self.press)
        super().bind('<ButtonRelease-1>', self.release)
        super().bind('<FocusIn>', lambda e: self.focus_change(True))
        super().bind('<FocusOut>', lambda e: self.focus_change(False))
        super().bind('<Return>', self.activate)
        super().bind('<space>', self.activate)
        self.resize_request()
        self.draw()

    def bind(self, sequence=None, func=None, add=None):
        # Battle hint bindings should not replace the button's hover behavior.
        if sequence in ('<Enter>', '<Leave>') and func is not None:
            add = '+'
        return super().bind(sequence, func, add)

    def resize_request(self):
        text_width = max((self._font.measure(line) for line in self.options['text'].split('\n')), default=0)
        characters = self.options['width'] * self._font.measure('0')
        width = max(text_width, characters) + 2 * self.options['padx'] + 12
        height = self._font.metrics('linespace') * max(1, len(self.options['text'].split('\n'))) + 2 * self.options['pady']
        super().configure(width=width, height=max(28, height),
                          takefocus=0 if self.options['state'] == 'disabled' else 1,
                          cursor='arrow' if self.options['state'] == 'disabled' else 'hand2')

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, str):
            value = self.cget(cnf)
            return (cnf, cnf, cnf, value, value)
        if cnf:
            kwargs.update(cnf)
        if not kwargs:
            return {key: (key, key, key, value, value) for key, value in self.options.items()}
        aliases = {'background': 'bg', 'foreground': 'fg'}
        native = {}
        for key, value in kwargs.items():
            key = aliases.get(key, key)
            if key in self.options:
                self.options[key] = value
                if key == 'font':
                    self._font = tkfont.Font(root=self, font=value)
            else:
                native[key] = value
        if native:
            super().configure(**native)
        if self.options['state'] == 'disabled':
            self.pressed = False
        self.resize_request()
        self.draw()

    config = configure

    def cget(self, key):
        key = {'background': 'bg', 'foreground': 'fg'}.get(key, key)
        return self.options[key] if key in self.options else super().cget(key)

    __getitem__ = cget

    def draw(self):
        if not self.winfo_exists():
            return
        self.delete('all')
        width = self.winfo_width() if self.winfo_width() > 1 else self.winfo_reqwidth()
        height = self.winfo_height() if self.winfo_height() > 1 else self.winfo_reqheight()
        cut = min(11, height / 3)
        disabled = self.options['state'] == 'disabled'
        fill = INPUT if disabled else self.options['activebackground'] if self.hovered or self.pressed else self.options['bg']
        foreground = self.options['disabledforeground'] if disabled else self.options['activeforeground'] if self.hovered else self.options['fg']
        points = (1, 1, width-cut-1, 1, width-1, cut+1, width-1, height-1,
                  cut+1, height-1, 1, height-cut-1)
        self.create_polygon(*points, fill=fill,
                            outline=CYAN if self.focused and not disabled else '',
                            width=2, tags='surface')
        self.create_line(2, 2, 2, height-cut-2, fill='#f1fbff' if self.options['primary'] and not disabled else '#67859f' if not disabled else '#34465d', width=3)
        self.create_line(5, 1, width-cut-2, 1, fill='#eefaff' if self.options['primary'] and not disabled else '#385878' if not disabled else '#24354b')
        x = width / 2 if self.options['anchor'] == 'center' else self.options['padx'] + 6
        self.create_text(x, height / 2 + int(self.pressed), text=self.options['text'],
                         fill=foreground, font=self._font, anchor=self.options['anchor'], tags='label')

    def focus_change(self, focused):
        self.focused = focused
        self.draw()

    def enter(self, event=None):
        self.hovered = True
        self.draw()

    def leave(self, event=None):
        self.hovered = False
        self.draw()

    def press(self, event=None):
        if self.options['state'] != 'disabled':
            self.focus_set()
            self.pressed = True
            self.draw()

    def release(self, event):
        pressed, self.pressed = self.pressed, False
        self.draw()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            return self.invoke()

    def invoke(self):
        if self.options['state'] != 'disabled' and callable(self.options['command']):
            return self.options['command']()

    def activate(self, event=None):
        self.invoke()
        return 'break'
