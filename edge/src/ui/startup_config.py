"""Open the station; complete batch creation/selection in the operator workspace."""
from typing import Optional, Dict, Any, Tuple
import customtkinter as ctk
from .branding import apply_app_icon, load_brand_image
from .theme import FUTheme as T
from .desktop_style import configure_desktop, install_entry_focus, enable_button_keyboard

_RIG_LABELS = {
    "unified_v4": "Single-board unified",
    "three_v3": "Three-board candling",
    "dual_v2": "Two-board indexed",
}


def _read_station_summary() -> Tuple[str, str]:
    """Return read-only rig and sort rule text from saved settings."""
    try:
        from ..core.settings import SettingsStore
        settings = SettingsStore().load()
        rig_name = _RIG_LABELS.get(settings.rig_profile, settings.rig_profile or "Three-board candling")
        ports = [p for p in (settings.conveyor_port, settings.servo_port, settings.light_port) if p]
        rig_detail = f"{rig_name} ({', '.join(ports)})" if ports else rig_name
        pct = int(round(settings.detection.sort_confidence * 100))
        return rig_detail, f"Day 10  ·  {pct}% min confidence"
    except Exception:
        return "Three-board candling", "Day 10  ·  70% min confidence"


class StartupConfigWindow(ctk.CTk):
    def __init__(self, device_id="STATION-01-RP5", operator_name=""):
        configure_desktop()
        super().__init__()
        install_entry_focus(self)
        apply_app_icon(self)
        self.device_id, self.result = device_id, None
        self.title("OvaLens — Open station")

        width, height = 500, 396
        self.update_idletasks()
        scale = self._get_window_scaling()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = max(0, (screen_w - int(round(width * scale))) // 2)
        y = max(0, (screen_h - int(round(height * scale))) // 2 - 20)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(480, 380)
        self.resizable(False, False)
        self.configure(fg_color=T.PANEL_LIGHT)
        ctk.set_appearance_mode("light" if T.appearance == "light" else "dark")
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.bind("<Escape>", lambda _event: self._on_cancel())
        self.bind("<Return>", lambda _event: self._on_start())

        self._status_label = ctk.CTkLabel(self, text="", text_color=T.REJECT_RED_TEXT, height=0)

        # Foundation University maroon hairline accent across the top edge.
        ctk.CTkFrame(self, height=3, corner_radius=0, fg_color=T.PRIMARY_MAROON).pack(fill="x")

        # Anchored bottom footer strip separated by a 1px hairline.
        footer = ctk.CTkFrame(self, fg_color=T.BG_LIGHT, corner_radius=0)
        footer.pack(side="bottom", fill="x")
        ctk.CTkFrame(footer, height=1, corner_radius=0, fg_color=T.BORDER).pack(fill="x")
        actions = ctk.CTkFrame(footer, fg_color=T.BG_LIGHT, corner_radius=0)
        actions.pack(fill="x", padx=28, pady=14)
        ctk.CTkLabel(
            actions,
            text="Esc to cancel",
            font=(T.FONT_FAMILY, 12),
            text_color=T.TEXT_MUTED,
        ).pack(side="left")

        open_btn = ctk.CTkButton(
            actions,
            text="Open station",
            command=self._on_start,
            fg_color=T.PRIMARY_MAROON,
            hover_color=T.HOVER_MAROON,
            font=(T.FONT_FAMILY, 13, "bold"),
            text_color=T.TEXT_WHITE,
            width=138,
            height=44,
            corner_radius=8,
            border_width=0,
        )
        open_btn.pack(side="right")
        enable_button_keyboard(open_btn)

        cancel_btn = ctk.CTkButton(
            actions,
            text="Cancel",
            command=self._on_cancel,
            fg_color=T.PANEL_LIGHT_ALT,
            hover_color=T.PANEL_ACCENT,
            font=(T.FONT_FAMILY, 13, "bold"),
            width=88,
            height=44,
            corner_radius=8,
            border_width=0,
            text_color=T.TEXT_PRIMARY,
            text_color_disabled=T.TEXT_MUTED,
        )
        cancel_btn.pack(side="right", padx=(0, 10))
        enable_button_keyboard(cancel_btn)

        # Clean single-surface body with direct typographic hierarchy.
        body = ctk.CTkFrame(self, fg_color=T.PANEL_LIGHT, corner_radius=0)
        body.pack(fill="both", expand=True, padx=28, pady=(20, 12))

        eyebrow = ctk.CTkFrame(body, fg_color=T.PANEL_LIGHT, corner_radius=0)
        eyebrow.pack(fill="x")
        self._brand_logo = load_brand_image(size=(24, 24))
        if self._brand_logo is not None:
            ctk.CTkLabel(eyebrow, text="", image=self._brand_logo).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(
            eyebrow,
            text="Foundation University Hatchery",
            font=(T.FONT_FAMILY, 12, "bold"),
            text_color=T.TEXT_MUTED,
            anchor="w",
        ).pack(side="left")
        ctk.CTkLabel(
            eyebrow,
            text=device_id,
            font=(T.FONT_FAMILY, 12, "bold"),
            text_color=T.TEXT_SECONDARY,
            anchor="e",
        ).pack(side="right")

        wordmark = ctk.CTkFrame(body, fg_color=T.PANEL_LIGHT, corner_radius=0)
        wordmark.pack(fill="x", pady=(12, 2))
        ctk.CTkLabel(
            wordmark,
            text="OvaLens Edge",
            font=(T.FONT_FAMILY, 24, "bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).pack(side="left")
        ctk.CTkLabel(
            wordmark,
            text=".",
            font=(T.FONT_FAMILY, 24, "bold"),
            text_color=T.BRAND_TEXT,
            anchor="w",
        ).pack(side="left")

        ctk.CTkLabel(
            body,
            text="Day 10 Itik Pinas candling and servo sorting",
            font=(T.FONT_FAMILY, 13),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(0, 14))

        ctk.CTkFrame(body, height=1, corner_radius=0, fg_color=T.BORDER).pack(fill="x", pady=(0, 6))

        rig_detail, sort_rule = _read_station_summary()
        self._add_spec_row(body, "Hardware rig", value=rig_detail)
        self._add_spec_row(body, "Sort rule", value=sort_rule)

        from .appearance import appearance_picker
        self._add_spec_row(
            body,
            "Appearance",
            widget_factory=lambda row: appearance_picker(row, self),
        )

    @staticmethod
    def _add_spec_row(parent, label: str, value: Optional[str] = None, widget_factory=None):
        row = ctk.CTkFrame(parent, fg_color=T.PANEL_LIGHT, corner_radius=0, height=46)
        row.pack(fill="x")
        row.pack_propagate(False)
        ctk.CTkLabel(
            row,
            text=label,
            font=(T.FONT_FAMILY, 13),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        ).pack(side="left")
        if widget_factory is not None:
            widget_factory(row).pack(side="right")
        elif value is not None:
            ctk.CTkLabel(
                row,
                text=value,
                font=(T.FONT_FAMILY, 13, "bold"),
                text_color=T.TEXT_PRIMARY,
                anchor="e",
            ).pack(side="right")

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
