from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

PHONE_OBJECTS = {"cell phone", "remote"}
DRINK_OBJECTS = {"cup", "bottle", "wine glass"}
FOOD_OBJECTS = {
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
}
READING_OBJECTS = {"book"}


@dataclass
class DetectedObject:
    label: str
    score: float
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, w, h in source frame pixels
    norm_bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # x1, y1, x2, y2 in 0..1

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "score": round(self.score, 2),
        }


@dataclass
class PoseGestures:
    hand_near_mouth: bool = False
    hand_near_ear: bool = False
    hands_above_head: bool = False
    both_hands_chest: bool = False


@dataclass
class ActivitySnapshot:
    activity: str = "working"      # working | phone | eating | drinking | stretching | reading | away
    label: str = "Desk Work"
    confidence: float = 0.0
    leeway_mode: str = "normal"    # normal | relaxed | pause
    detected_objects: list[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


ACTIVITY_LABELS: dict[str, str] = {
    "working": "Desk Work",
    "phone": "Using Phone",
    "eating": "Eating / Snacking",
    "drinking": "Hydrating",
    "stretching": "Stretching",
    "reading": "Reading",
    "away": "Away",
}


def _vis(lm: Any) -> float:
    return float(getattr(lm, "visibility", 1.0) or 0.0)


def extract_pose_gestures(landmarks: Sequence[Any] | None) -> PoseGestures:
    """Derive upper-body gesture cues (eating/drinking, phone call, stretching) from 33 landmarks."""
    if not landmarks or len(landmarks) < 17:
        return PoseGestures()

    nose = landmarks[0]
    l_ear, r_ear = landmarks[7], landmarks[8]
    l_sh, r_sh = landmarks[11], landmarks[12]
    l_wr, r_wr = landmarks[15], landmarks[16]

    sh_span = max(0.12, math.hypot(l_sh.x - r_sh.x, l_sh.y - r_sh.y))
    sh_y = (l_sh.y + r_sh.y) / 2.0
    sh_x = (l_sh.x + r_sh.x) / 2.0

    # Estimate mouth position slightly below nose
    mouth_x = nose.x
    mouth_y = nose.y + sh_span * 0.18
    nose_ok = _vis(nose) >= 0.40

    hand_near_mouth = False
    hand_near_ear = False
    wrists_above = 0
    wrists_chest = 0

    for w in (l_wr, r_wr):
        if _vis(w) < 0.42:
            continue
        if nose_ok:
            if math.hypot(w.x - mouth_x, w.y - mouth_y) < sh_span * 0.55:
                hand_near_mouth = True
            for ear in (l_ear, r_ear):
                if _vis(ear) >= 0.40 and math.hypot(w.x - ear.x, w.y - ear.y) < sh_span * 0.42:
                    hand_near_ear = True
            if w.y < min(nose.y, l_ear.y, r_ear.y) - sh_span * 0.08:
                wrists_above += 1
        # Chest/front-of-body zone typical of holding a phone in front of you
        if (sh_y - sh_span * 0.15) <= w.y <= (sh_y + sh_span * 0.85) and abs(w.x - sh_x) < sh_span * 1.15:
            wrists_chest += 1

    return PoseGestures(
        hand_near_mouth=hand_near_mouth,
        hand_near_ear=hand_near_ear,
        hands_above_head=wrists_above >= 2,
        both_hands_chest=wrists_chest >= 2,
    )


class ActivityAnalyzer:
    """Fuses periodic EfficientDet object detections with pose gestures and temporal stickiness."""

    def __init__(self) -> None:
        self._object_memory: dict[str, tuple[float, float]] = {}  # label -> (last_seen_ts, best_recent_score)
        self._mouth_cycles: deque[float] = deque()
        self._was_hand_near_mouth: bool = False
        self._current_activity: str = "working"
        self._activity_hold_until: float = 0.0
        self._stretch_since: float | None = None
        self._ear_hold_since: float | None = None
        self._snapshot = ActivitySnapshot()

    @property
    def snapshot(self) -> ActivitySnapshot:
        return self._snapshot

    def update(
        self,
        present: bool,
        gestures: PoseGestures | None = None,
        objects: Sequence[DetectedObject] | None = None,
        head_pitch: float = 0.0,
        wrist_raised: bool = False,
        now: float | None = None,
    ) -> ActivitySnapshot:
        ts = now if now is not None else time.monotonic()

        if not present:
            self._current_activity = "away"
            self._stretch_since = None
            self._ear_hold_since = None
            self._snapshot = ActivitySnapshot(
                activity="away",
                label=ACTIVITY_LABELS["away"],
                confidence=1.0,
                leeway_mode="pause",
                detected_objects=[],
                reason="no_person_detected",
            )
            return self._snapshot

        # 1. Refresh object memory (sticky for 7s so brief occlusion never flickers)
        if objects is not None:
            for obj in objects:
                if obj.score >= 0.34:
                    self._object_memory[obj.label] = (ts, obj.score)

        # Prune stale objects (> 7s old)
        stale = [lbl for lbl, (seen_at, _) in self._object_memory.items() if ts - seen_at > 7.0]
        for lbl in stale:
            self._object_memory.pop(lbl, None)

        active_objects = sorted(
            self._object_memory.keys(),
            key=lambda k: self._object_memory[k][1],
            reverse=True,
        )

        g = gestures or PoseGestures()

        # 2. Track hand-to-mouth cycles (strong pose cue for eating/snacking even if fork/food is occluded)
        if g.hand_near_mouth and not self._was_hand_near_mouth:
            self._mouth_cycles.append(ts)
        self._was_hand_near_mouth = g.hand_near_mouth
        while self._mouth_cycles and ts - self._mouth_cycles[0] > 22.0:
            self._mouth_cycles.popleft()

        # Track sustained stretch or phone-to-ear
        if g.hands_above_head:
            if self._stretch_since is None:
                self._stretch_since = ts
        else:
            self._stretch_since = None

        if g.hand_near_ear:
            if self._ear_hold_since is None:
                self._ear_hold_since = ts
        else:
            self._ear_hold_since = None

        # 3. Classify context priority: stretching > eating > drinking > phone > reading > working
        candidate = "working"
        conf = 0.80
        reason = "standard_desk_posture"

        food_hits = [o for o in active_objects if o in FOOD_OBJECTS]
        drink_hits = [o for o in active_objects if o in DRINK_OBJECTS]
        phone_hits = [o for o in active_objects if o in PHONE_OBJECTS]
        read_hits = [o for o in active_objects if o in READING_OBJECTS]

        if self._stretch_since is not None and (ts - self._stretch_since) >= 0.8:
            candidate = "stretching"
            conf = 0.90
            reason = "hands_raised_stretch"
        elif food_hits:
            candidate = "eating"
            conf = max(self._object_memory[o][1] for o in food_hits)
            reason = f"detected_{food_hits[0].replace(' ', '_')}"
        elif len(self._mouth_cycles) >= 2 and not phone_hits:
            candidate = "eating"
            conf = 0.72
            reason = "repeated_hand_to_mouth"
        elif drink_hits and (g.hand_near_mouth or wrist_raised):
            candidate = "drinking"
            conf = max(self._object_memory[o][1] for o in drink_hits)
            reason = f"drinking_from_{drink_hits[0].replace(' ', '_')}"
        elif phone_hits:
            candidate = "phone"
            conf = max(self._object_memory[o][1] for o in phone_hits)
            reason = "detected_cell_phone"
        elif self._ear_hold_since is not None and (ts - self._ear_hold_since) >= 1.5:
            candidate = "phone"
            conf = 0.75
            reason = "phone_call_gesture"
        elif g.both_hands_chest and head_pitch > 0.14:
            candidate = "phone"
            conf = 0.68
            reason = "hands_chest_head_down"
        elif read_hits:
            candidate = "reading"
            conf = max(self._object_memory[o][1] for o in read_hits)
            reason = "detected_book"

        # 4. Apply temporal hold so detected activities feel steady and calm
        if candidate != "working":
            self._current_activity = candidate
            hold_sec = 7.0 if candidate == "eating" else 4.5 if candidate in ("phone", "drinking", "reading") else 3.0
            self._activity_hold_until = max(self._activity_hold_until, ts + hold_sec)
        elif ts >= self._activity_hold_until:
            self._current_activity = "working"

        leeway_map = {
            "eating": "pause",
            "drinking": "pause",
            "stretching": "pause",
            "phone": "relaxed",
            "reading": "relaxed",
            "working": "normal",
            "away": "pause",
        }

        self._snapshot = ActivitySnapshot(
            activity=self._current_activity,
            label=ACTIVITY_LABELS.get(self._current_activity, "Desk Work"),
            confidence=round(float(conf), 2),
            leeway_mode=leeway_map.get(self._current_activity, "normal"),
            detected_objects=active_objects[:5],
            reason=reason,
        )
        return self._snapshot
