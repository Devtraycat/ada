#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(cat "$ROOT_DIR/VERSION" 2>/dev/null || echo "dev")"
ENGINE="catalog"
CKPT="$ROOT_DIR/checkpoints/ada_v2_best.pt"
OVERLAY_ARGS=()

for arg in "$@"; do
  if [[ "$arg" == "--debug" || "$arg" == "--2d" ]]; then
    OVERLAY_ARGS+=("$arg")
  elif [[ "$arg" == "--rl" ]]; then
    ENGINE="rl"
  elif [[ "$arg" == "--procedural" ]]; then
    ENGINE="procedural"
  elif [[ "$arg" == "--catalog" ]]; then
    ENGINE="catalog"
  else
    CKPT="$arg"
  fi
done

OVERLAY_BIN="$ROOT_DIR/macos/AdaOverlay/.build/release/AdaOverlay"

# Auto-rebuild AdaOverlay whenever ANY Swift source or Package.swift is newer than the binary (zero stale binaries!)
NEEDS_BUILD=0
if [[ ! -x "$OVERLAY_BIN" ]]; then
  NEEDS_BUILD=1
elif [[ -n "$(find "$ROOT_DIR/macos/AdaOverlay/Sources" "$ROOT_DIR/macos/AdaOverlay/Package.swift" -newer "$OVERLAY_BIN" 2>/dev/null)" ]]; then
  NEEDS_BUILD=1
fi

if [[ "$NEEDS_BUILD" -eq 1 ]]; then
  echo "Building native macOS AdaOverlay ($VERSION)..."
  (cd "$ROOT_DIR/macos/AdaOverlay" && swift build -c release)
fi

# Clean up any leftover Ada server / overlay process holding port 47291
pkill -f "[a]da\.runtime\.server" 2>/dev/null || true
pkill -x "AdaOverlay" 2>/dev/null || true
sleep 0.25

echo "Starting Ada $VERSION (engine=$ENGINE)..."
(cd "$ROOT_DIR" && exec uv run python -m ada.runtime.server --engine "$ENGINE" --ckpt "$CKPT") &
SERVER_PID=$!

CLEANED=0
cleanup() {
  if [[ "$CLEANED" -eq 1 ]]; then return; fi
  CLEANED=1
  echo ""
  echo "Stopping Ada $VERSION runtime server..."
  pkill -P "$SERVER_PID" 2>/dev/null || true
  kill "$SERVER_PID" 2>/dev/null || true
  pkill -f "[a]da\.runtime\.server" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 0.7
echo "Launching native macOS AdaOverlay $VERSION ${OVERLAY_ARGS[*]:-} (Menu bar 'Ada' to toggle Debug/Space/Quit)..."
"$OVERLAY_BIN" "${OVERLAY_ARGS[@]}"
