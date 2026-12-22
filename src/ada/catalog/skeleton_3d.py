"""Ada v0.6.0 Full 3D Fox-Kitten Skeleton + 6-Layer Priority Stack + 24 Blendshapes Engine (60 Hz).

Implements Section 0's exact 6-layer priority hierarchy:
  L1 Reflex (F01–F17, S10: 3-stage twisting cat righting, parachute, edge catch, startle pop)
  L2 Ragdoll / External (SCRUFF_DANGLE pendulum, T05 claw-hang pendulum, F13 bounce)
  L3 Action (S01–S23 jumps/wall-kick/wall-run/clamber, T01–T15 climb/slide/squeeze, G01–G16 transitions, grooming)
  L4 Locomotion (Y01–Y09 exact phase-offset & duty-cycle gaits + H01–H29 modifiers)
  L5 Posture (D01–D28 full 3D spine roll/yaw/arch postures)
  L6 Additive (M01–M23 breathing, sigh, ear->eye->head->spine look chain, pupils, 3rd lid, whiskers, blep, skin ripple)

Exports both full 3D skeleton + 24 blendshapes (`rig3d`) for native macOS SceneKit / `.usdz` rendering
AND backwards-compatible 2D `bodies`/`sites` for `--renderer 2d`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import random
from typing import Any

from ada.catalog.definitions import (
    BodyParams,
    GAIT_CATALOG,
    POSTURE_CATALOG,
    GaitSpec,
    PostureSpec,
)
from ada.sim.world import LedgeSurface, WallSurface

GRAVITY = 9.40
MAX_LEAP_DZ = 0.56
MAX_LEAP_DX = 0.92


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def solve_2bone_ik_2d(
    hx: float, hz: float, tx: float, tz: float, l1: float, l2: float, bend_dir: float
) -> tuple[float, float, float, float]:
    dx, dz = tx - hx, tz - hz
    raw = math.hypot(dx, dz)
    dist = _clamp(raw, abs(l1 - l2) + 0.006, l1 + l2 - 0.003)
    ux, uz = (0.0, -1.0) if raw < 1e-5 else (dx / raw, dz / raw)
    ex, ez = hx + ux * dist, hz + uz * dist
    cos_a = _clamp((l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist), -1.0, 1.0)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    px1, pz1 = -uz, ux
    px2, pz2 = uz, -ux
    nx, nz = (px1, pz1) if (px1 * bend_dir >= px2 * bend_dir) else (px2, pz2)
    return hx + l1 * (ux * cos_a + nx * sin_a), hz + l1 * (uz * cos_a + nz * sin_a), ex, ez


@dataclass
class CatalogCommand:
    """Unified multi-layer command emitted by FoxCatDirector each 60Hz tick."""

    # Layer 5 — Base posture (D01–D28)
    posture_id: str = "D06"

    # Layer 4 — Locomotion gait (Y01–Y09) & modifier (H01–H29)
    gait_id: str = ""                 # "" when stationary, else Y01..Y09
    loco_mod_id: str = ""             # e.g. H04, H05, H10, H11, H12, H13, H21, H22, H26
    target_vx: float = 0.0
    facing_hint: float = 1.0
    view_yaw_target: float = 0.0      # -1 (left profile), 0 (front), +1 (right profile)

    # Layer 3 — Explicit action / transition / climb / jump
    transition_id: str = ""           # G01..G16
    transition_phase: float = 0.0     # 0..1
    action_id: str = ""               # GROOM_PAW | GROOM_EAR | GROOM_CHEST | BAT_CURSOR | T01..T15 | S01..S23
    action_phase: float = 0.0
    drop_through: bool = False

    # Ballistic jump / wall-kick / wall-run triggers
    launch_trigger: bool = False
    launch_kind: str = "S04"          # S04/S06/S07/S08/S09/S10/S11/S13/S14
    launch_target_x: float = 0.0
    launch_target_z: float = 0.0
    wall_kick_armed: bool = False
    wall_kick_wall_x: float = 0.0
    wall_kick_dest_x: float = 0.0
    wall_kick_dest_z: float = 0.0
    wall_run_armed: bool = False      # S14: 2-4 vertical wall-run steps before kicking off!

    # Layer 6 — Additive focus & expression hints
    look_x: float = 2.5
    look_z: float = 0.5
    sound_x: float | None = None
    head_tilt_bias: float = 0.0
    expression: str = "normal"        # normal | happy | curious | surprised | sleepy | wide | yawn
    ear_mode: str = "normal"          # normal | perk | airplane | sleepy | twitch_l | twitch_r
    micro_anim: str = "none"          # none | groom | groom_ear | groom_chest | bat | wiggle | yawn | shake | purr | knead | tap
    micro_phase: float = 0.0
    goal_x: float = 2.5
    goal_z: float = 0.25


@dataclass
class _Paw3D:
    x: float
    y: float   # depth (+ toward camera, - away)
    z: float   # vertical up
    stepping: bool = False
    step_t: float = 0.0
    start_x: float = 0.0
    start_z: float = 0.0
    end_x: float = 0.0
    end_z: float = 0.0
    lift_h: float = 0.036
    contact: bool = True
    claw_out: float = 0.0
    toe_spread: float = 0.0


class FoxKittenSkeleton3D:
    """60 Hz Full 3D Anatomical Fox-Kitten Physics & 6-Layer Rig Solver."""

    def __init__(self, start_x: float = 2.6, start_z: float = 0.55) -> None:
        self.px = start_x
        self.pz = start_z
        self.vx = 0.0
        self.vz = 0.0
        self.prev_vx = 0.0
        self.facing = 1.0
        self.time = 0.0
        self.rng = random.Random(108)

        # 3D body angles (support full roll, pitch, yaw, and 3-stage righting torsion!)
        self.body_pitch = 0.0
        self.body_roll = 0.0          # 0=upright, pi/2=side, pi=belly-up
        self.front_roll = 0.0         # independent front-half twist (F07!)
        self.hind_roll = 0.0          # independent hind-half twist (F08!)
        self.body_yaw = 0.0           # smooth continuous 3D turn angle (-pi..pi)
        self.roll_vel = 0.0

        # Grounding & surface tracking
        self.grounded = False
        self.air_time = 0.0
        self.fall_start_z = start_z
        self.surface_z = 0.0
        self.standing_ledge: LedgeSurface | None = None
        self.land_impact = 0.0
        self.land_spring = 0.0
        self.land_spring_v = 0.0

        # External control / ragdoll / claw-hang (Layer 2)
        self.is_grabbed = False
        self.grab_x = start_x
        self.grab_z = start_z
        self._dangle_angle = 0.0
        self._dangle_vel = 0.0
        self.claw_hang_timer = 0.0
        self.claw_hang_x = 0.0
        self.claw_hang_z = 0.0

        # Parkour & jump machines (Layer 3)
        self.pounce_stage = 0          # 0=none, 1=crouch/S04, 2=air/S05, 3=land/S15
        self._pounce_timer = 0.0
        self._queued_cmd: CatalogCommand | None = None
        self.wall_kick_timer = 0.0
        self.wall_kick_cooldown = 0.0
        self.wall_kick_side = 0.0
        self._wall_kick_wall_x = 0.0
        self._wall_kick_dest: tuple[float, float] | None = None
        self._armed_wall_kick: tuple[float, float, float, bool] | None = None
        self.wall_run_timer = 0.0      # S14: 2-4 vertical wall-run steps!
        self.clamber_timer = 0.0       # S18/S19: short-jump front-paw catch + hind scramble!
        self._clamber_edge: tuple[float, float] | None = None
        self._clamber_dest: tuple[float, float] | None = None

        # Reflex tracking (Layer 1)
        self.righting_stage = 0        # 0=none, 1=F06 head, 2=F07 front twist, 3=F08 hind twist, 4=F09/F10 prep
        self.startle_puff = 0.0        # 0..1 fur piloerection decay
        self.edge_wobble = 0.0

        # Smoothly morphed posture state (Layer 5)
        self._pelvis_h = 0.142
        self._chest_h = 0.152
        self._spine_len = 0.120
        self._spine_arch = 0.0
        self._spine_yaw = 0.0
        self._head_dx = 0.044
        self._head_dz = 0.090
        self._belly_sag = 0.0
        self._loaf_blend = 0.0

        # Layer 6 continuous living micro-clocks (M01–M23)
        self._gait_phase = 0.0
        self._breath_phase = 0.0
        self._sigh_timer = self.rng.uniform(14.0, 26.0)
        self._sigh_env = 0.0
        self._blink_timer = 2.6
        self._blink_dur = 0.15
        self._blink_rem = 0.0
        self._slow_blink_rem = 0.0
        self._ear_twitch_timer = 3.5
        self._ear_twitch_rem = 0.0
        self._ear_twitch_side = 0      # 0=left, 1=right
        self._skin_ripple_timer = self.rng.uniform(16.0, 32.0)
        self._skin_ripple_env = 0.0
        self._blep_timer = self.rng.uniform(22.0, 48.0)
        self._blep_rem = 0.0           # M21: cute forgotten tongue tip!
        self._lip_lick_rem = 0.0       # M20
        self._nose_twitch_phase = 0.0

        # Chained look tracking (M05/M06: ear -> eye -> head -> neck -> spine!)
        self._ear_l_yaw = 0.0
        self._ear_r_yaw = 0.0
        self._ear_l_pitch = 0.0
        self._ear_r_pitch = 0.0
        self._eye_yaw = 0.0
        self._eye_pitch = 0.0
        self._head_pitch = 0.0
        self._head_yaw = 0.0
        self._head_roll = 0.0
        self._neck_yaw = 0.0
        self._jaw_open = 0.0
        self._tongue_out = 0.0

        # 4 independent 3D paws
        self._paws: dict[str, _Paw3D] = {
            "paw_fl": _Paw3D(start_x + 0.06, +0.036, 0.0),
            "paw_fr": _Paw3D(start_x + 0.05, -0.036, 0.0),
            "paw_bl": _Paw3D(start_x - 0.06, +0.038, 0.0),
            "paw_br": _Paw3D(start_x - 0.05, -0.038, 0.0),
        }
        self._prev_gait_in_stance = {"paw_fl": True, "paw_fr": True, "paw_bl": True, "paw_br": True}
        self._front_print_x = {"paw_fl": start_x + 0.06, "paw_fr": start_x + 0.05}

        # 14-segment 3D Verlet Fox Tail (tail_01..tail_14!)
        self.tail_count = 14
        self._tail_pts: list[list[float]] = [
            [start_x - 0.07 - i * 0.022, 0.0, start_z + 0.02 + i * 0.012] for i in range(self.tail_count)
        ]
        self._tail_prev: list[list[float]] = [list(p) for p in self._tail_pts]

        # World caches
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

    def set_mouse_grab(self, active: bool, x: float, z: float) -> None:
        if active and not self.is_grabbed:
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
            # Toss rotation impulse if flung swiftly!
            if abs(self.vx) > 1.2:
                self.roll_vel = _clamp(self.vx * 2.2, -5.0, 5.0)
        self.is_grabbed = active
        self.grab_x = x
        self.grab_z = z

    def apply_poke_impulse(self, vx_imp: float, vz_imp: float, startle: bool = False) -> None:
        self.vx += _clamp(vx_imp, -2.2, 2.2)
        self.vz += _clamp(vz_imp, -0.8, 2.6)
        if vz_imp > 0.4:
            self.grounded = False
            self.standing_ledge = None
            self.fall_start_z = self.pz
        if startle:
            self.startle_puff = 1.0

    def trigger_slow_blink(self) -> None:
        """M11: Slow affectionate trust blink."""
        self._slow_blink_rem = 0.58

    def trigger_blep(self, dur: float = 3.5) -> None:
        """M21: Cute forgotten tongue-tip blep."""
        self._blep_rem = dur

    def trigger_lip_lick(self) -> None:
        """M20: Quick swallow & lip lick."""
        self._lip_lick_rem = 0.45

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
        # S11 Fox snow-pounce uses a higher playful vertical arc!
        clearance = 0.24 if kind == "S11" else (0.14 if dz >= 0.02 else 0.12)
        apex_dz = max(0.13, dz + clearance)
        vz = _clamp(math.sqrt(2.0 * GRAVITY * apex_dz), 1.85, 3.65)
        t_up = vz / GRAVITY
        t_down = math.sqrt(2.0 * max(0.06, apex_dz - dz) / GRAVITY)
        t_flight = max(0.24, t_up + t_down)
        vx = _clamp(dx / t_flight, -1.95, 1.95)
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
        self.active_layers = []

        # Smooth facing & 3D body yaw (supports full 360° circling G09 & smooth turn H07!)
        if cmd.launch_trigger and abs(cmd.launch_target_x - self.px) > 0.05:
            self.facing = 1.0 if cmd.launch_target_x >= self.px else -1.0
        elif abs(cmd.target_vx) > 0.07 and cmd.loco_mod_id != "H05":
            self.facing = 1.0 if cmd.target_vx > 0 else -1.0
        elif abs(cmd.facing_hint) > 0.5 and self.grounded:
            self.facing = 1.0 if cmd.facing_hint >= 0 else -1.0

        # Target 3D yaw: 0 rad = +X right profile, pi/2 = facing user front, pi = -X left profile
        if cmd.transition_id == "G09":
            # G09: Pre-sleep 1-2 circling turns before lying down!
            target_yaw = (cmd.transition_phase * 2.0 * math.pi * 1.5) % (2.0 * math.pi)
            self.body_yaw = _lerp(self.body_yaw, target_yaw, min(1.0, dt * 10.0))
        else:
            # Map view_yaw_target (-1 left, 0 front, +1 right) into clean 3D yaw angle
            # +1 -> 0.18 rad (slight 3/4 right), 0 -> pi/2 (cute front view), -1 -> pi - 0.18 (3/4 left)
            vy = _clamp(cmd.view_yaw_target, -1.0, 1.0)
            target_yaw = (1.0 - vy) * (math.pi * 0.5)
            # Keep slight 3/4 readability in side profiles (never razor-flat)
            if abs(vy) > 0.85:
                target_yaw = 0.22 if vy > 0 else (math.pi - 0.22)
            diff_y = _wrap(target_yaw - self.body_yaw)
            self.body_yaw = _wrap(self.body_yaw + diff_y * min(1.0, dt * 9.5))

        # ==================================================================
        # LAYER 2 — External Control / Ragdoll / Claw-Hang (Overrides L3–L5)
        # ==================================================================
        if self.is_grabbed:
            self.active_layers.append("L2:SCRUFF_DANGLE")
            prev_px, prev_pz = self.px, self.pz
            self.px = _lerp(self.px, _clamp(self.grab_x, 0.15, screen_w - 0.15), min(1.0, dt * 22.0))
            self.pz = _lerp(self.pz, _clamp(self.grab_z - 0.07, 0.16, screen_h - 0.20), min(1.0, dt * 22.0))
            self.vx = (self.px - prev_px) / max(dt, 1e-4)
            self.vz = (self.pz - prev_pz) / max(dt, 1e-4)
            self.grounded = False
            self.standing_ledge = None
            self._solid_ledge_ids.clear()
            self.air_time += dt
            ang_acc = -24.0 * math.sin(self._dangle_angle) - 4.0 * self._dangle_vel - _clamp(self.vx * 3.8, -14.0, 14.0)
            self._dangle_vel += ang_acc * dt
            self._dangle_angle = _clamp(self._dangle_angle + self._dangle_vel * dt, -0.78, 0.78)
            self.body_pitch = self._dangle_angle * 0.50
            self.body_roll = _lerp(self.body_roll, 0.0, min(1.0, dt * 8.0))
            self.front_roll = self.hind_roll = self.body_roll
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.05)
            self._solve_3d_skeleton_and_micros(dt, cmd, params)
            return

        # T05: Claw-hang pendulum off a vertical UI edge before vaulting or dropping!
        if self.claw_hang_timer > 0.0:
            self.active_layers.append("L2:T05_CLAW_HANG")
            self.claw_hang_timer -= dt
            ang_acc = -20.0 * math.sin(self._dangle_angle) - 3.6 * self._dangle_vel
            self._dangle_vel += ang_acc * dt
            self._dangle_angle = _clamp(self._dangle_angle + self._dangle_vel * dt, -0.45, 0.45)
            self.px = self.claw_hang_x + math.sin(self._dangle_angle) * 0.05
            self.pz = self.claw_hang_z - 0.09
            self.vx = 0.0
            self.vz = 0.0
            if self.claw_hang_timer <= 0.0:
                # Pull up cleanly (S19) onto the shelf!
                self._clamber_edge = (self.claw_hang_x, self.claw_hang_z)
                self._clamber_dest = (self.claw_hang_x + self.facing * 0.14, self.claw_hang_z)
                self.clamber_timer = 0.20
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_3d_skeleton_and_micros(dt, cmd, params)
            return

        # ==================================================================
        # LAYER 3 — Active Parkour Sub-States (S14 Wall-Run, S13 Wall-Kick, S18/S19 Vault)
        # ==================================================================
        if self.wall_run_timer > 0.0:
            # S14: 2-4 crisp vertical steps up a UI divider wall before kicking off!
            self.active_layers.append("L3:S14_WALL_RUN")
            self.wall_run_timer -= dt
            self.px = _lerp(self.px, self._wall_kick_wall_x - self.wall_kick_side * 0.06, min(1.0, dt * 26.0))
            self.vz = 1.45
            self.pz += self.vz * dt
            self.vx = 0.0
            self.body_pitch = _lerp(self.body_pitch, -1.05 * self.wall_kick_side, min(1.0, dt * 20.0))
            if self.wall_run_timer <= 0.0:
                self.wall_kick_timer = 0.09  # transition straight into S13 wall-kick!
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_3d_skeleton_and_micros(dt, cmd, params)
            return

        if self.wall_kick_timer > 0.0:
            self.active_layers.append("L3:S13_WALL_KICK")
            self.wall_kick_timer -= dt
            kick_dir = -self.wall_kick_side
            self.facing = kick_dir
            self.px = _lerp(self.px, self._wall_kick_wall_x - self.wall_kick_side * 0.065, min(1.0, dt * 28.0))
            self.vx = 0.0
            self.vz = max(-0.08, self.vz * 0.72)
            self.body_pitch = _lerp(self.body_pitch, -0.58 * kick_dir, min(1.0, dt * 24.0))
            if self.wall_kick_timer <= 0.0:
                if self._wall_kick_dest is not None:
                    kvx, kvz = self._compute_ballistic_launch(
                        self._wall_kick_dest[0], self._wall_kick_dest[1], kind="S13", max_dz=0.72, max_dx=1.00
                    )
                    if abs(kvx) < 0.58 or kvx * kick_dir < 0:
                        kvx = kick_dir * max(0.76, abs(kvx))
                else:
                    kvx, kvz = kick_dir * 1.18, 2.85
                self.vx, self.vz = kvx, kvz
                self.pounce_stage = 2
                self.wall_kick_cooldown = 0.34
                self._wall_kick_dest = None
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_3d_skeleton_and_micros(dt, cmd, params)
            return

        if self.clamber_timer > 0.0 and self._clamber_dest is not None:
            self.active_layers.append("L3:S18_S19_VAULT")
            self.clamber_timer -= dt
            tx, tz = self._clamber_dest
            self.px = _lerp(self.px, tx, min(1.0, dt * 11.5))
            self.pz = _lerp(self.pz, tz + 0.142, min(1.0, dt * 13.5))
            self.vx = (tx - self.px) * 3.5
            self.vz = max(0.15, (tz + 0.142 - self.pz) * 5.0)
            self.body_pitch = _lerp(self.body_pitch, -0.28 * self.facing, min(1.0, dt * 15.0))
            if self.clamber_timer <= 0.0 or (self.pz >= tz + 0.125 and abs(self.px - tx) < 0.06):
                self.clamber_timer = 0.0
                self._clamber_edge = None
                self._clamber_dest = None
                self.vz = 0.0
                self.grounded = True
                self.pounce_stage = 3
                self._pounce_timer = 0.14
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._solve_3d_skeleton_and_micros(dt, cmd, params)
            return

        # ==================================================================
        # LAYER 3 — Ballistic Jump Launch State Machine (S04–S12)
        # ==================================================================
        if self.pounce_stage == 0 and cmd.launch_trigger and self.grounded:
            if cmd.launch_kind == "S10":
                # S10: Instant vertical startle pop!
                self.vx = _clamp((cmd.launch_target_x - self.px) * 0.8, -0.7, 0.7)
                self.vz = 2.35
                self.startle_puff = 1.0
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
            elif cmd.launch_kind in ("S07", "S08"):
                # Flowing gap-hop / casual hop with zero stop!
                lvx, lvz = self._compute_ballistic_launch(cmd.launch_target_x, cmd.launch_target_z, kind=cmd.launch_kind)
                self.vx, self.vz = lvx, lvz
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
            else:
                # S04 crouch coil -> ballistic launch
                self.pounce_stage = 1
                self._pounce_timer = 0.13
                self._queued_cmd = cmd
                if cmd.wall_kick_armed:
                    self._armed_wall_kick = (
                        cmd.wall_kick_wall_x, cmd.wall_kick_dest_x, cmd.wall_kick_dest_z, cmd.wall_run_armed
                    )
                else:
                    self._armed_wall_kick = None

        elif self.pounce_stage == 1:
            self.active_layers.append("L3:S04_LAUNCH_COIL")
            self._pounce_timer -= dt
            self.vx *= max(0.0, 1.0 - 14.0 * dt)
            if self._pounce_timer <= 0.0:
                q = self._queued_cmd or cmd
                lvx, lvz = self._compute_ballistic_launch(q.launch_target_x, q.launch_target_z, kind=q.launch_kind)
                self.vx, self.vz = lvx, lvz
                self.grounded = False
                self.standing_ledge = None
                self.fall_start_z = self.pz
                self.pounce_stage = 2
                self._queued_cmd = None
        elif self.pounce_stage == 3:
            self.active_layers.append("L3:S15_LAND_ABSORB")
            self._pounce_timer -= dt
            if self._pounce_timer <= 0.0:
                self.pounce_stage = 0

        # ==================================================================
        # Core Physics Translation + L1 Cat Righting Reflex (F06–F10)
        # ==================================================================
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
                    # F02: Edge wobble reflex if standing precariously near edge!
                    edge_dist = min(self.px - live_l.x_min, live_l.x_max - self.px)
                    if edge_dist < 0.05 and abs(self.vx) < 0.15 and cmd.posture_id != "D26":
                        self.edge_wobble = 1.0 - edge_dist / 0.05
                        self.active_layers.append("L1:F02_EDGE_BALANCE")
                else:
                    self.standing_ledge = None
                    if self.surface_z > 0.03:
                        self.grounded = False
                        self.fall_start_z = self.pz

            if self.grounded:
                desired_vx = cmd.target_vx + carry_vx
                # H04 hard brake friction slide or smooth crisp start H01
                accel = 7.0 if cmd.loco_mod_id == "H04" else (12.0 if abs(cmd.target_vx) > 0.05 else 15.5)
                self.prev_vx = self.vx
                self.vx = _lerp(self.vx, desired_vx, min(1.0, dt * accel))
                self.px += self.vx * dt
                self.vz = carry_vz
                self.pz = self.surface_z + 0.142
                self.air_time = 0.0
                self.land_impact = max(0.0, self.land_impact - dt * 3.8)
        else:
            # Airborne flight + Layer 1 Cat Righting Reflex (F06 -> F07 -> F08 -> F09 / F10)!
            self.air_time += dt
            self.land_impact = 0.0
            if self.pounce_stage == 2:
                self.active_layers.append("L3:S05_AIR_FLIGHT")
            if self.pounce_stage == 2 and abs(cmd.target_vx) > 0.05:
                self.vx = _lerp(self.vx, cmd.target_vx, min(1.0, dt * 0.90))
            self.vz -= GRAVITY * dt
            self.px += self.vx * dt
            self.pz += self.vz * dt

            # --- LAYER 1: Real 3-Stage Cat Righting Reflex (F06-F10)! ---
            drop_dist = max(0.0, self.fall_start_z - self.pz)
            if abs(self.body_roll) > 0.35 or abs(self.roll_vel) > 0.5:
                self.body_roll = _wrap(self.body_roll + self.roll_vel * dt)
                self.roll_vel *= max(0.0, 1.0 - 4.0 * dt)
                if self.air_time > 0.06 and (self.pz - self.surface_z) > 0.24:
                    # F06 (head horizon) -> F07 (front half twists FIRST!) -> F08 (hind half catches up!)
                    self.front_roll = _lerp(self.front_roll, 0.0, min(1.0, dt * 11.0))
                    if abs(self.front_roll) < 0.65:
                        self.hind_roll = _lerp(self.hind_roll, 0.0, min(1.0, dt * 9.0))
                        self.righting_stage = 3
                        self.active_layers.append("L1:F08_RIGHTING_HIND")
                    else:
                        self.righting_stage = 2
                        self.active_layers.append("L1:F07_RIGHTING_FRONT")
                    self.body_roll = 0.5 * (self.front_roll + self.hind_roll)
                else:
                    self.righting_stage = 1
                    self.active_layers.append("L1:F06_RIGHTING_HEAD")
            elif self.vz < -2.4 and drop_dist > 0.85:
                # F10: High-drop parachute spread!
                self.righting_stage = 4
                self.active_layers.append("L1:F10_PARACHUTE")
            elif self.vz < -0.6 and (self.pz - self.surface_z) < 0.35:
                # F09: Arched landing prep!
                self.righting_stage = 4
                self.active_layers.append("L1:F09_LAND_PREP")

            # Vertical Wall-Run (S14) & Wall-Kick (S13) triggers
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
                    if do_wall_run:
                        self.wall_run_timer = 0.22  # S14: 2-4 crisp vertical steps before wall-kick!
                    else:
                        self.wall_kick_timer = 0.10

            # S18/S19: Short-jump rim catch -> front paws hook & hind scramble vault!
            if self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0 and not cmd.drop_through and self.air_time > 0.10 and self.vz < 0.75:
                chest_z = self.pz + 0.01
                for l in self.ledges:
                    near_l = abs(self.px - l.x_min) < 0.12 and self.facing > 0
                    near_r = abs(self.px - l.x_max) < 0.12 and self.facing < 0
                    if (near_l or near_r) and (l.z_top - 0.14 <= chest_z <= l.z_top + 0.04):
                        edge_x = l.x_min if near_l else l.x_max
                        dest_x = (l.x_min + 0.13) if near_l else (l.x_max - 0.13)
                        self._clamber_edge = (edge_x, l.z_top)
                        self._clamber_dest = (dest_x, l.z_top)
                        self.clamber_timer = 0.20
                        break

            # Swept one-way ledge landing (F14 uneven paw heights supported!)
            new_base_z = self.pz - 0.142
            if self.vz <= 0.0 and not cmd.drop_through and self.clamber_timer <= 0.0 and self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0:
                landed_l: LedgeSurface | None = None
                landed_z = -1.0
                for l in self.ledges:
                    if (l.x_min - 0.04) <= self.px <= (l.x_max + 0.04):
                        if prev_base_z >= l.z_top - 0.025 and new_base_z <= l.z_top:
                            if l.z_top > landed_z:
                                landed_z, landed_l = l.z_top, l
                if landed_l is not None:
                    self._on_land(landed_z, landed_l)
                elif new_base_z <= 0.0:
                    self._on_land(0.0, None)
            elif new_base_z <= 0.0:
                self._on_land(0.0, None)

        # Screen boundaries
        if self.px < 0.16:
            self.px, self.vx = 0.16, abs(self.vx) * 0.30
        elif self.px > screen_w - 0.16:
            self.px, self.vx = screen_w - 0.16, -abs(self.vx) * 0.30
        if self.pz > screen_h - 0.22:
            self.pz, self.vz = screen_h - 0.22, min(0.0, -abs(self.vz) * 0.20)

        # Landing cushion spring-damper (S15 soft / S16 hard)
        sp_acc = -140.0 * self.land_spring - 16.0 * self.land_spring_v
        self.land_spring_v += sp_acc * dt
        self.land_spring = _clamp(self.land_spring + self.land_spring_v * dt, -0.060, 0.025)

        # Solid ledges set
        base_z = self.pz - 0.142
        self._solid_ledge_ids = {
            l.ledge_id
            for l in self.ledges
            if (not cmd.drop_through and base_z >= l.z_top - 0.02 and self.vz <= 0.25)
            or (self.standing_ledge is not None and l.ledge_id == self.standing_ledge.ledge_id)
        }
        if not self.grounded:
            self.surface_z, _ = self.highest_surface_under(self.px, base_z + 0.02)

        # Update BodyParams kinematics
        params.speed = math.hypot(self.vx, self.vz)
        params.accel = (self.vx - self.prev_vx) / max(dt, 1e-4)

        self._solve_3d_skeleton_and_micros(dt, cmd, params)

    def _on_land(self, z_surf: float, ledge: LedgeSurface | None) -> None:
        impact = _clamp(-self.vz / 3.4, 0.0, 1.0)
        self.land_impact = impact
        self.land_spring_v = -0.92 * impact
        self.pz = z_surf + 0.142
        self.surface_z = z_surf
        self.standing_ledge = ledge
        self.vz = ledge.vz if ledge is not None else 0.0
        # S17: keep momentum if actively running, else cushion smoothly
        self.vx *= 0.82 if abs(self.last_cmd.target_vx) > 0.45 else 0.50
        self.grounded = True
        self._armed_wall_kick = None
        self.body_roll = self.front_roll = self.hind_roll = 0.0
        self.roll_vel = 0.0
        if self.pounce_stage == 2:
            self.pounce_stage = 3
            self._pounce_timer = 0.15

    # ------------------------------------------------------------------
    # Full 3D Spine + Neck + Digitigrade Z-Leg IK + 14-Segment Verlet Tail + 24 Blendshapes
    # ------------------------------------------------------------------
    def _solve_3d_skeleton_and_micros(self, dt: float, cmd: CatalogCommand, params: BodyParams) -> None:
        f = self.facing
        t = self.time
        spec: PostureSpec = POSTURE_CATALOG.get(cmd.posture_id, POSTURE_CATALOG["D06"])

        # Track active layers cleanly for Debug HUD!
        if cmd.action_id:
            self.active_layers.append(f"L3:{cmd.action_id}")
        elif cmd.transition_id:
            self.active_layers.append(f"L3:{cmd.transition_id}")
        if cmd.gait_id and self.grounded and abs(self.vx) > 0.06:
            mod_sfx = f"+{cmd.loco_mod_id}" if cmd.loco_mod_id else ""
            self.active_layers.append(f"L4:{cmd.gait_id}{mod_sfx}")
        self.active_layers.append(f"L5:{spec.id}")

        # --- Layer 6 Micro-Clocks (M01–M23) ---
        active_micros: list[str] = []
        breath_hz = 0.28 + 0.42 * params.arousal + (0.25 if params.speed > 0.5 else 0.0)
        if spec.id in ("D12", "D16", "D20", "D21", "D25"):
            breath_hz = 0.22
        self._breath_phase = (self._breath_phase + 2.0 * math.pi * breath_hz * dt) % (2.0 * math.pi)
        active_micros.append("M02" if breath_hz > 0.55 else "M01")

        # M22: Occasional deep relaxed sigh!
        self._sigh_timer -= dt
        if self._sigh_timer <= 0.0 and self.grounded and params.speed < 0.1:
            self._sigh_env = 1.0
            self._sigh_timer = self.rng.uniform(16.0, 32.0)
        if self._sigh_env > 0.0:
            self._sigh_env = max(0.0, self._sigh_env - dt * 0.65)
            active_micros.append("M22")
        breath_val = 0.5 + 0.5 * math.sin(self._breath_phase) + 0.45 * math.sin(self._sigh_env * math.pi)

        # M10 Normal blink & M11 Slow trust blink
        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            self._blink_dur = 0.15 if params.fatigue < 0.72 else 0.34
            self._blink_rem = self._blink_dur
            self._blink_timer = self.rng.uniform(2.6, 5.8)
        blink_val = 0.0
        if self._slow_blink_rem > 0.0:
            self._slow_blink_rem = max(0.0, self._slow_blink_rem - dt)
            blink_val = math.sin((self._slow_blink_rem / 0.58) * math.pi)
            active_micros.append("M11")
        elif self._blink_rem > 0.0:
            self._blink_rem = max(0.0, self._blink_rem - dt)
            blink_val = math.sin((self._blink_rem / max(0.05, self._blink_dur)) * math.pi)
            active_micros.append("M10")

        # M15: Single-ear independent twitch
        self._ear_twitch_timer -= dt
        if self._ear_twitch_timer <= 0.0:
            self._ear_twitch_rem = 0.22
            self._ear_twitch_side = 0 if self.rng.random() < 0.5 else 1
            self._ear_twitch_timer = self.rng.uniform(3.2, 7.8)
        if self._ear_twitch_rem > 0.0:
            self._ear_twitch_rem = max(0.0, self._ear_twitch_rem - dt)
            active_micros.append("M15")

        # M19: Dorsal skin ripple
        self._skin_ripple_timer -= dt
        if self._skin_ripple_timer <= 0.0 and self.grounded:
            self._skin_ripple_env = 1.0
            self._skin_ripple_timer = self.rng.uniform(18.0, 38.0)
        if self._skin_ripple_env > 0.0:
            self._skin_ripple_env = max(0.0, self._skin_ripple_env - dt * 2.8)
            active_micros.append("M19")

        # M21: Occasional adorable forgotten blep tongue when relaxed/groomed!
        self._blep_timer -= dt
        if self._blep_timer <= 0.0 and self.grounded and spec.id in ("D06", "D07", "D12", "D14", "D20"):
            if self.rng.random() < 0.35:
                self._blep_rem = self.rng.uniform(2.5, 5.5)
            self._blep_timer = self.rng.uniform(24.0, 50.0)
        if self._blep_rem > 0.0:
            self._blep_rem = max(0.0, self._blep_rem - dt)
            active_micros.append("M21")

        # M20: Lip lick
        if self._lip_lick_rem > 0.0:
            self._lip_lick_rem = max(0.0, self._lip_lick_rem - dt)
            active_micros.append("M20")

        # --- Target Spine & Posture Parameters (Layer 5 + Layer 3/4 Overrides) ---
        tgt_pelvis_h = spec.pelvis_h
        tgt_chest_h = spec.chest_h
        tgt_spine_len = spec.spine_len
        tgt_arch = spec.spine_arch
        tgt_roll = spec.spine_roll
        tgt_syaw = spec.spine_yaw
        tgt_pitch = spec.body_pitch
        tgt_hdx = spec.head_dx
        tgt_hdz = spec.head_dz
        tgt_belly = spec.belly_sag
        tgt_loaf = spec.loaf_blend

        # Layer 3 Transitions (G01–G16)
        tr = cmd.transition_id
        tp = cmd.transition_phase
        if tr == "G12":
            # Play-bow front stretch!
            s = math.sin(tp * math.pi)
            tgt_pelvis_h = 0.145 + 0.040 * s
            tgt_chest_h = 0.148 - 0.072 * s
            tgt_spine_len = 0.122 + 0.038 * s
            tgt_arch = -0.025 * s
            tgt_hdx, tgt_hdz = 0.056, 0.062
        elif tr == "G13":
            # Halloween arched-back stretch on tiptoes!
            s = math.sin(tp * math.pi)
            tgt_pelvis_h = 0.155 + 0.025 * s
            tgt_chest_h = 0.160 + 0.026 * s
            tgt_spine_len = 0.116 - 0.026 * s
            tgt_arch = 0.052 * s
        elif tr == "G07":
            # 180-deg playful roll-over across back!
            tgt_pelvis_h, tgt_chest_h = 0.062, 0.064
            tgt_roll = tp * math.pi * 2.0
        elif tr == "G15":
            # Quivering full side stretch!
            s = math.sin(tp * math.pi)
            quiv = math.sin(t * 36.0) * 0.004 * s
            tgt_pelvis_h, tgt_chest_h = 0.054, 0.056
            tgt_spine_len = 0.130 + 0.035 * s + quiv
            tgt_roll = 1.48
        elif tr == "G16":
            # Supine C-twist stretch!
            s = math.sin(tp * math.pi)
            tgt_pelvis_h, tgt_chest_h = 0.060, 0.064
            tgt_roll = 2.95
            tgt_syaw = 0.55 * s
        elif tr == "G06":
            # Dramatic side plop!
            s = _smoothstep(tp)
            tgt_pelvis_h = _lerp(0.14, 0.058, s)
            tgt_chest_h = _lerp(0.15, 0.062, s)
            tgt_roll = 1.45 * s

        # Layer 3 Grooming / Stalk / Startle / Parkour overrides
        if self.pounce_stage == 1 or cmd.action_id == "S03":
            tgt_pelvis_h, tgt_chest_h, tgt_spine_len = 0.154, 0.094, 0.122
            tgt_hdx, tgt_hdz = 0.056, 0.070
        elif cmd.action_id == "GROOM_CHEST":
            dip = 0.5 + 0.5 * math.sin(cmd.micro_phase * math.pi * 2.0)
            tgt_hdx, tgt_hdz = 0.030, 0.052 - 0.014 * dip
        elif cmd.loco_mod_id == "H10" or self.startle_puff > 0.35:
            # H10 Crab-hop / S10 Startle arched spine!
            tgt_arch = max(tgt_arch, 0.048)
            tgt_pelvis_h = max(tgt_pelvis_h, 0.158)
            tgt_chest_h = max(tgt_chest_h, 0.162)
        elif cmd.loco_mod_id == "H13" or cmd.loco_mod_id == "H14":
            tgt_pelvis_h, tgt_chest_h = 0.095, 0.088
            tgt_spine_len = 0.134
        elif cmd.action_id == "T11":
            # Narrow squeeze!
            tgt_pelvis_h, tgt_chest_h = 0.088, 0.088
            tgt_spine_len = 0.146

        # Layer 4 Gait Spine Flex & Bob (Y01–Y09)
        gait: GaitSpec | None = GAIT_CATALOG.get(cmd.gait_id) if (self.grounded and cmd.gait_id) else None
        speed_rel = abs(self.vx - (self.standing_ledge.vx if self.standing_ledge else 0.0))
        if gait is not None and speed_rel > 0.04:
            freq = gait.freq_base + gait.freq_per_mps * speed_rel
            self._gait_phase = (self._gait_phase + freq * dt) % 1.0
            g_sin = math.sin(self._gait_phase * 2.0 * math.pi)
            tgt_spine_len += gait.spine_flex * g_sin
            tgt_arch += gait.spine_flex * 0.45 * max(0.0, -g_sin)
            bob = abs(g_sin) * (0.012 if gait.id in ("Y03", "Y04") else 0.022 if gait.id in ("Y05", "Y06", "Y07", "Y08", "Y09") else 0.006)
            tgt_pelvis_h += bob
            tgt_chest_h += bob * 1.15

        # Airborne sleek stretch / parachute F10 / landing arch F09
        if not self.grounded and not self.is_grabbed and self.wall_kick_timer <= 0.0 and self.wall_run_timer <= 0.0:
            vz_n = _clamp(self.vz / 2.8, -1.0, 1.0)
            tgt_pelvis_h = 0.136 - 0.014 * vz_n
            tgt_chest_h = 0.154 + 0.028 * vz_n
            tgt_spine_len = 0.132 + 0.016 * abs(vz_n)
            tgt_pitch = _clamp(-0.26 * vz_n * f, -0.35, 0.35)
            if self.righting_stage == 4:
                tgt_arch = 0.036

        # Apply smooth spring blending + breathing + landing spring!
        sp_dz = self.land_spring if self.grounded else 0.0
        b_dz = 0.004 * breath_val
        bl = min(1.0, dt * 11.0)
        self._pelvis_h = _lerp(self._pelvis_h, tgt_pelvis_h + sp_dz * 0.9 + b_dz * 0.6, bl)
        self._chest_h = _lerp(self._chest_h, tgt_chest_h + sp_dz * 1.15 + b_dz, bl)
        self._spine_len = _lerp(self._spine_len, tgt_spine_len, bl)
        self._spine_arch = _lerp(self._spine_arch, tgt_arch, bl)
        self._spine_yaw = _lerp(self._spine_yaw, tgt_syaw, bl)
        self._head_dx = _lerp(self._head_dx, tgt_hdx, bl)
        self._head_dz = _lerp(self._head_dz, tgt_hdz, bl)
        self._belly_sag = _lerp(self._belly_sag, tgt_belly, min(1.0, dt * 6.0))
        self._loaf_blend = _lerp(self._loaf_blend, tgt_loaf, min(1.0, dt * 6.5))
        if self.grounded:
            self.body_roll = _lerp(self.body_roll, tgt_roll, min(1.0, dt * 7.5))
            self.front_roll = self.hind_roll = self.body_roll
            self.body_pitch = _lerp(self.body_pitch, tgt_pitch, min(1.0, dt * 10.0))

        # --- Build 6-Joint 3D Spine (`pelvis`, `spine_1..4`, `chest`) ---
        base_z = self.surface_z if self.grounded else (self.pz - 0.142)
        # M03 subtle weight shift when standing calmly
        w_shift = math.sin(t * 0.55) * 0.006 if (self.grounded and speed_rel < 0.05) else 0.0
        half_sp = 0.5 * self._spine_len

        if self.is_grabbed:
            ang = self._dangle_angle
            chest_3d = [self.px, 0.0, base_z + self._chest_h]
            pelvis_3d = [self.px + math.sin(ang) * 0.098, 0.0, chest_3d[2] - math.cos(ang) * 0.098]
            head_3d = [chest_3d[0] + math.sin(ang * 0.25) * 0.015, 0.0, chest_3d[2] + 0.076]
        else:
            # Project spine along body_yaw so 3D turns & curls look genuinely volumetric!
            dir_x = math.cos(self.body_yaw)
            dir_y = math.sin(self.body_yaw) * 0.35  # gentle depth foreshortening
            pelvis_3d = [self.px - dir_x * half_sp + w_shift, -dir_y * half_sp, base_z + self._pelvis_h]
            chest_3d = [self.px + dir_x * half_sp + w_shift, dir_y * half_sp, base_z + self._chest_h]
            head_3d = [
                chest_3d[0] + dir_x * self._head_dx,
                chest_3d[1] + dir_y * self._head_dx + 0.012 * math.sin(self.body_yaw),
                chest_3d[2] + self._head_dz,
            ]

        # M08: Parallax head bob while measuring jump target (S01)!
        if cmd.action_id == "S01":
            head_3d[2] += math.sin(t * 9.0) * 0.012
            head_3d[0] += math.cos(t * 4.5) * 0.008
            active_micros.append("M08")

        # 6-point curved 3D spine with arch (`_spine_arch`) + horizontal C-curl (`_spine_yaw`) + 3-stage torsion!
        spine_pts: list[list[float]] = []
        spine_rolls: list[float] = []
        for idx in range(6):
            u = idx / 5.0
            sx = _lerp(pelvis_3d[0], chest_3d[0], u)
            sy = _lerp(pelvis_3d[1], chest_3d[1], u) + math.sin(u * math.pi) * 0.045 * math.sin(self._spine_yaw)
            sz = _lerp(pelvis_3d[2], chest_3d[2], u) + math.sin(u * math.pi) * self._spine_arch
            spine_pts.append([round(sx, 4), round(sy, 4), round(sz, 4)])
            spine_rolls.append(round(_lerp(self.hind_roll, self.front_roll, u), 4))

        # --- Chained Look Tracking (M05/M06: Ear -> Eye -> Head -> Neck) ---
        target_look_x = cmd.sound_x if cmd.sound_x is not None else cmd.look_x
        dx_l = (target_look_x - head_3d[0]) * f
        dz_l = cmd.look_z - head_3d[2]
        raw_pitch = _clamp(-math.atan2(dz_l, max(0.18, abs(dx_l) + 0.14)) * 0.55, -0.35, 0.42)
        if cmd.action_id == "GROOM_CHEST":
            raw_pitch = 0.48
        elif cmd.action_id == "GROOM_PAW":
            raw_pitch = 0.26
        elif spec.head_pitch != 0.0:
            raw_pitch = spec.head_pitch

        raw_yaw = _clamp((target_look_x - head_3d[0]) * 0.45, -0.55, 0.55)
        # Fast ears (M16) -> medium eyes -> smooth head -> slower neck!
        self._ear_l_yaw = _lerp(self._ear_l_yaw, raw_yaw * 0.85, min(1.0, dt * 18.0))
        self._ear_r_yaw = _lerp(self._ear_r_yaw, raw_yaw * 0.65, min(1.0, dt * 16.0))
        self._eye_yaw = _lerp(self._eye_yaw, raw_yaw * 0.60, min(1.0, dt * 15.0))
        self._eye_pitch = _lerp(self._eye_pitch, raw_pitch * 0.55, min(1.0, dt * 15.0))
        self._head_yaw = _lerp(self._head_yaw, raw_yaw * 0.50, min(1.0, dt * 9.0))
        self._head_pitch = _lerp(self._head_pitch, raw_pitch, min(1.0, dt * 10.0))
        self._neck_yaw = _lerp(self._neck_yaw, raw_yaw * 0.28, min(1.0, dt * 6.0))
        self._head_roll = _lerp(self._head_roll, cmd.head_tilt_bias + spec.head_roll, min(1.0, dt * 9.0))
        if abs(cmd.head_tilt_bias) > 0.12:
            active_micros.append("M07")

        # Ear pitches (M15 single-ear twitch + airplane/sleepy/perk modes!)
        ear_base = -0.32 if cmd.ear_mode == "airplane" else (-0.18 if cmd.ear_mode == "sleepy" else (0.14 if cmd.ear_mode == "perk" else 0.0))
        tw_l = 0.28 * math.sin((self._ear_twitch_rem / 0.22) * math.pi) if (self._ear_twitch_rem > 0.0 and self._ear_twitch_side == 0) else 0.0
        tw_r = 0.28 * math.sin((self._ear_twitch_rem / 0.22) * math.pi) if (self._ear_twitch_rem > 0.0 and self._ear_twitch_side == 1) else 0.0
        self._ear_l_pitch = _lerp(self._ear_l_pitch, ear_base + tw_l - _clamp(self.vz * 0.10, -0.25, 0.25), min(1.0, dt * 16.0))
        self._ear_r_pitch = _lerp(self._ear_r_pitch, ear_base + tw_r - _clamp(self.vz * 0.10, -0.25, 0.25), min(1.0, dt * 16.0))

        # Jaw & Tongue (Yawn, Groom, Blep M21, Lip-Lick M20)
        tgt_jaw = 0.85 * math.sin(cmd.micro_phase * math.pi) if cmd.expression == "yawn" else (0.20 if cmd.micro_anim in ("groom", "groom_chest") else 0.0)
        tgt_tongue = 1.0 if cmd.micro_anim in ("groom", "groom_chest") else (0.75 if self._blep_rem > 0.0 else (0.65 * math.sin((self._lip_lick_rem / 0.45) * math.pi) if self._lip_lick_rem > 0.0 else 0.0))
        self._jaw_open = _lerp(self._jaw_open, tgt_jaw, min(1.0, dt * 14.0))
        self._tongue_out = _lerp(self._tongue_out, tgt_tongue, min(1.0, dt * 14.0))

        # --- 4-Paw Phase-Driven Gait + World-Locked Footsteps (Y01–Y09 + D01–D28) ---
        carry_dx = (self.standing_ledge.vx * dt) if (self.grounded and self.standing_ledge is not None) else 0.0
        phase_map = (
            {"paw_bl": gait.phase_bl, "paw_fl": gait.phase_fl, "paw_br": gait.phase_br, "paw_fr": gait.phase_fr}
            if gait is not None else None
        )
        scapula_l_dz = 0.0
        scapula_r_dz = 0.0

        for idx_p, pname in enumerate(("paw_fl", "paw_fr", "paw_bl", "paw_br")):
            paw = self._paws[pname]
            is_front = pname in ("paw_fl", "paw_fr")
            is_left = pname.endswith("l")
            lat_y = (spec.paw_spread_y if is_left else -spec.paw_spread_y)
            if spec.special == "cross_paws" and is_front:
                lat_y = -0.012 if is_left else 0.012

            paw.claw_out = 0.0
            paw.toe_spread = 0.25 if (params.pleasure > 0.4 and self.grounded and speed_rel < 0.05) else 0.0

            if self.is_grabbed:
                kick = math.sin(t * 7.5 + idx_p * 1.4) * 0.018
                paw.x = _lerp(paw.x, (chest_3d[0] if is_front else pelvis_3d[0]) + kick, min(1.0, dt * 16.0))
                paw.z = _lerp(paw.z, (chest_3d[2] - 0.102) if is_front else (pelvis_3d[2] - 0.112), min(1.0, dt * 16.0))
                paw.y = lat_y
                paw.contact = False
            elif self.claw_hang_timer > 0.0:
                if is_front:
                    paw.x, paw.z, paw.claw_out, paw.contact = self.claw_hang_x, self.claw_hang_z, 1.0, True
                else:
                    paw.x = _lerp(paw.x, pelvis_3d[0], min(1.0, dt * 14.0))
                    paw.z = _lerp(paw.z, pelvis_3d[2] - 0.10, min(1.0, dt * 14.0))
                    paw.contact = False
            elif self.wall_kick_timer > 0.0 or self.wall_run_timer > 0.0:
                step_off = math.sin(t * 28.0 + idx_p * 1.5) * 0.025 if self.wall_run_timer > 0.0 else 0.0
                paw.x = _lerp(paw.x, self._wall_kick_wall_x, min(1.0, dt * 32.0))
                paw.z = _lerp(paw.z, ((chest_3d[2] + 0.01) if is_front else (pelvis_3d[2] - 0.04)) + step_off, min(1.0, dt * 30.0))
                paw.claw_out = 0.9
                paw.contact = True
            elif self.clamber_timer > 0.0 and self._clamber_edge is not None:
                ex, ez = self._clamber_edge
                if is_front:
                    paw.x, paw.z, paw.claw_out, paw.contact = ex + f * 0.02, ez, 1.0, True
                else:
                    # S18 hind leg scramble!
                    scram = math.sin(t * 24.0 + (0.0 if is_left else math.pi)) * 0.025
                    paw.x = _lerp(paw.x, pelvis_3d[0] - f * 0.02, min(1.0, dt * 18.0))
                    paw.z = _lerp(paw.z, pelvis_3d[2] - 0.075 + scram, min(1.0, dt * 18.0))
                    paw.contact = False
            elif not self.grounded:
                vz_n = _clamp(self.vz / 2.6, -1.0, 1.0)
                if self.righting_stage == 4 and self.vz < -2.2:
                    # F10 Parachute spread!
                    paw.y = lat_y * 2.2
                    paw.toe_spread = 1.0
                else:
                    paw.y = lat_y
                if is_front:
                    rx = chest_3d[0] + f * (0.082 + (0.015 if is_left else -0.015))
                    rz = chest_3d[2] - (0.078 - 0.032 * vz_n)
                else:
                    rx = pelvis_3d[0] - f * (0.055 + 0.036 * max(0.0, vz_n))
                    rz = pelvis_3d[2] - (0.095 + 0.018 * max(0.0, vz_n))
                paw.x = _lerp(paw.x, rx, min(1.0, dt * 15.0))
                paw.z = _lerp(paw.z, rz, min(1.0, dt * 15.0))
                paw.contact = False
            else:
                # Grounded! Support Y01–Y09 exact phase-duty gaits, G10 kneading, D03 raised paw, D25 face cover, D26 edge dangle!
                paw.y = lat_y
                base_off_x = spec.front_paw_x if is_front else spec.hind_paw_x
                if tr == "G12" and is_front:
                    base_off_x += 0.072 * math.sin(tp * math.pi)
                    paw.toe_spread = 1.0
                elif tr == "G14" and pname == "paw_bl":
                    base_off_x -= 0.095 * math.sin(tp * math.pi)
                elif cmd.action_id == "S03" and not is_front:
                    # S03 alternating hind-paw butt-wiggle stepping!
                    w_lift = max(0.0, math.sin(cmd.micro_phase * math.pi * 6.0 + (0.0 if is_left else math.pi))) * 0.016
                    paw.z = self.surface_z + w_lift

                ideal_x = self.px + f * (base_off_x + (0.008 if is_left else -0.008))
                ideal_z = self.surface_z + (spec.front_paw_z if is_front else spec.hind_paw_z)

                # Special expressive front-paw postures (D03, D25, G10 kneading, H22 paw shake, H26 suspicious tap!)
                if spec.special == "paw_raised" and pname == "paw_fl":
                    paw.x = _lerp(paw.x, self.px + f * 0.092, min(1.0, dt * 12.0))
                    paw.z = _lerp(paw.z, self.surface_z + 0.055, min(1.0, dt * 12.0))
                    paw.contact = False
                elif spec.special == "face_cover" and pname == "paw_fl":
                    paw.x = _lerp(paw.x, head_3d[0] + f * 0.018, min(1.0, dt * 10.0))
                    paw.z = _lerp(paw.z, head_3d[2] + 0.005, min(1.0, dt * 10.0))
                    paw.contact = False
                elif tr == "G10" and is_front:
                    # G10: Adorable rhythmic kneading (making biscuits!)
                    k_ph = (t * 2.2 + (0.0 if is_left else 0.5)) % 1.0
                    k_lift = math.sin(k_ph * math.pi) * 0.024 if k_ph < 0.5 else 0.0
                    paw.x = _lerp(paw.x, ideal_x, min(1.0, dt * 14.0))
                    paw.z = self.surface_z + k_lift
                    paw.toe_spread = 0.85 if k_ph >= 0.5 else 0.2
                    paw.contact = k_lift < 0.005
                elif cmd.loco_mod_id == "H22" and pname == "paw_fl":
                    # H22 wet paw flick!
                    paw.x = self.px + f * 0.088 + math.sin(t * 28.0) * 0.014
                    paw.z = self.surface_z + 0.048
                    paw.contact = False
                elif cmd.loco_mod_id == "H26" and pname == "paw_fl":
                    # H26 suspicious surface tap!
                    tap = abs(math.sin(t * 7.5)) * 0.032
                    paw.x = _lerp(paw.x, self.px + f * 0.112, min(1.0, dt * 12.0))
                    paw.z = self.surface_z + tap
                    paw.contact = tap < 0.005
                elif gait is not None and phase_map is not None and speed_rel > 0.05:
                    # Exact Section 4 phase-offset & duty-cycle locomotion!
                    local_ph = (self._gait_phase + phase_map[pname]) % 1.0
                    in_stance = local_ph < gait.duty
                    was_stance = self._prev_gait_in_stance[pname]

                    if is_front and in_stance:
                        # Front scapula rises subtly on stance load!
                        sc_h = gait.scapula_rise * math.sin((local_ph / max(0.1, gait.duty)) * math.pi)
                        if is_left:
                            scapula_l_dz = sc_h
                        else:
                            scapula_r_dz = sc_h

                    if in_stance:
                        if not was_stance:
                            # Touchdown -> record front paw print for direct-register hind placement!
                            if is_front:
                                self._front_print_x[pname] = paw.x
                        paw.x += carry_dx
                        # Uneven surface F14: query exact height under THIS paw!
                        paw_surf, _ = self.highest_surface_under(paw.x, self.surface_z + 0.06)
                        paw.z = _lerp(paw.z, paw_surf, min(1.0, dt * 28.0))
                        paw.contact = True
                        paw.stepping = False
                    else:
                        swing_u = (local_ph - gait.duty) / max(0.05, 1.0 - gait.duty)
                        if was_stance:
                            paw.start_x, paw.start_z = paw.x, paw.z
                            stride = _clamp(self.vx * (gait.duty / max(1.0, gait.freq_base + gait.freq_per_mps * speed_rel)) * 0.95, -0.14, 0.14)
                            tgt_x = ideal_x + stride
                            # Y01/Y02 direct register: hind paw aims near front paw print!
                            if not is_front and gait.id in ("Y01", "Y02"):
                                fp_key = "paw_fl" if is_left else "paw_fr"
                                if abs(self._front_print_x[fp_key] - tgt_x) < 0.05:
                                    tgt_x = _lerp(tgt_x, self._front_print_x[fp_key], 0.55)
                            if self.standing_ledge is not None:
                                tgt_x = _clamp(tgt_x, self.standing_ledge.x_min + 0.02, self.standing_ledge.x_max - 0.02)
                            paw.end_x = tgt_x
                            paw.end_z = self.surface_z
                        u_s = _smoothstep(swing_u)
                        paw.x = _lerp(paw.start_x, paw.end_x, u_s)
                        paw.z = _lerp(paw.start_z, paw.end_z, u_s) + math.sin(swing_u * math.pi) * gait.lift_h
                        paw.contact = False
                        paw.stepping = True
                    self._prev_gait_in_stance[pname] = in_stance
                else:
                    # Stationary / posture adjustment (M04 small paw micro-step if drifted)
                    paw.x += carry_dx
                    if abs(ideal_x - paw.x) > 0.055:
                        paw.x = _lerp(paw.x, ideal_x, min(1.0, dt * 12.0))
                        paw.z = _lerp(paw.z, ideal_z + 0.015, min(1.0, dt * 16.0))
                    else:
                        paw.x = _lerp(paw.x, ideal_x, min(1.0, dt * 6.0))
                        paw.z = _lerp(paw.z, ideal_z, min(1.0, dt * 20.0))
                    paw.contact = abs(paw.z - self.surface_z) < 0.015
                    paw.stepping = False

        # --- Solve Full Multi-Bone 3D Legs (Front: Scapula->Upper->Lower->Wrist->Paw; Hind: Z-shape!) ---
        sh_l = [chest_3d[0] + f * 0.018, +0.036, chest_3d[2] - 0.024 + scapula_l_dz]
        sh_r = [chest_3d[0] + f * 0.012, -0.036, chest_3d[2] - 0.024 + scapula_r_dz]
        hi_l = [pelvis_3d[0] - f * 0.014, +0.038, pelvis_3d[2] - 0.018]
        hi_r = [pelvis_3d[0] - f * 0.010, -0.038, pelvis_3d[2] - 0.018]

        legs3d: dict[str, list[list[float]]] = {}
        leg_defs = (
            ("fl", sh_l, self._paws["paw_fl"], 0.068, 0.068, -f, False),
            ("fr", sh_r, self._paws["paw_fr"], 0.068, 0.068, -f, False),
            ("bl", hi_l, self._paws["paw_bl"], 0.072, 0.074, -f, True),
            ("br", hi_r, self._paws["paw_br"], 0.072, 0.074, -f, True),
        )
        ik_out: dict[str, tuple[float, float, float, float]] = {}
        for lname, hip3, paw, l1, l2, bend, is_hind in leg_defs:
            kx, kz, epx, epz = solve_2bone_ik_2d(hip3[0], hip3[2], paw.x, paw.z, l1, l2, bend)
            ik_out[lname] = (kx, kz, epx, epz)
            # Intermediate Z-joint (wrist on front, long digitigrade metatarsus/hock on hind!)
            mid_x = _lerp(kx, epx, 0.62) + (f * 0.010 if not is_hind else -f * 0.012)
            mid_z = _lerp(kz, epz, 0.62)
            legs3d[lname] = [
                [round(hip3[0], 4), round(hip3[1], 4), round(hip3[2], 4)],
                [round(kx, 4), round(paw.y, 4), round(kz, 4)],
                [round(mid_x, 4), round(paw.y, 4), round(mid_z, 4)],
                [round(epx, 4), round(paw.y, 4), round(epz, 4)],
            ]

        # --- 14-Segment 3D Verlet Fox Tail (tail_01..tail_14!) ---
        tbase = [pelvis_3d[0] - f * 0.034, pelvis_3d[1], pelvis_3d[2] + 0.010]
        seg_l = 0.022
        tmode = "puff" if (self.startle_puff > 0.35 or cmd.loco_mod_id == "H10") else (
            "high_q" if cmd.loco_mod_id == "H12" else spec.tail_mode
        )
        # M18: subtle thoughtful tail-tip flick!
        tip_flick = math.sin(t * 8.5) * 0.024 if (params.arousal > 0.45 or cmd.action_id == "S03") else math.sin(t * 2.6) * 0.008
        if params.arousal > 0.45:
            active_micros.append("M18")

        for i in range(self.tail_count):
            frac = (i + 1) / float(self.tail_count)
            cx_t, cy_t, cz_t = self._tail_pts[i]
            px_t, py_t, pz_t = self._tail_prev[i]
            vx_t, vy_t, vz_t = (cx_t - px_t) * 0.84, (cy_t - py_t) * 0.84, (cz_t - pz_t) * 0.84
            self._tail_prev[i] = [cx_t, cy_t, cz_t]

            if self.is_grabbed:
                ix = tbase[0] + math.sin(self._dangle_angle) * (0.28 * frac)
                iy = math.sin(t * 3.0 + frac * 3.0) * 0.02
                iz = tbase[2] - 0.28 * frac
            elif self.righting_stage in (2, 3):
                # F08: Counter-spin tail rapidly during cat righting twist!
                ang_s = t * 18.0 + frac * 1.6
                ix = tbase[0] - f * 0.24 * frac
                iy = math.sin(ang_s) * 0.14 * frac
                iz = tbase[2] + math.cos(ang_s) * 0.10 * frac
            elif tmode == "donut":
                # D20: Wrap full lush fox tail around body to cover nose!
                ang = frac * math.pi * 1.45
                ix = self.px - f * math.cos(ang) * 0.095
                iy = math.sin(ang) * 0.085
                iz = base_z + 0.038 + 0.014 * math.sin(frac * math.pi)
            elif tmode == "wrap":
                # D07: Curl tail warmly around front paws!
                ang = frac * math.pi * 1.05
                ix = self.px - f * math.cos(ang) * 0.085
                iy = math.sin(ang) * 0.068
                iz = base_z + 0.028 + 0.012 * frac
            elif tmode == "drape":
                # D26: Hang gracefully down over shelf edge swaying with gravity!
                ix = tbase[0] - f * 0.06 * frac + math.sin(t * 2.1 - frac * 2.0) * 0.022 * frac
                iy = 0.015 * frac
                iz = tbase[2] - 0.24 * frac
            elif tmode == "high_q":
                # H12 Greeting walk: straight vertical tail with cute question-mark hook at tip!
                hook = max(0.0, frac - 0.68) / 0.32
                ix = tbase[0] - f * (0.04 * frac - 0.055 * hook * hook)
                iy = math.sin(t * 4.0) * 0.018 * frac
                iz = tbase[2] + 0.24 * frac - 0.03 * hook * hook
            elif tmode == "puff":
                ix = tbase[0] - f * 0.12 * frac
                iy = 0.0
                iz = tbase[2] + 0.24 * frac
            elif tmode == "low_stalk":
                ix = tbase[0] - f * 0.28 * frac
                iy = tip_flick * (frac ** 2.2)
                iz = tbase[2] - 0.02 * frac + 0.018 * (frac ** 2)
            elif tmode == "sploot":
                ix = tbase[0] - f * 0.28 * frac
                iy = math.sin(t * 1.8) * 0.015 * frac
                iz = base_z + 0.024
            else:
                # Lush signature S-plume Spirit Fox tail!
                wag = (math.sin(t * 10.5) * 0.045 if cmd.micro_anim == "purr" else tip_flick) * (frac * frac)
                f01_cb = -self.edge_wobble * f * 0.10 * frac
                ix = tbase[0] - f * (0.24 * frac * (1.0 - 0.22 * frac)) + f01_cb
                iy = wag
                iz = tbase[2] + 0.18 * frac + 0.035 * math.sin(frac * math.pi)

            stiff = 0.24 + 0.06 * (1.0 - frac)
            nx = cx_t + vx_t + (ix - cx_t) * stiff
            ny = cy_t + vy_t + (iy - cy_t) * stiff
            nz = cz_t + vz_t + (iz - cz_t) * stiff
            if tmode != "drape":
                nz = max(base_z + 0.016, nz)
            self._tail_pts[i] = [nx, ny, nz]

        # Enforce exact segment lengths along 14-link chain (3 iterations)
        for _ in range(3):
            px_p, py_p, pz_p = tbase
            for i in range(self.tail_count):
                dx, dy, dz = self._tail_pts[i][0] - px_p, self._tail_pts[i][1] - py_p, self._tail_pts[i][2] - pz_p
                d = max(1e-4, math.sqrt(dx * dx + dy * dy + dz * dz))
                s = seg_l / d
                self._tail_pts[i][0] = px_p + dx * s
                self._tail_pts[i][1] = py_p + dy * s
                self._tail_pts[i][2] = pz_p + dz * s
                px_p, py_p, pz_p = self._tail_pts[i]

        # --- Build All 24 Standard Blendshapes (ADA_3D_MODEL_SPEC.md) ---
        happy_amt = 1.0 if cmd.expression == "happy" else 0.0
        sleepy_amt = 0.96 if spec.id in ("D12", "D20", "D21", "D25") and cmd.expression == "sleepy" else (0.58 if cmd.expression == "sleepy" else 0.0)
        wide_amt = 1.0 if cmd.expression in ("surprised", "wide") else (0.45 if cmd.expression == "curious" else 0.0)
        pupil_dil = _clamp(0.35 + 0.65 * params.arousal + 0.35 * params.fear + (0.25 if cmd.expression == "curious" else 0.0), 0.12, 1.0)
        active_micros.append("M13")
        third_lid = _clamp((params.fatigue - 0.62) * 1.4, 0.0, 0.65) if cmd.expression == "sleepy" else 0.0
        if third_lid > 0.1:
            active_micros.append("M14")

        self._blendshapes = {
            "eye_blink_l": round(max(blink_val, sleepy_amt), 3),
            "eye_blink_r": round(max(blink_val, sleepy_amt), 3),
            "eye_happy_l": round(happy_amt, 3),
            "eye_happy_r": round(happy_amt, 3),
            "eye_squint": round(0.55 if cmd.expression == "sleepy" else (0.35 if params.pleasure > 0.65 else 0.0), 3),
            "eye_wide": round(wide_amt, 3),
            "eye_third_lid": round(third_lid, 3),
            "pupil_dilate": round(pupil_dil, 3),
            "mouth_smile": round(_clamp(0.45 + 0.55 * params.pleasure, 0.0, 1.0), 3),
            "mouth_yawn": round(self._jaw_open if cmd.expression == "yawn" else 0.0, 3),
            "mouth_blep": round(1.0 if self._blep_rem > 0.0 else 0.0, 3),
            "mouth_lick": round(self._tongue_out if cmd.micro_anim in ("groom", "groom_chest") or self._lip_lick_rem > 0.0 else 0.0, 3),
            "nose_twitch": round(0.5 + 0.5 * math.sin(t * 14.0) if cmd.action_id == "M09" else 0.0, 3),
            "whiskers_forward": round(0.85 if cmd.expression == "curious" or cmd.action_id in ("S01", "S03", "T10") else 0.15, 3),
            "whiskers_back": round(0.90 if cmd.ear_mode == "airplane" else 0.0, 3),
            "breath_expand": round(_clamp(breath_val, 0.0, 1.0), 3),
            "belly_sag": round(self._belly_sag, 3),
            "fur_puff_body": round(self.startle_puff, 3),
            "fur_puff_tail": round(max(self.startle_puff, 0.25), 3),
            "skin_ripple": round(math.sin(self._skin_ripple_env * math.pi * 3.0) if self._skin_ripple_env > 0.0 else 0.0, 3),
            "paws_spread_front": round(max(self._paws["paw_fl"].toe_spread, self._paws["paw_fr"].toe_spread), 3),
            "paws_spread_back": round(max(self._paws["paw_bl"].toe_spread, self._paws["paw_br"].toe_spread), 3),
            "claws_out_front": round(max(self._paws["paw_fl"].claw_out, self._paws["paw_fr"].claw_out), 3),
            "claws_out_back": round(max(self._paws["paw_bl"].claw_out, self._paws["paw_br"].claw_out), 3),
        }

        if active_micros:
            self.active_layers.append("L6:" + ",".join(active_micros[:4]))

        # --- Cache Full 3D Rig + Backwards-Compatible 2D Pose ---
        neck1 = [_lerp(chest_3d[0], head_3d[0], 0.38), _lerp(chest_3d[1], head_3d[1], 0.38), _lerp(chest_3d[2], head_3d[2], 0.38)]
        neck2 = [_lerp(chest_3d[0], head_3d[0], 0.72), _lerp(chest_3d[1], head_3d[1], 0.72), _lerp(chest_3d[2], head_3d[2], 0.72)]

        self._cached_rig3d = {
            "root": [round(self.px, 4), 0.0, round(self.pz, 4)],
            "body_rot": [round(self.body_pitch, 4), round(self.body_yaw, 4), round(self.body_roll, 4)],
            "spine": spine_pts,
            "spine_rolls": spine_rolls,
            "neck": [
                [round(neck1[0], 4), round(neck1[1], 4), round(neck1[2], 4)],
                [round(neck2[0], 4), round(neck2[1], 4), round(neck2[2], 4)],
                [round(head_3d[0], 4), round(head_3d[1], 4), round(head_3d[2], 4)],
            ],
            "head_rot": [round(self._head_pitch, 4), round(self._head_yaw, 4), round(self._head_roll, 4)],
            "eye_rot": [round(self._eye_pitch, 4), round(self._eye_yaw, 4)],
            "ear_l": [round(self._ear_l_pitch, 4), round(self._ear_l_yaw, 4)],
            "ear_r": [round(self._ear_r_pitch, 4), round(self._ear_r_yaw, 4)],
            "jaw": round(self._jaw_open, 3),
            "tongue": round(self._tongue_out, 3),
            "legs": legs3d,
            "tail": [[round(p[0], 4), round(p[1], 4), round(p[2], 4)] for p in self._tail_pts],
            "blendshapes": self._blendshapes,
            "loaf": round(self._loaf_blend, 3),
            "posture_id": spec.id,
        }

        # Backwards-compatible 2D dicts for --renderer 2d
        t1, t2, t3, ttip = self._tail_pts[2], self._tail_pts[6], self._tail_pts[10], self._tail_pts[-1]
        self._cached_bodies = {
            "pelvis": [round(pelvis_3d[0], 4), round(pelvis_3d[2], 4), round(self.body_pitch, 4)],
            "chest": [round(chest_3d[0], 4), round(chest_3d[2], 4), round(self.body_pitch, 4)],
            "head": [round(head_3d[0], 4), round(head_3d[2], 4), round(self._head_pitch, 4)],
            "ear_l": [round(head_3d[0], 4), round(head_3d[2] + 0.05, 4), round(self._ear_l_pitch, 4)],
            "ear_r": [round(head_3d[0], 4), round(head_3d[2] + 0.05, 4), round(self._ear_r_pitch, 4)],
            "fl_upper": [round(sh_l[0], 4), round(sh_l[2], 4), 0.0],
            "fl_lower": [round(ik_out["fl"][0], 4), round(ik_out["fl"][1], 4), 0.0],
            "fr_upper": [round(sh_r[0], 4), round(sh_r[2], 4), 0.0],
            "fr_lower": [round(ik_out["fr"][0], 4), round(ik_out["fr"][1], 4), 0.0],
            "bl_upper": [round(hi_l[0], 4), round(hi_l[2], 4), 0.0],
            "bl_lower": [round(ik_out["bl"][0], 4), round(ik_out["bl"][1], 4), 0.0],
            "br_upper": [round(hi_r[0], 4), round(hi_r[2], 4), 0.0],
            "br_lower": [round(ik_out["br"][0], 4), round(ik_out["br"][1], 4), 0.0],
            "tail_1": [round(t1[0], 4), round(t1[2], 4), 0.0],
            "tail_2": [round(t2[0], 4), round(t2[2], 4), 0.0],
            "tail_3": [round(t3[0], 4), round(t3[2], 4), 0.0],
        }
        self._cached_sites = {
            "paw_fl": [round(ik_out["fl"][2], 4), round(ik_out["fl"][3], 4)],
            "paw_fr": [round(ik_out["fr"][2], 4), round(ik_out["fr"][3], 4)],
            "paw_bl": [round(ik_out["bl"][2], 4), round(ik_out["bl"][3], 4)],
            "paw_br": [round(ik_out["br"][2], 4), round(ik_out["br"][3], 4)],
            "head": [round(head_3d[0], 4), round(head_3d[2], 4)],
            "chest": [round(chest_3d[0], 4), round(chest_3d[2], 4)],
            "pelvis": [round(pelvis_3d[0], 4), round(pelvis_3d[2], 4)],
            "tail_tip": [round(ttip[0], 4), round(ttip[2], 4)],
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
                self._paws["paw_fl"].contact,
                self._paws["paw_fr"].contact,
                self._paws["paw_bl"].contact,
                self._paws["paw_br"].contact,
                False,
            ],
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
        min_paw = min(self._paws[k].z for k in ("paw_fl", "paw_fr", "paw_bl", "paw_br"))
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
            "skill_name": " | ".join(self.active_layers[:3]),
            "obs_min": round(float(params.groom_need), 2),
            "obs_max": round(float(params.fatigue), 2),
            "act_norm": round(float(params.play_hunt), 2),
            "act_max": round(float(params.affection), 2),
            "sck_active": bool(sck_active),
            "version": version,
        }
