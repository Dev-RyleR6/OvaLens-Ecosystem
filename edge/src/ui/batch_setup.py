"""Offline-first batch setup. All storage/network work stays off the Tk thread."""
from datetime import datetime
import os
import queue
import threading
from uuid import uuid4

import customtkinter as ctk
from .select_field import SelectField

from .theme import FUTheme as T
from ..core.batches import BREEDS, FARM_TIMEZONE, assess_batch_availability, new_batch_record
from ..core.operator_flow import validate_batch_config


class BatchSetupWindow(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.records, self.selected_id = app, {}, app.current_batch_id
        self.continue_to_prepare = getattr(app, "_prepare_after_selection", False)
        app._prepare_after_selection = False
        self.busy, self.loaded = False, False
        self._overridden_batch_ids = set()
        self._override_dialog = None
        self._server_dialog = None
        self.draft_id = str(uuid4())
        self.title("Set up run")
        self.geometry("760x740")
        self.minsize(540, 500)
        self.configure(fg_color=T.BG_LIGHT)
        from .branding import apply_app_icon
        apply_app_icon(self)
        self.transient(app)
        self.grab_set()
        app._center_window(self, 760, 740)
        self.protocol("WM_DELETE_WINDOW", self.close)
        ctk.CTkLabel(self, text="Set up run", font=(T.FONT_FAMILY, 20, "bold"),
                     text_color=T.TEXT_PRIMARY).pack(anchor="w", padx=24, pady=(20, 4))
        ctk.CTkLabel(self, text="Save on this station. Registration and scans sync automatically.",
                     text_color=T.TEXT_MUTED, font=(T.FONT_FAMILY, 12)).pack(anchor="w", padx=24, pady=(0, 12))
        self.notice = ctk.CTkLabel(self, text="Loading saved batches…", text_color=T.TEXT_MUTED,
                                  wraplength=450, justify="left", anchor="w")
        self.notice.pack(fill="x", padx=24, pady=(0, 8))
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=24, pady=(12, 20))
        actions = ctk.CTkFrame(footer, fg_color="transparent")
        actions.pack(side="bottom", fill="x")
        self.cancel = ctk.CTkButton(actions, text="Cancel", width=96, height=44,
            fg_color=T.PANEL_LIGHT_ALT, hover_color=T.PANEL_ACCENT,
            font=(T.FONT_FAMILY, 13, "bold"), corner_radius=8, border_width=0,
            command=self.close, text_color=T.TEXT_PRIMARY, text_color_disabled=T.TEXT_MUTED)
        self.cancel.pack(side="left")
        self.save = ctk.CTkButton(actions, text="Use batch", height=44, fg_color=T.PRIMARY_MAROON,
            hover_color=T.HOVER_MAROON, text_color=T.TEXT_WHITE, font=(T.FONT_FAMILY, 13, "bold"),
            corner_radius=8, border_width=0, command=self.apply, state="disabled")
        self.save.pack(side="right", fill="x", expand=True, padx=(12, 0))
        self.body = ctk.CTkScrollableFrame(self, fg_color=T.PANEL_LIGHT, corner_radius=12)
        self.body.pack(fill="both", expand=True, padx=16)
        self.operator_id = getattr(app, "operator_id", None)
        self.operator_records, self.operator_labels = {}, {}
        self.operator_area = ctk.CTkFrame(self.body, fg_color="transparent")
        self.operator_area.pack(fill="x", padx=8, pady=(16, 0))
        self.label(self.operator_area, "Registered operator", bold=True)
        self.operator_summary = ctk.CTkLabel(self.operator_area, text="Choose registered staff", anchor="w", justify="left",
            wraplength=450, font=(T.FONT_FAMILY, T.FONT_CAPTION), text_color=T.TEXT_MUTED)
        operator_actions = ctk.CTkFrame(self.operator_area, fg_color="transparent")
        operator_actions.pack(fill="x", pady=4)
        self.operator = SelectField(operator_actions, values=['Loading registered staff...'], command=self.choose_operator, height=44)
        self.operator.pack(side="left", fill="x", expand=True, padx=(0, 12), pady=4)
        self.operator_status = ctk.CTkLabel(self.operator_area, text="", wraplength=450,
                                           justify="left", text_color=T.TEXT_MUTED)
        self.operator_status.pack(fill="x", pady=(0, 4))
        ctk.CTkButton(operator_actions, text="Refresh staff", height=36, width=100, fg_color="transparent",
                     font=(T.FONT_FAMILY, 13, "bold"),
                     text_color=T.TEXT_SECONDARY, hover_color=T.PANEL_ACCENT,
                     corner_radius=8, border_width=0,
                     command=app.refresh_registered_operators).pack(side="right")
        self.server_btn = ctk.CTkButton(
            operator_actions, text="Server setup", height=36, width=100,
            font=(T.FONT_FAMILY, 13, "bold"),
            fg_color=T.PANEL_LIGHT_ALT, text_color=T.TEXT_PRIMARY,
            hover_color=T.PANEL_ACCENT, corner_radius=8, border_width=0,
            command=self.open_server_setup,
        )
        self.server_btn.pack(side="right", padx=(0, 6))
        self.mode = ctk.CTkSegmentedButton(self.body, values=["Choose batch", "Create batch"],
            selected_color=T.SELECTION_BG, selected_hover_color=T.SELECTION_HOVER,
            unselected_color=T.PANEL_LIGHT_ALT, text_color=T.TEXT_PRIMARY, command=self.change_mode)
        self.mode.pack(fill="x", padx=8, pady=(20, 12))
        self.mode.set("Choose batch")
        self.pick_frame = ctk.CTkFrame(self.body, fg_color="transparent")
        self.pick_frame.pack(fill="x", padx=8)
        self.label(self.pick_frame, "Find a saved batch", bold=True)
        self.search_text = ctk.StringVar(master=self, value="")
        self.search = ctk.CTkEntry(self.pick_frame, textvariable=self.search_text, height=44,
                                  corner_radius=8, border_width=0, fg_color=T.INPUT_BG, border_color=T.BORDER_CONTROL,
                                  text_color=T.TEXT_PRIMARY, placeholder_text_color=T.TEXT_MUTED,
                                  font=(T.FONT_FAMILY, 14),
                                  placeholder_text="Search batch code or incubator")
        self.search.pack(fill="x", pady=(2, 6))
        self.search_text.trace_add("write", lambda *_: self.populate_pick())
        self.pick = SelectField(self.pick_frame, values=['Loading saved batches…'], command=self.choose, height=44)
        self.pick.pack(fill="x", pady=(2, 6))
        self.summary = ctk.CTkLabel(self.pick_frame, text="", text_color=T.TEXT_MUTED,
                                   wraplength=450, justify="left", anchor="w")
        self.summary.pack(fill="x", pady=(0, 8))
        self.fields = ctk.CTkFrame(self.body, fg_color="transparent")
        self.code = ctk.CTkLabel(self.fields, text="", text_color=T.TEXT_PRIMARY, anchor="w")
        self.code.pack(fill="x", pady=(0, 8))
        self.label(self.fields, "Duck breed")
        self.breed = SelectField(self.fields, values=list(BREEDS.values()), command=lambda _: self.update_code(), height=44)
        self.breed.set(BREEDS.get(app.current_breed, BREEDS["KAYUMANGGI"]))
        self.breed.pack(fill="x", pady=(2, 8))
        self.incubator = self.entry(self.fields, "Incubator ID")
        self.set_date = self.entry(self.fields, "Incubation set date (YYYY-MM-DD)", "Date incubation began")
        self.original_count = self.entry(self.fields, "Original egg count", "Eggs originally placed into incubation")
        self.original_count.bind("<KeyRelease>", lambda _: self.update_target())
        self.common = ctk.CTkFrame(footer, fg_color="transparent")
        self.common.pack(fill="x", pady=(0, 12))
        self._quantity_custom = False
        self.target = ctk.CTkEntry(self.common, height=44, width=120, corner_radius=8, border_width=0,
                                  font=(T.FONT_FAMILY, 14),
                                  fg_color=T.INPUT_BG, border_color=T.BORDER_CONTROL, text_color=T.TEXT_PRIMARY)
        self.target.pack(side="bottom", fill="x", pady=(8, 0))
        ctk.CTkLabel(self.common, text="Eggs to scan this run", anchor="w",
            font=(T.FONT_FAMILY, 14, "bold"), text_color=T.TEXT_PRIMARY).pack(fill="x")
        self.target_summary = ctk.CTkLabel(self.common, text="Choose a batch first", anchor="w", justify="left",
            wraplength=380, font=(T.FONT_FAMILY, 13), text_color=T.TEXT_SECONDARY)
        self.target_summary.pack(fill="x")
        self.target.bind("<KeyRelease>", lambda _: self._quantity_edited())
        self.update_code()
        app._jobs.submit(lambda: (app.db.list_available_batches(), app.db.get_batch_preferences(), app.db.get_operator_state()),
                         self.initial, self.failed)

    @staticmethod
    def label(parent, text, bold=False):
        ctk.CTkLabel(parent, text=text, text_color=T.TEXT_PRIMARY,
                     font=(T.FONT_FAMILY, T.FONT_LABEL, "bold" if bold else "normal")).pack(anchor="w")

    def entry(self, parent, label, placeholder=""):
        self.label(parent, label)
        widget = ctk.CTkEntry(parent, fg_color=T.INPUT_BG, border_color=T.BORDER_CONTROL,
                            text_color=T.TEXT_PRIMARY, corner_radius=8, border_width=0,
                            font=(T.FONT_FAMILY, 14),
                            placeholder_text=placeholder, placeholder_text_color=T.TEXT_MUTED, height=44)
        widget.pack(fill="x", pady=(2, 8))
        return widget

    def initial(self, result):
        if not self.winfo_exists():
            return
        records, prefs, staff = result
        self.prefs = prefs
        self.refresh_operators(staff)
        self.incubator.insert(0, prefs.get("incubator_id", ""))
        if prefs.get("breed") in BREEDS:
            self.breed.set(BREEDS[prefs["breed"]])
        self.loaded = True
        self.refresh(records)
        if not records:
            self.mode.set("Create batch")
            self.change_mode("Create batch")
        self.save.configure(state="normal")
        self.notice.configure(text="Saved batches remain available offline.")
        self.app.refresh_registered_operators()
        # Remote refresh cannot delay the local form or its Save action.
        def remote():
            try:
                records = self.app.sync_worker.fetch_active_batches()
                err = getattr(self.app.sync_worker, "last_batch_fetch_error", None)
                def update_ui():
                    self.refresh(records)
                    if err and self.winfo_exists():
                        self.notice.configure(text=f"Batch refresh failed ({err}). Showing cached batches.")
                self.app._ui_events.put(update_ui)
            except Exception:
                pass
        threading.Thread(target=remote, daemon=True, name="OvaLens-BatchRefresh").start()

    def refresh(self, records):
        if not self.winfo_exists() or self.busy:
            return
        self.records = {row["batch_id"]: row for row in records}
        self.populate_pick()

    def populate_pick(self):
        query = self.search_text.get().strip().casefold()
        candidates = [row for row in self.records.values()
                      if (self.mode.get() != "Complete details" or row.get("needs_details"))
                      and (not query or query in (row["batch_code"] + " " + str(row.get("incubator_id", ""))).casefold())]
        self.labels = {r["batch_code"]: r["batch_id"] for r in candidates}
        self.pick.configure(values=list(self.labels) or ["No saved batches — choose New batch"])
        identities = set(self.labels.values())
        selected = self.selected_id if self.selected_id in identities else next(iter(self.labels.values()), None)
        if selected:
            self.selected_id = selected
            self.pick.set(next(label for label, identity in self.labels.items() if identity == selected))
            self.show_summary()
            self.update_target()
        else:
            self.pick.set("No saved batches — choose New batch")

    def choose(self, label):
        self.pick.set(label)
        selected = self.labels.get(label)
        if selected != self.selected_id:
            self._quantity_custom = False
        self.selected_id = selected
        self.show_summary()
        if self.records.get(self.selected_id, {}).get("needs_details"):
            self.mode.configure(values=["Choose batch", "Create batch", "Complete details"])
            self.mode.set("Complete details")
        elif self.mode.get() == "Complete details":
            self.mode.set("Choose batch")
        self.change_mode(self.mode.get())

    def refresh_operators(self, state):
        if not self.winfo_exists() or self.busy:
            return
        self.operator_records = {r["user_id"]: r for r in state["operators"]}
        self.operator_labels = {}
        for record in state["operators"]:
            name = record["full_name"]
            name = name if len(name) <= 35 else name[:32] + "..."
            label = f"{name} ({record['role']}) - {record['user_id'][:8]}"
            if label in self.operator_labels:
                previous = self.operator_labels.pop(label)
                self.operator_labels[label + " / " + previous] = previous
                label += " / " + record["user_id"]
            self.operator_labels[label] = record["user_id"]
        if self.operator_id is None:
            self.operator_id = state.get("selected_id")
        if self.operator_id not in self.operator_records:
            self.operator_id = None
        self.operator.configure(values=list(self.operator_labels) or ["No registered staff cached"])
        label = next((label for label, identity in self.operator_labels.items() if identity == self.operator_id), "Choose operator")
        self.operator.set(label)
        self.operator_summary.configure(text=self.operator_records[self.operator_id]["full_name"] if self.operator_id else "Choose registered staff")
        self._show_full_operator_name()
        self.operator_status.configure(text="Cached registered staff are available offline." if self.operator_records else
            "Connect once and Refresh staff. Register active staff in Dashboard > Users. Preview and settings remain available.")
        if not self.operator_id:
            self.change_operator()

    def change_operator(self):
        self.operator.focus_set()

    def choose_operator(self, label):
        self.operator_id = self.operator_labels.get(label)
        if self.operator_id:
            self.operator_summary.configure(text=self.operator_records[self.operator_id]["full_name"])
        self._show_full_operator_name()

    def _show_full_operator_name(self):
        name = self.operator_records.get(self.operator_id, {}).get("full_name", "")
        if len(name) > 35:
            self.operator_summary.pack(fill="x", before=self.operator_status, pady=(0, 4))
        else:
            self.operator_summary.pack_forget()

    def change_quantity(self):
        self._quantity_custom = True
        self.target.focus_set()

    def _quantity_edited(self):
        self._quantity_custom = True
        self.update_target()

    def update_target(self):
        row = self.records.get(self.selected_id, {})
        if not self._quantity_custom:
            try:
                count = min(100000, int(self.original_count.get() if self.mode.get() in {"Create batch", "Complete details"} else row.get("initial_egg_count", 0)))
            except ValueError:
                count = 0
            prefs = getattr(self, "prefs", {})
            if self.mode.get() == "Choose batch" and prefs.get("batch_id") == self.selected_id:
                count = prefs.get("egg_count", count)
            self.target.delete(0, "end")
            self.target.insert(0, str(count))
        self.target_summary.configure(text="Day 10 candling - up to 100,000 scans per run")

    def show_summary(self):
        row = self.records.get(self.selected_id, {})
        if row.get("needs_details"):
            message = "Older local batch: enter its real incubation details once. Existing scans keep their IDs."
        elif row:
            info = assess_batch_availability(row)
            status = "Synced" if row.get("synced_at") else "Saved locally · registration pending"
            set_day = datetime.fromisoformat(row["set_date"]).astimezone(FARM_TIMEZONE).strftime("%Y-%m-%d")
            day_text = f"Day {info['elapsed_days']} of 28" if info["elapsed_days"] is not None else "Unknown age"
            message = (
                f"{BREEDS[row['breed']]} · {row['incubator_id']} · {row['initial_egg_count']} original eggs\n"
                f"Set: {set_day} ({day_text}) · {info['progress_text']} · {status}"
            )
            if int(info.get("next_set_number") or 1) >= 2:
                message += f"\nReusing batch: next run will be labeled Set {info['next_set_number']} (prevents scan conflicts)."
            if info["unavailable"]:
                message += f"\nWARNING (Unavailable): {info['warning']}"
            elif info["day10_due"]:
                message += "\nDay 10 candling is due for this batch."
            if row.get("sync_error"):
                message += "\n" + row["sync_error"]
        else:
            message = "Choose Create batch to save the first incubation record."
        self.summary.configure(text=message)

    def change_mode(self, mode):
        if self.busy:
            return
        self.pick_frame.pack_forget()
        self.fields.pack_forget()
        if mode != "Create batch":
            self.pick_frame.pack(fill="x", padx=8)
        if mode != "Choose batch":
            self.fields.pack(fill="x", padx=8)
        self.save.configure(text="Create & use batch" if mode == "Create batch" else "Save details & use batch" if mode == "Complete details" else "Use batch")
        if self.continue_to_prepare:
            self.save.configure(text="Create batch & continue" if mode == "Create batch" else "Save details & continue" if mode == "Complete details" else "Continue to inspection")
        if mode != "Create batch":
            self.populate_pick()
        self.update_target()
        self.update_code()

    def update_code(self):
        if self.mode.get() == "Complete details":
            self.code.configure(text="Preserve code: " + self.records.get(self.selected_id, {}).get("batch_code", "Choose a batch above"))
        else:
            breed = next(key for key, label in BREEDS.items() if label == self.breed.get())
            self.code.configure(text=f"Code: BATCH-{datetime.now(FARM_TIMEZONE):%Y%m%d}-{breed[:3]}-{self.draft_id[:8].upper()}")

    def failed(self, message):
        if self.winfo_exists():
            self.busy = False
            self.save.configure(state="normal" if self.loaded else "disabled")
            self.cancel.configure(state="normal")
            self.mode.configure(state="normal")
            self.notice.configure(text=str(message), text_color=T.REJECT_RED_TEXT)

    def apply(self):
        if self.busy or not self.loaded:
            return
        mode = self.mode.get()
        row = self.records.get(self.selected_id)
        try:
            if not self.operator_id or self.operator_id not in self.operator_records:
                raise ValueError("Select a registered operator. Connect once and Refresh staff if none are cached.")
            selected_operator = self.operator_records[self.operator_id]
            if mode == "Choose batch":
                if not row or row.get("needs_details"):
                    self.mode.configure(values=["Choose batch", "Create batch", "Complete details"])
                    self.mode.set("Complete details")
                    self.change_mode("Complete details")
                    raise ValueError("Complete the selected batch's incubation details first.")
                record = row
            else:
                if mode == "Complete details" and (not row or not row.get("needs_details")):
                    raise ValueError("Choose an older batch that needs details. Saved batch details cannot be overwritten here.")
                breed = next(key for key, label in BREEDS.items() if label == self.breed.get())
                record = new_batch_record(breed, self.incubator.get(), self.original_count.get(), self.set_date.get(),
                    batch_id=row["batch_id"] if mode == "Complete details" else self.draft_id,
                    batch_code=row["batch_code"] if mode == "Complete details" else None)
            if not self._quantity_custom and mode != "Choose batch":
                self.target.delete(0, "end")
                self.target.insert(0, str(min(100000, record["initial_egg_count"])))
            batch_id, operator, target = validate_batch_config(record["batch_id"], selected_operator["full_name"], self.target.get(), "DAY_10")
            if target > record["initial_egg_count"]:
                raise ValueError("This run's scan target cannot exceed the original egg count.")
        except ValueError as exc:
            self.failed(str(exc))
            return

        force_override = False
        if mode == "Choose batch":
            availability = assess_batch_availability(record)
            if availability["unavailable"] and record["batch_id"] not in self._overridden_batch_ids:
                self._confirm_batch_override(record, availability)
                return
            force_override = record["batch_id"] in self._overridden_batch_ids

        self._commit_selection(mode, record, batch_id, operator, target, selected_operator, force_override=force_override)

    def _confirm_batch_override(self, record, availability):
        if self._override_dialog is not None and self._override_dialog.winfo_exists():
            self._override_dialog.lift()
            return
        dialog = ctk.CTkToplevel(self)
        self._override_dialog = dialog
        dialog.title("Batch unavailable")
        dialog.geometry("540x320")
        dialog.configure(fg_color=T.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self.app._center_window(dialog, 540, 320)

        card = ctk.CTkFrame(dialog, fg_color=T.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=T.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(
            card, text="Batch unavailable — Overdue or already done",
            font=(T.FONT_FAMILY, 16, "bold"), text_color=T.REJECT_RED_TEXT,
        ).pack(anchor="w", padx=18, pady=(18, 6))
        ctk.CTkLabel(
            card,
            text=f"{availability['warning']}\n\nDo you want to choose another batch or forcibly use this batch (override)?",
            wraplength=460, justify="left", anchor="w", text_color=T.TEXT_PRIMARY,
        ).pack(fill="x", padx=18, pady=(0, 16))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=18, pady=(0, 18))

        def cancel_override():
            self._override_dialog = None
            dialog.destroy()
            if self.winfo_exists():
                self.grab_set()
                self.notice.configure(text="Select a different active batch, or confirm override to force use.", text_color=T.TEXT_MUTED)

        def force_use():
            self._overridden_batch_ids.add(record["batch_id"])
            self._override_dialog = None
            dialog.destroy()
            if self.winfo_exists():
                self.grab_set()
                self.apply()

        dialog.protocol("WM_DELETE_WINDOW", cancel_override)
        dialog.cancel_button = ctk.CTkButton(
            actions, text="Choose another batch", height=44, fg_color=T.PANEL_LIGHT_ALT,
            hover_color=T.PANEL_ACCENT, corner_radius=8, border_width=0,
            font=(T.FONT_FAMILY, 13, "bold"),
            text_color=T.TEXT_PRIMARY, command=cancel_override,
        )
        dialog.cancel_button.pack(side="left")
        dialog.override_button = ctk.CTkButton(
            actions, text="Force use batch (Override)", height=44, fg_color=T.PRIMARY_MAROON,
            hover_color=T.HOVER_MAROON, corner_radius=8, border_width=0,
            text_color=T.TEXT_WHITE, font=(T.FONT_FAMILY, 13, "bold"),
            command=force_use,
        )
        dialog.override_button.pack(side="right")

    def _commit_selection(self, mode, record, batch_id, operator, target, selected_operator, *, force_override=False):
        self.busy = True
        generation = self.app._operation_generation
        self.save.configure(state="disabled", text="Saving locally…")
        self.cancel.configure(state="disabled")
        self.mode.configure(state="disabled")
        self.notice.configure(text="Saving batch and selection on this station…", text_color=T.TEXT_MUTED)
        def work():
            self.app.db.select_operator(selected_operator["user_id"])
            if mode != "Choose batch":
                self.app.db.save_local_batch(record, self.app.device_id, operator, selected_operator["user_id"])
            return self.app.db.remember_batch_selection(batch_id, operator, target, force_override=force_override)
        def saved(batch):
            if not self.winfo_exists():
                return
            self.busy = False
            if self.app._closing or generation != self.app._operation_generation:
                self.failed("Batch saved locally. Setup was stopped; select it when the station is idle.")
                return
            self.app._apply_batch_selection(batch, operator, target, force_override=force_override)
            self.app.operator_id = selected_operator["user_id"]
            self.app._set_session_active_state(False)
            if self.continue_to_prepare:
                self.app._animate_modal_close(self, on_close=self.app.open_preparation_confirmation)
            else:
                self.app._animate_modal_close(self)
        try:
            self.app._jobs.submit(work, saved, self.failed)
        except (queue.Full, RuntimeError) as exc:
            self.failed(str(exc))

    def open_server_setup(self):
        """Allow operators to configure backend URL, API key, and Device ID right inside Set up run."""
        if self.busy:
            return
        if self._server_dialog is not None and self._server_dialog.winfo_exists():
            self._server_dialog.focus_set()
            return
        from ..core.settings import EdgeSettings
        from ..sync.sync_worker import BackgroundSyncWorker

        dialog = ctk.CTkToplevel(self)
        self._server_dialog = dialog
        dialog.title("Configure backend server")
        dialog.geometry("540x480")
        dialog.configure(fg_color=T.BG_LIGHT)
        dialog.transient(self)
        dialog.grab_set()
        self.app._center_window(dialog, 540, 480)

        card = ctk.CTkFrame(dialog, fg_color=T.PANEL_LIGHT, corner_radius=12, border_width=1, border_color=T.BORDER)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            card, text="Backend server & credentials",
            font=(T.FONT_FAMILY, 16, "bold"), text_color=T.TEXT_PRIMARY,
        ).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            card,
            text="Point this Edge station to the central FastAPI backend on your network and set its API key.",
            wraplength=470, justify="left", anchor="w",
            font=(T.FONT_FAMILY, 12), text_color=T.TEXT_MUTED,
        ).pack(fill="x", padx=16, pady=(0, 10))

        station = getattr(self.app, "station", None)
        server_cfg = getattr(getattr(station, "settings", None), "server", None)
        sync = getattr(self.app, "sync_worker", None)
        initial_url = (
            getattr(server_cfg, "api_base_url", None)
            or getattr(sync, "api_base_url", None)
            or os.getenv("API_BASE_URL", "http://localhost:8000")
        )
        initial_key = (
            getattr(server_cfg, "api_key", None)
            or getattr(sync, "api_key", None)
            or os.getenv("API_KEY", "")
        )
        initial_dev = (
            getattr(server_cfg, "device_id", None)
            or getattr(sync, "device_id", None)
            or getattr(self.app, "device_id", "")
        )

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=16, pady=(0, 6))

        url_entry = self.entry(form, "Backend API URL (e.g. http://192.168.1.50:8000)", "http://localhost:8000")
        url_entry.insert(0, initial_url)

        key_entry = self.entry(form, "Station API key (X-API-Key)", "dev-api-key-123")
        key_entry.insert(0, initial_key)

        dev_entry = self.entry(form, "Device ID (optional)", "STATION-01-RP5")
        dev_entry.insert(0, initial_dev)

        status_label = ctk.CTkLabel(
            card, text="", wraplength=470, justify="left", anchor="w",
            font=(T.FONT_FAMILY, 12), text_color=T.TEXT_SECONDARY,
        )
        status_label.pack(fill="x", padx=16, pady=(4, 10))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=16, pady=(0, 14))

        def close_dialog():
            self._server_dialog = None
            if dialog.winfo_exists():
                dialog.destroy()
            if self.winfo_exists():
                self.grab_set()

        def read_payload():
            base = (station.settings.snapshot() if station and hasattr(station, "settings") else EdgeSettings().snapshot())
            base["server"] = {
                "api_base_url": url_entry.get().strip(),
                "api_key": key_entry.get().strip(),
                "device_id": dev_entry.get().strip(),
                "dev_mode": True,
            }
            validated = EdgeSettings.from_dict(base)
            return validated.server

        def test_conn():
            try:
                cfg = read_payload()
            except ValueError as exc:
                status_label.configure(text=str(exc), text_color=T.REJECT_RED_TEXT)
                return
            effective_key = cfg.api_key or os.getenv("API_KEY", "")
            status_label.configure(text="Testing backend health & API key...", text_color=T.TEXT_MUTED)
            def probe():
                h = BackgroundSyncWorker.probe_server_health(cfg.api_base_url)
                if not h.get("ok"):
                    return h, None
                return h, BackgroundSyncWorker.probe_operator_auth(cfg.api_base_url, effective_key)
            def done(res):
                if not dialog.winfo_exists():
                    return
                h, auth = res
                if not h.get("ok"):
                    msg = f"Unreachable: {h.get('error') or 'HTTP ' + str(h.get('status_code'))}"
                    status_label.configure(text=msg, text_color=T.REJECT_RED_TEXT)
                elif auth and not auth.get("ok"):
                    status_label.configure(
                        text=f"Connected (HTTP {h['status_code']}), but auth failed: {auth.get('error')}",
                        text_color=T.REJECT_RED_TEXT,
                    )
                else:
                    status_label.configure(
                        text=f"Connected & authorized ({h['latency_ms']} ms): {h['url']}",
                        text_color=T.FERTILE_GREEN_TEXT,
                    )
            self.app._jobs.submit(probe, done, lambda e: dialog.winfo_exists() and status_label.configure(text=str(e), text_color=T.REJECT_RED_TEXT))

        def save_and_refresh():
            try:
                cfg = read_payload()
            except ValueError as exc:
                status_label.configure(text=str(exc), text_color=T.REJECT_RED_TEXT)
                return
            status_label.configure(text="Saving configuration & fetching staff and batches...", text_color=T.TEXT_MUTED)
            dialog.save_btn.configure(state="disabled")
            def work():
                saved = cfg
                if station is not None and hasattr(station, "apply_server_settings"):
                    saved = station.apply_server_settings(cfg, save=True)
                effective_key = saved.api_key or os.getenv("API_KEY", "")
                if sync is not None and hasattr(sync, "configure_server"):
                    sync.configure_server(
                        saved.api_base_url,
                        effective_key,
                        device_id=saved.device_id or None,
                    )
                batches = sync.fetch_active_batches() if sync is not None else self.app.db.list_available_batches()
                batch_err = getattr(sync, "last_batch_fetch_error", None) if sync is not None else None
                op_state = None
                op_err = None
                if sync is not None:
                    try:
                        op_state = sync.fetch_operators()
                    except Exception as exc:
                        op_err = str(exc)
                return saved, batches, batch_err, op_state, op_err
            def applied(res):
                saved, batches, batch_err, op_state, op_err = res
                if saved.device_id:
                    self.app.device_id = saved.device_id
                if self.winfo_exists():
                    self.refresh(batches)
                    if op_state is not None:
                        self.app._apply_operator_state(op_state)
                        self.refresh_operators(op_state)
                        self.operator_status.configure(text="Registered staff refreshed.")
                    elif op_err:
                        self.operator_status.configure(text=f"Staff fetch failed: {op_err}")
                    if batch_err or op_err:
                        details = " | ".join(x for x in (batch_err, op_err) if x)
                        self.notice.configure(text=f"Saved server ({saved.api_base_url}), fetch warning: {details}")
                    else:
                        self.notice.configure(text=f"Connected to {saved.api_base_url}. Staff and active batches refreshed.")
                close_dialog()
            def failed(err):
                if dialog.winfo_exists():
                    dialog.save_btn.configure(state="normal")
                    status_label.configure(text=str(err), text_color=T.REJECT_RED_TEXT)
            self.app._jobs.submit(work, applied, failed)

        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.url_entry = url_entry
        dialog.key_entry = key_entry
        dialog.dev_entry = dev_entry
        dialog.test_btn = ctk.CTkButton(
            actions, text="Test", width=76, height=44,
            font=(T.FONT_FAMILY, 13, "bold"),
            fg_color=T.PANEL_LIGHT_ALT, hover_color=T.PANEL_ACCENT,
            corner_radius=8, border_width=0, text_color=T.TEXT_PRIMARY,
            command=test_conn,
        )
        dialog.test_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions, text="Cancel", width=84, height=44,
            font=(T.FONT_FAMILY, 13, "bold"),
            fg_color=T.PANEL_LIGHT_ALT, hover_color=T.PANEL_ACCENT,
            corner_radius=8, border_width=0, text_color=T.TEXT_PRIMARY,
            command=close_dialog,
        ).pack(side="left")
        dialog.save_btn = ctk.CTkButton(
            actions, text="Save & refresh", height=44,
            fg_color=T.PRIMARY_MAROON, hover_color=T.HOVER_MAROON,
            corner_radius=8, border_width=0,
            text_color=T.TEXT_WHITE, font=(T.FONT_FAMILY, 13, "bold"),
            command=save_and_refresh,
        )
        dialog.save_btn.pack(side="right", fill="x", expand=True, padx=(8, 0))

    def close(self):
        if not self.busy:
            self.app._animate_modal_close(self)
