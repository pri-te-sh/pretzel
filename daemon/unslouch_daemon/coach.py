from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class ExerciseSpec:
    id: str
    name: str
    emoji: str
    target: str
    kind: str           # "hold" | "reps"
    target_value: float # seconds for hold, count for reps
    instruction: str
    form_hint: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


EXERCISES: list[ExerciseSpec] = [
    ExerciseSpec(
        id="overhead_reach",
        name="Overhead Sky Reach",
        emoji="🙌",
        target="Spine & Shoulders",
        kind="hold",
        target_value=8.0,
        instruction="Raise both arms straight overhead and reach tall for 8 seconds.",
        form_hint="Lift both hands higher above your head!",
    ),
    ExerciseSpec(
        id="chest_opener",
        name="Cactus Chest Opener",
        emoji="🌵",
        target="Upper Back & Chest",
        kind="hold",
        target_value=8.0,
        instruction="Lift elbows to shoulder height in a goalpost shape and squeeze shoulder blades back.",
        form_hint="Raise both elbows to shoulder height and open your arms wide!",
    ),
    ExerciseSpec(
        id="chin_tucks",
        name="Level Chin Tucks",
        emoji="🎯",
        target="Cervical Neck Alignment",
        kind="hold",
        target_value=8.0,
        instruction="Gently glide your ears back over your shoulders while keeping your chin level.",
        form_hint="Pull your head gently back without tilting your chin up!",
    ),
    ExerciseSpec(
        id="shoulder_shrugs",
        name="Shoulder Shrug & Drop",
        emoji="💪",
        target="Neck & Upper Traps",
        kind="reps",
        target_value=5.0,
        instruction="Lift both shoulders up toward your ears, then drop them completely relaxed—5 reps.",
        form_hint="Shrug both shoulders high toward your ears, then relax all the way down!",
    ),
    ExerciseSpec(
        id="neck_side_tilts",
        name="Gentle Neck Side Tilts",
        emoji="🧘",
        target="Side Neck Mobility",
        kind="reps",
        target_value=4.0,
        instruction="Gently tilt one ear toward your shoulder, pause, then tilt to the other side—4 tilts.",
        form_hint="Tilt your ear gently toward your shoulder while keeping shoulders level!",
    ),
]

EXERCISE_BY_ID: dict[str, ExerciseSpec] = {ex.id: ex for ex in EXERCISES}
DEFAULT_ROUTINE_IDS = ["overhead_reach", "chest_opener", "chin_tucks"]


def _vis(lm: Any) -> float:
    return float(getattr(lm, "visibility", 1.0) or 0.0)


@dataclass
class FormEvaluation:
    in_position: bool
    rep_phase: str = "neutral"  # neutral | peak | left | right
    quality: float = 0.0        # 0..1
    feedback: str = ""


def extract_coach_signals(landmarks: Sequence[Any] | None) -> dict[str, Any]:
    """Extract normalized upper-body signals used by vision-based exercise recognition."""
    if not landmarks or len(landmarks) < 17:
        return {"present": False}

    nose = landmarks[0]
    l_ear, r_ear = landmarks[7], landmarks[8]
    l_sh, r_sh = landmarks[11], landmarks[12]
    l_el, r_el = landmarks[13], landmarks[14]
    l_wr, r_wr = landmarks[15], landmarks[16]

    if max(_vis(l_sh), _vis(r_sh)) < 0.40:
        return {"present": False}

    sh_y = (l_sh.y + r_sh.y) / 2.0
    sh_span = max(0.12, math.hypot(l_sh.x - r_sh.x, l_sh.y - r_sh.y))
    ear_y = (
        (l_ear.y + r_ear.y) / 2.0
        if (_vis(l_ear) >= 0.35 and _vis(r_ear) >= 0.35)
        else (l_ear.y if _vis(l_ear) >= _vis(r_ear) else r_ear.y)
    )
    head_top_ref = min(nose.y, ear_y)

    # 1. Both wrists raised overhead
    wrists_visible = _vis(l_wr) >= 0.40 and _vis(r_wr) >= 0.40
    elbows_visible = _vis(l_el) >= 0.40 and _vis(r_el) >= 0.40

    overhead_reach = False
    if wrists_visible:
        if l_wr.y < (head_top_ref - 0.03) and r_wr.y < (head_top_ref - 0.03):
            overhead_reach = True

    # 2. Cactus / Goalpost Chest Opener: elbows near shoulder height, wide apart, wrists raised above elbows
    chest_opener = False
    if elbows_visible and wrists_visible:
        elbow_span = abs(l_el.x - r_el.x)
        elbows_at_sh = abs(l_el.y - sh_y) < sh_span * 0.65 and abs(r_el.y - sh_y) < sh_span * 0.65
        wrists_up = l_wr.y < l_el.y - 0.02 and r_wr.y < r_el.y - 0.02
        if elbow_span > sh_span * 1.25 and elbows_at_sh and wrists_up and not overhead_reach:
            chest_opener = True

    # 3. Ear-to-shoulder vertical distance (shrinks during shoulder shrugs!)
    ear_sh_gap = max(0.0, (sh_y - ear_y) / sh_span)

    # 4. Head lateral tilt (positive = right ear lower, negative = left ear lower)
    head_roll_ratio = 0.0
    if _vis(l_ear) >= 0.35 and _vis(r_ear) >= 0.35:
        head_roll_ratio = (r_ear.y - l_ear.y) / sh_span
    elif _vis(nose) >= 0.40:
        # Fallback for steep 45° profile where one ear is occluded: nose offset vs midpoint
        sh_x = (l_sh.x + r_sh.x) / 2.0
        head_roll_ratio = (nose.x - sh_x) / sh_span

    return {
        "present": True,
        "overhead_reach": overhead_reach,
        "chest_opener": chest_opener,
        "ear_sh_gap": round(ear_sh_gap, 4),
        "head_roll_ratio": round(head_roll_ratio, 4),
        "shoulder_y": round(float(sh_y), 4),
    }


def detect_freeform_exercise(signals: dict[str, Any]) -> str | None:
    """Spontaneously recognize obvious stretches even outside an active guided routine."""
    if not signals.get("present"):
        return None
    if signals.get("overhead_reach"):
        return "overhead_reach"
    if signals.get("chest_opener"):
        return "chest_opener"
    return None


class StretchCoach:
    """Interactive vision-guided stretch & mobility coach powered by MediaPipe Pose."""

    def __init__(self) -> None:
        self.active: bool = False
        self.queue: list[str] = []
        self.current_index: int = 0
        self.progress: float = 0.0          # seconds held OR reps completed
        self.in_position: bool = False
        self.feedback: str = ""
        self.completed_in_session: list[str] = []
        self.simulate_good_form: bool = False
        self.freeform_detected: str | None = None

        self._halfway_announced: bool = False
        self._baseline_sh_y: float | None = None
        self._baseline_ear_sh_gap: float | None = None
        self._shrug_up: bool = False
        self._tilt_side_held: str | None = None
        self._tilt_hold_sec: float = 0.0
        self._last_tilt_side: str | None = None
        self._freeform_candidate: str | None = None
        self._freeform_since: float = 0.0
        self._last_freeform_cheer_at: float = -1e9

    @property
    def current_exercise(self) -> ExerciseSpec | None:
        if not self.active or self.current_index >= len(self.queue):
            return None
        return EXERCISE_BY_ID.get(self.queue[self.current_index])

    def start(self, exercise_id: str | None = None, routine: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
        if routine or not exercise_id or exercise_id == "routine":
            self.queue = list(DEFAULT_ROUTINE_IDS)
        elif exercise_id in EXERCISE_BY_ID:
            self.queue = [exercise_id]
        else:
            raise ValueError(f"Unknown exercise_id: {exercise_id}")

        self.active = True
        self.current_index = 0
        self.completed_in_session = []
        self.simulate_good_form = False
        self._reset_step_state()

        ex = self.current_exercise
        assert ex is not None
        self.feedback = ex.instruction
        cue = {
            "mood": "stretch",
            "speech": f"Coach mode on! Let's do {ex.name}. {ex.instruction}",
            "sfx": "stand_fanfare",
        }
        return self.to_dict(), cue

    def skip(self) -> tuple[dict[str, Any], dict[str, Any] | None]:
        if not self.active:
            return self.to_dict(), None
        return self._advance_step(skipped=True)

    def stop(self) -> dict[str, Any]:
        self.active = False
        self.queue = []
        self.current_index = 0
        self.progress = 0.0
        self.in_position = False
        self.simulate_good_form = False
        self.feedback = ""
        return self.to_dict()

    def _reset_step_state(self) -> None:
        self.progress = 0.0
        self.in_position = False
        self._halfway_announced = False
        self._baseline_sh_y = None
        self._baseline_ear_sh_gap = None
        self._shrug_up = False
        self._tilt_side_held = None
        self._tilt_hold_sec = 0.0
        self._last_tilt_side = None

    def _advance_step(self, skipped: bool = False) -> tuple[dict[str, Any], dict[str, Any] | None]:
        prev = self.current_exercise
        if prev and not skipped:
            self.completed_in_session.append(prev.id)

        self.current_index += 1
        self._reset_step_state()
        nxt = self.current_exercise
        if nxt is not None:
            self.feedback = nxt.instruction
            prefix = "Skipping ahead! Next up: " if skipped else "Nailed it! Next up: "
            return self.to_dict(), {
                "mood": "stretch",
                "speech": f"{prefix}{nxt.name}. {nxt.instruction}",
                "sfx": "recovery_chime",
            }

        # Session complete!
        done_count = len(self.completed_in_session)
        self.active = False
        self.simulate_good_form = False
        self.feedback = (
            f"Routine complete! You crushed {done_count} stretch{'es' if done_count != 1 else ''}."
            if done_count > 0
            else "Coach session ended."
        )
        cue = (
            {
                "mood": "happy",
                "speech": f"Amazing work! You completed {done_count} desk stretch{'es' if done_count != 1 else ''}. Your spine feels brand new!",
                "sfx": "stand_fanfare",
            }
            if done_count > 0
            else None
        )
        return self.to_dict(), cue

    def update(
        self,
        signals: dict[str, Any],
        posture_info: dict[str, Any],
        dt: float,
        now: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, bool]:
        """Advance coach state by dt seconds.

        Returns: (coach_state_dict, optional_voice_cue, exercise_just_completed_bool)
        """
        ts = now if now is not None else time.monotonic()

        # Passive freeform stretch recognition when no guided session is running
        if not self.active:
            free = detect_freeform_exercise(signals)
            if free:
                if self._freeform_candidate != free:
                    self._freeform_candidate = free
                    self._freeform_since = ts
                elif (ts - self._freeform_since) >= 2.0:
                    self.freeform_detected = free
                    if (ts - self._last_freeform_cheer_at) >= 180.0:
                        self._last_freeform_cheer_at = ts
                        ex = EXERCISE_BY_ID[free]
                        return (
                            self.to_dict(),
                            {
                                "mood": "stretch",
                                "speech": f"Ooh, I spotted a spontaneous {ex.name}! Love seeing you take care of your spine!",
                                "sfx": "stand_fanfare",
                            },
                            True,
                        )
            else:
                self._freeform_candidate = None
                self.freeform_detected = None
            return self.to_dict(), None, False

        ex = self.current_exercise
        if ex is None:
            self.active = False
            return self.to_dict(), None, False

        self.freeform_detected = None
        eval_res = self._evaluate(ex, signals, posture_info, dt)
        self.in_position = eval_res.in_position
        self.feedback = eval_res.feedback

        cue: dict[str, Any] | None = None
        completed_one = False

        if ex.kind == "hold":
            if self.in_position:
                self.progress = min(ex.target_value, round(self.progress + dt, 2))
                if not self._halfway_announced and self.progress >= ex.target_value * 0.5:
                    self._halfway_announced = True
                    cue = {
                        "mood": "happy",
                        "speech": "Great form! Halfway there—keep breathing smoothly!",
                        "sfx": "happy_chirp",
                    }
        # For rep exercises, self.progress is incremented inside _evaluate on each completed rep

        if self.progress >= ex.target_value:
            completed_one = True
            _, next_cue = self._advance_step(skipped=False)
            cue = next_cue

        return self.to_dict(), cue, completed_one

    def _evaluate(
        self,
        ex: ExerciseSpec,
        signals: dict[str, Any],
        posture_info: dict[str, Any],
        dt: float,
    ) -> FormEvaluation:
        if self.simulate_good_form:
            if ex.kind == "reps":
                self.progress = min(ex.target_value, round(self.progress + dt * 0.7, 2))
                return FormEvaluation(
                    True, quality=1.0, feedback=f"Simulated form active — rep {int(self.progress)}/{int(ex.target_value)}!"
                )
            rem = max(0.0, ex.target_value - self.progress)
            return FormEvaluation(
                True, quality=1.0, feedback=f"Perfect form! Keep holding ({rem:.1f}s left)…"
            )

        if not signals.get("present"):
            return FormEvaluation(False, quality=0.0, feedback="Step into camera view so I can coach your form!")

        if ex.id == "overhead_reach":
            if signals.get("overhead_reach"):
                rem = max(0.0, ex.target_value - self.progress)
                return FormEvaluation(
                    True, quality=1.0, feedback=f"Awesome sky reach! Hold tall ({rem:.1f}s left)…"
                )
            return FormEvaluation(False, quality=0.2, feedback=ex.form_hint)

        if ex.id == "chest_opener":
            if signals.get("chest_opener"):
                rem = max(0.0, ex.target_value - self.progress)
                return FormEvaluation(
                    True, quality=1.0, feedback=f"Great cactus arms! Open your chest ({rem:.1f}s left)…"
                )
            return FormEvaluation(False, quality=0.2, feedback=ex.form_hint)

        if ex.id == "chin_tucks":
            neck_status = posture_info.get("neck_status", "aligned")
            neck_delta = float(posture_info.get("neck_delta_deg", 0.0))
            chin_delta = float(posture_info.get("chin_tilt_delta_deg", 0.0))
            if neck_status == "chin_up" or chin_delta > 9.0:
                return FormEvaluation(
                    False,
                    quality=0.35,
                    feedback="Careful—your chin is tilting up! Lower your chin slightly to keep it level.",
                )
            if neck_status == "forward_head" or neck_delta > 7.5:
                return FormEvaluation(False, quality=0.3, feedback=ex.form_hint)
            rem = max(0.0, ex.target_value - self.progress)
            return FormEvaluation(
                True,
                quality=1.0,
                feedback=f"Spot-on neutral chin tuck! Hold smoothly ({rem:.1f}s left)…",
            )

        if ex.id == "shoulder_shrugs":
            sh_y = float(signals.get("shoulder_y", 0.55))
            gap = float(signals.get("ear_sh_gap", 0.8))
            if self._baseline_sh_y is None:
                self._baseline_sh_y = sh_y
                self._baseline_ear_sh_gap = gap
            else:
                # Slowly track lowest (most relaxed) shoulder position as baseline
                self._baseline_sh_y = max(self._baseline_sh_y, sh_y * 0.15 + self._baseline_sh_y * 0.85)
                self._baseline_ear_sh_gap = max(
                    self._baseline_ear_sh_gap or gap, gap * 0.15 + (self._baseline_ear_sh_gap or gap) * 0.85
                )

            lift = self._baseline_sh_y - sh_y
            gap_shrink = (self._baseline_ear_sh_gap or gap) - gap
            is_shrugged = lift > 0.022 or gap_shrink > 0.11

            if is_shrugged and not self._shrug_up:
                self._shrug_up = True
                return FormEvaluation(
                    True,
                    rep_phase="peak",
                    quality=0.9,
                    feedback="Nice lift! Now drop your shoulders all the way down to finish the rep.",
                )
            if not is_shrugged and self._shrug_up and lift < 0.010:
                self._shrug_up = False
                self.progress = min(ex.target_value, self.progress + 1.0)
                return FormEvaluation(
                    True,
                    rep_phase="neutral",
                    quality=1.0,
                    feedback=f"Rep {int(self.progress)}/{int(ex.target_value)} done! Shrug up again.",
                )
            if self._shrug_up:
                return FormEvaluation(
                    True,
                    rep_phase="peak",
                    quality=0.9,
                    feedback="Good squeeze—now relax your shoulders down!",
                )
            return FormEvaluation(
                False,
                quality=0.3,
                feedback=f"Rep {int(self.progress)}/{int(ex.target_value)} — {ex.form_hint}",
            )

        if ex.id == "neck_side_tilts":
            roll = float(signals.get("head_roll_ratio", 0.0))
            side = "right" if roll > 0.11 else "left" if roll < -0.11 else None
            if side is not None:
                if self._tilt_side_held == side:
                    self._tilt_hold_sec += dt
                else:
                    self._tilt_side_held = side
                    self._tilt_hold_sec = dt

                if self._tilt_hold_sec >= 1.5 and self._last_tilt_side != side:
                    self._last_tilt_side = side
                    self.progress = min(ex.target_value, self.progress + 1.0)
                    other = "left" if side == "right" else "right"
                    return FormEvaluation(
                        True,
                        rep_phase=side,
                        quality=1.0,
                        feedback=f"Great {side} tilt ({int(self.progress)}/{int(ex.target_value)})! Gently switch to the {other} side.",
                    )
                return FormEvaluation(
                    True,
                    rep_phase=side,
                    quality=0.85,
                    feedback=f"Nice gentle {side} tilt—hold a moment…",
                )
            self._tilt_side_held = None
            self._tilt_hold_sec = 0.0
            return FormEvaluation(
                False,
                quality=0.3,
                feedback=f"Tilt {int(self.progress)}/{int(ex.target_value)} — {ex.form_hint}",
            )

        return FormEvaluation(False, feedback=ex.form_hint)

    def to_dict(self) -> dict[str, Any]:
        ex = self.current_exercise
        pct = (
            min(100, int(round((self.progress / max(1.0, ex.target_value)) * 100)))
            if ex is not None
            else 0
        )
        return {
            "active": self.active,
            "current_exercise": ex.to_dict() if ex else None,
            "step_index": self.current_index,
            "total_steps": len(self.queue),
            "progress": round(self.progress, 1),
            "target_value": ex.target_value if ex else 0,
            "percent": pct,
            "in_position": self.in_position,
            "feedback": self.feedback,
            "completed_in_session": list(self.completed_in_session),
            "simulate_good_form": self.simulate_good_form,
            "freeform_detected": self.freeform_detected,
            "exercises": [e.to_dict() for e in EXERCISES],
        }
