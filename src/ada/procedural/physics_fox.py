"""Ada v0.5.0 Procedural 60Hz 2D Fox-Kitten Physics + Analytic Digitigrade IK + Verlet Tail Engine.

Replaces jittery RL joint torques with a silky-smooth, physically grounded, Disney-expressive
procedural animation & physics core (inspired by Rain World's soft-body IK):
- 60 Hz continuous rigid-body + spring-damper physics (gravity, parabolic parkour arcs, landing springs,
  scruff-dangle pendulum, dragged-window friction surfing, zero body-wedging one-way ledges).
- Analytic 2-bone digitigrade fox IK with world-space locked paw footsteps (ZERO foot sliding!).
- 4-link Verlet spring tail + passive spring ears responding organically to motion, leaps, and mood.
- Full agile parkour kinematics: ballistic pounce, flowing gap-hop, vertical-wall `WALL_KICK`,
  front-paw `LEDGE_VAULT` clamber, and adorable fox vertical `PLAY_POUNCE` spring-hop!
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from ada.sim.world import LedgeSurface, WallSurface

GRAVITY = 9.40  # Slightly buoyant storybook-cat gravity for graceful readable leaps
MAX_LEAP_DZ = 0.56
MAX_LEAP_DX = 0.90


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def solve_2bone_ik(
    hip_x: float,
    hip_z: float,
    target_x: float,
    target_z: float,
    l1: float,
    l2: float,
    bend_dir: float,
) -> tuple[float, float, float, float]:
    """Exact analytic 2-bone IK returning (knee_x, knee_z, eff_paw_x, eff_paw_z)."""
    dx = target_x - hip_x
    dz = target_z - hip_z
    dist_raw = math.hypot(dx, dz)
    min_d = abs(l1 - l2) + 0.008
    max_d = (l1 + l2) - 0.004
    dist = _clamp(dist_raw, min_d, max_d)

    if dist_raw < 1e-5:
        ux, uz = 0.0, -1.0
    else:
        ux, uz = dx / dist_raw, dz / dist_raw

    # Clamp effective paw if target slightly out of reach
    eff_x = hip_x + ux * dist
    eff_z = hip_z + uz * dist

    # Law of cosines for knee angle
    cos_a = _clamp((l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist), -1.0, 1.0)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    # Perpendicular to hip->target: choose knee direction along bend_dir (+x or -x)
    # Two candidate perpendiculars: (-uz, ux) and (uz, -ux)
    px1, pz1 = -uz, ux
    px2, pz2 = uz, -ux
    if px1 * bend_dir >= px2 * bend_dir:
        nx, nz = px1, pz1
    else:
        nx, nz = px2, pz2

    knee_x = hip_x + l1 * (ux * cos_a + nx * sin_a)
    knee_z = hip_z + l1 * (uz * cos_a + nz * sin_a)
    return knee_x, knee_z, eff_x, eff_z


@dataclass
class ProceduralCommand:
    """High-level expressive & locomotion command from FoxKittenMind."""

    posture: str = "sit"
    # stand | sit | loaf | stretch | crouch_stalk | stalk_wiggle | trot | bound | creep
    # | edge_peek | groom_paw | groom_ear | groom_chest | bat_cursor | startled | surf | scruff | play_hop
    target_vx: float = 0.0
    facing_hint: float = 1.0
    view_yaw_target: float = 0.0       # -1 (left), 0 (cute front view), +1 (right)
    head_tilt: float = 0.0             # -0.25 .. +0.25 rad
    look_x: float = 2.5
    look_z: float = 0.4
    drop_through: bool = False

    # Parkour jump / wall-kick triggers
    launch_trigger: bool = False
    launch_target_x: float = 0.0
    launch_target_z: float = 0.0
    launch_kind: str = "pounce"        # pounce | gap_hop | wall_kick | play_hop | startle_pop
    wall_kick_armed: bool = False
    wall_kick_wall_x: float = 0.0
    wall_kick_dest_x: float = 0.0
    wall_kick_dest_z: float = 0.0

    # Expressive progress/modifiers
    stretch_phase: float = 0.0         # 0..1 (0..0.55 play-bow, 0.55..1.0 arch-back)
    micro_anim: str = "none"           # none | groom | groom_ear | groom_chest | bat | wiggle | yawn | shake | purr
    micro_phase: float = 0.0
    pet_happy: bool = False
    puffed_tail: bool = False
    goal_x: float = 2.5
    goal_z: float = 0.2


@dataclass
class _PawState:
    x: float
    z: float
    stepping: bool = False
    step_t: float = 0.0
    start_x: float = 0.0
    start_z: float = 0.0
    end_x: float = 0.0
    end_z: float = 0.0
    lift_h: float = 0.036
    contact: bool = True


class ProceduralFoxPhysics:
    """60 Hz Soft-Body + Digitigrade IK + Verlet Tail Fox-Kitten Simulation."""

    def __init__(self, start_x: float = 2.5, start_z: float = 0.45) -> None:
        self.px = start_x
        self.pz = start_z          # root anchor z (bottom-of-paws reference when grounded + body_h)
        self.vx = 0.0
        self.vz = 0.0
        self.facing = 1.0
        self.body_pitch = 0.0
        self.body_vpitch = 0.0
        self.time = 0.0

        # Grounding & surface tracking
        self.grounded = False
        self.air_time = 0.0
        self.surface_z = 0.0
        self.standing_ledge: LedgeSurface | None = None
        self._latched_ledge_id: int | None = None
        self.land_impact = 0.0
        self.land_spring = 0.0
        self.land_spring_v = 0.0

        # Grab / pendulum state
        self.is_grabbed = False
        self.grab_x = start_x
        self.grab_z = start_z
        self._dangle_angle = 0.0
        self._dangle_vel = 0.0

        # Parkour states
        self.pounce_stage = 0          # 0=none, 1=crouch, 2=air, 3=land_absorb
        self._pounce_timer = 0.0
        self._crouch_launch_cmd: ProceduralCommand | None = None
        self.wall_kick_timer = 0.0
        self.wall_kick_cooldown = 0.0
        self.wall_kick_side = 0.0
        self._wall_kick_wall_x = 0.0
        self._wall_kick_dest: tuple[float, float] | None = None
        self._armed_wall_kick: tuple[float, float, float] | None = None

        self.clamber_timer = 0.0
        self._clamber_edge: tuple[float, float] | None = None
        self._clamber_dest: tuple[float, float] | None = None

        # Smoothed body posture morph parameters (zero hard snaps!)
        self._pelvis_h = 0.142
        self._chest_h = 0.150
        self._spine_len = 0.114
        self._head_off_x = 0.044
        self._head_off_z = 0.094
        self._head_pitch = 0.0
        self._loaf_blend = 0.0
        self._ear_l_pitch = 0.0
        self._ear_r_pitch = 0.0
        self._ear_vel_l = 0.0
        self._ear_vel_r = 0.0

        # 4 independent world-locked paws
        self._paws: dict[str, _PawState] = {
            "paw_fl": _PawState(start_x + 0.06, 0.0),
            "paw_fr": _PawState(start_x + 0.05, 0.0),
            "paw_bl": _PawState(start_x - 0.06, 0.0),
            "paw_br": _PawState(start_x - 0.05, 0.0),
        }
        self._gait_clock = 0.0
        self._step_cooldown = 0.0

        # 4-point Verlet plush fox tail (t1, t2, t3, tip relative to world)
        self._tail_pts: list[list[float]] = [
            [start_x - 0.07 - i * 0.045, start_z + 0.03 + i * 0.025] for i in range(4)
        ]
        self._tail_prev: list[list[float]] = [list(p) for p in self._tail_pts]

        # World geometry caches
        self.ledges: list[LedgeSurface] = []
        self.walls: list[WallSurface] = []
        self._solid_ledge_ids: set[int] = set()
        self.last_cmd = ProceduralCommand()

    def set_world(self, ledges: list[LedgeSurface], walls: list[WallSurface]) -> None:
        self.ledges = [l for l in ledges[:20] if l.active and l.z_top > 0.025]
        self.walls = [w for w in walls[:12] if w.active and (w.z_max - w.z_min) >= 0.22]

    def set_mouse_grab(self, active: bool, x: float, z: float) -> None:
        if active and not self.is_grabbed:
            self.pounce_stage = 0
            self._crouch_launch_cmd = None
            self.wall_kick_timer = 0.0
            self.clamber_timer = 0.0
            self._armed_wall_kick = None
            self._dangle_vel = _clamp(-self.vx * 1.6, -5.0, 5.0)
        self.is_grabbed = active
        self.grab_x = x
        self.grab_z = z

    def apply_poke_impulse(self, vx_imp: float, vz_imp: float) -> None:
        self.vx += _clamp(vx_imp, -2.2, 2.2)
        self.vz += _clamp(vz_imp, -0.8, 2.4)
        if vz_imp > 0.4:
            self.grounded = False
            self.standing_ledge = None
            self._latched_ledge_id = None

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
        self, tx: float, tz: float, max_dz: float = MAX_LEAP_DZ, max_dx: float = MAX_LEAP_DX
    ) -> tuple[float, float]:
        cur_base_z = self.pz - 0.142
        raw_dz = tz - cur_base_z
        dz = _clamp(raw_dz, -0.18, max_dz)
        dx = _clamp(tx - self.px, -max_dx, max_dx)
        clearance = 0.14 if dz >= 0.02 else 0.12
        apex_dz = max(0.13, dz + clearance)
        vz = _clamp(math.sqrt(2.0 * GRAVITY * apex_dz), 1.85, 3.60)
        t_up = vz / GRAVITY
        t_down = math.sqrt(2.0 * max(0.06, apex_dz - dz) / GRAVITY)
        t_flight = max(0.24, t_up + t_down)
        vx = _clamp(dx / t_flight, -1.95, 1.95)
        return vx, vz

    def step(self, dt: float, cmd: ProceduralCommand, screen_w: float, screen_h: float) -> None:
        self.time += dt
        self.last_cmd = cmd
        self.wall_kick_cooldown = max(0.0, self.wall_kick_cooldown - dt)
        self._step_cooldown = max(0.0, self._step_cooldown - dt)

        # Facing updates cleanly without jitter
        if cmd.launch_trigger and abs(cmd.launch_target_x - self.px) > 0.06:
            self.facing = 1.0 if cmd.launch_target_x >= self.px else -1.0
        elif abs(cmd.target_vx) > 0.08:
            self.facing = 1.0 if cmd.target_vx > 0 else -1.0
        elif abs(cmd.facing_hint) > 0.5 and self.grounded:
            self.facing = 1.0 if cmd.facing_hint >= 0 else -1.0

        # ------------------------------------------------------------------
        # 1. SCRUFF DANGLE (User grabbed Ada by the mouse -> soft pendulum!)
        # ------------------------------------------------------------------
        if self.is_grabbed:
            prev_px = self.px
            prev_pz = self.pz
            target_px = _clamp(self.grab_x, 0.15, screen_w - 0.15)
            target_pz = _clamp(self.grab_z - 0.07, 0.16, screen_h - 0.20)
            self.px = _lerp(self.px, target_px, min(1.0, dt * 22.0))
            self.pz = _lerp(self.pz, target_pz, min(1.0, dt * 22.0))
            self.vx = (self.px - prev_px) / max(dt, 1e-4)
            self.vz = (self.pz - prev_pz) / max(dt, 1e-4)
            self.grounded = False
            self.standing_ledge = None
            self._latched_ledge_id = None
            self._solid_ledge_ids.clear()
            self.air_time += dt

            # Pendulum swing driven by cursor horizontal acceleration
            ang_acc = -24.0 * math.sin(self._dangle_angle) - 4.2 * self._dangle_vel - _clamp(self.vx * 3.8, -14.0, 14.0)
            self._dangle_vel += ang_acc * dt
            self._dangle_angle = _clamp(self._dangle_angle + self._dangle_vel * dt, -0.75, 0.75)
            self.body_pitch = self._dangle_angle * 0.55
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.05)
            self._update_pose_and_ik(dt, cmd)
            return

        # ------------------------------------------------------------------
        # 2. WALL_KICK Parkour (brief vertical wall paw-plant -> diagonal launch!)
        # ------------------------------------------------------------------
        if self.wall_kick_timer > 0.0:
            self.wall_kick_timer -= dt
            kick_dir = -self.wall_kick_side
            self.facing = kick_dir
            self.px = _lerp(self.px, self._wall_kick_wall_x - self.wall_kick_side * 0.065, min(1.0, dt * 28.0))
            self.vx = 0.0
            self.vz = max(-0.08, self.vz * 0.75)
            self.body_pitch = _lerp(self.body_pitch, -0.58 * kick_dir, min(1.0, dt * 24.0))
            if self.wall_kick_timer <= 0.0:
                if self._wall_kick_dest is not None:
                    kvx, kvz = self._compute_ballistic_launch(
                        self._wall_kick_dest[0], self._wall_kick_dest[1], max_dz=0.68, max_dx=0.98
                    )
                    if abs(kvx) < 0.58 or kvx * kick_dir < 0:
                        kvx = kick_dir * max(0.75, abs(kvx))
                else:
                    kvx, kvz = kick_dir * 1.15, 2.85
                self.vx = kvx
                self.vz = kvz
                self.pounce_stage = 2
                self.wall_kick_cooldown = 0.34
                self._wall_kick_dest = None
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._update_pose_and_ik(dt, cmd)
            return

        # ------------------------------------------------------------------
        # 3. LEDGE_VAULT / CLAMBER (front paws hook UI rim & vault smoothly up!)
        # ------------------------------------------------------------------
        if self.clamber_timer > 0.0 and self._clamber_dest is not None:
            self.clamber_timer -= dt
            tx, tz = self._clamber_dest
            self.px = _lerp(self.px, tx, min(1.0, dt * 11.0))
            self.pz = _lerp(self.pz, tz + 0.142, min(1.0, dt * 13.0))
            self.vx = (tx - self.px) * 3.5
            self.vz = max(0.15, (tz + 0.142 - self.pz) * 5.0)
            self.body_pitch = _lerp(self.body_pitch, -0.25 * self.facing, min(1.0, dt * 14.0))
            if self.clamber_timer <= 0.0 or (self.pz >= tz + 0.125 and abs(self.px - tx) < 0.06):
                self.clamber_timer = 0.0
                self._clamber_edge = None
                self._clamber_dest = None
                self.vz = 0.0
                self.grounded = True
                self.pounce_stage = 3
                self._pounce_timer = 0.14
            self.surface_z, _ = self.highest_surface_under(self.px, self.pz - 0.04)
            self._update_pose_and_ik(dt, cmd)
            return

        # ------------------------------------------------------------------
        # 4. Launch / Pounce State Machine (Crisp Anticipation -> Ballistic Arc)
        # ------------------------------------------------------------------
        if self.pounce_stage == 0 and cmd.launch_trigger and self.grounded:
            if cmd.launch_kind == "play_hop":
                # Instant cute vertical fox spring-hop!
                self.vx = _clamp((cmd.launch_target_x - self.px) * 1.4, -0.75, 0.75)
                self.vz = 2.05
                self.grounded = False
                self.standing_ledge = None
                self._latched_ledge_id = None
                self.pounce_stage = 2
            elif cmd.launch_kind == "gap_hop":
                # Flowing zero-pause parkour gap-hop!
                lvx, lvz = self._compute_ballistic_launch(cmd.launch_target_x, cmd.launch_target_z)
                self.vx, self.vz = lvx, lvz
                self.grounded = False
                self.standing_ledge = None
                self._latched_ledge_id = None
                self.pounce_stage = 2
            else:
                # 0.14s crisp crouch coil -> explosive ballistic launch
                self.pounce_stage = 1
                self._pounce_timer = 0.14
                self._crouch_launch_cmd = cmd
                if cmd.wall_kick_armed:
                    self._armed_wall_kick = (cmd.wall_kick_wall_x, cmd.wall_kick_dest_x, cmd.wall_kick_dest_z)
                else:
                    self._armed_wall_kick = None

        elif self.pounce_stage == 1:
            self._pounce_timer -= dt
            self.vx *= max(0.0, 1.0 - 14.0 * dt)
            if self._pounce_timer <= 0.0:
                lcmd = self._crouch_launch_cmd or cmd
                lvx, lvz = self._compute_ballistic_launch(lcmd.launch_target_x, lcmd.launch_target_z)
                self.vx = lvx
                self.vz = lvz
                self.grounded = False
                self.standing_ledge = None
                self._latched_ledge_id = None
                self.pounce_stage = 2
                self._crouch_launch_cmd = None
        elif self.pounce_stage == 3:
            self._pounce_timer -= dt
            if self._pounce_timer <= 0.0:
                self.pounce_stage = 0

        # ------------------------------------------------------------------
        # 5. Core 2D Translation, Dragged-Window Carry & One-Way Ledge Landing
        # ------------------------------------------------------------------
        prev_base_z = self.pz - 0.142

        if self.grounded:
            # Stay carried by moving macOS window!
            carry_vx = 0.0
            carry_vz = 0.0
            if self.standing_ledge is not None:
                live_l = next((l for l in self.ledges if l.ledge_id == self.standing_ledge.ledge_id), None)
                if live_l is None:
                    # Spatial fallback if visual ledge ID refreshed
                    for l in self.ledges:
                        if abs(l.z_top - self.surface_z) < 0.06 and (l.x_min - 0.08) <= self.px <= (l.x_max + 0.08):
                            live_l = l
                            break
                if live_l is not None and not cmd.drop_through and (live_l.x_min - 0.05) <= self.px <= (live_l.x_max + 0.05):
                    self.standing_ledge = live_l
                    self.surface_z = live_l.z_top
                    carry_vx = live_l.vx
                    carry_vz = live_l.vz
                    self._latched_ledge_id = live_l.ledge_id
                else:
                    # Walked off ledge edge or dropping down!
                    self.standing_ledge = None
                    self._latched_ledge_id = None
                    if self.surface_z > 0.03:
                        self.grounded = False

            if self.grounded:
                # Smooth horizontal velocity acceleration (zero jerky snaps!)
                desired_vx = cmd.target_vx + carry_vx
                accel = 11.5 if abs(cmd.target_vx) > 0.05 else 15.0
                self.vx = _lerp(self.vx, desired_vx, min(1.0, dt * accel))
                self.px += self.vx * dt
                self.vz = carry_vz
                self.pz = self.surface_z + 0.142
                self.air_time = 0.0
                self.land_impact = max(0.0, self.land_impact - dt * 3.8)
        else:
            # Airborne ballistic flight!
            self.air_time += dt
            self.land_impact = 0.0
            # Gentle air control so landings hit UI cards cleanly
            if self.pounce_stage == 2 and abs(cmd.target_vx) > 0.05:
                self.vx = _lerp(self.vx, cmd.target_vx, min(1.0, dt * 0.85))
            self.vz -= GRAVITY * dt
            self.px += self.vx * dt
            self.pz += self.vz * dt

            # Check Vertical Parkour WALL_KICK trigger mid-air!
            if self.air_time > 0.04 and self.wall_kick_cooldown <= 0.0:
                hit_wx: float | None = None
                hit_dest: tuple[float, float] | None = None
                if self._armed_wall_kick is not None:
                    wx, dtx, dtz = self._armed_wall_kick
                    if abs(self.px - wx) <= 0.15:
                        hit_wx = wx
                        hit_dest = (dtx, dtz)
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
                    self.wall_kick_timer = 0.11  # 0.11s crisp paw-plant on wall!
                    self.facing = -self.wall_kick_side

            # Check Agile LEDGE_VAULT / Clamber (hook front paws onto ledge rim if slightly short!)
            if self.wall_kick_timer <= 0.0 and not cmd.drop_through and self.air_time > 0.10 and self.vz < 0.75:
                chest_z = self.pz + 0.01
                for l in self.ledges:
                    near_left = abs(self.px - l.x_min) < 0.12 and self.facing > 0
                    near_right = abs(self.px - l.x_max) < 0.12 and self.facing < 0
                    if (near_left or near_right) and (l.z_top - 0.13 <= chest_z <= l.z_top + 0.04):
                        edge_x = l.x_min if near_left else l.x_max
                        dest_x = (l.x_min + 0.13) if near_left else (l.x_max - 0.13)
                        self._clamber_edge = (edge_x, l.z_top)
                        self._clamber_dest = (dest_x, l.z_top)
                        self.clamber_timer = 0.19
                        break

            # One-way platform swept landing check (ZERO tunneling, ZERO mid-body wedging!)
            new_base_z = self.pz - 0.142
            if self.vz <= 0.0 and not cmd.drop_through and self.clamber_timer <= 0.0 and self.wall_kick_timer <= 0.0:
                landed_l: LedgeSurface | None = None
                landed_z = -1.0
                for l in self.ledges:
                    if (l.x_min - 0.04) <= self.px <= (l.x_max + 0.04):
                        # Swept crossing: base was above z_top (with 2cm forgiveness) and crossed down
                        if prev_base_z >= l.z_top - 0.025 and new_base_z <= l.z_top:
                            if l.z_top > landed_z:
                                landed_z = l.z_top
                                landed_l = l
                if landed_l is not None:
                    self._on_land(landed_z, landed_l)
                elif new_base_z <= 0.0:
                    self._on_land(0.0, None)
            elif new_base_z <= 0.0:
                self._on_land(0.0, None)

        # Soft screen boundaries
        if self.px < 0.16:
            self.px = 0.16
            self.vx = abs(self.vx) * 0.30
        elif self.px > screen_w - 0.16:
            self.px = screen_w - 0.16
            self.vx = -abs(self.vx) * 0.30
        if self.pz > screen_h - 0.22:
            self.pz = screen_h - 0.22
            self.vz = min(0.0, -abs(self.vz) * 0.20)

        # Update landing cushion spring-damper
        sp_acc = -140.0 * self.land_spring - 16.0 * self.land_spring_v
        self.land_spring_v += sp_acc * dt
        self.land_spring = _clamp(self.land_spring + self.land_spring_v * dt, -0.055, 0.025)

        # Update solid ledge debug set (all ledges strictly below Ada's paws!)
        base_z = self.pz - 0.142
        self._solid_ledge_ids = {
            l.ledge_id
            for l in self.ledges
            if (not cmd.drop_through and base_z >= l.z_top - 0.02 and self.vz <= 0.25)
            or (self.standing_ledge is not None and l.ledge_id == self.standing_ledge.ledge_id)
        }
        if not self.grounded:
            self.surface_z, _ = self.highest_surface_under(self.px, base_z + 0.02)

        # ------------------------------------------------------------------
        # 6. Update Full Soft-Body Spine, Analytic Digitigrade IK & Verlet Tail
        # ------------------------------------------------------------------
        self._update_pose_and_ik(dt, cmd)

    def _on_land(self, z_surf: float, ledge: LedgeSurface | None) -> None:
        impact = _clamp(-self.vz / 3.4, 0.0, 1.0)
        self.land_impact = impact
        self.land_spring_v = -0.85 * impact
        self.pz = z_surf + 0.142
        self.surface_z = z_surf
        self.standing_ledge = ledge
        self._latched_ledge_id = ledge.ledge_id if ledge is not None else None
        self.vz = ledge.vz if ledge is not None else 0.0
        self.vx *= 0.55
        self.grounded = True
        self._armed_wall_kick = None
        if self.pounce_stage == 2:
            self.pounce_stage = 3
            self._pounce_timer = 0.15

    # ------------------------------------------------------------------
    # Soft-Body Posture Morphing + World-Locked 2-Bone Digitigrade IK
    # ------------------------------------------------------------------
    def _update_pose_and_ik(self, dt: float, cmd: ProceduralCommand) -> None:
        f = self.facing
        post = cmd.posture
        t = self.time
        breath = math.sin(t * (1.45 if post == "loaf" else 2.5))

        # Target spine & head silhouette by posture (smoothly blended every frame!)
        tgt_pelvis_h = 0.142
        tgt_chest_h = 0.150
        tgt_spine_len = 0.114
        tgt_head_x = 0.044
        tgt_head_z = 0.092
        tgt_loaf = 0.0
        tgt_pitch = 0.0

        if self.is_grabbed:
            tgt_pelvis_h = 0.080
            tgt_chest_h = 0.165
            tgt_spine_len = 0.032
            tgt_head_x = 0.008
            tgt_head_z = 0.078
        elif self.wall_kick_timer > 0.0:
            tgt_pelvis_h = 0.130
            tgt_chest_h = 0.178
            tgt_spine_len = 0.095
            tgt_head_x = 0.032
            tgt_head_z = 0.088
        elif not self.grounded:
            # Sleek expressive aerial arc!
            vz_n = _clamp(self.vz / 2.8, -1.0, 1.0)
            tgt_pelvis_h = 0.136 - 0.015 * vz_n
            tgt_chest_h = 0.152 + 0.028 * vz_n
            tgt_spine_len = 0.128 + 0.014 * abs(vz_n)
            tgt_head_x = 0.052
            tgt_head_z = 0.084
            tgt_pitch = _clamp(-0.28 * vz_n * f, -0.35, 0.35)
        elif self.pounce_stage == 1 or post == "stalk_wiggle":
            # Adorable low cat crouch anticipation (chest low, cute rump high!)
            tgt_pelvis_h = 0.152
            tgt_chest_h = 0.096
            tgt_spine_len = 0.118
            tgt_head_x = 0.054
            tgt_head_z = 0.072
        elif post == "loaf":
            tgt_pelvis_h = 0.068 + 0.004 * breath
            tgt_chest_h = 0.082 + 0.004 * breath
            tgt_spine_len = 0.076
            tgt_head_x = 0.030
            tgt_head_z = 0.074
            tgt_loaf = 1.0
        elif post in ("sit", "groom_paw", "groom_ear", "groom_chest", "bat_cursor"):
            # Compact upright adorable fox-kitten sit!
            tgt_pelvis_h = 0.084
            tgt_chest_h = 0.164 + 0.003 * breath
            tgt_spine_len = 0.064
            tgt_head_x = 0.022
            tgt_head_z = 0.088
            if post == "groom_chest":
                # Head dips warmly down to lick fluffy chest ruff!
                dip = 0.5 + 0.5 * math.sin(cmd.micro_phase * math.pi * 2.0)
                tgt_head_x = 0.030
                tgt_head_z = 0.052 - 0.016 * dip
            elif post == "groom_paw":
                dip = 0.5 + 0.5 * math.sin(cmd.micro_phase * math.pi * 2.0)
                tgt_head_z = 0.078 - 0.012 * dip
        elif post == "stretch":
            sp = cmd.stretch_phase
            if sp < 0.58:
                # Phase 1: Play-bow downward front stretch!
                s1 = math.sin((sp / 0.58) * math.pi)
                tgt_pelvis_h = 0.145 + 0.036 * s1
                tgt_chest_h = 0.150 - 0.068 * s1
                tgt_spine_len = 0.116 + 0.036 * s1
                tgt_head_x = 0.055
                tgt_head_z = 0.064 + 0.020 * (1.0 - s1)
            else:
                # Phase 2: Cute Halloween arched-back stretch!
                s2 = math.sin(((sp - 0.58) / 0.42) * math.pi)
                tgt_pelvis_h = 0.148 + 0.022 * s2
                tgt_chest_h = 0.156 + 0.024 * s2
                tgt_spine_len = 0.114 - 0.024 * s2
                tgt_head_x = 0.036
                tgt_head_z = 0.095
        elif post in ("creep", "crouch_stalk"):
            tgt_pelvis_h = 0.118
            tgt_chest_h = 0.106
            tgt_spine_len = 0.128
            tgt_head_x = 0.058
            tgt_head_z = 0.072
        elif post == "edge_peek":
            tgt_pelvis_h = 0.144
            tgt_chest_h = 0.124
            tgt_spine_len = 0.124
            tgt_head_x = 0.068
            tgt_head_z = 0.068
        elif post == "startled":
            tgt_pelvis_h = 0.162
            tgt_chest_h = 0.168
            tgt_spine_len = 0.096
            tgt_head_x = 0.034
            tgt_head_z = 0.096
        elif post == "bound":
            g = math.sin(self._gait_clock)
            tgt_pelvis_h = 0.146 - 0.014 * g
            tgt_chest_h = 0.156 + 0.020 * g
            tgt_spine_len = 0.118 + 0.022 * abs(g)
            tgt_head_x = 0.052
            tgt_head_z = 0.088
        elif post == "trot":
            bob = abs(math.sin(self._gait_clock)) * 0.011
            tgt_pelvis_h = 0.142 + bob
            tgt_chest_h = 0.152 + bob * 1.15
            tgt_spine_len = 0.116
            tgt_head_x = 0.048
            tgt_head_z = 0.092
        else:
            # Serene alert stand with gentle living breath
            tgt_pelvis_h = 0.142 + 0.003 * breath
            tgt_chest_h = 0.152 + 0.004 * breath
            tgt_spine_len = 0.114
            tgt_head_x = 0.044
            tgt_head_z = 0.094

        # Apply landing cushion spring cleanly to chest/pelvis height
        spring_dz = self.land_spring if self.grounded else 0.0
        blend = min(1.0, dt * 11.0)
        self._pelvis_h = _lerp(self._pelvis_h, tgt_pelvis_h + spring_dz * 0.9, blend)
        self._chest_h = _lerp(self._chest_h, tgt_chest_h + spring_dz * 1.15, blend)
        self._spine_len = _lerp(self._spine_len, tgt_spine_len, blend)
        self._head_off_x = _lerp(self._head_off_x, tgt_head_x, blend)
        self._head_off_z = _lerp(self._head_off_z, tgt_head_z, blend)
        self._loaf_blend = _lerp(self._loaf_blend, tgt_loaf, min(1.0, dt * 6.0))
        if not self.is_grabbed and self.wall_kick_timer <= 0.0:
            self.body_pitch = _lerp(self.body_pitch, tgt_pitch, min(1.0, dt * 10.0))

        # World coordinates of pelvis, chest, head
        base_z = self.surface_z if self.grounded else (self.pz - 0.142)
        half_sp = 0.5 * self._spine_len
        if self.is_grabbed:
            ang = self._dangle_angle
            chest_x = self.px
            chest_z = base_z + self._chest_h
            pelvis_x = chest_x + math.sin(ang) * 0.095
            pelvis_z = chest_z - math.cos(ang) * 0.095
            head_x = chest_x + math.sin(ang * 0.25) * 0.015
            head_z = chest_z + 0.075
        else:
            pelvis_x = self.px - f * half_sp
            pelvis_z = base_z + self._pelvis_h
            chest_x = self.px + f * half_sp
            chest_z = base_z + self._chest_h
            head_x = chest_x + f * self._head_off_x
            head_z = chest_z + self._head_off_z

        # Smooth head look pitch toward look target
        dx_look = (cmd.look_x - head_x) * f
        dz_look = cmd.look_z - head_z
        des_head_pitch = _clamp(-math.atan2(dz_look, max(0.18, abs(dx_look) + 0.14)) * 0.55, -0.32, 0.34)
        if post == "groom_chest":
            des_head_pitch = 0.44
        elif post == "groom_paw":
            des_head_pitch = 0.24
        self._head_pitch = _lerp(self._head_pitch, des_head_pitch, min(1.0, dt * 10.0))

        # Spring-damped lively passive ears responding to vertical velocity & head pitch!
        ear_tgt = _clamp(-self.vz * 0.12 - self._head_pitch * 0.25, -0.35, 0.35)
        for is_right in (False, True):
            ep = self._ear_r_pitch if is_right else self._ear_l_pitch
            ev = self._ear_vel_r if is_right else self._ear_vel_l
            acc = 75.0 * (ear_tgt - ep) - 8.5 * ev
            ev += acc * dt
            ep = _clamp(ep + ev * dt, -0.45, 0.45)
            if is_right:
                self._ear_r_pitch, self._ear_vel_r = ep, ev
            else:
                self._ear_l_pitch, self._ear_vel_l = ep, ev

        # ------------------------------------------------------------------
        # World-Space Footstep Planner (Zero Foot-Sliding!)
        # ------------------------------------------------------------------
        speed_abs = abs(self.vx - (self.standing_ledge.vx if self.standing_ledge else 0.0))
        if self.grounded and speed_abs > 0.05:
            gait_freq = 2.6 + 2.2 * speed_abs if post == "bound" else (1.7 + 2.4 * speed_abs)
            self._gait_clock = (self._gait_clock + 2.0 * math.pi * gait_freq * dt) % (2.0 * math.pi)

        # Ideal rest/anchor paw X offsets relative to root
        if post == "stretch" and cmd.stretch_phase < 0.58:
            s1 = math.sin((cmd.stretch_phase / 0.58) * math.pi)
            anchor_off = {
                "paw_fl": f * (0.072 + 0.068 * s1),
                "paw_fr": f * (0.064 + 0.062 * s1),
                "paw_bl": -f * (0.068 + 0.012 * s1),
                "paw_br": -f * (0.060 + 0.010 * s1),
            }
        elif post in ("sit", "groom_paw", "groom_ear", "groom_chest", "bat_cursor"):
            anchor_off = {
                "paw_fl": f * 0.054,
                "paw_fr": f * 0.044,
                "paw_bl": -f * 0.022,
                "paw_br": -f * 0.032,
            }
        elif post == "surf":
            anchor_off = {"paw_fl": f * 0.088, "paw_fr": f * 0.074, "paw_bl": -f * 0.088, "paw_br": -f * 0.074}
        else:
            anchor_off = {"paw_fl": f * 0.066, "paw_fr": f * 0.052, "paw_bl": -f * 0.068, "paw_br": -f * 0.054}

        # Advance paws cleanly!
        carry_dx = (self.standing_ledge.vx * dt) if (self.grounded and self.standing_ledge is not None) else 0.0
        step_dur = 0.15 if post == "bound" else (0.28 if post == "creep" else 0.19)
        step_thresh = 0.058 if post == "creep" else (0.095 if post == "bound" else 0.072)
        step_lift = 0.024 if post == "creep" else (0.056 if post == "bound" else 0.038)

        # Diagonal gait pairing (`fl`+`br` alternate with `fr`+`bl`) for trot; front/back pairing for bound
        pairs_busy = {
            "paw_fl": self._paws["paw_fr"].stepping,
            "paw_fr": self._paws["paw_fl"].stepping,
            "paw_bl": self._paws["paw_br"].stepping,
            "paw_br": self._paws["paw_bl"].stepping,
        }

        for pname, paw in self._paws.items():
            is_front = pname in ("paw_fl", "paw_fr")
            if self.is_grabbed:
                # Cute gently dangling/kicking paws in the air!
                kick = math.sin(t * 7.5 + (0.0 if is_front else 2.2) + (1.1 if pname.endswith("r") else 0.0)) * 0.018
                tx = (chest_x if is_front else pelvis_x) + (0.018 if pname.endswith("l") else -0.018) + kick
                tz = (chest_z - 0.105) if is_front else (pelvis_z - 0.115)
                paw.x = _lerp(paw.x, tx, min(1.0, dt * 16.0))
                paw.z = _lerp(paw.z, tz, min(1.0, dt * 16.0))
                paw.contact = False
                paw.stepping = False
            elif self.wall_kick_timer > 0.0:
                # All 4 paws pressed crisply against vertical parkour wall!
                wx = self._wall_kick_wall_x
                wz = (chest_z + 0.01) if is_front else (pelvis_z - 0.04)
                paw.x = _lerp(paw.x, wx, min(1.0, dt * 32.0))
                paw.z = _lerp(paw.z, wz, min(1.0, dt * 32.0))
                paw.contact = True
                paw.stepping = False
            elif self.clamber_timer > 0.0 and self._clamber_edge is not None:
                ex, ez = self._clamber_edge
                if is_front:
                    paw.x = _lerp(paw.x, ex + f * 0.02, min(1.0, dt * 28.0))
                    paw.z = _lerp(paw.z, ez, min(1.0, dt * 28.0))
                    paw.contact = True
                else:
                    paw.x = _lerp(paw.x, pelvis_x - f * 0.02, min(1.0, dt * 18.0))
                    paw.z = _lerp(paw.z, pelvis_z - 0.075, min(1.0, dt * 18.0))
                    paw.contact = False
                paw.stepping = False
            elif not self.grounded:
                # Expressive aerial leap pose: front paws reach gracefully forward, hind legs trail/tuck!
                vz_n = _clamp(self.vz / 2.6, -1.0, 1.0)
                if is_front:
                    reach_x = chest_x + f * (0.082 + 0.016 * (1.0 if pname == "paw_fl" else -1.0))
                    reach_z = chest_z - (0.078 - 0.032 * vz_n)
                else:
                    reach_x = pelvis_x - f * (0.055 + 0.038 * max(0.0, vz_n)) + (0.014 if pname == "paw_bl" else -0.014)
                    reach_z = pelvis_z - (0.095 + 0.018 * max(0.0, vz_n))
                paw.x = _lerp(paw.x, reach_x, min(1.0, dt * 15.0))
                paw.z = _lerp(paw.z, reach_z, min(1.0, dt * 15.0))
                paw.contact = False
                paw.stepping = False
            else:
                # Grounded: world-locked footsteps!
                ideal_x = self.px + anchor_off[pname]
                if self.standing_ledge is not None:
                    ideal_x = _clamp(ideal_x, self.standing_ledge.x_min + 0.02, self.standing_ledge.x_max - 0.02)

                if paw.stepping:
                    paw.step_t += dt / step_dur
                    if paw.step_t >= 1.0:
                        paw.x = paw.end_x
                        paw.z = self.surface_z
                        paw.stepping = False
                        paw.contact = True
                    else:
                        u = _smoothstep(paw.step_t)
                        paw.x = _lerp(paw.start_x, paw.end_x, u)
                        paw.z = _lerp(paw.start_z, self.surface_z, u) + math.sin(paw.step_t * math.pi) * paw.lift_h
                        paw.contact = False
                else:
                    paw.x += carry_dx
                    paw.z = _lerp(paw.z, self.surface_z, min(1.0, dt * 28.0))
                    paw.contact = True
                    err_x = ideal_x - paw.x
                    # Trigger step when body moves far enough from planted paw (and paired foot isn't already lifted)
                    if abs(err_x) > step_thresh and not pairs_busy[pname]:
                        lead = _clamp(self.vx * step_dur * 0.55, -0.085, 0.085)
                        end_x = ideal_x + lead
                        if self.standing_ledge is not None:
                            end_x = _clamp(end_x, self.standing_ledge.x_min + 0.02, self.standing_ledge.x_max - 0.02)
                        paw.stepping = True
                        paw.step_t = 0.0
                        paw.start_x = paw.x
                        paw.start_z = paw.z
                        paw.end_x = end_x
                        paw.end_z = self.surface_z
                        paw.lift_h = step_lift * _clamp(abs(err_x) / step_thresh, 0.65, 1.35)
                        pairs_busy[pname] = True
                    elif abs(err_x) > 0.14:
                        # Hard catch-up (e.g. instant turnaround)
                        paw.x = _lerp(paw.x, ideal_x, min(1.0, dt * 18.0))

        # ------------------------------------------------------------------
        # Solve 2-Bone Analytic Digitigrade IK for All 4 Legs
        # ------------------------------------------------------------------
        sh_x = chest_x + f * 0.018
        sh_z = chest_z - 0.026
        hi_x = pelvis_x - f * 0.014
        hi_z = pelvis_z - 0.020

        # Front elbows & hind hocks both bend subtly backward (-f) for exact chibi Spirit Fox silhouette!
        fl_kx, fl_kz, fl_px, fl_pz = solve_2bone_ik(sh_x, sh_z, self._paws["paw_fl"].x, self._paws["paw_fl"].z, 0.068, 0.068, -f)
        fr_kx, fr_kz, fr_px, fr_pz = solve_2bone_ik(sh_x - f * 0.006, sh_z, self._paws["paw_fr"].x, self._paws["paw_fr"].z, 0.068, 0.068, -f)
        bl_kx, bl_kz, bl_px, bl_pz = solve_2bone_ik(hi_x, hi_z, self._paws["paw_bl"].x, self._paws["paw_bl"].z, 0.072, 0.074, -f)
        br_kx, br_kz, br_px, br_pz = solve_2bone_ik(hi_x + f * 0.006, hi_z, self._paws["paw_br"].x, self._paws["paw_br"].z, 0.072, 0.074, -f)

        # ------------------------------------------------------------------
        # 4-Link Verlet Spring Plush Fox Tail (Organic Counterbalance & Mood!)
        # ------------------------------------------------------------------
        tail_base_x = pelvis_x - f * 0.036
        tail_base_z = pelvis_z + 0.010
        seg_lens = (0.044, 0.046, 0.048, 0.050)

        # Mood-driven tail posture curve
        if cmd.pet_happy:
            wag = math.sin(t * 11.0) * 0.045
            lift_bias = 0.065
        elif post == "stalk_wiggle" or post == "creep":
            # Low hunting tail with twitchy tip!
            wag = math.sin(t * 9.5) * 0.028
            lift_bias = -0.010
        elif cmd.puffed_tail or post == "startled":
            wag = 0.0
            lift_bias = 0.095
        elif post == "loaf":
            wag = math.sin(t * 1.2) * 0.006
            lift_bias = 0.024
        elif post == "stretch" and cmd.stretch_phase < 0.58:
            wag = math.sin(t * 3.0) * 0.015
            lift_bias = 0.085
        else:
            wag = math.sin(t * 3.0) * 0.018
            lift_bias = 0.052

        for i in range(4):
            cx_t, cz_t = self._tail_pts[i]
            px_t, pz_t = self._tail_prev[i]
            vx_t = (cx_t - px_t) * 0.84
            vz_t = (cz_t - pz_t) * 0.84
            self._tail_prev[i] = [cx_t, cz_t]

            # Ideal artistic curve target for link i (sweeping S-plume up behind back!)
            frac = (i + 1) / 4.0
            if self.is_grabbed:
                ideal_tx = tail_base_x + math.sin(self._dangle_angle) * (0.05 * (i + 1)) + wag * frac
                ideal_tz = tail_base_z - 0.045 * (i + 1)
            elif not self.grounded:
                # Aerodynamic trailing plume opposite velocity!
                ideal_tx = tail_base_x - f * (0.048 * (i + 1)) - _clamp(self.vx * 0.03 * frac, -0.05, 0.05)
                ideal_tz = tail_base_z + (0.022 - _clamp(self.vz * 0.025, -0.05, 0.06)) * (i + 1)
            else:
                ideal_tx = tail_base_x - f * (0.044 * (i + 1) * (1.0 - 0.25 * frac)) + wag * (frac * frac)
                ideal_tz = tail_base_z + lift_bias * (i + 1) * 0.48 + 0.018 * math.sin(frac * math.pi)

            stiff = 0.24 + 0.06 * (1.0 - frac)
            nx = cx_t + vx_t + (ideal_tx - cx_t) * stiff
            nz = cz_t + vz_t + (ideal_tz - cz_t) * stiff
            # Keep tail softly above floor/surface
            nz = max(base_z + 0.018, nz)
            self._tail_pts[i] = [nx, nz]

        # Distance constraints along tail chain (2 iterations)
        for _ in range(2):
            prev_x, prev_z = tail_base_x, tail_base_z
            for i in range(4):
                dx = self._tail_pts[i][0] - prev_x
                dz = self._tail_pts[i][1] - prev_z
                d = max(1e-4, math.hypot(dx, dz))
                L = seg_lens[i]
                self._tail_pts[i][0] = prev_x + dx * (L / d)
                self._tail_pts[i][1] = prev_z + dz * (L / d)
                prev_x, prev_z = self._tail_pts[i][0], self._tail_pts[i][1]

        # Cache full pose dict for instant zero-allocation export
        spine_pitch = math.atan2(chest_z - pelvis_z, max(0.01, abs(chest_x - pelvis_x))) * f
        self._cached_bodies = {
            "pelvis": [round(pelvis_x, 4), round(pelvis_z, 4), round(self.body_pitch, 4)],
            "chest": [round(chest_x, 4), round(chest_z, 4), round(spine_pitch, 4)],
            "head": [round(head_x, 4), round(head_z, 4), round(self._head_pitch, 4)],
            "ear_l": [round(head_x, 4), round(head_z + 0.05, 4), round(self._ear_l_pitch, 4)],
            "ear_r": [round(head_x, 4), round(head_z + 0.05, 4), round(self._ear_r_pitch, 4)],
            "fl_upper": [round(sh_x, 4), round(sh_z, 4), 0.0],
            "fl_lower": [round(fl_kx, 4), round(fl_kz, 4), 0.0],
            "fr_upper": [round(sh_x - f * 0.006, 4), round(sh_z, 4), 0.0],
            "fr_lower": [round(fr_kx, 4), round(fr_kz, 4), 0.0],
            "bl_upper": [round(hi_x, 4), round(hi_z, 4), 0.0],
            "bl_lower": [round(bl_kx, 4), round(bl_kz, 4), 0.0],
            "br_upper": [round(hi_x + f * 0.006, 4), round(hi_z, 4), 0.0],
            "br_lower": [round(br_kx, 4), round(br_kz, 4), 0.0],
            "tail_1": [round(self._tail_pts[0][0], 4), round(self._tail_pts[0][1], 4), 0.0],
            "tail_2": [round(self._tail_pts[1][0], 4), round(self._tail_pts[1][1], 4), 0.0],
            "tail_3": [round(self._tail_pts[2][0], 4), round(self._tail_pts[2][1], 4), 0.0],
        }
        self._cached_sites = {
            "paw_fl": [round(fl_px, 4), round(fl_pz, 4)],
            "paw_fr": [round(fr_px, 4), round(fr_pz, 4)],
            "paw_bl": [round(bl_px, 4), round(bl_pz, 4)],
            "paw_br": [round(br_px, 4), round(br_pz, 4)],
            "head": [round(head_x, 4), round(head_z, 4)],
            "chest": [round(chest_x, 4), round(chest_z, 4)],
            "pelvis": [round(pelvis_x, 4), round(pelvis_z, 4)],
            "tail_tip": [round(self._tail_pts[3][0], 4), round(self._tail_pts[3][1], 4)],
        }

    def get_render_pose(self) -> dict[str, Any]:
        # Map posture to legacy skill_id (2 = LOAF triggers cute loaf body in AdaRendererView!)
        skill_id = 2 if self._loaf_blend > 0.55 else 0
        return {
            "bodies": self._cached_bodies,
            "sites": self._cached_sites,
            "facing": self.facing,
            "view_yaw": round(float(self.last_cmd.view_yaw_target), 3),
            "head_tilt": round(float(self.last_cmd.head_tilt), 3),
            "skill_id": skill_id,
            "pounce_stage": int(self.pounce_stage),
            "clamber": bool(self.clamber_timer > 0.0),
            "wall_kick": bool(self.wall_kick_timer > 0.0 or self.wall_kick_cooldown > 0.24),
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
        drives: dict[str, float],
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
            "skill_name": f"IK:{self.last_cmd.posture}",
            "obs_min": round(float(drives.get("groom", 0.0)), 2),
            "obs_max": round(float(drives.get("sleep", 0.0)), 2),
            "act_norm": round(float(drives.get("play", 0.0)), 2),
            "act_max": round(float(drives.get("affection", 0.0)), 2),
            "sck_active": bool(sck_active),
            "version": version,
        }
