# Changelog — Ada

## v0.4.0-rl (2026-12-22) — MuJoCo + RL/AMP + Hybrid SCK Levelizer Baseline
Archived snapshot before exploring procedural IK / enhanced box-levelizer architecture.

### Included in this release
- **Physics & RL Policy (`src/ada/sim/`, `src/ada/motion/`, `src/ada/rl/`, `checkpoints/ada_v2_best.pt`):**
  - 240 Hz MuJoCo chibi Spirit Fox-Kitten quadruped (`ada.xml`), stateful one-way ledges (`LedgeWorld`), vertical parkour walls (`WallSurface`).
  - 8-skill PMTG + fixed-scale 78-D PPO+AMP checkpoint (`ada_v2_best.pt`, 2.4M steps).
  - Unwrapped `root_pitch` fix, `WALL_KICK` vertical wall parkour, `LEDGE_CLAMBER`, and `GAP_HOP`.
- **Behavior Manager (`src/ada/brain/pet_brain.py`):**
  - `PetBrain v4`: multi-hop Dijkstra parkour planner (ledges + walls), target commitment hysteresis, natural biological rhythm & micro-behaviors (`GROOM_PAW`, `BAT_CURSOR`, `STALK_WIGGLE`, `SLEEPY_YAWN`, `LOAF_NAP`, `WAKE_STRETCH`, `EDGE_PEEK`, `SHAKE_OFF`).
- **Native macOS Overlay (`macos/AdaOverlay/`):**
  - 60 FPS illustrated 2.5D Spirit Fox-Kitten renderer + MuJoCo/Parkour Debug HUD.
  - Hybrid `ScreenCaptureKit` (2D band-step filter) + `AXUIElement` + `CGWindowList` UI levelizer.
  - Space-anchored `NSWindow` (no cross-Space teleportation) + Menu Bar summon/pin controls.
