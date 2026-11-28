import React, { useEffect } from "react";
import { useUnSlouch } from "../hooks/useUnSlouch";
import { WeeboRobot } from "./WeeboRobot";

/**
 * Transparent full-screen overlay route rendered inside the native macOS Swift NSPanel.
 * Stays completely invisible during good posture and swoops/peeks in from unexpected screen edges
 * whenever Veebo reacts to slouching, surprises, or posture milestones.
 */
export const FloatingOverlay: React.FC = () => {
  const { state } = useUnSlouch("overlay", false);

  useEffect(() => {
    document.documentElement.classList.add("overlay-mode");
    document.body.classList.add("overlay-mode");
    return () => {
      document.documentElement.classList.remove("overlay-mode");
      document.body.classList.remove("overlay-mode");
    };
  }, []);

  const companion = state?.companion;
  const isVisible = Boolean(companion?.visible && !state?.paused);
  const maneuver = companion?.maneuver ?? "peek-right";
  const bubbleSide =
    maneuver === "peek-left"
      ? "right"
      : maneuver === "drop-top"
      ? "bottom"
      : "left";

  return (
    <div className="overlay-canvas" aria-live="polite">
      <div
        key={`${companion?.popup_id ?? 0}-${maneuver}`}
        className={`overlay-actor maneuver-${maneuver} ${isVisible ? "is-visible" : "is-hidden"}`}
      >
        {companion && (
          <WeeboRobot
            mood={companion.mood}
            visorIcon={companion.visor_icon}
            annoyanceLevel={companion.annoyance_level}
            speech={companion.speech}
            name={companion.name}
            size="md"
            bubbleSide={bubbleSide}
          />
        )}
      </div>
    </div>
  );
};
