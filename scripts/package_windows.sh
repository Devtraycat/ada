#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(cat "$ROOT_DIR/VERSION" 2>/dev/null || echo "v1.0.3-hardened")"
CRATE_DIR="$ROOT_DIR/windows/AdaOverlay"
DIST_DIR="$ROOT_DIR/dist/Ada-Windows"
DIST_ZIP="$ROOT_DIR/dist/Ada-Windows.zip"
CACHE_DIR="$ROOT_DIR/.cache"
PY_EMBED_VER="3.12.10"
PY_EMBED_ZIP="$CACHE_DIR/python-${PY_EMBED_VER}-embed-amd64.zip"
PY_EMBED_URL="https://www.python.org/ftp/python/${PY_EMBED_VER}/python-${PY_EMBED_VER}-embed-amd64.zip"

echo "==> [1/5] Cross-compiling native Windows Ada.exe ($VERSION, x86_64-pc-windows-msvc)..."
export PATH="/opt/homebrew/bin:$HOME/.cargo/bin:$PATH"
(cd "$CRATE_DIR" && cargo xwin build --release --target x86_64-pc-windows-msvc)

EXE_BIN="$CRATE_DIR/target/x86_64-pc-windows-msvc/release/Ada.exe"
if [[ ! -f "$EXE_BIN" ]]; then
  echo "ERROR: Windows release binary not found at $EXE_BIN" >&2
  exit 1
fi

echo "==> [2/5] Fetching official Windows Embeddable Python ${PY_EMBED_VER} runtime (zero-install on Windows)..."
mkdir -p "$CACHE_DIR"
if [[ ! -f "$PY_EMBED_ZIP" ]]; then
  curl -fL --retry 3 "$PY_EMBED_URL" -o "$PY_EMBED_ZIP.tmp"
  mv "$PY_EMBED_ZIP.tmp" "$PY_EMBED_ZIP"
fi

echo "==> [3/5] Compiling Python 3.12 engine to .pyc bytecode archive (runtime/ada_engine.zip)..."
rm -rf "$DIST_DIR" "$DIST_ZIP"
mkdir -p "$DIST_DIR/runtime" "$DIST_DIR/assets"

cp "$EXE_BIN" "$DIST_DIR/Ada.exe"
cp "$ROOT_DIR/VERSION" "$DIST_DIR/VERSION"
cp -R "$ROOT_DIR/assets/ada_tripo_rigged" "$DIST_DIR/assets/"

# Extract official signed Windows embeddable Python 3.12 runtime
unzip -qo "$PY_EMBED_ZIP" -d "$DIST_DIR/runtime"

# Compile all Ada catalog/runtime modules to Python 3.12 .pyc bytecode (no .py source needed!)
PY312="$ROOT_DIR/.venv/bin/python"
if [[ ! -x "$PY312" ]]; then
  PY312="$(command -v python3.12 || command -v python3)"
fi
"$PY312" - "$ROOT_DIR/src" "$DIST_DIR/runtime/ada_engine.zip" <<'PY'
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

src_root = Path(sys.argv[1])
out_zip = Path(sys.argv[2])

assert sys.version_info[:2] == (3, 12), f"Need Python 3.12 to match Windows embeddable runtime, got {sys.version}"

modules = [
    "ada/__init__.py",
    "ada/catalog/__init__.py",
    "ada/catalog/definitions.py",
    "ada/catalog/catalog_handlers.py",
    "ada/catalog/behavior_mind.py",
    "ada/catalog/fox_cat_director.py",
    "ada/catalog/skeleton_3d.py",
    "ada/runtime/__init__.py",
    "ada/runtime/server.py",
    "ada/sim/__init__.py",
    "ada/sim/world.py",
]

with tempfile.TemporaryDirectory() as tmpdir, zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    tmp = Path(tmpdir)
    for rel in modules:
        src_file = src_root / rel
        if not src_file.exists():
            raise FileNotFoundError(src_file)
        pyc_rel = rel[:-3] + ".pyc"
        pyc_out = tmp / pyc_rel
        pyc_out.parent.mkdir(parents=True, exist_ok=True)
        py_compile.compile(str(src_file), cfile=str(pyc_out), dfile=rel, doraise=True, optimize=0)
        zf.write(pyc_out, arcname=pyc_rel)

print(f"Compiled {len(modules)} modules -> {out_zip} ({out_zip.stat().st_size // 1024} KB bytecode)")
PY

# Configure Windows embeddable Python path file to load stdlib + compiled ada_engine.zip directly!
cat > "$DIST_DIR/runtime/python312._pth" <<'PTH'
python312.zip
ada_engine.zip
.
PTH

echo "==> [4/5] Generating Windows Spirit Fox-Kitten AppIcon.ico & convenience launchers..."
"$PY312" - "$DIST_DIR/AppIcon.ico" <<'PY' 2>/dev/null || true
import sys
from PIL import Image

out_path = sys.argv[1]
size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
px = img.load()
for y in range(size):
    for x in range(size):
        u = (x + 0.5) / size
        v = (y + 0.5) / size
        cx, cy = abs(u - 0.5), abs(v - 0.5)
        rad = 0.22
        qx, qy = max(0.0, cx - (0.46 - rad)), max(0.0, cy - (0.46 - rad))
        sd = (qx * qx + qy * qy) ** 0.5 - rad
        if sd > 0.015:
            continue
        a = max(0.0, min(1.0, 1.0 - sd / 0.015))
        r = 0.08 + 0.14 * v
        g = 0.16 + 0.36 * v
        b = 0.30 + 0.42 * v
        d_aura = ((u - 0.5) ** 2 + (v - 0.54) ** 2) ** 0.5
        aura = (1.0 - min(1.0, d_aura / 0.38)) ** 2 * 0.42
        r += 0.45 * aura; g += 0.88 * aura; b += 1.00 * aura
        ax = abs(u - 0.5)
        if 0.13 <= v <= 0.48 and (0.08 + (0.48 - v) * 0.28) <= ax <= (0.34 - (0.48 - v) * 0.18):
            r, g, b = 0.97, 0.99, 1.00
        if 0.19 <= v <= 0.45 and (0.12 + (0.45 - v) * 0.25) <= ax <= (0.28 - (0.45 - v) * 0.20):
            r, g, b = 0.95, 0.74, 0.84
        if ((u - 0.5) / 0.30) ** 2 + ((v - 0.57) / 0.25) ** 2 <= 1.0:
            r, g, b = 0.98, 0.995, 1.00
        if abs(u - 0.5) + abs(v - 0.43) < 0.055:
            r, g, b = 0.42, 0.92, 1.00
        for ex in (0.38, 0.62):
            if ((u - ex) / 0.068) ** 2 + ((v - 0.57) / 0.080) ** 2 <= 1.0:
                r, g, b = 0.08, 0.22, 0.44
                if ((u - ex) / 0.052) ** 2 + ((v - 0.58) / 0.056) ** 2 <= 1.0:
                    r, g, b = 0.18, 0.80, 0.98
                if ((u - (ex - 0.018)) / 0.022) ** 2 + ((v - 0.535) / 0.022) ** 2 <= 1.0:
                    r, g, b = 1.0, 1.0, 1.0
        if ((u - 0.5) / 0.032) ** 2 + ((v - 0.66) / 0.022) ** 2 <= 1.0:
            r, g, b = 0.92, 0.54, 0.68
        px[x, y] = (int(min(1, r) * 255), int(min(1, g) * 255), int(min(1, b) * 255), int(a * 255))

img.save(out_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
PY

cat > "$DIST_DIR/Run_Ada_Debug.bat" <<'BAT'
@echo off
start "" "%~dp0Ada.exe" --debug
BAT

cat > "$DIST_DIR/README_WINDOWS.txt" <<EOF
Ada $VERSION — Windows Standalone Edition (Zero Python Install Required!)
=========================================================================

Requirements:
- Windows 10 (2004+) or Windows 11 (64-bit)
- NO Python installation or external dependencies needed!
  (All runtime modules are pre-compiled to bytecode inside runtime\ada_engine.zip
   and bundled with an embedded Python ${PY_EMBED_VER} runtime.)

How to Run:
- Double-click Ada.exe (starts silently with no console window and places an icon in the System Tray).
- Double-click Run_Ada_Debug.bat to launch with the Parkour & Sensor Debug HUD enabled.

Interactions:
- Tap Ada quickly: affectionate chirp, slow-blink, belly roll, or playful hop.
- Click & hold / drag Ada: pick up by the scruff and toss onto another window!
- Move cursor slowly over Ada: petting with purrs & happy sparkles.
- Triple-click anywhere on desktop: "Pspsps!" call to summon Ada over.
- Right-click the Ada icon in the Windows System Tray for controls:
  * Call Ada to Cursor
  * Mute / Unmute Fox-Kitten Sounds
  * Toggle Debug Mode
  * Follow Across Virtual Desktops (Walk-In)
  * Toggle Visual UI Levelizer / UI Automation Shelves
  * Launch at Startup (Windows login auto-start)
  * Hide / Show / Quit Ada

Logs:
- Runtime server log is stored at %LOCALAPPDATA%\Ada\server.log
EOF

echo "==> [5/5] Creating standalone portable archive $DIST_ZIP..."
(cd "$ROOT_DIR/dist" && zip -rq "Ada-Windows.zip" "Ada-Windows")

echo "==> Done! Standalone Windows bundle ready (ZERO Python required on Windows):"
ls -lh "$DIST_DIR/Ada.exe" "$DIST_DIR/runtime/ada_engine.zip" "$DIST_ZIP"
du -sh "$DIST_DIR"
