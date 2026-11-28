#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ARCH="$(uname -m)"
VERSION="${PRETZEL_VERSION:-0.2.0}"
DIST_DIR="$ROOT_DIR/dist"
BUILD_TMP="$DIST_DIR/.build-tmp"
APP_BUNDLE="$DIST_DIR/Pretzel.app"
DMG_PATH="$DIST_DIR/Pretzel-${VERSION}-macOS-${ARCH}.dmg"

echo "==> Packaging Pretzel Desktop v${VERSION} (${ARCH})..."
rm -rf "$APP_BUNDLE" "$BUILD_TMP" "$DMG_PATH"
mkdir -p "$DIST_DIR" "$BUILD_TMP"

# 1. Build React + Vite Pretzel Studio bundle
echo "==> [1/6] Building Pretzel Studio web bundle..."
(cd "$ROOT_DIR/web" && npm run build)

# 2. Generate native macOS AppIcon.icns from Tangled Stick-Figure logo
echo "==> [2/6] Generating macOS AppIcon.icns..."
ICONSET_DIR="$BUILD_TMP/AppIcon.iconset"
mkdir -p "$ICONSET_DIR"
BASE_ICON_PNG="$BUILD_TMP/icon_1024.png"

"$ROOT_DIR/daemon/.venv/bin/python" - "$ROOT_DIR/web/public/pretzel-logo.jpg" "$BASE_ICON_PNG" <<'PY'
import sys
import cv2
import numpy as np

src, dst = sys.argv[1], sys.argv[2]
img = cv2.imread(src, cv2.IMREAD_COLOR)
assert img is not None, f"Could not read {src}"

# macOS icon canvas: 1024x1024 with subtle outer margin & rounded squircle mask
size = 1024
pad = 72
inner = size - pad * 2
resized = cv2.resize(img, (inner, inner), interpolation=cv2.INTER_AREA)

canvas = np.zeros((size, size, 4), dtype=np.uint8)
# Create rounded rectangle alpha mask (radius ~200px)
mask = np.zeros((inner, inner), dtype=np.uint8)
r = 196
cv2.rectangle(mask, (r, 0), (inner - r, inner), 255, -1)
cv2.rectangle(mask, (0, r), (inner, inner - r), 255, -1)
cv2.circle(mask, (r, r), r, 255, -1)
cv2.circle(mask, (inner - r, r), r, 255, -1)
cv2.circle(mask, (r, inner - r), r, 255, -1)
cv2.circle(mask, (inner - r, inner - r), r, 255, -1)

# Subtle crisp comic ink rim around the rounded squircle
bordered = resized.copy()
contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
cv2.drawContours(bordered, contours, -1, (26, 22, 22), thickness=18, lineType=cv2.LINE_AA)

bgra_inner = np.dstack([bordered, mask])
canvas[pad:pad + inner, pad:pad + inner] = bgra_inner
cv2.imwrite(dst, canvas)
PY

for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$BASE_ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
  dbl=$((sz * 2))
  sips -z "$dbl" "$dbl" "$BASE_ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET_DIR" -o "$BUILD_TMP/AppIcon.icns"

# 3. Freeze Python Vision & Voice Daemon via PyInstaller (--onedir)
echo "==> [3/6] Freezing standalone Python vision daemon (PyInstaller)..."
(
  cd "$ROOT_DIR/daemon"
  .venv/bin/pyinstaller \
    --noconfirm \
    --clean \
    --onedir \
    --name PretzelDaemon \
    --distpath "$BUILD_TMP/pyinstaller-dist" \
    --workpath "$BUILD_TMP/pyinstaller-work" \
    --specpath "$BUILD_TMP" \
    --collect-binaries mediapipe \
    --collect-data mediapipe \
    --collect-all edge_tts \
    --exclude-module matplotlib \
    --exclude-module tkinter \
    --exclude-module scipy \
    --exclude-module pytest \
    --exclude-module IPython \
    --hidden-import mediapipe.tasks.python.vision \
    --hidden-import uvicorn.logging \
    --hidden-import uvicorn.loops.auto \
    --hidden-import uvicorn.loops.asyncio \
    --hidden-import uvicorn.protocols.http.auto \
    --hidden-import uvicorn.protocols.http.h11_impl \
    --hidden-import uvicorn.protocols.websockets.auto \
    --hidden-import uvicorn.protocols.websockets.websockets_impl \
    --hidden-import uvicorn.lifespan.on \
    --hidden-import websockets.legacy.server \
    --hidden-import unslouch_daemon.main \
    pretzel_daemon_entry.py
)

# 4. Compile native Swift Pretzel Desktop Shell
echo "==> [4/6] Compiling native Swift Pretzel.app executable..."
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources/web" "$APP_BUNDLE/Contents/Resources/models"
swiftc \
  -O \
  -framework Cocoa \
  -framework WebKit \
  -framework AVFoundation \
  "$ROOT_DIR/overlay-macos/main.swift" \
  -o "$APP_BUNDLE/Contents/MacOS/Pretzel"

# 5. Assemble Pretzel.app Bundle
echo "==> [5/6] Assembling Pretzel.app bundle..."
cp "$ROOT_DIR/overlay-macos/Info.plist" "$APP_BUNDLE/Contents/Info.plist"
cp "$BUILD_TMP/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
cp -R "$ROOT_DIR/web/dist" "$APP_BUNDLE/Contents/Resources/web/dist"
cp "$ROOT_DIR/daemon/models/pose_landmarker_lite.task" "$APP_BUNDLE/Contents/Resources/models/"
cp "$ROOT_DIR/daemon/models/efficientdet_lite0.tflite" "$APP_BUNDLE/Contents/Resources/models/"
cp -R "$BUILD_TMP/pyinstaller-dist/PretzelDaemon" "$APP_BUNDLE/Contents/Resources/daemon"

# Ad-hoc sign so Apple Silicon macOS executes the bundle cleanly
codesign --force --deep --sign - "$APP_BUNDLE"

# 6. Build Distributable .dmg Installer
echo "==> [6/6] Building distributable DMG installer..."
DMG_STAGING="$BUILD_TMP/dmg-staging"
mkdir -p "$DMG_STAGING"
cp -R "$APP_BUNDLE" "$DMG_STAGING/Pretzel.app"
ln -s /Applications "$DMG_STAGING/Applications"

hdiutil create \
  -volname "Install Pretzel" \
  -srcfolder "$DMG_STAGING" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

rm -rf "$BUILD_TMP"

echo ""
echo "✅ Packaged Pretzel Desktop successfully!"
echo "   App Bundle: $APP_BUNDLE"
echo "   DMG Image:  $DMG_PATH ($(du -sh "$DMG_PATH" | awk '{print $1}'))"
