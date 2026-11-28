#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT_DIR="$SCRIPT_DIR/build"
mkdir -p "$OUT_DIR"

echo "Compiling native macOS Pretzel Desktop & Overlay (Swift + Cocoa + WebKit + AVFoundation)..."
swiftc \
  -O \
  -framework Cocoa \
  -framework WebKit \
  -framework AVFoundation \
  "$SCRIPT_DIR/main.swift" \
  -o "$OUT_DIR/UnSlouchOverlay"

echo "Built: $OUT_DIR/UnSlouchOverlay"
