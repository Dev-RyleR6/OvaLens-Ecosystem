"""
Inference Engine for OvaLens Duck Egg Fertility Classification
Supports ONNX Runtime (FP16/FP32), PyTorch YOLOv8, and Warmup caching.
"""

import os
import ast
import json
import hashlib
import threading
import time
from typing import List, Dict, Any, Tuple, Optional
import numpy as np
import cv2

try:
    import onnxruntime as ort
    _HAVE_ONNX = True
except ImportError:
    _HAVE_ONNX = False

try:
    from ultralytics import YOLO
    _HAVE_YOLO = True
except ImportError:
    _HAVE_YOLO = False

from .heuristics import CandlingHeuristics

# Strict Day 10 binary class label normalization.
CLASS_MAP = {
    "0": "FERTILE",
    "1": "INFERTILE",
    "fer": "FERTILE",
    "inf": "INFERTILE",
    "fertile": "FERTILE",
    "infertile": "INFERTILE",
}


class InferenceEngine:
    def __init__(
        self,
        weights_dir: Optional[str] = None,
        conf_threshold: float = 0.85,
        iou_threshold: float = 0.85,
        imgsz: int = 640,
        intra_op_threads: Optional[int] = None,
        onnx_path: Optional[str] = None
    ):
        if weights_dir is None:
            weights_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models", "weights")

        self.weights_dir = weights_dir

        # Allow environment variable overrides (e.g. CONF_THRESHOLD=0.85 or 85)
        env_conf = os.getenv("CONF_THRESHOLD") or os.getenv("YOLO_CONF")
        if env_conf is not None:
            try:
                conf_threshold = float(env_conf)
            except ValueError:
                pass

        env_iou = os.getenv("IOU_THRESHOLD") or os.getenv("YOLO_IOU")
        if env_iou is not None:
            try:
                iou_threshold = float(env_iou)
            except ValueError:
                pass

        # Normalize percentage values (e.g. 85 -> 0.85)
        if conf_threshold > 1.0:
            conf_threshold = conf_threshold / 100.0
        if iou_threshold > 1.0:
            iou_threshold = iou_threshold / 100.0

        self.conf_threshold = float(np.clip(conf_threshold, 0.01, 0.99))
        self.iou_threshold = float(np.clip(iou_threshold, 0.01, 0.99))
        self.imgsz = imgsz
        self.intra_op_threads = intra_op_threads if intra_op_threads is not None else min(4, os.cpu_count() or 4)
        if type(self.intra_op_threads) is not int or not 1 <= self.intra_op_threads <= 32:
            raise ValueError("Inference threads must be between 1 and 32")

        self._active_model_manifest = os.path.join(weights_dir, "active_model.json")
        self.model_version_tag: Optional[str] = None
        default_onnx = os.path.join(weights_dir, "best_v3.onnx")
        if not os.path.isfile(default_onnx):
            default_onnx = os.path.join(weights_dir, "best.onnx")

        manifest_onnx = None
        if not onnx_path and not os.getenv("ONNX_MODEL_PATH") and os.path.isfile(self._active_model_manifest):
            try:
                with open(self._active_model_manifest, "r", encoding="utf-8") as mf:
                    manifest = json.load(mf)
                candidate = manifest.get("onnx_path")
                if isinstance(candidate, str) and os.path.isfile(candidate):
                    manifest_onnx = candidate
                    self.model_version_tag = manifest.get("version_tag")
            except Exception:
                manifest_onnx = None

        self.onnx_path = onnx_path or os.getenv("ONNX_MODEL_PATH") or manifest_onnx or default_onnx
        self.pt_path = os.path.join(weights_dir, "best.pt")

        self._engine_lock = threading.RLock()
        self.onnx_session: Optional[Any] = None
        self.yolo_model: Optional[Any] = None
        self.engine_type = "UNAVAILABLE"
        self.load_error = None
        self.model_contract_verified = False
        self.model_identity = {}
        self.warmup_complete = False
        self._input_name: Optional[str] = None
        self._input_dtype: Any = np.float32

        self._load_engine()
        self._warmup()

    def _load_engine(self):
        """Load real model weights; unavailable models never fabricate predictions."""
        errors = []
        if _HAVE_ONNX and os.path.exists(self.onnx_path):
            try:
                providers = ["CPUExecutionProvider"]
                if "CUDAExecutionProvider" in ort.get_available_providers():
                    providers.insert(0, "CUDAExecutionProvider")

                opts = ort.SessionOptions()
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                opts.enable_mem_pattern = True
                opts.intra_op_num_threads = self.intra_op_threads

                self.onnx_session = ort.InferenceSession(self.onnx_path, sess_options=opts, providers=providers)
                self._validate_onnx_contract()
                self.engine_type = f"ONNX Runtime ({providers[0]})"
                print(f"[SUCCESS] Loaded ONNX inference engine: {self.onnx_path}")
                return
            except Exception as e:
                errors.append(f"ONNX model could not load: {e}")
                self.onnx_session = None
                self.model_contract_verified = False
                self.model_identity = {}
        else:
            errors.append("ONNX Runtime is not installed" if not _HAVE_ONNX else
                          f"ONNX model file is missing: {self.onnx_path}")

        if _HAVE_YOLO and os.path.exists(self.pt_path):
            try:
                self.yolo_model = YOLO(self.pt_path)
                self.engine_type = "PyTorch YOLOv8"
                print(f"[SUCCESS] Loaded PyTorch YOLO engine: {self.pt_path}")
                return
            except Exception as e:
                errors.append(f"PyTorch model could not load: {e}")

        self.engine_type = "UNAVAILABLE"
        self.load_error = "Model unavailable. " + "; ".join(errors)
        print(f"[ERROR] {self.load_error}")

    def _validate_onnx_contract(self):
        inputs, outputs = self.onnx_session.get_inputs(), self.onnx_session.get_outputs()
        if (len(inputs) != 1 or inputs[0].shape != [1, 3, self.imgsz, self.imgsz]
                or inputs[0].type not in {"tensor(float)", "tensor(float16)"}
                or len(outputs) != 1 or len(outputs[0].shape) != 3
                or outputs[0].shape[:2] != [1, 6]):
            raise ValueError("Expected a static two-class YOLO detector with matching image size")
        metadata = self.onnx_session.get_modelmeta().custom_metadata_map
        names = ast.literal_eval(metadata.get("names", "{}"))
        if isinstance(names, list):
            names = dict(enumerate(names))
        if (not isinstance(names, dict) or set(names) != {0, 1}
                or CLASS_MAP.get(str(names[0]).lower()) != "FERTILE"
                or CLASS_MAP.get(str(names[1]).lower()) != "INFERTILE"):
            raise ValueError("Model metadata must declare 0=Fertile and 1=Infertile")
        with open(self.onnx_path, "rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        self.model_identity = {"path": os.path.abspath(self.onnx_path), "sha256": digest,
                               "input_type": inputs[0].type, "classes": names}
        version_tag = getattr(self, "model_version_tag", None)
        if version_tag:
            self.model_identity["version_tag"] = version_tag
        self._input_name = getattr(inputs[0], "name", None)
        self._input_dtype = np.float16 if inputs[0].type == "tensor(float16)" else np.float32
        self.model_contract_verified = True

    def reload_model(
        self,
        new_onnx_path: str,
        *,
        version_tag: Optional[str] = None,
        expected_sha256: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate, warm up, and atomically swap a new two-class ONNX model without dropping the active model on error."""
        if not _HAVE_ONNX:
            raise RuntimeError("ONNX Runtime is not installed on this station.")
        if not os.path.isfile(new_onnx_path):
            raise FileNotFoundError(f"Downloaded ONNX file not found: {new_onnx_path}")

        with open(new_onnx_path, "rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if expected_sha256 and digest.lower() != expected_sha256.strip().lower():
            raise ValueError(f"Checksum mismatch for {new_onnx_path} (expected {expected_sha256[:12]}, got {digest[:12]}).")

        providers = ["CPUExecutionProvider"]
        if "CUDAExecutionProvider" in ort.get_available_providers():
            providers.insert(0, "CUDAExecutionProvider")
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.enable_mem_pattern = True
        opts.intra_op_num_threads = self.intra_op_threads

        candidate_session = ort.InferenceSession(new_onnx_path, sess_options=opts, providers=providers)
        inputs, outputs = candidate_session.get_inputs(), candidate_session.get_outputs()
        if (len(inputs) != 1 or inputs[0].shape != [1, 3, self.imgsz, self.imgsz]
                or inputs[0].type not in {"tensor(float)", "tensor(float16)"}
                or len(outputs) != 1 or len(outputs[0].shape) != 3
                or outputs[0].shape[:2] != [1, 6]):
            raise ValueError("Candidate ONNX model failed static two-class YOLO shape check.")

        metadata = candidate_session.get_modelmeta().custom_metadata_map
        names = ast.literal_eval(metadata.get("names", "{}"))
        if isinstance(names, list):
            names = dict(enumerate(names))
        if (not isinstance(names, dict) or set(names) != {0, 1}
                or CLASS_MAP.get(str(names[0]).lower()) != "FERTILE"
                or CLASS_MAP.get(str(names[1]).lower()) != "INFERTILE"):
            raise ValueError("Candidate ONNX metadata must declare 0=Fertile and 1=Infertile.")

        input_name = getattr(inputs[0], "name", None)
        input_dtype = np.float16 if inputs[0].type == "tensor(float16)" else np.float32
        dummy = np.zeros((1, 3, self.imgsz, self.imgsz), dtype=input_dtype)
        for _ in range(3):
            candidate_session.run(None, {input_name: dummy})

        with self._engine_lock:
            self.onnx_path = os.path.abspath(new_onnx_path)
            self.onnx_session = candidate_session
            self.yolo_model = None
            self.engine_type = f"ONNX Runtime ({providers[0]})"
            self.model_version_tag = version_tag or os.path.basename(self.onnx_path)
            self.model_identity = {
                "path": self.onnx_path,
                "sha256": digest,
                "input_type": inputs[0].type,
                "classes": names,
                "version_tag": self.model_version_tag,
            }
            self._input_name = input_name
            self._input_dtype = input_dtype
            self.model_contract_verified = True
            self.warmup_complete = True
            self.load_error = None

            try:
                os.makedirs(os.path.dirname(self._active_model_manifest), exist_ok=True)
                with open(self._active_model_manifest, "w", encoding="utf-8") as mf:
                    json.dump(
                        {
                            "onnx_path": self.onnx_path,
                            "version_tag": self.model_version_tag,
                            "sha256": digest,
                        },
                        mf,
                        indent=2,
                    )
            except Exception:
                pass

        return dict(self.model_identity)

    def _warmup(self, passes: int = 3):
        """Execute dummy warmup passes to preload weights into CPU cache."""
        self.warmup_complete = False
        if self.engine_type == "UNAVAILABLE":
            return
        dummy = np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8)
        print(f"[*] Warming up {self.engine_type} engine ({passes} passes)...")
        try:
            for _ in range(passes):
                self.predict(dummy)
        except Exception as exc:
            self.engine_type = "UNAVAILABLE"
            self.model_contract_verified = False
            self.model_identity = {}
            self.onnx_session = self.yolo_model = None
            self.load_error = f"Model unavailable. Startup warmup failed: {exc}"
            print(f"[ERROR] {self.load_error}")
            return
        print("[OK] Warmup complete.")
        self.warmup_complete = passes >= 3

    def predict(self, frame: np.ndarray) -> Dict[str, Any]:
        """
        Run inference on a raw BGR frame.
        Returns standardized dict:
        {
            'final_class': 'FERTILE' | 'INFERTILE',
            'confidence': float,
            'routing_action': 'ACCEPT' | 'REJECT',
            'inference_ms': int,
            'detections': list of dicts,
            'engine': str
        }
        """
        t_start = time.perf_counter()

        with self._engine_lock:
            if self.engine_type.startswith("ONNX") and self.onnx_session:
                result = self._infer_onnx(frame)
            elif self.engine_type == "PyTorch YOLOv8" and self.yolo_model:
                result = self._infer_pytorch(frame)
            else:
                result = {"final_class": None, "confidence": 0.0,
                          "routing_action": "MANUAL_REVIEW", "detections": [],
                          "error_code": "MODEL_UNAVAILABLE", "error": self.load_error}

        latency_ms = max(1, int((time.perf_counter() - t_start) * 1000))
        result["inference_ms"] = latency_ms
        result["engine"] = self.engine_type
        return result

    def _infer_pytorch(self, frame: np.ndarray) -> Dict[str, Any]:
        """Inference via Ultralytics YOLO with IoU NMS suppression."""
        conf_th = getattr(self, "conf_threshold", 0.85)
        iou_th = getattr(self, "iou_threshold", 0.85)
        results = self.yolo_model.predict(
            source=frame,
            conf=conf_th,
            iou=iou_th,
            imgsz=self.imgsz,
            verbose=False
        )

        detections = []
        h_img, w_img = frame.shape[:2]

        if results and len(results) > 0:
            boxes = results[0].boxes
            for box in boxes:
                xywhn = box.xywhn[0].tolist()  # [xc, yc, w, h] normalized
                conf = float(box.conf[0])
                cls_id = int(box.cls[0])
                cls_raw = self.yolo_model.names.get(cls_id, str(cls_id)).lower()
                cls_norm = CLASS_MAP.get(cls_raw)
                if cls_norm is None:
                    continue

                detections.append({
                    "bbox": [round(v, 4) for v in xywhn],
                    "confidence": round(conf, 4),
                    "class": cls_norm
                })

        # Apply Candling Heuristics & Centrality Ranking
        primary = CandlingHeuristics.filter_and_rank_detections(detections, frame)

        if primary:
            final_cls = primary["class"]
            conf = primary["confidence"]
        else:
            return {"final_class": None, "confidence": 0.0,
                    "routing_action": "MANUAL_REVIEW", "detections": detections,
                    "error_code": "EGG_NOT_CONFIRMED"}

        action = ("MANUAL_REVIEW" if conf < 0.75 else
                  "ACCEPT" if final_cls == "FERTILE" else "REJECT")

        return {
            "final_class": final_cls,
            "confidence": conf,
            "routing_action": action,
            "detections": detections
        }

    def _infer_onnx(self, frame: np.ndarray) -> Dict[str, Any]:
        """Inference via ONNX Runtime with IoU Non-Maximum Suppression (NMS)."""
        conf_th = getattr(self, "conf_threshold", 0.85)
        iou_th = getattr(self, "iou_threshold", 0.85)

        # Preprocessing: single-pass C++ resize + BGR->RGB + normalize + NCHW contiguous buffer
        input_name = getattr(self, "_input_name", None)
        dtype = getattr(self, "_input_dtype", None)
        if input_name is None or dtype is None:
            input_meta = self.onnx_session.get_inputs()[0]
            input_name = input_meta.name
            dtype = np.float16 if input_meta.type == "tensor(float16)" else np.float32
            self._input_name = input_name
            self._input_dtype = dtype

        img = cv2.dnn.blobFromImage(frame, scalefactor=1.0 / 255.0, size=(self.imgsz, self.imgsz),
                                    swapRB=True, crop=False)
        if dtype == np.float16:
            img = img.astype(np.float16)

        outputs = self.onnx_session.run(None, {input_name: img})

        # Parse YOLOv8 output: shape (1, num_classes + 4, num_boxes) -> (1, 6, 8400)
        output = outputs[0][0]  # (6, 8400)
        if output.ndim != 2 or output.shape[0] != 6:
            raise ValueError("Expected a two-class YOLO detection output (1, 6, N).")
        output = np.transpose(output, (1, 0))  # (8400, 6)

        boxes = output[:, :4]       # xc, yc, w, h
        scores = output[:, 4:]      # class probabilities

        class_ids = np.argmax(scores, axis=1)
        confidences = np.max(scores, axis=1)

        mask = confidences >= conf_th
        valid_boxes = boxes[mask]
        valid_conf = confidences[mask]
        valid_classes = class_ids[mask]

        if len(valid_boxes) == 0:
            return {"final_class": None, "confidence": 0.0,
                    "routing_action": "MANUAL_REVIEW", "detections": [],
                    "error_code": "EGG_NOT_CONFIRMED"}

        # Perform Non-Maximum Suppression (NMS) using iou_threshold
        boxes_for_nms = []
        for b in valid_boxes:
            xc, yc, w, h = b
            boxes_for_nms.append([float(xc - w / 2.0), float(yc - h / 2.0), float(w), float(h)])

        nms_indices = cv2.dnn.NMSBoxes(
            boxes_for_nms,
            [float(c) for c in valid_conf],
            score_threshold=conf_th,
            nms_threshold=iou_th
        )

        detections = []
        if len(nms_indices) > 0:
            for idx in np.array(nms_indices).flatten():
                xc, yc, w, h = valid_boxes[idx]
                c = valid_conf[idx]
                cls_id = valid_classes[idx]

                # Normalize to 0..1
                xc_n = float(xc) / self.imgsz
                yc_n = float(yc) / self.imgsz
                w_n = float(w) / self.imgsz
                h_n = float(h) / self.imgsz

                cls_raw = str(cls_id)
                cls_norm = CLASS_MAP.get(cls_raw)
                if cls_norm is None:
                    continue

                detections.append({
                    "bbox": [round(xc_n, 4), round(yc_n, 4), round(w_n, 4), round(h_n, 4)],
                    "confidence": round(float(c), 4),
                    "class": cls_norm
                })

        primary = CandlingHeuristics.filter_and_rank_detections(detections, frame)

        if primary:
            final_cls = primary["class"]
            conf = primary["confidence"]
        else:
            return {"final_class": None, "confidence": 0.0,
                    "routing_action": "MANUAL_REVIEW", "detections": detections,
                    "error_code": "EGG_NOT_CONFIRMED"}

        action = ("MANUAL_REVIEW" if conf < 0.75 else
                  "ACCEPT" if final_cls == "FERTILE" else "REJECT")

        return {
            "final_class": final_cls,
            "confidence": conf,
            "routing_action": action,
            "detections": detections
        }
