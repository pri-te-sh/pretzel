from __future__ import annotations

import math
import statistics
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any, Sequence


@dataclass
class PoseMetrics:
    present: bool = False
    ear_drop: float = 0.0          # Normalized vertical lift of ear above shoulders
    head_forward: float = 0.0      # 2D horizontal head offset (primary at 45°/side angles)
    head_scale_ratio: float = 0.0  # Face/ear span divided by shoulder span (grows when craning toward front cam!)
    neck_depth_z: float = 0.0      # Normalized (shoulder_z - head_z): positive when head juts toward camera
    torso_depth_z: float = 0.0     # Normalized (hip_z - shoulder_z): + hunched toward cam, - reclined back
    shoulder_span: float = 0.0     # Apparent shoulder width in frame (changes with front-facing lean/recline)
    frontality: float = 0.0        # 0.0 = side/45° profile, 1.0 = straight-on front-facing
    shoulder_tilt: float = 0.0     # Normalized lateral tilt of shoulders (armrest/sideways lean)
    head_y: float = 0.4            # Frame Y coordinate of head (0=top, 1=bottom)
    shoulder_x: float = 0.5        # Frame X coordinate of shoulders (for chair-box overlap)
    shoulder_y: float = 0.55       # Frame Y coordinate of shoulders
    hip_y: float = 0.80            # Frame Y coordinate of hips (when visible)
    facing_sign: float = 1.0       # +1 facing right, -1 facing left
    neck_angle_deg: float = 0.0    # Angle-agnostic cervical inclination (fuses 2D + 3D depth)
    chin_tilt_deg: float = 0.0     # Positive = chin/head tilted UP (hyperextension); negative = looking down
    torso_angle_deg: float = 0.0   # Signed torso angle (+ hunched forward, - reclined back)
    torso_length: float = 0.0      # Vertical shoulder-to-hip span (compresses in C-slump on chair)
    hips_visible: bool = False     # True when hips are clearly visible for full chair-seating geometry
    head_pitch: float = 0.0        # Positive when nose drops below ears (looking down at phone/notes)
    wrist_raised: bool = False     # True when hand/wrist is raised near chest/face
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _vis(lm: Any) -> float:
    return float(getattr(lm, "visibility", 1.0) or 0.0)


def _z(lm: Any) -> float:
    return float(getattr(lm, "z", 0.0) or 0.0)


def extract_pose_metrics(landmarks: Sequence[Any] | None) -> PoseMetrics:
    """Compute angle-agnostic (straight-on + 45°/side) cervical and chair-seating posture metrics."""
    if not landmarks or len(landmarks) < 13:
        return PoseMetrics(present=False)

    nose = landmarks[0]
    l_ear, r_ear = landmarks[7], landmarks[8]
    l_sh, r_sh = landmarks[11], landmarks[12]

    sh_vis = max(_vis(l_sh), _vis(r_sh))
    ear_vis = max(_vis(l_ear), _vis(r_ear))
    nose_vis = _vis(nose)

    if sh_vis < 0.40 or max(ear_vis, nose_vis) < 0.40:
        return PoseMetrics(present=False, confidence=round(min(sh_vis, max(ear_vis, nose_vis)), 2))

    # Weighted shoulder center (x, y, z)
    w_ls = max(_vis(l_sh), 0.05)
    w_rs = max(_vis(r_sh), 0.05)
    sh_x = (l_sh.x * w_ls + r_sh.x * w_rs) / (w_ls + w_rs)
    sh_y = (l_sh.y * w_ls + r_sh.y * w_rs) / (w_ls + w_rs)
    sh_z = (_z(l_sh) * w_ls + _z(r_sh) * w_rs) / (w_ls + w_rs)

    both_ears_vis = _vis(l_ear) >= 0.45 and _vis(r_ear) >= 0.45
    if both_ears_vis:
        w_le, w_re = _vis(l_ear), _vis(r_ear)
        ear_x = (l_ear.x * w_le + r_ear.x * w_re) / (w_le + w_re)
        ear_y = (l_ear.y * w_le + r_ear.y * w_re) / (w_le + w_re)
        ear_z = (_z(l_ear) * w_le + _z(r_ear) * w_re) / (w_le + w_re)
        dom_sh = l_sh if w_le >= w_re else r_sh
        dom_ear = l_ear if w_le >= w_re else r_ear
    elif _vis(l_ear) >= _vis(r_ear):
        ear_x, ear_y, ear_z = l_ear.x, l_ear.y, _z(l_ear)
        dom_sh, dom_ear = l_sh, l_ear
    else:
        ear_x, ear_y, ear_z = r_ear.x, r_ear.y, _z(r_ear)
        dom_sh, dom_ear = r_sh, r_ear

    # Estimate frontality (0.0 = side/45° profile, 1.0 = straight-on facing camera)
    ear_span = abs(l_ear.x - r_ear.x) if both_ears_vis else 0.0
    eye_span = 0.0
    if len(landmarks) > 5 and _vis(landmarks[2]) >= 0.45 and _vis(landmarks[5]) >= 0.45:
        eye_span = math.hypot(landmarks[2].x - landmarks[5].x, landmarks[2].y - landmarks[5].y)

    shoulder_span = math.hypot(l_sh.x - r_sh.x, l_sh.y - r_sh.y)
    frontality = 0.0
    if both_ears_vis and ear_span > 0.02 and nose_vis >= 0.40:
        ear_mid_x = (l_ear.x + r_ear.x) / 2.0
        nose_asym = abs(nose.x - ear_mid_x) / max(0.02, ear_span * 0.5)
        # Straight-on: nose sits close to midpoint between ears (nose_asym near 0) and shoulders are wide
        symmetry_score = max(0.0, min(1.0, 1.0 - nose_asym * 1.15))
        width_score = max(0.0, min(1.0, (shoulder_span / max(0.05, ear_span) - 1.2) / 1.4))
        frontality = round(symmetry_score * 0.75 + width_score * 0.25, 3)

    # Facing direction for profile/45° views (+1 facing right, -1 facing left)
    facing_sign = 1.0
    if nose_vis >= 0.40:
        dir_dx = nose.x - ear_x
        if abs(dir_dx) > 0.01:
            facing_sign = 1.0 if dir_dx >= 0 else -1.0

    # Torso & chair-seating geometry from hips (23, 24)
    ref_scale = shoulder_span
    hips_visible = False
    torso_length = 0.0
    torso_angle_deg = 0.0
    torso_depth_z = 0.0
    hip_y_val = min(1.0, sh_y + max(0.18, shoulder_span * 1.1))

    if len(landmarks) > 24:
        l_hip, r_hip = landmarks[23], landmarks[24]
        if max(_vis(l_hip), _vis(r_hip)) >= 0.40:
            w_lh = max(_vis(l_hip), 0.05)
            w_rh = max(_vis(r_hip), 0.05)
            hip_x = (l_hip.x * w_lh + r_hip.x * w_rh) / (w_lh + w_rh)
            hip_y = (l_hip.y * w_lh + r_hip.y * w_rh) / (w_lh + w_rh)
            hip_z = (_z(l_hip) * w_lh + _z(r_hip) * w_rh) / (w_lh + w_rh)
            torso_h = hip_y - sh_y
            if torso_h > 0.10:
                hips_visible = True
                hip_y_val = float(hip_y)
                torso_length = round(float(torso_h), 4)
                ref_scale = max(shoulder_span, torso_h * 0.65)
                # 2D forward/recline torso angle (great at 45°/side)
                sh_forward_dx = (sh_x - hip_x) * facing_sign
                angle_2d = math.degrees(math.atan2(sh_forward_dx, max(0.02, torso_h)))
                # 3D depth torso lean (great straight-on! More negative sh_z = leaning closer to camera)
                sh_forward_dz = hip_z - sh_z
                torso_depth_z = sh_forward_dz / max(0.12, ref_scale)
                angle_3d = math.degrees(math.atan2(sh_forward_dz * 0.65, max(0.02, torso_h)))
                # Blend smoothly by frontality
                torso_angle_deg = angle_3d * frontality + angle_2d * (1.0 - frontality)

    ref_scale = max(0.12, min(0.65, ref_scale))

    ear_drop = (sh_y - ear_y) / ref_scale
    # Use ear-to-shoulder horizontal offset (NOT nose.x!) so turning your head side-to-side
    # never causes false forward-head triggers!
    head_forward = abs(dom_ear.x - dom_sh.x) / ref_scale
    head_z = ear_z

    # Front-facing depth & perspective head-scale cues
    face_width = max(ear_span, eye_span * 1.65)
    head_scale_ratio = (face_width / max(0.08, shoulder_span)) if face_width > 0.015 else 0.0
    # 3D Z depth: positive when head moves closer to camera than shoulders (MediaPipe -Z is toward camera)
    neck_depth_z = (sh_z - head_z) / ref_scale

    # Angle-agnostic cervical inclination angle
    dx_2d = abs(dom_ear.x - dom_sh.x)
    dz_forward = max(0.0, sh_z - ear_z) * 0.45
    dy_neck = max(0.02, dom_sh.y - dom_ear.y)
    # At angled views rely purely on crisp 2D ear-to-shoulder angle; blend 3D Z only when truly front-facing!
    front_blend = max(0.0, (frontality - 0.50) / 0.50)
    effective_forward = dx_2d * (1.0 - front_blend * 0.65) + dz_forward * front_blend
    neck_angle_deg = math.degrees(math.atan2(effective_forward, dy_neck))

    shoulder_tilt = abs(l_sh.y - r_sh.y) / ref_scale
    head_y = (ear_y * 0.6 + nose.y * 0.4) if nose_vis >= 0.4 else ear_y
    head_pitch = ((nose.y - ear_y) / ref_scale) if nose_vis >= 0.4 else 0.0

    # Symmetric chin/gaze tilt angle (+ degrees = chin tilted UP / looking up; - = looking down)
    chin_tilt_deg = 0.0
    if nose_vis >= 0.40:
        horiz_ref = (
            max(0.03, ref_scale * 0.35)
            if frontality >= 0.50
            else max(0.025, abs(nose.x - dom_ear.x))
        )
        ear_nose_dy = ear_y - nose.y
        chin_tilt_deg = math.degrees(math.atan2(ear_nose_dy, horiz_ref))

    # Detect raised wrist/hand near upper torso or face
    wrist_raised = False
    if len(landmarks) > 16:
        for w_idx in (15, 16):
            w = landmarks[w_idx]
            if _vis(w) >= 0.45:
                if w.y < (sh_y + ref_scale * 0.55) and abs(w.x - sh_x) < ref_scale * 1.4:
                    wrist_raised = True
                    break

    confidence = min(1.0, (sh_vis + max(ear_vis, nose_vis)) / 2.0)

    return PoseMetrics(
        present=True,
        ear_drop=round(ear_drop, 4),
        head_forward=round(head_forward, 4),
        head_scale_ratio=round(head_scale_ratio, 4),
        neck_depth_z=round(neck_depth_z, 4),
        torso_depth_z=round(torso_depth_z, 4),
        shoulder_span=round(shoulder_span, 4),
        frontality=frontality,
        shoulder_tilt=round(shoulder_tilt, 4),
        head_y=round(float(head_y), 4),
        shoulder_x=round(float(sh_x), 4),
        shoulder_y=round(float(sh_y), 4),
        hip_y=round(float(hip_y_val), 4),
        facing_sign=facing_sign,
        neck_angle_deg=round(neck_angle_deg, 2),
        chin_tilt_deg=round(chin_tilt_deg, 2),
        torso_angle_deg=round(torso_angle_deg, 2),
        torso_length=torso_length,
        hips_visible=hips_visible,
        head_pitch=round(float(head_pitch), 4),
        wrist_raised=wrist_raised,
        confidence=round(confidence, 3),
    )


class PostureClassifier:
    """High-finesse posture classifier working both straight-on (3D Z-depth + head-scale)
    and at 45°/side angles, tracking forward-neck, chin-up overcorrection, and chair seating."""

    def __init__(self, calibration: dict[str, Any] | None = None) -> None:
        self.calibration: dict[str, Any] = calibration or {"sitting": None, "standing": None}
        self._smooth: PoseMetrics | None = None
        self._prev_raw: PoseMetrics | None = None
        self._recent_stable: deque[PoseMetrics] = deque(maxlen=10)
        self._last_ts: float | None = None

        self._away_since: float | None = None
        self._moving_until: float = 0.0
        self._activity_candidate: str | None = None
        self._activity_candidate_since: float | None = None
        self._post_transition_grace_until: float = 0.0

        self.posture_state: str = "good"      # good | slouching | away
        self.activity_state: str = "sitting"  # sitting | standing | away
        self.slouch_score: float = 0.0
        self.slouch_debt: float = 0.0
        self.context: str = "settled"
        self.reasons: list[str] = []

        # Dedicated Neck & Chair ergonomic diagnostics
        self.neck_delta_deg: float = 0.0
        self.chin_tilt_delta_deg: float = 0.0
        self.torso_delta_deg: float = 0.0
        self.head_scale_delta_pct: float = 0.0
        self.camera_view: str = "angled"      # front | angled
        self.neck_status: str = "aligned"     # aligned | drifting | forward_head | chin_up
        self.chair_posture: str = "upright"   # upright | chair_slump | hunched_forward | side_lean | standing | away
        self.primary_issue: str = "none"      # none | forward_neck | neck_overextended | chair_slump | hunched_forward | side_lean
        self.chair_detected: bool = False
        self.seated_in_chair: bool | None = None
        self.backrest_drift: bool = False

    def set_calibration(self, calibration: dict[str, Any]) -> None:
        self.calibration = calibration
        self.slouch_debt = 0.0
        self.posture_state = "good" if self._smooth and self._smooth.present else self.posture_state

    @property
    def current_metrics(self) -> PoseMetrics:
        return self._smooth if self._smooth is not None else PoseMetrics(present=False)

    def snapshot_for_calibration(self) -> dict[str, float] | None:
        samples = list(self._recent_stable)
        if not samples:
            if self._smooth is None or not self._smooth.present:
                return None
            samples = [self._smooth]
        return {
            "ear_drop": round(statistics.median(s.ear_drop for s in samples), 4),
            "head_forward": round(statistics.median(s.head_forward for s in samples), 4),
            "head_scale_ratio": round(statistics.median(s.head_scale_ratio for s in samples), 4),
            "neck_depth_z": round(statistics.median(s.neck_depth_z for s in samples), 4),
            "torso_depth_z": round(statistics.median(s.torso_depth_z for s in samples), 4),
            "shoulder_span": round(statistics.median(s.shoulder_span for s in samples), 4),
            "frontality": round(statistics.median(s.frontality for s in samples), 3),
            "shoulder_tilt": round(statistics.median(s.shoulder_tilt for s in samples), 4),
            "head_y": round(statistics.median(s.head_y for s in samples), 4),
            "shoulder_y": round(statistics.median(s.shoulder_y for s in samples), 4),
            "neck_angle_deg": round(statistics.median(s.neck_angle_deg for s in samples), 2),
            "chin_tilt_deg": round(statistics.median(s.chin_tilt_deg for s in samples), 2),
            "torso_angle_deg": round(statistics.median(s.torso_angle_deg for s in samples), 2),
            "torso_length": round(statistics.median(s.torso_length for s in samples), 4),
            "head_pitch": round(statistics.median(s.head_pitch for s in samples), 4),
        }

    def update(
        self,
        raw: PoseMetrics,
        sensitivity: float = 0.45,
        slouch_grace_seconds: float = 12.0,
        recovery_seconds: float = 3.5,
        activity_context: str = "working",
        leeway_mode: str = "normal",
        strict_neck_guard: bool = True,
        chair_box: tuple[float, float, float, float] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = now if now is not None else time.monotonic()
        dt = max(0.05, min(1.5, (ts - self._last_ts) if self._last_ts is not None else 0.2))
        self._last_ts = ts

        if not raw.present:
            if self._away_since is None:
                self._away_since = ts
            if ts - self._away_since >= 4.0:
                self.posture_state = "away"
                self.activity_state = "away"
                self.slouch_score = 0.0
                self.slouch_debt = 0.0
                self.context = "away"
                self.neck_status = "aligned"
                self.chair_posture = "away"
                self.primary_issue = "none"
                self.reasons = ["away_from_desk"]
                self._activity_candidate = None
                self._activity_candidate_since = None
            return self._state_dict()

        self._away_since = None

        # 1. Calm EMA smoothing FIRST, then velocity gating on smoothed coordinates
        # (prevents normal 5 FPS MediaPipe landmark jitter from ever locking ctx="moving"!)
        prev_smooth_hy = self._smooth.head_y if (self._smooth and self._smooth.present) else raw.head_y
        prev_smooth_sy = self._smooth.shoulder_y if (self._smooth and self._smooth.present) else raw.shoulder_y

        alpha = 0.25
        if self._smooth is None or not self._smooth.present:
            self._smooth = PoseMetrics(**raw.to_dict())
        else:
            s = self._smooth
            self._smooth = PoseMetrics(
                present=True,
                ear_drop=round(s.ear_drop * (1 - alpha) + raw.ear_drop * alpha, 4),
                head_forward=round(s.head_forward * (1 - alpha) + raw.head_forward * alpha, 4),
                head_scale_ratio=round(s.head_scale_ratio * (1 - alpha) + raw.head_scale_ratio * alpha, 4),
                neck_depth_z=round(s.neck_depth_z * (1 - alpha) + raw.neck_depth_z * alpha, 4),
                torso_depth_z=round(s.torso_depth_z * (1 - alpha) + raw.torso_depth_z * alpha, 4),
                shoulder_span=round(s.shoulder_span * (1 - alpha) + raw.shoulder_span * alpha, 4),
                frontality=round(s.frontality * (1 - alpha) + raw.frontality * alpha, 3),
                shoulder_tilt=round(s.shoulder_tilt * (1 - alpha) + raw.shoulder_tilt * alpha, 4),
                head_y=round(s.head_y * (1 - alpha) + raw.head_y * alpha, 4),
                shoulder_x=round(s.shoulder_x * (1 - alpha) + raw.shoulder_x * alpha, 4),
                shoulder_y=round(s.shoulder_y * (1 - alpha) + raw.shoulder_y * alpha, 4),
                hip_y=round(s.hip_y * (1 - alpha) + raw.hip_y * alpha, 4),
                facing_sign=raw.facing_sign,
                neck_angle_deg=round(s.neck_angle_deg * (1 - alpha) + raw.neck_angle_deg * alpha, 2),
                chin_tilt_deg=round(s.chin_tilt_deg * (1 - alpha) + raw.chin_tilt_deg * alpha, 2),
                torso_angle_deg=round(s.torso_angle_deg * (1 - alpha) + raw.torso_angle_deg * alpha, 2),
                torso_length=round(s.torso_length * (1 - alpha) + raw.torso_length * alpha, 4),
                hips_visible=raw.hips_visible,
                head_pitch=round(s.head_pitch * (1 - alpha) + raw.head_pitch * alpha, 4),
                wrist_raised=raw.wrist_raised,
                confidence=round(s.confidence * (1 - alpha) + raw.confidence * alpha, 3),
            )

        m = self._smooth
        smooth_speed = (abs(m.head_y - prev_smooth_hy) + abs(m.shoulder_y - prev_smooth_sy)) / max(0.15, dt)
        is_moving = smooth_speed > 0.24
        if is_moving:
            self._moving_until = max(self._moving_until, ts + 0.6)
        self._prev_raw = PoseMetrics(**raw.to_dict())

        self.camera_view = "front" if m.frontality >= 0.55 else "angled"
        if not is_moving and ts >= self._moving_until:
            self._recent_stable.append(m)

        sit_cal = self.calibration.get("sitting")
        stand_cal = self.calibration.get("standing")

        # 2. Physical Chair Geometry (seated-in-chair vs standing-clear & backrest drift)
        self.chair_detected = chair_box is not None
        self.seated_in_chair = None
        self.backrest_drift = False
        chair_suggests: str | None = None

        if chair_box is not None:
            cx1, cy1, cx2, cy2 = chair_box
            cw = max(0.05, cx2 - cx1)
            ch = max(0.05, cy2 - cy1)
            x_in_chair = (cx1 - 0.10) <= m.shoulder_x <= (cx2 + 0.10)
            standing_clear = (m.hips_visible and m.hip_y < cy1 - 0.02) or (
                m.shoulder_y < cy1 - 0.18
            )
            seated_overlap = (
                x_in_chair
                and not standing_clear
                and m.shoulder_y >= (cy1 - 0.14)
                and m.hip_y >= (cy1 - 0.04)
                and m.shoulder_y <= (cy2 + 0.08)
            )
            if seated_overlap:
                self.seated_in_chair = True
                chair_suggests = "sitting"
                if m.frontality < 0.55:
                    pos_in_chair = (
                        (m.shoulder_x - cx1) / cw
                        if m.facing_sign >= 0
                        else (cx2 - m.shoulder_x) / cw
                    )
                    if pos_in_chair > 0.78 and ch > 0.15:
                        self.backrest_drift = True
            elif standing_clear:
                self.seated_in_chair = False
                chair_suggests = "standing"

        # 3. Settled sitting vs standing detection
        if sit_cal and stand_cal:
            if "shoulder_y" in sit_cal and "shoulder_y" in stand_cal:
                cur_alt = m.shoulder_y * 0.55 + m.head_y * 0.45
                sit_alt = float(sit_cal["shoulder_y"]) * 0.55 + float(sit_cal["head_y"]) * 0.45
                stand_alt = float(stand_cal["shoulder_y"]) * 0.55 + float(stand_cal["head_y"]) * 0.45
            else:
                cur_alt = m.head_y
                sit_alt = float(sit_cal["head_y"])
                stand_alt = float(stand_cal["head_y"])

            midpoint = (sit_alt + stand_alt) / 2.0
            span = abs(sit_alt - stand_alt)
            band = max(0.03, span * 0.22)
            if span < 0.06 and chair_suggests is not None:
                desired_activity = chair_suggests
            elif self.activity_state == "standing":
                desired_activity = "standing" if cur_alt < (midpoint + band) else "sitting"
            else:
                desired_activity = "standing" if cur_alt < (midpoint - band) else "sitting"
        elif chair_suggests is not None:
            desired_activity = chair_suggests
        elif sit_cal:
            desired_activity = "standing" if m.head_y < (float(sit_cal["head_y"]) - 0.14) else "sitting"
        else:
            desired_activity = "standing" if m.head_y < 0.24 else "sitting"

        if self.activity_state == "away":
            self.activity_state = desired_activity
            self.posture_state = "good"
            self.slouch_debt = 0.0
            self._post_transition_grace_until = ts + 2.5
        elif desired_activity != self.activity_state:
            if self._activity_candidate != desired_activity:
                self._activity_candidate = desired_activity
                self._activity_candidate_since = ts
            elif ts - (self._activity_candidate_since or ts) >= 2.2:
                self.activity_state = desired_activity
                self._activity_candidate = None
                self._activity_candidate_since = None
                self._post_transition_grace_until = ts + 2.5
                self.slouch_debt = max(0.0, self.slouch_debt - 0.5)
        else:
            self._activity_candidate = None
            self._activity_candidate_since = None

        # 4. Angle-Agnostic Neck & Chair Ergonomics (2D profile + 3D front-facing depth & head-scale!)
        baseline = stand_cal if (self.activity_state == "standing" and stand_cal) else sit_cal
        sens_clamped = max(0.0, min(1.0, float(sensitivity)))
        tol_mult = 1.45 - 0.80 * sens_clamped
        neck_mult = tol_mult * (0.78 if strict_neck_guard else 1.0)
        is_front = m.frontality >= 0.50

        reasons: list[str] = []
        issue_scores: dict[str, float] = {
            "forward_neck": 0.0,
            "neck_overextended": 0.0,
            "chair_slump": 0.0,
            "hunched_forward": 0.0,
            "side_lean": 0.0,
        }
        shoulder_slumped = False
        self.head_scale_delta_pct = 0.0

        if baseline:
            base_drop = max(0.30, float(baseline["ear_drop"]))
            base_fwd = float(baseline["head_forward"])
            base_head_scale = float(baseline.get("head_scale_ratio", 0.0))
            base_neck_z = float(baseline.get("neck_depth_z", 0.0))
            base_torso_z = float(baseline.get("torso_depth_z", 0.0))
            base_sh_span = float(baseline.get("shoulder_span", 0.0))
            base_tilt = float(baseline["shoulder_tilt"])
            base_neck = float(baseline["neck_angle_deg"])
            base_chin = float(baseline.get("chin_tilt_deg", 0.0))
            base_sh_y = float(baseline.get("shoulder_y", m.shoulder_y))
            base_torso_deg = float(baseline.get("torso_angle_deg", 0.0))
            base_torso_len = float(baseline.get("torso_length", 0.0))
            base_pitch = float(baseline.get("head_pitch", 0.0))

            drop_ratio = (base_drop - m.ear_drop) / base_drop
            fwd_delta = m.head_forward - base_fwd
            neck_delta = m.neck_angle_deg - base_neck
            chin_delta = m.chin_tilt_deg - base_chin
            tilt_delta = m.shoulder_tilt - base_tilt
            sh_y_drop = m.shoulder_y - base_sh_y
            torso_delta = m.torso_angle_deg - base_torso_deg
            pitch_delta = m.head_pitch - base_pitch

            # Front-facing 3D depth & perspective scale deltas
            neck_z_delta = m.neck_depth_z - base_neck_z
            torso_z_delta = m.torso_depth_z - base_torso_z
            head_scale_ratio_delta = (
                (m.head_scale_ratio - base_head_scale) / base_head_scale
                if (base_head_scale > 0.12 and m.head_scale_ratio > 0.12)
                else 0.0
            )
            sh_span_ratio_delta = (
                (m.shoulder_span - base_sh_span) / base_sh_span
                if (base_sh_span > 0.10 and m.shoulder_span > 0.10)
                else 0.0
            )
            self.head_scale_delta_pct = round(head_scale_ratio_delta * 100.0, 1)

            self.neck_delta_deg = round(neck_delta, 1)
            self.chin_tilt_delta_deg = round(chin_delta, 1)
            self.torso_delta_deg = round(torso_delta, 1)

            neck_thresh = 14.0 * neck_mult
            chin_up_thresh = 13.0 * neck_mult
            fwd_thresh = 0.24 * neck_mult
            scale_fwd_thresh = 0.16 * neck_mult   # +16% apparent head-to-shoulder growth = forward head
            neck_z_thresh = 0.28 * neck_mult      # 3D Z forward shift toward lens
            drop_thresh = 0.20 * tol_mult
            tilt_thresh = 0.18 * tol_mult
            torso_hunch_thresh = 14.0 * tol_mult
            torso_recline_thresh = -13.0 * tol_mult

            # A. Forward Neck / Cervical Alignment (corroborated — no single-jitter false alarms!)
            neck_sig = 0.0
            if not is_front:
                # At 45°/side angle: neck_delta_deg is primary; fwd_delta alone cannot fire unless neck angle also drifted >= 7°
                if neck_delta > neck_thresh * 0.72:
                    neck_sig = max(neck_sig, min(1.0, (neck_delta / neck_thresh) * 0.62))
                if neck_delta > 7.0 and fwd_delta > fwd_thresh * 0.78:
                    neck_sig = max(neck_sig, min(1.0, (fwd_delta / fwd_thresh) * 0.58))
                if neck_delta > neck_thresh and (fwd_delta > fwd_thresh * 0.65 or drop_ratio > 0.12):
                    neck_sig = min(1.0, neck_sig + 0.18)
            else:
                # Straight-on front view: require perspective head-scale + depth/drop agreement
                front_scale_hit = head_scale_ratio_delta > scale_fwd_thresh * 0.80
                front_z_hit = neck_z_delta > neck_z_thresh * 0.80
                if front_scale_hit and (front_z_hit or drop_ratio > 0.10 or neck_delta > 8.0):
                    neck_sig = max(
                        min(1.0, (head_scale_ratio_delta / scale_fwd_thresh) * 0.64),
                        min(1.0, (neck_z_delta / neck_z_thresh) * 0.58) if front_z_hit else 0.0,
                    )
                    neck_sig = min(1.0, neck_sig + 0.14)
                elif front_scale_hit or front_z_hit:
                    # Single cue only marks "drifting" (0.42), never false-triggers alert alone!
                    neck_sig = 0.42
            issue_scores["forward_neck"] = round(neck_sig, 3)

            # Chin-Up / Hyperextension Overcorrection (requires chin_delta > threshold AND not looking down!)
            chin_up_sig = 0.0
            if chin_delta > chin_up_thresh * 0.75:
                chin_up_sig = max(chin_up_sig, min(1.0, (chin_delta / chin_up_thresh) * 0.62))
            if chin_delta > 6.0 and pitch_delta < -0.12 * neck_mult:
                chin_up_sig = max(chin_up_sig, min(1.0, (abs(pitch_delta) / (0.12 * neck_mult)) * 0.60))
            issue_scores["neck_overextended"] = round(chin_up_sig, 3)

            if chin_up_sig >= 0.58 and chin_up_sig >= neck_sig:
                self.neck_status = "chin_up"
                reasons.append("neck_overextended")
            elif neck_sig >= 0.58:
                self.neck_status = "forward_head"
                reasons.append("forward_neck")
            elif max(neck_sig, chin_up_sig) >= 0.36:
                self.neck_status = "drifting"
            else:
                self.neck_status = "aligned"

            # B. Chair Seating / Torso Alignment (angled + front-facing Z-depth & shoulder-scale!)
            if sh_y_drop > 0.042 * tol_mult or drop_ratio > drop_thresh:
                shoulder_slumped = True

            slump_sig = 0.0
            if drop_ratio > drop_thresh:
                slump_sig = max(slump_sig, min(1.0, (drop_ratio / drop_thresh) * 0.58))
            if sh_y_drop > 0.045 * tol_mult:
                slump_sig = max(slump_sig, min(1.0, (sh_y_drop / (0.045 * tol_mult)) * 0.56))
            if m.hips_visible and base_torso_len > 0.12:
                torso_compress = (base_torso_len - m.torso_length) / base_torso_len
                if torso_compress > 0.16 * tol_mult:
                    slump_sig = max(slump_sig, min(1.0, (torso_compress / (0.16 * tol_mult)) * 0.62))
            if m.hips_visible and torso_delta < torso_recline_thresh:
                slump_sig = max(slump_sig, min(1.0, (abs(torso_delta) / abs(torso_recline_thresh)) * 0.60))
            # Front-facing chair recline / slide-back: shoulders narrow & move away in Z while dropping in Y
            if is_front and sh_span_ratio_delta < -0.10 * tol_mult and (
                torso_z_delta < -0.18 * tol_mult or sh_y_drop > 0.028 * tol_mult
            ):
                slump_sig = max(slump_sig, min(1.0, (abs(sh_span_ratio_delta) / (0.12 * tol_mult)) * 0.62))
            if self.backrest_drift and slump_sig >= 0.30:
                slump_sig = min(1.0, slump_sig + 0.16)
            issue_scores["chair_slump"] = round(slump_sig, 3)

            # Hunched forward over desk (angled torso lean OR front-facing shoulders widening + Z moving closer)
            hunch_sig = 0.0
            if m.hips_visible and torso_delta > torso_hunch_thresh:
                hunch_sig = max(hunch_sig, min(1.0, (torso_delta / torso_hunch_thresh) * 0.62))
            if is_front and sh_span_ratio_delta > 0.14 * tol_mult and torso_z_delta > 0.18 * tol_mult:
                hunch_sig = max(hunch_sig, min(1.0, (sh_span_ratio_delta / (0.14 * tol_mult)) * 0.60))
            issue_scores["hunched_forward"] = round(hunch_sig, 3)

            # Sideways armrest / one-hip lean
            if tilt_delta > tilt_thresh:
                issue_scores["side_lean"] = round(min(1.0, (tilt_delta / tilt_thresh) * 0.56), 3)

            is_phone_or_glance = bool(
                m.wrist_raised
                or (pitch_delta > 0.16 and not shoulder_slumped and fwd_delta < fwd_thresh * 1.45)
            )
        else:
            self.neck_delta_deg = round(max(0.0, m.neck_angle_deg - 16.0), 1)
            self.chin_tilt_delta_deg = round(m.chin_tilt_deg, 1)
            self.torso_delta_deg = round(m.torso_angle_deg, 1)

            neck_thresh = 30.0 * neck_mult
            chin_up_thresh = 14.0 * neck_mult
            if m.neck_angle_deg > neck_thresh * 0.75:
                issue_scores["forward_neck"] = round(
                    min(1.0, (m.neck_angle_deg - neck_thresh * 0.6) / 18.0), 3
                )
            if not is_front and m.head_forward > 0.44 * neck_mult:
                issue_scores["forward_neck"] = round(
                    max(issue_scores["forward_neck"], min(1.0, (m.head_forward - 0.30) * 2.2)), 3
                )
            if is_front and m.neck_depth_z > 0.55 * neck_mult:
                issue_scores["forward_neck"] = round(
                    max(issue_scores["forward_neck"], min(1.0, (m.neck_depth_z - 0.35) * 2.0)), 3
                )
            if m.chin_tilt_deg > chin_up_thresh * 0.75:
                issue_scores["neck_overextended"] = round(
                    min(1.0, (m.chin_tilt_deg / chin_up_thresh) * 0.64), 3
                )
            self.neck_status = (
                "chin_up"
                if issue_scores["neck_overextended"] >= 0.58 and issue_scores["neck_overextended"] >= issue_scores["forward_neck"]
                else "forward_head"
                if issue_scores["forward_neck"] >= 0.58
                else "drifting"
                if max(issue_scores["forward_neck"], issue_scores["neck_overextended"]) >= 0.36
                else "aligned"
            )

            if m.ear_drop < 0.42 / tol_mult:
                shoulder_slumped = True
                issue_scores["chair_slump"] = round(
                    min(1.0, ((0.42 / tol_mult) - m.ear_drop) * 2.6), 3
                )
            if m.hips_visible and m.torso_angle_deg < -14.0 * tol_mult:
                issue_scores["chair_slump"] = round(
                    max(issue_scores["chair_slump"], min(1.0, abs(m.torso_angle_deg) / 22.0)), 3
                )
            if m.hips_visible and m.torso_angle_deg > 16.0 * tol_mult:
                issue_scores["hunched_forward"] = round(min(1.0, m.torso_angle_deg / 24.0), 3)
            if m.shoulder_tilt > 0.24 * tol_mult:
                issue_scores["side_lean"] = round(
                    min(1.0, (m.shoulder_tilt - 0.24 * tol_mult) * 2.8), 3
                )
            is_phone_or_glance = bool(m.wrist_raised or (m.head_pitch > 0.22 and not shoulder_slumped))

        # Populate readable chair posture label
        if self.activity_state == "standing":
            self.chair_posture = "standing"
        elif issue_scores["chair_slump"] >= 0.52:
            self.chair_posture = "chair_slump"
            reasons.append("chair_slump")
        elif issue_scores["hunched_forward"] >= 0.52:
            self.chair_posture = "hunched_forward"
            reasons.append("hunched_forward")
        elif issue_scores["side_lean"] >= 0.52:
            self.chair_posture = "side_lean"
            reasons.append("side_lean")
        else:
            self.chair_posture = "upright"

        # Determine dominant ergonomic issue & combined slouch score
        ranked = sorted(issue_scores.items(), key=lambda kv: kv[1], reverse=True)
        top_issue, top_score = ranked[0]
        second_score = ranked[1][1]

        if top_score < 0.35:
            score = 0.0
            self.primary_issue = "none"
        else:
            if second_score >= 0.30:
                score = min(1.0, top_score * 0.78 + second_score * 0.38)
            else:
                score = top_score
            self.primary_issue = top_issue if score >= 0.50 else "none"

        self.slouch_score = round(min(1.0, score), 3)
        self.reasons = reasons

        # 5. Motion gating, activity leeway & leaky-bucket hysteresis
        grace = max(1.0, float(slouch_grace_seconds))
        recov = max(0.8, float(recovery_seconds))

        if ts < self._post_transition_grace_until:
            self.context = "transitioning"
            self.slouch_debt = max(0.0, self.slouch_debt - (dt / (recov * 2.0)))
        elif leeway_mode == "pause" or activity_context in ("eating", "drinking", "stretching"):
            self.context = activity_context
            self.slouch_debt = max(0.0, self.slouch_debt - (dt / recov))
            if self.posture_state == "slouching" and self.slouch_debt <= 0.0:
                self.posture_state = "good"
        elif is_moving or ts < self._moving_until:
            self.context = "moving"
            # Motion pauses slouch ACCUMULATION, but NEVER blocks RECOVERY when you sit straight!
            if self.slouch_score <= 0.42:
                self.slouch_debt = max(0.0, self.slouch_debt - (dt / recov))
                if self.posture_state == "slouching" and self.slouch_debt <= 0.0:
                    self.posture_state = "good"
        else:
            relaxed_ctx = (
                leeway_mode == "relaxed"
                or activity_context in ("phone", "reading")
                or is_phone_or_glance
            )
            if activity_context in ("phone", "reading"):
                self.context = activity_context
            elif is_phone_or_glance and self.slouch_score >= 0.34:
                self.context = "phone_or_glance"
            else:
                self.context = "settled"

            enter_thresh = 0.58
            exit_thresh = 0.42

            if self.slouch_score >= enter_thresh:
                leeway_mult = 3.5 if relaxed_ctx else 1.0
                self.slouch_debt = min(1.0, self.slouch_debt + (dt / (grace * leeway_mult)))
            elif self.slouch_score <= exit_thresh:
                self.slouch_debt = max(0.0, self.slouch_debt - (dt / recov))
            else:
                # Deadband (0.42..0.58): gently decay debt so borderline postures never stay stuck!
                self.slouch_debt = max(0.0, self.slouch_debt - (dt / (grace * 1.5)))

            if self.posture_state != "slouching" and self.slouch_debt >= 1.0:
                self.posture_state = "slouching"
            elif self.posture_state == "slouching" and self.slouch_debt <= 0.0:
                self.posture_state = "good"

        self.slouch_debt = round(self.slouch_debt, 3)
        return self._state_dict()

    def _state_dict(self) -> dict[str, Any]:
        return {
            "posture_state": self.posture_state,
            "activity_state": self.activity_state,
            "slouch_score": self.slouch_score,
            "slouch_debt": self.slouch_debt,
            "context": self.context,
            "camera_view": self.camera_view,
            "head_scale_delta_pct": self.head_scale_delta_pct,
            "neck_delta_deg": self.neck_delta_deg,
            "chin_tilt_delta_deg": self.chin_tilt_delta_deg,
            "torso_delta_deg": self.torso_delta_deg,
            "neck_status": self.neck_status,
            "chair_posture": self.chair_posture,
            "chair_detected": self.chair_detected,
            "seated_in_chair": self.seated_in_chair,
            "backrest_drift": self.backrest_drift,
            "primary_issue": self.primary_issue,
            "reasons": list(self.reasons),
            "metrics": self.current_metrics.to_dict(),
        }
