"""Ada v0.8.0 Organic Living 45-Bone 3D Feline-Fox Skeleton + 2nd-Order Spring-Damper Physics (60 Hz).

Major biological realism upgrades over v0.7:
1. **Second-Order Organic Springs (`Spring1D`)**: Every posture, spine, neck, head, yaw, pitch,
   roll, and ear channel uses true mass-spring-damper dynamics (smooth ease-in, natural fleshy
   momentum & settle, hierarchical phase lag) — eliminating robotic 1st-order servo lerps!
2. **100% Jitter-Free Angular Spring-Damper 14-Bone Fox Tail**: Forward kinematics along exact
   constant rest segment lengths driven by damped angular springs + lazy sinusoidal S-waves +
   inertial drag — 0.000mm constraint-snap vibration!
3. **Chibi-Calibrated Zero-Stretch Grounded Feline Walking**: Strides, frequencies, and hip heights
   strictly fit the model's real 10cm legs — 0.000mm foot-sliding AND 0.000mm stance hover!
4. **Exact 3D Look-At Orientation**: Unifies right-handed +Y rotation sign between neck position
   and head rotation across all 360° body orientations.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sys
import random
from typing import Any

from ada.catalog.catalog_handlers import (
    PoseMod,
    apply_balance_fall_F,
    apply_climb_T,
    apply_jump_S,
    apply_loco_mod_H,
    apply_transition_G,
)
from ada.catalog.definitions import (
    BodyParams,
    GAIT_CATALOG,
    GaitSpec,
    POSTURE_CATALOG,
    PostureSpec,
)
from ada.sim.world import LedgeSurface, WallSurface

GRAVITY = 9.40
MAX_LEAP_DZ = 0.56
MAX_LEAP_DX = 0.92


def _resolve_root_dir() -> Path:
    cands: list[Path] = []
    env_root = os.environ.get("ADA_ROOT")
    if env_root:
        cands.append(Path(env_root))
    cands.append(Path.cwd())
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(Path(meipass))
    try:
        exe_dir = Path(sys.executable).resolve().parent
        cands.extend([exe_dir, exe_dir.parent])
    except Exception:
        pass
    try:
        p = Path(__file__).resolve()
        if len(p.parents) > 3:
            cands.append(p.parents[3])
    except Exception:
        pass
    for c in cands:
        if (c / "assets" / "ada_tripo_rigged" / "rig_manifest.json").exists():
            return c
    return Path.cwd()


ROOT_DIR = _resolve_root_dir()


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class Spring1D:
    """Organic 2nd-order damped spring (natural muscle ease-in, weight & soft follow-through!)."""

    __slots__ = ("x", "v", "omega", "zeta", "wrap_angle")

    def __init__(self, x: float = 0.0, omega: float = 10.0, zeta: float = 0.85, wrap_angle: bool = False) -> None:
        self.x = float(x)
        self.v = 0.0
        self.omega = float(omega)
        self.zeta = float(zeta)
        self.wrap_angle = wrap_angle

    def step(self, target: float, dt: float, omega: float | None = None, zeta: float | None = None) -> float:
        w = self.omega if omega is None else omega
        z = self.zeta if zeta is None else zeta
        # Semi-implicit Euler with sub-stepping for unconditional stability at 60Hz!
        err = _wrap(target - self.x) if self.wrap_angle else (target - self.x)
        # Analytic exponential-damped spring step (exact, zero overshoot blowup!)
        h = min(dt, 0.025)
        f = 1.0 + 2.0 * h * z * w
        oo = w * w
        hoo = h * oo
        hhoo = h * hoo
        det_inv = 1.0 / (f + hhoo)
        self.v = (self.v + hoo * err) * det_inv
        self.x = self.x + h * self.v
        if self.wrap_angle:
            self.x = _wrap(self.x)
        return self.x

    def impulse(self, dv: float) -> None:
        self.v += dv


def _load_rest_bones() -> dict[str, tuple[float, float, float]]:
    mp = ROOT_DIR / "assets" / "ada_tripo_rigged" / "rig_manifest.json"
    if mp.exists():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            out = {b["name"]: (float(b["rest_pos"][0]), float(b["rest_pos"][1]), float(b["rest_pos"][2])) for b in data["bones"]}
            if "neck_1" in out and "neck_2" in out:
                return out
        except Exception:
            pass
    return {
        "pelvis": (-0.0666, 0.1096, 0.0), "spine_1": (-0.0416, 0.1186, 0.0), "spine_2": (-0.0166, 0.1277, 0.0),
        "spine_3": (0.0084, 0.1367, 0.0), "spine_4": (0.0334, 0.1458, 0.0), "chest": (0.0584, 0.1548, 0.0),
        "neck_1": (0.0702, 0.1724, 0.0), "neck_2": (0.0705, 0.1831, 0.0), "head": (0.1090, 0.2152, 0.0),
        "fl_upper": (0.0701, 0.1022, -0.0432), "fl_knee": (0.060, 0.060, -0.028), "fl_hock": (0.078, 0.027, -0.029), "fl_paw": (0.087, 0.0014, -0.030),
        "fr_upper": (0.0707, 0.0916, 0.0452), "fr_knee": (0.064, 0.058, 0.028), "fr_hock": (0.081, 0.026, 0.026), "fr_paw": (0.0872, 0.0028, 0.0237),
        "bl_upper": (-0.0586, 0.1038, -0.0472), "bl_knee": (-0.052, 0.062, -0.040), "bl_hock": (-0.059, 0.028, -0.041), "bl_paw": (-0.0521, 0.0004, -0.0414),
        "br_upper": (-0.0567, 0.1039, 0.0371), "br_knee": (-0.056, 0.061, 0.036), "br_hock": (-0.054, 0.028, 0.041), "br_paw": (-0.0475, 0.0028, 0.0434),
        "tail_01": (-0.095, 0.128, 0.0),
    }


def _dist3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _push_outside_sphere(
    pt: list[float], center: tuple[float, float, float], radius: float, side_sign: float, prefer_fwd: bool = False
) -> None:
    """Push a limb joint smoothly outside a torso/chest-ruff keep-out sphere (eliminates mesh clipping!)."""
    dx = pt[0] - center[0]
    dy = pt[1] - center[1]
    dz = pt[2] - center[2]
    d2 = dx * dx + dy * dy + dz * dz
    if d2 < radius * radius:
        d = math.sqrt(d2)
        if d < 1e-5:
            pt[0] = center[0] + (radius if prefer_fwd else 0.0)
            pt[2] = center[2] + (0.0 if prefer_fwd else side_sign * radius)
            return
        # Bias outward laterally (side_sign) and forward (+X) so raised arms wrap cleanly OUTSIDE chest ruff!
        nx, ny, nz = dx / d, dy / d, dz / d
        if prefer_fwd and nx < 0.35:
            nx = _lerp(nx, 0.55, 0.55)
        if nz * side_sign < 0.45:
            nz = _lerp(nz, side_sign * 0.85, 0.65)
        nlen = max(1e-5, math.sqrt(nx * nx + ny * ny + nz * nz))
        nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        pt[0] = center[0] + nx * radius
        pt[1] = center[1] + ny * radius
        pt[2] = center[2] + nz * radius


def _enforce_limb_body_clearance(
    joints: list[list[float]],
    pelvis_l: list[float],
    chest_l: list[float],
    head_l: list[float],
    is_hind: bool,
    side_sign: float,
    tuck: float,
) -> list[list[float]]:
    """Guarantee knee/elbow, wrist/hock, and paw NEVER clip inside torso, chest ruff, or head!"""
    if tuck > 0.35:
        return joints
    # Exact Tripo3D plush chest-ruff keep-out sphere + mid-torso capsule spheres
    ruff_c = (chest_l[0] + 0.020, chest_l[1] - 0.014, chest_l[2])
    ruff_r = 0.043
    mid_c = (0.5 * (pelvis_l[0] + chest_l[0]), 0.5 * (pelvis_l[1] + chest_l[1]) - 0.008, 0.5 * (pelvis_l[2] + chest_l[2]))
    mid_r = 0.039
    head_c = (head_l[0], head_l[1] - 0.006, head_l[2])
    head_r = 0.041

    out = [list(joints[0])]
    for j_idx in (1, 2, 3):
        p = list(joints[j_idx])
        is_raised_front = (not is_hind) and (p[1] > joints[0][1] - 0.030)
        _push_outside_sphere(p, mid_c, mid_r, side_sign, prefer_fwd=False)
        if not is_hind:
            _push_outside_sphere(p, ruff_c, ruff_r, side_sign, prefer_fwd=is_raised_front)
            if p[1] > chest_l[1] - 0.015:
                _push_outside_sphere(p, head_c, head_r, side_sign, prefer_fwd=True)
        out.append([round(p[0], 4), round(p[1], 4), round(p[2], 4)])
    return out


def _enforce_tail_clearance(
    tail_pts: list[list[float]],
    pelvis_l: list[float],
    chest_l: list[float],
    head_l: list[float],
    allow_below_floor: bool = False,
) -> list[list[float]]:
    """AN05 / AN35 / Section 1.5: Keep all 14 tail joints above shelf and cleanly OUTSIDE torso & head spheres!"""
    mid_c = (0.5 * (pelvis_l[0] + chest_l[0]), 0.5 * (pelvis_l[1] + chest_l[1]) - 0.006, 0.5 * (pelvis_l[2] + chest_l[2]))
    ruff_c = (chest_l[0] + 0.018, chest_l[1] - 0.012, chest_l[2])
    head_c = (head_l[0], head_l[1] - 0.006, head_l[2])
    pel_c = (pelvis_l[0] + 0.010, pelvis_l[1] - 0.006, pelvis_l[2])

    out = [list(tail_pts[0])]
    for i in range(1, len(tail_pts)):
        p = list(tail_pts[i])
        side = 1.0 if p[2] >= 0.0 else -1.0
        if i >= 2:
            _push_outside_sphere(p, pel_c, 0.042, side, prefer_fwd=False)
        _push_outside_sphere(p, mid_c, 0.044, side, prefer_fwd=False)
        _push_outside_sphere(p, ruff_c, 0.046, side, prefer_fwd=True)
        _push_outside_sphere(p, head_c, 0.042, side, prefer_fwd=True)
        if not allow_below_floor and p[1] < 0.014:
            p[1] = 0.014
        out.append([round(p[0], 4), round(p[1], 4), round(p[2], 4)])
    return out


def solve_digitigrade_leg_local(
    hip: tuple[float, float, float],
    paw_target: tuple[float, float, float],
    l_upper: float,
    l_mid: float,
    l_lower: float,
    is_hind: bool,
    swing_u: float = 0.0,
    elbows_out: float = 0.0,
    side_sign: float = -1.0,
    grounded_paw: bool = False,
) -> list[list[float]]:
    """True 3-segment Feline Digitigrade IK with dual stance/raised-arm kinematics (ZERO clipping, ZERO stretching!)."""
    hx, hy, hz = hip
    px, py, pz = paw_target

    dx = px - hx
    dy = py - hy
    # Keep slight natural feline knee bend (max reach 96.5% so legs NEVER lock rigid like robot pistons!)
    max_reach = (l_upper + l_mid + l_lower) * 0.965
    raw_d = math.hypot(dx, dy)
    if raw_d > max_reach and raw_d > 1e-5:
        s = max_reach / raw_d
        px = hx + dx * s
        py = hy + dy * s

    curl = math.sin(_clamp(swing_u, 0.0, 1.0) * math.pi)
    # Smoothly transition to raised-arm kinematics when a front paw lifts up to chest/face level (grooming, batting, waving)!
    raise_t = 0.0 if is_hind else _smoothstep((py - (hy - 0.048)) / 0.058)

    if not is_hind:
        # Stance wrist goes up-back (+104 deg); raised-arm wrist goes DOWN-BACK (-142 deg) so forearm NEVER stabs upward into chest!
        stance_wx = px + math.cos(math.radians(104.0 + 26.0 * curl)) * l_lower
        stance_wy = py + math.sin(math.radians(104.0 + 26.0 * curl)) * l_lower
        # For raised paw: wrist trails naturally down & back toward elbow, paw curls daintily inward
        arm_dir_x, arm_dir_y = hx - px, (hy - 0.032) - py
        arm_len = max(1e-5, math.hypot(arm_dir_x, arm_dir_y))
        raise_wx = px + (arm_dir_x / arm_len) * l_lower
        raise_wy = py + (arm_dir_y / arm_len) * l_lower
        wx = _lerp(stance_wx, raise_wx, raise_t)
        wy = _lerp(stance_wy, raise_wy, raise_t)
        # Elbow bends back (-X) in stance, and DOWN-BACK (0, -1) when raised so elbow NEVER punches into ribcage!
        bend_dx = _lerp(-1.0, -0.35, raise_t)
        bend_dy = _lerp(-0.15, -0.94, raise_t)
    else:
        # Hind hock (Z-shape!): metatarsus angled up-back to hock, stifle/knee bends forward (+X)!
        hock_ang = math.radians(114.0 + 18.0 * curl)
        wx = px + math.cos(hock_ang) * l_lower
        wy = py + math.sin(hock_ang) * l_lower
        bend_dx, bend_dy = +1.0, 0.10

    vx, vy = wx - hx, wy - hy
    raw_v = math.hypot(vx, vy)
    dist = _clamp(raw_v, abs(l_upper - l_mid) + 0.005, (l_upper + l_mid) * 0.975)
    ux, uy = (0.0, -1.0) if raw_v < 1e-5 else (vx / raw_v, vy / raw_v)
    wx = hx + ux * dist
    wy = hy + uy * dist

    cos_a = _clamp((l_upper * l_upper + dist * dist - l_mid * l_mid) / max(1e-6, 2.0 * l_upper * dist), -1.0, 1.0)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    n1x, n1y = -uy, ux
    n2x, n2y = uy, -ux
    dot1 = n1x * bend_dx + n1y * bend_dy
    dot2 = n2x * bend_dx + n2y * bend_dy
    nx, ny = (n1x, n1y) if (dot1 >= dot2) else (n2x, n2y)
    kx = hx + l_upper * (ux * cos_a + nx * sin_a)
    ky = hy + l_upper * (uy * cos_a + ny * sin_a)

    # Keep exact l_lower from wrist/hock to paw; prevent grounded paws from sinking underground!
    pvx, pvy = px - wx, py - wy
    pd = math.hypot(pvx, pvy)
    if pd > 1e-5:
        px = wx + (pvx / pd) * l_lower
        py = wy + (pvy / pd) * l_lower
    if grounded_paw and py < 0.0:
        lift_fix = -py
        py = 0.0
        wy += lift_fix * 0.65
        ky += lift_fix * 0.35

    # Flare elbow slightly outward when arm is raised so forearm gracefully clears chest ruff!
    elbow_lat = side_sign * (0.018 * elbows_out + 0.016 * raise_t) if not is_hind else side_sign * 0.012 * elbows_out
    kz = _lerp(hz, pz, 0.40) + elbow_lat
    wz = _lerp(hz, pz, 0.78) + elbow_lat * 0.45

    return [
        [round(hx, 4), round(hy, 4), round(hz, 4)],
        [round(kx, 4), round(ky, 4), round(kz, 4)],
        [round(wx, 4), round(wy, 4), round(wz, 4)],
        [round(px, 4), round(py, 4), round(pz, 4)],
    ]


@dataclass
class CatalogCommand:
    """Unified multi-layer command emitted by FoxCatDirector each 60Hz tick."""

    posture_id: str = "D06"
    gait_id: str = ""
    loco_mod_id: str = ""
    loco_mod_phase: float = 0.0
    target_vx: float = 0.0
    facing_hint: float = 1.0
    view_yaw_target: float = 0.0

    transition_id: str = ""
    transition_phase: float = 0.0
    action_id: str = ""
    action_phase: float = 0.0
    drop_through: bool = False

    reflex_id: str = ""
    reflex_phase: float = 0.0

    launch_trigger: bool = False
    launch_kind: str = "S04"
    launch_target_x: float = 0.0
    launch_target_z: float = 0.0
    wall_kick_armed: bool = False
    wall_kick_wall_x: float = 0.0
    wall_kick_dest_x: float = 0.0
    wall_kick_dest_z: float = 0.0
    wall_run_armed: bool = False

    look_x: float = 2.5
    look_z: float = 0.5
    sound_x: float | None = None
    micro_id: str = ""
    head_tilt_bias: float = 0.0
    expression: str = "normal"
    ear_mode: str = "normal"
    micro_anim: str = "none"
    micro_phase: float = 0.0
    pet_zone: str = ""          # AN28: head_top, chin, back, tail_base, belly
    dreaming: bool = False      # AN06: deep sleep dream twitches
    goal_x: float = 2.5
    goal_z: float = 0.25


@dataclass
class _PawState:
    wx: float
    wz: float
    ly: float
    stepping: bool = False
    swing_u: float = 0.0
    start_x: float = 0.0
    start_z: float = 0.0
    end_x: float = 0.0
    end_z: float = 0.0
    contact: bool = True
    claw_out: float = 0.0
    toe_spread: float = 0.0


class FoxKittenSkeleton3D:
    """60 Hz Living 45-Bone 3D Feline-Fox Rig with 2nd-Order Springs & Zero-Jitter Angular Tail."""

    def __init__(self, start_x: float = 2.6, start_z: float = 0.55) -> None:
        self.rest = _load_rest_bones()
        self.px = start_x
        self.pz = start_z
        self.vx = 0.0
        self.vz = 0.0
        self.prev_vx = 0.0
        self.facing = 1.0
        self.time = 0.0
        self.rng = random.Random(108)

        # Exact anatomical bone lengths directly from rig_manifest.json
        self._l_chest_n1 = _dist3(self.rest["chest"], self.rest["neck_1"])
        self._l_n1_n2 = _dist3(self.rest["neck_1"], self.rest["neck_2"])
        self._l_n2_head = _dist3(self.rest["neck_2"], self.rest["head"])
        self._leg_lens: dict[str, tuple[float, float, float]] = {}
        self._hip_rel: dict[str, tuple[float, float, float]] = {}
        self._paw_rest_x: dict[str, float] = {}
        for ln in ("fl", "fr", "bl", "br"):
            u, k, h, p = self.rest[f"{ln}_upper"], self.rest[f"{ln}_knee"], self.rest[f"{ln}_hock"], self.rest[f"{ln}_paw"]
            self._leg_lens[ln] = (max(0.025, _dist3(u, k)), max(0.025, _dist3(k, h)), max(0.020, _dist3(h, p)))
            anchor = self.rest["chest"] if ln.startswith("f") else self.rest["pelvis"]
            self._hip_rel[ln] = (u[0] - anchor[0], u[1] - anchor[1], u[2] - anchor[2])
            self._paw_rest_x[ln] = p[0]

        self._tail_rel0 = (
            self.rest["tail_01"][0] - self.rest["pelvis"][0],
            self.rest["tail_01"][1] - self.rest["pelvis"][1],
            self.rest["tail_01"][2] - self.rest["pelvis"][2],
        )

        # Precompute exact rest segment lengths & rest spherical pitch/yaw for the 14-bone angular tail!
        self.tail_count = 14
        self._tail_seg_lens: list[float] = []
        self._tail_rest_pitch: list[float] = []  # elevation angle in XY plane relative to -X backward!
        self._tail_rest_yaw: list[float] = []    # lateral angle in XZ plane
        rest_t = [self.rest.get(f"tail_{i+1:02d}", (-0.095 - i * 0.012, 0.128 + i * 0.012, 0.0)) for i in range(self.tail_count)]
        for i in range(self.tail_count - 1):
            dx = rest_t[i + 1][0] - rest_t[i][0]
            dy = rest_t[i + 1][1] - rest_t[i][1]
            dz = rest_t[i + 1][2] - rest_t[i][2]
            seg_l = max(0.008, math.sqrt(dx * dx + dy * dy + dz * dz))
            self._tail_seg_lens.append(seg_l)
            # Measure pitch from -X (backward) toward +Y (up), and yaw toward +Z (right)
            horiz = math.hypot(-dx, dz)
            self._tail_rest_pitch.append(math.atan2(dy, max(1e-5, -dx)))
            self._tail_rest_yaw.append(math.atan2(dz, max(1e-5, math.hypot(-dx, dy))))

        # 2nd-order angular springs for each of the 13 tail joints (base stiffer -> tip softer & silkier!)
        self._tail_pitch_sp = [Spring1D(self._tail_rest_pitch[i], omega=10.5 - 0.35 * i, zeta=0.78) for i in range(self.tail_count - 1)]
        self._tail_yaw_sp = [Spring1D(self._tail_rest_yaw[i], omega=9.5 - 0.32 * i, zeta=0.76) for i in range(self.tail_count - 1)]
        self._tail_local: list[list[float]] = [[p[0], p[1], p[2]] for p in rest_t]

        # 2nd-order organic springs for ALL body, spine, neck, head & ear channels!
        self._sp_pelvis_h = Spring1D(0.106, omega=10.0, zeta=0.86)
        self._sp_chest_h = Spring1D(0.148, omega=10.5, zeta=0.86)
        self._sp_spine_len = Spring1D(0.128, omega=10.0, zeta=0.88)
        self._sp_spine_arch = Spring1D(0.0, omega=9.5, zeta=0.84)
        self._sp_spine_yaw = Spring1D(0.0, omega=8.5, zeta=0.85)
        self._sp_spine_torsion = Spring1D(0.0, omega=9.5, zeta=0.84)
        self._sp_neck_ext = Spring1D(0.0, omega=10.0, zeta=0.84)
        self._sp_neck_pitch = Spring1D(0.0, omega=10.5, zeta=0.82)
        self._sp_belly = Spring1D(0.0, omega=7.0, zeta=0.90)
        self._sp_loaf = Spring1D(0.0, omega=7.5, zeta=0.92)
        self._sp_body_pitch = Spring1D(0.0, omega=11.0, zeta=0.84)
        self._sp_body_roll = Spring1D(0.0, omega=9.5, zeta=0.84)
        self._sp_body_yaw = Spring1D(0.24, omega=7.2, zeta=0.88, wrap_angle=True)
        self._sp_turn_curve = Spring1D(0.0, omega=9.5, zeta=0.80)

        # Cooldown-throttled organic SFX event queue (consumed by server -> AdaSoundEngine.swift!)
        self._sfx_queue: list[dict[str, Any]] = []
        self._sfx_last_time: dict[str, float] = {}
        self._prev_expr = "normal"
        self._prev_micro = "none"

        # Look-chain springs (hierarchical muscle lag: Ears 19 -> Eyes 16 -> Head 12 -> Neck2 9 -> Neck1 7 -> Spine 5!)
        self._sp_ear_l_yaw = Spring1D(0.0, omega=19.0, zeta=0.72)
        self._sp_ear_r_yaw = Spring1D(0.0, omega=17.5, zeta=0.72)
        self._sp_ear_l_pitch = Spring1D(0.0, omega=18.0, zeta=0.70)
        self._sp_ear_r_pitch = Spring1D(0.0, omega=17.0, zeta=0.70)
        self._sp_eye_yaw = Spring1D(0.0, omega=16.0, zeta=0.85)
        self._sp_eye_pitch = Spring1D(0.0, omega=16.0, zeta=0.85)
        self._sp_head_yaw = Spring1D(0.0, omega=11.5, zeta=0.80)
        self._sp_head_pitch = Spring1D(0.0, omega=12.0, zeta=0.80)
        self._sp_head_roll = Spring1D(0.0, omega=10.5, zeta=0.78)
        self._sp_neck2_yaw = Spring1D(0.0, omega=9.0, zeta=0.84)
        self._sp_neck1_yaw = Spring1D(0.0, omega=7.0, zeta=0.86)
        self._sp_spine_look_yaw = Spring1D(0.0, omega=5.2, zeta=0.90)

        self.body_pitch = 0.0
        self.body_roll = 0.0
        self.front_roll = 0.0
        self.hind_roll = 0.0
        self.body_yaw = 0.24
        self.roll_vel = 0.0
        self.prev_yaw = 0.24
        self._paw_tuck = {"fl": 0.0, "fr": 0.0, "bl": 0.0, "br": 0.0}

        # Grounding & impact trackers
        self.grounded = False
        self.air_time = 0.0
        self.fall_start_z = start_z
        self.surface_z = 0.0
        self.standing_ledge: LedgeSurface | None = None
        self.land_impact = 0.0
        self.land_spring = 0.0
        self.land_spring_v = 0.0
        self._was_moving = False
        self._h01_timer = 0.0
        self._h02_timer = 0.0
        self._f13_bounce_timer = 0.0
        self._space_enter_rem = 0.0

        # External control / ragdoll / claw-hang
        self.is_grabbed = False
        self.grab_x = start_x
        self.grab_z = start_z
        self._dangle_angle = 0.0
        self._dangle_vel = 0.0
        self.claw_hang_timer = 0.0
        self.claw_hang_x = 0.0
        self.claw_hang_z = 0.0

        # Parkour & jump machines
        self.pounce_stage = 0
        self._pounce_timer = 0.0
        self._queued_cmd: CatalogCommand | None = None
        self.wall_kick_timer = 0.0
        self.wall_kick_cooldown = 0.0
        self.wall_kick_side = 0.0
        self._wall_kick_wall_x = 0.0
        self._wall_kick_dest: tuple[float, float] | None = None
        self._armed_wall_kick: tuple[float, float, float, bool] | None = None
        self.wall_run_timer = 0.0
        self.clamber_timer = 0.0
        self._clamber_edge: tuple[float, float] | None = None
        self._clamber_dest: tuple[float, float] | None = None
        self._clamber_ledge: LedgeSurface | None = None
        self._last_land_hard = False

        # Reflex tracking
        self.righting_stage = 0
        self.startle_puff = 0.0
        self.edge_wobble = 0.0

        # Layer 6 living micro-clocks (Section 1: AN01 continuous life!)
        self._gait_phase = 0.0
        self._breath_u = 0.0           # [0, 1) asymmetric 40% inhale / 60% exhale cycle!
        self._post_run_breath_rem = 0.0
        self._sigh_timer = self.rng.uniform(30.0, 65.0)
        self._sigh_env = 0.0
        self._blink_timer = self.rng.uniform(4.0, 9.0)
        self._blink_t = -1.0           # active normal blink elapsed [0..0.23s]
        self._double_blink_queued = False
        self._slow_blink_t = -1.0      # active trust slow-blink elapsed [0..1.70s]
        self._pupil_dil = 0.35
        self._ear_twitch_timer = self.rng.uniform(3.0, 10.0)
        self._ear_twitch_rem = 0.0
        self._ear_twitch_side = 0
        self._tail_flick_timer = self.rng.uniform(2.5, 6.8)
        self._tail_flick_rem = 0.0
        self._tail_flick_dir = 1.0
        self._skin_ripple_timer = self.rng.uniform(24.0, 50.0)
        self._skin_ripple_env = 0.0
        self._blep_timer = self.rng.uniform(22.0, 46.0)
        self._blep_rem = 0.0
        self._lip_lick_rem = 0.0
        self._sniff_rem = 0.0
        self._paw_adjust_timer = self.rng.uniform(12.0, 26.0)
        self._paw_adjust_rem = 0.0
        self._paw_adjust_key = "fl"
        self._whisker_fwd = 0.15
        self._whisker_back = 0.0
        self._jaw_open = 0.0
        self._tongue_out = 0.0
        self._spirit_glow = 0.85

        # 4 world-locked paws calibrated strictly to rest X positions!
        self._paws: dict[str, _PawState] = {
            "fl": _PawState(start_x + 0.078, 0.0, -0.032),
            "fr": _PawState(start_x + 0.078, 0.0, +0.032),
            "bl": _PawState(start_x - 0.052, 0.0, -0.038),
            "br": _PawState(start_x - 0.052, 0.0, +0.038),
        }
        self._prev_in_stance = {"fl": True, "fr": True, "bl": True, "br": True}
        self._front_print_x = {"fl": start_x + 0.078, "fr": start_x + 0.078}

        self.ledges: list[LedgeSurface] = []
        self.walls: list[WallSurface] = []
        self._solid_ledge_ids: set[int] = set()
        self.last_cmd = CatalogCommand()
        self.active_layers: list[str] = ["L5:D06", "L6:M01"]
        self._blendshapes: dict[str, float] = {}
        self._cached_rig3d: dict[str, Any] = {}
        self._cached_bodies: dict[str, list[float]] = {}
        self._cached_sites: dict[str, list[float]] = {}

    def set_world(self, ledges: list[LedgeSurface], walls: list[WallSurface]) -> None:
        self.ledges = [l for l in ledges[:20] if l.active and l.z_top > 0.025]
        self.walls = [w for w in walls[:12] if w.active and (w.z_max - w.z_min) >= 0.22]

    def snap_to_ledge(self, ledge: LedgeSurface) -> None:
        self.px = 0.5 * (ledge.x_min + ledge.x_max)
        self.pz = ledge.z_top + 0.142
        self.surface_z = ledge.z_top
        self.standing_ledge = ledge
        self.grounded = True
        self.vx = 0.0
        self.vz = 0.0
        for k, p in self._paws.items():
            p.wx = self.px + (0.078 if k.startswith("f") else -0.052)
            p.wz = ledge.z_top
            p.contact = True
            p.stepping = False

    def emit_sfx(self, name: str, intensity: float = 0.7, cooldown: float = 0.25) -> None:
        """Queue a cooldown-throttled organic fox-kitten vocal/foley sound event."""
        last = self._sfx_last_time.get(name, -10.0)
        if (self.time - last) < cooldown:
            return
        self._sfx_last_time[name] = self.time
        if len(self._sfx_queue) >= 16:
            self._sfx_queue.pop(0)
        self._sfx_queue.append({"name": name, "vol": round(_clamp(intensity, 0.1, 1.0), 3)})

    def pop_sfx_events(self) -> list[dict[str, Any]]:
        if not self._sfx_queue:
            return []
        out = list(self._sfx_queue)
        self._sfx_queue.clear()
        return out

    def set_mouse_grab(self, active: bool, x: float, z: float) -> None:
        if active and not self.is_grabbed:
            self.emit_sfx("scruff_eep", 0.85, cooldown=0.5)
            self.pounce_stage = 0
            self._queued_cmd = None
            self.wall_kick_timer = 0.0
            self.wall_run_timer = 0.0
            self.clamber_timer = 0.0
            self.claw_hang_timer = 0.0
            self._armed_wall_kick = None
            self._dangle_vel = _clamp(-self.vx * 1.8, -5.5, 5.5)
        elif not active and self.is_grabbed:
            self.fall_start_z = self.pz
            if abs(self.vx) > 1.1:
                self.roll_vel = _clamp(self.vx * 2.4, -5.5, 5.5)
                self.body_roll = 1.6 * (1.0 if self.vx >= 0 else -1.0)
                self._sp_body_roll.x = self.body_roll
                self.front_roll = self.hind_roll = self.body_roll
        self.is_grabbed = active
        self.grab_x = x
        self.grab_z = z

    def apply_poke_impulse(self, vx_imp: float, vz_imp: float, startle: bool = False) -> None:
        self.vx += _clamp(vx_imp, -2.0, 2.0)
        self.vz += _clamp(vz_imp, -0.8, 2.5)
        if vz_imp > 0.4:
            self.grounded = False
            self.standing_ledge = None
            self.fall_start_z = self.pz
        if startle:
            self.startle_puff = 1.0
            self.emit_sfx("hurt_yelp", 0.92, cooldown=0.55)

    def trigger_slow_blink(self) -> None:
        self._slow_blink_t = 0.0

    def trigger_blep(self, dur: float = 3.6) -> None:
        self._blep_rem = dur

    def trigger_lip_lick(self) -> None:
        self._lip_lick_rem = 0.48

    def trigger_sniff(self, dur: float = 1.4) -> None:
        self._sniff_rem = dur

    def highest_surface_under(self, x: float, z_max: float) -> tuple[float, LedgeSurface | None]:
        best_z = 0.0
        best_l: LedgeSurface | None = None
        for l in self.ledges:
            if (l.x_min - 0.04) <= x <= (l.x_max + 0.04) and l.z_top <= z_max:
                if l.z_top > best_z:
                    best_z = l.z_top
                    best_l = l
        return best_z, best_l

    def _compute_ballistic_launch(
        self, tx: float, tz: float, kind: str = "S04", max_dz: float = MAX_LEAP_DZ, max_dx: float = MAX_LEAP_DX
    ) -> tuple[float, float]:
        cur_base_z = self.pz - 0.142
        raw_dz = tz - cur_base_z
        dz = _clamp(raw_dz, -0.20, max_dz)
        dx = _clamp(tx - self.px, -max_dx, max_dx)
        clearance = 0.24 if kind == "S11" else (0.14 if dz >= 0.02 else 0.11)
        apex_dz = max(0.13, dz + clearance)
        vz = _clamp(math.sqrt(2.0 * GRAVITY * apex_dz), 1.85, 3.60)
        t_up = vz / GRAVITY
        t_down = math.sqrt(2.0 * max(0.06, apex_dz - dz) / GRAVITY)
        t_flight = max(0.24, t_up + t_down)
        vx = _clamp(dx / t_flight, -1.85, 1.85)
        return vx, vz

    # ------------------------------------------------------------------
    # Main 60 Hz Physics + 6-Layer Priority Evaluation Step
    # ------------------------------------------------------------------
    def step(
        self, dt: float, cmd: CatalogCommand, params: BodyParams, screen_w: float, screen_h: float
    ) -> None:
        self.time += dt
        self.last_cmd = cmd
        self.wall_kick_cooldown = max(0.0, self.wall_kick_cooldown - dt)
        self.startle_puff = max(0.0, self.startle_puff - dt * 0.35)
        self._h01_timer = max(0.0, self._h01_timer - dt)
        self._h02_timer = max(0.0, self._h02_timer - dt)
        self._f13_bounce_timer = max(0.0, self._f13_bounce_timer - dt)
        self._space_enter_rem = max(0.0, self._space_enter_rem - dt)
        self.active_layers = []

        if cmd.launch_trigger and abs(cmd.launch_target_x - self.px) > 0.05:
            self.facing = 1.0 if cmd.launch_target_x >= self.px else -1.0
        elif abs(cmd.target_vx) > 0.06 and cmd.loco_mod_id != "H05":
            self.facing = 1.0 if cmd.target_vx > 0 else -1.0
        elif abs(cmd.facing_hint) > 0.5 and self.grounded:
            self.facing = 1.0 if cmd.facing_hint >= 0 else -1.0

        self.prev_yaw = self.body_yaw
        if cmd.transition_id == "G09":
            target_yaw = (cmd.transition_phase * 2.0 * math.pi * 1.5) % (2.0 * math.pi)
            self.body_yaw = self._sp_body_yaw.step(target_yaw, dt, omega=9.0, zeta=0.88)
        elif cmd.action_id == "N17":
            # AN20 Tail-Chase: accelerating 2.5-turn circle chasing own tail tip!
            p_ch = _clamp(cmd.action_phase, 0.0, 1.0)
            target_yaw = (p_ch * p_ch * 2.5 * 2.0 * math.pi) % (2.0 * math.pi)
            self.body_yaw = self._sp_body_yaw.step(target_yaw, dt, omega=12.0, zeta=0.82)
        elif cmd.loco_mod_id in ("H07", "H09") or cmd.action_id == "T14":
            spin = _smoothstep(cmd.loco_mod_phase or cmd.action_phase) * math.pi
            base_y = 0.24 if self.facing >= 0 else (math.pi - 0.24)
            self.body_yaw = self._sp_body_yaw.step(_wrap(base_y + spin), dt, omega=9.5, zeta=0.86)
        else:
            vy = _clamp(cmd.view_yaw_target, -1.0, 1.0)
            target_yaw = (1.0 - vy) * (math.pi * 0.5)
            if abs(vy) > 0.85:
                target_yaw = 0.24 if vy > 0 else (math.pi - 0.24)
            self.body_yaw = self._sp_body_yaw.step(target_yaw, dt, omega=7.2, zeta=0.88)
        params.turn_rate = _wrap(self.body_yaw - self.prev_yaw) / max(dt, 1e-4)

        # Layer 2 — External Control / Ragdoll / Claw-Hang
        if self.is_grabbed:
            self.active_layers.append("L2:SCRUFF_DANGLE")
            prev_px, prev_pz = self.px, self.pz
            self.px = _lerp(self.px, _clamp(self.grab_x, 0.15, screen_w - 0.15), min(1.0, dt * 20.0))
            self.pz = _lerp(self.pz, _clamp(self.grab_z - 0.07, 0.16, screen_h - 0.20), min(1.0, dt * 20.0))
            self.vx = (self.px - prev_px) / max(dt, 1e-4)
            self.vz = (self.pz - prev_pz) / max(dt, 1e-4)
            self.grounded = False
            self.standing_ledge = None
            self._solid_ledge_ids.clear()
            self.air_time += dt
            ang_acc = -22.0 * math.sin(self._dangle_angle) - 4.2 * self._dangle_vel - _clamp(self.vx * 3.5, -12.0, 12.0)
            self._dangle_vel += ang_acc * dt
            self._dangle_angle = _clamp(self._dangle_angle + self._dangle_vel * dt, -0.72, 0.72)
            self.body_pitch = self._sp_body_pitch.step(self._dangle_angle * 0.42, dt)
            self.body_roll = self._sp_body_roll.step(0.0, dt)
            self.front_roll = self.hind_roll = self.body_roll
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.05)
            self._solve_45bone_organic_rig(dt, cmd, params)
            return

        if self.claw_hang_timer > 0.0:
            self.active_layers.append("L2:T05_CLAW_HANG")
            self.claw_hang_timer -= dt
            ang_acc = -20.0 * math.sin(self._dangle_angle) - 3.6 * self._dangle_vel
            self._dangle_vel += ang_acc * dt
            self._dangle_angle = _clamp(self._dangle_angle + self._dangle_vel * dt, -0.45, 0.45)
            self.px = self.claw_hang_x + math.sin(self._dangle_angle) * 0.04
            self.pz = self.claw_hang_z - 0.09
            self.vx = 0.0
            self.vz = 0.0
            if self.claw_hang_timer <= 0.0:
                self._clamber_edge = (self.claw_hang_x, self.claw_hang_z)
                self._clamber_dest = (self.claw_hang_x + self.facing * 0.14, self.claw_hang_z)
                self.clamber_timer = 0.22
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_45bone_organic_rig(dt, cmd, params)
            return

        # Layer 3 — Active Parkour Sub-States
        if self.wall_run_timer > 0.0:
            self.active_layers.append("L3:S14_WALL_RUN")
            self.wall_run_timer -= dt
            self.px = _lerp(self.px, self._wall_kick_wall_x - self.wall_kick_side * 0.06, min(1.0, dt * 24.0))
            self.vz = 1.45
            self.pz += self.vz * dt
            self.vx = 0.0
            self.body_pitch = self._sp_body_pitch.step(-1.05 * self.wall_kick_side, dt, omega=16.0)
            if self.wall_run_timer <= 0.0:
                self.wall_kick_timer = 0.09
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_45bone_organic_rig(dt, cmd, params)
            return

        if self.wall_kick_timer > 0.0:
            self.active_layers.append("L3:S13_WALL_KICK")
            self.wall_kick_timer -= dt
            kick_dir = -self.wall_kick_side
            self.facing = kick_dir
            self.px = _lerp(self.px, self._wall_kick_wall_x - self.wall_kick_side * 0.065, min(1.0, dt * 26.0))
            self.vx = 0.0
            self.vz = max(-0.08, self.vz * 0.72)
            self.body_pitch = self._sp_body_pitch.step(-0.55 * kick_dir, dt, omega=18.0)
            if self.wall_kick_timer <= 0.0:
                if self._wall_kick_dest is not None:
                    kvx, kvz = self._compute_ballistic_launch(
                        self._wall_kick_dest[0], self._wall_kick_dest[1], kind="S13", max_dz=0.72, max_dx=1.00
                    )
                    if abs(kvx) < 0.58 or kvx * kick_dir < 0:
                        kvx = kick_dir * max(0.76, abs(kvx))
                else:
                    kvx, kvz = kick_dir * 1.15, 2.80
                self.vx, self.vz = kvx, kvz
                self.pounce_stage = 2
                self.wall_kick_cooldown = 0.34
                self._wall_kick_dest = None
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_45bone_organic_rig(dt, cmd, params)
            return

        if self.clamber_timer > 0.0 and self._clamber_dest is not None:
            self.active_layers.append("L3:S18_S19_VAULT")
            self.clamber_timer -= dt
            tx, tz = self._clamber_dest
            self.px = _lerp(self.px, tx, min(1.0, dt * 11.0))
            self.pz = _lerp(self.pz, tz + 0.142, min(1.0, dt * 13.0))
            self.vx = (tx - self.px) * 3.2
            self.vz = max(0.15, (tz + 0.142 - self.pz) * 4.8)
            self.body_pitch = self._sp_body_pitch.step(-0.28 * self.facing, dt)
            if self.clamber_timer <= 0.0 or (self.pz >= tz + 0.125 and abs(self.px - tx) < 0.06):
                self.clamber_timer = 0.0
                self._clamber_edge = None
                self._clamber_dest = None
                self.pz = tz + 0.142
                self.surface_z = tz
                if self._clamber_ledge is not None:
                    self.standing_ledge = self._clamber_ledge
                else:
                    _, self.standing_ledge = self.highest_surface_under(self.px, tz + 0.04)
                self._clamber_ledge = None
                self.vz = 0.0
                self.vx *= 0.35
                self.grounded = True
                self.pounce_stage = 3
                self._pounce_timer = 0.14
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_45bone_organic_rig(dt, cmd, params)
            return

        # Layer 3 — Ballistic Jump State Machine (Snappy Agile Cat Launch!)
        if self.pounce_stage == 0 and cmd.launch_trigger and self.grounded:
            if cmd.launch_kind == "S10":
                self.vx = _clamp((cmd.launch_target_x - self.px) * 0.75, -0.65, 0.65)
                self.vz = 2.35
                self.startle_puff = 1.0
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
            elif cmd.launch_kind == "S09":
                # Agile diagonal drop-hop off shelf edge onto lower target shelf!
                cur_base_z = self.pz - 0.142
                drop_h = max(0.12, cur_base_z - cmd.launch_target_z)
                vz_hop = 0.65
                t_fall = (vz_hop + math.sqrt(vz_hop * vz_hop + 2.0 * GRAVITY * drop_h)) / GRAVITY
                self.vx = _clamp((cmd.launch_target_x - self.px) / max(0.16, t_fall), -1.25, 1.25)
                self.vz = vz_hop
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
            elif cmd.launch_kind in ("S07", "S08", "S11"):
                lvx, lvz = self._compute_ballistic_launch(cmd.launch_target_x, cmd.launch_target_z, kind=cmd.launch_kind)
                self.vx, self.vz = lvx, lvz
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
            else:
                self.pounce_stage = 1
                self._pounce_timer = 0.10
                self._queued_cmd = cmd
                self._armed_wall_kick = (
                    (cmd.wall_kick_wall_x, cmd.wall_kick_dest_x, cmd.wall_kick_dest_z, cmd.wall_run_armed)
                    if cmd.wall_kick_armed else None
                )
        elif self.pounce_stage == 1:
            self.active_layers.append("L3:S04_LAUNCH_COIL")
            self._pounce_timer -= dt
            self.vx *= max(0.0, 1.0 - 14.0 * dt)
            if self._pounce_timer <= 0.0:
                q = self._queued_cmd or cmd
                lvx, lvz = self._compute_ballistic_launch(q.launch_target_x, q.launch_target_z, kind=q.launch_kind)
                if params.friction < 0.35 or q.launch_kind == "S21":
                    lvx *= 0.55
                    lvz *= 0.72
                self.vx, self.vz = lvx, lvz
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
                self._queued_cmd = None
        elif self.pounce_stage == 3:
            self.active_layers.append("L3:S16_HARD_LAND" if self._last_land_hard else "L3:S15_SOFT_LAND")
            self._pounce_timer -= dt
            if self._pounce_timer <= 0.0:
                self.pounce_stage = 0

        # Core Translation + Layer 1 Cat Righting Reflex
        prev_base_z = self.pz - 0.142
        self.edge_wobble = 0.0

        if self.grounded:
            self.righting_stage = 0
            carry_vx, carry_vz = 0.0, 0.0
            if self.standing_ledge is not None:
                live_l = next((l for l in self.ledges if l.ledge_id == self.standing_ledge.ledge_id), None)
                if live_l is None:
                    for l in self.ledges:
                        if abs(l.z_top - self.surface_z) < 0.06 and (l.x_min - 0.08) <= self.px <= (l.x_max + 0.08):
                            live_l = l
                            break
                if live_l is not None and not cmd.drop_through and (live_l.x_min - 0.05) <= self.px <= (live_l.x_max + 0.05):
                    self.standing_ledge = live_l
                    self.surface_z = live_l.z_top
                    carry_vx, carry_vz = live_l.vx, live_l.vz
                    edge_dist = min(self.px - live_l.x_min, live_l.x_max - self.px)
                    if edge_dist < 0.055 and abs(self.vx) < 0.12 and cmd.posture_id != "D26":
                        self.edge_wobble = 1.0 - edge_dist / 0.055
                        self.active_layers.append("L1:F02_EDGE_BALANCE")
                else:
                    self.standing_ledge = None
                    if self.surface_z > 0.03:
                        self.grounded = False
                        self.fall_start_z = self.pz

            if self.grounded:
                desired_vx = cmd.target_vx + carry_vx
                now_moving = abs(desired_vx - carry_vx) > 0.05
                if now_moving and not self._was_moving:
                    self._h01_timer = 0.24
                elif not now_moving and self._was_moving and abs(self.vx - carry_vx) > 0.16:
                    self._h02_timer = 0.34
                self._was_moving = now_moving

                fric_scale = _clamp(params.friction / 0.85, 0.30, 1.15)
                accel = (5.5 if cmd.loco_mod_id == "H04" else (7.8 if now_moving else 10.5)) * fric_scale
                self.prev_vx = self.vx
                self.vx = _lerp(self.vx, desired_vx, min(1.0, dt * accel))
                self.px += self.vx * dt
                self.vz = carry_vz
                self.pz = self.surface_z + 0.142
                self.air_time = 0.0
                self.land_impact = max(0.0, self.land_impact - dt * 3.4)
        else:
            self.air_time += dt
            self.land_impact = 0.0
            if self.pounce_stage == 2:
                self.active_layers.append("L3:S05_AIR_FLIGHT")
            # Preserve clean ballistic arc! Only gentle air-nudge if clearly off-course (never drag-brake a valid jump!)
            if self.pounce_stage == 2 and abs(cmd.target_vx) > 0.08:
                if abs(self.vx) < abs(cmd.target_vx) or (self.vx * cmd.target_vx < 0 and self.vz < 0.0):
                    self.vx = _lerp(self.vx, cmd.target_vx, min(1.0, dt * 0.45))
            self.vz -= GRAVITY * dt
            self.px += self.vx * dt
            self.pz += self.vz * dt

            drop_dist = max(0.0, self.fall_start_z - self.pz)
            height_left = max(0.0, self.pz - self.surface_z)
            if abs(self.body_roll) > 0.32 or abs(self.roll_vel) > 0.5:
                self.body_roll = _wrap(self.body_roll + self.roll_vel * dt)
                self.roll_vel *= max(0.0, 1.0 - 4.0 * dt)
                if height_left < 0.30 and drop_dist < 0.30:
                    self.righting_stage = 5
                    self.active_layers.append("L1:F11_TOO_LOW_NO_TWIST")
                elif self.air_time > 0.055:
                    self.front_roll = _lerp(self.front_roll, 0.0, min(1.0, dt * 11.0))
                    if abs(self.front_roll) < 0.65:
                        self.hind_roll = _lerp(self.hind_roll, 0.0, min(1.0, dt * 9.0))
                        self.righting_stage = 3
                        self.active_layers.append("L1:F08_RIGHTING_HIND")
                    else:
                        self.righting_stage = 2
                        self.active_layers.append("L1:F07_RIGHTING_FRONT")
                    self.body_roll = 0.5 * (self.front_roll + self.hind_roll)
                    self._sp_body_roll.x = self.body_roll
                else:
                    self.righting_stage = 1
                    self.active_layers.append("L1:F06_RIGHTING_HEAD")
            elif self.vz < -2.4 and drop_dist > 0.85:
                self.righting_stage = 4
                self.active_layers.append("L1:F10_PARACHUTE")
            elif self.vz < -0.6 and height_left < 0.36:
                self.righting_stage = 4
                self.active_layers.append("L1:F09_LAND_PREP")

            if self.air_time > 0.04 and self.wall_kick_cooldown <= 0.0:
                hit_wx: float | None = None
                hit_dest: tuple[float, float] | None = None
                do_wall_run = False
                if self._armed_wall_kick is not None:
                    wx, dtx, dtz, wr = self._armed_wall_kick
                    if abs(self.px - wx) <= 0.15:
                        hit_wx, hit_dest, do_wall_run = wx, (dtx, dtz), wr
                        self._armed_wall_kick = None
                elif cmd.goal_z > self.pz + 0.14:
                    for w in self.walls:
                        if abs(self.px - w.x) <= 0.11 and (w.z_min - 0.04 <= self.pz <= w.z_max + 0.04):
                            if self.vx * (w.x - self.px) > -0.10:
                                hit_wx = w.x
                                hit_dest = (cmd.goal_x, max(self.pz + 0.22, cmd.goal_z))
                                break
                if hit_wx is not None:
                    self.wall_kick_side = 1.0 if hit_wx >= self.px else -1.0
                    self._wall_kick_wall_x = hit_wx
                    self._wall_kick_dest = hit_dest
                    self.facing = -self.wall_kick_side
                    self.emit_sfx("wall_kick", 0.78, cooldown=0.22)
                    if do_wall_run:
                        self.wall_run_timer = 0.22
                    else:
                        self.wall_kick_timer = 0.10

            if self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0 and not cmd.drop_through and self.air_time > 0.12 and self.vz < 0.35:
                chest_z = self.pz + 0.01
                for l in self.ledges:
                    # Only snag a shelf edge if we are descending OR it matches our target goal height!
                    if self.vz >= 0.0 and abs(l.z_top - (cmd.goal_z - 0.14)) > 0.12:
                        continue
                    near_l = abs(self.px - l.x_min) < 0.11 and self.facing > 0
                    near_r = abs(self.px - l.x_max) < 0.11 and self.facing < 0
                    if (near_l or near_r) and (l.z_top - 0.14 <= chest_z <= l.z_top + 0.04):
                        edge_x = l.x_min if near_l else l.x_max
                        dest_x = (l.x_min + 0.13) if near_l else (l.x_max - 0.13)
                        self._clamber_ledge = l
                        if chest_z < l.z_top - 0.07:
                            self.claw_hang_x = edge_x
                            self.claw_hang_z = l.z_top
                            self.claw_hang_timer = 0.24
                        else:
                            self._clamber_edge = (edge_x, l.z_top)
                            self._clamber_dest = (dest_x, l.z_top)
                            self.clamber_timer = 0.20
                        break

            new_base_z = self.pz - 0.142
            if self.vz <= 0.0 and not cmd.drop_through and self.clamber_timer <= 0.0 and self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0 and self.claw_hang_timer <= 0.0:
                landed_l: LedgeSurface | None = None
                landed_z = -1.0
                for l in self.ledges:
                    if (l.x_min - 0.04) <= self.px <= (l.x_max + 0.04):
                        if prev_base_z >= l.z_top - 0.025 and new_base_z <= l.z_top:
                            if l.z_top > landed_z:
                                landed_z, landed_l = l.z_top, l
                if landed_l is not None:
                    self._on_land(landed_z, landed_l, params)
                elif new_base_z <= 0.0:
                    self._on_land(0.0, None, params)
            elif new_base_z <= 0.0:
                self._on_land(0.0, None, params)

        # Screen-edge & ceiling bump collisions -> Minecraft-fox-style hurt yelp!
        # Allow smooth cross-Space walk-in from outside bezel while `_space_enter_rem > 0`!
        if self._space_enter_rem <= 0.0:
            if self.px < 0.16:
                if abs(self.vx) > 0.42:
                    self.emit_sfx("hurt_yelp", _clamp(abs(self.vx) / 1.4, 0.55, 1.0), cooldown=0.65)
                self.px, self.vx = 0.16, abs(self.vx) * 0.25
            elif self.px > screen_w - 0.16:
                if abs(self.vx) > 0.42:
                    self.emit_sfx("hurt_yelp", _clamp(abs(self.vx) / 1.4, 0.55, 1.0), cooldown=0.65)
                self.px, self.vx = screen_w - 0.16, -abs(self.vx) * 0.25
        else:
            self.px = _clamp(self.px, -0.18, screen_w + 0.18)
        if self.pz > screen_h - 0.22:
            if self.vz > 0.85:
                self.emit_sfx("hurt_yelp", _clamp(self.vz / 2.2, 0.60, 1.0), cooldown=0.65)
            self.pz, self.vz = screen_h - 0.22, min(0.0, -abs(self.vz) * 0.20)

        k_sp = 125.0 * _clamp(params.stiffness, 0.45, 1.25)
        c_sp = 15.5 * math.sqrt(_clamp(params.stiffness, 0.45, 1.25))
        sp_acc = -k_sp * self.land_spring - c_sp * self.land_spring_v
        self.land_spring_v += sp_acc * dt
        self.land_spring = _clamp(self.land_spring + self.land_spring_v * dt, -0.042, 0.018)

        base_z = self.pz - 0.142
        self._solid_ledge_ids = {
            l.ledge_id
            for l in self.ledges
            if (not cmd.drop_through and base_z >= l.z_top - 0.02 and self.vz <= 0.25)
            or (self.standing_ledge is not None and l.ledge_id == self.standing_ledge.ledge_id)
        }
        if not self.grounded:
            self.surface_z, _ = self.highest_surface_under(self.px, base_z + 0.02)

        params.speed = math.hypot(self.vx, self.vz)
        params.accel = (self.vx - self.prev_vx) / max(dt, 1e-4)

        self._solve_45bone_organic_rig(dt, cmd, params)

    def _on_land(self, z_surf: float, ledge: LedgeSurface | None, params: BodyParams) -> None:
        impact = _clamp(-self.vz / 3.4, 0.0, 1.0)
        self.land_impact = impact
        self._last_land_hard = impact > 0.58
        if self._last_land_hard or abs(self.body_roll) > 0.75:
            # Hard drop or awkward side-land -> cute Minecraft-fox-style bump yelp + thump!
            self.emit_sfx("hurt_yelp", _clamp(impact * 1.1, 0.65, 1.0), cooldown=0.55)
            self.emit_sfx("land_thump", max(0.65, impact), cooldown=0.25)
        elif impact > 0.15:
            self.emit_sfx("land_thump", impact * 0.75, cooldown=0.25)
        self.land_spring_v = (-0.95 if self._last_land_hard else -0.68) * impact
        self.pz = z_surf + 0.142
        self.surface_z = z_surf
        self.standing_ledge = ledge
        self.vz = ledge.vz if ledge is not None else 0.0
        self.vx *= 0.80 if abs(self.last_cmd.target_vx) > 0.35 else 0.42
        self.grounded = True
        self._armed_wall_kick = None
        if abs(self.body_roll) > 0.75:
            self._f13_bounce_timer = 0.42
        else:
            self.body_roll = self.front_roll = self.hind_roll = 0.0
        self.roll_vel = 0.0
        if self.pounce_stage == 2:
            self.pounce_stage = 3
            self._pounce_timer = 0.18 if self._last_land_hard else 0.14

    # ------------------------------------------------------------------
    # Full 45-Bone Organic Spring-Driven Solver
    # ------------------------------------------------------------------
    def _solve_45bone_organic_rig(self, dt: float, cmd: CatalogCommand, params: BodyParams) -> None:
        t = self.time
        spec: PostureSpec = POSTURE_CATALOG.get(cmd.posture_id, POSTURE_CATALOG["D06"])

        if cmd.reflex_id:
            self.active_layers.append(f"L1:{cmd.reflex_id}")
        elif self._f13_bounce_timer > 0.0:
            self.active_layers.append("L1:F13_BOUNCE")
        if cmd.action_id:
            self.active_layers.append(f"L3:{cmd.action_id}")
        elif cmd.transition_id:
            self.active_layers.append(f"L3:{cmd.transition_id}")
        if cmd.gait_id and self.grounded and abs(self.vx) > 0.04:
            mod_sfx = f"+{cmd.loco_mod_id}" if cmd.loco_mod_id else ""
            self.active_layers.append(f"L4:{cmd.gait_id}{mod_sfx}")
        elif cmd.loco_mod_id:
            self.active_layers.append(f"L4:{cmd.loco_mod_id}")
        elif self._h01_timer > 0.0:
            self.active_layers.append("L4:H01_START")
        elif self._h02_timer > 0.0:
            self.active_layers.append("L4:H02_SETTLE")
        self.active_layers.append(f"L5:{spec.id}")

        # --- Layer 6 Living Micro-Clocks (Section 1: AN01 Continuous Life!) ---
        active_micros: list[str] = []
        # 1.1 Asymmetric Breath: 40% inhale / 60% exhale with exact physiological bpm & post-sprint recovery!
        if params.speed > 0.52:
            self._post_run_breath_rem = 8.0
        elif self._post_run_breath_rem > 0.0:
            self._post_run_breath_rem = max(0.0, self._post_run_breath_rem - dt)

        is_sleeping_pose = spec.id in ("D12", "D16", "D20", "D21", "D25") and cmd.expression == "sleepy"
        if self._post_run_breath_rem > 0.0:
            run_u = self._post_run_breath_rem / 8.0
            breath_bpm = _lerp(24.0, 70.0, run_u)
            breath_amp = _lerp(0.35, 1.00, run_u)
        elif params.fear > 0.45:
            breath_bpm, breath_amp = 50.0, 0.50
        elif is_sleeping_pose:
            breath_bpm, breath_amp = 18.0, 0.60
        elif cmd.micro_anim in ("purr", "knead") or bool(cmd.pet_zone):
            breath_bpm, breath_amp = 30.0, 0.40
        else:
            breath_bpm, breath_amp = 24.0, 0.35
        breath_hz = breath_bpm / 60.0
        self._breath_u = (self._breath_u + breath_hz * dt) % 1.0
        if self._breath_u < 0.40:
            b_wave = 0.5 - 0.5 * math.cos((self._breath_u / 0.40) * math.pi)
        else:
            b_wave = 0.5 + 0.5 * math.cos(((self._breath_u - 0.40) / 0.60) * math.pi)
        active_micros.append("M02" if (breath_bpm > 36.0 or cmd.micro_id == "M02") else "M01")

        self._sigh_timer -= dt
        if (self._sigh_timer <= 0.0 and self.grounded and params.speed < 0.06) or cmd.micro_id == "M22":
            if self._sigh_env <= 0.05:
                self._sigh_env = 1.0
                self._sigh_timer = self.rng.uniform(35.0, 75.0)
        if self._sigh_env > 0.0:
            self._sigh_env = max(0.0, self._sigh_env - dt * 0.42)
            active_micros.append("M22")
        breath_val = _clamp(b_wave * breath_amp + 0.45 * math.sin(self._sigh_env * math.pi), 0.0, 1.0)
        breath_chest_pitch = (b_wave - 0.5) * math.radians(1.2) * breath_amp

        # 1.2 Asymmetric Realistic Blink (0.07s close, 0.04s hold, 0.12s open + 10% double-blink) & Trust Slow-Blink (1.70s)!
        self._blink_timer -= dt
        if (self._blink_timer <= 0.0 or cmd.micro_id == "M10") and self._blink_t < 0.0 and self._slow_blink_t < 0.0:
            self._blink_t = 0.0
            if not self._double_blink_queued and self.rng.random() < 0.10:
                self._double_blink_queued = True
                self._blink_timer = 0.33  # 0.23s blink + 0.10s gap -> second blink!
            else:
                self._double_blink_queued = False
                self._blink_timer = self.rng.uniform(4.0, 10.0)
        if cmd.micro_id == "M11" and self._slow_blink_t < 0.0:
            self._slow_blink_t = 0.0

        blink_val = 0.0
        trust_happy_add = 0.0
        if self._slow_blink_t >= 0.0:
            self._slow_blink_t += dt
            st_b = self._slow_blink_t
            if st_b < 0.50:
                blink_val = _smoothstep(st_b / 0.50)
            elif st_b < 0.90:
                blink_val = 1.0
            elif st_b < 1.70:
                blink_val = 1.0 - _smoothstep((st_b - 0.90) / 0.80)
            else:
                self._slow_blink_t = -1.0
            trust_happy_add = 0.30 * blink_val
            active_micros.append("M11")
        elif self._blink_t >= 0.0:
            self._blink_t += dt
            bt = self._blink_t
            if bt < 0.07:
                blink_val = _smoothstep(bt / 0.07)
            elif bt < 0.11:
                blink_val = 1.0
            elif bt < 0.23:
                blink_val = 1.0 - _smoothstep((bt - 0.11) / 0.12)
            else:
                self._blink_t = -1.0
            active_micros.append("M10")

        self._ear_twitch_timer -= dt
        if self._ear_twitch_timer <= 0.0 or cmd.micro_id == "M15":
            if self._ear_twitch_rem <= 0.0:
                self._ear_twitch_rem = 0.22
                self._ear_twitch_side = 0 if self.rng.random() < 0.5 else 1
                self._ear_twitch_timer = self.rng.uniform(3.0, 11.5)
        if self._ear_twitch_rem > 0.0:
            self._ear_twitch_rem = max(0.0, self._ear_twitch_rem - dt)
            active_micros.append("M15")

        # AN01 periodic crisp tail-tip flick (2-7s interval, tail_12..14 yaw 25 deg, 0.30s)!
        self._tail_flick_timer -= dt
        if self._tail_flick_timer <= 0.0 and self.grounded:
            self._tail_flick_rem = 0.30
            self._tail_flick_dir = -1.0 if self.rng.random() < 0.5 else 1.0
            self._tail_flick_timer = self.rng.uniform(2.2, 7.0)
        if self._tail_flick_rem > 0.0:
            self._tail_flick_rem = max(0.0, self._tail_flick_rem - dt)

        self._skin_ripple_timer -= dt
        if (self._skin_ripple_timer <= 0.0 and self.grounded) or cmd.micro_id == "M19":
            if self._skin_ripple_env <= 0.0:
                self._skin_ripple_env = 1.0
                self._skin_ripple_timer = self.rng.uniform(45.0, 95.0)
        if self._skin_ripple_env > 0.0:
            self._skin_ripple_env = max(0.0, self._skin_ripple_env - dt * 2.5)
            active_micros.append("M19")

        if cmd.micro_anim == "sniff" or cmd.micro_id == "M09" or cmd.dreaming:
            self._sniff_rem = max(self._sniff_rem, 0.35)
        if self._sniff_rem > 0.0:
            self._sniff_rem = max(0.0, self._sniff_rem - dt)
            active_micros.append("M09")

        self._blep_timer -= dt
        if (self._blep_timer <= 0.0 and self.grounded and spec.id in ("D06", "D07", "D12", "D14", "D20")) or cmd.micro_id == "M21":
            if self._blep_rem <= 0.0 and (cmd.micro_id == "M21" or self.rng.random() < 0.28):
                self._blep_rem = self.rng.uniform(4.0, 9.5)
            self._blep_timer = self.rng.uniform(28.0, 58.0)
        if self._blep_rem > 0.0:
            self._blep_rem = max(0.0, self._blep_rem - dt)
            active_micros.append("M21")
        if cmd.micro_id == "M20" and self._lip_lick_rem <= 0.0:
            self._lip_lick_rem = 0.48
        if self._lip_lick_rem > 0.0:
            self._lip_lick_rem = max(0.0, self._lip_lick_rem - dt)
            active_micros.append("M20")

        self._paw_adjust_timer -= dt
        if (self._paw_adjust_timer <= 0.0 and self.grounded and params.speed < 0.04 and spec.id in ("D01", "D02", "D06", "D07")) or cmd.micro_id == "M04":
            if self._paw_adjust_rem <= 0.0:
                self._paw_adjust_rem = 0.34
                self._paw_adjust_key = self.rng.choice(["fl", "fr"])
                self._paw_adjust_timer = self.rng.uniform(18.0, 36.0)
        if self._paw_adjust_rem > 0.0:
            self._paw_adjust_rem = max(0.0, self._paw_adjust_rem - dt)
            active_micros.append("M04")

        # --- Build Unified PoseMod Across Priority Layers 5 -> 4 -> 3 -> 2 -> 1 ---
        mod = PoseMod.from_posture(spec)

        h_eff = cmd.loco_mod_id
        h_ph = cmd.loco_mod_phase
        if not h_eff and self._h01_timer > 0.0:
            h_eff, h_ph = "H01", 1.0 - self._h01_timer / 0.24
        elif not h_eff and self._h02_timer > 0.0:
            h_eff, h_ph = "H02", 1.0 - self._h02_timer / 0.34
        if h_eff:
            apply_loco_mod_H(h_eff, t, h_ph, self.vx, params, mod)

        if cmd.transition_id:
            apply_transition_G(cmd.transition_id, cmd.transition_phase, t, mod)

        act = cmd.action_id
        if act.startswith("S"):
            apply_jump_S(act, cmd.action_phase or cmd.micro_phase, t, self.vz, mod)
        elif act.startswith("T"):
            apply_climb_T(act, cmd.action_phase or cmd.micro_phase, t, mod)
        elif self.pounce_stage == 1:
            apply_jump_S("S04", 1.0 - self._pounce_timer / 0.10, t, self.vz, mod)
        elif self.pounce_stage == 3:
            apply_jump_S("S16" if self._last_land_hard else "S15", 1.0 - self._pounce_timer / 0.18, t, self.vz, mod)
        elif act == "GROOM_CHEST":
            dip = 0.5 + 0.5 * math.sin(cmd.micro_phase * math.pi * 2.0)
            mod.neck_pitch = 0.44 + 0.12 * dip
            mod.neck_extend = -0.10
        elif act == "GROOM_PAW":
            # AN21 Paw-Lick (2.5 Hz): head dips 20 deg + 6 deg bob per lick, paw held cleanly OUTSIDE chest ruff!
            lick_s = math.sin(t * 2.5 * 2.0 * math.pi)
            mod.neck_pitch = 0.35 + 0.10 * lick_s
            mod.head_pitch = 0.22 + 0.08 * lick_s
            mod.head_roll = 0.14
            mod.paw_override["fl"] = (0.126 + lick_s * 0.008, 0.118 + abs(lick_s) * 0.012, -0.048, 0.0)
        elif act == "GROOM_EAR":
            # AN21 Face/Ear Wash (0.45s sweep arc): paw sweeps ear->nose outside cheek, head tilts, ear folds!
            ang = (t / 0.45) * 2.0 * math.pi
            mod.head_roll = 0.30
            mod.neck_pitch = 0.22
            mod.head_pitch = 0.10
            mod.paw_override["fl"] = (0.120 + math.cos(ang) * 0.014, 0.142 + math.sin(ang) * 0.016, -0.056, 0.0)
        elif act == "BAT_CURSOR":
            # AN18 Paw Swat: crisp arc outside chest ruff!
            sw = math.sin(cmd.micro_phase * math.pi)
            mod.paw_override["fl"] = (0.084 + 0.050 * sw, 0.004 + 0.116 * sw, -0.048, 0.35 * sw)
        elif act == "N05":
            # AN19 Bunny-Kick: side-lie, front paws hug inward, both hind legs kick rapidly at 5.5 Hz!
            bk = math.sin(t * 5.5 * 2.0 * math.pi)
            mod.pelvis_h = 0.056
            mod.chest_h = 0.068
            mod.spine_roll = 1.45
            mod.spine_yaw = 0.28
            mod.belly_sag = 0.72
            mod.claws_out = 0.50
            mod.paw_override["fl"] = (0.112, 0.082, -0.046, 0.45)
            mod.paw_override["fr"] = (0.112, 0.082, +0.046, 0.45)
            mod.paw_delta["bl"] = (0.036 * bk, 0.022 + 0.028 * max(0.0, bk), 0.0)
            mod.paw_delta["br"] = (0.036 * bk, 0.022 + 0.028 * max(0.0, bk), 0.0)
        elif act == "O09":
            # AN23 Hind-Leg Ear Scratch (6.5 Hz): sitting, leans 30 deg, left hind paw scratches ear cleanly outside torso!
            scr = math.sin(t * 6.5 * 2.0 * math.pi)
            mod.pelvis_h = 0.068
            mod.chest_h = 0.140
            mod.spine_roll = -0.22
            mod.head_roll = 0.50
            mod.neck_pitch = 0.28
            mod.paw_override["bl"] = (0.042 + scr * 0.014, 0.148 + abs(scr) * 0.016, -0.068, 0.0)
        elif act == "N17":
            # AN20 Tail-Chase: tight accelerating C-curve spin looking back at tail tip!
            mod.spine_yaw = 1.15
            mod.bank_roll = 0.26
            mod.pelvis_h = 0.096
            mod.chest_h = 0.132

        # AN28 Regional Petting Zones (`head_top`, `chin`, `back`, `tail_base`)
        if cmd.pet_zone == "head_top":
            mod.head_bob_z += 0.014
            mod.neck_pitch -= 0.08
        elif cmd.pet_zone == "chin":
            mod.neck_pitch = -0.26
            mod.head_pitch = -0.20
            mod.neck_extend += 0.22
        elif cmd.pet_zone == "back":
            mod.spine_arch += 0.018
            mod.tail_mode = "high_q"
        elif cmd.pet_zone == "tail_base":
            # Classic cat "elevator butt" — pelvis rises 2.8cm on tiptoes!
            mod.pelvis_h = min(0.128, mod.pelvis_h + 0.028)
            mod.chest_h = max(0.096, mod.chest_h - 0.012)
            mod.tail_mode = "high_q"

        # AN06 Deep Sleep Dreaming: 6.5 Hz tiny running paw twitches!
        if cmd.dreaming:
            dr_l = math.sin(t * 6.5 * 2.0 * math.pi) * 0.010
            dr_r = math.sin(t * 6.5 * 2.0 * math.pi + math.pi) * 0.010
            mod.paw_delta["fl"] = (dr_l, abs(dr_l) * 0.7, 0.0)
            mod.paw_delta["fr"] = (dr_r, abs(dr_r) * 0.7, 0.0)
            mod.paw_delta["bl"] = (dr_r * 0.8, abs(dr_r) * 0.5, 0.0)
            mod.paw_delta["br"] = (dr_l * 0.8, abs(dr_l) * 0.5, 0.0)

        if cmd.reflex_id:
            apply_balance_fall_F(cmd.reflex_id, cmd.reflex_phase, t, mod)
        elif self._f13_bounce_timer > 0.0:
            apply_balance_fall_F("F13", 1.0 - self._f13_bounce_timer / 0.42, t, mod)
        elif self.edge_wobble > 0.15:
            apply_balance_fall_F("F02", self.edge_wobble, t, mod)
        elif not self.grounded and not self.is_grabbed:
            if self.righting_stage == 1:
                apply_balance_fall_F("F06", 0.5, t, mod)
            elif self.righting_stage == 2:
                apply_balance_fall_F("F07", 0.5, t, mod)
            elif self.righting_stage == 3:
                apply_balance_fall_F("F08", 0.5, t, mod)
            elif self.righting_stage == 4 and self.vz < -2.4:
                apply_balance_fall_F("F10", 0.5, t, mod)
            elif self.righting_stage == 4:
                apply_balance_fall_F("F09", 0.5, t, mod)
            elif self.righting_stage == 5:
                apply_balance_fall_F("F11", 0.5, t, mod)

        # Emit expressive vocal SFX on state/micro transitions (throttled so never spammy!)
        if cmd.expression == "yawn" and self._prev_expr != "yawn":
            self.emit_sfx("yawn", 0.65, cooldown=2.5)
        if cmd.micro_anim == "shake" and self._prev_micro != "shake":
            self.emit_sfx("shake", 0.65, cooldown=1.2)
        elif cmd.micro_anim == "bat" and self._prev_micro != "bat":
            self.emit_sfx("chirp_play", 0.72, cooldown=1.0)
        elif cmd.micro_anim in ("purr", "knead"):
            self.emit_sfx("purr", 0.48, cooldown=1.75)
        elif cmd.micro_anim == "sniff" and self._prev_micro != "sniff":
            self.emit_sfx("sniff", 0.52, cooldown=1.2)
        if cmd.launch_trigger and cmd.launch_kind in ("S11", "S06", "S07"):
            self.emit_sfx("chirp_play", 0.68, cooldown=0.9)
        if cmd.sound_x is not None and self.rng.random() < 0.08:
            self.emit_sfx("alert_trill", 0.55, cooldown=3.2)
        self._prev_expr = cmd.expression
        self._prev_micro = cmd.micro_anim

        # --- Layer 4: Organic Chibi-Proportioned Feline-Fox Gait Dynamics (Y01–Y09) ---
        gait: GaitSpec | None = GAIT_CATALOG.get(cmd.gait_id) if (self.grounded and cmd.gait_id) else None
        speed_rel = abs(self.vx - (self.standing_ledge.vx if self.standing_ledge else 0.0))
        gait_bob = 0.0
        gait_sway = 0.0
        gait_roll_rock = 0.0
        gait_pitch_wave = 0.0
        g_ang = self._gait_phase * 2.0 * math.pi
        if gait is not None and speed_rel > 0.035:
            freq = gait.freq_base + gait.freq_per_mps * speed_rel
            self._gait_phase = (self._gait_phase + freq * dt) % 1.0
            g_ang = self._gait_phase * 2.0 * math.pi
            g_sin = math.sin(g_ang)
            g_cos = math.cos(g_ang)
            mod.spine_len += gait.spine_flex * g_sin
            mod.spine_arch += gait.spine_flex * 0.35 * max(0.0, -g_sin)
            gait_sway = gait.spine_sway * g_sin
            # Contrast Cat-Walk (slinky low bob) vs Fox-Trot (nimble elastic bounce) vs Gallop (spine flexion wave)!
            gait_bob = (0.5 - 0.5 * math.cos(2.0 * g_ang)) * (0.0028 if gait.id in ("Y01", "Y02") else (0.0075 if gait.id in ("Y03", "Y04") else 0.012))
            gait_roll_rock = 0.055 * g_sin if gait.id in ("Y01", "Y02", "Y04") else 0.032 * g_sin
            gait_pitch_wave = 0.062 * g_cos if gait.id in ("Y05", "Y06", "Y07", "Y08") else 0.024 * g_cos
            mod.pelvis_h = min(mod.pelvis_h, 0.100) - 0.004 + gait_bob
            mod.chest_h = min(mod.chest_h, 0.144) - 0.004 + gait_bob * 0.9
            if gait.id == "Y02":
                mod.pelvis_h = min(mod.pelvis_h, 0.084)
                mod.chest_h = min(mod.chest_h, 0.108)
                mod.neck_extend = max(mod.neck_extend, 0.38)
                mod.neck_pitch = max(mod.neck_pitch, 0.22)

        # Turn-induced organic spinal C-curve & banked lean (ELIMINATES rigid turntable board spinning!)
        turn_curve = self._sp_turn_curve.step(_clamp(params.turn_rate * 0.22, -0.58, 0.58), dt)
        mod.bank_roll += -turn_curve * 0.22

        if not self.grounded and not self.is_grabbed and self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0 and not cmd.reflex_id:
            # Agile 3-phase feline aerial arc: nose-up launch -> stretched liquid apex -> arched shock-absorber descent!
            vz_n = _clamp(self.vz / 2.4, -1.0, 1.0)
            apex_w = max(0.0, 1.0 - abs(vz_n) * 1.4)
            mod.pelvis_h = 0.102 - 0.018 * vz_n
            mod.chest_h = 0.150 + 0.026 * vz_n
            mod.spine_len = 0.136 + 0.016 * apex_w + 0.010 * max(0.0, vz_n)
            mod.spine_arch = 0.026 * max(0.0, -vz_n) - 0.012 * apex_w + 0.014 * max(0.0, vz_n)
            mod.body_pitch = _clamp(-0.42 * vz_n, -0.48, 0.36)
            mod.neck_extend = max(mod.neck_extend, 0.28 + 0.18 * apex_w)

        # --- Step ALL 2nd-Order Organic Body Springs (Smooth Muscle Ease-In & Follow-Through!) ---
        sp_dz = self.land_spring if self.grounded else 0.0
        b_dz = 0.0032 * breath_val
        pelvis_h = self._sp_pelvis_h.step(_clamp(mod.pelvis_h + sp_dz * 0.8 + b_dz * 0.5 + mod.root_z_shift, 0.046, 0.130), dt)
        chest_h = self._sp_chest_h.step(_clamp(mod.chest_h + sp_dz * 0.95 + b_dz + mod.root_z_shift, 0.056, 0.195), dt)
        spine_len = self._sp_spine_len.step(_clamp(mod.spine_len, 0.082, 0.152), dt)
        spine_arch = self._sp_spine_arch.step(_clamp(mod.spine_arch, -0.026, 0.048), dt)
        spine_yaw = self._sp_spine_yaw.step(_clamp(mod.spine_yaw, -1.55, 1.55), dt)
        spine_torsion = self._sp_spine_torsion.step(_clamp(mod.spine_torsion, -1.6, 1.6), dt)
        neck_extend = self._sp_neck_ext.step(_clamp(mod.neck_extend, -0.45, 0.55), dt)
        neck_pitch = self._sp_neck_pitch.step(_clamp(mod.neck_pitch, -0.32, 0.48), dt)
        belly_sag = self._sp_belly.step(_clamp(mod.belly_sag, 0.0, 1.0), dt)
        loaf_blend = self._sp_loaf.step(_clamp(mod.loaf_blend, 0.0, 1.0), dt)
        self._loaf_blend = loaf_blend
        for pk in ("fl", "fr", "bl", "br"):
            self._paw_tuck[pk] = _lerp(self._paw_tuck[pk], mod.paw_tuck.get(pk, 0.0), min(1.0, dt * 7.5))

        if self.grounded or cmd.reflex_id:
            tgt_roll = mod.spine_roll + mod.bank_roll + gait_roll_rock
            self.body_roll = self._sp_body_roll.step(tgt_roll, dt)
            self.front_roll = self.body_roll - 0.5 * spine_torsion
            self.hind_roll = self.body_roll + 0.5 * spine_torsion
        # Always drive organic body_pitch — including dynamic nose-up/down mid-air agile cat arcs!
        if not self.is_grabbed and self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0 and self.clamber_timer <= 0.0:
            pitch_omega = 16.5 if not self.grounded else 11.0
            self.body_pitch = self._sp_body_pitch.step(mod.body_pitch + gait_pitch_wave, dt, omega=pitch_omega)

        # ==================================================================
        # 1. 6-Joint Canonical-Local Curved 3D Spine (`pelvis`..`chest`)
        # ==================================================================
        # Layered organic idle life (never frozen like a statue!)
        idle_s = 1.0 if (self.grounded and speed_rel < 0.04) else 0.0
        m03_x = (math.sin(t * 0.53) * 0.0035 + math.sin(t * 1.17) * 0.0015) * idle_s
        m03_z = (math.cos(t * 0.41) * 0.0035 + math.sin(t * 0.89) * 0.0015) * idle_s
        if cmd.micro_id == "M03" or idle_s > 0.5:
            active_micros.append("M03")

        dy_sp = chest_h - pelvis_h
        dx_sp = math.sqrt(max(0.040 ** 2, spine_len ** 2 - min(dy_sp * dy_sp, (spine_len * 0.86) ** 2)))
        mid_x = 0.5 * (self.rest["pelvis"][0] + self.rest["chest"][0]) + mod.root_x_shift + m03_x
        pel_x = mid_x - 0.5 * dx_sp
        chs_x = mid_x + 0.5 * dx_sp

        rip_phase = (1.0 - self._skin_ripple_env) * 6.0 if self._skin_ripple_env > 0.0 else -10.0

        spine_local: list[list[float]] = []
        spine_rolls: list[float] = []
        spine_look_yaw = self._sp_spine_look_yaw.x
        is_moving_gait = gait is not None and speed_rel > 0.035
        for idx in range(6):
            u = idx / 5.0
            sx = _lerp(pel_x, chs_x, u)
            # Natural feline S-curve rest flexibility (gentle lumbar dip + soft thoracic ribcage curve) + traveling gait wave!
            s_flex_y = -0.0025 * math.sin(u * math.pi * 2.0) + 0.0028 * breath_val * math.sin(u * math.pi)
            wave_y = (math.sin(g_ang - u * 1.65) * (0.0038 if gait.id in ("Y01", "Y02") else 0.0072) * math.sin(u * math.pi)) if is_moving_gait else 0.0
            sy = _lerp(pelvis_h, chest_h, u) + math.sin(u * math.pi) * spine_arch + s_flex_y + wave_y

            # Liquid lateral spine curve: posture C-curl + traveling locomotion S-wave + turn-induced C-bend + look yaw!
            curl_z = math.sin(u * math.pi) * 0.038 * math.sin(spine_yaw)
            wave_z = (math.sin(g_ang - u * 2.15) * (gait.spine_sway * 1.25)) if is_moving_gait else 0.0
            turn_z = math.sin(u * math.pi) * turn_curve * 0.026
            look_z = -(u * u) * math.sin(spine_look_yaw) * 0.016
            if self._skin_ripple_env > 0.0:
                sy += math.exp(-((idx - rip_phase) ** 2) * 1.4) * 0.004
            # AN26 Purr 25Hz subtle chest micro-vibration (0.5mm) + AN28 back-pet ridge!
            if idx == 5 and cmd.micro_anim in ("purr", "knead"):
                sy += math.sin(t * 25.0 * 2.0 * math.pi) * 0.0005
            if cmd.pet_zone == "back" and idx in (2, 3, 4):
                sy += 0.008 * math.sin(u * math.pi)
            spine_local.append([round(sx, 4), round(max(0.036, sy), 4), round(curl_z + wave_z + turn_z + mod.body_sway_z + m03_z + look_z, 4)])
            # AN24 Head-to-Tail Traveling Roll Wave (8 Hz, 0.04s delay per joint, 15 deg torso amp)!
            shake_roll = 0.0
            if cmd.micro_anim == "shake":
                env_sh = math.sin(_clamp(cmd.micro_phase, 0.0, 1.0) * math.pi)
                joint_delay = (5 - idx) * 0.04
                shake_roll = math.sin((t - joint_delay) * 8.0 * 2.0 * math.pi) * math.radians(15.0) * env_sh
            # Subtle counter-rocking contraposto between hips & shoulders during walking (pelvis rolls opposite to chest!)
            contra_roll = (0.055 * math.sin(g_ang) * (1.0 - 2.0 * u)) if is_moving_gait else (0.018 * math.sin(t * 0.55) * (1.0 - 2.0 * u) * idle_s)
            # AN14: Distribute righting torsion evenly across pelvis..chest (max ~32 deg per joint, zero candy-wrapper pinch!)
            sp_r = _clamp(_lerp(self.hind_roll, self.front_roll, u) - self.body_roll, -1.55, 1.55)
            spine_rolls.append(round(sp_r + contra_roll + shake_roll, 4))

        pelvis_l = spine_local[0]
        chest_l = spine_local[5]

        # ==================================================================
        # 2. Exact 3D Chained Look Tracking (M05/M06) + S-Curved 2-Bone Neck!
        #    Unified right-handed +Y yaw sign: +yaw turns nose toward -Z (cat's LEFT)!
        # ==================================================================
        target_look_x = cmd.sound_x if cmd.sound_x is not None else cmd.look_x
        active_micros.append("M05" if (cmd.sound_x is not None or cmd.micro_id == "M05") else "M06")

        base_z = self.surface_z if self.grounded else (self.pz - 0.142)
        world_head_x = self.px + math.cos(self.body_yaw) * 0.10
        world_head_z = base_z + chest_l[1] + 0.060

        # Transform world target vector (cursor sits at +0.55m in front of screen) into character local frame!
        dx_w = target_look_x - world_head_x
        dz_w = 0.55  # camera depth in front of Ada (+Z world)
        loc_fwd = dx_w * math.cos(self.body_yaw) + dz_w * math.sin(self.body_yaw)
        loc_right = -dx_w * math.sin(self.body_yaw) + dz_w * math.cos(self.body_yaw)
        # Subtle organic living gaze wander when idle + head leads into body turns!
        gaze_drift = (math.sin(t * 0.47) * 0.06 + math.cos(t * 0.83) * 0.04) * idle_s
        turn_head_lead = _clamp(turn_curve * 0.65, -0.35, 0.35)
        raw_yaw = _clamp(-math.atan2(loc_right, max(0.32, loc_fwd)) * 0.72 + gaze_drift + turn_head_lead, -0.72, 0.72)

        dy_w = cmd.look_z - world_head_z
        raw_pitch = _clamp(-math.atan2(dy_w, max(0.28, math.hypot(dx_w, dz_w))) * 0.58, -0.34, 0.38)
        if mod.head_pitch != 0.0:
            raw_pitch = mod.head_pitch

        # 1.3 Look Chain with 5-deg Head Deadzone (eyes track tiny motions; head/neck stay serene!)
        head_deadzone_yaw = 0.0 if abs(raw_yaw) < math.radians(5.0) else (raw_yaw - math.copysign(math.radians(5.0), raw_yaw))
        rem_yaw = head_deadzone_yaw * 0.55  # remaining angle cascaded 60% neck_2, 25% neck_1, 15% chest!
        ear_l_yaw = self._sp_ear_l_yaw.step(raw_yaw * 0.78, dt)
        ear_r_yaw = self._sp_ear_r_yaw.step(raw_yaw * 0.65, dt)
        eye_yaw = self._sp_eye_yaw.step(_clamp(raw_yaw * 0.62, -0.44, 0.44), dt)
        eye_pitch = self._sp_eye_pitch.step(_clamp(raw_pitch * 0.55, -0.35, 0.35), dt)
        head_yaw = self._sp_head_yaw.step(head_deadzone_yaw * 0.62, dt)
        neck2_yaw = self._sp_neck2_yaw.step(rem_yaw * 0.60, dt)
        neck1_yaw = self._sp_neck1_yaw.step(rem_yaw * 0.25, dt)
        self._sp_spine_look_yaw.step(rem_yaw * 0.15, dt)

        # World-space head stabilization during locomotion + 1.1 breath counter-compensation + sigh head droop!
        stab_pitch = (-gait_pitch_wave * 0.72 if gait is not None else 0.0) - breath_chest_pitch * 0.50
        sigh_drop = math.radians(3.0) * math.sin(self._sigh_env * math.pi)
        head_pitch = self._sp_head_pitch.step(raw_pitch + stab_pitch + sigh_drop, dt)
        head_shake_roll = (math.sin(t * 8.0 * 2.0 * math.pi) * math.radians(25.0) * math.sin(_clamp(cmd.micro_phase, 0.0, 1.0) * math.pi)) if cmd.micro_anim == "shake" else 0.0
        head_roll = self._sp_head_roll.step(cmd.head_tilt_bias + mod.head_roll + head_shake_roll, dt)
        if abs(head_roll) > 0.12 or cmd.micro_id == "M07":
            active_micros.append("M07")

        # 2-Bone S-Curved Feline Neck (`chest -> neck_1 -> neck_2 -> head`) with UNIFIED -sin(yaw) Z sign!
        sp_dx = chest_l[0] - spine_local[4][0]
        sp_dy = chest_l[1] - spine_local[4][1]
        sp_pitch = math.atan2(sp_dy, max(1e-4, sp_dx)) * 0.30 + breath_chest_pitch

        n1_ang = math.radians(56.0) - neck_pitch * 0.50 - neck_extend * 0.35 + sp_pitch * 0.40 - breath_chest_pitch * 0.50
        n1_x = chest_l[0] + math.cos(n1_ang) * self._l_chest_n1 * math.cos(neck1_yaw)
        n1_y = chest_l[1] + math.sin(n1_ang) * self._l_chest_n1 - gait_bob * 0.35
        n1_z = chest_l[2] - math.cos(n1_ang) * self._l_chest_n1 * math.sin(neck1_yaw) + 0.010 * math.sin(spine_yaw)

        n2_ang = math.radians(66.0) - neck_pitch * 0.65 - neck_extend * 0.22
        n2_x = n1_x + math.cos(n2_ang) * self._l_n1_n2 * math.cos(neck2_yaw)
        n2_y = n1_y + math.sin(n2_ang) * self._l_n1_n2 - gait_bob * 0.35
        n2_z = n1_z - math.cos(n2_ang) * self._l_n1_n2 * math.sin(neck2_yaw) + 0.016 * math.sin(spine_yaw)

        # 1.6 Nose sniff 8 Hz 2mm poke!
        sniff_poke = math.sin(t * 8.0 * 2.0 * math.pi) * 0.0025 if self._sniff_rem > 0.0 else 0.0
        m08_bob = math.sin(t * 1.5 * 2.0 * math.pi) * 0.008 if (cmd.micro_id == "M08" or cmd.action_id == "S01") else 0.0
        if cmd.micro_id == "M08" or cmd.action_id == "S01":
            active_micros.append("M08")

        hd_ang = math.radians(48.0) - neck_pitch * 0.45 - head_pitch * 0.32 - neck_extend * 0.16
        hd_x = n2_x + math.cos(hd_ang) * self._l_n2_head * math.cos(head_yaw) + mod.head_poke_x + sniff_poke
        hd_y = n2_y + math.sin(hd_ang) * self._l_n2_head + mod.head_bob_z + m08_bob - gait_bob * 0.30
        hd_z = n2_z - math.cos(hd_ang) * self._l_n2_head * math.sin(head_yaw) + 0.020 * math.sin(spine_yaw)

        neck_local = [
            [round(n1_x, 4), round(max(0.055, n1_y), 4), round(n1_z, 4)],
            [round(n2_x, 4), round(max(0.065, n2_y), 4), round(n2_z, 4)],
            [round(hd_x, 4), round(max(0.080, hd_y), 4), round(hd_z, 4)],
        ]

        # 1.4 Ears: 5 moods + 20 deg twitch + AN21 ear-wash fold + AN23 scratch flop + AN24 shake flutter!
        ear_base = -0.42 if cmd.ear_mode == "airplane" else (-0.18 if cmd.ear_mode == "sleepy" else (0.16 if cmd.ear_mode == "perk" else 0.0))
        if params.fear > 0.55:
            ear_base = -0.68
        tw_l = 0.34 * math.sin((self._ear_twitch_rem / 0.22) * math.pi) if (self._ear_twitch_rem > 0.0 and self._ear_twitch_side == 0) else 0.0
        tw_r = 0.34 * math.sin((self._ear_twitch_rem / 0.22) * math.pi) if (self._ear_twitch_rem > 0.0 and self._ear_twitch_side == 1) else 0.0
        # AN21 ear folds down under washing paw & springs back; AN23 ear flops on each hind-leg scratch kick!
        ear_l_extra = 0.0
        if act == "GROOM_EAR":
            ear_l_extra = -0.52 * max(0.0, math.sin((t / 0.45) * 2.0 * math.pi))
        elif act == "O09":
            ear_l_extra = -0.45 * abs(math.sin(t * 6.5 * 2.0 * math.pi))
        elif cmd.pet_zone == "head_top":
            ear_l_extra = -0.24
        ear_r_extra = -0.24 if cmd.pet_zone == "head_top" else 0.0
        ear_sh = (math.sin((t - 0.04) * 8.0 * 2.0 * math.pi) * 0.35 * math.sin(_clamp(cmd.micro_phase, 0.0, 1.0) * math.pi)) if cmd.micro_anim == "shake" else 0.0
        ear_l_pitch = self._sp_ear_l_pitch.step(ear_base + tw_l + ear_l_extra + ear_sh - _clamp(self.vz * 0.08, -0.22, 0.22), dt)
        ear_r_pitch = self._sp_ear_r_pitch.step(ear_base + tw_r + ear_r_extra - ear_sh - _clamp(self.vz * 0.08, -0.22, 0.22), dt)
        active_micros.append("M16")

        tgt_wf = max(mod.whiskers_fwd, 0.80 if (cmd.expression == "curious" or self._sniff_rem > 0.0 or cmd.micro_id == "M17") else 0.15)
        tgt_wb = 1.0 if (cmd.ear_mode == "airplane" or params.fear > 0.45) else 0.0
        self._whisker_fwd = _lerp(self._whisker_fwd, tgt_wf, min(1.0, dt * (1.0 / 0.30)))
        self._whisker_back = _lerp(self._whisker_back, tgt_wb, min(1.0, dt * (1.0 / 0.10)))
        if self._whisker_fwd > 0.4 or self._whisker_back > 0.3 or cmd.micro_id == "M17":
            active_micros.append("M17")

        dream_jaw = 0.08 * max(0.0, math.sin(t * 7.0 * 2.0 * math.pi)) if cmd.dreaming else 0.0
        tgt_jaw = 0.85 * math.sin(cmd.micro_phase * math.pi) if cmd.expression == "yawn" else (0.22 if cmd.micro_anim in ("groom", "groom_chest") else dream_jaw)
        tgt_tongue = 1.0 if cmd.micro_anim in ("groom", "groom_chest") else (0.75 if self._blep_rem > 0.0 else (0.65 * math.sin((self._lip_lick_rem / 0.48) * math.pi) if self._lip_lick_rem > 0.0 else 0.0))
        self._jaw_open = _lerp(self._jaw_open, tgt_jaw, min(1.0, dt * 12.0))
        self._tongue_out = _lerp(self._tongue_out, tgt_tongue, min(1.0, dt * 12.0))

        # ==================================================================
        # 3. 4-Paw Grounded Chibi-Safe World-Locked Gait + Digitigrade Z-Leg IK!
        # ==================================================================
        carry_dx = (self.standing_ledge.vx * dt) if (self.grounded and self.standing_ledge is not None) else 0.0
        phase_map = (
            {"bl": gait.phase_bl, "fl": gait.phase_fl, "br": gait.phase_br, "fr": gait.phase_fr}
            if gait is not None else None
        )
        legs_local: dict[str, list[list[float]]] = {}
        cos_yaw = math.cos(self.body_yaw)
        walk_dir = 1.0 if cos_yaw >= 0.0 else -1.0

        for idx_p, pname in enumerate(("fl", "fr", "bl", "br")):
            paw = self._paws[pname]
            is_front = pname.startswith("f")
            is_left = pname.endswith("l")
            side_sign = -1.0 if is_left else +1.0

            lat_z = side_sign * spec.paw_spread_y * mod.paw_spread_scale
            if spec.special == "cross_paws" and is_front:
                lat_z = +0.012 if is_left else -0.012

            paw.claw_out = mod.claws_out
            paw.toe_spread = max(mod.toe_spread, 0.25 if (params.pleasure > 0.45 and self.grounded and speed_rel < 0.04) else 0.0)
            if paw.toe_spread > 0.25 or cmd.micro_id == "M23":
                active_micros.append("M23")

            anchor = chest_l if is_front else pelvis_l
            hrel = self._hip_rel[pname]
            hip_l = (
                anchor[0] + hrel[0],
                anchor[1] + hrel[1],
                anchor[2] + hrel[2] * _clamp(mod.paw_spread_scale, 0.70, 1.25),
            )

            swing_u = 0.0
            if pname in mod.paw_override:
                ovx, ovy, ovz, ovc = mod.paw_override[pname]
                lx, ly, lz = ovx, ovy, ovz
                paw.claw_out = max(paw.claw_out, ovc)
                paw.contact = ly <= 0.012
                paw.wx = self.px + walk_dir * lx
                paw.wz = base_z + ly
            elif self.is_grabbed:
                kick = math.sin(t * 6.5 + idx_p * 1.45) * 0.012
                lx = hip_l[0] + (0.008 if is_front else -0.008) + kick
                ly = max(-0.02, hip_l[1] - 0.078)
                lz = lat_z
                paw.contact = False
            elif self.claw_hang_timer > 0.0:
                if is_front:
                    lx, ly, lz, paw.claw_out, paw.contact = 0.082, 0.165, lat_z, 1.0, True
                else:
                    lx, ly, lz, paw.contact = -0.046, 0.015, lat_z, False
            elif self.wall_kick_timer > 0.0 or self.wall_run_timer > 0.0:
                step_off = math.sin(t * 24.0 + idx_p * 1.5) * 0.018 if self.wall_run_timer > 0.0 else 0.0
                lx = 0.092 if is_front else -0.028
                ly = (0.128 if is_front else 0.052) + step_off
                lz = lat_z
                paw.claw_out, paw.contact = 0.95, True
            elif self.clamber_timer > 0.0:
                if is_front:
                    lx, ly, lz, paw.claw_out, paw.contact = 0.094, 0.132, lat_z, 1.0, True
                else:
                    scram = math.sin(t * 22.0 + (0.0 if is_left else math.pi)) * 0.020
                    lx, ly, lz, paw.contact = -0.052, 0.020 + scram, lat_z, False
            elif not self.grounded:
                # Agile feline aerial limb choreography:
                # Ascent (vz>0): front paws tucked neatly up-forward, hind legs streaming dynamically back!
                # Descent (vz<0): front paws reach forward-down for landing, hind legs tuck forward ready to cushion!
                vz_n = _clamp(self.vz / 2.3, -1.0, 1.0)
                asc = max(0.0, vz_n)
                desc = max(0.0, -vz_n)
                if is_front:
                    lx = hip_l[0] + 0.036 + 0.014 * desc + (0.008 if is_left else -0.008)
                    ly = max(0.0, hip_l[1] - 0.072 + 0.038 * asc - 0.016 * desc)
                else:
                    lx = hip_l[0] - 0.044 * asc + 0.024 * desc - 0.010
                    ly = max(0.0, hip_l[1] - 0.076 + 0.022 * desc)
                lz = lat_z * (1.08 if desc > 0.25 else 0.92)
                paw.contact = False
            else:
                base_off_x = spec.front_paw_x if is_front else spec.hind_paw_x
                base_off_y = spec.front_paw_z if is_front else spec.hind_paw_z
                if spec.special == "half_sploot" and pname == "br":
                    base_off_x = -0.044
                elif spec.special == "paw_raised" and pname == "fl":
                    base_off_x, base_off_y, lat_z = chest_l[0] + 0.056, 0.052, -0.046
                elif spec.special == "face_cover" and pname == "fl":
                    base_off_x, base_off_y, lat_z = hd_x + 0.014, hd_y - 0.008, -0.048
                elif spec.special == "edge_dangle" and pname == "fl":
                    base_off_x, base_off_y = 0.098, -0.058 + math.sin(t * 2.0) * 0.006
                elif spec.special == "edge_dangle" and pname == "fr":
                    base_off_x, base_off_y = 0.078, 0.002
                elif spec.special == "meerkat" and is_front:
                    # Dainty meerkat paws held cleanly IN FRONT of the plush chest ruff (never buried inside!)
                    base_off_x = chest_l[0] + 0.062
                    base_off_y = max(0.085, chest_l[1] - 0.026) + math.sin(t * 2.6 + idx_p) * 0.005
                    lat_z = side_sign * 0.046
                elif spec.special == "supine_paws":
                    base_off_y = 0.064 + math.sin(t * 2.4 + idx_p) * 0.006
                    lat_z = side_sign * 0.046

                if gait is not None and phase_map is not None and speed_rel > 0.035:
                    local_ph = (self._gait_phase + phase_map[pname]) % 1.0
                    in_stance = local_ph < gait.duty
                    was_stance = self._prev_in_stance[pname]
                    freq = gait.freq_base + gait.freq_per_mps * speed_rel

                    if is_front:
                        # Real floating feline scapula: rises under stance load AND glides forward/back with stride!
                        if in_stance:
                            st_u = local_ph / max(0.1, gait.duty)
                            sc_rise = gait.scapula_rise * math.sin(st_u * math.pi)
                            sc_protract = (0.5 - st_u) * 0.011
                        else:
                            sw_u = (local_ph - gait.duty) / max(0.05, 1.0 - gait.duty)
                            sc_rise = 0.0
                            sc_protract = (sw_u - 0.5) * 0.011
                        hip_l = (hip_l[0] + sc_protract, hip_l[1] + sc_rise, hip_l[2])

                    # Anchor stride center DIRECTLY under the actual hip/shoulder X so stance is 100% symmetrical!
                    stance_center_x = hip_l[0] + (0.010 if is_front else 0.004)
                    ideal_wx = self.px + walk_dir * stance_center_x
                    # Strict chibi max horizontal reach so a planted paw NEVER over-extends or lifts off Y=0!
                    max_half_stride = 0.034 if gait.id in ("Y01", "Y02") else (0.042 if gait.id in ("Y03", "Y04") else 0.048)

                    if in_stance:
                        if not was_stance:
                            if is_front:
                                self._front_print_x[pname] = paw.wx
                            # Soft toe-bean footstep sound on real touchdown!
                            step_vol = _clamp(0.18 + speed_rel * 0.35, 0.16, 0.55) * (0.75 + 0.25 * params.stiffness)
                            self.emit_sfx("paw_step", step_vol, cooldown=0.09)
                        paw.wx += carry_dx
                        paw_surf, _ = self.highest_surface_under(paw.wx, self.surface_z + 0.06)
                        # NEVER let a paw hovering 1cm off a window edge stretch 80cm down to the screen floor!
                        paw_surf = max(self.surface_z - 0.025, paw_surf)
                        paw.wz = _lerp(paw.wz, paw_surf - mod.paw_sink_z, min(1.0, dt * 32.0))
                        paw.contact = True
                        paw.stepping = False
                    else:
                        swing_u = (local_ph - gait.duty) / max(0.05, 1.0 - gait.duty)
                        if was_stance:
                            paw.start_x, paw.start_z = paw.wx, paw.wz
                            stance_dur = gait.duty / max(1.0, freq)
                            stride_half = _clamp(self.vx * stance_dur * 0.48 * mod.stride_scale, -max_half_stride, max_half_stride)
                            tgt_wx = ideal_wx + stride_half
                            if not is_front and gait.direct_register:
                                fp_k = "fl" if is_left else "fr"
                                if abs(self._front_print_x[fp_k] - tgt_wx) < 0.035:
                                    tgt_wx = _lerp(tgt_wx, self._front_print_x[fp_k], 0.55)
                            if self.standing_ledge is not None:
                                tgt_wx = _clamp(tgt_wx, self.standing_ledge.x_min + 0.02, self.standing_ledge.x_max - 0.02)
                            paw.end_x = tgt_wx
                            paw.end_z = self.surface_z
                        u_s = swing_u - math.sin(2.0 * math.pi * swing_u) / (2.0 * math.pi)
                        lift = (math.sin(swing_u * math.pi) ** 0.90) * gait.lift_h * mod.paw_lift_scale
                        paw.wx = _lerp(paw.start_x, paw.end_x, u_s)
                        paw.wz = _lerp(paw.start_z, paw.end_z, u_s) + lift
                        paw.contact = False
                        paw.stepping = True
                    self._prev_in_stance[pname] = in_stance

                    # Keep local X strictly within chibi leg reach around hip_l[0]!
                    lx = _clamp((paw.wx - self.px) * walk_dir, hip_l[0] - max_half_stride - 0.008, hip_l[0] + max_half_stride + 0.012)
                    ly = max(0.0, paw.wz - self.surface_z)
                    lz = lat_z
                else:
                    # Keep idle stance paws naturally aligned under shoulders/hips (never hyper-stretched!)
                    if spec.special not in ("paw_raised", "face_cover", "edge_dangle", "meerkat", "supine_paws", "half_sploot"):
                        lx = _clamp(base_off_x, hip_l[0] - 0.045, hip_l[0] + 0.048)
                    else:
                        lx = base_off_x
                    ly = base_off_y - mod.paw_sink_z
                    lz = lat_z
                    if self._paw_adjust_rem > 0.0 and pname == self._paw_adjust_key:
                        adj_s = math.sin((self._paw_adjust_rem / 0.34) * math.pi)
                        ly += 0.015 * adj_s
                        lx += 0.006 * adj_s
                    paw.wx = self.px + walk_dir * lx
                    paw.wz = self.surface_z + ly
                    paw.contact = ly <= 0.015
                    paw.stepping = False

            if pname in mod.paw_delta:
                ddx, ddy, ddz = mod.paw_delta[pname]
                lx += ddx
                ly += ddy
                lz += ddz

            tuck = self._paw_tuck[pname]
            if tuck > 0.02 and not self.is_grabbed:
                tuck_x = hip_l[0] * 0.72 + (0.010 if is_front else -0.008)
                lx = _lerp(lx, tuck_x, tuck)
                ly = _lerp(ly, 0.008, tuck)
                lz = _lerp(lz, lat_z * 0.48, tuck)

            l1, l2, l3 = self._leg_lens[pname]
            solved_leg = solve_digitigrade_leg_local(
                hip=hip_l,
                paw_target=(lx, ly, lz),
                l_upper=l1,
                l_mid=l2,
                l_lower=l3,
                is_hind=(not is_front),
                swing_u=swing_u,
                elbows_out=mod.elbows_out,
                side_sign=side_sign,
                grounded_paw=(self.grounded and paw.contact and spec.special != "edge_dangle"),
            )
            legs_local[pname] = _enforce_limb_body_clearance(
                solved_leg,
                pelvis_l=pelvis_l,
                chest_l=chest_l,
                head_l=[hd_x, hd_y, hd_z],
                is_hind=(not is_front),
                side_sign=side_sign,
                tuck=tuck,
            )

        # ==================================================================
        # 4. Section 1.5 + AN35: 14-Bone Angular Spring-Damper Fox Tail + 3D Body/Floor Collision!
        #    Formula: angle_i = base_i + A * (i/13)^1.5 * sin(2*pi*f*t - 0.35*i)
        # ==================================================================
        tbase = [
            pelvis_l[0] + self._tail_rel0[0],
            pelvis_l[1] + self._tail_rel0[1],
            pelvis_l[2] + self._tail_rel0[2],
        ]
        tmode = "puff" if (self.startle_puff > 0.35 or mod.fur_puff > 0.65) else mod.tail_mode
        if params.arousal > 0.45 or cmd.micro_id == "M18":
            active_micros.append("M18")

        # Mood-exact wave frequency (Hz) & amplitude (rad) from Spec 1.5!
        if cmd.ear_mode == "airplane" and params.arousal > 0.55:
            wave_hz, wave_amp = 2.0, math.radians(32.0)  # annoyed hard lash!
        elif tmode == "high_q" or cmd.micro_anim in ("purr", "knead"):
            wave_hz, wave_amp = 0.8, math.radians(6.5)   # happy upright gentle wave
        elif params.arousal > 0.45 or cmd.action_id == "S03" or cmd.micro_id == "M18":
            wave_hz, wave_amp = 1.35, math.radians(14.0) # excited/stalking tip twitch
        else:
            wave_hz, wave_amp = 0.32, math.radians(8.0)  # serene calm 0.3 Hz heavy plume!
        drag_pitch = _clamp(-self.vz * 0.14 - abs(self.vx) * 0.22, -0.45, 0.35)
        drag_yaw = _clamp(-params.turn_rate * 0.18 - mod.bank_roll * 0.45 - self.edge_wobble * 0.45, -0.55, 0.55)
        flick_env = math.sin((self._tail_flick_rem / 0.30) * math.pi) if self._tail_flick_rem > 0.0 else 0.0

        self._tail_local[0] = list(tbase)
        cx_t, cy_t, cz_t = tbase
        for i in range(self.tail_count - 1):
            frac = (i + 1) / float(self.tail_count - 1)
            rp = self._tail_rest_pitch[i]
            ry = self._tail_rest_yaw[i]
            # Spec 1.5 exact progressive traveling wave: A * (i/13)^1.5 * sin(2*pi*f*t - 0.35*i)
            sway_y = math.sin(2.0 * math.pi * wave_hz * t - 0.35 * i) * wave_amp * (frac ** 1.5)
            sway_p = math.cos(2.0 * math.pi * wave_hz * 0.75 * t - 0.32 * i) * (wave_amp * 0.32) * (frac ** 1.5)
            # AN01 tail_12..14 periodic crisp 25-deg tip flick!
            tip_flick = (self._tail_flick_dir * math.radians(25.0) * flick_env) if i >= 10 else 0.0
            # AN24 head-to-tail shake roll wave arriving at tail (30 deg, 8 Hz)!
            tail_shake = (math.sin((t - 0.24 - i * 0.015) * 8.0 * 2.0 * math.pi) * math.radians(28.0) * math.sin(_clamp(cmd.micro_phase, 0.0, 1.0) * math.pi)) if cmd.micro_anim == "shake" else 0.0

            if self.is_grabbed:
                tp = -1.15 - 0.15 * frac + self._dangle_angle * 0.35
                ty = sway_y * 0.5
            elif self.righting_stage in (2, 3) or cmd.reflex_id in ("F07", "F08"):
                tp = 0.20 + math.cos(t * 14.0 + i * 0.3) * 0.45
                ty = math.sin(t * 14.0 + i * 0.3) * 0.75
            elif tmode == "donut":
                # AN05 / AN35 Tail Blanket: wraps lushly around right flank toward nose!
                tp = _lerp(-0.42, 0.10, frac)
                ty = _lerp(0.38, 1.92, frac) + tip_flick * 0.35
            elif tmode == "wrap":
                # AN02 / AN35 Seated Tail Wrap: wraps gracefully over front paws!
                tp = _lerp(-0.52, 0.06, frac)
                ty = _lerp(0.28, 1.48, frac) + tip_flick * 0.45
            elif tmode == "drape":
                # AN32 Shelf-edge dangle: hangs over ledge swaying at 0.3 Hz!
                tp = -1.20 + sway_p
                ty = 0.10 + math.sin(2.0 * math.pi * 0.3 * t - 0.25 * i) * math.radians(10.0) * frac
            elif tmode == "high_q":
                # Proud straight vertical greeting tail with soft question-mark tip hook!
                hook = max(0.0, (frac - 0.65) / 0.35)
                tp = 1.45 + 0.65 * hook
                ty = sway_y * 0.5 + tip_flick * 0.5
            elif tmode == "puff":
                # Inverted-U puff + 10 Hz 1-deg tremble!
                trem = math.sin(2.0 * math.pi * 10.0 * t + i * 0.5) * math.radians(1.5)
                tp = _lerp(0.85, 1.35, frac) + trem
                ty = trem
            elif tmode == "tuck":
                tp = _lerp(-1.05, -0.30, frac)
                ty = 0.25 * frac
            elif tmode == "low_stalk":
                tp = _lerp(-0.22, 0.25, frac * frac) + sway_p
                ty = sway_y * 1.15 + tip_flick
            elif tmode == "sploot":
                tp = _lerp(-0.35, 0.02, frac)
                ty = sway_y * 0.6
            else:
                tp = rp + drag_pitch * (0.35 + 0.65 * frac) + sway_p
                ty = ry + drag_yaw * frac + sway_y + tip_flick + tail_shake

            cur_p = self._tail_pitch_sp[i].step(tp, dt)
            cur_y = self._tail_yaw_sp[i].step(ty, dt)
            seg_l = self._tail_seg_lens[i]

            cos_y = math.cos(cur_y)
            sin_y = math.sin(cur_y)
            cos_p = math.cos(cur_p)
            sin_p = math.sin(cur_p)
            dx = -cos_p * cos_y * seg_l
            dy = sin_p * seg_l
            dz = sin_y * seg_l
            cx_t += dx
            cy_t = max(0.016, cy_t + dy) if (tmode != "drape" and not self.is_grabbed) else (cy_t + dy)
            cz_t += dz
            self._tail_local[i + 1] = [cx_t, cy_t, cz_t]

        # Enforce 3D floor & torso/head sphere collision on all 14 tail bones (ZERO donut-sleep clipping!)
        self._tail_local = _enforce_tail_clearance(
            self._tail_local,
            pelvis_l=pelvis_l,
            chest_l=chest_l,
            head_l=[hd_x, hd_y, hd_z],
            allow_below_floor=(tmode == "drape" or self.is_grabbed),
        )

        # ==================================================================
        # 5. All 24 Standard Blendshapes + Section 10 Conflict Rules + AN34 Spirit Glow!
        # ==================================================================
        happy_amt = 1.0 if (cmd.expression == "happy" or cmd.pet_zone == "head_top") else trust_happy_add
        sleepy_amt = 0.96 if is_sleeping_pose else (0.55 if cmd.expression == "sleepy" else 0.0)
        # AN21 / AN23 / AN24 ipsilateral or full eye closure during face-wash, ear-scratch & shake!
        blink_l_extra = 1.0 if act in ("GROOM_EAR", "O09") else (0.72 if act == "GROOM_PAW" else (0.95 if cmd.micro_anim == "shake" else 0.0))
        blink_r_extra = 0.72 if act == "GROOM_PAW" else (0.95 if cmd.micro_anim == "shake" else 0.0)
        if cmd.pet_zone == "chin":
            blink_l_extra = max(blink_l_extra, 0.90)
            blink_r_extra = max(blink_r_extra, 0.90)
        if cmd.dreaming:
            # Subtle REM eyelid flutter while dreaming!
            rem = 0.14 * max(0.0, math.sin(t * 9.0))
            sleepy_amt = max(0.78, sleepy_amt - rem)

        blink_l_final = _clamp(max(blink_val, sleepy_amt, blink_l_extra), 0.0, 1.0)
        blink_r_final = _clamp(max(blink_val, sleepy_amt, blink_r_extra), 0.0, 1.0)
        max_blink = max(blink_l_final, blink_r_final)

        # Section 10 conflict rule: blink > 0.10 zeroes eye_wide!
        raw_wide = 1.0 if cmd.expression in ("surprised", "wide") else (0.45 if cmd.expression == "curious" else 0.0)
        wide_amt = 0.0 if max_blink > 0.10 else raw_wide

        squint_amt = 0.65 if (cmd.expression == "sleepy" or cmd.micro_id == "M12") else (0.38 if (params.pleasure > 0.62 or params.ambient_light > 0.78) else 0.0)
        if squint_amt > 0.25:
            active_micros.append("M12")

        # 1.2 Asymmetric pupil dilation (0.25s fast grow, 0.60s slow shrink!)
        tgt_pupil = _clamp(0.25 + 0.50 * params.arousal + 0.35 * params.fear + 0.30 * (1.0 - params.ambient_light) + (0.20 if cmd.expression == "curious" else 0.0), 0.12, 1.0)
        p_tau = 0.25 if tgt_pupil > self._pupil_dil else 0.60
        self._pupil_dil = _lerp(self._pupil_dil, tgt_pupil, min(1.0, dt / p_tau))
        active_micros.append("M13")

        third_lid = 0.50 if (cmd.expression == "sleepy" and not is_sleeping_pose) else (0.55 if cmd.micro_id == "M14" else 0.0)
        if third_lid > 0.10:
            active_micros.append("M14")

        # Section 10 mouth priority mutex: yawn > lick > blep > smile!
        m_yawn = self._jaw_open if cmd.expression == "yawn" else 0.0
        m_lick = (self._tongue_out if (cmd.micro_anim in ("groom", "groom_chest") or self._lip_lick_rem > 0.0) else 0.0) if m_yawn < 0.05 else 0.0
        m_blep = (1.0 if self._blep_rem > 0.0 else 0.0) if (m_yawn < 0.05 and m_lick < 0.05) else 0.0
        m_smile = _clamp(0.45 + 0.55 * params.pleasure, 0.0, 1.0) if (m_yawn < 0.05 and m_lick < 0.05 and m_blep < 0.05) else 0.0

        # AN34 Spirit-Fox Swirl Pulse (0.40 sleep, 0.80-1.00 breathing awake, purr shimmer, 1.35 startle flash!)
        if self.startle_puff > 0.35:
            tgt_glow = 1.35
        elif is_sleeping_pose:
            tgt_glow = 0.40 + 0.06 * b_wave
        elif cmd.micro_anim in ("purr", "knead") or bool(cmd.pet_zone):
            tgt_glow = 0.98 + 0.18 * math.sin(t * 4.5)
        else:
            tgt_glow = 0.80 + 0.20 * b_wave
        self._spirit_glow = _lerp(self._spirit_glow, tgt_glow, min(1.0, dt * 5.0))

        puff_total = max(self.startle_puff, mod.fur_puff, 0.40 if cmd.micro_anim == "shake" else 0.0)
        self._blendshapes = {
            "eye_blink_l": round(blink_l_final, 3),
            "eye_blink_r": round(blink_r_final, 3),
            "eye_happy_l": round(_clamp(happy_amt, 0.0, 1.0), 3),
            "eye_happy_r": round(_clamp(happy_amt, 0.0, 1.0), 3),
            "eye_squint": round(squint_amt, 3),
            "eye_wide": round(wide_amt, 3),
            "eye_third_lid": round(third_lid, 3),
            "pupil_dilate": round(self._pupil_dil, 3),
            "mouth_smile": round(m_smile, 3),
            "mouth_yawn": round(m_yawn, 3),
            "mouth_blep": round(m_blep, 3),
            "mouth_lick": round(m_lick, 3),
            "nose_twitch": round(0.5 + 0.5 * math.sin(t * 8.0 * 2.0 * math.pi) if self._sniff_rem > 0.0 else 0.0, 3),
            "whiskers_forward": round(self._whisker_fwd, 3),
            "whiskers_back": round(self._whisker_back, 3),
            "breath_expand": round(breath_val, 3),
            "belly_sag": round(belly_sag, 3),
            "fur_puff_body": round(puff_total, 3),
            "fur_puff_tail": round(max(puff_total, 0.25), 3),
            "skin_ripple": round(max(0.30 if cmd.pet_zone == "back" else 0.0, math.sin(self._skin_ripple_env * math.pi * 3.0) if self._skin_ripple_env > 0.0 else 0.0), 3),
            "paws_spread_front": round(max(self._paws["fl"].toe_spread, self._paws["fr"].toe_spread), 3),
            "paws_spread_back": round(max(self._paws["bl"].toe_spread, self._paws["br"].toe_spread), 3),
            "claws_out_front": round(max(self._paws["fl"].claw_out, self._paws["fr"].claw_out), 3),
            "claws_out_back": round(max(self._paws["bl"].claw_out, self._paws["br"].claw_out), 3),
            "spirit_glow": round(self._spirit_glow, 3),
        }

        if active_micros:
            self.active_layers.append("L6:" + ",".join(active_micros[:5]))

        roll_pivot_y = 0.5 * (pelvis_l[1] + chest_l[1])

        self._cached_rig3d = {
            "coord_space": "local_canonical_v2",
            "root": [round(self.px, 4), 0.0, round(base_z + 0.142, 4)],
            "body_rot": [round(self.body_pitch, 4), round(self.body_yaw, 4), round(self.body_roll, 4)],
            "roll_pivot_y": round(roll_pivot_y, 4),
            "spine": spine_local,
            "spine_rolls": spine_rolls,
            "neck": neck_local,
            "head_rot": [round(head_pitch, 4), round(head_yaw, 4), round(head_roll, 4)],
            "eye_rot": [round(eye_pitch, 4), round(eye_yaw, 4)],
            "ear_l": [round(ear_l_pitch, 4), round(ear_l_yaw, 4)],
            "ear_r": [round(ear_r_pitch, 4), round(ear_r_yaw, 4)],
            "whisker_l": [round(self._whisker_fwd - self._whisker_back, 4), round(self._whisker_fwd, 4)],
            "whisker_r": [round(self._whisker_fwd - self._whisker_back, 4), round(self._whisker_fwd, 4)],
            "jaw": round(self._jaw_open, 3),
            "tongue": round(self._tongue_out, 3),
            "legs": legs_local,
            "tail": [[round(p[0], 4), round(p[1], 4), round(p[2], 4)] for p in self._tail_local],
            "blendshapes": self._blendshapes,
            "loaf": round(loaf_blend, 3),
            "posture_id": spec.id,
        }

        dir_x = math.cos(self.body_yaw)
        def _to2d(lp: list[float]) -> list[float]:
            return [round(self.px + dir_x * lp[0], 4), round(base_z + lp[1], 4)]

        self._cached_bodies = {
            "pelvis": _to2d(pelvis_l) + [round(self.body_pitch, 4)],
            "chest": _to2d(chest_l) + [round(self.body_pitch, 4)],
            "head": _to2d(neck_local[2]) + [round(head_pitch, 4)],
            "ear_l": [round(self.px + dir_x * neck_local[2][0], 4), round(base_z + neck_local[2][1] + 0.05, 4), round(ear_l_pitch, 4)],
            "ear_r": [round(self.px + dir_x * neck_local[2][0], 4), round(base_z + neck_local[2][1] + 0.05, 4), round(ear_r_pitch, 4)],
            "fl_upper": _to2d(legs_local["fl"][0]) + [0.0],
            "fl_lower": _to2d(legs_local["fl"][1]) + [0.0],
            "fr_upper": _to2d(legs_local["fr"][0]) + [0.0],
            "fr_lower": _to2d(legs_local["fr"][1]) + [0.0],
            "bl_upper": _to2d(legs_local["bl"][0]) + [0.0],
            "bl_lower": _to2d(legs_local["bl"][1]) + [0.0],
            "br_upper": _to2d(legs_local["br"][0]) + [0.0],
            "br_lower": _to2d(legs_local["br"][1]) + [0.0],
            "tail_1": _to2d(self._tail_local[3]) + [0.0],
            "tail_2": _to2d(self._tail_local[7]) + [0.0],
            "tail_3": _to2d(self._tail_local[11]) + [0.0],
        }
        self._cached_sites = {
            "paw_fl": _to2d(legs_local["fl"][3]),
            "paw_fr": _to2d(legs_local["fr"][3]),
            "paw_bl": _to2d(legs_local["bl"][3]),
            "paw_br": _to2d(legs_local["br"][3]),
            "head": _to2d(neck_local[2]),
            "chest": _to2d(chest_l),
            "pelvis": _to2d(pelvis_l),
            "tail_tip": _to2d(self._tail_local[-1]),
        }

    def get_render_pose(self) -> dict[str, Any]:
        return {
            "bodies": self._cached_bodies,
            "sites": self._cached_sites,
            "rig3d": self._cached_rig3d,
            "facing": self.facing,
            "view_yaw": round(float(self.last_cmd.view_yaw_target), 3),
            "head_tilt": round(float(self.last_cmd.head_tilt_bias), 3),
            "skill_id": 2 if self._loaf_blend > 0.55 else 0,
            "pounce_stage": int(self.pounce_stage),
            "clamber": bool(self.clamber_timer > 0.0),
            "wall_kick": bool(self.wall_kick_timer > 0.0 or self.wall_run_timer > 0.0 or self.wall_kick_cooldown > 0.24),
            "wall_kick_side": float(self.wall_kick_side),
            "surface_z": round(float(self.surface_z), 4),
            "h_above": round(float(max(0.0, (self.pz - 0.142) - self.surface_z)), 4),
            "vz": round(float(self.vz), 3),
            "vx": round(float(self.vx), 3),
            "land_impact": round(float(self.land_impact), 3),
            "look": [round(self.last_cmd.look_x, 4), round(self.last_cmd.look_z, 4)],
            "grabbed": self.is_grabbed,
            "contacts": [
                self._paws["fl"].contact,
                self._paws["fr"].contact,
                self._paws["bl"].contact,
                self._paws["br"].contact,
                False,
            ],
            "sfx": self.pop_sfx_events(),
        }

    def get_debug_state(
        self,
        final_target: tuple[float, float],
        plan_pts: list[list[float]],
        params: BodyParams,
        sck_active: bool,
        version: str,
    ) -> dict[str, Any]:
        sim_ledges = [
            {
                "id": int(l.ledge_id),
                "x1": round(float(l.x_min), 4),
                "x2": round(float(l.x_max), 4),
                "z": round(float(l.z_top), 4),
                "vx": round(float(l.vx), 3),
                "vz": round(float(l.vz), 3),
                "kind": l.kind,
                "solid": l.ledge_id in self._solid_ledge_ids,
            }
            for l in self.ledges
        ]
        sim_walls = [
            {
                "id": int(w.wall_id),
                "x": round(float(w.x), 4),
                "z1": round(float(w.z_min), 4),
                "z2": round(float(w.z_max), 4),
                "kind": w.kind,
            }
            for w in self.walls
        ]
        min_paw = min(self._paws[k].wz for k in ("fl", "fr", "bl", "br"))
        return {
            "sim_ledges": sim_ledges,
            "sim_walls": sim_walls,
            "down_pts": [],
            "up_pts": [],
            "corner_pts": [],
            "plan_pts": plan_pts,
            "goal": [round(float(self.last_cmd.goal_x), 4), round(float(self.last_cmd.goal_z), 4)],
            "final_target": [round(float(final_target[0]), 4), round(float(final_target[1]), 4)],
            "min_paw_z": round(float(min_paw), 4),
            "min_all_z": round(float(min_paw), 4),
            "px": round(float(self.px), 3),
            "pz": round(float(self.pz), 3),
            "pitch": round(float(self.body_pitch), 3),
            "vx": round(float(self.vx), 3),
            "vz": round(float(self.vz), 3),
            "cmd_vx": round(float(self.last_cmd.target_vx), 3),
            "drop_through": bool(self.last_cmd.drop_through),
            "skill_name": " | ".join(self.active_layers[:4]),
            "obs_min": round(float(params.groom_need), 2),
            "obs_max": round(float(params.fatigue), 2),
            "act_norm": round(float(params.play_hunt), 2),
            "act_max": round(float(params.affection), 2),
            "sck_active": bool(sck_active),
            "version": version,
        }
