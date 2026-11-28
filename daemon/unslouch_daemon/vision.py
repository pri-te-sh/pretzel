from __future__ import annotations

import base64
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from .activity import DetectedObject, PoseGestures, extract_pose_gestures
from .coach import extract_coach_signals
from .posture import PoseMetrics, extract_pose_metrics

# Upper-body edges for crisp dashboard skeleton preview
POSE_CONNECTIONS = [
    (0, 7),
    (0, 8),
    (7, 11),
    (8, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
    (11, 23),
    (12, 24),
    (23, 24),
]

POSE_3D_INDICES = (0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24)


def extract_pose_3d(
    world_landmarks: list[Any] | None,
    norm_landmarks: list[Any] | None,
) -> list[dict[str, float | int]]:
    """Extract compact 3D joint coordinates (centered at hip/shoulder midpoint) for live 3D rendering."""
    src = world_landmarks if (world_landmarks and len(world_landmarks) > 24) else norm_landmarks
    if not src or len(src) < 17:
        return []

    use_world = src is world_landmarks
    # Compute torso origin so the 3D skeleton stays cleanly centered in the viewport
    l_sh, r_sh = src[11], src[12]
    has_hips = len(src) > 24 and max(
        float(getattr(src[23], "visibility", 1.0) or 0.0),
        float(getattr(src[24], "visibility", 1.0) or 0.0),
    ) >= 0.35

    if has_hips:
        ox = (src[23].x + src[24].x) / 2.0
        oy = (src[23].y + src[24].y) / 2.0
        oz = (float(getattr(src[23], "z", 0.0) or 0.0) + float(getattr(src[24], "z", 0.0) or 0.0)) / 2.0
    else:
        ox = (l_sh.x + r_sh.x) / 2.0
        oy = (l_sh.y + r_sh.y) / 2.0 + (0.45 if use_world else 0.25)
        oz = (float(getattr(l_sh, "z", 0.0) or 0.0) + float(getattr(r_sh, "z", 0.0) or 0.0)) / 2.0

    # Normalize scale so torso height is ~1.0 unit in 3D scene space (Y up!)
    sh_y = (l_sh.y + r_sh.y) / 2.0
    span = max(0.18 if use_world else 0.14, abs(oy - sh_y))
    scale = 1.0 / span

    joints: list[dict[str, float | int]] = []
    for idx in POSE_3D_INDICES:
        if idx >= len(src):
            continue
        lm = src[idx]
        vis = float(getattr(lm, "visibility", 1.0) or 0.0)
        # Flip Y so +Y is UP in 3D space; mirror X to match mirrored preview; +Z points toward viewer
        jx = -(lm.x - ox) * scale
        jy = -(lm.y - oy) * scale
        jz = -(float(getattr(lm, "z", 0.0) or 0.0) - oz) * scale
        joints.append(
            {
                "id": idx,
                "x": round(jx, 3),
                "y": round(jy, 3),
                "z": round(jz, 3),
                "v": round(vis, 2),
            }
        )
    return joints

RELEVANT_LABELS = {
    "cell phone",
    "remote",
    "cup",
    "bottle",
    "wine glass",
    "bowl",
    "fork",
    "knife",
    "spoon",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
    "book",
    "chair",
    "couch",
}

CHAIR_LABELS = {"chair", "couch"}


class VisionCapture:
    """Manages webcam capture, MediaPipe PoseLandmarker, and periodic EfficientDet ObjectDetector."""

    def __init__(
        self,
        model_path: Path,
        object_model_path: Path | None = None,
        camera_index: int = 0,
    ) -> None:
        self.model_path = model_path
        self.object_model_path = object_model_path
        self.camera_index = camera_index
        self._lock = threading.Lock()
        self._cap: cv2.VideoCapture | None = None
        self._landmarker: mp_vision.PoseLandmarker | None = None
        self._detector: mp_vision.ObjectDetector | None = None
        self._last_obj_run: float = 0.0
        self._last_objects: list[DetectedObject] = []
        self._last_chair_box: tuple[float, float, float, float] | None = None
        self._last_chair_seen_at: float = 0.0
        self._last_pose_3d: list[dict[str, float | int]] = []
        self.camera_ready: bool = False
        self.camera_error: str | None = None

    def initialize(self) -> bool:
        with self._lock:
            self._init_models()
            return self._open_camera(self.camera_index)

    def _init_models(self) -> None:
        if self._landmarker is None:
            if not self.model_path.exists():
                self.camera_error = f"Pose model missing at {self.model_path}"
            else:
                options = mp_vision.PoseLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(self.model_path)),
                    running_mode=mp_vision.RunningMode.IMAGE,
                    num_poses=1,
                    min_pose_detection_confidence=0.45,
                    min_pose_presence_confidence=0.45,
                    min_tracking_confidence=0.45,
                )
                self._landmarker = mp_vision.PoseLandmarker.create_from_options(options)

        if self._detector is None and self.object_model_path and self.object_model_path.exists():
            try:
                det_options = mp_vision.ObjectDetectorOptions(
                    base_options=mp_python.BaseOptions(
                        model_asset_path=str(self.object_model_path)
                    ),
                    running_mode=mp_vision.RunningMode.IMAGE,
                    score_threshold=0.30,
                    max_results=8,
                )
                self._detector = mp_vision.ObjectDetector.create_from_options(det_options)
            except Exception:
                self._detector = None

    def _open_camera(self, camera_index: int) -> bool:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self.camera_index = camera_index
        cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            self.camera_ready = False
            self.camera_error = (
                "Webcam unavailable or awaiting macOS Camera permission. "
                "You can still use Demo Mode below or click Reconnect Camera."
            )
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)
        self._cap = cap
        self.camera_ready = True
        self.camera_error = None
        return True

    def reconnect(self, camera_index: int | None = None) -> bool:
        with self._lock:
            self._init_models()
            idx = self.camera_index if camera_index is None else camera_index
            return self._open_camera(idx)

    def read_and_analyze(
        self,
        want_preview: bool = False,
        slouching: bool = False,
        ergonomics_hud: dict[str, Any] | None = None,
    ) -> tuple[PoseMetrics, PoseGestures, dict[str, Any], list[DetectedObject] | None, str | None]:
        with self._lock:
            if not self.camera_ready or self._cap is None or self._landmarker is None:
                return PoseMetrics(present=False), PoseGestures(), {"present": False}, None, None

            ok, frame = self._cap.read()
            if not ok or frame is None:
                self.camera_ready = False
                self.camera_error = "Lost webcam signal—click Reconnect Camera."
                return PoseMetrics(present=False), PoseGestures(), {"present": False}, None, None

            frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect(mp_image)

            landmarks: list[Any] | None = (
                result.pose_landmarks[0] if result.pose_landmarks else None
            )
            world_landmarks: list[Any] | None = (
                result.pose_world_landmarks[0]
                if getattr(result, "pose_world_landmarks", None)
                else None
            )
            metrics = extract_pose_metrics(landmarks)
            gestures = extract_pose_gestures(landmarks)
            coach_signals = extract_coach_signals(landmarks)
            self._last_pose_3d = extract_pose_3d(world_landmarks, landmarks) if want_preview else []

            # Run lightweight EfficientDet object detection every ~1.2s to keep CPU tiny
            detected_now: list[DetectedObject] | None = None
            now = time.monotonic()
            src_h, src_w = frame.shape[:2]
            if self._detector is not None and (now - self._last_obj_run) >= 1.2:
                self._last_obj_run = now
                try:
                    det_res = self._detector.detect(mp_image)
                    found: list[DetectedObject] = []
                    best_chair: DetectedObject | None = None
                    for det in det_res.detections:
                        if not det.categories:
                            continue
                        cat = det.categories[0]
                        label = (cat.category_name or "").lower()
                        if label in RELEVANT_LABELS:
                            box = det.bounding_box
                            nx1 = max(0.0, min(1.0, box.origin_x / max(1, src_w)))
                            ny1 = max(0.0, min(1.0, box.origin_y / max(1, src_h)))
                            nx2 = max(0.0, min(1.0, (box.origin_x + box.width) / max(1, src_w)))
                            ny2 = max(0.0, min(1.0, (box.origin_y + box.height) / max(1, src_h)))
                            obj = DetectedObject(
                                label=label,
                                score=float(cat.score),
                                bbox=(box.origin_x, box.origin_y, box.width, box.height),
                                norm_bbox=(nx1, ny1, nx2, ny2),
                            )
                            found.append(obj)
                            if label in CHAIR_LABELS and (
                                best_chair is None or obj.score > best_chair.score
                            ):
                                best_chair = obj
                    self._last_objects = found
                    detected_now = found
                    if best_chair is not None:
                        self._last_chair_box = best_chair.norm_bbox
                        self._last_chair_seen_at = now
                    elif (now - self._last_chair_seen_at) > 8.0:
                        self._last_chair_box = None
                except Exception:
                    detected_now = []

            preview_b64: str | None = None
            if want_preview:
                annotated = self._annotate_frame(
                    frame, landmarks, self._last_objects, slouching, ergonomics_hud
                )
                ok_jpg, buf = cv2.imencode(
                    ".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 70]
                )
                if ok_jpg:
                    preview_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

            return metrics, gestures, coach_signals, detected_now, preview_b64

    @property
    def current_chair_box(self) -> tuple[float, float, float, float] | None:
        if self._last_chair_box is not None and (time.monotonic() - self._last_chair_seen_at) <= 8.0:
            return self._last_chair_box
        return None

    @property
    def current_pose_3d(self) -> list[dict[str, float | int]]:
        return list(self._last_pose_3d)

    @staticmethod
    def _annotate_frame(
        frame: np.ndarray,
        landmarks: list[Any] | None,
        objects: list[DetectedObject],
        slouching: bool,
        ergonomics_hud: dict[str, Any] | None = None,
    ) -> np.ndarray:
        src_h, src_w = frame.shape[:2]
        canvas = cv2.resize(frame, (480, 270))
        h, w = canvas.shape[:2]
        sx, sy = w / max(1, src_w), h / max(1, src_h)

        hud = ergonomics_hud or {}
        neck_status = hud.get("neck_status", "aligned")
        chair_posture = hud.get("chair_posture", "upright")

        line_color = (82, 118, 255) if slouching else (218, 232, 84)
        neck_color = (
            (72, 92, 255)
            if neck_status in ("forward_head", "chin_up")
            else (60, 200, 255)
            if neck_status == "drifting"
            else (196, 245, 92)
        )
        chair_color = (
            (72, 120, 255)
            if chair_posture in ("chair_slump", "hunched_forward", "side_lean")
            else (196, 245, 92)
        )
        dot_color = (255, 255, 255)

        if landmarks:
            for a_idx, b_idx in POSE_CONNECTIONS:
                if a_idx < len(landmarks) and b_idx < len(landmarks):
                    a, b = landmarks[a_idx], landmarks[b_idx]
                    if (getattr(a, "visibility", 1.0) or 0) > 0.38 and (
                        getattr(b, "visibility", 1.0) or 0
                    ) > 0.38:
                        p1 = (int(a.x * w), int(a.y * h))
                        p2 = (int(b.x * w), int(b.y * h))
                        seg_color = line_color
                        thick = 2
                        if (a_idx, b_idx) in ((7, 11), (8, 12)):
                            seg_color = neck_color
                            thick = 3
                        elif (a_idx, b_idx) in ((11, 23), (12, 24)):
                            seg_color = chair_color
                            thick = 3
                        cv2.line(canvas, p1, p2, seg_color, thick, cv2.LINE_AA)

            # Vertical reference plumb-line from dominant shoulder up to ear height
            l_sh, r_sh = landmarks[11], landmarks[12]
            dom_sh = l_sh if (getattr(l_sh, "visibility", 0) or 0) >= (getattr(r_sh, "visibility", 0) or 0) else r_sh
            if (getattr(dom_sh, "visibility", 0) or 0) > 0.40:
                sx_pt, sy_pt = int(dom_sh.x * w), int(dom_sh.y * h)
                cv2.line(canvas, (sx_pt, sy_pt), (sx_pt, max(12, sy_pt - 70)), (160, 175, 195), 1, cv2.LINE_AA)

            for idx in (0, 7, 8, 11, 12, 15, 16, 23, 24):
                if idx < len(landmarks):
                    lm = landmarks[idx]
                    if (getattr(lm, "visibility", 1.0) or 0) > 0.38:
                        pt = (int(lm.x * w), int(lm.y * h))
                        cv2.circle(canvas, pt, 4, line_color, -1, cv2.LINE_AA)
                        cv2.circle(canvas, pt, 2, dot_color, -1, cv2.LINE_AA)

        # Draw sleek object context boxes (violet for chair/couch, amber for handheld objects)
        for obj in objects:
            ox, oy, ow, oh = obj.bbox
            x1, y1 = int(ox * sx), int(oy * sy)
            x2, y2 = int((ox + ow) * sx), int((oy + oh) * sy)
            is_chair = obj.label in CHAIR_LABELS
            box_color = (235, 145, 195) if is_chair else (248, 196, 56)
            txt_color = (245, 195, 225) if is_chair else (248, 224, 120)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), box_color, 2, cv2.LINE_AA)
            tag = f"{obj.label} {int(obj.score * 100)}%"
            cv2.putText(
                canvas,
                tag,
                (x1 + 4, max(16, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                txt_color,
                1,
                cv2.LINE_AA,
            )

        # Subtle coach progress pill at top-center only during active guided coaching
        if hud and hud.get("coach_banner"):
            coach_lbl = str(hud["coach_banner"])[:52]
            cv2.rectangle(canvas, (12, 10), (w - 12, 34), (10, 40, 36), -1)
            cv2.putText(
                canvas,
                coach_lbl,
                (20, 26),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (140, 255, 224),
                1,
                cv2.LINE_AA,
            )

        return canvas

    def close(self) -> None:
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            if self._landmarker is not None:
                self._landmarker.close()
                self._landmarker = None
            if self._detector is not None:
                self._detector.close()
                self._detector = None
            self.camera_ready = False
