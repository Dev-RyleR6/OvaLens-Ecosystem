"""Open the station; complete batch creation/selection in the operator workspace."""
from typing import Optional, Dict, Any
import customtkinter as ctk
from .branding import apply_app_icon, load_brand_image
from .theme import FUTheme as T
from .desktop_style import configure_desktop, install_entry_focus


class StartupConfigWindow(ctk.CTk):
    def __init__(self, device_id="STATION-01-RP5", operator_name=""):
        configure_desktop()
        super().__init__()
        install_entry_focus(self)
        apply_app_icon(self)
        self.device_id, self.result = device_id, None
        self.title("OvaLens — Open station")
        width, height = 620, 520
        self.update_idletasks()
        scale = self._get_window_scaling()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = max(0, (screen_w - int(round(width * scale))) // 2)
        y = max(0, (screen_h - int(round(height * scale))) // 2 - 20)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(560, 490)
        self.resizable(False, False)
        self.configure(fg_color=T.BG_LIGHT)
        ctk.set_appearance_mode("light" if T.appearance == "light" else "dark")
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self._status_label = ctk.CTkLabel(self, text="", text_color=T.REJECT_RED_TEXT, height=0)
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=20, pady=(4, 20))
        ctk.CTkButton(actions, text="Cancel", command=self._on_cancel, fg_color=T.PANEL_LIGHT_ALT,
                       hover_color=T.PANEL_ACCENT, font=(T.FONT_FAMILY, 13, "bold"),
                       width=96, height=44, corner_radius=8, border_width=0,
                       text_color=T.TEXT_PRIMARY, text_color_disabled=T.TEXT_MUTED).pack(side="left")
        ctk.CTkButton(actions, text="Open station", command=self._on_start, fg_color=T.PRIMARY_MAROON,
                       hover_color=T.HOVER_MAROON, font=(T.FONT_FAMILY, 13, "bold"),
                       text_color=T.TEXT_WHITE, width=144, height=44,
                       corner_radius=8, border_width=0).pack(side="right")

        body = ctk.CTkFrame(self, fg_color=T.PANEL_LIGHT, corner_radius=12, border_width=0)
        body.pack(fill="both", expand=True, padx=20, pady=(20, 12))

        brand_row = ctk.CTkFrame(body, fg_color="transparent")
        brand_row.pack(fill="x", padx=22, pady=(20, 12))
        self._brand_logo = load_brand_image(size=(44, 44))
        if self._brand_logo is not None:
            ctk.CTkLabel(brand_row, text="", image=self._brand_logo).pack(side="left", padx=(0, 14))
        title_col = ctk.CTkFrame(brand_row, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_col, text="OvaLens Edge", font=(T.FONT_FAMILY, 22, "bold"),
                     text_color=T.TEXT_PRIMARY, anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_col, text=f"Foundation University  ·  Station {device_id}",
                     font=(T.FONT_FAMILY, 13), text_color=T.TEXT_MUTED, anchor="w").pack(anchor="w")

        ctk.CTkFrame(body, height=1, fg_color=T.BORDER).pack(fill="x", padx=22, pady=(0, 12))

        steps = ctk.CTkFrame(body, fg_color="transparent")
        steps.pack(fill="x", padx=22, pady=(0, 12))
        for num, heading, detail in (
            ("1", "Choose staff and batch", "Select registered operator and Day 10 batch (works offline)."),
            ("2", "Inspect and prepare", "Confirm empty conveyor and verify station readiness."),
            ("3", "Start candling", "Run automatic conveyor sorting or single diagnostic scans."),
        ):
            row = ctk.CTkFrame(steps, fg_color="transparent")
            row.pack(fill="x", pady=4)
            badge = ctk.CTkFrame(row, width=26, height=26, corner_radius=8, fg_color=T.PRIMARY_MAROON_BG)
            badge.pack(side="left", padx=(0, 12), anchor="n", pady=2)
            badge.pack_propagate(False)
            ctk.CTkLabel(badge, text=num, font=(T.FONT_FAMILY, 12, "bold"),
                         text_color=T.BRAND_TEXT).place(relx=0.5, rely=0.5, anchor="center")
            copy = ctk.CTkFrame(row, fg_color="transparent")
            copy.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(copy, text=heading, font=(T.FONT_FAMILY, 14, "bold"),
                         text_color=T.TEXT_PRIMARY, anchor="w").pack(anchor="w")
            ctk.CTkLabel(copy, text=detail, font=(T.FONT_FAMILY, 13),
                         text_color=T.TEXT_SECONDARY, anchor="w").pack(anchor="w")

        from .appearance import appearance_picker
        appearance_row = ctk.CTkFrame(body, fg_color=T.BG_LIGHT, corner_radius=10)
        appearance_row.pack(fill="x", padx=22, pady=(4, 16))
        app_copy = ctk.CTkFrame(appearance_row, fg_color="transparent")
        app_copy.pack(side="left", padx=(14, 8), pady=10)
        ctk.CTkLabel(app_copy, text="Appearance", font=(T.FONT_FAMILY, 13, "bold"),
                     text_color=T.TEXT_PRIMARY, anchor="w").pack(anchor="w")
        ctk.CTkLabel(app_copy, text="Theme for the operator workspace", font=(T.FONT_FAMILY, 12),
                     text_color=T.TEXT_MUTED, anchor="w").pack(anchor="w")
        appearance_picker(appearance_row, self).pack(side="right", padx=(0, 12), pady=10)

    def _on_start(self):
        self.result = {"stage": "DAY_10", "fullscreen": True}
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()


def show_startup_config(device_id="STATION-01-RP5", operator_name="") -> Optional[Dict[str, Any]]:
    window = StartupConfigWindow(device_id, operator_name)
    window.mainloop()
    return window.result
