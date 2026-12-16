"""A native read-only desktop picker inside the lightweight CTk layout."""
import tkinter as tk
from tkinter import ttk
from weakref import WeakSet

import customtkinter as ctk

from .theme import FUTheme as T


STYLE = 'OvaLens.TCombobox'


def _install_style(root):
    if getattr(root, '_ovalens_selects', None) is not None:
        return
    root._ovalens_selects = WeakSet()
    refresh_style(root)

    def popup_wheel(event):
        path = str(event.widget)
        if any(path.startswith(str(field._combo) + '.') for field in root._ovalens_selects):
            return 'break'
    for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
        root.bind_class('Listbox', event, popup_wheel, add='+')


def refresh_style(root):
    """Update native fields and their popup lists when appearance changes."""
    style = ttk.Style(root)
    # The bundled Tk theme honors field/focus colors on Windows and Linux.
    if 'clam' in style.theme_names() and style.theme_use() != 'clam':
        style.theme_use('clam')
    style.layout(STYLE, [('Combobox.field', {'sticky': 'nswe', 'children': [('Combobox.padding', {'sticky': 'nswe', 'children': [('Combobox.textarea', {'sticky': 'nswe'})]})]})])
    style.configure(STYLE, fieldbackground=T.INPUT_BG, background=T.INPUT_BG,
                    foreground=T.TEXT_PRIMARY, arrowcolor=T.TEXT_SECONDARY,
                    borderwidth=0, relief='flat', bordercolor=T.INPUT_BG, lightcolor=T.INPUT_BG, darkcolor=T.INPUT_BG, padding=(10, 4, 4, 4), arrowsize=12)
    style.map(STYLE, fieldbackground=[('disabled', T.PANEL_LIGHT_ALT), ('readonly', T.INPUT_BG)],
              background=[('disabled', T.PANEL_LIGHT_ALT), ('active', T.INPUT_BG), ('!disabled', T.INPUT_BG)],
              foreground=[('disabled', T.TEXT_MUTED), ('readonly', T.TEXT_PRIMARY)],
              selectbackground=[('readonly', T.INPUT_BG)],
              selectforeground=[('readonly', T.TEXT_PRIMARY)],
              arrowcolor=[('disabled', T.TEXT_MUTED), ('active', T.TEXT_PRIMARY), ('readonly', T.TEXT_SECONDARY)])
    for option, value in (('font', (T.FONT_FAMILY, -T.FONT_BODY)), ('background', T.PANEL_LIGHT),
                          ('foreground', T.TEXT_PRIMARY), ('selectBackground', T.PRIMARY_MAROON_BG),
                          ('selectForeground', T.BRAND_TEXT), ('borderWidth', 0), ('relief', 'flat')):
        root.option_add('*TCombobox*Listbox.' + option, value)

class SelectField(ctk.CTkFrame):
    """get/set/configure semantics match the former CTkOptionMenu selectors.

    Programmatic set/variable updates stay silent. Only a user selection calls
    command, and normal always means read-only rather than free-form input.
    """
    def __init__(self, master, values, variable=None, command=None, width=240,
                 height=36, font=None, state='normal', **kwargs):
        # Old selectors mixed action-colored and field-colored backgrounds.
        # Native pickers deliberately share one neutral, input-like appearance.
        for key in ('fg_color', 'button_color', 'button_hover_color', 'text_color',
                    'text_color_disabled', 'dropdown_font', 'dropdown_fg_color',
                    'dropdown_hover_color', 'dropdown_text_color', 'dynamic_resizing', 'corner_radius'):
            kwargs.pop(key, None)
        super().__init__(master, width=width, height=height, corner_radius=8,
                         fg_color=T.INPUT_BG, border_width=0, border_color=T.BORDER_CONTROL, **kwargs)
        self._select_font = font if font is not None else ctk.CTkFont(family=T.FONT_FAMILY, size=T.FONT_BODY, weight='bold')
        self._select_command = command
        self._select_state = state
        self._select_values = list(values)
        self._popup = None
        self._select_variable = variable if variable is not None else tk.StringVar(
            master=self, value=self._select_values[0] if self._select_values else '')
        root = self._root()
        _install_style(root)
        self._combo = ttk.Combobox(self, values=self._select_values, textvariable=self._select_variable,
            width=1, height=8, style=STYLE, state='readonly',
            font=self._apply_font_scaling(self._select_font), takefocus=True)
        self._combo.place(x=4, y=2, relwidth=1, relheight=1, width=-30, height=-4)
        self._chevron = ctk.CTkLabel(self, text='▾', width=22, height=max(20, height - 8),
            fg_color='transparent', text_color=T.TEXT_SECONDARY, font=(T.FONT_FAMILY, 14, 'bold'))
        self._chevron.place(relx=1.0, rely=0.5, x=-6, anchor='e')
        root._ovalens_selects.add(self)
        self._combo.bind('<<ComboboxSelected>>', self._selected)
        self._combo.bind('<FocusIn>', lambda _: super(SelectField, self).configure(border_color=T.FOCUS, border_width=2))
        self._combo.bind('<FocusOut>', lambda _: self._restore_border())
        self._combo.bind('<Button-1>', self._open_modern_popup)
        self._chevron.bind('<Button-1>', self._open_modern_popup)
        self._combo.bind('<space>', self._open_from_keyboard)
        self._combo.bind('<Escape>', lambda _: 'break')
        # A wheel over a closed picker must not silently change camera modes.
        for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self._combo.bind(event, self._closed_wheel)
        self.configure(state=state)

    def _closed_wheel(self, event):
        parent = self.master
        while parent is not None:
            if isinstance(parent, ctk.CTkScrollableFrame):
                parent._mouse_wheel_all(event)
                break
            parent = parent.master
        return 'break'

    def _restore_border(self):
        super().configure(border_color=T.BORDER if self._select_state == 'disabled' else T.BORDER_CONTROL, border_width=0)

    def _close_popup(self):
        popup = getattr(self, '_popup', None)
        self._popup = None
        if popup is not None and popup.winfo_exists():
            try:
                popup.grab_release()
            except tk.TclError:
                pass
            popup.destroy()

    def _open_modern_popup(self, event=None):
        if self._select_state == 'disabled' or not self._select_values:
            return 'break'
        if self._popup is not None and self._popup.winfo_exists():
            self._close_popup()
            return 'break'
        self._combo.focus_set()
        popup = ctk.CTkToplevel(self)
        self._popup = popup
        popup.overrideredirect(True)
        popup.configure(fg_color=T.BORDER)
        try:
            popup.transient(self.winfo_toplevel())
        except tk.TclError:
            pass
        card = ctk.CTkFrame(popup, fg_color=T.PANEL_LIGHT, corner_radius=10, border_width=1, border_color=T.BORDER)
        card.pack(fill='both', expand=True)
        use_scroll = len(self._select_values) > 8
        row_parent = ctk.CTkScrollableFrame(card, fg_color='transparent', corner_radius=8, height=280) if use_scroll else ctk.CTkFrame(card, fg_color='transparent')
        row_parent.pack(fill='both', expand=True, padx=4, pady=4)
        current = self.get()

        def choose(val):
            self._close_popup()
            self.set(val)
            self._selected()

        for val in self._select_values:
            active = val == current
            item = ctk.CTkButton(
                row_parent,
                text=val,
                anchor='w',
                height=34,
                corner_radius=8,
                border_width=0,
                font=(T.FONT_FAMILY, 13, 'bold'),
                fg_color=T.PRIMARY_MAROON_BG if active else 'transparent',
                hover_color=T.PRIMARY_MAROON_BG if active else T.PANEL_LIGHT_ALT,
                text_color=T.BRAND_TEXT if active else T.TEXT_PRIMARY,
                command=lambda v=val: choose(v),
            )
            item.pack(fill='x', pady=1)

        self.update_idletasks()
        popup.update_idletasks()
        scale = self._get_window_scaling()
        w = max(int(self.winfo_width() / scale), 180)
        h = min(312, max(44, len(self._select_values) * 36 + 12))
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 4
        if y + int(h * scale) > self.winfo_screenheight() - 24:
            y = max(8, self.winfo_rooty() - int(h * scale) - 4)
        popup.geometry(f"{w}x{h}+{x}+{y}")
        popup.lift()
        popup.focus_set()
        popup.bind('<Escape>', lambda _: (self._close_popup(), 'break')[1])
        popup.bind('<FocusOut>', lambda e: self.after(60, lambda: self._close_popup() if self._popup is popup and str(popup.focus_get() or '').find(str(popup)) != 0 else None))
        return 'break'

    def _open_from_keyboard(self, event):
        if self._select_state != 'disabled':
            self._open_modern_popup()
        return 'break'

    def _selected(self, event=None):
        if self._select_state != 'disabled' and self._select_command is not None:
            self._select_command(self.get())

    def get(self):
        return self._select_variable.get()

    def set(self, value):
        self._select_variable.set(value)

    def configure(self, require_redraw=False, **kwargs):
        if not hasattr(self, '_combo'):
            return super().configure(require_redraw=require_redraw, **kwargs)
        if 'values' in kwargs:
            self._select_values = list(kwargs.pop('values'))
            self._combo.configure(values=self._select_values)
        if 'command' in kwargs:
            self._select_command = kwargs.pop('command')
        if 'variable' in kwargs:
            self._select_variable = kwargs.pop('variable')
            self._combo.configure(textvariable=self._select_variable)
        if 'font' in kwargs:
            self._select_font = kwargs.pop('font')
            self._combo.configure(font=self._apply_font_scaling(self._select_font))
        if 'state' in kwargs:
            self._select_state = kwargs.pop('state')
            self._combo.configure(state='disabled' if self._select_state == 'disabled' else 'readonly')
            self._restore_border()
        if kwargs:
            super().configure(require_redraw=require_redraw, **kwargs)

    def cget(self, name):
        if name == 'values':
            return self._select_values
        if name == 'state':
            return self._select_state
        if name == 'variable':
            return self._select_variable
        if name == 'font':
            return self._select_font
        if name == 'text_color':
            return T.TEXT_PRIMARY
        if name in {'button_color', 'button_hover_color'}:
            return T.INPUT_BG
        return super().cget(name)

    def focus_set(self):
        self._combo.focus_set()

    def focus_force(self):
        self._combo.focus_force()

    def _set_scaling(self, *args, **kwargs):
        super()._set_scaling(*args, **kwargs)
        if hasattr(self, '_combo'):
            self._combo.configure(font=self._apply_font_scaling(self._select_font))

    def destroy(self):
        root = self._root()
        if hasattr(root, '_ovalens_selects'):
            root._ovalens_selects.discard(self)
        super().destroy()
