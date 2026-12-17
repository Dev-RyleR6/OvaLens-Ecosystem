"""Sensor arrivals and position events for the three-board and unified rigs.

The gate is retained through the calibrated exit. The unified rig sweeps
infertile eggs aside during a continuous conveyor move.
"""
from dataclasses import asdict
import heapq
import math
import queue
import threading
import time
import uuid
from .capture_view import CaptureView
from .sorting_cycle import SortingCycle, Holder, ReviewRequired


def finite_evidence(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: finite_evidence(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite_evidence(item) for item in value]
    return value


class ThreeBoardCycle(SortingCycle):
    allow_empty_capture = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.review_frame = None
        self.pending_capture = None
        self._last_egg_seq = 0
        self._detected_events = set()
        self._gate_holder = None
        self._reject_gate_centre = None
        self._search_deadline = None
        self._pause_requested = threading.Event()
        self._resume_requested = threading.Event()
        self._pause_context = None

    @property
    def pause_requested(self):
        return self._pause_requested.is_set()

    @property
    def resume_requested(self):
        return self._resume_requested.is_set()

    def request_pause(self):
        """Ask the worker to pause at a completed motion/capture boundary."""
        if not self.active or self._stop.is_set() or self.status["state"] in {
                "COMPLETE", "RECOVERY_REQUIRED", "RESUMING"}:
            raise RuntimeError("Sorting is not available to pause")
        self._pause_requested.set()

    def resume(self):
        """Signal only; the worker verifies the held rig before releasing it."""
        if (not self.active or self._stop.is_set() or self.status["state"] != "PAUSED"
                or self._pause_context is None):
            raise RuntimeError("Sorting is not paused")
        self._resume_requested.set()

    def _check_paused(self):
        self._health()
        context = self._pause_context
        egg = self.boards.egg.snapshot().telemetry
        conveyor = self.boards.conveyor.snapshot().telemetry
        self._events()
        allowed_states = {context["state"]}
        if context["state"] == "CLEARING":
            allowed_states.add("WAITING")
        if (conveyor.get("POSITION") != context["position"] or conveyor.get("BUSY") != "0"
                or conveyor.get("PAUSED") != "1" or conveyor.get("REFERENCE_VALID") != "1"
                or egg.get("PAUSED") != "1" or egg.get("BUSY") != "0"
                or egg.get("EGG_SEQ") != context["egg_seq"] or self._detected_events
                or egg.get("SENSOR") != context["sensor"] or egg.get("ANGLE") != context["angle"]
                or egg.get("STATE") not in allowed_states
                or self.boards.light.snapshot().telemetry.get("LIGHT") != "0"
                or self.camera.settings_revision != context["camera_revision"]):
            raise RuntimeError("Paused rig changed; inspect eggs before recovery")

    def _pause_at_boundary(self, events):
        if not self.pause_requested:
            return 0.0
        if self.count >= self.target and not events:
            self._pause_requested.clear()
            return 0.0
        started = time.monotonic()
        self._state("PAUSING", "Holding conveyor; keeping this session open")
        self._checkpoint("PAUSING")
        before = self._command(self.boards.egg, "STATUS")
        reply = self._command(self.boards.egg, "PAUSE")
        if reply.get("PAUSED") != "1":
            raise RuntimeError("Egg controller did not confirm pause")
        deadline = time.monotonic() + 1
        while True:
            conveyor = self._command(self.boards.conveyor, "STATUS")
            if conveyor.get("PAUSED") == "1" and conveyor.get("BUSY") == "0":
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("Conveyor did not confirm pause")
            self._delay(.02)
        self._lamp_off()
        if (int(conveyor["POSITION"]) != self._origin + self.travel * self.settings.calibration.direction
                or int(reply["EGG_SEQ"]) != self._last_egg_seq):
            raise RuntimeError("Position or egg sequence changed while pausing")
        self._pause_context = {
            "position": conveyor["POSITION"], "egg_seq": reply["EGG_SEQ"],
            "sensor": reply["SENSOR"], "state": reply["STATE"], "angle": reply["ANGLE"],
            "camera_revision": self.camera.settings_revision, "was_paused": before.get("PAUSED") == "1",
            "events": list(events)}
        self.clear_capture_view()
        self._check_paused()
        # A visible Resume button always corresponds to a durable held checkpoint.
        self._checkpoint("PAUSED")
        self._state("PAUSED", "Scans saved; keep eggs in place and use Resume")
        while not self._resume_requested.wait(.05):
            self._check_paused()
        for link in self.boards.links:
            self._command(link, "STATUS")
        self._check_paused()
        self._state("RESUMING", "Checking held position before continuing")
        self._checkpoint("RESUMING")
        if not self._pause_context["was_paused"]:
            reply = self._command(self.boards.egg, "RESUME")
            if reply.get("PAUSED") != "0":
                raise RuntimeError("Egg controller did not confirm resume")
        # An egg already held for capture is released by the normal gate-first path.
        self._pause_context = None
        self._resume_requested.clear()
        self._pause_requested.clear()
        self._checkpoint("RESUMED")
        return time.monotonic() - started

    def _checkpoint(self, state):
        self.db.save_machine_state(self.device_id, finite_evidence({
            "state": state, "rig_profile": self.settings.rig_profile, "session_id": self.session_id,
            "batch_id": self.batch_id, "travel": self.travel, "count": self.count,
            "routed": self.routed, "egg_seq": self._last_egg_seq,
            "holders": [asdict(h) for h in self.holders], "pending_capture": self.pending_capture,
            "pause": self._pause_context, "gate_holder": self._gate_holder,
            "settings": self.settings.snapshot()}))

    def _health(self):
        if self._stop.is_set():
            raise RuntimeError("Operator stopped; inspect eggs before recovery")
        if self.boards.failure:
            raise RuntimeError(self.boards.failure)
        if self.camera.last_error or not self.camera.is_running or self.camera.snapshot(copy=False) is None:
            raise RuntimeError("Camera unavailable or stale; inspect before restarting")
        for link in self.boards.links:
            state = link.snapshot()
            if not state.connected or not state.identified or state.error or state.telemetry.get("FAULT") != "NONE":
                raise RuntimeError(f"{link.role} is unavailable or faulted")

    def _capture(self):
        k = self.settings.calibration
        self.clear_capture_view()
        self._capture_health(lit=False)
        self._state("LIGHTING", holder=self.count + 1)
        lamp = self._command(self.boards.light, "LIGHT_ON")
        if lamp.get("LIGHT") != "1":
            raise RuntimeError("Candling lamp did not confirm ON")
        self._state("STABILIZING", holder=self.count + 1)
        self._delay(k.settle_ms / 1000)
        after, revision = time.monotonic(), self.camera.settings_revision
        frame = self.camera.capture_fresh(k.buffer_drain, timeout=3)
        self._capture_health()
        if frame.settings_revision != revision:
            raise RuntimeError("Camera settings changed during capture")
        self.review_frame = frame.image
        self.pending_capture["image_path"] = self.db.save_scan_image(self.pending_capture["scan_id"], frame.image)
        view = CaptureView.create(frame, {})
        self.pending_capture["frame"] = view.identity()
        with self._view_lock:
            if self._stop.is_set():
                raise RuntimeError("Operator stopped during capture")
            self.capture_view = view
        self._checkpoint("CAPTURED")
        self._state("CLASSIFYING", holder=self.count + 1)
        try:
            result, evidence = self._collect_evidence(after, revision, frame)
            return result, {**evidence, "buffer_drain": k.buffer_drain, "settle_ms": k.settle_ms}
        finally:
            view = self.capture_view
            if view is not None:
                # Persist the same image as the final prediction, including review cases.
                self.review_frame = view.frame.image
                self.pending_capture["image_path"] = self.db.save_scan_image(
                    self.pending_capture["scan_id"], view.frame.image)
                self.pending_capture["prediction"] = finite_evidence(view.result)
                self.pending_capture["frame"] = view.identity()

    def _reports_egg_hold(self, egg):
        if egg.get("PAUSED") != "1":
            return False
        if egg.get("STATE") == "HOLDING":
            return True
        # Older unified firmware masks HOLDING with PAUSED. The caller still
        # verifies the IR event/sequence and the conveyor's stopped position.
        return (self.settings.rig_profile == "unified_v4" and egg.get("STATE") == "PAUSED"
                and egg.get("BUSY") == "0" and egg.get("SENSOR") == "1")

    def _capture_health(self, lit=True):
        super()._capture_health()
        egg = self.boards.egg.snapshot().telemetry
        conveyor = self.boards.conveyor.snapshot().telemetry
        if (not self._reports_egg_hold(egg)
                or int(egg["EGG_SEQ"]) != self._last_egg_seq or conveyor.get("PAUSED") != "1"):
            raise RuntimeError("Egg hold or hardware pause changed during capture")
        if lit and self.boards.light.snapshot().telemetry.get("LIGHT") != "1":
            raise RuntimeError("Candling lamp changed during capture")

    def _lamp_off(self):
        reply = self._command(self.boards.light, "LIGHT_OFF")
        if reply.get("LIGHT") != "0":
            raise RuntimeError("Candling lamp did not confirm OFF")

    def _review(self, reason, holder):
        # Human review may outlast the independent 15-second lamp watchdog.
        self._lamp_off()
        self.pending_capture["review_reason"] = reason
        return super()._review(reason, holder)

    def _events(self):
        while True:
            try:
                kind, seq = self.boards.egg.events.get_nowait()
            except queue.Empty:
                break
            if kind == "EGG_DETECTED":
                if seq <= self._last_egg_seq or seq in self._detected_events:
                    raise RuntimeError("Duplicate or stale egg detection; reconcile physical eggs")
                self._detected_events.add(seq)
            elif kind == "EGG_CLEARED":
                if seq > self._last_egg_seq:
                    raise RuntimeError("Clear event arrived before its capture")
            else:
                raise RuntimeError("Unexpected gate event during position-controlled routing")

    def _advance(self, destination):
        self.clear_capture_view()
        k = self.settings.calibration
        delta = destination - self.travel
        if not 0 < delta <= 100000:
            raise RuntimeError("Invalid position event order or movement bound")
        reject_centre = self._reject_gate_centre
        command = f"ADVANCE:{delta * k.direction}"
        if reject_centre is not None:
            step_us = 2 * k.speed_us
            lead_steps = math.ceil(1000 * k.reject_lead_ms / step_us)
            approach = min(destination - 1, max(self.travel + 1, reject_centre - lead_steps))
            limit = max(reject_centre, min(destination - 1, approach + max(1, k.position_tolerance_steps)))
            command = (f"ADVANCE_REJECT:{delta * k.direction}:{approach - self.travel}:"
                       f"{limit - self.travel}:{k.reject_sweep_ms}")
        self._checkpoint("MOVE_IN_FLIGHT")
        timeout = max(3.0, delta * 2 * k.speed_us / 1_000_000
                      + (k.reject_sweep_ms / 1000 if reject_centre is not None else 0) + 3.0)
        reply = self._command(self.boards.conveyor, command, timeout)
        actual = (int(reply["POSITION"]) - self._origin) * k.direction
        if actual < self.travel or actual > destination:
            raise RuntimeError("Conveyor position disagrees with commanded travel")
        self.travel = actual
        egg = self._command(self.boards.egg, "STATUS")
        conveyor = self._command(self.boards.conveyor, "STATUS")
        if int(conveyor["POSITION"]) != int(reply["POSITION"]) or conveyor.get("BUSY") != "0":
            raise RuntimeError("Conveyor moved after reporting completion")
        self._events()
        seq = int(egg["EGG_SEQ"])
        detected = self._reports_egg_hold(egg)
        if detected:
            if conveyor.get("PAUSED") != "1" or seq != self._last_egg_seq + 1 or self._detected_events != {seq}:
                raise RuntimeError("Egg sequence or hardware pause disagreement")
            self._last_egg_seq = seq
            self._detected_events.clear()
        elif actual != destination or seq != self._last_egg_seq or conveyor.get("PAUSED") != "0" or self._detected_events:
            raise RuntimeError(
                f"Unexpected pause or lost sensor event (state {egg.get('STATE')}, "
                f"sensor {egg.get('SENSOR')}, sequence {seq}, events {sorted(self._detected_events)})"
            )
        if reject_centre is not None:
            if (detected and actual < destination
                    and reply.get("REJECT_AT") in (None, "", "0")
                    and reply.get("ANGLE") == str(k.neutral_angle)
                    and reply.get("BUSY") == "0"):
                pass  # Incoming egg paused the belt before sweep trigger; keep sweep armed.
            else:
                try:
                    swept_at = (int(reply["REJECT_AT"]) - self._origin) * k.direction
                except (KeyError, ValueError) as exc:
                    raise RuntimeError("Reject sweep position was not reported") from exc
                if ((not detected and actual != destination) or not approach <= swept_at <= limit
                        or reply.get("ANGLE") != str(k.infertile_angle) or reply.get("BUSY") != "0"):
                    raise RuntimeError("Reject sweep or gate exit could not be confirmed")
                holder = next(h for h in self.holders if h.number == self._gate_holder)
                holder.stage = "ROUTE_COMMANDED"
                self._reject_gate_centre = None
                if detected:
                    self._command(self.boards.egg, "RESET")
        self._checkpoint("STOPPED")
        return detected

    def _handle_egg(self, events):
        if self.count >= self.target:
            raise RuntimeError("Additional egg during batch drain; inspect before recovery")
        holder = Holder(self._last_egg_seq, self.travel, scan_id=str(uuid.uuid4()))
        previous_holders = list(self.holders)
        self.holders.append(holder)
        self.pending_capture = {"scan_id": holder.scan_id, "egg_seq": self._last_egg_seq,
                                "position": self.travel}
        self._last_result = {}
        self._checkpoint("EGG_HELD")
        k = self.settings.calibration
        if previous_holders:
            prev = previous_holders[-1]
            if holder.chamber_position - prev.chamber_position < 2 * k.gate_clearance_steps:
                raise RuntimeError("Next egg arrived too close to the previous egg to clear the gate; increase feed spacing")
        manual = False
        try:
            result, verification = self._capture()
        except (ReviewRequired, TimeoutError) as exc:
            decision = self._review(str(exc), holder)
            result = dict(self._last_result)
            result["final_class"] = None if decision == "EMPTY" else decision
            value = result.get("confidence", 0)
            result["confidence"] = value if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1 else 0.0
            verification = {"manual_resolution": decision, "reason": str(exc)}
            manual = True
        self._health()
        if result.get("final_class") is None:
            holder.stage = "EMPTY_CONFIRMED"
            self.holders.remove(holder)
        else:
            holder.final_class = result["final_class"]
            action = "MANUAL_REVIEW" if manual else "ACCEPT" if holder.final_class == "FERTILE" else "REJECT"
            self._state("SAVING", holder=holder.number)
            seq_arg = None if getattr(self.db, "AUTO_SESSION_SEQ", False) else self.count + 1
            self.db.record_scan(holder.scan_id, self.session_id, self.batch_id, seq_arg,
                holder.final_class, result["confidence"], int(result.get("inference_ms", 0)), action,
                finite_evidence(result.get("detections", [])), image_path=self.pending_capture.get("image_path"),
                evidence={"settings": self.settings.snapshot(), "holder": holder.number,
                          "model": getattr(getattr(self.inference, "engine", None), "model_identity", {}),
                          "verification": verification, "capture": finite_evidence(self.pending_capture)})
            self.count += 1
            holder.stage = "SAVED"
            self.latest_result = {**result, "holder": holder.number, "scan_id": holder.scan_id, "routing_action": action}
            self._checkpoint("SAVED")
            gate_centre = holder.chamber_position + k.sorter_steps
            heapq.heappush(events, (gate_centre + k.gate_clearance_steps, 0, "clear", holder.number))
            push = self.settings.rig_profile == "unified_v4" and holder.final_class == "INFERTILE"
            if self._gate_holder is None:
                push = self._activate_holder_gate(holder, require_egg_hold=True)
                message = "The gate will sweep the egg aside as it passes." if push else ""
            else:
                message = "Queued behind previous egg; gate updates after clearance."
            self._state("DISPLAYING", message, holder=holder.number)
            if not push:
                self._delay(k.hold_ms / 1000)
        self._lamp_off()
        self.pending_capture = None
        self.review_frame = None
        self._checkpoint("CAPTURE_COMPLETE")

    def _ensure_paused_for_gate(self):
        egg = self.boards.egg.snapshot().telemetry
        if egg.get("PAUSED") != "1":
            reply = self._command(self.boards.egg, "PAUSE")
            if reply.get("PAUSED") != "1":
                raise RuntimeError("Egg controller did not confirm pause for gate move")
            deadline = time.monotonic() + 1.0
            while True:
                conveyor = self._command(self.boards.conveyor, "STATUS")
                if conveyor.get("PAUSED") == "1" and conveyor.get("BUSY") == "0":
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Conveyor did not confirm pause for gate move")
                self._delay(.02)

    def _gate_health(self, require_egg_hold=True):
        if require_egg_hold:
            self._capture_health(lit=False)
            return
        super()._capture_health()
        egg = self.boards.egg.snapshot().telemetry
        conveyor = self.boards.conveyor.snapshot().telemetry
        if (egg.get("PAUSED") != "1" or int(egg["EGG_SEQ"]) != self._last_egg_seq
                or conveyor.get("PAUSED") != "1"):
            raise RuntimeError("Hardware pause or egg sequence changed during gate move")

    def _activate_holder_gate(self, holder, *, require_egg_hold=False):
        k = self.settings.calibration
        gate_centre = holder.chamber_position + k.sorter_steps
        gate_exit = gate_centre + k.gate_clearance_steps
        if self.travel >= gate_exit:
            raise RuntimeError("Egg passed the gate exit before gate routing was armed")
        push = self.settings.rig_profile == "unified_v4" and holder.final_class == "INFERTILE"
        if push:
            lead_steps = math.ceil(1000 * k.reject_lead_ms / (2 * k.speed_us))
            # If the belt already passed the sweep lead point (or only 1 step remains),
            # position the gate while stopped instead of scheduling an in-flight sweep.
            if self.travel >= min(gate_exit - 1, gate_centre - lead_steps) or gate_exit - self.travel < 2:
                push = False
        if push:
            self._gate_holder, holder.stage = holder.number, "REJECT_PENDING"
            self._reject_gate_centre = gate_centre
        else:
            self._position_gate(holder, require_egg_hold=require_egg_hold)
        return push

    def _position_gate(self, holder, require_egg_hold=True):
        """Complete the gate stroke while the conveyor is held."""
        k = self.settings.calibration
        if not require_egg_hold:
            self._ensure_paused_for_gate()
        self._gate_health(require_egg_hold=require_egg_hold)
        self._state("ROUTING", "Positioning sorting gate; belt held", holder=holder.number)
        self._checkpoint("SERVO_IN_FLIGHT")
        reply = self._command(self.boards.egg, f"SORT:{holder.final_class}")
        angle = k.fertile_angle if holder.final_class == "FERTILE" else k.infertile_angle
        if reply.get("BUSY") != "0" or reply.get("ANGLE") != str(angle):
            raise RuntimeError("Sorting servo did not confirm the required gate position")
        self._gate_health(require_egg_hold=require_egg_hold)
        self._gate_holder, holder.stage = holder.number, "ROUTE_COMMANDED"
        self._checkpoint("GATE_READY")

    def _clear_gate(self, events):
        while events and events[0][0] <= self.travel:
            position, _, kind, number = heapq.heappop(events)
            if position != self.travel or kind != "clear":
                raise RuntimeError("A gate boundary was crossed without a stopped routing decision")
            holder = next(h for h in self.holders if h.number == number)
            if self._gate_holder != number or holder.stage != "ROUTE_COMMANDED":
                raise RuntimeError("Egg crossed an unprepared sorting gate")
            self._state("ROUTING", holder=number)
            self._command(self.boards.egg, "RESET")
            self._gate_holder = None
            holder.stage = "PASSAGE_ESTIMATED"
            self.routed += 1
            self.holders.remove(holder)
            self._checkpoint("GATE_READY")
        self._activate_next_gate()

    def _activate_next_gate(self):
        if self._gate_holder is not None or not self.holders:
            return
        next_holder = self.holders[0]
        if next_holder.stage == "SAVED":
            self._activate_holder_gate(next_holder, require_egg_hold=False)

    def _run(self):
        started = last_arrival = time.monotonic()
        k, events = self.settings.calibration, []
        try:
            self._health()
            self._origin = int(self.boards.conveyor.snapshot().telemetry["POSITION"])
            self._last_egg_seq = int(self.boards.egg.snapshot().telemetry["EGG_SEQ"])
            # Stale queued events are not permission to process an egg after reconnect.
            while not self.boards.egg.events.empty():
                self.boards.egg.events.get_nowait()
            self.db.create_session(self.session_id, self.batch_id, self.device_id, "DAY_10", self.operator,
                                   operator_id=self.operator_id, defer_sync=True)
            self._checkpoint("STARTED")
            self._command(self.boards.egg, "ARM")
            last_arrival += self._pause_at_boundary(events)
            self.clear_capture_view()
            self._command(self.boards.egg, "RESUME")
            while self.count < self.target or events:
                self._health()
                last_arrival += self._pause_at_boundary(events)
                if self._gate_holder is None and self.count < self.target and time.monotonic() - last_arrival >= k.jam_timeout_s:
                    raise RuntimeError("No egg arrival before the search deadline")
                destination = self.travel + k.holder_steps
                if events:
                    boundary = events[0][0]
                    destination = boundary if self._reject_gate_centre is not None else min(destination, boundary)
                if self._reject_gate_centre is not None:
                    lead_steps = math.ceil(1000 * k.reject_lead_ms / (2 * k.speed_us))
                    if self.travel >= min(destination - 1, self._reject_gate_centre - lead_steps) or destination - self.travel < 2:
                        holder = next(h for h in self.holders if h.number == self._gate_holder)
                        self._reject_gate_centre = None
                        self._position_gate(holder, require_egg_hold=False)
                        if self.boards.egg.snapshot().telemetry.get("PAUSED") == "1":
                            self.clear_capture_view()
                            self._command(self.boards.egg, "RESUME")
                self._search_deadline = last_arrival + k.jam_timeout_s if self._gate_holder is None else None
                if self._gate_holder is not None:
                    detail = ("Draining final eggs through gate" if self.count >= self.target
                              else "Egg travelling to gate; next egg will pause at chamber")
                    self._state("INDEXING", detail, holder=self._gate_holder)
                else:
                    self._state("SEARCHING", "Gate clear; feed next egg", holder=self.count + 1)
                detected = self._advance(destination)
                # At an exact exit/arrival boundary, finish the previous egg first.
                routed_before = self.routed
                self._clear_gate(events)
                if self.routed != routed_before:
                    last_arrival = time.monotonic()
                if detected:
                    self._handle_egg(events)
                    last_arrival = time.monotonic()
                last_arrival += self._pause_at_boundary(events)
                if self.boards.egg.snapshot().telemetry.get("PAUSED") == "1":
                    self.clear_capture_view()
                    self._command(self.boards.egg, "RESUME")
            final_egg = self._command(self.boards.egg, "STATUS")
            if final_egg.get("SENSOR") != "0" or final_egg.get("STATE") != "WAITING":
                raise RuntimeError("Chamber did not clear after the final egg")
            self._command(self.boards.egg, "PAUSE")
            self._lamp_off()
            self.db.complete_session(self.session_id)
            self._checkpoint("COMPLETE")
            self._state("COMPLETE", "Gate passage estimated from issued steps; inspect output trays")
        except Exception as exc:
            self.clear_capture_view()
            self.boards.halt()
            self._state("RECOVERY_REQUIRED", str(exc))
            try:
                self._checkpoint("RECOVERY_REQUIRED")
            except Exception:
                pass
        finally:
            self.metrics["cycle_ms"] = (time.monotonic() - started) * 1000
