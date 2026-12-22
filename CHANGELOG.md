# Changelog — Ada

## v0.6.1-tripo-rigged (2026-12-22) — 39-Bone Auto-Rigged Tripo3D Spirit Fox-Kitten (Metal SCNSkinner)
Integrated the user's 24-part segmented Tripo3D Spirit Fox-Kitten GLB with zero manual Blender work!

### What's New
- **Automatic Part-Aware 39-Bone Quadruped Rigger (`scripts/rig_tripo_model.py`):**
  - Aligns the 24-part Tripo3D GLB cleanly to canonical space (`+X` forward, `+Y` up, grounded at `Y=0`), classifies every anatomical part (`head`, `ear_l/r` + inner ears, `eye_l/r` + lashes + brows, 6 individual whiskers, `chest_ruff`, `torso`, 4 separate legs, and lush `tail`), and computes smooth zero-bleed 4-bone skin weights across **39 bones** (`pelvis`, `spine_1..4`, `chest`, `head`, `ear_l/r`, 4×4 digitigrade leg joints, and `tail_01..14`).
- **Native Metal Hardware `SCNSkinner` + 2D Cel Shader (`AdaScene3DView.swift`):**
  - Loads all 24 hand-painted Tripo3D textures + 39 live `SCNNode` bones directly onto the Metal GPU at 60 FPS, driven by the full `D01–F17` Catalog Engine with charming 3/4 front-view framing so both anime eyes and the lush 14-bone fox tail shine together!

## v0.6.0-3d-catalog-rig (2026-12-22) — Full Cat×Fox Catalog (D01–F17) + SceneKit 3D-to-2D Cel Renderer
Major milestone on dedicated branch `v0.6.0-3d-catalog-rig` (leaving `v0.4.0-rl` and `v0.5.0-procedural-fox` cleanly archived).

### What's New
- **Complete Procedural Cat×Fox Catalog Engine (`src/ada/catalog/`):**
  - Exact Section 0 **6-Layer Priority Stack** (`L1 Reflex > L2 Ragdoll/Hang > L3 Action > L4 Locomotion > L5 Posture > L6 Additive Micro-Life`) with full `BodyParams`.
  - **All 28 Postures (`D01–D28`)**, **All 23 Micro-Movements (`M01–M23`)**, **All 16 Transitions (`G01–G16`)**, **All 9 Exact Phase/Duty Gaits (`Y01–Y09`)**, **All 29 Speed/Terrain Modifiers (`H01–H29`)**, **All 23 Jump/Parkour Phases (`S01–S23`, incl. `S13` wall-kick, `S14` vertical wall-run, `S11` fox snow-pounce, `S18/S19` short-jump scramble, `S23` dignity groom)**, **All 15 Climb/Hang/Narrow Behaviors (`T01–T15`)**, and **All 17 Balance/Fall Reflexes (`F01–F17`, incl. real 3-stage twisting cat righting `F06->F07->F08` & `F10` parachute)**.
  - Full 3D anatomical rig: 6-joint soft spine with roll/torsion/arch/yaw, 2-bone neck, 4 digitigrade Z-legs with rising scapulae & retractable ice claws, 14-segment 3D Verlet plumed fox tail, and all **24 standard facial & soft-tissue blendshapes**.
- **Native Transparent SceneKit 3D-Rendered-as-2D Cel Engine (`AdaScene3DView.swift`):**
  - Orthographic 1:1 pixel-aligned transparent `SCNView` with custom Metal 2D cel/anime lighting + icy rim glow.
  - Built-in sculpted 3D Spirit Fox-Kitten + automatic `assets/ada_fox_kitten.usdz` loader (auto-scale, foot grounding, fuzzy bone & 24-blendshape binding!).
  - Live 1-click Menu Bar toggle between 3D Cel-Shaded and 2D Vector renderers (`⌘R`).
- **Studio 3D Model Specification (`docs/ADA_3D_MODEL_SPEC.md` + artifact):** Complete anatomical, rig, blendshape, shader, and `.usdz` export blueprint.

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
