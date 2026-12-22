"""Ada v0.5.0 FoxKittenMind: Organic Biological Drives + Softmax Utility + Multi-Hop Parkour.

Designed so Ada behaves like a real living creature halfway between a playful fox and an affectionate cat:
- Continuous internal drives (`groom_need`, `sleepiness`, `play_hunt`, `affection`, `composure`) evolve
  organically from real events (landings, tumbles, naps, cursor play, quiet desk time).
- Actions are chosen via temperature-scaled softmax utility over drives (NEVER robotic fixed timers!).
- Multi-stage natural routines:
  * Self-cleaning: `groom_paw` -> `groom_ear` -> `groom_chest` (often triggered naturally after landings/naps/startles!).
  * Sleep cycle: `DROWSY` -> `SLEEPY_YAWN` -> `LOAF_NAP` -> 2-phase `WAKE_STRETCH`.
  * Fox-kitten play: `HEAD_TILT_WATCH`, sneaky `STALK_CREEP`, `BAT_CURSOR`, fox snow-hop `PLAY_POUNCE_SPOT`,
    scenic `EDGE_PEEK`, and committed Dijkstra multi-hop parkour (`pounce`, `gap_hop`, `wall_kick`, `drop`).
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
import random

from ada.procedural.physics_fox import MAX_LEAP_DX, MAX_LEAP_DZ, ProceduralCommand
from ada.sim.world import LedgeSurface, WallSurface


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


@dataclass
class FoxMood:
    groom_need: float = 0.25
    sleepiness: float = 0.22
    play_hunt: float = 0.62
    affection: float = 0.66
    composure: float = 1.00

    state: str = "SIT_WATCH"
    expression: str = "normal"   # normal | happy | curious | surprised | sleepy | wide | yawn
    ear_mode: str = "normal"     # normal | perk | airplane | sleepy | twitch_l | twitch_r
    micro_anim: str = "none"     # none | groom | groom_ear | groom_chest | bat | wiggle | yawn | shake | purr
    micro_phase: float = 0.0
    blink: float = 0.0

    def as_drives_dict(self) -> dict[str, float]:
        return {
            "groom": self.groom_need,
            "sleep": self.sleepiness,
            "play": self.play_hunt,
            "affection": self.affection,
        }


@dataclass
class ParkourStep:
    mode: str                 # walk | pounce | gap_hop | wall_kick | drop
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


class FoxKittenMind:
    def __init__(self, screen_width_m: float = 5.3, screen_height_m: float = 3.4) -> None:
        self.screen_w = screen_width_m
        self.screen_h = screen_height_m
        self.mood = FoxMood()
        self.rng = random.Random(42)

        # Organic variable dwell timer (soft-gated by drives, not rigid ticks)
        self._dwell = 4.5
        self._state_elapsed = 0.0
        self._last_major_action = "SIT_WATCH"

        # Eye blink & independent ear twitch micro-clocks
        self._blink_timer = 2.8
        self._blink_phase = 0.0
        self._ear_twitch_timer = 3.8
        self._ear_twitch_rem = 0.0
        self._ear_twitch_side = "twitch_l"

        # Multi-stage routine progress
        self._groom_stage = 0          # 0=paw, 1=ear, 2=chest
        self._groom_stage_t = 0.0
        self._groom_stage_dur = 2.2
        self._micro_elapsed = 0.0
        self._micro_dur = 1.0
        self._stretch_elapsed = 0.0
        self._drop_timer = 0.0

        # Committed multi-hop parkour state
        self._plan: list[ParkourStep] = []
        self._final_x = 0.5 * screen_width_m
        self._final_z = 0.25
        self._final_ledge_id = 0
        self._route_elapsed = 0.0
        self._step_elapsed = 0.0
        self._step_attempts = 0
        self._did_wiggle_this_step = False
        self._pending_launch: ParkourStep | None = None
        self._launch_cooldown = 0.0
        self._play_hop_done = False

        # Natural reaction cooldowns & memory
        self._bat_cooldown = 0.0
        self._startle_cooldown = 0.0
        self._stalk_cooldown = 0.0
        self._pet_accum = 0.0
        self._last_cursor = (0.5 * screen_width_m, 0.5 * screen_height_m)
        self._cursor_idle_s = 0.0
        self._was_grabbed = False
        self._was_airborne = False
        self._last_standing_ledge_id: int | None = None
        self._facing_mem = 1.0
        self._recent_ledge_ids: list[int] = []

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
        grounded: bool,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
        cursor_pos: tuple[float, float],
        is_grabbed: bool,
        screen_w: float,
        screen_h: float,
    ) -> tuple[ProceduralCommand, FoxMood, tuple[float, float]]:
        self.screen_w = max(2.0, screen_w)
        self.screen_h = max(1.5, screen_h)
        ax, az = ada_pos
        vx, vz = ada_vel
        cx, cz = cursor_pos
        poke_impulse = (0.0, 0.0)

        if abs(vx) > 0.12:
            self._facing_mem = 1.0 if vx > 0 else -1.0

        # Cursor kinematics
        cvx = (cx - self._last_cursor[0]) / max(dt, 1e-4)
        cvz = (cz - self._last_cursor[1]) / max(dt, 1e-4)
        cursor_speed = math.hypot(cvx, cvz)
        self._last_cursor = (cx, cz)
        self._cursor_idle_s = (self._cursor_idle_s + dt) if cursor_speed < 0.08 else 0.0
        dist_cursor = math.hypot(cx - ax, cz - (az + 0.08))

        # Tick cooldowns
        self._state_elapsed += dt
        self._bat_cooldown = max(0.0, self._bat_cooldown - dt)
        self._startle_cooldown = max(0.0, self._startle_cooldown - dt)
        self._stalk_cooldown = max(0.0, self._stalk_cooldown - dt)
        self._launch_cooldown = max(0.0, self._launch_cooldown - dt)
        self._drop_timer = max(0.0, self._drop_timer - dt)

        # Organic eye blink (slower & heavier when drowsy!)
        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            self._blink_phase = 0.16 if self.mood.state != "DROWSY" else 0.42
            self._blink_timer = self.rng.uniform(2.4, 5.8) if self.mood.state != "DROWSY" else self.rng.uniform(0.9, 1.8)
        if self._blink_phase > 0.0:
            self._blink_phase = max(0.0, self._blink_phase - dt)
            dur_b = 0.16 if self.mood.state != "DROWSY" else 0.42
            self.mood.blink = math.sin((self._blink_phase / dur_b) * math.pi)
        else:
            self.mood.blink = 0.0

        # Independent organic ear twitches
        self._ear_twitch_timer -= dt
        if self._ear_twitch_timer <= 0.0:
            self._ear_twitch_rem = 0.22
            self._ear_twitch_side = "twitch_l" if self.rng.random() < 0.5 else "twitch_r"
            self._ear_twitch_timer = self.rng.uniform(3.0, 7.5)
        if self._ear_twitch_rem > 0.0:
            self._ear_twitch_rem = max(0.0, self._ear_twitch_rem - dt)

        # --- Continuous Homeostatic Biological Drives ---
        moving = math.hypot(vx, vz) > 0.22
        if self.mood.state == "LOAF_NAP":
            self.mood.sleepiness = _clamp(self.mood.sleepiness - 0.052 * dt, 0.02, 1.0)
            self.mood.play_hunt = _clamp(self.mood.play_hunt + 0.014 * dt, 0.0, 1.0)
            self.mood.groom_need = _clamp(self.mood.groom_need + 0.016 * dt, 0.0, 1.0)
        elif self.mood.state == "GROOM_ROUTINE":
            self.mood.groom_need = _clamp(self.mood.groom_need - 0.14 * dt, 0.0, 1.0)
            self.mood.composure = _clamp(self.mood.composure + 0.18 * dt, 0.0, 1.0)
            self.mood.sleepiness = _clamp(self.mood.sleepiness + 0.008 * dt, 0.0, 1.0)
        elif moving:
            self.mood.sleepiness = _clamp(self.mood.sleepiness + 0.022 * dt, 0.0, 1.0)
            self.mood.play_hunt = _clamp(self.mood.play_hunt - 0.026 * dt, 0.05, 1.0)
            self.mood.groom_need = _clamp(self.mood.groom_need + 0.015 * dt, 0.0, 1.0)
        else:
            # Calmly perched: sleepiness rises gently if desktop is quiet; play rises if rested & cursor moves!
            quiet_mul = 1.65 if self._cursor_idle_s > 6.0 else 0.75
            self.mood.sleepiness = _clamp(self.mood.sleepiness + 0.011 * quiet_mul * dt, 0.0, 1.0)
            stim = 0.026 if (0.12 < cursor_speed < 2.2 and dist_cursor < 2.0) else 0.010
            if self.mood.sleepiness < 0.55:
                self.mood.play_hunt = _clamp(self.mood.play_hunt + stim * dt, 0.0, 1.0)
            self.mood.groom_need = _clamp(self.mood.groom_need + 0.008 * dt, 0.0, 1.0)
            self.mood.composure = _clamp(self.mood.composure + 0.08 * dt, 0.0, 1.0)

        self.mood.micro_anim = "none"
        self.mood.micro_phase = 0.0
        self.mood.ear_mode = self._ear_twitch_side if self._ear_twitch_rem > 0.0 else "normal"

        # --- Priority 1: SCRUFF_DANGLE (Mouse Grab) ---
        if is_grabbed:
            self._clear_route()
            self._was_grabbed = True
            self._was_airborne = True
            self.mood.composure = max(0.20, self.mood.composure - 0.40 * dt)
            self.mood.state = "SCRUFF_DANGLE"
            self.mood.expression = "surprised"
            self.mood.ear_mode = "airplane"
            return (
                ProceduralCommand(
                    posture="scruff",
                    view_yaw_target=0.0,
                    head_tilt=_clamp(-cvx * 0.05, -0.22, 0.22),
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        # Just landed after being grabbed/tossed -> natural SHAKE_OFF + dignity groom spike!
        if self._was_grabbed and grounded:
            self._was_grabbed = False
            self._was_airborne = False
            self.mood.groom_need = min(1.0, self.mood.groom_need + 0.42)
            self._enter_state("SHAKE_OFF", dwell=0.58)
            self._micro_elapsed = 0.0
            self._micro_dur = 0.56
        elif not grounded:
            self._was_airborne = True
        elif self._was_airborne and grounded:
            self._was_airborne = False
            # Landing from a jump slightly builds natural grooming urge (like a real cat!)
            self.mood.groom_need = min(1.0, self.mood.groom_need + 0.14)

        # --- Priority 2: WINDOW_SURF (Standing on dragged window!) ---
        if grounded and standing_ledge is not None and (abs(standing_ledge.vx) > 0.10 or abs(standing_ledge.vz) > 0.08):
            self._clear_route()
            self.mood.state = "WINDOW_SURF"
            self._dwell = 0.55
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            surf_dir = 1.0 if standing_ledge.vx >= 0 else -1.0
            return (
                ProceduralCommand(
                    posture="surf",
                    facing_hint=surf_dir,
                    view_yaw_target=surf_dir,
                    head_tilt=_clamp(-standing_ledge.vx * 0.14, -0.18, 0.18),
                    look_x=ax + surf_dir * 0.70,
                    look_z=az + 0.12,
                ),
                self.mood,
                poke_impulse,
            )

        # Track closed window directly beneath Ada
        if self._last_standing_ledge_id is not None and standing_ledge is None and not grounded and self._drop_timer <= 0.0:
            if not any(l.ledge_id == self._last_standing_ledge_id for l in ledges):
                self._clear_route()
                self.mood.composure = 0.35
                self.mood.groom_need = min(1.0, self.mood.groom_need + 0.30)
                self._enter_state("STARTLED_BOOP", dwell=0.85)
        self._last_standing_ledge_id = standing_ledge.ledge_id if standing_ledge is not None else None

        # --- Priority 3: STARTLED_BOOP (Fast swipe directly across Ada, with calm cooldown) ---
        if (
            grounded
            and self._startle_cooldown <= 0.0
            and dist_cursor < 0.19
            and cursor_speed > 2.4
            and self.mood.state not in ("STARTLED_BOOP", "PARKOUR_TRAVEL", "PLAY_POUNCE_SPOT")
        ):
            self._clear_route()
            self._startle_cooldown = 6.5
            self.mood.composure = 0.25
            self.mood.groom_need = min(1.0, self.mood.groom_need + 0.38)  # "pretend nothing happened" groom afterward!
            self._enter_state("STARTLED_BOOP", dwell=1.05)
            away = 1.0 if ax >= cx else -1.0
            poke_impulse = (away * 0.65, 1.85)
            self._final_x = _clamp(ax + away * 0.45, 0.28, self.screen_w - 0.28)
            self._final_z = az

        # --- Priority 4: PETTED_HAPPY (Gentle cursor strokes over head/ears!) ---
        elif grounded and dist_cursor < 0.18 and 0.03 < cursor_speed < 1.15 and self.mood.state != "PARKOUR_TRAVEL":
            self._pet_accum = min(1.6, self._pet_accum + dt)
            if self._pet_accum > 0.14:
                self._clear_route()
                self.mood.state = "PETTED_HAPPY"
                self._dwell = 1.35
                self._state_elapsed = 0.0
                self.mood.affection = min(1.0, self.mood.affection + 0.22 * dt)
                self.mood.sleepiness = min(1.0, self.mood.sleepiness + 0.03 * dt)  # petting makes her cozy!
                self.mood.composure = min(1.0, self.mood.composure + 0.30 * dt)
        else:
            self._pet_accum = max(0.0, self._pet_accum - 0.55 * dt)

        # --- Priority 5: Natural Playful Cursor Bat (only when awake & playful, never spammy!) ---
        if (
            grounded
            and self._bat_cooldown <= 0.0
            and self.mood.state in ("SIT_WATCH", "HEAD_TILT_WATCH", "STALK_CREEP")
            and self.mood.play_hunt > 0.35
            and 0.16 < dist_cursor < 0.34
            and 0.10 < cursor_speed < 1.5
            and (cz > az - 0.02)
            and self.rng.random() < (0.04 + 0.08 * self.mood.play_hunt)
        ):
            self._bat_cooldown = 8.0
            self._enter_state("BAT_CURSOR", dwell=0.82)
            self._micro_elapsed = 0.0
            self._micro_dur = 0.78

        # Gently wake from LOAF_NAP with a cute WAKE_STRETCH if user moves cursor right next to her
        if self.mood.state == "LOAF_NAP" and dist_cursor < 0.26 and cursor_speed > 0.28:
            self._enter_state("WAKE_STRETCH", dwell=1.55)
            self._stretch_elapsed = 0.0

        # --- Organic State Dwell & Drive-Driven Softmax Transitions ---
        if self.mood.state != "PARKOUR_TRAVEL":
            self._dwell -= dt
            if self._dwell <= 0.0:
                self._choose_organic_next_state(
                    ax, az, cx, cz, dist_cursor, cursor_speed, ledges, walls, standing_ledge
                )

        curious_tilt = _clamp((cx - ax) * 0.22, -0.22, 0.22) if dist_cursor < 2.2 else 0.0
        st = self.mood.state

        # ------------------------------------------------------------------
        # Expressive & Organic State Outputs
        # ------------------------------------------------------------------
        if st == "SHAKE_OFF":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "shake"
            self.mood.micro_phase = self._micro_elapsed / max(0.01, self._micro_dur)
            self.mood.expression = "happy"
            self.mood.ear_mode = "airplane"
            return ProceduralCommand(posture="stand", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

        if st == "GROOM_ROUTINE":
            self._groom_stage_t += dt
            if self._groom_stage_t >= self._groom_stage_dur:
                self._groom_stage += 1
                self._groom_stage_t = 0.0
                self._groom_stage_dur = self.rng.uniform(1.8, 2.8)
                if self._groom_stage > 2 or self.mood.groom_need < 0.08:
                    # Finished cleaning herself cleanly -> calm seated watch!
                    self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.5, 8.5))
                    return ProceduralCommand(posture="sit", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

            stage_map = (
                ("groom_paw", "groom", 0.14),
                ("groom_ear", "groom_ear", 0.20),
                ("groom_chest", "groom_chest", 0.06),
            )
            post_name, anim_name, tilt_val = stage_map[min(2, self._groom_stage)]
            self.mood.micro_anim = anim_name
            self.mood.micro_phase = (self._groom_stage_t * 1.25) % 1.0
            self.mood.expression = "happy"
            self.mood.ear_mode = "sleepy" if self._groom_stage == 1 else "normal"
            self.mood.blink = 0.78
            return (
                ProceduralCommand(
                    posture=post_name,
                    view_yaw_target=0.0 if self._groom_stage != 2 else self._facing_mem * 0.28,
                    head_tilt=tilt_val * self._facing_mem,
                    micro_anim=anim_name,
                    micro_phase=self.mood.micro_phase,
                    look_x=ax,
                    look_z=az + (0.04 if self._groom_stage == 2 else 0.12),
                ),
                self.mood,
                poke_impulse,
            )

        if st == "DROWSY":
            self.mood.expression = "sleepy"
            self.mood.ear_mode = "sleepy"
            # Heavy drooping half-closed eyelids before yawning!
            self.mood.blink = max(self.mood.blink, 0.52 + 0.15 * math.sin(self._state_elapsed * 1.4))
            return (
                ProceduralCommand(
                    posture="sit",
                    view_yaw_target=self._facing_mem * 0.35,
                    head_tilt=0.06 * self._facing_mem,
                    look_x=ax + self._facing_mem * 0.25,
                    look_z=az + 0.05,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "SLEEPY_YAWN":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "yawn"
            self.mood.micro_phase = self._micro_elapsed / max(0.01, self._micro_dur)
            self.mood.expression = "yawn"
            self.mood.ear_mode = "sleepy"
            self.mood.blink = 0.88 * math.sin(math.pi * self.mood.micro_phase)
            return (
                ProceduralCommand(
                    posture="sit",
                    view_yaw_target=0.0,
                    head_tilt=-0.10,
                    micro_anim="yawn",
                    micro_phase=self.mood.micro_phase,
                    look_x=ax,
                    look_z=az + 0.16,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "LOAF_NAP":
            self.mood.expression = "sleepy"
            self.mood.ear_mode = "sleepy"
            self.mood.blink = 0.96
            return (
                ProceduralCommand(
                    posture="loaf",
                    view_yaw_target=self._facing_mem * 0.80,
                    look_x=ax + self._facing_mem * 0.18,
                    look_z=az - 0.04,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "WAKE_STRETCH":
            self._stretch_elapsed = min(1.50, self._stretch_elapsed + dt)
            sp = self._stretch_elapsed / 1.50
            self.mood.expression = "happy" if sp < 0.72 else "normal"
            self.mood.ear_mode = "airplane" if sp < 0.58 else "perk"
            self.mood.blink = 0.72 if sp < 0.45 else 0.0
            return (
                ProceduralCommand(
                    posture="stretch",
                    stretch_phase=sp,
                    facing_hint=self._facing_mem,
                    view_yaw_target=self._facing_mem,
                    look_x=ax + self._facing_mem * 0.40,
                    look_z=az - 0.02,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "PETTED_HAPPY":
            self.mood.expression = "happy"
            self.mood.ear_mode = "sleepy"
            self.mood.micro_anim = "purr"
            self.mood.micro_phase = (self._state_elapsed * 2.2) % 1.0
            return (
                ProceduralCommand(
                    posture="sit",
                    view_yaw_target=0.0,
                    head_tilt=_clamp((cx - ax) * 0.55, -0.26, 0.26),
                    pet_happy=True,
                    micro_anim="purr",
                    micro_phase=self.mood.micro_phase,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "BAT_CURSOR":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "bat"
            self.mood.micro_phase = self._micro_elapsed / max(0.01, self._micro_dur)
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            b_dir = 0.42 if cx >= ax else -0.42
            return (
                ProceduralCommand(
                    posture="bat_cursor",
                    facing_hint=1.0 if cx >= ax else -1.0,
                    view_yaw_target=b_dir,
                    head_tilt=curious_tilt,
                    micro_anim="bat",
                    micro_phase=self.mood.micro_phase,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "STALK_CREEP":
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            safe_x = cx
            if standing_ledge is not None:
                safe_x = _clamp(cx, standing_ledge.x_min + 0.14, standing_ledge.x_max - 0.14)
            dx_c = safe_x - ax
            if abs(dx_c) > 0.24:
                tvx = _clamp(dx_c * 0.55, -0.26, 0.26)
                if abs(tvx) < 0.14:
                    tvx = math.copysign(0.16, dx_c)
                return (
                    ProceduralCommand(
                        posture="creep",
                        target_vx=tvx,
                        facing_hint=1.0 if tvx >= 0 else -1.0,
                        view_yaw_target=1.0 if tvx >= 0 else -1.0,
                        look_x=cx,
                        look_z=cz,
                    ),
                    self.mood,
                    poke_impulse,
                )
            # Reached close to cursor -> curious fox head-tilt!
            self._enter_state("HEAD_TILT_WATCH", dwell=self.rng.uniform(2.5, 4.2))
            return (
                ProceduralCommand(posture="sit", view_yaw_target=0.0, head_tilt=curious_tilt, look_x=cx, look_z=cz),
                self.mood,
                poke_impulse,
            )

        if st == "PLAY_POUNCE_SPOT":
            self.mood.expression = "happy"
            self.mood.ear_mode = "perk"
            if self._state_elapsed < 0.42:
                self.mood.micro_anim = "wiggle"
                self.mood.micro_phase = self._state_elapsed / 0.42
                return (
                    ProceduralCommand(
                        posture="stalk_wiggle",
                        facing_hint=self._facing_mem,
                        view_yaw_target=self._facing_mem,
                        micro_anim="wiggle",
                        micro_phase=self.mood.micro_phase,
                        look_x=ax + self._facing_mem * 0.26,
                        look_z=az - 0.04,
                    ),
                    self.mood,
                    poke_impulse,
                )
            if not self._play_hop_done and grounded:
                self._play_hop_done = True
                hop_x = ax + self._facing_mem * 0.22
                if standing_ledge is not None:
                    hop_x = _clamp(hop_x, standing_ledge.x_min + 0.14, standing_ledge.x_max - 0.14)
                return (
                    ProceduralCommand(
                        posture="play_hop",
                        launch_trigger=True,
                        launch_kind="play_hop",
                        launch_target_x=hop_x,
                        launch_target_z=az,
                        facing_hint=self._facing_mem,
                        view_yaw_target=self._facing_mem,
                        look_x=hop_x,
                        look_z=az,
                    ),
                    self.mood,
                    poke_impulse,
                )
            return (
                ProceduralCommand(
                    posture="stand",
                    facing_hint=self._facing_mem,
                    view_yaw_target=self._facing_mem * 0.75,
                    look_x=ax + self._facing_mem * 0.22,
                    look_z=az - 0.04,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "STALK_WIGGLE":
            self._micro_elapsed = min(self._micro_dur, self._micro_elapsed + dt)
            self.mood.micro_anim = "wiggle"
            self.mood.micro_phase = self._micro_elapsed / max(0.01, self._micro_dur)
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            step = self._pending_launch
            tx = step.wall_x if (step and step.mode == "wall_kick") else (step.land_x if step else self._final_x)
            tz = step.wall_z if (step and step.mode == "wall_kick") else (step.land_z if step else self._final_z)
            p_dir = 1.0 if tx >= ax else -1.0
            return (
                ProceduralCommand(
                    posture="stalk_wiggle",
                    facing_hint=p_dir,
                    view_yaw_target=p_dir,
                    micro_anim="wiggle",
                    micro_phase=self.mood.micro_phase,
                    look_x=tx,
                    look_z=tz + 0.06,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "STARTLED_BOOP":
            self.mood.expression = "surprised"
            self.mood.ear_mode = "airplane"
            return (
                ProceduralCommand(
                    posture="startled",
                    facing_hint=1.0 if cx >= ax else -1.0,
                    view_yaw_target=0.75 if cx >= ax else -0.75,
                    puffed_tail=True,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "EDGE_PEEK":
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            return (
                ProceduralCommand(
                    posture="edge_peek",
                    facing_hint=self._facing_mem,
                    view_yaw_target=self._facing_mem,
                    head_tilt=0.16 * self._facing_mem,
                    look_x=ax + self._facing_mem * 0.24,
                    look_z=max(0.0, az - 0.45),
                ),
                self.mood,
                poke_impulse,
            )

        if st == "HEAD_TILT_WATCH":
            self.mood.expression = "curious"
            self.mood.ear_mode = "perk"
            tilt = _clamp((cx - ax) * 0.30, -0.25, 0.25)
            if abs(tilt) < 0.10:
                tilt = 0.18 * (1.0 if math.sin(self._state_elapsed * 0.9) >= 0 else -1.0)
            return (
                ProceduralCommand(
                    posture="sit",
                    view_yaw_target=0.0,
                    head_tilt=tilt,
                    look_x=cx,
                    look_z=cz,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "IDLE_STAND":
            self.mood.expression = "normal"
            look_c = dist_cursor < 2.2 and self._cursor_idle_s < 8.0
            return (
                ProceduralCommand(
                    posture="stand",
                    facing_hint=self._facing_mem,
                    view_yaw_target=self._facing_mem * 0.85,
                    head_tilt=curious_tilt * 0.6,
                    look_x=cx if look_c else ax + self._facing_mem * 0.45,
                    look_z=cz if look_c else az + 0.12,
                ),
                self.mood,
                poke_impulse,
            )

        if st == "SIT_WATCH":
            self.mood.expression = "normal"
            look_c = dist_cursor < 2.8 and self._cursor_idle_s < 9.0
            return (
                ProceduralCommand(
                    posture="sit",
                    view_yaw_target=0.0,
                    head_tilt=curious_tilt if look_c else 0.0,
                    look_x=cx if look_c else ax + self._facing_mem * 0.25,
                    look_z=cz if look_c else az + 0.15,
                ),
                self.mood,
                poke_impulse,
            )

        # --- Committed Multi-Hop Parkour Travel (`PARKOUR_TRAVEL`) ---
        return self._execute_parkour_plan(
            dt, ax, az, grounded, cx, cz, ledges, walls, standing_ledge, poke_impulse
        )

    # ------------------------------------------------------------------
    # State Helper & Organic Softmax Utility Brain
    # ------------------------------------------------------------------
    def _enter_state(self, name: str, dwell: float) -> None:
        self.mood.state = name
        self._dwell = dwell
        self._state_elapsed = 0.0
        if name not in ("STALK_WIGGLE", "SHAKE_OFF", "DROWSY", "SLEEPY_YAWN"):
            self._last_major_action = name

    def _clear_route(self) -> None:
        self._plan = []
        self._pending_launch = None
        self._did_wiggle_this_step = False
        self._route_elapsed = 0.0
        self._step_elapsed = 0.0
        self._step_attempts = 0

    def _softmax_sample(self, scored: list[tuple[str, float]], temp: float = 0.22) -> str:
        max_u = max(u for _, u in scored)
        exps = [math.exp((u - max_u) / max(0.05, temp)) for _, u in scored]
        total = sum(exps)
        r = self.rng.random() * total
        acc = 0.0
        for (name, _), e in zip(scored, exps):
            acc += e
            if r <= acc:
                return name
        return scored[-1][0]

    def _choose_organic_next_state(
        self,
        ax: float,
        az: float,
        cx: float,
        cz: float,
        dist_cursor: float,
        cursor_speed: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
    ) -> None:
        st = self.mood.state

        # Natural biological chain continuations (smooth flow, zero abrupt jumps!)
        if st == "STALK_WIGGLE":
            self.mood.state = "PARKOUR_TRAVEL"
            return

        if st == "DROWSY":
            self._enter_state("SLEEPY_YAWN", dwell=1.20)
            self._micro_elapsed = 0.0
            self._micro_dur = 1.18
            return

        if st == "SLEEPY_YAWN":
            self._enter_state("LOAF_NAP", dwell=self.rng.uniform(12.0, 22.0))
            return

        if st == "LOAF_NAP":
            self._enter_state("WAKE_STRETCH", dwell=1.55)
            self._stretch_elapsed = 0.0
            return

        if st in ("SHAKE_OFF", "STARTLED_BOOP") and self.mood.groom_need > 0.32:
            # Classic cat reaction: compose herself with a calm paw/ear groom!
            self._start_groom_routine()
            return

        if st in ("WAKE_STRETCH", "BAT_CURSOR", "EDGE_PEEK", "PETTED_HAPPY", "PLAY_POUNCE_SPOT"):
            if st == "WAKE_STRETCH" and self.mood.groom_need > 0.42:
                self._start_groom_routine()
            else:
                self._enter_state("SIT_WATCH", dwell=self.rng.uniform(3.5, 7.0))
            return

        # --- Drive-Based Softmax Utility Selection (Organic Living Mind!) ---
        m = self.mood
        u_sit = 0.48 + 0.18 * (1.0 - m.play_hunt) - (0.28 if self._last_major_action == "SIT_WATCH" else 0.0)
        u_groom = -0.10 + 1.15 * m.groom_need + 0.25 * (1.0 - m.composure) - (0.50 if self._last_major_action == "GROOM_ROUTINE" else 0.0)
        u_sleep = -0.35 + 1.25 * m.sleepiness + (0.20 if self._cursor_idle_s > 8.0 else 0.0)
        u_parkour = 0.10 + 0.92 * m.play_hunt * (1.0 - 0.65 * m.sleepiness) - (0.18 if self._last_major_action == "PARKOUR_TRAVEL" else 0.0)
        u_head_tilt = 0.12 + (0.55 if (dist_cursor < 1.8 and cursor_speed > 0.06) else 0.0)
        u_stalk = -0.25 + (0.72 * m.play_hunt if (self._stalk_cooldown <= 0.0 and 0.40 < dist_cursor < 1.65 and cursor_speed > 0.08) else 0.0)
        u_play_hop = -0.15 + (0.65 * m.play_hunt * (1.0 - m.sleepiness) if (standing_ledge is None or (standing_ledge.x_max - standing_ledge.x_min) > 0.45) else -0.6)
        u_stand = 0.22 + 0.20 * m.play_hunt - (0.35 if self._last_major_action == "IDLE_STAND" else 0.0)

        choice = self._softmax_sample(
            [
                ("SIT_WATCH", u_sit),
                ("GROOM_ROUTINE", u_groom),
                ("DROWSY", u_sleep),
                ("PARKOUR_TRAVEL", u_parkour),
                ("HEAD_TILT_WATCH", u_head_tilt),
                ("STALK_CREEP", u_stalk),
                ("PLAY_POUNCE_SPOT", u_play_hop),
                ("IDLE_STAND", u_stand),
            ],
            temp=0.22,
        )

        if choice == "GROOM_ROUTINE":
            self._start_groom_routine()
        elif choice == "DROWSY":
            self._enter_state("DROWSY", dwell=self.rng.uniform(2.2, 3.6))
        elif choice == "HEAD_TILT_WATCH":
            self._enter_state("HEAD_TILT_WATCH", dwell=self.rng.uniform(2.8, 5.0))
        elif choice == "STALK_CREEP":
            self._stalk_cooldown = 12.0
            self._enter_state("STALK_CREEP", dwell=self.rng.uniform(3.2, 5.2))
        elif choice == "PLAY_POUNCE_SPOT":
            self._play_hop_done = False
            self._enter_state("PLAY_POUNCE_SPOT", dwell=1.45)
        elif choice == "IDLE_STAND":
            self._enter_state("IDLE_STAND", dwell=self.rng.uniform(2.4, 4.5))
        elif choice == "PARKOUR_TRAVEL":
            if not self._start_parkour_excursion(ax, az, ledges, walls, standing_ledge):
                self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.0, 7.5))
        else:
            self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.5, 9.0))

    def _start_groom_routine(self) -> None:
        self._groom_stage = 0
        self._groom_stage_t = 0.0
        self._groom_stage_dur = self.rng.uniform(2.0, 3.0)
        self._enter_state("GROOM_ROUTINE", dwell=9.5)

    # ------------------------------------------------------------------
    # Multi-Hop Parkour Execution & Dijkstra Graph Planner
    # ------------------------------------------------------------------
    def _start_parkour_excursion(
        self,
        ax: float,
        az: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
    ) -> bool:
        nodes = self._build_nav_nodes(ledges)
        cur_lid = standing_ledge.ledge_id if standing_ledge is not None else 0
        candidates: list[tuple[float, _NavNode, float, list[ParkourStep]]] = []

        for n in nodes:
            if n.ledge_id == cur_lid and n.width < 0.72:
                continue
            pad = min(0.15, 0.28 * n.width)
            if n.ledge_id == cur_lid:
                gx = (n.x_min + pad) if ax > n.cx else (n.x_max - pad)
                if abs(gx - ax) < 0.45:
                    continue
            else:
                if self.rng.random() < 0.65:
                    gx = (n.x_min + pad) if self.rng.random() < 0.5 else (n.x_max - pad)
                else:
                    gx = self.rng.uniform(n.x_min + pad, n.x_max - pad)

            plan = self._plan_parkour_route(ax, standing_ledge, n.ledge_id, gx, n.z, ledges, walls)
            if not plan:
                continue

            w_score = 1.0
            if n.kind in ("ax_input", "ui_card"):
                w_score = 2.8
            elif n.kind in ("dock", "win_top"):
                w_score = 2.0
            elif n.kind == "floor":
                w_score = 0.45
            if n.ledge_id in self._recent_ledge_ids[-2:]:
                w_score *= 0.35
            if any(s.mode == "wall_kick" for s in plan):
                w_score *= 1.85
            elif n.z > az + 0.15:
                w_score *= 1.40
            candidates.append((w_score, n, gx, plan))

        if not candidates:
            return False

        weights = [c[0] for c in candidates]
        _, chosen_node, gx, plan = self.rng.choices(candidates, weights=weights, k=1)[0]
        self._clear_route()
        self._plan = plan
        self._final_x = gx
        self._final_z = chosen_node.z
        self._final_ledge_id = chosen_node.ledge_id
        self._recent_ledge_ids.append(chosen_node.ledge_id)
        if len(self._recent_ledge_ids) > 5:
            self._recent_ledge_ids.pop(0)
        self._enter_state("PARKOUR_TRAVEL", dwell=12.0)
        return True

    def _execute_parkour_plan(
        self,
        dt: float,
        ax: float,
        az: float,
        grounded: bool,
        cx: float,
        cz: float,
        ledges: list[LedgeSurface],
        walls: list[WallSurface],
        standing_ledge: LedgeSurface | None,
        poke_impulse: tuple[float, float],
    ) -> tuple[ProceduralCommand, FoxMood, tuple[float, float]]:
        self._route_elapsed += dt
        self._step_elapsed += dt
        cur_surf_z = standing_ledge.z_top if standing_ledge is not None else 0.0
        cur_lid = standing_ledge.ledge_id if standing_ledge is not None else 0

        self._sync_plan_to_live_ledges(ledges)

        if not self._plan or self._route_elapsed > 11.5:
            self._clear_route()
            self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.5, 8.5))
            return ProceduralCommand(posture="sit", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

        step = self._plan[0]

        reached_step = False
        if step.mode == "walk":
            if grounded and abs(ax - step.land_x) <= 0.11 and abs(cur_surf_z - step.land_z) <= 0.12:
                reached_step = True
        else:
            on_target = (step.target_ledge_id == 0 and cur_lid == 0) or (
                step.target_ledge_id != 0 and cur_lid == step.target_ledge_id
            )
            near_target_z = abs(cur_surf_z - step.land_z) <= 0.09 and abs(ax - step.land_x) <= 0.55
            if grounded and (on_target or near_target_z):
                reached_step = True

        if reached_step:
            self._plan.pop(0)
            self._step_elapsed = 0.0
            self._step_attempts = 0
            self._did_wiggle_this_step = False
            self._pending_launch = None
            if not self._plan:
                # Arrived! Proudly peek over edge if high up, otherwise settle naturally!
                self._final_x = ax
                self._final_z = cur_surf_z
                if standing_ledge is not None and standing_ledge.z_top > 0.35 and self.rng.random() < 0.50:
                    self._enter_state("EDGE_PEEK", dwell=self.rng.uniform(1.3, 2.2))
                else:
                    self._enter_state("SIT_WATCH", dwell=self.rng.uniform(5.0, 9.5))
                return ProceduralCommand(posture="sit", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse
            step = self._plan[0]

        if self._step_elapsed > 3.5 and grounded:
            self._step_attempts += 1
            if self._step_attempts >= 2:
                self._clear_route()
                self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.5, 8.0))
                return ProceduralCommand(posture="sit", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse
            new_plan = self._plan_parkour_route(ax, standing_ledge, self._final_ledge_id, self._final_x, self._final_z, ledges, walls)
            if new_plan:
                self._plan = new_plan
                self._step_elapsed = 0.0
                self._did_wiggle_this_step = False
                step = self._plan[0]
            else:
                self._clear_route()
                self._enter_state("SIT_WATCH", dwell=self.rng.uniform(4.5, 8.0))
                return ProceduralCommand(posture="sit", view_yaw_target=0.0, look_x=cx, look_z=cz), self.mood, poke_impulse

        # 1. Just finished cute STALK_WIGGLE -> launch crisply!
        if self._pending_launch is not None and grounded and self._launch_cooldown <= 0.0:
            ls = self._pending_launch
            self._pending_launch = None
            self._launch_cooldown = 0.45
            return self._build_launch_cmd(ax, ls, poke_impulse)

        # 2. Trot or playfully bound to takeoff point
        dx_takeoff = step.takeoff_x - ax
        takeoff_tol = 0.12 if step.mode != "walk" else 0.10
        if step.mode == "walk" or abs(dx_takeoff) > takeoff_tol:
            is_bound = (abs(dx_takeoff) > 0.95 and self.mood.sleepiness < 0.50) or (len(self._plan) > 1 and abs(dx_takeoff) > 0.60)
            cap = 1.08 if is_bound else 0.64
            tvx = _clamp(dx_takeoff * 1.45, -cap, cap)
            if abs(tvx) < 0.28:
                tvx = math.copysign(0.30, dx_takeoff)
            self.mood.expression = "curious" if len(self._plan) > 1 else "normal"
            if is_bound:
                self.mood.ear_mode = "airplane"
            return (
                ProceduralCommand(
                    posture="bound" if is_bound else "trot",
                    target_vx=tvx,
                    facing_hint=1.0 if tvx >= 0 else -1.0,
                    view_yaw_target=1.0 if tvx >= 0 else -1.0,
                    goal_x=step.takeoff_x,
                    goal_z=cur_surf_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.14,
                ),
                self.mood,
                poke_impulse,
            )

        # 3. At takeoff point! Drop / Gap-Hop / Pounce / Wall-Kick!
        if step.mode == "drop":
            if self._drop_timer <= 0.0:
                self._drop_timer = 0.30
            dx_land = step.land_x - ax
            tvx = _clamp(dx_land * 1.1, -0.50, 0.50)
            self.mood.expression = "curious"
            return (
                ProceduralCommand(
                    posture="trot",
                    target_vx=tvx,
                    drop_through=True,
                    facing_hint=1.0 if dx_land >= 0 else -1.0,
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
            if not grounded:
                tx, tz = step.land_x, step.land_z
                return (
                    ProceduralCommand(
                        posture="bound",
                        target_vx=_clamp((tx - ax) * 1.1, -0.85, 0.85),
                        wall_kick_armed=(step.mode == "wall_kick"),
                        wall_kick_wall_x=step.wall_x,
                        wall_kick_dest_x=step.land_x,
                        wall_kick_dest_z=step.land_z,
                        facing_hint=1.0 if tx >= ax else -1.0,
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
                    ProceduralCommand(
                        posture="stalk_wiggle" if step.mode in ("pounce", "wall_kick") else "stand",
                        wall_kick_armed=(step.mode == "wall_kick"),
                        wall_kick_wall_x=step.wall_x,
                        wall_kick_dest_x=step.land_x,
                        wall_kick_dest_z=step.land_z,
                        facing_hint=1.0 if step.land_x >= ax else -1.0,
                        view_yaw_target=1.0 if step.land_x >= ax else -1.0,
                        look_x=step.land_x,
                        look_z=step.land_z + 0.10,
                    ),
                    self.mood,
                    poke_impulse,
                )

            if step.mode in ("pounce", "wall_kick") and not self._did_wiggle_this_step and len(self._plan) <= 2:
                self._did_wiggle_this_step = True
                self._pending_launch = step
                self._enter_state("STALK_WIGGLE", dwell=0.34)
                self._micro_elapsed = 0.0
                self._micro_dur = 0.34
                aim_x = step.wall_x if step.mode == "wall_kick" else step.land_x
                aim_z = step.wall_z if step.mode == "wall_kick" else step.land_z
                return (
                    ProceduralCommand(
                        posture="stalk_wiggle",
                        facing_hint=1.0 if aim_x >= ax else -1.0,
                        view_yaw_target=1.0 if aim_x >= ax else -1.0,
                        micro_anim="wiggle",
                        micro_phase=0.0,
                        look_x=aim_x,
                        look_z=aim_z + 0.06,
                    ),
                    self.mood,
                    poke_impulse,
                )

            self._launch_cooldown = 0.45
            return self._build_launch_cmd(ax, step, poke_impulse)

        return ProceduralCommand(posture="stand", look_x=cx, look_z=cz), self.mood, poke_impulse

    def _build_launch_cmd(
        self, ax: float, step: ParkourStep, poke_impulse: tuple[float, float]
    ) -> tuple[ProceduralCommand, FoxMood, tuple[float, float]]:
        self.mood.expression = "curious"
        self.mood.ear_mode = "perk"
        if step.mode == "wall_kick":
            return (
                ProceduralCommand(
                    posture="bound",
                    target_vx=_clamp((step.wall_x - ax) * 1.4, -0.85, 0.85),
                    launch_trigger=True,
                    launch_kind="wall_kick",
                    launch_target_x=step.wall_x,
                    launch_target_z=step.wall_z,
                    wall_kick_armed=True,
                    wall_kick_wall_x=step.wall_x,
                    wall_kick_dest_x=step.land_x,
                    wall_kick_dest_z=step.land_z,
                    facing_hint=1.0 if step.wall_x >= ax else -1.0,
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
            ProceduralCommand(
                posture="bound",
                target_vx=_clamp((step.land_x - ax) * 1.2, -0.80, 0.80),
                launch_trigger=True,
                launch_kind=step.mode,
                launch_target_x=step.land_x,
                launch_target_z=step.land_z,
                facing_hint=1.0 if step.land_x >= ax else -1.0,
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
                for l in ledges:
                    if l.active and abs(l.z_top - step.land_z) < 0.08 and (l.x_min - 0.10) <= step.land_x <= (l.x_max + 0.10):
                        live = l
                        step.target_ledge_id = l.ledge_id
                        break
            if live is not None:
                pad = min(0.12, 0.30 * (live.x_max - live.x_min))
                step.land_x = _clamp(step.land_x, live.x_min + pad, live.x_max - pad)
                step.land_z = live.z_top

    def _build_nav_nodes(self, ledges: list[LedgeSurface]) -> list[_NavNode]:
        nodes: list[_NavNode] = [
            _NavNode(ledge_id=0, x_min=0.22, x_max=max(0.80, self.screen_w - 0.22), z=0.0, kind="floor")
        ]
        for l in ledges:
            if l.active and 0.06 <= l.z_top <= (self.screen_h - 0.28) and (l.x_max - l.x_min) >= 0.22:
                nodes.append(_NavNode(ledge_id=l.ledge_id, x_min=l.x_min, x_max=l.x_max, z=l.z_top, kind=l.kind))
        return nodes

    def _compute_edge(self, u: _NavNode, v: _NavNode, walls: list[WallSurface]) -> tuple[float, ParkourStep] | None:
        dz = v.z - u.z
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

        if 0.05 < dz <= MAX_LEAP_DZ - 0.02 and h_gap <= MAX_LEAP_DX - 0.05:
            if h_gap < 0.08:
                best_ux = u.clamp_x(best_vx - 0.12 if best_vx > u.cx else best_vx + 0.12, pad=0.08)
            cost = 1.0 + 1.25 * dz + 0.55 * h_gap
            return cost, ParkourStep(mode="pounce", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id)

        if abs(dz) <= 0.12 and 0.08 <= h_gap <= 0.80:
            cost = 0.85 + 0.85 * h_gap
            return cost, ParkourStep(mode="gap_hop", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id)

        if 0.14 < dz <= 0.86 and walls:
            best_wk: tuple[float, ParkourStep] | None = None
            for w in walls:
                if not w.active:
                    continue
                contact_z = min(w.z_max - 0.08, max(w.z_min + 0.10, u.z + min(0.44, 0.55 * dz)))
                if contact_z < u.z + 0.12 or (v.z - contact_z) > 0.58 or contact_z > w.z_max or contact_z < w.z_min:
                    continue
                u_near = u.clamp_x(w.x, pad=0.08)
                du_wall = abs(u_near - w.x)
                if du_wall > 0.68:
                    continue
                if du_wall < 0.16:
                    pref_side = -1.0 if v.cx <= w.x else 1.0
                    cand_pref = u.clamp_x(w.x + pref_side * 0.28, pad=0.08)
                    cand_alt = u.clamp_x(w.x - pref_side * 0.28, pad=0.08)
                    u_near = cand_pref if abs(cand_pref - w.x) >= 0.14 else cand_alt
                kick_dir = -1.0 if w.x >= u_near else 1.0
                v_land = v.clamp_x(w.x + kick_dir * 0.34, pad=0.10)
                if (v_land - w.x) * kick_dir >= 0.06 and abs(v_land - w.x) <= 0.84:
                    cost = 1.40 + 1.05 * dz + 0.45 * abs(u_near - w.x)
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

        if dz < -0.10 and h_gap <= 0.58:
            cost = 0.8 + 0.5 * abs(dz) + 0.55 * h_gap
            return cost, ParkourStep(mode="drop", takeoff_x=best_ux, land_x=best_vx, land_z=v.z, target_ledge_id=v.ledge_id)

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
