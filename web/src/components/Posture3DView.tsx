import React, { useEffect, useRef } from "react";
import type { Pose3DJoint, PostureInfo } from "../types";

export type ViewPreset3D = "iso" | "side" | "front" | "top";
export type RenderMode3D = "both" | "body" | "stick";

interface Posture3DViewProps {
  joints: Pose3DJoint[];
  posture?: PostureInfo;
  renderMode: RenderMode3D;
  preset: ViewPreset3D;
  presetNonce: number;
  autoOrbit: boolean;
  onUserDrag?: () => void;
  motionPaused?: boolean;
}

const PRESET_ANGLES: Record<ViewPreset3D, { yaw: number; pitch: number }> = {
  iso: { yaw: 0.62, pitch: 0.16 },
  side: { yaw: 1.50, pitch: 0.06 },
  front: { yaw: 0.0, pitch: 0.08 },
  top: { yaw: 0.22, pitch: 1.02 },
};

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

const add3 = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x + b.x, y: a.y + b.y, z: a.z + b.z });
const sub3 = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const scale3 = (a: Vec3, s: number): Vec3 => ({ x: a.x * s, y: a.y * s, z: a.z * s });
const lerp3 = (a: Vec3, b: Vec3, t: number): Vec3 => ({
  x: a.x + (b.x - a.x) * t,
  y: a.y + (b.y - a.y) * t,
  z: a.z + (b.z - a.z) * t,
});
const cross3 = (a: Vec3, b: Vec3): Vec3 => ({
  x: a.y * b.z - a.z * b.y,
  y: a.z * b.x - a.x * b.z,
  z: a.x * b.y - a.y * b.x,
});
const norm3 = (a: Vec3): Vec3 => {
  const len = Math.hypot(a.x, a.y, a.z);
  return len > 1e-5 ? { x: a.x / len, y: a.y / len, z: a.z / len } : { x: 0, y: 1, z: 0 };
};
const dot3 = (a: Vec3, b: Vec3): number => a.x * b.x + a.y * b.y + a.z * b.z;

export const Posture3DView: React.FC<Posture3DViewProps> = ({
  joints,
  posture,
  renderMode,
  preset,
  presetNonce,
  autoOrbit,
  onUserDrag,
  motionPaused = false,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cameraRef = useRef({
    yaw: PRESET_ANGLES.iso.yaw,
    pitch: PRESET_ANGLES.iso.pitch,
    targetYaw: PRESET_ANGLES.iso.yaw,
    targetPitch: PRESET_ANGLES.iso.pitch,
    dragging: false,
    lastX: 0,
    lastY: 0,
  });

  const targetRef = useRef<Map<number, Pose3DJoint>>(new Map());
  const smoothRef = useRef<Map<number, Vec3>>(new Map());
  const postureRef = useRef<PostureInfo | undefined>(posture);
  const autoOrbitRef = useRef(autoOrbit);
  const renderModeRef = useRef<RenderMode3D>(renderMode);
  const pausedRef = useRef(motionPaused);

  useEffect(() => {
    const map = new Map<number, Pose3DJoint>();
    for (const j of joints) map.set(j.id, j);
    targetRef.current = map;
  }, [joints]);

  useEffect(() => {
    postureRef.current = posture;
  }, [posture]);

  useEffect(() => {
    autoOrbitRef.current = autoOrbit;
  }, [autoOrbit]);

  useEffect(() => {
    renderModeRef.current = renderMode;
  }, [renderMode]);

  useEffect(() => {
    pausedRef.current = motionPaused;
  }, [motionPaused]);

  useEffect(() => {
    const p = PRESET_ANGLES[preset];
    cameraRef.current.targetYaw = p.yaw;
    cameraRef.current.targetPitch = p.pitch;
  }, [preset, presetNonce]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const lightDir = norm3({ x: -0.45, y: 0.72, z: 0.65 });

    const rotatePoint = (p: Vec3, yaw: number, pitch: number): Vec3 => {
      const cy = p.y - 0.68;
      const cosY = Math.cos(yaw);
      const sinY = Math.sin(yaw);
      const rx = p.x * cosY - p.z * sinY;
      const rz1 = p.x * sinY + p.z * cosY;

      const cosP = Math.cos(pitch);
      const sinP = Math.sin(pitch);
      const ry = cy * cosP - rz1 * sinP;
      const rz = cy * sinP + rz1 * cosP;
      return { x: rx, y: ry, z: rz };
    };

    const project = (p: Vec3, w: number, h: number, yaw: number, pitch: number) => {
      const r = rotatePoint(p, yaw, pitch);
      const camDist = 2.95;
      const depth = Math.max(0.6, camDist - r.z);
      const focal = Math.min(w * 0.92, h * 0.88);
      return {
        sx: w * 0.5 + (r.x * focal) / depth,
        sy: h * 0.54 - (r.y * focal) / depth,
        depth,
        rz: r.z,
        focal,
      };
    };

    const drawLine3D = (
      a: Vec3,
      b: Vec3,
      w: number,
      h: number,
      yaw: number,
      pitch: number,
      color: string,
      width: number,
      dashed = false
    ) => {
      const pa = project(a, w, h, yaw, pitch);
      const pb = project(b, w, h, yaw, pitch);
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.lineCap = "round";
      if (dashed) ctx.setLineDash([6, 6]);
      ctx.beginPath();
      ctx.moveTo(pa.sx, pa.sy);
      ctx.lineTo(pb.sx, pb.sy);
      ctx.stroke();
      ctx.restore();
    };

    // Comic cel-shaded 3D capsule with crisp ink-black outline!
    const drawCapsule = (
      a: Vec3,
      b: Vec3,
      rA: number,
      rB: number,
      fillHex: string,
      alpha: number,
      w: number,
      h: number,
      yaw: number,
      pitch: number
    ) => {
      const pa = project(a, w, h, yaw, pitch);
      const pb = project(b, w, h, yaw, pitch);
      const radA = Math.max(2, (rA * pa.focal) / pa.depth);
      const radB = Math.max(2, (rB * pb.focal) / pb.depth);

      const dx = pb.sx - pa.sx;
      const dy = pb.sy - pa.sy;
      const len = Math.hypot(dx, dy);

      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.fillStyle = fillHex;
      ctx.strokeStyle = "#16161a";
      ctx.lineWidth = 2.2;

      if (len < 1.5) {
        ctx.beginPath();
        ctx.arc(pa.sx, pa.sy, Math.max(radA, radB), 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
        return;
      }

      const nx = -dy / len;
      const ny = dx / len;
      ctx.beginPath();
      ctx.moveTo(pa.sx + nx * radA, pa.sy + ny * radA);
      ctx.lineTo(pb.sx + nx * radB, pb.sy + ny * radB);
      ctx.arc(pb.sx, pb.sy, radB, Math.atan2(ny, nx), Math.atan2(-ny, -nx), false);
      ctx.lineTo(pa.sx - nx * radA, pa.sy - ny * radA);
      ctx.arc(pa.sx, pa.sy, radA, Math.atan2(-ny, -nx), Math.atan2(ny, nx), false);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    };

    const drawSphere3D = (
      c: Vec3,
      radius: number,
      fillHex: string,
      alpha: number,
      w: number,
      h: number,
      yaw: number,
      pitch: number,
      outlineHex = "#16161a"
    ) => {
      const pc = project(c, w, h, yaw, pitch);
      const r = Math.max(3, (radius * pc.focal) / pc.depth);
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.fillStyle = fillHex;
      ctx.strokeStyle = outlineHex;
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.arc(pc.sx, pc.sy, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      // Little comic highlight dot
      ctx.fillStyle = "rgba(255,255,255,0.65)";
      ctx.beginPath();
      ctx.arc(pc.sx - r * 0.3, pc.sy - r * 0.3, Math.max(1.5, r * 0.22), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    };

    const render = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const host = canvas.parentElement ?? canvas;
      const rect = host.getBoundingClientRect();
      const w = Math.max(200, Math.floor(rect.width));
      const h = Math.max(180, Math.floor(rect.height));
      if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
        canvas.width = Math.floor(w * dpr);
        canvas.height = Math.floor(h * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Bright Warm Risograph Sketchbook Paper Backdrop!
      ctx.fillStyle = "#FFF9EC";
      ctx.fillRect(0, 0, w, h);

      // Subtle playful comic dot-grid texture
      ctx.fillStyle = "rgba(22, 22, 26, 0.065)";
      const gap = 22;
      for (let gx = 12; gx < w; gx += gap) {
        for (let gy = 12; gy < h; gy += gap) {
          ctx.beginPath();
          ctx.arc(gx, gy, 1.1, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // Soft warm risograph ink splash halo behind the mannequin
      const halo = ctx.createRadialGradient(w * 0.5, h * 0.48, 20, w * 0.5, h * 0.48, Math.min(w, h) * 0.46);
      halo.addColorStop(0, "rgba(246, 190, 59, 0.24)");
      halo.addColorStop(0.65, "rgba(255, 107, 74, 0.08)");
      halo.addColorStop(1, "rgba(255, 249, 236, 0)");
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, w, h);

      const cam = cameraRef.current;
      if (autoOrbitRef.current && !pausedRef.current && !prefersReduced && !cam.dragging) {
        cam.yaw += 0.008;
        cam.targetYaw = cam.yaw;
      } else if (!cam.dragging) {
        cam.yaw += (cam.targetYaw - cam.yaw) * 0.14;
        cam.pitch += (cam.targetPitch - cam.pitch) * 0.14;
      }

      const { yaw, pitch } = cam;
      const mode = renderModeRef.current;

      // 1. Hand-drawn Sketchbook Radial Floor Platform
      const floorY = -0.20;
      const ringRadii = [0.42, 0.84, 1.24];
      for (let ri = 0; ri < ringRadii.length; ri++) {
        const rad = ringRadii[ri];
        const steps = 40;
        ctx.save();
        ctx.strokeStyle = ri === 0 ? "rgba(22, 22, 26, 0.26)" : "rgba(22, 22, 26, 0.12)";
        ctx.lineWidth = ri === 0 ? 1.6 : 1.1;
        if (ri === 2) ctx.setLineDash([5, 5]);
        ctx.beginPath();
        for (let s = 0; s <= steps; s++) {
          const ang = (s / steps) * Math.PI * 2;
          const pt = project({ x: Math.cos(ang) * rad, y: floorY, z: Math.sin(ang) * rad }, w, h, yaw, pitch);
          if (s === 0) ctx.moveTo(pt.sx, pt.sy);
          else ctx.lineTo(pt.sx, pt.sy);
        }
        ctx.stroke();
        ctx.restore();
      }

      // 2. Virtual Chair Outline when sitting
      const pInfo = postureRef.current;
      const isSitting = pInfo?.activity_state !== "standing";
      if (isSitting) {
        const seatY = -0.08;
        const cCol = pInfo?.chair_detected ? "#7c3aed" : "rgba(22, 22, 26, 0.25)";
        const sCorners: Vec3[] = [
          { x: -0.44, y: seatY, z: -0.36 },
          { x: 0.44, y: seatY, z: -0.36 },
          { x: 0.44, y: seatY, z: 0.40 },
          { x: -0.44, y: seatY, z: 0.40 },
        ];
        for (let i = 0; i < 4; i++) {
          drawLine3D(sCorners[i], sCorners[(i + 1) % 4], w, h, yaw, pitch, cCol, 1.6);
        }
        const bCorners: Vec3[] = [
          { x: -0.42, y: seatY, z: -0.36 },
          { x: 0.42, y: seatY, z: -0.36 },
          { x: 0.40, y: 0.98, z: -0.40 },
          { x: -0.40, y: 0.98, z: -0.40 },
        ];
        for (let i = 0; i < 4; i++) {
          drawLine3D(bCorners[i], bCorners[(i + 1) % 4], w, h, yaw, pitch, cCol, 1.6);
        }
      }

      // 3. Ideal Vertical Ergonomic Plumb-Line (dashed mint/teal ink)
      drawLine3D(
        { x: 0, y: floorY, z: 0 },
        { x: 0, y: 1.78, z: 0 },
        w,
        h,
        yaw,
        pitch,
        "rgba(18, 168, 118, 0.55)",
        2,
        true
      );

      // 4. Smooth live 3D joints
      const target = targetRef.current;
      const smooth = smoothRef.current;
      for (const [id, j] of target.entries()) {
        const cur = smooth.get(id);
        if (!cur) {
          smooth.set(id, { x: j.x, y: j.y, z: j.z });
        } else {
          const k = 0.28;
          cur.x += (j.x - cur.x) * k;
          cur.y += (j.y - cur.y) * k;
          cur.z += (j.z - cur.z) * k;
        }
      }

      if (target.size === 0) {
        ctx.fillStyle = "#52525b";
        ctx.font = "700 14px -apple-system, BlinkMacSystemFont, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("Step into view to see your 3D Pretzel Buddy!", w * 0.5, h * 0.5);
        rafId = window.requestAnimationFrame(render);
        return;
      }

      const getJ = (id: number): Vec3 | undefined => (target.has(id) ? smooth.get(id) : undefined);
      const lSh = getJ(11);
      const rSh = getJ(12);
      const lEl = getJ(13);
      const rEl = getJ(14);
      const lWr = getJ(15);
      const rWr = getJ(16);
      const lHip = getJ(23);
      const rHip = getJ(24);
      const lEar = getJ(7);
      const rEar = getJ(8);
      const nose = getJ(0);

      const neckStatus = pInfo?.neck_status ?? "aligned";
      const chairPosture = pInfo?.chair_posture ?? "upright";

      const neckHex =
        neckStatus === "forward_head" || neckStatus === "chin_up"
          ? "#FF6B4A"
          : neckStatus === "drifting"
          ? "#F6BE3B"
          : "#2CC98F";
      const torsoRgb: [number, number, number] =
        chairPosture === "chair_slump" ||
        chairPosture === "hunched_forward" ||
        chairPosture === "side_lean"
          ? [255, 118, 78]
          : [246, 196, 72]; // Warm Pretzel Mustard Yellow!
      const torsoHex =
        chairPosture === "chair_slump" ||
        chairPosture === "hunched_forward" ||
        chairPosture === "side_lean"
          ? "#FF6B4A"
          : "#F6BE3B";
      const limbHex = "#FFFDF8";
      const headHex = "#FFFDF8";

      const hipMid = lHip && rHip ? lerp3(lHip, rHip, 0.5) : undefined;
      const shMid = lSh && rSh ? lerp3(lSh, rSh, 0.5) : undefined;
      const headCenter = lEar && rEar ? lerp3(lEar, rEar, 0.5) : nose;

      // PART A: Cel-Shaded Indie Comic 3D Body
      if (mode !== "stick") {
        const bodyAlpha = mode === "both" ? 0.72 : 0.98;
        const drawOps: { depth: number; draw: () => void }[] = [];

        const pushCapsule = (a: Vec3, b: Vec3, rA: number, rB: number, hex: string, alpha = bodyAlpha) => {
          const d = project(lerp3(a, b, 0.5), w, h, yaw, pitch).depth;
          drawOps.push({
            depth: d,
            draw: () => drawCapsule(a, b, rA, rB, hex, alpha, w, h, yaw, pitch),
          });
        };

        const pushSphere = (c: Vec3, radius: number, hex: string, alpha = bodyAlpha, rim = "#16161a") => {
          const d = project(c, w, h, yaw, pitch).depth;
          drawOps.push({
            depth: d,
            draw: () => drawSphere3D(c, radius, hex, alpha, w, h, yaw, pitch, rim),
          });
        };

        if (lSh && rSh && lHip && rHip && shMid && hipMid) {
          const rightAxis = norm3(sub3(rSh, lSh));
          const upAxis = norm3(sub3(shMid, hipMid));
          let fwdAxis = norm3(cross3(upAxis, rightAxis));
          if (nose && dot3(fwdAxis, sub3(nose, shMid)) < 0) {
            fwdAxis = scale3(fwdAxis, -1);
          }

          const shHalfW = Math.max(0.24, Math.hypot(rSh.x - lSh.x, rSh.y - lSh.y, rSh.z - lSh.z) * 0.52);
          const hipHalfW = Math.max(0.18, Math.hypot(rHip.x - lHip.x, rHip.y - lHip.y, rHip.z - lHip.z) * 0.56);

          const ringSpecs = [
            { t: 0.0, rx: hipHalfW * 1.04, rz: 0.19 },
            { t: 0.25, rx: hipHalfW * 0.92, rz: 0.17 },
            { t: 0.50, rx: hipHalfW * 0.88, rz: 0.165 },
            { t: 0.75, rx: shHalfW * 0.96, rz: 0.21 },
            { t: 0.92, rx: shHalfW * 1.02, rz: 0.18 },
            { t: 1.0, rx: shHalfW * 0.56, rz: 0.13 },
          ];
          const segs = 12;
          const rings: Vec3[][] = ringSpecs.map(({ t, rx, rz }) => {
            const center = lerp3(hipMid, shMid, t);
            const c = add3(center, scale3(fwdAxis, Math.sin(t * Math.PI) * 0.025));
            const pts: Vec3[] = [];
            for (let s = 0; s < segs; s++) {
              const ang = (s / segs) * Math.PI * 2;
              pts.push(
                add3(
                  add3(c, scale3(rightAxis, Math.cos(ang) * rx)),
                  scale3(fwdAxis, Math.sin(ang) * rz)
                )
              );
            }
            return pts;
          });

          for (let r = 0; r < rings.length - 1; r++) {
            for (let s = 0; s < segs; s++) {
              const sn = (s + 1) % segs;
              const q0 = rings[r][s];
              const q1 = rings[r][sn];
              const q2 = rings[r + 1][sn];
              const q3 = rings[r + 1][s];
              const qMid = scale3(add3(add3(q0, q1), add3(q2, q3)), 0.25);
              const qNorm = norm3(cross3(sub3(q1, q0), sub3(q3, q0)));
              const rotNorm = rotatePoint({ x: qNorm.x, y: qNorm.y + 0.68, z: qNorm.z }, yaw, pitch);
              // Quantized 2-step cel shading for comic-book pop!
              const rawLight = dot3(norm3(rotNorm), lightDir);
              const cel = rawLight > 0.25 ? 1.05 : rawLight > -0.15 ? 0.90 : 0.76;
              const [tr, tg, tb] = torsoRgb;
              const col = `rgba(${Math.min(255, Math.round(tr * cel))}, ${Math.min(255, Math.round(tg * cel))}, ${Math.min(255, Math.round(tb * cel))}, ${bodyAlpha})`;
              const d = project(qMid, w, h, yaw, pitch).depth;
              drawOps.push({
                depth: d,
                draw: () => {
                  const pts = [q0, q1, q2, q3].map((p) => project(p, w, h, yaw, pitch));
                  ctx.save();
                  ctx.fillStyle = col;
                  ctx.beginPath();
                  ctx.moveTo(pts[0].sx, pts[0].sy);
                  ctx.lineTo(pts[1].sx, pts[1].sy);
                  ctx.lineTo(pts[2].sx, pts[2].sy);
                  ctx.lineTo(pts[3].sx, pts[3].sy);
                  ctx.closePath();
                  ctx.fill();
                  ctx.restore();
                },
              });
            }
          }

          if (isSitting) {
            const lKnee = add3(add3(lHip, scale3(fwdAxis, 0.54)), { x: 0, y: -0.05, z: 0 });
            const rKnee = add3(add3(rHip, scale3(fwdAxis, 0.54)), { x: 0, y: -0.05, z: 0 });
            pushCapsule(lHip, lKnee, 0.13, 0.10, "#47B5FF", bodyAlpha * 0.88);
            pushCapsule(rHip, rKnee, 0.13, 0.10, "#47B5FF", bodyAlpha * 0.88);
          }
        }

        if (shMid && headCenter) {
          pushCapsule(
            lerp3(shMid, headCenter, 0.12),
            lerp3(shMid, headCenter, 0.76),
            0.10,
            0.085,
            neckHex,
            Math.min(1, bodyAlpha + 0.12)
          );
        }

        if (lSh) pushSphere(lSh, 0.115, torsoHex);
        if (rSh) pushSphere(rSh, 0.115, torsoHex);
        if (lSh && lEl) pushCapsule(lSh, lEl, 0.095, 0.078, limbHex);
        if (rSh && rEl) pushCapsule(rSh, rEl, 0.095, 0.078, limbHex);
        if (lEl && lWr) pushCapsule(lEl, lWr, 0.075, 0.058, limbHex);
        if (rEl && rWr) pushCapsule(rEl, rWr, 0.075, 0.058, limbHex);
        if (lWr) pushSphere(lWr, 0.066, "#F6BE3B");
        if (rWr) pushSphere(rWr, 0.066, "#F6BE3B");

        if (headCenter) {
          pushSphere(add3(headCenter, { x: 0, y: 0.05, z: 0 }), 0.20, headHex, 0.98, "#16161a");
          if (nose) {
            pushSphere(nose, 0.044, neckHex, 0.98, "#16161a");
          }
        }

        drawOps.sort((a, b) => b.depth - a.depth);
        for (const op of drawOps) op.draw();
      }

      // PART B: Bold Marker Stick-Figure Overlay
      if (mode !== "body") {
        if (hipMid && shMid) {
          drawLine3D(hipMid, shMid, w, h, yaw, pitch, "#16161a", mode === "both" ? 5 : 6.2);
          drawLine3D(hipMid, shMid, w, h, yaw, pitch, torsoHex, mode === "both" ? 2.6 : 3.2);
        }
        if (shMid && headCenter) {
          drawLine3D(shMid, headCenter, w, h, yaw, pitch, "#16161a", mode === "both" ? 5.6 : 6.6);
          drawLine3D(shMid, headCenter, w, h, yaw, pitch, neckHex, mode === "both" ? 3.2 : 3.8);
        }

        const bones: [number, number, string, number][] = [
          [11, 12, "#16161a", 3.4],
          [23, 24, "#16161a", 3.0],
          [11, 23, "#16161a", 2.4],
          [12, 24, "#16161a", 2.4],
          [11, 13, "#16161a", 3.0],
          [13, 15, "#16161a", 2.8],
          [12, 14, "#16161a", 3.0],
          [14, 16, "#16161a", 2.8],
        ];
        for (const [aId, bId, col, lw] of bones) {
          const a = getJ(aId);
          const b = getJ(bId);
          if (a && b) drawLine3D(a, b, w, h, yaw, pitch, col, lw);
        }

        if (mode === "stick" && headCenter) {
          const hp = project(headCenter, w, h, yaw, pitch);
          const headR = Math.max(14, Math.min(30, 56 / hp.depth));
          ctx.save();
          ctx.fillStyle = "#FFFDF8";
          ctx.strokeStyle = "#16161a";
          ctx.lineWidth = 3;
          ctx.beginPath();
          ctx.arc(hp.sx, hp.sy, headR, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.restore();
        }

        const projectedJoints = Array.from(target.keys())
          .map((id) => {
            const p = smooth.get(id);
            if (!p) return null;
            return { id, ...project(p, w, h, yaw, pitch) };
          })
          .filter(
            (x): x is { id: number; sx: number; sy: number; depth: number; rz: number; focal: number } =>
              x !== null
          )
          .sort((a, b) => b.depth - a.depth);

        for (const j of projectedJoints) {
          if (j.id === 2 || j.id === 5) continue;
          const r = Math.max(3.2, Math.min(6.8, 13 / j.depth));
          const isNeck = j.id === 0 || j.id === 7 || j.id === 8;
          ctx.save();
          ctx.fillStyle = isNeck ? neckHex : j.id === 11 || j.id === 12 ? torsoHex : "#47B5FF";
          ctx.strokeStyle = "#16161a";
          ctx.lineWidth = 1.8;
          ctx.beginPath();
          ctx.arc(j.sx, j.sy, r, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.restore();
        }
      }

      // Gaze Direction Pointer (coral-ink comic arrow)
      if (headCenter && nose) {
        const gazeTip: Vec3 = {
          x: headCenter.x + (nose.x - headCenter.x) * 2.0,
          y: headCenter.y + (nose.y - headCenter.y) * 2.0,
          z: headCenter.z + (nose.z - headCenter.z) * 2.0,
        };
        drawLine3D(headCenter, gazeTip, w, h, yaw, pitch, "#FF6B4A", 2.8);
      }

      rafId = window.requestAnimationFrame(render);
    };

    rafId = window.requestAnimationFrame(render);
    return () => window.cancelAnimationFrame(rafId);
  }, []);

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    onUserDrag?.();
    cameraRef.current.dragging = true;
    cameraRef.current.lastX = e.clientX;
    cameraRef.current.lastY = e.clientY;
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!cameraRef.current.dragging) return;
    const dx = e.clientX - cameraRef.current.lastX;
    const dy = e.clientY - cameraRef.current.lastY;
    cameraRef.current.lastX = e.clientX;
    cameraRef.current.lastY = e.clientY;
    cameraRef.current.yaw += dx * 0.01;
    cameraRef.current.pitch = Math.max(-0.35, Math.min(1.25, cameraRef.current.pitch + dy * 0.008));
    cameraRef.current.targetYaw = cameraRef.current.yaw;
    cameraRef.current.targetPitch = cameraRef.current.pitch;
  };

  const handlePointerUp = () => {
    cameraRef.current.dragging = false;
  };

  return (
    <canvas
      ref={canvasRef}
      className="zine-3d-canvas"
      aria-label="Interactive 3D comic posture buddy. Drag to orbit 360 degrees."
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
    />
  );
};
