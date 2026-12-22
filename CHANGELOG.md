# Changelog — Ada

## v1.0.3-hardened (2026-12-22) — Full Codebase Audit & Hardening
- **Safe AX CFType Validation & Lock-Safe Scan Flags (`WindowTracker.swift`):** Guarded all `AXValue` / `AXUIElement` casts with `CFGetTypeID` checks (prevents crashes on third-party apps returning `CFNull`) and synchronized `axScanInFlight`, `visualScanInFlight`, and `visualBackoffUntil` under `lock`.
- **Bounded Queues & Clean Log Rotation (`skeleton_3d.py`, `fox_cat_director.py`, `package_app.sh`):** Capped `_sfx_queue` to 16 entries, pruned expired `_failed_target_cd` keys, and reset `server.log` per launch inside `/Applications/Ada.app`.

## v1.0.2-dijkstra-fix (2026-12-22) — Fixed Negative-Gap Dijkstra Infinite Loop & 7.7 GB RAM Freeze
- **Fixed Critical Infinite-Loop Freeze (`fox_cat_director.py`):**
  - Found via live sampling (`98.8% CPU, 7.7 GB RAM`): when two desktop ledges had a narrow horizontal overlap (`0 < overlap < 20 cm`), `_compute_edge` fell into the wrong branch (`u.x_max < v.x_min` false) and produced a **negative `gap`**, creating a **negative-weight cycle** in `_plan_route`'s Dijkstra `prev[]` chain (`while cur != si: steps.append(...)` ran forever!).
  - Fixed `_compute_edge` to compare `u.cx <= v.cx` and enforce strictly non-negative `gap >= 0.0` and strictly positive edge costs (`>= 0.10`), deduplicated `_build_nav_nodes` by `ledge_id`, and added an explicit cycle guard (`seen_chain` + max 8 hops) to `_plan_route`.
  - Repackaged and reinstalled `/Applications/Ada.app`.

## v1.0.1-freeze-fix (2026-12-22) — Zero-Freeze Runtime Hardening (App Nap, Metal Redraw, Socket Watchdog)
- **Disabled macOS App Nap (`main.swift`):** Added `ProcessInfo.beginActivity([.userInitiatedAllowingIdleSystemSleep, .latencyCritical])` so macOS never suspends the `.accessory` overlay's timers or TCP bridge in the background.
- **Fixed Metal SceneKit Redraw & Transaction Stall (`AdaScene3DView.swift`):** Enabled `isPlaying = true` + `rendersContinuously = true` (`60 fps`), wrapped all 45-bone updates inside `SCNTransaction.disableActions = true`, and quantized material tint/glow updates to avoid 1,440 redundant Metal commits/sec.
- **Fixed Blocking TCP Send & Added Auto-Recovery Watchdogs (`server.py`, `BridgeClient.swift`, `package_app.sh`):**
  - Added `0.12 s` socket timeouts on server client sockets and per-tick `try/except` protection so a stalled client or transient error can never freeze or crash the 60 Hz server.
  - Added main-thread frame coalescing + 2.8 s stale-pose watchdog auto-reconnect in `BridgeClient.swift`, audio device-change recovery (`AVAudioEngineConfigurationChange`) in `AdaSoundEngine.swift`, and unbuffered (`python3 -u`) auto-restarting server supervision in `/Applications/Ada.app`.

## v1.0.0-space-app (2026-12-22) — Cross-Space Walk-In Transition & Standalone macOS `/Applications/Ada.app`
- **Natural Cross-Space Walk-In Follow (`main.swift`, `BridgeClient.swift`, `server.py`, `fox_cat_director.py`, `skeleton_3d.py`):**
  - Observes `NSWorkspace.activeSpaceDidChangeNotification` with directional Space order tracking (`Desktop 1 → Desktop 2` enters from the **left edge** walking right; `Desktop 2 → Desktop 1` enters from the **right edge** walking left).
  - Instead of popping/teleporting, Ada physically walks in from outside the screen bezel with an upright greeting tail (`H12` + `alert_trill`) and parkours cleanly onto the new Space's active window or Dock!
  - Added Menu Bar toggle **"Follow Across Spaces (Walk-In)"** (enabled by default).
- **Standalone Self-Contained `/Applications/Ada.app` Bundle (`scripts/package_app.sh`, `world.py`):**
  - Made `mujoco`/`numpy` optional in `world.py` so the full 60 Hz 3D `catalog` runtime runs on macOS system `python3` with zero external dependencies.
  - Added `Bundle.main.resourceURL` asset lookup in `main.swift`, custom 1024px Spirit Fox-Kitten `AppIcon.icns`, clean single-instance lifecycle launcher (`Contents/MacOS/Ada`), ad-hoc code signing, and installation directly into `/Applications/Ada.app`.

## v0.9.3-living-spec (2026-12-22) — Full AN01–AN35 Living Animation Spec Implementation
- **Section 1 Continuous Living Layer (`skeleton_3d.py`):**
  - **1.1 Asymmetric Breath:** 40% inhale / 60% exhale wave with physiological rates (calm `24 bpm / 0.35`, sleep `18 bpm / 0.60`, petted `30 bpm / 0.40`, fear `50 bpm / 0.50`, post-sprint `70 → 24 bpm` over `8 s`) + counter-compensated chest/neck breathing pitch.
  - **1.2 Realistic Blink & Section 10 Conflict Rules:** Asymmetric blink (`0.07s` close / `0.04s` hold / `0.12s` open, 10% double-blink), `1.70 s` trust slow-blink, asymmetric pupil dilation (`0.25s` grow / `0.60s` shrink), strict eyelid formula (`min(1, blink + 0.5*happy + 0.5*squint)` with `blink > 0.10` zeroing `eye_wide`), and mouth priority mutex (`yawn > lick > blep > smile`).
  - **1.3 Look Chain 5° Head Deadzone:** Tiny `< 5°` target shifts tracked by eyes alone; larger shifts cascade `neck_2` (60%), `neck_1` (25%), `chest` (15%).
  - **1.5 + AN35 Tail Physics & 3D Body/Floor Collision:** Spec progressive wave `A * (i/13)^1.5 * sin(2πft - 0.35i)`, periodic `AN01` `25°` tail-tip flicks (`2–7 s`), and 3D floor + torso/head sphere clearance (`0.000 mm` donut-sleep tail clipping!).
- **Signature Spec Animations (`skeleton_3d.py`, `behavior_mind.py`, `fox_cat_director.py`):**
  - **AN06** Head-nod dozing (`25°` droop → `0.25 s` snap-awake) & deep-sleep dreaming (`6.5 Hz` running paw twitches, whiskers, nose, jaw nibble).
  - **AN19** Bunny-Kick (`N05`, `5.5 Hz` dual hind kicks), **AN20** Tail-Chase (`N17` accelerating 2.5-turn circle), **AN21** Ear-Fold Face-Wash (`0.45 s` arc + ipsilateral eye closure), **AN23** Hind-Leg Ear Scratch (`O09`, `6.5 Hz`), **AN24** Head-to-Tail `8 Hz` Traveling Roll-Wave Shake (`0.04 s` lag/joint), and **AN26** `25 Hz` Purr Chest Micro-Vibration.
  - **AN28 & AN29 Regional Petting & Over-Petting (`K01–K07`):** Zone-aware petting (`head_top` push-up, `chin` lift, `back` wave + upright tail, `tail_base` elevator-butt, `belly` → playful bunny-kick trap) + 3-stage over-petting warning & retreat.
  - **AN34 Spirit-Fox Swirl Pulse (`AdaScene3DView.swift`):** Breathing icy-cyan emissive pulse (`0.40` sleep → `0.80–1.00` awake → purr shimmer → `1.35` startle flash).

## v0.9.2-agile-paws (2026-12-22) — Zero-Clipping Raised-Arm Paw IK, Zero-Stuck Parkour & True Cat Agility
- **Zero-Clipping Dual-Mode Paw IK & Flat Grounded Paws (`skeleton_3d.py`, `catalog_handlers.py`, `AdaScene3DView.swift`):**
  - Replaced single-mode leg IK (which bent wrists UPWARD and elbows BACKWARD straight through the chest ruff whenever a paw was raised!) with **dual stance / raised-arm kinematics** (`raise_t` blend) + a **3D torso, chest-ruff & head sphere keep-out clearance solver** (`_enforce_limb_body_clearance`).
  - Re-choreographed `GROOM_PAW`, `GROOM_EAR`, `BAT_CURSOR`, `D04` (meerkat), `D03` (paw-raised), `D25` (face-cover), `S06`, `S12`, `S23`, `H22`, `H25`, `H26` so raised paws sit clearly IN FRONT & OUTSIDE the plush chest ruff while the head dips naturally toward the paw.
  - Fixed the **window-edge paw plunge bug** (`paw_surf` clamped within `2.5 cm` of `surface_z` when grounded) and added **flat-planted grounded paw orientation** + chain-propagated twist-free limb rotations in `AdaScene3DView.swift`.
- **Zero-Stuck Parkour & Clamber Fixes (`skeleton_3d.py`, `fox_cat_director.py`):**
  - Fixed `clamber` finishing with `standing_ledge = None`, stopped airborne `vx` drag-braking from cutting valid jumps short, added ballistic `S09` diagonal drop-hops across horizontal drop gaps, and added missed-jump detection with target cooldown + graceful `S23` composed paw-lick recovery (zero repeated jump loops!).
- **True Cat-Agility Motion Dynamics (`skeleton_3d.py`, `behavior_mind.py`, `fox_cat_director.py`):**
  - Upgraded jump coils (`0.10 s`), pre-jump wiggles (`0.24 s`), and **3-phase aerial choreography** (explosive nose-up launch → stretched liquid apex → arched shock-absorber descent with forward-reaching paws).
  - Added 4 genuine **Agile Cat Episodes** with real ballistic leaps: `agile_pounce_combo` (real `S11` Fox Snow-Pounce arc), `agile_sprint_skid_pivot` (`H03` sprint → `H04` skid brake → `H09` 180° U-turn → `Y08` return dash), `agile_crab_play_hop` (`H10`/`Y09` + `S08` spring-hop), and `agile_air_swat` (vertical `S06`/`S12` mid-air swat).

## v0.9.1-natural-interact (2026-12-22) — Natural Desktop Interactions & Parkour Target Engine Fixes
- **Fixed 3 Critical Target & Parkour Navigation Bugs (`fox_cat_director.py`):**
  - **Eliminated mid-air reverse steering:** Handled airborne steering BEFORE `takeoff_x` alignment so Ada no longer air-brakes backward toward `takeoff_x` or un-arms `wall_kick`/`wall_run` mid-leap.
  - **Eliminated premature walk aborts:** Replaced the hard `2.8 s` step timeout (which killed every calm walk longer than ~0.65 m) with progress-based stall detection (`1.65 s` without movement) + distance-scaled walk timeout.
  - **Fixed `drop_through` catch & stale `takeoff_x`:** Kept `drop_through=True` cleanly until Ada descends below the old shelf and clamped `takeoff_x` to the current standing ledge during `_sync_plan`.
- **Natural Desktop Interactions (Replaced Unfocused Keyboard Shortcuts) (`main.swift`, `AdaRendererView.swift`, `BridgeClient.swift`, `server.py`, `fox_cat_director.py`):**
  - Removed non-functional `.accessory` menu key equivalents (`⌘G`, `⌘M`, `⌘D`, `⌘R`, `⌘B`, `⌘H`) in favor of organic mouse interactions + clickable Menu Bar items.
  - **3% Click-Curiosity (`CLICK_CURIOSITY`):** Ada hears/notices global desktop clicks (`M05`/`M16`) and has a natural **~3% chance** to trot/parkour over and perch politely ~22 cm beside where you clicked.
  - **Triple-Tap "Pspsps!" Call (`PSPSPS_CALL`):** Rapidly clicking 3× near the same spot calls Ada over (~90% chance).
  - **Gentle Tap / Boop on Ada (`onTapAda`):** Distinguishes quick tap (`< 220 ms`, `< 8 pt`) from scruff pickup drag — tapping Ada triggers affectionate chirps + slow-blink, head-tilt + blep, playful belly-roll (`G07`), or a mini pounce hop with warm sparkles.
  - **Sustained Petting → Biscuit Kneading (`G10`)** and **Scroll-Wheel Tracking** when scrolling near Ada.

## v0.9.0-living-fox-sfx (2026-12-22) — Cat×Fox Liquid Biomechanics, Smart Target System & Native Fox-Kitten Sound Engine
- **Cat × Fox Liquid Anatomy & Elimination of "Woodenness" (`skeleton_3d.py`):**
  - Added **floating feline scapula protraction/retraction (`17 mm` stride glide + stance rise)** so shoulders roll fluidly underneath the ribcage.
  - Replaced rigid-plank spine interpolation with a **phase-delayed traveling spine wave** (pelvis → lumbar → thoracic → chest) + **contraposto hip/shoulder counter-roll** + **turn-induced C-curve spinal bend (`16.3 mm` peak) with head-first turn lead & banked lean** (zero turntable spinning!).
  - Distinguished **Cat slinky low-bob walk (`Y01/Y02`)** vs **Fox nimble elastic trot (`Y03`)** vs **Gallop flexion wave (`Y05–Y08`)**.
- **Native macOS Procedural Fox-Kitten Sound Engine (`AdaSoundEngine.swift`, 44.1 kHz `AVAudioEngine`):**
  - Synthesizes 11 organic vocalizations & foley effects with subtle pitch/timbre jitter: Minecraft-fox-inspired **`hurt_yelp`** (wall bumps, hard drops, startles), playful **`chirp_play`**, inquisitive **`alert_trill`**, surprised **`scruff_eep`**, sleepy **`yawn`**, warm 26 Hz **`purr`**, double **`sniff`**, dainty toe-bean **`paw_step`**, **`land_thump`**, **`wall_kick`**, and **`shake`** flutter.
  - Added Menu Bar 1-click **Mute / Unmute Sounds (`⌘M`)**.
- **Smart Mood-Driven Target & Navigation System (`fox_cat_director.py`, `main.swift`, `server.py`):**
  - Replaced random ledge picking with mood-aware target utility (`CURSOR_COMPANION`, `COZY_BOX`, `NOVEL_PERCH`, `VANTAGE_PEAK`, `USER_CALL`), fast `1.4 s` stall & moving-window reachability replanning, and matched arrival follow-ups (`D27` box-fill, affectionate `D07` slow-blink).
  - Added Menu Bar **"Call Ada to Cursor (`⌘G`)"** direct target summon.

## v0.8.0-organic-cat (2026-12-22) — 2nd-Order Organic Springs, Zero-Jitter Angular Tail & Chibi-True Walking
- **100% Jitter-Free 14-Bone Angular Spring-Damper Tail (`skeleton_3d.py` + `AdaScene3DView.swift`):**
  - Replaced unstable Verlet-vs-distance-constraint snapping (which caused `12.7 mm/frame` 60 Hz vibration) with forward-kinematics 2nd-order angular springs along exact rest segment lengths + twist-free parallel transport in SceneKit (`0.16 mm/frame` lazy silky sway, **45× smoother**!).
- **2nd-Order Organic Muscle Springs (`Spring1D`):**
  - Replaced robotic 1st-order servo lerps across spine, posture, yaw/pitch/roll, neck, head, and ears with damped mass-spring-damper dynamics for smooth ease-in, natural fleshy weight, and hierarchical phase lag.
- **Chibi-Calibrated Grounded Walking & Exact 3D Orientation (`definitions.py`, `skeleton_3d.py`, `AdaScene3DView.swift`):**
  - Calibrated all 28 postures and 9 gait speeds/strides strictly to Ada's real `10 cm` chibi legs (eliminating over-stretched limbs and reducing walking stance paw hover from `43.0 mm` → `1.17 mm` mean).
  - Fixed the right-handed `+Y` head/neck yaw sign inversion so neck offset and head rotation always turn cleanly in the exact same direction across all 360° orientations; upgraded `neck_1`/`neck_2` to smooth long-chord tangent rotations.
- **Context-True Calm Feline Ethology (`behavior_mind.py`, `fox_cat_director.py`):**
  - Strictly gated wall/overhang/edge/box episodes to real physical surroundings and removed fake mid-air falling/climbing animations on flat floors; slowed pacing to serene, living cat rhythms.

## v0.7.1-feline-mind-ink (2026-12-22) — Full-160-ID Intelligent Feline Mind + Per-Limb Anime Ink & Depth Shading
- **3-Tier Ethological Feline Decision Engine (`src/ada/catalog/behavior_mind.py` + `fox_cat_director.py`):**
  - **6 Coherent Feline Moods** (`CURIOUS_EXPLORE`, `HUNTER_PLAY`, `SOCIAL_AFFECTION`, `COZY_REST_SLEEP`, `GROOM_COMPOSURE`, `CAUTIOUS_REFLEX`) with smooth hysteresis so decisions feel continuous and emotionally coherent.
  - **Real-Time Desktop Affordance Scanner:** Detects cozy box-like cards (`D27`), narrow bars (`H29` tightrope, `F01–F03`), vertical UI walls (`D05`, `D28`, `T01–T09`), low overhangs (`T10–T15`, `H14`), stepped shelves (`H17–H18`, `H27–H28`), dock plushness (`H20`, `F16`) vs window glass slickness (`H19`, `S22`), first-visit novel surfaces (`H26`, `M09`), overhead cursor play (`D04`, `S06`, `S12`), and moving windows (`H21`).
  - **29 Multi-Step Narrative Episodes + Novelty/Recency Memory:** Verified **157/160 catalog IDs reached purely autonomously** in a single desktop session across all 6 moods (all 160/160 wired and reachable organically).
- **Per-Limb 3D Anime Ink + Internal Crease Lines + Dynamic Near/Far Limb Shading (`AdaScene3DView.swift` + `rig_tripo_model.py`):**
  - Added XYZ-welded smooth normals (`rig_tripo_model.py`) so per-limb depth-tested inverted-hull ink shells (`1.7 mm` cool indigo `#2E4563`, `cullMode = .front`) cleanly separate overlapping near/far legs, tail, head, ears, chest ruff, and torso in 3D — never just a flat outer 2D black border.
  - Added per-pixel Fresnel internal crease contours (`celLightingShader`), 3-tone anime cel shading + chin/underbelly AO, and live camera-relative near/far limb depth tinting so every limb pops apart clearly even on snow-white fur.

## v0.7.0-seamless-cat (2026-12-22) — Zero-Gap 45-Bone Seamless Rig + Complete 160-ID Cat×Fox Catalog
Major anatomical, rigging, locomotion, and behavioral overhaul solving mesh seam gaps, neck anatomy, natural gait, and full catalog coverage!

### What's New
- **Zero-Gap 45-Bone Seamless Tripo3D Rig (`scripts/rig_tripo_model.py`):**
  - Neutralized the Tripo3D sculpted `-34.7°` head twist smoothly across `chest_ruff` for exact bilateral symmetry (`eye_L/R` symmetric to `0.1 mm`).
  - Added **2 real anatomical neck bones (`neck_1`, `neck_2`)**, **2 hardware-skinned eye bones (`eye_l`, `eye_r`)**, and **2 animated whisker bones (`whisker_l`, `whisker_r`)** → **45 total bones**.
  - Added global cross-part seam welding + 2-hop collar Laplacian weight smoothing + bit-exact cluster locking across all 24 parts, mathematically verified at **`0.0044 mm` worst-case gap** under extreme random 45-bone deformations.
- **Complete 160-ID Cat×Fox Catalog Engine (`src/ada/catalog/`):**
  - Implemented genuine biomechanical handlers in `catalog_handlers.py` for **ALL 160 catalog IDs**: `D01–D28` postures, `M01–M23` micro-movements, `G01–G16` multi-stage posture transitions, `Y01–Y09` exact phase/duty gaits, `H01–H29` speed/direction/surface modifiers, `S01–S23` jump/landing phases, `T01–T15` climb/hang/narrow behaviors, and `F01–F17` balance/fall reflexes.
  - Upgraded `skeleton_3d.py` with true **feline digitigrade Z-shape hind-leg IK** (stifle forward, hock back) and elbow-back front-leg IK, symmetric world-locked footstep placement (`0.0000 mm` planted foot-slide drift), direct-register hind-in-front-print stepping, 2-bone S-curved neck with world-space head stabilization during walking, and canonical-local 3D export.
  - Upgraded `fox_cat_director.py` with automatic `G01–G08` posture transitions (zero abrupt snaps!), `G11` mid-nap curl tightening, `G14/G15/G16` stretches, `M05` sound-look & `M09` sniffing, `H29` tightrope balance, and `build_command_for_catalog_id` for testing/previewing any of the 160 IDs.
- **Seamless 45-Bone SceneKit Metal Renderer (`AdaScene3DView.swift`):**
  - Eliminated coordinate double-transforms and linear leg-interpolation bugs; drives all 45 bones directly from exact 3D IK & Verlet chains.
  - Added Center-of-Mass `rollPivotNode` so side-lying (`D16/D17`), supine (`D18`), roll-over (`G07`), and cat righting (`F06–F08`) rest flush on macOS shelves.
  - Replaced translucent ghost eye blinks with crisp hardware-skinned vertical eyelid squash + subtle eye gaze tracking (`eye_l`/`eye_r`).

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
