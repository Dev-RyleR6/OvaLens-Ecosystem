"""Idle camera tuning alongside the main preview, using background requests."""
import math
import sys
import threading
from dataclasses import replace
import customtkinter as ctk
from .select_field import SelectField

from ..core.camera_controls import (AUTO_CONTROLS, NUMERIC_CONTROLS, MANUAL_PAIRS,
                                    auto_balance_candling_exposure, auto_calibrate_focus,
                                    camera_values, exposure_modes, mode_label, slider_span,
                                    validate_slider_ranges)
from .theme import FUTheme


class CameraControlsPanel(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.right_panel, fg_color=FUTheme.PANEL_LIGHT, corner_radius=12,
                         border_width=1, border_color=FUTheme.BORDER)
        self.app = app
        self.pending = False
        self._live_after = None
        self._live_busy = False
        self._live_dirty = False
        self._live_last = None
        self._live_delay = 150
        self.entries, self.modes, self.readbacks, self.controls = {}, {}, {}, []
        self._control_groups = {}
        self.sliders, self.range_fields = {}, {}
        self.slider_ranges = {}
        self.alignment_ready = False
        self.alignment_cancel = threading.Event()
        self.base = app.station.settings.camera
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 4))
        self.done = ctk.CTkButton(header, text="Done", width=66, height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0, command=self.close, text_color_disabled=FUTheme.TEXT_MUTED)
        self.done.pack(side="right")
        ctk.CTkLabel(header, text="Camera controls", font=(FUTheme.FONT_FAMILY, 20, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(self, text="Live preview. Save to remember changes.\nBlank fields keep the current setting.", height=18,
            wraplength=340, justify="left", anchor="w", font=(FUTheme.FONT_FAMILY, 13),
            text_color=FUTheme.TEXT_SECONDARY).pack(fill="x", padx=18, pady=(0, 8))
        actions = self.camera_actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=18, pady=(4, 10))
        actions.grid_columnconfigure((0, 1), weight=1)
        for column, (label, save) in enumerate((("Apply now", False), ("Save as default", True))):
            button = ctk.CTkButton(actions, text=label, height=36, width=148,
                font=(FUTheme.FONT_FAMILY, 13, "bold"),
                fg_color=FUTheme.PRIMARY_MAROON if not save else FUTheme.PANEL_LIGHT_ALT,
                text_color=FUTheme.TEXT_WHITE if not save else FUTheme.TEXT_PRIMARY,
                hover_color=FUTheme.HOVER_MAROON if not save else FUTheme.PANEL_ACCENT,
                corner_radius=10, border_width=0,
                command=lambda save=save: self.apply(save),
                text_color_disabled=FUTheme.TEXT_MUTED if save else FUTheme.TEXT_DISABLED_ON_ACCENT)
            button.grid(row=0, column=column, padx=3, pady=4, sticky="ew")
            self.controls.append(button)
        restore = ctk.CTkButton(actions, text="Load saved settings", height=36,
            font=(FUTheme.FONT_FAMILY, 13, "bold"), fg_color=FUTheme.PANEL_LIGHT_ALT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0, command=self.restore, text_color_disabled=FUTheme.TEXT_MUTED)
        restore.grid(row=1, column=0, columnspan=2, sticky="ew", padx=3, pady=4)
        self.controls.append(restore)
        self.notice = ctk.CTkLabel(self, text="Changes update the preview automatically.", height=18,
            font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_SECONDARY,
            wraplength=340, justify="left", anchor="w")
        self.notice.pack(side="bottom", fill="x", padx=20, pady=6)
        self.section = ctk.CTkSegmentedButton(self, values=["Camera", "Cradle"],
            font=(FUTheme.FONT_FAMILY, 13), command=self._section,
            selected_color=FUTheme.SELECTION_BG, selected_hover_color=FUTheme.SELECTION_HOVER, text_color=FUTheme.TEXT_PRIMARY,
            unselected_color=FUTheme.PANEL_LIGHT_ALT, unselected_hover_color=FUTheme.PANEL_ACCENT,
            fg_color=FUTheme.PANEL_LIGHT_ALT)
        self.section.pack(fill="x", padx=18, pady=(0, 4))
        self.section.set("Camera")
        self.controls.append(self.section)
        body = self.camera_body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        lighting_box = ctk.CTkFrame(body, fg_color=FUTheme.PANEL_LIGHT_ALT, corner_radius=8)
        lighting_box.pack(fill="x", padx=6, pady=(6, 4))
        ctk.CTkLabel(lighting_box, text="Candling lighting & focus", font=(FUTheme.FONT_FAMILY, 13, "bold"),
                     text_color=FUTheme.TEXT_PRIMARY, anchor="w").pack(fill="x", padx=10, pady=(8, 2))
        self.lighting_status = ctk.CTkLabel(
            lighting_box, text="Place an egg with the lamp on, then balance exposure or auto focus.",
            wraplength=310, justify="left", anchor="w", font=(FUTheme.FONT_FAMILY, 12),
            text_color=FUTheme.TEXT_SECONDARY)
        self.lighting_status.pack(fill="x", padx=10, pady=(0, 6))
        lighting_btns = ctk.CTkFrame(lighting_box, fg_color="transparent")
        lighting_btns.pack(fill="x", padx=10, pady=(0, 8))
        lighting_btns.grid_columnconfigure((0, 1), weight=1)
        self.check_lighting_btn = ctk.CTkButton(lighting_btns, text="Check lighting", height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"), fg_color=FUTheme.PANEL_LIGHT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            text_color_disabled=FUTheme.TEXT_MUTED, command=self.check_lighting)
        self.check_lighting_btn.grid(row=0, column=0, padx=(0, 3), pady=(0, 4), sticky="ew")
        self.auto_preset_btn = ctk.CTkButton(lighting_btns, text="Candling preset", height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"), fg_color=FUTheme.PANEL_LIGHT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            text_color_disabled=FUTheme.TEXT_MUTED, command=self.apply_candling_preset)
        self.auto_preset_btn.grid(row=0, column=1, padx=(3, 0), pady=(0, 4), sticky="ew")
        self.balance_exposure_btn = ctk.CTkButton(lighting_btns, text="Auto exposure", height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"), fg_color=FUTheme.PANEL_LIGHT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            text_color_disabled=FUTheme.TEXT_MUTED, command=self.balance_exposure)
        self.balance_exposure_btn.grid(row=1, column=0, padx=(0, 3), sticky="ew")
        self.auto_focus_btn = ctk.CTkButton(lighting_btns, text="Auto focus", height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"), fg_color=FUTheme.PANEL_LIGHT, text_color=FUTheme.TEXT_PRIMARY,
            hover_color=FUTheme.PANEL_ACCENT, corner_radius=8, border_width=0,
            text_color_disabled=FUTheme.TEXT_MUTED, command=self.auto_focus)
        self.auto_focus_btn.grid(row=1, column=1, padx=(3, 0), sticky="ew")
        self.low_light_var = ctk.BooleanVar(master=self, value=bool(getattr(self.base, "low_light_compensation", True)))
        self.low_light_toggle = ctk.CTkCheckBox(
            lighting_box,
            text="Low-light & tint stabilization",
            variable=self.low_light_var,
            font=(FUTheme.FONT_FAMILY, 12),
            text_color=FUTheme.TEXT_PRIMARY,
            command=self._queue_live,
        )
        self.low_light_toggle.pack(anchor="w", padx=10, pady=(0, 8))
        self.controls.extend((self.check_lighting_btn, self.auto_preset_btn, self.balance_exposure_btn, self.auto_focus_btn, self.low_light_toggle))
        order = ("autofocus", "focus", "auto_exposure", "exposure", "gain",
                 "auto_white_balance", "white_balance", "brightness", "contrast",
                 "saturation", "sharpness")
        for name in order:
            row = self._row(body, name, (AUTO_CONTROLS | NUMERIC_CONTROLS)[name])
            if name in AUTO_CONTROLS:
                control = SelectField(row, values=['Unchanged', 'On', 'Off', 'Saved value'], width=140, height=36, font=(FUTheme.FONT_FAMILY, 13), command=self._mode_changed)
                self.modes[name] = control
            else:
                control = ctk.CTkEntry(row, width=92, height=36, font=(FUTheme.FONT_FAMILY, 13),
                    fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL,
                    corner_radius=8, border_width=0, text_color=FUTheme.TEXT_PRIMARY, placeholder_text="")
                self.entries[name] = control
                self._slider(row.master, row, name)
                control.bind("<KeyRelease>", lambda _, name=name: self._entry_changed(name))
                control.bind("<FocusOut>", lambda _, name=name: self._entry_changed(name))
            control.pack(side="right")
            self.controls.append(control)
        ctk.CTkLabel(body, text="Sliders and automatic modes update the preview live. Typed values apply after a short pause. Range edits the tuning span, not camera-reported limits. Turn automatic mode Off to tune its manual value.",
            wraplength=320, justify="left", font=(FUTheme.FONT_FAMILY, 13),
            text_color=FUTheme.TEXT_MUTED).pack(fill="x", padx=6, pady=10)
        self._build_cradle()
        self.fill(self.base)
        self._live_last = replace(self.base, slider_ranges=dict(self.slider_ranges))
        self.show_report(getattr(app.camera, "property_report", {}))
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    def _slider(self, group, row, name):
        button = ctk.CTkButton(row, text="Range", width=56, height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT, text_color=FUTheme.TEXT_PRIMARY,
            corner_radius=8, border_width=0,
            command=lambda: self._toggle_range(name), text_color_disabled=FUTheme.TEXT_MUTED)
        button.pack(side="right", padx=4)
        slider = ctk.CTkSlider(group, from_=0, to=255, number_of_steps=255,
            progress_color=FUTheme.BRAND_TEXT, button_color=FUTheme.TEXT_PRIMARY,
            command=lambda value: self._slider_changed(name, value))
        slider.pack(fill="x", pady=(6, 2), before=self.readbacks[name])
        editor = ctk.CTkFrame(group, fg_color="transparent")
        fields = []
        for label in ("Min", "Max"):
            ctk.CTkLabel(editor, text=label, width=28, font=(FUTheme.FONT_FAMILY, 13)).pack(side="left")
            field = ctk.CTkEntry(editor, width=75, height=36, corner_radius=8, border_width=0,
                fg_color=FUTheme.INPUT_BG, border_color=FUTheme.BORDER_CONTROL, text_color=FUTheme.TEXT_PRIMARY)
            field.pack(side="left", padx=(0, 5))
            fields.append(field)
        set_button = ctk.CTkButton(editor, text="Set", width=48, height=36,
            font=(FUTheme.FONT_FAMILY, 12, "bold"),
            fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT, text_color=FUTheme.TEXT_PRIMARY,
            corner_radius=8, border_width=0, command=lambda: self._set_range(name), text_color_disabled=FUTheme.TEXT_MUTED)
        set_button.pack(side="left")
        self.sliders[name] = slider
        self.range_fields[name] = (editor, *fields)
        self.controls.extend((button, slider, *fields, set_button))

    def _toggle_range(self, name):
        editor = self.range_fields[name][0]
        if editor.winfo_manager():
            editor.pack_forget()
        else:
            editor.pack(fill="x", pady=4)

    def _set_range(self, name):
        try:
            _, low, high = self.range_fields[name]
            span = [float(low.get()), float(high.get())]
            validate_slider_ranges({name: span})
        except ValueError:
            self.notice.configure(text="Slider range needs a finite minimum smaller than its maximum.")
            return
        self.slider_ranges[name] = span
        self._configure_slider(name, expand=False)
        self.notice.configure(text="Slider span updated. Camera limits still depend on the driver.")

    def _configure_slider(self, name, expand=True):
        try:
            value = float(self.entries[name].get())
        except ValueError:
            value = None
        if value is not None and not math.isfinite(value):
            return
        identity = getattr(self.app.camera, "identity", "") or self.base.identity
        try:
            low, high = slider_span(name, identity, value if expand else None, self.slider_ranges)
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        count = max(1, min(10000, round(high - low))) if high - low >= 1 else 1000
        self.sliders[name].configure(from_=low, to=high, number_of_steps=count)
        if value is None:
            actual = getattr(self.app.camera, "property_report", {}).get(name, {}).get("actual")
            value = actual if type(actual) in (int, float) and math.isfinite(actual) else low
        self.sliders[name].set(max(low, min(high, value)))
        for field, number in zip(self.range_fields[name][1:], (low, high)):
            field.delete(0, "end")
            field.insert(0, f"{number:g}")

    def _slider_changed(self, name, value):
        entry = self.entries[name]
        if self.pending or entry.cget("state") == "disabled":
            return
        entry.delete(0, "end")
        entry.insert(0, f"{value:.6g}")
        self._queue_live()

    def _entry_changed(self, name):
        if not self.pending:
            self._configure_slider(name)
            self._queue_live(delay=350, trailing=True)

    def _mode_changed(self, _):
        self._manual_states()
        self._queue_live()

    def _values(self):
        camera = camera_values(self.base, {k: e.get() for k, e in self.entries.items()},
                               {k: m.get() for k, m in self.modes.items()}, self._exposure_modes())
        camera.slider_ranges = {k: list(v) for k, v in self.slider_ranges.items()}
        camera.low_light_compensation = bool(self.low_light_var.get())
        return camera

    def _cancel_live(self):
        if self._live_after is not None:
            self.after_cancel(self._live_after)
            self._live_after = None
        self._live_dirty = False

    def _queue_live(self, delay=150, trailing=False):
        if self.pending or self.app._closing or self.section.get() != "Camera":
            return
        self._live_dirty = True
        self._live_delay = delay
        if self._live_busy:
            return  # One in-flight request; the next one reads only the newest form.
        if self._live_after is not None:
            if not trailing:
                return
            self.after_cancel(self._live_after)
        self._live_after = self.after(delay, self._flush_live)

    def _flush_live(self):
        self._live_after = None
        if self.pending or self._live_busy or self.app._closing or not self.winfo_exists():
            return
        if not self._live_dirty or self.section.get() != "Camera" or not self.app._camera_tuning_allowed():
            self._live_dirty = False
            return
        self._live_dirty = False
        try:
            camera = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        if camera == self._live_last:
            return
        self._live_busy = True
        self.app._diagnostic_view = None
        self.app.setup_inspected.set(False)
        self.notice.configure(text="Updating live preview...")
        def finished(report, failed=False):
            self._live_busy = False
            if self.app._closing or not self.winfo_exists():
                return
            if not failed:
                self._live_last = camera
                self.base = self.app.station.settings.camera
            if self.pending or self.section.get() != "Camera":
                return  # An explicit action already supersedes the live request.
            if failed:
                self._cancel_live()
                self.notice.configure(text="Live update failed: " + str(report) + "; adjust a value or use Apply now to retry.")
            else:
                self.show_report(report["properties"])
                self.notice.configure(text="Live preview updated. Save to remember.")
                if self._live_dirty:
                    self._queue_live(delay=self._live_delay)
        try:
            self.app._jobs.submit(lambda: self.app.station.apply_camera_controls(camera, live_preview=True),
                finished, lambda error: finished(error, True))
        except Exception as exc:
            finished(str(exc), True)

    def _section(self, name):
        if name != "Camera":
            self._cancel_live()
        self.camera_body.pack_forget()
        self.cradle_body.pack_forget()
        self.camera_actions.pack_forget()
        if name == "Camera":
            self.camera_actions.pack(side="bottom", fill="x", padx=18, pady=(4, 10), before=self.notice)
            self.camera_body.pack(fill="both", expand=True, padx=12, pady=4)
        else:
            self.cradle_body.pack(fill="both", expand=True, padx=12, pady=4)

    def _build_cradle(self):
        body = self.cradle_body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.path_clear = ctk.BooleanVar(value=False)
        check = ctk.CTkCheckBox(body, text="Path clear; hands away from mechanism", variable=self.path_clear,
            font=(FUTheme.FONT_FAMILY, 13), command=self._alignment_states,
            fg_color=FUTheme.PRIMARY_MAROON, hover_color=FUTheme.HOVER_MAROON)
        check.pack(fill="x", pady=(6, 10))
        self.connect_alignment = ctk.CTkButton(body, text="Connect for alignment", height=44,
            fg_color=FUTheme.PRIMARY_MAROON, hover_color=FUTheme.HOVER_MAROON,
            corner_radius=10, border_width=0,
            command=self._prepare_alignment)
        self.connect_alignment.pack(fill="x", pady=4)
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=8)
        ctk.CTkLabel(row, text="Steps per click", font=(FUTheme.FONT_FAMILY, 13)).pack(side="left")
        self.jog_steps = SelectField(row, values=['10', '25', '50', '100', '250', '500', '1000'], width=96, height=36)
        self.jog_steps.set("25")
        self.jog_steps.pack(side="right")
        jogs = ctk.CTkFrame(body, fg_color="transparent")
        jogs.pack(fill="x", pady=4)
        jogs.grid_columnconfigure((0, 1), weight=1)
        self.jog_buttons = []
        for col, (label, direction) in enumerate((("Backward", -1), ("Forward", 1))):
            button = ctk.CTkButton(jogs, text=label, width=136, height=36,
                font=(FUTheme.FONT_FAMILY, 13, "bold"),
                fg_color=FUTheme.PANEL_LIGHT_ALT, hover_color=FUTheme.PANEL_ACCENT, text_color=FUTheme.TEXT_PRIMARY,
                corner_radius=8, border_width=0,
                command=lambda direction=direction: self._jog(direction), text_color_disabled=FUTheme.TEXT_MUTED)
            button.grid(row=0, column=col, sticky="ew", padx=3)
            self.jog_buttons.append(button)
        ctk.CTkLabel(body, text="Connect opens the saved COM ports, acknowledges startup/STOP faults, holds the conveyor and turns the lamp on. Each click makes one slow move, then holds again. The IR sensor can stop it early. Done turns the lamp off; re-inspect before sorting. STOP [R] cancels movement.",
            wraplength=320, justify="left", font=(FUTheme.FONT_FAMILY, 13),
            text_color=FUTheme.TEXT_SECONDARY).pack(fill="x", pady=10)
        self.controls.extend((check, self.connect_alignment, self.jog_steps, *self.jog_buttons))
        self._alignment_states()

    def _alignment_states(self):
        allowed = not self.pending and self.path_clear.get()
        self.connect_alignment.configure(state="normal" if allowed else "disabled")
        for button in self.jog_buttons:
            button.configure(state="normal" if allowed and self.alignment_ready else "disabled")

    def _prepare_alignment(self):
        if self.pending or not self.app._camera_tuning_allowed() or not self.path_clear.get():
            return
        self.alignment_ready = False
        self.alignment_cancel = cancel = threading.Event()
        self.app.setup_inspected.set(False)
        def ready(message):
            self.alignment_ready = not cancel.is_set() and self.app.station._camera_alignment_boards is not None
            self.notice.configure(text=message if self.alignment_ready else "Alignment stopped. Inspect and reconnect.")
        self._job(lambda: self.app.station.prepare_camera_alignment(True, cancel=cancel), ready,
                  "Connecting for alignment...")

    def _jog(self, direction):
        if self.pending or not self.alignment_ready or not self.path_clear.get() or not self.app._camera_tuning_allowed():
            return
        steps = direction * int(self.jog_steps.get()) * self.app.station.settings.calibration.direction
        self.app.setup_inspected.set(False)
        self.app._diagnostic_view = None
        cancel = self.alignment_cancel
        self._job(lambda: self.app.station.jog_camera_cradle(steps, cancel=cancel),
                  lambda message: self.notice.configure(text=message if not cancel.is_set() else
                      "Alignment stopped. Inspect and reconnect."), "Moving cradle; STOP [R] is available...")

    def cancel_alignment(self):
        self._cancel_live()
        self.alignment_cancel.set()
        self.alignment_ready = False
        self.path_clear.set(False)
        self._alignment_states()

    def _row(self, parent, name, label):
        pairs = {"autofocus": "focus", "auto_exposure": "exposure", "auto_white_balance": "white_balance"}
        key = pairs.get(name, name)
        paired = key in pairs.values()
        group = self._control_groups.get(key)
        if group is None:
            group = ctk.CTkFrame(parent, fg_color=FUTheme.PANEL_LIGHT_ALT if paired else "transparent", corner_radius=8)
            group.pack(fill="x", padx=6, pady=(12, 0))
            self._control_groups[key] = group
        row = ctk.CTkFrame(group, fg_color="transparent")
        row.pack(fill="x", padx=8 if paired else 0, pady=(6, 0))
        ctk.CTkLabel(row, text=label, height=22, font=(FUTheme.FONT_FAMILY, 13),
                     text_color=FUTheme.TEXT_PRIMARY, anchor="w").pack(side="left")
        readback = ctk.CTkLabel(group, text="Driver: not checked", wraplength=315, height=18,
            justify="left", anchor="w", font=(FUTheme.FONT_FAMILY, 13), text_color=FUTheme.TEXT_MUTED)
        readback.pack(fill="x", padx=8 if paired else 0, pady=(2, 6))
        self.readbacks[name] = readback
        return row

    def _exposure_modes(self):
        return getattr(self.app.camera, "exposure_modes", None) or exposure_modes(
            getattr(self.app.camera, "identity", "") or self.base.identity)

    def fill(self, camera):
        self.base = camera
        self.slider_ranges = {k: list(v) for k, v in camera.slider_ranges.items()}
        if hasattr(self, "low_light_var"):
            self.low_light_var.set(bool(getattr(camera, "low_light_compensation", True)))
        for name, entry in self.entries.items():
            entry.configure(state="normal")
            entry.delete(0, "end")
            value = getattr(camera, name)
            entry.insert(0, "" if value is None else str(value))
            self._configure_slider(name)
        for name, menu in self.modes.items():
            values = self._exposure_modes() if name == "auto_exposure" else {"On": 1.0, "Off": 0.0}
            menu.set(mode_label(getattr(camera, name), values))
        self._manual_states()

    def _manual_states(self):
        for auto, manual in MANUAL_PAIRS.items():
            state = "disabled" if self.pending or self.modes[auto].get() == "On" else "normal"
            self.entries[manual].configure(state=state)
            self.sliders[manual].configure(state=state)

    def show_report(self, report):
        for name, label in self.readbacks.items():
            if name not in report:
                continue
            item = report[name]
            actual = "unavailable" if item["actual"] is None else str(item["actual"])
            label.configure(text=f"Driver: {actual}; {item['status']}")

    def _job(self, work, success, message="Applying camera settings..."):
        if self.pending or self.app._closing:
            return
        self._cancel_live()
        self.pending = True
        for control in [self.done, *self.controls]:
            control.configure(state="disabled")
        self.notice.configure(text=message)
        def finish(value, failed=False):
            self.pending = False
            if self.app._closing or not self.winfo_exists():
                return
            for control in [self.done, *self.controls]:
                control.configure(state="normal")
            if failed:
                if self.alignment_cancel.is_set() or "alignment" in message.lower() or "cradle" in message.lower():
                    self.alignment_ready = False
                self.notice.configure(text="Operation failed: " + str(value))
            else:
                success(value)
            if not self.winfo_exists():
                return
            self._manual_states()
            self._alignment_states()
        try:
            self.app._jobs.submit(work, lambda value: finish(value), lambda error: finish(error, True))
        except Exception as exc:
            finish(str(exc), True)

    def apply(self, save=False):
        if self.pending or not self.app._camera_tuning_allowed():
            return
        try:
            camera = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        self.app._diagnostic_view = None
        self.app.setup_inspected.set(False)
        def applied(report):
            self._live_last = camera
            self.fill(self.app.station.settings.camera)
            self.show_report(report["properties"])
            self.notice.configure(text="Defaults saved. Inspect driver readback." if save else
                                  "Applied. Inspect readback; Save to remember.")
            self.app._log("[CAMERA] " + ("Defaults saved." if save else "Preview settings applied."))
        self._job(lambda: self.app.station.apply_camera_controls(camera, save=save), applied)

    def restore(self):
        self._job(self.app.station.store.load, lambda settings: (
            self.fill(settings.camera), self.notice.configure(text="Saved values loaded. Apply to preview to use them.")))

    def _show_lighting_result(self, diag):
        status = diag.get("status", "UNAVAILABLE")
        color = (FUTheme.FERTILE_GREEN_TEXT if status == "OPTIMAL"
                 else FUTheme.INFERTILE_AMBER_TEXT if status in {"OVEREXPOSED", "LOW_ILLUMINATION"}
                 else FUTheme.TEXT_SECONDARY)
        self.lighting_status.configure(text=diag.get("message", "No lighting data."), text_color=color)

    def check_lighting(self):
        if self.pending or not self.app._camera_tuning_allowed():
            return
        self._job(self.app.camera.calibrate_optical_tunnel, self._show_lighting_result,
                  "Measuring candling aperture luminance...")

    def apply_candling_preset(self):
        if self.pending or not self.app._camera_tuning_allowed():
            return
        try:
            current = self._values()
        except ValueError:
            current = self.base
        ae_off = self._exposure_modes().get("Off")
        identity = getattr(self.app.camera, "identity", "") or current.identity
        dshow = identity.upper().endswith(":DSHOW") or (not identity and sys.platform == "win32")
        preset = replace(
            current,
            auto_exposure=ae_off,
            exposure=-5.0 if dshow else None,
            gain=28.0,
            autofocus=0.0,
            focus=255.0,
            auto_white_balance=1.0,
            white_balance=None,
            brightness=None,
            contrast=None,
            saturation=None,
            sharpness=None,
            low_light_compensation=True,
        )
        self.app._diagnostic_view = None
        self.app.setup_inspected.set(False)
        def done(report):
            applied_cam = self.app.station.settings.camera
            self._live_last = applied_cam
            self.fill(applied_cam)
            if isinstance(report, dict) and "properties" in report:
                self.show_report(report["properties"])
            self.notice.configure(text="Candling exposure preset & stabilizer active. Save as default to remember.")
            self.app._log("[CAMERA] Candling preset applied (AE Off, Exp -5, Gain 28, Focus 255, Stabilizer On).")
        self._job(lambda: self.app.station.apply_camera_controls(preset, live_preview=True),
                  done, "Applying candling exposure preset...")

    def balance_exposure(self):
        if self.pending or not self.app._camera_tuning_allowed():
            return
        try:
            current = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        modes = self._exposure_modes()
        self.app._diagnostic_view = None
        self.app.setup_inspected.set(False)
        def work():
            return auto_balance_candling_exposure(
                self.app.camera,
                lambda cam: self.app.station.apply_camera_controls(cam, live_preview=True),
                current, modes)
        def done(outcome):
            candidate, diag, report = outcome
            self._live_last = candidate
            self.fill(candidate)
            if isinstance(report, dict) and "properties" in report:
                self.show_report(report["properties"])
            self._show_lighting_result(diag)
            self.notice.configure(text="Exposure balanced for preview. Click Save as default to remember.")
            self.app._log(f"[CAMERA] Auto-balanced exposure ({diag.get('status', 'UNKNOWN')}).")
        self._job(work, done, "Balancing exposure to prevent highlight clipping...")

    def auto_focus(self):
        if self.pending or not self.app._camera_tuning_allowed():
            return
        try:
            current = self._values()
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        self.app._diagnostic_view = None
        self.app.setup_inspected.set(False)
        def work():
            return auto_calibrate_focus(
                self.app.camera,
                lambda cam: self.app.station.apply_camera_controls(cam, live_preview=True),
                current)
        def done(outcome):
            candidate, metrics, report = outcome
            self._live_last = candidate
            self.fill(candidate)
            if isinstance(report, dict) and "properties" in report:
                self.show_report(report["properties"])
            ok = metrics.get("status") == "OK"
            self.lighting_status.configure(
                text=metrics.get("message", "Focus check complete."),
                text_color=FUTheme.FERTILE_GREEN_TEXT if ok else FUTheme.INFERTILE_AMBER_TEXT)
            self.notice.configure(
                text="Sharp focus locked for preview. Click Save as default to remember." if ok
                else metrics.get("message", "Could not lock manual focus."))
            self.app._log(f"[CAMERA] {metrics.get('message', 'Focus calibration complete.')}")
        self._job(work, done, "Sweeping focus positions to lock sharpest egg detail...")

    def close(self):
        if self.pending:
            return
        dirty = self._live_dirty
        self._cancel_live()
        if dirty:
            try:
                camera = self._values()
            except ValueError:
                camera = None  # Leave the last valid applied values on an incomplete edit.
        else:
            camera = None
        self.alignment_ready = False
        if self._live_busy or camera is not None or self.app.station._camera_alignment_boards is not None:
            def finish():
                if camera is not None:
                    self.app.station.apply_camera_controls(camera, live_preview=True)
                self.app.station.finish_camera_alignment()
            self._job(finish, lambda _: self._destroy(), "Finishing camera preview and holding conveyor...")
            return
        self._destroy()

    def _destroy(self):
        self._cancel_live()
        self.app._camera_panel = None
        self.destroy()
        self.app._set_session_active_state(False)
