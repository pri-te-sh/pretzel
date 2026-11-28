export type Mood =
  | "idle"
  | "happy"
  | "curious"
  | "nudge"
  | "teasing"
  | "annoyed"
  | "dramatic"
  | "stretch";

export type VisorIcon =
  | "eyes"
  | "heart"
  | "star"
  | "scan"
  | "spine"
  | "sweat"
  | "lightning"
  | "stretch"
  | "trophy";

export type Maneuver =
  | "peek-right"
  | "peek-left"
  | "drop-top"
  | "swoop-bottom-right"
  | "peek-bottom"
  | "orbit-corner";

export interface PoseMetrics {
  present: boolean;
  ear_drop: number;
  head_forward: number;
  shoulder_tilt: number;
  head_y: number;
  shoulder_y?: number;
  neck_angle_deg: number;
  chin_tilt_deg?: number;
  torso_angle_deg?: number;
  torso_length?: number;
  hips_visible?: boolean;
  confidence: number;
}

export interface PostureInfo {
  posture_state: "good" | "slouching" | "away";
  activity_state: "sitting" | "standing" | "away";
  slouch_score: number;
  slouch_debt?: number;
  context?: "settled" | "moving" | "phone_or_glance" | "transitioning" | "eating" | "drinking" | "stretching" | "phone" | "reading" | "away";
  camera_view?: "front" | "angled";
  head_scale_delta_pct?: number;
  neck_delta_deg?: number;
  chin_tilt_delta_deg?: number;
  torso_delta_deg?: number;
  neck_status?: "aligned" | "drifting" | "forward_head" | "chin_up";
  chair_posture?: "upright" | "chair_slump" | "hunched_forward" | "side_lean" | "standing" | "away";
  chair_detected?: boolean;
  seated_in_chair?: boolean | null;
  backrest_drift?: boolean;
  primary_issue?: "none" | "forward_neck" | "neck_overextended" | "chair_slump" | "hunched_forward" | "side_lean";
  reasons: string[];
  metrics: PoseMetrics;
}

export interface ActivityInfo {
  activity: "working" | "phone" | "eating" | "drinking" | "stretching" | "reading" | "away";
  label: string;
  confidence: number;
  leeway_mode: "normal" | "relaxed" | "pause";
  detected_objects: string[];
  reason: string;
}

export interface CompanionState {
  name: string;
  mood: Mood;
  annoyance_level: number;
  visible: boolean;
  speech: string;
  visor_icon: VisorIcon;
  maneuver: Maneuver;
  sfx: string;
  popup_id: number;
  expires_at: number;
  surprise: boolean;
}

export interface DailyStats {
  day: string;
  good_seconds: number;
  slouch_seconds: number;
  sitting_seconds: number;
  standing_seconds: number;
  away_seconds: number;
  slouch_events: number;
  neck_alerts?: number;
  chair_alerts?: number;
  stretches_completed?: number;
  longest_good_streak_sec: number;
  posture_score: number;
}

export interface ExerciseSpec {
  id: string;
  name: string;
  emoji: string;
  target: string;
  kind: "hold" | "reps";
  target_value: number;
  instruction: string;
  form_hint: string;
}

export interface CoachState {
  active: boolean;
  current_exercise: ExerciseSpec | null;
  step_index: number;
  total_steps: number;
  progress: number;
  target_value: number;
  percent: number;
  in_position: boolean;
  feedback: string;
  completed_in_session: string[];
  simulate_good_form: boolean;
  freeform_detected: string | null;
  exercises: ExerciseSpec[];
}

export interface Settings {
  companion_name: string;
  camera_index: number;
  fps: number;
  slouch_sensitivity: number;
  strict_neck_guard?: boolean;
  slouch_grace_seconds: number;
  recovery_seconds: number;
  nudge_cooldown_seconds: number;
  sit_reminder_minutes: number;
  sound_enabled: boolean;
  voice_enabled: boolean;
  meeting_mode: boolean;
  voice_name: string;
  surprise_enabled: boolean;
  overlay_idle_hidden: boolean;
  paused: boolean;
  onboarding_completed?: boolean;
}

export interface CalibrationData {
  sitting: Record<string, number> | null;
  standing: Record<string, number> | null;
}

export interface CompanionEvent {
  id: number;
  ts: number;
  kind: string;
  mood: Mood;
  message: string;
  detail: {
    maneuver?: string;
    annoyance_level?: number;
    sfx?: string;
  };
}

export interface Pose3DJoint {
  id: number;
  x: number;
  y: number;
  z: number;
  v: number;
}

export interface DaemonStatePayload {
  type: "state";
  ts: number;
  camera_ready: boolean;
  camera_error: string | null;
  simulated_mode: string | null;
  paused: boolean;
  posture: PostureInfo;
  activity?: ActivityInfo;
  coach?: CoachState;
  companion: CompanionState;
  stats: DailyStats;
  good_streak_seconds: number;
  continuous_sit_seconds: number;
  calibration: CalibrationData;
  settings: Settings;
  preview_jpeg?: string;
  pose_3d?: Pose3DJoint[];
}
