"""Ada v0.7.0 FoxCatDirector: Full-Catalog (D01–F17) Organic Feline-Fox Mind.

Key naturalness upgrades over v0.6:
- **Zero abrupt posture snaps:** Automatic biomechanical transitions (G01 stand->sit, G02 sit->stand,
  G03 sit->lie, G04 stand->loaf, G05 sphinx->side, G06 plop drop, G08 lie->stand, G09 circle,
  G10 knead, G11 curl-tighten, G12/G13/G14/G15/G16 stretches) bridge every posture change!
- **Full 160-ID catalog coverage:** Naturally exercises all 9 gaits (Y01–Y09), all posture families
  (D01–D28), micro-life (M01–M23 incl. M05 sound-look & M09 sniff), surface/speed modifiers
  (H01–H29 incl. H29 tightrope on narrow ledges & H21 window surf), parkour (S01–S23 incl. S02 hesitate
  & S23 dignity groom), climbing/probing (T01–T15), and reflexes (F01–F17).
- **Live Catalog Preview Hook (`build_command_for_catalog_id`)**: Lets any of the 160 IDs be
  inspected, demoed, or verified deterministically!
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
import random

from ada.catalog.behavior_mind import DesktopAffordances, EpisodeBeat, FelineEpisodePlanner
from ada.catalog.definitions import (
    ALL_CATALOG_IDS,
    BodyParams,
    GAIT_CATALOG,
    POSTURE_CATALOG,
)
from ada.catalog.skeleton_3d import CatalogCommand, FoxKittenSkeleton3D, MAX_LEAP_DX, MAX_LEAP_DZ
from ada.sim.world import LedgeSurface, WallSurface


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _posture_family(pid: str) -> str:
    if pid in ("D01", "D02", "D03", "D04", "D05", "D11"):
        return "stand"
    if pid in ("D06", "D07", "D08", "D09", "D10", "D28"):
        return "sit"
    if pid in ("D12", "D13", "D27"):
        return "loaf"
    if pid in ("D14", "D15", "D22", "D23", "D24", "D26"):
        return "sphinx"
    return "lie"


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
        self.planner = FelineEpisodePlanner(seed=1337)
        self._episode_name: str = ""
        self._episode_queue: list[EpisodeBeat] = []
        self._episode_beat_t: float = 0.0
        self._last_aff: DesktopAffordances | None = None

        self.state = "SIT_WATCH"
        self.rest_posture_id = "D07"
        self._current_posture = "D07"
        self._dwell = 4.6
        self._state_t = 0.0
        self._last_major = "SIT_WATCH"

        # Smooth automatic posture transition runner (G01–G16!)
        self._active_tr_id = ""
        self._active_tr_t = 0.0
        self._active_tr_dur = 0.55
        self._active_tr_dest_posture = "D07"
        self._active_tr_next_state = ""

        # Multi-stage routine trackers
        self._groom_stage = 0          # 0=paw, 1=ear, 2=chest
        self._groom_t = 0.0
        self._groom_dur = 2.2
        self._sleep_posture = "D20"
        self._sleep_prep_stage = 0     # 0=DROWSY (AN06 head nods!), 1=YAWN, 2=G09 circle, 3=G10 knead, 4=SLEEP
        self._sleep_tightened = False  # G11 tighten curl mid-nap!
        self._dream_timer = self.rng.uniform(16.0, 32.0)
        self._dream_rem = 0.0
        self._pet_zone = "head_top"
        self._overpet_cd = 0.0
        self._stretch_stage = 0
        self._stretch_t = 0.0
        self._micro_t = 0.0
        self._micro_dur = 1.0
        self._drop_timer = 0.0
        self._sound_look_timer = self.rng.uniform(9.0, 18.0)
        self._sound_look_rem = 0.0
        self._sound_look_x = 2.6

        # Committed multi-hop parkour plan
        self._plan: list[ParkourStep] = []
        self._final_x = 0.5 * screen_w
        self._final_z = 0.25
        self._final_ledge_id = 0
        self._target_reason = "EXPLORE"
        self._route_t = 0.0
        self._step_t = 0.0
        self._step_last_x = 0.5 * screen_w
        self._stall_t = 0.0
        self._step_attempts = 0
        self._did_aim_this_step = False
        self._did_hesitate_this_step = False
        self._pending_launch: ParkourStep | None = None
        self._launched_this_step = False
        self._launch_cd = 0.0
        self._play_hop_done = False
        self._episode_beat_launched = False
        self._failed_target_cd: dict[int, float] = {}

        # Cooldowns & interaction memory
        self._bat_cd = 0.0
        self._startle_cd = 0.0
        self._stalk_cd = 0.0
        self._zoomies_cd = 16.0
        self._freeze_cd = 0.0
        self._click_come_cd = 0.0
        self._click_look_rem = 0.0
        self._click_look_pos = (0.5 * screen_w, 0.5 * screen_h)
        self._recent_clicks: list[tuple[float, float, float]] = []  # (time, x, z) for rapid triple-tap "pspsps"!
        self._sim_time = 0.0
        self._pet_accum = 0.0
        self._scroll_watch_rem = 0.0
        self._scroll_watch_dir = 0.0
        self._last_cursor = (0.5 * screen_w, 0.5 * screen_h)
        self._cursor_idle_s = 0.0
        self._was_grabbed = False
        self._was_airborne = False
        self._last_standing_id: int | None = None
        self._facing_mem = 1.0
        self._recent_ledge_ids: list[int] = []

        # Optional deterministic catalog inspection preview (for any ID in D01..F17)
        self.preview_catalog_id: str | None = None
        self._preview_t: float = 0.0

    def get_debug_plan_points(self) -> list[list[float]]:
        pts: list[list[float]] = []
        for s in self._plan:
            if s.mode in ("wall_kick", "wall_run"):
                pts.append([round(s.wall_x, 3), round(s.wall_z, 3)])
            pts.append([round(s.land_x, 3), round(s.land_z, 3)])
        return pts

    def set_preview_catalog_id(self, cid: str | None) -> None:
        self.preview_catalog_id = cid if (cid in ALL_CATALOG_IDS) else None
        self._preview_t = 0.0

    def build_command_for_catalog_id(
        self, cid: str, phase: float, ax: float, az: float, facing: float = 1.0
    ) -> CatalogCommand:
        """Build a faithful live CatalogCommand for ANY of the 160 catalog IDs (D01–F17)."""
        ph = _clamp(phase, 0.0, 1.0)
        if cid in POSTURE_CATALOG:
            sp = POSTURE_CATALOG[cid]
            return CatalogCommand(
                posture_id=cid,
                facing_hint=facing,
                view_yaw_target=sp.view_yaw_pref * facing,
                look_x=ax + facing * 0.45,
                look_z=az + 0.12,
                expression="sleepy" if cid in ("D10", "D12", "D16", "D20", "D21", "D24", "D25") else ("curious" if cid in ("D02", "D03", "D04", "D05", "D11") else "normal"),
                ear_mode="sleepy" if cid in ("D10", "D20", "D21", "D25") else ("perk" if cid in ("D02", "D03", "D04", "D11") else "normal"),
            )
        if cid.startswith("M"):
            return CatalogCommand(
                posture_id="D06",
                micro_id=cid,
                sound_x=(ax + facing * 0.9) if cid == "M05" else None,
                head_tilt_bias=(0.24 * facing) if cid == "M07" else 0.0,
                view_yaw_target=0.0,
                look_x=ax + facing * 0.55,
                look_z=az + 0.14,
                expression="happy" if cid in ("M11", "M12") else ("sleepy" if cid == "M14" else "curious"),
                micro_anim="sniff" if cid == "M09" else "none",
                micro_phase=ph,
            )
        if cid.startswith("G"):
            return CatalogCommand(
                posture_id="D01",
                transition_id=cid,
                transition_phase=ph,
                facing_hint=facing,
                view_yaw_target=facing * 0.78,
                look_x=ax + facing * 0.40,
                look_z=az + 0.10,
                expression="happy" if cid in ("G07", "G10", "G12", "G15", "G16") else "normal",
            )
        if cid in GAIT_CATALOG:
            g = GAIT_CATALOG[cid]
            spd = 0.5 * (g.speed_min + g.speed_max)
            return CatalogCommand(
                posture_id="D11" if cid == "Y02" else "D01",
                gait_id=cid,
                target_vx=facing * spd,
                facing_hint=facing,
                view_yaw_target=facing,
                look_x=ax + facing * 0.80,
                look_z=az + 0.14,
            )
        if cid.startswith("H"):
            moving_h = cid not in ("H02", "H22", "H25", "H26")
            vx_sign = -facing if cid == "H05" else facing
            g_id = "Y05" if cid in ("H03", "H11") else ("Y09" if cid == "H10" else ("Y02" if cid in ("H13", "H14") else ("Y01" if moving_h else "")))
            return CatalogCommand(
                posture_id="D01",
                gait_id=g_id,
                loco_mod_id=cid,
                loco_mod_phase=ph,
                target_vx=(vx_sign * (1.15 if g_id == "Y05" else 0.34)) if moving_h else 0.0,
                facing_hint=facing,
                view_yaw_target=facing * 0.85,
                look_x=ax + facing * 0.65,
                look_z=az + 0.12,
                ear_mode="airplane" if cid in ("H10", "H13") else "normal",
            )
        if cid.startswith("S"):
            return CatalogCommand(
                posture_id="D11" if cid in ("S01", "S02", "S03", "S04") else "D01",
                action_id=cid,
                action_phase=ph,
                facing_hint=facing,
                view_yaw_target=facing * 0.85,
                look_x=ax + facing * 0.55,
                look_z=az + (0.35 if cid in ("S01", "S06") else 0.08),
                expression="surprised" if cid in ("S10", "S20") else "curious",
                ear_mode="airplane" if cid in ("S10", "S20") else "perk",
                micro_anim="wiggle" if cid == "S03" else ("groom" if cid == "S23" else "none"),
                micro_phase=ph,
            )
        if cid.startswith("T"):
            return CatalogCommand(
                posture_id="D01",
                action_id=cid,
                action_phase=ph,
                facing_hint=facing,
                view_yaw_target=facing * 0.85,
                look_x=ax + facing * 0.40,
                look_z=az + (0.30 if cid in ("T01", "T04", "T05", "T06") else 0.08),
                expression="curious",
                ear_mode="perk",
            )
        # F01..F17
        return CatalogCommand(
            posture_id="D01",
            reflex_id=cid,
            reflex_phase=ph,
            facing_hint=facing,
            view_yaw_target=facing * 0.85,
            look_x=ax + facing * 0.45,
            look_z=az + 0.08,
            expression="surprised" if cid in ("F05", "F12", "F15", "F17") else "wide",
            ear_mode="airplane" if cid in ("F05", "F12") else "perk",
        )

    def _begin_posture_transition(self, target_posture: str, next_state: str = "", dwell_after: float = 4.5) -> None:
        """Select the exact natural Section 3 transition (G01–G08) between current and target posture!"""
        src_fam = _posture_family(self._current_posture)
        dst_fam = _posture_family(target_posture)
        tr_id = ""
        dur = 0.55
        if src_fam == "stand" and dst_fam == "sit":
            tr_id, dur = "G01", 0.52
        elif src_fam == "sit" and dst_fam == "stand":
            tr_id, dur = "G02", 0.44
        elif src_fam == "sit" and dst_fam in ("sphinx", "lie"):
            tr_id, dur = "G03", 0.62
        elif src_fam == "stand" and dst_fam == "loaf":
            tr_id, dur = "G04", 0.88
        elif src_fam == "sphinx" and dst_fam == "lie":
            tr_id, dur = "G05", 0.68
        elif src_fam == "stand" and dst_fam == "lie":
            tr_id, dur = "G06", 0.58  # cute dramatic plop!
        elif src_fam in ("lie", "sphinx", "loaf") and dst_fam == "stand":
            tr_id, dur = "G08", 0.72

        if tr_id:
            self._active_tr_id = tr_id
            self._active_tr_t = 0.0
            self._active_tr_dur = dur
            self._active_tr_dest_posture = target_posture
            self._active_tr_next_state = next_state
            self._dwell = max(self._dwell, dur + dwell_after)
        else:
            self._current_posture = target_posture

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

        # Deterministic catalog preview override (if active)
        if self.preview_catalog_id is not None:
            self._preview_t = (self._preview_t + dt * 0.45) % 1.0
            return self.build_command_for_catalog_id(self.preview_catalog_id, self._preview_t, ax, az, self._facing_mem), poke

        if abs(vx) > 0.12:
            self._facing_mem = 1.0 if vx > 0 else -1.0

        cvx = (cx - self._last_cursor[0]) / max(dt, 1e-4)
        cvz = (cz - self._last_cursor[1]) / max(dt, 1e-4)
        c_spd = math.hypot(cvx, cvz)
        self._last_cursor = (cx, cz)
        self._cursor_idle_s = (self._cursor_idle_s + dt) if c_spd < 0.08 else 0.0
        dist_c = math.hypot(cx - ax, cz - (az + 0.08))

        # Tick clocks
        self._sim_time += dt
        self._state_t += dt
        self._bat_cd = max(0.0, self._bat_cd - dt)
        self._startle_cd = max(0.0, self._startle_cd - dt)
        self._stalk_cd = max(0.0, self._stalk_cd - dt)
        self._zoomies_cd = max(0.0, self._zoomies_cd - dt)
        self._freeze_cd = max(0.0, self._freeze_cd - dt)
        self._click_come_cd = max(0.0, self._click_come_cd - dt)
        self._click_look_rem = max(0.0, self._click_look_rem - dt)
        self._scroll_watch_rem = max(0.0, self._scroll_watch_rem - dt)
        self._launch_cd = max(0.0, self._launch_cd - dt)
        self._drop_timer = max(0.0, self._drop_timer - dt)
        if len(self._failed_target_cd) > 24:
            self._failed_target_cd = {k: v for k, v in self._failed_target_cd.items() if v > self._sim_time}

        # Occasional natural M05 ambient sound-look reflex (ear -> eye -> head glance off-axis!)
        self._sound_look_timer -= dt
        if self._sound_look_timer <= 0.0 and grounded and self.state in ("SIT_WATCH", "IDLE_STAND", "HEAD_TILT_WATCH"):
            self._sound_look_rem = self.rng.uniform(0.85, 1.50)
            self._sound_look_x = ax + self.rng.choice([-1.0, 1.0]) * self.rng.uniform(0.6, 1.6)
            self._sound_look_timer = self.rng.uniform(10.0, 22.0)
        if self._sound_look_rem > 0.0:
            self._sound_look_rem = max(0.0, self._sound_look_rem - dt)

        # --- Scan Desktop Affordances & Update Coherent Feline Mood ---
        aff = self.planner.scan_affordances(ax, az, standing, ledges, walls, cx, cz, c_spd)
        self._last_aff = aff
        self.planner.update_mood(dt, self.params, aff, self._cursor_idle_s)
        # Update realistic surface material physics from current ledge!
        self.params.friction = 0.62 if aff.is_glass_slick else (0.92 if aff.is_dock_soft else 0.85)
        self.params.stiffness = 0.55 if aff.is_dock_soft else 1.0

        # --- Continuous Homeostatic Biological Drives (BodyParams) ---
        p = self.params
        moving = math.hypot(vx, vz) > 0.20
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
            p.play_hunt = _clamp(p.play_hunt - 0.020 * dt, 0.05, 1.0)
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
            self._episode_queue.clear()
            self._active_tr_id = ""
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

        # Post-grab shake-off -> S23 dignity groom!
        if self._was_grabbed and grounded:
            self._was_grabbed = False
            self._was_airborne = False
            self._current_posture = "D01"
            p.groom_need = min(1.0, p.groom_need + 0.44)
            self._enter("SHAKE_OFF", 0.58)
            self._micro_t = 0.0
            self._micro_dur = 0.56
        elif not grounded:
            self._was_airborne = True
        elif self._was_airborne and grounded:
            self._was_airborne = False
            self._current_posture = "D01"
            p.groom_need = min(1.0, p.groom_need + 0.14)

        # --- Priority 2: H21 WINDOW_SURF (moving macOS window!) ---
        if grounded and standing is not None and (abs(standing.vx) > 0.10 or abs(standing.vz) > 0.08):
            self._clear_route()
            self._episode_queue.clear()
            self._active_tr_id = ""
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
                self._active_tr_id = ""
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
            self._episode_queue.clear()
            self._active_tr_id = ""
            self._startle_cd = 6.5
            p.arousal = 1.0
            p.composure = 0.25
            p.groom_need = min(1.0, p.groom_need + 0.40)
            away = 1.0 if ax >= cx else -1.0
            if p.play_hunt > 0.55 and self.rng.random() < 0.45:
                self._enter("CRAB_HOP", 1.15)
                poke = (away * 0.55, 1.35, True)
            else:
                self._enter("STARTLED_POP", 1.00)
                poke = (away * 0.50, 2.05, True)

        # --- Priority 4: AN28 Regional Petting (`head_top`, `chin`, `back`, `tail_base`, `belly`) & AN29 Over-Petting ---
        self._overpet_cd = max(0.0, self._overpet_cd - dt)
        if grounded and dist_c < 0.19 and 0.02 < c_spd < 1.25 and self.state != "PARKOUR_TRAVEL" and self._overpet_cd <= 0.0:
            self._pet_accum = min(10.0, self._pet_accum + dt)
            # Determine exact anatomical pet zone from cursor offset relative to Ada!
            rel_x = (cx - ax) * (1.0 if fox.facing >= 0 else -1.0)
            rel_z = cz - az
            if self._current_posture in ("D18", "D16") and rel_z > -0.02 and abs(rel_x) < 0.09:
                self._pet_zone = "belly"
            elif rel_x > 0.035 and rel_z >= 0.045:
                self._pet_zone = "head_top"
            elif rel_x > 0.035 and rel_z < 0.045:
                self._pet_zone = "chin"
            elif rel_x < -0.045:
                self._pet_zone = "tail_base"
            else:
                self._pet_zone = "back"

            if self._pet_accum > 0.14:
                # AN28 Belly-Rub Trap -> after 1.0s of belly petting, playful AN19 Bunny-Kick!
                if self._pet_zone == "belly" and self._pet_accum > 1.0:
                    self._pet_accum = 0.0
                    self._overpet_cd = 5.0
                    self._clear_route()
                    self._episode_queue.clear()
                    fox.emit_sfx("chirp_play", 0.72, cooldown=0.5)
                    self._enter("BUNNY_KICK_TRAP", 1.75)
                # AN29 Stage 3 Over-petting -> gentle paw push + 2 steps away + composed lick!
                elif self._pet_accum > 8.2:
                    self._pet_accum = 0.0
                    self._overpet_cd = 7.0
                    self._clear_route()
                    self._episode_queue.clear()
                    fox.emit_sfx("alert_trill", 0.55, cooldown=0.5)
                    self._enter("OVERPET_RETREAT", 1.65)
                else:
                    self._clear_route()
                    self._episode_queue.clear()
                    self._active_tr_id = ""
                    if self.state != "PETTED_HAPPY":
                        fox.trigger_slow_blink()
                    self.state = "PETTED_HAPPY"
                    self._dwell = 1.45
                    self._state_t = 0.0
                    p.affection = min(1.0, p.affection + 0.22 * dt)
                    p.pleasure = min(1.0, p.pleasure + 0.25 * dt)
                    p.fatigue = min(1.0, p.fatigue + 0.03 * dt)
        elif dist_c < 0.19:
            # Gentle hold across stroke turnaround so left-right petting never resets!
            self._pet_accum = max(0.0, self._pet_accum - 0.12 * dt)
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

        # --- Active Automatic Biomechanical Posture Transition (G01–G08) ---
        if self._active_tr_id and grounded:
            self._active_tr_t += dt
            ph = min(1.0, self._active_tr_t / max(0.10, self._active_tr_dur))
            tr_id = self._active_tr_id
            dst_p = self._active_tr_dest_posture
            if ph >= 1.0:
                self._current_posture = dst_p
                self._active_tr_id = ""
                if self._active_tr_next_state == "PARKOUR_TRAVEL":
                    self.state = "PARKOUR_TRAVEL"
            return (
                CatalogCommand(
                    posture_id=dst_p,
                    transition_id=tr_id,
                    transition_phase=ph,
                    facing_hint=self._facing_mem,
                    view_yaw_target=0.0 if dst_p in ("D06", "D07", "D09") else self._facing_mem * 0.72,
                    look_x=cx if dist_c < 2.2 else ax + self._facing_mem * 0.4,
                    look_z=cz if dist_c < 2.2 else az + 0.12,
                    expression="normal",
                ),
                poke,
            )

        # --- Organic Dwell & Drive-Driven Softmax Decision ---
        if self.state != "PARKOUR_TRAVEL":
            self._dwell -= dt
            if self._dwell <= 0.0:
                self._choose_organic_next(fox, cx, cz, dist_c, c_spd)

        curious_tilt = _clamp((cx - ax) * 0.22, -0.22, 0.22) if dist_c < 2.2 else 0.0
        st = self.state
        snd_x = self._sound_look_x if self._sound_look_rem > 0.0 else (self._click_look_pos[0] if self._click_look_rem > 0.0 else None)
        if self._scroll_watch_rem > 0.0:
            cz = az + 0.14 + self._scroll_watch_dir * 0.16

        # ==================================================================
        # State Command Builders (Covering D01–D28, M01–M23, G01–G16, Y01–Y09, H01–H29, S01–S23, T01–T15, F01–F17!)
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
                    fox.trigger_lip_lick()
                    if self.rng.random() < 0.35:
                        fox.trigger_blep(3.2)
                    self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.5))
                    return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            stages = (
                ("GROOM_PAW", "groom", 0.14),
                ("GROOM_EAR", "groom_ear", 0.22),
                ("GROOM_CHEST", "groom_chest", 0.06),
            )
            act_id, m_anim, tilt_v = stages[min(2, self._groom_stage)]
            mp = (self._groom_t * 1.25) % 1.0
            self._current_posture = "D06"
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
            if self._sleep_prep_stage == 0:
                # AN06 Head-Nod Dozing (U02): head slowly droops 25 deg over 2.0s, snaps awake in 0.25s (2 cycles)!
                if self._state_t > 4.4:
                    self._sleep_prep_stage = 1
                    self._state_t = 0.0
                self._current_posture = "D10"
                nod_c = self._state_t % 2.25
                nod_drop = (nod_c / 2.0) * 0.44 if nod_c < 2.0 else (1.0 - (nod_c - 2.0) / 0.25) * 0.44
                nod_expr = "wide" if nod_c >= 2.05 else "sleepy"
                return CatalogCommand(posture_id="D10", view_yaw_target=self._facing_mem * 0.3, look_x=ax + self._facing_mem * 0.2, look_z=az + 0.04 - nod_drop * 0.45, expression=nod_expr, ear_mode="sleepy"), poke
            if self._sleep_prep_stage == 1:
                dur = 1.25
                if self._state_t >= dur:
                    self._sleep_prep_stage = 2 if self.rng.random() < 0.70 else 4
                    self._state_t = 0.0
                    if self._sleep_prep_stage == 4:
                        self._enter_sleep_rest(ax, standing)
                return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=-0.10, expression="yawn", ear_mode="sleepy", micro_anim="yawn", micro_phase=min(1.0, self._state_t / dur), look_x=ax, look_z=az + 0.16), poke
            if self._sleep_prep_stage == 2:
                dur = 1.85
                if self._state_t >= dur:
                    self._sleep_prep_stage = 3 if self.rng.random() < 0.65 else 4
                    self._state_t = 0.0
                    if self._sleep_prep_stage == 4:
                        self._enter_sleep_rest(ax, standing)
                return CatalogCommand(posture_id="D01", transition_id="G09", transition_phase=min(1.0, self._state_t / dur), expression="sleepy", ear_mode="sleepy", look_x=ax, look_z=az), poke
            dur = 2.4
            if self._state_t >= dur:
                self._enter_sleep_rest(ax, standing)
            return CatalogCommand(posture_id="D11", transition_id="G10", transition_phase=min(1.0, self._state_t / dur), view_yaw_target=self._facing_mem * 0.65, expression="happy", ear_mode="sleepy", micro_anim="knead", micro_phase=(self._state_t * 1.4) % 1.0, look_x=ax + self._facing_mem * 0.18, look_z=az - 0.04), poke

        if st == "SLEEP_REST":
            self._current_posture = self._sleep_posture
            # AN06 Deep Sleep Dreaming (periodic 3-5.5s dream bursts with twitchy paws, whiskers & nose!)
            self._dream_timer -= dt
            if self._dream_timer <= 0.0 and self._dream_rem <= 0.0:
                self._dream_rem = self.rng.uniform(2.8, 5.4)
                self._dream_timer = self.rng.uniform(22.0, 44.0)
            if self._dream_rem > 0.0:
                self._dream_rem = max(0.0, self._dream_rem - dt)
            is_dreaming = self._dream_rem > 0.0
            # Mid-nap cute G11 curl-tightening when curled in donut/shrimp!
            if not self._sleep_tightened and self._sleep_posture in ("D20", "D21") and self._state_t > 5.0:
                if self._state_t < 6.1:
                    return CatalogCommand(posture_id=self._sleep_posture, transition_id="G11", transition_phase=(self._state_t - 5.0) / 1.1, view_yaw_target=self._facing_mem * 0.62, expression="sleepy", ear_mode="sleepy", look_x=ax, look_z=az - 0.04), poke
                self._sleep_tightened = True
            return (
                CatalogCommand(
                    posture_id=self._sleep_posture,
                    view_yaw_target=self._facing_mem * 0.72,
                    look_x=ax + self._facing_mem * 0.16,
                    look_z=az - 0.04,
                    expression="sleepy",
                    ear_mode="sleepy",
                    dreaming=is_dreaming,
                ),
                poke,
            )

        if st == "WAKE_STRETCH":
            self._stretch_t += dt
            # If waking from side lie or supine, start with G15/G16 stretch before rising via G08 -> G12/G13!
            if self._stretch_stage == -1:
                dur = 1.15
                tr_id = "G16" if self._sleep_posture == "D18" else "G15"
                if self._stretch_t >= dur:
                    self._stretch_stage = 0
                    self._stretch_t = 0.0
                    self._begin_posture_transition("D01")
                return CatalogCommand(posture_id=self._sleep_posture, transition_id=tr_id, transition_phase=min(1.0, self._stretch_t / dur), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.80, expression="happy", ear_mode="sleepy", look_x=ax + self._facing_mem * 0.3, look_z=az), poke
            if self._stretch_stage == 0:
                dur = 1.05
                if self._stretch_t >= dur:
                    self._stretch_stage = 1
                    self._stretch_t = 0.0
                self._current_posture = "D01"
                return CatalogCommand(posture_id="D01", transition_id="G12", transition_phase=min(1.0, self._stretch_t / dur), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, expression="happy", ear_mode="airplane", look_x=ax + self._facing_mem * 0.4, look_z=az - 0.02), poke
            dur = 0.90
            self._current_posture = "D01"
            return CatalogCommand(posture_id="D01", transition_id="G13", transition_phase=min(1.0, self._stretch_t / dur), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, expression="normal", ear_mode="perk", look_x=ax + self._facing_mem * 0.35, look_z=az + 0.05), poke

        if st == "HIND_STRETCH":
            # G14: Casual hind-leg backward stretch!
            return CatalogCommand(posture_id="D01", transition_id="G14", transition_phase=min(1.0, self._state_t / max(0.2, self._dwell)), facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, expression="normal", look_x=ax + self._facing_mem * 0.4, look_z=az + 0.12), poke

        if st == "PLAY_ROLL":
            self._current_posture = "D18"
            return CatalogCommand(posture_id="D18", transition_id="G07", transition_phase=min(1.0, self._state_t / max(0.2, self._dwell)), view_yaw_target=self._facing_mem * 0.4, expression="happy", ear_mode="sleepy", look_x=cx, look_z=cz), poke

        if st == "SNIFF_CURIOUS":
            # M09 nose sniff + T10 whisker probe!
            self._current_posture = "D01"
            return CatalogCommand(posture_id="D01", action_id="T10", micro_id="M09", micro_anim="sniff", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.85, look_x=ax + self._facing_mem * 0.25, look_z=az + 0.04, expression="curious", ear_mode="perk"), poke

        if st == "BUNNY_KICK_TRAP":
            # AN19 Belly-Rub Bunny-Kick Trap!
            self._current_posture = "D16"
            return CatalogCommand(posture_id="D16", action_id="N05", view_yaw_target=self._facing_mem * 0.55, look_x=cx, look_z=cz, expression="happy", ear_mode="airplane"), poke

        if st == "OVERPET_RETREAT":
            # AN29 Stage 3: Gentle playful paw push -> 2 calm steps away -> composed paw lick!
            away = 1.0 if ax >= cx else -1.0
            if self._state_t < 0.45:
                return CatalogCommand(posture_id="D06", action_id="BAT_CURSOR", micro_anim="bat", micro_phase=self._state_t / 0.45, look_x=cx, look_z=cz, expression="curious", ear_mode="airplane"), poke
            if self._state_t < 1.10:
                return CatalogCommand(posture_id="D01", gait_id="Y01", target_vx=away * 0.22, facing_hint=away, view_yaw_target=away, look_x=ax + away * 0.4, look_z=az + 0.10, expression="normal", ear_mode="airplane"), poke
            return CatalogCommand(posture_id="D06", action_id="S23", view_yaw_target=0.0, look_x=ax + away * 0.2, look_z=az + 0.06, expression="normal"), poke

        if st == "PETTED_HAPPY":
            # Keep belly-up posture (D18/D16) while enjoying belly rubs until the 1.0s bunny-kick trap springs!
            if self._pet_zone != "belly":
                self._current_posture = "D07"
            # AN29 Stages 1 & 2 Over-petting warnings (>5.5s tail lash + skin twitch; >6.8s airplane ears!)
            warn_s1 = self._pet_accum > 5.5
            warn_s2 = self._pet_accum > 6.8
            # If petted steadily for > 1.3s (and not over-petted), happy biscuit kneading (G10)!
            is_kneading = (1.25 < self._pet_accum <= 5.5) and self._pet_zone not in ("tail_base", "chin", "belly")
            ear_m = "airplane" if warn_s2 else "sleepy"
            expr_m = "wide" if warn_s2 else "happy"
            pet_pid = self._current_posture if self._pet_zone == "belly" else ("D11" if is_kneading else ("D01" if self._pet_zone in ("back", "tail_base") else "D07"))
            return (
                CatalogCommand(
                    posture_id=pet_pid,
                    transition_id="G10" if is_kneading else "",
                    transition_phase=(self._state_t * 0.8) % 1.0 if is_kneading else 0.0,
                    micro_id="M19" if (warn_s1 and not warn_s2) else ("M18" if warn_s2 else ""),
                    view_yaw_target=self._facing_mem * 0.65 if self._pet_zone in ("back", "tail_base") else 0.0,
                    head_tilt_bias=_clamp((cx - ax) * 0.55, -0.26, 0.26),
                    look_x=cx,
                    look_z=cz,
                    expression=expr_m,
                    ear_mode=ear_m,
                    micro_anim="knead" if is_kneading else ("none" if warn_s2 else "purr"),
                    micro_phase=(self._state_t * 2.2) % 1.0,
                    pet_zone="" if warn_s2 else self._pet_zone,
                ),
                poke,
            )

        if st == "BAT_CURSOR":
            self._micro_t = min(self._micro_dur, self._micro_t + dt)
            bdir = 0.42 if cx >= ax else -0.42
            return CatalogCommand(posture_id="D06", action_id="BAT_CURSOR", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=bdir, head_tilt_bias=curious_tilt, look_x=cx, look_z=cz, expression="curious", ear_mode="perk", micro_anim="bat", micro_phase=self._micro_t / max(0.01, self._micro_dur)), poke

        if st == "PAW_FREEZE":
            self._current_posture = "D03"
            return CatalogCommand(posture_id="D03", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=0.85 if cx >= ax else -0.85, look_x=cx, look_z=cz, expression="wide", ear_mode="perk"), poke

        if st == "MEERKAT_LOOK":
            near_w = next((w for w in walls if abs(w.x - ax) < 0.22 and w.z_min <= az <= w.z_max), None)
            pid = "D05" if near_w is not None else "D04"
            self._current_posture = pid
            fdir = (1.0 if near_w.x >= ax else -1.0) if near_w is not None else (1.0 if cx >= ax else -1.0)
            return CatalogCommand(posture_id=pid, facing_hint=fdir, view_yaw_target=0.18 if pid == "D04" else fdir * 0.85, head_tilt_bias=curious_tilt * 0.7, look_x=cx, look_z=max(cz, az + 0.35), expression="curious", ear_mode="perk"), poke

        if st == "SURFACE_TAP":
            self._current_posture = "D01"
            return CatalogCommand(posture_id="D01", loco_mod_id="H26", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.85, look_x=ax + self._facing_mem * 0.20, look_z=az - 0.10, expression="curious", ear_mode="perk"), poke

        if st == "STALK_CREEP":
            self._current_posture = "D11"
            safe_x = _clamp(cx, standing.x_min + 0.14, standing.x_max - 0.14) if standing is not None else cx
            dx_c = safe_x - ax
            if abs(dx_c) > 0.24:
                tvx = _clamp(dx_c * 0.52, -0.22, 0.22)
                if abs(tvx) < 0.12:
                    tvx = math.copysign(0.14, dx_c)
                return CatalogCommand(posture_id="D11", gait_id="Y02", target_vx=tvx, facing_hint=1.0 if tvx >= 0 else -1.0, view_yaw_target=1.0 if tvx >= 0 else -1.0, look_x=cx, look_z=cz, expression="curious", ear_mode="perk"), poke
            self._enter("HEAD_TILT_WATCH", self.rng.uniform(2.5, 4.2))
            self._begin_posture_transition("D06")
            return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=curious_tilt, look_x=cx, look_z=cz, expression="curious", ear_mode="perk"), poke

        if st == "PLAY_POUNCE_SPOT":
            if self._state_t < 0.42:
                return CatalogCommand(posture_id="D11", action_id="S03", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, micro_anim="wiggle", micro_phase=self._state_t / 0.42, look_x=ax + self._facing_mem * 0.25, look_z=az - 0.04, expression="curious", ear_mode="perk"), poke
            if not self._play_hop_done and grounded:
                self._play_hop_done = True
                hx = ax + self._facing_mem * 0.24
                if standing is not None:
                    hx = _clamp(hx, standing.x_min + 0.14, standing.x_max - 0.14)
                return CatalogCommand(posture_id="D01", launch_trigger=True, launch_kind="S11", launch_target_x=hx, launch_target_z=az - 0.14, facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, look_x=hx, look_z=az, expression="happy", ear_mode="perk"), poke
            return CatalogCommand(posture_id="D02", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.75, look_x=ax + self._facing_mem * 0.25, look_z=az - 0.02, expression="happy"), poke

        if st == "CRAB_HOP":
            away = 1.0 if ax >= cx else -1.0
            return CatalogCommand(posture_id="D02", gait_id="Y09", loco_mod_id="H10", target_vx=away * 0.40, facing_hint=away, view_yaw_target=0.22, look_x=cx, look_z=cz, expression="wide", ear_mode="airplane"), poke

        if st == "STARTLED_POP":
            return CatalogCommand(posture_id="D02", action_id="S10", facing_hint=1.0 if cx >= ax else -1.0, view_yaw_target=0.65 if cx >= ax else -0.65, look_x=cx, look_z=cz, expression="surprised", ear_mode="airplane"), poke

        if st == "EDGE_PEEK":
            return CatalogCommand(posture_id="D11", action_id="S01", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem, head_tilt_bias=0.16 * self._facing_mem, look_x=ax + self._facing_mem * 0.24, look_z=max(0.0, az - 0.45), expression="curious", ear_mode="perk"), poke

        if st == "HEAD_TILT_WATCH":
            tilt = _clamp((cx - ax) * 0.30, -0.25, 0.25)
            if abs(tilt) < 0.10:
                tilt = 0.20 * (1.0 if math.sin(self._state_t * 0.9) >= 0 else -1.0)
            return CatalogCommand(posture_id="D06", view_yaw_target=0.0, head_tilt_bias=tilt, look_x=cx, look_z=cz, sound_x=snd_x, expression="curious", ear_mode="perk"), poke

        if st == "STALK_WIGGLE":
            self._micro_t = min(self._micro_dur, self._micro_t + dt)
            step = self._pending_launch
            tx = step.wall_x if (step and step.mode in ("wall_kick", "wall_run")) else (step.land_x if step else self._final_x)
            tz = step.wall_z if (step and step.mode in ("wall_kick", "wall_run")) else (step.land_z if step else self._final_z)
            pdir = 1.0 if tx >= ax else -1.0
            ph = self._micro_t / max(0.01, self._micro_dur)
            act = "S01" if ph < 0.38 else ("S02" if (self._did_hesitate_this_step and ph < 0.62) else "S03")
            return CatalogCommand(posture_id="D11", action_id=act, action_phase=ph, facing_hint=pdir, view_yaw_target=pdir, micro_anim="wiggle" if act == "S03" else "none", micro_phase=ph, look_x=tx, look_z=tz + 0.06, expression="curious", ear_mode="perk"), poke

        if st == "SIT_WATCH":
            look_c = dist_c < 2.8 and self._cursor_idle_s < 9.0
            # Use D28 wall-lean rest if sitting snugly next to a vertical UI wall!
            pid = self.rest_posture_id
            if pid in ("D06", "D07") and any(abs(w.x - ax) < 0.16 and w.z_min <= az <= w.z_max for w in walls):
                pid = "D28"
            self._current_posture = pid
            return (
                CatalogCommand(
                    posture_id=pid,
                    view_yaw_target=0.0 if pid in ("D06", "D07", "D09") else self._facing_mem * 0.65,
                    head_tilt_bias=curious_tilt if look_c else 0.0,
                    look_x=cx if look_c else ax + self._facing_mem * 0.25,
                    look_z=cz if look_c else az + 0.15,
                    sound_x=snd_x,
                    expression="normal",
                ),
                poke,
            )

        if st == "EPISODE_EXEC":
            return self._execute_episode_beat(dt, fox, cx, cz, poke)

        if st == "IDLE_STAND":
            self._current_posture = "D01"
            return CatalogCommand(posture_id="D01", facing_hint=self._facing_mem, view_yaw_target=self._facing_mem * 0.82, head_tilt_bias=curious_tilt * 0.6, look_x=cx if dist_c < 2.2 else ax + self._facing_mem * 0.4, look_z=cz if dist_c < 2.2 else az + 0.14, sound_x=snd_x), poke

        # --- Committed Multi-Hop Parkour Travel (`PARKOUR_TRAVEL`) ---
        return self._execute_parkour(dt, fox, cx, cz, poke)

    def _execute_episode_beat(
        self, dt: float, fox: FoxKittenSkeleton3D, cx: float, cz: float, poke: tuple[float, float, bool]
    ) -> tuple[CatalogCommand, tuple[float, float, bool]]:
        """Execute current coherent multi-step feline episode beat safely inside ledge bounds."""
        ax, az = fox.px, fox.pz
        standing = fox.standing_ledge
        while self._episode_queue and self._episode_beat_t >= self._episode_queue[0].duration:
            self._episode_queue.pop(0)
            self._episode_beat_t = 0.0
            self._episode_beat_launched = False
            if self._episode_queue:
                nxt = self._episode_queue[0]
                if not nxt.transition_id and not nxt.launch_kind:
                    self._begin_posture_transition(nxt.posture_id)

        if not self._episode_queue:
            self._enter("SIT_WATCH", self.rng.uniform(2.5, 5.2))
            return CatalogCommand(posture_id=self.rest_posture_id, view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        beat = self._episode_queue[0]
        self._episode_beat_t += dt
        ph = min(1.0, self._episode_beat_t / max(0.08, beat.duration))
        self._dwell = max(self._dwell, 0.5)
        self._current_posture = beat.posture_id

        # Real ballistic agile leap inside episode beat (S11 snow-pounce, S06 air-swat, S08 spring-hop)!
        do_launch = False
        l_tx, l_tz = ax, max(0.0, az - 0.142)
        if beat.launch_kind and not self._episode_beat_launched and fox.grounded:
            self._episode_beat_launched = True
            do_launch = True
            raw_tx = ax + beat.launch_dx
            if standing is not None:
                raw_tx = _clamp(raw_tx, standing.x_min + 0.12, standing.x_max - 0.12)
            else:
                raw_tx = _clamp(raw_tx, 0.25, self.screen_w - 0.25)
            l_tx = raw_tx
            l_tz = max(0.0, (standing.z_top if standing is not None else 0.0) + beat.launch_dz)

        # Keep walking/sprinting episode beats safely inside current ledge margins (bounce direction at edge!)
        tvx = beat.vx_scale
        if abs(tvx) > 0.01:
            if standing is not None:
                if ax < standing.x_min + 0.16 and tvx < 0:
                    tvx = abs(tvx)
                elif ax > standing.x_max - 0.16 and tvx > 0:
                    tvx = -abs(tvx)
            else:
                if ax < 0.30 and tvx < 0:
                    tvx = abs(tvx)
                elif ax > self.screen_w - 0.30 and tvx > 0:
                    tvx = -abs(tvx)
            self._facing_mem = 1.0 if tvx >= 0 else -1.0

        f = self._facing_mem
        if beat.view_yaw_mode == "front":
            vy = 0.0
        elif beat.view_yaw_mode == "three_quarter":
            vy = f * 0.55
        else:
            vy = f * 0.88

        snd = (ax + beat.sound_offset) if abs(beat.sound_offset) > 0.01 else None
        return (
            CatalogCommand(
                posture_id=beat.posture_id,
                gait_id=beat.gait_id,
                loco_mod_id=beat.loco_mod_id,
                loco_mod_phase=ph,
                transition_id=beat.transition_id,
                transition_phase=ph,
                action_id=beat.action_id,
                action_phase=ph,
                reflex_id=beat.reflex_id,
                reflex_phase=ph,
                micro_id=beat.micro_id,
                micro_anim=beat.micro_anim,
                micro_phase=ph,
                target_vx=tvx,
                launch_trigger=do_launch,
                launch_kind=beat.launch_kind or "S08",
                launch_target_x=l_tx,
                launch_target_z=l_tz,
                facing_hint=f,
                view_yaw_target=vy,
                head_tilt_bias=beat.head_tilt,
                look_x=cx if (abs(tvx) < 0.05 and abs(cx - ax) < 1.8) else ax + f * 0.55,
                look_z=cz if (abs(tvx) < 0.05 and abs(cx - ax) < 1.8) else az + 0.14,
                sound_x=snd,
                expression=beat.expression,
                ear_mode=beat.ear_mode,
            ),
            poke,
        )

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
        self._launched_this_step = False
        self._did_aim_this_step = False
        self._did_hesitate_this_step = False
        self._route_t = 0.0
        self._step_t = 0.0
        self._step_attempts = 0

    def _start_groom_routine(self) -> None:
        self._groom_stage = 0
        self._groom_t = 0.0
        self._groom_dur = self.rng.uniform(2.0, 3.0)
        self._begin_posture_transition("D06")
        self._enter("GROOM_ROUTINE", 9.5)

    def _start_wake_stretch(self) -> None:
        # If waking from side/supine lie, do G15/G16 stretch first, then rise G08 -> G12/G13!
        self._stretch_stage = -1 if self._sleep_posture in ("D16", "D17", "D18", "D19") else 0
        if self._stretch_stage == 0:
            self._begin_posture_transition("D01")
        self._stretch_t = 0.0
        self._enter("WAKE_STRETCH", 3.2 if self._stretch_stage == -1 else 2.0)

    def _enter_sleep_rest(self, ax: float, standing: LedgeSurface | None) -> None:
        if standing is not None and min(ax - standing.x_min, standing.x_max - ax) < 0.18 and standing.z_top > 0.25:
            self._sleep_posture = "D26"
        else:
            self._sleep_posture = self.rng.choice(["D12", "D13", "D16", "D17", "D18", "D19", "D20", "D20", "D21", "D22", "D23", "D25", "D27"])
        self._sleep_tightened = False
        self._begin_posture_transition(self._sleep_posture)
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
        if st in ("SHAKE_OFF", "STARTLED_POP", "CRAB_HOP") and p.groom_need > 0.28:
            # S23: dignified recovery groom!
            self._start_groom_routine()
            return
        if st in ("WAKE_STRETCH", "HIND_STRETCH", "BAT_CURSOR", "EDGE_PEEK", "PETTED_HAPPY", "BUNNY_KICK_TRAP", "OVERPET_RETREAT", "PLAY_POUNCE_SPOT", "PLAY_ROLL", "PAW_FREEZE", "MEERKAT_LOOK", "SURFACE_TAP", "SNIFF_CURIOUS"):
            if st == "WAKE_STRETCH" and p.groom_need > 0.38:
                self._start_groom_routine()
            else:
                self.rest_posture_id = self.rng.choice(["D06", "D07", "D07", "D08", "D09", "D14", "D15", "D24"])
                self._begin_posture_transition(self.rest_posture_id)
                self._enter("SIT_WATCH", self.rng.uniform(3.8, 7.5))
            return

        u_sit = 0.34 + 0.14 * (1.0 - p.play_hunt) - (0.35 if self._last_major == "SIT_WATCH" else 0.0)
        u_groom = -0.08 + 1.15 * p.groom_need + 0.25 * (1.0 - p.composure) - (0.50 if self._last_major == "GROOM_ROUTINE" else 0.0)
        u_sleep = -0.35 + 1.25 * p.fatigue + (0.20 if self._cursor_idle_s > 8.0 else 0.0)
        u_parkour = 0.22 + 0.95 * p.play_hunt * (1.0 - 0.65 * p.fatigue) - (0.18 if self._last_major == "PARKOUR_TRAVEL" else 0.0)
        u_episode = 0.72 + (0.38 if (self._last_aff and (self._last_aff.is_novel_surface or self._last_aff.wall_nearby or self._last_aff.is_box_card or self._last_aff.is_narrow_beam or self._last_aff.low_overhang)) else 0.0) - (0.18 if self._last_major == "EPISODE_EXEC" else 0.0)
        u_tilt = 0.08 + (0.48 if (dist_c < 1.9 and c_spd > 0.05) else 0.0)
        u_stalk = -0.20 + (0.72 * p.play_hunt if (self._stalk_cd <= 0.0 and 0.38 < dist_c < 1.75 and c_spd > 0.06) else 0.0)

        choice = self._softmax(
            [
                ("EPISODE_EXEC", u_episode),
                ("PARKOUR_TRAVEL", u_parkour),
                ("SIT_WATCH", u_sit),
                ("GROOM_ROUTINE", u_groom),
                ("SLEEP_PREP", u_sleep),
                ("HEAD_TILT_WATCH", u_tilt),
                ("STALK_CREEP", u_stalk),
            ],
            temp=0.26,
        )

        if choice == "EPISODE_EXEC" and self._last_aff is not None:
            ep_name, beats = self.planner.choose_episode(self.params, self._last_aff, self._facing_mem)
            self._episode_name = ep_name
            self._episode_queue = list(beats)
            self._episode_beat_t = 0.0
            if self._episode_queue and not self._episode_queue[0].transition_id:
                self._begin_posture_transition(self._episode_queue[0].posture_id)
            self._enter("EPISODE_EXEC", sum(b.duration for b in beats) + 1.0)
        elif choice == "GROOM_ROUTINE":
            self._start_groom_routine()
        elif choice == "SLEEP_PREP":
            self._sleep_prep_stage = 0
            self._enter("SLEEP_PREP", 9.0)
        elif choice == "HEAD_TILT_WATCH":
            self._begin_posture_transition("D06")
            self._enter("HEAD_TILT_WATCH", self.rng.uniform(2.8, 4.8))
        elif choice == "STALK_CREEP":
            self._stalk_cd = 11.0
            self._begin_posture_transition("D11")
            self._enter("STALK_CREEP", self.rng.uniform(3.0, 5.0))
        elif choice == "PARKOUR_TRAVEL":
            if not self._start_parkour(fox, cx, cz):
                if self._last_aff is not None:
                    ep_name, beats = self.planner.choose_episode(self.params, self._last_aff, self._facing_mem)
                    self._episode_name = ep_name
                    self._episode_queue = list(beats)
                    self._episode_beat_t = 0.0
                    self._enter("EPISODE_EXEC", sum(b.duration for b in beats) + 1.0)
                else:
                    self.rest_posture_id = self.rng.choice(["D06", "D07", "D14", "D15"])
                    self._begin_posture_transition(self.rest_posture_id)
                    self._enter("SIT_WATCH", self.rng.uniform(4.0, 7.5))
        else:
            self.rest_posture_id = self.rng.choice(["D06", "D07", "D08", "D09", "D14", "D15", "D24"])
            self._begin_posture_transition(self.rest_posture_id)
            self._enter("SIT_WATCH", self.rng.uniform(4.0, 7.5))

    # ------------------------------------------------------------------
    # Organic User Interactions (10% Click-Curiosity, Triple-Tap Call, Tap-Boop, Scroll Watch!)
    # ------------------------------------------------------------------
    def on_user_click(self, fox: FoxKittenSkeleton3D, tx: float, tz: float) -> None:
        """Called whenever the user clicks anywhere on the macOS desktop."""
        if fox.is_grabbed:
            return
        # Always notice the click with curious ear swivel + quick look (M05/M16)!
        self._click_look_pos = (tx, tz)
        self._click_look_rem = 1.25
        dist_from_ada = math.hypot(tx - fox.px, tz - fox.pz)

        # Track rapid desk-taps ("pspsps!" — 3 clicks within 1.4s in same spot -> 90% come over!)
        now = self._sim_time
        self._recent_clicks = [(t0, x0, z0) for (t0, x0, z0) in self._recent_clicks if (now - t0) < 1.45]
        self._recent_clicks.append((now, tx, tz))
        near_cluster = sum(1 for (_, x0, z0) in self._recent_clicks if math.hypot(x0 - tx, z0 - tz) < 0.42)
        if near_cluster >= 3 and dist_from_ada > 0.28:
            self._recent_clicks.clear()
            if self.rng.random() < 0.90:
                self.call_to_target(fox, tx, tz, reason="PSPSPS_CALL", polite_offset=True)
            return

        # Natural 3% click-curiosity chance! (Suppressed during deep sleep or active parkour/cooldown)
        if (
            self._click_come_cd <= 0.0
            and fox.grounded
            and dist_from_ada > 0.32
            and self.state not in ("PARKOUR_TRAVEL", "SLEEP_REST", "SCRUFF_DANGLE")
        ):
            if self.rng.random() < 0.03:
                if self.call_to_target(fox, tx, tz, reason="CLICK_CURIOSITY", polite_offset=True):
                    self._click_come_cd = 9.0

    def on_user_tap_ada(self, fox: FoxKittenSkeleton3D) -> None:
        """Called when the user gives Ada a gentle quick click/boop (without dragging)!"""
        if fox.is_grabbed or not fox.grounded:
            return
        self._clear_route()
        self._episode_queue.clear()
        self._active_tr_id = ""
        self.params.affection = min(1.0, self.params.affection + 0.14)
        self.params.pleasure = min(1.0, self.params.pleasure + 0.18)
        self.params.play_hunt = min(1.0, self.params.play_hunt + 0.08)

        roll = self.rng.random()
        if roll < 0.34:
            # Cute affectionate chirp + slow trust blink + purr!
            fox.trigger_slow_blink()
            fox.emit_sfx("chirp_play", 0.62, cooldown=0.4)
            self._pet_accum = 0.9
            self._enter("PETTED_HAPPY", 2.2)
        elif roll < 0.62:
            # Adorable curious head-tilt + blep!
            fox.emit_sfx("alert_trill", 0.58, cooldown=0.4)
            fox.trigger_blep(3.2)
            self._enter("HEAD_TILT_WATCH", 2.8)
        elif roll < 0.84:
            # Playful trust belly-roll (G07)!
            fox.emit_sfx("chirp_play", 0.68, cooldown=0.4)
            self._enter("PLAY_ROLL", 1.9)
        else:
            # Playful mini snow-pounce hop!
            fox.emit_sfx("chirp_play", 0.72, cooldown=0.4)
            self._play_hop_done = False
            self._enter("PLAY_POUNCE_SPOT", 1.5)

    def on_user_scroll(self, fox: FoxKittenSkeleton3D, delta_y: float, cx: float, cz: float) -> None:
        """Called when the user scrolls near Ada — she curiously tracks the page scrolling!"""
        if math.hypot(cx - fox.px, cz - fox.pz) < 0.95 and abs(delta_y) > 0.2:
            self._scroll_watch_rem = 0.65
            self._scroll_watch_dir = 1.0 if delta_y > 0 else -1.0

    def on_space_changed(
        self,
        fox: FoxKittenSkeleton3D,
        enter_side: float,
        sw_m: float,
        sh_m: float,
        cursor_pos: tuple[float, float] | None = None,
    ) -> bool:
        """Walk Ada naturally in from the previous Space's screen edge onto the new Space's window/dock!

        enter_side < 0: enters from LEFT edge walking RIGHT (+X) (e.g. Desktop 1 -> Desktop 2)
        enter_side > 0: enters from RIGHT edge walking LEFT (-X) (e.g. Desktop 2 -> Desktop 1)
        """
        if fox.is_grabbed:
            return False
        self.screen_w = max(2.0, sw_m)
        self.screen_h = max(1.5, sh_m)
        from_left = enter_side <= 0.0
        walk_dir = 1.0 if from_left else -1.0

        # 1. Pick the most natural entry surface touching/near the entry edge (window top or dock, else floor)
        ledges = [l for l in fox.ledges if l.active and 0.06 <= l.z_top <= (sh_m - 0.30) and (l.x_max - l.x_min) >= 0.24]
        entry_ledge: LedgeSurface | None = None
        if ledges:
            if from_left:
                edge_cands = [l for l in ledges if l.x_min <= 0.55]
                pool = edge_cands if edge_cands else ledges
                entry_ledge = min(pool, key=lambda l: (0 if l.kind == "dock" else (1 if l.kind == "win_top" else 2), l.x_min))
            else:
                edge_cands = [l for l in ledges if l.x_max >= sw_m - 0.55]
                pool = edge_cands if edge_cands else ledges
                entry_ledge = min(pool, key=lambda l: (0 if l.kind == "dock" else (1 if l.kind == "win_top" else 2), -(l.x_max)))

        # Place Ada right at the entry screen bezel so she visibly WALKS in from outside the screen edge!
        if entry_ledge is not None and (
            (from_left and entry_ledge.x_min <= 0.14) or ((not from_left) and entry_ledge.x_max >= sw_m - 0.14)
        ):
            start_x = -0.06 if from_left else (sw_m + 0.06)
            start_z = entry_ledge.z_top
            fox.standing_ledge = entry_ledge
        else:
            start_x = -0.06 if from_left else (sw_m + 0.06)
            start_z = 0.0
            fox.standing_ledge = None

        fox.px = start_x
        fox.pz = start_z + 0.142
        fox.surface_z = start_z
        fox.grounded = True
        fox.vx = walk_dir * 0.36
        fox.vz = 0.0
        fox.facing = walk_dir
        fox.body_yaw = 0.24 if walk_dir > 0 else (math.pi - 0.24)
        fox._sp_body_yaw.x = fox.body_yaw
        fox._space_enter_rem = 1.65
        fox.pounce_stage = 0
        fox.wall_kick_timer = 0.0
        fox.wall_run_timer = 0.0
        fox.clamber_timer = 0.0
        fox.claw_hang_timer = 0.0
        for k, pw in fox._paws.items():
            pw.wx = fox.px + walk_dir * (0.078 if k.startswith("f") else -0.052)
            pw.wz = start_z
            pw.contact = True
            pw.stepping = False

        self._facing_mem = walk_dir
        self._clear_route()
        self._episode_queue.clear()
        self._active_tr_id = ""
        self._current_posture = "D01"

        # 2. Pick welcoming destination in the new Space (prefer active window top or dock near center/cursor!)
        dest_x = _clamp(cursor_pos[0], 0.24 * sw_m, 0.76 * sw_m) if cursor_pos is not None else (0.38 * sw_m if from_left else 0.62 * sw_m)
        dest_z = 0.28
        if ledges:
            # Prefer a visible window top or dock on the new Space!
            win_cands = [l for l in ledges if l.kind in ("win_top", "ui_card", "dock")]
            best_l = max(
                win_cands if win_cands else ledges,
                key=lambda l: (1.5 if l.kind == "win_top" else (1.2 if l.kind == "dock" else 0.9)) - 0.35 * abs(l.cx - dest_x),
            )
            dest_x = _clamp(dest_x, best_l.x_min + 0.16, best_l.x_max - 0.16)
            dest_z = best_l.z_top

        routed = self.call_to_target(fox, dest_x, dest_z, reason="SPACE_FOLLOW", polite_offset=False)
        if not routed:
            # Fallback: cheerful walk straight inward across the floor/entry shelf!
            inward_x = 0.34 * sw_m if from_left else 0.66 * sw_m
            if fox.standing_ledge is not None:
                inward_x = _clamp(inward_x, fox.standing_ledge.x_min + 0.14, fox.standing_ledge.x_max - 0.14)
            lid = fox.standing_ledge.ledge_id if fox.standing_ledge is not None else 0
            self._plan = [ParkourStep("walk", inward_x, inward_x, start_z, lid)]
            self._final_x, self._final_z, self._final_ledge_id = inward_x, start_z, lid
            self._target_reason = "SPACE_FOLLOW"
            self._step_last_x = fox.px
            self._stall_t = 0.0
            fox.emit_sfx("alert_trill", 0.62, cooldown=0.5)
            self._enter("PARKOUR_TRAVEL", 14.0)
        return True

    # ------------------------------------------------------------------
    # Smart Mood-Driven Target Selector & Multi-Hop Parkour Dijkstra
    # ------------------------------------------------------------------
    def call_to_target(
        self,
        fox: FoxKittenSkeleton3D,
        tx: float,
        tz: float,
        reason: str = "USER_CALL",
        polite_offset: bool = True,
    ) -> bool:
        """Route Ada cleanly via multi-hop Dijkstra parkour to the closest reachable perch near (tx, tz)!"""
        nodes = self._build_nav_nodes(fox.ledges)
        best: tuple[float, _NavNode, float, list[ParkourStep]] | None = None
        for n in nodes:
            if polite_offset and n.width > 0.52:
                # Sit politely ~22cm beside the click spot so Ada never blocks what you're clicking!
                side = -1.0 if fox.px <= tx else 1.0
                gx = n.clamp_x(tx + side * 0.22, pad=0.12)
            else:
                gx = n.clamp_x(tx, pad=0.12)
            d = math.hypot(gx - tx, (n.z - tz) * 1.40)
            plan = self._plan_route(fox.px, fox.standing_ledge, n.ledge_id, gx, n.z, fox.ledges, fox.walls)
            if not plan:
                continue
            score = d + 0.14 * len(plan)
            if best is None or score < best[0]:
                best = (score, n, gx, plan)
        if best is None:
            return False
        _, node, gx, plan = best
        self._clear_route()
        self._episode_queue.clear()
        self._active_tr_id = ""
        self._plan = plan
        self._final_x, self._final_z, self._final_ledge_id = gx, node.z, node.ledge_id
        self._target_reason = reason
        self._step_last_x = fox.px
        self._stall_t = 0.0
        fox.emit_sfx("alert_trill", 0.68, cooldown=0.5)
        self._begin_posture_transition("D01", next_state="PARKOUR_TRAVEL")
        self._enter("PARKOUR_TRAVEL", 18.0)
        return True

    def _start_parkour(self, fox: FoxKittenSkeleton3D, cx: float = 2.6, cz: float = 0.5) -> bool:
        nodes = self._build_nav_nodes(fox.ledges)
        cur_lid = fox.standing_ledge.ledge_id if fox.standing_ledge is not None else 0
        mood = self.planner.mood
        cands: list[tuple[float, _NavNode, float, list[ParkourStep], str]] = []

        for n in nodes:
            if n.ledge_id == cur_lid and n.width < 0.72:
                continue
            pad = min(0.15, 0.28 * n.width)
            reason = "EXPLORE_WALK"
            is_unvisited = (n.ledge_id != 0) and (n.ledge_id not in self.planner._visited_ledge_ids)
            is_box = (0.22 <= n.width <= 0.60) and (n.kind in ("ax_input", "ui_card"))
            dist_c = math.hypot(n.clamp_x(cx, pad) - cx, n.z - cz)

            # Choose an intelligent landing X on this ledge based on mood & cursor!
            if n.ledge_id == cur_lid:
                if mood in ("SOCIAL_AFFECTION", "HUNTER_PLAY") and abs(cx - fox.px) > 0.40:
                    side = -1.0 if cx >= fox.px else 1.0
                    gx = n.clamp_x(cx + side * 0.28, pad)
                    reason = "CURSOR_COMPANION"
                else:
                    gx = (n.x_min + pad) if fox.px > n.cx else (n.x_max - pad)
                if abs(gx - fox.px) < 0.42:
                    continue
            elif mood in ("SOCIAL_AFFECTION", "HUNTER_PLAY") and dist_c < 0.85:
                # Perch politely beside the user's cursor (never directly under what they click!)
                side = -1.0 if cx > n.cx else 1.0
                gx = n.clamp_x(cx + side * 0.26, pad)
                reason = "CURSOR_COMPANION"
            elif is_box and mood == "COZY_REST_SLEEP":
                gx = n.cx
                reason = "COZY_BOX"
            else:
                gx = ((n.x_min + pad) if self.rng.random() < 0.5 else (n.x_max - pad)) if self.rng.random() < 0.60 else self.rng.uniform(n.x_min + pad, n.x_max - pad)
                if is_unvisited:
                    reason = "NOVEL_PERCH"
                elif n.z > 0.55:
                    reason = "VANTAGE_PEAK"

            plan = self._plan_route(fox.px, fox.standing_ledge, n.ledge_id, gx, n.z, fox.ledges, fox.walls)
            if not plan:
                continue

            # Mood-aware utility scoring (replaces flat random ledge choice!)
            w = 2.6 if n.kind in ("ax_input", "ui_card") else (2.0 if n.kind in ("dock", "win_top") else (0.40 if n.kind == "floor" else 1.3))
            if is_unvisited and mood == "CURIOUS_EXPLORE":
                w *= 2.40
            if is_box and mood == "COZY_REST_SLEEP":
                w *= 2.60
            if n.kind == "dock" and mood == "COZY_REST_SLEEP":
                w *= 1.80
            if reason == "CURSOR_COMPANION" and mood in ("SOCIAL_AFFECTION", "HUNTER_PLAY"):
                w *= 2.35
            if n.z > fox.pz + 0.15 and mood in ("CURIOUS_EXPLORE", "HUNTER_PLAY"):
                w *= 1.55
            if any(s.mode in ("wall_kick", "wall_run") for s in plan):
                w *= 1.85 if mood == "HUNTER_PLAY" else 1.25
            if n.ledge_id in self._recent_ledge_ids[-2:]:
                w *= 0.28
            if self._failed_target_cd.get(n.ledge_id, 0.0) > self._sim_time:
                w *= 0.04
            cands.append((w, n, gx, plan, reason))

        if not cands:
            return False
        _, node, gx, plan, reason = self.rng.choices(cands, weights=[c[0] for c in cands], k=1)[0]
        self._clear_route()
        self._plan = plan
        self._final_x, self._final_z, self._final_ledge_id = gx, node.z, node.ledge_id
        self._target_reason = reason
        self._step_last_x = fox.px
        self._stall_t = 0.0
        self._recent_ledge_ids.append(node.ledge_id)
        if len(self._recent_ledge_ids) > 5:
            self._recent_ledge_ids.pop(0)
        self._begin_posture_transition("D01", next_state="PARKOUR_TRAVEL")
        self._enter("PARKOUR_TRAVEL", 13.0)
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

        self._sync_plan(fox.ledges, standing)
        if not self._plan or self._route_t > 22.0:
            self._clear_route()
            self._begin_posture_transition("D07")
            self._enter("SIT_WATCH", self.rng.uniform(4.5, 8.5))
            return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        step = self._plan[0]
        reached = False
        if step.mode == "walk":
            if fox.grounded and abs(ax - step.land_x) <= 0.12 and abs(cur_z - step.land_z) <= 0.12:
                reached = True
        else:
            on_t = (step.target_ledge_id == 0 and cur_lid == 0) or (step.target_ledge_id != 0 and cur_lid == step.target_ledge_id)
            near_z = abs(cur_z - step.land_z) <= 0.09 and abs(ax - step.land_x) <= 0.55
            if fox.grounded and (on_t or near_z):
                reached = True

        if reached:
            self._plan.pop(0)
            self._step_t = 0.0
            self._stall_t = 0.0
            self._step_last_x = ax
            self._step_attempts = 0
            self._launched_this_step = False
            self._did_aim_this_step = False
            self._did_hesitate_this_step = False
            self._pending_launch = None
            if not self._plan:
                self._final_x, self._final_z = ax, cur_z
                if self._target_reason == "COZY_BOX":
                    self.rest_posture_id = "D27"
                    self._begin_posture_transition("D27")
                    self._enter("SIT_WATCH", self.rng.uniform(6.0, 11.0))
                elif self._target_reason in ("USER_CALL", "CURSOR_COMPANION", "CLICK_CURIOSITY", "PSPSPS_CALL", "SPACE_FOLLOW"):
                    fox.trigger_slow_blink()
                    fox.emit_sfx("chirp_play", 0.55, cooldown=1.5)
                    self.rest_posture_id = "D07"
                    self._begin_posture_transition("D07")
                    self._enter("SIT_WATCH", self.rng.uniform(5.0, 9.5))
                elif standing is not None and standing.z_top > 0.35 and self.rng.random() < 0.45:
                    self._enter("EDGE_PEEK", self.rng.uniform(1.5, 2.4))
                else:
                    self.rest_posture_id = self.rng.choice(["D06", "D07", "D14"])
                    self._begin_posture_transition(self.rest_posture_id)
                    self._enter("SIT_WATCH", self.rng.uniform(5.0, 9.5))
                return CatalogCommand(posture_id="D01", view_yaw_target=self._facing_mem * 0.7, look_x=cx, look_z=cz), poke
            step = self._plan[0]

        # CRITICAL FIX #1: Handle AIRBORNE steering FIRST so Ada NEVER reverses back toward takeoff_x mid-jump!
        if not fox.grounded:
            self._stall_t = 0.0
            if step.mode == "drop":
                # Keep drop_through active ONLY while above the destination shelf (never catch the old shelf!)
                still_above = (az - 0.142) > (step.land_z + 0.05)
                dxl = step.land_x - ax
                return CatalogCommand(
                    posture_id="D01",
                    action_id="S09",
                    target_vx=_clamp(dxl * 1.45, -1.15, 1.15),
                    drop_through=still_above,
                    facing_hint=1.0 if dxl >= 0 else -1.0,
                    view_yaw_target=1.0 if dxl >= 0 else -1.0,
                    goal_x=step.land_x,
                    goal_z=step.land_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.08,
                    expression="curious",
                ), poke
            aim_x = step.wall_x if (step.mode in ("wall_kick", "wall_run") and fox.wall_kick_cooldown <= 0.0 and fox.wall_kick_timer <= 0.0) else step.land_x
            # Preserve full ballistic horizontal speed in mid-air (never drag-brake short of the shelf!)
            air_vx = _clamp((aim_x - ax) * 2.2, -1.65, 1.65)
            return CatalogCommand(
                posture_id="D01",
                target_vx=air_vx,
                wall_kick_armed=(step.mode in ("wall_kick", "wall_run")),
                wall_run_armed=(step.mode == "wall_run"),
                wall_kick_wall_x=step.wall_x,
                wall_kick_dest_x=step.land_x,
                wall_kick_dest_z=step.land_z,
                facing_hint=1.0 if aim_x >= ax else -1.0,
                view_yaw_target=1.0 if aim_x >= ax else -1.0,
                goal_x=step.land_x,
                goal_z=step.land_z + 0.14,
                look_x=step.land_x,
                look_z=step.land_z + 0.10,
                expression="curious",
                ear_mode="perk",
            ), poke

        # CRITICAL FIX #2: Missed-jump loop breaker + progress-based stall check (ZERO parkour stuck loops!)
        missed_jump = (
            self._launched_this_step
            and fox.grounded
            and fox.pounce_stage in (0, 3)
            and self._launch_cd <= 0.25
        )
        if missed_jump:
            self._launched_this_step = False
            self._step_attempts += 1
            if self._step_attempts >= 2:
                # Cool down unreachable shelf & do classic S23 "I meant to do that" composed paw-lick!
                self._failed_target_cd[step.target_ledge_id] = self._sim_time + 14.0
                self._clear_route()
                self._enter("SIT_WATCH", self.rng.uniform(3.2, 5.5))
                return CatalogCommand(posture_id="D06", action_id="S23", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            # Replan immediately from where we landed (or nudge takeoff closer to the jump edge!)
            np_plan = self._plan_route(ax, standing, self._final_ledge_id, self._final_x, self._final_z, fox.ledges, fox.walls)
            if np_plan:
                self._plan = np_plan
                self._step_t = 0.0
                self._did_aim_this_step = True  # skip second wiggle on retry for crisp cat agility!
                step = self._plan[0]
            else:
                self._failed_target_cd[step.target_ledge_id] = self._sim_time + 14.0
                self._clear_route()
                self._enter("SIT_WATCH", self.rng.uniform(3.2, 5.5))
                return CatalogCommand(posture_id="D06", action_id="S23", view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        if abs(ax - self._step_last_x) < 0.012:
            self._stall_t += dt
        else:
            self._stall_t = 0.0
            self._step_last_x = ax

        hop_unreachable = (step.mode == "pounce" and (step.land_z - cur_z) > MAX_LEAP_DZ + 0.04)
        # Dynamic max step duration proportional to distance (so walking 2m at 0.22 m/s never times out!)
        max_step_dur = max(4.5, abs(step.takeoff_x - ax) / 0.14 + 3.2) if step.mode == "walk" else 4.2
        if self._stall_t > 1.45 or self._step_t > max_step_dur or hop_unreachable:
            self._step_attempts += 1
            self._stall_t = 0.0
            if self._step_attempts >= 2:
                self._failed_target_cd[step.target_ledge_id] = self._sim_time + 14.0
                self._clear_route()
                self._begin_posture_transition("D07")
                self._enter("SIT_WATCH", self.rng.uniform(4.0, 7.0))
                return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke
            np_plan = self._plan_route(ax, standing, self._final_ledge_id, self._final_x, self._final_z, fox.ledges, fox.walls)
            if np_plan:
                self._plan = np_plan
                self._step_t = 0.0
                self._did_aim_this_step = False
                step = self._plan[0]
            else:
                self._failed_target_cd[step.target_ledge_id] = self._sim_time + 14.0
                self._clear_route()
                self._begin_posture_transition("D07")
                self._enter("SIT_WATCH", self.rng.uniform(4.0, 7.0))
                return CatalogCommand(posture_id="D07", view_yaw_target=0.0, look_x=cx, look_z=cz), poke

        if self._pending_launch is not None and self._launch_cd <= 0.0:
            ls = self._pending_launch
            self._pending_launch = None
            self._launched_this_step = True
            self._launch_cd = 0.42
            return self._build_launch(ax, ls), poke

        dx_to = step.takeoff_x - ax
        tol = 0.09 if step.mode != "walk" else 0.10
        if step.mode == "walk" or abs(dx_to) > tol:
            self._current_posture = "D01"
            dist_abs = abs(dx_to)
            narrow_beam = standing is not None and (standing.x_max - standing.x_min) < 0.36
            is_zoomie = (self._zoomies_cd <= 0.0 and self.params.play_hunt > 0.72 and dist_abs > 1.4)
            is_eager = self._target_reason in ("USER_CALL", "PSPSPS_CALL", "CLICK_CURIOSITY", "SPACE_FOLLOW")
            if narrow_beam:
                gait_id, cap, mod = "Y01", 0.18, "H29"
            elif is_zoomie:
                gait_id, cap, mod = "Y05", 0.86, "H11"
            elif dist_abs > 1.25 and self.params.fatigue < 0.50:
                gait_id = ("Y05", "Y06", "Y07", "Y08")[abs(self._final_ledge_id) % 4]
                cap, mod = 0.74, ""
            elif dist_abs > 0.48 or is_eager:
                gait_id = "Y04" if (not is_eager and self.params.fatigue > 0.48) else "Y03"
                cap, mod = 0.46, ("H12" if (is_eager or self.params.pleasure > 0.72) else "")
            else:
                gait_id, cap, mod = "Y01", 0.24, ("H12" if self.params.pleasure > 0.75 else "")
            tvx = _clamp(dx_to * 1.15, -cap, cap)
            if abs(tvx) < 0.15:
                tvx = math.copysign(0.17, dx_to)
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
                    ear_mode="airplane" if gait_id in ("Y05", "Y06", "Y07", "Y08") else "normal",
                ),
                poke,
            )

        if step.mode == "drop":
            if self._drop_timer <= 0.0:
                self._drop_timer = 0.35
            dxl = step.land_x - ax
            # Diagonal drop across horizontal gap -> nimble S09 downward-hop so she never misses the lower shelf!
            if abs(dxl) > 0.14:
                self._launched_this_step = True
                self._launch_cd = 0.42
                return CatalogCommand(
                    posture_id="D01",
                    action_id="S09",
                    launch_trigger=True,
                    launch_kind="S09",
                    launch_target_x=step.land_x,
                    launch_target_z=step.land_z,
                    drop_through=True,
                    facing_hint=1.0 if dxl >= 0 else -1.0,
                    view_yaw_target=1.0 if dxl >= 0 else -1.0,
                    goal_x=step.land_x,
                    goal_z=step.land_z + 0.14,
                    look_x=step.land_x,
                    look_z=step.land_z + 0.08,
                    expression="curious",
                ), poke
            self._launched_this_step = True
            return CatalogCommand(posture_id="D01", gait_id="Y01", action_id="S09", target_vx=_clamp(dxl * 1.1, -0.45, 0.45), drop_through=True, facing_hint=1.0 if dxl >= 0 else -1.0, view_yaw_target=1.0 if dxl >= 0 else -1.0, goal_x=step.land_x, goal_z=step.land_z + 0.14, look_x=step.land_x, look_z=step.land_z + 0.08, expression="curious"), poke

        if step.mode in ("pounce", "wall_kick", "wall_run", "gap_hop"):
            if self._launch_cd > 0.0:
                return CatalogCommand(posture_id="D11", wall_kick_armed=(step.mode in ("wall_kick", "wall_run")), wall_run_armed=(step.mode == "wall_run"), wall_kick_wall_x=step.wall_x, wall_kick_dest_x=step.land_x, wall_kick_dest_z=step.land_z, facing_hint=1.0 if step.land_x >= ax else -1.0, view_yaw_target=1.0 if step.land_x >= ax else -1.0, look_x=step.land_x, look_z=step.land_z + 0.10), poke
            if step.mode in ("pounce", "wall_kick", "wall_run") and not self._did_aim_this_step and len(self._plan) <= 2:
                self._did_aim_this_step = True
                self._did_hesitate_this_step = (step.land_z - cur_z > 0.42 and self.rng.random() < 0.22)
                self._pending_launch = step
                # Crisp agile feline pre-jump coil (0.24s snappy, 0.38s only if hesitating on very high leap!)
                dur_aim = 0.38 if self._did_hesitate_this_step else 0.24
                self._enter("STALK_WIGGLE", dur_aim)
                self._micro_t = 0.0
                self._micro_dur = dur_aim
                aim_x = step.wall_x if step.mode in ("wall_kick", "wall_run") else step.land_x
                aim_z = step.wall_z if step.mode in ("wall_kick", "wall_run") else step.land_z
                return CatalogCommand(posture_id="D11", action_id="S01", facing_hint=1.0 if aim_x >= ax else -1.0, view_yaw_target=1.0 if aim_x >= ax else -1.0, look_x=aim_x, look_z=aim_z + 0.06, expression="curious", ear_mode="perk"), poke
            self._launched_this_step = True
            self._launch_cd = 0.42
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

    def _sync_plan(self, ledges: list[LedgeSurface], standing: LedgeSurface | None = None) -> None:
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
                if s.mode == "walk":
                    s.takeoff_x = s.land_x
        # CRITICAL FIX #3: Clamp current step's takeoff_x strictly inside current standing ledge!
        if standing is not None and self._plan:
            spad = min(0.10, 0.28 * (standing.x_max - standing.x_min))
            self._plan[0].takeoff_x = _clamp(self._plan[0].takeoff_x, standing.x_min + spad, standing.x_max - spad)

    def _build_nav_nodes(self, ledges: list[LedgeSurface]) -> list[_NavNode]:
        nodes = [_NavNode(0, 0.22, max(0.80, self.screen_w - 0.22), 0.0, "floor")]
        seen_ids = {0}
        for l in ledges:
            if l.active and l.ledge_id not in seen_ids and 0.06 <= l.z_top <= (self.screen_h - 0.28) and (l.x_max - l.x_min) >= 0.22:
                seen_ids.add(l.ledge_id)
                nodes.append(_NavNode(l.ledge_id, l.x_min, l.x_max, l.z_top, l.kind))
        return nodes

    def _compute_edge(self, u: _NavNode, v: _NavNode, walls: list[WallSurface]) -> tuple[float, ParkourStep] | None:
        dz = v.z - u.z
        ov_min, ov_max = max(u.x_min + 0.10, v.x_min + 0.10), min(u.x_max - 0.10, v.x_max - 0.10)
        if ov_min <= ov_max:
            bux = bvx = 0.5 * (ov_min + ov_max)
            gap = 0.0
        elif u.cx <= v.cx:
            # u is to the left of v (handles BOTH disjoint ledges AND narrow overlaps < 20cm!)
            bux = u.clamp_x(u.x_max - 0.08, 0.08)
            bvx = v.clamp_x(v.x_min + 0.12, 0.10)
            gap = max(0.0, abs(bvx - bux))
        else:
            bux = u.clamp_x(u.x_min + 0.08, 0.08)
            bvx = v.clamp_x(v.x_max - 0.12, 0.10)
            gap = max(0.0, abs(bvx - bux))

        if 0.05 < dz <= MAX_LEAP_DZ - 0.02 and gap <= MAX_LEAP_DX - 0.05:
            if gap < 0.08:
                bux = u.clamp_x(bvx - 0.12 if bvx > u.cx else bvx + 0.12, 0.08)
            return max(0.10, 1.0 + 1.25 * dz + 0.55 * gap), ParkourStep("pounce", bux, bvx, v.z, v.ledge_id)

        if abs(dz) <= 0.12 and 0.08 <= gap <= 0.80:
            return max(0.10, 0.85 + 0.85 * gap), ParkourStep("gap_hop", bux, bvx, v.z, v.ledge_id)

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
                    cost = max(0.10, (1.65 if needs_run else 1.40) + 1.0 * dz + 0.45 * abs(u_near - w.x))
                    step = ParkourStep("wall_run" if needs_run else "wall_kick", u_near, vl, v.z, v.ledge_id, w.x, contact_z)
                    if best_wk is None or cost < best_wk[0]:
                        best_wk = (cost, step)
            if best_wk is not None:
                return best_wk

        if dz < -0.10 and gap <= 0.58:
            return max(0.10, 0.8 + 0.5 * abs(dz) + 0.55 * gap), ParkourStep("drop", bux, bvx, v.z, v.ledge_id)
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
                nd = d + max(0.10, e[0])
                if nd < dist[vi]:
                    dist[vi] = nd
                    prev[vi] = (ui, e[1])
                    heapq.heappush(pq, (nd, h + 1, vi))

        if prev[gi] is None:
            return None
        steps: list[ParkourStep] = []
        cur = gi
        seen_chain: set[int] = set()
        while cur != si:
            if cur in seen_chain or len(steps) >= 8:
                return None
            seen_chain.add(cur)
            p = prev[cur]
            if p is None:
                return None
            steps.append(p[1])
            cur = p[0]
        steps.reverse()
        fx = nodes[gi].clamp_x(gx)
        if abs(steps[-1].land_x - fx) > 0.20:
            steps.append(ParkourStep("walk", fx, fx, nodes[gi].z, glid))
        return steps
