"""Ada v0.6.0 FoxCatDirector: Full-Catalog (D01–F17) Organic Fox-Kitten Behavior Mind.

Blends authentic Fox athleticism & curiosity (fox trot Y03, snow-pounce S11, head-tilt M07,
big swiveling ears M16, lush tail counterbalance F01) with beloved Cat behaviors (loaf D12,
simit donut D20, sploot D22, belly-up D18, edge-dangle D26, kneading G10, circling G09,
play-bow + arch stretch G12/G13, crab-hop H10, zoomies H11, 3-stage grooming, dignity-groom S23)
driven purely by continuous homeostatic `BodyParams` and softmax utility (zero robotic timers!).
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
import random

from ada.catalog.definitions import BodyParams
from ada.catalog.skeleton_3d import CatalogCommand, FoxKittenSkeleton3D, MAX_LEAP_DX, MAX_LEAP_DZ
from ada.sim.world import LedgeSurface, WallSurface


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


@dataclass
class ParkourStep:
    mode: str                 # walk | pounce | gap_hop | wall_kick | wall_run | drop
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


class FoxCatDirector:
    def __init__(self, screen_w: float = 5.3, screen_h: float = 3.4) -> None:
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.params = BodyParams()
        self.rng = random.Random(77)

        self.state = "SIT_WATCH"
        self.rest_posture_id = "D07"   # rotates organically among D06..D28!
        self._dwell = 4.2
        self._state_t = 0.0
        self._last_major = "SIT_WATCH"

        # Multi-stage routine trackers
        self._groom_stage = 0          # 0=paw, 1=ear, 2=chest
        self._groom_t = 0.0
        self._groom_dur = 2.2
        self._sleep_posture = "D20"    # D12 loaf | D13 half-loaf | D16 side | D18 supine | D20 donut | D21 shrimp | D22 sploot | D25 face-cover | D26 edge-dangle
        self._sleep_prep_stage = 0     # 0=DROWSY, 1=SLEEPY_YAWN, 2=G09 circle, 3=G10 knead, 4=SLEEP
        self._stretch_stage = 0        # 0=G12 play-bow, 1=G13 arch-back
        self._stretch_t = 0.0
        self._micro_t = 0.0
        self._micro_dur = 1.0
        self._drop_timer = 0.0

        # Committed multi-hop parkour plan
        self._plan: list[ParkourStep] = []
        self._final_x = 0.5 * screen_w
        self._final_z = 0.25
        self._final_ledge_id = 0
        self._route_t = 0.0
        self._step_t = 0.0
        self._step_attempts = 0
        self._did_aim_this_step = False
        self._pending_launch: ParkourStep | None = None
        self._launch_cd = 0.0
        self._play_hop_done = False

        # Cooldowns & interaction memory
        self._bat_cd = 0.0
        self._startle_cd = 0.0
        self._stalk_cd = 0.0
        self._zoomies_cd = 15.0
        self._freeze_cd = 0.0
        self._pet_accum = 0.0
        self._last_cursor = (0.5 * screen_w, 0.5 * screen_h)
        self._cursor_idle_s = 0.0
        self._was_grabbed = False
        self._was_airborne = False
        self._last_standing_id: int | None = None
        self._facing_mem = 1.0
        self._recent_ledge_ids: list[int] = []

    def get_debug_plan_points(self) -> list[list[float]]:
        pts: list[list[float]] = []
        for s in self._plan:
            if s.mode in ("wall_kick", "wall_run"):
                pts.append([round(s.wall_x, 3), round(s.wall_z, 3)])
            pts.append([round(s.land_x, 3), round(s.land_z, 3)])
        return pts

    def update(
        self,
        dt: float,
        fox: FoxKittenSkeleton3D,
        cursor_pos: tuple[float, float],
        is_grabbed: bool,
        screen_w: float,
        screen_h: float,
    ) -> tuple[CatalogCommand, tuple[float, float, bool]]:
        self.screen_w = max(2.0, screen_w)
        self.screen_h = max(1.5, screen_h)
        ax, az = fox.px, fox.pz
        vx, vz = fox.vx, fox.vz
        cx, cz = cursor_pos
        ledges = fox.ledges
        walls = fox.walls
        standing = fox.standing_ledge
        grounded = fox.grounded
        poke = (0.0, 0.0, False)

        if abs(vx) > 0.12:
            self._facing_mem = 1.0 if vx > 0 else -1.0

        cvx = (cx - self._last_cursor[0]) / max(dt, 1e-4)
        cvz = (cz - self._last_cursor[1]) / max(dt, 1e-4)
        c_spd = math.hypot(cvx, cvz)
        self._last_cursor = (cx, cz)
        self._cursor_idle_s = (self._cursor_idle_s + dt) if c_spd < 0.08 else 0.0
        dist_c = math.hypot(cx - ax, cz - (az + 0.08))

        # Tick clocks
        self._state_t += dt
        self._bat_cd = max(0.0, self._bat_cd - dt)
        self._startle_cd = max(0.0, self._startle_cd - dt)
        self._stalk_cd = max(0.0, self._stalk_cd - dt)
        self._zoomies_cd = max(0.0, self._zoomies_cd - dt)
        self._freeze_cd = max(0.0, self._freeze_cd - dt)
        self._launch_cd = max(0.0, self._launch_cd - dt)
        self._drop_timer = max(0.0, self._drop_timer - dt)

        # --- Continuous Homeostatic Biological Drives (BodyParams) ---
        p = self.params
        moving = math.hypot(vx, vz) > 0.22
        p.fear = max(0.0, p.fear - 0.22 * dt)
        p.arousal = _clamp(p.arousal - 0.06 * dt + (0.14 * dt if c_spd > 0.9 and dist_c < 1.8 else 0.0), 0.08, 1.0)
        if self.state == "SLEEP_REST":
            p.fatigue = _clamp(p.fatigue - 0.048 * dt, 0.02, 1.0)
            p.play_hunt = _clamp(p.play_hunt + 0.015 * dt, 0.0, 1.0)
            p.groom_need = _clamp(p.groom_need + 0.014 * dt, 0.0, 1.0)
            p.pleasure = _clamp(p.pleasure + 0.02 * dt, -1.0, 1.0)
        elif self.state == "GROOM_ROUTINE":
            p.groom_need = _clamp(p.groom_need - 0.13 * dt, 0.0, 1.0)
            p.composure = _clamp(p.composure + 0.18 * dt, 0.0, 1.0)
            p.pleasure = _clamp(p.pleasure + 0.04 * dt, -1.0, 1.0)
        elif moving:
            p.fatigue = _clamp(p.fatigue + 0.020 * dt, 0.0, 1.0)
            p.play_hunt = _clamp(p.play_hunt - 0.022 * dt, 0.05, 1.0)
            p.groom_need = _clamp(p.groom_need + 0.014 * dt, 0.0, 1.0)
        else:
            qmul = 1.65 if self._cursor_idle_s > 6.0 else 0.75
            p.fatigue = _clamp(p.fatigue + 0.011 * qmul * dt, 0.0, 1.0)
            stim = 0.028 if (0.12 < c_spd < 2.2 and dist_c < 2.0) else 0.011
            if p.fatigue < 0.55:
                p.play_hunt = _clamp(p.play_hunt + stim * dt, 0.0, 1.0)
            p.groom_need = _clamp(p.groom_need + 0.009 * dt, 0.0, 1.0)
            p.composure = _clamp(p.composure + 0.08 * dt, 0.0, 1.0)

        # --- Priority 1: SCRUFF_DANGLE ---
        if is_grabbed:
            self._clear_route()
            self._was_grabbed = True
            self._was_airborne = True
            p.composure = max(0.20, p.composure - 0.40 * dt)
            self.state = "SCRUFF_DANGLE"
            return (
                CatalogCommand(
                    posture_id="D01",
                    view_yaw_target=0.0,
                    head_tilt_bias=_clamp(-cvx * 0.05, -0.22, 0.22),
                    look_x=cx,
                    look_z=cz,
                    expression="surprised",
                    ear_mode="airplane",
                ),
                poke,
            )

        # Post-grab / post-drop shake-off + S23 dignity groom!
        if self._was_grabbed and grounded:
            self._was_grabbed = False
            self._was_airborne = False
            p.groom_need = min(1.0, p.groom_need + 0.44)
            self._enter("SHAKE_OFF", 0.58)
            self._micro_t = 0.0
            self._micro_dur = 0.56
        elif not grounded:
            self._was_airborne = True
        elif self._was_airborne and grounded:
            self._was_airborne = False
            p.groom_need = min(1.0, p.groom_need + 0.14)

        # --- Priority 2: H21 WINDOW_SURF (moving macOS window!) ---
        if grounded and standing is not None and (abs(standing.vx) > 0.10 or abs(standing.vz) > 0.08):
            self._clear_route()
            self.state = "WINDOW_SURF"
            self._dwell = 0.55
            sdir = 1.0 if standing.vx >= 0 else -1.0
            return (
                CatalogCommand(
                    posture_id="D11",
                    loco_mod_id="H21",
                    facing_hint=sdir,
                    view_yaw_target=sdir,
                    head_tilt_bias=_clamp(-standing.vx * 0.14, -0.18, 0.18),
                    look_x=ax + sdir * 0.70,
                    look_z=az + 0.14,
                    expression="curious",
                    ear_mode="perk",
                ),
                poke,
            )

        # Closed window beneath Ada -> startled!
        if self._last_standing_id is not None and standing is None and not grounded and self._drop_timer <= 0.0:
            if not any(l.ledge_id == self._last_standing_id for l in ledges):
                self._clear_route()
                p.fear = 0.75
                p.groom_need = min(1.0, p.groom_need + 0.35)
                self._enter("STARTLED_POP", 0.95)
        self._last_standing_id = standing.ledge_id if standing is not None else None

        # --- Priority 3: S10 / H10 STARTLED POP or PLAYFUL CRAB-HOP! ---
        if (
            grounded
            and self._startle_cd <= 0.0
            and dist_c < 0.19
            and c_spd > 2.4
            and self.state not in ("STARTLED_POP", "CRAB_HOP", "PARKOUR_TRAVEL")
        ):
            self._clear_route()
            self._startle_cd = 6.5
            p.arousal = 1.0
            p.composure = 0.25
            p.groom_need = min(1.0, p.groom_need + 0.40)  # S23 dignity groom afterward!
            away = 1.0 if ax >= cx else -1.0
            if p.play_hunt > 0.55 and self.rng.random() < 0.45:
                # H10 Hilarious arched sideways crab-hop!
                self._enter("CRAB_HOP", 1.15)
                poke = (away * 0.55, 1.35, True)
            else:
                # S10 Vertical startle pop!
                self._enter("STARTLED_POP", 1.00)
                poke = (away * 0.50, 2.05, True)

        # --- Priority 4: PETTED_HAPPY (gentle cursor stroke -> purr + slow trust blink M11!) ---
        elif grounded and dist_c < 0.18 and 0.03 < c_spd < 1.15 and self.state != "PARKOUR_TRAVEL":
            self._pet_accum = min(1.6, self._pet_accum + dt)
            if self._pet_accum > 0.14:
                self._clear_route()
                if self.state != "PETTED_HAPPY":
                    fox.trigger_slow_blink()  # M11!
                self.state = "PETTED_HAPPY"
                self._dwell = 1.40
                self._state_t = 0.0
                p.affection = min(1.0, p.affection + 0.22 * dt)
                p.pleasure = min(1.0, p.pleasure + 0.25 * dt)
                p.fatigue = min(1.0, p.fatigue + 0.03 * dt)
        else:
            self._pet_accum = max(0.0, self._pet_accum - 0.55 * dt)

        # --- Priority 5: D03 Single-Paw Freeze on sudden nearby cursor zip! ---
        if (
            grounded
            and self._freeze_cd <= 0.0
            and self.state == "PARKOUR_TRAVEL"
            and 0.25 < dist_c < 0.65
            and c_spd > 2.2
            and self.rng.random() < 0.18
        ):
            self._freeze_cd = 10.0
            self._clear_route()
            self._enter("PAW_FREEZE", self.rng.uniform(1.0, 1.8))

        # --- Priority 6: BAT_CURSOR when cursor hovers curiously by nose ---
        if (
            grounded
            and self._bat_cd <= 0.0
            and self.state in ("SIT_WATCH", "HEAD_TILT_WATCH", "STALK_CREEP")
            and p.play_hunt > 0.35
            and 0.16 < dist_c < 0.34
            and 0.10 < c_spd < 1.5
            and (cz > az - 0.02)
            and self.rng.random() < (0.04 + 0.08 * p.play_hunt)
        ):
            self._bat_cd = 8.0
            self._enter("BAT_CURSOR", 0.85)
            self._micro_t = 0.0
            self._micro_dur = 0.80

        # Wake gently from sleep if cursor brushes near
        if self.state == "SLEEP_REST" and dist_c < 0.26 and c_spd > 0.28:
            self._start_wake_stretch()

        # --- Organic Dwell & Drive-Driven Softmax Decision ---
        if self.state != "PARKOUR_TRAVEL":
            self._dwell -= dt
            if self._dwell <= 0.0:
                self._choose_organic_next(fox, cx, cz, dist_c, c_spd)

        curious_tilt = _clamp((cx - ax) * 0.22, -0.22, 0.22) if dist_c < 2.2 else 0.0
        st = self.state

        # ==================================================================
        # State Command Builders (Covering D01–D28, G01–G16, H01–H29, S01–S23!)
        # ==================================================================
        if st == "SHAKE_OFF":
            self._micro_t = min(self._micro_dur, self._micro_t + dt)
            return (
                CatalogCommand(
                    posture_id="D01",
                    view_yaw_target=0.0,
                    look_x=cx,
                    look_z=cz,
                    expression="happy",
                    ear_mode="airplane",
                    micro_anim="shake",
                    micro_phase=self._micro_t / max(0.01, self._micro_dur),
                ),
                poke,
            )

        if st == "GROOM_ROUTINE":
            self._groom_t += dt
            if self._groom_t >= self._groom_dur:
                self._groom_stage += 1
                self._groom_t = 0.0
                self._groom_dur = self.rng.uniform(1.9, 2.9)
                if self._groom_stage > 2 or p.groom_need < 0.08:
                    fox.trigger_lip_lick()  # M20 finish!
                    if self.rng.random() < 0.35:
                        fox.trigger_blep(3.2)  # M21 cute blep!
                    self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.5))
                    return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            stages = (
                ("GROOM_PAW", "groom", 0.14),
                ("GROOM_EAR", "groom_ear", 0.22),
                ("GROOM_CHEST", "groom_chest", 0.06),
            )
            act_id, m_anim, tilt_v = stages[min(2, self._groom_stage)]
            mp = (self._groom_t * 1.25) % 1.0
            return (
                CatalogCommand(
                    posture_id="D06",
                    action_id=act_id,
                    view_yaw_target=0.0 if self._groom_stage != 2 else self._facing_mem * 0.25,
                    head_tilt_bias=tilt_v * self._facing_mem,
                    look_x=ax,
                    look_z=az + (0.04 if self._groom_stage == 2 else 0.12),
                    expression="happy",
                    ear_mode="sleepy" if self._groom_stage == 1 else "normal",
                    micro_anim=m_anim,
                    micro_phase=mp,
                ),
                poke,
            )

        if st == "SLEEP_PREP":
            # Organic sleep sequence: DROWSY -> SLEEPY_YAWN -> G09 circle -> G10 knead -> SLEEP_REST!
            if self._sleep_prep_stage == 0:
                if self._state_t > 2.4:
                    self._sleep_prep_stage = 1
                    self._state_t = 0.0
                return CatalogCommand(posture_id="D10", view_yaw_target=self._facing_mem * 0.3, look_x=ax + self._facing_mem * 0.2, look_z=az + 0.04, expression="sleepy", ear_mode="sleepy"), poke
            if self._sleep_prep_stage == 1:
                dur = 1.25
                if self._state_t >= dur:
                    self._sleep_prep_stage = 2 if self.rng.random() < 0.65 else 4
                    self._state_t = 0.0
                    if self._sleep_prep_stage == 4:
                        self._enter_sleep_rest(ax, standing)
                return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=-0.10, expression="yawn", ear_mode="sleepy", micro_anim="yawn", micro_phase=min(1.0, self._state_t / dur), look_x=ax, look_z=az + 0.16), poke
            if self._sleep_prep_stage == 2:
                # G09 Pre-sleep circling 1.5 turns!
                dur = 1.85
                if self._state_t >= dur:
                    self._sleep_prep_stage = 3 if self.rng.random() < 0.65 else 4
                    self._state_t = 0.0
                    if self._sleep_prep_stage == 4:
                        self._enter_sleep_rest(ax, standing)
                return CatalogCommand(posture_id="D01", transition_id="G09", transition_phase=min(1.0, self._state_t / dur), expression="sleepy", ear_mode="sleepy", look_x=ax, look_z=az), poke
            # Stage 3: G10 Kneading / Making Biscuits!
            dur = 2.4
            if self._state_t >= dur:
                self._enter_sleep_rest(ax, standing)
            return CatalogCommand(posture_id="D11", transition_id="G10", transition_phase=min(1.0, self._state_t / dur), view_yaw_target=self._facing_mem * 0.65, expression="happy", ear_mode="sleepy", micro_anim="knead", micro_phase=(self._state_t * 1.4) % 1.0, look_x=ax + self._facing_mem * 0.18, look_z=az - 0.04), poke

        if st == "SLEEP_REST":
            return (
                CatalogCommand(
                    posture_id=self._sleep_posture,
                    view_yaw_target=self._facing_mem * 0.72,
                    look_x=ax + self._facing_mem * 0.16,
                    look_z=az - 0.04,
                    expression="sleepy",
                    ear_mode="sleepy",
                ),
                poke,
            )

        if st == "WAKE_STRETCH":
            # 2-phase stretch: G12 Play-Bow -> G13 Arch-Back!
            self._stretch_t += dt
            if self._stretch_stage == 0:
                dur = 1.05
                if self._stretch_t >= dur:
                    self._stretch_stage = 1
                    self._stretch_t = 0.0
                return CatalogCommand(posture_id="D01", transition_id="G12", transition_phase=min(1.0, self._stretch_t / dur), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, expression="happy", ear_mode="airplane", look_x=ax + self._facing_mem * 0.4, look_z=az - 0.02), poke
            dur = 0.90
            return CatalogCommand(posture_id="D01", transition_id="G13", transition_phase=min(1.0, self._stretch_t / dur), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, expression="normal", ear_mode="perk", look_x=ax + self._facing_mem * 0.35, look_z=az + 0.05), poke

        if st == "PLAY_ROLL":
            # G07 Playful belly-up roll-over!
            return CatalogCommand(posture_id="D18", transition_id="G07", transition_phase=min(1.0, self._state_t / max(0.2, self._dwell)), view_yaw_target=self._facing_mem * 0.4, expression="happy", ear_mode="sleepy", look_x=cx, look_z=cz), poke

        if st == "PETTED_HAPPY":
            return (
                CatalogCommand(
                    posture_id="D07",
                    view_yaw_target=0.0,
                    head_tilt_bias=_clamp((cx - ax) * 0.55, -0.26, 0.26),
                    look_x=cx,
                    look_z=cz,
                    expression="happy",
                    ear_mode="sleepy",
                    micro_anim="purr",
                    micro_phase=(self._state_t * 2.2) % 1.0,
                ),
                poke,
            )

        if st == "BAT_CURSOR":
            self._micro_t = min(self._micro_dur, self._micro_t + dt)
            bdir = 0.42 if cx >= ax else -0.42
            return CatalogCommand(posture_id="D06", action_id="BAT_CURSOR", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=bdir, head_tilt_bias=curious_tilt, look_x=cx, look_z=cz, expression="curious", ear_mode="perk", micro_anim="bat", micro_phase=self._micro_t / max(0.01, self._micro_dur)), poke

        if st == "PAW_FREEZE":
            # D03: Frozen mid-step with one front paw raised!
            return CatalogCommand(posture_id="D03", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=0.85 if cx >= ax else -0.85, look_x=cx, look_z=cz, expression="wide", ear_mode="perk"), poke

        if st == "MEERKAT_LOOK":
            # D04 Meerkat upright stand (or D05 lean on nearby vertical wall!)
            near_w = next((w for w in walls if abs(w.x - ax) < 0.22 and w.z_min <= az <= w.z_max), None)
            pid = "D05" if near_w is not None else "D04"
            fdir = (1.0 if near_w.x >= ax else -1.0) if near_w is not None else (1.0 if cx >= ax else -1.0)
            return CatalogCommand(posture_id=pid, facing_hint=fdir, view_yaw_target=0.18 if pid == "D04" else fdir * 0.85, head_tilt_bias=curious_tilt * 0.7, look_x=cx, look_z=max(cz, az + 0.35), expression="curious", ear_mode="perk"), poke

        if st == "SURFACE_TAP":
            # H26: Suspiciously taps the UI card edge with one front paw!
            return CatalogCommand(posture_id="D01", loco_mod_id="H26", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.85, look_x=ax + self._facing_mem * 0.20, look_z=az - 0.10, expression="curious", ear_mode="perk"), poke

        if st == "STALK_CREEP":
            # Y02 Sneak-stalk toward cursor along current ledge!
            safe_x = _clamp(cx, standing.x_min + 0.14, standing.x_max - 0.14) if standing is not None else cx
            dx_c = safe_x - ax
            if abs(dx_c) > 0.24:
                tvx = _clamp(dx_c * 0.55, -0.24, 0.24)
                if abs(tvx) < 0.13:
                    tvx = math.copysign(0.15, dx_c)
                return CatalogCommand(posture_id="D11", gait_id="Y02", target_vx=tvx, facing_hint=1.0 if tvx >= 0 else -1.0, view_yaw_target=1.0 if tvx >= 0 else -1.0, look_x=cx, look_z=cz, expression="curious", ear_mode="perk"), poke
            self._enter("HEAD_TILT_WATCH", self.rng.uniform(2.5, 4.2))
            return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=curious_tilt, look_x=cx, look_z=cz, expression="curious", ear_mode="perk"), poke

        if st == "PLAY_POUNCE_SPOT":
            # S11 Fox Snow-Pounce! (S03 wiggle -> high playful vertical arc hop!)
            if self._state_t < 0.40:
                return CatalogCommand(posture_id="D11", action_id="S03", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, micro_anim="wiggle", micro_phase=self._state_t / 0.40, look_x=ax + self._facing_mem * 0.25, look_z=az - 0.04, expression="curious", ear_mode="perk"), poke
            if not self._play_hop_done and grounded:
                self._play_hop_done = True
                hx = ax + self._facing_mem * 0.24
                if standing is not None:
                    hx = _clamp(hx, standing.x_min + 0.14, standing.x_max - 0.14)
                return CatalogCommand(posture_id="D01", launch_trigger=True, launch_kind="S11", launch_target_x=hx, launch_target_z=az - 0.14, facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, look_x=hx, look_z=az, expression="happy", ear_mode="perk"), poke
            return CatalogCommand(posture_id="D02", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.75, look_x=ax + self._facing_mem * 0.25, look_z=az - 0.02, expression="happy"), poke

        if st == "CRAB_HOP":
            # H10 + Y09: Arched sideways crab-hop!
            away = 1.0 if ax >= cx else -1.0
            return CatalogCommand(posture_id="D02", gait_id="Y09", loco_mod_id="H10", target_vx=away * 0.42, facing_hint=away, view_yaw_target=0.20, look_x=cx, look_z=cz, expression="wide", ear_mode="airplane"), poke

        if st == "STARTLED_POP":
            return CatalogCommand(posture_id="D02", action_id="S10", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=0.65 if cx >= ax else -0.65, look_x=cx, look_z=cz, expression="surprised", ear_mode="airplane"), poke

        if st == "EDGE_PEEK":
            return CatalogCommand(posture_id="D11", action_id="S01", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, head_tilt_bias=0.16 * self._facing_mem, look_x=ax + self._facing_mem * 0.24, look_z=max(0.0, az - 0.45), expression="curious", ear_mode="perk"), poke

        if st == "HEAD_TILT_WATCH":
            tilt = _clamp((cx - ax) * 0.30, -0.25, 0.25)
            if abs(tilt) < 0.10:
                tilt = 0.20 * (1.0 if math.sin(self._state_t * 0.9) >= 0 else -1.0)
            return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=tilt, look_x=cx, look_z=cz, expression="curious", ear_mode="perk"), poke

        if st == "STALK_WIGGLE":
            self._micro_t = min(self._micro_dur, self._micro_t + dt)
            step = self._pending_launch
            tx = step.wall_x if (step and step.mode in ("wall_kick", "wall_run")) else (step.land_x if step else self._final_x)
            tz = step.wall_z if (step and step.mode in ("wall_kick", "wall_run")) else (step.land_z if step else self._final_z)
            pdir = 1.0 if tx >= ax else -1.0
            # S01 parallax measure first 40%, then S03 butt wiggle 60%!
            ph = self._micro_t / max(0.01, self._micro_dur)
            act = "S01" if ph < 0.38 else "S03"
            return CatalogCommand(posture_id="D11", action_id=act, facing_hint=pdir, view_yaw_target=pdir, micro_anim="wiggle" if act == "S03" else "none", micro_phase=ph, look_x=tx, look_z=tz + 0.06, expression="curious", ear_mode="perk"), poke

        if st == "SIT_WATCH":
            look_c = dist_c < 2.8 and self._cursor_idle_s < 9.0
            return (
                CatalogCommand(
                    posture_id=self.rest_posture_id,
                    view_yaw_target=0.0 if self.rest_posture_id in ("D06", "D07", "D09") else self._facing_mem * 0.65,
                    head_tilt_bias=curious_tilt if look_c else 0.0,
                    look_x=cx if look_c else ax + self._facing_mem * 0.25,
                    look_z=cz if look_c else az + 0.15,
                    expression="normal",
                ),
                poke,
            )

        if st == "IDLE_STAND":
            return CatalogCommand(posture_id="D01", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.82, head_tilt_bias=curious_tilt * 0.6, look_x=cx if dist_c < 2.2 else ax + self._facing_mem * 0.4, look_z=cz if dist_c < 2.2 else az + 0.14), poke

        # --- Committed Multi-Hop Parkour Travel (`PARKOUR_TRAVEL`) ---
        return self._execute_parkour(dt, fox, cx, cz, poke)

    # ------------------------------------------------------------------
    # Helpers & Softmax Organic Mind
    # ------------------------------------------------------------------
    def _enter(self, name: str, dwell: float) -> None:
        self.state = name
        self._dwell = dwell
        self._state_t = 0.0
        if name not in ("STALK_WIGGLE", "SHAKE_OFF", "SLEEP_PREP"):
            self._last_major = name

    def _clear_route(self) -> None:
        self._plan = []
        self._pending_launch = None
        self._did_aim_this_step = False
        self._route_t = 0.0
        self._step_t = 0.0
        self._step_attempts = 0

    def _start_groom_routine(self) -> None:
        self._groom_stage = 0
        self._groom_t = 0.0
        self._groom_dur = self.rng.uniform(2.0, 3.0)
        self._enter("GROOM_ROUTINE", 9.5)

    def _start_wake_stretch(self) -> None:
        self._stretch_stage = 0
        self._stretch_t = 0.0
        self._enter("WAKE_STRETCH", 2.0)

    def _enter_sleep_rest(self, ax: float, standing: LedgeSurface | None) -> None:
        # Pick natural sleep posture based on spot (D26 edge-dangle if near shelf rim, else D12/D13/D16/D18/D20/D21/D22/D25!)
        if standing is not None and min(ax - standing.x_min, standing.x_max - ax) < 0.18 and standing.z_top > 0.25:
            self._sleep_posture = "D26"
        else:
            self._sleep_posture = self.rng.choice(["D12", "D13", "D20", "D20", "D21", "D16", "D22", "D25", "D18"])
        self._enter("SLEEP_REST", self.rng.uniform(12.0, 22.0))

    def _softmax(self, items: list[tuple[str, float]], temp: float = 0.22) -> str:
        mx = max(v for _, v in items)
        ex = [math.exp((v - mx) / max(0.05, temp)) for _, v in items]
        tot = sum(ex)
        r = self.rng.random() * tot
        acc = 0.0
        for (k, _), e in zip(items, ex):
            acc += e
            if r <= acc:
                return k
        return items[-1][0]

    def _choose_organic_next(
        self, fox: FoxKittenSkeleton3D, cx: float, cz: float, dist_c: float, c_spd: float
    ) -> None:
        st = self.state
        p = self.params
        ax, az = fox.px, fox.pz
        standing = fox.standing_ledge

        if st == "STALK_WIGGLE":
            self.state = "PARKOUR_TRAVEL"
            return
        if st == "SLEEP_REST":
            self._start_wake_stretch()
            return
        if st in ("SHAKE_OFF", "STARTLED_POP", "CRAB_HOP") and p.groom_need > 0.30:
            self._start_groom_routine()
            return
        if st in ("WAKE_STRETCH", "BAT_CURSOR", "EDGE_PEEK", "PETTED_HAPPY", "PLAY_POUNCE_SPOT", "PLAY_ROLL", "PAW_FREEZE", "MEERKAT_LOOK", "SURFACE_TAP"):
            if st == "WAKE_STRETCH" and p.groom_need > 0.40:
                self._start_groom_routine()
            else:
                self.rest_posture_id = self.rng.choice(["D06", "D07", "D07", "D08", "D14", "D15", "D24"])
                self._enter("SIT_WATCH", self.rng.uniform(3.5, 7.5))
            return

        # Softmax biological utility across the full Fox-Kitten repertoire!
        u_sit = 0.45 + 0.16 * (1.0 - p.play_hunt) - (0.30 if self._last_major == "SIT_WATCH" else 0.0)
        u_groom = -0.08 + 1.15 * p.groom_need + 0.25 * (1.0 - p.composure) - (0.50 if self._last_major == "GROOM_ROUTINE" else 0.0)
        u_sleep = -0.35 + 1.25 * p.fatigue + (0.20 if self._cursor_idle_s > 8.0 else 0.0)
        u_parkour = 0.14 + 0.95 * p.play_hunt * (1.0 - 0.65 * p.fatigue) - (0.16 if self._last_major == "PARKOUR_TRAVEL" else 0.0)
        u_tilt = 0.10 + (0.55 if (dist_c < 1.9 and c_spd > 0.05) else 0.0)
        u_meerkat = 0.05 + (0.52 if (cz > az + 0.35 and dist_c < 2.0) else 0.0)
        u_stalk = -0.20 + (0.72 * p.play_hunt if (self._stalk_cd <= 0.0 and 0.38 < dist_c < 1.75 and c_spd > 0.06) else 0.0)
        u_snow_pounce = -0.10 + (0.64 * p.play_hunt * (1.0 - p.fatigue) if (standing is None or (standing.x_max - standing.x_min) > 0.45) else -0.6)
        u_roll = -0.18 + 0.55 * max(0.0, p.pleasure) * (1.0 - p.fear)
        u_tap = -0.15 + (0.42 if standing is not None else -0.4)

        choice = self._softmax(
            [
                ("SIT_WATCH", u_sit),
                ("GROOM_ROUTINE", u_groom),
                ("SLEEP_PREP", u_sleep),
                ("PARKOUR_TRAVEL", u_parkour),
                ("HEAD_TILT_WATCH", u_tilt),
                ("MEERKAT_LOOK", u_meerkat),
                ("STALK_CREEP", u_stalk),
                ("PLAY_POUNCE_SPOT", u_snow_pounce),
                ("PLAY_ROLL", u_roll),
                ("SURFACE_TAP", u_tap),
            ],
            temp=0.24,
        )

        if choice == "GROOM_ROUTINE":
            self._start_groom_routine()
        elif choice == "SLEEP_PREP":
            self._sleep_prep_stage = 0
            self._enter("SLEEP_PREP", 9.0)
        elif choice == "HEAD_TILT_WATCH":
            self._enter("HEAD_TILT_WATCH", self.rng.uniform(2.8, 4.8))
        elif choice == "MEERKAT_LOOK":
            self._enter("MEERKAT_LOOK", self.rng.uniform(2.0, 3.4))
        elif choice == "STALK_CREEP":
            self._stalk_cd = 11.0
            self._enter("STALK_CREEP", self.rng.uniform(3.0, 5.0))
        elif choice == "PLAY_POUNCE_SPOT":
            self._play_hop_done = False
            self._enter("PLAY_POUNCE_SPOT", 1.45)
        elif choice == "PLAY_ROLL":
            self._enter("PLAY_ROLL", 1.85)
        elif choice == "SURFACE_TAP":
            self._enter("SURFACE_TAP", 1.65)
        elif choice == "PARKOUR_TRAVEL":
            if not self._start_parkour(fox):
                self.rest_posture_id = self.rng.choice(["D06", "D07", "D14", "D15"])
                self._enter("SIT_WATCH", self.rng.uniform(4.0, 7.5))
        else:
            self.rest_posture_id = self.rng.choice(["D06", "D07", "D07", "D08", "D14", "D15", "D24"])
            self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.5))

    # ------------------------------------------------------------------
    # Multi-Hop Parkour Dijkstra (Ledges + Vertical Walls: S04/S07/S13/S14/S09)
    # ------------------------------------------------------------------
    def _start_parkour(self, fox: FoxKittenSkeleton3D) -> bool:
        nodes = self._build_nav_nodes(fox.ledges)
        cur_lid = fox.standing_ledge.ledge_id if fox.standing_ledge is not None else 0
        cands: list[tuple[float, _NavNode, float, list[ParkourStep]]] = []
        for n in nodes:
            if n.ledge_id == cur_lid and n.width < 0.72:
                continue
            pad = min(0.15, 0.28 * n.width)
            if n.ledge_id == cur_lid:
                gx = (n.x_min + pad) if fox.px > n.cx else (n.x_max - pad)
                if abs(gx - fox.px) < 0.45:
                    continue
            else:
                gx = ((n.x_min + pad) if self.rng.random() < 0.5 else (n.x_max - pad)) if self.rng.random() < 0.65 else self.rng.uniform(n.x_min + pad, n.x_max - pad)

            plan = self._plan_route(fox.px, fox.standing_ledge, n.ledge_id, gx, n.z, fox.ledges, fox.walls)
            if not plan:
                continue
            w = 2.8 if n.kind in ("ax_input", "ui_card") else (2.0 if n.kind in ("dock", "win_top") else (0.45 if n.kind == "floor" else 1.3))
            if n.ledge_id in self._recent_ledge_ids[-2:]:
                w *= 0.35
            if any(s.mode in ("wall_kick", "wall_run") for s in plan):
                w *= 1.90
            elif n.z > fox.pz + 0.15:
                w *= 1.40
            cands.append((w, n, gx, plan))

        if not cands:
            return False
        _, node, gx, plan = self.rng.choices(cands, weights=[c[0] for c in cands], k=1)[0]
        self._clear_route()
        self._plan = plan
        self._final_x, self._final_z, self._final_ledge_id = gx, node.z, node.ledge_id
        self._recent_ledge_ids.append(node.ledge_id)
        if len(self._recent_ledge_ids) > 5:
            self._recent_ledge_ids.pop(0)
        self._enter("PARKOUR_TRAVEL", 12.0)
        return True

    def _execute_parkour(
        self, dt: float, fox: FoxKittenSkeleton3D, cx: float, cz: float, poke: tuple[float, float, bool]
    ) -> tuple[CatalogCommand, tuple[float, float, bool]]:
        self._route_t += dt
        self._step_t += dt
        ax, az = fox.px, fox.pz
        standing = fox.standing_ledge
        cur_z = standing.z_top if standing is not None else 0.0
        cur_lid = standing.ledge_id if standing is not None else 0

        self._sync_plan(fox.ledges)
        if not self._plan or self._route_t > 11.5:
            self._clear_route()
            self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.5))
            return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        step = self._plan[0]
        reached = False
        if step.mode == "walk":
            if fox.grounded and abs(ax - step.land_x) <= 0.11 and abs(cur_z - step.land_z) <= 0.12:
                reached = True
        else:
            on_t = (step.target_ledge_id == 0 and cur_lid == 0) or (step.target_ledge_id != 0 and cur_lid == step.target_ledge_id)
            near_z = abs(cur_z - step.land_z) <= 0.09 and abs(ax - step.land_x) <= 0.55
            if fox.grounded and (on_t or near_z):
                reached = True

        if reached:
            self._plan.pop(0)
            self._step_t = 0.0
            self._step_attempts = 0
            self._did_aim_this_step = False
            self._pending_launch = None
            if not self._plan:
                self._final_x, self._final_z = ax, cur_z
                if standing is not None and standing.z_top > 0.35 and self.rng.random() < 0.50:
                    self._enter("EDGE_PEEK", self.rng.uniform(1.3, 2.2))
                else:
                    self.rest_posture_id = self.rng.choice(["D06", "D07", "D14"])
                    self._enter("SIT_WATCH", self.rng.uniform(5.0, 9.5))
                return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            step = self._plan[0]

        if self._step_t > 3.5 and fox.grounded:
            self._step_attempts += 1
            if self._step_attempts >= 2:
                self._clear_route()
                self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.0))
                return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            np_plan = self._plan_route(ax, standing, self._final_ledge_id, self._final_x, self._final_z, fox.ledges, fox.walls)
            if np_plan:
                self._plan = np_plan
                self._step_t = 0.0
                self._did_aim_this_step = False
                step = self._plan[0]
            else:
                self._clear_route()
                self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.0))
                return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        if self._pending_launch is not None and fox.grounded and self._launch_cd <= 0.0:
            ls = self._pending_launch
            self._pending_launch = None
            self._launch_cd = 0.45
            return self._build_launch(ax, ls), poke

        dx_to = step.takeoff_x - ax
        tol = 0.12 if step.mode != "walk" else 0.10
        if step.mode == "walk" or abs(dx_to) > tol:
            # Automatic gait selection from Section 4 (Y01 walk -> Y03 fox trot -> Y05 rotary gallop / Y08 bound!)
            dist_abs = abs(dx_to)
            is_zoomie = (self._zoomies_cd <= 0.0 and self.params.play_hunt > 0.72 and dist_abs > 1.2)
            if is_zoomie:
                gait_id, cap, mod = "Y05", 1.38, "H11"
            elif dist_abs > 0.95 and self.params.fatigue < 0.55:
                gait_id, cap, mod = ("Y08" if self.rng.random() < 0.5 else "Y05"), 1.12, ""
            elif dist_abs > 0.35:
                gait_id, cap, mod = "Y03", 0.70, ("H12" if self.params.pleasure > 0.72 else "")
            else:
                gait_id, cap, mod = "Y01", 0.38, ""
            tvx = _clamp(dx_to * 1.45, -cap, cap)
            if abs(tvx) < 0.24:
                tvx = math.copysign(0.26, dx_to)
            return (
                CatalogCommand(
                    posture_id="D01",
                    gait_id=gait_id,
                    loco_mod_id=mod,
                    target_vx=tvx,
                    facing_hint=1.0 if tvx >= 0 else -1.0,
                    view_yaw_target=1.0 if tvx >= 0 else -1.0,
                    goal_x=step.takeoff_x,
                    goal_z=cur_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.14,
                    expression="curious" if len(self._plan) > 1 else "normal",
                    ear_mode="airplane" if gait_id in ("Y05", "Y08") else "normal",
                ),
                poke,
            )

        if step.mode == "drop":
            if self._drop_timer <= 0.0:
                self._drop_timer = 0.30
            dxl = step.land_x - ax
            return CatalogCommand(posture_id="D01", gait_id="Y01", action_id="S09", target_vx=_clamp(dxl * 1.1, -0.48, 0.48), drop_through=True, facing_hint=1.0 if dxl >= 0 else -1.0, view_yaw_target=1.0 if dxl >= 0 else -1.0, goal_x=step.land_x, goal_z=step.land_z + 0.14, look_x=step.land_x, look_z=step.land_z + 0.08, expression="curious"), poke

        if step.mode in ("pounce", "wall_kick", "wall_run", "gap_hop"):
            if not fox.grounded:
                return CatalogCommand(posture_id="D01", target_vx=_clamp((step.land_x - ax) * 1.1, -0.85, 0.85), wall_kick_armed=(step.mode in ("wall_kick", "wall_run")), wall_run_armed=(step.mode == "wall_run"), wall_kick_wall_x=step.wall_x, wall_kick_dest_x=step.land_x, wall_kick_dest_z=step.land_z, facing_hint=1.0 if step.land_x >= ax else -1.0, view_yaw_target=1.0 if step.land_x >= ax else -1.0, goal_x=step.land_x, goal_z=step.land_z + 0.14, look_x=step.land_x, look_z=step.land_z + 0.10, expression="curious", ear_mode="perk"), poke
            if self._launch_cd > 0.0:
                return CatalogCommand(posture_id="D11", wall_kick_armed=(step.mode in ("wall_kick", "wall_run")), wall_run_armed=(step.mode == "wall_run"), wall_kick_wall_x=step.wall_x, wall_kick_dest_x=step.land_x, wall_kick_dest_z=step.land_z, facing_hint=1.0 if step.land_x >= ax else -1.0, view_yaw_target=1.0 if step.land_x >= ax else -1.0, look_x=step.land_x, look_z=step.land_z + 0.10), poke
            if step.mode in ("pounce", "wall_kick", "wall_run") and not self._did_aim_this_step and len(self._plan) <= 2:
                self._did_aim_this_step = True
                self._pending_launch = step
                self._enter("STALK_WIGGLE", 0.42)
                self._micro_t = 0.0
                self._micro_dur = 0.42
                aim_x = step.wall_x if step.mode in ("wall_kick", "wall_run") else step.land_x
                aim_z = step.wall_z if step.mode in ("wall_kick", "wall_run") else step.land_z
                return CatalogCommand(posture_id="D11", action_id="S01", facing_hint=1.0 if aim_x >= ax else -1.0, view_yaw_target=1.0 if aim_x >= ax else -1.0, look_x=aim_x, look_z=aim_z + 0.06, expression="curious", ear_mode="perk"), poke
            self._launch_cd = 0.45
            return self._build_launch(ax, step), poke

        return CatalogCommand(posture_id="D01", look_x=cx, look_z=cz), poke

    def _build_launch(self, ax: float, step: ParkourStep) -> CatalogCommand:
        if step.mode in ("wall_kick", "wall_run"):
            return CatalogCommand(
                posture_id="D01",
                target_vx=_clamp((step.wall_x - ax) * 1.4, -0.85, 0.85),
                launch_trigger=True,
                launch_kind="S14" if step.mode == "wall_run" else "S13",
                launch_target_x=step.wall_x,
                launch_target_z=step.wall_z,
                wall_kick_armed=True,
                wall_run_armed=(step.mode == "wall_run"),
                wall_kick_wall_x=step.wall_x,
                wall_kick_dest_x=step.land_x,
                wall_kick_dest_z=step.land_z,
                facing_hint=1.0 if step.wall_x >= ax else -1.0,
                view_yaw_target=1.0 if step.wall_x >= ax else -1.0,
                goal_x=step.land_x,
                goal_z=step.land_z + 0.14,
                look_x=step.land_x,
                look_z=step.land_z + 0.10,
                expression="curious",
                ear_mode="perk",
            )
        return CatalogCommand(
            posture_id="D01",
            target_vx=_clamp((step.land_x - ax) * 1.2, -0.80, 0.80),
            launch_trigger=True,
            launch_kind="S07" if step.mode == "gap_hop" else "S06",
            launch_target_x=step.land_x,
            launch_target_z=step.land_z,
            facing_hint=1.0 if step.land_x >= ax else -1.0,
            view_yaw_target=1.0 if step.land_x >= ax else -1.0,
            goal_x=step.land_x,
            goal_z=step.land_z + 0.14,
            look_x=step.land_x,
            look_z=step.land_z + 0.10,
            expression="curious",
            ear_mode="perk",
        )

    def _sync_plan(self, ledges: list[LedgeSurface]) -> None:
        if not self._plan:
            return
        by_id = {l.ledge_id: l for l in ledges if l.active}
        for s in self._plan:
            if s.target_ledge_id == 0:
                continue
            live = by_id.get(s.target_ledge_id)
            if live is None:
                for l in ledges:
                    if l.active and abs(l.z_top - s.land_z) < 0.08 and (l.x_min - 0.10) <= s.land_x <= (l.x_max + 0.10):
                        live = l
                        s.target_ledge_id = l.ledge_id
                        break
            if live is not None:
                pad = min(0.12, 0.30 * (live.x_max - live.x_min))
                s.land_x = _clamp(s.land_x, live.x_min + pad, live.x_max - pad)
                s.land_z = live.z_top

    def _build_nav_nodes(self, ledges: list[LedgeSurface]) -> list[_NavNode]:
        nodes = [_NavNode(0, 0.22, max(0.80, self.screen_w - 0.22), 0.0, "floor")]
        for l in ledges:
            if l.active and 0.06 <= l.z_top <= (self.screen_h - 0.28) and (l.x_max - l.x_min) >= 0.22:
                nodes.append(_NavNode(l.ledge_id, l.x_min, l.x_max, l.z_top, l.kind))
        return nodes

    def _compute_edge(self, u: _NavNode, v: _NavNode, walls: list[WallSurface]) -> tuple[float, ParkourStep] | None:
        dz = v.z - u.z
        ov_min, ov_max = max(u.x_min + 0.10, v.x_min + 0.10), min(u.x_max - 0.10, v.x_max - 0.10)
        if ov_min <= ov_max:
            bux = bvx = 0.5 * (ov_min + ov_max)
            gap = 0.0
        elif u.x_max < v.x_min:
            bux, bvx = u.clamp_x(u.x_max - 0.08, 0.08), v.clamp_x(v.x_min + 0.12, 0.10)
            gap = bvx - bux
        else:
            bux, bvx = u.clamp_x(u.x_min + 0.08, 0.08), v.clamp_x(v.x_max - 0.12, 0.10)
            gap = bux - bvx

        if 0.05 < dz <= MAX_LEAP_DZ - 0.02 and gap <= MAX_LEAP_DX - 0.05:
            if gap < 0.08:
                bux = u.clamp_x(bvx - 0.12 if bvx > u.cx else bvx + 0.12, 0.08)
            return 1.0 + 1.25 * dz + 0.55 * gap, ParkourStep("pounce", bux, bvx, v.z, v.ledge_id)

        if abs(dz) <= 0.12 and 0.08 <= gap <= 0.80:
            return 0.85 + 0.85 * gap, ParkourStep("gap_hop", bux, bvx, v.z, v.ledge_id)

        # S13 Wall-Kick (up to 0.86m) & S14 Short Wall-Run -> Kick (up to 1.08m!)
        if 0.14 < dz <= 1.08 and walls:
            best_wk: tuple[float, ParkourStep] | None = None
            for w in walls:
                if not w.active:
                    continue
                needs_run = dz > 0.82
                contact_z = min(w.z_max - 0.12, max(w.z_min + 0.10, u.z + min(0.44, 0.48 * dz)))
                max_gain = 0.76 if needs_run else 0.58
                if contact_z < u.z + 0.12 or (v.z - contact_z) > max_gain or contact_z > w.z_max or contact_z < w.z_min:
                    continue
                u_near = u.clamp_x(w.x, 0.08)
                du = abs(u_near - w.x)
                if du > 0.68:
                    continue
                if du < 0.16:
                    pref = -1.0 if v.cx <= w.x else 1.0
                    cp = u.clamp_x(w.x + pref * 0.28, 0.08)
                    ca = u.clamp_x(w.x - pref * 0.28, 0.08)
                    u_near = cp if abs(cp - w.x) >= 0.14 else ca
                kdir = -1.0 if w.x >= u_near else 1.0
                vl = v.clamp_x(w.x + kdir * 0.34, 0.10)
                if (vl - w.x) * kdir >= 0.06 and abs(vl - w.x) <= 0.84:
                    cost = (1.65 if needs_run else 1.40) + 1.0 * dz + 0.45 * abs(u_near - w.x)
                    step = ParkourStep("wall_run" if needs_run else "wall_kick", u_near, vl, v.z, v.ledge_id, w.x, contact_z)
                    if best_wk is None or cost < best_wk[0]:
                        best_wk = (cost, step)
            if best_wk is not None:
                return best_wk

        if dz < -0.10 and gap <= 0.58:
            return 0.8 + 0.5 * abs(dz) + 0.55 * gap, ParkourStep("drop", bux, bvx, v.z, v.ledge_id)
        return None

    def _plan_route(
        self, ax: float, standing: LedgeSurface | None, glid: int, gx: float, gz: float, ledges: list[LedgeSurface], walls: list[WallSurface]
    ) -> list[ParkourStep] | None:
        nodes = self._build_nav_nodes(ledges)
        id2i = {n.ledge_id: i for i, n in enumerate(nodes)}
        slid = standing.ledge_id if (standing is not None and standing.ledge_id in id2i) else 0
        if glid not in id2i:
            return None
        si, gi = id2i[slid], id2i[glid]
        if si == gi:
            cx_g = nodes[gi].clamp_x(gx)
            return [ParkourStep("walk", cx_g, cx_g, nodes[gi].z, glid)]

        dist = [1e9] * len(nodes)
        prev: list[tuple[int, ParkourStep] | None] = [None] * len(nodes)
        dist[si] = 0.0
        pq: list[tuple[float, int, int]] = [(0.0, 0, si)]
        while pq:
            d, h, ui = heapq.heappop(pq)
            if d > dist[ui] + 1e-6:
                continue
            if ui == gi:
                break
            if h >= 4:
                continue
            for vi, v in enumerate(nodes):
                if vi == ui:
                    continue
                e = self._compute_edge(nodes[ui], v, walls)
                if e is None:
                    continue
                nd = d + e[0]
                if nd < dist[vi]:
                    dist[vi] = nd
                    prev[vi] = (ui, e[1])
                    heapq.heappush(pq, (nd, h + 1, vi))

        if prev[gi] is None:
            return None
        steps: list[ParkourStep] = []
        cur = gi
        while cur != si:
            p = prev[cur]
            assert p is not None
            steps.append(p[1])
            cur = p[0]
        steps.reverse()
        fx = nodes[gi].clamp_x(gx)
        if abs(steps[-1].land_x - fx) > 0.20:
            steps.append(ParkourStep("walk", fx, fx, nodes[gi].z, glid))
        return steps
