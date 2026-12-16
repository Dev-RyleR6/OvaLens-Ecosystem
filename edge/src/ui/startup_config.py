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
        self.geometry("720x520")
        self.minsize(600, 440)
        self.configure(fg_color=T.BG_LIGHT)
        ctk.set_appearance_mode("light" if T.appearance == "light" else "dark")
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        body = ctk.CTkFrame(self, fg_color=T.PANEL_LIGHT, corner_radius=12)
        body.pack(fill="both", expand=True, padx=24, pady=(24, 12))
        brand_row = ctk.CTkFrame(body, fg_color="transparent")
        brand_row.pack(fill="x", padx=20, pady=(20, 4))
        self._brand_logo = load_brand_image(size=(44, 44))
        if self._brand_logo is not None:
            ctk.CTkLabel(brand_row, text="", image=self._brand_logo).pack(side="left", padx=(0, 12))
        title_col = ctk.CTkFrame(brand_row, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_col, text="OvaLens Edge Operator", font=(T.FONT_FAMILY, 22, "bold"),
                     text_color=T.TEXT_PRIMARY, anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_col, text=f"Foundation University · Station {device_id}",
                     font=(T.FONT_FAMILY, 12), text_color=T.TEXT_MUTED, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body, text="Choose a saved batch or create one in Batch setup.\n"
                     "Batch details and scans save locally, including while offline.\n"
                     "Select registered staff in run setup, confirm inspection, then prepare.", wraplength=520,
                     justify="left", text_color=T.TEXT_SECONDARY,
                     font=(T.FONT_FAMILY, 13)).pack(anchor="w", padx=20, pady=(16, 8))
        self._status_label = ctk.CTkLabel(self, text="", text_color=T.REJECT_RED_TEXT)
        self._status_label.pack(fill="x", padx=24)
        from .appearance import appearance_picker
        appearance_row = ctk.CTkFrame(self, fg_color="transparent")
        appearance_row.pack(fill="x", padx=24, pady=8)
        ctk.CTkLabel(appearance_row, text="Appearance", font=(T.FONT_FAMILY, 13, "bold"),
                     text_color=T.TEXT_PRIMARY).pack(side="left")
        appearance_picker(appearance_row, self).pack(side="right")
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=24, pady=(4, 20))
        ctk.CTkButton(actions, text="Cancel", command=self._on_cancel, fg_color=T.PANEL_LIGHT_ALT,
                       hover_color=T.PANEL_ACCENT, font=(T.FONT_FAMILY, 13, "bold"),
                       width=96, height=44, corner_radius=8, border_width=0,
                       text_color=T.TEXT_PRIMARY, text_color_disabled=T.TEXT_MUTED).pack(side="left")
        ctk.CTkButton(actions, text="Open station", command=self._on_start, fg_color=T.PRIMARY_MAROON,
                       hover_color=T.HOVER_MAROON, font=(T.FONT_FAMILY, 13, "bold"),
                       text_color=T.TEXT_WHITE, width=136, height=44,
                       corner_radius=8, border_width=0).pack(side="right")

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
