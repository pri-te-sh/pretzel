import React, { useCallback, useEffect, useRef, useState } from "react";
import { robotSynth } from "../audio/robotSynth";
import type { DaemonStatePayload, Mood, Settings } from "../types";
import {
  IconCamera,
  IconCheck,
  IconMic,
  IconMicOff,
  IconPlay,
  IconRefresh,
  IconSparkle,
  IconTarget,
} from "./Icons";
import { Posture3DView } from "./Posture3DView";
import { WeeboRobot } from "./WeeboRobot";

export interface OnboardingVoiceOption {
  value: string;
  label: string;
}

interface OnboardingFlowProps {
  state: DaemonStatePayload;
  voiceOptions: OnboardingVoiceOption[];
  busyAction: string | null;
  motionPaused: boolean;
  onUpdateSettings: (patch: Partial<Settings>) => Promise<void>;
  onCalibrate: (
    pose: "sitting" | "standing",
    silent?: boolean
  ) => Promise<{ ok: boolean; message: string }>;
  onReconnectCamera: () => Promise<void>;
  onSpeak: (text: string, mood?: string, interrupt?: boolean, forceVoice?: boolean) => Promise<void>;
  onSetActive: (active: boolean) => Promise<void>;
  onFinish: () => Promise<void>;
}

type Phase = "splash" | "wizard";
type VibeId = "balanced" | "chill" | "meeting";

const STEP_LABELS = ["Camera", "Sit Tall", "Stand", "Your Vibe", "Ready!"];

function getStepLine(step: number, name: string): { mood: Mood; text: string } {
  const n = name.trim() || "Veebo";
  switch (step) {
    case 0:
      return {
        mood: "happy",
        text: `Hey! I'm ${n}, your Pretzel posture buddy. Let's dial in your camera and baseline—it takes about thirty seconds. Whenever you see yourself in the frame, click Next!`,
      };
    case 1:
      return {
        mood: "curious",
        text: "First up, sitting posture! Sit tall in your chair, stack your ears over your shoulders, relax your jaw, and hit Calibrate Sitting when you're ready.",
      };
    case 2:
      return {
        mood: "curious",
        text: "Got a standing desk? Stand tall facing your screen and hit Calibrate Standing—or click Skip if you mostly sit.",
      };
    case 3:
      return {
        mood: "curious",
        text: "Almost done! Pick how chatty you want me to be—balanced, chill, or quiet chimes for meetings.",
      };
    default:
      return {
        mood: "happy",
        text: "You're all set! Keep that spine tall, and I'll only chime in when you start turning into a pretzel.",
      };
  }
}

export const OnboardingFlow: React.FC<OnboardingFlowProps> = ({
  state,
  voiceOptions,
  busyAction,
  motionPaused,
  onUpdateSettings,
  onCalibrate,
  onReconnectCamera,
  onSpeak,
  onSetActive,
  onFinish,
}) => {
  const [phase, setPhase] = useState<Phase>("splash");
  const [step, setStep] = useState<number>(0);
  const [voiceGuideOn, setVoiceGuideOn] = useState<boolean>(true);
  const [splashProgress, setSplashProgress] = useState<number>(0);
  const [closing, setClosing] = useState<boolean>(false);

  const [nameDraft, setNameDraft] = useState<string>(state.settings.companion_name || "Veebo");
  const [sitLockedNow, setSitLockedNow] = useState<boolean>(false);
  const [standLockedNow, setStandLockedNow] = useState<boolean>(false);
  const [countdown, setCountdown] = useState<number | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [selectedVibe, setSelectedVibe] = useState<VibeId>(() =>
    state.settings.meeting_mode
      ? "meeting"
      : (state.settings.nudge_cooldown_seconds ?? 45) >= 65
      ? "chill"
      : "balanced"
  );

  const companionName = state.settings.companion_name || "Veebo";
  const currentPrompt = getStepLine(step, companionName);
  const [spokenBubble, setSpokenBubble] = useState<string>(currentPrompt.text);
  const [veeboMood, setVeeboMood] = useState<Mood>("happy");

  const countdownTimerRef = useRef<number | null>(null);
  const lastSpokenStepRef = useRef<number>(-1);

  // Tell daemon onboarding is open so background slouch nagging pauses cleanly
  useEffect(() => {
    void onSetActive(true);
    return () => {
      if (countdownTimerRef.current !== null) {
        window.clearInterval(countdownTimerRef.current);
      }
      void onSetActive(false);
    };
  }, [onSetActive]);

  // Splash screen playful auto-advance (~3.2s) unless reduced-motion is preferred
  useEffect(() => {
    if (phase !== "splash") return;
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || motionPaused) {
      setSplashProgress(100);
      return;
    }

    const totalMs = 3100;
    const started = performance.now();
    let raf = 0;

    const tick = (now: number) => {
      const pct = Math.min(100, ((now - started) / totalMs) * 100);
      setSplashProgress(pct);
      if (pct >= 100) {
        setPhase("wizard");
        return;
      }
      raf = window.requestAnimationFrame(tick);
    };

    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [phase, motionPaused]);

  const speakLine = useCallback(
    (text: string, mood: Mood = "happy") => {
      setSpokenBubble(text);
      setVeeboMood(mood);
      if (voiceGuideOn) {
        void onSpeak(text, mood, true, true);
      }
    },
    [onSpeak, voiceGuideOn]
  );

  // Speak step narration automatically when entering wizard or advancing steps
  useEffect(() => {
    if (phase !== "wizard") return;
    if (lastSpokenStepRef.current === step) return;
    lastSpokenStepRef.current = step;
    setFeedbackMsg(null);
    const { mood, text } = getStepLine(step, companionName);
    speakLine(text, mood);
  }, [phase, step, companionName, speakLine]);

  // Cancel active countdown if step changes
  useEffect(() => {
    if (countdownTimerRef.current !== null) {
      window.clearInterval(countdownTimerRef.current);
      countdownTimerRef.current = null;
      setCountdown(null);
    }
  }, [step]);

  const beginWizard = () => {
    robotSynth.unlock();
    robotSynth.play("happy_chirp");
    setPhase("wizard");
  };

  const completeAndClose = async () => {
    setClosing(true);
    await onSetActive(false);
    window.setTimeout(() => {
      void onFinish();
    }, motionPaused ? 40 : 220);
  };

  const runCalibration = useCallback(
    async (pose: "sitting" | "standing") => {
      setFeedbackMsg(null);
      const res = await onCalibrate(pose, true);
      if (!res.ok) {
        setFeedbackMsg(res.message);
        speakLine(
          "Hmm, I can't quite see your shoulders yet. Step into the camera frame and try again!",
          "curious"
        );
        return;
      }
      robotSynth.play("stand_fanfare");
      if (pose === "sitting") {
        setSitLockedNow(true);
        setFeedbackMsg("Sitting baseline locked in!");
        speakLine(
          "Awesome! Your sitting baseline is locked in. Click Next whenever you're ready.",
          "happy"
        );
      } else {
        setStandLockedNow(true);
        setFeedbackMsg("Standing baseline locked in!");
        speakLine("Nice! Your standing baseline is locked in too.", "happy");
      }
    },
    [onCalibrate, speakLine]
  );

  const startHandsFreeCountdown = (pose: "sitting" | "standing") => {
    if (countdownTimerRef.current !== null) {
      window.clearInterval(countdownTimerRef.current);
    }
    setFeedbackMsg(null);
    setCountdown(3);
    speakLine("Hold tall! Locking in three, two, one.", "curious");

    let left = 3;
    countdownTimerRef.current = window.setInterval(() => {
      left -= 1;
      if (left > 0) {
        setCountdown(left);
        robotSynth.play("nudge_ping");
      } else {
        if (countdownTimerRef.current !== null) {
          window.clearInterval(countdownTimerRef.current);
          countdownTimerRef.current = null;
        }
        setCountdown(null);
        void runCalibration(pose);
      }
    }, 1000);
  };

  const applyVibe = async (vibe: VibeId) => {
    setSelectedVibe(vibe);
    robotSynth.play("happy_chirp");
    if (vibe === "balanced") {
      await onUpdateSettings({
        meeting_mode: false,
        voice_enabled: true,
        sound_enabled: true,
        nudge_cooldown_seconds: 45,
        slouch_grace_seconds: 12,
        slouch_sensitivity: 0.45,
        strict_neck_guard: true,
      });
    } else if (vibe === "chill") {
      await onUpdateSettings({
        meeting_mode: false,
        voice_enabled: true,
        sound_enabled: true,
        nudge_cooldown_seconds: 75,
        slouch_grace_seconds: 18,
        slouch_sensitivity: 0.35,
        strict_neck_guard: true,
      });
    } else {
      await onUpdateSettings({
        meeting_mode: true,
        voice_enabled: true,
        sound_enabled: true,
        nudge_cooldown_seconds: 60,
        slouch_grace_seconds: 14,
      });
    }
  };

  const toggleVoiceGuide = () => {
    const next = !voiceGuideOn;
    setVoiceGuideOn(next);
    if (!next) {
      void onSetActive(true);
    } else {
      const { mood, text } = getStepLine(step, companionName);
      void onSpeak(text, mood, true, true);
    }
  };

  const personPresent = Boolean(state.posture?.metrics?.present);
  const hasSitting = Boolean(state.calibration?.sitting) || sitLockedNow;
  const hasStanding = Boolean(state.calibration?.standing) || standLockedNow;

  // ==================== PHASE 0: CELEBRATORY RISOGRAPH SPLASH SCREEN ====================
  if (phase === "splash") {
    return (
      <div
        className={`onb-backdrop splash-screen ${motionPaused ? "motion-paused" : ""}`}
        data-closing={closing ? "" : undefined}
        role="dialog"
        aria-modal="true"
        aria-label="Welcome to Pretzel"
      >
        <div className="splash-sunburst" aria-hidden="true" />
        <div className="splash-card">
          <div className="splash-stamp-wrap">
            <img
              src="/pretzel-logo.jpg"
              alt="Pretzel tangled stick-figure doodle logo"
              className="splash-logo-stamp"
            />
            <span className="splash-sticker-tag">100% LOCAL · ZERO CLOUD</span>
          </div>

          <h1 className="splash-title">Pretzel</h1>
          <div className="splash-ribbon">DON&apos;T TURN INTO ONE!</div>
          <p className="splash-sub">
            Your playful, voice-guided posture buddy &amp; 3D spine mirror.
          </p>

          <div className="splash-actions">
            <button
              type="button"
              className="zine-btn bg-coral splash-cta"
              onClick={beginWizard}
            >
              <IconPlay size={16} />
              <span>Start Voice-Guided Setup</span>
            </button>
            <button
              type="button"
              className="zine-btn bg-cream"
              onClick={() => void completeAndClose()}
            >
              Skip to Studio
            </button>
          </div>

          <div className="splash-loader-wrap" aria-hidden="true">
            <div className="zine-bar">
              <div className="zine-bar-fill" style={{ width: `${splashProgress}%` }} />
            </div>
            <span className="splash-loader-hint">
              {motionPaused
                ? "Click Start whenever you're ready"
                : "Launching voice-guided setup…"}
            </span>
          </div>
        </div>
      </div>
    );
  }

  // ==================== PHASE 1: VOICE-GUIDED ONBOARDING WIZARD ====================
  return (
    <div
      className={`onb-backdrop wizard-screen ${motionPaused ? "motion-paused" : ""}`}
      data-closing={closing ? "" : undefined}
      role="dialog"
      aria-modal="true"
      aria-label="Pretzel Voice-Guided Onboarding Wizard"
    >
      <div className="onb-shell">
        {/* Wizard Header */}
        <header className="onb-header">
          <div className="onb-brand">
            <img
              src="/pretzel-logo.jpg"
              alt="Pretzel logo"
              className="onb-mini-logo"
            />
            <div>
              <strong>Pretzel Quick Setup</strong>
              <span>Step {step + 1} of {STEP_LABELS.length}</span>
            </div>
          </div>

          <ol className="onb-stepper" aria-label="Onboarding steps">
            {STEP_LABELS.map((label, idx) => (
              <li
                key={label}
                className={`onb-step-pill ${
                  idx === step ? "current" : idx < step ? "done" : ""
                }`}
              >
                <span className="onb-step-num">
                  {idx < step ? <IconCheck size={12} /> : idx + 1}
                </span>
                <span>{label}</span>
              </li>
            ))}
          </ol>

          <div className="onb-header-actions">
            <button
              type="button"
              className={`zine-btn sm ${voiceGuideOn ? "bg-mustard" : ""}`}
              onClick={toggleVoiceGuide}
            >
              {voiceGuideOn ? <IconMic size={14} /> : <IconMicOff size={14} />}
              <span>{voiceGuideOn ? "Voice On" : "Muted"}</span>
            </button>
            <button
              type="button"
              className="zine-btn sm"
              onClick={() => speakLine(currentPrompt.text, currentPrompt.mood)}
              title="Repeat voice instruction"
            >
              <IconRefresh size={13} />
              <span>Repeat</span>
            </button>
            <button
              type="button"
              className="zine-btn sm"
              onClick={() => void completeAndClose()}
            >
              Skip
            </button>
          </div>
        </header>

        {/* Wizard Main Body */}
        <div className="onb-body">
          {/* STEP 0: CAMERA CHECK & MEET VEEBO */}
          {step === 0 && (
            <div className="onb-split">
              <section className="onb-visual-card">
                <div className="zine-viewport onb-viewport">
                  {state.preview_jpeg ? (
                    <img
                      src={`data:image/jpeg;base64,${state.preview_jpeg}`}
                      alt="Live camera preview for onboarding"
                      className="zine-cam-img"
                    />
                  ) : (
                    <div className="zine-empty">
                      <IconCamera size={32} />
                      <p>{state.camera_error || "Waking up your webcam…"}</p>
                    </div>
                  )}
                  <span
                    className={`sticker-tag top-left ${
                      personPresent ? "bg-mint-soft" : "bg-mustard"
                    }`}
                  >
                    <span className={`dot ${personPresent ? "green" : "amber"}`} />
                    {personPresent ? "POSE LOCKED!" : "STEP INTO FRAME"}
                  </span>
                </div>
                <div className="onb-visual-foot">
                  <span className="card-sub">
                    Works straight-on or at a 45° desk angle — all vision runs locally on your Mac.
                  </span>
                  <button
                    type="button"
                    className="zine-btn sm"
                    onClick={() => void onReconnectCamera()}
                    disabled={busyAction === "reconnect"}
                  >
                    <IconRefresh size={13} />
                    <span>Reconnect Cam</span>
                  </button>
                </div>
              </section>

              <section className="onb-guide-card">
                <div className="onb-veebo-box">
                  <WeeboRobot
                    mood={veeboMood}
                    annoyanceLevel={0}
                    visorIcon="eyes"
                    speech={spokenBubble}
                    name={companionName}
                    size="md"
                  />
                </div>

                <div className="onb-mini-form">
                  <div className="pref-row">
                    <label htmlFor="onb-name">Buddy Name</label>
                    <div className="inline-field">
                      <input
                        id="onb-name"
                        type="text"
                        value={nameDraft}
                        onChange={(e) => setNameDraft(e.target.value)}
                        onBlur={() => void onUpdateSettings({ companion_name: nameDraft })}
                      />
                      <button
                        type="button"
                        className="zine-btn sm bg-mustard"
                        onClick={() => void onUpdateSettings({ companion_name: nameDraft })}
                      >
                        Save
                      </button>
                    </div>
                  </div>
                  <div className="pref-row">
                    <label htmlFor="onb-voice">Natural Voice</label>
                    <select
                      id="onb-voice"
                      value={state.settings.voice_name}
                      onChange={async (e) => {
                        const voice = e.target.value;
                        await onUpdateSettings({ voice_name: voice });
                        if (voiceGuideOn) {
                          void onSpeak(
                            `Hi! I'm ${nameDraft || "Veebo"}—ready to keep your spine un-pretzeled!`,
                            "happy",
                            true,
                            true
                          );
                        }
                      }}
                    >
                      {voiceOptions.map((v) => (
                        <option key={v.value} value={v.value}>
                          {v.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </section>
            </div>
          )}

          {/* STEP 1 & STEP 2: VOICE-GUIDED SITTING / STANDING CALIBRATION */}
          {(step === 1 || step === 2) && (
            <div className="onb-split">
              <section className="onb-visual-card">
                <div className="onb-dual-mirror">
                  <div className="zine-viewport">
                    {state.preview_jpeg ? (
                      <img
                        src={`data:image/jpeg;base64,${state.preview_jpeg}`}
                        alt="Live calibration camera"
                        className="zine-cam-img"
                      />
                    ) : (
                      <div className="zine-empty">
                        <IconCamera size={28} />
                        <p>Camera loading…</p>
                      </div>
                    )}
                    <span className="sticker-tag top-left bg-cream">
                      <span className={`dot ${personPresent ? "green" : "amber"}`} />
                      LIVE CAM
                    </span>
                    {countdown !== null && (
                      <div className="onb-countdown-overlay" aria-live="assertive">
                        <span>{countdown}</span>
                      </div>
                    )}
                  </div>

                  <div className="zine-viewport">
                    <Posture3DView
                      joints={state.pose_3d ?? []}
                      posture={state.posture}
                      renderMode="both"
                      preset="iso"
                      presetNonce={0}
                      autoOrbit={false}
                      motionPaused={motionPaused}
                    />
                    <span className="sticker-tag top-left bg-mustard">3D BUDDY</span>
                  </div>
                </div>
              </section>

              <section className="onb-guide-card">
                <div className="onb-veebo-box compact">
                  <WeeboRobot
                    mood={veeboMood}
                    annoyanceLevel={0}
                    visorIcon={step === 1 ? (sitLockedNow ? "trophy" : "spine") : standLockedNow ? "trophy" : "spine"}
                    speech={spokenBubble}
                    name={companionName}
                    size="md"
                  />
                </div>

                <ul className="onb-checklist">
                  {step === 1 ? (
                    <>
                      <li>Sit comfortably tall in your usual chair</li>
                      <li>Stack ears cleanly over your shoulders</li>
                      <li>Keep your chin level and jaw relaxed</li>
                    </>
                  ) : (
                    <>
                      <li>Stand tall facing your monitor naturally</li>
                      <li>Relax your shoulders down and back</li>
                      <li>Or hit Skip below if you don&apos;t use a standing desk</li>
                    </>
                  )}
                </ul>

                <div className="onb-cal-actions">
                  <button
                    type="button"
                    className={`zine-btn full ${step === 1 ? "bg-mustard" : "bg-sky"}`}
                    disabled={busyAction !== null || countdown !== null}
                    onClick={() => void runCalibration(step === 1 ? "sitting" : "standing")}
                  >
                    <IconTarget size={16} />
                    <span>
                      {step === 1
                        ? hasSitting
                          ? "Re-Calibrate Sitting ✓"
                          : "Calibrate Sitting Now"
                        : hasStanding
                        ? "Re-Calibrate Standing ✓"
                        : "Calibrate Standing Now"}
                    </span>
                  </button>

                  <button
                    type="button"
                    className="zine-btn full bg-cream"
                    disabled={busyAction !== null || countdown !== null}
                    onClick={() =>
                      startHandsFreeCountdown(step === 1 ? "sitting" : "standing")
                    }
                  >
                    <IconSparkle size={15} />
                    <span>
                      {countdown !== null
                        ? `Hold Tall… ${countdown}`
                        : "3s Hands-Free Countdown"}
                    </span>
                  </button>
                </div>

                {feedbackMsg && (
                  <div className="onb-feedback-pill">
                    <IconCheck size={14} />
                    <span>{feedbackMsg}</span>
                  </div>
                )}
              </section>
            </div>
          )}

          {/* STEP 3: PICK YOUR NUDGE VIBE */}
          {step === 3 && (
            <div className="onb-vibe-layout">
              <div className="onb-veebo-inline">
                <WeeboRobot
                  mood={veeboMood}
                  annoyanceLevel={0}
                  visorIcon="star"
                  speech={spokenBubble}
                  name={companionName}
                  size="md"
                />
              </div>

              <div className="onb-vibe-grid">
                <button
                  type="button"
                  className={`onb-vibe-card ${selectedVibe === "balanced" ? "selected bg-mustard-soft" : ""}`}
                  onClick={() => void applyVibe("balanced")}
                >
                  <div className="vibe-top">
                    <strong>Balanced Buddy</strong>
                    <span className="sticker-pill sm state-good">Recommended</span>
                  </div>
                  <p>
                    Smart 45s cooldown, natural spoken nudges, and strict neck &amp; chin tracking.
                  </p>
                </button>

                <button
                  type="button"
                  className={`onb-vibe-card ${selectedVibe === "chill" ? "selected bg-sky-soft" : ""}`}
                  onClick={() => void applyVibe("chill")}
                >
                  <div className="vibe-top">
                    <strong>Chill &amp; Gentle</strong>
                    <span className="sticker-pill sm state-warn">Relaxed</span>
                  </div>
                  <p>
                    Extra slouch leeway (18s) and quieter 75s spacing for deep focus sessions.
                  </p>
                </button>

                <button
                  type="button"
                  className={`onb-vibe-card ${selectedVibe === "meeting" ? "selected bg-mint-soft" : ""}`}
                  onClick={() => void applyVibe("meeting")}
                >
                  <div className="vibe-top">
                    <strong>Meeting-First</strong>
                    <span className="sticker-pill sm state-away">Shh Mode</span>
                  </div>
                  <p>
                    Voice nudges muted by default — only a subtle soft chime &amp; desktop peek.
                  </p>
                </button>
              </div>
            </div>
          )}

          {/* STEP 4: UN-PRETZELLED & READY! */}
          {step === 4 && (
            <div className="onb-finish-layout">
              <div className="onb-finish-hero">
                <img
                  src="/pretzel-logo.jpg"
                  alt="Pretzel logo stamp"
                  className="onb-finish-logo"
                />
                <WeeboRobot
                  mood="happy"
                  annoyanceLevel={0}
                  visorIcon="trophy"
                  speech={spokenBubble}
                  name={companionName}
                  size="md"
                />
              </div>

              <h2>You&apos;re Un-Pretzelled &amp; Ready!</h2>
              <p className="card-sub">
                You can recalibrate or replay this wizard anytime from <strong>Settings &amp; Lab</strong>.
              </p>

              <div className="onb-summary-pills">
                <span className={`sticker-pill ${hasSitting ? "state-good" : "state-warn"}`}>
                  Sitting: {hasSitting ? "Locked ✓" : "Default"}
                </span>
                <span className={`sticker-pill ${hasStanding ? "state-good" : "state-away"}`}>
                  Standing: {hasStanding ? "Locked ✓" : "Skipped"}
                </span>
                <span className="sticker-pill state-warn">
                  Vibe:{" "}
                  {selectedVibe === "balanced"
                    ? "Balanced"
                    : selectedVibe === "chill"
                    ? "Chill"
                    : "Meeting-First"}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Wizard Footer Navigation */}
        <footer className="onb-footer">
          <button
            type="button"
            className="zine-btn"
            disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
          >
            ← Back
          </button>

          <div className="onb-footer-right">
            {step === 2 && !standLockedNow && (
              <button
                type="button"
                className="zine-btn bg-cream"
                onClick={() => setStep(3)}
              >
                Skip Standing →
              </button>
            )}

            {step < STEP_LABELS.length - 1 ? (
              <button
                type="button"
                className="zine-btn bg-coral"
                onClick={() => setStep((s) => Math.min(STEP_LABELS.length - 1, s + 1))}
              >
                <span>
                  {step === 1 && !hasSitting ? "Continue Anyway →" : "Next Step →"}
                </span>
              </button>
            ) : (
              <button
                type="button"
                className="zine-btn bg-coral"
                onClick={() => void completeAndClose()}
              >
                <IconSparkle size={15} />
                <span>Enter Pretzel Studio →</span>
              </button>
            )}
          </div>
        </footer>
      </div>
    </div>
  );
};
