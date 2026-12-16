"""
OvaLens Operator Desktop GUI (CustomTkinter 60 FPS)
Foundation University Automated Duck Egg Candling & Conveyor Sorting System.
FU slate operator interface with readable typography and persistent safety controls.
"""

import os
import time
import uuid
import threading
import queue
import math
from functools import wraps
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List, Tuple

import cv2
import numpy as np
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk
import customtkinter as ctk
from .select_field import SelectField

from .branding import apply_app_icon, load_brand_image
from .theme import FUTheme, fit_caption
from .desktop_style import configure_desktop, install_entry_focus, fit_dialog_content, add_dialog_stop, finish_dialog_layout
from ..core.camera import CameraGrabber
from ..core.inference import InferenceEngine
from ..core.background_jobs import BackgroundJobs
from ..core.inference_worker import InferenceWorker
from ..core.capture_view import CaptureView
from ..core.operator_flow import OperatorState, validate_batch_config
from ..core.operator_cues import cycle_cue
from ..core.session_metrics import estimate_capacity, format_duration
from ..core.station import EdgeStation
from ..db.local_db import LocalDatabaseManager
from ..sync.sync_worker import BackgroundSyncWorker
from .station_settings import StationSettingsWindow
from .camera_controls import CameraControlsPanel
from .station_readiness import ReadinessFlow, StationReadinessPanel
from .guided_setup import GuidedSetupFlow


def _building_dialog(method):
    """Defer shutdown during Tk's reentrant dialog-construction callbacks."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        if self._closing:
            return
        self._dialog_build_depth = getattr(self, "_dialog_build_depth", 0) + 1
        before = set(self.winfo_children()) if isinstance(self, tk.Misc) else set()
        try:
            result = method(self, *args, **kwargs)
            children = self.winfo_children() if isinstance(self, tk.Misc) else ()
            for window in children:
                if window not in before and isinstance(window, ctk.CTkToplevel):
                    finish_dialog_layout(window)
            return result
        finally:
            self._dialog_build_depth -= 1
    return wrapped


class OvaLensOperatorApp(GuidedSetupFlow, ReadinessFlow, ctk.CTk):
    def __init__(self, camera: CameraGrabber, engine: InferenceEngine,
                 iot: Optional[Any] = None, db: Optional[LocalDatabaseManager] = None,
                 sync_worker: Optional[BackgroundSyncWorker] = None,
                 chamber: Optional[Any] = None,
                 inference_worker: Optional[Any] = None,
                 device_id: str = "STATION-01-RP5",
                 startup_config: Optional[Dict[str, Any]] = None,
                 fullscreen: bool = True,
                 station: Optional[EdgeStation] = None):
        configure_desktop()
        super().__init__()
        install_entry_focus(self)
        apply_app_icon(self)

        if station is None and isinstance(iot, EdgeStation):
            station, iot = iot, None

        self.camera = camera
        self.station = station
        self.engine = engine
        self.iot = iot
        self.db = db
        self.sync_worker = sync_worker
        self.chamber = chamber
        self.inference_worker = inference_worker
        self._operator_state = OperatorState.READY
        self._pending_prediction = None
        self._inference_request_id = None
        self._pending_finalization_id = None
        self._finalization_failed = False
        self._finalization_error = ""
        self._diagnostics_complete = False
        self._batch_complete = False
        self.device_id = device_id
        self._ui_events = queue.Queue()
        self._closing = False
        self._operation_generation = 0
        self._setup_request = None
        self._automatic_complete_cycle = None
        self._camera_panel = None
        self._scan_busy = False
        self._stopping = False
        self._deferred_calibration_revision: Optional[int] = None
        self._calibration_update_dialog = None
        self._deferred_model_revision: Optional[int] = None
        self._model_update_dialog = None

        # Operational parameters from startup config
        cfg = startup_config or {}
        self.conveyor_speed_cm_s  = float(cfg.get("conveyor_speed_cm_s", 12.50))
        self.conveyor_dist_cm     = float(cfg.get("conveyor_dist_cm", 25.00))
        self.servo_pulse_ms       = int(cfg.get("servo_pulse_ms", 250))
        self.display_result_ms    = int(cfg.get("display_result_ms", 1200))
        self.chamber_pause_ms     = int(cfg.get("chamber_pause_ms", 150))       # Settle time inside chamber
        self.conveyor_advance_ms  = int(cfg.get("conveyor_advance_ms", 900))     # Advance time between eggs

        # Batch & Session Configuration (from startup config)
        self.current_session_id: Optional[str] = None
        self._batch_record_ready = False
        self._current_batch_meta: dict = {}
        self._batch_override_confirmed = False
        self._batch_override_required = False
        self._batch_prior_scanned = 0
        self.current_batch_id: str = str(cfg.get("batch_id", ""))
        self.current_batch_code = str(cfg.get("batch_code", self.current_batch_id or "Choose a batch"))
        self._startup_operator = cfg.get("operator")
        self.current_breed: str = str(cfg.get("breed", "KAYUMANGGI"))
        self.current_stage: str = str(cfg.get("stage", "DAY_10"))
        self.target_egg_count: int = int(cfg.get("egg_count", 500))
        self.incubator_id: str = "INCUBATOR-A1"
        self.operator_name: str = "Choose operator"
        self.operator_id = None
        self._operator_roster_loaded = False
        self._startup_guided_setup = True
        self._setup_busy = False
        self._operator_refresh_busy = False
        self.is_session_active: bool = False
        self.is_auto_cycle_running: bool = False
        self.scan_sequence: int = 0

        # Automated Cycle Threading
        self._auto_cycle_thread: Optional[threading.Thread] = None
        self._chamber_thread: Optional[threading.Thread] = None
        self._stop_cycle_event = threading.Event()

        # Live Real-time Inference Cache
        self._latest_detections: List[Dict[str, Any]] = []
        self._last_live_infer_time = 0.0
        self._last_scan_result_time = 0.0

        # Performance & Ergonomics State
        self.is_fullscreen = bool((startup_config or {}).get("fullscreen", fullscreen))
        self.show_crosshairs = True
        self._session_start_time: Optional[float] = None
        self._cached_container_w = 640
        self._cached_container_h = 480

        # Live Counters
        self.total_count = 0
        self.fertile_count = 0
        self.infertile_count = 0
        self.review_count = 0

        # Window Configuration (Industrial Pro Gray Theme)
        self.title("OvaLens — Candling station")
        self.geometry("1280x860")
        self.minsize(1024, 720)
        ctk.set_appearance_mode("light" if FUTheme.appearance == "light" else "dark")
        self.configure(fg_color=FUTheme.BG_LIGHT)
        if self.is_fullscreen:
            try:
                self.attributes("-fullscreen", True)
            except Exception:
                try:
                    self.state("zoomed")
                except Exception:
                    pass

        # Standard Window Exit Confirmation
        self.protocol("WM_DELETE_WINDOW", self.confirm_exit_dialog)

        # Setup UI Layout
        self._build_header()
        self._build_footer()
        self._build_main_layout()
        self.readiness_panel = StationReadinessPanel(self) if self.station else None
        self._jobs = BackgroundJobs()
        if self.inference_worker is None:
            self.inference_worker = InferenceWorker(self.engine)
            self.inference_worker.start()
        self._diagnostic_view = None

        # Keyboard Accelerators & Operator Hotkeys
        self.bind("<space>", self._scan_shortcut)
        self.bind("r", self._stop_shortcut)
        self.bind("R", self._stop_shortcut)
        self.bind("b", lambda event: self._hotkey_action(event, self.open_batch_setup_dialog))
        self.bind("B", lambda event: self._hotkey_action(event, self.open_batch_setup_dialog))
        self.bind("<F1>", lambda event: self._hotkey_action(event, self.open_onboarding_guide))
        self.bind("h", lambda event: self._hotkey_action(event, self.open_onboarding_guide))
        self.bind("H", lambda event: self._hotkey_action(event, self.open_onboarding_guide))
        self.bind("<F11>", lambda event: self._hotkey_action(event, self.toggle_fullscreen, allow_during_cycle=True))
        self.bind("c", lambda event: self._hotkey_action(event, self.toggle_crosshairs, allow_during_cycle=True))
        self.bind("C", lambda event: self._hotkey_action(event, self.toggle_crosshairs, allow_during_cycle=True))
        self.bind("s", lambda event: self._hotkey_action(event, self.open_scan_history_modal))
        self.bind("S", lambda event: self._hotkey_action(event, self.open_scan_history_modal))
        self.bind("<Escape>", self._escape_shortcut)

        # Start Standby Display & Status Loop
        self._render_standby_hud()
        self._update_video_frame()
        self._update_status_loop()
        self._drain_operation_events()
        self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
        self.after(0, self._start_preview)
        self.after(0, self._restore_batch_selection)
        self.after(100, self.run_software_checks)

        # Auto-start operation if invoked with startup configuration
        if startup_config is not None:
            self.after(500, self._auto_start_from_config)


    def _drain_operation_events(self):
        if self._closing:
            return
        try:
            self._jobs.drain()
            self._drain_predictions()
            self._poll_station()
            for _ in range(16):
                try:
                    callback = self._ui_events.get_nowait()
                except queue.Empty:
                    break
                callback()
        except Exception as exc:
            self._log("[UI ERROR] " + str(exc))
        finally:
            if not self._closing:
                self.after(30, self._drain_operation_events)

    def shutdown(self, *, finalize_session=True):
        """Wait asynchronously for queued commits/cleanup before destroying Tk."""
        if self._closing:
            return
        if getattr(self, "_dialog_build_depth", 0):
            self.after(50, lambda: self.shutdown(finalize_session=finalize_session))
            return
        if finalize_session:
            self.stop_or_cancel_session()
        self._closing = True
        self._operation_generation += 1
        done = threading.Event()
        deadline = time.monotonic() + 5.0
        def cleanup():
            try:
                for resource in (getattr(self, "station", None), self.inference_worker,
                                 self.chamber, self.iot, self.sync_worker, self.camera):
                    if resource:
                        try:
                            resource.stop()
                        except Exception as exc:
                            print(f"[SHUTDOWN WARNING] {type(resource).__name__}: {exc}")
            finally:
                self._jobs.close()
                done.set()
        try:
            self._jobs.submit(cleanup, lambda _: None, lambda _: None)
        except (queue.Full, RuntimeError):
            threading.Thread(target=cleanup, daemon=True).start()
        def poll():
            try:
                self._jobs.drain()
            except Exception as exc:
                print("[SHUTDOWN WARNING] Completion callback failed: " + str(exc))
            if done.is_set() or time.monotonic() >= deadline:
                if not done.is_set():
                    print("[SHUTDOWN WARNING] Worker cleanup timed out; interrupted sessions require review.")
                if self._finalization_failed:
                    print("[SHUTDOWN WARNING] Local session was not finalized; reconciliation required.")
                self.destroy()
            else:
                self.after(50, poll)
        self.after(50, poll)


    def _export_report(self, work, label):
        def saved(path):
            self._log("[EXPORT] CSV saved: " + path)
            if label.winfo_exists():
                label.configure(text="Saved: " + os.path.basename(path),
                                text_color=FUTheme.FERTILE_GREEN_TEXT)
        def failed(message):
            self._log("[EXPORT ERROR] " + message)
            if label.winfo_exists():
                label.configure(text="Export failed: " + message,
                                text_color=FUTheme.REJECT_RED_TEXT)
        try:
            self._jobs.submit(work, saved, failed)
        except (queue.Full, RuntimeError) as exc:
            failed(str(exc))

    @staticmethod
    def _is_editable_widget(widget) -> bool:
        return isinstance(widget, (tk.Entry, tk.Text, tk.Spinbox, ttk.Combobox))

    def grab_current(self):
        """Resolve pure-Tcl internal grabs (e.g. Combobox popdown) without KeyError."""
        name = self.tk.call("grab", "current", self._w)
        if not name:
            return None
        path = str(name)
        while path:
            try:
                return self._nametowidget(path)
            except KeyError:
                path = path.rpartition(".")[0]
        return self

    def _hotkey_action(self, event, callback, *, allow_during_cycle: bool = False):
        if event.widget.winfo_toplevel() is not self or self.grab_current() is not None:
            return
        if OvaLensOperatorApp._is_editable_widget(event.widget):
            return
        if not allow_during_cycle and self.is_auto_cycle_running:
            return
        callback()
        return "break"

    def _escape_shortcut(self, event):
        if event.widget.winfo_toplevel() is not self or self.grab_current() is not None:
            return
        panel = getattr(self, "_camera_panel", None)
        if panel is not None and not self.is_session_active and not self.is_auto_cycle_running:
            panel.close()
            return "break"
        if (self.is_session_active or self.is_auto_cycle_running or self.current_session_id is not None
                or self._pending_finalization_id is not None or self._finalization_failed):
            self.open_end_session_modal()
            return "break"
        if getattr(self, "_batch_complete", False) or getattr(self, "_diagnostics_complete", False):
            self.finish_current_batch()
            return "break"

    def _scan_shortcut(self, event):
        # Typing in a dialog or editable field must never start a scan.
        if event.widget.winfo_toplevel() is not self or self.grab_current() is not None:
            return
        if OvaLensOperatorApp._is_editable_widget(event.widget):
            return
        self.trigger_candling_scan()
        return "break"

    def _stop_shortcut(self, event):
        if event.widget.winfo_toplevel() is not self or OvaLensOperatorApp._is_editable_widget(event.widget):
            return
        self.trigger_manual_eject()
        return "break"

    def _ready_guidance(self):
        if not getattr(self, "_batch_record_ready", False) or not getattr(self, "operator_id", None):
            return "Set up a candling run", "Choose an operator and batch with Set up run."
        if getattr(self, "station", None) is None:
            return "Ready for a diagnostic scan", "Use More for a single scan. Automatic sorting requires a configured station."
        if not getattr(self, "_station_prepared", False):
            return "Inspect the empty station", "Check the empty conveyor and gate, then select Prepare station."
        return "Ready to start sorting", "Select Start sorting. Feed an egg only when the camera instruction invites it."

    def _set_operation_state(self, state, message):
        self._operator_state = state
        self._operator_state_msg = message
        color = (FUTheme.INFERTILE_AMBER_TEXT if state in
                 {OperatorState.REVIEW, OperatorState.ERROR, OperatorState.RECOVERY}
                 else FUTheme.TEXT_MUTED)
        titles = {
            OperatorState.READY: "Set up a candling run", OperatorState.CAMERA_STARTING: "Starting camera",
            OperatorState.CLASSIFYING: "Inspecting egg", OperatorState.SAVING: "Saving scan",
            OperatorState.REVIEW: "Inspect this egg", OperatorState.ERROR: "Check station",
            OperatorState.STOPPING: "Stopping", OperatorState.RECOVERY: "Sorting stopped",
            OperatorState.COMPLETE: "Diagnostics complete",
        }
        title = titles.get(state, "Wait")
        if state == OperatorState.READY:
            title, message = OvaLensOperatorApp._ready_guidance(self)
        self._update_cycle_hud("", color, title, detail=message)
        self._set_session_active_state(self.is_session_active or self._scan_busy or self._stopping)

    def _drain_predictions(self):
        try:
            result = self.inference_worker.result_queue.get_nowait()
        except queue.Empty:
            return
        pending = self._pending_prediction
        if pending is None or result.get("request_id") != pending["id"]:
            return
        self._pending_prediction = None
        self._inference_request_id = None
        if pending["generation"] != self._operation_generation or self._closing or self._stopping:
            return
        if time.monotonic() >= pending["deadline"]:
            self._scan_failed("Inference timed out; result discarded.", OperatorState.REVIEW)
            return
        if not OvaLensOperatorApp._diagnostic_stationary(self):
            self._scan_failed("Conveyor moved during the diagnostic; result discarded.")
            return
        frame = pending.get("frame")
        if frame is None or frame.settings_revision != self.camera.settings_revision:
            self._scan_failed("Camera settings changed; result discarded.")
            return
        self._diagnostic_view = CaptureView.create(frame, result)
        self._process_scan_result(result)

    def _scan_failed(self, message, state=OperatorState.ERROR):
        self._scan_busy = False
        self._diagnostic_view = None
        self._latest_detections = []
        self._show_result_status("No scan recorded", message, state.value.capitalize())
        self._set_operation_state(state, message)
        self._log("[" + state.value + "] " + message)

    def _build_header(self):
        self.header_frame = ctk.CTkFrame(self, fg_color=FUTheme.PANEL_LIGHT, corner_radius=0)
        self.header_frame.pack(side="top", fill="x")
        navigation = ctk.CTkFrame(self.header_frame, fg_color="transparent")
        navigation.pack(fill="x", padx=20, pady=10)
        navigation.grid_columnconfigure((0, 2), weight=1, uniform="header_sides")
        brand = ctk.CTkFrame(navigation, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")
        self._header_logo = load_brand_image(size=(26, 26))
        if self._header_logo is not None:
            ctk.CTkLabel(brand, text="", image=self._header_logo).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(brand, text="OvaLens Edge", font=(FUTheme.FONT_FAMILY, 17, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(side="left")

        views = ctk.CTkFrame(navigation, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10)
        views.grid(row=0, column=1, padx=8)
        ctk.CTkLabel(views, text="Station", width=76, height=36, corner_radius=8,
                     font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT,
                     text_color=FUTheme.TEXT_PRIMARY).pack(side="left", padx=(3, 0), pady=3)
        self.history_btn = ctk.CTkButton(views, text="Scan history", width=112, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color="transparent", text_color=FUTheme.TEXT_SECONDARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            command=self.open_scan_history_modal)
        self.history_btn.pack(side="left", padx=3, pady=3)

        self.header_actions = ctk.CTkFrame(navigation, fg_color="transparent")
        self.header_actions.grid(row=0, column=2, sticky="e")
        self.kiosk_btn = ctk.CTkButton(self.header_actions,
            text="Windowed" if self.is_fullscreen else "Kiosk", width=92, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.toggle_fullscreen, text_color_disabled=FUTheme.TEXT_MUTED)
        self.kiosk_btn.pack(side="right", padx=(6, 0))
        self.help_btn = ctk.CTkButton(self.header_actions, text="Guide", width=60, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color="transparent",
            text_color=FUTheme.TEXT_SECONDARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.open_onboarding_guide)
        self.help_btn.pack(side="left", padx=(0, 6))

    def _build_batch_context(self):
        batch = ctk.CTkFrame(self.left_panel, fg_color="transparent")
        batch.pack(fill="x", padx=16, pady=(12, 8))
        self._batch_caption_font = ctk.CTkFont(family=FUTheme.FONT_FAMILY, size=13, weight="bold")
        self._operator_caption_font = ctk.CTkFont(family=FUTheme.FONT_FAMILY, size=13)
        self.batch_btn = ctk.CTkButton(batch, text="Choose batch", width=214, height=36,
            font=self._batch_caption_font, fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.open_batch_setup_dialog, text_color_disabled=FUTheme.TEXT_MUTED)
        self.batch_btn.pack(side="left", padx=(0, 12))
        self.batch_setup_btn = self.batch_btn
        self.operator_label = ctk.CTkLabel(batch, text="Operator: choose registered staff",
            font=self._operator_caption_font, text_color=FUTheme.TEXT_MUTED, anchor="w", width=240)
        self.operator_label.pack(side="left")


    def _center_window(self, dialog, width: int, height: int):
        """Center modal dialog relative to root window and clamp to screen bounds."""
        self.update_idletasks()
        rx = self.winfo_x()
        ry = self.winfo_y()
        rw = self.winfo_width()
        rh = self.winfo_height()

        # Clamp dimensions to prevent modal overflowing lower-res screens / Raspberry Pi touchscreens
        # A withdrawn/new parent can still report 1x1. Fit the display, never
        # collapse a complete form to that transient parent measurement.
        scale = dialog._get_window_scaling()
        available_w = int(self.winfo_screenwidth() / scale) - 48
        available_h = int(self.winfo_screenheight() / scale) - 80
        # A usable desktop parent remains the preferred working area. Small
        # launch/withdrawn parents must not dictate an unusable form size.
        if rw / scale >= 800 and rh / scale >= 600:
            available_w = min(available_w, int(rw / scale) - 24)
            available_h = min(available_h, int(rh / scale) - 32)
        target_w = min(width, available_w)
        target_h = min(height, available_h)

        x = max(0, min(rx + (rw - int(target_w * scale)) // 2, self.winfo_screenwidth() - int(target_w * scale)))
        y = max(0, min(ry + (rh - int(target_h * scale)) // 2, self.winfo_screenheight() - int(target_h * scale) - 48))
        dialog.geometry(f"{target_w}x{target_h}+{x}+{y}")
        dialog.minsize(min(target_w, 880 if width >= 900 else 640), min(target_h, max(360, int(height * .75))))
        fit_dialog_content(dialog)
        self._animate_modal_open(dialog)

    def _animate_modal_open(self, dialog, duration_ms=0):
        """Native dialogs open without decorative animation timers."""
        return

    def _animate_modal_close(self, dialog, on_close=None, duration_ms=0):
        """Destroy the modal before scheduling any follow-up action so its grab is released."""
        def finalize():
            try:
                if dialog.winfo_exists():
                    try:
                        dialog.grab_release()
                    except tk.TclError:
                        pass
                    dialog.destroy()
            finally:
                if on_close and not self._closing:
                    try:
                        self.after(0, on_close)
                    except tk.TclError:
                        pass
        dialog.after_idle(finalize)

    def _build_main_layout(self):
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=20, pady=(12, 8))
        self.main_container.grid_columnconfigure(0, weight=1, minsize=490)
        self.main_container.grid_columnconfigure(1, weight=0)
        self.main_container.grid_rowconfigure(0, weight=1)

        self.left_panel = ctk.CTkFrame(self.main_container, fg_color=FUTheme.PANEL_LIGHT,
                                      corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        self.left_panel.grid(row=0, column=0, sticky="nsew")
        self._build_batch_context()
        self._build_camera_view()

        self.right_panel = ctk.CTkFrame(self.main_container, fg_color=FUTheme.PANEL_LIGHT,
                                       width=344, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        self.right_panel.grid(row=0, column=1, sticky="nsew", padx=(14, 0))
        self.right_panel.pack_propagate(False)
        self._build_scan_summary()

    def _build_expand_icon(self):
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        ink = (226, 232, 240, 255)
        w = 3
        # Four rounded-feel corner brackets (2x supersampled -> crisp 16x16 icon)
        for points in (
            [(5, 12), (5, 5), (12, 5)],
            [(20, 5), (27, 5), (27, 12)],
            [(5, 20), (5, 27), (12, 27)],
            [(20, 27), (27, 27), (27, 20)],
        ):
            draw.line(points, fill=ink, width=w, joint="curve")
        icon = img.resize((16, 16), Image.Resampling.LANCZOS)
        self._expand_icon = ctk.CTkImage(light_image=icon, dark_image=icon, size=(16, 16))
        return self._expand_icon

    def _build_camera_view(self):
        self.cycle_hud = ctk.CTkFrame(self.left_panel, fg_color="transparent")
        self.cycle_hud.pack(side="bottom", fill="x", padx=16, pady=(10, 14))
        # Retained for state updates; the instruction itself carries emphasis.
        self.cycle_status_dot = ctk.CTkLabel(self.cycle_hud, text="", width=0)
        self.camera_controls_btn = ctk.CTkButton(self.cycle_hud, text="Camera controls",
            width=126, height=36, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            command=self.open_camera_controls, text_color_disabled=FUTheme.TEXT_MUTED)
        self.camera_controls_btn.pack(side="right", padx=(12, 0))
        cue_body = ctk.CTkFrame(self.cycle_hud, fg_color="transparent")
        cue_body.pack(side="left", fill="both", expand=True)
        self.cycle_status_label = ctk.CTkLabel(cue_body, text="Set up a candling run", anchor="w",
            justify="left", font=(FUTheme.FONT_FAMILY, 21, "bold"), text_color=FUTheme.TEXT_PRIMARY)
        self.cycle_status_label.pack(fill="x")
        self.cycle_detail_label = ctk.CTkLabel(cue_body, text="Choose a batch to begin.",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY,
            justify="left", anchor="w")
        self.cycle_detail_label.pack(fill="x", pady=(3, 0))
        def wrap_cue(event):
            width = max(160, event.width - 4)
            if width != getattr(self, "_cue_wrap_width", None):
                self._cue_wrap_width = width
                self.cycle_status_label.configure(wraplength=width)
                self.cycle_detail_label.configure(wraplength=width)
        cue_body.bind("<Configure>", wrap_cue)

        self.video_container = ctk.CTkFrame(self.left_panel, fg_color=FUTheme.DARKROOM_VIEWPORT,
                                           corner_radius=12)
        self.video_container.pack(fill="both", expand=True, padx=16)
        self.video_container.pack_propagate(False)
        def video_resize(event):
            if event.width > 50 and event.height > 50:
                self._cached_container_w, self._cached_container_h = event.width, event.height
        self.video_container.bind("<Configure>", video_resize)
        self.video_label = tk.Label(self.video_container, bg=FUTheme.DARKROOM_VIEWPORT,
                                    bd=0, highlightthickness=0)
        self.video_label.place(relx=.5, rely=.5, anchor="center")
        self._current_photo = None
        self._current_photo_size = None
        self.standby_frame = ctk.CTkFrame(self.video_container, fg_color="transparent")
        self.standby_frame.place(relx=.5, rely=.5, anchor="center")
        self.camera_pill = ctk.CTkFrame(self.video_container, fg_color="#1A202C", corner_radius=14, height=30)
        self.camera_pill.place(x=14, y=14)
        self.camera_status_dot = ctk.CTkFrame(self.camera_pill, width=8, height=8, corner_radius=4,
            fg_color="#64748B")
        self.camera_status_dot.pack(side="left", padx=(11, 7), pady=11)
        self.camera_label = ctk.CTkLabel(self.camera_pill, text="Camera", height=26,
            fg_color="transparent", text_color=FUTheme.VIEWPORT_TEXT,
            font=(FUTheme.FONT_FAMILY, 13, "bold"))
        self.camera_label.pack(side="left", padx=(0, 12), pady=2)
        self.viewport_expand_btn = ctk.CTkButton(
            self.video_container, text="", image=self._build_expand_icon(), width=36, height=36,
            corner_radius=10, border_width=0,
            fg_color="#1A202C", hover_color="#283142",
            command=self.toggle_fullscreen,
        )
        self.viewport_expand_btn.place(relx=1.0, x=-14, y=14, anchor="ne")
        self.camera_pill.lift()
        self.viewport_expand_btn.lift()

    def _build_scan_summary(self):
        self.result_banner = ctk.CTkFrame(self.right_panel, fg_color="transparent")
        self.result_banner.pack(fill="x", padx=16, pady=(14, 0))
        result_top = ctk.CTkFrame(self.result_banner, fg_color="transparent")
        result_top.pack(fill="x", padx=8)
        ctk.CTkLabel(result_top, text="Latest scan", font=(FUTheme.FONT_FAMILY, 14, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(side="left")
        self.result_badge = ctk.CTkLabel(result_top, text="", font=(FUTheme.FONT_FAMILY, 13),
            text_color=FUTheme.TEXT_MUTED)
        self.result_badge.pack(side="right")
        self.result_title = ctk.CTkLabel(self.result_banner, text="Waiting for an egg",
            font=(FUTheme.FONT_FAMILY, 27, "bold"), text_color=FUTheme.TEXT_PRIMARY,
            anchor="w", justify="left", wraplength=304)
        self.result_title.pack(fill="x", padx=8)
        self.confidence_row = ctk.CTkFrame(self.result_banner, fg_color="transparent")
        ctk.CTkLabel(self.confidence_row, text="Confidence", font=(FUTheme.FONT_FAMILY, 13),
                     text_color=FUTheme.TEXT_SECONDARY).pack(side="left")
        self.latency_label = ctk.CTkLabel(self.confidence_row, text="", font=(FUTheme.FONT_FAMILY, 12),
                                         text_color=FUTheme.TEXT_MUTED)
        self.latency_label.pack(side="left", padx=10)
        self.confidence_value = ctk.CTkLabel(self.confidence_row, text="", font=(FUTheme.FONT_FAMILY, 14, "bold"),
                                            text_color=FUTheme.TEXT_PRIMARY)
        self.confidence_value.pack(side="right")
        self.confidence_bar = ctk.CTkProgressBar(self.result_banner, height=5, corner_radius=3,
            fg_color=FUTheme.PANEL_LIGHT_ALT, progress_color=FUTheme.FERTILE_GREEN)
        self.confidence_bar.set(0)
        self.result_subtitle = ctk.CTkLabel(self.result_banner, text="Results appear during sorting.",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY,
            wraplength=304, anchor="w", justify="left")
        self.result_subtitle.pack(fill="x", padx=8, pady=(4, 0))
        counters = self.counters_frame = ctk.CTkFrame(self.right_panel, fg_color="transparent")
        counters.pack(fill="x", padx=20, pady=(12, 8))
        ctk.CTkFrame(counters, height=1, fg_color=FUTheme.BORDER).pack(fill="x", pady=(0, 8))
        heading = ctk.CTkFrame(counters, fg_color="transparent")
        heading.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(heading, text="Run summary", font=(FUTheme.FONT_FAMILY, 14, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(heading, text="Day 10", font=(FUTheme.FONT_FAMILY, 13),
                     text_color=FUTheme.TEXT_MUTED).pack(side="right")
        progress = ctk.CTkFrame(counters, fg_color="transparent")
        progress.pack(fill="x")
        self.progress_pct_label = ctk.CTkLabel(progress, text="0% of target", height=20, font=(FUTheme.FONT_FAMILY, 12),
                                              text_color=FUTheme.TEXT_MUTED)
        self.progress_pct_label.pack(side="right")
        self.speed_eta_label = ctk.CTkLabel(progress, text="", height=20,
            font=(FUTheme.FONT_FAMILY, 12), text_color=FUTheme.TEXT_MUTED, anchor="w")
        self.speed_eta_label.pack(side="left")
        self.progress_bar = ctk.CTkProgressBar(counters, height=5, corner_radius=3,
            fg_color=FUTheme.PANEL_LIGHT_ALT, progress_color=FUTheme.BRAND_TEXT)
        self.progress_bar.pack(fill="x", pady=(0, 4))
        self.progress_bar.set(0)
        rows = ctk.CTkFrame(counters, fg_color="transparent")
        rows.pack(fill="x")
        self.box_total = self._create_count_row(rows, "Scanned", f"0 / {self.target_egg_count}", 0, FUTheme.TEXT_PRIMARY)
        self.box_fertile = self._create_count_row(rows, "Fertile", "0 (0%)", 1, FUTheme.FERTILE_GREEN_TEXT)
        self.box_infertile = self._create_count_row(rows, "Infertile / penoy", "0", 2, FUTheme.INFERTILE_AMBER_TEXT)
        self.box_review = self._create_count_row(rows, "Needs review", "0", 3, FUTheme.TEXT_PRIMARY)
        ctk.CTkFrame(self.right_panel, height=1, fg_color=FUTheme.BORDER).pack(fill="x", padx=20)
        log_frame = ctk.CTkFrame(self.right_panel, fg_color="transparent")
        log_frame.pack(fill="both", expand=True, padx=20, pady=(6, 14))
        ctk.CTkLabel(log_frame, text="Recent activity", font=(FUTheme.FONT_FAMILY, 13, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w")
        self.log_textbox = ctk.CTkTextbox(log_frame, fg_color=FUTheme.PANEL_LIGHT,
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY,
            corner_radius=0, border_width=0)
        self.log_textbox.pack(fill="both", expand=True, pady=(6, 0))
        self.log_textbox.configure(state="disabled")


    def _render_standby_hud(self):
        """Explain camera setup directly in the idle viewport."""
        for child in self.standby_frame.winfo_children():
            child.destroy()

        # The camera well is the empty-state surface; no nested floating card.
        ctk.CTkLabel(self.standby_frame, text="Camera preview",
                     font=(FUTheme.FONT_FAMILY, 22, "bold"),
                     text_color=FUTheme.VIEWPORT_TEXT).pack(padx=24, pady=(16, 8))
        ctk.CTkLabel(self.standby_frame, text="Waiting for the camera.\nUse More to retry the connection.",
                     font=(FUTheme.FONT_FAMILY, 14), text_color=FUTheme.VIEWPORT_MUTED,
                     justify="center").pack(padx=24, pady=(0, 16))
        ctk.CTkLabel(self.standby_frame, text="F1  Operator guide     More  Camera diagnostics",
                     font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.VIEWPORT_MUTED).pack(padx=20, pady=(0, 16))

    def _create_count_row(self, parent, label_text: str, value_text: str, row: int, color: str):
        parent.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(parent, text=label_text, anchor="w",
                     font=(FUTheme.FONT_FAMILY, 14), text_color=FUTheme.TEXT_SECONDARY).grid(
                         row=row, column=0, sticky="w", padx=6, pady=1)
        value = ctk.CTkLabel(parent, text=value_text, anchor="e",
                             font=(FUTheme.FONT_FAMILY, 20, "bold"), text_color=color)
        value.grid(row=row, column=1, sticky="e", padx=6, pady=1)
        return value

    def _build_footer(self):
        self.footer_frame = ctk.CTkFrame(self, fg_color=FUTheme.PANEL_LIGHT,
                                        corner_radius=0, height=68)
        self.footer_frame.pack(side="bottom", fill="x")
        self.session_btn = ctk.CTkButton(self.footer_frame, text="Start sorting", width=144, height=44,
            font=(FUTheme.FONT_FAMILY, 14, "bold"), fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            command=self.toggle_auto_session, corner_radius=8, border_width=0)
        self.session_btn.pack(side="left", padx=(20, 8), pady=12)
        self.flow_label = ctk.CTkLabel(self.footer_frame, text="Step 1 of 3 - Choose operator and batch",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY,
            anchor="w", justify="left", wraplength=260, width=1)
        self.flow_label.pack(side="left", fill="x", expand=True, padx=8)
        self.eject_btn = ctk.CTkButton(self.footer_frame, text="STOP [R]", width=102, height=44,
            font=(FUTheme.FONT_FAMILY, 14, "bold"), fg_color=FUTheme.REJECT_RED,
            hover_color=FUTheme.REJECT_RED_HOVER, text_color=FUTheme.TEXT_WHITE,
            command=self.trigger_manual_eject, corner_radius=8, border_width=0)
        self.eject_btn.pack(side="right", padx=(10, 20), pady=12)
        self.pause_btn = ctk.CTkButton(self.footer_frame, text="Pause", width=92, height=40,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.toggle_sorting_pause, text_color_disabled=FUTheme.TEXT_MUTED)
        self.light_btn = ctk.CTkButton(self.footer_frame, text="Turn light on", width=118, height=40,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.toggle_manual_light, text_color_disabled=FUTheme.TEXT_MUTED)
        self.light_btn.pack(side="right", padx=6, pady=14)
        self.scan_btn = ctk.CTkButton(self.footer_frame, text="Single Scan [SPACE]", width=152, height=40,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.TEXT_PRIMARY, fg_color=FUTheme.PANEL_LIGHT_ALT,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0, command=self.trigger_candling_scan, text_color_disabled=FUTheme.TEXT_MUTED)
        self.cancel_btn = ctk.CTkButton(self.footer_frame, text="End Session [ESC]", width=148, height=40,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.TEXT_PRIMARY,
            fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.open_end_session_modal, text_color_disabled=FUTheme.TEXT_MUTED)
        self.finish_btn = ctk.CTkButton(self.footer_frame, text="Run summary", width=124, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.TEXT_WHITE,
            fg_color=FUTheme.FERTILE_GREEN, hover_color=FUTheme.FERTILE_GREEN_HOVER,
            corner_radius=8, border_width=0, command=self.finish_current_batch)
        self.settings_btn = ctk.CTkButton(self.header_actions, text="Settings", width=80, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, command=self.open_calibration_dialog, text_color_disabled=FUTheme.TEXT_MUTED)
        self.settings_btn.pack(side="left")
        self.more_btn = ctk.CTkButton(self.header_actions, text="More", width=62, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            command=self.open_tools_menu)
        self.more_btn.pack(side="left", padx=(6, 0))
        self.tools_menu = tk.Menu(self, tearoff=False, bg=FUTheme.PANEL_LIGHT,
            fg=FUTheme.TEXT_PRIMARY, activebackground=FUTheme.PANEL_ACCENT,
            activeforeground=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, -FUTheme.FONT_BODY))
        self.tools_menu.add_command(label="Single scan    Space", command=self.trigger_candling_scan)
        self.tools_menu.add_command(label="Station settings", command=self.open_calibration_dialog)
        self.tools_menu.add_command(label="Retry camera preview", command=self._start_preview)
        self.tools_menu.add_command(label="Camera controls", command=self.open_camera_controls)
        self.tools_menu.add_command(label="End current session", command=self.open_end_session_modal)

        self.station_strip = ctk.CTkFrame(self, fg_color=FUTheme.BG_LIGHT, corner_radius=0)
        self.station_strip.pack(side="bottom", fill="x")
        status = ctk.CTkFrame(self.station_strip, fg_color="transparent")
        status.pack(fill="x", padx=24, pady=6)
        self.iot_status_badge = ctk.CTkLabel(status, text="Sorter: not prepared",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY)
        self.iot_status_badge.pack(side="left", padx=(0, 24))
        self.net_status_badge = ctk.CTkLabel(status, text="Sync: checking",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_MUTED)
        self.net_status_badge.pack(side="left", padx=(0, 24))
        self.station_status = ctk.CTkLabel(status, text="Camera idle", anchor="w",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_MUTED)
        self.station_status.pack(side="left", fill="x", expand=True)
        self.fps_label = ctk.CTkLabel(status, text="0 fps", font=(FUTheme.FONT_FAMILY, 13),
                                     text_color=FUTheme.TEXT_MUTED)
        self.fps_label.pack(side="right")
        # Legacy controls remain for Tools; the inspection dialog owns daily preparation.
        self.setup_row = ctk.CTkFrame(self.station_strip, fg_color="transparent")
        self.setup_inspected = ctk.BooleanVar(value=False)
        self.setup_check = ctk.CTkCheckBox(self.setup_row, text="Conveyor empty, aligned; gate checked",
            variable=self.setup_inspected, command=lambda: self._set_session_active_state(False))
        self.prepare_btn = ctk.CTkButton(self.setup_row, text="Prepare station", command=self.prepare_station)
        self.setup_notice = ctk.CTkLabel(self.setup_row, text="Confirm an empty conveyor, then prepare.")
        self.review_row = ctk.CTkFrame(self.station_strip, fg_color=FUTheme.INFERTILE_AMBER_CARD,
                                      corner_radius=10)
        ctk.CTkLabel(self.review_row, text="Review this egg", font=(FUTheme.FONT_FAMILY, 13, "bold"),
                     text_color=FUTheme.INFERTILE_AMBER_TEXT).pack(side="left", padx=16)
        self.review_buttons = []
        for label, classification in (("Confirm fertile", "FERTILE"), ("Confirm infertile", "INFERTILE"), ("Confirm empty", "EMPTY")):
            button = ctk.CTkButton(self.review_row, text=label, width=130, height=36,
                font=(FUTheme.FONT_FAMILY, 13, "bold"), state="disabled", fg_color=FUTheme.PANEL_LIGHT,
                text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
                corner_radius=8, border_width=0,
                command=lambda c=classification: self._resolve_station_review(c), text_color_disabled=FUTheme.TEXT_MUTED)
            button.pack(side="right", padx=6, pady=10)
            self.review_buttons.append(button)

        self.calibration_update_row = ctk.CTkFrame(
            self.station_strip, fg_color=FUTheme.PANEL_LIGHT,
            border_width=0, corner_radius=10
        )
        self.calibration_update_label = ctk.CTkLabel(
            self.calibration_update_row, text="", font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.TEXT_PRIMARY, anchor="w"
        )
        self.calibration_update_label.pack(side="left", padx=16, pady=10, fill="x", expand=True)
        self.calibration_later_btn = ctk.CTkButton(
            self.calibration_update_row, text="Later", width=80, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0,
            command=self._defer_pending_calibration
        )
        self.calibration_later_btn.pack(side="right", padx=(6, 12), pady=8)
        self.calibration_review_btn = ctk.CTkButton(
            self.calibration_update_row, text="Review update", width=130, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            corner_radius=8, border_width=0, text_color_disabled=FUTheme.TEXT_MUTED,
            command=self.open_calibration_update_dialog
        )
        self.calibration_review_btn.pack(side="right", padx=6, pady=8)

        self.model_update_row = ctk.CTkFrame(
            self.station_strip, fg_color=FUTheme.PANEL_LIGHT,
            border_width=0, corner_radius=10
        )
        self.model_update_label = ctk.CTkLabel(
            self.model_update_row, text="", font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.TEXT_PRIMARY, anchor="w"
        )
        self.model_update_label.pack(side="left", padx=16, pady=10, fill="x", expand=True)
        self.model_later_btn = ctk.CTkButton(
            self.model_update_row, text="Later", width=80, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0,
            command=self._defer_pending_model_update
        )
        self.model_later_btn.pack(side="right", padx=(6, 12), pady=8)
        self.model_review_btn = ctk.CTkButton(
            self.model_update_row, text="Review model", width=130, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            corner_radius=8, border_width=0, text_color_disabled=FUTheme.TEXT_MUTED,
            command=self.open_model_update_dialog
        )
        self.model_review_btn.pack(side="right", padx=6, pady=8)


    def _refresh_pause_control(self):
        if not hasattr(self, "pause_btn"):
            return
        cycle = getattr(getattr(self, "station", None), "cycle", None)
        visible = bool(cycle is not None and callable(getattr(cycle, "request_pause", None))
                       and cycle.active and self.is_auto_cycle_running)
        state = cycle.status["state"] if visible else ""
        pending = bool(visible and cycle.pause_requested)
        resuming = bool(visible and cycle.resume_requested)
        text = ("Resuming..." if resuming or state == "RESUMING" else "Resume" if state == "PAUSED"
                else "Pausing..." if pending or state == "PAUSING" else "Pause")
        allowed = (visible and not self._stopping and not self._closing
                   and state not in {"MANUAL_REVIEW", "PAUSING", "RESUMING", "COMPLETE", "RECOVERY_REQUIRED"}
                   and not resuming and (state == "PAUSED" or not pending))
        signature = visible, text, allowed
        if signature == getattr(self, "_pause_signature", None):
            return
        self._pause_signature = signature
        if visible:
            self.pause_btn.pack(side="left", padx=6, pady=14, after=self.session_btn)
        else:
            self.pause_btn.pack_forget()
        self.pause_btn.configure(text=text, state="normal" if allowed else "disabled")

    def toggle_sorting_pause(self):
        cycle = getattr(getattr(self, "station", None), "cycle", None)
        if self._stopping or self._closing or not self.is_auto_cycle_running or cycle is None or not cycle.active:
            return
        try:
            if cycle.status["state"] == "PAUSED":
                cycle.resume()
                self._log("[CYCLE] Resume requested; checking the held rig.")
            elif cycle.status["state"] != "MANUAL_REVIEW" and not cycle.pause_requested:
                cycle.request_pause()
                self._log("[CYCLE] Pause requested; finishing the current motion or egg first.")
        except RuntimeError as exc:
            self._log("[CYCLE] " + str(exc))
        self._refresh_pause_control()

    def _manual_light_allowed(self):
        station = getattr(self, "station", None)
        panel = getattr(self, "_camera_panel", None)
        profile = getattr(getattr(station, "settings", None), "rig_profile", None)
        return (station is not None and profile in {"three_v3", "unified_v4"}
                and not self._closing and not self._stopping
                and not self._scan_busy and not self.is_auto_cycle_running and not station.active
                and not getattr(self, "_setup_busy", False) and not getattr(self, "_light_busy", False)
                and not (panel is not None and panel.pending) and self.grab_current() is None)

    def _refresh_light_control(self):
        if not hasattr(self, "light_btn"):
            return
        station = getattr(self, "station", None)
        link = getattr(station, "light_link", None)
        report = link.snapshot() if link is not None else None
        available = report is not None and report.connected and report.identified and not report.error
        value = report.telemetry.get("LIGHT") if available else None
        allowed = OvaLensOperatorApp._manual_light_allowed(self)
        busy = getattr(self, "_light_busy", False)
        text = "Switching light..." if busy else "Turn light off" if value == "1" else "Turn light on"
        if link is not None and not available and not busy:
            text = "Retry light"
        if station is not None and station.active:
            text = "Light: ON" if value == "1" else "Light: OFF"
        signature = text, allowed
        if signature != getattr(self, "_light_signature", None):
            self._light_signature = signature
            self.light_btn.configure(text=text, state="normal" if allowed else "disabled")

    def toggle_manual_light(self):
        if not self._manual_light_allowed():
            return
        link = self.station.light_link
        report = link.snapshot() if link is not None else None
        enabled = report is None or not report.connected or not report.identified or bool(report.error) or report.telemetry.get("LIGHT") != "1"
        cancel = self._light_request_cancel = threading.Event()
        generation = self._operation_generation
        self._light_busy = True
        self._set_session_active_state(self.is_session_active)
        self._log("[LIGHT] Switching candling light " + ("on..." if enabled else "off..."))
        def work():
            if cancel.is_set() or generation != self._operation_generation:
                return None
            return self.station.set_manual_light(enabled, cancel=cancel)
        def finished(message, failed=False):
            self._light_busy = False
            if self._closing:
                return
            if message and generation == self._operation_generation:
                self._log("[LIGHT] " + ("Could not switch light: " if failed else "") + str(message))
                panel = getattr(self, "_camera_panel", None)
                if failed and panel is not None:
                    panel.notice.configure(text="Could not switch light: " + str(message))
            self._set_session_active_state(self.is_session_active)
        try:
            self._jobs.submit(work, finished, lambda message: finished(message, True))
        except (queue.Full, RuntimeError) as exc:
            finished(str(exc), True)

    def _camera_tuning_allowed(self):
        return (self.station is not None and not self._closing
                and not self._stopping and not self._scan_busy and not self.current_session_id
                and not self.is_session_active and not self.is_auto_cycle_running
                and not self._finalization_failed and not self._pending_finalization_id
                and not getattr(self, "_setup_busy", False) and not getattr(self, "_light_busy", False) and not self.station.active
                and self.grab_current() is None)

    def open_camera_controls(self):
        if not self._camera_tuning_allowed():
            self._log("[CAMERA] Finish the current operation before tuning the camera.")
            return
        if self._camera_panel is not None:
            self._camera_panel.lift()
            return
        self._camera_panel = CameraControlsPanel(self)
        self._set_session_active_state(False)

    def open_tools_menu(self):
        try:
            self.tools_menu.tk_popup(self.more_btn.winfo_rootx(),
                                     self.more_btn.winfo_rooty() + self.more_btn.winfo_height() + 6)
        finally:
            self.tools_menu.grab_release()

    def _start_preview(self):
        if self._closing or self._stopping or getattr(self, "_setup_busy", False):
            return
        if not self.camera.is_running:
            start = getattr(self.camera, "start", None)
            if not callable(start):
                return
            try:
                start()
            except Exception as exc:
                self._set_operation_state(OperatorState.ERROR, str(exc))
                return
        deadline = time.monotonic() + 10
        def ready():
            if self._closing or self._stopping:
                return
            snapshot = getattr(self.camera, "snapshot", None)
            if callable(snapshot) and snapshot(copy=False) is not None:
                self.standby_frame.place_forget()
                if getattr(self, "_operator_state", None) == OperatorState.ERROR and "camera 0" in getattr(self, "_operator_state_msg", ""):
                    self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
            elif time.monotonic() < deadline and not self.camera.last_error:
                self.after(50, ready)
            elif not getattr(self, "_setup_busy", False) and not self.is_auto_cycle_running:
                snapshot = getattr(self.camera, "snapshot", None)
                if callable(snapshot) and snapshot(copy=False) is not None:
                    self.standby_frame.place_forget()
                    if getattr(self, "_operator_state", None) == OperatorState.ERROR and "camera 0" in getattr(self, "_operator_state_msg", ""):
                        self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
                else:
                    self._set_operation_state(OperatorState.ERROR, "Check camera 0; use More to retry the preview")
        ready()

    def _set_session_active_state(self, is_active: bool):
        """Refresh controls from pending work and local session identity."""
        is_active = is_active or self.current_session_id is not None
        station = getattr(self, "station", None)
        cycle = station.cycle if station is not None else None
        tuning = getattr(self, "_camera_panel", None) is not None
        OvaLensOperatorApp._refresh_light_control(self)
        OvaLensOperatorApp._refresh_pause_control(self)
        signature = (is_active, self.current_session_id, self.is_auto_cycle_running,
                     self._scan_busy, self._stopping, self._closing,
                     self._pending_finalization_id, self._finalization_failed,
                     bool(self.inference_worker.busy), self._diagnostics_complete,
                     cycle.session_id if cycle is not None else None,
                     bool(getattr(self, "_batch_complete", False)),
                     bool(self.setup_inspected.get()) if hasattr(self, "setup_inspected") else False,
                     getattr(self, "_setup_busy", False), bool(getattr(station, "calibrated", False)),
                     bool(getattr(self, "_station_prepared", False)), bool(getattr(self, "_batch_record_ready", False)),
                     bool(getattr(station, "boards", None)), tuning, getattr(self, "_light_busy", False))
        signature += (getattr(self, "operator_id", None),)
        if hasattr(self, "setup_row"):
            self._refresh_setup_controls(is_active)
        if signature == getattr(self, "_controls_signature", None):
            return
        self._controls_signature = signature
        if is_active:
            if self.is_auto_cycle_running:
                self.cancel_btn.pack_forget()
                self.session_btn.configure(
                    fg_color=FUTheme.REJECT_RED,
                    hover_color=FUTheme.REJECT_RED_HOVER
                )
            else:
                self.cancel_btn.pack(side="left", padx=6, pady=14, after=self.eject_btn)
        else:
            self.cancel_btn.pack_forget()
            self.session_btn.configure(
                text="Start next batch" if getattr(self, "_batch_complete", False) else "Start sorting", fg_color=FUTheme.PRIMARY_MAROON,
                hover_color=FUTheme.HOVER_MAROON
            )
        is_complete = bool(getattr(self, "_batch_complete", False) or getattr(self, "_diagnostics_complete", False))
        if hasattr(self, "finish_btn"):
            if is_complete and not is_active:
                self.finish_btn.pack(side="left", padx=6, pady=12, after=self.session_btn)
            else:
                self.finish_btn.pack_forget()
        blocked = self._pending_finalization_id is not None or self._finalization_failed
        setup_busy = getattr(self, "_setup_busy", False) or getattr(self, "_light_busy", False)
        state = "disabled" if is_active or self._scan_busy or self._stopping or blocked or setup_busy or tuning else "normal"
        self.batch_setup_btn.configure(state=state)
        self.settings_btn.configure(state=state)
        station = getattr(self, "station", None)
        automatic_session = station is not None and station.cycle is not None and self.current_session_id == station.cycle.session_id
        busy = self._scan_busy or self._stopping or self._closing or self.inference_worker.busy or self.is_auto_cycle_running or automatic_session or setup_busy or tuning
        dual = getattr(getattr(station, "settings", None), "rig_profile", None) == "dual_v2"
        needs_setup = (station is not None and not is_active and not getattr(self, "_batch_complete", False)
                       and (not getattr(self, "_batch_record_ready", False) or not
                            (station.calibrated and self.setup_inspected.get() if dual else getattr(self, "_station_prepared", False))))
        self.session_btn.configure(state="disabled" if self._scan_busy or self._stopping or blocked or setup_busy or tuning or (self.inference_worker.busy and not self.is_auto_cycle_running) or (is_active and not self.is_auto_cycle_running) else "normal",
                                   text="Preparing..." if setup_busy else "Cancel run" if self.is_auto_cycle_running else "Set up run" if not getattr(self, "_batch_record_ready", False) or not getattr(self, "operator_id", None) or getattr(self, "_batch_complete", False) else "Prepare station" if needs_setup else "Start sorting")
        self.scan_btn.configure(state="disabled" if busy or blocked or self._diagnostics_complete else "normal",
                                text="Working…" if self._scan_busy else "Single Scan [SPACE]")
        self.cancel_btn.configure(state="disabled" if self._stopping else "normal",
                                  text="Retry Finalization" if blocked else "End Session [ESC]")
        if hasattr(self, "flow_label"):
            step = ("Close Camera controls to continue" if tuning else
                    "Preparing station - Keep the belt empty" if getattr(self, "_setup_busy", False) else
                    "Wait for the light switch to finish" if getattr(self, "_light_busy", False) else
                    "Save this run before starting another" if blocked else
                    "Sorting - Follow the camera instruction" if self.is_auto_cycle_running else
                    "Run saved - Open the summary for run options" if is_complete else
                    "Step 1 of 3 - Choose operator and batch" if not getattr(self, "_batch_record_ready", False) or not getattr(self, "operator_id", None) else
                    "Step 2 of 3 - Inspect the empty station" if needs_setup else
                    "Step 3 of 3 - Ready to start sorting")
            self.flow_label.configure(text=step)
        if (hasattr(self, "cycle_hud") and getattr(self, "_operator_state", None) == OperatorState.READY
                and not is_active and not setup_busy and not tuning and not blocked and not is_complete):
            title, instruction = OvaLensOperatorApp._ready_guidance(self)
            self._update_cycle_hud("", FUTheme.TEXT_PRIMARY, title, detail=instruction)
        if hasattr(self, "tools_menu"):
            self.tools_menu.entryconfigure(4, state="normal" if self.current_session_id else "disabled")
            self.tools_menu.entryconfigure(2, state=state)
            self.tools_menu.entryconfigure(0, state="disabled" if busy or blocked or self._diagnostics_complete else "normal")
            self.tools_menu.entryconfigure(1, state=state)
            self.tools_menu.entryconfigure(3, state=state)
        if hasattr(self, "camera_controls_btn"):
            self.camera_controls_btn.configure(state="disabled" if is_active or self._scan_busy or self._stopping or blocked or setup_busy or self._closing or station is None else "normal")
        if blocked:
            self.cancel_btn.pack(side="left", padx=6, pady=14, after=self.eject_btn)

    def _refresh_setup_controls(self, is_active):
        busy = getattr(self, "_setup_busy", False)
        visible = self.station is not None and not is_active and not self._closing and not getattr(self, "_batch_complete", False)
        allowed = (not busy and not self._scan_busy and not self._stopping
                   and not getattr(self, "_light_busy", False) and not self._finalization_failed
                   and self._pending_finalization_id is None and getattr(self, "_camera_panel", None) is None)
        signature = (visible, busy, self._scan_busy, self._stopping, allowed,
                     self.setup_inspected.get(), getattr(self, "_batch_record_ready", False), getattr(self, "_station_prepared", False))
        if signature == getattr(self, "_setup_controls_signature", None):
            return
        self._setup_controls_signature = signature
        self.setup_row.pack_forget()
        batch_ready = getattr(self, "_batch_record_ready", False)
        self.setup_check.configure(state="disabled" if busy or self._scan_busy or self._stopping else "normal")
        self.prepare_btn.configure(state="normal" if allowed and self.setup_inspected.get() else "disabled",
                                   text="Preparing..." if busy else "Prepare again" if getattr(self, "_station_prepared", False) else "Prepare station",
                                   fg_color=FUTheme.PANEL_LIGHT_ALT if getattr(self, "_station_prepared", False) else FUTheme.PRIMARY_MAROON)
        if not batch_ready:
            self.setup_notice.configure(text="Choose or create a batch in Batch setup first, then Prepare station.")
        elif not self.setup_inspected.get():
            self.setup_notice.configure(text="Confirm the conveyor is empty, aligned and the gate checked.")
        else:
            self.setup_notice.configure(text="Confirm an empty conveyor, then Prepare station. Connection can reset boards and move the gate to neutral; the belt stays stopped.")


    @_building_dialog
    def open_end_session_modal(self, event=None):
        """Interactive End Session modal with run summary statistics and direct CSV export."""
        if self._pending_finalization_id or self._finalization_failed:
            self.stop_or_cancel_session()
            return
        if self._scan_busy or self._stopping:
            self.stop_or_cancel_session()
            return
        # If no scans recorded and camera is idle, instantly stop without prompt
        if self.total_count == 0 and not self.is_auto_cycle_running and not self.camera.is_running:
            self.stop_or_cancel_session()
            return

        session_id = self.current_session_id
        cycle = getattr(getattr(self, "station", None), "cycle", None)
        automatic = cycle is not None and cycle.session_id == session_id
        if self.is_auto_cycle_running and self.chamber:
            self.chamber.stop()

        dialog = ctk.CTkToplevel(self)
        dialog.title("Cancel sorting run" if automatic else "End candling session")
        dialog.geometry("760x700")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 760, 700)

        card = ctk.CTkFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=16, pady=16)
        content = ctk.CTkScrollableFrame(card, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        # Header with Alert / Session Icon
        icon_row = ctk.CTkFrame(content, fg_color="transparent")
        icon_row.pack(fill="x", padx=16, pady=(16, 2))

        ctk.CTkLabel(
            icon_row, text="Cancel this sorting run?" if automatic else "End active candling session?",
            font=(FUTheme.FONT_FAMILY, 17, "bold"), text_color=FUTheme.TEXT_PRIMARY
        ).pack(side="left")

        ctk.CTkLabel(
            content,
            text=f"Batch: {self.current_batch_code}  •  Breed: {self.current_breed}  •  Stage: {self.current_stage}\nOperator: {self.operator_name}  •  Device: {self.device_id}",
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED, justify="left"
        ).pack(anchor="w", padx=16, pady=(2, 12))

        if automatic:
            ctk.CTkLabel(
                content, text="Confirming stops the conveyor and keeps scans already saved. "
                              "Use STOP to halt immediately.",
                wraplength=510, justify="left", anchor="w", text_color=FUTheme.TEXT_SECONDARY,
            ).pack(fill="x", padx=16, pady=(0, 12))

        # Metrics Summary Grid
        grid = ctk.CTkFrame(content, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 12))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        pct = (self.fertile_count / max(1, self.fertile_count + self.infertile_count)) * 100.0 if self.total_count > 0 else 0.0
        penoy_salvage_val = self.infertile_count * 14.00

        # Tile 1: Total Processed
        t1 = ctk.CTkFrame(grid, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        t1.grid(row=0, column=0, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t1, text="TOTAL SCANNED", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_MUTED).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t1, text=f"{self.total_count} / {self.target_egg_count} Eggs", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 2: Fertile Embryos
        t2 = ctk.CTkFrame(grid, fg_color=FUTheme.FERTILE_GREEN_CARD, corner_radius=10, border_width=1, border_color=FUTheme.FERTILE_GREEN_BORDER)
        t2.grid(row=0, column=1, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t2, text="FERTILE (ACCEPT)", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t2, text=f"{self.fertile_count} ({pct:.1f}%)", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 3: Penoy Salvage
        t3 = ctk.CTkFrame(grid, fg_color=FUTheme.INFERTILE_AMBER_CARD, corner_radius=10, border_width=1, border_color=FUTheme.INFERTILE_AMBER_BORDER)
        t3.grid(row=1, column=0, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t3, text="PENOY SALVAGE YIELD", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.INFERTILE_AMBER_TEXT).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t3, text=f"{self.infertile_count} eggs -> ₱{penoy_salvage_val:,.2f}", font=(FUTheme.FONT_FAMILY, 14, "bold"), text_color=FUTheme.INFERTILE_AMBER_TEXT).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 4: Manual review fallback
        t4 = ctk.CTkFrame(grid, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        t4.grid(row=1, column=1, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t4, text="MANUAL REVIEW", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_MUTED).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t4, text=f"{self.review_count} Eggs", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=10, pady=(0, 6))

        # Direct CSV Export Section Box
        export_box = ctk.CTkFrame(content, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        export_box.pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkLabel(
            export_box, text="Export session records",
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_PRIMARY
        ).pack(anchor="w", padx=14, pady=(10, 4))

        status_msg = ctk.CTkLabel(
            export_box, text="Save session log containing classification results, timestamps, and confidence scores.",
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED, justify="left"
        )
        status_msg.pack(anchor="w", padx=14, pady=(0, 8))

        def export_csv():
            session_id = self.current_session_id or getattr(self, "_last_session_id", None)
            if not session_id:
                status_msg.configure(text="No recorded session to export.")
                return
            self._export_report(lambda: self.db.export_session_csv(session_id), status_msg)

        ctk.CTkButton(
            export_box, text="Export records as CSV", fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=export_csv, height=40, corner_radius=10, border_width=0
        ).pack(fill="x", padx=14, pady=(0, 10))

        prior_scanned = int(getattr(self, "_batch_prior_scanned", 0) or 0)
        batch_original = int(getattr(self, "_batch_original_count", 0) or getattr(self, "target_egg_count", 0) or 0)
        projected_total = max(prior_scanned + self.total_count, self.total_count)
        default_complete = bool(batch_original > 0 and projected_total >= batch_original)

        confirm_box = ctk.CTkFrame(content, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        confirm_box.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkLabel(
            confirm_box, text="Day 10 Batch Candling Confirmation",
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_PRIMARY,
        ).pack(anchor="w", padx=14, pady=(10, 4))
        ctk.CTkLabel(
            confirm_box,
            text=(
                f"Batch total: {projected_total:,} / {batch_original:,} eggs scanned (this run: {self.total_count:,}).\n"
                "Check below only if Day 10 candling is finished for the batch; leave unchecked for partial runs."
            ),
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED,
            justify="left", wraplength=520,
        ).pack(anchor="w", padx=14, pady=(0, 8))
        confirm_batch_var = ctk.BooleanVar(master=dialog, value=default_complete)
        ctk.CTkCheckBox(
            confirm_box,
            text="Mark Day 10 candling complete for this batch",
            variable=confirm_batch_var,
            text_color=FUTheme.TEXT_PRIMARY,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
        ).pack(anchor="w", padx=14, pady=(0, 12))
        dialog._confirm_batch_var = confirm_batch_var

        # Bottom Actions Row
        btn_row = actions
        add_dialog_stop(btn_row, self)

        def confirm_end():
            mark_candled = bool(confirm_batch_var.get())
            dialog.destroy()
            if self._closing or self.current_session_id != session_id:
                return
            if automatic and cycle.status["state"] == "COMPLETE":
                self._finalize_automatic_batch(cycle)
            else:
                self.stop_or_cancel_session(mark_batch_candled=mark_candled)

        def resume():
            # Returning closes the dialog; it never sends a motion or resume command.
            self._animate_modal_close(dialog)

        dialog.protocol("WM_DELETE_WINDOW", resume)
        ctk.CTkButton(
            btn_row, text="Cancel run" if automatic else "Confirm and end session", fg_color=FUTheme.REJECT_RED_BG,
            hover_color=FUTheme.REJECT_RED_CARD, border_width=0,
            text_color=FUTheme.REJECT_RED_TEXT, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=confirm_end, height=44, corner_radius=8
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            btn_row, text="Keep run" if automatic else "Return to session", fg_color=FUTheme.PANEL_LIGHT_ALT,
            hover_color=FUTheme.PANEL_ACCENT, border_width=0,
            text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=resume, height=44, corner_radius=8, width=140
        , text_color_disabled=FUTheme.TEXT_MUTED).pack(side="right")

    def stop_or_cancel_session(self, *, discard=False, mark_batch_candled=None):
        """Keep failed finalization retryable; cancel predictions independently of storage."""
        if self._stopping:
            return
        station = getattr(self, "station", None)
        light_cancel = getattr(self, "_light_request_cancel", None)
        if light_cancel is not None:
            light_cancel.set()
        request = getattr(self, "_setup_request", None)
        panel = getattr(self, "_camera_panel", None)
        if panel is not None:
            panel.cancel_alignment()
        if request:
            request["cancel"].set()
        if station and (station.active or getattr(self, "_setup_busy", False) or getattr(self, "_camera_panel", None) is not None
                        or getattr(station, "light_link", None) is not None):
            station.halt()
        completed = getattr(self, "_automatic_complete_cycle", None)
        if not discard and completed is not None and self.current_session_id == completed.session_id:
            self._finalize_automatic_batch(completed)
            return
        self._operation_generation += 1
        self._pending_prediction = self._inference_request_id = None
        self._scan_busy = False
        self._stopping = True
        self._stop_cycle_event.set()
        if self.chamber:
            self.chamber.stop()
        self.is_auto_cycle_running = False
        self.is_session_active = False

        # Keep the station preview available while stopping physical operations.
        try:
            request_stop = getattr(self.camera, "request_stop", None) if station is None else None
            if callable(request_stop):
                request_stop()
            elif station is None:
                self.camera.stop()
        except Exception:
            pass

        self._diagnostic_view = None

        # 3. Immediately clear all detections and blank out the camera preview
        self._latest_detections = []
        self._last_scan_result_time = 0.0
        self._current_photo = None
        try:
            self.video_label.configure(image="")
        except Exception:
            pass

        # 4. Display the Standby HUD cleanly over the dark viewport
        self._render_standby_hud()
        self.standby_frame.place(relx=0.5, rely=0.5, anchor="center")

        session_id = self._pending_finalization_id or self.current_session_id
        self._pending_finalization_id = session_id
        self._set_operation_state(OperatorState.STOPPING, "STOPPING - FINALIZING LOCAL RECORDS")

        def finish():
            nonlocal session_id
            if station is None and callable(getattr(self.camera, "request_stop", None)):
                self.camera.stop()
            if (station and not session_id and request and "previous_cycle" in request
                    and station.cycle is not None and station.cycle is not request["previous_cycle"]):
                # Start can create a session before its UI activation callback is delivered.
                station.halt()
                session_id = station.cycle.session_id
            if station and station.cycle and station.cycle.active:
                station.cycle._thread.join(timeout=5)
                if station.cycle.active:
                    raise RuntimeError("Sorting worker is still stopping; retry finalization")
            # Cancellation before the first queued write can legitimately leave
            # no local session. A database read error still enters recovery.
            if session_id:
                if discard:
                    remaining = self.db.discard_open_session(session_id)
                    if remaining:
                        print(f"[STORAGE WARNING] Discarded run {session_id}; {remaining} local photo files remain.")
                elif self.db.get_session_stats(session_id):
                    stats = self.db.complete_session(session_id, mark_batch_candled=mark_batch_candled)
                    if stats and stats.get("batch_id"):
                        stats["_next_set_number"] = int(self.db.next_batch_set_number(stats["batch_id"]))
                    return stats
            return {}

        def finished(stats):
            self._stopping = False
            if session_id and stats:
                self._last_session_id = session_id
                # Recover counts even if Stop invalidated the UI callback of a
                # scan that had already committed to SQLite.
                self.total_count = stats["total_scanned"]
                self.fertile_count = stats["fertile_count"]
                self.infertile_count = stats["infertile_count"]
                self.review_count = stats["manual_review_count"]
                self._update_counters_ui()
                if stats.get("batch_id") == self.current_batch_id:
                    self._batch_prior_scanned = int(getattr(self, "_batch_prior_scanned", 0) or 0) + int(stats.get("total_scanned", 0) or 0)
                    if isinstance(stats.get("_next_set_number"), int) and stats["_next_set_number"] >= 1:
                        self.current_set_number = stats["_next_set_number"]
                        set_suffix = f" (Set {self.current_set_number})" if self.current_set_number >= 2 else ""
                        if hasattr(self, "batch_btn") and hasattr(self, "_batch_caption_font"):
                            self.batch_btn.configure(text=fit_caption(
                                "Batch: " + str(self.current_batch_code) + set_suffix,
                                self._batch_caption_font.measure, 184,
                            ))
                    if mark_batch_candled:
                        if isinstance(getattr(self, "_current_batch_meta", None), dict):
                            self._current_batch_meta["current_stage"] = "DAY_10"
                        self._batch_override_confirmed = False
                        self._batch_override_required = True
            self.current_session_id = self._pending_finalization_id = None
            self._finalization_failed = False
            self._session_start_time = None
            if self.camera.is_running:
                self.standby_frame.place_forget()
            if hasattr(self, "setup_inspected"):
                self.setup_inspected.set(False)
            self._set_operation_state(OperatorState.COMPLETE if self._diagnostics_complete else OperatorState.READY,
                                      "DIAGNOSTIC TARGET REACHED" if self._diagnostics_complete else "STOPPED - LOCAL RECORDS FINALIZED")
            automatic = station is not None and station.cycle is not None and station.cycle.session_id == session_id
            self._log("[STOPPED] " + ("Run progress discarded." if discard else
                      "Local session finalized." if stats else "No pending local session.")
                      + (" Gate passage is timed; inspect the output trays." if automatic else " Physical sorting was not performed."))
            if stats and not self._closing and self.grab_current() is None:
                self.after(0, self.open_batch_completion_modal)

        def failed(error):
            self._stopping = False
            self._finalization_failed = True
            self._finalization_error = error
            self._pending_finalization_id = session_id
            # Preserve identity so Retry cannot abandon an unfinished session.
            self._set_operation_state(OperatorState.RECOVERY, "FINALIZATION FAILED - RETRY END SESSION")
            self._log("[STORAGE ERROR] Session finalization failed: " + error)
        try:
            self._jobs.submit(finish, finished, failed)
        except (queue.Full, RuntimeError) as exc:
            failed(str(exc))

    def _stop_auto_cycle(self):
        """Helper to cleanly stop automated cycle loop."""
        self.stop_or_cancel_session()

    def _resolve_station_review(self, classification):
        if self.station and self.station.cycle:
            try:
                self.station.cycle.resolve_review(classification)
                for button in self.review_buttons:
                    button.configure(state="disabled")
            except ValueError as exc:
                self._log("[REVIEW] " + str(exc))

    def _poll_station(self):
        station = getattr(self, "station", None)
        if station is None:
            return
        OvaLensOperatorApp.refresh_readiness(self)
        OvaLensOperatorApp._refresh_light_control(self)
        OvaLensOperatorApp._refresh_pause_control(self)
        now = time.monotonic()
        self._ui_tick_ms = (now - getattr(self, "_last_station_poll", now)) * 1000
        self._last_station_poll = now
        recovery = getattr(station, "recovery", None)
        if now - getattr(self, "_last_station_details_at", 0) >= 0.5:
            self._last_station_details_at = now
            boards = station.boards
            parts = []
            if boards:
                for link in getattr(boards, "links", (boards.conveyor, boards.servo)):
                    state = link.snapshot()
                    status = state.error or state.telemetry.get("FAULT", "identifying")
                    parts.append(f"{link.role}: {status if state.connected else 'disconnected'}")
                if hasattr(boards, "egg"):
                    parts.append("IR: " + boards.egg.snapshot().telemetry.get("SENSOR", "unknown"))
                    parts.append("Lamp: " + boards.light.snapshot().telemetry.get("LIGHT", "unknown"))
                else:
                    parts.append("IR: " + boards.conveyor.snapshot().telemetry.get("IR_ACTIVE", "unknown"))
            else:
                parts.append("Boards disconnected")
                lamp = getattr(station, "light_link", None)
                if lamp is not None:
                    state = lamp.snapshot()
                    value = state.telemetry.get("LIGHT") if state.connected and not state.error else None
                    parts.append("Candling light: " + ("ON" if value == "1" else "OFF" if value == "0" else "unknown"))
            if recovery and recovery.get("state") not in {"COMPLETE", "CLEARED"}:
                parts.append("Recovery: inspect interrupted eggs before validating")
            parts.append("Camera: " + (self.camera.last_error or ("ready" if self.camera.is_running else "idle")))
            self._station_details = " | ".join(parts)
        label = ("Inspect interrupted eggs" if recovery and recovery.get("state") not in {"COMPLETE", "CLEARED"}
                 else "Camera unavailable" if self.camera.last_error else
                 "Camera connected" if self.camera.is_running else "Camera idle")
        if label != getattr(self, "_last_station_label", None):
            self.station_status.configure(text=label)
            self._last_station_label = label
        cycle = station.cycle
        if cycle is None:
            return
        status = cycle.status
        result = cycle.latest_result
        if result and result["scan_id"] != getattr(self, "_last_station_scan", None):
            self._last_station_scan = result["scan_id"]
            self._update_result_banner(result["final_class"], result["confidence"], result["routing_action"], result.get("inference_ms", 0))
            self.result_subtitle.configure(text=f"Egg {result['holder']} saved locally; gate passage is estimated. Inspect the output trays.")
        pending_pause = bool(getattr(cycle, "pause_requested", False))
        key = (cycle.session_id, status["state"], status.get("holder"), status.get("reason"), pending_pause)
        if key != getattr(self, "_last_cycle_status", None):
            self._last_cycle_status = key
            message = f"{status['state']} | Holder {status.get('holder', 0)} | {status.get('reason', '')}"
            title, detail, tone = cycle_cue(status)
            if pending_pause and status["state"] not in {"PAUSED", "PAUSING", "RESUMING", "MANUAL_REVIEW", "COMPLETE", "RECOVERY_REQUIRED"}:
                title, detail, tone = cycle_cue({"state": "PAUSING"})
            color = FUTheme.INFERTILE_AMBER_TEXT if tone in {"review", "error"} else FUTheme.TEXT_PRIMARY
            self._update_cycle_hud("", color, title, detail=detail)
            if status["state"] == "MANUAL_REVIEW":
                self.review_row.pack(fill="x", padx=12, pady=(0, 8))
            else:
                self.review_row.pack_forget()
            for button in self.review_buttons:
                button.configure(state="normal" if status["state"] == "MANUAL_REVIEW" else "disabled")
            self._log("[CYCLE] " + message)
        if status["state"] != "COMPLETE" and self.current_session_id == cycle.session_id and not getattr(self, "_station_stats_pending", False) and now - getattr(self, "_station_stats_at", 0) >= .5:
            self._station_stats_at = now
            self._station_stats_pending = True
            session_id = cycle.session_id
            def updated(stats):
                self._station_stats_pending = False
                if self.current_session_id != session_id or not stats:
                    return
                self.total_count = self.scan_sequence = stats["total_scanned"]
                self.fertile_count, self.infertile_count, self.review_count = stats["fertile_count"], stats["infertile_count"], stats["manual_review_count"]
                self._update_counters_ui()
            def failed(message):
                self._station_stats_pending = False
                self._log("[STORAGE] " + message)
            try:
                self._jobs.submit(lambda: self.db.get_session_stats(session_id), updated, failed)
            except (queue.Full, RuntimeError) as exc:
                failed(str(exc))
        if status["state"] in {"COMPLETE", "RECOVERY_REQUIRED"} and not getattr(self, "_station_terminal_seen", False):
            self._station_terminal_seen = True
            self.is_auto_cycle_running = False
            if status["state"] == "COMPLETE":
                self._finalize_automatic_batch(cycle)
            else:
                self._log("[RECOVERY] Stop/finalize this session, inspect holders, then reconnect and validate setup.")
            self._set_session_active_state(True)

    def toggle_auto_session(self):
        """Final Start consumes a fresh preparation; it never discovers or calibrates."""
        if getattr(self, "_setup_busy", False) or getattr(self, "_light_busy", False) or self._stopping or self._closing or getattr(self, "_camera_panel", None) is not None:
            return
        if self.is_auto_cycle_running:
            self.open_end_session_modal()
            return
        if self.is_session_active:
            self.stop_or_cancel_session()
            return
        if getattr(self, "_batch_complete", False):
            self._prepare_after_selection = True
            self.open_batch_setup_dialog()
            return
        if (not self.station or self.grab_current() is not None
                or self._scan_busy or self.current_session_id or self._finalization_failed or self.inference_worker.busy):
            self._log("[BLOCKED] Finish the current operation before starting sorting.")
            return
        if not getattr(self, "_batch_record_ready", False) or (hasattr(self, "operator_id") and not self.operator_id):
            self.setup_notice.configure(text="Choose a registered operator and batch first.")
            self._prepare_after_selection = True
            self.open_batch_setup_dialog()
            return
        try:
            batch, operator, target = validate_batch_config(self.current_batch_id, self.operator_name,
                                                           self.target_egg_count, self.current_stage)
        except ValueError as exc:
            self.setup_notice.configure(text=str(exc))
            return
        if self.station.settings.rig_profile == "dual_v2":
            if not self.station.calibrated or not self.setup_inspected.get():
                self.setup_notice.configure(text="Prepare the saved two-board profile in Settings first.")
                return
            if hasattr(self, "_require_batch_override_if_needed") and self._require_batch_override_if_needed(
                self, lambda: self._submit_station_request(start=True, args=(batch, target, operator))
            ):
                return
            self._submit_station_request(start=True, args=(batch, target, operator))
            return
        if not self.station.readiness.ready:
            self._station_prepared = False
            self.setup_notice.configure(text=self.station.readiness.reason)
            self._set_session_active_state(False)
            if hasattr(self, "open_preparation_confirmation"):
                self.open_preparation_confirmation()
            return
        if hasattr(self, "_require_batch_override_if_needed") and self._require_batch_override_if_needed(
            self, lambda: self._submit_station_request(start=True, args=(batch, target, operator))
        ):
            return
        self._submit_station_request(start=True, args=(batch, target, operator))

    def _activate_cycle(self, cycle):
        self.current_session_id = cycle.session_id
        self.is_session_active = self.is_auto_cycle_running = True
        self._station_terminal_seen = False
        self._automatic_complete_cycle = None
        self._diagnostic_view = None
        self._batch_complete = False
        self.total_count = self.fertile_count = self.infertile_count = self.review_count = self.scan_sequence = 0
        self._session_start_time = time.time()
        self._diagnostics_complete = False
        self.standby_frame.place_forget()
        self._log("[STARTED] Feed one egg when the instruction says Feed next egg.")
        self._set_session_active_state(True)

    def _finalize_automatic_batch(self, cycle):
        if self._stopping or self.current_session_id != cycle.session_id:
            return
        self._automatic_complete_cycle = cycle
        self._pending_finalization_id = cycle.session_id
        self._stopping = True
        self.is_auto_cycle_running = False
        generation = self._operation_generation
        self._update_cycle_hud("", FUTheme.TEXT_PRIMARY, "Finishing batch", detail="Saving totals locally.")
        self._set_session_active_state(True)
        def work():
            if cycle.active:
                cycle._thread.join(timeout=5)
                if cycle.active:
                    raise RuntimeError("Sorting is still stopping. Retry finalization.")
            if cycle.status["state"] != "COMPLETE":
                raise RuntimeError("Sorting did not finish. Inspect the conveyor.")
            stats = self.db.get_session_stats(cycle.session_id)
            if not stats or not stats.get("ended_at"):
                raise RuntimeError("Final totals are unavailable. Retry finalization.")
            batch_meta = self.db.get_local_batch(cycle.batch_id) if cycle.batch_id else None
            return stats, batch_meta
        def success(result):
            stats, batch_meta = result
            if generation != self._operation_generation or self._closing:
                return
            self._stopping = self.is_session_active = False
            self._last_session_id = cycle.session_id
            self.current_session_id = self._pending_finalization_id = None
            self._finalization_failed = False
            self._batch_complete = True
            self._session_start_time = None
            self.setup_inspected.set(False)
            if isinstance(batch_meta, dict) and stats.get("batch_id") == self.current_batch_id:
                self._current_batch_meta = dict(batch_meta)
                self._batch_prior_scanned = int(batch_meta.get("total_scanned") or 0)
                if batch_meta.get("next_set_number"):
                    self.current_set_number = int(batch_meta["next_set_number"])
            self.total_count = self.scan_sequence = stats["total_scanned"]
            self.fertile_count, self.infertile_count, self.review_count = (stats["fertile_count"],
                stats["infertile_count"], stats["manual_review_count"])
            self._update_counters_ui()
            self._set_session_active_state(False)
            self._update_cycle_hud("", FUTheme.FERTILE_GREEN_TEXT, "Batch complete", detail="Review the totals, redo this batch, or set up the next batch.")
            self._show_result_status("Batch complete", f"{self.total_count} scans saved locally. Inspect the output trays.")
            self._log(f"[COMPLETE] {cycle.count} saved scans; {cycle.routed} estimated gate passages.")
            if not self._closing and self.grab_current() is None:
                self.after(0, self.open_batch_completion_modal)
        def failed(error):
            if generation != self._operation_generation or self._closing:
                return
            self._stopping = False
            self._finalization_failed = True
            self._finalization_error = error
            self._set_session_active_state(True)
            self._update_cycle_hud("", FUTheme.INFERTILE_AMBER_TEXT, "Retry finalization", detail=error)
        try:
            self._jobs.submit(work, success, failed)
        except (queue.Full, RuntimeError) as exc:
            failed(str(exc))

    def _auto_start_from_config(self):
        self._log("[READY] Batch configuration loaded. No motion starts automatically.")
        self._log("[READY] Choose an operator and batch. Then inspect and prepare the empty station. Settings configures the station; More contains diagnostics.")

    @_building_dialog
    def _show_jam_alert_modal(self):
        """Show a jam alert modal prompting operator to check the conveyor."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("⚠ Conveyor Jam Detected")
        dialog.geometry("680x440")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 680, 440)

        card = ctk.CTkFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Conveyor jam detected",
                     font=(FUTheme.FONT_FAMILY, 16, "bold"), text_color=FUTheme.REJECT_RED_TEXT).pack(pady=(18, 6))
        ctk.CTkLabel(card,
                     text=f"No egg was detected in the candling chamber within 30 seconds.\nConveyor motor has been halted automatically.\n\nPlease check for physical obstructions, then restart the session.\n\nScans completed: {self.total_count} / {self.target_egg_count}",
                     font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED, justify="center").pack(pady=(0, 18))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 12))

        def resume():
            def _resume_after_jam():
                cycle = getattr(getattr(self, "station", None), "cycle", None)
                if cycle is not None and getattr(cycle, "active", False):
                    if cycle.status.get("state") == "PAUSED":
                        cycle.resume()
                        self._refresh_pause_control()
                    return
                if self.is_auto_cycle_running:
                    return
                # Clear halted legacy session flags before launching sorting again.
                self.is_session_active = False
                self.toggle_auto_session()
            self._animate_modal_close(dialog, on_close=_resume_after_jam)

        dialog.protocol("WM_DELETE_WINDOW", lambda: self._animate_modal_close(dialog))

        ctk.CTkButton(btn_row, text="Resume sorting", fg_color=FUTheme.PRIMARY_MAROON,
                      hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
                      font=(FUTheme.FONT_FAMILY, 13, "bold"), command=resume, height=44, corner_radius=8, border_width=0
                      ).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(btn_row, text="End Session", fg_color=FUTheme.PANEL_LIGHT_ALT,
                      hover_color=FUTheme.REJECT_RED_BG, border_width=0,
                      text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 13, "bold"),
                      command=lambda: self._animate_modal_close(dialog, on_close=self.stop_or_cancel_session),
                      height=44, corner_radius=8, width=124, text_color_disabled=FUTheme.TEXT_MUTED).pack(side="right")

    def _update_cycle_hud(self, dot_icon: str, dot_color: str, status_text: str, bg_color: str = None, detail=""):
        dot_color = {FUTheme.PRIMARY_MAROON: FUTheme.BRAND_TEXT,
                     FUTheme.FERTILE_GREEN: FUTheme.FERTILE_GREEN_TEXT,
                     FUTheme.INFERTILE_AMBER: FUTheme.INFERTILE_AMBER_TEXT,
                     FUTheme.REJECT_RED: FUTheme.REJECT_RED_TEXT}.get(dot_color, dot_color)
        hud_bg = bg_color or FUTheme.PANEL_LIGHT_ALT
        signature = (dot_icon, dot_color, status_text, hud_bg, detail)
        if signature == getattr(self, "_hud_signature", None):
            return
        self._hud_signature = signature
        self.cycle_hud.configure(fg_color=FUTheme.PANEL_LIGHT)
        self.cycle_status_dot.configure(text=dot_icon, text_color=dot_color)
        self.cycle_status_label.configure(text=status_text, text_color=dot_color if dot_color != FUTheme.TEXT_MUTED else FUTheme.TEXT_PRIMARY)
        if hasattr(self, "cycle_detail_label"):
            self.cycle_detail_label.configure(text=detail)

    def _process_scan_result(self, result):
        """Persist a manual diagnostic scan on a worker; never actuate from a UI callback."""
        if self._closing or self._stopping:
            return
        final_cls = result.get("final_class")
        conf = result.get("confidence", 0.0)
        if (final_cls not in {"FERTILE", "INFERTILE"} or not isinstance(conf, (int, float))
                or not math.isfinite(conf) or not 0 <= conf <= 1 or not result.get("detections")):
            self._scan_failed("No trustworthy egg classification: "
                              + (result.get("error") or result.get("error_code", "EGG_NOT_CONFIRMED")), OperatorState.REVIEW)
            return
        action = "MANUAL_REVIEW" if conf < 0.75 else ("ACCEPT" if final_cls == "FERTILE" else "REJECT")
        latency = result.get("inference_ms", 0)
        if not isinstance(latency, int) or latency < 0:
            self._scan_failed("Invalid inference latency; scan was not saved.")
            return

        # The viewport uses the paired diagnostic snapshot, never a live frame.
        self._latest_detections = result.get("detections", [])
        self._last_scan_result_time = time.monotonic()

        if self.camera.is_mock_mode or not str(result.get("engine", "")).startswith("ONNX"):
            self._scan_busy = False
            self._update_result_banner(final_cls, conf, "PREVIEW_ONLY", latency)
            self._set_operation_state(OperatorState.READY, "PREVIEW ONLY - NO SCAN RECORDED")
            self._log("[PREVIEW] Unverified results are not saved or routed.")
            return
        generation = self._operation_generation
        new_session = self.current_session_id is None
        if new_session:
            self.scan_sequence = self.total_count = self.fertile_count = self.infertile_count = self.review_count = 0
        session_id = self.current_session_id or str(uuid.uuid4())
        self.current_session_id = session_id
        batch_id = self.current_batch_id
        seq_arg = None if getattr(self.db, "AUTO_SESSION_SEQ", False) else (self.scan_sequence + 1)
        device_id, stage, operator = self.device_id, self.current_stage, self.operator_name
        operator_id = getattr(self, "operator_id", None)
        scan_id = str(uuid.uuid4())
        view = getattr(self, "_diagnostic_view", None)
        # Keep the inference-owned snapshot alive through the queued disk write.
        # Legacy metadata-only callers have no paired snapshot to save.
        image = view.frame.image if view is not None else None
        self._set_operation_state(OperatorState.SAVING, "SAVING SCAN - WAITING FOR LOCAL COMMIT")

        def work():
            if generation != self._operation_generation:
                return None
            if not self.db.get_session_stats(session_id):
                if hasattr(self, "operator_id") and (not operator_id or not self.db.get_operator(operator_id)):
                    raise ValueError("Choose an active registered operator before recording scans.")
                self.db.create_session(session_id, batch_id, device_id, stage, operator,
                                       operator_id=operator_id, defer_sync=True)
            if generation != self._operation_generation:
                return None
            image_path = self.db.save_scan_image(scan_id, image) if image is not None else None
            return self.db.record_scan(scan_id, session_id, batch_id, seq_arg,
                                       final_cls, conf, latency, action, result["detections"], image_path=image_path)

        def saved(record):
            if generation != self._operation_generation or record is None:
                return
            self._scan_busy = False
            assigned_seq = int(record.get("sequence_number") or (self.scan_sequence + 1))
            if record.get("set_number"):
                self.current_set_number = int(record["set_number"])
                set_suffix = f" (Set {self.current_set_number})" if self.current_set_number >= 2 else ""
                self.batch_btn.configure(text=fit_caption("Batch: " + self.current_batch_code + set_suffix, self._batch_caption_font.measure, 184))
            self.scan_sequence = assigned_seq
            self.is_session_active = True
            self._session_start_time = self._session_start_time or time.time()
            self.total_count += 1
            if action == "MANUAL_REVIEW":
                self.review_count += 1
            elif final_cls == "FERTILE":
                self.fertile_count += 1
            else:
                self.infertile_count += 1
            self._latest_detections = result["detections"]
            self._last_scan_result_time = time.monotonic()
            self._set_session_active_state(True)
            self._update_counters_ui()
            self._update_result_banner(final_cls, conf, action, latency)
            self._log(f"#{assigned_seq:03d} | {final_cls} | {conf:.1%} | {action} | saved locally; not physically routed")
            self._set_operation_state(OperatorState.REVIEW if action == "MANUAL_REVIEW" else OperatorState.READY,
                                      "SCAN SAVED - MANUAL REVIEW REQUIRED" if action == "MANUAL_REVIEW" else "SCAN SAVED - READY FOR NEXT DIAGNOSTIC")
            if self.total_count >= self.target_egg_count:
                self._diagnostics_complete = True
                self.stop_or_cancel_session()

        def failed(message):
            if generation != self._operation_generation:
                return
            # A session may have been created before record_scan failed. Reuse it
            # rather than creating the same session again on the next attempt.
            self._scan_failed("Scan was not recorded. Retry after resolving storage error: " + message)
        try:
            self._jobs.submit(work, saved, failed)
        except (queue.Full, RuntimeError) as exc:
            failed(str(exc))

    def trigger_candling_scan(self):
        """One click waits for a fresh camera frame, then starts bounded inference."""
        if getattr(self, "_camera_panel", None) is not None:
            self._log("[CAMERA] Finish camera tuning before scanning.")
            return
        if self._closing or self._scan_busy or self._stopping or self.is_auto_cycle_running or getattr(self, "_setup_busy", False) or getattr(self, "_light_busy", False):
            return
        station = getattr(self, "station", None)
        if station and station.cycle and self.current_session_id == station.cycle.session_id:
            self._log("[BLOCKED] End the automatic session before starting manual diagnostics.")
            return
        if self._pending_finalization_id or self._finalization_failed:
            self._log("[BLOCKED] Retry session finalization before another scan.")
            return
        if self._diagnostics_complete:
            self._log("[COMPLETE] Diagnostic target reached. Configure a new batch to continue.")
            return
        if self.inference_worker.busy:
            self._log("[WAIT] Previous inference is still running; no additional scan queued.")
            return
        if self.grab_current() is not None:
            self._log("[BLOCKED] Close the dialog before scanning.")
            return
        if (not getattr(self, "_batch_record_ready", True) or (hasattr(self, "operator_id") and not self.operator_id)):
            self._log("[BATCH] Choose or create a batch with its incubation details before saving scans.")
            self.open_batch_setup_dialog()
            return
        if not OvaLensOperatorApp._diagnostic_stationary(self):
            self._log("[BLOCKED] Stop the conveyor before a diagnostic scan.")
            return
        if hasattr(self, "_require_batch_override_if_needed") and self._require_batch_override_if_needed(
            self, self.trigger_candling_scan
        ):
            return
        self._scan_busy = True
        self._diagnostic_view = None
        self._latest_detections = []
        self._show_result_status("Waiting for a fresh frame", "No result recorded yet", "Pending")
        self._set_operation_state(OperatorState.CAMERA_STARTING, "STARTING CAMERA - WAITING FOR FRESH FRAME")
        try:
            if not self.camera.is_running:
                self.camera.start()
            self.standby_frame.place_forget()
        except Exception as exc:
            self._scan_failed("Camera could not start: " + str(exc))
            return
        generation = self._operation_generation
        self._await_scan_frame(generation, time.monotonic() + 3.0)

    def _await_scan_frame(self, generation, deadline):
        if generation != self._operation_generation or self._closing or self._stopping:
            return
        if time.monotonic() >= deadline:
            self._scan_failed("Camera timed out. Check the camera, then retry Scan.")
            return
        if self.camera.last_error:
            self._scan_failed("Camera unavailable: " + self.camera.last_error)
            return
        frame = self.camera.snapshot()
        if frame is None:
            self.after(50, lambda: self._await_scan_frame(generation, deadline))
            return
        if not OvaLensOperatorApp._diagnostic_stationary(self):
            self._scan_failed("Stop the conveyor before a diagnostic scan.")
            return
        request_id = str(uuid.uuid4())
        self._pending_prediction = {"id": request_id, "generation": generation,
                                    "deadline": time.monotonic() + 2.0, "frame": frame}
        self._inference_request_id = request_id
        self._set_operation_state(OperatorState.CLASSIFYING, "CLASSIFYING - NO RECORD SAVED YET")
        self.result_title.configure(text="Classifying camera snapshot")
        try:
            self.inference_worker.submit(frame.image, request_id)
        except (queue.Full, RuntimeError) as exc:
            self._pending_prediction = self._inference_request_id = None
            self._scan_failed("Inference unavailable: " + str(exc))
            return
        self.after(2000, lambda: self._prediction_timeout(request_id, generation))

    def _prediction_timeout(self, request_id, generation):
        if (self._closing or generation != self._operation_generation
                or self._inference_request_id != request_id):
            return
        self._pending_prediction = self._inference_request_id = None
        self._scan_failed("Inference timed out. Wait for the model to finish before retrying.",
                          OperatorState.REVIEW)

    def trigger_manual_eject(self):
        self._preparation_intent = None
        light_cancel = getattr(self, "_light_request_cancel", None)
        if light_cancel is not None:
            light_cancel.set()
        panel = getattr(self, "_camera_panel", None)
        if panel is not None:
            panel.cancel_alignment()
        station = getattr(self, "station", None)
        if station:
            station.halt()
        if (getattr(self, "_setup_busy", False) or self.current_session_id or self._scan_busy):
            self.stop_or_cancel_session()
        if hasattr(self, "setup_inspected"):
            self.setup_inspected.set(False)
        self._log("[STOP] Inspect the empty conveyor before starting again.")

    def _update_result_banner(self, final_cls: str, conf: float, action: str, lat_ms: int):
        title, color, accent = (("Fertile", FUTheme.FERTILE_GREEN_TEXT, FUTheme.FERTILE_GREEN)
                                if final_cls == "FERTILE" else
                                ("Infertile", FUTheme.INFERTILE_AMBER_TEXT, FUTheme.INFERTILE_AMBER_BORDER))
        detail = "Saved locally · physical route not confirmed"
        if action in {"MANUAL_REVIEW", "PREVIEW_ONLY"}:
            title = "Preview only" if action == "PREVIEW_ONLY" else "Needs review"
            color, accent = FUTheme.INFERTILE_AMBER_TEXT, FUTheme.INFERTILE_AMBER_BORDER
            detail = "Inspect the egg manually. No physical route was requested."

        self.result_badge.configure(text={"ACCEPT": "Accept", "REJECT": "Reject"}.get(action, ""))
        self.result_title.configure(text=title, text_color=color)
        self.result_subtitle.configure(text=detail)
        self.latency_label.configure(text=f"Inference {lat_ms} ms")
        self.confidence_value.configure(text=f"{conf:.1%}")
        self.confidence_bar.configure(progress_color=accent)
        self.confidence_bar.set(conf)
        if not self.confidence_row.winfo_manager():
            self.confidence_row.pack(fill="x", padx=8, pady=(4, 0), before=self.result_subtitle)
            self.confidence_bar.pack(fill="x", padx=8, before=self.result_subtitle)

    def _show_result_status(self, title: str, detail: str, badge: str = ""):
        self.result_badge.configure(text=badge)
        self.result_title.configure(text=title, text_color=FUTheme.TEXT_PRIMARY)
        self.result_subtitle.configure(text=detail)
        self.confidence_row.pack_forget()
        self.confidence_bar.pack_forget()

    def _update_counters_ui(self):
        pct = (self.fertile_count / max(1, self.fertile_count + self.infertile_count)) * 100.0
        batch_pct = min(100.0, (self.total_count / max(1, self.target_egg_count)) * 100.0)

        # Update Progress Bar & Percentage
        self.progress_bar.set(batch_pct / 100.0)
        self.progress_pct_label.configure(text=f"{batch_pct:.1f}% of target")

        # Compute Real-time Sorting Speed & Remaining ETA
        if self._session_start_time and self.total_count > 0:
            elapsed_sec = max(1.0, time.time() - self._session_start_time)
            rate_per_min = round((self.total_count / elapsed_sec) * 60.0, 1)
            remaining_eggs = max(0, self.target_egg_count - self.total_count)
            if rate_per_min > 0:
                eta_sec = int((remaining_eggs / rate_per_min) * 60.0)
                eta_str = f"{eta_sec // 60:02d}:{eta_sec % 60:02d}"
            else:
                eta_str = "--:--"
            self.speed_eta_label.configure(text=f"{rate_per_min:.0f}/min · ETA {eta_str}")
        else:
            self.speed_eta_label.configure(text="")

        # Update the run totals.
        total_text = f"{self.total_count} / {self.target_egg_count}"
        fertile_text = f"{self.fertile_count} ({pct:.1f}%)"
        for widget, text in ((self.box_total, total_text), (self.box_fertile, fertile_text)):
            widget.configure(text=text, font=(FUTheme.FONT_FAMILY,
                             18 if len(text) > 12 else 20, "bold"))
        self.box_infertile.configure(text=str(self.infertile_count))
        self.box_review.configure(text=str(self.review_count))

    def _diagnostic_stationary(self):
        station = getattr(self, "station", None)
        if station is None or getattr(station, "boards", None) is None:
            return True  # Camera-only diagnostics are supported.
        state = station.boards.conveyor.snapshot()
        return (state.connected and state.identified and not state.error
                and state.telemetry.get("BUSY") == "0")

    def _get_display_capture(self):
        if getattr(self, "_stopping", False) or not self.camera.is_running:
            return None
        station = getattr(self, "station", None)
        cycle = getattr(station, "cycle", None)
        if cycle is not None and getattr(self, "is_auto_cycle_running", False):
            if cycle.status["state"] in {"CLASSIFYING", "SAVING", "ROUTING", "DISPLAYING", "MANUAL_REVIEW"}:
                return getattr(cycle, "capture_view", None)
            return None
        if (not getattr(self, "_scan_busy", False)
                and time.monotonic() - getattr(self, "_last_scan_result_time", 0) < 1.5
                and OvaLensOperatorApp._diagnostic_stationary(self)):
            return getattr(self, "_diagnostic_view", None)
        return None

    def _get_active_display_detections(self) -> List[Dict[str, Any]]:
        view = OvaLensOperatorApp._get_display_capture(self)
        return view.result.get("detections", []) if view else []

    def _update_video_frame(self):
        """
        Render fresh camera frames only; actual cadence depends on camera and PC.
        """
        if self._closing:
            return
        try:
            if getattr(self.camera, "is_running", False) and not getattr(self, "_stopping", False):
                snapshot = self.camera.snapshot(copy=False)
                frame = snapshot.image if snapshot else None
                view = self._get_display_capture()
                if view is not None:
                    frame = view.frame.image
                if frame is not None:
                    if hasattr(self, "standby_frame") and self.standby_frame.winfo_ismapped():
                        self.standby_frame.place_forget()
                    if getattr(self, "_operator_state", None) == OperatorState.ERROR and "camera 0" in getattr(self, "_operator_state_msg", ""):
                        self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
                    render_key = (("capture", id(view)) if view is not None else ("live", snapshot.sequence), self._cached_container_w, self._cached_container_h)
                    if render_key == getattr(self, "_last_render_key", None):
                        return
                    self._last_render_key = render_key
                    h, w = frame.shape[:2]

                    # 1. Compute optimal viewport dimensions with cached container
                    container_w = max(100, self._cached_container_w)
                    container_h = max(100, self._cached_container_h)

                    frame_aspect = w / max(1, h)
                    container_aspect = container_w / max(1, container_h)

                    if container_aspect > frame_aspect:
                        target_h = container_h
                        target_w = int(target_h * frame_aspect)
                    else:
                        target_w = container_w
                        target_h = int(target_w / frame_aspect)

                    target_w = max(160, min(target_w, container_w))
                    target_h = max(120, min(target_h, container_h))

                    # 2. Optimized Downsampling: Resize BGR frame first (reduces pixel processing by 4x-6x)
                    disp_frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

                    # 3. Draw Clean Viewfinder Corner Brackets (if enabled)
                    if self.show_crosshairs:
                        box_w = max(80, int(target_w * 0.46))
                        box_h = max(100, int(target_h * 0.72))
                        bx1 = (target_w - box_w) // 2
                        by1 = (target_h - box_h) // 2
                        bx2 = bx1 + box_w
                        by2 = by1 + box_h
                        arm = max(14, min(26, int(min(box_w, box_h) * 0.14)))
                        guide_bgr = (232, 236, 242)
                        for px, py, dx, dy in (
                            (bx1, by1, 1, 1),
                            (bx2, by1, -1, 1),
                            (bx1, by2, 1, -1),
                            (bx2, by2, -1, -1),
                        ):
                            cv2.line(disp_frame, (px, py), (px + dx * arm, py), guide_bgr, 2, cv2.LINE_AA)
                            cv2.line(disp_frame, (px, py), (px, py + dy * arm), guide_bgr, 2, cv2.LINE_AA)

                    # 4. Draw only this captured frame's predictions.
                    active_detections = view.result.get("detections", []) if view else []
                    for det in active_detections:
                        bbox = det.get("bbox", [])
                        cls_name = det.get("class", "FERTILE")
                        conf = det.get("confidence", 0.90)
                        is_scanning = det.get("is_scanning", False)

                        if (len(bbox) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in bbox)
                                and type(conf) in (int, float) and math.isfinite(conf)):
                            xc, yc, bw, bh = bbox
                            x1 = max(0, int((xc - bw / 2.0) * target_w))
                            y1 = max(0, int((yc - bh / 2.0) * target_h))
                            x2 = min(target_w - 1, int((xc + bw / 2.0) * target_w))
                            y2 = min(target_h - 1, int((yc + bh / 2.0) * target_h))

                            if is_scanning:
                                box_bgr = (0, 215, 255)       # Gold / Amber scan lock
                                label_str = "Scanning..."
                            elif cls_name == "FERTILE":
                                box_bgr = (56, 122, 53)       # Agri-Green
                                label_str = f"Fertile {conf*100:.1f}%"
                            else:
                                box_bgr = (6, 119, 217)       # Penoy Amber
                                label_str = f"Infertile {conf*100:.1f}%"

                            # High-visibility bounding box with industrial corner brackets
                            cv2.rectangle(disp_frame, (x1, y1), (x2, y2), box_bgr, 1, cv2.LINE_AA)

                            corner_len = max(6, min(16, int(min(x2 - x1, y2 - y1) * 0.2)))
                            # Top-Left corner
                            cv2.line(disp_frame, (x1, y1), (x1 + corner_len, y1), box_bgr, 2, cv2.LINE_AA)
                            cv2.line(disp_frame, (x1, y1), (x1, y1 + corner_len), box_bgr, 2, cv2.LINE_AA)
                            # Top-Right corner
                            cv2.line(disp_frame, (x2, y1), (x2 - corner_len, y1), box_bgr, 2, cv2.LINE_AA)
                            cv2.line(disp_frame, (x2, y1), (x2, y1 + corner_len), box_bgr, 2, cv2.LINE_AA)
                            # Bottom-Left corner
                            cv2.line(disp_frame, (x1, y2), (x1 + corner_len, y2), box_bgr, 2, cv2.LINE_AA)
                            cv2.line(disp_frame, (x1, y2), (x1, y2 - corner_len), box_bgr, 2, cv2.LINE_AA)
                            # Bottom-Right corner
                            cv2.line(disp_frame, (x2, y2), (x2 - corner_len, y2), box_bgr, 2, cv2.LINE_AA)
                            cv2.line(disp_frame, (x2, y2), (x2, y2 - corner_len), box_bgr, 2, cv2.LINE_AA)

                            # Pill badge header
                            (tw, th), _ = cv2.getTextSize(label_str, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
                            badge_y1 = max(0, y1 - th - 6)
                            badge_y2 = y1
                            badge_x2 = min(target_w, x1 + tw + 8)
                            cv2.rectangle(disp_frame, (x1, badge_y1), (badge_x2, badge_y2), box_bgr, -1)
                            cv2.putText(disp_frame, label_str, (x1 + 4, badge_y2 - 3),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)

                    # 5. Fast color conversion on downscaled frame & PhotoImage reuse
                    rgb_frame = cv2.cvtColor(disp_frame, cv2.COLOR_BGR2RGB)
                    pil_img = Image.fromarray(rgb_frame)
                    target_size = (target_w, target_h)
                    current_photo = getattr(self, "_current_photo", None)
                    if (current_photo is not None and hasattr(current_photo, "paste")
                            and getattr(self, "_current_photo_size", None) == target_size):
                        current_photo.paste(pil_img)
                    else:
                        photo = ImageTk.PhotoImage(image=pil_img)
                        self.video_label.configure(image=photo)
                        self._current_photo = photo
                        self._current_photo_size = target_size
                    if getattr(self, "_operator_state", None) == OperatorState.ERROR and "camera 0" in getattr(self, "_operator_state_msg", ""):
                        self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
                else:
                    self._last_render_key = None
                    if self._current_photo is not None:
                        self._current_photo = None
                        self._current_photo_size = None
                        self.video_label.configure(image="")
            else:
                # Camera turned off or session ending / on standby: clear viewport completely
                self._last_render_key = None
                if self._current_photo is not None:
                    self._current_photo = None
                    self._current_photo_size = None
                    try:
                        self.video_label.configure(image="")
                    except Exception:
                        pass

        except Exception as exc:
            self._log("[PREVIEW ERROR] " + str(exc))
        finally:
            if not self._closing:
                active_stream = getattr(self.camera, "is_running", False) and not getattr(self, "_stopping", False)
                self.after(16 if active_stream else 100, self._update_video_frame)

    def _update_status_loop(self):
        if self._closing:
            return
        self.sync_worker.device_status = "SCANNING" if self._scan_busy or self.is_auto_cycle_running else "ONLINE"
        self._set_session_active_state(self.is_session_active or self._scan_busy or self._stopping)
        fps_text = f"{self.camera.current_fps:.0f} fps"
        if fps_text != getattr(self, "_last_fps_text", None):
            self._last_fps_text = fps_text
            self.fps_label.configure(text=fps_text)
        camera_index = getattr(self.camera, "camera_index", 0)
        if camera_index != getattr(self, "_displayed_camera_index", None):
            self._displayed_camera_index = camera_index
            self.camera_label.configure(text=f"Camera {camera_index + 1:02d}")
        if hasattr(self, "camera_status_dot"):
            cam_live = bool(getattr(self.camera, "is_running", False))
            if cam_live != getattr(self, "_displayed_camera_live", None):
                self._displayed_camera_live = cam_live
                self.camera_status_dot.configure(fg_color="#22C55E" if cam_live else "#64748B")
        if not getattr(self, "_queue_count_pending", False):
            self._queue_count_pending = True
            def updated(count):
                self._queue_count_pending = False
                self._unsynced_count = count
            def failed(message):
                self._queue_count_pending = False
                self._unsynced_count = None
                self._log("[STORAGE ERROR] Queue status unavailable: " + message)
            try:
                self._jobs.submit(self.db.get_unsynced_count, updated, failed)
            except (queue.Full, RuntimeError):
                self._queue_count_pending = False
        count = getattr(self, "_unsynced_count", None)
        pending_ends = getattr(self.sync_worker, "pending_session_ends", 0)
        if count is not None and type(pending_ends) is int:
            count += pending_ends
        pending_batches = getattr(self.sync_worker, "pending_batches", 0)
        if count is not None and type(pending_batches) is int:
            count += pending_batches
        error = self.sync_worker.last_error or self.sync_worker.heartbeat_error
        if error:
            text, color = "Sync: needs attention", FUTheme.INFERTILE_AMBER_TEXT
            if error != getattr(self, "_last_sync_error", None):
                self._log("[SYNC] " + error)
        elif count is None:
            text, color = "Sync: queue unavailable", FUTheme.INFERTILE_AMBER_TEXT
        elif self.sync_worker.is_online:
            text, color = f"Sync: online · {count} pending", FUTheme.FERTILE_GREEN_TEXT
        else:
            text, color = f"Sync: offline · {count} pending", FUTheme.TEXT_MUTED
        self._last_sync_error = error
        net_sig = (text, color)
        if net_sig != getattr(self, "_last_net_badge", None):
            self._last_net_badge = net_sig
            self.net_status_badge.configure(text=text, fg_color="transparent",
                                            text_color=color)
        station = getattr(self, "station", None)
        ready = station is not None and (station.calibrated or station.active)
        iot_text = "Sorter: active" if station and station.active else "Sorter: ready" if ready else "Sorter: not prepared"
        iot_color = FUTheme.FERTILE_GREEN_TEXT if ready else FUTheme.INFERTILE_AMBER_TEXT
        iot_sig = (iot_text, iot_color)
        if iot_sig != getattr(self, "_last_iot_badge", None):
            self._last_iot_badge = iot_sig
            self.iot_status_badge.configure(text=iot_text, fg_color="transparent",
                                            text_color=iot_color)
        if self.camera.last_error and self.camera.last_error != getattr(self, "_last_camera_error", None):
            self._log("[CAMERA ERROR] " + self.camera.last_error)
        self._last_camera_error = self.camera.last_error
        self._refresh_pending_calibration_banner()
        self._refresh_pending_model_banner()
        self.after(1000, self._update_status_loop)

    def _log(self, message: str):
        """Append log line and maintain bounded history for smooth scrolling."""
        try:
            self.log_textbox.configure(state="normal")
            self.log_textbox.insert("end", f"{message}\n")
            line_count = int(self.log_textbox.index("end-1c").split(".")[0])
            if line_count > 200:
                self.log_textbox.delete("1.0", f"{line_count - 200}.0")
            self.log_textbox.see("end")
            self.log_textbox.configure(state="disabled")
        except Exception:
            pass

    @_building_dialog
    def confirm_exit_dialog(self):
        """Let the operator keep or discard an unfinished run before closing."""
        existing = getattr(self, "_exit_dialog", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return
        session_id = self.current_session_id or self._pending_finalization_id
        has_progress = bool(session_id or self.is_session_active or self.is_auto_cycle_running
                            or self._scan_busy or self._stopping or getattr(self, "_setup_busy", False))
        dialog = ctk.CTkToplevel(self)
        self._exit_dialog = dialog
        dialog.title("Exit OvaLens")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 720, 320)

        card = ctk.CTkFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(side="bottom", fill="x", padx=20, pady=20)
        add_dialog_stop(btn_row, self)
        ctk.CTkLabel(card, text="Save run progress before exiting?" if has_progress else "Exit OvaLens?",
                     anchor="w", font=(FUTheme.FONT_FAMILY, 18, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(fill="x", padx=20, pady=(20, 8))
        message = ("Both choices stop the station. Save keeps this run’s scans in history and queues them for sync. "
                   "Discard removes the current unsaved run. Use STOP to halt immediately." if has_progress
                   else "Saved scans stay in history. Pending uploads resume when the app is open again.")
        ctk.CTkLabel(card, text=message, anchor="w", justify="left", wraplength=540,
                     text_color=FUTheme.TEXT_SECONDARY).pack(fill="x", padx=20)
        notice = ctk.CTkLabel(card, text="", anchor="w", justify="left", wraplength=540,
                              text_color=FUTheme.TEXT_SECONDARY)
        notice.pack(fill="x", padx=20, pady=(12, 0))
        working = False

        def keep_working():
            if not working:
                dialog.destroy()

        def exit_station(discard=False):
            nonlocal working
            if working:
                return
            if discard and (self._stopping or
                            (session_id and session_id != (self.current_session_id or self._pending_finalization_id))):
                notice.configure(text="This run has been saved or is being saved. Choose Save and exit.",
                                 text_color=FUTheme.REJECT_RED_TEXT)
                return
            working = True
            for button in choices:
                button.configure(state="disabled")
            notice.configure(text="Discarding run progress…" if discard else "Saving and stopping…",
                             text_color=FUTheme.TEXT_SECONDARY)
            if not self._stopping:
                self.stop_or_cancel_session(discard=discard)

            def after_stop():
                nonlocal working
                if self._closing:
                    return
                if self._stopping:
                    dialog.after(50, after_stop)
                elif self._finalization_failed:
                    working = False
                    notice.configure(text=self._finalization_error, text_color=FUTheme.REJECT_RED_TEXT)
                    for button in choices:
                        button.configure(state="normal")
                else:
                    dialog.destroy()
                    self.shutdown(finalize_session=False)

            after_stop()

        dialog.protocol("WM_DELETE_WINDOW", keep_working)
        stay = ctk.CTkButton(btn_row, text="Keep working", width=120, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT,
            corner_radius=8, border_width=0, text_color=FUTheme.TEXT_PRIMARY,
            text_color_disabled=FUTheme.TEXT_MUTED, command=keep_working)
        stay.pack(side="left")
        save = ctk.CTkButton(btn_row, text="Save and exit" if has_progress else "Exit OvaLens",
            width=124, height=44, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PRIMARY_MAROON, hover_color=FUTheme.HOVER_MAROON,
            corner_radius=8, border_width=0,
            text_color=FUTheme.TEXT_WHITE, text_color_disabled=FUTheme.TEXT_MUTED, command=exit_station)
        save.pack(side="right")
        choices = [stay, save]
        if has_progress:
            discard = ctk.CTkButton(btn_row, text="Discard and exit", width=140, height=44,
                font=(FUTheme.FONT_FAMILY, 13, "bold"),
                fg_color=FUTheme.REJECT_RED_BG, hover_color=FUTheme.REJECT_RED_CARD,
                corner_radius=8, border_width=0, text_color=FUTheme.REJECT_RED_TEXT,
                text_color_disabled=FUTheme.TEXT_MUTED, command=lambda: exit_station(discard=True))
            discard.pack(side="right", padx=8)
            choices.append(discard)

    @_building_dialog
    def open_batch_setup_dialog(self):
        if getattr(self, "_camera_panel", None) is not None:
            return
        if self.current_session_id or self.is_session_active or self._scan_busy or self._stopping or self._finalization_failed or getattr(self, "_setup_busy", False):
            self._log("[BLOCKED] Finish the current session before changing batch parameters.")
            return
        from .batch_setup import BatchSetupWindow
        if getattr(self, "_batch_setup_window", None) is not None and self._batch_setup_window.winfo_exists():
            self._batch_setup_window.lift()
            return
        self._batch_setup_window = BatchSetupWindow(self)

    def _apply_batch_selection(self, batch, operator, target, *, force_override=False):
        self.current_batch_id, self.current_breed = batch["batch_id"], batch["breed"]
        self.current_batch_code = batch["batch_code"]
        self.incubator_id, self.current_stage = batch["incubator_id"], "DAY_10"
        self.operator_name, self.target_egg_count = operator, target
        self._batch_record_ready = True
        self._current_batch_meta = dict(batch)
        self._batch_override_confirmed = bool(force_override)
        self._batch_override_required = False
        self._batch_prior_scanned = int(batch.get("total_scanned") or 0)
        self.current_set_number = int(batch.get("next_set_number") or 1)
        if self.station:
            self.station.readiness.invalidate("Batch selected. Inspect the empty conveyor, then Prepare station.")
        self._station_prepared = False
        self._batch_original_count = batch["initial_egg_count"]
        self._diagnostics_complete = self._batch_complete = False
        self.setup_inspected.set(False)
        self.total_count = self.fertile_count = self.infertile_count = self.review_count = self.scan_sequence = 0
        set_suffix = f" (Set {self.current_set_number})" if self.current_set_number >= 2 else ""
        self.batch_btn.configure(text=fit_caption("Batch: " + batch["batch_code"] + set_suffix, self._batch_caption_font.measure, 184))
        self.operator_label.configure(text=fit_caption("Operator: " + operator, self._operator_caption_font.measure, 240))
        self._update_counters_ui()
        self._show_result_status("Waiting for an egg", "Results appear during sorting.")
        self._render_standby_hud()
        self._set_operation_state(OperatorState.READY, "Choose an operator and batch. Then inspect and prepare the empty station")
        self._log(f"[BATCH] {batch['batch_code']} · Set {self.current_set_number} selected · {target} eggs this run · saved locally")

    def _restore_batch_selection(self):
        def load():
            prefs = self.db.get_batch_preferences()
            return prefs, self.db.get_local_batch(prefs.get("batch_id", self.current_batch_id)), self.db.get_operator_state()
        def restored(result):
            prefs, batch, operator_state = result
            if (self.current_session_id or self._closing or self._batch_record_ready or self._setup_busy
                    or self.grab_current() is not None):
                return
            self._apply_operator_state(operator_state)
            if isinstance(batch, dict) and getattr(self, "_batch_setup_window", None) is None:
                from ..core.batches import assess_batch_availability
                force_override = bool(prefs.get("force_override", False))
                self._apply_batch_selection(batch, self.operator_name,
                    prefs.get("egg_count", min(100000, batch["initial_egg_count"])),
                    force_override=force_override)
                availability = assess_batch_availability(batch)
                if availability["unavailable"] and not force_override:
                    self._batch_override_required = True
            if isinstance(operator_state, dict) and self._startup_guided_setup:
                if not self._batch_record_ready or not self.operator_id:
                    self.after(0, self.open_batch_setup_dialog)
                self.refresh_registered_operators()
        self._jobs.submit(load, restored, lambda error: self._log("[SETUP] " + error))


    @_building_dialog
    @_building_dialog
    def open_onboarding_guide(self):
        """A short operator path, with advanced diagnostics kept out of daily setup."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("OvaLens operator guide")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 760, 740)
        ctk.CTkLabel(dialog, text="Run a Day 10 candling session",
            font=(FUTheme.FONT_FAMILY, 22, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(
                anchor="w", padx=28, pady=(24, 8))
        footer = ctk.CTkFrame(dialog, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=28, pady=20)
        add_dialog_stop(footer, self)
        ctk.CTkButton(footer, text="Close guide", width=116, height=44, corner_radius=8, border_width=0,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=lambda: self._animate_modal_close(dialog)).pack(side="right")
        content = ctk.CTkScrollableFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12)
        content.pack(fill="both", expand=True, padx=20, pady=8)
        for title, detail in (
            ("1. Set up the run", "Choose registered staff and a saved batch, or create a batch with its actual set date, breed, incubator and original egg count. Check the run quantity. Batch details and scans save locally, including while offline."),
            ("2. Prepare the empty station", "Inspect the empty conveyor, aligned holders and sorting gate. Confirm the inspection and select Prepare station. Preparation may reset controllers and position the gate. It does not start sorting."),
            ("3. Start sorting", "When checks pass, select Start sorting. Feed one Day 10 egg only when the camera instruction says Feed next egg. Wait until the gate is clear before adding another. Pause holds the current run; STOP stops the station."),
            ("If an egg needs review", "Keep the egg in place and use the review choices below the camera. Fertile eggs return to incubation; infertile eggs are diverted for Penoy salvage at PHP 14.00. Automatic sorting uses the saved confidence threshold (70% default). Manual diagnostic scans use 75%. Synchronization errors also require review."),
            ("Settings and diagnostics", "Settings configures connections, detection and calibration. Camera controls tunes the live image. More contains single scans, camera retry and session actions. These are separate from the daily setup path."),
            ("Keyboard", "Tab moves between controls; Enter or Space activates a focused button. Escape closes a dialog or opens session actions in the main workspace. R stops the station in the main workspace. F1 opens this guide; F11 switches full screen. Space in the main workspace starts a single diagnostic scan."),
        ):
            ctk.CTkLabel(content, text=title, anchor="w", font=(FUTheme.FONT_FAMILY, 16, "bold"),
                text_color=FUTheme.TEXT_PRIMARY).pack(fill="x", padx=16, pady=(18, 4))
            ctk.CTkLabel(content, text=detail, anchor="w", justify="left", wraplength=640,
                font=(FUTheme.FONT_FAMILY, 14), text_color=FUTheme.TEXT_SECONDARY).pack(fill="x", padx=16, pady=(0, 8))

    @_building_dialog
    def open_calibration_dialog(self):
        if getattr(self, "_camera_panel", None) is not None:
            return
        if self.current_session_id or self.is_session_active or self._scan_busy or self._stopping or self._finalization_failed or getattr(self, "_setup_busy", False):
            self._log("[BLOCKED] Stop the session before editing calibration.")
            return
        if getattr(self, "station", None) is not None:
            StationSettingsWindow(self)
            return
        dialog = ctk.CTkToplevel(self)
        dialog.title("Conveyor Calibration & Cycle Timing")
        dialog.geometry("640x560")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 640, 560)

        ctk.CTkLabel(
            dialog, text="Conveyor & Sorting Cycle Calibration",
            font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.TEXT_PRIMARY
        ).pack(pady=(16, 10))

        # Speed
        ctk.CTkLabel(dialog, text="Conveyor Linear Speed (cm/s):", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED).pack(anchor="w", padx=24)
        speed_entry = ctk.CTkEntry(dialog, fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                                   text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
                                   font=(FUTheme.FONT_FAMILY, 14))
        speed_entry.insert(0, str(self.conveyor_speed_cm_s))
        speed_entry.pack(fill="x", padx=24, pady=(2, 8))

        # Chamber Pause
        ctk.CTkLabel(dialog, text="Chamber Candling Pause Duration (ms):", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_SECONDARY).pack(anchor="w", padx=24)
        pause_entry = ctk.CTkEntry(dialog, fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                                   text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
                                   font=(FUTheme.FONT_FAMILY, 14))
        pause_entry.insert(0, str(self.chamber_pause_ms))
        pause_entry.pack(fill="x", padx=24, pady=(2, 8))

        # Advance Duration
        ctk.CTkLabel(dialog, text="Egg Advance Transport Duration (ms):", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_SECONDARY).pack(anchor="w", padx=24)
        adv_entry = ctk.CTkEntry(dialog, fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                                 text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
                                 font=(FUTheme.FONT_FAMILY, 14))
        adv_entry.insert(0, str(self.conveyor_advance_ms))
        adv_entry.pack(fill="x", padx=24, pady=(2, 8))

        # Distance
        ctk.CTkLabel(dialog, text="Camera to Diverter Gate Distance (cm):", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_SECONDARY).pack(anchor="w", padx=24)
        dist_entry = ctk.CTkEntry(dialog, fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                                  text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
                                  font=(FUTheme.FONT_FAMILY, 14))
        dist_entry.insert(0, str(self.conveyor_dist_cm))
        dist_entry.pack(fill="x", padx=24, pady=(2, 14))

        def save():
            try:
                speed = float(speed_entry.get())
                pause = int(pause_entry.get())
                advance = int(adv_entry.get())
                distance = float(dist_entry.get())
                if (not math.isfinite(speed) or not math.isfinite(distance)
                        or speed <= 0 or distance <= 0 or pause < 0 or advance <= 0):
                    raise ValueError("Calibration requires finite positive distances/speed and valid timings.")
                self.conveyor_speed_cm_s = speed
                self.chamber_pause_ms = pause
                self.conveyor_advance_ms = advance
                self.conveyor_dist_cm = distance
                self._log(f"[CONFIG] Updated: Speed={self.conveyor_speed_cm_s}cm/s, Pause={self.chamber_pause_ms}ms, Advance={self.conveyor_advance_ms}ms")
                self._animate_modal_close(dialog)
            except ValueError as exc:
                self._log("[CONFIG ERROR] " + str(exc))

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(fill="x", padx=24, pady=10)

        ctk.CTkButton(
            btn_row, text="Cancel", fg_color=FUTheme.PANEL_LIGHT_ALT, border_width=0, corner_radius=8,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT,
            command=lambda: self._animate_modal_close(dialog), width=100, height=44
        ).pack(side="left")

        ctk.CTkButton(
            btn_row, text="Save Calibration", fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), corner_radius=8, border_width=0,
            command=save, height=44
        ).pack(side="right", fill="x", expand=True, padx=(10, 0))

    def _station_busy_for_calibration(self) -> bool:
        station = getattr(self, "station", None)
        return bool(
            self.is_session_active
            or self.is_auto_cycle_running
            or self._scan_busy
            or self._stopping
            or getattr(self, "_setup_busy", False)
            or (station is not None and getattr(station, "active", False))
        )

    def _refresh_pending_calibration_banner(self):
        if not hasattr(self, "calibration_update_row"):
            return
        pending = getattr(self.sync_worker, "pending_calibration", None)
        rev = pending.get("revision") if isinstance(pending, dict) and pending.get("status") == "PENDING" else None
        visible = isinstance(rev, int) and rev != self._deferred_calibration_revision
        busy = self._station_busy_for_calibration() if visible else False
        sig = (visible, rev, busy)
        if sig == getattr(self, "_last_cal_banner_sig", None):
            return
        self._last_cal_banner_sig = sig
        if visible:
            by = pending.get("requested_by") or "dashboard"
            if busy:
                self.calibration_update_label.configure(
                    text=f"Upcoming calibration update (rev #{rev} from {by}) — finish sorting to review"
                )
                self.calibration_review_btn.configure(state="disabled")
            else:
                self.calibration_update_label.configure(
                    text=f"Upcoming calibration update (rev #{rev} from {by}) is ready to review"
                )
                self.calibration_review_btn.configure(state="normal")
            self.calibration_update_row.pack(fill="x", padx=12, pady=(0, 8))
        else:
            self.calibration_update_row.pack_forget()

    def _defer_pending_calibration(self):
        pending = getattr(self.sync_worker, "pending_calibration", None)
        if isinstance(pending, dict) and isinstance(pending.get("revision"), int):
            self._deferred_calibration_revision = pending["revision"]
            self._log(f"[CALIBRATION] Deferred dashboard update rev #{pending['revision']} until later.")
        self._refresh_pending_calibration_banner()

    def _current_calibration_value(self, key: str) -> Any:
        station = getattr(self, "station", None)
        if station is not None and getattr(station, "settings", None) is not None:
            if key == "sort_confidence":
                return getattr(station.settings.detection, "sort_confidence", None)
            if hasattr(station.settings.calibration, key):
                return getattr(station.settings.calibration, key)
        return getattr(self, key, None)

    @_building_dialog
    def open_calibration_update_dialog(self):
        pending = getattr(self.sync_worker, "pending_calibration", None)
        if not isinstance(pending, dict) or pending.get("status") != "PENDING":
            return
        if self._station_busy_for_calibration():
            self._log("[BLOCKED] Stop or finish the active session before reviewing calibration.")
            return
        existing = getattr(self, "_calibration_update_dialog", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return

        rev = int(pending["revision"])
        requested = dict(pending.get("requested") or {})
        requested_by = pending.get("requested_by") or "Dashboard administrator"

        dialog = ctk.CTkToplevel(self)
        self._calibration_update_dialog = dialog
        dialog.title(f"Calibration Update (Rev #{rev})")
        dialog.geometry("680x540")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 680, 540)

        card = ctk.CTkFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            card, text=f"Upcoming Calibration Update (Rev #{rev})",
            font=(FUTheme.FONT_FAMILY, 16, "bold"), text_color=FUTheme.TEXT_PRIMARY, anchor="w"
        ).pack(fill="x", padx=20, pady=(16, 2))
        ctk.CTkLabel(
            card, text=f"Proposed by {requested_by}. Accepting updates local settings and requires Prepare station before sorting.",
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY, anchor="w", wraplength=600, justify="left"
        ).pack(fill="x", padx=20, pady=(0, 12))

        labels = {
            "conveyor_speed_cm_s": "Conveyor speed (cm/s)",
            "conveyor_dist_cm": "Sensor to gate distance (cm)",
            "servo_pulse_ms": "Servo pulse duration (ms)",
            "holder_steps": "Holder spacing (steps)",
            "sorter_steps": "Chamber to gate centre (steps)",
            "gate_clearance_steps": "Gate clearance (steps)",
            "speed_us": "STEP half-period (us)",
            "settle_ms": "Capture settling time (ms)",
            "hold_ms": "Result hold time (ms)",
            "passage_ms": "Gate passage wait (ms)",
            "neutral_angle": "Neutral angle (deg)",
            "fertile_angle": "Fertile angle (deg)",
            "infertile_angle": "Infertile angle (deg)",
            "reject_lead_ms": "Reject sweep lead (ms)",
            "reject_sweep_ms": "Reject sweep duration (ms)",
            "sort_confidence": "Sort confidence threshold",
        }

        diff_frame = ctk.CTkScrollableFrame(card, fg_color=FUTheme.BG_LIGHT, border_width=1, border_color=FUTheme.BORDER)
        diff_frame.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        for key, new_val in requested.items():
            cur_val = self._current_calibration_value(key)
            row = ctk.CTkFrame(diff_frame, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=4)
            ctk.CTkLabel(
                row, text=labels.get(key, key), font=(FUTheme.FONT_FAMILY, 13, "bold"),
                text_color=FUTheme.TEXT_PRIMARY, anchor="w"
            ).pack(side="left", fill="x", expand=True)
            cur_txt = "—" if cur_val is None else str(cur_val)
            ctk.CTkLabel(
                row, text=f"{cur_txt}  ->  {new_val}", font=(FUTheme.FONT_FAMILY, 13),
                text_color=FUTheme.PRIMARY_MAROON if cur_val != new_val else FUTheme.TEXT_MUTED, anchor="e"
            ).pack(side="right")

        reason_var = tk.StringVar(value="")
        ctk.CTkLabel(
            card, text="Reason if declining (optional):", font=(FUTheme.FONT_FAMILY, 12),
            text_color=FUTheme.TEXT_MUTED, anchor="w"
        ).pack(fill="x", padx=20)
        reason_entry = ctk.CTkEntry(
            card, textvariable=reason_var, placeholder_text="e.g. Hardware belt tuned locally",
            fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
            text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
            font=(FUTheme.FONT_FAMILY, 14)
        )
        reason_entry.pack(fill="x", padx=20, pady=(4, 10))

        err_label = ctk.CTkLabel(card, text="", font=(FUTheme.FONT_FAMILY, 12), text_color=FUTheme.REJECT_RED, anchor="w")
        err_label.pack(fill="x", padx=20)

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(6, 16))

        def active_operator():
            op = (getattr(self, "operator_name", "") or "").strip()
            return None if not op or op == "Choose operator" else op

        def on_decline():
            reason = reason_var.get().strip() or None
            if self.sync_worker:
                self.sync_worker.submit_calibration_decision(
                    rev, "DECLINED", operator_name=active_operator(), reason=reason
                )
            self._log(f"[CALIBRATION] Declined dashboard calibration update rev #{rev}.")
            self._refresh_pending_calibration_banner()
            self._animate_modal_close(dialog)

        def on_later():
            self._deferred_calibration_revision = rev
            self._log(f"[CALIBRATION] Deferred calibration update rev #{rev}.")
            self._refresh_pending_calibration_banner()
            self._animate_modal_close(dialog)

        def on_accept():
            if self._station_busy_for_calibration():
                err_label.configure(text="Finish or stop the active session before applying calibration.")
                return
            try:
                applied = dict(requested)
                if getattr(self, "station", None) is not None:
                    applied = self.station.apply_calibration_update(requested)
                if "conveyor_speed_cm_s" in requested and requested["conveyor_speed_cm_s"] is not None:
                    self.conveyor_speed_cm_s = float(requested["conveyor_speed_cm_s"])
                if "conveyor_dist_cm" in requested and requested["conveyor_dist_cm"] is not None:
                    self.conveyor_dist_cm = float(requested["conveyor_dist_cm"])
                if "servo_pulse_ms" in requested and requested["servo_pulse_ms"] is not None:
                    self.servo_pulse_ms = int(requested["servo_pulse_ms"])
                if self.sync_worker:
                    self.sync_worker.submit_calibration_decision(
                        rev, "ACCEPTED", operator_name=active_operator(), applied_calibration=applied
                    )
                self._log(f"[CALIBRATION] Accepted & saved update rev #{rev}. Run Prepare station before sorting.")
                self._refresh_pending_calibration_banner()
                self._animate_modal_close(dialog)
            except Exception as exc:
                err_label.configure(text=str(exc))

        ctk.CTkButton(
            btn_row, text="Decline", width=96, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.REJECT_RED_BG, border_width=0, corner_radius=8,
            text_color=FUTheme.REJECT_RED_TEXT, hover_color=FUTheme.REJECT_RED_CARD, command=on_decline
        ).pack(side="left")
        ctk.CTkButton(
            btn_row, text="Later", width=84, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, border_width=0, corner_radius=8,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT, command=on_later
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            btn_row, text="Accept & Apply", height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PRIMARY_MAROON, hover_color=FUTheme.HOVER_MAROON,
            corner_radius=8, border_width=0,
            text_color=FUTheme.TEXT_WHITE, command=on_accept
        ).pack(side="right", fill="x", expand=True, padx=(12, 0))

    def _refresh_pending_model_banner(self):
        if not hasattr(self, "model_update_row"):
            return
        pending = getattr(self.sync_worker, "pending_model_update", None)
        rev = pending.get("revision") if isinstance(pending, dict) and pending.get("status") == "PENDING" else None
        visible = isinstance(rev, int) and rev != self._deferred_model_revision
        busy = self._station_busy_for_calibration() if visible else False
        sig = (visible, rev, busy)
        if sig == getattr(self, "_last_model_banner_sig", None):
            return
        self._last_model_banner_sig = sig
        if visible:
            ver = pending.get("version_tag") or "new model"
            by = pending.get("requested_by") or "dashboard"
            if busy:
                self.model_update_label.configure(
                    text=f"AI model update ({ver}, rev #{rev} from {by}) — finish sorting to review"
                )
                self.model_review_btn.configure(state="disabled")
            else:
                self.model_update_label.configure(
                    text=f"New AI model update ({ver}, rev #{rev} from {by}) is available"
                )
                self.model_review_btn.configure(state="normal")
            self.model_update_row.pack(fill="x", padx=12, pady=(0, 8))
        else:
            self.model_update_row.pack_forget()

    def _defer_pending_model_update(self):
        pending = getattr(self.sync_worker, "pending_model_update", None)
        if isinstance(pending, dict) and isinstance(pending.get("revision"), int):
            self._deferred_model_revision = pending["revision"]
            self._log(f"[MODEL] Deferred dashboard model update rev #{pending['revision']} until later.")
        self._refresh_pending_model_banner()

    @_building_dialog
    def open_model_update_dialog(self):
        pending = getattr(self.sync_worker, "pending_model_update", None)
        if not isinstance(pending, dict) or pending.get("status") != "PENDING":
            return
        if self._station_busy_for_calibration():
            self._log("[BLOCKED] Stop or finish the active session before installing a new AI model.")
            return
        existing = getattr(self, "_model_update_dialog", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return

        rev = int(pending["revision"])
        ver = str(pending.get("version_tag") or f"release-r{rev}")
        requested_by = pending.get("requested_by") or "Dashboard administrator"
        precision = pending.get("precision") or "ONNX"
        input_shape = pending.get("input_shape") or "1x3x640x640"
        size_mb = round(float(pending.get("file_size_bytes") or 0) / (1024 * 1024), 2)
        sha_short = str(pending.get("sha256") or "")[:12]
        metrics = dict(pending.get("metrics") or {})
        notes = pending.get("notes") or ""

        dialog = ctk.CTkToplevel(self)
        self._model_update_dialog = dialog
        dialog.title(f"AI Model Update ({ver} · Rev #{rev})")
        dialog.geometry("640x520")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 640, 520)

        card = ctk.CTkFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            card, text=f"New AI Model Update: {ver}",
            font=(FUTheme.FONT_FAMILY, 16, "bold"), text_color=FUTheme.TEXT_PRIMARY, anchor="w"
        ).pack(fill="x", padx=20, pady=(16, 2))
        ctk.CTkLabel(
            card,
            text=f"Pushed by {requested_by} · {precision} · {size_mb:.2f} MB · SHA256 {sha_short}…",
            font=(FUTheme.FONT_FAMILY, 12), text_color=FUTheme.TEXT_SECONDARY, anchor="w", wraplength=580, justify="left"
        ).pack(fill="x", padx=20, pady=(0, 12))

        info_frame = ctk.CTkScrollableFrame(card, fg_color=FUTheme.BG_LIGHT, border_width=1, border_color=FUTheme.BORDER)
        info_frame.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        metric_rows = [
            ("Input / Format", f"{input_shape} ({precision})"),
            ("mAP@50", f"{metrics['map50']:.1f}%" if isinstance(metrics.get("map50"), (int, float)) else "Not reported"),
            ("mAP@50-95", f"{metrics['map50_95']:.1f}%" if isinstance(metrics.get("map50_95"), (int, float)) else "Not reported"),
            ("Precision", f"{metrics['precision']:.1f}%" if isinstance(metrics.get("precision"), (int, float)) else "Not reported"),
            ("Recall", f"{metrics['recall']:.1f}%" if isinstance(metrics.get("recall"), (int, float)) else "Not reported"),
            ("F1 Score", f"{metrics['f1']:.1f}%" if isinstance(metrics.get("f1"), (int, float)) else "Not reported"),
            ("Epochs", str(metrics["epochs"]) if metrics.get("epochs") is not None else "Not reported"),
            ("Server Benchmark", f"{metrics['benchmark_ms']} ms" if isinstance(metrics.get("benchmark_ms"), (int, float)) else "—"),
        ]
        if metrics.get("dataset_summary"):
            metric_rows.append(("Dataset", str(metrics["dataset_summary"])))
        if notes:
            metric_rows.append(("Release Notes", str(notes)))

        for label, value in metric_rows:
            row = ctk.CTkFrame(info_frame, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=4)
            ctk.CTkLabel(row, text=label, font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.TEXT_PRIMARY, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=value, font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY, anchor="e", wraplength=360, justify="right").pack(side="right")

        reason_var = tk.StringVar(value="")
        ctk.CTkLabel(
            card, text="Reason if declining (optional):", font=(FUTheme.FONT_FAMILY, 12),
            text_color=FUTheme.TEXT_MUTED, anchor="w"
        ).pack(fill="x", padx=20)
        reason_entry = ctk.CTkEntry(
            card, textvariable=reason_var, placeholder_text="e.g. Keep current weights until shift ends",
            fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
            text_color=FUTheme.TEXT_PRIMARY, height=38, corner_radius=8, border_width=0,
            font=(FUTheme.FONT_FAMILY, 14)
        )
        reason_entry.pack(fill="x", padx=20, pady=(4, 10))

        status_label = ctk.CTkLabel(card, text="", font=(FUTheme.FONT_FAMILY, 12), text_color=FUTheme.TEXT_SECONDARY, anchor="w", wraplength=580, justify="left")
        status_label.pack(fill="x", padx=20)

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(6, 16))

        def active_operator():
            op = (getattr(self, "operator_name", "") or "").strip()
            return None if not op or op == "Choose operator" else op

        def on_decline():
            reason = reason_var.get().strip() or None
            if self.sync_worker:
                self.sync_worker.submit_model_decision(
                    rev, "DECLINED", operator_name=active_operator(), reason=reason
                )
            self._log(f"[MODEL] Declined model update {ver} (rev #{rev}).")
            self._refresh_pending_model_banner()
            self._animate_modal_close(dialog)

        def on_later():
            self._deferred_model_revision = rev
            self._log(f"[MODEL] Ignored/deferred model update {ver} (rev #{rev}) for now.")
            self._refresh_pending_model_banner()
            self._animate_modal_close(dialog)

        decline_btn = ctk.CTkButton(
            btn_row, text="Decline", width=96, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.REJECT_RED_BG, border_width=0, corner_radius=8,
            text_color=FUTheme.REJECT_RED_TEXT, hover_color=FUTheme.REJECT_RED_CARD, command=on_decline
        )
        decline_btn.pack(side="left")
        later_btn = ctk.CTkButton(
            btn_row, text="Ignore / Later", width=116, height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, border_width=0, corner_radius=8,
            text_color=FUTheme.TEXT_PRIMARY, hover_color=FUTheme.PANEL_ACCENT, command=on_later
        )
        later_btn.pack(side="left", padx=(8, 0))
        accept_btn = ctk.CTkButton(
            btn_row, text="Accept & Install", height=44,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            fg_color=FUTheme.PRIMARY_MAROON, hover_color=FUTheme.HOVER_MAROON,
            corner_radius=8, border_width=0,
            text_color=FUTheme.TEXT_WHITE
        )

        def on_accept():
            if self._station_busy_for_calibration():
                status_label.configure(text="Finish or stop the active session before installing a new model.", text_color=FUTheme.REJECT_RED)
                return
            if not self.sync_worker:
                status_label.configure(text="Sync worker is unavailable.", text_color=FUTheme.REJECT_RED)
                return
            decline_btn.configure(state="disabled")
            later_btn.configure(state="disabled")
            accept_btn.configure(state="disabled", text="Downloading…")
            status_label.configure(text="Downloading model and verifying SHA-256 checksum…", text_color=FUTheme.TEXT_SECONDARY)

            def worker():
                try:
                    base_weights = getattr(self.inference_worker.engine, "weights_dir", None) or os.path.join(
                        os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models", "weights"
                    )
                    deployed_dir = os.path.join(base_weights, "deployed")
                    dl_path = pending.get("download_path") or f"/api/v1/models/{pending.get('release_id')}/download"
                    expected_sha = str(pending.get("sha256") or "")
                    local_onnx = self.sync_worker.download_model_release(dl_path, expected_sha, ver, deployed_dir)

                    self.after(0, lambda: status_label.configure(text="Verifying ONNX 2-class contract and warming up model…"))
                    if getattr(self, "station", None) is not None:
                        self.station.apply_model_update(local_onnx, version_tag=ver, expected_sha256=expected_sha)
                    else:
                        self.inference_worker.reload_model(local_onnx, version_tag=ver, expected_sha256=expected_sha)

                    self.sync_worker.submit_model_decision(
                        rev, "ACCEPTED", operator_name=active_operator(), applied_model_version=ver
                    )

                    def finish_ok():
                        self._log(f"[MODEL] Installed AI model {ver} (rev #{rev}). Run Prepare station before sorting.")
                        self._refresh_pending_model_banner()
                        if dialog.winfo_exists():
                            self._animate_modal_close(dialog)

                    self.after(0, finish_ok)
                except Exception as exc:
                    err_msg = str(exc)

                    def finish_err():
                        status_label.configure(text=f"Install failed: {err_msg}", text_color=FUTheme.REJECT_RED)
                        decline_btn.configure(state="normal")
                        later_btn.configure(state="normal")
                        accept_btn.configure(state="normal", text="Retry Install")

                    self.after(0, finish_err)

            threading.Thread(target=worker, daemon=True, name="OvaLens-ModelInstall").start()

        accept_btn.configure(command=on_accept)
        accept_btn.pack(side="right", fill="x", expand=True, padx=(12, 0))

    def toggle_fullscreen(self, event=None):
        """Toggle borderless kiosk fullscreen for industrial touchscreens."""
        self.is_fullscreen = not self.is_fullscreen
        try:
            self.attributes("-fullscreen", self.is_fullscreen)
        except Exception:
            try:
                self.state("zoomed" if self.is_fullscreen else "normal")
            except Exception:
                pass
        if not self.is_fullscreen:
            self.geometry("1280x860")
        if hasattr(self, "kiosk_btn") and self.kiosk_btn.winfo_exists():
            self.kiosk_btn.configure(
                text="Windowed" if self.is_fullscreen else "Kiosk"
            )
        self._log(f"[UI] Kiosk Fullscreen Mode: {'ENABLED' if self.is_fullscreen else 'DISABLED'}")

    def toggle_crosshairs(self, event=None):
        """Toggle candling aperture optical crosshairs & alignment guide."""
        self.show_crosshairs = not self.show_crosshairs
        self._log(f"[UI] Chamber Alignment Optical Crosshairs: {'ENABLED' if self.show_crosshairs else 'DISABLED'}")

    def _play_completion_chime(self):
        """Acoustic audio tone alert for farm operators when sorting batch finishes."""
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

    def finish_current_batch(self):
        """Open the saved run summary."""
        self.open_batch_completion_modal()

    @_building_dialog
    def open_batch_completion_modal(self):
        """Read persisted evidence off the GUI thread before showing the summary."""
        session_id = self.current_session_id or getattr(self, "_last_session_id", None)
        if not session_id or getattr(self, "_summary_loading", False):
            return
        self._summary_loading = True
        generation = self._operation_generation

        def load_summary():
            stats = self.db.get_session_stats(session_id)
            progress = self.db.get_batch_progress(stats["batch_id"]) if stats and stats.get("batch_id") else None
            return stats, progress

        def loaded(result):
            self._summary_loading = False
            if self._closing or generation != self._operation_generation:
                return
            stats, progress = result
            if stats:
                self._show_session_summary(stats, batch_progress=progress)
            else:
                self._log("[REPORT] No recorded session is available.")

        def failed(error):
            self._summary_loading = False
            if not self._closing:
                self._log(f"[REPORT] Could not load saved run: {error}. Retry the summary.")

        try:
            self._jobs.submit(load_summary, loaded, failed)
        except (queue.Full, RuntimeError) as exc:
            failed(str(exc))

    def _can_redo_batch(self, stats):
        return bool(self.station is not None and self._batch_record_ready and not self._closing
                    and not self.is_session_active and not self.current_session_id and not self._stopping
                    and not self._scan_busy and not self._pending_finalization_id
                    and not self._finalization_failed and not getattr(self, "_setup_busy", False)
                    and stats.get("ended_at") and stats.get("session_id")
                    and stats["session_id"] == getattr(self, "_last_session_id", None)
                    and stats["batch_id"] == self.current_batch_id)

    def _redo_batch(self, stats):
        if not self._can_redo_batch(stats):
            return
        message = "Inspect the empty conveyor and gate, then prepare this batch again."
        self.station.readiness.invalidate(message)
        self._station_prepared = self._batch_complete = self._diagnostics_complete = False
        self.setup_inspected.set(False)
        self.setup_notice.configure(text=message)
        self.total_count = self.fertile_count = self.infertile_count = self.review_count = self.scan_sequence = 0
        self._update_counters_ui()
        self._show_result_status("Waiting for an egg", "Results appear during sorting.")
        self._set_operation_state(OperatorState.READY, message)
        try:
            self.current_set_number = int(self.db.next_batch_set_number(self.current_batch_id))
        except Exception:
            self.current_set_number = int(getattr(self, "current_set_number", 1) or 1) + 1
        set_suffix = f" (Set {self.current_set_number})" if self.current_set_number >= 2 else ""
        self.batch_btn.configure(text=fit_caption("Batch: " + self.current_batch_code + set_suffix, self._batch_caption_font.measure, 184))
        self._log(f"[BATCH] Prepare {self.current_batch_code} (Set {self.current_set_number}) to start a new run. Previous scans remain in history.")

    @_building_dialog
    def _show_session_summary(self, stats, batch_progress=None):
        """Interactive Batch Completion Report dialog with 1-click local CSV export."""
        dialog = ctk.CTkToplevel(self)
        self._session_summary_window = dialog
        batch_label = self.current_batch_code if stats["batch_id"] == self.current_batch_id else stats["batch_id"]
        dialog.title(f"Run summary - {batch_label}")
        height = min(740, self.winfo_screenheight() - 80)
        dialog.geometry(f"760x{height}")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 760, height)

        actions = ctk.CTkFrame(dialog, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=24, pady=(0, 20))
        card = ctk.CTkScrollableFrame(dialog, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=FUTheme.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        # Header with Trophy / Check Icon
        ctk.CTkLabel(
            card, text="Run summary",
            font=(FUTheme.FONT_FAMILY, 17, "bold"), text_color=FUTheme.TEXT_PRIMARY
        ).pack(pady=(16, 2))

        ctk.CTkLabel(
            card, text=f"Batch: {batch_label} (Set {int(stats.get('set_number') or 1)}) / Stage: {stats['stage']} / Operator: {stats['operator_name']}",
            wraplength=430,
            font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION), text_color=FUTheme.TEXT_MUTED
        ).pack(pady=(0, 14))

        # Metrics Grid
        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 14))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        pct = (stats['fertile_count'] / max(1, stats['fertile_count'] + stats['infertile_count'])) * 100.0
        penoy_salvage_val = stats['infertile_count'] * 14.00

        # Tile 1: Total Processed
        t1 = ctk.CTkFrame(grid, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        t1.grid(row=0, column=0, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t1, text="SCANS RECORDED", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_MUTED).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t1, text=f"{stats['total_scanned']} scans", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 2: Fertile Embryos
        t2 = ctk.CTkFrame(grid, fg_color=FUTheme.FERTILE_GREEN_CARD, corner_radius=10, border_width=1, border_color=FUTheme.FERTILE_GREEN_BORDER)
        t2.grid(row=0, column=1, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t2, text="FERTILE (ACCEPT)", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t2, text=f"{stats['fertile_count']} ({pct:.1f}%)", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 3: Penoy Salvage
        t3 = ctk.CTkFrame(grid, fg_color=FUTheme.INFERTILE_AMBER_CARD, corner_radius=10, border_width=1, border_color=FUTheme.INFERTILE_AMBER_BORDER)
        t3.grid(row=1, column=0, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t3, text="PENOY SALVAGE YIELD", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.INFERTILE_AMBER_TEXT).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t3, text=f"{stats['infertile_count']} eggs -> ₱{penoy_salvage_val:,.2f}", font=(FUTheme.FONT_FAMILY, 14, "bold"), text_color=FUTheme.INFERTILE_AMBER_TEXT).pack(anchor="w", padx=10, pady=(0, 6))

        # Tile 4: Manual review fallback
        t4 = ctk.CTkFrame(grid, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10, border_width=1, border_color=FUTheme.BORDER)
        t4.grid(row=1, column=1, padx=4, pady=4, sticky="nsew")
        ctk.CTkLabel(t4, text="MANUAL REVIEW", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.TEXT_MUTED).pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkLabel(t4, text=f"{stats['manual_review_count']} Eggs", font=(FUTheme.FONT_FAMILY, 15, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=10, pady=(0, 6))

        seconds, rate = stats["duration_seconds"], stats["eggs_per_minute"]
        rate_text = "Unavailable" if rate is None else f"{rate:.1f} scans/min"
        ctk.CTkLabel(card, text=f"Duration: {format_duration(seconds)} / Average: {rate_text}",
                     font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_PRIMARY).pack(padx=16, pady=(0, 6))
        ctk.CTkLabel(card, text="Counts include manual-review captures and rescans.\nDiagnostic runs reflect diagnostic pace.",
                     wraplength=430, text_color=FUTheme.TEXT_MUTED).pack(padx=16, pady=(0, 8))
        eligible = bool(stats.get("ended_at") and seconds is not None and seconds > 0 and stats["total_scanned"] > 0)
        if eligible:
            ctk.CTkLabel(card, text="Estimate for (minutes)", text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=20)
            minutes = tk.StringVar(master=dialog, value="10")
            entry = ctk.CTkEntry(card, textvariable=minutes, height=44, corner_radius=8, border_width=0,
                                 fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                                 text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 14))
            entry.pack(fill="x", padx=20, pady=4)
            estimate_label = ctk.CTkLabel(card, text="", wraplength=430, text_color=FUTheme.TEXT_PRIMARY)
            estimate_label.pack(fill="x", padx=16, pady=(0, 6))
            def update_estimate(*_):
                value = estimate_capacity(stats["total_scanned"], seconds, minutes.get())
                text = ("Enter a finite number of minutes greater than zero." if value is None else
                        f"Estimated capacity at this run’s average pace: approximately {value:,} scans.")
                estimate_label.configure(text=text)
            minutes.trace_add("write", update_estimate)
            update_estimate()
            dialog._capacity_minutes = minutes
            dialog._capacity_entry = entry
            dialog._capacity_result = estimate_label
            ctk.CTkLabel(card, text=f"Based on {stats['total_scanned']} scans in {format_duration(seconds)}.\nEstimates do not control the conveyor.",
                         wraplength=430, text_color=FUTheme.TEXT_MUTED).pack(padx=16, pady=(0, 8))
        else:
            ctk.CTkLabel(card, text="Capacity estimates need a finalized run with positive duration and at least one scan.",
                         wraplength=430, text_color=FUTheme.TEXT_MUTED).pack(padx=16, pady=(0, 8))

        progress = batch_progress or {}
        batch_scanned = int(progress.get("total_scanned", stats.get("total_scanned", 0)) or 0)
        batch_initial = int(progress.get("initial_egg_count", getattr(self, "_batch_original_count", 0)) or 0)
        batch_stage = str(progress.get("current_stage") or "SETTING").upper()
        session_confirmed = bool(stats.get("mark_batch_candled"))
        candling_state_text = (
            "Day 10 candling complete" if (batch_stage == "DAY_10" or session_confirmed)
            else "Partially candled" if batch_scanned > 0
            else "Not candled"
        )
        progress_box = ctk.CTkFrame(card, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=8, border_width=1, border_color=FUTheme.BORDER)
        progress_box.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(
            progress_box,
            text=f"Batch candling progress: {batch_scanned:,} / {batch_initial:,} eggs · {candling_state_text}",
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.FERTILE_GREEN_TEXT if (batch_stage == "DAY_10" or session_confirmed) else FUTheme.TEXT_PRIMARY,
            justify="left", wraplength=440,
        ).pack(anchor="w", padx=12, pady=(8, 4))
        if stats.get("session_id"):
            confirm_var = ctk.BooleanVar(master=dialog, value=session_confirmed)
            confirm_note = ctk.CTkLabel(
                progress_box,
                text=(
                    "Full original egg count reached — check below to confirm batch completion."
                    if (batch_initial > 0 and batch_scanned >= batch_initial and not session_confirmed)
                    else "Confirm only when all remaining trays in this batch have finished Day 10 candling."
                ),
                font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION),
                text_color=FUTheme.TEXT_MUTED, justify="left", wraplength=440,
            )
            confirm_note.pack(anchor="w", padx=12, pady=(0, 4))

            def toggle_candled():
                checked = bool(confirm_var.get())
                sid = stats["session_id"]
                confirm_cb.configure(state="disabled")
                confirm_note.configure(text="Saving batch confirmation locally…", text_color=FUTheme.TEXT_MUTED)
                def save_confirm():
                    return self.db.set_session_candling_confirmed(sid, checked)
                def saved_confirm(_updated):
                    if not dialog.winfo_exists():
                        return
                    confirm_cb.configure(state="normal")
                    stats["mark_batch_candled"] = 1 if checked else 0
                    if stats.get("batch_id") == self.current_batch_id and isinstance(getattr(self, "_current_batch_meta", None), dict):
                        self._current_batch_meta["current_stage"] = "DAY_10" if checked else "SETTING"
                        if checked:
                            self._batch_override_confirmed = False
                            self._batch_override_required = True
                        else:
                            self._batch_override_required = False
                    confirm_note.configure(
                        text=(
                            "Batch Day 10 candling confirmed — queued to sync with central backend."
                            if checked else
                            "Kept as partial candling — remaining eggs can be candled in another run."
                        ),
                        text_color=FUTheme.FERTILE_GREEN_TEXT if checked else FUTheme.TEXT_MUTED,
                    )
                def failed_confirm(err):
                    if dialog.winfo_exists():
                        confirm_cb.configure(state="normal")
                        confirm_var.set(not checked)
                        confirm_note.configure(text=f"Could not save confirmation: {err}", text_color=FUTheme.REJECT_RED_TEXT)
                try:
                    self._jobs.submit(save_confirm, saved_confirm, failed_confirm)
                except (queue.Full, RuntimeError) as exc:
                    failed_confirm(str(exc))

            confirm_cb = ctk.CTkCheckBox(
                progress_box,
                text="Mark Day 10 candling complete for this batch",
                variable=confirm_var,
                command=toggle_candled,
                text_color=FUTheme.TEXT_PRIMARY,
                font=(FUTheme.FONT_FAMILY, 13, "bold"),
            )
            confirm_cb.pack(anchor="w", padx=12, pady=(0, 10))
            dialog._candled_confirm_var = confirm_var
            dialog._candled_confirm_cb = confirm_cb

        # Export Status Toast
        status_msg = ctk.CTkLabel(card, text="", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_CAPTION, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT)
        status_msg.pack(pady=(0, 6))

        def export_csv():
            session_id = stats["session_id"]
            if not session_id:
                status_msg.configure(text="No recorded session to export.")
                return
            self._export_report(lambda: self.db.export_session_csv(session_id), status_msg)

        # Export Button
        ctk.CTkButton(
            actions, text="Export local CSV report", fg_color=FUTheme.PANEL_LIGHT_ALT,
            hover_color=FUTheme.PANEL_ACCENT, border_width=0,
            text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=export_csv, height=40, corner_radius=10
        , text_color_disabled=FUTheme.TEXT_MUTED).pack(fill="x", padx=16, pady=(0, 8))

        can_redo = self._can_redo_batch(stats)
        if can_redo:
            ctk.CTkLabel(
                actions, text="Redo batch resets progress for a new run. Previous scans stay in history.",
                justify="left", wraplength=430, text_color=FUTheme.TEXT_SECONDARY,
            ).pack(padx=16, pady=(0, 8))

        # Bottom Row
        btn_row = ctk.CTkFrame(actions, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 12))

        def redo():
            dialog.destroy()
            self._redo_batch(stats)

        def start_next():
            self._batch_complete = False
            self._diagnostics_complete = False
            self._station_prepared = False
            self._set_session_active_state(False)
            self._animate_modal_close(dialog, on_close=self.open_batch_setup_dialog)

        def finish_done():
            self._batch_complete = False
            self._diagnostics_complete = False
            self._station_prepared = False
            next_set = int((getattr(self, "_current_batch_meta", None) or {}).get("next_set_number") or getattr(self, "current_set_number", 1) or 1)
            self.current_set_number = max(int(getattr(self, "current_set_number", 1) or 1), next_set)
            set_suffix = f" (Set {self.current_set_number})" if self.current_set_number >= 2 else ""
            if hasattr(self, "batch_btn") and hasattr(self, "_batch_caption_font"):
                self.batch_btn.configure(text=fit_caption(
                    "Batch: " + str(self.current_batch_code) + set_suffix,
                    self._batch_caption_font.measure, 184,
                ))
            self._set_operation_state(OperatorState.READY, "Batch finished. Select next batch or prepare station.")
            self._set_session_active_state(False)
            self._animate_modal_close(dialog)

        dialog.protocol("WM_DELETE_WINDOW", finish_done)

        ctk.CTkButton(
            btn_row, text="Set up next batch", fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), command=start_next,
            height=44, corner_radius=8, border_width=0
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        if can_redo:
            ctk.CTkButton(
                btn_row, text="Redo batch", width=112, height=44, corner_radius=8,
                fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT,
                border_width=0,
                text_color=FUTheme.TEXT_PRIMARY, text_color_disabled=FUTheme.TEXT_MUTED,
                font=(FUTheme.FONT_FAMILY, 13, "bold"), command=redo,
            ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row, text="Finish and close", fg_color=FUTheme.FERTILE_GREEN,
            hover_color=FUTheme.FERTILE_GREEN_HOVER, text_color=FUTheme.TEXT_WHITE,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), command=finish_done,
            height=44, corner_radius=8, border_width=0, width=132
        ).pack(side="right")

    @_building_dialog
    def open_scan_history_modal(self, event=None):
        """Interactive Scan History & Explorer modal with batch selector, live search, class filters, and CSV export."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Scan history — OvaLens Edge")
        dialog.geometry("960x760")
        dialog.configure(fg_color=FUTheme.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self._center_window(dialog, 960, 760)

        card = ctk.CTkFrame(dialog, fg_color="transparent")
        card.pack(fill="both", expand=True, padx=24, pady=(20, 18))

        # Header Row
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            hdr, text="Scan history",
            font=(FUTheme.FONT_FAMILY, 20, "bold"), text_color=FUTheme.TEXT_PRIMARY
        ).pack(side="left")

        stats_summary_label = ctk.CTkLabel(
            hdr, text="", font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.TEXT_SECONDARY
        )
        stats_summary_label.pack(side="right", pady=(4, 0))

        # Current Batch State Management
        selected_batch = [self.current_batch_id]
        current_filter = ["ALL"]

        # Batch Selection & Search Bar
        control_bar = ctk.CTkFrame(card, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12, border_width=0)
        control_bar.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            control_bar, text="Batch", font=(FUTheme.FONT_FAMILY, 14, "bold"),
            text_color=FUTheme.TEXT_PRIMARY
        ).pack(side="left", padx=(14, 10), pady=10)

        # Distinct Batches Query
        batch_ids = [self.current_batch_id]
        if self.current_batch_id not in batch_ids:
            batch_ids.insert(0, self.current_batch_id)
        batch_options = batch_ids + (["ALL (All Batches)"] if len(batch_ids) > 1 else [])

        batch_dropdown = SelectField(control_bar, values=batch_options, font=(FUTheme.FONT_FAMILY, 13, 'bold'), dropdown_fg_color=FUTheme.PANEL_LIGHT, dropdown_hover_color=FUTheme.PANEL_ACCENT, dropdown_text_color=FUTheme.TEXT_PRIMARY, height=36, width=236)
        batch_dropdown.set(self.current_batch_id)
        batch_dropdown.pack(side="left", padx=(0, 10), pady=10)
        def apply_batches(batches):
            if not dialog.winfo_exists():
                return
            ids = [b["batch_id"] for b in batches]
            if self.current_batch_id not in ids:
                ids.insert(0, self.current_batch_id)
            batch_dropdown.configure(values=ids + (["ALL (All Batches)"] if len(ids) > 1 else []))
        try:
            self._jobs.submit(self.db.get_distinct_batches, apply_batches,
                              lambda error: self._log("[HISTORY ERROR] " + error))
        except (queue.Full, RuntimeError):
            self._log("[HISTORY ERROR] Background queue unavailable; retry shortly.")


        # Live Search Field
        search_entry = ctk.CTkEntry(
            control_bar, placeholder_text="Search sequence or scan ID",
            font=(FUTheme.FONT_FAMILY, 14), fg_color=FUTheme.INPUT_BG,
            text_color=FUTheme.TEXT_PRIMARY, border_width=0, border_color=FUTheme.BORDER_CONTROL,
            placeholder_text_color=FUTheme.TEXT_MUTED,
            corner_radius=8, height=36, width=240
        )
        search_entry.pack(side="right", padx=(0, 10), pady=10)

        # Filter Tabs Row
        filter_row = ctk.CTkFrame(card, fg_color="transparent")
        filter_row.pack(fill="x", pady=(0, 12))

        tab_btns = {}
        tab_container = ctk.CTkFrame(filter_row, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=10)
        tab_container.pack(side="left")

        # Scrollable table container
        table_container = ctk.CTkScrollableFrame(card, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=12)
        table_container.pack(fill="both", expand=True, pady=(0, 10))

        # Status toast for CSV exports
        toast_label = ctk.CTkLabel(card, text="", font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.FERTILE_GREEN_TEXT)
        toast_label.pack(pady=(0, 4))

        def get_active_batch_id():
            val = batch_dropdown.get()
            if val == "ALL (All Batches)":
                return "ALL"
            return val

        def update_tabs_and_stats(all_b_scans):
            n_tot = len(all_b_scans)
            n_fert = sum(1 for s in all_b_scans if s["final_class"] == "FERTILE" and s["routing_action"] == "ACCEPT")
            n_inf = sum(1 for s in all_b_scans if s["final_class"] == "INFERTILE" and s["routing_action"] == "REJECT")
            fert_pct = (n_fert / max(1, n_fert + n_inf)) * 100.0 if n_tot > 0 else 0.0

            stats_summary_label.configure(
                text=f"{n_tot} scans  ·  {fert_pct:.1f}% fertile  ·  ₱{n_inf*14:,.0f} penoy"
            )

            # Update tab label text
            if "ALL" in tab_btns:
                tab_btns["ALL"].configure(text=f"All ({n_tot})")
            if "FERTILE" in tab_btns:
                tab_btns["FERTILE"].configure(text=f"Fertile ({n_fert})")
            if "INFERTILE" in tab_btns:
                tab_btns["INFERTILE"].configure(text=f"Infertile ({n_inf})")

        history_generation = [0]
        def render_table(*args):
            history_generation[0] += 1
            generation = history_generation[0]
            b_id, flt = get_active_batch_id(), current_filter[0]
            query = search_entry.get().strip()
            def read():
                return (self.db.get_scans_by_batch(b_id, limit=5000, class_filter="ALL"),
                        self.db.get_scans_by_batch(b_id, limit=50, class_filter=flt,
                                                  search_query=query or None))
            def apply(data):
                if not dialog.winfo_exists() or generation != history_generation[0]:
                    return
                update_tabs_and_stats(data[0])
                draw_table(data[1], b_id, flt)
            try:
                self._jobs.submit(read, apply, lambda error: self._log("[HISTORY ERROR] " + error))
            except (queue.Full, RuntimeError) as exc:
                self._log("[HISTORY ERROR] " + str(exc))

        def draw_table(scans, b_id, flt):
            for child in table_container.winfo_children():
                child.destroy()

            if not scans:
                empty = ctk.CTkLabel(
                    table_container, text=f"No scans found matching filter '{flt}' (Batch: {b_id}).",
                    font=(FUTheme.FONT_FAMILY, 14), text_color=FUTheme.TEXT_SECONDARY
                )
                empty.pack(pady=48)
                return

            for s in scans:
                cls_name = s["final_class"]
                conf_pct = f"{s['confidence']*100:.1f}%"
                seq_num = s["sequence_number"]
                action = {"ACCEPT": "Accepted", "REJECT": "Rejected", "MANUAL_REVIEW": "Manual review"}.get(
                    s["routing_action"], s["routing_action"]
                )
                b_code = s["batch_id"]
                lat = f"{s['inference_ms']} ms"
                time_str = s["scanned_at"].split("T")[1][:8] if "T" in s["scanned_at"] else s["scanned_at"]

                if cls_name == "FERTILE":
                    badge_fg = FUTheme.FERTILE_GREEN_CARD
                    badge_text = FUTheme.FERTILE_GREEN_TEXT
                    pill = "Fertile"
                else:
                    badge_fg = FUTheme.INFERTILE_AMBER_CARD
                    badge_text = FUTheme.INFERTILE_AMBER_TEXT
                    pill = "Infertile"

                row_card = ctk.CTkFrame(table_container, fg_color=FUTheme.PANEL_LIGHT, corner_radius=10, border_width=0)
                row_card.pack(fill="x", pady=4, padx=6)

                # Col 1: Sequence #
                ctk.CTkLabel(
                    row_card, text=f"#{seq_num:03d}", font=(FUTheme.FONT_FAMILY, 14, "bold"),
                    text_color=FUTheme.TEXT_PRIMARY, width=52
                ).pack(side="left", padx=(14, 6), pady=10)

                # Col 2: Classification Badge Pill
                cls_lbl = ctk.CTkLabel(
                    row_card, text=pill, font=(FUTheme.FONT_FAMILY, 13, "bold"),
                    fg_color=badge_fg, text_color=badge_text, corner_radius=8, width=74, pady=3
                )
                cls_lbl.pack(side="left", padx=(0, 8), pady=10)

                # Col 3: Subtle Set pill
                set_num = int(s.get("set_number") or 1)
                ctk.CTkLabel(
                    row_card,
                    text=f"Set {set_num}",
                    font=(FUTheme.FONT_FAMILY, 12, "bold"),
                    fg_color=FUTheme.PANEL_LIGHT_ALT,
                    text_color=FUTheme.TEXT_SECONDARY,
                    corner_radius=6,
                    padx=8,
                    pady=2,
                ).pack(side="left", padx=(0, 6), pady=10)

                # Col 4: Batch Code Pill (if viewing ALL batches)
                if b_id == "ALL":
                    ctk.CTkLabel(
                        row_card, text=b_code, font=(FUTheme.FONT_FAMILY, 12, "bold"),
                        fg_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_SECONDARY,
                        corner_radius=6, padx=8, pady=2
                    ).pack(side="left", padx=(0, 6), pady=10)

                # Col 5: Confidence & Action
                ctk.CTkLabel(
                    row_card, text=conf_pct,
                    font=(FUTheme.FONT_FAMILY, 14, "bold"), text_color=FUTheme.TEXT_PRIMARY
                ).pack(side="left", padx=(8, 4), pady=10)
                ctk.CTkLabel(
                    row_card, text=f"·  {action}",
                    font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY
                ).pack(side="left", padx=(2, 8), pady=10)

                # Col 6 (Right): Time & Latency
                ctk.CTkLabel(
                    row_card, text=lat, font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_MUTED
                ).pack(side="right", padx=(4, 14), pady=10)
                ctk.CTkLabel(
                    row_card, text=time_str, font=(FUTheme.FONT_FAMILY, 13, "bold"), text_color=FUTheme.TEXT_SECONDARY
                ).pack(side="right", padx=(8, 6), pady=10)

        def set_filter(flt: str):
            current_filter[0] = flt
            for k, btn in tab_btns.items():
                if k == flt:
                    btn.configure(fg_color=FUTheme.PANEL_LIGHT, hover_color=FUTheme.PANEL_LIGHT, text_color=FUTheme.TEXT_PRIMARY)
                else:
                    btn.configure(fg_color="transparent", hover_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_SECONDARY)
            render_table()

        def on_batch_change(new_val):
            render_table()

        batch_dropdown.configure(command=on_batch_change)
        search_entry.bind("<KeyRelease>", lambda e: render_table())

        # Build Filter Tabs
        tabs_spec = [
            ("ALL", "All"),
            ("FERTILE", "Fertile"),
            ("INFERTILE", "Infertile"),
        ]

        for idx, (key, label) in enumerate(tabs_spec):
            btn = ctk.CTkButton(
                tab_container, text=label, font=(FUTheme.FONT_FAMILY, 13, "bold"),
                fg_color=FUTheme.PANEL_LIGHT if key == "ALL" else "transparent",
                text_color=FUTheme.TEXT_PRIMARY if key == "ALL" else FUTheme.TEXT_SECONDARY,
                hover_color=FUTheme.PANEL_LIGHT if key == "ALL" else FUTheme.PANEL_LIGHT_ALT,
                width=108, height=36, corner_radius=8,
                border_width=0, command=lambda k=key: set_filter(k),
                text_color_disabled=FUTheme.TEXT_MUTED)
            btn.pack(side="left", padx=(3 if idx == 0 else 2, 3 if idx == len(tabs_spec) - 1 else 2), pady=3)
            tab_btns[key] = btn

        render_table()

        # Bottom Actions / Export Toolbar
        b_bar = ctk.CTkFrame(card, fg_color="transparent")
        b_bar.pack(fill="x", pady=(4, 0))

        def export_current():
            b_id, flt = get_active_batch_id(), current_filter[0]
            self._export_report(lambda: self.db.export_batch_csv(b_id, class_filter=flt), toast_label)

        def export_all():
            b_id = get_active_batch_id()
            self._export_report(lambda: self.db.export_batch_csv(b_id, class_filter="ALL"), toast_label)

        add_dialog_stop(b_bar, self)
        ctk.CTkButton(
            b_bar, text="Export filtered (CSV)", fg_color=FUTheme.PRIMARY_MAROON,
            hover_color=FUTheme.HOVER_MAROON, text_color=FUTheme.TEXT_WHITE,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), command=export_current, width=176, height=44, corner_radius=8, border_width=0
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            b_bar, text="Export batch (CSV)", fg_color=FUTheme.PANEL_LIGHT_ALT,
            hover_color=FUTheme.PANEL_ACCENT, border_width=0,
            text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=export_all, width=164, height=44, corner_radius=8
        , text_color_disabled=FUTheme.TEXT_MUTED).pack(side="left")

        ctk.CTkButton(
            b_bar, text="Close", fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT,
            text_color=FUTheme.TEXT_PRIMARY, font=(FUTheme.FONT_FAMILY, 13, "bold"),
            command=lambda: self._animate_modal_close(dialog), height=44, corner_radius=8, width=88
        , text_color_disabled=FUTheme.TEXT_MUTED, border_width=0).pack(side="right")
