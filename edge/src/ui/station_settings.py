"""Idle-only station settings, applied through the operation worker."""
import os
import customtkinter as ctk
from .select_field import SelectField
from serial.tools import list_ports
from ..core.camera import discover_cameras
from ..core.settings import EdgeSettings
from ..sync.sync_worker import BackgroundSyncWorker
from .theme import FUTheme
from .branding import apply_app_icon
from .desktop_style import enable_button_keyboard, reveal_in_scroll_frame


class StationSettingsWindow(ctk.CTkToplevel):
    PROFILES = {
        "Single-board unified rig": "unified_v4",
        "Three-board candling rig": "three_v3",
        "Two-board indexed rig": "dual_v2",
    }
    def __init__(self, app):
        super().__init__(app)
        self.app, self.station = app, app.station
        self.title("OvaLens station settings")
        self.geometry("1000x800")
        app._center_window(self, 1000, 800)
        self.minsize(min(800, app.winfo_width() - 24), min(640, app.winfo_height() - 32))
        self.configure(fg_color=FUTheme.BG_LIGHT)
        apply_app_icon(self)
        self.transient(app)
        self.grab_set()
        self.pending = False
        self.entries = {}
        self.buttons = []
        ctk.CTkLabel(self, text="Station settings", font=(FUTheme.FONT_FAMILY, 22, "bold"), text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=24, pady=(18, 4))
        ctk.CTkLabel(self, font=(FUTheme.FONT_FAMILY, 14), text="Configure the idle station. Use Maintenance for physical tests and alignment.", text_color=FUTheme.TEXT_SECONDARY, wraplength=850).pack(anchor="w", padx=24)
        from .appearance import appearance_picker
        appearance_row = ctk.CTkFrame(self, fg_color="transparent")
        appearance_row.pack(fill="x", padx=24, pady=(8, 0))
        ctk.CTkLabel(appearance_row, text="Appearance", text_color=FUTheme.TEXT_PRIMARY).pack(side="left")
        self.appearance = appearance_picker(appearance_row, app)
        self.appearance.pack(side="right")
        workspace = ctk.CTkFrame(self, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12,
                                 border_width=1, border_color=FUTheme.BORDER)
        workspace.pack(fill="both", expand=True, padx=20, pady=12)
        workspace.grid_columnconfigure(1, weight=1)
        workspace.grid_rowconfigure(0, weight=1)
        navigation = ctk.CTkFrame(workspace, width=156, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=0)
        navigation.grid(row=0, column=0, sticky="ns", padx=1, pady=1)
        navigation.grid_propagate(False)
        navigation.grid_columnconfigure(0, weight=1)
        content = ctk.CTkFrame(workspace, fg_color="transparent")
        content.grid(row=0, column=1, sticky="nsew", padx=16, pady=12)
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)
        self.sections, self.section_buttons = {}, {}
        for index, name in enumerate(("Connections", "Camera", "Detection", "Calibration", "Maintenance", "Developer")):
            frame = ctk.CTkFrame(content, fg_color="transparent")
            self.sections[name] = frame
            button = ctk.CTkButton(navigation, text=name, anchor="w", height=36, width=136,
                font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color="transparent",
                text_color=FUTheme.TEXT_SECONDARY, hover_color=FUTheme.PANEL_ACCENT,
                corner_radius=8, border_width=0,
                command=lambda name=name: self._show_section(name))
            button.grid(row=index, column=0, sticky="ew", padx=10, pady=(12 if index == 0 else 3, 3))
            self.section_buttons[name] = button
            enable_button_keyboard(button)
        recovery = getattr(self.station, "recovery", None)
        recovery_notice = "Interrupted cycle found. Inspect and reconcile physical eggs before acknowledging faults or validating." if recovery and recovery.get("state") not in {"COMPLETE", "CLEARED"} else ""
        self.notice = ctk.CTkLabel(self, font=(FUTheme.FONT_FAMILY, 14), text=self.station.settings_error or recovery_notice or "Apply for this run is temporary. Save defaults also remembers these settings.",
                                  wraplength=850, justify="left")
        self.notice.pack(fill="x", padx=24, pady=6)
        self.confirm_camera = ctk.BooleanVar(value=False)
        self.inspected = ctk.BooleanVar(value=False)
        self.dev_mode = ctk.BooleanVar(value=False)
        self.low_light_compensation = ctk.BooleanVar(value=True)

        connection = ctk.CTkScrollableFrame(self.sections.get("Connections"), fg_color="transparent")
        connection.pack(fill="both", expand=True)
        self._heading(connection, "Controller connections", "Choose the installed rig, apply its ports, then connect and identify.")
        self.profile = ctk.StringVar(value="Three-board candling rig")
        ctk.CTkLabel(connection, text="Rig profile", font=(FUTheme.FONT_FAMILY, FUTheme.FONT_LABEL, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(anchor="w", padx=8, pady=(8, 0))
        self.profile_menu = SelectField(connection, values=list(self.PROFILES), variable=self.profile, font=(FUTheme.FONT_FAMILY, 14))
        self.profile_menu.pack(fill="x", padx=8, pady=8)
        self._button(connection, "Load selected rig defaults", self._rig_defaults)
        self._entry(connection, "conveyor_port", "Conveyor ESP32 serial port", "")
        self._entry(connection, "servo_port", "Egg / servo ESP32 serial port", "")
        self._entry(connection, "light_port", "Light ESP32 port (three-board rig)", "")
        self.port_label = ctk.CTkLabel(connection, font=(FUTheme.FONT_FAMILY, 14), text="Refresh to list connected serial ports", wraplength=820, justify="left")
        self.port_label.pack(anchor="w", padx=8, pady=10)
        self._button(connection, "Refresh ports", lambda: self._job(lambda: "\n".join(f"{p.device}: {p.description}" for p in list_ports.comports()) or "No ports found", self._ports))
        self._button(connection, "Find controller ports", self._discover)
        self._button(connection, "Connect and identify boards", lambda: self._job(self.station.connect))
        ctk.CTkLabel(connection, font=(FUTheme.FONT_FAMILY, 14), text="Connect after applying the selected ports. Acknowledgement clears faults; it does not establish conveyor position.", wraplength=820).pack(anchor="w", padx=8, pady=12)

        camera = ctk.CTkScrollableFrame(self.sections.get("Camera"), height=200, fg_color="transparent")
        camera.pack(fill="both", expand=True)
        self._heading(camera, "Camera configuration", "Set the device and capture format here. Tune the image with Camera controls beside the live preview.")
        self.detected_cameras_label = ctk.CTkLabel(
            camera,
            font=(FUTheme.FONT_FAMILY, 13),
            text="Click Detect cameras to probe attached USB/integrated webcams.",
            wraplength=760,
            justify="left",
            text_color=FUTheme.TEXT_SECONDARY,
        )
        self.detected_cameras_label.pack(anchor="w", padx=8, pady=(0, 4))
        self.camera_picker = SelectField(
            camera,
            values=["Detect cameras first"],
            height=36,
            font=(FUTheme.FONT_FAMILY, 13),
            command=self._select_detected_camera,
        )
        self.camera_picker.pack(fill="x", padx=8, pady=(0, 4))
        self._button(camera, "Detect cameras", self._detect_cameras)
        camera_labels = {"index": "Camera index", "width": "Width (pixels)", "height": "Height (pixels)", "fps": "Requested FPS",
                         "auto_exposure": "Auto exposure (native driver value)", "autofocus": "Autofocus (0 off / 1 on)",
                         "auto_white_balance": "Auto white balance (0 off / 1 on)", "exposure": "Exposure (native driver units)",
                         "gain": "Gain", "focus": "Focus", "white_balance": "White balance temperature",
                         "brightness": "Brightness", "contrast": "Contrast", "saturation": "Saturation", "sharpness": "Sharpness"}
        for name in camera_labels:
            if name == "auto_exposure":
                self._heading(camera, "Driver defaults", "Optional native values. Blank fields leave the current driver value unchanged.")
            self._entry(camera, "camera." + name, camera_labels[name], "")
        ctk.CTkCheckBox(
            camera,
            font=(FUTheme.FONT_FAMILY, 14),
            text="Software low-light & tint stabilization (target p90=170)",
            variable=self.low_light_compensation,
        ).pack(anchor="w", padx=8, pady=(6, 4))
        ctk.CTkLabel(camera, font=(FUTheme.FONT_FAMILY, 14), text="Blank optional fields leave the driver unchanged. DirectShow uses 0 for manual exposure and 1 for automatic. Use Camera controls beside the preview for backend-aware On / Off choices; verify readback.", wraplength=760, justify="left").pack(anchor="w", padx=8, pady=10)
        ctk.CTkCheckBox(camera, font=(FUTheme.FONT_FAMILY, 14), text="Confirm camera device identity", variable=self.confirm_camera).pack(anchor="w", padx=8, pady=6)
        self._heading(camera, "Driver readback")
        self.report = ctk.CTkTextbox(camera, height=150, font=(FUTheme.FONT_FAMILY, 13),
            fg_color=FUTheme.BG_LIGHT, text_color=FUTheme.TEXT_SECONDARY, corner_radius=10)
        self.report.pack(fill="x", padx=8, pady=(8, 12))
        self.report.insert("1.0", "No camera property report yet. Apply settings to start idle preview and inspect readback.")
        self.report.configure(state="disabled")

        detection = ctk.CTkScrollableFrame(self.sections["Detection"], fg_color="transparent")
        detection.pack(fill="both", expand=True)
        self._heading(detection, "Classification thresholds", "Automatic sorting uses the station threshold. Uncertain results stop for manual review.")
        for name, label in (("confidence", "Detection confidence (0.01–0.99)"), ("iou", "NMS IoU (0.01–0.99)"),
                            ("sort_confidence", "Automatic-sort confidence (0.70–0.99)")):
            self._entry(detection, "detection." + name, label, "")
        ctk.CTkLabel(detection, font=(FUTheme.FONT_FAMILY, 14), text="Sorting requires three agreeing fresh frames over at least 300 ms, within two seconds. Low confidence or conflicting evidence holds the conveyor for review.", wraplength=800, justify="left").pack(anchor="w", padx=8, pady=20)

        calibration = ctk.CTkScrollableFrame(self.sections.get("Calibration"), fg_color="transparent")
        calibration.pack(fill="both", expand=True)
        self._heading(calibration, "Measured rig calibration", "Enter measured geometry and timing. Apply changes before validating the inspected setup.")
        labels = {"holder_steps": "Holder spacing (steps)", "sorter_steps": "Chamber to gate centre (steps)",
                  "gate_clearance_steps": "Gate approach / exit clearance (steps)", "direction": "Forward direction (-1 or 1)",
                  "speed_us": "STEP half-period (microseconds)", "ir_offset_steps": "IR trigger to stopped capture (steps)",
                  "position_tolerance_steps": "Chamber arrival tolerance (steps)", "settle_ms": "Capture settling time (ms)",
                  "passage_ms": "Gate passage wait (ms)", "neutral_angle": "Neutral servo angle", "fertile_angle": "Fertile angle",
                  "infertile_angle": "Infertile angle", "hold_ms": "Result display hold (ms)",
                  "buffer_drain": "Fresh capture buffer drain (frames)", "jam_timeout_s": "Egg search timeout (seconds)"}
        for name, label in labels.items():
            self._entry(calibration, "calibration." + name, label, "")
        self._heading(calibration, "Unified reject sweep",
                      "0 starts at gate centre; increase lead to start earlier (negative starts after). Half of duration centers the sweep on the egg.")
        self._entry(calibration, "calibration.reject_lead_ms", "Reject sweep lead before gate centre (ms)", "")
        self._entry(calibration, "calibration.reject_sweep_ms", "Reject sweep duration (ms)", "")
        maintenance = ctk.CTkScrollableFrame(self.sections["Maintenance"], fg_color="transparent")
        maintenance.pack(fill="both", expand=True)
        self._heading(maintenance, "Hardware maintenance", "These commands can move the rig or switch the lamp. Empty the conveyor and inspect the path first. Position and passage remain estimated.")
        self._button(maintenance, "Acknowledge inspected board faults", self._acknowledge)
        self._heading(maintenance, "Conveyor alignment")
        self.jog = self._entry(maintenance, "_jog", "Manual jog steps (signed, at most 100000)", "100")
        self._button(maintenance, "Jog conveyor", self._jog)
        self._button(maintenance, "Set aligned position as software home", lambda: self._job(lambda: self.station.command("CONVEYOR", "SETHOME")))
        self._heading(maintenance, "Sorting gate")
        for label, text in (("Test fertile route", "SORT:FERTILE"), ("Test infertile route", "SORT:INFERTILE"), ("Return servo to neutral", "RESET")):
            self._button(maintenance, label, lambda text=text: self._job(lambda: self.station.command("SERVO", text)))
        self._heading(maintenance, "Candling lamp and pause")
        for label, text in (("Test candling lamp ON", "LIGHT_ON"), ("Turn candling lamp OFF", "LIGHT_OFF")):
            self._button(maintenance, label, lambda text=text: self._job(lambda: self.station.command("LIGHT_CONTROLLER", text)))
        self._button(maintenance, "Release hardware pause for alignment", lambda: self._job(lambda: self.station.command("SERVO", "RESUME")))
        self._button(maintenance, "Hold hardware pause", lambda: self._job(lambda: self.station.command("SERVO", "PAUSE")))
        ctk.CTkLabel(calibration, font=(FUTheme.FONT_FAMILY, 14), text="Clear downstream eggs and bench-test stopping, gate directions and spacing. Three-board routing uses measured gate entry / exit positions; the old IR offset and passage wait apply only to the two-board rig. Release hardware pause deliberately before an unloaded alignment jog.", wraplength=760, justify="left").pack(anchor="w", padx=8, pady=8)
        ctk.CTkCheckBox(calibration, font=(FUTheme.FONT_FAMILY, 14), text="Rig inspected and calibration verified",
                        variable=self.inspected).pack(anchor="w", padx=8, pady=14)
        self._button(calibration, "Load calibration and validate inspected setup", self._validate)

        developer = ctk.CTkScrollableFrame(self.sections["Developer"], fg_color="transparent")
        developer.pack(fill="both", expand=True)
        self._heading(
            developer,
            "Developer & server configuration",
            "Switch the central backend URL, API key override, or device ID at runtime for local dev, staging, or server migration.",
        )
        ctk.CTkCheckBox(
            developer,
            font=(FUTheme.FONT_FAMILY, 14),
            text="Enable developer server override (persist across restarts)",
            variable=self.dev_mode,
        ).pack(anchor="w", padx=8, pady=(4, 10))
        self._entry(developer, "server.api_base_url", "Backend API URL (http:// or https://)", "")
        self._entry(developer, "server.api_key", "Edge API key override (blank = use .env)", "")
        self._entry(developer, "server.device_id", "Station device ID override (blank = default)", "")
        sync = getattr(app, "sync_worker", None)
        active_url = getattr(sync, "api_base_url", None) or os.getenv("API_BASE_URL", "http://localhost:8000")
        has_key = bool(getattr(sync, "api_key", "") or os.getenv("API_KEY", ""))
        self.server_status_label = ctk.CTkLabel(
            developer,
            font=(FUTheme.FONT_FAMILY, 13),
            text=f"Active sync server: {active_url} (API key: {'configured' if has_key else 'MISSING'})",
            text_color=FUTheme.TEXT_MUTED if has_key else FUTheme.REJECT_RED_TEXT,
            wraplength=760,
            justify="left",
        )
        self.server_status_label.pack(anchor="w", padx=8, pady=(8, 8))
        dev_actions = ctk.CTkFrame(developer, fg_color="transparent")
        dev_actions.pack(fill="x", padx=2, pady=(4, 8))
        self._button(dev_actions, "Use localhost:8000 preset", self._use_local_dev_server, side="left")
        self._button(dev_actions, "Reset to .env default", self._reset_env_server, side="left")
        self._button(developer, "Test server connection", self._test_server_connection)
        self._button(developer, "Apply & save server config", self._apply_server_only)

        actions = ctk.CTkFrame(self, fg_color="transparent")
        self.actions = actions
        actions.pack(fill="x", padx=24, pady=(6, 18))
        for label, command in (("Apply for this run", lambda: self._apply(False)), ("Save defaults", lambda: self._apply(True)),
                               ("Load saved", self._restore)):
            self._button(actions, label, command, side="left")
        self.stop_button = ctk.CTkButton(actions, text="STOP", fg_color=FUTheme.REJECT_RED,
            hover_color=FUTheme.REJECT_RED_HOVER, command=self.station.halt, width=76, height=44,
            corner_radius=8, border_width=0)
        self.stop_button.pack(side="right", padx=4)
        enable_button_keyboard(self.stop_button)
        self.done_button = ctk.CTkButton(actions, text="Done", width=76, height=44,
            fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT,
            font=(FUTheme.FONT_FAMILY, 13, "bold"),
            text_color=FUTheme.TEXT_PRIMARY, corner_radius=8, border_width=0,
            command=self._close)
        self.done_button.pack(side="right", padx=4)
        enable_button_keyboard(self.done_button)
        self._show_section("Connections")
        self._fill(self.station.settings)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._wrapped_labels = []
        def collect(parent):
            for child in parent.winfo_children():
                if isinstance(child, ctk.CTkLabel) and child.cget("wraplength"):
                    self._wrapped_labels.append(child)
                collect(child)
        collect(self)
        self.bind("<Configure>", self._fit_text)
        self._fit_text()

    def _heading(self, parent, title, detail=""):
        ctk.CTkLabel(parent, text=title, anchor="w", font=(FUTheme.FONT_FAMILY, 16, "bold"),
            text_color=FUTheme.TEXT_PRIMARY).pack(fill="x", padx=8, pady=(16, 4))
        if detail:
            ctk.CTkLabel(parent, text=detail, anchor="w", justify="left", wraplength=550,
                font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_MUTED).pack(fill="x", padx=8, pady=(0, 12))

    def _show_section(self, name):
        for title, frame in self.sections.items():
            frame.grid_forget()
            selected = title == name
            self.section_buttons[title].configure(
                fg_color=FUTheme.PANEL_LIGHT if selected else "transparent",
                text_color=FUTheme.BRAND_TEXT if selected else FUTheme.TEXT_SECONDARY,
                font=(FUTheme.FONT_FAMILY, 13, "bold" if selected else "normal"))
        self.sections[name].grid(row=0, column=0, sticky="nsew")
        self.active_section = name

    def _fit_text(self, event=None):
        if event is not None and event.widget is not self:
            return
        width = max(240, self.winfo_width() - 112)
        if width == getattr(self, "_text_width", None):
            return
        self._text_width = width
        field_rows = {entry.master for entry in self.entries.values()}
        for label in self._wrapped_labels:
            available = max(180, self.winfo_width() - 440) if label.master in field_rows else max(240, self.winfo_width() - 330)
            label.configure(wraplength=min(300, available) if label.master in field_rows else available)

    def _entry(self, parent, key, label, value):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=4)
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(row, text=label, anchor="w", justify="left", wraplength=300,
                     font=(FUTheme.FONT_FAMILY, 14), text_color=FUTheme.TEXT_PRIMARY).grid(row=0, column=0, sticky="w", padx=(0, 16))
        entry = ctk.CTkEntry(row, height=36, width=250 if key.startswith("server.") else 150, font=(FUTheme.FONT_FAMILY, 14),
                            fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                            corner_radius=8, border_width=0,
                            text_color=FUTheme.TEXT_PRIMARY)
        entry.grid(row=0, column=1, sticky="e", padx=(0, 8))
        entry.bind("<FocusIn>", lambda _: reveal_in_scroll_frame(entry), add="+")
        entry.insert(0, value)
        self.entries[key] = entry
        return entry

    def _button(self, parent, label, command, side=None):
        primary = label == "Apply for this run"
        action_bar = label in {"Apply for this run", "Save defaults", "Load saved"}
        button = ctk.CTkButton(parent, text=label, command=command, height=44 if action_bar else 36,
                              width=max(96, len(label) * 7 + 20),
                              font=(FUTheme.FONT_FAMILY, 13, "bold"),
                              fg_color=FUTheme.PRIMARY_MAROON if primary else FUTheme.PANEL_LIGHT_ALT,
                              hover_color=FUTheme.HOVER_MAROON if primary else FUTheme.PANEL_ACCENT,
                              corner_radius=8, border_width=0,
                              text_color=FUTheme.TEXT_WHITE if primary else FUTheme.TEXT_PRIMARY,
                              text_color_disabled=FUTheme.TEXT_DISABLED_ON_ACCENT if primary else FUTheme.TEXT_MUTED)
        button.pack(side=side or "top", anchor="w", padx=5, pady=4)
        enable_button_keyboard(button)
        self.buttons.append(button)
        return button

    def _fill(self, settings):
        values = settings.snapshot()
        self.profile.set(next(label for label, value in self.PROFILES.items() if value == settings.rig_profile))
        self.dev_mode.set(bool(values.get("server", {}).get("dev_mode", False)))
        self.low_light_compensation.set(bool(values.get("camera", {}).get("low_light_compensation", True)))
        for key, entry in self.entries.items():
            if key.startswith("_"):
                continue
            parts = key.split(".")
            value = values[parts[0]][parts[1]] if len(parts) == 2 else values[key]
            entry.delete(0, "end")
            entry.insert(0, "" if value is None else str(value))

    def _values(self):
        values = self.station.settings.snapshot()
        values["rig_profile"] = self.PROFILES[self.profile.get()]
        values.setdefault("server", {})
        values["server"]["dev_mode"] = bool(self.dev_mode.get())
        values.setdefault("camera", {})
        values["camera"]["low_light_compensation"] = bool(self.low_light_compensation.get())
        for key, entry in self.entries.items():
            if key.startswith("_"):
                continue
            text = entry.get().strip()
            if "." not in key:
                values[key] = text
                continue
            group, name = key.split(".")
            if group == "detection":
                value = float(text)
            elif group == "server":
                value = text
            elif group == "camera" and name not in {"index", "width", "height", "fps"}:
                value = float(text) if text else None
            else:
                value = int(text)
            values[group][name] = value
        return EdgeSettings.from_dict(values)

    def _job(self, work, success=None):
        if self.pending:
            return
        self.pending = True
        self.profile_menu.configure(state="disabled")
        for button in self.buttons:
            button.configure(state="disabled")
        for entry in self.entries.values():
            entry.configure(state="disabled")
        self.notice.configure(text="Working…")
        def finish(value, failed=False):
            self.pending = False
            if not self.winfo_exists():
                return
            self.profile_menu.configure(state="normal")
            for button in self.buttons:
                button.configure(state="normal")
            for entry in self.entries.values():
                entry.configure(state="normal")
            self.notice.configure(text=("Failed: " if failed else "") + str(value))
            if success and not failed:
                success(value)
        try:
            self.app._jobs.submit(work, lambda value: finish(value), lambda error: finish(error, True))
        except Exception as exc:
            finish(str(exc), True)

    def _apply(self, save):
        try:
            settings = self._values()
            confirm = self.confirm_camera.get()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        self.app._diagnostic_view = None
        def applied(report):
            self._fill(self.station.settings)
            self._sync_server_target(self.station.settings.server)
            self.confirm_camera.set(False)
            self.report.configure(state="normal")
            self.report.delete("1.0", "end")
            self.report.insert("1.0", "\n".join(f"{name}: requested {v['requested']}, readback {v['actual']} — {v['status']}" for name, v in report["properties"].items()))
            self.report.configure(state="disabled")
            self.notice.configure(text="Defaults saved." if save else "Applied for this run. Revalidate calibration before sorting.")
        self._job(lambda: self.station.apply(settings, save, confirm), applied)

    def _sync_server_target(self, server_cfg):
        sync = getattr(self.app, "sync_worker", None)
        if server_cfg.dev_mode:
            target_url = server_cfg.api_base_url
            target_key = server_cfg.api_key or os.getenv("API_KEY", "")
            target_dev = server_cfg.device_id or None
        else:
            target_url = os.getenv("API_BASE_URL", "http://localhost:8000")
            target_key = os.getenv("API_KEY", "")
            target_dev = os.getenv("DEVICE_ID") or None
        if sync is not None and hasattr(sync, "configure_server"):
            sync.configure_server(target_url, target_key, device_id=target_dev)
        if target_dev and hasattr(self.app, "device_id"):
            self.app.device_id = target_dev
        if hasattr(self, "server_status_label"):
            mode_label = "Developer override active" if server_cfg.dev_mode else "Using .env default"
            key_label = "API key configured" if target_key else "API key MISSING"
            self.server_status_label.configure(
                text=f"Active sync server ({mode_label} · {key_label}): {target_url}",
                text_color=FUTheme.TEXT_MUTED if target_key else FUTheme.REJECT_RED_TEXT,
            )

    def _use_local_dev_server(self):
        self.dev_mode.set(True)
        self.entries["server.api_base_url"].delete(0, "end")
        self.entries["server.api_base_url"].insert(0, "http://localhost:8000")
        self.notice.configure(text="Local dev preset loaded (http://localhost:8000). Click Apply & save server config.")

    def _reset_env_server(self):
        self.dev_mode.set(False)
        env_url = os.getenv("API_BASE_URL", "http://localhost:8000")
        self.entries["server.api_base_url"].delete(0, "end")
        self.entries["server.api_base_url"].insert(0, env_url)
        self.entries["server.api_key"].delete(0, "end")
        self.entries["server.device_id"].delete(0, "end")
        self.notice.configure(text=f"Reset form to .env default ({env_url}). Click Apply & save server config to switch back.")

    def _test_server_connection(self):
        try:
            settings = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        url = settings.server.api_base_url
        effective_key = settings.server.api_key or os.getenv("API_KEY", "")
        def check():
            health = BackgroundSyncWorker.probe_server_health(url)
            if not health.get("ok"):
                return health, None
            return health, BackgroundSyncWorker.probe_operator_auth(url, effective_key)
        def probed(result):
            health, auth = result
            if not health.get("ok"):
                if health.get("status_code") is not None:
                    msg = f"Server responded HTTP {health['status_code']}: {health['url']}"
                else:
                    msg = f"Unreachable ({health.get('error', 'connection failed')}): {health['url']}"
            elif auth and not auth.get("ok"):
                msg = f"Server reachable (HTTP {health['status_code']} · {health['latency_ms']} ms), but operator/batch auth failed: {auth.get('error')}"
            else:
                msg = f"Server & API key ready (HTTP {health['status_code']} · {health['latency_ms']} ms): {health['url']}"
            self.server_status_label.configure(text=msg)
            self.notice.configure(text=msg)
        self._job(check, probed)

    def _apply_server_only(self):
        try:
            settings = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        env_url = os.getenv("API_BASE_URL", "http://localhost:8000").strip().rstrip("/")
        if not settings.server.dev_mode and (
            settings.server.api_base_url != env_url
            or bool(settings.server.api_key)
            or bool(settings.server.device_id)
        ):
            settings.server.dev_mode = True
            self.dev_mode.set(True)
        def work():
            saved = self.station.apply_server_settings(settings.server, save=True)
            self._sync_server_target_values(saved)
            sync = getattr(self.app, "sync_worker", None)
            batches_error = None
            ops_error = None
            if sync is not None:
                try:
                    sync.fetch_active_batches()
                    batches_error = getattr(sync, "last_batch_fetch_error", None)
                except Exception as exc:
                    batches_error = str(exc)
                try:
                    sync.fetch_operators()
                except Exception as exc:
                    ops_error = str(exc)
            return saved, batches_error, ops_error
        def applied(outcome):
            server_cfg, batches_error, ops_error = outcome
            self._sync_server_target(server_cfg)
            if hasattr(self.app, "refresh_registered_operators"):
                self.app.refresh_registered_operators()
            target_desc = server_cfg.api_base_url if server_cfg.dev_mode else ".env default"
            if batches_error or ops_error:
                details = " | ".join(x for x in (batches_error, ops_error) if x)
                self.notice.configure(text=f"Saved server ({target_desc}), but sync check reported: {details}")
            else:
                self.notice.configure(
                    text=f"Server saved ({target_desc}); staff and active batches refreshed. Hardware calibration preserved."
                )
        self._job(work, applied)

    def _sync_server_target_values(self, server_cfg):
        sync = getattr(self.app, "sync_worker", None)
        if server_cfg.dev_mode:
            target_url = server_cfg.api_base_url
            target_key = server_cfg.api_key or os.getenv("API_KEY", "")
            target_dev = server_cfg.device_id or None
        else:
            target_url = os.getenv("API_BASE_URL", "http://localhost:8000")
            target_key = os.getenv("API_KEY", "")
            target_dev = os.getenv("DEVICE_ID") or None
        if sync is not None and hasattr(sync, "configure_server"):
            sync.configure_server(target_url, target_key, device_id=target_dev)

    def _restore(self):
        self._job(self.station.store.load, lambda value: (self._fill(value), self.notice.configure(text="Saved defaults loaded into the form. Apply to use them.")))

    def _ports(self, value):
        self.port_label.configure(text=value)

    def _detect_cameras(self):
        def show(cameras):
            if not cameras:
                self.camera_picker.configure(values=["No cameras detected"])
                self.camera_picker.set("No cameras detected")
                self.detected_cameras_label.configure(text="No active camera devices responded.")
                return
            options = [f"Index {c['index']} ({c['backend']}, {c['width']}x{c['height']})" for c in cameras]
            self.camera_picker.configure(values=options)
            self.camera_picker.set(options[0])
            self.detected_cameras_label.configure(text=f"Found {len(cameras)} camera(s). Selecting updates Camera index; check Confirm camera device identity before applying.")
        self._job(lambda: discover_cameras(8), show)

    def _select_detected_camera(self, label):
        if not label.startswith("Index "):
            return
        idx_str = label.split()[1]
        entry = self.entries.get("camera.index")
        if entry is not None:
            entry.delete(0, "end")
            entry.insert(0, idx_str)
            self.confirm_camera.set(True)

    def _rig_defaults(self):
        prof = self.PROFILES[self.profile.get()]
        if prof == "unified_v4":
            settings = EdgeSettings.unified_board()
        elif prof == "three_v3":
            settings = EdgeSettings.three_board()
        else:
            settings = EdgeSettings()
        self._fill(settings)
        self.notice.configure(text="Rig defaults loaded into the form. Select ports and confirm the camera, then Apply. Physical calibration is still required.")

    def _discover(self):
        prof = self.PROFILES[self.profile.get()]
        if prof == "unified_v4":
            def found_unified(port):
                self.entries["conveyor_port"].delete(0, "end")
                self.entries["conveyor_port"].insert(0, port)
                self.notice.configure(text=f"Unified ESP32 controller identified on {port}. Apply and Connect.")
            self._job(self.station.discover, found_unified)
            return
        if prof != "three_v3":
            self.notice.configure(text="Select the single-board or three-board rig before discovery.")
            return
        def found(ports):
            for key, role in (("conveyor_port", "CONVEYOR"), ("servo_port", "EGG_CONTROLLER"), ("light_port", "LIGHT_CONTROLLER")):
                self.entries[key].delete(0, "end")
                self.entries[key].insert(0, ports[role])
            self.notice.configure(text="Three roles identified. Apply these ports, then Connect and inspect the rig.")
        self._job(self.station.discover, found)

    def _acknowledge(self):
        def work():
            links = self.station.board_links()
            if not links:
                raise RuntimeError("Connect and inspect the rig first")
            for link in links:
                self.station.command(link.role, "ACK_FAULT")
            return "Faults acknowledged. Align the next holder and establish software home."
        self._job(work)

    def _jog(self):
        try:
            steps = int(self.jog.get())
            if steps == 0 or abs(steps) > 100000:
                raise ValueError("Jog must be nonzero and within ±100000 steps")
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        self._job(lambda: self.station.command("CONVEYOR", f"JOG:{steps}", max(5, abs(steps) * .01 + 2)))

    def _validate(self):
        inspected = self.inspected.get()
        self._job(lambda: self.station.validate_calibration(inspected))

    def _close(self):
        if self.pending:
            self.notice.configure(text="Wait for the current operation or use STOP.")
            return
        self.destroy()
