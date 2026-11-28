from __future__ import annotations

import random
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any


MANEUVERS = [
    "peek-right",
    "peek-left",
    "drop-top",
    "swoop-bottom-right",
    "peek-bottom",
    "orbit-corner",
]

DIALOGUE_POOLS: dict[str, list[str]] = {
    "happy": [
        "Whoa, look at that royal spine! Keep shining, Professor!",
        "Posture scan complete: ten out of ten. I am beaming right now!",
        "My gyroscope approves. That is museum-grade sitting form!",
        "You straightened right up! Honestly, best desk partner ever.",
        "Telemetry green across the board. Your future back sends its thanks!",
        "Look at you holding that tall streak—should I print a tiny trophy?",
        "Smooth alignment detected! Zero slouching, maximum brilliance.",
    ],
    "curious": [
        "Beep! Just swooping by for a surprise posture check—looking sharp!",
        "Ooh, standing desk mode activated! Love the altitude boost!",
        "Switching to seated focus mode. Sensors calibrated and cozy!",
        "Hello down there! Just making sure gravity isn't winning today.",
        "Quick holographic scan... yep, still awesome. Carry on!",
        "Back at the command deck! Ready when you are, Captain.",
    ],
    "nudge": [
        "Psst! Tiny posture nudge—roll those shoulders back a notch.",
        "Boop! Your neck is inching toward the screen like a curious turtle.",
        "Friendly hover check: lift your chin and give your spine some air.",
        "Heads up! Gravity just gained two inches on your shoulders.",
        "Quick calibration tap—sit tall so we keep that good streak alive!",
        "Ahem! Screen isn't going anywhere, no need to lean into it.",
    ],
    "teasing": [
        "Oh, we're doing the shrimp pose again? Bold choice, human.",
        "Twice in a row? My posture sensors are raising an eyebrow right now.",
        "Are you trying to merge with the keyboard? Sit up, genius!",
        "I literally just hovered away and you melted right back down!",
        "My diagnostics show seventy percent focus, thirty percent croissant.",
        "Nice try hiding at a forty-five degree angle—I can still see you!",
    ],
    "annoyed": [
        "Seriously?! I did not charge my thrusters to watch you turn into a question mark!",
        "Okay, now I'm officially grumpy. Shoulders back. Right now, please!",
        "Three strikes! Don't make me stay parked right here staring at you.",
        "I am hovering at maximum judgment altitude. Un-slouch immediately!",
        "Your spine just filed an official complaint with my motherboard.",
        "Beep-grumble. You know what you're doing. Straighten up!",
    ],
    "dramatic": [
        "RED ALERT! Spine curvature approaching pretzel territory! Rescue mission!",
        "That's it! I'm refusing to leave this screen until you sit tall!",
        "Emergency hologram broadcast: gravity has completely captured the scientist!",
        "My circuits are overheating from pure secondhand back pain—SIT UP!",
        "I'm going full dramatic mode until those shoulders reach orbit!",
    ],
    "stretch": [
        "Time-check! You've been seated for a while—fancy a quick stand or stretch?",
        "Hovering in with a stretch break! Stand tall and shake out those shoulders.",
        "Desk milestone reached! Let's switch it up and stretch for thirty seconds.",
        "Beep-boop! Even robots need a recharge—stand up and reset that spine!",
    ],
    "phone_nudge": [
        "Heads up—classic smartphone neck! Bring the phone up a little instead of dropping your chin.",
        "Psst! I gave you extra phone leeway, but your neck has been angled down for a while now!",
        "Friendly phone check: hold the screen higher so your future neck stays happy.",
    ],
    "eating": [
        "Bon appétit! Putting posture patrol on pause while you enjoy your meal.",
        "Snack break spotted! No slouch alerts while you're refueling—enjoy!",
    ],
    "drinking": [
        "Hydration boost detected! Sip away, my sensors are happily on hold.",
    ],
    "stretching_praise": [
        "Ooh, a big stretch! Your spine just sent me a glowing five-star review!",
    ],
    "forward_neck": [
        "Chin-tuck check! Your neck is drifting forward—glide your ears back over your shoulders.",
        "Forward head alert! Gently pull your chin back so your neck stacks right over your spine.",
        "Psst—your head is leaning ahead of your shoulders. Slide that neck back into neutral!",
        "Neck alignment nudge! Imagine a string lifting the crown of your head straight up.",
    ],
    "neck_overextended": [
        "Easy there—your chin is tilted up! Lower your chin slightly so your gaze and ears stay level.",
        "Overcorrection alert! Great effort pulling back, now drop your chin a touch to relax the back of your neck.",
        "Chin-up check! Looking upward compresses your upper neck—bring your chin back down to level.",
    ],
    "chair_slump": [
        "Chair check! Looks like you've slid down into a C-slump—scoot your hips back to the backrest!",
        "Your lower back is asking for support—tuck your hips all the way back into the chair.",
        "Chair slump spotted! Sit tall on your sit bones and let the backrest carry your lumbar.",
    ],
    "hunched_forward": [
        "Torso check! You're hunching forward toward the desk—hinge back upright into your chair.",
        "No need to dive into the monitor! Bring your chest back over your hips.",
    ],
    "side_lean": [
        "Armrest tilt detected! Level out your shoulders and balance evenly on your chair.",
        "Whoa, leaning to one side! Center your torso so your spine stays symmetrical.",
    ],
}

MOOD_TO_SFX: dict[str, str] = {
    "happy": "happy_chirp",
    "curious": "curious_scan",
    "nudge": "gentle_boop",
    "teasing": "tease_wobble",
    "annoyed": "annoyed_buzz",
    "dramatic": "dramatic_alarm",
    "stretch": "stand_fanfare",
    "idle": "none",
}

MOOD_TO_ICONS: dict[str, list[str]] = {
    "happy": ["heart", "star", "trophy", "eyes"],
    "curious": ["scan", "eyes"],
    "nudge": ["eyes", "spine"],
    "teasing": ["eyes", "sweat"],
    "annoyed": ["lightning", "eyes"],
    "dramatic": ["spine", "lightning"],
    "stretch": ["stretch", "star"],
    "idle": ["eyes"],
}


@dataclass
class CompanionState:
    name: str = "Veebo"
    mood: str = "idle"
    annoyance_level: int = 0       # 0 (zen/happy) -> 5 (dramatic)
    visible: bool = False
    speech: str = ""
    visor_icon: str = "eyes"
    maneuver: str = "peek-right"
    sfx: str = "none"
    popup_id: int = 0
    expires_at: float = 0.0
    surprise: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PersonalityEngine:
    """Weebo-inspired companion brain with speech delivery lock, calm cooldowns,
    mood escalation, praise, and anti-monotony surprises."""

    def __init__(self, companion_name: str = "Veebo", seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self._bags: dict[str, list[str]] = {}
        self._maneuver_bag: list[str] = []
        self.state = CompanionState(name=companion_name)

        self._slouch_timestamps: deque[float] = deque()
        self._prev_posture: str = "good"
        self._prev_activity: str = "sitting"
        self._slouch_started_at: float | None = None
        self._last_nudge_at: float = -1e9
        self._last_praise_at: float = -1e9
        self._last_surprise_at: float = -1e9
        self._last_context_remark_at: dict[str, float] = {}
        self._prev_detected_activity: str = "working"
        self._last_sit_reminder_at: float = 0.0
        self._delivery_lock_until: float = 0.0

        self._good_streak_sec: float = 0.0
        self._continuous_sit_sec: float = 0.0
        self._last_praise_milestone: int = 0
        self._was_slouching_alerted: bool = False
        self._pending_recovery_praise: bool = False
        self._good_since_alert_cleared: float = 0.0

    def set_name(self, name: str) -> None:
        self.state.name = name.strip() or "Veebo"

    def reset_escalation(self) -> None:
        """Clear slouch history & annoyance (e.g. after fresh calibration)."""
        self._slouch_timestamps.clear()
        self._slouch_started_at = None
        self._was_slouching_alerted = False
        self._pending_recovery_praise = False
        self.state.annoyance_level = 0

    @property
    def good_streak_seconds(self) -> float:
        return self._good_streak_sec

    @property
    def continuous_sit_seconds(self) -> float:
        return self._continuous_sit_sec

    def _next_line(self, mood: str) -> str:
        pool = DIALOGUE_POOLS.get(mood, DIALOGUE_POOLS["curious"])
        bag = self._bags.get(mood)
        if not bag:
            bag = list(pool)
            self._rng.shuffle(bag)
            self._bags[mood] = bag
        return bag.pop()

    def _next_maneuver(self) -> str:
        if not self._maneuver_bag:
            self._maneuver_bag = list(MANEUVERS)
            self._rng.shuffle(self._maneuver_bag)
        return self._maneuver_bag.pop()

    def _pick_icon(self, mood: str) -> str:
        options = MOOD_TO_ICONS.get(mood, ["eyes"])
        return self._rng.choice(options)

    def _prune_slouches(self, now: float) -> None:
        cutoff = now - 900.0  # 15-minute rolling memory
        while self._slouch_timestamps and self._slouch_timestamps[0] < cutoff:
            self._slouch_timestamps.popleft()

    @staticmethod
    def _estimate_speech_lock(line: str) -> float:
        words = max(1, len(line.split()))
        # Give enough time for neural speech + visual beat to finish without interruption
        return max(4.5, min(9.0, words * 0.42 + 1.5))

    def emit_popup(
        self,
        mood: str,
        now: float,
        duration: float = 7.0,
        speech: str | None = None,
        sfx: str | None = None,
        maneuver: str | None = None,
        annoyance_level: int | None = None,
        surprise: bool = False,
    ) -> dict[str, Any]:
        line = speech or self._next_line(mood)
        lock_sec = self._estimate_speech_lock(line)
        self._delivery_lock_until = max(self._delivery_lock_until, now + lock_sec)

        self.state.popup_id += 1
        self.state.mood = mood
        self.state.visible = True
        self.state.speech = line
        self.state.visor_icon = self._pick_icon(mood)
        self.state.maneuver = maneuver or self._next_maneuver()
        self.state.sfx = sfx or MOOD_TO_SFX.get(mood, "curious_scan")
        self.state.expires_at = max(now + duration, self._delivery_lock_until + 1.0)
        self.state.surprise = surprise
        if annoyance_level is not None:
            self.state.annoyance_level = max(0, min(5, annoyance_level))
        return {
            "kind": "surprise" if surprise else f"mood_{mood}",
            "mood": mood,
            "message": self.state.speech,
            "sfx": self.state.sfx,
            "maneuver": self.state.maneuver,
            "annoyance_level": self.state.annoyance_level,
            "popup_id": self.state.popup_id,
        }

    def update(
        self,
        posture_state: str,
        activity_state: str,
        dt: float,
        sit_reminder_minutes: int = 45,
        surprise_enabled: bool = True,
        nudge_cooldown_seconds: float = 45.0,
        is_speaking: bool = False,
        detected_activity: str = "working",
        primary_issue: str = "none",
        now: float | None = None,
    ) -> tuple[CompanionState, dict[str, Any] | None, bool]:
        """Advance companion brain by dt seconds without ever interrupting mid-delivery."""
        ts = now if now is not None else time.monotonic()
        self._prune_slouches(ts)
        emitted: dict[str, Any] | None = None
        new_slouch_event = False

        # Activity timers always update accurately
        if activity_state == "sitting":
            self._continuous_sit_sec += dt
        elif activity_state in ("standing", "away"):
            self._continuous_sit_sec = 0.0

        # Track whether we are currently mid-delivery (lock out competing popups!)
        delivery_busy = is_speaking or (ts < self._delivery_lock_until)
        cooldown = max(12.0, float(nudge_cooldown_seconds))

        # 1. Posture state handling
        if posture_state == "slouching":
            self._good_streak_sec = 0.0
            self._last_praise_milestone = 0
            self._pending_recovery_praise = False
            self._good_since_alert_cleared = 0.0

            if self._prev_posture != "slouching":
                new_slouch_event = True
                self._slouch_started_at = ts

            if not delivery_busy and (ts - self._last_nudge_at) >= cooldown:
                self._slouch_timestamps.append(ts)
                held = ts - (self._slouch_started_at or ts)
                level = min(5, max(len(self._slouch_timestamps), int(held // cooldown) + 1))
                mood = self._mood_for_level(level)
                self._last_nudge_at = ts
                self._was_slouching_alerted = True
                # Pick context- or biomechanics-specific cue on levels 1-3 so coaching is actionable!
                custom_speech: str | None = None
                if detected_activity == "phone" and level <= 2:
                    custom_speech = self._next_line("phone_nudge")
                elif primary_issue in ("forward_neck", "neck_overextended", "chair_slump", "hunched_forward", "side_lean") and level <= 3:
                    custom_speech = self._next_line(primary_issue)
                emitted = self.emit_popup(
                    mood=mood,
                    now=ts,
                    duration=8.0 if level < 4 else 11.0,
                    speech=custom_speech,
                    annoyance_level=level,
                )
            elif self._was_slouching_alerted:
                # Keep Veebo quietly hovering while user is still slouched
                self.state.visible = True

        elif posture_state == "good":
            self._slouch_started_at = None
            self._good_streak_sec += dt

            # Queue recovery praise only if user was genuinely nudged; wait until delivery finishes & upright settles!
            if self._prev_posture == "slouching" and self._was_slouching_alerted:
                self._was_slouching_alerted = False
                self._pending_recovery_praise = True
                self._good_since_alert_cleared = 0.0

            if self._pending_recovery_praise:
                self._good_since_alert_cleared += dt
                if not delivery_busy and self._good_since_alert_cleared >= 2.5:
                    self._pending_recovery_praise = False
                    cooled = max(0, self.state.annoyance_level - 2)
                    # Only speak recovery praise if we haven't praised in the last 90s
                    if (ts - self._last_praise_at) >= 90.0:
                        self._last_praise_at = ts
                        emitted = self.emit_popup(
                            mood="happy",
                            now=ts,
                            duration=5.0,
                            sfx="recovery_chime",
                            annoyance_level=cooled,
                        )
                    else:
                        # Quietly cool down & dismiss without chattering
                        self.state.annoyance_level = cooled
                        self.state.visible = False
                        self.state.mood = "idle"
                        self.state.speech = ""

            if emitted is None and not delivery_busy:
                if self._good_streak_sec > 90 and self.state.annoyance_level > 0:
                    self.state.annoyance_level = 0
                if self._good_streak_sec >= 180 and self._slouch_timestamps:
                    # 3 minutes of clean posture earns a fresh slate!
                    self._slouch_timestamps.clear()

                # Context-aware friendly reactions (with generous 10-minute cooldown per activity!)
                last_ctx = self._last_context_remark_at.get(detected_activity, -1e9)
                if (
                    surprise_enabled
                    and detected_activity != self._prev_detected_activity
                    and (ts - last_ctx) >= 600.0
                    and (ts - self._last_surprise_at) >= 90.0
                ):
                    if detected_activity == "eating":
                        self._last_context_remark_at["eating"] = ts
                        self._last_surprise_at = ts
                        emitted = self.emit_popup(
                            mood="happy",
                            now=ts,
                            duration=5.5,
                            speech=self._next_line("eating"),
                            sfx="happy_chirp",
                            annoyance_level=0,
                            surprise=True,
                        )
                    elif detected_activity == "stretching":
                        self._last_context_remark_at["stretching"] = ts
                        self._last_surprise_at = ts
                        emitted = self.emit_popup(
                            mood="stretch",
                            now=ts,
                            duration=5.5,
                            speech=self._next_line("stretching_praise"),
                            sfx="stand_fanfare",
                            annoyance_level=0,
                            surprise=True,
                        )

                # Celebrate settled sitting -> standing transition (with generous 2-min cooldown!)
                if (
                    emitted is None
                    and self._prev_activity == "sitting"
                    and activity_state == "standing"
                    and surprise_enabled
                    and (ts - self._last_surprise_at) >= 120.0
                ):
                    self._last_surprise_at = ts
                    emitted = self.emit_popup(
                        mood="curious",
                        now=ts,
                        duration=5.5,
                        speech="Ooh, standing desk mode activated! Love the altitude boost!",
                        sfx="stand_fanfare",
                        annoyance_level=0,
                        surprise=True,
                    )
                else:
                    # Milestone praise every 20 minutes of strong posture
                    milestone = int(self._good_streak_sec // 1200)
                    if milestone > self._last_praise_milestone and milestone >= 1:
                        self._last_praise_milestone = milestone
                        self._last_praise_at = ts
                        emitted = self.emit_popup(
                            mood="happy",
                            now=ts,
                            duration=6.0,
                            annoyance_level=0,
                            surprise=True,
                        )
                    elif (
                        sit_reminder_minutes > 0
                        and self._continuous_sit_sec >= sit_reminder_minutes * 60
                        and (ts - self._last_sit_reminder_at) >= sit_reminder_minutes * 60
                    ):
                        self._last_sit_reminder_at = ts
                        emitted = self.emit_popup(
                            mood="stretch",
                            now=ts,
                            duration=7.5,
                            annoyance_level=0,
                            surprise=True,
                        )

        else:
            # Away from desk
            self._slouch_started_at = None
            self._good_streak_sec = 0.0
            self._was_slouching_alerted = False
            self._pending_recovery_praise = False

        # Auto-hide temporary popups once expired & finished speaking (unless actively slouching)
        if (
            self.state.visible
            and not delivery_busy
            and posture_state != "slouching"
            and ts >= self.state.expires_at
        ):
            self.state.visible = False
            self.state.mood = "idle"
            self.state.speech = ""
            self.state.sfx = "none"

        self._prev_posture = posture_state
        self._prev_activity = activity_state
        self._prev_detected_activity = detected_activity
        return self.state, emitted, new_slouch_event

    @staticmethod
    def _mood_for_level(level: int) -> str:
        if level <= 1:
            return "nudge"
        if level == 2:
            return "teasing"
        if level == 3:
            return "annoyed"
        return "dramatic"
