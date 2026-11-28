from __future__ import annotations

import asyncio
import hashlib
import platform
import queue
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Iterable

try:
    import edge_tts
except ImportError:  # pragma: no cover
    edge_tts = None  # type: ignore[assignment]


MOOD_VOICE_RATES: dict[str, int] = {
    "happy": 205,
    "curious": 195,
    "nudge": 185,
    "teasing": 190,
    "annoyed": 172,
    "dramatic": 198,
    "stretch": 182,
}

# Natural neural prosody tuning per mood for Edge Neural TTS
MOOD_NEURAL_PROSODY: dict[str, tuple[str, str]] = {
    "happy": ("+6%", "+4Hz"),
    "curious": ("+4%", "+3Hz"),
    "nudge": ("+0%", "+1Hz"),
    "teasing": ("+3%", "+2Hz"),
    "annoyed": ("-4%", "-3Hz"),
    "dramatic": ("+8%", "+4Hz"),
    "stretch": ("-2%", "+0Hz"),
}

# Fallback macOS system sound files when no web AudioContext is open
MOOD_SYSTEM_SOUNDS: dict[str, str] = {
    "happy": "/System/Library/Sounds/Glass.aiff",
    "curious": "/System/Library/Sounds/Pop.aiff",
    "nudge": "/System/Library/Sounds/Tink.aiff",
    "teasing": "/System/Library/Sounds/Frog.aiff",
    "annoyed": "/System/Library/Sounds/Basso.aiff",
    "dramatic": "/System/Library/Sounds/Sosumi.aiff",
    "stretch": "/System/Library/Sounds/Hero.aiff",
    "meeting": "/System/Library/Sounds/Tink.aiff",
}


def is_neural_voice(voice_name: str) -> bool:
    return "Neural" in voice_name


class AudioSpeaker:
    """Non-blocking natural neural TTS (with disk cache & pre-warming) + macOS fallback."""

    def __init__(self, enabled: bool = True, cache_dir: Path | None = None) -> None:
        self._enabled = enabled
        self._is_macos = platform.system() == "Darwin"
        self._has_say = self._is_macos and shutil.which("say") is not None
        self._has_afplay = self._is_macos and shutil.which("afplay") is not None
        self._cache_dir = cache_dir or (Path.home() / ".unslouch" / "voice_cache")
        if self._enabled:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._queue: queue.Queue[tuple[str, str, str, bool, bool]] = queue.Queue(maxsize=4)
        self._stop_event = threading.Event()
        self._current_proc: subprocess.Popen[bytes] | None = None
        self._speaking: bool = False
        self._synth_lock = threading.Lock()
        self._worker = threading.Thread(target=self._run, name="unslouch-audio", daemon=True)
        self._worker.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking or not self._queue.empty()

    def _cache_path(self, text: str, mood: str, voice_name: str) -> Path:
        rate, pitch = MOOD_NEURAL_PROSODY.get(mood, ("+0%", "+0Hz"))
        digest = hashlib.sha256(f"{voice_name}|{rate}|{pitch}|{text}".encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"{digest}.mp3"

    async def _synthesize_neural_async(self, text: str, mood: str, voice_name: str) -> Path | None:
        if edge_tts is None:
            return None
        target = self._cache_path(text, mood, voice_name)
        if target.exists() and target.stat().st_size > 256:
            return target
        rate, pitch = MOOD_NEURAL_PROSODY.get(mood, ("+0%", "+0Hz"))
        tmp = target.with_suffix(".tmp.mp3")
        try:
            comm = edge_tts.Communicate(text=text, voice=voice_name, rate=rate, pitch=pitch)
            await asyncio.wait_for(comm.save(str(tmp)), timeout=10.0)
            if tmp.exists() and tmp.stat().st_size > 256:
                tmp.replace(target)
                return target
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
        return None

    def _ensure_neural_clip(self, text: str, mood: str, voice_name: str) -> Path | None:
        target = self._cache_path(text, mood, voice_name)
        if target.exists() and target.stat().st_size > 256:
            return target
        try:
            return asyncio.run(self._synthesize_neural_async(text, mood, voice_name))
        except Exception:
            return None

    def prewarm_dialogue(self, voice_name: str, mood_lines: Iterable[tuple[str, str]]) -> None:
        """Pre-synthesize companion lines concurrently in the background so popups speak instantly."""
        if not self._enabled or edge_tts is None or not is_neural_voice(voice_name):
            return
        items = list(mood_lines)

        def _job() -> None:
            async def _batch() -> None:
                sem = asyncio.Semaphore(5)

                async def _one(mood: str, line: str) -> None:
                    if self._stop_event.is_set():
                        return
                    async with sem:
                        await self._synthesize_neural_async(line, mood, voice_name)

                await asyncio.gather(*(_one(m, t) for m, t in items), return_exceptions=True)

            try:
                asyncio.run(_batch())
            except Exception:
                pass

        threading.Thread(target=_job, name="unslouch-tts-prewarm", daemon=True).start()

    def speak(
        self,
        text: str,
        mood: str,
        voice_name: str = "en-US-AvaMultilingualNeural",
        voice_enabled: bool = True,
        play_native_sfx: bool = False,
    ) -> None:
        if not self._enabled or (not voice_enabled and not play_native_sfx):
            return
        # Drop any stale pending cues so the freshest reaction plays promptly
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        try:
            self._queue.put_nowait((text, mood, voice_name, voice_enabled, play_native_sfx))
        except queue.Full:
            pass

    def stop_speaking(self) -> None:
        """Immediately stop any active voice line (e.g. when entering Meeting Mode)."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        proc = self._current_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _play_cmd(self, cmd: list[str], timeout: float = 14.0) -> None:
        self._speaking = True
        try:
            self._current_proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._current_proc.wait(timeout=timeout)
        except Exception:
            if self._current_proc and self._current_proc.poll() is None:
                self._current_proc.kill()
        finally:
            self._current_proc = None
            self._speaking = False

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                text, mood, voice_name, voice_enabled, play_native_sfx = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if play_native_sfx and self._has_afplay:
                sound_file = MOOD_SYSTEM_SOUNDS.get(mood, "/System/Library/Sounds/Tink.aiff")
                vol = "0.28" if mood == "meeting" else "0.55"
                if sound_file:
                    self._play_cmd(["afplay", "-v", vol, sound_file], timeout=3.0)

            if not voice_enabled or not text:
                continue

            selected = voice_name or "en-US-AvaMultilingualNeural"
            played_neural = False
            if is_neural_voice(selected) and self._has_afplay and edge_tts is not None:
                clip = self._ensure_neural_clip(text, mood, selected)
                if clip and clip.exists():
                    self._play_cmd(["afplay", "-v", "0.95", str(clip)], timeout=14.0)
                    played_neural = True

            # Offline / macOS fallback
            if not played_neural and self._has_say:
                mac_voice = "Samantha" if is_neural_voice(selected) else selected
                rate = str(MOOD_VOICE_RATES.get(mood, 188))
                self._play_cmd(["say", "-v", mac_voice, "-r", rate, text], timeout=14.0)

    def close(self) -> None:
        self._stop_event.set()
        if self._current_proc and self._current_proc.poll() is None:
            self._current_proc.terminate()
