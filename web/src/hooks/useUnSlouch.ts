import { useCallback, useEffect, useRef, useState } from "react";
import { robotSynth } from "../audio/robotSynth";
import type { CompanionEvent, DaemonStatePayload, Settings } from "../types";

function getWsUrl(role: "dashboard" | "overlay", preview: boolean): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.host;
  return `${proto}//${host}/ws?role=${role}&preview=${preview ? "1" : "0"}`;
}

export function useUnSlouch(role: "dashboard" | "overlay", enablePreview = false) {
  const [state, setState] = useState<DaemonStatePayload | null>(null);
  const [events, setEvents] = useState<CompanionEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const lastPopupIdRef = useRef<number>(0);

  const fetchEvents = useCallback(async () => {
    try {
      const res = await fetch("/api/events?limit=25");
      if (res.ok) {
        const data = (await res.json()) as { events: CompanionEvent[] };
        setEvents(data.events);
      }
    } catch {
      // Ignore transient reconnect failures
    }
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      ws = new WebSocket(getWsUrl(role, enablePreview));
      ws.onopen = () => {
        setConnected(true);
        if (role === "dashboard") {
          void fetchEvents();
        }
      };
      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data) as DaemonStatePayload;
          setState(data);

          const popupId = data.companion?.popup_id ?? 0;
          if (popupId > lastPopupIdRef.current) {
            const isFirstHydration = lastPopupIdRef.current === 0;
            lastPopupIdRef.current = popupId;
            if (!isFirstHydration && (data.settings?.sound_enabled || data.settings?.meeting_mode)) {
              const sfx = data.settings?.meeting_mode ? "meeting_chime" : data.companion.sfx;
              robotSynth.play(sfx);
            }
            if (role === "dashboard") {
              void fetchEvents();
            }
          }
        } catch {
          // Ignore malformed frame
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (!disposed) {
          reconnectTimer = window.setTimeout(connect, 1500);
        }
      };
      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();
    return () => {
      disposed = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [role, enablePreview, fetchEvents]);

  const updateSettings = useCallback(async (patch: Partial<Settings>) => {
    robotSynth.unlock();
    await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
  }, []);

  const calibrate = useCallback(async (pose: "sitting" | "standing", silent = false) => {
    robotSynth.unlock();
    setBusyAction(`calibrate-${pose}`);
    try {
      const qs = silent ? "?silent=1" : "";
      const res = await fetch(`/api/calibrate/${pose}${qs}`, { method: "POST" });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        return { ok: false, message: body.detail || "Calibration failed" };
      }
      return { ok: true, message: `Calibrated ${pose} posture!` };
    } finally {
      setBusyAction(null);
    }
  }, []);

  const setOnboardingActive = useCallback(async (active: boolean) => {
    await fetch("/api/onboarding/active", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active }),
    }).catch(() => {});
  }, []);

  const speakOnboarding = useCallback(
    async (text: string, mood = "happy", interrupt = true, forceVoice = true) => {
      robotSynth.unlock();
      await fetch("/api/onboarding/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          mood,
          interrupt,
          force_voice: forceVoice,
        }),
      }).catch(() => {});
    },
    []
  );

  const triggerDemo = useCallback(
    async (payload: {
      action: "mood" | "simulate" | "clear_sim" | "surprise";
      mood?: string;
      posture?: string;
      maneuver?: string;
    }) => {
      robotSynth.unlock();
      await fetch("/api/demo/trigger", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    },
    []
  );

  const reconnectCamera = useCallback(async () => {
    setBusyAction("reconnect");
    try {
      await fetch("/api/camera/reconnect", { method: "POST" });
    } finally {
      setBusyAction(null);
    }
  }, []);

  const startCoach = useCallback(async (exerciseId?: string, routine = false) => {
    robotSynth.unlock();
    await fetch("/api/coach/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exercise_id: exerciseId ?? null, routine }),
    });
  }, []);

  const skipCoach = useCallback(async () => {
    robotSynth.unlock();
    await fetch("/api/coach/skip", { method: "POST" });
  }, []);

  const stopCoach = useCallback(async () => {
    await fetch("/api/coach/stop", { method: "POST" });
  }, []);

  const toggleCoachSimForm = useCallback(async (enabled: boolean) => {
    robotSynth.unlock();
    await fetch("/api/coach/simulate_form", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    });
  }, []);

  return {
    state,
    events,
    connected,
    busyAction,
    updateSettings,
    calibrate,
    triggerDemo,
    reconnectCamera,
    startCoach,
    skipCoach,
    stopCoach,
    toggleCoachSimForm,
    setOnboardingActive,
    speakOnboarding,
  };
}
