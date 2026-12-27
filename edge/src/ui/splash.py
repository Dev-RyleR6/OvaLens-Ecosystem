"""Lightweight branded startup splash screen for the OvaLens Edge desktop station."""
import tkinter as tk
import customtkinter as ctk

from .branding import apply_app_icon, load_brand_image
from .desktop_style import configure_desktop
from .theme import FUTheme as T


class OvaLensSplashScreen(ctk.CTk):
    """Centered splash screen displaying startup stage progress during hardware/model init."""

    def __init__(self, device_id: str = "STATION-01-RP5", initial_status: str = "Initializing workspace..."):
        configure_desktop()
        super().__init__()
        self._closed = False
        self.title("OvaLens — Starting Station")
        apply_app_icon(self)
        self.overrideredirect(True)
        ctk.set_appearance_mode("light" if T.appearance == "light" else "dark")
        self.configure(fg_color=T.BG_LIGHT)

        width, height = 520, 340
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

        card = ctk.CTkFrame(
            self,
            fg_color=T.PANEL_LIGHT,
            corner_radius=12,
            border_width=1,
            border_color=T.BORDER,
        )
        card.pack(fill="both", expand=True)

        # Foundation University maroon top accent strip
        ctk.CTkFrame(card, fg_color=T.PRIMARY_MAROON, height=6, corner_radius=0).pack(fill="x")

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=32, pady=(24, 24))

        self._logo_image = load_brand_image(size=(84, 84))
        if self._logo_image is not None:
            ctk.CTkLabel(body, text="", image=self._logo_image).pack(pady=(0, 10))

        ctk.CTkLabel(
            body,
            text="OvaLens",
            font=(T.FONT_FAMILY, 28, "bold"),
            text_color=T.BRAND_TEXT,
        ).pack()

        ctk.CTkLabel(
            body,
            text="Automated Day 10 Duck Egg Candling Station",
            font=(T.FONT_FAMILY, 13, "bold"),
            text_color=T.TEXT_PRIMARY,
        ).pack(pady=(4, 2))

        ctk.CTkLabel(
            body,
            text=f"Foundation University · Station {device_id}",
            font=(T.FONT_FAMILY, 12),
            text_color=T.TEXT_MUTED,
        ).pack(pady=(0, 20))

        self.progress_bar = ctk.CTkProgressBar(
            body,
            width=420,
            height=10,
            corner_radius=5,
            fg_color=T.PANEL_LIGHT_ALT,
            progress_color=T.PRIMARY_MAROON,
        )
        self.progress_bar.pack(fill="x", pady=(0, 10))
        self.progress_bar.set(0.08)

        footer = ctk.CTkFrame(body, fg_color="transparent")
        footer.pack(fill="x")
        self.status_label = ctk.CTkLabel(
            footer,
            text=initial_status,
            font=(T.FONT_FAMILY, 12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True)
        self.percent_label = ctk.CTkLabel(
            footer,
            text="8%",
            font=(T.FONT_FAMILY, 12, "bold"),
            text_color=T.TEXT_MUTED,
            anchor="e",
        )
        self.percent_label.pack(side="right")

        self.lift()
        self.update()

    def set_progress(self, fraction: float, status: str) -> None:
        """Update progress bar (0.0..1.0) and status line smoothly."""
        if self._closed:
            return
        clamped = max(0.0, min(1.0, float(fraction)))
        try:
            if not self.winfo_exists():
                return
            self.progress_bar.set(clamped)
            self.status_label.configure(text=status)
            self.percent_label.configure(text=f"{int(round(clamped * 100))}%")
            self.update()
        except tk.TclError:
            pass

    def close(self) -> None:
        """Close the splash screen cleanly before opening the main workspace."""
        if self._closed:
            return
        self._closed = True
        try:
            if self.winfo_exists():
                self.destroy()
        except tk.TclError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
