#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CKPT="$ROOT_DIR/checkpoints/ada_v2_best.pt"
OVERLAY_ARGS=()

for arg in "$@"; do
  if [[ "$arg" == "--debug" ]]; then
    OVERLAY_ARGS+=("--debug")
  else
    CKPT="$arg"
  fi
done

OVERLAY_BIN="$ROOT_DIR/macos/AdaOverlay/.build/release/AdaOverlay"

if [[ ! -x "$OVERLAY_BIN" ]]; then
  echo "Building native macOS AdaOverlay..."
  (cd "$ROOT_DIR/macos/AdaOverlay" && swift build -c release)
fi

# Clean up any leftover Ada server / overlay process holding port 47291
pkill -f "ada\.runtime\.server" 2>/dev/null || true
pkill -x "AdaOverlay" 2>/dev/null || true
sleep 0.25

echo "Starting Ada v3 physics + RL runtime server (ckpt=$CKPT)..."
(cd "$ROOT_DIR" && exec uv run python -m ada.runtime.server --ckpt "$CKPT") &
SERVER_PID=$!

CLEANED=0
cleanup() {
  if [[ "$CLEANED" -eq 1 ]]; then return; fi
  CLEANED=1
  echo ""
  echo "Stopping Ada runtime server..."
  pkill -P "$SERVER_PID" 2>/dev/null || true
  kill "$SERVER_PID" 2>/dev/null || true
  pkill -f "ada\.runtime\.server" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 1.2
echo "Launching native macOS AdaOverlay ${OVERLAY_ARGS[*]:-} (use menu bar 'Ada' to toggle Debug Mode or quit)..."
"$OVERLAY_BIN" "${OVERLAY_ARGS[@]}"
