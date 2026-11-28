import React from "react";

interface ScoreRingProps {
  value: number; // 0..100
  size?: number;
  strokeWidth?: number;
  label?: string;
  sublabel?: string;
  color?: string;
}

export const ScoreRing: React.FC<ScoreRingProps> = ({
  value,
  size = 104,
  strokeWidth = 9,
  label,
  sublabel,
  color,
}) => {
  const clamped = Math.max(0, Math.min(100, Math.round(value)));
  const r = (size - strokeWidth) / 2;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ * (1 - clamped / 100);
  const stroke =
    color ?? (clamped >= 80 ? "#1FB87E" : clamped >= 60 ? "#E8A21A" : "#E84A2C");

  return (
    <div className="score-ring" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--ring-track)"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={dashOffset}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          className="score-ring-arc"
        />
      </svg>
      <div className="score-ring-center">
        <strong>{label ?? `${clamped}%`}</strong>
        {sublabel && <span>{sublabel}</span>}
      </div>
    </div>
  );
};

interface AlignmentGaugeProps {
  title: string;
  value: number;
  min: number;
  max: number;
  safeMin: number;
  safeMax: number;
  unit?: string;
  status: "good" | "warn" | "alert";
  hint: string;
}

export const AlignmentGauge: React.FC<AlignmentGaugeProps> = ({
  title,
  value,
  min,
  max,
  safeMin,
  safeMax,
  unit = "°",
  status,
  hint,
}) => {
  const pct = Math.max(3, Math.min(97, ((value - min) / (max - min)) * 100));
  const safeLeft = Math.max(0, ((safeMin - min) / (max - min)) * 100);
  const safeWidth = Math.min(100 - safeLeft, ((safeMax - safeMin) / (max - min)) * 100);

  return (
    <div className="align-gauge">
      <div className="align-gauge-head">
        <span className="align-title">{title}</span>
        <span className={`align-val status-${status}`}>
          {value >= 0 ? "+" : ""}
          {value.toFixed(1)}
          {unit}
        </span>
      </div>
      <div className="align-track" aria-hidden="true">
        <div
          className="align-safe-zone"
          style={{ left: `${safeLeft}%`, width: `${safeWidth}%` }}
        />
        <div className="align-center-tick" />
        <div
          className={`align-marker status-${status}`}
          style={{ left: `${pct}%` }}
        />
      </div>
      <p className="align-hint">{hint}</p>
    </div>
  );
};
