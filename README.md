<div align="center">

<img src="web/public/pretzel-logo.jpg" alt="Pretzel — Tangled Stick-Figure Logo" width="180" style="border-radius: 28px;" />

# 🥨 Pretzel
### *Don't Turn Into One.*

**A playful, 100% local-first macOS posture monitor, interactive 3D spine mirror, and voice-guided desk stretch coach — starring your grumpy-cute Pretzel-Hair Sprite.**

[![Download for macOS](https://img.shields.io/badge/Download_for_macOS-Apple_Silicon_.dmg-FF6B4A?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/pri-te-sh/pretzel/releases/latest)
[![Visit Website](https://img.shields.io/badge/Website-pri--te--sh.github.io/pretzel-F6BE3B?style=for-the-badge&logo=githubpages&logoColor=16161A)](https://pri-te-sh.github.io/pretzel/)
[![100% Local Privacy](https://img.shields.io/badge/Privacy-100%25_Local_%C2%B7_Zero_Cloud-2CC98F?style=for-the-badge&logo=shieldsdotio&logoColor=16161A)](#privacy-first-by-design)
[![MIT License](https://img.shields.io/badge/License-MIT-47B5FF?style=for-the-badge&labelColor=16161A)](LICENSE)

<p>
  <a href="#-download--install-macos">Download</a> •
  <a href="#-meet-veebo-your-pretzel-hair-sprite">Meet Veebo</a> •
  <a href="#-features">Features</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-build-from-source">Build from Source</a>
</p>

</div>

---

## Why Pretzel?

Most posture apps feel like nagging corporate surveillance tools—or require monthly subscriptions, cloud uploads, or awkward wearable hardware.

**Pretzel** is a fun, open-source indie macOS app that sits quietly in your menu bar (`🥨 Pretzel`), runs MediaPipe computer vision **100% locally on your Mac**, and sends a charming little comic buddy peeking onto your desktop *only* when you start curling into a pretzel.

- **Zero Electron bloat** — Native Swift Cocoa + WebKit desktop studio & menu bar tray (`103 MB` self-contained `.dmg`, including Python + MediaPipe + ML models).
- **Zero cloud, zero accounts, zero telemetry** — Every webcam frame stays in RAM on your Mac and is discarded immediately.
- **Zero false-alarm rage** — Knows when you're eating, drinking, checking your phone, stretching, or on a call (**Meeting Mode**).

---

## 🦴 See the 3D Spine Mechanics in Action

Pretzel runs MediaPipe 3D World Landmarks locally at 5 FPS—comparing your ear-to-shoulder vector and torso lean against an ideal vertical plumb-line (with zero cloud uploads and zero recorded video).

<div align="center">

<img src="docs/assets/pretzel-3d-mechanics.gif" alt="Pretzel animated 3D posture skeleton and biomechanics telemetry loop" width="820" />

</div>

### Privacy-Safe Studio Captures (3D Buddy Mode)

| Forward-Neck ("Turtle Neck") Alert | Chair C-Slump Detection | Neutral Upright Studio |
| :---: | :---: | :---: |
| <img src="docs/assets/shot-forward-neck.png" alt="Pretzel Forward-Neck Alert in 3D Buddy Side View" width="290" /> | <img src="docs/assets/shot-chair-slump.png" alt="Pretzel Chair C-Slump in 3D Buddy Side View" width="290" /> | <img src="docs/assets/shot-aligned.png" alt="Pretzel Neutral Aligned 3D Studio" width="290" /> |

---

## 🔬 The Science & Research Behind Pretzel

- **Cervical Spine Load Physics ([Hansraj, 2014](https://pubmed.ncbi.nlm.nih.gov/25393825/))**: A neutral adult head exerts **10–12 lbs** on the cervical spine; at **15°** forward flexion that jumps to **27 lbs**, at **30°** to **40 lbs**, at **45°** to **49 lbs**, and at **60°** to **60 lbs**. Pretzel flags forward neck drift early before muscular fatigue sets in.
- **Angle-Agnostic 3D Geometry**: A continuous `frontality` estimator automatically switches between 2D Craniovertebral Angle (`CVA`, Kuo et al. 2009) at 45° laptop angles and 3D `neck_depth_z` + apparent `head_scale_ratio` deltas when facing straight-on.
- **Dual-Axis Cervical Guard**: Independently tracks `neck_angle_deg` (forward head) AND `chin_tilt_deg` (chin-up hyperextension) so overcorrecting upward is caught cleanly.
- **Zero-Jitter Signal Processing**: Uses Exponential Moving Average (EMA) velocity gating, Schmitt-trigger hysteresis, leaky-bucket `slouch_debt`, and EfficientDet multimodal context fusion (`eating`, `drinking`, `phone`, `stretching`, `chair`) so alerts are accurate and never stuck in a loop.

> Try the **live interactive 3D Spine & Hansraj Cervical Load Simulator** right in your browser at [**pri-te-sh.github.io/pretzel/#science**](https://pri-te-sh.github.io/pretzel/#science)!

---

## ✨ Meet Veebo, Your Pretzel-Hair Sprite

Veebo floats transparently over any macOS app across all Spaces—cheering you on when you sit tall, politely side-eyeing your neck drift, and going full comic meltdown if you ignore your posture for too long.

<div align="center">

| Happy & Aligned | Curious Nudge | Grumpy Side-Eye | Full Pretzel Alert! | Stretch Coach |
| :---: | :---: | :---: | :---: | :---: |
| <img src="web/public/avatars/sprite-happy.png" width="115" alt="Happy Pretzel-Hair Sprite" /> | <img src="web/public/avatars/sprite-curious.png" width="115" alt="Curious Nudge Sprite" /> | <img src="web/public/avatars/sprite-annoyed.png" width="115" alt="Annoyed Grumpy Sprite" /> | <img src="web/public/avatars/sprite-dramatic.png" width="115" alt="Dramatic Shocked Sprite" /> | <img src="web/public/avatars/sprite-stretch.png" width="115" alt="Happy Stretching Sprite" /> |
| *"Spine stacked! Looking un-pretzeled."* | *"Psst — ears over shoulders!"* | *"Seriously? Again?"* | *"ABORT! FULL PRETZEL DETECTED!"* | *"Big reach — awesome reset!"* |

</div>

---

## 🚀 Download & Install (macOS)

1. Download **`Pretzel-0.2.0-macOS-arm64.dmg`** from [**GitHub Releases**](https://github.com/pri-te-sh/pretzel/releases/latest).
2. Open the `.dmg` and drag **Pretzel.app** into your **Applications** folder.
3. Launch **Pretzel** via Spotlight (`⌘Space` → `Pretzel`) or **Applications**.
4. Approve Camera access when prompted, and let Veebo's **Voice-Guided Onboarding Wizard** calibrate your sitting & standing posture in 30 seconds!

> **Note for open-source (unsigned) macOS builds:** Because Pretzel is free and not notarized with a paid Apple Developer certificate yet, macOS Gatekeeper may warn on first launch. Right-click **Pretzel.app → Open**, or run once in Terminal:
> ```bash
> xattr -cr /Applications/Pretzel.app
> ```

---

## 🎯 Features

### 1. Voice-Guided First-Run Onboarding Wizard
- Celebratory risograph splash screen flaunting the Tangled Stick-Figure stamp.
- Natural neural-voice setup wizard (`edge-tts` with local MP3 caching + macOS offline fallback) walking you through camera alignment, a **3-second hands-free sitting calibration countdown**, optional standing-desk calibration, and nudge pace presets.

### 2. Angle-Agnostic 3D Posture Vision
- **Works straight-on OR at a 45° laptop angle** — automatically detects your camera perspective, fusing 2D ear-to-shoulder geometry with 3D Z-depth and head-scale deltas.
- Catches **Forward-Neck Drift ("Tech Neck")**, **Chin-Up Hyperextension**, **Chair C-Slump**, **Hunched Forward**, and **Side Lean**—with EMA motion gating and leaky-bucket hysteresis so normal movement never triggers false alerts.
- **Physical Chair Detection**: Runs periodic EfficientDet object detection to fuse chair seating with sit/stand tracking.

### 3. Context-Aware Smart Leeway
- Automatically recognizes **eating**, **drinking**, **phone glances**, **reading**, and **spontaneous stretches**—pausing or relaxing slouch debt so Pretzel feels helpful, never annoying.

### 4. Interactive Cel-Shaded 3D Spine Buddy
- Live 360° draggable comic-sketchbook 3D mannequin right beside your optical camera feed.
- Switch between **Split**, **3D Buddy**, or **2D Cam**, toggle **Body + Stick / Body / Stick**, and watch neck & torso zones shift dynamically from mint → mustard → coral.

### 5. Guided Vision Stretch Coach
- 5 live camera-tracked desk mobility moves (**Overhead Reach**, **Chest Opener**, **Chin Tucks**, **Shoulder Shrugs** rep counter, **Neck Side Tilts**) plus a one-click **3-Step Desk Reset** routine.

### 6. Native Menu Bar Tray & Meeting Mode
- Close the Posture Studio window (`⌘W`) anytime—Pretzel stays quietly in your menu bar (`🥨 Pretzel`) with quick actions for calibration, desk resets, Pause, and **Meeting Mode (`🔕 Shh`)** which mutes all spoken voice prompts and plays only a subtle chime during calls.

---

## 🔒 Privacy-First by Design

- **100% Local Processing**: MediaPipe Pose Landmarker and EfficientDet Lite0 run locally on your Mac's CPU/ANE.
- **Zero Video Storage**: Camera frames are never saved to disk or transmitted to any server.
- **Local SQLite History**: Your posture scores, calibration baselines, and settings live solely in `~/.unslouch/unslouch.db`.

---

## 🧩 Architecture

```mermaid
flowchart LR
    Cam["MacBook Webcam"] --> Daemon["Bundled Python Vision Daemon<br/>(MediaPipe Pose + EfficientDet + FastAPI)"]
    Daemon -->|"WebSocket 5 FPS<br/>(Posture, 3D Joints, Mood)"| Studio["Native Pretzel Studio Window<br/>(Swift NSWindow + WKWebView)"]
    Daemon -->|"WebSocket<br/>(Overlay Events)"| Overlay["Floating Desktop Overlay<br/>(Swift Transparent NSPanel)"]
    Daemon -->|"Cached Neural TTS<br/>(edge-tts / macOS say)"| Audio["Spoken Nudges & Chimes"]
    Tray["macOS Menu Bar Tray<br/>(🥨 Pretzel)"] <-->|"REST API<br/>(127.0.0.1)"| Daemon
    Daemon <--> DB[("Local SQLite<br/>~/.unslouch/unslouch.db")]
```

| Layer | Tech Stack | Role |
| :--- | :--- | :--- |
| **Desktop Shell** | Swift, Cocoa (`NSWindow`, `NSPanel`, `NSStatusBar`), WebKit, AVFoundation | Native app window, menu bar tray, transparent all-Spaces overlay, daemon supervision |
| **Posture & Vision Engine** | Python 3.11, MediaPipe Tasks, OpenCV, FastAPI, Uvicorn, SQLite | Local pose/object vision, angle-agnostic 3D posture classifier, Stretch Coach, neural TTS |
| **Studio UI** | React 18, TypeScript, Vite, HTML5 3D Canvas | Bright risograph indie-zine Posture Studio, interactive 3D Buddy, Onboarding Wizard |
| **Packaging** | PyInstaller, `swiftc`, `iconutil`, `hdiutil`, GitHub Actions | Zero-dependency `Pretzel.app` & `Pretzel-*-macOS-arm64.dmg` installer |

---

## 🛠️ Build from Source

Requires **macOS (Apple Silicon)**, Xcode Command Line Tools (`swiftc`), **Node.js 20+**, and **[`uv`](https://github.com/astral-sh/uv)** (Python 3.11):

```bash
# 1. Clone the repository
git clone https://github.com/pri-te-sh/pretzel.git
cd pretzel

# 2. Install web & daemon dependencies
(cd web && npm install)
(cd daemon && uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -e ".[dev,packaging]")

# 3. Run in development mode (daemon + native overlay)
./start.sh
```

### Build Your Own Standalone `Pretzel.app` & `.dmg`

```bash
bash scripts/package-macos.sh
```

This generates:
- `dist/Pretzel.app` — ad-hoc signed standalone macOS application
- `dist/Pretzel-0.2.0-macOS-arm64.dmg` — drag-to-Applications installer

### Run Tests

```bash
cd daemon && .venv/bin/pytest -v
```

---

## 🤝 Contributing

Ideas, new desk stretches, Windows/Linux tray ports, and funnier Veebo roast lines are all welcome! Open an issue or pull request anytime.

---

<div align="center">

**Built with love, bad desk posture, and too much coffee.**  
*Star ⭐ the repo if Pretzel saved your neck today!*

</div>
