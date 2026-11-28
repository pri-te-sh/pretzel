from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "companion_name": "Veebo",
    "camera_index": 0,
    "fps": 5,
    "slouch_sensitivity": 0.45,  # 0.0 (very relaxed) to 1.0 (strict)
    "strict_neck_guard": True,   # Extra attention on forward head / cervical neck angle
    "slouch_grace_seconds": 12.0,
    "recovery_seconds": 3.5,
    "nudge_cooldown_seconds": 45.0,
    "sit_reminder_minutes": 45,
    "sound_enabled": True,
    "voice_enabled": True,
    "meeting_mode": False,
    "voice_name": "en-US-AvaMultilingualNeural",
    "surprise_enabled": True,
    "overlay_idle_hidden": True,
    "paused": False,
    "onboarding_completed": False,
}


class Storage:
    """Thread-safe SQLite store for settings, calibration, daily stats, and events."""

    def __init__(self, db_path: Path | None = None) -> None:
        if db_path is None:
            db_dir = Path.home() / ".unslouch"
            db_dir.mkdir(parents=True, exist_ok=True)
            db_path = db_dir / "unslouch.db"
        else:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv_store (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_stats (
                    day TEXT PRIMARY KEY,
                    good_seconds REAL NOT NULL DEFAULT 0,
                    slouch_seconds REAL NOT NULL DEFAULT 0,
                    sitting_seconds REAL NOT NULL DEFAULT 0,
                    standing_seconds REAL NOT NULL DEFAULT 0,
                    away_seconds REAL NOT NULL DEFAULT 0,
                    slouch_events INTEGER NOT NULL DEFAULT 0,
                    neck_alerts INTEGER NOT NULL DEFAULT 0,
                    chair_alerts INTEGER NOT NULL DEFAULT 0,
                    stretches_completed INTEGER NOT NULL DEFAULT 0,
                    longest_good_streak_sec REAL NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    kind TEXT NOT NULL,
                    mood TEXT NOT NULL,
                    message TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            # Safe schema migration for existing DBs
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(daily_stats)").fetchall()}
            if "neck_alerts" not in cols:
                conn.execute("ALTER TABLE daily_stats ADD COLUMN neck_alerts INTEGER NOT NULL DEFAULT 0")
            if "chair_alerts" not in cols:
                conn.execute("ALTER TABLE daily_stats ADD COLUMN chair_alerts INTEGER NOT NULL DEFAULT 0")
            if "stretches_completed" not in cols:
                conn.execute("ALTER TABLE daily_stats ADD COLUMN stretches_completed INTEGER NOT NULL DEFAULT 0")

    def get_settings(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM kv_store WHERE key = 'settings'"
            ).fetchone()
        merged = dict(DEFAULT_SETTINGS)
        if row:
            try:
                merged.update(json.loads(row["value"]))
            except json.JSONDecodeError:
                pass
        return merged

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_settings()
        for key, value in patch.items():
            if key in DEFAULT_SETTINGS:
                current[key] = value
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO kv_store (key, value) VALUES ('settings', ?)",
                (json.dumps(current),),
            )
        return current

    def get_calibration(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM kv_store WHERE key = 'calibration'"
            ).fetchone()
        if not row:
            return {"sitting": None, "standing": None}
        try:
            data = json.loads(row["value"])
            return {
                "sitting": data.get("sitting"),
                "standing": data.get("standing"),
            }
        except json.JSONDecodeError:
            return {"sitting": None, "standing": None}

    def save_calibration(self, pose_kind: str, baseline: dict[str, float]) -> dict[str, Any]:
        cal = self.get_calibration()
        cal[pose_kind] = {**baseline, "calibrated_at": time.time()}
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO kv_store (key, value) VALUES ('calibration', ?)",
                (json.dumps(cal),),
            )
        return cal

    def record_tick(
        self,
        dt: float,
        posture_state: str,
        activity_state: str,
        current_good_streak_sec: float,
        new_slouch_event: bool = False,
        primary_issue: str = "none",
        stretches_inc: int = 0,
    ) -> None:
        if dt <= 0 and stretches_inc <= 0:
            return
        today = date.today().isoformat()
        good_dt = dt if posture_state == "good" else 0.0
        slouch_dt = dt if posture_state == "slouching" else 0.0
        sit_dt = dt if activity_state == "sitting" else 0.0
        stand_dt = dt if activity_state == "standing" else 0.0
        away_dt = dt if activity_state == "away" else 0.0
        slouch_inc = 1 if new_slouch_event else 0
        neck_inc = (
            1
            if (new_slouch_event and primary_issue in ("forward_neck", "neck_overextended"))
            else 0
        )
        chair_inc = (
            1
            if (new_slouch_event and primary_issue in ("chair_slump", "hunched_forward", "side_lean"))
            else 0
        )

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_stats (
                    day, good_seconds, slouch_seconds, sitting_seconds,
                    standing_seconds, away_seconds, slouch_events,
                    neck_alerts, chair_alerts, stretches_completed, longest_good_streak_sec
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(day) DO UPDATE SET
                    good_seconds = good_seconds + excluded.good_seconds,
                    slouch_seconds = slouch_seconds + excluded.slouch_seconds,
                    sitting_seconds = sitting_seconds + excluded.sitting_seconds,
                    standing_seconds = standing_seconds + excluded.standing_seconds,
                    away_seconds = away_seconds + excluded.away_seconds,
                    slouch_events = slouch_events + excluded.slouch_events,
                    neck_alerts = neck_alerts + excluded.neck_alerts,
                    chair_alerts = chair_alerts + excluded.chair_alerts,
                    stretches_completed = stretches_completed + excluded.stretches_completed,
                    longest_good_streak_sec = MAX(longest_good_streak_sec, excluded.longest_good_streak_sec)
                """,
                (
                    today,
                    good_dt,
                    slouch_dt,
                    sit_dt,
                    stand_dt,
                    away_dt,
                    slouch_inc,
                    neck_inc,
                    chair_inc,
                    stretches_inc,
                    current_good_streak_sec,
                ),
            )

    def get_today_stats(self) -> dict[str, Any]:
        today = date.today().isoformat()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM daily_stats WHERE day = ?", (today,)
            ).fetchone()
        if not row:
            return {
                "day": today,
                "good_seconds": 0.0,
                "slouch_seconds": 0.0,
                "sitting_seconds": 0.0,
                "standing_seconds": 0.0,
                "away_seconds": 0.0,
                "slouch_events": 0,
                "neck_alerts": 0,
                "chair_alerts": 0,
                "stretches_completed": 0,
                "longest_good_streak_sec": 0.0,
                "posture_score": 100,
            }
        good = float(row["good_seconds"])
        slouch = float(row["slouch_seconds"])
        active = good + slouch
        score = int(round((good / active) * 100)) if active >= 5.0 else 100
        return {
            "day": row["day"],
            "good_seconds": round(good, 1),
            "slouch_seconds": round(slouch, 1),
            "sitting_seconds": round(float(row["sitting_seconds"]), 1),
            "standing_seconds": round(float(row["standing_seconds"]), 1),
            "away_seconds": round(float(row["away_seconds"]), 1),
            "slouch_events": int(row["slouch_events"]),
            "neck_alerts": int(row["neck_alerts"]),
            "chair_alerts": int(row["chair_alerts"]),
            "stretches_completed": int(row["stretches_completed"]),
            "longest_good_streak_sec": round(float(row["longest_good_streak_sec"]), 1),
            "posture_score": score,
        }

    def add_event(
        self, kind: str, mood: str, message: str, detail: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        ts = time.time()
        payload = detail or {}
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO events (ts, kind, mood, message, detail) VALUES (?, ?, ?, ?, ?)",
                (ts, kind, mood, message, json.dumps(payload)),
            )
            event_id = cur.lastrowid
            conn.execute(
                "DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT 100)"
            )
        return {
            "id": event_id,
            "ts": ts,
            "kind": kind,
            "mood": mood,
            "message": message,
            "detail": payload,
        }

    def get_recent_events(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, ts, kind, mood, message, detail FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        results = []
        for r in rows:
            try:
                detail = json.loads(r["detail"])
            except json.JSONDecodeError:
                detail = {}
            results.append(
                {
                    "id": r["id"],
                    "ts": r["ts"],
                    "kind": r["kind"],
                    "mood": r["mood"],
                    "message": r["message"],
                    "detail": detail,
                }
            )
        return results
