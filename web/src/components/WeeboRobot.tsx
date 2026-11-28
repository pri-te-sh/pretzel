import React, { useEffect } from "react";
import type { Mood, VisorIcon } from "../types";

interface WeeboRobotProps {
  mood: Mood;
  visorIcon: VisorIcon;
  annoyanceLevel: number;
  speech?: string;
  name?: string;
  size?: "md" | "lg";
  motionPaused?: boolean;
  bubbleSide?: "left" | "right" | "bottom";
}

const SPRITE_BY_MOOD: Record<Mood, string> = {
  idle: "/avatars/sprite-happy.png",
  happy: "/avatars/sprite-happy.png",
  curious: "/avatars/sprite-curious.png",
  nudge: "/avatars/sprite-curious.png",
  teasing: "/avatars/sprite-annoyed.png",
  annoyed: "/avatars/sprite-annoyed.png",
  dramatic: "/avatars/sprite-dramatic.png",
  stretch: "/avatars/sprite-stretch.png",
};

const ALL_SPRITES = Array.from(new Set(Object.values(SPRITE_BY_MOOD)));

let preloaded = false;

export const WeeboRobot: React.FC<WeeboRobotProps> = ({
  mood,
  annoyanceLevel,
  speech,
  name = "Veebo",
  size = "lg",
  motionPaused = false,
  bubbleSide = "left",
}) => {
  useEffect(() => {
    if (preloaded || typeof window === "undefined") return;
    preloaded = true;
    for (const src of ALL_SPRITES) {
      const img = new window.Image();
      img.src = src;
    }
  }, []);

  const src = SPRITE_BY_MOOD[mood] ?? SPRITE_BY_MOOD.idle;
  const px = size === "lg" ? 176 : 142;

  return (
    <div
      className={`weebo-stage mood-${mood} ${motionPaused ? "motion-paused" : ""} bubble-${bubbleSide}`}
    >
      {speech && (
        <div className="weebo-bubble" role="status" aria-live="polite">
          <div className="weebo-bubble-header">
            <span className="weebo-name">{name}</span>
            {annoyanceLevel > 0 && (
              <span
                className="weebo-anger-pill"
                aria-label={`Annoyance level ${annoyanceLevel} of 5`}
              >
                {"!".repeat(Math.min(5, annoyanceLevel))}
              </span>
            )}
          </div>
          <p className="weebo-speech-text">{speech}</p>
        </div>
      )}

      <div className="weebo-body-wrap">
        <img
          key={src}
          src={src}
          width={px}
          height={px}
          alt={`${name} Pretzel-Hair Sprite feeling ${mood}`}
          className="weebo-svg weebo-sprite-img"
          draggable={false}
        />
      </div>
    </div>
  );
};
