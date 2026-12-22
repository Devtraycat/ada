<div align="center">

# 🦊 Ada — Living 3D Cel-Shaded Desktop Spirit Fox-Kitten

**A 60 FPS native macOS (Metal) & Windows (Direct3D 11) desktop companion that turns your live OS windows, UI cards, and sidebars into a parkour playground — powered by a 45-bone seamless rig, a 160-ID Cat×Fox biomechanical catalog, a 6-layer animation stack, and an autonomous feline ethology mind.**

[![Version](https://img.shields.io/badge/version-v1.0.3--hardened-00C2FF?style=for-the-badge)](VERSION)
[![macOS](https://img.shields.io/badge/macOS-Swift%20%2B%20Metal%20SceneKit-111111?style=for-the-badge&logo=apple)](macos/AdaOverlay)
[![Windows](https://img.shields.io/badge/Windows-Rust%20%2B%20Direct3D%2011-0078D6?style=for-the-badge&logo=windows)](windows/AdaOverlay)
[![Engine](https://img.shields.io/badge/Engine-60%20Hz%2045--Bone%20IK%20%2B%20160--ID%20Catalog-6C5CE7?style=for-the-badge)](src/ada/catalog)

**Languages:** **English** | [Türkçe (README.tr.md)](README.tr.md)

<br/>

![Ada Live Desktop Demo](docs/media/ada_demo.gif)

*Ada exploring live desktop windows, running the real-time Visual UI Levelizer, planning multi-hop Dijkstra parkour routes, and reacting organically to cursor interactions at 60 FPS.*

> 🔊 **Watch with procedural audio:** [`docs/media/ada_demo_github.mp4`](docs/media/ada_demo_github.mp4) (720p) · [`docs/media/ada_demo_linkedin.mp4`](docs/media/ada_demo_linkedin.mp4) (1080p 60 FPS)

</div>

---

## Table of Contents

1. [Overview & Highlights](#overview--highlights)
2. [System Architecture](#system-architecture)
3. [45-Bone Anatomy & Liquid Cat×Fox Biomechanics](#45-bone-anatomy--liquid-catfox-biomechanics)
4. [6-Layer Animation Stack, 160-ID Catalog & AN01–AN35 Living Spec](#6-layer-animation-stack-160-id-catalog--an01an35-living-spec)
5. [Real-Time Desktop Visual Levelizer & Dijkstra Parkour](#real-time-desktop-visual-levelizer--dijkstra-parkour)
6. [3-Tier Ethological Feline Mind & Natural Interactions](#3-tier-ethological-feline-mind--natural-interactions)
7. [Procedural 44.1 kHz Fox-Kitten Sound Engine](#procedural-441-khz-fox-kitten-sound-engine)
8. [Installation & Setup (macOS & Windows)](#installation--setup-macos--windows)
9. [Controls, Menu Bar & System Tray](#controls-menu-bar--system-tray)
10. [Repository Structure & Version Evolution](#repository-structure--version-evolution)

---

## Overview & Highlights

Most desktop pets are 2D sprite loops walking blindly across the bottom taskbar. **Ada** is built from the ground up as a physically grounded, 3D-rendered-as-2D cel-shaded living creature that **sees your actual UI geometry**, plans multi-hop parkour across windows, and moves with real feline and vulpine biomechanics:

- **Zero-Gap 45-Bone Seamless 3D Rig:** Auto-rigged from a 24-part segmented Tripo3D Spirit Fox-Kitten mesh with cross-part seam welding (`0.0044 mm` worst-case seam gap under extreme deformation) and GPU hardware skinning on both **Metal (`SCNSkinner`)** and **Direct3D 11 (`shaders.hlsl`)**.
- **3D-Rendered-as-2D Anime Cel Pipeline:** 3-tone anime lighting ramp, chin/underbelly ambient occlusion, per-pixel Fresnel internal crease lines, `1.7 mm` depth-tested inverted-hull indigo ink shells (`#2E4563`) per limb, dynamic camera-relative near/far limb depth tinting, and a breathing cyan spirit-fox emissive pulse (`AN34`).
- **Complete 160-ID Cat×Fox Catalog (`D01–F17`) + Living Spec (`AN01–AN35`):** 28 postures, 23 micro-movements, 16 multi-stage transitions, 9 phase/duty-calibrated gaits, 29 terrain/speed modifiers, 23 jump/parkour phases, 15 climbing/narrow behaviors, and 17 balance/falling/righting reflexes.
- **Hybrid Desktop Visual Levelizer (macOS & Windows Parity):** Combines live screen pixel analysis (`ScreenCaptureKit` on macOS / `GDI` on Windows), semantic UI trees (`AXUIElement` / `UI Automation`), and OS window tracking (`CGWindowList` / `Win32 + DWM`) with exact 1D Z-order interval occlusion to turn real UI cards, input boxes, docks, and vertical split panes into walkable ledges and wall-kick surfaces.
- **Zero-Dependency Runtime & Native Standalone Bundles:** The core 60 Hz catalog engine runs on pure Python standard library — packaged as a self-contained `/Applications/Ada.app` on macOS and a zero-Python-install portable `Ada-Windows.zip` on Windows.
- **Procedural 44.1 kHz Audio Engine:** 11 synthesized organic fox-kitten vocalizations & foley effects (with ±6% pitch jitter) using zero external `.wav`/`.mp3` files.

---

## System Architecture

```mermaid
flowchart LR
    subgraph OS["Native OS Overlay (60 FPS Transparent Click-Through)"]
        LVL["Hybrid Levelizer<br/>SCK / GDI Visual + AX / UIA + Window Velocity"]
        INP["Mouse & Space Tracker<br/>5-Zone Petting · Tap · Drag · Click · Spaces"]
        REN["GPU 45-Bone Cel Renderer<br/>macOS: Swift + Metal SCNSkinner<br/>Windows: Rust + D3D11 + DirectComposition"]
        SFX["Procedural 44.1 kHz Audio<br/>AVAudioEngine (macOS) / waveOut (Win)"]
    end

    subgraph PY["60 Hz Zero-Dependency Python Engine (localhost TCP JSON :47291)"]
        MIND["3-Tier Ethological Mind<br/>6 Moods · Affordance Scanner · 29 Episodes"]
        NAV["Dijkstra Parkour Planner<br/>Ledges + Walls · Walk/Pounce/Wall-Kick/Vault"]
        RIG["45-Bone 6-Layer Biomechanical Rig<br/>Spring1D · Dual-Mode IK · 14-Bone Tail · 24 Blendshapes"]
    end

    LVL -->|"30 Hz Ledges, Walls, Velocities"| MIND
    INP -->|"Cursor, Petting, Tap, Space Walk-In"| MIND
    MIND --> NAV
    NAV --> RIG
    RIG -->|"60 Hz 45-Bone Pose + Blendshapes + SFX Events"| REN
    RIG -->|"SFX Triggers"| SFX
```

---

## 45-Bone Anatomy & Liquid Cat×Fox Biomechanics

Ada's motion engine (`src/ada/catalog/skeleton_3d.py`) and automatic rigger (`scripts/rig_tripo_model.py`) are calibrated strictly to the physical chibi proportions of the model so limbs **never over-extend, clip, or slide**:

| Anatomical Metric | Value | Engineering Impact |
| :--- | :--- | :--- |
| **Total Height / Spine Length** | `0.365 m` / `0.133 m` | Canonical frame (`+X` nose, `+Y` up, grounded `Y = 0`) |
| **Pelvis / Chest Rest Height** | `0.110 m` / `0.155 m` | Exact rest clearance for all 28 postures (`D01–D28`) |
| **Front / Hind Leg Length** | `0.100–0.110 m` / `0.103–0.106 m` | Strides & gait frequencies strictly bounded to real reach |
| **Total Skinned Bones** | **45 Bones** (24 mesh parts) | 6 spine, 2 neck, head, 2 eyes, 2 ears, 2 whiskers, 16 leg joints, 14 tail |
| **Cross-Part Seam Tolerance** | **`0.0044 mm` worst-case** | Bit-exact cluster weld + 2-hop collar Laplacian weight diffusion |
| **Planted Foot-Slide Drift** | **`0.0000 mm`** | World-locked footstep placement with `1.17 mm` mean stance hover |
| **14-Bone Tail Smoothness** | **`0.16 mm/frame`** | 45× smoother than Verlet (`12.7 mm/frame`) via angular spring FK |

### Key Biomechanical Systems

1. **Automatic Zero-Gap 45-Bone Rigger (`scripts/rig_tripo_model.py`):**
   - Neutralizes the raw Tripo3D sculpted `-34.7°` rest-pose head twist smoothly across `chest_ruff` for bilateral symmetry (`eye_L/R` symmetric to `0.1 mm`).
   - Computes anatomical 4-bone skin weights across all 24 parts (`pelvis`, `spine_1..4`, `chest`, `neck_1`, `neck_2`, `head`, `eye_l/r`, `ear_l/r`, `whisker_l/r`, `fl/fr/bl/br × [upper, knee, hock, paw]`, `tail_01..14`).
   - Enforces hard seam welding + XYZ-welded smooth normals so inverted-hull anime ink outlines never tear at part boundaries.
2. **Second-Order Organic Muscle Springs (`Spring1D`):**
   - Replaces linear 1st-order servo lerps across posture height, spine arch/roll/torsion, yaw/pitch, neck, head, and ears with damped mass-spring-damper dynamics for authentic weight, ease-in, and hierarchical follow-through.
3. **Liquid Spine, Floating Scapula & Contraposto:**
   - **Floating Feline Scapula:** `17 mm` stride protraction/retraction glide + stance-phase vertical shoulder rise underneath the ribcage.
   - **Traveling Spine Wave:** Phase-delayed wave propagating `pelvis → lumbar → thoracic → chest` with contraposto hip/shoulder counter-roll.
   - **Zero-Turntable Turning:** Turn-induced C-curve spinal bend (`16.3 mm` peak) with head-first turn lead and banked body lean.
4. **Digitigrade Z-Leg IK + Dual-Mode Raised-Arm Paw IK + 3D Body Keep-Out:**
   - True feline digitigrade Z-shape hind legs (stifle forward, hock backward) and elbow-back front legs with direct-register hind-in-front-print stepping during stalking/walking.
   - **Dual-Mode Paw Kinematics (`raise_t` blend):** Switches smoothly between flat-planted ground-stance kinematics and outward raised-arm kinematics, guarded by a **3D torso, chest-ruff, and head sphere keep-out solver (`_enforce_limb_body_clearance`)** so raised paws during grooming (`AN21`), ear-scratching (`AN23`), swatting, or face-covering (`D25`) never clip through the plush chest ruff.
5. **14-Bone Angular Spring-Damper Fox Tail + 3D Collision (`AN35`):**
   - Forward-kinematics 2nd-order angular springs along exact rest segment lengths with progressive wave propagation:
     $$\theta_i(t) = A \cdot \left(\frac{i}{13}\right)^{1.5} \cdot \sin(2\pi f t - 0.35\,i)$$
   - Rendered with twist-free parallel transport on GPU and guarded by 3D floor + torso/head sphere clearance (`0.000 mm` donut-sleep tail clipping).
6. **2-Bone S-Curved Neck & 5° Look-Chain Deadzone:**
   - Stabilizes head orientation in world space while walking. Small target shifts (`< 5°`) are tracked purely by hardware-skinned eyes (`eye_l`/`eye_r`); larger shifts cascade smoothly across `neck_2` (60%), `neck_1` (25%), and `chest` (15%).

---

## 6-Layer Animation Stack, 160-ID Catalog & AN01–AN35 Living Spec

### Section 0: 6-Layer Priority Stack

Every 60 Hz frame evaluates a strict priority stack driven by 20 continuous `BodyParams` (`speed`, `accel`, `turn_rate`, `ground_slope`, `friction`, `stiffness`, `arousal`, `pleasure`, `fear`, `fatigue`, `hunger`, `wetness`, `health`, `age`, `weight`, `ambient_light`, `groom_need`, `play_hunt`, `affection`, `composure`):

```text
Layer 1 (Highest) │ REFLEXES         │ Fall righting (F06–F08), parachute (F10), edge wobble, startle pop
Layer 2           │ RAGDOLL / HANG   │ Scruff pickup pendulum, claw hang (T05–T08)
Layer 3           │ ACTIONS          │ Jumps (S01–S23), climbing (T01–T15), transitions (G01–G16), grooming, bunny-kick
Layer 4           │ LOCOMOTION       │ 9 gaits (Y01–Y09) + 29 speed/direction/surface modifiers (H01–H29)
Layer 5           │ BASE POSTURE     │ 28 anatomically calibrated postures (D01–D28)
Layer 6 (Additive)│ LIVING MICRO-LIFE│ Breathing, blink, gaze deadzone, ear swivel, tail sway, purr, spirit glow (AN01–AN35)
```

### Complete 160-ID Cat×Fox Catalog

Every single one of the **160 catalog IDs** is biomechanically implemented in `src/ada/catalog/definitions.py` and `src/ada/catalog/catalog_handlers.py`:

| Category | ID Range | Count | Highlights |
| :--- | :--- | :---: | :--- |
| **Postures** | `D01–D28` | 28 | Neutral/alert stand, single-paw freeze (`D03`), meerkat (`D04`), wall-lean (`D05`), classic/tail-wrap/side/human sit (`D06–D09`), ready crouch (`D11`), loaf/half-loaf (`D12–D13`), sphinx/crossed-paw (`D14–D15`), side/supine/twisted lie (`D16–D19`), donut/shrimp curl (`D20–D21`), sploot (`D22–D23`), paw-cover-face (`D25`), edge-dangle (`D26`), liquid box-fill (`D27`), wall-rest (`D28`) |
| **Micro-Movements** | `M01–M23` | 23 | Calm/fast breath, weight shift, sound-look chain (`M05`), fox head tilt (`M07`), parallax bob (`M08`), nose sniff (`M09`), normal & `1.70 s` slow trust blink (`M10–M11`), pleasure squint, pupil dilation, 3rd eyelid, independent ear swivel (`M16`), whisker sweep, tail-tip flick (`M18`), skin ripple (`M19`), lip lick, `:3` blep (`M21`), deep sigh, toe spread |
| **Posture Transitions** | `G01–G16` | 16 | Automatic biomechanical bridges preventing abrupt pose snaps: `stand↔sit`, `sit→lie`, `stand→loaf`, `sphinx→side`, trust plop (`G06`), belly roll-over (`G07`), rise, pre-sleep circling (`G09`), biscuit kneading (`G10`), mid-nap curl tighten (`G11`), play-bow / arch-back / hind-leg / side-quiver / supine-C stretches (`G12–G16`) |
| **Locomotion Gaits** | `Y01–Y09` | 9 | Exact phase/duty footfall patterns (see table below) |
| **Loco Modifiers** | `H01–H29` | 29 | Sprint burst (`H03`), claw-skid brake (`H04`), reverse/side-step, banked turn (`H08`), sharp 180° fold (`H09`), crab-hop (`H10`), zoomies (`H11`), greeting walk (`H12`), belly crawl (`H14`), stairs (`H17–H18`), glass drift (`H19`), plush dock (`H20`), swaying window surf (`H21`), wet-paw shake (`H22`), suspicious tap (`H26`), narrow tightrope (`H29`) |
| **Jump & Parkour** | `S01–S23` | 23 | Target measure (`S01`), hesitate (`S02`), pre-jump butt wiggle (`S03`), 3-phase ballistic flight (`S04–S08`), diagonal drop-hop (`S09`), startle vertical pop (`S10`), fox snow-pounce arc (`S11`), midair twist catch (`S12`), **wall-kick (`S13`)**, **vertical wall-run (`S14`)**, soft/hard/carry landing (`S15–S17`), short-jump scramble & pull-up vault (`S18–S19`), missed-jump dignity groom (`S23`) |
| **Climb & Narrow** | `T01–T15` | 15 | Vertical wall climb (`T01`), backward climb-down (`T02`), climb-end leap (`T03`), claw-hang pendulum & single-paw hang (`T05–T06`), claw slide-down (`T08`), whisker gap measure (`T10`), narrow squeeze (`T11`), low overhang duck-under (`T12`), tunnel U-turn (`T14`) |
| **Balance & Fall Reflexes** | `F01–F17` | 17 | Tail counterbalance (`F01`), edge wobble (`F02`), slip recovery (`F03–F04`), **3-stage twisting cat righting reflex (`F06` head horizon → `F07` front twist → `F08` hind twist)** distributed evenly across spine (max `~32°`/joint, zero candy-wrapper pinch), landing arch prep (`F09`), high parachute spread (`F10`), uneven landing (`F14`), soft rebound (`F16`) |

#### Exact Phase & Duty-Factor Gait Calibration (`Y01–Y09`)

| ID | Gait | Phase (`BL, FL, BR, FR`) | Duty | Speed (`m/s`) | Direct Register | Character |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| `Y01` | Normal Walk | `0.00, 0.25, 0.50, 0.75` | `0.65` | `0.12–0.28` | Yes | Slinky low-bob feline patrol |
| `Y02` | Sneak Stalk | `0.00, 0.25, 0.50, 0.75` | `0.80` | `0.06–0.16` | Yes | Low-belly stealth creep |
| `Y03` | Fox Trot | `0.00, 0.50, 0.50, 0.00` | `0.50` | `0.28–0.56` | No | Nimble elastic diagonal bounce |
| `Y04` | Pace | `0.00, 0.00, 0.50, 0.50` | `0.50` | `0.24–0.48` | No | Relaxed ipsilateral sway |
| `Y05` | Rotary Gallop | `0.00, 0.60, 0.10, 0.50` | `0.30` | `0.56–1.05` | No | High-speed spine flexion wave |
| `Y06` | Transverse Gallop | `0.00, 0.50, 0.10, 0.60` | `0.30` | `0.54–0.98` | No | Asymmetric sprint lead |
| `Y07` | Half Bound | `0.00, 0.50, 0.00, 0.60` | `0.25` | `0.52–0.94` | No | Synchronized hind propulsion |
| `Y08` | Full Bound | `0.00, 0.50, 0.00, 0.50` | `0.25` | `0.56–1.02` | No | Full-arc playful dash |
| `Y09` | Pronk / Hop | `0.00, 0.00, 0.00, 0.00` | `0.30` | `0.24–0.64` | No | 4-paw spring bounce / crab-hop |

### Continuous Living Layer & Signature Spec (`AN01–AN35`)

- **Asymmetric Physiological Breathing:** 40% inhale / 60% exhale wave (`18 bpm` sleep, `24 bpm` calm, `30 bpm` petted, `50 bpm` fear, `70 → 24 bpm` post-sprint recovery over `8 s`) with counter-compensated chest/neck breathing pitch.
- **Realistic Blink & Section 10 Conflict Mutex:** Asymmetric `0.07 s` close / `0.04 s` hold / `0.12 s` open (10% double-blink), `1.70 s` slow trust blink, asymmetric pupil dilation (`0.25 s` grow / `0.60 s` shrink), strict eyelid blend (`min(1, blink + 0.5·happy + 0.5·squint)` with `blink > 0.10` zeroing `eye_wide`), and mouth priority mutex (`yawn > lick > blep > smile`).
- **Signature Living Behaviors:**
  - `AN06` Head-nod dozing (`25°` droop → `0.25 s` snap-awake) & deep-sleep dreaming (`6.5 Hz` running paw twitches, whisker/nose/jaw micro-nibbles).
  - `AN19` Playful `5.5 Hz` dual hind-leg bunny-kick (`N05`) & `AN20` accelerating 2.5-turn tail-chase circle (`N17`).
  - `AN21` Ear-fold face-wash (`0.45 s` sweep arc + ipsilateral eye closure) & `AN23` `6.5 Hz` hind-leg ear scratch (`O09`).
  - `AN24` `8 Hz` head-to-tail traveling roll-wave fur shake (`0.04 s` inter-joint propagation lag).
  - `AN26` `25 Hz` purr chest micro-vibration (`0.5 mm` amplitude).
  - `AN28` / `AN29` 5-zone regional petting (`head_top` push-up, `chin` lift, `back` spine ridge + upright tail, `tail_base` elevator-butt, `belly` playful bunny-kick trap) + 3-stage over-petting warning & retreat.
  - `AN34` Breathing icy-cyan spirit-fox swirl emissive pulse (`0.40` sleep → `0.80–1.00` awake → purr shimmer → `1.35` startle flash).
- **24 Standard Facial & Soft-Tissue Blendshapes:** `eye_blink_l/r`, `eye_happy_l/r`, `eye_squint`, `eye_wide`, `eye_third_lid`, `pupil_dilate`, `mouth_smile`, `mouth_yawn`, `mouth_blep`, `mouth_lick`, `nose_twitch`, `whiskers_forward`, `whiskers_back`, `breath_expand`, `belly_sag`, `fur_puff_body`, `fur_puff_tail`, `skin_ripple`, `paws_spread_front`, `paws_spread_back`, `claws_out_front`, `claws_out_back`.

---

## Real-Time Desktop Visual Levelizer & Dijkstra Parkour

Ada does not rely on hardcoded screen coordinates. Both macOS (`macos/AdaOverlay/Sources/AdaOverlay/WindowTracker.swift`) and Windows (`windows/AdaOverlay/src/window_tracker.rs` + `visual_levelizer.rs`) run an identical **3-Source Hybrid Levelizer** that continuously converts your live workspace into a clean, Z-order-accurate parkour level:

1. **Visual Edge Levelizer (~2.5 Hz, ~2–4 ms CPU, excluding Ada itself):**
   - **macOS:** `ScreenCaptureKit` async capture | **Windows:** `GDI` screen capture.
   - Runs a persistent 2D filled-region luminance step detector across horizontal and vertical bands with **strict text-line rejection** (`0%` false-positive ledges on paragraphs of text).
   - Extracts real visible **UI cards** (`ui_card`: chat bubbles, media cards, browser toolbars, IDE panels) and **vertical parkour walls** (`ui_divider`: sidebar dividers, split panes, card boundaries).
2. **Semantic UI Tree Scanner (Async Background):**
   - **macOS:** `AXUIElement` | **Windows:** `UI Automation (UIA)`.
   - Extracts exact Dock / Taskbar geometry (`dock`) and semantic input/toolbar boxes (`ax_input`, `ax_bar`).
3. **OS Window Tracker + Tangential Velocity Physics:**
   - **macOS:** `CGWindowList` | **Windows:** Win32 `EnumWindows` + `DWM`.
   - Tracks window top surfaces (`win_top`), vertical edges (`win_edge`), and real-time drag velocities `(vx, vz)` so dragging any desktop window carries Ada naturally via tangential surface friction (`H21`).
4. **Exact 1D Interval Subtraction for 2D Z-Order Occlusion:**
   - Foreground windows mathematically subtract occluded horizontal and vertical intervals from windows behind them — Ada never stands on a hidden window behind your active app.
5. **Temporal Hysteresis & Anti-Clutter Deduplication:**
   - Exponential moving average smoothing (`0.45 old + 0.55 fresh`) + `ttl = 2` grace frames eliminate platform flicker during blinking text cursors or UI repaints.
   - Priority-ranked spatial deduplication (`dock > ax_input > win_top > ui_card > ax_bar > widget`) keeps the level clean (max 20 ledges, max 10 walls).

### Multi-Hop Dijkstra Parkour Planner (`src/ada/catalog/fox_cat_director.py`)

Ada builds a live navigation graph over all detected ledges and vertical walls and solves shortest-cost routes using a cycle-guarded Dijkstra planner (`gap >= 0`, strictly positive edge costs, max 8 hops) combining:
- `walk` across ledges & narrow bars (`H29`),
- `pounce` (`S11` Fox Snow-Pounce) & `gap_hop` (`S07`) across gaps,
- `wall_kick` (`S13`) & `wall_run` (`S14`) off vertical UI dividers and window edges to scale tall windows,
- `drop` (`S09` ballistic diagonal drop-hop) onto lower shelves,
- `clamber` / `pull_up_vault` (`S18/S19`) when barely catching a ledge edge,
- and graceful missed-jump cooldown + `S23` dignity paw-lick recovery (zero infinite jump loops).

---

## 3-Tier Ethological Feline Mind & Natural Interactions

Ada's decision engine (`src/ada/catalog/behavior_mind.py` + `fox_cat_director.py`) operates with **strict biological truthfulness** — wall leans, box-fills, tightrope walks, overhang ducks, and edge dangles **only** execute when the corresponding physical affordance actually exists beside Ada:

- **6 Coherent Feline Moods** (with smooth hysteresis & softmax utility): `CURIOUS_EXPLORE`, `HUNTER_PLAY`, `SOCIAL_AFFECTION`, `COZY_REST_SLEEP`, `GROOM_COMPOSURE`, `CAUTIOUS_REFLEX`.
- **Real-Time Desktop Affordance Scanner:** Distinguishes cozy box cards (`D27`), narrow beams (`H29`), plush Dock (`H20`/`F16`) vs slick window glass (`H19`/`S22`), first-visit novel surfaces (`H26` suspicious tap + `M09` sniff), adjacent vertical walls (`D05`/`D28`), low overhangs (`T10`/`T12`), and overhead cursor play (`D04` meerkat / `S12` air swat).
- **29 Multi-Step Narrative Episodes + Novelty/Recency Memory:** Prevents repetitive loops and naturally exercises the full 160-ID catalog over a desktop session.

### Natural Mouse & Desktop Interactions

| Interaction | How to Trigger | Ada's Response |
| :--- | :--- | :--- |
| **5-Zone Regional Petting** | Move cursor gently over Ada's head, chin, back, tail base, or belly | Zone-specific reactions (`head_top` push-up, `chin` lift, `back` spine ridge, `tail_base` elevator-butt, `belly` bunny-kick trap) + `25 Hz` purr + warm sparkles; sustained petting triggers **biscuit kneading (`G10`)**; over-petting triggers a 3-stage warning & retreat (`AN29`). |
| **Gentle Tap / Boop** | Quick click (`< 220 ms`, `< 8 pt`) on Ada | Affectionate chirp + slow trust blink (`M11`), head-tilt + blep (`M21`), playful belly-roll (`G07`), or mini pounce hop. |
| **Scruff Pickup & Toss** | Click and drag Ada anywhere on screen | Surprised `scruff_eep`, natural pendulum dangle, real ballistic toss with 3-stage cat righting reflex (`F06–F08`) and cushioned landing. |
| **3% Click-Curiosity** | Normal desktop clicks anywhere on screen | Ada notices the sound (`M05`/`M16`) and has a ~3% natural chance to trot/parkour over and perch politely ~22 cm beside your click. |
| **Triple-Tap "Pspsps!" Call** | Rapidly click 3× near the same spot | Calls Ada directly over (~90% chance) with an inquisitive `alert_trill`. |
| **Scroll-Wheel Tracking** | Scroll near Ada | Tracks scroll motion curiously with eyes, ears, and head pitch. |
| **Cross-Space / Virtual Desktop Walk-In** | Switch macOS Spaces or Windows Virtual Desktops | Instead of teleporting, Ada physically walks in from the directional screen bezel (`Desktop 1 → 2` enters from the left; `2 → 1` enters from the right) with an upright greeting tail (`H12`). |

---

## Procedural 44.1 kHz Fox-Kitten Sound Engine

Zero external audio files. Both `AdaSoundEngine.swift` (macOS `AVAudioEngine`, 6-voice polyphonic mixer) and `audio_synth.rs` + `sound_engine.rs` (Windows `waveOut`) synthesize 11 organic vocalizations & foley sounds in real time at **44.1 kHz** with **±6% pitch/timbre jitter**:

`hurt_yelp` · `chirp_play` · `alert_trill` · `scruff_eep` · `yawn` · `purr` (26 Hz rumble) · `sniff` · `paw_step` · `land_thump` · `wall_kick` · `shake`

---

## Installation & Setup (macOS & Windows)

### 🍎 macOS (macOS 13+ Ventura / Sonoma / Sequoia — Apple Silicon & Intel)

#### Option 1: Standalone App (Recommended — Zero Python Packages Needed)
1. Download **`Ada-macOS-v1.0.3.zip`** from the [Releases](https://github.com/Devtraycat/ada/releases) page and unzip it.
2. Drag **`Ada.app`** into `/Applications`.
3. Because the app is ad-hoc signed, remove the macOS quarantine attribute once before first launch:
   ```bash
   xattr -cr /Applications/Ada.app
   ```
4. Launch **Ada** from Applications or Spotlight!
5. *(Optional, highly recommended for full UI parkour)* Click the **Ada** menu bar icon and grant:
   - **Screen Recording** → enables the `ScreenCaptureKit` Visual UI Levelizer (cards, bubbles, vertical wall-kick dividers).
   - **Accessibility** → enables exact `AXUIElement` Dock & input-box shelf detection.

#### Option 2: Run or Package from Source (macOS)
**Prerequisites:** Xcode Command Line Tools (`xcode-select --install`), Python 3.12+ (or `uv`).

```bash
git clone https://github.com/Devtraycat/ada.git
cd ada

# Run live immediately (auto-builds Swift Metal overlay in release mode)
./scripts/run_ada.sh

# Run with live Catalog + Parkour + Visual Levelizer Debug HUD
./scripts/run_ada.sh --debug

# Build & install self-contained /Applications/Ada.app (uses macOS system python3, zero external deps!)
./scripts/package_app.sh
```

---

### 🪟 Windows (Windows 10 / 11 x64 — Native Direct3D 11 + DirectComposition)

#### Option 1: Portable Standalone Bundle (Recommended — **Zero Python Install Required!**)
1. Download **`Ada-Windows-v1.0.3.zip`** from the [Releases](https://github.com/Devtraycat/ada/releases) page.
2. Extract the archive anywhere (e.g. `C:\Apps\Ada-Windows`).
3. Double-click **`Ada.exe`** (or **`Run_Ada_Debug.bat`** to start with the live Visual Levelizer & Parkour Debug HUD).
4. Right-click the **Ada** Spirit Fox-Kitten icon in the Windows System Tray to summon Ada, toggle Debug HUD, toggle GDI Visual Levelizer / UIA shelves, mute sounds, enable Launch at Startup, or quit.

> **How does Zero-Python work?** The bundle ships the native Rust Direct3D 11 `Ada.exe` alongside the official signed Windows Embeddable Python 3.12 runtime and Ada's pre-compiled `.pyc` bytecode (`runtime\ada_engine.zip`) — zero global PATH changes, zero `pip` installs.

#### Option 2: Build & Package from Source (Windows)
**Prerequisites:** [Rust toolchain](https://rustup.rs/) (`stable-x86_64-pc-windows-msvc`), Python 3.12+ (`uv` or standard `python`).

```powershell
git clone https://github.com/Devtraycat/ada.git
cd ada

# Build (if needed) and launch Ada natively on Windows
.\scripts\run_ada.ps1

# Launch with Debug HUD enabled
.\scripts\run_ada.ps1 --debug

# Build a 100% standalone portable dist\Ada-Windows.zip (zero Python required on target PC)
.\scripts\package_windows.ps1

# Optional: compile backend into a single ada_server.exe with PyInstaller
.\scripts\package_windows.ps1 -PyInstaller
```

#### Cross-Compiling Windows Bundle from macOS
If you develop on macOS and have `cargo-xwin` installed (`cargo install cargo-xwin`):
```bash
./scripts/package_windows.sh
# Outputs dist/Ada-Windows/ and dist/Ada-Windows.zip
```

---

## Controls, Menu Bar & System Tray

| Action | macOS Menu Bar (`Ada`) | Windows System Tray (Right-Click) |
| :--- | :--- | :--- |
| **Summon Ada** | `Call Ada to Cursor` | `Call Ada to Cursor` |
| **Audio** | `Mute / Unmute Fox-Kitten Sounds` | `Mute / Unmute Fox-Kitten Sounds` |
| **Debug HUD (Levelizer + Route + Catalog IDs)** | `Toggle Debug Mode (Catalog + Parkour HUD)` | `Toggle Debug Mode (Catalog + Parkour HUD)` |
| **Renderer Mode** | `3D Cel` / `2D Vector` toggle | Native Direct3D 11 3D Cel |
| **Multi-Desktop Follow** | `Follow Across Spaces (Walk-In)` / `Pin to All Spaces` | `Follow Across Virtual Desktops (Walk-In)` |
| **Levelizer Sources** | `Screen Recording` & `Accessibility` permission helpers | `Visual UI Levelizer (GDI)` & `UI Automation Shelves` toggles |
| **Startup & Visibility** | `Launch at Login` · `Hide / Show Ada` · `Quit` | `Launch at Startup` · `Hide / Show Ada` · `Quit Ada` |

### Legacy & Research Engines
Earlier architectural generations remain accessible via CLI flags and archived git tags:
```bash
./scripts/run_ada.sh --catalog     # Default: v1.0.3 45-bone 160-ID 3D Catalog Engine
./scripts/run_ada.sh --procedural  # Archived v0.5.0 lightweight 2D procedural IK
./scripts/run_ada.sh --rl          # Archived v0.4.0 MuJoCo (240 Hz) + PPO/AMP RL policy
```

---

## Repository Structure & Version Evolution

```text
ada/
├── src/ada/
│   ├── catalog/               # v1.0.3 Core: 160-ID definitions, handlers, 45-bone IK rig,
│   │                          #   ethological FelineEpisodePlanner, Dijkstra FoxCatDirector
│   ├── runtime/server.py      # 60 Hz zero-dependency TCP JSON runtime bridge (:47291)
│   ├── sim/world.py           # Desktop ledge & vertical wall geometry / physics structures
│   ├── procedural/            # Archived v0.5.0 2D procedural IK engine
│   └── rl/ & brain/ & motion/ # Archived v0.4.0 MuJoCo + PPO/AMP RL pipeline
├── macos/AdaOverlay/          # Native Swift + Metal SceneKit 45-bone renderer, SCK+AX Levelizer, AVAudioEngine
├── windows/AdaOverlay/        # Native Rust + Direct3D 11 + DirectComposition renderer, GDI+UIA Levelizer, waveOut
├── assets/ada_tripo_rigged/   # Seamless 45-bone 24-part Tripo3D Spirit Fox-Kitten binary rig + textures
├── scripts/                   # Auto-rigger, macOS/Windows runners & standalone app/zip packagers
├── docs/                      # 3D model specification & demo media
├── CHANGELOG.md               # Full technical changelog from v0.4.0-rl through v1.0.3-hardened
└── VERSION                    # Current release: v1.0.3-hardened
```

### Major Milestones ([Full Changelog](CHANGELOG.md))
- **`v0.4.0-rl`:** 240 Hz MuJoCo + PPO/AMP reinforcement learning baseline & first hybrid ScreenCaptureKit levelizer.
- **`v0.5.0-procedural-fox`:** 60 Hz procedural soft-body IK + organic drive mind.
- **`v0.6.0` → `v0.7.1`:** Full 160-ID Cat×Fox catalog, zero-gap 45-bone auto-rigged Tripo3D Spirit Fox-Kitten, 3-tier feline mind, and per-limb 3D anime ink + Fresnel crease shading.
- **`v0.8.0` → `v0.9.3`:** 2nd-order `Spring1D` organic muscles, 45× smoother 14-bone angular spring tail, liquid scapula/spine wave, dual-mode zero-clipping paw IK, full `AN01–AN35` living spec, natural mouse interactions, and procedural 44.1 kHz sound engine.
- **`v1.0.0` → `v1.0.3-hardened`:** Cross-Space / Virtual Desktop walk-in, standalone zero-dependency macOS `/Applications/Ada.app` + Windows native Rust/D3D11 zero-Python portable bundle, App Nap/Metal/socket hardening, and cycle-proof Dijkstra parkour planner.
