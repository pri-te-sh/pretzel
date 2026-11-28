import React, { useEffect, useState } from "react";
import { robotSynth } from "../audio/robotSynth";
import { useUnSlouch } from "../hooks/useUnSlouch";
import type { Mood } from "../types";
import {
  IconAnalytics,
  IconCamera,
  IconCheck,
  IconExternal,
  IconMic,
  IconMicOff,
  IconMonitor,
  IconPause,
  IconPlay,
  IconRefresh,
  IconSliders,
  IconSparkle,
  IconStretch,
  IconTarget,
} from "./Icons";
import { OnboardingFlow } from "./OnboardingFlow";
import { Posture3DView, type RenderMode3D, type ViewPreset3D } from "./Posture3DView";
import { AlignmentGauge, ScoreRing } from "./ScoreRing";
import { WeeboRobot } from "./WeeboRobot";

type ActiveTab = "stage" | "coach" | "stats" | "settings";

function formatDuration(totalSec: number): string {
  const sec = Math.max(0, Math.floor(totalSec));
  const hrs = Math.floor(sec / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  const rem = sec % 60;
  if (hrs > 0) return `${hrs}h ${mins}m`;
  if (mins > 0) return `${mins}m ${rem}s`;
  return `${rem}s`;
}

const VOICE_OPTIONS: { value: string; label: string }[] = [
  { value: "en-US-AvaMultilingualNeural", label: "Ava — Warm & Natural (Neural)" },
  { value: "en-US-EmmaMultilingualNeural", label: "Emma — Bright & Cheerful (Neural)" },
  { value: "en-US-AndrewMultilingualNeural", label: "Andrew — Expressive (Neural)" },
  { value: "en-US-BrianMultilingualNeural", label: "Brian — Smooth & Calm (Neural)" },
  { value: "en-US-AriaNeural", label: "Aria — Lively Companion (Neural)" },
  { value: "en-US-JennyNeural", label: "Jenny — Clear & Helpful (Neural)" },
  { value: "en-GB-SoniaNeural", label: "Sonia — British (Neural)" },
  { value: "en-GB-RyanNeural", label: "Ryan — British Witty (Neural)" },
  { value: "Samantha", label: "Samantha (macOS Offline)" },
  { value: "Daniel", label: "Daniel (macOS Offline)" },
];

const DEMO_MOODS: { mood: Mood; label: string }[] = [
  { mood: "happy", label: "Happy" },
  { mood: "curious", label: "Curious" },
  { mood: "nudge", label: "Gentle Nudge" },
  { mood: "teasing", label: "Teasing" },
  { mood: "annoyed", label: "Annoyed" },
  { mood: "dramatic", label: "Full Pretzel!" },
  { mood: "stretch", label: "Stretch" },
];

const SIM_MODES: {
  id:
    | "good"
    | "neck"
    | "chin_up"
    | "chair_slump"
    | "slouching"
    | "standing"
    | "phone"
    | "eating"
    | "away";
  label: string;
}[] = [
  { id: "good", label: "Upright" },
  { id: "neck", label: "Forward Neck" },
  { id: "chin_up", label: "Chin Up" },
  { id: "chair_slump", label: "Chair Slump" },
  { id: "slouching", label: "Full Pretzel" },
  { id: "standing", label: "Standing" },
  { id: "phone", label: "Phone" },
  { id: "eating", label: "Eating" },
  { id: "away", label: "Away" },
];

export const Dashboard: React.FC = () => {
  const {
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
  } = useUnSlouch("dashboard", true);

  const [tab, setTab] = useState<ActiveTab>("stage");
  const [stageMode, setStageMode] = useState<"split" | "3d" | "2d">("split");
  const [renderMode3D, setRenderMode3D] = useState<RenderMode3D>("both");
  const [preset3D, setPreset3D] = useState<ViewPreset3D>("iso");
  const [presetNonce, setPresetNonce] = useState(0);
  const [autoOrbit, setAutoOrbit] = useState(false);
  const [motionPaused, setMotionPaused] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [nameDraft, setNameDraft] = useState("Veebo");
  const [replayOnboarding, setReplayOnboarding] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return new URLSearchParams(window.location.search).get("onboarding") === "1";
  });
  const [onboardingDismissedLocally, setOnboardingDismissedLocally] = useState<boolean>(false);

  useEffect(() => {
    if (state?.settings.companion_name) {
      setNameDraft(state.settings.companion_name);
    }
  }, [state?.settings.companion_name]);

  const updateRangeProgress = (e: React.ChangeEvent<HTMLInputElement>) => {
    const min = Number(e.target.min || 0);
    const max = Number(e.target.max || 100);
    const val = Number(e.target.value);
    const pct = ((val - min) / (max - min)) * 100;
    e.target.style.setProperty("--progress", `${pct}%`);
  };

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((prev) => (prev === msg ? null : prev)), 3600);
  };

  const handleCalibrate = async (pose: "sitting" | "standing") => {
    const res = await calibrate(pose);
    showToast(res.message);
  };

  const selectPreset = (p: ViewPreset3D) => {
    setPreset3D(p);
    setPresetNonce((n) => n + 1);
    setAutoOrbit(false);
  };

  const companion = state?.companion;
  const posture = state?.posture;
  const activity = state?.activity;
  const coach = state?.coach;
  const stats = state?.stats;
  const settings = state?.settings;

  const totalDeskSec = Math.max(
    1,
    (stats?.sitting_seconds ?? 0) + (stats?.standing_seconds ?? 0)
  );
  const standingPct = Math.round(((stats?.standing_seconds ?? 0) / totalDeskSec) * 100);
  const sittingPct = 100 - standingPct;

  const neckStatus = posture?.neck_status ?? "aligned";
  const neckGaugeStatus: "good" | "warn" | "alert" =
    neckStatus === "forward_head" ? "alert" : neckStatus === "drifting" ? "warn" : "good";
  const chinGaugeStatus: "good" | "warn" | "alert" =
    neckStatus === "chin_up"
      ? "alert"
      : Math.abs(posture?.chin_tilt_delta_deg ?? 0) > 8
      ? "warn"
      : "good";

  const postureHeadline =
    posture?.posture_state === "slouching"
      ? "Pretzel Alert!"
      : posture?.posture_state === "away"
      ? "Desk Empty"
      : "Un-Pretzeled!";

  const chairLabel = (() => {
    switch (posture?.chair_posture) {
      case "chair_slump":
        return "C-Slump";
      case "hunched_forward":
        return "Hunched";
      case "side_lean":
        return "Side Lean";
      case "standing":
        return "Standing";
      case "away":
        return "Away";
      default:
        return "Upright";
    }
  })();

  const activityLabel = (() => {
    switch (activity?.activity) {
      case "eating":
        return "Snack Break (Paused)";
      case "drinking":
        return "Hydrating (Paused)";
      case "phone":
        return "Phone Leeway";
      case "stretching":
        return "Stretching!";
      case "reading":
        return "Reading";
      case "away":
        return "Away";
      default:
        return "Desk Work";
    }
  })();

  const renderVisionCanvas = (forceSplit = false) => {
    const mode = forceSplit ? "split" : stageMode;
    return (
      <div className={`zine-stage mode-${mode}`}>
        {mode !== "3d" && (
          <div className="zine-viewport cam-pane">
            {state?.preview_jpeg ? (
              <img
                src={`data:image/jpeg;base64,${state.preview_jpeg}`}
                alt="Live webcam posture feed"
                className="zine-cam-img"
              />
            ) : (
              <div className="zine-empty">
                <IconCamera size={28} />
                <p>
                  {state?.simulated_mode
                    ? `Simulator: ${state.simulated_mode}`
                    : state?.camera_ready
                    ? "Connecting webcam…"
                    : "Waiting for camera permission"}
                </p>
              </div>
            )}
            <span className="sticker-tag top-left bg-cream">
              <span className={`dot ${state?.camera_ready ? "green" : "amber"}`} />
              {state?.simulated_mode ? `SIM · ${state.simulated_mode}` : "LIVE CAM"}
            </span>
          </div>
        )}

        {mode !== "2d" && (
          <div className="zine-viewport buddy-pane">
            <Posture3DView
              joints={state?.pose_3d ?? []}
              posture={posture}
              renderMode={renderMode3D}
              preset={preset3D}
              presetNonce={presetNonce}
              autoOrbit={autoOrbit}
              onUserDrag={() => setAutoOrbit(false)}
              motionPaused={motionPaused}
            />
            <span className="sticker-tag top-left bg-mustard">3D BUDDY · DRAG 360°</span>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="zine-app">
      {/* ==================== BRIGHT COMIC-ZINE HEADER ==================== */}
      <header className="zine-header">
        <div className="zine-brand">
          <img
            src="/pretzel-logo.jpg"
            alt="Pretzel tangled stick-figure logo"
            className="zine-logo-img"
          />
          <div className="zine-brand-text">
            <div className="zine-title-row">
              <h1>Pretzel</h1>
              <span className={`sticker-pill state-${posture?.posture_state ?? "good"}`}>
                {postureHeadline}
              </span>
            </div>
            <p className="zine-tagline">
              {connected ? "Live" : "Reconnecting…"} ·{" "}
              {posture?.activity_state === "standing" ? "Standing" : "Sitting"} · {activityLabel}
              {activity && activity.detected_objects.length > 0
                ? ` · Spotted: ${activity.detected_objects[0]}`
                : ""}
            </p>
          </div>
        </div>

        <nav className="zine-nav" aria-label="Main views">
          <button
            type="button"
            className={`zine-tab ${tab === "stage" ? "active" : ""}`}
            onClick={() => setTab("stage")}
          >
            <IconMonitor size={16} />
            <span>Live Stage</span>
          </button>
          <button
            type="button"
            className={`zine-tab ${tab === "coach" ? "active" : ""}`}
            onClick={() => setTab("coach")}
          >
            <IconStretch size={16} />
            <span>Stretch Coach</span>
            {coach?.active && <span className="live-pill-dot" />}
          </button>
          <button
            type="button"
            className={`zine-tab ${tab === "stats" ? "active" : ""}`}
            onClick={() => setTab("stats")}
          >
            <IconAnalytics size={16} />
            <span>Stats &amp; Log</span>
          </button>
          <button
            type="button"
            className={`zine-tab ${tab === "settings" ? "active" : ""}`}
            onClick={() => setTab("settings")}
          >
            <IconSliders size={16} />
            <span>Settings &amp; Lab</span>
          </button>
        </nav>

        <div className="zine-header-actions">
          <button
            type="button"
            className={`zine-btn ${settings?.meeting_mode ? "bg-mustard" : ""}`}
            onClick={() => {
              const next = !settings?.meeting_mode;
              void updateSettings({ meeting_mode: next });
              if (next) {
                robotSynth.unlock();
                robotSynth.play("meeting_chime");
                showToast("Shh! Meeting Mode ON — voice muted, soft chime only.");
              } else {
                showToast("Meeting Mode OFF — Veebo has its voice back!");
              }
            }}
          >
            {settings?.meeting_mode ? <IconMicOff size={15} /> : <IconMic size={15} />}
            <span>{settings?.meeting_mode ? "Meeting: Shh" : "Voice On"}</span>
          </button>

          <button
            type="button"
            className="zine-btn"
            onClick={() => setMotionPaused((p) => !p)}
          >
            <span>{motionPaused ? "Resume Motion" : "Pause Motion"}</span>
          </button>

          <button
            type="button"
            className={`zine-btn ${state?.paused ? "bg-coral" : ""}`}
            onClick={() => void updateSettings({ paused: !state?.paused })}
          >
            {state?.paused ? <IconPlay size={14} /> : <IconPause size={14} />}
            <span>{state?.paused ? "Resume" : "Pause"}</span>
          </button>

          <a
            className="zine-icon-btn"
            href="/overlay"
            target="_blank"
            rel="noreferrer"
            title="Preview Desktop Overlay Route"
            aria-label="Preview Desktop Overlay Route"
          >
            <IconExternal size={15} />
          </a>
        </div>
      </header>

      {toast && (
        <div className="zine-toast" role="status">
          <IconCheck size={16} />
          <span>{toast}</span>
        </div>
      )}

      {/* ==================== TAB 1: LIVE STAGE (FULL-WIDTH COMIC SPREAD) ==================== */}
      {tab === "stage" && (
        <main className="zine-spread">
          {/* Left 68%: Big Bright Camera + 3D Comic Stage */}
          <section className="zine-card stage-card">
            <div className="stage-toolbar">
              <div className="zine-seg" role="group" aria-label="View layout">
                {(
                  [
                    { id: "split", label: "Split" },
                    { id: "3d", label: "3D Buddy" },
                    { id: "2d", label: "2D Cam" },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    className={`seg-chip ${stageMode === m.id ? "active" : ""}`}
                    onClick={() => setStageMode(m.id)}
                  >
                    {m.label}
                  </button>
                ))}
              </div>

              {stageMode !== "2d" && (
                <>
                  <div className="zine-seg" role="group" aria-label="3D model style">
                    {(
                      [
                        { id: "both", label: "Body+Stick" },
                        { id: "body", label: "Body" },
                        { id: "stick", label: "Stick" },
                      ] as const
                    ).map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        className={`seg-chip ${renderMode3D === s.id ? "active-mint" : ""}`}
                        onClick={() => setRenderMode3D(s.id)}
                      >
                        {s.label}
                      </button>
                    ))}
                  </div>

                  <div className="zine-seg" role="group" aria-label="3D camera angle">
                    {(
                      [
                        { id: "iso", label: "Iso" },
                        { id: "side", label: "Side" },
                        { id: "front", label: "Front" },
                      ] as const
                    ).map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        className={`seg-chip ${preset3D === p.id && !autoOrbit ? "active" : ""}`}
                        onClick={() => selectPreset(p.id)}
                      >
                        {p.label}
                      </button>
                    ))}
                    <button
                      type="button"
                      className={`seg-chip ${autoOrbit ? "active" : ""}`}
                      onClick={() => setAutoOrbit((v) => !v)}
                    >
                      Orbit
                    </button>
                  </div>
                </>
              )}

              <div className="toolbar-spacer" />

              <button
                type="button"
                className="zine-icon-btn"
                title="Reconnect camera"
                aria-label="Reconnect camera"
                disabled={busyAction === "reconnect"}
                onClick={() => void reconnectCamera()}
              >
                <IconRefresh size={15} />
              </button>
            </div>

            {renderVisionCanvas(false)}

            <div className="stage-bottom-bar">
              <div className="calibrate-btns">
                <button
                  type="button"
                  className="zine-btn bg-mustard"
                  disabled={busyAction === "calibrate-sitting"}
                  onClick={() => void handleCalibrate("sitting")}
                >
                  <IconTarget size={15} />
                  <span>{state?.calibration.sitting ? "Calibrate Sit ✓" : "Calibrate Sit"}</span>
                </button>
                <button
                  type="button"
                  className="zine-btn bg-sky"
                  disabled={busyAction === "calibrate-standing"}
                  onClick={() => void handleCalibrate("standing")}
                >
                  <IconTarget size={15} />
                  <span>
                    {state?.calibration.standing ? "Calibrate Stand ✓" : "Calibrate Stand"}
                  </span>
                </button>
              </div>

              <div className="leeway-wrap">
                <div className="leeway-meta">
                  <span>
                    {posture?.camera_view === "front" ? "Front 3D Depth" : "45° Profile"} · Patience
                    Meter
                  </span>
                  <strong>{Math.round((posture?.slouch_debt ?? 0) * 100)}%</strong>
                </div>
                <div className="zine-bar">
                  <div
                    className={`zine-bar-fill ${(posture?.slouch_debt ?? 0) > 0.6 ? "coral" : ""}`}
                    style={{ width: `${Math.round((posture?.slouch_debt ?? 0) * 100)}%` }}
                  />
                </div>
              </div>
            </div>
          </section>

          {/* Right 32%: Comic Companion + Score + Biomechanics Stack */}
          <aside className="zine-side-col">
            {/* Companion Comic Panel */}
            <section className="zine-card companion-card">
              <div className="card-top">
                <div>
                  <h2>{companion?.name ?? "Veebo"}</h2>
                  <p className="card-sub">
                    Mood: <strong>{companion?.mood ?? "idle"}</strong> · Annoyance{" "}
                    {companion?.annoyance_level ?? 0}/5
                  </p>
                </div>
                <button
                  type="button"
                  className="zine-btn bg-mustard sm"
                  onClick={() => void triggerDemo({ action: "surprise" })}
                >
                  <IconSparkle size={14} />
                  <span>Boop!</span>
                </button>
              </div>

              <div className="companion-center">
                <WeeboRobot
                  mood={companion?.mood ?? "happy"}
                  visorIcon={companion?.visor_icon ?? "eyes"}
                  annoyanceLevel={companion?.annoyance_level ?? 0}
                  speech={
                    companion?.speech ||
                    "Looking un-pretzeled! Keep that spine tall and I'll stay happy."
                  }
                  name={companion?.name ?? "Veebo"}
                  size="md"
                  motionPaused={motionPaused}
                  bubbleSide="bottom"
                />
              </div>
            </section>

            {/* Score & Quick Stretch Panel */}
            <section className="zine-card score-card">
              <div className="score-row">
                <ScoreRing
                  value={stats?.posture_score ?? 100}
                  size={92}
                  strokeWidth={9}
                  sublabel="Score"
                />
                <div className="score-kpis">
                  <div className="kpi-line">
                    <span>Good Streak</span>
                    <strong>{formatDuration(state?.good_streak_seconds ?? 0)}</strong>
                  </div>
                  <div className="kpi-line">
                    <span>Chair State</span>
                    <strong>{chairLabel}</strong>
                  </div>
                  <div className="kpi-line">
                    <span>Standing Split</span>
                    <strong>{standingPct}%</strong>
                  </div>
                  <div className="kpi-line">
                    <span>Stretches</span>
                    <strong>{stats?.stretches_completed ?? 0} done</strong>
                  </div>
                </div>
              </div>

              <div className="dual-bar">
                <div className="dual-sit" style={{ width: `${sittingPct}%` }} />
                <div className="dual-stand" style={{ width: `${standingPct}%` }} />
              </div>

              <button
                type="button"
                className="zine-btn bg-coral full"
                onClick={() => {
                  setTab("coach");
                  if (!coach?.active) void startCoach(undefined, true);
                }}
              >
                <IconStretch size={16} />
                <span>
                  {coach?.active ? "Jump to Active Stretch!" : "Un-Pretzel: 3-Step Desk Reset"}
                </span>
              </button>
            </section>

            {/* Neck & Chin Alignment Sticker Card */}
            <section className="zine-card gauges-card">
              <div className="card-top">
                <h2>Neck &amp; Chin Check</h2>
                <span className={`sticker-pill sm state-${neckGaugeStatus}`}>
                  {neckStatus === "chin_up"
                    ? "Chin Up!"
                    : neckStatus === "forward_head"
                    ? "Turtle Neck!"
                    : neckStatus === "drifting"
                    ? "Drifting"
                    : "Stacked!"}
                </span>
              </div>

              <div className="gauges-stack">
                <AlignmentGauge
                  title="Forward Neck Drift"
                  value={posture?.neck_delta_deg ?? 0}
                  min={-15}
                  max={25}
                  safeMin={-10}
                  safeMax={10}
                  status={neckGaugeStatus}
                  hint={
                    neckStatus === "forward_head"
                      ? "Glide ears back over shoulders!"
                      : "Nice neutral cervical stack."
                  }
                />
                <AlignmentGauge
                  title="Chin Pitch"
                  value={posture?.chin_tilt_delta_deg ?? 0}
                  min={-25}
                  max={25}
                  safeMin={-12}
                  safeMax={10}
                  status={chinGaugeStatus}
                  hint={
                    neckStatus === "chin_up"
                      ? "Drop chin slightly to level gaze!"
                      : "Eyes level — no overcorrection."
                  }
                />
              </div>
            </section>
          </aside>
        </main>
      )}

      {/* ==================== TAB 2: STRETCH COACH ==================== */}
      {tab === "coach" && (
        <main className="zine-two-col">
          <section className="zine-card stage-card">
            <div className="card-top">
              <div>
                <h2>Live Form Mirror</h2>
                <p className="card-sub">Hold poses or knock out reps — Veebo watches live!</p>
              </div>
            </div>
            {renderVisionCanvas(true)}
          </section>

          <section className="zine-card coach-panel">
            <div className="card-top">
              <div>
                <h2>
                  {coach?.active && coach.current_exercise
                    ? coach.current_exercise.name
                    : "Pick a Mobility Move"}
                </h2>
                <p className="card-sub">
                  {coach?.active && coach.current_exercise
                    ? `Step ${coach.step_index + 1} of ${coach.total_steps} · ${coach.current_exercise.target}`
                    : "5 vision-tracked exercises to un-knot your neck & spine"}
                </p>
              </div>
              {coach?.active ? (
                <div className="btn-group">
                  <button
                    type="button"
                    className="zine-btn sm"
                    onClick={() => void toggleCoachSimForm(!coach.simulate_good_form)}
                  >
                    {coach.simulate_good_form ? "Stop Sim" : "Sim Form"}
                  </button>
                  <button type="button" className="zine-btn sm bg-mustard" onClick={() => void skipCoach()}>
                    Skip
                  </button>
                  <button type="button" className="zine-btn sm" onClick={() => void stopCoach()}>
                    End
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="zine-btn bg-coral"
                  onClick={() => void startCoach(undefined, true)}
                >
                  <IconPlay size={14} />
                  <span>Start 3-Step Reset</span>
                </button>
              )}
            </div>

            {coach?.active && coach.current_exercise ? (
              <div className="coach-live-box">
                <ScoreRing
                  value={coach.percent}
                  size={146}
                  strokeWidth={11}
                  label={
                    coach.current_exercise.kind === "reps"
                      ? `${Math.floor(coach.progress)}/${coach.target_value}`
                      : `${coach.progress.toFixed(1)}s`
                  }
                  sublabel={
                    coach.current_exercise.kind === "reps" ? "Reps" : `of ${coach.target_value}s`
                  }
                  color={coach.in_position ? "#1FB87E" : "#E8A21A"}
                />
                <span className={`sticker-pill ${coach.in_position ? "state-good" : "state-warn"}`}>
                  {coach.in_position ? "Nailing It!" : "Get Into Position"}
                </span>
                <p className="coach-cue">{coach.feedback}</p>
                <p className="card-sub">{coach.current_exercise.instruction}</p>
              </div>
            ) : (
              <div className="exercise-list">
                {(coach?.exercises ?? []).map((ex) => (
                  <button
                    key={ex.id}
                    type="button"
                    className="exercise-row"
                    onClick={() => void startCoach(ex.id, false)}
                  >
                    <div>
                      <strong>{ex.name}</strong>
                      <span>
                        {ex.target} · {ex.instruction}
                      </span>
                    </div>
                    <span className="exercise-badge">
                      {ex.kind === "reps" ? `${ex.target_value} reps` : `${ex.target_value}s`}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </main>
      )}

      {/* ==================== TAB 3: DAILY STATS & LOG ==================== */}
      {tab === "stats" && (
        <main className="zine-stats-grid">
          <section className="zine-card stats-hero-card">
            <div className="stats-hero-left">
              <ScoreRing
                value={stats?.posture_score ?? 100}
                size={134}
                strokeWidth={11}
                sublabel="Today"
              />
              <span className="card-sub">{stats?.day ?? "Today"}</span>
            </div>
            <div className="stats-tiles">
              <div className="zine-tile bg-mint-soft">
                <span>Aligned Time</span>
                <strong>{formatDuration(stats?.good_seconds ?? 0)}</strong>
              </div>
              <div className="zine-tile bg-coral-soft">
                <span>Pretzel Time</span>
                <strong>{formatDuration(stats?.slouch_seconds ?? 0)}</strong>
              </div>
              <div className="zine-tile bg-mustard-soft">
                <span>Best Streak</span>
                <strong>{formatDuration(stats?.longest_good_streak_sec ?? 0)}</strong>
              </div>
              <div className="zine-tile">
                <span>Neck Nudges</span>
                <strong>{stats?.neck_alerts ?? 0}</strong>
              </div>
              <div className="zine-tile">
                <span>Chair Nudges</span>
                <strong>{stats?.chair_alerts ?? 0}</strong>
              </div>
              <div className="zine-tile bg-sky-soft">
                <span>Stretches Done</span>
                <strong>{stats?.stretches_completed ?? 0}</strong>
              </div>
            </div>
          </section>

          <section className="zine-card">
            <div className="card-top">
              <div>
                <h2>Sit vs. Stand Split</h2>
                <p className="card-sub">
                  Sitting {formatDuration(stats?.sitting_seconds ?? 0)} · Standing{" "}
                  {formatDuration(stats?.standing_seconds ?? 0)}
                </p>
              </div>
              <strong>{standingPct}% Standing</strong>
            </div>
            <div className="dual-bar tall">
              <div className="dual-sit" style={{ width: `${sittingPct}%` }} />
              <div className="dual-stand" style={{ width: `${standingPct}%` }} />
            </div>
          </section>

          <section className="zine-card">
            <div className="card-top">
              <div>
                <h2>Veebo&apos;s Diary</h2>
                <p className="card-sub">Recent roasts, nudges, and posture trophies</p>
              </div>
            </div>
            <ul className="diary-list">
              {events.length === 0 ? (
                <li className="card-sub">No entries yet — hit Boop! on Live Stage.</li>
              ) : (
                events.map((ev) => (
                  <li key={ev.id} className="diary-row">
                    <span className={`diary-dot mood-dot-${ev.mood}`} aria-hidden="true" />
                    <div className="diary-body">
                      <div className="diary-meta">
                        <strong>{ev.mood}</strong>
                        <time>{new Date(ev.ts * 1000).toLocaleTimeString()}</time>
                      </div>
                      <p>{ev.message}</p>
                    </div>
                  </li>
                ))
              )}
            </ul>
          </section>
        </main>
      )}

      {/* ==================== TAB 4: SETTINGS & FUN LAB ==================== */}
      {tab === "settings" && (
        <main className="zine-two-col">
          <section className="zine-card">
            <div className="card-top">
              <div>
                <h2>Pretzel Preferences</h2>
                <p className="card-sub">All saved locally in SQLite</p>
              </div>
            </div>

            {settings && (
              <form className="pref-form" onSubmit={(e) => e.preventDefault()}>
                <div className="pref-row">
                  <label htmlFor="companion-name">Companion Name</label>
                  <div className="inline-field">
                    <input
                      id="companion-name"
                      type="text"
                      value={nameDraft}
                      onChange={(e) => setNameDraft(e.target.value)}
                      onBlur={() => void updateSettings({ companion_name: nameDraft })}
                    />
                    <button
                      type="button"
                      className="zine-btn sm bg-mustard"
                      onClick={() => void updateSettings({ companion_name: nameDraft })}
                    >
                      Save
                    </button>
                  </div>
                </div>

                <div className="pref-row">
                  <label htmlFor="voice-select">Companion Voice</label>
                  <select
                    id="voice-select"
                    value={settings.voice_name}
                    onChange={(e) => void updateSettings({ voice_name: e.target.value })}
                  >
                    {VOICE_OPTIONS.map((v) => (
                      <option key={v.value} value={v.value}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="pref-slider">
                  <div className="pref-slider-head">
                    <label htmlFor="sensitivity">Posture Sensitivity</label>
                    <strong>{Math.round(settings.slouch_sensitivity * 100)}%</strong>
                  </div>
                  <input
                    id="sensitivity"
                    type="range"
                    min={0.15}
                    max={0.95}
                    step={0.05}
                    value={settings.slouch_sensitivity}
                    onChange={(e) => {
                      updateRangeProgress(e);
                      void updateSettings({ slouch_sensitivity: Number(e.target.value) });
                    }}
                  />
                </div>

                <div className="pref-slider">
                  <div className="pref-slider-head">
                    <label htmlFor="grace">Slouch Leeway Before Nudge</label>
                    <strong>{settings.slouch_grace_seconds}s</strong>
                  </div>
                  <input
                    id="grace"
                    type="range"
                    min={4}
                    max={30}
                    step={1}
                    value={settings.slouch_grace_seconds}
                    onChange={(e) => {
                      updateRangeProgress(e);
                      void updateSettings({ slouch_grace_seconds: Number(e.target.value) });
                    }}
                  />
                </div>

                <div className="pref-slider">
                  <div className="pref-slider-head">
                    <label htmlFor="cooldown">Cooldown Between Nudges</label>
                    <strong>{settings.nudge_cooldown_seconds ?? 45}s</strong>
                  </div>
                  <input
                    id="cooldown"
                    type="range"
                    min={15}
                    max={120}
                    step={5}
                    value={settings.nudge_cooldown_seconds ?? 45}
                    onChange={(e) => {
                      updateRangeProgress(e);
                      void updateSettings({ nudge_cooldown_seconds: Number(e.target.value) });
                    }}
                  />
                </div>

                <div className="pref-slider">
                  <div className="pref-slider-head">
                    <label htmlFor="sit-reminder">Stretch Break Reminder</label>
                    <strong>{settings.sit_reminder_minutes} min</strong>
                  </div>
                  <input
                    id="sit-reminder"
                    type="range"
                    min={15}
                    max={90}
                    step={5}
                    value={settings.sit_reminder_minutes}
                    onChange={(e) => {
                      updateRangeProgress(e);
                      void updateSettings({ sit_reminder_minutes: Number(e.target.value) });
                    }}
                  />
                </div>

                <div className="pref-toggles">
                  <label className="check-row" htmlFor="neck-guard-toggle">
                    <input
                      id="neck-guard-toggle"
                      type="checkbox"
                      className="brand-checkbox"
                      checked={settings.strict_neck_guard !== false}
                      onChange={(e) =>
                        void updateSettings({ strict_neck_guard: e.target.checked })
                      }
                    />
                    <span>Strict Forward-Neck &amp; Chin-Tilt Guard</span>
                  </label>
                  <label className="check-row" htmlFor="meeting-toggle">
                    <input
                      id="meeting-toggle"
                      type="checkbox"
                      className="brand-checkbox"
                      checked={Boolean(settings.meeting_mode)}
                      onChange={(e) => void updateSettings({ meeting_mode: e.target.checked })}
                    />
                    <span>Meeting Mode (mute voice prompts, soft chime only)</span>
                  </label>
                  <label className="check-row" htmlFor="sound-toggle">
                    <input
                      id="sound-toggle"
                      type="checkbox"
                      className="brand-checkbox"
                      checked={settings.sound_enabled}
                      onChange={(e) => void updateSettings({ sound_enabled: e.target.checked })}
                    />
                    <span>Synthesized Robot Sound Effects</span>
                  </label>
                  <label className="check-row" htmlFor="voice-toggle">
                    <input
                      id="voice-toggle"
                      type="checkbox"
                      className="brand-checkbox"
                      checked={settings.voice_enabled}
                      onChange={(e) => void updateSettings({ voice_enabled: e.target.checked })}
                    />
                    <span>Spoken Companion Voice Lines</span>
                  </label>
                  <label className="check-row" htmlFor="surprise-toggle">
                    <input
                      id="surprise-toggle"
                      type="checkbox"
                      className="brand-checkbox"
                      checked={settings.surprise_enabled}
                      onChange={(e) => void updateSettings({ surprise_enabled: e.target.checked })}
                    />
                    <span>Spontaneous Check-Ins &amp; Standing Cheers</span>
                  </label>
                </div>
              </form>
            )}
          </section>

          <section className="zine-card">
            <div className="card-top">
              <div>
                <h2>Chaos &amp; Test Lab</h2>
                <p className="card-sub">Poke Veebo or puppet your 3D Buddy</p>
              </div>
              <button
                type="button"
                className="zine-btn bg-coral sm"
                onClick={() => void triggerDemo({ action: "surprise" })}
              >
                <IconSparkle size={14} />
                <span>Surprise!</span>
              </button>
            </div>

            <div className="lab-section">
              <h3>Test Moods &amp; Audio</h3>
              <div className="lab-chips">
                {DEMO_MOODS.map(({ mood, label }) => (
                  <button
                    key={mood}
                    type="button"
                    className="zine-chip"
                    onClick={() => void triggerDemo({ action: "mood", mood })}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="lab-section">
              <h3>Simulate Posture on 3D Buddy</h3>
              <div className="lab-chips">
                {SIM_MODES.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    className={`zine-chip ${state?.simulated_mode === m.id ? "active" : ""}`}
                    onClick={() => void triggerDemo({ action: "simulate", posture: m.id })}
                  >
                    {m.label}
                  </button>
                ))}
                {state?.simulated_mode && (
                  <button
                    type="button"
                    className="zine-chip bg-mint-soft"
                    onClick={() => void triggerDemo({ action: "clear_sim" })}
                  >
                    Back to Live Camera
                  </button>
                )}
              </div>
            </div>
            <div className="lab-section">
              <h3>Welcome &amp; Voice Setup</h3>
              <div className="lab-chips">
                <button
                  type="button"
                  className="zine-btn bg-mustard"
                  onClick={() => {
                    setOnboardingDismissedLocally(false);
                    setReplayOnboarding(true);
                  }}
                >
                  <IconSparkle size={14} />
                  <span>Replay Splash &amp; Voice Wizard</span>
                </button>
              </div>
            </div>
          </section>
        </main>
      )}

      {state &&
        (replayOnboarding ||
          (!onboardingDismissedLocally && state.settings.onboarding_completed === false)) && (
          <OnboardingFlow
            state={state}
            voiceOptions={VOICE_OPTIONS}
            busyAction={busyAction}
            motionPaused={motionPaused}
            onUpdateSettings={updateSettings}
            onCalibrate={calibrate}
            onReconnectCamera={reconnectCamera}
            onSpeak={speakOnboarding}
            onSetActive={setOnboardingActive}
            onFinish={async () => {
              setOnboardingDismissedLocally(true);
              setReplayOnboarding(false);
              await updateSettings({ onboarding_completed: true });
              showToast("Welcome to Pretzel — you're calibrated & ready!");
            }}
          />
        )}
    </div>
  );
};
