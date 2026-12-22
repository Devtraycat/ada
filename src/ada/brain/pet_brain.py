"""Ada v4 PetBrain: Coherent Living Pet Mind + Multi-Hop Parkour Graph Planner (Ledges + Vertical Walls).

Key upgrades over v3:
1. Wrapped `ada_pitch` into [-pi, +pi] — eliminates the infinite RECOVER_LAND lock after a 360-deg spin!
2. Real Multi-Hop Parkour Pathfinder (Dijkstra over horizontal ledges + vertical UI walls):
   - Direct upward pounces (`<= 0.52m`), horizontal gap-hops across adjacent cards, drop-downs,
     AND agile **vertical wall-kicks** (scaling up to `0.84m` off sidebar dividers & window edges!).
   - NEVER picks an unreachable floating target — every excursion has a verified step-by-step route!
3. Target Commitment & Hysteresis:
   - Commits cleanly to her current route until arrival (no chaotic mid-stride target jumping!).
   - Tracks subtle UI jitter by spatial matching instead of discarding her plan.
4. Calm, Natural Living Rhythm & Reaction Cooldowns:
   - Proper dwell times (calm sitting, grooming, yawning -> loaf nap -> wake stretch), gentle cursor
     head-tracking, and cooldowns on `BAT_CURSOR` / `STARTLED_BOOP` / `CURIOUS_SNIFF` so she feels
     like a real poised, curious fox-kitten rather than a twitchy state machine.
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
import random

from ada.motion.cpg import (
    SKILL_BOUND,
    SKILL_IDLE,
    SKILL_LOAF,
    SKILL_POUNCE,
    SKILL_RECOVER,
    SKILL_SIT,
    SKILL_STRETCH,
    SKILL_TROT,
)
from ada.sim.env import MAX_LEAP_DX, MAX_LEAP_DZ, PetCommand
from ada.sim.world import LedgeSurface, WallSurface


def _wrap_angle(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


@dataclass
class PetMood:
    energy: float = 0.78
    curiosity: float = 0.65
    arousal: float = 0.15
    affection: float = 0.62
    state: str = "SIT_WATCH"
    expression: str = "normal"   # normal | happy | curious | surprised | sleepy | wide | yawn
    ear_mode: str = "normal"     # normal | perk | airplane | sleepy | twitch_l | twitch_r
    micro_anim: str = "none"     # none | groom | bat | wiggle | yawn | shake
    micro_phase: float = 0.0     # 0..1 continuous animation progress for micro-behaviors
    blink: float = 0.0


@dataclass
class ParkourStep:
    """One verified atomic parkour maneuver from current platform to next platform."""

    mode: str                 # "walk" | "pounce" | "gap_hop" | "wall_kick" | "drop"
    takeoff_x: float
    land_x: float
    land_z: float
    target_ledge_id: int      # 0 = desktop floor
    wall_x: float = 0.0
    wall_z: float = 0.0


@dataclass
class _NavNode:
    ledge_id: int
    x_min: float
    x_max: float
    z: float
    kind: str

    @property
    def cx(self) -> float:
        return 0.5 * (self.x_min + self.x_max)

    @property
    def width(self) -> float:
        return self.x_max - self.x_min

    def clamp_x(self, x: float, pad: float = 0.11) -> float:
        p = min(pad, 0.35 * self.width)
        return max(self.x_min + p, min(self.x_max - p, x))


class PetBrain:
    def __init__(self, screen_width_m: float = 5.4, screen_height_m: float = 3.5) -> None:
        self.screen_w = screen_width_m
        self.screen_h = screen_height_m
        self.mood = PetMood()
        self.rng = random.Random(23)

        self._state_timer = 4.2
        self._blink_timer = 2.6
        self._blink_phase = 0.0
        self._ear_twitch_timer = 3.6
        self._ear_twitch_rem = 0.0
        self._ear_twitch_side = "twitch_l"

        self._drop_timer = 0.0
        self._stretch_elapsed = 0.0
        self._micro_elapsed = 0.0
        self._micro_dur = 1.0
        self._peek_done = False

        # Committed multi-hop parkour plan
        self._plan: list[ParkourStep] = []
        self._final_x = 0.5 * screen_width_m
        self._final_z = 0.25
        self._final_ledge_id: int = 0
        self._route_elapsed = 0.0
        self._step_elapsed = 0.0
        self._step_attempts = 0
        self._did_wiggle_this_step = False
        self._pending_launch: ParkourStep | None = None

        # Cooldowns so reactions feel calm & organic (never twitchy!)
        self._bat_cooldown = 0.0
        self._startle_cooldown = 0.0
        self._sniff_cooldown = 0.0
        self._launch_cooldown = 0.0

        self._last_cursor = (0.5 * screen_width_m, 0.5 * screen_height_m)
        self._cursor_idle_s = 0.0
        self._pet_accum = 0.0
        self._last_standing_ledge_id: int | None = None
        self._facing_mem = 1.0
        self._was_airborne = False

    def get_debug_plan_points(self) -> list[list[float]]:
        pts: list[list[float]] = []
        for s in self._plan:
            if s.mode == "wall_kick":
                pts.append([round(s.wall_x, 3), round(s.wall_z, 3)])
            pts.append([round(s.land_x, 3), round(s.land_z, 3)])
        return pts

    def update(
        self,
        dt: float,
        ada_pos: tuple[float, float],
        ada_vel: tuple[float, float],
        ada_pitch: float,
        ledges: list[LedgeSurface],
        standing_ledge: LedgeSurface | None,
        cursor_pos: tuple[float, float],
        is_grabbed: bool,
        screen_w: float,
        screen_h: float,
        walls: list[WallSurface] | None = None,
    ) -> tuple[PetCommand, PetMood, tuple[float, float]]:
        self.screen_w = max(2.0, screen_w)
        self.screen_h = max(1.5, screen_h)
        ax, az = ada_pos
        vx, vz = ada_vel
        cx, cz = cursor_pos
        pitch = _wrap_angle(ada_pitch)
        walls_list = walls or []

        if abs(vx) > 0.14:
            self._facing_mem = 1.0 if vx > 0 else -1.0

        cvx = (cx - self._last_cursor[0]) / max(dt, 1e-4)
        cvz = (cz - self._last_cursor[1]) / max(dt, 1e-4)
        cursor_speed = math.hypot(cvx, cvz)
        self._last_cursor = (cx, cz)
        self._cursor_idle_s = (self._cursor_idle_s + dt) if cursor_speed < 0.08 else 0.0

        dist_cursor = math.hypot(cx - ax, cz - (az + 0.10))
        poke_impulse = (0.0, 0.0)

        # Tick cooldowns & organic micro-clocks
        self._bat_cooldown = max(0.0, self._bat_cooldown - dt)
        self._startle_cooldown = max(0.0, self._startle_cooldown - dt)
        self._sniff_cooldown = max(0.0, self._sniff_cooldown - dt)
        self._launch_cooldown = max(0.0, self._launch_cooldown - dt)
        if self._drop_timer > 0.0:
            self._drop_timer = max(0.0, self._drop_timer - dt)

        # Organic eye blinking
        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            self._blink_phase = 0.14
            self._blink_timer = self.rng.uniform(2.5, 5.6)
        if self._blink_phase > 0.0:
            self._blink_phase = max(0.0, self._blink_phase - dt)
            self.mood.blink = math.sin((self._blink_phase / 0.14) * math.pi)
        else:
            self.mood.blink = 0.0

        # Independent organic ear twitches
        self._ear_twitch_timer -= dt
        if self._ear_twitch_timer <= 0.0:
            self._ear_twitch_rem = 0.22
            self._ear_twitch_side = "twitch_l" if self.rng.random() < 0.5 else "twitch_r"
            self._ear_twitch_timer = self.rng.uniform(3.2, 7.2)
        if self._ear_twitch_rem > 0.0:
            self._ear_twitch_rem = max(0.0, self._ear_twitch_rem - dt)

        # Smooth homeostatic mood dynamics
        self.mood.arousal = max(0.0, self.mood.arousal - 0.26 * dt)
        speed_now = math.hypot(vx, vz)
        if speed_now > 0.28:
            self.mood.energy = max(0.12, self.mood.energy - 0.014 * dt)
            self.mood.curiosity = max(0.20, self.mood.curiosity - 0.012 * dt)
        else:
            self.mood.energy = min(1.0, self.mood.energy + 0.022 * dt)
            self.mood.curiosity = min(1.0, self.mood.curiosity + 0.016 * dt)

        self.mood.micro_anim = "none"
        self.mood.micro_phase = 0.0
        self.mood.ear_mode = self._ear_twitch_side if self._ear_twitch_rem > 0.0 else "normal"

        # --- Priority 1: SCRUFF_DANGLE (mouse grab) ---
        if is_grabbed:
            self._clear_route()
            self.mood.state = "SCRUFF_DANGLE"
            self.mood.expression = "surprised"
            self.mood.ear_mode = "airplane"
            self._was_airborne = True
            return (
                PetCommand(
                    skill_id=SKILL_RECOVER,
                    view_yaw_target=0.0,
                    head_tilt=max(-0.20, min(0.20, -cvx * 0.05)),
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        # --- Priority 2: RECOVER_LAND -> SHAKE_OFF (using WRAPPED pitch!) ---
        is_falling_fast = vz < -1.45 and self.mood.state not in ("PARKOUR_TRAVEL", "POUNCE_LEAP")
        is_tumbled = abs(pitch) > 1.05
        if self.mood.state == "SCRUFF_DANGLE" or is_falling_fast or is_tumbled:
            self._clear_route()
            self.mood.state = "RECOVER_LAND"
            self._state_timer = 0.55
            self.mood.expression = "wide"
            self.mood.ear_mode = "airplane"
            self._was_airborne = True
            return (
                PetCommand(
                    skill_id=SKILL_RECOVER,
                    view_yaw_target=self._facing_mem,
                    look_x=ax + self._facing_mem * 0.35,
                    look_z=max(0.0, az - 0.35),
                ),
                self.mood,
                poke_impulse,
            )

        # Clean landing after toss/tumble -> quick adorable SHAKE_OFF!
        if self._was_airborne and abs(vz) < 0.16 and abs(pitch) < 0.38 and self.mood.state == "RECOVER_LAND":
            self._was_airborne = False
            self.mood.state = "SHAKE_OFF"
            self._micro_elapsed = 0.0
            self._micro_dur = 0.45
            self._state_timer = 0.48

        # --- Priority 3: WINDOW_SURF (standing on a dragged window!) ---
        if standing_ledge is not None and (abs(standing_ledge.vx) > 0.12 or abs(standing_ledge.vz) > 0.08):
            self._clear_route()
            self.mood.state = "WINDOW_SURF"
            self._state_timer = 0.65
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            surf_dir = 1.0 if standing_ledge.vx >= 0 else -1.0
            return (
                PetCommand(
                    skill_id=SKILL_IDLE,
                    target_vx=standing_ledge.vx,
                    wide_brace=True,
                    view_yaw_target=surf_dir,
                    head_tilt=max(-0.15, min(0.15, -standing_ledge.vx * 0.12)),
                    look_x=ax + surf_dir * 0.65,
                    look_z=az + 0.15,
                ),
                self.mood,
                poke_impulse,
            )

        # Track if current standing window closed right underneath Ada
        if self._last_standing_ledge_id is not None and standing_ledge is None and vz < -0.55 and self._drop_timer <= 0.0:
            if not any(l.ledge_id == self._last_standing_ledge_id for l in ledges):
                self._clear_route()
                self.mood.state = "STARTLED_BOOP"
                self._state_timer = 0.80
        self._last_standing_ledge_id = standing_ledge.ledge_id if standing_ledge is not None else None

        # --- Priority 4: STARTLED_BOOP (fast cursor swipe directly across Ada, with cooldown!) ---
        if (
            self._startle_cooldown <= 0.0
            and dist_cursor < 0.18
            and cursor_speed > 2.5
            and self.mood.state not in ("STARTLED_BOOP", "POUNCE_LEAP", "PARKOUR_TRAVEL")
        ):
            self._clear_route()
            self.mood.state = "STARTLED_BOOP"
            self._state_timer = 0.90
            self._startle_cooldown = 5.0
            self.mood.arousal = 1.0
            away = 1.0 if ax >= cx else -1.0
            poke_impulse = (away * 0.72, 0.72)
            self._final_x = max(0.28, min(self.screen_w - 0.28, ax + away * 0.50))
            self._final_z = az

        # --- Priority 5: PETTED_HAPPY (gentle cursor strokes on head) ---
        elif dist_cursor < 0.17 and 0.04 < cursor_speed < 1.10 and self.mood.state != "PARKOUR_TRAVEL":
            self._pet_accum = min(1.5, self._pet_accum + dt)
            if self._pet_accum > 0.18:
                self._clear_route()
                self.mood.state = "PETTED_HAPPY"
                self._state_timer = 1.10
                self.mood.affection = min(1.0, self.mood.affection + 0.25 * dt)
        else:
            self._pet_accum = max(0.0, self._pet_accum - 0.65 * dt)

        # --- Priority 6: BAT_CURSOR (playfully swat once when cursor dangles right by nose, with 7s cooldown) ---
        if (
            self._bat_cooldown <= 0.0
            and self.mood.state in ("SIT_WATCH", "IDLE_STAND")
            and 0.17 < dist_cursor < 0.34
            and 0.16 < cursor_speed < 1.5
            and (cz > az - 0.02)
            and self.rng.random() < 0.14
        ):
            self.mood.state = "BAT_CURSOR"
            self._bat_cooldown = 7.0
            self._micro_elapsed = 0.0
            self._micro_dur = 0.72
            self._state_timer = 0.76

        # Wake gently from LOAF_NAP with a WAKE_STRETCH if cursor approaches closely
        if self.mood.state == "LOAF_NAP" and dist_cursor < 0.28 and cursor_speed > 0.25:
            self.mood.state = "WAKE_STRETCH"
            self._stretch_elapsed = 0.0
            self._state_timer = 0.95

        # --- State Timer Progression (ONLY expires calm/micro states — NEVER interrupts active parkour!) ---
        if self.mood.state != "PARKOUR_TRAVEL":
            self._state_timer -= dt
            if self._state_timer <= 0.0:
                self._choose_next_state(ax, az, cx, cz, dist_cursor, ledges, walls_list, standing_ledge)

        curious_tilt = max(-0.20, min(0.20, (cx - ax) * 0.18)) if dist_cursor < 1.9 else 0.0
        st = self.mood.state

        # --- Calm & Expressive States ---
        if st == "SHAKE_OFF":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "shake"
            self.mood.micro_phase = self._micro_elapsed / self._micro_dur
            self.mood.expression = "happy"
            self.mood.ear_mode = "airplane"
            return PetCommand(skill_id=SKILL_IDLE, target_vx=0.0, view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

        if st == "GROOM_PAW":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "groom"
            self.mood.micro_phase = (self._micro_elapsed * 1.35) % 1.0
            self.mood.expression = "happy"
            self.mood.blink = 0.78
            return (
                PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, head_tilt=0.14, look_x=ax, look_z=az + 0.10),
                self.mood,
                poke_impulse,
            )

        if st == "BAT_CURSOR":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "bat"
            self.mood.micro_phase = self._micro_elapsed / self._micro_dur
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            b_dir = 0.45 if cx >= ax else -0.45
            return (
                PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=b_dir, head_tilt=curious_tilt, look_x=cx, look_z=cz),
                self.mood,
                poke_impulse,
            )

        if st == "SLEEPY_YAWN":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "yawn"
            self.mood.micro_phase = self._micro_elapsed / self._micro_dur
            self.mood.expression = "yawn"
            self.mood.ear_mode = "sleepy"
            self.mood.blink = 0.85 * math.sin(math.pi * self.mood.micro_phase)
            return (
                PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, head_tilt=-0.08, look_x=ax, look_z=az + 0.12),
                self.mood,
                poke_impulse,
            )

        if st == "STALK_WIGGLE":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "wiggle"
            self.mood.micro_phase = self._micro_elapsed / self._micro_dur
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            step = self._pending_launch
            tx = step.wall_x if (step and step.mode == "wall_kick") else (step.land_x if step else self._final_x)
            tz = step.wall_z if (step and step.mode == "wall_kick") else (step.land_z if step else self._final_z)
            p_dir = 1.0 if tx >= ax else -1.0
            return (
                PetCommand(
                    skill_id=SKILL_POUNCE,
                    target_vx=0.0,
                    view_yaw_target=p_dir,
                    look_x=tx,
                    look_z=tz + 0.08,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "PETTED_HAPPY":
            self.mood.expression = "happy"
            self.mood.ear_mode = "sleepy"
            return (
                PetCommand(
                    skill_id=SKILL_SIT,
                    target_vx=0.0,
                    view_yaw_target=0.0,
                    head_tilt=max(-0.24, min(0.24, (cx - ax) * 0.50)),
                    pet_happy=True,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "LOAF_NAP":
            self.mood.expression = "sleepy"
            self.mood.ear_mode = "sleepy"
            self.mood.blink = 0.96
            return (
                PetCommand(
                    skill_id=SKILL_LOAF,
                    target_vx=0.0,
                    view_yaw_target=self._facing_mem * 0.85,
                    look_x=ax + self._facing_mem * 0.18,
                    look_z=az - 0.05,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "WAKE_STRETCH":
            self._stretch_elapsed = min(0.90, self._stretch_elapsed + dt)
            self.mood.expression = "happy" if self._stretch_elapsed < 0.65 else "normal"
            self.mood.ear_mode = "airplane" if self._stretch_elapsed < 0.55 else "perk"
            return (
                PetCommand(
                    skill_id=SKILL_STRETCH,
                    target_vx=0.0,
                    stretch_progress=self._stretch_elapsed / 0.90,
                    view_yaw_target=self._facing_mem,
                    look_x=ax + self._facing_mem * 0.35,
                    look_z=az - 0.04,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "SIT_WATCH":
            self.mood.expression = "normal"
            look_at_cursor = dist_cursor < 2.8 and self._cursor_idle_s < 8.0
            return (
                PetCommand(
                    skill_id=SKILL_SIT,
                    target_vx=0.0,
                    view_yaw_target=0.0,
                    head_tilt=curious_tilt if look_at_cursor else 0.0,
                    look_x=cx if look_at_cursor else ax + self._facing_mem * 0.20,
                    look_z=cz if look_at_cursor else az + 0.18,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "IDLE_STAND":
            self.mood.expression = "normal"
            return (
                PetCommand(
                    skill_id=SKILL_IDLE,
                    target_vx=0.0,
                    view_yaw_target=self._facing_mem * 0.85,
                    head_tilt=curious_tilt * 0.65,
                    look_x=cx if dist_cursor < 2.2 else ax + self._facing_mem * 0.40,
                    look_z=cz if dist_cursor < 2.2 else az + 0.15,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "EDGE_PEEK":
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            return (
                PetCommand(
                    skill_id=SKILL_IDLE,
                    target_vx=0.0,
                    view_yaw_target=self._facing_mem,
                    head_tilt=0.14 * self._facing_mem,
                    look_x=ax + self._facing_mem * 0.24,
                    look_z=max(0.0, az - 0.42),
                ),
                self.mood,
                poke_impulse,
            )

        if st == "STARTLED_BOOP":
            self.mood.expression = "surprised"
            self.mood.ear_mode = "airplane"
            dx = self._final_x - ax
            tvx = math.copysign(min(0.82, abs(dx) * 1.4), dx) if abs(dx) > 0.14 else 0.0
            return (
                PetCommand(
                    skill_id=SKILL_TROT if abs(tvx) > 0.12 else SKILL_IDLE,
                    target_vx=tvx,
                    view_yaw_target=1.0 if cx >= ax else -1.0,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "CURIOUS_SNIFF":
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            dx_c = cx - ax
            # Stay safely on current ledge while sniffing cursor!
            if standing_ledge is not None:
                safe_x = max(standing_ledge.x_min + 0.12, min(standing_ledge.x_max - 0.12, cx))
                dx_c = safe_x - ax
            if abs(dx_c) > 0.28:
                tvx = max(-0.48, min(0.48, dx_c * 0.9))
                return (
                    PetCommand(
                        skill_id=SKILL_TROT,
                        target_vx=tvx,
                        view_yaw_target=1.0 if tvx >= 0 else -1.0,
                        look_x=cx,
                        look_z=cz,
                    ),
                    self.mood,
                    poke_impulse,
                )
            return (
                PetCommand(
                    skill_id=SKILL_SIT,
                    target_vx=0.0,
                    view_yaw_target=0.0,
                    head_tilt=curious_tilt,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        # --- Committed Multi-Hop Parkour Execution (`PARKOUR_TRAVEL`) ---
        return self._execute_parkour_plan(dt, ax, az, vz, cx, cz, dist_cursor, ledges, walls_list, standing_ledge, poke_impulse)

    # ------------------------------------------------------------------
    # Committed Multi-Hop Parkour Plan Execution
    # ------------------------------------------------------------------
    def _clear_route(self) -> None:
        self._plan = []
        self._pending_launch = None
        self._did_wiggle_this_step = False
        self._route_elapsed = 0.0
        self._step_elapsed = 0.0
        self._step_attempts = 0

    def _execute_parkour_plan(
        self,
        dt: float,
        ax: float,
        az: float,
        vz: float,
        cx: float,
        cz: float,
        dist_cursor: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
        poke_impulse: tuple[float, float],
    ) -> tuple[PetCommand, PetMood, tuple[float, float]]:
        self._route_elapsed += dt
        self._step_elapsed += dt
        cur_surf_z = standing_ledge.z_top if standing_ledge is not None else 0.0
        cur_lid = standing_ledge.ledge_id if standing_ledge is not None else 0
        grounded_ish = abs(vz) < 0.25 and abs((az - 0.145) - cur_surf_z) < 0.10

        # Refresh step coordinates gently if visual ledges shifted a few pixels (prevents stale coords without replanning!)
        self._sync_plan_to_live_ledges(ledges)

        # Safety timeout -> settle naturally instead of looping forever!
        if not self._plan or self._route_elapsed > 11.5:
            self._clear_route()
            self.mood.state = "SIT_WATCH"
            self._state_timer = self.rng.uniform(5.0, 9.0)
            return (
                PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, look_x=cx, look_z=cz),
                self.mood,
                poke_impulse,
            )

        step = self._plan[0]

        # Check if we arrived on the current step's destination platform!
        reached_step = False
        if step.mode == "walk":
            if abs(ax - step.land_x) <= 0.13 and abs(cur_surf_z - step.land_z) <= 0.12:
                reached_step = True
        else:
            on_target_ledge = (step.target_ledge_id == 0 and cur_lid == 0) or (
                step.target_ledge_id != 0 and cur_lid == step.target_ledge_id
            )
            near_target_z = abs(cur_surf_z - step.land_z) <= 0.10 and abs(ax - step.land_x) <= 0.55
            if grounded_ish and (on_target_ledge or near_target_z):
                reached_step = True

        if reached_step:
            self._plan.pop(0)
            self._step_elapsed = 0.0
            self._step_attempts = 0
            self._did_wiggle_this_step = False
            self._pending_launch = None
            if not self._plan:
                # Arrived at final destination! Peek over edge if high up, else settle calmly!
                if standing_ledge is not None and standing_ledge.z_top > 0.35 and self.rng.random() < 0.45:
                    self.mood.state = "EDGE_PEEK"
                    self._state_timer = self.rng.uniform(1.1, 1.8)
                else:
                    self.mood.state = "SIT_WATCH"
                    self._state_timer = self.rng.uniform(5.5, 10.5)
                self._final_x = ax
                self._final_z = cur_surf_z
                return (
                    PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, look_x=cx, look_z=cz),
                    self.mood,
                    poke_impulse,
                )
            step = self._plan[0]

        # If a single parkour step stalled (>3.5s), replan once from current position; after 2 retries settle calmly
        if self._step_elapsed > 3.6 and grounded_ish:
            self._step_attempts += 1
            if self._step_attempts >= 2:
                self._clear_route()
                self.mood.state = "SIT_WATCH"
                self._state_timer = self.rng.uniform(5.0, 8.5)
                return (
                    PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, look_x=cx, look_z=cz),
                    self.mood,
                    poke_impulse,
                )
            new_plan = self._plan_parkour_route(ax, standing_ledge, self._final_ledge_id, self._final_x, self._final_z, ledges, walls)
            if new_plan:
                self._plan = new_plan
                self._step_elapsed = 0.0
                self._did_wiggle_this_step = False
                step = self._plan[0]
            else:
                self._clear_route()
                self.mood.state = "SIT_WATCH"
                self._state_timer = self.rng.uniform(4.5, 8.0)
                return (
                    PetCommand(skill_id=SKILL_SIT, target_vx=0.0, view_yaw_target=0.0, look_x=cx, look_z=cz),
                    self.mood,
                    poke_impulse,
                )

        # --- Execute Active Step ---
        # 1. If we just finished STALK_WIGGLE for this step -> LAUNCH immediately!
        if self._pending_launch is not None and grounded_ish and self._launch_cooldown <= 0.0:
            ls = self._pending_launch
            self._pending_launch = None
            self._launch_cooldown = 0.55
            return self._build_launch_cmd(ax, ls, poke_impulse)

        # 2. Walk/bound to takeoff point first
        dx_takeoff = step.takeoff_x - ax
        takeoff_tol = 0.13 if step.mode != "walk" else 0.12

        if step.mode == "walk" or abs(dx_takeoff) > takeoff_tol:
            is_bound = (abs(dx_takeoff) > 1.05 and self.mood.energy > 0.50) or (len(self._plan) > 1 and abs(dx_takeoff) > 0.65)
            speed_cap = 1.05 if is_bound else 0.62
            tvx = max(-speed_cap, min(speed_cap, dx_takeoff * 1.35))
            if abs(tvx) < 0.30:
                tvx = math.copysign(0.32, dx_takeoff)
            self.mood.expression = "curious" if len(self._plan) > 1 else "normal"
            if is_bound:
                self.mood.ear_mode = "airplane"
            return (
                PetCommand(
                    skill_id=SKILL_BOUND if is_bound else SKILL_TROT,
                    target_vx=tvx,
                    view_yaw_target=1.0 if tvx >= 0 else -1.0,
                    goal_x=step.takeoff_x,
                    goal_z=cur_surf_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.14,
                ),
                self.mood,
                poke_impulse,
            )

        # 3. At takeoff point! Execute drop / gap_hop / pounce / wall_kick!
        if step.mode == "drop":
            if self._drop_timer <= 0.0:
                self._drop_timer = 0.30
            dx_land = step.land_x - ax
            tvx = max(-0.48, min(0.48, dx_land * 1.1))
            self.mood.expression = "curious"
            return (
                PetCommand(
                    skill_id=SKILL_TROT,
                    target_vx=tvx,
                    drop_through=True,
                    view_yaw_target=1.0 if dx_land >= 0 else -1.0,
                    goal_x=step.land_x,
                    goal_z=step.land_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.08,
                ),
                self.mood,
                poke_impulse,
            )

        if step.mode in ("pounce", "wall_kick", "gap_hop"):
            if not grounded_ish:
                # Already airborne mid-leap -> keep guiding smoothly toward landing (and keep wall_kick armed!)
                tx = step.land_x
                tz = step.land_z
                return (
                    PetCommand(
                        skill_id=SKILL_POUNCE,
                        target_vx=max(-0.85, min(0.85, (tx - ax) * 1.1)),
                        wall_kick_armed=(step.mode == "wall_kick"),
                        wall_kick_wall_x=step.wall_x,
                        wall_kick_target_x=step.land_x,
                        wall_kick_target_z=step.land_z,
                        view_yaw_target=1.0 if tx >= ax else -1.0,
                        goal_x=tx,
                        goal_z=tz + 0.14,
                        look_x=tx,
                        look_z=tz + 0.10,
                    ),
                    self.mood,
                    poke_impulse,
                )

            if self._launch_cooldown > 0.0:
                return (
                    PetCommand(
                        skill_id=SKILL_POUNCE if step.mode in ("pounce", "wall_kick") else SKILL_IDLE,
                        target_vx=0.0,
                        wall_kick_armed=(step.mode == "wall_kick"),
                        wall_kick_wall_x=step.wall_x,
                        wall_kick_target_x=step.land_x,
                        wall_kick_target_z=step.land_z,
                        view_yaw_target=1.0 if step.land_x >= ax else -1.0,
                        look_x=step.land_x,
                        look_z=step.land_z + 0.10,
                    ),
                    self.mood,
                    poke_impulse,
                )

            # Cute brief butt-wiggle on the first upward leap/wall-kick (skip on flowing gap-hops!)
            if step.mode in ("pounce", "wall_kick") and not self._did_wiggle_this_step and len(self._plan) <= 2:
                self._did_wiggle_this_step = True
                self._pending_launch = step
                self.mood.state = "STALK_WIGGLE"
                self._micro_elapsed = 0.0
                self._micro_dur = 0.34
                self._state_timer = 0.34
                aim_x = step.wall_x if step.mode == "wall_kick" else step.land_x
                aim_z = step.wall_z if step.mode == "wall_kick" else step.land_z
                return (
                    PetCommand(
                        skill_id=SKILL_POUNCE,
                        target_vx=0.0,
                        view_yaw_target=1.0 if aim_x >= ax else -1.0,
                        look_x=aim_x,
                        look_z=aim_z + 0.08,
                    ),
                    self.mood,
                    poke_impulse,
                )

            # Immediate flowing parkour launch!
            self._launch_cooldown = 0.55
            return self._build_launch_cmd(ax, step, poke_impulse)

        return PetCommand(skill_id=SKILL_IDLE, target_vx=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

    def _build_launch_cmd(
        self, ax: float, step: ParkourStep, poke_impulse: tuple[float, float]
    ) -> tuple[PetCommand, PetMood, tuple[float, float]]:
        self.mood.expression = "curious"
        self.mood.ear_mode = "perk"
        if step.mode == "wall_kick":
            # Launch crisply into the vertical wall contact point with wall-kick armed!
            return (
                PetCommand(
                    skill_id=SKILL_POUNCE,
                    target_vx=max(-0.80, min(0.80, (step.wall_x - ax) * 1.4)),
                    pounce_trigger=True,
                    pounce_target_x=step.wall_x,
                    pounce_target_z=step.wall_z,
                    wall_kick_armed=True,
                    wall_kick_wall_x=step.wall_x,
                    wall_kick_target_x=step.land_x,
                    wall_kick_target_z=step.land_z,
                    view_yaw_target=1.0 if step.wall_x >= ax else -1.0,
                    goal_x=step.land_x,
                    goal_z=step.land_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.10,
                ),
                self.mood,
                poke_impulse,
            )
        return (
            PetCommand(
                skill_id=SKILL_POUNCE,
                target_vx=max(-0.75, min(0.75, (step.land_x - ax) * 1.2)),
                pounce_trigger=True,
                pounce_target_x=step.land_x,
                pounce_target_z=step.land_z,
                view_yaw_target=1.0 if step.land_x >= ax else -1.0,
                goal_x=step.land_x,
                goal_z=step.land_z + 0.14,
                look_x=step.land_x,
                look_z=step.land_z + 0.10,
            ),
            self.mood,
            poke_impulse,
        )

    def _sync_plan_to_live_ledges(self, ledges: list[LedgeSurface]) -> None:
        if not self._plan:
            return
        by_id = {l.ledge_id: l for l in ledges if l.active}
        for step in self._plan:
            if step.target_ledge_id == 0:
                continue
            live = by_id.get(step.target_ledge_id)
            if live is None:
                # Spatial proximity fallback (handles visual levelizer ID shifts cleanly!)
                for l in ledges:
                    if l.active and abs(l.z_top - step.land_z) < 0.08 and (l.x_min - 0.10) <= step.land_x <= (l.x_max + 0.10):
                        live = l
                        step.target_ledge_id = l.ledge_id
                        break
            if live is not None:
                pad = min(0.12, 0.30 * (live.x_max - live.x_min))
                step.land_x = max(live.x_min + pad, min(live.x_max - pad, step.land_x))
                step.land_z = live.z_top

    # ------------------------------------------------------------------
    # Multi-Hop Parkour Graph Pathfinder (Horizontal Ledges + Vertical Walls!)
    # ------------------------------------------------------------------
    def _build_nav_nodes(self, ledges: list[LedgeSurface]) -> list[_NavNode]:
        nodes: list[_NavNode] = [
            _NavNode(ledge_id=0, x_min=0.22, x_max=max(0.80, self.screen_w - 0.22), z=0.0, kind="floor")
        ]
        for l in ledges:
            if l.active and 0.06 <= l.z_top <= (self.screen_h - 0.28) and (l.x_max - l.x_min) >= 0.22:
                nodes.append(_NavNode(ledge_id=l.ledge_id, x_min=l.x_min, x_max=l.x_max, z=l.z_top, kind=l.kind))
        return nodes

    def _compute_edge(
        self, u: _NavNode, v: _NavNode, walls: list[WallSurface]
    ) -> tuple[float, ParkourStep] | None:
        dz = v.z - u.z
        # Closest pair of reachable points between u and v
        # If X intervals overlap, use overlap midpoint
        ov_min = max(u.x_min + 0.10, v.x_min + 0.10)
        ov_max = min(u.x_max - 0.10, v.x_max - 0.10)
        if ov_min <= ov_max:
            best_ux = 0.5 * (ov_min + ov_max)
            best_vx = best_ux
            h_gap = 0.0
        elif u.x_max < v.x_min:
            best_ux = u.clamp_x(u.x_max - 0.08, pad=0.08)
            best_vx = v.clamp_x(v.x_min + 0.12, pad=0.10)
            h_gap = best_vx - best_ux
        else:
            best_ux = u.clamp_x(u.x_min + 0.08, pad=0.08)
            best_vx = v.clamp_x(v.x_max - 0.12, pad=0.10)
            h_gap = best_ux - best_vx

        # 1. Direct upward pounce
        if 0.05 < dz <= MAX_LEAP_DZ - 0.02 and h_gap <= MAX_LEAP_DX - 0.05:
            # If landing is directly overhead, step slightly aside so takeoff arc is natural
            if h_gap < 0.08:
                best_ux = u.clamp_x(best_vx - 0.12 if best_vx > u.cx else best_vx + 0.12, pad=0.08)
            cost = 1.0 + 1.3 * dz + 0.6 * h_gap
            return cost, ParkourStep(
                mode="pounce", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id
            )

        # 2. Flowing horizontal gap-hop across adjacent cards/shelves!
        if abs(dz) <= 0.12 and 0.08 <= h_gap <= 0.78:
            cost = 0.9 + 0.9 * h_gap
            return cost, ParkourStep(
                mode="gap_hop", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id
            )

        # 3. Agile Parkour WALL_KICK off a vertical UI divider or window edge (reaches up to 0.84m!)
        if 0.14 < dz <= 0.84 and walls:
            best_wk: tuple[float, ParkourStep] | None = None
            for w in walls:
                if not w.active:
                    continue
                # Wall must cover the mid-climb contact height
                contact_z = min(w.z_max - 0.08, max(w.z_min + 0.10, u.z + min(0.42, 0.55 * dz)))
                if contact_z < u.z + 0.12 or (v.z - contact_z) > 0.56 or contact_z > w.z_max or contact_z < w.z_min:
                    continue
                # Find takeoff on u within [0.14m .. 0.66m] of wall
                u_near = u.clamp_x(w.x, pad=0.08)
                du_wall = abs(u_near - w.x)
                if du_wall > 0.66:
                    continue
                # Step back slightly if right underneath the wall
                if du_wall < 0.16:
                    cand_l = u.clamp_x(w.x - 0.26, pad=0.08)
                    cand_r = u.clamp_x(w.x + 0.26, pad=0.08)
                    u_near = cand_l if abs(cand_l - w.x) >= abs(cand_r - w.x) else cand_r
                # Kick direction is away from wall relative to takeoff side
                kick_dir = -1.0 if w.x >= u_near else 1.0
                # Landing on v should be reachable on the kick side (within 0.78m of wall)
                v_land = v.clamp_x(w.x + kick_dir * 0.34, pad=0.10)
                if (v_land - w.x) * kick_dir >= 0.06 and abs(v_land - w.x) <= 0.82:
                    cost = 1.45 + 1.1 * dz + 0.5 * abs(u_near - w.x)
                    step = ParkourStep(
                        mode="wall_kick",
                        takeoff_x=u_near,
                        land_x=v_land,
                        land_z=v.z,
                        target_ledge_id=v.ledge_id,
                        wall_x=w.x,
                        wall_z=contact_z,
                    )
                    if best_wk is None or cost < best_wk[0]:
                        best_wk = (cost, step)
            if best_wk is not None:
                return best_wk

        # 4. Controlled drop-down to lower ledge/floor
        if dz < -0.10 and h_gap <= 0.55:
            cost = 0.8 + 0.5 * abs(dz) + 0.6 * h_gap
            return cost, ParkourStep(
                mode="drop", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id
            )

        return None

    def _plan_parkour_route(
        self,
        ax: float,
        standing_ledge: LedgeSurface | None,
        goal_ledge_id: int,
        goal_x: float,
        goal_z: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
    ) -> list[ParkourStep] | None:
        nodes = self._build_nav_nodes(ledges)
        id_to_idx = {n.ledge_id: i for i, n in enumerate(nodes)}
        start_lid = standing_ledge.ledge_id if (standing_ledge is not None and standing_ledge.ledge_id in id_to_idx) else 0
        if goal_ledge_id not in id_to_idx:
            return None
        s_idx = id_to_idx[start_lid]
        g_idx = id_to_idx[goal_ledge_id]

        if s_idx == g_idx:
            gx = nodes[g_idx].clamp_x(goal_x)
            return [ParkourStep(mode="walk", takeoff_x=gx, land_x=gx, land_z=nodes[g_idx].z, target_ledge_id=goal_ledge_id)]

        # Dijkstra shortest-cost multi-hop parkour route (max 4 hops for crisp playability)
        dist = [1e9] * len(nodes)
        prev: list[tuple[int, ParkourStep] | None] = [None] * len(nodes)
        dist[s_idx] = 0.0
        pq: list[tuple[float, int, int]] = [(0.0, 0, s_idx)]

        while pq:
            d, hops, u_i = heapq.heappop(pq)
            if d > dist[u_i] + 1e-6:
                continue
            if u_i == g_idx:
                break
            if hops >= 4:
                continue
            u = nodes[u_i]
            for v_i, v in enumerate(nodes):
                if v_i == u_i:
                    continue
                edge = self._compute_edge(u, v, walls)
                if edge is None:
                    continue
                ec, step = edge
                nd = d + ec
                if nd < dist[v_i]:
                    dist[v_i] = nd
                    prev[v_i] = (u_i, step)
                    heapq.heappush(pq, (nd, hops + 1, v_i))

        if prev[g_idx] is None:
            return None

        steps: list[ParkourStep] = []
        cur = g_idx
        while cur != s_idx:
            p = prev[cur]
            assert p is not None
            steps.append(p[1])
            cur = p[0]
        steps.reverse()

        # Append final cozy walk on the destination ledge if final perch x is far from landing point
        final_x = nodes[g_idx].clamp_x(goal_x)
        if abs(steps[-1].land_x - final_x) > 0.20:
            steps.append(
                ParkourStep(
                    mode="walk",
                    takeoff_x=final_x,
                    land_x=final_x,
                    land_z=nodes[g_idx].z,
                    target_ledge_id=goal_ledge_id,
                )
            )
        return steps

    # ------------------------------------------------------------------
    # Calm, Natural Biological State Selector
    # ------------------------------------------------------------------
    def _choose_next_state(
        self,
        ax: float,
        az: float,
        cx: float,
        cz: float,
        dist_cursor: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
    ) -> None:
        self._peek_done = False

        if self.mood.state == "STALK_WIGGLE":
            # Resume committed parkour route immediately (triggers launch on next tick!)
            self.mood.state = "PARKOUR_TRAVEL"
            return

        if self.mood.state == "SLEEPY_YAWN":
            self.mood.state = "LOAF_NAP"
            self._state_timer = self.rng.uniform(10.0, 17.5)
            return

        if self.mood.state == "LOAF_NAP":
            self.mood.state = "WAKE_STRETCH"
            self._stretch_elapsed = 0.0
            self._state_timer = 0.95
            return

        if self.mood.state in ("WAKE_STRETCH", "SHAKE_OFF", "BAT_CURSOR", "EDGE_PEEK", "PETTED_HAPPY"):
            self.mood.state = "SIT_WATCH"
            self._state_timer = self.rng.uniform(4.0, 7.5)
            return

        r = self.rng.random()

        # Quiet desktop or tired -> natural sleepy yawn -> cozy loaf nap!
        if (self.mood.energy < 0.45 or self._cursor_idle_s > 11.0) and r < 0.34:
            self.mood.state = "SLEEPY_YAWN"
            self._micro_elapsed = 0.0
            self._micro_dur = 1.10
            self._state_timer = 1.12
            return

        # Cozy grooming while sitting
        if r < 0.16 and self.mood.state != "GROOM_PAW":
            self.mood.state = "GROOM_PAW"
            self._micro_elapsed = 0.0
            self._micro_dur = 2.8
            self._state_timer = 2.8
            return

        # Stay poised & present (calm sitting / brief standing)
        if r < 0.44 and self.mood.curiosity < 0.85:
            self.mood.state = "SIT_WATCH" if self.rng.random() < 0.78 else "IDLE_STAND"
            self._state_timer = self.rng.uniform(5.0, 9.5)
            return

        # Gentle curiosity toward nearby cursor (with cooldown!)
        if self._sniff_cooldown <= 0.0 and dist_cursor < 1.7 and r < 0.56:
            self.mood.state = "CURIOUS_SNIFF"
            self._sniff_cooldown = 9.0
            self._state_timer = self.rng.uniform(3.2, 5.2)
            return

        # Purposeful Agile Parkour Excursion: pick ONLY verified reachable platforms via Dijkstra!
        nodes = self._build_nav_nodes(ledges)
        cur_lid = standing_ledge.ledge_id if standing_ledge is not None else 0
        candidates: list[tuple[float, _NavNode, float, list[ParkourStep]]] = []

        for n in nodes:
            if n.ledge_id == cur_lid and n.width < 0.75:
                continue
            pad = min(0.16, 0.28 * n.width)
            if n.ledge_id == cur_lid:
                # Pick a spot meaningfully far along the same ledge
                gx = (n.x_min + pad) if ax > n.cx else (n.x_max - pad)
                if abs(gx - ax) < 0.45:
                    continue
            else:
                # Prefer cozy corners of UI cards/inputs/Dock so Ada perches naturally!
                if self.rng.random() < 0.65:
                    gx = (n.x_min + pad) if self.rng.random() < 0.5 else (n.x_max - pad)
                else:
                    gx = self.rng.uniform(n.x_min + pad, n.x_max - pad)

            plan = self._plan_parkour_route(ax, standing_ledge, n.ledge_id, gx, n.z, ledges, walls)
            if not plan:
                continue

            # Weight scenic UI perches (cards, chat inputs, Dock, elevated windows, wall-kick climbs!)
            w_score = 1.0
            if n.kind in ("ax_input", "ui_card"):
                w_score = 2.6
            elif n.kind in ("dock", "win_top"):
                w_score = 1.9
            elif n.kind == "floor":
                w_score = 0.55
            # Slight bonus for exciting vertical parkour climbs (especially wall-kicks!) when energetic
            if self.mood.energy > 0.55:
                if any(s.mode == "wall_kick" for s in plan):
                    w_score *= 1.85
                elif n.z > az + 0.15:
                    w_score *= 1.35
            candidates.append((w_score, n, gx, plan))

        if candidates:
            weights = [c[0] for c in candidates]
            _, chosen_node, gx, plan = self.rng.choices(candidates, weights=weights, k=1)[0]
            self._clear_route()
            self._plan = plan
            self._final_x = gx
            self._final_z = chosen_node.z
            self._final_ledge_id = chosen_node.ledge_id
            self.mood.state = "PARKOUR_TRAVEL"
            self._state_timer = 12.0
            return

        # Fallback: stay calmly seated
        self.mood.state = "SIT_WATCH"
        self._state_timer = self.rng.uniform(4.5, 8.0)
