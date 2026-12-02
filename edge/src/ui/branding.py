"""Shared OvaLens branding helpers for desktop window icons and logo marks."""
import ctypes
import sys
import tkinter as tk
from pathlib import Path
from typing import Optional, Tuple

import customtkinter as ctk
from PIL import Image

BRANDING_DIR = Path(__file__).with_name("assets") / "branding"
ICON_PNG_PATH = BRANDING_DIR / "ovalens_icon.png"
ICON_ICO_PATH = BRANDING_DIR / "ovalens_icon.ico"
_APP_ID_SET = False


def set_windows_app_id(app_id: str = "foundationu.ovalens.edge") -> None:
    """Register an explicit AppUserModelID so Windows taskbar uses the custom icon."""
    global _APP_ID_SET
    if _APP_ID_SET or sys.platform != "win32":
        return
    try:
        shell32 = getattr(getattr(ctypes, "windll", None), "shell32", None)
        if shell32 is not None:
            shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
            _APP_ID_SET = True
    except Exception:
        pass


def load_brand_image(size: Tuple[int, int] = (40, 40)) -> Optional[ctk.CTkImage]:
    """Load the OvaLens emblem as a crisp DPI-aware CTkImage for the active Tk root."""
    if not ICON_PNG_PATH.is_file():
        return None
    try:
        with Image.open(ICON_PNG_PATH) as src:
            img = src.convert("RGBA")
        return ctk.CTkImage(light_image=img, dark_image=img, size=size)
    except Exception:
        return None


def apply_app_icon(window: tk.Misc) -> None:
    """Apply the OvaLens window and taskbar icon across Windows and Linux."""
    set_windows_app_id()

    def _apply() -> None:
        try:
            if not window.winfo_exists():
                return
            if ICON_PNG_PATH.is_file() and getattr(window, "_app_icon_photo", None) is None:
                photo = tk.PhotoImage(master=window, file=str(ICON_PNG_PATH))
                window._app_icon_photo = photo
                window.wm_iconphoto(True, photo)
            if sys.platform == "win32" and ICON_ICO_PATH.is_file():
                window.iconbitmap(default=str(ICON_ICO_PATH))
        except tk.TclError:
            pass

    _apply()
    # CustomTkinter schedules its default titlebar icon at 200ms on Windows;
    # re-applying slightly afterwards ensures the OvaLens icon persists.
    if sys.platform == "win32":
        try:
            window.after(260, _apply)
        except tk.TclError:
            pass
