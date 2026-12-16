"""Registered staff attribution and explicit, cancellable preparation entry."""
import queue
import customtkinter as ctk
from .theme import FUTheme as T, fit_caption
from .desktop_style import finish_dialog_layout
from ..core.batches import assess_batch_availability


class GuidedSetupFlow:
    def _apply_operator_state(self, state):
        if not isinstance(state, dict) or self.current_session_id or self._closing:
            return
        selected = next((r for r in state["operators"] if r["user_id"] == state["selected_id"]), None)
        self.operator_id = selected["user_id"] if selected else None
        self.operator_name = selected["full_name"] if selected else "Choose operator"
        if hasattr(self, "operator_label"):
            self.operator_label.configure(text=fit_caption("Operator: " + self.operator_name,
                self._operator_caption_font.measure, 240))
        self._operator_roster_loaded = bool(state.get("downloaded_at"))
        self._set_session_active_state(self.is_session_active)

    def refresh_registered_operators(self):
        if self._closing or getattr(self, "_operator_refresh_busy", False):
            return
        self._operator_refresh_busy = True
        def done(state=None, error=None):
            self._operator_refresh_busy = False
            if self._closing:
                return
            self._operator_roster_error = error
            if state is not None:
                self._apply_operator_state(state)
            window = getattr(self, "_batch_setup_window", None)
            if window is not None and window.winfo_exists():
                if state is not None:
                    window.refresh_operators(state)
                window.operator_status.configure(text="Roster refresh failed. Cached staff remain available. Check the backend connection and station API key."
                                                  if error else "Registered staff refreshed. Available offline.")
        try:
            self._jobs.submit(self.sync_worker.fetch_operators, done,
                              lambda error: done(error="Roster refresh failed. Cached staff remain available. " + str(error)))
        except (AttributeError, queue.Full, RuntimeError) as exc:
            done(error="Roster refresh failed. Cached staff remain available. " + str(exc))

    def open_preparation_confirmation(self):
        if self._closing or self._stopping or self.current_session_id or self.grab_current() is not None:
            return
        if not self._batch_record_ready or not self.operator_id:
            self.open_batch_setup_dialog()
            return
        if self.station.settings.rig_profile == "dual_v2":
            self.setup_notice.configure(text="Prepare the saved two-board profile in Settings, then Start sorting.")
            return
        dialog = ctk.CTkToplevel(self)
        self._preparation_window = dialog
        dialog.title("Prepare station")
        height = min(560, self.winfo_screenheight() - 80)
        dialog.geometry(f"680x{height}")
        dialog.transient(self)
        dialog.grab_set()
        dialog.configure(fg_color=T.BG_LIGHT)
        self._center_window(dialog, 680, height)
        actions = ctk.CTkFrame(dialog, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=40, pady=(12, 24))
        body = ctk.CTkScrollableFrame(dialog, fg_color=T.PANEL_LIGHT, corner_radius=12)
        body.pack(fill="both", expand=True, padx=20, pady=20)
        ctk.CTkLabel(body, text="Inspect the empty station", font=(T.FONT_FAMILY, 20, "bold"),
                     text_color=T.TEXT_PRIMARY).pack(anchor="w", padx=20, pady=(20, 8))
        ctk.CTkLabel(body, text=f"{self.current_batch_code}\nOperator: {self.operator_name}\nRun target: {self.target_egg_count:,} scans",
                     wraplength=460, justify="left", anchor="w", text_color=T.TEXT_PRIMARY).pack(fill="x", padx=20)
        availability = assess_batch_availability(getattr(self, "_current_batch_meta", {}) or None)
        if getattr(self, "_batch_override_required", False) and availability["unavailable"]:
            ctk.CTkLabel(
                body,
                text=f"Batch unavailable by default: {availability['warning']}",
                wraplength=460, justify="left", anchor="w",
                text_color=T.REJECT_RED_TEXT, font=(T.FONT_FAMILY, 12, "bold"),
            ).pack(fill="x", padx=20, pady=(6, 0))
        ctk.CTkLabel(body, text="Connection may reset controllers and position the gate. Keep the belt empty. Sorting starts only after a separate Start sorting action.",
                     wraplength=460, justify="left", text_color=T.TEXT_SECONDARY).pack(fill="x", padx=20, pady=12)
        inspected = ctk.BooleanVar(master=dialog, value=False)
        check = ctk.CTkCheckBox(body, text="Conveyor empty and aligned; gate checked", variable=inspected,
                              text_color=T.TEXT_PRIMARY)
        check.pack(anchor="w", padx=20, pady=8)
        notice = ctk.CTkLabel(body, text="", text_color=T.REJECT_RED_TEXT)
        notice.pack(fill="x", padx=20)

        generation = self._operation_generation
        intent = object()
        self._preparation_intent = intent
        def cancel():
            if self._preparation_intent is intent:
                self._preparation_intent = None
            self._animate_modal_close(dialog)
        def confirm():
            if not inspected.get():
                notice.configure(text="Confirm the inspection before preparation.")
                return
            def proceed_prepare():
                button.configure(state="disabled")
                def prepare():
                    if self._closing or generation != self._operation_generation or self._preparation_intent is not intent:
                        return
                    self._preparation_intent = None
                    self.setup_inspected.set(True)
                    self.prepare_station()
                # CTk destruction flushes idle callbacks before releasing the grab.
                # A timer runs after destruction, so preparation sees no modal grab.
                self._animate_modal_close(dialog, on_close=lambda: self.after(0, prepare))
            if self._require_batch_override_if_needed(dialog, proceed_prepare):
                return
            proceed_prepare()
        cancel_button = ctk.CTkButton(actions, text="Cancel", width=96, height=44, fg_color=T.PANEL_LIGHT_ALT,
                                     font=(T.FONT_FAMILY, 13, "bold"),
                                     hover_color=T.PANEL_ACCENT, corner_radius=8, border_width=0,
                                     text_color=T.TEXT_PRIMARY, command=cancel, text_color_disabled=T.TEXT_MUTED)
        cancel_button.pack(side="left")
        button = ctk.CTkButton(actions, text="Prepare station", width=144, height=44, fg_color=T.PRIMARY_MAROON,
                              font=(T.FONT_FAMILY, 13, "bold"),
                              hover_color=T.HOVER_MAROON, corner_radius=8, border_width=0, command=confirm)
        button.pack(side="right")
        dialog.inspected, dialog.confirm_button, dialog.notice = inspected, button, notice
        dialog.cancel_button = cancel_button
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        finish_dialog_layout(dialog)

    def _require_batch_override_if_needed(self, parent_dialog, on_override):
        availability = assess_batch_availability(getattr(self, "_current_batch_meta", {}) or None)
        if (getattr(self, "_batch_override_required", False)
                and not getattr(self, "_batch_override_confirmed", False)
                and availability["unavailable"]):
            self._confirm_current_batch_override(parent_dialog, availability, on_override=on_override)
            return True
        return False

    def _confirm_current_batch_override(self, parent_dialog, availability, *, on_override):
        prompt = ctk.CTkToplevel(parent_dialog)
        self._current_override_dialog = prompt
        prompt.title("Current batch unavailable")
        prompt.geometry("540x320")
        prompt.configure(fg_color=T.BG_LIGHT)
        prompt.transient(parent_dialog)
        prompt.grab_set()
        self._center_window(prompt, 540, 320)

        card = ctk.CTkFrame(prompt, fg_color=T.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=T.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(
            card, text="Current batch is overdue or already done",
            font=(T.FONT_FAMILY, 16, "bold"), text_color=T.REJECT_RED_TEXT,
        ).pack(anchor="w", padx=18, pady=(18, 6))
        ctk.CTkLabel(
            card,
            text=f"{availability['warning']}\n\nChoose another batch or forcibly use this batch (override)?",
            wraplength=460, justify="left", anchor="w", text_color=T.TEXT_PRIMARY,
        ).pack(fill="x", padx=18, pady=(0, 16))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=18, pady=(0, 18))

        def change_batch():
            self._current_override_dialog = None
            prompt.destroy()
            self._preparation_intent = None
            if parent_dialog is self:
                self.after(0, self.open_batch_setup_dialog)
            else:
                self._animate_modal_close(parent_dialog, on_close=lambda: self.after(0, self.open_batch_setup_dialog))

        def force_override():
            self._current_override_dialog = None
            self._batch_override_confirmed = True
            self._batch_override_required = False
            prompt.destroy()
            if parent_dialog is not self and parent_dialog.winfo_exists():
                parent_dialog.grab_set()
            try:
                self._jobs.submit(
                    lambda: self.db.remember_batch_selection(
                        self.current_batch_id, self.operator_name, self.target_egg_count, force_override=True
                    ),
                    lambda _: None,
                    lambda _: None,
                )
            except Exception:
                pass
            on_override()

        prompt.protocol("WM_DELETE_WINDOW", change_batch)
        prompt.cancel_button = ctk.CTkButton(
            actions, text="Choose another batch", height=40, fg_color=T.PANEL_LIGHT_ALT,
            font=(T.FONT_FAMILY, 13, "bold"),
            hover_color=T.PANEL_ACCENT, corner_radius=8, border_width=0,
            text_color=T.TEXT_PRIMARY, command=change_batch,
        )
        prompt.cancel_button.pack(side="left")
        prompt.override_button = ctk.CTkButton(
            actions, text="Force use batch (Override)", height=44, fg_color=T.PRIMARY_MAROON,
            hover_color=T.HOVER_MAROON, corner_radius=10, border_width=0,
            text_color=T.TEXT_WHITE, font=(T.FONT_FAMILY, 13, "bold"),
            command=force_override,
        )
        prompt.override_button.pack(side="right")
