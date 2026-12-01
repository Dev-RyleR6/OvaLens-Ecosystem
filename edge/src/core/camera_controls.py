"""Camera tuning values; retain native driver units and unset preferences."""
from dataclasses import replace
import math
import time

NUMERIC_CONTROLS = {
    "focus": "Focus", "exposure": "Exposure", "gain": "Gain",
    "white_balance": "White balance (K)", "brightness": "Brightness",
    "contrast": "Contrast", "saturation": "Saturation", "sharpness": "Sharpness",
}
AUTO_CONTROLS = {"autofocus": "Autofocus", "auto_exposure": "Auto exposure",
                 "auto_white_balance": "Auto white balance"}
MANUAL_PAIRS = {"autofocus": "focus", "auto_exposure": "exposure", "auto_white_balance": "white_balance"}


def validate_slider_ranges(ranges):
    if not isinstance(ranges, dict):
        raise ValueError("Camera slider ranges must be a mapping")
    for name, span in ranges.items():
        if (name not in NUMERIC_CONTROLS or not isinstance(span, (list, tuple)) or len(span) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in span)
                or not span[0] < span[1] or not math.isfinite(span[1] - span[0])):
            raise ValueError("Each camera slider range needs finite minimum < maximum")


def slider_span(name, identity, value=None, ranges=None):
    """Editable UI spans; never claim these are the webcam's supported limits."""
    defaults = {"focus": (0, 255), "exposure": (-13, 0) if identity.endswith(":DSHOW") else (1, 1000),
                "gain": (0, 255), "white_balance": (2000, 8000), "brightness": (-64, 255),
                "contrast": (0, 255), "saturation": (0, 255), "sharpness": (0, 10)}
    low, high = (ranges or {}).get(name, defaults[name])
    # Preserve saved/current values outside a starting span instead of clamping them.
    if value is not None and math.isfinite(value):
        low, high = min(low, value), max(high, value)
    if not math.isfinite(high - low):
        raise ValueError("Value is too large for a slider span; use a smaller range")
    return float(low), float(high)


def exposure_modes(identity, normalized=False):
    backend = identity.rsplit(":", 1)[-1].upper()
    if backend == "DSHOW":
        return {"On": 1.0, "Off": 0.0}
    if backend in {"V4L2", "V4L"}:
        return {"On": .75, "Off": .25} if normalized else {"On": 3.0, "Off": 1.0}
    return {}


def mode_label(value, values):
    if value is None:
        return "Unchanged"
    return next((name for name, native in values.items() if value == native), "Saved value")


def camera_values(current, text_values, modes, exposure):
    result = replace(current)
    for name in NUMERIC_CONTROLS:
        text = text_values[name].strip()
        try:
            value = float(text) if text else None
        except ValueError:
            raise ValueError(f"{NUMERIC_CONTROLS[name]} must be a number or blank.") from None
        if value is not None and not math.isfinite(value):
            raise ValueError(f"{NUMERIC_CONTROLS[name]} must be finite.")
        setattr(result, name, value)
    for name in AUTO_CONTROLS:
        mode = modes[name]
        values = exposure if name == "auto_exposure" else {"On": 1.0, "Off": 0.0}
        if mode == "Unchanged":
            setattr(result, name, None)
        elif mode == "Saved value":
            pass
        elif mode in values:
            setattr(result, name, values[mode])
        else:
            raise ValueError("This camera backend needs native auto-exposure values in Tools / Settings.")
        if mode == "On":
            setattr(result, MANUAL_PAIRS[name], None)
    return result


def auto_balance_candling_exposure(camera, apply_controls, current_settings, exposure_modes_map,
                                   *, max_steps: int = 8, settle_wait_s: float = 0.45):
    """
    Photometric + gradient-aware percentile AE for candling:
    - Foreground-masked P98 target (~215) with strict highlight clipping guard (<2.5%).
    - Photometric log2 proportional step for fast 2-4 step convergence on DSHOW & V4L2.
    - Shutter-priority allocation (keeps 30 FPS shutter before boosting gain).
    - Selects the candidate maximizing gradient + entropy quality without clipping.
    """
    identity = getattr(camera, "identity", "") or current_settings.identity
    dshow = identity.upper().endswith(":DSHOW")
    off_mode = (exposure_modes_map or {}).get("Off")
    candidate = replace(current_settings)
    if off_mode is not None:
        candidate.auto_exposure = off_mode

    _, gain_span_hi = slider_span("gain", identity, current_settings.gain, current_settings.slider_ranges)
    gain_max = min(64.0, float(gain_span_hi))
    gain_soft_cap = min(36.0, gain_max)
    gain = float(candidate.gain) if candidate.gain is not None else 8.0
    gain = max(0.0, min(gain_max, gain))

    if dshow:
        exp_low, exp_fast, exp_high = -11.0, -5.0, -4.0
        exp = candidate.exposure if (candidate.exposure is not None and exp_low <= candidate.exposure <= exp_high) else exp_fast
        exp = max(exp_low, min(exp_high, round(float(exp), 1)))
    else:
        exp_low, exp_high = slider_span("exposure", identity, current_settings.exposure, current_settings.slider_ranges)
        exp_fast = exp_high
        exp = (candidate.exposure if (candidate.exposure is not None and exp_low <= candidate.exposure <= exp_high)
               else max(exp_low, min(exp_high, (exp_low + exp_high) / 3.0)))

    candidate = replace(candidate, exposure=exp, gain=gain)
    diag = {"status": "UNAVAILABLE", "message": "No active video stream."}
    report = None
    best = None  # (score_tuple, candidate, diag, report)
    target_p98 = 215.0

    def _wait_settled(target_rev):
        snapshot_fn = getattr(camera, "snapshot", None)
        if target_rev is None or not callable(snapshot_fn):
            return
        thread = getattr(camera, "_thread", None)
        live_stream = thread is not None and thread.is_alive()
        required_frames = 2 if live_stream else 1
        first_seq = None
        deadline = time.monotonic() + settle_wait_s
        while time.monotonic() < deadline:
            frame = snapshot_fn(copy=False)
            if frame is not None and frame.settings_revision >= target_rev:
                if first_seq is None:
                    first_seq = frame.sequence
                if frame.sequence - first_seq + 1 >= required_frames:
                    return
            time.sleep(0.02)

    def _score(d):
        clipped = d.get("clipped_pct", 100.0)
        p98 = d.get("p98_luminance", d.get("p95_luminance", d.get("mean_luminance", 0.0)))
        quality = d.get("quality_score", 0.0)
        ok = d.get("status") == "OPTIMAL" and clipped < 2.5 and 180.0 <= p98 <= 235.0
        non_clip = clipped < 5.0
        return (2 if ok else 1 if non_clip else 0, quality, -clipped, -abs(p98 - target_p98))

    def _apply_stops(curr_exp, curr_gain, stops):
        """Allocate stop delta with shutter priority (fast FPS first, gain second)."""
        if abs(stops) < 0.1:
            return curr_exp, curr_gain
        if stops < 0:
            rem = -stops
            if curr_gain > 0.0:
                # ~6 units of gain reduction per photographic stop before darkening shutter
                gain_drop = min(curr_gain, max(4.0, round(rem * max(6.0, curr_gain * 0.45), 1)))
                new_gain = max(0.0, round(curr_gain - gain_drop, 1))
                rem = max(0.0, rem - (curr_gain - new_gain) / 10.0)
                curr_gain = new_gain
                if rem < 0.25:
                    return curr_exp, curr_gain
            if dshow:
                step = max(1.0, round(rem))
                curr_exp = max(exp_low, round(curr_exp - step, 1))
            else:
                curr_exp = max(exp_low, round(curr_exp * (2.0 ** (-rem)), 2))
            return curr_exp, curr_gain

        # Increasing brightness: raise shutter up to 30 FPS ceiling first, then boost gain.
        rem = stops
        if curr_exp < exp_fast:
            if dshow:
                room = exp_fast - curr_exp
                used = min(room, max(1.0, round(rem)))
                curr_exp = min(exp_fast, round(curr_exp + used, 1))
                rem = max(0.0, rem - used)
            else:
                scaled = min(exp_fast, round(curr_exp * (2.0 ** rem), 2))
                if scaled > curr_exp:
                    used = math.log2(scaled / max(1e-6, curr_exp))
                    curr_exp = scaled
                    rem = max(0.0, rem - used)
        if rem > 0.1 and curr_gain < gain_soft_cap:
            boost = max(4.0, round(rem * 10.0, 1))
            curr_gain = min(gain_soft_cap, round(curr_gain + boost, 1))
        elif rem > 0.1 and curr_exp < exp_high:
            if dshow:
                curr_exp = min(exp_high, round(curr_exp + max(1.0, round(rem)), 1))
            else:
                curr_exp = min(exp_high, round(curr_exp * (2.0 ** rem), 2))
        elif rem > 0.1 and curr_gain < gain_max:
            curr_gain = min(gain_max, round(curr_gain + max(4.0, round(rem * 10.0, 1)), 1))
        return curr_exp, curr_gain

    visited = set()
    for _ in range(max_steps):
        visited.add((exp, gain))
        report = apply_controls(candidate)
        target_rev = report.get("revision") if isinstance(report, dict) else None
        _wait_settled(target_rev)
        analyze = getattr(camera, "analyze_exposure", None) or camera.calibrate_optical_tunnel
        diag = analyze()
        status = diag.get("status")
        if status == "UNAVAILABLE":
            break
        score = _score(diag)
        if best is None or score > best[0]:
            best = (score, candidate, diag, report)

        clipped = diag.get("clipped_pct", 0.0)
        p98 = diag.get("p98_luminance", diag.get("p95_luminance", diag.get("mean_luminance", 180.0)))
        p50 = diag.get("p50_luminance", diag.get("mean_luminance", 100.0))

        # Deadband convergence: bright, non-clipping, with healthy midtones.
        if status == "OPTIMAL" and clipped < 2.5 and 190.0 <= p98 <= 232.0 and p50 >= 75.0:
            break

        if status == "OVEREXPOSED" or clipped >= 2.5 or p98 > 232.0:
            stops = -max(0.5, min(2.0, (p98 - target_p98) / 28.0 + clipped / 15.0))
        elif status == "LOW_ILLUMINATION" or p98 < 190.0 or p50 < 75.0:
            ref = max(12.0, min(p98, 189.0))
            stops = max(0.4, min(2.0, 0.75 * math.log2(target_p98 / ref)))
        else:
            break

        next_exp, next_gain = _apply_stops(exp, gain, stops)
        if (next_exp, next_gain) == (exp, gain) or (next_exp, next_gain) in visited:
            break
        exp, gain = next_exp, next_gain
        candidate = replace(candidate, exposure=exp, gain=gain)

    if best is not None and best[1] != candidate:
        _, candidate, diag, report = best
        report = apply_controls(candidate)
    return candidate, diag, report


def auto_calibrate_focus(camera, apply_controls, current_settings,
                         *, coarse_steps: int = 8, settle_wait_s: float = 0.35, lens_settle_s: float = 0.12):
    """One-shot contrast autofocus: sweep coarse-to-fine focus positions and lock sharpest manual focus."""
    identity = getattr(camera, "identity", "") or current_settings.identity
    low, high = slider_span("focus", identity, current_settings.focus, current_settings.slider_ranges)
    low_i, high_i = int(round(low)), int(round(high))
    if high_i <= low_i:
        return current_settings, {"status": "UNAVAILABLE", "score": 0.0, "message": "Invalid focus range."}, None

    def _probe(focus_val, settle_s):
        candidate = replace(current_settings, autofocus=0.0, focus=float(focus_val))
        report = apply_controls(candidate)
        props = report.get("properties", {}) if isinstance(report, dict) else {}
        if props.get("focus", {}).get("status") == "rejected / unsupported":
            return candidate, {"status": "UNSUPPORTED", "score": 0.0,
                               "message": "Camera driver rejected manual focus."}, report
        target_rev = report.get("revision") if isinstance(report, dict) else None
        snapshot_fn = getattr(camera, "snapshot", None)
        if target_rev is not None and callable(snapshot_fn):
            deadline = time.monotonic() + settle_wait_s
            while time.monotonic() < deadline:
                frame = snapshot_fn(copy=False)
                if frame is not None and frame.settings_revision >= target_rev:
                    break
                time.sleep(0.02)
        if settle_s > 0:
            time.sleep(settle_s)
        metrics = camera.measure_focus()
        return candidate, metrics, report

    step = max(1, (high_i - low_i) // max(2, coarse_steps - 1))
    coarse_points = list(range(low_i, high_i + 1, step))
    if coarse_points[-1] != high_i:
        coarse_points.append(high_i)

    best = None  # (score, focus_val, candidate, metrics, report)
    tested = {}
    for pos in coarse_points:
        cand, metrics, rep = _probe(pos, lens_settle_s)
        status = metrics.get("status")
        if status in {"UNAVAILABLE", "UNSUPPORTED"}:
            # Restore previous autofocus/focus when manual focus is unsupported.
            apply_controls(current_settings)
            return current_settings, metrics, rep
        score = float(metrics.get("score", 0.0))
        tested[pos] = (score, cand, metrics, rep)
        if best is None or score > best[0]:
            best = (score, pos, cand, metrics, rep)

    # Fine pass around the sharpest coarse position.
    center = best[1]
    fine_step = max(1, step // 4)
    fine_points = sorted({
        max(low_i, min(high_i, center + offset))
        for offset in (-2 * fine_step, -fine_step, fine_step, 2 * fine_step)
    })
    for pos in fine_points:
        if pos in tested:
            continue
        cand, metrics, rep = _probe(pos, lens_settle_s * 0.75)
        if metrics.get("status") in {"UNAVAILABLE", "UNSUPPORTED"}:
            break
        score = float(metrics.get("score", 0.0))
        tested[pos] = (score, cand, metrics, rep)
        if score > best[0]:
            best = (score, pos, cand, metrics, rep)

    best_score, best_pos, best_cand, best_metrics, best_rep = best
    if best_pos != list(tested.keys())[-1]:
        best_rep = apply_controls(best_cand)
    best_metrics = {
        **best_metrics,
        "focus": best_pos,
        "message": f"Locked sharp focus at {best_pos} (sharpness {best_score:.1f}).",
    }
    return best_cand, best_metrics, best_rep
