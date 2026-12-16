"""
Thread-Safe Camera Frame Grabber
Continuously pulls frames from OpenCV VideoCapture into an atomic buffer to prevent hardware queue lag.
Supports clean session on-demand start/stop lifecycle.
"""

import time
import threading
import sys
import queue
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Optional, Tuple
import cv2
import numpy as np
from .camera_controls import exposure_modes


@dataclass(frozen=True)
class CameraFrame:
    sequence: int
    captured_at: float
    settings_revision: int
    image: np.ndarray


FRAME_STALENESS_THRESHOLD_S = 1.5


def discover_cameras(max_index: int = 8) -> list[dict]:
    """Probe connected OpenCV camera devices cleanly with backend awareness."""
    backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_V4L2, cv2.CAP_ANY]
    found = []
    for index in range(max(1, int(max_index))):
        for backend in backends:
            cap = None
            try:
                cap = cv2.VideoCapture(index, backend)
                if not cap.isOpened():
                    continue
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                backend_name = cap.getBackendName()
                found.append({
                    "index": index,
                    "identity": f"opencv:{index}:{backend_name}",
                    "backend": backend_name,
                    "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or frame.shape[1]),
                    "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or frame.shape[0]),
                })
                break
            except Exception:
                continue
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
    return found


class CameraGrabber:
    def __init__(self, camera_index: int = 0, width: int = 1280, height: int = 720, fps: int = 30):
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self.fps = fps

        self.cap: Optional[cv2.VideoCapture] = None
        self._lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_revision = 0
        self._is_running = False
        self._thread: Optional[threading.Thread] = None
        self._is_mock_mode = False
        self._fps_count = 0
        self._current_fps = 0.0
        self._last_fps_time = time.time()
        self.last_error = None
        self._last_frame_at = 0.0
        self._sequence = 0
        self.settings_revision = 0
        self._requests = queue.Queue(maxsize=4)
        self._still_requests = queue.Queue(maxsize=1)
        self.property_report = {}
        self.identity = ""
        self._discard_frames = 0
        self.initial_settings = None
        self.exposure_modes = {}
        self._applied_stream = None
        self._applied_controls = None
        self._applied_auto = None
        self.low_light_compensation: bool = True
        self._ll_last_eval_at: float = 0.0
        self._ll_brightness_gain: float = 1.0
        self._ll_channel_gains: np.ndarray = np.ones(3, dtype=np.float32)

    def start(self):
        """Open/read the camera on its worker; never silently substitute mock frames."""
        if self._is_running:
            return
        if self._thread and self._thread.is_alive():
            raise RuntimeError("Previous camera worker is still stopping")
        self.last_error = None
        self._is_running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True,
                                        name="OvaLens-CameraThread")
        self._thread.start()

    def _set_mjpg(self):
        fourcc_fn = getattr(cv2, "VideoWriter_fourcc", None)
        if callable(fourcc_fn) and hasattr(cv2, "CAP_PROP_FOURCC"):
            try:
                self.cap.set(cv2.CAP_PROP_FOURCC, fourcc_fn(*"MJPG"))
            except (cv2.error, TypeError, ValueError):
                pass

    def _open_camera(self):
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_V4L2
        self.cap = cv2.VideoCapture(self.camera_index, backend)
        if not self.cap.isOpened():
            self.cap.release()
            self.cap = cv2.VideoCapture(self.camera_index)
        if not self.cap.isOpened():
            raise RuntimeError("Camera unavailable; check its index and USB connection")
        # Request MJPEG before resolution/FPS so USB webcams do not cap at slow uncompressed YUY2 rates.
        self._set_mjpg()
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap.set(cv2.CAP_PROP_FPS, self.fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._is_mock_mode = False
        self._applied_stream = (self.width, self.height, self.fps)
        self._applied_controls = None
        self._applied_auto = None
        self._ll_last_eval_at = 0.0
        self._ll_brightness_gain = 1.0
        self._ll_channel_gains = np.ones(3, dtype=np.float32)
        self.identity = f"opencv:{self.camera_index}:{self.cap.getBackendName()}"
        normalized = bool(self.cap.get(cv2.CAP_PROP_MODE)) if self.identity.endswith((":V4L2", ":V4L")) else False
        self.exposure_modes = exposure_modes(self.identity, normalized)

    def apply_settings(self, settings, timeout=10, *, controls_only=False, live_preview=False):
        """Called from an operation worker; only the capture thread touches VideoCapture."""
        future = Future()
        self._requests.put_nowait((settings, future, controls_only, live_preview))
        self.start()
        return future.result(timeout=timeout)

    def _apply_on_worker(self, settings, controls_only=False, live_preview=False):
        from dataclasses import replace
        from .settings import EdgeSettings
        EdgeSettings(camera=settings).validate()
        if live_preview and not controls_only:
            raise ValueError("Live preview updates must preserve camera stream settings")
        if controls_only and settings.index != self.camera_index:
            raise RuntimeError("Use station settings to change the camera device")
        index_changed = settings.index != self.camera_index
        if index_changed:
            self.cap.release()
            self.camera_index = settings.index
            self.width, self.height, self.fps = settings.width, settings.height, settings.fps
            self._open_camera()
        if settings.identity and settings.identity != self.identity:
            raise RuntimeError("Camera identity changed; confirm this device before applying defaults")
        stream_target = (settings.width, settings.height, settings.fps)
        stream_unchanged = (not index_changed and getattr(self, "_applied_stream", None) == stream_target)
        if not controls_only and not stream_unchanged:
            self._set_mjpg()
        properties = {
            "width": cv2.CAP_PROP_FRAME_WIDTH, "height": cv2.CAP_PROP_FRAME_HEIGHT,
            "fps": cv2.CAP_PROP_FPS, "auto_exposure": cv2.CAP_PROP_AUTO_EXPOSURE,
            "autofocus": cv2.CAP_PROP_AUTOFOCUS, "auto_white_balance": cv2.CAP_PROP_AUTO_WB,
            "exposure": cv2.CAP_PROP_EXPOSURE, "gain": cv2.CAP_PROP_GAIN,
            "focus": cv2.CAP_PROP_FOCUS, "white_balance": cv2.CAP_PROP_WB_TEMPERATURE,
            "brightness": cv2.CAP_PROP_BRIGHTNESS, "contrast": cv2.CAP_PROP_CONTRAST,
            "saturation": cv2.CAP_PROP_SATURATION, "sharpness": cv2.CAP_PROP_SHARPNESS,
        }
        if controls_only:
            properties = {name: prop for name, prop in properties.items() if name not in {"width", "height", "fps"}}
        automatic = {
            "focus": settings.autofocus == 1,
            "white_balance": settings.auto_white_balance == 1,
            "exposure": settings.auto_exposure is not None and settings.auto_exposure == self.exposure_modes.get("On"),
        }
        prev_controls = getattr(self, "_applied_controls", None)
        prev_auto = getattr(self, "_applied_auto", None) or {}
        report = {}
        for name, prop in properties.items():
            requested = getattr(settings, name)
            inactive = automatic.get(name, False)
            if (live_preview and prev_controls is not None and name in self.property_report
                    and getattr(prev_controls, name) == requested and prev_auto.get(name, False) == inactive):
                report[name] = self.property_report[name]
                continue
            try:
                if name in {"width", "height", "fps"} and stream_unchanged:
                    actual = self.cap.get(prop)
                    if np.isfinite(actual) and abs(actual - requested) <= max(.01, abs(requested) * .01):
                        accepted = True
                    else:
                        accepted = self.cap.set(prop, requested)
                        actual = self.cap.get(prop)
                else:
                    accepted = self.cap.set(prop, requested) if requested is not None and not inactive else None
                    actual = self.cap.get(prop) if not (live_preview and requested is None and not inactive) else None
                    if (name == "auto_exposure" and requested in (0.0, 1.0)
                            and self.identity.upper().endswith(":DSHOW")
                            and (accepted is False or (actual is not None and np.isfinite(actual)
                                 and abs(actual - requested) > 0.05))):
                        alt = 0.25 if requested == 0.0 else 0.75
                        if self.cap.set(prop, alt):
                            alt_actual = self.cap.get(prop)
                            if np.isfinite(alt_actual) and abs(alt_actual - alt) <= 0.05:
                                accepted, actual = True, alt_actual
                                requested = alt
                                self.exposure_modes = {"On": 0.75, "Off": 0.25}
                                automatic["exposure"] = (alt == 0.75)
                verified = (accepted is True and actual is not None and np.isfinite(actual)
                            and abs(actual - requested) <= max(.01, abs(requested) * .01))
                report[name] = {"requested": requested, "actual": actual if actual is not None and np.isfinite(actual) else None,
                                "status": "inactive while automatic mode is on" if inactive else "verified readback" if verified else
                                "rejected / unsupported" if accepted is False else "unverified"}
            except (cv2.error, ValueError) as exc:
                report[name] = {"requested": requested, "actual": None, "status": str(exc)}
        self.width, self.height, self.fps = settings.width, settings.height, settings.fps
        new_ll = bool(getattr(settings, "low_light_compensation", True))
        if new_ll != self.low_light_compensation:
            self.low_light_compensation = new_ll
            self._ll_last_eval_at = 0.0
            self._ll_brightness_gain = 1.0
            self._ll_channel_gains = np.ones(3, dtype=np.float32)
        self._applied_stream = stream_target
        self._applied_controls = replace(settings)
        self._applied_auto = automatic
        self.property_report = {**self.property_report, **report}
        with self._lock:
            self.settings_revision += 1
            if not live_preview:
                self._latest_frame = None
                self._last_frame_at = 0.0
        # Live tuning must not repeatedly restart the settling drain and starve
        # the preview. Sorting still uses its full settle + fresh capture path.
        self._discard_frames = 0 if live_preview else max(3, int(settings.fps * .3))
        return {"identity": self.identity, "properties": report, "revision": self.settings_revision,
                "exposure_modes": dict(self.exposure_modes)}

    def snapshot(self, copy=True):
        with self._lock:
            if not self._is_running or self._latest_frame is None or time.monotonic() - self._last_frame_at > FRAME_STALENESS_THRESHOLD_S:
                return None
            return CameraFrame(self._sequence, self._last_frame_at, self._latest_revision,
                               self._latest_frame.copy() if copy else self._latest_frame)

    def capture_fresh(self, drain=6, timeout=3):
        """Flush and capture on the sole VideoCapture owner, never on the caller."""
        if type(drain) is not int or not 1 <= drain <= 30:
            raise ValueError("Camera drain must be between 1 and 30 frames")
        if not self._is_running:
            raise RuntimeError("Fresh capture requires an active real camera")
        future = Future()
        self._still_requests.put_nowait((drain, future))
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            raise

    def _stabilize_low_light(self, frame: Optional[np.ndarray]) -> Optional[np.ndarray]:
        """Smoothly stabilize center-ROI brightness (p90 -> 170) and mid-tone tint."""
        if frame is None or not self.low_light_compensation or frame.ndim != 3 or frame.shape[2] != 3:
            return frame
        now = time.monotonic()
        if (now - self._ll_last_eval_at) >= 0.35:
            self._ll_last_eval_at = now
            h, w = frame.shape[:2]
            y0, y1 = int(h * 0.25), max(int(h * 0.25) + 1, int(h * 0.75))
            x0, x1 = int(w * 0.25), max(int(w * 0.25) + 1, int(w * 0.75))
            roi = frame[y0:y1, x0:x1]
            step_y = max(1, roi.shape[0] // 160)
            step_x = max(1, roi.shape[1] // 160)
            sample = roi[::step_y, ::step_x]
            luma = (
                0.114 * sample[:, :, 0]
                + 0.587 * sample[:, :, 1]
                + 0.299 * sample[:, :, 2]
            )
            lit = luma[luma >= 20.0]
            active_luma = lit if lit.size >= 0.05 * luma.size else luma.ravel()
            p90 = float(np.percentile(active_luma, 90)) if active_luma.size else 0.0
            if p90 >= 10.0:
                target_gain = max(0.75, min(2.4, 170.0 / p90))
                self._ll_brightness_gain = (0.35 * target_gain) + (0.65 * self._ll_brightness_gain)
            else:
                self._ll_brightness_gain = (0.35 * 1.0) + (0.65 * self._ll_brightness_gain)

            mid_mask = (luma >= 35.0) & (luma <= 235.0)
            if int(np.count_nonzero(mid_mask)) >= 32:
                means = sample[mid_mask].mean(axis=0).astype(np.float32)
                gray_mean = float(np.mean(means))
                if gray_mean >= 15.0:
                    raw_gains = np.clip(gray_mean / np.maximum(means, 1.0), 0.72, 1.38).astype(np.float32)
                    self._ll_channel_gains = (0.35 * raw_gains) + (0.65 * self._ll_channel_gains)
                else:
                    self._ll_channel_gains = (0.35 * np.ones(3, dtype=np.float32)) + (0.65 * self._ll_channel_gains)
            else:
                self._ll_channel_gains = (0.35 * np.ones(3, dtype=np.float32)) + (0.65 * self._ll_channel_gains)

        gains = self._ll_channel_gains * self._ll_brightness_gain
        if np.all(np.abs(gains - 1.0) < 0.015):
            return frame
        mat = np.diag(gains.astype(np.float32))
        return cv2.transform(frame, mat)

    def _publish(self, frame):
        with self._lock:
            self._latest_frame = frame
            self._latest_revision = self.settings_revision
            self._last_frame_at = time.monotonic()
            self._sequence += 1
            return CameraFrame(self._sequence, self._last_frame_at, self.settings_revision, frame)

    def _capture_loop(self):
        try:
            self._open_camera()
            if self.initial_settings is not None and self._requests.empty():
                self._apply_on_worker(self.initial_settings)
            while self._is_running:
                try:
                    drain, still = self._still_requests.get_nowait()
                except queue.Empty:
                    pass
                else:
                    if still.set_running_or_notify_cancel():
                        try:
                            for _ in range(drain):
                                if not self._is_running or not self.cap.grab():
                                    raise RuntimeError("Fresh camera buffer drain failed")
                            ok, image = self.cap.read()
                            if not self._is_running or not ok or image is None:
                                raise RuntimeError("Fresh camera capture failed")
                            still.set_result(self._publish(self._stabilize_low_light(image)))
                        except Exception as exc:
                            still.set_exception(exc)
                            raise
                try:
                    settings, future, controls_only, live_preview = self._requests.get_nowait()
                except queue.Empty:
                    pass
                else:
                    if future.set_running_or_notify_cancel():
                        try:
                            future.set_result(self._apply_on_worker(settings, controls_only, live_preview))
                        except Exception as exc:
                            future.set_exception(exc)
                ret, frame = self.cap.read()
                if not ret or frame is None:
                    raise RuntimeError("Camera frame acquisition failed; reconnect before restarting")
                if self._discard_frames:
                    self._discard_frames -= 1
                    continue
                self._publish(self._stabilize_low_light(frame))
                self._update_fps()
        except Exception as exc:
            self.last_error = str(exc)
        finally:
            self._is_running = False
            if self.cap:
                self.cap.release()
                self.cap = None
            with self._lock:
                self._latest_frame = None
                self._last_frame_at = 0.0
            while not self._requests.empty():
                try:
                    _, future, _, _ = self._requests.get_nowait()
                    future.set_exception(RuntimeError(self.last_error or "Camera stopped"))
                except queue.Empty:
                    break

            while not self._still_requests.empty():
                _, future = self._still_requests.get_nowait()
                if not future.done():
                    future.set_exception(RuntimeError(self.last_error or "Camera stopped"))

    def _update_fps(self):
        self._fps_count += 1
        now = time.time()
        if now - self._last_fps_time >= 1.0:
            self._current_fps = round(self._fps_count / (now - self._last_fps_time), 1)
            self._fps_count = 0
            self._last_fps_time = now

    def get_latest_frame(self, copy: bool = False) -> Optional[np.ndarray]:
        """Return the most recent video frame atomically."""
        if not self._is_running:
            return None
        with self._lock:
            if self._latest_frame is not None and time.monotonic() - self._last_frame_at <= FRAME_STALENESS_THRESHOLD_S:
                return self._latest_frame.copy() if copy else self._latest_frame
            return None

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def current_fps(self) -> float:
        return self._current_fps if self._is_running else 0.0

    @property
    def is_mock_mode(self) -> bool:
        return self._is_mock_mode

    def analyze_exposure(self) -> dict:
        """
        Evaluate candling aperture exposure using foreground-masked histogram percentiles,
        highlight clipping ratio, entropy, and gradient detail (Shim et al. / machine-vision AE).
        """
        frame = self.get_latest_frame(copy=True)
        if frame is None:
            return {
                "status": "UNAVAILABLE",
                "message": "No active video stream from camera aperture.",
                "mean_luminance": 0.0,
                "ambient_luminance": 0.0,
                "p50_luminance": 0.0,
                "p95_luminance": 0.0,
                "p98_luminance": 0.0,
                "clipped_pct": 0.0,
                "shadow_pct": 0.0,
                "gradient_score": 0.0,
                "entropy": 0.0,
                "quality_score": 0.0,
                "contrast_ratio": 0.0,
            }

        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        v_channel = hsv[:, :, 2]
        h, w = v_channel.shape
        center_roi = v_channel[int(h * 0.25):int(h * 0.75), int(w * 0.25):int(w * 0.75)]
        if center_roi.size == 0:
            center_roi = v_channel

        # Isolate illuminated egg aperture from dark chamber background when at least 5% is lit.
        fg_mask = center_roi >= 25
        subject = center_roi[fg_mask] if np.mean(fg_mask) >= 0.05 else center_roi.ravel()

        center_mean = float(np.mean(subject))
        ambient_mean = float(np.mean(v_channel))
        p50_lum = float(np.percentile(subject, 50))
        p95_lum = float(np.percentile(subject, 95))
        p98_lum = float(np.percentile(subject, 98))
        clipped_pct = float(np.mean(subject >= 250)) * 100.0
        shadow_pct = float(np.mean(subject <= 20)) * 100.0
        contrast_ratio = round(center_mean / max(1.0, ambient_mean), 2)

        # Noise-suppressed Sobel gradient magnitude + histogram entropy in center ROI.
        blurred = cv2.GaussianBlur(center_roi, (3, 3), 0)
        gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)
        grad_mag = cv2.magnitude(gx, gy)
        gradient_score = float(np.mean(grad_mag[fg_mask])) if np.mean(fg_mask) >= 0.05 else float(np.mean(grad_mag))

        hist = np.bincount(subject.ravel(), minlength=256).astype(np.float64)
        probs = hist / max(1.0, float(subject.size))
        nonzero = probs[probs > 0]
        entropy = float(-np.sum(nonzero * np.log2(nonzero)))

        quality_score = (gradient_score * 1.5) + (entropy * 8.0) - (clipped_pct * 6.0) - (shadow_pct * 0.5)

        if center_mean < 45.0 or p98_lum < 145.0:
            status = "LOW_ILLUMINATION"
            message = (f"Image is dim ({center_mean:.0f} mean, P98 {p98_lum:.0f}). "
                       "Verify candler power or raise exposure / gain.")
        elif center_mean > 240.0 or clipped_pct >= 5.0 or p98_lum >= 250.0:
            status = "OVEREXPOSED"
            message = (f"Highlight clipping ({clipped_pct:.1f}% saturated, P98 {p98_lum:.0f}). "
                       "Lower exposure or gain to avoid blowing out infertile eggs.")
        else:
            status = "OPTIMAL"
            message = (f"Balanced lighting (P98 {p98_lum:.0f}, {clipped_pct:.1f}% clipped, "
                       f"detail {gradient_score:.1f}).")

        return {
            "status": status,
            "message": message,
            "mean_luminance": round(center_mean, 1),
            "ambient_luminance": round(ambient_mean, 1),
            "p50_luminance": round(p50_lum, 1),
            "p95_luminance": round(p95_lum, 1),
            "p98_luminance": round(p98_lum, 1),
            "clipped_pct": round(clipped_pct, 1),
            "shadow_pct": round(shadow_pct, 1),
            "gradient_score": round(gradient_score, 2),
            "entropy": round(entropy, 2),
            "quality_score": round(quality_score, 2),
            "contrast_ratio": contrast_ratio,
        }

    def calibrate_optical_tunnel(self) -> dict:
        """
        Pre-shift optical diagnostic routine.
        Analyzes candling aperture illumination, highlight clipping, and gradient quality.
        """
        return self.analyze_exposure()

    def measure_focus(self) -> dict:
        """Measure center-ROI edge/vein sharpness using noise-suppressed Laplacian + Tenengrad."""
        frame = self.get_latest_frame(copy=True)
        if frame is None:
            return {"status": "UNAVAILABLE", "score": 0.0, "laplacian_var": 0.0, "tenengrad": 0.0}
        h, w = frame.shape[:2]
        roi = frame[int(h * 0.3):int(h * 0.7), int(w * 0.3):int(w * 0.7)]
        if roi.size == 0:
            roi = frame
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        lap_var = float(np.var(cv2.Laplacian(blurred, cv2.CV_64F)))
        gx = cv2.Sobel(blurred, cv2.CV_64F, 1, 0, ksize=3)
        gy = cv2.Sobel(blurred, cv2.CV_64F, 0, 1, ksize=3)
        tenengrad = float(np.mean(gx * gx + gy * gy))
        score = lap_var + 0.25 * tenengrad
        return {
            "status": "OK",
            "score": round(score, 2),
            "laplacian_var": round(lap_var, 2),
            "tenengrad": round(tenengrad, 2),
        }

    def request_stop(self):
        """Immediate UI-safe cancellation; the worker owns handle release."""
        self._is_running = False

    def stop(self):
        """The capture worker owns its camera handle, including release."""
        self.request_stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._thread and self._thread.is_alive():
            self.last_error = "Camera worker did not stop within one second"
        else:
            self._thread = None
        with self._lock:
            self._latest_frame = None
            self._last_frame_at = 0.0
        self._current_fps = 0.0
