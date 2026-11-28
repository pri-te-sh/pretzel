from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .activity import ActivityAnalyzer, ActivitySnapshot, DetectedObject, PoseGestures
from .audio import AudioSpeaker
from .coach import EXERCISES, StretchCoach
from .personality import DIALOGUE_POOLS, PersonalityEngine
from .posture import PoseMetrics, PostureClassifier
from .storage import Storage
from .vision import VisionCapture

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_RES_ENV = os.environ.get("PRETZEL_RESOURCES_DIR")
RESOURCES_DIR = Path(_RES_ENV).resolve() if _RES_ENV else None

MODEL_PATH = Path(
    os.environ.get(
        "PRETZEL_POSE_MODEL",
        str((RESOURCES_DIR / "models" / "pose_landmarker_lite.task") if RESOURCES_DIR else (PROJECT_ROOT / "daemon" / "models" / "pose_landmarker_lite.task")),
    )
)
OBJECT_MODEL_PATH = Path(
    os.environ.get(
        "PRETZEL_OBJECT_MODEL",
        str((RESOURCES_DIR / "models" / "efficientdet_lite0.tflite") if RESOURCES_DIR else (PROJECT_ROOT / "daemon" / "models" / "efficientdet_lite0.tflite")),
    )
)
WEB_DIST_DIR = Path(
    os.environ.get(
        "PRETZEL_WEB_DIST_DIR",
        str((RESOURCES_DIR / "web" / "dist") if RESOURCES_DIR else (PROJECT_ROOT / "web" / "dist")),
    )
)


class DemoTriggerRequest(BaseModel):
    action: str  # mood | simulate | clear_sim | surprise
    mood: str | None = None
    posture: str | None = None    # good | slouching | standing | away
    maneuver: str | None = None
    speech: str | None = None


class CoachStartRequest(BaseModel):
    exercise_id: str | None = None
    routine: bool = False


class CoachSimulateFormRequest(BaseModel):
    enabled: bool = True


class OnboardingSpeakRequest(BaseModel):
    text: str
    mood: str = "happy"
    interrupt: bool = True
    force_voice: bool = True


class OnboardingActiveRequest(BaseModel):
    active: bool


ONBOARDING_VOICE_LINES: list[tuple[str, str]] = [
    (
        "happy",
        "Hey! I'm Veebo, your Pretzel posture buddy. Let's dial in your camera and baseline—it takes about thirty seconds. Whenever you see yourself in the frame, click Next!",
    ),
    (
        "curious",
        "First up, sitting posture! Sit tall in your chair, stack your ears over your shoulders, relax your jaw, and hit Calibrate Sitting when you're ready.",
    ),
    (
        "happy",
        "Awesome! Your sitting baseline is locked in. Click Next whenever you're ready.",
    ),
    (
        "curious",
        "Got a standing desk? Stand tall facing your screen and hit Calibrate Standing—or click Skip if you mostly sit.",
    ),
    (
        "happy",
        "Nice! Your standing baseline is locked in too.",
    ),
    (
        "curious",
        "Almost done! Pick how chatty you want me to be—balanced, chill, or quiet chimes for meetings.",
    ),
    (
        "happy",
        "You're all set! Keep that spine tall, and I'll only chime in when you start turning into a pretzel.",
    ),
]


class UnSlouchRuntime:
    """Central runtime coordinating vision loop, posture state, companion, audio, and WebSockets."""

    def __init__(self, db_path: Path | None = None, enable_hardware: bool = True) -> None:
        self.storage = Storage(db_path=db_path)
        self.settings = self.storage.get_settings()
        self.calibration = self.storage.get_calibration()
        self.classifier = PostureClassifier(calibration=self.calibration)
        self.activity_analyzer = ActivityAnalyzer()
        self.coach = StretchCoach()
        self.personality = PersonalityEngine(
            companion_name=str(self.settings.get("companion_name", "Veebo"))
        )
        self.audio = AudioSpeaker(enabled=enable_hardware)
        self.enable_hardware = enable_hardware
        self.vision = VisionCapture(
            model_path=MODEL_PATH,
            object_model_path=OBJECT_MODEL_PATH,
            camera_index=int(self.settings.get("camera_index", 0)),
        )
        self.clients: dict[WebSocket, dict[str, Any]] = {}
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._simulated_mode: str | None = None  # None | good | slouching | standing | phone | eating | away
        self._onboarding_active: bool = False
        self._last_tick = time.monotonic()
        self._latest_preview_b64: str | None = None
        self._latest_pose_3d: list[dict[str, float | int]] = []
        self._latest_activity: ActivitySnapshot = ActivitySnapshot()
        self._latest_posture: dict[str, Any] = {
            "posture_state": "good",
            "activity_state": "sitting",
            "slouch_score": 0.0,
            "slouch_debt": 0.0,
            "context": "settled",
            "camera_view": "angled",
            "head_scale_delta_pct": 0.0,
            "neck_delta_deg": 0.0,
            "chin_tilt_delta_deg": 0.0,
            "torso_delta_deg": 0.0,
            "neck_status": "aligned",
            "chair_posture": "upright",
            "chair_detected": False,
            "seated_in_chair": None,
            "backrest_drift": False,
            "primary_issue": "none",
            "reasons": [],
            "metrics": PoseMetrics().to_dict(),
        }

    def _prewarm_active_voice(self) -> None:
        if not self.enable_hardware:
            return
        voice_name = str(self.settings.get("voice_name", "en-US-AvaMultilingualNeural"))
        pairs = [(mood, line) for mood, lines in DIALOGUE_POOLS.items() for line in lines]
        pairs.extend(ONBOARDING_VOICE_LINES)
        self.audio.prewarm_dialogue(voice_name, pairs)

    async def start(self) -> None:
        if self.enable_hardware:
            await asyncio.to_thread(self.vision.initialize)
            self._prewarm_active_voice()
        self._stop.clear()
        self._last_tick = time.monotonic()
        self._task = asyncio.create_task(self._loop(), name="unslouch-vision-loop")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.vision.close()
        self.audio.close()

    def _simulated_pose_3d(self, mode: str) -> list[dict[str, float | int]]:
        if mode == "away":
            return []
        # Synthetic 3D upper-body mannequin centered at hips (y=0 hips -> y=1.0 shoulders -> y=1.42 head)
        neck_z = 0.06
        neck_y = 1.42
        nose_dy = 0.0
        sh_z = 0.0
        sh_y = 1.0
        sh_tilt = 0.0
        wrist_y = 0.52
        wrist_z = 0.34

        if mode == "neck":
            neck_z = 0.42
            neck_y = 1.36
        elif mode == "chin_up":
            neck_z = 0.04
            neck_y = 1.44
            nose_dy = 0.14
        elif mode == "chair_slump":
            sh_z = -0.32
            sh_y = 0.78
            neck_z = 0.18
            neck_y = 1.12
        elif mode == "slouching":
            sh_z = 0.18
            sh_y = 0.84
            neck_z = 0.48
            neck_y = 1.14
            sh_tilt = 0.08
        elif mode == "phone":
            neck_z = 0.28
            neck_y = 1.30
            nose_dy = -0.14
            wrist_y = 0.86
            wrist_z = 0.44
        elif mode == "eating":
            neck_z = 0.18
            wrist_y = 1.18
            wrist_z = 0.32
        elif mode == "standing":
            sh_y = 1.08
            neck_y = 1.52

        return [
            {"id": 0, "x": 0.0, "y": round(neck_y + nose_dy, 3), "z": round(neck_z + 0.18, 3), "v": 0.98},
            {"id": 2, "x": -0.07, "y": round(neck_y + 0.06 + nose_dy * 0.6, 3), "z": round(neck_z + 0.14, 3), "v": 0.96},
            {"id": 5, "x": 0.07, "y": round(neck_y + 0.06 + nose_dy * 0.6, 3), "z": round(neck_z + 0.14, 3), "v": 0.96},
            {"id": 7, "x": -0.14, "y": round(neck_y, 3), "z": round(neck_z, 3), "v": 0.96},
            {"id": 8, "x": 0.14, "y": round(neck_y, 3), "z": round(neck_z, 3), "v": 0.96},
            {"id": 11, "x": -0.38, "y": round(sh_y + sh_tilt, 3), "z": round(sh_z, 3), "v": 0.98},
            {"id": 12, "x": 0.38, "y": round(sh_y - sh_tilt, 3), "z": round(sh_z, 3), "v": 0.98},
            {"id": 13, "x": -0.48, "y": round(sh_y - 0.42, 3), "z": round(sh_z + 0.14, 3), "v": 0.94},
            {"id": 14, "x": 0.48, "y": round(sh_y - 0.42, 3), "z": round(sh_z + 0.14, 3), "v": 0.94},
            {"id": 15, "x": -0.32, "y": round(wrist_y, 3), "z": round(wrist_z, 3), "v": 0.92},
            {"id": 16, "x": 0.32, "y": round(wrist_y, 3), "z": round(wrist_z, 3), "v": 0.92},
            {"id": 23, "x": -0.26, "y": 0.0, "z": 0.0, "v": 0.96},
            {"id": 24, "x": 0.26, "y": 0.0, "z": 0.0, "v": 0.96},
        ]

    def _simulated_inputs(self, mode: str) -> tuple[PoseMetrics, PoseGestures, list[DetectedObject]]:
        if mode == "away":
            return PoseMetrics(present=False), PoseGestures(), []
        if mode == "phone":
            return (
                PoseMetrics(
                    present=True,
                    ear_drop=0.45,
                    head_forward=0.35,
                    shoulder_tilt=0.06,
                    head_y=0.43,
                    shoulder_y=0.55,
                    neck_angle_deg=34.0,
                    head_pitch=0.25,
                    wrist_raised=True,
                    confidence=0.96,
                ),
                PoseGestures(both_hands_chest=True),
                [DetectedObject(label="cell phone", score=0.88)],
            )
        if mode == "eating":
            return (
                PoseMetrics(
                    present=True,
                    ear_drop=0.48,
                    head_forward=0.28,
                    shoulder_tilt=0.07,
                    head_y=0.44,
                    shoulder_y=0.55,
                    neck_angle_deg=29.0,
                    head_pitch=0.18,
                    wrist_raised=True,
                    confidence=0.96,
                ),
                PoseGestures(hand_near_mouth=True),
                [DetectedObject(label="bowl", score=0.85), DetectedObject(label="fork", score=0.72)],
            )
        if mode == "neck":
            return (
                PoseMetrics(
                    present=True,
                    ear_drop=0.56,
                    head_forward=0.46,
                    shoulder_tilt=0.05,
                    head_y=0.41,
                    shoulder_y=0.55,
                    neck_angle_deg=39.0,
                    torso_angle_deg=2.0,
                    torso_length=0.29,
                    hips_visible=True,
                    confidence=0.96,
                ),
                PoseGestures(),
                [],
            )
        if mode == "chin_up":
            return (
                PoseMetrics(
                    present=True,
                    ear_drop=0.62,
                    head_forward=0.14,
                    shoulder_tilt=0.04,
                    head_y=0.39,
                    shoulder_x=0.50,
                    shoulder_y=0.55,
                    hip_y=0.82,
                    neck_angle_deg=14.0,
                    chin_tilt_deg=22.0,
                    head_pitch=-0.22,
                    torso_angle_deg=0.0,
                    torso_length=0.28,
                    hips_visible=True,
                    confidence=0.96,
                ),
                PoseGestures(),
                [],
            )
        if mode == "chair_slump":
            return (
                PoseMetrics(
                    present=True,
                    ear_drop=0.36,
                    head_forward=0.22,
                    shoulder_tilt=0.07,
                    head_y=0.49,
                    shoulder_y=0.63,
                    neck_angle_deg=20.0,
                    torso_angle_deg=-19.0,
                    torso_length=0.21,
                    hips_visible=True,
                    confidence=0.96,
                ),
                PoseGestures(),
                [],
            )
        return self._simulated_metrics(mode), PoseGestures(), []

    def _simulated_metrics(self, mode: str) -> PoseMetrics:
        if mode == "away":
            return PoseMetrics(present=False)
        if mode == "slouching":
            return PoseMetrics(
                present=True,
                ear_drop=0.22,
                head_forward=0.62,
                shoulder_tilt=0.19,
                head_y=0.49,
                shoulder_y=0.63,
                neck_angle_deg=44.5,
                confidence=0.96,
            )
        if mode == "standing":
            return PoseMetrics(
                present=True,
                ear_drop=0.64,
                head_forward=0.14,
                shoulder_tilt=0.04,
                head_y=0.16,
                shoulder_y=0.31,
                neck_angle_deg=11.0,
                confidence=0.97,
            )
        return PoseMetrics(
            present=True,
            ear_drop=0.60,
            head_forward=0.16,
            shoulder_tilt=0.05,
            head_y=0.40,
            shoulder_y=0.55,
            neck_angle_deg=13.5,
            confidence=0.97,
        )

    def _has_preview_subscribers(self) -> bool:
        return any(meta.get("preview", False) for meta in self.clients.values())

    def _has_audio_web_clients(self) -> bool:
        return len(self.clients) > 0

    async def _loop(self) -> None:
        while not self._stop.is_set():
            fps = max(1, min(15, int(self.settings.get("fps", 5))))
            interval = 1.0 / fps
            t0 = time.monotonic()
            dt = max(0.05, min(2.0, t0 - self._last_tick))
            self._last_tick = t0

            if not self.settings.get("paused", False):
                want_preview = self._has_preview_subscribers()
                if self._simulated_mode is not None:
                    metrics, gestures, detected_objs = self._simulated_inputs(self._simulated_mode)
                    coach_signals: dict[str, Any] = {"present": metrics.present}
                    preview_b64 = None
                    self._latest_pose_3d = self._simulated_pose_3d(self._simulated_mode) if want_preview else []
                elif self.enable_hardware and self.vision.camera_ready:
                    coach_ex = self.coach.current_exercise
                    coach_banner = None
                    if coach_ex is not None:
                        unit = "reps" if coach_ex.kind == "reps" else "s"
                        prog_str = (
                            f"{int(self.coach.progress)}/{int(coach_ex.target_value)} {unit}"
                            if coach_ex.kind == "reps"
                            else f"{self.coach.progress:.1f}/{coach_ex.target_value:.0f}{unit}"
                        )
                        coach_banner = f"COACH: {coach_ex.name} ({prog_str})"
                    metrics, gestures, coach_signals, detected_objs, preview_b64 = await asyncio.to_thread(
                        self.vision.read_and_analyze,
                        want_preview,
                        self._latest_posture.get("posture_state") == "slouching",
                        {
                            "neck_status": self._latest_posture.get("neck_status", "aligned"),
                            "neck_delta_deg": self._latest_posture.get("neck_delta_deg", 0.0),
                            "chair_posture": self._latest_posture.get("chair_posture", "upright"),
                            "coach_banner": coach_banner,
                        },
                    )
                    self._latest_pose_3d = self.vision.current_pose_3d if want_preview else []
                else:
                    metrics = PoseMetrics(present=False)
                    gestures = PoseGestures()
                    coach_signals = {"present": False}
                    detected_objs = None
                    preview_b64 = None
                    self._latest_pose_3d = []

                self._latest_preview_b64 = preview_b64

                # Fuse pose gestures + periodic object detections into rich activity context
                self._latest_activity = self.activity_analyzer.update(
                    present=metrics.present,
                    gestures=gestures,
                    objects=detected_objs,
                    head_pitch=metrics.head_pitch,
                    wrist_raised=metrics.wrist_raised,
                    now=t0,
                )

                # Use faster grace/cooldown when in demo simulator so interactive tests stay snappy
                is_sim = self._simulated_mode is not None
                grace = 1.5 if is_sim else float(self.settings.get("slouch_grace_seconds", 12.0))
                recovery = 1.0 if is_sim else float(self.settings.get("recovery_seconds", 3.5))
                nudge_cooldown = 12.0 if is_sim else float(self.settings.get("nudge_cooldown_seconds", 45.0))

                effective_leeway = "pause" if self.coach.active else self._latest_activity.leeway_mode
                effective_ctx = "stretching" if self.coach.active else self._latest_activity.activity

                self._latest_posture = self.classifier.update(
                    raw=metrics,
                    sensitivity=float(self.settings.get("slouch_sensitivity", 0.45)),
                    slouch_grace_seconds=grace,
                    recovery_seconds=recovery,
                    activity_context=effective_ctx,
                    leeway_mode=effective_leeway,
                    strict_neck_guard=bool(self.settings.get("strict_neck_guard", True)),
                    chair_box=(
                        None if is_sim else self.vision.current_chair_box
                    ),
                    now=t0,
                )

                # Advance live Guided Stretch Coach & passive exercise recognizer
                _, coach_cue, completed_stretch = self.coach.update(
                    signals=coach_signals,
                    posture_info=self._latest_posture,
                    dt=dt,
                    now=t0,
                )

                meeting_mode = bool(self.settings.get("meeting_mode", False))
                emitted: dict[str, Any] | None = None
                new_slouch = False

                if coach_cue is not None:
                    emitted = self.personality.emit_popup(
                        mood=str(coach_cue.get("mood", "stretch")),
                        now=t0,
                        duration=6.5,
                        speech=str(coach_cue.get("speech", "")),
                        sfx=str(coach_cue.get("sfx", "stand_fanfare")),
                        annoyance_level=0,
                    )
                elif not self.coach.active and not self._onboarding_active:
                    _, emitted, new_slouch = self.personality.update(
                        posture_state=self._latest_posture["posture_state"],
                        activity_state=self._latest_posture["activity_state"],
                        dt=dt,
                        sit_reminder_minutes=int(self.settings.get("sit_reminder_minutes", 45)),
                        surprise_enabled=(not meeting_mode) and bool(self.settings.get("surprise_enabled", True)),
                        nudge_cooldown_seconds=nudge_cooldown,
                        is_speaking=self.audio.is_speaking,
                        detected_activity=self._latest_activity.activity,
                        primary_issue=str(self._latest_posture.get("primary_issue", "none")),
                        now=t0,
                    )

                if self._simulated_mode is not None or self.vision.camera_ready or completed_stretch:
                    self.storage.record_tick(
                        dt=dt,
                        posture_state=self._latest_posture["posture_state"],
                        activity_state=self._latest_posture["activity_state"],
                        current_good_streak_sec=self.personality.good_streak_seconds,
                        new_slouch_event=new_slouch,
                        primary_issue=str(self._latest_posture.get("primary_issue", "none")),
                        stretches_inc=1 if completed_stretch else 0,
                    )

                if emitted is not None:
                    self._handle_emitted_event(emitted)

            await self.broadcast_state()

            elapsed = time.monotonic() - t0
            sleep_for = max(0.05, interval - elapsed)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=sleep_for)
            except asyncio.TimeoutError:
                pass

    def _handle_emitted_event(self, emitted: dict[str, Any]) -> None:
        meeting_mode = bool(self.settings.get("meeting_mode", False))
        if meeting_mode:
            # Swap loud mood SFX for a subtle discreet chime and keep voice completely muted
            emitted["sfx"] = "meeting_chime"
            self.personality.state.sfx = "meeting_chime"

        self.storage.add_event(
            kind=emitted["kind"],
            mood=emitted["mood"],
            message=emitted["message"],
            detail={
                "maneuver": emitted.get("maneuver"),
                "annoyance_level": emitted.get("annoyance_level", 0),
                "sfx": emitted.get("sfx"),
                "meeting_mode": meeting_mode,
            },
        )
        voice_enabled = (not meeting_mode) and bool(self.settings.get("voice_enabled", True))
        sound_enabled = bool(self.settings.get("sound_enabled", True)) or meeting_mode
        # Play native macOS sound fallback only if no browser/overlay WebView is connected
        play_native_sfx = sound_enabled and not self._has_audio_web_clients()
        self.audio.speak(
            text=emitted["message"],
            mood="meeting" if meeting_mode else emitted["mood"],
            voice_name=str(self.settings.get("voice_name", "en-US-AvaMultilingualNeural")),
            voice_enabled=voice_enabled,
            play_native_sfx=play_native_sfx,
        )

    def build_state_payload(self, include_preview: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": "state",
            "ts": time.time(),
            "camera_ready": self.vision.camera_ready,
            "camera_error": self.vision.camera_error,
            "simulated_mode": self._simulated_mode,
            "paused": bool(self.settings.get("paused", False)),
            "posture": self._latest_posture,
            "activity": self._latest_activity.to_dict(),
            "coach": self.coach.to_dict(),
            "companion": self.personality.state.to_dict(),
            "stats": self.storage.get_today_stats(),
            "good_streak_seconds": round(self.personality.good_streak_seconds, 1),
            "continuous_sit_seconds": round(self.personality.continuous_sit_seconds, 1),
            "calibration": self.calibration,
            "settings": self.settings,
        }
        if include_preview:
            if self._latest_preview_b64:
                payload["preview_jpeg"] = self._latest_preview_b64
            if self._latest_pose_3d:
                payload["pose_3d"] = self._latest_pose_3d
        return payload

    async def broadcast_state(self) -> None:
        if not self.clients:
            return
        base_msg = json.dumps(self.build_state_payload(include_preview=False))
        preview_msg = (
            json.dumps(self.build_state_payload(include_preview=True))
            if (self._latest_preview_b64 or self._latest_pose_3d)
            else base_msg
        )
        stale: list[WebSocket] = []
        for ws, meta in list(self.clients.items()):
            try:
                await ws.send_text(preview_msg if meta.get("preview") else base_msg)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.clients.pop(ws, None)


def create_app(db_path: Path | None = None, enable_hardware: bool = True) -> FastAPI:
    runtime = UnSlouchRuntime(db_path=db_path, enable_hardware=enable_hardware)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="Pretzel Daemon", version="0.2.0", lifespan=lifespan)
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "camera_ready": runtime.vision.camera_ready,
            "companion": runtime.personality.state.name,
        }

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return runtime.build_state_payload(include_preview=False)

    @app.get("/api/stats")
    async def get_stats() -> dict[str, Any]:
        return runtime.storage.get_today_stats()

    @app.get("/api/events")
    async def get_events(limit: int = 25) -> dict[str, Any]:
        return {"events": runtime.storage.get_recent_events(limit=min(100, max(1, limit)))}

    @app.post("/api/settings")
    async def update_settings(patch: dict[str, Any]) -> dict[str, Any]:
        prev_cam = runtime.settings.get("camera_index")
        prev_voice = runtime.settings.get("voice_name")
        runtime.settings = runtime.storage.update_settings(patch)
        runtime.personality.set_name(str(runtime.settings.get("companion_name", "Veebo")))
        if "camera_index" in patch and patch["camera_index"] != prev_cam and runtime.enable_hardware:
            await asyncio.to_thread(runtime.vision.reconnect, int(runtime.settings["camera_index"]))
        if "voice_name" in patch and patch["voice_name"] != prev_voice:
            runtime._prewarm_active_voice()
        if patch.get("meeting_mode"):
            runtime.audio.stop_speaking()
        await runtime.broadcast_state()
        return {"settings": runtime.settings}

    @app.post("/api/meeting-mode/toggle")
    async def toggle_meeting_mode() -> dict[str, Any]:
        new_val = not bool(runtime.settings.get("meeting_mode", False))
        runtime.settings = runtime.storage.update_settings({"meeting_mode": new_val})
        if new_val:
            runtime.audio.stop_speaking()
        await runtime.broadcast_state()
        return {"meeting_mode": new_val}

    @app.post("/api/pause")
    async def pause() -> dict[str, Any]:
        runtime.settings = runtime.storage.update_settings({"paused": True})
        runtime.personality.state.visible = False
        await runtime.broadcast_state()
        return {"paused": True}

    @app.post("/api/resume")
    async def resume() -> dict[str, Any]:
        runtime.settings = runtime.storage.update_settings({"paused": False})
        await runtime.broadcast_state()
        return {"paused": False}

    @app.post("/api/onboarding/active")
    async def set_onboarding_active(req: OnboardingActiveRequest) -> dict[str, Any]:
        runtime._onboarding_active = bool(req.active)
        if not req.active:
            runtime.audio.stop_speaking()
        else:
            runtime.personality.state.visible = False
        await runtime.broadcast_state()
        return {"onboarding_active": runtime._onboarding_active}

    @app.post("/api/onboarding/speak")
    async def onboarding_speak(req: OnboardingSpeakRequest) -> dict[str, Any]:
        text = req.text.strip()
        if not text:
            return {"spoken": False}
        if req.interrupt:
            runtime.audio.stop_speaking()
        voice_name = str(runtime.settings.get("voice_name", "en-US-AvaMultilingualNeural"))
        voice_enabled = req.force_voice or (
            (not bool(runtime.settings.get("meeting_mode", False)))
            and bool(runtime.settings.get("voice_enabled", True))
        )
        runtime.audio.speak(
            text=text,
            mood=req.mood or "happy",
            voice_name=voice_name,
            voice_enabled=voice_enabled,
            play_native_sfx=False,
        )
        return {"spoken": voice_enabled, "voice_name": voice_name}

    @app.post("/api/calibrate/{pose_kind}")
    async def calibrate(pose_kind: str, silent: bool = False) -> dict[str, Any]:
        if pose_kind not in ("sitting", "standing"):
            raise HTTPException(status_code=400, detail="pose_kind must be 'sitting' or 'standing'")
        snap = runtime.classifier.snapshot_for_calibration()
        if snap is None:
            # Allow calibration in demo mode even before a frame arrives
            if runtime._simulated_mode is not None:
                m = runtime._simulated_metrics("standing" if pose_kind == "standing" else "good")
                snap = {
                    "ear_drop": m.ear_drop,
                    "head_forward": m.head_forward,
                    "shoulder_tilt": m.shoulder_tilt,
                    "head_y": m.head_y,
                    "neck_angle_deg": m.neck_angle_deg,
                }
            else:
                raise HTTPException(
                    status_code=409,
                    detail="No person detected in camera frame yet. Step into view or enable Demo Mode.",
                )
        runtime.calibration = runtime.storage.save_calibration(pose_kind, snap)
        runtime.classifier.set_calibration(runtime.calibration)
        runtime.personality.reset_escalation()
        if not silent:
            emitted = runtime.personality.emit_popup(
                mood="happy",
                now=time.monotonic(),
                duration=5.0,
                speech=f"Got it! Your ideal {pose_kind} posture is locked into my memory banks!",
                sfx="happy_chirp",
                annoyance_level=0,
            )
            runtime._handle_emitted_event(emitted)
        await runtime.broadcast_state()
        return {"calibration": runtime.calibration}

    @app.post("/api/camera/reconnect")
    async def reconnect_camera() -> dict[str, Any]:
        runtime._simulated_mode = None
        ok = False
        if runtime.enable_hardware:
            ok = await asyncio.to_thread(runtime.vision.reconnect)
        await runtime.broadcast_state()
        return {"camera_ready": ok, "camera_error": runtime.vision.camera_error}

    @app.get("/api/coach/exercises")
    async def list_coach_exercises() -> dict[str, Any]:
        return {"exercises": [e.to_dict() for e in EXERCISES]}

    @app.post("/api/coach/start")
    async def coach_start(req: CoachStartRequest) -> dict[str, Any]:
        try:
            state_dict, cue = runtime.coach.start(
                exercise_id=req.exercise_id, routine=req.routine
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        emitted = runtime.personality.emit_popup(
            mood=cue["mood"],
            now=time.monotonic(),
            duration=7.0,
            speech=cue["speech"],
            sfx=cue["sfx"],
            annoyance_level=0,
        )
        runtime._handle_emitted_event(emitted)
        await runtime.broadcast_state()
        return {"coach": state_dict}

    @app.post("/api/coach/skip")
    async def coach_skip() -> dict[str, Any]:
        state_dict, cue = runtime.coach.skip()
        if cue:
            emitted = runtime.personality.emit_popup(
                mood=cue["mood"],
                now=time.monotonic(),
                duration=6.5,
                speech=cue["speech"],
                sfx=cue["sfx"],
                annoyance_level=0,
            )
            runtime._handle_emitted_event(emitted)
        await runtime.broadcast_state()
        return {"coach": state_dict}

    @app.post("/api/coach/stop")
    async def coach_stop() -> dict[str, Any]:
        state_dict = runtime.coach.stop()
        await runtime.broadcast_state()
        return {"coach": state_dict}

    @app.post("/api/coach/simulate_form")
    async def coach_sim_form(req: CoachSimulateFormRequest) -> dict[str, Any]:
        runtime.coach.simulate_good_form = bool(req.enabled)
        await runtime.broadcast_state()
        return {"coach": runtime.coach.to_dict()}

    @app.post("/api/demo/trigger")
    async def demo_trigger(req: DemoTriggerRequest) -> dict[str, Any]:
        now = time.monotonic()
        if req.action == "simulate":
            if req.posture not in ("good", "slouching", "neck", "chin_up", "chair_slump", "standing", "phone", "eating", "away"):
                raise HTTPException(status_code=400, detail="Invalid simulated posture")
            runtime._simulated_mode = req.posture
            await runtime.broadcast_state()
            return {"simulated_mode": runtime._simulated_mode}

        if req.action == "clear_sim":
            runtime._simulated_mode = None
            await runtime.broadcast_state()
            return {"simulated_mode": None}

        if req.action == "surprise":
            emitted = runtime.personality.emit_popup(
                mood="curious",
                now=now,
                duration=6.5,
                surprise=True,
                maneuver=req.maneuver,
            )
            runtime._handle_emitted_event(emitted)
            await runtime.broadcast_state()
            return {"event": emitted}

        if req.action == "mood":
            mood = req.mood or "happy"
            level_map = {
                "happy": 0,
                "curious": 0,
                "stretch": 0,
                "nudge": 1,
                "teasing": 2,
                "annoyed": 3,
                "dramatic": 5,
            }
            if mood not in level_map:
                raise HTTPException(status_code=400, detail=f"Unsupported mood: {mood}")
            emitted = runtime.personality.emit_popup(
                mood=mood,
                now=now,
                duration=7.5,
                speech=req.speech,
                maneuver=req.maneuver,
                annoyance_level=level_map[mood],
            )
            runtime._handle_emitted_event(emitted)
            await runtime.broadcast_state()
            return {"event": emitted}

        raise HTTPException(status_code=400, detail=f"Unknown action: {req.action}")

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        want_preview = ws.query_params.get("preview", "0") == "1"
        role = ws.query_params.get("role", "dashboard")
        runtime.clients[ws] = {"preview": want_preview, "role": role}
        try:
            await ws.send_text(
                json.dumps(runtime.build_state_payload(include_preview=want_preview))
            )
            while True:
                msg = await ws.receive_text()
                try:
                    data = json.loads(msg)
                    if isinstance(data, dict) and "preview" in data:
                        runtime.clients[ws]["preview"] = bool(data["preview"])
                except json.JSONDecodeError:
                    pass
        except WebSocketDisconnect:
            pass
        finally:
            runtime.clients.pop(ws, None)

    # Serve built web app if present
    if WEB_DIST_DIR.exists():
        assets_dir = WEB_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        avatars_dir = WEB_DIST_DIR / "avatars"
        if avatars_dir.exists():
            app.mount("/avatars", StaticFiles(directory=str(avatars_dir)), name="avatars")

        @app.get("/favicon.svg")
        async def serve_favicon() -> FileResponse:
            return FileResponse(str(WEB_DIST_DIR / "favicon.svg"), media_type="image/svg+xml")

        @app.get("/pretzel-logo.jpg")
        async def serve_pretzel_logo() -> FileResponse:
            return FileResponse(str(WEB_DIST_DIR / "pretzel-logo.jpg"), media_type="image/jpeg")

        @app.get("/")
        @app.get("/overlay")
        async def serve_spa() -> FileResponse:
            return FileResponse(str(WEB_DIST_DIR / "index.html"))
    else:
        @app.get("/")
        async def root_placeholder() -> JSONResponse:
            return JSONResponse(
                {
                    "message": "UnSlouch daemon is running. Build web/ or run Vite dev server to view the dashboard.",
                    "api": "/api/state",
                }
            )

    return app


app = create_app(enable_hardware=os.environ.get("UNSLOUCH_NO_HARDWARE", "0") != "1")


def main() -> None:
    import uvicorn

    host = os.environ.get("UNSLOUCH_HOST", "0.0.0.0")
    port = int(os.environ.get("UNSLOUCH_PORT", "8765"))
    uvicorn.run(
        "unslouch_daemon.main:app",
        host=host,
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
