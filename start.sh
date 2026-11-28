#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${UNSLOUCH_PORT:-8765}"
export UNSLOUCH_PORT="$PORT"

cleanup() {
  echo ""
  echo "Stopping UnSlouch..."
  [[ -n "${OVERLAY_PID:-}" ]] && kill "$OVERLAY_PID" 2>/dev/null || true
  [[ -n "${DAEMON_PID:-}" ]] && kill "$DAEMON_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if [[ ! -d "$ROOT_DIR/web/dist" ]]; then
  echo "Building web app..."
  (cd "$ROOT_DIR/web" && npm run build)
fi

if [[ ! -x "$ROOT_DIR/overlay-macos/build/UnSlouchOverlay" ]]; then
  echo "Building native macOS floating overlay..."
  bash "$ROOT_DIR/overlay-macos/build.sh"
fi

echo "Starting UnSlouch vision daemon on http://127.0.0.1:$PORT ..."
(cd "$ROOT_DIR/daemon" && .venv/bin/python -m unslouch_daemon.main) &
DAEMON_PID=$!

# Wait until daemon health endpoint responds
for _ in {1..30}; do
  if curl -fsS "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.3
done

echo "Launching Pretzel floating companion overlay (menu bar: 🥨 Pretzel)..."
"$ROOT_DIR/overlay-macos/build/UnSlouchOverlay" &
OVERLAY_PID=$!

echo ""
echo "Pretzel is live!"
echo "  Dashboard: http://127.0.0.1:$PORT"
echo "  Menu Bar:  🥨 Pretzel (click to summon companion, calibrate, or toggle Meeting Mode)"
echo "  Press Ctrl+C to stop both daemon and overlay."
echo ""

wait "$DAEMON_PID"
