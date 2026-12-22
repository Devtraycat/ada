# Changelog — Ada

## v0.5.0-procedural-fox (2026-12-22) — 60Hz Procedural IK + Organic Fox-Kitten Mind
Major architectural evolution on dedicated branch `v0.5.0-procedural-fox` (leaving `v0.4.0-rl` intact).

### What's New
- **60 Hz Procedural Soft-Body + Analytic Digitigrade IK (`src/ada/procedural/physics_fox.py`):**
  - Rain World-inspired spring-coupled chest/pelvis spine, world-locked 4-paw footsteps (<0.5mm planted drift, zero foot-sliding!), 4-link Verlet plush tail, passive spring ears, and smooth 0.034ms/frame physics.
  - Agile parkour suite: ballistic `POUNCE`, flowing `GAP_HOP`, vertical-wall `WALL_KICK` (scales 0.78m+ cards off UI dividers), front-paw `LEDGE_VAULT`, fox vertical `PLAY_POUNCE` hop, `WINDOW_SURF` friction carry, and `SCRUFF_DANGLE` pendulum.
- **Organic Biological Drive Engine (`src/ada/procedural/fox_mind.py`):**
  - Continuous internal drives (`groom_need`, `sleepiness`, `play_hunt`, `affection`, `composure`) with softmax utility selection (no robotic timers!).
  - Multi-stage self-cleaning (`groom_paw -> groom_ear -> groom_chest`) triggered naturally after landings, grabs, naps, or startles.
  - Organic sleep cycle (`DROWSY -> SLEEPY_YAWN -> LOAF_NAP -> 2-phase WAKE_STRETCH`), sneaky `STALK_CREEP`, curious `HEAD_TILT_WATCH`, `BAT_CURSOR`, `EDGE_PEEK`, and warm `PETTED_HAPPY` purr.
- **Strict Versioning & Visual Levelizer Visibility (`VERSION`, `scripts/run_ada.sh`, `AdaOverlay`):**
  - Version badge (`v0.5.0-procedural-fox`) displayed in terminal launcher, Menu Bar, and Debug HUD.
  - Explicit `Visual Levelizer: ACTIVE (ScreenCaptureKit)` vs `NO PERMISSION` alert in Debug HUD.
  - Auto-rebuild in `scripts/run_ada.sh` whenever Swift sources change (prevents stale binaries).
  - Clean initial spawn directly atop the macOS Dock in full view.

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
