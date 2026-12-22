#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(cat "$ROOT_DIR/VERSION" 2>/dev/null || echo "v1.0.0-space-app")"
BUILD_APP="$ROOT_DIR/dist/Ada.app"
INSTALL_APP="/Applications/Ada.app"

echo "==> [1/5] Building native macOS AdaOverlay ($VERSION) in release mode..."
(cd "$ROOT_DIR/macos/AdaOverlay" && swift build -c release)
OVERLAY_BIN="$ROOT_DIR/macos/AdaOverlay/.build/release/AdaOverlay"
if [[ ! -x "$OVERLAY_BIN" ]]; then
  echo "ERROR: AdaOverlay release binary not found at $OVERLAY_BIN" >&2
  exit 1
fi

echo "==> [2/5] Generating high-res Spirit Fox-Kitten AppIcon.icns..."
ICON_WORK="$(mktemp -d)"
trap 'rm -rf "$ICON_WORK"' EXIT
ICONSET="$ICON_WORK/AppIcon.iconset"
mkdir -p "$ICONSET"

swift - "$ICON_WORK/icon_1024.png" <<'SWIFT'
import AppKit
import CoreGraphics
import Foundation

let outPath = CommandLine.arguments[1]
let size = 1024
let cs = CGColorSpaceCreateDeviceRGB()
guard let ctx = CGContext(
    data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: size * 4,
    space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
) else { exit(1) }

ctx.setAllowsAntialiasing(true)
ctx.setShouldAntialias(true)
let s = CGFloat(size)

// 1. Rounded macOS Big Sur / Sequoia squircle backdrop (deep glacial midnight blue)
let pad = s * 0.08
let cardRect = CGRect(x: pad, y: pad, width: s - pad * 2, height: s - pad * 2)
let cardPath = CGPath(roundedRect: cardRect, cornerWidth: s * 0.21, cornerHeight: s * 0.21, transform: nil)
ctx.saveGState()
ctx.addPath(cardPath)
ctx.clip()

let bgGrad = CGGradient(
    colorsSpace: cs,
    colors: [
        NSColor(calibratedRed: 0.07, green: 0.14, blue: 0.27, alpha: 1.0).cgColor,
        NSColor(calibratedRed: 0.12, green: 0.27, blue: 0.44, alpha: 1.0).cgColor,
        NSColor(calibratedRed: 0.22, green: 0.56, blue: 0.72, alpha: 1.0).cgColor,
    ] as CFArray,
    locations: [0.0, 0.58, 1.0]
)!
ctx.drawLinearGradient(bgGrad, start: CGPoint(x: s * 0.5, y: s * 0.92), end: CGPoint(x: s * 0.5, y: s * 0.08), options: [])

// Soft icy spirit aura glow behind Ada's face
let auraGrad = CGGradient(
    colorsSpace: cs,
    colors: [
        NSColor(calibratedRed: 0.58, green: 0.96, blue: 1.0, alpha: 0.52).cgColor,
        NSColor(calibratedRed: 0.40, green: 0.88, blue: 1.0, alpha: 0.0).cgColor,
    ] as CFArray,
    locations: [0.0, 1.0]
)!
ctx.drawRadialGradient(auraGrad, startCenter: CGPoint(x: s * 0.50, y: s * 0.47), startRadius: s * 0.04, endCenter: CGPoint(x: s * 0.50, y: s * 0.47), endRadius: s * 0.40, options: [])

let furWhite = NSColor(calibratedRed: 0.985, green: 0.995, blue: 1.0, alpha: 1.0).cgColor
let furIce = NSColor(calibratedRed: 0.82, green: 0.92, blue: 0.98, alpha: 1.0).cgColor
let inkCol = NSColor(calibratedRed: 0.17, green: 0.26, blue: 0.38, alpha: 0.95).cgColor
let earPink = NSColor(calibratedRed: 0.95, green: 0.75, blue: 0.84, alpha: 0.95).cgColor
let eyeCyan = NSColor(calibratedRed: 0.16, green: 0.76, blue: 0.94, alpha: 1.0).cgColor
let eyeDeep = NSColor(calibratedRed: 0.08, green: 0.22, blue: 0.42, alpha: 1.0).cgColor

// 2. Fluffy curved tail peek behind right shoulder
ctx.saveGState()
ctx.beginPath()
ctx.move(to: CGPoint(x: s * 0.62, y: s * 0.22))
ctx.addCurve(to: CGPoint(x: s * 0.84, y: s * 0.56), control1: CGPoint(x: s * 0.88, y: s * 0.24), control2: CGPoint(x: s * 0.90, y: s * 0.44))
ctx.addCurve(to: CGPoint(x: s * 0.62, y: s * 0.40), control1: CGPoint(x: s * 0.78, y: s * 0.64), control2: CGPoint(x: s * 0.66, y: s * 0.52))
ctx.closePath()
ctx.setFillColor(furIce)
ctx.setStrokeColor(inkCol)
ctx.setLineWidth(s * 0.014)
ctx.drawPath(using: .fillStroke)
ctx.restoreGState()

// 3. Big pointed fox ears (Left & Right)
func drawEar(flip: CGFloat) {
    let cx = s * 0.50
    let pBase1 = CGPoint(x: cx + flip * s * 0.09, y: s * 0.61)
    let pTip = CGPoint(x: cx + flip * s * 0.29, y: s * 0.85)
    let pBase2 = CGPoint(x: cx + flip * s * 0.27, y: s * 0.52)

    ctx.beginPath()
    ctx.move(to: pBase1)
    ctx.addQuadCurve(to: pTip, control: CGPoint(x: cx + flip * s * 0.17, y: s * 0.78))
    ctx.addQuadCurve(to: pBase2, control: CGPoint(x: cx + flip * s * 0.33, y: s * 0.67))
    ctx.closePath()
    ctx.setFillColor(furWhite)
    ctx.setStrokeColor(inkCol)
    ctx.setLineWidth(s * 0.016)
    ctx.drawPath(using: .fillStroke)

    // Inner rosy ear
    ctx.beginPath()
    ctx.move(to: CGPoint(x: cx + flip * s * 0.13, y: s * 0.60))
    ctx.addQuadCurve(to: CGPoint(x: cx + flip * s * 0.26, y: s * 0.79), control: CGPoint(x: cx + flip * s * 0.19, y: s * 0.73))
    ctx.addQuadCurve(to: CGPoint(x: cx + flip * s * 0.24, y: s * 0.56), control: CGPoint(x: cx + flip * s * 0.28, y: s * 0.66))
    ctx.closePath()
    ctx.setFillColor(earPink)
    ctx.fillPath()
}
drawEar(flip: -1.0)
drawEar(flip: 1.0)

// 4. Plush chest ruff
ctx.beginPath()
ctx.addEllipse(in: CGRect(x: s * 0.30, y: s * 0.16, width: s * 0.40, height: s * 0.26))
ctx.setFillColor(furIce)
ctx.setStrokeColor(inkCol)
ctx.setLineWidth(s * 0.014)
ctx.drawPath(using: .fillStroke)

// 5. Rounded plush fox-kitten head with cheek tufts
ctx.beginPath()
ctx.move(to: CGPoint(x: s * 0.50, y: s * 0.68))
ctx.addCurve(to: CGPoint(x: s * 0.77, y: s * 0.45), control1: CGPoint(x: s * 0.68, y: s * 0.68), control2: CGPoint(x: s * 0.78, y: s * 0.57))
ctx.addCurve(to: CGPoint(x: s * 0.50, y: s * 0.29), control1: CGPoint(x: s * 0.75, y: s * 0.34), control2: CGPoint(x: s * 0.62, y: s * 0.29))
ctx.addCurve(to: CGPoint(x: s * 0.23, y: s * 0.45), control1: CGPoint(x: s * 0.38, y: s * 0.29), control2: CGPoint(x: s * 0.25, y: s * 0.34))
ctx.addCurve(to: CGPoint(x: s * 0.50, y: s * 0.68), control1: CGPoint(x: s * 0.22, y: s * 0.57), control2: CGPoint(x: s * 0.32, y: s * 0.68))
ctx.closePath()
ctx.setFillColor(furWhite)
ctx.setStrokeColor(inkCol)
ctx.setLineWidth(s * 0.016)
ctx.drawPath(using: .fillStroke)

// Forehead luminous spirit diamond mark
ctx.beginPath()
ctx.move(to: CGPoint(x: s * 0.50, y: s * 0.62))
ctx.addLine(to: CGPoint(x: s * 0.53, y: s * 0.57))
ctx.addLine(to: CGPoint(x: s * 0.50, y: s * 0.52))
ctx.addLine(to: CGPoint(x: s * 0.47, y: s * 0.57))
ctx.closePath()
ctx.setFillColor(NSColor(calibratedRed: 0.48, green: 0.92, blue: 1.0, alpha: 0.92).cgColor)
ctx.fillPath()

// 6. Luminous expressive anime eyes
for flip: CGFloat in [-1.0, 1.0] {
    let ex = s * 0.50 + flip * s * 0.115
    let ey = s * 0.47
    let rx = s * 0.052
    let ry = s * 0.062
    ctx.setFillColor(eyeDeep)
    ctx.fillEllipse(in: CGRect(x: ex - rx, y: ey - ry, width: rx * 2, height: ry * 2))
    ctx.setFillColor(eyeCyan)
    ctx.fillEllipse(in: CGRect(x: ex - rx * 0.78, y: ey - ry * 0.82, width: rx * 1.56, height: ry * 1.22))
    ctx.setFillColor(NSColor.white.cgColor)
    ctx.fillEllipse(in: CGRect(x: ex - rx * 0.45, y: ey + ry * 0.16, width: rx * 0.58, height: ry * 0.52))
    ctx.fillEllipse(in: CGRect(x: ex + rx * 0.20, y: ey - ry * 0.36, width: rx * 0.26, height: ry * 0.24))
}

// 7. Cute dainty nose + smile (`:3`)
ctx.setFillColor(NSColor(calibratedRed: 0.92, green: 0.55, blue: 0.68, alpha: 1.0).cgColor)
ctx.fillEllipse(in: CGRect(x: s * 0.482, y: s * 0.392, width: s * 0.036, height: s * 0.024))
ctx.setStrokeColor(inkCol)
ctx.setLineWidth(s * 0.011)
ctx.setLineCap(.round)
ctx.beginPath()
ctx.move(to: CGPoint(x: s * 0.445, y: s * 0.372))
ctx.addQuadCurve(to: CGPoint(x: s * 0.50, y: s * 0.378), control: CGPoint(x: s * 0.472, y: s * 0.348))
ctx.addQuadCurve(to: CGPoint(x: s * 0.555, y: s * 0.372), control: CGPoint(x: s * 0.528, y: s * 0.348))
ctx.strokePath()

// Subtle 4-point spirit stars
func drawStar(x: CGFloat, y: CGFloat, r: CGFloat) {
    ctx.beginPath()
    ctx.move(to: CGPoint(x: x, y: y + r))
    ctx.addQuadCurve(to: CGPoint(x: x + r, y: y), control: CGPoint(x: x + r * 0.2, y: y + r * 0.2))
    ctx.addQuadCurve(to: CGPoint(x: x, y: y - r), control: CGPoint(x: x + r * 0.2, y: y - r * 0.2))
    ctx.addQuadCurve(to: CGPoint(x: x - r, y: y), control: CGPoint(x: x - r * 0.2, y: y - r * 0.2))
    ctx.addQuadCurve(to: CGPoint(x: x, y: y + r), control: CGPoint(x: x - r * 0.2, y: y + r * 0.2))
    ctx.setFillColor(NSColor(calibratedRed: 0.78, green: 0.98, blue: 1.0, alpha: 0.92).cgColor)
    ctx.fillPath()
}
drawStar(x: s * 0.21, y: s * 0.76, r: s * 0.036)
drawStar(x: s * 0.80, y: s * 0.24, r: s * 0.030)
drawStar(x: s * 0.83, y: s * 0.73, r: s * 0.022)

ctx.restoreGState()

// Crisp rim border
ctx.addPath(cardPath)
ctx.setStrokeColor(NSColor(calibratedRed: 0.65, green: 0.94, blue: 1.0, alpha: 0.45).cgColor)
ctx.setLineWidth(s * 0.012)
ctx.strokePath()

guard let cgImg = ctx.makeImage() else { exit(1) }
let rep = NSBitmapImageRep(cgImage: cgImg)
guard let png = rep.representation(using: .png, properties: [:]) else { exit(1) }
try png.write(to: URL(fileURLWithPath: outPath))
SWIFT

for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$ICON_WORK/icon_1024.png" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  sips -z "$sz2" "$sz2" "$ICON_WORK/icon_1024.png" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ICON_WORK/AppIcon.icns"

echo "==> [3/5] Assembling self-contained Ada.app bundle..."
rm -rf "$BUILD_APP"
mkdir -p "$BUILD_APP/Contents/MacOS" "$BUILD_APP/Contents/Resources/src/ada" "$BUILD_APP/Contents/Resources/assets"

cp "$OVERLAY_BIN" "$BUILD_APP/Contents/MacOS/AdaOverlay"
chmod +x "$BUILD_APP/Contents/MacOS/AdaOverlay"
cp "$ICON_WORK/AppIcon.icns" "$BUILD_APP/Contents/Resources/AppIcon.icns"
cp "$ROOT_DIR/VERSION" "$BUILD_APP/Contents/Resources/VERSION"

# Bundle pure-Python 60 Hz 3D catalog runtime (zero external packages needed!)
cp "$ROOT_DIR/src/ada/__init__.py" "$BUILD_APP/Contents/Resources/src/ada/"
cp -R "$ROOT_DIR/src/ada/catalog" "$BUILD_APP/Contents/Resources/src/ada/"
cp -R "$ROOT_DIR/src/ada/runtime" "$BUILD_APP/Contents/Resources/src/ada/"
mkdir -p "$BUILD_APP/Contents/Resources/src/ada/sim"
cp "$ROOT_DIR/src/ada/sim/__init__.py" "$BUILD_APP/Contents/Resources/src/ada/sim/"
cp "$ROOT_DIR/src/ada/sim/world.py" "$BUILD_APP/Contents/Resources/src/ada/sim/"
find "$BUILD_APP/Contents/Resources/src" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

# Bundle 45-bone seamless Tripo3D rig & textures
cp -R "$ROOT_DIR/assets/ada_tripo_rigged" "$BUILD_APP/Contents/Resources/assets/"

cat > "$BUILD_APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>Ada</string>
  <key>CFBundleExecutable</key>
  <string>Ada</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.batuhangurdu.ada</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Ada</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleVersion</key>
  <string>${VERSION}</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSScreenCaptureUsageDescription</key>
  <string>Ada uses Screen Recording locally to detect window ledges and UI cards she can walk and jump onto.</string>
</dict>
</plist>
PLIST

cat > "$BUILD_APP/Contents/MacOS/Ada" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail

APP_MACOS="$(cd "$(dirname "$0")" && pwd)"
APP_RES="$(cd "$APP_MACOS/../Resources" && pwd)"
LOG_DIR="$HOME/Library/Logs/Ada"
mkdir -p "$LOG_DIR"
SERVER_LOG="$LOG_DIR/server.log"

# Pick macOS python3 (pure stdlib catalog engine — zero venv required!)
PYTHON_BIN=""
for cand in /usr/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 2>/dev/null || true)"; do
  if [[ -n "$cand" && -x "$cand" ]]; then
    PYTHON_BIN="$cand"
    break
  fi
done
if [[ -z "$PYTHON_BIN" ]]; then
  osascript -e 'display alert "Ada" message "Python 3 bulunamadı." as critical' 2>/dev/null || true
  exit 1
fi

# Clean up any previous Ada instance cleanly
pkill -f "[a]da\.runtime\.server" 2>/dev/null || true
pkill -x "AdaOverlay" 2>/dev/null || true
sleep 0.2

# Self-healing 60 Hz Python server loop (fresh log per launch + auto-restart if ever interrupted!)
: > "$SERVER_LOG"
STOP_FLAG="$(mktemp -u /tmp/ada_stop.XXXXXX)"
(
  while [[ ! -f "$STOP_FLAG" ]]; do
    PYTHONPATH="$APP_RES/src" "$PYTHON_BIN" -u -m ada.runtime.server --engine catalog >>"$SERVER_LOG" 2>&1 || true
    [[ -f "$STOP_FLAG" ]] && break
    sleep 0.5
  done
) &
SUPERVISOR_PID=$!

CLEANED=0
cleanup() {
  if [[ "$CLEANED" -eq 1 ]]; then return; fi
  CLEANED=1
  touch "$STOP_FLAG" 2>/dev/null || true
  pkill -P "$SUPERVISOR_PID" 2>/dev/null || true
  kill "$SUPERVISOR_PID" 2>/dev/null || true
  pkill -f "[a]da\.runtime\.server" 2>/dev/null || true
  rm -f "$STOP_FLAG" 2>/dev/null || true
}
trap cleanup EXIT INT TERM HUP

# Wait up to 3s for TCP 127.0.0.1:47291 to listen
for _ in $(seq 1 30); do
  if nc -z 127.0.0.1 47291 2>/dev/null; then
    break
  fi
  sleep 0.1
done

cd "$APP_RES"
"$APP_MACOS/AdaOverlay" "$@"
LAUNCHER
chmod +x "$BUILD_APP/Contents/MacOS/Ada"

echo "==> [4/5] Code-signing Ada.app (ad-hoc)..."
codesign --force --deep --sign - "$BUILD_APP"

echo "==> [5/5] Installing to $INSTALL_APP..."
pkill -f "[a]da\.runtime\.server" 2>/dev/null || true
pkill -x "AdaOverlay" 2>/dev/null || true
rm -rf "$INSTALL_APP"
cp -R "$BUILD_APP" "$INSTALL_APP"
codesign --force --deep --sign - "$INSTALL_APP"

# Refresh LaunchServices registration so Spotlight & Applications show the fresh icon immediately
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$INSTALL_APP" 2>/dev/null || true

echo "==> Done! Installed: $INSTALL_APP ($VERSION)"
du -sh "$INSTALL_APP"
