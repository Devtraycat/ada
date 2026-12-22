"""8-Skill Biomechanical Chibi Spirit-Fox Central Pattern Generator (PMTG) for Ada v2.

Skills (8-dim one-hot aligned 1:1 with AdaEnv, PetBrain, and Skill-Conditioned AMP):
  0: SKILL_IDLE     - Calm 4-paw breathing stance & subtle tail sway
  1: SKILL_SIT      - Cute sitting posture (tucked haunches, proud lifted chest, neat front paws)
  2: SKILL_LOAF     - Curled-up napping "cat loaf" pose (paws tucked under chest, low head)
  3: SKILL_STRETCH  - 0.9s classic cat/fox wake-up stretch (front extended, chest low, rump/tail high)
  4: SKILL_TROT     - Crisp diagonal chibi fox trot (0.35 - 0.75 m/s)
  5: SKILL_BOUND    - Agile flexible-spine mini-gallop (0.85 - 1.25 m/s)
  6: SKILL_POUNCE   - 4-phase cat leap (crouch aim -> takeoff -> aerial arch/reach -> soft landing absorb)
  7: SKILL_RECOVER  - Scruff-grab dangle or agile self-righting tuck-and-stand

Local sagittal sign convention (+X forward, +Z up, hinge around +Y):
  +theta rotates +Z -> +X (pitch nose down / arch down) and -Z -> -X (swing leg back).
  -theta rotates +Z -> -X (lift chest up) and -Z -> +X (swing leg forward).
"""

from __future__ import annotations

import math
import numpy as np

ACTUATED_JOINT_NAMES: tuple[str, ...] = (
    "spine",
    "fl_hip",
    "fl_knee",
    "fr_hip",
    "fr_knee",
    "bl_hip",
    "bl_knee",
    "br_hip",
    "br_knee",
    "tail_base",
)

SKILL_IDLE = 0
SKILL_SIT = 1
SKILL_LOAF = 2
SKILL_STRETCH = 3
SKILL_TROT = 4
SKILL_BOUND = 5
SKILL_POUNCE = 6
SKILL_RECOVER = 7
NUM_SKILLS = 8

SKILL_NAMES: tuple[str, ...] = (
    "idle",
    "sit",
    "loaf",
    "stretch",
    "trot",
    "bound",
    "pounce",
    "recover",
)

# Per-skill RL residual scale (radians):
# Calm/expressive skills get tight balance-only residuals (zero creep!),
# locomotion/pounce/recovery get full athletic authority.
SKILL_RESIDUAL_SCALES: dict[int, np.ndarray] = {
    SKILL_IDLE:    np.array([0.14, 0.15, 0.18, 0.15, 0.18, 0.15, 0.18, 0.15, 0.18, 0.25], dtype=np.float32),
    SKILL_SIT:     np.array([0.14, 0.14, 0.16, 0.14, 0.16, 0.14, 0.16, 0.14, 0.16, 0.25], dtype=np.float32),
    SKILL_LOAF:    np.array([0.10, 0.12, 0.14, 0.12, 0.14, 0.12, 0.14, 0.12, 0.14, 0.20], dtype=np.float32),
    SKILL_STRETCH: np.array([0.16, 0.16, 0.18, 0.16, 0.18, 0.16, 0.18, 0.16, 0.18, 0.25], dtype=np.float32),
    SKILL_TROT:    np.array([0.32, 0.44, 0.50, 0.44, 0.50, 0.48, 0.52, 0.48, 0.52, 0.40], dtype=np.float32),
    SKILL_BOUND:   np.array([0.38, 0.50, 0.56, 0.50, 0.56, 0.54, 0.58, 0.54, 0.58, 0.45], dtype=np.float32),
    SKILL_POUNCE:  np.array([0.38, 0.48, 0.54, 0.48, 0.54, 0.52, 0.56, 0.52, 0.56, 0.40], dtype=np.float32),
    SKILL_RECOVER: np.array([0.65, 0.85, 0.95, 0.85, 0.95, 0.90, 0.98, 0.90, 0.98, 0.55], dtype=np.float32),
}


def skill_onehot(skill_id: int) -> np.ndarray:
    v = np.zeros(NUM_SKILLS, dtype=np.float32)
    v[int(np.clip(skill_id, 0, NUM_SKILLS - 1))] = 1.0
    return v


def compute_cpg_pose(
    skill_id: int,
    phase: float,
    speed_abs: float,
    time_s: float,
    pounce_stage: int = 0,  # 0=none, 1=crouch_aim, 2=air_arc, 3=land_absorb
    stretch_progress: float = 0.5,
    is_grabbed: bool = False,
    wide_brace: bool = False,
    pet_happy: bool = False,
) -> np.ndarray:
    """Compute smooth 10-DoF nominal chibi fox-kitten joint targets for the active skill."""
    spd = float(np.clip(speed_abs, 0.0, 1.5))
    breath = math.sin(2.0 * math.pi * 0.50 * time_s)
    tail_freq = 2.6 if pet_happy else (0.65 + 0.55 * spd)
    tail_amp = 0.34 if pet_happy else 0.22
    tail_sway = math.sin(2.0 * math.pi * tail_freq * time_s)

    # Scruff-grab adorable dangling pose (front paws curled, hind legs relaxed pendulum)
    if is_grabbed:
        swing = 0.16 * math.sin(2.0 * math.pi * 1.4 * time_s)
        return np.array(
            [
                -0.12,
                -0.42, 0.95,         # front paws tucked adorably at chest
                -0.38, 0.92,
                0.22 + swing, 0.35,  # hind legs dangling softly
                0.28 - swing, 0.32,
                -0.15 + 0.28 * tail_sway,
            ],
            dtype=np.float32,
        )

    if skill_id == SKILL_IDLE:
        brace = 0.16 if wide_brace else 0.0
        return np.array(
            [
                -0.05 + 0.025 * breath,
                -0.04 - brace, 0.08 + 0.8 * brace,
                -0.04 - brace, 0.08 + 0.8 * brace,
                0.04 + brace, 0.12 + 0.8 * brace,
                0.04 + brace, 0.12 + 0.8 * brace,
                0.14 + tail_amp * tail_sway,
            ],
            dtype=np.float32,
        )

    if skill_id == SKILL_SIT:
        return np.array(
            [
                -0.32 + 0.025 * breath,   # proud cute lifted chest
                0.14, -0.10,              # neat straight front paws
                0.14, -0.10,
                -0.78, 1.38,              # hind legs folded cleanly under rump
                -0.78, 1.38,
                -0.10 + tail_amp * tail_sway,
            ],
            dtype=np.float32,
        )

    if skill_id == SKILL_LOAF:
        slow_breath = math.sin(2.0 * math.pi * 0.28 * time_s)
        return np.array(
            [
                0.08 + 0.03 * slow_breath,
                -0.82, 1.40,              # front paws tucked neatly under chest
                -0.82, 1.40,
                -0.90, 1.62,              # hind paws tucked completely under body
                -0.90, 1.62,
                -0.38 + 0.06 * slow_breath,
            ],
            dtype=np.float32,
        )

    if skill_id == SKILL_STRETCH:
        # Smooth bell envelope over 0..1 stretch progress: front extended, chest low, rump & tail high!
        s = math.sin(math.pi * float(np.clip(stretch_progress, 0.0, 1.0)))
        return np.array(
            [
                0.38 * s,                 # downward front bow (classic cat stretch!)
                -0.72 * s, 0.12 * s,      # front paws stretched far forward
                -0.68 * s, 0.12 * s,
                0.28 * s, 0.15 * s,       # hind legs tall and braced back
                0.28 * s, 0.15 * s,
                0.55 * s + 0.10 * tail_sway,  # fluffy tail raised high!
            ],
            dtype=np.float32,
        )

    if skill_id in (SKILL_TROT, SKILL_BOUND):
        is_bound = skill_id == SKILL_BOUND
        stride_amp = float(np.clip(0.28 + 0.26 * spd, 0.28, 0.62))
        lift_amp = float(np.clip(0.55 + 0.24 * spd, 0.52, 0.88))

        ph_fl = phase
        ph_fr = phase + (0.35 if is_bound else math.pi)
        ph_bl = phase + math.pi
        ph_br = phase + ((math.pi + 0.35) if is_bound else 0.0)

        def leg_cycle(ph: float, is_front: bool) -> tuple[float, float]:
            s = math.sin(ph)
            c = math.cos(ph)
            # Swing (s > 0): hip sweeps back (+amp) -> forward (-amp) with crisp knee lift
            # Stance (s <= 0): hip sweeps forward (-amp) -> back (+amp) propelling +X
            swing_lift = max(0.0, s)
            if is_front:
                hip = -0.08 + stride_amp * c
                knee = -0.06 + lift_amp * swing_lift
            else:
                hip = 0.06 + stride_amp * c
                knee = 0.14 + lift_amp * 1.08 * swing_lift
            return hip, knee

        fl_h, fl_k = leg_cycle(ph_fl, True)
        fr_h, fr_k = leg_cycle(ph_fr, True)
        bl_h, bl_k = leg_cycle(ph_bl, False)
        br_h, br_k = leg_cycle(ph_br, False)

        spine_gait = -0.04 + (0.20 if is_bound else 0.07) * math.sin(phase)
        tail_gait = 0.22 + 0.26 * math.cos(phase)
        return np.array([spine_gait, fl_h, fl_k, fr_h, fr_k, bl_h, bl_k, br_h, br_k, tail_gait], dtype=np.float32)

    if skill_id == SKILL_POUNCE:
        if pounce_stage == 1:
            # Phase 1: Anticipation crouch-aim (coiled low, ears perked, locked on target!)
            return np.array(
                [
                    0.18,
                    -0.46, 0.88,
                    -0.46, 0.88,
                    -0.68, 1.25,
                    -0.68, 1.25,
                    0.32 + 0.14 * tail_sway,
                ],
                dtype=np.float32,
            )
        if pounce_stage == 2:
            # Phase 2/3: Graceful airborne cat leap (front paws reaching for ledge, hind trailing)
            return np.array(
                [
                    -0.16,
                    -0.58, 0.32,
                    -0.52, 0.28,
                    0.48, 0.36,
                    0.44, 0.32,
                    0.38,
                ],
                dtype=np.float32,
            )
        # Phase 4: Soft landing absorption cushion
        return np.array(
            [
                0.08,
                -0.28, 0.62,
                -0.28, 0.62,
                -0.36, 0.72,
                -0.36, 0.72,
                0.42,
            ],
            dtype=np.float32,
        )

    # SKILL_RECOVER: Balanced ready-to-land tuck pose (RL adds righting kicks on top)
    return np.array(
        [
            -0.08,
            -0.35, 0.55,
            -0.35, 0.55,
            -0.30, 0.65,
            -0.30, 0.65,
            0.25,
        ],
        dtype=np.float32,
    )
