# Ada — Physics-Based Living Desktop Creature

**Ada** is an original, slugcat-inspired 2D physics creature that lives directly on your macOS desktop windows, powered by **MuJoCo (240 Hz)**, **PPO + Adversarial Motion Priors (AMP)** at **30 Hz**, a **Utility/Mood PetBrain**, and a native transparent **Swift/AppKit overlay**.

## Architecture

```
CGWindowList + Cursor (Swift NSWindow, 30 Hz)
        │  localhost TCP JSON
        ▼
PetBrain (Mood / Curiosity / Startle / Petting / Sleep)
        │  PetCommand [target_vx, posture, jump_urge, goal, look_at]
        ▼
PPO + AMP Policy (PyTorch MLP [256, 256] + RunningMeanStd, 30 Hz)
        │  10-DoF residual PD joint targets + procedural head look-at
        ▼
MuJoCo Planar Physics (240 Hz, dynamic velocity-carrying windows)
        │  2D skeleton + expression state
        ▼
AdaOverlay (Native Swift/CoreGraphics organic spline renderer)
```

### Key Design Highlights
- **100% X-Symmetric Creature Morphology (`src/ada/assets/ada.xml`):** 2-segment flexible spine (`pelvis` + `chest`), procedural look-at `head` with passive spring-damped floppy ears, 4 articulated limbs with compliant paws, and a 3-segment counterbalance tail (`tail_base` actuated, `tail_mid` & `tail_tip` passive spring-damper). Canonical facing normalization enables seamless left/right movement and turning.
- **Natural Movement + Unseen-Layout Generalization (`PPO + AMP`):** Combines task rewards (velocity, posture height, calm idle stillness, jump/ledge reach) with an LSGAN AMP Style Discriminator trained on a procedural 2D reference motion library (`idle`, `sit`, `walk`, `bound`, `hop`, `getup`) + 16-ray radial lidar, 5-point downward height scan, and nearest-ledge sensors.
- **Dynamic macOS Window Physics (`src/ada/sim/world.py`):** Window slide joints transfer real tangential friction velocity when you drag windows; `geom_rbound`/`geom_aabb` update atomically on resize; an anti-penetration guard ghosts suddenly overlapping windows until Ada clears them.
- **Living Pet Interactions (`src/ada/brain/pet_brain.py` + `macos/AdaOverlay`):**
  - **Grab & Toss:** Click and drag Ada with the mouse (soft MuJoCo spring-damper anchor) and toss her onto another window.
  - **Petting:** Slowly move the cursor over Ada's head for happy `^ ^` eyes and blush.
  - **Startle / Poke:** Rapidly swipe the cursor past Ada to startle her.
  - **Smart Click-Through:** `NSWindow.ignoresMouseEvents` stays `true` everywhere except directly over Ada.

## Quick Start

### 1. Run Ada Live on Your Desktop
```bash
./scripts/run_ada.sh
```
Use the **Ada** item in the macOS menu bar to toggle window collider outlines (`⌘D`), hide/show Ada (`⌘H`), or quit (`⌘Q`).

### 2. Train / Continue Training Locally (Apple Silicon Multi-Core)
```bash
# Train from scratch (auto-curriculum levels 0 -> 4)
uv run python -m ada.rl.train --total-steps 5000000 --num-envs 10 --render-eval checkpoints/eval.mp4

# Resume from an existing checkpoint
uv run python -m ada.rl.train --resume checkpoints/ada_latest.pt --total-steps 5000000 --num-envs 10
```

### 3. Rebuild the Native macOS Overlay
```bash
cd macos/AdaOverlay && swift build -c release
```
