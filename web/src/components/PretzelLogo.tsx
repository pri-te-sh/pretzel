import React, { useId } from "react";

interface PretzelLogoProps {
  size?: number;
  className?: string;
}

/**
 * Abstract continuous-loop Pretzel monogram: a fluid geometric knot intersecting
 * a clean vertical posture axis with a luminous center node.
 */
export const PretzelLogo: React.FC<PretzelLogoProps> = ({ size = 26, className }) => {
  const uid = useId().replace(/:/g, "");
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={`pzg-${uid}`} x1="10" y1="10" x2="54" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="52%" stopColor="#34f5c5" />
          <stop offset="100%" stopColor="#818cf8" />
        </linearGradient>
        <linearGradient id={`pzbg-${uid}`} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#172033" />
          <stop offset="100%" stopColor="#090d16" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="60" height="60" rx="16" fill={`url(#pzbg-${uid})`} stroke="rgba(255,255,255,0.16)" strokeWidth="2" />
      <path
        d="M32 11 V53"
        stroke="rgba(255,255,255,0.22)"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      <path
        d="M17 44 C9 37, 10 21, 21 16 C28 13, 32 20, 32 30 C32 40, 38 49, 47 44 C55 39, 54 21, 43 16 C36 13, 32 20, 32 30 C32 40, 26 49, 17 44 Z"
        stroke={`url(#pzg-${uid})`}
        strokeWidth="4.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="32" cy="30" r="4.2" fill="#f8fafc" />
    </svg>
  );
};
